"""Thư viện biểu tượng phẳng (flat) vẽ bằng Pillow cho clip "Hoạt họa giải thích": nhân vật, máy tính, hóa đơn, cổng kiểm tra, khiên...
Mỗi biểu tượng vẽ trên lưới 100x100, phóng 4 lần rồi thu nhỏ để mịn cạnh; màu theo bảng màu nền tối (cam, xanh ngọc, vàng, xanh dương...).
"""
from PIL import Image, ImageDraw

BG = (16, 17, 22)
PANEL = (28, 30, 38)
PANEL2 = (44, 49, 62)
LINE = (120, 135, 155)
WHITE = (236, 240, 246)
ORANGE = (232, 118, 90)
TEAL = (82, 199, 184)
YELLOW = (242, 193, 78)
BLUE = (98, 170, 235)
RED = (224, 82, 77)
GREEN = (91, 199, 122)
PURPLE = (160, 107, 224)
SKIN = (240, 190, 150)
HAIR = (70, 50, 40)
GRAY = (150, 160, 175)
DARK = (24, 30, 38)
COLORS = {"orange": ORANGE, "teal": TEAL, "yellow": YELLOW, "blue": BLUE, "red": RED, "green": GREEN, "purple": PURPLE, "white": WHITE, "gray": GRAY}
S = 4                                                       # hệ số phóng khi vẽ


class _C:
    """Bút vẽ theo tọa độ 0..100."""
    def __init__(self, size: int):
        self.n = size * S
        self.im = Image.new("RGBA", (self.n, self.n), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)
        self.k = self.n / 100.0

    def p(self, *v):
        return [x * self.k for x in v]

    def rect(self, x0, y0, x1, y1, fill, r=0, outline=None, w=0):
        if r:
            self.d.rounded_rectangle(self.p(x0, y0, x1, y1), radius=r * self.k, fill=fill, outline=outline, width=int(w * self.k))
        else:
            self.d.rectangle(self.p(x0, y0, x1, y1), fill=fill, outline=outline, width=int(w * self.k))

    def ell(self, x0, y0, x1, y1, fill=None, outline=None, w=0):
        self.d.ellipse(self.p(x0, y0, x1, y1), fill=fill, outline=outline, width=int(w * self.k))

    def poly(self, pts, fill):
        self.d.polygon([(x * self.k, y * self.k) for x, y in pts], fill=fill)

    def line(self, pts, fill, w=3):
        self.d.line([(x * self.k, y * self.k) for x, y in pts], fill=fill, width=max(1, int(w * self.k)), joint="curve")

    def arc(self, box, a0, a1, fill, w=3):
        self.d.arc(self.p(*box), a0, a1, fill=fill, width=max(1, int(w * self.k)))

    def done(self, size: int):
        return _polish(self.im, self.n).resize((size, size), Image.LANCZOS)


def _polish(im: Image.Image, n: int) -> Image.Image:
    """Làm hình 'có chiều sâu' như tranh minh họa: đổ sáng từ trên xuống + viền tối mảnh bên trong mép (như nét viền hoạt hình)."""
    from PIL import ImageChops, ImageFilter
    a = im.getchannel("A")
    r = max(2, int(n * 0.014))
    edge = ImageChops.subtract(a, a.filter(ImageFilter.MinFilter(2 * r + 1)))              # dải mép trong của hình
    rgb = im.convert("RGB")
    grad = Image.linear_gradient("L").resize((n, n)).point(lambda v: int(255 - v * 0.09))   # sáng trên → tối dưới ~9% (nhẹ, để màu không xỉn)
    rgb = ImageChops.multiply(rgb, Image.merge("RGB", (grad, grad, grad)))
    dark = Image.new("RGB", (n, n), (14, 15, 20))
    rgb = Image.composite(Image.blend(rgb, dark, 0.38), rgb, edge)
    out = rgb.convert("RGBA")
    out.putalpha(a)
    return out


def _face(c, cx=50, cy=34, skin=SKIN, glasses=False):
    c.ell(cx - 15, cy - 16, cx + 15, cy + 14, skin)
    if glasses:
        c.ell(cx - 12, cy - 4, cx - 2, cy + 6, outline=DARK, w=1.6)
        c.ell(cx + 2, cy - 4, cx + 12, cy + 6, outline=DARK, w=1.6)
        c.line([(cx - 2, cy + 1), (cx + 2, cy + 1)], DARK, 1.6)
    else:
        c.ell(cx - 9, cy - 1, cx - 5, cy + 3, DARK)
        c.ell(cx + 5, cy - 1, cx + 9, cy + 3, DARK)
    c.arc((cx - 7, cy + 2, cx + 7, cy + 11), 20, 160, DARK, 1.6)


