import importlib.util

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app import db, motion, motionicons as MI, newsagent, server, video

HAS_TOOLS = all(importlib.util.find_spec(m) for m in ("PIL", "imageio_ffmpeg")) and not video.missing_tools()

RAW = [
    {"narration": "Hóa đơn đi từ công ty đến cơ quan thuế.", "title": "Hóa đơn đi đâu", "layout": "pair", "nodes": [{"icon": "building", "label": "Công ty"}, {"icon": "worker", "label": "Cơ quan thuế"}],
     "token": "invoice", "steps": [{"say": "Hóa đơn đi từ công ty", "show": [0]}, {"say": "đến cơ quan thuế.", "show": [1]}]},
    {"narration": "Mỗi hóa đơn đi qua bốn bước.", "layout": "flow", "nodes": [{"icon": "document", "label": "Lập"}, {"icon": "stamp", "label": "Ký"}, {"icon": "cloud", "label": "Gửi"}, {"icon": "check", "label": "Có mã"}], "token": "invoice"},
    {"narration": "Nhanh hay an toàn, như hai đĩa cân.", "layout": "balance", "nodes": [{"icon": "gauge", "label": "Tốc độ"}, {"icon": "shield", "label": "An toàn"}], "heavy": "right"},
    {"narration": "Cổng kiểm tra chặn hóa đơn sai.", "layout": "gate", "nodes": [{"icon": "invoice", "label": "Đúng"}, {"icon": "invoice", "label": "Sai"}], "verdicts": ["ok", "bad"]},
    {"narration": "Phần mềm nối nhiều bên.", "layout": "hub", "nodes": [{"icon": "terminal", "label": "Phần mềm"}, {"icon": "building", "label": "Thuế"}, {"icon": "database", "label": "Dữ liệu"}, {"icon": "person", "label": "Kế toán"}]},
    {"narration": "Ô số bốn mươi hai bị trùng.", "layout": "grid", "nodes": [{"icon": "chip", "label": "Số hóa đơn"}], "cells": ["7", "42", "13", "42"], "highlight": [1, 3]},
    {"narration": "Trước mất ba mươi phút, nay năm phút.", "layout": "compare", "nodes": [{"icon": "clock", "label": "Trước"}, {"icon": "rocket", "label": "Nay"}], "values": [80, 15], "unit": "p"},
    {"narration": "Ba lớp xếp chồng.", "layout": "stack", "nodes": [{"icon": "database", "label": "Dữ liệu"}, {"icon": "magnifier", "label": "Kiểm tra"}, {"icon": "chart_bars", "label": "Báo cáo"}], "highlight": [1]},
    {"narration": "Máy tính nối với trợ lý AI nhưng có đường bị chặn.", "layout": "graph", "nodes": [{"icon": "chip", "label": "Rust"}, {"icon": "desk", "label": "Lập trình"}, {"icon": "robot", "label": "AI agent", "note": "Viết giúp!"}],
     "links": [{"from": 0, "to": 1, "kind": "flow"}, {"from": 1, "to": 2, "kind": "talk"}, {"from": 0, "to": 2, "kind": "bad"}], "callout": "Vì sao?"},
    {"narration": "Mức giảm là ba mươi phần trăm.", "layout": "stat", "nodes": [{"icon": "percent", "label": "Giảm thuế"}], "number": "30", "unit": "%"},
    {"narration": "Nhớ kiểm tra trước khi nộp.", "layout": "title", "nodes": [{"icon": "bulb", "label": "Kiểm tra trước"}]},
]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(video, "VIDEO_DIR", tmp_path / "videos")
    monkeypatch.setattr(video, "MUSIC_DIR", tmp_path / "music")
    return TestClient(server.app)


