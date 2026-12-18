"""소리 피드백: 이갈이가 감지되면 노트북 스피커로 짧은 소리를 낸다 (몸에 전기 자극 없음).

- 전기 자극 대신 쓰는 '비전기' 피드백. 이갈이 연구에서 쓰이는 방법 중 하나.
- Windows는 winsound.Beep(주파수, 길이)로 즉시 소리. 다른 OS나 실패 시 터미널 벨(\\a)로 대체.
- 소리는 별도 스레드에서 내서 측정 루프를 막지 않는다.
"""
import sys
import threading


class Beeper:
    def __init__(self, freq_hz=1000, dur_ms=250, enabled=True):
        self.freq, self.dur, self.enabled = int(freq_hz), int(dur_ms), enabled
        self._winsound = None
        if sys.platform.startswith("win"):
            try:
                import winsound
                self._winsound = winsound
            except ImportError:
                self._winsound = None

    def _play(self):
        try:
            if self._winsound is not None:
                self._winsound.Beep(self.freq, self.dur)
            else:
                sys.stdout.write("\a")
                sys.stdout.flush()
        except (RuntimeError, OSError, ValueError):
            pass

    def beep(self):
        """한 번 소리 (논블로킹). 반환: 소리를 냈으면 True."""
        if not self.enabled:
            return False
        threading.Thread(target=self._play, daemon=True).start()
        return True


if __name__ == "__main__":
    print("소리 시험: 1초 간격으로 3번 울립니다.")
    import time
    b = Beeper()
    for i in range(3):
        print(f"  {i + 1}번")
        b.beep()
        time.sleep(1.0)
    print("끝. 소리가 안 들리면 노트북 볼륨/음소거를 확인하세요.")
