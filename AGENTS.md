# Task Workflow and Pi Skills

The main Pi session is the workflow lead: it frames the task, assigns specialists, hands off context and dependencies, monitors their work, and validates returned reports and artifacts against acceptance criteria. Before implementation, create a task folder according to `tickets/README.md` and put a `TASK.md` in it containing the user's original request. When the rules below require role assignments or a task has multiple stages, follow `.pi/skills/subtask-orchestrator/SKILL.md` and invoke its Python runner, `.pi/skills/subtask-orchestrator/scripts/run_workflow.py`, to launch separate one-shot Pi workers, pass along context, and receive structured reports. Do not delegate or edit files until the task context has been saved.

## Fail-Closed Orchestration Gate

**When a specialist is required or assigned, the lead must stop and delegate through the workflow runner before that specialist-owned work proceeds.** The lead may frame the task, save context, manage workflow/ticket metadata, coordinate workers, and perform read-only validation. It must not implement, test, or author the specialist's deliverable. A failed runner, failed recovery, inconvenient delegation, or missing/invalid worker output never authorizes the lead to take over or continue that work directly. After the single permitted task-level recovery workflow for that failure class fails, is blocked, times out, or cannot be verified, stop; report the diagnostics, blockers, partial changes, missing deliverables, and stages not run. Resume only after a valid completed specialist result is verified. Direct work in the current session is allowed only when no rule requires delegation and no specialist has been assigned.

Use the Python workflow runner from the repository root; it is `.pi/skills/subtask-orchestrator/scripts/run_workflow.py`. It launches one-shot Pi workers. Pi's `--skill` option loads a skill for a Pi process; `pi --skill subtask-orchestrator` is **not** a workflow-runner invocation and does not replace running this script.

Windows PowerShell:

```powershell
py -3 .\.pi\skills\subtask-orchestrator\scripts\run_workflow.py ".\tickets\7-fix-login-timeout\workflow-plan-20261128T172827Z.json" --workspace . --live-log ".\tickets\7-fix-login-timeout\logs\agent-subtasks-20261128T172827Z.log"
```

macOS or Linux:

```bash
python3 .pi/skills/subtask-orchestrator/scripts/run_workflow.py "tickets/7-fix-login-timeout/workflow-plan-20261128T172827Z.json" --workspace . --live-log "tickets/7-fix-login-timeout/logs/agent-subtasks-20261128T172827Z.log"
```

Replace the example ticket path and timestamp with the current task's plan and unique ticket-local live-log path.

## Lead and Specialist Boundaries

When a specialist role is required or assigned, the lead must not take over that specialist's implementation, tests, or owned documentation—not even to finish a task after a partial result or fix a defect discovered during review. The lead may manage orchestrator-owned ticket/workflow metadata (such as `TASK.md` and runner-plan JSON), coordinate dependencies, monitor execution, and perform read-only review of changes and evidence. It validates whether acceptance criteria are met but does not substitute its own work for the specialist's deliverable or edit specialist-owned artifacts. Route defects and missing work back to the responsible specialist with the evidence and expected correction; if an owner is missing, assign or request the appropriate role. A planner maintains `PLAN.md`, testers own tests and test reports, and the technical writer owns documentation assigned to them. Direct work in the current session is appropriate only when the task does not require specialist delegation.

## Required Triggers and Stages

