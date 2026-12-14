# Registered elevation data / 登録済みの地面・地表面データ

AFP can read local numeric GeoTIFF DEMs and DSMs. A DEM provides ground elevation;
a DSM provides the upper surface of buildings, vegetation and terrain. Registered
files retain their native horizontal grids. Different providers, survey dates,
resolutions and horizontal coordinate systems are supported. They must have
documented vertical units and a documented common vertical reference, or an
explicitly justified conversion to one. The importer does not infer a vertical
datum from the region, filename or horizontal CRS.

DEMは地面標高、DSMは建物・樹木・地形の上面標高として扱います。提供元、測量時期、
解像度、水平CRSが一致することは登録条件ではありません。高さの単位と基準の整合を
説明できることが必要です。解像度の細かさは測量精度や現在の現地状況の保証ではありません。

For the normal automatic coverage workflow, choose a [regional environment
profile](regional-environment.md). The following manual registration and
sampling contracts also apply to fixed revisions. See [Clamp and prepared
cache](managed-clamp-cache.md) for the new managed workflow.

## Install the optional dependency

```bash
python -m pip install -r requirements-environment.txt
```

Install into the same Python environment that will run `afp_lab.planner`.
For example, in an existing Windows virtual environment, replace `python` with
its `Scripts/python.exe` in all commands. Verify the active interpreter and
classification imports before starting:

```sh
python -m pip check
python -c "import sys, rasterio, pmtiles, mapbox_vector_tile, shapely, pyproj; print(sys.executable)"
```

The requirements file contains the optional raster, classification and native
P.2108 dependencies. If P.2108 is unavailable on your Python/OS, install only
the raster and classification features you need:

```sh
python -m pip install "rasterio>=1.4,<2" "Pillow>=10,<14"
# Optional classification and GSI building acquisition:
python -m pip install "shapely>=2,<3" "pyproj>=3.6,<4" pmtiles mapbox-vector-tile
# Optional terminal clutter (native package; platform support varies):
python -m pip install proplib-p2108==1.1.0
```

The existing GSI path and saved-result viewing do not require Rasterio. Listing
registered metadata also needs only the Python standard library. Rasterio/GDAL is
loaded when inspecting, registering, checking executable capabilities, or reading
actual raster values. The optional requirements also install the pinned NTIA
P.2108 implementation; it is not required merely to register a DEM or DSM.
NTIA's package loads a platform-specific native library. The capabilities view
checks whether that library actually loads on the current machine; an unavailable
dependency disables the corresponding model while saved results remain viewable.
Check native availability with `python -c "from afp_lab.clutter_p2108 import ensure_available; print(ensure_available())"`.
A skipped native test is not a numerical verification. Installation of the full
optional set and native loading on every supported OS are not yet verified.

## Inspect, complete the draft, and register

Download and extract the source GeoTIFFs locally first. This example uses
synthetic reference names; replace them with verified information about the data.

```bash
python -m afp_lab.surface_import inspect \
  --dataset-id site-environment \
  --dem /path/to/ground.tif \
  --surface /path/to/surface.tif \
  --out environment-draft.json
```

The command inspects the numeric band, CRS, affine transform, extent, pixel
interpretation, scale/offset, masks and source file hashes. A multiband raster
requires `--dem-band N` or `--surface-band N`. RGB, palette and alpha bands are
rejected. Repeat `--dem` or `--surface` for multiple files. A DEM-only registration
is allowed.

Complete these fields in the generated draft before registration:

| Field | Required information |
| --- | --- |
| `vertical_reference` | The common height reference used for calculations |
| `alignment_status` | `verified`, or `paired_relative_verified` when common relative alignment is established but the official reference name is not known |
| `alignment_evidence` | The source or check establishing that the elevations are comparable |
| `source`, `license` | Source and applicable use terms; use `private original data` or another accurate description for your own files |
| Each file's `source_unit`, `unit_to_m` | A documented input unit and its conversion factor |
| Each file's `vertical_reference` | Its actual input height reference |
| `acquisition_period` | Known survey period; leave `null` when unknown |

