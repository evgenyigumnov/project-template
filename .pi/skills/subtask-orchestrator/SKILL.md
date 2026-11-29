---
name: subtask-orchestrator
description: "Plans and runs repository work by launching sequential, one-shot Pi CLI workers with explicit project role skills. Use when AGENTS.md requires role delegation or a task has multiple bounded steps, role handoffs, or dependencies; handle tasks that need no delegation in the current Pi session."
---

# Subtask orchestrator for Pi

Use the current Pi session as the workflow lead, not as a substitute for assigned specialists. The lead frames the task, assigns roles, hands off context and dependencies, monitors execution, and validates returned reports and artifacts against acceptance criteria. It may manage orchestrator-owned ticket/workflow metadata (such as `TASK.md` and runner-plan JSON) and perform read-only review, but it must not edit specialist-owned artifacts. When a specialist is required or assigned, the lead must not take over that specialist's implementation, tests, or owned documentation, including finishing partial work or fixing review findings. Route defects and missing work back to the responsible specialist with evidence; do not silently do their work. Tasks that do not require delegation may be handled in the current session. The runner at `scripts/run_workflow.py` starts a separate Pi process for each planned step and explicitly supplies that step's role skill.

## Fail-closed lead gate

**Required specialist work stays stopped until its assigned workflow stage returns a valid `completed` result and the lead verifies the deliverable.** The lead may coordinate, manage workflow/ticket metadata, and inspect results read-only; it may not implement, test, or author the specialist's work. A failed runner or recovery, an inconvenient delegation, or invalid/missing output never permits direct takeover. After the single permitted task-level recovery workflow for that failure class fails, is blocked, times out, or cannot be verified, stop and report diagnostics, blockers, partial changes, missing deliverables, and unrun stages. Do not start dependent work or resume implementation. Direct work in the current session is permitted only when delegation is not required and no specialist has been assigned.

The runner is the Python script `.pi/skills/subtask-orchestrator/scripts/run_workflow.py`, invoked from the repository root. Pi's `--skill` option loads instructions for a Pi process; `pi --skill subtask-orchestrator` is **not** the workflow runner and does not launch this workflow. Run the script, for example:

Windows PowerShell:

```powershell
py -3 .\.pi\skills\subtask-orchestrator\scripts\run_workflow.py ".\tickets\7-fix-login-timeout\workflow-plan-20261128T172827Z.json" --workspace . --live-log ".\tickets\7-fix-login-timeout\logs\agent-subtasks-20261128T172827Z.log"
```

macOS or Linux:

```bash
python3 .pi/skills/subtask-orchestrator/scripts/run_workflow.py "tickets/7-fix-login-timeout/workflow-plan-20261128T172827Z.json" --workspace . --live-log "tickets/7-fix-login-timeout/logs/agent-subtasks-20261128T172827Z.log"
```

Substitute the current task's plan and a unique live-log path inside its ticket folder. The existing timeout, retry, recovery, and role-ownership rules below remain in force.

## Workflow