1. For every task that changes application code or behavior, assign suitable developers, `unit-tester`, and `technical-writer`. The orchestrator creates one plan step for each role; the runner passes the skill name to the child Pi process through `--skill` and requires it to load the role instructions before starting work. The developer implements production code and gives the tester the affected paths and scenarios. `unit-tester` creates and updates unit tests for new and changed logic, checks coverage completeness, and runs the full applicable suite. `technical-writer` assesses the impact on instructions, help, and guides; after behavior stabilizes, they update the relevant documentation or record why no changes are needed. Also assign `technical-writer` for tasks changing APIs/contracts, data, security, infrastructure, operations, or user scenarios. For tasks only creating or changing documentation, the technical writer authors the result. A developer may make a targeted adjustment only to an existing test if `unit-tester` finds that it became incompatible with the agreed change; the tester reviews that adjustment and reruns the suite.
2. For feature tasks that add capabilities or significantly change functionality, and for creating a new application or project, assign the `planner` role after saving `TASK.md` and before handing implementation to developers. Launch it as a separate Pi worker through the orchestrator skill. The planner studies the actual codebase and applicable documents, or explicitly records that no application/source code exists, then creates a staged plan in `tickets/<ID>-<slug>/PLAN.md`. The plan contains the sequence of changes, known paths or proposed areas, responsible roles, dependencies, and completion criteria. During repository inventory, the planner explicitly records whether actual user-facing UI and a database/persistence area exist; related role skills or documentation alone do not count as application domains. If both domains exist, the plan must include separate pre-implementation assessment steps for `ux-ui-expert` and `database-developer`. Either specialist may conclude their domain is unaffected, but neither role may be silently omitted. If only one domain exists, include its specialist assessment before implementation when that domain is affected. Pass findings to later work through declared dependencies. Preserve the approved-prototype and data-ownership rules below. A planner is usually unnecessary for a routine bug fix; the orchestrator may assign one if the fix is complex, spans modules, or requires several dependent stages.
3. Stage implementers report actual changes, exact paths, and verification results. After each stage, the orchestrator passes those results to the assigned `planner` and asks them to update statuses, completed work, deviations, and blockers in `PLAN.md` before proceeding to the next stage. The orchestrator checks that the plan is current when moving between stages and before closing the ticket. Mark a stage complete only when the implementer has confirmed its result; do not record checks that were not run as successful.
4. For a new or substantially changed visible screen, component, or user scenario, assign `ux-ui-expert` before frontend development unless there is a current, approved prototype. Store the result in `prototypes/<ID>-<slug>/`; pass its path to the frontend developer and `ui-tester`. A prototype is not needed for tasks with no visible UI.
5. For any change to visible behavior or a user flow, assign `ui-tester` after implementation. They create or update UI/E2E tests and run the full applicable suite.
6. For changes to APIs, data schemas, security, or infrastructure, assign owners for those areas. Respect dependencies: do analysis, UX, and contract alignment first, then implementation; testers receive the completed changed paths and scenarios after implementation. The workflow runner executes steps sequentially; declare dependencies so results from earlier roles are passed along, and do not assume parallel execution.
7. Before completion, check that specialists have returned reports and artifact paths. Developers list affected scenarios, production-code paths, and build/static-check results; `unit-tester` confirms unit tests and their full run in `tickets/<ID>-<slug>/UNIT_TEST_REPORT.md`, `ui-tester` confirms UI/E2E checks in `tickets/<ID>-<slug>/UI_TEST_REPORT.md`, and `technical-writer` records the documentation review and updates in `tickets/<ID>-<slug>/TECHNICAL_WRITING_REPORT.md`.
8. For local-model workflows, assume worker processes share one GPU. Run them one at a time and wait for each process to exit; do not repeatedly poll, ping, or interrupt a running worker unless troubleshooting requires it.
9. For the timeout recovery policy, run the first workflow with `--timeout-seconds 1800 --retries 0` (30 minutes). If a worker reaches the hard timeout and work remains, do not replay the same large task. Prepare one recovery workflow containing 3–10 small, bounded steps for the unfinished work; assign the same role/skill to every step, pass forward partial workspace results, and run the steps sequentially with `--timeout-seconds 3600 --retries 0` (60 minutes per worker step). These are fresh one-shot Pi processes using the same role skill, not one persistent worker session. This is project orchestration policy: the current runner does not automatically retry a hard timeout, and all internal attempts use the same timeout value. Checkpoint silence is only a progress report, not a stall or failure signal; do not treat it as a reason to stop or recover, and wait for the hard timeout. If a recovery step reaches its hard `--timeout-seconds` limit, stop and report it rather than creating another recovery workflow without user direction.
10. For every task workflow, pass `--live-log` with a unique path inside that task's folder: `tickets/<ID>-<slug>/logs/agent-subtasks-YYYYMMDDTHHMMSSZ.log`, where the timestamp is the UTC start of the run. The runner creates the missing `logs/` folder but truncates an existing file at the given path, so each run, including a separate recovery workflow, must use a new name; if a timestamped path already exists, add a numeric suffix before `.log`. Keep all runs for one task together. When `--live-log` is omitted, the runner still falls back to its own per-run file in the system temporary directory; use that only when the run has no ticket folder, and record the printed path. Workflow logs may contain prompts, commands, and output: keep them untracked with the rest of the ticket materials.

