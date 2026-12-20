"""녹음 품질 점검 + 그림 (장치로 처음 녹음했을 때 '이 데이터 써도 되나' 판단용)

    python tools/inspect_recording.py 세션폴더/audio.wav
    python tools/inspect_recording.py data/recordings/D1_*.wav --emg-dir data/emg --mark 24-56

확인 항목 (소리)
  클리핑       최댓값에 닿은 비율. 0.1% 넘으면 마이크 게인이 너무 높거나 너무 가까움
  저주파 비율  50 Hz 아래 에너지 비율. 높으면 숨·바람이 마이크에 직접 닿거나 손·옷이 스침(소리 아님)
  급변(클릭)   한 샘플에 크게 튀는 횟수/초. 많으면 접촉 잡음, 전송 끊김
  바닥소음     조용한 방이면 보통 -55 dBFS 아래
확인 항목 (근전도, --emg-dir 주면)
  포화         ±403 mV 한계에 붙은 비율
  크기         실제 근전도는 수십~수천 µV. 수만 µV 이상이 계속되면 전극이 떨어졌거나 연결 불량

결과: results/inspect_<이름>.png + 콘솔 판정
"""
import argparse
import glob
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from scipy import signal  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from snore import visualize  # noqa: E402,F401  (한글 글꼴)
from snore.config import SR  # noqa: E402
from snore.dataio import load_wav  # noqa: E402
from snore.features import logmel  # noqa: E402
from snore.preprocess import bandpass, frame_db, noise_floor_db  # noqa: E402


def audio_quality(x):
    clip = float(np.mean(np.abs(x) >= 0.999))
    f, p = signal.welch(x - x.mean(), SR, nperseg=8192)
    low = float(p[f < 50].sum() / (p.sum() + 1e-20))
    clicks = float(np.sum(np.abs(np.diff(x)) > 0.5) / (len(x) / SR))
    floor = noise_floor_db(bandpass(x))
    z = (x == 0)
    d = np.diff(np.r_[0, z.astype(int), 0])
    runs = [(b - a) / SR for a, b in zip(np.where(d == 1)[0], np.where(d == -1)[0]) if b - a > 0.1 * SR]
    gap_s = float(sum(runs))
    raw_floor = float(np.percentile(frame_db(x), 10))
    warn = []
    if clip > 0.001:
        warn.append(f"클리핑 {clip * 100:.2f}% → 마이크 게인 낮추기 / 거리 30cm 이상")
    if low > 0.5:
        warn.append(f"저주파(50Hz↓) {low * 100:.0f}% → 숨·바람·접촉이 마이크에 직접 닿음. 스펀지 덮개, 위치 변경")
    if clicks > 0.2:
        warn.append(f"급변 {clicks:.2f}회/초 → 접촉 잡음·전송 끊김 확인")
    if gap_s > 1:
        warn.append(f"소리 끊김(값 0) {gap_s:.0f}초 / {len(runs)}번 → 마이크·전송 확인 (이 구간은 판단 불가)")
    if z.mean() > 0.1 and gap_s <= 1:
        warn.append(f"짧은 0값이 {z.mean() * 100:.0f}% → 펌웨어 잡음 게이트·처리 확인")
    if floor > -50:
        warn.append(f"바닥소음 {floor:.0f} dBFS → 조용한 방보다 큼 (게인 높음 또는 잡음)")
    return {"clip": clip, "low": low, "clicks": clicks, "floor": floor, "raw_floor": raw_floor,
            "gap_s": gap_s, "zero": float(z.mean())}, warn


def emg_quality(e):
    sat = float(np.mean(np.abs(e) >= 403333 * 0.98))
    mad = float(np.median(np.abs(e - np.median(e))))
    warn = []
    if sat > 0.01:
        warn.append(f"포화 {sat * 100:.1f}% → 전극 접촉·기준 전극(귓불) 확인")
    if mad > 5000:
        warn.append(f"크기 {mad:.0f} µV (중앙 변동) → 실제 근전도보다 수십~수백 배 큼. 전극이 떠 있거나 연결 불량")
    return {"sat": sat, "mad": mad}, warn


