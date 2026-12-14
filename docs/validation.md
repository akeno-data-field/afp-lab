# Validation and evidence / 検証記録

## Managed regional environment and coverage validation (2026-12-14)

Operator-local checks on Windows (Python 3.14 virtual environment) after the
coverage continuation, elevation-cache, Clamp/prepared-cache and regional
profile updates:

- The targeted command below completed **60 tests in 9.694 s, OK**, including
  native raster and classification fixtures, provider-version/cache behavior,
  incremental preparation, quality policy, timing, and HTTP progress/cancel
  regression checks. The earlier 26-test run had a CP932 decode error in an
  existing test; that test was corrected to read UTF-8 and passed subsequently.
- A–D (small-area and incremental DSM estimation trials) were reported to work
  as expected. E (2 km radius, 50 m grid, LoRa, DSM estimation) completed under
  Clamp; its map showed promising qualitative agreement with surveyed response
  and nonresponse locations. It is not a calibrated or quantitative accuracy
  result, and the prior strict run is not a same-workload performance baseline.
- F–J (regional automatic preparation, repeat use, wider area, DSM-only and
  four-model coverage comparison) were reported successful after restarting
  Planner with the same virtual-environment Python used for dependencies. An
  earlier attempt failed to import `mapbox_vector_tile` because a different
  interpreter was used. The missing-classification dialog was displayed rather
  than silently accepting that failure. The status screen recognized existing
  elevation and WorldCover data; old clipped building registrations were not
  migrated into the new full-tile cache.

```sh
python -m unittest -v tests.test_regional_environment tests.test_classification_next tests.test_environment_cache tests.test_managed_clamp tests.test_environment_explorer tests.test_calculation_progress
```

The local standalone `tests/test_regional_environment_ui.js` test was not run
because Node.js was unavailable; browser interaction was tested by the operator.
The targeted command above is not the entire repository regression suite or a
hosted CI run; it does not include the dedicated coverage-budget integration
modules. Deprecation warnings from Shapely/Affine were observed without test
failures. Before release, run the remaining [release checks](publishing.md).
No exact private station coordinates, raw tracks, data hashes or timing files
are included here. RF-path profiling/optimization and quantitative comparison
at actual measured coordinates remain open research tasks.

## Consolidated environment and Planner validation (2026-12-09)

The operator completed the Yamanashi and Hyogo data acquisition, registration,
coverage and section-inspection trials after correcting their Source Profiles.
The three completed models reproduce their stored numerical projections before
and after optimization. Akeno comparison time changed from 176.429 s to 14.579 s;
Tatsuno from 47.487 s to 26.654 s. These are operator-local, same-case timings,
not general speed or RF accuracy guarantees. See [consolidation evidence](consolidation-baseline.md)
for workloads, model availability and replay commands. P.2108 was not configured
in these two real-data comparisons.

The operator's Windows run after 02d/03 completed 400 tests (397 passed, 3 skipped,
no failures) and the UI was reported easier to operate. The subsequent integration preparation on Linux
(Python 3.13.5, Node 22) passed 402 Python tests (3 skipped), 73 JavaScript tests,
and the eight offline packet scenarios. With third-party site-packages excluded
(`python -S`), 402 tests ran with 70 optional skips and no failures. The new
synthetic four-model comparison exercised a test-double P.2108 adapter; the
native P.2108 integration test was skipped because its optional package was
unavailable on that Linux test host. After 04/05, the operator confirmed that both
patches were already applied (reverse apply checks) and reported 406 Windows
regression tests in 44.968 s (403 passed, 3 skipped, no failures). The native
P.2108 availability check reported NTIA/ITS `proplib-p2108` 1.1.0, native 1.1,
P.2108-2 (11/2026), section 3.1, and `P2108-1.1-x64.dll`. All five
`tests.test_consolidation_release` tests passed on Windows, including the native
four-model integration test. This completes the native synthetic integration
check, not the real-data four-model replay. Shapely, Pyproj and Rasterio were
available on the Linux test host; live PMTiles and WorldCover acquisition and a
fresh optional-package installation were not independently verified. These
results do not certify the model or hardware. Hosted Actions and a real-data
comparison with all four models complete remain release checks. No private coordinates, data revisions or raw reports are
included in this evidence summary.

