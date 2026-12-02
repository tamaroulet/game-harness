# 06. 設定ファイル・CI/CD・ルート構成の詳細一覧

- **対象コミット／時点**: `origin/main`（コミット `d3aa3b6`）ベース（試作拡張設定は Draft PR #400 へ保全中）。
- **対象範囲**: `config/`（20 ファイル）、`.github/`（5 ファイル）、`.claude/`（1 ファイル）、およびリポジトリルート（5 ファイル）の合計 31 ファイル。
- **検証済みの事実**: 上記全 31 ファイルの実体、記述内容、サイズ、および `harness/` や GitHub Actions CI との連携動作。
- **未検証・検討中の範囲**: Draft PR #400 に含まれる新規設定ファイル（`config/ms_ledger_prompt.md`・`config/ms_verifier_prompt.md`）および `config/ms_run.json` の試作拡張は `main` 未統合です。

---

## 1. なぜ設定・CI/CD・規約をコードから切り離しているのか

`harness/` の Python コードが手順や制御ロジックを持つのに対し、`config/`・`.github/`・ルートファイル群は次の 3 つの理由から独立ファイルとして切り出されています。

1. **実験設定の固定と検査をコードと別に監査するため**: 比較実験で使う AI モデル名、許可ドメイン一覧、開発用課題の許可リストを JSON 設定ファイルへ外出しすることで、プログラム本体を書き換えずに `harness/model_pin.py` やテストが機械的に設定不備を点検できます。
2. **PR 内の自己改ざんによる承認突破を防ぐため**: GitHub の自動テストとマージ承認判定を `.github/` の定義とブランチ保護ルールセット（Ruleset）へ分離し、承認ワークフローは PR 側ではなく保護済みの `main` ブランチ側のスクリプトで動かすことで、PR 内でチェック定義を書き換えて自己承認する抜け道を塞いでいます。
3. **リポジトリ参加者の作業規約と環境再現性を明示するため**: ルートの `README.md`・`CLAUDE.md`・`requirements.lock`・`.gitattributes` により、第三者や AI がリポジトリを開いた瞬間に正本のありか・改行コード規則・最小限の外部依存パッケージを把握できるようにしています。

---

## 2. `config/` ディレクトリ（全 20 ファイル）

### 2-1. 隔離環境・エージェント実行口共通設定（`config/agy_sandbox/` を含む 9 ファイル）

| ファイルパス | サイズ | 状態区分 | 役割と中身の解説 |
| :--- | :---: | :--- | :--- |
| [`config/agy_sandbox.json`](../../../config/agy_sandbox.json) | 2,931 B | **現行（共通基盤）** | 隔離コンテナ内エージェント実行の中枢設定。CLI 種別（`agy`）、固定モデル名（`gemini-4-hydrogen-medium`）、`stream-json` 強制、CLI 配布元 URL とアーカイブ・展開バイナリ双方の SHA-512 ハッシュ、非 root 実行設定（`uid: 1000`, `home: /home/agent`, `workdir: /workspace`）、許可リストプロキシ（`daily-cloudcode-pa.googleapis.com`・`oauth2.googleapis.com`・`www.googleapis.com` のみ許可）、利用枠安全弁 `quota_guard`（Gemini 週間残 5%・5 時間残 10% 未満で停止）を定義します。 |
| [`config/agy_sandbox/egress.Dockerfile`](../../../config/agy_sandbox/egress.Dockerfile) | 430 B | **現行（共通基盤）** | 許可リスト付きプロキシ（`tinyproxy`: 指定ドメイン以外への外部通信を遮断する軽量中継コンテナ）のビルド定義。 |
| [`config/agy_sandbox/tinyproxy.conf`](../../../config/agy_sandbox/tinyproxy.conf) | 182 B | **現行（共通基盤）** | `tinyproxy` の設定（ポート `8888`、`FilterDefaultDeny Yes` で許可リスト外ドメインを全拒否、`ConnectPort 443` のみ許可）。 |
| [`config/agy_sandbox/hooks.json`](../../../config/agy_sandbox/hooks.json) | 4,213 B | **現行（共通基盤）** | `agy` CLI 向けの `PreToolUse`（ツール実行直前）フック定義。Web 検索・URL 取得・ブラウザ操作ツール群（28 種）を `deny_web.sh` へ、サブエージェント・ワークフローツール群（4 種）を `deny_subagent.sh` へルーティングして実行前に遮断します。 |
| [`config/agy_sandbox/deny_web.sh`](../../../config/agy_sandbox/deny_web.sh) | 229 B | **現行（共通基盤）** | `PreToolUse` で呼ばれ、拒否判定と通信不可メッセージ（`Web access is not available in this environment.`）を返す遮断スクリプト。 |
| [`config/agy_sandbox/deny_subagent.sh`](../../../config/agy_sandbox/deny_subagent.sh) | 357 B | **現行（共通基盤）** | `PreToolUse` で呼ばれ、拒否判定とサブエージェント利用不可メッセージ（`Subagents are not available in this environment.`）を返す遮断スクリプト。 |
| [`config/agy_sandbox/netcheck.py`](../../../config/agy_sandbox/netcheck.py) | 3,840 B | **現行（共通基盤）** | `sandbox.net_check` が標準入力経由でコンテナ内へ流し込んで実行する境界検査スクリプト。許可 3 ドメイン到達、PyPI・GitHub・npm・crates.io・Go Proxy 等 22 URL の遮断、直接 TCP 通信と `pip download` の失敗を確認し、問題なければ `BOUNDARY_OK` を出力します。 |
| [`config/agy_digests.json`](../../../config/agy_digests.json) | 260 B | **現行（維持）** | ホスト側（Windows）の `agy` バイナリおよび主要構成ファイルの期待 SHA-256 値を保持（`harness/agy_pinned.py` が照合）。 |
| [`config/machine.example.json`](../../../config/machine.example.json) | 618 B | **現行（テンプレート）** | マシン固有パス設定（リポジトリ外の `machine.json`）の雛形。`${local}` 等の展開例を示します。 |

