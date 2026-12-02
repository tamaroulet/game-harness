# 02. 処理フロー（2）：実行隔離・不正回避防止・利用枠とリソース監視の仕組み

- **対象コミット／時点**: `origin/main`（コミット `d3aa3b6`）ベース。
- **対象範囲**: 公平な比較実験と安全な無人実行を保証する 6 つの防御層（ネットワーク隔離、ツール遮断フック、非 root 権限分離、モデル固定照合、利用枠・予算・WSL リソース監視、非公開データ漏洩防止）の具体的な動作フロー。
- **検証済みの事実**: [`harness/sandbox.py`](../../../harness/sandbox.py)・[`harness/agy_port.py`](../../../harness/agy_port.py)・[`harness/model_pin.py`](../../../harness/model_pin.py)・[`harness/ms_run.py`](../../../harness/ms_run.py)・[`harness/ms_watch.py`](../../../harness/ms_watch.py)・[`harness/phase1_dev.py`](../../../harness/phase1_dev.py)・`config/agy_sandbox/*` の実実装、単体テスト、および実機でのフック遮断確認・ネットワーク境界確認・基準測定結果。
- **未検証・検討中の範囲**: なし（`main` に統合済みの現行運用仕様。将来 Phase 2 で Unity と接続する際は、Windows ホスト側クローン連携の境界検証を追加する予定です）。

---

## 1. なぜ多層防御をプログラムで強制する必要があるのか

自律型 AI エージェントを普通のターミナル上でそのまま動かすと、たとえプロンプトに注意書きを書いていても、① 外部のパッケージ配布サイトや公開リポジトリを検索して正解コードを拾ってくる、② サブエージェントを起動してモデル指定や消費計測をすり抜ける、③ 採点用テストやフック設定を自分で書き換える、④ 無限リトライやビルド暴走でローカル PC のメモリや定額利用枠を使い切る、といった問題が起こり得ます。

そこで本リポジトリでは、プロンプトによるお願いではなく、OS 権限・Docker ネットワーク・事前フック・事後ハッシュ照合の多層防御によって物理的・機械的に遮断しています。

```text
多層防御の全体構造

ホスト環境（WSL2 / Python）
├── 事前チェック: model_pin 設定点検 / quota_guard 残枠確認 / 開発用限定チェック
├── 並行監視: ms_watch.py（5 秒ごとに空きメモリ・ディスク監視 → 危険時のみ kill -9）
└── 事後監査: フック SHA-256 照合 / 遮断ツール DONE 実行ゼロ確認 / 出力内モデル名一致照合
        │
        ▼ コンテナ起動・資源投入（agy 本体・OAuth トークン・hooks.json を root 所有 444 で配置）
実装コンテナ（非 root uid 1000・作業場 /app 所有）
├── PreToolUse フック: search_web 等 28 種・invoke_subagent 等 4 種を事前拒否
├── 制限時間制御: --print-timeout + 強制終了 + 残存ユーザープロセス全停止（kill -9 -1）
└── 通信出口: HTTP/HTTPS Proxy 設定経由のみ許可
        │
        ▼
Docker 内部ネットワーク（--internal: デフォルトゲートウェイなし・生 TCP 通信不可）
        │
        ▼
許可リストプロキシ（tinyproxy:8888・FilterDefaultDeny Yes）
└── HTTPS 443 の 3 ドメインのみ許可（Google API 宛先 3 件）。PyPI / GitHub / npm 等は 403 遮断
```

---

## 2. ネットワーク隔離と許可リストプロキシのフロー（`sandbox.py`・`netcheck.py`）

