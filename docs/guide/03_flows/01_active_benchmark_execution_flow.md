# 処理フロー（1）：現行ベンチマーク（Multi-step SWE）の実行・検証・引き継ぎ全工程

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点。保全中の試作群は Draft PR `game-harness#400`）
- **対象範囲**: `python -m harness.ms_run run` を起動してから、全段階の実装・検証・採点・後片付け・結果出力が完了するまでの実行手順およびモジュール間データフロー
- **検証済みの事実**: `harness/ms_run.py`・`ms_adapter.py`・`core.py`・`agy_port.py`・`sandbox.py` の実コードに基づく全分岐・例外処理・データ構造、および `H0_continue` ベースライン実行（18 段）と正解通し検証（18/18 段）での実測動作
- **未検証・検討中の範囲**: Draft PR `game-harness#400` に保全中の第 2 関門試作（`ms_second.py`）および上流台帳生成器（`ms_ledger.py`）は現在見直し中のため、現行フローでは `core.py` の差し替え口（`second_gate`）の位置と契約として記載

---

## 1. 全体シーケンス（概要）

**概要**: Multi-step SWE の実行は、「課題の事前確認と隔離環境構築」→「各段階（ステップ）ごとの作業場展開・セットアップ」→「制御核 `core.Chain` によるエージェント呼び出しと第 1/第 2 関門の反復判定」→「隔離済み公式コンテナでの独立採点」→「リソース解放と記録保存」の 5 段階で進行します。

```mermaid
sequenceDiagram
    participant CLI as ms_run.py (実行口)
    participant SBX as sandbox.py / agy_port.py
    participant CORE as core.Chain / run_unit
    participant ADP as MsAdapter (検証アダプタ)
    participant EVAL as 公式採点コンテナ

    CLI->>CLI: 設定・dev限定検査・task.toml読込・出力先作成
    CLI->>SBX: イメージハッシュ照合・tinyproxy起動・実装コンテナ起動
    CLI->>SBX: agy本体・OAuthトークン・遮断フック配置 (uid 1000)

    loop 各段階 k = 1..N
        CLI->>CLI: run_tokens/壁時計上限・利用枠安全弁検査
        CLI->>SBX: steps/k/workdirを/appへ展開・setup.sh・ネットワーク検証
        CLI->>ADP: begin_unit(初期ハッシュと既存テスト失敗一覧取得)
        CLI->>CORE: chain.run(unit, agent_timeout_s)

        alt context == continue (k >= 2)
            CORE->>SBX: port.send(指示文, 残秒)
        else context == handoff (k >= 2)
            CORE->>ADP: write_handoff(WORKSPACE_HANDOFF.md書込)
            CORE->>SBX: port.start(指示文+引き継ぎ文, 残秒)
        else 初回または fresh
            CORE->>SBX: port.start(指示文, 残秒)
        end

        loop 差し戻しループ (gate == True 時)
            SBX-->>CORE: Turn(ok, model, usage, seconds)
            CORE->>ADP: verify(第1関門 + 非退行検査 + protect)
            ADP-->>CORE: CheckResult一覧 -> verdict (pass/fail/infra)
            opt 初回第1関門pass かつ second_gate設定あり
                CORE->>CORE: second_gate.prepare() 1回のみ呼出・凍結
                CORE->>ADP: verify(凍結済み第2関門)
            end
            alt verdict == pass または 停止条件到達
                CORE-->>CLI: run_unit終了・record返却
            else verdict == fail かつ 継続可能
                CORE->>SBX: port.send(機械的失敗要約, 残秒)
            end
        end

        CORE->>ADP: (pass時) confirm()で非退行積上 + checkpoint
        CLI->>SBX: 残留プロセス停止・model_pin事後照合・利用枠後読
        CLI->>CLI: /app成果物tar抽出・安全展開 (HARNESS_FILES除外)
        CLI->>EVAL: --network none で新規採点コンテナ起動・test.sh実行
        EVAL-->>CLI: reward.json・step-report.json 回収・コンテナ削除
        CLI->>CLI: record.json逐次保存
    end
    CLI->>SBX: finally: 実装コンテナ強制削除・残留確認・最終保存
```

---

## 2. フェーズ別の詳細処理フロー

### フェーズ A：起動前検証・設定読み込み・隔離コンテナ構築（`ms_run.cmd_run` → `run_task`）

