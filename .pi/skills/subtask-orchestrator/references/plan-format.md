# Pi worker workflow plan format (version 1)

The runner executes a plan sequentially. Every step is a new one-shot Pi process in the same workspace, started with the skill named by that step.

## Plan schema

Pass a UTF-8 JSON object with these fields:

| Field | Type | Requirement |
| --- | --- | --- |
| `version` | integer | Must be exactly `1`; `true` is not accepted as an integer. |
| `goal` | string | Required and nonempty after trimming. |
| `context` | string or `null` | Optional shared context; omitted or `null` defaults to empty. |
| `steps` | array | Required, with 1–10 step objects in execution order. |

## Planning required specialist coverage

Before implementation planning, inventory and record whether the repository has actual user-facing UI and a database/persistence area; a role skill or documentation alone does not establish either domain. If both areas exist, include separate pre-implementation assessment steps for `ux-ui-expert` and `database-developer`. Either specialist may find their domain unaffected, but the role must not be silently omitted. If only one area exists, include its specialist assessment before implementation when that domain is affected. Declare dependencies so findings are passed to later steps, and retain the approved-prototype and data-ownership rules in `AGENTS.md`.

Every step has these fields:

| Field | Type | Requirement |
| --- | --- | --- |
| `id` | string | Required, unique, and matches `^[a-z0-9][a-z0-9_-]{0,63}$`. |
| `title` | string | Required and nonempty after trimming. |
| `skill` | string | Required; Agent Skills name of at most 64 lowercase letters, digits, and single hyphens, resolving to a role skill at `.pi/skills/<skill>/SKILL.md` in the workspace. Do not assign `subtask-orchestrator` to a worker. |
| `task` | string | Required, bounded, and nonempty after trimming. |
| `context` | string or `null` | Optional step-specific context; omitted or `null` defaults to empty. |
| `acceptance` | array of strings | Required and nonempty; every item must be nonempty. |
| `depends_on` | array of strings | Required; may be empty. IDs must be unique and refer only to earlier steps. |

