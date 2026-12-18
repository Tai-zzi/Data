# 코골티스 (CoGoalTis)
### 이어버드형 뇌파·근전도 센싱 기반 이갈이·코골이 감지 및 사용자 맞춤 피드백 시스템

- **University** : 경희대학교 소프트웨어융합대학
- **Class** : 캡스톤디자인 (2026년 2학기)
- **Team** : 코골티스 — 박시영(대표), 김시헌, 이민규
- **Advisor** : 소프트웨어융합학과 박제만 교수님
- **Mentor** : 전용진 멘토님

<p align="center">
  <img width="360" alt="코골티스 빵판 시제품 1" src="https://github.com/user-attachments/assets/b6356b9b-274c-4895-aaba-7eb59c4e4948" />
  <img width="360" alt="코골티스 빵판 시제품 2" src="https://github.com/user-attachments/assets/e70fb8bb-408c-48f2-b544-424938a31091" />
</p>

> ⚠️ **연구용 비의료 시제품**입니다. 의료 진단이나 치료 효과를 주장하지 않습니다.
> 이 저장소의 프로그램은 **사람 몸에 전기 자극을 내보내지 않습니다.** 감지되면 LED(전기 자극을 표현)와 노트북 소리로만 피드백합니다. 자세한 내용은 [안전 및 한계](#-안전-및-한계)를 보세요.

---

## 📌 프로젝트 소개

수면 중 이갈이는 치아 마모, 저작근(교근) 비대, 얼굴 비대칭을 만들고, 코골이는 수면의 질을 떨어뜨립니다.
지금의 대처법(보톡스, 양압기)은 주기적인 시술이나 불편한 착용이 필요하고, 증상을 잠시 누를 뿐 **행동 자체를 멈추게 하지는 못합니다.**

코골티스는 **귀 주변 전극(뇌파·근전도)과 마이크**로 잠자는 동안 이갈이와 코골이를 **실시간으로 감지**하고,
감지되는 순간 **수면을 깨우지 않을 만큼 약한 피드백**을 주어 행동을 멈추게 하며,
밤마다 쌓인 기록으로 **사용자에게 맞는 감지 기준을 스스로 찾아가는** 시스템입니다.

## ✨ 주요 기능

| 기능 | 하는 일 |
|---|---|
| **이갈이 실시간 감지** | 턱 근전도(EMG, 40~450 Hz)의 크기가 평소의 2.5배 이상으로 0.8초 넘게 이어지면 이갈이로 판정. 움직임·전극 흔들림 같은 큰 노이즈는 자동으로 제외 |
| **코골이 감지 + 무호흡 의심 구간** | 마이크 소리가 2~7초 간격으로 3번 이상 반복되면 코골이로 판정. 코골이 뒤 10~60초 동안 소리가 끊겼다 다시 시작되면 "무호흡 의심 구간"으로 표시(진단 아님) |
| **수면 상태 추정** | 이어클립 뇌파를 30초마다 대역 파워(델타·세타·알파·베타)로 나눠 각성 / REM / 얕은 수면 / 깊은 수면을 추정 |
| **피드백 + 안전 게이트** | 이갈이가 확정되면 시작 유예(20분), 최소 간격(60초), 시간당·밤당 최대 횟수, 신호 포화, 각성 여부를 검사한 뒤 통과할 때만 **LED + 노트북 소리** 피드백. 모든 판단과 이유를 기록 |
| **사용자 맞춤 보정** | 2분 30초 보정(조용히 / 숨쉬기 / 이 갈기 / 꽉 물기)으로 그 사람의 기준을 학습하고, 측정이 쌓일수록 사용자 프로필을 갱신해 그래프 범위와 감지 기준을 맞춤 |
| **실시간 화면 + 기록 + 리포트** | 턱 EMG · 소리 · 수면 상태 · 피드백 4단 그래프를 한국 시간 기준으로 보여 주고, 끝나면 요약 리포트(summary.md), 이벤트 표(CSV), 전체 그래프, 원본 신호를 자동 저장. 저장한 CSV로 그래프를 다시 그릴 수 있음 |
| **AI 코골이 분류 모델** | 규칙 기반 / 랜덤포레스트 / CNN 세 가지 모델로 1초 단위 소리를 코골이와 잡음으로 분류 (Kaggle 공개 데이터 F1 0.90) |
| **장치 없이 시험** | 가짜 ESP32(합성 신호)로 수집·감지·피드백 전 과정을 실행해 볼 수 있음 |

## 🛠 시스템 구성

```mermaid
flowchart TB
    subgraph Device["착용 장치 (빵판 시제품)"]
        E["이어클립·패치 전극<br/>(뇌파 + 턱 근전도)"] --> AFE["CJMCU-1292<br/>ADS1292R AFE"]
        M["INMP441<br/>I²S 마이크"] --> MCU
        AFE -->|SPI, 1000 Hz| MCU["ESP32-S3<br/>펌웨어 cogoaltis_fw3"]
        MCU --> LED["LED<br/>(피드백 표시)"]
    end
    MCU -->|"USB 시리얼 921,600 baud<br/>CRC 패킷 (USB 아이솔레이터 경유)"| PC
    subgraph PC["PC 프로그램 (Python)"]
        P1["신호처리<br/>필터·포락선·기준선"] --> P2["판정<br/>이갈이 / 코골이 / 수면 상태"]
        P2 --> P3["안전 게이트"]
        P3 --> P4["피드백<br/>LED 명령 + 노트북 소리"]
        P2 --> P5["실시간 그래프 · 리포트 · 원본 저장<br/>사용자 프로필(SQLite)"]
    end
```

| 구분 | 부품 / 기술 |
|---|---|
| 생체신호 측정 | CJMCU-1292 (TI ADS1292R 2채널 생체신호 AFE), Ag/AgCl 이어클립 전극, 스냅 리드선 패치 |
| 소리 측정 | INMP441 I²S 디지털 마이크 (16 kHz) |
| 제어·통신 | ESP32-S3-DevKitC-1 (Arduino), 바이너리 패킷 + CRC16, 1000 Hz |
| 안전 | ADUM3160 USB 아이솔레이터 (PC 전원과 몸에 닿는 전극 분리), 노트북 배터리 구동 |
| 자극 회로(시험용) | MCP4725 DAC + 연산증폭기 전류원 — **더미 저항으로만** 출력 검증 |
| PC 소프트웨어 | Python, NumPy, SciPy, Matplotlib, pySerial, SQLite |
| AI 모델 | scikit-learn(랜덤포레스트), PyTorch(CNN) |

배선과 빵판 배치는 [hardware/README.md](hardware/README.md)에 칸 단위로 정리돼 있습니다.

## 📊 결과

### 1. 실제 수면 측정 (팀원 착용, 2026-12-12, 4시간 40분)

![실제 수면 측정 그래프](results/20261212/20261212_192316/graph_from_csv.png)

| 항목 | 결과 |
|---|---|
| 데이터 전송 | 패킷 335,199개, **CRC 오류 0 · 유실 0**, 실제 샘플링 999.93 Hz, 4시간 40분 동안 멈춤 없음 |
| 이갈이 | 7회 감지 (시간당 1.5회). 안전 게이트를 통과한 2회에 LED + 소리 피드백 실행 (보드 응답으로 확인) |
| 코골이 | 18구간, 117.2분 (측정 시간의 42%). 그중 107분 구간은 녹음을 들어 **실제 코골이로 확인** |
| 무호흡 의심 | 3회, 최장 46.7초 (진단 아님) |
| 수면 상태(추정) | 각성 2.5분 / REM 91분 / 얕은 수면 169분 / 깊은 수면 16.5분 |

### 2. 측정을 거듭하며 개선한 과정

| 날짜 | 측정 | 찾은 것 → 고친 것 |
|---|---|---|
| 11/26 | 24분, 2시간 | 24분쯤 보드가 멈춤 → 펌웨어에 ADS 자동 재시작·감시 기능 추가 후 2시간 무정지 |
| 12/01 | 18분, 5시간 | 숨소리(2~8 kHz 바람 소리)를 코골이로 잡는 오탐 발견, 큰 노이즈가 이갈이로 잡힘 → 판정 기준 v2, 비정상 노이즈 제외, 소리 0 dB 기준 도입 (같은 원본 재분석 시 이갈이 오탐 12회 → 3회) |
| 12/12 | 4시간 40분 | 사용자 맞춤 보정, LED + 소리 피드백까지 포함한 전체 흐름이 하룻밤 동안 동작 |

측정별 요약·이벤트 표·그래프는 [results/](results/)에 있습니다. (녹음과 원본 신호는 개인정보라 올리지 않았습니다.)

### 3. AI 코골이 분류 모델 (Kaggle 공개 코골이 데이터 1,000개, 5묶음 교차검증)

<img width="560" alt="모델 비교" src="ai_model/example_results_kaggle/fig4_models.png" />

| 모델 | 정확도 | F1 | 비고 |
|---|---|---|---|
| 랜덤포레스트 | 0.883 | **0.899** | 개인 데이터로 적응하면 F1 0.943 |
| CNN | 0.820 | 0.854 | 코골이 재현율 0.966 |
| 규칙 기반 | 0.781 | 0.784 | |

자세한 결과와 그림: [ai_model/example_results_kaggle/results.md](ai_model/example_results_kaggle/results.md)

### 4. 자극 출력 회로 검증 (사람 몸이 아닌 더미 저항 1 kΩ)

센서 → 감지 → 안전 게이트 → DAC 출력 → 측정까지 실제 보드로 확인했습니다. 1단계 약 0.4 mA, 5단계 약 1.4~1.5 mA가 단계에 맞게 나왔고 두 번 반복해 같은 값을 얻었습니다.
사람용 회로(직류 차단, 전류 제한)는 아직 없으므로 **전극에는 연결하지 않았습니다.**

## 💻 필요 환경

- **PC** : Windows 10/11 (macOS·Linux도 동작), Python 3.10 이상
- **Python 패키지** : `pip install -r requirements.txt` (numpy, scipy, matplotlib, pyserial)
  - 그래프 한글이 깨지면 `pip install koreanize-matplotlib`
  - AI 모델까지 쓰려면 `pip install -r ai_model/requirements.txt`
- **펌웨어** : Arduino IDE 2 + ESP32 보드 패키지 3.x
  - 보드 `ESP32S3 Dev Module`, USB CDC On Boot = **Disabled**, 케이블은 보드에 **"UART"** 라고 인쇄된 포트
- **하드웨어** : 위 시스템 구성 표의 부품 (배선은 [hardware/README.md](hardware/README.md))

## ▶️ 사용 방법

모든 명령은 **저장소 맨 위 폴더**에서 실행합니다. 결과는 맨 위의 `collections/` 폴더에 저장됩니다.

**0) 장치 없이 먼저 해 보기**

