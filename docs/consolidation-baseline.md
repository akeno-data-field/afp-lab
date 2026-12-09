# Consolidation 01 — Baseline & Performance Analysis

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

## Next steps (not implemented in phase 01)

1. Optimize area-based candidate selection and coordinate transformations, preserving native resolution, overlap priority, masks, and boundary semantics. Reuse verified dataset context and compatible geometry across model/radio evaluations; profile before choosing implementation and maintain bounded memory.
2. Progress reporting/cancellation: fixed input snapshot, phase/model/grid progress, elapsed time and safe termination; no partial result presented as complete.
3. UI simplification: terrain/GSI by default; then P.2108; then DSM. Preserve all four models, research diagnostics, explicit extra-loss overrides, saved conditions. Set new extra loss to 0 dB; never silently re-interpret saved nonzero losses. Auto-origin for first node of new fields; warn on out-of-region existing fields. Reduce EDE form inputs only where provider evidence supports it, fold file lists and metadata.
4. Regression and clean setup tests with Akeno, Tatsuno and a configured P.2108 comparison, then README/quick-start/community introduction. The standard diffraction default remains a decision after numerical regression (do not change during baseline).

## Privacy

The generated reports contain coordinates and dataset identities. Do not commit experiment results, raw geodata, local profiles or caches. Share timing summaries and profile.txt only after reviewing paths/coordinates; share a source-only archive for development if the latest source has not been pushed.
