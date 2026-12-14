# Community discussion starters (drafts, not posted)

Use after the consolidated version has passed the release checks and is available
on the public default branch. This is an independent project; no endorsement or
affiliation is implied. Use only reviewed public examples, not private survey data.

## M5Stack日本語コミュニティ

**LoRa・ESP-NOWの届く範囲を、自分の地域で調べる — AFP Labの紹介**

山梨県北杜市明野で、地域の環境観測とデータ通信網を自分たちで構築する「明野データ実験フィールド」という活動をしています。

固定局をどこに置くとよいのか、LoRaとESP-NOW（LRを含む）をどう使い分けるのか、地形や建物・森林で電波の届き方がどのくらい変わるのか。こうした疑問から、無線通信網の設計・実測・検討を支援するオープンソースの実験ツール、AFP Labを開発しています。

Pythonとブラウザだけで、地図上に仮想の固定局を置き、国土地理院の標高データを使った到達範囲の予測を試せます。追加依存ライブラリを導入すると、P.2108の周辺環境補正や、DEM・DSMによる障害物推定も選べます。山梨県・兵庫県などの対応地域では、地域プロファイルを選ぶと到達範囲に必要な標高・建物・土地被覆データを準備し、取得済みデータを再利用できます。固定局一つから始められ、複数局の経路や通信量の検討、Field Surveyによる実測の重畳にも進めます。

M5Stack ATOM LiteやCardputer Advを使った実測も行いながら、予測と実際の通信の違いを調べています。予測はまだ実測による校正の途中で、通信可能性を保証するものではありません。AFPという独自方式の採用は前提としていません。

もし皆さんがセンサーの配置や無線中継を検討するときに困っていること、実際に電波が届く範囲を調べるときの工夫があれば、ぜひ教えてください。自分の地域で試してみた結果や、使いづらい点も歓迎します。

- GitHub（日本語README・導入手順）: https://github.com/akeno-data-field/afp-lab/blob/main/README.ja.md
- 明野データ実験フィールド: https://akeno-data-field.kenkoichiban.jp/

## M5Stack Community — English

**Exploring LoRa and ESP-NOW coverage in your own area — AFP Lab**

We are building a local environmental observation and wireless data network in Akeno, Yamanashi, Japan. AFP Lab is an open-source experimental tool for exploring where to place stations, which radio technologies to use, and how terrain or obstacles might affect wireless links.

Python and a browser are enough to start with a hypothetical station on a map and GSI terrain data in Japan. Optional dependencies enable P.2108 and registered DEM/DSM obstacle hypotheses. For supported regional profiles (such as Yamanashi and Hyogo), Planner prepares the applicable elevation, building and land-cover inputs for coverage and reuses cached data. You can start with one fixed station, then explore network paths, traffic, or overlay field survey measurements. We are experimenting with ATOM Lite and Cardputer Adv, but the tool does not require AFP or a particular radio protocol. Predictions are uncalibrated research estimates, not coverage guarantees.

What practical problems do you face when placing sensors or relays, or measuring actual coverage? Feedback on the workflow and reproducible field reports are welcome.

GitHub: https://github.com/akeno-data-field/afp-lab

Project: https://akeno-data-field.kenkoichiban.jp/
