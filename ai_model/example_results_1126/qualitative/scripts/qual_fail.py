"""정성평가 2: 잡은 코골이 vs 놓친 코골이 vs 잡음 — 특징 비교, 다른 모델·6종 분류는 뭐라 봤나"""
import sys, os, json, numpy as np, joblib
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))  # 저장소 루트
sys.path.insert(0, ROOT)
from snore.features import FEATURE_NAMES as FN
from detect import load_model
S = os.environ.get("KOGOLTIS_WORK", "work")  # 원본 녹음·중간 파일 폴더 (저장소에 없음); Q = f"{S}/qual"
st = np.load(f"{Q}/cluster_state.npz"); d = np.load(f"{S}/feat_213847.npz"); F = d["F"]
lab, p, in_ep, human, clipid, t = st["lab"], st["p"], st["in_ep"], st["human"], st["clipid"], st["t"]
names = json.load(open(f"{Q}/cluster_names.json"))
pk = load_model("rf", os.path.join(ROOT, "models_kaggle")).predict_proba(F)
multi = joblib.load(os.path.join(ROOT, "models_kaggle/model_rf_multi.joblib"))
kinds = multi.predict(F)
print("6종 분류 종류:", sorted(set(kinds)))
loud = F[:, FN.index("peak_db")] >= 6
g = {"잡은 코골이": (human == 1) & in_ep & loud, "놓친 코골이": (human == 1) & ~in_ep & loud, "잡음(사람)": (human == 0)}
cols = ["low_ratio", "mid_ratio", "high_ratio", "centroid", "rolloff85", "flatness", "zcr", "rel_db", "peak_db"]
print("%-10s %5s " % ("", "창") + " ".join("%9s" % c[:9] for c in cols) + "  p장치  p원본")
for k, m in g.items():
    print("%-10s %5d " % (k, m.sum()) + " ".join("%9.2f" % np.median(F[m, FN.index(c)]) for c in cols) + "  %.2f  %.2f" % (p[m].mean(), pk[m].mean()))
for k, m in g.items():
    u, c = np.unique(kinds[m], return_counts=True); print(k, "6종 분류:", dict(zip(u, c)), "| 군집:", {names[a]: int(b) for a, b in zip(*np.unique(lab[m], return_counts=True)) if a >= 0})
print("\n클립별: 사람 / 모델 확정 비율 / 주 군집")
for c in range(1, 21):
    m = clipid == c
    u, n = np.unique(lab[m], return_counts=True)
    print(f"clip{c:02d} {t[m][0]/60:6.1f}분 사람={'코골이' if human[m].max() == 1 else '잡음 '} 확정 {in_ep[m].mean()*100:4.0f}%  p장치 {p[m].mean():.2f} p원본 {pk[m].mean():.2f}  군집 " + ", ".join(f"{names[a]}:{b}" for a, b in zip(u, n) if a >= 0))
np.save(f"{Q}/pk.npy", pk); np.save(f"{Q}/kinds.npy", kinds)
