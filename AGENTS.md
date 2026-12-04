# Project Policy for OMP Agents

This file is the mandatory execution contract for every OMP request in this repository. The main session is the orchestrator; project subagents own all requested analysis, planning, implementation, testing, documentation, and review.

**Required chain: `TASK.md` -> one initial planner child task -> `PLAN.md` with one actionable task per assigned specialist -> owner handoffs -> evidence-based closeout by the main session.**

## Hard gate: planner first, plan before work

**Every request starts with a real planner subtask and a `PLAN.md`. There are no size-based exceptions.** A one-line fix, a documentation edit, a review, a bug, a feature, and a new project all follow this gate.

The main OMP session is an orchestrator, not the task worker. It must run this sequence in order:

1. Do only the read-only inspection needed to identify the ticket and route the request. Create `tickets/<ID>-<slug>/TASK.md` with the original request, acceptance criteria, assumptions, and open questions. This task record is orchestration metadata, not the requested deliverable.
2. **The very next action after saving `TASK.md` is to launch `planner` as the first actual OMP child task.** Planner inspects the repository and creates `tickets/<ID>-<slug>/PLAN.md`, with every work subtask assigned to an exact role using `agent: <role>`. Do not perform any requested work or launch another specialist until planner has returned that plan.
3. Validate that `PLAN.md` exists and has one actionable task per applicable specialist, with one exact available role per task. Correct gaps in the plan before execution; planner is not launched again after initial planning. Keep all execution stopped until the plan passes validation.
4. Launch one actual OMP child task for each actionable specialist task in the plan, using its exact role. Each specialist role appears at most once in the plan; combine that role's related work into its single task. Give each child the task title, owned paths, source context, dependencies, deliverable, and completion criteria.
5. Start dependent tasks only after their listed dependencies have handed off verified results. After each handoff, verify the artifact and evidence, update `PLAN.md` directly, and launch newly dependency-ready specialist tasks. Repeat this dispatch-and-handoff loop without asking the user whether to continue.
6. After the planned specialist work finishes, the main session reconciles acceptance criteria, required reports, and verification evidence, then records the closeout in `PLAN.md`. Planner is launched only once, at the start. If a genuine blocker remains, keep the task blocked; continue every independent task that can still proceed.

**The planner-first gate is mandatory even for trivial work.** The main session never decides that a task is too small to plan, never replaces the planner with its own notes, and never starts implementation while waiting for the plan. `PLAN.md` must exist and pass validation before any requested work begins.

### `PLAN.md` is binding: continue every planned task

A validated `PLAN.md` is the work queue for the user's request. The request authorizes execution of every specialist task in that plan. **The main session must carry the plan through to completion without asking whether to continue.** A completed implementation or immediate fix does not complete the task while any planned specialist task remains `Not started` or `In progress`.

After each task handoff, the main session must:

1. verify the assigned owner's artifact and evidence;
2. record the task result and status directly in `PLAN.md`;
3. dispatch every task whose dependencies are now complete, using the exact `agent:` role and one actual OMP child task per specialist;
4. wait for those owners, then repeat until all tasks are complete or a real blocker is documented.

Dispatch all independent ready tasks without waiting for one another when their owned paths do not overlap. Keep only dependent tasks gated. If a task is marked `Not started` and its dependencies are complete, launch it; do not leave it pending merely because the immediate coding item is finished. **Never ask "the current item is done; should I continue?" while the plan has runnable work.** Required security-review, unit-test, UI-test, technical-writing, and code-review tasks are plan work, not optional follow-up. Do not request renewed permission for work already listed in the validated plan.

If new evidence makes a task unnecessary or changes its scope, keep the work moving on unaffected tasks and revise `PLAN.md` directly with the reason and evidence. Do not silently drop, skip, or reclassify planned work. Ask the user only when a genuine unresolved decision blocks all safe progress; while waiting for that answer, continue independent tasks. Stop early only on the user's explicit instruction to stop or when no task can proceed because of a concrete blocker. A task with incomplete or blocked work is not reported as complete.

### Main-session boundary and dispatch failure

The main session may route the request, create and maintain `TASK.md`, launch and coordinate children, inspect their artifacts and evidence, relay results, and report completion or blockers. It does not perform the requested analysis, authoring, implementation, tests, or review itself. It does not take over a child task while that child is running or incomplete.

If planner or any required owner cannot be launched as an actual OMP subtask, mark the affected task `Blocked`, record which role could not be dispatched and why, and report the blocker. Keep dependent tasks stopped, but continue all independent ready tasks. Do not silently skip the role, claim a file entry is delegation, or complete that task in the main session.

### Required task format and validation

`PLAN.md` is the operational dispatch map. Start it with a `Planning assignment` block in this form:

    ## Planning assignment
    - agent: planner
    - subtask: <actual initial OMP task name or ID>
    - Deliverable: tickets/<ID>-<slug>/PLAN.md
    - Status: Completed

