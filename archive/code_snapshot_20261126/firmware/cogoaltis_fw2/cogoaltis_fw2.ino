#include <Arduino.h>
#include <SPI.h>
#include <Wire.h>
#include "esp_timer.h"
#include "esp_task_wdt.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "freertos/stream_buffer.h"
#include "driver/i2s_std.h"
#include "protocol.h"

// CoGoalTis firmware v2 : ADS1292R (1 kSPS, 2 ch) + INMP441 microphone (16 kHz) -> binary packets over USB serial.
// PC side:  python report_test.py COM4     or    python dashboard.py --source serial --port COM4 --baud 921600
//
// TEST_SIGNAL = 1 : ADS makes its own 1 Hz test wave (no electrodes).   TEST_SIGNAL = 0 : real electrodes.
// Microphone pins: set them to what mic_check found.
#define TEST_SIGNAL 0

// ---------------- Stimulation output (MCP4725 DAC -> current source on the stim breadboard, wiring v2) ----------------
// STIM_ENABLE 0 (default): the DAC is held at 0 V and every request is refused with NAK,<n>,disabled.
// STIM_ENABLE 1          : ONLY for the dummy-resistor bench test (1k / 4.7k / 10k on J/44-J/48). No electrodes on a body.
// In both modes the DAC output AND its EEPROM power-up value are forced to 0 at boot.
// PC -> ESP32 text lines (same as snore_ai_1/trigger/link.py), each ending with *<CRC8 hex> and \n:
//   HB,<n>                           heartbeat, every 1 s. No heartbeat for 3 s -> output 0, requests refused
//   TRG,<n>,<SNORE|BRUX>,<conf>,<level 1..3>   request one burst
//   STOP                             output 0 and refuse everything until reboot
// ESP32 -> PC text lines (between binary packets; packet.py skips them): ACK,<n> / NAK,<n>,<reason> / EVT,STIM,...
#define STIM_ENABLE 0

// ADS1292R wiring (table wiring that worked)
constexpr int PIN_SCK   = 4;
constexpr int PIN_MOSI  = 5;
constexpr int PIN_MISO  = 6;
constexpr int PIN_CS    = 7;
constexpr int PIN_DRDY  = 15;
constexpr int PIN_START = 16;
constexpr int PIN_PWDN  = 17;

// INMP441 wiring  (CHANGE these to the result of mic_check if they differ)
constexpr int MIC_BCLK = 40;      // mic SCK
constexpr int MIC_WS   = 41;
constexpr int MIC_DIN  = 39;      // mic SD
constexpr bool MIC_LEFT = true;   // true when the mic's L/R pin is on GND
constexpr int AUDIO_SHIFT = 14;   // 24-bit sample >> 14 -> int16 (louder sounds clip, quiet sounds stay visible)

constexpr uint32_t SERIAL_BAUD = 921600;     // must match SERIAL_BAUD in config.py

// MCP4725 wiring: README table says GPIO1=SDA, GPIO2=SCL, firmware/i2c_scan says the opposite -> both are tried at boot.
constexpr int I2C_PIN_A = 1, I2C_PIN_B = 2;
constexpr int PIN_DAC_MON = 14;              // MCP4725 VOUT monitor wire (ADC, read only)
// Current source (improved Howland, R2/(R1*Rs) = 11k/(10k*1k)): about 1.1 mA per volt of DAC output.
// DAC VDD = 3.3 V -> code = V / 3.3 * 4095.  Currents are only reached into a low-ohm load: with a 5 V supply the
// circuit saturates (less current, never more) when Rf + load is large.
constexpr uint8_t STIM_LEVELS = 3;
constexpr uint16_t STIM_CODE[STIM_LEVELS + 1] = {0, 564, 1128, 1692};   // 0 / ~0.5 / ~1.0 / ~1.5 mA
constexpr uint16_t STIM_CODE_MAX = 1692;                                // hard ceiling, checked on every write
constexpr uint32_t STIM_PULSE_US = 200;      // DAC high time per pulse (+ ~70 us I2C write time)
constexpr uint32_t STIM_PERIOD_MS = 20;      // 50 pulses per second inside a burst
constexpr uint32_t STIM_BURST_MS = 500;      // one request = one 0.5 s burst
constexpr uint32_t HB_TIMEOUT_MS = 3000;
constexpr uint32_t STIM_MIN_GAP_MS = 60000;  // same as SafetyGate gap_s (PC is not trusted)
constexpr int STIM_MAX_PER_HOUR = 20;        // same as SafetyGate max_per_hour
constexpr int DAC_MON_FAULT_MV = 100;        // monitor above this while the DAC should be 0 -> fault, stim locked

