# AFP Field Survey v0.4.2 — Multi-Radio Survey (experimental)

## Hardware and unchanged functions

Fixed ATOM Lite and mobile Cardputer-Adv use the existing E220-920 JP UART LoRa (when enabled and configured) or built-in ESP-NOW / ESP-NOW LR. The mobile accepts either the Cap LoRa-1262 GNSS receiver or a separate compatible NMEA GPS connected to EXT G15/RX, G13/TX, appropriate supply and GND. Never connect both GPS receivers to the same UART. SX1262 is not initialized or used for RF; GPIO5 stays high to deselect the Cap SPI radio during SD access. The existing E220 remains on Grove GPIO1/RX and GPIO2/TX. Verify the actual connector orientation and supply/3.3 V UART logic compatibility before wiring. Turn power off for hardware changes.

The original Cardputer Graph and Status drawing methods are retained, including their 5-minute uplink/downlink RSSI graph, per-attempt result indications, success percentage, RTT, GNSS/UTC holdover, altitude, battery, fixed-station status, sounds, markers and independent SD/GNSS track. Only the header indicates the displayed radio. No dedicated comparison drawing layout replaces them. Per-mode measurements have a nominal 10-second interval (LoRa: 15-second timeout; NOW/LR: 1.5-second timeout); this preserves the previous five-minute graph/history scale. Actual cycle durations vary; missed slots are skipped. E220 host guard remains unchanged.

## Setup and detection

Build with the existing toolchain/dependencies in firmware/README.md. Update fixed first, then mobile. No flash erase. Use USB serial 115200 with newline. `?` shows the board station MAC, peer, channel, configured Wi-Fi state, E220 profile and GNSS evidence. Configure each board with the other board's MAC using `P AA:BB:CC:DD:EE:FF` (substitute actual MAC); reboot. The fixed station responds through independently configured radio adapters. Pair MACs are private; no automatic RF probes occur on mobile before measurement starts.

- `G AUTO` (mobile): default for new settings. Listen at 115200 then 9600, rotating every five seconds without a valid checksummed RMC/GGA sentence. A valid sentence, even without a position fix, locks the current baud while evidence stays fresh. If input stops, automatic probing resumes. Old GNSS holdover remains independent of detection. The physical module identity is not inferred. Existing explicit saved baud is respected; use `G AUTO` to reset to automatic.
- `G 115200` or `G 9600`: manually pin GPS baud and reboot. GPS is never required to start a measurement. No coordinates are invented; valid coordinates remain blank until measured. `gnss_uart` events record transitions and candidate baud changes. `session.json` records candidate baud, policy and whether evidence was confirmed at the start.
- `L AUTO` (both boards): allow E220 if a local saved readback exists; this is not a physical-presence check. Existing readback remains untouched. `L OFF`: explicitly disable E220 use when removed, even if old readback is saved. On mobile, a matching AFP reply is recorded as observed evidence since boot; a timeout does not prove the local E220 is absent. There is no automatic fallback or silent switching after timeout. No E220 configuration writes in survey mode and no background RF tests. Use the explicit maintenance procedure below for CONFIG reads/writes. Both commands save and reboot. Removing/changing E220 requires a new readback in maintenance mode.
- `K`/`O` on fixed: existing LED load setting. `J`: saved E220 profile JSON. Configure only while the mobile is idle. Use `?` to review states.

## Cardputer operation

| Key | Action |
|---|---|
| 1 | Select LoRa (also while recording) |
| 2 | Select ESP-NOW (also while recording) |
| 3 | Select ESP-NOW LR (also while recording) |
| 4 | Comparison (also while recording): all configured/enabled modes, or NOW/LR only if E220 disabled/not configured; requires ESP-NOW ready |
| ENTER | Start; press twice within four seconds to stop |
| TAB | Original Graph / Status |
| V | During comparison, rotate the displayed radio, without changing the measurement schedule |
| M | Marker |
| S | Sound |
| SPACE | Backlight |
| DEL | Cancel stop confirmation |