```bash
pip install -r requirements.txt
python software/collect.py --fake --minutes 3 --feedback --mark-warmup 0.5   # 가짜 ESP32로 전체 흐름
python software/simulation/run_demo.py                                       # 합성 데이터로 감지 정확도(F1) 평가
```

**1) 펌웨어 올리기** — Arduino IDE에서 `firmware/cogoaltis_fw3`를 열어 업로드합니다. (전극은 몸에서 뗀 상태로)

**2) 연결 점검**

```bash
python software/serial_source.py --list            # COM 포트 번호 확인 (Serial Monitor는 닫기)
python software/tools/check_stream.py COM4 10       # 10초 동안 패킷 점검: 약 1000 Hz, CRC 오류 0이면 정상
python software/tools/check_audio.py COM4           # 마이크 점검 (조용히 8초 → 박수)
python software/tools/emg_clench_test.py COM4       # 턱 힘주기 40초: 어느 채널이 턱 근육에 반응하는지
```

**3) 내 기준 만들기 (처음 한 번, 약 2분 30초)**

```bash
python software/calibrate.py COM4 --user 홍길동
```

**4) 밤새 측정**

```bash
python software/collect.py COM4 --feedback --user 홍길동             # 실시간 그래프 + LED·소리 피드백 + 저장
python software/collect.py COM4 --feedback --user 홍길동 --no-gui    # 창 없이 저장만 (Ctrl+C로 종료)
```

