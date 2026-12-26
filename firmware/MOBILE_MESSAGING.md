# AFP Mobile Messaging — M01

## Purpose and scope

Two Cardputer-Adv + Cap LoRa-1262 portable nodes will exchange addressed Japanese/English messages and mutual GNSS positions without smartphones, internet or fixed infrastructure. The position, message and settings views are subsequent app requirements. E220, relaying, voice and survey coexistence are out of scope for M01.

Implementation 001 is the **radio foundation and receive-only diagnostic**. It does not establish an over-air link yet. The existing field survey is unchanged.

## Radio boundary

- The portable `AFPRadioSX1262::Adapter` (namespace `afp::sx1262`) implements the existing `afp::Radio` contract. A complete AFP wire frame is one LoRa packet; no E220 prefix, no fragmentation. Its codec ceiling is 200 bytes, not an authorized RF packet-size limit.
- `Accepted` means admission, `TxDone` means hardware TX_DONE, and AFP ACK means peer AFP receipt. Do not conflate these. SNR/RSSI (float, dB/dBm) are per received packet; invalid measurement is flagged. AFPCore's existing metadata remains integer RSSI.
- Half duplex, cooperative poll, RX rearm after TX/RX, bounded receive buffer, latched fault with reset on hardware failure/timeout. No automatic retries. Real PHY TX and a policy hook exist but the supplied diagnostic locks TX at both boundaries. No command, ACK or setting enables it.
- The native test pairs real AFPCore nodes through a fake PHY; the sketch does not instantiate an AFP node that generates automatic ACKs. It only inspects valid received AFP frames and prints metadata, never body/coordinates.
- AFPCore already supplies DATA/ACK, optional ACK payloads, queue and addressing. It drops duplicates before enqueuing another ACK and ignores late ACKs after expiry; application-level delivery validation/retry semantics need separate T03 design/tests. No changes to AFP wire format in 001.

## Board and profile

Cardputer-Adv / U214, not original Cardputer or Cap LoRa868. Attach the supplied appropriate antenna before applying power; do not attach/remove the Cap live. This test does not mount microSD, start GNSS or operate external Grove/E220. The official pin map specifies:

| Role | GPIO |
| --- | --- |
| NSS / IRQ / RESET / BUSY | 5 / 4 / 3 / 6 |
| SPI SCK / MOSI / MISO | 40 / 14 / 39 |
| microSD CS (held high) | 12 |
| Cap IO expander I2C SDA / SCL | 8 / 9 |
| PI4IOE5V6408 address / antenna switch | 0x43 / P0 high |

Sources: [Cap LoRa-1262](https://docs.m5stack.com/en/cap/Cap_LoRa-1262), [M5 Arduino Cap example](https://docs.m5stack.switch-science.com/en/arduino/projects/cap/cap_lora868), [RadioLib 7.6.0](https://github.com/jgromes/RadioLib/tree/7.6.0). The diagnostic chooses 922.8 MHz, 125 kHz, SF7, CR 4/5, sync 0x12, preamble 8, explicit header by library default, CRC enabled, 3.0 V TCXO and LDO per manufacturer example. These are diagnostic settings, not certified transmission settings. The -9 dBm parameter configures the radio during initialization but no intentional packet TX is enabled.

## Regulatory gate (not cleared)

Japan report No. 2504A09666E-RF, dated 2026-02-05, for model Cap LoRa-1262 associated with certification 211-251216 was reviewed from the owner's copy. It documents tested channels, rated power, antenna assumptions, carrier sensing and airtime restrictions. The manufacturer's product page lists a different antenna gain from the report; the installed antenna, model and certification marking must be checked. The report does not establish that arbitrary custom RadioLib firmware reproduces the tested RF control behavior. The report itself is not distributed here.

Before enabling TX, confirm certification scope, antenna, exact profile, carrier sense method/threshold/duration, maximum emission duration, off time and rolling airtime limits. Implement and independently test these constraints for all attempted packets including ACKs, timeout/fault/reboot behavior. CAD alone is not evidence of compliant carrier sensing. References: [ARIB STD-T108](https://www.arib.or.jp/kikaku/kikaku_tushin/desc/std-t108.html), [MIC certification search](https://www.tele.soumu.go.jp/giteki/SearchServlet?pageID=js01). No TX permit is asserted by 001; do not remove the lock.

## Build and bench test

Use the existing firmware environment (ESP32 core 3.3.7, M5Unified 0.3.1, M5GFX 0.3.1, M5Cardputer 1.1.1, TinyGPSPlus 1.0.3). The new opt-in target adds RadioLib 7.6.0; default survey build targets are unchanged.

```powershell
arduino-cli lib install RadioLib@7.6.0
python firmware/tools/compile.py sx1262-rx
arduino-cli board list
```

Use the appropriate COM port below, closing monitors before upload. No erase-all-flash; the original survey binary can be restored.

```powershell
$fqbn = "esp32:esp32:m5stack_cardputer:FlashSize=8M,PartitionScheme=default_8MB,PSRAM=disabled"
arduino-cli upload --fqbn $fqbn --port COM3 --input-dir firmware/build/sx1262-rx firmware/examples/CardputerSX1262Test
arduino-cli monitor --port COM3 --config baudrate=115200
```

1. Antenna installed; E220 disconnected; optionally remove SD with power off. Connect and upload to node A. At boot the LCD should say `AFP SX1262 001`, `TX LOCKED` and `SPI/RX READY`. Failure is explicit: do not try to send.
2. Send `?` (serial monitor at 115200): expect state=RX, tx_policy=NONE, tx_submitted=0, tx_done=0. RX-ready confirms initialization and receive command admission only, not sensitivity or reception.
3. Send `T` three times: expect TX BLOCKED each time, tx_denied increments, tx_submitted and tx_done remain 0. This is a software rejection test, not a spectrum measurement.
4. Repeat on node B. Leave each running 30 seconds, check status, reset, repeat. Record exact device marking, antenna label (if any), build version, init state, errors and logs. Do not deliberately transmit from either node in this stage.
5. If initialization fails, record serial error code. -30001 indicates I2C switch setup failure; library errors retain original codes; -30002/-30003 indicate packet IRQ/length rejection and -30004 denies physical TX. Check attachment/board version/antenna and existing Cap hardware with power off; do not swap to an unverified radio profile.

After the gate is cleared, the next bench stage will use IDs 101 and 102 with a matching reviewed profile: explicitly send DATA from A to B, B to A, observe TX_DONE and matching AFP ACK, return to RX, record RSSI/SNR and absence of ACK when peer is off. No automatic repeated traffic. This is a planned test, not implemented/observed by the receive-only sketch.

## Evaluation

`python firmware/tests/run_native.py` includes `test_sx1262` and the original targets. Tested in the implementation environment: six SX1262 scenarios with g++ C++11 warnings-as-errors, ASan/UBSan (leak detection disabled because runner cannot use LeakSanitizer); core/survey, E220, E220 integration and UTC clock regression binaries passed. No Arduino CLI or ESP32 toolchain was available here: hardware build, RF tests, complete native suite (including vector checker and TinyGPS), Python regression and SD/GNSS coexistence remain unverified.

M01 radio milestone is not yet met. Do not rely on experimental messaging for emergencies.
