# Maintainer release checklist / 公開手順

The existing repository is `akeno-data-field/afp-lab`. Publish the current verified feature branch only after local review. Do not create a second repository, force-push, or create a
release tag before the final version and commit have been chosen. The MIT
notice covers original code/documentation, not third-party downloaded data.

## 1. Local verification

```sh
python -m unittest -v
node --test tests/web/*.test.cjs
node tests/test_regional_environment_ui.js
python -m afp_lab.lab --out experiments/release-check
```

Check the basic Quick Start with a fresh source checkout and no optional packages.
The examples use GSI and illustrative locations only. For the optional feature
check install `requirements-environment.txt`; verify native P.2108 with
`python -c "from afp_lab.clutter_p2108 import ensure_available; print(ensure_available())"`
and run `python -m unittest tests.test_consolidation_release -v`.

Use the same Python interpreter to install optional dependencies and start
Planner. In addition to the full suite, verify the specific managed and budget
regressions:

```sh
python -m unittest -v tests.test_coverage_budget_control tests.test_coverage_budget_integration tests.test_regional_environment tests.test_classification_next tests.test_environment_cache tests.test_managed_clamp tests.test_environment_explorer tests.test_calculation_progress
```

The native test
must not be skipped for a full four-model integration gate. If the package is
unavailable on the operator's OS, record the limitation and perform the native
check on a supported host. See [consolidation](consolidation-baseline.md#integration-gate-04)
for the saved real-data four-model replay. Earlier three-completed-model replays
are the performance baseline, not a full P.2108 test.

Manually check new Field and first-node origin, small GSI map, profile view,
progress/cancel/restart, cumulative coverage checkpoint continue/continue-all,
optional Explorer registration, old workspace restore and model comparison.
For a supported regional profile, confirm default Clamp, status for four native
data roles, same-area reuse, radius expansion, no classification acquisition
for DSM-only coverage, a four-model coverage comparison and the explicit
partial-classification choice. Confirm fixed revision replay and timing files.
Node.js is needed for developer tests only, not normal Planner use. The previous Windows UI feedback does not automatically
close every manual check. Do not claim measurement accuracy from software tests.

## 2. Review and push

Inspect the entire change from the merge base with main, not merely the last patch.
Use the repository's actual branch and remote. Do not assume that a historical
feature branch is still the working branch. Review the changes
before committing and before pushing:

```sh
git branch --show-current
git remote -v
git status --short
git diff --stat main...HEAD
git diff --cached --stat
```

Do not commit private field configurations, exact survey tracks, registered DEM/DSM
or classification files, caches, credentials, raw profiling reports or logs.
Use only reviewed sample coordinates and synthetic or cleared images. Check
[data and privacy](data-and-privacy.md) and third-party terms. Stage only intended
files, commit with an accurate message, and review the resulting branch diff.

```sh
git push -u origin HEAD
```

Open a PR to main (or update an existing PR). Verify Actions, all affected Markdown
links, the bilingual README and the actual default-branch Quick Start after merge.
CI has a basic Windows/macOS/Linux Python 3.10/3.13 matrix and a separate Linux
optional dependency job; local test passes are not hosted CI results.

## 3. Community introduction

Confirm public access and the final main commit, and choose a version/tag if needed.
Keep the first community introduction focused on the usable coverage and network
planning workflow; distinguish predictions and hardware experiments. Use the
[community drafts](community.md) only after the public default branch contains
this implementation. Invite practical questions and reproducible feedback; do not
claim affiliation, hardware certification, or calibrated accuracy.

Suggested description: `Open experimental tools for wireless network design, terrain-aware prediction and field measurements.`

Suggested topics: `lora`, `esp-now`, `m5stack`, `sensor-network`, `radio-propagation`, `simulation`, `field-research`, `python`.
