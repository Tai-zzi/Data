"""정성평가 1: 11/26 2시간의 소리 창을 군집화 → 군집별 탐지율·사람 정답·대표 모양"""
import sys, os, json, csv, numpy as np
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))  # 저장소 루트
sys.path.insert(0, ROOT)
from sklearn.preprocessing import StandardScaler
from sklearn.decomposition import PCA
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from snore.features import FEATURE_NAMES
from snore.config import PROB_THR
from snore.pipeline import SOUND_MIN_DB
from snore.postprocess import smooth, to_events, episodes
from detect import load_model
S = os.environ.get("KOGOLTIS_WORK", "work")  # 원본 녹음·중간 파일 폴더 (저장소에 없음); Q = f"{S}/qual"
sess = f"{S}/d1126/20261126_213847/session/20261126_213847"
d = np.load(f"{S}/feat_213847.npz"); F, t, z = d["F"], d["t"], d["z"]
p = load_model("rf", os.path.join(ROOT, "models_kaggle_devaug")).predict_proba(F)
p[z > 0.85] = 0
eps = episodes(to_events(t, smooth(p) >= PROB_THR, p))
in_ep = np.zeros(len(t), bool)
for e in eps: in_ep |= (t + 0.5 >= e[0]) & (t + 0.5 <= e[1])
prog = [(float(r["start_s"]), float(r["end_s"])) for r in csv.DictReader(open(f"{sess}/labels.csv")) if r["kind"] == "snore"]
in_prog = np.zeros(len(t), bool)
for s, e in prog: in_prog |= (t + 0.5 >= s) & (t + 0.5 <= e)
# 사람 정답 (클립 = 10초, 클립1은 3–7초만 코골이)
key = json.load(open(f"{S}/clips1126_key.json")); SN = {1,2,3,4,5,7,8,9,10,11,14,16,17,18,20}
human = np.full(len(t), -1); clipid = np.zeros(len(t), int)
for r in key:
    c = int(r["clip"][4:]); a = r["start_s"]; k = (t >= a) & (t + 1 <= a + 10)
    human[k] = int(c in SN); clipid[k] = c
    if c == 1: human[k & ((t < a + 2) | (t + 1 > a + 7))] = 0
dup = (t >= 47.5 * 60) & (t < 85.5 * 60)          # 반복 복사 구간
loud = (F[:, FEATURE_NAMES.index("peak_db")] >= SOUND_MIN_DB)
gated = z > 0.85
use = loud & ~gated & ~dup
print("전체 창", len(t), "소리 창(분석)", use.sum(), "0값 창", gated.sum(), "조용한 창", (~loud & ~gated).sum())
X = StandardScaler().fit_transform(F[use]); Xp = PCA(10, random_state=0).fit_transform(X)
rng = np.random.default_rng(0); sub = rng.choice(len(Xp), min(4000, len(Xp)), replace=False)
best = None
for k in range(3, 9):
    km = KMeans(k, n_init=10, random_state=0).fit(Xp)
    s = silhouette_score(Xp[sub], km.labels_[sub]); print("k", k, "실루엣 %.3f" % s)
    if best is None or s > best[0]: best = (s, k, km)
s, K, km = best; print("선택 k =", K)
lab = np.full(len(t), -1); lab[use] = km.labels_
# 군집 순서: 크기 순
order = np.argsort([-(lab == c).sum() for c in range(K)]); remap = {o: i for i, o in enumerate(order)}
lab[use] = [remap[v] for v in km.labels_]
lab[gated] = K          # 0값 잡음
lab[~loud & ~gated & ~dup] = K + 1   # 조용함 (숨 틈)
names = [f"C{i+1}" for i in range(K)] + ["G (0값 잘린 잡음)", "Q (조용한 틈)"]
fi = {n: FEATURE_NAMES.index(n) for n in ("low_ratio", "mid_ratio", "high_ratio", "centroid", "flatness", "zcr", "rel_db", "peak_db")}
rows = []
for c in range(K + 2):
    m = (lab == c) & ~dup
    if m.sum() == 0: continue
    hm = m & (human >= 0)
    row = {"군집": names[c], "창 수": int(m.sum()), "분": round(m.sum() * 0.5 / 60, 1),
           "주 시간대(분)": f"{np.percentile(t[m], 10) / 60:.0f}–{np.percentile(t[m], 90) / 60:.0f}",
           "모델 확률 평균": round(float(p[m].mean()), 2), "모델 확정 %": round(100 * in_ep[m].mean()),
           "프로그램 코골이 %": round(100 * in_prog[m].mean()),
           "사람 정답 창": int(hm.sum()), "사람 코골이 %": (round(100 * human[hm].mean()) if hm.sum() else ""),
           "포함 클립": " ".join(str(v) for v in sorted(set(clipid[hm]))) }
    for n, i in fi.items(): row[n] = round(float(np.median(F[m, i])), 2)
    rows.append(row)
with open(f"{Q}/clusters.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
for r in rows: print(r)
np.savez(f"{Q}/cluster_state.npz", lab=lab, p=p, in_ep=in_ep, in_prog=in_prog, human=human, clipid=clipid, t=t, z=z, dup=dup, K=K, Xp2=PCA(2, random_state=0).fit_transform(X), use=use)
json.dump([list(map(float, e[:2])) for e in eps], open(f"{Q}/devaug_episodes.json", "w"))
json.dump(names, open(f"{Q}/cluster_names.json", "w"), ensure_ascii=False)
