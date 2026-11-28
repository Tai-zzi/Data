# 코골티스 (CoGoalTis)

이어버드형 센서로 **이갈이(턱 근전도, EMG)** 와 **코골이(마이크 소리)** 를 감지하고,
측정 데이터를 **실시간 그래프로 보면서 저장**하는 캡스톤디자인 프로젝트입니다. (2026년 2학기)

> **안전 안내**
> 이 저장소의 소프트웨어와 펌웨어는 **사람 몸에 전기 자극을 내보내지 않습니다.** 자극 출력 함수는 일부러 비어 있습니다.
> 전극을 몸에 붙일 때는 USB 아이솔레이터와 노트북 배터리를 씁니다. 자세한 내용은 [docs/SAFETY.md](docs/SAFETY.md).

## 현재 상태 (2026-11-12 기준)

| 영역 | 상태 |
|---|---|
| 하드웨어 | ESP32-S3 + CJMCU-1292(ADS1292R) + INMP441 마이크. 빵판 시제품 |
| ADS1292R 동작 | **확인됨** (ID 0x73, 1000 SPS, 패킷 오류 0까지 확인) |
| ESP32 -> PC 데이터 경로 | **확인됨** (USB 시리얼 921600 baud, CRC 오류 0, 약 1000 Hz) |
| 턱 EMG 반응 | 힘주기 시험에서 휴식 대비 **5.2배** 반응 확인. 그 뒤 실시간 수집에서는 입력 포화로 감지 못함(전극 접촉 확인 필요) |
| 마이크 | 수집 그래프에서 소리에 반응하는 모습 확인. 단독 점검(`check_audio.py`) 결과는 아직 기록 없음 |
| 이갈이 감지 | 실제 이갈이/물기 감지 사례는 수집 기록에 아직 없음 |
| 코골이 감지 | 규칙은 있으나 실제 코골이로 검증 못 함. 오탐을 줄이도록 판정 규칙 수정함 |
| 수면 단계(EEG) | 미구현 (전극 채널이 하나라서 현재 EMG만 사용) |
| 전기 자극 | **구현하지 않음** (안전 검토/승인 전) |
| 정확도(F1) 평가 | 평가 코드는 있음. 실측 정답(라벨) 데이터는 아직 없음 |

자세한 현황은 [docs/STATUS.md](docs/STATUS.md), 시험 기록은 [docs/TEST_LOG.md](docs/TEST_LOG.md)를 보세요.

## 배선도 v2 (현재 설계 + 고칠 부분, 2026-11-21)

색 구분: 🟢 설계됨(그대로 유지) · 🟠 수정(부품/값 교체) · 🔴 추가(새로 꽂을 것) · 🔵 확인 필요(값/핀 확정) · ⚪ 선택

> 아래 도면은 맨 아래 기존 도면(빵판 BB1~3, 핀 연결도, 자극 회로 ③)을 바탕으로 다시 그린 것입니다.
> 도면에 표시가 없던 연결(DAC 입력, R1 기준)은 추정해서 그렸으니 실제 빵판과 다르면 알려 주세요.
> **🔴/🟠 항목을 모두 반영하고 더미 저항 시험을 통과하기 전에는 리드선(J/44·J/48)에 전극을 연결하지 않습니다.**

![핀 연결도 v2](docs/images/wiring_pins_v2.png)

![자극 회로 빵판 v2](docs/images/wiring_stim_v2.png)

### 자극 회로 빵판: 몇 번에 무엇을 꽂는지

