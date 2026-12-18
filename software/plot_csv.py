"""저장된 CSV로 측정 그래프 다시 그리기 (실시간 창과 같은 모양 + 확대/이동 가능).

사용:
  python plot_csv.py collections\\20261201_021523            측정 폴더 (timeline.csv + events.csv)
  python plot_csv.py collections\\20261201_021523\\timeline.csv
  python plot_csv.py <폴더> --save-only                      창 없이 그림 파일만 저장 (graph_from_csv.png)
  python plot_csv.py <폴더> --user 홍길동                    이 측정을 그 사용자 데이터에 반영(물어봄)하고, 그 사람 맞춤 그래프로 그림
                                                             (덮어쓰지 않고 예전 측정과 섞어서 더함. 같은 측정은 두 번 안 더함)

timeline.csv 가 없는 예전 측정(12/01 이전)은 원본(session 폴더의 emg.npy, eeg.npy, audio.wav)을 지금 판정 기준으로
다시 분석해서 <폴더>\\replay_v2\\ 에 timeline.csv, events.csv, summary.md 를 만든 뒤 그린다 (원래 파일은 건드리지 않음).

창 사용법: 아래 도구막대의 돋보기(확대) / 십자 화살표(이동) / 집(처음 화면). 움직이면 그 구간을 자세히 다시 그린다.
"""
import argparse
import datetime as dt
import glob
import os
import time
import types
import wave

import numpy as np

import user_store
import viz


def find_session(folder):
    hits = glob.glob(os.path.join(folder, "**", "emg.npy"), recursive=True)
    hits = [os.path.dirname(h) for h in hits if os.path.exists(os.path.join(os.path.dirname(h), "audio.wav"))]
    return sorted(hits)[0] if hits else None


def start_time_of(session_dir):
    """폴더 이름 YYYYMMDD_HHMMSS -> 시작 시각(KST). 없으면 파일 시각."""
    name = os.path.basename(os.path.normpath(session_dir))
    try:
        return dt.datetime.strptime(name[-15:], "%Y%m%d_%H%M%S").replace(tzinfo=viz.KST).timestamp()
    except ValueError:
        return os.path.getmtime(os.path.join(session_dir, "emg.npy"))


