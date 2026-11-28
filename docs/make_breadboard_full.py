"""전체 빵판 배치도 (v2 설계 유지 + 최소 추가).  실행: python docs/make_breadboard_full.py
- 기준: README의 '배선도 v2'(③ 자극 회로 빵판, ② 핀 연결도)와 손 그림(BB3·BB2·BB1)
- 손 그림을 옆으로 눕힌 배치: 위 BB3(자극 회로 ③) / 가운데 BB2(ESP32 + MCP4725) / 아래 BB1(CJMCU, AFE)
- 각 빵판 63행(가로 번호 1~63 전부 표시) x 열 J~A(세로, 위 J)
- AFE(CJMCU)와 마이크는 지금 배선 그대로. 자극 출력에는 더미 저항만."""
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
LET = dict(J=0, I=1, H=2, G=3, F=4, E=6, D=7, C=8, B=9, A=10)
Y0 = dict(BB3=0.0, BB2=-19.6, BB1=-35.0)
RAIL = {("BB3", "top"): (2.4, 1.6), ("BB3", "bot"): (-12.4, -11.6),
        ("BB2", "top"): (-17.0, -17.8), ("BB1", "bot"): (-47.4, -46.6)}   # (+ y, - y)
NUMS = dict(BB3=(3.4, -13.4), BB2=(-16.1, -30.6), BB1=(-34.0, -51.0))
GREEN, ORANGE, RED, BLUE = "#2e7d32", "#ef6c00", "#d32f2f", "#1565c0"
FILL = {GREEN: "#e8f5e9", ORANGE: "#fff3e0", RED: "#ffebee", BLUE: "#e3f2fd"}


def H(b, col, row):
    return float(row), Y0[b] - LET[col]


def R(b, side, sign, row):
    p, m = RAIL[(b, side)]
    return float(row), p if sign == "+" else m


fig, ax = plt.subplots(figsize=(42, 40), dpi=100)
ax.set_xlim(-6, 67)
ax.set_ylim(-64.5, 8)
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
    top, bot = NUMS[b]
    for r in range(1, ROWS + 1):
        for yy in (top, bot):
            ax.text(r, yy, str(r), ha="center", va="center", fontsize=11, color="#212121",
                    weight="bold" if r % 5 == 0 else None)
    ax.text(-3.4, y0 - 5, b, ha="center", va="center", fontsize=28, weight="bold", rotation=90)
for (b, side), (yp, ym) in RAIL.items():
    ax.add_patch(Rectangle((0.3, min(yp, ym) - 0.45), ROWS + 0.4, 1.7, fc="#f5f5f5", ec="#bdbdbd", lw=1, zorder=0))
    ax.text(-0.4, yp, "+", ha="right", va="center", color="red", fontsize=18, weight="bold")
    ax.text(-0.4, ym, "-", ha="right", va="center", color="blue", fontsize=20, weight="bold")
    for r in list(range(1, 31)) + list(range(33, ROWS + 1)):
        ax.plot(r, yp, "s", ms=4, color="#ef9a9a", zorder=1)
        ax.plot(r, ym, "s", ms=4, color="#90caf9", zorder=1)
    ax.text(31.5, (yp + ym) / 2, "끊김", ha="center", va="center", fontsize=9, color="#c62828")


def part(r0, r1, b, col, color, text, fs=12, dy=0.0, h=0.82):
    """두 구멍(같은 열 r0~r1행) 사이에 꽂는 부품(저항 등)을 v2 그림처럼 둥근 상자로."""
    x0, y = H(b, col, r0)
    x1, _ = H(b, col, r1)
    ax.add_patch(FancyBboxPatch((x0 - 0.35, y - h / 2 + dy), x1 - x0 + 0.7, h, boxstyle="round,pad=0.05,rounding_size=0.3",
                                fc=FILL[color], ec=color, lw=3, zorder=4))
    ax.text((x0 + x1) / 2, y + dy, text, ha="center", va="center", fontsize=fs, weight="bold", color=color, zorder=5)
    for x in (x0, x1):
        ax.plot(x, y, "o", ms=9, color=color, mec="k", zorder=6)


def mark(b, col, row, n, color, text, side="right", fs=12):
    x, y = H(b, col, row)
    ax.plot(x, y, "o", ms=17, color=color, zorder=6)
    ax.text(x, y, n, ha="center", va="center", fontsize=11, color="white", weight="bold", zorder=7)
    ax.text(x + (0.55 if side == "right" else -0.55), y, text, ha="left" if side == "right" else "right", va="center",
            fontsize=fs, color=color, weight="bold", zorder=7, bbox=dict(boxstyle="round,pad=0.1", fc="white", ec="none", alpha=0.85))


