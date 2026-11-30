"""上流の要件台帳（harness/ms_ledger.py）の試験（docker と agy に依らない。利用枠 0）。

    python -m unittest tests.test_ms_ledger -v
"""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harness"))
import core  # noqa: E402
import ms_ledger  # noqa: E402
import ms_run  # noqa: E402

CFG = ms_run.load_config()
WORDS = CFG["ms"]["ledger"]["normative_words"]
TEMPLATE = (ROOT / CFG["ms"]["ledger"]["prompt"]).read_text(encoding="utf-8")

INSTR = """# Milestone 3

## Implement this milestone

Some background that explains the history of the module.

**1. No legacy calls.** Code must not call the legacy module functions anywhere in the repository, including tests.

```python
legacy.seed(0)   # forbidden
```

**2. Keep state.** Every public function keeps the global state unchanged.

- The helper `fit()` returns a fitted copy.
- Each warning names the caller frame
  and is emitted once.

## Limits

| name | limit |
|---|---|
| suppressions | 13 |
| warnings | 0 |

## Build and run

Run the tests from the repository root.
"""


def sha(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


class SpanTests(unittest.TestCase):
    def test_properties_bullets_rows_and_normative_paragraphs(self):
        spans = ms_ledger.extract_spans(INSTR, "s3.I", "instruction.md", WORDS)
        kinds = [(s["kind"], s["lines"][0]) for s in spans]
        self.assertEqual([k for k, _ in kinds], ["property", "property", "row", "row", "section"])
        self.assertIn("legacy.seed(0)", spans[0]["text"], "囲みのコードは性質の区切りに含める")
        self.assertIn("- The helper `fit()`", spans[1]["text"], "性質の後の箇条書きは次の性質か見出しまで性質に含める")
        self.assertTrue(spans[2]["text"].startswith("| name | limit |"), "表の行は見出しの行を添える")
        self.assertEqual(spans[4]["path"], "Milestone 3 > Build and run", "区切りの無い節は節ごと")
        self.assertTrue(all(s["id"].startswith("s3.I:") and s["sha256"] == sha(s["text"]) for s in spans))
        self.assertFalse(any("history of the module" in s["text"] for s in spans), "規範の語の無い段落は区切りにしない")

    def test_bullets_outside_properties_and_unstructured_fallback(self):
        doc = "# T\n\n- first item\n  continued\n- second item\n\nA plain paragraph.\n"
        spans = ms_ledger.extract_spans(doc, "d", "x.md", WORDS)
        self.assertEqual([(s["kind"], s["lines"]) for s in spans], [("bullet", [3, 4]), ("bullet", [5, 5])])
        flat = "First paragraph.\n\nSecond paragraph\nwith two lines.\n"
        spans = ms_ledger.extract_spans(flat, "d", "x.txt", WORDS)
        self.assertEqual([s["kind"] for s in spans], ["paragraph", "paragraph"], "構造の無い文書は段落ごと")

    def test_referenced_docs(self):
        files = ["TEST_INTERFACE.md", "specs/MANIFEST.md", "specs/a/b.md", "specs/x.pdf", "go.mod", "src/a.py", "README.md"]
        instr = "Read `TEST_INTERFACE.md`, `specs/`, `./README.md`, `src/a.py`, `../etc/passwd` and `go.mod`."
        self.assertEqual(ms_ledger.referenced_docs(instr, files, (".md", ".txt")),
                         ["README.md", "TEST_INTERFACE.md", "specs/MANIFEST.md", "specs/a/b.md"])
        files += ["vendor/x/README.md", "vendor/x/LICENSE.txt", "docs/LICENSE.md", "docs/guide.md"]
        self.assertEqual(ms_ledger.referenced_docs("See `vendor/`, `docs/` and `vendor/x/LICENSE.txt`.", files,
                                                   (".md", ".txt"), ("vendor",)),
                         ["docs/guide.md", "vendor/x/LICENSE.txt"], "依存の置き場と利用許諾は、名指しのときだけ")


def contract(version):
    """持ち越しの契約の文書の版（10 版で約 345 KB・節 152）。5 版で 2 つ目の里程の節を 1 つ書き換える。"""
    out = ["# Contract of the library", "", "## 1. Scope", "", "Every function must keep the documented signature.", "",
           "## 2. Building", "", "- The module must build with the standard toolchain.", "",
           "## 3. How this milestone is checked", "", f"Milestone {version} is checked; every earlier milestone remains a "
           "gate and must still pass.", "", "## 4. Per-milestone contract", ""]
    for m in range(1, version + 1):
        out += [f"### 4.{m:02d} Milestone {m}", ""]
        for j in range(1, 16 if m % 5 else 18):
            body = ("v5 replaces this behaviour" if (m, j) == (2, 3) and version >= 5 else f"behaviour {m}.{j}")
            out += [f"#### 4.{m:02d}.{j} Function F{m}_{j}", "",
                    f"F{m}_{j} must return exactly the documented value for {body}. " + "Detail. " * 255, "",
                    f"- Errors must name the missing argument of F{m}_{j}.", f"- Inputs must not be modified ({m}.{j}).",
                    "", "| input | output |", "|---|---|", f"| {m} | {j} |", f"| {j} | {m} |", ""]
    return "\n".join(out)


def build_chain(versions):
    """ms_ledger.build と同じ手順を docker なしで回す（偽物の下書き）。段ごとの台帳を返す。"""
    prev_docs, prev, ledgers = None, None, []
    for k in range(1, versions + 1):
        instr = f"# Step {k}\n\n**1. Implement milestone {k}.** Follow `CONTRACT.md` section 4.{k:02d}; every earlier " \
                "requirement must still hold.\n"
        docs = {"CONTRACT.md": contract(k)}
        spans, rec = ms_ledger.unit_spans(instr, docs, prev_docs, WORDS, k)
        carried = list((prev or {}).get("requirements", []))
        prompt, skipped = ms_ledger.writer_input(TEMPLATE, f"0{k}-step", spans, carried,
                                                 CFG["ms"]["ledger"]["writer_input_max_chars"])
        draft = ms_ledger.fake_draft([s for s in spans if s["id"] not in skipped])
        reqs, ifaces, sup, errors = ms_ledger.validate_draft(draft, {s["id"] for s in spans}, {r["id"] for r in carried})
        added, cov = ms_ledger.cover(reqs, spans, skipped)
        doc = ms_ledger.assemble(f"0{k}-step", k, spans, rec, reqs + added, ifaces, sup, prev,
                                 {"coverage": cov, "prompt_chars": len(prompt), "fake": True})
        ledgers.append((doc, prompt, errors))
        prev_docs, prev = docs, doc
    return ledgers


class ContractCutTests(unittest.TestCase):
    """確定事項 6：10 段目の 345 KB の契約で、持ち越しを落とさず、台帳づくり役の入力を膨らませない。"""

    @classmethod
    def setUpClass(cls):
        cls.ledgers = build_chain(10)
        cls.full = contract(10)

    def test_the_synthetic_contract_is_as_large_as_the_real_one(self):
        self.assertGreater(len(self.full.encode("utf-8")), 330_000)
        self.assertGreaterEqual(self.full.count("\n#### "), 152)

    def test_step_10_input_holds_only_new_and_changed_sections(self):
        doc, prompt, errors = self.ledgers[-1]
        d = doc["docs"][1]
        self.assertEqual((d["mode"], d["new"], d["changed"]), ("diff", 18, 1), "里程 10 の節（見出し 1＋17）と §3 だけ")
        self.assertLess(len(prompt), len(self.full) / 3, "入力は全文の 3 分の 1 未満")
        spans_part = prompt.split("### Requirements carried")[0]
        self.assertNotIn("behaviour 9.1.", spans_part, "変わっていない前の里程の節は渡さない")
        self.assertIn("behaviour 10.1.", spans_part)
        self.assertLessEqual(len(prompt), CFG["ms"]["ledger"]["writer_input_max_chars"])
        self.assertEqual(doc["coverage"]["not_shown_to_writer"], 0)
        self.assertEqual(errors, [])

    def test_no_carried_requirement_is_dropped(self):
        doc = self.ledgers[-1][0]
        texts = dict(doc["span_texts"])
        texts.update({s["id"]: s["text"] for s in doc["spans"]})
        covered = {sha(texts[s]) for r in doc["requirements"] for s in r["spans"] if s in texts}
        full_spans = ms_ledger.extract_spans(self.full, "x", "CONTRACT.md", WORDS)
        missing = [s["path"] for s in full_spans if s["sha256"] not in covered]
        self.assertEqual(missing, [], "10 段目の全文の規範の区切りは、今の段か持ち越しの要件のどれかが引く")
        old = [r for r in doc["requirements"] if r["unit"] != doc["unit"]]
        self.assertGreater(len(old), 600)
        self.assertTrue(all(r["carried"] and r["checks"] == [] for r in old))

    def test_a_changed_old_section_is_given_again(self):
        doc5 = self.ledgers[4][0]
        self.assertTrue(any("v5 replaces this behaviour" in s["text"] for s in doc5["spans"]),
                        "前の段の節が変われば、その段の区切りとして渡し直す（改めの宣言の材料）")
        self.assertEqual(doc5["docs"][1]["changed"], 2, "§3 と書き換えた 4.02.3")


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.spans = ms_ledger.extract_spans(INSTR, "s3.I", "instruction.md", WORDS)
        self.ids = {s["id"] for s in self.spans}

    def test_validate_cover_assemble_and_freeze(self):
        sid = self.spans[0]["id"]
        draft = {"requirements": [{"text": "no legacy calls", "spans": [sid, "s9.I:1-2"], "verify": "static",
                                   "scope": "repository incl. tests", "expected": "0"},
                                  {"text": "bad verify", "spans": [self.spans[1]["id"]], "verify": "judge"},
                                  {"text": "no span", "spans": []}],
                 "interfaces": [{"name": "fit", "signature": "fit(X)", "promise": "returns a copy", "spans": [sid]}],
                 "supersedes": ["S1.R1", "nope"]}
        reqs, ifaces, sup, errors = ms_ledger.validate_draft(draft, self.ids, {"S1.R1"})
        self.assertEqual([r["verify"] for r in reqs], ["static", "unspecified"])
        self.assertEqual(reqs[0]["spans"], [sid], "知らない区切りの id は外す")
        self.assertEqual((sup, len(errors)), (["S1.R1"], 4))
        added, cov = ms_ledger.cover(reqs, self.spans)
        self.assertEqual(cov, {"normative_spans": 5, "cited_by_writer": 2, "added_verbatim": 3, "not_shown_to_writer": 0})
        prev = {"unit": "01-a", "requirements": [{"id": "S1.R1", "unit": "01-a", "text": "old", "spans": ["s1.I:1-1"],
                                                  "verify": "static"},
                                                 {"id": "S1.R2", "unit": "01-a", "text": "kept", "spans": ["s1.I:2-2"],
                                                  "verify": "contract"}],
                "spans": [{"id": "s1.I:2-2", "text": "kept text"}], "span_texts": {}}
        doc = ms_ledger.assemble("03-c", 3, self.spans, [{"path": "instruction.md", "sha256": sha(INSTR)}],
                                 reqs + added, ifaces, sup, prev, {"coverage": cov})
        self.assertEqual([r["id"] for r in doc["requirements"]],
                         ["S3.R1", "S3.R2", "S3.V1", "S3.V2", "S3.V3", "S1.R2"], "改めた持ち越しは外す")
        self.assertEqual(doc["span_texts"], {"s1.I:2-2": "kept text"})
        self.assertEqual(ms_ledger.check_frozen(json.loads(json.dumps(doc)))["sha256"], doc["sha256"], "JSON の往復で変わらない")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "ledger_s3.json").write_text(json.dumps(doc), encoding="utf-8")
            self.assertEqual(ms_ledger.load(d, 3, "03-c", INSTR)["sha256"], doc["sha256"])
            with self.assertRaises(ValueError):
                ms_ledger.load(d, 3, "03-c", INSTR + "changed")
            bad = dict(doc, unit="03-c")
            bad["requirements"] = bad["requirements"][:-1]
            (Path(d) / "ledger_s3.json").write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                ms_ledger.load(d, 3, "03-c", INSTR)

    def test_to_core_render_and_status(self):
        draft = ms_ledger.fake_draft(self.spans)
        reqs, ifaces, sup, _ = ms_ledger.validate_draft(draft, self.ids, set())
        added, cov = ms_ledger.cover(reqs, self.spans)
        prev = {"unit": "02-b", "requirements": [{"id": f"S2.R{i}", "unit": "02-b", "text": f"carried {i}",
                                                  "spans": [], "verify": "static"} for i in range(70)]}
        doc = ms_ledger.assemble("03-c", 3, self.spans, [{"path": "instruction.md", "sha256": sha(INSTR)}],
                                 reqs + added, ifaces, sup, prev, {"coverage": cov})
        gate = [core.Check("go_build", "cmd", ["go", "build", "./..."])]
        led = ms_ledger.to_core(doc, gate, ["go_build"])
        built = [r for r in doc["requirements"] if r["verify"] == "build"]
        self.assertTrue(all(r.checks == ["go_build"] for r in led.requirements if r.id in {b["id"] for b in built}))
        core.update_ledger(led, [core.CheckResult("go_build", True)])
        self.assertIn(core.UNVERIFIED, {r.status for r in led.requirements})
        text = ms_ledger.render(doc, led.checks, carried_max=60)
        self.assertIn("Requirements carried from earlier steps (70; all stay in force):", text)
        self.assertIn("... and 10 more carried requirements", text)
        self.assertIn("- go_build [cmd, required]: go build ./...", text)
        for word in ("please", "make sure", "you should"):
            self.assertNotIn(word, text.lower())

    def test_writer_input_budget_and_carried_cap(self):
        carried = [{"id": f"S1.R{i}", "since": "01-a", "text": "x" * 300} for i in range(400)]
        prompt, skipped = ms_ledger.writer_input(TEMPLATE, "03-c", self.spans, carried, len(TEMPLATE) + 400, 2000)
        self.assertTrue(skipped, "上限を超える区切りは渡さず、網羅の照合で補う")
        self.assertIn("more carried requirements (ids only): ", prompt)
        self.assertIn("S1.R399", prompt, "持ち越しの id は全部並べる（改めの宣言に要る）")

    def test_templates_are_task_agnostic(self):
        words = list(CFG["ms"]["dev_tasks"]) + [t.split("-")[0] for t in CFG["ms"]["dev_tasks"]]
        for name in (CFG["ms"]["ledger"]["prompt"], CFG["ms"]["second"]["prompt"]):
            text = (ROOT / name).read_text(encoding="utf-8").lower()
            self.assertEqual([w for w in words if w.lower() in text], [], name)


if __name__ == "__main__":
    unittest.main()