1. Use this workflow when `AGENTS.md` requires specialist role delegation or when separate worker contexts and ordered handoffs materially help. Handle questions and small changes that need no role delegation directly in the current Pi session.
2. Read the repository's `AGENTS.md`, task materials, and relevant project docs. For implementation work, create the ticket folder and `TASK.md` first as required by `AGENTS.md` and `tickets/README.md`.
3. When `AGENTS.md` requires a planner, assign a separate planner worker after saving `TASK.md` and before developer steps; do not substitute for that specialist or author its `PLAN.md`. The workflow lead prepares the runner's version 1 JSON plan with 1–10 steps. Every step has a unique ID, title, `skill`, bounded task, nonempty acceptance criteria, and dependencies only on earlier steps. The `skill` must match a directory under `.pi/skills/` that contains `SKILL.md`. Put confirmed repository findings, requirements, constraints, paths, decisions, and relevant edge cases in the plan; workers do not inherit this conversation. Inventory whether the project actually has user-facing UI and a database/persistence area (role skills or documentation alone do not establish a domain), and ensure the planner records both findings in the staged `PLAN.md`. When both areas are present, include separate `ux-ui-expert` and `database-developer` assessment steps before implementation; either specialist may determine their domain is unaffected, but neither role may be silently omitted. When only one area exists, include its specialist assessment before implementation if that domain is affected. Declare dependencies so findings reach later steps, and preserve the approved-prototype and data-ownership rules in `AGENTS.md`.
4. Read `references/plan-format.md`. Save the plan as a JSON file inside its ticket folder at `tickets/<ID>-<slug>/` (for example `tickets/7-fix-login-timeout/workflow-plan-20261128T172827Z.json`) and run the runner with `--dry-run`. The dry run validates the plan, confirms each role skill exists, and shows each child command without launching Pi.
5. Before launching workers, tell the user the workflow goal and ordered step titles with a short task description and dependencies. Continue directly unless the user asks to review or revise the plan.
6. Run the script from the target repository root.

   Windows PowerShell:

   ```powershell
   py -3 .\.pi\skills\subtask-orchestrator\scripts\run_workflow.py ".\tickets\<ID>-<slug>\workflow-plan-<UTC-timestamp>.json" --workspace . --live-log ".\tickets\<ID>-<slug>\logs\agent-subtasks-<UTC-timestamp>.log"
   ```

   macOS or Linux:

   ```bash
   python3 .pi/skills/subtask-orchestrator/scripts/run_workflow.py "tickets/<ID>-<slug>/workflow-plan-<UTC-timestamp>.json" --workspace . --live-log "tickets/<ID>-<slug>/logs/agent-subtasks-<UTC-timestamp>.log"
   ```

   Always pass `--live-log` for a task workflow so the run log stays with that task (step 9), using the same `<ID>-<slug>` folder as `TASK.md`. Keep the plan JSON, the live log, and any shell-captured console log under the ticket's `<ID>-<slug>/` folder. The runner reads the plan JSON from the path you pass and does not relocate it, so it stays where you save it; the live log is written to the path you pass and is not moved or copied. Unlike `--artifacts-dir`, which must stay outside the workspace and is retained only after the run, the plan JSON and the live log are simply read from or written to the path you give. Redirect any shell-captured stdout/stderr (for example a `tee` output) into the same ticket folder next to the live log, because the runner does not capture or redirect shell output:

   Windows PowerShell:

   ```powershell
   py -3 .\.pi\skills\subtask-orchestrator\scripts\run_workflow.py ".\tickets\7-fix-login-timeout\workflow-plan-20261128T172827Z.json" --workspace . --live-log ".\tickets\7-fix-login-timeout\logs\agent-subtasks-20261128T172827Z.log" 2>&1 | Tee-Object ".\tickets\7-fix-login-timeout\logs\workflow-console-20261128T172827Z.log"
   ```

   macOS or Linux:

   ```bash
   python3 .pi/skills/subtask-orchestrator/scripts/run_workflow.py "tickets/7-fix-login-timeout/workflow-plan-20261128T172827Z.json" --workspace . --live-log "tickets/7-fix-login-timeout/logs/agent-subtasks-20261128T172827Z.log" 2>&1 | tee "tickets/7-fix-login-timeout/logs/workflow-console-20261128T172827Z.log"
   ```

   Add `--model <model-id>` only when intentionally overriding Pi's configured model. If `--model` is omitted, the runner leaves model selection to Pi's configured default; `PI_WORKFLOW_MODEL` is ignored for model selection. Use `--timeout-seconds`, `--timeout-checkpoint-seconds`, `--retries 0|1`, `--max-summary-chars`, `--pi-bin`, or `--artifacts-dir` only when the task calls for them. For a local-model task following the project timeout recovery policy, use `--timeout-seconds 1800 --retries 0` for the first workflow and `--timeout-seconds 3600 --retries 0` for its one recovery workflow after a hard timeout. Artifacts are optional; the runner refuses to overwrite an existing destination and requires it to be outside the workspace.

   Do not pipe a live, long-running worker command through `tail`: it may buffer or hide output and make a quiet command appear inactive. Run the command directly or stream and save it with `tee` (`Tee-Object` in PowerShell). The runner's `--timeout-checkpoint-seconds` only reports progress, including an active command's quiet duration; it does not kill the worker. `--timeout-seconds` remains the hard worker limit. The live `tee`/`Tee-Object` examples above capture workflow-runner output; keep those logs in the task folder.
7. The runner executes steps sequentially in the listed order. `depends_on` controls which completed results are included in a worker's prompt; it does not reorder steps or run them in parallel. With `--continue-on-error`, a step runs only when every declared dependency completed; if any dependency failed or was skipped, that step is marked `not_run` with a reason naming the unresolved dependency IDs. Independent later steps may still run, but the overall workflow remains failed. Without the flag, later steps remain stopped after a failure. A worker receives the workflow map, shared context, its task and acceptance criteria, and details only for declared dependencies.
8. Each child starts in one-shot JSON mode, without a saved session or automatic skill discovery, and receives exactly its assigned role skill through Pi's `--skill` option. The first instruction in its prompt requires it to read and apply that skill before other work. Normal `AGENTS.md` context discovery stays enabled. The child must return raw JSON matching the result schema in `references/plan-format.md`.
9. The runner streams readable summaries from the orchestrator and every worker attempt into one flushed live log. For every task workflow, pass `--live-log` with a unique path inside that task's ticket folder:

   ```text
   tickets/<ID>-<slug>/logs/agent-subtasks-YYYYMMDDTHHMMSSZ.log
   ```

   `<ID>-<slug>` is the task folder required by `AGENTS.md` and `tickets/README.md`; the timestamp is the UTC start of the run, for example `agent-subtasks-20261128T172827Z.log`. Take it from the system clock instead of typing it by hand: `Get-Date (Get-Date).ToUniversalTime() -Format 'yyyyMMddTHHmmssZ'` in PowerShell, or `date -u +%Y%m%dT%H%M%SZ` in bash. The runner creates the missing `logs/` directory and truncates an existing file at the given path, so never reuse a name.

