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

`status` must be `completed`, `blocked`, or `failed`; `summary` must be nonempty. `files_changed` and `risks` are arrays of strings. `verification` is an array of objects containing only string fields `command` and `outcome`. The runner rejects malformed JSON, duplicate keys, Markdown wrappers, extra or missing fields, and invalid field types. Only `completed` counts as success.

## Skill assignment and context

The runner resolves each skill only inside the workspace at `.pi/skills/<skill>/SKILL.md`; missing or invalid skills fail before Pi starts. It launches Pi with `--mode json --no-session --no-skills --skill <resolved-skill-file>`, plus `--model MODEL` when one is configured. Pi's CLI allows an explicit `--skill` path alongside `--no-skills`, so the child receives the selected role skill while automatic discovery of other skills is disabled. The first line of the prompt tells the child to read and apply that skill before any other work.

Pi JSON mode writes a JSONL event stream to stdout and exits after one invocation. The runner extracts the final assistant text and accepts it only if it parses as the exact result object above; a nonzero process exit also fails the attempt. Workers retain `AGENTS.md` context discovery because the runner does not pass `--no-context-files`.

Each worker receives the goal, shared context, the ordered workflow map, its task and acceptance criteria, and detailed results only for its declared dependencies. Dependency details are truncated to `--max-summary-chars` across all dependencies. Later steps can inspect earlier changes because all workers share the same workspace.

## Failure handling and controls

The runner attempts each step once plus the configured retry count; retry count is limited to `0` or `1`. Timeouts and stalled commands are not retried, and every internal attempt in a workflow uses the same `--timeout-seconds` value. By default, after a step remains unsuccessful, later steps are reported as not run. With `--continue-on-error`, remaining steps run in plan order, including declared dependencies whose worker failed; the final workflow still reports `failed`. A failed attempt may leave partial changes; the runner does not roll them back.

### Project template timeout recovery

For local-model work, the template policy uses a 30-minute initial worker limit (`--timeout-seconds 1800 --retries 0`). If a worker reaches that hard timeout and work remains, the orchestrator creates one separate recovery workflow instead of repeating the same large task. Split the unfinished work into 3–10 bounded plan steps, assign the same role skill to each step, and pass forward partial workspace changes and dependency results. Run these steps sequentially with `--timeout-seconds 3600 --retries 0`; the 60-minute limit applies to each worker process, not the whole recovery workflow. Each step starts a fresh one-shot Pi process with the same skill. Local-model workers share one GPU, so wait for each worker to exit and avoid repeated polling or interruption unless troubleshooting requires it. The runner does not perform this recovery automatically. If a recovery step times out or stalls, stop and report it rather than recursively creating another recovery workflow without user direction.

| Option | Default | Behavior |
| --- | --- | --- |
| `--workspace DIR` | `.` | Existing shared worker workspace, resolved before execution. |
| `--dry-run` | off | Validates the plan and role skills, then prints commands and controls without launching Pi. |
| `--timeout-seconds N` | `1800` | Hard maximum runtime for an individual worker; the same value applies to every internal attempt in that workflow. The project recovery policy uses `3600` for each step in the separate recovery workflow. |
| `--timeout-checkpoint-seconds N` | `600` | Inspect progress and active shell commands at each interval before the hard timeout. |
| `--retries N` | `1` | Retries after eligible failure; only `0` or `1` is allowed. The project timeout recovery invocations use `0` so each workflow step receives one explicit attempt. |
| `--continue-on-error` | off | Runs later steps after a failure; the workflow still reports failure. |
| `--max-summary-chars N` | `16000` | Positive character cap for dependency results in each prompt. |
| `--artifacts-dir DIR` | not retained | Optional new directory outside the workspace for prompts, diagnostics, results, and report; an existing destination is refused. |
| `--live-log PATH` | a per-run file in the system temp directory: `pi-project-workflow-<workspace-digest>-<pid>.log` | Write all workflow activity to one live log at this path; missing parent directories are created, and an existing file at the path is truncated. The path may be inside the workspace. The runner prints its path and a platform-appropriate follow command at startup. For a task workflow, the orchestrator always passes a unique ticket-local path: `tickets/<ID>-<slug>/logs/agent-subtasks-YYYYMMDDTHHMMSSZ.log`. |
| `--pi-bin PATH` | `pi` | Pi executable name or executable path. |
| `--model MODEL` | `PI_WORKFLOW_MODEL`, then Pi's configured default | Model passed as `--model MODEL`; the CLI option takes precedence over the environment variable. |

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
