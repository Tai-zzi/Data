"""전체 빵판 배치도 v3 그리기 (BB3 · BB2 · BB1, 63줄).  실행: python docs/make_breadboard_v3.py
사용자 손 그림(README 아래 '설계도')의 배치를 그대로 따른다:
  BB3(왼쪽, 비워 둠) | BB2(가운데: ESP32 1~22줄, MCP4725 36~41줄, 더미 저항·LED) | BB1(오른쪽: CJMCU-1292)
  ESP32-S3-DevKitC-1: USB가 1번 줄 쪽. 왼쪽 핀줄 = I열, 오른쪽 핀줄 = B열 (J열, A열이 선 꽂을 빈 칸)
가진 부품만 사용. 5V 핀은 쓰지 않는다. 자극 출력에는 더미 저항만."""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Rectangle

for n in ["Malgun Gothic", "AppleGothic", "NanumGothic"]:
    if n in {f.name for f in matplotlib.font_manager.fontManager.ttflist}:
        plt.rcParams["font.family"] = n
        break
plt.rcParams["axes.unicode_minus"] = False

ROWS = 63
COLX = dict(J=0, I=1, H=2, G=3, F=4, E=7, D=8, C=9, B=10, A=11)
OFF = dict(BB3=0, BB2=19, BB1=32)
RAILS = {("BB3", "L"): -3, ("BB3", "R"): 13, ("BB2", "L"): -3, ("BB1", "R"): 13}   # 빨강(+) x, 파랑(-) = x+1


def H(board, col, row):
    return OFF[board] + COLX[col], -row


def R(board, side, sign, row):
    x = OFF[board] + RAILS[(board, side)] + (0 if sign == "+" else 1)
    return x, -row


fig, ax = plt.subplots(figsize=(26, 30), dpi=100)
ax.set_xlim(-12, 58)
ax.set_ylim(-73.5, 4.5)
ax.set_aspect("equal")
ax.axis("off")

# ---------------- 빵판 ----------------
for b in OFF:
    x0 = OFF[b]
    ax.add_patch(Rectangle((x0 - 0.7, -ROWS - 0.8), 12.4, ROWS + 0.6, fc="#fafafa", ec="#888", lw=1.2, zorder=0))
    ax.add_patch(Rectangle((x0 + 4.7, -ROWS - 0.8), 1.6, ROWS + 0.6, fc="#e2e2e2", ec="none", zorder=0))
    for c, cx in COLX.items():
        ax.text(x0 + cx, 1.6, c, ha="center", fontsize=13, weight="bold")
        ax.text(x0 + cx, -ROWS - 1.9, c, ha="center", fontsize=11, color="#555")
        for r in range(1, ROWS + 1):
            ax.plot(x0 + cx, -r, "s", ms=3.2, color="#b9b9b9", zorder=1)
    ax.text(x0 + 5.5, -ROWS - 3.6, b, ha="center", fontsize=22, weight="bold")
for (b, side), rx in RAILS.items():
    x = OFF[b] + rx
    ax.add_patch(Rectangle((x - 0.6, -ROWS - 0.8), 2.2, ROWS + 0.6, fc="#f4f4f4", ec="#999", lw=1, zorder=0))
    ax.text(x, 1.6, "+", ha="center", color="red", fontsize=14, weight="bold")
    ax.text(x + 1, 1.6, "-", ha="center", color="blue", fontsize=14, weight="bold")
    for r in list(range(1, 31)) + list(range(33, ROWS + 1)):
        ax.plot(x, -r, "s", ms=3, color="#e8a0a0", zorder=1)
        ax.plot(x + 1, -r, "s", ms=3, color="#9fb6e8", zorder=1)
    ax.text(x + 0.5, -31.5, "끊김", ha="center", va="center", fontsize=8, color="#c00", rotation=90)
for r in range(1, ROWS + 1):
    if r == 1 or r % 5 == 0:
        ax.text(-5.2, -r, str(r), ha="right", va="center", fontsize=10, color="#555")
        ax.text(OFF["BB1"] + 15.6, -r, str(r), ha="left", va="center", fontsize=10, color="#555")

# ---------------- 모듈 ----------------
ESP_R = ["GND", "5V(안 씀)", "14", "13", "12", "11", "10", "9", "46", "3", "8", "18", "17", "16", "15", "7", "6", "5", "4",
         "RST", "3V3", "3V3"]                                       # B열 (위=USB 쪽)
ESP_L = ["GND", "GND", "19", "20", "21", "47", "48", "45", "0", "35", "36", "37", "38", "39", "40", "41", "42", "2", "1",
         "RX", "TX", "GND"]                                         # I열
