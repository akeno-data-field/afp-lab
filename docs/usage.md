# Usage / 操作ガイド

Python 3.10+; use `python3` if that is your executable. Run all commands in the repository root. No MCU, package installation or internet access is needed for the bundled packet simulations. Registered raster and native P.2108 calculations/tests use the optional dependencies described in [environment data](environment-data.md). The planner UI is primarily Japanese.

## 1. Protocol Research (offline)

```sh
python -m unittest -v
python -m afp_lab.lab --out experiments/demo --open
python -m afp_lab.lab configs/scenarios/02_collision.json configs/scenarios/05_staggered.json --out experiments/timing --open
python -m afp_lab.lab --collect experiments/demo/traces/01 experiments/demo/traces/06 --out experiments/replay --open
```

Open `index.html` in the output directory if needed. Each run saves `experiments.json`, the self-contained HTML and, for simulation, `traces/NN/manifest.json`, node plans and JSONL streams. Use a fresh `--out` directory to preserve earlier runs; reuse overwrites known report files. The report's internal engine version remains 0.6.0 because v0.7 adds planning coverage, not a changed packet engine.

The usual Python test and startup commands remain unchanged. Developers with Node.js can optionally run `node --test tests/web/*.test.cjs` to check planner state. This adds no runtime dependency or frontend build step.

## 2. Radio Field Research (map)

```sh
python -m afp_lab.planner --open
```

Stop with Ctrl+C. If port 8765 is occupied, stop the previous server or add `--port 8766`. Open the indicated loopback URL if the browser does not start. To reuse a saved layout/cache:

```sh
python -m afp_lab.planner --config private/my-field.json --cache dem-cache --open
```

Create the private directory and place your own field file there first. Without `--config`, `configs/geography/catalog.json` selects the historical Akeno example. To start with a small current-default single-station Field, use `--config configs/geography/tatsuno-coverage.json` or `--config configs/geography/akeno-coverage.json`. The main view is the real map with one equipment editor alongside it, or below it on narrow screens.

### Place and edit equipment

Use **新規フィールド** for a new region, move the map, then place the first station. Its position establishes the local origin (physical devices must be within +/-15 km per axis). Existing nonempty Fields do not move their origin automatically; use **フィールド・地図の設定** if needed. New Fields start with GSI terrain, Delta-Bullington diffraction and zero additional loss; opening an old Field preserves its original settings.

For a single temporary transmitter or proposed site, choose **＋ 測定・設置地点** and click the map. It has geometry and antenna height, with no network role or demand. Select **この機器から届く範囲を見る** to predict coverage or **実測を重ねる** to load measurements. Role, profile and demand controls stay folded under **通信網の設計にも使う** until needed; assigning a role returns to the usual network editor. The network-design steps below are optional for this use.