def person(c, color=BLUE):                                   # kế toán / người dùng (đeo kính)
    c.rect(22, 62, 78, 100, color, 14)
    c.poly([(42, 62), (58, 62), (50, 76)], WHITE)
    c.ell(34, 14, 66, 36, HAIR)
    _face(c, glasses=True)
    c.ell(34, 14, 66, 28, HAIR)


def worker(c, color=ORANGE):                                 # nhân viên kiểm tra / cơ quan thuế (mũ bảo hộ + áo phản quang)
    c.rect(22, 62, 78, 100, color, 14)
    c.rect(38, 62, 44, 100, YELLOW)
    c.rect(56, 62, 62, 100, YELLOW)
    _face(c)
    c.d.pieslice(c.p(30, 8, 70, 46), 180, 360, fill=YELLOW)
    c.rect(26, 26, 74, 32, YELLOW, 3)


def boss(c, color=PURPLE):                                   # sếp / khách hàng (áo vest, cà vạt)
    c.rect(20, 62, 80, 100, DARK, 14)
    c.poly([(40, 62), (60, 62), (50, 84)], WHITE)
    c.poly([(47, 66), (53, 66), (55, 90), (50, 94), (45, 90)], color)
    c.ell(34, 12, 66, 30, (200, 200, 205))
    _face(c, skin=SKIN)
    c.ell(34, 12, 66, 24, (200, 200, 205))


def people(c, color=TEAL):                                   # nhóm người
    for dx, col in ((-24, GRAY), (24, GRAY), (0, color)):
        c.ell(50 + dx - 11, 24, 50 + dx + 11, 46, SKIN)
        c.rect(50 + dx - 18, 52, 50 + dx + 18, 90, col, 12)


def computer(c, color=BLUE):
    c.rect(10, 12, 90, 66, GRAY, 7)
    c.rect(15, 17, 85, 61, PANEL2, 3)
    c.rect(22, 26, 56, 31, color, 2)
    c.rect(22, 37, 70, 41, GRAY, 2)
    c.rect(22, 47, 62, 51, GRAY, 2)
    c.rect(44, 66, 56, 80, GRAY)
    c.rect(28, 80, 72, 88, GRAY, 3)


def laptop(c, color=BLUE):
    c.rect(18, 20, 82, 68, GRAY, 5)
    c.rect(22, 24, 78, 64, PANEL2, 2)
    c.rect(28, 32, 58, 37, color, 2)
    c.rect(28, 44, 70, 48, GRAY, 2)
    c.poly([(6, 72), (94, 72), (86, 84), (14, 84)], LINE)


def phone(c, color=TEAL):
    c.rect(30, 8, 70, 92, GRAY, 9)
    c.rect(34, 18, 66, 80, PANEL2, 3)
    c.ell(46, 84, 54, 90, DARK)
    c.rect(38, 26, 62, 32, color, 2)
    c.rect(38, 40, 60, 44, GRAY, 2)
    c.rect(38, 50, 54, 54, GRAY, 2)


def server(c, color=TEAL):
    for i, y in enumerate((14, 42, 70)):
        c.rect(16, y, 84, y + 22, PANEL2, 5, outline=LINE, w=1.5)
        c.ell(24, y + 7, 32, y + 15, color if i != 1 else ORANGE)
        c.rect(46, y + 8, 76, y + 14, LINE, 2)


def database(c, color=BLUE):
    c.rect(18, 22, 82, 74, color)
    c.ell(18, 12, 82, 34, color)
    c.ell(18, 62, 82, 86, color)
    c.ell(18, 12, 82, 34, tuple(min(255, v + 40) for v in color))
    c.arc((18, 34, 82, 56), 0, 180, WHITE, 1.6)
    c.arc((18, 48, 82, 70), 0, 180, WHITE, 1.6)


def cloud(c, color=BLUE):
    c.ell(14, 44, 46, 76, color)
    c.ell(30, 26, 68, 68, color)
    c.ell(52, 40, 88, 76, color)
    c.rect(28, 56, 74, 76, color)


def document(c, color=BLUE):
    c.rect(22, 8, 78, 92, WHITE, 5)
    c.poly([(62, 8), (78, 24), (62, 24)], (200, 208, 220))
    for y in (34, 46, 58, 70):
        c.rect(30, y, 70 if y != 70 else 52, y + 5, GRAY, 2)
    c.rect(30, 20, 50, 26, color, 2)


def invoice(c, color=GREEN):                                 # hóa đơn có dấu $
    c.rect(20, 6, 80, 94, WHITE, 5)
    c.rect(20, 6, 80, 22, color, 5)
    c.rect(28, 12, 56, 17, WHITE, 2)
    for y in (32, 43, 54):
        c.rect(28, y, 72, y + 5, GRAY, 2)
    c.rect(28, 66, 48, 71, GRAY, 2)
    c.ell(56, 62, 76, 82, color)
    c.rect(64, 67, 68, 77, WHITE)


