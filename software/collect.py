"""이갈이(턱 EMG) + 코골이(마이크) 실시간 데이터 수집기: 그래프를 계속 보여주면서 모든 것을 저장한다.
사용:  python collect.py COM4                     (실시간 그래프 창 + 저장. 창을 닫으면 종료)
       python collect.py COM4 --minutes 60        (60분 뒤 자동 종료)
       python collect.py COM4 --no-gui            (창 없이 저장만: 밤새 측정용, Ctrl+C로 종료)
       python collect.py --fake --minutes 8       (장치 없이 가짜 ESP32로 코드만 시험)
       python collect.py COM4 --dummy-stim 1 --mark-warmup 0.5   (더미 저항 시연: firmware/stim_demo 필요, 출력엔 더미 저항만)
       python collect.py COM4 --feedback --mark-warmup 0.5       (피드백: 이갈이 -> 빵판 LED(전기 자극 표현) + 노트북 소리(청각 자극 표현).
                                                                   firmware/cogoaltis_fw3 필요. 몸에 전기 자극 없음. 코골이는 측정·기록만)
옵션: --window 5 (그래프에 보이는 분, 기본 5)  --baud 921600  --out collections  --hours 10 (최대 기록 시간)
      --user 이름 (안 주면 시작할 때 물어봄: 그 사람 예전 측정에 맞춘 그래프/기준, 끝나면 반영할지 물어봄)  --no-user
그래프 창 버튼: [멈춤]/[다시 시작] = 감지·피드백 잠시 멈춤(회색 구간), [측정 종료] = 끝내고 사용자 데이터 반영 여부 확인,
               [실시간 따라가기] = 확대/이동 후 최신 화면으로. 창을 X로 닫아도 측정은 계속됨(Ctrl+C로 종료)
하는 일:
  - 데이터를 받는 일(별도 스레드)과 그래프 그리기를 분리해서, 그래프가 느려져도 데이터가 빠지지 않는다.
  - 원본 신호(EEG열, 턱 EMG열, 소리)를 계속 파일로 저장한다.  -> session/날짜_시각/
  - 이갈이/코골이/무호흡 의심 구간(비진단)이 생길 때마다 events.csv 에 바로 한 줄씩 추가한다 (엑셀로 열림).
  - 1분마다 summary.md/json 을 갱신하고, 끝나면 최종 요약과 전체 그래프(screen_final.png)를 저장한다.
저장 위치: collections/날짜_시각/   (run_log.txt, events.csv, summary.md, summary.json, screen_final.png, session/)
주의: 시작 후 처음 10초는 조용히(평소 잡음 학습). 전극을 몸에 붙이기 전에 USB 아이솔레이터와 노트북 배터리를 확인한다.
      무호흡 의심 구간은 의료 진단이 아니며, 코골이가 끝난 뒤 10~60초 무음이 있다가 다시 코골이가 시작될 때만 표시한다.
필요: pip install pyserial"""
import argparse
import bisect
import csv
import json
import os
import sys
import threading
import time

import numpy as np

import config as C
from stream import HOP_S, STAGE_LABEL, StreamProcessor

APNEA_MIN, APNEA_MAX = 10.0, 60.0       # 코골이 사이 무음이 이 범위면 '무호흡 의심'(비진단)
SNORE_END_EST = 1.5                      # 마지막 호흡 소리 시작 + 약 1.5초를 코골이 끝으로 추정


class Tee:
    def __init__(self, path):
        self.f, self.o = open(path, "w", encoding="utf-8"), sys.stdout

    def write(self, s):
        self.o.write(s)
        self.f.write(s)

    def flush(self):
        self.o.flush()
        self.f.flush()


def hms(sec):
    sec = int(sec)
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