| 위치 (열/행) | 부품 | 상태 | 할 일 |
|---|---|---|---|
| F~E / 30~33 (가운데 홈 걸침) | op-amp (1~4번 핀 F행, 8~5번 핀 E행) | 🟠 수정 | TL072 → **LMC6482 또는 MCP6002** (같은 8핀 배치, 자리 그대로). TL072는 5V 단전원·0~3.3V 입력에서 동작 범위 밖 |
| J / 30–36 | Rs 1k (전류 감지) | 🟢 유지 | |
| I / 24–32 | R3 10k | 🟢 유지 | |
| H / 26–31 | R1 10k | 🟢 유지 | |
| G / 30–31 | R2 (1번↔2번 핀 귀환) | 🟠 수정 | **11k** (없으면 10k+1k 직렬). R2/R1 = (R4+Rs)/R3 조건 |
| G / 32–36 | R4 10k | 🟢 유지 | |
| I / 36–40 | Rf | 🔵 확인 | 값 확정 필요. 권장 1k (전극 단락 시 최대 약 2.6 mA) |
| G / 40–44 | 임시 전선 | 🟠 수정 | **무극성 커패시터**로 교체 (직류 차단) |
| H / 44–48 | 100k | 🟢 유지 | 펄스 사이 커패시터 방전 |
| J / 44–48 | 더미 저항 → 나중에 리드선 | 🟢 유지 | 시험은 1k · 4.7k · 10k 차례로 |
| I / 33 ① | ESP32 GND (4번 핀) | 🟢 유지 | |
| H / 33 ② | 100nF | 🟠 수정 | GND–GND라 효과 없음 → **제거** (④가 이미 전원 디커플링) |
| A / 30 ③ | ESP32 5V (8번 핀) | 🟢 유지 | |
| D / 30 ④ | 100nF → GND | 🟢 유지 | |
| C / 33 ⑤ | 10k → GND | 🟢 유지 | |
| B / 26–33 | 10k (분압) | 🟢 유지 | B/26 끝은 비워 둠 |
| I / 48 ⑥ | 전선 → GND | 🟢 유지 | |
| **G / 24** | MCP4725 VOUT → R3 입력 | 🔴 추가 | GPIO14 모니터 선은 그대로 둠 |
| **J / 26** | GND → R1 입력 | 🔴 추가 | 전류 = VOUT × 1.1 mA/V (R2 11k 기준, DAC 1V당 1.1 mA) |
| **A / 31–32** | 전선 (7번↔6번 핀) | 🔴 추가 | 안 쓰는 B채널 안정화 |
| **J / 44 리드선** | 출력 스위치 | 🔴 추가 | 손으로 끊을 수 있는 직렬 스위치 |

### 모듈 연결

| 연결 | 상태 | 비고 |
|---|---|---|
| ESP32 ↔ ADS1292R (GPIO 4·5·6·7·15·16·17, 3V3, GND) | 🟢 유지 | ID 0x73, 1 kSPS 확인됨 |
| ESP32 ↔ INMP441 (GPIO 40·41·39, 3V3, GND, L/R→GND) | 🟢 유지 | |
| ESP32 ↔ MCP4725 VDD·GND, VOUT→GPIO14 | 🟢 유지 | 책상 점검용 모니터 |
| ESP32 ↔ MCP4725 SDA/SCL | 🔵 확인 | 이 표는 GPIO1=SDA, GPIO2=SCL / `firmware/i2c_scan.ino`는 SDA=2, SCL=1 → 실제 배선에 맞춰 통일 |
| ADS1292R IN1P/IN1N → 턱(교근) | 🔵 확인 | ±403 mV 포화 → 전극 접촉 확인 |
| ADS1292R RLDOUT → 귀 뒤 기준전극 | 🔴 추가 | 펌웨어 RLD 설정은 루트 `cogoaltis_fw2`에 이미 있음 |
| ADS1292R IN2P/IN2N → EEG | ⚪ 선택 | 수면 단계용 |

### 펌웨어 / PC

| 항목 | 상태 |
|---|---|
| `cogoaltis_fw2` 센서 패킷 전송 (컴파일 확인, 실측 CRC 오류 0). 루트 폴더 버전이 최신(RLD 포함) | 🟢 |
| `cogoaltis_fw2`에 MCP4725 출력: 짧은 펄스만, 단계별 최대값 고정, PC 생존신호 3초 끊기면 0V, EEPROM 전원투입값 0 저장 | 🔴 추가 |
| `stream.py` `Stimulator.set_level()` 채우기 → `SafetyGate` 경유, `--arm`일 때만 출력 | 🔴 추가 |
| `StimController` 한도(4초·시간당 60회·5단계)를 `SafetyGate`(60초·시간당 20회) 기준으로 / `collect.py`는 자극 꺼 둠 | 🟠 수정 |