def folder(c, color=YELLOW):
    c.rect(10, 22, 44, 36, color, 4)
    c.rect(10, 30, 90, 82, color, 6)
    c.rect(10, 38, 90, 82, tuple(max(0, v - 25) for v in color), 6)


def stamp(c, color=RED):
    c.rect(40, 8, 60, 44, color, 8)
    c.rect(30, 44, 70, 56, color, 4)
    c.rect(20, 56, 80, 70, GRAY, 3)
    c.rect(14, 78, 86, 90, PANEL2, 3, outline=color, w=1.5)


def calculator(c, color=ORANGE):
    c.rect(20, 6, 80, 94, PANEL2, 8, outline=LINE, w=1.5)
    c.rect(27, 14, 73, 30, GREEN, 3)
    for r in range(4):
        for k in range(3):
            col = color if (k == 2 and r >= 1) else GRAY
            c.rect(27 + k * 16, 38 + r * 14, 27 + k * 16 + 12, 38 + r * 14 + 10, col, 2)


def coins(c, color=YELLOW):                                  # tiền / thuế
    for i, y in enumerate((70, 56, 42)):
        c.ell(18, y, 82, y + 22, tuple(max(0, v - 40) for v in color))
        c.ell(18, y - 6, 82, y + 16, color)
    c.rect(46, 24, 54, 44, WHITE, 2)
    c.ell(36, 12, 64, 34, color, outline=WHITE, w=2)


def banknote(c, color=GREEN):
    c.rect(8, 26, 92, 74, color, 5)
    c.rect(13, 31, 87, 69, tuple(min(255, v + 30) for v in color), 3)
    c.ell(38, 36, 62, 64, color)
    c.ell(14, 40, 24, 56, color)
    c.ell(76, 40, 86, 56, color)


def safe(c, color=GRAY):
    c.rect(12, 12, 88, 88, color, 8)
    c.rect(18, 18, 82, 82, PANEL2, 4)
    c.ell(34, 34, 66, 66, color)
    c.ell(42, 42, 58, 58, DARK)
    c.rect(48, 28, 52, 40, YELLOW)


def building(c, color=BLUE):                                 # cơ quan thuế / ngân hàng
    c.poly([(8, 34), (50, 8), (92, 34)], color)
    c.rect(12, 34, 88, 42, WHITE)
    for x in (18, 36, 54, 72):
        c.rect(x, 46, x + 10, 78, WHITE, 2)
    c.rect(8, 80, 92, 90, WHITE, 2)


def shield(c, color=TEAL):
    c.poly([(50, 6), (86, 18), (86, 52), (50, 94), (14, 52), (14, 18)], color)
    c.poly([(50, 14), (78, 24), (78, 50), (50, 84), (22, 50), (22, 24)], tuple(min(255, v + 35) for v in color))
    c.line([(36, 50), (47, 62), (66, 38)], WHITE, 7)


def lock(c, color=YELLOW):
    c.arc((28, 6, 72, 56), 180, 360, GRAY, 8)
    c.rect(20, 40, 80, 92, color, 8)
    c.ell(43, 54, 57, 68, DARK)
    c.rect(47, 62, 53, 80, DARK)


def key(c, color=YELLOW):
    c.ell(10, 30, 46, 66, color)
    c.ell(20, 40, 36, 56, BG)
    c.rect(44, 44, 92, 54, color, 3)
    c.rect(72, 54, 80, 68, color)
    c.rect(84, 54, 92, 64, color)


def gear(c, color=GRAY):
    import math
    cx = cy = 50
    pts = []
    for i in range(16):
        a0 = math.radians(i * 22.5 - 5)
        a1 = math.radians(i * 22.5 + 5)
        r = 44 if i % 2 == 0 else 34
        pts += [(cx + r * math.cos(a0), cy + r * math.sin(a0)), (cx + r * math.cos(a1), cy + r * math.sin(a1))]
    c.poly(pts, color)
    c.ell(22, 22, 78, 78, color)
    c.ell(36, 36, 64, 64, BG)


def clock(c, color=BLUE):
    c.ell(8, 8, 92, 92, color)
    c.ell(14, 14, 86, 86, WHITE)
    c.line([(50, 50), (50, 24)], DARK, 5)
    c.line([(50, 50), (68, 58)], DARK, 5)
    c.ell(46, 46, 54, 54, DARK)


