# Consolidation — Baseline, performance and integration evidence

2026-12-09. Scope: preserve the current local diffraction/obstacle implementation, correct the two built-in Source Profiles, and capture a reproducible benchmark before performance work. No propagation logic, stored measurements, registered datasets, saved reports, or user Source Profiles are changed by the installer.

## Confirmed field integration

- Akeno: 96 automatically acquired assets. A 360.6 m section reproduced the previously imported ground/surface geometry, free-space loss 82.89 dB, single knife-edge diffraction 26.34 dB, Delta-Bullington diffraction 39.12 dB. Generic vs classified vegetation changes the obstacle term (1.62 vs 0.93 dB); these are different classification inputs, not a download discrepancy.
- Tatsuno: 9 DEM + 9 DSM tiles downloaded from the GSJ direct endpoint, decoded and registered. Of 316 non-source points, terrain-only 316 reachable, DSM surface 48 reachable / 268 unknown, obstacle-aware 278 reachable / 32 below threshold / 6 unknown. In the 450 m section, diffraction 33.94 dB (single knife-edge), 44.14 dB (Delta-Bullington). P.2108 was unavailable because terminal clutter inputs were not configured. These are functional trials, not field calibration or proof of standard conformance.
- Update the Yamanashi host allowlist with `japan-pointcloud.s3.ap-northeast-1.amazonaws.com` and the GSJ asset templates to `https://tiles.gsj.jp/tiles/elev2/hyogodem/{z}/{x}/{y}.webp` and `https://tiles.gsj.jp/tiles/elev2/hyogodsm/{z}/{x}/{y}.webp`.
- Do not allow unrestricted redirects. The user Profile overrides in `environment-data/_explorer/sources` are left unchanged and may take precedence over built-in Profiles.

## Benchmark on the local checkout

From the repository root, with the same Python environment used for Planner:

```powershell
python -m unittest discover -s tests -p test_consolidation_baseline.py -v
python tools/consolidation_baseline.py --list
python tools/consolidation_baseline.py --case yamanashi-auto-test01
python tools/consolidation_baseline.py --case gsj-hyogo-dem-dsm
```

The script selects the newest coverage model-comparison saved on disk for each dataset ID. Check the displayed radius, spacing, receiver height, and revision; choose the exact file instead with `--report <path>` if necessary. The Tatsuno screenshot identifies `gsj-hyogo-dem-dsm` rather than the suggested trial name. `--search-root`, `--store`, and `--cache` can be set if the Planner was launched with custom paths. No network is allowed by default; `--online` is required for uncached GSI inputs. Run without another calculation consuming resources. This is a replay through the same local comparison handler, not a benchmark of HTTP transfer or browser rendering. It may take as long as the original calculation.

For a diagnosis, repeat Akeno with `--profile` (cProfile adds overhead):

```powershell
python tools/consolidation_baseline.py --case yamanashi-auto-test01 --profile
```

Results are in `experiments/consolidation/<UTC timestamp>/` (never overwrite existing files). `baseline.json` records the Git HEAD/status/diff hash, input fingerprint, settings, elapsed wall time, per-model environment initialization and evaluation timings, and regression differences. `input-comparison.json` and `comparison.json` retain the frozen input and full replay output. `profile.txt` and `profile.pstats` identify function-level bottlenecks when profiling is enabled. Exit status 0 = comparison projection matches; 2 = differences; 3 = no complete model. An error or interruption is recorded in baseline.json. Exact equality is checked for frozen numerical inputs, complete model cells (including diagnostics), summaries, selected plan fields, and unavailable reasons; producer/version metadata and execution counters are not part of this check. This is not a comparison of raw report bytes or all provenance fields. Full reports remain available for independent review.

After later optimization, replay using `--report <baseline-directory>/comparison.json` and compare the unprofiled elapsed times under equivalent conditions; the stored reference remains unchanged. The benchmark should not be treated as evidence of equal results if any important model is unavailable or if source/dataset/classification settings differ. A full P.2108 case still needs a separately saved comparison with configured terminal environments.

## Consolidation 02/03

User-local measurements, 2026-12-09, same saved cases and data revisions:

| Stage | Akeno, 500 m / 100 m | Tatsuno, 500 m / 50 m |
|---|---:|---:|
| Baseline | 176.429 s | 47.487 s |
| 02a | 36.324 s | not measured |
| 02b | 17.824 s | 26.999 s |
| 02c | 14.579 s | 26.654 s |

All replay projections matched. P.2108 was unavailable in these two cases;
these tests do not prove that four completed model results match. Timing is
not a general speed guarantee. 02a caches projections and raster metadata;
02b excludes disjoint candidates conservatively; 02c shares raw raster work
within a comparison while preserving independent per-model evaluation limits.

02d adds a local progress panel for coverage, multi-radio coverage, network
link evaluation and model comparisons. Cancellation is cooperative at work
boundaries, not a forced interrupt of file I/O. The final save phase cannot be
cancelled. Legacy callers without a calculation ID retain synchronous behavior.

03 new Field defaults: GSI DEM, terrain model, explicit Delta-Bullington
land diffraction, zero additional loss. The first node sets the origin; existing
nonempty fields are not moved automatically. Old saved fields retain their
model and diffraction semantics. New GUI environment-aware evaluation snapshots
materialize an omission of an unspecified nonzero profile extra loss; an explicit
retain decision requires its original settings and rationale. Raw historical
reports and CLI example profiles remain unchanged. The terrain/P.2108/DSM
options are ordered by workflow. Detailed settings remain accessible. Standard
paired downloads start strict review automatically but require explicit user
registration. See environment-explorer.md for the scope of source evidence.

The operator reported successful application of 02d/03 on Windows (400 tests,
3 skips, no failures) and improved UI usability. This is not a claim that every
manual UI path was independently checked.

## Integration gate (04)

`tests/test_consolidation_release.py` checks the public examples, the corrected
provider profiles, and equivalence of separate versus combined/reversed four-model
runs for synthetic registered terrain, including coverage and network evaluation.
The test-double adapter checks orchestration only; the native test separately
requires a loadable NTIA implementation. Run it with:

```sh
python -c "from afp_lab.clutter_p2108 import ensure_available; print(ensure_available())"
python -m unittest tests.test_consolidation_release -v
```

A native test skip is not a pass of that gate. On 2026-12-09 the operator's
Windows availability check and all five release tests passed, including the
native synthetic four-model integration test; see [validation](validation.md).
To finish the separate real-data gate,
select a registered dataset, explicitly set P.2108 for the transmitting station
and evaluation receiver (or each used network station), and save a new coverage
comparison with four complete columns. Use one supported radio profile initially.
Then run `python tools/consolidation_baseline.py --report PATH --require-all-models`
(replace PATH with that comparison file). The option rejects an incomplete
reference or replay, even when the numerical projection is otherwise equal.
The previous two timings remain valid three-completed-model baselines; do not
replace them with the new four-model workload.

See [validation](validation.md) for the current regression evidence and
[publishing](publishing.md) for the remaining release gates.

## Privacy

The generated reports contain coordinates and dataset identities. Do not commit experiment results, raw geodata, local profiles or caches. Share timing summaries and profile.txt only after reviewing paths/coordinates; share a source-only archive for development if the latest source has not been pushed.