used = {"GND", "3V3", "14", "10", "8", "4", "5", "6", "7", "15", "16", "17", "39", "40", "41", "2", "1"}
x1, _ = H("BB2", "H", 1)
x2, _ = H("BB2", "C", 1)
ax.add_patch(FancyBboxPatch((x1 - 0.45, -22.6), x2 - x1 + 0.9, 22.2, boxstyle="round,pad=0.1", fc="#555", ec="#222", zorder=3))
ax.add_patch(Rectangle((x1 + 2.2, 0.0), 3.4, 1.2, fc="#bbb", ec="#222", zorder=3))
ax.text(x1 + 3.9, 0.6, "USB", ha="center", va="center", fontsize=9, zorder=4)
ax.text((x1 + x2) / 2, -11.5, "ESP32-S3\nDevKitC-1\n\n(USB가 위쪽)\n\n5V 핀은\n사용 안 함", ha="center", va="center",
        color="white", fontsize=12, weight="bold", zorder=4)
for i, lab in enumerate(ESP_L, 1):
    x, y = H("BB2", "I", i)
    ax.plot(x, y, "o", ms=6, color="#f2c94c", mec="k", zorder=5)
    ax.text(x + 0.55, y, lab, ha="left", va="center", fontsize=8, color="white" if lab in used else "#bbb", zorder=5,
            weight="bold" if lab in used else None)
for i, lab in enumerate(ESP_R, 1):
    x, y = H("BB2", "B", i)
    ax.plot(x, y, "o", ms=6, color="#f2c94c", mec="k", zorder=5)
    ax.text(x - 0.55, y, lab, ha="right", va="center", fontsize=8, color="white" if lab in used else "#bbb", zorder=5,
            weight="bold" if lab in used else None)


def module(board, col, row0, labels, title, color, side):
    x, y0 = H(board, col, row0)
    n = len(labels)
    w = 4.2
    bx = x - w - 0.3 if side == "left" else x + 0.3
    ax.add_patch(FancyBboxPatch((bx, y0 - n + 0.4), w, n + 0.2, boxstyle="round,pad=0.1", fc=color, ec="k", alpha=0.92,
                                zorder=3))
    ax.text(bx + w / 2, y0 + 1.3, title, ha="center", fontsize=11, weight="bold", color=color)
    for i, lab in enumerate(labels):
        px, py = H(board, col, row0 + i)
        ax.plot(px, py, "o", ms=6, color="#f2c94c", mec="k", zorder=5)
        ax.text(bx + (w - 0.3 if side == "left" else 0.3), py, lab, ha="right" if side == "left" else "left",
                va="center", fontsize=9, color="white", weight="bold", zorder=5)


module("BB2", "J", 36, ["VOUT", "A0", "SDA", "SCL", "GND", "VDD"], "MCP4725 (DAC)", "#3b48c9", "left")
CJ = ["VDD", "PWDN/RESET", "START", "DRDY", "CS", "MOSI", "MISO", "SCK", "GPIO1 (X)", "GPIO2 (X)", "CLK (X)", "GND"]
module("BB1", "A", 8, CJ, "CJMCU-1292 (ADS1292R)", "#9c4aa3", "right")
x, y = H("BB1", "A", 14)
ax.text(x + 5.6, y - 0.5, "3.5mm 잭\n(전극)\n→ 바깥쪽", fontsize=9, color="#9c4aa3", weight="bold", zorder=6)

# ---------------- 선 ----------------
WIRES = []


def wire(p, q, color, label, via=None, lw=2.4, lab_at="q", dx=0.4):
    pts = [p] + (via or []) + [q]
    xs, ys = zip(*pts)
    ax.plot(xs, ys, color=color, lw=lw, solid_capstyle="round", zorder=6, alpha=0.95)
    for pt in (p, q):
        ax.plot(*pt, "o", ms=6.5, color=color, mec="k", zorder=7)
    if label:
        lx, ly = q if lab_at == "q" else p
        ax.text(lx + dx, ly + 0.35, label, fontsize=8.5, color=color, weight="bold", zorder=8,
                bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.8))


