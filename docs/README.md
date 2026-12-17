# ドキュメント案内（`docs/`）

本ディレクトリは **「実証検証レポート（`report/`）」**・**「技術解説ガイド（`guide/`）」**・**「文献調査・前提台帳（`reference/`）」** の 3 層で構成しています。

1. **最初に読む本論（10 分で完結）**：[`report/final_report.md`](report/final_report.md)
   - 検証の目的、公平比較の実験基盤、公開ベンチマーク 5 本の実測監査、汎用外付けハーネス 5 系統の一次反証、確立した評価設計原則と終了判断を 1 枚に集約しています。
   - 一次データ明細 4 本は [`report/details/`](report/details/) に収録しています（[`software_evaluation.md`](report/details/software_evaluation.md)・[`physics_evaluation.md`](report/details/physics_evaluation.md)・[`benchmark_survey.md`](report/details/benchmark_survey.md)・[`timeline.md`](report/details/timeline.md)）。
2. **設計史・全コード構造・処理フローを深く読む（全 18 本）**：[`guide/README.md`](guide/README.md)
   - [`guide/01_history/`](guide/01_history/)（5 章）：v1〜v3 の失敗史、11 月の公開ベンチ選定と重い第 2 関門の確率的破綻、12 月の Claude 本戦と最終結論までを時系列で詳述。
   - [`guide/02_structure/`](guide/02_structure/)（8 章）：`harness/`・`config/`・`tests/`・`docs/` 全ファイルの責務と依存関係を解説。
   - [`guide/03_flows/`](guide/03_flows/)（4 章）：ベンチ実行工程、6 層隔離防御、外部調査・CI 承認フローを図解。
3. **文献調査・前提データ（CI 自動検証対象）**：[`reference/`](reference/)
   - 設計前提台帳 [`premises.yaml`](reference/premises.yaml)（2026-11-27 凍結）、外部調査規約 [`research_protocol.md`](reference/research_protocol.md)、および機械照合済みの外部文献記録 15 件（`literature/`）。