## Field Survey firmware software verification

Field Survey v0.1 has been implemented for an ATOM Lite fixed responder and a Cardputer-Adv survey terminal. The evidence below is software verification, not a physical radio experiment. Build/upload instructions are maintained in [the firmware guide](../firmware/README.md); measurement and wire semantics are maintained in [the protocol contract](../firmware/PROTOCOL.md).

| Check | Evidence |
| --- | --- |
| ESP32 cross-compilation | All five targets passed using Arduino CLI 1.6.0 and ESP32 Arduino core 3.3.7: fixed responder, mobile survey, Atom survey test, and E220 configuration reader on Atom and Cardputer. |
| Mobile dependencies | M5Cardputer 1.1.1, M5Unified 0.3.1, M5GFX 0.3.1 and TinyGPSPlus 1.0.3. |
| Portable AFP core and survey | Seven native test suites passed: codec bounds, bounded queues, ACK matching/expiry, four-packet pacing, response correlation, local errors and long runs. Includes 2,000 measurements and sequence rollover. |
| Python/C++ wire compatibility | Three native vectors, five Python round trips and five malformed inputs passed against the existing Python codec. |
| E220 adapter | Native tests passed for profile decoding, fragmented/adjacent UART input, optional RSSI, bounded parsing, write pacing and register readback. |
| Combined protocol/adapter | Five integration suites passed using test UART endpoints, including the four-frame exchange and physical-link addressing independent of AFP node IDs. |
| Cardputer services | Native tests passed using the actual TinyGPSPlus parser with simulated serial, filesystem, display and keyboard I/O. Covers invalid/stale GNSS, session records, storage failures and UI controls. |

The shared core builds with C++11 and `-Wall -Wextra -Werror -pedantic`. AddressSanitizer/UndefinedBehaviorSanitizer checks passed for the portable core with leak detection disabled because the execution environment does not support LeakSanitizer. None of these checks evaluates real UART electrical behavior, RF airtime, GNSS reception, a physical SD card, display readability, antenna installation or battery-powered peripherals.

The final Python regression also passed: `python -m unittest -v` completed all 75 tests in 2.936 seconds, and all eight bundled simulation scenarios retained the baseline results below. The firmware is an additional implementation; the Python algorithms and bundled scenarios remain unchanged. Current reproduction commands and hosted CI configuration are in the firmware guide. A local test pass must not be presented as a completed GitHub Actions run.

## Wide-area coverage update (2026-12-02)

