# Comparative Field Survey — ESP-NOW / ESP-NOW LR

## Purpose and current scope

Measure the two 2.4 GHz options at the same point with the same pair of ATOM Lite units, without installing another radio or moving the fixed station between modes. Compare with the existing LoRa field survey separately. This is an experimental sketch, not AFP transport, a meshing implementation, or an actual sensor-data application. The radio settings below are requested software settings, not a certification claim, a measurement of radiated power, or verification of the over-the-air PHY.

## 1. Setup / 屋内準備

Use two ATOM Lite units (prefer two spare units so the working LoRa fixed and mobile devices remain unchanged). Use the built-in approved antenna and ordinary power settings; no E220, GPS, access point or Internet connection is needed. Use USB power for initial bench checks, then verify the intended portable battery does not automatically switch off. This prototype keeps Wi-Fi awake; it is not designed to measure battery lifetime. The source is [`AtomEspNowSurvey.ino`](../firmware/examples/AtomEspNowSurvey/AtomEspNowSurvey.ino).

Build from the repository root, using the existing Arduino ESP32 3.3.7 environment (IDF 5.5) documented in [firmware/README.md](../firmware/README.md):

```sh
python firmware/tools/compile.py atom-espnow-survey
```

The same binary is used on both units. Upload via Arduino IDE (board M5Stack-ATOM; open the sketch directory) or CLI:

```sh
arduino-cli upload --fqbn esp32:esp32:m5stack_atom --port YOUR_ATOM_PORT --input-dir firmware/build/atom-espnow-survey firmware/examples/AtomEspNowSurvey
```

Do not erase all flash. Open each serial monitor at 115200 baud with newline or CR+LF and timestamps disabled. `?` prints the local station MAC, role, peer, radio status, flash status and boot ID. Record both MAC addresses locally; do not publish them. Send the following lines with the **other device's** real MAC substituted:

- Fixed unit: `F AA:BB:CC:DD:EE:01` (mobile MAC)
- Mobile unit: `M AA:BB:CC:DD:EE:02` (fixed MAC)

The roles and peer addresses are saved in an independent `afp-espnow` NVS namespace and the unit reboots. No E220 register/NVS changes. Each `?` should report `radio=1`, `fault=0`; mobile also needs `storage=1`. Fixed unit waits and responds automatically; mobile sends nothing until explicitly started. The fixed station's configured TX cap and boot ID can be noted from `?`. If the mobile filesystem cannot mount, first preserve any old data; `FORMAT` deliberately initializes the **whole LittleFS data filesystem**, and is refused when mounted or recording. Do not use it on a device containing measurements you need. There is no automatic formatting. `C` explicitly deletes only this survey's CSV while stopped; export first.

## 2. Measurement / 測定

Press the mobile ATOM button once (or send `R`) and keep the position, antenna orientation and height unchanged until it returns to blue. Each point is ten adjacent pairs of requests (normal 1 Mbps, LR 250 kbps), 20 attempts at 2 s intervals, nominally about 40 seconds. Both units enable 802.11b/g/n and LR reception; each request and its response explicitly configure the peer rate using `esp_now_set_peer_rate_config`. The same 20-byte payload length, channel 1 (2412 MHz), devices and placement are used. No requested TX power change; no application retransmissions. Internal Wi-Fi retries/ACK rates are not instrumented, and real data-frame rates still require bench or independent RF verification. Any failure to configure/send is a local error, not inferred attenuation. The firmware will refuse further transmissions if a send callback is missing until reboot.

LED: fixed cyan, mobile ready blue, recording green, fault/unconfigured/storage problem red. Press again or send `S` to stop after the pending request. `D` dumps all saved CSV between markers. Up to 1,000 attempts (50 full points) are retained in `/espnow-survey-v1.csv`; the sketch refuses a new point unless all 20 records fit. It appends and checks each record's stored length; abrupt power loss can leave an incomplete record and is not proof of reliable storage. Power-cycle and export before going outside. Note device boot IDs; point IDs restart from 1 each boot. A session has a random nonzero ID. The tuple `(boot_id, session_id, point_id)` identifies a point. Move to the next spot only after the previous point is complete; stopping early produces a partial point. Record start time, approximate coordinates and antenna height separately (ATOM Lite has no GNSS), ideally with a smartphone or known map location. Keep the actual fixed station, orientation, enclosure and power setup unchanged and document weather and obstructions. Normal always precedes LR within each pair; temporal changes can bias the comparison.

