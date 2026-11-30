# `harness/` 詳細解説（2）：外部調査・前提管理・プロセス基盤

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点）
- **対象範囲**: `harness/` 配下の外部調査・前提管理モジュール 3 件（`research.py`, `research_verify.py`, `premises.py`）および OS・プロセス・パス基盤モジュール 4 件（`proc.py`, `job_object.py`, `exitcode.py`, `machine.py`）
- **検証済みの事実**: 全 7 モジュールの実装・CLI エントリーポイント、および `tests/` 内の単体テスト通過（CI で `premises check --strict` を必須実行）
- **未検証・検討中の範囲**: なし（`main` に統合済みの確定基盤）

---

## 1. モジュール一覧（概要）

**概要**: ここでは「設計の根拠となる外部文献を裏取り付きで収集・管理する 3 モジュール」と、「Windows/Linux 両環境で安全かつ再現性高くサブプロセスやパスを扱うための 4 つの土台モジュール」を解説します。

| ファイル名 | サイズ | 状態区分 | 責務の要約 |
| :--- | :---: | :--- | :--- |
| [`research.py`](../../../harness/research.py) | 20,089 B | **現行（運用基盤）** | 外部調査キューの実行、調査役 CLI 呼び出し、出典照合の連携、Markdown/JSON 記録出力 |
| [`research_verify.py`](../../../harness/research_verify.py) | 4,591 B | **現行（運用基盤）** | 調査結果に含まれる出典 URL を実際に HTTP 取得し、引用抜粋が本文に実在するか機械照合 |
| [`premises.py`](../../../harness/premises.py) | 6,910 B | **現行（CI 必須）** | `docs/design/premises.yaml` のスキーマ・出典強度・再確認期限（`recheck_by`）の検査 |
| [`proc.py`](../../../harness/proc.py) | 3,788 B | **現行（土台）** | UTF-8 強制・タイムアウト付きサブプロセス起動・CLI 実行パス解決 |
| [`job_object.py`](../../../harness/job_object.py) | 4,689 B | **現行（土台）** | Windows Job Object（`KILL_ON_JOB_CLOSE`）による子孫プロセスツリー全体の確実な強制終了 |
| [`exitcode.py`](../../../harness/exitcode.py) | 1,405 B | **現行（土台）** | CLI スクリプト終了コードの 3 値（`0` 正常 / `1` 不合格 / `2` 環境異常）正規化 |
| [`machine.py`](../../../harness/machine.py) | 3,103 B | **現行（土台）** | リポジトリ外のローカル環境設定ファイル（`machine.json`）からの固有パス解決 |

---

## 2. 外部調査・前提管理モジュールの詳細

### 2-1. `harness/research.py`（外部調査オーケストレーション）
- **状態区分**: 現行（運用基盤）
- **役割**: 調査クエリ文書（`research_protocol.md` に準拠した問い・視点・対象段階の指定）を受け取り、設定された調査バックエンド CLI（`claude`、`claude-deep`、または `agy`）に投入し、返却された構造化 JSON に対して自動出典照合を実行したうえで、Markdown および JSON 形式で調査記録と索引を生成する。
- **主要な機能・関数**:
  - `load_config` / `read_question` / `question_problems`: `config/research.json` の読み込みと、調査クエリの必須項目チェック。
  - `build_prompt` / `call` / `extract_json` / `shape_problems`: `config/research_instruction.md` とクエリを組み合わせて CLI を呼び出し、出力が `config/research_schema.json` に従った構造（主張 ID `C1..Cn`、出典 URL、引用抜粋、出典階層 `primary/secondary/community`、種別）を満たすか検証する。
  - `record` / `ask` / `enqueue` / `run_queue`: 調査単発実行（`ask`）、キューへの登録（`enqueue`）、キュー消化（`run_queue`）、および記録の保存。機密情報を含みうる生データ・キューは `${local}`（リポジトリ外）に保存し、公開可能な記録のみを `docs/research/` に配置する設計になっている。
  - `build_index` / `render_index`: 蓄積された全調査記録の索引を構築する。
