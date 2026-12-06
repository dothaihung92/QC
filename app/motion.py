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

# Giao diện (chủ đề màu) — mỗi bài viết một giao diện khác nhau: nền chuyển màu + vầng sáng + màu nhấn (a1 = đường nối/tiêu đề/từ khóa, a2 = điểm nhấn thứ hai).
THEMES = {
    "ocean": {"bg": ((14, 24, 40), (8, 12, 22)), "glow": ((40, 120, 210), (30, 190, 175)), "a1": (86, 196, 232), "a2": (244, 176, 74), "tile": (22, 34, 52), "border": (52, 84, 118), "mood": "tài chính, thuế, doanh nghiệp, quy định, tin cậy"},
    "sunset": {"bg": ((30, 18, 36), (15, 10, 22)), "glow": ((226, 92, 112), (244, 152, 62)), "a1": (246, 132, 98), "a2": (252, 204, 96), "tile": (42, 27, 50), "border": (92, 58, 100), "mood": "thay đổi, ưu đãi, nhắc nhở, tin nóng"},
    "forest": {"bg": ((10, 26, 24), (7, 15, 15)), "glow": ((40, 172, 112), (164, 212, 72)), "a1": (98, 216, 152), "a2": (240, 204, 84), "tile": (18, 42, 38), "border": (44, 96, 80), "mood": "tăng trưởng, tiết kiệm, bền vững, hướng dẫn từng bước"},
    "royal": {"bg": ((20, 15, 42), (10, 8, 24)), "glow": ((124, 82, 232), (232, 172, 72)), "a1": (172, 134, 255), "a2": (248, 198, 94), "tile": (31, 25, 62), "border": (80, 66, 134), "mood": "công nghệ, phần mềm, chuyển đổi số, cao cấp"},
    "ember": {"bg": ((30, 15, 12), (15, 8, 8)), "glow": ((232, 82, 52), (252, 162, 52)), "a1": (255, 140, 86), "a2": (255, 210, 102), "tile": (46, 27, 22), "border": (108, 62, 50), "mood": "rủi ro, phạt, cảnh báo, hạn chót gấp"},
    "mono": {"bg": ((19, 20, 26), (14, 15, 19)), "glow": ((72, 84, 118), (116, 72, 62)), "a1": (226, 124, 78), "a2": (110, 184, 232), "tile": (28, 30, 38), "border": (52, 56, 70), "mood": "giải thích kỹ thuật, trung tính"},
}


class _Theme:
    """Giao diện đang dùng (đặt bằng set_theme trước khi dựng clip)."""
    name = "mono"
    bg0 = bg1 = glow0 = glow1 = a1 = a2 = tile = tile2 = border = (0, 0, 0)
    deco = "dots"


THEME = _Theme()


def pick_theme(name: str = "", seed: str = "") -> str:
    """Tên giao diện hợp lệ: theo AI chọn; không có thì chọn theo nội dung bài (cùng bài → cùng giao diện, khác bài → khác giao diện)."""
    name = str(name or "").strip().lower()
    if name in THEMES:
        return name
    keys = list(THEMES)
    return keys[sum(ord(c) * (i + 1) for i, c in enumerate(str(seed))) % len(keys)]


def set_theme(name: str, seed: str = ""):
    name = pick_theme(name, seed)
    t = THEMES[name]
    THEME.name = name
    THEME.bg0, THEME.bg1 = t["bg"]
    THEME.glow0, THEME.glow1 = t["glow"]
    THEME.a1, THEME.a2, THEME.tile, THEME.border = t["a1"], t["a2"], t["tile"], t["border"]
    THEME.tile2 = tuple(min(255, int(c * 1.35) + 6) for c in t["tile"])
    THEME.deco = ("dots", "diag", "grid")[sum(ord(c) for c in (str(seed) + name)) % 3]            # kiểu hoa văn nền cũng khác theo bài
    MI.TILE["fill"], MI.TILE["border"] = t["tile"], t["border"]


set_theme("mono")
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
    "stat": "MỘT CON SỐ LỚN chạy đếm lên trong vòng tròn tiến độ (nodes: 1 = biểu tượng + nhãn; number = \"30\" chỉ chữ số; unit = \"%\" hoặc \"triệu\"...) — dùng khi bài nhấn mạnh mức thuế, tỷ lệ, số tiền, hạn nộp",
    "graph": "SƠ ĐỒ nút nối bằng đường cong mảnh như bản vẽ kiến trúc (nodes: 3–6; links = [{\"from\":0,\"to\":1,\"kind\":\"flow|talk|bad\"}]; kind bad = đường bị cản, hiện các dấu ✗) — ƯU TIÊN dùng khi giải thích quan hệ giữa nhiều thứ",
}
ALIASES = {"tax": "percent", "money": "coins", "user": "person", "company": "building", "bank": "building", "file": "document", "doc": "document",
           "report": "chart_bars", "graph": "chart_line", "time": "clock", "deadline": "clock", "security": "shield", "software": "terminal",
           "app": "terminal", "code": "terminal", "error": "bug", "fine": "warning", "penalty": "warning", "ok": "check", "yes": "check", "no": "cross",
           "customer": "boss", "client": "boss", "staff": "people", "team": "people", "office": "building", "tax_office": "building", "idea": "bulb",
           "email": "mail", "speed": "gauge", "fast": "rocket", "delete": "trash", "search": "magnifier", "approve": "stamp", "inspector": "worker",
           "accountant": "person", "cash": "banknote", "invoice_paper": "invoice", "data": "database", "pc": "computer",
           "law": "scroll", "regulation": "scroll", "decree": "scroll", "goal": "target", "deal": "handshake", "contract": "handshake", "announce": "megaphone", "global": "globe",
           "import": "airplane", "export": "airplane", "household": "house", "id": "id_card", "tax_code": "id_card", "wait": "hourglass", "urgent": "fire", "like": "thumbs_up"}
MAX_NODES = {"title": 1, "pair": 2, "flow": 5, "balance": 2, "gate": 4, "hub": 6, "grid": 1, "compare": 2, "stack": 5, "graph": 6, "stat": 1}
MIN_NODES = {"title": 1, "pair": 2, "flow": 2, "balance": 2, "gate": 2, "hub": 2, "grid": 0, "compare": 2, "stack": 2, "graph": 3, "stat": 1}

