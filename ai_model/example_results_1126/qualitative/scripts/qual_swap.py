"""원인 확인 (모델 안에서): 놓친 코골이 창의 특징 묶음 하나를 '잡은 코골이' 중앙값으로 바꿔 넣으면 확률이 얼마나 오르나"""
import sys, os, json, numpy as np
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))  # 저장소 루트
sys.path.insert(0, ROOT)
from snore.features import FEATURE_NAMES as FN
from detect import load_model
S = os.environ.get("KOGOLTIS_WORK", "work")  # 원본 녹음·중간 파일 폴더 (저장소에 없음); Q = f"{S}/qual"
st = np.load(f"{Q}/cluster_state.npz"); F = np.load(f"{S}/feat_213847.npz")["F"]
human, in_ep = st["human"], st["in_ep"]
m = load_model("rf", os.path.join(ROOT, "models_kaggle_devaug"))
loud = F[:, FN.index("peak_db")] >= 6
miss = (human == 1) & ~in_ep & loud; hit = (human == 1) & in_ep & loud
groups = {"음색 균형 (저·중·고음 비율, 중심, 롤오프)": ["low_ratio", "mid_ratio", "high_ratio", "centroid", "rolloff85"],
          "MFCC 평균 (스펙트럼 모양)": [f"mfcc{i}_mean" for i in range(20) if f"mfcc{i}_mean" in FN],
          "MFCC 변동 (시간에 따른 변화)": [f"mfcc{i}_std" for i in range(20) if f"mfcc{i}_std" in FN],
          "영교차율": ["zcr"], "평탄도": ["flatness"], "크기 (상대·최대 dB)": ["rel_db", "peak_db"]}
base = m.predict_proba(F[miss]); print(f"놓친 창 {miss.sum()}개 · 원래 확률 평균 {base.mean():.2f} · 0.5 넘는 창 {np.mean(base >= .5)*100:.0f}%")
res = {}
for g, cols in groups.items():
    X = F[miss].copy(); idx = [FN.index(c) for c in cols]
    X[:, idx] = np.median(F[hit][:, idx], 0)
    p = m.predict_proba(X); res[g] = (float(p.mean()), float(np.mean(p >= .5)))
    print(f"{g:32s} → 확률 평균 {p.mean():.2f} · 0.5 넘는 창 {np.mean(p >= .5)*100:3.0f}%")
imp = m.clf.feature_importances_; top = np.argsort(imp)[::-1][:10]
print("중요 특징 10:", [(FN[i], round(float(imp[i]), 3)) for i in top])
json.dump({"base": [float(base.mean()), float(np.mean(base >= .5))], "swap": res, "top": [(FN[i], float(imp[i])) for i in top]}, open(f"{Q}/swap.json", "w"), ensure_ascii=False)
