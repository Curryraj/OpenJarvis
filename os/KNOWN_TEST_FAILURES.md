# Known test failures

Snapshot so "is the suite green?" stops being ambiguous. **These fail on this machine
before any of our changes** — verified by stashing local work and re-running. Treat a run
as clean when the failures match this list. Anything *not* here is a real regression.

**Baseline: 2026-07-27**, branch `update/v1.0.3`, Windows 11 / Python 3.11.

```bash
# The scope this list covers
uv run pytest tests/agents tests/cli tests/tools -q --tb=no
# Expected: 51 failed, ~1586 passed
```

> `tests/server` is deliberately excluded — something in it hangs on this machine rather
> than failing, so it can't be counted. Run the specific server files you touched instead
> (e.g. `tests/server/test_deep_research_tools_wiring.py`).

## Why each group fails — none are our code

| Count | Group | Cause |
|---|---|---|
| ~30 | `tests/tools/test_browser.py` | Playwright/browser fixtures; environment-dependent |
| ~10 | `tests/tools/test_file_read.py`, `test_file_write.py` | Assume POSIX paths/permissions; the file tools' sandbox default differs on Windows |
| 4 | `tests/cli/test_memory_cmd.py` | Needs a populated FAISS store; ours is rebuilt nightly from the vault |
| 2 | `tests/cli/test_ask_context.py` | Same memory-backend assumption |
| 1 | `tests/cli/test_cli.py::test_importing_cli_does_not_import_numpy` | Regressed by having `memory-faiss` extras installed — numpy is present, so the import-weight assertion fails |
| 1 | `tests/tools/test_web_search.py::test_execute_no_api_key` | Makes a **real network call** to mojeek.com; fails without egress |
| 1 | `tests/cli/test_scan.py` | Environment-dependent scan subset |
| 1 | `tests/cli/test_serve_single_build.py` | Pre-existing executor-attrs assertion |
| 2 | `tests/agents/test_loop_guard.py`, `test_rlm.py` | Pre-existing |

## How to check for a real regression

Don't eyeball the count — diff against the baseline:

```bash
uv run pytest tests/agents tests/cli tests/tools -q --tb=no \
  | grep '^FAILED' | sed 's/FAILED //;s/ - .*//' | sort > /tmp/now.txt
# then compare /tmp/now.txt against the list below
```

Better, when you changed source: stash your work, run the same command, and diff the two
outputs. That is how every "is this mine?" question in this repo has actually been settled —
a count alone hides a swap (one fixed, one broken).

## The list

```
tests/agents/test_loop_guard.py::TestLoopGuard::test_identical_calls_blocked
tests/agents/test_rlm.py::TestRLMDirectToolBridge::test_root_repl_can_use_bounded_read_helper
tests/cli/test_ask_context.py::test_get_memory_backend_returns_backend_even_when_empty
tests/cli/test_ask_context.py::test_get_memory_backend_returns_backend_with_docs
tests/cli/test_cli.py::TestStartupResilience::test_importing_cli_does_not_import_numpy
tests/cli/test_memory_cmd.py::test_memory_index_file
tests/cli/test_memory_cmd.py::test_memory_search_no_results
tests/cli/test_memory_cmd.py::test_memory_search_returns_results
tests/cli/test_memory_cmd.py::test_memory_stats_shows_count
tests/cli/test_scan.py::TestRunQuick::test_run_quick_returns_subset
tests/cli/test_serve_single_build.py::test_executor_receives_required_system_attrs
tests/tools/test_browser.py  (all tests in this file)
tests/tools/test_file_read.py::TestFileReadTool::test_allows_normal_py_files
tests/tools/test_file_read.py::TestFileReadTool::test_max_lines
tests/tools/test_file_read.py::TestFileReadTool::test_read_file
tests/tools/test_file_write.py  (all tests in this file)
tests/tools/test_web_search.py::TestWebSearchTool::test_execute_no_api_key
```

## Fixed by us (no longer failing)

- `tests/cli/test_daemon_cmd.py` — was crashing with `WinError 87`; now 12/12.
  Upstreamed as open-jarvis/OpenJarvis#681.
