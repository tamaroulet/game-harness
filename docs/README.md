# ドキュメント案内（`docs/`）

本ディレクトリは **「実証検証レポート（`report/`）」** と **「文献調査・前提台帳（`reference/`）」** の 2 層で構成しています。

1. **最初に読む本論**：[`report/final_report.md`](report/final_report.md)
   - 検証の目的、公平比較の実験基盤、公開ベンチマーク 5 本の実測監査、汎用外付けハーネス 5 系統の一次反証、確立した評価設計原則と終了判断を 1 枚に集約しています。
2. **一次データ明細（必要時に参照）**：[`report/details/`](report/details/)
   - [`software_evaluation.md`](report/details/software_evaluation.md) — ソフトウェア多段ベンチ（`Multi-step SWE`）基準線 18 段＋汎用ハーネス 5 系統の反証明細
   - [`physics_evaluation.md`](report/details/physics_evaluation.md) — 物理・3D 制御ベンチマーク 4 本（`CaP-X`・`GameLogicBench`・`PACE-Bench`・`RSI-PDEBench`）の実測監査明細
   - [`benchmark_survey.md`](report/details/benchmark_survey.md) — 監査した公開ベンチマーク 30 本超の採否一覧
   - [`timeline.md`](report/details/timeline.md) — 3 ヶ月間の検証経緯（3 段階の試行錯誤と Git 履歴の補足）
3. **文献調査・前提データ（CI 自動検証対象）**：[`reference/`](reference/)
   - 設計前提台帳 [`premises.yaml`](reference/premises.yaml)、外部調査規約 [`research_protocol.md`](reference/research_protocol.md)、および機械照合済みの外部文献記録 15 件（`literature/`）。