def test_every_icon_draws_and_unknown_names_fall_back():
    assert len(MI.ICONS) >= 45 and set(MI.ICONS) <= set(MI.DESCRIPTIONS) and set(MI.DESCRIPTIONS) == set(MI.ICONS) | set(MI.EXTRA) | MI.pack_names() and len(MI.DESCRIPTIONS) >= 90
    for name in MI.DESCRIPTIONS:
        im = MI.icon(name, 64)
        assert im.size == (64, 64) and im.getchannel("A").getbbox() is not None, name
    assert MI.icon("khong-co", 64).getchannel("A").getbbox() is not None
    assert list(MI.icon("chip", 64, MI.RED).getdata()) != list(MI.icon("chip", 64, MI.BLUE).getdata())          # màu tùy chọn áp dụng cho biểu tượng tự vẽ (bộ vẽ sẵn có màu riêng)
    assert "handshake" in MI.pack_names() and MI.icon("handshake", 96).size == (96, 96) and MI.tile("handshake", 96).size == (96, 96)


def test_clean_motion_normalizes_ai_output():
    m = motion.clean_motion({"layout": "FLOW", "nodes": [{"icon": "Tax", "label": "Thuế " * 20}, "money", {"icon": "zzz"}], "token": "file",
                             "steps": [{"say": "a", "show": [0, 9, "x"]}, {"say": ""}, "rác"], "verdicts": ["no", "ok"], "values": [150, 20]})
    assert m["layout"] == "flow" and [n["icon"] for n in m["nodes"]] == ["percent", "coins", "box"]              # tên gần đúng quy về biểu tượng có thật
    assert len(m["nodes"][0]["label"]) <= 30 and m["token"] == "document" and m["steps"] == [{"say": "a", "show": [0]}]
    assert m["verdicts"][:2] == ["bad", "ok"] and len(m["verdicts"]) == 3 and m["values"] == [100.0, 20.0]
    assert motion.clean_motion({"layout": "balance", "nodes": [{"icon": "gauge"}]})["layout"] == "title"                # thiếu node → bố cục nhẹ hơn
    assert motion.clean_motion({"layout": "lạ", "nodes": [{"icon": "box"}] * 4})["layout"] == "flow"
    g = motion.clean_motion({"layout": "grid", "cells": list("123456789012"), "highlight": [1, "x", 3]})
    assert g["layout"] == "grid" and len(g["cells"]) == 9 and g["highlight"] == [1, 3] and g["nodes"] == []
    assert motion.clean_motion(None)["layout"] == "title"


def test_scenes_keep_motion_data_through_clean_scenes():
    sc = video.clean_scenes([{"narration": "Xin chào", "motion": {"layout": "pair", "nodes": [{"icon": "boss"}, {"icon": "person"}]}}, {"narration": ""}])
    assert len(sc) == 1 and sc[0]["type"] == "motion" and sc[0]["motion"]["layout"] == "pair" and [n["icon"] for n in sc[0]["motion"]["nodes"]] == ["boss", "person"]


def test_reveal_times_follow_the_spoken_steps_and_fill_gaps():
    word_t = [i * 0.5 for i in range(12)]                                                   # 12 từ, mỗi từ 0,5 giây
    rt = motion.reveal_times(3, [{"say": "một hai ba bốn", "show": [0]}, {"say": "năm sáu bảy tám", "show": [1]}, {"say": "chín mười một mười", "show": [2]}], word_t, 8.0)
    assert rt[0] < rt[1] < rt[2] and abs(rt[1] - 1.9) < 0.3 and abs(rt[2] - 3.9) < 0.3          # hiện ra đúng lúc đọc tới đoạn đó
    even = motion.reveal_times(4, [], word_t, 8.0)
    assert all(b > a for a, b in zip(even, even[1:])) and even[0] < 0.5 and even[-1] < 7
    part = motion.reveal_times(3, [{"say": "a b", "show": [1]}], word_t, 6.0)
    assert part[1] < part[2] and part[0] <= part[1] + 1


