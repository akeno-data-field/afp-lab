# First Field Walk 001 — 2026-12-05

## Setup and evidence

Two ATOM Lite + E220 JP units, each powered by TailBat. Temporary fixed station near a west-facing second-floor window; a pedestrian survey began on the east side and moved toward the west later. No coordinates or exact synchronized start time were recorded. The locally observed register bytes were `00 00 70 23 00 C3` (fixed) and `00 00 70 21 00 C3` (mobile); both used channel 0 (920.6 MHz), SF9/BW125, fixed mode, packet RSSI enabled. These are readback values, not a calibrated RF power measurement. The implementation used v0.1 four-packet PING/ACK/PONG/ACK and 5 s host TX guard.

## Observed results

The user exported 47 completed samples in one session (0–590 s from session start); one unrelated earlier timeout was excluded. The Survey Lite log also survived a separate reboot/readout test.

| Metric | Result |
| --- | ---: |
| Valid PONG | 40 / 47 (85.1%) |
| PING ACK observed | 44 / 47 (93.6%) |
| At least matching ACK or PONG | 47 / 47 |
| Timeout with PING ACK observed | 7 / 7 |
| Successful exchanges without observed PING ACK | 3 / 40 |
| Mean uplink RSSI (successful exchanges only) | -98.5 dBm |
| Mean downlink RSSI (successful exchanges only) | -104.5 dBm |
| Minimum successful uplink / downlink RSSI | -126 / -128 dBm |
| Host RTT range (successes) | 6.182–10.385 s |
| Nominal 10 s slots with no recorded measurement | 13 / 60 |

## Interpretation and follow-up

The log supports successful obstructed-area communication on this route and delivery evidence for all 47 recorded PINGs, not continuous coverage throughout all unsampled locations. All seven timeouts were followed by success at the next recorded attempt. An ACK-only result does not determine whether the separate PONG was lost or delayed. Four clusters of host RTT near 6.18, 7.58, 8.98 and 10.38 s suggest a pacing/queue interaction; its mechanism is not established by these observations alone. Preserve the four-packet baseline and compare an optional two-packet exchange (a measurement response in the matching ACK) with identical radio settings and pacing. Exact GNSS mapping, repeatability, RF timing and regulatory verification remain separate tasks. No private coordinates, raw location history or session identifiers are included.