Any shell-captured stdout/stderr (for example a `tee` or `Tee-Object` output) is redirection performed by the shell, not by the runner, so it is not captured or relocated: redirect it into the same ticket folder next to the live log, as shown in step 6. The runner reads the plan JSON from the path you pass and does not move it, and it writes the live log to the path you pass without copying it; only `--artifacts-dir` is relocated, and it must stay outside the workspace. If the timestamped path already exists, add a numeric suffix before `.log`. Give every workflow, including a separate recovery workflow, its own file in that task's `logs/` folder.

   When `--live-log` is omitted the runner still writes a per-run log of its own to the system temporary directory (`pi-project-workflow-<workspace-digest>-<pid>.log`). Use that fallback only when the run has no ticket folder, and record the printed path in the task. Either way the runner prints the log path and a follow command when execution starts. The log can contain commands and project details, so treat it as potentially sensitive and keep it out of commits: ticket materials, including `logs/`, stay untracked according to `tickets/README.md`.

   When the configured model is local, assume all workers share one GPU: keep them sequential, wait for the active worker to exit, and do not repeatedly poll, reread the log, ping, or interrupt it unless troubleshooting requires it. Once started, share the printed path and follow command with the user, then wait for the runner to finish.
10. The runner allows the configured `--retries` (0 or 1) for eligible generic non-timeout process failures and worker `blocked`/`failed` results. Those generic retries are distinct from incomplete-response continuation. Hard timeouts are not retried, and every internal attempt in one workflow uses the same `--timeout-seconds` value.

   **Incomplete-response continuation:** The runner may start at most one fresh, one-shot continuation per step, using the same assigned role skill. It triggers only when the final assistant `message_end.message.stopReason` is exactly `length`, or when an initial worker normally exits successfully and its final output is specifically an unbalanced/incomplete worker-result JSON object. An explicit `length` may permit continuation despite a nonzero exit, but not after a launch failure, hard timeout, final assistant `aborted`/`error`, or final Pi error. Historical tool-command errors alone do not override the authoritative final assistant message. The fallback does not apply to complete schema-invalid or ambiguous output. The continuation receives the original task/dependency context and a capped excerpt; it is not a replay or a generic retry. It must itself return a strict-schema-valid result with `status: completed` for the step to succeed or satisfy dependencies. A blocked/failed, invalid, or still-incomplete continuation fails the step; there is no second continuation or generic retry afterward. Generic eligible failures and worker `blocked`/`failed` results retain their configured retry behavior; a hard timeout never retries or continues.

   At each `--timeout-checkpoint-seconds` interval, it reports progress and the quiet duration of any active shell command without terminating that worker. The `--timeout-seconds` hard limit still terminates a worker that exceeds its maximum runtime. Do not pipe long-running worker commands through `tail`, which may buffer or hide their output; run them directly or stream/log with `tee` or `Tee-Object`. By default, later steps do not run after a failed step. With `--continue-on-error`, only steps with all dependencies completed run; failed/skipped dependencies cause `not_run` with their IDs in the reason, while independent steps can run and the workflow remains failed.

   Project timeout recovery after a 30-minute hard timeout is a separate, deliberate workflow, not an automatic runner retry. If work remains, do not replay the same large task as one prompt. Prepare one recovery plan with 3–10 small, bounded steps for the unfinished work; assign the same role skill to every step and pass along partial workspace changes and dependency results. Run the recovery workflow with `--timeout-seconds 3600 --retries 0`. The 60-minute hard limit applies to each worker step, not the full recovery workflow; each step is a fresh one-shot Pi process using the same skill. The runner executes those steps sequentially, so a local model uses the shared GPU one worker at a time. Checkpoint silence is only a progress report, not a stall or failure signal; do not treat it as a reason to stop or recover, and wait for the hard timeout. If a recovery step reaches its hard `--timeout-seconds` limit, stop and report it rather than creating another recovery workflow without user direction. Review the report and actual workspace diff, verify requested changes proportionately, and record unresolved checks or blockers.

