# AFP Lab — Wireless Network Design & Optimization

*Design, simulate, measure, and optimize real-world wireless data networks.*

[日本語](README.ja.md) · [Akeno Data Experimental Field](https://akeno-data-field.kenkoichiban.jp/) · [MIT License](LICENSE)

**Start with what we want to know, not with technology.**

AFP Lab (AKENO Field Protocol Lab) is an open experimental platform to help individuals and small organizations design wireless data networks around their observation and communication needs, and improve them through field measurements.

The Akeno Data Experimental Field in Hokuto, Yamanashi, Japan serves as our real-world reference field. We study methods that are independent of a particular region or radio technology, using existing technologies where suitable and researching new ones where needed.

![Predicted radio coverage around Tatsuno Castle, Hyogo, using terrain and Delta-Bullington diffraction](docs/images/coverage-tatsuno.png)

*Explore radio coverage: a hypothetical station near Tatsuno Castle, Japan. The terrain-only prediction illustrates how hills shape the expected coverage. Green indicates a receive margin of at least 10 dB, yellow a nonnegative margin below 10 dB, and red a negative margin. This is a prediction, not a measurement. Background map and processed elevation tiles: Geospatial Information Authority of Japan (GSI).*

## Quick start

Python 3.10+ and a browser are enough for basic terrain prediction in Japan. No Node.js, additional Python packages or radio hardware are needed. Clone or download the repository and run from its root (`python3` if appropriate):

```sh
git clone https://github.com/akeno-data-field/afp-lab.git
cd afp-lab
python -m afp_lab.planner --config configs/geography/tatsuno-coverage.json --open
```

Start with a hypothetical fixed station near Tatsuno Castle (Hyogo):

1. Select N1 on the map and **この機器から届く範囲を見る** (Coverage).
2. Choose LoRa, ESP-NOW or ESP-NOW LR. For a small first trial enter a 500 m radius, 100 m grid spacing and 1 m receiver height. Press **この方式の範囲を計算**.
3. Select a predicted point to inspect the terrain and receive margin. Change the antenna height and calculate again. These are predictions, not measured coverage.

Use **新規フィールド** (New field), move the map to your own area and add **＋ 測定・設置地点** (Test / installation site). The first station sets the local calculation origin. New fields start with terrain only, Delta-Bullington diffraction and zero additional loss. Use **作業を保存** (Save workspace) to resume later.

The [Akeno coverage example](configs/geography/akeno-coverage.json) is another hypothetical single station; the [network example](configs/network_planning/example-field.json) shows multiple data sources and a collector. Open either with **作業を開く** or `--config`. Both coverage examples use GSI, not privately registered DSM data. The examples do not represent actual equipment.

If the browser does not open, visit <http://127.0.0.1:8765/>. Stop with `Ctrl+C`. Uncached GSI maps and elevation data require internet access. The UI is primarily Japanese.

**When more environmental detail is needed:** install the optional dependencies with `python -m pip install -r requirements-environment.txt`, using the same Python interpreter to start Planner. Choose a regional environment profile (Yamanashi or Hyogo, for example) in **地形・周辺環境**. For coverage, Planner checks and prepares the required DEM/DSM and, for obstacle-aware estimation or four-model coverage comparison, the selected building and land-cover data. It reuses downloaded and processed assets, asks before downloading missing data, and uses Clamp as the default for new managed data. Start with 500 m / 100 m; there is no need to name and register a dataset for each new area. See [regional environment profiles](docs/regional-environment.md), [user guide](docs/usage.md), and [optional dependencies and manual registration](docs/environment-data.md). Four-model comparison is a research tool, not an accuracy ranking.

## Tools for the question at hand

Work with the map and your equipment, opening evaluation tools only when needed. There is no need to run every evaluation in order.

| Question | Tool |
| --- | --- |
| How far can this device reach? | **この機器から届く範囲を見る** (Coverage) — predict and compare LoRa, ESP-NOW and ESP-NOW LR profiles, or use the LoRa prediction corresponding to field surveys. |
| Can the data reach a collector? | **配置を確認 / 経路・接続を調べる** (Check placement / inspect paths) — direct and relayed routes, link margins and terrain sections. |
| Can the network carry the combined data? | **通信量・容量を確認 / 時間の評価へ** (Capacity / time evaluation) — incoming and outgoing flow, radio load, queues and delay. |
| Which layout should we adopt? | **案を比べる** (Compare plans) — narrow equipment, route and operational alternatives in stages; preview and adopt evaluated representative plans. |
| How much does the environment assumption change the result? | **同じ条件で4モデルを比較** — compare terrain, P.2108, DSM upper-surface diffraction and obstacle-aware hypotheses. Inspect the actual ray, reference ray and loss breakdown. |
| Do actual links match predictions? | **実測を重ねる** — import mixed Field Survey v1/v2/v3 ZIPs, select a session and radio, overlay measured points, and explicitly evaluate the actual positions. New predictions are saved separately from the measurements. Detailed legacy LoRa loss analysis remains in the research tools. Standalone ATOM ESP-NOW CSV analysis is a [separate tool](docs/espnow-survey.md). |

Evaluation inputs and results remain local and can be inspected through JSON and CLI interfaces. Saved results record the selected model and data revision; recomputation requires matching data and implementation. Current Field exports identify `afp-field` schema version 2, and workspace exports use `afp-planner-workspace-v2`; readers reject unsupported versions. Plan comparison presents trade-offs for human decisions. See [network planning and optimization](docs/network-planning.md).

### Design your network

![Illustrative multi-radio sensor network with source-to-collector routes and data flow](docs/images/map-planner-workspace.png)

*An illustrative network in Akeno: equipment placement, radio profiles, routing and modeled data flow. Locations do not represent installed equipment. Background map and processed elevation tiles: GSI.*

### Learn from field measurements

![LoRa field measurements overlaid on predicted coverage in Akeno, with point prediction and RSSI difference](docs/images/field-survey-overlay.png)

*An Akeno Field Survey example: measured successes and nonresponses along a bicycle survey route, overlaid on predicted coverage. The selected point shows a separate point prediction, measured RSSI and their difference under the recorded assumptions. These differences guide further investigation; they do not establish model accuracy or identify the cause of loss. Background map and processed elevation tiles: GSI.*

For more detailed terrain and obstacle analysis, see the [DEM/DSM and diffraction example](docs/environment-data.md#example-tatsuno-dsm-and-diffraction).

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

- Terrain, P.2108, DSM upper-surface and obstacle-aware predictions are not calibrated against field measurements. DSM represents an upper surface; P.2108 uses representative terminal context. Obstacle classes and their assumed losses are research hypotheses, not identification of materials or a full 3D reflection/penetration model. Missing or ambiguous required elevation data remains unknown; missing classification uses an explicit height-only hypothesis. Clamp corrects DSM below DEM for estimation, not as a claim of source accuracy. Automatic regional preparation currently covers coverage and four-model coverage comparison; network and measured-point evaluation use the last selected fixed revisions. Capacity and timing evaluations are modeled outcomes, not guarantees of reliable delivery.
- AFP's E220-JP Field Survey firmware is a prototype. See [validation evidence](docs/validation.md) and the [firmware guide](firmware/README.md) for what has been verified. Dynamic routes, authenticated encryption, distributed time synchronization and regulatory compliance checking are not implemented. Do not rely on this software for safety-critical communication.
- Different radio technologies do not necessarily interoperate directly. See the [physical implementation plan](docs/physical-implementation.md) for equipment and bridging assumptions.

## Documentation

| Document | Content |
| --- | --- |
| [User guide](docs/usage.md) · [Network planning](docs/network-planning.md) | UI, CLI, model assumptions, AI-friendly inputs and outputs |
| [Regional environment profiles](docs/regional-environment.md) · [Managed elevation cache](docs/managed-environment-cache.md) · [Clamp and prepared cache](docs/managed-clamp-cache.md) | Automatic preparation of four data roles, cache and quality policies |
| [Registered environment data](docs/environment-data.md) · [Environment Data Explorer](docs/environment-explorer.md) | Advanced manual registration, height references, sampling and optional dependencies |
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
