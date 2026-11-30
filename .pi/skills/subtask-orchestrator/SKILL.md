---
name: subtask-orchestrator
description: "Plans and runs repository work by launching sequential, one-shot Pi CLI workers with explicit project role skills. Use when AGENTS.md requires role delegation or a task has multiple bounded steps, role handoffs, or dependencies; handle tasks that need no delegation in the current Pi session."
---

# Subtask orchestrator

Use this workflow when `AGENTS.md` requires specialist delegation or when a task needs multiple bounded steps, ordered handoffs, or dependencies; handle work that needs no delegation directly only when no specialist has been assigned. The current Pi session is the workflow lead. It frames the task, assigns roles, hands off context and dependencies, monitors work, and verifies actual reports and artifacts. Follow [`AGENTS.md`](../../../AGENTS.md) for mandatory roles, ownership, and project-wide gates. **Before planning any delegated workflow, read this full skill and the [plan-format reference](references/plan-format.md).** The reference is the single detailed source for runner behavior, plan/result schemas, and CLI options; this skill is the lead's operational procedure and project recovery policy.

## Fail-closed lead boundary

Before the first edit, classify the requested change against `AGENTS.md` and dispatch each required owner. The lead writes task/workflow metadata and inspects results read-only; the owner creates and changes specialist deliverables. For code repair, hand off affected paths, failure evidence, and required checks so the developer can inspect the source, author the fix, and return build/static-check results. A lead-authored source payload in task metadata or logs for a developer to copy is not an implementation handoff, and a write-only copy step does not verify a repair. Let each owner inspect relevant repository evidence and validate assertions independently; do not require it to accept unverified lead claims or forbid the inspection needed for its role. This applies to small changes, scaffolding, and corrections discovered after a completed step. Wait for a valid `completed` result and verify the deliverable before dependent stages; route defects back to the owner with evidence. A failed runner or recovery, invalid/missing output, or inconvenient delegation never authorizes takeover or dependent work. After the one permitted recovery workflow for a failure class fails, is blocked, times out, or cannot be verified, stop and report the diagnostics, blockers, partial changes, missing deliverables, and unrun stages.

**Workflow-tooling scope:** For any task not explicitly about maintaining the workflow tooling, neither the lead nor a product-task specialist may edit, instrument, or add diagnostic writes to `.pi/skills/subtask-orchestrator/scripts/run_workflow.py`, its tests, or its prompt/event-handling code. Use existing diagnostics and the recovery procedure below. If the permitted recovery fails or cannot be verified, stop and report the blocker; do not change the runner to continue the original task. Runner maintenance requires a separate, explicitly requested task with the appropriate developer and tester assigned.

## Plan and run a workflow

1. Read `AGENTS.md`, `TASK.md`, existing task materials, and applicable domain documents. Follow [`tickets/README.md`](../../../tickets/README.md) for the task folder and artifacts. Save the original request in `TASK.md` before delegation or implementation.
2. Apply the required role triggers in `AGENTS.md`. For a planner-required task, assign a separate `planner` after saving `TASK.md` and before implementation; verify its usable `PLAN.md` before proceeding. Record whether actual UI and database/persistence areas exist. Skills or docs alone do not establish either domain. When both exist, include separate pre-implementation `ux-ui-expert` and `database-developer` assessments; if one exists, include its assessment before implementation when affected. Pass findings forward through dependencies. Preserve prototype approval and data-owner decisions.
3. Prepare a version 1 JSON plan with 1–10 ordered steps. Give each step one explicit role skill, a bounded task, nonempty acceptance criteria, and dependencies only on earlier steps. Include confirmed context, constraints, paths, and edge cases because workers do not inherit this conversation. Steps run sequentially; dependencies pass results and do not create parallel execution. See the reference for the exact schema and worker-result contract.

   **Post-test version handoff:** Implementation steps must return completed implementation/build/static-check handoffs before tester stages; never wait for future tester reports inside a one-shot implementation step. When an applicable developer skill requires a package-version increment after all required checks pass, add a separate post-test developer step. Assign exactly one owner for a shared manifest before editing it, then schedule any checks affected by the metadata change after the edit with their usual verification owner. Omit this step when no applicable package/version field requires a change.
