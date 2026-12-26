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

## Implementation 001B — locked bench exchange candidate

**RF gate remains closed.** The owner confirmed both devices bear the certification
marking and use their original supplied antennas. This identifies the hardware
but does not establish equivalence of this firmware to the certified RF controls.
Report 2504A09666E-RF (pp. 16–17, 54) records 125 kHz, 5 mW, a 922–923.4 MHz
range, emissions shorter than 400 ms, off time greater than 2 ms, hourly
limits of 360 s per channel and 720 s overall, and carrier-sense testing.
The report's engineering power setting is not a RadioLib dBm setting.
The report and product page differ in stated antenna gain. Obtain manufacturer
confirmation of the actual certified antenna/profile, conducted output, sensing
threshold/method (including calibration) and RF timing before transmitting.
Do not infer authorization from the candidate below.

001A field evidence (owner, 2026-12-26): two units displayed the expected RX-ready
screen; manual T attempts incremented denied, with submitted/done remaining zero
and no error. Windows native tests passed except optional mobile/TinyGPS tests
not run. Local commit: ea6ef79. No over-air communication was tested.

001B adds the portable BenchExchange (real AFPCore, one outstanding test probe,
no retries, local/peer IDs 101/102, random boot sequence, 4-byte diagnostic
payload, application-specific ACK, RTT from submission, last received RSSI/SNR)
and BenchPolicy. Unrelated frames are filtered before AFPCore can generate an
ACK. The simulation path handles both DATA and ACK with the same admission
policy. A matching ACK, not TX_DONE, is confirmation. This is not authentication
or proof of reading by a person.

Candidate parameters for development only:

| Control | Value |
| --- | --- |
| Maximum AFP wire length | 32 bytes |
| Estimated LoRa airtime ceiling | 200 ms |
| Chip timeout candidate | 200 ms (12800 RTC ticks) |
| Adapter watchdog | 250 ms |
| Startup and inter-admission interval | 6 s |
| RSSI observation | 10 ms minimum, max sample gap 2 ms |
| Candidate threshold | -85 dBm, uncalibrated |

Simulation reserves admission even if later TX fails. For one fixed channel,
a 200 ms emission bound and 6 s spacing would nominally limit airtime to around
120 s/hour, **if** enforced on real hardware including resets and faults.
The hardware timeout path has not been bench-validated. Sampled RSSI is not
continuous calibrated carrier sensing; RadioLib instantaneous RSSI has no
independent SPI error result. A candidate-clear observation is never a permit.
The sketch uses BenchPolicy's locked mode; CapPhy independently denies all TX.
No serial command or keyboard action unlocks either gate. An approved profile,
calibrated sensing, chip/host timing verification and failure/reboot measurements
are required before an actual RF exchange.

### Arduino IDE acceptance (both units, receive-only)

1. Power off before fitting Cap and original antenna; disconnect E220. Keep the
   existing board settings and libraries used for 001A, including RadioLib 7.6.0.
   Update the installed sketchbook copy of AFPRadioSX1262 with the complete
   repository library (avoid duplicate libraries). Open
   `firmware/examples/CardputerSX1262Bench/CardputerSX1262Bench.ino`; Verify and
   Upload from Arduino IDE. No CLI needed.
2. Check LCD `AFP 001B / TX LOCKED` and `RADIO RX READY`. Use Serial Monitor
   115200. Press 1 on A and 2 on B (or send via serial).
3. After 6 s, press S several times, at least 1 s apart. Record decision, peak
   RSSI, sample count, duration and gap. CANDIDATE_CLEAR, CHANNEL_BUSY or
   SENSE_INVALID are possible; invalid readings are deliberately not trusted.
4. Press T once on each device; verify TX REJECTED, tx_denied increments,
   tx_submitted=0, tx_done=0, ack_tx=0 and no confirmation. Try again after 6 s.
   Send ? for status. Reset and repeat. Do not inject RF for this test.
5. Record the complete logs, errors, device IDs and Arduino build result. These
   checks verify software locks and sensing diagnostics, not RF emission limits,
   calibrated receiver sensitivity, or RF delivery.

Run `python firmware/tests/run_native.py --cxx g++` on Windows after adding
MSYS2 UCRT64 bin to PATH as in 001A. The bench test includes locked DATA/ACK,
candidate admission boundaries, simulated bidirectional exchange with RTT,
no-peer timeout and watchdog fault. Arduino compile and hardware RSSI sampling
are pending; actual RF transmission remains intentionally disabled.

