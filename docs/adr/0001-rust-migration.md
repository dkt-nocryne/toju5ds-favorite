# ADR 0001: Rustへの移行と依存ライブラリ

- 状態: 採用
- 日付: 2026-12-09

## 背景

Python + PyInstaller版（1.2）は単体Exeが約12MBで、起動ごとに一時フォルダーへ展開する。
機能を変えずにRustへ移行する。GUIの見た目・色・ウィンドウサイズは機能を満たせば自由（ユーザー判断）。

## 決定

`rust/` にRust版を置き、Python版と同じ機能を持たせる。判定ロジックは `core` に一元化し、
GUI・CUIは表示だけを担う（Python版と同じ方針）。画面状態は `model` に置き、egui非依存でテストする。

| ライブラリ | 用途 | 理由 |
|---|---|---|
| eframe / egui（glow描画・clipboardのみ） | GUI | 純Rust・単体Exe。日本語はWindowsの游ゴシック等を実行時に読み込む |
| image (pngのみ) | カード画像の読み込み | 同梱PNGの展開 |
| windows-sys | プロセス読み取り・通知音 | Win32 APIの薄い宣言のみ。読み取り権限は0x410だけ使う |
| sha2 | ゲームExe照合・更新ファイル照合 | SHA-256 |
| encoding_rs | 既存CSV（Shift_JIS）の読み込み | 既存データを無変更で使う |
| ureq / serde_json | 更新確認（GitHub Releases API） | 同期HTTP（rustls）とJSON |
| winresource（ビルド時のみ） | Exeアイコン | 既存 app.ico を埋め込む |

画像・CSV・WAVは `rust/assets/` に置き、ビルド時に埋め込む（Python版の削除時に `favorite_app/` から移動。中身は同一）。

## 互換性

- リリース形式は変えない（タグ `v<版>`、添付 `5ds_FAV_<版>.exe`、GitHubのSHA-256で照合）。
  これにより1.2（Python版）の自動更新からRust版へ移行できる。
- 手動予測はPython版の全組み合わせ（30ステージ×16×16）と一致することをテストで確認する。
- メモリの読み取り構造は検証済みプロフィールをそのまま移植する。Rust版での実機確認はユーザーが行う。
