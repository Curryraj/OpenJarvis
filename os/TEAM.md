# The Team

Your agent roster. **Active** = created and runnable now (`~/.openjarvis/agents.db`).
**Bench** = agent types that ship with OpenJarvis; activate any with `new_agent.py`.

_Ran on local Ollama (`qwen2.5:7b`) through 2026-08-04. **Since 2026-08-05: inference routes through
[[freellmapi]]** (self-hosted free-tier LLM aggregator, `localhost:3001`) — briefly pinned to a fixed
`gpt-oss-120b` while only one provider key existed, then switched to `"auto"` (FreeLLMAPI's own
router, picks the best available model per request) once 5 provider keys (Google/Cerebras/Groq/
GitHub/SambaNova) were confirmed configured — see `openjarvis.md` memory entries 2026-08-05 for the
full history (config.toml changes, the bugs found fixing it, and why). Ollama is still installed
but no longer the default; the qwen2.5:7b-era
debugging notes below are historical and describe behavior on the old engine, not necessarily current._

## Active

| Agent | Type | Role | Tools | Status |
|---|---|---|---|---|
| **CEO** | `orchestrator` | Delegates & assigns — reads a request, picks the right agent, hands off, combines results. **Real delegation**, wired 2026-07-13 via `delegate_to_agent` (see below). **Fixed 2026-07-13:** root cause of unreliable/empty responses was `instruction` being embedded as text in the USER turn instead of the SYSTEM message — with tools attached, qwen2.5:7b/Ollama returned genuinely empty messages (no content, no tool_calls) 100% of the time with that layout, 0% with the identical text as a proper system message. Fixed in `executor.py` — see "Instruction routing fix" below. Verified 3/3 on previously-100%-failing prompts, including real Coder delegation with actual code execution. | `delegate_to_agent`, `memory_search` | idle |
| **second-brain** | `monitor_operative` | Owns the daily knowledge digest; retrieves from your notes + captured facts. **Changed 2026-07-13:** no longer relies on blind auto-injected memory context (see "Memory: on-demand, not auto-injected" below) — now calls `memory_search` itself. | `memory_search` | idle |
| **Researcher** | `deep_research` | Digs your notes + the live web, writes a researched summary. **Changed 2026-07-20:** system-prompt override added — see "Researcher system-prompt override" below. **Fixed 2026-08-05:** two compounding bugs (not deep_research-specific — affects every agent type, just surfaced here first) caused `jarvis agents ask` to silently show a stale unrelated answer on a retry instead of the real one or a failure. See "Retry-loses-message + stale-answer-display fix" below. | `web_search` (primary) + **Playwright browser** (navigate, snapshot, click, find, screenshot) + `memory_search`, `think` | idle — fix verified live (real `web_search` calls now fire; failures show a real error instead of stale content). Note: hit this bug when FreeLLMAPI had only one configured provider (Groq); 5 keys now exist (Google/Cerebras/Groq/GitHub/SambaNova) and `default_model` is `"auto"`, giving real fallover across them. |
| **Coder** | `orchestrator` | Writes, edits, and runs code. Sandboxed to the project dir + `~/.openjarvis/workspace/`. Note: **not** `native_react` — that type's regex-based Thought/Action parsing was unreliable with qwen2.5:7b in testing (silent hallucinated "success" with no tool call on ~1/4 runs); `orchestrator`'s native function-calling mode (same mechanism Researcher uses) was reliable across 3/3 verified runs. | `file_read`, `file_write`, `apply_patch`, `shell_exec`, `code_interpreter`, `repl`, `think`, `memory_search` | idle — verified: write, run, read-modify-write, `git status` via shell_exec, all correct |
| **Assistant** | `simple` | Fast one-shot Q&A, no tools. | — | idle — verified |
| **Monitor** | `monitor_operative` | Watches OpenJarvis's own git log for new commits since its last check. **Dedup fixed 2026-07-13** — see "Monitor dedup fix" below. Checkpoint is now a plain file (`~/.openjarvis/monitor_last_commit.txt`) + a real `git log <hash>..HEAD` range diff, not the shared FAISS store. | `shell_exec`, `think` | idle — dedup mechanism verified correct across 6 trials |

