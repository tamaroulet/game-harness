# `harness/` 詳細解説（1）：制御核・隔離基盤・エージェント実行口

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点）
- **対象範囲**: `harness/` 配下のうち現行の中核を成す 8 モジュール（`core.py`, `sandbox.py`, `agy_port.py`, `agy_stream.py`, `agy_pinned.py`, `agy_quota.py`, `agent_cli.py`, `model_pin.py`）
- **検証済みの事実**: 上記 8 モジュールの全実装・公開クラス・関数・データ構造、および `tests/` 配下の対応単体テスト通過（338 件全合格）
- **未検証・検討中の範囲**: Draft PR `game-harness#400` における `core.py` 拡張（`second_stack="record"`, `handoff_file` 引数化, `Unit.ledger_text` 等）は未統合

---

## 1. モジュール一覧（概要）

**概要**: ここに含まれる 8 モジュールは、どのベンチマーク・開発対象を実行する場合でも共通で利用される「制御ロジック」「コンテナ隔離」「AI エージェント実行インターフェース」「モデル固定・利用枠計測」の基盤です。

| ファイル名 | サイズ | 状態区分 | 責務の要約 |
| :--- | :---: | :--- | :--- |
| [`core.py`](../../../harness/core.py) | 38,554 B | **現行（中核）** | 要件台帳管理、関門実行ループ、非退行検査積み上げ、停止判定（`H_stop_1`） |
| [`sandbox.py`](../../../harness/sandbox.py) | 12,877 B | **現行（共通基盤）** | Docker 内部ネットワーク、`tinyproxy` 許可リストプロキシ、非 root コンテナ制御 |
| [`agy_port.py`](../../../harness/agy_port.py) | 26,555 B | **現行（共通基盤）** | `AgyPort` による会話セッション管理、遮断フック配置と改ざん検証、タイムアウト・有効性判定 |
| [`agy_stream.py`](../../../harness/agy_stream.py) | 12,771 B | **現行（共通基盤）** | `agy` CLI 引数構築、NDJSON（`stream-json`）ログ解析、トークン・キャッシュ集計 |
| [`agy_pinned.py`](../../../harness/agy_pinned.py) | 4,784 B | **現行（維持）** | ホスト側（Windows）の `agy` 実行ファイル SHA-256 照合 |
| [`agy_quota.py`](../../../harness/agy_quota.py) | 3,618 B | **現行（共通基盤）** | `agy /quota` による Gemini 週次・5 時間利用枠残量の直接取得と JSONL 記録 |
| [`agent_cli.py`](../../../harness/agent_cli.py) | 2,967 B | **現行（共通基盤）** | `claude` / `agy` CLI 共通の引数組み立てと利用枠切れ（429 エラー）検出 |
| [`model_pin.py`](../../../harness/model_pin.py) | 8,662 B | **現行（CI 必須）** | 全エージェント設定のモデル明示検査と、実行後レポートのモデル名完全一致照合 |

---

## 2. 各モジュールの詳細仕様

### 2-1. `harness/core.py`（制御核）
- **状態区分**: 現行（最中核モジュール）
- **役割**: 実行環境（OS・Docker・言語）およびモデル種別を一切知らずに、1 つの作業単位の実装・検証・差し戻しループ（`run_unit`）と、複数単位の連続積み上げ（`Chain`）を制御する。
- **主要なデータ構造（dataclass）**:
  - `Check(id, kind, target, required=True, role="gate", items=[], origin="")`: 実行すべき検査手順の 1 項目。`role` は `"gate"`（第 1 関門）、`"regression"`（前段階までの非退行検査）、`"protect"`（保護対象テストファイル改変検知）、`"second"`（第 2 関門）の 4 種。
  - `CheckResult(id, ok=False, passed=[], failed=[], errors=[], summary="", seconds=0.0, raw="", status="", skipped=[])`: 検査実行結果。`status` は `"pass"` / `"fail"` / `"infra"`（測定系異常）の 3 値を取り、`skipped` は段階開始時からの既知失敗などアダプタが判定対象外とした項目を保持する。
  - `Requirement(id, source, text, checks, status="open")`: 台帳内の個々の要件。`checks` に紐づく全検査が通った場合のみハーネス側で `"done"` に更新する（実装エージェントの自己申告では変更しない）。
  - `Ledger(unit, requirements, checks)`: 作業単位ごとの要件台帳。辞書シリアライズ（`to_dict` / `from_dict`）を持つ。
  - `Turn(ok, model, usage, seconds, response="", conversation_id="", note="")`: 実行口（`port`）が返す 1 ターンの実行結果。
  - `Unit(ledger, prompt, supersedes=[])`: `Chain` に投入する 1 作業単位。`supersedes` により、前段階までの非退行検査の意図的な改廃（例：`"step1:tests::test_old"`）を宣言できる。