1. Choose **＋ 観測端末**, **＋ 中継候補**, or **＋ 収集拠点**, then click the location on the map. Esc or 配置をキャンセル cancels placement. A new sensor has provisional demand of 32 B every 300 seconds; review it. Radio profiles start unselected.
2. Select a map marker or use **編集する機器**. Edit its name, height, role, compatible profiles and demand in the inspector. **設定・ツール → 機器を一覧で編集** opens the full equipment table over the same data. Existing Field nodes are not automatically assigned roles or radio profiles. Selecting equipment does not change a coverage source; **この機器から届く範囲を見る** is the explicit action for using that equipment as the source.
3. Use **地図上で移動**, then click the new location. Coordinates and the independent legacy channel/relay settings remain in the expandable details. **削除** removes the equipment and its observation requirement; **元に戻す** restores them together. The equipment editor keeps up to 40 actions. Adopting a comparison is one undoable action, including its equipment, operating settings and results. Opening another Field/workspace or starting a new Field begins a new history.
4. For demand-free observation/relay nodes, choose **この配置案で使う** independently from **設置する・しないを比較する**. A newly placed relay candidate is initially unused in the current plan and selected for comparison. Required data sources and collectors cannot be excluded. Removing a comparison check does not install or disable the node.
5. Use **作業を保存／作業を開く** in the toolbar to retain equipment, comparison choices, operating conditions and saved-result references. The detailed **通信網Field JSONを保存** exports CLI-compatible editable input. See [saving and reopening](#save-and-reopen-a-workspace) below for the distinction.

### Choose the installation environment and propagation model

Open **地形・周辺環境** below the current-placement summary. The resolved environment inputs are shared by coverage, network connectivity and predictions at measured points; switching a selector does not start a calculation. Automatic regional data preparation currently runs only before coverage (including four-model coverage comparison). Connectivity and actual measurement-point prediction use the last selected concrete elevation/classification revisions.

| Calculation method | Inputs and interpretation |
| --- | --- |
| 地形のみ | Use GSI ground elevation or a registered DEM. It does not include the height of individual buildings or trees. |
| 周辺環境で補正（P.2108） | Set the surrounding category and representative height at each used station and at the virtual receiving points. The reference height is a base-loss assumption; the actual installation height stays in the equipment inspector. This mode does not add DSM loss. |
| 地表面を使う（DSM） | Select a regional profile for automatic coverage preparation or a fixed DEM/DSM revision. DEM defines ground and DSM defines obstacle tops. An antenna below the DSM upper surface is unknown because open space under a roof or canopy cannot be resolved. |
| 障害物を考慮する（DSM推定） | Estimate terrain diffraction and additional obstacle loss using height and path length. Regional profiles prepare the enabled building and land-cover sources automatically for coverage; fixed mode permits manual selection. Unclassified obstacles use the Generic hypothesis (or an explicitly chosen hard sensitivity case). Classified hard/soft/terminal losses are assumptions, not measurements. |

**Automatic regional coverage (recommended for supported regional data).** Install optional dependencies with `python -m pip install -r requirements-environment.txt` using the same executable as Planner. If the Python environment differs, installed packages may not be visible to Planner. In PowerShell with a dedicated virtual environment, use its `Scripts/python.exe` for both commands. Node.js is not required for running Planner.

1. In **地形・周辺環境**, select a **地域環境プロファイル** (e.g. Yamanashi or Hyogo) and the desired model. The profile pairs DEM/DSM from that elevation provider with GSI BldA buildings and ESA WorldCover 2021 land cover. Both classification providers are enabled by default; **地域プロファイルのデータ構成** lets you turn either off. They are prepared only for DSM estimation or four-model coverage comparison.
2. Leave **計算時の品質方針** at Clamp unless you intentionally need a bounded correction or Strict. The policy is independent of the selected source and radius. It applies to new managed revisions, not existing fixed revisions.
3. In the coverage tool, start with 500 m / 100 m / 1 m, then use **環境データの取得状況を確認** (status only) or calculate. Status counts provider units within the radius bounding box plus 20 m, independent of prediction grid spacing. It is not a valid-pixel or propagation success percentage. DEM/DSM are still prepared as pairs for a selected regional profile.
4. If a decision is needed, choose **不足分を取得して計算（同意）**, the cached-only option, or stop. Review provider terms and quality policy. If selected classification data is unavailable, explicitly accept the partial result or stop; missing classification uses the selected height-only hypothesis. Required elevation data is not fabricated. Fully cached and previously consented inputs can proceed without another decision.
5. Wait for preparation and RF calculation. Unchanged assets, prepared rasters, quality evidence and fixed snapshots are reused; a changed area can need additional work. Save the workspace and results separately. The saved result identifies its exact data and model; changing the working inputs does not rewrite it.

For advanced/manual data, select **詳細：登録済みリビジョンを固定**, register through the [Environment Data Explorer](environment-explorer.md) or [GeoTIFF workflow](environment-data.md), then use **登録データ・利用可能な機能を更新** and select the fixed revision/layers. Use this mode for exact replay or custom sources. The explicit GSI DEM mode retains on-demand terrain acquisition. Data can come from any region; documented units, height references, source terms and actual coverage matter. A custom `--environment-store /path/to/store` must match the import store. See [regional profiles](regional-environment.md) and [quality/cache details](managed-clamp-cache.md).

For P.2108, choose a station under **周辺環境を設定する場所**, then its category, representative height R, applicable street width and basis note. Repeat for the used endpoints; **評価受信点** is the common assumption for a coverage grid or mobile measurement positions. The preset values are starting assumptions, not a survey. The native model supports 30–3000 MHz; unavailable dependencies and unsupported profiles are identified before calculation. Photograph-derived profiles and automatic DSM-to-clutter classification are not implemented.

New GUI environment-aware evaluations omit unspecified nonzero profile allowances, recording effective additional loss 0 dB in their snapshot. Under **既存の追加損失の扱い**, explicitly retain separately justified equipment loss with a non-clutter reason if needed; stale retain decisions require review. The underlying profile and old saved reports are not changed. Raw CLI inputs still follow the [explicit policy contract](architecture.md#extra-loss-and-evidence).

A 1 km radius and 100 m grid are a manageable starting point for DSM; changing models preserves your chosen coverage area. Display grid spacing and raster resolution are different: a coarse coverage grid still traces native DSM cells along each evaluated path. A smaller area or fewer profiles reduces work; increasing the terrain profile-step value does not skip native DSM obstacles. Missing data and ambiguous endpoint geometry remain unknown, with their reason shown at the selected point or link.

Under **研究用：同じ条件でモデルを比べる**, use **同じ条件で4モデルを比較** to compare either **選択方式の到達範囲** or **現在案の接続性**. The conditions button opens the existing coverage/network controls. Review their source, profiles, grid or current-plan membership first. The comparison holds placement, ground data, radio settings and effective extra loss constant. It keeps a column for each model, including a reason when that model cannot run. Coverage shows known/reachable/unknown counts; network comparison shows demand-route states. Select **このモデルを地図で見る** to inspect a frozen result, or save an individual result or the complete model-comparison JSON. **保存した比較を開く** reopens that artifact without adopting its Field. The model comparison is saved separately from the workspace and from the equipment-alternative workflow below.

The four models answer different approximations of the same question. Agreement is not a confidence interval; disagreement can identify an installation or measurement worth investigating. All remain uncalibrated until compared with suitable field evidence. The [architecture contracts](architecture.md#geography-environment-and-propagation) define the formulas, numerical evidence and version boundaries. Progress, an estimated remaining time for the current stage/model, and cooperative cancellation are available for supported calculations; the final saving phase cannot be cancelled. In tracked environment-aware GUI coverage, cumulative work thresholds pause at a completed cell. Choose **計算を続ける** or **最後まで続ける（再確認しない）** to resume without repeating completed work; keep the page open. Per-link and other hard limits still apply. See [calculation progress](environment-data.md#calculation-progress-and-cancellation).

### Check the current placement and repair a problem

1. Set the equipment's roles, compatible profiles and actual data demand, then press **配置を確認**. To try an example, open `configs/network_planning/example-field.json` with **作業を開く**; its six sites are illustrative. Missing settings are listed before calculation. Select an item to reach the equipment or evaluation condition that needs attention.
2. Read **現在の配置** below the map. It shows how many data sources have a predicted path to a collector at the configured minimum margin. This checks only equipment included in the current plan; unused comparison candidates are not installed automatically. It does not change the layout, demand or margin, optimize the network, or adopt an operating route.
3. Select a problem below the summary. The corresponding map marker and inspector show its context. Use **地図で位置を変える**, **設置高さを見直す**, or **対応する通信方式を見直す**. A valid edit is reflected on the map immediately; the context message distinguishes that change from the connection result, which waits for **配置を確認**. For insufficient margin or no compatible route, **中継を置いて試す（現在案で使用）** places a relay that is included in the current plan; select its profiles before checking. Ordinary **＋ 中継候補** still starts unused. Missing or ambiguous environment data instead links to evaluation conditions. A diagnostic dashed path explains a problem; it is not an eligible or best route.
4. Use **経路・接続を調べる** to open the current report's source/route selectors and link details. A source-specific problem action selects that source. Select **地形断面** for a known hop to inspect the ground/surface and actual/reference rays using the saved environment and model conditions. **接続評価の条件** opens the minimum margin and radio-profile settings separately from the equipment table. **地図へ戻る** closes the tool pane while retaining the working conditions.

| Summary | Meaning |
| --- | --- |
| 接続見込み | At least one complete route meets the specified margin on every hop. This is an uncalibrated prediction. |
| 環境情報不足 | Missing or ambiguous ground/surface information prevents a decision; inspect the recorded reason. This is not a failed or successful connection. |
| 余裕不足 | Compatible paths exist, but none meets the configured margin on every hop. |
| 互換経路なし | No path is possible with the declared compatible profiles and forwarding roles. |

Equipment remains editable when no route is found, settings are incomplete or a request fails. The summary distinguishes unconfirmed, checking, current, changed/recheck-needed and error states. Changes to evaluated positions, heights, current-plan membership, roles, profiles, demand or calculation conditions clear old routes and downstream results from the current view. A name-only change, selection or display change preserves them. **前の結果（確認時の配置）** retains the most recent valid report with its frozen equipment table and **前の結果JSONを保存**; it is not overlaid on the edited map. Undo can restore a completed result saved with the matching earlier state. Ordinary Field loading begins a new evaluation context; a workspace can additionally reconnect verified saved references.

During this connectivity request, editing, **作業を開く** and **元に戻す** remain available. If evaluation inputs change, its pending response is not applied to the new layout, even if undo returns to the old values. This is distinct from restoring an already completed result. The server still completes the original request; **配置を確認** and competing calculations become available after it finishes. There is no need to wait in order to repair the equipment.

### Continue to communication load or time evaluation

Connectivity does not evaluate capacity or delivery over time. Their separate status begins as **未評価**. From a current connection report, choose **通信量・容量を確認**. This explicit evaluation action opens only the flow/capacity tool and computes missing accounting results from the frozen report, without recalculating terrain. If no assignment exists, candidate 1 for each source is provisionally selected; an existing assignment, including deliberately unassigned sources, is retained. Inspect and change those choices before interpreting the aggregate load. Unassigned demand, missing capacity models and unapplied model edits are not a successful all-source result.

After a capacity result is available, **時間の評価へ** opens a separate pane containing the duration, timing settings and temporal results. Review them and use that panel's run button to execute the temporal simulation; opening it does not run it or open the flow, connection or optimization tools. The main summary then distinguishes delivered, pending and unassigned samples. Closing a tool does not cancel a calculation already underway, and its completion does not reopen the closed tool. Detailed model assumptions and limits remain in [network planning](network-planning.md).

### Compare, preview and adopt a design

1. Open **案を比べる** next to **配置を確認**. **比較条件を決める** or **段階設計を続ける** opens the existing six-stage process. Review requirements and optional equipment, evaluate connectivity, retain layouts, compare routes/capacity, and evaluate timing. Each stage uses the choices retained from the previous one. See [Interactive Network Design](network-planning.md#interactive-network-design-human-guided-stages) for the search limits and model assumptions.
2. After time evaluation, return to the comparison panel. Its representative cards come from the evaluated candidates. They show equipment added or removed relative to the working plan, collected samples, maximum delay and airtime; **経路・条件・詳しい指標** expands routes, reservation, margin and unmet conditions. Labels sharing the same candidate are combined. **全案・段階別の判断を開く** returns to the complete stage results and decisions. A diagnostic card is available for inspection when conditions are not met; it cannot be adopted.
3. Choose **地図で比較** on a card. The map shows the saved candidate geometry and selected routes, with a **比較案をプレビュー中** banner. This is read-only: selecting a card does not change working equipment, installation choices or operating settings. **作業中の案に戻る** restores the working view. If the conditions have since changed, the banner explicitly identifies the saved conditions and adoption is disabled; use **保存時の条件で設計を開く** to deliberately return to that design, or leave the preview and compare the current conditions again.
4. Choose **この案を採用** only after inspecting a candidate that meets the model conditions and belongs to the current comparison conditions. Adoption applies its equipment subset, exact route assignment, capacity model and temporal settings together. Unused equipment remains registered for later work. A single **元に戻す** restores the pre-adoption working state and its matching completed results. Adopted timing metrics come from the saved stage; run the existing temporal evaluation if you need the full sample/frame timeline.

The panel reports how many candidates were evaluated, left unevaluated and met the specified model conditions. It does not claim that an untested candidate is impossible or that a computed choice is field-proven. Previewing a saved candidate does not recalculate terrain or save a newly adopted run.

### Save and reopen a workspace

**作業を保存** downloads `afp-planner-workspace-v2`. It contains the editable Field, current-plan and optional-candidate IDs, selected equipment, route choices, capacity model/draft, temporal settings, and comparison progress/checkpoint references. It also records the current evaluation's run ID and server-generated fingerprint when available. An optional `observation_overlay` retains the displayed measured run ID, server fingerprint and display choices. `observation_predictions` separately references the hypothesis computed for those records. The Field includes its environment, model and reviewed extra-loss settings. It does not embed every result, raw ZIP, temporal trace or the undo stack.

**作業を開く** identifies the file type before applying it:

| File | Behavior |
| --- | --- |
| Workspace (`afp-planner-workspace-v2`, supported v1 input) | Restore editable equipment and conditions, then verify saved evaluation and stage references on the local server. Only matching results become current. |
| Field JSON (`format: afp-field`, `schema_version: 2`) | Restore equipment, comparison metadata and environment/model inputs. Start unconfirmed; do not invent an evaluation. Bare legacy Field inputs remain supported. |
| Design workflow (`afp-network-design-workflow-v1`) | Reopen the existing stage workflow through its saved local artifacts and frozen original inputs. |
| Network result (`afp-network-plan-v1` or `afp-network-plan-v2`) | Inspect a read-only historical result preview. It does not replace the working Field or become a current checked result merely because it was imported. |

Saved references require the matching `experiments/planner/network/<run-id>/` artifacts. If they are missing on another PC or cannot be verified, the workspace's Field and conditions still open for editing, while evaluation remains unconfirmed. Recheck the placement or rebuild the comparison. Measured references likewise require `experiments/planner/observation-overlays/<run-id>/`; their report hash is checked before restoration. Reopening restores measured points without terrain access or silently redisplaying an unrelated old heatmap. A workspace file alone is not a portable archive of all computed evidence.

Unknown file formats and schema versions are rejected before changing the workspace. Save with a supported application version or use an explicit converter. The producer version is descriptive; it does not determine format compatibility.

For CLI use, open **接続評価の条件** and choose **通信網Field JSONを保存**. This writes a version-2 Field envelope containing current equipment plus metadata for unused candidates; `--config` accepts that Field document, not a workspace. For example, `python -m afp_lab.network_plan --config PATH --out experiments/network-plan-new.json` evaluates its current equipment. Keep frozen network/flow/capacity/time reports and workflow JSON for their existing replay tools. Saved files may contain private coordinates; no anonymization or public upload is performed. The [architecture contract](architecture.md#planner-workspace-persistence-and-comparison) describes validation and restoration.

### Open a purpose-specific tool

**設定・ツール** opens the compact **目的別の設定・ツール** catalog. Choosing a purpose replaces the catalog with one tool pane below the same map. Its heading explains the target equipment or current-plan conditions; **地図へ戻る** closes it. Controls and input drafts are retained when switching tools. The map's **地図の表示** controls change existing layers without opening all evaluations.

| What to inspect or change | Entry point |
| --- | --- |
| A source's route, per-hop margin and environment section | **経路・接続を調べる** in the current-result area or a source-specific problem action. |
| Ground/DSM data, propagation model and terminal clutter | **地形・周辺環境** below the current-placement summary. |
| Minimum margin and radio-profile assumptions | **接続評価の条件**; the **通信条件／機器の用途・通信方式** buttons switch the setting section. |
| Roles, compatible profiles and demands for all registered equipment | **設定・ツール → 機器を一覧で編集**. Position, height and deletion remain in the map's equipment inspector. |
| Aggregate communication load and capacity | **通信量・容量を確認**, after a current connection evaluation. |
| Delay, backlog and transmission timing | **時間の評価へ**, after a capacity result. |
| Coverage around equipment | **この機器から届く範囲を見る** in the selected-equipment inspector, or **機器から届く範囲を見る** in the catalog. |
| Field Survey measurements over a single-station map | **実測を重ねる** in the header, coverage pane, or catalog. |
| Detailed legacy LoRa directional loss and report comparison | **設定・ツール → 研究用の評価・従来の通信実験 → LoRaの方向別損失・詳しい実測比較**. |
| Equipment-installation alternatives and earlier design choices | **案を比べる**, then the stage controls; **段階別の判断を開く** in the catalog opens the same workflow. |
| Field name, map or geographic origin | **設定・ツール → フィールド・地図の設定**. |
| Shared LoRa assumptions, packet experiments or bounded fixed-layout optimization | The catalog's **研究用の評価・従来の通信実験** section. |

**フィールド・地図の設定** includes **新規フィールド** and the calculation origin. The map's display center is not the calculation origin. **LoRa予測の条件** edits the shared propagation assumptions; the profile-step distance also affects network terrain calculations. **従来のLoRa通信実験** retains its own base, message timing and **地形を取得して実験**. Setting a network role does not change the independent channel/relay controls. **経路・送信条件だけを比較** opens the existing bounded optimizer for a fixed current equipment layout; the staged **案を比べる** process also compares installation choices.

### Inspect coverage and field measurements

The shared coverage pane has two explicit modes. Merely opening it, switching modes or choosing input settings does not launch a calculation. The source is changed only by the explicit equipment action or source selector, not by ordinary marker selection. Input context and the saved result's source, coordinates and grid are shown separately.

**通信方式を選んで見る・比べる** uses explicit radio profiles. Choose **一つの方式で見る** or **方式を選んで比べる**, then choose the actual profile or profiles to calculate. The profile ID, settings and evidence/source remain visible; an ESP-NOW choice is not a relabelled LoRa calculation. Select the source and grid (for example, 1,000 m radius, 100 m spacing and 1.5 m receiving height), then use the calculate button. Each selected profile uses the same grid. Existing profile JSON remains editable, and switching between single-profile and comparison modes retains their choices. Built-in profiles are uncalibrated hypotheses.

Use **比較JSONを開く** for a supported `afp-radio-comparison-v1` or `afp-radio-comparison-v2` CLI/GUI report. It retains its frozen source and conditions rather than adopting the currently selected equipment. Choose one computed profile or **比較：基準以上の方式数** for display; the latter counts profiles meeting the common margin and marks a cell unknown when any selected profile is unknown. Adjust **比較マージン** without recalculating. Click a cell for RSSI, sensitivity, margin, loss components and an environment section. The solid blue ray joins actual antennas; a dashed purple P.2108 reference ray is a calculation convention. Restoring a section requires matching ground/DSM data and model implementation; missing or changed dependencies/data leave the saved map usable but the section unavailable. **比較JSONを保存** exports the frozen report, not just display settings. Computed reports are stored in `experiments/planner/radio-comparison/<run-id>/comparison.json`.

**実測を重ねる** in this coverage pane accepts an original ZIP containing Field Survey schemas 1, 2 and 3 together. Select the session by its date, radio modes and counts. Associate the fixed station with a map location, or leave it unbound to inspect the measurements first; a separate explicit association can be saved later without uploading the ZIP again. The first GPS fix is never used as a fixed-station location. Import does not create network roles/demand, access DEM or start a prediction. Original records, points without a GPS fix, local errors and missing completion remain visible in counts.

The shared map draws round-trip successes, no-response attempts and local submission/errors as distinct symbols over the existing profile heatmap. Track gaps remain gaps. Switching the measured mode selects a matching computed background; if that mode has not been calculated, the unrelated background is hidden and remains available. Selecting a point shows directional RSSI, RTT and recorded conditions. A TIMEOUT is an unanswered round-trip trial, not proof of one-way RF unreachability. Use the operating-state note for a station that may have been off.

Expand **記録された条件・地点ごとの予測** when needed. **測定周波数を予測の入力に反映** updates only the frequency of matching profile drafts; it does not copy mobile TX/caps into the fixed station's output or recalibrate the model. Review fixed-station TX and other profile assumptions, then calculate the map or choose **作業中の配置で実測地点を予測**. The latter evaluates the selected mode's actual coordinates with the chosen environment/model, not the nearest grid centers, and saves a separate immutable `afp-observation-predictions-v2` artifact. The original measured report is preserved. Current prediction profiles assume symmetric transmit power; recorded uplink/downlink values remain separate. A changed source ID, position or height is a different hypothesis; old observations are not relabelled as measurements of that new placement and residuals are withheld. A mismatched frequency or missing/ambiguous environment remains unknown with a reason. The original measured location remains visible.

**保存した実測を開く** restores measured records without recomputing. **実測・評価JSONを保存** downloads that measured report; **地点予測JSONを保存** downloads the separate prediction when available. Raw ZIP and measured snapshots live under `experiments/planner/observation-overlays/<run-id>/`. **作業を保存** retains separate verified references to measurements and predictions, and reopens both on the same local output directory. A saved prediction remains labelled with its saved conditions when the working model changes. [Field measurement contracts](observation-v08.md) describe parsing, evidence and limits.

**LoRa実測と同じ条件で見る** keeps the existing LoRa coverage and directional-power semantics. Select the source, radius (for example, 3 km), grid spacing (200 m) and receiving antenna height (1.5 m), then press **到達マップを計算**. Click a cell for its modeled path profile and RSSI. **安定目安** and opacity change the display without recalculation: green is at least the stable margin, light green at least half that margin, yellow at least 0 dB, red below 0 dB, and gray unknown or the source location. The default stable margin is 10 dB; these are classification thresholds, not confidence intervals. Changing the source or physical calculation conditions invalidates that overlay; adding other nodes does not. Results are stored in `experiments/planner/coverage/<run-id>/coverage.json`. Save the editable Field separately. Legacy single-radio result overlays cannot yet be opened directly; recompute with the saved configuration.

**設定・ツール → 研究用の評価・従来の通信実験 → LoRaの方向別損失・詳しい実測比較** opens **実測と予測を比べる / LoRa Field Survey**. It accepts the existing LoRa survey ZIP workflow; it does not import ESP-NOW CSV or automatically calibrate a radio model. This legacy workflow and packet experiments reject registered ground, DSM/P.2108 and effective extra-loss overrides; use **実測を重ねる** for environment-aware predictions. Applying a saved experiment's conditions can lead to the LoRa coverage mode, but **到達マップを計算** still explicitly starts the prediction. Keep the measured direction, equipment and conditions comparable when interpreting differences. See [network planning](network-planning.md) for the distinct prediction and measurement contracts.

The legacy LoRa default 5 km/200 m grid contains 1,961 centers (1,960 nonzero-distance links). The 15 km radius is available for wide-area coverage; selecting it sets grid spacing to 500 m. With 500 m spacing and a 10 m profile step, it contains 2,821 centers and approximately 2.82 million profile samples. Physical source nodes remain within the field origin +/-15 km per axis; virtual coverage receivers may extend beyond that boundary. The field origin and physical extent limits still apply. With registered DSM, work follows native raster cells rather than the displayed terrain profile-step value. For tracked environment-aware GUI coverage, a cumulative work checkpoint can be continued without discarding completed cells. If a hard computation limit is reached (including legacy/untracked paths), reduce the area, increase coverage grid spacing or compare fewer profiles; increasing the profile step does not coarsen DSM cells. See [calculation progress](environment-data.md#calculation-progress-and-cancellation). If the cache is missing/corrupt, use online mode or correct the cache. Do not expose the local HTTP service publicly; it is designed for one local user, not a multi-user web service.

## 3. CLI terrain preparation (online once)

```sh
python -m afp_lab.terrain configs/geography/akeno.json --cache dem-cache --compare --out prepared
python -m afp_lab.lab prepared/terrain.json prepared/terrain-staggered.json --out experiments/akeno-example --open
python -m afp_lab.terrain configs/geography/akeno.json --cache dem-cache --offline --compare --out prepared-offline
```

This legacy terrain-preparation command supports the baseline GSI/terrain model. Use coverage/network planning and the [environment registration workflow](environment-data.md) for registered data and P.2108. A frozen prepared scenario needs no network during `python -m afp_lab.lab`. `--offline` requires all necessary cached DEM tiles (including known unavailable tiles); the planner's browser background may still fetch map tiles. Use the same cache for inspecting a coverage profile. The project does not distribute GSI tiles. See [data notes](data-and-privacy.md).

現在の画面は、[日本語README](../README.ja.md)の「すぐ試す」と本ガイドの「配置を確認」から始めてください。[v0.7の原ガイド](history/README-v0.7.md) と [v0.6のField Configガイド](history/README-v0.6.md) は歴史資料として残しており、旧画面・旧パスの説明を含みます。現在の起動方法と確認状況は本ガイド・[Validation](validation.md)を優先してください。