## 구성

### 시스템 설계도

```mermaid
flowchart LR
  subgraph BODY["사람 (센서만 닿음)"]
    E1["관자놀이 패치<br/>IN1P"]
    E2["이어클립<br/>IN1N"]
    SND["코골이 소리"]
  end

  subgraph BOARD["빵판: ESP32-S3"]
    ADS["ADS1292R (CJMCU-1292)<br/>1 kSPS · 24bit · 게인 6<br/>SPI: SCK4 MOSI5 MISO6 CS7<br/>DRDY15 START16 PWDN17"]
    MIC["INMP441 마이크<br/>16 kHz I2S<br/>SCK40 WS41 SD39"]
    MCU["ESP32-S3<br/>firmware/cogoaltis_fw2<br/>50 ms마다 패킷 (CRC16)"]
    BIAS["바이어스 저항<br/>1 MΩ x5 직렬 (약 5 MΩ)<br/>IN1P→RLDOUT, IN1N→RLDOUT"]
    DAC["MCP4725 DAC<br/>I2C 0x60 · SDA2 SCL1<br/>VOUT 모니터 → GPIO14"]
    RSER["직렬 저항 1k<br/>(전류 제한)"]
    LED["LED<br/>긴 다리 → 짧은 다리"]
    DUM["더미 저항 1k<br/>위쪽 전압 → GPIO8"]
  end

  ISO["노트북 배터리 전원<br/>(충전기 뽑기)<br/>+ USB 아이솔레이터"]

  subgraph PC["노트북 (배터리 전원) · Python"]
    PKT["packet.py<br/>serial_source.py<br/>패킷 해석 · 유실 보정"]
    STR["stream.py<br/>필터 → 판정"]
    GR["이갈이<br/>근전도 40~450 Hz<br/>기준선 x2.5, 0.8초 이상"]
    SN["코골이<br/>소리 60~400 Hz<br/>2~7초 간격 반복"]
    SL["수면 단계<br/>뇌파 0.5~35 Hz<br/>30초 에폭"]
    GATE["안전 게이트<br/>stim_marker.py<br/>유예 · 60초 간격 · 시간당 20회<br/>포화 · 각성 시 보류"]
    OUT["collect.py<br/>실시간 그래프<br/>events.csv · summary.md<br/>원본 session/"]
  end

  E1 --> ADS
  E2 --> ADS
  ADS -. "RLDOUT" .- BIAS
  SND --> MIC
  ADS -- SPI --> MCU
  MIC -- I2S --> MCU
  MCU -- "USB 시리얼 921600" --> ISO --> PKT
  PKT --> STR
  STR --> GR & SN & SL
  GR --> GATE
  SL --> GATE
  GR & SN & SL --> OUT
  GATE -- "자극 요청 마커 (기록만)" --> OUT
  MCU -- "I2C (firmware/stim_demo)" --> DAC --> RSER --> LED --> DUM
  GATE -- "더미 시연: P 명령" --> MCU

  classDef done fill:#d8f3dc,stroke:#2d6a4f,color:#1b4332
  classDef todo fill:#ffd6d6,stroke:#c92a2a,color:#7d0000
  classDef check fill:#dbe9ff,stroke:#1c7ed6,color:#0b3d91
  class ADS,MCU,PKT,STR,OUT,MIC,DAC done
  class GR,SN,SL,GATE check
  class BIAS,RSER,LED,DUM todo
  class ISO done
```

색 구분: 🟢 동작 확인 · 🔵 코드는 있으나 실측 검증 전 · 🔴 가지고 있는 부품으로 새로 꽂을 것 / 확인할 것

- **추가 부품 없이** 가지고 있는 부품(ESP32-S3, CJMCU-1292, INMP441, MCP4725, 저항 키트 10 Ω~1 MΩ, 100 nF, 빵판)만 씁니다.
- 자극 쪽(DAC → 직렬 저항)은 **더미 저항에만** 연결합니다. 사람 몸으로 가는 선은 없습니다.
- TL072는 5V 단전원·0~3.3V 입력에서 동작 범위를 벗어나므로 이 시연에서는 쓰지 않습니다 (꽂혀 있어도 연결 안 함).
- 기본 실행(`collect.py`)은 자극을 출력하지 않고 "요청 마커"만 기록합니다. 더미 저항 시연(`--dummy-stim`)일 때만 더미 저항에 펄스를 냅니다.

