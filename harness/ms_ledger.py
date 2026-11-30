"""上流の要件台帳（設計 §4-2 の上流・S3b 設計案 §2）：段の指示書と課題の文書から、段ごとに 1 回作って固める台帳。

    python -m harness.ms_ledger build --task <名前> --out <置き場> [--steps 1-3] [--fake] [--token <パス>] [--wait-5h 0.10]

台帳づくり役を呼ぶ前ごとに ms_run と同じ利用枠の決まり（週の安全弁で止め、5 時間の枠が待ちの線を切れば reset まで待つ）を照らし、
前後の読みを build_summary.json に残す。

公平の境界（設計 §5-1・憲章 §5）：入力は素の A にも見えるものだけ（段の指示書と、指示書が名指しする課題の文書。課題の
イメージの /app と段の workdir の重ねから取る）。公式のテスト・正解・採点の出力・走りの結果・実装役の会話と成果物は入れない。
台帳づくり役のひな形（config/ms_ledger_prompt.md）は課題に依らない英文で、課題の名前・道具の規則の番号を書かない。

作り方（3 段）：
1. 規範の区切りの切り出し（トークン 0）：太字の番号つきの段落（property）・箇条書きの項（bullet）・表の行（row）・規範の語を
   含む段落（paragraph）。区切りの無い見出しの節は節ごと（section）、構造の無い文書は段落ごと。区切りは出どころ・行・SHA-256 を持つ
2. 台帳づくり役（agy・新しい会話・1 回＋直し 1 回まで）が、区切りを検証できる要件（観測・期待・範囲・検証の種類・持ち越し・
   例外・公開の口・改め）に直して ledger_draft.json に書く。--fake では決まった下書きを機械で作る（偽物の agy のターンは走らせる）
3. 網羅の照合（トークン 0）：どの区切りも要件に引かれていること。引かれていない区切りは、そのままの文の要件（verify:
   unspecified。押し返しに使わない）として足し、足した数を記録する
文書の切り出し：見出しの節で前の段の同じ文書と比べ、新しい節と変わった節の区切りだけを今の段の区切りにする（ooxml の 10 段目の
TEST_INTERFACE.md 343.6 KB で、渡すのは新しい節と変わった節の 53 KB）。前の段の台帳の要件は、改め（supersedes）の無い限り
持ち越しの要件として写す（持ち越しを落とさず、入力のトークンを膨らませない）。
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

SCHEMA = "ms-ledger/1"
VERIFY = ("static", "build", "invariant", "contract", "human", "unspecified")
DRAFT_FILE = "ledger_draft.json"
WORKDIR = "/ledger_work"
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
BOLD_NUM = re.compile(r"^\*\*\d+[.)]")
BULLET = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+\S")
FENCE = re.compile(r"^\s*(```|~~~)")
TABLE = re.compile(r"^\s*\|")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
TICK = re.compile(r"`([^`\s]+)`")
TEXT_MAX = 1200          # 要件の文に写す区切りの文の長さの上限


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normative_re(words):
    alts = sorted({w.strip().lower() for w in words if w.strip()}, key=len, reverse=True)
    return re.compile(r"(?<![A-Za-z])(?:" + "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in alts) + r")(?![A-Za-z])",
                      re.I)


# ---------------------------------------------------------------- 区切りの切り出し

def parse_blocks(text):
    """Markdown → 葉の塊の並び {kind, start, end, path, header}（行は 1 からで両端を含む）と、見出しの節の並び
    {path, start, end}。kind は property・bullet・row・paragraph・code。"""
    lines = text.split("\n")
    blocks, sections, path = [], [], []
    cur, fence, blank, header = None, None, False, None

    def close():
        nonlocal cur
        if cur is not None:
            blocks.append(cur)
            cur = None

    def start(kind, i):
        nonlocal cur
        close()
        cur = {"kind": kind, "start": i, "end": i, "path": tuple(t for _, t in path), "header": header}

    for i, line in enumerate(lines, 1):
        if fence is not None:            # 囲みのコードの中は、今の塊に含める（構造として読まない）
            if cur is not None:
                cur["end"] = i
            if line.strip().startswith(fence):
                fence = None
            continue
        m = HEADING.match(line)
        if m:
            close()
            if sections:
                sections[-1]["end"] = i - 1
            level = len(m.group(1))
            path = [p for p in path if p[0] < level] + [(level, m.group(2).strip())]
            sections.append({"path": tuple(t for _, t in path), "start": i, "end": len(lines)})
            blank, header = False, None
            continue
        if FENCE.match(line):
            fence = line.strip()[:3]
            if cur is not None and (cur["kind"] == "property" or not blank):
                cur["end"] = i
            else:
                start("code", i)
            blank = False
            continue
        if not line.strip():
            if cur is not None and cur["kind"] in ("paragraph", "code", "row"):
                close()
            blank, header = True, None
            continue
        is_table = bool(TABLE.match(line))
        if not is_table:
            header = None
        if BOLD_NUM.match(line):
            start("property", i)
        elif cur is not None and cur["kind"] == "property":
            cur["end"] = i
        elif is_table and TABLE_SEP.match(line):
            close()
        elif is_table and i < len(lines) and TABLE_SEP.match(lines[i]):
            close()
            header = line.strip()          # 表の見出しの行（次の行が区切りの線）
        elif is_table:
            start("row", i)
        elif BULLET.match(line) and len(BULLET.match(line).group(1)) <= 1:
            start("bullet", i)
        elif cur is not None and cur["kind"] == "bullet" and (line.startswith((" ", "\t")) or not blank):
            cur["end"] = i
        elif cur is not None and cur["kind"] == "paragraph" and not blank:
            cur["end"] = i
        else:
            start("paragraph", i)
        blank = False
    close()
    return blocks, sections


def extract_spans(text, tag, source, words, keep_lines=None):
    """文書 → 規範の区切りの並び。keep_lines（行の番号の集合）を渡すと、始まりの行がそこにある区切りだけを返す（文書の
    切り出し）。構造（見出し・太字の番号・箇条書き・表）の無い文書は、段落をすべて区切りにする。"""
    norm = normative_re(words)
    lines = text.split("\n")
    blocks, sections = parse_blocks(text)
    structured = bool(sections) or any(b["kind"] in ("property", "bullet", "row") for b in blocks)
    spans = []
    for b in blocks:
        body = "\n".join(lines[b["start"] - 1:b["end"]])
        if b["kind"] == "code":
            continue
        if b["kind"] == "paragraph" and structured and not norm.search(body):
            continue
        if b["kind"] == "row" and b["header"]:
            body = b["header"] + "\n" + body
        spans.append({"start": b["start"], "end": b["end"], "kind": b["kind"], "path": " > ".join(b["path"]), "text": body})
    for s in sections:   # 区切りの 1 つも無い見出しの節は、節ごと区切りにする（節の中の文を落とさない）
        body_lines = [ln for ln in lines[s["start"]:s["end"]] if ln.strip()]
        if not body_lines or any(s["start"] < x["start"] <= s["end"] for x in spans):
            continue
        spans.append({"start": s["start"], "end": s["end"], "kind": "section", "path": " > ".join(s["path"]),
                      "text": "\n".join(lines[s["start"] - 1:s["end"]]).strip()})
    out = []
    for s in sorted(spans, key=lambda x: x["start"]):
        if keep_lines is not None and s["start"] not in keep_lines:
            continue
        sid = f"{tag}:{s['start']}-{s['end']}"
        out.append({"id": sid, "source": source, "lines": [s["start"], s["end"]], "kind": s["kind"], "path": s["path"],
                    "sha256": sha(s["text"]), "text": s["text"]})
    return out


def section_map(text):
    """見出しの節 → {節の道（見出しの並び）: (本文の SHA-256, 始まりの行, 終わりの行)}。同じ道が重なれば番号を付ける。"""
    lines = text.split("\n")
    _, sections = parse_blocks(text)
    out = {}
    if sections and sections[0]["start"] > 1:
        out[("(preamble)",)] = (sha("\n".join(lines[:sections[0]["start"] - 1])), 1, sections[0]["start"] - 1)
    for s in sections:
        key, n = s["path"], 2
        while key in out:
            key, n = s["path"] + (f"#{n}",), n + 1
        out[key] = (sha("\n".join(lines[s["start"] - 1:s["end"]])), s["start"], s["end"])
    if not sections:
        out[("(whole)",)] = (sha(text), 1, len(lines))
    return out


def changed_lines(prev_text, text):
    """前の版から新しい節と変わった節の行の集合と、数の記録。前の版が無ければ全部の行。"""
    cur = section_map(text)
    if prev_text is None:
        return set(range(1, len(text.split("\n")) + 1)), {"mode": "full", "sections": len(cur)}
    prev = section_map(prev_text)
    keep, new, chg = set(), 0, 0
    for key, (digest, a, b) in cur.items():
        if key not in prev:
            new += 1
        elif prev[key][0] != digest:
            chg += 1
        else:
            continue
        keep |= set(range(a, b + 1))
    return keep, {"mode": "diff", "sections": len(cur), "new": new, "changed": chg,
                  "gone": len([k for k in prev if k not in cur])}


def referenced_docs(instruction, tree_files, exts, skip_dirs=()):
    """指示書のバッククォートの名で、課題の文書の木にある文書（拡張子が exts）。ディレクトリの名なら、その下の文書。ただし
    ディレクトリを広げるときは、依存の置き場（skip_dirs。vendor など）の下と、利用許諾の文書（LICENSE・COPYING・NOTICE）を
    入れない（名指しされたファイルは入れる）。"""
    out = []
    files = set(tree_files)
    skip = set(skip_dirs)
    for tok in TICK.findall(instruction):
        t = tok.strip().removeprefix("./").removeprefix("/app/").strip("/")
        if not t or ".." in t.split("/"):
            continue
        if t in files and Path(t).suffix.lower() in exts:
            out.append(t)
        elif tok.endswith("/") or ("." not in Path(t).name and any(f.startswith(t + "/") for f in files)):
            out += [f for f in files if f.startswith(t + "/") and Path(f).suffix.lower() in exts
                    and not (set(f.split("/")[:-1]) & skip)
                    and not Path(f).name.upper().startswith(("LICENSE", "COPYING", "NOTICE"))]
    return sorted(set(out))


def unit_spans(instruction, docs, prev_docs, words, k=1):
    """段の区切り（指示書は全部・文書は新しい節と変わった節）と、文書の記録。docs と prev_docs は {パス: 文}。
    区切りの id は段をまたいで重ならないよう s<k>.I:<行>・s<k>.D<n>:<行> にする。"""
    spans = extract_spans(instruction, f"s{k}.I", "instruction.md", words)
    rec = [{"tag": f"s{k}.I", "path": "instruction.md", "sha256": sha(instruction), "bytes": len(instruction.encode("utf-8")),
            "mode": "full", "spans": len(spans)}]
    for n, path in enumerate(sorted(docs), 1):
        keep, info = changed_lines((prev_docs or {}).get(path), docs[path])
        got = extract_spans(docs[path], f"s{k}.D{n}", path, words, keep)
        spans += got
        rec.append(dict(info, tag=f"s{k}.D{n}", path=path, sha256=sha(docs[path]), bytes=len(docs[path].encode("utf-8")),
                        spans=len(got), kept_lines=len(keep)))
    return spans, rec


# ---------------------------------------------------------------- 台帳づくり役の入力と下書き

def writer_input(template, unit, spans, carried, max_chars, carried_max_chars=24000):
    """台帳づくり役のプロンプト（英文）。区切りは max_chars まで（指示書が先）。持ち越しの要件は 1 行ずつ carried_max_chars
    まで並べ、超えた分は id だけを並べる（改めの宣言に要る）。渡さなかった区切りの id を返す。"""
    head = [template.rstrip(), "", f"## Inputs for unit `{unit}`", "",
            "### Normative spans of this step (cite them by id in `spans`)"]
    body, used, skipped = [], sum(len(x) + 1 for x in head), []
    for s in spans:
        block = f"[{s['id']}] ({s['source']}" + (f" > {s['path']}" if s["path"] else "") + f")\n{s['text']}\n"
        if used + len(block) > max_chars:
            skipped.append(s["id"])
            continue
        body.append(block)
        used += len(block)
    tail = ["### Requirements carried from earlier steps (they stay in force unless you list their id in `supersedes`)"]
    room, rest = carried_max_chars, []
    for r in carried:
        line = f"- {r['id']} (since {r.get('since') or '?'}): {short(r['text'], 160)}"
        if room - len(line) < 0:
            rest.append(r["id"])
            continue
        tail.append(line)
        room -= len(line) + 1
    if rest:
        tail.append("- more carried requirements (ids only): " + ", ".join(rest))
    if not carried:
        tail.append("- (none)")
    tail += ["", f"Write the JSON object to `{DRAFT_FILE}` in the working directory and reply with one line: DONE."]
    return "\n".join(head + body + tail), skipped


def short(text, n=TEXT_MAX):
    t = " ".join(str(text).split())
    return t if len(t) <= n else t[:n - 3] + "..."


def fake_draft(spans):
    """偽物の下書き（利用枠 0 の通しの確認）：区切りごとに要件 1 つ。4 つに 1 つは引かずに残し、網羅の補いを通す。"""
    reqs = []
    for i, s in enumerate(spans):
        if i % 4 == 3:
            continue
        low = s["text"].lower()
        verify = ("build" if re.search(r"\b(build|compile)s?\b", low) else
                  "static" if re.search(r"\b(must not|never|do not|no longer)\b", low) else
                  "contract" if s["source"] != "instruction.md" else "unspecified")
        reqs.append({"text": short(s["text"], 300), "spans": [s["id"]], "verify": verify, "observable": "",
                     "expected": "", "scope": "repository", "carried": False, "exceptions": []})
    return {"requirements": reqs, "interfaces": [], "supersedes": []}


def validate_draft(draft, span_ids, carried_ids):
    """下書きの検証。(使える要件・口・改め, 誤りの並び)。知らない区切りの id は外し、引く区切りの無い要件は捨てる。"""
    errors, reqs, ifaces, sup = [], [], [], []
    if not isinstance(draft, dict) or not isinstance(draft.get("requirements"), list):
        return [], [], [], ["the draft is not an object with a requirements list"]
    for n, r in enumerate(draft["requirements"], 1):
        if not isinstance(r, dict) or not isinstance(r.get("text"), str) or not r["text"].strip():
            errors.append(f"requirement {n}: no text")
            continue
        cites = [s for s in (r.get("spans") or []) if isinstance(s, str)]
        known = [s for s in cites if s in span_ids]
        if len(known) < len(cites):
            errors.append(f"requirement {n}: unknown span ids {sorted(set(cites) - set(known))[:5]}")
        if not known:
            errors.append(f"requirement {n}: cites no span of this step")
            continue
        verify = r.get("verify") if r.get("verify") in VERIFY else "unspecified"
        if verify != r.get("verify"):
            errors.append(f"requirement {n}: verify {r.get('verify')!r} is not one of {VERIFY}")
        reqs.append({"text": short(r["text"]), "spans": known, "verify": verify,
                     "observable": short(r.get("observable") or "", 400), "expected": short(r.get("expected") or "", 600),
                     "scope": short(r.get("scope") or "", 300), "carried": bool(r.get("carried")),
                     "since": str(r.get("since") or ""),
                     "exceptions": [short(x, 400) for x in (r.get("exceptions") or []) if isinstance(x, str)][:5]})
    for n, f in enumerate(draft.get("interfaces") or [], 1):
        if isinstance(f, dict) and isinstance(f.get("name"), str):
            ifaces.append({"id": f"IF{n}", "name": short(f["name"], 200), "signature": short(f.get("signature") or "", 300),
                           "promise": short(f.get("promise") or "", 600),
                           "spans": [s for s in (f.get("spans") or []) if s in span_ids]})
    for x in draft.get("supersedes") or []:
        if x in carried_ids:
            sup.append(x)
        else:
            errors.append(f"supersedes: unknown carried requirement {x!r}")
    return reqs, ifaces, sup, errors


def cover(reqs, spans, skipped=()):
    """網羅の照合と補い：どの要件にも引かれていない区切りを、そのままの文の要件（verify: unspecified）として足す。"""
    cited = {s for r in reqs for s in r["spans"]}
    added = []
    for s in spans:
        if s["id"] in cited:
            continue
        added.append({"text": short(s["text"]), "spans": [s["id"]], "verify": "unspecified", "observable": "",
                      "expected": "", "scope": "", "carried": False, "since": "", "exceptions": [], "added": "verbatim"})
    return added, {"normative_spans": len(spans), "cited_by_writer": len(cited & {s["id"] for s in spans}),
                   "added_verbatim": len(added), "not_shown_to_writer": len(skipped)}


def assemble(unit, k, spans, docs_rec, reqs, ifaces, sup, prev, generated):
    """台帳を組み立てて固める（SHA-256）。今の段の要件の id は S<k>.R<n>（補いは S<k>.V<n>）、持ち越しは元の id のまま。
    要件の unit は、その要件を作った段（持ち越しの見分けに使う）。"""
    out, n_r, n_v = [], 0, 0
    for r in reqs:
        if r.get("added"):
            n_v += 1
            rid = f"S{k}.V{n_v}"
        else:
            n_r += 1
            rid = f"S{k}.R{n_r}"
        out.append(dict(r, id=rid, unit=unit, since=r.get("since") or unit, checks=[]))
    carried = []
    for r in (prev or {}).get("requirements", []):
        if r["id"] in sup:
            continue
        carried.append(dict(r, carried=True, checks=[]))
    texts = dict((prev or {}).get("span_texts") or {})
    texts.update({s["id"]: s["text"] for s in (prev or {}).get("spans", [])})
    span_texts = {sid: texts[sid] for r in carried for sid in r["spans"] if sid in texts}
    doc = {"schema": SCHEMA, "unit": unit, "k": k, "generated": generated, "docs": docs_rec, "spans": spans,
           "span_texts": span_texts, "interfaces": ifaces, "requirements": out + carried, "supersedes": sorted(sup),
           "coverage": generated.get("coverage", {})}
    doc["sha256"] = sha(json.dumps(doc, ensure_ascii=False, sort_keys=True))
    return doc


def check_frozen(doc):
    body = {k: v for k, v in doc.items() if k != "sha256"}
    if doc.get("schema") != SCHEMA or doc.get("sha256") != sha(json.dumps(body, ensure_ascii=False, sort_keys=True)):
        raise ValueError(f"台帳の形か SHA-256 が違う（固めた後に変わった）: {doc.get('unit')}")
    return doc


def load(ledger_dir, k, unit, instruction):
    """固めた台帳を読む（段の名と指示書の SHA-256 を照らす）。"""
    doc = check_frozen(json.loads((Path(ledger_dir) / f"ledger_s{k}.json").read_text(encoding="utf-8")))
    if doc["unit"] != unit:
        raise ValueError(f"台帳の段が違う: {doc['unit']} != {unit}")
    if doc["docs"][0]["sha256"] != sha(instruction):
        raise ValueError(f"台帳の指示書の SHA-256 が今の段の指示書と違う: {unit}")
    return doc


# ---------------------------------------------------------------- 制御核への写しと、実装役への表示

def to_core(doc, gate_checks, build_ids):
    """固めた台帳 → core.Ledger。verify が build の要件は第 1 関門のビルドの検査に結ぶ。ほかの要件は検査なしで始まり
    （unverified）、第 2 関門の prepare が根拠の要件に検査を足す。"""
    reqs = [core.Requirement(r["id"], ",".join(r["spans"])[:300], short(r["text"], 300),
                             list(build_ids) if r["verify"] == "build" else [])
            for r in doc["requirements"]]
    return core.Ledger(doc["unit"], reqs, [core.Check(**vars(c)) for c in gate_checks])


def render(doc, checks, carried_max=60):
    """実装役に見せる台帳（英文。show_ledger）。今の段の要件は全部、持ち越しは 1 行ずつ carried_max まで。"""
    cur = [r for r in doc["requirements"] if r.get("unit") == doc["unit"]]
    old = [r for r in doc["requirements"] if r.get("unit") != doc["unit"]]
    lines = ["Requirements ledger for this step (written by the harness from the step instruction and the task documents; "
             "the harness verification runs decide whether each item is met).", f"Requirements of this step ({len(cur)}):"]
    for r in cur:
        meta = ", ".join(x for x in (f"verify: {r['verify']}", f"scope: {r['scope']}" if r["scope"] else "") if x)
        lines.append(f"- {r['id']} ({meta}; from {', '.join(r['spans'][:3])}): {short(r['text'], 600)}")
        if r.get("expected"):
            lines.append(f"  expected: {short(r['expected'], 300)}")
        lines += [f"  exception: {short(e, 300)}" for e in r.get("exceptions", [])[:2]]
    if old:
        lines.append(f"Requirements carried from earlier steps ({len(old)}; all stay in force):")
        lines += [f"- {r['id']}: {short(r['text'], 160)}" for r in old[:carried_max]]
        if len(old) > carried_max:
            lines.append(f"- ... and {len(old) - carried_max} more carried requirements (all stay in force)")
    if doc.get("supersedes"):
        lines.append("Retired by this step: " + ", ".join(doc["supersedes"]))
    lines.append("Verification steps the harness runs after each of your turns:")
    for c in checks:
        lines.append(f"- {c.id} [{c.kind}, {'required' if c.required else 'advisory'}]: "
                     f"{' '.join(map(str, c.target)) or '(changed files)'}")
    return "\n".join(lines)


# ---------------------------------------------------------------- 課題の文書の木（課題のイメージの /app と段の workdir）

def image_docs(image, exts, max_bytes, dest):
    """課題のイメージの /app の文書（拡張子 exts・max_bytes 以下）を dest に写す（ネットワーク無しの使い捨てのコンテナ）。"""
    names = " -o ".join(f"-name '*{e}'" for e in exts)
    script = (f"cd /app 2>/dev/null || exit 0; find . -path ./.git -prune -o -type f \\( {names} \\) -size -{max_bytes}c "
              "-print0 | tar --null -cf - -T -")
    p = subprocess.run(["docker", "run", "--rm", "--network", "none", "--entrypoint", "sh", image, "-c", script],
                       capture_output=True, timeout=600)
    if p.returncode != 0:
        raise RuntimeError(f"課題のイメージの文書が取れない (rc={p.returncode}): {p.stderr[-300:]!r}")
    if p.stdout:
        import ms_adapter
        ms_adapter.safe_extract(p.stdout, dest)


def overlay_docs(step_dir, exts, dest):
    wd = Path(step_dir) / "workdir"
    for f in sorted(wd.rglob("*")) if wd.is_dir() else []:
        if f.is_file() and f.suffix.lower() in exts:
            out = Path(dest) / f.relative_to(wd)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, out)


def read_tree(root):
    root = Path(root)
    return {str(p.relative_to(root)).replace("\\", "/"): p.read_text(encoding="utf-8", errors="replace")
            for p in sorted(root.rglob("*")) if p.is_file()}


# ---------------------------------------------------------------- 台帳を作る（段の順）

def run_writer(cfg, image, prompt, out_dir, k, token_file, fake, net, limits):
    """台帳づくり役を新しいコンテナと新しい会話で 1 回（＋直し）走らせ、(下書き, ターンの記録の並び) を返す。"""
    import agy_port
    import sandbox
    lc = cfg["ms"]["ledger"]
    sbx = dict(cfg["sandbox"], workdir=WORKDIR)
    wcfg = dict(cfg, sandbox=sbx)
    name = f"ms-ledger-{k}-{int(time.time())}"
    box = sandbox.start(net, sbx, image, name, extra=limits)
    records, draft = [], None
    try:
        sandbox.must_root(box, f"mkdir -p {WORKDIR} && chown {sbx['uid']}:{sbx['uid']} {WORKDIR}", "ledger workdir")
        port = agy_port.AgyPort(wcfg, box, lambda n: Path(out_dir) / f"ledger_s{k}_t{n}.jsonl", label=f"ledger s{k}", fake=fake)
        port.install(token_file)
        turn = port.start(prompt, lc["writer_timeout_s"])
        repairs = int(lc.get("repair_turns", 1))
        while True:
            if port.records[-1].get("model_error"):
                import model_pin
                raise model_pin.ModelPinError(port.records[-1]["model_error"])
            if fake:
                draft = "FAKE"
                break
            code, text = sandbox.as_root(box, f"cat {WORKDIR}/{DRAFT_FILE}", timeout=60)
            try:
                draft = json.loads(text) if code == 0 else None
            except ValueError:
                draft = None
            if isinstance(draft, dict) and isinstance(draft.get("requirements"), list) and draft["requirements"]:
                break
            if repairs <= 0 or not turn.ok:
                break
            repairs -= 1
            turn = port.send(f"`{DRAFT_FILE}` is missing or is not a JSON object with a non-empty requirements "
                             "list. Write it again in the shape described above and reply with one line: DONE.",
                             lc["writer_timeout_s"])
        records = port.records
    finally:
        sandbox.remove(box)
    return draft, records


def build(cfg, task, out_dir, steps=None, fake=False, token_file=None, wait_5h=None):
    """段の順に台帳を作って固める。前の段の台帳が out_dir に無ければ、その段から作る。"""
    import ms_run
    import sandbox
    lc = cfg["ms"]["ledger"]
    wait_5h = float(cfg["ms"].get("quota_wait_5h", 0.10) if wait_5h is None else wait_5h)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    t = ms_run.read_task(cfg, task)
    exts = tuple(lc["doc_exts"])
    template = (ms_run.ROOT / lc["prompt"]).read_text(encoding="utf-8")
    image = ms_run.image_tag(task, "env")
    ms_run.check_image(image, cfg["ms"]["dev_tasks"][task])
    net = cfg["network"]
    sandbox.ensure_egress(net)
    limits = ms_run.limits(t["cpus"], t["memory_mb"], cfg["ms"]["mem_cap_mb"])
    want = set(steps or range(1, len(t["steps"]) + 1))
    summary = []
    with tempfile.TemporaryDirectory(prefix="ms_ledger_tree_") as tmp:
        tree = Path(tmp) / "tree"
        tree.mkdir()
        image_docs(image, exts, lc["doc_max_bytes"], tree)
        prev_docs, prev = None, None
        for k, step in enumerate(t["steps"], 1):
            if k > max(want):
                break
            overlay_docs(step["dir"], exts, tree)
            files = read_tree(tree)
            refs = referenced_docs(step["instruction"], files, exts, lc.get("skip_dirs", ()))
            docs = {p: files[p] for p in refs}
            path = out_dir / f"ledger_s{k}.json"
            if k not in want:
                prev_docs = docs
                prev = check_frozen(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else prev
                continue
            t0 = time.time()
            spans, docs_rec = unit_spans(step["instruction"], docs, prev_docs, lc["normative_words"], k)
            carried = [r for r in (prev or {}).get("requirements", [])]
            prompt, skipped = writer_input(template, step["name"], spans, carried, lc["writer_input_max_chars"])
            q, ok, why = ms_run.quota_head(cfg, wait_5h, fake)
            if not ok:
                summary.append({"k": k, "unit": step["name"], "stopped": why, "quota": q})
                break
            draft, records = run_writer(cfg, image, prompt, out_dir, k, token_file, fake, net, limits)
            ms_run.quota_tail(q)
            if draft == "FAKE":
                draft = fake_draft([s for s in spans if s["id"] not in skipped])
            reqs, ifaces, sup, errors = validate_draft(draft, {s["id"] for s in spans if s["id"] not in skipped},
                                                       {r["id"] for r in carried})
            added, cov = cover(reqs, spans, skipped)
            usage = {key: sum(((r.get("usage") or {}).get(key) or 0) for r in records
                              if isinstance((r.get("usage") or {}).get(key), int))
                     for key in ("input_tokens", "output_tokens", "thinking_tokens", "cache_read_tokens")}
            generated = {"model": cfg["agent"]["model_name"], "fake": fake, "template_sha256": sha(template),
                         "inputs_sha256": {d["path"]: d["sha256"] for d in docs_rec}, "prompt_chars": len(prompt),
                         "prompt_sha256": sha(prompt), "turns": len(records), "usage": usage,
                         "models_reported": [r.get("model_reported") for r in records],
                         "draft_errors": errors[:30], "coverage": cov, "seconds": round(time.time() - t0, 1)}
            doc = assemble(step["name"], k, spans, docs_rec, reqs + added, ifaces, sup, prev, generated)
            path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
            summary.append({"k": k, "unit": step["name"], "spans": len(spans), "requirements": len(doc["requirements"]),
                            "carried": len(carried) - len(sup), "coverage": cov, "prompt_chars": len(prompt),
                            "docs": [{x: d.get(x) for x in ("path", "mode", "bytes", "kept_lines", "spans")}
                                     for d in docs_rec], "usage": usage, "errors": len(errors), "quota": q})
            prev_docs, prev = docs, doc
            (out_dir / "build_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "build_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return summary


def parse_steps(text):
    if not text:
        return None
    out = set()
    for part in text.split(","):
        a, _, b = part.partition("-")
        out |= set(range(int(a), int(b or a) + 1))
    return sorted(out)


def main(argv=None):
    import signal
    import ms_run
    signal.signal(signal.SIGTERM, ms_run.on_term)   # 止めるときも finally で台帳づくり役のコンテナを消す
    ap = argparse.ArgumentParser(description="上流の要件台帳を段の順に作って固める（S3b）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--task", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--steps", default=None, help="作る段（例 1-3,5）。既定は全段")
    b.add_argument("--fake", action="store_true", help="偽物の agy と決まった下書き（利用枠 0）")
    b.add_argument("--token", default=None)
    b.add_argument("--allow-draft-settings", action="store_true", help="承認の前の案の値で本物の台帳づくりを許す")
    b.add_argument("--wait-5h", type=float, default=None, help="5 時間の枠の待ちの線（既定は config の quota_wait_5h）")
    args = ap.parse_args(argv)
    cfg = ms_run.load_config()
    ms_run.require_dev(cfg, args.task)
    ms_run.check_draft(cfg, args.fake, args.allow_draft_settings)
    token = None if args.fake else Path(args.token or cfg["agent"]["token"])
    if token is not None and not token.is_file():
        raise RuntimeError(f"認証のトークンが無い: {token}")
    for s in build(cfg, args.task, args.out, parse_steps(args.steps), fake=args.fake, token_file=token,
                   wait_5h=args.wait_5h):
        if s.get("stopped"):
            print(f"s{s['k']} stopped: {s['stopped']}")
            continue
        print(f"s{s['k']} spans={s['spans']} reqs={s['requirements']} carried={s['carried']} "
              f"cited={s['coverage']['cited_by_writer']} verbatim={s['coverage']['added_verbatim']} "
              f"prompt_chars={s['prompt_chars']} usage={s['usage']} errors={s['errors']} "
              f"used_pt={s['quota'].get('used_pt')}")
    return 0


if __name__ == "__main__":
    import exitcode
    sys.exit(exitcode.normalized(main))
