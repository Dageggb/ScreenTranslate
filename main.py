# -*- coding: utf-8 -*-
"""屏幕翻译（原位版）：框选 → 识别 → 把译文直接盖在原文位置。

热键（可在 config.json 改）：
    Ctrl+Alt+T   框选区域（随机大小）
    Ctrl+Alt+W   当前窗口整页
    Ctrl+Alt+F   整个屏幕
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
import tkinter as tk

import config
import ocr
import translate
from capture import RegionSelector, grab_fullscreen, grab_rect, foreground_rect
from overlay import Overlay, render

MODEL_CN = {"zh": "中英", "ja": "日文", "ko": "韩文", "latin": "拉丁"}


class Toast:
    """转圈提示：贴在截图区域左上角，完成即消失。"""

    def __init__(self, root, rect, text="识别中…"):
        x1, y1, _x2, _y2 = rect
        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.configure(bg="#5aa9ff")
        self.top.geometry(f"+{x1}+{y1}")
        frame = tk.Frame(self.top, bg="#11151c", padx=12, pady=6)
        frame.pack(padx=1, pady=1)
        self.label = tk.Label(frame, text=text, bg="#11151c", fg="#e7eaf0",
                              font=("Microsoft YaHei UI", 10))
        self.label.pack()

    def set(self, text):
        try:
            self.label.configure(text=text)
        except Exception:
            pass

    def close(self):
        try:
            self.top.destroy()
        except Exception:
            pass


class App:
    def __init__(self, root: tk.Tk, cfg: dict):
        self.root = root
        self.cfg = cfg
        self.target = cfg.get("target_lang_key") or "auto"
        self.ocr_lang = cfg.get("ocr_lang") or "auto"
        self.overlay = None
        self.toast = None
        self.last_img = None
        self.last_rect = None
        self.last_blocks = None
        self.last_active = time.time()
        self._busy = False

    # ---------- 入口 ----------
    def start(self, mode: str = "region"):
        self.last_active = time.time()
        if self._busy:
            return
        self._busy = True
        self._close_all()
        self.root.after(60, lambda: self._capture(mode))

    def _close_all(self):
        for obj in (self.overlay, self.toast):
            try:
                if obj:
                    obj.close()
            except Exception:
                pass
        self.overlay = None
        self.toast = None

    def _capture(self, mode: str):
        try:
            if mode == "window":
                rect = foreground_rect()
                if not rect:
                    self._busy = False
                    return
                self._start(grab_rect(rect), rect)
            elif mode == "screen":
                img, rect = grab_fullscreen()
                self._start(img, rect)
            else:
                RegionSelector(self.root, self._on_region, self._on_cancel)
        except Exception as e:
            self._busy = False
            print("[捕获失败]", e)

    def _on_cancel(self):
        self._busy = False

    def _on_region(self, img, rect):
        self._start(img, rect)

    # ---------- 主流程 ----------
    def _start(self, img, rect):
        self.last_img = img
        self.last_rect = rect
        self.toast = Toast(self.root, rect, "识别中…")
        threading.Thread(target=self._worker, args=(img, rect), daemon=True).start()

    def _worker(self, img, rect):
        try:
            blocks = ocr.ocr_blocks(img, self.ocr_lang)
            if not blocks:
                self.root.after(0, lambda: self._fail("没识别到文字"))
                return
            self.root.after(0, lambda: self.toast and self.toast.set(f"翻译中…（{len(blocks)} 段）"))

            self.last_blocks = blocks
            tr, err, direction, line_map = self._translate_all(blocks)
            if err and all(t == o for t, o in zip(tr, texts)):
                self.root.after(0, lambda: self._fail(err))
                return
            self._line_map = line_map
            self.root.after(0, lambda: self._show(img, rect, blocks, tr, direction, err))
        except Exception as e:
            self.root.after(0, lambda: self._fail(f"处理失败：{str(e)[:100]}"))
        finally:
            self._busy = False

    def _translate_all(self, blocks):
        """多行块走逐行翻译（保格式），单行块走整块翻译。"""
        results = [None] * len(blocks)
        line_map = {}
        batch_idx, batch_text = [], []
        for i, b in enumerate(blocks):
            if len(b["lines"]) >= 1:
                batch_idx.append(i)
                batch_text.extend(b["lines"])
            else:
                results[i] = None   # 稍后整块翻

        if batch_idx:
            outs, _, _ = translate.translate_lines(batch_text, self.cfg, self.target)
            pos = 0
            for i in batch_idx:
                n = len(blocks[i]["lines"])
                line_map[i] = outs[pos:pos + n]
                pos += n
                results[i] = "\n".join(line_map[i])

        rest = [i for i in range(len(blocks)) if results[i] is None]
        if rest:
            texts = [blocks[i]["text"] for i in rest]
            outs, err, direction = translate.translate_blocks(texts, self.cfg, self.target)
            for i, t in zip(rest, outs):
                results[i] = t
        else:
            direction, err = "", None
        return results, err, direction, line_map

    @staticmethod
    def _keep_lines(b) -> bool:
        """判断这个块该不该保持逐行（列表/代码/短行）。"""
        lines = b["lines"]
        if len(lines) < 2:
            return False
        avg = sum(len(x) for x in lines) / len(lines)
        if avg <= 34:
            return True
        # 每行都以标点结尾，也当成独立行
        ends = sum(1 for x in lines if x.rstrip().endswith(("。", "，", "；", "．", ".", "!", "?", "：", ":")))
        return ends >= max(1, int(len(lines) * 0.7))

    def _show(self, img, rect, blocks, tr, direction, err):
        if self.toast:
            self.toast.close()
            self.toast = None
        self.overlay = Overlay(
            self.root, rect, img, blocks, tr,
            on_close=self._overlay_closed,
            on_copy=self._on_copy,
            target_key=self.target,
            on_lang_change=self.change_lang_overlay,
            line_map=getattr(self, "_line_map", None))
        if err:
            print("[部分失败]", err)

    def change_lang_overlay(self, key: str):
        """覆盖层里换语言：记住 + 立刻重译。"""
        self.target = key
        self.cfg["target_lang_key"] = key
        try:
            config.save(self.cfg)
        except Exception:
            pass
        blocks = self.last_blocks or []
        if not blocks or not self.overlay:
            return
        ov = self.overlay
        ov.lang_btn.configure(text=" 翻译中… ▾ ")

        def worker():
            tr, err, _direction, line_map = self._translate_all(blocks)
            def apply():
                if self.overlay is not ov:
                    return
                ov.set_translations(tr, line_map)
                ov.lang_btn.configure(text=" " + translate.LANGS.get(key, key) + " ▾ ")
            self.root.after(0, apply)

        threading.Thread(target=worker, daemon=True).start()

    def _on_copy(self, text: str):
        """复制后按配置延时清空剪贴板（防止长期残留）。"""
        try:
            sec = int(self.cfg.get("clear_clipboard_sec") or 0)
        except Exception:
            sec = 0
        if sec <= 0:
            return

        def clear():
            try:
                if self.root.clipboard_get() == text:
                    self.root.clipboard_clear()
            except Exception:
                pass

        self.root.after(sec * 1000, clear)

    def _idle_watch(self):
        """空闲一段时间后卸载 OCR 模型，把内存还给系统。"""
        try:
            idle = int(self.cfg.get("idle_unload_sec") or 0)
        except Exception:
            idle = 0
        if idle <= 0:
            return
        while True:
            time.sleep(30)
            if self._busy or self.overlay:
                self.last_active = time.time()
                continue
            if time.time() - self.last_active >= idle:
                ocr.unload_all()
                self.last_active = time.time()
                print(f"[空闲] 已释放模型内存（{idle}s 无操作）")

    def _overlay_closed(self):
        self.overlay = None
        self._busy = False

    def _fail(self, msg):
        if self.toast:
            self.toast.set("✕ " + msg)
            t = self.toast
            self.root.after(2200, t.close)
            self.toast = None
        else:
            print("[失败]", msg)
        self._busy = False

    # ---------- 演示 ----------
    def demo(self, path):
        from PIL import Image
        img = Image.open(path).convert("RGB")
        self._start(img, (120, 120, 120 + img.width, 120 + img.height))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--window", action="store_true")
    ap.add_argument("--screen", action="store_true")
    ap.add_argument("--demo", default="")
    ap.add_argument("--ephemeral", action="store_true",
                    help="临时模式：不写任何设置/缓存到磁盘")
    a = ap.parse_args()

    cfg = config.load()
    if a.ephemeral:
        cfg["ephemeral"] = True
    root = tk.Tk()
    root.withdraw()
    app = App(root, cfg)
    threading.Thread(target=ocr.warm_up, daemon=True).start()
    threading.Thread(target=app._idle_watch, daemon=True).start()

    if a.demo:
        root.after(300, lambda: app.demo(a.demo))
        root.mainloop()
        return 0

    if a.once or a.window or a.screen:
        mode = "screen" if a.screen else ("window" if a.window else "region")
        root.after(300, lambda: app.start(mode))
        root.mainloop()
        return 0

    hk_region = cfg.get("hotkey") or "ctrl+alt+t"
    hk_window = cfg.get("hotkey_window") or "ctrl+alt+w"
    hk_screen = cfg.get("hotkey_screen") or "ctrl+alt+f"
    try:
        import keyboard
        keyboard.add_hotkey(hk_region, lambda: root.after(0, app.start, "region"))
        keyboard.add_hotkey(hk_window, lambda: root.after(0, app.start, "window"))
        keyboard.add_hotkey(hk_screen, lambda: root.after(0, app.start, "screen"))
        print(f"屏幕翻译已启动：{hk_region.upper()} 框选 ｜ "
              f"{hk_window.upper()} 整窗 ｜ {hk_screen.upper()} 全屏")
    except Exception as e:
        print("注册全局热键失败：", e)
        return 1

    try:
        root.mainloop()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