def pin(x, y, color="#fdd835"):
    ax.plot(x, y, "o", ms=9, color=color, mec="k", mew=1.2, zorder=6)


def wire(pts, color, label=None, at=None, fs=12, lw=3.2, style="-"):
    xs, ys = zip(*pts)
    ax.plot(xs, ys, linestyle=style, color=color, lw=lw, solid_capstyle="round", zorder=7, alpha=0.95)
    for pt in (pts[0], pts[-1]):
        ax.plot(*pt, "o", ms=9, color=color, mec="k", mew=1, zorder=8)
    if label:
        lx, ly = at if at else pts[-1]
        ax.text(lx, ly, label, ha="center", va="center", fontsize=fs, color=color, weight="bold", zorder=9,
                bbox=dict(boxstyle="round,pad=0.2", fc="white", ec=color, lw=1.2, alpha=0.96))


# =============== BB3 : ③ 자극 회로 (v2 그대로) ===============
part(30, 36, "BB3", "J", GREEN, "Rs 1k")
part(24, 32, "BB3", "I", GREEN, "R3 10k")
part(26, 31, "BB3", "H", GREEN, "R1 10k")
part(30, 31, "BB3", "G", ORANGE, "R2", fs=10)
ax.text(29.4, -3.0, "R2 = 11k (10k+1k 직렬) →", ha="right", va="center", fontsize=10, color=ORANGE, weight="bold", zorder=9,
        bbox=dict(fc="white", ec="none", pad=0.1))
part(32, 36, "BB3", "G", GREEN, "R4 10k")
part(36, 40, "BB3", "I", BLUE, "Rf 1k (권장)")
part(40, 44, "BB3", "G", ORANGE, "C 자리 (시연: 전선)", fs=10)
part(44, 48, "BB3", "H", GREEN, "100k")
part(44, 48, "BB3", "J", GREEN, "더미 1k", fs=12)
# 리드선 자리 (v2 그대로): J/44 → 출력 스위치 → 전극 1,  J/48 → 전극 2
for x, lab, sw in ((44, "전극 1", True), (48, "전극 2", False)):
    if sw:
        ax.plot([x, x], [0.3, 2.75], color=RED, lw=2.6, ls=(0, (5, 3)), zorder=7)
        ax.plot([x, x + 0.6], [2.75, 3.45], color=RED, lw=2.6, zorder=7)          # 열린 스위치
        ax.plot(x, 2.75, "o", ms=6, mfc="white", mec=RED, mew=2, zorder=8)
        ax.plot([x, x], [3.55, 4.25], color=RED, lw=2.6, ls=(0, (5, 3)), zorder=7)
        ax.text(x - 0.35, 3.1, "스위치", ha="right", va="center", fontsize=10, color=RED, weight="bold", zorder=9)
    else:
        ax.plot([x, x], [0.3, 4.25], color=RED, lw=2.6, ls=(0, (5, 3)), zorder=7)
    ax.text(x, 4.55, lab, ha="center", va="center", fontsize=11, color=RED, weight="bold", zorder=9,
            bbox=dict(boxstyle="round,pad=0.15", fc="white", ec=RED, lw=1.2))
ax.text(49.5, 5.6, "리드선 자리 J/44 · J/48 (v2 그대로): 지금은 더미 저항 1k\n더미를 빼고 리드선을 꽂으면 같은 출력이 전극으로 나감\n→ 승인 + 더미 시험 통과 + C 자리 커패시터 전에는 꽂지 않음",
        ha="left", va="center", fontsize=11, color=RED, weight="bold", zorder=9, bbox=dict(fc="white", ec=RED, pad=0.3))
part(26, 33, "BB3", "B", GREEN, "10k (분압)")
# TL072 (F30~33 = 1~4번 핀, E30~33 = 8~5번 핀)
ax.add_patch(FancyBboxPatch((29.55, -6.55), 3.9, 3.1, boxstyle="round,pad=0.05", fc=FILL[ORANGE], ec=ORANGE, lw=3.5, zorder=4))
for i, (top, bot) in enumerate(zip((1, 2, 3, 4), (8, 7, 6, 5))):
    pin(30 + i, -4)
    pin(30 + i, -6)
    ax.text(30 + i, -4.55, str(top), ha="center", va="center", fontsize=10, color=ORANGE, weight="bold", zorder=6)
    ax.text(30 + i, -5.45, str(bot), ha="center", va="center", fontsize=10, color=ORANGE, weight="bold", zorder=6)
