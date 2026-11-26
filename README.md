# CustomEmotesMod-Emu

**[iOS MCPE (v1.26.62) Emulator](https://github.com/ShuperDark/ios-mcpe-latestversion-emulator)** 用の Mod です。VRChat 用のエモート（Unity の Humanoid アニメーション）を
マイクラ統合版のエモートに変換して追加します。追加したエモートは、**B キーで開くゲーム本来のエモートホイール**から再生できます。

収録エモート：

| エモート | 元データ | 最初に装備されるスロット |
|---|---|---|
| INMU KING（27.8 秒・音声付き） | `INMU KING Emote_VRCFury.unitypackage`（TANPAN Works） | 「手を振る」のスロット |

## 使い方

1. [Releases](https://github.com/ShuperDark/CustomEmotesMod-Emu/releases) から `CustomEmotesMod.dylib` をダウンロードし、
   エミュレータの Mod フォルダ（`%LOCALAPPDATA%\iOS-MCPE-1.26.62\mods\`）に入れます（自分でビルドした場合は自動で入ります）。
   エミュレータは `emu_bundle_write` などに対応した最新版（2026/11/26 以降のもの）を使ってください
2. エミュレータを起動してワールドに入り、**B キー**（スマホではエモートボタン）でエモートホイールを開きます
3. 「手を振る」があったスロットに **INMU KING** が入っています（Mod を初めて入れたときに一度だけ装備します）。クリック（または数字キー）で再生します
   - 三人称視点（F5）で見えます。歩く・ジャンプすると止まります（ゲームのエモートと同じ）
   - 再生中は音楽が流れ、エモートが止まると音も止まります
   - チャットに「〇〇 が INMU KING をしています。」と出ます
4. 付け外しはゲームの着せ替え画面でできます：エモートホイールの「**Change Emotes**」→「**OWNED EMOTES**」の先頭に INMU KING が出るので、
   ほかのエモートと同じように選んで「Equip」→ スロットを選ぶと装備、別のエモートをそのスロットに装備すると外れます

## しくみ

| 段階 | 内容 |
|---|---|
| 変換（ビルド時） | `tools/convert_emote.py`：Unity の `.anim`（Humanoid のマッスル値）を読み、Unity 既定のマッスル範囲で体の各関節を動かし（順運動学）、マイクラのボーン（root / waist / head / 両腕 / 両脚）の回転に直します。腕はひじが無いので「肩→ひじと手首の間」、脚は「股関節→足首」の向きにします。体の移動・回転（RootT / RootQ）は root の位置と回転に。20fps でサンプルし、直線で再現できるキーは省きます |
| サムネイル | `tools/thumbnail.py`：変換したポーズ（`thumbnail_time` 秒の時点）を、ゲームのエモートと同じ灰色の人形で描きます |
| エモートの形式 | ゲームの組み込みエモート（手を振る・拍手など）と同じ「persona_emote」の piece（アニメーション・名前・チャットメッセージ・サムネイル）。`tools/build_pack.py` が作ります |
| ゲームへの追加 | Mod が起動時に、piece をゲームの persona パック（`<アプリ>/data/resource_packs/persona`）に追加します（エミュレータの `emu_bundle_write`。その回の起動だけ有効で、アプリ本体のファイルは変更しません）。サムネイルと名前はリソースパック `CustomEmotes`（グローバルパックとして自動で有効化）に入れます |
| 許可リスト | ゲームは「既定の piece の一覧」（組み込みの服や4つのエモート）と購入済みの piece 以外を含む外見を無効にします（Steve に戻り、ホイールが空になる）。Mod はゲームの初期化後にこの一覧へエモートの piece を追加します |
| 着せ替え画面 | 「OWNED EMOTES」は、ストアのサーバーから届くレイアウト（`layout/pages/DressingRoom_Emotes`。所持しているエモートのデータが並ぶ JSON）で作られます。Mod はこれが届いたときに INMU KING の項目を先頭に足し（エミュレータの `emu_http_add_body_filter`）、その項目のサムネイルの URL には Mod が画像を返します（`emu_http_add_local_response`） |
| 最初の装備 | 初めて入れたときだけ、プロフィールの「手を振る」のスロットに装備します（下記）。以後の付け外しは着せ替え画面で |
| めり込み防止 | Minecraft の人形は脚に比べて胴と頭が長いため、逆立ちや寝そべりのポーズでは頭が地面に埋まります。フレームごとに人形全体の一番低い点を計算し、地面より下なら体ごと持ち上げます（ポーズは変えません） |
| 音 | `LocalPlayer::playEmote` をフックし、このエモートが選ばれたら音を再生、エモートが終わったら（プレイヤーのエモート中フラグが消えたら）止めます |

### プロフィールの書き換えについて（重要）

- Mod は初めて起動したときだけ、`%LOCALAPPDATA%\iOS-MCPE-1.26.62\home\Documents\games\com.mojang\ud*.dat`（ペルソナの外見）の中の
  「手を振る」（`4c8ae710-…/de`）を INMU KING の ID に置き換えます。書き換え前のファイルは
  `%LOCALAPPDATA%\iOS-MCPE-1.26.62\home\CustomEmotes\backup\` に保存します（済んだエモートは `home\CustomEmotes\equipped` に記録）
- ペルソナの外見は Xbox のクラウドに同期されます（着せ替え画面で装備を変えたときも同じ）。INMU KING を装備したまま同期されると、
  **この Mod が無い端末（実機など）ではそのスロットが無効になる**おそれがあります
- **Mod を外す前に**、着せ替え画面で INMU KING のスロットに別のエモートを装備してください（クラウドにもその状態が保存されます）
- **オフライン（`EMU_OFFLINE=1` やネット未接続）でエモートホイールや着せ替え画面を開かないでください。** オフラインでは組み込みエモートの
  情報（カタログ）が取れないため、ゲームがそれらを装備から外して保存し、それがクラウドにも同期されます（Mod とは関係なく起こります。
  起きたときは着せ替え画面で付け直してください）

### 他のプレイヤーからの見え方

エモートは通常のエモートとしてサーバーに送られますが、この Mod を入れていないプレイヤーには piece が無いため表示されません。

## エモートを追加する

`emotes\emotes.json` に追記し、ビルドし直します。

```json
{
  "id": "my_emote",                                   // 英数字（ファイル名などに使う）
  "piece_id": "xxxxxxxx-xxxx-4xxx-xxxx-xxxxxxxxxxxx", // 自分で作った UUID（一度決めたら変えない）
  "name_ja": "日本語の名前", "name_en": "English name",
  "anim": "MyEmote/MyEmote.anim",                     // Unity の Humanoid アニメーション（テキスト形式の .anim）
  "sound": "MyEmote/MyEmote.ogg",                     // 省略可（.ogg / .mp3 / .wav）
  "thumbnail_time": 0.5,                              // サムネイルにする時刻（秒）
  "replaces": "clap"                                  // 装備するスロット：wave / clap / point / follow_me（重複不可）
}
```

`.unitypackage` は tar.gz なので、展開すると各ファイルが `<GUID>\asset`（中身）と `<GUID>\pathname`（元のパス）で入っています。

## ビルド（Visual Studio）

1. Visual Studio の「ローカル フォルダーを開く」でこのフォルダを開きます
2. 構成「CustomEmotesMod (arm64 dylib, Release)」を選んで「すべてビルド」（またはコマンドラインで `build.bat`）
3. できた `CustomEmotesMod.dylib` は自動で `%LOCALAPPDATA%\iOS-MCPE-1.26.62\mods\` にコピーされます

必要なもの：Python 3（`py`）、`py -m pip install ziglang`、Pillow（`py -m pip install pillow`。サムネイルの描画）。
エミュレータは `emu_bundle_write` と `emu_http_add_body_filter` / `emu_http_add_local_response` に対応した版
（このリポジトリと同時に更新したもの。ゲスト用ライブラリの Foundation も含めてビルドし直したもの）が必要です。

## ファイル

| ファイル | 内容 |
|---|---|
| `src/emotes.cpp` | 本体（ファイルの追加、許可リスト、着せ替え画面、プロフィール、音） |
| `src/core.cpp` | ゲームのイメージ・RTTI・vtable フック（ShupaClient から流用） |
| `tools/unityanim.py` | Unity の `.anim` のカーブの読み込みと評価 |
| `tools/convert_emote.py` | Humanoid → マイクラのボーンへの変換 |
| `tools/thumbnail.py` | サムネイルの描画 |
| `tools/build_pack.py` | piece・リソースパック・音を C++ のソース（ビルドフォルダの `generated/emote_data.cpp`）にする |
| `emotes/` | エモートの一覧と元データ |

## 対応バージョン

Minecraft 1.26.62（iOS）専用です（ゲーム内の関数・データのアドレスを使っています）。