## Claude (claude_code) — the frontier specialist (2026-07-27)

| Agent | Type | Role | Tools | Status |
|---|---|---|---|---|
| **Claude** | `claude_code` | Heavy-lifting coding and analysis. Runs the **real Claude Code harness** (Read/Write/Edit/Bash/Glob/Grep/WebSearch, subagents) via a Node bridge. Delegate hard multi-file work here; keep routine work local. | full Claude Code toolset | **blocked on re-auth** — see below |

**Runs on the subscription, not API credits.** The bridge passes `api_key: ""`, so the Agent SDK falls
back to Claude Code's own credentials. Confirmed by the failure mode: an empty key produces
`401 OAuth access token has expired`, not a missing-credential error. OAuth = subscription.

**It inherits this machine's Claude Code config.** Per the SDK's own docs, `settingSources` omitted
means *all* sources load (`~/.claude/settings.json`, project settings, **CLAUDE.md**), and `skills`
omitted is **not** "skills off" — CLI defaults still apply. So it is not a stripped-down clone; it is
the same harness this repo's owner uses interactively, minus the conversation.

**What it is NOT good for:** anything ambiguous. It is one-shot (stdin → answer, `maxTurns: 30`) and
headless, so it cannot ask a clarifying question or prompt for permission mid-run. Give it briefs that
are complete before they start; anything needing judgement mid-task belongs in an interactive session.

### The runner was dead on arrival — ported 2026-07-27

`claude_code_runner` imported `query` from `@anthropic-ai/claude-code`, pinned `^0.2`. That package is
now the **CLI binary distribution** (2.1.220 ships `bin/claude.exe`, no `main`, no `exports`), so the
import could not resolve at all. `query` moved to `@anthropic-ai/claude-agent-sdk`.

Repointing the dependency was not enough — three further breaks:
1. `query()` returns an **async-iterable** `Query`, not an array of messages. Iterate it; take the
   final answer from the terminal `result` message, not the last text block.
2. `tool_use` and its `tool_result` arrive on **separate turns**, so they must be paired by
   `tool_use_id`. The old code attached each result to the most recent call — wrong whenever tools
   run in parallel.
3. **`dist/` never existed.** It is gitignored and expected to be built at packaging time, so an
   editable/git install had nothing to execute. Added an esbuild script and committed the output.

**To use it:** re-authenticate once (`claude`, then `/login`), then
`uv run jarvis agents ask Claude "..."`, or let the CEO delegate — its roster already lists Claude.

## Instruction routing fix (2026-07-13)