Steps run in listed order. Dependencies declare which earlier results are handed to a worker; they do not reorder or parallelize the plan. Unknown object properties are ignored. Example:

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
      "acceptance": ["Usage is documented"],
      "depends_on": ["implement"]
    }
  ]
}
```

## Worker result contract

Every Pi worker must finish with raw JSON as its final assistant text. Do not wrap it in a Markdown code fence or add commentary before or after it. The object must contain exactly these fields:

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

`status` must be `completed`, `blocked`, or `failed`; `summary` must be nonempty. `files_changed` and `risks` are arrays of strings. `verification` is an array of objects containing only string fields `command` and `outcome`. A raw JSON result is parsed strictly and must match the complete schema; duplicate keys, non-finite values, malformed JSON, extra or missing fields, and invalid field types are rejected. If prose or Markdown surrounds the result, the runner checks balanced outermost JSON-object candidates using the same strict parsing and full-schema validation. It accepts only when exactly one candidate is schema-valid and logs one recovery notice. Malformed, duplicate-key, non-finite, or schema-invalid candidates do not count as valid; if none or more than one candidate passes the schema, the wrapper is rejected. Only `completed` counts as success.

## Skill assignment and context

The runner resolves each skill only inside the workspace at `.pi/skills/<skill>/SKILL.md`; missing or invalid skills fail before Pi starts. It launches Pi with `--mode json --no-session --no-skills --skill <resolved-skill-file>`, adding `--model MODEL` only when an explicit model override is supplied. When `--model` is omitted, the runner leaves model selection to Pi's configured default; `PI_WORKFLOW_MODEL` is ignored for model selection. Pi's CLI allows an explicit `--skill` path alongside `--no-skills`, so the child receives the selected role skill while automatic discovery of other skills is disabled. The first line of the prompt tells the child to read and apply that skill before any other work.

Pi JSON mode writes a JSONL event stream to stdout and exits after one invocation. The runner extracts the final assistant text and accepts it only if it parses as the exact result object above; a nonzero process exit also fails the attempt. Workers retain `AGENTS.md` context discovery because the runner does not pass `--no-context-files`.

Each worker receives the goal, shared context, the ordered workflow map, its task and acceptance criteria, and detailed results only for its declared dependencies. Dependency details are truncated to `--max-summary-chars` across all dependencies. Later steps can inspect earlier changes because all workers share the same workspace.

## Failure handling and controls

For eligible generic non-timeout process failures and worker `blocked`/`failed` results, the runner uses one initial attempt plus the configured retry count, which is limited to `0` or `1`. These configured retries are distinct from the one-time incomplete-response continuation described below. Hard timeouts are not retried, and every internal attempt in a workflow uses the same `--timeout-seconds` value. At each `--timeout-checkpoint-seconds` interval, the runner reports progress, including how long an active shell command has been quiet; a checkpoint does not terminate the worker. `--timeout-seconds` remains the hard maximum runtime and terminates a worker that exceeds it. Avoid piping a live, long-running command through `tail`, which may buffer or hide output; run it directly or stream/log it with `tee` (`Tee-Object` in PowerShell). By default, after a step remains unsuccessful, later steps are reported as not run. With `--continue-on-error`, a step runs only if all its declared dependencies completed. If a dependency failed or was skipped, the step is marked `not_run` with a reason naming the unresolved dependency IDs; independent steps may continue, but the overall workflow still reports `failed`. A failed attempt may leave partial changes; the runner does not roll them back.

### Incomplete-response continuation

The runner may start at most one fresh, one-shot continuation per workflow step, using the same assigned role skill. It is allowed only for either of these initial-attempt signals:

- The final assistant message from the authoritative Pi JSONL `message_end.message` has exactly `stopReason == "length"`. This explicit signal may permit continuation despite a nonzero process exit, but not after a launch failure, hard timeout, final assistant `stopReason` of `aborted` or `error`, or a final Pi error. An earlier ordinary tool-command error does not by itself override a later authoritative assistant result.
- The worker exits normally (`returncode == 0`), with no final Pi error, and strict parsing identifies the result specifically as an unbalanced/incomplete worker-result JSON object. Complete schema-invalid output, ambiguous results, and unrelated invalid output do not qualify.

The runner starts the continuation as a fresh one-shot process with the same role skill and the original task/dependency context plus a capped excerpt of the partial output and diagnostic. This is not a replay and does not use the generic retry count. The continuation must return a strict-schema-valid worker result with `status: completed`; only then does the step complete and satisfy dependencies. A `blocked`/`failed`, invalid, ambiguous, or still-incomplete continuation fails the step. There is no second continuation or configured generic retry after a continuation has been used. Generic eligible process failures and worker `blocked`/`failed` results that do not trigger continuation retain the configured `--retries` behavior. A hard timeout never retries or continues; use the separate project timeout-recovery policy below only when work remains.

### Project template timeout recovery

For local-model work, the template policy uses a 30-minute initial worker limit (`--timeout-seconds 1800 --retries 0`). If a worker reaches that hard timeout and work remains, the orchestrator creates one separate recovery workflow instead of repeating the same large task. Split the unfinished work into 3–10 bounded plan steps, assign the same role skill to each step, and pass forward partial workspace changes and dependency results. Run these steps sequentially with `--timeout-seconds 3600 --retries 0`; the 60-minute limit applies to each worker process, not the whole recovery workflow. Each step starts a fresh one-shot Pi process with the same skill. Local-model workers share one GPU, so wait for each worker to exit and avoid repeated polling or interruption unless troubleshooting requires it. The runner does not perform this recovery automatically. Checkpoint silence is only a progress report, not a stall or failure signal; do not treat it as a reason to stop or recover, and wait for the hard timeout. If a recovery step reaches its hard `--timeout-seconds` limit, stop and report it rather than creating another recovery workflow without user direction.

### Exhausted non-timeout worker recovery

When the runner marks a step failed after its automatic attempt handling (configured generic retries where applicable and any eligible one-time incomplete-response continuation), the lead classifies the failure. This is a separate, task-level recovery workflow and does not change the runner's retry, continuation, or hard-timeout behavior. Hard timeouts use only the project timeout-recovery policy above.

A non-timeout failure is eligible for recovery only when diagnostics indicate a transient worker/process/event-stream or output failure, or an otherwise feasible incomplete deliverable, with no unresolved external prerequisite or decision and with partial changes that can be inspected and continued safely. A concrete blocker (for example unavailable access, missing prerequisites/tools, unresolved requirements, or unsafe/unclear partial state) requires stopping and reporting. Do not infer recoverability from status alone; treat a worker `blocked` result as a blocker unless evidence clearly shows its obstacle is already resolved.

Before recovery, inspect diagnostics, prior results, workspace status/diff, and partial artifacts. Preserve partial changes. For an eligible failure, create exactly one fresh workflow with one bounded step using the same failed role/skill. Pass the original task and acceptance criteria, needed dependency results, failure diagnostics and attempt/continuation history, and the inspected partial state. Limit the step to the failed role-owned deliverable. Run with `--retries 0`; the existing eligible one-time continuation remains governed by the rules above. If the recovery step fails, is blocked, hard-times out, or does not produce a verifiable deliverable, stop and report the failure, diagnostics, partial changes, and stages not run. Do not loop, bypass failed dependencies with `--continue-on-error`, or let the lead take over specialist work.

Resume remaining stages only after the same-role worker returns a valid `completed` result and the lead verifies the actual deliverable. Prepare a fresh workflow for only the remaining uncompleted stages, preserve their order, and pass verified earlier results as context. A failed planner step is a hard implementation gate: only a planner recovery may produce or complete `tickets/<ID>-<slug>/PLAN.md`, and implementation remains stopped until the planner returns `completed` and the plan is verified as present and usable. The lead must not author or finish the plan.

| Option | Default | Behavior |
| --- | --- | --- |
| `--workspace DIR` | `.` | Existing shared worker workspace, resolved before execution. |
| `--dry-run` | off | Validates the plan and role skills, then prints commands and controls without launching Pi. |
| `--timeout-seconds N` | `1800` | Hard maximum runtime for an individual worker; the same value applies to every internal attempt in that workflow. The project recovery policy uses `3600` for each step in the separate recovery workflow. |
| `--timeout-checkpoint-seconds N` | `600` | Report progress at each interval, including the quiet duration of an active shell command; does not terminate the worker. |
| `--retries N` | `1` | Retries after eligible failure; only `0` or `1` is allowed. The project timeout recovery invocations use `0` so each workflow step receives one explicit attempt. |
| `--continue-on-error` | off | Runs only steps whose declared dependencies all completed; failed/skipped dependencies produce `not_run` with dependency IDs in the reason. Independent steps may continue, but the workflow still reports failure. |
| `--max-summary-chars N` | `16000` | Positive character cap for dependency results in each prompt. |
| `--artifacts-dir DIR` | not retained | Optional new directory outside the workspace for prompts, diagnostics, results, and report; an existing destination is refused. |
| `--live-log PATH` | a per-run file in the system temp directory: `pi-project-workflow-<workspace-digest>-<pid>.log` | Write all workflow activity to one live log at this path; missing parent directories are created, and an existing file at the path is truncated. The path may be inside the workspace. The runner prints its path and a platform-appropriate follow command at startup. For a task workflow, the orchestrator always passes a unique ticket-local path: `tickets/<ID>-<slug>/logs/agent-subtasks-YYYYMMDDTHHMMSSZ.log`. |
| `--pi-bin PATH` | `pi` | Pi executable name or executable path. |
| `--model MODEL` | not passed; Pi's configured default is used | Explicitly overrides Pi's configured default by passing `--model MODEL` to each child. When omitted, Pi selects its configured default; `PI_WORKFLOW_MODEL` is ignored. |

The runner invokes Pi with an argument array and supplies the prompt over stdin; it does not start a shell. Child environment adds `PI_WORKFLOW_CHILD=1` and `PI_WORKFLOW_DEPTH=1`. The runner refuses to start if either variable shows it is already running as a child. It preserves other environment variables.

The live log contains readable summaries of orchestrator and worker activity, including commands and short output or assistant-response summaries; every line is flushed and prefixed with elapsed seconds since the workflow started. It is separate from optional retained artifacts and may contain sensitive project details. Keeping it under `tickets/<ID>-<slug>/logs/` puts each run's log next to the task it describes; because the runner truncates the file at the given path, use a new UTC timestamp for every run, including a separate recovery workflow. If a timestamped path already exists, add a numeric suffix before `.log`. The runner's own system-temp fallback still applies when `--live-log` is omitted (for example, for a run with no ticket folder). Like other ticket materials, the log stays untracked: do not stage or commit it. Pi CLI can run commands and modify files with the current user's permissions; neither Pi nor this runner is a sandbox.

## Examples

Run from the project root after writing the plan to a JSON file inside its ticket folder, for example `tickets/<ID>-<slug>/workflow-plan-20261128T172827Z.json`.

Pass `--live-log` with a unique UTC-timestamped name in the task folder for the real run (the dry run needs no log). Keep the plan JSON, the live log, and any shell-captured console log under the same `<ID>-<slug>` ticket folder. The runner reads the plan JSON from the path you pass and does not relocate it, and it writes the live log to the path you pass without copying it; only `--artifacts-dir` is relocated, and it must stay outside the workspace. Redirect any shell-captured stdout/stderr (for example a `tee` output) into the same ticket folder next to the live log, because the runner does not capture or redirect shell output. For task `7-fix-login-timeout`, generated in bash with `date -u +%Y%m%dT%H%M%SZ` or in PowerShell with `Get-Date (Get-Date).ToUniversalTime() -Format 'yyyyMMddTHHmmssZ'`:

Windows PowerShell:

```powershell
py -3 .\.pi\skills\subtask-orchestrator\scripts\run_workflow.py ".\tickets\7-fix-login-timeout\workflow-plan-20261128T172827Z.json" --workspace . --dry-run
py -3 .\.pi\skills\subtask-orchestrator\scripts\run_workflow.py ".\tickets\7-fix-login-timeout\workflow-plan-20261128T172827Z.json" --workspace . --live-log ".\tickets\7-fix-login-timeout\logs\agent-subtasks-20261128T172827Z.log" 2>&1 | Tee-Object ".\tickets\7-fix-login-timeout\logs\workflow-console-20261128T172827Z.log"
```

macOS or Linux:

```bash
python3 .pi/skills/subtask-orchestrator/scripts/run_workflow.py "tickets/7-fix-login-timeout/workflow-plan-20261128T172827Z.json" --workspace . --dry-run
python3 .pi/skills/subtask-orchestrator/scripts/run_workflow.py "tickets/7-fix-login-timeout/workflow-plan-20261128T172827Z.json" --workspace . --live-log "tickets/7-fix-login-timeout/logs/agent-subtasks-20261128T172827Z.log" 2>&1 | tee "tickets/7-fix-login-timeout/logs/workflow-console-20261128T172827Z.log"
```
