# AFP Lab — Wireless Network Design & Optimization

*Design, simulate, measure, and optimize real-world wireless data networks.*

[English](README.md) · [明野データ実験フィールド](https://akeno-data-field.kenkoichiban.jp/) · [MITライセンス](LICENSE)

**技術ではなく、知りたいことから始める。**

AFP Lab（AKENO Field Protocol Lab）は、個人や中小企業が、観測や通信の目的に合った無線データ通信網を設計し、実測を通じて改善するためのオープンな実験基盤です。

明野データ実験フィールド（山梨県北杜市）を実践と検証の場とし、特定の地域や通信方式に依存しない方法を研究します。既存の技術を活用し、必要な場合に独自技術を研究します。

![AFP Map Planner — 地図上の機器配置と選択機器の設定、接続確認](docs/images/map-planner-workspace.png)

*公開用サンプル配置による画面例。機器は実際の設置場所を示すものではなく、評価は実測ではなく予測です。背景地図：国土地理院。*

## すぐ試す

Python 3.10以上とブラウザが必要です。同梱の実験と地理院DEMによる地形予測には、追加パッケージ、Node.js、無線機は不要です。登録DEM／DSMとITU-R P.2108には追加の依存ライブラリを使います。[環境データの登録](docs/environment-data.md)を参照してください。リポジトリのルートで実行してください（環境により `python3`）。

```sh
python -m afp_lab.planner --config configs/network_planning/example-field.json --open
```

[サンプル配置](configs/network_planning/example-field.json)を開き、次の流れで試せます。

1. **置く・選ぶ** — 地図上の機器を選び、用途、通信方式、高さ、データ需要を設定する。機器の追加・移動もここで行う。
2. **確かめる** — **配置を確認**を押し、観測端末から収集拠点までの接続見込みを見る。問題があれば、その機器を選んで修正する。
3. **比べる・残す** — 必要に応じて**案を比べる**から候補を評価し、地図で比較・採用する。**作業を保存**で続きから再開できる。

**固定局一つから調べる場合**は、**＋ 測定・設置地点**を置き、到達範囲の画面で**実測を重ねる**を開きます。Field SurveyのZIPを読み込み、LoRa・ESP-NOW・LRの実測を予測地図に表示できます。通信網の役割・通信需要・移動局の登録は不要です。

**設置環境を考慮する場合**は、**地形・周辺環境**で、地形、登録DEM＋DSM、地形＋P.2108の局周辺補正を選びます。必要な出典情報がある標高データは、地域を限定せず登録できます。同じ配置・無線条件で3モデルを比較し、計算できないモデルや不明な地点も残します。アンテナ高さは常にDEMの地面からの高さです。[モデルの選び方](docs/usage.md#choose-the-installation-environment-and-propagation-model)を参照してください。

ブラウザが開かない場合は <http://127.0.0.1:8765/>。終了は `Ctrl+C`。未キャッシュの地図・標高の取得にはインターネット接続が必要です。

→ [操作ガイド](docs/usage.md) — 基本操作、目的別ツール、保存・再開、CLI

## 知りたいことに応じて使う

地図と機器の配置を中心に、必要なときだけ評価ツールを開きます。すべての評価を順番に実行する必要はありません。

| 知りたいこと | 使う機能 |
| --- | --- |
| この機器からどこまで届くか | **この機器から届く範囲を見る** — LoRa、ESP-NOW、ESP-NOW LRのプロファイル別予測・比較、LoRa実測対応の予測 |
| 収集拠点までデータを運べるか | **配置を確認**／**経路・接続を調べる** — 中継を含む経路、通信余裕、地形断面 |
| データが集中しても運べるか | **通信量・容量を確認**／**時間の評価へ** — 流入・流出、無線の負荷、送信待ち、遅延 |
| どの配置案を採用するか | **案を比べる** — 設置候補・経路・運用条件を段階的に比較し、評価済みの代表案をプレビュー・採用 |
| 環境の仮定で予測がどれだけ変わるか | **同じ条件で3モデルを比較** — 地形・DSM・P.2108で到達範囲または通信網の接続を比較。実アンテナの直線、計算用の参照線、損失内訳を確認 |
| 実際の通信は予測と一致するか | **実測を重ねる** — Field Survey v1/v2/v3混在ZIPから測定・方式を選び、実測点を重ねる。実際の測定位置での新しい予測を、元の実測とは別に保存する。従来のLoRa損失分析は研究用ツールに維持。単独のATOM ESP-NOW CSV評価は[別ツール](docs/espnow-survey.md) |

評価条件と結果はローカルで管理し、JSONやCLIで検討できます。保存結果にはモデルとデータの版を記録し、再計算時には対応するデータと実装を確認します。現在のField出力は `afp-field` の `schema_version: 2`、作業保存は `afp-planner-workspace-v2` で識別し、読込側が未対応の版は拒否します。配置案の比較は、条件と得失を見て人が選ぶためのものです。詳細は[通信網設計・最適化](docs/network-planning.md)。

## 研究と実地検証

AFP Labは[明野データ実験フィールド](https://akeno-data-field.kenkoichiban.jp/)の技術研究リポジトリです。AFP以外の通信方式を使う方の実験・改善提案も歓迎します。

| 研究領域 | 問いと研究内容 |
| --- | --- |
| Protocol Research | どう通信すればよいか — AFPの仮想通信、時刻・経路・調整の研究。[通信プロトコルの研究計画](docs/protocol-research.md) |
| Radio Field Research | どこに設置すればよいか — 地形予測、配置設計、フィールド測定。[通信網設計](docs/network-planning.md)・[Field Survey](firmware/README.md) |
| Field Engineering | どう設置し維持すればよいか — 筐体、電源、センサー、施工。[研究方針](docs/field-engineering.md)・[固定局CAD](hardware/field-node/README.md)・[移動局CAD](hardware/mobile-node/README.md) |

観測、移動局メッセージング、位置共有、音声などの[アプリケーション研究](docs/application-research.md)と、自律構成・調整・回復・スケーラビリティを目指すプロトコル研究を進めています。これらは研究目標であり、実装済み機能を示すものではありません。

### オフラインの仮想通信実験

```sh
python -m afp_lab.lab --out experiments/demo --open
```

8種類のシナリオでACK・衝突・送信タイミングなどを比較できます。再現方法や検証コマンドは[操作ガイド](docs/usage.md)・[参加ガイド](CONTRIBUTING.md)へ。

### 現在の限界

- 地形・DSM・P.2108による接続予測は実測校正前です。DSMは上面形状、P.2108は局周辺の統計的な補正であり、特定の建物の損失、反射、材質による透過を確定しません。環境データの欠損や曖昧さは不明として残します。通信量・時間の評価もモデル上の結果であり、安定通信や配送を保証しません。
- AFPのE220-JP用Field Surveyファームウェアは試作です。実機での検証範囲は[検証記録](docs/validation.md)・[ファームウェア導入ガイド](firmware/README.md)を参照してください。動的経路、暗号化・認証、分散時刻同期、法規制の判定は未実装です。安全を要する通信に依存しないでください。
- 異なる無線方式間の直接通信は保証されません。実機構成と中継の前提は[実機実装の研究計画](docs/physical-implementation.md)へ。

## 技術資料

| 資料 | 内容 |
| --- | --- |
| [操作ガイド](docs/usage.md)・[通信網設計・最適化](docs/network-planning.md) | UI、CLI、モデルの前提、AIフレンドリーな入出力 |
| [環境データの登録](docs/environment-data.md) | 地域に依存しないDEM／DSM登録、高さの基準、サンプリング、追加の依存ライブラリ |
| [アーキテクチャ](docs/architecture.md)・[設計の進化（JA）](docs/design-evolution.ja.md) / [EN](docs/design-evolution.md) | 実装仕様と設計判断の歴史 |
| [通信プロトコル](docs/protocol-research.md)・[アプリケーション](docs/application-research.md)・[実機実装](docs/physical-implementation.md) | 研究目標と実験計画 |
| [Field Survey実測](docs/observation-v08.md)・[ESP-NOW実測](docs/espnow-survey.md) | 記録・予測比較の方法 |
| [ファームウェア](firmware/README.md)・[通信仕様](firmware/PROTOCOL.md)・[E220調査](docs/e220-research.md) | 実機の試作、設定、検証方法 |
| [検証記録](docs/validation.md)・[歴史資料](docs/history/README.md) | 確認済みの範囲と過去の実験 |
| [参加ガイド](CONTRIBUTING.md)・[データ・出典・プライバシー](docs/data-and-privacy.md) | 開発・実験の参加方法、公開範囲 |

## リポジトリ構成

`afp_lab/`（計算・Web UI）、`configs/`（サンプル・評価条件）、`tests/`（回帰テスト）、`firmware/`（試作ファームウェア）、`hardware/`（機構設計）、`docs/`（技術資料）。実験結果、キャッシュ、非公開データはローカルで管理します。

## ライセンス

オリジナルのソフトウェアと文書は[MITライセンス](LICENSE)。地理院タイルなど第三者データは各提供元の利用条件に従います。第三者の無線機・通信プロジェクトの公式実装ではありません。
