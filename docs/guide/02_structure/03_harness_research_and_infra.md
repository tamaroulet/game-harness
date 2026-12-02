# 03. 外部調査・前提管理・プロセス基盤（`harness/` 7 モジュール）

- **対象コミット／時点**: `origin/main`（コミット `d3aa3b6`）ベース。
- **対象範囲**: `harness/` 配下の外部調査・前提台帳検査モジュール 3 件（`research.py`・`research_verify.py`・`premises.py`）および OS・プロセス・ローカルパス基盤モジュール 4 件（`proc.py`・`job_object.py`・`exitcode.py`・`machine.py`）。
- **検証済みの事実**: 上記 7 モジュールの実装・CLI エントリーポイント、および `tests/` 内の単体テスト通過（CI で `python -m harness.premises check --strict` を必須実行）。
- **未検証・検討中の範囲**: なし（`main` に統合済みの確定基盤。ただし `research.py` の別社モデル反証段階 `agy` は、ホスト側のグローバル設定混入を防ぐコンテナ化が完了するまで運用を保留しています）。

---

## 1. なぜ外部調査検証と OS 土台モジュールが必要なのか

この 7 モジュールは、一見するとベンチマーク実行とは別の補助コードに見えますが、次の 2 つの深刻な失敗を防ぐために欠かせない土台です。

1. **AI の推測や思い込みで設計判断を誤らないため（調査・前提管理の 3 モジュール）**: 設計判断を AI が要約した不確かな記憶や古い仮説に委ねると、存在しない引用や期限切れの前提がそのまま設計を支配してしまいます。そのため、外部文献の収集（`research.py`）、LLM を介さない URL 本文と引用抜粋の機械照合（`research_verify.py`）、設計前提の台帳チェック（`premises.py`）を組み込み、CI で厳格に検査しています。
2. **Windows と Linux 間の環境差異・プロセス残留・パス漏洩を防ぐため（プロセス基盤の 4 モジュール）**: 本プロジェクトは Windows ホストで開発・管理しつつ、WSL2 や GitHub Actions の Ubuntu 上でも同じコードとテストを動かします。Windows 特有の文字化け（cp932）、親プロセス終了後にコンパイラ等の子孫プロセスが孤児として生き残る問題、ローカル PC 固有パスのリポジトリ混入を防ぐため、OS 依存処理をこの 4 モジュールへ隔離しています。

| ファイル名 | サイズ | 状態区分 | 主な責務 |
| :--- | :---: | :--- | :--- |
| [`research.py`](../../../harness/research.py) | 20,089 B | **現行（運用基盤）** | 外部調査キュー実行、調査役 CLI 呼び出し、出典照合の連携、Markdown/JSON 記録出力 |
| [`research_verify.py`](../../../harness/research_verify.py) | 4,591 B | **現行（運用基盤）** | 調査結果の出典 URL を実際に HTTP 取得し、引用抜粋が本文に実在するか機械照合 |
| [`premises.py`](../../../harness/premises.py) | 6,910 B | **現行（CI 必須）** | [`docs/design/premises.yaml`](../../../docs/design/premises.yaml) のスキーマ・出典強度・再確認期限（`recheck_by`）の検査 |
| [`proc.py`](../../../harness/proc.py) | 3,788 B | **現行（土台）** | UTF-8 強制・タイムアウト付きサブプロセス起動・CLI 実行パス解決 |
| [`job_object.py`](../../../harness/job_object.py) | 4,689 B | **現行（土台）** | Windows Job Object（`KILL_ON_JOB_CLOSE`）による子孫プロセスツリー全体の確実な強制終了 |
| [`exitcode.py`](../../../harness/exitcode.py) | 1,405 B | **現行（土台）** | CLI スクリプト終了コードの 3 値（`0` 正常 / `1` 不合格 / `2` 環境異常）正規化 |
| [`machine.py`](../../../harness/machine.py) | 3,103 B | **現行（土台）** | リポジトリ外のローカル環境設定ファイル（`machine.json`）からの固有パス展開 |

---

## 2. 外部調査・前提管理モジュールの詳細

### 2-1. `harness/research.py`（外部調査の実行管理）
- **なぜ独立させているか**: 調査の問い・実行モデル・出力スキーマ・出典検証を一連の自動処理手順として固定し、根拠の曖昧な技術判断を排除するためです。
- **主要な機能・関数**:
  - `load_config` / `read_question` / `question_problems`: [`config/research.json`](../../../config/research.json) を読み込み、調査クエリ文書（[`docs/design/research_protocol.md`](../../../docs/design/research_protocol.md) 準拠）の必須見出しを検査します。
  - `build_prompt` / `call` / `extract_json` / `shape_problems`: [`config/research_instruction.md`](../../../config/research_instruction.md) と質問を結合して CLI（`claude`・`claude-deep`・`agy`）を呼び出し、出力が [`config/research_schema.json`](../../../config/research_schema.json) の形式（主張 ID・出典 URL・引用抜粋・出典階層 `primary/secondary/community` 等）を満たすか検査します。
  - `record` / `ask` / `enqueue` / `run_queue` / `build_index`: 単発調査（`ask`）、キュー投入（`enqueue`）、キュー実行（`run_queue`）、索引生成を担います。内部事情を含み得る生ログやキューは `${local}`（リポジトリ外）に置き、公開可能な検証済み記録のみを `docs/research/` へ保存します。
- **依存関係**: `agent_cli`・`agy_pinned`・`agy_stream`・`exitcode`・`machine`・`model_pin`・`proc`・`research_verify` に依存します。