### 더미 저항 시연 배선 (멀티미터 없이, 가진 부품만)

이를 물면 → 이갈이 감지 → 안전 게이트 통과 → ESP32가 펄스 출력 → **LED가 5번 깜빡이고**, ESP32가 더미 저항 전압을 직접 재서 전류(mA)를 화면에 띄웁니다.

**꽂기 전에: USB를 뽑아 전원을 끕니다.**

① 기존 자극 회로(TL072 쪽)는 쓰지 않으니 전원을 끊습니다

| 할 일 | 위치 |
|---|---|
| ESP32 **5V** → 자극 빵판 선을 뽑음 | 자극 빵판 A/30 (그림의 ③) |
| MCP4725 **VOUT** 선이 G/24에 꽂혀 있으면 뽑음 | 자극 빵판 G/24 |

② 자극 빵판 **왼쪽 빈 곳(5~15번 줄, F~J 쪽)** 에 새로 꽂습니다
(이미 뭔가 꽂혀 있으면 다른 빈 줄로 옮겨도 됩니다. **같은 번호 줄의 F~J는 서로 연결**된다는 것만 지키면 됩니다)

```
 줄 번호 →   5        9        11        15
 J열     [VOUT선]          [GPIO8선]  [GND선 → − 레일]
 I열      ●──1k──●          ●──더미 1k──●
 H열               ●─LED─●
                 (긴 다리) (짧은 다리)
 F열    [GPIO14선]
```

| 부품 / 선 | 한쪽 끝 | 다른 쪽 끝 | 비고 |
|---|---|---|---|
| 선: MCP4725 **VOUT** | MCP4725 모듈 VOUT 핀 | **J/5** | |
| 선: ESP32 **GPIO14** | ESP32 14번 핀 | **F/5** | DAC 전압 모니터 (이미 VOUT에 꽂혀 있으면 그대로 둬도 됨) |
| 저항 **1k** (갈색-검정-빨강) | **I/5** | **I/9** | 전류 제한 |
| **LED** | 긴 다리(+) **H/9** | 짧은 다리(−, 테두리가 평평한 쪽) **H/11** | 방향이 반대면 안 켜짐. 빨간 LED가 가장 잘 켜짐 |
| 저항 **1k** = 더미 저항 | **I/11** | **I/15** | 사람 몸 대신 |
| 선: ESP32 **GPIO8** | ESP32 8번 핀 | **J/11** | 더미 저항 위쪽 전압 측정 (멀티미터 대신) |
| 선: **GND** | **J/15** | 빵판 **− 레일**(ESP32 GND와 같은 레일) | |

- MCP4725: VDD → **3V3**, GND → GND, SDA → **GPIO2**, SCL → **GPIO1** (11/21 측정값, 펌웨어가 자동으로 찾음)
- 전류 = (DAC 전압 − LED 약 1.8 V) ÷ (1k + 1k). 1단계 2.0 V ≈ 0.1 mA, 5단계 3.2 V ≈ 0.7 mA. **LED를 잘 보려면 5단계**
- 펄스: 100 ms 켜짐 / 100 ms 꺼짐 × 5번 = 1초. 펌웨어가 최소 10초 간격, 시간당 20회, 생존신호 3초 끊기면 0V를 직접 지킴

③ 실행 순서

1. Arduino IDE에서 `firmware/stim_demo` 업로드 (보드 ESP32S3 Dev Module, USB CDC On Boot = Disabled, UART 포트). **업로드할 때 전극은 몸에서 뗌**
2. 코드 먼저 시험(장치 없이): `python collect.py --fake --minutes 3 --mark-warmup 0.5 --dummy-stim 5`
3. 노트북 충전기 뽑기 → PC → **USB 아이솔레이터** → ESP32. 전극은 **ADS1292R(3.5mm 잭) 쪽에만** 붙임
4. `python collect.py COM4 --dummy-stim 5 --mark-warmup 0.5 --dummy-ohm 1000` → `YES` 입력
5. 처음 10초 가만히 → 30초 뒤 이를 2~3초 꽉 물기 → **LED 5번 깜빡임** + 화면에 `더미 저항 펄스 출력(보드 확인) ... 약 0.xx mA`
6. 다음 펄스는 **60초 뒤**부터 (안전 게이트 최소 간격). 창을 닫으면 출력 0 + 저장

