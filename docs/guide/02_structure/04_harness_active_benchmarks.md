# `harness/` 詳細解説（3）：現行ベンチマーク実行系・アダプタと今後の接続

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点。保全中の試作群は Draft PR `game-harness#400`）
- **対象範囲**: Multi-step SWE 実行系 3 モジュール（`ms_run.py`, `ms_adapter.py`, `ms_watch.py`）、未実装の CaP-X・Unity 接続インターフェース設計、および Draft PR `game-harness#400` に保全中の試作モジュール群の概要
- **検証済みの事実**: `main` 内の `ms_run.py`・`ms_adapter.py`・`ms_watch.py` の全実装と単体テスト通過、正解パッチ通し検証（18/18 段合格）、およびベースライン実測（1/18）での無異常稼働確認
- **未検証・検討中の範囲**: Draft PR `game-harness#400` 内の汎用第 1 関門（`ms_gate.py`）・上流台帳生成器（`ms_ledger.py`）・重装第 2 関門（`ms_second.py`）・再生ツール（`ms_replay.py`）の統合（第 2 関門の誤検出により設計再構成中）、ならびに CaP-X アダプタと Unity アダプタの実装

---

## 1. モジュール一覧（概要）

**概要**: `main` に存在する現行のベンチマーク実行系は、第 1 走者である **Multi-step SWE** の実行・検証・監視を担う 3 ファイルで構成されています。第 2 走者（CaP-X）および Phase 2（Unity）は、ここに示した制御核・アダプタ契約をそのまま踏襲して後続フェーズで実装される設計です。

| ファイル名 | サイズ | 状態区分 | 責務の要約 |
| :--- | :---: | :--- | :--- |
| [`ms_run.py`](../../../harness/ms_run.py) | 29,017 B | **現行（主力実行口）** | Multi-step SWE 課題の読み込み、コンテナ準備・多段ループ制御、公式採点コンテナによる評価・結果保存 |
| [`ms_adapter.py`](../../../harness/ms_adapter.py) | 25,147 B | **現行（実行アダプタ）** | `core.py` が要求する `verify`・変更追跡・ファイル保護・引き継ぎ書き出しの具体実装 |
| [`ms_watch.py`](../../../harness/ms_watch.py) | 6,898 B | **現行（リソース監視）** | WSL2 の空きメモリ・Docker ディスク残量を定期監視し、枯渇寸前にコンテナ内エージェントのみ停止 |

---

## 2. 現行 Multi-step SWE 実行系モジュールの詳細

### 2-1. `harness/ms_run.py`（Multi-step SWE 実行口）
- **状態区分**: 現行（主力実行モジュール）
- **役割**: Harbor 形式の連続多段タスク（`task.toml` と `steps/<step>/` 構成）を `docker compose` に頼らず Python から直接制御し、共通隔離層（`sandbox.py`, `agy_port.py`）と制御核（`core.Chain`）を組み合わせて全段階を順番に実行・採点する。
- **主要なコマンド（サブコマンド）**:
  - `check`: 指定された dev 課題の `task.toml` 整合性、イメージ存在・SHA-256 一致、プロキシ・ネットワーク環境を事前確認する。
  - `run`: 指定された比較条件（`--cond`: `H0_fresh`, `H0_continue`, `H_continue`, `H_handoff`）で対象課題を実行し、段階ごとの詳細ログ・採点結果・トークン消費・利用枠記録を `record.json` として出力する。`--fake` でモックエージェント検証、`--fake-oracle` で各段階に公式正解スクリプト（`solve.sh`）を適用する 0 クォータ疎通検証ができる。
- **主要なクラス・関数**:
  - `load_config` / `require_dev` / `condition`: `config/ms_run.json` を読み込み、`dev_tasks` 以外の課題（未開封 held-out 課題）を即座に拒否する（`phase1_dev.NotDevError`）。比較条件パラメータの妥当性も検証する。
  - `read_task`: 課題ディレクトリの `task.toml` から CPU・メモリ上限（`mem_cap_mb=12288` で上限カット）、`artifacts.exclude`、各段階の指示文・`setup.sh` 有無・タイムアウト値・ファイル SHA-256 を読み込む。
  - `gate_checks` / `step_unit`: `config/ms_run.json` の `gate` 定義から `core.Check` リストを生成し、各段階を `core.Unit` に変換する（※`main` ブランチ時点では段階の指示書全体を 1 つの要件 `"S"` とする仮台帳を生成しており、詳細な上流要件分割の置換が後続課題となっている）。
  - `OraclePort`: `--fake-oracle` 実行時に `agy_port` の代わりに動作し、コンテナ内へ公式の `solve.sh` を注入実行して偽 `Turn` を返すテスト用ポート。
  - `check_image` / `give_app` / `root_paths`: 課題イメージのハッシュ固定照合、段階初期化後の `/app` 所有権（`uid 1000`）付与、Go キャッシュ等の `/root` 配下環境変数の書き込み可能領域化を行う。
  - `run_tokens` / `run_limit` / `weekly` / `used_pt`: 実験単体のトークン上限（`12,000,000`）・時間上限（`172,800` 秒）判定と利用枠減少分の記録。
