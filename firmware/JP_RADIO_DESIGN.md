# Radio Design for Operation in Japan

## Scope and status

This is the engineering rationale for AFP's experimental direct SX1262 link on
Cardputer-Adv with Cap LoRa-1262 (U214), using the supplied antenna. It is not a
certificate, a legal opinion, or a declaration of conformity. The same fixed
profile is used in the OTA bench and mobile messaging examples; the E220
transport and existing survey firmware are not changed. The receive-only
diagnostics remain locked against TX. This document owns the current radio
design; [Mobile Messaging](MOBILE_MESSAGING.md) describes application operation,
historical experiments and acceptance procedures.

The research objective is modest: addressed text/position exchange with
predictable, limited RF occupancy, not maximum range or throughput. Both
devices have been reported by their owner to carry the Japanese conformity
marking and to use the supplied antennas. Earlier 0 dBm firmware exchanged
messages outdoors. The 5 dBm configuration has subsequently compiled and uploaded successfully
(27 December 2026); field acceptance is ongoing. Do not use this experiment
as an emergency communication system.

## Evidence and applicable conditions

Three different things must not be conflated:

1. Applicable Japanese radio technical requirements, including frequency,
   power, occupied bandwidth, unwanted emissions, carrier sense and timing.
2. The actual scope of the module's certified construction design and its
   associated antenna/configuration. A public test report describes tests of a
   sample; it is not necessarily the complete approved design or a list of all
   permitted settings.
3. The behavior of our host program and radio hardware. A register setting or
   host test is not a measurement at the antenna connector.

