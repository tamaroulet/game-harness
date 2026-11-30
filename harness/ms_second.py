"""第 2 関門（設計 §4-2・S3b 設計案 §3）：検証役が上流の台帳から作り、第 1 関門を初めて通った時点で固める検査。

制御核（core.run_unit）の差し替え口 prepare(ledger, checks) を持つ SecondGate と、固めた検査を走らせる verify_second
（harness/ms_adapter.py の kind "second"）。

決まり：
- 検証役は実装役から独立させる：第 1 関門を初めて通った時点の実装役のコンテナの写し（docker commit）を別のコンテナで
  起こし、HOME（agy の会話の置き場）と /tmp を消してから agy を入れ直し、新しい会話で 1 回だけ動かす（単位に 1 回。押し返しの
  周回では固めた検査を当て直すだけ）。写しのイメージは秘密（認証のトークン）を含むので、使った後に消す
- 検証役の入力は、台帳（JSON）・単位の頭の写し（読むだけ）・第 1 関門を通った作業場・この段で変わったファイルの一覧。
  実装役の会話は渡さない
- 受け入れの規則（トークン 0。正解を使わない）：根拠の要件が台帳にあり、引用がその要件の区切りの原文に文字どおり含まれる・
  kind が contract・invariant・static・命令と検査のファイルが禁止のパス（/tests・/solution など）を使わない・1 本の時間が
  check_timeout_s 以内・2 回走らせて同じ結果・計 round_timeout_s 以内・max_checks 本まで。通らなかった検査は記録だけにする
- 検査は /app の写し（$APP_ROOT。実装役の uid・プロキシの環境を外す）で走らせ、$HEAD_ROOT（単位の頭の写し）と $CHECKS_DIR を
  走らせるときだけ置き、走らせた後に消す。実装役の後に残るプロセスは先に止める
- 落ちの文は、検査が出す反例の行（COUNTEREXAMPLE:）を、要件の id と引用を添えて機械的に並べる（憲章 §5）
- --fake では、偽物の agy のターンを走らせた後に、決まった検査（作業場が空でない・頭の写しがある、fail の段では必ず落ちる
  検査）を書く（配線の確認。検査の質は測らない）
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import sandbox  # noqa: E402

KIND = "second"
CHECKS_FILE = "checks.json"
VDIR = "/verifier"
ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")
NO_PROXY = ["env", "-u", "HTTPS_PROXY", "-u", "HTTP_PROXY", "-u", "https_proxy", "-u", "http_proxy",
            "-u", "NO_PROXY", "-u", "no_proxy"]
CE = "COUNTEREXAMPLE:"


def norm(text):
    return " ".join(str(text).split())


def forbidden_re(paths):
    alts = "|".join(re.escape(p.strip("/")) for p in paths)
    return re.compile(r"(?<![\w.~-])/(?:" + alts + r")(?=/|\b)")


def span_texts(doc, rid):
    """要件 rid が引く区切りの原文（台帳の spans と、持ち越しの要件の span_texts）。"""
    texts = dict(doc.get("span_texts") or {})
    texts.update({s["id"]: s["text"] for s in doc.get("spans", [])})
    req = next((r for r in doc["requirements"] if r["id"] == rid), None)
    if req is None:
        return None
    return [texts[s] for s in req["spans"] if s in texts] + ([req["text"]] if req.get("added") else [])


def admit_static(spec, doc, cfg2, files):
    """受け入れの規則のうち、走らせずに照らせるもの。(受け入れた検査, 断った検査 [{id, why}])。files は {名: 中身}。"""
    ok, bad = [], []
    forb = forbidden_re(cfg2["forbidden"])
    items = spec.get("checks") if isinstance(spec, dict) else None
    if spec is not None and not isinstance(items, list):
        return [], [{"id": "-", "why": "checks.json has no checks list"}]
    for n, c in enumerate(items or [], 1):
        cid = c.get("id") if isinstance(c, dict) else None
        why = None
        if not isinstance(cid, str) or not ID_RE.match(cid):
            why = "bad id"
        elif cid in {x["id"] for x in ok}:
            why = "duplicate id"
        elif c.get("kind") not in cfg2["kinds"]:
            why = f"kind {c.get('kind')!r} is not one of {cfg2['kinds']}"
        elif not isinstance(c.get("cmd"), list) or not c["cmd"] or not all(isinstance(x, str) for x in c["cmd"]):
            why = "cmd is not a list of strings"
        else:
            texts = span_texts(doc, c.get("requirement"))
            q = norm(c.get("quote") or "")
            if texts is None:
                why = f"unknown requirement {c.get('requirement')!r}"
            elif len(q) < 8 or not any(q in norm(t) for t in texts):
                why = "quote is not found in the cited spans of the requirement"
            elif forb.search(" ".join(c["cmd"])):
                why = "cmd uses a forbidden path"
            elif not isinstance(c.get("timeout_s", 1), (int, float)) or c.get("timeout_s", 1) <= 0:
                why = "bad timeout_s"
        if why:
            bad.append({"id": cid if isinstance(cid, str) else f"#{n}", "why": why})
            continue
        ok.append({"id": cid, "requirement": c["requirement"], "quote": norm(c["quote"])[:300], "kind": c["kind"],
                   "cmd": list(c["cmd"]), "timeout_s": min(float(c.get("timeout_s") or cfg2["check_timeout_s"]),
                                                           float(cfg2["check_timeout_s"]))})
    for c in list(ok):
        used = [b for name, b in files.items() if any(Path(t).name == Path(name).name for t in c["cmd"])]
        if any(forb.search(b) for b in used):
            ok.remove(c)
            bad.append({"id": c["id"], "why": "a check file uses a forbidden path"})
    if len(ok) > int(cfg2["max_checks"]):
        bad += [{"id": c["id"], "why": f"over the limit of {cfg2['max_checks']} checks"} for c in ok[cfg2["max_checks"]:]]
        ok = ok[:cfg2["max_checks"]]
    return ok, bad


def admit_dynamic(ok, runs, round_s):
    """2 回の走りの結果で、決定性と時間を照らす。runs は [ {id: 結果} , {id: 結果} ]。(受け入れ, 断り)。"""
    keep, bad = [], []
    for c in ok:
        a, b = runs[0].get(c["id"]), runs[1].get(c["id"])
        if a is None or b is None:
            bad.append({"id": c["id"], "why": "not run"})
        elif a["timed_out"] or b["timed_out"]:
            bad.append({"id": c["id"], "why": f"timed out ({c['timeout_s']} s)"})
        elif a["status"] != b["status"] or a["lines"] != b["lines"]:
            bad.append({"id": c["id"], "why": "two runs gave different results"})
        else:
            keep.append(dict(c, seconds=max(a["seconds"], b["seconds"]), first_status=a["status"]))
    while sum(c["seconds"] for c in keep) > round_s:
        slow = max(keep, key=lambda c: c["seconds"])
        keep.remove(slow)
        bad.append({"id": slow["id"], "why": f"dropped: all checks together exceed {round_s} s"})
    return keep, bad


def resolve_cmd(cmd, names, cdir):
    """命令の語のうち検査のファイル（names は $CHECKS_DIR の下の相対の名）を cdir の下の絶対のパスにする。ひな形の例
    ["python3", "c1.py"] は、作業のディレクトリ（$APP_ROOT の写し）で走らせると c1.py が見つからない（S3b 段 2a の実測）。"""
    return [f"{cdir}/{t.removeprefix('./')}" if t.removeprefix("./") in names else t for t in cmd]


def tree_names(root):
    return {str(p.relative_to(root)).replace("\\", "/") for p in Path(root).rglob("*") if p.is_file()}


def result_lines(out):
    """検査の出力 → 反例の行（無ければ終わりの 3 行）。"""
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    ce = [ln for ln in lines if ln.startswith(CE)]
    return (ce or lines[-3:])[:core.FEEDBACK_ITEMS]


# ---------------------------------------------------------------- 走らせる（コンテナの中の写し）

def _root(box, script, timeout=600, input_bytes=None):
    p = subprocess.run(["docker", "exec", "-i", "--user", "0:0", box, "bash", "-c", script], input=input_bytes,
                       capture_output=True, timeout=timeout)
    return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")


def prepare_area(box, sbx, area, app_src, head, checks):
    """area に app（app_src の写し。実装役の uid の持ち物）・head（読むだけ）・checks（読むだけ）を置く。
    head と checks は ("host", パス)・("box", パス)・None。host の head は tar のファイル、checks はディレクトリ。"""
    uid = int(sbx["uid"])
    code, out = _root(box, f"rm -rf {area} && mkdir -p {area}/checks {area}/head && cp -a {app_src} {area}/app && "
                           f"chown -R {uid}:{uid} {area}/app && chmod 755 {area}")
    if code != 0:
        raise RuntimeError(f"検査の置き場を作れない (rc={code}): {out[-300:]}")
    for what, src, dst in (("head", head, f"{area}/head"), ("checks", checks, f"{area}/checks")):
        if src is None:
            continue
        kind, path = src
        if kind == "box":
            code, out = _root(box, f"cp -a {path}/. {dst}/")
        elif what == "head":
            code, out = _root(box, f"tar -C {dst} -xf -", timeout=900, input_bytes=Path(path).read_bytes())
        else:
            code, out = sandbox.sh(["docker", "cp", f"{path}/.", f"{box}:{dst}/"], timeout=600)
        if code != 0:
            raise RuntimeError(f"検査の置き場に {what} を置けない (rc={code}): {out[-300:]}")
    _root(box, f"chown -R root:root {area}/head {area}/checks && chmod -R a+rX,go-w {area}/head {area}/checks")


def run_specs(box, sbx, area, specs, round_s, checks_sub=None, names=None):
    """固めた検査を area の写しで走らせる。{id: {status, rc, seconds, timed_out, lines, raw}}。checks_sub は
    {id: checks の下の階層}（積んだ検査が段ごとの置き場を持つとき）。names は {階層: 検査のファイルの相対の名の集合}。"""
    uid, out, t_round = int(sbx["uid"]), {}, time.time()
    for c in specs:
        sub = (checks_sub or {}).get(c["id"], "")
        cdir = f"{area}/checks" + (f"/{sub}" if sub else "")
        env = {"APP_ROOT": f"{area}/app", "HEAD_ROOT": f"{area}/head", "CHECKS_DIR": cdir,
               "HOME": sbx["home"], "PYTHONDONTWRITEBYTECODE": "1"}
        cmd = ["docker", "exec", "-i", "--user", f"{uid}:{uid}"] + sandbox.env_args(env) + ["-w", f"{area}/app", box]
        cmd += NO_PROXY + ["timeout", "-k", "5", str(int(c["timeout_s"]))] + resolve_cmd(c["cmd"], (names or {}).get(sub, ()), cdir)
        t0, timed_out = time.time(), False
        if time.time() - t_round > round_s:
            out[c["id"]] = {"status": core.FAIL, "rc": None, "seconds": 0.0, "timed_out": False, "raw": "",
                            "lines": [f"not run: the {round_s} s budget of this round was used up by earlier checks"]}
            continue
        try:
            p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=c["timeout_s"] + 30)
            rc, text = p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            rc, text = 124, ""
        timed_out = rc in (124, 137)
        out[c["id"]] = {"status": core.PASS if rc == 0 else core.FAIL, "rc": rc, "seconds": round(time.time() - t0, 2),
                        "timed_out": timed_out, "lines": [f"timed out after {int(c['timeout_s'])} s"] if timed_out
                        else ([] if rc == 0 else result_lines(text)), "raw": text[-2000:]}
    return out


def load_specs(check_dir, cache):
    if check_dir not in cache:
        cache[check_dir] = {c["id"]: c for c in json.loads((Path(check_dir) / "admitted.json").read_text(
            encoding="utf-8"))["checks"]}
    return cache[check_dir]


def verify_second(adapter, checks):
    """kind "second" の検査（その単位で固めた検査と、積んだ検査）を 1 つの写しの置き場でまとめて走らせる。"""
    if not checks:
        return []
    cache, specs, subs, names = {}, [], {}, {}
    area = f"/tmp/harness-sg-{uuid.uuid4().hex[:12]}"
    try:
        sandbox.stop_user(adapter.box, adapter.sbx)
        dirs = sorted({c.target[0] for c in checks})
        with tempfile.TemporaryDirectory(prefix="ms_sg_checks_") as tmp:
            for n, d in enumerate(dirs):   # 検査の置き場は木ごと写す（受け入れの走りの cp -a と同じ）
                dest = Path(tmp) / f"u{n}"
                shutil.copytree(d, dest, ignore=shutil.ignore_patterns("stream_t*"))
                names[f"u{n}"] = tree_names(dest)
            for c in checks:
                spec = dict(load_specs(c.target[0], cache)[c.target[1]])
                spec["id"] = c.id
                specs.append(spec)
                subs[c.id] = f"u{dirs.index(c.target[0])}"
            head = ("host", str(adapter.head_tar)) if getattr(adapter, "head_tar", None) else None
            prepare_area(adapter.box, adapter.sbx, area, "/app", head, ("host", tmp))
        res = run_specs(adapter.box, adapter.sbx, area, specs, adapter.second_round_s, subs, names)
    except (RuntimeError, OSError, KeyError, ValueError, subprocess.TimeoutExpired) as e:
        return [core.CheckResult(c.id, status=core.INFRA, summary=f"second gate: {str(e)[:250]}") for c in checks]
    finally:
        _root(adapter.box, f"rm -rf {area}", timeout=300)
        sandbox.stop_user(adapter.box, adapter.sbx)
    out = []
    for c, spec in zip(checks, specs):
        r, item = res[c.id], c.target[2] if len(c.target) > 2 else c.id
        head = f"{item}: requirement {spec['requirement']} \"{spec['quote'][:120]}\""
        if r["status"] == core.PASS:
            out.append(core.CheckResult(c.id, status=core.PASS, passed=[item], summary=f"{spec['kind']} check passed",
                                        seconds=r["seconds"], raw=r["raw"]))
        else:
            out.append(core.CheckResult(c.id, status=core.FAIL, failed=[item], seconds=r["seconds"], raw=r["raw"],
                                        errors=[f"{head}: {ln}" for ln in r["lines"]] or [f"{head}: rc={r['rc']}"],
                                        summary=f"{spec['kind']} check failed (rc={r['rc']})"))
    return out


# ---------------------------------------------------------------- 検証役（単位に 1 回）

def verifier_view(doc, max_chars):
    """検証役に渡す台帳（JSON）。要件は全部（持ち越しも）、区切りの原文は今の段の区切りを先に、持ち越しの区切りは新しい段の
    ものから max_chars まで（ooxml の 10 段目の台帳は全部で 1.2 MB あり、全部を読ませると入力が膨らむ）。持ち越しの要件は
    短くする。受け入れの規則は
    全部の原文で照らす（ここで外した原文を引く検査も、引用が台帳にあれば受け入れる）。"""
    keep = ("id", "unit", "text", "spans", "verify", "scope", "expected", "observable", "exceptions", "carried", "since")
    reqs = []
    for r in doc["requirements"]:
        if r.get("unit") == doc["unit"]:
            reqs.append({k: r.get(k) for k in keep if r.get(k) not in (None, "", [])})
        else:   # 持ち越しの要件は短く（id・段・検証の種類・文の頭 160 字・区切り）
            reqs.append({"id": r["id"], "unit": r.get("unit"), "verify": r.get("verify"),
                         "text": " ".join(str(r.get("text", "")).split())[:160], "spans": r.get("spans", [])})
    texts, used, cut = {}, 0, 0
    order = [(x["id"], x["text"]) for x in doc.get("spans", [])]
    old = doc.get("span_texts") or {}
    order += sorted(old.items(), key=lambda kv: kv[0], reverse=True)
    for sid, text in order:
        if used + len(text) > max_chars:
            cut += 1
            continue
        texts[sid] = text
        used += len(text)
    return {"unit": doc["unit"], "requirements": reqs, "interfaces": doc.get("interfaces", []), "span_texts": texts,
            "span_texts_left_out": cut}


def fake_checks(doc, fail):
    """偽物の検証役が書く決まった検査（配線の確認）。引用は今の段の最初の要件の区切りの頭の 40 字。"""
    rid, quote = None, None
    for r in doc["requirements"]:
        texts = span_texts(doc, r["id"]) or []
        if r.get("unit") == doc["unit"] and texts and len(norm(texts[0])) >= 8:
            rid, quote = r["id"], norm(texts[0])[:40]
            break
    if rid is None:
        return {"checks": []}
    out = [{"id": "F1", "requirement": rid, "quote": quote, "kind": "static", "timeout_s": 20,
            "cmd": ["sh", "-c", "test -n \"$(ls -A \"$APP_ROOT\")\""]},
           {"id": "F2", "requirement": rid, "quote": quote, "kind": "invariant", "timeout_s": 20,
            "cmd": ["sh", "-c", "test -d \"$HEAD_ROOT\" && test -r \"$CHECKS_DIR/checks.json\""]}]
    if fail:
        out.append({"id": "F3", "requirement": rid, "quote": quote, "kind": "contract", "timeout_s": 20,
                    "cmd": ["sh", "-c", f"echo '{CE} input=fake; expected=pass; actual=fail'; exit 1"]})
    return {"checks": out}


class SecondGate:
    """制御核の第 2 関門の差し替え口。ms_run（と ms_replay）が段の前に set_unit で台帳と段を渡す。"""

    def __init__(self, cfg, box, adapter, out_dir, *, net, limits, token_file=None, fake=False, fake_fail=(), label="",
                 prefix="ms", reuse=None):
        self.cfg, self.box, self.adapter, self.out_dir = cfg, box, adapter, Path(out_dir)
        self.net, self.limits, self.token_file, self.fake, self.reuse = net, limits, token_file, fake, reuse
        self.fake_fail, self.label, self.prefix = set(fake_fail), label, prefix
        self.c2 = cfg["ms"]["second"]
        self.unit, self.records, self.log = None, [], []
        adapter.second_round_s = int(self.c2["round_timeout_s"])

    def set_unit(self, k, step, doc):
        self.unit = {"k": k, "name": step["name"], "doc": doc}

    def _template(self):
        import ms_run
        return (ms_run.ROOT / self.c2["prompt"]).read_text(encoding="utf-8")

    def prompt(self, doc, changes):
        import ms_ledger
        text = self._template().replace("{ledger_path}", f"{VDIR}/ledger.json").replace("{out_dir}", f"{VDIR}/out")
        view = ms_ledger.render(doc, [], int(self.cfg["ms"]["ledger"].get("render_carried_max", 60)))
        changed = ", ".join((changes or {}).get("added", []) + (changes or {}).get("modified", [])) or "(unknown)"
        return (f"{text}\n\n## The ledger of this step\n\n{view}\n\n## Files changed in this step\n\n{changed}\n"
                f"\nThe ledger with the requirements and the source text of their spans is in `{VDIR}/ledger.json`. "
                "It can be large: search it (for example with grep or a short script) instead of printing it whole.")

    def prepare(self, ledger, checks):
        """第 1 関門を初めて通った時点で 1 回だけ呼ばれる。受け入れた検査を core.Check の並びで返す（固めるのは制御核）。"""
        import agy_port
        import model_pin
        u, t0 = self.unit, time.time()
        k, doc = u["k"], u["doc"]
        tag = f"{self.prefix}-sg{k}-{uuid.uuid4().hex[:6]}"
        image = f"ms-sg-tmp-{tag}".lower() + ":t"
        host = self.out_dir / f"sg_s{k}"
        host.mkdir(parents=True, exist_ok=True)
        entry = {"k": k, "unit": u["name"], "image_removed": None}
        vbox, keep = None, []
        try:
            sandbox.stop_user(self.box, self.adapter.sbx)
            changes = self.adapter.changes()
            sandbox.must(["docker", "commit", "--pause=true", self.box, image], "verifier commit", timeout=1800)
            vbox = sandbox.start(self.net, self.adapter.sbx, image, f"{tag}-v", extra=self.limits)
            sbx = self.adapter.sbx
            sandbox.must_root(vbox, f"rm -rf {sbx['home']} && mkdir -p {sbx['home']} && chown {sbx['uid']}:{sbx['uid']} "
                                    f"{sbx['home']} && find /tmp -mindepth 1 -delete; mkdir -p {VDIR}/out {VDIR}/head && "
                                    f"chown {sbx['uid']}:{sbx['uid']} {VDIR}/out", "verifier home")
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
                json.dump(verifier_view(doc, int(self.c2.get("ledger_view_max_chars", 150000))), f, ensure_ascii=False)
            sandbox.copy_in(vbox, f.name, f"{VDIR}/ledger.json", "ledger copy")
            Path(f.name).unlink()
            if getattr(self.adapter, "head_tar", None):
                code, out = _root(vbox, f"tar -C {VDIR}/head -xf -", timeout=900,
                                  input_bytes=Path(self.adapter.head_tar).read_bytes())
            _root(vbox, f"chmod -R a+rX {VDIR}/ledger.json {VDIR}/head")
            saved = Path(self.reuse) / f"sg_s{k}" if self.reuse else None
            if saved is not None and (saved / CHECKS_FILE).is_file():   # 前の走りの検証役の出力を使い直す（ターン無し）
                sandbox.must(["docker", "cp", f"{saved}/.", f"{vbox}:{VDIR}/out/"], "reuse copy")
                _root(vbox, f"rm -f {VDIR}/out/stream_t* {VDIR}/out/admitted.json")
                entry["reused"] = str(saved)
            else:
                port = agy_port.AgyPort(self.cfg, vbox, lambda n: host / f"stream_t{n}.jsonl", label=f"verifier s{k}",
                                        fake=self.fake)
                port.install(self.token_file)
                turn = port.start(self.prompt(doc, changes), int(self.c2["verifier_timeout_s"]))
                self.records += port.records
                entry["turn"] = {"ok": turn.ok, "seconds": turn.seconds, "usage": turn.usage, "note": turn.note}
                if port.records[-1].get("model_error"):
                    raise model_pin.ModelPinError(port.records[-1]["model_error"])
                if self.fake:
                    spec = fake_checks(doc, k in self.fake_fail)
                    _root(vbox, f"cat > {VDIR}/out/{CHECKS_FILE}", input_bytes=json.dumps(spec).encode("utf-8"))
            code, out = sandbox.sh(["docker", "cp", f"{vbox}:{VDIR}/out/.", str(host)], timeout=600)
            files, spec = {}, None
            for p in sorted(host.rglob("*")):
                if p.is_file() and not p.name.startswith(("stream_t", "admitted")):
                    files[str(p.relative_to(host)).replace("\\", "/")] = p.read_text(encoding="utf-8", errors="replace")
            try:
                spec = json.loads(files.get(CHECKS_FILE) or "null")
            except ValueError:
                spec = None
            ok, bad = admit_static(spec, doc, self.c2, {n: b for n, b in files.items() if n != CHECKS_FILE})
            runs, names = [], {"": {n for n in files if n != CHECKS_FILE}}
            for n in range(2 if ok else 0):
                area = f"/tmp/harness-adm-{n}"
                prepare_area(vbox, sbx, area, "/app", ("box", f"{VDIR}/head"), ("box", f"{VDIR}/out"))
                runs.append(run_specs(vbox, sbx, area, ok, 10 ** 6, names=names))
                _root(vbox, f"rm -rf {area}")
            keep, bad2 = admit_dynamic(ok, runs, float(self.c2["round_timeout_s"])) if ok else ([], [])
            entry.update(proposed=len((spec or {}).get("checks") or []) if isinstance(spec, dict) else 0,
                         admitted=[{"id": c["id"], "kind": c["kind"], "requirement": c["requirement"],
                                    "first_status": c["first_status"], "seconds": c["seconds"]} for c in keep],
                         rejected=bad + bad2, spec_valid=isinstance(spec, dict))
            (host / "admitted.json").write_text(json.dumps({"unit": u["name"], "checks": keep}, ensure_ascii=False, indent=1),
                                                encoding="utf-8")
        except subprocess.TimeoutExpired as e:
            entry["error"] = f"timeout: {e}"[:300]
            keep = []
        finally:
            if vbox:
                sandbox.remove(vbox)
            code, _ = sandbox.sh(["docker", "rmi", "-f", image], timeout=600)
            entry["image_removed"] = code == 0
            entry["seconds"] = round(time.time() - t0, 1)
            self.log.append(entry)
        out = []
        for c in keep:
            cid = f"sg{k}_{c['id']}"
            out.append(core.Check(cid, KIND, [str(host), c["id"], cid], True))
            for req in ledger.requirements:
                if req.id == c["requirement"] and cid not in req.checks:
                    req.checks.append(cid)
        return out
