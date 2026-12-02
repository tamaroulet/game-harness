# 02. 制御核・隔離基盤・エージェント実行口（`harness/` 8 モジュール）

- **対象コミット／時点**: `origin/main`（コミット `d3aa3b6`）ベース。
- **対象範囲**: すべてのベンチマークおよび開発対象で共通基盤として使われる `harness/` 配下の 8 モジュール（`core.py`・`sandbox.py`・`agy_port.py`・`agy_stream.py`・`agy_pinned.py`・`agy_quota.py`・`agent_cli.py`・`model_pin.py`）。
- **検証済みの事実**: 上記 8 モジュールの全実装・公開クラス・関数・依存関係、および `tests/` 配下の対応単体テスト（全 338 件の一部として Windows / Linux 双方で通過）。
- **未検証・検討中の範囲**: Draft PR #400 における `core.py` の試作拡張（第 2 関門の記録モード切り替えや引き継ぎファイル名引数化など）は検討中であり、`main` には未統合です。

---

## 1. なぜ制御・隔離・実行口をこの 8 モジュールに分けるのか

AI に長時間の開発作業を任せる実験では、① どの順番で作業と検査を回すかという **制御ロジック**、② AI がインターネット検索やシステム改ざんを行えないようにする **隔離環境**、③ 実際に AI の CLI（コマンドラインツール）を起動して利用量やモデル名を検証する **実行インターフェース** の 3 つを確実に噛み合わせる必要があります。

これらを 1 ファイルに混ぜてしまうと、たとえば別のベンチマークや将来の Unity 3D ゲーム開発へ移行するたびにネットワーク隔離やモデル照合まで書き直すことになり、不具合や実験設定の取り違えが起きやすくなります。そこで本リポジトリでは、どの課題にも共通して使える基盤を次の 8 ファイルへ切り出し、各モジュールの責任を 1 つに限定しています。

| ファイル名 | サイズ | 状態区分 | 主な責務 |
| :--- | :---: | :--- | :--- |
| [`core.py`](../../../harness/core.py) | 38,554 B | **現行（中核）** | 要件台帳の状態管理、第 1・第 2 関門の実行ループ、非退行検査の積み上げ、安全停止判定（`h_stop_1`） |
| [`sandbox.py`](../../../harness/sandbox.py) | 12,877 B | **現行（共通基盤）** | Docker 内部ネットワーク、`tinyproxy` 許可リスト付きプロキシ（通信中継兼遮断装置）、非 root コンテナ制御 |
| [`agy_port.py`](../../../harness/agy_port.py) | 26,555 B | **現行（共通基盤）** | `AgyPort` による会話セッション管理、遮断フック配置と改ざん検知、タイムアウト・有効性判定 |
| [`agy_stream.py`](../../../harness/agy_stream.py) | 12,771 B | **現行（共通基盤）** | `agy` CLI 引数組み立て、NDJSON（1 行 1 件の JSON 形式）ログ解析、トークン・キャッシュ集計 |
| [`agy_pinned.py`](../../../harness/agy_pinned.py) | 4,784 B | **現行（維持）** | ホスト側（Windows）に導入された `agy` 実行ファイルの SHA-256 ハッシュ（暗号学的要約値）照合 |
| [`agy_quota.py`](../../../harness/agy_quota.py) | 3,618 B | **現行（共通基盤）** | `agy /quota` による Gemini 週次・5 時間利用枠残量の直接取得と JSONL 記録 |
| [`agent_cli.py`](../../../harness/agent_cli.py) | 2,967 B | **現行（共通基盤）** | `claude` / `agy` CLI 共通の引数組み立てと利用枠切れ（HTTP 429 相当）メッセージ検出 |
| [`model_pin.py`](../../../harness/model_pin.py) | 8,662 B | **現行（CI 必須）** | 全エージェント設定のモデル明示検査と、実行後レポートのモデル名完全一致照合 |

---

## 2. 各モジュールの役割と内部仕様

