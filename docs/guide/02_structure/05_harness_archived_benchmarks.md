# 05. 過去ベンチマーク再現・検証用モジュール群（`harness/` 11 モジュール）

- **対象コミット／時点**: 2026-12-16（検証完了・アーカイブ時点）。
- **対象範囲**: すでに比較対象から終了・撤退・凍結されたベンチマークの実行および検証用モジュール 11 件（`fb_agy.py`・`fb_gate_probe.py`・`fb_ground.py`・`fb_replay.py`・`swe_run.py`・`swe_s0.py`・`scb_run.py`・`sweg_run.py`・`rb_run.py`・`vpb_run.py`・`phase1_dev.py`）。
- **検証済みの事実**: 上記 11 モジュールの実装、依存関係、対応する単体テスト通過、および過去の実験記録（Git コミット [`53352cb`](https://github.com/tamaroulet/game-harness/tree/53352cb/docs/v4/archive) 保全）との整合。
- **アーカイブ対応**: これらのモジュールは公開記録の再現可能性を保つために保持されており、新規機能拡張の対象外です（`fb_gate_probe.py` の差分静的解析方針と `phase1_dev.py` の `NotDevError` は後続設計へ引き継がれました）。

---

## 1. なぜ撤退済みベンチマークのコードを残しているのか

実験が終了したベンチマークのコードをすべて消さず、過去資産（v1〜v3）のように別タグへ追い出すだけでもなく、`main` に 11 モジュールだけを残している理由は 2 つあります。

1. **公開検証の再現性を守るため**: 過去の実験記録（コミット [`53352cb`](https://github.com/tamaroulet/game-harness/tree/53352cb/docs/v4/archive) および [`benchmark_survey.md`](../../report/details/benchmark_survey.md)）で報告している FeatureBench の誤検出率、SWE-EVO の周辺既存テスト干渉（4/7 課題）、SlopCodeBench や VibePrevisBench の撤退根拠などを第三者がコード水準で確認・再現できるようにするためです。
2. **現行制御核との完全な分離を保つため**: これら 11 ファイルは `core.py` や `ms_run.py` に一切混入させず独立モジュールとして隔離しているため、過去の実験コードが現行の Multi-step SWE や今後の CaP-X・Unity 接続に悪影響を与えることはありません。

技術的には、ベンチマーク公式の実行プログラムを一部借用していた **第 1 世代（FeatureBench・SWE-EVO）** と、現行 `ms_run.py` の原型となった共通隔離基盤（`sandbox.py`＋`agy_port.py`）の上に薄い接続層だけを書く **第 2 世代（SlopCodeBench・SWE-Game Mode 4・RoadmapBench・VibePrevisBench）** に分かれます。

| ファイル名 | サイズ | 対象ベンチマーク | 状態区分 | 主な責務 |
| :--- | :---: | :--- | :--- | :--- |
| [`fb_agy.py`](../../../harness/fb_agy.py) | 13,450 B | FeatureBench | 過去記録再現用 | `fb infer` への `agy` 登録、実行後のトークン・ファイル漏洩検査 |
| [`fb_gate_probe.py`](../../../harness/fb_gate_probe.py) | 39,463 B | FeatureBench / SWE-EVO | 過去再現用（設計流用元） | コンテナ内で動く自己完結型の第 1 関門プローブ（`pyflakes` 相当・`pytest` セッション終了・import 検査） |
| [`fb_ground.py`](../../../harness/fb_ground.py) | 11,045 B | FeatureBench | 過去記録再現用（分析道具） | 公式テスト項目が仕様文に根拠を持つか隠し要求かを AST（抽象構文木）解析で自動分類 |
| [`fb_replay.py`](../../../harness/fb_replay.py) | 57,313 B | FeatureBench | 過去記録再現用（凍結） | 過去パッチへの第 1 関門オフライン再生・集計（※46 KB 制限徹底前の凍結ファイル） |
| [`swe_run.py`](../../../harness/swe_run.py) | 35,848 B | SWE-EVO | 過去記録再現用 | 最小実行口・ネットワーク境界確認・パッチ統合・公式採点呼び出し |
| [`swe_s0.py`](../../../harness/swe_s0.py) | 15,467 B | SWE-EVO | 過去記録再現用 | 開発用 7 課題のオラクル（正解実装）に対する第 1 関門誤検出の事前検証 |
| [`scb_run.py`](../../../harness/scb_run.py) | 19,564 B | SlopCodeBench | 過去記録再現用 | `sandbox.py`・`agy_port.py` 接続、プロンプト展開、連続タイムアウト・実機フック検査 |
| [`sweg_run.py`](../../../harness/sweg_run.py) | 18,335 B | SWE-Game Mode 4 | 過去記録再現用 | 2D/3D ゲームバグ修正タスクのパッケージ展開・提出回収・公式採点 |
| [`rb_run.py`](../../../harness/rb_run.py) | 19,367 B | RoadmapBench | 凍結ベンチ再現用 | コンテナ内既存リポジトリを使う単発課題実行・差分パッチ取得・公式採点 |
| [`vpb_run.py`](../../../harness/vpb_run.py) | 34,531 B | VibePrevisBench | 過去記録再現用 | 3D シーン配置課題の実行口・環境異常リトライ集計・公式採点詳細集計 |
| [`phase1_dev.py`](../../../harness/phase1_dev.py) | 1,724 B | 開発用課題保護ガード | 過去再現用（共通例外） | `config/phase1_dev.json` による SlopCodeBench / Mode 4 の開発用制限と共通例外 `NotDevError` |

---

## 2. 第 1 世代モジュール群（FeatureBench・SWE-EVO 関連）

### 2-1. `harness/fb_agy.py`
FeatureBench 公式 CLI（`fb infer`）のエージェント一覧へ `agy` をプラグインとして登録し（`register`）、実行後に作業場へ設定ファイルや OAuth トークンが漏れていないかを検査（`leak_problems`・`check_run`）します。[`config/fb_agy.json`](../../../config/fb_agy.json) を読み込み、`agy_stream` と `exitcode` に依存します。

### 2-2. `harness/fb_gate_probe.py`
外部パッケージを増やさずに課題コンテナへ標準入力経由で送り込み、Python コードの未定義名・構文エラー検出（`check_undefined`）、`pytest` 実行後のセッション単位の残存プロセス終了（`run_session`・`kill_session`）、ローダー解析とモジュール単位の import 検査（`check_imports`）を行う自己完結型プローブです。ここで検証された、未使用 import を除外し未定義名・構文エラーのみを差分検出する方式が現行の `ms_adapter.py` に引き継がれています（モジュール単位の import 検査自体は正解を誤って不合格にしたため廃止されました）。

### 2-3. `harness/fb_ground.py`
実験結果に引きずられないよう、実験前に公式テストの各項目を AST（ソースコードを構文要素の木構造として解釈する手法）で解析し、削除パッチで消された関数・クラス名（`removed_names`）と問題文を突き合わせて、課題文に根拠がある要求・残存コードから呼ばれている参照・問題文にない隠しシンボル・問題文にない隠しメッセージ文字列の 4 つに決定論的に分類する分析専用モジュールです。

### 2-4. `harness/fb_replay.py`
過去に取得した AI のパッチやオラクル（正解実装）を課題コンテナへ復元し、`fb_gate_probe.py` の第 1 関門をオフラインで一括再生して捕捉率と誤検出率を集計するスクリプトです。サイズ上限（46,080 バイト）が徹底される以前に作成されたため 57,313 バイトありますが、終了実験の記録再現用として編集せず凍結されています。

### 2-5. `harness/swe_s0.py` と `harness/swe_run.py`
`swe_s0.py` は、SWE-EVO の開発用 7 課題についてオラクル（正解実装）をコンテナへ入れた状態で第 1 関門が誤って不合格にしないか（および修正前の初期状態でも同様に落ちていた既存例外を除いても防げるか）を事前確認したスクリプトです。ここで 7 課題中 4 課題の誤検出が実測された結果、第 1 関門の対象から周辺の既存テストを外す設計変更が決まりました。`swe_run.py` は隔離コンテナ上で `agy` 実行からパッチ統合・採点までを通す最小実行口です。

---

## 3. 第 2 世代モジュール群（共通隔離層採用系）

ここから下の 4 つの実行口（`scb_run.py`・`sweg_run.py`・`rb_run.py`・`vpb_run.py`）は、現行の `ms_run.py` と同じく **共通隔離層（`sandbox.py`・`agy_port.py`・`agy_quota.py`・`model_pin.py`・`exitcode.py`）の上に構築されたベンチマーク固有接続層** です。

### 3-1. `harness/phase1_dev.py`
未開封の評価用課題を誤って実行して意図せず消費・使用してしまう事故を防ぐためのガードモジュールです。[`config/phase1_dev.json`](../../../config/phase1_dev.json) に記載された **SlopCodeBench（開発用 11 問）** と **SWE-Game Mode 4（開発用 12 ゲーム・23 ケース）** の許可リスト検証（`require_scb`・`require_mode4`）を提供し、許可外課題が指定されると `NotDevError` を送出して即座に停止させます。なお `rb_run.py`・`vpb_run.py`・`ms_run.py` はそれぞれの設定ファイル（`rb_run.json`・`vpb_run.json`・`ms_run.json`）内の `dev_tasks` を独自に検証しつつ、共通例外クラスとして `phase1_dev.NotDevError` を共有しています。

### 3-2. `harness/scb_run.py`（SlopCodeBench 実行口）
SlopCodeBench の多段階課題に対し、同一会話の継続と毎回新規会話の比較を実行し、公式採点器 `slop-code eval-snapshot` をパッケージ取得日時の固定環境変数 `UV_EXCLUDE_NEWER` 付きで呼び出します。提出物内に公式テストを乗っ取る不正ディレクトリ `.evaluation_tests/` が作られていないか検査する `reserved_present`、遮断フックが本番構成どおり機能するかを実機テストする `cmd_deny_check`、連続タイムアウト打ち切り判定（`timeout_streak`）を備えています。

### 3-3. `harness/sweg_run.py`（SWE-Game Mode 4 実行口）
2D/3D ゲームのバグ修正タスクについて、固定イメージ SHA-256 照合後に `bench gen-task --mode bugfix` で作業パッケージを展開し、`AgyPort` 経由で `agy` を実行した上でパッチを回収・公式採点します。

### 3-4. `harness/rb_run.py`（RoadmapBench 実行口）
Harbor 形式の単発課題に対し、ホスト側フォルダのマウントを行わず Docker イメージ内にあらかじめ配置されたリポジトリをそのまま作業場として起動する方式を実装しています。[`config/rb_run.json`](../../../config/rb_run.json) の `dev_tasks`（9 題）のみを許可します。現在ベンチマーク自体は凍結されています。

### 3-5. `harness/vpb_run.py`（VibePrevisBench 実行口）
3D シーン配置課題を実行・評価するモジュールです。公式イメージ内のログイン環境変数（`PATH` 等）を `docker exec` へ引き継ぐ `login_path`、評価器側の環境故障時のみ再試行を許可し失われた試行数を記録する `next_action`・`worker_lost_attempts`、評価 JSON（`claims_results` / `report.json`）から減点内訳を集計する `claim_results`・`final_aggregate` を実装しています。[`config/vpb_run.json`](../../../config/vpb_run.json) の `dev_tasks`（3 題）のみを許可します。
