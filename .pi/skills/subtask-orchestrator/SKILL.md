---
name: subtask-orchestrator
description: "Plans and runs repository work by launching sequential, one-shot Pi CLI workers with explicit project role skills. Use when AGENTS.md requires role delegation or a task has multiple bounded steps, role handoffs, or dependencies; handle tasks that need no delegation in the current Pi session."
---

# Subtask orchestrator

Use this workflow when `AGENTS.md` requires specialist delegation or when a task needs multiple bounded steps, ordered handoffs, or dependencies; handle work that needs no delegation directly only when no specialist has been assigned. The current Pi session is the workflow lead. It frames the task, assigns roles, hands off context and dependencies, monitors work, and verifies actual reports and artifacts. Follow [`AGENTS.md`](../../../AGENTS.md) for mandatory roles, ownership, and project-wide gates. **Before planning any delegated workflow, read this full skill and the [plan-format reference](references/plan-format.md).** The reference is the single detailed source for runner behavior, plan/result schemas, and CLI options; this skill is the lead's operational procedure and stop/report policy.

## Fail-closed lead boundary

Before the first edit, classify the requested change against `AGENTS.md` and dispatch each required owner. The lead writes task/workflow metadata and inspects results read-only; the owner creates and changes specialist deliverables. For code repair, hand off affected paths, failure evidence, and required checks so the developer can inspect the source, author the fix, and return build/static-check results. A lead-authored source payload in task metadata or logs for a developer to copy is not an implementation handoff, and a write-only copy step does not verify a repair. Let each owner inspect relevant repository evidence and validate assertions independently; do not require it to accept unverified lead claims or forbid the inspection needed for its role. This applies to small changes, scaffolding, and corrections discovered after a completed step. Wait for a valid `completed` result and verify the deliverable before dependent stages; route defects back to the owner with evidence. A failed runner, invalid/missing output, or blocked step never authorizes takeover or dependent work. After any failed actual workflow invocation, preserve diagnostics and partial state, report blockers, missing deliverables, and unrun stages, then stop. A new workflow requires the user's explicit direction; changing the plan or prompt does not reset this rule.

**Workflow-tooling scope:** For any task not explicitly about maintaining the workflow tooling, neither the lead nor a product-task specialist may edit, instrument, or add diagnostic writes to `.pi/skills/subtask-orchestrator/scripts/run_workflow.py`, its tests, or its prompt/event-handling code. Use the existing diagnostics and the stop/report procedure below. Runner maintenance requires a separate, explicitly requested task with the appropriate developer and tester assigned.

## Plan and run a workflow

1. Read `AGENTS.md`, `TASK.md`, existing task materials, and applicable domain documents. Follow [`tickets/README.md`](../../../tickets/README.md) for the task folder and artifacts. Save the original request in `TASK.md` before delegation or implementation.
2. Apply the required role triggers in `AGENTS.md`. For a planner-required task, assign a separate `planner` after saving `TASK.md` and before implementation; verify its usable `PLAN.md` before proceeding. Record whether actual UI and database/persistence areas exist. Skills or docs alone do not establish either domain. When both exist, include separate pre-implementation `ux-ui-expert` and `database-developer` assessments; if one exists, include its assessment before implementation when affected. Pass findings forward through dependencies. Preserve prototype approval and data-owner decisions.
3. Prepare a version 1 JSON plan with 1–10 ordered steps. Give each step one explicit role skill, a bounded task, nonempty acceptance criteria, and dependencies only on earlier steps. Include confirmed context, constraints, paths, and edge cases because workers do not inherit this conversation. Steps run sequentially; dependencies pass results and do not create parallel execution. See the reference for the exact schema and worker-result contract.

   **Post-test version handoff:** Implementation steps must return completed implementation/build/static-check handoffs before tester stages; never wait for future tester reports inside a one-shot implementation step. When an applicable developer skill requires a package-version increment after all required checks pass, add a separate post-test developer step. Assign exactly one owner for a shared manifest before editing it, then schedule any checks affected by the metadata change after the edit with their usual verification owner. Omit this step when no applicable package/version field requires a change.
4. Save the plan in the task folder as `workflow-plan-<UTC-timestamp>.json`. The actual runner invocation validates the plan and role skills before starting workers, so a separate `--dry-run` is an optional preview, not a required workflow step. Use it only when the user asks to preview the plan. Before launch, tell the user the workflow goal and ordered step titles with brief task descriptions and dependencies; continue unless the user asks to review or revise the plan.
5. For **every first task workflow**, use `--timeout-seconds 1800 --retries 0`. The 1800-second hard limit is per worker process, not the whole workflow. Ordinary retries default to 0 and are capped at 1; result-format and process-crash retries are disabled. One truncation continuation may still run, so a step can start at most 2 workers by default or 3 with `--retries 1`. See the reference for retry rules and Windows worker-guard recovery.
6. For every actual workflow run, pass `--live-log` with a new, unique UTC-timestamped path in that task's `logs/` folder:
   `tickets/<ID>-<slug>/logs/agent-subtasks-YYYYMMDDTHHMMSSZ.log`
   The runner truncates an existing file at that path. Keep the plan, live log, and any shell-captured console output in the same task folder; shell redirection is not performed by the runner. Ticket materials remain untracked. If a timestamped path exists, add a numeric suffix before `.log`.

Run one actual `run_workflow.py` invocation for the original workflow. Replace the task path and timestamp; include the required first-workflow flags:

Windows PowerShell:

