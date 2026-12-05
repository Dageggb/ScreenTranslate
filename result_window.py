# -*- coding: utf-8 -*-
"""结果浮窗：深色卡片、置顶、可拖动、切换语言、一键复制。"""
from __future__ import annotations

import tkinter as tk

from ocr import LANG_NAMES as OCR_LANGS, available as ocr_available
from translate import LANGS

BG = "#0d1016"
CARD = "#161a22"
LINE = "#2a3140"
TEXT = "#e7eaf0"
DIM = "#98a0b0"
MUTED = "#6b7385"
ACCENT = "#5aa9ff"
OK = "#2fd4c4"
WARN = "#ffb454"
ERR = "#ff6b6b"

FONT = ("Microsoft YaHei UI", 10)
FONT_T = ("Microsoft YaHei UI", 12)
FONT_S = ("Consolas", 9)
FONT_XS = ("Microsoft YaHei UI", 9)

WRAP = 430


class ResultWindow:
    def __init__(self, root: tk.Tk, anchor_rect: tuple[int, int, int, int],
                 target_key: str = "auto",
                 ocr_lang: str = "auto",
                 on_retranslate=None,
                 on_lang_change=None,
                 on_ocr_change=None):
        self.root = root
        self.on_retranslate = on_retranslate
        self.on_lang_change = on_lang_change
        self.target_key = target_key
        self.ocr_lang = ocr_lang
        self.on_ocr_change = on_ocr_change
        self._drag = None
        self._orig = ""
        self._trans = ""
        self._direction = ""

        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.configure(bg=LINE)

        outer = tk.Frame(self.top, bg=BG, padx=1, pady=1)
        outer.pack(fill="both", expand=True)

        # ---------- 标题栏 ----------
        head = tk.Frame(outer, bg=CARD, height=34, cursor="fleur")
        head.pack(fill="x")
        head.pack_propagate(False)
        tk.Label(head, text="  屏幕翻译", bg=CARD, fg=DIM,
                 font=FONT_XS).pack(side="left")

        self.lang_btn = tk.Menubutton(
            head, text=" " + LANGS.get(target_key, target_key) + " ▾ ",
            bg="#1d2330", fg=ACCENT, bd=0, relief="flat", highlightthickness=0,
            activebackground="#28303f", activeforeground=ACCENT,
            font=FONT_XS, cursor="hand2", padx=6, pady=2)
        self.lang_menu = tk.Menu(self.lang_btn, tearoff=0, bg="#1b2029", fg=TEXT,
                                 activebackground="#2a3140", activeforeground=ACCENT,
                                 font=FONT_XS, bd=0)
        self._fill_menu()
        self.lang_btn["menu"] = self.lang_menu
        self.lang_btn.pack(side="left", padx=(8, 0))

        self.swap_btn = tk.Button(
            head, text="⇄", bg="#1d2330", fg=DIM, bd=0, relief="flat",
            highlightthickness=0, takefocus=0,
            activebackground="#28303f", activeforeground=TEXT,
            font=("Segoe UI", 10), cursor="hand2", padx=8,
            command=self.swap_lang)
        self.swap_btn.pack(side="left", padx=4)

        self.status = tk.Label(head, text="识别中…", bg=CARD, fg=WARN, font=FONT_XS)
        self.status.pack(side="left", padx=6)

        tk.Button(head, text="✕", bg=CARD, fg=MUTED, bd=0, relief="flat",
                  highlightthickness=0, takefocus=0,
                  activebackground="#20252f", activeforeground=TEXT,
                  font=("Segoe UI", 10), cursor="hand2",
                  command=self.close).pack(side="right", padx=6)

        head.bind("<ButtonPress-1>", self._start_drag)
        head.bind("<B1-Motion>", self._drag_move)

        # ---------- 译文 ----------
        body = tk.Frame(outer, bg=CARD)
        body.pack(fill="both", expand=True, padx=12, pady=(2, 2))
        self.trans_label = tk.Label(
            body, text="", bg=CARD, fg=TEXT, font=FONT_T,
            justify="left", anchor="nw", wraplength=WRAP)
        self.trans_label.pack(fill="both", expand=True)

        # ---------- 原文（可折叠） ----------
        self.orig_frame = tk.Frame(outer, bg=CARD)
        tk.Frame(self.orig_frame, bg=LINE, height=1).pack(fill="x", padx=12, pady=(4, 6))
        self.orig_label = tk.Label(
            self.orig_frame, text="", bg=CARD, fg=MUTED, font=FONT,
            justify="left", anchor="nw", wraplength=WRAP)
        self.orig_label.pack(fill="both", expand=True, padx=12)

        # ---------- 底部 ----------
        self.foot = tk.Frame(outer, bg=CARD)
        self.foot.pack(fill="x", padx=10, pady=8)
        self._btn(self.foot, "复制译文", self.copy_trans).pack(side="left")
        self.orig_btn = self._btn(self.foot, "显示原文", self.toggle_orig)
        self.orig_btn.pack(side="left", padx=6)
        self._btn(self.foot, "重新翻译", self.retranslate).pack(side="left")

        self.top.bind("<Escape>", lambda e: self.close())
        self.top.bind("<Control-c>", lambda e: self.copy_trans())

        # ---------- 位置 ----------
        self.top.update_idletasks()
        x1, y1, x2, y2 = anchor_rect
        sw = self.top.winfo_screenwidth()
        sh = self.top.winfo_screenheight()
        w, h = 470, 210
        x = min(max(20, x1), sw - w - 20)
        y = y2 + 10
        if y + h > sh - 40:
            y = max(20, y1 - h - 10)
        self.top.geometry(f"{w}x{h}+{x}+{y}")
        self.top.lift()

    # ---------- 菜单 ----------
    def _fill_menu(self):
        m = self.lang_menu
        m.delete(0, "end")
        m.add_command(label="  译成", state="disabled", background="#141821",
                      foreground=MUTED)
        for key, label in LANGS.items():
            mark = "● " if key == self.target_key else "    "
            m.add_command(label=mark + label,
                          command=lambda k=key: self.set_lang(k))
        m.add_separator()
        m.add_command(label="  识别（原文语言）", state="disabled", background="#141821",
                      foreground=MUTED)
        for key, label in OCR_LANGS.items():
            mark = "● " if key == self.ocr_lang else "    "
            state = "normal" if (key == "auto" or ocr_available(key)) else "disabled"
            suffix = "" if state == "normal" else "（未下载）"
            m.add_command(label=mark + label + suffix, state=state,
                          command=lambda k=key: self.set_ocr_lang(k))

    def set_lang(self, key):
        if key == self.target_key:
            return
        self.target_key = key
        self.lang_btn.configure(text=" " + LANGS.get(key, key) + " ▾ ")
        self._fill_menu()
        if self.on_lang_change:
            self.on_lang_change(key)

    def set_ocr_lang(self, key):
        if key == self.ocr_lang:
            return
        self.ocr_lang = key
        self._fill_menu()
        if self.on_ocr_change:
            self.on_ocr_change(key)

    def swap_lang(self):
        """中⇄英 快速互换。"""
        cur = self.target_key
        nxt = "en" if cur in ("zh", "zh-TW", "auto") else "zh"
        self.set_lang(nxt)

    # ---------- 工具 ----------
    def _btn(self, parent, text, cmd):
        return tk.Button(parent, text=text, bg="#1d2330", fg=DIM, bd=0, relief="flat",
                         highlightthickness=0, takefocus=0,
                         font=FONT_S, padx=10, pady=4, cursor="hand2",
                         activebackground="#28303f", activeforeground=TEXT,
                         command=cmd)

    def _fit(self):
        self.top.update_idletasks()
        need = self.top.winfo_reqheight()
        w = max(470, self.top.winfo_width())
        self.top.geometry(f"{w}x{need}")

    # ---------- 拖动 ----------
    def _start_drag(self, e):
        self._drag = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y())

    def _drag_move(self, e):
        if not self._drag:
            return
        dx, dy = self._drag
        self.top.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")

    # ---------- 内容 ----------
    def set_status(self, text, color=WARN):
        self.status.configure(text=text, fg=color)

    def set_original(self, text: str):
        self._orig = text or ""
        self.orig_label.configure(text=self._orig)

    def set_translation(self, text: str, direction: str = ""):
        self._trans = text or ""
        self._direction = direction
        self.trans_label.configure(text=self._trans, fg=TEXT)
        self._fit()

    def show_error(self, msg: str):
        self.status.configure(text="失败", fg=ERR)
        self.trans_label.configure(text=msg, fg="#ff9b9b")
        self._fit()

    # ---------- 交互 ----------
    def copy_trans(self):
        if not self._trans:
            return
        self.top.clipboard_clear()
        self.top.clipboard_append(self._trans)
        self.set_status("已复制", OK)

    def toggle_orig(self):
        if self.orig_frame.winfo_ismapped():
            self.orig_frame.pack_forget()
            self.orig_btn.configure(text="显示原文")
        else:
            self.orig_frame.pack(fill="both", expand=True, before=self.foot)
            self.orig_btn.configure(text="隐藏原文")
        self._fit()

    def retranslate(self):
        if self.on_retranslate:
            self.on_retranslate()

    def close(self):
        self.top.destroy()

