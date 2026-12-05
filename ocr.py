# -*- coding: utf-8 -*-
"""OCR：多语言模型（中英 / 日 / 韩 / 拉丁），自动判断该用哪个。"""
from __future__ import annotations

import threading
from pathlib import Path

import numpy as np
from PIL import Image

MODEL_DIR = Path(__file__).resolve().parent / "models"

# lang -> (模型文件, 字典文件)；None 表示用包内自带的中英模型
MODELS = {
    "zh": (None, None),
    "ja": ("japan_v4.onnx", "japan_dict.txt"),
    "ko": ("korean_v4.onnx", "korean_dict.txt"),
    "latin": ("latin_v3.onnx", "latin_dict.txt"),
}

LANG_NAMES = {
    "auto": "自动",
    "zh": "中英",
    "ja": "日文",
    "ko": "韩文",
    "latin": "拉丁字母",
}

_engines: dict[str, object] = {}
_lock = threading.Lock()


def available(lang: str) -> bool:
    if lang == "zh":
        return True
    model, keys = MODELS.get(lang, (None, None))
    return bool(model and (MODEL_DIR / model).exists() and (MODEL_DIR / keys).exists())


def _get_engine(lang: str):
    with _lock:
        if lang in _engines:
            return _engines[lang]
        from rapidocr_onnxruntime import RapidOCR
        model, keys = MODELS.get(lang, (None, None))
        # 限制单会话线程数，避免多模型并行时线程超卖
        common = dict(intra_op_num_threads=6, inter_op_num_threads=1)
        if lang == "zh" or not model:
            eng = RapidOCR(**common)
        else:
            eng = RapidOCR(
                rec_model_path=str(MODEL_DIR / model),
                rec_keys_path=str(MODEL_DIR / keys),
                **common,
            )
        _engines[lang] = eng
        return eng


def _join_line(ln) -> str:
    """把一行里的若干框拼成文本，按字符宽度判断是否需要空格。"""
    out = []
    prev_end = None
    prev_text = ""
    for b in ln:
        x1 = b["x"]
        x2 = b.get("x2", x1 + len(b["text"]) * 4)
        if prev_end is not None:
            gap = x1 - prev_end
            cw = (x2 - x1) / max(1, len(b["text"]))
            prev_ch = prev_text[-1:] if prev_text else ""
            next_ch = b["text"][:1]
            ascii_side = (prev_ch.isascii() and prev_ch.isalnum()) or (next_ch.isascii() and next_ch.isalnum())
            if ascii_side and gap > cw * 0.45:
                out.append(" ")
        out.append(b["text"])
        prev_end = x2
        prev_text = b["text"]
    return "".join(out).strip()


