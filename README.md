# AFP Lab — Wireless Network Design & Optimization

*Design, simulate, measure, and optimize real-world wireless data networks.*

[日本語](README.ja.md) · [Akeno Data Experimental Field](https://akeno-data-field.kenkoichiban.jp/) · [MIT License](LICENSE)

**Start with what we want to know, not with technology.**

AFP Lab (AKENO Field Protocol Lab) is an open experimental platform to help individuals and small organizations design wireless data networks around their observation and communication needs, and improve them through field measurements.

The Akeno Data Experimental Field in Hokuto, Yamanashi, Japan serves as our real-world reference field. We study methods that are independent of a particular region or radio technology, using existing technologies where suitable and researching new ones where needed.

![AFP Map Planner — equipment placement, selected-device settings and connectivity check](docs/images/map-planner-workspace.png)

*Screen example using the public sample layout. Locations do not represent installed equipment; evaluation results are predictions, not measurements. Background map: Geospatial Information Authority of Japan (GSI). The UI is mainly Japanese.*

## Quick start

You need Python 3.10+ and a browser. The bundled experiments and GSI terrain predictions need no additional packages, Node.js or radio hardware. Registered DEM/DSM data and ITU-R P.2108 use optional dependencies; see [environment data](docs/environment-data.md). Run from the repository root (use `python3` if appropriate).

```sh
python -m afp_lab.planner --config configs/network_planning/example-field.json --open
```

Open the [sample layout](configs/network_planning/example-field.json) and try this workflow:

1. **Place and select** — Select equipment on the map to set its role, radio profiles, height and data demand. Add or move equipment in the same view.
2. **Check** — Press **配置を確認** (Check placement) to evaluate paths from data sources to collectors. Select any problem equipment and revise it in place.
3. **Compare and keep** — When needed, use **案を比べる** (Compare plans) to evaluate alternatives, preview them on the map and adopt one. **作業を保存** (Save workspace) lets you resume later.

**For a single test station**, add **＋ 測定・設置地点**, open its coverage view, and use **実測を重ねる** to place Field Survey ZIP measurements over LoRa, ESP-NOW or LR predictions. Network roles, data demand and a registered mobile node are not required.

**For installation conditions**, the **地形・周辺環境** panel selects terrain, registered DEM + DSM, or terrain + P.2108 terminal clutter. Registered elevation data may come from any region with suitable source information. Compare all three models under the same placement and radio conditions, retaining unavailable models and unknown points in the comparison. Antenna height is always measured above DEM ground. See [choosing a model](docs/usage.md#choose-the-installation-environment-and-propagation-model).

If the browser does not open, visit <http://127.0.0.1:8765/>. Stop with `Ctrl+C`. Internet access is required for uncached background map and elevation data.

→ [User guide](docs/usage.md) — basic workflow, purpose-specific tools, saving and reopening, and CLI

## Tools for the question at hand

Work with the map and your equipment, opening evaluation tools only when needed. There is no need to run every evaluation in order.

| Question | Tool |
| --- | --- |
| How far can this device reach? | **この機器から届く範囲を見る** (Coverage) — predict and compare LoRa, ESP-NOW and ESP-NOW LR profiles, or use the LoRa prediction corresponding to field surveys. |
| Can the data reach a collector? | **配置を確認 / 経路・接続を調べる** (Check placement / inspect paths) — direct and relayed routes, link margins and terrain sections. |
| Can the network carry the combined data? | **通信量・容量を確認 / 時間の評価へ** (Capacity / time evaluation) — incoming and outgoing flow, radio load, queues and delay. |
| Which layout should we adopt? | **案を比べる** (Compare plans) — narrow equipment, route and operational alternatives in stages; preview and adopt evaluated representative plans. |
| How much does the environment assumption change the result? | **同じ条件で3モデルを比較** — compare coverage or network connectivity using terrain, DSM and P.2108 assumptions. Inspect the actual ray, reference ray and loss breakdown. |
| Do actual links match predictions? | **実測を重ねる** — import mixed Field Survey v1/v2/v3 ZIPs, select a session and radio, overlay measured points, and explicitly evaluate the actual positions. New predictions are saved separately from the measurements. Detailed legacy LoRa loss analysis remains in the research tools. Standalone ATOM ESP-NOW CSV analysis is a [separate tool](docs/espnow-survey.md). |

Evaluation inputs and results remain local and can be inspected through JSON and CLI interfaces. Saved results record the selected model and data revision; recomputation requires matching data and implementation. Current Field exports identify `afp-field` schema version 2, and workspace exports use `afp-planner-workspace-v2`; readers reject unsupported versions. Plan comparison presents trade-offs for human decisions. See [network planning and optimization](docs/network-planning.md).

## Research and field validation

AFP Lab is the technical research repository of the [Akeno Data Experimental Field](https://akeno-data-field.kenkoichiban.jp/). Experiments and contributions using other radio systems are welcome.

| Research area | Question and scope |
| --- | --- |
| Protocol Research | How should we communicate? — AFP packet simulation, timing, routing and coordination research. [Protocol research agenda](docs/protocol-research.md) |
| Radio Field Research | Where should we place equipment? — terrain prediction, network planning and field surveys. [Network planning](docs/network-planning.md) · [Field Survey](firmware/README.md) |
| Field Engineering | How should we install and maintain equipment? — enclosures, power, sensors and installation. [Research agenda](docs/field-engineering.md) · [Fixed node CAD](hardware/field-node/README.md) · [Mobile node CAD](hardware/mobile-node/README.md) |

[Application research](docs/application-research.md) covers observation, mobile messaging, position sharing and voice. Protocol research pursues self-organizing, self-coordinating, self-healing and scalable networks. These are research objectives, not claims of implemented capabilities.

### Offline packet experiments

```sh
python -m afp_lab.lab --out experiments/demo --open
```

Compare ACKs, collisions and transmission timing across eight bundled scenarios. See the [user guide](docs/usage.md) and [contributing guide](CONTRIBUTING.md) for replay and validation commands.

### Current limitations

- Terrain, DSM and P.2108 predictions are not calibrated against field measurements. DSM represents an upper surface, while P.2108 represents terminal clutter statistically; neither establishes the loss of a particular building or predicts reflections and material penetration. Missing or ambiguous environment data remains unknown. Capacity and timing evaluations are modeled outcomes, not guarantees of reliable delivery.
- AFP's E220-JP Field Survey firmware is a prototype. See [validation evidence](docs/validation.md) and the [firmware guide](firmware/README.md) for what has been verified. Dynamic routes, authenticated encryption, distributed time synchronization and regulatory compliance checking are not implemented. Do not rely on this software for safety-critical communication.
- Different radio technologies do not necessarily interoperate directly. See the [physical implementation plan](docs/physical-implementation.md) for equipment and bridging assumptions.

## Documentation

| Document | Content |
| --- | --- |
| [User guide](docs/usage.md) · [Network planning](docs/network-planning.md) | UI, CLI, model assumptions, AI-friendly inputs and outputs |
| [Registered environment data](docs/environment-data.md) | Region-independent DEM/DSM registration, height references, sampling and optional dependencies |
| [Architecture](docs/architecture.md) · [Design evolution (EN)](docs/design-evolution.md) / [JA](docs/design-evolution.ja.md) | Implemented contracts and the history of design decisions |
| [Protocol research](docs/protocol-research.md) · [Application research](docs/application-research.md) · [Physical implementation](docs/physical-implementation.md) | Research objectives and experiment plans |
| [Field measurements](docs/observation-v08.md) · [ESP-NOW surveys](docs/espnow-survey.md) | Measurement records and comparison with predictions |
| [Firmware](firmware/README.md) · [Protocol contract](firmware/PROTOCOL.md) · [E220 research](docs/e220-research.md) | Physical prototypes, setup and verification |
| [Validation](docs/validation.md) · [Historical documents](docs/history/README.md) | Evidence, limitations and past experiments |
| [Contributing](CONTRIBUTING.md) · [Data, attribution and privacy](docs/data-and-privacy.md) | How to contribute and what can be shared |

## Repository layout

`afp_lab/` (computation and web UI), `configs/` (samples and evaluation settings), `tests/` (regressions), `firmware/` (prototype firmware), `hardware/` (equipment design), `docs/` (documentation). Generated results, caches and private inputs remain local.

## License and attribution

Original software and documentation are under the [MIT License](LICENSE). GSI tiles and other third-party data retain their respective terms. This is an independent project, not an official implementation of any third-party radio or communication project.
