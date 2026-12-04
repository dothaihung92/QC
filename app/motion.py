"""Clip "Hoạt họa giải thích" (kiểu kênh giải thích công nghệ): nền tối, nhân vật + biểu tượng phẳng, mỗi cảnh MỘT hình ẩn dụ đơn giản
(cái cân, cổng kiểm tra, dây chuyền, trung tâm – vệ tinh, ô nhớ, thanh so sánh...). AI viết lời đọc dễ hiểu và THIẾT KẾ hình cho từng cảnh
(chọn bố cục + biểu tượng + nhãn ngắn); hình hiện ra đúng lúc giọng đọc nhắc tới, vật di chuyển / cân nghiêng / thanh dài ra.

Vẽ từng khung hình bằng Pillow rồi đẩy thẳng vào FFmpeg (không cần ảnh AI, chữ tiếng Việt luôn đúng dấu).
"""
import math
import re
import shutil
import subprocess
import os
from pathlib import Path

from PIL import Image, ImageDraw

from . import db, newsagent
from . import motionicons as MI
from . import video as V

SIZES = {"doc": (540, 960), "ngang": (960, 540)}
LAYOUTS = {
    "title": "Mở đầu / chốt ý: một biểu tượng lớn + tên (nodes: 1)",
    "pair": "Hai thứ nối với nhau, có vật chạy từ A sang B (nodes: 2; token = biểu tượng vật chạy)",
    "flow": "Dây chuyền 2–5 bước, vật đi lần lượt qua từng bước (nodes: 2–5; token)",
    "balance": "Cái cân hai bên, nghiêng về bên nặng hơn (nodes: 2; heavy = left | right | equal)",
    "gate": "Cổng kiểm tra: các vật đi tới cổng, vật hợp lệ qua, vật sai bị chặn (nodes: 2–4 vật; verdicts = [ok|bad...]; checker)",
    "hub": "Một trung tâm nối ra 3–6 thứ xung quanh (nodes[0] = trung tâm)",
    "grid": "Dãy ô số / ô dữ liệu (cells = ['7','42',...]; highlight = [chỉ số ô nổi bật]; nodes[0] = nhãn/biểu tượng đầu dãy, tùy chọn)",
    "compare": "Hai thanh so sánh (nodes: 2; values = [số 0-100, số 0-100]; unit)",
    "stack": "Các lớp xếp chồng (nodes: 2–5, từ trên xuống; highlight = [chỉ số lớp nổi bật])",
}
ALIASES = {"tax": "percent", "money": "coins", "user": "person", "company": "building", "bank": "building", "file": "document", "doc": "document",
           "report": "chart_bars", "graph": "chart_line", "time": "clock", "deadline": "clock", "security": "shield", "software": "terminal",
           "app": "terminal", "code": "terminal", "error": "bug", "fine": "warning", "penalty": "warning", "ok": "check", "yes": "check", "no": "cross",
           "customer": "boss", "client": "boss", "staff": "people", "team": "people", "office": "building", "tax_office": "building", "idea": "bulb",
           "email": "mail", "speed": "gauge", "fast": "rocket", "delete": "trash", "search": "magnifier", "approve": "stamp", "inspector": "worker",
           "accountant": "person", "cash": "banknote", "invoice_paper": "invoice", "data": "database", "pc": "computer"}
MAX_NODES = {"title": 1, "pair": 2, "flow": 5, "balance": 2, "gate": 4, "hub": 6, "grid": 1, "compare": 2, "stack": 5}
MIN_NODES = {"title": 1, "pair": 2, "flow": 2, "balance": 2, "gate": 2, "hub": 2, "grid": 0, "compare": 2, "stack": 2}