constexpr uint8_t CMD_RESET = 0x06, CMD_SDATAC = 0x11, CMD_RDATAC = 0x10, CMD_RREG = 0x20, CMD_WREG = 0x40;
constexpr uint8_t REG_ID = 0x00, REG_CONFIG1 = 0x01, REG_CONFIG2 = 0x02, REG_CH1SET = 0x04, REG_CH2SET = 0x05;
constexpr uint8_t REG_RLD_SENS = 0x06, REG_RESP2 = 0x0A;
constexpr uint8_t CONFIG1_1KSPS = 0x03;
// RLD (right-leg drive) = drives the reference electrode to cancel 60 Hz mains noise.
// 0x2F = PDB_RLD(bit5) on + RLD derived from CH1 P/N and CH2 P/N (bits 0..3). Reset value 0x00 = RLD buffer OFF.
constexpr uint8_t RLD_SENS_VAL = 0x2F;
#if TEST_SIGNAL
constexpr uint8_t CONFIG2_VAL = 0xA3;
constexpr uint8_t CHSET_VAL   = 0x05;
#else
constexpr uint8_t CONFIG2_VAL = 0xA0;
constexpr uint8_t CHSET_VAL   = 0x00;
#endif

SPISettings adsSpi(1000000, MSBFIRST, SPI_MODE1);

volatile uint32_t drdyCount = 0;
void IRAM_ATTR onDrdy() { drdyCount++; }

uint32_t handled = 0, lostSamples = 0, seqNo = 0, audioUnderrun = 0, audioDropped = 0;
// Watchdogs (v2.2): ADS stall -> restart the ADS without rebooting; loop() stuck -> task watchdog reboots the ESP32.
constexpr uint32_t ADS_STALL_MS = 200;       // no DRDY for this long (normal: every 1 ms) -> ADS restart
constexpr uint32_t ADS_RETRY_MS = 2000;      // wait between restart attempts if the ADS does not answer
constexpr uint32_t LOOP_WDT_MS = 5000;       // loop() not run for this long -> reboot
uint32_t lastSampleMs = 0, adsStalls = 0, nextAdsTryMs = 0;
uint16_t frameCount = 0;
uint64_t packetStartUs = 0;
int32_t frames[PKT_FRAMES * PKT_CH];
int16_t audioPkt[PKT_AUDIO];
int16_t audioTmp[PKT_AUDIO];
uint8_t packetBuf[PKT_MAX_BYTES];

i2s_chan_handle_t micChan = nullptr;
StreamBufferHandle_t audioSb = nullptr;
bool audioOn = false;

// stimulation state (Serial is only written from loop(), so text never lands inside a binary packet)
struct StimReq { uint32_t n; uint8_t level; };
struct StimEvt { uint32_t n; uint8_t level; uint16_t pulses; int16_t monMv; bool ok; };
QueueHandle_t stimQ = nullptr, evtQ = nullptr;
uint8_t dacAddr = 0;                         // 0 = MCP4725 not found
int dacSda = -1, dacScl = -1;
volatile bool stimBusy = false, stimAbort = false, stimStopped = false, stimFault = false;
bool hbSeen = false;
uint32_t lastHbMs = 0;
uint32_t stimTimes[STIM_MAX_PER_HOUR];       // ring of accepted request times (ms)
int stimCount = 0;
char rxLine[96];
size_t rxLen = 0;

// ---------------- ADS1292R ----------------
void adsCommand(uint8_t cmd) {
  SPI.beginTransaction(adsSpi);
  digitalWrite(PIN_CS, LOW);  delayMicroseconds(10);
  SPI.transfer(cmd);          delayMicroseconds(50);
  digitalWrite(PIN_CS, HIGH);
  SPI.endTransaction();
  delayMicroseconds(50);
}

