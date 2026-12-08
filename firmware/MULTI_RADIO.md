# AFP Field Survey v0.4.1 — Multi-Radio Survey (experimental)

## Hardware and unchanged functions

Fixed ATOM Lite and mobile Cardputer-Adv use the existing E220-920 JP UART LoRa (when enabled and configured) or built-in ESP-NOW / ESP-NOW LR. The mobile accepts either the Cap LoRa-1262 GNSS receiver or a separate compatible NMEA GPS connected to EXT G15/RX, G13/TX, appropriate supply and GND. Never connect both GPS receivers to the same UART. SX1262 is not initialized or used for RF; GPIO5 stays high to deselect the Cap SPI radio during SD access. The existing E220 remains on Grove GPIO1/RX and GPIO2/TX. Verify the actual connector orientation and supply/3.3 V UART logic compatibility before wiring. Turn power off for hardware changes.

The original Cardputer Graph and Status drawing methods are retained, including their 5-minute uplink/downlink RSSI graph, per-attempt result indications, success percentage, RTT, GNSS/UTC holdover, altitude, battery, fixed-station status, sounds, markers and independent SD/GNSS track. Only the header indicates the displayed radio. No dedicated comparison drawing layout replaces them. Per-mode measurements have a nominal 10-second interval (LoRa: 15-second timeout; NOW/LR: 1.5-second timeout); this preserves the previous five-minute graph/history scale. Actual cycle durations vary; missed slots are skipped. E220 host guard remains unchanged.

## Setup and detection

Build with the existing toolchain/dependencies in firmware/README.md. Update fixed first, then mobile. No flash erase. Use USB serial 115200 with newline. `?` shows the board station MAC, peer, channel, configured Wi-Fi state, E220 profile and GNSS evidence. Configure each board with the other board's MAC using `P AA:BB:CC:DD:EE:FF` (substitute actual MAC); reboot. The fixed station responds through independently configured radio adapters. Pair MACs are private; no automatic RF probes occur on mobile before measurement starts.

- `G AUTO` (mobile): default for new settings. Listen at 115200 then 9600, rotating every five seconds without a valid checksummed RMC/GGA sentence. A valid sentence, even without a position fix, locks the current baud while evidence stays fresh. If input stops, automatic probing resumes. Old GNSS holdover remains independent of detection. The physical module identity is not inferred. Existing explicit saved baud is respected; use `G AUTO` to reset to automatic.
- `G 115200` or `G 9600`: manually pin GPS baud and reboot. GPS is never required to start a measurement. No coordinates are invented; valid coordinates remain blank until measured. `gnss_uart` events record transitions and candidate baud changes. `session.json` records candidate baud, policy and whether evidence was confirmed at the start.
- `L AUTO` (both boards): allow E220 if a local saved readback exists; this is not a physical-presence check. Existing readback remains untouched. `L OFF`: explicitly disable E220 use when removed, even if old readback is saved. On mobile, a matching AFP reply is recorded as observed evidence since boot; a timeout does not prove the local E220 is absent. There is no automatic fallback or silent switching after timeout. No E220 configuration writes or background RF tests. Both commands save and reboot. Removing/changing E220 may require a new readback (see README).
- `K`/`O` on fixed: existing LED load setting. `J`: saved E220 profile JSON. Configure only while the mobile is idle. Use `?` to review states.

## Cardputer operation

| Key | Action |
|---|---|
| 1 | Select LoRa while stopped |
| 2 | Select ESP-NOW while stopped |
| 3 | Select ESP-NOW LR while stopped |
| 4 | Comparison while stopped: all configured/enabled modes, or NOW/LR only if E220 disabled/not configured; requires ESP-NOW ready |
| ENTER | Start; press twice within four seconds to stop |
| TAB | Original Graph / Status |
| V | During comparison, rotate the displayed radio, without changing the measurement schedule |
| M | Marker |
| S | Sound |
| SPACE | Backlight |
| DEL | Cancel stop confirmation |

Default mode is LoRa when a saved enabled profile exists; if not and Wi-Fi is ready it is NOW. The RF indicator means a configured candidate, not proven communication. Comparison mode header `CMP:LoRa`, `CMP:NOW` or `CMP:LR` indicates the displayed radio. Link transition sounds track the displayed radio. During recording, the selected measurement set does not change; stop and start a new session to change it. Comparison uses one outstanding AFP request, rotates through selected modes in order, and preserves the original view for each mode. When E220 is removed but still has cached settings, use L OFF; absence is not detectable from the current normal-mode UART connection. The two ESP-NOW modes share the physical Wi-Fi interface and use separate mode-tagged AFP logical nodes. Requested PHY is not verified over the air. MAC ACK is not AFP application success. Missing callbacks cause latched local fault and session stop; reboot before resuming ESP-NOW. E220 AFP format is unchanged; no SX1262 or routing support. See firmware/PROTOCOL.md for the original wire contract.

## Data

Schema 3 continues using the v0.4 40-column `survey.csv`, original `track.csv`/`events.csv`, and normal-close marker `completion.json`. Radio selection is `lora`, `esp_now`, `esp_now_lr`, `compare_all` or `compare_espnow`. Radio/mode/sequence and comparison cycle distinguish rows; success denominator excludes local TX_ERROR and TX_REJECTED. GPS evidence and selected baud do not imply position validity. `session.json` records per-mode timing and GNSS policy. Do not publish private positions or peer MACs. The original Map Planner schema 1/2 importer is not a schema 3 importer.

```
python -m afp_lab.multi_radio_survey path/to/survey/SESSION --out experiments/multi-radio.json
```

For exact-point predictions, use the actual fixed source ID and antenna height:

```
python -m afp_lab.multi_radio_survey path/to/survey/SESSION --config private/field.json --source-id 1 --profiles configs/radio_profiles/initial-comparison.json --antenna-m 1.5 --out experiments/multi-radio-predictions.json
```

Missing coordinates, profile mismatch and missing terrain are not interpolated or automatically calibrated.

## Acceptance

Compile with `python firmware/tools/compile.py fixed mobile`, run native/full Python regression and verify firmware size/RAM. Check both original Graph and Status screens on Cardputer, normal LoRa responses, then NOW/LR, comparison mode and view switching. With E220 physically removed and L OFF, check NOW/LR-only comparison. Test Cap GNSS alone, external GPS alone, each baud, no GPS and no fix; verify valid sentence detection vs fix status, GPS signal interruption, holdover, and SD records. Keep SX1262 RF disabled. Do not proceed to field measurement until USB-powered tests pass; repeat with battery. Arduino cross-build, physical GPS/E220/Cap behavior, and full integration are not verified in this environment.
