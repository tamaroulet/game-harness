# `game-harness` 全体解説ガイド（経緯・静的構造・処理フロー）

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点。停止中の試作群は Draft PR `game-harness#400` として保全中）
- **対象範囲**: プロジェクトの目的・全体構造、v1〜v4 の開発経緯（`01_history/`）、リポジトリ追跡対象全 141 ファイルの静的構成（`02_structure/`）、および実行・隔離・調査・CI/CD の詳細フロー（`03_flows/`）
- **検証済みの事実**: `main` `d3aa3b6` の全 141 ファイルの構成、CI 338 単体テスト通過、前提台帳・モデル固定検査の通過、Multi-step SWE ベースライン（`H0_continue` 1/18・理論上限 15/18）実測、および Draft PR `game-harness#400` における重装第 2 関門試作の誤検出停止結果
- **未検証・検討中の範囲**: Multi-step SWE 用の再構成後第 2 関門および薄いハーネス構成の比較検証、未開封 held-out 12 題の評価、CaP-X アダプタ実装と評価、ならびに Phase 2（Unity 3D 実戦開発）への接続実装

---

## 1. プロジェクトの全体像と目的

`game-harness` は、**3D ゲーム開発において人間が企画・世界観・ゲームプレイの手触りといった創作の上流に専念し、下層の実装と機械的な検証の反復を AI エージェントおよび制御基盤（ハーネス）へ任せるための研究・実装リポジトリ** です。

プロジェクトは役割の異なる 2 つのフェーズに分かれています。

1. **Phase 1（現在地：公平な比較検証と損益分岐点の特定）**
   - 最初から複雑なハーネスの優位を決め打ちせず、「素の AI チャットをそのまま継続して使った場合」と「ハーネス（要件台帳・自動検証ゲート・非退行検査の積み上げ・引き継ぎ）を追加した場合」を公式の公開ベンチマーク上で公平に比較します。
   - **目的は「勝つこと」ではなく、「どこまで素のエージェントで足りて、どの条件からハーネスが時間・利用枠・手戻り防止で優位に立つか（損益分岐点）」および「ハーネスが負ける領域と限界」を公開資料として証明すること** です。
   - 検証には安価な単一モデル（`gemini-4-hydrogen-medium`）を使用し、ソフト開発の連続積み上げを測る **Multi-step SWE** と、3D 空間・物理制御を測る **CaP-X** の 2 本を直列に用います。
2. **Phase 2（最終目標：Unity 3D ゲーム開発の実戦基盤）**
   - Phase 1 の卒業条件をすべて満たした後、その時点で最も性能の高いモデルと Unity 実戦用アダプタを接続し、実際の 3D ゲーム開発を運用します。

---

## 2. 設計の骨格（3 段階構成と制御核の分離）

本システムは責務を **上流・中流・外側** の 3 段階に分離し、さらに中流の中核となる制御ロジック（`harness/core.py`）から環境差異・モデル差異を完全に切り離しています。

1. **上流（要件の構造化）**: 人間の自然言語仕様から中規模の作業単位を切り出し、検証可能な要件台帳（JSON）に変換します（事前テストのコード自体は生成しません）。
2. **中流（ハーネス本体：`harness/core.py`）**:
   - 各単位を 1 つの会話セッションで実行させ、終了後に **第 1 関門（トークン消費ゼロのビルド・静的参照・差分テスト検査）** と **第 2 関門（独立した検証と不変条件検査）** で合否を機械判定します。
   - 合格した検査項目は自動的に非退行テスト一覧へ積み上げ、後続作業での機能破壊を防止します。
   - `core.py` 自体は Docker・OS・言語・AI CLI を一切知らず、`verify(checks)`（アダプタ）と `start/send`（エージェント実行口）の抽象インターフェースのみを通じて動作します。これにより、Multi-step SWE で検証した制御核を無改変のまま CaP-X や Unity 実戦環境へ持ち込めます。
3. **外側（失敗分類と改善）**: 実行結果の失敗原因を 5 類型で記録・集計し、反復する失敗類型に対して上流台帳・第 1 関門・第 2 関門の構造部品を改善します。

---

## 3. ローカル環境での基本検証の導線

リポジトリを手元でチェックアウトした後、Docker コンテナや有料 AI 枠を使わずに現在のコード・設定・前提の健全性を確認する標準コマンドは以下の 3 つです（GitHub Actions の Windows / Linux 両 CI と同一の検証項目です）。

```bash
# Python 3.12 と依存パッケージ導入後、リポジトリルートで実行
python -m pip install -r requirements.lock

# 1. 全単体テストの実行（制御核・隔離ロジック・調査照合・承認ゲート等）
python -m unittest discover -s tests

# 2. 設計前提台帳の整合性および期限切れ（recheck_by）の厳格検査
python -m harness.premises check --strict

# 3. 全エージェント設定のモデル固定明示チェック
python -m harness.model_pin
```

- **仕様正本を参照したい場合**: まず [`docs/v4/charter.md`](../v4/charter.md)（憲章）、次に [`docs/v4/design.md`](../v4/design.md)（設計と仮説）、続いて [`docs/v4/experiments.md`](../v4/experiments.md)（実験計画と結果）をお読みください。

---

## 4. 詳細解説ガイドの構成と読む順序

本ガイドは、**① 経緯の理解 → ② 静的ファイル構成の把握 → ③ 実行時フローの追跡** の順で読み進められるよう 3 フォルダ（全 16 ファイル）で構成されています。各ファイルでは内容を省略せず、冒頭に「検証済みの事実」と「未検証・検討中の範囲」を明記しています。

