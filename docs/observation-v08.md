# AFP Lab v0.8 preview — From Simulation to Observation

## Purpose

Predict → observe → report → analyze → improve. Use measured link loss as the
primary research metric; retain receiver margin as a separate engineering view.
This is a local extension of Map Planner, not a new cloud data platform.

## Data and provenance

Import the original Field Survey ZIP (one or multiple session directories;
`session.json`, `survey.csv`, `track.csv`, `events.csv`, `completion.json`).
The importer checks schema, session/sequence/node IDs and normal completion.
It decodes frequency, SF, bandwidth and channel from the saved JP E220 profile.
The record is a host NVS readback, not a live RF output measurement. Register
power mapping differs with E220 firmware generations; no numeric TX value is
inferred from the raw code alone. Unknown stays null.

- Future `radio.tx_dbm` with `radio.tx_power_source` (`recorded_nominal_setting`,
  `measured_rf_power`) can be read automatically. Values from existing logs or
  manually entered values are tagged `operator_confirmed_setting`. Conflicting
  recorded/manual values are rejected. Do not imply measured RF power from a
  nominal setting.
- Fixed station `J` emits a JSON line with a schema, node ID, boot ID and the
  six readable registers. It is also emitted at normal boot. Save this line or
  its JSON as `fixed_radio.json` alongside the session files in the ZIP, or
  attach it separately in the UI. The importer requires an exact peer ID and
  matching single observed boot ID; an old snapshot must not be applied to a
  new boot. No module write, key export or extra RF transmission is performed.
- The old ZIPs do not carry fixed-node TX or antenna installation geometry.
  Select the registered base and verify the actual heights. Existing field
  geometry is reused rather than repeatedly typing coordinates. The mobile
  height is a ground-relative configuration, not the NMEA sea-level altitude.
- Direct fixed-node radio profile capture in the mobile session, a verified
  model/revision-to-power catalog, and per-device antenna calibration are the
  next firmware/data-contract phase; not claimed implemented here.

## Metrics

For each direction, `link_loss_db = nominal_tx_dbm - received_rssi_dbm`.
This is net link loss including antenna gain, not isolated medium attenuation.
`excess_loss_db = link_loss_db - fspl_db`.
`residual_loss_db = link_loss_db - predicted_link_loss_db`; a positive residual
means more loss than the model predicts. The existing dominant knife-edge
model is used without calibration and uses each observation's actual position.
The output preserves the model name, settings, sampling step and DEM provenance.
A TIMEOUT is not an RSSI reading. Null values are not converted into threshold
or zero loss. Statistics exclude local TX_ERROR/TX_REJECTED from the radio
success-rate denominator. Loss/residual statistics only include received signals.

Coverage mode can select loss, excess loss, RSSI, or threshold-based reachability;
residuals only appear at measured points. Per-node nominal TX and the virtual
mobile TX are independently stored in Field JSON. The directional grid derives
UP/DOWN predicted receive power from the shared terrain path loss. Unknown TX
permits loss display but not numerical RSSI or reachability for that direction.
The old point-to-point packet simulation still uses its original common radio
configuration. The coverage JSON retains old common-power fields for backwards
compatibility and adds directional fields and plan settings. Do not use the old
common-power `summary.reachable` as the new directional result.

## Reports and comparison

Reports live under `experiments/planner/observations/<run-id>/`:
- `original.zip`: immutable uploaded archive, SHA-256 recorded in report.
- `observation.json`: normalized observations, source/provenance, track,
  exact-point predictions and profiles, summary and same-bearing candidates.
- `measurements.csv`: measured and predicted per-observation fields.
- `report.md`: recorded conditions, observed facts, operator observation,
  unverified hypothesis and limitations.

A report can be opened again. Two reports can be displayed together and matched
within 20 m by deterministic nearest-first one-to-one matching. A change in RSSI
is not assumed causal; the routes, conditions and valid samples may differ.
Same-bearing candidates (within 3 degrees and 50–300 m range gap) compare RSSI
change after subtracting the FSPL change, assuming constant TX. The most extreme
absolute differences are exploratory candidates, not measured obstacle losses.

All results contain private exact coordinates by default. The existing .gitignore
excludes `experiments/`. Review and anonymize before any community publication;
no automatic upload is implemented. Original records must remain unchanged.
Community contribution should use reviewed metadata and a separate public export.

## Model improvement policy

Do not calibrate automatically from two rides. Collect repeated observations with
known radio/antenna configuration, preserve raw data, separate training and holdout
by site/session, and report errors and success/timeout predictions by stratum.
Buildings, windbreaks and reflection are hypotheses until supported by additional
controlled observations. First identify residual clusters; then test model changes
against independent observations. Keep old model versions for comparison.
