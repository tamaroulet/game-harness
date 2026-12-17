# 08. `tests/` ディレクトリ詳細一覧（単体テスト・共通補助・フィクスチャ）

- **対象コミット／時点**: 2026-12-16（検証完了・アーカイブ時点）。
- **対象範囲**: `tests/` 配下の全 34 ファイル（テスト共通補助 1 件、テスト用サンプルデータ［フィクスチャ］3 件、単体テストモジュール 30 件）。
- **検証済みの事実**: `python -m unittest discover -s tests` による全 338 件のテスト実行（Windows および Linux CI の双方で合格。OS 固有機能テストは非対象 OS 上で自動スキップ）。
- **アーカイブ対応**: `docs/reference/` への文書整理に伴い、`test_premises.py`・`test_research_*.py` の参照パスのみ追従済み（検証ロジック無改変）。なお、11 月末の試作ブランチ（`game-harness#400`）のテスト 5 件は本編不採用により未統合のまま終了しています。

---

## 1. なぜテスト群をオフライン・モック中心で保護しているのか

ハーネス自身のプログラムが壊れていると、ベンチマーク実験で失敗した原因が AI の誤りなのかハーネスのバグなのか判別できなくなります。一方で、単体テストのたびに Docker コンテナや有料 AI を呼び出していては利用枠と時間が尽きてしまいます。そこで `tests/` 配下は次の 2 つの設計方針で統一されています。

1. **Docker・外部通信・AI 呼び出しを一切使わない数十秒テスト**: 外部コマンドやコンテナ実行はモック／スタブ（本番の代わりに決まった応答を返す模擬部品）へ置き換えつつ、状態遷移、パーサー、境界条件、設定契約、終了コード規約、UTF-8 強制をローカルと GitHub Actions（Windows / Linux）の双方で毎回全件検証します。
2. **高リスク変更パス区分による保護**: 既存のテストを削除したり合格条件を緩めたりすると品質確認が機能しなくなるため、`tests/` 全体が [`config/risk_tiers.json`](../../../config/risk_tiers.json) の高リスク変更パス区分（`tier2`）に指定され、変更時は管理者の承認が必須となっています。

---

## 2. テスト共通補助・フィクスチャ（4 ファイル）

| ファイルパス | サイズ | 役割 |
| :--- | :---: | :--- |
| [`tests/quiet.py`](../../../tests/quiet.py) | 1,509 B | テスト実行時の標準出力・標準エラー出力を一旦バッファに溜め、失敗時のみ表示して成功時は出力を抑える補助クラス `quiet.Quiet` を提供します。 |
| [`tests/fixtures/claude_quota_429.stderr.txt`](../../../tests/fixtures/claude_quota_429.stderr.txt) | 84 B | `claude` CLI で利用枠超過（HTTP 429 相当）が起きた際の実測標準エラー出力サンプル（`test_agent_cli.py` が参照）。 |
| [`tests/fixtures/claude_quota_429.stdout.json`](../../../tests/fixtures/claude_quota_429.stdout.json) | 1,179 B | `claude` CLI で利用枠超過（HTTP 429 相当）が起きた際の実測 JSON 標準出力サンプル（`test_agent_cli.py` が参照）。 |
| [`tests/fixtures/scb_env_docker-python3.12-uv.yaml`](../../../tests/fixtures/scb_env_docker-python3.12-uv.yaml) | 623 B | SlopCodeBench の標準環境設定サンプル（`environment.include_os_env` 注入テスト用。`test_scb_run.py` が参照）。 |

---

## 3. 単体テストモジュール一覧（全 30 ファイル）

### 3-1. 制御核・現行ベンチマーク実行系・契約検証（5 ファイル）

