# 設定ファイル・CI/CD・ルート構成の詳細一覧

- **対象コミット／時点**: `main` ブランチ `d3aa3b6`（`game-harness#399`、2026-11-30 時点）
- **対象範囲**: `config/`（20 ファイル）、`.github/`（5 ファイル）、`.claude/`（1 ファイル）、およびリポジトリルート（5 ファイル）の合計 31 ファイル
- **検証済みの事実**: 上記全 31 ファイルの実体、役割、および `harness/` や GitHub Actions CI との対応関係
- **未検証・検討中の範囲**: Draft PR `game-harness#400` 内の新規設定（`config/ms_ledger_prompt.md`, `config/ms_verifier_prompt.md`）および `config/ms_run.json` 拡張は未統合

---

## 1. 全体位置づけ（概要）

**概要**: `harness/` の Python コードが「処理ロジック」を持つのに対し、`config/` はモデル固定値・ネットワーク許可リスト・ベンチマーク対象課題一覧・遮断スクリプトなどの「外部設定とポリシー」を保持します。また `.github/` は CI 自動検査とマージ保護を担い、ルートファイルと `.claude/` は開発規約・依存パッケージ・Git 設定を定義します。

---

## 2. `config/` ディレクトリ（全 20 ファイル）

### 2-1. 隔離環境・エージェント実行口共通設定（`config/agy_sandbox/` を含む 9 ファイル）

| ファイルパス | サイズ | 状態区分 | 役割と中身の解説 |
| :--- | :---: | :--- | :--- |
| [`config/agy_sandbox.json`](../../../config/agy_sandbox.json) | 2,931 B | **現行（共通基盤）** | 隔離コンテナ内エージェント実行の中枢設定。CLI 種別（`agy`）、モデル固定名（`gemini-4-hydrogen-medium`）、`stream-json` 強制、CLI バイナリ配布元 URL と SHA-512・展開バイナリ SHA-512、非 root 実行設定（`uid: 1000`, `home: /home/agent`, `workdir: /workspace`）、許可リストプロキシ設定（`daily-cloudcode-pa.googleapis.com`, `oauth2.googleapis.com`, `www.googleapis.com` のみ許可）、利用枠安全弁（週次 5%・5 時間 10%）を定義する。 |
| [`config/agy_sandbox/egress.Dockerfile`](../../../config/agy_sandbox/egress.Dockerfile) | 430 B | **現行（共通基盤）** | 許可リストプロキシ用 Docker コンテナ（`tinyproxy`）のビルド定義。ホストの `tinyproxy.conf` と動的生成した `filter` ファイルを組み込む。 |
| [`config/agy_sandbox/tinyproxy.conf`](../../../config/agy_sandbox/tinyproxy.conf) | 182 B | **現行（共通基盤）** | `tinyproxy` の設定（ポート 8888、`FilterDefaultDeny Yes` でホワイトリスト外ドメインを全遮断、`ConnectPort 443` のみ許可）。 |
| [`config/agy_sandbox/hooks.json`](../../../config/agy_sandbox/hooks.json) | 4,213 B | **現行（共通基盤）** | `agy` CLI 向けの `PreToolUse` フック定義。Web 検索・URL 取得・ブラウザ操作ツール群（28 種）を `deny_web.sh` へ、サブエージェント起動・定義・ワークフローツール群（4 種）を `deny_subagent.sh` へルーティングする。 |
| [`config/agy_sandbox/deny_web.sh`](../../../config/agy_sandbox/deny_web.sh) | 229 B | **現行（共通基盤）** | `PreToolUse` で実行され、`decision: deny` と `"Web access is not available in this environment."` を返す遮断スクリプト。 |
| [`config/agy_sandbox/deny_subagent.sh`](../../../config/agy_sandbox/deny_subagent.sh) | 357 B | **現行（共通基盤）** | `PreToolUse` で実行され、`decision: deny` と `"Subagents are not available in this environment."` を返す遮断スクリプト。 |
| [`config/agy_sandbox/netcheck.py`](../../../config/agy_sandbox/netcheck.py) | 3,840 B | **現行（共通基盤）** | `sandbox.check_boundary` が標準入力経由でコンテナ内へ送り込んで実行する境界検証スクリプト。`pypi.org` / `github.com` への通信やプロキシ迂回直接接続が遮断され、許可ホストとトークンファイル存在が成立していることを非破壊で確認する。 |
| [`config/agy_digests.json`](../../../config/agy_digests.json) | 260 B | **現行（維持）** | ホスト側（Windows）の `agy` バイナリおよび主要ファイルの期待 SHA-256 値を保持（`harness/agy_pinned.py` が照合）。 |
| [`config/machine.example.json`](../../../config/machine.example.json) | 618 B | **現行（テンプレート）** | マシン固有パス設定（リポジトリ外の `machine.json`）の雛形。`${local}` 等の展開先例を示す。 |

