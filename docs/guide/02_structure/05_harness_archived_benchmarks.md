# `harness/` 詳細解説（4）：過去ベンチマーク再現・検証用モジュール群

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点）
- **対象範囲**: すでに比較対象から終了・撤退・凍結されたベンチマークの実行および検証モジュール 11 件（`fb_agy.py`, `fb_gate_probe.py`, `fb_ground.py`, `fb_replay.py`, `swe_run.py`, `swe_s0.py`, `scb_run.py`, `sweg_run.py`, `rb_run.py`, `vpb_run.py`, `phase1_dev.py`）
- **検証済みの事実**: 上記 11 モジュールの実装、対応する単体テスト通過、および各実験ログにおける実行記録
- **未検証・検討中の範囲**: これらのモジュールは過去実験の再現可能性を保つために保持されており、今後の新規機能拡張の対象外（例外として `fb_gate_probe.py` や `phase1_dev.py` の技術要素のみ現行設計へ流用）

---

## 1. モジュール一覧（概要）

**概要**: `harness/` 内の 11 モジュールは、Multi-step SWE 採用以前に検証した 6 つのベンチマーク（FeatureBench、SWE-EVO、SlopCodeBench、SWE-Game Mode 4、RoadmapBench、VibePrevisBench）の実行・採点・記録再現のために残されています。大きく「旧第一世代（独自コンテナラッパー系：FeatureBench / SWE-EVO）」と「第二世代（共通隔離基盤 `sandbox.py`＋`agy_port.py` 採用系：SlopCodeBench / SWE-Game / RoadmapBench / VibePrevisBench）」に分かれます。

| ファイル名 | サイズ | 対象ベンチマーク | 状態区分 | 主な責務 |
| :--- | :---: | :--- | :--- | :--- |
| [`fb_agy.py`](../../../harness/fb_agy.py) | 13,450 B | FeatureBench | 過去記録再現用 | `fb infer` への `agy` エージェント登録と実行後リーク検査 |
| [`fb_gate_probe.py`](../../../harness/fb_gate_probe.py) | 39,463 B | FeatureBench / SWE-EVO | 過去再現用（技術流用元） | コンテナ内での第 1 関門（`pyflakes` 相当・コンパイル・インポート検査）実行 |
| [`fb_ground.py`](../../../harness/fb_ground.py) | 11,045 B | FeatureBench | 過去記録再現用（分析道具） | 公式テスト項目が仕様文に根拠を持つか隠し仕様かを AST で自動分類 |
| [`fb_replay.py`](../../../harness/fb_replay.py) | 57,313 B | FeatureBench | 過去記録再現用 | 過去パッチに対する第 1 関門のオフライン再生・集計（※注意：46 KB 超過旧ファイル） |
| [`swe_run.py`](../../../harness/swe_run.py) | 35,848 B | SWE-EVO | 過去記録再現用 | `H0` / `H_cots` 最小実行口・ネットワーク境界確認・公式採点 |
| [`swe_s0.py`](../../../harness/swe_s0.py) | 15,467 B | SWE-EVO | 過去記録再現用 | 事前再生ゲート検証（周辺テストが正解パッチを誤検出するかの測定） |
| [`scb_run.py`](../../../harness/scb_run.py) | 19,564 B | SlopCodeBench | 過去記録再現用 | `sandbox.py`・`agy_port.py` 接続、プロンプト展開、時間制限・`deny-check` |
| [`sweg_run.py`](../../../harness/sweg_run.py) | 18,335 B | SWE-Game Mode 4 | 過去記録再現用 | 2D/3D ゲームバグ修正タスクのパッケージ生成・提出回収・公式採点 |
| [`rb_run.py`](../../../harness/rb_run.py) | 19,367 B | RoadmapBench | 凍結ベンチ再現用 | Harbor 形式単発課題のコンテナ準備・パッチ取得・公式採点 |
| [`vpb_run.py`](../../../harness/vpb_run.py) | 34,531 B | VibePrevisBench | 過去記録再現用 | 3D シーン配置課題の実行口・診断ログ収集・公式採点集計 |
| [`phase1_dev.py`](../../../harness/phase1_dev.py) | 1,724 B | SlopCodeBench / Mode 4 / RB / VPB | 過去再現用（安全ガード） | `config/phase1_dev.json` 外（held-out）の誤実行を防ぐ検証器 |

---

## 2. 第一世代モジュール群（FeatureBench・SWE-EVO 関連）

### 2-1. `harness/fb_agy.py`
- **役割**: FeatureBench 公式 CLI（`fb infer`）の実装エージェント一覧へ `agy` をプラグインとして登録し（`register()`）、実行後のテストリークや不正アクセスがないかを検査する（`leak_problems()`, `check_run()`）。
- **入出力・依存**: `config/fb_agy.json` を読み込み、`agy_stream.py` と `exitcode.py` に依存する。
- **分離の理由**: FeatureBench 本体のコードを改変せずに外部エージェントを注入するため。

