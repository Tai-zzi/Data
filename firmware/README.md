# firmware: ESP32-S3 Arduino 스케치

Arduino IDE 설정: 보드 `ESP32S3 Dev Module`, USB CDC On Boot = **Disabled**, 케이블은 보드에 **"UART"** 라고 인쇄된 포트. 업로드할 때는 전극을 몸에서 떼고 Serial Monitor를 닫습니다.

| 스케치 | 용도 |
|---|---|
| **`cogoaltis_fw3/`** | **본 펌웨어.** ADS1292R(1000 SPS, RLD 기준전극) + INMP441(16 kHz)을 읽어 CRC 패킷으로 PC에 전송(921,600 baud). PC 명령으로 LED 피드백(GPIO10). ADS 감시·자동 재시작. 전기 자극 출력 없음 |
| `stim_demo/` | 자극 출력 시연: 센서 전송 + MCP4725 DAC 펄스. **더미 저항 전용** (`collect.py --dummy-stim`) |
| `tools/ads_live2/` | ADS1292R가 살아 있는지 DRDY 횟수로 확인 (약 500회/초면 정상) |
| `tools/ads_pin_probe/` | ADS1292R가 어느 핀에 연결됐는지 ID 레지스터로 찾기 (정상 ID 0x73) |
| `tools/mic_check/`, `tools/mic_meter/` | INMP441 마이크 배선 확인, 소리 크기 막대 |
| `tools/i2c_scan/` | MCP4725(DAC) I²C 주소와 현재 출력값 읽기 (읽기 전용) |
| `tools/stim_bench/` | 자극 회로 더미 저항 전류 시험 (`software/tools/stim_bench.py`와 짝) |

패킷 형식은 `cogoaltis_fw3/protocol.h`와 `software/packet.py`가 같은 약속을 씁니다. 예전 펌웨어와 진단 스케치는 `archive/firmware_old/`에 있습니다.