uint8_t adsRead(uint8_t reg) {
  SPI.beginTransaction(adsSpi);
  digitalWrite(PIN_CS, LOW);  delayMicroseconds(10);
  SPI.transfer(CMD_RREG | reg);   delayMicroseconds(50);
  SPI.transfer(0x00);             delayMicroseconds(50);
  uint8_t v = SPI.transfer(0x00); delayMicroseconds(50);
  digitalWrite(PIN_CS, HIGH);
  SPI.endTransaction();
  delayMicroseconds(50);
  return v;
}

void adsWrite(uint8_t reg, uint8_t val) {
  SPI.beginTransaction(adsSpi);
  digitalWrite(PIN_CS, LOW);  delayMicroseconds(10);
  SPI.transfer(CMD_WREG | reg);   delayMicroseconds(50);
  SPI.transfer(0x00);             delayMicroseconds(50);
  SPI.transfer(val);              delayMicroseconds(50);
  digitalWrite(PIN_CS, HIGH);
  SPI.endTransaction();
  delayMicroseconds(100);
}

bool writeVerify(uint8_t reg, uint8_t val, const char* name) {
  adsWrite(reg, val);
  uint8_t back = adsRead(reg);
  Serial.printf("  %s: wrote 0x%02X read 0x%02X %s\n", name, val, back, back == val ? "OK" : "MISMATCH");
  return back == val;
}

bool initAds() {
  digitalWrite(PIN_START, LOW);
  digitalWrite(PIN_PWDN, HIGH);
  delay(500);
  digitalWrite(PIN_PWDN, LOW);  delay(10);
  digitalWrite(PIN_PWDN, HIGH); delay(500);
  adsCommand(CMD_RESET);  delay(100);
  adsCommand(CMD_SDATAC); delay(10);
  uint8_t id = adsRead(REG_ID);
  Serial.printf("ADS ID = 0x%02X %s\n", id, (id == 0x73 || id == 0x53) ? "(OK)" : "(NOT FOUND)");
  if (id != 0x73 && id != 0x53) return false;
  bool ok = true;
  ok &= writeVerify(REG_CONFIG1, CONFIG1_1KSPS, "CONFIG1");
  ok &= writeVerify(REG_CONFIG2, CONFIG2_VAL, "CONFIG2");
  delay(300);
  ok &= writeVerify(REG_CH1SET, CHSET_VAL, "CH1SET");
  ok &= writeVerify(REG_CH2SET, CHSET_VAL, "CH2SET");
#if !TEST_SIGNAL
  ok &= writeVerify(REG_RLD_SENS, RLD_SENS_VAL, "RLD_SENS");
#endif
  Serial.printf("  RESP2 = 0x%02X (bit1 = RLDREF internal)\n", adsRead(REG_RESP2));
  return ok;
}

// ---------------- INMP441 (I2S) ----------------
bool startMic() {
  i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_AUTO, I2S_ROLE_MASTER);
  if (i2s_new_channel(&chan_cfg, NULL, &micChan) != ESP_OK) return false;
  i2s_std_config_t std_cfg = {
    .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(16000),
    .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_32BIT, I2S_SLOT_MODE_STEREO),
    .gpio_cfg = {
      .mclk = I2S_GPIO_UNUSED,
      .bclk = (gpio_num_t)MIC_BCLK,
      .ws = (gpio_num_t)MIC_WS,
      .dout = I2S_GPIO_UNUSED,
      .din = (gpio_num_t)MIC_DIN,
      .invert_flags = {
        .mclk_inv = false,
        .bclk_inv = false,
        .ws_inv = false,
      },
    },
  };
  if (i2s_channel_init_std_mode(micChan, &std_cfg) != ESP_OK || i2s_channel_enable(micChan) != ESP_OK) {
    i2s_del_channel(micChan);
    micChan = nullptr;
    return false;
  }
  return true;
}