- **入出力・依存関係**: `agent_cli`, `agy_pinned`, `agy_stream`, `exitcode`, `machine`, `model_pin`, `proc`, `research_verify` に依存。
- **独立させている理由**: 「推測やハルシネーションに基づいた設計判断」を排し、必ず出典・抜粋・照合結果付きの一次調査記録を一定フォーマットで生成するため。

---

### 2-2. `harness/research_verify.py`（出典抜粋の機械照合器）
- **状態区分**: 現行（運用基盤）
- **役割**: 調査エージェントが出力した各主張（`claim`）について、記載された `source_url` を実際に取得し、主張内の引用抜粋（`quote`）が本文テキストに含まれているかを機械的に判定する。
- **主要なクラス・関数**:
  - `_Text(HTMLParser)` / `html_text(raw)`: HTML ページから `<script>` や `<style>` 等の非表示要素を除外し、本文テキストのみを抽出するパーサー。
  - `normalize(text)`: NFKC 正規化、空白文字の統一、大文字・小文字や記号揺れの吸収を行う比較前処理。
  - `fetch(url, timeout=...)`: URL へアクセスしてステータス・HTML/テキスト・SHA-256 を取得する。
  - `verify(claim, ...)` / `verify_all(claims, ...)`: 各主張の引用抜粋が取得本文中に一致するかを判定し、`verified` / `quote_not_found` / `unreachable` 等のステータスと照合日時を付与して返す。
- **入出力・依存関係**: Python 標準ライブラリ（`html.parser`, `urllib.request`, `unicodedata`, `hashlib`）のみ。`research.py` から呼ばれる。
- **独立させている理由**: LLM による「出典の捏造や引用文の書き換え」を、LLM を使わない決定論的テキスト照合で確実に弾くため。

---

### 2-3. `harness/premises.py`（前提台帳の検証器）
- **状態区分**: 現行（CI 必須検査）
- **役割**: プロジェクトの設計判断が依拠している前提条件の一覧（[`docs/design/premises.yaml`](../../../docs/design/premises.yaml)）を検査し、根拠形式の不備・弱い根拠の混入・再確認期限切れ（`recheck_by` 超過）を検出する。
- **主要な関数**:
  - `problems(state)`: ID 形式（`P-nnn`）の重複、必須フィールド（`text`, `kind`, `basis`, `checked_at`, `recheck_by`, `used_by`）の欠損、`kind` が `research` の場合の参照形式（`R-YYYYMMDD-<name>#C<n>`）を検査する。
  - `load_claims(records)` / `weak(state, claims)`: `kind == "research"` の前提について、参照先の主張が `docs/research/R-*.json` に実在し、`verify.status == "verified"` かつ `source_tier` が `primary` または `secondary` であり、`vendor_claim`（ベンダー自身の宣伝主張）でない出典が **2 つ以上の独立したドメイン** から得られているかを判定する。満たさないものは「弱い前提」として報告する。
  - `expired(state, today)`: `recheck_by < today` となった期限切れ前提を抽出する。
  - `main()`: `python -m harness.premises check --strict` で実行される。`--strict` 指定時は形式エラーだけでなく期限切れまたは弱い前提が存在する場合も終了コード `1` を返し、CI を落とす。
- **入出力・依存関係**: `pyyaml` と `exitcode.py` に依存。
- **独立させている理由**: 「一度仮置きした前提が検証されないまま永続的に設計を支配する」ことを CI レベルで防止するため。

---

## 3. プロセス・OS・環境吸収モジュールの詳細

