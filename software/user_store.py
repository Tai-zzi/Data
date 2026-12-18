"""사용자별 데이터 저장소 (이 노트북 안의 SQLite 파일, 인터넷/서버 없음).

- 측정을 시작할 때 사용자 이름을 입력하면, 그 사람의 예전 측정에서 배운 값(사용자 프로필)을 불러온다.
- 측정이 끝나거나(사용자가 '예'를 누르면) CSV를 넣으면, 그 측정의 통계를 프로필에 '섞어서' 더한다 (덮어쓰지 않음).
  처음 몇 번은 평균에 가깝게, 측정이 쌓이면 최근 측정 비중이 일정(LEARN_MIN_RATE)하게 남도록 섞는다.
- 프로필로 하는 일 (사용자 맞춤):
  1) 그래프 세로축: 그 사람의 평소 소리 ~ 코골이 크기(dB), 턱 EMG 크기에 맞춤. 범위 밖으로 나가는 큰 값은 노이즈로 보이게
  2) 감지 시작 기준선: 측정 첫 10초(조용히 있어야 하는 시간)에 말하거나 움직여도, 그 사람의 평소 값으로 바로 시작
- 같은 측정(시작 시각이 같은 것)은 두 번 더하지 않는다.
- 파일 위치: data/cogoaltis_users.db  (개인 데이터: 저장소(GitHub)에 올리지 않음, .gitignore)

정직한 한계: '학습'은 측정 통계를 누적하는 방식이다. 정답 라벨 없이 감지 결과로 배우므로, 감지가 틀리면 그 경향도 같이 배운다.
"""
import json
import os
import sqlite3
import time

import numpy as np

import config as C

DB_PATH = os.environ.get("COGOALTIS_DB") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "cogoaltis_users.db")  # 저장소 맨 위 data/ (git에 안 올라감)
LEARN_MIN_RATE = 0.25          # 측정이 많이 쌓여도 새 측정이 최소 이만큼은 반영됨
MIN_SESSION_MIN = 3.0          # 이보다 짧은 측정은 프로필에 넣지 않음 (분)

KEYS = {                                   # 프로필 항목: 설명
    "quiet_db": "평소(조용할 때) 소리 크기 dB",
    "snore_db_p50": "코골이 소리 크기 중앙값 dB",
    "snore_db_p95": "코골이 소리 큰 쪽(95%) dB",
    "emg_rest_uv": "턱 EMG 평소 크기 uV",
    "emg_grind_uv": "이갈이 때 턱 EMG 크기(90%) uV",
    "grind_per_h": "시간당 이갈이 횟수",
    "snore_pct": "코골이 시간 비율 %",
    "noise_per_h": "시간당 비정상 노이즈 건수",
}


