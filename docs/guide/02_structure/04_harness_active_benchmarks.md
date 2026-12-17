# 04. 現行ベンチマーク実行系・アダプタと今後の接続（`harness/` 3 モジュール）

- **対象コミット／時点**: 2026-12-16（検証完了・アーカイブ時点）。
- **対象範囲**: `main` に収録されている Multi-step SWE 実行・アダプタ・監視の 3 モジュール（`ms_run.py`・`ms_adapter.py`・`ms_watch.py`）、過去の試作ブランチ（`game-harness#400`）の構成、および 12 月本戦でローカル実装した物理ベンチアダプタ・Unity 接続構想。
- **検証済みの事実**: `ms_run.py`・`ms_adapter.py`・`ms_watch.py` の実実装、単体テスト通過、正解パッチ通し検証（18 段階全段合格）、および 11 月・12 月の基準測定（環境異常ゼロ）。
- **12 月本戦コードとの境界**: 12 月本戦で使用した `ClaudePort`（PR `game-harness#402`）・5 系統ハーネス検証モジュール・物理ベンチアダプタ群（`CaP-X`・`GameLogicBench`・`PACE-Bench`・`RSI-PDEBench`）は、`harness/core.py`（無改変）を呼び出す外付け実験コードとしてローカル環境のみで実行し、`main` には収録していません。

---

## 1. なぜ実行系を実行口・アダプタ・リソース監視の 3 つに分けるのか

Multi-step SWE のような多段階ベンチマークを安定して実行し、なおかつ制御核 `core.py` をベンチマーク固有の事情を含まない汎用部品に保つため、実行系は次の 3 つの役割に分けられています。

1. **進行管理と採点接続（`ms_run.py`）**: 課題ファイル（`task.toml` 等）の読み込み、隔離コンテナ準備、各段階の進行ループ、および公式採点コンテナでの評価はベンチマーク固有の処理であるため、`ms_run.py` に集約します。
2. **段階開始時との差分判定（`ms_adapter.py`）**: 段階開始前から壊れていたテストや既存コードの警告まで AI の失敗として差し戻してしまうと、正しい実装が止まり実験になりません。そのため、`core.py` が要求する検査インターフェース `verify(checks)` の裏側で段階開始時からの差分だけを見るロジックを `ms_adapter.py` に分離しています（ファイルサイズ上限 46,080 バイトを守るため `ms_run.py` から分離）。
3. **ホスト環境を守る独立監視（`ms_watch.py`）**: AI やビルド処理が暴走して WSL2 全体のメモリやディスクが枯渇すると、実験実行プログラム本体ごとハングして終了処理ができなくなります。そのため独立した別プロセスとしてホスト資源を見張る監視役を分離しています。

| ファイル名 | サイズ | 状態区分 | 主な責務 |
| :--- | :---: | :--- | :--- |
| [`ms_run.py`](../../../harness/ms_run.py) | 29,017 B | **現行（主力実行口）** | Multi-step SWE 課題読み込み、コンテナ準備・多段進行、公式採点コンテナ評価・結果記録 |
| [`ms_adapter.py`](../../../harness/ms_adapter.py) | 25,147 B | **現行（実行アダプタ）** | `core.py` が呼ぶ `verify`・変更追跡・ファイル保護・引き継ぎ書き出しの具体実装 |
| [`ms_watch.py`](../../../harness/ms_watch.py) | 6,898 B | **現行（リソース監視）** | WSL2 の空きメモリ・Docker ディスク残量を監視し、枯渇寸前に実装コンテナ内 `agy` を停止 |

---

## 2. 現行 Multi-step SWE 実行系モジュールの詳細

### 2-1. `harness/ms_run.py`（Multi-step SWE 実行口）
- **なぜ独立させているか**: Harbor 形式の多段タスク構造（`task.toml`・`steps/<k>/`・公式採点コンテナ）に関する知識をすべて引き受け、`core.py` や `sandbox.py` へベンチマーク固有の前提を漏らさないためです。
- **主要なコマンド（サブコマンド）**:
  - `check`: 指定された開発用課題の `task.toml` 整合性、Docker イメージ存在と SHA-256 ハッシュ一致、プロキシ・ネットワーク環境を事前点検します。
  - `run`: 指定比較条件（`--cond`: `H0_fresh`・`H0_continue`・`H_continue`・`H_handoff`）で課題を実行し、段階ごとの結果・トークン消費・利用枠記録を `record.json` に保存します。`--fake` でモックエージェントを使った配線疎通、`--fake-oracle` で各段階の公式正解スクリプト（`solve.sh`）を流し込むトークン消費ゼロの実動確認が行えます。
