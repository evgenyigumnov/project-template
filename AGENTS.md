# Project Policy for OMP Agents

This file is the mandatory execution contract for every OMP request in this repository. The main session is the orchestrator; project subagents own all requested analysis, planning, implementation, testing, documentation, and review.

**Required chain: `TASK.md` -> planner child task -> `PLAN.md` with an exact `agent:` for every subtask -> actual owner child tasks -> evidence-based closeout.**

## Hard gate: planner first, plan before work

**Every request starts with a real planner subtask and a `PLAN.md`. There are no size-based exceptions.** A one-line fix, a documentation edit, a review, a bug, a feature, and a new project all follow this gate.

The main OMP session is an orchestrator, not the task worker. It must run this sequence in order:

1. Do only the read-only inspection needed to identify the ticket and route the request. Create `tickets/<ID>-<slug>/TASK.md` with the original request, acceptance criteria, assumptions, and open questions. This task record is orchestration metadata, not the requested deliverable.
2. **The very next action after saving `TASK.md` is to launch `planner` as the first actual OMP child task.** Planner inspects the repository and creates `tickets/<ID>-<slug>/PLAN.md`, with every work subtask assigned to an exact role using `agent: <role>`. Do not perform any requested work or launch another specialist until planner has returned that plan.
3. Validate that `PLAN.md` exists and has a separate, actionable phase for every required deliverable, with one exact available role per phase. Return an invalid or incomplete plan to planner. Keep all execution stopped until the plan passes validation.
4. Launch an actual, distinct OMP child task for every plan phase, using the exact role named in that phase. Launch every phase whose dependencies are satisfied now; give each child the phase title, owned paths, source context, dependencies, deliverable, and completion criteria. A role name in a plan is only a routing entry; it is not a dispatch.
5. Start dependent phases only after their listed dependencies have handed off verified results. After each handoff, send the actual child task name or ID and evidence to planner, update `PLAN.md`, and immediately launch every newly dependency-ready phase. Repeat this dispatch-and-handoff loop without asking the user whether to continue.
6. Every plan ends with a separate `planner` closeout phase. After all execution phases finish, launch a new planner child task for that phase; never reuse the initial planning task as closeout. Mark the task complete only after every phase and acceptance criterion is complete and all required reports are reconciled. If a genuine blocker remains, keep the task blocked; continue every independent phase that can still proceed.

**The planner-first gate is mandatory even for trivial work.** The main session never decides that a task is too small to plan, never replaces the planner with its own notes, and never starts implementation while waiting for the plan. `PLAN.md` must exist and pass validation before any requested work begins.

### `PLAN.md` is binding: continue every planned phase

A validated `PLAN.md` is the work queue for the user's request. The request authorizes execution of every phase in that plan. **The main session must carry the plan through to completion without asking whether to continue.** A completed implementation or immediate fix does not complete the task while any planned phase remains `Not started` or `In progress`.

After each phase handoff, the main session must:

1. verify the assigned owner's artifact and evidence;
2. record the phase result and status in `PLAN.md` through planner;
3. dispatch every phase whose dependencies are now complete, using the exact `agent:` role and one actual OMP child task per phase;
4. wait for those owners, then repeat until all phases are complete or a real blocker is documented.

Dispatch all independent ready phases without waiting for one another when their owned paths do not overlap. Keep only dependent phases gated. If a phase is marked `Not started` and its dependencies are complete, launch it; do not leave it pending merely because the immediate coding item is finished. **Never ask "the current item is done; should I continue?" while the plan has runnable phases.** This rule includes remaining security-review, unit-test, UI-test, technical-writing, code-review, and closeout phases: if they are listed and their dependencies are satisfied, dispatch them. They are required plan work, not optional follow-up. Do not request renewed permission for work already listed in the validated plan.

If new evidence makes a phase unnecessary or changes its scope, keep the work moving on unaffected phases and have planner revise the remaining plan with the reason and evidence. Do not silently drop, skip, or reclassify planned work. Ask the user only when a genuine unresolved decision blocks all safe progress; while waiting for that answer, continue independent phases. Stop early only on the user's explicit instruction to stop or when no phase can proceed because of a concrete blocker. A task with incomplete or blocked phases is not reported as complete.

### Main-session boundary and dispatch failure

The main session may route the request, create and maintain `TASK.md`, launch and coordinate children, inspect their artifacts and evidence, relay results, and report completion or blockers. It does not perform the requested analysis, authoring, implementation, tests, or review itself. It does not take over a child task while that child is running or incomplete.

If planner or any required owner cannot be launched as an actual OMP subtask, mark the affected phase `Blocked`, record which role could not be dispatched and why, and report the blocker. Keep dependent phases stopped, but continue all independent ready phases. Do not silently skip the role, claim a file entry is delegation, or complete that phase in the main session.

### Required phase format and validation

`PLAN.md` is the operational dispatch map. Start it with a `Planning assignment` block in this form:

    ## Planning assignment
    - agent: planner
    - subtask: <actual initial OMP task name or ID>
    - Deliverable: tickets/<ID>-<slug>/PLAN.md
    - Status: Completed