PROMPT = """Bạn là biên tập viên video HOẠT HỌA GIẢI THÍCH (kiểu kênh giải thích công nghệ trên YouTube: nền tối, nhân vật và biểu tượng phẳng, mỗi cảnh MỘT hình ẩn dụ đơn giản)
cho một công ty dịch vụ kế toán - thuế ở Việt Nam. Nhiệm vụ: biến nội dung dưới đây thành clip khoảng {seconds} giây, gồm đúng {n} cảnh, ĐƠN GIẢN – DỄ HIỂU cho người không chuyên.

LỜI ĐỌC ("narration"):
- Văn nói tiếng Việt thân thiện, câu ngắn, như đang giải thích cho người mới. Mỗi cảnh MỘT ý duy nhất, {lo}–{hi} từ (2–3 câu).
- BÁM SÁT BÀI VIẾT (quan trọng nhất): chỉ nói những gì NỘI DUNG có; đi đúng THỨ TỰ các ý của bài, từ đầu đến cuối, phủ hết các ý chính; dùng đúng tên riêng, thuật ngữ, số liệu, mức thuế, ngày tháng, tên văn bản trong bài. KHÔNG thêm ví dụ, số liệu, nhận định hay kết luận mà bài không viết; KHÔNG đổi ý.
- Mỗi cảnh có "source": trích NGUYÊN VĂN một câu / cụm ngắn (≤ 25 từ) trong NỘI DUNG mà cảnh đó dựa vào. Cảnh 1 nêu vấn đề của bài, cảnh cuối chốt lại ý cần nhớ theo bài.

HÌNH CHO TỪNG CẢNH (phần mềm sẽ tự vẽ theo mô tả của bạn):
- "layout": chọn 1 trong các bố cục sau (đổi bố cục giữa các cảnh, đừng lặp liên tục):
{layouts}
- "nodes": danh sách [{{"icon": "...", "label": "tối đa 3 từ tiếng Việt", "note": "câu nói ngắn của nhân vật (tùy chọn)"}}] — "icon" CHỈ được lấy trong danh sách biểu tượng dưới đây. Mỗi node là MỘT đối tượng CÓ TRONG BÀI (phần mềm, cơ quan, văn bản, người, bước...), nhãn dùng đúng thuật ngữ của bài; chọn icon có nghĩa gần nhất.
  Cảnh phải PHONG PHÚ, sinh động: phần lớn cảnh dùng 3–5 nodes; với nhân vật (person, worker, boss, people) hãy thêm "note" là câu nói ngắn ≤ 6 từ hiện trong bóng thoại (vd "Mình cần hoàn thuế!", "Thiếu mã số thuế!"); dùng đủ loại bố cục, KHÔNG lặp một bố cục quá 2 cảnh liên tiếp.
- "callout": cụm từ KHÓA lớn ≤ 4 từ hiện nổi bật ở cuối khung khi đọc tới ý chính (vd "Giảm 30% thuế", "Nộp trước 31/3"), để "" nếu không cần.
- Tuỳ bố cục thêm: "token" (biểu tượng vật di chuyển, vd "invoice"), "heavy" (left/right/equal), "verdicts" (["ok","bad",...] cùng số với nodes), "checker" (biểu tượng người kiểm tra ở cổng, vd "worker"),
  "cells" (các ô số, tối đa 9), "highlight" (chỉ số bắt đầu từ 0), "values" (hai số 0–100) và "unit" (vd "%").
- Với "graph": "links" liệt kê các đường nối (chỉ số node bắt đầu từ 0): "flow" = dữ liệu/việc chảy từ A sang B, "talk" = trao đổi/ra lệnh, "bad" = đường bị cản trở/lỗi (hiện dấu ✗). Bắt đầu từ node trung tâm hoặc nhân vật; mỗi node mới hiện ra thì đường nối nó cũng vẽ ra theo. Nhãn node chỉ MỘT-HAI chữ (như "Rust", "AI agent", "An toàn").
- "theme" (một giá trị cho CẢ clip, đặt ở ngoài cùng cạnh "title"): giao diện màu hợp chủ đề bài — chọn đúng 1 trong:
{themes}
- CHỌN BỐ CỤC THEO NỘI DUNG, không theo khuôn mẫu: quy trình / các bước → "flow" hoặc "graph"; so sánh trước–sau, hơn–kém → "compare" hoặc "balance"; danh sách điều kiện / việc cần làm → "stack"; một dãy số, mã, kỳ → "grid"; kiểm tra đúng–sai, hợp lệ → "gate"; nhiều bên liên quan → "hub" hoặc "graph"; mở đầu / chốt ý → "title". Mỗi bài phải ra một bộ cảnh KHÁC nhau tùy nội dung của nó.
- "title": nhãn nhỏ ở đầu cảnh (tối đa 4 từ) hoặc "".
- "steps": chia lời đọc thành 2–4 đoạn liên tiếp; mỗi đoạn {{"say": "đoạn lời đọc (cắt nguyên văn từ narration, theo thứ tự)", "show": [chỉ số nodes bắt đầu từ 0 sẽ HIỆN RA khi đọc tới đoạn đó]}}. Mọi node phải xuất hiện trong một đoạn.
- Nhãn ngắn, KHÔNG chép nguyên câu; đúng tiếng Việt có dấu.

BIỂU TƯỢNG ĐƯỢC DÙNG (tên: ý nghĩa):
{icons}

Trả về DUY NHẤT JSON: {{"title": "tiêu đề clip ngắn", "theme": "ocean", "description": "2-3 câu mô tả đăng kèm, không emoji, không link",
 "scenes": [{{"narration": "...", "source": "câu trích nguyên văn từ NỘI DUNG", "title": "", "layout": "flow", "nodes": [{{"icon": "invoice", "label": "Hóa đơn"}}, {{"icon": "worker", "label": "Cơ quan thuế"}}], "token": "invoice",
 "steps": [{{"say": "...", "show": [0]}}, {{"say": "...", "show": [1]}}]}}]}}

NỘI DUNG:
{text}
"""


# ---------------------------------------------------------------- làm sạch kịch bản AI

def _icon(name) -> str:
    n = re.sub(r"[^a-z_]", "", str(name or "").lower().replace("-", "_").replace(" ", "_"))
    return n if n in MI.DESCRIPTIONS else ALIASES.get(n, "box")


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
                          "color": nd.get("color") if nd.get("color") in MI.COLORS else "", "note": str(nd.get("note", "")).strip()[:30]})
    if layout not in LAYOUTS:
        layout = "flow" if len(nodes) >= 3 else "pair" if len(nodes) == 2 else "title"
    nodes = nodes[:MAX_NODES[layout]]
    if len(nodes) < MIN_NODES[layout]:                      # thiếu node: hạ xuống bố cục nhẹ hơn
        layout = "title" if len(nodes) <= 1 else "pair"
        nodes = nodes[:MAX_NODES[layout]]
    if not nodes and layout != "grid":
        nodes = [{"icon": "bulb", "label": "", "color": "", "note": ""}]
    n = len(nodes)
    number = re.sub(r"\D", "", str(raw.get("number", "")))[:9]
    if layout == "stat" and not number:                           # không có con số để nhấn mạnh → chỉ còn là cảnh nhấn ý
        layout = "title"
    out = {"layout": layout, "number": number, "nodes": nodes, "title": str(raw.get("title", "")).strip()[:40], "token": _icon(raw.get("token") or "document"),
           "checker": _icon(raw.get("checker") or "worker"),
           "heavy": raw.get("heavy") if raw.get("heavy") in ("left", "right", "equal") else "left",
           "callout": str(raw.get("callout", "")).strip()[:28]}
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
    out["theme"] = str(raw.get("theme", "")).strip().lower() if str(raw.get("theme", "")).strip().lower() in THEMES else ""
    links = []
    for lk in raw.get("links") or []:
        if isinstance(lk, dict) and str(lk.get("from", "")).lstrip("-").isdigit() and str(lk.get("to", "")).lstrip("-").isdigit():
            a, b = int(lk["from"]), int(lk["to"])
            if 0 <= a < n and 0 <= b < n and a != b:
                kind = str(lk.get("kind", "flow")).lower()
                links.append({"from": a, "to": b, "kind": kind if kind in ("flow", "talk", "bad") else "flow"})
    if layout == "graph" and not links:                       # AI không nêu đường nối: nối dây chuyền, rồi nối trung tâm
        links = [{"from": k, "to": k + 1, "kind": "flow"} for k in range(n - 1)]
    out["links"] = links[:9]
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
        out.append({"type": "motion", "narration": str(s["narration"]).strip()[:900], "source": str(s.get("source", "")).strip()[:400], "headline": str(m.get("title", s.get("headline", ""))).strip()[:40],
                    "motion": clean_motion(m)})
    return out[:40]


def _words(s: str) -> list:
    return [w for w in re.findall(r"\w+", str(s).lower()) if len(w) > 1]


def grounding(scene: dict, text: str):
    """Lời đọc của cảnh có bám bài không? → (danh sách lý do lệch; rỗng = ổn). Kiểm tra: số liệu có trong bài, từ ngữ trùng bài, câu trích 'source' có thật."""
    low = text.lower()
    vocab = set(_words(text))
    why = []
    nums = [n.strip(".,") for n in re.findall(r"\d[\d.,]*", scene.get("narration", ""))]
    miss = [n for n in nums if n and n not in low]
    if miss:
        why.append("số liệu không có trong bài: " + ", ".join(miss[:4]))
    w = _words(scene.get("narration", ""))
    if w and sum(1 for x in w if x in vocab) / len(w) < 0.6:
        why.append("nhiều từ/ý không có trong bài")
    src = _words(scene.get("source", ""))
    if scene.get("source") and src and sum(1 for x in src if x in vocab) / len(src) < 0.8:
        why.append("câu trích 'source' không có trong bài")
    return why


def make_script(text: str, seconds: int, cfg: dict) -> dict:
    seconds = seconds if seconds in (30, 45, 60, 120, 180) else 45
    n = {30: 5, 45: 7, 60: 9, 120: 16, 180: 24}[seconds]
    total = int(seconds * 2.6)
    per = total / n
    layouts = "\n".join(f'  • "{k}": {v}' for k, v in LAYOUTS.items())
    icons = "\n".join(f"  {k}: {v}" for k, v in MI.DESCRIPTIONS.items())
    themes = "\n".join(f'  • "{k}": {v["mood"]}' for k, v in THEMES.items())
    prompt = PROMPT.format(seconds=seconds, n=n, lo=max(18, int(per * 0.75)), hi=int(per * 1.25), layouts=layouts, icons=icons, themes=themes, text=text[:12000])
    best = None
    for _ in range(3):
        try:
            out = newsagent.gemini_json(prompt, newsagent.get_config())
        except RuntimeError as e:
            if best:
                break
            raise V.VideoError(str(e)) from e
        scenes = clean_scenes_motion(out.get("scenes"))
        bad = {k: grounding(sc, text) for k, sc in enumerate(scenes)}
        bad = {k: v for k, v in bad.items() if v}
        score = (len(scenes) >= n * 0.7, -len(bad), len(scenes))
        if scenes and (not best or score > best[2]):
            best = (out, scenes, score)
        if len(scenes) < n * 0.7:
            prompt += f"\n\nLƯU Ý: bản trước chỉ có {len(scenes)} cảnh — viết lại ĐỦ {n} cảnh, mỗi cảnh một ý đơn giản khác nhau."
        elif bad:
            prompt += "\n\nLƯU Ý: bản trước có cảnh LỆCH BÀI — " + "; ".join(f"cảnh {k + 1}: {', '.join(v)}" for k, v in list(bad.items())[:6]) + ". Viết lại, CHỈ dùng thông tin có trong NỘI DUNG."
        else:
            break
    if not best:
        raise V.VideoError("AI không trả về kịch bản hợp lệ, thử lại")
    out, scenes, _ = best
    title = str(out.get("title", "")).strip()[:200]
    theme = pick_theme(out.get("theme"), title + text[:300])               # AI chọn theo chủ đề; không hợp lệ thì chọn theo nội dung bài → mỗi bài một giao diện
    for sc in scenes:
        sc["motion"]["theme"] = theme
    for k, sc in enumerate(scenes):
        why = grounding(sc, text)
        if why:
            V._log(f"⚠️ Cảnh {k + 1} có thể lệch bài: {'; '.join(why)}")
    return {"title": title, "format": "motion", "format_name": "Hoạt họa giải thích (nhân vật + biểu tượng)",
            "description": str(out.get("description", "")).strip()[:1500], "scenes": scenes}


