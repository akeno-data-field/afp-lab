# Link Design — individual link design (V0.1)

Link Design answers the inverse of single-station coverage: for a specified
receiver and radio profile, which source antenna heights meet a target link
margin? The same `coverage.link()` evaluator is used; these are uncalibrated,
symmetric model predictions, not measured packet delivery probabilities.

## Workflow

* Select a physical Field node and **指定地点との通信条件を調べる**. Pick an
  arbitrary receiver point on the map. No coverage calculation is required.
* Alternatively select a cell of a multi-radio coverage map and use **この地点との通信条件を調べる**.
  This uses the frozen plan, model, radio profile and grid centre, not the current
  Field. The original grid prediction is verified against the stored evidence.
* Choose receiver height AGL, target margin, source height lower/upper bound
  and increment. All antenna heights are measured from DEM ground, not DSM.
* Run the search. Inspect the height/margin chart, candidates and selected
  profiles. If the original receiver height is changed, its new value applies
  to all candidates (including the baseline); the original map is not edited.
* A successful minimum candidate can be applied explicitly to the same source
  in a matching current Field. The normal workspace undo mechanism is used.
  No automatic coverage recalculation or change to measurement records occurs.

The default search is current height through current height + 10 m (capped at
100 m), with a 0.5 m increment. The upper bound is included, even when the final
step is shorter. At most 201 search candidates are evaluated. The current/frozen
source height is also evaluated as a baseline if it is outside the candidate
list. Receiver points are 1 m to 15 km from the source. Input and environment
validation, per-link native sampling limits and cumulative budgets remain in
force. No monotonicity is assumed. No interpolated or globally continuous
minimum is claimed. Unknown candidates are not classified as failed links. If
there is no successful candidate but some are unknown, the outcome is
indeterminate. If a lower candidate is unknown, the minimum is only the lowest
known qualifying candidate and automatic Field adoption is disabled.

Direct Link Design uses the same regional data preparation as coverage. It
checks the bounding rectangle of the selected path plus 20 m padding, not a
coverage grid. Existing cached assets are reused; missing assets follow the
usual source, consent and quality workflow. The resolved immutable revision is
stored in the Link Design result without changing the Field's environment.
Explicit adoption changes only the source AGL, and is allowed only if the
original inputs remain unchanged. Fixed/manual revisions keep their existing
behavior. Frozen coverage starts from the saved revision without new regional
preparation. GSI DEM follows the server's online/offline setting for fresh
calculations; frozen replay uses the cache only.

## APIs and persistence

* `POST /api/link-design`: `config` (Field envelope), `source_id`, `target`
  (`lat`, `lon`), `radio_profile`, `receiver_antenna_m`, `search` (`min_m`,
  `max_m`, `step_m`, `target_margin_db`). For frozen coverage use `frozen`
  (the existing profile-request context: plan, row, col, cell, source kind,
  tiles and modern snapshots) instead of the Field/target/profile inputs.
* The route participates in the existing calculation progress, cooperative
  cancellation and shared experiment lock. Cancellation happens between
  candidate evaluations; a completed candidate is not interrupted mid-model.
* Output: `<output>/link-design/<run-id>/link-design.json`, schema
  `afp-link-design-v1`, frozen Field/plan/target/search, summary, candidate
  evidence, baseline and environmental provenance.
* `POST /api/link-design/profile`: `run_id`, candidate `index` (or `baseline`).
  Reconstructs the selected profile with saved inputs, checks numerical results
  and environmental/model evidence, and returns a complete link profile.
  No arbitrary client file path is accepted. The large report is not uploaded
  again for each profile.

The browser's common point-request queue serializes the existing coverage
profile endpoints and Link Design. A later selection invalidates queued
intermediate selections; an already running calculation is allowed to finish.
A competing HTTP 409 receives a wait status and bounded retry rather than an
immediate failure. The server lock is not removed. Only the two large snapshot
request routes (`/api/radio-comparison/profile`, `/api/link-design`) receive the
existing 12,000,000-byte request allowance; unrelated limits remain unchanged.

## Tests

Run from the repository root:

```sh
python -m unittest tests.test_link_design tests.test_link_design_integration -v
node tests/test_point_request_queue.js
python -m unittest tests.test_radio_planner_api tests.test_planner_lock tests.test_calculation_progress tests.test_planner_workspace -v
```

Registered-raster integration tests require the existing optional Rasterio
requirements. Browser UI interaction should also be verified manually: source
selection, arbitrary target selection, frozen cell selection, rapid successive
profile requests, cancellation, JSON output, and explicit adoption/undo.

Reports contain source and destination coordinates and dataset information.
Remove identifying map features and do not publish private Field/report JSON
unless those contents are intentionally public.
