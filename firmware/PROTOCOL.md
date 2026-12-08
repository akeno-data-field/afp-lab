# Field Survey firmware contract

> v0.4.1: original Graph/Status, optional Cap or external GNSS with auto baud, and explicit E220 enable/disable. See [Multi-Radio Survey](MULTI_RADIO.md).

> v0.4 extends this contract with [Multi-Radio Survey](MULTI_RADIO.md), mode-tagged ESP-NOW frames and schema 3. The original E220 AFP wire format is unchanged.

This document defines the implemented two-node firmware subset, its application payload, radio boundary and recorded observations. The [main architecture](../docs/architecture.md) remains the source for the Python AFP model; the [firmware guide](README.md) owns deployment and operator instructions. Version: `field-survey-0.2.0-experimental` / application version 1.

## Implementation boundaries

| Component | Responsibility |
| --- | --- |
| `AFPCore` | Portable C++11 AFP codec, bounded FIFO, duplicate suppression, destination filtering, ACK generation and observations |
| `AFPFieldSurvey` | PING/PONG payload, one pending measurement, session correlation, results, statistics and display history |
| `AFPRadioE220` | JP register decoding, read-only setup, fixed/transparent UART transport, framing, RSSI and host pacing |
| `AFPCardputer` | GNSS snapshots, SD session files, Graph/Status views, keys and tones |
| `AFPBoard` | ESP32 clock/randomness, board pins, node IDs, timing defaults and local NVS profile copy |
| `fixed_node` / `mobile_node` | Board initialization and cooperative polling that compose these services |

The portable libraries do not call Arduino APIs. Hardware UART, SD, display, keyboard and power APIs stay at the board boundary. GNSS polling, radio polling, measurement scheduling and display refresh run independently in the loop. SD writes/flushes are synchronous and can block; the receive buffers reduce this risk but do not establish hard real-time guarantees.

The experiment has one fixed node (logical AFP address 1) and one mobile node (address 2). It implements no relaying, retry, routing, Wi-Fi, cloud upload or on-device map. The Cap SX1262 is not initialized as a radio. The complete Python node behavior is not ported; only the necessary two-node subset shares the wire codec.

## AFP and application payload

The AFP header is unchanged from `afp_lab.afp`: 13 bytes, big-endian `>BBHHIBH` (`version`, `kind`, `src`, `dst`, `seq`, `ttl`, `payload_length`). Version is 1; DATA is 1 and ACK is 2. This firmware sends TTL 1. There is no additional synchronization word or checksum in this header.

Each node starts its outgoing DATA sequence from an ESP32 random value and increments it per request attempt. ACK copies the DATA sequence and reverses source/destination. Its default payload is empty. A bounded, application-supplied ACK payload is optional for explicitly requesting applications; existing DATA and empty-ACK behavior is preserved. Received duplicates are identified by kind/source/destination/sequence. The codec has a 200-byte total frame ceiling, while the E220 adapter enforces the smaller limit below.

### Legacy exchange (four packets)

Field Survey reserves application ID `0x01`, version `0x01`. All multi-byte application fields are big-endian.

| Payload offset | Bytes | PING | PONG |
| --- | --- | --- | --- |
| 0 | 1 | Application ID 1 | Application ID 1 |
| 1 | 1 | Application version 1 | Application version 1 |
| 2 | 1 | Message type 1 | Message type 2 |
| 3 | 4 | Nonzero random session ID | Echoed session ID |
| 7 | 4 | PING AFP sequence | Echoed PING AFP sequence |
| 11 | 1 | — | Uplink RSSI valid: 0 or 1 |
| 12 | 2 | — | Signed 16-bit uplink RSSI in dBm; zero bytes when invalid |

PING payload is 11 bytes (24-byte AFP frame); PONG payload is 14 bytes (27-byte AFP frame). A PONG has its own AFP DATA sequence, independently of the echoed PING sequence. ACK is a 13-byte frame.

| Order | Direction | Frame | Meaning |
| --- | --- | --- | --- |
| 1 | Mobile → fixed | DATA / PING | Request an observation |
| 2 | Fixed → mobile | ACK of PING | AFP receipt observation; does not complete the survey |
| 3 | Fixed → mobile | DATA / PONG | Echo session/request IDs and the RSSI of the received PING |
| 4 | Mobile → fixed | ACK of PONG | AFP receipt observation for the fixed node |