### 2-2. ベンチマーク別・調査・ガバナンス設定（11 ファイル）

| ファイルパス | サイズ | 状態区分 | 役割と中身の解説 |
| :--- | :---: | :--- | :--- |
| [`config/ms_run.json`](../../../config/ms_run.json) | 6,356 B | **現行（主力）** | Multi-step SWE 実行設定。`dev_tasks`（`pandas` と `ooxml` のみ許可＋ベースイメージ SHA-256 固定）、`setup_net`、コンテナメモリ上限（`12288 MiB`）、実験単体上限（`run_tokens: 12000000`, `run_seconds: 172800`）、比較条件（`H0_fresh`, `H0_continue`, `H_continue`, `H_handoff`）、課題別第 1 関門検査リスト（`gate`）、タイムアウト（300 秒）、オフライン `pyflakes` コマンドを定義する。 |
| [`config/research.json`](../../../config/research.json) | 4,054 B | **現行（運用基盤）** | 外部調査システムのバックエンド設定。段階別バックエンド割り当て（俯瞰・比較は `claude-deep`、反証は別系統モデルの `agy`、照合は `claude`）、各モデル ID・フラグ（`--restricted`, `--strict-mcp-config`, `--tools WebSearch,WebFetch` 等の権限制限）を定義する。`model_pin` の必須検査対象。 |
| [`config/research_instruction.md`](../../../config/research_instruction.md) | 4,397 B | **現行（運用基盤）** | 外部調査を実行する AI に渡すシステムプロンプト。主張ごとの根拠 URL・逐語引用抜粋・出典階層分類の記述規約を指示する。 |
| [`config/research_schema.json`](../../../config/research_schema.json) | 1,180 B | **現行（運用基盤）** | 外部調査 CLI が返却すべき構造化出力の JSON Schema（`claims`, `source_url`, `quote`, `source_tier`, `kind` 等を強制）。 |
| [`config/risk_tiers.json`](../../../config/risk_tiers.json) | 577 B | **現行（ガバナンス）** | 高リスク（Tier 2）変更の判定パス表（`.github/workflows/*.yml`, `.github/scripts/ms4_approval_gate.py`, `.github/ms4-approvers`, `.claude/`, `tests/`）。これらを変更する PR では冒頭に要約記載と管理者の承認を必須とする。 |
| [`config/phase1_dev.json`](../../../config/phase1_dev.json) | 1,717 B | **過去再現用（ガード）** | 過去ベンチマーク（SlopCodeBench dev 11 問、SWE-Game Mode 4 dev 12 ゲーム 23 ケース、RoadmapBench・VibePrevisBench dev）の許可リスト。`harness/phase1_dev.py` が参照し、held-out の誤実行を防ぐ。 |
| [`config/fb_agy.json`](../../../config/fb_agy.json) | 1,460 B | **過去再現用** | FeatureBench 用 `agy` 設定（`model_pin` 検査対象として維持）。 |
| [`config/scb_run.json`](../../../config/scb_run.json) | 689 B | **過去再現用** | SlopCodeBench 用設定（イメージ SHA-256・時間上限・タイムアウト連鎖上限）。 |
| [`config/sweg_run.json`](../../../config/sweg_run.json) | 730 B | **過去再現用** | SWE-Game Mode 4 用設定（ベースバンドル SHA-256・時間上限 3,600 秒）。 |
| [`config/rb_run.json`](../../../config/rb_run.json) | 2,088 B | **凍結ベンチ用** | RoadmapBench 用設定（dev 課題ごとのイメージ・タイムアウト定義）。 |
| [`config/vpb_run.json`](../../../config/vpb_run.json) | 2,448 B | **過去再現用** | VibePrevisBench 用設定（コンテナイメージ・メモリ制限・課題 ID 定義）。 |

