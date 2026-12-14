# Environment Data Explorer

The Explorer is a local, same-origin extension to AFP Map Planner. It does not
publish datasets or change measured observations. Network downloads require an
explicit plan and confirmation of the applicable data terms.

For supported regional sources, normal coverage work now starts in Planner's
**地域環境プロファイル** selector rather than in this Explorer. The [regional
workflow](regional-environment.md) prepares the selected data automatically.
Explorer remains the advanced tool for source settings, inspection, local input,
manual registration and fixed-revision selection.

## Install and start

Install optional dependencies in the current checkout with:

```
python -m pip install -r requirements-environment.txt
python -m unittest discover -s tests -p test_environment_explorer.py -v
python -m afp_lab.planner --open
```

Use the same Python interpreter for installation, tests and Planner startup. To
check the building acquisition dependencies in that interpreter:

```sh
python -c "import sys, pmtiles, mapbox_vector_tile, shapely, pyproj; print(sys.executable)"
```

On Windows, a virtual environment's `Scripts/python.exe` can be used explicitly
in place of `python`. Node.js is not needed for normal operation.

Open 地形・周辺環境 → 環境データを探す・取り込む. Allow the local popup if
necessary. The Explorer uses its own map view, initialized with the Planner's
current coverage bounding box (or the node extent for network evaluation). The basemap uses GSI tiles; coordinates can also
be entered directly if the map cannot load.

## Import local DEM/DSM files (Yamanashi example)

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
3. New imports default to Clamp (no maximum local height correction). To
   reproduce the historical counts in step 4, explicitly select 上限付きClamp
   (`research-clamp-v1`), small threshold 0.1 m and max threshold 0.5 m,
   with a documented research reason (not a measurement-accuracy guarantee).
   Otherwise the counts will differ. Strict remains available on request.
4. 検査して品質を確認. Expected for this particular archive: 30 DEM + 30 DSM,
   14,397,896 valid cells, 2,104 NoData, 177,295 small corrections, 680 warnings,
   90 inconsistencies. The largest negative difference is about 2.380 m.
5. Confirm the displayed policy and register. The v2 revision fixes the
   original member hashes, normalized rasters, quality evidence and policy.
6. 登録済み → 範囲を見る → 現在の計画で使う. Confirm in the Planner, then
   re-evaluate using the desired model. The old simulation results remain old
   results until re-evaluated. DSM is not selected from an unrelated region
   automatically. The original ZIP and TIFFs are not modified.

## Manual Explorer workflow: download and registration

Select a source in **地域から探す**, confirm the Planner's requested area (or enter
bounds), and press **対象範囲の索引を確認**. Start with a small area. Inspect
candidate counts, acknowledge the applicable terms, then press **取得・品質検査へ**.
Yamanashi's source profile uses a MVT index and feature URL; the GSJ Hyogo
profile uses the XYZ tile index and signed 24-bit numeric WebP. Inspect any
warnings and the DEM/DSM counts. Confirm both original and distribution terms
before downloading. Completed files are cached; the Job can be resumed after
an interruption. Do not treat missing or failed index records as confirmed
absence of data. An explicit small bbox is recommended for initial trials.
For the bundled Yamanashi and Hyogo profiles, a matching download receipt set
with paired DEM/DSM asset IDs starts quality inspection automatically using the selected policy (Clamp by default).
The source metadata describes only the relative assumption for that pair set;
it does not certify an absolute datum, acquisition dates, or accuracy. Review
the quality report, expand the metadata if needed, and explicitly confirm
registration. Mixed, incomplete, manually uploaded or unsupported sources
require manual vertical review. Local profile overrides inherit this suggestion
only when the provider settings match; their files are not rewritten.
For a reproducible public starting area, open `configs/geography/tatsuno-coverage.json`
with Planner and set the coverage tool to radius 500 m, spacing 100 m, receiver
height 1 m. Open Explorer from **地形・周辺環境**. Choose Hyogo. GSJ numeric tile
samples are represented as northwest points. Yamanashi and Hyogo acquisition was
verified in operator-local trials (see [validation](validation.md)); the supplied
Profiles use the observed direct HTTPS endpoints and approved hosts. Existing
user overrides take precedence: export and review them against the bundled
Profiles before changing settings. The software never rewrites an override.
Once registered, choose **登録済み → 現在の計画で使う**; recalculate with the selected
model. If registration fails, inspect the quality report and source evidence;
never declare an unknown datum verified just to bypass the gate.

## Extending to another provider

Source profiles are JSON documents with `format`, `schema_version`,
`required_features`, and `data`. Export a supplied profile, give it a new ID,
and edit catalog field mappings, hosts, URL templates and, if needed, the
numeric decoder/grid. Built-in profiles live under `afp_lab/environment_sources`.
User settings and originals are under `environment-data/_explorer`; the existing
registered dataset root is unchanged. A provider may be added through the UI
without changing propagation code if it fits the supported adapters.

## Limits and verification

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
- Source profile editing is JSON-based, not a full structured form. New
  providers must use an existing catalog adapter (MVT asset index or XYZ ID list)
  or implement a new adapter; manual GeoTIFF registration is also available.
  Yamanashi and Hyogo acquisition and Windows regressions have been operator-tested;
  provider changes may still require a Profile update. The December 9
  consolidation gate did not repeat live GSI building/WorldCover acquisition.
  For later managed coverage checks see [validation](validation.md).
