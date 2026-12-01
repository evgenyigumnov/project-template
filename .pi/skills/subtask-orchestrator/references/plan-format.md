# Workflow runner contract: plan, result, and CLI

This is the canonical detailed contract for `.pi/skills/subtask-orchestrator/scripts/run_workflow.py`. Runner-specific statements below are based on that implementation and its adjacent tests (`test_run_workflow.py` and `test_workflow_cli.py`); if prose and runtime behavior differ, the code and tests are authoritative. Project-wide assignment and stop/report procedure is in [`AGENTS.md`](../../../../AGENTS.md) and the [orchestrator skill](../SKILL.md).

## Version 1 plan

Pass a UTF-8 JSON object as a file or `-` to read it from standard input. The runner executes between 1 and 10 steps in listed order. Unknown object properties are ignored.

| Field | Type | Requirement |
|---|---|---|
| `version` | integer | Exactly `1`; booleans are not accepted as integers. |
| `goal` | string | Required and nonempty after trimming. |
| `context` | string or `null` | Optional; omitted or `null` means empty. |
| `steps` | array | Required; 1–10 step objects. |

Every step has these fields:

| Field | Type | Requirement |
|---|---|---|
| `id` | string | Unique; matches `^[a-z0-9][a-z0-9_-]{0,63}$`. |
| `title` | string | Required and nonempty after trimming. |
| `skill` | string | Required; at most 64 lowercase letters, digits, and single hyphens; resolves to `.pi/skills/<skill>/SKILL.md` inside the workspace. `subtask-orchestrator` cannot be assigned to a worker. |
| `task` | string | Required and nonempty after trimming; keep the step bounded. |
| `context` | string or `null` | Optional; omitted or `null` means empty. |
| `acceptance` | array of strings | Required and nonempty; each item must be nonempty after trimming. |
| `depends_on` | array of strings | Required; may be empty. IDs must be unique and reference earlier steps only. |

Example:

```json
{
  "version": 1,
  "goal": "Add and document a small feature",
  "context": "Keep the change compatible with the existing project.",
  "steps": [
    {
      "id": "implement",
      "title": "Implement the feature",
      "skill": "backend-developer",
      "task": "Add the requested feature and inspect related code.",
      "context": "Use the existing project conventions.",
      "acceptance": ["The feature is implemented", "Relevant checks pass"],
      "depends_on": []
    },
    {
      "id": "document",
      "title": "Document the feature",
      "skill": "technical-writer",
      "task": "Document the interface and how to use it.",
      "context": null,
      "acceptance": ["Usage is documented"],
      "depends_on": ["implement"]
    }
  ]
}
```

## Worker-result contract

Every worker is instructed to finish with raw JSON text and no surrounding commentary. The result must contain exactly these keys and types:

```json
{
  "status": "completed",
  "summary": "Implemented the assigned step.",
  "files_changed": ["src/example.py"],
  "verification": [
    {"command": "python -m compileall src", "outcome": "passed"}
  ],
  "risks": []
}
```

`status` is one of `completed`, `blocked`, or `failed`; `summary` is a nonempty string. `files_changed` and `risks` are arrays of nonempty strings. `verification` is an array of objects containing exactly string fields `command` and `outcome`; empty command/outcome strings are accepted by the parser. Empty verification arrays are also accepted; the task acceptance criteria and required reports determine which checks must actually be run. Only `completed` makes a step successful and satisfies its dependencies.

The raw result object is parsed strictly: malformed JSON, duplicate keys, non-finite values, extra/missing keys, or invalid field types are rejected. The runner can recover a result surrounded by prose/Markdown only if it finds exactly one schema-valid outer JSON object; it logs a recovery notice. In that wrapper case, other non-schema prose objects do not by themselves invalidate a single valid result. No valid candidate, multiple valid candidates, or ambiguous/incomplete output is rejected. Do not depend on this fallback; workers should return raw JSON.

## Worker launch, context, and execution

