# AFP Lab - Wireless Network Design & Optimization

*Design, simulate, measure, and optimize real-world wireless data networks.*

## Purpose

Help individuals and small organizations design practical data networks from their observation and communication needs, without requiring a particular radio protocol. Akeno Data Experimental Field is the reference field for installation, operation, measurements, and reproducible lessons. This is a development direction, not a claim that all functions are implemented or that AFP Lab outperforms existing research.

## First increment: multi-radio coverage

The same deterministic terrain model estimates point-to-point link budgets at different frequencies. A radio profile is an explicit hypothesis with an ID, technology, evidence status, source/assumptions, and all five propagation settings. The example profiles are deliberately uncalibrated. They do not prescribe actual device power or regulatory settings. The 4 dB LR sensitivity difference is an assumption informed by Espressif's LR documentation, not a measured ATOM Lite characteristic. Equal frequency, antenna gain, transmit power and extra loss imply equal predicted RSSI for ESP-NOW and LR; only the receive threshold changes in this example.

Run from the repository root (one line):

```sh
python -m afp_lab.radio_coverage --config configs/geography/akeno.json --profiles configs/radio_profiles/initial-comparison.json --source-id 2 --radius-m 1000 --spacing-m 50 --out experiments/multi-radio.json
```

Use `--cache PATH --offline` to work from an existing GSI DEM cache. The resulting JSON contains `afp-radio-comparison-v1`, with each ordinary `afp-coverage-v1` result and a frozen `plan.radio_profile` including evidence and settings. `coverage.plan()` / `coverage.compute()` and the existing local `POST /api/coverage` endpoint accept an optional `radio_profile` object; omit it to preserve the original LoRa path. The explicit profile mode is a symmetric link budget; it rejects the legacy `directional_power` option rather than mixing power assumptions. Antenna gain is the combined link gain, not a hardware-specific radiation pattern.

No packet traffic, application delivery probability, airtime, interference, battery lifetime, radio interoperability, or actual firmware configuration is simulated by this comparison. The current map UI, E220 observation importer, AFP packet simulation and firmware are unchanged. GSI coverage remains Japan-oriented; additional geographic providers are future work. The existing DEM model does not represent individual buildings, vegetation, reflections or local interference. Keep results as predictions and use measurements to quantify the differences. Do not present a margin threshold as a reliability guarantee.

## Next increments, driven by field experiments

1. Add a radio selector and comparable coverage layers to Map Planner, keeping existing LoRa observation controls intact. Provide explicit editable profiles and show provenance/uncertainty.
2. Extend field measurements to ESP-NOW and LR. Preserve actual radio settings, TX/RX roles, heights, sequence numbers, sent/received counts, RSSI where available, and failed/unknown observations. Compare the same routes and conditions; calibrate per hardware/environment rather than assuming all ESP32 boards are identical.
3. Model network demand separately from radio links: sensor, observation station, relay, collection endpoint, mobile node; candidate locations and available equipment; data frequency/volume and required delivery behavior. Check compatible radio endpoints and paths; distinguish missing evidence from infeasibility.
4. Evaluate alternatives using simple feasible-set generation before advanced optimization. Show cost, power, reachability, confidence, capacity and resilience trade-offs; do not force a single weighted optimum. Include existing infrastructure and practical candidate-site constraints. Use only evidence-supported objectives and report missing inputs.

## AI-friendly by design

Maintain a coherent README, documented JSON contracts with examples, callable Python functions, CLI entry points with machine-readable results, reproducible tests, explicit assumptions and evidence, and links to verified field implementations (BOM, CAD, firmware and measurements). Keep private locations and communication logs local. Use standard tools and simple interfaces before adding dependencies or an AI-specific service. An AI assistant should be able to start from a user's requirements, select appropriate existing assets, construct a scenario, run the tool, explain alternatives and propose a field validation plan.