### フォルダ 1：`01_history/`（概要と v1〜現在までの経緯）
1. [`01_history/01_overview_and_charter.md`](01_history/01_overview_and_charter.md) — 最終目的、Phase 1/2 の位置づけ、3 段階構成、憲章の不変条件と公平境界、文書 3 層構造
2. [`01_history/02_v1_to_v3_evolution.md`](01_history/02_v1_to_v3_evolution.md) — v1〜v2（事前テスト生成の誤検出と立て直し）から v3（自作課題の天井・毎段リセットの 2 倍コスト実測による凍結）までの一次経緯
3. [`01_history/03_v4_benchmark_selection.md`](01_history/03_v4_benchmark_selection.md) — FeatureBench・SWE-EVO・SlopCodeBench・SWE-Game Mode 4・RoadmapBench 等の実物検品と見送り理由、2 本主軸の確定根拠
4. [`01_history/04_v4_current_phase.md`](01_history/04_v4_current_phase.md) — 制御核統合、Multi-step SWE ベースライン（1/18・理論上限 15/18）、第 1 関門の限界（0/34）、Draft PR `#400` での第 2 関門停止結果と現在の再構成論点

### フォルダ 2：`02_structure/`（ディレクトリから全 141 ファイルまでの静的構成）
1. [`02_structure/01_directory_overview.md`](02_structure/01_directory_overview.md) — トップ構成、責務分離（局在化）の 5 原則、モジュール依存図、リポジトリ外隔離領域と Tier 2 リスク区分
2. [`02_structure/02_harness_core_and_isolation.md`](02_structure/02_harness_core_and_isolation.md) — `core.py`・`sandbox.py`・`agy_port.py`・`agy_stream.py`・`agy_pinned.py`・`agy_quota.py`・`agent_cli.py`・`model_pin.py`（8 ファイル詳解）
3. [`02_structure/03_harness_research_and_infra.md`](02_structure/03_harness_research_and_infra.md) — `research.py`・`research_verify.py`・`premises.py`・`proc.py`・`job_object.py`・`exitcode.py`・`machine.py`（7 ファイル詳解）
4. [`02_structure/04_harness_active_benchmarks.md`](02_structure/04_harness_active_benchmarks.md) — `ms_run.py`・`ms_adapter.py`・`ms_watch.py`（3 ファイル詳解）、Draft PR `#400` 保全モジュール概要、CaP-X / Unity 接続設計
5. [`02_structure/05_harness_archived_benchmarks.md`](02_structure/05_harness_archived_benchmarks.md) — 過去ベンチ再現用 11 モジュール（`fb_*.py`・`swe_*.py`・`scb_run.py`・`sweg_run.py`・`rb_run.py`・`vpb_run.py`・`phase1_dev.py`）詳解
6. [`02_structure/06_config_github_and_root.md`](02_structure/06_config_github_and_root.md) — `config/`（20 件）・`.github/`（5 件）・`.claude/`（1 件）・ルートファイル（5 件）一覧と詳細
7. [`02_structure/07_docs_inventory.md`](02_structure/07_docs_inventory.md) — `docs/` 全 47 ファイル（`docs/v4/` 15 件・`docs/design/` 2 件・`docs/research/` 30 件）一覧
8. [`02_structure/08_tests_inventory.md`](02_structure/08_tests_inventory.md) — `tests/` 全 34 ファイル（テスト共通補助・フィクスチャ・単体テスト 30 モジュール）一覧

### フォルダ 3：`03_flows/`（処理の流れとモジュール間連携）
1. [`03_flows/01_active_benchmark_execution_flow.md`](03_flows/01_active_benchmark_execution_flow.md) — Multi-step SWE 実行の全工程（起動・展開・`core.Chain`・関門差し戻し・引き継ぎ・公式採点コンテナ・後片付け）
2. [`03_flows/02_isolation_safety_and_quota_flow.md`](03_flows/02_isolation_safety_and_quota_flow.md) — 許可リストプロキシ、`netcheck`、`PreToolUse` フック遮断と事後改ざん検知、モデル固定、利用枠安全弁とリソース監視、非公開データ保護
3. [`03_flows/03_research_premises_and_ci_flow.md`](03_flows/03_research_premises_and_ci_flow.md) — 外部調査の出典機械照合・前提台帳検査フロー、および単体テスト・GitHub Actions CI・`ms4:approved` 承認ゲート・マージのワークフロー
4. [`03_flows/04_archived_benchmarks_flows.md`](03_flows/04_archived_benchmarks_flows.md) — 過去ベンチ 6 種の実行・評価フローと、現行基盤へ受け継がれた設計要素

---

## 5. 既存正本・Git 履歴との用語対応表

本解説ガイドは外部の読者が前提知識なしで読めるよう標準的な用語で記述しています。既存正本（`docs/v4/`）や過去のコミットログ・PR 履歴を読む際は、以下の対応をご参照ください。

| 本ガイドでの表現 | 既存正本・Git 履歴内の表記 | 意味 |
| :--- | :--- | :--- |
| プロジェクト管理者／開発者 | 操縦士 | 最終決定・承認・創作の上流を担当する人間 |
| 開発用作業環境／実行セッション | 会話の席 | 実装や環境作業を実行する主担当セッション |
| 初期基盤整備・ベースライン実測・外側改善 | `S1`, `S2`, `S3a`, `S3b`, `S3c` 等 | Multi-step SWE 系の段階管理ラベル（準備→統合→ベースライン→改善→held-out） |
| 初期校正実験・中流関門検証実験 | `X-01`, `X-02`, `E-1` | FeatureBench 検証期のモデル選定・開発・第 1 関門再生実験ラベル |