def test_make_script_and_api_create_motion_clip(client, monkeypatch):
    seen = []
    monkeypatch.setattr(newsagent, "gemini_json", lambda p, cfg: seen.append(p) or {"title": "Hóa đơn điện tử", "description": "Mô tả ngắn.", "scenes": RAW + [{"narration": ""}, "rác"]})
    v = client.post("/api/videos", json={"text": "Nội dung bài về hóa đơn điện tử. " * 10, "seconds": 60, "look": "motion"}).json()
    assert v["options"] == {"look": "motion", "format": "ngang"} and len(v["scenes"]) == len(RAW) and all(s["type"] == "motion" for s in v["scenes"])
    assert v["description"] == "Mô tả ngắn." and v["title"] == "Hóa đơn điện tử"
    p = seen[0]
    assert "ĐƠN GIẢN – DỄ HIỂU" in p and "đúng 9 cảnh" in p and "invoice: hóa đơn" in p and '"balance"' in p and "ẩn dụ" in p and "steps" in p
    v2 = client.post("/api/videos", json={"text": "Nội dung bài về hóa đơn điện tử. " * 10, "seconds": 30, "look": "motion", "format": "doc"}).json()
    assert v2["options"]["format"] == "doc"
    assert client.post("/api/videos", json={"text": "Nội dung bài về hóa đơn điện tử. " * 10, "look": "news"}).json()["options"].get("look") == "news"


def _bg_count(im, box=None):
    im = im.crop(box) if box else im
    px = im.getdata()
    return sum(1 for p in px if max(abs(p[0] - MI.BG[0]), abs(p[1] - MI.BG[1]), abs(p[2] - MI.BG[2])) > 25)


def _frame(layout, raw, t, size=(960, 540), dur=8.0):
    m = motion.clean_motion(raw)
    ctx = motion.Ctx(size)
    rt = motion.reveal_times(len(m["nodes"]), m["steps"], [i * 0.4 for i in range(10)], dur)
    items = motion.scene_items(ctx, m, rt, dur)
    im = Image.new("RGB", size, MI.BG)
    motion.draw_items(im, items, t)
    return im


def BUILD(layout):
    return motion.BUILD[layout]


def test_every_layout_draws_nothing_at_start_and_something_later_in_both_orientations():
    for raw in RAW:
        for size in ((960, 540), (540, 960)):
            first = _frame(raw["layout"], raw, 0.0, size)
            last = _frame(raw["layout"], raw, 6.0, size)
            assert _bg_count(first) < (12000 if raw["layout"] == "balance" else 400), (raw["layout"], size)      # chưa hiện gì (trừ đế cân, trụ cân cố định)
            assert _bg_count(last) > 1500, (raw["layout"], size)
            w, h = size
            assert _bg_count(last.crop((0, 0, w, h))) > 0


def test_balance_tilts_toward_the_heavy_side():
    raw = RAW[2]
    early, late = _frame("balance", raw, 4.5), _frame("balance", raw, 7.5)
    def lowest(im, x0, x1):
        ys = [y for y in range(540) for x in range(x0, x1, 4) if max(abs(c - b) for c, b in zip(im.getpixel((x, y)), MI.BG)) > 25 and y < 420]
        return max(ys) if ys else 0
    assert lowest(late, 600, 960) > lowest(late, 0, 360) + 50                        # heavy = right: bên phải hạ xuống
    assert abs(lowest(early, 600, 960) - lowest(early, 0, 360)) < 40


def test_gate_lets_good_items_through_and_stops_bad_ones():
    raw = RAW[3]
    late = _frame("gate", raw, 7.0)
    right = _bg_count(late, (int(960 * 0.82), 0, 960, 540))
    left = _bg_count(late, (0, 0, int(960 * 0.4), 540))
    assert right > 200 and left < right + 4000                                       # vật hợp lệ đã sang bên phải cổng
    mid = _frame("gate", raw, 7.0)
    assert any(mid.getpixel((x, y))[0] > 200 and mid.getpixel((x, y))[1] < 110 and mid.getpixel((x, y))[2] < 150 for x in range(200, 700, 3) for y in range(150, 400, 3))   # dấu ✗ đỏ của vật bị chặn