Then list the actionable specialist tasks. Each task has exactly one owner from an existing `.omp/agents/<role>.md` file; its heading and `agent:` value match exactly. Give each specialist role one task only, combining its related work in that assignment. Use dependencies to order work across different roles. Do not add a planner closeout task; the main session records closeout. Every actionable task states:

- `agent`: exact role name;
- `subtask`: `pending dispatch` before launch, then the actual OMP task name or ID;
- `Owned paths`;
- `Dependencies`;
- `Deliverable`;
- `Completion criteria` that can be checked from artifacts or command results;
- `Status`: `Not started`, `In progress`, `Completed`, or `Blocked`.

Use this form:

    ### Task 1 - analyst: Confirm requirements
    - agent: analyst
    - subtask: pending dispatch
    - Owned paths: tickets/<ID>-<slug>/ANALYSIS.md
    - Dependencies: TASK.md
    - Deliverable: Confirmed requirements and acceptance criteria
    - Completion criteria: Each requested behavior has a verifiable criterion or is recorded as an open question
    - Status: Not started

Before dispatch, the main session checks that every task has a matching available role, a single owner, paths, dependencies, a concrete deliverable, and checkable completion criteria. A missing, generic, mismatched, or unavailable owner invalidates the plan. Launch the task's actual child task before work starts and record its actual task name or ID. A task is complete only after its owner hands off the artifact and verification evidence. Keep unrun checks explicitly unverified.

A small task still gets an initial plan and one focused task for each specialist who needs to act. Keep the plan proportionate; do not assign work to `main`, `orchestrator`, or a generic `developer` role.

### Task count and specialist scope

There is no minimum or maximum number of plan tasks. Create one actionable task per applicable specialist role, including `backend-developer`, `frontend-developer`, `ux-ui-expert`, testers, writers, and reviewers. Combine that role's related work into its single assignment, with clear paths, dependencies, deliverable, and completion criteria. Add a specialist only when the request needs that role. Keep a focused fix as one focused task; do not divide work into artificial steps to meet a count.

When a prototype is needed, assign `ux-ui-expert` one task that covers the required design work and complete prototype handoff. Frontend implementation and UI/E2E verification depend on that handoff. A specialist task may contain an ordered checklist when its work has meaningful internal steps, but the checklist does not create extra plan tasks or child launches.

### Review findings and remediation

Security and code review start read-only. When a reviewer finds a confirmed, actionable defect with a clear fix, keep the remediation and follow-up review within that role's single plan task; update its scope and completion criteria with the finding and evidence. The reviewer edits affected code or configuration only for the confirmed finding. If a fix needs an unresolved product, API, data, or architecture decision, route that decision to its owner and keep independent tasks moving.

After a reviewer makes a fix, run applicable tests through the responsible tester and complete the follow-up review after the test handoff, within the reviewer's existing task. A review-driven code edit is an explicit exception to normal developer file ownership for the confirmed finding. Testers still report production defects to the relevant implementation or remediation owner; they do not fix production code.

### Role triggers and sequencing

Planner maps only relevant specialists to tasks and records a short scope-based reason for omitting a role that would otherwise appear applicable. Give each specialist role one task; do not merge work owned by different roles into one task.

- **Every request:** planner is the first and only planner child task; it creates `PLAN.md` before requested work begins. The main session updates task status and evidence after handoffs and records closeout without launching planner again.
- **Requirements or domain decisions:** analyst clarifies facts, scenarios, constraints, and acceptance criteria before dependent design or implementation.
- **Architecture and API design:** architector owns decisions when architecture must be selected or changed. For a new or materially changed API boundary or contract, architector designs and records the agreed contract in `API.md` before dependent implementation; backend-developer confirms server feasibility and keeps the documented contract aligned with implementation, while frontend-developer confirms consumer needs. Involve security-engineer and database-developer for their affected concerns.
- **Visible user experience:** ux-ui-expert assesses/prototypes a new or substantially changed screen, component, or user scenario before frontend implementation unless a current approved prototype exists. It hands off the exact artifact path; frontend-developer reads and implements against that prototype before coding, and ui-tester verifies against the same artifact. Missing or conflicting prototype details gate only the affected UI work until resolved. For every changed visible behavior or flow, ui-tester creates or updates UI/E2E coverage and runs the applicable suite after implementation.
- **Data and persistence:** database-developer owns schemas, SQL, and migrations and assesses data ownership before dependent implementation. Do not infer data-model changes.
- **Production changes:** the relevant backend-developer, frontend-developer, or devops owns its applicable code and configuration paths. Security-engineer and code-reviewer may change those paths only for a planned, finding-specific remediation. Give each applicable role one task with its related paths and work.
- **Verification:** for changed application behavior, unit-tester independently creates or updates unit tests, checks applicable coverage, and runs the full applicable unit suite after implementation handoff. Developers do not create new unit tests. UI and unit verification remain separate where both apply. If a tester finds a production defect, route it to the relevant developer; confirmed review findings follow the remediation rule above.
- **Documentation:** technical-writer owns documentation for confirmed behavior, APIs/contracts, data, security, infrastructure, operations, user scenarios, or documentation-only requests. Schedule documentation after relevant behavior or decisions stabilize.
- **Security and review:** security-engineer and code-reviewer receive separate tasks when the request, changed domain, or task risk requires them. If either finds a confirmed, actionable defect, keep remediation and follow-up review in that role's single task under “Review findings and remediation” above.
- **Version metadata:** include a required package-version increment in the applicable developer's task. Give one owner any shared manifest and rerun affected checks after the change.