PROMPT = """Bạn là biên tập viên video HOẠT HỌA GIẢI THÍCH (kiểu kênh giải thích công nghệ trên YouTube: nền tối, nhân vật và biểu tượng phẳng, mỗi cảnh MỘT hình ẩn dụ đơn giản)
cho một công ty dịch vụ kế toán - thuế ở Việt Nam. Nhiệm vụ: biến nội dung dưới đây thành clip khoảng {seconds} giây, gồm đúng {n} cảnh, ĐƠN GIẢN – DỄ HIỂU cho người không chuyên.

LỜI ĐỌC ("narration"):
- Văn nói tiếng Việt thân thiện, câu ngắn, như đang giải thích cho người mới. Mỗi cảnh MỘT ý duy nhất, {lo}–{hi} từ (2–3 câu).
- Dùng ví dụ đời thường / phép ẩn dụ (cái cân, cổng kiểm tra, dây chuyền, băng chuyền, thùng rác, hộp quà...) để ý trừu tượng trở nên dễ thấy.
- Giữ ĐÚNG số liệu, mức thuế, ngày tháng, tên văn bản có trong nội dung; KHÔNG bịa thêm. Cảnh 1 nêu vấn đề / câu hỏi thú vị, cảnh cuối chốt lại việc cần nhớ.

HÌNH CHO TỪNG CẢNH (phần mềm sẽ tự vẽ theo mô tả của bạn):
- "layout": chọn 1 trong các bố cục sau (đổi bố cục giữa các cảnh, đừng lặp liên tục):
{layouts}
- "nodes": danh sách [{{"icon": "...", "label": "tối đa 3 từ tiếng Việt"}}] — "icon" CHỈ được lấy trong danh sách biểu tượng dưới đây.
- Tuỳ bố cục thêm: "token" (biểu tượng vật di chuyển, vd "invoice"), "heavy" (left/right/equal), "verdicts" (["ok","bad",...] cùng số với nodes), "checker" (biểu tượng người kiểm tra ở cổng, vd "worker"),
  "cells" (các ô số, tối đa 9), "highlight" (chỉ số bắt đầu từ 0), "values" (hai số 0–100) và "unit" (vd "%").
- "title": nhãn nhỏ ở đầu cảnh (tối đa 4 từ) hoặc "".
- "steps": chia lời đọc thành 2–4 đoạn liên tiếp; mỗi đoạn {{"say": "đoạn lời đọc (cắt nguyên văn từ narration, theo thứ tự)", "show": [chỉ số nodes bắt đầu từ 0 sẽ HIỆN RA khi đọc tới đoạn đó]}}. Mọi node phải xuất hiện trong một đoạn.
- Nhãn ngắn, KHÔNG chép nguyên câu; đúng tiếng Việt có dấu.

BIỂU TƯỢNG ĐƯỢC DÙNG (tên: ý nghĩa):
{icons}

Trả về DUY NHẤT JSON: {{"title": "tiêu đề clip ngắn", "description": "2-3 câu mô tả đăng kèm, không emoji, không link",
 "scenes": [{{"narration": "...", "title": "", "layout": "flow", "nodes": [{{"icon": "invoice", "label": "Hóa đơn"}}, {{"icon": "worker", "label": "Cơ quan thuế"}}], "token": "invoice",
 "steps": [{{"say": "...", "show": [0]}}, {{"say": "...", "show": [1]}}]}}]}}

NỘI DUNG:
{text}
"""


# ---------------------------------------------------------------- làm sạch kịch bản AI

def _icon(name) -> str:
    n = re.sub(r"[^a-z_]", "", str(name or "").lower().replace("-", "_").replace(" ", "_"))
    return n if n in MI.ICONS else ALIASES.get(n, "box")


def clean_motion(raw: dict) -> dict:
    """Kịch bản hình của một cảnh → dạng chuẩn (bố cục hợp lệ, đủ số node, biểu tượng có thật)."""
    raw = raw if isinstance(raw, dict) else {}
    layout = str(raw.get("layout", "")).strip().lower()
    nodes = []
    for nd in raw.get("nodes") or []:
        if isinstance(nd, str):
            nd = {"icon": nd, "label": ""}
        if isinstance(nd, dict):
            nodes.append({"icon": _icon(nd.get("icon")), "label": str(nd.get("label", "")).strip()[:30],
                          "color": nd.get("color") if nd.get("color") in MI.COLORS else ""})
    if layout not in LAYOUTS:
        layout = "flow" if len(nodes) >= 3 else "pair" if len(nodes) == 2 else "title"
    nodes = nodes[:MAX_NODES[layout]]
    if len(nodes) < MIN_NODES[layout]:                      # thiếu node: hạ xuống bố cục nhẹ hơn
        layout = "title" if len(nodes) <= 1 else "pair"
        nodes = nodes[:MAX_NODES[layout]]
    if not nodes and layout != "grid":
        nodes = [{"icon": "bulb", "label": "", "color": ""}]
    n = len(nodes)
    out = {"layout": layout, "nodes": nodes, "title": str(raw.get("title", "")).strip()[:40], "token": _icon(raw.get("token") or "document"),
           "checker": _icon(raw.get("checker") or "worker"),
           "heavy": raw.get("heavy") if raw.get("heavy") in ("left", "right", "equal") else "left"}
    v = raw.get("verdicts") or []
    out["verdicts"] = [("bad" if str(x).lower() in ("bad", "no", "false", "0", "sai") else "ok") for x in v][:n]
    while len(out["verdicts"]) < n:
        out["verdicts"].append("ok" if len(out["verdicts"]) % 2 == 0 else "bad")
    out["cells"] = [str(c).strip()[:5] for c in (raw.get("cells") or []) if str(c).strip()][:9]
    out["highlight"] = [int(h) for h in (raw.get("highlight") or []) if str(h).lstrip("-").isdigit()][:9]
    try:
        out["values"] = [max(0, min(100, float(x))) for x in (raw.get("values") or [40, 80])][:2]
    except (TypeError, ValueError):
        out["values"] = [40, 80]
    while len(out["values"]) < 2:
        out["values"].append(60)
    out["unit"] = str(raw.get("unit", ""))[:4]
    steps = []
    for st in raw.get("steps") or []:
        if isinstance(st, dict) and str(st.get("say", "")).strip():
            show = [int(k) for k in (st.get("show") or []) if str(k).lstrip("-").isdigit() and 0 <= int(k) < max(n, 1)]
            steps.append({"say": str(st["say"]).strip()[:300], "show": show})
    out["steps"] = steps[:5]
    return out


