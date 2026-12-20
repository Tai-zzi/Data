"""정성평가 3: 원인 확인 실험 — 클립 소리에서 1 kHz 아래(저·중음)를 빼거나 남기면 모델 판단이 어떻게 바뀌나"""
import sys, os, json, numpy as np
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))  # 저장소 루트
sys.path.insert(0, ROOT)
from scipy import signal
from snore.dataio import load_wav
from snore.preprocess import bandpass, noise_floor_db
from snore.pipeline import windows_from_audio, SOUND_MIN_DB
from detect import load_model
S = os.environ.get("KOGOLTIS_WORK", "work")  # 원본 녹음·중간 파일 폴더 (저장소에 없음); Q = f"{S}/qual"; SR = 16000
x = load_wav(f"{S}/d1126/20261126_213847/session/20261126_213847/audio.wav")
m = load_model("rf", os.path.join(ROOT, "models_kaggle_devaug"))
key = sorted(json.load(open(f"{S}/clips1126_key.json")), key=lambda r: r["clip"])
SN = {1,2,3,4,5,7,8,9,10,11,14,16,17,18,20}; MISS = {5, 8, 17, 20}
hp = signal.butter(6, 1000, "highpass", fs=SR, output="sos"); lp = signal.butter(6, 1000, "lowpass", fs=SR, output="sos")
rows = []
for r in key:
    c = int(r["clip"][4:])
    if c not in SN: continue
    a = r["start_s"]; ch = (a // 600) * 600
    floor = noise_floor_db(bandpass(x[int(ch * SR): int((ch + 600) * SR)]))
    seg = x[int((a - 1) * SR): int((a + 11) * SR)]
    out = {}
    for name, y in (("원본", seg), ("1kHz 아래 제거", signal.sosfiltfilt(hp, seg)), ("1kHz 아래만", signal.sosfiltfilt(lp, seg))):
        F, _, t, _ = windows_from_audio(y.astype(np.float32), floor_db=floor)
        p = m.predict_proba(F); k = (t >= 1) & (t <= 10) & (F[:, -1] >= SOUND_MIN_DB)
        out[name] = (float(np.mean(p[k] >= 0.5)) if k.any() else 0.0, float(np.max(p[k])) if k.any() else 0.0)
    rows.append((c, a / 60, c in MISS, out))
    print(f"clip{c:02d} {a/60:6.1f}분 {'놓침' if c in MISS else '잡음'} | " + " | ".join(f"{k}: 코골이창 {v[0]*100:3.0f}% 최대p {v[1]:.2f}" for k, v in out.items()))
json.dump(rows, open(f"{Q}/ablation.json", "w"), ensure_ascii=False)
for grp, sel in (("잡은 클립", [r for r in rows if not r[2]]), ("놓친 클립", [r for r in rows if r[2]])):
    print(grp, {k: round(float(np.mean([r[3][k][0] for r in sel])) * 100) for k in sel[0][3]})