1. **引数検証と設定読み込み**
   - `ms_run.py` の `cmd_run()` が `load_config()` を呼び、まず `agy_port.load_config()` 経由で `config/agy_sandbox.json` を読み込みます。この時点で `model_pin.require_implementer()` が実行され、`model_flag`、`model_name`、`stream-json` 指定のいずれかが欠けている場合は起動前に即座に停止します。
   - 続いて `config/ms_run.json` を読み込み、`require_dev(cfg, task)` によって指定課題が `dev_tasks` 許可リストに含まれるか、課題名パターン `TASK_RE` に合致するかを検査します。許可リスト外の課題（未開封 held-out 課題等）は `NotDevError` で拒否されます。
   - `--cond` 引数で指定された比較条件（`H0_fresh`, `H0_continue`, `H_continue`, `H_handoff`）を `condition()` で検証し、未知のキーや不正な `context` 値があれば停止します。
   - `--fake` でない場合のみ、実 OAuth トークンファイルの存在を確認します。また、出力ディレクトリ `out_dir` が既に存在する場合は上書き防止のためエラー終了します。
2. **課題メタデータの読み込みとリソース計算**
   - `read_task()` が課題の `task.toml` を解析し、実装コンテナ・採点コンテナそれぞれの CPU 数・メモリ上限を取得します。メモリ値はホストの WSL2 容量保護のため `capped(memory_mb, mem_cap_mb=12288)` で上限 12 GiB 以下に切り詰められます。
   - 同時に各段階の `instruction.md` 本文、`setup.sh` の有無、`agent.timeout_sec`・`verifier.timeout_sec`、および `steps/<k>/tests/` 配下全ファイルの SHA-256 を記録します（後から問題定義が改変されていないことの証拠として残します）。
3. **ベースイメージ固定照合と隔離コンテナ・実行口セットアップ**
   - `check_image()` が課題ベースイメージ `msscan-<task>:env` の Docker イメージ ID を `config/ms_run.json` の `dev_tasks[task]` 期待値と完全一致照合します。
   - `sandbox.ensure_egress(net)` が外部遮断済みの Docker 内部ネットワーク（`scb-int`）と許可リストプロキシ（`scb-egress`）を用意します（詳細は [`02_isolation_safety_and_quota_flow.md`](02_isolation_safety_and_quota_flow.md)）。
   - `sandbox.start()` が対象イメージから実装コンテナを `--network scb-int`、メモリ・CPU 制限付き、`sleep infinity` で起動し、`/home/agent` の所有権を `uid 1000` へ設定します。
   - `give_root_paths()` が課題イメージの環境変数に埋め込まれた `/root/...` 配下のパス（例：Go の `GOCACHE=/root/.cache/go-build`）を検出し、ディレクトリを作成して `uid 1000` へ所有権を渡すとともに、親ディレクトリへ通り抜け権限（`o+x`）を付与します（`uid 1000` の `go build` 等が権限不足で落ちるのを防ぐため）。
   - `AgyPort.install()` がコンテナ内へ `agy` 実行ファイル（本物は事前に URL から取得して展開前・展開後の SHA-512 照合を実施、`--fake` 時はモック `FAKE_AGY` を配置）、OAuth トークン（権限 `600`）、および遮断フック群を配置し、フック指紋 `hooks_fingerprint` を取得します。
   - `core.Chain` を比較条件（`context`, `gate`, `show_ledger`, `max_rounds`, `stop_rules`, `rollback`, `halt_on_stop`, `protect`）に従って初期化します。

---

### フェーズ B：各段階の開始前チェック・作業場展開（`for k, step in enumerate(steps, 1)`）

各段階 `k` のループ先頭では、エージェントを起動する前に以下の安全確認と環境構築を毎回実行します。

1. **実験単体の資源上限およびクォータ安全弁チェック**
   - `run_limit()` がこれまでの累計非キャッシュ消費トークン（`run_tokens < 12,000,000`）と経過壁時計秒数（`run_seconds < 172,800`）を検査し、上限到達時は `rec["stopped"]` に理由を記録して安全停止します。
   - `--fake` でない場合は `agy_port.quota_check()` を呼び出し、Gemini 週次残量が 5% 未満、または 5 時間残量が 10% 未満であれば次の段階を開始せず停止します。
