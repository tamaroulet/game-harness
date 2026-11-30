# 処理フロー（4）：過去ベンチマーク群の実行フローと現行基盤との接続差分

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点）
- **対象範囲**: 終了・撤退・凍結済みの 6 ベンチマーク（FeatureBench、SWE-EVO、SlopCodeBench、SWE-Game Mode 4、RoadmapBench、VibePrevisBench）における実行・検証・採点フローと、現行 `ms_run.py` との構造的違い
- **検証済みの事実**: `harness/` 内の該当 11 モジュール（`fb_*.py`, `swe_*.py`, `scb_run.py`, `sweg_run.py`, `rb_run.py`, `vpb_run.py`, `phase1_dev.py`）のコードおよび `docs/v4/archive/*` の実行記録
- **未検証・検討中の範囲**: いずれも比較検証から撤退・凍結済みであり、新規機能開発の予定はない（再現性確認用の保持のみ）

---

## 1. 世代別の構造比較（概要）

**概要**: 過去ベンチマークの実行系は、**第一世代（FeatureBench / SWE-EVO）** と **第二世代（SlopCodeBench / SWE-Game / RoadmapBench / VibePrevisBench）** で構成が大きく異なります。第一世代はベンチマーク公式の Docker 起動機構の内部を一部借用し、外部スクリプトから第 1 関門の再生検証を当てていました。第二世代ではそこから脱却し、現行の `ms_run.py` と同じ共通隔離基盤（`sandbox.py`＋`agy_port.py`）を採用したため、ベンチ固有コードが大幅に薄くなりました。

| 世代・ベンチマーク | 実行口モジュール | 隔離・起動の仕組み | 文脈・試行単位 | 採点方式 |
| :--- | :--- | :--- | :--- | :--- |
| **第 1 世代**：FeatureBench | `fb_agy.py`, `fb_replay.py` | 公式 `fb infer` へ `agy` プラグイン登録＋独自コンテナ実行 | 単発 1 課題 | 公式 `fb eval`（F2P / P2P） |
| **第 1 世代**：SWE-EVO | `swe_run.py`, `swe_s0.py` | 課題別コンテナ起動＋独自プロキシ＋ホスト基準比較 | 単発 1 リリース | 公式 pytest 評価 |
| **第 2 世代**：SlopCodeBench | `scb_run.py` | **`sandbox.py` + `agy_port.py`**（共通隔離基盤） | 多段階チェックポイント（`H0` / `H0_fresh`） | 公式 `slop-code eval-snapshot` |
| **第 2 世代**：SWE-Game Mode 4 | `sweg_run.py` | **`sandbox.py` + `agy_port.py`**（共通隔離基盤） | 単発バグ修正 1 ケース | 公式 `bench` 固定リプレイ採点 |
| **第 2 世代**：RoadmapBench | `rb_run.py` | **`sandbox.py` + `agy_port.py`**（共通隔離基盤） | 単発 1 課題（作業場マウントなし） | 公式 Harbor 採点 |
| **第 2 世代**：VibePrevisBench | `vpb_run.py` | **`sandbox.py` + `agy_port.py`**（共通隔離基盤＋ログイン環境引継） | 単発 3D 配置 1 課題 | 公式コンテナ評価器（`claims_results` / `report.json`） |

---

## 2. 第一世代のフロー：FeatureBench・SWE-EVO

### 2-1. FeatureBench 実行と過去ログ再生フロー（`fb_agy.py` → `fb_ground.py` → `fb_gate_probe.py` → `fb_replay.py`）
1. **エージェント登録と実行（`fb_agy.py`）**:
   - `register()` が FeatureBench 内部のエージェント登録テーブルへ `agy` を注入し、`config/fb_agy.json` の設定（`gemini-4-hydrogen-medium`、SHA-512 検証済みバイナリ）で `fb infer` を駆動しました。
   - 実行後は `leak_problems()` でコンテナ内の不正なテストファイルアクセスやネットワーク異常を検査しました。
2. **公式テストの根拠分類（`fb_ground.py`）**:
   - 実験結果を見ずに、公式テストの各関数が呼び出すシンボルと検証文字列を AST 解析し、`removed_names()`（実装削除パッチで消された定義）および課題文と突き合わせて「根拠：文」「根拠：参照」「隠し：名」「隠し：文言」の 4 分類を決定論的に付与しました。
3. **第 1 関門のオフライン再生（`fb_replay.py` ＋ `fb_gate_probe.py`）**:
   - 既に記録されたベースラインパッチおよび正解パッチを課題コンテナへ復元（`restore()`）し、コンテナ内へ `fb_gate_probe.py` を送り込んで、未定義名・構文エラー・モジュールインポート検査・編集位置周辺の既存テストを実行しました。
   - この再生フローで「絶対数での判定が誤検出を招くこと」と「モジュール単位の強制インポート検査が正解パッチまで落とすこと」が判明し、現行 `ms_adapter.py` の設計（段階開始時との差分評価＋インポート検査除外）が生まれました。

### 2-2. SWE-EVO 実行と事前ゲート検証フロー（`swe_s0.py` → `swe_run.py`）
1. **事前ゲート検証（`swe_s0.py`）**:
   - 開発 7 課題の正解パッチを `start_box()` へ適用し、変更箇所に関係する既存テスト群を抽出（`test_cmd_of`）して実行しました。`t=0`（修正前状態）から既に落ちている同一例外を除外する対照処理を入れてもなお、リリース変更に伴う正当なテスト書き換えが誤検出された（4/7 課題）ため、周辺既存テストを第 1 関門の対象から外す決定に至りました。