### 2-2. `harness/fb_gate_probe.py`
- **役割**: コンテナ内に標準入力経由で送り込み、Python コードの未定義名・構文エラー検出（`check_undefined`）、`pytest` 実行・セッションプロセス一括終了（`run_session`, `kill_session`）、ローダー解析・インポート検査（`check_imports`）、およびシンボル索引（`Index`）を行う自己完結型プローブ。
- **現状との接続**: ここで検証された「未使用インポートを除外して未定義名・構文エラーのみを検出する方式」が、現行の `harness/ms_adapter.py` の `PYFLAKES_SCRIPT` にそのまま受け継がれています（インポート検査自体は誤検出のため廃止）。

### 2-3. `harness/fb_ground.py`
- **役割**: ベンチマークの評価結果を見る前に、公式テストの各項目が「仕様文に根拠がある要求（`根拠：文`）」「破壊された既存参照（`根拠：参照`）」「仕様文に書かれていない隠しシンボル・隠し文字列（`隠し：名` / `隠し：文言`）」のどれに該当するかを Python AST 解析で機械分類する。
- **主要な関数**: `removed_names()`, `test_scopes()`, `scope_names()`, `scope_literals()`, `classify()`。
- **分離の理由**: 後出しバイアスなしにベンチマーク側の問題構造を定量評価する分析専用モジュールであるため。

### 2-4. `harness/fb_replay.py`
- **役割**: FeatureBench の既存実行パッチおよび正解パッチに対し、コンテナを起動して `fb_gate_probe.py` の第 1 関門をオフラインで一括再生し、捕捉率と誤検出率を集計するスクリプト。
- **補足**: このファイルは 46,080 バイトの上限運用が徹底される前に作成されたため 57,313 バイトありますが、すでに終了した実験の再現用コードとして変更せず凍結されています。

### 2-5. `harness/swe_run.py` および `harness/swe_s0.py`
- **`swe_s0.py`**: SWE-EVO の開発用 7 課題について、正解パッチに対して第 1 関門（`fb_gate_probe.py`）が誤って差し戻さないか・時間内に収まるかを事前再生するスクリプト（`t=0` 状態との対照機能付き）。ここで正解誤検出（4/7）が出たため第 1 関門の対象から周辺既存テストを除外する決定につながりました。
- **`swe_run.py`**: SWE-EVO コンテナ内で `agy` を 1 回実行し、トークン記録・パッチ統合・ネットワーク遮断確認・公式採点までを通す最小実行口。`fb_agy`, `fb_gate_probe`, `fb_replay`, `swe_s0` に依存します。

---

## 3. 第二世代モジュール群（共通隔離層採用系）

ここから下の 4 つの実行口（`scb_run.py`, `sweg_run.py`, `rb_run.py`, `vpb_run.py`）およびガード（`phase1_dev.py`）は、現行の `ms_run.py` と同じ設計思想のもと、**共通隔離層（`sandbox.py`, `agy_port.py`, `agy_quota.py`, `model_pin.py`, `exitcode.py`）の上に薄いベンチ固有アダプタ層として構築** されています。

### 3-1. `harness/phase1_dev.py`
- **役割**: [`config/phase1_dev.json`](../../../config/phase1_dev.json) に記載された許可リスト（dev 課題 ID のみ）を強制し、SlopCodeBench や SWE-Game Mode 4 などの held-out 課題を誤って実行しようとした場合に `NotDevError` を送出して即座に停止させる安全装置。

### 3-2. `harness/scb_run.py`（SlopCodeBench 実行口）
- **役割**: SlopCodeBench の多段階チェックポイント課題に対し、`H0`（会話継続）と `H0_fresh`（毎回新規会話）を実行し、公式の `slop-code eval-snapshot` を外部環境変数固定（`UV_EXCLUDE_NEWER`）のもとで呼び出す。
- **固有の仕組み**:
  - `.evaluation_tests/` フォルダを提出物内に偽造する抜け道がないか検証する `reserved_present()`。
  - フック（`search_web` と `invoke_subagent`）が本番環境で確実に遮断されるかを実機確認するサブコマンド `cmd_deny_check`（`agy_port.DENY_CHECK_PROMPT` を使用）。
  - 連続タイムアウト打ち切り（`timeout_streak`）の集計。

### 3-3. `harness/sweg_run.py`（SWE-Game Mode 4 実行口）
- **役割**: 2D/3D ゲームのバグ修正タスク（SWE-Game Mode 4）について、対象リポジトリハッシュ検証後に `bench gen-task --mode bugfix` で作業環境を構築し、`AgyPort` 経由で `agy` を実行した上でパッチを抽出し、公式評価器で採点・記録する。

### 3-4. `harness/rb_run.py`（RoadmapBench 実行口）
- **役割**: Harbor 形式の単発実装課題（RoadmapBench）を `sandbox.py`＋`agy_port.py` 上で実行する薄い接続モジュール。既存のコンテナイメージ内作業ディレクトリをマウントなしでそのまま使う方式を実装しており、現在ベンチマーク自体は凍結されています。

### 3-5. `harness/vpb_run.py`（VibePrevisBench 実行口）
- **役割**: 3D 空間配置タスク（VibePrevisBench text）を実行・評価する接続モジュール。公式コンテナ固有のログイン環境変数・PATH 引き継ぎ、不完全実行時の再試行と失われた試行回数の集計（`worker_lost_attempts`）、評価結果 JSON（`claims_results` / `report.json`）の詳細集計（`score`, `final_aggregate`）を備えています。実験撤退後は再現記録用として保持されています。