- 시작 후 처음 10초는 조용히 있어야 합니다(평소 잡음을 배우는 시간).
- 전극을 몸에 붙일 때는 **PC → USB 아이솔레이터 → ESP32** 순서로 연결하고 노트북 충전기를 뽑습니다.

**5) 결과 보기**

측정이 끝나면 `collections/날짜_시각/`에 `summary.md`(요약 리포트), `events.csv`(감지 목록), `screen_final.png`(전체 그래프), `session/`(원본)이 생깁니다.

```bash
python software/plot_csv.py collections/20261212_192316              # 저장된 측정을 확대·이동 가능한 그래프로 다시 보기
python software/plot_csv.py collections/20261212_192316 --user 홍길동 # 이 측정을 사용자 프로필에 반영
```

Windows 명령 프롬프트에서는 도우미 `software\fw help`로 같은 작업을 짧게 실행할 수 있습니다 (보드에 올리거나 전극을 쓰는 명령은 YES 확인을 먼저 받습니다).

## 📁 폴더 구조

```
Data/
├── software/                 PC 프로그램 (Python)
│   ├── collect.py            ★ 실시간 측정: 그래프 · 감지 · 피드백 · 저장
│   ├── calibrate.py          ★ 사용자 맞춤 보정
│   ├── plot_csv.py           ★ 저장된 측정 다시 그리기 / 사용자 프로필 반영
│   ├── config.py             모든 감지 기준과 설정값 (튜닝은 여기서)
│   ├── stream.py, detect.py  실시간 신호처리·판정 (이갈이, 코골이, 수면 상태)
│   ├── packet.py, serial_source.py, session_logger.py   장치 통신 · 원본 저장
│   ├── viz.py, user_store.py, stim_marker.py, beeper.py  그래프 · 사용자 DB · 안전 게이트 기록 · 소리 피드백
│   ├── fake_device.py, mock_source.py, evaluate.py       가짜 장치 · 정확도 평가
│   ├── tools/                점검·시험 (스트림, 마이크, 턱 힘주기, 피드백, 통합 테스트, 자극 회로 더미 시험)
│   ├── simulation/           장치 없는 데모 (4단 대시보드, 합성 데이터 F1 평가)
│   └── fw.bat                Windows 명령 프롬프트 도우미
├── firmware/                 ESP32-S3 Arduino 스케치
│   ├── cogoaltis_fw3/        ★ 본 펌웨어: ADS1292R + 마이크 → 패킷 전송, LED 피드백
│   ├── stim_demo/            자극 출력 시연 (더미 저항 전용)
│   └── tools/                점검용 (ADS 동작, 마이크, I²C, 자극 회로)
├── ai_model/                 AI 코골이 분류 (규칙/랜덤포레스트/CNN), 이갈이 보정, 안전 게이트
├── hardware/                 빵판 설계도(칸별 연결표)와 그림
├── results/                  실제 측정 결과 (11/26, 12/01, 12/12)
├── archive/                  지금은 쓰지 않는 예전 펌웨어·코드·문서 (개발 과정 기록)
├── requirements.txt
└── CLAUDE.md                 Claude Code용 프로젝트 메모
```