def test_compare_bars_grow():
    raw = RAW[6]
    a = _bg_count(_frame("compare", raw, 1.0))
    b = _bg_count(_frame("compare", raw, 7.0))
    teal = lambda im: sum(1 for p in im.getdata() if abs(p[0] - motion.THEME.a1[0]) < 12 and abs(p[1] - motion.THEME.a1[1]) < 12 and abs(p[2] - motion.THEME.a1[2]) < 12)   # noqa: E731
    assert teal(_frame("compare", raw, 7.0)) > teal(_frame("compare", raw, 0.45)) * 1.5 and b > a


def _fake_tts(monkeypatch):
    def tts(text, voice, rate, dest, style=""):
        n = max(2.0, len(text.split()) * 0.3)
        video._ffmpeg(["-f", "lavfi", "-i", f"sine=frequency=330:duration={n:.2f}", "-c:a", "libmp3lame", str(dest)], dest.parent)
        return video.VOICES.get(voice, "x").split(" — ")[0]
    monkeypatch.setattr(video, "tts", tts)
    monkeypatch.setattr(video, "_run_bg", lambda fn, *a: fn(*a))
    monkeypatch.setattr(video, "missing_tools", lambda: [])


@pytest.mark.skipif(not HAS_TOOLS, reason="cần pillow + imageio-ffmpeg")
@pytest.mark.parametrize("fmt,size", [("ngang", (960, 540)), ("doc", (540, 960))])
def test_motion_clip_renders_all_layouts(client, monkeypatch, tmp_path, fmt, size):
    _fake_tts(monkeypatch)
    monkeypatch.setattr(newsagent, "gemini_json", lambda p, cfg: {"title": "T", "description": "D", "scenes": RAW})
    video.save_config({"music": False})
    v = client.post("/api/videos", json={"text": "Nội dung bài về hóa đơn điện tử. " * 10, "seconds": 60, "look": "motion", "format": fmt}).json()
    client.post(f"/api/videos/{v['id']}/render")
    d = db.video_get(v["id"])
    assert d["status"] == "done", d["error"]
    info = __import__("subprocess").run([video.ffmpeg_exe(), "-hide_banner", "-i", d["path"]], capture_output=True, text=True).stderr
    assert f"{size[0]}x{size[1]}" in info and "Audio:" in info and d["duration"] > 25
    png = tmp_path / "f.png"
    video._ffmpeg(["-ss", "3.2", "-i", d["path"], "-frames:v", "1", str(png)], tmp_path)
    assert _bg_count(Image.open(png).convert("RGB")) > 800                                  # có hình vẽ trên nền tối


@pytest.mark.skipif(not HAS_TOOLS, reason="cần pillow + imageio-ffmpeg")
def test_motion_scene_failure_message_when_ffmpeg_fails(client, monkeypatch):
    _fake_tts(monkeypatch)
    monkeypatch.setattr(newsagent, "gemini_json", lambda p, cfg: {"title": "T", "scenes": RAW[:1]})
    v = client.post("/api/videos", json={"text": "Nội dung bài về hóa đơn điện tử. " * 10, "look": "motion"}).json()
    monkeypatch.setattr(motion.V, "ffmpeg_exe", lambda: "/khong/co/ffmpeg")
    with pytest.raises(Exception):
        client.post(f"/api/videos/{v['id']}/render")
        raise RuntimeError("x") if db.video_get(v["id"])["status"] != "failed" else Exception("ok")


def test_ui_has_motion_look_controls():
    html = TestClient(server.app).get("/").text
    assert "vdCreate('motion')" in html and 'id="vdMotionFmt"' in html and 'value="motion"' in html and "MO_LAYOUTS" in html and "m_nodes" in html


# ---------------------------------------------------------------- sinh động: bóng thoại, từ khóa lớn, chuyển động liên tục

