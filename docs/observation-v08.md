# AFP Lab — From Simulation to Observation

## Purpose and entry points

Predict → observe → inspect a problem → improve a placement or hypothesis → compare.
Map Planner supports two observation workflows on its existing map:

- **Single-station overlay:** choose a station or candidate location, open its
  coverage view, and use **実測を重ねる**. Read a Field Survey ZIP, select a session,
  and display LoRa, ESP-NOW or ESP-NOW LR observations alongside profile coverage.
  Import, map display and saved-record reopening need no DEM, network roles,
  collector, traffic demand or separately registered mobile node. A station
  association can be left unknown and added explicitly later.
- **Detailed LoRa analysis:** the existing LoRa observation tool retains its
  directional power, link-loss, residual and two-report comparison functions.
  This path accepts schema 1/2 sessions and requires the corresponding Field,
  station, antenna and model conditions when evaluating. The lightweight overlay
  accepts mixed schema 1/2/3 archives without changing that legacy contract.

The measurement points remain samples from one moving instrument, not hundreds
of network nodes. A track can support later placement design, while the original
observations stay attached to the conditions under which they were obtained.
This is a local extension of Map Planner, not a new cloud data platform.

## Data and provenance

Import the original Field Survey ZIP containing one or multiple session
folders: `session.json`, `survey.csv`, optional `track.csv`, `events.csv`,
`completion.json` and `fixed_radio.json`. The overlay shares the existing legacy
ZIP/session validators and the v3 CSV validator used by `multi_radio_survey`.
It checks session/node identifiers, radio/sequence uniqueness, attempt ordering,
result evidence, finite numbers and coordinate validity. V3 identity is
`radio_mode:seq` within a session; the same sequence may occur on different radios.
Unsupported schemas and invalid measurement rows produce an explicit error.

Missing completion metadata leaves normal termination unconfirmed. An interrupted
or malformed `completion.json` in an overlay is preserved in the original ZIP,
reported as a warning, and does not discard otherwise valid measurements. A
complete status is confirmed only when its sample count agrees with the records.
Positions without a valid GNSS fix remain absent; their measurements still count
and can be inspected. Track segments break at invalid fixes or gaps exceeding
10 seconds. Marker/event records retain their times and available coordinates.
No fixed-station position is inferred from the first mobile GPS fix.

The overlay retains the original session metadata, recorded per-mode frequencies,
channels, mobile power settings, their sources, requested rates and E220 version.
It decodes SF/BW and the cached register frequency from the saved JP E220 profile.
A per-attempt frequency is not overwritten by that cached snapshot. The record is
a host NVS/readback setting, not a live RF output measurement. E220 register power
mapping differs with firmware generations; unknown values stay null. ESP-NOW's
`tx_cap_qdbm` is a mobile driver's upper limit, not a measured packet power or
confirmation of the fixed station's power. Requested PHY rates are not observed
rates unless the record independently establishes that fact.

The station association stores a snapshot of its Field ID, label, coordinates
and antenna height. It is an operator association with the measured station;
Field IDs need not equal firmware peer IDs. Editing a current Field never rewrites
that snapshot. `source_operating_state` is an operator annotation: `unknown`,
`confirmed_on` or `possibly_off`. It preserves every outcome and does not convert
a timeout into a propagation failure or prove continuous operation from a single
successful response. GNSS sea-level altitude remains distinct from antenna height
above the local ground; tower/platform heights are not inferred from altitude
changes automatically.

### Additional evidence in detailed LoRa analysis

The directional LoRa tool can read `radio.tx_dbm` and `radio.tx_power_source`
(`recorded_nominal_setting`, `operator_confirmed_setting`, `measured_rf_power`).
Manual values require operator provenance and cannot conflict with recorded
values. A nominal setting is never labelled measured RF power.

Fixed station `J` emits a JSON line with schema, node ID, boot ID and six readable
registers. Save it as `fixed_radio.json` in the session folder or attach it in the
LoRa tool. Applying it there requires the exact peer ID and a matching single
observed boot ID. An old snapshot must not be applied to a new boot. The overlay
preserves an optional fixed snapshot, but does not infer a downlink TX setting
from mobile metadata or automatically apply the LoRa directional-power policy.

Old ZIPs do not contain installation geometry or a verified fixed-node TX value.
Reuse the registered base geometry and verify actual antenna heights when those
conditions become necessary for prediction. Direct fixed-node profile capture,
per-device antenna calibration and automated RF power measurement are separate
firmware/data-contract work.

## Prediction and metrics

### Lightweight overlay

Loading observations does not run a simulation. Existing profile coverage can
remain visible beneath measured points. Explicit exact-point evaluation uses the
same terrain/path model and radio profiles as `multi_radio_survey`, with each
attempt's actual position, an operator-selected source and a ground-relative
receiver height. It accepts one profile per selected technology. Unselected modes,
missing positions/frequencies, differing profile frequency, out-of-field samples
and missing DEM remain explicit unknown states. No nearest-grid-cell value is
reported as an exact-point residual.

Profile TX is a **symmetric hypothesis**. The exact-point result contains predicted
RSSI, margin, distance and terrain visibility; it does not calculate packet
success probability. Both received directions can be compared with that same
hypothesis, but the comparison does not establish actual directional TX or
measured propagation loss. A mobile driver cap is not substituted for fixed TX.

A numerical `observed_minus_hypothesis_db` is retained only when the selected
source matches the measurement association in Field ID, latitude, longitude and
antenna height. A changed or unbound source still permits predictions at the same
sample coordinates, but has no measurement-error value. Frequency mismatch is
checked per observation. Changing the radio model creates a new evaluation with
its own frozen conditions; it does not change earlier observations or predictions.

