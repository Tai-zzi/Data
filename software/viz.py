"""측정 그래프: 실시간 창(collect.py), 끝난 뒤 저장 그림, CSV 다시 보기(plot_csv.py)가 모두 이 파일을 쓴다.

화면 구성 (2026-12-01 피드백 반영)
  왼쪽: ① 턱 EMG  ② 소리 크기 dB  ③ 수면 상태(뇌파 추정)  ④ 피드백(LED/소리, 피드백 모드일 때만)
  오른쪽: 요약, 이갈이 감지 표, 비정상 노이즈 표 (실시간으로 한 줄씩 추가)
  가로축 = 한국 표준시(KST). 오른쪽 위 = 측정 경과 시간.
  세로축은 측정 중 고정 (사용자 프로필이 있으면 그 사람의 평소~코골이 크기에 맞춘 범위). 범위 밖 = 비정상 노이즈.
실시간 창
  - 데이터 선은 0.1초마다 이어서 그린다(블리팅). 화면 전체는 오른쪽 끝에 닿아 창이 넘어갈 때나 표가 바뀔 때만 다시 그린다.
  - 아래 도구막대 돋보기/십자 화살표로 확대·이동하면 자동 따라가기가 멈추고, [실시간 따라가기]로 돌아온다.
  - [멈춤]/[다시 시작], [측정 종료] 버튼.
"""
import csv
import datetime as dt
import os
import time

import numpy as np

import config as C

KST = dt.timezone(dt.timedelta(hours=9))
MAXPTS = 4000                      # 화면에 그리는 최대 점 수 (긴 구간은 묶어서 최대값으로)
LIVE_MAXPTS = 2000
LEAD_S = 20.0                      # 실시간: 오른쪽 여유. 데이터가 여기 닿으면 창을 한 번에 넘긴다
TABLE_ROWS = 12
STAGE_NAMES = {3: "각성", 2: "REM", 1: "얕은 수면", 0: "깊은 수면"}
ARRAYS = ("emg_peak", "emg_flag", "emg_art", "aud_db", "aud_thr_db", "wide_db", "snore_flag", "gsnd_flag", "noise_flag")
HOW = dict(emg_peak="peak", aud_db="max", aud_thr_db="max", wide_db="max")


def hms(sec):
    sec = int(max(0, sec))
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def kst(unix):
    return dt.datetime.fromtimestamp(unix, KST)


def _bin(x, step, how):
    """step개씩 묶기 (화면용). how: 'peak'(부호 있는 절대값 최대) / 'max' / 'any'."""
    if step <= 1:
        return x
    m = len(x) // step * step
    if m == 0:
        return x[:0]
    b = x[:m].reshape(-1, step)
    if how == "any":
        return b.any(axis=1)
    if how == "max":
        with np.errstate(all="ignore"):
            return np.nanmax(np.where(np.isnan(b), -np.inf, b), axis=1)
    return b[np.arange(len(b)), np.abs(np.nan_to_num(b)).argmax(axis=1)]


def _in_spans(t, spans):
    return any(s <= t < e for s, e in spans)


# ------------------------------------------------------------------ 데이터 출처 2가지
class LiveSource:
    """측정 중인 StreamProcessor + collect.Stats 에서 바로 읽는다."""
    def __init__(self, proc, st):
        from stream import HOP_S
        self.proc, self.st, self.dt = proc, st, HOP_S

    @property
    def t0(self):
        return self.st.t0

    @property
    def n(self):
        return self.proc.n

    @property
    def now(self):
        return self.proc.now

    def arr(self, name, i0, i1):
        return getattr(self.proc, name)[i0:i1]

    def stages(self):
        return list(self.proc.stage_t), list(self.proc.stage_v)

    def pauses(self):
        sp = list(self.st.pauses)
        if self.st.paused_since is not None:
            sp.append((self.st.paused_since, self.proc.now))
        return sp

    def grind_rows(self):
        p, st = self.proc, self.st
        rows = [(s, e, snd) for (s, e), snd in zip(st.grind, st.grind_snd)]
        if p.n and p.emg_flag[p.n - 1] and not st.in_pause(p._g_start):
            rows.append((p._g_start, None, None))                       # 진행 중
        return rows

    def noise_rows(self):
        rows = list(self.st.noise)
        for kind, cur in self.proc._nz.items():
            if cur is not None and not self.st.in_pause(cur[0]):
                rows.append((cur[0], None, kind, float(cur[2])))       # 진행 중
        return sorted(rows, key=lambda r: r[0])                         # 시작 시각으로만 정렬 (진행 중 행의 None 끝과 비교하지 않도록)

    def apnea(self):
        return list(self.st.apnea)

    def fb_led(self):
        return list(self.st.leds)

    def fb_snd(self):
        return list(self.st.marker.marks) if (self.st.marker and self.st.beep_mode) else []

    def sound_ref(self):
        return self.proc.sound_ref

    def snore_minutes(self):
        p = self.proc
        tot = float(p.snore_flag[:p.n].sum())
        for s, e in self.pauses():
            tot -= float(p.snore_flag[int(s / self.dt):int(e / self.dt)].sum())
        return tot * self.dt / 60

    def emg_warn(self):
        return self.st.sat_fn()