def clean_scenes_motion(scenes) -> list:
    """Danh sách cảnh AI → cảnh chuẩn của clip: {"type": "motion", "narration", "headline", "motion": {...}}."""
    out = []
    for s in scenes or []:
        if not isinstance(s, dict) or not str(s.get("narration", "")).strip():
            continue
        m = s.get("motion") if isinstance(s.get("motion"), dict) else s
        out.append({"type": "motion", "narration": str(s["narration"]).strip()[:900], "headline": str(m.get("title", s.get("headline", ""))).strip()[:40],
                    "motion": clean_motion(m)})
    return out[:40]


def make_script(text: str, seconds: int, cfg: dict) -> dict:
    seconds = seconds if seconds in (30, 45, 60, 120, 180) else 45
    n = {30: 5, 45: 7, 60: 9, 120: 16, 180: 24}[seconds]
    total = int(seconds * 2.6)
    per = total / n
    layouts = "\n".join(f'  • "{k}": {v}' for k, v in LAYOUTS.items())
    icons = "\n".join(f"  {k}: {v}" for k, v in MI.DESCRIPTIONS.items())
    prompt = PROMPT.format(seconds=seconds, n=n, lo=max(18, int(per * 0.75)), hi=int(per * 1.25), layouts=layouts, icons=icons, text=text[:12000])
    best = None
    for _ in range(2):
        try:
            out = newsagent.gemini_json(prompt, newsagent.get_config())
        except RuntimeError as e:
            if best:
                break
            raise V.VideoError(str(e)) from e
        scenes = clean_scenes_motion(out.get("scenes"))
        if scenes and (not best or len(scenes) > len(best[1])):
            best = (out, scenes)
        if len(scenes) >= n * 0.7:
            break
        prompt += f"\n\nLƯU Ý: bản trước chỉ có {len(scenes)} cảnh — viết lại ĐỦ {n} cảnh, mỗi cảnh một ý đơn giản khác nhau."
    if not best:
        raise V.VideoError("AI không trả về kịch bản hợp lệ, thử lại")
    out, scenes = best
    title = str(out.get("title", "")).strip()[:200]
    return {"title": title, "format": "motion", "format_name": "Hoạt họa giải thích (nhân vật + biểu tượng)",
            "description": str(out.get("description", "")).strip()[:1500], "scenes": scenes}


# ---------------------------------------------------------------- vẽ khung hình

def ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def lerp(a, b, k):
    return a + (b - a) * k


class Ctx:
    def __init__(self, size):
        self.W, self.H = size
        self.land = self.W >= self.H
        self.u = min(self.W, self.H)
        self.isz = int(self.u * 0.235)                         # cỡ biểu tượng chuẩn

    def font(self, k: float, black=False):
        return V._font(max(10, int(self.u * k)), bold=True, black=black)

    def text(self, text: str, k: float = 0.04, color=MI.WHITE, maxw=None, black=False, align="center"):
        """Ảnh chữ (RGBA), tự xuống dòng theo bề rộng tối đa."""
        f = self.font(k, black)
        d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        maxw = maxw or int(self.u * 0.42)
        lines = V._wrap(d, text, f, maxw) or [""]
        lh = int(f.size * 1.25)
        w = max(int(d.textlength(ln, font=f)) for ln in lines) + 6
        im = Image.new("RGBA", (w, lh * len(lines) + 4), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for i, ln in enumerate(lines):
            tw = d.textlength(ln, font=f)
            d.text(((w - tw) / 2 if align == "center" else 0, i * lh + lh / 2), ln, font=f, fill=color + (255,), anchor="lm")
        return im


class Item:
    """Một phần tử của cảnh: ảnh tĩnh hiện dần từ t_in, hoặc render(t) → (ảnh, cx, cy) | None cho phần tử chuyển động."""
    def __init__(self, img=None, x=0, y=0, t_in=0.0, render=None, fx="fade", z=0):
        self.img, self.x, self.y, self.t_in, self.render, self.fx, self.z = img, x, y, t_in, render, fx, z


def _fade(img: Image.Image, a: float) -> Image.Image:
    if a >= 0.999:
        return img
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lambda v: int(v * a)))
    return out


def draw_items(base: Image.Image, items: list, t: float):
    for it in sorted(items, key=lambda i: i.z):
        if t < it.t_in:
            continue
        if it.render is not None:
            r = it.render(t)
            if r is None:
                continue
            img, cx, cy = r
        else:
            k = ease((t - it.t_in) / 0.38)
            img, cx, cy = it.img, it.x, it.y
            if k < 1.0:
                if it.fx == "pop":
                    s = 0.55 + 0.45 * k + 0.12 * math.sin(k * math.pi)
                    img = img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.BILINEAR)
                else:
                    cy = cy + (1 - k) * 16
                img = _fade(img, k)
        base.paste(img, (int(cx - img.width / 2), int(cy - img.height / 2)), img)


