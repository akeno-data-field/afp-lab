# Data, attribution and privacy / データと公開範囲

## Data sources and rights

The repository's original code and original documentation are offered under MIT. It does not distribute M5Stack/Ebyte/Meshtastic firmware, third-party maps or real elevation tiles. External names identify relevant technologies and sources; no affiliation is implied. The basic tools use Python standard-library modules and browser APIs. Optional native and geospatial packages retain their own licenses.

GSI (Geospatial Information Authority of Japan / 国土地理院) is the current map/DEM provider. The planner requests std, pale, relief and seamlessphoto backgrounds; `dem_gsi.py` reads DEM5A/5B/5C PNG at z15 and DEM10B (`dem_png`) at z14. The DEM reader follows the signed RGB elevation format with NoData handling. The link approximation uses a legacy knife edge or the explicitly versioned P.526-16 Delta-Bullington land implementation. This is not certification of the recommendation.

- GSI tile list and layer-specific conditions: https://maps.gsi.go.jp/development/ichiran.html
- GSI elevation tile encoding: https://cyberjapandata.gsi.go.jp/development/demtile.html
- GSI content terms: https://www.gsi.go.jp/kikakuchousei/kikakuchousei40182.html
- ITU-R P.526: https://www.itu.int/rec/R-REC-P.526/en

When publishing GSI-derived maps or results, identify the source and that the data was processed (e.g. 「国土地理院 標高タイルを加工して作成」), check layer-specific attribution, third-party terms, and applicable Survey Act procedures. MIT does not cover downloaded data or relieve these obligations. The synthetic coverage illustration uses generated tiles/terrain. The README map screenshots use GSI background maps and processed GSI elevation tiles; the Tatsuno DSM profile uses processed Hyogo Prefecture / GSJ elevation tiles. The field-survey screenshot contains selected real observations, not bundled raw survey tracks. Each illustration retains its attribution and interpretation. Sample Akeno and Tatsuno coordinates are illustrative candidate points, not site agreements or actual installation positions. The frozen scenarios 07/08 are synthetic tests.

For optional environment and classification sources, see the built-in [Source Profiles](../afp_lab/environment_sources/) and [Explorer guide](environment-explorer.md). DEM/DSM and classification layers retain their source and license evidence. They are not redistributed under the repository MIT license. Confirm terms for each data source before downloading or publishing derived results.

## Local data and external connections

The included service is loopback-only. Field JSON, coverage JSON, prepared scenarios, traces and DEM tile identifiers can reveal precise locations, names, messages, timestamps or coverage of private property. They are local output, not intended as automatic publication material. Map tiles are requested by the browser. Python may request GSI DEM tiles, regional elevation indexes/assets, GSI building PMTiles ranges and WorldCover tiles; these requests can reveal the requested geographic area or tiles to the relevant provider. Managed coverage uses explicit source terms/consent and local caches. The cached-only option does not download missing assets, but an online status check can fetch elevation indexes. Offline Planner mode disables managed data downloads; browser basemap traffic is separate. There is no intended upload of Field JSON to a project server. Do not equate local operation with zero external traffic. Use offline mode and verified local caches where appropriate (browser backgrounds are separate). Treat `_explorer` caches/receipts/jobs, regional snapshots and calculation-timing files as local generated records; do not publish them by default.

Keep private input files in `private/` or outside the repository. `.gitignore` helps exclude generated directories, credentials and common field downloads but cannot identify every sensitive filename or redact content. Before commits, check `git status`, staged files, screenshots/metadata and experiment records. Remove exact private coordinates, names, device identifiers and tokens; publish only consented, suitably generalized evidence. If sensitive data enters Git history, deleting the file in a later commit is not sufficient.

公開版では個人の実地形計算ログ、私有地の実配置JSON、取得済みDEMキャッシュを含めない。実行時に生成される結果はローカルで管理する。公開用サンプルと人工地形は配布ZIPに含める。
