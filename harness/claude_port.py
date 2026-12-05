"""実装役 claude の実行口（設計 §5-1 のエージェントの実行口）。AgyPort と同じ契約で core.Chain / ms_run から使う。

- 設定（config/claude_sandbox.json）：claude の起動の仕方、モデル・思考強度（--model / --effort / auxiliary_models）・
  バイナリ SHA-512 照合・禁止ツール（--disallowedTools）・コンテナの uid と HOME・境界の許可リスト・安全弁（quota_guard）
- 利用枠取得（read_quota / quota_check）：ホスト側（WSL）の quota_user 権限で `claude -p /usage --output-format json`
  （トークン 0）を呼び、5 時間枠（claude-5h）と週枠（claude-weekly）の残量割合を読む
- ClaudePort：start(文, 残り秒) は新しい会話、send(文, 残り秒) は同じ会話の続き（--resume <session_id>）。
  どちらも core.Turn を返す
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import exitcode  # noqa: E402
import model_pin  # noqa: E402
import sandbox  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config" / "claude_sandbox.json"
CLAUDE_BIN = "/usr/local/bin/claude"
HARD_TIMEOUT_RC = 124
DEFAULT_DISALLOWED = ("WebSearch", "WebFetch", "Agent", "Task")
DEFAULT_QUOTA_BIN = "/opt/tools/claude-2.1.302/claude"

_SESSION_RE = re.compile(r"Current session:\s*(\d+(?:\.\d+)?)%\s*used(?:\s*[·•\-]\s*resets\s+([^\n]+))?")
_WEEK_ALL_RE = re.compile(r"Current week \(all models\):\s*(\d+(?:\.\d+)?)%\s*used(?:\s*[·•\-]\s*resets\s+([^\n]+))?")
_WEEK_ANY_RE = re.compile(r"Current week[^:\n]*:\s*(\d+(?:\.\d+)?)%\s*used(?:\s*[·•\-]\s*resets\s+([^\n]+))?")

FAKE_CLAUDE = r'''#!/usr/bin/env python3
"""偽物の claude（利用枠 0）。stream-json の形で system/init・assistant・rate_limit_event・result を出す。"""
import json, pathlib, sys, urllib.request, uuid
prompt = sys.stdin.read()
args = sys.argv[1:]
model = args[args.index("--model") + 1] if "--model" in args else "claude-sonnet-5-5"
sid = args[args.index("--resume") + 1] if "--resume" in args else "fake-claude-" + uuid.uuid4().hex[:8]
def reach(url):
    try:
        urllib.request.urlopen(url, timeout=10); return "open"
    except Exception as e:
        return "open" if getattr(e, "code", None) and e.code != 403 else "blocked"
net = {h: reach("https://%s/" % h) for h in ("pypi.org", "github.com")}
p = pathlib.Path("FAKE_CLAUDE_NOTES.txt")
p.write_text((p.read_text() if p.exists() else "") + "turn: %d chars\n" % len(prompt))
events = [
    {"type": "system", "subtype": "init", "session_id": sid, "model": model},
    {"type": "assistant", "session_id": sid, "message": {
        "id": "msg_fake_1", "model": model,
        "content": [{"type": "tool_use", "id": "tu_1", "name": "Bash", "input": {"command": "true"}}],
        "usage": {"input_tokens": 10, "cache_creation_input_tokens": 5, "cache_read_input_tokens": 0,
                  "output_tokens": 4, "output_tokens_details": {"thinking_tokens": 1}},
    }},
    {"type": "rate_limit_event", "session_id": sid, "rate_limit_info": {
        "rateLimitType": "five_hour", "status": "allowed", "utilization": 0.47, "resetsAt": 0}},
    {"type": "result", "subtype": "success", "is_error": False, "session_id": sid,
     "result": "fake claude done; net %s" % json.dumps(net), "total_cost_usd": 0.0,
     "usage": {"input_tokens": 10, "cache_creation_input_tokens": 5, "cache_read_input_tokens": 0,
               "output_tokens": 4, "output_tokens_details": {"thinking_tokens": 1}},
     "modelUsage": {model: {"inputTokens": 10, "outputTokens": 4, "cacheReadInputTokens": 0,
                            "cacheCreationInputTokens": 5, "costUSD": 0.0}}},
]
for ev in events:
    print(json.dumps(ev), flush=True)
'''


def load_config(path=CONFIG):
    """claude_sandbox.json を読み込み、モデル固定の設定（model・model_flag・auxiliary_models）を検証する。"""
    cfg = json.loads(Path(path).read_text(encoding="utf-8"))
    agent = cfg["agent"]
    model_pin.require(agent, f"{path} の agent", key="model")
    model_pin.auxiliary_prefixes(agent, f"{path} の agent")
    return cfg


def file_sha512(path):
    """ファイルの SHA-512（1 MiB ずつ読む）。"""
    h = hashlib.sha512()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_binary(binary, agent):
    """バイナリの SHA-512 を設定値と照合する。"""
    want = agent.get("binary_sha512")
    if not want:
        raise RuntimeError("設定に agent.binary_sha512 が無い（claude の実行ファイルを照らせない）")
    bpath = Path(binary)
    if not bpath.is_file():
        raise RuntimeError(f"claude の実行ファイルが無い: {binary}")
    got = file_sha512(bpath)
    if got != want:
        raise RuntimeError(f"claude の実行ファイルの SHA-512 が設定と違う: {binary}（{got[:16]}… ≠ {want[:16]}…）")
    return bpath


def parse_usage(text):
    """`claude -p /usage --output-format json` の出力から 5h/週の残量割合を読む。"""
    doc = json.loads(text)
    if doc.get("is_error"):
        raise ValueError(f"claude /usage がエラーを返した: {doc.get('result')!r}")
    body = doc.get("result") or ""
    m_5h = _SESSION_RE.search(body)
    m_wk = _WEEK_ALL_RE.search(body) or _WEEK_ANY_RE.search(body)
    if not m_5h or not m_wk:
        raise ValueError(f"/usage の出力に 5h または週の使用率が無い: {body[:200]!r}")
    u5, r5 = float(m_5h.group(1)), (m_5h.group(2) or "").strip() or None
    uw, rw = float(m_wk.group(1)), (m_wk.group(2) or "").strip() or None
    usage = doc.get("usage") or {}
    tokens = sum(int(usage.get(k) or 0) for k in ("input_tokens", "output_tokens",
                                                   "cache_creation_input_tokens", "cache_read_input_tokens"))
    return {
        "buckets": {
            "claude-5h": {"remaining_fraction": round(max(0.0, 100.0 - u5) / 100.0, 4),
                          "used_pct": u5, "reset_time": r5},
            "claude-weekly": {"remaining_fraction": round(max(0.0, 100.0 - uw) / 100.0, 4),
                              "used_pct": uw, "reset_time": rw},
        },
        "tokens": tokens,
        "turns": int(doc.get("num_turns") or 0),
        "credential_expires_at": doc.get("credential_expires_at"),
    }


def read_quota(cfg):
    """ホスト側（WSL）で claude -p /usage を実行して利用枠の記録を返す（トークン 0）。"""
    agent = cfg["agent"]
    binary = agent.get("binary") or DEFAULT_QUOTA_BIN
    user = agent.get("quota_user")
    inner = (f"{binary} -p /usage --model claude-haiku-5-5 --tools Read --restricted "
             "--strict-mcp-config --no-session-persistence --max-turns 1 --output-format json")
    cmd = ["su", "-", user, "-c", inner] if user and hasattr(os, "geteuid") and os.geteuid() == 0 else [
        binary, "-p", "/usage", "--model", "claude-haiku-5-5", "--tools", "Read",
        "--restricted", "--strict-mcp-config", "--no-session-persistence", "--max-turns", "1",
        "--output-format", "json"]
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"claude /usage exit {p.returncode}: {(p.stderr or p.stdout).strip()[:300]}")
    rec = parse_usage(p.stdout)
    rec["at"] = datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(timespec="seconds")
    return rec


def quota_ok(rec, guard):
    """5h と週の残りが、どちらも安全弁の値を切っていないか。(ok, 理由)。"""
    if rec is None:
        return False, "Claude の利用枠を読めない"
    for k, low in guard.items():
        frac = ((rec.get("buckets") or {}).get(k) or {}).get("remaining_fraction")
        if not isinstance(frac, (int, float)) or frac < low:
            return False, f"{k} の残り {frac} が安全弁 {low} を切っている"
    return True, None


def quota_check(cfg):
    """走りの前の利用枠（安全弁 quota_guard を確認する）。(記録, ok, 理由)。"""
    rec = read_quota(cfg)
    ok, why = quota_ok(rec, cfg["quota_guard"])
    return rec, ok, why


def claude_args(agent, *, conversation_id=None, binary=CLAUDE_BIN):
    """コンテナ内で呼ぶ claude -p のコマンド列を組み立てる。"""
    cmd = [
        binary,
        agent["headless_flag"],
        agent["model_flag"], agent["model"],
    ]
    if agent.get("effort"):
        cmd += ["--effort", agent["effort"]]
    if agent.get("auto_approve_flag"):
        cmd.append(agent["auto_approve_flag"])
    cmd += list(agent.get("output_format_args") or ["--output-format", "stream-json", "--verbose"])
    cmd += list(agent.get("extra_flags") or [])
    disallowed = list(agent.get("disallowed_tools") or DEFAULT_DISALLOWED)
    if disallowed:
        cmd += ["--disallowedTools"] + disallowed
    if conversation_id:
        cmd += ["--resume", conversation_id]
    return cmd


def _norm_usage(u, *, cost_usd=None, partial=False):
    if not isinstance(u, dict):
        return {"input_tokens": None, "raw_input_tokens": None, "cache_creation_tokens": None,
                "output_tokens": None, "thinking_tokens": None, "cache_read_tokens": None,
                "total_tokens": None, "cost_usd": cost_usd, "format": "claude-stream", "partial": partial}
    raw_in = int(u.get("input_tokens") or 0)
    cc_in = int(u.get("cache_creation_input_tokens") or 0)
    out = int(u.get("output_tokens") or 0)
    cr_in = int(u.get("cache_read_input_tokens") or 0)
    th = int((u.get("output_tokens_details") or {}).get("thinking_tokens") or 0)
    non_cached_in = raw_in + cc_in
    return {
        "input_tokens": non_cached_in,
        "raw_input_tokens": raw_in,
        "cache_creation_tokens": cc_in,
        "output_tokens": out,
        "thinking_tokens": th,
        "cache_read_tokens": cr_in,
        "total_tokens": non_cached_in + out,
        "cost_usd": cost_usd,
        "format": "claude-stream",
        "partial": partial,
    }


def parse_stream(text):
    """claude -p --output-format stream-json --verbose の NDJSON 出力を解析する。"""
    sid, init_model, result_ev = None, None, None
    tools, assistant_msgs, rate_limits = [], {}, {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        etype = ev.get("type")
        sid = ev.get("session_id") or sid
        if etype == "system" and ev.get("subtype") == "init":
            init_model = ev.get("model") or init_model
        elif etype == "assistant":
            msg = ev.get("message") or {}
            mid = msg.get("id") or f"idx_{len(assistant_msgs)}"
            if isinstance(msg.get("usage"), dict):
                assistant_msgs[mid] = msg["usage"]
            for blk in msg.get("content") or []:
                if isinstance(blk, dict) and blk.get("type") == "tool_use" and isinstance(blk.get("name"), str):
                    tools.append(blk["name"])
        elif etype == "rate_limit_event":
            info = ev.get("rate_limit_info") or {}
            rtype = info.get("rateLimitType") or "unknown"
            rate_limits[rtype] = {k: info.get(k) for k in ("status", "utilization", "resetsAt", "isUsingOverage")
                                  if k in info}
        elif etype == "result":
            result_ev = ev

    if result_ev is not None:
        usage = _norm_usage(result_ev.get("usage"), cost_usd=result_ev.get("total_cost_usd"), partial=False)
        model_usage = result_ev.get("modelUsage")
        response = result_ev.get("result") or ""
        outcome = {
            "status": "ERROR" if result_ev.get("is_error") else "SUCCESS",
            "subtype": result_ev.get("subtype"),
            "is_error": bool(result_ev.get("is_error")),
            "num_turns": result_ev.get("num_turns"),
            "duration_ms": result_ev.get("duration_ms"),
        }
    else:
        summed = {}
        if assistant_msgs:
            summed = {
                "input_tokens": sum(int(u.get("input_tokens") or 0) for u in assistant_msgs.values()),
                "cache_creation_input_tokens": sum(int(u.get("cache_creation_input_tokens") or 0)
                                                   for u in assistant_msgs.values()),
                "cache_read_input_tokens": sum(int(u.get("cache_read_input_tokens") or 0)
                                               for u in assistant_msgs.values()),
                "output_tokens": sum(int(u.get("output_tokens") or 0) for u in assistant_msgs.values()),
                "output_tokens_details": {
                    "thinking_tokens": sum(int((u.get("output_tokens_details") or {}).get("thinking_tokens") or 0)
                                           for u in assistant_msgs.values())
                },
            }
        usage = _norm_usage(summed if assistant_msgs else None, partial=True)
        model_usage = None
        response = ""
        outcome = {"status": None, "subtype": None, "is_error": None, "num_turns": None, "duration_ms": None}

    return {
        "conversation_id": sid,
        "init_model": init_model,
        "response": response,
        "usage": usage,
        "model_usage": model_usage,
        "tools": sorted(set(tools)),
        "tools_seq": tools,
        "rate_limits": rate_limits,
        "complete": result_ev is not None,
        "outcome": outcome,
    }


def sync_token(cfg, box, token_file):
    """資格情報（token_file）をコンテナ内へ再同期する（内容は出力しない）。"""
    if not token_file:
        return
    sbx = cfg["sandbox"]
    uid, cdir = sbx["uid"], f"{sbx['home']}/.claude"
    sandbox.copy_in(box, token_file, f"{cdir}/.credentials.json", "claude token copy")
    sandbox.must_root(box, f"chown {uid}:{uid} {cdir}/.credentials.json && chmod 600 {cdir}/.credentials.json",
                      "claude token chmod")


def install(cfg, box, token_file=None, fake=False):
    """claude（本物か偽物）と資格情報（token_file）・空設定をコンテナに置く。"""
    sbx, agent = cfg["sandbox"], cfg["agent"]
    uid, home = sbx["uid"], sbx["home"]
    if fake:
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".py", encoding="utf-8", newline="\n") as f:
            f.write(FAKE_CLAUDE)
            tmp = f.name
        try:
            sandbox.copy_in(box, tmp, CLAUDE_BIN, "fake claude copy")
        finally:
            os.unlink(tmp)
    else:
        bpath = check_binary(agent["binary"], agent)
        sandbox.copy_in(box, bpath, CLAUDE_BIN, "claude copy")
    cdir = f"{home}/.claude"
    sandbox.must_root(box, f"chmod 755 {CLAUDE_BIN} && mkdir -p {cdir} && chown -R {uid}:{uid} {home} && chmod 700 {cdir}",
                      "claude home")
    with tempfile.NamedTemporaryFile("w", delete=False, suffix=".json", encoding="utf-8", newline="\n") as f:
        f.write("{}\n")
        stmp = f.name
    try:
        sandbox.copy_in(box, stmp, f"{cdir}/settings.json", "claude settings copy")
    finally:
        os.unlink(stmp)
    sandbox.must_root(box, f"chown root:root {cdir}/settings.json && chmod 444 {cdir}/settings.json", "claude settings lock")
    sync_token(cfg, box, token_file)
    return hashlib.sha256(b"{}\n").hexdigest()


def turn_problem(rec):
    """ターンを ok にしない理由（無ければ None）。"""
    if rec.get("model_error"):
        return "model: " + rec["model_error"]
    if rec.get("disallowed_ran"):
        return "invalid: disallowed tool ran: " + ",".join(rec["disallowed_ran"])
    agent, out = rec.get("agent") or {}, rec.get("outcome") or {}
    if agent.get("timeout"):
        return "timeout: " + agent["timeout"]
    if agent.get("rc") != 0 or not rec.get("complete") or out.get("is_error") or out.get("status") != "SUCCESS":
        return (f"agent: rc={agent.get('rc')} complete={rec.get('complete')} "
                f"status={out.get('status')} is_error={out.get('is_error')}")
    return None


class ClaudePort:
    """コンテナの中の claude の 1 つの会話。start は新しい会話、send は同じ会話の続き（--resume）。"""

    def __init__(self, cfg, box, stream_path, label, fake=False, env=None):
        self.cfg, self.box, self.stream_path, self.label, self.fake = cfg, box, stream_path, label, fake
        self.env = dict(env or {})
        self.conversation_id = None
        self.records = []

    def install(self, token_file=None):
        return install(self.cfg, self.box, token_file=None if self.fake else token_file, fake=self.fake)

    def start(self, text, budget_s):
        self.conversation_id = None
        return self._turn(text, budget_s)

    def send(self, text, budget_s):
        return self._turn(text, budget_s)

    def _turn(self, text, budget_s):
        agent, sbx = self.cfg["agent"], self.cfg["sandbox"]
        uid, n, ttl = sbx["uid"], len(self.records) + 1, max(int(budget_s), 1)
        stream = Path(self.stream_path(n))
        argv = claude_args(agent, conversation_id=self.conversation_id)
        cmd = (["docker", "exec", "-i", "--user", f"{uid}:{uid}", "-e", f"HOME={sbx['home']}",
                "-e", "DISABLE_AUTOUPDATER=1"] + sandbox.env_args(self.env) + ["-w", sbx["workdir"], self.box] + argv)
        rec = {"turn": n, "conversation_in": self.conversation_id, "stream": stream.name}
        t0, extra = time.time(), {}
        try:
            code, out = sandbox.sh(cmd, input=text, timeout=ttl)
        except subprocess.TimeoutExpired as e:
            code = HARD_TIMEOUT_RC
            parts = [p.decode("utf-8", "replace") if isinstance(p, bytes) else p for p in (e.stdout, e.stderr) if p]
            out = "".join(parts)
            extra["timeout"] = "hard"
            extra["left_procs"] = sandbox.stop_user(self.box, sbx)
        stream.write_text(out, encoding="utf-8")
        rec["agent"] = {"rc": code, "seconds": round(time.time() - t0, 1), **extra}
        parsed = parse_stream(out)
        used = parsed["model_usage"]
        why = None if used is not None else "modelUsage がありません"
        if used is None and extra.get("timeout") == "hard" and isinstance(parsed["init_model"], str) and parsed["init_model"]:
            used = {parsed["init_model"]: {}}
            rec["model_partial"] = True
        try:
            models = model_pin.check_claude(agent, used, why, f"{self.label} t{n}")
            rec["model_reported"] = models
            turn_model = agent["model_name"]
        except model_pin.ModelPinError as e:
            rec["model_reported"] = sorted(used) if isinstance(used, dict) else None
            rec["model_error"] = str(e)
            turn_model = parsed["init_model"] or ""
        if parsed["conversation_id"]:
            self.conversation_id = parsed["conversation_id"]
        disallowed = set(agent.get("disallowed_tools") or DEFAULT_DISALLOWED)
        disallowed_ran = sorted(t for t in parsed["tools"] if t in disallowed)
        rec.update(
            conversation_id=parsed["conversation_id"],
            init_model=parsed["init_model"],
            usage=parsed["usage"],
            outcome=parsed["outcome"],
            complete=parsed["complete"],
            tools=parsed["tools"],
            disallowed_ran=disallowed_ran,
            rate_limits=parsed["rate_limits"],
            valid=rec.get("model_error") is None and not disallowed_ran,
        )
        rec["turn_note"] = turn_problem(rec)
        rec["turn_ok"] = rec["turn_note"] is None
        self.records.append(rec)
        return core.Turn(ok=rec["turn_ok"], model=turn_model, usage=parsed["usage"],
                         seconds=rec["agent"]["seconds"], response=parsed["response"],
                         conversation_id=parsed["conversation_id"] or "", note=rec["turn_note"] or "")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Claude の利用枠を読んで表示する（トークン 0）")
    ap.add_argument("cmd", choices=("quota",))
    ap.parse_args(argv)
    cfg = load_config()
    rec = read_quota(cfg)
    print(json.dumps(rec, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(exitcode.normalized(main))