### 2-1. `harness/core.py`（制御核）
- **なぜ独立させているか**: 制御ロジックを特定のベンチマーク、OS、言語、AI モデルから完全に切り離し、Multi-step SWE で検証した状態機械を書き直さずに CaP-X や Phase 2（Unity 3D ゲーム開発）へ持ち込むためです。
- **主要なデータ構造（`dataclass`）**:
  - `Check(id, kind, target, required=True, role="gate", items=[], origin="")`: 実行すべき検査手順の 1 項目。`role` は `"gate"`（第 1 関門）、`"regression"`（前段階までに合格して積み上げた非退行検査）、`"protect"`（保護対象テストファイルの改変検知）、`"second"`（第 2 関門）の 4 種類を取ります。
  - `CheckResult(id, ok=False, passed=[], failed=[], errors=[], summary="", seconds=0.0, raw="", status="", skipped=[])`: 検査の実行結果。`status` は `"pass"`（合格）・`"fail"`（不合格）・`"infra"`（測定系やインフラの異常）の 3 値を区別し、`skipped` は段階開始前から落ちていた既知項目など差分判定の対象外とした項目を保持します。
  - `Requirement(id, source, text, checks, status="open")`: 仕様台帳内の 1 要件。対応する `checks` がすべて通ったときだけハーネス側が `"done"` へ更新し、AI の自己申告では変更しません。
  - `Ledger(unit, requirements, checks)`: 作業単位ごとの要件台帳。JSON 化・復元（`to_dict` / `from_dict`）を備えます。
  - `Turn(ok, model, usage, seconds, response="", conversation_id="", note="")`: エージェント実行口（`port`）が返す 1 ターンの実行結果。
  - `Unit(ledger, prompt, supersedes=[])`: `Chain` へ投入する 1 つの作業単位。`supersedes` により、後の段階で前の段階の要件や非退行検査を正当に取り消し・変更する宣言（例: `"step1:tests::test_old"`）を受け取れます。
- **主要なクラス・関数**:
  - `check_status(check, result)` / `verdict(checks, results)` / `decide(checks, results)`: 3 値判定ロジック。必須検査（`required=True`）に 1 つでも `infra` があれば全体判定も `infra`（AI の失敗に数えない）、すべて `pass` なら `pass`、それ以外は `fail` とします。
  - `StopWatch`: 安全停止（停止理由コード `h_stop_1`）の判定器。① 同じ変更差分の SHA-256 ハッシュ連続（`same_diff`）、② 失敗項目数の減少なし（`no_progress`）、③ 保護ファイル改変（`protect`）、④ 第 2 関門の連続失敗（`second`）の 4 条件を監視し、閾値到達で停止理由を返します。
  - `verify_checks(adapter, checks, infra_retries)`: アダプタの `verify()` を呼び出し、`infra` 発生時のみ指定回数（既定 1 回）再試行します。
  - `feedback(checks, results)`: 失敗した検査名とエラー要約（最大 `FEEDBACK_ITEMS=25` 件、1 行最大 `FEEDBACK_LINE=300` 文字）を機械的に並べるだけで、プロンプトへの頼みの言い回し等を足さずに差し戻し文面を生成します。
  - `run_unit(...)`: 1 単位の実装・差し戻しループ。初回ターン実行後に `gate` が有効であれば第 1 関門を実行し、第 1 関門を初めて通過した時点でのみ差し替え口 `second_gate.prepare(ledger, run)` を **1 回だけ** 呼び出して第 2 関門の検査を凍結します。以後の差し戻しターンでは凍結済み検査を再実行するだけとし、検証役を呼び直しません。
  - `Chain`: 複数単位を順に実行する連続管理クラス。`context`（`"continue"`: 同一会話継続、`"handoff"`: 検査記録のみから作る構造化引き継ぎ文書 `WORKSPACE_HANDOFF.md` と進捗 JSON を添えて新会話開始、`"fresh"`: 毎回新規会話）を切り替えます。合格時は `confirm()` で必須検査の項目を非退行リスト `self.regression` に積み上げ、`protect` が有効なら改変監視対象に追加します。未達で停止した場合は `resume_summary()` で人間向け再開要約を生成し、`halt_on_stop=True` なら `Chain.resume(choice, ...)` で人間の判断（`"discard"` / `"fix_and_resume"` / `"change_spec"`）が渡されるまで停止します。