## Exhausted non-timeout worker recovery

When the runner marks a step unsuccessful after its automatic attempt handling (configured generic retries where applicable and any eligible one-time incomplete-response continuation), classify the failure. This is one separate, task-level recovery workflow for a recoverable non-timeout failure; it does not alter internal retry/continuation rules. A hard timeout is handled only by the project timeout-recovery policy above.

First inspect the runner diagnostics and reports, current workspace status/diff, and any partial deliverable. A transient worker/process/event-stream or output failure, or a feasible but incomplete deliverable, may be recoverable when no external prerequisite or decision remains unresolved and partial changes can be continued safely. Do not infer recoverability from status alone. Stop and report concrete blockers such as unavailable access, missing prerequisites/tools, unresolved requirements, or partial state whose ownership or safety is unclear. Treat a worker `blocked` result as a blocker unless evidence clearly establishes that its obstacle is already resolved. Preserve all partial workspace changes; do not reset or overwrite them.

For an eligible failure, prepare one fresh workflow plan containing exactly one bounded recovery step, assigned to the same role/skill as the failed step. Pass the original task and acceptance criteria, required completed dependency results, the failure diagnostics and attempt/continuation history, and a concise inspection of the partial workspace state. The step must complete or repair only the failed role-owned deliverable. Run this workflow with `--retries 0`; the runner's existing eligible one-time incomplete-response continuation remains governed by its original rules. Do not use `--continue-on-error` to bypass the failed step or its prerequisites. Save a new plan and unique ticket-local live log as required for every workflow run.

If the recovery step ultimately fails, returns a blocker, hard-times out, or fails deliverable verification, stop and report the diagnostics, partial changes, missing deliverable, and stages not run. Do not launch another recovery workflow and do not take over the specialist's implementation, planning, tests, or documentation. Resume remaining workflow stages only after the same-role recovery worker returns a valid `completed` result and the lead verifies the actual deliverable against its acceptance criteria. Then prepare a fresh workflow for only the remaining uncompleted stages, in their original order, passing verified earlier dependency results and recovery findings in context; do not rerun completed stages unless necessary and justified.

A failed planner step is a strict gate: recovery must be assigned to `planner`, and implementation must remain stopped until that worker returns `completed` and the lead verifies that the required `tickets/<ID>-<slug>/PLAN.md` exists and is usable. The lead may not create, finish, or substitute for the planner's plan. If the planner recovery fails or is blocked, stop and report; do not proceed to implementation.

## Prerequisites and boundaries

- The Pi CLI and a provider configured for Pi must already be available. This skill does not install Pi or configure credentials.
- Project-local `.pi` resources are governed by Pi project trust. Start from a Pi session where the user has trusted the repository; non-interactive runs without a saved trust decision may skip project skills. The runner does not silently add `--approve`.
- Pi tools run with the permissions of the user. The runner is not a security sandbox; use only in an appropriately trusted workspace.
- Workers share the target workspace and run one at a time. A failed attempt may leave partial changes; the runner does not roll them back. Inspect the workspace before retrying or continuing.
- Child Pi processes receive `PI_WORKFLOW_CHILD=1` and `PI_WORKFLOW_DEPTH=1`. The runner refuses nested workflow starts.
- The runner uses a nonblocking OS-managed lock to prevent overlapping workflows for the same workspace: POSIX platforms, including Linux, use `fcntl.flock`; Windows uses `msvcrt` byte-range locking. The lock is OS-managed; a leftover marker file alone is not proof of an active run and can be reused after the process exits, including an abnormal exit. If the runner reports `another sequential Pi workflow is already running in this workspace`, check for another active runner using that workspace; do not delete the marker as routine recovery. The portable regression test exercises the native backend on its host: the unit-test report confirms Windows coverage, but actual Linux/POSIX test execution remains unverified unless that report records a Linux run.
- Do not pass secrets in plans or task files. Optional retained artifacts and the live log may contain prompts, source context, command output, and project details. Keep the live log in the task folder and do not stage or commit `tickets/<ID>-<slug>/logs/`.

## References

- [Version 1 plan, worker result, and CLI controls](references/plan-format.md)
- [Pi skills: project discovery and explicit skill loading](https://docs.pi.dev/latest/skills)
- [Pi CLI: JSON mode, sessions, `--skill`, and `--no-skills`](https://docs.pi.dev/latest/cli)
- [Pi JSON event stream](https://docs.pi.dev/latest/json)
- [Sequential Pi workflow runner](scripts/run_workflow.py)
