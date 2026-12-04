# Physical implementation / 実機実装の研究計画

2026-12-04 · Initial hardware candidates and validation agenda; not validated build instructions or deployed firmware.

## Initial four-node configuration

| Role | Count | Candidate equipment |
| --- | ---: | --- |
| Fixed observation/relay | 2 | ATOM Lite, PortABC, E220-JP, ENV III, DLight, RTC, shared 1S solar power module. |
| Mobile survey/messaging | 2 | Cardputer-Adv, Cap LoRa-1262 (SX1262 + GNSS), external E220-JP for the initial E220 network, built-in battery and candidate external 1S power. |

The fixed-node role and initial temperature/sunshine research are unchanged. The four E220 units support the initial common radio network. The two SX1262 units allow a separate direct-radio experiment. Spare ATOM Lite units and the standalone GNSS/microphone remain lab resources. The candidate external power module uses a single 18650 cell (3,000–3,600 mAh), not a direct parallel connection to the Cardputer battery. See [Field Engineering](field-engineering.md) for the shared power design, [FE-NODE-001 Rev. P0.1](../hardware/field-node/README.md) for the fixed-node mechanical fit-test prototype (4 W standard, 6 W mechanical expansion; slicing and assembly pending), and [AFP Mobile Node](../hardware/mobile-node/README.md) for the tapered-back CAD and 1S USB-C power packaging review. The mobile mechanical CAD does not include the external E220-JP placement; verify actual parts, dimensions, power paths and interfaces before assembly.

## Radio-agnostic implementation

Retain the existing AFP packet codec, node semantics, RadioInterface, NodeClock and recorder boundaries as the reference baseline. Portable implementation must be demonstrated, not assumed. Do not expose simulator-only information to physical node logic.

| Adapter | Status | Role |
| --- | --- | --- |
| Virtual E220 | Existing | Repeatable simulation baseline |
| E220-JP / UART | Planned | Initial fixed/mobile communication |
| SX1262 / SPI | Planned, RF operation conditional on conformity verification | Direct-control radio research |

The interface should declare capabilities rather than emulate unsupported observations. Verify maximum frame sizes, admission/queue semantics, real RF timing, receive metadata (RSSI and optional SNR), local time, and constraints on transmissions. A host send request is not proof of RF completion or destination delivery. Keep board-specific hardware access and UI separate from the shared protocol where practical. Do not introduce unnecessary abstractions before comparing actual adapters.

Shared AFP frames do not establish radio interoperability. E220 internal framing and direct SX1262 framing must be treated as distinct until proven otherwise. An optional dual-radio bridge may forward compatible AFP messages between radio domains; evaluate interference, duplicate suppression, loop prevention, timing and energy before deploying it. Neither a bridge nor direct SX1262 transmission is required for the first E220 experiment.

## Proposed validation sequence

| Step | Evidence required |
| --- | --- |
| 1. Hardware bring-up | Inventory and pin/power checks; bench operation of each supported component; safe power and thermal behavior. |
| 2. E220 adapter | Bidirectional link, binary test vectors, RSSI and observable timing; compare with existing simulation semantics. |
| 3. Fixed observation and mobile survey | Local records, time and GNSS association, recoverable data and comparison with field conditions. |
| 4. Mobile messaging | Direct two-node messaging first, then fixed relay and position exchange; verify delivery status. |
| 5. SX1262 adapter | Confirm Japanese conformity conditions, then compare compatible direct links under recorded settings. |
| 6. Optional experiments | Dual-radio bridging, compressed voice and mixed traffic, only as preceding evidence warrants. |

For each step, record board/firmware versions, radio configuration, environment, logs and limitations. Reuse the existing eight scenarios and tests; add cross-platform test vectors and physical tests without replacing the reproducible baseline.

## Regulatory and safety gate

Confirm the exact module revision, technical conformity marking, approved antenna combination and permitted configuration and host behavior in Japan before any experimental RF transmission. A module's maximum chip capability is not authorization to use that setting. This plan does not approve a radio configuration, an enclosure for permanent installation or an unattended battery system. Verify cold-temperature charging limits and safe power operation; do not use this experimental network as an emergency communication replacement.

## 日本語：実機展開の方針

初期構成は固定局2台（ATOM Lite＋E220-JP＋観測機器）と移動局2台（Cardputer-Adv＋Cap LoRa-1262＋外付けE220-JP）。まずE220で共通通信網を実現し、SX1262は国内の認証条件と適合性を確認したうえで直接制御型無線の比較研究に利用する。固定局の完成を待たず、移動局間の直接通信も試す。内蔵電池の動作と、1S 18650外部電源の安全性・稼働時間は個別に検証する。[固定局の機構設計](../hardware/field-node/README.md)はRev. P0.1の寸法・組立試作版（4W標準、6Wは機械的拡張、スライス・実機組立は未完了）。[移動局の機構設計](../hardware/mobile-node/README.md)に傾斜背面CADとUSB-C充電回路の配置レビューを収録する。外付けE220-JPの機構配置は現行CADの対象外。

RadioInterfaceとcapabilities()を起点とし、既存のAFPコアと無線機固有処理を分離する。無線機の違いを隠すために存在しない測定値を作らず、送信受付と実際の送信、到達確認を区別する。共通AFP仕様と電波上の互換性は別問題である。異種無線の中継は独立した研究課題とする。

ここでは詳細配線・筐体寸法・RF設定・新しいパケット仕様を確定しない。実機の設計レビュー、電源・低温試験、通信実験を通じて決定し、再現可能な方法と結果を公開する。

Related: [v0.7 architecture](architecture.md) · [protocol research](protocol-research.md) · [application research](application-research.md) · [Field Engineering](field-engineering.md).