## ⚠️ 안전 및 한계

**안전**
- 이 저장소의 소프트웨어와 펌웨어는 사람 몸에 전기 자극을 내보내지 않습니다. 자극 출력은 더미 저항으로만 검증했습니다.
- 전기 자극을 사람에게 쓰려면 지도교수 승인, 연구윤리(IRB) 검토, 직류 차단·전류 제한이 들어간 사람용 회로가 먼저 필요합니다.
- 전극을 몸에 붙일 때는 USB 아이솔레이터와 노트북 배터리를 사용합니다.

**한계**
- 감지 결과는 아직 정답 라벨과 비교한 정확도(F1)가 없습니다. 실측 F1 평가는 녹음을 듣고 라벨링한 뒤 진행할 예정입니다.
- 수면 상태는 이어클립 1채널 + 규칙 기반 **추정**이며 의료용 수면 판독이 아닙니다.
- 무호흡 의심 구간은 단순 규칙이며 **진단이 아닙니다.**
- 소리 dB는 마이크 사양으로 환산한 대략값이고, 실측은 팀원 3명의 데이터뿐입니다.

## 📚 참고 자료

- TI, *ADS1292R Low-Power, 2-Channel, 24-Bit Analog Front-End for Biopotential Measurements* (datasheet)
- Espressif, *ESP32-S3-DevKitC-1 User Guide*
- 이갈이 근전도 기준, 코골이 분류 모델 참고 문헌: [ai_model/docs/03_algorithm_references.md](ai_model/docs/03_algorithm_references.md)
