"""대표 구간 영상: 소리 + 스펙트로그램 + 실시간으로 드러나는 확률·확정 (처음 모델 vs 개선 모델)"""
import sys, os, json, csv, subprocess, numpy as np
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))  # 저장소 루트
sys.path.insert(0, ROOT)
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from snore import visualize
from PIL import Image, ImageDraw, ImageFont
from scipy import signal
from scipy.io import wavfile
from snore.dataio import load_wav
S = os.environ.get("KOGOLTIS_WORK", "work")  # 원본 녹음·중간 파일 폴더 (저장소에 없음); Q = f"{S}/qual"; OUT = f"{Q}/videos"; os.makedirs(OUT, exist_ok=True)
SR = 16000; FPS = 10
FONT = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
f_big = ImageFont.truetype(FONT, 30, index=1); f_mid = ImageFont.truetype(FONT, 22, index=1)
x = load_wav(f"{S}/d1126/20261126_213847/session/20261126_213847/audio.wav")
st = np.load(f"{Q}/cluster_state.npz"); t, p, z = st["t"], st["p"], st["z"]
pk = np.load(f"{Q}/pk.npy")
eps_new = json.load(open(f"{Q}/devaug_episodes.json")); eps_old = json.load(open(f"{S}/r2h/episodes.json"))
prog = [(float(r["start_s"]), float(r["end_s"])) for r in csv.DictReader(open(f"{S}/d1126/20261126_213847/session/20261126_213847/labels.csv")) if r["kind"] == "snore"]
key = json.load(open(f"{S}/clips1126_key.json")); SN = {1,2,3,4,5,7,8,9,10,11,14,16,17,18,20}
HUMAN_TXT = {1: "잡음+큰 코골이", 2: "코골이+약한 사람 소리", 3: "완벽한 코골이", 4: "코골이+사람 목소리", 5: "주변 소리+코골이", 6: "100% 노이즈",
             7: "코골이+작은 목소리", 8: "목소리 크고 코골이도 큼", 9: "100% 코골이", 10: "100% 코골이", 11: "냉장고 소리+코골이", 12: "노이즈",
             13: "노이즈", 14: "100% 코골이", 15: "탁탁탁 노이즈", 16: "주변 소리+'왔노'+코골이", 17: "주변 소리+코골이", 18: "코골이+약한 노래",
             19: "100% 노이즈", 20: "사람 목소리+코골이"}