// reads the microphone on core 0 and puts int16 samples in a thread-safe stream buffer
void micTask(void* arg) {
  static int32_t blk[256 * 2];
  static int16_t pcm[256];
  for (;;) {
    size_t bytes = 0;
    esp_err_t e = i2s_channel_read(micChan, blk, sizeof(blk), &bytes, 1000);
    if (e != ESP_OK || bytes == 0) { vTaskDelay(1); continue; }
    size_t n = bytes / 8;
    for (size_t i = 0; i < n; i++) {
      int32_t v = blk[2 * i + (MIC_LEFT ? 0 : 1)] >> AUDIO_SHIFT;
      if (v > 32767) v = 32767;
      if (v < -32768) v = -32768;
      pcm[i] = (int16_t)v;
    }
    xStreamBufferSend(audioSb, pcm, n * 2, 0);        // drops data if the PC side stalls
  }
}

// ---------------- MCP4725 DAC ----------------
// fast write: [0 0 PD1 PD0 D11..D8][D7..D0], PD = 00 (normal)
bool dacFast(uint16_t code) {
  if (!dacAddr) return false;
  if (code > STIM_CODE_MAX) code = 0;                 // never above the ceiling, whatever the caller asked
  Wire.beginTransmission(dacAddr);
  Wire.write((uint8_t)((code >> 8) & 0x0F));
  Wire.write((uint8_t)(code & 0xFF));
  return Wire.endTransmission() == 0;
}

// read 5 bytes: status, DAC hi, DAC lo, EEPROM hi, EEPROM lo
bool dacRead(uint16_t* now, uint16_t* eep, uint8_t* pdNow, uint8_t* pdEep, bool* ready) {
  if (!dacAddr || Wire.requestFrom(dacAddr, (uint8_t)5) != 5) return false;
  uint8_t b[5];
  for (int i = 0; i < 5; i++) b[i] = Wire.read();
  *ready = b[0] & 0x80;
  *pdNow = (b[0] >> 1) & 0x03;
  *now = ((uint16_t)b[1] << 4) | (b[2] >> 4);
  *pdEep = (b[3] >> 5) & 0x03;
  *eep = ((uint16_t)(b[3] & 0x0F) << 8) | b[4];
  return true;
}

// output 0 and confirm by reading the register back (retries)
bool dacForceZero() {
  for (int i = 0; i < 5; i++) {
    uint16_t now, eep; uint8_t pn, pe; bool rdy;
    if (dacFast(0) && dacRead(&now, &eep, &pn, &pe, &rdy) && now == 0) return true;
    delay(2);
  }
  return false;
}

bool findDac() {
  const int pins[2][2] = {{I2C_PIN_A, I2C_PIN_B}, {I2C_PIN_B, I2C_PIN_A}};
  for (int k = 0; k < 2; k++) {
    Wire.begin(pins[k][0], pins[k][1], 400000);
    for (uint8_t a = 0x60; a <= 0x67; a++) {
      Wire.beginTransmission(a);                       // address only, writes nothing
      if (Wire.endTransmission() == 0) {
        dacAddr = a; dacSda = pins[k][0]; dacScl = pins[k][1];
        return true;
      }
    }
    Wire.end();
  }
  return false;
}

// boot: output 0 now, and make the EEPROM (= value at power-up) 0 too. EEPROM is written only if it is not 0 already.
void initDac() {
  if (!findDac()) {
    Serial.println("DAC MCP4725: NOT FOUND on GPIO1/2 (stimulation disabled). Check VDD/GND/SDA/SCL");
    return;
  }
  bool zero = dacForceZero();
  uint16_t now = 0, eep = 0; uint8_t pn = 0, pe = 0; bool rdy = false;
  bool rd = dacRead(&now, &eep, &pn, &pe, &rdy);
  if (rd && (eep != 0 || pe != 0)) {
    Serial.printf("DAC EEPROM power-up value was %u (pd %u) -> writing 0\n", eep, pe);
    Wire.beginTransmission(dacAddr);
    Wire.write((uint8_t)0x60);                          // write DAC register + EEPROM, PD = 00
    Wire.write((uint8_t)0x00);
    Wire.write((uint8_t)0x00);
    bool ok = Wire.endTransmission() == 0;
    for (int i = 0; ok && i < 40; i++) {                 // EEPROM write takes up to ~50 ms
      delay(5);
      if (dacRead(&now, &eep, &pn, &pe, &rdy) && rdy) break;
    }
    rd = dacRead(&now, &eep, &pn, &pe, &rdy);
  }
  int mv = analogReadMilliVolts(PIN_DAC_MON);
  if (!zero || !rd || now != 0 || eep != 0 || mv > DAC_MON_FAULT_MV) stimFault = true;
  Serial.printf("DAC MCP4725 0x%02X SDA=%d SCL=%d: now %u, EEPROM %u, monitor GPIO%d %d mV -> %s\n",
                dacAddr, dacSda, dacScl, now, eep, PIN_DAC_MON, mv, stimFault ? "FAULT (stim locked)" : "0 V OK");
}

