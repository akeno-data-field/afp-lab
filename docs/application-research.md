# Application research / アプリケーション層の研究方針

Research objectives with an implemented Field Survey v0.1 firmware prototype. Other applications remain proposals; physical operation of the prototype is unverified.

## Scope

A shared communication infrastructure should support both environmental observation and communication between people. Begin with the questions and practical needs, not a new platform for its own sake. Existing tools and protocols remain valid alternatives.

| Application | Minimum useful experiment | Later question |
| --- | --- | --- |
| Microclimate | Record and retrieve temperature and light observations from fixed nodes. | Estimate sunshine duration and compare with reference observations. |
| Radio Field Survey | Associate host requests, validated responses, timeouts, GNSS and time in local logs; firmware prototype implemented. | Calibrate coverage models using field measurements. |
| Mobile Messaging | Exchange short text/preset messages between two mobile nodes without a fixed station. | Relay, confirmation, retries and usability. |
| Position Sharing | Exchange a consented GNSS position with its fix timestamp. | Freshness, accuracy, limited periodic sharing and offline display. |
| Voice Messaging | Compare low-bitrate recorded speech on a PC, then transfer a short clip. | Quality, transfer delay, fragmentation, energy and coexistence with other traffic. |

Fixed nodes retain observation, relay and collection responsibilities. A fixed relay can extend reach when a physical path exists, but it is not required for direct communication.

The current [Field Survey firmware](../firmware/README.md) uses one fixed responder and one mobile survey terminal. It records optional uplink/downlink RSSI and host-observed RTT, keeps the GNSS track independent of radio success, and provides Graph/Status views, markers and state-change sounds. GNSS positions remain in local records rather than being transmitted in survey requests. Its [application contract](../firmware/PROTOCOL.md) defines session correlation and unknown values. A missing PONG does not identify which radio direction failed; a local transmit error is not counted as a measured link loss. Cross-compilation and native tests are available, but radio, GNSS, storage and power still require bench verification.

## Candidate application boundary

Applications should create records/messages independently of the physical radio. A candidate envelope contains an application identifier, relevant timestamps and an application-defined payload. Field Survey defines a compact versioned payload within the existing AFP header; it does not establish a mandatory schema for every future application. Addressing, message identity, queue admission, delivery confirmation and fragmentation belong at a shared transport boundary where appropriate. The broader boundary remains a research question; the v0.7 wire header is unchanged.

- Keep local sampling, GNSS fixes and radio transmission rates independent.
- Compare compact binary representation, preset-message IDs and compression against realistic payloads and airtime costs. Do not impose a single schema on all applications.
- Distinguish generation, enqueue, RF transmission, destination delivery and (if available) user read events. Display stale or unknown position and unconfirmed delivery explicitly.
- Keep short interactive traffic usable when observation or voice workloads occupy the queue; evaluate expiry, queue bounds and retry costs before selecting policies.
- Reuse existing software for analysis and audio encoding where suitable. Benchmark speech intelligibility, actual encoded bytes and transfer time; do not assume live voice is feasible.

## Privacy and operational limits

Personal messages, voice and location history are not public environmental observations. Use consent, minimal collection and explicit retention controls; research logs should be anonymized. Authenticated encryption and access control are requirements to investigate before real personal use, not implemented capabilities. Consult [data and privacy](data-and-privacy.md). Do not rely on experimental terminals for emergencies or safety-critical decisions.

## 日本語：研究の位置づけ

日照時間・気温の観測と電波到達性の調査を維持し、移動局間の文字・定型文メッセージ、位置情報、短い録音音声の交換を初期目標に加える。固定局は観測・中継・データ収集を担い、互換性のある直接リンクが成立する場合は固定局なしでも通信する。

Field Survey v0.1は、仮設固定局1台と移動局1台でPING/PONGを行うファームウェア試作として実装した。GNSS軌跡と測定結果を別々に保存し、通信不能時も位置の記録を継続する。Graph／Status切替、観測地点マーク、状態変化の音声通知を含む。現物での通信・測位・保存・給電は未検証であり、ビルド成功と実測成功を区別する。

アプリケーションID、時刻、用途ごとのペイロードを候補とし、観測・測位・送信の頻度を分離する。送信キュー、到達確認、再送、分割・再構成、優先度、有効期限は小さな実験から必要性を検証する。既存のAFP v0.7のパケット仕様はこの文書で変更しない。音声は圧縮率だけでなく聞き取りやすさ、転送時間、電波占有時間、他の通信への影響を評価する。

個人間のメッセージ、位置情報、音声は公開データ収集基盤への提供を前提にしない。認証・暗号化・同意・保存期間の扱いは実用前の検討事項であり、登山等の既存の安全確保手段を代替しない。

Related: [protocol research](protocol-research.md) · [physical implementation](physical-implementation.md) · [architecture](architecture.md).
