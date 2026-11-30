"""第 2 関門（harness/ms_second.py）の部品の試験（docker と agy に依らない。利用枠 0）。受け入れの規則と落ちの文の形。

    python -m unittest tests.test_ms_second -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harness"))
import core  # noqa: E402
import ms_run  # noqa: E402
import ms_second  # noqa: E402

CFG2 = ms_run.load_config()["ms"]["second"]
DOC = {"unit": "02-b",
       "spans": [{"id": "s2.I:5-9", "text": "**3. Grid.** ReadAll returns a rectangular grid; holes are padded with blank "
                                            "values."}],
       "span_texts": {"s1.D1:40-44": "The default width is 8 when no format element is present."},
       "requirements": [{"id": "S2.R1", "unit": "02-b", "spans": ["s2.I:5-9"], "text": "rectangular grid"},
                        {"id": "S1.R4", "unit": "01-a", "spans": ["s1.D1:40-44"], "text": "default width"},
                        {"id": "S2.V1", "unit": "02-b", "spans": [], "text": "verbatim text kept", "added": "verbatim"}]}


def chk(cid="C1", req="S2.R1", quote="holes are padded with blank values", kind="contract", cmd=("python3", "c1.py"), **kw):
    return dict({"id": cid, "requirement": req, "quote": quote, "kind": kind, "cmd": list(cmd)}, **kw)


class AdmitStaticTests(unittest.TestCase):
    def test_grounded_checks_are_admitted_and_others_recorded_with_a_reason(self):
        spec = {"checks": [chk(), chk("C2", "S1.R4", "default width is   8 when", "static", timeout_s=500),
                           chk("C3", "S9.R1"), chk("C4", quote="rows are rectangular"), chk("C5", kind="judge"),
                           chk("C6", cmd=("cat", "/tests/test.sh")), chk("C7", cmd=("python3", "c7.py")),
                           chk("C1"), chk("bad id!"), chk("C8", "S2.V1", "verbatim text", "static")]}
        ok, bad = ms_second.admit_static(spec, DOC, CFG2, {"c1.py": "print(1)", "c7.py": "open('/solution/solve.sh')"})
        self.assertEqual([c["id"] for c in ok], ["C1", "C2", "C8"])
        self.assertEqual(ok[1]["timeout_s"], CFG2["check_timeout_s"], "1 本の時間は上限で切る")
        self.assertEqual(ok[1]["quote"], "default width is 8 when", "空白は詰めて照らす（持ち越しの要件の原文も見る）")
        why = {b["id"]: b["why"] for b in bad}
        self.assertIn("unknown requirement", why["C3"])
        self.assertIn("quote is not found", why["C4"])
        self.assertIn("kind", why["C5"])
        self.assertIn("forbidden path", why["C6"])
        self.assertIn("check file uses a forbidden path", why["C7"])
        self.assertIn("bad id", why["bad id!"])
        self.assertEqual(len(bad), 7, "重なった id も断る")

    def test_limit_on_the_number_of_checks_and_garbage(self):
        spec = {"checks": [chk(f"C{i}") for i in range(40)]}
        ok, bad = ms_second.admit_static(spec, DOC, CFG2, {})
        self.assertEqual((len(ok), len(bad)), (CFG2["max_checks"], 40 - CFG2["max_checks"]))
        self.assertEqual(ms_second.admit_static(None, DOC, CFG2, {}), ([], []))
        self.assertEqual(ms_second.admit_static({"checks": "x"}, DOC, CFG2, {}),
                         ([], [{"id": "-", "why": "checks.json has no checks list"}]))

    def test_forbidden_paths_are_absolute_only(self):
        rx = ms_second.forbidden_re(CFG2["forbidden"])
        for bad in ("cat /tests/test.sh", "'/solution'", "x=/logs/verifier/reward.json", "/oracle", "cd /app && x",
                    "python3 /verifier/out/c1.py"):
            self.assertTrue(rx.search(bad), bad)
        for good in ("skutil/tests/test_a.py", "./tests/x", "$APP_ROOT/tests/a", "/testsuite", "~/tests", "/application",
                     "$CHECKS_DIR/c1.py"):
            self.assertFalse(rx.search(good), good)


class AdmitDynamicTests(unittest.TestCase):
    def run_(self, status="pass", lines=(), secs=1.0, timed_out=False):
        return {"status": status, "lines": list(lines), "seconds": secs, "timed_out": timed_out}

    def test_determinism_time_and_round_budget(self):
        ok = [{"id": i, "timeout_s": 60} for i in ("A", "B", "C", "D", "E")]
        r1 = {"A": self.run_(), "B": self.run_("fail", ["COUNTEREXAMPLE: x"]), "C": self.run_("fail", ["c"]),
              "D": self.run_(timed_out=True), "E": self.run_(secs=200.0)}
        r2 = {"A": self.run_(secs=2.0), "B": self.run_("fail", ["COUNTEREXAMPLE: x"]), "C": self.run_("fail", ["other"]),
              "D": self.run_(), "E": self.run_(secs=150.0)}
        keep, bad = ms_second.admit_dynamic(ok, [r1, r2], 150.0)
        self.assertEqual([(c["id"], c["first_status"], c["seconds"]) for c in keep], [("A", "pass", 2.0), ("B", "fail", 1.0)])
        why = {b["id"]: b["why"] for b in bad}
        self.assertIn("different results", why["C"])
        self.assertIn("timed out", why["D"])
        self.assertIn("exceed 150.0 s", why["E"], "計の時間を超えたら遅いものから外す（正解で選ばない）")


class LinesTests(unittest.TestCase):
    def test_counterexample_lines_or_tail(self):
        out = "noise\nCOUNTEREXAMPLE: input=a; expected=1; actual=2\nmore\nCOUNTEREXAMPLE: input=b; expected=1; actual=3\n"
        self.assertEqual(ms_second.result_lines(out), ["COUNTEREXAMPLE: input=a; expected=1; actual=2",
                                                       "COUNTEREXAMPLE: input=b; expected=1; actual=3"])
        self.assertEqual(ms_second.result_lines("a\nb\nc\nd\n"), ["b", "c", "d"])

    def test_fake_checks_pass_the_static_admission(self):
        for fail in (False, True):
            spec = ms_second.fake_checks(DOC, fail)
            ok, bad = ms_second.admit_static(spec, DOC, CFG2, {})
            self.assertEqual([c["id"] for c in ok], ["F1", "F2"] + (["F3"] if fail else []))
            self.assertEqual(bad, [])
        self.assertEqual(ms_second.fake_checks({"unit": "x", "requirements": [], "spans": []}, False), {"checks": []})

    def test_verifier_view_keeps_all_requirements_and_caps_the_source_text(self):
        doc = dict(DOC, span_texts={f"s1.D1:{i}-{i}": "x" * 1000 for i in range(50)})
        doc["requirements"] = DOC["requirements"] + [{"id": "S1.R9", "unit": "01-a", "spans": ["s1.D1:3-3"], "text": "t",
                                                      "checks": ["c"]}]
        view = ms_second.verifier_view(doc, 10_100)
        self.assertEqual([r["id"] for r in view["requirements"]], ["S2.R1", "S1.R4", "S2.V1", "S1.R9"])
        self.assertNotIn("checks", view["requirements"][-1])
        self.assertIn("s2.I:5-9", view["span_texts"], "今の段の区切りの原文を先に入れる")
        self.assertEqual((len(view["span_texts"]), view["span_texts_left_out"]), (11, 40))

    def test_kinds_and_feedback_shape(self):
        self.assertEqual(set(CFG2["kinds"]), {"contract", "invariant", "static"})
        self.assertIn("second", ms_run.MsAdapter.KINDS)
        r = core.CheckResult("sg2_C1", status=core.FAIL, failed=["sg2_C1"],
                             errors=['sg2_C1: requirement S2.R1 "holes are padded": COUNTEREXAMPLE: input=a; expected=b; '
                                     'actual=c'], summary="contract check failed (rc=1)")
        c = core.Check("sg2_C1", "second", ["/x", "C1", "sg2_C1"], role=core.SECOND)
        text = core.feedback([c], [r])
        self.assertIn("- sg2_C1 [second, second]: failed (contract check failed (rc=1))", text)
        self.assertIn("COUNTEREXAMPLE: input=a", text)
        reg = core.Check("02-b:sg2_C1", "second", ["/x", "C1", "sg2_C1"], role=core.REGRESSION, items=["sg2_C1"])
        r2 = core.CheckResult("02-b:sg2_C1", status=core.PASS, passed=["sg2_C1"])
        self.assertEqual(core.check_status(reg, r2), core.PASS, "積んだ検査は元の id を項目として読む")

    def test_check_files_in_the_command_run_from_the_checks_dir(self):
        """ひな形の例 ["python3", "c1.py"] は、作業のディレクトリ（$APP_ROOT の写し）では見つからない（S3b 段 2a の実測）。"""
        names = {"c1.py", "common.py", "lib/x.sh"}
        self.assertEqual(ms_second.resolve_cmd(["python3", "c1.py"], names, "/t/checks"), ["python3", "/t/checks/c1.py"])
        self.assertEqual(ms_second.resolve_cmd(["bash", "./lib/x.sh", "c1.py.bak"], names, "/t/checks/u0"),
                         ["bash", "/t/checks/u0/lib/x.sh", "c1.py.bak"])
        self.assertEqual(ms_second.resolve_cmd(["sh", "-c", "python3 \"$CHECKS_DIR/c1.py\""], names, "/t/checks"),
                         ["sh", "-c", "python3 \"$CHECKS_DIR/c1.py\""], "名でない語と変数の参照は変えない")
        self.assertEqual(ms_second.resolve_cmd(["python3", "c1.py"], (), "/t/checks"), ["python3", "c1.py"])
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "lib").mkdir()
            (Path(d) / "c1.py").write_text("x", encoding="utf-8")
            (Path(d) / "lib" / "x.sh").write_text("x", encoding="utf-8")
            self.assertEqual(ms_second.tree_names(d), {"c1.py", "lib/x.sh"})


if __name__ == "__main__":
    unittest.main()