// one burst on core 0. Every pulse is followed by an explicit 0; any I2C error ends the burst and locks stimulation.
void stimTask(void* arg) {
  StimReq r;
  for (;;) {
    if (xQueueReceive(stimQ, &r, portMAX_DELAY) != pdTRUE) continue;
    uint16_t code = (r.level >= 1 && r.level <= STIM_LEVELS) ? STIM_CODE[r.level] : 0;
    uint16_t pulses = 0;
    bool ok = code > 0;
    uint32_t t0 = millis();
    TickType_t wake = xTaskGetTickCount();
    while (ok && !stimAbort && millis() - t0 < STIM_BURST_MS) {
      ok = dacFast(code);
      delayMicroseconds(STIM_PULSE_US);
      ok = dacFast(0) && ok;
      if (!ok) break;
      pulses++;
      vTaskDelayUntil(&wake, pdMS_TO_TICKS(STIM_PERIOD_MS));
    }
    bool zero = dacForceZero();
    int mv = analogReadMilliVolts(PIN_DAC_MON);
    StimEvt e = {r.n, r.level, pulses, (int16_t)mv, ok && zero && mv <= DAC_MON_FAULT_MV};
    if (!e.ok) stimFault = true;
    xQueueSend(evtQ, &e, 0);
    stimBusy = false;
  }
}

uint8_t crc8(const char* s, size_t n) {                 // CRC-8 poly 0x07 (same as link.py)
  uint8_t c = 0;
  for (size_t i = 0; i < n; i++) {
    c ^= (uint8_t)s[i];
    for (int b = 0; b < 8; b++) c = (c & 0x80) ? (uint8_t)((c << 1) ^ 0x07) : (uint8_t)(c << 1);
  }
  return c;
}

const char* stimCheck(int level) {                      // nullptr = allowed, otherwise the NAK reason
  if (!STIM_ENABLE) return "disabled";
  if (stimStopped) return "stopped";
  if (stimFault) return "fault";
  if (!dacAddr) return "no_dac";
  if (!hbSeen || millis() - lastHbMs > HB_TIMEOUT_MS) return "no_hb";
  if (level < 1 || level > STIM_LEVELS) return "level";
  if (stimBusy) return "busy";
  uint32_t now = millis();
  if (stimCount > 0 && now - stimTimes[(stimCount - 1) % STIM_MAX_PER_HOUR] < STIM_MIN_GAP_MS) return "gap";
  if (stimCount >= STIM_MAX_PER_HOUR && now - stimTimes[stimCount % STIM_MAX_PER_HOUR] < 3600000UL) return "hour_limit";
  return nullptr;
}

void handleLine(char* s) {
  char* star = strrchr(s, '*');
  if (!star || strlen(star + 1) < 2) return;            // no CRC -> ignore silently
  if ((uint8_t)strtoul(star + 1, nullptr, 16) != crc8(s, star - s)) return;
  *star = 0;
  if (strncmp(s, "HB,", 3) == 0) {
    hbSeen = true;
    lastHbMs = millis();
  } else if (strcmp(s, "STOP") == 0) {
    stimStopped = true;
    stimAbort = true;
    Serial.println("ACK,STOP");
  } else if (strncmp(s, "TRG,", 4) == 0) {
    uint32_t n = strtoul(s + 4, nullptr, 10);
    const char* last = strrchr(s, ',');
    int level = last ? atoi(last + 1) : 0;
    const char* why = stimCheck(level);
    if (why) {
      Serial.printf("NAK,%lu,%s\n", (unsigned long)n, why);
      return;
    }
    StimReq r = {n, (uint8_t)level};
    stimBusy = true;
    stimAbort = false;
    if (xQueueSend(stimQ, &r, 0) != pdTRUE) {
      stimBusy = false;
      Serial.printf("NAK,%lu,busy\n", (unsigned long)n);
      return;
    }
    stimTimes[stimCount % STIM_MAX_PER_HOUR] = millis();
    stimCount++;
    Serial.printf("ACK,%lu\n", (unsigned long)n);
  }
}