def calendar(c, color=RED):
    c.rect(12, 16, 88, 90, WHITE, 6)
    c.rect(12, 16, 88, 36, color, 6)
    c.rect(28, 8, 34, 24, GRAY, 2)
    c.rect(66, 8, 72, 24, GRAY, 2)
    for r in range(3):
        for k in range(4):
            c.rect(20 + k * 16, 44 + r * 14, 30 + k * 16, 52 + r * 14, GRAY if (r, k) != (1, 2) else color, 2)


def bell(c, color=YELLOW):
    c.d.pieslice(c.p(22, 14, 78, 74), 180, 360, fill=color)
    c.rect(22, 44, 78, 74, color)
    c.rect(14, 70, 86, 80, color, 4)
    c.ell(42, 78, 58, 94, tuple(max(0, v - 40) for v in color))
    c.ell(44, 6, 56, 18, color)


def check(c, color=GREEN):
    c.ell(8, 8, 92, 92, color)
    c.line([(28, 52), (44, 68), (74, 34)], WHITE, 9)


def cross(c, color=RED):
    c.ell(8, 8, 92, 92, color)
    c.line([(32, 32), (68, 68)], WHITE, 9)
    c.line([(68, 32), (32, 68)], WHITE, 9)


def warning(c, color=YELLOW):
    c.poly([(50, 8), (94, 88), (6, 88)], color)
    c.rect(46, 34, 54, 64, DARK, 3)
    c.ell(45, 70, 55, 80, DARK)


def magnifier(c, color=BLUE):
    c.ell(10, 10, 66, 66, outline=color, w=8)
    c.ell(18, 18, 58, 58, (60, 90, 140))
    c.line([(60, 60), (90, 90)], color, 10)


def chart_bars(c, color=TEAL):
    c.rect(10, 90, 90, 94, GRAY)
    for x, h, col in ((14, 30, GRAY), (38, 50, color), (62, 74, ORANGE)):
        c.rect(x, 90 - h, x + 20, 90, col, 3)


def chart_line(c, color=GREEN):
    c.line([(10, 10), (10, 90), (92, 90)], GRAY, 3)
    c.line([(16, 74), (36, 50), (54, 62), (86, 22)], color, 5)
    c.poly([(86, 12), (94, 28), (78, 28)], color)


def pie(c, color=ORANGE):
    c.ell(10, 10, 90, 90, BLUE)
    c.d.pieslice(c.p(10, 10, 90, 90), -90, 30, fill=color)
    c.d.pieslice(c.p(10, 10, 90, 90), 30, 120, fill=GREEN)


def gauge(c, color=TEAL):                                    # đồng hồ tốc độ
    c.ell(8, 14, 92, 98, PANEL2, outline=color, w=4)
    c.arc((18, 24, 82, 88), 180, 360, GRAY, 4)
    c.line([(50, 62), (72, 38)], ORANGE, 5)
    c.ell(44, 56, 56, 68, WHITE)


def rocket(c, color=ORANGE):
    c.poly([(50, 6), (68, 30), (68, 66), (32, 66), (32, 30)], WHITE)
    c.ell(42, 28, 58, 44, BLUE)
    c.poly([(32, 46), (14, 72), (32, 66)], color)
    c.poly([(68, 46), (86, 72), (68, 66)], color)
    c.poly([(40, 68), (60, 68), (50, 94)], YELLOW)


def bug(c, color=RED):
    c.ell(28, 28, 72, 82, color)
    c.ell(36, 14, 64, 36, color)
    for y in (40, 54, 68):
        c.line([(28, y), (10, y - 8)], GRAY, 3)
        c.line([(72, y), (90, y - 8)], GRAY, 3)
    c.line([(46, 16), (38, 6)], GRAY, 2.5)
    c.line([(54, 16), (62, 6)], GRAY, 2.5)


def trash(c, color=GRAY):
    c.rect(24, 28, 76, 90, color, 6)
    c.rect(18, 18, 82, 28, color, 3)
    c.rect(40, 10, 60, 18, color, 3)
    for x in (36, 48, 60):
        c.rect(x, 40, x + 4, 78, PANEL2, 2)


def box(c, color=YELLOW):
    c.poly([(10, 30), (50, 12), (90, 30), (50, 48)], tuple(min(255, v + 30) for v in color))
    c.poly([(10, 30), (50, 48), (50, 90), (10, 72)], color)
    c.poly([(90, 30), (50, 48), (50, 90), (90, 72)], tuple(max(0, v - 35) for v in color))
    c.rect(44, 20, 56, 40, (255, 255, 255))