```powershell
py -3 .\.pi\skills\subtask-orchestrator\scripts\run_workflow.py ".\tickets\<ID>-<slug>\workflow-plan-<timestamp>.json" --workspace . --timeout-seconds 1800 --retries 0 --live-log ".\tickets\<ID>-<slug>\logs\agent-subtasks-<timestamp>.log" 2>&1 | Tee-Object ".\tickets\<ID>-<slug>\logs\workflow-console-<timestamp>.log"
```

macOS or Linux:

```bash
python3 .pi/skills/subtask-orchestrator/scripts/run_workflow.py "tickets/<ID>-<slug>/workflow-plan-<timestamp>.json" --workspace . --timeout-seconds 1800 --retries 0 --live-log "tickets/<ID>-<slug>/logs/agent-subtasks-<timestamp>.log" 2>&1 | tee "tickets/<ID>-<slug>/logs/workflow-console-<timestamp>.log"
```

If the user explicitly requests a plan preview, `--dry-run` can be run separately before the actual workflow. It validates without launching Pi and does not count as the actual worker workflow.

Generate the UTC timestamp from the system clock (`Get-Date (Get-Date).ToUniversalTime() -Format 'yyyyMMddTHHmmssZ'` in PowerShell; `date -u +%Y%m%dT%H%M%SZ` in bash). Do not pipe a live worker command through `tail`, which can buffer or hide output; run directly or stream and save it with `tee`/`Tee-Object`.

For troubleshooting an incomplete or failed worker, optionally add `--artifacts-dir <new-path-outside-workspace>` to the actual run command. The retained artifacts include the raw `worker-events.jsonl` stream for failed or incomplete attempts that produced a stream; successful attempts' event streams are removed. Without this option, raw event streams remain temporary and are deleted. Retained prompts and event data may include task text, tool inputs and results, and project details, so enable artifact retention only when needed and store the directory according to project data-handling requirements. See the [plan-format reference](references/plan-format.md) for details.

## Monitor, verify, and update the plan

Once a workflow starts, share the runner's printed live-log path and follow command with the user, then wait for the active worker—and the runner—to finish before inspecting results. Run workers sequentially. When the configured model is local, assume workers share one GPU: wait for each process to exit and do not repeatedly poll, reread logs, ping, or interrupt it unless troubleshooting requires it. A timeout checkpoint is progress information, not evidence of a stall; wait for the hard worker limit. The runner's exact step, dependency, output, retry, continuation, and timeout behavior is defined in the [plan-format reference](references/plan-format.md), against the implementation at `scripts/run_workflow.py` and its tests. For Windows timeout drains and stale-guard recovery after abrupt runner exit, follow the [Windows worker lifecycle reference](references/plan-format.md#windows-worker-lifecycle), including its operator checks before recovery.

Accept only a valid `completed` worker result, then inspect the actual changed paths and verification evidence. A malformed or missing result is not completion even if files exist. For a developer handoff, check the changed paths, expected behavior, scenarios, and actual build/static-check commands and results; record a concrete blocker for any applicable check not run. A copy-only handoff is not a verified implementation. After each stage, pass confirmed results to the assigned planner to update `PLAN.md`; verify status updates before dependent stages and before closing. Do not report planned or unrun checks as successful. If the runner uses `--continue-on-error`, this does not bypass a failed dependency or make the overall workflow successful; use it only when the plan deliberately permits independent work to continue.

### Completion reconciliation

Before the final response, record in task metadata a reconciliation of every original acceptance criterion and each required role/stage. For each, cite its completed worker result and actual artifact or check evidence, or mark it outstanding with its owner and blocker. Include planned but unstarted work, required reports, and applicable build, unit, and UI checks; inspect the named artifacts rather than relying on a worker's status alone. If a step fails or returns invalid output, preserve diagnostics and partial state, report the blocker, and stop before dependent stages. Start a new workflow only after the user explicitly directs it. Report the task as complete only when every criterion and required stage is verified; otherwise report partial work and all remaining stages and limitations. The runner does not enforce this reconciliation or restrict the lead's tools; this is a procedural gate, not a sandbox.

## Stop after a failed workflow

After the single actual runner invocation ends, inspect its report, live log, retained artifacts, and workspace diff. Preserve partial changes and record the blocker, missing deliverables, and stages not run in task metadata. The runner fails closed when a worker has no valid completed result, so a missing final response is not a completion.

For timeouts, incomplete tool calls, invalid worker output, or other failures, stop after recording the evidence. Do not start a recovery workflow, change the plan or prompt and run again, or invoke a second runner for the same task unless the user explicitly directs a new workflow. If the user directs a new workflow, inspect the partial state first and prepare a fresh plan for only the still-needed work. A planner's failed or missing result leaves planning incomplete; do not implement until the user-directed workflow returns a valid completed planner result and the lead verifies its plan.

## Prerequisites and safety

- Pi CLI and a configured provider must be available. Project `.pi` resources require project trust. The runner is not a sandbox; workers run with the current user's permissions.
- Workers share one workspace; failed attempts may leave partial changes and are not rolled back. Preserve and inspect that state before reporting; if the user directs a new workflow, inspect it again before preparing the new plan.
- Do not put secrets in plans, task files, or logs. Logs may contain prompts, commands, and project details; keep them in the untracked task folder and out of commits.
- The runner sets its child-recursion markers and prevents nested workflow starts. Do not start another Pi process, coding agent, or workflow runner from a child worker.
- Optional retained artifacts are distinct from task-local workflow logs; see the reference for `--artifacts-dir` constraints and other CLI behavior.
