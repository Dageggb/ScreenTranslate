# -*- coding: utf-8 -*-
"""翻译：OpenAI 兼容接口（默认 DeepSeek），支持多语言与中英双向。"""
from __future__ import annotations

import re

import requests

# key -> 界面显示名
LANGS = {
    "auto": "自动判断",
    "zh": "简体中文",
    "zh-TW": "繁體中文",
    "en": "English",
    "ja": "日本語",
    "ko": "한국어",
    "fr": "Français",
    "de": "Deutsch",
    "es": "Español",
    "ru": "Русский",
}

# 目标语言在提示词里的说法
PROMPT_NAMES = {
    "zh": "简体中文",
    "zh-TW": "繁體中文",
    "en": "English",
    "ja": "日本語",
    "ko": "한국어",
    "fr": "法语",
    "de": "德语",
    "es": "西班牙语",
    "ru": "俄语",
}

SYSTEM = (
    "你是屏幕翻译引擎。把用户提供的文字翻译成{latin}。"
    "要求：保留原有换行与行数；专有名词首次出现可加原文括注；"
    "不要添加解释、不要加引号、不要输出“译文：”之类的前缀。"
    "如果原文已经是{latin}，就原样输出，不要改动。"
)

_CJK = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
_LATIN = re.compile(r"[A-Za-z]")


_KANA = re.compile(r"[\u3040-\u30ff]")
_HANGUL = re.compile(r"[\uac00-\ud7a3\u1100-\u11ff]")


def detect_lang(text: str) -> str:
    """判断原文语言：日 / 韩 / 中 / 英 / 其他。"""
    text = text or ""
    kana = len(_KANA.findall(text))
    hangul = len(_HANGUL.findall(text))
    if hangul >= 2:
        return "ko"
    if kana >= 2:
        return "ja"
    cjk = len(_CJK.findall(text))
    latin = len(_LATIN.findall(text))
    if cjk == 0 and latin == 0:
        return "other"
    if cjk >= latin * 0.35:
        return "zh"
    # 带重音的拉丁字母：多半是法/德/西等
    if any(0xC0 <= ord(c) <= 0x24F for c in text):
        return "latin"
    return "en"


def resolve_target(text: str, target_key: str) -> tuple[str, str]:
    """返回 (实际目标语言 key, 方向说明)。target_key 为 auto 时按原文判断。"""
    if target_key != "auto":
        return target_key, f"{LANGS_LABEL(target_key)}"
    src = detect_lang(text)
    if src == "zh":
        return "en", "中 → 英"
    if src == "en":
        return "zh", "英 → 中"
    names = {"ja": "日", "ko": "韩", "latin": "拉丁"}
    return "zh", names.get(src, "外语") + " → 中"


def LANGS_LABEL(key: str) -> str:
    return LANGS.get(key, key)


def translate(text: str, cfg: dict, target_key: str = "auto",
              timeout: int = 45) -> tuple[str, str | None, str]:
    """返回 (译文, 错误, 方向说明)。"""
    text = (text or "").strip()
    if not text:
        return "", "没有可翻译的文字", ""

    key = (cfg.get("api_key") or "").strip()
    if not key:
        return text, "未配置 api_key（见 config.json）", ""

    target, direction = resolve_target(text, target_key)
    latin = PROMPT_NAMES.get(target, LANGS.get(target, target))

    sys_prompt = SYSTEM.format(latin=latin)
    extra = (cfg.get("extra_prompt") or "").strip()
    if extra:
        sys_prompt += "\n补充要求：" + extra

    url = (cfg.get("base_url") or "https://api.deepseek.com/v1").rstrip("/") + "/chat/completions"
    body = {
        "model": cfg.get("model") or "deepseek-flash",
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": text},
        ],
        "temperature": 0.2,
        "thinking": {"type": "disabled"},
        "max_tokens": min(6000, max(800, len(text) * 4)),
    }
    try:
        r = requests.post(url, headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
        }, json=body, timeout=timeout)
        if r.status_code != 200:
            return text, f"接口返回 {r.status_code}：{r.text[:120]}", direction
        data = r.json()
        out = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        out = (out or "").strip()
        if not out:
            # 可能是思考把 token 用光了，翻倍重试一次
            body["max_tokens"] = min(8000, body["max_tokens"] * 2)
            r2 = requests.post(url, headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
            }, json=body, timeout=timeout)
            if r2.status_code == 200:
                out = ((r2.json().get("choices") or [{}])[0]
                       .get("message", {}).get("content", "") or "").strip()
        if not out:
            return text, "接口返回空内容", direction
        return out, None, direction
    except requests.Timeout:
        return text, "请求超时", direction
    except Exception as e:
        return text, f"请求失败：{str(e)[:100]}", direction

