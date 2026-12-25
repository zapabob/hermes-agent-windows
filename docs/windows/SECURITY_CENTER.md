# Hermes v1.0.0 のセキュリティセンター（Windows）

左側の **セキュリティセンター** から、スキャナー、定義更新、常駐監視、最近の検知記録、隔離項目を確認できます。設定と記録はプロファイルごとに分かれています。画面を開いたままにすると、状態を約1分ごとに再取得します。

## 起動と確認

更新前のデスクトップが起動中なら、作業を保存して通知領域の Hermes から終了し、通常のショートカットで開き直します。このソースツリーから起動する場合は PowerShell で次を実行します。

```powershell
.\scripts\windows\start-hermes-desktop.ps1
```

PowerShell から、現在のプロファイルの状態とプラグインを確認できます。複数のインストール先がある場合は、デスクトップと同じインストール先の `hermes.exe` を指定してください。

```powershell
$hermes = (Get-Command hermes.exe -CommandType Application | Select-Object -First 1).Source
& $hermes security status --json
& $hermes security feeds --json
& $hermes security watch status --json
& $hermes plugins list
```

`enabled` は監視する設定、`running` は監視プロセスの実際の稼働を表します。スキャナーが利用できない、定義の更新に失敗した、監視が起動できなかった場合はそれぞれの状態を確認してください。設定済みでも、停止中の機能は働きません。

## 検査エンジン

ClamAV の `clamscan`、`freshclam`、`sigtool` が利用できる環境が必要です。YARA は `hermes pm install --extra security-yara` で追加できます。Windows の Python 3.14 でソースからビルドする場合は Visual Studio の C++ ビルド環境が必要です。別のインストール先では利用中のエンジンを画面で確認してください。

## 定義を新しく保つ

- Windows のデスクトップ用バックエンドと常駐監視プロセスは、起動時とその後15分ごとに更新の要否を確認します。常駐監視が動いていればデスクトップを閉じても確認が続きます。PC が停止中の分は次回起動後に確認します。
- 通常は前回の更新成功から6時間後に更新します。失敗した場合は1時間以上空けて再試行します。二重実行を避けるため同じプロファイルの処理をロックします。新しい定義を検証できない場合は前回の ClamAV 定義を残します。
- [FreshClam](https://docs.clamav.net/manual/Usage/SignatureManagement.html) で ClamAV の定義を取得します。YARA はこのソースツリーに同梱されたルールを同期します。
- Windows x64 で `security.malware.auto_update_tools` を `true` にすると、定義の自動更新が有効な間、起動時と以後1時間ごとにスキャナー本体も確認します。対象はこのリリースでハッシュを固定した ClamAV と YARA です。手動更新は画面右下の「セキュリティセンター」から実行できます。
- 手動更新は画面の更新操作、または `& $hermes security update --json` で実行できます。更新後は ClamAV と YARA の両方の状態を確認してください。

現在のプロファイルの `config.yaml` で変更できます。既存の `security` 節へ必要な項目だけを追加してください。

```yaml
security:
  malware:
    enabled: true
    auto_update_enabled: true
    auto_update_interval_hours: 6
    update_timeout: 300
    watch_interval: 30
```

タイムアウトと監視間隔の単位は秒です。自動更新のみを停止する場合は `auto_update_enabled: false` を指定します。監視の起動と停止は専用の操作で行います。

## ファイルの確認と隔離

```powershell
& $hermes security watch enable --json
& $hermes security scan --quick --no-quarantine --json
& $hermes security quarantine list --json
& $hermes security watch disable --json
```

上のコマンドはそれぞれ独立した操作です。最後のコマンドは監視を停止する場合だけ使います。常駐監視は起動時に基準を作り、以降、ダウンロード、デスクトップ、一時フォルダー、スタートアップ、プロファイルの plugins と skills などを上限付きで巡回します。既存ファイルの検査には手動スキャンを使ってください。

ダウンロードフォルダーが Windows のジャンクションの場合、リンクの追跡は既定で停止します。移動先が確認できる場合は、プロファイルの `security.malware.downloads_path` に移動先の絶対パスを指定し、監視を再起動します。実際の転送先が指定と一致し、保存先の経路に別のリンクがない場合だけ、そのディレクトリを検査します。別の場所へリンクが変更されると通常のリンク拒否に戻ります。

自動隔離は `security.malware.auto_quarantine` で設定し、既定は有効です。報告だけが必要な手動スキャンでは `--no-quarantine` を指定します。隔離したファイルを復元または削除する前に、元の場所と検知理由を確認してください。監視とスキャンには対象数やファイルサイズなどの上限があります。Windows のリアルタイム保護も有効にしておいてください。

## AI エージェントの確認

`agent-safety` はプロファイルにインストールするローカル拡張です。新しく起動した Hermes が読み込みます。処理中のゲートウェイへの反映は作業終了後に次を実行し、新しい会話で確認してください。

```powershell
& $hermes gateway restart --detach
```

- 外部入力やツール結果に、制約の無視と機密情報の開示を同時に求めるパターンがあれば、入力を停止するか結果を保留します。
- 対応するファイル操作で秘密鍵や認証情報にアクセスする場合、または動作設定やプラグインに書き込む場合は承認を求めます。対応する送信ツールで機密ファイルの直接添付を検出すると停止します。
- この拡張の検知記録は `security/alerts` に最大40枠で保存します。記録する内容は時刻、検知元、判断、ルール名です。入力本文、ツール引数、認証情報は検知記録に保存しません。通常の会話履歴とファイル検査履歴には別の保存設定が適用されます。

対象はフックを通る処理と既知のパターンです。任意のシェル操作や別プロセスの通信をすべて監視する機能はありません。機密情報を扱う承認では対象と送信先も確認してください。[OWASP のプロンプトインジェクション対策](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html) も参照できます。