- 화면에 `펄스 보류: 신호 품질 불량(클리핑/포화)`가 나오면 턱 EMG 입력이 포화된 것입니다(전극 접촉 확인). 이때는 펄스가 나가지 않는 것이 정상입니다.

## 측정 v3: 전극 한 쌍 + 자극 요청 마커 (2026-11-21)

- 전극 2개(이어클립 = IN1N, 관자놀이 패치 = IN1P) 한 채널로 **이갈이(근전도 40~450 Hz)와 수면 상태(뇌파 0.5~35 Hz)** 를 같이 판정 (`config.py` `CH_EEG = CH_EMG = 0`)
- 이를 가는 30초 에폭은 근전도가 베타를 덮으므로 저주파(0.5~15 Hz)만으로 판정(REM 제외)
- 이갈이가 확정되면 안전 조건(시작 유예, 60초 간격, 시간당 20회, 신호 포화, 각성)을 검사해 **자극 요청 마커만 기록** (`stim_marker.py`, `stim_requests.csv`). **실제 자극 출력 없음**
- 바이어스 저항 4.7~10 MΩ를 IN1P→RLDOUT, IN1N→RLDOUT에 달아야 입력 포화가 풀림
- 실행: `python collect.py COM3 --mark-warmup 0.5` (시연용 유예 단축) / 가짜 데이터: `python collect.py --fake --minutes 8 --mark-warmup 0.5`
- 가짜 데이터 시험: 이갈이 5/5 감지, 근전도 없는 에폭의 수면 단계 정답 일치 100%. 실제 사람 데이터로는 미검증

### 시험 기록 (2026-11-21)

| 시험 | 조건 | 결과 |
|---|---|---|
| 패킷 자가시험 (`packet.py`) | 쓰레기 바이트·손상·유실 삽입 | PASS (198/198, 손상 1·유실 검출) |
| 감지 정확도 (`run_demo.py`) | 합성 10분 | 이갈이 F1 1.00, 코골이 F1 1.00 (이벤트 단위) |
| 실시간 수집 (`collect.py --fake`) | 가짜 ESP32 8분 | 9600패킷, 유실 0, CRC 오류 0 |
| 한 채널 공유: 근전도 대역 20 Hz 하한 | 가짜 8분 | 이갈이 5회 중 1회만 감지 (뇌파 베타가 기준선을 올림) → 하한 40 Hz로 수정 |
| 한 채널 공유: 근전도 대역 40~450 Hz | 가짜 8분 / 20분 | 이갈이 5/5, 14/14 |
| 수면 단계 (한 채널, 근전도 섞인 에폭 저주파 판정) | 가짜 20분, 40에폭 | 정답 일치 40/40 (근전도 섞인 에폭 12/12) |
| 자극 요청 마커 | 가짜 8분, 유예 0.5분 | 마커 2, 보류 3 (각성 2, 최소 간격 1) → 저주파 판정 수정 후 각성 오판 해소 |
| 펌웨어 컴파일 (ESP32-S3, 코어 3.3.12) | `cogoaltis_fw2`(두 폴더), `i2c_scan`, `stim_bench` | 모두 성공 |
| MCP4725 (`stim_bench`, 실제 보드) | 출력 지령 1~5단계, DAC 출력은 GPIO14로 측정 | I2C 주소 0x60, **SDA=GPIO2, SCL=GPIO1** (핀 연결도와 반대), EEPROM 전원투입값 0, 대기 0~4 mV, 단계별 DAC 전압 기대값 대비 ±10% 이내, 3초 후 자동 0 |
| 리드선 실제 전류 | GPIO8/9 측정선 필요 | **미측정** |
| 센서 스트림 (`check_stream.py`, 실제 보드) | `cogoaltis_fw2`, 보드 **USB 포트**(CDC On Boot=Enabled) | CRC 오류 0, 그러나 순번 유실 44 / 약 101 Hz → **UART 포트 + CDC Disabled**(원래 검증된 방식)로 측정할 것 |

