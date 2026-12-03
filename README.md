# OMP Project Template

A starter template for OMP projects: project-wide gates in [`AGENTS.md`](AGENTS.md), specialist agents under `.omp/agents/`, and optional guidance for development, testing, security, deployment, tasks, and UI prototypes. Copy the relevant files into a project and adapt them to its actual stack and needs.

## Get started

1. Copy the clean, tracked template content into the project root, adapting it to the project. Include `.omp/agents/`, [`prototypes/README.md`](prototypes/README.md), and [`tickets/README.md`](tickets/README.md) as needed; do not copy the whole `tickets/` directory. Exclude task-local `tickets/<ID>-<slug>/` folders and other untracked personal task artifacts.
2. Install OMP and configure a provider using the [official quickstart](https://omp.sh/docs/quickstart).
3. Open the project root and start `omp`. Review project instructions and agent definitions before trusting repository content.
4. For every request, follow the planner-first dispatch gate in [`AGENTS.md`](AGENTS.md): create `TASK.md`, launch planner as the first actual OMP subtask, wait for its phase-by-phase `PLAN.md`, validate the named owners, then launch a distinct child task for each phase. The main OMP session coordinates and verifies; project subagents perform all requested task work.

## Specialist agents

Each agent definition describes its scope and handoffs. A role's presence does not assign it; project-wide assignment gates are in [`AGENTS.md`](AGENTS.md).

- [`analyst`](.omp/agents/analyst.md) — requirements, domain rules, and task analysis
- [`architector`](.omp/agents/architector.md) — architecture and technical conventions
- [`planner`](.omp/agents/planner.md) — mandatory first-task plans and phase-by-phase progress for every request
- [`frontend-developer`](.omp/agents/frontend-developer.md) — client-side implementation and API integration
- [`backend-developer`](.omp/agents/backend-developer.md) — server-side implementation and APIs
- [`database-developer`](.omp/agents/database-developer.md) — data models, SQL, migrations, and queries
- [`devops`](.omp/agents/devops.md) — infrastructure, CI/CD, and operations
- [`security-engineer`](.omp/agents/security-engineer.md) — security analysis and review
- [`ux-ui-expert`](.omp/agents/ux-ui-expert.md) — interface prototypes and user flows
- [`unit-tester`](.omp/agents/unit-tester.md) — unit-test creation, maintenance, and verification
- [`ui-tester`](.omp/agents/ui-tester.md) — UI/E2E tests and user scenarios
- [`technical-writer`](.omp/agents/technical-writer.md) — user/developer guidance and documentation
- [`code-reviewer`](.omp/agents/code-reviewer.md) — independent code review

## Document map

- [`AGENTS.md`](AGENTS.md) — mandatory roles, stages, ownership, and completion gates
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — development and review process
- [`CONVENTIONS.md`](CONVENTIONS.md) — stack-neutral design and coding conventions
- [`DEPLOYMENT.md`](DEPLOYMENT.md) — target profiles and deployment/operations evidence
- [`SECURITY.md`](SECURITY.md) — security requirements and vulnerability handling
- [`TESTING.md`](TESTING.md) — verification levels, coverage expectations, and test reporting
- [`API.md`](API.md) — API contract scaffold, when the project has an API
- [`tickets/README.md`](tickets/README.md) — task-folder naming, artifacts, and Git handling
- [`prototypes/README.md`](prototypes/README.md) — prototype structure and handoffs

Create or update domain documents only when the project has decisions or requirements to maintain. Examples include `DOMAIN.md`, `BUSINESS_RULES.md`, `REQUIREMENTS.md`, `GLOSSARY.md`, `ARCHITECTURE.md`, `DATABASE.md`, `docs/adr/`, `docs/UNIT_TESTING.md`, and `docs/UI_TESTING.md`; `AGENTS.md` and the role-to-file map identify their owners. Task-specific plans, analyses, reviews, and test reports belong in the task's untracked `tickets/<ID>-<slug>/` folder.
