"""汎用の第 1 関門（harness/ms_gate.py）の試験（docker に依らない）。印の見分けと命令の組み立てを全部の行で確認する。
dev に無い行（cargo・cmake・maven・gradle・make・autotools・scripts）の実際のコンテナでの確認は S3c の利用枠 0（0b）。

    python -m unittest tests.test_ms_gate -v
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harness"))
import ms_gate  # noqa: E402
import ms_run  # noqa: E402
from ms_adapter import MsAdapter  # noqa: E402

CFG = ms_run.load_config()
GATE = CFG["ms"]["gate"]


def plan(paths, **kw):
    return ms_gate.plan(GATE, paths, **kw)


def ids(p):
    return [c["id"] for c in p.checks]


class RowsTests(unittest.TestCase):
    def test_no_task_names_in_the_gate_and_kinds_are_known(self):
        self.assertFalse(set(GATE) & set(CFG["ms"]["dev_tasks"]), "第 1 関門の検査を課題の名前で書かない")
        kinds = {d["kind"] for r in GATE["rows"] for d in r["checks"]} | {"pyflakes_diff"}
        self.assertTrue(kinds <= set(MsAdapter.KINDS))
        self.assertEqual({r["id"] for r in GATE["rows"]}, set(ms_gate.LANG_ROWS) | set(ms_gate.FALLBACK_ROWS))

    def test_go_module_at_the_top(self):
        p = plan(["go.mod", "go.sum", "cmd/main.go", "vendor/x/go.mod", "timer.sh"])
        self.assertEqual(ids(p), ["go_build", "go_compile_tests", "go_tests"])
        self.assertEqual(p.build_ids(), ["go_build", "go_compile_tests"])
        self.assertEqual(p.checks[2]["target"][-1], "{changed_dirs:*_test.go}")
        self.assertEqual(p.rows, [{"row": "go", "dir": ""}], "vendor の go.mod は数えない・Makefile や scripts は足さない")

    def test_python_with_and_without_pytest(self):
        p = plan(["setup.py", "skutil/__init__.py", "Makefile"])
        self.assertEqual(ids(p), ["pyflakes", "python_tests"], "Python の木の Makefile は走らせない")
        p = plan(["pyproject.toml", "a.py"], has_pytest=False)
        self.assertEqual(ids(p), ["pyflakes"])
        self.assertEqual(p.notes[0]["dropped"], "tests")

    def test_mixed_rows_are_all_used(self):
        p = plan(["go.mod", "tools/gen.py", "setup.cfg"])
        self.assertEqual(ids(p), ["pyflakes", "go_build", "go_compile_tests", "go_tests", "python_tests"])

    def test_cargo_cmake_maven_gradle(self):
        self.assertEqual(ids(plan(["Cargo.toml", "src/lib.rs"])), ["cargo_build", "cargo_compile_tests"])
        self.assertIn("CARGO_TARGET_DIR=/tmp/harness-gate/cargo", plan(["Cargo.toml"]).checks[0]["target"])
        p = plan(["CMakeLists.txt", "src/a.cc"])
        self.assertEqual(ids(p), ["cmake_build"])
        self.assertIn("-B /tmp/harness-gate/cmake", p.checks[0]["target"][2])
        self.assertNotIn("{cmake_cache_args}", p.checks[0]["target"][2])
        self.assertEqual([c["kind"] for c in plan(["pom.xml"]).checks], ["cmd_copy"], "木の中に書く道具は写しで")
        self.assertEqual([c["kind"] for c in plan(["build.gradle.kts"]).checks], ["cmd_copy"])

    def test_existing_cmake_build_dir_options_are_carried(self):
        cache = ("CMAKE_BUILD_TYPE:STRING=Release\nWITH_TESTS:BOOL=ON\nCMAKE_CXX_COMPILER:FILEPATH=/usr/bin/c++\n"
                 "CMAKE_INSTALL_PREFIX:PATH=/usr/local\nFOO_DIR:PATH=/opt/foo\nX:INTERNAL=1\nLIBNAME:STRING=/abs\n")
        self.assertEqual(ms_gate.cmake_cache_args(cache), ["-DCMAKE_BUILD_TYPE=Release", "-DWITH_TESTS=ON"])
        paths = ["CMakeLists.txt", "build/CMakeCache.txt", "a/b/c/CMakeCache.txt"]
        self.assertEqual(ms_gate.cmake_build_dirs(paths), ["build"])
        p = plan(paths, cmake_caches={"build": cache})
        self.assertIn("-DWITH_TESTS=ON", p.checks[0]["target"][2])
        self.assertEqual(p.notes[-1]["existing_build_dir"], "build")

    def test_make_autotools_and_scripts_only_without_a_language_row(self):
        self.assertEqual(ids(plan(["Makefile", "src/a.c", "run.sh"])),
                         ["make_build", "scripts_sh_syntax", "scripts_js_syntax", "scripts_rb_syntax", "scripts_php_syntax"])
        self.assertEqual(ids(plan(["configure", "src/a.c"]))[0], "autotools_build")
        p = plan(["bin/tool.sh", "lib/x.rb"])
        self.assertEqual(ids(p)[0], "scripts_sh_syntax")
        self.assertEqual(p.checks[0]["target"][-1], "{changed:*.sh}")
        self.assertEqual(ids(plan(["README.md"])), [], "印も .py も無ければ、積んだ非退行の検査だけ")

    def test_marker_below_the_top(self):
        p = plan(["src/engine/go.mod", "src/engine/x.go", "docs/a.md"])
        self.assertEqual(p.rows, [{"row": "go", "dir": "src/engine"}])
        self.assertEqual(p.checks[0]["target"], ["sh", "-c", "cd src/engine && go build ./..."])
        self.assertEqual(ids(p), ["go_build", "go_compile_tests"], "下の階層では変わったテストの検査を外す")
        self.assertIn("changed-path", p.notes[0]["why"])
        self.assertEqual(plan(["a/b/c/go.mod"]).rows, [], "max_depth を超える印は使わない")

    def test_time_window(self):
        self.assertEqual(ms_gate.window_s(GATE, []), 300)
        self.assertEqual(ms_gate.window_s(GATE, [20.0, 150.0]), 450)
        self.assertEqual(ms_gate.window_s(GATE, [5000]), 1800)
        self.assertEqual(ms_gate.window_s(GATE, [None, "x"]), 300)


if __name__ == "__main__":
    unittest.main()
