# Architecture and contracts

The Python and HTML implementations are the authoritative reference for the v0.7 simulation baseline. `firmware/` additionally implements a two-node Field Survey v0.1 prototype. Source code and its tests define each implementation; logical diagrams do not establish deployed hardware or measured performance.

```mermaid
flowchart TD
    MP[Map Planner / Field Config] --> TP[Terrain preparation]
    MP --> CV[Coverage Engine]
    TP --> PM[Shared link model]
    CV --> PM
    PM --> DEM[Elevation Provider / GSI cache]
    TP --> FS[Frozen scenario]
    FS --> Lab[Experiment runner]
    Lab --> NS[NodeSession / AFPNode]
    NS --> RI[RadioInterface / NodeClock]
    RI --> VR[Virtual E220]
    VR --> VF[Virtual radio field]
    NS --> LR[Local Recorder per node]
    VR --> LR
    VF --> FR[Field Recorder]
    LR --> C[Offline Collector]
    FR --> C
    C --> O[Network Observatory]
    CV --> CM[Coverage JSON / map layer]
```

## Source map

The public repository groups Python modules under `afp_lab/`, browser templates under `afp_lab/web/`, tests under `tests/`, and editable research inputs under `configs/geography/` and `configs/scenarios/`. These are file-organization boundaries, not new runtime layers. `afp_lab/paths.py` locates the repository and its resources relative to the package. The commands are run from the repository root; no Python package installation is required.

| File | Responsibility |
| --- | --- |
| `afp_lab/afp.py` | Packet codec, legacy v0.1 simulator (`afp_lab/demo.py`); current host imports the codec |
| `afp_lab/node.py` | AFPNode and NodeSession: host logic and per-node commands |
| `afp_lab/contracts.py` | `RadioInterface`, `RxFrame`, `NodeClock` |
| `afp_lab/runtime.py` | Event engine, virtual clocks, clock mapping, polled monotonic scheduler |
| `afp_lab/radio.py` | VirtualE220 and Field; approximate UART/RF behavior |
| `afp_lab/lab.py` | Normalize/split scenario, run, record and write report |
| `afp_lab/recorder.py` | JSONL, stream manifest, offline collection, observation boundaries |
| `afp_lab/dem_gsi.py`, `afp_lab/providers.py` | Elevation acquisition/cache/provenance; trusted map/provider definitions |
| `afp_lab/field_config.py` | Field Config and default catalog |
| `afp_lab/paths.py` | Bundled config and web resource paths |
| `afp_lab/terrain.py` | Shared link physics, profiles, frozen scenario |
| `afp_lab/coverage.py` | Grid planning, bounds, deterministic point predictions and inspection |
| `afp_lab/planner.py`, `afp_lab/web/planner.html` | Loopback HTTP service and map/coverage editor |
| `afp_lab/web/observatory.html` | Self-contained experiment report visualization |
| `firmware/` | Portable C++ AFP core, direct Field Survey, E220 UART adapter and board/UI/logging integration; see the [firmware guide](../firmware/README.md) |

## AFP wire format (experimental version 1)

`struct.Struct('>BBHHIBH')`, big endian, fixed header 13 bytes. Bytes are not a Meshtastic or LoRaWAN frame.

| Offset | Bytes | Field |
| ---: | ---: | --- |
| 0 | 1 | Version (=1) |
| 1 | 1 | Kind (DATA=1, ACK=2) |
| 2 | 2 | Original source |
| 4 | 2 | Final destination |
| 6 | 4 | Sequence |
| 10 | 1 | TTL |
| 11 | 2 | Payload length |
| 13 | variable | Payload |

The deduplication key is `(kind, src, dst, seq)`. A destination delivers DATA once, schedules an ACK back to the original source with the same sequence, and removes matched pending ACKs on arrival. An enabled relay forwards a new non-local packet with TTL decremented if TTL > 1. Link destination (default `0xffff` broadcast) is independent of the final AFP destination. There is no application-level broadcast delivery protocol, retry timer, persistence, authenticated encryption or route learning. The virtual maximum frame is configurable; 200 bytes includes the AFP header (187-byte payload budget with that setting). This is not a certified E220 capacity guarantee.

## Radio abstraction