- **依存関係**: Python 標準ライブラリ（`copy`, `hashlib`, `json`, `time`, `dataclasses`）のみに依存し、他の `harness` モジュールを一切 `import` しません。

### 2-2. `harness/sandbox.py`（コンテナ隔離・許可リストプロキシ制御）
- **なぜ独立させているか**: 外部ネットワーク遮断とプロキシ再利用の安全判定はセキュリティ上最も重要であり、ベンチマークごとの実行スクリプトに分散させると抜け漏れや並行実行コンテナの通信切断事故を招くためです。
- **主要な関数**:
  - `ensure_egress(net)`: 外部へ直接出られない Docker 内部ネットワーク（`--internal`）と、許可ドメインのみを通す `tinyproxy` プロキシコンテナを構築・起動します。プロキシイメージのタグには設定入力（`egress_inputs`）の SHA-256 先頭 12 桁を付け、設定変更時だけ再ビルドします。既存の内部ネットワーク上に別のコンテナが接続中（`attached()`）である場合、`egress_plan()` が `"refuse"` を返してプロキシ再起動による通信切断を防ぎます。
  - `start(net, sbx, image, name, workspace=None, extra=())`: 指定イメージを内部ネットワークおよびプロキシ環境変数（`proxy_env`）付きで起動し、コンテナ内の非 root ユーザー（`uid:gid`）用 `HOME` ディレクトリを準備します（コンテナ自体は `sleep infinity` で待機させ、実作業は `docker exec` で流し込みます）。
  - `as_root` / `must_root` / `copy_in` / `remove` / `boxes_left`: コンテナ内での管理者実行、ファイル投入、コンテナ削除、指定接頭辞の残留コンテナ検出を担います。
  - `stop_user(box, sbx)` / `user_procs(box, sbx)`: タイムアウト発生時にコンテナ内の該当ユーザー配下の残存プロセスを一括終了し、残存数がゼロか確認します。
- **依存関係**: 標準ライブラリのみに依存し、`config/agy_sandbox/` 配下の設定を用いて `docker` CLI を呼び出します。

### 2-3. `harness/agy_port.py`（エージェント実行口）
- **なぜ独立させているか**: AI CLI のバイナリ検証、ツール遮断フックの配置と事後監査、タイムアウト区別、モデル照合という実行口固有の複雑なガードレールを、`core.py` と各ベンチマーク実行系の双方から切り離すためです。
- **主要なクラス・関数**:
  - `ensure_agy(agent)` / `check_binary(binary, inst)`: `config/agy_sandbox.json` に固定された配布元 URL から `agy` CLI を取得・展開し、アーカイブと展開済みバイナリ双方の SHA-512 ハッシュを毎回起動前に検証します。
  - `install(cfg, box, token_file=None, fake=False)`: コンテナ内へ `agy` 本体（またはテスト用モック `FAKE_AGY`）、OAuth トークン、および `config/agy_sandbox/` のフック定義（`hooks.json`・`deny_web.sh`・`deny_subagent.sh`）を root 所有・読み取り専用権限（444、設定ディレクトリは sticky bit 1777）で配置し、期待 SHA-256 指紋（`hooks_fingerprint`）を返します。
  - `AgyPort`: 会話セッションを管理するクラス。`start` で新しい会話を始め、`send` で直前の `conversation_id` を `--conversation` に渡して会話を継続します。各ターン終了後、次の 4 点を自動検査してすべて合格した場合のみ `core.Turn(ok=True, ...)` を返します。
    1. プロセス実行とタイムアウト種別判定（`timeout_kind`: `agy` 自発終了の `--print-timeout`［終了コード 3］と強制終了［終了コード 124］を区別し、タイムアウト時は `sandbox.stop_user` で残存プロセスを終了）。
    2. `model_pin.check_reported` によるストリーム出力内モデル名と設定モデル名の一致照合。
    3. `denied_tool_steps`: 遮断対象ツール一覧（Web 系 `WEB_TOOLS` 28 種＋サブエージェント・ワークフロー系 `SUBAGENT_TOOLS` 4 種）が `DONE` で実行されてしまっていないか（フック拒否になっているか）を検証。
    4. `hook_shas` / `turn_valid`: コンテナ内のフックファイルの SHA-256 が実行後に改ざんされていないか照合。
  - `tool_attempts` / `deny_verdict`: フック機能が有効に働いているかを事前実機テスト（`deny-check`）で検証する補助関数です。
  - `quota_check(cfg)` / `quota_ok(rec, guard)`: 実行前安全弁（Gemini 週間 5% 未満、または 5 時間 10% 未満で停止）。
