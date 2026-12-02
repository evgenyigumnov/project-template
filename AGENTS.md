# Project Policy for OMP Agents

This file contains the always-relevant project gates. A specialist agent definition gives role-specific instructions; its presence does not assign that role.

## Workflow lead and OMP delegation

**Mandatory: the main OMP agent is the orchestrator, not the worker. Delegate the actual work on every user task to OMP subagents.** This applies to large and small tasks alike: routine fixes, one-line edits, documentation, analysis, tests, reviews, and work that seems easy or obvious all need a subagent owner.

Assign every deliverable to one or more suitable subagents before execution. If several deliverables are independent, delegate them to separate subagents; use multiple subagents whenever work can proceed in parallel without conflicting file ownership. If no role is an exact fit, assign the closest available project agent. There is no small-task exception and no permission for the main agent to take over because a specialist trigger is absent or direct work seems faster.

If OMP cannot launch a suitable subagent, report the failure as a blocker. **Never silently fall back to doing the work in the main agent.** Work without a subagent owner is not ready to start and is not complete.

The main OMP session is the workflow lead. It frames the task, assigns roles, passes context and dependencies, monitors subagents, and verifies their actual reports and artifacts. Use OMP's built-in subagent/task delegation with the project agent definitions in `.omp/agents/<role>.md`.

The main agent may do enough initial inspection to split and route the task, and may create or maintain workflow records and review subagent output for acceptance. It delegates all substantive analysis, planning, implementation, test creation or execution, documentation authoring, and review to subagents. **The main agent must not implement, draft, test, or finish a deliverable assigned to a subagent.**

Before any workspace change, classify the request against the role triggers below and assign a subagent owner to every deliverable. Create the task folder and save the user's original request in `TASK.md` before delegating execution, following [`tickets/README.md`](tickets/README.md). Keep acceptance criteria, confirmed facts, assumptions, questions, and task metadata there; record the owner and status for every deliverable. No acceptance criterion may be assigned to the main agent as its implementation owner. For a multi-stage task, make the goal, ordered stages, owners, dependencies, and checkable completion criteria clear before starting the work. Tell the user the stage order and ownership; proceed unless they ask to review or revise it.

Give each subagent a self-contained assignment: the task, role, owned paths, relevant context, constraints, dependencies, and acceptance criteria. Subagents do not receive the main conversation. Delegate independent work in parallel only when file ownership is separate and results do not depend on one another. OMP subagents normally share the same checkout, so assign non-overlapping paths when editing concurrently; serialize conflicting or dependent work. A subagent does not delegate further or launch another OMP process unless it is explicitly assigned a coordinating role. Isolation separates edits, not security permissions; do not put secrets in assignments or logs.

The lead coordinates and maintains task/workflow metadata; the assigned owner creates and changes the specialist deliverable. Do not author implementation patches, demonstrations, or source content for an owner to copy. Give owners relevant evidence and let them inspect repository sources and validate claims independently. For code repair, hand off affected paths, failure evidence, expected behavior, and required checks so the developer can inspect the source, author the fix, and report build/static-check results. A skeleton, one-line change, or generated source is still specialist work. These boundaries apply to small changes and corrections found during review as well as initial work.

An assignment result should identify changed paths or artifacts, summarize the outcome, list verification commands and actual results, and state risks, open questions, or blockers. A subagent's status alone is not evidence of completion: inspect the deliverable and supporting checks. A required dependent stage must wait until its owner has completed the handoff and the lead has verified it. If work is incomplete or blocked, preserve and inspect partial changes, return the evidence to the responsible owner for a focused follow-up, and keep dependent stages gated. Do not take over the owner's work. If the blocker remains unresolved, stop dependent work and report what is incomplete, missing, or unverified.

## Required role triggers and ordered stages