// called from loop() only: PC commands in, ACK/NAK/EVT text out (between packets), heartbeat watchdog
void serviceStim() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n') {
      rxLine[rxLen] = 0;
      if (rxLen && rxLine[rxLen - 1] == '\r') rxLine[rxLen - 1] = 0;
      handleLine(rxLine);
      rxLen = 0;
    } else if (rxLen < sizeof(rxLine) - 1) {
      rxLine[rxLen++] = c;
    } else {
      rxLen = 0;                                        // too long: drop the line
    }
  }
  if (stimBusy && (!hbSeen || millis() - lastHbMs > HB_TIMEOUT_MS)) stimAbort = true;   // PC went silent
  StimEvt e;
  while (evtQ && xQueueReceive(evtQ, &e, 0) == pdTRUE) {
    Serial.printf("EVT,STIM,%lu,level=%u,pulses=%u,mon_mv=%d,%s\n", (unsigned long)e.n, e.level, e.pulses, e.monMv,
                  e.ok ? "OK" : "FAULT");
  }
}

// ---------------- setup / loop ----------------
void setup() {
  Serial.setTxBufferSize(8192);                   // lets Serial.write return at once (no sample loss)
  Serial.begin(SERIAL_BAUD);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  delay(500);
  Serial.println("\nCOGOALTIS-FW v2.2 boot");
  Serial.printf("EVT,BOOT,reset_reason=%d\n", (int)esp_reset_reason());   // 1=power on, 3=software, 4=panic, 5..7=watchdog, 9=brownout
  Serial.println(TEST_SIGNAL ? "mode: TEST SIGNAL (no electrodes needed)" : "mode: ELECTRODES");

  initDac();                                      // DAC -> 0 V (and EEPROM 0) before anything else
  stimQ = xQueueCreate(1, sizeof(StimReq));
  evtQ = xQueueCreate(4, sizeof(StimEvt));
  if (dacAddr && stimQ && evtQ) xTaskCreatePinnedToCore(stimTask, "stim", 4096, NULL, 3, NULL, 0);
  Serial.printf("STIM: %s (levels ~0.5/1.0/1.5 mA, %lu ms burst, HB timeout %lu ms, gap %lu s, max %d/h)\n",
                STIM_ENABLE ? "ENABLED - bench test with dummy resistor only" : "disabled (STIM_ENABLE 0)",
                (unsigned long)STIM_BURST_MS, (unsigned long)HB_TIMEOUT_MS, (unsigned long)(STIM_MIN_GAP_MS / 1000),
                STIM_MAX_PER_HOUR);

  digitalWrite(PIN_CS, HIGH);    pinMode(PIN_CS, OUTPUT);
  digitalWrite(PIN_START, LOW);  pinMode(PIN_START, OUTPUT);
  digitalWrite(PIN_PWDN, HIGH);  pinMode(PIN_PWDN, OUTPUT);
  pinMode(PIN_DRDY, INPUT_PULLUP);
  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI, -1);     // CS is controlled by hand

  while (!initAds()) {
    Serial.println("ADS init failed, retrying in 2 s (check wiring / solder)");
    delay(2000);
  }

  audioSb = xStreamBufferCreate(16384, 1);
  if (audioSb && startMic()) {
    audioOn = true;
    xTaskCreatePinnedToCore(micTask, "mic", 4096, NULL, 2, NULL, 0);
    Serial.printf("MIC OK: BCLK=%d WS=%d DIN=%d slot=%s\n", MIC_BCLK, MIC_WS, MIC_DIN, MIC_LEFT ? "LEFT" : "RIGHT");
  } else {
    Serial.println("MIC NOT AVAILABLE: continuing with EMG only (audio will be empty)");
  }

  attachInterrupt(digitalPinToInterrupt(PIN_DRDY), onDrdy, FALLING);
  adsCommand(CMD_RDATAC);
  delay(10);
  digitalWrite(PIN_START, HIGH);
  Serial.println("STREAMING binary packets from now on (do not use Serial Monitor)");
  Serial.flush();
  handled = drdyCount;
  lastSampleMs = millis();

  esp_task_wdt_config_t wdt = {LOOP_WDT_MS, 0, true};   // timeout, no idle-task check, reboot on timeout
  if (esp_task_wdt_reconfigure(&wdt) != ESP_OK) esp_task_wdt_init(&wdt);
  esp_task_wdt_add(NULL);                                // watch the loop() task
}

