# 04. 処理フロー（4）：過去ベンチマーク群の実行フローと現行基盤への橋渡し

- **対象コミット／時点**: `origin/main`（コミット `d3aa3b6`）ベース。
- **対象範囲**: 終了・撤退・凍結済みの 6 ベンチマーク（FeatureBench・SWE-EVO・SlopCodeBench・SWE-Game Mode 4・RoadmapBench・VibePrevisBench）における実行・検証・採点フローと、現行 `ms_run.py` への構造的発展。
- **検証済みの事実**: `harness/` 内の該当 11 モジュール（`fb_*.py`・`swe_*.py`・`scb_run.py`・`sweg_run.py`・`rb_run.py`・`vpb_run.py`・`phase1_dev.py`）のコードおよび `docs/v4/archive/*` に残された実行記録。
- **未検証・検討中の範囲**: いずれも比較対象から撤退・凍結済みであり、新規機能開発の予定はありません（公開検証の再現性確認用として保持）。

---

## 1. なぜ過去ベンチマークの実行フローを整理しておくのか

現行の Multi-step SWE 実行基盤（`ms_run.py` ＋ `ms_adapter.py` ＋ `sandbox.py` ＋ `agy_port.py`）は最初から現在のような分離構造だったわけではなく、初期に試した 6 つのベンチマークで遭遇した環境トラブルや誤検出の教訓を反映して段階的に整理されてきたものです。

具体的には、ベンチマーク公式の実行機構の内部を一部借用していた **第 1 世代（FeatureBench・SWE-EVO）** から、完全自前の共通隔離層（`sandbox.py`＋`agy_port.py`）の上に薄い接続コードだけを載せる **第 2 世代（SlopCodeBench・SWE-Game Mode 4・RoadmapBench・VibePrevisBench）** へ進化し、そこで得た教訓がそのまま現行基盤へ引き継がれています。

| 世代・ベンチマーク | 実行口モジュール | 隔離・起動の仕組み | 文脈・試行単位 | 採点方式 |
| :--- | :--- | :--- | :--- | :--- |
| 第 1 世代: FeatureBench | `fb_agy.py`・`fb_replay.py` | 公式 `fb infer` へ `agy` プラグイン登録＋独自コンテナ実行 | 単発 1 課題 | 公式 `fb eval`（新規要求テストと既存回帰テスト） |
| 第 1 世代: SWE-EVO | `swe_run.py`・`swe_s0.py` | 課題別コンテナ起動＋独自プロキシ＋基準比較 | 単発 1 リリース | 公式 pytest 評価 |
| 第 2 世代: SlopCodeBench | `scb_run.py` | `sandbox.py` ＋ `agy_port.py`（共通隔離基盤） | 多段階チェックポイント | 公式 `slop-code eval-snapshot` |
| 第 2 世代: SWE-Game Mode 4 | `sweg_run.py` | `sandbox.py` ＋ `agy_port.py`（共通隔離基盤） | 単発バグ修正 1 ケース | 公式 `bench` 固定フレーム入力採点 |
| 第 2 世代: RoadmapBench | `rb_run.py` | `sandbox.py` ＋ `agy_port.py`（共通隔離基盤・作業場マウントなし） | 単発 1 課題 | 公式 Harbor 採点 |
| 第 2 世代: VibePrevisBench | `vpb_run.py` | `sandbox.py` ＋ `agy_port.py`（共通隔離基盤＋ログイン環境引継） | 単発 3D 配置 1 課題 | 公式コンテナ評価器（`claims_results` / `report.json`） |

---

## 2. 第 1 世代のフロー：FeatureBench・SWE-EVO

### 2-1. FeatureBench 実行と過去ログ再生フロー（`fb_agy.py` → `fb_ground.py` → `fb_gate_probe.py` → `fb_replay.py`）
1. **エージェント登録と実行（`fb_agy.py`）**: `register()` が FeatureBench 公式のエージェント登録テーブルへ `agy` を注入し、[`config/fb_agy.json`](../../../config/fb_agy.json) の設定（`gemini-4-hydrogen-medium`、SHA-512 検証済みバイナリ）で `fb infer` を駆動しました。実行後は `leak_problems()` で作業領域へのトークンや設定ファイル漏洩を検査しました。
2. **公式テストの根拠分類（`fb_ground.py`）**: 実験結果を見ずに公式テストの各関数が呼び出す識別子とメッセージ文字列を AST（抽象構文木）で解析し、問題文と削除実装パッチを突き合わせて、課題文に根拠がある要求・残存コードが参照している機能・問題文にない隠し識別子・問題文にない隠し文言の 4 分類を決定論的に付与しました。
3. **第 1 関門のオフライン再生（`fb_replay.py` ＋ `fb_gate_probe.py`）**: 既に取得したパッチおよびオラクル（正解実装）を課題コンテナへ復元し、`fb_gate_probe.py` を標準入力で送り込んで未定義名・構文エラー・モジュール単位の import 検査・編集位置周辺の既存テストを実行しました。この再生フローで、絶対数での判定はライブラリ既存警告で誤検出を起こすこと、およびモジュール単位の強制 import 検査が正解実装まで不合格にしてしまうことが判明し、現行 `ms_adapter.py` の差分評価方式と import 検査廃止につながりました。

