"""전체 빵판 배치도 (README 배선도 v2 + 손 그림 기준, 설계 변경 최소화).
실행:  python hardware/make_breadboard_full.py            -> hardware/images/breadboard_full.png
       python hardware/make_breadboard_full.py --afe-cap  -> hardware/images/breadboard_full_afecap.png (AFE 전원 100nF 추가판)
배치: 위 BB1(AFE) / 가운데 BB2(MCP4725) / 아래 BB3(③ 자극 회로, 출력은 더미 저항 전용)
열은 위에서부터 A~J, 행 번호 1~63 전부 표시. 레일은 위쪽 줄 = -(파랑), 아래쪽 줄 = +(빨강).
ESP32-S3-DevKitC-1: 윗줄 핀 = BB1 I열, 아랫줄 핀 = BB2 F열 (두 빵판에 걸침), USB = 1행 쪽.
모든 점퍼선에 '점퍼선 N' 번호를 붙이고, 그림 아래 표에 N번이 어느 칸 → 어느 칸인지 적는다."""
import math
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

for n in ["Malgun Gothic", "AppleGothic", "NanumGothic"]:
    if n in {f.name for f in matplotlib.font_manager.fontManager.ttflist}:
        plt.rcParams["font.family"] = n
        break
plt.rcParams["axes.unicode_minus"] = False
AFE_CAP = "--afe-cap" in sys.argv
BYPASS = "--bypass" in sys.argv          # 바꾼 설계: TL072 출력 대신 MCP4725 VOUT → 1k → 더미 (가진 부품만, 더미 시연용 임시 우회)

ROWS = 63
LET = dict(A=0, B=1, C=2, D=3, E=4, F=6, G=7, H=8, I=9, J=10)      # 위에서부터 A
Y0 = dict(BB1=0.0, BB2=-12.0, BB3=-31.4)                            # A열의 y
# 레일: 위쪽 줄 = -(파랑), 아래쪽 줄 = +(빨강).  값 = (+ y, - y)
RAIL = {("BB1", "top"): (1.6, 2.4), ("BB2", "bot"): (-24.4, -23.6),
        ("BB3", "top"): (-29.4, -28.6), ("BB3", "bot"): (-43.8, -43.0)}
NUMS = {"BB1": [6.2], "BB2": [-25.6], "BB3": [-27.4, -45.0], "MID": -11.0}
GREEN, ORANGE, RED, BLUE = "#2e7d32", "#ef6c00", "#d32f2f", "#1565c0"
FILL = {GREEN: "#e8f5e9", ORANGE: "#fff3e0", RED: "#ffebee", BLUE: "#e3f2fd"}


def H(b, col, row):
    return float(row), Y0[b] - LET[col]


def R(b, side, sign, row):
    p, m = RAIL[(b, side)]
    return float(row), p if sign == "+" else m


def ry(b, side, sign):
    return R(b, side, sign, 0)[1]


fig, ax = plt.subplots(figsize=(42, 52), dpi=100)
ax.set_xlim(-6, 67)
ax.set_ylim(-84, 11.5)
ax.set_aspect("equal")
ax.axis("off")

# ---------------- 빵판 ----------------
for b, y0 in Y0.items():
    ax.add_patch(Rectangle((0.3, y0 - 10.6), ROWS + 0.4, 11.2, fc="#fafafa", ec="#9e9e9e", lw=1.5, zorder=0))
    ax.add_patch(Rectangle((0.3, y0 - 5.6), ROWS + 0.4, 1.2, fc="#e0e0e0", ec="none", zorder=0))
    for c, k in LET.items():
        ax.text(-0.4, y0 - k, c, ha="right", va="center", fontsize=16, weight="bold")
        ax.text(ROWS + 1.4, y0 - k, c, ha="left", va="center", fontsize=16, weight="bold")
        for r in range(1, ROWS + 1):
            ax.plot(r, y0 - k, "s", ms=4.4, color="#bdbdbd", zorder=1)
    ax.text(-3.4, y0 - 5, b, ha="center", va="center", fontsize=28, weight="bold", rotation=90)
for key, ys in NUMS.items():
    for yy in (ys if isinstance(ys, list) else [ys]):
        for r in range(1, ROWS + 1):
            ax.text(r, yy, str(r), ha="center", va="center", fontsize=11, color="#212121",
                    weight="bold" if r % 5 == 0 else None, zorder=1)
