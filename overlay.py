# -*- coding: utf-8 -*-
"""原位译文层：把译文画在原文的位置上，直接盖在屏幕对应区域。"""
from __future__ import annotations

import tkinter as tk
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageTk

from translate import LANGS

BG = "#0d1016"
CARD = "#161a22"
TEXT = "#e7eaf0"
DIM = "#98a0b0"
ACCENT = "#5aa9ff"

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\arial.ttf",
]


def _load_font(size: int):
    for p in FONT_CANDIDATES:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _median_color(img: Image.Image, box) -> tuple[int, int, int]:
    """取区域内出现次数最多的颜色（量化后统计），比中位数更贴合背景。"""
    x1, y1, x2, y2 = [int(v) for v in box]
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(img.width, x2), min(img.height, y2)
    if x2 <= x1 or y2 <= y1:
        return (20, 22, 28)
    crop = img.crop((x1, y1, x2, y2)).convert("RGB")
    small = crop.resize((max(1, min(40, crop.width)), max(1, min(40, crop.height))))
    from collections import Counter
    cnt = Counter()
    for (r, g, b) in small.getdata():
        cnt[(r // 12, g // 12, b // 12)] += 1
    (qr, qg, qb), _n = cnt.most_common(1)[0]
    # 回到量化区间的中间值
    return (min(255, qr * 12 + 6), min(255, qg * 12 + 6), min(255, qb * 12 + 6))


def _text_color(bg: tuple[int, int, int]) -> tuple[int, int, int]:
    lum = 0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]
    return (18, 20, 24) if lum > 150 else (245, 246, 250)


def _wrap(text: str, font, max_w: int) -> list[str]:
    """按像素宽度折行，尽量在空格/标点处断。"""
    lines, cur = [], ""
    for ch in text:
        trial = cur + ch
        if font.getlength(trial) <= max_w or not cur:
            cur = trial
        else:
            # 尝试回退到最近的空格
            cut = max(cur.rfind(" "), cur.rfind("，"), cur.rfind("、"))
            if cut > len(cur) * 0.6:
                lines.append(cur[:cut])
                cur = cur[cut:].lstrip() + ch
            else:
                lines.append(cur)
                cur = ch
    if cur:
        lines.append(cur)
    return lines


def blk_h(blk) -> float:
    r = blk["rect"]
    return max(6.0, r[3] - r[1])


def _fits(text_lines, font, line_h, w, h) -> bool:
    return len(text_lines) * line_h <= h + 2 and all(
        font.getlength(ln) <= w - 2 for ln in text_lines)


def render(img: Image.Image, blocks: list, translations: list[str], line_map=None) -> Image.Image:
    """把译文画到原图对应位置。

    字号优先跟原文行高一致（看起来自然），放不下时先向下借用空白，
    还不够才按比例缩小，最小 12px。
    """
    out = img.convert("RGB").copy()
    d = ImageDraw.Draw(out)

    # 按 y 排序，算出每块的可用下边界（下一块的上沿）
    order = sorted(range(len(blocks)), key=lambda i: blocks[i]["rect"][1])
    limit_bottom = {}
    for idx, i in enumerate(order):
        r = blocks[i]["rect"]
        nxt_top = blocks[order[idx + 1]]["rect"][1] if idx + 1 < len(order) else out.height
        # 给下一块留一点呼吸空间（行高的 45%）
        gap = max(6, blk_h(blocks[i]) * 0.45)
        limit_bottom[i] = int(min(out.height, nxt_top - gap))

    for i, (blk, tr) in enumerate(zip(blocks, translations)):
        if not tr:
            continue
        x1, y1, x2, y2 = [int(v) for v in blk["rect"]]
        pad = 2
        rx1, ry1 = max(0, x1 - pad), max(0, y1 - pad)
        rx2, ry2 = min(out.width, x2 + pad), min(out.height, y2 + pad)
        w = rx2 - rx1
        h = max(6, ry2 - ry1)
        if w < 8:
            continue

        # 有逐行译文：按原行位置逐行绘制，格式最接近原文
        lr = blk.get("line_rects") or []
        lt = (line_map or {}).get(i)
        if lt and len(lt) == len(lr):
            for (lx1, ly1, lx2, ly2), txt in zip(lr, lt):
                if not txt:
                    continue
                lx1, ly1, lx2, ly2 = [int(v) for v in (lx1, ly1, lx2, ly2)]
                lw = max(8, lx2 - lx1)
                lh = max(8, ly2 - ly1)
                # 译文通常比原文长：允许向右延伸，最多到图片右边缘
                max_w = max(lw, out.width - lx1 - 2)
                lbg = _median_color(img, (lx1, ly1, lx2, ly2))
                lfg = _text_color(lbg)
                size = max(9, min(32, int(lh * 0.96)))
                while size > 8 and _load_font(size).getlength(txt) > max_w:
                    size -= 1
                f2 = _load_font(size)
                tw = min(max_w, f2.getlength(txt) + 6)
                # 关键：至少盖住原文整行（中文通常比英文短，否则右边会残留英文）
                fill_right = min(out.width, max(lx2 + 3, lx1 + tw))
                d.rectangle([lx1 - 2, ly1 - 2, fill_right, ly2 + 2], fill=lbg)
                d.text((lx1 + 1, ly1 + max(0, (lh - size) // 2 - 1)), txt, font=f2, fill=lfg)
            continue

        src_h = blk.get("line_h") or h
        bg = _median_color(img, (rx1, ry1, rx2, ry2))
        fg = _text_color(bg)

        # 从和原文一样大开始，最多放大到 30，最小 12
        start_size = int(max(13, min(30, src_h * 1.02)))
        chosen = None
        bottom = min(limit_bottom.get(i, ry2), out.height)
        for size in range(start_size, 11, -1):
            font = _load_font(size)
            lines = _wrap(tr, font, w - 4)
            line_h = int(size * 1.22)
            need = len(lines) * line_h
            # 块高够，或者下方还没被别的块占用，就允许向下长
            if need <= h + 2:
                chosen = (font, lines, line_h, ry1, h)
                break
            if ry1 + need <= bottom:
                chosen = (font, lines, line_h, ry1, need)
                break
        if chosen is None:
            font = _load_font(12)
            lines = _wrap(tr, font, w - 4)
            line_h = 15
            chosen = (font, lines, line_h, ry1, max(h, len(lines) * line_h))

        font, lines, line_h, top, height = chosen
        d.rectangle([rx1, ry1, rx2, ry1 + height], fill=bg)
        ty = top + max(0, (height - len(lines) * line_h) // 2)
        for ln in lines:
            if ty > ry1 + height:
                break
            d.text((rx1 + 2, ty), ln, font=font, fill=fg)
            ty += line_h

    return out


class Overlay:
    """盖在屏幕原位置上的译文层。"""

    def __init__(self, root: tk.Tk, rect, img: Image.Image, blocks: list,
                 translations: list[str], on_close=None, on_copy=None,
                 target_key: str = "auto", on_lang_change=None, line_map=None):
        self.root = root
        self.rect = rect
        self.img = img
        self.blocks = blocks
        self.translations = translations
        self.on_close = on_close
        self.on_copy = on_copy
        self.on_lang_change = on_lang_change
        self.target_key = target_key
        self.line_map = line_map or {}
        self._show_orig = False
        self._drag = None

        x1, y1, x2, y2 = rect
        w, h = max(60, x2 - x1), max(40, y2 - y1)

        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.configure(bg=ACCENT)
        self.top.geometry(f"{w}x{h}+{x1}+{y1}")

        self.canvas = tk.Canvas(self.top, width=w, height=h, highlightthickness=0,
                                bd=0, bg=BG, cursor="fleur")
        self.canvas.pack(fill="both", expand=True)

        self.composed = render(img, blocks, translations, self.line_map)
        self._photo = ImageTk.PhotoImage(self.composed)
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)

        # 工具栏：放到选区外面，不压住译文
        self.bar = tk.Toplevel(root)
        self.bar.overrideredirect(True)
        self.bar.attributes("-topmost", True)
        self.bar.configure(bg="#1a1f29")
        self.bar_frame = tk.Frame(self.bar, bg="#11151c")
        self.bar_frame.pack(padx=1, pady=1)

        self.lang_btn = tk.Menubutton(
            self.bar_frame, text=" " + LANGS.get(self.target_key, self.target_key) + " ▾ ",
            bg="#1d2330", fg=ACCENT, bd=0, relief="flat", highlightthickness=0,
            activebackground="#28303f", activeforeground=ACCENT,
            font=("Microsoft YaHei UI", 9), cursor="hand2", padx=4, pady=2)
        self.menu = tk.Menu(self.lang_btn, tearoff=0, bg="#1b2029", fg=TEXT,
                            activebackground="#2a3140", activeforeground=ACCENT,
                            font=("Microsoft YaHei UI", 9), bd=0)
        self._fill_menu()
        self.lang_btn["menu"] = self.menu
        self.lang_btn.pack(side="left", padx=(3, 2), pady=3)

        self._btn(self.bar_frame, "⇄", self.swap_lang).pack(side="left", padx=(0, 4), pady=3)
        self._btn(self.bar_frame, "原文", self.toggle_orig).pack(side="left", padx=(0, 2), pady=3)
        self._btn(self.bar_frame, "复制", self.copy).pack(side="left", padx=2, pady=3)
        self._btn(self.bar_frame, "✕", self.close).pack(side="left", padx=(2, 3), pady=3)

        self._place_bar()

        self.top.bind("<Escape>", lambda e: self.close())
        self.top.bind("<Button-3>", lambda e: self.close())
        self.canvas.bind("<ButtonPress-1>", self._start_drag)
        self.canvas.bind("<B1-Motion>", self._drag_move)
        self.top.focus_force()

    # ---------- 语言 ----------
    def _fill_menu(self):
        self.menu.delete(0, "end")
        for key, label in LANGS.items():
            mark = "● " if key == self.target_key else "    "
            self.menu.add_command(label=mark + label,
                                  command=lambda k=key: self.set_lang(k))

    def set_lang(self, key):
        if key == self.target_key:
            return
        self.target_key = key
        self.lang_btn.configure(text=" " + LANGS.get(key, key) + " ▾ ")
        self._fill_menu()
        if self.on_lang_change:
            self.on_lang_change(key)

    def swap_lang(self):
        cur = self.target_key
        self.set_lang("en" if cur in ("zh", "zh-TW", "auto") else "zh")

    def set_translations(self, translations, line_map=None):
        """换语言后重画。"""
        self.translations = translations
        if line_map is not None:
            self.line_map = line_map
        self.composed = render(self.img, self.blocks, translations, self.line_map)
        self._show_orig = False
        self._photo = ImageTk.PhotoImage(self.composed)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)

    # ---------- 工具栏定位 ----------
    def _place_bar(self):
        """放在选区上方；上面没空间就放下方。"""
        x1, y1, x2, y2 = self.rect
        self.bar.update_idletasks()
        bw = self.bar.winfo_reqwidth()
        bh = self.bar.winfo_reqheight()
        sw = self.top.winfo_screenwidth()
        x = max(0, min(x1, sw - bw - 8))
        if y1 - bh - 6 >= 0:
            y = y1 - bh - 6
        else:
            y = min(y2 + 6, self.top.winfo_screenheight() - bh - 4)
        self.bar.geometry(f"{bw}x{bh}+{x}+{y}")

    def _move_bar(self, dx, dy):
        try:
            x, y = self.bar.winfo_x(), self.bar.winfo_y()
            self.bar.geometry(f"+{x + dx}+{y + dy}")
        except Exception:
            pass

    # ---------- 工具 ----------
    def _btn(self, parent, text, cmd):
        return tk.Button(parent, text=text, bg="#1d2330", fg=DIM, bd=0, relief="flat",
                         highlightthickness=0, takefocus=0,
                         font=("Consolas", 9), padx=8, pady=2, cursor="hand2",
                         activebackground="#28303f", activeforeground=TEXT,
                         command=cmd)

    def _start_drag(self, e):
        self._drag = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y())

    def _drag_move(self, e):
        if not self._drag:
            return
        dx, dy = self._drag
        nx, ny = e.x_root - dx, e.y_root - dy
        ox, oy = self.top.winfo_x(), self.top.winfo_y()
        self.top.geometry(f"+{nx}+{ny}")
        self._move_bar(nx - ox, ny - oy)

    # ---------- 交互 ----------
    def toggle_orig(self):
        self._show_orig = not self._show_orig
        if self._show_orig:
            self._photo = ImageTk.PhotoImage(self.img.convert("RGB"))
        else:
            self._photo = ImageTk.PhotoImage(self.composed)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._photo)

    def copy(self):
        text = "\n".join(t for t in self.translations if t)
        try:
            self.top.clipboard_clear()
            self.top.clipboard_append(text)
        except Exception:
            pass
        if self.on_copy:
            self.on_copy(text)

    def close(self):
        try:
            self.bar.destroy()
        except Exception:
            pass
        try:
            self.top.destroy()
        finally:
            if self.on_close:
                self.on_close()
