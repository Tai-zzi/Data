"""빵판 피드백 점검 (firmware/cogoaltis_fw3): LED(전기 자극 표현) + 노트북 소리(청각 자극 표현)를 이갈이 없이 직접 시험한다.
사용:  python feedback_test.py COM4            (3초 간격으로 3번: LED 5번 깜빡임 + 삐 소리)
       python feedback_test.py COM4 --n 5 --no-beep
       python feedback_test.py --fake          (장치 없이 코드만 시험)
확인하는 것:
  1) 보드가 fw3 인지 (V -> '#INFO COGOALTIS-FW3')
  2) 데이터 패킷이 계속 들어오는지 (CRC 오류 수)
  3) L 명령마다 보드가 '#LED BLINK' 로 답하는지  -> 눈으로 LED가 5번 깜빡이는지 보세요
몸에 전기 자극 없음. 전극은 붙이지 않아도 됩니다."""
import os as _os, sys as _sys  # software/ 폴더의 공통 모듈(config, stream 등)을 불러오기 위한 경로 설정
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import argparse
import time

import config as C
from packet import PacketParser


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("port", nargs="?")
    ap.add_argument("--baud", type=int, default=C.SERIAL_BAUD)
    ap.add_argument("--n", type=int, default=3, help="시험 횟수")
    ap.add_argument("--gap", type=float, default=3.0, help="시험 사이 간격(초)")
    ap.add_argument("--no-beep", action="store_true")
    ap.add_argument("--fake", action="store_true")
    args = ap.parse_args()
    if not args.fake and not args.port:
        raise SystemExit(__doc__)
    if args.fake:
        from fake_device import FakeLink
        link = FakeLink(minutes=2, seed=1, speed=1.0, with_audio=True)
    else:
        from serial_source import SerialLink
        link = SerialLink(args.port, args.baud)
    from beeper import Beeper
    beeper = Beeper(enabled=not args.no_beep)
    parser = PacketParser()
    packets, info, blinks = 0, None, []

    def pump(sec):
        nonlocal packets, info
        end = time.time() + sec
        while time.time() < end:
            packets += len(parser.feed(link.read_bytes()))
            for line in parser.lines:
                print(f"  [보드] {line}")
                if line.startswith("#INFO"):
                    info = line
                elif line.startswith("#LED BLINK"):
                    blinks.append(line)
            parser.lines.clear()
            time.sleep(0.01)

    print("1) 보드 확인 (최대 10초, 포트를 열 때 보드가 재부팅될 수 있음) ...")
    pump(1.0)
    for _ in range(6):
        if info:
            break
        link.write("V")
        pump(1.5)
    print(f"   -> {'OK: ' + info if info else '응답 없음: firmware/cogoaltis_fw3 가 올라가 있는지, 포트가 맞는지 확인'}")
    print(f"   데이터 패킷 {packets}개, CRC 오류 {parser.bad_crc}")

    print(f"2) LED + 소리 {args.n}번 (LED가 1초 동안 5번 깜빡이는지 눈으로 보세요)")
    for i in range(args.n):
        print(f"   {i + 1}번째: L 보냄 + 삐")
        link.write("L")
        beeper.beep()
        pump(args.gap)

    p0 = packets
    pump(1.0)
    stream_ok = packets > p0 or args.fake
    ok = bool(info) and len(blinks) == args.n and stream_ok
    print("\n=== 결과 ===")
    print(f"보드 fw3 응답: {'OK' if info else '없음'} | LED 응답 {len(blinks)}/{args.n} | "
          f"패킷 {packets}개, CRC 오류 {parser.bad_crc} | 데이터 계속 들어옴: {'예' if stream_ok else '아니오'}")
    print("-> PASS (보드 쪽 응답 정상. LED가 실제로 깜빡였는지는 눈으로 확인한 결과를 따르세요)" if ok else "-> FAIL")
    if blinks and not args.fake:
        print("   보드는 답했는데 LED가 안 깜빡였다면: LED 방향(긴 다리 = +, H/56), 330Ω(G/52-G/56), "
              "GPIO10 선(BB1 H/7 -> BB2 F/52), LED GND(I/58 -> - 레일), BB2 - 레일 잇기(29행<->34행)를 확인하세요.")
    link.close()


if __name__ == "__main__":
    main()