class Stats:
    """감지된 사건 목록과 events.csv 기록."""
    def __init__(self, out, marker=None, sat_fn=None, dummy_level=0, beep_mode=False, led_mode=False, verbose=True):
        self.t0 = time.time()
        self.verbose = verbose
        self.grind, self.snore, self.apnea, self.noise = [], [], [], []
        self.grind_snd = []                         # grind 와 같은 순서: 이갈이 소리 동반 여부
        self.pauses, self.paused_since = [], None   # [멈춤] 버튼 구간: 이 안에서 생긴 감지는 세지 않고 피드백도 안 함
        self.g_idx = self.s_idx = self.o_idx = self.n_idx = 0
        self.marker = marker
        self.sat_fn = sat_fn or (lambda: False)     # 턱 EMG 원본 포화 여부 (serial_source.SerialSource.saturated)
        self.dummy_level = dummy_level              # 0 = 기록만, 1~5 = 더미 저항 시연
        self.beep_mode = beep_mode                  # True = 소리 피드백
        self.led_mode = led_mode                    # True = 빵판 LED 피드백 (firmware/cogoaltis_fw3)
        self.leds = []                              # 보드가 확인한 LED 깜빡임 시각(초, 요청한 시각 기준)
        self.led_req = []                           # 보냈지만 아직 보드 확인이 안 온 LED 요청 시각
        self.pulses = []                            # 보드가 확인한 더미 펄스: (t, 단계, 펄스 수, DAC mV, 더미 mV, mA)
        self.prev_snore_end = None
        self.f = open(os.path.join(out, "events.csv"), "w", newline="", encoding="utf-8-sig")
        self.w = csv.writer(self.f)
        self.w.writerow(["종류", "시작(경과 시:분:초)", "끝(경과 시:분:초)", "길이(초)", "시작 시계시각", "비고"])
        self.f.flush()

    def add(self, kind, s, e, note=""):
        self.w.writerow([kind, hms(s), hms(e), round(e - s, 1), time.strftime("%H:%M:%S", time.localtime(self.t0 + s)), note])
        self.f.flush()
        if self.verbose:
            print(f"[{hms(e)}] {kind} {e - s:.1f}초 {note}", flush=True)

    def in_pause(self, t):
        return (self.paused_since is not None and t >= self.paused_since - 0.5) or any(s - 0.5 <= t < e for s, e in self.pauses)

    def pause(self, t):
        if self.paused_since is None:
            self.paused_since = t
            if self.verbose:
                print(f"[{hms(t)}] 일시정지: 감지·피드백을 멈춥니다 (데이터 수신은 시간축 유지를 위해 계속)", flush=True)

    def resume(self, t):
        if self.paused_since is not None:
            s, self.paused_since = self.paused_since, None
            self.pauses.append((s, t))
            self.add("일시정지", s, t, "사용자가 [멈춤] 버튼을 누른 구간: 감지·피드백 안 함")

    def poll(self, proc):
        while self.o_idx < len(proc.grind_onsets):                 # 이갈이가 방금 확정됨 -> 자극 요청 마커 판단
            t, g0 = proc.grind_onsets[self.o_idx]
            self.o_idx += 1
            if self.marker is None or self.in_pause(g0):
                continue
            sat = self.sat_fn()
            if self.marker.request(t, proc.current_stage(), quality_ok=not sat, info={"이갈이_시작": hms(g0)}):
                if self.dummy_level:
                    kind = f"더미 저항 펄스 요청 P{self.dummy_level}"
                elif self.led_mode and self.beep_mode:
                    kind = "피드백: LED(전기 자극 표현) + 소리(청각 자극 표현)"
                elif self.led_mode:
                    kind = "피드백: LED(전기 자극 표현)"
                elif self.beep_mode:
                    kind = "소리 피드백(삐)"
                else:
                    kind = "자극 요청 마커(실제 출력 없음)"
                self.add(kind, t, t, f"수면 {STAGE_LABEL.get(proc.current_stage(), '판정 전')}")
            elif self.dummy_level or self.beep_mode or self.led_mode:
                print(f"[{hms(t)}] 이갈이 확정, 보류: {self.marker.last_reason()}", flush=True)
        while self.g_idx < len(proc.grind_events):
            s, e = proc.grind_events[self.g_idx]
            snd = proc.grind_snd[self.g_idx] if self.g_idx < len(proc.grind_snd) else False
            self.g_idx += 1
            if self.in_pause(s):
                continue
            self.grind.append((s, e))
            self.grind_snd.append(snd)
            self.add("이갈이(턱 EMG)", s, e, f"이갈이 소리 동반 {'O' if snd else 'X'}(소리 후보, 미검증)")
        while self.n_idx < len(proc.noise_events):                  # 비정상 노이즈: 이갈이/코골이 판정에서 뺀 구간
            s, e, kind, v = proc.noise_events[self.n_idx]
            self.n_idx += 1
            if self.in_pause(s):
                continue
            self.noise.append((s, e, kind, v))
            self.add(f"비정상 노이즈({kind})", s, e, f"최대 {v:.0f} {'dB' if kind == '소리' else 'uV'}")
        while self.s_idx < len(proc.snore_episodes):
            s, e = proc.snore_episodes[self.s_idx]
            self.s_idx += 1
            end = max(s + 1.0, e - C.SNORE_HOLD_S + SNORE_END_EST)
            if self.in_pause(s):
                self.prev_snore_end = None                          # 멈춤을 사이에 둔 무호흡 판정은 하지 않음
                continue
            if self.prev_snore_end is not None and APNEA_MIN <= s - self.prev_snore_end <= APNEA_MAX \
                    and not any(ps < s and pe > self.prev_snore_end for ps, pe in self.pauses):
                # (v2) 사이에 소리(숨소리)가 한 번이라도 찍혔거나 소음이 있었으면 '무음'이 아니므로 무호흡 의심에서 뺀다
                a, b = self.prev_snore_end + 0.5, s - 0.5
                i = bisect.bisect_left(proc.snore.onsets, a)
                heard = i < len(proc.snore.onsets) and proc.snore.onsets[i] < b
                noisy = any(ns < b and ne > a for ns, ne, _, _ in self.noise)
                if not heard and not noisy:
                    self.apnea.append((self.prev_snore_end, s))
                    self.add("무호흡 의심 구간(비진단)", self.prev_snore_end, s, "코골이 후 소리 없음, 이어서 다시 시작")
            self.snore.append((s, end))
            self.add("코골이(소리)", s, end)
            self.prev_snore_end = end

    def close_active(self, proc):
        """끝나는 시점에 아직 진행 중이던 사건도 기록."""
        self.poll(proc)
        n = proc.n
        if n and proc.emg_flag[n - 1] and not self.in_pause(proc._g_start):
            self.grind.append((proc._g_start, n * HOP_S))
            self.add("이갈이(턱 EMG)", proc._g_start, n * HOP_S, "측정 종료 시 진행 중")
        for kind, cur in proc._nz.items():
            if cur is not None and not self.in_pause(cur[0]):
                self.noise.append((cur[0], cur[1] + HOP_S, kind, float(cur[2])))
                self.add(f"비정상 노이즈({kind})", cur[0], cur[1] + HOP_S,
                         f"최대 {cur[2]:.0f} {'dB' if kind == '소리' else 'uV'} (측정 종료 시 진행 중)")
        if n and proc.snore_flag[n - 1]:
            self.snore.append((proc._s_start, n * HOP_S))
            self.add("코골이(소리)", proc._s_start, n * HOP_S, "측정 종료 시 진행 중")


