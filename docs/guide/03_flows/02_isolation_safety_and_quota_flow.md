# 処理フロー（2）：実行隔離・不正回避防止・利用枠とリソース監視の仕組み

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点）
- **対象範囲**: 公平な比較実験と安全な無人実行を保証する 6 つの防御層（ネットワーク隔離、ツール遮断フック、非 root 権限分離、モデル固定照合、利用枠・予算・WSL リソース監視、非公開データ漏洩防止）の具体的な動作フロー
- **検証済みの事実**: `sandbox.py`, `agy_port.py`, `model_pin.py`, `ms_run.py`, `ms_watch.py`, `phase1_dev.py`, `config/agy_sandbox/*` の実実装、単体テスト、および実機での `deny_check`・`netcheck`・ベースライン実走結果
- **未検証・検討中の範囲**: なし（`main` に統合済みの現行運用仕様。将来 Phase 2 の Unity 接続時は Windows ホスト側クローン連携の境界を追加予定）

---

## 1. 防御層の全体構造（概要）

**概要**: 自律型コーディングエージェントを隔離なしで実行すると、「外部サイトやパッケージリポジトリから正解コードや解答付きライブラリを検索・取得する」「サブエージェントを勝手に起動してモデル固定や利用量計測をすり抜ける」「評価用テストファイルを改ざんする」「メモリ暴走や無制限リトライでホスト環境や定額利用枠を枯渇させる」といった問題が生じます。本リポジトリでは、これらをプロンプトによるお願いではなく、OS・Docker・ネットワーク・フック・事後監査の多層防御によって機械的に遮断しています。

```mermaid
flowchart TB
    HOST["ホスト環境 (WSL2 / Python)<br>・トークン原本管理・model_pin事前検査<br>・ms_watch.py メモリ/ディスク常時監視"]
    NET["Docker 内部ネットワーク (--internal)<br>外部直接通信・生TCP接続すべて遮断"]
    PROXY["許可リストプロキシ (tinyproxy:8888)<br>Google Gemini API 3ドメインのみ許可<br>PyPI / GitHub / npm / crates / Go等は403遮断"]
    BOX["実装コンテナ (非root uid 1000)<br>・/app 作業場所有 (uid 1000)<br>・/opt/agy-hooks & hooks.json (root所有 444)<br>・--print-timeout ＆ タイムアウト時 kill -9 -1"]
    AUDIT["事後監査 (AgyPort / ms_run)<br>・フック SHA-256 照合<br>・遮断ツール DONE 実行ゼロ確認<br>・出力ストリーム内モデル名一致照合"]

    HOST -->|"agy + token + hooks 配置"| BOX
    BOX -->|"HTTP/HTTPS Proxy経由のみ"| NET
    NET --> PROXY
    PROXY -->|"HTTPS 443"| API["Google API 3宛先のみ"]
    BOX -->|"終了後 stream-json & sha256sum"| AUDIT
```

---

## 2. ネットワーク隔離と許可リストプロキシのフロー（`sandbox.py`・`netcheck.py`）

### 2-1. プロキシ構築と安全再利用（`sandbox.ensure_egress`）
1. Docker の内部専用ネットワーク（`scb-int`、`--internal` オプション付き）を作成します。`--internal` が付いたネットワークにはデフォルトゲートウェイが存在しないため、外部インターネットへの直接 TCP 接続はカーネルレベルで不可能です。
2. `egress_inputs(net)` が `egress.Dockerfile`・`tinyproxy.conf`・許可ドメイン一覧から生成した正規表現 `filter` ファイル（完全一致 `^domain$` 形式）の 3 点を結合して SHA-256 ハッシュを計算し、イメージ名 `scb-egress:tinyproxy-<12桁ハッシュ>` を決定します。これにより、設定変更がない限り不要な再ビルド（ダングリングイメージ生成）を起こしません。
3. 既存の `scb-egress` コンテナが同一イメージで稼働中であれば再利用（`reuse`）します。イメージが更新された場合でも、`attached()` によって他の実装コンテナが `scb-int` に接続中であれば再作成を拒否（`refuse`）し、並行実行中の他タスクの通信を切断しないよう保護します。
4. `replace` 時はプロキシコンテナを `bridge`（外部接続可能）と `scb-int`（内部）の双方に接続して起動します。実装コンテナ側は `scb-int` のみに接続し、`HTTP_PROXY` / `HTTPS_PROXY` 経由でのみ `tinyproxy`（ポート 8888）へ到達できます。`tinyproxy.conf` の `FilterDefaultDeny Yes` と `ConnectPort 443` により、以下の **3 ドメインの HTTPS 通信以外すべて 403 Filtered で拒否** されます：
   - `daily-cloudcode-pa.googleapis.com`
   - `oauth2.googleapis.com`
   - `www.googleapis.com`