```python
class RadioInterface(Protocol):
    address: int
    def send(self, payload: bytes, destination: int = BROADCAST,
             channel: int | None = None) -> bool: ...
    def set_receiver(self, callback: Callable[[RxFrame], None]) -> None: ...
    def capabilities(self) -> dict: ...
```

The return value denotes host queue admission only. A UART write and RF transmission have different lifetimes. VirtualE220 separates host queue capacity and a hidden internal module queue. The host callback receives `RxFrame(payload, rssi)` only; no SNR, previous RF hop or field TX identifier. An RSSI may be absent. Virtual collision and RF duration models are illustrative. Host completion notification is not implemented as an RF-completion guarantee. A future physical adapter may support different capabilities, but should not silently manufacture unavailable observations.

## Experiment records and observation

NodeSession receives only its own commands. Each Recorder writes a schema-1 JSONL stream: experiment/stream ID, mode, source, node ID, event sequence, local microseconds, event and fields. Manifest descriptors declare counts and completeness, with optional clock mapping. Collector derives host delivery/ACK metrics from sufficient local records and RF metrics only from available complete field records; missing data must remain unknown. RTT uses the source's local monotonic clock. A mapping aligns timestamps for observation, not protocol synchronization. See [v0.3 trace contract](history/README-v0.3.md#ログ契約trace-schema-1).

## Geography and radio predictions

The geographic JSON separates map viewport, local-plane origin and actual nodes. `terrain.prepare()` freezes DEM-derived profiles and provenance. The link model uses a local equirectangular approximation, effective Earth radius 4/3, FSPL, a single dominant knife edge, fixed additional loss and a sensitivity threshold. In dB units:

`predicted RSSI = TX power + total antenna gain - FSPL - diffraction loss - extra loss`

It does not model buildings, trees, weather, multipath, capture, radio noise or probabilistic delivery. The virtual field uses the predicted threshold to choose candidate receivers, then models overlapping transmissions and half duplex. It cannot infer interference from below-threshold signals. The default assumptions (e.g. 923 MHz, 13 dBm, -120 dBm threshold, 15 dB extra loss for the Akeno sample) are experimental inputs, not a radio configuration or legal approval.

Coverage v0.7 validates a one-node or multi-node field, generates grid centers within a circle, invokes the same path model, and stores `afp-coverage-v1` results. The base center is unknown (zero separation). Off-grid cells are null, missing elevation is unknown, and corrupt tiles/network failures stop the run. Profiles are regenerated from saved inputs with cache-only DEM reads and compared against saved predictions and tile hashes. Each cell is a point estimate, not a promise over its entire area. Limits after the 2026-12-02 wide-area update: 15 km radius, 50–500 m spacing, 10,000 cells and 4 million profile samples. Physical sources remain within ±15 km per axis of the field origin; virtual coverage receivers may extend beyond that boundary, up to ±30 km per axis. The shared projection and path model are unchanged. The UI offers a subset of valid ranges. Pairwise experiments require 2–20 nodes.

## Field Survey firmware v0.1

The C++ `AFPCore` preserves the version-1 header and DATA/ACK behavior for a direct two-node experiment. Its send queue, pending ACKs and duplicate window have fixed capacities and expiry; it does not port the simulator's relay behavior. Python/C++ wire vectors verify byte compatibility within the firmware's supported frame limit. The final AFP destination remains separate from the physical link destination, which defaults to broadcast. Queue admission, UART submission, an AFP ACK and a valid application response are separate observations.

`AFPFieldSurvey` provides the mobile measurement engine and fixed responder; `AFPRadioE220` handles bounded UART parsing, optional packet RSSI and paced writes. `AFPBoard` supplies board pins, the monotonic clock and a saved readback profile. `AFPCardputer` handles GNSS, microSD, display, keyboard and sound independently of the protocol core. PING/PONG correlation, scheduling, record semantics and the E220 frame budget are specified in [the firmware protocol contract](../firmware/PROTOCOL.md); setup and build instructions belong in [the firmware guide](../firmware/README.md).

The firmware's CSV/JSON session records are separate from the simulator's schema-1 JSONL streams; automatic import into the existing Collector/Observatory is not implemented. Cross-compilation and native tests exercise software behavior only. Real E220 timing, simultaneous peripheral operation and field performance still require physical verification. SX1262 transmission, multi-hop firmware and dual-radio bridging remain planned research, not equivalent capabilities hidden behind the interface.
