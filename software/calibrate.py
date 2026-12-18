"""보정 프로그램: 사용자가 직접 조용히 있기 / 숨쉬기 / (코골이 흉내) / 이 갈기 / 이 꽉 물기를 해 보이면,
그 녹음으로 '그 사람에게 맞는 판정 기준'을 배워 사용자 프로필에 저장한다. 다음 측정(collect.py --user 이름)부터 자동 적용.

사용:  python calibrate.py COM4 --user 홍길동        (약 2분 30초, 화면 안내를 따라 하기)
       python calibrate.py --fake --user 테스트 --auto   (장치 없이 코드만 시험. 가짜 데이터라 결과 값은 의미 없음)

배우는 것
  - 조용할 때 소리 크기      -> 소리 그래프의 0 dB 기준
  - 평소 숨소리 크기          -> 숨소리는 코골이로 안 세도록 코골이 기준을 숨소리보다 높게 (코골이 흉내를 하면 그 사이로)
  - 이 가는 소리(고주파)      -> 이갈이 소리 기준. 마이크에 숨소리와 구분될 만큼 안 잡히면 '이갈이 소리 후보'를 끈다 (주황 표시 오탐 방지)
  - 턱 근육 평소/물었을 때    -> 이갈이 판정 배수, 비정상 노이즈 기준
끝나면 이 녹음을 새 기준으로 다시 판정해서 '갈기 몇 번 중 몇 번 잡혔는지, 숨쉬기 중 잘못 잡힌 것'을 보여준다.
원본은 collections/calib_날짜_시각/ 에 저장된다. 몸에 전기 자극 없음.
"""
import argparse
import json
import os
import sys
import threading
import time

import numpy as np

import config as C
import user_store
from stream import HOP_S, StreamProcessor