ACK is enqueued before the application callback enqueues PONG. They are separate transmissions with host pacing between them. The mobile completes a successful measurement on receipt of a valid, timely PONG. It does not wait for confirmation that its final ACK reached the fixed node; such confirmation is unavailable.

Acceptance requires the expected peer, exact application payload length, ID/version/type, current session ID, matching request sequence and a submitted PING. A late or unrelated PONG does not become a successful measurement. AFP may still ACK a valid DATA frame that the application rejects. Malformed application data does not count as a valid PONG.

### Compact ACK exchange (two packets, experimental)

The existing AFP header, DATA/ACK kinds and application version remain unchanged. Message type `3` (`PING_COMPACT`) requests the new behavior; its 11-byte payload is otherwise identical to PING. The responder recognizes the exact peer, app/version/type, length and echoed sequence. Instead of a separate PONG, its normal AFP ACK contains the 14-byte response with message type `4` (`ACK_SURVEY`), session ID, request sequence and optional uplink RSSI using the existing PONG field layout. Header sequence equals the request sequence. The requester checks a matching outstanding submitted DATA, the app payload, session, request sequence, peer and deadline. It uses the ACK's local RSSI for downlink RSSI. No ACK-of-ACK is sent. ACK payload is capped by the radio's maximum frame size; 27 AFP bytes plus three fixed-mode addressing bytes fit within the existing 32-byte UART ceiling. All other applications retain empty ACK by default.

| Order | Direction | Frame | AFP bytes |
| --- | --- | --- | ---: |
| 1 | Mobile → fixed | DATA / PING_COMPACT | 24 |
| 2 | Fixed → mobile | ACK / ACK_SURVEY | 27 |

The new fixed node still handles legacy requests. The new requester in compact mode does not accept a legacy PONG or empty ACK as survey success and does not silently fall back. An empty ACK may still establish `ping_acked=1`, but does not provide measurement metadata. A lost compact reply cannot separate PING delivery from reply loss unless other observations are available. `NodeListener::ackPayload` and `onAck` keep application interpretation out of the portable core; the latter is called only after matching an outstanding submitted DATA. Unmatched ACKs no longer reserve future sequences in deduplication. The Python simulator has not been extended to generate application-bearing ACKs; the codec permits payloads, but this is a new physical-host behavior, not a simulation parity claim. It remains an experimental optional application response, not a general replacement for independent application replies.

## Scheduling and results

The defaults are defined in [AFPBoard.h](libraries/AFPBoard/src/AFPBoard.h). They are initial bench-test settings, not measured field timing.

| Setting | Current value / behavior |
| --- | --- |
| Requested measurement interval | 10,000 ms |
| Response deadline | 15,000 ms from the host request, including queue delay |
| Concurrent measurements | One |
| Missed slots | Skipped; no catch-up burst |
| GNSS track sampling | Approximately 1,000 ms, with missed slots skipped |
| Maximum GNSS field age | 2,500 ms |
| ACK ready delay | 200 ms, still subject to the radio adapter's pacing |
| TX guard | 5,000 ms plus UART serialization time after each local accepted write |
| RX-to-TX guard | 100 ms after local UART receive activity |
| Queued frame lifetime | 20,000 ms |
| AFP ACK observation deadline | 20,000 ms after host submission |
| Duplicate lifetime | 120,000 ms, also bounded by the 64-entry table |
| Display history | Last 64 completed measurements; rendered over the last 5 minutes |

The FIFO holds 8 frames and reserves two slots against new application DATA so ACKs have room. Pending ACK observations are bounded at 8; duplicate storage is bounded at 64. Admission or queue failures are explicit. `Busy` leaves a frame queued; it is not silently counted as an RF transmission. No retransmissions occur.

| `result` | Exact interpretation |
| --- | --- |
| `SUCCESS` | A correctly correlated measurement response (PONG or compact ACK) was received before the deadline |
| `TIMEOUT` | PING was submitted to the local UART adapter, but no valid measurement response completed the measurement before its deadline |
| `TX_REJECTED` | The local AFP node did not admit the measurement DATA (capacity/address/length conditions) |
| `TX_ERROR` | Local submission failed, a queued measurement expired, or the deadline elapsed before any submission |

Displayed success rate is `SUCCESS / (SUCCESS + TIMEOUT)`. Local `TX_REJECTED` and `TX_ERROR` are recorded separately and excluded from that denominator. Zero completed submitted measurements gives an unknown rate, not 0%. This is an end-to-end host-observed exchange rate; it is not a PHY packet delivery ratio. A timeout alone cannot identify whether the request, response or processing was lost.