ax.text(31.5, -5.0, "TL072", ha="center", va="center", fontsize=13, color=ORANGE, weight="bold", zorder=6)
ax.text(34.2, -6.6, "TL072 그대로 (5V에서 출력 한계 → 시연 측정값으로 확인)", ha="left", va="center", fontsize=10.5,
        color=ORANGE, weight="bold", zorder=9, bbox=dict(fc="white", ec="none", pad=0.15))
mark("BB3", "I", 33, "1", GREEN, "")
mark("BB3", "H", 33, "2", ORANGE, "제거", fs=10.5)
mark("BB3", "A", 30, "3", GREEN, "5V", side="left", fs=11)
mark("BB3", "D", 30, "4", GREEN, "100nF→GND", side="left", fs=10.5)
mark("BB3", "C", 33, "5", GREEN, "10k→GND", fs=10.5)
mark("BB3", "I", 48, "6", GREEN, "")
wire([H("BB3", "A", 31), (31, -10.6), (32, -10.6), H("BB3", "A", 32)], RED, "7번↔6번 핀", at=(34.3, -10.6), fs=10.5)

# BB3 GND 레일 (위/아래, 양쪽 반) 잇기
wire([R("BB3", "bot", "-", 1), (0.0, -11.6), (0.0, 1.6), R("BB3", "top", "-", 1)], BLUE)
wire([R("BB3", "top", "-", 29), (29, 1.1), (34, 1.1), R("BB3", "top", "-", 34)], BLUE, "레일 잇기", at=(31.5, 0.75), fs=10)
wire([R("BB3", "bot", "-", 29), (29, -11.1), (34, -11.1), R("BB3", "bot", "-", 34)], BLUE)
wire([H("BB3", "J", 26), R("BB3", "top", "-", 26)], RED, "J/26 → GND", at=(26, 3.0), fs=10.5)
wire([H("BB3", "I", 48), (48.4, -1), (48.4, 1.6), R("BB3", "top", "-", 49)], BLUE)
wire([H("BB3", "D", 30), (29.6, -7), (29.6, -11.6), R("BB3", "bot", "-", 29)], BLUE)
wire([H("BB3", "C", 33), (33.4, -8), (33.4, -11.6), R("BB3", "bot", "-", 35)], BLUE)

# GPIO8 측정 분압 (추가): J/44 노드 → 10k → [GPIO8] → 10k → GND
wire([H("BB3", "I", 44), (44.3, -0.5), (52.0, -0.5), H("BB3", "H", 52)], RED)
part(52, 56, "BB3", "H", RED, "10k")
part(56, 60, "BB3", "G", RED, "10k")
wire([H("BB3", "J", 60), R("BB3", "top", "-", 60)], BLUE)
ax.text(56, -8.6, "GPIO8 측정 분압 (ESP32 핀에 3.3V 넘게 안 들어가게)", ha="center", fontsize=11, color=RED, weight="bold",
        zorder=9, bbox=dict(fc="white", ec="none", pad=0.2))

# =============== BB2 : ESP32 + MCP4725 ===============
ESP_I = ["GND", "GND", "19", "20", "21", "47", "48", "45", "0", "35", "36", "37", "38", "39", "40", "41", "42", "2", "1",
         "RX", "TX", "GND"]
ESP_B = ["GND", "5V", "14", "13", "12", "11", "10", "9", "46", "3", "8", "18", "17", "16", "15", "7", "6", "5", "4",
         "RST", "3V3", "3V3"]
USED = {"GND", "3V3", "5V", "14", "10", "8", "4", "5", "6", "7", "15", "16", "17", "39", "40", "41", "2", "1"}
yI, yB = H("BB2", "I", 1)[1], H("BB2", "B", 1)[1]
ax.add_patch(FancyBboxPatch((0.55, yB + 0.45), 22.0, yI - yB - 0.9, boxstyle="round,pad=0.1", fc="#424242", ec="#111",
                            lw=2, zorder=3))
ax.add_patch(Rectangle((-1.3, (yI + yB) / 2 - 1.2), 1.8, 2.4, fc="#bdbdbd", ec="#111", zorder=3))
ax.text(-0.4, (yI + yB) / 2, "USB", ha="center", va="center", fontsize=11, rotation=90, zorder=4)
ax.text(11.5, (yI + yB) / 2, "ESP32-S3-DevKitC-1   (USB = 1행 쪽)", ha="center", va="center", fontsize=17,
        color="white", weight="bold", zorder=5)