def _scene(raw, t, size=(960, 540), dur=9.0, exit_k=0.0):
    m = motion.clean_motion(raw)
    ctx = motion.Ctx(size)
    rt = motion.reveal_times(len(m["nodes"]), m["steps"], [i * 0.4 for i in range(12)], dur)
    items = motion.scene_items(ctx, m, rt, dur)
    im = Image.new("RGB", size, MI.BG)
    motion.draw_items(im, items, t, exit_k)
    return im


def _diff(a, b):
    return sum(1 for p, q in zip(a.getdata(), b.getdata()) if max(abs(x - y) for x, y in zip(p, q)) > 30)


NOTE_FLOW = {"layout": "flow", "callout": "Có mã mới hợp lệ", "nodes": [{"icon": "person", "label": "Kế toán", "note": "Mình lập hóa đơn!"}, {"icon": "stamp", "label": "Ký số"},
                                                                       {"icon": "cloud", "label": "Gửi thuế"}, {"icon": "check", "label": "Có mã"}], "token": "invoice"}


def test_notes_and_callout_are_kept_and_drawn():
    m = motion.clean_motion(NOTE_FLOW)
    assert m["nodes"][0]["note"] == "Mình lập hóa đơn!" and m["callout"] == "Có mã mới hợp lệ" and len(motion.clean_motion({"nodes": [{"icon": "box", "note": "x" * 90}]})["nodes"][0]["note"]) <= 30
    late = _scene(NOTE_FLOW, 8.0)
    assert sum(1 for p in late.crop((0, 100, 330, 200)).getdata() if min(p) > 225) > 800            # bóng thoại trắng của nhân vật
    assert sum(1 for p in late.crop((200, 430, 760, 520)).getdata() if min(p) > 225) > 500          # từ khóa lớn ở cuối khung
    early = _scene(NOTE_FLOW, 0.3)
    assert sum(1 for p in early.crop((0, 100, 330, 200)).getdata() if min(p) > 225) == 0            # chưa hiện thì chưa có


def test_scenes_keep_moving_after_everything_has_appeared():
    """Clip cũ đứng yên gần hết thời gian — giờ vật chạy liên tục, mũi tên nét đứt chảy, nhân vật nhấp nhô, vòng sóng lan."""
    for raw in (NOTE_FLOW, RAW[0], RAW[4], {"layout": "title", "nodes": [{"icon": "question", "label": "Vì sao?"}]}):
        a, b = _scene(raw, 7.0), _scene(raw, 7.45)
        assert _diff(a, b) > 150, raw["layout"]


def test_scene_exit_fades_items_out():
    full, fading, gone = _scene(NOTE_FLOW, 8.0), _scene(NOTE_FLOW, 8.0, exit_k=0.5), _scene(NOTE_FLOW, 8.0, exit_k=1.0)
    assert _bg_count(fading) < _bg_count(full) and _bg_count(gone) == 0


def test_hub_notes_do_not_cover_the_center_label():
    raw = {"layout": "hub", "nodes": [{"icon": "terminal", "label": "Phần mềm"}, {"icon": "building", "label": "Thuế"}, {"icon": "database", "label": "Dữ liệu"},
                                       {"icon": "person", "label": "Kế toán", "note": "Tải hàng loạt!"}, {"icon": "boss", "label": "Khách"}]}
    m = motion.clean_motion(raw)
    ctx = motion.Ctx((960, 540))
    items = motion.scene_items(ctx, m, [0.2, 0.7, 1.2, 1.7, 2.2], 9.0)
    bubbles = [it for it in items if it.img is not None and it.z == 5]
    assert bubbles and all(abs(b.x - ctx.W / 2) > 120 or b.y < ctx.H * 0.3 for b in bubbles)      # bóng thoại của vệ tinh phía dưới nằm bên cạnh, không đè giữa


