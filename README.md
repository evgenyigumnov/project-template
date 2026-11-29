# Pi.dev Project Template

A starter template for Pi projects: project-wide gates in [`AGENTS.md`](AGENTS.md), specialist skills under `.pi/skills/`, and optional guidance for development, testing, security, deployment, tasks, and UI prototypes. Copy the relevant files into a project and adapt them to its actual stack and needs.

## Get started

1. Copy the clean, tracked template content into the project root, adapting it to the project. Include `.pi/skills/`, [`prototypes/README.md`](prototypes/README.md), and [`tickets/README.md`](tickets/README.md) as needed; do not copy the whole `tickets/` directory. Exclude task-local `tickets/<ID>-<slug>/` folders, their logs, and other untracked personal task artifacts.
2. Install Pi CLI and configure a provider using the [official quickstart](https://docs.pi.dev/latest).
3. Open the project root and start `pi`. Review and trust project resources only if you trust this repository and its `.pi/` content.
4. For required specialist delegation or a multi-stage task, follow [`AGENTS.md`](AGENTS.md), then read the full [subtask-orchestrator skill](.pi/skills/subtask-orchestrator/SKILL.md) before planning. It describes the workflow procedure; its [plan-format reference](.pi/skills/subtask-orchestrator/references/plan-format.md) is the detailed runner, plan/result, and CLI contract. A task that does not require delegation can be handled in the current session.

## Specialist skills

Each role skill describes its own scope and handoffs. A skill's presence does not assign that role; project-wide assignment gates are in [`AGENTS.md`](AGENTS.md).

- [`analyst`](.pi/skills/analyst/SKILL.md) — requirements, domain rules, and task analysis
- [`architector`](.pi/skills/architector/SKILL.md) — architecture and technical conventions
- [`planner`](.pi/skills/planner/SKILL.md) — staged plans for applicable feature and project work
- [`frontend-developer`](.pi/skills/frontend-developer/SKILL.md) — client-side implementation and API integration
- [`backend-developer`](.pi/skills/backend-developer/SKILL.md) — server-side implementation and APIs
- [`database-developer`](.pi/skills/database-developer/SKILL.md) — data models, SQL, migrations, and queries
- [`devops`](.pi/skills/devops/SKILL.md) — infrastructure, CI/CD, and operations
- [`security-engineer`](.pi/skills/security-engineer/SKILL.md) — security analysis and review
- [`ux-ui-expert`](.pi/skills/ux-ui-expert/SKILL.md) — interface prototypes and user flows
- [`unit-tester`](.pi/skills/unit-tester/SKILL.md) — unit-test creation, maintenance, and verification
- [`ui-tester`](.pi/skills/ui-tester/SKILL.md) — UI/E2E tests and user scenarios
- [`technical-writer`](.pi/skills/technical-writer/SKILL.md) — user/developer guidance and documentation
- [`code-reviewer`](.pi/skills/code-reviewer/SKILL.md) — independent code review
- [`subtask-orchestrator`](.pi/skills/subtask-orchestrator/SKILL.md) — workflow procedure for the lead; it is not a worker assignment

## Document map

- [`AGENTS.md`](AGENTS.md) — mandatory roles, stages, fail-closed ownership, target profiles, and links to canonical guidance
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — development and review process
- [`CONVENTIONS.md`](CONVENTIONS.md) — stack-neutral design and coding conventions
- [`DEPLOYMENT.md`](DEPLOYMENT.md) — target profiles and deployment/operations evidence
- [`SECURITY.md`](SECURITY.md) — security requirements and vulnerability handling
- [`TESTING.md`](TESTING.md) — verification levels, coverage expectations, and test reporting
- [`API.md`](API.md) — API contract scaffold, when the project has an API
- [`tickets/README.md`](tickets/README.md) — task-folder naming, artifacts, and Git handling
- [`prototypes/README.md`](prototypes/README.md) — prototype structure and handoffs
- [Orchestrator plan-format reference](.pi/skills/subtask-orchestrator/references/plan-format.md) — exact workflow plan/result formats and runner/CLI behavior

Create or update domain documents only when the project has decisions or requirements to maintain. Examples include `DOMAIN.md`, `BUSINESS_RULES.md`, `REQUIREMENTS.md`, `GLOSSARY.md`, `ARCHITECTURE.md`, `DATABASE.md`, `docs/adr/`, `docs/UNIT_TESTING.md`, and `docs/UI_TESTING.md`; `AGENTS.md` and the role-to-file map identify their owners. Task-specific plans, analyses, reviews, and test reports belong in the task's untracked `tickets/<ID>-<slug>/` folder.
