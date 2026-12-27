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

## Regulatory gate (001 historical RX-only stage)

For the current shared radio profile, design comparison and outstanding RF/
certification checks, see [Radio Design for Operation in Japan](JP_RADIO_DESIGN.md).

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

## Implementation 001C — OTA trial

This section supersedes the preflight-only gate for the **new**
`CardputerSX1262OTA` example. The owner requested implementation within
the certified RF operating envelope, not reproduction of the certification
test's engineering mode. This is a fixed low-power *experimental* profile,
not a new certification or verified RF conformance result. Existing survey,
E220, RX-only test and preflight examples remain separate and disarmed.

| Setting | OTA trial |
| --- | --- |
| Channel / modulation | 922.8 MHz, LoRa 125 kHz |
| Nominal RadioLib TX setting | +5 dBm (3.16 mW nominal; formerly 0 dBm; actual conducted power unmeasured) |
| SF / CR / header / CRC | 7 / 4/5 / explicit / CRC enabled |
| Sync / preamble | 0x12 / 8 |
| Sensing | 250 kHz RX then 125 kHz RX, each >=10 ms, -85 dBm candidate threshold, max sample gap 2 ms |
| TX bound | chip timer 200 ms, host watchdog 250 ms, 32-byte AFP wire cap |
| Silence | >=6 s after observed attempt end; same quiet interval after boot |
| Trial limits | boots disarmed, explicit local arm, 5 min per arm, 20 reservations per boot, no automatic DATA retries |

