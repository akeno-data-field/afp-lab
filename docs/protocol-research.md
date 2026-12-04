# Protocol research agenda / 通信プロトコルの研究計画

2026-12-02 · Research objectives and proposed experiments (not implemented features)

Field context: [Field Note 005 — かつての通信拠点から、明野を眺める](https://akeno-data-field.kenkoichiban.jp/notes/field-note-005/).

## Research objectives

A participant should be able to install a node for their own observations and, where conditions allow, contribute to the resilience of the shared communication infrastructure. Increasing node count should increase the opportunities for useful paths and redundancy, rather than simply increasing unnecessary transmissions. This is a hypothesis to evaluate under bounded airtime, energy, traffic and physical connectivity, not a guarantee of monotonic performance.

| Objective | Research goal |
| --- | --- |
| **Self-organizing** | Discover neighbors, select useful roles and form a network without manually assigning every route. |
| **Self-coordinating** | Coordinate routes and transmission opportunities while minimizing control traffic and interference. |
| **Self-healing** | Recover from failed nodes or links by selecting alternative roles and routes, where alternatives exist. |
| **Scalable** | Turn additional participating nodes into useful coverage, path diversity and resilience under realistic resource limits. |

These are AFP research objectives, not reasons to replace a suitable existing protocol. Compare with existing systems and adopt them when they meet the observation requirements.

## From propagation to coordination

The field visit to Nakayama, a historical signal-fire site, motivated a new question: a node with broad radio coverage may be valuable for bridging otherwise separate regions, but also creates an interference and traffic concentration risk. A high-coverage node is not automatically the best relay. Candidate roles include local representative, inter-region relay, time reference and standby; they may overlap, change, or be unnecessary. Avoid a mandatory single coordinator. Evaluate roles using local evidence and the cost of discovering and maintaining them.

```mermaid
flowchart LR
    A1[Sensor A1] --- RA[Representative A]
    A2[Sensor A2] --- RA
    A2 --- SA[Alternate A]
    RA --- B[Wide-area relay]
    B --- RB[Representative B]
    RB --- B1[Sensor B1]
    RB --- B2[Sensor B2]
    RB --- SB[Alternate B]
    SA -. candidate alternative .- SB
    SA --- RA
```

Conceptual logical topology, not an installed network or a simulated result. A physically feasible alternate path is required for recovery.

## Proposed research sequence

Version numbers are deliberately not assigned here; advance when the preceding evidence warrants it.

| Phase | Research question | Candidate comparisons |
| --- | --- | --- |
| 1. Time and scheduling | Can local transmission timing reduce collision losses without assuming a perfect shared clock? | Existing unscheduled relay; randomized backoff; fixed slots with ideal timing (reference only); independent drifting clocks; on-air synchronization and slots with guard time. |
| 2. Neighbor discovery | Which link and node properties can actually be inferred from received frames? | Discovery intervals, bidirectional reachability, link quality, expiry and change-driven control traffic. |
| 3. Role selection and routing | Can useful relays be selected using local observations, without flooding every packet? | Uncontrolled forwarding; configured representatives; distributed selection; alternatives and failure recovery. |
| 4. Distributed coordination | Can local agreements increase useful network capacity as the field grows? | Link conflicts, spatial reuse, regional coordination, dynamic slot allocation; compare with an offline global-information reference. |

### First experiment: time and scheduling

The existing scenarios `02_collision` and `05_staggered` isolate the effect of simultaneous and externally staggered sends. Extend that baseline, rather than replacing it. Keep payload, offered traffic, geography, radio model and random seed comparable across variants. Measure all traffic, including synchronization, ACKs, relays and retries. Sweep clock offset/drift, synchronization interval, guard time, UART and module queue delays, hidden-node topology and offered load. Distinguish generation time, local send request, actual RF occupancy and delivery.

Use existing `VirtualNodeClock` and `NodeClock` boundaries. ClockMapping and the simulation event clock are for observation/reference only, not information available to a physical AFP node. Synchronization must use host-observable messages and a local clock. A scheduled local send is not necessarily a scheduled RF transmission; the current E220-inspired interface exposes host admission, not RF-completion guarantees. Bench-measure timing before assigning real slot bounds.

For subsequent phases, compare fixed total offered traffic and traffic growing with node count. Increase node density separately from geographical extent. Inject node and link outages, including loss of a key bridge or time reference. Use repeated seeded runs for stochastic policies and report variability as well as averages.

| Metric | What it tests |
| --- | --- |
| Unique deliveries / offered observations | End-to-end delivery reliability |
| Delivery delay (including tail), loss and ACKs | Responsiveness and confirmation |
| RF transmissions and airtime per useful delivery | Communication cost |
| Control bytes, transmissions and airtime | Cost of synchronization, discovery and coordination |
| Collision, half-duplex, queue drops | Failure mechanisms in the virtual field |
| Recovery time and delivery during a failure | Resilience with alternative paths |
| Per-node load and estimated energy | Bottlenecks and uneven burden |

Preserve the eight baseline scenarios and current test suite. Treat global graph coloring, ideal time and complete link information as reference experiments only; do not expose them to the distributed host logic. The existing planner has a 20-node limit; larger experiments require explicit performance and validation work. Model limitations (e.g. capture, below-threshold interference and real radio timing) must remain visible. A simulation does not establish regulatory compliance, deployed performance or emergency communication readiness.

## Cross-cutting experiments: mobile applications and radio portability (2026-12-04)

The four objectives and existing research sequence remain unchanged. Use periodic observations and event-driven personal messages as contrasting workloads. Compare direct mobile links without infrastructure, fixed-relay links, mobility and temporary disconnection. Evaluate delivery confirmation, latency, useful throughput, channel occupancy, queue contention and energy; include fragmented voice traffic only after small-message behavior is understood. Compare equal offered workloads and report the conditions and limitations of each radio.

Study E220-JP and SX1262 physical adapters through the existing RadioInterface boundary. Distinguish host queue admission from RF transmission and end-to-end delivery. Declare optional observations (e.g. SNR and RF completion), payload limits, timing behavior and radio constraints instead of manufacturing unavailable values. Do not assume that E220 framing and direct SX1262 framing are interoperable. A dual-radio bridge is a separate experiment, subject to radio compatibility, interference and regulatory verification.

See [application research](application-research.md) and [physical implementation](physical-implementation.md). Meshtastic, Reticulum and other existing systems are comparative references, not AFP compatibility claims. Retain the original research goals and baseline experiments.

日本語：四つの研究目標と既存の研究順序は維持する。定期観測と不定期のメッセージを比較し、移動・通信途絶・固定局を経由しない直接通信も評価する。E220-JPとSX1262の実機を比較し、無線機ごとの制約、取得可能な観測値、送信受付と実際のRF送信の差を明らかにする。異なる無線方式間の中継は独立した実験とする。

## References

The following are research references, not AFP compatibility or implementation claims.

- [RFC 7181 — OLSRv2](https://www.rfc-editor.org/rfc/rfc7181.html): selective multipoint relays and routing in mobile ad hoc networks.
- [RFC 7554 — TSCH problem statement](https://www.rfc-editor.org/rfc/rfc7554.html): time-slotted channel hopping in low-power networks.
- [RFC 9033 — 6TiSCH Minimal Scheduling Function](https://www.rfc-editor.org/rfc/rfc9033.html): decentralized schedule management, adapting to load and schedule collisions.
- [RFC 6206 — Trickle](https://www.rfc-editor.org/rfc/rfc6206.html): suppression of redundant control transmissions when information is stable.

TSCH/6TiSCH are based on IEEE 802.15.4, not LoRa. Evaluate the underlying ideas against AFP's airtime, hardware, local regulations and implementation constraints.

## 日本語：研究の位置づけ

中山展望台で生まれた問いは、電波がどこまで届くかだけでなく、限られた電波資源をどのように分け合い、どの機器が何を中継するか、というものです。広域中継に適した地点は重要な役割を担う可能性がありますが、混雑や単一障害点にもなり得ます。

- **Self-organizing — 自ら構成する：** 互いの存在を認識し、役割と通信網を形成する。
- **Self-coordinating — 自ら調整する：** 経路と送信タイミングを調整し、限られた通信資源を効率よく利用する。
- **Self-healing — 自ら回復する：** 代替経路がある場合、機器やリンクの故障から通信網を再構成する。
- **Scalable — 参加とともに成長する：** ノードの増加を通信範囲、経路の多様性、堅牢性の向上につなげる条件を明らかにする。

最初の研究は時刻と送信制御です。既存の同時送信・時間差送信実験を起点に、ランダムバックオフ、理想同期の固定時間枠、時計のずれ、通信による同期を比較します。その後、近隣探索、代表選出、経路制御、分散的な送信調整へ進みます。時刻同期の制御通信も含め、到達率・遅延・電波占有時間・障害からの回復などを評価します。シミュレーターの真値をノードの判断に利用しない設計原則を維持します。

参加すること自体が、地域の通信インフラを育てることにつながる。これは研究目標であり、実装済み機能でも、無制限の性能向上を保証するものでもありません。