The runner resolves a skill only inside the workspace and fails before Pi starts if the skill is missing/invalid. Each step launches a new Pi process with an argument array (not a shell):

```text
pi --mode json --no-session --no-skills --skill <resolved-SKILL.md>
```

Before launching non-interactive worker runs, establish project trust through Pi's normal trust flow. The runner does not establish trust or silently add Pi's `--approve` option; do not expect the worker launch to bypass a pending trust decision.

By default, the runner passes neither `--model` nor a provider flag. Pi therefore selects its configured default provider and model; `PI_WORKFLOW_MODEL` does not select the model. An explicit `--model <model>` option overrides that default. The worker starts without the parent session: `--no-session` makes it an ephemeral session. Automatic skill discovery is disabled, while normal `AGENTS.md` context discovery remains enabled. The prompt tells the child to read its assigned skill before other work, make exactly one tool call per assistant response, wait for the result, and not batch or parallelize calls. The child receives the goal, shared context, ordered workflow map, its step, and detailed results for declared dependencies only; dependency details are capped by `--max-summary-chars`. All workers use the same workspace. Pi JSON mode emits a JSONL event stream; the runner extracts the latest assistant payload from `agent_end.messages`, then `turn_end.message`, then `message_end.message`. This handles streams where an earlier assistant message contains only tool calls while the terminal event contains the completed response. An empty terminal assistant payload remains an error; the runner does not promote an older response, and includes the final `stopReason` and error message in its diagnostic when available. The runner also evaluates process exit, timeout, and final Pi error state. An OS-level crash exit may receive up to 10 automatic process-crash retries, independent of `--retries`; generic nonzero exits use configured ordinary retries below. An authoritative `stopReason == "length"` may qualify for the separate continuation below.

If the process ends after a tool-call message with `stopReason == "toolUse"` and no terminal assistant result, the response is incomplete: the step fails and dependent steps remain gated.

Steps always execute sequentially in listed order. Dependencies determine which earlier results are handed to a worker; they do not reorder steps or run them in parallel. By default, after a step fails, later steps are not run. With `--continue-on-error`, independent later steps may run, but a step whose dependency failed or was skipped is marked `not_run`; the workflow still reports `failed`. A worker step is successful only after a strict valid `completed` result.

## CLI options

The standard workflow uses one actual runner invocation; it validates the plan before starting workers, so a separate dry-run is only an optional preview when the user requests one. The first-workflow settings are project policy: see [`AGENTS.md`](../../../../AGENTS.md). Pass `--timeout-seconds 1800 --retries 10`, whatever model is configured. This matches the ordinary retry default; process-crash and result-format retries use independent counters and limits. After a failed actual workflow has exhausted its retry/continuation paths, inspect and report the evidence, then stop; a new workflow requires the user's explicit direction. The runner's CLI options are documented below.

