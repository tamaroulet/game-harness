# `docs/` ディレクトリ詳細一覧（正本・アーカイブ・調査記録・前提台帳）

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点）
- **対象範囲**: `docs/` 配下の全 47 ファイル（`docs/v4/` 15 件、`docs/design/` 2 件、`docs/research/` 30 件）※本解説群（`docs/guide/`）自体は別枠
- **検証済みの事実**: `main` `d3aa3b6` に含まれる全 47 ファイルの実在、役割、相互参照、および `harness.premises` による調査主張 ID 照合の合格
- **未検証・検討中の範囲**: Draft PR `game-harness#400` 内の `docs/v4/design.md`・`docs/v4/experiments.md`・`docs/design/premises.yaml` の更新差分は未統合

---

## 1. 全体構成（概要）

**概要**: `docs/` 配下の 47 ファイルは、① **現行の仕様正本群（`docs/v4/` 直下）**、② **過去の実験記録の保存書庫（`docs/v4/archive/`）**、③ **調査規則と前提台帳（`docs/design/`）**、④ **出典照合済みの一次調査記録（`docs/research/`）** の 4 つに分類されます。現行仕様と過去記録・調査生記録を混ぜない構成により、正本を小さく保ちつつ科学的根拠を辿れる設計となっています。

---

## 2. `docs/v4/`（現行正本 7 ファイル ＋ アーカイブ 8 ファイル ＝ 15 ファイル）

### 2-1. 現行正本（7 ファイル）

| ファイルパス | サイズ | 役割と含まれる内容 |
| :--- | :---: | :--- |
| [`docs/v4/README.md`](../../../docs/v4/README.md) | 2,784 B | v4 正本 3 層構造の案内図、各層の変更権限、根拠ファイルへのリンク、推奨読書順を記載。 |
| [`docs/v4/charter.md`](../../../docs/v4/charter.md) | 6,921 B | **第 1 層（憲章）**。最終目的、実戦想定、資源・公開制約、出口 3 条件、公平比較原則、人間の決定権限を定義。手段やモデル名は書かない。 |
| [`docs/v4/design.md`](../../../docs/v4/design.md) | 45,682 B | **第 2 層（設計と仮説）**。エージェント失敗 4 類型、3 段階構成、モデル選定理由（`gemini-4-hydrogen-medium`）、第 1/第 2 関門の設計、制御核とアダプタ契約、不採用方式一覧、仮説（`U1〜U3`, `M1〜M2`, `G1`, `O1`, `R1`）、反証条件、既知事実と未解決課題表（第 12 節）を記載。 |
| [`docs/v4/design_basis.md`](../../../docs/v4/design_basis.md) | 24,813 B | **第 2 層一部（設計根拠）**。`design.md` 第 2 節（先行研究要点 2-1〜2-9）・第 3 節（手元実測要点）・第 11 節（前提台帳 `P-001〜P-049` との対応履歴）を詳細記述。 |
| [`docs/v4/design_unity.md`](../../../docs/v4/design_unity.md) | 10,478 B | **第 2 層一部（Unity 接続方針）**。`design.md` 第 9 節の分割版。WSL コンテナ＋Windows Unity バッチモード／`Unity CLI 1.0` の分離構造、YAML 直接編集禁止原則、PlayMode を含む 5 段検査要綱、検査器メタ検証を定義。 |
| [`docs/v4/experiments.md`](../../../docs/v4/experiments.md) | 42,501 B | **第 3 層（実験と計画）**。評価 7 要綱、候補ベンチ検証結果、Multi-step SWE 14 題および CaP-X の基盤検証記録、失敗 5 分類台帳（第 8-8 節）、第 1 関門規則と第 2 関門評価指標を記載。 |
| [`docs/v4/cleanup_plan.md`](../../../docs/v4/cleanup_plan.md) | 14,488 B | **第 3 層（負債整理計画）**。タグ `archive/pre-v4` の作成、v1〜v3 の 826→81 ファイル削減内訳、旧コンテナ・作業ツリー・`fb_core` 削除の履歴と根拠を記録。 |

### 2-2. 終了・退避済み記録 `docs/v4/archive/`（8 ファイル）

| ファイルパス | サイズ | 保存している内容 |
| :--- | :---: | :--- |
| [`docs/v4/archive/e1.md`](../../../docs/v4/archive/e1.md) | 39,803 B | FeatureBench を対象とした初期の中流関門検証実験（根拠分類表、記録パッチ再生詳細、基準規則 `R0` の定義と誤検出結果）。 |
| [`docs/v4/archive/featurebench.md`](../../../docs/v4/archive/featurebench.md) | 41,263 B | FeatureBench におけるモデル選定校正実験、ホワイトボックス開発実験およびその中止経緯の全文。 |
| [`docs/v4/archive/log.md`](../../../docs/v4/archive/log.md) | 9,444 B | 2026 年 11 月 13〜20 日までの日次判断ログと `design.md` 改定経緯。 |
| [`docs/v4/archive/measurements.md`](../../../docs/v4/archive/measurements.md) | 12,378 B | 基礎実測 `M-01〜M-07`（キャッシュ立ち上がり、セッション継続 vs 毎段リセット、自作課題天井、コンテナサイズ、利用枠消費特性、FeatureBench 課題規模、Unity バッチ所要時間）の一次数値記録。 |
| [`docs/v4/archive/phase1_checks.md`](../../../docs/v4/archive/phase1_checks.md) | 31,560 B | SlopCodeBench / SWE-Game Mode 4 の 0-shot 正解通し検証、プロキシ隔離・フック遮断検証（`deny_check`）、初期試走結果の記録。 |
| [`docs/v4/archive/phase1_scb_mode4.md`](../../../docs/v4/archive/phase1_scb_mode4.md) | 34,956 B | SlopCodeBench と SWE-Game Mode 4 の比較計画・母集団分割（held-out SHA-256 含む）・Stage 1 撤退判断の全文。 |
| [`docs/v4/archive/swe_chain_0b.md`](../../../docs/v4/archive/swe_chain_0b.md) | 1,755 B | SWE-Chain の正解通し不適合要因（`git apply` スキップ・pytest プラグイン干渉）の記録。 |
| [`docs/v4/archive/swe_evo_s0.md`](../../../docs/v4/archive/swe_evo_s0.md) | 1,802 B | SWE-EVO 開発 7 課題に対する第 1 関門誤検出（4/7）検証の記録。 |

