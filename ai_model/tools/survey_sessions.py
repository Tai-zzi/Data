"""받은 수집 폴더를 한 번에 훑기: 품질 점검 + 우리 모델 탐지 + 측정 프로그램 결과와 비교 + 정답 후보 만들기

    python tools/survey_sessions.py data_sorted --out results/survey
    python tools/survey_sessions.py data_sorted --models-dir models_kaggle_device --model rf

찾는 것: audio.wav 가 있는 세션 폴더 (collect.py / report_test 형식)
건너뛰는 것: 합성(meta.source = fake, 폴더 이름 synthetic), 소리가 전부 0인 녹음, 너무 짧은 녹음(5초 미만)

결과 (out 폴더)
  survey.csv              세션별 길이, 클리핑, 저주파, 클릭, 근전도 포화·크기, 정답 유무, 측정 프로그램 감지, 우리 감지, 판정
  survey.png              세션별 한 줄: 필터 후 소리 크기 + 우리 코골이 확률 + 측정 프로그램 구간(초록) + 우리 확정 구간(빨강)
  suggested_labels/*.txt  정답 후보 (Audacity 라벨 형식). 사람이 Audacity 로 열어 고친 뒤
                          녹음과 같은 이름 .txt 로 data/recordings/ 에 두면 학습에 들어감
"""
import argparse
import csv
import json
import os
import re
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from snore import visualize  # noqa: E402,F401  (한글 글꼴)
from snore.config import PROB_THR, SR  # noqa: E402
from snore.dataio import load_wav, write_audacity_labels  # noqa: E402
from snore.multiclass import segments  # noqa: E402
from snore.pipeline import SOUND_MIN_DB, guard_zero, windows_from_audio  # noqa: E402
from snore.postprocess import episodes, smooth, to_events  # noqa: E402
from tools.import_session import schedule_labels  # noqa: E402
from tools.inspect_recording import audio_quality, emg_quality  # noqa: E402

I_PEAK = -1     # 특징 마지막 열 = peak_db


def find_sessions(root):
    out = []
    for dp, _, files in os.walk(root):
        if "audio.wav" in files:
            out.append(dp)
    return sorted(out)


def hms(s):
    p = [float(v) for v in s.strip().split(":")]
    return p[0] * 3600 + p[1] * 60 + p[2] if len(p) == 3 else float(s)


def program_events(sess):
    """측정 프로그램(collect.py)의 events.csv → [(시작, 끝, 종류)]. 세션 폴더 두 단계 위에 있음"""
    for up in (os.path.dirname(os.path.dirname(sess)), os.path.dirname(sess), sess):
        p = os.path.join(up, "events.csv")
        if os.path.exists(p):
            rows = []
            with open(p, encoding="utf-8-sig") as f:
                for r in csv.reader(f):
                    if len(r) < 4 or not re.match(r"\d+:\d+:\d+", r[1].strip()):
                        continue
                    s = hms(r[1])
                    try:
                        e = s + float(r[3])
                    except ValueError:
                        e = hms(r[2])
                    rows.append((s, e, r[0]))
            return rows
    return []


def labels_of(sess):
    for name in ("labels.csv", "labels_from_schedule.csv"):
        p = os.path.join(sess, name)
        if os.path.exists(p):
            with open(p, encoding="utf-8-sig") as f:
                rows = [r for r in csv.DictReader(f)]
            if rows:
                return [(float(r["start_s"]), float(r["end_s"]), r.get("kind") or r.get("label", "")) for r in rows], name
    rows = schedule_labels(sess)
    return (rows, "시간표(meta.json)") if rows else ([], None)


def overlap(a, b):
    return sum(max(0.0, min(e1, e2) - max(s1, s2)) for s1, e1, *_ in a for s2, e2, *_ in b)


