# game-harness

> **ステータス：検証完了・アーカイブ（2026-12-16）**
> 最新コーディングエージェント（主に `claude-sonnet-5-5 --effort medium`＋Claude Code CLI）に対し、**公開ベンチマーク 5 本の実測監査**および**汎用外付けハーネス 5 系統の比較検証**を行った記録（ベンチマーク監査・失敗ケーススタディ）です。
>
> **本資料の制約**：本番比較は主に **`n = 1` の単発試行**（単体検品も母数 3〜5 の少数確認）であり、統計的な有意差を示すものではありません。また、12 月本戦の外付け検証コードはローカル実行のみで `main` 未収録のため、第三者による再実行はできません（詳細：[final_report.md §2](docs/report/final_report.md#リポジトリ収録コードとローカル実験コードの境界)）。
>
> **まずはこちらを参照してください**
> - **10 分で結論・一次数値を読む** → [実証検証レポート（`docs/report/final_report.md`）](docs/report/final_report.md)
> - **設計史・全コード構造・6 層隔離フローを深く読む** → [技術解説ガイド（`docs/guide/README.md`）](docs/guide/README.md)

---

## 主な発見（要約）

「人は創作の上流（企画・設計・判断）に専念し、下流の実装・検証・長尺の非退行維持をエージェントと機械的検証ハーネスに任せる」という構想のもと、素のチャット型エージェント（標準 CLI）と外付けハーネスを同一条件（モデル固定・非 root コンテナ隔離・公式採点遮断・キャッシュ重複排除コスト計測）で公平比較しました。

1. **実測した公開ベンチマーク 5 本は、いずれも最新モデル＋標準 CLI の評価土俵として不適格だった**
   - **採点環境とフィードバック環境の同一性による即時飽和**：`CaP-X Minimal`（MuJoCo・19/20、計 `$0.67`）、`PACE-Bench`（Box2D・開発用 4/5、計 `$0.79`）
   - **全通過必須（All-or-Nothing）採点による実質飽和の錯覚**：`Multi-step SWE`（二値完答 6/18＝33.3% ⇔ 連続テスト通過率 `ooxml` 10 段平均 97.64%・`pandas` 第 2 段 99.92%、自動文脈圧縮 0 回・既存退行 0 件）、`SlopCodeBench`（最終チェックポイント通過率 93.2% 飽和）
   - **仕様外隠し要求による汚染**：`GameLogicBench`（Godot 4.4・失敗セルの 83%＝29/35 が課題文と公開プレビューに未記載の隠し採点条件、除外後 96.1% 飽和）
2. **今回試した汎用外付けハーネス 5 系統では、素の標準 CLI を継続的に上回る結果を確認できなかった**
   - 入口の資料無欠損抽出、実装前の読取専用契約レビュー、同一会話内の自己点検、静的 AST／テスト網羅検査、独立事後 LLM 検証の 5 系統を単体検品（既知失敗の検知率 Recall・正解実装への誤爆率）と単発の本番比較で検証しました。`pandas` 第 3 段で事前契約レビューが `0.0 → 1.0` に改善した 1 例を除き、**正解実装への誤爆**・**既知失敗の見逃し（Recall = 0）**・**2〜3 倍のコスト増** が観測されました。
3. **評価設計の 3 つの実務原則を整理し、公開ベンチ探索を終了した**
   - ① 連続スコア非飽和ゲート（90% 超の微差飽和を却下の目安とする）、② 本番前の単体検品ゲート（Recall > 0 かつ誤爆検証）、③ 決定論・隔離・モデル固定の機械保証をまとめました。
   - 検証を通じて、汎用外付けレビュー層を重ねるよりも **決定論的な機械検証と人間の設計・創作判断に資源を集中する** 方向へ切り替えており、数十〜数百段規模の独自長尺ベンチ構築は個人規模の計算資源を超えるため、本記録をもって区切りとしました。

---

## リポジトリ構成

ドキュメントは **「実証検証レポート（`docs/report/`）」**・**「技術解説ガイド（`docs/guide/`）」**・**「文献調査・前提台帳（`docs/reference/`）」** の 3 層で構成しています。

| パス | 内容 |
|:--|:--|
| **`docs/report/final_report.md`** | **実証検証レポート本論（問い・実験基盤・5 ベンチ監査・5 系統反証・結論を 10 分で完結）** |
| `docs/report/details/` | 一次データ明細 4 本：[`software_evaluation.md`](docs/report/details/software_evaluation.md)（ソフト多段＋5 系統反証）・[`physics_evaluation.md`](docs/report/details/physics_evaluation.md)（物理・3D ベンチ 4 本監査）・[`benchmark_survey.md`](docs/report/details/benchmark_survey.md)（公開ベンチ 30 本超の採否一覧）・[`timeline.md`](docs/report/details/timeline.md)（3 ヶ月の検証経緯要約） |
| **`docs/guide/`** | **技術解説・アーキテクチャガイド（[`docs/guide/README.md`](docs/guide/README.md)、全 18 本）**：v1〜12 月最終本戦までの詳細な設計史（5 章）、`harness/`・`config/`・`tests/` 全ファイルの責務解説（8 章）、6 層隔離防御や CI フローの図解（4 章） |
| `docs/reference/` | CI 自動検証対象の文献調査・前提データ：設計前提台帳（[`premises.yaml`](docs/reference/premises.yaml)）・調査規約（[`research_protocol.md`](docs/reference/research_protocol.md)）・機械照合済み外部調査記録 15 件（`literature/`） |
| `harness/` | 共通制御核（`core.py`）・モデル固定照合（`model_pin.py`）・非 root 隔離（`sandbox.py`）・ベンチマーク実行基盤・文献照合基盤 |
| `tests/` | 上記基盤の自動単体試験（338 件） |
| `config/` / `.github/` | モデル固定・隔離・調査設定、および Windows / Linux 両環境での CI ワークフロー |

※ **収録コードの範囲**：`harness/` には共通制御核 `core.py`・隔離・モデル固定・`Multi-step SWE` 実行基盤・文献検証基盤等を収録しています。12 月本戦の個別検証スクリプト群（Claude Code CLI アダプタ・5 系統ハーネス検証モジュール・物理ベンチ専用アダプタ群）はいずれも `harness/core.py`（無改変）を呼び出す外付け実験コードとしてローカル実行しており、`main` には未収録です（詳細は [final_report.md §2](docs/report/final_report.md#リポジトリ収録コードとローカル実験コードの境界)）。

---

## 自動テストの再現手順

Python 3.12 環境で以下を実行すると、共通制御核・モデル固定・文献照合・前提台帳の整合性を再現検証できます（CI でも Windows と Linux で同一コマンドを実行しています）。

```bash
pip install -r requirements.lock
python -m unittest discover -s tests
python -m harness.premises check --strict --today 2026-11-27
python -m harness.model_pin
```
