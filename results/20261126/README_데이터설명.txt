CoGoalTis 실측 데이터 2건 (2026-11-26, ESP32-S3 + ADS1292R + INMP441, 전극 부착 상태)

1) 20261126_210119  - 약 24분 (21:01:19 ~ 21:25:17)
   - 24분쯤 보드가 데이터를 보내다 멈춰서 측정이 끊김 (펌웨어 v2.1)
   - 패킷 28,780개, 유실 1, CRC 오류 0, EMG 샘플링 1000.4 Hz
   - 감지: 코골이 5구간

2) 20261126_213847  - 2시간 (21:38:47 ~ 23:38:48)
   - 펌웨어 v2.2 (ADS 자동 재시작/감시 기능 추가). 측정 중 보드 멈춤 없음
   - 패킷 143,998개, 유실 2, CRC 오류 1, EMG 샘플링 1000.6 Hz
   - 감지: 이갈이 8회, 코골이 28구간(총 80.1분), 무호흡 의심 10개(비진단)

각 폴더 안의 파일
- summary.md / summary.json : 측정 요약
- events.csv  : 감지된 사건 목록 (엑셀로 열림)
- screen_final.png : 전체 측정 그래프
- run_log.txt : 실행 기록
- session/<날짜_시각>/ : 원본 신호
    emg.npy    턱 EMG (µV, 1000 Hz)          eeg.npy  EEG 채널 (µV, 1000 Hz)
    audio.wav  마이크 (16 kHz, 16bit)         meta.json 샘플링/채널/게인 정보
    events.log 패킷 유실 등 기록
    labels.csv 라벨 (start_s, end_s, kind=grind/snore), 자동 감지 결과로 만든 라벨
    labels_audacity.txt  같은 라벨을 Audacity에서 불러오는 형식
  읽는 법(파이썬): numpy.load("emg.npy"), scipy.io.wavfile.read("audio.wav")

주의
- 감지 기준값은 아직 튜닝 전 기본값입니다.
- 무호흡 의심 구간은 의료 진단이 아닙니다.
- 개인 생체신호와 녹음이 들어 있으니 팀 밖으로 공유하지 마세요.
