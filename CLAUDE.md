# game-harness リポジトリ運用規約（アーカイブ状態）

## ドキュメント構成と保全
- **実証検証レポート（本論・一次明細）**：`docs/report/final_report.md` および `docs/report/details/`。
- **技術解説・アーキテクチャガイド（詳細資料）**：`docs/guide/`（設計史 5 章・コード構造 8 章・処理フロー 4 章＋案内 `README.md`）。
- **文献調査・前提台帳（CI 検証対象）**：`docs/reference/premises.yaml`（2026-11-27 時点スナップショットとしてデータ本体無改変で凍結）、`docs/reference/research_protocol.md`、`docs/reference/literature/`（機械照合済み外部調査記録 15 件）。
- 設計前提台帳は未検証の期限延長を行わず、CI では `--today 2026-11-27` 固定で台帳構造および文献引用の整合性を再現検証する。
- 過去の途中設計書・計画書・初期試作資産は `main` には置かず、Git 履歴およびアーカイブタグで保全する。

## 公開と安全境界
- 本リポジトリは公開。秘密情報（API キー・トークン・パスワード）および未開封の評価用 held-out 課題の中身・ID 一覧は一切書かない。公開に出すのは件数・種類・費用・手順・一次集計結果のみ。
- 高リスク（Tier 2）パス（`config/risk_tiers.json` に該当する `.github/workflows/*.yml`・承認ゲート・`.claude/`・`tests/`）を変更する PR では、PR 本文冒頭に対象パス・変更理由・検証結果を簡潔に記載する。

## 表記と検証
- Issue と PR はリポジトリ付きで書く（例：`game-harness#404`）。件数は実測で数えてから書く。
- ドキュメント・コード・報告では標準的な技術用語を使い、未定義の内部符丁や独自言い換えを避ける。
- エージェント設定のモデル固定は `python -m harness.model_pin` で照合する。
- リポジトリ変更時は `python -m unittest discover -s tests`、`python -m harness.premises check --strict --today 2026-11-27`、`python -m harness.model_pin` をすべて通過させる。