Each input file can also record its own `source`, `license` and
`acquisition_period`. These are retained with the original file hashes, so files
from different surveys do not acquire an invented common survey date.

For known matching references, the inspect command can fill these fields directly
with `--vertical-reference`, `--alignment-evidence`, `--source` and `--license`.
Missing band units can be supplied with `--ground-unit` and `--surface-unit`.
Accepted units are metres (`m`), international feet (`ft`), US survey feet
(`us_survey_foot`), centimetres (`cm`) and millimetres (`mm`). Explicit arguments
are declarations about the source data; they do not establish their correctness.

Per-file `vertical_offset_m` defaults to zero. A nonzero offset or an input
reference different from the common reference requires `vertical_transform_basis`
explaining the conversion. A constant offset is only appropriate where that
conversion is valid. Spatially varying geoid or other vertical corrections must
be performed separately and documented in the input provenance. No automatic
vertical datum conversion or horizontal resampling is performed.

```bash
python -m afp_lab.surface_import register --manifest environment-draft.json
python -m afp_lab.surface_import list
```

The default store is the repository's `environment-data` directory. Use
`--store /path/to/store` for a different store, and pass that same directory as
the planner's environment store. The list command emits JSON containing dataset
IDs and immutable `revision_sha256` values for the planner. It does not expose
source paths or require Rasterio.

Registration verifies that inputs have not changed since inspect, creates
self-contained tiled Float64 GeoTIFF copies in metres, applies band scale/offset
exactly once and incorporates masks. It preserves pixel positions and native
resolution. It does not edit the originals. For an input value `z`, the stored
value is `(z * scale + offset) * unit_to_m + vertical_offset_m`.

Each revision contains the frozen files, their hashes and a manifest. Registering
changed inputs creates a new revision. Existing revisions are never overwritten.
Updating a draft's label does not change numerical identity. Registered data is
local; changing the original TIFF after registration does not change calculations.
The evaluation provider verifies registered file hashes when it is created.

## Obstacle classification