- **主要なクラス・関数**:
  - `load_config` / `require_dev` / `condition`: [`config/ms_run.json`](../../../config/ms_run.json) を読み込み、`dev_tasks` 一覧以外の課題（未開封の評価用課題等）が指定された場合は `phase1_dev.NotDevError` で即座に拒否します。
  - `read_task`: `task.toml` から CPU 数・メモリ上限（ホスト保護のため `mem_cap_mb=12288` で 12 GiB 以下に切り詰め）、除外設定、各段階の指示文・`setup.sh` 有無・制限時間・テストファイルの SHA-256 を取得します。
  - `gate_checks` / `step_unit`: 設定から第 1 関門の `core.Check` リストを生成し、各段階を `core.Unit` に組み立てます（現在の `main` では段階指示書全体を単一の仮要件とする単純構成になっており、仕様項目への分解が次段階の改善対象です）。
  - `OraclePort`: `--fake-oracle` 実行時に `agy_port` の代わりに公式 `solve.sh` をコンテナ内で実行してモックの `Turn` を返す検証用クラス。
  - `check_image` / `give_app` / `root_paths`: ベースイメージのハッシュ固定照合、段階開始時の `/app` 所有権（`uid 1000`）付与、イメージ内環境変数が指す `/root` 配下のキャッシュ領域（例: Go の `GOCACHE`）の権限準備を行います。
  - `run_tokens` / `run_limit` / `weekly` / `used_pt`: 実験単体の非キャッシュ消費上限（1,200 万トークン）・時間上限（172,800 秒）の監視と利用枠消費量の記録を担います。
- **依存関係**: `agy_port`・`agy_quota`・`core`・`exitcode`・`model_pin`・`ms_adapter`・`phase1_dev`（`NotDevError` を利用）・`sandbox` に依存します。

### 2-2. `harness/ms_adapter.py`（Multi-step SWE 実行アダプタ）
- **なぜ独立させているか**: コンテナ内の `/app` 作業場に対する差分検出やテスト出力の解釈という重い具体処理を `core.py` の抽象契約（`verify(checks)` 等）の背後に隠し、将来別の言語や Unity へ差し替えられるようにするためです。
- **主要な関数・定数**:
  - `HARNESS_FILES`: `("WORKSPACE_HANDOFF.md", "harness_progress.json")`。ハーネスが作業場へ置く制御用ファイル名であり、変更ハッシュ計算や採点時コピーからの除外対象として扱います（なお課題同梱の同名ファイルとの衝突回避が次期修正点として特定済みです）。
  - `SKIP_DIRS`: `.git`・`__pycache__`・`.pytest_cache`・`.mypy_cache`・`.ruff_cache`。
  - `safe_extract(tar_bytes, dest)`: Python `tarfile` の `filter="data"` により、シンボリックリンク脱出や絶対パス上書きを防ぎながら成果物アーカイブを展開します。
  - `parse_manifest` / `manifest_digest` / `diff_manifest`: コンテナ内全ファイルの `sha256sum` 一覧を比較し、段階開始時から追加・変更・削除されたファイルを正確に特定します。
  - `PYFLAKES_SCRIPT` / `parse_pyflakes`: コンテナ内にツールを追加せず、ホスト側から作業場コピーへ `pyflakes` を当て、`UndefinedName`・`UndefinedExport`・`UndefinedLocal`・構文エラーのみを抽出します（未使用 import 等は無視し、深い AST 解析の再帰上限対策として専用スタック付きスレッドで実行します）。
  - `parse_pytest` / `split_preexisting`: `pytest -rA` の出力をテスト項目単位で解析し、段階開始時点で既に落ちていた項目や収集失敗ファイル（`base_failed`）を除外して新しく落ちた項目だけを返します。
  - `expand(target, changed)`: Go テスト等のコマンド引数にある `{changed:GLOB}`・`{changed_dirs:GLOB}` を変更ファイル・ディレクトリへ展開します。変更対象がなければ実行をスキップして合格扱いにします。
- **主要なクラス**:
  - `InfraError(RuntimeError)`: コンテナ停止や必須ツール不在など測定系の故障を表す例外。
  - `MsAdapter`: `pyflakes_diff`・`pytest`・`cmd`・`protect` の 4 種類の検査を実行します。`begin_unit(unit)` で初期ファイル一覧・初期 `pyflakes` 件数・既存テストの事前失敗一覧を記録し、`verify(checks)` でその差分のみを判定して `core.CheckResult` リストを返します。