Start with two indoor/nearby points; test fixed power-off as a known timeout, then restore it and repeat. For outdoor testing, choose several sites near predicted mode boundaries and some near/obstructed controls. Record both mode failures, not only successful locations. Repeat boundary points. LoRa can be measured at the same sites with the working E220 survey firmware; compare per application and link settings, not as identical packet or throughput experiments. Ten probes per mode are a reconnaissance sample, not a reliability certification.

## 3. Data and analysis

Save a single raw dump as e.g. `experiments/espnow-indoor.csv` (copy the header/rows or one complete marker-delimited dump; turn serial timestamps off). No private data goes into Git. Run:

```sh
python -m afp_lab.espnow_survey experiments/espnow-indoor.csv --out experiments/espnow-indoor.json
```

The CLI reports per-point, per-mode success / known exchange outcomes and counts of adjacent pairs where both, normal only, LR only, neither, or unknown. JSON preserves original parsed rows and settings, RSSI medians conditional on successful replies, missing RSSI and denominators. `SUCCESS` means a matching application reply, not a one-way packet delivery ratio. `TIMEOUT` means no matching reply before 1.5 s; it cannot distinguish request loss from reply loss. A MAC ACK is separate evidence. `LOCAL_ERROR` was not submitted; `CALLBACK_TIMEOUT` is indeterminate. Neither is counted as a known outcome. `tx_cap_qdbm` is the local configured maximum TX power in quarter dBm, not per-frame power. A fixed boot ID change is evidence of a reboot between observed replies, but unchanged ID does not establish continuous availability. Unrecorded pairs are unknown, not packet failures.

For terrain comparison, create a separate private CSV with header:

```csv
boot_id,session_id,point_id,lat,lon,antenna_m
```

Fill one row for each known location using the identifiers in the survey CSV. Use an existing private Field JSON containing the actual fixed station, with correct antenna height and `source-id`. Use the same hypothesis profiles as the map prediction. For example (one command):

```sh
python -m afp_lab.espnow_survey experiments/espnow-field.csv --points experiments/espnow-points.csv --config private/field.json --source-id 2 --profiles configs/radio_profiles/initial-comparison.json --out experiments/espnow-field.json
```

`--offline --cache PATH` can reuse cached DEM data. The exact point predictions use the existing `terrain.link_profile` and `path_model`, not nearest grid cells. The JSON stores model provenance and observed median RSSI minus the hypothesis (both directions). This is a comparison with assumed symmetric TX and loss, **not** measured path loss, an automatic calibration, or a delivery-probability prediction. Missing coordinates, unavailable DEM, near-zero separation or a profile/channel mismatch are marked unknown; no location or RSSI is invented. The existing E220 Observation importer and Map Planner remain unchanged. A map overlay for the new report will follow after collecting real logs.

## 4. Validation and references

Run `python -m unittest -v tests.test_espnow_survey` and the full existing regression suite. A standalone wire-codec test can be run on a system with C++11:

```sh
g++ -std=c++11 -Wall -Wextra -Werror firmware/tests/test_espnow_wire.cpp -o espnow-wire-test
./espnow-wire-test
```

ESP32 cross-build and physical operation must be verified with the target toolchain/hardware. The synthetic tests are not field evidence. No changes to the LoRa simulation, observation schema, or existing sketches.

- [ESP-IDF 5.5 ESP-NOW API](https://docs.espressif.com/projects/esp-idf/en/release-v5.5/esp32/api-reference/network/esp_now.html): per-peer rate, receive metadata and asynchronous MAC send status.
- [ESP-IDF 5.5 Wi-Fi driver guide](https://docs.espressif.com/projects/esp-idf/en/release-v5.5/esp32/api-guides/wifi.html): LR and conventional Wi-Fi modes.