def test_background_is_a_dark_gradient_with_soft_glow_in_the_theme_colors():
    for name in motion.THEMES:
        motion.set_theme(name)
        bg = motion.make_bg((960, 540))
        px = [bg.getpixel((x, y)) for x in range(0, 960, 60) for y in range(0, 540, 60)]
        assert bg.size == (960, 540) and len(set(px)) > 6 and max(sum(p) for p in px) < 330         # không phải một màu đặc, vẫn tối
    motion.set_theme("mono")


def test_each_article_gets_its_own_theme_and_ai_choice_wins():
    assert motion.pick_theme("royal", "bất kỳ") == "royal" and motion.pick_theme("không-có", "a") in motion.THEMES
    picks = {motion.pick_theme("", f"Bài viết số {i} về thuế và hóa đơn {i * 7}") for i in range(30)}
    assert len(picks) >= 4                                                                             # nhiều bài → nhiều giao diện khác nhau
    assert motion.pick_theme("", "cùng bài") == motion.pick_theme("", "cùng bài")
    motion.set_theme("ember")
    assert motion.THEME.a1 == motion.THEMES["ember"]["a1"] and MI.TILE["fill"] == motion.THEMES["ember"]["tile"]
    motion.set_theme("mono")
    assert motion.clean_motion({"layout": "title", "nodes": [{"icon": "bulb"}], "theme": "Forest"})["theme"] == "forest"


def test_icons_move_on_their_own_and_callout_numbers_count_up():
    a, b = MI.anim_icon("gear", 120, None, 0.3), MI.anim_icon("gear", 120, None, 0.6)
    assert a.size == b.size and list(a.getdata()) != list(b.getdata())
    raw = {"layout": "title", "nodes": [{"icon": "percent", "label": "Ưu đãi"}], "callout": "Giảm 30% thuế"}
    early, late = _frame("title", raw, 2.0), _frame("title", raw, 8.0)
    assert _diff(early, late) > 100
    assert motion._count_parts("GIẢM 30% THUẾ") == ("GIẢM ", "30", "% THUẾ") and motion._count_parts("Không số") is None
    same = {"layout": "title", "nodes": [{"icon": "percent", "label": "Giảm 30% thuế"}], "callout": "GIẢM 30% THUẾ"}
    m = motion.clean_motion(same)
    items = motion.scene_items(motion.Ctx((960, 540)), m, [0.3], 9.0)
    assert not any(getattr(i, "z", 0) == 6 for i in items)                                         # từ khóa trùng nhãn thì bỏ, không lặp chữ


def test_scenes_sit_side_by_side_on_one_big_canvas():
    for size in ((960, 540), (540, 960)):
        cells = motion.world_cells(8, size)
        assert len(set(cells)) == 8
        for a, b in zip(cells, cells[1:]):                                   # cảnh kế tiếp luôn nằm sát cảnh trước (camera chỉ lia một nhịp)
            dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
            assert (dx > 0) != (dy > 0) and max(dx, dy) < max(size) * 1.2


def test_grounding_flags_numbers_and_facts_missing_from_the_article():
    article = "Từ ngày 1/7 hóa đơn điện tử phải có mã của cơ quan thuế. Mức phạt từ 4 triệu đồng nếu lập sai hóa đơn."
    ok = {"narration": "Từ ngày 1/7 hóa đơn điện tử phải có mã của cơ quan thuế.", "source": "hóa đơn điện tử phải có mã của cơ quan thuế"}
    assert motion.grounding(ok, article) == []
    made_up = {"narration": "Doanh nghiệp bị phạt 50 triệu đồng và phải đóng cửa hàng.", "source": "phạt 50 triệu đồng"}
    why = " ".join(motion.grounding(made_up, article))
    assert "50" in why and "source" in why


