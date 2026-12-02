# 07. `docs/` ディレクトリ詳細一覧（正本・アーカイブ・調査記録・前提台帳）

- **対象コミット／時点**: `origin/main`（コミット `d3aa3b6`）ベース。
- **対象範囲**: `docs/` 配下の 47 ファイル（`docs/v4/` 15 件、`docs/design/` 2 件、`docs/research/` 30 件。※本ガイド群 `docs/guide/` 自体は別枠）。
- **検証済みの事実**: `d3aa3b6` に含まれる全 47 ファイルの実在、サイズ、相互参照、および `harness/premises.py` による調査主張照合の合格。
- **未検証・検討中の範囲**: Draft PR #400 内に含まれる `docs/v4/design.md`・`docs/v4/experiments.md`・`docs/design/premises.yaml` の更新差分は現在見直し中であり、`main` には未統合です。

---

## 1. なぜドキュメントを 4 つの領域に分けているのか

過去の v1〜v3 世代では、憲法のような不変原則、実験ごとの暫定数値、完了した過去ログ、外部の文献調査メモが 1 か所に混ざり合い、合計 826 ファイル規模の肥大化と自己矛盾を招きました。現在の `docs/` はこの反省に基づき、用途と更新ルールの異なる 4 つの領域に明確に分けられています。

1. **現役の仕様正本群（`docs/v4/` 直下 7 ファイル）**: 現在の目的・設計・実験計画だけを書きます。方針や事実が変わったら末尾に追記するのではなく該当節を書き直し、常に単一の正しい状態を保ちます。
2. **完了記録のアーカイブ（`docs/v4/archive/` 8 ファイル）**: すでに終了・撤退したベンチマーク検証や基礎実測の一次数値はここへ移動し、現役の設計書が過去の経緯で膨らまないようにしています。
3. **調査規約と設計前提の台帳（`docs/design/` 2 ファイル）**: 外部文献の調査手順と、設計が依拠しているすべての前提（根拠・出典・再確認期限）を機械検証できる YAML 形式で管理します。
4. **出典照合済みの一次調査記録（`docs/research/` 30 ファイル）**: 外部文献の調査結果を、人間が読む Markdown（15 件）と引用照合スクリプトが検査する構造化 JSON（15 件）のペアで保存します。

---

## 2. `docs/v4/`（現役正本 7 件 ＋ アーカイブ 8 件 ＝ 15 ファイル）

### 2-1. 現役の正本（7 ファイル）

| ファイルパス | サイズ | 役割と含まれる内容 |
| :--- | :---: | :--- |
| [`docs/v4/README.md`](../../../docs/v4/README.md) | 2,784 B | v4 正本 3 層構造の案内図、各層の変更権限、関連ファイルへのリンク、推奨読書順を記載します。 |
| [`docs/v4/charter.md`](../../../docs/v4/charter.md) | 6,921 B | **第 1 層（憲章）**。プロジェクトの目的、Phase 2（Unity 3D ゲーム開発）の想定、個人定額枠と公開制約、達成すべき 3 つの出口、公平比較の原則、人間がテストコードを書かない前提と人間の決定権限を定めます。具体的なモデル名や手段は書きません。 |
| [`docs/v4/design.md`](../../../docs/v4/design.md) | 45,682 B | **第 2 層（設計と仮説）**。素の AI の 4 つの落ち方、上流・中流・外側の 3 段構造、比較対象モデル選定理由（`gemini-4-hydrogen-medium`）、第 1・第 2 関門の設計、制御核とアダプタ契約、採らない手法の一覧、仮説（`U1〜U3`・`M1〜M2`・`G1`・`O1`・`R1`）、反証条件、分かっている事実と未解決の問い（第 12 節）を記載します。 |
| [`docs/v4/design_basis.md`](../../../docs/v4/design_basis.md) | 24,813 B | **第 2 層一部（設計の根拠）**。`design.md` から分割された根拠集。先行知見の要点（第 2 節）、手元の実測数値要点（第 3 節）、および前提台帳の登録履歴（第 11 節）を詳細に記録します。 |
| [`docs/v4/design_unity.md`](../../../docs/v4/design_unity.md) | 10,478 B | **第 2 層一部（Unity 接続方針）**。WSL コンテナと Windows ホスト側 Unity バッチモード／`Unity CLI 1.0` の分離構成、Scene / Prefab の YAML 直接編集禁止、PlayMode（実行時動作モード）を含む多段検査、検査器自体の検証（メタ検証）を定義します。 |
| [`docs/v4/experiments.md`](../../../docs/v4/experiments.md) | 42,501 B | **第 3 層（実験と計画）**。Phase 1 で確認すべき 7 つの検証領域と Phase 2 移行 4 条件、候補ベンチマークの事前検査の結果、Multi-step SWE 14 題および CaP-X の準備実測記録、失敗の 5 分類台帳（第 8-8 節）、第 1 関門規則と第 2 関門評価指標を記載します。 |
| [`docs/v4/cleanup_plan.md`](../../../docs/v4/cleanup_plan.md) | 14,488 B | **第 3 層（負債整理計画）**。タグ `archive/pre-v4` による過去資産の保全、826 ファイルから 81 ファイルへの削減内訳、旧コンテナや作業ツリーの整理履歴と根拠を記録します。 |