Report 2504A09666E-RF pp.5–6, 16–17, 23–24, 54 records 125 kHz rated 5 mW,
922.8 MHz tested, burst <400 ms, off >2 ms, hourly per-channel <360 s and total
<720 s. It describes carrier-sense testing with a -80 dBm unmodulated signal.
[ARIB STD-T108 v1.4, Part 2 §3.4.2](https://www.arib.or.jp/english/html/overview/doc/5-STD-T108v1_4-E1.pdf#page=64)
describes sensing over constituent unit channels at -80 dBm and a minimum
128 us dwell; this trial does not use carrier-sense exemptions for low power
or ACK. The current trial uses the fixed channel and +5 dBm nominal power. The
selection rationale, including why 0 dBm was reconsidered, is in
[JP_RADIO_DESIGN.md](JP_RADIO_DESIGN.md). Actual output, antenna pairing, permitted configuration and effective
receiver bandwidth/threshold must be within applicable certification and
operating conditions. The earlier manufacturer's engineering level need not
be reproduced if operation is within that envelope; no manufacturer response
is assumed. No independent RF conformance certification was performed.

The two stage observations use checked SPI RSSI reads (0/255 rejected).
250 kHz nominal sensing spans the 200 kHz unit channel; normal packet RX
returns to 125 kHz, then repeats the check. Bandwidth switches temporarily
interrupt normal packet reception. Both must be clear before initiating TX.
The one-use physical permission expires at the earlier of 30 ms after
wide sensing, 5 ms after narrow sensing, and the arm deadline. Timeout IRQ
is mapped to DIO1; stageMode then SetTx(12800) prevents an unlimited TX
timeout. A stale condition or SPI/PHY error denies or faults; no manual
setting bypasses the sensing/pacing guard. Timing and sensing margins are
engineering choices, not calibrated detector results. Source: [RadioLib 7.6.0](https://github.com/jgromes/RadioLib/tree/7.6.0)
and [SX1262 datasheet](https://cdn.sparkfun.com/assets/6/b/5/1/4/SX1262_datasheet.pdf)
(SetTx timeout, 15.625 us tick). The 6 s spacing and 200 ms bound are
conservative; 20 admissions charge at most 4 s in one boot. Reboot is
not a way to bypass the quiet interval. No stored location or private payload.

### Bench acceptance (Arduino IDE, new sketch)

1. Copy, never move, the updated AFPRadioSX1262 directory into the existing
   Arduino sketchbook libraries. Verify and upload
   `firmware/examples/CardputerSX1262OTA/CardputerSX1262OTA.ino` on each unit.
   Keep RadioLib 7.6.0 and original antennas, with E220 disconnected.
2. Boot both; select 1 (101) on unit A and 2 (102) on B. Screen DISARMED,
   RX READY. T before arm must not send. S reports WIDE and BENCH; if invalid
   or busy, don't force transmission. TX counters zero at this point.
3. RF trial is conditional on applicable certified operating conditions;
   verify actual power, sensing performance and timing using appropriate
   RF instrumentation/controlled test environment as needed. This implementation
   is ready for an initial exchange but host tests alone do not validate RF.
   Do not operate if these conditions cannot be met.
4. In the appropriate environment, A arms each unit for up to five minutes.
   T on unit A requests one test probe (101->102). Expected A TX_DONE, then
   ACK RECEIVED; B shows received=1 and ack_done=1. Record both logs,
   RTT/RSSI/SNR. Wait at least six seconds after the last TX before reverse
   direction T on B. The guard automatically defers busy/resting channels.
5. When ready, turn B off (or disarm using X), T on A and wait for the
   20-second ACK timeout once submitted. Expect UNCONFIRMED, not delivered.
   X disarms; a current bounded packet can finish, no further admission.
6. Stop on PHY fault (including -30009 stale sensing before SetTx,
   -30008 host watchdog), invalid sensing repeated, or unexpected TX.
   Record logs, do not weaken controls to obtain a successful result.
   No emergency communication use.

11 host bench scenarios, two embedded-policy (host macro) scenarios, original
six SX1262 regressions, and baseline core/E220/UTC regressions tested. Arduino
compile, measured power, carrier detector response and actual on-air trial
remain to be verified.

## Implementations 002–006 — standalone messaging and real GNSS

The new `CardputerMobileMessaging` sketch is separate from the survey and OTA
diagnostic sketches. The operator confirmed a bidirectional OTA bench exchange
on both units after arming (001C), the three-view functions (002–004), and
elimination of flicker (Rev.1). The operator confirmed 005 could be used
by a child with coaching; independent use has not been demonstrated.
006 integrated real GNSS. The operator reported an outdoor trial with
unexpected disarming and difficulty sending free text after a preset. No
logs were available for that first trial. 006 Rev.1 added SD observability and corrected the known trial expiry and ambiguous send UI. The supplied Rev.1 sessions show an ACK timeout and later independent send; the wait during normal fragment pacing and recovery from unconfirmed delivery were difficult to understand. Rev.2 addresses these with explicit wait phases, manual retry, automatic position sharing and a north-up trail view. The operator reported successful Rev.2 outdoor use, with a remaining usability problem: earlier, distant trail points prevented zooming in when approaching the peer. Rev.3 uses a stateful radius based solely on current peer distance and starts radio and position sharing after node-ID selection. Rev.4 responds to outdoor feedback from two children: audible message notices, faster relative-position updates and zoom, and kana selection without alphabet knowledge.
It keeps the OTA profile, sensing, burst limit, ACK pacing and hardware
fault handling. No E220, internet, Wi-Fi, smartphone or fixed node is
needed; microSD is required for transmitting in this app. Actual GNSS is optional
for messaging; the existing survey remains untouched. This app is a trial, not an emergency
communication or production privacy/security system.

| Implementation | View | Features |
| --- | --- | --- |
| 002 | 位置 (Position) | Own and peer coordinates, fix state, age, distance, north-up relative bearing, altitude difference, explicit send/consent |
| 003 | メッセージ (Message) | Addressed preset and free text, Japanese display, romaji hiragana / ASCII editor, last six incoming/outgoing messages (RAM), fragment ACK progress |
| 004 | 設定 (Settings) | Local/peer IDs, radio arm/disarm, quota, SIM scenario, sharing permission, input mode, counters |
| 005 | UX across the three views | Child-readable hiragana, explicit numbered choices and send preview, color-coded self/peer and receipt status, unread indicator, distance-first position screen, details on demand |
| 006 | GNSS and acceptance | Actual GNSS fix, UTC at acquisition, age, optional same-epoch altitude; explicit GPS/SIM switch resets position-sharing permission; no mixed-source geometry |
| 006 Rev.1 | Observable field trial | SD session logs, explicit lasting arm in messaging mode, send-intent separation and refusal reasons |
| 006 Rev.2 | Field usability | 30 s automatic position sharing, own/peer age and five-minute north-up trails, wait reason/countdown, explicit retry, stable message status, deliberate SD closure |
| 006 Rev.3 | Approach usability | Hysteretic bidirectional radar zoom, clipped trails, default ON after node selection, radius-change diagnostics |
| 006 Rev.4 | Child usability | Audible message notices, 15 s target position cadence, immediate 85/75% zoom, 50-on keyboard and explicit preview |
| 006 Rev.5 | Radio profile review | +5 dBm nominal setting, source-derived power logging and [radio design evidence](JP_RADIO_DESIGN.md); other radio controls unchanged |

### Install and operate (Arduino IDE)

Use the same verified 001C board settings, library versions and appropriate
operating conditions. Rev.5 requires `AFPMobileMessaging` (0.1.2, unchanged from Rev.4) and the updated `AFPRadioSX1262` (0.1.1) in the Arduino sketchbook. If updating, use PowerShell Copy-Item, not move/drag-and-drop. AFPCore is unchanged.
Insert a writable microSD (FAT32 previously used for surveys) before power-on.
No automatic format or deletion. Do not delete or move
repository libraries.
Open `firmware/examples/CardputerMobileMessaging/CardputerMobileMessaging.ino`.
Select the same Cardputer board, Verify, then upload to both units. Serial
Monitor uses 115200 baud. Optional CLI target: `sx1262-mobile-messaging`.
Japanese rendering uses M5GFX's built-in lgfxJapanGothicP_12 font.
The 002–004 Rev.1 static display and communication and 005 guided use were
verified by the operator. 006 retains the color palette. Color
reinforces text labels: blue=self, gold=peer, green=confirmed/enabled,
yellow=unconfirmed/stale, coral=rejected and lavender=simulation/settings.
Do not infer communication state from color alone.

The display is composed in a single persistent 240×135 RGB565 M5Canvas
(64,800 bytes). The live LCD is never periodically cleared. Only events or
changes in visible time-dependent values (position age, moving/frozen fix,
notice expiry, message wait countdown) schedule composition, at most once per 100 ms and not during
active TX. A 64-bit fingerprint per scanline (1,080 bytes, non-cryptographic)
identifies changed rows; adjacent changed rows are transferred together with
LCD clipping and a DMA wait. Identical frames produce no LCD transfers. If
the canvas cannot be allocated, the firmware reports a one-time error and
does not start the radio. Serial `UI canvas=... renders=... pushes=... rows=...`
reports cumulative offscreen compositions, LCD transfer runs and transferred
rows; query with `?` to check idle behavior. The first frame transfers all
135 rows.

- On each boot, choose **1** (ID 101, peer 102) or **2** (ID 102, peer 101).
  Select different IDs; settings and history are not persisted.
- **Tab** cycles ばしょ (Position) → メッセージ (Message) → せってい
  (Settings) → Position, preserving the current message page and draft.
  Fn+B returns to the message inbox. Position/settings details close on Tab. The header shows GPS (real) or SIM (practice) and local radio ON/OFF. The ! on
  the message tab indicates the most recent incoming message has not been
  displayed locally; it is not an authenticated read receipt.
- Position emphasizes distance and a north-up radar. Blue = own track; gold = peer snapshots connected by dashed lines (not the actual route). Both use up to five minutes of samples, bounded to 60 points per track, with 5 m display-only movement filtering and gaps on invalid fixes/source change. North is up, not the device heading. Range is the labelled radius (10, 20, 50, 100, 200, 500 m, continuing 1/2/5 decades). Only the current peer distance controls it. Initial and outward changes fit the peer within 85% of the radius; inward changes occur immediately when both fixes are fresh and distance is within 75% of a smaller radius. Old trail segments are clipped to the circle rather than controlling radius. Stale or missing/mixed-source fixes stop shrinking. GNSS error limits fine search; the 10 m scale is not a precision claim. No compass or map tiles. The own/peer age is always visible on the main view when known. **D** switches between
  the simplified view and exact coordinates, age, bearing, height difference
  and source timestamp; **D** in Settings shows radio details. Main Position
  labels distances as practice values only in SIM. No-fix values show dashes,
  and stale values are labelled even when retaining their last coordinates.
- In Settings, **A** arms, **X** disarms; **Fn+A / Fn+X** are global shortcuts
  (hold Fn before the letter). Both participants must be armed to exchange
  app DATA and ACKs. Rev.3 selects the node using 1/2, then attempts the existing arm procedure once and enables sharing only on success. No arm or transmission before identity choice; the boot quiet period and all existing admission gates remain. Manual X and faults are not followed by automatic rearm during that boot. Rev.1 does not expire the arm after five minutes or
  disarm at 20 attempts. Manual X, detected logger failure, radio/policy
  fault and power cycle stop further admission; already-started bounded TX
  cannot be recalled. An unavailable SD prevents arming. The app rejects
  incoming DATA while disarmed. An hour budget exhausted by admissions
  returns Busy rather than disarming.
- **S** in Position or Settings toggles outgoing position-sharing permission.
  Default ON after successful startup arm; switching source using G still resets sharing to OFF (separate consent). When sharing and armed, a snapshot is scheduled about every 15 s, first due after 1 s (101) or 8.5 s (102); this is not time synchronization. Busy periods defer rather than accumulate updates; automatic admission only when idle, including ACK queue and quiet period. **Enter** in Position requests a current snapshot and postpones the next automatic request by 15 s. No-fix/stale snapshots explicitly communicate unavailable/old position. Confirmed manual message/retry preempts a pending position transaction, without aborting an already-started physical TX. No change to RF guards. Turning sharing OFF cancels an outstanding
  position transaction; an already started bounded transmission cannot be
  recalled. Message sends do not depend on position-sharing permission.
- **G** in Settings switches GPS ↔ SIM (boot defaults to GPS). Changing
  source turns sharing OFF and cancels queued position DATA; a transmission
  already started cannot be recalled. The local GNSS UART operates in both
  modes. A received position carries its source: GPS and SIM cannot produce a
  distance/bearing together. Peer snapshots remain explicitly source-labelled.
- **GPS** uses the Cap GNSS UART2 (RX 15, TX 13, 8N1; 115200 first, then
  alternating 9600/115200 every 5 s until a checksum-valid supported NMEA
  sentence is recognized). This reuses the existing survey wiring/baud
  conventions, does not send configuration commands, and does not change RF.
  The messaging-specific bounded RMC/GGA decoder is separate from the
  survey's TinyGPSPlus/UTC holdover: a position must carry its own RMC date
  and UTC second rather than an extrapolated current UTC. GP/GN/GA/GB/GL/BD
  talkers are supported.
  Year interpretation is 2000–2099; leap-second values and invalid dates
  are not encoded. A matching GGA second, coordinates (within 1e-5 degrees)
  and arrival within 2 s permit optional MSL altitude rounded to metres.
  Unsupported or corrupt NMEA does not renew the fix. No reception yet is
  labelled まち; explicit RMC invalid or GGA quality zero clears position;
  silent input retains the last fix with increasing age, STALE at 30 s.
  Repeated/backward RMC times do not freshen a fix (receiver time correction
  backwards may require reboot). UTC is displayed as HH:MM:SSZ and date in
  D details (self/peer order). No absolute coordinates, real relative
  distance/bearing, text, or exact UTC are printed to Serial. Selected-source
  own samples and received snapshots (including coordinates and UTC)
  are recorded on the private SD; do not publish them without anonymization.
  Manual and scheduled sends transmit the selected snapshot, including unavailable or
  stale states, with GPS provenance. Receipt is not live tracking.
- **M** (SIM only) cycles STATIC → MOVE → NO FIX → FREEZE → STATIC. SIM uses fabricated
  points A (35.00000, 138.00000, 500 m), B (35.00100, 138.00200, 520 m).
  They do not represent the operator's actual location. STATIC expected
  distance about 213–214 m, A→B bearing about 59°, altitude difference +20 m.
  MOVE changes once per second, FREEZE retains last sample and ages it;
  NO FIX transmits an explicit unavailable sample. Timestamp is simulated
  seconds since sender boot, not UTC. Peer age is source age plus local
  time since receipt (transport/scheduling delay not measured); at 30 s
  it is STALE. The radar is geographic north-up, not device heading.
  Never infer device heading or a live position from a stale snapshot.
- Message opens on the inbox/history page. **1** opens six numbered presets,
  **2** opens the 50-on keyboard, **3** opens the physical-keyboard editor, **4** cycles older history. The preset
  list uses **1..6** to open a separate preview; **0** goes back to the list
  or inbox. Only **Enter** on a preview or the physical-keyboard editor requests a message send. Enter in the 50-on grid selects a character/action, never sends.
  Enter on the inbox/list does not send and now explains why; awaiting
  receipt is identified separately from a new send request. When a prior
  message transaction is active, the inbox, preview and editor show a wait reason (radio rest, queue, TX or ACK), acknowledged fragments and seconds to the relevant boundary. Automatic position traffic does not replace the selected message status; ACK timeout is distinct from radio rest. A blocked send retains the draft. Simultaneous printable
  keys, Tab, Fn or Delete cannot confirm a send; the rejection is logged. Fn+P and Fn+1..6 remain shortcuts for list
  and direct preview. Preset selection never changes an existing free draft. On the inbox, select an unconfirmed or rejected outgoing message (4 cycles history), then press **R** to explicitly retry that same message, or **2** or **3** to write a new one (1 for presets). Retry is never automatic; the selected message keeps its logical ID and gets fresh wire sequences. Retry may itself be unconfirmed.
- The 50-on grid is operated by the marked arrow keys: plain ; (up), . (down), , (left), / (right); 1–9 and 0 jump to columns. Enter selects. The bottom row provides voiced/semi-voiced cycling, small kana, long vowel, space, back and send preview. Del erases, 0 on preview returns to the grid, Fn+B returns to inbox; the draft is shared with the physical editor. Enter on the send preview is a separate confirmation. No kanji conversion or alphabet knowledge is required for kana input.
- Sound defaults ON; B in Settings toggles it. Two ascending tones = new complete message, one high tone = confirmed delivery, two low tones = unconfirmed or rejected message transaction. No sounds for position traffic, partial fragments or duplicate complete messages. A bounded queue defers tone start while physical TX or pending RX is present; alerts can be dropped if the queue fills, never block radio or SD. Muting clears pending alerts.
- The physical editor defaults to romaji hiragana. Example: type `konnichiha` to get
  こんにちは. **Fn+J** switches ASCII/JP (also **J** in Settings), **DEL**
  deletes one character or pending romaji letter, **Fn+C** clears the draft,
  **Fn+B** returns to the inbox while keeping the draft. **Fn+H** opens and
  cycles history. Supports common syllables, small kana, voiced kana,
  punctuation and UTF-8-aware backspace; no dictionary/kanji conversion.
  Editable text remains capped at 48 UTF-8 bytes (16 typical Japanese
  characters or 48 ASCII characters), with the byte count shown.
- Preset labels use simple hiragana on the 005 screen, including history:
  1 わかりました, 2 いま むかっています, 3 ここで まっています,
  4 ぶじです, 5 きゅうけいします, 6 かえります. Original preset codes
  and text (了解しました, 今向かっています, ここで待っています, 無事です,
  休憩します, 帰ります) remain unchanged; older nodes retain their original
  display. No new transport or AFP packet type; retry extends the application payload. Send states are shown as text:
  じゅんびちゅう, おくっています, かくにんちゅう, とどいた,
  とどいたか わからない, おくれなかった. An ACK indicates app reception,
  not a person reading the message.
- Serial **?** prints radio/APP/ACK counters, GNSS baud/NMEA count/fix state/
  age/time validity, and available RSSI/SNR. Relative metrics are logged only
  for SIM. The SIM relative metrics are not real observations.

### Application payload and receipt semantics

AFPCore packet/header format and application payload remain unchanged. Rev.5 changes only the nominal RF power and its reporting in the shared SX1262 profile; all other radio guards remain unchanged. 13 bytes
for the AFP header, max 19 app bytes (32 wire bytes). Tags and encoding:

| Tag | App payload | Wire size |
| --- | --- | --- |
| D1 | tag, flags (valid/SIM/alt/time), latitude and longitude signed E7 LE, altitude signed m LE16, source seconds LE32, age seconds LE16 | 31 |
| D2 | tag, preset index 0–5; retry only: append original logical ID LE32 | 15 / 19 |
| D3 | tag, logical message ID LE32 (initial sequence), high nibble total fragments / low nibble index, 1–13 UTF-8 bytes (non-final fragments exactly 13) | 20–32 |
| D4 | ACK payload: tag, original DATA tag; AFP header sequence identifies the fragment | 15 |

Only addressed packets from the configured peer are considered. Valid text is
checked on reassembly; receive history is updated only on a complete message.
At most one outgoing app transaction and one partial incoming assembly; up to
four fragments, with 45 s assembly inactivity timeout. Each next fragment is
queued only after matching application ACK for the preceding fragment. No
auto-retry. Manual retry restarts at fragment zero with fresh consecutive wire sequences. The receiver validates contiguous wire sequences within each assembly and retains the most recent 64 completed logical message IDs per boot (shared bounded cache for text/preset); duplicate logical IDs are acknowledged but not displayed again. Ordinary initial messages preserve earlier formats; update BOTH units to Rev.2 before retrying. Duplicate suppression is not persistent across reboot or cache eviction. At rest, guard pacing is at least 6 s after each attempted TX
(including ACK); a four-fragment message can take around 20 s or longer.
Queued fragments expire after 15 s without admission; submitted fragments
have a 20 s ACK timeout. QUEUED, SENDING, WAIT ACK and DELIVERED are separate;
UNCONFIRMED means at least one transmission was submitted but the full
transaction was not acknowledged. REJECTED means no submission was observed.
A delivery ACK means the peer app accepted the packet(s), not that a person
read the message. IDs are addressing, not authentication; traffic is not
encrypted. No offline persistent inbox, automatic retry, broadcast, or map tiles.

The original diagnostic BenchMode::Trial retains five minutes and 20
reservations per boot. Only this app opts into BenchMode::FieldTrial; both
policy and PHY require a successful arm, requested once after identity selection in the mobile sketch or manually using A, retained until manual or fault stop. Other sketches keep their existing behavior.
A rolling monotonic-hour window admits at most 600 reservations, charging
the full 200 ms per accepted admission, including cancelled and failed
attempts, ACK and DATA alike. The existing 6 s post-attempt quiet period,
32-byte cap, wide/narrow channel sensing, 200 ms hardware TX bound and
watchdog remain unchanged. This rolling budget is in RAM; the original
boot warmup remains. Neither simulated tests nor these bounds establish
regulatory compliance. Do not reboot or re-arm to circumvent controls.

### Private SD diagnostics

The boot creates a unique `/messaging/<boot-id>-<suffix>/` directory;
the radio and SD share SPI (GPIO 40/14/39; distinct NSS=5 and SD CS=12).
The SD bus is initialized before any arm. Application callbacks only queue
bounded rows (48 entries, 320 bytes each), and the main loop writes at most
one queued row outside TX and when no receive IRQ is pending. Each write is
flushed. A short write, missing card at mount, or queue overflow latches
failure, displays SD error and disarms before more DATA/ACK can be admitted.
An already-started transmission cannot be recalled. Flush is not an
atomic/power-loss guarantee (ESP32 File::flush returns no result). Some
media errors or card removal may only be detected at a subsequent write.
The SD call itself can block while receiving; shared-bus latency must be
measured on device. No mount retry, format or overwrite. To end a session press F in Settings. It disarms, disables sharing, stops new samples, drains queued records outside TX and closes the files; a successful close writes complete.json. Wait for ログ おわり / でんげん OFF OK before power-off. A write failure never intentionally sets a completion marker; absent/invalid marker means no verified deliberate closure. This is not an atomic storage guarantee. Reboot to start a new session; power off before card removal.

| File | Contents |
| --- | --- |
| session.json | firmware/profile, boot ID, reset reason, limits and nominal configured power (not measured); selected ID is recorded in IDENTITY event |
| events.csv | local ms, view/page, selected node, arm/share/mode, application state, outgoing tag/id/sequence, ACK progress, draft byte count and pending romaji length, numeric event arguments, RTT, readable view/page/delivery names, GNSS fix UTC and its age (not inferred current UTC), wait reason and remaining ms |
| radio.csv | core lifecycle events, RX/TX completion, source/destination/sequence/kind, application tag where observed, bytes, RSSI/SNR when observed, policy decision, errors, reservations and estimated airtime |
| track.csv | selected-source snapshot at 1 Hz, fix flags, age, UTC or SIM second, E7 coordinates, altitude and recent GGA satellite count when available |
| peer_track.csv | each accepted position snapshot including reported age at arrival; no interpolation or fabricated satellite count |
| complete.json | explicit successful drain/close marker, absent on abrupt shutdown |

Rev.4 adds NOTIFY_EVENT (a=1 received/2 delivered/3 failed, b=queued), NOTIFY_TONE (a=kind, b=driver accepted), SOUND_MODE, INPUT_PAGE, KEY_KANA and KANA_SELECT. No typed text or selected character is stored. Rev.3 adds AUTO_DEFAULT_REQUEST, AUTO_DEFAULT_ON/BLOCKED and RADAR_SCALE_INIT/EXPAND/SHRINK/RESET; radar events record old/new radii in metres in a/b. Events are monotonic milliseconds from boot, not wall-clock time. Use
IDENTITY, source/destination and sequence IDs to correlate both devices;
track timestamps and utc_fix_s provide the actual GNSS fix UTC when valid; utc_fix_age_s identifies the age at event time. These are private and not an extrapolated event timestamp. View codes 0/1/2 = position,
message/settings; page 0/1/2/3/4/5 = inbox/presets/preview/compose/kana/kana preview;
send intent 0/1/2/3 = none/position/preset/text; delivery codes 0..6 =
idle/queued/submitted/tx_done/delivered/unconfirmed/rejected. SEND_REQUEST
argument a records intent. KEY_ENTER a is Tab/Del/Fn bitmask (1/2/4), b
is word count; printable editor contents are never recorded. GNSS_STATE a
is baud, b low byte fix state, bit 8 NMEA detected. POLICY a is decision
enum, b reservation total; radio.csv also stores decision names.
Radio tag means DATA type (or acknowledged type for ACK) when seen in wire
metadata; zero means unavailable. Core event rows share packet identifiers
but may lack tag, bytes or RF metrics. A missing RX record is not proof
of loss: log failure, restart, or incomplete collection may also explain it.
SD coordinates and timestamps are private even when sharing permission is
OFF; SIM records practice points. Message body and literal typing are not
logged. Collect session.json/events.csv/radio.csv from both devices for
send/arm diagnosis; use track files only when needed and with consent.
`python firmware/tools/analyze_mobile_logs.py <dir-A> <dir-B>` summarizes
operational logs without including track coordinates or text. Rev.5 sessions use firmware ID M01-006-Rev5 and power_dbm=5; earlier revisions remain readable and retain their recorded power. Serial status also prints the nominal setting.

### Acceptance sequence

1. Insert microSD in each device; verify SD OK and independent boot folders.
   Before choosing IDs: both LCDs render the node selection page; peer unavailable, both counters zero. Enter must not transmit. Choose different IDs; on healthy units radio and sharing are immediately enabled (physical TX remains subject to guard timing). Tab cycles all 3 views. Verify X or S OFF is not automatically reversed.
   Check that the view and primary key names are understandable without the manual.
2. Indoor practice: use G in Settings to select SIM on both, then switch Position, S on both (source change resets consent). Wait for staggered automatic updates; B shows A's SIM distance and relative direction. Verify both ages refresh about every 15 s when idle; Enter is optional. Try MOVE and confirm the blue trail and dashed gold observed points. A should show ~213–214 m; D reveals ~59°, +20 m.
   Verify Rev.5 Serial status and session.json show nominal power 5 dBm; this
   checks configuration/logging only, not RF power. Use the new profile for
   field tests only under the appropriate verified operating conditions.
3. S off on A; Enter must not queue TX. M until FREEZE (ふるくなる); observe
   ふるい after 30 s. Switch to NO FIX (ばしょなし) via the cycle and explicitly
   send (after S on). The peer must display なし and no distance/bearing.
4. On Message, 1, 1, then Enter: preview must appear before any transmission;
   B shows わかりました; A progresses to とどいた 1/1. On Message, 3, type
   `konnichiha`, Enter: B displays こんにちは (15 UTF-8 bytes, 2 fragments);
   A shows とどいた 2/2. Reverse direction with short ASCII (Fn+J). Test
   returning from editor without losing the draft, preset preview cancellation,
   and the new-message ! while on another view. Wait for the previous exchange
   to finish before the next request.
5. Disarm B, send a preset from A; A eventually とどいたか わからない, B sends
   no ACK. With both armed again and no pending queue, select the failed message and press R. Verify one history entry per logical message, and 2 or 3 can start a new draft. Observe countdown during ACK wait and consecutive fragment quiet periods.
   Press X on both after trial; check no further submissions.
6. After any notice expires, leave each static view idle; no visible flicker.
   Query serial `?` twice 15–30 seconds apart: on Message and Settings,
   all three UI counters must remain unchanged. On Position, peer age or
   simulated movement may change; only the changed rows should transfer.
   Change views, edit/delete text, open/close presets, and confirm notice
   expiry and stale/frozen fixes without blanking the display.
7. Outside with the two Cap units and clear sky, select GPS on both (G in
   Settings or reboot); G resets share OFF, while reboot and ID selection default ON. Check `?` for NMEA counts and real FIX, and D for coordinates and
   UTC. Compare with known landmarks without publishing private locations.
   If waiting/no fix persists, record baud/NMEA count and environment;
   messaging must still work. If only one endpoint is in SIM, previously
   received GPS/SIM snapshots must not yield relative geometry. In GPS on
   both, verify radio and share ON (manually enable if source was switched); wait for automatic snapshots each direction,
   check receipt/ACK, GPS, distance and age. Walk apart, then return toward one another; verify radius increases before the marker exits and shrinks immediately on a fresh pair of fixes passing the inward threshold even if long trails remain. After at least 30 s without
   another peer snapshot the peer becomes stale. S off and G changes must
   prevent further position sends. Stop TX using X; repeat a short message
   after rearming with USB, smartphones and fixed infrastructure disconnected. Record
   the number of attempts, confirmed/unconfirmed, environment and failures.
8. On Message, 2: select kana using arrows and Enter, try voiced/small kana and Del, then choose おくる and confirm on the preview. Verify sounds on the Position view for complete messages and for delivery/failure, never for automatic positions; B in Settings mutes.
9. Press F in Settings on both, wait for ログ おわり, then power off. Recover both SD folders and record both logs and note any display/font, keyboard, timeout, policy
   or RF issues. A screen snapshot is useful. Do not publish private content.
   If PHY fault appears, stop and inspect logs rather than bypassing controls.

Native tests cover bounded SD logging with mocked storage, field arm
and rolling budget, send intents and ACK timeout/recovery, plus real GPS RMC/GGA checksums, UTC calendar/rollover, fix
freshness and altitude association, real position DATA/ACK and source/consent
changes, and the 005 UI states, explicit preview/confirm, draft
retention, unread/history, text fitting and bounds with a host font model,
plus Rev.1 idle/partial display, SIM codec, freshness, negative coordinates, geometry,
romaji/UTF-8, compact presets, bilateral message and position exchange
through AFPCore and fake SX1262 PHY/real policy, lost fragments/ACK, disarm
and foreign/invalid packets. Embedded policy and previous regressions stay
in the runner. Actual GNSS UART/RF/SD coexistence, Arduino IDE build, SD latency and
new UX need device verification. Rev.2 native tests also cover automatic scheduling, trail projection/expiry, retry identity and final ACK loss with deduplication, position preemption, and deliberate SD close. Rev.3 tests also cover one-shot startup defaults, arm denial, two-way radius changes, threshold jitter, stale/mixed-source gating and circle clipping. Rev.4 native tests also cover kana selection/preview, byte limit, notification queue and message-only event counts, and immediate inward zoom. Rev.5 verifies fixed power/unchanged guard constants and log metadata; the revised output has not been measured. Persisted settings/history, expanded
IME and independent child use remain future work. An adult should prepare
and arm each device and teach the child the basic operations. Outdoor
demonstration, anonymized results and publication are still required for
M01 completion. Do not rely on this prototype for emergency communications.
