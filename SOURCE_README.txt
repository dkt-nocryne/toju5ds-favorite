闘獣王5d's FAVツール1.2 ソース一式

実行環境: Windows / Python 3.10以上（今回のExeはPython 3.14.0 x64で作成）
ソースの実行に外部ライブラリのインストールは不要です。
ZIPを全て展開してから Favorite.bat または python main_gui.pyw で起動してください。

ビルド:
  python -m pip install -r requirements-build.txt
  python -m PyInstaller --noconfirm --clean 5ds_FAV.spec
完成ファイル: dist/5ds_FAV_<バージョン>.exe（favorite_app/__init__.py の __version__）
specは展開先のフォルダーに対応します。ビルド用ツール本体はZIPに含めていません。

テスト:
  python -m unittest discover -s tests -v

全Pythonソース、画像、アイコン、通知音、CSV、テストと参照用データ、ビルド設定を同梱しています。
README.md / VERIFIED.md は以前の版の説明も含むため、現在の仕様はREAD_ONLY_INTEGRATION.mdとソースを参照してください。

1.2の主な機能:
・読み取り専用の自動取得（検証済みゲームExe、通常4人プレイ）
・現在ステージの巡ごとの表示と赤枠
・次1巡目(仮)
・通常ローテーションによる次の8ステージ分の一覧
・モンスター選択による通知、緑のトグルスイッチ、テスト再生、専用WAV
・パスワード一覧とコピー

ゲーム本体やゲームソースは同梱していません。