| Option | Runner default | Behavior and validation |
|---|---|---|
| `PLAN` | Required positional | UTF-8 JSON plan path, or `-` for standard input. |
| `--workspace DIR` | `.` | Existing shared worker workspace; resolved before execution. |
| `--dry-run` | Off | Optional preview: validates plan, skills, and options and prints commands/controls without launching Pi. Its report includes the maximum worker-run count and ordinary, process-crash, result-format, and continuation limits. The actual invocation performs validation too. |
| `--timeout-seconds N` | `1800` | Positive hard maximum runtime for each worker process; a worker exceeding it is terminated. On Windows, the runner drains the attempt job before returning. It is not a whole-workflow deadline. |
| `--timeout-checkpoint-seconds N` | `600` | Positive progress interval; reports activity/quiet duration and does not terminate a worker. |
| `--retries N` | `10` | `0` through `10` additional attempts after eligible generic non-timeout process failures or schema-valid worker results with `blocked`/`failed` status. This sets the ordinary retry budget only; it does not change the independent process-crash or result-format limits. |
| `--continue-on-error` | Off | Allows later independent steps to run after a failure; never bypasses failed/skipped dependencies or changes overall failure status. |
| `--max-summary-chars N` | `16000` | Positive cap on declared dependency details included in a prompt. |
| `--artifacts-dir DIR` | Not retained | Optional retained prompts, diagnostics, results, and report. Also retains a failed or incomplete attempt's raw Pi JSONL stream as `worker-events.jsonl` when a stream was produced; raw streams for successful attempts are removed. Must be a new destination outside the workspace; existing destinations are refused. |
| `--live-log PATH` | System-temp file per run | Writes workflow activity to the path; creates parent directories and truncates an existing path. The orchestrator passes a unique ticket-local path for every task workflow. |
| `--pi-bin PATH` | `pi` | Executable name or executable path. Windows batch-launcher support is limited to the validated npm Pi `pi.cmd`; see [Windows worker lifecycle](#windows-worker-lifecycle). |
| `--model MODEL` | Omitted | Explicitly overrides Pi's configured default for each child. If omitted, the configured default is used; environment variable `PI_WORKFLOW_MODEL` is ignored for model selection. |
| `--recover-worker-guard` | Off | Windows-only recovery mode for a stale worker guard. Requires `--workspace` and `--confirm-no-old-workers`; do not provide a plan. See [Windows worker lifecycle](#windows-worker-lifecycle). |
| `--confirm-no-old-workers` | Off | Required with `--recover-worker-guard`; records the operator's confirmation that every old Pi/Node worker and descendant has exited. |

A checkpoint only reports progress, including how long an active shell command has been quiet. The hard `--timeout-seconds` limit still terminates an overlong worker. Do not pipe a live long-running command through `tail`; it may buffer or hide activity.

## Runner failure handling

### Windows worker lifecycle

On Windows, the runner accepts direct executables and the validated npm-installed Pi `pi.cmd`. It reads the shim and package metadata, verifies package `@earendil-works/pi-coding-agent` and its `bin.pi` entry, resolves `node.exe`, and launches that entry directly without executing the batch shim. Generic `.cmd` launchers and `.bat` launchers, including a `pi.bat`, fail closed before Pi starts. The package and Node path checks establish the expected installation layout; they do not authenticate the package publisher. The inherited process environment—including `PATH`, `NODE_OPTIONS`, `NODE_PATH`, `COMSPEC`, and `PATHEXT`—is trusted input.

Before starting a Windows worker, the runner creates it suspended, records its PID and creation time in a durable per-user guard, assigns and verifies it in both the runner-wide and per-attempt kill-on-close Job Objects, and only then resumes it. If the guard cannot be written or job membership cannot be established, the worker is terminated before it can execute. The guard is stored under `%LOCALAPPDATA%\PiWorkflow\worker-guards` and is keyed by the canonical workspace path.

For a normal worker exit or a hard timeout, the runner drains the per-attempt job before returning. It sets the job's active-process limit to zero, enumerates members and active-process accounting, opens identity-bound process handles, verifies membership, terminates and waits for each member, then enumerates again. It returns only after the job reports no active members. If process state or job accounting cannot be confirmed, the runner keeps the workspace lock and continues cleanup; it does not start another attempt or return while cleanup remains ambiguous. This can block indefinitely if Windows cannot confirm the drain.

An abrupt runner exit is different. Closing the runner-wide job handle requests asynchronous termination of its members, but the dead runner cannot keep its workspace lock or wait for every process to signal. The durable guard is the cross-run gate: an immediate run from the same Windows user for the same canonical workspace is blocked before Pi launches while the guard remains. There is no automatic reaper.

To recover a stale guard, first verify that every old Pi/Node worker and every descendant has exited; the marker's recorded PID checks do not cover every descendant. Then run the `PowerShell command:` printed by the blocked invocation. It includes `--recover-worker-guard --confirm-no-old-workers`; the confirmation is an operator assertion, and recovery does not terminate workers. Recovery refuses active or unqueryable recorded identities and malformed, changed, or unsupported markers, leaving them blocked for manual repair. Missing or non-absolute `%LOCALAPPDATA%` also prevents an unguarded Windows run.

The guard is per-user and depends on the marker remaining intact; it is not a machine-wide lock and does not protect against someone with the same account changing or deleting the marker. Job Objects cover ordinary child processes created through `CreateProcess`; processes created outside job membership, such as through `Win32_Process.Create`/WMI, are outside orderly job drain. The Windows API documentation does not define an atomic ordering between setting the job's active-process limit to zero and a process/job association already in flight. Tests exercise the observed race on the supported host, but do not prove that undocumented ordering guarantee.

### Configured retries

The runner accepts `--retries 0` through `--retries 10`, with `10` as the default. This permits up to the configured number of additional Pi attempts after an eligible generic non-timeout process failure or schema-valid worker `blocked`/`failed` result; each attempt uses the same `--timeout-seconds`. Project workflow leads pass `10` unless the user requests a different ordinary retry limit. An explicit `--retries 0` disables ordinary retries only; the separate process-crash and result-format retry limits remain active. A failed attempt may leave partial workspace changes; the runner does not roll them back. A hard timeout is not retried.

### Automatic process-crash retry

Each step allows up to 10 automatic fresh-worker retries after an OS-level process crash, independently of the ordinary retry counter and even when `--retries 0` is used. A qualifying exit is a negative POSIX return code (the process was terminated by a signal) or a Windows NTSTATUS structured-exception code in the `0xC...` range; the runner recognizes signed and unsigned representations. For example, exit code `3221226505` (`0xC0000409`) qualifies. Launch failures, hard timeouts, and authoritative final stop reasons `length`, `aborted`, or `error` do not use this retry. An authoritative `length` may use the separate continuation described below.

The process-crash retry cap is 10 per step. If the cap is exhausted, the step fails; the same crash does not consume an additional configured ordinary retry. Generic nonzero exits such as `2` remain on the `--retries` path. Each crash retry starts a new Pi process in the shared workspace, so partial edits from the crashed attempt remain and side effects can repeat. Only a strict valid worker result with `status: completed` completes the step and satisfies dependencies.

### Automatic result-format retries

Independently of the ordinary and process-crash retry counters, each step allows up to 10 automatic full-step retries after the initial attempt when the worker process completed normally and `parse_worker_result` raised a `WorkflowError`. This includes complete schema-invalid JSON (such as missing or extra fields), ambiguous output, unparseable output with no recoverable JSON object, and unbalanced output from an otherwise eligible final response. The exact stop-reason and process exclusions are listed below. A schema-valid result with status `blocked` or `failed` is handled by the configured ordinary retry policy, not by this format-retry path.

A format retry starts a fresh worker with the same assigned role skill and the original goal, task, shared and step context, workflow map, and declared dependency results. Its prompt also includes the previous format diagnostic and directs the worker to inspect the current workspace, re-evaluate the assigned step, finish and verify the work, and return the exact raw JSON result contract. Existing workspace changes are retained; the runner does not roll them back, so retries can repeat side effects. Each worker process receives the configured per-process timeout.

The format-retry path applies only to a clean worker completion: no launch error, timeout, output error, or terminal Pi error/abort; the process return code is zero; and the final stop reason is not `length`, `toolUse`, `aborted`, or `error`. Explicit `stopReason=length` remains on the separate truncation-continuation/fail-closed path below. A terminal `toolUse` without a final assistant result, process failures, and other excluded failures do not consume format retries.

Only a strict schema-valid result with status `completed` completes the step and satisfies dependencies. If the initial result and all 10 format retries are invalid, the step fails and dependent steps remain `not_run`; with `--continue-on-error`, independent later steps may run while the workflow still reports failure. The run report and eligible completed/failed step reports include `ordinary_retries_max`, `result_format_retries_max` (10), and `process_crash_retries_max` (10); step reports include the actual retry counts and total worker runs in `attempts` and `attempts_max`. The dry-run report exposes the independent retry maxima and maximum worker-run count.

### Maximum worker runs

The ordinary, process-crash, and result-format counters have separate budgets; the runner does not combine them into one shared retry limit. At the default limit of 10 for each category, a step can start up to 32 workers: one initial run, 10 ordinary retries, 10 process-crash retries, 10 result-format retries, and one separate continuation. With `--retries 0`, the maximum is 22 workers because only the ordinary retry budget is disabled. These are theoretical per-step ceilings. If each run approaches the 1,800-second per-worker hard limit, 32 sequential runs could approach 16 hours for one step; a hard timeout itself ends the step without a retry. This is not a whole-workflow deadline. Retries can repeat side effects and preserve partial workspace edits; the runner does not roll them back.

### One incomplete-response continuation

Separate from all retry counters, the runner may start at most one fresh one-shot continuation per step, using the same assigned role skill. It is allowed only when:

- The authoritative final assistant `message_end.message.stopReason` is exactly `length`. This may permit continuation after a nonzero process exit, but not after launch failure, hard timeout, final assistant `aborted`/`error`, or a final Pi error. An earlier ordinary tool-command error alone does not override the final assistant message.

The continuation receives the original task/dependency context and a capped excerpt of partial output and diagnostics. It is not a replay or configured retry; it is started by the same Python runner invocation and is limited to the conditions above. It must return a strict-schema-valid result with `status: completed`; otherwise the step fails and cannot satisfy dependencies. There is no second continuation, configured generic retry, or result-format retry after a continuation has been used. A terminal `toolUse` without a result does not qualify. After any failed actual workflow, the lead records diagnostics and partial state, then stops. Starting another workflow requires the user's explicit direction and a fresh plan for the remaining work; changing the task, plan, or prompt alone does not authorize another invocation.

## Logs, artifacts, and safety behavior

- `--live-log` creates its parent folder, truncates an existing file at the supplied path, and writes flushed readable summaries. If omitted, the runner uses a per-run system temporary path of the form `pi-project-workflow-<workspace-digest>-<pid>.log`; it prints the log location and a follow command when execution starts. Logs may contain commands and project details.
- The optional `--artifacts-dir` is not the live log. It retains prompts, diagnostics, results, and the report only after Pi processes stop. For failed or incomplete attempts that produced a stream, it also retains the raw JSONL events as `worker-events.jsonl` in that attempt's artifact folder. Successful attempts' streams are removed. Without `--artifacts-dir`, raw event streams remain temporary and are deleted. The runner refuses an existing destination and refuses a destination inside the workspace.
- Prompts and raw event records can contain task text, tool inputs and results, and project details. Enable artifact retention only when needed and store the destination according to project data-handling requirements.
- Before starting a child, the runner removes the parent Pi session metadata variables `PI_SESSION_ID`, `PI_SESSION_FILE`, `PI_PROVIDER`, `PI_MODEL`, and `PI_REASONING_LEVEL`. It preserves other environment values, including Pi process configuration and provider credentials, then sets `PI_WORKFLOW_CHILD=1` and `PI_WORKFLOW_DEPTH=1`. It refuses nested workflow starts when either recursion marker indicates a child.
- A nonblocking OS-managed lock prevents concurrent workflows in the same workspace. POSIX uses `fcntl.flock`; Windows uses `msvcrt` byte-range locking. Its lock file can remain after its owner exits; the OS lock is then released, and the stale lock file alone does not block a run. On Windows, the separate persistent worker guard described in [Windows worker lifecycle](#windows-worker-lifecycle) can continue blocking the same-user, same-canonical-workspace CLI after the OS lock is released by an abrupt runner exit. The lock file and worker-guard JSON have different lifetimes and purposes; do not delete either as routine recovery. The tests exercise the native locking backend on their host; a Windows test run does not establish POSIX behavior.
- Pi and its tools have the invoking user's permissions; the runner is not a security sandbox.

For task-local plans, live logs, unique timestamps, and shell-captured console logs, follow the operational procedure in the [orchestrator skill](../SKILL.md) and artifact rules in [`tickets/README.md`](../../../../tickets/README.md).