- **主要なクラス・関数**:
  - `check_status(check, result)` / `verdict(checks, results)` / `decide(checks, results)`: 3 値判定ロジック。必須検査（`required=True`）に 1 つでも `infra` があれば全体判定も `infra`（エージェントの失敗に数えない）、すべて `pass` なら `pass`、それ以外は `fail` とする。
  - `StopWatch`: 安全停止（`H_stop_1`）の判定器。① 同一差分の SHA-256 連続（`same_diff`）、② 失敗項目数の減少なし（`no_progress`）、③ 保護ファイル改変（`protect`）、④ 第 2 関門検査の連続失敗（`second`）を監視し、閾値到達で停止理由を返す。
  - `verify_checks(adapter, checks, infra_retries)`: アダプタの `verify()` を呼び出し、`infra` 発生時のみ指定回数（既定 1 回）再試行する。
  - `feedback(checks, results)`: 失敗した検査名とエラー要約（最大 `FEEDBACK_ITEMS=25` 件、1 行 `FEEDBACK_LINE=300` 文字）を機械的に列挙し、プロンプトへの修飾文言を一切足さずに差し戻し文面を生成する。
  - `run_unit(...)`: 1 単位の実装ループ。初回ターン実行後、`gate` が有効であれば第 1 関門を実行し、初回通過時点でのみ差し替え口 `second_gate.prepare(ledger, run)` を 1 回だけ呼び出して第 2 関門の検査を凍結する。以降の差し戻しターンでは凍結済み検査を再実行するのみとし、第 2 関門の再生成は行わない。
  - `Chain`: 複数単位の連続実行管理。`context`（`"continue"`：同一会話継続、`"handoff"`：構造化引き継ぎ `WORKSPACE_HANDOFF.md` を生成して新会話開始、`"fresh"`：毎回新規会話）を切り替える。単位通過時には `confirm()` で必須検査の合格項目を `self.regression` に積み上げ、`protect` が有効なら改変監視対象に追加する。停止条件（`UNMET_STOPS`）で未達終了した場合は `resume_summary()` で人間向け再開要約を生成し、`halt_on_stop=True` なら `Chain.resume(choice, ...)` で人間の裁定（`"discard"` / `"fix_and_resume"` / `"change_spec"`）が渡されるまで停止する。
- **入出力・依存関係**: Python 標準ライブラリ（`copy`, `hashlib`, `json`, `time`, `dataclasses`）のみに依存し、他の `harness` モジュールを一切 `import` しない。上位の実行口（`ms_run.py` 等）から `port` と `adapter` を注入されて駆動する。
- **独立させている理由**: 制御ロジックを特定のベンチマークや OS から完全に切り離し、Multi-step SWE で検証した状態機械を無改変のまま CaP-X や Unity 実戦開発へ持ち込むため。

---

### 2-2. `harness/sandbox.py`（コンテナ隔離・許可リストプロキシ制御）
- **状態区分**: 現行（共通基盤）
- **役割**: 実装担当エージェントを実行する Docker コンテナのネットワーク隔離（外部インターネット遮断＋許可リストプロキシ経由のみ許可）と、非 root コンテナ操作を提供する。
- **主要な関数**:
  - `ensure_egress(net)`: 外部へ直接出られない Docker 内部ネットワーク（`--internal`）と、許可ホスト一覧（`filter_lines`）を埋め込んだ `tinyproxy` コンテナを構築・起動する。プロキシイメージのタグには設定入力の SHA-256 先頭 12 桁（`egress_image`）を付与し、設定変更時のみ再ビルドする。また `attached()` で内部ネットワーク上に他の稼働コンテナが存在するか確認し、並行実行中の他コンテナの通信を切断しないよう `egress_plan()` が `"refuse"` を返して安全に拒否する。
  - `start(net, sbx, image, name, workspace=None, extra=())`: 指定イメージを内部ネットワークおよびプロキシ環境変数（`proxy_env`）付きで起動し、コンテナ内 `uid:gid` の `HOME` ディレクトリを作成する（本体プロセスは `sleep infinity` で常駐させ、作業は `docker exec` で流し込む）。
  - `as_root` / `must_root` / `copy_in` / `remove` / `boxes_left`: コンテナ内での root コマンド実行、ファイルコピー、コンテナ削除、プレフィックス一致での残留コンテナ検出。
  - `stop_user(box, sbx)` / `user_procs(box, sbx)`: タイムアウト発生時にコンテナ内の該当 `uid` が起動した残留プロセスを強制終了し、残存数を返す。