The product's Japanese conformity number is **211-251216** (mutual-recognition
construction design certification, 12 February 2026, M5Stack Technology).
The [public record](https://fccid.io/giteki/211-251216) mirrors the MIC entry:
F1D, eight 200 kHz-spaced centers from 922.0 to 923.4 MHz, 1.5–5.0 mW.
The [test report 2504A09666E-RF](https://fccid.io/giteki/211-251216/211-251216_02_003)
(5 February 2026) gives more specific conditions:

| Evidence | Report reference |
| --- | --- |
| LoRa, nominal bandwidth 125 / 500 kHz; rated power 5 / 1.5 mW respectively; antenna gain 2.14 dBi | p.5 |
| Channels 922.0, 922.2, 922.4, 922.6, 922.8, 923.0, 923.2, 923.4 MHz; tests at 922.0/922.8/923.4; engineering power level 9 (not documented as a RadioLib dBm value) | p.6 |
| At 125 kHz: 4.519, 4.529, 4.477 mW measured; 5 mW rating; reported tolerance -80% to +20% | pp.11, 23 |
| At 500 kHz: 1.368, 1.416, 1.439 mW measured; 1.5 mW rating | p.23 |
| At 922.8 MHz, 125 kHz: occupied bandwidth 127.1 kHz measured | p.24 |
| Burst <400 ms, quiet time >2 ms, per-channel aggregate <360 s/hour and overall <720 s/hour | p.16 |
| Unmodulated signal injected at the operating frequency, -80 dBm at the antenna terminal, corrected for antenna gain above 2.14 dBi; check inhibition of TX | p.17 |

See [MIC search](https://www.tele.soumu.go.jp/giteki/SearchServlet?pageID=js01),
[Radio Equipment Regulations](https://laws.e-gov.go.jp/law/325M50080000018)
(Art. 49-14, and Art. 14 on power tolerance), and the
[ARIB STD-T108 overview](https://www.arib.or.jp/kikaku/kikaku_tushin/desc/std-t108.html).
The [English v1.4 translation](https://www.arib.or.jp/english/html/overview/doc/5-STD-T108v1_4-E1.pdf),
Part 2 §§3.4.1–3.4.3, describes different timing regimes for the lower and upper
frequency bands around 922.3 MHz. For example, in the 920.5–922.3 MHz band
the 5 ms sense / 4 s transmission regime differs from the short-burst regime
above that boundary. For the latter, single-unit-channel timing includes
a 400 ms bound, a 360 s/hour cap and a duration-dependent rest; carrier sense
considers received power across all relevant unit channels. Consult the latest
Japanese rules and applicable notices for an actual compliance determination;
the translation is a design reference, not the final legal authority. AFP uses
no carrier-sense exemption, including for ACK.

The [manufacturer product documentation](https://docs.m5stack.com/en/cap/Cap_LoRa-1262)
requires appropriate regional radio configuration. Its published 3 dBi antenna
gain differs from the 2.14 dBi assumed in the test report; the applicability of
these figures to the supplied antenna remains unresolved. No antenna replacement,
gain correction or RF measurements are implied by this software change.

## Current implementation and comparison

Comparison target: [CardputerZero/Cap-LoRa-1262 PR #14](https://github.com/CardputerZero/Cap-LoRa-1262/pull/14),
merged as `b0505084f4efe6b7ac62c6dbb51f69773c372b74`, reviewed at main commit
[`7901ac0ee391772af5bc50e024c097f355cc1aaf`](https://github.com/CardputerZero/Cap-LoRa-1262/tree/7901ac0ee391772af5bc50e024c097f355cc1aaf).
This is a comparison of code, not of measured emissions or certifications.
CardputerZero is a different host platform; no interoperability is claimed.

| Parameter | CardputerZero JP | AFP (006 Rev.5) |
| --- | --- | --- |
| Center frequency | 922.2 MHz | 922.8 MHz |
| Nominal TX bandwidth | 125 kHz | 125 kHz |
| Requested TX power | +5 dBm | +5 dBm (formerly 0 dBm) |
| SF / coding rate | 11 / 4/5 | 7 / 4/5 |
| Sync word / preamble symbols | 0x34 / 20 | 0x12 / 8 |
| Frame cap | 127 bytes | 32 AFP wire bytes |
| Sense nominal RX bandwidth | 125 kHz | 250 kHz then 125 kHz |
| RSSI threshold / dwell | -80 dBm / >=5 ms | -85 dBm / >=10 ms each |
| Sample-gap limit | not explicitly bounded | 2 ms |
| Per-frame calculated airtime ceiling | 4 s | 200 ms |
| Explicit chip TX timeout | not found in reviewed TX path | 200 ms |
| Dedicated host TX watchdog | not found in reviewed TX path | 250 ms |
| Post-attempt quiet time | 50 ms after TX completion | >=6 s after observed end, including cancellation/fault |
| Hourly charge | 360 s calculated airtime | 600 reservations x 200 ms = 120 s nominal charged budget |
| Reboot-persistent hourly accounting | no | no |

Code references (pinned upstream revision):

- [Settings and JP rules, lines 14–35 and 83–94](https://github.com/CardputerZero/Cap-LoRa-1262/blob/7901ac0ee391772af5bc50e024c097f355cc1aaf/src/lora/lora_radio_settings.hpp#L14-L94)
- [Radio initialization, lines 259–304](https://github.com/CardputerZero/Cap-LoRa-1262/blob/7901ac0ee391772af5bc50e024c097f355cc1aaf/src/lora/cap_lora_1262.cpp#L259-L304)
- [TX lifecycle, admission and sensing, lines 334–393](https://github.com/CardputerZero/Cap-LoRa-1262/blob/7901ac0ee391772af5bc50e024c097f355cc1aaf/src/lora/cap_lora_1262.cpp#L334-L393)
- [Duty accounting, lines 8–48](https://github.com/CardputerZero/Cap-LoRa-1262/blob/7901ac0ee391772af5bc50e024c097f355cc1aaf/src/lora/lora_duty_cycle.hpp#L8-L48)
- AFP: [BenchPolicy.h](libraries/AFPRadioSX1262/src/BenchPolicy.h) (constants),
  [CapLoRa1262.h](libraries/AFPRadioSX1262/src/CapLoRa1262.h) (PHY),
  [BenchPolicy.cpp](libraries/AFPRadioSX1262/src/BenchPolicy.cpp) (admission),
  [AFPRadioSX1262.cpp](libraries/AFPRadioSX1262/src/AFPRadioSX1262.cpp) (adapter).
  Firmware uses [RadioLib 7.6.0](https://github.com/jgromes/RadioLib/tree/7.6.0).

### Power selection

The previous 0 dBm setting was chosen to minimize power. The 125 kHz test
report gives a 5 mW rating and a tolerance of -80%/+20%. Arithmetic gives
1–6 mW, not an independently authorized programmable range. A nominal 0 dBm
(1 mW) lies at that calculated lower edge. A nominal +5 dBm (3.16 mW) gives
margin from both edges and matches the reviewed CardputerZero JP setting.
This is the engineering reason for the change; it is NOT evidence that 0 dBm
was unlawful, that 5 dBm is certified, or that software can freely set any
power in the calculated tolerance interval. The certified construction design, rather than the arithmetic tolerance
interval, determines the scope of permissible configuration.
Both output settings are software requests, not measured values. The nominal
link budget increases by 5 dB, but no range improvement has yet been measured.

The source of truth is `kTrialPowerDbm`; both transmitting examples use it
via `CapPhy::beginProfile`. RX-only diagnostics retain -9 dBm configuration
and their TX lock. The mobile session metadata contains the requested power
and nominal profile, not a calibrated power reading.

### Channel sensing

CardputerZero's `channel_clear()` repeatedly reads instantaneous RSSI using
`getRSSI(false)` in packet RX, rejecting at or above -80 dBm. It does not
use CAD. AFP also uses instantaneous RSSI, not LoRa preamble detection.
A 250 kHz receive setting is intended to cover the nominal 200 kHz unit
channel; AFP switches back to the 125 kHz packet profile and senses again.
Each stage waits for RX settling, checks SPI return status and rejects invalid
raw values, clock/sample-gap anomalies, received IRQs and busy samples.
A successful result expires at the earlier of 30 ms after wide observation,
5 ms after narrow observation or the arm deadline. The permission is
single-use. `Adapter::trySend` checks receive activity again before PHY start.

These guards improve error visibility; they do not prove calibrated sensitivity
or continuous observation. Independent calibrated RF measurements could characterize receiver filter
response, band-edge and short-duration blockers, threshold accuracy, timing
gaps and the sense-to-emission interval. The 5 dB threshold margin is an
engineering design choice, not a measured detector accuracy.

### Airtime, faults and accounting

Both implementations use RadioLib's calculated time on air before TX.
With the stated explicit-header/CRC settings, the maximum frame durations are
approximately 2.904 s at SF11/127 bytes and 71.936 ms at SF7/32 bytes,
respectively (calculation, not an RF capture).

CardputerZero accepts calculated airtime, sleeps until its minimum quiet
interval has elapsed, senses, then reserves airtime in minute buckets.
AFP first enforces arm, quiet interval and reservation limits, checks airtime
and senses. Each DATA and ACK follows the same admission path. It charges
the whole 200 ms bound on admission (including cancelled/failed attempts)
without refund. Unlike the normal RadioLib 7.6.0
[`launchMode()`](https://github.com/jgromes/RadioLib/blob/7.6.0/src/modules/SX126x/SX126x.cpp#L1129-L1154)
TX path, `TimedSX1262::startBounded` requests a nonzero 200 ms chip timeout
(12800 RTC ticks); the host also has a 250 ms watchdog. Timeout or PHY fault
causes reset assertion and a latched fault rather than blind retries.
Real chip/host timing and failure isolation are still unmeasured.

The mobile field policy uses rolling reservation timestamps, not a persistent
RF meter. 120 s is the nominal charge of 600 admissions; it is not a
measurement or a strict statement about RF energy intersecting an arbitrary
wall-clock window. Accounting is lost across a power cycle; boot quiet
interval is not a replacement for persistent accounting. Never reboot or
change settings to bypass limits. The OTA bench separately retains its
5-minute/20-reservation-per-boot trial rules.

## Verification results

| Evidence | Status |
| --- | --- |
| AFP host tests: fixed profile, simulated admission, timeout, invalid/busy sensing, cancellation, fault latches, rolling budget, DATA/ACK, SD metadata | Passed locally on 27 December 2026; fake PHY, not RF |
| [Upstream settings tests](https://github.com/CardputerZero/Cap-LoRa-1262/blob/7901ac0ee391772af5bc50e024c097f355cc1aaf/tests/lora_radio_settings_test.cpp#L37-L82), [SDL tests](https://github.com/CardputerZero/Cap-LoRa-1262/blob/7901ac0ee391772af5bc50e024c097f355cc1aaf/tests/cap_lora_1262_sdl_test.cpp#L65-L74) | Read only; upstream PR reports passing tests and two-device use; not rerun here |
| Arduino IDE compile and upload at +5 dBm | Successful, reported by the device owner on 27 December 2026 |
| Two-device field messaging/ACK and new SD metadata at +5 dBm | Field acceptance ongoing |

The optional existing TinyGPSPlus-dependent mobile service tests were not run.

## Engineering assumptions

AFP uses a certified commercial radio product with its supplied antenna. We
rely on the existing certification for the certified construction design and
on the published hardware and library specifications for their documented
behavior. We do not undertake to repeat the manufacturer's certification tests
or independently validate every hardware and library function. Our engineering
responsibility is to configure and control the radio consistently with the
applicable requirements and the scope of that certified design, and to address
concrete discrepancies when identified.

Custom host firmware is not, by itself, evidence of a departure from the
certified design. Conversely, a conformity marking does not authorize arbitrary
radio configurations. This document explains our configuration choices and
software safeguards; it neither challenges the existing certification nor
claims that our software tests establish the scope of that certification.

## Further research and clarification

The following are opportunities for independent research, not a list of failed
acceptance tests or a claim that every developer must repeat certification tests:

- Characterize conducted power, antenna/EIRP, frequency, occupied bandwidth
  and unwanted emissions with calibrated equipment.
- Characterize carrier-sense response across the channel, RX settling and
  sense-to-transmission delay.
- Observe actual emission duration, quiet intervals, rolling-hour behavior
  and shutdown under abnormal conditions.

Separately, the public test report does not enumerate every permitted custom
firmware configuration. Manufacturer or certification-body clarification of
that scope, including the published antenna-gain discrepancy, would help
resolve the documentation ambiguity. This is distinct from independent RF
measurement: measuring a signal does not establish the scope of an existing
certification. We do not assert that individual confirmation is universally
required, or that the current profile is legally established by this document.

Prior outdoor results should remain labeled with the prior firmware/power
setting. For new field results, capture the firmware revision, session profile,
antenna identity, error counters and test conditions. Do not publish private
message content or location traces.

## Reproduce software checks

Use `python firmware/tests/run_native.py --cxx g++` and the existing Arduino
IDE build workflow. Compile-time assertions protect the requested power and
unchanged guard constants, and the mock SD test checks the recorded nominal
power and version. These tests cannot measure emissions or establish that
hardware configuration was accepted. See [Mobile Messaging](MOBILE_MESSAGING.md)
for device setup, operation and log collection.