def _connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, created TEXT, profile TEXT, n_sessions INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY AUTOINCREMENT, user TEXT, start_unix REAL, start_kst TEXT,
            minutes REAL, folder TEXT, source TEXT, added TEXT, stats TEXT, UNIQUE(user, start_unix));
    """)
    return db


def clean_name(name):
    name = " ".join(str(name).split())
    if not name or len(name) > 30 or any(c in name for c in '\\/:*?"<>|'):
        raise ValueError("이름은 1~30자, \\ / : * ? \" < > | 는 쓸 수 없습니다.")
    return name


def get_user(name):
    """반환: (프로필 dict, 지금까지 반영된 측정 수). 처음 보는 이름이면 새로 만든다."""
    name = clean_name(name)
    with _connect() as db:
        r = db.execute("SELECT profile, n_sessions FROM users WHERE name=?", (name,)).fetchone()
        if r is None:
            db.execute("INSERT INTO users(name, created, profile, n_sessions) VALUES(?,?,?,0)",
                       (name, time.strftime("%Y-%m-%d %H:%M:%S"), "{}"))
            return {}, 0
        return json.loads(r[0] or "{}"), int(r[1])


def list_users():
    with _connect() as db:
        return db.execute("SELECT name, n_sessions FROM users ORDER BY name").fetchall()


def sessions(name):
    with _connect() as db:
        return db.execute("SELECT start_kst, minutes, source, folder FROM sessions WHERE user=? ORDER BY start_unix",
                          (clean_name(name),)).fetchall()


def stats_from_source(src):
    """viz.CsvSource(timeline.csv) 하나에서 프로필용 통계를 뽑는다. 일시정지·노이즈 구간은 뺀다."""
    n = src.n
    if n < 2:
        return None
    t = np.arange(n) * src.dt
    keep = np.ones(n, bool)
    for s, e in getattr(src, "pauses", lambda: [])():
        keep &= ~((t >= s) & (t < e))
    a = {k: np.asarray(src.arr(k, 0, n)) for k in ("aud_db", "snore_flag", "noise_flag", "emg_peak", "emg_flag", "emg_art")}
    ok_s = keep & ~a["noise_flag"] & np.isfinite(a["aud_db"])
    ok_e = keep & ~a["emg_art"] & np.isfinite(a["emg_peak"])
    minutes = keep.sum() * src.dt / 60
    if minutes < MIN_SESSION_MIN or ok_s.sum() < 100:
        return None
    hours = minutes / 60
    snore_db = a["aud_db"][ok_s & a["snore_flag"]]
    rest = np.abs(a["emg_peak"][ok_e & ~a["emg_flag"]])
    grind = np.abs(a["emg_peak"][ok_e & a["emg_flag"]])
    noise_n = sum(1 for s, *_ in src.noise_rows() if keep[min(n - 1, int(s / src.dt))])
    grind_n = sum(1 for s, *_ in src.grind_rows() if keep[min(n - 1, int(s / src.dt))])
    out = dict(quiet_db=float(np.percentile(a["aud_db"][ok_s], 20)),
               emg_rest_uv=float(np.median(rest)) if len(rest) > 50 else None,
               emg_grind_uv=float(np.percentile(grind, 90)) if len(grind) > 20 else None,
               snore_db_p50=float(np.median(snore_db)) if len(snore_db) > 40 else None,
               snore_db_p95=float(np.percentile(snore_db, 95)) if len(snore_db) > 40 else None,
               grind_per_h=grind_n / hours, snore_pct=100 * float((a["snore_flag"] & keep).sum()) / max(1, keep.sum()),
               noise_per_h=noise_n / hours)
    return out, minutes


def add_session(name, src, folder, source):
    """측정 하나를 사용자 프로필에 섞어 넣는다. 반환: (성공?, 안내 글)."""
    name = clean_name(name)
    got = stats_from_source(src)
    if got is None:
        return False, f"측정이 너무 짧거나({MIN_SESSION_MIN:.0f}분 미만) 쓸 데이터가 없어 반영하지 않았습니다."
    st, minutes = got
    prof, n = get_user(name)
    with _connect() as db:
        try:
            db.execute("INSERT INTO sessions(user, start_unix, start_kst, minutes, folder, source, added, stats) "
                       "VALUES(?,?,?,?,?,?,?,?)",
                       (name, round(src.t0 / 60) * 60.0,          # 분 단위: 같은 측정의 실시간 기록과 CSV 다시 분석을 같은 것으로 봄
                        time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(src.t0)),
                        round(minutes, 1), os.path.abspath(folder), source, time.strftime("%Y-%m-%d %H:%M:%S"),
                        json.dumps(st, ensure_ascii=False)))
        except sqlite3.IntegrityError:
            return False, "이 측정(같은 시작 시각)은 이미 반영되어 있어 다시 더하지 않았습니다."
        rate = max(LEARN_MIN_RATE, 1.0 / (n + 1))
        new = dict(prof)
        for k, v in st.items():
            if v is None or not np.isfinite(v):
                continue
            old = prof.get(k)
            new[k] = v if old is None else (1 - rate) * old + rate * v
        db.execute("UPDATE users SET profile=?, n_sessions=? WHERE name=?", (json.dumps(new, ensure_ascii=False), n + 1, name))
    return True, f"'{name}' 데이터에 반영했습니다 (총 {n + 1}회 측정 반영, 이번 측정 비중 {rate:.0%})."


def describe(profile):
    txt = "\n".join(f"  - {KEYS[k]}: {profile[k]:.1f}" for k in KEYS if profile.get(k) is not None) or "  (아직 반영된 측정 없음)"
    cal = profile.get("calib")
    txt += (f"\n  - 보정: {cal.get('보정시각', '?')} (이갈이 소리 {'끔' if cal.get('gsnd_off') else '켬'}, "
            f"코골이 기준 x{cal.get('snore_ratio', C.SNORE_PULSE_RATIO):.2f})" if cal else "\n  - 보정: 안 함 (python calibrate.py COM4 --user 이름)")
    return txt


def plot_limits(profile):
    """프로필에 맞춘 그래프 세로축: (0, 소리 위 dB, 턱 EMG +-uV). 소리는 '조용할 때 = 0 dB' 기준. 프로필이 없으면 기본값."""
    hi = C.SOUND_REL_TOP_DB
    emg = C.EMG_YLIM_UV
    cal = profile.get("calib") or {}
    q = cal.get("quiet_db", profile.get("quiet_db"))
    top = max([v for v in (profile.get("snore_db_p95"), cal.get("snore_db")) if v is not None], default=None)
    if q is not None and top is not None:    # 코골이 큰 쪽 + 여유. 그 위(소음)는 그래프 밖으로 나가 노이즈로 보이게
        hi = float(np.clip(top - q + 15, 25, 80))
    g = max([v for v in (profile.get("emg_grind_uv"), cal.get("emg_clench_uv")) if v is not None], default=None)
    r = cal.get("emg_rest_uv", profile.get("emg_rest_uv"))
    if g is not None or r is not None:
        emg = float(np.clip(max(2.0 * (g or 0), 6.0 * (r or 0)), 300, C.EMG_YLIM_UV))
    return 0.0, hi, emg


def set_calib(name, calib):
    """calibrate.py 결과를 프로필에 저장 (보정은 할 때마다 새 값으로 바꾼다: 같은 사람이라도 전극/마이크 위치가 바뀌므로)."""
    name = clean_name(name)
    prof, n = get_user(name)
    prof["calib"] = dict(calib, 보정시각=time.strftime("%Y-%m-%d %H:%M:%S"))
    with _connect() as db:
        db.execute("UPDATE users SET profile=? WHERE name=?", (json.dumps(prof, ensure_ascii=False), name))


def seed_levels(profile):
    """감지 시작 기준선 (선형 값). 없으면 None."""
    cal = profile.get("calib") or {}
    q, r = cal.get("quiet_db", profile.get("quiet_db")), cal.get("emg_rest_uv", profile.get("emg_rest_uv"))
    return dict(aud=None if q is None else 10 ** ((q - C.DB_OFFSET) / 20),
                emg=None if r is None else r / 3.0)     # |피크| 중앙값 -> 포락선(RMS) 대략값


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        p, n = get_user(sys.argv[1])
        print(f"사용자 '{sys.argv[1]}': 반영된 측정 {n}회")
        print(describe(p))
        lo, hi, e = plot_limits(p)
        print(f"  그래프: 소리 {lo:.0f}~{hi:.0f} dB, 턱 EMG +-{e:.0f} uV")
        for r in sessions(sys.argv[1]):
            print(f"  {r[0]}  {r[1]:.0f}분  ({r[2]})  {r[3]}")
    else:
        print("사용자 목록:", list_users() or "(없음)")
        print("자세히: python user_store.py <이름>")