def _reflow(text: str) -> str:
    """把 OCR 的硬换行拼回段落：短行合并，空行分段。"""
    paras, buf = [], []
    for ln in text.splitlines():
        t = ln.strip()
        if not t:
            if buf:
                paras.append(buf)
                buf = []
            continue
        buf.append(t)
    if buf:
        paras.append(buf)

    out = []
    for lines in paras:
        # 判断这段是不是拉丁文（英文等）：拉丁文用空格连接，中日韩直接连
        latin = sum(1 for ch in "".join(lines) if ch.isascii() and ch.isalpha())
        cjk = sum(1 for ch in "".join(lines) if "\u4e00" <= ch <= "\u9fff")
        sep = " " if latin > cjk * 2 else ""
        joined = sep.join(lines)
        # 行尾是句号/问号/冒号且下一行像新句子时，保留换行
        rebuilt, cur = [], ""
        for ln in lines:
            cur = (cur + sep + ln).strip() if cur else ln
            if ln.rstrip().endswith((".", "!", "?", "。", "！", "？", ":")):
                rebuilt.append(cur)
                cur = ""
        if cur:
            rebuilt.append(cur)
        out.append("\n".join(rebuilt) if len(rebuilt) > 1 else joined)
    return "\n\n".join(out)


def _chunks(text: str, max_chars: int = 1200) -> list[str]:
    """按行切成不超过 max_chars 的块，尽量在段落边界断开。"""
    lines = text.splitlines()
    chunks, buf, size = [], [], 0
    for ln in lines:
        n = len(ln) + 1
        if size + n > max_chars and buf:
            chunks.append("\n".join(buf))
            buf, size = [], 0
        buf.append(ln)
        size += n
    if buf:
        chunks.append("\n".join(buf))
    return [c for c in chunks if c.strip()]


SYSTEM_PAGE = (
    "你是网页/文档翻译引擎。把用户提供的文字翻译成{latin}。"
    "要求：保留原有换行与段落结构；列表、编号、代码标识符保持原样；"
    "专有名词首次出现可保留原文；不要添加解释、不要加“译文：”之类的前缀；"
    "如果原文已经是{latin}，原样输出。"
)


def translate_long(text: str, cfg: dict, target_key: str = "auto",
                   progress=None, timeout: int = 60) -> tuple[str, str | None, str]:
    """长文本分段翻译。progress(done, total) 用于回显进度。"""
    text = (text or "").strip()
    if not text:
        return "", "没有可翻译的文字", ""

    target, direction = resolve_target(text, target_key)
    latin = PROMPT_NAMES.get(target, LANGS.get(target, target))
    text = _reflow(text)
    chunks = _chunks(text)
    if not chunks:
        return "", "没有可翻译的文字", direction

    key = (cfg.get("api_key") or "").strip()
    if not key:
        return text, "未配置 api_key（见 config.json）", direction

    sys_prompt = SYSTEM_PAGE.format(latin=latin)
    extra = (cfg.get("extra_prompt") or "").strip()
    if extra:
        sys_prompt += "\n补充要求：" + extra

    url = (cfg.get("base_url") or "https://api.deepseek.com/v1").rstrip("/") + "/chat/completions"
    parts = []
    for i, ch in enumerate(chunks, 1):
        if progress:
            progress(i, len(chunks))
        body = {
            "model": cfg.get("model") or "deepseek-flash",
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": ch},
            ],
            "temperature": 0.2,
            "max_tokens": min(8000, max(1200, len(ch) * 4)),
        }
        try:
            r = requests.post(url, headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",
            }, json=body, timeout=timeout)
            if r.status_code != 200:
                parts.append(f"[第 {i} 段失败：HTTP {r.status_code}]")
                continue
            out = (r.json().get("choices") or [{}])[0].get("message", {}).get("content", "")
            out = (out or "").strip()
            if not out:
                body["max_tokens"] = min(12000, body["max_tokens"] * 2)
                try:
                    r2 = requests.post(url, headers={
                        "Authorization": "Bearer " + key,
                        "Content-Type": "application/json",
                    }, json=body, timeout=timeout)
                    if r2.status_code == 200:
                        out = ((r2.json().get("choices") or [{}])[0]
                               .get("message", {}).get("content", "") or "").strip()
                except Exception:
                    pass
            parts.append(out or f"[第 {i} 段为空]")
        except Exception as e:
            parts.append(f"[第 {i} 段失败：{str(e)[:60]}]")
    return "\n\n".join(parts), None, direction

