# AFP Field Survey firmware

For the separate Cardputer-Adv messaging experiment and receive-only SX1262 foundation, see [Mobile Messaging](MOBILE_MESSAGING.md). Survey sketches and E220 settings are unchanged. For the current Japan-specific SX1262 profile, comparison and verification limits, see [Radio Design for Operation in Japan](JP_RADIO_DESIGN.md).

> v0.4.1: original Graph/Status, optional Cap or external GNSS with auto baud, and explicit E220 enable/disable. See [Multi-Radio Survey](MULTI_RADIO.md).

> v0.4: external GPS and three radio modes. For the current fixed/mobile sketches see [Multi-Radio Survey](MULTI_RADIO.md). The material below describes the legacy v0.3 workflow and older examples.

固定局（ATOM Lite）と移動局（Cardputer-Adv）で、E220の往復通信とGNSS軌跡を記録する最初の実機向け実装です。ファームウェアの版は `field-survey-0.3.0-experimental` です。既定は2パケット方式（CardputerはCompact Status、Survey Liteは従来のCompact ACK）で、固定局は旧4パケット方式にも応答します。

**現在の状態：v0.2は2026-12-05にATOM Lite間のCompact ACK（屋外19/19成功、平均RTT 1.166秒）、Cardputerの無線通信・GNSS・microSD記録を確認。v0.3は起動状態応答・UTC維持・電源記録・LED負荷維持の実験版。ネイティブC++と模擬UART・SD・UIの確認済み、ESP32ビルドと実機検証は未実施。** 詳細は [First Field Walk 001](../docs/experiments/2026-12-05-first-field-walk.md)。 ソフトウェアの検証内容と限界は [validation](../docs/validation.md)、通信・データの正確な意味は [PROTOCOL.md](PROTOCOL.md) にまとめています。

## 構成

| 役割 | 機材 | スケッチ |
| --- | --- | --- |
| 固定局・AFP ID 1 | ATOM Lite + TailBat + Unit LoRaE220-920 JP | [fixed_node](fixed_node/fixed_node.ino) |
| 移動局・AFP ID 2 | Cardputer-Adv + Cap LoRa-1262のGNSS + 外付けE220 JP + microSD | [mobile_node](mobile_node/mobile_node.ino) |
| 初回設定の読み取り | 上記の各ホストと、それぞれに接続するE220 | [E220ReadConfig](examples/E220ReadConfig/E220ReadConfig.ino) |
| 小型移動測定器（AFP ID 2） | ATOM Lite + TailBat + E220 JP | [AtomSurveyLite](examples/AtomSurveyLite/AtomSurveyLite.ino) |
| Cardputer到着前の2局試験 | 2台目のATOM Lite + E220（移動局役） | [AtomLoopbackTest](examples/AtomLoopbackTest/AtomLoopbackTest.ino) |

CapのSX1262は使用しません。GNSSはUART、E220はGroveの別UART、microSDはSPIを使います。SX1262のCSをHIGHにしてからSDを初期化します。初代Cardputerを対象としたピン配置ではありません。

| 接続 | ホスト側のGPIO |
| --- | --- |
| ATOM Lite → E220 | RX 32（白）、TX 26（黄） |
| Cardputer-Adv → E220 | RX 1（白）、TX 2（黄） |
| Cardputer-Adv → Cap GNSS | RX 15、TX 13、115200 bps / 8N1 |
| Cardputer-Adv → microSD | CS 12、SCK 40、MISO 39、MOSI 14 |

