# 処理フロー（3）：外部調査・前提管理および開発・CI/CD 承認フロー

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点）
- **対象範囲**: ① 外部知識の調査・出典自動照合・前提台帳検査のワークフロー（`research.py`, `research_verify.py`, `premises.py`）、および ② 変更作成・ローカル検証・GitHub Actions CI・承認ラベルゲート（`ms4_approval_gate.py`）・マージまでの開発フロー
- **検証済みの事実**: `harness/research.py`・`research_verify.py`・`premises.py`・`config/research.json`・`.github/workflows/*.yml`・`.github/scripts/ms4_approval_gate.py`・`.github/ruleset-main.json` の実装および単体テスト通過
- **未検証・検討中の範囲**: `research.py` の別系統モデル反証段階（`agy`）のコンテナ隔離実行化（現在はホスト設定混入防止のため運用保留中、[`cleanup_plan.md`](../../v4/cleanup_plan.md) 第 4 節）

---

## 1. 外部調査と前提検証のフロー（概要と詳細）

**概要**: プロジェクトの技術判断や設計方針を変更する際、「AI が出したもっともらしい要約」をそのまま根拠にせず、① 規定フォーマットの問い作成 → ② モデル固定付き検索実行 → ③ LLM を使わない URL 本文取得＋逐語引用照合 → ④ 前提台帳（`premises.yaml`）への登録と期限管理、という 4 段階で事実確認を行います。

```mermaid
flowchart LR
    Q["調査クエリ (.md)<br>段階・決定事項・観点を記述"] --> CHK_Q["question_problems()<br>規約準拠チェック"]
    CHK_Q --> CALL["research.call()<br>モデル固定 + 読取専用制限でCLI実行"]
    CALL -->|"429 利用枠切れ"| QUEUE["enqueue()<br>リポジトリ外キューへ退避"]
    CALL -->|"正常応答"| JSON["extract_json() / shape_problems()<br>JSON Schema 構造検証"]
    JSON --> VERIFY["research_verify.verify_all()<br>HTTP取得 + HTML本文抽出 + 正規化一致"]
    VERIFY --> REC["JSON / Markdown 保存<br>公開可記録を docs/research/ へ"]
    REC --> PREM["premises.yaml 登録<br>recheck_by 期限設定"]
    PREM --> CI_P["CI: premises check --strict<br>期限切れ・弱い前提で不合格"]
```

### ステップ別詳細

1. **調査クエリの形式チェック（`research.ask` → `sections` / `question_problems`）**
   - 入力となる質問ファイルが [`docs/design/research_protocol.md`](../../../docs/design/research_protocol.md) 第 4 節の必須見出し（対象段階 `map` / `compare` / `refute` / `verify`、決めたい判断、対象領域など）を備えているかを検証します。不備があれば CLI を呼ばずに `REJECTED` として即終了します。
2. **バックエンド選択・権限制限付き CLI 呼び出し（`research.call`）**
   - `config/research.json` の `stages` マッピングに従い、俯瞰・比較は `claude-deep`（`claude-sonnet-5-5`）、検証は `claude`（`claude-haiku-5-5`）、反証は別社モデルである `agy`（`gemini-4-argon-medium`）を選択します。
   - `claude` 呼び出し時は `--restricted`, `--strict-mcp-config`, `--tools WebSearch,WebFetch`, `--disallowedTools Bash,PowerShell,Edit,Write,NotebookEdit,Agent,Task` を強制し、ローカルファイル編集やコマンド実行を禁止した純粋な Web 検索のみに制限します。
   - 実行前に `model_pin`（および `agy` 時は `agy_pinned.require` による SHA-256 照合）を実施し、実行後は `modelUsage` または `stream-json` から実使用モデルを照合します。利用枠超過（429）が検出された場合は、質問ファイルをリポジトリ外のキューディレクトリへ自動退避して `QUEUED` を返します（`run_queue()` で後から順消化可能）。
3. **構造化 JSON 抽出と出典 URL の機械照合（`research_verify.verify_all`）**
   - 応答から JSON を抽出し、`shape_problems()` で必須キー・出典階層（`primary` / `secondary` / `community`）・引用抜粋長（300 文字以内）を検証します。
   - 続いて LLM を介さず `research_verify.py` が各主張の `source_url` へ直接 HTTP GET リクエストを送り（同一 URL は 1 回のみ取得キャッシュ）、HTML から `<script>` 等を除外した本文を抽出した上で、NFKC 正規化・引用符やダッシュ統一・空白畳み込み後の部分一致検査を行います。
   - 各主張には機械的に以下の 4 ステータスのいずれかが付与されます：
     - `verified`: 取得した本文内に引用抜粋が実在する。
     - `quote_not_found`: ページは取得できたが抜粋が本文中に見つからない（AI による言い換えまたは虚偽引用）。
     - `unreachable`: ネットワークや HTTP エラーにより本文を取得できず未照合。
     - `no_source`: 有効な HTTP(S) URL または引用抜粋が空。