STEPS = [  # (키, 안내, 길이(초), 반복 횟수, 쉬는 시간)
    ("quiet", "입을 다물고 턱 힘을 빼고, 숨도 조용히 쉬면서 가만히 있기", 15, 1, 0),
    ("breath", "평소 잘 때처럼 숨쉬기 (코로 편하게, 소리 내지 말기)", 20, 1, 0),
    ("snore", "코골이 흉내 내기 (드르렁 소리, 할 수 있는 만큼)", 15, 1, 0),
    ("grind", "이를 좌우로 갈아서 '뽀드득' 소리 내기", 3, 3, 4),
    ("clench", "이를 꽉 물기 (소리 없이 힘만)", 3, 3, 4),
]
OPTIONAL = {"snore"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("port", nargs="?")
    ap.add_argument("--baud", type=int, default=C.SERIAL_BAUD)
    ap.add_argument("--user", default=None)
    ap.add_argument("--fake", action="store_true", help="가짜 ESP32 (코드 시험)")
    ap.add_argument("--auto", action="store_true", help="Enter 를 기다리지 않음 (코드 시험용)")
    args = ap.parse_args()
    if not args.fake and not args.port:
        raise SystemExit(__doc__)
    name = args.user or input("보정할 사용자 이름: ").strip()
    name = user_store.clean_name(name)
    prof, n_prev = user_store.get_user(name)

    from serial_source import SerialLink, SerialSource
    from session_logger import SessionLogger
    out = os.path.join("collections", time.strftime("calib_%Y%m%d_%H%M%S"))
    os.makedirs(out, exist_ok=True)
    logger = SessionLogger(os.path.join(out, "session"), dict(source="fake" if args.fake else "serial", tool="calibrate"))
    if args.fake:
        from fake_device import FakeLink
        link = FakeLink(minutes=4, seed=7, speed=None if args.auto else 1.0, with_audio=True)
    else:
        link = SerialLink(args.port, args.baud)
    src = SerialSource(link, logger)
    proc = StreamProcessor(capacity_hours=0.2)
    proc.stim.t_ready = 1e18
    lock, stop = threading.Lock(), threading.Event()

    def worker():
        while not stop.is_set():
            d = src.read_available()
            if d is None:
                if src.finished:
                    break
                time.sleep(0.005)
                continue
            with lock:
                proc.process(*d)
    th = threading.Thread(target=worker, daemon=True)
    th.start()

    def now():
        with lock:
            return proc.now

    def wait_until(t_end, label=""):
        last = None
        while now() < t_end:
            if src.finished:
                raise SystemExit("데이터가 끊겼습니다.")
            left = int(np.ceil(t_end - now()))
            if label and left != last:
                last = left
                sys.stdout.write(f"\r   {label} ... {left:2d}초 ")
                sys.stdout.flush()
            time.sleep(0.05)
        if label:
            sys.stdout.write(f"\r   {label} ... 끝      \n")

    print(f"\n=== 보정: {name} (예전 측정 {n_prev}회) ===")
    print("몸에 전기 자극은 없습니다. 전극(이어클립 + 패치)과 마이크는 실제로 잘 때와 같은 위치에 두세요.")
    print("데이터 연결 확인 중...")
    t0 = time.time()
    while now() < 1.0:
        if time.time() - t0 > 15:
            raise SystemExit("보드에서 데이터가 오지 않습니다. 포트/펌웨어(cogoaltis_fw3)를 확인하세요.")
        time.sleep(0.1)
    print("연결 OK\n")
    spans = {k: [] for k, *_ in STEPS}
    for i, (key, text, dur, reps, rest) in enumerate(STEPS, 1):
        print(f"[{i}/{len(STEPS)}] {text}  ({dur}초" + (f" x {reps}번, 사이 {rest}초 쉬기)" if reps > 1 else ")"))
        if not args.auto:
            ans = input("   준비되면 Enter" + (" (건너뛰려면 s 입력 후 Enter)" if key in OPTIONAL else "") + ": ").strip().lower()
            if key in OPTIONAL and ans == "s":
                print("   건너뜀\n")
                continue
        for r in range(reps):
            if reps > 1:
                print(f"   {r + 1}번째: 지금 시작!")
            s = now()
            wait_until(s + dur, "하는 중")
            spans[key].append((s + 0.5, s + dur))           # 시작 반응 시간 0.5초는 뺌
            if rest and r < reps - 1:
                wait_until(now() + rest, "쉬기")
        print()
    stop.set()
    th.join(timeout=3)
    stats = src.stats()
    src.close()
    logger_dir = logger.dir

    with lock:
        n = proc.n
        A = dict(aud=proc.aud_db[:n].copy(), hf=proc.hf_db[:n].copy(), env=proc.emg_env[:n].copy(),
                 peak=np.abs(proc.emg_peak[:n]).copy(), noise=proc.noise_flag[:n].copy(), art=proc.emg_art[:n].copy())

    def sel(key, name_, mask_noise=True):
        m = np.zeros(n, bool)
        for s, e in spans[key]:
            m[int(s / HOP_S):int(e / HOP_S)] = True
        if mask_noise:
            m &= ~A["noise"] & ~A["art"]
        v = A[name_][m]
        return v[np.isfinite(v)]

    q_db, q_hf = float(np.median(sel("quiet", "aud"))), float(np.median(sel("quiet", "hf")))
    rest_env, rest_pk = float(np.median(sel("quiet", "env"))), float(np.median(sel("quiet", "peak")))
    br = sel("breath", "aud") - q_db
    br_hf = sel("breath", "hf") - q_hf
    br_rise, br_hf_rise = float(np.percentile(br, 95)), float(np.percentile(br_hf, 99))
    calib = dict(quiet_db=round(q_db, 1), emg_rest_uv=round(rest_pk, 1), breath_rise_db=round(br_rise, 1))
    notes = []
    # 코골이 기준: 숨소리보다 위 (코골이 흉내를 했으면 숨소리와 코골이 사이)
    thr = max(8.0, br_rise + 3.0)
    if spans["snore"]:
        sn_rise = float(np.percentile(sel("snore", "aud") - q_db, 75))
        calib["snore_db"] = round(q_db + sn_rise, 1)
        if sn_rise > br_rise + 3:
            thr = (br_rise + sn_rise) / 2
        else:
            notes.append("코골이 흉내 소리가 숨소리와 크기 차이가 작습니다. 숨소리 바로 위를 기준으로 썼습니다.")
    thr = float(np.clip(thr, 6.0, 20.0))
    calib["snore_ratio"] = round(10 ** (thr / 20), 3)
    # 이갈이 소리: 이 가는 소리의 고주파가 숨소리보다 충분히 커야 켠다
    g_hf = sel("grind", "hf") - q_hf
    g_lf = sel("grind", "aud") - q_db
    g_hf_rise = float(np.percentile(g_hf, 90)) if len(g_hf) else 0.0
    if len(g_hf) and g_hf_rise >= br_hf_rise + 6 and g_hf_rise >= 10:
        gthr = (g_hf_rise + br_hf_rise) / 2
        k = min(len(g_hf), len(g_lf))
        top = g_hf[:k] > np.percentile(g_hf[:k], 70)
        over = float(np.median(g_hf[:k][top] - g_lf[:k][top])) if top.any() else C.GSND_OVER_LF_DB
        calib.update(gsnd_ratio=round(10 ** (gthr / 20), 3), gsnd_over_db=round(float(np.clip(0.5 * over, 3, 15)), 1),
                     grind_hf_rise_db=round(g_hf_rise, 1))
    else:
        calib.update(gsnd_off=True, grind_hf_rise_db=round(g_hf_rise, 1))
        notes.append(f"이 가는 소리(고주파 +{g_hf_rise:.0f} dB)가 숨소리(+{br_hf_rise:.0f} dB)와 충분히 구분되지 않아 "
                     "'이갈이 소리 후보'를 껐습니다 (주황 표시 오탐 방지). 마이크를 입 가까이 두고 다시 보정하면 켜질 수 있습니다.")
    # 턱 EMG: 물었을 때와 평소의 중간(로그)을 기준 배수로
    cl_env = np.concatenate((sel("clench", "env"), sel("grind", "env")))
    cl_pk = np.concatenate((sel("clench", "peak"), sel("grind", "peak")))
    if len(cl_env) and rest_env > 0:
        r = float(np.percentile(cl_env, 75)) / rest_env
        calib["emg_clench_uv"] = round(float(np.percentile(cl_pk, 90)), 1)
        calib["emg_ratio"] = round(float(np.clip(np.sqrt(max(r, 1.0)), 1.8, 4.0)), 2)
        calib["emg_art_uv"] = round(max(C.EMG_ARTIFACT_UV, 2.5 * float(np.percentile(cl_pk, 99))), 0)
        if r < 2.0:
            notes.append(f"이를 물어도 턱 신호가 평소의 {r:.1f}배뿐입니다. 패치 전극 위치/접촉을 확인하세요 (이갈이 감지가 어려움).")

    # 같은 녹음을 새 기준으로 다시 판정해서 확인
    check = verify(logger_dir, calib, spans)
    user_store.set_calib(name, calib)
    rep = dict(사용자=name, 보정=calib, 확인=check, 안내=notes, 수신=stats, 구간={k: v for k, v in spans.items()})
    with open(os.path.join(out, "calibration.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=2)
    print("=== 보정 결과 ===")
    print(f"  조용할 때 소리      : {q_db:.1f} dB (대략값) -> 소리 그래프 0 dB")
    print(f"  숨소리              : 조용할 때보다 +{br_rise:.1f} dB")
    print(f"  코골이 기준         : 평소 + {thr:.1f} dB 이상인 소리가 반복될 때 (숨소리는 안 셈)")
    gtxt = "끔" if calib.get("gsnd_off") else f"고주파 +{20 * np.log10(calib['gsnd_ratio']):.1f} dB 이상 + 턱 움직임 동반"
    print(f"  이갈이 소리 후보    : {gtxt}")
    if "emg_ratio" in calib:
        print(f"  이갈이(턱 EMG)      : 평소 x {calib['emg_ratio']} 이상, 노이즈 기준 {calib['emg_art_uv']:.0f} uV")
    print(f"  확인 (이 녹음 다시 판정): 이 갈기 {check['grind_hit']}/{check['grind_n']}번 소리 잡힘, "
          f"이 꽉 물기 {check['clench_hit']}/{check['clench_n']}번 이갈이 잡힘, "
          f"숨쉬기 중 잘못 잡힌 이갈이 소리 {check['breath_false']}번 / 코골이 {check['breath_snore_s']:.0f}초")
    for t in notes:
        print(f"  ! {t}")
    print(f"\n'{name}' 프로필에 저장했습니다. 다음 측정부터 적용: python collect.py COM4 --feedback --user {name}")
    print(f"보정 녹음/결과: {os.path.abspath(out)}")


def verify(session_dir, calib, spans):
    """보정 녹음을 새 기준으로 처음부터 다시 판정해서, 각 동작에서 잡혔는지 센다."""
    import wave
    emg = np.load(os.path.join(session_dir, "emg.npy"))
    eeg = np.load(os.path.join(session_dir, "eeg.npy"))
    with wave.open(os.path.join(session_dir, "audio.wav")) as w:
        aud = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    p = StreamProcessor(capacity_hours=0.2, calib=calib)
    sec = min(len(emg) // C.EMG_FS, len(aud) // C.AUDIO_FS)
    for s in range(sec):
        p.process(np.column_stack((eeg[s * 1000:(s + 1) * 1000], emg[s * 1000:(s + 1) * 1000])),
                  aud[s * C.AUDIO_FS:(s + 1) * C.AUDIO_FS])

    def any_in(flag, s, e):
        return bool(flag[int(s / HOP_S):int(e / HOP_S) + int(1 / HOP_S)].any())
    gs = p.gsnd_flag[:p.n]
    bs = spans.get("breath", [])
    b_false = 0
    for s, e in bs:
        f = gs[int(s / HOP_S):int(e / HOP_S)]
        b_false += int((f[1:] & ~f[:-1]).sum() + (1 if len(f) and f[0] else 0))
    b_snore = sum(float(p.snore_flag[int(s / HOP_S):int(e / HOP_S)].sum()) * HOP_S for s, e in bs)
    return dict(grind_n=len(spans["grind"]), grind_hit=sum(any_in(gs, s, e) for s, e in spans["grind"]),
                clench_n=len(spans["clench"]), clench_hit=sum(any_in(p.emg_flag[:p.n], s, e) for s, e in spans["clench"]),
                breath_false=b_false, breath_snore_s=b_snore)


if __name__ == "__main__":
    main()