def translate_blocks(texts: list[str], cfg: dict, target_key: str = "auto",
                     timeout: int = 60) -> tuple[list[str], str | None, str]:
    """按段落批量翻译：一次请求带编号，返回同样数量的译文。"""
    items = [t.strip() for t in texts]
    if not items:
        return [], None, ""

    target, direction = resolve_target(" ".join(items)[:200], target_key)
    latin = PROMPT_NAMES.get(target, LANGS.get(target, target))
    key = (cfg.get("api_key") or "").strip()
    if not key:
        return items, "未配置 api_key", direction

    numbered = "\n".join(f"[{i+1}] {t}" for i, t in enumerate(items))
    sys_prompt = (
        f"你是屏幕翻译引擎。下面每一行都以 [编号] 开头，把它翻译成{latin}。"
        "输出时必须保持相同的 [编号] 前缀和相同的顺序，不要合并、不要遗漏、不要添加解释。"
        "原文里的换行、缩进、箭头(→)、项目符号、标点符号都要原样保留；"
        "不要为了通顺而删减标点，也不要自己加句号。"
        f"如果某行已经是{latin}，原样返回该行。"
    )
    url = (cfg.get("base_url") or "https://api.deepseek.com/v1").rstrip("/") + "/chat/completions"
    body = {
        "model": cfg.get("model") or "deepseek-flash",
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": numbered},
        ],
        "temperature": 0.2,
        "thinking": {"type": "disabled"},
        "max_tokens": min(8000, max(1200, len(numbered) * 4)),
    }
    try:
        r = requests.post(url, headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
        }, json=body, timeout=timeout)
        if r.status_code != 200:
            return items, f"接口返回 {r.status_code}", direction
        out = (r.json().get("choices") or [{}])[0].get("message", {}).get("content", "") or ""
    except Exception as e:
        return items, f"请求失败：{str(e)[:80]}", direction

    import re as _re
    got = {}
    for m in _re.finditer(r"\[(\d+)\]\s*([^\n]*(?:\n(?!\[\d+\])[^\n]*)*)", out):
        idx = int(m.group(1)) - 1
        got[idx] = m.group(2).strip()
    res = []
    for i, t in enumerate(items):
        res.append(got.get(i) or t)
    missing = sum(1 for i in range(len(items)) if i not in got)
    return res, (None if missing == 0 else f"{missing} 段未翻译"), direction

def translate_lines(lines: list[str], cfg: dict, target_key: str = "auto",
                    timeout: int = 60) -> tuple[list[str], str | None, str]:
    """逐行翻译，要求模型返回相同行数；对不上就整块退回。"""
    items = [t for t in lines]
    target, direction = resolve_target(" ".join(items)[:200], target_key)
    latin = PROMPT_NAMES.get(target, LANGS.get(target, target))
    key = (cfg.get("api_key") or "").strip()
    if not key:
        return items, "未配置 api_key", direction

    numbered = "\n".join(f"[{i+1}] {t}" for i, t in enumerate(items))
    sys_prompt = (
        f"你是屏幕翻译引擎。下面每一行都以 [编号] 开头，翻译成{latin}。"
        "必须返回完全相同的行数和 [编号] 顺序，一行一行对应，不要合并或拆行。"
        "保留原文的行内空格、箭头(→)、括号、标点，不要增删。"
        f"如果某行已经是{latin}，原样返回。"
    )
    url = (cfg.get("base_url") or "https://api.deepseek.com/v1").rstrip("/") + "/chat/completions"
    body = {
        "model": cfg.get("model") or "deepseek-flash",
        "messages": [{"role": "system", "content": sys_prompt},
                     {"role": "user", "content": numbered}],
        "temperature": 0.1,
        "thinking": {"type": "disabled"},
        "max_tokens": min(8000, max(1000, len(numbered) * 4)),
    }
    try:
        r = requests.post(url, headers={
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",}, json=body, timeout=timeout)
        if r.status_code != 200:
            return items, f"接口返回 {r.status_code}", direction
        out = (r.json().get("choices") or [{}])[0].get("message", {}).get("content", "") or ""
    except Exception as e:
        return items, f"请求失败：{str(e)[:60]}", direction

    import re as _re
    got = {}
    for m in _re.finditer(r"\[(\d+)\]\s*([^\n]*)", out):
        got[int(m.group(1)) - 1] = m.group(2).strip()

    # 漏翻的行单独补一次，尽量不留原文
    missing_idx = [i for i in range(len(items)) if i not in got]
    if missing_idx:
        try:
            retry = "\n".join(f"[{i+1}] {items[i]}" for i in missing_idx)
            body2 = dict(body)
            body2["messages"] = [{"role": "system", "content": sys_prompt},
                                 {"role": "user", "content": retry}]
            r2 = requests.post(url, headers={
                "Authorization": "Bearer " + key,
                "Content-Type": "application/json",}, json=body2, timeout=timeout)
            if r2.status_code == 200:
                out2 = (r2.json().get("choices") or [{}])[0].get("message", {}).get("content", "") or ""
                for m in _re.finditer(r"\[(\d+)\]\s*([^\n]*)", out2):
                    got[int(m.group(1)) - 1] = m.group(2).strip()
        except Exception:
            pass

    res = [got.get(i, items[i]) for i in range(len(items))]
    missing = sum(1 for i in range(len(items)) if i not in got)
    return res, (None if missing == 0 else f"{missing} 行未翻译"), direction