Default mode is LoRa when a saved enabled profile exists; if not and Wi-Fi is ready it is NOW. The RF indicator means a configured candidate, not proven communication. Comparison mode header `CMP:LoRa`, `CMP:NOW` or `CMP:LR` indicates the displayed radio. Link transition sounds track the displayed radio. During recording, 1-4 queue a selection change. The current probe completes or times out before applying it; the same session, track and per-mode statistics continue. V still changes only the displayed comparison radio. Comparison uses one outstanding AFP request, rotates through selected modes in order, and preserves the original view for each mode. When E220 is removed but still has cached settings, use L OFF; absence is not detectable from the current normal-mode UART connection. The two ESP-NOW modes share the physical Wi-Fi interface and use separate mode-tagged AFP logical nodes. Requested PHY is not verified over the air. MAC ACK is not AFP application success. Missing callbacks cause latched local fault and session stop; reboot before resuming ESP-NOW. E220 AFP format is unchanged; no SX1262 or routing support. See firmware/PROTOCOL.md for the original wire contract.

## Data

Schema 3 continues using the v0.4 40-column `survey.csv`, original `track.csv`/`events.csv`, and normal-close marker `completion.json`. New sessions use `radio_selection=dynamic`; the initial selection is in the session_start event, subsequent changes in radio_switch events. Older fixed-selection sessions remain readable. A switch terminates a partial comparison cycle; distinct observed cycles have consecutive IDs. No change to the CSV columns. Radio/mode/sequence and comparison cycle distinguish rows; success denominator excludes local TX_ERROR and TX_REJECTED. GPS evidence and selected baud do not imply position validity. `session.json` records per-mode timing and GNSS policy. Do not publish private positions or peer MACs. The original Map Planner schema 1/2 importer is not a schema 3 importer.

```
python -m afp_lab.multi_radio_survey path/to/survey/SESSION --out experiments/multi-radio.json
```

For exact-point predictions, use the actual fixed source ID and antenna height:

```
python -m afp_lab.multi_radio_survey path/to/survey/SESSION --config private/field.json --source-id 1 --profiles configs/radio_profiles/initial-comparison.json --antenna-m 1.5 --out experiments/multi-radio-predictions.json
```

Missing coordinates, profile mismatch and missing terrain are not interpolated or automatically calibrated.

## E220 maintenance (USB Serial 115200, newline)

Use the M5Stack Unit LoRa E220-900T22S(JP) only. Stop and save mobile recording, stop other probes, and USB-power the device. Send `E CONFIG` while the DIP is still NORMAL; the device reboots into persistent maintenance mode, with normal radio polling and transmission disabled. Wait for `MAINT READY` (10 seconds). Manually set DIP to CONFIG, electrically M0=M1=1; verify on the actual board (the physical switch labeling can be confusing). Wait at least one second, then send `E READ`. This reads live configuration 0x00-0x07 and version 0x08, saves the existing profile and version to NVS, and prints the versioned TX setting. Never connect/disconnect the Grove cable under power. `E TX13` requires successful E READ and rereads before writing, refuses unsupported versions/reserved bits, changes only REG1 bits 1:0 for v1.2/1.5 and verifies all readable bytes plus version before saving. A matching value does not cause an EEPROM write. Version is raw hex (12 or 15), 0/unknown is not a verified setting. See https://support.dragon-torch.tech/docs/lora/E220_ver.1.2/E220_ver.1.2_9/ and https://support.dragon-torch.tech/docs/lora/E220_ver.1.5/E220_ver.1.5_9/ .

If a read or verify fails, stay in maintenance and repeat E READ after checking wiring, DIP and power; never assume a write succeeded. To exit, FIRST restore DIP to NORMAL, electrically M0=M1=0, wait at least one second, then send `E EXIT` (reboot). If no verified profile can be obtained, `E EXIT OFF` saves LoRa disabled and exits; restore NORMAL first or remove E220 with power off. `L AUTO` remains the normal explicit enable command. Maintenance persists over accidental reboot; E READ again before exit. No physical M0/M1/AUX detection or RF power measurement. Wi-Fi configuration is unchanged. `?` and fixed J show cached version and power, and mobile logs unknown power until a supported version has been read. Fixed JSON includes raw version (0 unknown). Historical pre-v0.4.2 E220 power mappings remain unchanged and should not be interpreted as verified.

## Acceptance

Compile with `python firmware/tools/compile.py fixed mobile`, run native/full Python regression and verify firmware size/RAM. Check both original Graph and Status screens on Cardputer, normal LoRa responses, then NOW/LR, comparison mode and view switching. With E220 physically removed and L OFF, check NOW/LR-only comparison. Test Cap GNSS alone, external GPS alone, each baud, no GPS and no fix; verify valid sentence detection vs fix status, GPS signal interruption, holdover, and SD records. Keep SX1262 RF disabled. Do not proceed to field measurement until USB-powered tests pass; repeat with battery. Arduino cross-build, physical GPS/E220/Cap behavior, and full integration are not verified in this environment.