- **入出力・依存関係**: `agy_port`, `agy_quota`, `core`, `exitcode`, `model_pin`, `ms_adapter`, `phase1_dev`, `sandbox` に依存。
- **独立させている理由**: ベンチマーク固有のデータ形式（`task.toml`、公式採点用 `tests/Dockerfile`、成果物 `tar` 展開）の知識をすべてここに集約し、`core.py` や `sandbox.py` へ漏らさないため。

---

### 2-2. `harness/ms_adapter.py`（Multi-step SWE アダプタ）
- **状態区分**: 現行（実行アダプタ）
- **役割**: 制御核 `core.py` が呼び出す `verify(checks)` および任意の拡張口（`begin_unit`, `fingerprint`, `changes`, `guard`, `checkpoint`, `restore`, `write_handoff`）を、Docker コンテナ上の `/app` 作業ディレクトリに対して実装する。なお、ファイルサイズ上限（46,080 バイト）遵守のため、2026 年 11 月 27 日に `ms_run.py` から分離された。
- **主要な関数・定数**:
  - `HARNESS_FILES`: `("WORKSPACE_HANDOFF.md", "harness_progress.json")`。ハーネスが作業場へ書き込むファイル名であり、変更検知ハッシュ（`fingerprint`）や公式採点用アーカイブ作成時の除外対象とする。
  - `SKIP_DIRS`: `.git`, `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`。
  - `safe_extract(tar_bytes, dest)`: Python `tarfile` の `filter="data"` により、シンボリックリンク脱出や絶対パス展開を防止して安全にアーカイブを展開する。
  - `parse_manifest` / `manifest_digest` / `diff_manifest`: コンテナ内 `/app` 全ファイルの `sha256sum` 一覧を解析し、段階開始時からの追加・変更・削除ファイルを正確に特定する。
  - `PYFLAKES_SCRIPT` / `parse_pyflakes`: コンテナにパッケージを追加せずホスト側から作業場コピーへ `pyflakes` を当て、`UndefinedName`・`UndefinedExport`・`UndefinedLocal`・構文エラーのみを抽出する（未使用 import 等は無視）。深い AST での再帰上限回避のため 512 MB スタックのスレッドで実行する。
  - `parse_pytest` / `split_preexisting`: `pytest -rA` 出力を項目単位に解析し、段階開始時点で既に落ちていた項目や収集失敗ファイル（`base_failed`）を除外して「新しく落ちた項目のみ」を差し戻し対象にする。
  - `expand(target, changed)`: Go テスト等のコマンド引数内の `{changed:GLOB}` や `{changed_dirs:GLOB}` を実際に変更されたファイル・ディレクトリへ展開する。変更該当なしなら実行をスキップして合格扱いとする。
- **主要なクラス**:
  - `InfraError(RuntimeError)`: コンテナ停止や `pytest` 不在など測定基盤側の故障を表す例外。
  - `MsAdapter`: `KINDS = ("pyflakes_diff", "pytest", "cmd", "protect")` をサポート。
    - `begin_unit(unit)`: 単位の開始時に初期ファイルマニフェストを記録し、既存のテストファイル群の事前実行結果（`base_failed`）と初期 `pyflakes` 検出数（`base_flakes`）をスナップショットとして取得する。
    - `verify(checks)`: 上記スナップショットとの差分評価により、`pyflakes_diff`（新規未定義名・構文エラー）、`pytest`（新規・変更テストファイルまたは積み上げ済み非退行項目の項目単位実行。タイムアウトは `fail`、ツール欠損は `infra`）、`cmd`（シェルコマンド実行）、`protect`（保護対象テストファイルの SHA-256 改変検知）を判定して `core.CheckResult` リストを返す。
- **入出力・依存関係**: `core`, `sandbox` に依存し、`ms_run.py` からインスタンス化されて `core.Chain` に渡される。
- **独立させている理由**: 制御核 `core.py` が要求する「言語や環境に依存しない抽象検査インターフェース」を具体化する境界層であり、同時に「段階開始時との差分のみを評価する」公平・低誤検出ロジックを閉じ込めるため。

