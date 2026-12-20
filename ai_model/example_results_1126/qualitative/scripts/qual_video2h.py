"""2시간 요약 영상 (60배속, 소리 없음): 위 = 2시간 전체 띠 + 커서, 아래 = 커서 주변 60초 확대 (스펙트로그램 + 확률)"""
import sys, os, json, csv, subprocess, numpy as np
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))  # 저장소 루트
sys.path.insert(0, ROOT)
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib import cm
from snore import visualize
from PIL import Image, ImageDraw, ImageFont
from snore.dataio import load_wav
S = os.environ.get("KOGOLTIS_WORK", "work")  # 원본 녹음·중간 파일 폴더 (저장소에 없음); Q = f"{S}/qual"; OUT = f"{Q}/videos"
SR = 16000; FPS = 15; SPEED = 60; W, H = 1280, 720
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"; fb = ImageFont.truetype(FONT, 28, index=1); fm = ImageFont.truetype(FONT, 18, index=1); fs = ImageFont.truetype(FONT, 14, index=1)
st = np.load(f"{Q}/cluster_state.npz"); t, p, z, lab, K = st["t"], st["p"], st["z"], st["lab"], int(st["K"]); pk = np.load(f"{Q}/pk.npy")
names = json.load(open(f"{Q}/cluster_names.json"))
def mask(eps):
    m = np.zeros(len(t), bool)
    for e in eps: m |= (t + .5 >= e[0]) & (t + .5 <= e[1])
    return m
new = mask(json.load(open(f"{Q}/devaug_episodes.json"))); old = mask(json.load(open(f"{S}/r2h/episodes.json")))
prog = mask([(float(r["start_s"]), float(r["end_s"])) for r in csv.DictReader(open(f"{S}/d1126/20261126_213847/session/20261126_213847/labels.csv")) if r["kind"] == "snore"])
key = json.load(open(f"{S}/clips1126_key.json"))
DUR = t[-1] + 1
# 위: 정적 띠
COL = ["#2a6fdb", "#7fb3f5", "#d9534f", "#9b59b6", "#888888", "#e6e6e6", "#ffffff"]
fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
ys = [0.80, 0.755, 0.71, 0.665, 0.62]; hh = 0.035; L0, LW = 0.15, 0.82
rows = [("소리 군집", np.where(lab < 0, K + 2, lab), ListedColormap(COL), 0, K + 2), ("처음 모델 확정", old, ListedColormap(["#fff", "#999"]), 0, 1),
        ("개선 모델 확정", new, ListedColormap(["#fff", "#7b2d26"]), 0, 1), ("측정 프로그램", prog, ListedColormap(["#fff", "#2a9d8f"]), 0, 1)]
for (lb, arr, cmap, a, b), y in zip(rows, ys):
    ax = fig.add_axes([L0, y, LW, hh]); v = np.where(arr < 0, 0, arr) if arr.dtype != bool else arr.astype(int)
    ax.imshow(v[None, :], aspect="auto", cmap=cmap, vmin=a, vmax=b, extent=[0, DUR / 60, 0, 1], interpolation="nearest"); ax.set_xticks([]); ax.set_yticks([])
    fig.text(L0 - .01, y + hh / 2, lb, ha="right", va="center", fontsize=10)
ax = fig.add_axes([L0, ys[4], LW, hh]); ax.set_xlim(0, DUR / 60); ax.set_ylim(0, 1); ax.set_yticks([])
for r in key:
    c = int(r["clip"][4:]); col = "#d9534f" if c in (5, 8, 17, 20) else ("#999" if c in (6, 12, 13, 15, 19) else "#1b7f3b")
    ax.axvline(r["start_s"] / 60, color=col, lw=2)
ax.set_xticks(range(0, 121, 10)); ax.tick_params(labelsize=8); fig.text(L0 - .01, ys[4] + hh / 2, "사람 클립", ha="right", va="center", fontsize=10)
ax.axvspan(47.5, 85.5, color="#f2f2f2", zorder=0)
fig.text(L0, 0.865, "군집: 파랑 C1·C2 = 밝은 코골이(잘 잡힘) · 빨강 C3 = 주변 소리 섞인 코골이(놓침) · 보라 C4 = 섞인 경계 · 회색 G = 0값 잡음   클립: 초록 맞힘, 빨강 놓침", fontsize=9, color="#444")
fig.text(0.02, 0.95, "11/26 2시간 요약 (60배속, 소리 없음)", fontsize=16, weight="bold")
# 아래 확대 영역 틀
zx0, zx1, zs_top, zs_bot, zp_top, zp_bot = int(L0 * W), int((L0 + LW) * W), int(.43 * H), int(.67 * H), int(.69 * H), int(.92 * H)
fig.text(L0 - .01, 1 - (zs_top + zs_bot) / 2 / H, "확대 60초\n0–4 kHz", ha="right", va="center", fontsize=10)
fig.text(L0 - .01, 1 - (zp_top + zp_bot) / 2 / H, "코골이 확률\n회색 처음 · 빨강 개선", ha="right", va="center", fontsize=10)
fig.savefig(f"{OUT}/_2h_base.png"); plt.close(fig)
base = Image.open(f"{OUT}/_2h_base.png").convert("RGB")
# 2시간 스펙트로그램 (10열/초, 0–4 kHz)
x = load_wav(f"{S}/d1126/20261126_213847/session/20261126_213847/audio.wav")
hop, n = 1600, 1024; win = np.hanning(n).astype(np.float32); cols = (len(x) - n) // hop
spec = np.zeros((257, cols), np.float32)
for c0 in range(0, cols, 5000):
    c1 = min(cols, c0 + 5000); idx = np.arange(c0, c1)[:, None] * hop + np.arange(n)[None, :]
    spec[:, c0:c1] = (10 * np.log10(np.abs(np.fft.rfft(x[idx] * win, axis=1))[:, :257] ** 2 + 1e-10)).T