### 3-1. `harness/proc.py`（サブプロセス起動基盤）
- **状態区分**: 現行（土台）
- **役割**: Windows と Linux の文字コード差異や CLI パス解決（`.cmd` / `.exe` 等）を吸収し、タイムアウト時でもそれまでに出力された標準出力を失わずに取得できる安全なサブプロセス実行関数を提供する。
- **主要な関数**:
  - `decoded(raw)`: バイト列を UTF-8（置換エラー許容）で文字列化する。
  - `run(cmd, *, cwd=None, timeout=None, input=None, env=None)`: `PYTHONUTF8=1` および `PYTHONIOENCODING=utf-8` を子プロセス環境に自動付与し、`job_object.Child` を用いてタイムアウト時に子孫プロセスごと確実に終了させ、タイムアウト例外時にも途中までの標準出力・標準エラーを回収して返す。
  - `resolve_cli(name)`: Windows 上で `.cmd` / `.bat` ラッパーを含む CLI コマンドの絶対パスを解決する。
- **入出力・依存関係**: `job_object.py` に依存。`research.py` および単体テストから呼ばれる。
- **独立させている理由**: Windows 環境における cp932 文字化けとサブプロセス出力欠落を防ぐ共通の実行入口とするため。

---

### 3-2. `harness/job_object.py`（Windows プロセスツリー制御）
- **状態区分**: 現行（土台）
- **役割**: Windows 環境で外部プロセス（例：`claude` CLI や将来の Unity バッチプロセス）を起動した際、親プロセスだけが終了して孫プロセス（コンパイラサーバ等）が孤児として生き残る問題を防ぐため、Win32 API の Job Object（`KILL_ON_JOB_CLOSE`）でプロセスツリー全体を一括管理・終了する。非 Windows（Linux 等）環境では安全な無操作（no-op）として動作する。
- **主要なクラス・関数**:
  - `supported()` / `open_job()` / `assign(job, pid)` / `close(job)`: `ctypes` 経由で `kernel32.dll` の Job Object API を操作する。
  - `ensure_self_job()`: 自プロセスが既に Job 内にいる場合も `CREATE_BREAKAWAY_FROM_JOB` を要求せずネスト可能とする設定を扱う。
  - `Child`: `subprocess.Popen` をラップし、コンテキストマネージャ終了時や `kill_tree()` 呼び出し時に Job ハンドルを閉じて全子孫プロセスを即座に終了させる。
- **入出力・依存関係**: `ctypes`, `subprocess` のみ。`proc.py` と `exitcode.py` から使用される。
- **独立させている理由**: OS 固有の Win32 API 呼び出しを 1 ファイルに隔離し、Linux CI でも無改変でテスト・インポート可能にするため。

---

### 3-3. `harness/exitcode.py`（終了コード正規化）
- **状態区分**: 現行（土台）
- **役割**: すべてのコマンドライン実行スクリプトの `__main__` 入口をラップし、正常終了（`0`）、不合格（`1`）、`SystemExit("ABORT")` や未捕捉例外による環境異常（`2`）の 3 値へ終了コードを統一する。
- **主要な関数**: `normalized(fn, *args, **kwargs)`。文字列メッセージ付き `SystemExit` や予期しない例外を受け取ると標準エラーへトレースバックを出力し、返り値 `2` を返す。
- **入出力・依存関係**: `job_object.py` に依存。`tests/test_exitcode_coverage.py` により、対象 CLI スクリプト群すべてで `exitcode.normalized` が使われていることが自動検証されている。
- **独立させている理由**: 呼び出し元のシェルや自動運用スクリプトが「テストの不合格（1）」と「ツール・環境の故障（2）」を確実に区別できるようにするため。

---

### 3-4. `harness/machine.py`（ローカル固有パス解決）
- **状態区分**: 現行（土台）
- **役割**: リポジトリ外のローカル環境設定ファイル（`${local}` 変数などの実パス定義。テンプレートは [`config/machine.example.json`](../../../config/machine.example.json)）を読み込み、パス文字列内のプレースホルダを展開する。
- **主要なクラス・関数**: `MachineError`、`machine_file()`、`expand(text, mapping)`、`path(key)`、`read_json(path)`。
- **入出力・依存関係**: Python 標準ライブラリのみ。`research.py` と `agy_pinned.py` がホスト固有のディレクトリやキャッシュ位置をハードコードせずに参照するために使用する。
- **独立させている理由**: 開発者ごとのローカルファイル配置を Git 管理下の設定ファイルから完全に追い出すため。