### 2-2. 終了・退避済み記録 `docs/v4/archive/`（8 ファイル）

| ファイルパス | サイズ | 保存している内容 |
| :--- | :---: | :--- |
| [`docs/v4/archive/e1.md`](../../../docs/v4/archive/e1.md) | 39,803 B | FeatureBench を対象とした初期の中流関門検証記録（公式テスト根拠分類表、過去パッチ再生結果、正解非依存の第 1 関門判定規則と誤検出結果）。 |
| [`docs/v4/archive/featurebench.md`](../../../docs/v4/archive/featurebench.md) | 41,263 B | FeatureBench におけるモデル選定のための基準測定、ホワイトボックス開発実験およびその途中打ち切り経緯の全文。 |
| [`docs/v4/archive/log.md`](../../../docs/v4/archive/log.md) | 9,444 B | 2026 年 11 月 13〜20 日までの日次判断ログと `design.md` 改定経緯。 |
| [`docs/v4/archive/measurements.md`](../../../docs/v4/archive/measurements.md) | 12,378 B | 基礎実測 7 件（KV キャッシュの立ち上がり、会話継続対毎段初期化、自作課題の満点近くでの頭打ち、コンテナ容量、利用枠消費特性、FeatureBench 課題規模、Unity バッチ所要時間）の一次数値記録。 |
| [`docs/v4/archive/phase1_checks.md`](../../../docs/v4/archive/phase1_checks.md) | 31,560 B | SlopCodeBench と SWE-Game Mode 4 の正解パッチ通し検証、プロキシ隔離・フック遮断実機検証（`deny_check`）、初期先読み測定の記録。 |
| [`docs/v4/archive/phase1_scb_mode4.md`](../../../docs/v4/archive/phase1_scb_mode4.md) | 34,956 B | SlopCodeBench と SWE-Game Mode 4 の比較計画、母集団分割と未開封課題ハッシュ（SHA-256）、撤退判断の全文。 |
| [`docs/v4/archive/swe_chain_0b.md`](../../../docs/v4/archive/swe_chain_0b.md) | 1,755 B | SWE-Chain の正解通し不適合要因（`git apply` パッチスキップおよび自前 `pytest` プラグイン干渉）の記録。 |
| [`docs/v4/archive/swe_evo_s0.md`](../../../docs/v4/archive/swe_evo_s0.md) | 1,802 B | SWE-EVO 開発用 7 課題に対する第 1 関門の誤検出（4/7 課題）検証記録。 |

---

## 3. `docs/design/`（調査規約と前提台帳：2 ファイル）

