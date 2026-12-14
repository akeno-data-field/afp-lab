# Architecture and contracts

The Python and browser implementations are the authoritative reference for the simulation and planning tools. `firmware/` additionally implements a two-node Field Survey v0.1 prototype. Source code and its tests define each implementation; logical diagrams do not establish deployed hardware or measured performance.

```mermaid
flowchart TD
    MP[Map Planner / Field document] --> CV[Coverage / network / measured points]
    CV --> PM[Propagation model]
    PM --> DEM[Ground and surface providers]
    DEM --> GSI[GSI DEM cache]
    DEM --> REG[Registered DEM / DSM revision]
    MP --> TP[Legacy terrain preparation]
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
| `afp_lab/field_config.py`, `afp_lab/formats.py` | Field validation/default catalog and explicit document-format boundary |
| `afp_lab/environment.py`, `afp_lab/planning_environment.py` | Normalized environment/model contracts, request-scoped providers, planning integration and provenance checks |
| `afp_lab/propagation.py`, `afp_lab/clutter_p2108.py` | Shared terrain/DSM/P.2108 evaluation, loss/geometry evidence and guarded native NTIA adapter |
| `afp_lab/raster_surface.py`, `afp_lab/surface_import.py`, `afp_lab/surface_quality.py` | Native-grid sampling, immutable DEM/DSM registration and fixed surface-use policies |
| `afp_lab/environment_cache.py`, `afp_lab/managed_rasters.py` | Paired asset acquisition, content-addressed preparation/normalization/quality caches |
| `afp_lab/regional_environment.py`, `afp_lab/managed_classification.py`, `afp_lab/classification_sources.py` | Regional source composition, native classification units and immutable references |
| `afp_lab/calculation_progress.py`, `afp_lab/web/calculation_progress.js` | Tracked calculations, cooperative cancel, coverage budget checkpoints and timing |
| `afp_lab/paths.py` | Bundled config and web resource paths |
| `afp_lab/terrain.py` | Baseline terrain physics, local projection and frozen legacy packet scenario |
| `afp_lab/coverage.py` | Grid planning, bounds, deterministic point predictions and inspection |
| `afp_lab/planner.py`, `afp_lab/web/planner.html` | Loopback HTTP service and map/coverage editor |
| `afp_lab/web/planner_state.js` | DOM-free equipment edits, current/comparison membership, Field metadata and bounded undo with host mementos |
| `afp_lab/web/planner_evaluation.js` | DOM-free input keys, preflight guidance, request ownership, frozen results, matching-result restoration and connectivity summaries |
| `afp_lab/web/planner_session.js` | Versioned workspace encoding/validation, editable inputs and opaque saved-result/stage references |
| `afp_lab/web/environment.js`, `afp_lab/web/environment_ui.js` | Field envelope, environment preflight/freshness keys, model/dataset controls, same-condition model comparison and physical/reference section rendering |
| `afp_lab/web/planner_comparison.js` | Computed representative cards and explicit preview/return/adopt controls through `AFPNetwork` |
| `afp_lab/web/planner_workspace.js`, `afp_lab/web/planner_workspace.css` | Real-map layout, one equipment inspector, current-result/problem views and purpose-specific entry points |
| `afp_lab/web/planner_tools.js` | One active tool pane, purpose catalog, contextual heading, close/focus behavior and routing over the original controls |
| `afp_lab/web/network_planner.js` | Network requests/detail views and the explicit `AFPNetwork` preparation/navigation bridge |
| `afp_lab/web/multi_radio.js`, `afp_lab/web/observation.js` | Existing radio-profile coverage and LoRa observation behavior, exposed through `AFPCoverage` and `AFPObservation` |
| `afp_lab/survey_overlay.py`, `afp_lab/observation_predictions.py`, `afp_lab/web/survey_overlay.js` | Mixed-schema measurement import, immutable source binding and separate exact-point prediction artifacts; no network demand or DEM needed for import |
| `afp_lab/web/observatory.html` | Self-contained experiment report visualization |
| `firmware/` | Portable C++ AFP core, direct Field Survey, E220 UART adapter and board/UI/logging integration; see the [firmware guide](../firmware/README.md) |

## Field document boundary

Editable files and HTTP `config` values use this explicit envelope. `data` is the internal Field object; the browser and calculation functions work with that object after validating the boundary.

```json
{
  "format": "afp-field",
  "schema_version": 2,
  "created_by": {"application": "afp-lab", "version": "0.9.0"},
  "data": {"geography": {}, "nodes": [], "messages": []}
}
```

The example shows the envelope only; real geography and equipment must still pass Field validation. `created_by.version` records the producer, while `format` and `schema_version` determine reader support. Unknown document formats, schema versions and envelope keys are rejected before interpreting their payload. A known version is not inferred from the producer's version number. Bare legacy Fields remain a lightweight input path; new exports always use this envelope. The project does not promise exact reproduction of all old numerical results or require a parallel legacy implementation for every new feature.

`formats.field_payload()` / `field_document()` and browser `AFPEnvironment.unwrapField()` / `encodeField()` implement the boundary. An older reader must not accept a new Field by silently dropping `environment` or `propagation`; those members are inside the versioned `data` payload. Existing old software cannot be repaired by metadata, so new exported files deliberately are not shaped like a bare legacy Field. Current readers reject unknown nested environment/model schemas and model IDs. `geography.dem_provider` is removed when the explicit environment owns ground selection, avoiding two conflicting elevation sources.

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

`decodeField()` validates this metadata before expanding inactive rows into the editing configuration. Exported active rows determine `installedIds`; decoding retains candidate IDs and settings. A legacy Field without this metadata retains its existing network rows as current equipment and starts with no optional candidates. Unconfigured map locations and legacy LoRa channel/relay flags are not converted into network roles. The ordinary network CLI evaluates the exported active subset. This metadata remains a Field extension; the separate workspace envelope below wraps the versioned Field with operating inputs and references. See [network planning](network-planning.md#map-first-equipment-editing) for the user-facing behavior and [usage](usage.md) for operation.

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

`AFPTools.open(toolId, options)` selects the view. Options can identify `sourceId`, `nodeId`, a setting `section`, a coverage `mode`, and whether to focus or scroll. `close`, `sync`, `openForTarget` and `reset` handle closing, context/availability updates, legacy target routing and a new document; `current`/`snapshot` expose view state. These operations do not establish new result validity or modify report formats. The engine scripts may show or hide inner results when requests complete, but they do not reopen an outer view that the user closed. The purpose controller itself does not change calculation algorithms or result validity. The single-station overlay has bounded import/snapshot endpoints and reuses the shared propagation path for new predictions. Baseline viewing and GSI calculations remain dependency-free; registered rasters and native P.2108 use optional dependencies.

Network entry points prepare the appropriate existing view and call the controller directly: `AFPNetwork.openConnection(sourceId?)`, `openFlow`, `openTemporal`, `openDesign` and `openOptimize`. `open()` selects communication conditions; `openEquipment(nodeId?)` selects the shared metadata table. `prepareSettingsView(section)` only switches the two named sections, their heading and accessibility state, so the controller can honor direct section requests without recursively opening a tool. The selected-equipment inspector continues to own physical movement, height and deletion.

`AFPCoverage.open(nodeId?, mode)` and `activate(mode, {nodeId})` expose the shared coverage purpose. The explicit action/selector can set the source, while ordinary map selection cannot. Profile mode computes the selected real profile or profile subset through the existing comparison endpoint and retains the editable catalog. Observation mode preserves the independent legacy LoRa/directional-power conditions. A frozen comparison's displayed source and settings remain separate from draft calculation inputs. `AFPObservation.open`/`activate` retain the detailed legacy LoRa ZIP workflow. `AFPSurveyOverlay.open` opens the lightweight mixed-schema overlay inside profile coverage. `AFPCoverage.overlayContext` separates frozen background geometry/profile from draft geometry/profiles/receiver height; `selectTechnology` aligns the measured mode with a computed profile or hides an unavailable background, and `showMeasuredOnly` restores measurements without reviving an unrelated old heatmap. Measured data is drawn on the same map, hidden during network previews, and keyed by radio plus sequence. No workflow automatically calibrates profiles. Opening coverage/observation/timing/settings or switching coverage modes does not start a calculation; the existing explicit load/capacity action described below can compute missing accounting results.

## Planner current-evaluation lifecycle

The main **配置を確認** and the same action in **接続評価の条件** call `AFPNetwork.checkPlacement()` on the current-plan projection through the existing `POST /api/network-plan`. They do not change requirements, include unused sites, optimize a layout or adopt a route. `AFPNetwork` exposes `evaluationState`, `selectEvaluationSource` and `allowsEditing` alongside the purpose-specific entry points, so the workspace can show results, select problem context and open tools without duplicating the engines.

The DOM-free `AFPPlannerEvaluation` exports `create`, `inputKey`, `preflight` and `summarizeReport`. Preflight produces equipment-specific or whole-plan input guidance before a request; it does not replace Python validation. `summarizeReport` validates the expected report structure and separates `predicted_feasible`, `unknown`, `below_margin` and `no_compatible_route`. It does not infer capacity or temporal success from connectivity.

The current-result key is a deterministic representation of evaluated input, separate from the canonical SHA-256 fingerprint used to bind saved network/flow reports:

| Included in the key | Excluded from the key |
| --- | --- |
| All registered node IDs, coordinates and antenna heights; current-plan network membership, roles, profiles, demand and minimum margin; actual radio-profile values and evidence/source fields; calculation origin and profile step; selected propagation model, ground dataset/revision, active surface or terminal-clutter inputs and effective extra-loss decisions. | Display names, selected equipment, map viewport, display layer, inactive environment drafts and descriptive clutter notes; comparison-only candidate choices that do not change current-plan membership. |

All physical locations are retained in the request and validated by the server, so changing even an unused location conservatively requires another check. Optional-candidate membership alone belongs to the comparison projection. Editing an applied radio profile's values invalidates the current report even if its ID is unchanged; unapplied profile edits are separately flagged before the current report can be used. Label-only changes update UI labels without rewriting the frozen report, its fingerprint, assignments or capacity/time results.

The controller has `syncKey`, `reset`, `begin`, `accept`, `restore`, `fail`, `finish` and `snapshot` operations. `begin` captures an immutable input snapshot and a ticket containing sequence, generation and key. A response is accepted only for the matching active ticket and generation with the same key; its nodes, geometry, roles, profiles, requirements and calculation conditions must also match the snapshot. The accepted record `{ticket, inputKey, inputSnapshot, response, summary}` is frozen. `restore(record, input)` accepts only a record previously accepted by that controller and matching the supplied input key; it creates a new generation and never restores pending-request ownership. A late response cannot become current after an edit, undo, Field load or newer request, even if undo returns to the former input values.

The lifecycle distinguishes `unevaluated`, `running`, `current`, `stale` and `error`, with input guidance shown separately. Input changes remove current route/flow overlays and downstream results. The last valid record can be inspected as a frozen-layout table and downloaded as result JSON; its old route coordinates are never drawn against the edited layout. Ordinary Field loading resets this evaluation context. Equipment undo can restore a matching completed record retained in its memento; reopening a workspace instead requires the server verification described below. Neither mechanism turns an unverified imported report into current evidence.

Transport ownership is separate from result validity. During this current-plan request, editing, Field loading and undo remain enabled. Invalidating the ticket does not abort the server calculation or release its run lock: another check or competing calculation waits until the actual request completes, and only its owner clears the pending flag. A failed request leaves equipment editable. Existing locking behavior for other calculations remains in place.

`openConnection(sourceId?)` requires an accepted current report and opens only its source/route selectors and link evidence. `openFlow` uses the existing flow/capacity accounting and preserves an existing assignment, including null selections; only a missing assignment starts with candidate 1 per eligible source. This explicit **通信量・容量を確認** action can compute missing flow/capacity results without terrain access. `openTemporal` opens only the timing pane after a current, applied capacity result and does not run a temporal evaluation. Unassigned demand, missing models and unapplied capacity-model edits remain explicit in the workspace summary. Problem context also distinguishes equipment changes already reflected on the map from the connection check still required after those changes.

## Planner workspace persistence and comparison

`AFPPlannerSession` exposes `SCHEMA`, `encode`, `decode` and `isWorkspace`. The main **作業を保存／作業を開く** writes `afp-planner-workspace-v2`. The detailed **通信網Field JSONを保存** writes the version-2 Field document for CLI input. Workspace decoding validates the complete envelope before applying it, including matching Field/membership IDs, referenced equipment, model/settings ranges and local run IDs/hashes. Version-1 workspaces remain a lightweight read path; unsupported versions are rejected, and every new save uses version 2.

| Workspace member | Contract |
| --- | --- |
| `schema` | Exactly `afp-planner-workspace-v2` for current exports. |
| `field` | `afp-field`, `schema_version: 2` envelope, including inactive-equipment metadata, applied radio profiles, environment and propagation inputs. |
| `installed_ids`, `optional_candidate_ids`, `selected_id` | Current equipment, comparison candidates and selected marker. Membership must agree with the Field. |
| `evaluation` | Null or `{run_id, plan_sha256, input_key}`; a reference, not an embedded trusted report. |
| `operation` | Route `selections`, applied `capacity_model`, editable `capacity_draft`, and `temporal_settings`; absent values are explicit nulls. |
| `observation_overlay` (optional) | Null or `{run_id, report_sha256, show, track, mode, selectedRowId, expanded}`. It references one immutable measured report; radio/sequence identifies a selected sample. Older workspace files may omit it. |
| `observation_predictions` (optional) | Null or `{run_id, report_sha256}` for a separate `afp-observation-predictions-v2` artifact. Its source reference must match `observation_overlay`; it never replaces the measured report. |
| `design` | Null or a saved-stage `reference`, UI `draft`, and local `checkpoints`. The draft retains the stage/confirmation, candidate and route/layout choices, model text, timing/search settings, chosen candidate and detached/stale state. |

The optional measured reference is restored through `POST /api/observation/overlay-open` with its expected report hash. New predictions use `POST /api/observation-overlay/predict` and reopen through `/api/observation-overlay/prediction-open`. Import and explicit source association keep the measured `afp-observation-overlay-v1` contract. Prediction rows are joined by `row_id` only after their `source_ref` run ID and hash match the measured artifact. Failure leaves the Field and original measurements available and explains the missing prediction. Opening a saved hypothesis does not establish that it matches the current draft. [Field measurement contracts](observation-v08.md) define the original import/binding evidence semantics; the new prediction contract is described below.

A design reference contains `{run_id, stage_id, plan_sha256}`; checkpoints identify `{run_id, stage_id}` with an optional label. No arbitrary filesystem path is accepted. The session module validates data and derives editing state through `decodeField`; it does not fetch artifacts, run calculations, trust report objects or restore the undo stack.

To reconnect a current evaluation, the browser calls `POST /api/network-plan/restore` with the saved run ID and opaque server-generated `plan_sha256`. The server verifies the stored report fingerprint and its saved Field/profile inputs without DEM access or a new evaluation. The browser additionally requires the restored input key to match the workspace's current projection before accepting the result. Comparison stages use the existing `design` resume action and verified stage chain; the saved plan fingerprint is checked before reconnecting the reference. Browser freshness keys and server canonical hashes serve different purposes: JavaScript does not recompute a canonical plan hash from parsed floating-point values. Display-name edits do not rewrite report hashes. When references are missing or invalid, editable equipment and conditions remain available while those results remain unconfirmed.

File import dispatch distinguishes workspace, versioned/bare legacy Field, design workflow and supported network-result schemas. A workflow reopens its saved original inputs and stages through the existing server path. A standalone `afp-network-plan-v1` or `afp-network-plan-v2` import is an explicitly historical read-only preview; it does not replace `cfg`, imply current evaluation or silently adopt equipment. The workspace is therefore portable as editing input, but its references still require the matching local result directory; full result and timeline exports retain their existing replay formats.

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

## Geography, environment and propagation

Map viewport, local-plane origin and physical equipment remain separate Field inputs. All supported models use horizontal distance in the existing local equirectangular projection, an effective Earth radius of 4/3, FSPL and the selected diffraction engine (single dominant knife edge or Delta-Bullington). They are planning approximations, not a 3D ray tracer or a probability-of-delivery model. Physical antenna altitude is always `DEM ground + antenna_m`; a DSM never raises an antenna automatically to a roof or canopy.

### Environment and model inputs

`data.environment` has schema `afp-environment-v1`. `ground` is `{kind: "gsi_dem"}` or `{kind: "registered_dem", dataset_id, revision_sha256}`. `surface` is null or `{kind: "dataset_surface"}`, meaning the surface files in the same registered revision. A surface requires registered ground, but DEM and DSM files may have different providers, grids, resolution, horizontal CRS and survey dates. The importer requires justified vertical units/reference alignment and retains individual source evidence; regional names do not establish alignment. See [registered environment data](environment-data.md) for import, immutable registration, sampling and data-quality contracts.

`sites` maps physical node IDs, as strings, to `{clutter: ...}`. `receiver_clutter` supplies the common terminal assumption for virtual coverage receivers and mobile measured points. Each clutter object has `type`, `reference_height_m`, `street_width_m`, `basis` and `note`. Types are `WATER_SEA`, `OPEN_RURAL`, `SUBURBAN`, `URBAN`, `TREES_FOREST` and `DENSE_URBAN`. Representative height and street width are scenario inputs; they are not extracted from photographs or inferred from DSM in this implementation. A station's recorded context remains attached to its ID through movement and undo; physical deletion removes its context. Changing the model retains unused surface/clutter settings as editable drafts. Switching to GSI clears a registered surface selection.

`data.propagation` has schema `afp-propagation-v1`, `model_id`, `extra_loss_policy`, `surface_sampling`, optional `diffraction_engine` and, for the obstacle-aware model, `obstacle_profile`. The supported sampling configuration is `{algorithm: "native-cell-entry-mid-exit-v1", curve_tolerance_cells: 0.1, max_transform_depth: 24}`. Unknown models, schemas and unsupported algorithms are rejected. The four model IDs have distinct numerical meanings:

| Model ID | Base calculation | Additional environment effect |
| --- | --- | --- |
| `fspl-dominant-knife-edge-v1` | FSPL and terrain diffraction between actual antenna positions | No building or vegetation geometry; configured extra loss follows its explicit policy when present. |
| `surface-dominant-knife-edge-v1` | FSPL and selected diffraction against registered DSM samples between actual antenna positions | DSM upper surface replaces the obstruction profile; P.2108 is not added. |
| `terrain-p2108-height-v1` | FSPL and terrain diffraction between reference positions at `max(actual height, representative clutter height)` above each endpoint's ground | NTIA P.2108 height-gain terminal correction for each end; DSM is not sampled or added. |
| `obstacle-aware-hybrid-v1` | FSPL and ground diffraction between actual endpoints | DSM occupied length and optional classification determine assumed hard diffraction increment, soft attenuation and terminal building loss. |

The model IDs retain their historical names; the independent `diffraction_engine` selects the implementation. Missing engine means `single-dominant-knife-edge-v1` (legacy). New GUI Fields explicitly choose `p526-16-delta-bullington-land-v1`, an independent P.526-16 Annex 1 §§3.1.1, 3.2 and 4.5 implementation with 4/3 effective Earth radius, uniform land assumptions (relative permittivity 15, conductivity 0.001 S/m, vertical polarization). It uses the maximum interior height at duplicate profile distances and bare ground at the endpoints. This is not ITU certification or site calibration. Saved sections may compare engines without changing the original result.

The regional profile is a Planner preparation contract, not a new propagation
model. `planner.environment_source_id` selects the paired elevation provider;
`planner.environment_classification_sources` selects the built-in GSI/WorldCover
roles; `planner.environment_quality_policy` sets the independent policy for new
managed revisions. `planner.environment_regional_snapshot` records the resolved
profile, bounds, elevation revision, actual classification references, policy,
and availability/warnings. The snapshot also lives under
`_explorer/managed-regional-snapshots/<SHA>.json`. The concrete
`environment.ground`, `environment.surface` and classification references are
resolved before RF evaluation. Automatic preparation is scoped to coverage
(including four-model coverage comparison); the network and actual-point paths
use the concrete selected references. Fixed mode supports custom data. See
[regional environment](regional-environment.md) for provider units and caches.

`environment.classification_layers` optionally pins immutable `{layer_id, revision_sha256}` references. They are consulted only by the obstacle-aware model. Classification evidence is not material identification; unclassified obstacles retain the selected Generic or explicit research hypothesis. See [environment data](environment-data.md#obstacle-classification) for data sources and limits.

For P.2108, the physical terrain line of sight is still calculated at the actual antenna heights. A raised reference ray is a base-loss convention, not a proposed installation and not proof that the physical path has line of sight. `physical_geometry` and `reference_geometry` make that distinction explicit. This implementation uses only the height-gain terminal model over its validated 30–3000 MHz domain, with required endpoint contexts. It does not mix in other P.2108 models. The [NTIA Python wrapper](https://github.com/NTIA/p2108-python), `proplib-p2108==1.1.0`, with its [native reference implementation](https://github.com/NTIA/p2108) is loaded only when needed; unavailable or mismatched native dependencies make that model unavailable, with no substitute formula. Provenance records the package, native library version and binary SHA-256. Native tests in [test_clutter_p2108.py](../tests/test_clutter_p2108.py) compare official vectors and separately check the degree-angle formula: the repository Wiki's old 8.769394 dB example is inconsistent with the verified native result, 25.539197259959444 dB for 1 GHz, 1.5 m height, 27 m street width and 20 m dense-urban reference height. That verification establishes implementation behaviour, not field accuracy or successful operation on every OS.

### Extra loss and evidence

In dB units, the common accounting is:

`total loss = FSPL + base diffraction + TX terminal clutter + RX terminal clutter + hard increment + soft attenuation + terminal building loss + effective extra loss`

Only the terms belonging to the selected model are applied; the P.2108 and DSM obstacle terms are not stacked.

`predicted RSSI = TX power + total antenna gain - total loss`

A nonzero legacy `extra_loss_db` can already contain an assumed clutter allowance. Non-terrain models therefore require an explicit decision for active nonzero profiles at the engine boundary. New GUI environment-aware evaluations record omission of an unspecified allowance automatically; existing raw Field/CLI semantics and previously saved results are retained. `extra_loss_policy[profile_id]` contains `settings` (the five exact numeric RF settings), `action` (`retain` or `omit`), `basis` (`non_clutter` or `unspecified`) and `note`. Retention requires `non_clutter` and a nonempty explanation, such as a separately estimated feeder loss. Omission sets only the calculation's effective extra loss to zero. The configured profile is preserved. A change to any captured setting invalidates the decision; the GUI can renew an omission, but a stale retain decision requires review. Zero configured extra loss needs none. The single-profile geography path uses ID `__default__`. A same-condition model comparison applies the same reviewed decisions to each model.

`afp-link-prediction-v2` retains the compact `profile` array `[distance_m, obstruction_with_bulge_m, actual_ray_m, fresnel_radius_m]` and adds `ground_profile`, nullable `surface_profile` and nullable `reference_profile`. `physical_geometry` describes actual endpoints and their line of sight/Fresnel clearance; only P.2108 has a separate `reference_geometry`. `los` and `los_basis` refer to physical geometry, not the raised ray. `loss_breakdown` contains `fspl_db`, `base_diffraction_db`, `clutter_tx_db`, `clutter_rx_db`, applicable `hard_increment_db`, `soft_db`, `terminal_building_db`, `configured_extra_loss_db`, `extra_loss_db` and `total_loss_db`. Point/section inspection includes detailed provenance; grid cells keep summary geometry, quality flags and loss components without duplicating full profiles. The UI draws the actual ray as a solid line and the P.2108 reference ray as a dashed line.

Required missing ground/surface samples, a reversal beyond the frozen quality policy, and ambiguous endpoint geometry in the DSM upper-surface model produce unknown predictions with explicit reasons, not zero loss or a failed connection. New managed revisions default to `clamp-v1` (effective DSM = max(DEM, DSM), quality evidence retained); existing fixed/legacy policies are unchanged. Bounded Clamp and Strict are explicit alternatives. Missing classification is handled by the selected height-only hypothesis, not by inventing a class. The DSM cannot distinguish open space below a roof, bridge or canopy. Global dependency, missing registered revision, changed file hash, unsupported configuration and computation-budget failures stop the relevant calculation; they are not converted into thousands of fictitious missing cells. NoData is never replaced with a different source or zero elevation. Numerical resolution is not measurement accuracy, and neither these models nor their extra-loss choices infer weather, multipath, material penetration, noise or probabilistic delivery.

### Runs, reports and inspection

Coverage, radio comparison and network planning share `planning_environment` / `propagation.evaluate_link()`. Environment-aware results use `afp-coverage-v2`, `afp-radio-comparison-v2` and `afp-network-plan-v2`. Supported v1 result readers remain for existing artifacts and baseline fixtures; unknown schema versions are rejected. The existing report shape is retained, with normalized `plan.environment` and `plan.propagation` plus:

| Member | Meaning |
| --- | --- |
| `created_by` | Producer identity/version. |
| `request_snapshot` | Versioned input `field_document` and calculation options. |
| `environment_snapshot` | `afp-environment-snapshot-v1`: normalized `config`, `config_sha256` and resolved provider/data revision evidence. |
| `propagation_snapshot` | `afp-propagation-snapshot-v1`: normalized model config/hash, Earth/distance/diffraction assumptions and applicable native-library identity. |
| `execution_metrics` | Geometry and radio-evaluation work, including evaluated pairs. |
| `source_kind` | `gsi_dem`, `registered_raster` or explicitly synthetic test data. |

Saved summary maps and frozen graphs can be opened without the optional dependencies or original rasters. Recomputing a section requires the same supported model implementation and matching environment provenance. GSI inspection uses cache-only tiles; registered inspection verifies the saved revision. An unavailable or changed dependency/data revision asks for a new evaluation rather than presenting a newly calculated section as the old prediction. Radio point inspection passes the original `request_snapshot.field_document`, preserving all site-context references instead of reconstructing a one-node Field. A local report is not an authenticated measurement.

Coverage supports a 15 km radius, 50–500 m spacing and a hard 10,000-cell limit. The cumulative thresholds are four million geometry samples, twelve million profile evaluations and four million classification work units where applicable. In tracked environment-aware GUI coverage they pause at a completed cell boundary and allow continuation without rebuilding completed cells; legacy/untracked runs and network evaluations retain their hard budgets. Per-link hard limits and bounded caches remain. Native DSM sampling does not coarsen silently when a budget is exceeded. Successful tracked runs record separate timing evidence without changing the immutable report. The UI begins with a modest 1 km/100 m DSM grid. Physical sources remain within ±15 km per axis of the origin; virtual coverage receivers may extend to ±30 km. Each cell is one point estimate. Off-grid positions are null and separation under one metre is unknown. Pairwise network planning requires 2–20 nodes. Refer to [network planning](network-planning.md) for radio/profile/route limits.

`GET /api/environment/capabilities` describes supported formats and available models without loading elevation files. `GET /api/environment/datasets` lists public registered metadata and revisions without exposing source paths. `POST /api/environment/compare` takes `{config, target, coverage?, profiles, models}`, where target is `coverage` or `network`; it evaluates separate model contexts with common placement, ground, radio, diffraction-engine and extra-loss conditions. Registered raster resources and exact ordered point batches may be shared only within this request; model budgets and results remain separate. `afp-model-comparison-v1` returns one result per requested model with state `complete` and its full report, or `unavailable` and a reason. The UI retains all four columns, supports individual saved-result views and downloads, and saves/reopens the comparison JSON separately. A comparison is not an automatic choice of the most accurate model.

### Measured points and downstream calculations

`POST /api/observation-overlay/predict` takes `{run_id, report_sha256, config, source_id, antenna_m, profiles}`. The IDs/hash identify an existing measured overlay; they do not permit an arbitrary path. It writes a separate `afp-observation-predictions-v2` artifact with `source_ref`, stable `row_id` prediction rows, `prediction_context`, environment/model snapshots, metrics and summary. A prediction is numeric with loss/geometry evidence, or unknown with a reason. It never rewrites the measured rows. The initial power assumption is explicitly `symmetric_profile_tx`; separate measured uplink/downlink records are preserved, and residuals are reported only when the associated source matches the measurement. `/api/observation-overlay/prediction-open` verifies the prediction hash before reopening it. Neither import nor model switching automatically recalibrates profiles.

A frozen v2 network report feeds the existing flow, capacity, temporal, optimization and design contracts. Their schema families remain v1 because they consume a frozen graph rather than recalculate radio propagation. Their canonical parent fingerprint includes the v2 report, snapshots and data identity. Changing the model, revision, endpoint geometry or effective RF assumptions invalidates that ancestor and all downstream current results. Restoring a graph and its descendants uses the exact saved hash; it does not normalize or migrate the parent before hashing. Design subset/adoption preserves environment/model provenance and Field configuration. A frozen result can be inspected without native dependencies, while a fresh network evaluation must pass the dependency gate.

Legacy `terrain.prepare()` and the standalone LoRa observation/packet experiment retain their baseline scope. They reject unsupported environment selections instead of quietly calculating with GSI terrain alone; the UI directs new-model observations to **実測を重ねる**. Packet engine collision and half-duplex assumptions are unchanged. It still cannot infer interference from below-threshold signals. Sample RF settings are experimental inputs, not device programming or legal approval.

### Local API boundary

All calculation, restore and prediction routes retain loopback Host/Origin/token checks, bounded payloads and run ownership. RF requests identify registered datasets by ID and revision; the local Explorer/managed preparation routes resolve bounded, consented source plans or import local inputs. The CLI remains available for manual registration (see [environment data](environment-data.md)). Acquisition is not an RF-evaluation network fallback. Dataset metadata listing omits filesystem paths. Saved artifacts are referenced through validated run IDs and hashes, and malformed/unsupported documents fail before execution. Release of a run lock follows calculation completion and precedes sending the response, allowing the browser's next dependent request without treating a late response as current.

## Field Survey firmware v0.1

The C++ `AFPCore` preserves the version-1 header and DATA/ACK behavior for a direct two-node experiment. Its send queue, pending ACKs and duplicate window have fixed capacities and expiry; it does not port the simulator's relay behavior. Python/C++ wire vectors verify byte compatibility within the firmware's supported frame limit. The final AFP destination remains separate from the physical link destination, which defaults to broadcast. Queue admission, UART submission, an AFP ACK and a valid application response are separate observations.

`AFPFieldSurvey` provides the mobile measurement engine and fixed responder; `AFPRadioE220` handles bounded UART parsing, optional packet RSSI and paced writes. `AFPBoard` supplies board pins, the monotonic clock and a saved readback profile. `AFPCardputer` handles GNSS, microSD, display, keyboard and sound independently of the protocol core. PING/PONG correlation, scheduling, record semantics and the E220 frame budget are specified in [the firmware protocol contract](../firmware/PROTOCOL.md); setup and build instructions belong in [the firmware guide](../firmware/README.md).

The firmware's CSV/JSON session records are separate from the simulator's schema-1 JSONL streams; automatic import into the existing Collector/Observatory is not implemented. Cross-compilation and native tests exercise software behavior only. Real E220 timing, simultaneous peripheral operation and field performance still require physical verification. SX1262 transmission, multi-hop firmware and dual-radio bridging remain planned research, not equivalent capabilities hidden behind the interface.