ピンの根拠は [ATOM Lite](https://docs.m5stack.com/en/core/ATOM%20Lite)、[Cardputer-Adv](https://docs.m5stack.com/en/core/Cardputer-Adv)、[Cap LoRa-1262](https://docs.m5stack.com/en/cap/Cap_LoRa-1262)、[E220 JP](https://docs.m5stack.com/en/unit/Unit_LoRaE220-920) の公式資料です。GPIO定義は [AFPBoard.h](libraries/AFPBoard/src/AFPBoard.h) と [AFPCardputer.h](libraries/AFPCardputer/src/AFPCardputer.h) にあります。

## 1. ビルド環境

v0.1.0の5ターゲットは以下の組み合わせでコンパイルを確認しています。新しいv0.3およびSurvey Liteの全6ターゲットについては、同じ環境でVerifyしてください。Pythonと [Arduino CLI 1.6.0](https://github.com/arduino/arduino-cli/releases/tag/v1.6.0) を用意し、リポジトリのルートで実行します。既存のArduino CLI設定がある場合、`config init` は不要です。

```sh
arduino-cli config init
arduino-cli config add board_manager.additional_urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core update-index
arduino-cli core install esp32:esp32@3.3.7
arduino-cli lib install --no-deps M5GFX@0.3.1 M5Unified@0.3.1 M5Cardputer@1.1.1 TinyGPSPlus@1.0.3
python firmware/tools/compile.py
```

`compile.py` はリポジトリ内の共通ライブラリを自動的に指定します。Arduinoのユーザーライブラリへコピーする必要はありません。全6ターゲットを `firmware/build/` にビルドします。機材への書き込みは行いません。

| ターゲット名 | 用途 | ボード |
| --- | --- | --- |
| `fixed` | 固定局 | `esp32:esp32:m5stack_atom` |
| `atom-survey` | ATOMを使う移動局役の試験 | 同上 |
| `atom-survey-lite` | ATOMのボタン・内蔵フラッシュ記録 | 同上 |
| `config-atom` | ATOM上でのE220設定読み取り | 同上 |
| `mobile` | Cardputer移動局 | `esp32:esp32:m5stack_cardputer`、Flash 8 MB、`default_8MB`、PSRAM無効 |
| `config-cardputer` | Cardputer上でのE220設定読み取り | 同上 |

個別にビルドする例：`python firmware/tools/compile.py fixed mobile`。独自のCLI設定は `--cli` と `--config-file` で指定できます。

Arduino IDEを使う場合は、上記バージョンのボード・外部ライブラリを用意し、`firmware/libraries/` 内の5個のライブラリディレクトリをスケッチブックの `libraries/` へコピーして、対象の `.ino` を開きます。Cardputer側は上記の8 MBパーティション、USB CDC On Boot有効、Erase All Flash無効にします。

## Survey Lite（予備移動局）

ATOM Lite の正面ボタンで測定開始・停止。青 = 待機・保存済み、緑 = 測定、黄 = 停止処理中、紫 = 上限、赤 = エラー。LittleFS の `/survey-lite-compact.csv`（Compact）または `/survey-lite.csv`（Legacy）に追記し、使用中のファイルの全セッション合計256件で自動停止する。旧ファイルは新モードの書き込み・消去対象にならない。USBシリアル 115200 bps の `D` で現行モードのCSV出力、`L` で旧4パケットのCSV出力、`?` で状態、`R` / `S` で開始 / 停止、停止中の大文字 `C` で現行モードのCSVのみ消去。マウント失敗時のみ大文字 `F` で明示的に初期化（既存データを消去し得る）。初期化は自動で行わない。GPSがないので測定開始時刻は別途記録する。電源再投入後の読み出しは実機確認済みだが、突然の電源断や満杯での停止は実機未確認。CardputerとSurvey Liteを同じAFP ID 2で同時送信しない。

## 1a. Compact ACK方式と比較試験

`AFPBoard.h` の `kCompactSurvey` を `true`（既定）にすると、移動局は固定局のRSSIを含むAFP ACKだけで測定する（Survey Liteは `PING_COMPACT`、Cardputerは既定で `PING_STATUS`）。`false` なら従来のPING/ACK/PONG/ACK。固定局は要求タイプに応じて両方式を扱い、設定は不要。先に固定局だけを新しい `fixed_node` に更新し、旧Survey Liteで通信確認してから、移動局を新しいライブラリとスケッチでビルドする。旧固定局はCompact要求に空ACKを返すことがあるが、新移動局はそれをSUCCESSとしない。自動フォールバックはしない。比較の際は両モードの記録を混ぜない。Cardputerの `session.json` に `survey_mode` を記録する。無線設定、5秒TX guard、10秒測定間隔、15秒応答期限は変更しない。

## 1b. v0.3 電源と時刻の診断

- 固定局は従来のLegacy/Compactに加えて `PING_STATUS` に対応。Cardputerは `kMobileRequestStatus=true` が既定で、固定局もv0.3へ更新する。旧固定局との比較は `false` を指定して明示的に旧方式へ戻す。Survey Liteは変更不要。無線設定・送信間隔は変更しない。
- 固定局のシリアル `?` で起動ID、稼働秒数、負荷維持の設定を表示。30秒ごとにも表示する。`K` はRGB LEDを白色で2秒/10秒点灯する診断用負荷パルスを有効化、`O` は無効化。初期値OFF、変更のみNVSに保存し再起動後も維持。IP5303や外部モバイルバッテリーを直接制御する機能ではない。自動停止を回避できるかは実測が必要。追加RF送信は行わない。固定局のバッテリー電圧・電流はTailBatでは取得不可。
- Cardputerの残量・電圧は1秒周期で取得し `track.csv` と測定完了時の `survey.csv` に記録。充電状態・電流は取得不可。Status Viewに `BAT` (mV)、`FIX` (固定局稼働秒数、K=負荷維持有効)、衛星数を表示。
- RMC時刻をESP32の単調タイマーへ対応付け、GNSS受信停止後も最後の同期から最大24時間、推定UTCを維持する。`utc_source` は `gnss_anchored` / `holdover` / `unknown`、`utc_sync_age_ms` は最後の時刻アンカーの経過。座標は従来通り古い場合は欠損。起動後に一度も有効な時刻を得ていない間はUTC空欄。再同期でUTCは修正され得るため、順序は `elapsed_ms` を使う。
- 正常停止・CSVのflush/close成功後に `completion.json` を作成。存在しない、または有効なJSONでない場合は正常終了未確認。電源断と断定しない。過去のSD記録は上書きしない。
- CardputerのLCD回転を0へ修正（Adv + M5GFX 0.3.xの実機報告に基づく）。

## 2. 動作確認済みのE220設定を読み取る

今回のプログラムは、動作確認に使ったE220の周波数・出力・通信条件を引き継ぎます。最初に各ホストで読み取りスケッチを1回実行し、そのホストのESP32 NVSに設定のコピーを保存してください。E220への設定書き込みはありません。

読み取りと本番ファームウェアは **同じホスト、同じE220、同じパーティション設定** で使います。E220の設定や接続する個体を変えた場合は、読み取りからやり直します。ESP32の全消去でも保存したコピーは消えます。通常動作中に設定が変わっていないことを自動照合する仕組みはありません。

### DIPスイッチ

M5Stackの現行公式資料では、スイッチの **ONが論理0** です。基板表示を確認して操作してください。

| モード | M0 / スイッチ1 | M1 / スイッチ2 |
| --- | --- | --- |
| 設定読み取り | OFF / 1 | OFF / 1 |
| 通常送受信 | ON / 0 | ON / 0 |

根拠：[Unit LoRaE220-920 — Working Modes](https://docs.m5stack.com/en/unit/Unit_LoRaE220-920)。設定モードのUARTは9600 bps / 8N1です。

### 読み取り操作

1. `arduino-cli board list` でUSBポート名を確認します。以下の `YOUR_ATOM_PORT` / `YOUR_CARDPUTER_PORT` は実際のポート名（例：`COM3`、`/dev/ttyUSB0`、`/dev/cu.usbmodem...`）に置き換えます。
2. 対象ホストへ読み取りスケッチを書き込みます。
3. E220を設定モードにして、USBシリアルモニターを115200 bpsで開きます。
4. モードが安定してから `R` を送ります。読み取りコマンドは `C1 00 08` のみです。
5. `SAVED` と設定の表示を確認し、E220を通常送受信モードへ戻します。
6. 本番の局用ファームウェアを書き込みます。**Erase All Flashは使いません。**

```sh
arduino-cli upload --fqbn esp32:esp32:m5stack_atom --port YOUR_ATOM_PORT --input-dir firmware/build/config-atom firmware/examples/E220ReadConfig
arduino-cli monitor --port YOUR_ATOM_PORT --config baudrate=115200
```

Cardputer側も同じ操作です。

```sh
arduino-cli upload --fqbn esp32:esp32:m5stack_cardputer:FlashSize=8M,PartitionScheme=default_8MB,PSRAM=disabled --port YOUR_CARDPUTER_PORT --input-dir firmware/build/config-cardputer firmware/examples/E220ReadConfig
arduino-cli monitor --port YOUR_CARDPUTER_PORT --config baudrate=115200
```

書き込み前にはシリアルモニターを閉じます。読み取りエラーなら、電源・配線・DIPを確認し、リセットしてから再実行します。設定モードでないまま `R` を送らないでください。

`Packet RSSI: disabled` の場合、通信試験はできますがRSSI欄は空欄になります。RSSI付き測定を行うには、これまで使用した設定方法で両局のパケットRSSI出力を有効にして、再度読み取ります。鍵レジスターは読み出せないため、鍵の一致はこのスケッチでは確認できません。

透過モードでは、通常は両E220の物理アドレスとチャネルを合わせます。固定送信モードでは、この実装は物理宛先 `FFFF` と読み取ったチャネルで送信します。AFPの論理ID 1 / 2はこれらと別です。詳しくは [無線境界](PROTOCOL.md#radio-boundary) を参照してください。

## 3. 固定局・移動局を書き込む

```sh
arduino-cli upload --fqbn esp32:esp32:m5stack_atom --port YOUR_ATOM_PORT --input-dir firmware/build/fixed firmware/fixed_node
arduino-cli upload --fqbn esp32:esp32:m5stack_cardputer:FlashSize=8M,PartitionScheme=default_8MB,PSRAM=disabled --port YOUR_CARDPUTER_PORT --input-dir firmware/build/mobile firmware/mobile_node
```

固定局は電源投入後に自動で待ち受けます。移動局は、microSDと保存済みE220設定を確認してから `ENTER` で記録を始めます。GNSS未測位でも通信試験を始められます。座標は測位できるまで空欄です。

Cardputerが書き込みモードに入らない場合は、[公式のDownload Mode手順](https://docs.m5stack.com/en/core/Cardputer-Adv)を使います。ボード・ポートの選択を確認し、全消去で解決しようとする前に保存済み設定への影響を確認してください。

## 4. 出発前の机上テスト

1. 固定局を起動し、シリアル出力に `TFN-01 READY` が出ることを確認します。`E220 CONFIG REQUIRED` なら設定読み取りへ戻ります。
2. CardputerにmicroSDを挿入して起動し、`ENTER` で開始します。`REC` が表示され、複数回の `SUCCESS`、上下のRSSI、RTTを確認します。`RF` は設定コピーがあるという意味で、通信成立の証明ではありません。
3. `TAB` でGraph / Statusを切り替え、`M` でマーカーを1回入れます。
4. 固定局の電源を一時的に切り、`TIMEOUT` とリンク喪失を確認します。再投入して成功・復帰を確認します。最初のUNKNOWNからの遷移では通知音を鳴らしません。
5. 屋外でGNSSの測位を確認します。古い測位は2.5秒で無効になります。
6. USBを抜いた状態で、各局・E220・GNSS・SD記録が継続することを確認します。電池持続時間は実測していません。
7. `ENTER` を2回押して停止し、`SAVED` を待ちます。処理中の測定を完了し、旧方式では最後のACKのホスト送信待機も終えてからファイルを閉じるため、停止には数秒〜20秒程度かかることがあります。`FINISHING / SAVING` 中は電源を切らずに待ちます。
8. SDをPCで読み、4基本ファイル・正常終了マーカーと記録マーカー、欠損値、軌跡が保存されたことを確認します。その後、新しいセッションを開始して走行します。

2台目のATOMがある場合は、Cardputerの代わりに `atom-survey` を書き込むと、GNSS・SDを使わない2局の往復試験ができます。`AtomLoopbackTest` は2台の無線を使う名前付きサンプルで、UARTの電気的ループバックではありません。シリアルの `S` で停止、`R` で新しいセッションを開始します。

## 5. 操作と画面

| キー | 動作 |
| --- | --- |
| `ENTER` | 待機中：新しい記録を開始 |
| `ENTER` → 4秒以内にもう一度 `ENTER` | 記録中：停止を確定 |
| `DEL` | 停止確認を取り消す（4秒経過でも取り消し） |
| `TAB` | Graph / Status切り替え |
| `M` | 位置・時刻付きマーカーを記録 |
| `S` | 通知音ON / OFF |
| `SPACE` | バックライトON / OFF。測定・記録は継続 |

Graphは直近5分のUP / DOWN RSSIと結果を表示します。UPは固定局が受信したPING、DOWNは移動局が受信した測定応答（旧方式ではPONG、新方式ではRSSI付きACK）です。RSSIは緑 / 青、結果の帯は成功が緑、応答タイムアウトが赤、ローカル送信エラーが黄です。欠測値を線で補間しません。表示範囲は−130〜−50 dBmで、範囲外の値は画面端に丸めますが、CSVには元の値を保存します。

Statusは最新の上下RSSI、往復成功率、RTT、件数、高度などを表示します。未取得・期限切れの値は `--` です。`~` 付きの電池残量は推定値です。画面表示は英数字です。

要求する測定間隔は10秒、応答期限は15秒です。同時に進行する測定は1件で、遅れた回を一気に送ることはありません。各局で5秒＋UART送信時間の間隔を置いています。2パケット方式では固定局の2回目の送信と移動局の最終ACKを省略します。比較のためTX guardは据え置きです。これらは初回机上試験のための暫定値で、RFの実測結果に応じて調整します。

## 6. 記録データ

microSDの `/survey/<session-idの8桁hex>-<衝突回避番号>/` に保存します。GNSSの時刻が取れなくてもディレクトリを作成でき、同名の既存記録を上書きしません。

| ファイル | 内容 |
| --- | --- |
| `survey.csv` | 完了した各測定。位置、上下RSSI、RTT、結果、ACK観測など |
| `track.csv` | 通信結果と独立した1 HzのGNSSスナップショット |
| `events.csv` | 開始・停止、マーカー、リンク変化、AFPイベント、保存できた場合のSDエラー |
| `session.json` | ソフトウェア版、測定条件、設定読み取り値、各指標の意味 |
| `completion.json` | 正常停止後にのみ作成する完了マーカー |

列定義、時刻・位置の対応、欠損と成功率の定義は [保存契約](PROTOCOL.md#observation-and-storage) を参照してください。書き込み失敗時は `REC` を解除し、画面とシリアルへエラーを出して新規測定を停止します。flushは約1秒ごとですが、突然の電源断によるデータ消失を防ぎ切る保証はありません。

記録した位置情報はSDに残ります。実測ログをリポジトリへ入れる場合は公開範囲を確認してください。ローカル作業用の `firmware/local/` はGitの追跡対象から除外しています。

## 開発・検証

共通ライブラリの責務は [PROTOCOL.md](PROTOCOL.md#implementation-boundaries) にあります。Python側のシミュレーションは変更していません。

```sh
python firmware/tests/run_native.py --tinygps-source /path/to/Arduino/libraries/TinyGPSPlus/src
python firmware/tools/compile.py
python -m unittest -v
python -m afp_lab.lab --out experiments/regression
```

最初のコマンドは `g++` が必要です。TinyGPSPlusには実際の1.0.3ソースを指定します。指定しなければ既存TinyGPSPlus依存の移動局サービステストのみ省略されます。メッセージングのGNSS・SD・UIテストは実行されます。SDと表示・キー入力はホスト上では模擬IOです。任意で `--sanitize` を付けてASan / UBSanを使えます。

[firmware.yml](../.github/workflows/firmware.yml) も同じバージョンの依存関係でホストテストと全5ターゲットのコンパイルを行います。実機での測定結果は、ソフトウェアテストの結果と区別して記録します。

**M01 Mobile Messaging:** the separate experimental Cardputer-Adv + Cap LoRa-1262
sketch uses real GNSS or explicitly selected simulated positions and three
standalone views (position, message, settings). Rev.4 provides automatic position sharing (15 s target) enabled after successful ID selection/arm, north-up trails with immediate hysteretic inward zoom, audible message notices, a 50-on keyboard, explicit retry and wait progress. Rev.5 updates the shared SX1262 nominal TX setting to +5 dBm without changing other guards. It requires microSD
for transmit and logs private diagnostic data. See
[MOBILE_MESSAGING.md](MOBILE_MESSAGING.md#implementations-002006--standalone-messaging-and-real-gnss).
