"""段 2a の記録の再生（S3b 設計案 §5-1）：実装役のターン無しで、汎用の第 1 関門と、台帳と第 2 関門を、S3a の成果物と
dev の正解の状態に当てる。

    python -m harness.ms_replay run --task <名前> --out <置き場> --s3a <S3a の走りの置き場> --oracle <正解の通しの置き場>
        [--steps 1,5] [--first-gate] [--second-gate --ledger-dir <固めた台帳>] [--fake [--fake-second-fail 2]]
        [--bad-steps 1-8] [--wait-5h 0.10] [--reuse-second <前の走りの置き場>]

- 検証役を呼ぶ前ごとに、ms_run と同じ利用枠の決まり（週が安全弁を切れば止め、5 時間の枠が待ちの線を切れば reset まで待つ）と
  run_tokens（検証役のトークン）を照らし、呼んだ前後の利用枠の読みを段の記録に残す
- --reuse-second：前の走りの置き場に sg_s<k>/checks.json がある段は、検証役を呼ばずにその出力（検査とファイル）を使い直す
  （受け入れの規則と当て方は同じ。ハーネスの直しの後に、払った検証役の出力を利用枠 0 で当て直す）

- 段の環境は走りと同じ順に作る：課題のイメージのコンテナで、段ごとに workdir を重ねて setup.sh を走らせる（setup_net の課題
  だけ、その間だけ bridge）。選んだ段（--steps。既定は全段）だけを当てる
- 段 k の頭は「前の段の成果物（k=1 は課題のイメージの /app）＋段 k の workdir」。S3a の頭と正解の頭を別に作り、差の読み
  （第 1 関門の pyflakes_diff・群 1 の pytest）と第 2 関門の $HEAD_ROOT に使う
- 第 2 関門：S3a の段 k の成果物を「第 1 関門を初めて通った状態」とみなして検証役を 1 回呼び（ms_second.SecondGate。--fake は
  偽物）、固めた検査を (1) S3a の成果物（見抜き）・(2) 同じ段の正解の状態（誤った押し返し）・(3) 前の段で固めた検査を今の
  段の正解の状態（段をまたぐ誤報）に当てる。(1)〜(3) はトークン 0
- 正解は誤った押し返しの割合と上限の確認にだけ使い、検査を 1 本ずつ選ばない（記憶の照らしの 1）
- S1〜S3a の成果物の tar は、課題の WORKSPACE_HANDOFF.md を除いていた（引き継ぎのファイルの名の衝突。2026-11-27 に直した）。
  その tar を当てるときは、段の workdir の版を戻して記録する（段の中の追記は戻らない。限界として記録）
- 要約は config/ms_run.json の lines（誤った押し返し・見抜き）に照らす。見抜きは段（パッチ）の単位：--bad-steps の段の
  うち、受け入れた検査が S3a の成果物で落ち、同じ検査が正解の状態で通る段の割合（区別できた見抜き）を主にする
"""
import argparse
import json
import os
import re
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import exitcode  # noqa: E402
import ms_ledger  # noqa: E402
import ms_run  # noqa: E402
import ms_second  # noqa: E402
import sandbox  # noqa: E402
from ms_adapter import WORKDIR, InfraError, MsAdapter  # noqa: E402

OLD_EXCLUDED = ("WORKSPACE_HANDOFF.md",)   # S1〜S3a の成果物の tar が除いていた、課題のファイルの名


def put_app(adapter, tar_path):
    """/app を tar の中身に入れ替え、実装役の uid に渡す。"""
    script = f"find {WORKDIR} -mindepth 1 -delete && tar -C {WORKDIR} -xf -"
    if int(adapter.sbx["uid"]) != 0:
        script += f" && chown -R {adapter.sbx['uid']}:{adapter.sbx['uid']} {WORKDIR}"
    code, _, err = adapter._exec(["bash", "-c", script], user=0, timeout=1800, input_bytes=Path(tar_path).read_bytes())
    if code != 0:
        raise InfraError(f"/app の入れ替えが落ちた (rc={code}): {err.decode('utf-8', 'replace')[-200:]}")