- **依存関係**: `core` と `sandbox` に依存し、`ms_run.py` から生成されて `core.Chain` に渡されます。

### 2-3. `harness/ms_watch.py`（WSL リソース安全監視）
- **なぜ独立させているか**: 実験実行プロセスと独立してホスト側の空きメモリとディスク残量を 5 秒ごとに監視し、枯渇寸前になった瞬間に実装コンテナ内の `agy` プロセスだけを `kill -9` で停止して WSL2 全体の凍結や OOM（メモリ枯渇強制終了）を防ぐためです。
- **主要な関数と設計上の制約**: `mem_available_mib`・`disk_free_mib`・`stats`（`docker stats` 取得）・`stop_reasons`（欠損値 `None` では誤停止しない設計）・`kill_agy`・`main`。利用枠監視や採点コンテナの後始末は行いません（後片付けは実行口の `finally` が担当します）。また `--until` には監視終了の合図となるファイルパスを渡します（既定説明の `record.json` は `ms_run.py` が段階ごとに逐次書き出すため、複数段階を通す運用では実行完了後に作られる完了印ファイルを指定します）。
- **依存関係**: `exitcode` に依存します。

---

## 3. 試作履歴（クローズ済み Draft PR `game-harness#400`）の関連モジュール群

11 月末の重い第 2 関門試作は 3/3 偽陽性で停止し `main` には統合せず、PR `game-harness#400`（ブランチ `exp/phase1-s3b-prototype`）の履歴として保全しています。概要は次のとおりです。

| モジュール / ファイル | 役割と現状 |
| :--- | :--- |
| `harness/ms_gate.py`（新規） | 課題名ごとの固定設定を廃し、コンテナ内のビルド設定ファイル（`go.mod`・`Cargo.toml`・`CMakeLists.txt`・`pom.xml`・`build.gradle`・`Makefile`・`pyproject.toml`）を自動認識して汎用第 1 関門の命令を組み立てる試作モジュール（未開封 12 題対応用）。 |
| `harness/ms_ledger.py`（新規）＋ `config/ms_ledger_prompt.md` | 段階指示書から構造化された要件台帳 JSON を生成する上流モジュール。設計見直しにより、行範囲 ID 照合や機械補完を簡素化する方針を検討中。 |
| `harness/ms_second.py`（新規）＋ `config/ms_verifier_prompt.md` | 第 1 関門通過時のコンテナ状態を複製し、独立コンテナ内の検証役が最大 30 本の検査スクリプトを作成する重い第 2 関門の初回試作。`pandas` 1〜3 段階で 3/3 誤検出・高コストとなり停止・見直し中。 |
| `harness/ms_replay.py`（新規） | 過去の基準測定成果物とオラクル（正解実装）に対して第 1・第 2 関門をオフラインで再適用し、誤検出率・検出率・他段階波及誤報を集計する評価スクリプト。 |
| `harness/core.py`・`ms_adapter.py`・`ms_run.py` 差分 | 課題同梱の `WORKSPACE_HANDOFF.md` との名前衝突を避ける `HARNESS_HANDOFF.md` 引数化、第 1 関門初回通過時スナップショット保存、第 2 関門の記録モード切り替え、および未確定設定の誤実行を防ぐ `settings_lock` 機構。 |

---

## 4. 【未実装】今後の拡張予定アダプタ（CaP-X および Unity）

Phase 1 後半および Phase 2 では、制御核 `core.py` を書き直さずに次の 2 つの実行アダプタを追加する計画です（いずれも `main` では未実装）。

1. **CaP-X アダプタ（Phase 1 後半：3D 物理・空間制御）**: CPU のみの Minimal 構成・状態 API・2 行の乱数初期化を行う起動仲介プログラムを介して Robosuite / LIBERO-PRO タスクを実行し、物体干渉・接地・保存則・停滞検知などの物理不変条件を第 2 関門として `core.py` へ接続します。
2. **Unity アダプタ構想（旧設計 [`design_unity.md`](https://github.com/tamaroulet/game-harness/blob/53352cb/docs/v4/design_unity.md)、未実装・構想保全）**: コンテナ内の AI と Windows ホスト側の Unity クローンを分離したまま連携させ、Scene/Prefab の YAML 直接編集を禁止した上で、純粋な C# 層の `.NET` 高速ビルド・単体テスト、Unity バッチモード（または `Unity CLI 1.0`）でのコンパイル、`.meta` GUID 非破壊、Missing Script 検出、EditMode / PlayMode 検査を `verify(checks)` として実装する設計としていました。
