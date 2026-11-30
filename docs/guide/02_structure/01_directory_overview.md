# リポジトリ全体のディレクトリ構成と責務分離の設計

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点。保全中の試作群は Draft PR `game-harness#400`）
- **対象範囲**: リポジトリのトップディレクトリ構成（全 141 追跡ファイル）、モジュール間の依存方向と責務分離の原則、およびリポジトリ外に分離されているローカル運用領域の役割
- **検証済みの事実**: `main` ブランチ `d3aa3b6` 時点の `git ls-files` 全 141 ファイルの配置、役割、および依存関係（[`README.md`](../../../README.md)、[`design.md`](../../v4/design.md) 第 5 節・第 10 節）
- **未検証・検討中の範囲**: Draft PR `game-harness#400` 内の新規・変更ファイル（汎用第 1 関門モジュール・上流台帳生成器・第 2 関門試作モジュール等）は現在設計見直し中であり、`main` には未統合

---

## 1. トップディレクトリ構成（概要）

**概要**: `game-harness` リポジトリ（`main` `d3aa3b6` 時点で全 141 ファイル）は、役割と変更頻度に応じて 5 つのトップディレクトリ（`.github/`、`.claude/`、`config/`、`docs/`、`harness/`、`tests/` ※設定ディレクトリ含む 6 フォルダ＋ルートファイル 5 件）に整理されています。過去の v1〜v3 で肥大化していた自作ベンチマークや管理用スクリプトはタグ `archive/pre-v4` に退避され、`main` には v4 の比較実験と実戦接続に必要な最小限の部品だけが残されています。

| パス | 追跡ファイル数 | 主な役割 | 詳細ファイル |
| :--- | :---: | :--- | :--- |
| **`harness/`** | 29 | ハーネスの制御核、サンドボックス隔離、エージェント実行口、ベンチマークアダプタ、外部調査・前提検査、プロセス制御基盤 | `02_` 〜 `05_harness_*.md` |
| **`config/`** | 20 | 隔離環境・プロキシ・遮断フック、エージェント設定、ベンチマーク別実行設定、外部調査設定、高リスクパス定義 | [`06_config_github_and_root.md`](06_config_github_and_root.md) |
| **`docs/`** | 47 | v4 の 3 層仕様書（憲章・設計・実験計画）、過去ベンチ記録アーカイブ、外部調査の出典検証記録、前提台帳 | [`07_docs_inventory.md`](07_docs_inventory.md) |
| **`tests/`** | 34 | 制御核・実行口・隔離基盤・調査検証・承認ゲートの単体テストおよびフィクスチャ | [`08_tests_inventory.md`](08_tests_inventory.md) |
| **`.github/`** | 5 | GitHub Actions ワークフロー（テスト CI・承認ゲート）およびブランチ保護ルール定義 | [`06_config_github_and_root.md`](06_config_github_and_root.md) |
| **`.claude/` ＋ ルート** | 6 | リポジトリ作業規約（`CLAUDE.md`）、入口文書（`README.md`）、依存固定（`requirements.lock`）、Git 設定等 | [`06_config_github_and_root.md`](06_config_github_and_root.md) |
| **合計** | **141** | — | — |

---

## 2. 責務分離（局在化）の 5 つの設計原則

**概要**: なぜ 1 つの巨大なスクリプトにまとめず、モジュール群を細かく切り分けているのか。その理由は「将来の Unity 実戦開発への無改変持ち込み」「公平な実験境界の強制」「過去の再現記録と現行機能の混在防止」という 5 つの境界ルールにあります。

### 原則 1：制御核は「環境」と「モデル」を一切知らない
- [`harness/core.py`](../../../harness/core.py) は、要件台帳の状態遷移、テスト合否判定、再試行ループ、非退行検査の積み上げ、停止判定（`H_stop_1`）といった純粋な制御ロジックのみを持ちます。
- Docker コマンド、Linux/Windows のファイルパス、特定のプログラミング言語のビルドコマンド、特定の AI CLI の引数仕様は一切持ちません。環境や言語の違いはすべてアダプタ層（`harness/ms_adapter.py` 等）に閉じ込め、AI CLI の呼び出し仕様は実行口（`harness/agy_port.py`）に閉じ込めることで、制御核を無改変のまま Multi-step SWE から CaP-X、さらに Phase 2 の Unity 実戦基盤へ流用できる構造としています。

### 原則 2：ベンチマーク非依存の共通層とベンチマーク固有層の分離
- Docker 内部ネットワーク、許可リストプロキシ（`tinyproxy`）、非 root 実行、`PreToolUse` フックによるツール遮断、利用枠（クォータ）チェック、ストリーム JSON 解析、モデル名一致検証（`model_pin`）といったセキュリティ・公平性・計測の基盤は、特定のベンチマークに依存しない共通モジュール群（`sandbox.py`, `agy_port.py`, `agy_stream.py`, `agy_quota.py`, `model_pin.py`）に集約されています。
- 各ベンチマークの実行モジュール（`ms_run.py` 等）は、データセット読み込みと公式採点コンテナの呼び出しといった固有処理のみを担当し、共通層を呼び出します。