---

### 2-3. `harness/ms_watch.py`（WSL リソース安全監視）
- **状態区分**: 現行（安全監視）
- **役割**: `ms_run.py` の長時間実行と並行して WSL ホスト側で起動し、WSL の利用可能メモリ（`MemAvailable`）と Docker 領域のディスク空き容量を監視する。下限を下回った場合のみ、対象コンテナ内の `agy` プロセスを `kill -9` で停止させ、ホスト全体のハングや OOM（メモリ枯渇）を防ぐ。
- **主要な関数**: `mem_available_mib()`, `disk_free_mib()`, `stats()`（`docker stats` 取得）, `stop_reasons()`, `kill_agy(prefix)`, `main()`。
- **設計上の制約**: 利用枠（クォータ）監視や採点コンテナの停止は行わない（後片付けは実行口の `finally` ブロックが担う）。完了判定ファイル（`--until` で指定する `record.json`）が生成された時点でサマリ JSON を出力して正常終了する。
- **独立させている理由**: 実験本体がメモリ暴走で応答不能になっても、独立プロセスから確実にエージェント暴走のみを遮断できるフェイルセーフとするため。

---

## 3. 【試作保全中】Draft PR `game-harness#400` に含まれる関連モジュール群

現在設計見直し中のため `main` には統合せず、Draft PR `game-harness#400`（ブランチ `exp/phase1-s3b-prototype`）に保全されている試作モジュール群の概要は以下のとおりです。

| モジュール / ファイル | 役割と現状 |
| :--- | :--- |
| **`harness/ms_gate.py`**（新規） | 課題名ごとの設定ハードコードを廃止し、対象ディレクトリ内のビルド定義（`go.mod`, `Cargo.toml`, `CMakeLists.txt`, `pom.xml`, `build.gradle`, `Makefile`, `pyproject.toml`）を自動検出して汎用第 1 関門コマンドを生成するモジュール。未開封 12 題対応のために作成済み。 |
| **`harness/ms_ledger.py`**（新規）＋ `config/ms_ledger_prompt.md` | Multi-step SWE の各段階仕様書から要件台帳 JSON を生成する上流モジュール。設計見直しにより、行番号単位の厳格な ID 照合・機械補完を簡素化する方針を検討中。 |
| **`harness/ms_second.py`**（新規）＋ `config/ms_verifier_prompt.md` | 第 1 関門通過時のコンテナを `docker commit` し、独立コンテナ内で最大 30 本の検証スクリプトを生成する第 2 関門の初回試作。`pandas` 1〜3 段の実測で誤検出 3/3 段・高コストが判明し停止中。 |
| **`harness/ms_replay.py`**（新規） | 過去のベースライン成果物および正解パッチに対して第 1・第 2 関門をオフライン再生し、誤検出率・見抜き率・段階跨ぎ誤報率を集計する評価ツール。 |
| **`harness/core.py` / `ms_adapter.py` / `ms_run.py` 差分** | 引き継ぎファイル名衝突回避（`HARNESS_HANDOFF.md`）、第 1 関門初回通過時スナップショット保存（`first_pass`）、第 2 関門検査の積み上げ切り替え（`second_stack`: `regress` vs `record`）、および `settings_lock` によるドラフト設定の誤実行防止機構。 |

---

## 4. 【未実装】今後の拡張予定アダプタ（CaP-X および Unity）

Phase 1 後半および Phase 2 では、制御核 `core.py` を無改変のまま以下の 2 つの実行環境アダプタを新規追加する計画となっています（いずれも未実装）。

1. **CaP-X アダプタ（Phase 1 第 2 走者）**:
   - Minimal プロファイル（CPU のみ・状態 API）＋ 2 行シード修正のラッパー経由で Robosuite / LIBERO-PRO タスクを起動し、物理シミュレーション上の決定論的不変条件（物体干渉・接地・保存則・停滞検知）を第 2 関門として `core.py` に接続する。
2. **Unity 実戦アダプタ（Phase 2 本番基盤、[`design_unity.md`](../../v4/design_unity.md) 第 9 節）**:
   - WSL コンテナ内の実装エージェントと Windows ホスト側の Unity クローンを橋渡しし、Pure C# 層の `.NET` 高速ビルド・テスト、Unity バッチモード（または `Unity CLI 1.0`）によるコンパイル・`.meta` GUID 非破壊・Missing Script 検出・EditMode/PlayMode 不変条件検査を `verify(checks)` として実装する。