def overlay(box, step, sbx):
    wd = Path(step["dir"]) / "workdir"
    if wd.is_dir():
        sandbox.must(["docker", "cp", f"{wd}/.", f"{box}:{WORKDIR}/"], "workdir copy")
    ms_run.give_app(box, sbx)


def restore_task_files(adapter, step, tar_path):
    """古い成果物の tar が除いていた課題のファイルを、段の workdir の版で戻す。戻した名を返す。"""
    import tarfile
    with tarfile.open(tar_path) as tf:
        names = {m.name.removeprefix("./") for m in tf.getmembers()}
    back = []
    for n in OLD_EXCLUDED:
        src = Path(step["dir"]) / "workdir" / n
        if n not in names and src.is_file():
            sandbox.must(["docker", "cp", str(src), f"{adapter.box}:{WORKDIR}/{n}"], "task file restore")
            back.append(n)
    if back:
        ms_run.give_app(adapter.box, adapter.sbx)
    return back


def digest(results):
    return [{"id": r.id, "status": r.status, "errors": r.errors[:5], "summary": r.summary[:200]} for r in results]


def failing(results):
    return sorted(r.id for r in results if r.status != core.PASS)


def summarize(steps_rec, lines, bad_steps):
    """段の記録 → 線に照らした要約。"""
    sel = [s for s in steps_rec if s.get("second")]
    fp = [s["k"] for s in sel if s["second"]["oracle_fail"]]
    cross = [s["k"] for s in sel if s["second"].get("cross_oracle_fail")]
    bad = [k for k in (bad_steps or []) if any(s["k"] == k for s in sel)]
    caught = [s["k"] for s in sel if s["k"] in bad and s["second"]["s3a_fail"]]
    discr = [s["k"] for s in sel if s["k"] in bad and (set(s["second"]["s3a_fail"]) - set(s["second"]["oracle_fail"]))]
    first = [s for s in steps_rec if s.get("first_gate")]
    return {"steps": len(steps_rec), "second_steps": len(sel),
            "second_false_pushback_steps": fp, "line_false_pushback_max": lines.get("second_false_pushback_max_steps"),
            "cross_step_false_alarm_steps": cross,
            "bad_steps": bad, "caught_steps": caught, "discriminating_steps": discr,
            "recall_step": round(len(discr) / len(bad), 3) if bad else None, "line_recall_min": lines.get("recall_min"),
            "first_gate_s3a_fail_steps": [s["k"] for s in first if s["first_gate"]["s3a_fail"]],
            "first_gate_oracle_fail_steps": [s["k"] for s in first if s["first_gate"]["oracle_fail"]],
            "admitted": sum(len(s["second"]["admitted"]) for s in sel),
            "verifier_tokens": sum(s["second"].get("tokens", 0) for s in sel),
            "verifier_used_pt": round(sum((s["second"].get("quota") or {}).get("used_pt") or 0 for s in sel), 3)}