4. Save the plan in the task folder as `workflow-plan-<UTC-timestamp>.json` and run the runner from the repository root with `--dry-run`. Correct any validation or role-skill errors before starting workers. Before launch, tell the user the workflow goal and ordered step titles with brief task descriptions and dependencies; continue unless the user asks to review or revise the plan.
5. For **every first task workflow**, use `--timeout-seconds 1800 --retries 0`, regardless of model type. The 1800-second hard limit is per worker process, not the whole workflow. These are project policy settings; do not substitute the runner's CLI defaults. The runner contract and all other options are in the reference.
6. For every actual workflow run, pass `--live-log` with a new, unique UTC-timestamped path in that task's `logs/` folder:
   `tickets/<ID>-<slug>/logs/agent-subtasks-YYYYMMDDTHHMMSSZ.log`
   The runner truncates an existing file at that path. Keep the plan, live log, and any shell-captured console output in the same task folder; shell redirection is not performed by the runner. Ticket materials remain untracked. If a timestamped path exists, add a numeric suffix before `.log`.

Example invocations (replace the task path and timestamp; include the required first-workflow flags on the actual run):

Windows PowerShell:

```powershell
py -3 .\.pi\skills\subtask-orchestrator\scripts\run_workflow.py ".\tickets\<ID>-<slug>\workflow-plan-<timestamp>.json" --workspace . --dry-run
py -3 .\.pi\skills\subtask-orchestrator\scripts\run_workflow.py ".\tickets\<ID>-<slug>\workflow-plan-<timestamp>.json" --workspace . --timeout-seconds 1800 --retries 0 --live-log ".\tickets\<ID>-<slug>\logs\agent-subtasks-<timestamp>.log" 2>&1 | Tee-Object ".\tickets\<ID>-<slug>\logs\workflow-console-<timestamp>.log"
```

macOS or Linux:

```bash
python3 .pi/skills/subtask-orchestrator/scripts/run_workflow.py "tickets/<ID>-<slug>/workflow-plan-<timestamp>.json" --workspace . --dry-run
python3 .pi/skills/subtask-orchestrator/scripts/run_workflow.py "tickets/<ID>-<slug>/workflow-plan-<timestamp>.json" --workspace . --timeout-seconds 1800 --retries 0 --live-log "tickets/<ID>-<slug>/logs/agent-subtasks-<timestamp>.log" 2>&1 | tee "tickets/<ID>-<slug>/logs/workflow-console-<timestamp>.log"
```

Generate the UTC timestamp from the system clock (`Get-Date (Get-Date).ToUniversalTime() -Format 'yyyyMMddTHHmmssZ'` in PowerShell; `date -u +%Y%m%dT%H%M%SZ` in bash). Do not pipe a live worker command through `tail`, which can buffer or hide output; run directly or stream and save it with `tee`/`Tee-Object`.

For troubleshooting an incomplete or failed worker, optionally add `--artifacts-dir <new-path-outside-workspace>` to the actual run command. The retained artifacts include the raw `worker-events.jsonl` stream for failed or incomplete attempts that produced a stream; successful attempts' event streams are removed. Without this option, raw event streams remain temporary and are deleted. Retained prompts and event data may include task text, tool inputs and results, and project details, so enable artifact retention only when needed and store the directory according to project data-handling requirements. See the [plan-format reference](references/plan-format.md) for details.

## Monitor, verify, and update the plan

Once a workflow starts, share the runner's printed live-log path and follow command with the user, then wait for the active worker—and the runner—to finish before inspecting results. Run workers sequentially. When the configured model is local, assume workers share one GPU: wait for each process to exit and do not repeatedly poll, reread logs, ping, or interrupt it unless troubleshooting requires it. A timeout checkpoint is progress information, not evidence of a stall; wait for the hard worker limit. The runner's exact step, dependency, output, retry, continuation, and timeout behavior is defined in the [plan-format reference](references/plan-format.md), against the implementation at `scripts/run_workflow.py` and its tests.