- **入出力・依存関係**: 標準ライブラリのみに依存し、`config/agy_sandbox/` 配下の `egress.Dockerfile`・`tinyproxy.conf` を参照して `docker` CLI を実行する。`agy_port.py`・`ms_adapter.py`・`ms_run.py` 等から呼ばれる。
- **独立させている理由**: ネットワーク隔離とプロキシ再利用制御というセキュリティ上重要な責務を、各ベンチマークの個別ロジックから分離して一元保証するため。

---

### 2-3. `harness/agy_port.py`（エージェント実行口）
- **状態区分**: 現行（共通基盤）
- **役割**: 制御核 `core.py` が要求する `start(text, budget_s)` および `send(text, budget_s)` インターフェースを、隔離コンテナ内の `agy` CLI に対して実装する。あわせて `agy` バイナリの配布・SHA-512 検証、遮断フックの配置と事後改ざん検知、クォータ安全弁判定を担う。
- **主要なクラス・関数**:
  - `ensure_agy(agent)` / `check_binary(binary, inst)`: 設定ファイル（`config/agy_sandbox.json`）に固定された URL から `agy` CLI をダウンロード・展開し、アーカイブおよび展開済みバイナリ双方の SHA-512 ハッシュを毎回起動前に検証する。
  - `install(cfg, box, token_file=None, fake=False)`: コンテナ内へ `agy` 本物（またはテスト用モック `FAKE_AGY`）、OAuth トークン、および `config/agy_sandbox/` のフックファイル群（`hooks.json`, `deny_web.sh`, `deny_subagent.sh`）を root 所有・読み取り専用権限（444、親ディレクトリ 1777）で配置し、期待 SHA-256 指紋（`hooks_fingerprint`）を返す。
  - `AgyPort`: 1 つの会話セッションを管理するクラス。`start` で会話 ID をリセットし、`send` で直前の `conversation_id` を `--conversation` に渡して継続する。各ターンで以下を自動検査する：
    1. プロセス実行とタイムアウト種別判定（`timeout_kind`: `agy` 自身の `--print-timeout`［終了コード 3］と実行口側強制終了［終了コード 124］を区別し、タイムアウト時は `sandbox.stop_user` で残存プロセスを掃除）。
    2. `model_pin.check_reported` による出力ストリーム内モデル名と設定モデル名の一致照合。
    3. `denied_tool_steps`: 遮断対象ツール一覧（`WEB_TOOLS` 28 種＋`SUBAGENT_TOOLS` 4 種）が `DONE` で実行されてしまっていないか（`hook_denied` になっているか）を検証。
    4. `hook_shas` / `turn_valid`: コンテナ内のフックファイル SHA-256 が実行後に改ざんされていないか照合。
    - これらすべてを満たした場合のみ `core.Turn(ok=True, ...)` を返し、1 つでも違反があれば理由を `note` に格納して `ok=False` を返す。
  - `tool_attempts` / `deny_verdict`: フックが機能しているかを事前実機テスト（`deny-check`）で検証するための判定ヘルパー。
  - `quota_check(cfg)` / `quota_ok(rec, guard)`: 実行前安全弁（週次 5%、5 時間 10% 未満で停止）。
- **入出力・依存関係**: `core`, `sandbox`, `agy_stream`, `agy_quota`, `model_pin` を統合する。ベンチマーク実行口（`ms_run.py`, `scb_run.py`, `sweg_run.py` 等）から利用される。
- **独立させている理由**: 「AI CLI の実行・不正ツール遮断・タイムアウト処理・モデル照合」という実行口固有の複雑さを `core.py` とベンチマークアダプタの両方から切り離すため。

---

### 2-4. `harness/agy_stream.py`（CLI 引数構築・ストリーム JSON 解析）
- **状態区分**: 現行（共通基盤）
- **役割**: `agy` CLI のコマンドライン引数組み立て、標準入力経由のプロンプト生成（Windows 文字化けや長文引数制限の回避）、および `agy` が出力する NDJSON（`--output-format stream-json`）の解析を担う。
- **主要な関数**:
  - `args(cfg, base, prompt, timeout_s, conversation_id=None)`: `--print-timeout`（残り秒から 20 秒の余裕を引いた値）、`--model`、`--output-format stream-json`、`--conversation` 等を組み立てる。
  - `stdin_for(cfg, prompt)`: 対話入力用の JSON 行を生成する。
  - `parse(text, workdir=None)`: ストリーム JSON 全行を走査し、`init` イベントからモデル名と会話 ID、`step_update` イベントから各ツール呼び出し（状態・所要時間・トークン使用量・編集対象ファイルの抜粋）、`result` イベントから最終応答・完了状態・`finished_reason` を構造化辞書として抽出する。
  - `token_problems` / `cache_stats` / `outcome`: トークン計測欠損の検出やキャッシュヒット率の集計を行う。