The project operator reported successful completion of two real GSI-backed coverage calculations at a 15 km radius, from Akeno and Nakayama. The study compares hypothetical antenna placements (3 m and 10 m above ground respectively); it is not a controlled comparison of terrain alone, nor measured radio coverage. See [Field Note 005](https://akeno-data-field.kenkoichiban.jp/notes/field-note-005/).

The update adds a regression test for a source offset from the field origin, a 15 km / 500 m grid, valid receivers beyond the source placement boundary, and rejection of requests exceeding the radius, placement and computation limits. On 2026-12-02 the project operator ran `python -m unittest discover -v` on Windows (Python 3.15 series) after restoring the repository baseline and applying the coverage patch: 75/75 tests passed in 4.261 s, including `test_wide_coverage_off_origin`. The coverage changes were committed as `f81eab5`. The HTTP 400/403/404 responses were expected negative-path tests; ResourceWarning messages did not cause failures. The prior 74-test baseline below is historical evidence. No new RF hardware measurements or independent GSI reproduction are claimed.

## Baseline integrity (public package preparation, 2026-11-26)

The original public package was extracted from `afp-lab-v0.7.zip` (SHA-256 `60c2083ca610faa4386e3554915178cb6772680e99f9a06ae454fddfa1bf6eb6`). At the initial packaging step, all 34 original executable Python/HTML files, sample JSON and JSONL files outside generated `results/` were checked byte-for-byte against that archive. The original public-package test log is preserved under `history/`.

### Repository layout revision (2026-11-26)

The package is now organized into `afp_lab/`, `tests/`, `configs/`, `examples/` and `docs/`. Changes to Python code are limited to package imports, resource paths, command help and package markers. The 74 existing test cases and assertions are retained; imports, mock target paths and fixture paths are adapted to the new layout. The protocol, radio, terrain and coverage algorithms, record schemas, HTML templates and bundled data are unchanged. The internal experiment engine version stays 0.6.0.

- Linux, Python 3.13.5: `python -m unittest -v` — 74/74 PASS (2.922 s in the revision check).
- Executed old and new packages against the same eight bundled scenarios. All generated files (experiment JSON, HTML and trace directories) matched byte-for-byte.
- Replayed traces 01 and 06 in each package; all generated replay files also matched byte-for-byte.
- The planner's local HTTP tests cover HTML serving, configuration, coverage computation and profile inspection using fixtures. The CLI entry point and argument help were checked. No new live-GSI or hardware run has been made on this package revision.
- The hosted GitHub Actions matrix (Python 3.10/3.13, Windows/macOS/Linux) is updated for module entry points; it has not yet run on GitHub. The Mermaid diagrams are authored for GitHub's Markdown renderer; hosted rendering has not yet been checked.

See [the layout revision test log](history/TEST-RESULTS-public-layout.txt). Previous evidence below remains applicable to the original v0.7 prototype and must not be confused with newly repeated field verification.

## Scenario baseline (simulation, not field observations)

| Scenario | Delivered/offered | ACK | RF TX | Collisions | Host queue drops |
| --- | ---: | ---: | ---: | ---: | ---: |
| 01 Relay / ACK | 1/1 | 1 | 4 | 0 | 0 |
| 02 Hidden-node collision | 0/2 | 0 | 2 | 2 | 0 |
| 03 Link address filtering | 1/1 | 1 | 2 | 0 | 0 |
| 04 UART queue saturation | 2/3 | 2 | 4 | 0 | 1 |
| 05 Staggered sends | 2/2 | 2 | 8 | 0 | 0 |
| 06 Independent node clocks | 1/1 | 1 | 4 | 0 | 0 |
| 07 Synthetic hills / simultaneous | 0/2 | 0 | 2 | 2 | 0 |
| 08 Synthetic hills / staggered | 2/2 | 2 | 4 | 0 | 0 |

Reproduce from the root:

```sh
python -m unittest -v
python -m afp_lab.lab --out experiments/regression
python -m afp_lab.lab --collect experiments/regression/traces/01 experiments/regression/traces/06 --out experiments/replay
```

## Earlier v0.7 evidence (2026-11-25)

- Development environment: 63 existing + 11 new tests, original eight scenario summaries preserved. Browser fixture tested with synthetic terrain/background and a test HTTP bridge due to environment restrictions. Artificial DEM 5 km/200 m grid: 1,961 centers, 656,132 profile samples, about 1.6 seconds in one illustrative measurement; real GSI fetch/decode not included.
- Project operator's Windows run (Python 3.15 series): all 74 tests passed in 4.420 s. Map Planner returned HTTP 200. A real GSI-backed coverage computation reached 1,961/1,961 cells and returned HTTP 200, approximately 52 s from the recorded run-ID timestamp to the HTTP response, including tile acquisition. This is project-reported operational evidence, not an independently repeated benchmark. The raw private log with local user paths and tile indices is deliberately not redistributed.
- Test logs include expected HTTP 400/403/404 responses from validation/security tests. Python 3.15 produced `ResourceWarning` messages for HTTPError cleanup in tests; the suite passed. No source changes were made to silence those warnings in this package.

Earlier original [test logs and design notes](history/README.md) retain the historical verification status at the time of each prototype. The later Windows run supersedes the old v0.7 statement that live GSI and Windows were unverified. Neither the browser fixture nor Windows operation establishes measured radio performance.

## Earlier hardware validation limitations

The earlier prototype evidence did not establish full physical verification of the AFP firmware and E220 UART adapter: no RF bench calibration of timing, receive framing, sensitivity, energy or regulatory compliance; no actual GNSS, microSD or battery-power integration test with this firmware; no quantitative RF field validation, statistical coverage confidence, real time synchronization, long-term equipment endurance or disaster-use readiness at that stage. Later survey overlays and the December 14 software/field checks above provide operational and qualitative evidence, not hardware certification or calibrated prediction accuracy. macOS and Raspberry Pi OS are plausible Python targets but not verified here. Source investigation, native tests and cross-compilation are separate from measured hardware behavior. The planner is local research software, not a hardened public network service.