2. **段階別作業ディレクトリの重ね合わせと `setup.sh` 実行**
   - `overlay_and_setup()` が `steps/<k>/workdir/` の中身をコンテナ内の `/app/` へコピーします。
   - `setup.sh` が存在する場合、root 権限で実行します。なお `pandas` など `setup_net` 指定課題では、`setup.sh` が PyPI/GitHub から処理系を取得する必要があるため、実行中のみ `bridge` ネットワークを一時接続（`NO_PROXY_ENV` 指定）し、`try...finally` ブロックで必ず切断した上で、`/app` の所有権を `give_app()` で `uid 1000` へ戻します。
   - その後、`docker inspect` でコンテナが内部ネットワーク `scb-int` 以外に一切接続されていないことを検証します。
3. **ネットワーク境界の実機検証**
   - `sandbox.net_check(box, sbx)` が標準入力経由で `netcheck.py` をコンテナ内へ送り込んで実行し、許可リスト 3 ドメインのみ通信可能・パッケージレジストリ全遮断・直接 TCP 接続不可・`/tmp` とキャッシュにゴミを残さないこと（`BOUNDARY_OK`）を毎回確認します。1 つでも失敗すれば即座に例外送出して停止します。
4. **アダプタの段階初期化（`MsAdapter.begin_unit`）**
   - `gate=True` の場合、`MsAdapter.begin_unit()` が以下 3 点のスナップショットを段階開始時点で取得します：
     1. `/app` 内全追跡ファイルの SHA-256 マニフェスト（`self.start`）。
     2. `.py` ファイル全体に対する `pyflakes` 検出結果の基準カウンター（`self.base_flakes`）。
     3. 作業場内の既存テストファイル一覧をすべて実行した初期失敗項目セット（`self.base_failed`）。
   - このスナップショットにより、第 1 関門は「この段階で新しく発生した不具合」だけを厳密に抽出できます。

---

### フェーズ C：制御核 `core.Chain` による実装・関門・引き継ぎループ

`chain.run(unit, step["agent_timeout_s"])` が呼ばれると、制御核 [`core.py`](../../../harness/core.py) が以下のアルゴリズムで進行します。

1. **開始前処理と文脈モードの切り替え**
   - `unit.supersedes` に前段の検査改廃が指定されていれば、`supersede()` で `self.regression` から該当検査または項目を削除し、記録を残します。
   - `rollback=True` の場合は `adapter.checkpoint(f"{uid}:start")` で作業場アーカイブを退避します。
   - 2 段階目以降（`k > 1`）の文脈引き継ぎモードは `self.context` によって分岐します：
     - **`continue`**: 会話 ID を維持したまま `port.send()` で次の段階の指示文を送信する。
     - **`handoff`**: `render_handoff()` がハーネスの検査記録のみ（実装役の自己申告は一切入れない）から、前段階の合否・未達成検査・非退行検査数・改廃記録をまとめた `WORKSPACE_HANDOFF.md` と `harness_progress.json` を生成し、`adapter.write_handoff()` で `/app` に読み取り専用（`chmod 444`）で書き込んだ上、新しい会話（`port.start()`）に引き継ぎ文を添えて開始する。
     - **`fresh`**: 引き継ぎなしで毎回 `port.start()` により新規会話を開始する。
   - `show_ledger=True` の場合は `render_ledger(ledger)` による要件台帳テキストをプロンプト末尾へ機械付与します。