def _labeled(ctx: Ctx, nd: dict, size: int, label_k=0.036):
    """Biểu tượng + nhãn bên dưới thành một ảnh."""
    ic = MI.icon(nd["icon"], size, MI.COLORS.get(nd.get("color")) if nd.get("color") else None)
    if not nd.get("label"):
        return ic
    tx = ctx.text(nd["label"], label_k, MI.WHITE, maxw=int(size * 1.9))
    im = Image.new("RGBA", (max(size, tx.width), size + tx.height + 6), (0, 0, 0, 0))
    im.paste(ic, ((im.width - size) // 2, 0), ic)
    im.paste(tx, ((im.width - tx.width) // 2, size + 6), tx)
    return im


def _arrow(p0, p1, color=MI.LINE, w=4, dashed=False, head=14):
    """Mũi tên từ p0 đến p1 → (ảnh RGBA, tâm x, tâm y)."""
    x0, y0, x1, y1 = p0[0], p0[1], p1[0], p1[1]
    pad = head + w + 2
    bx0, by0 = min(x0, x1) - pad, min(y0, y1) - pad
    W, H = int(abs(x1 - x0) + 2 * pad), int(abs(y1 - y0) + 2 * pad)
    im = Image.new("RGBA", (max(W, 4), max(H, 4)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ln = math.hypot(x1 - x0, y1 - y0) or 1
    ux, uy = (x1 - x0) / ln, (y1 - y0) / ln
    ex, ey = x1 - ux * head * 0.6, y1 - uy * head * 0.6
    if dashed:
        n = int(ln // 14)
        for k in range(n):
            a = (k * 14, k * 14 + 8)
            d.line([(x0 - bx0 + ux * a[0], y0 - by0 + uy * a[0]), (x0 - bx0 + ux * a[1], y0 - by0 + uy * a[1])], fill=color + (255,), width=w)
    else:
        d.line([(x0 - bx0, y0 - by0), (ex - bx0, ey - by0)], fill=color + (255,), width=w)
    px, py = -uy, ux
    d.polygon([(x1 - bx0, y1 - by0), (x1 - ux * head - px * head * 0.55 - bx0, y1 - uy * head - py * head * 0.55 - by0),
               (x1 - ux * head + px * head * 0.55 - bx0, y1 - uy * head + py * head * 0.55 - by0)], fill=color + (255,))
    return im, bx0 + im.width / 2, by0 + im.height / 2


def _axis(ctx: Ctx, n: int):
    """Vị trí n node theo trục chính (ngang với khung ngang, dọc với khung dọc)."""
    if n == 1:
        return [(ctx.W / 2, ctx.H * 0.5)]
    if ctx.land:
        m = ctx.W * 0.15
        return [(m + (ctx.W - 2 * m) * k / (n - 1), ctx.H * 0.5) for k in range(n)]
    m = ctx.H * 0.2
    return [(ctx.W / 2, m + (ctx.H - 2 * m) * k / (n - 1)) for k in range(n)]


def _isize(ctx: Ctx, n: int) -> int:
    return int(ctx.isz * (1.0 if n <= 3 else 0.85 if n == 4 else 0.74)) if ctx.land else int(ctx.isz * (0.95 if n <= 3 else 0.8))


# ---- bố cục -----------------------------------------------------------------------------------------

def L_title(ctx, m, rt, dur):
    nd = m["nodes"][0]
    ic = MI.icon(nd["icon"], int(ctx.isz * 1.6), MI.COLORS.get(nd.get("color")) if nd.get("color") else None)
    items = [Item(ic, ctx.W / 2, ctx.H * 0.42, rt[0], fx="pop")]
    if nd["label"]:
        items.append(Item(ctx.text(nd["label"], 0.075, MI.WHITE, maxw=int(ctx.W * 0.8), black=True), ctx.W / 2, ctx.H * 0.7, rt[0] + 0.2))
    return items


def _move(img, pts, t0, t1):
    """Vật chuyển động thẳng từ pts[0] đến pts[1] trong [t0, t1] (trước t0 đứng ở đầu, sau t1 đứng ở cuối)."""
    def r(t):
        k = ease((t - t0) / max(0.05, t1 - t0))
        return img, lerp(pts[0][0], pts[1][0], k), lerp(pts[0][1], pts[1][1], k)
    return r


def L_pair(ctx, m, rt, dur):
    nodes = m["nodes"]
    if ctx.land:
        pos = [(ctx.W * 0.2, ctx.H * 0.48), (ctx.W * 0.8, ctx.H * 0.48)]
    else:
        pos = [(ctx.W * 0.5, ctx.H * 0.25), (ctx.W * 0.5, ctx.H * 0.75)]
    sz = int(ctx.isz * 1.2)
    items = [Item(_labeled(ctx, nd, sz), pos[k][0], pos[k][1], rt[k], fx="pop") for k, nd in enumerate(nodes)]
    off = sz * 0.8
    a = (pos[0][0] + (off if ctx.land else 0), pos[0][1] + (0 if ctx.land else off))
    b = (pos[1][0] - (off if ctx.land else 0), pos[1][1] - (0 if ctx.land else off))
    im, cx, cy = _arrow(a, b, MI.LINE, 4, dashed=True)
    items.append(Item(im, cx, cy, rt[1] - 0.2, z=-1))
    tok = MI.icon(m["token"], int(sz * 0.5))
    t0 = rt[1] + 0.1
    items.append(Item(None, 0, 0, t0, render=_move(tok, (a, b), t0, min(dur - 0.3, t0 + 1.6)), z=2))
    return items


def L_flow(ctx, m, rt, dur):
    nodes, n = m["nodes"], len(m["nodes"])
    pos, sz = _axis(ctx, n), _isize(ctx, n)
    items = [Item(_labeled(ctx, nd, sz), pos[k][0], pos[k][1], rt[k], fx="pop") for k, nd in enumerate(nodes)]
    for k in range(1, n):
        d = sz * 0.75
        ux, uy = (1, 0) if ctx.land else (0, 1)
        a = (pos[k - 1][0] + ux * d, pos[k - 1][1] + uy * d - (0 if ctx.land else 0))
        b = (pos[k][0] - ux * d, pos[k][1] - uy * d)
        im, cx, cy = _arrow(a, b, MI.LINE, 4)
        items.append(Item(im, cx, cy, rt[k] - 0.15, z=-1))
    tok = MI.icon(m["token"], int(sz * 0.42))

    def tokrender(t):
        if t < rt[0] + 0.3:
            return None
        k = 0
        for j in range(1, n):
            if t >= rt[j]:
                k = j
        if k == 0:
            return tok, pos[0][0], pos[0][1] - sz * 0.62
        p = ease((t - rt[k]) / 0.7)
        x = lerp(pos[k - 1][0], pos[k][0], p)
        y = lerp(pos[k - 1][1], pos[k][1], p) - sz * 0.62
        return tok, x, y
    items.append(Item(None, 0, 0, rt[0] + 0.3, render=tokrender, z=2))
    return items


def L_balance(ctx, m, rt, dur):
    cx, cy = ctx.W / 2, ctx.H * (0.36 if ctx.land else 0.4)
    arm = ctx.W * (0.3 if ctx.land else 0.34)
    sz = int(ctx.isz * (0.85 if ctx.land else 0.7))
    heavy = m["heavy"]
    final = {"left": 11.0, "right": -11.0, "equal": 0.0}[heavy]      # độ nghiêng cuối (dương = nghiêng xuống bên trái)
    t_tilt = max(rt) + 0.5
    beam_w, beam_h = int(arm * 2 + 30), 14
    beam = Image.new("RGBA", (beam_w, beam_h), (0, 0, 0, 0))
    ImageDraw.Draw(beam).rounded_rectangle((0, 0, beam_w - 1, beam_h - 1), radius=7, fill=MI.LINE + (255,))

    def angle(t):
        return lerp(0.0, final, ease((t - t_tilt) / 0.9)) if heavy != "equal" else 0.0
    items = []
    stand = Image.new("RGBA", (24, int(ctx.H * 0.5)), (0, 0, 0, 0))
    ImageDraw.Draw(stand).polygon([(12, 0), (24, stand.height), (0, stand.height)], fill=MI.PANEL2 + (255,))
    items.append(Item(stand, cx, cy + stand.height / 2, 0.0, z=-2))
    base = Image.new("RGBA", (int(arm * 0.9), 16), (0, 0, 0, 0))
    ImageDraw.Draw(base).rounded_rectangle((0, 0, base.width - 1, 15), radius=8, fill=MI.PANEL2 + (255,))
    items.append(Item(base, cx, cy + stand.height + 4, 0.0, z=-2))
    items.append(Item(None, 0, 0, 0.0, render=lambda t: (beam.rotate(angle(t), expand=True, resample=Image.BICUBIC), cx, cy), z=0))
    for k, nd in enumerate(m["nodes"][:2]):
        sgn = -1 if k == 0 else 1
        pan = _labeled(ctx, nd, sz)

        def pr(t, sgn=sgn, pan=pan, k=k):
            if t < rt[k]:
                return None
            a = math.radians(angle(t))
            ex, ey = cx + sgn * arm * math.cos(a), cy - sgn * arm * math.sin(a)     # đầu đòn cân (góc dương: bên trái hạ xuống)
            drop = ease((t - rt[k]) / 0.4)
            ey2 = ey + 34 + sz * 0.5
            img = _fade(pan, drop)
            return img, ex, ey2 - (1 - drop) * 20
        items.append(Item(None, 0, 0, rt[k], render=pr, z=1))

        def string(t, sgn=sgn, k=k):
            if t < rt[k]:
                return None
            a = math.radians(angle(t))
            ex, ey = cx + sgn * arm * math.cos(a), cy - sgn * arm * math.sin(a)
            im = Image.new("RGBA", (8, 36), (0, 0, 0, 0))
            ImageDraw.Draw(im).line([(4, 0), (4, 36)], fill=MI.LINE + (255,), width=3)
            return im, ex, ey + 18
        items.append(Item(None, 0, 0, rt[k], render=string, z=0))
    pv = MI.icon("gear", 34, None)
    items.append(Item(pv, cx, cy, 0.0, z=3))
    return items


def L_gate(ctx, m, rt, dur):
    n = len(m["nodes"])
    sz = int(ctx.isz * (0.6 if n >= 3 else 0.75))
    gate_sz = int(ctx.isz * 1.35)
    if ctx.land:
        gx, gy = ctx.W * 0.58, ctx.H * 0.5
        start = lambda k: (ctx.W * 0.1, ctx.H * (0.52 + (k - (n - 1) / 2) * 0.23))        # noqa: E731
        stop = lambda k: (gx - gate_sz * 0.75, start(k)[1])                              # noqa: E731
        out = lambda k: (ctx.W * 0.9, start(k)[1])                                       # noqa: E731
    else:
        gx, gy = ctx.W * 0.5, ctx.H * 0.55
        start = lambda k: (ctx.W * (0.5 + (k - (n - 1) / 2) * 0.27), ctx.H * 0.14)       # noqa: E731
        stop = lambda k: (start(k)[0], gy - gate_sz * 0.8)                               # noqa: E731
        out = lambda k: (start(k)[0], ctx.H * 0.92)                                      # noqa: E731
    items = [Item(MI.icon("gate", gate_sz), gx, gy, 0.0, fx="pop", z=0)]
    ck = MI.icon(m["checker"], int(ctx.isz * 0.8))
    items.append(Item(ck, gx + (0 if not ctx.land else 0), gy - gate_sz * 0.95 if ctx.land else gy + gate_sz * 0.9, 0.3, fx="pop"))
    badge_ok, badge_bad = MI.icon("check", int(sz * 0.45)), MI.icon("cross", int(sz * 0.45))
    for k, nd in enumerate(m["nodes"]):
        img = _labeled(ctx, nd, sz, 0.03)
        ok = m["verdicts"][k] == "ok"
        t0 = rt[k]
        t_stop = t0 + 0.9
        t_pass = t_stop + 0.8

        def rend(t, k=k, img=img, ok=ok, t0=t0, t_stop=t_stop, t_pass=t_pass):
            a, b, c = start(k), stop(k), out(k)
            if t < t_stop:
                p = ease((t - t0) / 0.9)
                x, y = lerp(a[0], b[0], p), lerp(a[1], b[1], p)
            elif ok and t >= t_pass:
                p = ease((t - t_pass) / 0.9)
                x, y = lerp(b[0], c[0], p), lerp(b[1], c[1], p)
            else:
                x, y = b
            im = img
            if t >= t_stop + 0.25:                                                      # dấu ✓ / ✗ sau khi kiểm tra
                comp = img.copy()
                bd = badge_ok if ok else badge_bad
                comp.paste(bd, (comp.width - bd.width, 0), bd)
                if not ok:
                    comp = _fade(comp, 0.55)
                im = comp
            return im, x, y
        items.append(Item(None, 0, 0, t0, render=rend, z=2))
    return items


def L_hub(ctx, m, rt, dur):
    nodes = m["nodes"]
    cx, cy = ctx.W / 2, ctx.H * 0.5
    big = int(ctx.isz * 1.25)
    items = [Item(_labeled(ctx, nodes[0], big), cx, cy, rt[0], fx="pop", z=1)]
    sats = nodes[1:]
    n = len(sats)
    rx, ry = (ctx.W * 0.36, ctx.H * 0.34) if ctx.land else (ctx.W * 0.34, ctx.H * 0.3)
    sz = int(ctx.isz * (0.78 if n <= 4 else 0.66))
    for k, nd in enumerate(sats):
        ang = -math.pi / 2 + 2 * math.pi * k / n
        sx, sy = cx + rx * math.cos(ang), cy + ry * math.sin(ang)
        t0 = rt[k + 1]
        items.append(Item(_labeled(ctx, nd, sz, 0.032), sx, sy, t0, fx="pop", z=1))
        d0 = big * 0.62
        ux, uy = sx - cx, sy - cy
        ln = math.hypot(ux, uy) or 1
        a = (cx + ux / ln * d0, cy + uy / ln * d0)
        b = (sx - ux / ln * sz * 0.8, sy - uy / ln * sz * 0.8)
        im, lx, ly = _arrow(a, b, MI.LINE, 3, dashed=True, head=10)
        items.append(Item(im, lx, ly, t0 - 0.2, z=0))
        pulse = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        ImageDraw.Draw(pulse).ellipse((0, 0, 15, 15), fill=MI.TEAL + (255,))

        def pr(t, a=a, b=b, t0=t0, pulse=pulse):
            ph = ((t - t0 - 0.3) % 1.6) / 1.6
            return pulse, lerp(a[0], b[0], ph), lerp(a[1], b[1], ph)
        items.append(Item(None, 0, 0, t0 + 0.3, render=pr, z=2))
    return items


def L_grid(ctx, m, rt, dur):
    cells = m["cells"] or ["1", "2", "3", "4", "5"]
    n = len(cells)
    cols = n if ctx.land else min(n, 3)
    rows = (n + cols - 1) // cols
    cw = int(min(ctx.W * 0.82 / cols, ctx.u * 0.17))
    gap = int(cw * 0.14)
    total_w = cols * cw + (cols - 1) * gap
    x0 = (ctx.W - total_w) / 2 + cw / 2
    y0 = ctx.H * (0.56 if ctx.land else 0.5) - (rows - 1) * (cw + gap) / 2
    items = []
    if m["nodes"] and m["nodes"][0].get("icon"):
        nd = m["nodes"][0]
        items.append(Item(_labeled(ctx, nd, int(ctx.isz * 0.85)), ctx.W / 2 if not ctx.land else ctx.W * 0.5, ctx.H * 0.2 if ctx.land else ctx.H * 0.14, rt[0], fx="pop"))
    hi = set(m["highlight"])
    for k, txt in enumerate(cells):
        im = Image.new("RGBA", (cw, cw), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        on = k in hi
        d.rounded_rectangle((0, 0, cw - 1, cw - 1), radius=int(cw * 0.18), fill=MI.PANEL2 + (255,), outline=(MI.ORANGE if on else MI.LINE) + (255,), width=3 if on else 2)
        f = ctx.font(0.05 if len(txt) < 4 else 0.04, black=on)
        d.text((cw / 2, cw / 2), txt, font=f, fill=(MI.YELLOW if on else MI.WHITE) + (255,), anchor="mm")
        r, c = divmod(k, cols)
        t = rt[0] + 0.3 + (max(rt) - rt[0] + 1.2) * k / max(1, n)
        items.append(Item(im, x0 + c * (cw + gap), y0 + r * (cw + gap), t, fx="pop"))
    return items


def L_compare(ctx, m, rt, dur):
    nodes, vals = m["nodes"], m["values"]
    barw = ctx.W * (0.5 if ctx.land else 0.4)
    bh = int(ctx.u * 0.08)
    sz = int(ctx.isz * 0.8)
    ys = [ctx.H * 0.36, ctx.H * 0.64] if ctx.land else [ctx.H * 0.33, ctx.H * 0.62]
    items = []
    x_icon = ctx.W * (0.16 if ctx.land else 0.2)
    x_bar = ctx.W * (0.3 if ctx.land else 0.3)
    for k, nd in enumerate(nodes[:2]):
        items.append(Item(_labeled(ctx, nd, sz, 0.03), x_icon, ys[k], rt[k], fx="pop"))
        col = (MI.TEAL, MI.ORANGE)[k]
        t0 = rt[k] + 0.3
        frac = vals[k] / 100.0
        txt = f"{int(vals[k])}{m['unit']}"
        tim = ctx.text(txt, 0.05, MI.WHITE, black=True)

        def bar(t, k=k, col=col, t0=t0, frac=frac, tim=tim):
            g = ease((t - t0) / 1.2)
            w = max(2, int(barw * frac * g))
            im = Image.new("RGBA", (int(barw) + 120, bh + 8), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 4, int(barw), bh + 4), radius=bh // 2, fill=MI.PANEL2 + (255,))
            d.rounded_rectangle((0, 4, w, bh + 4), radius=bh // 2, fill=col + (255,))
            if g > 0.6:
                im.paste(tim, (int(barw) + 12, (bh + 8 - tim.height) // 2), tim)
            return im, x_bar + im.width / 2, ys[k]
        items.append(Item(None, 0, 0, t0, render=bar, z=1))
    return items


def L_stack(ctx, m, rt, dur):
    nodes, n = m["nodes"], len(m["nodes"])
    lh = int(ctx.u * (0.15 if n <= 3 else 0.12))
    w = int(ctx.W * (0.5 if ctx.land else 0.72))
    gap = int(lh * 0.18)
    total = n * lh + (n - 1) * gap
    y0 = ctx.H * 0.5 - total / 2 + lh / 2
    hi = set(m["highlight"])
    items = []
    for k, nd in enumerate(nodes):
        im = Image.new("RGBA", (w, lh), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        on = k in hi
        d.rounded_rectangle((0, 0, w - 1, lh - 1), radius=int(lh * 0.22), fill=MI.PANEL2 + (255,), outline=(MI.ORANGE if on else MI.LINE) + (255,), width=3 if on else 2)
        ic = MI.icon(nd["icon"], int(lh * 0.7), MI.COLORS.get(nd.get("color")) if nd.get("color") else None)
        im.paste(ic, (int(lh * 0.2), int(lh * 0.15)), ic)
        tx = ctx.text(nd["label"], 0.042, MI.YELLOW if on else MI.WHITE, maxw=int(w - lh * 1.2), align="left")
        im.paste(tx, (int(lh * 1.05), (lh - tx.height) // 2), tx)
        items.append(Item(im, ctx.W / 2, y0 + k * (lh + gap), rt[k], fx="pop"))
    return items


BUILD = {"title": L_title, "pair": L_pair, "flow": L_flow, "balance": L_balance, "gate": L_gate, "hub": L_hub, "grid": L_grid, "compare": L_compare, "stack": L_stack}


# ---------------------------------------------------------------- thời điểm hiện hình theo lời đọc

def reveal_times(n: int, steps: list, word_t: list, dur: float) -> list:
    """rt[k] = giây node k hiện ra: theo đoạn lời đọc (steps) được căn với giọng đọc; thiếu thì chia đều."""
    rt = [None] * max(n, 1)
    N = len(word_t)
    if steps and N:
        counts = [max(1, len(V.clean_tts_text(s["say"]).split())) for s in steps]
        total, acc = sum(counts), 0
        for s, c in zip(steps, counts):
            t = word_t[min(N - 1, int(acc / total * N))]
            for k in s["show"]:
                if rt[k] is None:
                    rt[k] = max(0.2, t - 0.1)
            acc += c
    last = 0.2
    span = max(0.8, dur * 0.5)
    for k in range(len(rt)):
        if rt[k] is None:
            rt[k] = max(last + 0.5, 0.25 + span * k / max(1, len(rt) - 1)) if k else 0.25
        rt[k] = min(rt[k], max(0.3, dur - 1.2))
        last = rt[k]
    return rt


def scene_frames(work: Path, i: int, size, dur: float, items: list, title_img, voice: Path):
    """Vẽ từng khung hình → FFmpeg (ghép giọng đọc) → scene{i}.mp4."""
    W, H = size
    n = int(math.ceil(dur * V.FPS))
    bg = Image.new("RGB", size, MI.BG)
    out = work / f"scene{i}.mp4"
    log = open(work / f"ff{i}.log", "wb")
    cmd = [V.ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(V.FPS), "-i", "-",
           "-i", str(voice), "-filter_complex", f"[1:a]apad,atrim=duration={dur:.3f}[a]", "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "22", "-pix_fmt", "yuv420p", "-r", str(V.FPS), "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2", "-frames:v", str(n), str(out)]
    kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=log, **kw)
    try:
        for f in range(n):
            t = f / V.FPS
            fr = bg.copy()
            if title_img is not None:
                draw_items(fr, [Item(title_img, W / 2, H * 0.08, 0.1)], t)
            draw_items(fr, items, t)
            if t > dur - 0.25:                                   # mờ dần cuối cảnh (cảnh sau hiện lên từ nền)
                fr = Image.blend(fr, bg, min(1.0, (t - (dur - 0.25)) / 0.25 * 0.85))
            p.stdin.write(fr.tobytes())
        p.stdin.close()
    except BrokenPipeError:
        pass
    rc = p.wait()
    log.close()
    if rc != 0 or not out.exists():
        tail = (work / f"ff{i}.log").read_text(errors="ignore")[-300:]
        raise V.VideoError(f"Cảnh {i + 1}: FFmpeg lỗi — {tail}")


def render(video_id: int):
    v = db.video_get(video_id)
    cfg = V.get_config()
    scenes = clean_scenes_motion(v["scenes"])
    if not scenes:
        raise V.VideoError("Kịch bản chưa có cảnh nào")
    fmt = (v.get("options") or {}).get("format") or cfg["format"]
    size = SIZES.get(fmt, SIZES["ngang"])
    ctx = Ctx(size)
    work = V.VIDEO_DIR / str(video_id)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)

    def step(msg):
        db.video_update(video_id, progress=msg)
        V._log(msg)
    style = V.STYLES[cfg["tts_style"]][1]
    durations, total = [], len(scenes)
    for i, sc in enumerate(scenes):
        step(f"Cảnh {i + 1}/{total}: giọng đọc")
        used = V.tts(sc["narration"], cfg["voice"], min(cfg["rate"], 4), work / f"voice{i}.mp3", style)
        if used != V.VOICES.get(cfg["voice"], "").split(" — ")[0]:
            V._log(f"Cảnh {i + 1}: giọng đã chọn lỗi, đã dùng giọng {used}")
        voice_len = V.media_duration(work / f"voice{i}.mp3")
        dur = math.ceil((voice_len + 0.6) * V.FPS) / V.FPS
        m = sc["motion"]
        words = V.clean_tts_text(sc["narration"]).split()
        try:
            word_t = V.align_words(words, work / f"voice{i}.mp3", voice_len)
        except Exception:  # noqa: BLE001
            word_t = [voice_len * k / max(1, len(words)) for k in range(len(words))]
        rt = reveal_times(len(m["nodes"]), m["steps"], word_t, dur)
        step(f"Cảnh {i + 1}/{total}: vẽ hình ({m['layout']})")
        items = BUILD[m["layout"]](ctx, m, rt, dur)
        title_img = ctx.text(m["title"], 0.042, MI.TEAL, maxw=int(ctx.W * 0.8), black=True) if m["title"] else None
        scene_frames(work, i, size, dur, items, title_img, work / f"voice{i}.mp3")
        durations.append(dur)
    music = None
    if cfg["music"] and V._music_files():
        import random
        music = random.choice(V._music_files())
    step("Ghép các cảnh" + (" + nhạc nền" if music else ""))
    out = work / "clip.mp4"
    V.join_scenes(work, durations, out, music, 0.0, ["fade"])
    for p in work.iterdir():
        if p != out:
            p.unlink(missing_ok=True)
    length = sum(durations)
    db.video_update(video_id, status="done", path=str(out), duration=round(length, 1), progress="", error="")
    db.log("video", f"Đã dựng clip hoạt họa #{video_id}: {v['title']} ({length:.0f}s)")
    V._log("✅ Xong clip")
