# 闘獣王5d's FAVツール

Windows用フリーゲーム「闘獣王5D's」のFavoriteカード出現順を予測する非公式ツールです。
ゲーム本体・ゲームのソースは含みません。

## ダウンロード

[Releases](../../releases/latest) から `5ds_FAV_<バージョン>.exe` をダウンロードして起動します。
単体で動作し、Pythonのインストールは不要です。

起動時に新しいバージョンがあると確認画面が表示されます。「はい」を選ぶと、新しいExeを同じフォルダーへダウンロードし、
SHA-256を確認してから再起動し、古いExeを削除します。ショートカットを作成している場合は、新しいExeへ作り直してください。
更新確認で送信するのはGitHubのリリース情報の取得要求だけです。

## 主な機能

- 左右Fとステージ（1～30）による手動予測。STAGE 1は4巡、以降は3巡
- 次のステージから8ステージ分の通常ローテーション一覧（STAGE 30まで）
- 自動取得：起動中のゲームのメモリを**読み取り専用**で参照し、実際の取得順と共有カウンターから予測
  - 対応：検証済みゲームExe（SHA-256一致）、通常の4人プレイ
  - 書き込み・DLL注入・ゲームファイルの変更は行いません
- 希望モンスターが自分の手番で出る時の通知音（同梱WAV）
- 隠しパスワード一覧（クリックでパスワードのみコピー）

詳しい仕様と確認状況は [READ_ONLY_INTEGRATION.md](READ_ONLY_INTEGRATION.md) を参照してください。

## Rust版（1.3以降）

`rust/` にRust版があります（判定・読み取り・通知・更新はPython版と同じ機能、GUIはegui）。
手動予測はPython版の全組み合わせと一致することをテストで確認しています。

```
cd rust
cargo test
cargo run --release
cargo run --release --bin fav-cli -- --left スライム --right 死者 --stage 11
./build-release.ps1
```

依存ライブラリの選定は [docs/adr/0001-rust-migration.md](docs/adr/0001-rust-migration.md) を参照してください。

## ソースから起動・テスト・ビルド（Python版 1.2）

Python 3.10以上（Tkinter付き）。実行に外部ライブラリは不要です。リポジトリのルートで実行します。

```
python main_gui.pyw
python main_cui.py --left スライム --right 死者 --stage 11
python -m unittest discover -s tests -v
python -m pip install -r requirements-build.txt
python -m PyInstaller --noconfirm --clean 5ds_FAV.spec
```

Exe名は `favorite_app/__init__.py` の `__version__` から `dist/5ds_FAV_<バージョン>.exe` になります。
リリース手順は [RELEASING.md](RELEASING.md) を参照してください。
