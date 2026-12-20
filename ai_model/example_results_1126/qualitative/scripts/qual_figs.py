import sys, os, json, numpy as np
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))  # 저장소 루트
sys.path.insert(0, ROOT)
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from snore import visualize
from snore.dataio import load_wav
from snore.features import FEATURE_NAMES as FN
from scipy import signal
S = os.environ.get("KOGOLTIS_WORK", "work")  # 원본 녹음·중간 파일 폴더 (저장소에 없음); Q = f"{S}/qual"
st = np.load(f"{Q}/cluster_state.npz"); F = np.load(f"{S}/feat_213847.npz")["F"]
lab, in_ep, human, t, use, Xp2, K = st["lab"], st["in_ep"], st["human"], st["t"], st["use"], st["Xp2"], int(st["K"])
names = json.load(open(f"{Q}/cluster_names.json"))
COL = ["#2a6fdb", "#7fb3f5", "#d9534f", "#9b59b6", "#888888", "#cfcfcf"]
x = load_wav(f"{S}/d1126/20261126_213847/session/20261126_213847/audio.wav"); SR = 16000
loud = F[:, FN.index("peak_db")] >= 6
# A. 군집 지도
fig, ax = plt.subplots(figsize=(9, 6.5))
L = lab[use]
for c in range(K):
    m = L == c; ax.scatter(Xp2[m, 0], Xp2[m, 1], s=4, c=COL[c], alpha=.35, label=f"{names[c]} ({m.sum()})")
hu, ie = human[use], in_ep[use]
for m, mk, lb, cc in [((hu == 1) & ie, "o", "사람=코골이, 모델 잡음", "#1b7f3b"), ((hu == 1) & ~ie, "X", "사람=코골이, 모델 놓침", "#000")]:
    ax.scatter(Xp2[m, 0], Xp2[m, 1], s=40, marker=mk, facecolors="none" if mk == "o" else cc, edgecolors=cc, linewidths=1.2, label=lb)
ax.set_xlabel("주성분 1"); ax.set_ylabel("주성분 2"); ax.legend(fontsize=9, markerscale=1.5, loc="best")
ax.set_title("11/26 소리 창 군집 지도 (특징 49개 → PCA) · X = 모델이 놓친 코골이")
fig.tight_layout(); fig.savefig(f"{Q}/A_cluster_map.png", dpi=120); plt.close(fig)
# B. 군집별 평균 스펙트럼 + 대표 스펙트로그램
rng = np.random.default_rng(0)
fig = plt.figure(figsize=(15, 2.3 * (K + 1) + 1)); gs = fig.add_gridspec(K + 1, 4, width_ratios=[1.3, 1, 1, 1])
for r, c in enumerate(list(range(K)) + [K]):
    idx = np.where((lab == c) & ~st["dup"])[0]; pick = rng.choice(idx, min(150, len(idx)), replace=False)
    P = []
    for i in pick:
        seg = x[int(t[i] * SR): int(t[i] * SR) + SR]; f, pw = signal.welch(seg - seg.mean(), SR, nperseg=1024); P.append(pw)
    a = fig.add_subplot(gs[r, 0]); a.semilogy(f, np.median(P, 0), color=COL[c]); a.set_xlim(0, 8000); a.set_ylim(1e-11, 1e-4)
    a.set_title(f"{names[c]} 평균 스펙트럼", fontsize=10, loc="left"); a.axvspan(50, 1000, color="#eee", zorder=0)
    if r == K: a.set_xlabel("Hz (회색 = 1 kHz 아래)")
    for j, i in enumerate(rng.choice(pick, 3, replace=False)):
        seg = x[max(0, int((t[i] - 1) * SR)): int((t[i] + 2) * SR)]
        ff, tt, Z = signal.spectrogram(seg, SR, nperseg=512, noverlap=384)
        b = fig.add_subplot(gs[r, j + 1]); b.pcolormesh(tt, ff, 10 * np.log10(Z + 1e-14), cmap="magma", shading="auto", vmin=-130, vmax=-50)
        b.set_ylim(0, 6000); b.set_xticks([]); b.set_yticks([0, 2000, 4000]) if j == 0 else b.set_yticks([])
        b.set_title(f"{t[i] / 60:.1f}분", fontsize=9)
fig.suptitle("군집별 소리 모양 (왼쪽: 평균 스펙트럼, 오른쪽: 예시 3초)", fontsize=13); fig.tight_layout(); fig.savefig(f"{Q}/B_cluster_shapes.png", dpi=95); plt.close(fig)
# C. 잡은 / 놓친 / 잡음 특징 비교
g = {"잡은 코골이": (human == 1) & in_ep & loud, "놓친 코골이": (human == 1) & ~in_ep & loud, "사람=잡음": human == 0}
cols = [("centroid", "소리 중심 (kHz)"), ("low_ratio", "저음 비율 50–300Hz"), ("mid_ratio", "중음 비율 0.3–1kHz"), ("high_ratio", "고음 비율 1–4kHz"), ("zcr", "영교차율"), ("rel_db", "상대 크기 dB")]
fig, ax = plt.subplots(1, len(cols), figsize=(16, 3.6))
for a, (c, tl) in zip(ax, cols):
    v = [F[m, FN.index(c)] for m in g.values()]
    bp = a.boxplot(v, showfliers=False, patch_artist=True, widths=.6)
    for patch, cc in zip(bp["boxes"], ["#2a6fdb", "#d9534f", "#888"]): patch.set_facecolor(cc); patch.set_alpha(.55)
    a.set_xticks([1, 2, 3], list(g), fontsize=8.5, rotation=15); a.set_title(tl, fontsize=10)
fig.suptitle("사람 정답 클립 안의 창: 모델이 잡은 코골이 vs 놓친 코골이 vs 잡음", fontsize=12); fig.tight_layout(); fig.savefig(f"{Q}/C_fail_features.png", dpi=110); plt.close(fig)
# D. 2시간 군집 띠 + 결과
fig, ax = plt.subplots(figsize=(15, 3.2))
for c in range(K + 2):
    m = lab == c
    ax.scatter(t[m] / 60, np.full(m.sum(), 3), c=COL[c], s=6, marker="|", label=names[c])
ax.scatter(t[in_ep] / 60, np.full(in_ep.sum(), 2), c="#7b2d26", s=6, marker="|", label="모델 확정")
ax.scatter(t[st["in_prog"]] / 60, np.full(st["in_prog"].sum(), 1), c="#2a9d8f", s=6, marker="|", label="측정 프로그램")
key = json.load(open(f"{S}/clips1126_key.json"))
for r in key:
    c = int(r["clip"][4:]); ok = None
    ax.text(r["start_s"] / 60, 0.25, str(c), fontsize=7, ha="center", color="#d9534f" if c in (5, 8, 17, 20) else "#333")
ax.axvspan(47.5, 85.5, color="#eee", zorder=0); ax.text(66.5, 3.45, "반복 복사 구간 (분석 제외)", ha="center", fontsize=8, color="#777")
ax.set_yticks([3, 2, 1, 0.25], ["군집", "모델 확정", "프로그램", "사람 클립"]); ax.set_ylim(0, 3.7); ax.set_xlim(0, 120); ax.set_xlabel("분")
ax.legend(ncol=8, fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.28), markerscale=3)
fig.tight_layout(); fig.savefig(f"{Q}/D_timeline.png", dpi=110); plt.close(fig)
print("ok")