- **入出力・依存関係**: 標準ライブラリのみに依存し、`agy_port.py`、`research.py`、旧ベンチ系ランナー（`fb_agy.py`, `swe_run.py`）から参照される。
- **独立させている理由**: `agy` CLI のバージョンアップに伴うストリーム出力仕様の変化を 1 ファイルに局所化するため。

---

### 2-5. `harness/agy_pinned.py`（ホスト側 `agy` バイナリ SHA-256 照合）
- **状態区分**: 現行（維持）
- **役割**: コンテナ内ではなくホスト（Windows）側のローカルに導入された `agy` CLI の主要ファイル（拡張子・リソースファイル群）の SHA-256 を [`config/agy_digests.json`](../../../config/agy_digests.json) と照合し、意図しない自動アップデートや改変を検知する。
- **主要な関数**: `require(record_path, ...)`、`problems()`、`measure()`（現在のインストール先ハッシュを計測・表示）、CLI エントリーポイント `main()`。
- **入出力・依存関係**: `machine.py`, `exitcode.py` に依存し、`research.py` から呼ばれる（なお、コンテナ内バイナリの照合は `agy_port.py` の `check_binary` が SHA-512 で担う）。
- **独立させている理由**: ホスト側環境のサイレントアップデートによる再現性喪失を防ぐ独立チェック機能であるため。

---

### 2-6. `harness/agy_quota.py`（利用枠残量の取得・記録）
- **状態区分**: 現行（共通基盤）
- **役割**: `agy /quota` サブコマンドを呼び出して Gemini モデル（週次枠・5 時間枠・Argon 枠など）および Claude 枠の残り割合（`remaining_fraction`：1% 未満の小数値を含む）とリセット予定時刻をパースし、ログファイル（JSONL）へ記録・返却する。
- **主要な関数**: `parse(text)`（CLI 出力テキストの正規表現解析）、`read()`（ローカル CLI 実行またはキャッシュ確認）、`line()`、`main()`。
- **入出力・依存関係**: 標準ライブラリのみ。`agy_port.py`, `ms_run.py`, `scb_run.py`, `sweg_run.py`, `rb_run.py`, `vpb_run.py` から利用枠の安全弁判定と実測記録のために呼ばれる。
- **独立させている理由**: 1% 刻みに丸められる前の正確な残量小数を統一形式で取得する計測器として分離するため。

---

### 2-7. `harness/agent_cli.py`（汎用 CLI 引数・429 検出）
- **状態区分**: 現行（共通基盤）
- **役割**: 外部調査やホスト実行で使う `claude` CLI と `agy` CLI について、モデル指定フラグや JSON 出力フラグの組み立て（`args`）と、利用枠超過エラー（HTTP 429 相当のメッセージ）の統一検出（`quota_message`）を行う。
- **主要な関数**: `args(cfg, prompt)`、`quota_message(stdout, stderr)`、`agy_message(text)`。
- **入出力・依存関係**: 標準ライブラリのみ。主に `research.py` から使用される。
- **独立させている理由**: `claude` CLI と `agy` CLI の双方を統一インターフェースで扱い、429 検出ロジックを共通化するため。

---

### 2-8. `harness/model_pin.py`（モデル固定と事後照合）
- **状態区分**: 現行（CI 必須検査）
- **役割**: 2026 年 9 月にモデル指定漏れによって「使用モデル不明のまま実行された」事故の再発を防ぐため、① すべての設定ファイルに `model_flag` と正確なモデル ID が明記されているかの事前一斉検査、② 実行後に出力された実際のモデル名が設定と一致するかの事後照合を強制する。
- **主要な関数・例外**:
  - `ModelPinError`: モデル未設定または不一致時に送出する例外（環境の異常として停止）。
  - `require(cfg, where, key="model")` / `require_implementer(imp, where)`: 設定が `model_flag` とモデル ID（実装役 `agy` の場合はモデル名を必ず出力する `stream-json` 形式指定を含む）を持つことを検証。
  - `check_claude(cfg, used, why, where)`: `claude` CLI の `modelUsage` 辞書に固定モデルが含まれ、許可された補助モデル接頭辞（`auxiliary_models`）以外のモデルが使われていないことを検証。
  - `check_reported(requested, reported, where)`: `agy` 出力のモデル名が設定と一字一句一致することを検証。
  - `agent_configs(root)` / `problems(root)` / `main()`: `config/research.json`, `config/fb_agy.json`, `config/agy_sandbox.json` を一括点検する。`python -m harness.model_pin` として GitHub Actions CI の Windows・Linux 両ジョブで必須実行される。
- **入出力・依存関係**: `exitcode.py` に依存。`agy_port.py`, `ms_run.py`, `research.py`, 各種ベンチランナーから呼ばれる。
- **独立させている理由**: どのモジュールからも参照される横断的な実験公平性ガードレールであり、CI の独立コマンドとして直接実行する必要があるため。
