"""Multi-step SWE（Harbor 形式）の実行口（Step B-1。WSL の root で走らせる）。

    python -m harness.ms_run run --task <名前> --out <置き場> [--cond <比較条件>] [--max-steps N] [--fake [--fake-oracle]]
                                 [--ledger-dir <固めた台帳>] [--wait-5h 0.10] [--allow-file <外の設定>]
    python -m harness.ms_run grade --task <名前> --step K --tar <成果物の tar> --out <置き場>   （利用枠 0 の採点だけ）

Harbor の多段の流れを、共通の層（sandbox・agy_port）と制御核（core.Chain）でなぞる。ベンチのコードとデータは変えない。

- 走らせるのは中身を読んだ dev の扱いの課題だけ（config/ms_run.json の dev_tasks。イメージの ID を固定の値と照らす）
- 実装役のコンテナは 1 つで、段をまたいで残す（Harbor と同じ）。上限は task.toml の environment の cpus と memory_mb
  （mem_cap_mb を超える値は mem_cap_mb に切る）。境界は内部のネットワークと許可リストのプロキシ（モデルの API だけ）。
  実装役の uid は sandbox.uid（0 でなければ、段の workdir の重ねと setup.sh の後に /app をその uid に渡す）
- 段ごと（task.toml の steps の順）：steps/<段>/workdir/ を /app に重ね、setup.sh があれば root で走らせる（setup_net の
  課題だけ、その間だけ既定の bridge につなぎ、プロキシの環境を外す。課題自身の道具の取得で、実装役のターンではない。終わった
  後、内部のネットワークだけに戻ったことを確認する）→ 境界の検査 → 制御核の Chain で段（単位）を回す（比較条件 conditions：
  gate＝第 1 関門の押し返し・context＝段の間の文脈・stop_rules＝H_stop_1・rollback・halt_on_stop。段の時間の上限は task.toml の
  段の agent の timeout_sec で、押し返しと検査を含めて全比較条件で同じ）→ 実装役のプロセスを止める → /app を artifacts の
  exclude とハーネスのファイルを除いて tar にし、ホストで tarfile の data の filter で展開して（Harbor と同じ）、段の
  tests/Dockerfile から作った採点のイメージの新しいコンテナ（ネットワーク無し・verifier.environment の上限）の /app に写す →
  /tests/test.sh → /logs/verifier の reward.json と段の報告
- 第 1 関門（harness/ms_adapter.py の MsAdapter）は公式のテストを使わない（A にも見えるものだけ。設計 §5-1 の公平の決まり）。
  検査は汎用の第 1 関門（harness/ms_gate.py。課題の名前でなく、段の頭の /app のビルドの印で決める）
- H 条件は、段ごとに固めた上流の台帳（harness/ms_ledger.py。--ledger-dir）を制御核の台帳にし、第 2 関門（harness/
  ms_second.py）を差し替え口に入れる。第 1 関門を初めて通った時点の /app は押し返しの前の記録として s<k>_firstpass_art.tar に
  残す（台帳と第 1 関門だけの寄与と、第 2 関門の寄与を、後で grade で切り分ける）
- 止める線（実験単体）：limits の run_tokens（実装役と検証役のキャッシュでない入力＋出力のトークンの累計）と run_seconds
  （走りの壁時計）を段の前ごとに見る。利用枠は週の安全弁（quota_guard）を切れば止め、5 時間の枠が quota_wait_5h（既定は
  安全弁と同じ 10%。--wait-5h）を切れば枠の reset まで待つ
- 比較条件の値のうち、有料の承認の前に固めるもの（settings_lock）が draft の間は、記録に案の印を残し、本物の agy の走りは
  --allow-draft-settings が無ければ止める
- 偽物の agy（--fake、利用枠 0）で通しを確認する。--fake-oracle は段の 1 回目のターンの後に段の公式の solve.sh を当て、多段の
  受け渡しと別の採点のコンテナで 1.0 になることを確認する
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agy_port  # noqa: E402
import agy_quota  # noqa: E402
import core  # noqa: E402
import exitcode  # noqa: E402
import model_pin  # noqa: E402
from ms_adapter import HARNESS_FILES, WORKDIR, MsAdapter, safe_extract  # noqa: E402
import ms_gate  # noqa: E402
import ms_ledger  # noqa: E402
import ms_second  # noqa: E402
import phase1_dev  # noqa: E402
import sandbox  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "ms_run.json"
TASK_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{2,63}$")
NO_PROXY_ENV = ["env", "-u", "HTTPS_PROXY", "-u", "HTTP_PROXY", "-u", "https_proxy", "-u", "http_proxy",
                "-u", "NO_PROXY", "-u", "no_proxy"]
SOLUTION, VERIFIER = "/solution", "/logs/verifier"
COND_KEYS = {"gate", "context", "max_rounds", "stop_rules", "rollback", "halt_on_stop", "show_ledger", "protect",
             "ledger", "second_gate", "second_stack"}
COND_DEFAULTS = {"gate": False, "context": "fresh", "max_rounds": 4, "stop_rules": {}, "rollback": False,
                 "halt_on_stop": False, "show_ledger": False, "protect": True, "ledger": False, "second_gate": False,
                 "second_stack": "regress"}


# ---------------------------------------------------------------- 試験できる部品（docker に依らない）

def load_config(path=CONFIG, common=agy_port.CONFIG, allow_file=None):
    """設定を読む。allow_file（公開のリポジトリの外の JSON：{"tasks": {名前: イメージの ID}, "setup_net": [...]}）を渡すと、
    走らせてよい課題に足す（S3c の区画の課題の名前をリポジトリに書かないため）。"""
    cfg = agy_port.load_config(common)
    cfg["ms"] = json.loads(Path(path).read_text(encoding="utf-8"))
    cfg["sandbox"] = dict(cfg["sandbox"], **cfg["ms"]["sandbox"])
    if allow_file:
        raw = Path(allow_file).read_bytes()
        extra = json.loads(raw.decode("utf-8"))
        for task, image_id in (extra.get("tasks") or {}).items():
            if not TASK_RE.match(task) or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(image_id)):
                raise ValueError("外の設定の課題の名前かイメージの ID の形が違う")
            cfg["ms"]["dev_tasks"][task] = image_id
        cfg["ms"]["setup_net"] = sorted(set(cfg["ms"]["setup_net"]) | set(extra.get("setup_net") or []))
        cfg["ms"]["allow_file_sha256"] = hashlib.sha256(raw).hexdigest()
    return cfg


def lock_value(cfg, key):
    node = cfg["ms"]
    for part in key.split("."):
        node = node.get(part) if isinstance(node, dict) else None
    return node


def settings_lock(cfg):
    """承認の前に固める比較条件の値（settings_lock の keys）の印：状態・値の SHA-256・値。"""
    lock = cfg["ms"].get("settings_lock") or {}
    values = {k: lock_value(cfg, k) for k in lock.get("keys", [])}
    digest = hashlib.sha256(json.dumps(values, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return {"status": lock.get("status"), "since": lock.get("since"), "keys": list(values), "sha256": digest}


def quota_wait(cfg, wait_5h, *, read=agy_quota.read, sleep=time.sleep, now=time.time, max_wait_s=6 * 3600):
    """段の頭の利用枠：週が安全弁を切れば止め、5 時間の枠が wait_5h を切れば reset まで待って読み直す。
    (最後の読み, ok, 理由, 待った秒)。"""
    weekly = cfg["quota_guard"].get("gemini-weekly")
    waited = 0.0
    while True:
        rec = read()
        ok, why = agy_port.quota_ok(rec, {"gemini-weekly": weekly})
        if not ok:
            return rec, False, why, waited
        h = ((rec or {}).get("buckets") or {}).get("gemini-5h") or {}
        frac = h.get("remaining_fraction")
        if isinstance(frac, (int, float)) and frac >= wait_5h:
            return rec, True, None, waited
        reset = reset_epoch(h.get("reset_time"))
        if reset is None or waited >= max_wait_s:
            return rec, False, f"gemini-5h の残り {frac} が待ちの線 {wait_5h} を切り、reset を待てない", waited
        dt = min(max(reset - now() + 60, 60), max_wait_s - waited)
        sleep(dt)
        waited += dt


def quota_head(cfg, wait_5h, fake, **kw):
    """本物の agy を呼ぶ前の利用枠（段の頭と同じ決まり。ms_replay と ms_ledger も使う）。偽物では読まない。(記録, ok, 理由)。"""
    if fake:
        return {}, True, None
    q, ok, why, waited = quota_wait(cfg, wait_5h, **kw)
    return {"quota_before": q, "quota_waited_s": waited}, ok, why


def quota_tail(rec, read=agy_quota.read):
    """呼んだ後の読みと週の差（ポイント）を rec に足す。読めなくても走りは止めない（記録だけ）。"""
    if "quota_before" in rec:
        try:
            rec["quota_after"] = read()
            rec["used_pt"] = used_pt(rec["quota_before"], rec["quota_after"])
        except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired) as e:
            rec["quota_after_error"] = str(e)[:200]
    return rec


def reset_epoch(text):
    from datetime import datetime
    if not isinstance(text, str) or not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def require_dev(cfg, task):
    if task not in cfg["ms"]["dev_tasks"]:
        raise phase1_dev.NotDevError("中身を読んだ dev の扱いの課題（config/ms_run.json の dev_tasks）の外は走らせない"
                                     "（held-out の誤走の防止）")
    if not TASK_RE.match(task):
        raise ValueError(f"課題の名前の形が違う: {task!r}")
    return task


def condition(cfg, name):
    """比較条件の設定（config/ms_run.json の conditions）。知らないキーと context は止める。"""
    conds = cfg["ms"]["conditions"]
    if name.startswith("_") or name not in conds:
        raise ValueError(f"比較条件が無い: {name!r}（{sorted(k for k in conds if not k.startswith('_'))}）")
    c = {k: v for k, v in conds[name].items() if not k.startswith("_")}
    unknown = set(c) - COND_KEYS
    if unknown:
        raise ValueError(f"比較条件 {name} に知らないキー: {sorted(unknown)}")
    c = dict(COND_DEFAULTS, **c)
    if c["context"] not in core.CONTEXTS:
        raise ValueError(f"比較条件 {name} の context が違う: {c['context']!r}")
    return c


def gate_checks(plan):
    """汎用の第 1 関門の決め（ms_gate.Plan）→ core.Check の並び。知らない kind は止める。"""
    out = []
    for d in plan.checks:
        if d["kind"] not in MsAdapter.KINDS:
            raise ValueError(f"検査の kind が違う: {d['kind']!r}（{MsAdapter.KINDS}）")
        out.append(core.Check(d["id"], d["kind"], list(d.get("target") or []), bool(d.get("required", True))))
    return out


def plan_gate(cfg, adapter):
    """段の頭の /app から汎用の第 1 関門を決める（印の一覧・pytest の有無・既存の CMake のビルドのフォルダ）。"""
    paths = sorted(adapter.manifest())
    has_pytest = True
    if any(p in ("pyproject.toml", "setup.py", "setup.cfg") for p in paths):
        code, _, _ = adapter._exec(["python", "-m", "pytest", "--version"], timeout=120)
        has_pytest = code == 0
    caches = {}
    for d in ms_gate.cmake_build_dirs(paths):
        code, out, _ = adapter._exec(["cat", f"{WORKDIR}/{d}/CMakeCache.txt"], user=0, timeout=60)
        if code == 0:
            caches[d] = out.decode("utf-8", "replace")
    return ms_gate.plan(cfg["ms"]["gate"], paths, has_pytest=has_pytest, cmake_caches=caches)


def step_unit(step, checks, doc=None, build_ids=(), carried_max=60):
    """段 → 制御核の単位。doc（固めた上流の台帳）があれば、その要件を制御核の台帳にし、実装役に見せる表示を添える。
    無ければ段の指示書を 1 つの要件にする（素の H0）。"""
    if doc is not None:
        ledger = ms_ledger.to_core(doc, checks, build_ids)
        return core.Unit(ledger, step["instruction"], ledger_text=ms_ledger.render(doc, ledger.checks, carried_max))
    req = core.Requirement("S", "instruction", f"{step['name']}: instruction.md",
                           [c.id for c in checks if c.required])
    return core.Unit(core.Ledger(step["name"], [req], [core.Check(**asdict(c)) for c in checks]), step["instruction"])


def image_tag(task, suffix):
    return "msscan-" + re.sub(r"[^a-z0-9.]", "-", task)[:48] + ":" + suffix


def capped(mb, cap):
    return min(int(mb), int(cap))


def limits(cpus, memory_mb, cap):
    m = capped(memory_mb, cap)
    return ["--cpus", str(cpus), "--memory", f"{m}m", "--memory-swap", f"{m}m"]


def read_task(cfg, task):
    """task.toml → 上限・artifacts の exclude・段の並び（名前・instruction・時間の上限・ファイルの SHA-256）。"""
    d = Path(cfg["ms"]["data"]) / task
    meta = tomllib.loads((d / "task.toml").read_text(encoding="utf-8"))
    env = meta["environment"]
    venv = (meta.get("verifier") or {}).get("environment") or env
    exclude = []
    for a in meta.get("artifacts", []):
        if isinstance(a, dict) and a.get("source") == WORKDIR:
            exclude += list(a.get("exclude") or [])
    steps = []
    for s in meta["steps"]:
        sd = d / "steps" / s["name"]
        files = ["instruction.md"] + sorted(str(p.relative_to(sd)).replace(os.sep, "/")
                                            for p in (sd / "tests").rglob("*") if p.is_file())
        steps.append({"name": s["name"], "dir": str(sd),
                      "agent_timeout_s": int((s.get("agent") or {}).get("timeout_sec")
                                             or (meta.get("agent") or {}).get("timeout_sec") or 3600),
                      "verifier_timeout_s": int((s.get("verifier") or {}).get("timeout_sec")
                                                or (meta.get("verifier") or {}).get("timeout_sec") or 1800),
                      "instruction": (sd / "instruction.md").read_text(encoding="utf-8"),
                      "setup": (sd / "workdir" / "setup.sh").is_file(),
                      "sha256": {f: hashlib.sha256((sd / f).read_bytes()).hexdigest() for f in files}})
    return {"dir": str(d), "cpus": env["cpus"], "memory_mb": env["memory_mb"], "v_cpus": venv["cpus"],
            "v_memory_mb": venv["memory_mb"], "exclude": exclude, "steps": steps,
            "strategy": meta.get("multi_step_reward_strategy")}


def tar_excludes(exclude):
    return [f"--exclude={p}" for p in list(exclude) + list(HARNESS_FILES)]


def weekly(q):
    try:
        return q["buckets"]["gemini-weekly"]["remaining_fraction"]
    except (TypeError, KeyError):
        return None


def used_pt(before, after):
    """週の残りの差 × 100（ポイント。記録だけで、止める線には使わない）。読めなければ None。"""
    w0, w1 = weekly(before), weekly(after)
    return None if w0 is None or w1 is None else round((w0 - w1) * 100, 3)


def run_tokens(records):
    """実行口のターンの記録の、キャッシュでない入力と出力（思考を含む）のトークンの累計。"""
    n = 0
    for r in records:
        u = r.get("usage") or {}
        n += sum(u.get(k) or 0 for k in ("input_tokens", "output_tokens") if isinstance(u.get(k), int))
    return n


def run_limit(lim, tokens, seconds):
    """実験単体の上限（limits の run_tokens・run_seconds）に当たったか。(止めるか, 理由)。"""
    if lim.get("run_tokens") and tokens >= lim["run_tokens"]:
        return True, f"走りのトークン {tokens} ≥ 上限 {lim['run_tokens']}"
    if lim.get("run_seconds") and seconds >= lim["run_seconds"]:
        return True, f"走りの壁時計 {round(seconds)} 秒 ≥ 上限 {lim['run_seconds']} 秒"
    return False, None


def groups(report):
    """段の報告（stepNN-report.json）→ 群ごとの要約 {群: {部: {passed, total} か reward}}。形が違えば None。"""
    fam = (report or {}).get("families")
    if not isinstance(fam, dict):
        return None
    out = {}
    for g, parts in fam.items():
        out[g] = {}
        for k, v in (parts.items() if isinstance(parts, dict) else []):
            det = v.get("detail") if isinstance(v, dict) else None
            if isinstance(det, dict) and "passed" in det and "total" in det:
                out[g][k] = {"passed": det["passed"], "total": det["total"]}
            elif isinstance(v, dict) and "score" in v:
                out[g][k] = {"score": v["score"]}
    return out


def mib(n):
    return None if n is None else round(n / (1024 * 1024))


class OraclePort:
    """--fake-oracle の実行口の包み：単位の 1 回目のターンの後に、段の公式の solve.sh を 1 回だけ当てる（制御核から見ると、
    1 回目のターンで正解を書いたエージェント）。"""

    def __init__(self, inner, box, sbx, out_dir, as_agent=False):
        self.inner, self.box, self.sbx, self.out_dir, self.as_agent = inner, box, sbx, out_dir, as_agent
        self.step, self.k, self.done, self.applied = None, None, True, {}

    def arm(self, step, k):
        self.step, self.k, self.done = step, k, False

    def start(self, text, budget_s):
        return self._after(self.inner.start(text, budget_s))

    def send(self, text, budget_s):
        return self._after(self.inner.send(text, budget_s))

    def _after(self, turn):
        if not self.done:
            self.done = True
            self.applied[self.k] = apply_oracle(self.box, self.step, self.out_dir, self.k,
                                                self.sbx if self.as_agent else None)
            give_app(self.box, self.sbx)
        return turn


# ---------------------------------------------------------------- コンテナの中の操作

def check_image(ref, want):
    got = sandbox.must(["docker", "image", "inspect", "-f", "{{.Id}}", ref], "image inspect").strip()
    if got != want:
        raise RuntimeError(f"課題のイメージの ID が固定の値と違う: {got}")
    return got


def give_app(box, sbx):
    """実装役が root でなければ /app をその uid に渡す（段の workdir の重ね・setup.sh・正解は root で書くため）。"""
    if int(sbx["uid"]) != 0:
        sandbox.must_root(box, f"chown -R {sbx['uid']}:{sbx['uid']} {WORKDIR}", "app chown", timeout=600)


def root_paths(env):
    """イメージの環境の変数（"K=V" の並び）のうち、値が /root の下の 1 つのパスのもの → {K: パス}（PATH のような並びは除く）。"""
    out = {}
    for kv in env or []:
        k, _, v = kv.partition("=")
        if v.startswith("/root/") and ":" not in v and " " not in v:
            out[k] = v.rstrip("/")
    return out


def give_root_paths(box, sbx, image):
    """実装役が root でなければ、課題のイメージの環境の変数が指す /root の下の置き場（例：Go の GOCACHE=/root/.cache/go-build）を
    作ってその uid に渡し、/root からそこまでのディレクトリを通れるようにする（o+x。中身の一覧は見せない）。課題のイメージは
    root を前提に作られているため（2026-11-26 の ooxml で実測）。渡したものを返す。"""
    if int(sbx["uid"]) == 0:
        return {}
    env = json.loads(sandbox.must(["docker", "image", "inspect", "-f", "{{json .Config.Env}}", image], "image env") or "[]")
    paths = root_paths(env)
    for p in sorted(set(paths.values())):
        parts = p.split("/")[1:]
        walk = ["/" + "/".join(parts[:i]) for i in range(1, len(parts))]   # /root, /root/.cache, ...（p の手前まで）
        sandbox.must_root(box, f"mkdir -p '{p}' && chown -R {sbx['uid']}:{sbx['uid']} '{p}' && "
                               + " && ".join(f"chmod o+x '{d}'" for d in walk), "root path handover")
    return paths


def overlay_and_setup(box, step, net, setup_net, out_dir, k, sbx):
    """段の workdir を /app に重ね、setup.sh を root で走らせる（setup_net なら、その間だけ bridge につなぐ）。"""
    wd = Path(step["dir"]) / "workdir"
    rec = {}
    if wd.is_dir():
        sandbox.must(["docker", "cp", f"{wd}/.", f"{box}:{WORKDIR}/"], "workdir copy")
    if step["setup"]:
        if setup_net:
            sandbox.must(["docker", "network", "connect", "bridge", box], "setup network connect")
        t0 = time.time()
        try:
            code, out = sandbox.sh(["docker", "exec", "--user", "0:0", "-w", WORKDIR, box] + NO_PROXY_ENV +
                                   ["bash", "setup.sh"], timeout=3600)
        finally:
            if setup_net:
                sandbox.sh(["docker", "network", "disconnect", "bridge", box])
        (Path(out_dir) / f"s{k}_setup.log").write_text(out, encoding="utf-8")
        rec = {"rc": code, "seconds": round(time.time() - t0, 1), "network": "bridge" if setup_net else "none"}
    give_app(box, sbx)
    nets = sandbox.must(["docker", "inspect", "-f", "{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}", box],
                        "inspect networks").split()
    if nets != [net["internal"]]:
        raise RuntimeError(f"setup の後のネットワークが内部のネットワークだけでない: {nets}")
    return rec


def apply_oracle(box, step, out_dir, k, sbx=None):
    """段の公式の solve.sh を当てる。sbx を渡すと実装役の uid と HOME で走らせる（実装役が非 root で段をこなせるかの測り）。"""
    sandbox.must_root(box, f"rm -rf {SOLUTION}", "solution clean")
    sandbox.copy_in(box, Path(step["dir"]) / "solution", SOLUTION, "solution copy")
    user = ["--user", "0:0"]
    if sbx is not None:
        sandbox.must_root(box, f"chmod -R a+rX {SOLUTION}", "solution chmod")
        user = ["--user", f"{sbx['uid']}:{sbx['uid']}", "-e", f"HOME={sbx['home']}"]
    code, out = sandbox.sh(["docker", "exec"] + user + ["-w", WORKDIR, box] + NO_PROXY_ENV +
                           ["bash", f"{SOLUTION}/solve.sh"], timeout=3600)
    (Path(out_dir) / f"s{k}_oracle_solve.log").write_text(out, encoding="utf-8")
    sandbox.as_root(box, f"rm -rf {SOLUTION}", timeout=60)
    return {"rc": code, "user": "agent" if sbx is not None else "root"}


def artifact(box, t, out_dir, k):
    """/app の tar（exclude とハーネスのファイルを除く）を取り出し、ホストで data の filter で展開する。"""
    ex = " ".join(f"'{e}'" for e in tar_excludes(t["exclude"]))
    code, out = sandbox.as_root(box, f"cd {WORKDIR} && tar -cf /tmp/ms_art.tar {ex} .", timeout=1800)
    tar_path = Path(out_dir) / f"s{k}_art.tar"
    sandbox.must(["docker", "cp", f"{box}:/tmp/ms_art.tar", str(tar_path)], "artifact copy")
    sandbox.as_root(box, "rm -f /tmp/ms_art.tar", timeout=60)
    dest = Path(tempfile.mkdtemp(prefix=f"ms_art{k}_", dir=out_dir))
    n = safe_extract(tar_path.read_bytes(), dest)
    return dest, {"tar_rc": code, "bytes": tar_path.stat().st_size, "members": n}


def build_image(img, context):
    """採点のイメージを作る。同じタグを別の走りが同時に作り直すと、後の方が AlreadyExists で落ちる（2026-11-27 に偽物の通しと
    組み合わせの採点を並べて実測）ので、タグごとのファイルの鍵で順番にする（POSIX の上だけ。WSL で走らせる）。"""
    try:
        import fcntl
    except ImportError:
        fcntl = None
    lock = Path(tempfile.gettempdir()) / ("msbuild-" + re.sub(r"[^A-Za-z0-9_.-]", "_", img) + ".lock")
    with open(lock, "w") as f:
        if fcntl is not None:
            fcntl.flock(f, fcntl.LOCK_EX)
        sandbox.must(["docker", "build", "-q", "-t", img, str(context)], "verifier build", timeout=3600)


def on_term(signum, frame):
    """SIGTERM を KeyboardInterrupt にして、finally の後始末（コンテナを消す）を走らせる。裏で起こした走りは SIGINT を
    無視して始まる（非対話のシェルの &）ので、止めるのは SIGTERM で行う。"""
    raise KeyboardInterrupt(f"signal {signum}")


def verify(t, step, k, art_dir, tag, out_dir, cap):
    """段の tests/Dockerfile から採点のイメージを作り、新しいコンテナ（ネットワーク無し）で test.sh。"""
    img = image_tag(tag["task"], f"step{k}")
    t0 = time.time()
    build_image(img, Path(step["dir"]) / "tests")
    rec = {"image": img, "image_id": sandbox.must(["docker", "image", "inspect", "-f", "{{.Id}}", img], "inspect").strip(),
           "build_s": round(time.time() - t0, 1)}
    v = f"{tag['prefix']}-v{k}"
    sandbox.remove(v)
    sandbox.must(["docker", "run", "-d", "--name", v, "--network", "none", "-w", WORKDIR] +
                 limits(t["v_cpus"], t["v_memory_mb"], cap) + [img, "sleep", "infinity"], "verifier run")
    try:
        sandbox.must_root(v, f"mkdir -p {WORKDIR} {VERIFIER}", "verifier dirs")
        sandbox.must(["docker", "cp", f"{art_dir}/.", f"{v}:{WORKDIR}/"], "artifact restore")
        t1, timed_out = time.time(), False
        try:
            code, out = sandbox.sh(["docker", "exec", "--user", "0:0", "-w", WORKDIR, v, "bash", "/tests/test.sh"],
                                   timeout=step["verifier_timeout_s"])
        except subprocess.TimeoutExpired as e:
            code, out, timed_out = agy_port.HARD_TIMEOUT_RC, agy_port.timeout_output(e), True
        (Path(out_dir) / f"s{k}_test.log").write_text(out, encoding="utf-8")
        vdir = Path(out_dir) / f"s{k}_verifier"
        sandbox.sh(["docker", "cp", f"{v}:{VERIFIER}", str(vdir)])
        reward, report = None, None
        try:
            reward = json.loads((vdir / "reward.json").read_text(encoding="utf-8")).get("reward")
        except (OSError, ValueError, AttributeError):
            pass
        for p in sorted(vdir.glob("step*-report.json")) if vdir.is_dir() else []:
            try:
                report = json.loads(p.read_text(encoding="utf-8"))
            except ValueError:
                pass
        rec.update(rc=code, seconds=round(time.time() - t1, 1), timeout=timed_out, reward=reward,
                   score=(report or {}).get("reward"), groups=groups(report),
                   peak_mib=mib(sandbox.memory_peak(v)), oom_kills=sandbox.oom_kills(v))
    finally:
        sandbox.remove(v)
    return rec


# ---------------------------------------------------------------- 1 つの課題を回す

def write_record(out_dir, rec):
    (Path(out_dir) / "record.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")


def unit_digest(urec):
    """単位の記録の要約（record.json に入れる。全文は unit_s<k>.json）。"""
    return {"decision": urec["decision"], "stop": urec["stop"], "stop_rule": urec.get("stop_rule"),
            "rounds": len(urec["rounds"]), "verdicts": [r["verdict"] for r in urec["rounds"]],
            "seconds": urec.get("seconds"), "chain": urec.get("chain"), "resume": urec.get("resume"),
            "usage": core.total_usage(urec)}


def head_build(adapter, checks, cfg):
    """段の頭でビルドの検査を 1 回走らせて秒を測り、検査の時間の上限（窓）を決める。(記録, 窓の秒)。"""
    if not checks:
        return {}, ms_gate.window_s(cfg["ms"]["gate"], [])
    t0 = time.time()
    res = adapter.verify(checks)
    rec = {r.id: {"status": r.status, "seconds": r.seconds} for r in res}
    rec["_total_s"] = round(time.time() - t0, 1)
    return rec, ms_gate.window_s(cfg["ms"]["gate"], [r.seconds for r in res])


def run_task(cfg, task, out_dir, *, cond="H0_continue", max_steps=None, fake=False, fake_oracle=False, token_file=None,
             oracle_as_agent=False, ledger_dir=None, fake_second_fail=(), wait_5h=None):
    require_dev(cfg, task)
    c = condition(cfg, cond)
    if c["ledger"] and not ledger_dir:
        raise RuntimeError(f"比較条件 {cond} は固めた台帳（--ledger-dir）が要る")
    wait_5h = float(cfg["ms"].get("quota_wait_5h", 0.10) if wait_5h is None else wait_5h)
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise RuntimeError(f"置き場がすでにある: {out_dir}")
    out_dir.mkdir(parents=True)
    sbx, net, ms = cfg["sandbox"], cfg["network"], cfg["ms"]
    cap = int(ms["mem_cap_mb"])
    t = read_task(cfg, task)
    steps = t["steps"][:max_steps] if max_steps else t["steps"]
    setup_net = task in ms.get("setup_net", [])
    tag = {"task": task, "prefix": f"ms-{re.sub(r'[^a-z0-9]', '-', task)[:24]}-{os.getpid()}"}
    rec = {"task": task, "cond": cond, "condition": c, "fake": fake, "fake_oracle": fake_oracle,
           "oracle_as_agent": oracle_as_agent, "model": cfg["agent"]["model_name"], "settings_lock": settings_lock(cfg),
           "ledger_dir": str(ledger_dir) if ledger_dir else None, "wait_5h": wait_5h,
           "handoff_file": ms.get("handoff_file", core.HANDOFF_FILE), "fake_second_fail": sorted(fake_second_fail),
           "limits": {"cpus": t["cpus"], "memory_mb": capped(t["memory_mb"], cap), "memory_mb_task": t["memory_mb"],
                      "v_cpus": t["v_cpus"], "v_memory_mb": capped(t["v_memory_mb"], cap), "mem_cap_mb": cap},
           "run_limits": {k: v for k, v in ms["limits"].items() if not k.startswith("_")},
           "user": sbx["uid"], "home": sbx["home"], "workdir": sbx["workdir"], "allow": net["allow"],
           "setup_net": setup_net, "exclude": t["exclude"], "steps_total": len(t["steps"]), "steps_run": [],
           "strategy": t["strategy"]}
    box, t_run = None, time.time()
    try:
        image = image_tag(task, "env")
        rec["image_id"] = check_image(image, ms["dev_tasks"][task])
        rec["egress"] = sandbox.ensure_egress(net)
        box = sandbox.start(net, sbx, image, f"{tag['prefix']}-agent", extra=limits(t["cpus"], t["memory_mb"], cap))
        rec["root_paths"] = give_root_paths(box, sbx, image)
        agy = agy_port.AgyPort(cfg, box, lambda n: out_dir / f"stream_t{n}.jsonl", label=task, fake=fake)
        rec["hooks_sha256"] = agy.install(token_file)
        port = OraclePort(agy, box, sbx, out_dir, as_agent=oracle_as_agent) if fake_oracle else agy
        hfile = ms.get("handoff_file", core.HANDOFF_FILE)
        adapter = MsAdapter(box, sbx, out_dir, pyflakes_cmd=ms.get("pyflakes"),
                            check_timeout_s=ms.get("check_timeout_s", 300), keep_checkpoints=c["rollback"],
                            harness_files=(hfile,) + tuple(f for f in HARNESS_FILES if f != core.HANDOFF_FILE),
                            art_exclude=t["exclude"], keep_head=c["second_gate"], skip_dirs=ms["gate"].get("skip_dirs", ()))
        second = None
        if c["second_gate"]:
            second = ms_second.SecondGate(cfg, box, adapter, out_dir, net=net, token_file=token_file, fake=fake,
                                          limits=limits(t["cpus"], t["memory_mb"], cap), fake_fail=fake_second_fail,
                                          prefix=tag["prefix"])
        chain = core.Chain(port, adapter, expected_model=cfg["agent"]["model_name"], context=c["context"],
                           gate=c["gate"], show_ledger=c["show_ledger"], max_rounds=c["max_rounds"],
                           stop_rules=c["stop_rules"], rollback=c["rollback"], halt_on_stop=c["halt_on_stop"],
                           protect=c["protect"], second_gate=second, second_stack=c["second_stack"], handoff_file=hfile)
        for k, step in enumerate(steps, 1):
            s = {"k": k, "name": step["name"], "files_sha256": step["sha256"],
                 "prompt_sha256": hashlib.sha256(step["instruction"].encode("utf-8")).hexdigest()}
            rec["steps_run"].append(s)
            stop, why = run_limit(ms["limits"], run_tokens(agy.records) + run_tokens(second.records if second else []),
                                  time.time() - t_run)
            if stop:
                rec["stopped"] = why
                break
            if not fake:
                s["quota_before"], ok, why, s["quota_waited_s"] = quota_wait(cfg, wait_5h)
                if not ok:
                    rec["stopped"] = why
                    break
            s["setup"] = overlay_and_setup(box, step, net, setup_net, out_dir, k, sbx)
            s["network"] = sandbox.net_check(box, sbx)
            if not s["network"]["ok"]:
                raise RuntimeError(f"境界の検査に落ちた: {s['network']}")
            adapter.unit, adapter.k, checks, build_ids = step["name"], k, [], []
            if c["gate"]:
                plan = plan_gate(cfg, adapter)
                checks, build_ids = gate_checks(plan), plan.build_ids()
                s["gate_plan"] = {"rows": plan.rows, "checks": [x.id for x in checks], "notes": plan.notes}
                adapter.timeout = int(ms.get("check_timeout_s", 300))
                adapter.begin_unit(step["name"], checks)
                s["head_build"], adapter.timeout = head_build(adapter, [x for x in checks if x.id in build_ids], cfg)
                s["check_window_s"] = adapter.timeout
            doc = ms_ledger.load(ledger_dir, k, step["name"], step["instruction"]) if c["ledger"] else None
            if doc is not None:
                s["ledger"] = {"sha256": doc["sha256"], "requirements": len(doc["requirements"]),
                               "usage": doc["generated"].get("usage"), "fake": doc["generated"].get("fake")}
            unit = step_unit(step, checks, doc, build_ids, int(ms["ledger"].get("render_carried_max", 60)))
            if second is not None:
                second.set_unit(k, step, doc)
            n_sg = len(second.records) if second else 0
            recorded_before = list(chain.recorded_second)
            if fake_oracle:
                port.arm(step, k)
            n0 = len(agy.records)
            s["agent_start"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            urec = chain.run(unit, step["agent_timeout_s"])
            (out_dir / f"unit_s{k}.json").write_text(core.dumps(urec), encoding="utf-8")
            turns = agy.records[n0:]
            s["unit"] = unit_digest(urec)
            s["turns"] = [{kk: v for kk, v in tr.items() if kk != "turn"} for tr in turns]
            s["valid"] = bool(turns) and all(tr["valid"] for tr in turns)
            s["tokens"] = run_tokens(turns)
            if second is not None:
                vt = second.records[n_sg:]
                s["verifier"] = {"turns": len(vt), "tokens": run_tokens(vt), "valid": all(tr["valid"] for tr in vt),
                                 "log": [e for e in second.log if e["k"] == k]}
                s["tokens_by_role"] = {"implementer": s["tokens"], "verifier": run_tokens(vt)}
            s["first_pass"] = adapter.first_passes.get(step["name"])
            if recorded_before:
                res = adapter.verify(recorded_before)
                s["second_recorded"] = [{"id": r.id, "status": r.status, "errors": r.errors[:3]} for r in res]
            s["left_procs_after_agent"] = sandbox.stop_user(box, sbx)
            s["memory"] = {"after_agent_peak_mib": mib(sandbox.memory_peak(box)), "oom_kills": sandbox.oom_kills(box)}
            bad = [tr for tr in turns if tr.get("model_error")]
            if bad:
                rec["stopped"] = "モデルの照合に落ちた（採点しない）"
                raise model_pin.ModelPinError(bad[0]["model_error"])
            if fake_oracle:
                s["oracle"] = port.applied.get(k)
            if not fake:
                s["quota_after"] = agy_quota.read()
                s["used_pt"] = used_pt(s["quota_before"], s["quota_after"])
            art_dir, s["artifact"] = artifact(box, t, out_dir, k)
            try:
                s["eval"] = verify(t, step, k, art_dir, tag, out_dir, cap)
            finally:
                shutil.rmtree(art_dir, ignore_errors=True)
            write_record(out_dir, rec)
            if chain.halted is not None:
                rec["stopped"] = "合格せずに止まった単位で列を止めた（halt_on_stop。人の裁定を待つ）"
                break
        rec["adapter_notes"] = adapter.notes
        rec["run_tokens"] = run_tokens(agy.records) + run_tokens(second.records if second else [])
        rec["tokens_by_role"] = {"implementer": run_tokens(agy.records),
                                 "verifier": run_tokens(second.records if second else []),
                                 "ledger_writer": sum(sum(((x.get("ledger") or {}).get("usage") or {}).get(kk) or 0
                                                          for kk in ("input_tokens", "output_tokens"))
                                                      for x in rec["steps_run"])}
        rec["run_seconds"] = round(time.time() - t_run, 1)
        rec["memory"] = {"agent_peak_mib": mib(sandbox.memory_peak(box)), "agent_oom_kills": sandbox.oom_kills(box)}
    finally:
        if box:
            sandbox.remove(box)
        rec["boxes_left"] = sandbox.boxes_left(tag["prefix"])
        write_record(out_dir, rec)
    return rec


# ---------------------------------------------------------------- 入口

def check_draft(cfg, fake, allow_draft):
    """本物の agy の走りで、承認の前の案の値（settings_lock が draft）を使うなら止める（--allow-draft-settings を除く）。"""
    lock = settings_lock(cfg)
    if not fake and lock["status"] != "approved" and not allow_draft:
        raise RuntimeError(f"比較条件の値が承認の前の案（settings_lock: {lock['status']}）。有料の承認の後に approved に"
                           "するか、--allow-draft-settings を付ける")
    return lock


def cmd_run(args):
    cfg = load_config(allow_file=args.allow_file)
    if args.fake_oracle and not args.fake:
        raise RuntimeError("--fake-oracle は偽物の走り（--fake）の確認だけで使う")
    if args.oracle_as_agent and not args.fake_oracle:
        raise RuntimeError("--oracle-as-agent は --fake-oracle と一緒に使う")
    if args.fake_second_fail and not args.fake:
        raise RuntimeError("--fake-second-fail は偽物の走り（--fake）の確認だけで使う")
    check_draft(cfg, args.fake, args.allow_draft_settings)
    token = None if args.fake else Path(args.token or cfg["agent"]["token"])
    if token is not None and not token.is_file():
        raise RuntimeError(f"認証のトークンが無い: {token}")
    rec = run_task(cfg, args.task, args.out, cond=args.cond, max_steps=args.max_steps, fake=args.fake,
                   fake_oracle=args.fake_oracle, token_file=token, oracle_as_agent=args.oracle_as_agent,
                   ledger_dir=args.ledger_dir, fake_second_fail=ms_ledger.parse_steps(args.fake_second_fail) or (),
                   wait_5h=args.wait_5h)
    for s in rec["steps_run"]:
        u, ev = s.get("unit") or {}, s.get("eval") or {}
        print(f"step {s['k']} {s['name']} reward={ev.get('reward')} score={ev.get('score')} decision={u.get('decision')} "
              f"stop={u.get('stop')}/{u.get('stop_rule')} rounds={u.get('rounds')} verdicts={u.get('verdicts')} "
              f"valid={s.get('valid')} tokens={s.get('tokens')} used_pt={s.get('used_pt')} v_peak={ev.get('peak_mib')} "
              f"oom={ev.get('oom_kills')}")
    print(f"cond={rec['cond']} user={rec['user']} stopped={rec.get('stopped')} boxes_left={rec['boxes_left']} "
          f"run_tokens={rec.get('run_tokens')} by_role={rec.get('tokens_by_role')} run_seconds={rec.get('run_seconds')} "
          f"memory={rec.get('memory')} settings={rec['settings_lock']['status']}")
    return 0


def cmd_grade(args):
    """成果物の tar を、段の公式の採点（tests/Dockerfile のイメージの新しいコンテナ）に通す（利用枠 0）。押し返しの前の
    記録（s<k>_firstpass_art.tar）や、組み合わせの採点（S3b 設計案 §6 の 5）に使う。"""
    cfg = load_config(allow_file=args.allow_file)
    require_dev(cfg, args.task)
    t = read_task(cfg, args.task)
    step = t["steps"][args.step - 1]
    out_dir = Path(args.out)
    if out_dir.exists():
        raise RuntimeError(f"置き場がすでにある: {out_dir}")
    out_dir.mkdir(parents=True)
    tag = {"task": args.task, "prefix": f"msg-{re.sub(r'[^a-z0-9]', '-', args.task)[:24]}-{os.getpid()}"}
    dest = Path(tempfile.mkdtemp(prefix="ms_grade_", dir=out_dir))
    try:
        n = safe_extract(Path(args.tar).read_bytes(), dest)
        ev = verify(t, step, args.step, dest, tag, out_dir, int(cfg["ms"]["mem_cap_mb"]))
    finally:
        shutil.rmtree(dest, ignore_errors=True)
    ev.update(tar=str(args.tar), members=n, tar_sha256=hashlib.sha256(Path(args.tar).read_bytes()).hexdigest(),
              boxes_left=sandbox.boxes_left(tag["prefix"]))
    (out_dir / "grade.json").write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"step {args.step} reward={ev.get('reward')} score={ev.get('score')} rc={ev.get('rc')} "
          f"boxes_left={ev['boxes_left']}")
    return 0


def main(argv=None):
    signal.signal(signal.SIGTERM, on_term)
    ap = argparse.ArgumentParser(description="Multi-step SWE の実行口（Step B-1）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="1 つの課題を段の順に回す")
    r.add_argument("--task", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--cond", default="H0_continue",
                   help="比較条件（config/ms_run.json の conditions。既定は S3a のベースライン）")
    r.add_argument("--max-steps", type=int, default=None)
    r.add_argument("--fake", action="store_true", help="偽物の agy（利用枠 0）")
    r.add_argument("--fake-oracle", action="store_true", help="段の 1 回目の偽物のターンの後に段の公式の solve.sh を当てる")
    r.add_argument("--oracle-as-agent", action="store_true",
                   help="--fake-oracle の solve.sh を実装役の uid で走らせる（非 root で段をこなせるかの測り）")
    r.add_argument("--token", default=None)
    r.add_argument("--ledger-dir", default=None, help="段ごとに固めた上流の台帳の置き場（H 条件で要る。harness/ms_ledger.py）")
    r.add_argument("--fake-second-fail", default=None, help="偽物の検証役が必ず落ちる検査を書く段（例 2,5）")
    r.add_argument("--wait-5h", type=float, default=None, help="5 時間の枠の残りがこれより小さければ reset まで待つ（既定 0.10）")
    r.add_argument("--allow-file", default=None, help="公開のリポジトリの外の、走らせてよい課題の設定（S3c）")
    r.add_argument("--allow-draft-settings", action="store_true", help="承認の前の案の比較条件の値で本物の走りを許す")
    g = sub.add_parser("grade", help="成果物の tar を段の公式の採点に通す（利用枠 0）")
    g.add_argument("--task", required=True)
    g.add_argument("--step", type=int, required=True)
    g.add_argument("--tar", required=True)
    g.add_argument("--out", required=True)
    g.add_argument("--allow-file", default=None)
    args = ap.parse_args(argv)
    return cmd_run(args) if args.cmd == "run" else cmd_grade(args)


if __name__ == "__main__":
    sys.exit(exitcode.normalized(main))
