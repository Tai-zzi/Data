#include <Arduino.h>
#include <SPI.h>
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/stream_buffer.h"
#include "freertos/queue.h"
#include "driver/i2s_std.h"
#include <Wire.h>
#include "protocol.h"

// stim_demo : cogoaltis_fw2 (ADS1292R + INMP441 streaming) + DUMMY-RESISTOR pulse output.  ** NO ELECTRODES ON THE OUTPUT **
//
// Output circuit = README 배선도 v2 (see hardware/README.md, hardware/images/breadboard_full.png):
//   MCP4725 VOUT -> BB3 G/24 -> TL072 Howland current source (R1 R3 R4 10k, R2 11k, Rs 1k) -> Rf -> J/44
//   J/44-J/48 = lead-wire position: DUMMY resistor 1k for now.   target current = VOUT x 1.1 mA/V
//   GPIO14 <- MCP4725 VOUT (monitor)
//   GPIO8  <- J/44 through a 10k/10k divider (J/44 can go above 3.3 V because the op-amp runs on 5 V)
//   GPIO10 -> 330R -> LED -> GND           (LED is ON during every pulse; it is NOT in the current path)
//   current in the dummy ~= 2 x V(GPIO8) / R_dummy   (firmware reports load_mV already x2; the PC divides)
//
// PC -> board text commands (one per line):
//   H        heartbeat (PC must send at least every HB_TIMEOUT_MS, otherwise output -> 0 and DISARMED)
//   ARM      arm the output (only after a heartbeat)
//   P<n>     one burst at level n (1..N_LEVEL): BURST_PULSES pulses of PULSE_ON_MS on / PULSE_OFF_MS off
//   S        stop now + disarm
//   D        diagnostic only (no output): is the GPIO8 divider wire connected? + idle voltages
// Board -> PC: lines starting with "#STIM" between binary packets (the PC packet parser skips them).
// Limits are fixed HERE (the PC cannot change them): max level, burst length, MIN_GAP_MS, MAX_PER_HOUR.
//
// TEST_SIGNAL = 1 : ADS makes its own 1 Hz test wave (no electrodes).   TEST_SIGNAL = 0 : real electrodes.
#define TEST_SIGNAL 0

// ---- stimulation demo settings (dummy resistor only) ----
constexpr int DAC_PIN_A = 1, DAC_PIN_B = 2;     // MCP4725 SDA/SCL (auto-detected, measured: SDA=2, SCL=1)
constexpr int PIN_MON_VOUT = 14;                // MCP4725 VOUT monitor
constexpr int PIN_MON_LOAD = 8;                 // J/44 (top of the dummy) through 10k/10k divider
constexpr float LOAD_DIV = 2.0f;                // divider ratio -> load_mV = reading x 2
constexpr int PIN_LED = 10;                     // pulse indicator LED (through 330R)
constexpr float DAC_VDD = 3.3f;
constexpr int N_LEVEL = 5;
constexpr float LEVEL_V[N_LEVEL + 1] = {0.0f, 1.0f, 1.6f, 2.2f, 2.8f, 3.3f};   // DAC volts per level (5 = full scale)
constexpr uint32_t PULSE_ON_MS = 100, PULSE_OFF_MS = 100, BURST_PULSES = 5;    // 1 s burst, LED blinks 5 times
constexpr uint32_t MIN_GAP_MS = 10000;          // at least 10 s between bursts (firmware side)
constexpr int MAX_PER_HOUR = 20;
constexpr uint32_t HB_TIMEOUT_MS = 3000;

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
uint16_t frameCount = 0;
uint64_t packetStartUs = 0;
int32_t frames[PKT_FRAMES * PKT_CH];
int16_t audioPkt[PKT_AUDIO];
int16_t audioTmp[PKT_AUDIO];
uint8_t packetBuf[PKT_MAX_BYTES];

i2s_chan_handle_t micChan = nullptr;
StreamBufferHandle_t audioSb = nullptr;
bool audioOn = false;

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

// ---------------- stimulation demo (dummy resistor) ----------------
// Only loop() writes to Serial (so text never lands inside a binary packet). The stim task posts its messages to msgQ.
struct StimMsg { char text[120]; };
QueueHandle_t msgQ = nullptr, cmdQ = nullptr;
volatile uint32_t lastHbMs = 0;
volatile bool stopNow = false;
bool dacOk = false;
uint8_t dacAddr = 0;
int dacSda = -1, dacScl = -1;
String cmdLine;

void stimSay(const char* fmt, ...) {
  StimMsg m;
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(m.text, sizeof(m.text), fmt, ap);
  va_end(ap);
  if (msgQ) xQueueSend(msgQ, &m, 0);
}