def load_models(d, kind):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from detect import load_model
    import joblib
    m = load_model(kind, d)
    mp = os.path.join(d, "model_rf_multi.joblib")
    return m, (joblib.load(mp) if os.path.exists(mp) else None)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root")
    ap.add_argument("--models-dir", default="models_kaggle_device")
    ap.add_argument("--model", default="rf", choices=["rule", "rf", "cnn"])
    ap.add_argument("--out", default="results/survey")
    a = ap.parse_args()
    os.makedirs(os.path.join(a.out, "suggested_labels"), exist_ok=True)
    model, multi = load_models(a.models_dir, a.model)

    rows, plots = [], []
    for sess in find_sessions(a.root):
        name = os.path.basename(sess)
        rel = os.path.relpath(sess, a.root)
        meta = {}
        if os.path.exists(os.path.join(sess, "meta.json")):
            meta = json.load(open(os.path.join(sess, "meta.json"), encoding="utf-8"))
        skip = None
        if meta.get("source") == "fake" or "synthetic" in rel.lower() or "fake" in rel.lower():
            skip = "합성 데이터 (실측 아님)"
        try:
            x = load_wav(os.path.join(sess, "audio.wav"))
        except Exception as e:  # 빈 파일 등
            x, skip = np.zeros(0), f"소리 파일 읽기 실패 ({e.__class__.__name__})"
        if not skip and len(x) < 5 * SR:
            skip = f"너무 짧음 ({len(x) / SR:.1f}초)"
        if not skip and np.abs(x).max() == 0:
            skip = "소리가 전부 0 (마이크 무음)"
        if skip:
            rows.append({"폴더": rel, "판정": "사용 안 함", "이유": skip})
            continue

        dur = len(x) / SR
        q, warn = audio_quality(x)
        eq, ewarn = {}, []
        if os.path.exists(os.path.join(sess, "emg.npy")):
            e = np.load(os.path.join(sess, "emg.npy")).astype(float)
            e = e[:, 0] if e.ndim == 2 else e
            if len(e):
                eq, ewarn = emg_quality(e)
        labels, lab_src = labels_of(sess)
        prog = program_events(sess)
        prog_snore = [p for p in prog if "코골이" in p[2]]

        F, M, t, floor = windows_from_audio(x, with_mel=a.model == "cnn")
        prob = guard_zero(model.predict_proba(F, M.astype(np.float32) if len(M) else M), x, t)
        sm = smooth(prob)
        ev = to_events(t, sm >= PROB_THR, prob)
        eps = episodes(ev)
        kinds = None
        if multi is not None:
            kinds = multi.predict(F)
            kinds[(F[:, I_PEAK] < SOUND_MIN_DB) & (sm < PROB_THR)] = "quiet"
            kinds[sm >= PROB_THR] = "snore"
            sug = [(s, e2, lab) for s, e2, lab in segments(t, kinds)]
        else:
            sug = [(s, e2, "snore") for s, e2, _ in ev]
        write_audacity_labels(os.path.join(a.out, "suggested_labels", f"{name}.txt"), sug)

        agree = overlap(prog_snore, eps)
        prog_len = sum(e2 - s for s, e2, _ in prog_snore)
        ours_len = sum(e2 - s for s, e2, _ in eps)
        verdict = "학습 가능 (정답 있음)" if labels else "탐지 시험용 (정답 없음)"
        if q["clip"] > 0.05:
            verdict = "품질 불량 (클리핑 5% 초과)"
        elif q["gap_s"] > 0.2 * dur:
            verdict = "품질 불량 (소리 끊김 20% 초과)"
        rows.append({
            "폴더": rel, "판정": verdict, "이유": "; ".join(warn + ewarn),
            "길이(초)": round(dur, 1), "클리핑%": round(q["clip"] * 100, 2), "저주파%": round(q["low"] * 100),
            "클릭/초": round(q["clicks"], 2), "바닥소음 dBFS": round(q["floor"], 1),
            "끊김(초)": round(q["gap_s"], 1), "0값%": round(q["zero"] * 100, 1),
            "근전도 포화%": round(eq.get("sat", 0) * 100, 1) if eq else "", "근전도 중앙변동 µV": round(eq.get("mad", 0)) if eq else "",
            "정답": lab_src or "", "프로그램 코골이(초)": round(prog_len, 1), "우리 확정 구간 수": len(eps),
            "우리 확정(초)": round(ours_len, 1), "겹침(초)": round(agree, 1),
            "우리 코골이 창 비율%": round(100 * float(np.mean(sm >= PROB_THR)), 1),
        })
        plots.append((rel, x, t, sm, prog_snore, eps, labels))
        print(f"{rel:60s} {dur:6.1f}초  클리핑 {q['clip'] * 100:5.2f}%  프로그램 {prog_len:5.1f}초  "
              f"우리 {len(eps)}구간 {ours_len:5.1f}초  겹침 {agree:5.1f}초  → {verdict}")

    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(os.path.join(a.out, "survey.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        if r["판정"] == "사용 안 함":
            print(f"{r['폴더']:60s} 사용 안 함: {r['이유']}")

    if plots:
        n = len(plots)
        fig, ax = plt.subplots(n, 1, figsize=(13, 1.55 * n + 1), squeeze=False)
        tmax = max(len(p[1]) / SR for p in plots)
        from snore.preprocess import bandpass, frame_db
        for i, (rel, x, t, sm, prog, eps, labels) in enumerate(plots):
            a0 = ax[i, 0]
            db = frame_db(bandpass(x))
            tt = np.arange(len(db)) * 0.05
            lvl = (db - np.percentile(db, 10)) / 40
            a0.fill_between(tt, 0, np.clip(lvl, 0, 1), color="#bbb", lw=0)
            a0.plot(t + 0.5, sm, color="#e4572e", lw=0.9)
            for s, e2, *_ in labels:
                a0.axvspan(s, e2, ymin=0.92, ymax=1.0, color="#4c78a8")
            for s, e2, _ in prog:
                a0.axvspan(s, e2, ymin=0.0, ymax=0.08, color="#2a9d8f")
            for s, e2, _ in eps:
                a0.axvspan(s, e2, ymin=0.08, ymax=0.16, color="#7b2d26")
            a0.set_xlim(0, tmax)
            a0.set_ylim(0, 1.05)
            a0.set_yticks([])
            a0.set_ylabel(rel.split(os.sep)[-1], rotation=0, ha="right", va="center", fontsize=9)
        ax[-1, 0].set_xlabel("시간 (초)  ·  회색 = 소리 크기(필터 후), 빨간 선 = 우리 코골이 확률, "
                             "맨 아래 초록 = 측정 프로그램 코골이, 진한 빨강 = 우리 확정, 맨 위 파랑 = 정답")
        fig.suptitle("수집 세션 한눈에 보기", fontsize=13)
        fig.tight_layout()
        fig.savefig(os.path.join(a.out, "survey.png"), dpi=110)
        plt.close(fig)
    print(f"\n저장: {os.path.join(a.out, 'survey.csv')}, survey.png, suggested_labels/")


if __name__ == "__main__":
    main()
