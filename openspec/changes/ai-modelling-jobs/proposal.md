## Why

The AI connection (tab "AI assistant" and MCP clients) can read a version, check it and debug a failed simulation, but it
cannot act on what it finds: rerunning a pipe sizing, rebuilding the network model or simulating again stays with the
user, step by step. The texts still promise that "the tools only read", although `solver_debug` already starts a
process after the user's yes. Request of 2026-12-03: retire that promise, add a proper "Read only" checkbox at the top of
the AI tab that greys out every tool that writes, and let the AI carry out modelling work. Decision session T1–T6: two
stages, this change is stage 1 (jobs); stage 2 (edits of the model data) follows as its own change.

## What Changes

- **Tool kind**: every tool in the registry is `read` or `writes`. `solver_debug` becomes `writes`; the six new job
  tools are `writes`. `listTools` and `tools_snapshot.json` carry the kind.
- **"Read only" per project**: new column `read_only` (default true) in `public.ai_settings`, a checkbox at the top of the
  AI tab, recorded with `changed_by`/`changed_at`. While it is on, `checkPermission` refuses every `writes` tool for the
  tab and for MCP clients, and the tab and the Permission dialog's tool list grey these tools out.
- **Six job tools** (core chain), each calling the code behind its button: `run_pipe_laying`, `run_topology`,
  `run_pipe_sizing`, `build_model`, `run_simulation`, `load_results`.
- **Question before every job** in QGIS, naming the job, the version and what it overwrites, with the buttons "Run",
  "Run on a copy" and "Cancel". "Run on a copy" saves the version as `<version>_ai<k>`, loads it and runs the job there.
- **Jobs in the background**: a job tool returns at once with a job id; the new read tool `job_status` reports state,
  messages and, at the end, the result. One job at a time; the tab shows the running job with a Stop button.
- The texts that promise read-only tools (README, CLAUDE.md, MCP server instructions, the tab's system prompt) describe
  the tool kinds and the checkbox instead.

## Capabilities

### New Capabilities
- `ai-jobs`: the job tools, the question with the copy, the background run and `job_status`.

### Modified Capabilities
- `ai-access`: the per-project "Read only" setting and its checkbox.
- `ai-bridge`: tool kinds in the registry; `checkPermission` refuses `writes` tools while "Read only" is on.

## Impact

- `districts/mcp/tools.py` (kinds, six job tools, `job_status`, three-button question), new
  `districts/mcp/jobs.py` (job runner: dialog-driven start, state, stop), `tools_snapshot.json`,
  `districts/mcp/server.py` (instructions), `districts/ai/access.py` (`read_only`), `districts/ai/chat_widget.py`
  (checkbox, greyed tools, running job), `districts/ai/conversation.py` (system prompt), `districts/upgrade.py`.
- DB: column `public.ai_settings.read_only boolean NOT NULL DEFAULT true`, added by `upgrade.py` for old projects.
- Tests: new `test_ai_jobs.py` (registry, permission, question, copy, job state; e2e on the test DB, ida for the
  simulation), `test_ai_tab.py` (checkbox), `test_mcp_server.py` (snapshot).
- User texts: the checkbox, the job questions, the job states, with German translations.
- Docs: README.md, CLAUDE.md (AI connection).