### 原則 3：現行コードと「過去ベンチ再現用コード」の明確な区別
- `harness/` の 29 ファイルのうち、11 ファイル（FeatureBench、SWE-EVO、SlopCodeBench、SWE-Game Mode 4、RoadmapBench、VibePrevisBench 関連）はすでに比較候補から撤退・終了したベンチマーク用のコードです。
- これらは [`design.md`](../../v4/design.md) 第 10 節および [`cleanup_plan.md`](../../v4/cleanup_plan.md) の方針に従い、公開記録の再現可能性を保つ目的でリポジトリ内に残されていますが、現行の制御核（`core.py`）や Multi-step SWE 実行系からは完全に分離されており、相互依存はありません。

### 原則 4：第 1 関門の機械検査とテスト設計の独立性
- 本プロジェクトでは、実行前に行う静的健全性・単体テスト検査と、実行後に行う検証を明確に切り分け、アダプタ側の `verify(checks)` インターフェースの背後に隠蔽しています。また、開発環境・Windows・Linux 間のパス表現差異やプロセス終了制御（Windows Job Object）は共通基盤モジュール（`proc.py`, `job_object.py`, `exitcode.py`）に隔離されています。

### 原則 5：リポジトリ内の公開資産とリポジトリ外のローカル運用領域の分離
- 公開リポジトリである特性上、以下の 4 種類の情報は Git 管理下（`game-harness` リポジトリ内）に置かず、リポジトリ外のローカル専用ディレクトリおよび環境設定ファイルに隔離されています。
  1. **非公開の評価用（held-out）課題分割台帳**: 未開封課題の ID や並び順がエージェントや外部に漏洩しないよう、リポジトリ外で管理します（公開リポジトリには SHA-256 ハッシュ値と課題数・言語分布のみ記載）。
  2. **認証情報・個人環境の絶対パス**: OAuth トークン、API キー、各マシンの固有パス設定（[`config/machine.example.json`](../../../config/machine.example.json) の実体）はローカル外に配置します。
  3. **未公開の外部調査作業キュー・生データ**: 内部事情を含む調査クエリや一時ワークスペースはローカル領域に置き、公開可能な検証済み記録だけを `docs/research/` へ反映します。
  4. **実行中ジョブの生ログ・進行管理メモ**: 日次の作業メモや大規模な実行出力ディレクトリ（コンテナの展開アーカイブや各ターンの生ストリームログ一式）はリポジトリ外に保管します。

---

## 3. モジュール間の依存関係図

`harness/` 内の主要な現行モジュール間の依存方向（矢印の向きが `import`・呼び出し方向）は以下のとおりです。制御核 `core.py` がどのアダプタや実行口にも依存していない（最下層の純粋モジュールである）点が構造上の最大の特徴です。

```mermaid
flowchart TD
    MS_RUN["harness/ms_run.py<br>(Multi-step SWE 実行口)"]
    MS_ADP["harness/ms_adapter.py<br>(実行環境アダプタ)"]
    AGY_PORT["harness/agy_port.py<br>(エージェント実行口)"]
    CORE["harness/core.py<br>(制御核: 状態遷移・ループ・判定)"]
    SANDBOX["harness/sandbox.py<br>(Docker 隔離・プロキシ制御)"]
    STREAM["harness/agy_stream.py<br>(CLI 引数・ストリーム解析)"]
    QUOTA["harness/agy_quota.py<br>(利用枠読み取り)"]
    PIN["harness/model_pin.py<br>(モデル固定・照合)"]
    DEV["harness/phase1_dev.py<br>(dev 課題制限チェック)"]
    EXIT["harness/exitcode.py<br>(終了コード 0/1/2 正規化)"]
    WATCH["harness/ms_watch.py<br>(WSL メモリ・ディスク監視)"]

    MS_RUN --> CORE
    MS_RUN --> MS_ADP
    MS_RUN --> AGY_PORT
    MS_RUN --> SANDBOX
    MS_RUN --> QUOTA
    MS_RUN --> PIN
    MS_RUN --> DEV
    MS_RUN --> EXIT

    MS_ADP --> CORE
    MS_ADP --> SANDBOX

    AGY_PORT --> CORE
    AGY_PORT --> SANDBOX
    AGY_PORT --> STREAM
    AGY_PORT --> QUOTA
    AGY_PORT --> PIN

    WATCH --> EXIT
```

---

## 4. 変更リスク階層（Tier 区分）による変更管理

[`config/risk_tiers.json`](../../../config/risk_tiers.json) により、リポジトリ内のファイルは変更影響に応じて管理されています。特に以下の **高リスク（Tier 2）パス** に触れる PR は、PR 本文冒頭に該当区分・変更理由・確認内容を明記し、プロジェクト管理者の承認を必要とします。

- `.github/workflows/*.yml`（CI および承認ワークフロー定義）
- `.github/scripts/ms4_approval_gate.py`, `.github/ms4-approvers`（マージ承認判定ロジックと承認者一覧）
- `.claude/`（AI エージェント権限設定）
- `tests/`（既存の単体テスト。判定緩和やテスト削除による品質低下を防ぐため）