`tx_submitted=1` means the adapter accepted the complete local UART write. It does not establish RF start, RF completion, channel clearance or peer reception. `ping_acked=1` means the mobile observed the matching AFP ACK before finalizing that sample. An ACK arriving after the sample is finalized can appear in the event log without retrospectively changing its CSV row.

Link state starts UNKNOWN, changes to UP on SUCCESS and DOWN on TIMEOUT. Local errors do not change the inferred link state. Sounds are limited to UP→DOWN, DOWN→UP and a successfully recorded marker; initial UNKNOWN transitions and routine packets are silent.

Stopping prevents new requests while allowing the current request to complete or time out. The mobile then waits for queued ACKs to leave the host queue and for the last host TX guard to elapse before flushing/closing its session. This still does not claim that a remote receiver saw the final ACK. It displays `SAVED` only when the logger reports successful closure; SD failures stop new measurements and remain visible.

## Radio boundary

The adapter targets the **M5Stack Unit LoRaE220-920 JP**, not every device named E220. The [M5Stack product page](https://docs.m5stack.com/en/unit/Unit_LoRaE220-920) and [JP datasheet revision 1.4](https://m5stack.oss-cn-shenzhen.aliyuncs.com/resource/docs/products/unit/LoRaE220-JP%20Unit/data_sheet_E220--900T22S(JP)Rev1.4.pdf) define this register map, modes and subpacket behavior.

### Profile ownership

`E220ReadConfig` sends only `C1 00 08` in manually selected configuration mode (M0=M1=1, UART 9600 8N1). It decodes eight returned registers and saves their copy to ESP32 NVS. The operational sketches require that saved profile and never change E220 registers. RF settings are taken from the already working module configuration.

NVS schema is invalidated before a replacement profile is stored and made valid only after the complete copy is written. Uploading with the same partition layout normally preserves it; erasing flash does not. Changing module settings or replacing the radio requires a new readback. The firmware has no wired M0/M1 or AUX on the Grove connector, cannot inspect the DIP positions, and does not revalidate the live settings during normal operation.

Register validation checks structurally valid JP SF/BW/channel encodings. It is not verification of legal operation or matching peer settings. The key registers (06/07) return zero on readback even if a key is set, so the key cannot be compared or recovered. Public metadata contains only readable registers 00–05. REG3 bit4 is reserved in the referenced JP manual and is not reported as an observed LBT capability.

### UART mapping and limits

In fixed transmission mode, each UART submission is prefixed by physical destination `0xFFFF` and the profile channel. AFP's logical destination remains 1 or 2 in its header. The physical module address and AFP address are deliberately independent; integration tests use different values to verify this boundary.

In transparent mode the adapter sends just the AFP bytes. Normal peer communication requires compatible radio settings including physical module address and channel. The module's `FFFF` broadcast/monitor behavior is a separate exception; changing AFP IDs does not configure the module address.

The adapter allows at most **29 AFP bytes**, reserving 3 bytes for a fixed-address prefix inside a 32-byte UART submission. It therefore fits the JP module's restrictive 32-byte subpacket profiles without fragmentation. Other profiles may support more bytes, but this experiment keeps the smaller common ceiling. PING/PONG/ACK fit the limit.

The RX assumption is **one AFP frame per E220 subpacket**, with one appended RSSI byte when packet RSSI is enabled. The parser reconstructs fragmented UART reads using the AFP declared length and then consumes that RSSI byte. Consecutive frames are supported. RSSI is `raw - 256` dBm; there is no invented SNR. If the profile says RSSI is disabled, that field remains unavailable.

The receive buffer is bounded to 30 bytes per parser frame; radio polling handles at most 256 UART bytes per call. Incomplete frames time out after 1,000 ms. Invalid headers trigger structural resynchronization. With no additional synchronization word/checksum, the parser cannot promise perfect recovery from arbitrary UART corruption. A mismatched saved RSSI mode or violation of the subpacket assumption can break framing and must be checked on the bench.

A send is deferred while local RX bytes or a partial frame remain, while the RX turnaround/TX guard is active, or while UART capacity is insufficient. Sending does not discard received bytes. The 5-second guard plus UART serialization is a conservative host policy for the initial short frames; AUX, actual RF completion and the module's current radio state are not observable here. It is not a compliance model or an airtime measurement.

## Observation and storage

Each new session uses a nonzero random 32-bit ID and a previously unused directory `/survey/<8-hex-ID>-<three-digit-collision-index>/`. All CSV text is UTF-8, unknown numeric fields are empty, and strings are quoted/escaped. A valid coordinate of zero remains zero. Each completed measurement creates one survey row; pending measurements are not yet represented there.

### v0.3 optional status response

New message types `5` (`PING_STATUS`) and `6` (`ACK_STATUS`) use the unchanged AFP header/application version. PING_STATUS uses the same 11-byte request body. ACK_STATUS uses a 16-byte payload: app/version/type (3), session ID (4, big-endian), flags (1; bit 0 RSSI valid, bit 1 LED load-pulse mode enabled), uplink E220 RSSI byte (1, raw minus 256 when valid), nonzero boot ID (4, big-endian), uptime seconds (3, big-endian, saturates at 0xffffff). AFP header sequence supplies correlation instead of repeating it in the status payload. Uptime is sampled at PING receipt, not at ACK arrival. The response is 29 AFP bytes + 3 fixed-address prefix, within the existing adapter ceiling. PING remains 24 AFP bytes. Two transmissions, no additional RF packets or guard changes. Old compact requests still receive the exact 14-byte v0.2 ACK; legacy PING/PONG is unchanged. Cardputer requires the new responder when status mode is selected; Survey Lite remains in the earlier compact mode. Fixed battery voltage is not observable with TailBat and is not encoded on air.

### Clocks and positions

`elapsed_ms` is ESP32 monotonic time relative to the recording start. It remains usable without GNSS and does not wrap at the Arduino 32-bit `millis()` boundary. For survey rows it marks the host's request creation; `completed_elapsed_ms` marks success/failure finalization.

For schema 2, `utc` is an estimated observation timestamp derived from the last checksum-valid RMC date/time and local monotonic elapsed time. `utc_source` distinguishes `gnss_anchored` (anchor age <= freshness threshold) from `holdover` (older anchor, at most 24 hours) and `unknown` (no usable anchor). `utc_sync_age_ms` is time since the last accepted anchor, not a precision guarantee; RMC UART latency and oscillator drift are not calibrated. A valid RMC location/time pair may correct a large UTC jump; `elapsed_ms` remains the ordering authority. No time survives a reboot before a new anchor. `fix_age_ms` records RMC position age. An invalid fix clears old coordinates independently of time. Altitude and satellite count come from independently aged GGA observations, and speed has its own validity. Altitude is NMEA GGA mean sea level in metres, not ellipsoid height.

Survey rows capture the GNSS snapshot when the host creates a PING request. Queuing and the response delay (including the separately paced PONG in legacy mode) mean actual uplink/downlink reception can occur later and at different positions on a moving bicycle. Use `elapsed_ms`, `completed_elapsed_ms`, the event log and independent track when aligning observations; do not assume both RSSI readings occurred at the row's exact coordinate.

`rtt_ms` is the local monotonic interval from request creation to the accepted measurement response. It includes local queueing, response scheduling, radio delays and peer processing; it is not a propagation-time measurement. There is no RTT on a failed sample.

### `survey.csv`

```csv
utc,elapsed_ms,node_id,peer_id,seq,lat,lon,alt_m,speed_kmh,satellites,gnss_valid,fix_age_ms,uplink_rssi_dbm,downlink_rssi_dbm,rtt_ms,result,session_id,completed_elapsed_ms,tx_submitted,ping_acked,utc_valid,alt_valid,speed_valid,utc_source,utc_sync_age_ms,mobile_battery_mv_at_completion,mobile_battery_pct_at_completion,fixed_boot_id,fixed_uptime_s,fixed_keepalive,fixed_battery_mv
```

| Columns | Definition |
| --- | --- |
| `utc`, `elapsed_ms`, `completed_elapsed_ms` | Times defined above |
| `node_id`, `peer_id`, `seq`, `session_id` | Logical mobile/fixed IDs, PING AFP sequence and session ID (decimal) |
| `lat`, `lon` | Decimal degrees from a valid RMC position, 7 decimal places; formatting is not an accuracy claim |
| `alt_m`, `speed_kmh`, `satellites` | Individually valid GNSS fields, otherwise empty |
| `gnss_valid`, `fix_age_ms` | Location validity (0/1) and RMC age; not a validity flag for all GNSS fields |
| `uplink_rssi_dbm` | Fixed node's RSSI of this PING, returned in PONG or compact ACK |
| `downlink_rssi_dbm` | Mobile node's RSSI of the measurement response |
| `rtt_ms`, `result` | Host round trip and one of the four results above |
| `tx_submitted`, `ping_acked` | Host submission and observed PING ACK flags (0/1) |
| `utc_valid`, `alt_valid`, `speed_valid` | Explicit validity of those fields (0/1) |
| `utc_source`, `utc_sync_age_ms` | Anchor provenance and age; UTC may step on correction |
| `mobile_battery_mv_at_completion`, `mobile_battery_pct_at_completion` | Last periodic local reading at sample completion; unknown blank |
| `fixed_boot_id`, `fixed_uptime_s`, `fixed_keepalive` | Observed only on valid status response; blank on missing status |
| `fixed_battery_mv` | Reserved empty field; TailBat has no measurement interface |

The two RSSI fields are independently optional even on SUCCESS. When no valid measurement response arrives, uplink RSSI is unavailable and remains empty. In legacy mode the empty PING ACK does not substitute for PONG RSSI. In compact mode a valid ACK_SURVEY is the measurement response.

### `track.csv`

```csv
utc,elapsed_ms,lat,lon,alt_m,speed_kmh,satellites,gnss_valid,fix_age_ms,utc_valid,alt_valid,speed_valid,utc_source,utc_sync_age_ms,mobile_battery_mv,mobile_battery_pct
```

These fields have the same semantics, sampled independently of radio success at approximately 1 Hz while recording. GNSS loss produces rows with blank invalid fields; missed polling intervals do not produce fabricated catch-up positions.

### `events.csv`

```csv
utc,elapsed_ms,event,lat,lon,gnss_valid,fix_age_ms,detail,utc_source,utc_sync_age_ms
```

Application events are `session_start`, `stop_requested`, `session_end`, `marker`, `link_state` and best-effort `storage_error`. AFP events are `QUEUED`, `TX_SUBMITTED`, `TX_REJECTED`, `TX_ERROR`, `QUEUE_EXPIRED`, `AFP_ACK`, `ACK_EXPIRED`, `DUPLICATE`, `INVALID_FRAME`, `FOREIGN_FRAME` and `ACK_QUEUE_FULL`. AFP `detail` contains frame kind/source/destination/sequence; link changes contain the resulting state. An SD failure may prevent its own diagnostic row from being stored, so visible/serial error reporting remains necessary.

### `session.json` and durability

New sessions use schema `afp-field-survey-2`; prior schema-1 data remains unchanged. Metadata records firmware revision, `survey_mode` (`compact_status`, `compact_ack` or `legacy_pong`), session/node IDs, monotonic start, sampling/deadline/freshness settings, radio UART/channel/mode/readable registers, and the semantics of UTC/RTT/success rate. Profile provenance is `esp32_nvs_readback`; `saved_readback_present` reflects the local copy while `live_radio_configuration_verified` is always false. It explicitly records `rf_completion_observable: false` and `power_loss_durability_guaranteed: false`.

A valid `completion.json` is written after normal stop and successful CSV flush/close; its absence does not establish the cause of interruption. The logger flushes roughly once a second and at an orderly stop, checks reported short writes/write errors, and uses bounded 640-byte CSV rows. It creates fresh files, does not recover an interrupted session, and cannot promise media durability if power is removed or a card fails without reporting an error. An SD error cancels recording and prevents new survey requests instead of continuing with a misleading REC indicator.

## Verification boundary

Native tests exercise the portable codec against the existing Python codec, queue/ACK/correlation behavior, 5-second paced exchanges, loss/local failure distinctions, long-run bounded state, E220 framing/readback, and the real TinyGPSPlus 1.0.3 parser. Board/SD/display/keyboard IO is mocked for host tests. The v0.1.0 fixed/mobile sketches and diagnostics were compiled with the pinned ESP32 toolchain. The v0.2 host tests preserve the four-packet tests and exercise the compact two-packet UART exchange, 60 consecutive scheduled measurements in a 10-minute synthetic test, duplicates, missing reply/recovery, missing RSSI and wrong/legacy ACK rejection. v0.2 fixed/Survey Lite/Cardputer builds and RF validation subsequently succeeded in field use. v0.3 native core, E220, status integration, and UTC clock tests passed; mock logger/UI tests passed without real TinyGPSPlus. v0.3 ESP32 builds and field validation are pending.

Tests do not establish actual RF reception, battery operation, GNSS antenna performance, display visibility, speaker operation, storage latency or power-loss behavior. The reproducible commands are in the [firmware guide](README.md#開発検証), and the current observed software evidence is recorded in [validation](../docs/validation.md).