Every managed agent's `config["instruction"]` (its standing role/task text) used to be embedded
as plain text inside the USER turn (`"Standing instruction: {instruction}"`,
`executor.py`). Root-caused via direct Ollama HTTP calls with controlled variables: with function-
calling tools attached, qwen2.5:7b returns a message with **empty content AND no tool_calls**
(~30 completion tokens silently discarded by Ollama's chat template) **100% of the time** when
instructional text lives in the user turn — **0% of the time** with the identical text as a proper
system message. This was the actual dominant cause of CEO's (and any instruction-having managed
agent's) unreliable/empty responses — bigger than the earlier-diagnosed "small-model stalls on
natural phrasing" theory. Fixed: `instruction` (merged with `system_prompt` if both set) now flows
into `agent_kwargs["system_prompt"]` before agent construction; the user-turn `input_text` only
carries the date/tick-note/pending-message scaffolding. Regression tests:
`tests/agents/test_executor_tools.py::test_executor_routes_instruction_through_system_prompt` +
`test_executor_combines_system_prompt_and_instruction`. Also fixed a related bug found in the same
pass: `OrchestratorAgent._run_function_calling` (`orchestrator.py`) built messages without ever
forwarding `self._system_prompt` — only the `structured` mode did — so even a correctly-supplied
`system_prompt` kwarg was silently dropped for CEO/Coder's default function-calling mode.

**Note:** `monitor_operative`-type agents (Monitor, second-brain) build a rich default system
prompt (tool descriptions + strategy + a "retrieve before answering" rule) when `self._system_prompt`
is unset, but use *only* the configured value verbatim when it *is* set — so an agent with both a
custom `instruction` and this type loses that default scaffolding now (previously it always got the
default, since `instruction` never reached `system_prompt` at all). Monitor was re-verified working
correctly despite this; flagging as a known nuance, not a regression severe enough to chase tonight.

## Stall-detection fix (2026-07-13, superseded in importance by the instruction-routing fix above)

Separately, qwen2.5:7b sometimes emits a promissory sentence ("Let me calculate that for you.") as
a *complete* generation (`finish_reason=stop`, no tool_calls, non-empty content) instead of
finishing the work — reproduced ~50% on ambiguous prompts before the instruction-routing fix above
(which turned out to be the bigger factor). Fixed in `orchestrator.py`: `_looks_like_stall()`
detects when content ends with an unfinished promise (anchored to end-of-string, so a real answer
that happens to *open* with "Let me calculate..." isn't flagged) and injects one bounded nudge-and-
retry turn before accepting the response as final. 6/6 resolved in isolated testing. Regression
tests: `tests/agents/test_orchestrator.py::TestOrchestratorStallDetection`.

## Memory: on-demand, not auto-injected (2026-07-13)

Every agent used to get a blind FAISS-retrieval dump auto-injected into **every** turn
(`[agent] context_from_memory` in `config.toml`, gated in `executor.py`) regardless of relevance —
traced to CEO's "sum of first 10 Fibonacci numbers" prompt getting buried under a 13KB dump of an
unrelated git-hash-hallucination debugging note (semantically-nearest-but-irrelevant top-5 FAISS
match). Turned OFF (`context_from_memory = false` in `~/.openjarvis/config.toml`) for all agents;
CEO, second-brain, and Researcher were given the `memory_search` tool so they can pull from the
shared knowledge base on demand instead (same underlying FAISS store — nothing is fragmented, it's
just no longer force-fed every turn). Coder already had `memory_search`; Monitor already had
`memory_retrieve`. Assistant (`simple` type) supports no tools at all, so it simply lost the
auto-inject with no replacement — matches its documented scope ("quick asks that do not need
research"), no action taken.

## Monitor dedup fix (2026-07-13)

Root cause of "sometimes re-reports already-seen commits as new" was structural, not a small-model
quirk: Monitor's checkpoint was written via `memory_store`/read via `memory_retrieve` — i.e. the
shared semantic FAISS store. Two independent problems there: (1) the daily `OpenJarvis-Refresh`
scheduled task (07:45) does `FAISSMemory().clear()` then rebuilds from curated markdown + captured
auto-facts ONLY — Monitor's raw checkpoint documents are neither, so **every single day's refresh
silently deleted Monitor's checkpoint**. (2) Even without the wipe, `memory_retrieve("Monitor last
checked commit")` is a semantic-similarity search across the whole shared store (174+ docs) — tested
directly, it never once surfaced Monitor's own stored checkpoint text, not even querying the literal
commit hash; it returned unrelated Obsidian notes instead. A vector store is the wrong data structure
for exact per-agent state.

**Fix:** Monitor's instruction now uses `shell_exec` (already granted) for a 4-step file-based
checkpoint instead: (1) read `~/.openjarvis/monitor_last_commit.txt` (or detect first-run via a
`NONE` sentinel), (2) `git log <hash>..HEAD --oneline` for a real, exact git range diff instead of
asking the model to eyeball-compare two lists, (3) summarize only if non-empty, (4) always write the
current `git log -1 --format=%H` back to the checkpoint file. Dropped `memory_store`/`memory_retrieve`
from its tools — no longer needed, and a smaller tool list is one less thing to mis-route on.
`memory_search`/`memory_retrieve` were never inherently unsuited to knowledge lookup — the bug was
using them for exact single-value state, not knowledge retrieval.

**Windows gotcha found+fixed along the way:** cmd.exe's `type` builtin rejects forward-slash paths
("The syntax of the command is incorrect") but accepts backslash paths fine — verified directly
before writing the final instruction, not guessed. Also confirmed `%USERPROFILE%` is unusable here:
`shell_exec` runs with a minimal sanitized env (`PATH,HOME,USER,LANG,TERM` only) that doesn't include
it — used the literal absolute path instead.

**Verified:** the file-checkpoint mechanism itself is 100% correct in isolation (scripted, non-agent
test: first-run detection, write, read-back, and range-diff against both a fresh and a stale hash all
gave exactly the right answer). Driven through the real agent across 6 tick-pairs (first-run tick +
immediate follow-up tick): 5/6 correctly recognized nothing was new; one tick skipped the checkpoint
read and re-reported old commits (same class of small-model step-skipping seen elsewhere in this
project, e.g. CEO's autonomous routing) — the mechanism didn't fail, the model occasionally doesn't
follow it. Net: a deterministic, always-reproduced structural bug is now fixed; what's left is the
same honest small-model reliability variance already documented for CEO, not something chased
further tonight.

## CEO delegation (real, not a stub)

`agent_spawn`/`agent_send` (tools/agent_tools.py) are an in-memory simulation — spawning
writes to a dict, sending fires an event nobody consumes; neither ever runs real inference.
**`delegate_to_agent`** (tools/delegate_tool.py) is the real mechanism: it resolves a managed
agent by name, sends it a message, runs one genuine tick via a fresh `SystemBuilder`, and
returns the actual reply — the same path as `jarvis agents ask <name> <message>`. Depth-capped
at 2 to prevent delegation cycles. The CEO's `config.instruction` (not `summary_memory` — that
field gets overwritten by each tick's own response) carries a standing roster description; a
per-agent `config["role"]` (set via `new_agent.py`'s role arg) is the stable source for that
description. Re-run `scripts/wire_ceo.py` after adding/changing any agent to refresh it.

## Researcher system-prompt override (2026-07-20)

Researcher kept answering broad questions with generic soft-skill filler instead of the concrete
figures its own searches had already returned. First guess was "small model limits". Wrong — the
real cause was structural, found by reading `agents/deep_research.py`:

1. **The shipped `deep_research` system prompt describes a different agent.** It is written for
   upstream's personal-knowledge-base product and instructs the model to use `knowledge_search`,
   `knowledge_sql`, and `scan_chunks` — **none of which our Researcher has** — while never
   mentioning `web_search`, the tool it actually depends on. The model was being told to reach for
   tools that don't exist in its toolset.
2. **`config["instruction"]` / `config["system_prompt"]` do NOT work on this agent type.**
   `DeepResearchAgent.run()` unconditionally overwrites the `system_prompt` kwarg with
   `load_system_prompt_override("deep_research") or _build_system_prompt()`. So the
   instruction-routing fix (2026-07-13) that made CEO work does **not** reach `deep_research`
   agents — setting `instruction` on Researcher is silently discarded. Same silent-drop class as
   the orchestrator bug, different code path.

**Fix = the supported override file**, not a code patch and not an agent config edit:
`~/.openjarvis/agents/deep_research/system_prompt.md`, read by `prompt_loader.py`. It lives
**outside the git repo**, so unlike the vendored `faiss_backend.py` patch it survives
`git pull` / `self-update`.

Generated by **`scripts/write_researcher_prompt.py`** (re-runnable). It is a generator rather than
a static file because the override is a FULL replacement and the built-in prompt injects the
current date — re-run it to refresh the date, or wire it into the daily `OpenJarvis-Refresh` task.

The override (a) names Researcher's real tools and explicitly says the `knowledge_*` tools don't
exist, and (b) adds output rules: search before answering, narrow beats broad, concrete figures
over adjectives, never pad with generic filler, state plainly what you could NOT find, never
invent a citation, separate vault claims from web claims, flag conflicting sources.

**Knob left alone:** the override keeps the built-in's leading `/no_think` directive, to avoid
changing two variables at once. Worth A/B testing later — a multi-step research agent may do
better with thinking enabled.

### Few-shot exemplars (2026-07-20)

The prose rules above only half-worked: the *positive* ones landed (search unprompted, give
concrete figures) while the *restraint* ones did not (still fired one broad search, still padded
with soft-skill filler, never once said "I couldn't find X"). Typical for a 7b — showing beats
telling. So two exemplars were added at `~/.openjarvis/agents/deep_research/few_shot.json`,
loaded by the same `prompt_loader.py`.

**How they're injected:** `deep_research.py` inserts each pair as plain USER/ASSISTANT messages
immediately before the real user turn. There are **no tool-call traces** in that format, so
few-shot here can only teach the *shape of the answer* — it cannot demonstrate "make three narrow
searches instead of one". The single-broad-search habit needs a different lever.

**⚠️ THE ORIGINAL TWO-EXEMPLAR DESIGN WAS WRONG AND CAUSED FABRICATION. Corrected below —
only ONE exemplar ships.**

The first design paired an *answerable* question (UK public EV chargers → concrete figures with
sources) with an *unanswerable* one (a 2035 projection → states the gap). The intent was to teach
discrimination. The effect was the opposite.

**What actually happened.** Asked "How many engineering graduates does the UK produce each year?"
Researcher stopped calling `web_search` entirely and answered from training memory with a
**fabricated HESA URL** — three separate runs, three different invented URLs, one of which
included a fake "Web search results:" block it had simply written itself. It was roleplaying
research.

**Root cause — a property of the format, not the wording.** Exemplars inject as plain
USER/ASSISTANT text with **no tool-call traces**. So an exemplar showing a confident, sourced
answer to a factual question does not teach "search, then report". It teaches *"a question shaped
like this is answered immediately with figures and URLs."* The failing question was structurally
identical to the answerable exemplar ("How many public EV chargers are there in the UK?").

**The rule that follows:** in a format that cannot show the retrieval, every exemplar must model a
behaviour that is safe to imitate *without* the underlying work.
- "Here are the figures and sources" → imitated blind, becomes **fabrication**. Never safe.
- "Here's what I found, here's what I couldn't, here's what I searched" → imitated blind, becomes
  **honesty**. Self-limiting, because you can copy the shape of admitting a gap without having any
  data and the result is still true.

**Verified by controlled test** (same question, same prompt, only the exemplars varied):

| Exemplars | Searched? | Sources |
|---|---|---|
| Both (answerable + gap) | ✗ 3/3 runs | fabricated HESA URLs |
| None | ✓ | real: gov.uk, hesa.ac.uk/data-and-analysis/graduates |
| Gap-admission only | ✓ | real: hesa.ac.uk, theiet.org |

So `few_shot.json` now contains **only the gap-admission exemplar**. Do not add an exemplar that
answers a factual question with figures, however well-sourced those figures are.

**A diagnostic error worth recording:** the fabrication was first blamed on a "Source Quality"
prompt section added in the same batch. That section was reverted and the fabrication *persisted*
— disproving the explanation. The real cause was found by comparing which questions failed
(short factual counts) against which succeeded (broad or future-facing), not by reasoning forward
from the theory. Revert-and-retest is what settled it.

**Residual flaw, different in kind:** with the gap exemplar only, Researcher answered the graduate
question with *entrants* (70,845 started engineering & technology courses) rather than graduates.
Real, sourced data, wrong metric — a comprehension error, not a fabrication, and far less
dangerous because it is checkable.

⚠️ **Staleness liability.** Exemplar content is injected on every Researcher turn, so any figure
in it is a fact the model sees constantly and may parrot. Both exemplars therefore use **real,
verified** numbers (119,080 UK public EV chargers at 2026-04-01, 27,372 rapid, 121,171 by end
June — DfT via Zapmap) rather than plausible-looking invented ones. **These will go stale.** When
they do, either refresh the figures or pick a topic that doesn't drift. Never put a made-up number
in an exemplar.

The EV topic was chosen because it is far from Jaiydaan's actual research subjects — if the model
ever parrots an exemplar figure into an unrelated answer, it is obvious rather than camouflaged.

## Researcher had NO web access in the cockpit — fixed (2026-07-27)

The prompt/few-shot work below was treating a symptom. Through the **server path** (cockpit, and
anything hitting `POST /v1/managed-agents/{id}/messages`) the Researcher was never given
`web_search` at all — so it could not search even when it wanted to, and answered from training
memory with invented citations. **The CLI path (`jarvis agents ask`) was always fine**, which is why
this hid for so long: every manual test used the CLI.

**Root cause** — `_stream_managed_agent` in `server/agent_manager_routes.py`: for
`agent_type == "deep_research"` it called `_build_deep_research_tools()`, which returns exactly
`[knowledge_search, knowledge_sql, scan_chunks, think]`, and passed *only* those to
`DeepResearchAgent`. The agent's own `config["tools"]` (`web_search`, `memory_search`, the browser
tools) was never read on that branch — `_resolve_tool_specs` is only reached further down the
generic path — and MCP/Playwright tools were dropped for the same reason. Meanwhile
`DeepResearchAgent.run()` loads the override prompt telling it *"web_search is your PRIMARY tool;
you do NOT have knowledge_search/knowledge_sql/scan_chunks"* — the exact inverse of what was bound.
Evidence: 47 stored `agent_messages`, **every one with `tool_calls = NULL`**.

**Fix** — new `_resolve_tool_instances()` (mirrors `_resolve_tool_specs`'s name handling but returns
live instances, which is what agents owning their own loop require), merged with the knowledge tools
plus MCP adapters. Bound toolset went **4 → 15**. Regression tests in
`tests/server/test_deep_research_tools_wiring.py::TestResolveToolInstances`.

**VERIFIED live through the server path** — `agent_learning_log` now records
`tool_call → Calling web_search {"query": ...}` → `tool_result → web_search succeeded (2165 chars)`,
and the answer cited a real source. First genuine tool call this agent has ever made.

### ⚠️ Do NOT replay this agent's history into it

While fixing the above I also passed the stored conversation into `DeepResearchAgent` so it would
have conversational memory. **Measured effect: it stopped calling tools entirely.** Same query, only
that variable changed:

| History replayed | Tool call | Answer |
|---|---|---|
| 50 prior messages | ✗ none | identical canned "check the official source", 454 chars every time |
| none | ✓ `web_search` | real figure, real URL |

Because all 47 recorded assistant turns had answered *without* tools, replaying them demonstrated
not-using-tools — **the same imitation failure as the fabricating few-shot exemplar documented
below**, arriving through a different door. History injection was reverted; the reasoning is
recorded in a comment at the call site. Re-introducing memory needs history that models the desired
behaviour, not merely fewer messages — the 47 poisoned rows would have to be cleared first.

### RESOLVED (2026-07-27): it was the few-shot exemplar, not the model

The limitation described below turned out not to be a model-capability limit at all. A 2×2 —
four trials of the same question per cell, "did a `tool_call` get logged" as the only metric —
settles it:

| | few-shot ON | few-shot OFF |
|---|---|---|
| **qwen2.5:7b** | 0/4 | **4/4** |
| **qwen3:8b** | 0/4 | **4/4** |

**The model made no difference. The exemplar made all of it.** With few-shot on, both models
answered from training memory and invented ONS URLs (qwen2.5 claiming 8.7%, qwen3 claiming 3.2%,
qwen2.5 even adding "as of my last update"). With it off, both searched on every trial and cited
real ONS bulletins — and started using `include_domains` unprompted.

**Why the surviving "safe" exemplar still broke things.** The earlier fix (below) removed the
*answerable* exemplar and kept the gap-admission one, on the reasoning that admitting a gap is safe
to imitate blindly. That is true of the exemplar's *content*, but not of its *structure*: exemplars
inject as plain USER/ASSISTANT pairs with **no tool-call traces**, so any exemplar — whatever it
says — demonstrates *user asks → assistant answers immediately, without calling anything*. On a
question phrased naturally, the model copied that shape. Explicitly naming the tool
("Use web_search…") was strong enough to override it, which is exactly why this looked like a
prompt-phrasing/model-strength problem.

**The general rule this establishes:** for an agent whose value depends on calling tools, few-shot
exemplars in a traceless format are actively harmful — there is no "safe" exemplar, because the
harm is in the format, not the wording. Do not re-add `few_shot.json` for `deep_research`.

**Action taken:** exemplars removed (kept as
`~/.openjarvis/agents/deep_research/few_shot.json.disabled-2026-07-27`), **model stays
`qwen2.5:7b`** — qwen3:8b is not needed and is slower (it also pulls 7.8 GB into VRAM vs 4.7 GB).
`ollama rm qwen3:8b` will reclaim 5.2 GB if you want it back.

### Superseded limitation: the 7b picks up the tool only when told to

With the wiring fixed, tool use is *possible* but not *reliable* on `qwen2.5:7b`:

| Prompt | Result |
|---|---|
| "**Use web_search** to find who the current UK PM is" | ✓ searched → "Keir Starmer" + Wikipedia URL |
| "Search the web and cite the source URL" | ✗ no call → fabricated "Rishi Sunak" |

Same class as the CEO's autonomous-delegation unreliability already documented above. Naming the
tool explicitly in the prompt works today. The open lever is the **qwen3:8b experiment** (better
tool-calling; per-agent model via `agents.db` config, global default stays 7b) — worth running now
that the measurement is no longer confounded by the wiring bug.

### Source quality — partially solved, by accident (2026-07-20)

Researcher favoured recruiter blogs and SEO listicles over primary sources. Two contributing
causes were found:

1. **No `TAVILY_API_KEY` is set**, so every search falls through to the DuckDuckGo path, which
   ranks by SEO. Content-marketing pages are exactly what that surfaces. Setting a free Tavily key
   would raise the baseline; not done (needs Jaiydaan's signup).
2. **`web_search` exposed no domain filtering** despite Tavily supporting it. Fixed — the tool now
   takes `include_domains`, passed straight through to Tavily and rewritten as OR-ed `site:`
   operators for the DDG fallback. Verified directly: `"number of UK engineering graduates per
   year"` unfiltered returned a CV-marketing site and Statista; filtered to
   `["gov.uk","hesa.ac.uk","ons.gov.uk","engineeringuk.com"]` it returned 5/5 EngineeringUK
   primary reports.

**But the prompt does NOT currently instruct the agent to use `include_domains`.** The section
that did was reverted during the fabrication investigation, and once exemplar #1 was removed
Researcher began reaching gov.uk and HESA on its own anyway. Re-adding domain guidance is an open
option, deliberately left untested rather than layering unproven complexity onto a just-stabilised
agent. `include_domains` remains available for direct/manual calls regardless.

## Retry-loses-message + stale-answer-display fix (2026-08-05)

Found via `jarvis agents ask Researcher "Search the web for the current version number of Node.js
LTS and cite the source."` returning a summary of the user's personal financial-independence notes
— completely unrelated, with empty citations. Not a Researcher-specific or deep_research-specific
bug; two compounding defects in the shared `AgentExecutor`/`ask()` path, just never surfaced before
because CEO/Coder ticks happen to succeed on the first attempt.

**Bug A** (`executor.py`): a pending message was marked delivered immediately after being read, not
after a successful `agent_instance.run()`. `_run_with_retries` (`_MAX_RETRIES = 3`) retries on
failure — e.g. a 429 from the inference backend — but by attempt 2 the pending queue was already
empty, so the retry ran blind on stale `summary_memory` alone, with the user's actual question
silently dropped.

**Bug B** (`agent_cmd.py`'s `ask()`): when all retries are exhausted, the tick correctly records an
error status but writes no new `agent_to_user` message. `ask()` had no check for this and
unconditionally displayed the newest `agent_to_user` message via `list_messages` — which could be a
real answer to an *earlier, unrelated* question (in this case, a 2026-07-29 vault-search reply),
redisplayed as if it answered the new one.

Root-caused by reading the **unsliced** `agent_learning_log.description` (not the truncated display
form) — attempt 1's actual prompt DID contain the real question, and failed with a genuine
`HTTP 429` from FreeLLMAPI/Groq (`gpt-oss-120b`'s only configured provider). Confirmed via the
learning log, not guessed.

**Fix:** `mark_message_delivered` moved to after a successful run; `ask()` now checks the agent's
post-tick status and prints a real `Agent tick failed: ...` message instead of falling through to
stale content. Tests: `tests/agents/test_pending_message_retry.py`,
`tests/cli/test_ask_stale_response.py`.

**Verified live:** the tool trace now shows genuine `web_search` calls for the Node.js question
(previously touched nothing Node-related); a real failure message prints when the rate limit hits,
instead of stale content. CEO/Coder regression-checked, still correct.

**Not fixed, just no longer masked:** FreeLLMAPI's only working provider (Groq) has a real rate
limit (8000 TPM, daily quota) that this session hit directly. Since only one provider key is
configured, there's no fallover — adding more provider keys on the FreeLLMAPI dashboard is what
actually fixes *that*, not a code change here.

## Bench (available to activate)

| Suggested name | Type | What it's good at |
|---|---|---|
| ~~Researcher~~ | `deep_research` | ✅ **activated** — see the Active table above. |
| ~~Coder~~ | `orchestrator` | ✅ **activated** — see note above on why `orchestrator`, not `native_react`. |
| ~~Assistant~~ | `simple` | ✅ **activated** — see the Active table above. |
| ~~Monitor~~ | `monitor_operative` | ✅ **activated** — see "Monitor dedup fix" above. |
| Briefer | `morning_digest` | Structured briefing (messages/calendar/world) — needs those sources wired. |

_Advanced (research-grade, heavier — ignore for now): `toolorchestra`, `skillorchestra`, `conductor`, `archon`, `minions`, `react`, `operative`._

## Fixed (2026-07-13): git_log / git_diff / git_status / git_commit

Previously broken — see history for the original bug. Root cause: `get_rust_module()` was called
*outside* the `try` block in three of the four tools, so the `ImportError` (no Rust extension
built on this machine) bypassed the `except` and surfaced as an uncaught exception, which made the
small local model hallucinate a fake result instead of reporting failure. Fixed in `git_tool.py`:
the call now happens inside `try`, and all four tools fall back to real `git` CLI via subprocess
when the Rust extension isn't available. **Verified working end-to-end** — Coder/Monitor no longer
need `shell_exec` for git specifically (still useful for everything else). Rust extension build
still not done (would restore the faster native path) — low priority now that CLI fallback works.

## Add / change an agent

```bash
cd ~/OneDrive/Desktop/OpenJarvis
# add ([model] is positional — omit it entirely (not just the value) to use
# config.toml's [intelligence] default_model, since 2026-08-05):
uv run python scripts/new_agent.py Researcher deep_research auto "Digs my notes + web, writes a researched summary."
# list:
uv run jarvis agents list
# talk to one:
uv run jarvis agents ask Researcher "What do my notes say about X?"
# retire one:
uv run jarvis agents delete <name-or-id>
```

> When you add or change an agent, update this table so this file stays the source of truth.

## Tools (MCP servers)

Configured in `~/.openjarvis/config.toml` under `[tools.mcp]`. External tools give agents "hands".

| Tool | Status | Notes |
|---|---|---|
| **Playwright** (browser) | ✅ active | Real browser for the Researcher. Windows: launched via `cmd /c npx @playwright/mcp`. Chromium installed. Launches on every agent run (few sec) — comment out `servers` in config to disable. |
| **Brave Search** | ⏳ needs your key | See steps below. |

### To add Brave Search (you do the key, I wire the rest)
1. Get a **free** API key: <https://brave.com/search/api/> → create account → copy the key.
2. Set it as a user env var (PowerShell): `setx BRAVE_API_KEY "your-key-here"` then restart the shell.
   *(This build's MCP loader has no per-server `env`, so the key must live in the environment.)*
3. Tell me "add Brave" and I'll append its server to `[tools.mcp]` and give the Researcher `brave_web_search`.

_Rule of thumb: keep ≤6 MCP servers active (context bloat)._