### 2-1. プロキシ構築と安全再利用（`sandbox.ensure_egress`）
1. Docker の内部専用ネットワーク（`scb-int`、`--internal` オプション付き）を作成します。`--internal` ネットワークには外部への経路（デフォルトゲートウェイ）が存在しないため、設定を無視して直接外部 IP へ接続しようとしてもカーネルレベルで失敗します。
2. `egress_inputs(net)` が `egress.Dockerfile`・`tinyproxy.conf`・許可ドメイン一覧から生成した完全一致フィルタ（`filter`）の 3 点を結合して SHA-256 ハッシュを計算し、イメージタグ `scb-egress:tinyproxy-<12桁ハッシュ>` を決めます。これにより、設定が変わらない限り不要なイメージ再ビルド（名前なしイメージの蓄積）を防ぎます。
3. 既存の `scb-egress` コンテナが同じイメージで動いていればそのまま再利用（`reuse`）します。もしイメージ変更により作り直す必要がある場合でも、`attached()` で内部ネットワーク上に別の実行中コンテナが見つかれば再作成を拒否（`refuse`）し、並行稼働中の他タスクの通信を切断しないよう保護します。
4. 新規起動時はプロキシコンテナを通常ネットワーク（`bridge`）と内部ネットワーク（`scb-int`）の双方へ繋ぎます。一方、実装コンテナは `scb-int` だけに繋ぎ、`HTTP_PROXY` / `HTTPS_PROXY` 経由で `tinyproxy`（ポート `8888`）へ通します。`tinyproxy.conf` の `FilterDefaultDeny Yes` と `ConnectPort 443` により、次の **3 ドメインの HTTPS 通信以外はすべて 403 遮断** されます。
   - `daily-cloudcode-pa.googleapis.com`
   - `oauth2.googleapis.com`
   - `www.googleapis.com`

### 2-2. 起動前境界検証（`sandbox.net_check` → `config/agy_sandbox/netcheck.py`）
各段階の開始前、AI を起動する直前に [`config/agy_sandbox/netcheck.py`](../../../config/agy_sandbox/netcheck.py) をコンテナの標準入力へ流し込んで実行します（検査ファイルをコンテナ内に残さない仕組み）。次の 4 点を実測し、`/tmp` 等に残留ファイルが増えなかった場合のみ `BOUNDARY_OK` を返します。

1. 許可 3 ドメインへプロキシ経由で到達できること。
2. 遮断リスト 22 URL（PyPI およびミラー、npm、Yarn、crates.io、Go Proxy、GitHub、HuggingFace 等）がプロキシ経由で `blocked` になること。
3. プロキシ環境変数を無効にした直接通信および `1.1.1.1:443` への生ソケット接続が失敗すること。
4. `pip download`（PyPI および GitHub 指定）が失敗すること。

### 2-3. Multi-step SWE `setup.sh` 用の一時的ネットワーク開放の扱い
`pandas` 課題の事前準備スクリプト `setup.sh` のみ、段階開始時に仮想環境と Python 処理系を取得する必要があります。この処理は AI エージェントのターン外で `ms_run.overlay_and_setup()` が管理者権限（root）として実行し、`setup.sh` の間だけ `bridge` ネットワークを一時接続した上で `try...finally` で確実に切断します。その後 `docker inspect` で `scb-int` のみに戻ったことを検証し、さらに上記 `net_check` を再通過してから AI を起動します。

---

## 3. ツール遮断フックと改ざん検知のフロー（`agy_port.py`）

ネットワーク遮断だけでは、モデルサーバー側で代理実行される Web 検索ツール（`search_web`）や、親セッションのモデル固定・ログ記録の管轄外で別モデルを起動し得るサブエージェント機能（`invoke_subagent`・`run_workflow`）を止められません。これらを防ぐため、事前フックによる遮断と事後監査の二段構えをとっています。

### 3-1. `PreToolUse` フック配置と権限ロック（`agy_port.install`）
1. [`config/agy_sandbox/hooks.json`](../../../config/agy_sandbox/hooks.json)（ツール実行直前 `PreToolUse` でツール名を正規表現一致させる定義）と、`deny_web.sh`・`deny_subagent.sh` をコンテナ内の `/opt/agy-hooks/` および `uid 1000` の `~/.gemini/config/hooks.json` へ配置します。
2. 所有者を `root:root` とし、親ディレクトリを sticky bit 付き `1777`、`hooks.json` 等を読み取り専用 `444` に固定します。非 root の AI（`uid 1000`）はこれらを変更・削除できません。
3. 配置直後に元ファイルの SHA-256 から単一の期待指紋（`hooks_fingerprint`）を計算して保持します。

### 3-2. ターン終了後のツール実行・改ざん事後監査（`agy_port.AgyPort._turn`）
各ターンが終了した直後、戻り値の `stream-json` ログとコンテナ内実ファイルを検査します。