## Implementation 001C — OTA preflight (not yet authorized RF)

Baseline `acb139b` restores the complete library following a local move in
001B. Owner logs on 2026-12-26: Arduino RX ready, candidate-clear, 19
samples in 10200 us, max gap 570 us, peak -96/-97 dBm (screen -95);
17-byte frame estimate 51456 us; probe rejected, submitted/done/ACK TX
all zero, error zero. Windows host and vector tests passed; optional
TinyGPSPlus test not run. Do not interpret these logs as RF calibration.

### Source and release gate

Owner's report 2504A09666E-RF, 2026-02-05, pp. 5–6, 11, 16–17, 23–24,
54 and 57; certification number 211-251216, Cap LoRa-1262. Both units'
markings and original supplied antennas were confirmed by owner.
The manufacturer's [product page](https://docs.m5stack.com/en/cap/Cap_LoRa-1262)
and [generic Arduino guide](https://docs.m5stack.com/ja/arduino/projects/cap/cap_lora868)
were checked. The guide does not specify the Japan-specific transmit profile.

| Evidence | Current state |
| --- | --- |
| Certification report channels 922–923.4 MHz, 200 kHz spacing | 922.8 MHz RX-only |
| 125 kHz, rated 5 mW, measured 4.53 mW at 922.8 (report p.23) | RF output setting not established; engineering level 9 is not a defined dBm mapping |
| Antenna gain | report 2.14 dBi vs product page 3 dBi; original antenna confirmed, applicability unresolved |
| Carrier-sense verification | report p.17 uses -80 dBm unmodulated injection with antenna adjustment; -85 dBm software threshold and 10 ms sampled observation are uncalibrated |
| Burst <400 ms, silence >2 ms, per channel <360 s/h, total <720 s/h | software candidate 200 ms bound, 6 s rest; real timeout/isolation not tested |
| RF occupied bandwidth, adjacent channel and spurious limits | report-tested sample, custom firmware equivalent not established |

Request manufacturer (or qualified certification/testing specialist) confirmation
of applicable profile, actual RadioLib output setting, antenna assumptions,
carrier-sense method/calibration, time-limiting implementation and whether
custom host software is within the certified design. Do not confuse the generic
chip's output setting with actual conducted power. Do not enable RF on the basis
of a software-only estimate or clear channel.

### Changes in 001C

Every admitted attempt (DATA and ACK) now has an explicit end outcome:
cancelled before PHY start, completed, or fault. The simulation policy charges
the full 200 ms candidate maximum on admission and never refunds it, including
an RX race cancellation or failed PHY start. It will not admit another attempt
while one is in flight; rest starts at the observed end, not the originally
requested start. A late TX_DONE cannot override the host watchdog (250 ms;
code -30008), and fault latches. Arduino builds force locked mode even when
Simulation is requested. The independent CapPhy physical lock stays unchanged.

The fixed-channel theoretical bound from 6 s minimum separation is at most
601 intersecting bursts per arbitrary hour (120.2 s at 200 ms each), under
the assumption that the actual hardware bound, monotonic time and startup
quiet period are guaranteed. A saturated simulation with 200 ms duration and
6 s rest charged 116 s during one test hour. This is a mathematical/model
bound, not a persistent RF airtime meter, measured RF result, or compliance
claim; reboot/fault and real timing still require verification.

The existing CardputerSX1262Bench sketch is updated to show 001C and emits
an AUDIT line on status, with PROFILE_UNVERIFIED and counters. Rebuilding
the sketch is optional until the RF profile is established; if built, follow
001B RX-only procedure and expect zero reservations and zero TX. No new
hardware or repeated sensing test is required to close the outstanding
manufacturer question.

### OTA acceptance after evidence and reviewed enablement

- Use two units only, matching reviewed fixed profile, IDs 101/102, E220
  disconnected. No phone or fixed infrastructure; never use RF for emergencies.
- First verify bounded RF power, carrier injection veto at applicable threshold,
  maximum burst, off time, total/on-channel budget and timeout/fault/reboot
  behavior with suitable RF instrumentation or a qualified test provider.
- With permission/conditions established, one probe A->B then B->A. Wait
  until guard admits each; record submitted, TX_DONE, RX and matching ACK,
  RSSI/SNR and RTT. Turn peer off and demonstrate unconfirmed after deadline.
- Record firmware hash, configuration, hardware marking, timestamps, environment
  and failures. Actual over-air communication is still pending.
