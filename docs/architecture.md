# Architecture and contracts

The Python and browser implementations are the authoritative reference for the simulation and planning tools. `firmware/` additionally implements a two-node Field Survey v0.1 prototype. Source code and its tests define each implementation; logical diagrams do not establish deployed hardware or measured performance.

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
| `afp_lab/web/planner_state.js` | DOM-free equipment edits, current/comparison membership, Field metadata and bounded undo with host mementos |
| `afp_lab/web/planner_evaluation.js` | DOM-free input keys, preflight guidance, request ownership, frozen results, matching-result restoration and connectivity summaries |
| `afp_lab/web/planner_session.js` | Versioned workspace encoding/validation, editable inputs and opaque saved-result/stage references |
| `afp_lab/web/planner_comparison.js` | Computed representative cards and explicit preview/return/adopt controls through `AFPNetwork` |
| `afp_lab/web/planner_workspace.js`, `afp_lab/web/planner_workspace.css` | Real-map layout, one equipment inspector, current-result/problem views and purpose-specific entry points |
| `afp_lab/web/planner_tools.js` | One active tool pane, purpose catalog, contextual heading, close/focus behavior and routing over the original controls |
| `afp_lab/web/network_planner.js` | Network requests/detail views and the explicit `AFPNetwork` preparation/navigation bridge |
| `afp_lab/web/multi_radio.js`, `afp_lab/web/observation.js` | Existing radio-profile coverage and LoRa observation behavior, exposed through `AFPCoverage` and `AFPObservation` |
| `afp_lab/survey_overlay.py`, `afp_lab/web/survey_overlay.js` | Safe mixed-schema Field Survey import, single-station measured map layer, immutable source binding and exact-point hypotheses; no network demand or DEM needed for import |
| `afp_lab/web/observatory.html` | Self-contained experiment report visualization |
| `firmware/` | Portable C++ AFP core, direct Field Survey, E220 UART adapter and board/UI/logging integration; see the [firmware guide](../firmware/README.md) |

## Planner equipment editing state

The live `cfg` is the shared editing source: `cfg.nodes` holds registered geometry, and `cfg.network.nodes` holds configured roles, compatible profiles and demand, including unused eligible equipment. The selected-equipment inspector and existing full table reuse the same controls and update that data. **＋ 測定・設置地点** uses the same physical-node state with no network metadata. The workspace moves the original map/editor DOM rather than creating another map; existing map handlers and evaluation endpoints remain in use. It requires no frontend build or additional runtime package.

`planner_state.js` manages physical/network edits, selection and two independent ID sets. `installedIds` projects current-plan equipment; `optionalCandidateIds` adds selected sites to the staged comparison projection. Only observation/relay nodes without a `demand` property may be inactive or optional; required nodes remain included. Unchecking a comparison candidate does not change installation membership. Both API projections retain the original Field geometry and use the existing network engines. Selection alone changes neither the experiment destination nor the coverage source.

Equipment undo stores up to 40 prior editing snapshots, including geometry, network metadata, membership and relevant host selection state. The host's `getMemento`/`restoreMemento` hooks additionally retain references to the matching completed evaluation, route choices, capacity/time results, operating conditions and comparison state. Reports are not copied into each equipment snapshot. Undo restores the editing data and memento before notifying listeners; the evaluation controller still checks the restored input key before making a result current. Same-value equipment edits do not consume history. `capture`/`transact` may use `forceHistory` for an explicit adoption that changes operating settings while retaining the same equipment. Adoption is one such transaction, so one undo restores its prior working state. Opening another Field/workspace or starting a new Field resets history; the undo stack is not persisted.

Field export keeps all registered `nodes` but writes only current equipment to `network.nodes`. It preserves unused equipment through `planner.equipment`:

| Member | Contract |
| --- | --- |
| `schema` | Exactly `afp-planner-equipment-v1`. |
| `inactive_nodes` | Complete network metadata for unused eligible nodes, referencing existing physical IDs and not overlapping exported `network.nodes`. |
| `optional_ids` | Up to eight distinct eligible node IDs selected for comparison, whether currently included or unused. |

