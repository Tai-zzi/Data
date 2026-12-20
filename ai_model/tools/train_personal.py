"""개인(장치) 맞춤 학습: 공개 데이터(장치 마이크 흉내 증강) + 그 사람 장치 녹음

    python tools/train_personal.py data_kaggle 세션1 세션2 --out models_personal --exclude 1220-1280 3620-3680

세션 폴더: audio.wav + labels.csv (start_s,end_s,kind) — kind=snore 구간을 코골이로 사용.
  labels.csv 가 측정 프로그램 자동 감지라도 됨 (11/26 기준 프로그램 정밀도 0.98).
약한 라벨 규칙
  코골이   = snore 구간 안 + 소리 있음(peak ≥ SOUND_MIN_DB) + 0값 < ZERO_GUARD
  비코골이 = 소리 없는 숨 틈 + 0값 잡음 창
  snore 구간 밖의 '소리 있는' 창은 사용 안 함 (자동 감지가 놓친 코골이가 섞여 있을 수 있음)
--exclude: 평가용 구간(초)을 학습에서 빼기. 같은 소리가 반복되는 녹음이면 반복 위치도 빼야 함
결과: out/model_rf.joblib (+ 기존 rule/multi/cnn 복사)  →  detect.py / live.py --model rf --models-dir out
"""
import argparse
import csv
import os
import shutil
import sys

import joblib
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from snore import pipeline  # noqa: E402
from snore.config import SR, ZERO_GUARD  # noqa: E402
from snore.dataio import load_dataset, load_wav  # noqa: E402
from snore.models import ForestModel  # noqa: E402
from snore.pipeline import SOUND_MIN_DB, windows_from_audio, zero_fraction  # noqa: E402


def session_windows(sess, exclude):
    x = load_wav(os.path.join(sess, "audio.wav"))
    Fs, Ts, CH = [], [], 600 * SR                     # 10분씩 (긴 녹음 메모리 절약)
    for i in range(0, len(x), CH):
        seg = x[i:i + CH + SR]
        if len(seg) < 2 * SR:
            break
        F, _, t, _ = windows_from_audio(seg)
        k = t < CH / SR
        Fs.append(F[k])
        Ts.append(t[k] + i / SR)
    F, t = np.concatenate(Fs), np.concatenate(Ts)
    z = zero_fraction(x, t)
    snore = []
    with open(os.path.join(sess, "labels.csv"), encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r.get("kind") or r.get("label")) == "snore":
                snore.append((float(r["start_s"]), float(r["end_s"])))
    ins = np.zeros(len(t), bool)
    for s, e in snore:
        ins |= (t >= s) & (t + 1 <= e)
    loud = F[:, -1] >= SOUND_MIN_DB
    y = np.full(len(t), -1)
    y[ins & loud & (z < ZERO_GUARD)] = 1
    y[(~loud) & (z < ZERO_GUARD)] = 0
    y[z >= ZERO_GUARD] = 0
    for s, e in exclude:
        y[(t + 1 > s) & (t < e)] = -1
    m = y >= 0
    return F[m], y[m]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("public", help="공개 데이터 폴더 (load_dataset 형식, 예: Kaggle 가져오기 결과)")
    ap.add_argument("sessions", nargs="+")
    ap.add_argument("--out", default="models_personal")
    ap.add_argument("--base", default="models_kaggle", help="rule/multi/cnn 을 복사해 올 폴더")
    ap.add_argument("--aug", type=int, default=10)
    ap.add_argument("--weight", type=float, default=3.0, help="장치 창 가중치")
    ap.add_argument("--exclude", nargs="*", default=[], help="학습에서 뺄 구간 '시작-끝' (초)")
    a = ap.parse_args()
    exclude = [tuple(map(float, s.split("-"))) for s in a.exclude]

    ws = pipeline.build(load_dataset(a.public), n_aug=a.aug, seed=1, aug_style="device")
    Fs, ys, w = [ws.F], [ws.y], [np.ones(len(ws.y))]
    print(f"공개 데이터 창 {len(ws.y)} (장치 흉내 증강 {a.aug}배)")
    for s in a.sessions:
        F, y = session_windows(s, exclude)
        Fs.append(F)
        ys.append(y)
        w.append(np.full(len(y), a.weight))
        print(f"{os.path.basename(s)}: 코골이 창 {int(y.sum())} · 비코골이 창 {int((y == 0).sum())}")
    m = ForestModel().fit(np.concatenate(Fs), None, np.concatenate(ys), np.concatenate(w))
    os.makedirs(a.out, exist_ok=True)
    joblib.dump(m.clf, os.path.join(a.out, "model_rf.joblib"))
    for f in ("model_rf_multi.joblib", "model_rule.json", "model_cnn.pt"):
        if os.path.exists(os.path.join(a.base, f)):
            shutil.copy(os.path.join(a.base, f), a.out)
    print("저장:", a.out)


if __name__ == "__main__":
    main()
