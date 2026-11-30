#include <Arduino.h>
#include <SPI.h>
#include <Wire.h>
#include "esp_timer.h"
#include "esp_task_wdt.h"
#include "esp_system.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/stream_buffer.h"
#include "driver/i2s_std.h"
#include "protocol.h"

// CoGoalTis firmware v3 : measurement + LED feedback. NO electrical stimulation in this firmware.
//   ADS1292R (1 kSPS, 2 ch) + INMP441 microphone (16 kHz) -> binary packets over USB serial (same packets as fw2).
//   LED on GPIO10 (-> 330R -> LED -> GND) blinks when the PC confirms bruxism (it stands for "electrical stimulation").
//   The PC plays the sound (auditory feedback) itself.
// PC side:  python collect.py COM4 --feedback      breadboard check:  python feedback_test.py COM4
//
// Based on fw2 v2.2 (ADS auto-restart, loop watchdog). The stimulation path (DAC pulses, TRG/HB commands) is removed.
// The MCP4725 (if it is still on the breadboard) is only forced to 0 V at boot and never written again.
//
// PC -> ESP32 text lines (each ends with \n):
//   L   blink the LED once (5 x 100 ms on / 100 ms off = 1 s)
//   V   ask for the firmware version
// ESP32 -> PC text lines start with '#' (sent between binary packets; packet.py collects them into parser.lines):
//   #INFO ... / #LED BLINK n=<count> / #LED BUSY / #EVT ADS_STALL ... / #EVT ADS_RESTART ... / #EVT BOOT ...
#define TEST_SIGNAL 0

// ADS1292R wiring (table wiring that worked)
constexpr int PIN_SCK   = 4;
constexpr int PIN_MOSI  = 5;
constexpr int PIN_MISO  = 6;
constexpr int PIN_CS    = 7;
constexpr int PIN_DRDY  = 15;
constexpr int PIN_START = 16;
constexpr int PIN_PWDN  = 17;

// INMP441 wiring
constexpr int MIC_BCLK = 40;      // mic SCK
constexpr int MIC_WS   = 41;
constexpr int MIC_DIN  = 39;      // mic SD
constexpr bool MIC_LEFT = true;   // true when the mic's L/R pin is on GND
constexpr int AUDIO_SHIFT = 14;   // 24-bit sample >> 14 -> int16

constexpr uint32_t SERIAL_BAUD = 921600;     // must match SERIAL_BAUD in config.py

// LED feedback (설계도.md: GPIO10 BB1 H/7 -> BB2 F/52, 330R G/52-G/56, LED H/56(+) - H/58(-), I/58 -> - rail)
constexpr int PIN_LED = 10;
constexpr uint32_t LED_ON_MS = 100, LED_OFF_MS = 100, LED_BLINKS = 5;   // 1 s pattern
constexpr uint32_t BOOT_BLINKS = 3;                                     // wiring check at boot

// MCP4725 (optional, left over from the stimulation breadboard): forced to 0 V at boot, then never written.
constexpr int I2C_PIN_A = 1, I2C_PIN_B = 2;

constexpr uint8_t CMD_RESET = 0x06, CMD_SDATAC = 0x11, CMD_RDATAC = 0x10, CMD_RREG = 0x20, CMD_WREG = 0x40;
constexpr uint8_t REG_ID = 0x00, REG_CONFIG1 = 0x01, REG_CONFIG2 = 0x02, REG_CH1SET = 0x04, REG_CH2SET = 0x05;
constexpr uint8_t REG_RLD_SENS = 0x06, REG_RESP2 = 0x0A;
constexpr uint8_t CONFIG1_1KSPS = 0x03;
constexpr uint8_t RLD_SENS_VAL = 0x2F;       // RLD buffer on, derived from CH1/CH2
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
// Watchdogs (from v2.2): ADS stall -> restart the ADS without rebooting; loop() stuck -> task watchdog reboots the ESP32.
constexpr uint32_t ADS_STALL_MS = 200;
constexpr uint32_t ADS_RETRY_MS = 2000;
constexpr uint32_t LOOP_WDT_MS = 5000;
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

// LED state (driven from loop() with millis(), never blocks the data stream)
uint32_t ledCount = 0;         // how many feedback blinks so far
uint32_t ledStepMs = 0;        // time of the last on/off change
uint32_t ledSteps = 0;         // on/off changes left (2 per blink)
char rxLine[32];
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
    xStreamBufferSend(audioSb, pcm, n * 2, 0);
  }
}

// ---------------- MCP4725: 0 V at boot only ----------------
// If a DAC is found, its output and its EEPROM power-up value are set to 0. Nothing else ever writes to it.
void zeroDacIfPresent() {
  const int pins[2][2] = {{I2C_PIN_A, I2C_PIN_B}, {I2C_PIN_B, I2C_PIN_A}};
  for (int k = 0; k < 2; k++) {
    Wire.begin(pins[k][0], pins[k][1], 400000);
    for (uint8_t a = 0x60; a <= 0x67; a++) {
      Wire.beginTransmission(a);
      if (Wire.endTransmission() != 0) continue;
      Wire.beginTransmission(a);
      Wire.write((uint8_t)0x60);                   // write DAC register + EEPROM = 0, PD = 00
      Wire.write((uint8_t)0x00);
      Wire.write((uint8_t)0x00);
      bool ok = Wire.endTransmission() == 0;
      delay(60);                                   // EEPROM write time
      Serial.printf("DAC MCP4725 0x%02X found -> set to 0 V (%s). Not used by fw3.\n", a, ok ? "OK" : "write failed");
      Wire.end();
      return;
    }
    Wire.end();
  }
  Serial.println("DAC MCP4725: not found (fine, fw3 does not use it)");
}

