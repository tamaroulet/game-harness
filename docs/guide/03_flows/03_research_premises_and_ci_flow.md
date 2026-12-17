# 03. 処理フロー（3）：外部調査・前提管理および開発・CI/CD 承認フロー

- **対象コミット／時点**: 2026-12-16（検証完了・アーカイブ時点）。
- **対象範囲**: ① 外部知識の調査・出典自動照合・前提台帳検査のワークフロー（`research.py`・`research_verify.py`・`premises.py`）、および ② 変更作成・ローカル検証・GitHub Actions CI・承認ラベルゲート（`ms4_approval_gate.py`）・マージまでの開発フロー。
- **検証済みの事実**: `harness/research.py`・`research_verify.py`・`premises.py`・`config/research.json`・`.github/workflows/*.yml`・`.github/scripts/ms4_approval_gate.py`・`.github/ruleset-main.json` の実実装および単体テスト通過。
- **アーカイブ対応**: `docs/reference/premises.yaml` は 2026-11-27 時点スナップショットとしてデータ本体無改変で凍結し、CI の `harness.premises check --strict` へ `--today 2026-11-27` を固定しています。

---

## 1. なぜ外部調査と前提台帳の自動検査が必要なのか

AI に文献調査をさせると、実在しない URL を挙げたり、出典には書かれていない主張を都合よく要約してしまったりすることがあります。また、仮置きした技術的前提が数週間経って古くなっても、誰も見直さずに古い思い込みのまま開発を続けてしまう危険もあります。そこで本プロジェクトでは、**① 規定形式の問い作成 → ② モデル固定・読取制限付き検索 → ③ AI を介さない URL 本文取得と逐語照合 → ④ 前提台帳（`premises.yaml`）の期限と出典強度検査**、という 4 段階で根拠を機械検証しています。

```text
外部調査と前提台帳の検証フロー

調査クエリ（.md: 段階・決めたい判断・観点を記載）
   │
   ▼ harness/research.py: question_problems() で必須見出し検査
CLI 呼び出し（research.call: config/research.json のモデル固定＋読取・検索のみ制限）
   ├── 利用枠超過（429）時 ─▶ enqueue() によりリポジトリ外キューへ退避（後日再開可能）
   └── 正常応答
          │
          ▼ extract_json() / shape_problems()（JSON Schema 準拠検査）
   harness/research_verify.py: verify_all()
   （AI を使わず直接 URL を HTTP 取得し、HTML 本文から正規化後に逐語抜粋を照合）
          │
          ▼ verified / quote_not_found / unreachable / no_source を付与して保存
   公開可能な記録を docs/reference/literature/<調査ID>.{json,md} へ配置
          │
          ▼ 設計で依拠する場合は docs/reference/premises.yaml へ登録（recheck_by 期限付き）
   CI / ローカル必須検査: python -m harness.premises check --strict --today 2026-11-27
   （独立 2 ドメイン以上の一次・二次 verified 出典欠如、または期限超過で不合格）
```

### ステップ別詳細

1. **調査クエリの形式チェック（`research.ask` → `question_problems`）**: 質問ファイルが [`docs/reference/research_protocol.md`](../../reference/research_protocol.md) の必須見出し（対象段階 `map` / `compare` / `refute` / `verify`、決めたい判断、対象領域など）を備えているか検証し、不備があれば CLI を呼ばずに拒否します。
2. **バックエンド選択・権限制限付き CLI 呼び出し（`research.call`）**: `config/research.json` に従い、俯瞰・比較は `claude-deep`（`claude-sonnet-5-5`）、照合は `claude`（`claude-haiku-5-5`）、反証は別系統の `agy`（`gemini-4-argon-medium`）を選びます。`claude` 呼び出し時は `--restricted`・`--strict-mcp-config`・`--tools WebSearch,WebFetch` 等を強制し、ローカル編集やシェル実行を禁じた純粋な検索のみに制限します。実行前後に `model_pin` でモデル一致を照合し、利用枠超過（429）時は質問をリポジトリ外キューへ退避します。
3. **構造化 JSON 抽出と出典 URL の機械照合（`research_verify.verify_all`）**: `shape_problems()` で構造を検証したあと、LLM を通さず直接 HTTP GET で各主張の `source_url` を取得（同一 URL は 1 回取得キャッシュ）し、`<script>` 等を除いた本文に対して NFKC 正規化・記号揺れ統一後の部分一致検査を行い、`verified`・`quote_not_found`・`unreachable`・`no_source` のいずれかを機械付与します。
4. **記録保存と前提台帳の品質維持（`premises.py`）**: 公開記録を `docs/reference/literature/` に保存した上で設計前提（`docs/reference/premises.yaml`）へ紐づけます。`premises.py` の `weak()` は、`verified` 済み・一次または二次情報源・提供元宣伝主張でない、の 3 条件を満たす出典が **独立 2 ドメイン以上** 揃っているかを検査し、基準未満や再確認期限（`recheck_by`）切れがあれば `--strict` 実行時に終了コード `1` で落とします（アーカイブ後は `--today 2026-11-27` 固定で恒久検証）。