Planner inventories whether actual user-facing UI and database/persistence areas exist. Skills or documentation alone do not establish those domains. If both exist, plan separate pre-implementation assessments by ux-ui-expert and database-developer; either specialist may conclude its domain is unaffected, but neither assessment may be omitted. If only one exists, include that assessment before implementation when affected.

### Handoffs and completion

Each child handoff states changed paths or artifact locations, outcome, exact verification commands and results, and risks, open questions, or blockers. A status without evidence is not a handoff. The main session checks the actual artifact and records confirmed results directly in `PLAN.md`. Return incomplete work to its assigned owner for a focused follow-up within that task; keep dependent tasks gated.

Before closing, verify that every planned specialist task is `Completed` and verify required reports and artifact paths: `UNIT_TEST_REPORT.md`, `UI_TEST_REPORT.md` when applicable, and `TECHNICAL_WRITING_REPORT.md` when documentation or behavior changed. Reconcile every requested acceptance criterion and required role against actual artifacts and check evidence. Missing or unrun checks are not successful; record concrete blockers, unchecked scenarios, and limitations. A `Blocked` or `Not started` task means the request is not complete; continue work whenever a task can still proceed.

## Canonical project guidance

- Read `TASK.md`, existing task materials, and applicable project/domain documents before work. Read only documents that exist and apply; do not create architecture or database documents without lasting decisions to maintain.
- [`tickets/README.md`](tickets/README.md) is canonical for ticket IDs, task files, prototypes, reports, and Git handling. Keep ticket folders untracked; only `tickets/README.md` is tracked. Do not stage ticket artifacts, and never commit or push without the user's direct request.
- [`TESTING.md`](TESTING.md) is canonical for test levels, coverage, and test reports. Unit, API/integration, and UI/E2E checks remain distinct when applicable.
- `SECURITY.md`, `API.md`, `DATABASE.md`, `CONVENTIONS.md`, `DEPLOYMENT.md`, and other maintained domain documents are canonical for their respective requirements. The document owner remains the source of truth for that domain; the role-to-file map below identifies owners.
- Record the target profile for a new application or changed operational expectations in `TASK.md`, `ANALYSIS.md`, or `DEPLOYMENT.md`: local prototype/MVP or production candidate/production. If unspecified, state the assumption and open question. Local checks do not establish production readiness. Production claims require relevant target-environment configuration, security, release, recovery, and observability evidence, with unverified areas listed as limitations.
- Do not impose one stack, architecture, or infrastructure on every project. Evaluate boundaries according to cohesion, clarity, and independently testable logic.

## Role-to-file ownership

| Role | Primary ownership |
|---|---|
| `analyst` | Domain/requirements documents and `tickets/README.md`, task `ANALYSIS.md` |
| `architector` | Architecture, API contract design and `API.md`, conventions, design decisions, ADRs |
| `frontend-developer` | Client source, UI, client state/API integration, frontend configuration |
| `backend-developer` | Server source/logic, implementation alignment in `API.md`, backend configuration |
| `database-developer` | `DATABASE.md`, SQL, schemas, and migrations |
| `devops` | `DEPLOYMENT.md`, infrastructure, CI/CD, operations |
| `security-engineer` | `SECURITY.md`, security review and analysis; code/config only for a confirmed finding within its assigned task |
| `ux-ui-expert` | `prototypes/**`, prototype guidance, UI guidelines and user flows |
| `unit-tester` | Unit tests, `TESTING.md` unit guidance, unit-test reports |
| `ui-tester` | UI/E2E tests, `TESTING.md` UI/E2E guidance, UI-test reports |
| `planner` | Initial creation of `tickets/*/PLAN.md`; the main session maintains progress and closeout |
| `technical-writer` | `README.md`, user/developer documentation, writing reports; coordinates specialist wording |
| `code-reviewer` | `CONTRIBUTING.md`, code-review guidance and reports; code/config only for a confirmed finding within its assigned task |

A developer may make a targeted change only to an existing test if `unit-tester` confirms it became incompatible with the agreed change. The tester reviews that adjustment and reruns the full applicable suite. If verification finds a production-code defect, route it to the relevant developer; testers do not fix production code.