The obstacle-aware model uses registered DEM/DSM height and occupied path length
with the selected diffraction engine. Without a classification layer it uses the
Generic height-only hypothesis (or an explicitly selected hard sensitivity case).
Classification data remains separate from elevation registration and pins layer
IDs and immutable revisions. A regional profile prepares GSI BldA buildings and
ESA WorldCover 2021 v200 land cover for DSM estimation or four-model coverage
comparison (both enabled by default). WorldCover maps tree cover and mangrove to
vegetation; other classes do not establish obstacle type. The two sources keep
their native units. If classification acquisition is incomplete the UI requests
explicit acceptance before using the selected height-only hypothesis. For manual
layers use Explorer's **障害物分類** and Planner's fixed-revision mode with registered
GSI footprints, WorldCover or local polygon GeoJSON / categorical integer GeoTIFF
and documented source terms. The corresponding inputs are never inferred
from the map background alone. Building footprints and land cover do not establish
material properties, current occupancy or precise attenuation. Missing/unclassified
areas remain height-only assumptions, not confirmed clear sky. Layer acquisition is
explicit; external data terms apply. See [Explorer](environment-explorer.md) for
registration and [architecture](architecture.md#geography-environment-and-propagation)
for the loss accounting.

### Example: Tatsuno DSM and diffraction

![450 m terrain and surface profile at Tatsuno, with loss breakdown and a comparison of diffraction engines](images/propagation-tatsuno-dsm.png)

*Research example near Tatsuno Castle, Hyogo: a 450 m hypothetical link using registered DEM/DSM and an unclassified (Generic) obstacle hypothesis. The saved result uses the legacy single dominant knife edge, with Delta-Bullington shown as an alternative under the same section and conditions. The diagnostic flags record research quality clamping; this is not a measured loss or calibrated accuracy comparison. Elevation data: [Hyogo Prefecture / Geological Survey of Japan (AIST), elevation tiles v2](https://tiles.gsj.jp/tiles/elev2/index.html), processed for the profile and model evaluation.*

*龍野城周辺の450mの仮想経路。登録DEM/DSMと分類不明（Generic）の障害物仮説を用いた研究例です。保存済み結果は従来の単一卓越ナイフエッジで、同じ断面・条件のDelta-Bullingtonを参考比較として表示しています。品質補正（研究用）が適用された条件であり、損失の実測値や校正済みモデルの精度比較ではありません。標高データ：兵庫県・産総研（地質調査総合センター）数値標高タイルv2を加工して作成。*

## Calculation progress and cancellation

The local Planner shows the current model, processing stage, elapsed time and
completed cells (or network pairs) while calculating single-radio coverage,
multi-radio coverage, network links, or environment-model comparisons. The
same-origin token-protected control endpoint polls the in-flight request; no
external service or persistent job queue is involved. Cancel checks are
cooperative at cell/pair and model boundaries. A raster read, DEM network
request or other in-progress operation must return first; saving cannot be
cancelled. Model-comparison output is published only after computation passes
the final cancellation boundary. Previously saved results are never deleted.
Other tools, including one-point profile inspection and observation import,
retain their original request behavior.

For tracked environment-aware GUI coverage, cumulative work thresholds
(4 million geometry samples, 12 million profile evaluations, and 4 million
classification work units) are pause-and-confirm checkpoints, not new hard
per-run caps. At a completed cell boundary, continue to the next checkpoint,
continue for the rest of the calculation (including later models), or cancel.
The in-memory grid and bounded caches are retained; this is not a saved
checkpoint or a background job. A paused worker cancels after five minutes
without valid control contact. The estimate uses observed active time and
nominal path-work weights for the current stage/model, not a deadline. Grid
count, per-link limits, legacy/untracked paths and network limits remain hard.
No automatic DSM coarsening takes place. Managed acquisition/preparation job
JSON records wall-clock phases under `_explorer/jobs`; successful tracked
calculations record a separate `calculation-timing.json` alongside results
without changing their report hashes. Calculation timings include pause waits;
preparation and RF timings are separate. See [prepared cache](managed-clamp-cache.md).

## Coverage, overlap and validity

The order of each file list is the explicit overlap priority (`first-file`). A
masked cell in the selected file remains missing; it does not silently fall
through to another source. Adjacent DSM cell boundaries keep both candidate
heights for geometric evaluation. Each registered raster retains its own CRS and
grid; DEM values are sampled independently at required positions on DSM paths.
Band point/area interpretation uses GDAL's affine transform without an additional
half-pixel shift. The path approximation treats each DSM cell as a constant upper
surface, including point-sampled products.

At an exact DEM cell boundary, a DSM candidate uses the ground value on the side
toward that DSM cell's interior. This keeps the low and high sides of identical
sloping DEM/DSM grids paired correctly. It does not move the sampling distance,
interpolate the DSM or suppress a real height discrepancy. The public point DEM
lookup uses the normal half-open pixel convention.

Zero and negative elevations are valid. Masks, numeric NoData, NaN and infinity
are missing. The importer never turns missing elevations into zero. Each v2
registered revision freezes its quality policy. For new managed coverage and
new Explorer imports, `clamp-v1` (Clamp) is the default: where both elevations
are finite, use `max(DEM, DSM)` for the effective surface. A positive reversal
up to `1e-6 m` is roundoff, up to 0.1 m is a small correction, and a larger
reversal is a warning but remains usable. `research-clamp-v1` bounds correction
by its explicitly documented maximum; `strict-v1` rejects beyond roundoff.
Legacy revisions with implicit strict semantics and existing explicit policies
are unchanged. For limited/strict policies, a reversal beyond the allowed
amount produces `environment_inconsistent`. Quality reports and per-path flags
retain counts and magnitude; source rasters are not rewritten. Clamp does not
repair missing data, validate absolute vertical alignment, or establish source
accuracy. See [policy and cache details](managed-clamp-cache.md).

| Code | Meaning |
| --- | --- |
| `ground_nodata` | Ground is missing at an endpoint or required path sample |
| `surface_nodata` | DSM coverage or a required surface cell is missing |
| `environment_inconsistent` | A required DSM value is below the DEM beyond the frozen strict/limited policy allowance |
| `endpoint_surface_ambiguous` | In the DSM upper-surface model, an actual antenna lies below the DSM upper surface |
| `geometry_resolution_failed` | CRS transformation or the configured path approximation failed |
| `computation_limit` | Native-cell sampling would exceed the configured budget |
| `dataset_unavailable`, `dataset_hash_mismatch` | A registered dataset is unavailable or has changed |
| `dependency_unavailable` | Rasterio or its native dependency cannot be loaded |

An antenna's absolute height is always **DEM ground + actual height above ground**.
It is never moved automatically onto a roof or treetop. A DSM cannot distinguish
open space below a canopy, bridge or roof. `endpoint_surface_ambiguous` means the
available geometry does not determine the prediction; it is not a measured
communication failure.

## Sampling and resource limits

The sampler follows the existing regional path and preserves its horizontal
distance in metres. For each DSM raster it transforms that path into pixel
coordinates, subdividing until midpoint/quarter-point deviations are at most
0.1 pixel on each axis. It then enumerates all intersected cells, including
corner contacts and both sides of an edge. Every cell interval supplies its
entry, midpoint and exit at explicit distances. Shared boundaries retain
multiple candidates; the propagation model can select the largest diffraction
coefficient at the same distance. Overall endpoints are not diffraction points.

This captures cells intersected by the approximated path; it does not promise
exact maximisation inside every interval or recover objects absent from the
source data. Sideways diffraction, material transmission and reflections are not
represented. A broad Fresnel corridor is not collapsed into a wall on the path.

Read operations use raster windows and a bounded block cache (256 MiB by default).
Each calculation context also retains immutable native grid metadata independently
of its 32-reader LRU. Exact ordered coordinate batches are reused within the
same CRS in a bounded projection cache (32,768 coordinate pairs, at most 1,024
batches). For point batches (including ground lookups along DSM paths), the
sampler encloses the exact transformed coordinates in their native CRS and
conservatively maps that enclosure into each candidate raster's pixel space.
Tiles entirely outside the batch are skipped; possible hits retain the existing
sided/edge/corner tests, including the native pixel tolerance. The scratch batch
is reused until the pending points change, with at most one CRS in that scratch
cache. It does not assume north-up rasters or approximate geographic extents.
Cache hits and candidate filtering do not change coordinate precision,
native-grid path traversal, file priority, missing-data policy or revision hash
validation. Initial grid metadata still comes from each candidate file; DSM
path subdivision is unchanged. This is batch-level filtering, not a full
field-wide spatial index. A same-input model comparison of a registered
revision owns one raster provider for the request; each model still has its
own geometry cache, classifier, sample budgets and result snapshot. The
provider may retain exact ordered multi-point lookup batches (including
sided reference points) across models, up to 200,000 coordinate pairs and
1,024 batches; no new batches are stored once the budget is reached. No
model-specific RF values or errors are shared. The request releases all
readers and caches even when a model fails; ordinary single-model runs do
not enable the cross-model batch cache.
Hard per-link sample budgets are checked while tracing and before collecting
large arrays. Exceeding a hard limit returns an explicit error rather than
silently coarsening the DSM. Tracked environment-aware GUI coverage instead
uses the cumulative checkpoints described above. Close a provider after use
or use it as a context manager.
Errors from a path evaluation include a `sample_count` work estimate, allowing a
run to charge missing or inconsistent paths against its overall sample budget.

```python
from afp_lab.raster_surface import RasterEnvironment

with RasterEnvironment(store, dataset_id, revision_sha256) as environment:
    ground_m = environment.sample(latitude, longitude)
    geometry = environment.link_samples(a, b, origin_lat, origin_lon, max_samples=100000)
    # geometry['samples']: [(distance_m, ground_m, surface_m), ...]
```

The registration CLI and sampler are verified with synthetic GeoTIFF fixtures,
including differing CRS/resolution, masks, immutable revisions and narrow
obstacles. These checks establish implementation behaviour, not field prediction
accuracy for any particular public dataset or installation.