bool dacWrite(uint16_t code) {
  Wire.beginTransmission(dacAddr);
  Wire.write((uint8_t)((code >> 8) & 0x0F));
  Wire.write((uint8_t)(code & 0xFF));
  return Wire.endTransmission() == 0;
}

bool dacEepromZero() {                           // power-on value -> 0 V (MCP4725 starts at ~50% otherwise)
  uint8_t b[5];
  if (Wire.requestFrom(dacAddr, (uint8_t)5) != 5) return false;
  for (int i = 0; i < 5; i++) b[i] = Wire.read();
  if ((((uint16_t)(b[3] & 0x0F) << 8) | b[4]) == 0) return true;
  Wire.beginTransmission(dacAddr);
  Wire.write(0x60); Wire.write(0x00); Wire.write(0x00);
  if (Wire.endTransmission() != 0) return false;
  for (int i = 0; i < 20; i++) {
    delay(5);
    if (Wire.requestFrom(dacAddr, (uint8_t)5) == 5) {
      for (int k = 0; k < 5; k++) b[k] = Wire.read();
      if (b[0] & 0x80) return (((uint16_t)(b[3] & 0x0F) << 8) | b[4]) == 0;
    }
  }
  return false;
}

bool findDac() {
  const int pairs[2][2] = {{DAC_PIN_A, DAC_PIN_B}, {DAC_PIN_B, DAC_PIN_A}};
  for (auto& p : pairs) {
    Wire.begin(p[0], p[1], 400000);
    for (uint8_t a = 0x60; a <= 0x67; a++) {
      Wire.beginTransmission(a);
      if (Wire.endTransmission() == 0) { dacAddr = a; dacSda = p[0]; dacScl = p[1]; return true; }
    }
    Wire.end();
  }
  return false;
}

uint16_t codeForV(float v) {
  long c = lroundf(v / DAC_VDD * 4095.0f);
  return (uint16_t)constrain(c, 0, 4095);
}

int avgMv(int pin) {
  long s = 0;
  for (int i = 0; i < 8; i++) s += analogReadMilliVolts(pin);
  return (int)(s / 8);
}

void stimTask(void* arg) {
  bool armed = false;
  uint32_t lastBurst = 0, hist[MAX_PER_HOUR] = {0};
  int histN = 0;
  for (;;) {
    uint32_t now = millis();
    if (armed && now - lastHbMs > HB_TIMEOUT_MS) {
      dacWrite(0); armed = false;
      stimSay("#STIM DISARMED heartbeat lost");
    }
    if (stopNow) {
      stopNow = false; dacWrite(0);
      if (armed) stimSay("#STIM DISARMED stop");
      armed = false;
    }
    char cmd[12];
    if (xQueueReceive(cmdQ, cmd, pdMS_TO_TICKS(5)) == pdTRUE) {
      if (!strcmp(cmd, "ARM")) {
        if (now - lastHbMs <= HB_TIMEOUT_MS) {
          armed = true;
          stimSay("#STIM ARMED max_level=%d burst=%lux%lums gap=%lus", N_LEVEL, (unsigned long)BURST_PULSES,
                  (unsigned long)PULSE_ON_MS, (unsigned long)(MIN_GAP_MS / 1000));
        } else {
          stimSay("#STIM REJECT ARM no_heartbeat");
        }
      } else if (!strcmp(cmd, "D")) {                 // diagnostic: no output. Is the GPIO8 divider wire connected?
        // internal pull-up (~45k) vs the divider (<= ~10k to GND): digital LOW = wire connected, HIGH = wire open
        // (analogRead turns the pull-up off, so this must be a digital read)
        pinMode(PIN_MON_LOAD, INPUT_PULLUP);
        vTaskDelay(pdMS_TO_TICKS(5));
        int lv = digitalRead(PIN_MON_LOAD);
        pinMode(PIN_MON_LOAD, INPUT_PULLDOWN);
        vTaskDelay(pdMS_TO_TICKS(5));
        int lvd = digitalRead(PIN_MON_LOAD);
        pinMode(PIN_MON_LOAD, INPUT);
        vTaskDelay(pdMS_TO_TICKS(5));
        stimSay("#STIM DIAG gpio8 pullup=%d pulldown=%d (%s) gpio8_mV=%d gpio14_mV=%d armed=%d", lv, lvd,
                lv == 0 ? "connected_to_divider_or_GND" : (lvd == 1 ? "held_HIGH" : "gpio8_wire_open"),
                avgMv(PIN_MON_LOAD), avgMv(PIN_MON_VOUT), armed);
      } else if (cmd[0] == 'P') {
        int n = atoi(cmd + 1);
        int inHour = 0;
        for (int i = 0; i < histN; i++) if (now - hist[i] < 3600000UL) inHour++;
        const char* why = nullptr;
        if (!armed) why = "not_armed";
        else if (n < 1 || n > N_LEVEL) why = "bad_level";
        else if (lastBurst && now - lastBurst < MIN_GAP_MS) why = "min_gap";
        else if (inHour >= MAX_PER_HOUR) why = "per_hour";
        if (why) {
          stimSay("#STIM REJECT P%d %s", n, why);
        } else {
          uint16_t code = codeForV(LEVEL_V[n]);
          int vout = 0, vload = 0, done = 0;
          for (uint32_t k = 0; k < BURST_PULSES && !stopNow && armed; k++) {
            if (!dacWrite(code)) break;
            digitalWrite(PIN_LED, HIGH);
            vTaskDelay(pdMS_TO_TICKS(PULSE_ON_MS / 2));
            vout = max(vout, avgMv(PIN_MON_VOUT));              // measured in the middle of the pulse
            vload = max(vload, (int)(avgMv(PIN_MON_LOAD) * LOAD_DIV));
            vTaskDelay(pdMS_TO_TICKS(PULSE_ON_MS - PULSE_ON_MS / 2));
            dacWrite(0);
            digitalWrite(PIN_LED, LOW);
            done++;
            vTaskDelay(pdMS_TO_TICKS(PULSE_OFF_MS));
          }
          dacWrite(0);
          digitalWrite(PIN_LED, LOW);
          lastBurst = millis();
          if (histN < MAX_PER_HOUR) hist[histN++] = lastBurst;
          else { memmove(hist, hist + 1, sizeof(hist) - sizeof(hist[0])); hist[MAX_PER_HOUR - 1] = lastBurst; }
          int idle = (int)(avgMv(PIN_MON_LOAD) * LOAD_DIV);
          stimSay("#STIM DONE P%d pulses=%d/%lu vout_mV=%d load_mV=%d idle_load_mV=%d", n, done,
                  (unsigned long)BURST_PULSES, vout, vload, idle);
        }
      }
    }
  }
}