4. **記録保存と前提台帳への昇格（`premises.py`）**
   - 生成された `<調査ID>.json` および `<調査ID>.md` を、公開可能な情報のみであることを確認して `docs/research/` に配置します。
   - この調査主張（`R-YYYYMMDD-<name>#C<n>`）を根拠として `docs/design/premises.yaml` の前提（`P-nnn`）を登録する際、`premises.py` は `weak()` により「`verified` 済み、かつ `primary` または `secondary` 階層、かつ `vendor_claim` でない出典が **独立 2 ドメイン以上** 揃っているか」を検査します。基準未満は「弱い前提」と判定され、`--strict` 実行時に不合格になります。

---

## 2. 開発・テスト・CI/CD・承認マージのフロー（概要と詳細）

**概要**: `main` ブランチは GitHub の Ruleset により直接変更・削除・force push が禁止されており、すべての変更は PR 経由で「Windows / Linux 両環境での自動テスト CI」と「プロジェクト管理者による SHA 紐づき承認ゲート（`approval`）」の双方を通過しなければマージできません。

```mermaid
sequenceDiagram
    participant DEV as 作業ブランチ (ローカル)
    participant GH as GitHub PR
    participant CI as Actions: harness-tests
    participant GATE as Actions: approval (pull_request_target)
    participant MAIN as main ブランチ

    DEV->>DEV: ローカル検証 (unittest / premises --strict / model_pin / 漏洩検査)
    Note over DEV: 試作段階は Draft PR で保全 / 確定変更のみ通常 PR
    DEV->>GH: git push & PR 作成 (Tier 2 変更時は冒頭要約必須)
    par 並列チェック実行
        GH->>CI: windows-latest (test) + ubuntu-latest (test-linux)
        CI-->>GH: unittest + premises --strict + model_pin 結果報告
    and
        GH->>GATE: opened/synchronize 判定 (main側の信頼スクリプト実行)
        GATE-->>GH: ms4:approved なし -> 未承認 (赤)
    end
    Note over GH: プロジェクト管理者が内容・CI合格を確認し ms4:approved ラベル付与
    GH->>GATE: labeled イベント発火
    GATE->>GATE: head SHA 一致 + 承認者一覧(.github/ms4-approvers)照合
    GATE-->>GH: 承認済み (緑)
    Note over GH,GATE: もし後から追加 push されたら synchronize でラベルを自動剥奪
    GH->>MAIN: Squash マージ (--squash --delete-branch)
```

### ステップ別詳細

1. **開発と手元検証**
   - 1 つの確定マイルストーンにつき 1 PR を原則とし、採否未確定の試作コードは初期段階から Draft PR として GitHub へ保全し、`main` 向け作業ブランチと分離します。
   - `.github/workflows/*.yml`, `.github/scripts/ms4_approval_gate.py`, `.github/ms4-approvers`, `.claude/`, `tests/` を変更する PR は [`config/risk_tiers.json`](../../../config/risk_tiers.json) により高リスク（Tier 2）とみなされ、PR 本文冒頭に該当パス・変更理由・確認内容を明記します。
   - push 前にローカルで `python -m unittest discover -s tests`、`python -m harness.premises check --strict`、`python -m harness.model_pin`、および非公開 held-out ID 混入スキャンを実行して全通過を確認します。
2. **クロスプラットフォーム CI（[`.github/workflows/harness-tests.yml`](../../../.github/workflows/harness-tests.yml)）**
   - `windows-latest`（`test` ジョブ）と `ubuntu-latest`（`test-linux` ジョブ）で Python 3.12 と `requirements.lock` をセットアップし、単体テスト全件・前提台帳 strict 検査・モデル固定検査を実行します。
   - ジョブは並列独立で動作し（Windows 専用機能である Job Object 等の一部テストは Linux 側では適切にスキップ）、`concurrency` 設定により同じ PR への追加 push が発生すると古い実行は自動キャンセルされます。また自己ホストランナーではなく GitHub 標準ランナーのみを使用するため、ローカル PC が停止していても常に検査が回ります。
3. **耐改ざん承認ゲート（[`.github/workflows/approval.yml`](../../../.github/workflows/approval.yml) ＋ `ms4_approval_gate.py`）**
   - `approval` ワークフローは `pull_request` ではなく **`pull_request_target`** を使用し、PR のコードは一切チェックアウトせず、常に保護されている既定ブランチ（`main`）先端のワークフロー・判定スクリプト・`.github/ms4-approvers` をチェックアウトして実行します。これにより PR 側で承認ロジックを書き換えて自己承認する回避策を不可能にしています。
   - **承認と自動失効の仕組み**:
     - PR に `ms4:approved` ラベルが付与されると、`ms4_approval_gate.py` が GitHub API で ① PR の現在の `head.sha` がイベントの `head.sha` と一致すること（判定中のすり替え防止）、② `ms4:approved` ラベルが付いていること、③ Issue イベント履歴上の最後のラベル付与者が `.github/ms4-approvers` に含まれること、の 3 点を検証します。
     - もし承認後に新しいコミットが PR へ push（`synchronize`）された場合、スクリプトが即座に `ms4:approved` ラベルを API 経由で剥奪し、チェックを未承認状態（赤）に戻して再承認を要求します。
4. **マージとクリーンアップ**
   - [`.github/ruleset-main.json`](../../../.github/ruleset-main.json) により、`test` と `approval` の両ステータスチェックが成功するまで GitHub 側でマージがブロックされます（`--admin` バイパスや `--auto` マージは使用しない運用）。
   - 双方の通過後、Squash マージ（`--squash --delete-branch`）で `main` へ統合します。