def make(name, a, b, title):
    k = (t >= a - 1) & (t <= b)
    fig = plt.figure(figsize=(12.8, 7.2), dpi=100)
    ax1 = fig.add_axes([0.12, 0.50, 0.85, 0.33]); ax2 = fig.add_axes([0.12, 0.24, 0.85, 0.22]); ax3 = fig.add_axes([0.12, 0.07, 0.85, 0.13])
    seg = x[int(a * SR): int(b * SR)]
    ff, tt, Zs = signal.spectrogram(seg, SR, nperseg=512, noverlap=384)
    ax1.pcolormesh(tt + a, ff, 10 * np.log10(Zs + 1e-14), cmap="magma", shading="auto", vmin=-130, vmax=-50)
    ax1.set_ylim(0, 6000); ax1.set_ylabel("Hz"); ax1.set_xlim(a, b); ax1.set_xticks([])
    ax1.axhline(4000, color="w", lw=.6, ls=":"); ax1.text(a + .3, 4150, "모델이 보는 범위 50–4000 Hz", color="w", fontsize=9)
    zz = (t[k] + 0.5)
    ax2.set_xlim(a, b); ax2.set_ylim(0, 1.05); ax2.axhline(0.5, color="#555", ls="--", lw=.8); ax2.set_ylabel("코골이 확률"); ax2.set_xticks([])
    ax3.set_xlim(a, b); ax3.set_ylim(0, 3); ax3.set_yticks([0.5, 1.5, 2.5], ["사람 정답", "측정 프로그램", "개선 모델 확정"]); ax3.set_xlabel("시간 (분:초)")
    ticks = np.arange(np.ceil(a / 5) * 5, b + .1, 5); ax3.set_xticks(ticks, [f"{int(v // 60)}:{int(v % 60):02d}" for v in ticks])
    for s, e in prog: ax3.axvspan(max(s, a), min(e, b), ymin=1/3 + .03, ymax=2/3 - .03, color="#2a9d8f") if e > a and s < b else None
    for r in key:
        c = int(r["clip"][4:]); s0 = r["start_s"]
        if s0 + 10 > a and s0 < b:
            col = "#1b7f3b" if c in SN else "#999"
            ax3.axvspan(s0, s0 + 10, ymin=.03, ymax=1/3 - .03, color=col)
            ax3.text(s0 + 5, 0.5, f"클립{c}: {HUMAN_TXT[c]}", ha="center", va="center", color="w", fontsize=8.5, clip_on=True)
    fig.text(0.02, 0.95, title, fontsize=15, weight="bold"); fig.text(0.02, 0.905, "회색 선 = 처음 모델(Kaggle)   빨간 선 = 개선 모델(장치 흉내 + 0값 가드)   점선 = 기준 0.5", fontsize=10.5, color="#444")
    fig.savefig(f"{OUT}/_base.png"); 
    ax2.plot(zz, pk[k], color="#999", lw=1.4); ax2.plot(zz, p[k], color="#d62728", lw=1.8)
    gz = z[k] > 0.85
    if gz.any(): ax2.fill_between(zz, 0, 1.05, where=gz, color="#888", alpha=.18, step="mid")
    for e in eps_new:
        if e[1] > a and e[0] < b: ax3.axvspan(max(e[0], a), min(e[1], b), ymin=2/3 + .03, ymax=.97, color="#7b2d26")
    fig.savefig(f"{OUT}/_over.png"); plt.close(fig)
    base = Image.open(f"{OUT}/_base.png").convert("RGB"); over = Image.open(f"{OUT}/_over.png").convert("RGB")
    W, H = base.size; x0, x1 = int(0.12 * W), int(0.97 * W)
    fr = f"{OUT}/frames_{name}"; os.makedirs(fr, exist_ok=True)
    n = int((b - a) * FPS)
    for i in range(n):
        ts = a + i / FPS; px = int(x0 + (ts - a) / (b - a) * (x1 - x0))
        im = base.copy(); im.paste(over.crop((0, 0, px, H)), (0, 0))
        d = ImageDraw.Draw(im); d.line([(px, int(.17 * H)), (px, int(.93 * H))], fill=(30, 144, 255), width=3)
        j = np.searchsorted(t + 1.0, ts) - 1   # 지금까지 끝난 창
        inep = any(e[0] <= ts <= e[1] for e in eps_new)
        if j >= 0 and z[j] > 0.85: txt, col = "판단 불가 (0값)", (120, 120, 120)
        elif inep: txt, col = "코골이 확정", (200, 30, 30)
        else: txt, col = "듣는 중", (40, 110, 200)
        d.text((int(.63 * W), int(.075 * H)), f"{int(ts // 60)}:{ts % 60:04.1f}", font=f_big, fill=(20, 20, 20))
        d.rounded_rectangle([int(.76 * W), int(.075 * H), int(.97 * W), int(.13 * H)], 10, fill=col)
        d.text((int(.77 * W), int(.08 * H)), txt, font=f_mid, fill=(255, 255, 255))
        im.save(f"{fr}/{i:05d}.png")
    wavfile.write(f"{OUT}/_a.wav", SR, (np.clip(x[int(a * SR): int(b * SR)], -1, 1) * 32767).astype(np.int16))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", f"{fr}/%05d.png", "-i", f"{OUT}/_a.wav",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "26", "-c:a", "aac", "-b:a", "96k", "-shortest", f"{OUT}/{name}.mp4"], check=True)
    subprocess.run(["rm", "-rf", fr]); print(name, os.path.getsize(f"{OUT}/{name}.mp4") // 1024, "KB")

SEG = [("1_success_bright_snore", 19 * 60 + 40, 20 * 60 + 40, "① 성공: 밝은 코골이 (군집 C1·C2) — 처음 모델은 놓치고 개선 모델은 확정"),
       ("2_fail_snore_with_voices", 110 * 60 + 20, 111 * 60 + 50, "② 실패: 목소리·주변 소리 섞인 코골이 (군집 C3) — 개선 모델도 놓침"),
       ("3_guard_cut_noise", 97 * 60 + 25, 98 * 60 + 15, "③ 0값으로 잘린 잡음 (군집 G) — 처음 모델은 코골이로 착각, 가드가 막음"),
       ("4_fail_clip17", 105 * 60 + 45, 106 * 60 + 25, "④ 실패: 클립 17 (주변 소리 + 코골이)"),
       ("5_edge_start_mixed", 1 * 60 + 55, 2 * 60 + 45, "⑤ 경계 사례: 잡음과 코골이가 섞인 시작 부분 (군집 C4)")]
for s in SEG[int(sys.argv[1]):int(sys.argv[2])]: make(*s)
