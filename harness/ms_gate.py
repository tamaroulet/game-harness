"""汎用の第 1 関門（設計 §4-2 の 1〜4・S3b 設計案 §4）：課題の名前でなく、単位の頭のコンテナの /app にあるビルドの印から
検査の命令を決める。harness/ms_run.py が段の頭ごとに使う。

決まり（config/ms_run.json の gate）：
- 印の行（rows）は表で持つ。go.mod・Cargo.toml・CMakeLists.txt・pom.xml・build.gradle・Python（pyproject.toml・setup.py・
  setup.cfg）は、当たる行をすべて使う（混在の課題）。ルートの Makefile と configure（autotools）とスクリプトの構文の検査は、
  言語の行が 1 つも当たらないときだけ使う（Go や Python の木の便利な Makefile を走らせないため）
- 印はまず /app の頭で探し、無ければ深さ max_depth まで（skip_dirs を除く）探して、いちばん浅いものの場所で走らせる
  （ソースがイメージの中の下の階層にある課題）。下の階層の行では、変わったテストの検査（{changed_dirs:…}）を外して記録する
- .py のある木には pyflakes_diff（未定義の名と構文の誤りの新しい検出だけ）を足す。pytest は Python の行だけで、作業場の
  Python に pytest が無ければその単位では外して記録する（infra で段を止めない）
- ビルドとテストのコンパイル（build: true の検査）は差で読まない（指示書がビルドの通る木を求めるため）。単位の頭で 1 回
  走らせて秒を測り、検査の時間の上限を「頭の秒 × factor」（min_s〜max_s）にする（S3a 報告 §4）
- 関門は /app を変えない：ビルドの出力は道具が許す所では /app の外（Go のキャッシュ・CARGO_TARGET_DIR・cmake -B）に出し、
  許さない道具（maven・gradle・make）は kind cmd_copy（/app の写しで走らせ、走らせた後に消す）にする
- 公式のテストは使わない。dev に無い行（cargo・cmake・maven・gradle・make・スクリプト）は、命令の組み立てと印の見分けを
  単体テストで確認するまでで、実際のコンテナでの確認は S3c の利用枠 0（0b）で行う（操縦士の裁定 2026-11-27）
"""
import re
import shlex
from dataclasses import dataclass, field

LANG_ROWS = ("go", "python", "cargo", "cmake", "maven", "gradle")
FALLBACK_ROWS = ("make", "autotools", "scripts")
CMAKE_KEEP_TYPES = ("BOOL", "STRING")
CMAKE_KEEP_PREFIX = ("CMAKE_BUILD_TYPE", "CMAKE_CXX_STANDARD", "CMAKE_C_STANDARD")


@dataclass
class Plan:
    """単位の頭で決めた第 1 関門：検査の dict の並び（id・kind・target・required・build）と、当たった行と記録。"""
    checks: list
    rows: list
    notes: list = field(default_factory=list)

    def build_ids(self):
        return [c["id"] for c in self.checks if c.get("build")]


def marker_dirs(paths, markers, max_depth, skip_dirs):
    """ファイルの一覧（/app からの相対パス）から、印のファイルがあるディレクトリ（"" は頭）を浅い順に返す。"""
    found = set()
    for p in paths:
        parts = p.split("/")
        if parts[-1] not in markers or len(parts) - 1 > max_depth:
            continue
        if any(d in skip_dirs for d in parts[:-1]):
            continue
        found.add("/".join(parts[:-1]))
    return sorted(found, key=lambda d: (d.count("/") + (1 if d else 0), d))


def in_dir(sub, argv):
    """下の階層 sub で argv を走らせる形（sh -c 'cd sub && …'）。頭（""）ならそのまま。"""
    if not sub:
        return list(argv)
    return ["sh", "-c", f"cd {shlex.quote(sub)} && {shlex.join(argv)}"]


def cmake_cache_args(text):
    """既存のビルドのフォルダの CMakeCache.txt から、課題の作者が選んだ設定（BOOL・STRING の利用者の設定と、
    CMAKE_BUILD_TYPE などの少数）を -D の並びにする。INTERNAL・STATIC・パスの値・CMAKE_ の内部の値は持ち込まない。"""
    out = []
    for line in (text or "").splitlines():
        m = re.match(r"^([A-Za-z0-9_.+-]+):([A-Z]+)=(.*)$", line.strip())
        if not m:
            continue
        name, typ, value = m.groups()
        if typ not in CMAKE_KEEP_TYPES or "/" in value:
            continue
        if name.startswith("CMAKE_") and name not in CMAKE_KEEP_PREFIX:
            continue
        if name.endswith("_DIR") or name.startswith("FETCHCONTENT_"):
            continue
        out.append(f"-D{name}={value}")
    return out