def _line_groups(items: list) -> list[list]:
    if not items:
        return []
    boxes = []
    for box, text, score in items:
        ys = [p[1] for p in box]
        xs = [p[0] for p in box]
        boxes.append({
            "text": text, "score": score,
            "y": sum(ys) / len(ys), "x": min(xs), "x2": max(xs),
            "h": max(ys) - min(ys),
        })
    heights = sorted(b["h"] for b in boxes)
    tol = max(6.0, heights[len(heights) // 2] * 0.62)
    boxes.sort(key=lambda b: b["y"])
    lines: list[list] = []
    for b in boxes:
        if lines and abs(b["y"] - lines[-1][-1]["y"]) <= tol:
            lines[-1].append(b)
        else:
            lines.append([b])
    out = []
    for ln in lines:
        ln.sort(key=lambda b: b["x"])
        # 同一行里水平间距过大的，拆成独立段（例如左侧文字 + 右侧按钮）
        if len(ln) > 1:
            widths = []
            for b in ln:
                n = max(1, len(b["text"]))
                widths.append((b.get("x2", b["x"] + n * 4) - b["x"]) / n)
            cw = sorted(widths)[len(widths) // 2]
            split_gap = max(26.0, cw * 4.0)
            cur = [ln[0]]
            prev_end = ln[0].get("x2", ln[0]["x"] + len(ln[0]["text"]) * 4)
            for b in ln[1:]:
                if b["x"] - prev_end > split_gap:
                    out.append(cur)
                    cur = [b]
                else:
                    cur.append(b)
                prev_end = b.get("x2", b["x"] + len(b["text"]) * 4)
            out.append(cur)
        else:
            out.append(ln)
    return out


def _run(img: Image.Image, lang: str, min_score: float):
    engine = _get_engine(lang)
    arr = np.array(img.convert("RGB"))
    result, _ = engine(arr)
    items = [(box, text, float(score)) for box, text, score in (result or []) if score >= min_score]
    groups = _line_groups(items)
    rows, line_scores = [], []
    for ln in groups:
        txt = _join_line(ln)
        if txt:
            rows.append(txt)
            line_scores.append(sum(b["score"] for b in ln) / len(ln))
    mean = (sum(line_scores) / len(line_scores)) if line_scores else 0.0
    lo = min(line_scores) if line_scores else 0.0
    return rows, mean, lo


def _run_arr(arr, lang: str, min_score: float, want_items: bool = False):
    """直接吃 numpy 数组，供并行调用（PIL 对象不能跨线程共享）。"""
    engine = _get_engine(lang)
    result, _ = engine(arr)
    items = [(box, text, float(score)) for box, text, score in (result or []) if score >= min_score]
    groups = _line_groups(items)
    rows, scores = [], []
    for ln in groups:
        txt = _join_line(ln)
        if txt:
            rows.append(txt)
            scores.append(sum(b["score"] for b in ln) / len(ln))
    mean = (sum(scores) / len(scores)) if scores else 0.0
    lo = min(scores) if scores else 0.0
    if want_items:
        return rows, mean, lo, items
    return rows, mean, lo


def _run_best(img: Image.Image, lang: str, min_score: float):
    """原图识别；有任何一行不够好就放大 2 倍再来，取更优。"""
    rows, mean, lo = _run(img, lang, min_score)
    if mean >= 0.93 and lo >= 0.88 and rows:
        return rows, mean
    big = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
    rows2, mean2, lo2 = _run(big, lang, min_score)
    if not rows2:
        return rows, mean
    if not rows:
        return rows2, mean2
    # 用"最差一行"作为主要判据
    if (lo2 > lo + 0.03) or (len(rows2) > len(rows) and lo2 >= lo - 0.02):
        return rows2, mean2
    return rows, mean


def _script_stats(text: str) -> dict:
    kana = hangul = cjk = latin = 0
    for ch in text:
        o = ord(ch)
        if 0x3040 <= o <= 0x30FF:
            kana += 1
        elif 0xAC00 <= o <= 0xD7A3 or 0x1100 <= o <= 0x11FF:
            hangul += 1
        elif 0x4E00 <= o <= 0x9FFF:
            cjk += 1
        elif ch.isascii() and ch.isalpha():
            latin += 1
    return {"kana": kana, "hangul": hangul, "cjk": cjk, "latin": latin}


# 记住上次成功的模型，下次先试它（大多数人反复翻同一来源）
_preferred = "zh"


def set_preferred(lang: str) -> None:
    global _preferred
    if lang in MODELS:
        _preferred = lang


def _space_ratio(text: str) -> float:
    """空格数 / 拉丁字母数。英文正常约 0.17~0.22，丢空格会接近 0。"""
    letters = sum(1 for c in text if c.isascii() and c.isalpha())
    if letters < 8:
        return 1.0
    return text.count(" ") / letters


def _plausible(text: str, lang: str, mean: float, lo: float) -> bool:
    """这个模型的结果能不能直接用（用于跳过其它模型）。"""
    if mean < 0.88 or lo < 0.80:
        return False
    st = _script_stats(text)
    if lang == "ja":
        total = max(1, st["kana"] + st["cjk"] + st["latin"])
        # 假名占比太低就说明不是日文（多半是中文被日文模型误读）
        return st["kana"] >= 2 and st["kana"] / total > 0.05
    if lang == "ko":
        total = max(1, st["hangul"] + st["cjk"] + st["latin"])
        return st["hangul"] >= 2 and st["hangul"] / total > 0.04
    if lang == "latin":
        return st["latin"] >= 6 and _space_ratio(text) >= 0.10
    if st["cjk"] >= 2:
        return True
    if st["latin"] >= 6:
        return _space_ratio(text) >= 0.10
    return False


def _pick(results: list) -> dict:
    """按文字系统择优：谚文 > 假名 > 拉丁（看空格） > 其余看置信度。"""
    def _script_total(r):
        st = r["s"]
        return max(1, st["kana"] + st["cjk"] + st["latin"] + st["hangul"])

    # 只有谚文/假名占比足够高，才认定是韩文/日文；
    # 否则日文模型会把中文误读成"夹杂假名的乱码"（假名占比很低）
    hangul_res = [r for r in results
                  if r["s"]["hangul"] >= 2 and r["s"]["hangul"] / _script_total(r) > 0.04
                  and r["mean"] >= 0.82]
    kana_res = [r for r in results
                if r["s"]["kana"] >= 2 and r["s"]["kana"] / _script_total(r) > 0.05
                and r["mean"] >= 0.82]
    if hangul_res:
        return max(hangul_res, key=lambda r: r["mean"])
    if kana_res:
        return max(kana_res, key=lambda r: r["mean"])

    latin_res = [r for r in results
                 if r["s"]["latin"] > 3 * (r["s"]["cjk"] + r["s"]["kana"] + r["s"]["hangul"])]
    if latin_res:
        # 纯拉丁文优先用中英/拉丁模型（日文模型虽然也认得，但没必要）
        prefer = [r for r in latin_res if r["lang"] in ("zh", "latin")] or latin_res
        return max(prefer, key=lambda r: (_space_ratio(r["text"]), r["mean"]))

    plain = [r for r in results if r["lang"] in ("zh", "latin")]
    pool = plain or results
    return max(pool, key=lambda r: r["mean"])


def ocr(img: Image.Image, lang: str = "auto", min_score: float = 0.45):
    """返回 (文本, 行列表, 用的模型)。

    自动模式策略：
      1) 先用中英模型（最快）；置信度很高且文字系统匹配 → 直接用
      2) 否则并行补跑日文/拉丁，按文字系统择优
      3) 结果仍很差 → 韩文（放大 2 倍）
      4) 最后对选中模型做一次放大重试
    """
    global _preferred

    if lang != "auto":
        rows, _ = _run_best(img, lang, min_score)
        return "\n".join(rows), rows, lang

    arr = np.array(img.convert("RGB"))

    def make(k, rows, mean, lo):
        text = "\n".join(rows)
        if not text.strip():
            return None
        return {"lang": k, "text": text, "rows": rows,
                "mean": mean, "lo": lo, "s": _script_stats(text)}

    # ---- 1) 中英模型先上 ----
    rows, mean, lo = _run_arr(arr, "zh", min_score)
    zh = make("zh", rows, mean, lo)

    def zh_confident(r) -> bool:
        if r is None or r["mean"] < 0.95 or r["lo"] < 0.92:
            return False
        st = r["s"]
        if st["cjk"] >= 2:
            return True
        if st["latin"] >= 6:
            return _space_ratio(r["text"]) >= 0.10
        return False

    if zh_confident(zh):
        _preferred = "zh"
        return zh["text"], zh["rows"], "zh"

    # ---- 2) 按需补跑：拉丁文丢空格 → 只补拉丁；汉字但分低 → 只补日文 ----
    st0 = (zh or {}).get("s") or {"kana": 0, "hangul": 0, "cjk": 0, "latin": 0}
    if zh and st0["latin"] > 3 * (st0["cjk"] + st0["kana"]):
        others = ["latin"] if available("latin") else []
    elif zh and st0["cjk"] >= 2:
        others = ["ja"] if available("ja") else []
    else:
        others = [k for k in ("ja", "latin") if available(k)]
    results = [zh] if zh else []
    from concurrent.futures import ThreadPoolExecutor

    def probe(k):
        try:
            rr, mm, ll = _run_arr(arr, k, min_score)
        except Exception:
            return None
        return make(k, rr, mm, ll)

    if others:
        with ThreadPoolExecutor(max_workers=len(others)) as ex:
            for r in ex.map(probe, others):
                if r:
                    results.append(r)

    if not results:
        return "", [], _preferred

    pick = _pick(results)

    # ---- 3) 还是不行 → 韩文 ----
    if pick["mean"] < 0.82 and available("ko"):
        big = np.array(img.resize((img.width * 2, img.height * 2), Image.LANCZOS).convert("RGB"))
        try:
            rr, mm, ll = _run_arr(big, "ko", min_score)
            r3 = make("ko", rr, mm, ll)
        except Exception:
            r3 = None
        if r3 and r3["mean"] > pick["mean"] + 0.02:
            results.append(r3)
            pick = _pick(results)

    _preferred = pick["lang"]

    # ---- 4) 放大重试 ----
    if pick["lo"] < 0.86:
        big = np.array(img.resize((img.width * 2, img.height * 2), Image.LANCZOS).convert("RGB"))
        try:
            rows2, mean2, lo2 = _run_arr(big, pick["lang"], min_score)
            if rows2 and lo2 > pick["lo"] + 0.02:
                return "\n".join(rows2), rows2, pick["lang"]
        except Exception:
            pass

    return pick["text"], pick["rows"], pick["lang"]


def unload_all() -> None:
    """释放所有已加载的 OCR 模型，把内存还给系统。"""
    import gc
    with _lock:
        _engines.clear()
    gc.collect()


def warm_up() -> None:
    """后台预热模型，避免第一次框选等太久。"""
    for k in ("zh",):
        try:
            _get_engine(k)
        except Exception:
            pass

def ocr_blocks(img: Image.Image, lang: str = "auto", min_score: float = 0.45) -> list:
    """返回段落块：[{rect:(x1,y1,x2,y2), text, lines:[...]}]，坐标基于图片。"""
    # 小图/小字容易糊：统一放大 2 倍再识别，坐标最后缩放回去
    scale = 2 if img.width * img.height < 1_600_000 else 1
    work = img if scale == 1 else img.resize((img.width * scale, img.height * scale), Image.LANCZOS)

    _text, _rows, used = ocr(work, lang, min_score)
    arr0 = np.array(work.convert("RGB"))
    items0 = None
    if items0 is not None:
        items = items0
    else:
        engine = _get_engine(used)
        result, _ = engine(arr0)
        items = [(box, text, float(score)) for box, text, score in (result or []) if score >= min_score]
    if not items:
        return []
    if scale != 1:
        items = [([(p[0] / scale, p[1] / scale) for p in box], text, score)
                 for box, text, score in items]

    lines = _line_groups(items)   # 每行：按 x 排序的若干框
    line_info = []
    for ln in lines:
        txt = _join_line(ln)
        if not txt:
            continue
        x1 = min(b["x"] for b in ln)
        x2 = max(b.get("x2", b["x"] + len(b["text"]) * 4) for b in ln)
        y1 = min(b["y"] - b["h"] / 2 for b in ln)
        y2 = max(b["y"] + b["h"] / 2 for b in ln)
        line_info.append({"text": txt, "rect": (x1, y1, x2, y2),
                          "h": y2 - y1, "y": (y1 + y2) / 2})

    line_info.sort(key=lambda x: x["y"])
    heights = sorted(l["h"] for l in line_info)
    med_h = heights[len(heights) // 2] if heights else 12

    # 把相邻行并成段落
    blocks, cur = [], [line_info[0]]
    for prev, nxt in zip(line_info, line_info[1:]):
        gap = nxt["rect"][1] - prev["rect"][3]
        same_left = abs(nxt["rect"][0] - cur[0]["rect"][0]) < med_h * 2.2
        if gap < med_h * 0.85 and same_left:
            cur.append(nxt)
        else:
            blocks.append(cur)
            cur = [nxt]
    blocks.append(cur)

    out = []
    for blk in blocks:
        x1 = min(l["rect"][0] for l in blk)
        y1 = min(l["rect"][1] for l in blk)
        x2 = max(l["rect"][2] for l in blk)
        y2 = max(l["rect"][3] for l in blk)
        joined = "".join(l["text"] for l in blk)
        cjk = sum(1 for ch in joined if "\u4e00" <= ch <= "\u9fff")
        latin = sum(1 for ch in joined if ch.isascii() and ch.isalpha())
        sep = " " if latin > cjk * 2 else ""
        text = sep.join(l["text"] for l in blk)
        hs = sorted(l["h"] for l in blk)
        line_h = hs[len(hs) // 2] if hs else (y2 - y1)
        out.append({"rect": (x1, y1, x2, y2), "text": text,
                    "lines": [l["text"] for l in blk], "model": used,
                    "line_h": line_h,
                    "line_rects": [tuple(l["rect"]) for l in blk]})

    # 混排页面里英文容易丢空格：按块用拉丁模型重认一次
    if available("latin"):
        for b in out:
            t = b["text"]
            st = _script_stats(t)
            latin_only = st["latin"] > 3 * (st["cjk"] + st["kana"] + st["hangul"])
            if latin_only and st["latin"] >= 6 and _space_ratio(t) < 0.10:
                x1, y1, x2, y2 = [int(v) for v in b["rect"]]
                pad = 1
                crop = img.crop((max(0, x1 - pad), max(0, y1 - pad),
                                 min(img.width, x2 + pad), min(img.height, y2 + pad)))
                crop = crop.resize((crop.width * 3, crop.height * 3), Image.LANCZOS)
                try:
                    rows3, mean3, _lo3 = _run_arr(np.array(crop.convert("RGB")), "latin", min_score)
                except Exception:
                    continue
                fixed = " ".join(rows3).strip()
                if fixed and _space_ratio(fixed) > _space_ratio(t):
                    b["text"] = fixed
    return out