// DRDY stopped: report what we see, then restart the ADS. Text goes out between packets (packet.py skips it).
void recoverAds() {
  uint32_t now = millis();
  if (now < nextAdsTryMs) return;
  adsStalls++;
  uint32_t gapMs = now - lastSampleMs;
  int drdyLevel = digitalRead(PIN_DRDY);
  digitalWrite(PIN_START, LOW);
  adsCommand(CMD_SDATAC); delay(5);
  uint8_t id = adsRead(REG_ID);
  Serial.printf("\nEVT,ADS_STALL,n=%lu,gap_ms=%lu,drdy_pin=%d,id=0x%02X\n",
                (unsigned long)adsStalls, (unsigned long)gapMs, drdyLevel, id);
  esp_task_wdt_reset();
  bool ok = initAds();                                   // PWDN pulse + RESET + registers (~1.5 s)
  esp_task_wdt_reset();
  if (!ok) {
    Serial.printf("EVT,ADS_RESTART,n=%lu,FAILED (retry in %lu s)\n", (unsigned long)adsStalls, (unsigned long)(ADS_RETRY_MS / 1000));
    nextAdsTryMs = millis() + ADS_RETRY_MS;
    return;
  }
  adsCommand(CMD_RDATAC);
  delay(10);
  digitalWrite(PIN_START, HIGH);
  uint32_t downMs = millis() - lastSampleMs;
  seqNo += (downMs + 49) / 50;                           // skip seq numbers -> PC fills the gap and keeps the time axis
  frameCount = 0;                                        // drop the half-filled packet
  handled = drdyCount;
  lastSampleMs = millis();
  Serial.printf("EVT,ADS_RESTART,n=%lu,OK,down_ms=%lu\n", (unsigned long)adsStalls, (unsigned long)downMs);
}

void loop() {
  esp_task_wdt_reset();
  serviceStim();
  uint32_t seen = drdyCount;
  if (seen == handled) {
    if (millis() - lastSampleMs > ADS_STALL_MS) recoverAds();
    return;
  }
  if (seen - handled > 1) lostSamples += seen - handled - 1;
  handled = seen;
  lastSampleMs = millis();

  uint8_t tx[9] = {0}, rx[9];
  SPI.beginTransaction(adsSpi);
  digitalWrite(PIN_CS, LOW);
  SPI.transferBytes(tx, rx, 9);
  digitalWrite(PIN_CS, HIGH);
  SPI.endTransaction();

  if (frameCount == 0) packetStartUs = (uint64_t)esp_timer_get_time();
  parseAdsFrame(rx, &frames[frameCount * PKT_CH], &frames[frameCount * PKT_CH + 1]);
  frameCount++;

  if (frameCount == PKT_FRAMES) {
    uint16_t nAud = 0;
    if (audioOn) {
      const size_t need = PKT_AUDIO * 2;
      while (xStreamBufferBytesAvailable(audioSb) > 3 * need) {      // audio is ahead of the ADS clock: drop the oldest
        xStreamBufferReceive(audioSb, audioTmp, need, 0);
        audioDropped++;
      }
      size_t got = xStreamBufferReceive(audioSb, audioPkt, need, 0);
      if (got < need) {                                              // audio is behind: pad with zeros
        memset(((uint8_t*)audioPkt) + got, 0, need - got);
        audioUnderrun++;
      }
      nAud = PKT_AUDIO;
    }
    size_t n = buildPacket(packetBuf, seqNo++, packetStartUs, frames, frameCount, audioPkt, nAud);
    Serial.write(packetBuf, n);
    frameCount = 0;
  }
}