# ---------------------------------------------------------------- vẽ khung hình

def ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def back(x: float) -> float:
    """Ease có nảy nhẹ khi tới đích (cảm giác 'bật ra')."""
    x = max(0.0, min(1.0, x))
    c1 = 1.70158
    return 1 + (c1 + 1) * (x - 1) ** 3 + c1 * (x - 1) ** 2


def lerp(a, b, k):
    return a + (b - a) * k


class Ctx:
    def __init__(self, size):
        self.W, self.H = size
        self.land = self.W >= self.H
        self.u = min(self.W, self.H)
        self.isz = int(self.u * 0.3)                         # cỡ biểu tượng chuẩn (to, dễ nhìn)

    def font(self, k: float, black=False):
        return V._font(max(10, int(self.u * k)), bold=True, black=black)

    def text(self, text: str, k: float = 0.045, color=MI.WHITE, maxw=None, black=False, align="center"):
        """Ảnh chữ (RGBA), tự xuống dòng theo bề rộng tối đa."""
        f = self.font(k, black)
        d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        maxw = maxw or int(self.u * 0.5)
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
    """Phần tử của cảnh: ảnh tĩnh hiện dần từ t_in (bật ra / trượt lên) rồi nhấp nhô nhẹ (bob); hoặc render(t) → (ảnh, cx, cy) | None cho phần tử chuyển động."""
    def __init__(self, img=None, x=0, y=0, t_in=0.0, render=None, fx="fade", z=0, bob=0.0, phase=0.0):
        self.img, self.x, self.y, self.t_in, self.render, self.fx, self.z, self.bob, self.phase = img, x, y, t_in, render, fx, z, bob, phase


def _fade(img: Image.Image, a: float) -> Image.Image:
    if a >= 0.999:
        return img
    out = img.copy()
    out.putalpha(img.getchannel("A").point(lambda v: int(v * max(0.0, a))))
    return out


def draw_items(base: Image.Image, items: list, t: float, exit_k: float = 0.0, dx: float = 0.0, dy: float = 0.0):
    """Vẽ mọi phần tử tại thời điểm t. exit_k (0..1): đang chuyển cảnh — phần tử trượt lên và mờ dần. (dx, dy): dịch cả cảnh (camera lia trên bàn vẽ lớn)."""
    for it in sorted(items, key=lambda i: i.z):
        if t < it.t_in:
            continue
        if it.render is not None:
            r = it.render(t)
            if r is None:
                continue
            img, cx, cy = r
        else:
            k = (t - it.t_in) / 0.45
            img, cx, cy = it.img, it.x, it.y
            if k < 1.0:
                if it.fx == "pop":
                    s = max(0.05, 0.35 + 0.65 * back(k))
                    img = img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.BILINEAR)
                    img = _fade(img, ease(k * 1.6))
                else:
                    cy = cy + (1 - ease(k)) * 22
                    img = _fade(img, ease(k))
            elif it.bob:
                cy += it.bob * math.sin((t - it.t_in) * 2.4 + it.phase)
        if exit_k > 0:
            img = _fade(img, 1 - exit_k)
            cy -= exit_k * 28
        x, y = int(cx + dx - img.width / 2), int(cy + dy - img.height / 2)
        if x > base.width or y > base.height or x + img.width < 0 or y + img.height < 0:
            continue
        base.paste(img, (x, y), img)


