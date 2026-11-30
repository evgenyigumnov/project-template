# Project Policy for Pi Agents

This file contains the always-relevant project gates. The specialist skill assigned to a worker defines its role-specific instructions; the mere presence of a skill does not assign that role.

## Workflow lead and delegation

The main Pi session is the workflow lead: frame the task, assign required roles, pass context and dependencies, monitor stages, and verify returned results. Save the original request in a task folder before delegating or implementing, following [`tickets/README.md`](tickets/README.md).

**Before any workspace change, classify the work.** Changes to application logic, scripts, configuration, infrastructure, tests, or documentation trigger the role rules below, including small fixes, new files, partial implementations, and fixes found during review. For each such change, dispatch the responsible specialist through the workflow and wait for its result. The lead's own writes are limited to task and workflow metadata (such as `TASK.md`, workflow plans, and logs); it may inspect code and diffs read-only. Creating a project skeleton, demonstrating a fix, changing one line, or writing via patch, shell redirection, or a generator is still specialist work. Assign test execution to the responsible tester. If no appropriate worker can be launched, stop and report the blocker; do not substitute the lead for that worker. These rules apply from the first edit, before a worker has been assigned, and continue after a worker completes: subsequent corrections go back to the owner.

**Before planning any delegated workflow, read the full [subtask-orchestrator skill](.pi/skills/subtask-orchestrator/SKILL.md) and its [plan/result/CLI reference](.pi/skills/subtask-orchestrator/references/plan-format.md).** Run `.pi/skills/subtask-orchestrator/scripts/run_workflow.py` from the repository root; `pi --skill subtask-orchestrator` does not run the workflow runner. For every first task workflow, pass `--timeout-seconds 1800 --retries 0`, regardless of model type; 1800 seconds is the hard limit per worker, not the whole workflow. The subtask-orchestrator skill is the lead's procedure for all delegated workflows, including planning, running, monitoring, verification, local-model sequencing, and recovery.

### Fail-closed ownership gate

**When a specialist is required or assigned, its dependent stages must wait until its workflow step returns a valid `completed` result and the lead verifies the deliverable.** The lead may coordinate, manage task/workflow metadata, and review results read-only; it must not implement, test, write, finish, or repair the specialist's deliverable, including partial work or review findings. Route defects and missing work to the responsible owner with evidence. A failed runner, failed recovery, inconvenient delegation, or missing/invalid worker output never authorizes takeover or dependent work. After the single permitted task-level recovery workflow for that failure class fails, is blocked, times out, or cannot be verified, stop and report diagnostics, blockers, partial changes, missing deliverables, and stages not run. Resume only after a valid completed specialist result is verified. Direct work in the current session is allowed only when no rule requires delegation and no specialist has been assigned.

## Required role triggers and ordered stages

1. **Application code or behavior:** assign the suitable developer role(s), `unit-tester`, and `technical-writer`, with a workflow step for each required role. Developers implement production code and hand off changed paths, expected behavior, scenarios, and build/static-check results. `unit-tester` independently creates or updates unit tests for changed behavior, checks applicable coverage, and runs the full applicable suite. Developers do not create new unit tests. `technical-writer` documents confirmed behavior after it stabilizes or reports why no documentation changes are needed. Also assign `technical-writer` for changes to APIs/contracts, data, security, infrastructure, operations, or user scenarios. For documentation-only work, the technical writer authors the assigned result. Developers must return completed implementation/build/static-check handoffs before tester stages; do not wait for future tester reports inside a one-shot implementation step. When an applicable developer skill requires a package-version increment after all required checks pass, plan a separate post-test developer step, assign exactly one owner for any shared manifest, and route checks affected by the metadata change after the edit. See the [subtask-orchestrator skill](.pi/skills/subtask-orchestrator/SKILL.md) for sequencing. This conditional workflow rule does not establish a universal versioning policy.
2. **Planner:** assign `planner` after saving the task and before implementation for a feature that adds capabilities or significantly changes functionality, or for a new application/project. The planner studies the actual repository and creates `tickets/<ID>-<slug>/PLAN.md` with ordered stages, owners, dependencies, and checkable criteria. Inventory whether actual user-facing UI and a database/persistence area exist; skills and documentation alone do not establish those domains. If both exist, plan separate pre-implementation assessments by `ux-ui-expert` and `database-developer`; either may conclude its domain is unaffected, but neither assessment may be omitted. If only one exists, include its assessment before implementation when that domain is affected. A planner is normally unnecessary for a routine bug fix, but may be assigned for a complex, cross-module, or multi-stage fix.
3. **Visible experience:** for a new or substantially changed screen, component, or user scenario, assign `ux-ui-expert` before frontend work unless a current approved prototype exists. Keep task prototypes under `prototypes/<ID>-<slug>/`; pass the prototype path to frontend and UI-test owners. For any change to visible behavior or a user flow, assign `ui-tester` after implementation to create/update UI/E2E tests and run the full applicable suite.
4. **Domain ownership:** assign the appropriate owners for API contracts, data schemas, security, or infrastructure. Complete relevant analysis, UX, data/security assessment, and contract alignment before implementation; pass confirmed changed paths and scenarios to testers afterward. The database owner controls schemas, SQL, and migrations; do not make data-ownership decisions by inference.
5. **Stage records and completion:** after each stage, pass confirmed results to the assigned planner to update `PLAN.md`; mark a stage complete only on the responsible implementer's confirmation and actual verification evidence. Before closing, verify required specialists' reports and artifact paths: `UNIT_TEST_REPORT.md`, `UI_TEST_REPORT.md` when applicable, and `TECHNICAL_WRITING_REPORT.md`. Missing or unrun required checks are not successful; record concrete blockers, unchecked scenarios, and limitations.

The [subtask-orchestrator skill](.pi/skills/subtask-orchestrator/SKILL.md) defines the workflow procedure and separate timeout/non-timeout recovery policies. The [plan-format reference](.pi/skills/subtask-orchestrator/references/plan-format.md) defines the exact runner contract. Do not conflate runner retries/continuations with lead-managed recovery.

## Canonical project guidance

- Read `TASK.md`, existing task materials, and applicable project/domain documents before work. Read only documents that exist and apply; do not create architecture or database documents without lasting decisions to maintain.
- [`tickets/README.md`](tickets/README.md) is canonical for ticket IDs, task files, prototype links, logs, and Git handling. Keep ticket folders untracked; only `tickets/README.md` is tracked. Do not stage ticket artifacts, and never commit or push without the user's direct request.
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