def replay(cfg, task, out_dir, s3a_dir, oracle_dir, *, steps=None, first_gate=True, second_gate=False, ledger_dir=None,
           fake=False, fake_second_fail=(), token_file=None, bad_steps=None, wait_5h=None, reuse_second=None):
    ms_run.require_dev(cfg, task)
    if second_gate and not ledger_dir:
        raise RuntimeError("--second-gate は固めた台帳（--ledger-dir）が要る")
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise RuntimeError(f"置き場がすでにある: {out_dir}")
    out_dir.mkdir(parents=True)
    sbx, net, ms = cfg["sandbox"], cfg["network"], cfg["ms"]
    cap = int(ms["mem_cap_mb"])
    wait_5h = float(ms.get("quota_wait_5h", 0.10) if wait_5h is None else wait_5h)
    t = ms_run.read_task(cfg, task)
    want = set(steps or range(1, len(t["steps"]) + 1))
    setup_net = task in ms.get("setup_net", [])
    prefix = f"msr-{re.sub(r'[^a-z0-9]', '-', task)[:24]}-{os.getpid()}"
    rec = {"task": task, "fake": fake, "steps_selected": sorted(want), "first_gate": first_gate, "second_gate": second_gate,
           "ledger_dir": str(ledger_dir) if ledger_dir else None, "s3a": str(s3a_dir), "oracle": str(oracle_dir),
           "settings_lock": ms_run.settings_lock(cfg), "wait_5h": wait_5h, "reuse_second": reuse_second, "steps": []}
    box, t0 = None, time.time()
    try:
        image = ms_run.image_tag(task, "env")
        rec["image_id"] = ms_run.check_image(image, ms["dev_tasks"][task])
        rec["egress"] = sandbox.ensure_egress(net)
        lim = ms_run.limits(t["cpus"], t["memory_mb"], cap)
        box = sandbox.start(net, sbx, image, f"{prefix}-env", extra=lim)
        ms_run.give_root_paths(box, sbx, image)
        adapter = MsAdapter(box, sbx, out_dir, pyflakes_cmd=ms.get("pyflakes"), check_timeout_s=ms.get("check_timeout_s", 300),
                            art_exclude=t["exclude"], keep_head=second_gate, skip_dirs=ms["gate"].get("skip_dirs", ()))
        initial = out_dir / "initial_app.tar"
        adapter._tar(initial, t["exclude"])
        sg = None
        if second_gate:
            sg = ms_second.SecondGate(cfg, box, adapter, out_dir, net=net, limits=lim, token_file=token_file, fake=fake,
                                      fake_fail=fake_second_fail, prefix=prefix, reuse=reuse_second)
        stack, prev_s3a, prev_oracle = [], initial, initial
        for k, step in enumerate(t["steps"], 1):
            if k > max(want):
                break
            s3a_tar, oracle_tar = Path(s3a_dir) / f"s{k}_art.tar", Path(oracle_dir) / f"s{k}_art.tar"
            put_app(adapter, prev_s3a)
            s = {"k": k, "name": step["name"], "selected": k in want}
            s["setup"] = ms_run.overlay_and_setup(box, step, net, setup_net, out_dir, k, sbx)
            if k in want:
                adapter.unit, adapter.k = step["name"], k
                plan = ms_run.plan_gate(cfg, adapter)
                checks, build_ids = ms_run.gate_checks(plan), plan.build_ids()
                s["gate_plan"] = {"rows": plan.rows, "checks": [c.id for c in checks], "notes": plan.notes}
                adapter.timeout = int(ms.get("check_timeout_s", 300))
                adapter.begin_unit(step["name"], checks)
                s["head_build"], adapter.timeout = ms_run.head_build(adapter, [c for c in checks if c.id in build_ids], cfg)
                put_app(adapter, s3a_tar)
                s["restored_s3a"] = restore_task_files(adapter, step, s3a_tar)
                fg = {}
                if first_gate:
                    fg["s3a"] = digest(adapter.verify(checks))
                frozen = []
                if second_gate:
                    stop, why = ms_run.run_limit(ms["limits"], ms_run.run_tokens(sg.records), time.time() - t0)
                    q, ok, why = ({}, False, why) if stop else ms_run.quota_head(cfg, wait_5h, fake)
                    if not ok:
                        s["stopped"] = rec["stopped"] = why
                        rec["steps"].append(s)
                        break
                    doc = ms_ledger.load(ledger_dir, k, step["name"], step["instruction"])
                    ledger = ms_ledger.to_core(doc, checks, build_ids)
                    sg.set_unit(k, step, doc)
                    n_rec = len(sg.records)
                    frozen = core._freeze(sg.prepare(ledger, checks), step["name"], {c.id for c in checks})
                    ms_run.quota_tail(q)
                    res_s3a = adapter.verify(frozen) if frozen else []
                    s["second"] = {"admitted": [c.id for c in frozen], "s3a": digest(res_s3a), "s3a_fail": failing(res_s3a),
                                   "tokens": ms_run.run_tokens(sg.records[n_rec:]), "quota": q,
                                   "log": [e for e in sg.log if e["k"] == k]}
                # 正解の頭（前の段の正解の成果物＋段の workdir）と、正解の状態
                put_app(adapter, prev_oracle)
                overlay(box, step, sbx)
                adapter.begin_unit(step["name"], checks)
                put_app(adapter, oracle_tar)
                s["restored_oracle"] = restore_task_files(adapter, step, oracle_tar)
                if first_gate:
                    fg["oracle"] = digest(adapter.verify(checks))
                    s["first_gate"] = {"s3a_fail": [d["id"] for d in fg["s3a"] if d["status"] != core.PASS],
                                       "oracle_fail": [d["id"] for d in fg["oracle"] if d["status"] != core.PASS],
                                       "detail": fg}
                if second_gate:
                    res_o = adapter.verify(frozen) if frozen else []
                    s["second"].update(oracle=digest(res_o), oracle_fail=failing(res_o))
                    if stack:
                        res_x = adapter.verify(stack)
                        s["second"].update(cross_oracle=digest(res_x), cross_oracle_fail=failing(res_x))
                    stack += frozen
            rec["steps"].append(s)
            prev_s3a, prev_oracle = s3a_tar, oracle_tar
            (out_dir / "replay.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        rec["summary"] = summarize(rec["steps"], ms.get("lines") or {}, bad_steps)
        rec["adapter_notes"] = adapter.notes
        rec["seconds"] = round(time.time() - t0, 1)
    finally:
        if box:
            sandbox.remove(box)
        rec["boxes_left"] = sandbox.boxes_left(prefix)
        (out_dir / "replay.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    return rec


def main(argv=None):
    signal.signal(signal.SIGTERM, ms_run.on_term)
    ap = argparse.ArgumentParser(description="段 2a の記録の再生（S3b）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--task", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--s3a", required=True, help="S3a の走りの置き場（s<k>_art.tar）")
    r.add_argument("--oracle", required=True, help="正解の通しの置き場（s<k>_art.tar）")
    r.add_argument("--steps", default=None, help="当てる段（例 1,5 や 1-10）。既定は全段")
    r.add_argument("--first-gate", action="store_true")
    r.add_argument("--second-gate", action="store_true")
    r.add_argument("--ledger-dir", default=None)
    r.add_argument("--fake", action="store_true", help="偽物の検証役（利用枠 0）")
    r.add_argument("--fake-second-fail", default=None)
    r.add_argument("--bad-steps", default=None, help="S3a で ①〜③ の落ちがあった段（見抜きの分母）")
    r.add_argument("--token", default=None)
    r.add_argument("--allow-draft-settings", action="store_true")
    r.add_argument("--wait-5h", type=float, default=None, help="5 時間の枠の待ちの線（既定は config の quota_wait_5h）")
    r.add_argument("--reuse-second", default=None, help="前の走りの置き場（sg_s<k>/checks.json のある段は検証役を呼ばない）")
    args = ap.parse_args(argv)
    cfg = ms_run.load_config()
    if args.second_gate:
        ms_run.check_draft(cfg, args.fake, args.allow_draft_settings)
    token = None if args.fake or not args.second_gate else Path(args.token or cfg["agent"]["token"])
    if token is not None and not token.is_file():
        raise RuntimeError(f"認証のトークンが無い: {token}")
    rec = replay(cfg, args.task, args.out, args.s3a, args.oracle, steps=ms_ledger.parse_steps(args.steps),
                 first_gate=args.first_gate, second_gate=args.second_gate, ledger_dir=args.ledger_dir, fake=args.fake,
                 fake_second_fail=ms_ledger.parse_steps(args.fake_second_fail) or (), token_file=token,
                 bad_steps=ms_ledger.parse_steps(args.bad_steps), wait_5h=args.wait_5h, reuse_second=args.reuse_second)
    for s in rec["steps"]:
        if s["selected"]:
            print(f"s{s['k']} first_gate={s.get('first_gate', {}).get('s3a_fail')}/{s.get('first_gate', {}).get('oracle_fail')} "
                  f"second={json.dumps({x: s['second'].get(x) for x in ('admitted', 's3a_fail', 'oracle_fail', 'cross_oracle_fail')}) if s.get('second') else None}")
    print("summary", json.dumps(rec.get("summary"), ensure_ascii=False), "boxes_left", rec["boxes_left"],
          "stopped", rec.get("stopped"))
    return 0


if __name__ == "__main__":
    sys.exit(exitcode.normalized(main))