# 전원: BB2 왼쪽 레일 = 3V3/GND (MCP4725, 더미, LED, 마이크),  BB1 오른쪽 레일 = 3V3/GND (CJMCU)
wire(H("BB2", "A", 22), R("BB2", "L", "+", 24), "#d62728", "3V3 → BB2 + 레일", via=[(31, -22), (31, -23.6), (16.5, -23.6), (16.5, -24)])
wire(H("BB2", "J", 22), R("BB2", "L", "-", 22), "#1f3fbf", "GND", lab_at="p", dx=-2.5)
wire(R("BB2", "L", "+", 29), R("BB2", "L", "+", 34), "#d62728", "레일 잇기")
wire(R("BB2", "L", "-", 29), R("BB2", "L", "-", 34), "#1f3fbf", "")
wire(H("BB2", "A", 21), R("BB1", "R", "+", 3), "#d62728", "3V3 → BB1 + 레일", via=[(31, -21), (31, -2.4), (45, -2.4), (45, -3)])
wire(H("BB2", "A", 1), R("BB1", "R", "-", 2), "#1f3fbf", "GND → BB1 - 레일", via=[(31, -1), (31, -0.4), (46, -0.4), (46, -2)])
# 100nF 디커플링
for (b, side, r) in [("BB1", "R", 5), ("BB2", "L", 42)]:
    p, q = R(b, side, "+", r), R(b, side, "-", r)
    ax.plot([p[0], q[0]], [p[1], q[1]], color="#e6a700", lw=5, zorder=6)
    ax.text(q[0] + 0.4, q[1] - 0.6, "100nF", fontsize=8.5, color="#a07000", weight="bold")

# ADS1292R (CJMCU) ↔ ESP32
for gp, erow, pin, crow, col in [("GPIO17", 13, "PWDN", 9, "#8c564b"), ("GPIO16", 14, "START", 10, "#e377c2"),
                                   ("GPIO15", 15, "DRDY", 11, "#7f7f7f"), ("GPIO7", 16, "CS", 12, "#bcbd22"),
                                   ("GPIO5", 18, "MOSI", 13, "#17becf"), ("GPIO6", 17, "MISO", 14, "#ff7f0e"),
                                   ("GPIO4", 19, "SCK", 15, "#2ca02c")]:
    wire(H("BB2", "A", erow), H("BB1", "D", crow), col, f"{gp} → {pin}", dx=-6.2)
wire(H("BB1", "C", 8), R("BB1", "R", "+", 4), "#d62728", "VDD → +", via=[(OFF["BB1"] + 9, -4)], lab_at="p", dx=-3.6)
wire(H("BB1", "C", 19), R("BB1", "R", "-", 27), "#1f3fbf", "GND → -", via=[(OFF["BB1"] + 9, -27)], lab_at="p", dx=-3.6)

# MCP4725 ↔ ESP32 / 레일
wire(H("BB2", "I", 38), H("BB2", "J", 18), "#9467bd", "SDA → GPIO2", via=[(OFF["BB2"] + 1.5, -38), (OFF["BB2"] + 1.5, -18)], lab_at="p")
wire(H("BB2", "I", 39), H("BB2", "J", 19), "#c5b0d5", "SCL → GPIO1", via=[(OFF["BB2"] + 2.0, -39), (OFF["BB2"] + 2.0, -19)], lab_at="p")
wire(H("BB2", "I", 40), R("BB2", "L", "-", 40), "#1f3fbf", "", via=[(OFF["BB2"] + 0.5, -40.5), (OFF["BB2"] - 1.5, -40.5)])
wire(H("BB2", "I", 41), R("BB2", "L", "+", 41), "#d62728", "", via=[(OFF["BB2"] + 0.5, -41.5), (OFF["BB2"] - 2.5, -41.5)])

# 자극 출력(더미) : VOUT(36줄) -> 45줄 -> 더미 1k -> 49줄 -> GND
wire(H("BB2", "G", 36), H("BB2", "G", 45), "#ff9900", "VOUT", dx=0.4)
x, y = H("BB2", "H", 45)
ax.add_patch(Rectangle((x - 0.3, -49.1), 0.6, 4.2, fc="#d9b38c", ec="k", zorder=6))
for k, c in enumerate(["#8b4513", "black", "red"]):
    ax.add_patch(Rectangle((x - 0.3, -45.9 - 0.7 * k), 0.6, 0.3, fc=c, ec="none", zorder=7))
ax.text(x + 0.6, -47, "더미 저항 1k\n(사람 몸 대신)\n갈-검-빨", fontsize=9.5, weight="bold", color="#8b4513", zorder=8)
wire(H("BB2", "J", 49), R("BB2", "L", "-", 49), "#1f3fbf", "GND", lab_at="q", dx=-2.2)
wire(H("BB2", "A", 3), H("BB2", "F", 36), "#2ca02c", "GPIO14 (DAC 전압 재기)",
     via=[(30.6, -3), (30.6, -34.6), (OFF["BB2"] + 4, -34.6)], dx=0.4)
wire(H("BB2", "A", 11), H("BB2", "I", 45), "#006400", "GPIO8 (더미 전압 재기)",
     via=[(30.2, -11), (30.2, -44), (OFF["BB2"] + 1, -44)], lab_at="q", dx=-9.5)