// ---------------- LED ----------------
void ledStart() {
  ledCount++;
  ledSteps = LED_BLINKS * 2;
  digitalWrite(PIN_LED, HIGH);
  ledStepMs = millis();
}

void serviceLed() {
  if (!ledSteps) return;
  bool on = digitalRead(PIN_LED);
  if (millis() - ledStepMs < (on ? LED_ON_MS : LED_OFF_MS)) return;
  ledStepMs = millis();
  ledSteps--;
  digitalWrite(PIN_LED, (ledSteps && !on) ? HIGH : LOW);
}

void handleLine(const char* s) {
  if (strcmp(s, "L") == 0) {
    if (ledSteps) {
      Serial.println("#LED BUSY");
      return;
    }
    ledStart();
    Serial.printf("#LED BLINK n=%lu pattern=%lux%lums\n", (unsigned long)ledCount, (unsigned long)LED_BLINKS,
                  (unsigned long)LED_ON_MS);
  } else if (strcmp(s, "V") == 0) {
    Serial.printf("#INFO COGOALTIS-FW3 led_pin=%d led_count=%lu ads_restarts=%lu stim=none\n", PIN_LED,
                  (unsigned long)ledCount, (unsigned long)adsStalls);
  }
}

// called from loop() only, so text never lands inside a binary packet
void serviceCommands() {
  while (Serial.available()) {
    char c = (char)Serial.read();
    if (c == '\n' || c == '\r') {
      if (rxLen) {
        rxLine[rxLen] = 0;
        handleLine(rxLine);
      }
      rxLen = 0;
    } else if (rxLen < sizeof(rxLine) - 1) {
      rxLine[rxLen++] = c;
    } else {
      rxLen = 0;                                        // too long: drop the line
    }
  }
}

// ---------------- setup / loop ----------------
void setup() {
  digitalWrite(PIN_LED, LOW);
  pinMode(PIN_LED, OUTPUT);
  Serial.setTxBufferSize(8192);
  Serial.begin(SERIAL_BAUD);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  delay(500);
  Serial.println("\nCOGOALTIS-FW v3.0 boot (measurement + LED feedback, no stimulation)");
  Serial.printf("#EVT BOOT reset_reason=%d\n", (int)esp_reset_reason());   // 1=power on, 3=software, 4=panic, 5..7=watchdog, 9=brownout
  Serial.println(TEST_SIGNAL ? "mode: TEST SIGNAL (no electrodes needed)" : "mode: ELECTRODES");

  zeroDacIfPresent();

  Serial.printf("LED GPIO%d: %lu boot blinks now (wiring check)\n", PIN_LED, (unsigned long)BOOT_BLINKS);
  for (uint32_t i = 0; i < BOOT_BLINKS; i++) {
    digitalWrite(PIN_LED, HIGH); delay(150);
    digitalWrite(PIN_LED, LOW);  delay(150);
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
  lastSampleMs = millis();

  esp_task_wdt_config_t wdt = {LOOP_WDT_MS, 0, true};
  if (esp_task_wdt_reconfigure(&wdt) != ESP_OK) esp_task_wdt_init(&wdt);
  esp_task_wdt_add(NULL);
}

// DRDY stopped: report what we see, then restart the ADS.
void recoverAds() {
  uint32_t now = millis();
  if (now < nextAdsTryMs) return;
  adsStalls++;
  uint32_t gapMs = now - lastSampleMs;
  int drdyLevel = digitalRead(PIN_DRDY);
  digitalWrite(PIN_START, LOW);
  adsCommand(CMD_SDATAC); delay(5);
  uint8_t id = adsRead(REG_ID);
  Serial.printf("\n#EVT ADS_STALL n=%lu gap_ms=%lu drdy_pin=%d id=0x%02X\n",
                (unsigned long)adsStalls, (unsigned long)gapMs, drdyLevel, id);
  esp_task_wdt_reset();
  bool ok = initAds();
  esp_task_wdt_reset();
  if (!ok) {
    Serial.printf("#EVT ADS_RESTART n=%lu FAILED retry_s=%lu\n", (unsigned long)adsStalls, (unsigned long)(ADS_RETRY_MS / 1000));
    nextAdsTryMs = millis() + ADS_RETRY_MS;
    return;
  }
  adsCommand(CMD_RDATAC);
  delay(10);
  digitalWrite(PIN_START, HIGH);
  uint32_t downMs = millis() - lastSampleMs;
  seqNo += (downMs + 49) / 50;                           // skip seq numbers -> PC fills the gap
  frameCount = 0;
  handled = drdyCount;
  lastSampleMs = millis();
  Serial.printf("#EVT ADS_RESTART n=%lu OK down_ms=%lu\n", (unsigned long)adsStalls, (unsigned long)downMs);
}

void loop() {
  esp_task_wdt_reset();
  serviceCommands();
  serviceLed();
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
      while (xStreamBufferBytesAvailable(audioSb) > 3 * need) {
        xStreamBufferReceive(audioSb, audioTmp, need, 0);
        audioDropped++;
      }
      size_t got = xStreamBufferReceive(audioSb, audioPkt, need, 0);
      if (got < need) {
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