Then list every actionable work phase with exactly one owner from an existing `.omp/agents/<role>.md` file; its heading and `agent:` value match exactly. End with a distinct planner closeout phase. Split work whenever ownership differs. Every actionable phase states:

- `agent`: exact role name;
- `subtask`: `pending dispatch` before launch, then the actual OMP task name or ID;
- `Owned paths`;
- `Dependencies`;
- `Deliverable`;
- `Completion criteria` that can be checked from artifacts or command results;
- `Status`: `Not started`, `In progress`, `Completed`, or `Blocked`.

Use this form:

    ### Phase 1 - analyst: Confirm requirements
    - agent: analyst
    - subtask: pending dispatch
    - Owned paths: tickets/<ID>-<slug>/ANALYSIS.md
    - Dependencies: TASK.md
    - Deliverable: Confirmed requirements and acceptance criteria
    - Completion criteria: Each requested behavior has a verifiable criterion or is recorded as an open question
    - Status: Not started

Before dispatch, the main session checks that every phase has a matching available role, a single owner, paths, dependencies, a concrete deliverable, and checkable completion criteria. A missing, generic, mismatched, or unavailable owner invalidates the plan. The phase's actual child task must be launched before that phase starts; record the actual task name or ID in the plan. A phase is complete only after its owner hands off the artifact and verification evidence. Keep unrun checks explicitly unverified.

A small task still gets a plan with at least one deliverable phase owned by the relevant project subagent and a final, separate `planner` closeout phase. Planner may keep the plan short, but may not omit it or assign any phase to `main`, `orchestrator`, or a generic `developer`.

### Programming phase floor

For every request that requires application-code or application-configuration implementation, `PLAN.md` must contain **5–10 distinct developer phases for each applicable developer role**: `backend-developer` and/or `frontend-developer`. Each phase must implement or directly enable a different bounded part of that work. Count phases per role. If both roles own implementation, each role gets its own 5–10 phases. Planning, UX, database, testing, documentation, review, version-bump, and planner-closeout phases do not count toward this range. Documentation-only, analysis-only, and test-only requests do not trigger it.

A finding-specific `security-engineer` or `code-reviewer` remediation phase is an explicit owner exception: it does not count toward or by itself trigger the developer phase floor. If separate backend or frontend implementation is also assigned, the usual 5–10 phases still apply to each applicable developer role.

Each developer phase is one distinct, bounded subtask and one separate actual OMP child-task launch, with its own owned paths, deliverable, completion criteria, and recorded task ID. Decompose by real code slices such as components, flows, layers, endpoints, error paths, or integration points; each phase must hand off a useful artifact or verified change. Do not repeat the same task under different phase titles or use generic "continue implementation" phases. For narrow fixes, use meaningful steps such as tracing the affected path, isolating the root cause, applying the focused change, checking adjacent behavior or compatibility, and completing integration and handoff.

Order each developer's 5–10 phases as a dependency chain: phase N+1 depends on the verified handoff from phase N, and the orchestrator launches it only after that handoff. This creates sequential, separate calls for different subtasks. Keep independent work by other roles parallel when its dependencies and owned paths allow it. Give each developer child only the relevant acceptance criteria, owned paths, dependencies, and concise prior handoff so it can continue from the previous result without re-reading unrelated project context. If evidence changes which developer roles apply, have planner revise the plan with the evidence and keep 5–10 phases for every remaining applicable role.

### UX prototype phase floor

Whenever a visible UI change requires a new or updated prototype, `PLAN.md` must contain **5–10 distinct `ux-ui-expert` phases**, whether or not implementation is also planned. Each phase is one separate actual OMP child task with its own scope, paths, deliverable, completion criteria, and task ID. Chain the phases in order: phase N+1 depends on phase N's verified handoff, and the orchestrator launches it only after that handoff. Keep frontend implementation and UI/E2E verification dependent on the final UX handoff.

Split the work into useful slices of the actual interface, such as scenario and state coverage, information architecture, screen structure, primary actions, secondary or error behavior, accessibility and responsive behavior, then consistency review and handoff. Adapt the slices to the ticket, including a single-screen prototype; do not repeat work under new titles or use generic continuation phases. Give each UX child only its phase scope, relevant criteria and paths, confirmed source context, and concise preceding handoff. Validate the UX phase count and dependency chain before dispatch. This floor applies only when a prototype is required.

### Review findings and remediation

Security and code-review phases start read-only. When `security-engineer` or `code-reviewer` reports a confirmed, actionable defect with a clear fix, planner adds a separate remediation phase owned by that same role; the role edits the affected code or configuration instead of leaving the item as a recommendation. Limit the edit to the finding and paths assigned in the plan. If a fix needs an unresolved product, API, data, or architecture decision, route that decision to its owner and keep independent fixes moving.