---

## 2. なぜクロスプラットフォーム CI と耐改ざん承認ゲートを使うのか

`main` ブランチには、Windows（開発ホスト環境）と Linux（コンテナ実験環境）の双方で壊れないコードだけを入れる必要があります。さらに、もし AI や外部 PR がワークフロー定義自体を書き換えて承認チェックをすり抜けられるとしたら、保護の意味がなくなります。そのため GitHub の保護ルールセット（Ruleset）、GitHub 標準の実行環境（ランナー）CI、および保護ブランチ側コードで動く承認ゲートを組み合わせています。

```text
開発・テスト・承認・マージの流れ

ローカル作業ブランチ
   ├── python -m unittest discover -s tests / premises --strict --today 2026-11-27 / model_pin / 漏洩検査
   └── 試作は Draft PR で保全 / 確定変更のみ通常 PR（高リスク変更時は本文冒頭に要約明記）
          │
          ▼ git push & PR 作成
GitHub PR（以下の 2 系統のチェックが並列自動実行）
   ├── [系統 1] Actions: harness-tests（.github/workflows/harness-tests.yml）
   │      ├── test (windows-latest): unittest + premises --strict --today 2026-11-27 + model_pin
   │      └── test-linux (ubuntu-latest): unittest + premises --strict --today 2026-11-27 + model_pin
   │
   └── [系統 2] Actions: approval（.github/workflows/approval.yml / pull_request_target）
          ├── PR コードは実行せず保護済み main 先端の ms4_approval_gate.py をチェックアウト
          ├── push 発生（synchronize）時 ─▶ API で ms4:approved ラベルを即剥奪し再承認を要求
          └── ラベル付与（labeled）時 ─▶ head.sha 一致 ＋ 承認者一覧（ms4-approvers）一致を照合
                 │
                 ▼ test と approval の双方が緑（成功）になり初めてマージ可能
          Squash マージ（main へ統合・作業ブランチ整理）
```

### ステップ別詳細

1. **開発と手元検証**: 1 つの確定マイルストーンにつき 1 PR とし、採否未確定の試作コードは初期段階から Draft PR として分離保全します。`.github/workflows/*.yml`、`.github/scripts/ms4_approval_gate.py`、`.github/ms4-approvers`、`.claude/`、`tests/` に変更が入る PR は [`config/risk_tiers.json`](../../../config/risk_tiers.json) の高リスク変更パス区分（`tier2`）に該当するため、本文冒頭に該当パス・変更理由・確認内容を明記します。push 前にはローカルで単体テスト全件・前提整合・モデル固定・未開封課題 ID 漏洩スキャンの全通過を確認します。
2. **クロスプラットフォーム CI（[`.github/workflows/harness-tests.yml`](../../../.github/workflows/harness-tests.yml)）**: `windows-latest`（`test` ジョブ）と `ubuntu-latest`（`test-linux` ジョブ）の両環境で Python 3.12 と `requirements.lock` を導入し、単体テスト全件・`premises check --strict`・`model_pin` を実行します（Windows 専用 Job Object の一部テスト等は Linux 上で適切にスキップ）。`concurrency` 設定により同一 PR へ新規 push があると古い CI 実行を自動キャンセルし、自己ホストランナーではなく GitHub 標準の実行環境（ランナー）のみを使うためローカル PC が停止していても常に動作します。
3. **耐改ざん承認ゲート（[`.github/workflows/approval.yml`](../../../.github/workflows/approval.yml) ＋ [`ms4_approval_gate.py`](../../../.github/scripts/ms4_approval_gate.py)）**: `approval` ワークフローは `pull_request` ではなく **`pull_request_target`** トリガーを使い、PR 側のコードを一切チェックアウトせず、常に保護されている既定ブランチ（`main`）先端の判定スクリプトと承認者一覧（`.github/ms4-approvers`）を取得して実行します。これにより PR 内でワークフローを書き換えて自己承認する回避策を封じています。また、PR に承認ラベル `ms4:approved` が付いた後に新しいコミットが push（`synchronize`）されると、スクリプトが API 経由で即座にラベルを剥奪して未承認状態へ戻し、現在の `head.sha` と承認者権限の 3 点が一致した場合のみ緑（承認済み）を返します。
4. **マージ保護（[`.github/ruleset-main.json`](../../../.github/ruleset-main.json)）**: `main` への直接削除や履歴書き換えを禁止し、`test` と `approval` の両チェックが成功するまでマージをブロックする運用としています。