// called from loop() only
void handleCommand(String s) {
  s.trim();
  if (!s.length()) return;
  if (s == "H") { lastHbMs = millis(); return; }
  if (s == "S") { stopNow = true; return; }
  char c[12];
  s.toCharArray(c, sizeof(c));
  if (!dacOk) { Serial.println("#STIM REJECT no_dac"); return; }
  xQueueSend(cmdQ, c, 0);
}

void pollSerialCommands() {
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n' || ch == '\r') { handleCommand(cmdLine); cmdLine = ""; }
    else if (cmdLine.length() < 10) cmdLine += ch;
  }
}

void flushStimMessages() {
  StimMsg m;
  while (msgQ && xQueueReceive(msgQ, &m, 0) == pdTRUE) Serial.println(m.text);
}

// ---------------- setup / loop ----------------
void setup() {
  Serial.setTxBufferSize(8192);                   // lets Serial.write return at once (no sample loss)
  Serial.begin(SERIAL_BAUD);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  delay(500);
  Serial.println("\nCOGOALTIS stim_demo boot  ** dummy resistor only on the stim output **");
  Serial.println(TEST_SIGNAL ? "mode: TEST SIGNAL (no electrodes needed)" : "mode: ELECTRODES");

  analogReadResolution(12);
  digitalWrite(PIN_LED, LOW);
  pinMode(PIN_LED, OUTPUT);
  msgQ = xQueueCreate(8, sizeof(StimMsg));
  cmdQ = xQueueCreate(4, 12);
  dacOk = findDac();
  if (dacOk) {
    dacWrite(0);                                  // first thing: output 0 V
    bool ez = dacEepromZero();
    Serial.printf("#STIM DAC addr=0x%02X SDA=GPIO%d SCL=GPIO%d eeprom_zero=%s idle_vout_mV=%d idle_load_mV=%d\n",
                  dacAddr, dacSda, dacScl, ez ? "OK" : "FAIL", avgMv(PIN_MON_VOUT), (int)(avgMv(PIN_MON_LOAD) * LOAD_DIV));
    xTaskCreatePinnedToCore(stimTask, "stim", 4096, NULL, 3, NULL, 0);
  } else {
    Serial.println("#STIM NO_DAC (MCP4725 not found on GPIO1/2) - streaming without stimulation");
  }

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
}

void loop() {
  pollSerialCommands();
  uint32_t seen = drdyCount;
  if (seen == handled) return;
  if (seen - handled > 1) lostSamples += seen - handled - 1;
  handled = seen;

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
    flushStimMessages();                         // text only between packets
  }
}