lo, hi = np.percentile(spec, 5), np.percentile(spec, 99.5)
rgb = (cm.magma(np.clip((spec - lo) / (hi - lo), 0, 1))[:, :, :3] * 255).astype(np.uint8)[::-1]
del spec
fr = f"{OUT}/frames_2h"; os.makedirs(fr, exist_ok=True)
N = int(DUR / SPEED * FPS); ox0, ox1 = int(L0 * W), int((L0 + LW) * W); oy0, oy1 = int((1 - ys[0] - hh) * H), int((1 - ys[4]) * H)
for i in range(N):
    ts = i / FPS * SPEED; im = base.copy(); d = ImageDraw.Draw(im)
    px = ox0 + int(ts / DUR * (ox1 - ox0)); d.line([(px, oy0 - 4), (px, oy1 + 4)], fill=(30, 144, 255), width=3)
    a = ts - 30; c0 = int(a * 10); c1 = c0 + 600
    crop = np.zeros((257, 600, 3), np.uint8); s0, s1 = max(0, c0), min(rgb.shape[1], c1)
    if s1 > s0: crop[:, s0 - c0: s1 - c0] = rgb[:, s0:s1]
    im.paste(Image.fromarray(crop).resize((zx1 - zx0, zs_bot - zs_top)), (zx0, zs_top))
    d.rectangle([zx0, zp_top, zx1, zp_bot], outline=(180, 180, 180), fill=(255, 255, 255))
    yv = lambda v: zp_bot - v * (zp_bot - zp_top)
    d.line([(zx0, yv(.5)), (zx1, yv(.5))], fill=(150, 150, 150), width=1)
    k = (t + .5 >= a) & (t + .5 <= a + 60)
    xs = zx0 + (t[k] + .5 - a) / 60 * (zx1 - zx0)
    gz = z[k] > .85
    for xx, g in zip(xs, gz):
        if g: d.rectangle([xx - 4, zp_top + 1, xx + 4, zp_bot - 1], fill=(225, 225, 225))
    for xx, nn in zip(xs, new[k]):
        if nn: d.rectangle([xx - 4, zp_bot - 8, xx + 4, zp_bot - 1], fill=(123, 45, 38))
    if k.sum() > 1:
        d.line(list(zip(xs, yv(pk[k]))), fill=(150, 150, 150), width=2); d.line(list(zip(xs, yv(p[k]))), fill=(214, 39, 40), width=2)
    cx = (zx0 + zx1) // 2; d.line([(cx, zs_top), (cx, zp_bot)], fill=(30, 144, 255), width=2)
    for m in range(0, 61, 10):
        xx = zx0 + m / 60 * (zx1 - zx0); tt = a + m
        if tt >= 0: d.text((xx - 18, zp_bot + 4), f"{int(tt // 60)}:{int(tt % 60):02d}", font=fs, fill=(80, 80, 80))
    j = min(len(t) - 1, max(0, int(ts / .5) - 2))
    c = lab[j]; cname = names[c] if c >= 0 else "반복 복사 구간"
    if z[j] > .85: txt, col = "판단 불가 (0값)", (120, 120, 120)
    elif new[j]: txt, col = "코골이 확정", (200, 30, 30)
    else: txt, col = "듣는 중", (40, 110, 200)
    d.text((int(.55 * W), int(.025 * H)), f"{int(ts // 3600)}:{int(ts % 3600 // 60):02d}:{int(ts % 60):02d}", font=fb, fill=(20, 20, 20))
    d.rounded_rectangle([int(.73 * W), int(.02 * H), int(.97 * W), int(.075 * H)], 10, fill=col); d.text((int(.74 * W), int(.028 * H)), f"{txt} · {cname[:2]}", font=fm, fill=(255, 255, 255))
    im.save(f"{fr}/{i:05d}.jpg", quality=88)
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", f"{fr}/%05d.jpg", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "31", f"{OUT}/0_summary_2h_60x.mp4"], check=True)
subprocess.run(["rm", "-rf", fr]); print("2h", os.path.getsize(f"{OUT}/0_summary_2h_60x.mp4") // 1024, "KB", N, "frames")
