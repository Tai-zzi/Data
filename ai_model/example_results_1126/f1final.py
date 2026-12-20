import json, os
# 블라인드 청취 정답 키 (개인 녹음 기반이라 저장소에 없음)
k = json.load(open(os.environ.get("KOGOLTIS_CLIP_KEY", "work/clips1126_key.json")))
N = {"both": 19, "prog": 259, "ours": 126, "none": 86}
snore = {1,2,3,4,5,7,8,9,10,11,14,16,17,18,20}
for weighted in (False, True):
    print("2시간 환산" if weighted else "클립 20개 그대로")
    for m in ("program", "ours"):
        tp = fp = fn = tn = 0
        for r in k:
            w = N[r["group"]] / sum(1 for q in k if q["group"] == r["group"]) if weighted else 1
            t = int(r["clip"][4:]) in snore; p = r[m]
            tp += w*(t and p); fp += w*(not t and p); fn += w*(t and not p); tn += w*(not t and not p)
        P = tp/(tp+fp); R = tp/(tp+fn); acc = (tp+tn)/(tp+fp+fn+tn)
        print(f"  {m:8s} TP {tp:5.0f} FP {fp:4.0f} FN {fn:5.0f} TN {tn:4.0f} | 정확도 {acc:.2f} 정밀도 {P:.2f} 재현율 {R:.2f} F1 {2*P*R/(P+R):.2f}")
for r in sorted(k, key=lambda r: r["clip"]):
    c = int(r["clip"][4:]); t = c in snore
    print(r["clip"], r["time"], "정답", "코골이" if t else "잡음", "| 프로그램", "O" if r["program"] == t else "X", "| 우리", "O" if r["ours"] == t else "X")