def replay(session_dir, out, calib=None):
    """원본 신호를 지금 판정 기준(stream.py, config.py)으로 다시 처리해서 timeline.csv / events.csv / summary 를 만든다."""
    import collect
    from stream import StreamProcessor
    os.makedirs(out, exist_ok=True)
    emg = np.load(os.path.join(session_dir, "emg.npy"))
    eeg_p = os.path.join(session_dir, "eeg.npy")
    eeg = np.load(eeg_p) if os.path.exists(eeg_p) else emg
    with wave.open(os.path.join(session_dir, "audio.wav")) as w:
        afs = w.getframerate()
        aud = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    import config as C
    if afs != C.AUDIO_FS:
        raise SystemExit(f"오디오 샘플링 {afs} Hz 가 config.AUDIO_FS({C.AUDIO_FS})와 다릅니다.")
    sec = min(len(emg) // C.EMG_FS, len(aud) // C.AUDIO_FS)
    print(f"[다시 분석] {session_dir}\n  길이 {viz.hms(sec)} -> {out}")
    proc = StreamProcessor(capacity_hours=sec / 3600 + 0.1, calib=calib)
    st = collect.Stats(out, verbose=False)
    st.t0 = start_time_of(session_dir)
    tl = viz.TimelineWriter(os.path.join(out, "timeline.csv"), proc)
    t_start = time.time()
    for s in range(0, sec, 10):
        e = min(sec, s + 10)
        proc.process(np.column_stack((eeg[s * C.EMG_FS:e * C.EMG_FS], emg[s * C.EMG_FS:e * C.EMG_FS])),
                     aud[s * C.AUDIO_FS:e * C.AUDIO_FS])
        st.poll(proc)
        if s % 600 == 0:
            tl.flush(st.t0)
            print(f"  {viz.hms(s)} / {viz.hms(sec)}", flush=True)
    st.close_active(proc)
    tl.flush(st.t0, final=True)
    tl.close()
    args = types.SimpleNamespace(fake=False)
    collect.write_summary(out, proc, st, dict(packets="(원본 다시 분석)", bad_crc="-", lost_packets="-"), args,
                          viz.kst(st.t0).strftime("%Y-%m-%d %H:%M:%S"), True)
    st.f.close()
    print(f"  완료 ({time.time() - t_start:.0f}초): 이갈이 {len(st.grind)}회, 코골이 {len(st.snore)}구간, "
          f"무호흡 의심 {len(st.apnea)}, 노이즈 {len(st.noise)}건")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", help="측정 폴더 또는 timeline.csv")
    ap.add_argument("--save-only", action="store_true", help="창 없이 그림 파일만 저장")
    ap.add_argument("--redo", action="store_true", help="timeline.csv 가 있어도 원본으로 다시 분석")
    ap.add_argument("--user", default=None, help="이 측정을 반영할 사용자 이름 (그 사람 맞춤 그래프로 그리고, 반영할지 물어봄)")
    ap.add_argument("--update", choices=["ask", "yes", "no"], default="ask", help="사용자 데이터 반영: ask/yes/no")
    args = ap.parse_args()
    folder = os.path.dirname(args.path) if args.path.lower().endswith(".csv") else args.path
    if not os.path.isdir(folder):
        raise SystemExit(f"폴더가 없습니다: {folder}")
    if args.redo or not os.path.exists(os.path.join(folder, "timeline.csv")):
        rp = os.path.join(folder, "replay_v2")
        if not args.redo and os.path.exists(os.path.join(rp, "timeline.csv")):
            folder = rp
        else:
            ses = find_session(folder)
            if not ses:
                raise SystemExit("timeline.csv 도 원본(session 폴더의 emg.npy + audio.wav)도 없습니다.")
            calib = user_store.get_user(args.user)[0].get("calib") if args.user else None
            if calib:
                print(f"[사용자] {args.user} 보정값으로 다시 분석합니다.")
            replay(ses, rp, calib)
            folder = rp

    import matplotlib
    if args.save_only:
        matplotlib.use("Agg")
    import collect
    collect.setup_font(matplotlib)
    import matplotlib.pyplot as plt
    import user_store
    src = viz.CsvSource(folder)
    user, limits = None, None
    if args.user:
        user = user_store.clean_name(args.user)
        prof, n = user_store.get_user(user)
        ok = args.update == "yes" or (args.update == "ask" and
                                      input(f"이 CSV 측정을 '{user}' 사용자 데이터에 반영할까요? "
                                            f"(지금 {n}회 반영됨, 덮어쓰지 않고 섞어서 더함) (y/n): ").strip().lower()
                                      in ("y", "yes", "예", "ㅇ"))
        if ok:
            print(f"[사용자] {user_store.add_session(user, src, folder, 'CSV')[1]}")
        prof, n = user_store.get_user(user)
        if n or prof.get("calib"):
            limits = user_store.plot_limits(prof)
            print(f"[사용자] {user} 맞춤 그래프 (반영된 측정 {n}회): 소리 {limits[0]:.0f}~{limits[1]:.0f} dB, 턱 EMG +-{limits[2]:.0f} uV")
    led, snd = bool(src.fb_led()), bool(src.fb_snd())
    fig = plt.figure(figsize=(16, 9.5))
    pl = viz.Plotter(fig, led, snd, live=False, limits=limits, user=user or "")
    title = f"CSV 다시 보기: {os.path.abspath(folder)}" + (f" | 사용자 {user}" if user else "")
    pl.draw(pl.gather(src, full=True), title)
    png = os.path.join(folder, "graph_from_csv.png")
    fig.savefig(png, dpi=110)
    print(f"그림 저장: {png}")
    if args.save_only:
        return
    pl.follow = False
    last = [None]

    def refresh():                                              # 확대/이동하면 그 구간을 자세히 다시 그림
        lim = tuple(pl.ax[0].get_xlim())
        if lim != last[0]:
            last[0] = lim
            pl.draw(pl.gather(src), title)
            fig.canvas.draw_idle()
    timer = fig.canvas.new_timer(interval=700)
    timer.add_callback(refresh)
    timer.start()
    plt.show()


if __name__ == "__main__":
    main()