def write_summary(out, proc, st, stats, args, started, final):
    dur = proc.now
    g_sec = sum(e - s for s, e in st.grind)
    s_sec = sum(e - s for s, e in st.snore)
    info = dict(상태="최종" if final else "진행 중(1분마다 갱신)", 시작=started, 측정길이_초=round(dur, 1),
                이갈이_횟수=len(st.grind), 이갈이_총시간_초=round(g_sec, 1), 이갈이_소리동반=int(sum(st.grind_snd)),
                비정상_노이즈_건수={k: sum(1 for n in st.noise if n[2] == k) for k in ("소리", "턱 EMG")},
                이갈이_시간당_횟수=round(len(st.grind) / (dur / 3600), 1) if dur > 60 else None,
                코골이_구간수=len(st.snore), 코골이_총시간_분=round(s_sec / 60, 1),
                코골이_비율_퍼센트=round(100 * s_sec / dur, 1) if dur > 0 else None,
                무호흡_의심_구간수=len(st.apnea),
                무호흡_의심_최장_초=round(max([e - s for s, e in st.apnea], default=0), 1),
                수면_단계_분={STAGE_LABEL[k]: round(proc.stage_v.count(k) * C.EPOCH_S / 60, 1)
                           for k in sorted(STAGE_LABEL, reverse=True)},
                수면_판정불가_에폭=int(sum(proc.stage_artifact)), 수면_에폭=len(proc.stage_v),
                자극_요청_마커=st.marker.summary() if st.marker else None,
                더미_펄스_보드확인=[dict(시각=hms(t), 단계=l, 펄스=p, DAC_mV=v, 더미_mV=d, 전류_mA=round(m, 3))
                              for t, l, p, v, d, m in st.pulses] if st.dummy_level else None,
                LED_피드백_보드확인=[hms(t) for t in st.leds] if st.led_mode else None,
                한채널_공유=bool(C.SINGLE_CHANNEL), 수신=stats, 가짜데이터=bool(args.fake))
    with open(os.path.join(out, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)
    rows = []
    for h in range(max(1, int(np.ceil(dur / 3600)))):
        a, b = h * 3600, (h + 1) * 3600
        g = sum(1 for s, _ in st.grind if a <= s < b)
        sn = sum(max(0.0, min(e, b) - max(s, a)) for s, e in st.snore) / 60
        ap = sum(1 for s, _ in st.apnea if a <= s < b)
        rows.append(f"| {h + 1}시간째 | {g} | {sn:.1f} | {ap} |")
    fake = "**주의: 가짜 데이터(코드 시험용)입니다. 보고에 쓰지 마세요.**\n\n" if args.fake else ""
    md = f"""# 이갈이·코글이 실시간 수집 요약

{fake}- 상태: {info['상태']}
- 시작: {started} | 측정 길이: {hms(dur)} ({dur:.0f}초)
- 수신: 패킷 {stats.get('packets')}개, CRC 오류 {stats.get('bad_crc')}, 유실 {stats.get('lost_packets')}, 실제 EMG 샘플링 약 {stats.get('measured_emg_fs', 'N/A')} Hz

## 이갈이 (턱 EMG, 패킷 열 {C.CH_EMG})
- 감지 횟수 {info['이갈이_횟수']}회, 총 {g_sec:.0f}초, 시간당 {info['이갈이_시간당_횟수']}회
- 그중 이갈이 소리(고주파 긁는 소리) 후보가 함께 잡힌 것 {info['이갈이_소리동반']}회 (소리 후보는 실측 라벨로 검증 전)

## 비정상 노이즈 (판정에서 뺀 구간)
- 소리 {info['비정상_노이즈_건수']['소리']}건 ({C.SOUND_NOISE_DB:.0f} dB 이상 또는 마이크 입력 끝에 닿음), 턱 EMG {info['비정상_노이즈_건수']['턱 EMG']}건 ({C.EMG_ARTIFACT_UV} uV 이상: 움직임/전극 흔들림 의심)
- 시각별 목록: events.csv 의 '비정상 노이즈' 줄

## 코골이 (마이크)
- 코골이 구간 {info['코골이_구간수']}개, 총 {info['코골이_총시간_분']}분 (측정 시간의 {info['코골이_비율_퍼센트']}%)
- 무호흡 의심 구간(의료 진단 아님) {info['무호흡_의심_구간수']}개, 최장 {info['무호흡_의심_최장_초']}초
  (코골이가 끝난 뒤 {APNEA_MIN:.0f}~{APNEA_MAX:.0f}초 동안 소리가 한 번도 없다가 다시 코골이가 시작된 경우)

## 수면 상태 (EEG 대역 파워 기반 추정, 의료용 판독 아님)
- {' / '.join(f'{k} {v}분' for k, v in info['수면_단계_분'].items())}
- 30초 에폭 {info['수면_에폭']}개 중 근전도가 섞여 저주파만으로 판정(REM 제외) {info['수면_판정불가_에폭']}개
- 전극: {'한 쌍(이어클립 + 패치)으로 뇌파와 근전도를 같은 채널에서 주파수로 나눠 봄' if C.SINGLE_CHANNEL else f'EEG 열 {C.CH_EEG}, EMG 열 {C.CH_EMG}'}

## 자극 요청 마커 ({'더미 저항 시연: 통과하면 보드가 더미 저항에 펄스 출력' if st.dummy_level else '실제 자극 출력 없음, 기록만'})
- {st.marker.summary() if st.marker else '꺼짐'}
- 조건: 시작 후 {st.marker.gate.cfg.warmup_min if st.marker else '-'}분 유예, 최소 {C.MARK_GAP_S:.0f}초 간격, 시간당 {C.MARK_MAX_PER_HOUR}회, 밤당 {C.MARK_MAX_PER_NIGHT}회, 신호 포화 시 보류{', 각성이면 보류' if st.marker and st.marker.skip_awake else ''}
- 모든 판단(마커/보류와 이유): stim_requests.csv
""" + (f"""- **더미 저항 시연**: 보드가 확인한 펄스 {len(st.pulses)}회 (사람 몸이 아닌 더미 저항 출력)
""" + "".join(f"  - {hms(t)} P{l} 펄스 {p}, DAC {v} mV, 더미 양단 {d} mV -> 약 {m:.2f} mA\n" for t, l, p, v, d, m in st.pulses)
   if st.dummy_level else "") + (f"""- **피드백**: 이갈이 확정 + 안전 조건 통과 시 {'빵판 LED(전기 자극 표현)' if st.led_mode else ''}{' + ' if st.led_mode and st.beep_mode else ''}{'노트북 소리(청각 자극 표현)' if st.beep_mode else ''}. 몸에 전기 자극 없음
""" + (f"- 보드가 확인한 LED 깜빡임 {len(st.leds)}회: {', '.join(hms(t) for t in st.leds) or '-'}\n" if st.led_mode else "")
   if (st.led_mode or st.beep_mode) else "") + f"""

## 시간대별
| 구간 | 이갈이 횟수 | 코골이 시간(분) | 무호흡 의심 |
|---|---|---|---|
""" + "\n".join(rows) + f"""

## 사용한 감지 기준 (config.py)
- 이갈이: 평소(최근 {C.EMG_BASE_WIN_S:.0f}초 중앙값) 대비 {C.EMG_RATIO}배 이상이 {C.GRIND_MIN_DUR}초 이상 지속. {C.EMG_ARTIFACT_UV} uV 이상 노이즈와 겹치면 제외
- 코골이: 평소(최근 {C.SNORE_BASE_WIN_S:.0f}초 하위 {C.SNORE_BASE_PCT}%) 대비 {C.SNORE_PULSE_RATIO}배(약 +8 dB) 이상인 소리
  ({C.SNORE_PULSE_GAP}초 이하로 끊긴 조각은 한 번으로 합침)가 {C.SNORE_INTERVAL[0]}~{C.SNORE_INTERVAL[1]}초 간격으로 {C.SNORE_MIN_INTERVALS + 1}번 이상 반복
- 소리 dB는 마이크 사양으로 환산한 대략값(보정 안 됨). 전체 그래프와 표는 screen_final.png, 줄 단위 값은 timeline.csv
- 기준은 2026-12-01 측정 18분으로 맞춘 값이며, 정답 라벨로 평가하지 않았습니다.

## 한계
- 감지 결과는 정답(라벨)과 비교하기 전의 값입니다. 정확도(F1)는 별도로 라벨링해서 평가해야 합니다.
- 소리와 EMG의 시간축은 서로 다른 시계라서 몇 시간 단위로 조금씩 어긋날 수 있습니다.
- 원본 신호는 session/ 폴더에 저장되어 나중에 다시 분석할 수 있습니다.
"""
    md = md.replace("이갈이·코글이", "이갈이·코골이")
    with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as f:
        f.write(md)
    return info


def save_final_png(path, source, led, beep, title):
    """전체 측정 구간 그림 저장 (실시간 창과 같은 모양, 창 없이)."""
    import viz
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    fig = Figure(figsize=(16, 9.5))
    FigureCanvasAgg(fig)
    pl = viz.Plotter(fig, led, beep, live=False)
    pl.draw(pl.gather(source, full=True), title)
    fig.savefig(path, dpi=110)


def setup_font(mpl):
    try:
        import koreanize_matplotlib  # noqa: F401
    except ImportError:
        pass
    from matplotlib import font_manager as fm
    names = {f.name for f in fm.fontManager.ttflist}
    for n in ["Malgun Gothic", "AppleGothic", "NanumGothic", "Noto Sans CJK KR", "Noto Sans KR"]:
        if n in names:
            mpl.rcParams["font.family"] = n
            break
    mpl.rcParams["axes.unicode_minus"] = False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("port", nargs="?")
    ap.add_argument("--baud", type=int, default=C.SERIAL_BAUD)
    ap.add_argument("--minutes", type=float, default=0, help="이 시간(분)이 지나면 자동 종료 (0=계속)")
    ap.add_argument("--window", type=float, default=5, help="그래프에 보이는 시간(분)")
    ap.add_argument("--hours", type=float, default=10, help="메모리에 잡아둘 최대 기록 시간")
    ap.add_argument("--no-gui", action="store_true", help="창 없이 저장만")
    ap.add_argument("--fake", action="store_true", help="가짜 ESP32로 코드 시험(창 없이 끝까지)")
    ap.add_argument("--out", default="collections")
    ap.add_argument("--mark-warmup", type=float, default=None,
                    help=f"자극 요청 마커 시작 유예(분, 기본 {C.MARK_WARMUP_MIN}). 시연 때 0.5 등으로 줄임")
    ap.add_argument("--no-marker", action="store_true", help="자극 요청 마커 끔")
    ap.add_argument("--dummy-stim", type=int, default=0, metavar="단계",
                    help="더미 저항 시연(1~5): 이갈이가 안전 조건을 통과하면 보드(firmware/stim_demo)에 펄스 요청. "
                         "출력 쪽에는 더미 저항만 연결")
    ap.add_argument("--dummy-ohm", type=float, default=1000, help="지금 꽂은 더미 저항 값(옴). 전류 계산용")
    ap.add_argument("--beep", action="store_true",
                    help="소리 피드백: 이갈이가 안전 조건을 통과하면 노트북 스피커로 소리를 냄 (몸에 전기 자극 없음)")
    ap.add_argument("--led", action="store_true",
                    help="LED 피드백: 이갈이가 안전 조건을 통과하면 빵판 LED(GPIO10)를 깜빡임 = 전기 자극 표현 "
                         "(firmware/cogoaltis_fw3 필요, 몸에 전기 자극 없음)")
    ap.add_argument("--feedback", action="store_true", help="--led + --beep (LED = 전기 자극 표현, 소리 = 청각 자극 표현)")
    ap.add_argument("--user", default=None, help="사용자 이름 (안 주면 시작할 때 물어봄). 그 사람의 예전 측정으로 맞춘 기준/그래프 사용")
    ap.add_argument("--no-user", action="store_true", help="사용자 없이 측정 (사용자 데이터에 반영 안 함)")
    ap.add_argument("--update", choices=["ask", "yes", "no"], default="ask",
                    help="끝날 때 사용자 데이터 반영: ask=물어봄(기본), yes=바로 반영, no=반영 안 함")
    args = ap.parse_args()
    if args.feedback:
        args.led = args.beep = True
    if not args.fake and not args.port:
        raise SystemExit(__doc__)
    if args.led and args.dummy_stim:
        raise SystemExit("--led/--feedback 은 firmware/cogoaltis_fw3, --dummy-stim 은 firmware/stim_demo 용이라 같이 쓸 수 없습니다")
    if args.led and args.no_marker:
        raise SystemExit("--led/--feedback 은 안전 게이트(마커)를 거쳐야 하므로 --no-marker 와 같이 쓸 수 없습니다")
    if args.dummy_stim and not 1 <= args.dummy_stim <= 5:
        raise SystemExit("--dummy-stim 단계는 1~5")
    if args.dummy_stim and args.no_marker:
        raise SystemExit("--dummy-stim 은 안전 게이트(마커)를 거쳐야 하므로 --no-marker 와 같이 쓸 수 없습니다")
    if args.beep and args.no_marker:
        raise SystemExit("--beep 은 안전 게이트(마커)를 거쳐야 하므로 --no-marker 와 같이 쓸 수 없습니다")
    if args.dummy_stim and not args.fake:
        print("※ 더미 저항 시연: 자극 출력(MCP4725 → 1k → LED → 더미 저항)에는 사람 몸/전극이 연결되면 안 됩니다.")
        print("  몸에 붙은 전극은 ADS1292R(3.5mm 잭) 쪽에만 있어야 합니다. 노트북 충전기는 뽑고 USB 아이솔레이터를 거칩니다.")
        if input("  자극 출력에는 더미 저항만 연결됨 -> YES 입력: ").strip().upper() != "YES":
            raise SystemExit("취소했습니다.")
    if args.fake:
        args.no_gui = True
    import user_store
    user, profile, n_prev = None, {}, 0
    if not args.no_user and (args.user or not args.fake):
        while True:
            name = args.user or input("사용자 이름을 입력하세요 (그냥 Enter = 사용자 없이 측정): ").strip()
            if not name:
                break
            try:
                profile, n_prev = user_store.get_user(name)
                user = user_store.clean_name(name)
                break
            except ValueError as e:
                print(f"  {e}")
                if args.user:
                    raise SystemExit(1)
    started = time.strftime("%Y-%m-%d %H:%M:%S")
    out = os.path.join(args.out, time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(out, exist_ok=True)
    sys.stdout = Tee(os.path.join(out, "run_log.txt"))
    sys.stderr = sys.stdout                                       # 오류(traceback)도 run_log.txt에 남긴다
    print(f"[시작] {started}  저장 폴더: {os.path.abspath(out)}")
    print(f"[설정] 턱 EMG 열={C.CH_EMG}, EEG 열={C.CH_EEG}{' (한 채널 공유: 이어클립 + 패치)' if C.SINGLE_CHANNEL else ''}, "
          f"포트={'(가짜 ESP32)' if args.fake else args.port}, baud={args.baud}")
    if args.dummy_stim:
        print(f"[설정] 더미 저항 시연: 이갈이 확정 + 안전 조건 통과 시 보드에 P{args.dummy_stim} 펄스 요청 "
              f"(더미 {args.dummy_ohm:.0f} 옴, 깨어 있는 시연이라 '각성' 보류는 끔)")
    elif args.led or args.beep:
        what = " + ".join(w for w, on in (("빵판 LED 깜빡임(전기 자극 표현)", args.led),
                                          ("노트북 소리(청각 자극 표현)", args.beep)) if on)
        print(f"[설정] 피드백: 이갈이 확정 + 안전 조건 통과 시 {what}. 몸에 전기 자극 없음. 코골이는 측정·기록만")
    else:
        print("[설정] 자극: 실제 출력 없음. 이갈이 확정 시 안전 조건을 통과하면 '자극 요청 마커'만 기록 (stim_requests.csv)")
    if user:
        print(f"[사용자] {user}: 예전 측정 {n_prev}회 반영된 프로필" + (" (처음 측정: 기본값으로 시작)" if not n_prev else ""))
        if n_prev or profile.get("calib"):
            print(user_store.describe(profile))
            lo, hi, e = user_store.plot_limits(profile)
            print(f"  -> 그래프 세로축: 소리 {lo:.0f}~{hi:.0f} dB, 턱 EMG +-{e:.0f} uV / 감지 기준선을 이 사람의 평소 값으로 시작")
    else:
        print("[사용자] 없음 (기본 설정, 사용자 데이터에 반영 안 함)")
    print("[안내] 처음 10초는 조용히 계세요 (평소 잡음 학습). 전극을 몸에 붙이기 전에 아이솔레이터와 노트북 배터리를 확인했나요?")

    import matplotlib
    if args.no_gui:
        matplotlib.use("Agg")
    setup_font(matplotlib)
    from serial_source import SerialLink, SerialSource
    from session_logger import SessionLogger

    logger = SessionLogger(os.path.join(out, "session"), dict(source="fake" if args.fake else "serial", tool="collect"))
    if args.fake:
        from fake_device import FakeLink
        link = FakeLink(minutes=args.minutes or 8, seed=5, speed=None, with_audio=True)
    else:
        link = SerialLink(args.port, args.baud)
    src = SerialSource(link, logger)
    proc = StreamProcessor(capacity_hours=args.hours, seed=user_store.seed_levels(profile) if (n_prev or profile.get("calib")) else None,
                           calib=profile.get("calib"))
    proc.stim.t_ready = 1e18                                      # stream.py의 자극 제어(StimController)는 꺼 둠
    beeper = None
    marker = None
    if not args.no_marker:
        from stim_marker import StimMarker
        if args.dummy_stim:
            marker = StimMarker(out, args.mark_warmup, armed=True, skip_awake=False,
                                on_send=lambda t: link.write(f"P{args.dummy_stim}"))
        elif args.led or args.beep:
            if args.beep:
                from beeper import Beeper
                beeper = Beeper()

            def feedback(t):
                if args.led:
                    st.led_req.append(t)
                    link.write("L")                                 # 보드 LED 깜빡임 (fw3). 확인은 '#LED BLINK' 줄로
                if beeper:
                    beeper.beep()
            marker = StimMarker(out, args.mark_warmup, armed=True, skip_awake=False, on_send=feedback)
        else:
            marker = StimMarker(out, args.mark_warmup)
    st = Stats(out, marker, sat_fn=src.saturated, dummy_level=args.dummy_stim, beep_mode=args.beep, led_mode=args.led)
    lock, stop, state = threading.Lock(), threading.Event(), dict(done=False, first=True, last_save=time.time())
    board = dict(armed=False, last_hb=0.0, started=time.time(), warned=False, info=False)

    def board_link():
        """보드가 패킷 사이에 보낸 '#' 줄 처리 (모든 모드). 더미 시연: 1초마다 생존신호(H), 무장 전이면 ARM.
        LED 피드백: fw3 인지 'V'로 확인."""
        if args.led:
            now = time.time()
            if not board["info"] and now - board["last_hb"] >= 2.0:
                board["last_hb"] = now
                link.write("V")
                if not board["warned"] and now - board["started"] > 15:
                    board["warned"] = True
                    print("[경고] 보드가 V에 응답하지 않습니다. firmware/cogoaltis_fw3 가 올라가 있는지 확인하세요. "
                          "(LED 없이 측정·소리는 계속)", flush=True)
        lines, src.parser.lines = src.parser.lines, []
        if not args.dummy_stim:
            for line in lines:
                t = proc.now
                if line.startswith("#LED BLINK"):
                    if st.led_req:
                        t = st.led_req.pop(0)                       # 요청한 순간에 표시 (확인 줄은 수십 ms 늦게 옴)
                    st.leds.append(t)
                    st.add("LED 깜빡임(보드 확인)", t, t, line[11:])
                elif line.startswith("#LED BUSY"):
                    if st.led_req:
                        st.led_req.pop(0)
                    print(f"[{hms(t)}] [보드] LED가 이미 깜빡이는 중이라 이번 요청은 건너뜀", flush=True)
                elif line.startswith("#INFO"):
                    board["info"] = True
                    print(f"[보드] {line[6:]}", flush=True)
                else:                                               # #EVT ADS_STALL / ADS_RESTART / BOOT, #LED BUSY ...
                    print(f"[{hms(t)}] [보드] {line[1:]}", flush=True)
                    logger.event("보드: " + line[1:])
            return
        now = time.time()
        if now - board["last_hb"] >= 1.0:
            board["last_hb"] = now
            link.write("H")
            if not board["armed"]:
                link.write("ARM")
                if not board["warned"] and now - board["started"] > 15:
                    board["warned"] = True
                    print("[경고] 보드가 ARM에 응답하지 않습니다. firmware/stim_demo 가 올라가 있는지 확인하세요.", flush=True)
        for line in lines:
            t = proc.now
            if line.startswith("#STIM ARMED"):
                board["armed"] = True
                print(f"[보드] 무장됨: {line[12:]}", flush=True)
            elif line.startswith("#STIM DISARMED"):
                board["armed"] = False
                print(f"[보드] 무장 해제: {line[15:]}", flush=True)
            elif line.startswith("#STIM DONE"):
                kv = dict(p.split("=", 1) for p in line.split() if "=" in p)
                lvl = int(line.split()[2][1:])
                vout, vload = int(kv.get("vout_mV", 0)), int(kv.get("load_mV", 0))
                ma = vload / args.dummy_ohm
                st.pulses.append((t, lvl, kv.get("pulses", "?"), vout, vload, ma))
                st.add("더미 저항 펄스 출력(보드 확인)", t, t,
                       f"P{lvl} 펄스 {kv.get('pulses', '?')}, DAC {vout} mV, 더미 양단 {vload} mV -> 약 {ma:.2f} mA")
            elif line.startswith("#STIM REJECT"):
                st.add("보드가 펄스 거부", t, t, line[13:])
            else:
                print(f"[보드] {line}", flush=True)

    def worker():
        while not stop.is_set():
            with lock:
                board_link()
            d = src.read_available()
            if d is None:
                if src.finished:
                    break
                time.sleep(0.005)
                continue
            with lock:
                proc.process(*d)
                if state["first"]:
                    st.t0, state["first"] = time.time() - proc.now, False
                st.poll(proc)
                over = args.minutes and proc.now >= args.minutes * 60
            if over:
                break
        state["done"] = True

    th = threading.Thread(target=worker, daemon=True)
    th.start()

    import viz
    timeline = viz.TimelineWriter(os.path.join(out, "timeline.csv"), proc)   # 그래프를 다시 그릴 수 있는 줄 단위 기록
    live = viz.LiveSource(proc, st)

    def periodic():
        if time.time() - state["last_save"] >= 60 and proc.n:
            state["last_save"] = time.time()
            with lock:
                write_summary(out, proc, st, src.stats(), args, started, False)
                timeline.flush(st.t0)

    def console_loop():
        last = 0
        while not state["done"]:
            time.sleep(0.5)
            periodic()
            if time.time() - last >= 60:
                last = time.time()
                print(f"[{hms(proc.now)}] 이갈이 {len(st.grind)}회, 코골이 {len(st.snore)}구간, 노이즈 {len(st.noise)}건 | {src.status()}",
                      flush=True)
                if src.saturated():
                    print("   경고: 턱 EMG 신호가 너무 큽니다(포화). 전극 접촉/연결을 확인하세요.", flush=True)

    try:
        if args.no_gui:
            console_loop()
        else:
            import matplotlib.pyplot as plt
            fig = plt.figure(figsize=(16, 9.5))
            try:
                fig.canvas.manager.set_window_title(f"CoGoalTis 측정 그래프{' - ' + user if user else ''}")
            except Exception:
                pass

            def on_pause():                                         # [멈춤] / [다시 시작]
                with lock:
                    if st.paused_since is None:
                        st.pause(proc.now)
                    else:
                        st.resume(proc.now)
                    paused = st.paused_since is not None
                pl.set_paused(paused)

            def on_stop():                                          # [측정 종료]: 멈추고, 사용자 데이터 반영 여부를 묻고, 창 닫기
                if state.get("stopping"):
                    return
                state["stopping"] = True
                stop.set()
                th.join(timeout=5)
                if user:
                    state["update"] = ask_yes_no("측정 종료",
                                                 f"측정을 종료했습니다 (총 {hms(proc.now)}).\n\n"
                                                 f"이번 측정을 '{user}' 사용자 데이터에 반영할까요?\n"
                                                 "(예: 다음 측정부터 이 사람에게 맞춘 기준·그래프에 반영 / 아니오: 저장만)")
                timer.stop()
                plt.close(fig)

            pl = viz.Plotter(fig, args.led, args.beep, live=True, user=user or "",
                             limits=user_store.plot_limits(profile) if (n_prev or profile.get("calib")) else None,
                             on_pause=on_pause, on_stop=on_stop)

            def update():
                if state.get("stopping"):
                    return
                periodic()
                with lock:
                    D = pl.gather(live, window_min=args.window)
                pl.frame(D, f"{src.status().split(' | 저장')[0]}{' | 사용자 ' + user if user else ''}"
                            " | 확대/이동: 아래 돋보기·십자 아이콘")
                if state["done"]:                                   # --minutes 가 다 됨: 창을 닫아 바로 최종 저장으로
                    state["stopping"] = True
                    timer.stop()
                    plt.close(fig)

            timer = fig.canvas.new_timer(interval=100)              # 0.1초마다 이어 그리기 (부드럽게)
            timer.add_callback(update)
            timer.start()
            plt.show()
            if not state["done"] and not state.get("stopping"):     # 그래프 창만 닫힘: 측정은 계속 (12/01 창 닫힘으로 측정이 끝난 일 방지)
                print("\n[안내] 그래프 창을 닫았습니다. 측정은 계속됩니다. 끝내려면 이 창에서 Ctrl+C 를 누르세요.", flush=True)
                console_loop()
    except KeyboardInterrupt:
        print("\n[중단] Ctrl+C: 지금까지의 결과를 저장합니다.")
    finally:
        stop.set()
        th.join(timeout=5)
        if st.paused_since is not None:
            st.resume(proc.now)
        if args.dummy_stim:
            try:
                link.write("S")                                     # 끝낼 때 출력 0 + 무장 해제
            except Exception:
                pass
        with lock:
            st.close_active(proc)
            stats = src.stats()
            info = write_summary(out, proc, st, stats, args, started, True)
            timeline.flush(st.t0, final=True)
            timeline.close()
            if proc.n > 1:
                save_final_png(os.path.join(out, "screen_final.png"), live, args.led, args.beep,
                               f"측정 종료 | 총 {hms(proc.now)} | 이갈이 {len(st.grind)}회, 코골이 {info['코골이_총시간_분']}분")
        print(f"\n=== 결과 요약 ===\n측정 {hms(proc.now)} | 이갈이 {info['이갈이_횟수']}회 | 코골이 {info['코골이_구간수']}구간 {info['코골이_총시간_분']}분 | 무호흡 의심 {info['무호흡_의심_구간수']}개(비진단)")
        print(f"수면(추정) {info['수면_단계_분']} | 판정 불가 에폭 {info['수면_판정불가_에폭']}/{info['수면_에폭']} | "
              f"자극 요청 마커 {info['자극_요청_마커']}")
        print(f"저장 폴더: {os.path.abspath(out)}\n  summary.md / events.csv / timeline.csv / stim_requests.csv / screen_final.png / run_log.txt / session/ (원본)\n"
              f"  그래프 다시 보기: python plot_csv.py \"{out}\"")
        st.f.close()
        try:                                                        # events.csv를 시간순으로 정렬해서 다시 저장
            p = os.path.join(out, "events.csv")
            with open(p, newline="", encoding="utf-8-sig") as f:
                rows = list(csv.reader(f))
            head, body = rows[0], sorted(rows[1:], key=lambda r: (r[1], r[0]))
            with open(p, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(head)
                w.writerows(body)
        except OSError:
            pass
        src.close()
        if user:                                                    # 사용자 데이터에 반영 (확인 받은 뒤)
            ok = state.get("update")
            if ok is None:
                ok = args.update == "yes" or (args.update == "ask" and
                                              input(f"\n이번 측정을 '{user}' 사용자 데이터에 반영할까요? (y/n): ").strip().lower()
                                              in ("y", "yes", "예", "ㅇ"))
            if ok:
                try:
                    done, msg = user_store.add_session(user, viz.CsvSource(out), out, "측정")
                except Exception as e:                              # 반영 실패해도 측정 결과 파일은 이미 저장됨
                    done, msg = False, f"반영 실패: {e}"
                print(f"[사용자] {msg}")
            else:
                print(f"[사용자] 반영하지 않았습니다. 나중에 반영: python plot_csv.py \"{out}\" --user {user}")


def ask_yes_no(title, text):
    """그래프 창 위에 예/아니오 확인 창."""
    try:
        from tkinter import messagebox
        return bool(messagebox.askyesno(title, text))
    except Exception:
        return input(f"{text} (y/n): ").strip().lower() in ("y", "yes", "예", "ㅇ")


if __name__ == "__main__":
    main()