def chip(c, color=TEAL):
    for i in range(5):
        c.rect(24 + i * 11, 8, 30 + i * 11, 20, GRAY)
        c.rect(24 + i * 11, 80, 30 + i * 11, 92, GRAY)
        c.rect(8, 24 + i * 11, 20, 30 + i * 11, GRAY)
        c.rect(80, 24 + i * 11, 92, 30 + i * 11, GRAY)
    c.rect(18, 18, 82, 82, PANEL2, 6, outline=color, w=3)
    c.rect(34, 34, 66, 66, color, 4)


def terminal(c, color=GREEN):                                # khung mã / phần mềm
    c.rect(8, 14, 92, 86, PANEL2, 6, outline=LINE, w=1.5)
    c.rect(8, 14, 92, 28, GRAY, 6)
    for x, col in ((18, RED), (28, YELLOW), (38, GREEN)):
        c.ell(x - 4, 17, x + 4, 25, col)
    c.line([(20, 42), (32, 52), (20, 62)], color, 4)
    c.rect(38, 60, 66, 64, WHITE, 1)


def bulb(c, color=YELLOW):
    c.ell(22, 8, 78, 64, color)
    c.rect(36, 56, 64, 78, color, 4)
    c.rect(38, 80, 62, 88, GRAY, 3)
    c.line([(40, 30), (50, 42), (60, 30)], WHITE, 3)


def question(c, color=PURPLE):
    c.ell(8, 8, 92, 92, color)
    c.arc((32, 22, 68, 54), 160, 400, WHITE, 8)
    c.line([(50, 50), (50, 62)], WHITE, 8)
    c.ell(45, 72, 55, 82, WHITE)


def brick(c, color=ORANGE):                                  # tường gạch (chặn / rào cản)
    for r in range(5):
        for k in range(3):
            off = 0 if r % 2 == 0 else -15
            x = 6 + k * 32 + off
            c.rect(max(4, x), 8 + r * 17, min(96, x + 30), 8 + r * 17 + 14, color, 2)


def gate(c, color=RED):                                      # cổng kiểm tra (barrier)
    c.rect(10, 20, 22, 94, GRAY, 2)
    c.rect(78, 20, 90, 94, GRAY, 2)
    c.rect(4, 12, 96, 36, color, 4)
    for x in range(10, 92, 16):
        c.poly([(x, 36), (x + 8, 36), (x + 18, 12), (x + 10, 12)], WHITE)
    c.ell(44, 18, 56, 30, WHITE)


def truck(c, color=BLUE):
    c.rect(6, 28, 60, 70, color, 4)
    c.poly([(60, 40), (82, 40), (94, 56), (94, 70), (60, 70)], tuple(min(255, v + 30) for v in color))
    c.ell(16, 62, 36, 82, DARK)
    c.ell(68, 62, 88, 82, DARK)
    c.ell(22, 68, 30, 76, GRAY)
    c.ell(74, 68, 82, 76, GRAY)


def star(c, color=YELLOW):
    import math
    pts = []
    for i in range(10):
        r = 46 if i % 2 == 0 else 20
        a = math.radians(-90 + i * 36)
        pts.append((50 + r * math.cos(a), 54 + r * math.sin(a)))
    c.poly(pts, color)


def mail(c, color=BLUE):
    c.rect(8, 22, 92, 78, WHITE, 5)
    c.line([(10, 26), (50, 56), (90, 26)], color, 4)


def cart(c, color=ORANGE):
    c.line([(8, 14), (22, 14), (32, 62), (82, 62)], GRAY, 5)
    c.poly([(26, 26), (90, 26), (82, 54), (32, 54)], color)
    c.ell(34, 70, 48, 84, GRAY)
    c.ell(66, 70, 80, 84, GRAY)


def percent(c, color=ORANGE):                                # thuế suất %
    c.ell(8, 8, 92, 92, color)
    c.line([(66, 28), (34, 72)], WHITE, 7)
    c.ell(30, 28, 44, 42, WHITE)
    c.ell(56, 58, 70, 72, WHITE)


def robot(c, color=ORANGE):                                  # trợ lý AI (khối cam, hai mắt, chân ăng-ten) như "AI agent"
    for i in range(4):
        c.rect(26 + i * 15, 70, 32 + i * 15, 82, (170, 90, 70))
    c.rect(6, 36, 16, 50, color)
    c.rect(84, 36, 94, 50, color)
    c.rect(14, 22, 86, 72, color, 8)
    c.rect(28, 36, 38, 54, DARK, 2)
    c.rect(62, 36, 72, 54, DARK, 2)
    c.rect(40, 12, 60, 22, color, 3)