1. **Application code or behavior:** assign the suitable developer role(s), `unit-tester`, and `technical-writer`, with a distinct OMP subtask for each required role. Developers implement production code and hand off changed paths, expected behavior, scenarios, and build/static-check results. `unit-tester` independently creates or updates unit tests for changed behavior, checks applicable coverage, and runs the full applicable suite. Developers do not create new unit tests. `technical-writer` documents confirmed behavior after it stabilizes or reports why no documentation changes are needed. Also assign `technical-writer` for changes to APIs/contracts, data, security, infrastructure, operations, or user scenarios. For documentation-only work, the technical writer authors the assigned result. Developers must complete implementation/build/static-check handoffs before tester work; they do not wait for future tester results inside their own assignment. When an applicable developer agent requires a package-version increment after all required checks pass, schedule a separate post-test developer subtask. Assign exactly one owner for any shared manifest and run affected checks after the metadata change. This conditional rule does not establish universal versioning policy.
2. **Planner:** assign `planner` after saving `TASK.md` and before implementation for a feature that adds capabilities or significantly changes functionality, or for a new application/project. The planner studies the actual repository and creates `tickets/<ID>-<slug>/PLAN.md` with ordered stages, owners, dependencies, and checkable criteria. **Every phase heading must name its executing subagent by the exact role name from `.omp/agents/`, for example `Phase 2 — backend-developer: Implement API`.** Do not leave the owner only in a table or phase description. Use one owner per phase; when work needs multiple owners, split it into separately owned phases or name every owner in the phase heading. The main agent is never a phase owner. Inventory whether actual user-facing UI and database/persistence areas exist; skills and documentation alone do not establish those domains. If both exist, include separate pre-implementation assessments by `ux-ui-expert` and `database-developer`; either may conclude its domain is unaffected, but neither assessment may be omitted. If only one exists, include its assessment before implementation when that domain is affected. A planner is normally unnecessary for a routine bug fix, but may be assigned for a complex, cross-module, or multi-stage fix.
3. **Visible experience:** for a new or substantially changed screen, component, or user scenario, assign `ux-ui-expert` before frontend work unless a current approved prototype exists. Keep task prototypes under `prototypes/<ID>-<slug>/`; pass the prototype path to frontend and UI-test owners. For any change to visible behavior or a user flow, assign `ui-tester` after implementation to create/update UI/E2E tests and run the full applicable suite.
4. **Domain ownership:** assign the appropriate owners for API contracts, data schemas, security, or infrastructure. Complete relevant analysis, UX, data/security assessment, and contract alignment before implementation; pass confirmed changed paths and scenarios to testers afterward. The database owner controls schemas, SQL, and migrations; do not make data-ownership decisions by inference.
5. **Stage records and completion:** after each stage, give confirmed results to the assigned planner to update `PLAN.md`; mark a stage complete only on the responsible owner's confirmation and actual verification evidence. Before closing, verify required specialist reports and artifact paths: `UNIT_TEST_REPORT.md`, `UI_TEST_REPORT.md` when applicable, and `TECHNICAL_WRITING_REPORT.md`. Reconcile every requested acceptance criterion and required role against actual artifacts and check evidence. Missing or unrun required checks are not successful; record concrete blockers, unchecked scenarios, and limitations.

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
| `architector` | Architecture, conventions, design decisions, ADRs |
| `frontend-developer` | Client source, UI, client state/API integration, frontend configuration |
| `backend-developer` | Server source/logic, `API.md`, backend configuration |
| `database-developer` | `DATABASE.md`, SQL, schemas, and migrations |
| `devops` | `DEPLOYMENT.md`, infrastructure, CI/CD, operations |
| `security-engineer` | `SECURITY.md`, security review and security analysis |
| `ux-ui-expert` | `prototypes/**`, prototype guidance, UI guidelines and user flows |
| `unit-tester` | Unit tests, `TESTING.md` unit guidance, unit-test reports |
| `ui-tester` | UI/E2E tests, `TESTING.md` UI/E2E guidance, UI-test reports |
| `planner` | `tickets/*/PLAN.md` |
| `technical-writer` | `README.md`, user/developer documentation, writing reports; coordinates specialist wording |
| `code-reviewer` | `CONTRIBUTING.md`, code-review guidance and reports |

A developer may make a targeted change only to an existing test if `unit-tester` confirms it became incompatible with the agreed change. The tester reviews that adjustment and reruns the full applicable suite. If verification finds a production-code defect, route it to the relevant developer; testers do not fix production code.