for (b, side), (yp, ym) in RAIL.items():
    ax.add_patch(Rectangle((0.3, min(yp, ym) - 0.45), ROWS + 0.4, 1.7, fc="#f5f5f5", ec="#bdbdbd", lw=1, zorder=0))
    ax.text(-0.4, yp, "+", ha="right", va="center", color="red", fontsize=18, weight="bold")
    ax.text(-0.4, ym, "-", ha="right", va="center", color="blue", fontsize=20, weight="bold")
    for r in list(range(1, 31)) + list(range(33, ROWS + 1)):
        ax.plot(r, yp, "s", ms=4, color="#ef9a9a", zorder=1)
        ax.plot(r, ym, "s", ms=4, color="#90caf9", zorder=1)
    ax.text(31.5, (yp + ym) / 2, "끊김", ha="center", va="center", fontsize=9, color="#c62828")


def part(p0, p1, color, text, fs=11.5, h=0.82):
    """두 구멍 사이에 꽂는 부품(저항 등). p0, p1 = (x, y)."""
    (x0, y0), (x1, y1) = p0, p1
    if abs(y0 - y1) < 1e-6:
        ax.add_patch(FancyBboxPatch((min(x0, x1) - 0.35, y0 - h / 2), abs(x1 - x0) + 0.7, h,
                                    boxstyle="round,pad=0.05,rounding_size=0.3", fc=FILL[color], ec=color, lw=3, zorder=4))
        ax.text((x0 + x1) / 2, y0, text, ha="center", va="center", fontsize=fs, weight="bold", color=color, zorder=5)
    else:
        ax.plot([x0, x1], [y0, y1], color=color, lw=9, solid_capstyle="round", zorder=4, alpha=0.55)
        ax.text((x0 + x1) / 2, (y0 + y1) / 2, text, ha="center", va="center", fontsize=fs, weight="bold", color=color,
                zorder=5, bbox=dict(boxstyle="round,pad=0.1", fc="white", ec=color))
    for x, y in (p0, p1):
        ax.plot(x, y, "o", ms=9, color=color, mec="k", zorder=6)