def desk(c, color=BLUE):                                     # người ngồi trước máy tính (lập trình viên / kế toán đang làm việc)
    c.rect(4, 34, 66, 78, GRAY, 5)
    c.rect(8, 38, 62, 70, PANEL2, 3)
    c.rect(13, 44, 34, 48, color, 2)
    c.rect(13, 53, 48, 57, GREEN, 2)
    c.rect(13, 62, 40, 66, YELLOW, 2)
    c.rect(30, 78, 40, 88, GRAY)
    c.rect(14, 88, 56, 94, (225, 215, 190), 3)
    c.rect(66, 66, 96, 100, (210, 110, 80), 8)
    c.ell(70, 36, 92, 62, SKIN)
    c.ell(70, 34, 92, 48, HAIR)
    c.ell(72, 45, 80, 53, outline=DARK, w=1.2)
    c.ell(82, 45, 90, 53, outline=DARK, w=1.2)


ICONS = {"person": person, "worker": worker, "boss": boss, "people": people, "computer": computer, "laptop": laptop, "phone": phone,
         "server": server, "database": database, "cloud": cloud, "document": document, "invoice": invoice, "folder": folder, "stamp": stamp,
         "calculator": calculator, "coins": coins, "banknote": banknote, "safe": safe, "building": building, "shield": shield, "lock": lock,
         "key": key, "gear": gear, "clock": clock, "calendar": calendar, "bell": bell, "check": check, "cross": cross, "warning": warning,
         "magnifier": magnifier, "chart_bars": chart_bars, "chart_line": chart_line, "pie": pie, "gauge": gauge, "rocket": rocket, "bug": bug,
         "trash": trash, "box": box, "chip": chip, "terminal": terminal, "bulb": bulb, "question": question, "brick": brick, "gate": gate,
         "truck": truck, "star": star, "mail": mail, "cart": cart, "percent": percent, "robot": robot, "desk": desk}
DESCRIPTIONS = {
    "person": "người / kế toán / người dùng (đeo kính)", "worker": "nhân viên kiểm tra / cơ quan thuế (mũ bảo hộ)", "boss": "sếp / khách hàng / chủ doanh nghiệp",
    "people": "nhóm người / nhân viên", "computer": "máy tính để bàn", "laptop": "laptop", "phone": "điện thoại", "server": "máy chủ", "database": "cơ sở dữ liệu / kho dữ liệu",
    "cloud": "đám mây / internet", "document": "tài liệu / văn bản / hồ sơ", "invoice": "hóa đơn", "folder": "thư mục / hồ sơ", "stamp": "con dấu / phê duyệt",
    "calculator": "máy tính tiền / tính toán", "coins": "tiền / thuế phải nộp", "banknote": "tờ tiền", "safe": "két sắt / bảo mật", "building": "cơ quan thuế / ngân hàng / công ty",
    "shield": "an toàn / bảo vệ", "lock": "khóa / bảo mật", "key": "chìa khóa / quyền truy cập", "gear": "xử lý / cài đặt / tự động", "clock": "thời gian / hạn nộp",
    "calendar": "lịch / kỳ báo cáo", "bell": "nhắc nhở / thông báo", "check": "đúng / đạt / hợp lệ", "cross": "sai / từ chối / không hợp lệ", "warning": "cảnh báo / rủi ro / phạt",
    "magnifier": "kiểm tra / tra cứu", "chart_bars": "biểu đồ cột / số liệu", "chart_line": "tăng trưởng / xu hướng", "pie": "tỷ lệ / cơ cấu", "gauge": "tốc độ / hiệu suất",
    "rocket": "nhanh / khởi động", "bug": "lỗi / sai sót", "trash": "rác / xóa / loại bỏ", "box": "gói hàng / dữ liệu / một mục", "chip": "bộ xử lý / máy tính",
    "terminal": "phần mềm / mã lệnh", "bulb": "ý tưởng / mẹo", "question": "câu hỏi / thắc mắc", "brick": "tường chặn / rào cản", "gate": "cổng kiểm tra / chốt chặn",
    "truck": "vận chuyển / giao hàng", "star": "nổi bật / ưu tiên", "mail": "thư / email", "cart": "mua hàng / giỏ hàng", "percent": "thuế suất / phần trăm / giảm giá", "robot": "trợ lý AI / chương trình tự động (AI agent)",
    "desk": "người đang ngồi làm việc trước máy tính"}

# ---- bộ biểu tượng vẽ sẵn (Fluent Emoji Flat của Microsoft, giấy phép MIT) đóng gói trong app/motion_icons.zip; tên nào có trong gói thì dùng, không có thì dùng bản tự vẽ bằng code
_PACK_PATH = __import__("pathlib").Path(__file__).with_name("motion_icons.zip")
_pack = None
_pack_img = {}