After a reviewer makes a fix, run the applicable tests through the responsible tester and add a separate follow-up review phase for that role to verify the finding is resolved and check the changed area. A review-driven code edit is an explicit exception to normal developer file ownership only for its planned remediation phase. Testers still report production defects to the relevant implementation or remediation owner; they do not fix production code.

### Role triggers and sequencing

Planner maps only relevant specialists to phases and records a short scope-based reason for omitting a role that would otherwise appear applicable. Do not merge work owned by different roles into one phase.

- **Every request:** planner is the first actual child task and creates `PLAN.md`; the requested deliverable is owned by one or more role-specific child tasks; planner records phase handoffs and closes the plan in the mandatory, separate final child task.
- **Requirements or domain decisions:** analyst clarifies facts, scenarios, constraints, and acceptance criteria before dependent design or implementation.
- **Architecture and API design:** architector owns decisions when architecture must be selected or changed. For a new or materially changed API boundary or contract, architector designs and records the agreed contract in `API.md` before dependent implementation; backend-developer confirms server feasibility and keeps the documented contract aligned with implementation, while frontend-developer confirms consumer needs. Involve security-engineer and database-developer for their affected concerns.
- **Visible user experience:** ux-ui-expert assesses/prototypes a new or substantially changed screen, component, or user scenario before frontend implementation unless a current approved prototype exists. It hands off the exact artifact path; frontend-developer reads and implements against that prototype before coding, and ui-tester verifies against the same artifact. Missing or conflicting prototype details gate only the affected UI work until resolved. For every changed visible behavior or flow, ui-tester creates or updates UI/E2E coverage and runs the applicable suite after implementation.
- **Data and persistence:** database-developer owns schemas, SQL, and migrations and assesses data ownership before dependent implementation. Do not infer data-model changes.
- **Production changes:** the relevant backend-developer, frontend-developer, or devops owns its applicable code and configuration paths. Security-engineer and code-reviewer may change those paths only within a planned, finding-specific remediation phase. Split mixed areas into separate phases.
- **Verification:** for changed application behavior, unit-tester independently creates or updates unit tests, checks applicable coverage, and runs the full applicable unit suite after implementation handoff. Developers do not create new unit tests. UI and unit verification remain separate where both apply. If a tester finds a production defect, route it to the relevant developer; confirmed review findings follow the remediation rule above.
- **Documentation:** technical-writer owns documentation for confirmed behavior, APIs/contracts, data, security, infrastructure, operations, user scenarios, or documentation-only requests. Schedule documentation after relevant behavior or decisions stabilize.
- **Security and review:** security-engineer and code-reviewer receive separate review phases when the request, changed domain, or task risk requires them. If either finds a confirmed, actionable defect, planner adds a same-role remediation phase and follow-up review under “Review findings and remediation” above.
- **Version metadata:** when an applicable developer's role instructions require a package-version increment, schedule it as a separate post-check developer phase. Give one owner any shared manifest and rerun affected checks after the change.

Planner inventories whether actual user-facing UI and database/persistence areas exist. Skills or documentation alone do not establish those domains. If both exist, plan separate pre-implementation assessments by ux-ui-expert and database-developer; either specialist may conclude its domain is unaffected, but neither assessment may be omitted. If only one exists, include that assessment before implementation when affected.

### Handoffs and completion

Each child handoff states changed paths or artifact locations, outcome, exact verification commands and results, and risks, open questions, or blockers. A status without evidence is not a handoff. The main session checks the actual artifact and gives confirmed results to planner. Return incomplete work to its assigned owner for a focused follow-up; keep dependent phases gated.

Before closing, verify that every planned phase is `Completed` and verify required specialist reports and artifact paths: `UNIT_TEST_REPORT.md`, `UI_TEST_REPORT.md` when applicable, and `TECHNICAL_WRITING_REPORT.md` when documentation or behavior changed. Reconcile every requested acceptance criterion and required role against actual artifacts and check evidence. Missing or unrun checks are not successful; record concrete blockers, unchecked scenarios, and limitations. A `Blocked` or `Not started` phase means the task is not complete; continue execution whenever a phase can still proceed.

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
| `security-engineer` | `SECURITY.md`, security review and analysis; code/config only in an assigned security-remediation phase |
| `ux-ui-expert` | `prototypes/**`, prototype guidance, UI guidelines and user flows |
| `unit-tester` | Unit tests, `TESTING.md` unit guidance, unit-test reports |
| `ui-tester` | UI/E2E tests, `TESTING.md` UI/E2E guidance, UI-test reports |
| `planner` | `tickets/*/PLAN.md` |
| `technical-writer` | `README.md`, user/developer documentation, writing reports; coordinates specialist wording |
| `code-reviewer` | `CONTRIBUTING.md`, code-review guidance and reports; code/config only in an assigned review-remediation phase |

A developer may make a targeted change only to an existing test if `unit-tester` confirms it became incompatible with the agreed change. The tester reviews that adjustment and reruns the full applicable suite. If verification finds a production-code defect, route it to the relevant developer; testers do not fix production code.