### 2-2. SWE-EVO 実行と事前ゲート検証フロー（`swe_s0.py` → `swe_run.py`）
1. **事前ゲート検証（`swe_s0.py`）**: 開発用 7 課題のオラクル（正解実装）をコンテナへ適用し、変更箇所に関係する周辺の既存テスト群を抽出（`test_cmd_of`）して実行しました。修正前の初期状態から既に落ちていた同一例外を除外する対照処理を入れてもなお、リリース変更に伴う意図的なテスト書き換え箇所で 7 課題中 4 課題の正解実装が誤って不合格になったため、第 1 関門の対象から周辺の既存テストを外す設計変更に至りました。
2. **最小実行口（`swe_run.py`）**: `isolate()` と `net_check()` で隔離したコンテナ内で `agy` を 1 回実行し、トークンログ・パッチ統合（`merge_patches`）・公式採点（`score`）までを通すフローを構成しました。

---

## 3. 第 2 世代のフロー：共通隔離層上の 4 ベンチマーク

第 2 世代の 4 モジュールは、開発用課題のみに制限するガード（`scb_run.py`・`sweg_run.py` は `phase1_dev.py` 経由で `config/phase1_dev.json` を検査、`rb_run.py`・`vpb_run.py` は各自の設定ファイル `rb_run.json`・`vpb_run.json` の `dev_tasks` を検査して `phase1_dev.NotDevError` を共有）を通過したあと、共通手順 `sandbox.ensure_egress()` → `sandbox.start()` → `agy_port.AgyPort.install()` → `sandbox.net_check()` でコンテナを構築する点が揃っています。

### 3-1. SlopCodeBench（`scb_run.py`）
1. **事前実機テスト（`cmd_deny_check`）**: `agy_port.DENY_CHECK_PROMPT` を実験時と同一構成のコンテナ内 `agy` に送り、`search_web` と `invoke_subagent` の双方が `PreToolUse` フックで拒否され完了扱いにならないことを実機確認します（`deny_verdict()`）。
2. **多段階チェックポイントの実行（`run_problem`）**: `render_prompts()` で課題定義から各段階のプロンプトを展開し、同一会話継続または毎回新規コンテナ・新規会話（コードファイルのみ引き継ぐ）で実行します。同じ課題で 2 回連続タイムアウトが発生した場合は `timeout_streak()` で打ち切ります。
3. **抜け道防止と環境固定採点（`evaluate`）**: 提出物回収時に不正フォルダ `.evaluation_tests/` が作られていないか `reserved_present()` で検証した上で、公式採点器 `slop-code eval-snapshot` に `include_os_env: true` とパッケージ取得日時固定変数 `UV_EXCLUDE_NEWER`・`HUID`/`HGID=1000` を渡して完全な再現性を確保しました。

### 3-2. SWE-Game Mode 4（`sweg_run.py`）
固定ハッシュを照合済みのゲームバンドルから `bench gen-task --mode bugfix` を実行し、AI に見せる領域のみを展開して 1 ケース 3,600 秒上限で `AgyPort` を 1 回呼び出します。タイムアウトや異常終了時は公式手順どおり提出物を破棄して未解決（0 点）として母数に残し、正常終了時は変更パッチを公式採点へ渡して結果を集計（`aggregate()`）します。

### 3-3. RoadmapBench（`rb_run.py`）
ホスト側ディレクトリのマウント（`workspace=None`）を行わず、Docker イメージ内部にあらかじめ配置されているリポジトリをそのまま作業場として起動する方式です。終了後はコンテナ内の `git diff`（`save_changes()`）を回収し、別ステップで公式採点へ渡します。

### 3-4. VibePrevisBench（`vpb_run.py`）
公式イメージ内の Python やレンダリング用環境変数が非対話コマンド実行では読まれないため、ログインシェルから `PATH` とプロキシ変数を抽出して `AgyPort` へ渡します（`login_path`）。また評価側の環境失敗（`environment_failure`）と AI 側のタイムアウトを厳密に区別し、環境異常時のみ `next_action()` が指定上限内で再実行（失われた試行数を `worker_lost_attempts` に記録）し、`claims_results.json`・`report.json` から各配置項目の減点内訳を集計します。

---

## 4. 過去ベンチマークから現行 `ms_run.py` へ受け継がれた設計要素

これらの試行錯誤と実行フローの構築経験が、現行の Multi-step SWE 実行基盤に次の 3 つの設計要素として引き継がれています。

- **第 2 世代の共通隔離層の完成**: `scb_run.py` と `sweg_run.py` で磨かれた `sandbox.py`＋`agy_port.py` のインターフェースが、書き直しなしでそのまま `ms_run.py` へ流用されました。
- **第 1 関門の誤検出回避ロジック**: `fb_replay.py` と `swe_s0.py` で判明した絶対数評価による誤検出と周辺既存テストによる誤検出の教訓が、現行 `ms_adapter.py` の `begin_unit()` による開始時差分評価とテスト絞り込み方針にそのまま実装されました。
- **制御核 `core.py` の分離**: 各ベンチマーク実行口に差し戻しループや状態管理を重複実装するとバグが増えるため、状態遷移・差し戻し・非退行積み上げを `core.Chain` に集約し、ベンチマーク固有層を `ms_run.py` と `ms_adapter.py` のみに薄く保つ現行構造が完成しました。
