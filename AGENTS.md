# Project Policy for OMP Agents

This file contains the always-relevant project gates. A specialist agent definition gives role-specific instructions; its presence does not assign that role.

## Mandatory execution mode: orchestrator dispatches; subagents deliver

**For every request, the main OMP session is the workflow orchestrator. Actual project subagents own and produce every substantive deliverable.** This applies to routine fixes, one-line changes, documentation, analysis, tests, reviews, and large tasks.

Follow this dispatch sequence on every task:

1. Inspect only enough repository structure to route the request and classify its deliverables. Create the ticket folder and TASK.md before delegating; the main session owns this workflow record and task metadata.
2. Identify every substantive deliverable and its exact project role. After TASK.md exists, launch an actual OMP subtask for each ready work item and give it owned paths, context, dependencies, and acceptance criteria.
3. For a feature, new project, multi-stage task, cross-module fix, or dependent deliverables, launch planner as its own subtask. The planner owns PLAN.md and maps every actionable phase to one exact project role.
4. Validate the plan before downstream work. Then launch a distinct actual OMP subtask for each phase, to the exact role named for that phase. One phase per assignment; repeated phases for the same role still receive separate assignments.
5. Wait for each assigned owner to hand off its artifact and evidence. The main session coordinates dependencies, relays confirmed results to planner, checks the artifacts and evidence, and maintains workflow metadata.
6. If a suitable subagent cannot be launched or a phase cannot be assigned, mark that phase blocked and report the blocker. Keep dependent work gated until a named owner can take it.

**Dispatch is the hard start gate:** a role name in a file or message is a plan, not delegation. A phase starts only after the main OMP session launches its actual subtask. The main session coordinates and verifies; subagents perform the assigned analysis, planning, authoring, implementation, tests, or review.

**Main-session boundary:** the only task work the main session performs directly is routing, the required TASK.md workflow record, dispatch, coordination, evidence checks, and task metadata. It does not author, analyze, implement, test, or review a requested deliverable assigned to a subagent. If dispatch fails, stop at the gate and report the blocker; preserve the assignment boundary.

Before any workspace change, classify the request against the role triggers below and assign a subagent owner to every deliverable. Save the original request, confirmed acceptance criteria, assumptions, questions, owner, and status in TASK.md before dispatch. For multi-stage work, planner records the ordered phases, exact owners, dependencies, and checkable completion criteria before downstream phases begin. No requested deliverable may be assigned to the main session as its work owner.

Give every subagent a self-contained assignment: task, role, owned paths, context, constraints, dependencies, and acceptance criteria. Subagents do not receive the main conversation. Parallelize only independent work with non-overlapping paths. Do not place secrets in assignments or logs.

**At every handoff, repeat the ownership check:** the named subagent reports changed paths or artifacts, outcome, exact verification commands and results, and risks, open questions, or blockers. A status alone is not evidence. The main session checks the actual deliverable, then gives confirmed results to planner for the plan record. If work is incomplete, return it to the same owner for a focused follow-up; keep dependent phases gated while that owner finishes.

## Required role triggers and ordered stages

1. **Application code or behavior:** assign the suitable developer role(s), `unit-tester`, and `technical-writer`, with a distinct OMP subtask for each required role. Developers implement production code and hand off changed paths, expected behavior, scenarios, and build/static-check results. `unit-tester` independently creates or updates unit tests for changed behavior, checks applicable coverage, and runs the full applicable suite. Developers do not create new unit tests. `technical-writer` documents confirmed behavior after it stabilizes or reports why no documentation changes are needed. Also assign `technical-writer` for changes to APIs/contracts, data, security, infrastructure, operations, or user scenarios. For documentation-only work, the technical writer authors the assigned result. Developers must complete implementation/build/static-check handoffs before tester work; they do not wait for future tester results inside their own assignment. When an applicable developer agent requires a package-version increment after all required checks pass, schedule a separate post-test developer subtask. Assign exactly one owner for any shared manifest and run affected checks after the metadata change. This conditional rule does not establish universal versioning policy.
2. **Planner and phase ownership:** after TASK.md exists, assign planner as a separate subagent before implementation for every feature, new project, multi-stage task, cross-module fix, or task with dependent deliverables. The planner owns tickets/<ID>-<slug>/PLAN.md. A routine single-owner fix may omit planning, but its deliverable still belongs to a project subagent.

   **Planner output is the phase-by-phase dispatch map.** Every actionable phase heading names exactly one executing role using the exact name of an available .omp/agents/<role>.md file. Use this form: `### Phase N — backend-developer: Implement API`. Every phase body includes these fields:

       - agent: backend-developer
       - subtask: pending dispatch, replaced with the actual OMP task name or ID after launch
       - Owned paths: ...
       - Dependencies: ...
       - Deliverable: ...
       - Completion criteria: ...
       - Status: Not started, In progress, Completed, or Blocked

   The agent value must match the heading role and an existing role file. The subtask field records the actual dispatch. Once the main OMP session launches that phase's distinct task, it sends the exact task name or ID to planner, and planner records it before the next dependent handoff. Never leave a completed phase with pending dispatch.

   **A role name in PLAN.md is not delegation.** The main OMP session launches one actual, distinct OMP subtask for every actionable phase before that phase begins, including planner's planning and closeout phases. Repeated phases owned by the same role each receive separate tasks. The main agent is never a phase owner or substitute executor.

   Before execution, the main session checks every heading, matching agent value, actual dispatch, paths, dependencies, deliverable, completion criteria, and status. A missing, generic, mismatched, unavailable, or undispatched owner makes the plan invalid: return it to planner for correction and keep execution gated. After each phase, send the owner's actual handoff to planner; planner records evidence and updates status before dependent work proceeds. Keep unrun checks explicitly unverified.

   The planner applies the role sequence below as relevant and records a short scope-based reason for omitting an otherwise applicable role. Do not combine work for different owners under a generic phase:

   - Requirements and domain facts — analyst.
   - Repository inspection, phase design, dependency mapping, and PLAN.md creation — planner.
   - UI/user-flow assessment and prototype — ux-ui-expert, before frontend implementation when required.
   - Data/persistence assessment, schema, SQL, and migrations — database-developer, before implementation when required.
   - Architecture decisions — architector, when architecture needs to be decided or changed.
   - Production changes — backend-developer, frontend-developer, or devops, each owning only its relevant paths.
   - Unit verification — unit-tester, after implementation handoff. Visible UI/user-flow verification — ui-tester, after implementation handoff.
   - Confirmed documentation — technical-writer, after behavior or decisions stabilize.
   - Independent code review — code-reviewer, when required by the request or task risk.
   - Phase-result recording and plan closeout — planner, in a distinct assigned phase.

   The planner inventories whether actual user-facing UI and database/persistence areas exist; skills and documentation alone do not establish those domains. If both exist, plan separate pre-implementation assessments by ux-ui-expert and database-developer; either may conclude its domain is unaffected, but neither assessment may be omitted. If only one exists, include its assessment before implementation when affected.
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