def mark(p, n, color, text="", side="right", fs=11):
    x, y = p
    ax.plot(x, y, "o", ms=17, color=color, zorder=6)
    ax.text(x, y, n, ha="center", va="center", fontsize=11, color="white", weight="bold", zorder=7)
    if text:
        ax.text(x + (0.55 if side == "right" else -0.55), y, text, ha="left" if side == "right" else "right", va="center",
                fontsize=fs, color=color, weight="bold", zorder=7, bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none"))


def pin(x, y, color="#fdd835"):
    ax.plot(x, y, "o", ms=9, color=color, mec="k", mew=1.2, zorder=6)


JLIST = []


def jumper(pts, color, desc, style="-", seg=None, frac=0.5):
    """점퍼선 하나: 선을 그리고 가장 긴 구간(또는 seg번째 구간) 위에 '점퍼선 N' 번호표를 선 방향으로 붙인다."""
    n = len(JLIST) + 1
    JLIST.append((n, desc, color))
    xs, ys = zip(*pts)
    ax.plot(xs, ys, linestyle=style, color=color, lw=3.2, solid_capstyle="round", zorder=7, alpha=0.95)
    for pt in (pts[0], pts[-1]):
        ax.plot(*pt, "o", ms=9, color=color, mec="k", mew=1, zorder=8)
    segs = list(zip(pts[:-1], pts[1:]))
    i = seg if seg is not None else max(range(len(segs)), key=lambda k: math.dist(*segs[k]))
    (x0, y0), (x1, y1) = segs[i]
    ang = math.degrees(math.atan2(y1 - y0, x1 - x0))
    if ang > 90:
        ang -= 180
    if ang < -90:
        ang += 180
    ax.text(x0 + (x1 - x0) * frac, y0 + (y1 - y0) * frac, f"점퍼선 {n}", rotation=ang, rotation_mode="anchor",
            ha="center", va="center", fontsize=9.5, color=color, weight="bold", zorder=9,
            bbox=dict(boxstyle="round,pad=0.12", fc="white", ec=color, lw=1))


# =============== ESP32 (BB1 I열 + BB2 F열에 걸침, 1~22행) ===============
ESP_BB1 = ["GND", "5V", "14", "13", "12", "11", "10", "9", "46", "3", "8", "18", "17", "16", "15", "7", "6", "5", "4",
           "RST", "3V3", "3V3"]                                       # BB1 I열
ESP_BB2 = ["GND", "GND", "19", "20", "21", "47", "48", "45", "0", "35", "36", "37", "38", "39", "40", "41", "42", "2", "1",
           "RX", "TX", "GND"]                                         # BB2 F열
USED = {"GND", "3V3", "5V", "14", "10", "8", "4", "5", "6", "7", "15", "16", "17", "39", "40", "41", "2", "1"}
yT, yB = H("BB1", "I", 1)[1], H("BB2", "F", 1)[1]
ax.add_patch(FancyBboxPatch((0.55, yB + 0.45), 22.0, yT - yB - 0.9, boxstyle="round,pad=0.1", fc="#424242", ec="#111",
                            lw=2, zorder=3))
ax.add_patch(Rectangle((-1.3, (yT + yB) / 2 - 1.2), 1.8, 2.4, fc="#bdbdbd", ec="#111", zorder=3))
ax.text(-0.4, (yT + yB) / 2, "USB", ha="center", va="center", fontsize=11, rotation=90, zorder=4)
ax.text(11.5, (yT + yB) / 2, "ESP32-S3-DevKitC-1  (두 빵판에 걸침)\n윗줄 핀 = BB1 I열 → 점퍼선은 같은 행 F·G·H 칸\n"
        "아랫줄 핀 = BB2 F열 → 점퍼선은 같은 행 G·H·I·J 칸", ha="center", va="center", fontsize=14, color="white",
        weight="bold", zorder=5)
for i in range(22):
    for lab, y, dy in ((ESP_BB1[i], yT, -1.2), (ESP_BB2[i], yB, 1.2)):
        pin(i + 1, y)
        on = lab in USED
        ax.text(i + 1, y + dy, lab, ha="center", va="center", fontsize=10 if len(lab) < 4 else 8.5, rotation=90,
                color="#ffeb3b" if on else "#9e9e9e", weight="bold" if on else None, zorder=5)

# =============== BB1 : AFE (CJMCU-1292) ===============
CJ = ["VDD", "PWDN/\nRESET", "START", "DRDY", "CS", "MOSI", "MISO", "SCK", "GPIO1", "GPIO2", "CLK", "GND"]
ax.add_patch(FancyBboxPatch((7.4, 0.5), 12.2, 4.3, boxstyle="round,pad=0.12", fc="#7b1fa2", ec="k", lw=2, zorder=4))
for i, lab in enumerate(CJ):
    pin(8 + i, 0.0)
    ax.text(8 + i, 2.7, lab, ha="center", va="center", fontsize=10, color="white", weight="bold", zorder=6)
ax.text(13.5, 7.4, "CJMCU-1292 (ADS1292R) · 핀 = BB1 A열 8~19행 · 3.5mm 잭 = 이어클립 (뇌파 측정)", ha="center",
        fontsize=14, weight="bold", color="#7b1fa2", bbox=dict(fc="white", ec="none", pad=0.3), zorder=9)
AFE = [("GPIO17", 13, "PWDN/RESET", 9, "#6d4c41"), ("GPIO16", 14, "START", 10, "#d81b60"),
       ("GPIO15", 15, "DRDY", 11, "#546e7a"), ("GPIO7", 16, "CS", 12, "#9e9d24"),
       ("GPIO5", 18, "MOSI", 13, "#00838f"), ("GPIO6", 17, "MISO", 14, "#ff6f00"),
       ("GPIO4", 19, "SCK", 15, "#2e7d32")]
for k, (gp, er, cp, cr, col) in enumerate(AFE):
    jumper([H("BB1", "G", er), H("BB1", "C", cr)], col, f"BB1 G/{er} (ESP32 {gp}) → BB1 C/{cr} (CJMCU {cp})",
           frac=0.14 + 0.12 * k)
jumper([H("BB1", "G", 22), (22, -3.5), (8.3, -3.5), (8.3, -3.0), H("BB1", "D", 8)], RED,
       "BB1 G/22 (ESP32 3V3) → BB1 D/8 (CJMCU VDD)", seg=0)
jumper([H("BB1", "G", 1), (1, -3.75), (19.3, -3.75), (19.3, -3.0), H("BB1", "D", 19)], BLUE,
       "BB1 G/1 (ESP32 GND) → BB1 D/19 (CJMCU GND)", seg=0)
for x in (16, 17, 18):                                   # CJMCU GPIO1 · GPIO2 · CLK = 연결 안 함
    ax.text(x, -1.0, "X", ha="center", va="center", fontsize=13, color="#9e9e9e", weight="bold", zorder=9)
ax.text(19.6, -1.0, "← GPIO1·GPIO2·CLK 연결 안 함", fontsize=10.5, color="#757575", weight="bold", va="center", zorder=9)
if AFE_CAP:
    part(H("BB1", "C", 8), H("BB1", "C", 6), RED, "100nF", fs=10.5)
    jumper([H("BB1", "D", 6), (5.6, -3.0), (5.6, ry("BB1", "top", "-")), R("BB1", "top", "-", 5)], BLUE,
           "BB1 D/6 (100nF 다른 쪽 다리 행) → BB1 - 레일 5행 (GND)")
    ax.text(30.0, 7.4, "[추가판] 100nF: C/8(CJMCU VDD와 같은 8행) ↔ C/6(빈 6행), 6행 → 점퍼선 → GND", fontsize=12,
            color=RED, weight="bold", zorder=9, bbox=dict(fc="white", ec=RED, pad=0.3))

# =============== BB2 : MCP4725 + 전원 레일 + LED ===============
MC = ["VOUT", "A0", "SDA", "SCL", "GND", "VDD"]
yJ2 = H("BB2", "J", 1)[1]
ax.add_patch(FancyBboxPatch((35.45, yJ2 - 3.35), 6.1, 2.95, boxstyle="round,pad=0.1", fc="#283593", ec="k", lw=2, zorder=4))
ax.text(38.5, yJ2 - 4.2, "MCP4725 (DAC) · BB2 J열 36~41행", ha="center", fontsize=12, weight="bold", color="#283593",
        bbox=dict(fc="white", ec="none", pad=0.3), zorder=9)
for i, lab in enumerate(MC):
    pin(36 + i, yJ2)
    ax.text(36 + i, yJ2 - 1.75, lab, ha="center", va="center", fontsize=10, color="white", weight="bold", zorder=6)
P2, M2 = ry("BB2", "bot", "+"), ry("BB2", "bot", "-")
jumper([H("BB1", "H", 21), (23.4, -8.0), (23.4, P2), R("BB2", "bot", "+", 24)], RED,
       "BB1 H/21 (ESP32 3V3) → BB2 + 레일 24행")
jumper([H("BB2", "J", 22), R("BB2", "bot", "-", 22)], BLUE, "BB2 J/22 (ESP32 GND) → BB2 - 레일 22행")
jumper([R("BB2", "bot", "-", 29), (29, M2 + 0.45), (34, M2 + 0.45), R("BB2", "bot", "-", 34)], BLUE,
       "BB2 - 레일 29행 → 34행 (레일 잇기)")
jumper([R("BB2", "bot", "+", 29), (29, P2 - 0.45), (34, P2 - 0.45), R("BB2", "bot", "+", 34)], RED,
       "BB2 + 레일 29행 → 34행 (레일 잇기)")
jumper([H("BB2", "I", 38), (38, -22.55), (18, -22.55), H("BB2", "J", 18)], ORANGE,
       "BB2 I/38 (MCP4725 SDA) → BB2 J/18 (ESP32 GPIO2)", frac=0.35)
jumper([H("BB2", "I", 39), (39, -22.95), (19.4, -22.95), (19.4, -22.0), H("BB2", "J", 19)], "#f9a825",
       "BB2 I/39 (MCP4725 SCL) → BB2 J/19 (ESP32 GPIO1)", frac=0.7)
jumper([H("BB2", "G", 40), (43, -19.0), (43, M2), R("BB2", "bot", "-", 43)], BLUE,
       "BB2 G/40 (MCP4725 GND) → BB2 - 레일 43행", seg=1)
jumper([H("BB2", "H", 41), (44.6, -20.0), (44.6, P2), R("BB2", "bot", "+", 45)], RED,
       "BB2 H/41 (MCP4725 VDD) → BB2 + 레일 45행", seg=1)
jumper([H("BB1", "H", 3), (3, -6.5), (36.6, -6.5), (36.6, -20.0), H("BB2", "H", 36)], "#43a047",
       "BB1 H/3 (ESP32 GPIO14) → BB2 H/36 (MCP4725 VOUT 행, DAC 전압 모니터)")
jumper([H("BB1", "H", 7), (7, -4.85), (52, -4.85), H("BB2", "F", 52)], "#e53935",
       "BB1 H/7 (ESP32 GPIO10) → BB2 F/52 (LED 표시등 쪽 330Ω)", frac=0.7)
part(H("BB2", "G", 52), H("BB2", "G", 56), RED, "330Ω", fs=11)
yh = H("BB2", "H", 56)[1]
ax.plot([56, 58], [yh, yh], color="#757575", lw=3, zorder=7)
ax.add_patch(plt.Circle((57, yh), 0.55, fc="#ff5252", ec="k", lw=1.5, zorder=8))
ax.text(57, yh + 0.9, "LED", ha="center", fontsize=11, color=RED, weight="bold", zorder=9)
ax.text(55.0, yh - 0.75, "긴 다리(+) H/56", ha="center", fontsize=9.5, color=RED, weight="bold", zorder=9)
ax.text(59.6, yh - 0.75, "짧은(-) H/58", ha="center", fontsize=9.5, color=RED, weight="bold", zorder=9)
jumper([H("BB2", "I", 58), R("BB2", "bot", "-", 58)], BLUE, "BB2 I/58 (LED 짧은 다리 행) → BB2 - 레일 58행")

# 마이크 (선을 길게 늘어뜨린 지금 상태 그대로, 빵판 밖)
MY = -47.4
MIC = [("SD", [H("BB2", "J", 14)], "BB2 J/14 (ESP32 GPIO39)", GREEN),
       ("SCK", [H("BB2", "J", 15)], "BB2 J/15 (ESP32 GPIO40)", GREEN),
       ("WS", [H("BB2", "J", 16)], "BB2 J/16 (ESP32 GPIO41)", GREEN),
       ("VDD", [(17, -21.6), (22.9, -21.6), (22.9, -8.0), H("BB1", "H", 22)], "BB1 H/22 (ESP32 3V3) [확인]", BLUE),
       ("GND", [(18, -21.45), (2, -21.45), H("BB2", "I", 2)], "BB2 I/2 (ESP32 GND 핀)", GREEN),
       ("L/R", [(19, -21.3), (1, -21.3), H("BB2", "I", 1)], "BB2 I/1 (ESP32 GND 핀)", GREEN)]
for i, (p, path, dst, col) in enumerate(MIC):
    x = 14 + i
    pin(x, MY, col)
    jumper([(x, MY)] + path, col, f"마이크 {p} → {dst}", style="--", seg=0, frac=0.18 + 0.04 * i)
ax.add_patch(FancyBboxPatch((13.4, MY - 2.6), 6.2, 2.3, boxstyle="round,pad=0.15", fc=FILL[GREEN], ec=GREEN, lw=3, zorder=4))
ax.text(16.5, MY - 1.45, "INMP441 마이크 (빵판 밖)\n선을 길게 늘어뜨린 지금 상태 그대로", ha="center", va="center", fontsize=10.5,
        color=GREEN, weight="bold", zorder=5)
for i, p in enumerate(["SD", "SCK", "WS", "VDD", "GND", "L/R"]):
    ax.text(14 + i, MY + 0.6, p, ha="center", va="center", fontsize=9.5, color=GREEN, weight="bold", zorder=9)

# =============== BB3 : ③ 자극 회로 (v2 배치, 출력 = 더미 저항) ===============
B3 = lambda c, r: H("BB3", c, r)
T3P, T3M = ry("BB3", "top", "+"), ry("BB3", "top", "-")
B3P, B3M = ry("BB3", "bot", "+"), ry("BB3", "bot", "-")
part(B3("J", 30), B3("J", 36), GREEN, "Rs 1k")
part(B3("I", 24), B3("I", 32), GREEN, "R3 10k")
part(B3("H", 26), B3("H", 31), GREEN, "R1 10k")
part(B3("G", 32), B3("G", 36), GREEN, "R4 10k")
part(B3("I", 36), B3("I", 40), BLUE, "Rf 1k")
if BYPASS:
    gx0, gy = B3("G", 40)
    ax.plot([40, 44], [gy, gy], color=RED, lw=2, ls=":", zorder=6)              # 뺀 점퍼선 자리 (점선)
    ax.plot(40, gy, "x", ms=14, mew=3, color=RED, zorder=9)
    ax.text(38.6, gy + 0.62, "G/40–G/44 점퍼선 뺌", ha="center", fontsize=10, color=RED, weight="bold", zorder=9,
            bbox=dict(fc="white", ec=RED, pad=0.15))
else:
    part(B3("G", 40), B3("G", 44), ORANGE, "C 자리", fs=10.5)
part(B3("H", 44), B3("H", 48), GREEN, "100k")
part(B3("J", 44), B3("J", 48), GREEN, "더미 1k")
part(B3("B", 26), B3("B", 33), GREEN, "10k (분압)")
part(B3("G", 30), B3("G", 28), ORANGE, "10k", fs=10)            # R2 11k = 10k + 1k 직렬 (28행 = 중간점)
part(B3("F", 28), B3("G", 31), ORANGE, "1k", fs=10)
ax.text(27.3, H("BB3", "D", 1)[1], "R2 11k = 10k + 1k 직렬\n(28행 = 중간점)", ha="right", va="center", fontsize=10.5,
        color=ORANGE, weight="bold", zorder=9, bbox=dict(fc="white", ec=ORANGE, pad=0.25))
ax.add_patch(FancyBboxPatch((29.55, H("BB3", "F", 1)[1] - 0.45), 3.9, 2.9, boxstyle="round,pad=0.05", fc=FILL[ORANGE],
                            ec=ORANGE, lw=3.5, zorder=4))
for i, (fpin, epin) in enumerate(zip((1, 2, 3, 4), (8, 7, 6, 5))):
    pin(30 + i, H("BB3", "F", 1)[1])
    pin(30 + i, H("BB3", "E", 1)[1])
    ax.text(30 + i, H("BB3", "F", 1)[1] + 0.55, str(fpin), ha="center", va="center", fontsize=10, color=ORANGE,
            weight="bold", zorder=6)
    ax.text(30 + i, H("BB3", "E", 1)[1] - 0.55, str(epin), ha="center", va="center", fontsize=10, color=ORANGE,
            weight="bold", zorder=6)
ax.text(31.5, (H("BB3", "F", 1)[1] + H("BB3", "E", 1)[1]) / 2, "TL072", ha="center", va="center", fontsize=13,
        color=ORANGE, weight="bold", zorder=6)
mark(B3("I", 33), "1", GREEN)
mark(B3("H", 33), "2", ORANGE, "제거", fs=10.5)
mark(B3("A", 30), "3", GREEN)
mark(B3("D", 30), "4", GREEN, "100nF", side="left", fs=10.5)
mark(B3("C", 33), "5", GREEN, "10k", side="left", fs=10.5)
mark(B3("I", 48), "6", GREEN)
mark(B3("I", 56), "M", RED)
ax.text(50.0, H("BB3", "B", 1)[1], "J/44·J/48 = 더미 저항 1k (출력 확인용) · 전극/사람 몸 연결 금지", ha="center",
        fontsize=11.5, color=RED, weight="bold", zorder=9, bbox=dict(fc="white", ec=RED, pad=0.25))
jumper([B3("A", 31), (31, -30.8), (32, -30.8), B3("A", 32)], RED, "BB3 A/31 → A/32 (TL072 7번↔6번 핀)")
jumper([R("BB3", "top", "-", 1), (0.0, T3M), (0.0, B3M), R("BB3", "bot", "-", 1)], BLUE,
       "BB3 위 - 레일 1행 → 아래 - 레일 1행 (GND 잇기, 빵판 왼쪽 바깥으로)")
jumper([R("BB3", "top", "-", 29), (29, T3M + 0.45), (34, T3M + 0.45), R("BB3", "top", "-", 34)], BLUE,
       "BB3 위 - 레일 29행 → 34행 (레일 잇기)")
jumper([R("BB3", "bot", "-", 29), (29, B3M + 0.45), (34, B3M + 0.45), R("BB3", "bot", "-", 34)], BLUE,
       "BB3 아래 - 레일 29행 → 34행 (레일 잇기)")
jumper([B3("J", 26), (26, B3M), R("BB3", "bot", "-", 26)], RED, "BB3 J/26 (R1 입력) → 아래 - 레일 26행 (GND)")
jumper([B3("I", 48), (48.4, -40.4), (48.4, B3M), R("BB3", "bot", "-", 49)], BLUE, "BB3 I/48 ⑥ → 아래 - 레일 49행 (GND)", seg=1)
jumper([B3("D", 30), (29.6, -34.4), (29.6, T3M), R("BB3", "top", "-", 29)], BLUE,
       "BB3 D/30 ④ (100nF 다른 쪽) → 위 - 레일 29행 (GND)", seg=1)
jumper([B3("C", 33), (33.4, -33.4), (33.4, T3M), R("BB3", "top", "-", 35)], BLUE,
       "BB3 C/33 ⑤ (10k 다른 쪽) → 위 - 레일 35행 (GND)", seg=1)
jumper([B3("I", 44), (44.3, -40.5), (52.0, -40.5), B3("H", 52)], RED, "BB3 I/44 (출력 44행) → BB3 H/52 (분압 위 10k)", seg=1)
part(B3("H", 52), B3("H", 56), RED, "10k (위)")
part(B3("G", 56), B3("G", 60), RED, "10k (아래)")
jumper([B3("J", 60), R("BB3", "bot", "-", 60)], BLUE, "BB3 J/60 (분압 아래 10k 끝) → 아래 - 레일 60행 (GND)")

# 빵판 사이 점퍼선
jumper([H("BB1", "H", 2), (2, -7.0), (-1.6, -7.0), (-1.6, -26.6), (30.6, -26.6), (30.6, -31.4), B3("A", 30)], "#b71c1c",
       "BB1 H/2 (ESP32 5V) → BB3 A/30 ③ (TL072 8번)", seg=3, frac=0.3)
jumper([H("BB2", "J", 1), (1, -26.1), (33.7, -26.1), (33.7, -40.4), B3("I", 33)], "#0d47a1",
       "BB2 J/1 (ESP32 GND) → BB3 I/33 ① (TL072 4번)", seg=1, frac=0.7)
jumper([H("BB2", "J", 2), (2.4, -22.0), (2.4, T3M), R("BB3", "top", "-", 3)], BLUE,
       "BB2 J/2 (ESP32 GND) → BB3 위 - 레일 3행")
jumper([H("BB2", "I", 36), (35.2, -21.0), (35.2, -27.0), (24.4, -27.0), (24.4, -38.4), B3("G", 24)], RED,
       "BB2 I/36 (MCP4725 VOUT) → BB3 G/24 (R3 입력)", seg=3, frac=0.45)
jumper([H("BB1", "H", 11), (11, -5.3), (64.2, -5.3), (64.2, -40.4), (57, -40.4), B3("I", 56)], "#1b5e20",
       "BB1 H/11 (ESP32 GPIO8) → BB3 I/56 (분압 중간점 M)", seg=2)
if BYPASS:   # 맨 마지막 번호로 추가 (기본 설계도의 점퍼선 번호 1~41은 그대로)
    jumper([B3("J", 24), (24, -42.2), (41.6, -42.2), (41.6, -37.4), B3("F", 42)], "#c2185b",
           "[바꾼 설계] BB3 J/24 (MCP4725 VOUT 행) → BB3 F/42 (빈 42행)", seg=1, frac=0.3)
    part(B3("G", 42), B3("G", 44), RED, "1k", fs=10.5)
    ax.text(46.0, -36.0, "[바꾼 설계] TL072 우회 (가진 부품만, 더미 시연용 임시)\n"
            "① G/40–G/44 점퍼선 뺌  ② 점퍼선 J/24 → F/42  ③ 1k G/42 → G/44\n"
            "VOUT → 24행 → 42행 → 1k → 44행 → 더미 1k → GND · 5단계 약 1.7 mA",
            ha="left", va="center", fontsize=11.5, color="#c2185b", weight="bold", zorder=10,
            bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#c2185b", lw=2))

# ---------------- 제목 · 범례 · 설명 · 점퍼선 표 ----------------
title = "전체 빵판 배치도" + ("  [AFE 전원 100nF 추가판]" if AFE_CAP else "") + ("  [바꾼 설계: TL072 우회]" if BYPASS else "")
ax.text(-5.5, 11.0, title + "  (README 배선도 v2 + 손 그림 기준 · 위 BB1 · 가운데 BB2 · 아래 BB3 · 열 A~J(위부터) · 행 1~63 · 레일 위 - / 아래 +)",
        fontsize=22, weight="bold")
lx = -5.5
for col, t in ((GREEN, "설계됨 (그대로 유지)"), (ORANGE, "수정 (부품/값 교체)"), (RED, "추가 (새로 꽂을 것)"),
               (BLUE, "확인 필요 (값/핀 확정)")):
    ax.add_patch(FancyBboxPatch((lx, 9.25), 1.6, 0.8, boxstyle="round,pad=0.05", fc=FILL[col], ec=col, lw=2.5))
    ax.text(lx + 2.0, 9.65, t, fontsize=15, va="center")
    lx += 14
NOTES = [
    (GREEN, "빵판 규칙: 같은 행 번호의 A~E 다섯 칸끼리, F~J 다섯 칸끼리 안에서 이어져 있음. 레일은 위 -(파랑) / 아래 +(빨강), 30행과 33행 사이가 끊겨 있음"),
    (GREEN, "번호: ① I/33 ESP32 GND(TL072 4번)  ② H/33 100nF 제거  ③ A/30 ESP32 5V(TL072 8번)  ④ D/30 100nF→GND(TL072 전원 커패시터)  ⑤ C/33 10k→GND  ⑥ I/48→GND  M 분압 중간점"),
    (ORANGE, "직렬 저항(R2 11k): 두 저항을 한 구멍에 겹쳐 꽂지 않음. 빈 28행을 중간 연결점으로: 10k는 G/30→G/28, 1k는 F/28→G/31. 28행에는 다른 부품을 꽂지 않음"),
    (RED, "분압기(GPIO8): 44행 → 점퍼선 → H/52 → 10k → 56행(M) → 10k → 60행 → 점퍼선 → GND. M에서 점퍼선으로 GPIO8. 전압이 절반이 되고 펌웨어가 2배로 계산"),
    (BLUE, "확인 필요: Rf 값(1k 권장), 마이크 VDD 연결 위치.  ESP32 핀 순서는 손 그림 기준(윗줄 BB1 I열 = GND·5V·14…3V3, 아랫줄 BB2 F열 = GND·GND·19…TX·GND)"),
    (RED, "출력: J/44·J/48에는 더미 저항만. 전극/사람 몸 연결 금지.  ESP32 5V는 A/30(TL072 8번)에만.  측정할 때 노트북 충전기 뽑고 USB 아이솔레이터 사용"),
]
if BYPASS:
    NOTES[-1] = (RED, "바꾼 설계: TL072가 5V에서 출력 0(새 칩도 같음) → MCP4725 VOUT을 1k 거쳐 더미에 직접. TL072 회로는 꽂아 둠. "
                      "직류 차단·전류 일정 회로가 없으므로 J/44·J/48에는 더미 저항만")
for i, (col, t) in enumerate(NOTES):
    ax.plot(-5.0, -52.0 - 1.3 * i, "o", ms=14, color=col)
    ax.text(-4.3, -52.0 - 1.3 * i, t, fontsize=14.5, va="center", color=col if col != GREEN else "#1b5e20")
ax.text(-5.3, -60.6, "점퍼선 목록 (그림의 '점퍼선 N' 번호 = 아래 번호)", fontsize=17, weight="bold")
per = math.ceil(len(JLIST) / 2)
for k, (n, desc, col) in enumerate(JLIST):
    cx, cy = (-5.0 if k < per else 31.0), -61.9 - 0.95 * (k % per)
    ax.text(cx, cy, f"점퍼선 {n:>2}:  {desc}", fontsize=12.5, color=col, weight="bold", va="center")

name = "breadboard_bypass.png" if BYPASS else ("breadboard_full_afecap.png" if AFE_CAP else "breadboard_full.png")
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images", name)
fig.savefig(out, dpi=100, bbox_inches="tight", facecolor="white")
print("저장:", out, "| 점퍼선", len(JLIST), "개")