# LED 표시등 : GPIO10 -> 52줄 -> 330Ω -> 56줄 -> LED -> 58줄 -> GND
wire(H("BB2", "A", 7), H("BB2", "F", 52), "#e31a1c", "GPIO10 (LED 켜기)",
     via=[(29.8, -7), (29.8, -51), (OFF["BB2"] + 4, -51)], dx=0.4)
x, y = H("BB2", "G", 52)
ax.add_patch(Rectangle((x - 0.3, -56.1), 0.6, 4.2, fc="#d9b38c", ec="k", zorder=6))
ax.text(x + 0.6, -54, "330Ω\n(주-주-갈)", fontsize=9.5, weight="bold", color="#8b4513", zorder=8)
x, y = H("BB2", "H", 56)
ax.plot([x, x], [-56, -58], color="#888", lw=2.5, zorder=6)
ax.add_patch(plt.Circle((x, -57), 0.55, fc="#ff4d4d", ec="k", zorder=7))
ax.text(x + 0.8, -56.4, "LED  긴 다리(+) = 56줄\n         짧은 다리(-) = 58줄", fontsize=9.5, weight="bold", color="#c00", zorder=8)
wire(H("BB2", "J", 58), R("BB2", "L", "-", 58), "#1f3fbf", "GND", dx=-2.2)

# 마이크: 듀폰 암-수 선으로 빼서 입 근처에 둠 (BB3 위에 그려 둠)
mx = 2.0
ax.add_patch(FancyBboxPatch((mx, -19.6), 6.5, 6.4, boxstyle="round,pad=0.2", fc="#2f8f4e", ec="k", zorder=3))
ax.text(mx + 3.25, -12.0, "INMP441 마이크\n(듀폰 암-수 선 20~25cm로\n빼서 입 근처. 빵판에 꽂지 않음)", ha="center",
        fontsize=10, weight="bold", color="#2f8f4e")
MIC = [("SD", H("BB2", "J", 14), "GPIO39", "#2ca02c"), ("SCK", H("BB2", "J", 15), "GPIO40", "#17becf"),
       ("WS", H("BB2", "J", 16), "GPIO41", "#ff7f0e"), ("VDD", R("BB2", "L", "+", 17), "3V3 (+레일)", "#d62728"),
       ("GND", R("BB2", "L", "-", 18), "GND (-레일)", "#1f3fbf"), ("L/R", R("BB2", "L", "-", 19), "GND (-레일)", "#1f3fbf")]
for i, (pin, dst, name, col) in enumerate(MIC):
    px, py = mx + 6.5, -14 - i
    ax.text(px - 0.3, py, pin, ha="right", va="center", fontsize=9.5, color="white", weight="bold", zorder=5)
    ax.plot(px, py, "o", ms=6, color="#f2c94c", mec="k", zorder=5)
    wire((px, py), dst, col, "")
    ax.text(px + 0.5, py + 0.35, f"{pin} → {name}", fontsize=8.5, color=col, weight="bold", zorder=8,
            bbox=dict(boxstyle="round,pad=0.12", fc="white", ec="none", alpha=0.85))
ax.text(OFF["BB3"] + 5.5, -40, "BB3\n비워 둠\n(나중 확장용)", ha="center", fontsize=16, color="#aaa", weight="bold")

# ---------------- 제목 · 범례 ----------------
ax.text(-11, 4.0, "전체 빵판 배치도 v3  (가진 부품만 · 자극 출력은 더미 저항 전용 · 줄 번호/열 글자는 빵판 인쇄 기준)",
        fontsize=20, weight="bold")
notes = [
    "같은 줄 번호의 F~J 다섯 칸끼리, A~E 다섯 칸끼리 연결됨.  레일은 30줄과 33줄 사이가 끊겨 있으니 BB2는 다리선으로 이음",
    "ESP32: 왼쪽 핀줄 I열, 오른쪽 핀줄 B열 (J열·A열 빈 칸에 선을 꽂음).  3V3만 사용, 5V 핀 사용 금지",
    "자극(최대): MCP4725 VOUT → 더미 1k → GND.  5단계 3.3 V 약  3.3 mA.  LED는 전류 경로가 아니라 GPIO10 표시등",
    "TL072는 5V에서 동작 범위 밖이라 빼 둠.  CJMCU의 GPIO1·GPIO2·CLK 핀은 연결 안 함 (X)",
    "전극은 CJMCU 3.5mm 잭에만.  더미 저항 자리에 전극/사람 몸 연결 금지.  측정 시 노트북 충전기 뽑고 USB 아이솔레이터",
]
for i, t in enumerate(notes):
    ax.text(-11, -68.3 - 0.95 * i, "• " + t, fontsize=12)

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images", "breadboard_v3.png")
fig.savefig(out, dpi=100, bbox_inches="tight")
print("저장:", out)
