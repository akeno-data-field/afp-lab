# AFP Lab regional environment profiles (v1)

## Goal

One region profile is a composition of four source roles, not a resampled four-band raster. The existing declarative, reviewed DEM/DSM source ID is the region selector. A profile digest freezes the elevation-source digest and the classification provider definitions. The same GSI and WorldCover adapters are shared by regional elevation sources, without Yamanashi/Hyogo-specific program branches.

| Role | Source | Native unit |
|---|---|---|
| ground | selected elevation source | provider asset |
| surface | paired elevation source | provider asset |
| building | GSI optimal_bvmap PMTiles, BldA | z16 vector tile |
| land_cover | ESA WorldCover 2021 v200, 10 m | 3-degree categorical GeoTIFF |

No resampling or change to propagation/diffraction/obstacle-loss logic. The managed elevation workflow still requires paired DEM/DSM assets; classification is only acquired for obstacle-aware coverage or four-model coverage comparisons. A user may disable either classification provider in regional details. A manually fixed elevation revision remains the advanced path for hand-selected classification layers. Model-dependent selection and the independent Clamp policy are saved in Field planner metadata.

## Use in Planner

Install `requirements-environment.txt` with the same Python interpreter used to
start Planner. Check the building dependencies if acquisition reports a missing
module:

```sh
python -m pip install -r requirements-environment.txt
python -c "import sys, pmtiles, mapbox_vector_tile, shapely, pyproj; print(sys.executable)"
python -m afp_lab.planner --open
```

In **地形・周辺環境**, select **地域環境プロファイル** and the desired propagation
model. Start with radius 500 m, spacing 100 m and receiver height 1 m. Use
**環境データの取得状況を確認** for a status-only check, or calculate. Accept terms
before acquiring missing data. If classification is partial, review the warning
before proceeding. To reproduce a previous manually selected combination, use
**詳細：登録済みリビジョンを固定**, not regional mode. See [usage](usage.md).

## Unified status and prepare jobs

`managed_sources` now adds regional profile metadata while keeping existing source fields. `regional_status` wraps the existing elevation status plus per-role classification status and freezes a plan with profile digest, bounds, selected providers, and elevation plan ID/digest. `regional_prepare` validates plan digest, mode and consent, then resolves the existing DEM/DSM revision and optional classification references. Cached mode never fetches classification data. Download mode requires explicit terms acceptance and online mode. Required elevation failure is fatal. Optional classification failure returns explicit warnings and partial references; the Planner requires a further choice to proceed before applying the result.

Each role shows native unit counts, not percent of usable paths, valid pixels or building count. A missing GSI tile differs from a present tile with no BldA feature. Unknown classification remains a hypothesis and is never evidence of clear sky. WorldCover's existing mapping is tree cover and mangrove only; it is not a complete natural-obstacle inventory. Acquisition times and height/classification temporal mismatches remain unverified.

## Cache and reproducibility

- DEM/DSM: previous raw, prepared, normalized, quality and snapshot caches are unchanged; the existing Clamp default is retained.
- Buildings: `_explorer/managed-classification/gsi/<generation SHA>/<z-x-y>.json` contains normalized full-tile WGS84 polygons with source raw tile SHA, generation and record digest. The original PMTiles archive is not copied. A present empty feature list and a no-tile receipt are distinct. A repeated subset of cached full tiles needs no remote connection. A larger area fetches only missing tiles when the archive validator remains the same. When missing-tile acquisition discovers a different archive version, the requested subset is resolved from that version only; old generations remain on disk. Partial failures retain successful tiles. No background freshness checking or automatic pruning; a fully cached set continues using its pinned version.
- `_explorer/managed-classification/gsi-snapshots` maps tile-subset identity to an immutable combined building layer (`_classification/managed-gsi-buildings/<revision>`). Full tile polygons are combined, not clipped to a radio AOI. This keeps the reference count bounded. The existing manual GSI layers were clipped to requested bounds and are not migrated to this native-unit cache.
- WorldCover: reuse verified existing full-product registrations matching canonical source URL, provider ID, product edition and code mapping. Fetch only missing product tiles, with the existing per-file and cumulative download bounds. Imported rasters with uncertain provenance are not assumed equivalent.
- `_explorer/managed-regional-snapshots/<SHA>.json` stores references to elevation revision, actual classification layers, bounds, profile, selected providers, policy, availability and any fallback warnings. The Field also stores this snapshot and the actual `environment.classification_layers` references. Saved results retain existing immutable source evidence. No existing revisions or files are deleted or edited by this patch.

## Scope and remaining limits

This extends the existing automatic **coverage** workflow: selected radio/legacy coverage and four-model coverage comparison. Network connectivity and observation-point prediction still use the last fixed elevation/classification references; automatic AOI preparation for those paths remains a separate integration. Explicit GSI DEM and manual fixed modes are unchanged. In automatic mode the regional policy owns classification references, rather than merging stale manually selected layers; use fixed mode for manual layers. For now providers are built-in GSI/WorldCover (on/off), with elevation sources from the existing source registry; adding additional provider adapters is future work.

The existing GSI safety bounds (128 z16 tiles per requested area, PMTiles request/byte and feature caps) and WorldCover byte budgets remain. Larger or dense areas can report optional data unavailable; they do not silently fabricate data. A region outside GSI coverage can still use the paired elevation provider and WorldCover if available. Refreshing the DEM/DSM index does not force a GSI archive refresh. Building combined GeoJSON snapshots may duplicate polygon bytes across different tile subsets; no pruning or RF-path speedup in this candidate. Operator-local Windows coverage checks F–J were reported successful on
2026-12-14 after starting Planner with the correct Python environment (see
[validation](validation.md)). These checks do not establish provider availability
on every host, quantitative RF accuracy or performance targets. The local
Node.js-only independent test was not run.