class CsvSource:
    """저장된 timeline.csv (+ 같은 폴더의 events.csv) 에서 읽는다."""
    def __init__(self, folder):
        self.folder = folder
        with open(os.path.join(folder, "timeline.csv"), newline="", encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))
        head, body = rows[0], rows[1:]
        col = {h: i for i, h in enumerate(head)}
        if not body:
            raise SystemExit("timeline.csv 에 데이터가 없습니다.")

        def num(name, kind=float):
            j = col[name]
            if kind is bool:
                return np.array([r[j] == "1" for r in body])
            return np.array([float(r[j]) if r[j] != "" else np.nan for r in body], np.float32)

        t = num("경과_초").astype(float)
        self.dt = float(np.median(np.diff(t))) if len(t) > 1 else C.TIMELINE_DT
        first = dt.datetime.strptime(body[0][col["시각(KST)"]], "%Y-%m-%d %H:%M:%S.%f").replace(tzinfo=KST)
        self.t0 = first.timestamp() - t[0]
        self.n = len(body)
        self.now = float(t[-1]) + self.dt
        self._a = dict(emg_peak=num("턱EMG_uV"), emg_flag=num("이갈이", bool), emg_art=num("턱EMG_노이즈", bool),
                       aud_db=num("소리_dB"), aud_thr_db=num("소리기준_dB"), wide_db=num("전체소리_dB"),
                       snore_flag=num("코골이", bool), gsnd_flag=num("이갈이소리", bool), noise_flag=num("소리_노이즈", bool))
        st = num("수면단계")
        self._stages = ([], [])
        ep = None
        for i in range(self.n):
            e = int(t[i] // C.EPOCH_S)
            if e != ep and np.isfinite(st[i]):
                ep = e
                self._stages[0].append(e * C.EPOCH_S)
                self._stages[1].append(int(st[i]))
        self._ev = self._events()
        self._ref = None
        rp = os.path.join(folder, "sound_ref.json")
        if os.path.exists(rp):
            import json
            with open(rp, encoding="utf-8") as f:
                self._ref = json.load(f).get("quiet_db")
        if self._ref is None:                               # 예전 기록: 조용한 쪽(하위 10%)을 0 dB로
            v = self._a["aud_db"][np.isfinite(self._a["aud_db"]) & ~self._a["noise_flag"]]
            self._ref = float(np.percentile(v, 10)) if len(v) else None

    def sound_ref(self):
        return self._ref

    def _events(self):
        ev = dict(grind=[], noise=[], apnea=[], led=[], snd=[], pause=[])
        p = os.path.join(self.folder, "events.csv")
        if not os.path.exists(p):
            return ev

        def sec(x):
            h, m, s = (int(v) for v in x.split(":"))
            return h * 3600 + m * 60 + s
        with open(p, newline="", encoding="utf-8-sig") as f:
            for r in list(csv.reader(f))[1:]:
                if len(r) < 3:
                    continue
                kind, s, note = r[0], sec(r[1]), (r[5] if len(r) > 5 else "")
                try:
                    e = s + float(r[3])                         # '길이(초)' 열 (시:분:초 칸은 초 단위로 잘려 있음)
                except (ValueError, IndexError):
                    e = sec(r[2])
                if kind.startswith("이갈이(턱 EMG)") and "진행 중" not in note:
                    ev["grind"].append((s, e, "소리 동반 O" in note))
                elif kind.startswith("비정상 노이즈"):
                    v = "".join(ch for ch in note.split("최대")[-1].split()[0] if ch.isdigit() or ch == ".")
                    ev["noise"].append((s, e, "소리" if "소리" in kind else "턱 EMG", float(v or 0)))
                elif kind.startswith("무호흡"):
                    ev["apnea"].append((s, e))
                elif kind.startswith("LED 깜빡임"):
                    ev["led"].append(s)
                elif kind.startswith("피드백") and "소리" in kind or kind.startswith("소리 피드백"):
                    ev["snd"].append(s)
                elif kind.startswith("일시정지"):
                    ev["pause"].append((s, e))
        return ev

    def arr(self, name, i0, i1):
        return self._a[name][i0:i1]

    def stages(self):
        return self._stages

    def pauses(self):
        return self._ev["pause"]

    def grind_rows(self):
        return self._ev["grind"]

    def noise_rows(self):
        return sorted(self._ev["noise"])

    def apnea(self):
        return self._ev["apnea"]

    def fb_led(self):
        return self._ev["led"]

    def fb_snd(self):
        return self._ev["snd"]

    def snore_minutes(self):
        f = self._a["snore_flag"].copy()
        for s, e in self.pauses():
            f[int(s / self.dt):int(e / self.dt)] = False
        return float(f.sum()) * self.dt / 60

    def emg_warn(self):
        return False


# ------------------------------------------------------------------ timeline.csv 쓰기 (측정 중 1분마다 이어 쓰기)
TL_HEAD = ["시각(KST)", "경과_초", "턱EMG_uV", "이갈이", "턱EMG_노이즈", "소리_dB", "소리기준_dB", "전체소리_dB",
           "코골이", "이갈이소리", "소리_노이즈", "수면단계"]


class TimelineWriter:
    """StreamProcessor 배열을 TIMELINE_DT(0.25초) 간격으로 묶어 timeline.csv 에 이어 쓴다.
    수면 단계는 30초 에폭이 끝나야 정해지므로, 평소에는 끝난 에폭까지만 쓰고 마지막(final)에 나머지를 쓴다."""
    def __init__(self, path, proc):
        from stream import HOP_S
        self.proc, self.hop = proc, HOP_S
        self.k = max(1, int(round(C.TIMELINE_DT / HOP_S)))
        self.w = 0
        self.f = open(path, "w", newline="", encoding="utf-8-sig")
        self.cw = csv.writer(self.f)
        self.cw.writerow(TL_HEAD)
        self.f.flush()

    def flush(self, t0, final=False):
        p = self.proc
        upto = p.n if final else min(p.n, int(len(p.stage_v) * C.EPOCH_S / self.hop))
        upto = upto // self.k * self.k if not final else upto
        if upto <= self.w or t0 is None:
            return
        i0, i1, k = self.w, upto, self.k

        def g(name, how):
            x = getattr(p, name)[i0:i1]
            m = (len(x) + k - 1) // k * k
            if m > len(x):
                pad = np.zeros(m - len(x), bool) if x.dtype == bool else np.full(m - len(x), np.nan, np.float32)
                x = np.concatenate((x, pad))
            return _bin(x, k, how)
        cols = dict(peak=g("emg_peak", "peak"), gf=g("emg_flag", "any"), ga=g("emg_art", "any"), adb=g("aud_db", "max"),
                    thr=g("aud_thr_db", "max"), wdb=g("wide_db", "max"), sf=g("snore_flag", "any"),
                    gs=g("gsnd_flag", "any"), nf=g("noise_flag", "any"))

        def f1(v):
            return "" if not np.isfinite(v) else f"{v:.1f}"
        rows = []
        for j in range(len(cols["peak"])):
            t = (i0 + j * k) * self.hop
            ep = int(t // C.EPOCH_S)
            stage = p.stage_v[ep] if ep < len(p.stage_v) else ""
            rows.append([kst(t0 + t).strftime("%Y-%m-%d %H:%M:%S.%f")[:-4], f"{t:.2f}", f1(cols["peak"][j]),
                         int(cols["gf"][j]), int(cols["ga"][j]), f1(cols["adb"][j]), f1(cols["thr"][j]), f1(cols["wdb"][j]),
                         int(cols["sf"][j]), int(cols["gs"][j]), int(cols["nf"][j]), stage])
        self.cw.writerows(rows)
        self.f.flush()
        self.w = i1
        if p.sound_ref is not None:                            # 소리 그래프 0 dB 기준 (CSV 다시 보기에서 같은 기준)
            import json
            with open(os.path.join(os.path.dirname(self.f.name), "sound_ref.json"), "w", encoding="utf-8") as f:
                json.dump(dict(quiet_db=round(float(p.sound_ref), 2), 설명="소리 그래프의 0 dB = 조용할 때 크기(대략 dB)"),
                          f, ensure_ascii=False)

    def close(self):
        self.f.close()


# ------------------------------------------------------------------ 그리기
class Plotter:
    """live=True: 실시간 창 (버튼 + 부드러운 갱신). limits=(0, 소리 위 dB(조용할 때 = 0 기준), 턱 EMG +-uV): 사용자 맞춤 세로축."""
    def __init__(self, fig, led=False, beep=False, live=False, limits=None, on_pause=None, on_stop=None, user=""):
        import matplotlib.dates as mdates
        self.fig, self.led, self.beep, self.fb, self.live = fig, led, beep, (led or beep), live
        self.snd_lo, self.snd_hi, self.emg_hi = limits or (0.0, C.SOUND_REL_TOP_DB, C.EMG_YLIM_UV)
        self.ref = None                                        # 소리 0 dB 기준 (조용할 때 크기)
        self.follow, self._busy, self._tables, self._sig = True, False, {}, {}
        self.win0, self._xlim = None, None
        self._bg, self._anim_on, self._last_full = None, False, 0.0
        self.paused = False
        rows = [3, 3, 1.5] + ([1.1] if self.fb else [])
        gs = fig.add_gridspec(len(rows), 2, width_ratios=[3.1, 1.35], height_ratios=rows,
                              left=0.06, right=0.985, top=0.93, bottom=0.1 if live else 0.07, hspace=0.45, wspace=0.09)
        a0 = fig.add_subplot(gs[0, 0])
        self.ax = [a0] + [fig.add_subplot(gs[i, 0], sharex=a0) for i in range(1, len(rows))]
        right = gs[:, 1].subgridspec(3, 1, height_ratios=[0.8, 2.3, 2.3], hspace=0.25)
        self.ax_sum, self.ax_g, self.ax_n = (fig.add_subplot(right[i]) for i in range(3))
        for a in (self.ax_sum, self.ax_g, self.ax_n):
            a.axis("off")
        a0, a1, a2 = self.ax[:3]
        a0.set_title("① 턱근육(EMG): 이갈이 = 빨강 / 보라 x = 비정상 노이즈(움직임 등, 이갈이에서 뺌) / 초록 점선 = 피드백",
                     loc="left", fontsize=10)
        self.emg, = a0.plot([], [], color="tab:blue", lw=0.7)
        self.emg_hot, = a0.plot([], [], color="tab:red", lw=1.2)
        self.emg_art, = a0.plot([], [], ls="none", marker="x", ms=6, color="purple", clip_on=False)
        for s in (1, -1):
            a0.axhline(s * C.EMG_ARTIFACT_UV, color="purple", ls="--", lw=0.7, alpha=0.6)
        a0.set_ylim(-self.emg_hi, self.emg_hi)
        a0.set_ylabel("µV")
        tag = f" [{user} 맞춤 범위]" if (user and limits) else ""
        a1.set_title(f"② 소리 크기 (조용할 때 = 0 dB){tag}: 코골이 = 빨강 / 주황 막대 = 이갈이 소리(턱 움직임 동반) / 보라 ▲ = 비정상 소음"
                     " / 주황 음영 = 무호흡 의심(비진단)", loc="left", fontsize=10)
        self.aud, = a1.plot([], [], color="tab:blue", lw=0.8)
        self.aud_hot, = a1.plot([], [], color="tab:red", lw=1.3)
        self.aud_thr, = a1.plot([], [], "r--", lw=0.7, alpha=0.5)
        self.gsnd, = a1.plot([], [], ls="none", marker="|", ms=14, mew=2, color="darkorange")
        self.noise, = a1.plot([], [], ls="none", marker="^", ms=7, color="purple", clip_on=False)
        self.noise_line = a1.axhline(np.nan, color="purple", ls="--", lw=0.7, alpha=0.6)
        a1.set_ylim(self.snd_lo, self.snd_hi)
        a1.set_ylabel("dB")
        a2.set_title("③ 수면 상태 (이어클립 뇌파로 30초마다 추정, 의료 판독 아님)", loc="left", fontsize=10)
        self.hyp, = a2.plot([], [], color="tab:purple", lw=1.8, drawstyle="steps-post")
        a2.set_ylim(-0.5, 3.5)
        a2.set_yticks([3, 2, 1, 0])
        a2.set_yticklabels([STAGE_NAMES[k] for k in (3, 2, 1, 0)], fontsize=8)
        if self.fb:
            a3 = self.ax[3]
            parts = [p for p, on in (("노란 별 = LED(전기 자극 표현)", led), ("파란 삼각형 = 소리(청각 자극 표현)", beep)) if on]
            a3.set_title("④ 피드백: " + " / ".join(parts) + " / 몸에 전기 자극 없음", loc="left", fontsize=10)
            self.fb_led, = a3.plot([], [], ls="none", marker="*", ms=14, color="gold", mec="darkgoldenrod")
            self.fb_snd, = a3.plot([], [], ls="none", marker="v", ms=10, color="tab:blue")
            a3.set_ylim(-0.6, 1.6)
            a3.set_yticks([1, 0])
            a3.set_yticklabels(["LED", "소리"], fontsize=8)
        for a in self.ax:
            a.grid(alpha=0.25)
            a.xaxis_date(tz=KST)
        self.ax[-1].xaxis.set_major_locator(mdates.AutoDateLocator(tz=KST))
        self.ax[-1].xaxis.set_major_formatter(mdates.DateFormatter("%H:%M", tz=KST))
        for a in self.ax[:-1]:
            a.tick_params(labelbottom=False)
        self.ax[-1].set_xlabel("한국 표준시 (KST)")
        box = dict(boxstyle="round", fc="white", ec="gray", alpha=0.9)
        self.st0 = a0.text(0.995, 0.95, "", transform=a0.transAxes, ha="right", va="top", fontsize=11, bbox=box)
        self.st1 = a1.text(0.995, 0.95, "", transform=a1.transAxes, ha="right", va="top", fontsize=11, bbox=box)
        self.st3 = self.ax[3].text(0.995, 0.92, "", transform=self.ax[3].transAxes, ha="right", va="top",
                                   fontsize=10, bbox=box) if self.fb else None
        self.elapsed = fig.text(0.985, 0.985, "", ha="right", va="top", fontsize=14, fontweight="bold")
        self.title = fig.text(0.06, 0.985, "", ha="left", va="top", fontsize=10)
        self.pause_txt = a0.text(0.5, 0.5, "", transform=a0.transAxes, ha="center", va="center", fontsize=22,
                                 color="dimgray", fontweight="bold")
        self.sum = self.ax_sum.text(0, 1, "", va="top", ha="left", fontsize=10, transform=self.ax_sum.transAxes)
        self.fb_lines, self.spans = [], []
        self.anim = [self.emg, self.emg_hot, self.emg_art, self.aud, self.aud_hot, self.aud_thr, self.gsnd, self.noise,
                     self.st0, self.st1, self.elapsed, self.title, self.pause_txt] + ([self.st3] if self.st3 else [])
        self.btn = {}
        if live:
            from matplotlib.widgets import Button
            spec = [("pause", "멈춤", 0.48, on_pause), ("stop", "측정 종료", 0.62, on_stop), ("follow", "실시간 따라가기 (켜짐)", 0.76, None)]
            for key, label, x, fn in spec:
                b = Button(fig.add_axes([x, 0.012, 0.13 if key != "follow" else 0.2, 0.045]), label,
                           color="#f4f4f4", hovercolor="#dde8ff")
                b.label.set_fontsize(11)
                self.btn[key] = b
            self.btn["follow"].on_clicked(self._resume)
            if on_pause:
                self.btn["pause"].on_clicked(lambda _e: on_pause())
            if on_stop:
                self.btn["stop"].on_clicked(lambda _e: on_stop())
            a0.callbacks.connect("xlim_changed", self._user_moved)
            fig.canvas.mpl_connect("draw_event", self._on_draw)

    # --- 버튼 / 사용자가 움직임
    def set_paused(self, paused):
        self.paused = paused
        if "pause" in self.btn:
            self.btn["pause"].label.set_text("다시 시작" if paused else "멈춤")
            self.fig.canvas.draw_idle()

    def _user_moved(self, _ax):
        if not self._busy and self.follow:
            self.follow = False
            self._set_animated(False)
            if self.btn:
                self.btn["follow"].label.set_text("실시간 따라가기 (눌러서 켜기)")

    def _resume(self, _evt=None):
        self.follow, self.win0 = True, None
        if self.btn:
            self.btn["follow"].label.set_text("실시간 따라가기 (켜짐)")
            self.fig.canvas.draw_idle()

    def _set_animated(self, on):
        if self._anim_on != on:
            self._anim_on = on
            for a in self.anim:
                a.set_animated(on)
            self._bg = None

    def _on_draw(self, _evt):
        if self._anim_on:
            self._bg = self.fig.canvas.copy_from_bbox(self.fig.bbox)
            for a in self.anim:
                self.fig.draw_artist(a)

    # --- 데이터 모으기 (측정 스레드 잠금 안에서 짧게)
    def gather(self, src, full=False, window_min=5.0):
        if src.t0 is None or src.n < 2:
            return None
        now = src.now
        w = window_min * 60
        if full:
            x0, x1 = 0.0, now
        elif self.follow:
            if self.win0 is None or now > self.win0 + w + LEAD_S - 0.5:
                self.win0 = max(0.0, now - w)                  # 오른쪽 끝에 닿음 -> 창을 한 번에 넘김
            x0, x1 = self.win0, self.win0 + w + LEAD_S
        else:
            lo, hi = self.ax[0].get_xlim()
            x0, x1 = lo * 86400 - src.t0, hi * 86400 - src.t0
        i0 = max(0, int(x0 / src.dt) - 1)
        i1 = min(src.n, int(x1 / src.dt) + 2)
        if i1 - i0 < 2:
            i0, i1 = max(0, min(i0, src.n - 2)), src.n
        step = max(1, int(np.ceil((i1 - i0) / (LIVE_MAXPTS if (self.live and not full) else MAXPTS))))
        D = dict(full=full, x0=x0, x1=x1, now=now, t0=src.t0, dt=src.dt, step=step)
        for name in ARRAYS:
            D[name] = _bin(np.asarray(src.arr(name, i0, i1)), step, HOW.get(name, "any"))
        m = len(D["emg_peak"])
        D["t"] = (i0 + np.arange(m) * step) * src.dt
        D["last_g"] = bool(src.arr("emg_flag", src.n - 1, src.n).any())
        D["last_s"] = bool(src.arr("snore_flag", src.n - 1, src.n).any())
        D["last_n"] = bool(src.arr("noise_flag", max(0, src.n - 20), src.n).any() or
                           src.arr("emg_art", max(0, src.n - 20), src.n).any())
        D["stages"], D["pauses"] = src.stages(), src.pauses()
        D["grind"], D["noise"], D["apnea"] = src.grind_rows(), src.noise_rows(), src.apnea()
        D["led"], D["snd"] = src.fb_led(), src.fb_snd()
        D["snore_min"], D["warn"] = src.snore_minutes(), src.emg_warn()
        D["ref"] = src.sound_ref()
        return D

    def _changed(self, key, sig):
        if self._sig.get(key) == sig:
            return False
        self._sig[key] = sig
        return True

    # --- 그리기: 데이터 바꾸기. 반환 = 화면 전체를 다시 그려야 하는지
    def draw(self, D, status=""):
        if D is None:
            return False
        heavy = False
        X = lambda s: (D["t0"] + np.asarray(s, float)) / 86400.0                    # noqa: E731  초 -> 날짜 숫자
        x = X(D["t"])
        lim = self.emg_hi * 0.985
        pk = np.clip(D["emg_peak"], -lim, lim)
        self.emg.set_data(x, pk)
        self.emg_hot.set_data(x, np.where(D["emg_flag"], pk, np.nan))
        self.emg_art.set_data(x[D["emg_art"]], np.sign(pk[D["emg_art"]]) * lim)
        top = self.snd_hi - 0.5
        ref = D["ref"]
        if ref is not None and self._changed("ref", round(ref, 1)):   # 0 dB 기준이 정해짐 -> 소음 기준선 위치
            self.ref = ref
            self.noise_line.set_ydata([C.SOUND_NOISE_DB - ref] * 2)
            heavy = True
        r = ref if ref is not None else np.nan                         # 처음 10초(기준 학습 전)는 소리 선을 그리지 않음
        adb = np.clip(D["aud_db"] - r, self.snd_lo, top)
        self.aud.set_data(x, adb)
        self.aud_hot.set_data(x, np.where(D["snore_flag"], adb, np.nan))
        self.aud_thr.set_data(x, D["aud_thr_db"] - r)
        gf = D["gsnd_flag"]
        on = gf & ~np.concatenate(([False], gf[:-1]))                 # 이갈이 소리는 한 번에 표시 하나 (구간 시작)
        self.gsnd.set_data(x[on], np.full(int(on.sum()), self.snd_lo + 0.1 * (self.snd_hi - self.snd_lo)))
        self.noise.set_data(x[D["noise_flag"]], np.clip(D["wide_db"][D["noise_flag"]] - r, None, top))
        st_t, st_v = D["stages"]
        if self._changed("hyp", len(st_t)) and st_t:
            self.hyp.set_data(X(list(st_t) + [st_t[-1] + C.EPOCH_S]), list(st_v) + [st_v[-1]])
            heavy = True
        in_view = lambda s: D["x0"] - 60 <= s <= D["x1"] + 60                      # noqa: E731
        marks = sorted(set(D["led"]) | set(D["snd"]))
        span_sig = (tuple(marks), tuple(D["apnea"]), tuple((s, round(e / 5)) for s, e in D["pauses"]),
                    round(D["x0"]), round(D["x1"]))
        if self._changed("spans", span_sig):
            heavy = True
            for o in self.fb_lines + self.spans:
                o.remove()
            self.fb_lines = [self.ax[0].axvline(X(m), color="tab:green", lw=1.3, ls=":") for m in marks if in_view(m)][:200]
            self.spans = [self.ax[1].axvspan(X(s), X(e), color="orange", alpha=0.3) for s, e in D["apnea"]
                          if in_view(s) or in_view(e)][:200]
            for s, e in D["pauses"]:
                if in_view(s) or in_view(e):
                    self.spans += [a.axvspan(X(s), X(e), color="gray", alpha=0.25, lw=0) for a in self.ax]
            if self.fb:
                self.fb_led.set_data(X(D["led"]), np.ones(len(D["led"])))
                self.fb_snd.set_data(X(D["snd"]), np.zeros(len(D["snd"])))
        if self.fb:
            last = max(D["led"] + D["snd"], default=None)
            if not D["full"] and last is not None and D["now"] - last < 3:
                self.st3.set_text("피드백 중!")
                self.st3.set_color("tab:red")
            else:
                cnt = " / ".join(c for c, on in ((f"LED {len(D['led'])}회", self.led), (f"소리 {len(D['snd'])}회", self.beep)) if on)
                self.st3.set_text(cnt)
                self.st3.set_color("black")
        # 상태 글자
        if D["full"]:
            self.st0.set_text(f"이갈이 {len(D['grind'])}회")
            self.st0.set_color("black")
            self.st1.set_text(f"코골이 {D['snore_min']:.1f}분")
            self.st1.set_color("black")
            self.pause_txt.set_text("")
        else:
            if D["warn"]:
                self.st0.set_text("경고: 신호 포화 - 전극 접촉 확인")
                self.st0.set_color("tab:red")
            else:
                self.st0.set_text("이갈이 감지!" if D["last_g"] else ("노이즈" if D["last_n"] else "정상"))
                self.st0.set_color("tab:red" if D["last_g"] else ("purple" if D["last_n"] else "black"))
            self.st1.set_text("코골이 중" if D["last_s"] else "정상")
            self.st1.set_color("tab:red" if D["last_s"] else "black")
            self.pause_txt.set_text("일시정지 중 (감지·피드백 멈춤)" if self.paused else "")
        self.elapsed.set_text(f"측정 경과 {hms(D['now'])}")
        self.title.set_text(status)
        stage = STAGE_NAMES.get(st_v[-1], "판정 전") if st_v else "판정 전(30초마다)"
        n_snd = sum(1 for g in D["grind"] if g[2])
        sm = (f"시작 {kst(D['t0']).strftime('%m-%d %H:%M:%S')} (KST)\n"
              f"이갈이 {len(D['grind'])}회 (소리 동반 {n_snd}) | 코골이 {D['snore_min']:.0f}분\n"
              f"무호흡 의심 {len(D['apnea'])}회(비진단) | 노이즈 {len(D['noise'])}건\n"
              f"수면(추정): {stage}")
        if self._changed("sum", sm):
            self.sum.set_text(sm)
            heavy = True
        heavy |= self._table(self.ax_g, "grind", f"이갈이 감지 (총 {len(D['grind'])}회, 최근 {TABLE_ROWS}개)",
                             ["시각", "경과", "길이", "소리", "피드백"],
                             [[kst(D["t0"] + s).strftime("%H:%M:%S"), hms(s), "진행 중" if e is None else f"{e - s:.1f}초",
                               "-" if snd is None else ("O" if snd else "X"),
                               "O" if any(s - 1 <= m <= (e if e is not None else D["now"]) + 2 for m in marks) else "-"]
                              for s, e, snd in D["grind"][-TABLE_ROWS:]])
        heavy |= self._table(self.ax_n, "noise", f"비정상 노이즈 (총 {len(D['noise'])}건, 최근 {TABLE_ROWS}개)",
                             ["시각", "경과(분)", "종류", "최대", "길이"],
                             [[kst(D["t0"] + s).strftime("%H:%M:%S"), f"{s / 60:.1f}", k,
                               (f"{v - D['ref']:.0f} dB" if D["ref"] is not None else f"{v:.0f} dB") if k == "소리" else f"{v:.0f} µV",
                               "진행 중" if e is None else f"{e - s:.1f}초"]
                              for s, e, k, v in D["noise"][-TABLE_ROWS:]])
        if D["full"] or self.follow:
            xl = (X(D["x0"]), X(max(D["x1"], D["x0"] + 1)))
            if xl != self._xlim:
                self._xlim = xl
                self._busy = True
                try:
                    self.ax[0].set_xlim(*xl)
                finally:
                    self._busy = False
                heavy = True
        return heavy

    # --- 실시간 한 프레임 (0.1초마다)
    def frame(self, D, status=""):
        if D is None:
            return
        canvas = self.fig.canvas
        if not self.follow:                                    # 사용자가 보는 중: 1초에 한 번 보통 방식으로
            self._set_animated(False)
            heavy = self.draw(D, status)
            if heavy or time.time() - self._last_full > 1.0:
                self._last_full = time.time()
                canvas.draw_idle()
            return
        self._set_animated(True)
        heavy = self.draw(D, status)
        if heavy or self._bg is None:
            canvas.draw()                                      # 전체 다시 그림 (_on_draw 가 배경 저장 + 데이터 선 그림)
            canvas.blit(self.fig.bbox)
        else:
            canvas.restore_region(self._bg)                    # 배경은 그대로, 데이터 선과 글자만 새로
            for a in self.anim:
                self.fig.draw_artist(a)
            canvas.blit(self.fig.bbox)
        canvas.flush_events()

    def _table(self, ax, key, title, head, rows):
        sig = (title, tuple(map(tuple, rows)))
        if self._tables.get(key, (None,))[0] == sig:
            return False
        old = self._tables.get(key, (None, None))[1]
        if old is not None:
            old.remove()
        ax.set_title(title, fontsize=10, loc="left")
        cells = rows if rows else [["-"] * len(head)]
        tb = ax.table(cellText=cells, colLabels=head, loc="upper center", cellLoc="center")
        tb.auto_set_font_size(False)
        tb.set_fontsize(8.5)
        tb.scale(1, 1.15)
        for (r, _c), cell in tb.get_celld().items():
            cell.set_edgecolor("#bbbbbb")
            if r == 0:
                cell.set_facecolor("#eeeeee")
        self._tables[key] = (sig, tb)
        return True