`decodeField()` validates this metadata before expanding inactive rows into the editing configuration. Exported active rows determine `installedIds`; decoding retains candidate IDs and settings. A legacy Field without this metadata retains its existing network rows as current equipment and starts with no optional candidates. Unconfigured map locations and legacy LoRa channel/relay flags are not converted into network roles. The ordinary network CLI evaluates the exported active subset. This metadata remains a Field extension; the separate workspace envelope below wraps that Field with operating inputs and references, without changing the result-report formats. See [network planning](network-planning.md#map-first-equipment-editing) for the user-facing behavior and [usage](usage.md) for operation.

## Planner purpose-specific tools

`planner_tools.js` loads after the workspace/comparison scripts and before startup configuration is applied. It moves the original control/result elements into one `pwToolPanel` below the existing map; it does not clone forms, create another map, or copy editing/evaluation state. Each `pwToolView-<tool>` is an outer visibility boundary. The controller shows one view at a time and provides a purpose/context heading and **地図へ戻る**. **設定・ツール** opens a compact catalog, while result and equipment actions can go directly to the corresponding tool. A comparison preview temporarily suspends the tool pane without making it another editing surface.

| Tool ID | Existing content |
| --- | --- |
| `connection` | `npSelectors` and `npDetail`: current source, route, hop metrics and terrain section. |
| `network-settings` | `npPanel`: `npConditionFields` or `npEquipmentFields`, both inside the original `npControls` fieldset. |
| `flow` | `npFlowDetail`, retaining `npCapacity` and the shared route assignment. |
| `temporal` | `npTemporal`, detached from the former flow-panel nesting. |
| `design` | `npDesign`: the six-stage human-guided workflow. |
| `optimize` | `npOptimization`: the existing fixed-layout route/operating-policy search. |
| `coverage` | Explicit profile or LoRa-observation mode, reusing `mrPanel`/display/detail controls or `coveragePanel`. |
| `observation` | `obsPanel` and the shared LoRa observation display/inspection controls. |
| `field` | The existing Field settings and map/origin controls. |
| `research` | The existing shared LoRa assumptions or packet-experiment controls/results. |
| `catalog` | Purpose links to these tools; it contains no duplicate evaluation forms. |

`AFPTools.open(toolId, options)` selects the view. Options can identify `sourceId`, `nodeId`, a setting `section`, a coverage `mode`, and whether to focus or scroll. `close`, `sync`, `openForTarget` and `reset` handle closing, context/availability updates, legacy target routing and a new document; `current`/`snapshot` expose view state. These operations do not establish new result validity or modify report formats. The engine scripts may show or hide inner results when requests complete, but they do not reopen an outer view that the user closed. The purpose controller itself does not change calculation algorithms or result validity. The single-station observation extension below adds its own bounded import/snapshot endpoints while reusing existing terrain calculations; runtime dependencies remain unchanged.

Network entry points prepare the appropriate existing view and call the controller directly: `AFPNetwork.openConnection(sourceId?)`, `openFlow`, `openTemporal`, `openDesign` and `openOptimize`. `open()` selects communication conditions; `openEquipment(nodeId?)` selects the shared metadata table. `prepareSettingsView(section)` only switches the two named sections, their heading and accessibility state, so the controller can honor direct section requests without recursively opening a tool. The selected-equipment inspector continues to own physical movement, height and deletion.

`AFPCoverage.open(nodeId?, mode)` and `activate(mode, {nodeId})` expose the shared coverage purpose. The explicit action/selector can set the source, while ordinary map selection cannot. Profile mode computes the selected real profile or profile subset through the existing comparison endpoint and retains the editable catalog. Observation mode preserves the independent legacy LoRa/directional-power conditions. A frozen comparison's displayed source and settings remain separate from draft calculation inputs. `AFPObservation.open`/`activate` retain the detailed legacy LoRa ZIP workflow. `AFPSurveyOverlay.open` opens the lightweight mixed-schema overlay inside profile coverage. `AFPCoverage.overlayContext` separates frozen background geometry/profile from draft geometry/profiles/receiver height; `selectTechnology` aligns the measured mode with a computed profile or hides an unavailable background, and `showMeasuredOnly` restores measurements without reviving an unrelated old heatmap. Measured data is drawn on the same map, hidden during network previews, and keyed by radio plus sequence. No workflow automatically calibrates profiles. Opening coverage/observation/timing/settings or switching coverage modes does not start a calculation; the existing explicit load/capacity action described below can compute missing accounting results.

## Planner current-evaluation lifecycle

The main **配置を確認** and the same action in **接続評価の条件** call `AFPNetwork.checkPlacement()` on the current-plan projection through the existing `POST /api/network-plan`. They do not change requirements, include unused sites, optimize a layout or adopt a route. `AFPNetwork` exposes `evaluationState`, `selectEvaluationSource` and `allowsEditing` alongside the purpose-specific entry points, so the workspace can show results, select problem context and open tools without duplicating the engines.

The DOM-free `AFPPlannerEvaluation` exports `create`, `inputKey`, `preflight` and `summarizeReport`. Preflight produces equipment-specific or whole-plan input guidance before a request; it does not replace Python validation. `summarizeReport` validates the expected report structure and separates `predicted_feasible`, `unknown`, `below_margin` and `no_compatible_route`. It does not infer capacity or temporal success from connectivity.

The current-result key is a deterministic representation of evaluated input, separate from the canonical SHA-256 fingerprint used to bind saved network/flow reports:

| Included in the key | Excluded from the key |
| --- | --- |
| All registered node IDs, coordinates and antenna heights; current-plan network membership, roles, profiles, demand and minimum margin; actual radio-profile values and evidence/source fields; calculation origin, DEM provider and profile step. | Display names, selected equipment, map viewport, display layer and comparison-only candidate choices that do not change current-plan membership. |

All physical locations are retained in the request and validated by the server, so changing even an unused location conservatively requires another check. Optional-candidate membership alone belongs to the comparison projection. Editing an applied radio profile's values invalidates the current report even if its ID is unchanged; unapplied profile edits are separately flagged before the current report can be used. Label-only changes update UI labels without rewriting the frozen report, its fingerprint, assignments or capacity/time results.

The controller has `syncKey`, `reset`, `begin`, `accept`, `restore`, `fail`, `finish` and `snapshot` operations. `begin` captures an immutable input snapshot and a ticket containing sequence, generation and key. A response is accepted only for the matching active ticket and generation with the same key; its nodes, geometry, roles, profiles, requirements and calculation conditions must also match the snapshot. The accepted record `{ticket, inputKey, inputSnapshot, response, summary}` is frozen. `restore(record, input)` accepts only a record previously accepted by that controller and matching the supplied input key; it creates a new generation and never restores pending-request ownership. A late response cannot become current after an edit, undo, Field load or newer request, even if undo returns to the former input values.

The lifecycle distinguishes `unevaluated`, `running`, `current`, `stale` and `error`, with input guidance shown separately. Input changes remove current route/flow overlays and downstream results. The last valid record can be inspected as a frozen-layout table and downloaded as result JSON; its old route coordinates are never drawn against the edited layout. Ordinary Field loading resets this evaluation context. Equipment undo can restore a matching completed record retained in its memento; reopening a workspace instead requires the server verification described below. Neither mechanism turns an unverified imported report into current evidence.

Transport ownership is separate from result validity. During this current-plan request, editing, Field loading and undo remain enabled. Invalidating the ticket does not abort the server calculation or release its run lock: another check or competing calculation waits until the actual request completes, and only its owner clears the pending flag. A failed request leaves equipment editable. Existing locking behavior for other calculations remains in place.

`openConnection(sourceId?)` requires an accepted current report and opens only its source/route selectors and link evidence. `openFlow` uses the existing flow/capacity accounting and preserves an existing assignment, including null selections; only a missing assignment starts with candidate 1 per eligible source. This explicit **通信量・容量を確認** action can compute missing flow/capacity results without terrain access. `openTemporal` opens only the timing pane after a current, applied capacity result and does not run a temporal evaluation. Unassigned demand, missing models and unapplied capacity-model edits remain explicit in the workspace summary. Problem context also distinguishes equipment changes already reflected on the map from the connection check still required after those changes.

## Planner workspace persistence and comparison

`AFPPlannerSession` exposes `SCHEMA`, `encode`, `decode` and `isWorkspace`. The main **作業を保存／作業を開く** uses the versioned `afp-planner-workspace-v1` envelope. The detailed **通信網Field JSONを保存** retains the existing Field-only format for CLI input. Workspace decoding validates the complete envelope before applying it, including matching Field/membership IDs, referenced equipment, model/settings ranges and the form of local run IDs and hashes.

| Workspace member | Contract |
| --- | --- |
| `schema` | Exactly `afp-planner-workspace-v1`. |
| `field` | Existing editable Field export, including inactive-equipment metadata and applied radio profiles. |
| `installed_ids`, `optional_candidate_ids`, `selected_id` | Current equipment, comparison candidates and selected marker. Membership must agree with the Field. |
| `evaluation` | Null or `{run_id, plan_sha256, input_key}`; a reference, not an embedded trusted report. |
| `operation` | Route `selections`, applied `capacity_model`, editable `capacity_draft`, and `temporal_settings`; absent values are explicit nulls. |
| `observation_overlay` (optional) | Null or `{run_id, report_sha256, show, track, mode, selectedRowId, expanded}`. It references one immutable measured report; radio/sequence identifies a selected sample. Older workspace files may omit it. |
| `design` | Null or a saved-stage `reference`, UI `draft`, and local `checkpoints`. The draft retains the stage/confirmation, candidate and route/layout choices, model text, timing/search settings, chosen candidate and detached/stale state. |

The optional measured reference is restored through `POST /api/observation/overlay-open` with its expected report hash. Failure leaves the Field editable and explains the unavailable measured artifact. Import, explicit source association and point evaluation save separate `afp-observation-overlay-v1` snapshots; source changes do not mutate prior measurements. [Field measurement contracts](observation-v08.md) define those endpoints and evidence semantics.

A design reference contains `{run_id, stage_id, plan_sha256}`; checkpoints identify `{run_id, stage_id}` with an optional label. No arbitrary filesystem path is accepted. The session module validates data and derives editing state through `decodeField`; it does not fetch artifacts, run calculations, trust report objects or restore the undo stack.

To reconnect a current evaluation, the browser calls `POST /api/network-plan/restore` with the saved run ID and opaque server-generated `plan_sha256`. The server verifies the stored report fingerprint and its saved Field/profile inputs without DEM access or a new evaluation. The browser additionally requires the restored input key to match the workspace's current projection before accepting the result. Comparison stages use the existing `design` resume action and verified stage chain; the saved plan fingerprint is checked before reconnecting the reference. Browser freshness keys and server canonical hashes serve different purposes: JavaScript does not recompute a canonical plan hash from parsed floating-point values. Display-name edits do not rewrite report hashes. When references are missing or invalid, editable equipment and conditions remain available while those results remain unconfirmed.

File import dispatch distinguishes workspace, legacy Field, design workflow and network result schemas. A workflow reopens its saved original inputs and stages through the existing server path. A standalone `afp-network-plan-v1` import is an explicitly historical read-only preview; it does not replace `cfg`, imply current evaluation or silently adopt equipment. The workspace is therefore portable as editing input, but its references still require the matching local result directory; full result and timeline exports retain their existing replay formats.

`planner_comparison.js` renders representative cards from the stored temporal stage and sends explicit actions through `AFPNetwork`. It does not compute new candidates or infer missing metrics. Labels for a shared representative are merged, equipment changes are compared with current-plan IDs, and routes/conditions remain inspectable. The detailed six-stage workflow remains the source of comparison choices and full candidate tables.

The `design` preview action validates the saved chain and builds the candidate subset response without saving a new run, fetching DEM or rerunning the models. A separate preview record supplies the frozen geometry, selected routes, model/settings and temporal summary. Its map layer does not mutate working `cfg`, membership or selection. While that layer is active, edits are blocked and the banner provides **作業中の案に戻る** and the explicit **この案を採用** action. A historical-condition preview is labelled and cannot be adopted against the current conditions. The user can instead explicitly reopen the saved design inputs.

Adoption validates a condition-meeting candidate, writes a new frozen subset run on the server and applies the chosen equipment, assignment, capacity model and temporal settings in one undoable workspace action. The evaluation record and downstream references participate in that transaction; failure or preview alone does not adopt a partial working state. Stage timing metrics are retained as saved summaries. Stages do not store complete temporal sample/frame traces, so full timelines require running the existing temporal evaluator. The [network planning API](network-planning.md#interactive-network-design-human-guided-stages) specifies stage actions, limits and evidence semantics.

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

Multi-radio coverage uses `radio_coverage.compare()` and explicit `plan.radio_profile` snapshots without mutating the legacy geography or E220 observation state. `radio_planner_api.py` exposes the bundled profile catalog and local comparison/point-inspection routes under the existing Host/Origin/token and run-lock checks. The browser uses an independent display layer and the same `afp-radio-comparison-v1` schema as the CLI; an imported report is a local, untrusted prediction, not an authenticated measurement. The point endpoint validates bounded geometry, recomputes one cell using cache-only DEM and compares its values and tile provenance before returning the terrain profile. See [network planning](network-planning.md) for the API and interpretation.

Network Planning uses `network_plan.evaluate()` for both the CLI and local Planner. `network_planner_api.py` validates the candidate layout before DEM access, saves the editable Field snapshot separately from the `afp-network-plan-v1` report, and restores individual sections by validated run ID and link identity, checking frozen predictions and cached tile provenance. `network_planner.js` reuses Field geometry and the map, with a distinct role and route overlay. `network_flow.evaluate()` accounts for a selected route per source on the frozen report, preserving directed/profile-specific link totals and per-node payload conservation; the local flow endpoint and CLI reuse that function without DEM access. It does not change the AFP packet simulator, E220 observation importer or Multi-Radio Coverage calculations. See [network planning](network-planning.md) for the contracts and limits.

## Field Survey firmware v0.1

The C++ `AFPCore` preserves the version-1 header and DATA/ACK behavior for a direct two-node experiment. Its send queue, pending ACKs and duplicate window have fixed capacities and expiry; it does not port the simulator's relay behavior. Python/C++ wire vectors verify byte compatibility within the firmware's supported frame limit. The final AFP destination remains separate from the physical link destination, which defaults to broadcast. Queue admission, UART submission, an AFP ACK and a valid application response are separate observations.

`AFPFieldSurvey` provides the mobile measurement engine and fixed responder; `AFPRadioE220` handles bounded UART parsing, optional packet RSSI and paced writes. `AFPBoard` supplies board pins, the monotonic clock and a saved readback profile. `AFPCardputer` handles GNSS, microSD, display, keyboard and sound independently of the protocol core. PING/PONG correlation, scheduling, record semantics and the E220 frame budget are specified in [the firmware protocol contract](../firmware/PROTOCOL.md); setup and build instructions belong in [the firmware guide](../firmware/README.md).

The firmware's CSV/JSON session records are separate from the simulator's schema-1 JSONL streams; automatic import into the existing Collector/Observatory is not implemented. Cross-compilation and native tests exercise software behavior only. Real E220 timing, simultaneous peripheral operation and field performance still require physical verification. SX1262 transmission, multi-hop firmware and dual-radio bridging remain planned research, not equivalent capabilities hidden behind the interface.