---

## 3. `docs/design/`（調査規約と前提台帳：2 ファイル）

| ファイルパス | サイズ | 役割 |
| :--- | :---: | :--- |
| [`docs/design/premises.yaml`](../../../docs/design/premises.yaml) | 45,511 B | **前提台帳**。プロジェクトの設計判断が依拠する全前提（`P-001`〜`P-049`、退役済み含む）を、ID・本文・根拠種別（`research` / `measured` / `decision` / `assumption`）・根拠参照・確認日・再確認期限（`recheck_by`）・依存箇所とともに管理する YAML ファイル。`harness/premises.py` による CI 検査対象。 |
| [`docs/design/research_protocol.md`](../../../docs/design/research_protocol.md) | 6,473 B | **外部調査規約**。調査問いの形式、調査段階ごとのモデル分担、出典階層（primary/secondary/community）、引用照合と独立ドメイン複数確認の要件を定める。 |

---

## 4. `docs/research/`（出典照合済み調査記録：15 件 × Markdown/JSON ペア ＝ 30 ファイル）

各調査テーマは機械検査用の構造化 JSON（`.json`：主張 ID `C1..Cn`、出典 URL、引用抜粋、照合ステータス `verified` 等を格納）と、人間可読の解説 Markdown（`.md`）の 2 ファイル構成で保存されています。

| 調査 ID（`R-YYYYMMDD-...`） | JSON / MD サイズ | 調査テーマと設計への反映箇所 |
| :--- | :---: | :--- |
| `R-20261023-c1-run-loop-on-ci-vs-local` | 22,095 B / 14,498 B | 自律開発ループを CI 上で回すかローカル PC で回すかの比較。 |
| `R-20261023-m1-autonomous-dev-architecture` | 26,002 B / 16,330 B | 自律開発全体の役割分離と長時間エージェント運用設計（`Handoff Debt` ほか）。 |
| `R-20261023-m2-verification-of-agent-changes` | 20,228 B / 13,530 B | エージェント変更の検証手法・誰がテストを書くか・変異テストと PBT。 |
| `R-20261023-m3-self-improving-harness` | 30,249 B / 19,216 B | ハーネス自身の自己改善手法（失敗プレイブック増分更新等）と評価基準。 |
| `R-20261023-m4-agent-execution-isolation` | 25,327 B / 17,034 B | 無人エージェント実行時のコンテナ隔離・権限・資格情報保護。 |
| `R-20261023-m5-knowledge-accumulation` | 20,342 B / 11,860 B | 開発過程における外部知識の収集・蓄積・利用の仕組み。 |
| `R-20261023-r1-small-bench-self-improvement` | 17,098 B / 10,642 B | 小規模ベンチマークでハーネス改善を検出できるかの反証調査。 |
| `R-20261113-v4-benchmarks` | 18,048 B / 10,279 B | 長期課題公開ベンチマーク（SWE-EVO と FeatureBench）の比較調査。 |
| `R-20261113-v4-harness-principles` | 32,282 B / 18,595 B | 長時間自律ハーネスの原理（状態外在化・検証背圧・キャッシュとコスト構造）。 |
| `R-20261114-e1-acceptance-and-handoff` | 18,874 B / 12,870 B | 受け入れ検証の自動生成精度（SWT-Bench・Otter・Meta ACH 等）と引き継ぎ債務。 |
| `R-20261114-gemini-api-pricing` | 10,199 B / 7,275 B | Gemini API 公式価格（Gemini 4 Hydrogen と 3.8 Flash の単価換算基準）。 |
| `R-20261114-harness-contract-evaluator` | 10,135 B / 6,804 B | Anthropic の長時間アプリ開発ハーネスにおける完了契約と独立評価役の設計。 |
| `R-20261115-swe-evo-arena-and-griffe` | 12,441 B / 8,222 B | SWE-EVO のタスク前提と公開 API 破壊的変更検出（`griffe`）の調査。 |
| `R-20261117-unity-connection-g06` | 11,460 B / 7,848 B | Unity 接続基盤調査（公式 MCP 非推奨化・Unity CLI・Personal ライセンス・隔離）。 |
| `R-20261120-phase1-arena` | 22,053 B / 12,993 B | SlopCodeBench と SWE-Game Mode 4 の仕様・既知問題・境界調査。 |

※各ファイルペアの実体パスはそれぞれ `docs/research/<調査ID>.json` および `docs/research/<調査ID>.md` です（計 30 ファイル）。