for i in range(22):
    for lab, y, dy in ((ESP_I[i], yI, -1.2), (ESP_B[i], yB, 1.2)):
        pin(i + 1, y)
        on = lab in USED
        ax.text(i + 1, y + dy, lab, ha="center", va="center", fontsize=10 if len(lab) < 4 else 8.5, rotation=90,
                color="#ffeb3b" if on else "#9e9e9e", weight="bold" if on else None, zorder=5)

MC = ["VOUT", "A0", "SDA", "SCL", "GND", "VDD"]
yJ = H("BB2", "J", 1)[1]
ax.add_patch(FancyBboxPatch((35.45, yJ + 0.4), 6.1, 2.95, boxstyle="round,pad=0.1", fc="#283593", ec="k", lw=2, zorder=4))
ax.text(38.5, yJ + 4.1, "MCP4725 (DAC)", ha="center", fontsize=13, weight="bold", color="#283593",
        bbox=dict(fc="white", ec="none", pad=0.4), zorder=9)
for i, lab in enumerate(MC):
    pin(36 + i, yJ)
    ax.text(36 + i, yJ + 1.75, lab, ha="center", va="center", fontsize=10, color="white", weight="bold", zorder=6)

# BB2 전원 레일 (3V3 / GND)
wire([H("BB2", "A", 22), (22.5, -30.1), (23.5, -30.1), (23.5, -17.0), R("BB2", "top", "+", 24)], RED, "3V3 → +레일",
     at=(26.6, -16.55), fs=11)
wire([H("BB2", "J", 22), R("BB2", "top", "-", 22)], BLUE)
wire([R("BB2", "top", "+", 29), (29, -16.6), (34, -16.6), R("BB2", "top", "+", 34)], RED, "레일 잇기", at=(31.5, -16.5), fs=10)
wire([R("BB2", "top", "-", 29), (29, -18.35), (34, -18.35), R("BB2", "top", "-", 34)], BLUE)

# ESP32 ↔ BB3 (v2: 5V → A/30, GND → I/33)
wire([H("BB2", "A", 2), (2, -30.3), (-1.6, -30.3), (-1.6, -14.9), (30.6, -14.9), (30.6, -10.0), H("BB3", "A", 30)], "#b71c1c",
     "ESP32 5V → BB3 A/30 (TL072 8번)", at=(11.0, -14.9), fs=11.5)
wire([H("BB2", "J", 1), (1, -18.6), (0.7, -18.6), (0.7, -14.4), (33.6, -14.4), (33.6, -1.0), H("BB3", "I", 33)], "#0d47a1",
     "ESP32 GND → BB3 I/33 ①", at=(44.0, -14.4), fs=11.5)
wire([H("BB2", "J", 2), (2.4, -19.6), (2.4, -11.6), R("BB3", "bot", "-", 3)], BLUE, "GND → BB3 -레일", at=(5.6, -12.95), fs=10)

# MCP4725
wire([H("BB2", "I", 38), (38, -18.65), (18, -18.65), H("BB2", "J", 18)], ORANGE, "SDA → GPIO2", at=(26.5, -18.65), fs=11)
wire([H("BB2", "I", 39), (39, -19.05), (19.6, -19.05), (19.6, -19.6), H("BB2", "J", 19)], "#f9a825")
ax.text(33.3, -19.1, "SCL → GPIO1", fontsize=11, color="#f57f17", weight="bold", va="center", zorder=9,
        bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="#f9a825", lw=1))
wire([H("BB2", "G", 40), (43, -22.6), R("BB2", "top", "-", 43)], BLUE, "GND", at=(43.9, -20.0), fs=10.5)
wire([H("BB2", "H", 41), (44.6, -21.6), (44.6, -17.0), R("BB2", "top", "+", 45)], RED, "VDD→3V3", at=(46.6, -20.3), fs=10.5)
wire([H("BB2", "F", 36), (36.0, -23.6), (35.2, -23.6), (35.2, -14.0), (24.4, -14.0), (24.4, -3.0), H("BB3", "G", 24)], RED,
     "MCP4725 VOUT → BB3 G/24", at=(22.0, -14.0 + 0.0), fs=11.5)
wire([H("BB2", "A", 3), (3, -32.2), (36.6, -32.2), (36.6, -21.6), H("BB2", "H", 36)], "#43a047",
     "GPIO14 ← VOUT (DAC 전압 모니터)", at=(29.0, -32.2), fs=11)
