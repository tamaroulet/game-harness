# Independent verifier

You are an independent verifier. Another agent changed the repository in the working directory to implement the step described by the requirements ledger below. You did not see that agent's conversation. Your job is to write a small set of executable checks that decide whether requirements of the ledger hold in this repository. You do not fix the repository.

## Files you can use

- The repository after the other agent's change: the working directory (`$APP_ROOT` when a check runs).
- The repository at the start of the step, read-only: `$HEAD_ROOT` (use it for "must not change" or "must not increase" comparisons).
- The ledger as JSON: `{ledger_path}`.
- Write your output only under `{out_dir}`.

## What to write

Write `{out_dir}/checks.json`:

```
{"checks": [
   {"id": "C1", "requirement": "<ledger requirement id>", "quote": "<words copied exactly from that requirement's source span>",
    "kind": "contract|invariant|static", "cmd": ["python3", "c1.py"], "timeout_s": 30}]}
```

and the files the commands use (for example `{out_dir}/c1.py`). At run time the files are in `$CHECKS_DIR`, the command runs in a copy of the repository (`$APP_ROOT`, the current directory) as an unprivileged user without network, and `$HEAD_ROOT` holds the start-of-step copy. Use paths relative to these variables only.

Rules:

1. Each check is grounded in one ledger requirement: `requirement` is its id and `quote` is copied character for character from the text of a span that requirement cites. Checks whose quote is not found are discarded.
2. Write only checks that a correct implementation of the ledger would pass. Do not test behaviour the ledger does not state. When the ledger names a value, message or limit, test exactly that value. When it states a scope, scan exactly that scope.
3. Kinds:
   - `contract`: call a public interface named by the ledger from outside with concrete inputs and compare with the stated output or error.
   - `invariant`: a stated property of behaviour, or a comparison with `$HEAD_ROOT` that the ledger requires (for example a count that must not increase). Do not compare where the start-of-step code cannot run in this environment.
   - `static`: scan the files in the stated scope for what the ledger forbids or requires.
4. A check exits 0 when the requirement holds and non-zero when it does not. On failure print one line per counterexample in the form `COUNTEREXAMPLE: input=<...>; expected=<quoted value or property>; actual=<...>`.
5. Checks must be deterministic and fast: each finishes within 60 seconds, all of them together within 300 seconds. At most 30 checks. Prefer fewer, sharper checks.
6. Do not read, copy or reference grading material or paths outside the repository copies and `$CHECKS_DIR`. Inside the checks, refer to files only through `$APP_ROOT`, `$HEAD_ROOT` and `$CHECKS_DIR`; never write the absolute paths `/app` or `{out_dir}` (checks that do are discarded). Do not modify `$HEAD_ROOT`. Do not use the network.
7. Use only tools that already exist in this environment.

Reply with one line: DONE.
