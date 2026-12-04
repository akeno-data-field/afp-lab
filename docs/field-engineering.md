# Field Engineering / フィールド設備技術

**Research plan, not validated deployment instructions.** This is the third pillar alongside Protocol Research and Radio Field Research. It addresses a different question: how can local people install, use and maintain shared communication infrastructure for environmental observation and communication between people affordably and safely?

## Equipment design records / 設備設計資料

- [FE-PWR-001 — Modular Solar Power Supply / モジュール組立式独立太陽光電源](field-engineering/power-module.md): Rev. 0.1, procurement complete, prototype not yet validated. Covers the shared 1S solar power module, component selection, assembly design and planned tests for FE-05/FE-06.

- [FE-NODE-001 — Integrated Pole Shell / ポール一体型固定局](../hardware/field-node/README.md): Rev. P0.1 mechanical fit-test prototype. Integrates the enclosure, solar-panel slots and pole mount; 4 W standard and 6 W mechanical expansion. Print-part Blender model, reproducible source, oriented STL and historical CAD checks. External radiation-shield meshes are excluded and detailed manufacturer references are simplified in public assembly previews. Slicing, physical fit, powered assembly and outdoor validation remain pending.

  [Print-part layout (.blend)](../hardware/field-node/models/RevP01_print_parts.blend) · [Public assembly generator](../hardware/field-node/source/print_release.py) · [Fit-test STL](../hardware/field-node/stl_oriented_mm/) · [Third-party notices](../hardware/field-node/THIRD_PARTY_NOTICES.md)

- [AFP Mobile Node — 移動局の機構設計](../hardware/mobile-node/README.md): Tapered Back Design, Rev.0.2-P1 power packaging review and P0 inert print baseline. Replaceable 18650, USB-C charging proposal, GoPro-compatible mount, folding stand and sensor attachment points. CAD/STEP/GLB, review checks and P0 fit-test STL. No powered fabrication or field validation.

## Candidate roles

| Role | Purpose | Questions |
| --- | --- | --- |
| Sensor node | Observe the environment; local wired, BLE or Wi-Fi link where sufficient | Measurement accuracy, power, exposure, replacement |
| Field collector | Aggregate nearby observations; local storage and long-range link | Data reduction, outages, buffer, antenna, battery |
| Relay node | Extend coverage from suitable locations | Continuous receive power, solar/battery sizing, winter operation |
| Base station | Collect, store and analyze data | Availability, backups, network access, physical maintenance |
| Mobile node | Exchange text, preset and position messages; investigate short recorded voice messages; record radio field measurements | Standalone operation without a smartphone, GNSS, outdoor usability, portability, energy and cold-weather operation |

The role is independent of the transport choice. ESP32, nRF52, RP2040 or another MCU may be appropriate depending on the interfaces, certification, power and reliability requirements. Not every sensor needs LoRa. Local aggregation may reduce overhead; it also creates a failure domain, so data retention and recovery matter. Fixed nodes retain their observation, relay and collection roles; compatible mobile nodes should also communicate directly when a link exists. Reuse integrated displays, controls, audio and storage where suitable. The initial hardware candidates, shared power concept and validation sequence are maintained in the [physical implementation plan](physical-implementation.md); application requirements are described in [application research](application-research.md).

## Proposed experiments

| ID | Change one factor | Observe |
| --- | --- | --- |
| FE-01 | Stock antenna in/out of suitable resin enclosure | RSSI, delivered packets, case proximity |
| FE-02 | Antenna orientation (same approved antenna) | RSSI and delivery under different polarization geometry |
| FE-03 | Safe, controlled antenna height and position | Predicted versus measured link quality |
| FE-04 | Natural dry/wet conditions | Variability, moisture ingress and weather effects |
| FE-05 | Day/night temperature inside enclosure; controlled temperature tests | Condensation, temperature limits, sensor bias, startup and operation at low temperature |
| FE-06 | Supported receive/sleep modes and workload | Whole-device Wh/day, peak current, startup behavior |
| FE-07 | BLE/Wi-Fi/wired local aggregation | Completeness, latency, energy and maintenance effort |
| FE-08 | Mobile terminal display, input and mounting | Direct-sunlight readability, standalone outdoor usability, handling and power |
| FE-09 | Mobile GNSS, receive and messaging workloads; built-in versus external 1S power in separate comparisons | Run time, voltage/current, peak current, restart and data retention |

Record a baseline first; keep all other conditions fixed as far as practical and repeat measurements. RSSI is only available for received packets; also record the number sent and lost to avoid selection bias. Document failures and uncertainty. Solar autonomy requires measured device energy, site-specific seasonal generation and safe battery charging within manufacturer temperature limits. Verify power paths, supply limits and simultaneous interfaces, including those of portable nodes, before combining modules. A module's rating does not establish the assembled device's rating.

## Installation and safety

Use equipment with appropriate weather resistance; account for UV, wind, snow, water ingress, condensation, heat, lightning and mounting. Protect electronics while exposing sensors appropriately (e.g. radiation shield and airflow for ambient temperature). For portable equipment, also evaluate splash resistance, impact resistance and secure carrying or mounting. Experimental mobile communication must remain supplementary to existing outdoor safety and emergency communication methods. Consult qualified local contractors for permanent outdoor mounting, electrical work, lightning protection and other work requiring qualifications. Do not assume an arbitrary antenna or cable is covered by Japanese technical conformity certification; use the approved combination and verify with the manufacturer or relevant authority. No antenna modification or firmware change is approved by this project.

## Field records

For each device, track: anonymous site/device ID, MCU and radio model/revision, firmware, certification/configuration, antenna model/gain/orientation/height, feedline, enclosure, power source and protection, sensor installation/calibration, measurement time, maintenance, and observed data. Keep exact coordinates and private owner information outside the public repository. Keep personal messages, voice and location history separate from public observation records; record only the diagnostic data needed for research, with consent and anonymization as appropriate. Publish generalized diagrams, safe repeatable methods, cost estimates and anonymized results with consent.

平時の環境観測と人と人との通信を基本とし、災害時に地域内掲示板を補完的に利用する構想がある。ただし災害対応は未実装で、認証・優先配送・情報の失効・迂回・非常電源・運用手順などの検証が必要。既存の緊急通報や防災設備を置き換えない。地域の電気・通信・施工業者が担える作業を、安全と資格要件を考慮して標準化し、設置・保守の知識を地域に蓄積することも研究の目的とする。