2. **実装ターン実行と実行後検証（`run_unit` 内部ループ）**
   - `AgyPort` が `docker exec` でコンテナ内の `agy` CLI を `uid 1000` として起動します（制限時間は残り予算 `left()`、ただし `MIN_TURN_S = 120` 秒未満なら新規ターンを開始せず `stop="budget"` で終了）。
   - ターン終了後、`run_unit` は以下の優先順位で判定を行います：
     1. **モデル不一致チェック**: `turn.model != expected_model` なら即座に `stop="model_mismatch"` でループを抜ける。
     2. **エージェント異常チェック**: `not turn.ok`（ツール遮断違反・フック改ざん・タイムアウト・非ゼロ終了）なら `stop="agent_error"` で抜ける。
     3. **素のエージェント条件（`gate=False`）**: 関門を実行せず `stop="no_gate"` で即終了する（`H0_continue` / `H0_fresh` はこの経路）。
     4. **第 1 関門および積み上げ非退行検査の実行（`verify_checks`）**:
        - `MsAdapter.verify(run)` が作業場マニフェストの変更差分を計算し、各 `Check`（`pyflakes_diff`, `pytest`, `cmd`, `protect`）を実行します。
        - 必須検査に `infra`（コンテナ落ちや必須ツール不在等）が返った場合のみ、`infra_retries` 回（既定 1 回）再試行し、回復しなければ `stop="infra"` で停止します。
     5. **第 2 関門の初回凍結と実行（`second_gate` 設定時）**:
        - 第 1 関門および非退行検査が初めて `PASS` になり、かつまだ第 2 関門が凍結されていない（`not frozen`）場合のみ、`second_gate.prepare(ledger, run)` を **1 回だけ** 呼び出します。返された検査群を `role="second"` として凍結し、`protect` 監視対象に加えた上で追加検証します。以降の差し戻しターンでは凍結済みの検査を再実行するのみです。
     6. **台帳状態更新と合格判定**: `update_ledger()` で検査結果のみに基づき要件ステータスを `"done"` / `"open"` に更新します。`verdict == PASS` なら `stop="pass"` で正常終了します。
     7. **安全停止（`StopWatch.see`）と回数・時間上限判定**: `fail` の場合は `StopWatch` が `same_diff`（同一 SHA-256 連続）、`no_progress`（失敗数改善なし）、`protect`（保護ファイル改変）、`second_gate`（第 2 関門連続失敗）を判定し、閾値超過なら `stop="h_stop_1"` で停止します。また `len(rounds) >= max_rounds` や残り予算不足でも停止します。
     8. **機械的差し戻し**: 上記いずれにも該当しなければ、`feedback(run, results)` が失敗検査名と 1 行エラー要約（最大 25 項目）を機械的に生成し、`port.send()` で同じ会話へ返します。

3. **段階の確定と非退行検査の積み上げ（`Chain._settle`）**
   - `decision == "pass"` の場合、`confirm()` がこの段階で合格した必須検査（`items` を持つ `pytest` 項目等）を `self.regression` へ追加し、次の段階から毎回検証する非退行リストに積みます。
   - 未達成停止（`UNMET_STOPS`）となった場合は `resume_summary()` で失敗項目と第 2 関門の分類（`invariant_suspect` / `implementation_bug` / `undecided`）を含む再開要約を作成します。ベンチマーク実行モード（`halt_on_stop=False`）では要約を記録したうえで次の段階へ進み、実戦モード（`halt_on_stop=True`）ではチェーンを停止して人間の `Chain.resume()` を待ちます。

---

### フェーズ D：成果物抽出・独立コンテナでの公式採点・後片付け

1. **ターン後処理とモデル・利用枠検査**
   - `chain.run()` が返ると、`unit_s<k>.json` を保存し、`sandbox.stop_user()` でコンテナ内の残存ユーザープロセスを強制終了、メモリピークと OOM 回数を記録します。
   - 実行された全ターンに `model_error` が含まれていた場合、`ModelPinError` を送出してその段階を無効化（採点スキップ）します。
   - `--fake` でなければ `agy_quota.read()` で終了時利用枠を取得し、消費ポイント（`used_pt`）を算出します。
2. **公式採点コンテナでの独立評価（`artifact` → `verify`）**
   - コンテナ内 `/app` から `task.toml` の `exclude` とハーネス専用ファイル（`WORKSPACE_HANDOFF.md`, `harness_progress.json`）を除外して `s<k>_art.tar` を生成・抽出し、ホスト一時ディレクトリへ `safe_extract` します。
   - 該当段階の公式テスト定義 `steps/<k>/tests/Dockerfile` から採点専用イメージをビルドし、**`--network none`（完全オフライン）** で新規採点コンテナを起動します。
   - 抽出した成果物を採点コンテナの `/app` へコピーし、`bash /tests/test.sh` を `verifier_timeout_s` の制限内で実行します。終了後、`/logs/verifier/reward.json` と `step*-report.json`（二値報酬 `reward`、連続スコア `score`、`new_capability` / `inherited_regression` 内訳）を回収し、採点コンテナを `finally` で削除します。
3. **終了とリソース解放**
   - 段階ごとに `record.json` を逐次保存するため、途中停止してもそれまでの記録は失われません。
   - 全段階終了または例外発生時は、外側の `try...finally` により実装コンテナを強制削除（`sandbox.remove`）し、残留コンテナ数 `boxes_left` が 0 であることを確認して最終 `record.json` を書き出します。