### 2-2. ベンチマーク別・調査・ガバナンス設定（11 ファイル）

| ファイルパス | サイズ | 状態区分 | 役割と中身の解説 |
| :--- | :---: | :--- | :--- |
| [`config/ms_run.json`](../../../config/ms_run.json) | 6,356 B | **現行（主力）** | Multi-step SWE 実行設定。`dev_tasks`（`pandas` と `ooxml` のみ許可＋ベースイメージ SHA-256 固定）、`setup_net`、コンテナメモリ上限（`12288 MiB`）、実験単体上限（`run_tokens: 12000000`, `run_seconds: 172800`）、比較条件（`H0_fresh`・`H0_continue`・`H_continue`・`H_handoff`）、課題別第 1 関門検査リスト（`gate`）、タイムアウト（300 秒）、オフライン `pyflakes` 実行コマンドを定義します。 |
| [`config/research.json`](../../../config/research.json) | 4,054 B | **現行（運用基盤）** | 外部調査システムのバックエンド設定。俯瞰・比較は `claude-deep`（`claude-sonnet-5-5`）、照合は `claude`（`claude-haiku-5-5`）、反証は別系統の `agy`（`gemini-4-argon-medium`）へ割り当て、検索のみに制限する CLI フラグを固定します。`model_pin` の必須点検対象です。 |
| [`config/research_instruction.md`](../../../config/research_instruction.md) | 4,397 B | **現行（運用基盤）** | 外部調査を実行する AI に渡すシステムプロンプト。主張ごとの根拠 URL・逐語引用抜粋・出典階層分類の記述規約を指示します。 |
| [`config/research_schema.json`](../../../config/research_schema.json) | 1,180 B | **現行（運用基盤）** | 外部調査 CLI が返却すべき構造化出力の JSON Schema（`claims`・`source_url`・`quote`・`source_tier`・`kind` 等を強制）。 |
| [`config/risk_tiers.json`](../../../config/risk_tiers.json) | 577 B | **現行（ガバナンス）** | 高リスク変更パス区分（設定ファイル上のキー名 `tier2`）の判定表（`.github/workflows/*.yml`、`.github/scripts/ms4_approval_gate.py`、`.github/ms4-approvers`、`.claude/`、`tests/`）。第 2 関門とは無関係の PR 管理用区分です。 |
| [`config/phase1_dev.json`](../../../config/phase1_dev.json) | 1,717 B | **過去再現用（ガード）** | SlopCodeBench（開発用 11 問）と SWE-Game Mode 4（開発用 12 ゲーム・23 ケース）の許可リスト。`harness/phase1_dev.py` が参照して評価用課題の誤実行を防ぎます。 |
| [`config/fb_agy.json`](../../../config/fb_agy.json) | 1,460 B | **過去再現用** | FeatureBench 用 `agy` 設定（`gemini-4-hydrogen-medium` 固定、`model_pin` 検査対象として維持）。 |
| [`config/scb_run.json`](../../../config/scb_run.json) | 689 B | **過去再現用** | SlopCodeBench のデータ配置パス、環境設定パス、プロンプト種別（`just-solve`）、ベースイメージ名と固定 SHA-256 を定義します。 |
| [`config/sweg_run.json`](../../../config/sweg_run.json) | 730 B | **過去再現用** | SWE-Game Mode 4 のリポジトリパス、固定イメージ SHA-256、1 ケース上限時間（`budget_s: 3600`）、`playtest_kit: off`・`visual_judge: none` を定義します。 |
| [`config/rb_run.json`](../../../config/rb_run.json) | 2,088 B | **凍結ベンチ用** | RoadmapBench のデータパス、開発用 9 題の許可リストおよび固定イメージ SHA-256（`dev_tasks`）、実行ユーザー設定（`uid: 0`・`home: /root`・`workdir: /app`）を定義します。 |
| [`config/vpb_run.json`](../../../config/vpb_run.json) | 2,448 B | **過去再現用** | VibePrevisBench のリポジトリ・データリビジョン・イメージ SHA-256、開発用 3 題（`dev_tasks`）、実行時間上限（`budget_s: 14400`）、ホスト保護のため公式 16g から制限した `memory: 12g`、異常時再走上限（`max_rerun_batches: 2`）を定義します。 |

