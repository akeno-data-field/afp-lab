# AFP Lab — Wireless Network Design & Optimization

*Design, simulate, measure, and optimize real-world wireless data networks.*

[English](README.md) · [明野データ実験フィールド](https://akeno-data-field.kenkoichiban.jp/) · [MITライセンス](LICENSE)

**技術ではなく、知りたいことから始める。**

AFP Lab（AKENO Field Protocol Lab）は、個人や中小企業が、観測や通信の目的に合った無線データ通信網を設計し、実測を通じて改善するためのオープンな実験基盤です。

明野データ実験フィールド（山梨県北杜市）を実践と検証の場とし、特定の地域や通信方式に依存しない方法を研究します。既存の技術を活用し、必要な場合に独自技術を研究します。

![龍野城周辺の到達範囲予測 — 地形とDelta-Bullington回折](docs/images/coverage-tatsuno.png)

*電波の届く範囲を調べる：兵庫県・龍野城周辺の仮想固定局。地形のみの予測から、山が電波の到達範囲に与える影響を調べられます。緑は受信マージン10dB以上、黄は0dB以上10dB未満、赤は0dB未満。実測ではなく予測です。背景地図：国土地理院。国土地理院の標高タイルを加工して作成。*

## すぐ試す

日本国内の基本的な地形予測にはPython 3.10以上とブラウザだけで十分です。追加パッケージ、Node.js、無線機は不要です。リポジトリをcloneするかダウンロードし、ルートで実行してください（環境により `python3`）。

```sh
git clone https://github.com/akeno-data-field/afp-lab.git
cd afp-lab
python -m afp_lab.planner --config configs/geography/tatsuno-coverage.json --open
```

まず兵庫県・龍野城周辺の仮想固定局で試します。

1. 地図のN1を選び、**この機器から届く範囲を見る**を押す。
2. LoRa、ESP-NOW、ESP-NOW LRから方式を選ぶ。最初は半径500m、格子間隔100m、受信アンテナ高1mを指定し、**この方式の範囲を計算**する。
3. 地図上の計算地点を選び、地形断面や受信マージンを確認する。設置高さを変えて再計算してみる。結果は予測であり、実測ではない。

自分の地域で試すときは**新規フィールド**を押し、地図を移動して**＋ 測定・設置地点**を配置します。最初の機器の位置が地形原点になります。新規フィールドは地形のみ、Delta-Bullington回折、追加損失0dBが標準です。**作業を保存**で続きから再開できます。

[明野の到達範囲サンプル](configs/geography/akeno-coverage.json)はもう一つの仮想固定局、[通信網サンプル](configs/network_planning/example-field.json)は観測端末と収集拠点の配置例です。**作業を開く**または `--config` で読み込めます。到達範囲サンプルは地理院DEMを使用し、個別登録済みのDSMデータは不要です。実際の機器設置位置ではありません。

ブラウザが開かない場合は <http://127.0.0.1:8765/>。終了は `Ctrl+C`。未キャッシュの地図・標高の取得にはインターネット接続が必要です。UIは主に日本語です。

**環境を詳しく考慮したい場合**は、`python -m pip install -r requirements-environment.txt` で追加依存ライブラリを導入し、同じPython環境でPlannerを起動してください。**地形・周辺環境**で地域環境プロファイル（山梨県・兵庫県など）を選ぶと、到達範囲の計算に必要なDEM・DSM、DSM推定や4モデルの到達範囲比較では選択した建物・土地被覆も自動準備されます。取得済み・加工済みデータを再利用し、不足分は利用条件を確認して取得します。新しい自動管理データの標準品質方針はClampです。まず半径500m・格子間隔100mで試してください。範囲ごとにデータセットを命名・登録する必要はありません。[地域環境プロファイル](docs/regional-environment.md)、[操作ガイド](docs/usage.md)、[追加依存ライブラリと手動登録](docs/environment-data.md)を参照してください。4モデル比較は研究機能であり、精度の順位を保証しません。

## 知りたいことに応じて使う

地図と機器の配置を中心に、必要なときだけ評価ツールを開きます。すべての評価を順番に実行する必要はありません。

| 知りたいこと | 使う機能 |
| --- | --- |
| この機器からどこまで届くか | **この機器から届く範囲を見る** — LoRa、ESP-NOW、ESP-NOW LRのプロファイル別予測・比較、LoRa実測対応の予測 |
| 収集拠点までデータを運べるか | **配置を確認**／**経路・接続を調べる** — 中継を含む経路、通信余裕、地形断面 |
| データが集中しても運べるか | **通信量・容量を確認**／**時間の評価へ** — 流入・流出、無線の負荷、送信待ち、遅延 |
| どの配置案を採用するか | **案を比べる** — 設置候補・経路・運用条件を段階的に比較し、評価済みの代表案をプレビュー・採用 |
| 環境の仮定で予測がどれだけ変わるか | **同じ条件で4モデルを比較** — 地形・P.2108・DSM上面回折・障害物推定の仮定を比較。実アンテナの直線、計算用の参照線、損失内訳を確認 |
| 実際の通信は予測と一致するか | **実測を重ねる** — Field Survey v1/v2/v3混在ZIPから測定・方式を選び、実測点を重ねる。実際の測定位置での新しい予測を、元の実測とは別に保存する。従来のLoRa損失分析は研究用ツールに維持。単独のATOM ESP-NOW CSV評価は[別ツール](docs/espnow-survey.md) |

評価条件と結果はローカルで管理し、JSONやCLIで検討できます。保存結果にはモデルとデータの版を記録し、再計算時には対応するデータと実装を確認します。現在のField出力は `afp-field` の `schema_version: 2`、作業保存は `afp-planner-workspace-v2` で識別し、読込側が未対応の版は拒否します。配置案の比較は、条件と得失を見て人が選ぶためのものです。詳細は[通信網設計・最適化](docs/network-planning.md)。

### 自分の通信網を設計する

![観測端末から収集拠点までの経路とデータ流量を表示した通信網の設計例](docs/images/map-planner-workspace.png)

*明野の仮想通信網で、機器配置、通信方式、経路、データ流量を評価する画面例。機器は実際の設置場所を示すものではありません。背景地図：国土地理院。国土地理院の標高タイルを加工して作成。*

### 実測から学ぶ

![明野でのLoRa通信実測を到達範囲予測に重畳し、地点予測とRSSIの差を表示](docs/images/field-survey-overlay.png)

*明野でのField Surveyの例。自転車走行時の通信成功・応答なしの実測点を予測マップに重ね、選択地点での個別予測、実測RSSI、仮定に基づく予測との差を確認できます。差は次の調査の手掛かりであり、モデルの精度や損失の原因を確定するものではありません。背景地図：国土地理院。国土地理院の標高タイルを加工して作成。*

さらに詳しい地形・障害物の分析は、[DEM/DSMと回折計算の例](docs/environment-data.md#example-tatsuno-dsm-and-diffraction)を参照してください。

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

- 地形・P.2108・DSM上面回折・障害物推定による接続予測は実測校正前です。DSMは上面形状、P.2108は局周辺の代表的な環境補正です。障害物分類と損失は研究用仮説であり、特定の材質や反射・透過を含む完全な3D伝搬を確定しません。必要な標高データの欠損や曖昧さは不明として残し、分類できない障害物には明示した高さベースの仮定を用います。Clampは推定用の補正であり、元データの精度を保証しません。地域データの自動準備は到達範囲（4モデル比較を含む）が対象で、接続性・実測地点予測は直近の固定リビジョンを利用します。通信量・時間の評価もモデル上の結果であり、安定通信や配送を保証しません。
- AFPのE220-JP用Field Surveyファームウェアは試作です。実機での検証範囲は[検証記録](docs/validation.md)・[ファームウェア導入ガイド](firmware/README.md)を参照してください。動的経路、暗号化・認証、分散時刻同期、法規制の判定は未実装です。安全を要する通信に依存しないでください。
- 異なる無線方式間の直接通信は保証されません。実機構成と中継の前提は[実機実装の研究計画](docs/physical-implementation.md)へ。

## 技術資料

| 資料 | 内容 |
| --- | --- |
| [操作ガイド](docs/usage.md)・[通信網設計・最適化](docs/network-planning.md) | UI、CLI、モデルの前提、AIフレンドリーな入出力 |
| [地域環境プロファイル](docs/regional-environment.md)・[環境データキャッシュ](docs/managed-environment-cache.md)・[Clampと加工済みキャッシュ](docs/managed-clamp-cache.md) | 4種類のデータの自動準備、再利用、品質方針 |
| [環境データの登録](docs/environment-data.md)・[Environment Data Explorer](docs/environment-explorer.md) | 手動登録、高さの基準、サンプリング、追加の依存ライブラリ |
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