## Worker-Response Recovery

The runner allows at most one fresh, same-role continuation per step for an assistant response whose final Pi `message_end` has exactly `stopReason == "length"`, or for the narrow fallback where a normally exited worker produced an unbalanced/incomplete worker-result JSON object. The explicit `length` signal may permit continuation after a nonzero exit, but not after a launch failure, hard timeout, final assistant `aborted`/`error`, or final Pi error. Historical tool-command errors alone do not override the authoritative final assistant message. The fallback does not apply to complete schema-invalid or ambiguous output. A continuation receives the original task context and a capped excerpt, and is not a replay or another configured retry. Keep strict result validation: only a schema-valid result with `status: completed` completes a step or satisfies its dependencies; failed, blocked, invalid, or still-incomplete continuation output does not. There is no second continuation or configured generic retry after a continuation has been used. Preserve configured `--retries` for eligible generic process failures and worker `blocked`/`failed` results that do not trigger continuation. Hard timeouts are never retried; use only the separate, bounded timeout-recovery workflow described above.

## Exhausted Non-Timeout Worker Recovery

When the runner marks a step failed after its automatic attempt handling (configured generic retries where applicable and any eligible one-time incomplete-response continuation), classify it before deciding what happens next. This is a separate, task-level recovery path; it does not change the runner's retry, continuation, or hard-timeout rules. Use it only for non-timeout failures.

- A failure is recoverable only when the diagnostics indicate a transient worker/process/event-stream or output failure, or an otherwise feasible incomplete deliverable, and the assigned work can continue safely without an unresolved external prerequisite or decision. Do not infer recoverability from the failure status alone.
- Treat a concrete blocker (such as unavailable access, a missing prerequisite/tool, unresolved requirements, or unsafe/unclear partial changes) as non-recoverable: stop and report it for resolution. A worker `blocked` result is a blocker unless evidence clearly shows the obstacle is already resolved. A hard timeout follows only the separate timeout-recovery policy above, not this policy.
- Before recovery, inspect the attempt diagnostics and reports, the current workspace status/diff, and any partial deliverable. Preserve partial work; do not reset or overwrite it. If its ownership, consistency, or safety is unclear, stop and report rather than attempting a recovery.
- For an eligible failure, create exactly one fresh recovery workflow with one bounded step assigned to the same role/skill as the failed step. Pass the original task and acceptance criteria, dependency results needed by that role, failure diagnostics and attempt/continuation history, and the inspected partial workspace state. Limit the step to completing or repairing that role's failed deliverable. Run it with `--retries 0`; the existing eligible one-time incomplete-response continuation remains governed by the rules above. Do not use `--continue-on-error` to bypass a failed prerequisite.
- If the recovery step is unsuccessful, reports a blocker, hard-times out, or does not produce a verifiable deliverable, stop and report the original failure, recovery diagnostics, partial changes, missing deliverable, and stages not run. Do not create another recovery workflow or take over the specialist's work.
- Resume the original workflow only after the recovery worker returns a valid completed result and the lead verifies the actual deliverable against its acceptance criteria. Create a fresh workflow plan for only the remaining, not-yet-completed stages; preserve their order and pass verified earlier results and recovery findings as context. Do not rerun completed work unless required and justified.
- If the failed role was `planner`, only a planner recovery may create or complete `tickets/<ID>-<slug>/PLAN.md`. No implementation stage may start until the planner has returned a completed result and the lead has verified that the required plan exists and is usable. The lead must not author, finish, or substitute for the planner's deliverable.

