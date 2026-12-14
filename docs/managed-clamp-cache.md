# Managed environmental data: Clamp and incremental preparation

## Policy

For new managed coverage calculations and new Explorer imports, the default is
`clamp-v1`: for finite elevations in a reviewed DEM/DSM pair,
`effective_DSM = max(DEM, DSM)`. Corrections up to 0.1 m are small; larger
corrections are warnings (not exclusions), and the maximum correction and
counts remain visible. NoData, missing source data, unresolved vertical evidence,
CRS failures and model-specific endpoint limitations are not repaired. Clamp is
an estimation assumption, not evidence that the corrected DSM is accurate.

`research-clamp-v1` retains the explicitly selected finite maximum; `strict-v1`
is an opt-in. The managed policy lives in `planner.environment_quality_policy`
and is independent of the source profile and acquisition bounds. A source or
policy change still requires the normal source/policy confirmation. Fixed
registered revisions retain their original policy; legacy v1 implicit strict
behavior and explicitly strict old results are not reinterpreted. The manual
Explorer import-draft JSON supports explicit `mode: clamp`.

## Prepared data and reproducibility

The existing `_explorer/blobs`, `receipts`, `managed-index` are retained. The
managed workflow adds:

- `managed-prepared`: complete source-pair descriptors, keyed by source/profile,
  paired asset identities and content hashes, reference metadata, cache version,
  Rasterio/GDAL versions. The full preview quality pass is skipped only for the
  private managed path; no source or vertical-evidence checks are skipped.
- `managed-normalized`: native normalized TIFFs keyed by inspected file/dependency
  hashes and normalization metadata, independent of quality policy. Changed
  source pairs are re-extracted; an unchanged inspected file can be reused.
- `managed-quality`: quality report/mask per exact matching native-grid pair,
  normalized content hashes, processing version and policy. On a policy change,
  normalized files are reused and the policy-specific quality evidence is rebuilt
  once. The existing 100 million-cell per-report budget and different-grid
  limitations remain explicit.
- `managed-snapshots`: AOI asset/policy combination -> immutable revision (version
  2 key). Prepared TIFFs and masks are hard-linked where supported, copied
  otherwise. No symlink or external path is put in a report. All original and
  registered files are immutable; do not edit them in place. Hash validation
  detects changes; corrupt cache directories are quarantined, not overwritten.

Snapshots preserve the same raster manifest format and the same source evidence.
All existing registrations and results are left intact. This release does not
seed processed caches from old registrations: the first calculation builds them
once. The existing verification of raw and registered content still reads files;
therefore a cached calculation is not guaranteed to start instantly. No automatic
cache eviction, disk-space quota, or migration of old registered TIFFs is done.

## Diagnostics

Managed Explorer jobs persist phase/total wall time in `_explorer/jobs` JSON
(`elapsed_s`, `phase_timing_s`); the regional status and preparation jobs reuse
this mechanism. See [regional profiles](regional-environment.md).
The dialog shows phase, completed pairs/files, reuse counts and elapsed time.
Successful coverage and model comparison calculations additionally record
`calculation-timing.json` next to the saved report without modifying the report
or its hash. Timing includes waits at budget-confirmation dialogs; the live RF
progress display separately shows active processing time.

This change does not alter the diffraction or obstacle-loss equations, hard sample
budgets, coverage continuation semantics, grid selection or model-specific unknown conditions. Numerical results
may change only through explicitly applied surface policy and data availability.
