# -*- coding: utf-8 -*-
"""全屏截图 + 鼠标框选（类似 QQ 截图）。"""
from __future__ import annotations

import ctypes
import tkinter as tk

from PIL import Image, ImageEnhance, ImageGrab, ImageTk


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def virtual_screen() -> tuple[int, int, int, int]:
    """返回虚拟桌面 (x, y, w, h)，兼容多显示器。"""
    try:
        user32 = ctypes.windll.user32
        user32.SetProcessDPIAware()
        x = user32.GetSystemMetrics(76)   # SM_XVIRTUALSCREEN
        y = user32.GetSystemMetrics(77)   # SM_YVIRTUALSCREEN
        w = user32.GetSystemMetrics(78)   # SM_CXVIRTUALSCREEN
        h = user32.GetSystemMetrics(79)   # SM_CYVIRTUALSCREEN
        if w > 0 and h > 0:
            return x, y, w, h
    except Exception:
        pass
    return 0, 0, 1920, 1080


class RegionSelector:
    """先截全屏，再让用户在截图上拖一个框。"""

    def __init__(self, root: tk.Tk, on_done, on_cancel=None):
        self.root = root
        self.on_done = on_done
        self.on_cancel = on_cancel

        self.ox, self.oy, self.w, self.h = virtual_screen()
        self.shot = ImageGrab.grab(bbox=(self.ox, self.oy, self.ox + self.w, self.oy + self.h),
                                   all_screens=True)
        self.dim = ImageEnhance.Brightness(self.shot).enhance(0.42)

        self.top = tk.Toplevel(root)
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.geometry(f"{self.w}x{self.h}+{self.ox}+{self.oy}")
        self.top.configure(bg="black")

        self.canvas = tk.Canvas(self.top, width=self.w, height=self.h,
                                highlightthickness=0, bd=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)

        self._dim_photo = ImageTk.PhotoImage(self.dim)
        self.canvas.create_image(0, 0, anchor="nw", image=self._dim_photo)

        # 顶部提示
        self.tip = self.canvas.create_text(
            self.w // 2, 26, text="拖动框选要翻译的区域　·　右键或 Esc 取消",
            fill="#ffffff", font=("Microsoft YaHei", 12), tags="tip")
        self.canvas.create_rectangle(
            self.w // 2 - 210, 10, self.w // 2 + 210, 44,
            fill="#111318", outline="#3a4150", tags="tipbox")
        self.canvas.tag_raise("tip")

        self.rect = None
        self.preview = None
        self.start = None
        self.cur = None

        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<ButtonPress-3>", lambda e: self._cancel())
        self.top.bind("<Escape>", lambda e: self._cancel())
        self.top.focus_force()
        self.top.grab_set()

    # ---------- 交互 ----------
    def _press(self, e):
        self.start = (e.x, e.y)
        self.canvas.delete("tipbox")
        self.canvas.delete("tip")

    def _drag(self, e):
        if not self.start:
            return
        self.cur = (e.x, e.y)
        x1, y1 = self.start
        x2, y2 = self.cur
        x1, x2 = min(x1, x2), max(x1, x2)
        y1, y2 = min(y1, y2), max(y1, y2)
        if x2 - x1 < 3 or y2 - y1 < 3:
            return

        if self.rect:
            self.canvas.delete(self.rect)
        if self.preview:
            self.canvas.delete(self.preview)

        # 显示真实亮度
        crop = self.shot.crop((x1, y1, x2, y2))
        self._photo = ImageTk.PhotoImage(crop)
        self.preview = self.canvas.create_image(x1, y1, anchor="nw", image=self._photo)

        self.rect = self.canvas.create_rectangle(x1, y1, x2, y2, outline="#5aa9ff", width=2)

        size = f"{x2 - x1} × {y2 - y1}"
        self.size_tag = self.canvas.create_text(
            (x1 + x2) // 2, max(12, y1 - 14), text=size,
            fill="#0b0d10", font=("Consolas", 11), tags="sz")
        self.sz_bg = self.canvas.create_rectangle(
            (x1 + x2) // 2 - len(size) * 6 - 8, max(2, y1 - 26),
            (x1 + x2) // 2 + len(size) * 6 + 8, max(12, y1 - 2),
            fill="#5aa9ff", outline="", tags="sz")
        self.canvas.tag_raise("sz")

    def _release(self, e):
        if not self.start:
            return
        x1, y1 = self.start
        x2, y2 = e.x, e.y
        x1, x2 = min(x1, x2), max(x1, x2)
        y1, y2 = min(y1, y2), max(y1, y2)
        if x2 - x1 < 4 or y2 - y1 < 4:
            self._cancel()
            return
        crop = self.shot.crop((x1, y1, x2, y2))
        # 屏幕绝对坐标，用于定位结果窗
        abs_rect = (self.ox + x1, self.oy + y1, self.ox + x2, self.oy + y2)
        self._close()
        self.on_done(crop, abs_rect)

    def _cancel(self):
        self._close()
        if self.on_cancel:
            self.on_cancel()

    def _close(self):
        try:
            self.top.grab_release()
        except Exception:
            pass
        self.top.destroy()

def foreground_rect() -> tuple[int, int, int, int] | None:
    """当前前台窗口的屏幕坐标（用 DWM 的精确边框）。"""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    rect = wintypes.RECT()
    ok = False
    try:
        dwm = ctypes.windll.dwmapi
        # DWMWA_EXTENDED_FRAME_BOUNDS = 9
        if dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)) == 0:
            ok = True
    except Exception:
        ok = False
    if not ok:
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
    x1, y1, x2, y2 = rect.left, rect.top, rect.right, rect.bottom
    if x2 - x1 < 40 or y2 - y1 < 40:
        return None
    return x1, y1, x2, y2


def grab_rect(rect) -> Image.Image:
    x1, y1, x2, y2 = rect
    return ImageGrab.grab(bbox=(x1, y1, x2, y2), all_screens=True)


def grab_fullscreen() -> tuple[Image.Image, tuple]:
    ox, oy, w, h = virtual_screen()
    img = ImageGrab.grab(bbox=(ox, oy, ox + w, oy + h), all_screens=True)
    return img, (ox, oy, ox + w, oy + h)