### 2-2. 起動前境界検証（`sandbox.net_check` → `config/agy_sandbox/netcheck.py`）
各作業段階の開始前、実装エージェントを起動する直前に `netcheck.py` をコンテナの標準入力へ流し込んで実行します（コンテナ内に検査スクリプトファイルを残さない設計）。`netcheck.py` は以下を実測検証し、すべて通過して `/tmp` や `~/.cache` に残留ファイルが増えない場合のみ `BOUNDARY_OK` を出力します：
1. 許可 3 ドメインへプロキシ経由で到達できること（200 等の HTTP 応答）。
2. 遮断リスト 22 URL（PyPI・中国ミラー、npm、Yarn、crates.io、Go Proxy、GitHub、HuggingFace 等）がプロキシ経由で `blocked` になること。
3. プロキシ環境変数を無効にした直接通信（`direct`）および `1.1.1.1:443` への生ソケット接続が失敗すること。
4. `pip download`（PyPI および GitHub 指定）が失敗すること。

### 2-3. Multi-step SWE `setup.sh` 用の一時的ネットワーク開放の扱い
`pandas` 課題の `setup.sh` のみ、段階開始時に仮想環境と Python インタプリタを取得する必要があります。この処理は実装エージェントのターン外で `ms_run.overlay_and_setup()` が root として実行し、`setup.sh` の間だけ `docker network connect bridge` で一時接続して `try...finally` で確実に `disconnect` します。その後、`docker inspect` で接続ネットワークが `[scb-int]` のみであることを検証し、続けて上記 `net_check` を再通過してからエージェントを起動します。

---

## 3. ツール遮断フックと改ざん検知のフロー（`agy_port.py`）

ネットワーク遮断だけでは、モデルサーバー側で代理実行される `search_web` ツールや、親セッションのモデル固定・ログ記録の管轄外で別モデルを起動できる `invoke_subagent` / `run_workflow` ツールを止められません。これらを防ぐため、以下の二段構え（事前遮断＋事後検査）を実装しています。

### 3-1. `PreToolUse` フック配置と権限ロック（`agy_port.install`）
1. `config/agy_sandbox/hooks.json`（`PreToolUse` で対象ツール名を正規表現マッチし各スクリプトを起動）と、`deny_web.sh`・`deny_subagent.sh` をコンテナ内の `/opt/agy-hooks/` および `uid 1000` の `~/.gemini/config/hooks.json` へ配置します。
2. 所有者を `root:root` に設定し、設定ディレクトリを sticky bit 付き `1777`、`hooks.json` を読み取り専用 `444` に固定します。実装担当エージェント（`uid 1000`）はこれらのファイルを変更・削除できません。
3. 配置直後に元のホスト側ファイルの SHA-256 から計算した単一のハッシュ指紋（`hooks_fingerprint`）を期待値として記憶します。

### 3-2. ターン終了後のツール実行・改ざん事後監査（`agy_port.AgyPort._turn`）
各ターンが終了した直後、戻り値の `stream-json` ログとコンテナ内実ファイルを検査します：
1. **遮断対象ツール実行検査（`denied_tool_steps`）**: `WEB_TOOLS` 28 種および `SUBAGENT_TOOLS` 4 種（計 32 種）のツールについて、`step_update` イベントの `state` と `tool_info.error` を走査します。1 つでも `state == "DONE"` かつ `hook_denied` の痕跡なしに完了していた場合は `ran=True` と判定し、`turn_valid()` が `False` を返してそのターンを無効化します。
   - 補足：`agy` 1.5.3 では、`search_web` 遮断時は `tool_info.error` に `"denied by pre-tool hook"` が記録される一方、`invoke_subagent` 遮断時は `step_type == "subagent"`・`state == "ERROR"`・`subagents == []`（起動数 0）となり `tool_info` が付かずモデルへの返答テキストに理由文が渡る挙動を実測確認済みのため、`tool_attempts()` では双方を正確に識別しています。