class PageWindow:
    """整页翻译结果：可滚动、可换字号、可复制。"""

    def __init__(self, root: tk.Tk, target_key: str = "auto",
                 on_retranslate=None, on_lang_change=None, on_close=None):
        self.root = root
        self.target_key = target_key
        self.on_retranslate = on_retranslate
        self.on_lang_change = on_lang_change
        self.on_close = on_close
        self._orig = ""
        self._trans = ""
        self._drag = None
        self._font_size = 12

        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.configure(bg=LINE)
        self.top.geometry("860x640+120+80")

        outer = tk.Frame(self.top, bg=BG, padx=1, pady=1)
        outer.pack(fill="both", expand=True)

        # 标题栏
        head = tk.Frame(outer, bg=CARD, height=36, cursor="fleur")
        head.pack(fill="x")
        head.pack_propagate(False)
        tk.Label(head, text="  整页翻译", bg=CARD, fg=DIM, font=FONT_XS).pack(side="left")

        self.lang_btn = tk.Menubutton(
            head, text=" " + LANGS.get(target_key, target_key) + " ▾ ",
            bg="#1d2330", fg=ACCENT, bd=0, relief="flat", highlightthickness=0,
            activebackground="#28303f", activeforeground=ACCENT,
            font=FONT_XS, cursor="hand2", padx=6, pady=2)
        self.menu = tk.Menu(self.lang_btn, tearoff=0, bg="#1b2029", fg=TEXT,
                            activebackground="#2a3140", activeforeground=ACCENT,
                            font=FONT_XS, bd=0)
        self._fill_menu()
        self.lang_btn["menu"] = self.menu
        self.lang_btn.pack(side="left", padx=(8, 0))

        self.status = tk.Label(head, text="准备中…", bg=CARD, fg=WARN, font=FONT_XS)
        self.status.pack(side="left", padx=8)

        tk.Button(head, text="✕", bg=CARD, fg=MUTED, bd=0, relief="flat",
                  highlightthickness=0, takefocus=0,
                  activebackground="#20252f", activeforeground=TEXT,
                  font=("Segoe UI", 10), cursor="hand2",
                  command=self.close).pack(side="right", padx=6)

        head.bind("<ButtonPress-1>", self._start_drag)
        head.bind("<B1-Motion>", self._drag_move)

        # 正文
        body = tk.Frame(outer, bg=CARD)
        body.pack(fill="both", expand=True, padx=10, pady=(0, 4))
        self.text = tk.Text(body, bg=CARD, fg=TEXT, bd=0, relief="flat",
                            wrap="word", font=("Microsoft YaHei UI", self._font_size),
                            padx=10, pady=8, insertbackground=TEXT,
                            highlightthickness=0, spacing1=2, spacing3=4)
        sb = tk.Scrollbar(body, command=self.text.yview, bg=CARD, troughcolor=CARD,
                          bd=0, relief="flat", width=10)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.tag_configure("orig", foreground=MUTED)
        self.text.configure(state="disabled")

        # 底部
        foot = tk.Frame(outer, bg=CARD)
        foot.pack(fill="x", padx=10, pady=8)
        self._btn(foot, "复制全部", self.copy_all).pack(side="left")
        self._btn(foot, "显示原文", self.toggle_orig).pack(side="left", padx=6)
        self._btn(foot, "A−", lambda: self.resize_font(-1)).pack(side="left")
        self._btn(foot, "A+", lambda: self.resize_font(1)).pack(side="left", padx=(4, 6))
        self._btn(foot, "重新翻译", self.retranslate).pack(side="left")
        self._btn(foot, "关闭", self.close).pack(side="right")

        self.top.bind("<Escape>", lambda e: self.close())
        self.top.bind("<Control-c>", lambda e: self.copy_all())
        self.top.lift()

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

    # ---------- 工具 ----------
    def _btn(self, parent, text, cmd):
        return tk.Button(parent, text=text, bg="#1d2330", fg=DIM, bd=0, relief="flat",
                         highlightthickness=0, takefocus=0,
                         font=("Consolas", 9), padx=10, pady=4, cursor="hand2",
                         activebackground="#28303f", activeforeground=TEXT,
                         command=cmd)

    def _start_drag(self, e):
        self._drag = (e.x_root - self.top.winfo_x(), e.y_root - self.top.winfo_y())

    def _drag_move(self, e):
        if not self._drag:
            return
        dx, dy = self._drag
        self.top.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")

    def resize_font(self, d):
        self._font_size = max(9, min(22, self._font_size + d))
        self.text.configure(font=("Microsoft YaHei UI", self._font_size))

    # ---------- 内容 ----------
    def set_status(self, text, color=WARN):
        self.status.configure(text=text, fg=color)

    def set_original(self, text):
        self._orig = text or ""

    def set_text(self, text, original=None):
        self._trans = text or ""
        if original is not None:
            self._orig = original
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", self._trans)
        self.text.configure(state="disabled")
        self.text.see("1.0")

    def show_error(self, msg):
        self.set_status("失败", ERR)
        self.set_text(msg)

    def copy_all(self):
        if not self._trans:
            return
        self.top.clipboard_clear()
        self.top.clipboard_append(self._trans)
        self.set_status("已复制", OK)

    def toggle_orig(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        if self.text.tag_names():
            pass
        self.text.insert("1.0", self._orig or "（没有原文）", "orig")
        self.text.configure(state="disabled")

    def retranslate(self):
        if self.on_retranslate:
            self.on_retranslate()

    def close(self):
        try:
            self.top.destroy()
        finally:
            if self.on_close:
                self.on_close()