2. **最小実行口（`swe_run.py`）**:
   - `isolate()` と `net_check()` で隔離したコンテナ内で `agy` を 1 回実行し、トークンログ・パッチ統合（`merge_patches`）・公式採点（`score`）までを一気通貫で処理するフローを構成しました。

---

## 3. 第二世代のフロー：共通隔離層上の 4 ベンチマーク

第二世代の 4 モジュールはすべて `phase1_dev.py` による dev 限定チェックを通過した後、`sandbox.ensure_egress()` → `sandbox.start()` → `agy_port.AgyPort.install()` → `sandbox.net_check()` という共通手順でコンテナを構築する点が共通しています。以下では各ベンチマーク固有の処理フローの違いを詳述します。

### 3-1. SlopCodeBench（`scb_run.py`）
1. **事前実機テスト（`cmd_deny_check`）**:
   - `agy_port.DENY_CHECK_PROMPT` を本番同一構成のコンテナ内 `agy` に送り、`search_web` と `invoke_subagent` の双方が `PreToolUse` フックで拒否され `DONE` にならないことを実測検証します（`deny_verdict()`）。
2. **多段階チェックポイントの実行（`run_problem`）**:
   - `render_prompts()` で課題定義から各チェックポイントのプロンプトを展開し、`H0`（全チェックポイントを同一 `AgyPort` セッションで `start` → `send` 継続）または `H0_fresh`（毎回新しいコンテナと `port.start()` を起動しコードファイルのみ引き継ぐ）で実行します。
   - 同じ課題で 2 回連続タイムアウトが発生した場合は `timeout_streak()` 判定によりその問題の残りを打ち切ります。
3. **抜け道防止と環境固定採点（`evaluate`）**:
   - 提出物スナップショット回収時、`reserved_present()` によりエージェントが作業場に不正な `.evaluation_tests/` ディレクトリを偽造していないか検査します（存在すれば無効記録）。
   - 公式採点器 `slop-code eval-snapshot` のイメージ再ビルド暴走を防ぐため、`env_config_with_os_env()` で環境設定に `include_os_env: true` を注入し、タイムスタンプ固定変数 `UV_EXCLUDE_NEWER` と `HUID`/`HGID=1000` を渡して完全な再現性を確保しました。

### 3-2. SWE-Game Mode 4（`sweg_run.py`）
1. **課題展開と実行（`run_case`）**:
   - 固定ハッシュを照合済みのゲームバンドル（`check_image`）から `bench gen-task --mode bugfix` を実行し、エージェントに見せる `visible` 領域のみを展開します。
   - 1 ケース 3,600 秒上限で `AgyPort` を 1 回呼び出し、タイムアウトまたは非ゼロ終了コードの場合は公式手順どおり提出物を破棄して `resolved: false`（0 点）として集計母数に残します。
2. **提出回収と公式採点（`collect_and_evaluate`）**:
   - エージェントの変更パッチを取り出して公式採点へ渡し、目標経路と既存経路の通過数を集計します（`aggregate()`）。

### 3-3. RoadmapBench（`rb_run.py`）
1. **イメージ内作業場の直接使用（`run_task`）**:
   - Harbor 形式の課題ですが、ホスト側からのディレクトリマウント（`workspace=None`）を行わず、Docker イメージ内部に最初から焼き込まれているリポジトリをそのまま作業場として起動します。
   - エージェント実行後はコンテナ内の `git diff`（`save_changes()`）をパッチとして回収し、別採点ステップ（`verify()`）でパッチを当てて評価します。

### 3-4. VibePrevisBench（`vpb_run.py`）
1. **ログイン環境変数の引き継ぎと異常リトライ（`login_path`, `next_action`）**:
   - 公式ベースイメージ内の Python/レンダリング環境変数が非インタラクティブ `docker exec` では読まれないため、ログインシェルの `PATH` とプロキシ変数を抽出して `AgyPort(..., env=...)` に明示的に渡します。
   - コンテナ側の評価失敗（`environment_failure`）とエージェント側のタイムアウト・失敗を厳密に区別し、環境異常時のみ `next_action()` が指定上限内で自動再実行（損失試行を `worker_lost_attempts` に記録）を行います。
2. **詳細スコア集計（`score`, `final_aggregate`）**:
   - 採点出力の `claims_results.json` と `report.json` から各配置クレームの減点内訳、テレポート異常の有無、総合スコアを自動集計します。

---

## 4. 過去ベンチマークから現行 `ms_run.py` へ受け継がれた設計要素

これらの過去実行フローの構築と撤退の経験が、現在の Multi-step SWE 実行フローに以下の形で結実しています：
- **第 2 世代の共通隔離層の完成**: `scb_run.py` と `sweg_run.py` で磨かれた `sandbox.py`＋`agy_port.py` のインターフェースが、そのまま無改変で `ms_run.py` に流用された。
- **第 1 関門の誤検出回避ロジック**: `fb_replay.py` と `swe_s0.py` で判明した「絶対数評価の誤検出」と「周辺既存テストの誤爆」の教訓が、`ms_adapter.py` の `begin_unit()` 差分評価と `split_preexisting()` にそのまま実装された。
- **制御核 `core.py` の分離**: 各ベンチ実行口にループ制御を書くと重複とバグが増えるため、状態遷移・差し戻し・非退行積み上げを `core.Chain` に集約し、ベンチ固有層を `ms_run.py` と `ms_adapter.py` のみに薄く保つ現行構造が完成した。