| ファイルパス | サイズ | 検証対象モジュール・内容 |
| :--- | :---: | :--- |
| [`tests/test_core.py`](../../../tests/test_core.py) | 27,968 B | [`harness/core.py`](../../../harness/core.py): 3 値合否判定（`pass` / `fail` / `infra`）、`infra` 時再試行、第 2 関門の初回凍結と再試行時再生成抑止、安全停止判定（`StopWatch` 4 条件）、`Chain` の `continue` / `handoff` / `fresh`、`confirm` による非退行検査積み上げ、`supersedes` による仕様の取り消し・変更、`protect`、ロールバック、`halt_on_stop` と `resume`（`discard` / `fix_and_resume` / `change_spec`）を網羅検証します。 |
| [`tests/test_ms_run.py`](../../../tests/test_ms_run.py) | 17,422 B | [`harness/ms_run.py`](../../../harness/ms_run.py) および [`harness/ms_adapter.py`](../../../harness/ms_adapter.py): 設定・開発用限定ガード、比較条件検証、`task.toml` 読み込み、メモリ上限切り詰め、トークン・時間上限、`pyflakes`・`pytest` の差分評価（段階開始前からの既存失敗除外）、`expand`、安全なアーカイブ展開、模擬アダプタ経由の統合動作を検証します。 |
| [`tests/test_ms_watch.py`](../../../tests/test_ms_watch.py) | 1,916 B | [`harness/ms_watch.py`](../../../harness/ms_watch.py): メモリ・ディスク容量文字列解析（`to_mib`）、停止理由判定（`stop_reasons`）、欠損値 `None` で誤停止しないこと、ログ出力を Docker なしで検証します。 |
| [`tests/test_preflight_contract.py`](../../../tests/test_preflight_contract.py) | 2,967 B | `config/ms_run.json` 等に対する実行前契約（コンテナメモリ上限がホスト環境の制約内に収まっていること等）をリポジトリテストとして固定検証します。 |
| [`tests/test_phase1_dev.py`](../../../tests/test_phase1_dev.py) | 3,224 B | [`harness/phase1_dev.py`](../../../harness/phase1_dev.py): `config/phase1_dev.json` の読み込みと、許可リスト外の評価用課題指定時に `NotDevError` で停止することを検証します。 |

### 3-2. 隔離基盤・エージェント実行口・モデル固定（7 ファイル）

| ファイルパス | サイズ | 検証対象モジュール・内容 |
| :--- | :---: | :--- |
| [`tests/test_sandbox.py`](../../../tests/test_sandbox.py) | 4,771 B | [`harness/sandbox.py`](../../../harness/sandbox.py): 許可リスト `filter` 生成、入力ハッシュ付きイメージタグ決定、`egress_plan`（他コンテナ接続中の再ビルド拒否 `refuse` を含む）、プロキシ環境変数生成、タイムアウト時のプロセス停止ロジックを検証します。 |
| [`tests/test_agy_port.py`](../../../tests/test_agy_port.py) | 21,370 B | [`harness/agy_port.py`](../../../harness/agy_port.py): バイナリ SHA-512 照合、遮断対象ツール実行検知・フック改ざん検知・モデル不一致検知による `Turn.ok=False` 判定、`--print-timeout` と強制終了の区別、利用枠安全弁 `quota_ok`、`deny-check` 判定（`tool_attempts`・`deny_verdict`）を Docker なしで検証します。 |
| [`tests/test_agy_stream.py`](../../../tests/test_agy_stream.py) | 7,007 B | [`harness/agy_stream.py`](../../../harness/agy_stream.py): コマンド引数組み立て、NDJSON ストリーム解析、キャッシュ統計抽出、エラーおよび不完全トークン記録の検出を検証します。 |
| [`tests/test_agy_pinned.py`](../../../tests/test_agy_pinned.py) | 2,764 B | [`harness/agy_pinned.py`](../../../harness/agy_pinned.py): 一時ディレクトリを用いてホスト側 `agy` バイナリの SHA-256 一致・不一致検知を検証します。 |
| [`tests/test_agy_quota.py`](../../../tests/test_agy_quota.py) | 1,863 B | [`harness/agy_quota.py`](../../../harness/agy_quota.py): `agy /quota` 出力テキストからの利用枠残量パース形式を検証します。 |
| [`tests/test_agent_cli.py`](../../../tests/test_agent_cli.py) | 4,138 B | [`harness/agent_cli.py`](../../../harness/agent_cli.py): CLI 引数構築、および実測フィクスチャを用いた利用枠切れ（429）メッセージ検出を検証します。 |
| [`tests/test_model_pin.py`](../../../tests/test_model_pin.py) | 4,202 B | [`harness/model_pin.py`](../../../harness/model_pin.py): モデル明示必須検査、許可補助モデル接頭辞の検証、報告モデル名不一致時停止、全設定ファイル一斉点検を検証します。 |

### 3-3. 外部調査・前提管理・承認ゲート・プロセス基盤（10 ファイル）