wire([H("BB2", "A", 11), (11, -31.6), (64.2, -31.6), (64.2, -1.0), (57, -1.0), H("BB3", "I", 56)], "#1b5e20",
     "GPIO8 ← 분압 중간점 (BB3 56행)", at=(50.0, -31.6), fs=11)

# LED 표시등 (추가): GPIO10 → 330Ω → LED → GND
wire([H("BB2", "A", 7), (7, -32.8), (52, -32.8), H("BB2", "F", 52)], "#e53935", "GPIO10 → LED 표시등", at=(56.6, -27.0), fs=11)
part(52, 56, "BB2", "G", RED, "330Ω", fs=11)
ax.plot([56, 58], [H("BB2", "H", 56)[1]] * 2, color="#757575", lw=3, zorder=7)
ax.add_patch(plt.Circle((57, H("BB2", "H", 56)[1]), 0.55, fc="#ff5252", ec="k", lw=1.5, zorder=8))
ax.text(57, -20.85, "LED", ha="center", fontsize=11, color=RED, weight="bold", zorder=9)
ax.text(56, -22.3, "긴(+)", ha="center", fontsize=9.5, color=RED, weight="bold", zorder=9)
ax.text(58.2, -22.3, "짧은(-)", ha="center", fontsize=9.5, color=RED, weight="bold", zorder=9)
wire([H("BB2", "I", 58), R("BB2", "top", "-", 58)], BLUE)

# 마이크 (지금 상태 그대로: 선을 길게 늘어뜨림)
for i, (p, dst, name) in enumerate([("SD", H("BB2", "J", 14), "GPIO39"), ("SCK", H("BB2", "J", 15), "GPIO40"),
                                    ("WS", H("BB2", "J", 16), "GPIO41"), ("VDD", R("BB2", "top", "+", 17), "3V3"),
                                    ("GND", R("BB2", "top", "-", 18), "GND"), ("L/R", R("BB2", "top", "-", 19), "GND")]):
    x = 14 + i
    pin(x, -8.0, GREEN)
    ax.plot([x, x], [-8.0, dst[1]], "--", color=GREEN, lw=2.6, zorder=6)
    ax.plot(*dst, "o", ms=9, color=GREEN, mec="k", zorder=8)
    ax.text(x, -9.6, f"{p}→{name}", ha="center", va="center", fontsize=10, color=GREEN, weight="bold", rotation=90, zorder=9,
            bbox=dict(boxstyle="round,pad=0.12", fc="white", ec=GREEN, lw=1))
ax.add_patch(FancyBboxPatch((13.4, -7.6), 6.2, 3.2, boxstyle="round,pad=0.15", fc=FILL[GREEN], ec=GREEN, lw=3, zorder=4))
ax.text(16.5, -6.0, "INMP441 마이크\n(지금처럼 선을 길게\n늘어뜨린 상태 그대로)", ha="center", va="center", fontsize=11,
        color=GREEN, weight="bold", zorder=5)

# =============== BB1 : AFE (CJMCU-1292) = 지금 배선 그대로 ===============
yA = H("BB1", "A", 1)[1]
ax.add_patch(FancyBboxPatch((7.4, yA - 5.3), 12.2, 4.8, boxstyle="round,pad=0.12", fc="#7b1fa2", ec="k", lw=2, zorder=4))
for i, lab in enumerate(["VDD", "PWDN/\nRESET", "START", "DRDY", "CS", "MOSI", "MISO", "SCK", "GPIO1", "GPIO2", "CLK", "GND"]):
    pin(8 + i, yA)
    ax.text(8 + i, yA - 2.6, lab, ha="center", va="center", fontsize=10, color="white", weight="bold", zorder=6)
ax.text(13.5, yA - 6.3, "CJMCU-1292 (ADS1292R)  ·  3.5mm 잭(전극)", ha="center", fontsize=14, weight="bold", color="#7b1fa2")
ax.add_patch(FancyBboxPatch((0.6, -45.6), 62.8, 10.0, boxstyle="round,pad=0.2", fc="none", ec=GREEN, lw=3.5,
                            ls=(0, (6, 4)), zorder=2))
ax.text(41.0, -39.3, "AFE (CJMCU-1292) = 지금 꽂혀 있는 배선 그대로 (변경 없음)\n감지 동작 확인됨",
        ha="center", va="center", fontsize=18, weight="bold", color=GREEN, zorder=9,
        bbox=dict(boxstyle="round,pad=0.5", fc=FILL[GREEN], ec=GREEN, lw=2))
