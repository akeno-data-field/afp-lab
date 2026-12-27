# M01 — First Mobile Messaging: Field Results

## Purpose and outcome

Can two portable devices exchange Japanese messages and share their positions
outdoors without smartphones, internet access or fixed infrastructure?
On 27 December 2026, the device owner reported successful outdoor operation
of two Cardputer-Adv units with Cap LoRa-1262 and firmware 006 Rev.5.
The logs support bidirectional messaging, position exchange and recovery
through manual retry. This completes the initial mobile messaging experiment,
not a coverage survey or an emergency communication qualification.

See [Mobile Messaging](MOBILE_MESSAGING.md) for operation and
[Radio Design for Operation in Japan](JP_RADIO_DESIGN.md) for radio design.

## Evidence and scope

The two private microSD archives `messaging_01.zip` and `messaging_02.zip`
contain 19 sessions spanning Rev.1–Rev.5. Four sessions identify themselves
as `M01-006-Rev5` with requested power +5 dBm, 922.8 MHz, SF7 and 125 kHz.
Earlier sessions request 0 dBm and are excluded from the following totals.
Two longer Rev.5 sessions constitute the main outdoor trial, around
16:36–16:44 JST. The other two are included in radio totals only.

## Radio observations (all four Rev.5 sessions)

| Metric | Result |
| --- | ---: |
| TX_DONE | 130 |
| DATA / ACK TX_DONE | 73 / 57 |
| RX_FRAME | 111 |
| AFP_ACK | 53 |
| ACK_EXPIRED | 12 |
| RX_DISCARDED | 4 |
| TX_DONE with CANDIDATE_CLEAR and error 0 | 130 |
| Minimum logged RSSI | -101 dBm |
| Minimum logged SNR | -9.5 dB |
| Maximum calculated frame airtime | 71.936 ms |
| Sum of calculated TX_DONE airtimes | 7.7952 s |
| Minimum within-session TX_DONE to next TX_SUBMITTED interval | 6,000 ms |

DATA includes position updates and message fragments. Counts are event
counts, not a packet delivery probability or a message delivery rate.
The airtime sum combines devices and sessions; it is not a rolling-hour
measurement for one transmitter. No TX error is recorded. The field logs
are consistent with the intended admission and pacing controls; they do
not independently measure emissions or carrier-sense sensitivity.

## Messaging (two main outdoor sessions)

| Metric | Node 101 | Node 102 |
| --- | ---: | ---: |
| MESSAGE_QUEUED | 8 | 3 |
| Queued logical messages with a subsequent DELIVERED state | 6 | 3 |
| RETRY_QUEUED | 1 | 3 |
| MESSAGE_RECEIVED events | 3 | 5 |

Delivery means application acknowledgement, not human reading. A missing
confirmation does not prove non-reception. Short exchanges often report
about 310–316 ms; queued or fragmented messages can take substantially
longer (observed examples 12.535, 16.086 and 25.047 s).

### Recovery example

Node 102 queued a message at 153.572 s after boot. It became unconfirmed
at 174.195 s. A retry at 181.259 s was also unconfirmed at 201.259 s.
A second retry at 219.123 s reached DELIVERED at 219.446 s, with the same
logical message ID and a reported RTT of 313 ms (323 ms between logged
retry and delivery events). This demonstrates recovery without requiring
the user to compose a new message. The cause of the earlier missing ACKs
cannot be established from these events alone.

## Position and user interaction

The main sessions contain 412 common valid, non-stale GPS timestamps.
Matching the two devices' own positions by exact GNSS UTC second and
computing spherical great-circle distance (Earth radius 6,371 km) gives
a maximum observed separation of 117.35 m. This is not a demonstrated
maximum communication range, nor necessarily a successful packet distance.

Logs also contain radar expansion and shrink events, kana-key operations,
notification events and tones, and automatic position sharing. Earlier
user feedback from children motivated audible notification, quicker radar
shrink and a kana keyboard. These observations support iterative usability
improvement, not a formal usability study.

## Analysis method and publication boundary

- Select sessions by firmware and requested power in `session.json`.
- Count named events in `radio.csv`; split TX_DONE by kind (1 DATA, 2 ACK).
- Sum/max `airtime_us` on TX_DONE; calculate quiet intervals within each
  session from TX_DONE to the next TX_SUBMITTED using monotonic milliseconds.
- In the two main sessions, count MESSAGE_QUEUED, RETRY_QUEUED and
  MESSAGE_RECEIVED in `events.csv`; match queued logical IDs to later
  DELIVERY_STATE rows with delivery_name DELIVERED in the same session.
- In `track.csv`, retain GPS rows with valid=1, stale=0 and UTC present;
  retain the last row per UTC second, intersect timestamps and calculate
  distance as described above. No coordinates are reproduced here.

Raw archives remain private because they contain location traces. This
aggregate report does not publish message content, coordinates or routes.
The experiment did not control terrain, orientation, interference or route
across revisions, so no causal estimate of the 0-to-5 dBm improvement is
made. Independent calibrated RF measurements remain a research option,
not a condition of this application experiment's completion.

## Next research

Use the existing logging and survey infrastructure for controlled studies
of terrain, separation, antenna placement and relay locations. Retain the
current implementation as the baseline rather than expanding features
before publishing the first experiment.