| ファイルパス | サイズ | 検証対象モジュール・内容 |
| :--- | :---: | :--- |
| [`tests/test_premises.py`](../../../tests/test_premises.py) | 5,761 B | [`harness/premises.py`](../../../harness/premises.py): YAML スキーマ検査、期限切れ検出、`--strict` モード、弱い前提（独立 2 ドメイン未満・未照合）検出を検証します。 |
| [`tests/test_research_verify.py`](../../../tests/test_research_verify.py) | 11,336 B | [`harness/research.py`](../../../harness/research.py) および [`harness/research_verify.py`](../../../harness/research_verify.py): HTML 本文抽出、文字正規化、引用照合、調査キュー処理とエラー時停止を検証します。 |
| [`tests/test_research_protocol.py`](../../../tests/test_research_protocol.py) | 9,997 B | 調査規約（問いの構造、段階別モデル割り当て、出典階層、索引構造）への準拠を検証します。 |
| [`tests/test_research_coverage.py`](../../../tests/test_research_coverage.py) | 3,354 B | `docs/reference/literature/` の公開記録と `docs/reference/premises.yaml` の整合性および被覆を検証します。 |
| [`tests/test_approval.py`](../../../tests/test_approval.py) | 7,926 B | [`.github/scripts/ms4_approval_gate.py`](../../../.github/scripts/ms4_approval_gate.py) および [`.github/ruleset-main.json`](../../../.github/ruleset-main.json): push 時のラベル剥奪、SHA 一致確認、承認者検証、ルールセット整合を検証します。 |
| [`tests/test_job_object.py`](../../../tests/test_job_object.py) | 6,504 B | [`harness/job_object.py`](../../../harness/job_object.py): Windows Job Object によるプロセスツリー終了（Linux CI 上では OS 依存部分を適切にスキップ）を検証します。 |
| [`tests/test_proc.py`](../../../tests/test_proc.py) | 752 B | [`harness/proc.py`](../../../harness/proc.py): タイムアウト時にも途中までの標準出力が欠落しないことを検証します。 |
| [`tests/test_utf8_enforcement.py`](../../../tests/test_utf8_enforcement.py) | 1,850 B | [`harness/proc.py`](../../../harness/proc.py): サブプロセスでの `PYTHONUTF8=1` 等による UTF-8 強制を検証します。 |
| [`tests/test_exitcode_coverage.py`](../../../tests/test_exitcode_coverage.py) | 2,264 B | [`harness/exitcode.py`](../../../harness/exitcode.py): `harness/` の CLI スクリプト群が `__main__` で `exitcode.normalized` を使用していることを AST で検査します。 |
| [`tests/test_quiet_output.py`](../../../tests/test_quiet_output.py) | 6,183 B | [`tests/quiet.py`](../../../tests/quiet.py): 成功時は出力を抑え、失敗時はエラー出力が欠落せずテスト件数も減らないことを検証します。 |

### 3-4. 過去ベンチマーク実行・分析モジュールのテスト（8 ファイル）

| ファイルパス | サイズ | 検証対象モジュール・内容 |
| :--- | :---: | :--- |
| [`tests/test_fb_agy.py`](../../../tests/test_fb_agy.py) | 6,042 B | [`harness/fb_agy.py`](../../../harness/fb_agy.py): CLI 登録およびリーク検査の単体テスト。 |
| [`tests/test_fb_gate.py`](../../../tests/test_fb_gate.py) | 30,757 B | [`harness/fb_ground.py`](../../../harness/fb_ground.py) および [`harness/fb_gate_probe.py`](../../../harness/fb_gate_probe.py): AST 根拠分類、未定義名検査、セッション終了処理を検証します。 |
| [`tests/test_swe_run.py`](../../../tests/test_swe_run.py) | 13,949 B | [`harness/swe_run.py`](../../../harness/swe_run.py): SWE-EVO 実行口のパッチ統合・境界判定・採点処理を検証します。 |
| [`tests/test_swe_s0.py`](../../../tests/test_swe_s0.py) | 4,649 B | [`harness/swe_s0.py`](../../../harness/swe_s0.py): SWE-EVO 事前ゲート検証の判定ロジックを検証します。 |
| [`tests/test_scb_run.py`](../../../tests/test_scb_run.py) | 6,406 B | [`harness/scb_run.py`](../../../harness/scb_run.py): SlopCodeBench の環境変数展開、`.evaluation_tests` 検出、タイムアウト計算を検証します。 |
| [`tests/test_sweg_run.py`](../../../tests/test_sweg_run.py) | 4,866 B | [`harness/sweg_run.py`](../../../harness/sweg_run.py): SWE-Game Mode 4 の提出回収・集計ロジックを検証します。 |
| [`tests/test_rb_run.py`](../../../tests/test_rb_run.py) | 3,648 B | [`harness/rb_run.py`](../../../harness/rb_run.py): RoadmapBench 接続のタスク読み込みと採点集計を検証します。 |
| [`tests/test_vpb_run.py`](../../../tests/test_vpb_run.py) | 9,089 B | [`harness/vpb_run.py`](../../../harness/vpb_run.py): VibePrevisBench の再試行・損失試行集計・最終スコア計算を検証します。 |