모든 가짜 데이터 결과는 코드 동작 확인용이며 수면 중 실제 정확도를 뜻하지 않는다.

## 빠른 시작

```
pip install numpy scipy matplotlib pyserial
pip install koreanize-matplotlib      # 선택: 그래프 한글 글꼴

python collect.py --fake --minutes 8  # 장치 없이 가짜 데이터로 시험 (결과는 collections/ 에 저장)
python collect.py COM4                # 실제 장치: 실시간 그래프 + 저장 (창을 닫으면 종료)
python collect.py COM4 --no-gui       # 창 없이 저장만 (밤샘 측정용)
```

- 펌웨어: Arduino IDE에서 `firmware/cogoaltis_fw2`를 업로드합니다.
  보드 `ESP32S3 Dev Module`, USB CDC On Boot = Disabled, 케이블은 보드에 "UART"라고 인쇄된 포트에 꽂습니다.
- COM 번호는 바뀔 수 있습니다. `python serial_source.py --list`로 확인하세요. Serial Monitor는 닫고 실행합니다.
- 시작 후 처음 10초는 조용히 있어야 합니다(평소 잡음을 배우는 시간).
- 명령 프롬프트 도우미: `fw.bat` (`fw help`). 보드에 올리거나 전극을 쓰는 명령은 YES 확인을 먼저 합니다.

## 폴더 구조

| 경로 | 내용 |
|---|---|
| `collect.py` | **실시간 수집기**: 3단 그래프, 이벤트/요약/원본 저장 |
| `stream.py`, `config.py` | 실시간 신호처리·판정(이갈이, 코골이)과 모든 설정값 |
| `packet.py`, `serial_source.py`, `session_logger.py` | 장치 패킷 형식, 시리얼 입력, 원본 저장 |
| `check_stream.py`, `check_audio.py`, `emg_clench_test.py`, `report_test.py`, `view_session.py` | 점검·시험·다시 보기 도구 |
| `dashboard.py`, `run_demo.py`, `fake_device.py`, `mock_source.py`, `synth.py`, `detect.py`, `evaluate.py`, `dataio.py` | 가짜 데이터 데모, 오프라인 분석, 평가 |
| `firmware/` | Arduino 스케치. 본 펌웨어 `cogoaltis_fw2`, 나머지는 점검·진단용 |
| `docs/` | 현황, 하드웨어, 시험 기록, 안전, 문제 해결 |
| `fw.bat`, `CLAUDE.md` | 명령 프롬프트 도우미, Claude Code용 프로젝트 메모 |

## 문서

- [현황 브리핑](docs/STATUS.md) · [하드웨어 배선](docs/HARDWARE.md) · [시험 기록](docs/TEST_LOG.md)
- [안전 원칙](docs/SAFETY.md) · [문제 해결 모음](docs/TROUBLESHOOTING.md)

## 한계

- 이 프로젝트는 **연구용 비의료 시제품**이며 의료 진단이나 치료 효과를 주장하지 않습니다.
- 무호흡 의심 구간은 코골이 뒤 10~60초 무음 뒤 재개를 표시하는 단순 규칙이며 **진단이 아닙니다.**
- 감지 기준은 기본값이고 실제 데이터로 아직 튜닝하지 않았습니다.
<img width="1912" height="996" alt="제목 없음" src="https://github.com/user-attachments/assets/69814a17-d4f9-4119-8975-332b7f6b523e" />
<img width="4640" height="2564" alt="설계도" src="https://github.com/user-attachments/assets/2fbabb46-4c2e-477a-ad14-9c251670f3e2" />
<img width="1200" height="896" alt="Gemini_Generated_Image_1xnz5y1xnz5y1xnz" src="https://github.com/user-attachments/assets/8d30d883-b36d-48e0-993e-48a6eca69525" />

- 