1. **遮断対象ツール実行検査（`denied_tool_steps`）**: Web 系 28 種（`WEB_TOOLS`）およびサブエージェント・ワークフロー系 4 種（`SUBAGENT_TOOLS`）の計 32 ツールについて、`step_update` イベントの状態を順に確認します。1 つでもフック拒否の形跡なく `state == "DONE"` で完了していれば違反と判定し、`turn_valid()` が `False` を返してそのターンを無効化します（`agy` 1.5.3 では `search_web` 遮断時は `tool_info.error` に拒否記録が入り、`invoke_subagent` 遮断時は `step_type == "subagent"`・`state == "ERROR"`・起動数 0 となる実測挙動に基づき正確に判別しています）。
2. **フックファイル改ざん検査（`hook_shas`）**: 将来 root 権限で動かすベンチマーク条件が生じた場合も想定し、終了後にコンテナ内で `sha256sum` を再計算して事前の `hooks_fingerprint` と一致しなければ即座に無効化します。

---

## 4. モデル固定とタイムアウト・プロセス回収のフロー（`model_pin.py`・`agy_port.py`）

1. **実行前検査（`model_pin.require_implementer`）**: 設定に `model_flag`・`model_name`・`stream-json` 出力指定が揃っていなければ起動しません（`agy` の通常 `json` 出力には使用モデル名が載らないため `stream-json` を強制しています）。
2. **実行後一字一句照合（`model_pin.check_reported`）**: ターン終了時に `stream-json` の `init` イベントから抽出したモデル文字列を、設定値（`gemini-4-hydrogen-medium`）と一字一句比較します。空または不一致の場合、そのターンを失敗扱いとし、`ms_run.py` 側でも `ModelPinError` を送出して当該段階の採点を中止します。
3. **二重タイムアウトと残存プロセスの強制終了**: `agy` CLI には段階残り時間より 20 秒短い `--print-timeout` を渡して自発的なクリーン終了（終了コード `3`）を促し、それでも終了しない場合はホスト側の強制タイムアウト（終了コード `124`）で止めます。タイムアウト発生時は `sandbox.stop_user()` がコンテナ内の該当ユーザー全プロセスへ `kill -9 -1` を送り、ゾンビ以外の残存プロセスが 0 になるまで確認します。

---

## 5. 実験予算・利用枠安全弁・ホストリソース監視のフロー

個人定額利用枠とローカル計算機（WSL2）を安全に保護するため、役割を 3 つに分離して監視しています。

1. **利用枠の枯渇寸前安全弁（`agy_port.quota_check`）**: 各段階の開始直前に `agy_quota.read()` で残量を取得し、[`config/agy_sandbox.json`](../../../config/agy_sandbox.json) の `quota_guard`（Gemini 週間 5% 未満、または 5 時間 10% 未満）を下回っている場合は新しい段階へ進まず安全停止します。
2. **実験単体の消費上限（`ms_run.run_limit`）**: 日常利用と混ざる週次割合ではなく、実験単体の非キャッシュトークン累計（入力＋出力、`run_tokens < 12,000,000`）と経過時間（`run_seconds < 172,800` 秒）を段階開始前に確認します。
3. **WSL メモリ・ディスク監視（`ms_watch.py`）**: 実行コマンドと並行してホスト側で起動し、5 秒ごとに `/proc/meminfo` の `MemAvailable`（既定下限 1.5 GiB）と `/var/lib/docker` の空き容量（既定下限 10.0 GiB）、および `docker stats` を記録します。下限を割り込んだ場合のみ実装コンテナ内の `agy` プロセスを停止し、ホスト全体の凍結や強制終了（OOM）を防ぎます。

---

## 6. 非公開評価データの漏洩・誤実行防止フロー

1. **実行時ガード**: `ms_run.require_dev()` は `config/ms_run.json` の `dev_tasks`（開発用 2 題）以外は実行を拒否します（同様に `rb_run.py` は `config/rb_run.json` の `dev_tasks`、`vpb_run.py` は `config/vpb_run.json` の `dev_tasks` で制限して `phase1_dev.NotDevError` を送出し、`scb_run.py`・`sweg_run.py` は [`harness/phase1_dev.py`](../../../harness/phase1_dev.py) 経由で [`config/phase1_dev.json`](../../../config/phase1_dev.json) の許可リストを強制します）。
2. **保管分離**: 未開封の評価用課題 ID や並び順リストは Git リポジトリ外のローカル秘匿領域にのみ保管し、公開リポジトリには課題数・言語内訳・SHA-256 ハッシュのみを記載します。
3. **公開前スキャン**: 新規資料や設定を PR する前には、秘匿リストを照合して公開ファイルへの未開封課題 ID 混入を検知するチェッカー（ヒット数 0 確認）を手元で実行し、情報流出を防いでいます。
