## 1. Tool kinds and "Read only"

- [x] 1.1 `@tool(..., kind=)` in `mcp/tools.py`, `kind` in `listTools`; `solver_debug` of kind `writes`; `tools_snapshot.json`
- [x] 1.2 Column `public.ai_settings.read_only` (default true) in `ai/access.py` and `upgrade.py`; `aiSettings`/`saveAiSettings` with `read_only`
- [x] 1.3 `checkPermission` refuses a `writes` tool while "Read only" is on ("read only is on in this project"), for the tab and the bridge
- [x] 1.4 AI tab: checkbox "Read only" in the first row (saves at once, only in an allowed project), status line, `writes` tools disabled in the Permission dialog

## 2. Question and copy

- [x] 2.1 `ToolContext.ask(text, choices)` with "Run", "Run on a copy", "Cancel"; one question at a time (general guard instead of `DEBUG_ASKING`); `confirm` on top of it
- [x] 2.2 Copy: `<version>_ai<k>` (lowest free k) with `createChildVersion` in a task, loaded like the cost optimization; job `failed` and nothing run when it fails
- [x] 2.3 Pipe sizing dialog remembers its circuits in `versions/<version>/pipe_sizing.json` (saved at start, restored at open, missing carrier or column left empty)

## 3. Jobs

- [x] 3.1 `mcp/jobs.py`: open a job's dialog as its button does, set the tool's options, start with the dialog's start function; state, messages, result, one job at a time
- [x] 3.2 Tools `run_pipe_laying`, `run_topology`, `run_pipe_sizing` (saved circuits, error without), `build_model`, `run_simulation`, `load_results`, each counting what it overwrites for the question
- [x] 3.3 Read tool `job_status(job)`: running/finished/failed/stopped, messages, result; a failed simulation with the hint of `solver_log`
- [x] 3.4 AI tab: running job with a Stop button; loading another version refused while a job runs
- [x] 3.5 Guidance in `mcp/server.py` instructions and `ai/conversation.py` system prompt; texts promising read-only tools replaced

## 4. Tests, translation, docs

- [x] 4.1 `test/test_ai_jobs.py`: kinds in the registry, refusal while read only, declined question, question text with the count, copy, second job refused, job_status; e2e: each job tool on the test DB; ida: `run_simulation` and `load_results`
- [x] 4.2 `test/test_ai_tab.py`: checkbox saved and shown for another connection, disabled `writes` tools, Stop of a running job; `test_mcp_server.py` snapshot with kinds
- [x] 4.3 Translation: checkbox, questions, job states and errors with tr_msg and German translations, de compiled
- [x] 4.4 Docs: README.md (AI connection: tool kinds, "Read only", jobs) and CLAUDE.md (AI connection)
- [ ] 4.5 Local validation: from districts/, the QGIS Python runs `-m pytest` and it passes, including test_static_mypy.py and test_messages.py
- [ ] 4.6 CI validation: commit, push to dev, watch the plugin-tests run until both QGIS jobs pass