---

## 3. `.github/` ディレクトリ（全 5 ファイル）

| ファイルパス | サイズ | 役割とセキュリティ設計 |
| :--- | :---: | :--- |
| [`.github/workflows/harness-tests.yml`](../../../.github/workflows/harness-tests.yml) | 2,219 B | **自動テスト CI（継続的インテグレーション）**。`main` への push およびすべての PR に対し、`windows-latest`（`test` ジョブ）と `ubuntu-latest`（`test-linux` ジョブ）の両方で Python 3.12 を用意し、① `unittest discover -s tests`、② `harness.premises check --strict`、③ `harness.model_pin` を自動実行します。同一 PR への追加 push で古い実行を自動キャンセルします。 |
| [`.github/workflows/approval.yml`](../../../.github/workflows/approval.yml) | 2,359 B | **承認必須チェック `approval`**。通常の `pull_request` ではなく `pull_request_target` トリガーを用い、PR 側のコードではなく保護された既定ブランチ（`main`）先端の定義と承認者一覧をチェックアウトして判定を実行するため、PR 内でワークフローを書き換えて承認チェックを回避する行為を防ぎます。 |
| [`.github/scripts/ms4_approval_gate.py`](../../../.github/scripts/ms4_approval_gate.py) | 4,918 B | **承認判定スクリプト**。PR への新規コミット push（`synchronize`）イベント時は即座に `ms4:approved` ラベルを API で剥奪して再承認を要求します。ラベル付与等のイベント時は、① PR 現在の `head.sha` とイベント SHA の一致、② `ms4:approved` ラベルの存在、③ 最後のラベル付与者が承認者一覧に含まれること、の 3 点を GitHub API で照合します。 |
| [`.github/ms4-approvers`](../../../.github/ms4-approvers) | 409 B | `ms4:approved` ラベル付与権限を持つ承認者の GitHub ユーザー名一覧（1 行 1 名）。 |
| [`.github/ruleset-main.json`](../../../.github/ruleset-main.json) | 895 B | GitHub リポジトリに設定されている `main` ブランチ保護ルールセット（直接削除・履歴書き換え push 禁止、PR 経由必須、`test` と `approval` 両チェック通過必須）の定義写し（`tests/test_approval.py` が整合性を検査）。 |

---

## 4. `.claude/` およびルートファイル（全 6 ファイル）

| ファイルパス | サイズ | 役割 |
| :--- | :---: | :--- |
| [`.claude/settings.json`](../../../.claude/settings.json) | 42 B | リポジトリ内の Claude Code プロジェクト設定（最小権限 JSON、高リスク変更パス区分 `tier2` の対象）。 |
| [`.gitattributes`](../../../.gitattributes) | 210 B | テキストファイルの改行コードを LF に固定し、Windows 環境での書き込みによる CRLF 混入を防ぐ設定。 |
| [`.gitignore`](../../../.gitignore) | 25 B | Python バイトコードキャッシュ（`__pycache__/`）を Git 追跡対象から外す設定。 |
| [`CLAUDE.md`](../../../CLAUDE.md) | 3,517 B | リポジトリ作業規約。正本 3 層の扱い、秘密情報や未開封課題 ID の公開禁止、標準技術用語の使用、モデル固定規則、コンテナバッチ実行前の事前確認ルールを規定します。 |
| [`README.md`](../../../README.md) | 4,775 B（※） | リポジトリの公開トップページ。プロジェクトの目的、正本 3 層と各ディレクトリの概要、ローカル検証手順、タグ `archive/pre-v4` への案内を記載します（※`d3aa3b6` 時点は 4,775 B、本ガイドへの導線 1 行を追記した本整理ブランチ上では 4,959 B）。 |
| [`requirements.lock`](../../../requirements.lock) | 148 B | ハーネスおよび CI が使う Python 外部依存パッケージのバージョン固定ファイル（現在は `pyyaml==6.0.3` のみで、標準ライブラリ中心の軽量構成を維持）。 |
