"""実装役 claude の実行口（harness/claude_port.py）の、docker に依らない部品の試験。

    python -m unittest tests.test_claude_port -v
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "harness"))
import claude_port  # noqa: E402
import ms_run  # noqa: E402
import sandbox  # noqa: E402


SAMPLE_USAGE_JSON = json.dumps({
    "is_error": False,
    "num_turns": 0,
    "usage": {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0},
    "result": (
        "You are currently using your subscription to power your Claude Code usage\n\n"
        "Current session: 47% used · resets Dec 5, 10:59pm (Asia/Tokyo)\n"
        "Current week (all models): 78% used · resets Dec 9, 6:59pm (Asia/Tokyo)\n"
    ),
    "credential_expires_at": "2026-12-11T18:56:54.253Z",
})


class ConfigTests(unittest.TestCase):
    def test_config_pins_sonnet_medium_and_anthropic_allowlist(self):
        cfg = claude_port.load_config()
        agent = cfg["agent"]
        self.assertEqual(agent["model"], "claude-sonnet-5-5")
        self.assertEqual(agent["model_name"], "claude-sonnet-5-5")
        self.assertEqual(agent["effort"], "medium")
        self.assertEqual(agent["model_flag"], "--model")
        self.assertIn("stream-json", agent["output_format_args"])
        self.assertEqual(cfg["quota_guard"], {"claude-5h": 0.20, "claude-weekly": 0.05})
        self.assertEqual(sorted(cfg["network"]["allow"]),
                         ["api.anthropic.com", "claude.ai", "console.anthropic.com", "platform.claude.com"])

    def test_ms_run_loads_claude_config(self):
        cfg = ms_run.load_config(port="claude")
        self.assertEqual(cfg["agent"]["cli"], "claude")
        self.assertEqual(cfg["agent"]["model_name"], "claude-sonnet-5-5")
        self.assertIn("dev_tasks", cfg["ms"])


class QuotaTests(unittest.TestCase):
    def test_parse_usage_extracts_5h_and_weekly(self):
        rec = claude_port.parse_usage(SAMPLE_USAGE_JSON)
        self.assertEqual(rec["tokens"], 0)
        self.assertEqual(rec["turns"], 0)
        self.assertEqual(rec["buckets"]["claude-5h"]["remaining_fraction"], 0.53)
        self.assertEqual(rec["buckets"]["claude-weekly"]["remaining_fraction"], 0.22)
        self.assertEqual(ms_run.weekly(rec), 0.22)

    def test_quota_ok_enforces_guard(self):
        rec = claude_port.parse_usage(SAMPLE_USAGE_JSON)
        guard = {"claude-5h": 0.20, "claude-weekly": 0.05}
        self.assertEqual(claude_port.quota_ok(rec, guard), (True, None))
        low_5h = {"buckets": {"claude-5h": {"remaining_fraction": 0.19}, "claude-weekly": {"remaining_fraction": 0.50}}}
        self.assertFalse(claude_port.quota_ok(low_5h, guard)[0])
        low_wk = {"buckets": {"claude-5h": {"remaining_fraction": 0.50}, "claude-weekly": {"remaining_fraction": 0.04}}}
        self.assertFalse(claude_port.quota_ok(low_wk, guard)[0])

    def test_wait_for_quota_5h_and_weekly_and_cache_creation_delta(self):
        cfg = claude_port.load_config()
        q_5h_low = {"buckets": {"claude-5h": {"remaining_fraction": 0.18}, "claude-weekly": {"remaining_fraction": 0.15}}}
        q_wk_low = {"buckets": {"claude-5h": {"remaining_fraction": 0.18}, "claude-weekly": {"remaining_fraction": 0.04}}}
        q_ok = {"buckets": {"claude-5h": {"remaining_fraction": 1.0}, "claude-weekly": {"remaining_fraction": 0.15}}}
        seq = iter([
            (q_5h_low, False, "claude-5h low"),
            (q_ok, True, None),
        ])
        now = [100.0]

        def fake_sleep(dt):
            now[0] += dt

        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(claude_port, "quota_check", side_effect=lambda _c: next(seq)), \
             mock.patch.object(claude_port, "sync_token") as sync_mock:
            rec, info = ms_run.wait_for_quota(cfg, claude_port, out_dir=d, box="box1", token_file="/tok",
                                              poll_s=60, sleep=fake_sleep, clock=lambda: now[0])
        self.assertEqual(rec, q_ok)
        self.assertTrue(info["crossed_5h_wait"])
        self.assertFalse(info["crossed_weekly_wait"])
        self.assertEqual(info["seconds"], 60.0)
        sync_mock.assert_called_once_with(cfg, "box1", "/tok")

        cc = ms_run.cache_creation_after_wait(info, [{"usage": {"cache_creation_tokens": 12000}}], 5000)
        self.assertEqual(cc["wait_seconds"], 60.0)
        self.assertEqual(cc["delta_vs_prev_turn"], 7000)
        self.assertIsNone(ms_run.cache_creation_after_wait({"crossed_5h_wait": False}, [{"usage": {}}], 5000))

        seq2 = iter([
            (q_wk_low, False, "claude-weekly low"),
            (q_ok, True, None),
        ])
        with tempfile.TemporaryDirectory() as d, \
             mock.patch.object(claude_port, "quota_check", side_effect=lambda _c: next(seq2)), \
             mock.patch.object(claude_port, "sync_token"):
            def check_flag_and_sleep(dt):
                self.assertTrue((Path(d) / "WAITING_WEEKLY_RESET.txt").is_file())
                now[0] += dt
            _, info2 = ms_run.wait_for_quota(cfg, claude_port, out_dir=d, box="box1", token_file="/tok",
                                             poll_s=30, sleep=check_flag_and_sleep, clock=lambda: now[0])
            self.assertFalse((Path(d) / "WAITING_WEEKLY_RESET.txt").exists())
        self.assertTrue(info2["crossed_weekly_wait"])

    def test_sync_token_sets_ownership_and_mode(self):
        cfg = claude_port.load_config()
        with mock.patch.object(sandbox, "copy_in") as cp, mock.patch.object(sandbox, "must_root") as mr:
            claude_port.sync_token(cfg, "box1", "/tok")
        cp.assert_called_once_with("box1", "/tok", "/home/agent/.claude/.credentials.json", "claude token copy")
        mr.assert_called_once()
        self.assertIn("chmod 600 /home/agent/.claude/.credentials.json", mr.call_args.args[1])


class StreamAndPortTests(unittest.TestCase):
    def test_args_include_effort_disallowed_and_resume(self):
        agent = claude_port.load_config()["agent"]
        a0 = claude_port.claude_args(agent)
        self.assertIn("--effort", a0)
        self.assertIn("medium", a0)
        self.assertIn("--disallowedTools", a0)
        self.assertNotIn("--resume", a0)
        a1 = claude_port.claude_args(agent, conversation_id="sess-123")
        self.assertEqual(a1[-2:], ["--resume", "sess-123"])

    def test_parse_stream_normal_and_partial(self):
        lines = "\n".join([
            json.dumps({"type": "system", "subtype": "init", "session_id": "s1", "model": "claude-sonnet-5-5-2026"}),
            json.dumps({"type": "assistant", "session_id": "s1", "message": {
                "id": "m1",
                "content": [{"type": "tool_use", "name": "Bash"}],
                "usage": {"input_tokens": 100, "cache_creation_input_tokens": 20, "cache_read_input_tokens": 300,
                          "output_tokens": 40, "output_tokens_details": {"thinking_tokens": 10}},
            }}),
            json.dumps({"type": "rate_limit_event", "session_id": "s1", "rate_limit_info": {
                "rateLimitType": "five_hour", "status": "allowed", "utilization": 0.48, "resetsAt": 12345}}),
            json.dumps({"type": "result", "subtype": "success", "is_error": False, "session_id": "s1",
                        "result": "done", "total_cost_usd": 0.05,
                        "usage": {"input_tokens": 100, "cache_creation_input_tokens": 20, "cache_read_input_tokens": 300,
                                  "output_tokens": 40, "output_tokens_details": {"thinking_tokens": 10}},
                        "modelUsage": {"claude-sonnet-5-5-2026": {"inputTokens": 100}}}),
        ])
        p = claude_port.parse_stream(lines)
        self.assertTrue(p["complete"])
        self.assertEqual(p["conversation_id"], "s1")
        self.assertEqual(p["usage"]["input_tokens"], 120)
        self.assertEqual(p["usage"]["cache_read_tokens"], 300)
        self.assertEqual(p["usage"]["output_tokens"], 40)
        self.assertEqual(p["usage"]["thinking_tokens"], 10)
        self.assertEqual(p["rate_limits"]["five_hour"]["utilization"], 0.48)
        self.assertFalse(p["usage"]["partial"])

        partial = claude_port.parse_stream(lines.splitlines()[0] + "\n" + lines.splitlines()[1])
        self.assertFalse(partial["complete"])
        self.assertTrue(partial["usage"]["partial"])
        self.assertEqual(partial["usage"]["input_tokens"], 120)

    def test_claude_port_start_and_resume_and_error_cases(self):
        cfg = claude_port.load_config()
        events = [
            {"type": "system", "subtype": "init", "session_id": "sid-abc", "model": "claude-sonnet-5-5-2026"},
            {"type": "assistant", "session_id": "sid-abc", "message": {
                "id": "m1", "content": [{"type": "tool_use", "name": "Read"}],
                "usage": {"input_tokens": 10, "cache_creation_input_tokens": 5, "cache_read_input_tokens": 0,
                          "output_tokens": 4, "output_tokens_details": {"thinking_tokens": 1}}}},
            {"type": "result", "subtype": "success", "is_error": False, "session_id": "sid-abc",
             "result": "ok", "total_cost_usd": 0.0,
             "usage": {"input_tokens": 10, "cache_creation_input_tokens": 5, "cache_read_input_tokens": 0,
                       "output_tokens": 4, "output_tokens_details": {"thinking_tokens": 1}},
             "modelUsage": {"claude-sonnet-5-5-2026": {"inputTokens": 10}}},
        ]
        ndjson = "\n".join(json.dumps(e) for e in events) + "\n"
        with tempfile.TemporaryDirectory() as d:
            port = claude_port.ClaudePort(cfg, "box1", lambda n: Path(d) / f"t{n}.jsonl", "demo", fake=True)
            with mock.patch.object(sandbox, "sh", return_value=(0, ndjson)) as sh_mock:
                t1 = port.start("step 1", 600)
                t2 = port.send("step 2", 600)
            self.assertTrue(t1.ok)
            self.assertEqual(t1.model, "claude-sonnet-5-5")
            self.assertEqual(t1.conversation_id, "sid-abc")
            self.assertTrue(t2.ok)
            self.assertIn("--resume", sh_mock.call_args_list[1].args[0])

            # 禁止ツール使用は失敗にする
            bad_ev = list(events)
            bad_ev[1] = {"type": "assistant", "session_id": "sid-abc", "message": {
                "id": "m2", "content": [{"type": "tool_use", "name": "WebSearch"}], "usage": {}}}
            with mock.patch.object(sandbox, "sh", return_value=(0, "\n".join(json.dumps(e) for e in bad_ev))):
                t3 = port.send("step 3", 600)
            self.assertFalse(t3.ok)
            self.assertIn("disallowed tool ran", t3.note)

            # TimeoutExpired（system/init 後の打ち切り）は hard timeout と stop_user を記録する
            with mock.patch.object(sandbox, "sh", side_effect=subprocess.TimeoutExpired("claude", 10, output=json.dumps(events[0]) + "\n")), \
                 mock.patch.object(sandbox, "stop_user", return_value=0) as stop_mock:
                t4 = port.send("step 4", 600)
            self.assertFalse(t4.ok)
            self.assertIn("timeout: hard", t4.note)
            stop_mock.assert_called_once()

    def test_fake_claude_script_runs_and_parses(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "fake_claude.py"
            p.write_text(claude_port.FAKE_CLAUDE, encoding="utf-8")
            res = subprocess.run([sys.executable, str(p), "--model", "claude-sonnet-5-5"],
                                 input="hello", capture_output=True, text=True, cwd=d, timeout=20)
            self.assertEqual(res.returncode, 0)
            parsed = claude_port.parse_stream(res.stdout)
            self.assertTrue(parsed["complete"])
            self.assertIn("claude-sonnet-5-5", parsed["model_usage"])
            self.assertTrue((Path(d) / "FAKE_CLAUDE_NOTES.txt").is_file())


if __name__ == "__main__":
    unittest.main()