def parse_marks(ms):
    out = []
    for m in ms or []:
        a, b = m.split("-")
        out.append((float(a), float(b)))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("wav", nargs="+")
    ap.add_argument("--emg-dir", help="같은 이름의 *_emg.npy 가 있는 폴더 (또는 세션 폴더의 emg.npy 자동)")
    ap.add_argument("--mark", nargs="*", help="표시할 구간 '시작-끝' (초), 예: 24-56")
    ap.add_argument("--out", default="results")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    files = [f for w in a.wav for f in glob.glob(w)]
    for f in files:
        name = os.path.splitext(os.path.basename(f))[0]
        if name == "audio":
            name = os.path.basename(os.path.dirname(os.path.abspath(f)))
        x = load_wav(f)
        q, warn = audio_quality(x)
        e = None
        cand = [os.path.join(os.path.dirname(f), "emg.npy")]
        if a.emg_dir:
            cand.insert(0, os.path.join(a.emg_dir, name + "_emg.npy"))
        for c in cand:
            if os.path.exists(c):
                e = np.load(c).astype(float)
                e = e[:, -1] if e.ndim == 2 else e
                break
        eq, ewarn = emg_quality(e) if e is not None else ({}, [])
        print(f"\n■ {name}  ({len(x) / SR:.0f}초)")
        print(f"  소리: 클리핑 {q['clip'] * 100:.2f}% · 저주파 {q['low'] * 100:.0f}% · 급변 {q['clicks']:.2f}/초 · "
              f"바닥소음 {q['floor']:.0f} dBFS(50Hz 위) / {q['raw_floor']:.0f} dBFS(원본)")
        if eq:
            print(f"  근전도: 포화 {eq['sat'] * 100:.1f}% · 중앙 변동 {eq['mad']:.0f} µV")
        for w in warn + ewarn:
            print("  ※", w)
        # 저주파는 50–4000 Hz 필터가 걸러 주므로 경고만. 판정은 클리핑·끊김 기준
        ok_audio = q["clip"] < 0.05 and q["gap_s"] < 0.2 * len(x) / SR
        print("  판정:", "소리 → 탐지 시험에 사용 가능 (정답 표시가 있어야 학습 가능)" if ok_audio
              else "소리 → 품질 문제 큼, 다시 녹음 권장")
        if eq:
            print("  판정:", "근전도 → 사용 불가, 전극 다시 붙이고 재측정" if ewarn else "근전도 → 사용 가능")

        n = 3 + (e is not None)
        fig, ax = plt.subplots(n, 1, figsize=(13, 2.3 * n + 0.6), sharex=True)
        t = np.arange(len(x)) / SR
        k = max(1, len(x) // 30000)
        ax[0].plot(t[::k], x[::k], lw=0.3, color="#555")
        ax[0].set_ylabel("원본 소리")
        ax[0].set_title(f"{name} — 원본은 저주파(숨·접촉) 성분이 크고, 50–4000Hz 필터 후에 실제 소리가 보임")
        xb = bandpass(x)
        ax[1].plot(t[::k], xb[::k], lw=0.3, color="#e4572e")
        ax[1].set_ylabel("필터 후")
        hop = int(0.5 * SR)
        segs = [xb[i:i + SR] for i in range(0, len(xb) - SR, hop)]
        if segs:
            M = logmel(np.array(segs))
            img = np.concatenate([m[:, :50] for m in M], axis=1)
            ax[2].imshow(img, origin="lower", aspect="auto", cmap="magma", extent=[0, len(segs) * 0.5, 0, 64])
        ax[2].set_yticks([0, 32, 64], ["50Hz", "~800Hz", "4kHz"])
        ax[2].set_ylabel("멜 스펙트로그램")
        if e is not None:
            te = np.arange(len(e)) / 1000
            ax[3].plot(te[::10], e[::10] / 1000, lw=0.4, color="#4c78a8")
            ax[3].axhline(403.3, color="r", ls=":", lw=0.8)
            ax[3].axhline(-403.3, color="r", ls=":", lw=0.8)
            ax[3].set_ylabel("근전도 (mV)")
        for s, e2 in parse_marks(a.mark):
            for aa in ax:
                aa.axvspan(s, e2, color="#2a9d8f", alpha=0.15)
        ax[-1].set_xlabel("시간 (초)" + ("   ·   초록 = 표시 구간" if a.mark else ""))
        fig.tight_layout()
        p = os.path.join(a.out, f"inspect_{name}.png")
        fig.savefig(p, dpi=110)
        plt.close(fig)
        print("  그림:", p)


if __name__ == "__main__":
    main()
