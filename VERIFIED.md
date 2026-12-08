# 検証結果

2026年10月28日作成。Windows 11・64bit、Python 3.14.0で検証しました。

- 自動テスト13件: すべて成功しました。
- 左右16種族×31ステージの7,936通り: 元GUI版と元CUI版の両方と一致しました。計15,872回の比較です。
- 種族名の比較にはREADME記載の対応付けを適用しています。
- CSV2件とPNG58枚: 元のファイルとのSHA-256一致を確認しました。
- モンスター57種類の画像読み込みと、空欄用画像の読み込みを確認しました。
- 実際のTkinterウィジェットで、種族変更、3体・4体表示、11・21・31ステージ、前後移動の境界を確認しました。
- 不正入力、UTF-8/Shift-JISのCSV読み込み、画像不足時の名前表示を確認しました。
- 異なる作業ディレクトリからCUIを起動できました。
- 配布用EXEを別の作業ディレクトリから --self-test で起動し、終了コード0を確認しました。内蔵画像・CSVの読み込みと128通りの画面更新が成功しました。

ゲーム本体の実際の出現結果や、ほかのWindows環境との照合はしていません。元プログラムの判定との互換性を検証したものです。

## モダンUIへの変更

404×220を維持し、選択欄・ポップアップ一覧・矢印ボタンを独自のフラットな部品に変更しました。
新しいUIはソースで検証済みです。表示中の画面で選択リスト、Escape、画像の表示範囲も確認しました。
このUI変更後のEXEはまだ生成していません。

## Hidden-password list

Source UI: 404x256. Twelve rows show password, monster, and recipe. Clicking any row copies only its password. Reopening reuses the existing window. Escape closes it. All 16 tests passed, including all-row click/copy integration and clipboard failure handling. This revision has not been compiled.