### 2-2. `harness/research_verify.py`（出典抜粋の機械照合器）
- **なぜ独立させているか**: AI による出典 URL の捏造や引用抜粋の勝手な言い換えを、別の AI ではなく決定論的な HTTP 取得とテキスト一致検査で確実に弾くためです。
- **主要なクラス・関数**:
  - `_Text(HTMLParser)` / `html_text(raw)`: HTML ページから `<script>`・`<style>` 等の非本文要素を除外し、本文テキストのみを抽出します。
  - `normalize(text)`: NFKC 正規化、空白文字統一、大文字・小文字やダッシュ・引用符揺れを揃える前処理です。
  - `fetch(url, timeout=...)` / `verify(claim, ...)` / `verify_all(claims, ...)`: 出典 URL にアクセスして取得本文と照合し、`verified`（本文中に実在）・`quote_not_found`（抜粋不一致）・`unreachable`（取得不可）・`no_source`（URL 等欠損）を付与します。
- **依存関係**: Python 標準ライブラリ（`html.parser`, `urllib.request`, `unicodedata`, `hashlib`）のみに依存します。

### 2-3. `harness/premises.py`（前提台帳の検証器）
- **なぜ独立させているか**: 一度仮置きした根拠の薄い前提や古くなった計測前提が、確認されないまま設計を支配し続けることを CI レベルで防ぐためです。
- **主要な関数**:
  - `problems(state)`: 前提レコード ID の形式（`P-`＋3 桁数字の連番形式）や重複、必須項目（`text`・`kind`・`basis`・`checked_at`・`recheck_by`・`used_by`）の欠損、`kind` が `research` の場合の参照形式を検査します。
  - `load_claims(records)` / `weak(state, claims)`: `kind == "research"` の前提について、参照先の主張が `docs/research/R-*.json` に実在し、`verified` 済みかつ `primary` または `secondary` 階層で、`vendor_claim`（提供元自身の宣伝主張）でない出典が **2 つ以上の独立したドメイン** から得られているか検査し、不足していれば弱い前提として報告します。
  - `expired(state, today)`: 再確認期限（`recheck_by`）を過ぎた前提を検出します。
  - `main()`: `python -m harness.premises check --strict` で実行され、`--strict` 指定時は形式誤りだけでなく弱い前提や期限切れ前提があっても終了コード `1` を返し、CI を落とします。
- **依存関係**: `pyyaml`（外部依存パッケージ）と `exitcode` に依存します。

---

## 3. プロセス・OS・環境吸収モジュールの詳細

### 3-1. `harness/proc.py`（サブプロセス起動基盤）
- **なぜ独立させているか**: Windows 上の Python サブプロセス実行で起きやすい文字コード化け（cp932）と、タイムアウト時に途中出力が失われる問題を一箇所で解決するためです。
- **主要な関数**: `decoded`（UTF-8 置換デコード）、`run`（`PYTHONUTF8=1`・`PYTHONIOENCODING=utf-8` を付与し、`job_object.Child` でタイムアウト時も子孫プロセスを終了しつつ途中までの標準出力・標準エラーを回収）、`resolve_cli`（Windows の `.cmd`・`.bat` 補助スクリプト［ラッパー］を含む実行パス解決）。
- **依存関係**: `job_object` に依存し、`research.py` および単体テストが利用します。

### 3-2. `harness/job_object.py`（Windows プロセスツリー制御）
- **なぜ独立させているか**: Windows で外部 CLI やコンパイラ等を起動した際、タイムアウトで親プロセスだけを強制終了すると孫プロセスが生き残ってファイルロックや CPU 占有を起こします。Win32 API の Job Object 制御を 1 ファイルへ隔離することで、Windows ではプロセスツリー全体を一括終了させ、Linux CI 上でも安全な無操作（no-op）としてそのままテスト・実行できるようにしています。
- **主要なクラス・関数**: `supported` / `open_job` / `assign` / `close`（`ctypes` 経由で `kernel32.dll` の `KILL_ON_JOB_CLOSE` を設定）、`ensure_self_job`、`Child`（`subprocess.Popen` を包む管理クラスおよび `kill_tree()`）。
- **依存関係**: `ctypes`・`subprocess` のみ。`proc.py` と `exitcode.py` から使用されます。

### 3-3. `harness/exitcode.py`（終了コード正規化）
- **なぜ独立させているか**: 自動実行スクリプトやテスト実行プログラムから CLI を呼び出した際、条件不合格（終了コード `1`）と未捕捉例外や設定不備などの環境異常（終了コード `2`）を確実に区別できるようにするためです。
- **主要な関数**: `normalized(fn, *args, **kwargs)`。文字列メッセージ付き `SystemExit` や予期しない例外を捕捉するとトレースバックを表示し、終了コード `2` を返します（`tests/test_exitcode_coverage.py` が各 CLI モジュールでの利用漏れを AST で検査しています）。
- **依存関係**: `job_object` に依存します。

### 3-4. `harness/machine.py`（ローカル固有パス解決）
- **なぜ独立させているか**: 各開発者の PC 固有のディレクトリパスや非公開領域の位置を Git 管理下の設定ファイルへ書き込まずに展開できるようにするためです。
- **役割・主要な要素**: リポジトリ外のローカル環境設定ファイル（テンプレートは [`config/machine.example.json`](../../../config/machine.example.json)）から `${local}` 等の変数展開を行う `MachineError`・`machine_file`・`expand`・`path`・`read_json` を提供します。
- **依存関係**: 標準ライブラリのみ。`research.py` と `agy_pinned.py` から利用されます。
