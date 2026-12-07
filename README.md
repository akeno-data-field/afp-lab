# AFP Lab — Wireless Network Design & Optimization

*Design, simulate, measure, and optimize real-world wireless data networks.*

[日本語](README.ja.md) · [Akeno Data Experimental Field](https://akeno-data-field.kenkoichiban.jp/) · [MIT License](LICENSE)

**Start with what we want to know, not with technology.**

AFP Lab (AKENO Field Protocol Lab) is an open experimental platform for studying local communication infrastructure, low-power radio communication, terrain-aware radio coverage and field engineering. It originated in the Akeno Data Experimental Field in Hokuto, Yamanashi, Japan, which serves as a real-world reference field. Our goal is to make local observation and analysis accessible and explore communication between people through shared infrastructure, without promoting a particular radio protocol. Existing technologies should be used when they satisfy the requirements; independent development is an option when a concrete gap or learning objective has been identified.

Our development direction is to help individuals and small organizations design practical networks from their observation and communication needs, compare feasible radio and placement alternatives, and improve predictions through field measurements. See [network planning and AI-friendly development](docs/network-planning.md) for the current scope, interfaces and next steps.

## Research areas

| Area | Question | Current scope |
| --- | --- | --- |
| Protocol Research | How can we deliver observations and messages efficiently and reliably? | Experimental AFP packet format, multi-hop simulation, ACK/collision/queue experiments and a two-node firmware prototype |
| Radio Field Research | Where should devices be placed? | Terrain-based prediction and GSI coverage maps; Field Survey firmware prepared for bench validation |
| Field Engineering | How can we install and maintain equipment? | Enclosure and power design records, including [fixed node fit-test CAD](hardware/field-node/README.md) and [mobile node CAD](hardware/mobile-node/README.md); field validation pending |

## Parent project: Akeno Data Experimental Field

**[Akeno Data Experimental Field (明野データ実験フィールド) — official project website](https://akeno-data-field.kenkoichiban.jp/)**

AFP Lab is the technical research repository of the broader field project. The activity website introduces our questions, observations and discoveries to residents and general readers. This repository is for developers and researchers who want to inspect the implementation, reproduce experiments, discuss assumptions and contribute. Contributions are welcome even if you use Meshtastic, LoRaWAN or another radio system rather than AFP.

## AFP research objectives

Can adding participating nodes make the shared network more resilient, rather than merely increasing traffic? The [Nakayama field visit (Field Note 005)](https://akeno-data-field.kenkoichiban.jp/notes/field-note-005/) motivated a new research agenda:

| Objective | Goal |
| --- | --- |
| **Self-organizing** | Discover neighbors and form a network with useful roles. |
| **Self-coordinating** | Coordinate routes and transmission timing with limited airtime. |
| **Self-healing** | Recover from failed nodes and links where alternatives exist. |
| **Scalable** | Convert new participation into useful coverage, path diversity and resilience. |

These are research objectives, not implemented AFP features or a guarantee that adding nodes always improves performance. See the [protocol research agenda](docs/protocol-research.md) for the planned timing, discovery, role selection and distributed scheduling experiments and RFC references.

## Initial applications

These are field research objectives. Radio Field Survey now has a firmware v0.1 prototype; its physical measurements remain unverified. The other applications remain planned.

| Application | Initial objective |
| --- | --- |
| Microclimate Observation | Compare air temperature and estimate sunshine duration at different sites. |
| Radio Field Survey | Associate GNSS position/time with PING/PONG results and optional RSSI; firmware prototype implemented, field validation pending. |
| Mobile Messaging | Exchange text and preset messages directly between mobile nodes, and via fixed relays where useful. |
| Position Sharing | Exchange timestamped positions between consenting participants. |
| Voice Messaging | Evaluate asynchronous transfer of short, low-bitrate recorded speech. |

Fixed nodes continue to support observation, relay and collection. Direct mobile-to-mobile communication should also be possible without a fixed station, cellular service or Internet access when a compatible radio link exists. Personal messages and locations are not public observation data. See [application research](docs/application-research.md).

## Radio-agnostic design

AFP should not depend on a particular radio module. Extend the existing RadioInterface and its capability declarations as evidence from physical adapters warrants. The E220-JP UART adapter is implemented as a prototype; the SX1262 SPI radio in the Cardputer-Adv Cap LoRa-1262 remains a candidate for later radio experiments. Shared AFP semantics do not imply over-the-air interoperability: direct links require compatible radio settings and framing, and bridging may require both radio types. Preserve the existing simulation baseline. See the [physical implementation plan](docs/physical-implementation.md).

## Simulation baseline: v0.7 (with wide-area coverage update)

![Coverage Map with synthetic terrain and background, not a real field measurement](docs/images/coverage-synthetic.png)

*Map Planner v0.7 browser fixture: synthetic terrain and background, example coordinates only. This is a deterministic prediction, not measured coverage. The UI is currently mainly Japanese.*

- Python 3.10+, standard library only; no package installation or radio hardware required for simulations.
- 8 bundled scenarios; all 75 automated tests passed on Windows (Python 3.15 series) on 2026-12-02 (4.261 s). The earlier 74-test baseline also passed on Linux in the packaging environment.
- E220-inspired virtual UART radio, independent node clocks, local/field JSONL streams, offline collection and a browser-based Network Observatory.
- GSI DEM acquisition/cache with tile hashes, frozen link profiles, configurable region, placement editor and single-base coverage overlay. A real GSI-backed 1,961-cell calculation completed on Windows; the project operator subsequently completed two 15 km radius coverage maps.

**Research software with an experimental firmware prototype.** AFP does not implement authenticated encryption, automatic retries, dynamic routes, time synchronization, or a regulatory compliance engine. Predictions are not calibrated; do not rely on this software for emergency communications or safety-critical decisions. The Python tools simulate radio traffic; the firmware can transmit through a connected, configured E220.

## Field Survey firmware v0.1

[`firmware/`](firmware/README.md) implements a direct two-node experiment: an ATOM Lite + E220-JP responder and a Cardputer-Adv + E220-JP survey terminal. The terminal uses the Cap LoRa-1262 for GNSS only, switches between Graph/Status views, records measurements, a separate GNSS track and events to microSD, and reports link changes with sound. Both devices share a bounded C++ AFP core and the existing version-1 wire header. The [firmware protocol contract](firmware/PROTOCOL.md) defines the survey payload and observed-event semantics.

The fixed and mobile sketches cross-compile for their ESP32 targets, and native tests exercise the core, UART adapter and mobile services using test doubles. Actual RF exchanges, GNSS reception, microSD operation, battery power and outdoor use have **not** been verified with this firmware. This two-node prototype does not implement the broader four-node observation/relay plan. See [validation evidence](docs/validation.md) and the [firmware setup guide](firmware/README.md) before uploading.

## Quick start

Open a terminal in the repository root. Use `python` or `python3` according to your installation (on Windows `py -3` also works).

```sh
python -m unittest -v
python -m afp_lab.lab --out experiments/demo --open
```

The eight scenarios run offline. If your browser does not open automatically, open `experiments/demo/index.html`. Compare `02_collision` with `05_staggered`, or the synthetic hills scenarios `07` and `08`. Raw records are in `experiments/demo/traces/`. Rebuild a report from records without running the simulator:

```sh
python -m afp_lab.lab --collect experiments/demo/traces/01 experiments/demo/traces/06 --out experiments/replay --open
```

### Map Planner and coverage prediction

```sh
python -m afp_lab.planner --open
```

Open <http://127.0.0.1:8765/> if needed. The default field is an illustrative three-node layout near Akeno, not installed equipment or private home locations. Select or add a base node. In the Coverage Map panel choose the source, radius (start with 3 km), grid spacing (200 m) and receiving antenna height (1.5 m). Run the calculation and click a cell for the estimated RSSI and path profile. Change color thresholds without recomputing; add candidate nodes while retaining the overlay. Results are saved under `experiments/planner/coverage/`. For a 15 km radius, start with 500 m grid spacing and a 10 m profile step; computation limits still apply.

The planner runs locally. Background map and DEM tile requests use the Geospatial Information Authority of Japan (GSI); internet access is required for uncached tiles. Use `--cache PATH` to reuse an existing DEM cache; `--config PATH` loads a Field JSON. `--offline` limits DEM acquisition to the cache, not browser map requests. Saved coverage JSON is not yet directly reloadable as an overlay. Read the [user guide](docs/usage.md) and [data/privacy notes](docs/data-and-privacy.md).

## Repository layout

```
afp-lab/
  afp_lab/              Python package (protocol, simulation, terrain, tools)
    web/                Map Planner and Observatory HTML templates
  tests/                75 automated tests
  configs/
    geography/          Field catalog and sample layout
    scenarios/          Eight repeatable scenarios
  examples/             Example trace from the first prototype
  docs/                 Architecture, design evolution, history, research
  hardware/             Fixed and mobile node design records and CAD
  firmware/             Arduino sketches, shared C++ libraries and native tests
  .github/              CI and issue template
```

Run the tools from the repository root using `python -m afp_lab.lab`, `python -m afp_lab.planner`, or `python -m afp_lab.terrain`. The public package layout was reorganized without changing the simulation or propagation algorithms. No editable install, `PYTHONPATH` adjustment or external Python dependency is needed. Generated results, caches and private inputs remain local.

## Technical documentation

| Document | Content |
| --- | --- |
| [Design evolution (EN)](docs/design-evolution.md) / [設計の進化 (JA)](docs/design-evolution.ja.md) | Seven architecture diagrams, questions, decisions and evidence from v0.1–v0.7 |
| [Protocol research agenda](docs/protocol-research.md) | Four AFP research objectives, planned comparisons and RFC references |
| [Application research](docs/application-research.md) | Planned observation, messaging, position and voice experiments |
| [Physical implementation](docs/physical-implementation.md) | Candidate fixed/mobile nodes, radio portability and bench validation |
| [Architecture and contracts](docs/architecture.md) | Packet layout, radio abstraction, experiment recording, terrain and coverage |
| [Field Survey firmware](firmware/README.md) / [Protocol contract](firmware/PROTOCOL.md) | Two-node setup, builds, operation and measurement semantics |
| [E220 investigation / research questions](docs/e220-research.md) | Source-review observations and bench-test proposals, not confirmed hardware bugs |
| [Field Engineering](docs/field-engineering.md) | Research agenda and equipment design records, including [mobile node CAD](hardware/mobile-node/README.md) |
| [Validation](docs/validation.md) | Test evidence, repeatable baselines and explicit limitations |
| [Historical documents](docs/history/README.md) | Original design notes, user guides and development test logs |
| [Contributing](CONTRIBUTING.md) | Reproducible reports and constructive technical discussion |

## License and attribution

Original AFP Lab software and documentation: [MIT](LICENSE). GSI tiles and other third-party materials are not relicensed by this repository. See [data sources and privacy](docs/data-and-privacy.md). No third-party radio firmware is bundled. M5Stack, Ebyte, LoRa and Meshtastic are referenced for interoperability and comparison; this is an independent project, not an official implementation or endorsement.