Counts are per radio. The observed round-trip success denominator is
`SUCCESS + TIMEOUT`; local `TX_ERROR` and `TX_REJECTED` are separate. An absent
response is labelled **応答なし**, not verified RF unreachability. A TIMEOUT has
no numerical RSSI. Multi-radio attempts are sequential and may occur at different
positions, so a shared comparison cycle is not a simultaneous measurement. Count
fractions are not coverage-distance fractions; no interpolation across unsampled
locations or conversion into observed coverage probabilities is performed.

### Detailed directional LoRa metrics

For each direction, `link_loss_db = nominal_tx_dbm - received_rssi_dbm`.
This is net link loss including antenna gain, not isolated medium attenuation.
`excess_loss_db = link_loss_db - fspl_db`.
`residual_loss_db = link_loss_db - predicted_link_loss_db`; a positive residual
means more loss than the model predicts. The dominant knife-edge model uses the
actual measurement position without automatic calibration. Outputs retain model,
settings, sampling step and DEM provenance. Loss/residual statistics include only
received signals and never replace missing RSSI with a threshold or zero.

The legacy LoRa coverage mode can display loss, excess loss, RSSI or threshold
reachability. Per-node nominal TX and the virtual mobile TX are independently
stored in Field JSON. The directional grid derives UP/DOWN predicted receive
power from shared terrain path loss. Unknown TX permits loss display but not a
numerical directional RSSI or reachability value. The original point-to-point AFP
packet simulation keeps its own common radio configuration. Coverage JSON retains
old common-power fields for compatibility and adds directional fields and plan
settings; its old common-power `summary.reachable` is not a directional result.

## Reports, reopening and placement comparisons

Lightweight records are saved under
`experiments/planner/observation-overlays/<run-id>/`:

- `original.zip`: unchanged uploaded bytes, with SHA-256 retained in the report.
- `observation.json`: `afp-observation-overlay-v1`, normalized rows, per-mode
  counts, metadata, track segments/events, station association, operating-state
  annotation and optional exact-point prediction context.

Import, station binding and prediction each create a new run. Binding preserves
the raw data, records a new station snapshot and clears previous predictions so
re-evaluation is explicit. Bind/evaluate retain `parent_run_id` and verify the
stored original ZIP hash. Earlier runs are not overwritten. Saved records can be
listed and reopened without DEM. API replies include a canonical `report_sha256`;
workspace references use it to verify the saved record when reopening. Missing or
changed local results leave a reference unconfirmed rather than inventing evidence.

The measured source remains separate from a candidate's current prediction source.
For example, a proposed higher station can be evaluated over the same measured
route, while the original points continue to describe the earlier installation.
The proposal has predictions and historical reference points, not measurements
of the proposed installation. A new field trip produces its own session and
association. This supports the existing map-first inspect/repair/compare flow;
it does not add a mobile routing or handover simulation.

Detailed LoRa reports retain their separate directory
`experiments/planner/observations/<run-id>/`, containing the original ZIP,
`observation.json` (`afp-observation-v1`), `measurements.csv` and `report.md`.
Two such reports can be displayed together and matched within 20 m by
nearest-first one-to-one matching. A change in RSSI is not assumed causal: routes,
conditions and valid samples may differ. Same-bearing candidates (within
3 degrees and 50–300 m range gap) subtract FSPL change under constant TX; the
extreme differences are exploratory candidates, not measured obstacle losses.

All results contain exact private coordinates by default. `experiments/` remains
excluded from Git. Review and anonymize a separate export before publication;
there is no automatic public upload, and originals remain unchanged.

## Local overlay API and bounds

All endpoints use the existing Planner Host/Origin/token policy and run lock.
A run identifier is server-owned; requests cannot specify arbitrary file paths.

| POST endpoint | Input / result |
| --- | --- |
| `/api/observation/overlay-preview` | `{zip}` (base64 original ZIP); session dates, counts, modes, completion state and recorded conditions. |
| `/api/observation/overlay-import` | `{zip, session_key, source?, source_operating_state?}`; a saved record with `run_id`, `directory`, `report`, `report_sha256`. `source` is a location snapshot or null. |
| `/api/observation/overlay-list` | `{}`; up to 200 saved records with dates, modes and summaries. |
| `/api/observation/overlay-open` | `{run_id, report_sha256?}`; saved record, verifying the supplied fingerprint when present. No recalculation. |
| `/api/observation/overlay-bind` | `{run_id, report_sha256?, source, source_operating_state?}`; a new explicitly associated record, without old predictions. |
| `/api/observation/overlay-evaluate` | `{run_id, report_sha256?, config, source_id, antenna_m, profiles}`; a new exact-point evaluation for the selected technology subset. |

ZIP bounds remain 8 MB compressed, 32 MB declared unpacked size, 256 entries and
32 sessions. Absolute/traversal/backslash/duplicate paths and encrypted ZIPs are
rejected; files are read in memory rather than extracted. At most 4,000 survey
rows, 40,000 retained track points and 40,000 events are accepted per archive;
individual track CSVs are also capped at 40,000 rows. Exact-point evaluation is
bounded to 400,000 estimated terrain-profile samples. Invalid profiles or a work
limit violation are rejected before creating DEM. Field/source positions use the
existing 15 km origin extent and antenna height bounds. Surface observations
outside that extent can still be imported and displayed, but prediction is unknown.

## Model improvement policy

Do not calibrate automatically from two rides. Collect repeated observations with
known radio/antenna conditions, preserve raw data, separate training and holdout by
site/session, and report errors and outcomes by stratum. Buildings, vegetation and
reflections remain hypotheses until supported by controlled observations. Inspect
residual clusters first; test model changes against independent observations and
retain earlier model versions. Operating uncertainty, local transmit errors and
missing measurements must not be fitted as additional terrain attenuation.
