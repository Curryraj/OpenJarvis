# Known test failures

Snapshot so "is the suite green?" stops being ambiguous. **These fail on this machine
before any of our changes** — verified by re-running against unmodified source. Treat a run
as clean when the failures match this list. Anything *not* here is a real regression.

**Baseline: 2026-07-28**, branch `update/v1.0.3`, Windows 11 / Python 3.11,
**with the native `openjarvis_rust` extension built** (see `os/RUST_EXTENSION.md`).

```bash
# The scope this list covers
uv run --extra dev pytest tests/agents tests/cli tests/tools -q --tb=no -p no:randomly
# Expected: 42 failed, ~1591 passed, 15 skipped
```

## What changed on 2026-07-28

Building the Rust extension took the baseline from **51 → 42**. Nine tests that were
recorded here as "pre-existing" were in fact only failing because `openjarvis_rust` was
missing, and now pass:

- `tests/cli/test_memory_cmd.py` — all 4
- `tests/cli/test_ask_context.py` — both
- `tests/cli/test_cli.py::TestStartupResilience::test_importing_cli_does_not_import_numpy`
- `tests/cli/test_serve_single_build.py::test_executor_receives_required_system_attrs`
- `tests/agents/test_loop_guard.py::TestLoopGuard::test_identical_calls_blocked`

Lesson worth keeping: a baseline is only valid for the environment it was taken in. This
one silently absorbed a missing build dependency for a week.

**`tests/server` is no longer excluded.** The previous note claimed something in it hung on
this machine; it does not. It runs in ~23s and is **fully green** (320 passed) as of this
baseline, so regressions there are real:

```bash
uv run --extra dev --with fastapi --with python-multipart pytest tests/server -q
# Expected: 320 passed, 0 failed
```

## Why each group fails — none are our code

| Count | Group | Cause |
|---|---|---|
| 30 | `tests/tools/test_browser.py` | Playwright/browser fixtures; environment-dependent |
| 7 | `tests/tools/test_file_write.py` | Assumes POSIX paths/permissions; the file tools' sandbox default differs on Windows |
| 3 | `tests/tools/test_file_read.py` | Same POSIX assumption |
| 1 | `tests/cli/test_scan.py::TestRunQuick::test_run_quick_returns_subset` | Environment-dependent scan subset |
| 1 | `tests/agents/test_rlm.py::TestRLMDirectToolBridge::test_root_repl_can_use_bounded_read_helper` | Pre-existing |

Two entries from the old list are gone for other reasons:
`tests/tools/test_web_search.py::test_execute_no_api_key` now passes because the
`tools-search` extra is installed, and the memory-backed CLI tests are covered above.

## How to check for a real regression

Don't eyeball the count — diff against the baseline:

```bash
uv run --extra dev pytest tests/agents tests/cli tests/tools -q --tb=no -p no:randomly \
  | grep '^FAILED' | sed 's/FAILED //;s/ - .*//' | sort > /tmp/now.txt
# then compare /tmp/now.txt against the list below
```

Better, when you changed source: check out the pre-change version of just the files you
touched, run the same command, and diff the two outputs:

```bash
git checkout -q HEAD~1 -- <changed files>   # run the suite
git checkout -q HEAD    -- <changed files>  # restore
```

That is how every "is this mine?" question in this repo has actually been settled — a count
alone hides a swap (one fixed, one broken), and identical *names* are the thing to match.

## The list

```
tests/agents/test_rlm.py::TestRLMDirectToolBridge::test_root_repl_can_use_bounded_read_helper
tests/cli/test_scan.py::TestRunQuick::test_run_quick_returns_subset
tests/tools/test_browser.py  (all 30 tests in this file)
tests/tools/test_file_read.py::TestFileReadTool::test_allows_normal_py_files
tests/tools/test_file_read.py::TestFileReadTool::test_max_lines
tests/tools/test_file_read.py::TestFileReadTool::test_read_file
tests/tools/test_file_write.py  (all 7 tests in this file)
```