| ファイルパス | サイズ | 役割 |
| :--- | :---: | :--- |
| [`docs/design/premises.yaml`](../../../docs/design/premises.yaml) | 45,511 B | **設計前提の台帳**。設計判断が依拠する全前提（退役済み含む 49 件）を、ID・本文・根拠種別（`research` / `measured` / `decision` / `assumption`）・参照先・確認日・再確認期限（`recheck_by`）・依存箇所とともに管理する YAML ファイル（`harness/premises.py` による CI 検査対象）。 |
| [`docs/design/research_protocol.md`](../../../docs/design/research_protocol.md) | 6,473 B | **外部調査規約**。調査クエリの必須項目、調査段階ごとのモデル割り当て、出典階層（primary / secondary / community）、引用照合および独立ドメイン複数確認の要件を定めます。 |

---

## 4. `docs/research/`（出典照合済み調査記録：15 件 × JSON/MD ペア ＝ 30 ファイル）

各調査テーマは機械検査用の構造化 JSON（`.json`: 主張 ID `C1..Cn`・出典 URL・引用抜粋・照合ステータス `verified` 等を格納）と、人間が読む解説 Markdown（`.md`）の 2 ファイル一組で保存されています。

| 調査 ID（`docs/research/<ID>.{json,md}`） | JSON / MD サイズ | 調査テーマと設計への反映箇所 |
| :--- | :---: | :--- |
| `R-20261023-c1-run-loop-on-ci-vs-local` | 22,095 B / 14,498 B | 自律開発ループを CI 上で回すかローカル PC で回すかの比較。 |
| `R-20261023-m1-autonomous-dev-architecture` | 26,002 B / 16,330 B | 自律開発全体の役割分離と長時間エージェント運用設計（引き継ぎ負債等）。 |
| `R-20261023-m2-verification-of-agent-changes` | 20,228 B / 13,530 B | エージェント変更の検証手法、テスト作成主体、変異テストと性質テスト（PBT）。 |
| `R-20261023-m3-self-improving-harness` | 30,249 B / 19,216 B | ハーネス自身の改善手法（失敗事例と対処法の段階的更新等）と評価基準。 |
| `R-20261023-m4-agent-execution-isolation` | 25,327 B / 17,034 B | 無人エージェント実行時のコンテナ隔離、権限分離、認証情報保護。 |
| `R-20261023-m5-knowledge-accumulation` | 20,342 B / 11,860 B | 開発過程における外部知識の収集・蓄積・活用方法。 |
| `R-20261023-r1-small-bench-self-improvement` | 17,098 B / 10,642 B | 小規模ベンチマークでハーネス改善効果を検出できるかの反証調査。 |
| `R-20261113-v4-benchmarks` | 18,048 B / 10,279 B | 長期開発向け公開ベンチマーク（SWE-EVO と FeatureBench）の比較調査。 |
| `R-20261113-v4-harness-principles` | 32,282 B / 18,595 B | 長時間自律ハーネスの設計原理（状態の外在化、検証結果に基づく修正の強制［バックプレッシャー］、KV キャッシュと費用構造）。 |
| `R-20261114-e1-acceptance-and-handoff` | 18,874 B / 12,870 B | 仕様からの受け入れテスト自動生成精度（SWT-Bench・Otter・Meta ACH 等）と引き継ぎ負債。 |
| `R-20261114-gemini-api-pricing` | 10,199 B / 7,275 B | Gemini API 公式価格（Gemini 4 Hydrogen と 3.8 Flash の単価換算基準）。 |
| `R-20261114-harness-contract-evaluator` | 10,135 B / 6,804 B | Anthropic の長時間アプリ開発ハーネスにおける完了契約と独立評価役の設計知見。 |
| `R-20261115-swe-evo-arena-and-griffe` | 12,441 B / 8,222 B | SWE-EVO のタスク前提と公開 API 破壊的変更検出ツール（`griffe`）の調査。 |
| `R-20261117-unity-connection-g06` | 11,460 B / 7,848 B | Unity 接続基盤調査（公式 MCP 非推奨化、Unity CLI、Personal ライセンス挙動、隔離）。 |
| `R-20261120-phase1-arena` | 22,053 B / 12,993 B | SlopCodeBench と SWE-Game Mode 4 の仕様、既知不具合、境界条件の調査。 |