Do not declare a task fully complete if required tests are missing or have not been run. If a concrete reason blocks their creation or execution (for example, a missing dependency or unavailable browser), record it in the report, list untested scenarios, and state that verification is incomplete; do not present it as successful.

## Target Profile and Quality Criteria

- For a new application and tasks that change operational expectations, record the target profile in `TASK.md`, `ANALYSIS.md`, or `DEPLOYMENT.md`: local prototype/MVP or production candidate/production. If no target profile is specified, explicitly record the assumption and open question; do not present local checks as evidence of production readiness.
- Do not impose one stack, architecture template, set of layers, or infrastructure on every project. Evaluate boundaries based on cohesion, clarity of changes, and the ability to test logic independently; allow smaller projects to use a compact structure with justified exceptions.
- For a production candidate, require evidence of checks relevant to the selected environment and risks: configuration, security, release, recovery, and observability. List unverified areas as limitations. Do not declare an application production-ready based only on a static source review.

## Task Folders and Persistent Context

- Folder format: `tickets/<ID>-<short-slug>/`, for example `tickets/1-task-manager/` or `tickets/APP-123-add-task-status/`. Preserve an external tracker ID; if none exists, assign the next available local numeric ID according to `tickets/README.md`.
- In Git, track only `tickets/README.md` from the `tickets/` directory. Do not stage or commit `tickets/<ID>-<slug>/` or its contents.
- Do not add `tickets/` to `.gitignore` or `.git/info/exclude`: ticket materials must remain visible as untracked files in `git status`. Stage only specific required files by explicit path; do not use `git add -A` or `git add tickets` while local tickets exist in the working tree. Before committing, check staged paths and remove any `tickets/<ID>-<slug>/` paths from the index.
- A slug is a short description of the task in lowercase kebab-case. Use the same ID and slug for the task folder and its related prototype folder.
- `TASK.md` is required and contains the original request, ID, and short title. Store related analysis, test reports, reviews, and other results in the same folder according to `tickets/README.md`.
- First study `TASK.md`, existing analysis, review reports, and related shared documents. Do not overwrite existing task materials.

## Pi Skills and File Responsibilities