- **依存関係**: `core`・`sandbox`・`agy_stream`・`agy_quota`・`model_pin` を統合します。

### 2-4. `harness/agy_stream.py`（CLI 引数・ストリーム JSON 解析）
- **なぜ独立させているか**: `agy` CLI のオプション仕様や出力ログ形式がバージョンアップで変わった場合でも、解析処理の修正をこの 1 ファイルだけに限定するためです。
- **主要な関数**: `args`（残り秒から 20 秒を引いた `--print-timeout` や `--output-format stream-json`・`--conversation` を組み立て）、`stdin_for`（標準入力経由の JSON 入力生成）、`parse`（NDJSON の全行を順に解析し、`init`・`step_update`・`result` イベントからモデル名・会話 ID・各ツール実行・トークン消費・キャッシュ読込・終了理由を抽出）、`token_problems` / `cache_stats` / `outcome`。
- **依存関係**: 標準ライブラリのみ。`agy_port.py`・`research.py`・旧ベンチ実行口（`fb_agy.py`・`swe_run.py`）が参照します。

### 2-5. `harness/agy_pinned.py`（ホスト側 `agy` バイナリ照合）
- **なぜ独立させているか**: コンテナではなくローカル PC（Windows ホスト）上の `agy` 実行ファイルが自動更新等で静かに差し替わり、実験や調査の再現性が崩れるのを検知するためです（コンテナ内の照合は `agy_port.py` の `check_binary` が担当します）。
- **主要な関数**: [`config/agy_digests.json`](../../../config/agy_digests.json) と照合する `require`・`problems`・`measure`（現在のハッシュ値計測）・`main`。
- **依存関係**: `exitcode`・`machine` に依存し、`research.py` が呼び出します。

### 2-6. `harness/agy_quota.py`（利用枠残量の取得・記録）
- **なぜ独立させているか**: 定額プランの残り利用枠は UI や一部表示で 1% 刻みに丸められますが、`agy /quota` の出力から小数を含む正確な残割合（`remaining_fraction`）とリセット予定時刻を統一形式で取得し、どの実行口からも再利用できるようにするためです。
- **主要な関数**: `parse(text)`・`read()`・`line()`・`main()`。
- **依存関係**: `exitcode` に依存します（CLI エントリーポイントを 3 値終了コードに統一するため）。`agy_port.py` や各ベンチマーク実行口から利用されます。

### 2-7. `harness/agent_cli.py`（汎用 CLI 引数・利用枠切れ検出）
- **なぜ独立させているか**: 外部調査やホスト側呼び出しで使う `claude` CLI と `agy` CLI の引数構築（`args`）と、利用枠超過（HTTP 429 相当エラー）の判定（`quota_message`・`agy_message`）を共通化するためです。
- **依存関係**: 標準ライブラリのみ。主に `research.py` から使用されます。

### 2-8. `harness/model_pin.py`（モデル固定と事後照合）
- **なぜ独立させているか**: 過去に使用モデル指定が抜けたまま実験が走ってしまった事故の再発を防ぐため、① すべての設定ファイルにモデル指定が明記されているかの事前一斉点検と、② 実行後に AI が出力したモデル名との一致検証を、CI を含むあらゆる箇所から独立して強制するためです。
- **主要な関数・例外**: `ModelPinError`、`require`、`require_implementer`（`agy` 出力は使用モデル名が出力される `stream-json` 形式を強制）、`check_claude`（許可補助モデル接頭辞 `auxiliary_models` 以外の混入を禁止）、`check_reported`（一字一句の一致を検査）、`agent_configs` / `problems` / `main`（`config/research.json`・`config/fb_agy.json`・`config/agy_sandbox.json` を点検）。`python -m harness.model_pin` として GitHub Actions CI で必須実行されます。
- **依存関係**: `exitcode` に依存します。