def _load_pack() -> dict:
    global _pack
    if _pack is None:
        _pack = {}
        try:
            import zipfile
            with zipfile.ZipFile(_PACK_PATH) as z:
                for n in z.namelist():
                    if n.endswith(".png"):
                        _pack[n[:-4]] = z.read(n)
        except (OSError, ValueError, KeyError):
            _pack = {}
    return _pack


def pack_names() -> set:
    return set(_load_pack())


def _pack_icon(name: str, size: int):
    key = (name, size)
    if key not in _pack_img:
        import io
        im = Image.open(io.BytesIO(_load_pack()[name])).convert("RGBA")
        _pack_img[key] = im.resize((size, size), Image.LANCZOS)
    return _pack_img[key].copy()


EXTRA = {
    "handshake": "thỏa thuận / hợp tác / ký kết", "target": "mục tiêu / đúng đích", "trophy": "thành tích / chiến thắng", "scales": "pháp luật / công bằng / cân nhắc",
    "megaphone": "thông báo / quảng bá", "puzzle": "mảnh ghép / giải pháp / khớp nhau", "link": "liên kết / kết nối", "globe": "toàn cầu / internet / quốc tế",
    "credit_card": "thẻ / thanh toán", "pencil": "ghi chép / chỉnh sửa", "pin": "ghim / ghi nhớ", "hourglass": "chờ đợi / sắp hết hạn", "fire": "nóng / khẩn cấp",
    "heart": "yêu thích / tận tâm", "thumbs_up": "đồng ý / tốt", "id_card": "căn cước / mã số thuế / định danh", "briefcase": "công việc / hồ sơ công tác",
    "money_bag": "túi tiền / lợi nhuận / ngân sách", "books": "quy định / tài liệu tham khảo / học tập", "wrench": "sửa chữa / điều chỉnh", "house": "hộ gia đình / nhà",
    "factory": "nhà máy / sản xuất", "airplane": "xuất nhập khẩu / công tác", "notes": "ghi chú / biên bản / tờ khai", "clipboard": "danh sách việc / biểu mẫu", "eyes": "theo dõi / chú ý",
    "sparkles": "mới / nổi bật / cải tiến", "crown": "cao cấp / ưu tiên", "medal": "giải thưởng / hạng nhất", "speech": "trao đổi / hỏi đáp", "siren": "báo động / sự cố",
    "stop": "dừng / cấm", "no_entry": "cấm / không được phép", "hammer": "xử lý / xử phạt / thi hành", "money_wings": "tiền thất thoát / chi tiêu", "chart_down": "giảm / sụt giảm",
    "battery": "năng lượng / nguồn lực", "wallet": "ví / quỹ", "lightning": "nhanh / tức thì", "printer": "in ấn / xuất báo cáo", "scroll": "văn bản pháp luật / nghị định",
    "hospital": "y tế / bệnh viện", "school": "giáo dục / trường học", "shopping_bags": "bán lẻ / mua sắm", "gem": "giá trị / quý", "microscope": "kiểm tra kỹ / nghiên cứu",
    "telephone": "liên hệ / hotline", "ledger": "sổ sách kế toán", "input_numbers": "nhập số liệu / dãy số / mã số", "open_folder": "mở hồ sơ / lưu trữ"}

DESCRIPTIONS.update({k: v for k, v in EXTRA.items() if k not in DESCRIPTIONS})

FREE = {"person", "worker", "boss", "people", "desk", "robot", "chip", "brick", "gate", "truck", "rocket", "bulb", "star", "key", "lock"}   # nhân vật / vật lớn đứng tự do; còn lại đặt trong ô nền tối

TILE = {"fill": PANEL, "border": (52, 56, 70)}                # màu ô nền bo góc — đổi theo giao diện (chủ đề) của từng clip

_cache = {}
_tiles = {}