| Pi skill / role | File responsibilities |
| --- | --- |
| analyst | DOMAIN.md, BUSINESS_RULES.md, REQUIREMENTS.md, GLOSSARY.md, `tickets/README.md`, `tickets/*/ANALYSIS.md` |
| architector | ARCHITECTURE.md, CONVENTIONS.md, docs/adr/*.md, docs/DESIGN.md |
| frontend-developer | client-side source code, UI, client state and API integration, frontend configuration/build/dependencies |
| backend-developer | server source code, server logic, API.md, and backend configuration/build/dependencies |
| database-developer | DATABASE.md, SQL files, database migrations, docs/DB_PERFORMANCE.md |
| devops | DEPLOYMENT.md, infrastructure configurations, servers, clusters, CI/CD, and deployment |
| security-engineer | SECURITY.md, `tickets/*/SECURITY_REVIEW.md`, security analysis of code and configurations |
| ux-ui-expert | `prototypes/**`, `prototypes/README.md`, docs/UI_GUIDELINES.md, docs/USER_FLOWS.md |
| unit-tester | TESTING.md, docs/UNIT_TESTING.md, creating and maintaining unit tests, auditing and running the full suite, `tickets/*/UNIT_TEST_REPORT.md` |
| ui-tester | UI/E2E section of TESTING.md, UI/E2E tests, docs/UI_TESTING.md, `tickets/*/UI_TEST_REPORT.md` |
| planner | creating and maintaining staged implementation plans in `tickets/*/PLAN.md` |
| technical-writer | README.md, user and developer help/guides in docs/**, `tickets/*/TECHNICAL_WRITING_REPORT.md`; coordinates wording in specialist documents with their owners |
| code-reviewer | CONTRIBUTING.md, docs/CODE_REVIEW.md, `tickets/*/CODE_REVIEW.md` |

Developers are responsible for production code and handing off testable scenarios; they do not create new unit tests or treat their own checks as a substitute for the `unit-tester` report. If `unit-tester` finds after running tests that an existing test is incompatible with the agreed change, the developer may minimally adapt that test based on the tester's feedback; `unit-tester` checks that the test still covers the required behavior and reruns the full suite. `unit-tester` writes new checks for new or changed logic. If verification finds a production-code defect, the tester reports exact steps and actual and expected behavior; the fix is handed to the appropriate developer.

## Project Structure and Shared Artifacts

| Path | Purpose |
| --- | --- |
| `AGENTS.md` | Orchestration rules, required triggers, and responsibility map. |
| `.pi/skills/<role>/SKILL.md` | Specialist role instructions passed by the runner to a separate Pi worker through `--skill`. The presence of a skill does not mean that the role has been assigned. |
| `.pi/skills/subtask-orchestrator/` | Orchestrator skill: plan format, runner that creates a separate Pi process for each step, and result handoff rules. |
| `tickets/README.md` | ID format, task-folder naming, and required/conditional artifacts. |
| `tickets/<ID>-<slug>/TASK.md` | Original request and context for a specific task. |
| `tickets/<ID>-<slug>/PLAN.md` | Staged plan for a feature task or new project, including statuses and actual stage results; the `planner` updates it based on confirmed implementer results. |
| `tickets/<ID>-<slug>/workflow-plan-<timestamp>.json` | JSON workflow plan the orchestrator passes to the runner; kept in the ticket folder so it stays next to the live log and any captured console log. The runner reads it from this path and does not relocate it. | orchestrator |
| `tickets/<ID>-<slug>/logs/` | Activity log for each agent subtask workflow run of this task, written by the runner at the unique `--live-log` path chosen by the orchestrator; untracked like other ticket materials. Any shell-captured stdout/stderr log (for example a `tee` output) is redirected here next to the live log, because the runner does not capture or redirect shell output. |
| `API.md`, `ARCHITECTURE.md`, `DATABASE.md` | API contract, architecture, and data schema, when those areas exist in the project. Create architecture and data documentation when the project needs it; do not assume optional files already exist. |
| `CONTRIBUTING.md`, `CONVENTIONS.md` | Development rules and technical conventions. |
| `DEPLOYMENT.md`, `SECURITY.md` | Operational, deployment, and security requirements. |
| `TESTING.md` | Required verification levels, run instructions, and reporting. |
| `prototypes/<ID>-<slug>/` | UX/UI prototype and scenario materials for a task with a new or substantially changed user interface. |
| Source-code, test, and migration directories | Determined by the application's actual structure and configuration; study it and create only the minimum necessary structure if the project is empty. |

## Context Handoff and Reports

- Before starting, read `TASK.md`, task-related materials, and applicable specialist documents, including `CONTRIBUTING.md`, `CONVENTIONS.md`, `DEPLOYMENT.md`, `SECURITY.md`, `TESTING.md`, `API.md`, `ARCHITECTURE.md`, and `DATABASE.md`, if they exist and apply to the project. Do not create architecture or database documents just to have the files; add them when they contain lasting decisions or requirements that need to be maintained.
- If a `planner` is assigned for a feature task or new project, study its `PLAN.md` before implementation; after stages finish, pass actual results for plan updates and confirm that statuses are supported by evidence. A routine bug fix does not need a plan unless the orchestrator assigned a `planner` because of its complexity or dependent stages.
- Each child Pi worker returns changed paths, decisions, exact commands and verification results, open questions, and blockers to the orchestrator in the agreed JSON format. A recommendation to involve another role includes its name, task, expected result, and dependencies; the orchestrator decides whether to assign it.
- The orchestrator records persistent decisions and reports in the designated task files and updates relevant shared documents. Do not leave important context only in the conversation or duplicate a single source of truth.
- Do not commit or push changes without the user's direct request.