for k, (lab, er, cr) in enumerate([("GPIO17 → PWDN", 13, 9), ("GPIO16 → START", 14, 10), ("GPIO15 → DRDY", 15, 11),
                                   ("GPIO7 → CS", 16, 12), ("GPIO6 → MISO", 17, 14), ("GPIO5 → MOSI", 18, 13),
                                   ("GPIO4 → SCK", 19, 15)]):
    yy = -36.0 - 0.95 * k
    ax.plot([er, er, cr, cr], [H("BB2", "A", er)[1], -33.4, yy, yA], color=GREEN, lw=2.2, ls=(0, (4, 3)), zorder=6)
    ax.text(24.0, yy, lab, fontsize=12, color=GREEN, weight="bold", va="center", zorder=9,
            bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none"))
ax.text(11.0, -44.7, "VDD → 3V3, GND → GND : 지금 연결 그대로", ha="center", fontsize=12, color=GREEN, weight="bold",
        zorder=9, bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none"))

# ---------------- 제목 · 범례 · 설명 ----------------
ax.text(-5.5, 7.2, "전체 빵판 배치도  (v2 설계 유지 + 최소 추가 · 손 그림을 옆으로 눕힘: 위 BB3 · 가운데 BB2 · 아래 BB1 · 행 1~63 / 열 J~A = 빵판 인쇄 기준)",
        fontsize=23, weight="bold")
lx = -5.5
for col, t in ((GREEN, "설계됨 (그대로 유지)"), (ORANGE, "수정 (부품/값 교체)"), (RED, "추가 (새로 꽂을 것)"),
               (BLUE, "확인 필요 (값/핀 확정)")):
    ax.add_patch(FancyBboxPatch((lx, 5.45), 1.6, 0.8, boxstyle="round,pad=0.05", fc=FILL[col], ec=col, lw=2.5))
    ax.text(lx + 2.0, 5.85, t, fontsize=15, va="center")
    lx += 13
NOTES = [
    (GREEN, "그대로: BB3 자극 회로 v2 배치(Rs·R1·R3·R4·100k·10k 분압), AFE(CJMCU) 배선 전체, 마이크(길게 늘어뜨린 선). 같은 행의 J~F, E~A 다섯 칸끼리 연결"),
    (GREEN, "번호: ① I/33 = ESP32 GND (TL072 4번)  ② H/33 100nF 제거  ③ A/30 = ESP32 5V (TL072 8번)  ④ D/30 100nF→GND  ⑤ C/33 10k→GND  ⑥ I/48 → GND"),
    (ORANGE, "v2에서 이미 표시된 수정: R2 = 11k(10k+1k 직렬), ② H/33 100nF 제거, G/40-G/44는 더미 시연 동안 전선(사람용은 커패시터).  TL072는 그대로 두고 출력은 시연 측정값으로 확인"),
    (RED, "추가(가진 부품): MCP4725 VOUT→G/24, J/26→GND, A/31-A/32 전선, BB3 GND 레일 잇기, GPIO8 측정 분압 10k+10k(52~60행), LED 표시등(GPIO10→330Ω→LED), BB2 레일 3V3/GND"),
    (BLUE, "확인 필요: Rf 값(권장 1k: 전극이 붙어 버려도 최대 약 2.6 mA).  ESP32 핀줄은 손 그림대로 BB2 I열/B열로 그림 → 실제와 다르면 알려 줄 것"),
    (RED, "리드선 자리(J/44·J/48, 출력 스위치): 지금은 더미 저항만. 리드선/전극은 승인 + 더미 시험 통과 + C 자리에 커패시터를 꽂은 뒤에만.  ESP32 5V는 TL072 8번(A/30)에만"),
    (GREEN, "출력: 전류 = DAC 전압 x 1.1 mA/V (R2 11k 기준). 5단계 = DAC 최대 3.3 V → 목표 약 3.6 mA. 실제 값은 GPIO8 분압으로 재서 화면에 표시"),
]
for i, (col, t) in enumerate(NOTES):
    ax.plot(-5.0, -53.8 - 1.3 * i, "o", ms=14, color=col)
    ax.text(-4.3, -53.8 - 1.3 * i, t, fontsize=15, va="center", color=col if col != GREEN else "#1b5e20")

out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images", "breadboard_full.png")
fig.savefig(out, dpi=100, bbox_inches="tight", facecolor="white")
print("저장:", out)