Accept only a valid `completed` worker result, then inspect the actual changed paths and verification evidence. A malformed or missing result is not completion even if files exist. For a developer handoff, check the changed paths, expected behavior, scenarios, and actual build/static-check commands and results; record a concrete blocker for any applicable check not run. A copy-only handoff is not a verified implementation. After each stage, pass confirmed results to the assigned planner to update `PLAN.md`; verify status updates before dependent stages and before closing. Do not report planned or unrun checks as successful. If the runner uses `--continue-on-error`, this does not bypass a failed dependency or make the overall workflow successful; use it only when the plan deliberately permits independent work to continue.

### Completion reconciliation

Before the final response, record in task metadata a reconciliation of every original acceptance criterion and each required role/stage. For each, cite its completed worker result and actual artifact or check evidence, or mark it outstanding with its owner and blocker. Include planned but unstarted work, required reports, and applicable build, unit, and UI checks; inspect the named artifacts rather than relying on a worker's status alone. If a step fails or returns invalid output, apply the recovery rules below before proceeding to dependent work. After successful recovery, schedule and verify the remaining stages. Report the task as complete only when every criterion and required stage is verified; otherwise report partial work and all remaining stages and limitations. The runner does not enforce this reconciliation or restrict the lead's tools; this is a procedural gate, not a sandbox.

## Lead-managed recovery policies

Runner-level retries and its one eligible incomplete-response continuation are automatic runner behavior. The policies below are separate, lead-managed workflows; do not treat them as retries or replay a whole failed task.

### After a hard timeout

If a worker reaches the hard timeout and work remains, do not rerun the same large task. Inspect and preserve its partial workspace state, then create **one** recovery workflow with 3–10 small, bounded steps for unfinished work. Assign the same role skill to every step, pass partial changes and needed completed dependency results, and run sequentially with `--timeout-seconds 3600 --retries 0`. The 3600-second hard limit applies to each worker step. Local-model workers still share one GPU and run one at a time. If any recovery step reaches its hard limit, stop and report; do not create another timeout recovery without user direction.

### After exhausted non-timeout failure

Use this only after the runner has finished its automatic attempt handling. First inspect diagnostics, attempt/continuation history, reports, workspace status/diff, and partial deliverables; preserve partial work. Recovery is permitted only for a transient worker/process/event-stream/output failure or a feasible incomplete deliverable that can be continued safely without an unresolved prerequisite or decision. Do not infer recoverability from status alone. A concrete blocker (including unavailable access/tools, unresolved requirements, or unsafe/unclear partial state) means stop and report. A worker `blocked` result is a blocker unless evidence shows that obstacle is resolved.

For an eligible failure, create **exactly one** fresh workflow with one bounded step using the same failed role/skill. Pass the original task and acceptance criteria, necessary completed dependency results, diagnostics and attempt/continuation history, and inspected partial state. Limit the step to completing or repairing that role-owned deliverable; use `--retries 0`. The runner's one eligible continuation remains governed by its existing rules. Do not use `--continue-on-error` to bypass a failed prerequisite. If recovery is unsuccessful, blocked, times out, or cannot be verified, stop and report diagnostics, partial changes, missing deliverable, and unrun stages. Do not recover again or take over. Resume only after a valid completed result is verified, then prepare a fresh workflow for only the remaining stages in their original order.

A failed planner step is a hard implementation gate: only a planner recovery may create or complete `tickets/<ID>-<slug>/PLAN.md`. Do not implement until the planner returns `completed` and the lead verifies that the plan exists and is usable.

## Prerequisites and safety

- Pi CLI and a configured provider must be available. Project `.pi` resources require project trust. The runner is not a sandbox; workers run with the current user's permissions.
- Workers share one workspace; failed attempts may leave partial changes and are not rolled back. Inspect workspace state before any permitted recovery.
- Do not put secrets in plans, task files, or logs. Logs may contain prompts, commands, and project details; keep them in the untracked task folder and out of commits.
- The runner sets its child-recursion markers and prevents nested workflow starts. Do not start another Pi process, coding agent, or workflow runner from a child worker.
- Optional retained artifacts are distinct from task-local workflow logs; see the reference for `--artifacts-dir` constraints and other CLI behavior.