def tile(name: str, size: int, color=None):
    """Biểu tượng đặt trong ô vuông tối bo góc có viền mờ (như logo ứng dụng trong clip mẫu); nhân vật / vật lớn đứng tự do không có ô."""
    if name in FREE or name in _load_pack():
        return icon(name, size, color)
    key = (name, size, tuple(color) if color else None, tuple(TILE["fill"]), tuple(TILE["border"]))
    if key not in _tiles:
        S2 = 3
        n = size * S2
        im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, n - 1, n - 1), radius=int(n * 0.22), fill=tuple(TILE["fill"]) + (255,), outline=tuple(TILE["border"]) + (255,), width=max(2, S2))
        ic = icon(name, int(size * 0.64), color)
        ic = ic.resize((ic.width * S2, ic.height * S2), Image.LANCZOS)
        im.paste(ic, ((n - ic.width) // 2, (n - ic.height) // 2), ic)
        _tiles[key] = im.resize((size, size), Image.LANCZOS)
    return _tiles[key].copy()


def icon(name: str, size: int, color=None):
    """Ảnh RGBA size x size của biểu tượng (có đệm bóng nhẹ không — để dễ ghép). Tên lạ → khung vuông có chữ cái đầu."""
    if name in _load_pack():
        return _pack_icon(name, size)
    key = (name, size, tuple(color) if color else None)
    if key not in _cache:
        c = _C(size)
        fn = ICONS.get(name)
        if fn is None:
            c.rect(14, 14, 86, 86, PANEL2, 12, outline=LINE, w=2)
            c.ell(38, 38, 62, 62, LINE)
        else:
            try:
                fn(c, color) if color else fn(c)
            except TypeError:
                fn(c)
        _cache[key] = c.done(size)
    return _cache[key].copy()



# ---------------------------------------------------------------- chuyển động nhẹ của từng biểu tượng (idle)

def idle(name: str, im: Image.Image, tt: float, ph: float = 0.0) -> Image.Image:
    """Biểu tượng 'sống': bánh răng quay, chuông lắc, tên lửa rung, kính lúp quét, con bọ ngọ nguậy, khiên / khóa đập nhịp, tiền nảy... → ảnh RGBA (lớn hơn một chút để không bị cắt góc)."""
    import math
    w, h = im.size
    pad = int(max(w, h) * 0.18)
    can = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    ox = oy = 0.0
    ang = 0.0
    sc = 1.0
    if name == "gear":
        ang = -tt * 45
    elif name == "bell":
        ang = 16 * math.sin(tt * 7 + ph) * (0.5 + 0.5 * math.sin(tt * 1.3))
    elif name == "magnifier":
        ox, oy = 0.08 * w * math.cos(tt * 2.2 + ph), 0.08 * h * math.sin(tt * 2.2 + ph)
    elif name == "rocket":
        oy = -0.06 * h * math.sin(tt * 4 + ph)
        ox = 0.015 * w * math.sin(tt * 23)
    elif name == "bug":
        ang = 9 * math.sin(tt * 9 + ph)
    elif name == "warning":
        ang = 7 * math.sin(tt * 16) * max(0.0, math.sin(tt * 2.1))
        sc = 1 + 0.05 * math.sin(tt * 4)
    elif name in ("shield", "lock", "safe", "check", "stamp", "key", "percent"):
        sc = 1 + 0.06 * math.sin(tt * 3.4 + ph)
    elif name in ("coins", "banknote", "box", "cart", "truck", "mail", "invoice", "document", "folder"):
        oy = -0.045 * h * abs(math.sin(tt * 2.6 + ph))
    elif name in ("clock", "calendar", "gauge"):
        ang = 5 * math.sin(tt * 2 + ph)
    elif name in ("bulb", "star"):
        sc = 1 + 0.08 * (0.5 + 0.5 * math.sin(tt * 4 + ph))
        ang = 4 * math.sin(tt * 1.7)
    elif name in ("person", "worker", "boss", "people", "desk", "robot"):
        oy = -0.025 * h * math.sin(tt * 3 + ph)
        sc = 1 + 0.012 * math.sin(tt * 5)
    else:
        sc = 1 + 0.035 * math.sin(tt * 2.6 + ph)
    if sc != 1.0:
        im = im.resize((max(1, int(w * sc)), max(1, int(h * sc))), Image.BILINEAR)
    can.paste(im, (int((can.width - im.width) / 2 + ox), int((can.height - im.height) / 2 + oy)), im)
    if ang:
        can = can.rotate(ang, resample=Image.BICUBIC)
    return can


def anim_icon(name: str, size: int, color=None, tt: float = 0.0, ph: float = 0.0):
    """Khung hình của biểu tượng đang 'sống': vật tự do chuyển động cả hình; vật trong ô nền thì ô đứng yên, hình bên trong cử động."""
    if name in FREE or name in _load_pack():
        return idle(name, icon(name, size, color), tt, ph)
    inner = icon(name, int(size * 0.64), color)
    fr = idle(name, inner, tt, ph)
    # xóa hình tĩnh bên trong ô: vẽ lại ô không có hình rồi dán hình động lên
    key = ("empty", size, tuple(TILE["fill"]), tuple(TILE["border"]))
    if key not in _tiles:
        S2 = 3
        n = size * S2
        im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        ImageDraw.Draw(im).rounded_rectangle((0, 0, n - 1, n - 1), radius=int(n * 0.22), fill=tuple(TILE["fill"]) + (255,), outline=tuple(TILE["border"]) + (255,), width=max(2, S2))
        _tiles[key] = im.resize((size, size), Image.LANCZOS)
    base = _tiles[key].copy()
    base.paste(fr, ((size - fr.width) // 2, (size - fr.height) // 2), fr)
    return base