---

## 3. `.github/` ディレクトリ（全 5 ファイル）

| ファイルパス | サイズ | 役割とセキュリティ設計 |
| :--- | :---: | :--- |
| [`.github/workflows/harness-tests.yml`](../../../.github/workflows/harness-tests.yml) | 2,219 B | **自動テスト CI**。`main` への push およびすべての PR に対し、`windows-latest`（`test` ジョブ）と `ubuntu-latest`（`test-linux` ジョブ）の両方で Python 3.12 を用意し、① `unittest discover -s tests`、② `harness.premises check --strict`、③ `harness.model_pin` を自動実行する。同一 PR への追加 push で古い実行を自動キャンセルする。 |
| [`.github/workflows/approval.yml`](../../../.github/workflows/approval.yml) | 2,359 B | **承認必須チェック `approval`**。`pull_request_target` トリガーを用いて PR 側のコードではなく既定ブランチ（`main`）側の信頼できるコードと承認者一覧をチェックアウトして判定を実行するため、PR 内でワークフローを改ざんして承認チェックを回避する攻撃を無効化する。 |
| [`.github/scripts/ms4_approval_gate.py`](../../../.github/scripts/ms4_approval_gate.py) | 4,918 B | **承認判定スクリプト**。PR への新規 push（`synchronize`）イベント時は即座に `ms4:approved` ラベルを剥奪して再承認を要求する。それ以外のイベント時は、① 現在の PR の head SHA がイベント SHA と一致すること、② `ms4:approved` ラベルが付与されていること、③ 最後にラベルを付与した GitHub ユーザーが承認者一覧に存在すること、の 3 条件を API で照合する（ローカル時計のずれに依存しない）。 |
| [`.github/ms4-approvers`](../../../.github/ms4-approvers) | 409 B | `ms4:approved` ラベルの付与権限を持つ承認者の GitHub ユーザー名一覧（1 行 1 名）。 |
| [`.github/ruleset-main.json`](../../../.github/ruleset-main.json) | 895 B | GitHub リポジトリに設定されている `main` ブランチ保護ルールセット（直接削除・force push 禁止、PR 必須、必須ステータスチェック `test` および `approval` 通過必須）の定義写し（`tests/test_approval.py` が整合性を検査）。 |

---

## 4. `.claude/` およびルートファイル（全 6 ファイル）

| ファイルパス | サイズ | 役割 |
| :--- | :---: | :--- |
| [`.claude/settings.json`](../../../.claude/settings.json) | 42 B | リポジトリ内の Claude Code プロジェクト設定（最小権限設定 JSON、Tier 2 対象）。 |
| [`.gitattributes`](../../../.gitattributes) | 210 B | テキストファイルの改行コードを LF に固定し、Windows 環境での Python ファイル書き込みによる CRLF 混入を防ぐ設定。 |
| [`.gitignore`](../../../.gitignore) | 25 B | Python バイトコードキャッシュ（`__pycache__/`）の除外設定。 |
| [`CLAUDE.md`](../../../CLAUDE.md) | 3,517 B | リポジトリ作業規約。正本の扱い、公開禁止情報（秘密・held-out ID）、標準技術用語の使用義務、モデル固定規則、コンテナバッチ実行前の単体スモーク検証ルールを規定する。 |
| [`README.md`](../../../README.md) | 4,775 B | リポジトリの公開トップページ。プロジェクトの目的、v4 正本 3 層と各フォルダの概要、ローカル検証手順、タグ `archive/pre-v4` への案内を記載する。 |
| [`requirements.lock`](../../../requirements.lock) | 148 B | ハーネスおよび CI が使用する Python 外部依存パッケージのバージョン固定ファイル（現在は `pyyaml==6.0.3` のみ。標準ライブラリ中心の軽量構成を維持している）。 |