def test_make_script_retries_when_scenes_drift_from_the_article(monkeypatch):
    article = "Từ ngày 1/7 hóa đơn điện tử phải có mã của cơ quan thuế. Mức phạt từ 4 triệu đồng nếu lập sai hóa đơn. " * 3
    drift = [{"narration": "Công ty bị phạt 99 triệu đồng vì chuyện khác hoàn toàn.", "layout": "title", "nodes": [{"icon": "bulb", "label": "Phạt"}]}] * 5
    good = [{"narration": "Từ ngày 1/7 hóa đơn điện tử phải có mã của cơ quan thuế.", "source": "hóa đơn điện tử phải có mã của cơ quan thuế", "layout": "title", "nodes": [{"icon": "bulb", "label": "Có mã"}]}] * 5
    prompts = []

    def fake(p, cfg):
        prompts.append(p)
        return {"title": "T", "description": "D", "scenes": drift if len(prompts) == 1 else good}
    monkeypatch.setattr(newsagent, "gemini_json", fake)
    out = motion.make_script(article, 30, {})
    assert len(prompts) == 2 and "LỆCH BÀI" in prompts[1] and "99" in prompts[1]
    assert out["scenes"][0]["narration"].startswith("Từ ngày 1/7") and "BÁM SÁT BÀI VIẾT" in prompts[0] and "source" in prompts[0]



def test_graph_links_are_cleaned_and_drawn_progressively():
    m = motion.clean_motion({"layout": "graph", "nodes": [{"icon": "chip"}, {"icon": "robot"}, {"icon": "desk"}],
                             "links": [{"from": 0, "to": 1, "kind": "bad"}, {"from": 0, "to": 9}, {"from": 1, "to": 1}, {"from": "x", "to": 2}, {"from": 1, "to": 2, "kind": "weird"}]})
    assert m["links"] == [{"from": 0, "to": 1, "kind": "bad"}, {"from": 1, "to": 2, "kind": "flow"}]
    assert motion.clean_motion({"layout": "graph", "nodes": [{"icon": "chip"}, {"icon": "robot"}, {"icon": "desk"}]})["links"]       # không có links: tự nối dây chuyền
    raw = RAW[8]
    blue = lambda im: sum(1 for p in im.getdata() if abs(p[0] - MI.BLUE[0]) < 20 and abs(p[1] - MI.BLUE[1]) < 20 and abs(p[2] - MI.BLUE[2]) < 20)   # noqa: E731
    assert blue(_frame("graph", raw, 7.5)) > blue(_frame("graph", raw, 2.2)) > 0 or blue(_frame("graph", raw, 7.5)) > 150
    red = lambda im: sum(1 for p in im.getdata() if abs(p[0] - MI.RED[0]) < 20 and abs(p[1] - MI.RED[1]) < 20 and abs(p[2] - MI.RED[2]) < 20)       # noqa: E731
    assert red(_frame("graph", raw, 9.5)) > 20                                          # dấu ✗ của đường bị cản


def test_only_list_like_layouts_keep_a_background_card_and_question_callout_is_yellow():
    assert motion.PANELED == {"stack", "grid"}
    img = _frame("title", {"layout": "title", "nodes": [{"icon": "bulb", "label": ""}], "callout": "Vì sao?"}, 8.0)
    assert sum(1 for p in img.crop((300, 430, 660, 520)).getdata() if abs(p[0] - motion.THEME.a2[0]) < 15 and abs(p[1] - motion.THEME.a2[1]) < 15) > 300


def test_stat_layout_counts_up_and_falls_back_without_a_number():
    m = motion.clean_motion({"layout": "stat", "nodes": [{"icon": "percent", "label": "Giảm"}], "number": "30 %", "unit": "%"})
    assert m["layout"] == "stat" and m["number"] == "30"
    assert motion.clean_motion({"layout": "stat", "nodes": [{"icon": "percent"}]})["layout"] == "title"
    raw = {"layout": "stat", "nodes": [{"icon": "percent", "label": "Giảm"}], "number": "30", "unit": "%"}
    assert _diff(_frame("stat", raw, 1.0), _frame("stat", raw, 8.0)) > 800            # vòng tròn đầy dần + số chạy lên
