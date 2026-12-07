# AFP Lab — Wireless Network Design & Optimization

*Design, simulate, measure, and optimize real-world wireless data networks.*

[English](README.md) · [明野データ実験フィールド](https://akeno-data-field.kenkoichiban.jp/) · [MITライセンス](LICENSE)

**技術ではなく、知りたいことから始める。**

AFP Lab（AKENO Field Protocol Lab）は、地域の通信インフラを自分たちで構築し、環境観測や人と人との通信に活用するため、無線通信・電波伝搬・設備設計を研究するオープンな実験基盤です。山梨県北杜市明野での活動を起点としますが、特定の地域や通信方式の普及を目的にしません。既存技術で十分なら活用し、課題や学習目的が明確になったときに独自技術を研究します。

今後は、個人や中小企業が観測・通信の目的から出発し、通信方式や配置の選択肢を比較し、実測を通じて予測を改善できる設計ツールへ発展させます。明野はその実践・検証を行うリファレンスフィールドです。現在の機能、今後の設計計画とAIフレンドリーな開発方針は[通信網設計・最適化](docs/network-planning.md)を参照してください。

## 本体プロジェクト：明野データ実験フィールド

**[明野データ実験フィールド — 活動公式サイト](https://akeno-data-field.kenkoichiban.jp/)**

AFP Labは、明野データ実験フィールドの技術研究を担うリポジトリです。活動サイトは地域の人や一般の読者に知りたいこと、観測、発見を伝える場所。GitHubは技術者・研究者が設計、実装、再現方法、疑問、改善提案を共有する場所です。AFPを使っていない方の参加も歓迎します。

## 3つの研究領域

| 研究 | 問い | 現在の対象 |
| --- | --- | --- |
| Protocol Research | どう通信すればよいか | AFPの仮想通信、マルチホップ、ACK・衝突・キュー実験と2ノード用ファームウェア試作 |
| Radio Field Research | どこに設置すればよいか | 地形を考慮した点対点予測、面的な到達マップ、実機検証前のField Surveyファームウェア |
| Field Engineering | どう設置し維持すればよいか | 筐体・電源の設計資料（[固定局の寸法試作CAD](hardware/field-node/README.md)・[移動局CAD](hardware/mobile-node/README.md)）、フィールド検証前 |

![人工地形を用いた到達マップ](docs/images/coverage-synthetic.png)

*v0.7のブラウザ試験画面。背景・標高は人工データ、座標は説明用。実測結果ではありません。*

## AFPの研究目標

[中山のフィールド訪問（Field Note 005）](https://akeno-data-field.kenkoichiban.jp/notes/field-note-005/)をきっかけに、参加するノードの増加を、通信量の増加だけでなく通信網の堅牢性の向上につなげる仕組みを研究します。

| 研究目標 | 内容 |
| --- | --- |
| **Self-organizing — 自ら構成する** | 近隣機器を認識し、役割と通信網を形成する。 |
| **Self-coordinating — 自ら調整する** | 経路と送信タイミングを調整し、限られた通信資源を利用する。 |
| **Self-healing — 自ら回復する** | 代替経路がある場合、機器やリンクの故障から回復する。 |
| **Scalable — 参加とともに成長する** | 新たな参加を通信範囲・経路の多様性・堅牢性の向上につなげる。 |

いずれも実装済み機能ではなく、実験によって追求する研究目標です。時刻・送信制御、近隣探索、代表選出、分散的な調整の実験計画と参考RFCは[通信プロトコルの研究計画](docs/protocol-research.md)を参照してください。

## 初期アプリケーション / Initial Applications

以下はフィールド研究の目標です。Radio Field Surveyはファームウェアv0.1の試作を実装しましたが、実機による測定は未検証です。他のアプリケーションは研究計画の段階です。

| アプリケーション | 初期実現目標 |
| --- | --- |
| Microclimate Observation | 地点ごとの気温と推定日照時間の比較 |
| Radio Field Survey | GNSSの位置・時刻とPING/PONGの結果・取得可能なRSSIを関連付ける。ファームウェア試作を実装、実測検証前 |
| Mobile Messaging | 移動局同士の文字・定型文通信と、必要に応じた固定局による中継 |
| Position Sharing | 同意した参加者間での時刻付き位置情報の交換 |
| Voice Messaging | 短い録音音声の低ビットレート・非同期転送の実験 |

固定局の観測・中継・データ収集の役割は維持します。互換性のある無線リンクが成立する範囲では、固定局や携帯電話網、インターネットがなくても移動局間で直接通信できることを目指します。個人間のメッセージや位置情報は公開観測データとは区別します。詳細は[アプリケーション層の研究方針](docs/application-research.md)を参照してください。

## Radio Agnostic — 特定の無線機に依存しない設計

既存のRadioInterfaceとcapabilities()を起点に、実機による検証結果に応じて共通インターフェースを発展させます。E220-JP（UART）アダプターは試作を実装し、Cardputer-Adv用Cap LoRa-1262のSX1262（SPI）は今後の無線実験候補としています。AFPが共通でも電波上の互換性が保証されるわけではありません。異種無線間の中継には両方式に対応する装置が必要になる場合があります。既存の仮想実験を維持しながら実機へ展開します。[実機実装の研究計画](docs/physical-implementation.md)を参照してください。

## Field Surveyファームウェア v0.1

[`firmware/`](firmware/README.md)に、ATOM Lite＋E220-JPの固定応答局と、Cardputer-Adv＋E220-JPの移動測定局による2ノードの直接通信実験を実装しています。移動局はCap LoRa-1262をGNSS取得に使用し、Graph／Status表示、microSDへの測定結果・独立したGNSS軌跡・イベントの保存、通信状態の変化の音声通知を行います。両局は容量を制限した共通C++ AFPコアと既存のversion-1ヘッダーを使用します。測定ペイロードと観測できる事象の定義は[ファームウェアの通信仕様](firmware/PROTOCOL.md)を参照してください。

固定局・移動局のESP32向けクロスコンパイルと、テスト用入出力によるコア・UARTアダプター・移動局サービスの自動テストを行っています。**このファームウェアによる実際のRF通信、GNSS受信、microSDへの書き込み、内蔵電池駆動、屋外運用は未検証**です。今回の2ノード試作には、将来の4ノード観測・中継構成は含まれません。書き込み手順は[導入ガイド](firmware/README.md)、確認済みの範囲は[検証記録](docs/validation.md)にまとめています。

## すぐ試す

v0.7のシミュレーションはPython 3.10以上とブラウザがあれば動きます。追加Pythonパッケージや無線機は不要です。Windowsでは `python`、macOS/Linuxでは環境に応じて `python3` を使用してください。リポジトリのルートで実行します。

```sh
python -m unittest -v
python -m afp_lab.lab --out experiments/demo --open
```

8シナリオをオフライン実行できます。ブラウザが開かなければ `experiments/demo/index.html` を開いてください。同時送信と時間差送信、人工地形上の比較などをNetwork Observatoryで観察できます。

地理院地図による配置と電波到達マップは次のコマンドです。

```sh
python -m afp_lab.planner --open
```

<http://127.0.0.1:8765/> が開きます。サンプルの端末は設置候補を説明するための座標で、実際の設備や自宅の場所ではありません。Coverage Mapで基準端末、半径、格子間隔、受信アンテナ高を指定して計算します。初めは半径3km、200m間隔がおすすめです。広域の半径15kmを選択すると格子間隔は500mになります（地形断面間隔10mを推奨）。計算上限は維持しています。地図・標高タイルは未キャッシュ時に国土地理院へアクセスします。詳細は[操作ガイド](docs/usage.md)を参照してください。

## 何が分かり、何がまだ分からないか

- 75件の自動テスト、8シナリオ。2026年12月2日にWindowsで全75件のテストが成功（4.261秒）。従来版ではWindowsで実GSI地形の1,961格子計算、Linuxで全74件のテストを確認。今回の15km対応では明野側と中山側からの2回の計算に成功したとの運用者報告があります。
- AFPの通信ロジックをRadio Interface、端末時計、Local Recorderから分離。仮想無線場だけが持つ真値を端末に渡しません。
- 地形予測は単一ナイフエッジ・固定追加損失・受信感度閾値による近似で、実測校正前です。緑の領域も安定通信を保証しません。
- 実機用AFPファームウェアとE220 UARTアダプターは試作を実装しました。再送・動的経路・暗号化・認証・時刻同期・法規制を判定する機能は未実装です。Pythonの仮想通信とは異なり、ファームウェアは設定済みのE220を接続すると送信します。災害時通信は将来の応用研究であり、安全を保証する通信設備ではありません。

## リポジトリ構成

```
afp-lab/
  afp_lab/              Pythonパッケージ（通信・仮想実験・地形・各種ツール）
    web/                Map Planner / Observatory のHTMLテンプレート
  tests/                75件の自動テスト
  configs/
    geography/          地域カタログと配置サンプル
    scenarios/          8種類の実験条件
  examples/             初期プロトタイプの記録例
  docs/                 設計・進化の歴史・技術調査・原資料
  hardware/             固定局・移動局の機構設計資料とCAD
  firmware/             Arduinoスケッチ、共通C++ライブラリ、ネイティブテスト
  .github/              CI・Issueテンプレート
```

公開用にパッケージ化しましたが、通信・電波伝搬のアルゴリズムは変更していません。リポジトリのルートから `python -m afp_lab.lab`、`python -m afp_lab.planner` などで起動できます。追加インストールや `PYTHONPATH` 設定は不要です。実験結果、キャッシュ、非公開データは従来どおりローカル管理です。

## 技術資料

- [設計の進化 v0.1–v0.7（日本語）](docs/design-evolution.ja.md) — 7段階の構成図から、技術的な問いと設計判断の歴史を読む
- [Design evolution（英語）](docs/design-evolution.md) / [Architecture and contracts](docs/architecture.md)
- [通信プロトコルの研究計画（日英）](docs/protocol-research.md) — 四つの研究目標、時刻・送信制御から始める実験計画、参考RFC
- [アプリケーション層の研究方針（日英）](docs/application-research.md) — 観測、メッセージ、位置、音声
- [実機実装の研究計画（日英）](docs/physical-implementation.md) — 固定局・移動局、無線機非依存性、実機検証
- [Field Surveyファームウェア](firmware/README.md) / [通信仕様](firmware/PROTOCOL.md) — 2ノード試作の導入・ビルド・操作・測定値の意味
- [E220のソース調査・実験課題（日英）](docs/e220-research.md) — メーカーの実装、内蔵ファームウェア、仮想モデルを区別
- [Field Engineering（日英）](docs/field-engineering.md) — 筐体、アンテナ、電源、センサー、施工と保守（[移動局CAD](hardware/mobile-node/README.md)を含む）
- [検証結果](docs/validation.md) / [各版の原資料](docs/history/README.md)
- [参加方法](CONTRIBUTING.md) / [データ・出典・プライバシー](docs/data-and-privacy.md)

## ライセンス

AFP Labのオリジナルのソフトウェア・文書はMITライセンス。地理院タイルなど第三者のデータは対象外であり、各提供元の利用条件に従います。M5StackやEbyte、Meshtastic等の第三者製品・プロジェクトの公式実装ではありません。
