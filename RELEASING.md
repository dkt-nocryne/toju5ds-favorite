# リリース手順

## Rust版（1.3以降）

1. `rust/Cargo.toml` の `version` を上げる（例: `"1.4.0"` → Exe名は `5ds_FAV_1.4.exe`）。
2. `rust/build-release.ps1` を実行（テスト → ビルド → `dist/5ds_FAV_<版>.exe` → `--self-test` → SHA-256表示）。
3. コミットしてpush。
4. `gh release create v1.4 dist/5ds_FAV_1.4.exe --title "1.4" --notes "変更点"`

深いフォルダーではリンカーがパス長制限で失敗するため、スクリプトはビルド出力を `%TEMP%` 配下に置きます。
以下の条件はPython版と共通です。1.2（Python版）からも同じ仕組みでRust版へ自動更新されます。

## Python版（1.2）

アプリは起動時に GitHub の最新リリース（`releases/latest`）を確認します。

1. `favorite_app/__init__.py` の `__version__` を上げる（例: `"1.3"`）。
2. テスト: `python -m unittest discover -s tests -v`
3. ビルド: `python -m PyInstaller --noconfirm --clean 5ds_FAV.spec` → `dist/5ds_FAV_1.3.exe`
4. コミットしてpush。
5. リリース作成（タグは `v` + バージョン、Exe名はそのまま）:
   `gh release create v1.3 dist/5ds_FAV_1.3.exe --title "1.3" --notes "変更点"`

更新を配信する条件:
- 下書き・プレリリースではないこと
- タグのバージョンが利用者のバージョンより新しいこと
- 添付ファイル名が `5ds_FAV_<タグのバージョン>.exe` と一致すること（`v1.3` → `5ds_FAV_1.3.exe`）
- GitHubがファイルに付与するSHA-256（`digest`）とダウンロード結果が一致すること

リリースノート（`--notes`）は更新確認画面に先頭600文字まで表示されます。
`favorite_app/updater.py` の `REPOSITORY` は公開リポジトリの `owner/name` と一致させてください。