2. **フックファイル改ざん検査（`hook_shas`）**: root 権限で動作するベンチマーク条件（`uid == 0`）も想定し、終了後にコンテナ内で `sha256sum` を実行して `hooks.json` と `deny_*.sh` 実体のハッシュを再計算し、事前の `hooks_fingerprint` と一致しない場合は即座に無効化します。

---

## 4. モデル固定とタイムアウト・プロセス回収のフロー（`model_pin.py`, `agy_port.py`）

1. **実行前検査（`model_pin.require_implementer`）**: 設定に `model_flag`、`model_name`、および `stream-json` 出力指定が揃っていなければ起動しません（`agy` の通常 `json` 出力には使用モデル名が載らないため `stream-json` を強制しています）。
2. **実行後一字一句照合（`model_pin.check_reported`）**: ターン終了時に `stream-json` の `init` イベントから抽出したモデル文字列を、設定値（`gemini-4-hydrogen-medium`）と一字一句比較します。空または不一致の場合、そのターンを失敗扱いとし、`ms_run.py` 側でも `ModelPinError` を送出して当該段階の採点を中止します。
3. **二重タイムアウトと残留プロセス掃除**:
   - `agy` CLI には段階残り時間より 20 秒短い `--print-timeout` を渡し、自発的なクリーン終了（`finished_reason == "print_timeout"` または終了コード `3`＋標準エラー印 `[agy] print timeout`）を促します。
   - それでも終了しない場合は `subprocess.run(timeout=ttl)` が強制終了（終了コード `124` 記録）し、タイムアウト発生時は `sandbox.stop_user(box, sbx)` がコンテナ内の該当 `uid` 全プロセスに `kill -9 -1` を送り、ゾンビ以外の残存プロセスが 0 になるまで確認します（残存プロセスが次の段階の `/app` や採点に混入するのを防ぐため）。

---

## 5. 実験予算・利用枠安全弁・ホストリソース監視のフロー

個人定額利用枠とローカル計算機（WSL2）を安全に保護するため、役割を 3 つに分離して監視しています。

1. **利用枠の枯渇寸前安全弁（`agy_port.quota_check`）**:
   - 各段階の開始直前に `agy_quota.read()` で残量を取得し、`config/agy_sandbox.json` の `quota_guard`（`gemini-weekly >= 0.05` かつ `gemini-5h >= 0.10`）を下回っている場合は新しい段階へ進まず安全停止します。
2. **実験単体の消費上限（`ms_run.run_limit`）**:
   - 普段使いの利用枠と混ざる週次割合ではなく、実験単体の「キャッシュ除外トークン累計（入力＋出力、`run_tokens < 12,000,000`）」と「総経過壁時計（`run_seconds < 172,800` 秒）」を段階開始前に確認します。
3. **WSL メモリ・ディスク監視（`ms_watch.py`）**:
   - 実行コマンドと並行してホスト側で起動し、5 秒ごとに `/proc/meminfo` の `MemAvailable`（既定下限 1.5 GiB）と `/var/lib/docker` の空き容量（既定下限 10.0 GiB）、および `docker stats` を記録します。下限を割り込んだ場合のみ、実装コンテナ内の `agy` プロセスを直接 `kill -9` してホストの凍結・OOM を防止します。

---

## 6. 非公開評価データ（held-out）の漏洩・誤実行防止フロー

1. **実行時ガード**: `ms_run.require_dev()` は `config/ms_run.json` の `dev_tasks` に記載された開発用 2 題以外は実行を拒否します（`rb_run.py`, `scb_run.py`, `sweg_run.py`, `vpb_run.py` も同様に `phase1_dev.py` を使用）。
2. **保管分離**: 未開封 held-out 課題の ID や並び順リストは Git リポジトリ外のローカル秘匿領域にのみ保管し、公開リポジトリには課題数と SHA-256 ハッシュのみを記載します。
3. **公開前スキャン**: 新規資料や設定を PR する前には、秘匿リストを照合して公開ファイルへの held-out ID 混入を検知するチェッカー（ヒット数 0 確認）を手元で実行し、情報流出を防いでいます。
