# AFP Lab v0.8.2 — display semantics and research lifecycle

## Scope

UI-only update from v0.8.1. Keep the existing schemas, calculations, reports,
DEM acquisition, firmware and protocol unchanged. Change user-facing terminology,
legend wording, signed residual palette and settings-persistence guidance.

### Attenuation

The internal link-loss value is `L = TX_dBm - RX_dBm`; it is net link loss,
including antenna effects, not a direct measurement of isolated medium loss.
The dimensionless received-to-transmitted power ratio is `10**(-L/10)`.
Use the Japanese label 総合減衰（リンク損失）. Keep the existing 80/100/120 dB
thresholds. The linear legend expresses the fraction received instead of the
inverse loss multiplier, with correct inequalities. Exactly 80 dB belongs
in the second category. Exactly 100 dB belongs in the third. Exactly 120 dB
belongs in the fourth. A negative loss is a ratio above one relative to the
specified reference, not automatically a physical active amplifier.

Excess loss `L - FSPL` expresses the power ratio relative to the ideal
free-space prediction under the same TX conditions (unit antenna gains
for the FSPL reference). Keep the original 15/30/45 dB categories.

### Signed model residuals

`r = measured_link_loss_db - predicted_link_loss_db`. Negative means the
measured received signal is stronger than predicted; positive means weaker.
Five symmetric display bands plus unknown, independent of the other palettes:

| Range (dB) | Color | Interpretation |
|---|---|---|
| r <= -10 | #2c659d | substantially stronger |
| -10 < r < -3 | #8bb9d5 | stronger |
| -3 <= r <= 3 | #ccd8cc | approximately matches |
| 3 < r < 10 | #e4a194 | weaker |
| 10 <= r | #b94b42 | substantially weaker |
| null / nonfinite | #9ca3af | unknown |

These bins are visual defaults, not statistical confidence intervals. No
interpolation of residuals, and no prediction grid in residual mode. TIMEOUT
continues to be a red cross (outcome, not a numeric residual); local TX error
is an orange diamond. Numerical residuals are retained in signed dB.

## Current local lifecycle (v0.8 series)

- Import uses the supplied ZIP and current field/model settings, plus verified
  session metadata and operator-confirmed fields; it evaluates actual sample
  positions. A new report is saved under the server output directory, by
  default `experiments/planner/observations/<run-id>/`. The raw ZIP, normalized
  JSON, CSV and Markdown remain unchanged when later viewing or applying the
  report. Original ZIP hash and session ID identify the source; reports are
  snapshots of model/settings/DEM provenance at import time.
- Opening a saved report loads its snapshot; does not recompute predictions.
- Applying the last displayed report's conditions copies its fixed position,
  height, directional TX settings, mobile height, frequency and model settings
  (threshold, extra loss, antenna gain, step) into the current browser field.
  It clears the displayed coverage result. No model learning or parameter fit.
- After recomputing, coverage JSON is saved to `experiments/planner/coverage/`
  by default, but is not automatically restored as an editable/current map
  after reload. It is a calculation snapshot, not the startup Field JSON.
- Applying conditions changes only the browser's working field. Browser reload,
  restart, opening another field or restoring initial field loses unsaved
  changes. Save Field JSON explicitly; reopen it or use `--config path.json`
  on startup. The current UI copies field settings, not observed point samples,
  into Field JSON. There is no browser localStorage/sessionStorage persistence.
- Imported report predictions are not recalculated when the working field or
  a future model changes. Re-evaluation with a new model must produce a new
  result with its own model provenance; currently there is no dedicated bulk
  re-evaluation function. A new import can evaluate under new model settings.

## Proposed next phase — Community Observation Review (not implemented)

Keep the raw private report local. Build a separately versioned submission
package with explicit review and opt-in: session identity/hash, model version,
measurement/firmware/radio settings and provenance, antenna metadata, valid
measurements including timeouts, observations, and shareable geographic data.
Do not include keys, account identifiers, original ZIP, personal labels or
private trajectories by default. Exact station/measurement coordinates enable
terrain re-evaluation only when the contributor consents to those coordinates
being shared. Removing or coarsening geographic coordinates limits what can
be evaluated; do not silently perturb locations and claim exact terrain
profiles. For no-coordinate contributions, use explicitly derived, aggregated
features for general calibration only. Review all metadata, profiles and
tracks for indirect location disclosure. A submission with public station
locations and public measurement routes is preferred for the first pilot.

Start with a structured GitHub Issue or Discussion for the report and a reviewed
submission file (e.g. a PR to a separate observations dataset repo), not a new
cloud platform. A future optional uploader should create a reviewable artifact,
not silently publish private files. Validate schema, identity and duplicate
source+session, null values, TX provenance, coordinate accuracy, completeness,
firmware and model versions. Do not convert timeout to a fabricated RSSI.

Collect accepted observation sets; evaluate a versioned baseline against held-out
experiments/sites (split by session/site/route, not individual neighboring points).
Analyze positive and negative residuals, MAE, bias, failure predictions, coverage
and uncertainty. Success-only RSSI is selection-biased; report sample counts
and timeouts separately. Avoid attributing all residuals to buildings/trees or
fitting one arbitrary offset per sample. Start with transparent model hypotheses,
compare to held-out data and submit a model/config PR with evidence. Keep a model
version and evaluation dataset/version manifest; keep earlier models reproducible.
Distribute changes through the normal repository update path. Existing saved Field
JSON may override new defaults; migration must be explicit. Existing reports are
immutable historical snapshots; future re-evaluation writes separate results.

No community upload, GitHub publishing, model fitting or migration is included in
this v0.8.2 display update.