def plan(cfg_gate, paths, *, has_pytest=True, cmake_caches=None):
    """単位の頭の /app のファイルの一覧から第 1 関門を決める。cmake_caches は {ビルドのフォルダ: CMakeCache.txt の中身}
    （呼ぶ側がコンテナから読む）。返すのは Plan。"""
    rows_cfg = {r["id"]: r for r in cfg_gate["rows"]}
    depth, skip = int(cfg_gate.get("max_depth", 2)), set(cfg_gate.get("skip_dirs", []))
    checks, rows, notes = [], [], []

    def add(row_id, sub):
        row = rows_cfg[row_id]
        rows.append({"row": row_id, "dir": sub})
        for d in row["checks"]:
            if d["kind"] == "pytest" and not has_pytest:
                notes.append({"row": row_id, "dropped": d["id"], "why": "pytest is not available in the workspace Python"})
                continue
            target = list(d.get("target") or [])
            if sub and any(re.fullmatch(r"\{(changed|changed_dirs):.+\}", t) for t in target):
                notes.append({"row": row_id, "dropped": d["id"], "why": f"marker below the top ({sub}); changed-path "
                                                                          "checks run only at the top"})
                continue
            if sub and d["kind"] in ("cmd", "cmd_copy"):
                target = in_dir(sub, target)
            checks.append({"id": f"{row_id}_{d['id']}", "kind": d["kind"], "target": target,
                           "required": bool(d.get("required", True)), "build": bool(d.get("build"))})

    for row_id in LANG_ROWS:
        if row_id not in rows_cfg:
            continue
        dirs = marker_dirs(paths, set(rows_cfg[row_id]["markers"]), 0, skip)
        if not dirs and row_id != "python":
            dirs = marker_dirs(paths, set(rows_cfg[row_id]["markers"]), depth, skip)[:1]
        if dirs:
            add(row_id, dirs[0])
    if rows and any(r["row"] == "cmake" for r in rows) and cmake_caches:
        build_dir, text = sorted(cmake_caches.items())[0]
        extra = cmake_cache_args(text)
        for c in checks:
            if c["id"].startswith("cmake_") and c["build"] and extra:
                c["target"] = [t.replace("{cmake_cache_args}", " ".join(shlex.quote(a) for a in extra)) for t in c["target"]]
        notes.append({"row": "cmake", "existing_build_dir": build_dir, "cache_args": len(extra)})
    for c in checks:
        c["target"] = [t.replace("{cmake_cache_args}", "") for t in c["target"]]
    if not rows:
        top = set(p for p in paths if "/" not in p)
        if top & set(rows_cfg.get("make", {}).get("markers", [])):
            add("make", "")
        elif top & set(rows_cfg.get("autotools", {}).get("markers", [])):
            add("autotools", "")
        if "scripts" in rows_cfg:   # スクリプトの拡張子のファイルが木にあるときだけ
            exts = re.findall(r"\{changed:\*(\.\w+)\}", " ".join(t for d in rows_cfg["scripts"]["checks"]
                                                                 for t in d.get("target") or []))
            if any(p.endswith(tuple(exts)) for p in paths):
                add("scripts", "")
    if any(p.endswith(".py") for p in paths):
        checks.insert(0, {"id": "pyflakes", "kind": "pyflakes_diff", "target": [], "required": True, "build": False})
    if not checks:
        notes.append({"why": "no build marker and no .py file: only stacked non-regression checks run"})
    return Plan(checks, rows, notes)


def window_s(cfg_gate, head_seconds):
    """検査の時間の上限：単位の頭で測ったビルドの秒の factor 倍を min_s〜max_s に収める（測れなければ min_s）。"""
    t = cfg_gate.get("timeout") or {}
    lo, hi, f = int(t.get("min_s", 300)), int(t.get("max_s", 1800)), float(t.get("factor", 3))
    secs = [s for s in (head_seconds or []) if isinstance(s, (int, float))]
    if not secs:
        return lo
    return int(min(max(f * max(secs), lo), hi))


def cmake_build_dirs(paths, max_depth=2):
    """既存の CMake のビルドのフォルダ（CMakeCache.txt のあるディレクトリ）。"""
    return sorted({p.rsplit("/", 1)[0] for p in paths if p.endswith("/CMakeCache.txt") and p.count("/") <= max_depth})
