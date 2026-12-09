# Environment Data Explorer (first integration)

The Explorer is a local, same-origin extension to AFP Map Planner. It does not
publish datasets or change measured observations. Network downloads require an
explicit plan and confirmation of the applicable data terms.

## Install and start

Apply the Explorer patch on the `feature/environment-propagation` branch after
commits `de9ebb0` and `521576f`. Retain the Windows raster-cleanup patch if
already applied. Install optional dependencies with:

```
python -m pip install -r requirements-environment.txt
python -m unittest discover -s tests -p test_environment_explorer.py -v
python -m afp_lab.planner --open
```

Open 地形・周辺環境 → 環境データを探す・取り込む. Allow the local popup if
necessary. The Explorer uses its own map view, initialized with the Planner's
node/coverage bounding box. The basemap uses GSI tiles; coordinates can also
be entered directly if the map cannot load.

## First trial: the downloaded Yamanashi ZIP

1. 手元のファイル・品質: select `DEM_DSM2_field_exp02-2.zip`, role 自動, then
   ファイルを追加. The ZIP contains DEM and DSM2 folders; the archive and its
   component hashes are retained.
2. Select the Yamanashi source and copy its candidate metadata into the form.
   Choose a dataset ID such as `yamanashi-field-exp02`. Confirm the metre unit,
   source and license. Confirm the vertical-reference evidence. If only the
   relative alignment within one survey is established, use the relative mode
   and explicitly document the limitation and the evidence. The source profile
   does not certify an absolute vertical datum. Do not assert a datum that has
   not been established.
3. Select 研究用の小差分補正, small threshold 0.1 m and max threshold 0.5 m,
   with a documented research reason (not a measurement-accuracy guarantee).
4. 検査して品質を確認. Expected for this particular archive: 30 DEM + 30 DSM,
   14,397,896 valid cells, 2,104 NoData, 177,295 small corrections, 680 warnings,
   90 inconsistencies. The largest negative difference is about 2.380 m.
5. Confirm the displayed policy and register. The v2 revision fixes the
   original member hashes, normalized rasters, quality evidence and policy.
6. 登録済み → 範囲を見る → 現在の計画で使う. Confirm in the Planner, then
   re-evaluate using the desired model. The old simulation results remain old
   results until re-evaluated. DSM is not selected from an unrelated region
   automatically. The original ZIP and TIFFs are not modified.

## Second trial: automatic download

Select a source in 地域から探す. Set a small area, then search its index.
Yamanashi's source profile uses a MVT index and feature URL; the GSJ Hyogo
profile uses the XYZ tile index and signed 24-bit numeric WebP. Inspect any
warnings and the DEM/DSM counts. Confirm both original and distribution terms
before downloading. Completed files are cached; the Job can be resumed after
an interruption. Do not treat missing or failed index records as confirmed
absence of data. An explicit small bbox is recommended for initial trials.
After downloading, review metadata and register through the same import flow.
For the GSJ sample start near the tile `16/57287/25996`; avoid a wide region on
the first test. The tile sample position is represented as a northwest point.

## Extending to another provider

Source profiles are JSON documents with `format`, `schema_version`,
`required_features`, and `data`. Export a supplied profile, give it a new ID,
and edit catalog field mappings, hosts, URL templates and, if needed, the
numeric decoder/grid. Built-in profiles live under `afp_lab/environment_sources`.
User settings and originals are under `environment-data/_explorer`; the existing
registered dataset root is unchanged. A provider may be added through the UI
without changing propagation code if it fits the supported adapters.

## Limits of this first integration

- Registered and candidate footprints use per-file or per-feature bounding
  rectangles, not exact validity polygons. Quality map overlays are at the
  tile level. The stored classification raster can support a future detailed
  quality-tile endpoint. No exact per-route acquisition plan or map preflight
  endpoint is implemented yet; the requested area is a bounding rectangle.
- Different-grid paths subdivide at ground-grid boundaries. Full corner-only
  cross-grid contact and all transformed side cases require further tests.
  Quality summaries compare exactly aligned grids and flag unmatched grids
  as not compared; they do not extrapolate from a preview.
- The implementation keeps the existing prediction-report envelope; actual
  algorithm and fixed dataset policy are saved in the environment provenance.
  The complete report-v3 migration and dedicated common-point metrics in the
  detailed design are not part of this patch.
- Jobs resume at completed-file boundaries (not HTTP byte-range resume).
  A registration publication is atomic; cancellation is cooperative.
- Source profile editing is currently JSON-based, not a full structured form.
  Live network verification of these profiles, full Planner/browser regression,
  and Windows tests remain required before release.
