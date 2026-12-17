# 07. `docs/` ディレクトリ詳細一覧（レポート・ガイド・文献照合データ）

- **対象コミット／時点**: 2026-12-16（検証完了・アーカイブ時点）。
- **対象範囲**: `docs/` 配下の 3 層構成（`docs/report/`・`docs/guide/`・`docs/reference/` および案内 `docs/README.md`）と、アーカイブ整理で Git 履歴へ退避した旧 `docs/v4/` の位置づけ。
- **検証済みの事実**: `docs/` 配下全ファイルの実体、および `harness/premises.py`・`harness/research.py`・`tests/test_research_*.py` が参照する CI 連動パス。
- **未検証・検討中の範囲**: なし（検証完了・アーカイブ済み）。

---

## 1. `docs/` の 3 層構造（役割分離の考え方）

外部読者が「まず結論だけ 10 分で読む」「設計史やコード構造を深く読む」「外部文献の一次根拠を機械検証する」という 3 つの目的ごとに迷わず辿れるよう、`docs/` を以下の 3 層（＋入口案内 [docs/README.md](../../README.md)）へ分離しています。

1. **実証検証レポート＆一次明細（[`docs/report/`](../../report/final_report.md)：5 ファイル）**: 最初に読む最終成果。3 ヶ月の結論、公開ベンチマーク 5 本の実測監査、汎用ハーネス 5 系統の一次反証、評価設計 3 原則と終了判断をまとめています。
2. **技術解説・アーキテクチャガイド（[`docs/guide/`](../README.md)：18 ファイル）**: 本ガイド群。v1〜v3 から 12 月最終本戦までの詳細な設計史（5 章）、`harness/`・`config/`・`tests/` 全ファイルの責務解説（8 章）、および 6 層隔離防御や CI の処理フロー図解（4 章）を提供します。
3. **文献調査・前提台帳（[`docs/reference/`](../../reference/)：32 ファイル・CI 自動検証対象）**: 設計が依拠した前提の台帳（`premises.yaml`）、外部調査規約（`research_protocol.md`）、および出典抜粋を機械照合した外部文献記録 15 件（`literature/R-*.{md,json}`）を保持します。

---

## 2. `docs/report/`（最終検証レポート 1 本 ＋ 一次データ明細 4 本）

| ファイルパス | 役割と含まれる内容 |
| :--- | :--- |
| [`docs/report/final_report.md`](../../report/final_report.md) | **実証検証レポート本論**。背景、公平比較基盤と収録コード境界、公開ベンチマーク 5 本の実測監査、汎用外付けハーネス 5 系統の一次反証、評価設計 3 原則、終了判断の根拠、自動テスト再現手順を 1 枚に集約。 |
| [`docs/report/details/software_evaluation.md`](../../report/details/software_evaluation.md) | **一次明細①**：`Multi-step SWE` 開発用 18 段の Claude 基準線（全段スコア・トークン・秒数）および汎用ハーネス 5 系統の単体検品・本番比較データ。 |
| [`docs/report/details/physics_evaluation.md`](../../report/details/physics_evaluation.md) | **一次明細②**：物理・3D ベンチマーク 4 本（`CaP-X Minimal`・`GameLogicBench`・`PACE-Bench`・`RSI-PDEBench`）の事前健全性検証および公平複数ターン実測データ。 |
| [`docs/report/details/benchmark_survey.md`](../../report/details/benchmark_survey.md) | **一次明細③**：一次ソースから監査したソフトウェア多段系・物理／3D／CAD 系公開ベンチマーク 30 本超の採否一覧。 |
| [`docs/report/details/timeline.md`](../../report/details/timeline.md) | **一次明細④**：3 ヶ月間の検証ストーリー（3 段階の要約）および過去アーカイブタグ・履歴の所在案内。 |

---

## 3. `docs/guide/`（技術解説・アーキテクチャガイド 18 ファイル）

- [`docs/guide/README.md`](../README.md)：ガイド総合案内（プロジェクトの目的、12/16 時点の完了進捗ツリー、モデル役割変遷、用語読み替え表、全 18 ファイル目次）。
- **`01_history/`（5 ファイル）**：[`01_overview_and_charter.md`](../01_history/01_overview_and_charter.md)（目的と憲章）・[`02_v1_to_v3_evolution.md`](../01_history/02_v1_to_v3_evolution.md)（初期試行 v1〜v3 の失敗史）・[`03_v4_benchmark_selection.md`](../01_history/03_v4_benchmark_selection.md)（11 月のベンチ検品と選定）・[`04_november_baseline_and_heavy_gate.md`](../01_history/04_november_baseline_and_heavy_gate.md)（11 月末の Gemini 基準測定と重い第 2 関門の停止）・[`05_december_evaluation_and_conclusion.md`](../01_history/05_december_evaluation_and_conclusion.md)（12 月の Claude 本戦・5 系統反証・物理 4 本監査と最終結論）。
- **`02_structure/`（8 ファイル）**：`01`（全体構成）〜 `08`（`tests/` 一覧）。本ファイルはその 7 番目。
- **`03_flows/`（4 ファイル）**：`01`（ベンチ実行フロー）・`02`（6 層隔離防御と監視フロー）・`03`（外部調査・前提管理・CI 承認フロー）・`04`（過去ベンチ群の実行フロー）。

---

## 4. `docs/reference/`（CI 自動検証対象：規約・前提台帳 2 本 ＋ 文献記録 15 件・30 ファイル）

| ファイルパス | 役割と CI 検証内容 |
| :--- | :--- |
| [`docs/reference/research_protocol.md`](../../reference/research_protocol.md) | 外部文献調査の 4 段階（`map` → `compare` → `refute` → `verify`）、5 分野巡回、出典階層、および根拠強度の定義。`tests/test_research_protocol.py` がコード・スキーマとの完全一致を検査。 |
| [`docs/reference/premises.yaml`](../../reference/premises.yaml) | 設計が依拠した前提 33 件の台帳。2026-11-27 時点のスナップショットとしてデータ本体を無改変のまま凍結保存し、CI（`.github/workflows/harness-tests.yml`）が `python -m harness.premises check --strict --today 2026-11-27` で整合性と独立 2 ドメイン以上の一次・二次出典を恒久検証。 |
| `docs/reference/literature/R-*.{md,json}` | 2026-10-23〜11-20 に実施した外部文献調査 15 件（30 ファイル：人間可読 `.md` ＋ 機械照合 `.json` ペア）。`tests/test_research_coverage.py` が分野網羅・反証実施・前提参照の欠落なしを自動検査。 |

---

## 5. Git 履歴へ退避した過去作業文書（`main` 非収録）

11 月途中の生計画書や作業メモが最終結論と混在するのを防ぐため、以下は `main` のファイルツリーから外し Git 履歴・タグ上で保全しています。

- **初期試作（2026-09〜11 上旬）**：Git タグ [`archive/pre-v4`](https://github.com/tamaroulet/game-harness/tree/archive/pre-v4) に保全。
- **11 月途中の正本計画書・過去ログ（旧 `docs/v4/` 15 ファイル）**：本アーカイブ整理直前のコミット [`53352cb`](https://github.com/tamaroulet/game-harness/tree/53352cb/docs/v4) の Git 履歴に保全（重要知見・憲章・Unity 接続方針・実測値はすべて `docs/guide/01_history/` および `docs/report/` へ反映済み）。