def _labeled(ctx: Ctx, nd: dict, size: int, label_k=0.05):
    """Biểu tượng + nhãn bên dưới thành một ảnh."""
    ic = MI.tile(nd["icon"], size, MI.COLORS.get(nd.get("color")) if nd.get("color") else None)
    if not nd.get("label"):
        return ic
    tx = ctx.text(nd["label"], label_k, MI.WHITE, maxw=int(size * 2.0))
    im = Image.new("RGBA", (max(size, tx.width), size + tx.height + 8), (0, 0, 0, 0))
    im.paste(ic, ((im.width - size) // 2, 0), ic)
    im.paste(tx, ((im.width - tx.width) // 2, size + 8), tx)
    return im


def _node_img(ctx: Ctx, nd: dict, size: int, above=False, label_k=0.046):
    """Biểu tượng + nhãn (dưới hoặc TRÊN biểu tượng) → (ảnh, độ lệch tâm biểu tượng so với tâm ảnh) để đường nối neo đúng vào biểu tượng, không đè chữ."""
    ic = MI.tile(nd["icon"], size, MI.COLORS.get(nd.get("color")) if nd.get("color") else None)
    if not nd.get("label"):
        return ic, 0.0
    tx = ctx.text(nd["label"], label_k, MI.WHITE, maxw=int(size * 2.0))
    pill = Image.new("RGBA", (tx.width + 14, tx.height), (0, 0, 0, 0))                       # nền tối sau chữ: đường nối đi ngang qua bị cắt gọn, chữ luôn rõ
    ImageDraw.Draw(pill).rounded_rectangle((0, 2, pill.width - 1, pill.height - 3), radius=pill.height // 3, fill=THEME.bg1 + (235,))
    pill.alpha_composite(tx, (7, 0))
    tx = pill
    im = Image.new("RGBA", (max(size, tx.width), size + tx.height + 8), (0, 0, 0, 0))
    if above:
        im.paste(tx, ((im.width - tx.width) // 2, 0), tx)
        im.paste(ic, ((im.width - size) // 2, tx.height + 8), ic)
        return im, (tx.height + 8 + size / 2) - im.height / 2
    im.paste(ic, ((im.width - size) // 2, 0), ic)
    im.paste(tx, ((im.width - tx.width) // 2, size + 8), tx)
    return im, size / 2 - im.height / 2


def _bubble(ctx: Ctx, text: str):
    """Bóng thoại trắng có đuôi hướng xuống."""
    f = ctx.font(0.038)
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    lines = V._wrap(d, text, f, int(ctx.u * 0.42)) or [""]
    lh = int(f.size * 1.25)
    tw = max(int(d.textlength(ln, font=f)) for ln in lines)
    w, h = tw + 36, lh * len(lines) + 22
    im = Image.new("RGBA", (w, h + 16), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h), radius=int(h * 0.38), fill=MI.WHITE + (255,))
    d.polygon([(w / 2 - 10, h - 1), (w / 2 + 10, h - 1), (w / 2, h + 15)], fill=MI.WHITE + (255,))
    for i, ln in enumerate(lines):
        d.text((w / 2, 11 + i * lh + lh / 2), ln, font=f, fill=MI.DARK + (255,), anchor="mm")
    return im


def _notes(items, ctx, nodes, pos, sizes, rt, lift=None, side=None):
    """Bóng thoại của các nhân vật có 'note' (hiện sau khi nhân vật xuất hiện)."""
    for k, nd in enumerate(nodes):
        if nd.get("note") and k < len(pos):
            b = _bubble(ctx, nd["note"])
            sz = sizes[k] if isinstance(sizes, list) else sizes
            if side and side(k):                                            # nhãn nằm trên biểu tượng: đặt bóng thoại bên cạnh (phải, hoặc trái nếu hết chỗ)
                bx = pos[k][0] + sz * 0.5 + b.width / 2 + 10
                if bx + b.width / 2 > ctx.W - 6:
                    bx = pos[k][0] - sz * 0.5 - b.width / 2 - 10
                bx = min(max(bx, b.width / 2 + 6), ctx.W - b.width / 2 - 6)
                items.append(Item(b, bx, max(b.height / 2 + 6, pos[k][1] - sz * 0.15), rt[k] + 0.5, fx="pop", z=5, bob=2.5, phase=k))
                continue
            up = (lift(k) if lift else 0)
            items.append(Item(b, pos[k][0], pos[k][1] - sz * 0.5 - b.height / 2 - 6 - up, rt[k] + 0.5, fx="pop", z=5, bob=2.5, phase=k))


def _arrow(p0, p1, color=MI.LINE, w=5, dashed=False, head=16, phase=0.0):
    """Mũi tên từ p0 đến p1 (nét đứt chạy theo phase) → (ảnh RGBA, tâm x, tâm y)."""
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
        s = -(phase % 18)
        while s < ln - head:
            a0, a1 = max(0.0, s), min(ln - head * 0.6, s + 10)
            if a1 > a0:
                d.line([(x0 - bx0 + ux * a0, y0 - by0 + uy * a0), (x0 - bx0 + ux * a1, y0 - by0 + uy * a1)], fill=color + (255,), width=w)
            s += 18
    else:
        d.line([(x0 - bx0, y0 - by0), (ex - bx0, ey - by0)], fill=color + (255,), width=w)
    px, py = -uy, ux
    d.polygon([(x1 - bx0, y1 - by0), (x1 - ux * head - px * head * 0.55 - bx0, y1 - uy * head - py * head * 0.55 - by0),
               (x1 - ux * head + px * head * 0.55 - bx0, y1 - uy * head + py * head * 0.55 - by0)], fill=color + (255,))
    return im, bx0 + im.width / 2, by0 + im.height / 2


def _flow_arrow(a, b, t_in, color=MI.LINE, w=5, head=16, z=-1):
    """Mũi tên nét đứt có các đoạn CHẠY dọc theo đường (cảm giác dòng chảy)."""
    def r(t):
        im, cx, cy = _arrow(a, b, color, w, dashed=True, head=head, phase=(t - t_in) * 26)
        return _fade(im, ease((t - t_in) / 0.4)), cx, cy
    return Item(None, 0, 0, t_in, render=r, z=z)




def _link(a, b, t_in, kind="flow", bend=0.18, w=3, z=-1, sign=1):
    """Đường cong mảnh nối a → b (vẽ dần ra từ a); trên đường có chấm chạy (flow/talk) hoặc các dấu ✗ đỏ hiện lần lượt (bad)."""
    (x0, y0), (x1, y1) = a, b
    ln = math.hypot(x1 - x0, y1 - y0) or 1.0
    cx, cy = (x0 + x1) / 2 - (y1 - y0) / ln * ln * bend * sign, (y0 + y1) / 2 + (x1 - x0) / ln * ln * bend * sign
    pts = [((1 - u) ** 2 * x0 + 2 * (1 - u) * u * cx + u * u * x1, (1 - u) ** 2 * y0 + 2 * (1 - u) * u * cy + u * u * y1) for u in [i / 40 for i in range(41)]]
    pad = 18
    bx0, by0 = int(min(p[0] for p in pts) - pad), int(min(p[1] for p in pts) - pad)
    bw, bh = int(max(p[0] for p in pts) + pad) - bx0, int(max(p[1] for p in pts) + pad) - by0
    col = THEME.a2 if kind in ("talk", "bad") else THEME.a1

    def at(u):
        k = u * 40
        i = min(39, int(k))
        f = k - i
        return lerp(pts[i][0], pts[i + 1][0], f) - bx0, lerp(pts[i][1], pts[i + 1][1], f) - by0

    def r(t):
        g = ease((t - t_in) / 0.8)
        big = Image.new("RGBA", (bw * 2, bh * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        m = max(2, int(41 * g))
        d.line([((x - bx0) * 2, (y - by0) * 2) for x, y in pts[:m]], fill=col + (235,), width=w * 2, joint="curve")
        im = big.resize((bw, bh), Image.LANCZOS)
        d = ImageDraw.Draw(im)
        if g >= 1.0:
            tt = t - t_in - 0.8
            if kind == "bad":
                for j, u in enumerate((0.28, 0.5, 0.72)):
                    s_ = back((tt - j * 0.3) / 0.35)
                    if tt < j * 0.3:
                        continue
                    x, y = at(u)
                    h = 8 * max(0.2, min(1.2, s_))
                    d.rounded_rectangle((x - h, y - h, x + h, y + h), radius=3, fill=MI.DARK + (255,), outline=MI.RED + (255,), width=2)
                    d.line([(x - h * 0.5, y - h * 0.5), (x + h * 0.5, y + h * 0.5)], fill=MI.RED + (255,), width=2)
                    d.line([(x - h * 0.5, y + h * 0.5), (x + h * 0.5, y - h * 0.5)], fill=MI.RED + (255,), width=2)
            else:
                for off in (0.0, 0.5):
                    u = ((tt / 2.2) + off) % 1.0
                    x, y = at(u)
                    d.ellipse((x - 5, y - 5, x + 5, y + 5), fill=MI.YELLOW + (int(255 * min(1.0, u * 6, (1 - u) * 6)),))
        return im, bx0 + bw / 2, by0 + bh / 2
    return Item(None, 0, 0, t_in, render=r, z=z)


def _edge(a, b, off):
    """Hai đầu đường nối lùi vào `off` px khỏi tâm hai biểu tượng (không chui vào hình)."""
    ln = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
    ux, uy = (b[0] - a[0]) / ln, (b[1] - a[1]) / ln
    return (a[0] + ux * off, a[1] + uy * off), (b[0] - ux * off, b[1] - uy * off)


def _panel(ctx: Ctx, box, t_in=0.05):
    """Thẻ nền bo góc (như khung giao diện) đặt sau nội dung chính của cảnh."""
    x0, y0, x1, y1 = box
    w, h = int(x1 - x0), int(y1 - y0)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=int(ctx.u * 0.045), fill=THEME.tile + (150,), outline=THEME.border + (110,), width=2)
    return Item(im, (x0 + x1) / 2, (y0 + y1) / 2, t_in, fx="pop", z=-6)


def _axis(ctx: Ctx, n: int):
    """Vị trí n node theo trục chính (ngang với khung ngang, dọc với khung dọc)."""
    if n == 1:
        return [(ctx.W / 2, ctx.H * 0.5)]
    if ctx.land:
        m = ctx.W * 0.15
        return [(m + (ctx.W - 2 * m) * k / (n - 1), ctx.H * 0.5) for k in range(n)]
    m = ctx.H * 0.16
    return [(ctx.W / 2, m + (ctx.H * 0.78 - 2 * m + ctx.H * 0.1) * k / (n - 1)) for k in range(n)]


def _isize(ctx: Ctx, n: int) -> int:
    if ctx.land:
        return int(ctx.isz * (1.0 if n <= 3 else 0.82 if n == 4 else 0.68))
    return int(ctx.isz * (0.95 if n <= 3 else 0.62 if n >= 5 else 0.72))


def _poly_pos(pts, u):
    """Điểm ở vị trí u (0..1) dọc đường gấp khúc pts."""
    n = len(pts) - 1
    u = max(0.0, min(1.0, u)) * n
    k = min(n - 1, int(u))
    f = u - k
    return lerp(pts[k][0], pts[k + 1][0], f), lerp(pts[k][1], pts[k + 1][1], f)


_halos = {}


def _halo(size: int, color):
    """Vầng sáng mờ phía sau nút (làm hình nổi bật hơn trên nền tối)."""
    key = (size, tuple(color))
    if key not in _halos:
        d = int(size * 2.1)
        g = Image.radial_gradient("L").resize((d, d)).point(lambda v: int(max(0, 255 - v * 1.3) * 0.22))
        im = Image.new("RGBA", (d, d), tuple(color) + (0,))
        im.putalpha(g)
        _halos[key] = im
    return _halos[key]


def _node(ctx: Ctx, nd: dict, size: int, pos, t_in: float, label="below", z=2, phase=0.0, label_k=0.046, halo=True):
    """Một nút của sơ đồ: vầng sáng + biểu tượng 'sống' (bật ra có sóng lan, rồi chuyển động riêng theo loại biểu tượng) + nhãn. pos = TÂM biểu tượng.
    label: below | above | none."""
    cx, cy = pos
    color = MI.COLORS.get(nd.get("color")) if nd.get("color") else None
    name = nd["icon"]
    items = []
    if halo:
        hl = _halo(size, THEME.a1)
        items.append(Item(hl, cx, cy, t_in, z=z - 1))

    def icon_r(t, name=name, color=color):
        tt = t - t_in
        k = tt / 0.5
        im = MI.anim_icon(name, size, color, max(0.0, tt), phase)
        if k < 1.0:
            sc = max(0.05, 0.3 + 0.7 * back(k))
            im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.BILINEAR)
            im = _fade(im, ease(k * 1.6))
            return im, cx, cy
        return im, cx, cy + 3 * math.sin(tt * 2.4 + phase)
    items.append(Item(None, 0, 0, t_in, render=icon_r, z=z))

    def ring_r(t):
        k = (t - t_in) / 0.7
        if k >= 1.0:
            return None
        r = size * (0.45 + 0.7 * ease(k))
        im = Image.new("RGBA", (int(r * 2 + 8), int(r * 2 + 8)), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse((4, 4, im.width - 5, im.height - 5), outline=THEME.a1 + (int(200 * (1 - k)),), width=3)
        return im, cx, cy
    items.append(Item(None, 0, 0, t_in, render=ring_r, z=z - 1))
    if nd.get("label") and label != "none":
        tx = ctx.text(nd["label"], label_k, MI.WHITE, maxw=int(size * 2.0))
        pill = Image.new("RGBA", (tx.width + 14, tx.height), (0, 0, 0, 0))
        ImageDraw.Draw(pill).rounded_rectangle((0, 2, pill.width - 1, pill.height - 3), radius=pill.height // 3, fill=THEME.bg1 + (225,))
        pill.alpha_composite(tx, (7, 0))
        dy = (size / 2 + pill.height / 2 + 2) * (-1 if label == "above" else 1)
        items.append(Item(pill, cx, cy + dy, t_in + 0.15, z=z + 1))
    return items


# ---- bố cục -----------------------------------------------------------------------------------------

def L_title(ctx, m, rt, dur):
    nd = m["nodes"][0]
    big = int(ctx.isz * 1.5)
    cx, cy = ctx.W / 2, ctx.H * 0.42
    items = _node(ctx, dict(nd, label=""), big, (cx, cy), rt[0], label="none", z=2, halo=True)
    R = big * 0.95

    def rings(t):
        im = Image.new("RGBA", (int(R * 2.4), int(R * 2.4)), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        for k in range(3):
            ph = ((t - rt[0] + k * 0.9) % 2.7) / 2.7
            r = R * lerp(0.55, 1.15, ph)
            col = THEME.a1 + (int(110 * (1 - ph)),)
            d.ellipse((im.width / 2 - r, im.height / 2 - r, im.width / 2 + r, im.height / 2 + r), outline=col, width=4)
        return im, cx, cy
    items.append(Item(None, 0, 0, rt[0], render=rings, z=0))
    if nd["label"]:
        items.append(Item(ctx.text(nd["label"], 0.085, MI.WHITE, maxw=int(ctx.W * 0.85), black=True), cx, ctx.H * 0.74, rt[0] + 0.25, z=2))
    return items


def L_pair(ctx, m, rt, dur):
    nodes = m["nodes"]
    pos = [(ctx.W * 0.2, ctx.H * 0.5), (ctx.W * 0.8, ctx.H * 0.5)] if ctx.land else [(ctx.W * 0.5, ctx.H * 0.26), (ctx.W * 0.5, ctx.H * 0.7)]
    sz = int(ctx.isz * 1.05)
    items = []
    for k, nd in enumerate(nodes):
        items += _node(ctx, nd, sz, pos[k], rt[k], z=2, phase=k * 2)
    off = sz * 0.62
    a = (pos[0][0] + (off if ctx.land else 0), pos[0][1] + (0 if ctx.land else off))
    b = (pos[1][0] - (off if ctx.land else 0), pos[1][1] - (0 if ctx.land else off))
    items.append(_link(a, b, rt[1] - 0.2, "flow", 0.12))
    tok = MI.icon(m["token"], int(sz * 0.5))
    t0 = rt[1] + 0.1

    def stream(k):
        def r(t):
            u = ((t - t0 - k * 0.7) / 1.9)
            if u < 0:
                return None
            u %= 1.0
            e = ease(u)
            return _fade(tok, min(1.0, u * 6, (1 - u) * 6)), lerp(a[0], b[0], e), lerp(a[1], b[1], e)
        return r
    for k in range(3):
        items.append(Item(None, 0, 0, t0 + k * 0.7, render=stream(k), z=3))
    _notes(items, ctx, nodes, pos, sz, rt)
    return items


def L_flow(ctx, m, rt, dur):
    nodes, n = m["nodes"], len(m["nodes"])
    pos, sz = _axis(ctx, n), _isize(ctx, n)
    items = []
    for k, nd in enumerate(nodes):
        items += _node(ctx, nd, sz, pos[k], rt[k], z=2, phase=k * 1.3)
    ux, uy = (1, 0) if ctx.land else (0, 1)
    d = sz * 0.6
    for k in range(1, n):
        a = (pos[k - 1][0] + ux * d, pos[k - 1][1] + uy * d)
        b = (pos[k][0] - ux * d, pos[k][1] - uy * d)
        items.append(_link(a, b, rt[k] - 0.15, "flow", 0.16 if k % 2 else -0.16))
    tok = MI.icon(m["token"], int(sz * 0.42))
    lift = sz * 0.62

    def first(t):                                             # vật đi từ bước này sang bước kế khi bước đó hiện ra
        if t < rt[0] + 0.3 or t >= rt[-1] + 1.1:
            return None
        k = 0
        for j in range(1, n):
            if t >= rt[j]:
                k = j
        if k == 0:
            return tok, pos[0][0], pos[0][1] - lift
        p = ease((t - rt[k]) / 0.7)
        return tok, lerp(pos[k - 1][0], pos[k][0], p), lerp(pos[k - 1][1], pos[k][1], p) - lift
    items.append(Item(None, 0, 0, rt[0] + 0.3, render=first, z=3))
    path = [(x, y - lift) for x, y in pos]
    t_loop = rt[-1] + 1.0
    cyc = 1.3 * (n - 1)

    def loop(off):
        def r(t):
            u = ((t - t_loop) / cyc + off) % 1.0
            x, y = _poly_pos(path, u)
            return _fade(tok, min(1.0, u * 8, (1 - u) * 8)), x, y
        return r
    for off in (0.0, 0.5):                                    # sau khi hiện đủ: các vật chạy liên tục dọc dây chuyền
        items.append(Item(None, 0, 0, t_loop, render=loop(off), z=3))
    _notes(items, ctx, nodes, pos, sz, rt)
    return items


def L_balance(ctx, m, rt, dur):
    cx, cy = ctx.W / 2, ctx.H * (0.34 if ctx.land else 0.38)
    arm = ctx.W * (0.3 if ctx.land else 0.34)
    sz = int(ctx.isz * (0.8 if ctx.land else 0.7))
    heavy = m["heavy"]
    final = {"left": 11.0, "right": -11.0, "equal": 0.0}[heavy]      # độ nghiêng cuối (dương = nghiêng xuống bên trái)
    t_tilt = max(rt) + 0.5
    beam_w, beam_h = int(arm * 2 + 30), 16
    beam = Image.new("RGBA", (beam_w, beam_h), (0, 0, 0, 0))
    ImageDraw.Draw(beam).rounded_rectangle((0, 0, beam_w - 1, beam_h - 1), radius=8, fill=MI.LINE + (255,))

    def angle(t):
        if heavy == "equal":
            return 1.4 * math.sin(t * 1.6) * ease((t - t_tilt) / 0.6)
        a = lerp(0.0, final, back((t - t_tilt) / 1.1))
        return a + (1.2 * math.sin((t - t_tilt) * 1.9) * ease((t - t_tilt - 1.1) / 0.5) if t > t_tilt + 1.1 else 0.0)   # đòn cân đung đưa nhẹ sau khi nghiêng
    items = []
    stand = Image.new("RGBA", (26, int(ctx.H * 0.5)), (0, 0, 0, 0))
    ImageDraw.Draw(stand).polygon([(13, 0), (26, stand.height), (0, stand.height)], fill=MI.PANEL2 + (255,))
    items.append(Item(stand, cx, cy + stand.height / 2, 0.0, z=-2))
    base = Image.new("RGBA", (int(arm * 0.9), 18), (0, 0, 0, 0))
    ImageDraw.Draw(base).rounded_rectangle((0, 0, base.width - 1, 17), radius=9, fill=MI.PANEL2 + (255,))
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
            drop = ease((t - rt[k]) / 0.45)
            return _fade(pan, drop), ex, ey + 40 + sz * 0.5 - (1 - drop) * 26
        items.append(Item(None, 0, 0, rt[k], render=pr, z=1))

        def string(t, sgn=sgn, k=k):
            if t < rt[k]:
                return None
            a = math.radians(angle(t))
            ex, ey = cx + sgn * arm * math.cos(a), cy - sgn * arm * math.sin(a)
            im = Image.new("RGBA", (8, 44), (0, 0, 0, 0))
            ImageDraw.Draw(im).line([(4, 0), (4, 44)], fill=MI.LINE + (255,), width=3)
            return im, ex, ey + 22
        items.append(Item(None, 0, 0, rt[k], render=string, z=0))
    items.append(Item(MI.icon("gear", 38, None), cx, cy, 0.0, z=3))
    return items


def L_gate(ctx, m, rt, dur):
    n = len(m["nodes"])
    sz = int(ctx.isz * (0.55 if n >= 3 else 0.7))
    gate_sz = int(ctx.isz * 1.15)
    if ctx.land:
        gx, gy = ctx.W * 0.58, ctx.H * 0.52
        start = lambda k: (ctx.W * 0.1, ctx.H * (0.52 + (k - (n - 1) / 2) * 0.24))        # noqa: E731
        stop = lambda k: (gx - gate_sz * 0.8, start(k)[1])                                # noqa: E731
        out = lambda k: (ctx.W * 0.9, start(k)[1])                                        # noqa: E731
    else:
        gx, gy = ctx.W * 0.5, ctx.H * 0.55
        start = lambda k: (ctx.W * (0.5 + (k - (n - 1) / 2) * 0.27), ctx.H * 0.14)        # noqa: E731
        stop = lambda k: (start(k)[0], gy - gate_sz * 0.85)                               # noqa: E731
        out = lambda k: (start(k)[0], ctx.H * 0.92)                                       # noqa: E731
    items = [Item(MI.icon("gate", gate_sz), gx, gy, 0.0, fx="pop", z=0)]
    ck = MI.icon(m["checker"], int(ctx.isz * 0.85))
    items.append(Item(ck, gx, gy - gate_sz * 0.95 if ctx.land else gy + gate_sz * 0.95, 0.3, fx="pop", z=1, bob=4))
    badge_ok, badge_bad = MI.icon("check", int(sz * 0.5)), MI.icon("cross", int(sz * 0.5))
    for k, nd in enumerate(m["nodes"]):
        img = _labeled(ctx, nd, sz, 0.034)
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
                if not ok and t > t_stop + 0.25:
                    x += 5 * math.sin((t - t_stop) * 30) * max(0.0, 1 - (t - t_stop - 0.25) / 0.5)       # vật sai rung lên khi bị chặn
            im = img
            if t >= t_stop + 0.25:                                                      # dấu ✓ / ✗ sau khi kiểm tra
                comp = img.copy()
                bd = badge_ok if ok else badge_bad
                s = back((t - t_stop - 0.25) / 0.4)
                bds = bd.resize((max(1, int(bd.width * max(0.1, s))), max(1, int(bd.height * max(0.1, s)))), Image.BILINEAR)
                comp.paste(bds, (comp.width - bds.width, 0), bds)
                if not ok:
                    comp = _fade(comp, 0.6)
                im = comp
            return im, x, y
        items.append(Item(None, 0, 0, t0, render=rend, z=2))
    return items


def L_hub(ctx, m, rt, dur):
    nodes = m["nodes"]
    cx, cy = ctx.W / 2, ctx.H * 0.52
    big = int(ctx.isz * 0.85)
    items = _node(ctx, nodes[0], big, (cx, cy), rt[0], label="below", z=2, phase=0.0)
    sats = nodes[1:]
    n = len(sats)
    rx, ry = (ctx.W * 0.38, ctx.H * (0.29 if n >= 4 else 0.32)) if ctx.land else (ctx.W * 0.34, ctx.H * 0.29)
    sz = int(ctx.isz * (0.62 if n <= 4 else 0.52))
    pos = [(cx, cy)]
    for k, nd in enumerate(sats):
        ang = -math.pi / 2 + 2 * math.pi * k / n
        sx, sy = cx + rx * math.cos(ang), cy + ry * math.sin(ang)
        pos.append((sx, sy))
        t0 = rt[k + 1]
        items += _node(ctx, nd, sz, (sx, sy), t0, label="above" if sy < cy - 5 else "below", z=2, phase=k * 1.7)
        d0 = big * 0.58
        ux, uy = sx - cx, sy - cy
        ln = math.hypot(ux, uy) or 1
        a = (cx + ux / ln * d0, cy + uy / ln * d0)
        b = (sx - ux / ln * sz * 0.62, sy - uy / ln * sz * 0.62)
        items.append(_link(a, b, t0 - 0.2, "flow" if k % 2 == 0 else "talk", 0.14 if k % 2 else -0.14, z=0))
    sizes = [big] + [sz] * n
    for k, nd in enumerate(nodes):                         # bóng thoại: nửa trên → phía trên nhân vật; nửa dưới → bên cạnh (không đè nhãn trung tâm)
        if not nd.get("note"):
            continue
        b = _bubble(ctx, nd["note"])
        x, y = pos[k]
        if k == 0 or y < cy - 5:
            bx, by = x, y - sizes[k] * 0.5 - b.height / 2 - 30
        else:
            side = 1 if x >= cx else -1
            bx, by = x + side * (sizes[k] * 0.5 + b.width / 2 + 14), y - 6
            if bx < b.width / 2 + 8 or bx > ctx.W - b.width / 2 - 8:          # không đủ chỗ bên cạnh: đặt phía trên nhân vật
                bx, by = min(max(x, b.width / 2 + 8), ctx.W - b.width / 2 - 8), y - sizes[k] * 0.5 - b.height / 2 - 8
        items.append(Item(b, bx, by, rt[k] + 0.5, fx="pop", z=5, bob=2.5, phase=k))
    return items


def L_grid(ctx, m, rt, dur):
    cells = m["cells"] or ["1", "2", "3", "4", "5"]
    n = len(cells)
    cols = n if ctx.land else min(n, 3)
    rows = (n + cols - 1) // cols
    cw = int(min(ctx.W * 0.86 / cols, ctx.u * 0.2))
    gap = int(cw * 0.14)
    total_w = cols * cw + (cols - 1) * gap
    x0 = (ctx.W - total_w) / 2 + cw / 2
    y0 = ctx.H * (0.6 if ctx.land else 0.52) - (rows - 1) * (cw + gap) / 2
    items = []
    if m["nodes"] and m["nodes"][0].get("icon"):
        nd = m["nodes"][0]
        items.append(Item(_labeled(ctx, nd, int(ctx.isz * 0.9)), ctx.W / 2, ctx.H * 0.2 if ctx.land else ctx.H * 0.15, rt[0], fx="pop", bob=3))
    hi = set(m["highlight"])
    for k, txt in enumerate(cells):
        on = k in hi

        def cell(scale=1.0, glow=0.0, txt=txt, on=on):
            pad = 14
            im = Image.new("RGBA", (cw + pad * 2, cw + pad * 2), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            if glow > 0:
                d.rounded_rectangle((pad - 6, pad - 6, cw + pad + 5, cw + pad + 5), radius=int(cw * 0.22), outline=THEME.a1 + (int(150 * glow),), width=5)
            d.rounded_rectangle((pad, pad, cw + pad - 1, cw + pad - 1), radius=int(cw * 0.18), fill=THEME.tile2 + (255,), outline=(THEME.a1 if on else THEME.border) + (255,), width=4 if on else 2)
            f = ctx.font(0.058 if len(txt) < 4 else 0.044, black=on)
            d.text((im.width / 2, im.height / 2), txt, font=f, fill=(THEME.a2 if on else MI.WHITE) + (255,), anchor="mm")
            if scale != 1.0:
                im = im.resize((int(im.width * scale), int(im.height * scale)), Image.BILINEAR)
            return im
        r, c = divmod(k, cols)
        t = rt[0] + 0.3 + (max(rt) - rt[0] + 1.2) * k / max(1, n)
        x, y = x0 + c * (cw + gap), y0 + r * (cw + gap)
        if on:
            def pr(t_, t0=t, x=x, y=y, cell=cell):
                if t_ < t0:
                    return None
                k_ = (t_ - t0) / 0.45
                if k_ < 1:
                    return _fade(cell(max(0.1, 0.35 + 0.65 * back(k_))), ease(k_ * 1.6)), x, y
                pulse = 0.5 + 0.5 * math.sin((t_ - t0) * 4)
                return cell(1.0 + 0.05 * pulse, 0.4 + 0.6 * pulse), x, y
            items.append(Item(None, 0, 0, t, render=pr, z=1))
        else:
            items.append(Item(cell(), x, y, t, fx="pop", z=1))
    return items


def L_compare(ctx, m, rt, dur):
    nodes, vals = m["nodes"], m["values"]
    barw = ctx.W * (0.5 if ctx.land else 0.4)
    bh = int(ctx.u * 0.1)
    sz = int(ctx.isz * 0.66)
    ys = [ctx.H * 0.34, ctx.H * 0.68] if ctx.land else [ctx.H * 0.31, ctx.H * 0.64]
    items = []
    x_icon = ctx.W * (0.15 if ctx.land else 0.18)
    x_bar = ctx.W * (0.29 if ctx.land else 0.3)
    for k, nd in enumerate(nodes[:2]):
        items += _node(ctx, nd, sz, (x_icon, ys[k] - ctx.u * 0.02), rt[k], z=2, phase=k * 2)
        col = (THEME.a1, THEME.a2)[k]
        t0 = rt[k] + 0.3
        frac = vals[k] / 100.0
        txt = f"{int(vals[k])}{m['unit']}"
        tim = ctx.text(txt, 0.062, MI.WHITE, black=True)

        def bar(t, k=k, col=col, t0=t0, frac=frac, tim=tim):
            g = ease((t - t0) / 1.3)
            w = max(2, int(barw * frac * g))
            im = Image.new("RGBA", (int(barw) + 150, bh + 8), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            d.rounded_rectangle((0, 4, int(barw), bh + 4), radius=bh // 2, fill=THEME.tile2 + (255,))
            d.rounded_rectangle((0, 4, w, bh + 4), radius=bh // 2, fill=col + (255,))
            if g > 0.55:
                s = back((g - 0.55) / 0.45)
                tm = tim.resize((max(1, int(tim.width * max(0.1, s))), max(1, int(tim.height * max(0.1, s)))), Image.BILINEAR)
                im.paste(tm, (min(int(barw) + 14, w + 14), (bh + 8 - tm.height) // 2), tm)
            return im, x_bar + im.width / 2, ys[k]
        items.append(Item(None, 0, 0, t0, render=bar, z=1))
    return items


def L_stack(ctx, m, rt, dur):
    nodes, n = m["nodes"], len(m["nodes"])
    lh = int(ctx.u * (0.19 if n <= 3 else 0.15))
    w = int(ctx.W * (0.56 if ctx.land else 0.78))
    gap = int(lh * 0.16)
    total = n * lh + (n - 1) * gap
    y0 = ctx.H * 0.52 - total / 2 + lh / 2
    hi = set(m["highlight"])
    items = []
    for k, nd in enumerate(nodes):
        on = k in hi

        def layer(glow=0.0, nd=nd, on=on):
            pad = 12
            im = Image.new("RGBA", (w + pad * 2, lh + pad * 2), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            if glow > 0:
                d.rounded_rectangle((pad - 6, pad - 6, w + pad + 5, lh + pad + 5), radius=int(lh * 0.26), outline=THEME.a1 + (int(150 * glow),), width=5)
            d.rounded_rectangle((pad, pad, w + pad - 1, lh + pad - 1), radius=int(lh * 0.22), fill=THEME.tile2 + (255,), outline=(THEME.a1 if on else THEME.border) + (255,), width=4 if on else 2)
            ic = MI.icon(nd["icon"], int(lh * 0.72), MI.COLORS.get(nd.get("color")) if nd.get("color") else None)
            im.paste(ic, (pad + int(lh * 0.2), pad + int(lh * 0.14)), ic)
            tx = ctx.text(nd["label"], 0.05, THEME.a2 if on else MI.WHITE, maxw=int(w - lh * 1.2), align="left")
            im.paste(tx, (pad + int(lh * 1.05), pad + (lh - tx.height) // 2), tx)
            return im
        y = y0 + k * (lh + gap)
        if on:
            def pr(t, t0=rt[k], y=y, layer=layer):
                if t < t0:
                    return None
                k_ = (t - t0) / 0.45
                if k_ < 1:
                    s = max(0.1, 0.35 + 0.65 * back(k_))
                    im = layer()
                    return _fade(im.resize((int(im.width * s), int(im.height * s)), Image.BILINEAR), ease(k_ * 1.6)), ctx.W / 2, y
                return layer(0.4 + 0.6 * (0.5 + 0.5 * math.sin((t - t0) * 4))), ctx.W / 2, y
            items.append(Item(None, 0, 0, rt[k], render=pr, z=1))
        else:
            items.append(Item(layer(), ctx.W / 2, y, rt[k], fx="pop", z=1))
    return items


def L_graph(ctx, m, rt, dur):
    """Sơ đồ nút – đường cong mảnh (như bản vẽ kiến trúc): nhân vật / vật ở các điểm so le, đường nối vẽ dần khi cả hai đầu đã hiện."""
    nodes, n = m["nodes"], len(m["nodes"])
    if ctx.land:
        xs = [ctx.W * (0.13 + 0.74 * k / max(1, n - 1)) for k in range(n)]
        pos = [(xs[k], ctx.H * (0.27 if k % 2 == 0 else 0.62)) for k in range(n)]
        sz = int(ctx.isz * (0.8 if n <= 4 else 0.66))
    else:
        ys = [ctx.H * (0.13 + 0.62 * k / max(1, n - 1)) for k in range(n)]
        pos = [(ctx.W * (0.27 if k % 2 == 0 else 0.73), ys[k]) for k in range(n)]
        sz = int(ctx.isz * (0.82 if n <= 4 else 0.66))
    items = []
    for k, nd in enumerate(nodes):                                  # hàng trên: nhãn nằm trên biểu tượng; hàng dưới: nhãn nằm dưới → đường nối (đi giữa hai hàng) không đè chữ
        items += _node(ctx, nd, sz, pos[k], rt[k], label="above" if k % 2 == 0 else "below", z=2, phase=k * 1.3)
    for j, lk in enumerate(m["links"]):
        a, b = lk["from"], lk["to"]
        p0, p1 = _edge(pos[a], pos[b], sz * 0.58)
        items.append(_link(p0, p1, max(rt[a], rt[b]) - 0.05, lk["kind"], 0.2 if j % 2 == 0 else -0.2, z=0, sign=1))
    _notes(items, ctx, nodes, pos, sz, rt, side=lambda k: k % 2 == 0)
    return items


def L_stat(ctx, m, rt, dur):
    """Con số lớn đếm lên trong vòng tròn tiến độ; biểu tượng nảy phía trên, nhãn phía dưới."""
    nd = m["nodes"][0]
    target = int(m["number"] or 0)
    unit = m["unit"]
    cx, cy = ctx.W / 2, ctx.H * (0.47 if ctx.land else 0.45)
    R = ctx.u * (0.23 if ctx.land else 0.26)
    pct = min(1.0, target / 100.0) if unit.strip() == "%" else 1.0
    t0 = rt[0]
    items = []

    def ring(t):
        g = ease((t - t0 - 0.1) / 1.6)
        S = 3
        n = int((R * 2 + 40) * S)
        im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        w = int(ctx.u * 0.035 * S)
        box = (20 * S, 20 * S, n - 20 * S, n - 20 * S)
        d.ellipse(box, outline=THEME.tile2 + (255,), width=w)
        if g > 0.01 and pct > 0:
            d.arc(box, -90, -90 + 360 * pct * g, fill=THEME.a1 + (255,), width=w)
        return im.resize((n // S, n // S), Image.LANCZOS), cx, cy
    items.append(Item(None, 0, 0, t0, render=ring, z=1))
    items.append(Item(_halo(int(R * 1.5), THEME.a1), cx, cy, t0, z=0))

    def number(t):
        k = (t - t0 - 0.1) / 1.4
        if k < 0:
            return None
        v = int(target * ease(k)) if k < 1 else target
        big = ctx.text(f"{v:,}".replace(",", "."), 0.2 if len(str(target)) <= 3 else 0.14, MI.WHITE, maxw=int(R * 1.9), black=True)
        if unit:
            u = ctx.text(unit, 0.07, THEME.a2, maxw=int(R * 1.6), black=True)
            im = Image.new("RGBA", (max(big.width, u.width), big.height + u.height - 6), (0, 0, 0, 0))
            im.paste(big, ((im.width - big.width) // 2, 0), big)
            im.paste(u, ((im.width - u.width) // 2, big.height - 6), u)
        else:
            im = big
        if k < 0.25:
            sc = max(0.1, 0.5 + 0.5 * back(k / 0.25))
            im = _fade(im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.BILINEAR), ease(k * 4))
        return im, cx, cy
    items.append(Item(None, 0, 0, t0, render=number, z=3))
    isz = int(ctx.isz * 0.55)
    items += _node(ctx, dict(nd, label=""), isz, (cx, cy - R - isz * 0.62), t0 + 0.2, label="none", z=2, halo=False)
    if nd["label"]:
        items.append(Item(ctx.text(nd["label"], 0.06, MI.WHITE, maxw=int(ctx.W * 0.8), black=True), cx, cy + R + ctx.u * 0.085, t0 + 0.9, z=3))
    return items


BUILD = {"title": L_title, "pair": L_pair, "flow": L_flow, "balance": L_balance, "gate": L_gate, "hub": L_hub, "grid": L_grid, "compare": L_compare, "stack": L_stack, "graph": L_graph, "stat": L_stat}
PANELED = {"stack", "grid"}               # chỉ khung giao diện dạng danh sách mới có thẻ nền; còn lại để thoáng như clip mẫu


def _count_parts(text: str):
    """Tách số đầu tiên trong từ khóa (để chạy đếm lên): ('Giảm ', '30', '% thuế') hoặc None."""
    mt = re.search(r"\d[\d.,]*", text)
    if not mt:
        return None
    raw = mt.group(0).rstrip(".,")
    digits = re.sub(r"\D", "", raw)
    if not digits or len(digits) > 9 or (("." in raw or "," in raw) and len(raw) - len(digits) > 2):
        return None
    return text[:mt.start()], raw, text[mt.start() + len(raw):]


def callout_items(ctx: Ctx, text: str, t_in: float) -> list:
    """Cụm từ khóa lớn ở cuối khung: chữ bật ra + thanh gạch chân quét ngang; số trong cụm (30%, 10 tỷ, 31/3...) chạy đếm lên từ 0."""
    q = text.rstrip().endswith("?")
    y = ctx.H * (0.88 if ctx.land else 0.9)
    shown = text if q else text.upper()
    final = ctx.text(shown, 0.075, THEME.a2 if q else MI.WHITE, maxw=int(ctx.W * 0.86), black=True)
    bar_w = final.width + 40
    parts = _count_parts(shown) if not q else None
    if parts and parts[1].isdigit():
        target = int(parts[1])

        def r_text(t):
            k = (t - t_in) / 0.9
            if k < 0:
                return None
            v = int(target * ease(k)) if k < 1 else target
            im = ctx.text(f"{parts[0]}{v}{parts[2]}", 0.075, MI.WHITE, maxw=int(ctx.W * 0.9), black=True)
            if k < 0.35:
                sc = max(0.1, 0.5 + 0.5 * back(k / 0.35))
                im = _fade(im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.BILINEAR), ease(k * 3))
            return im, ctx.W / 2, y
        first = Item(None, 0, 0, t_in, render=r_text, z=6)
    else:
        first = Item(final, ctx.W / 2, y, t_in, fx="pop", z=6)

    def bar(t):
        g = ease((t - t_in - 0.15) / 0.5)
        im = Image.new("RGBA", (bar_w, 10), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle((0, 0, max(2, int(bar_w * g)), 9), radius=5, fill=THEME.a1 + (255,))
        return im, ctx.W / 2 - bar_w / 2 + im.width / 2, y + final.height / 2 + 8
    return [first, Item(None, 0, 0, t_in, render=bar, z=6)]


def _same_text(a: str, b: str) -> bool:
    wa, wb = set(re.findall(r"\w+", a.lower())), set(re.findall(r"\w+", b.lower()))
    return bool(wa and wb) and wa <= wb                              # từ khóa nằm trọn trong một nhãn (trùng lặp)


def scene_items(ctx: Ctx, m: dict, rt: list, dur: float) -> list:
    items = BUILD[m["layout"]](ctx, m, rt, dur)
    if m["layout"] in PANELED:
        top = 0.06 if m["layout"] == "hub" else 0.14
        items.append(_panel(ctx, (ctx.W * 0.04, ctx.H * top, ctx.W * 0.96, ctx.H * (0.8 if m.get("callout") else 0.95))))
    texts = [nd.get("label", "") for nd in m["nodes"]] + [m.get("title", "")]
    if m.get("callout") and not any(_same_text(m["callout"], t) for t in texts if t):         # từ khóa trùng nhãn thì bỏ (tránh lặp chữ)
        items += callout_items(ctx, m["callout"], max(rt) + 0.7 if len(rt) > 1 else rt[0] + 0.9)
    return items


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


def make_bg(size) -> Image.Image:
    """Nền theo giao diện của clip: chuyển màu từ trên xuống + hai vầng sáng mờ (ánh sáng cố định theo khung hình; hoa văn nền và hạt sáng trôi theo camera ở scene_frames)."""
    from PIL import ImageOps
    W, H = size
    grad = Image.linear_gradient("L").resize((W, H))
    top, bot = Image.new("RGB", (W, H), THEME.bg0), Image.new("RGB", (W, H), THEME.bg1)
    im = Image.composite(bot, top, grad)
    for cx, cy, r, col in ((W * 0.18, H * 0.2, min(W, H) * 0.62, THEME.glow0), (W * 0.84, H * 0.82, min(W, H) * 0.68, THEME.glow1)):
        g = ImageOps.invert(Image.radial_gradient("L")).resize((int(r * 2), int(r * 2))).point(lambda v: int(max(0, v - 80) * 0.19 * 255 / 175))
        im.paste(Image.new("RGB", g.size, col), (int(cx - r), int(cy - r)), g)
    return im


def _deco_color(k: float = 0.35):
    return tuple(int(a + (b - a) * k) for a, b in zip(THEME.bg1, THEME.a1))


def draw_deco(fr: Image.Image, cam, t: float, W: int, H: int):
    """Hoa văn nền (chấm / đường chéo / lưới — mỗi bài một kiểu) + hạt sáng bay chậm; trôi theo camera với tốc độ khác nhau tạo chiều sâu."""
    d = ImageDraw.Draw(fr)
    step = max(24, int(min(W, H) * 0.07))
    col = _deco_color(0.12)
    if THEME.deco == "dots":
        gx0, gy0 = int(cam[0]) // step * step, int(cam[1]) // step * step
        for gy in range(gy0, int(cam[1]) + H + step, step):
            for gx in range(gx0, int(cam[0]) + W + step, step):
                x, y = gx - cam[0], gy - cam[1]
                d.ellipse((x - 1, y - 1, x + 1, y + 1), fill=col)
    elif THEME.deco == "grid":
        s2 = step * 3
        for gx in range(int(cam[0]) // s2 * s2, int(cam[0]) + W + s2, s2):
            d.line([(gx - cam[0], 0), (gx - cam[0], H)], fill=col, width=1)
        for gy in range(int(cam[1]) // s2 * s2, int(cam[1]) + H + s2, s2):
            d.line([(0, gy - cam[1]), (W, gy - cam[1])], fill=col, width=1)
    else:
        s2 = step * 2
        off = (cam[0] + cam[1]) % s2
        for k in range(-H // s2 - 2, (W + H) // s2 + 3):
            x = k * s2 - off
            d.line([(x, H), (x + H, 0)], fill=col, width=1)
    for i in range(22):                                                  # hạt sáng
        sx, sy = (i * 197 + 41) % 1000 / 1000.0, (i * 389 + 17) % 1000 / 1000.0
        sp = 6 + (i % 5) * 3
        par = 0.25 + (i % 4) * 0.15
        x = (sx * W - cam[0] * par) % W
        y = (sy * H - t * sp - cam[1] * par) % H
        tw = 0.5 + 0.5 * math.sin(t * (0.8 + (i % 3) * 0.5) + i)
        r = 1.5 + (i % 3) * 0.9
        d.ellipse((x - r, y - r, x + r, y + r), fill=_deco_color(0.15 + 0.4 * tw))


def world_cells(n: int, size) -> list:
    """Vị trí góc trên-trái (x, y) của từng cảnh trên bàn vẽ lớn: các cảnh xếp hình rắn (3 ô mỗi hàng) để camera lia sang phải / xuống / sang trái..."""
    W, H = size
    sx, sy = W * 1.12, H * 1.12
    k = 3
    out = []
    for i in range(n):
        a, b = i % k, i // k
        a = a if b % 2 == 0 else k - 1 - a
        out.append((a * sx, b * sy) if W >= H else (b * sx, a * sy))
    return out


def scene_frames(work: Path, i: int, size, dur: float, items: list, voice: Path, bg_big: Image.Image, cell=(0.0, 0.0), prev=None):
    """Vẽ từng khung hình → FFmpeg (ghép giọng đọc) → scene{i}.mp4.
    Mọi cảnh nằm trên MỘT bàn vẽ lớn: `cell` = góc của cảnh này; `prev` = (góc, các phần tử, thời lượng) của cảnh trước — camera lia từ cảnh trước sang cảnh này
    trong ~1 giây đầu (cảnh trước giữ nguyên hình cuối nên cắt giữa hai clip liền mạch), rồi đẩy vào chậm."""
    W, H = size
    n = int(math.ceil(dur * V.FPS))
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
            if prev is not None:
                k = ease((t - 0.05) / 1.0)
                cam = (lerp(prev[0][0], cell[0], k), lerp(prev[0][1], cell[1], k))
            else:
                k, cam = 1.0, cell
            fr = bg_big.copy()
            draw_deco(fr, cam, t, W, H)
            if prev is not None and k < 1.0:
                draw_items(fr, prev[1], prev[2], 0.0, prev[0][0] - cam[0], prev[0][1] - cam[1])
            draw_items(fr, items, t, 0.0, cell[0] - cam[0], cell[1] - cam[1])
            u_ = t / max(dur, 0.1)
            z = 1.0 + 0.05 * ease(u_)                             # đẩy vào chậm sau khi camera đã tới nơi
            cw, ch = W / z, H / z
            fr = fr.crop((int((W - cw) / 2), int((H - ch) / 2), int((W + cw) / 2), int((H + ch) / 2))).resize((W, H), Image.BILINEAR)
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
    set_theme(next((sc["motion"].get("theme") for sc in scenes if sc["motion"].get("theme")), ""), v.get("title", ""))
    work = V.VIDEO_DIR / str(video_id)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)

    def step(msg):
        db.video_update(video_id, progress=msg)
        V._log(msg)
    style = V.STYLES[cfg["tts_style"]][1]
    durations, total = [], len(scenes)
    bg_big = make_bg(size)
    cells = world_cells(total, size)
    prev = None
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
        items = scene_items(ctx, m, rt, dur)
        if m["title"]:
            items.append(Item(ctx.text(m["title"], 0.05, THEME.a1, maxw=int(ctx.W * 0.85), black=True), ctx.W / 2, ctx.H * 0.075, 0.1, z=7))
        scene_frames(work, i, size, dur, items, work / f"voice{i}.mp3", bg_big, cells[i], prev)
        prev = (cells[i], items, dur)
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
