# Testing Strategy

`unit-tester` is responsible for creating and maintaining unit tests, checking coverage completeness, and running the full applicable suite. Developers are responsible for production code and provide the tester with changed paths, expected behavior, and important scenarios. The UI/E2E section is maintained by `ui-tester`. Testing is a required part of completing any task that changes application behavior.

## Required Rules

- For each changed behavior or rule, `unit-tester` creates or extends unit checks that independently cover it. Map every changed behavior/rule to its checks and cover applicable positive, negative, and boundary cases; add a regression check for bug fixes. Developers do not create new unit tests as part of their implementation.
- A changed function does not require its own standalone test when it has no independent observable behavior. Record why a standalone test is unnecessary and identify the appropriate boundary test covering its effect; this exception does not remove that behavior from the mapping or leave it untested.
- After implementation, the developer gives `unit-tester` the changed paths, expected behavior, relevant rules and scenarios, test entry point, and available test commands. If the developer finds an issue or testing limitation during local verification, they report it to the tester and the orchestrator.
- A developer may change an existing unit test only in agreement with `unit-tester`, when it has been confirmed that the test became incompatible with an agreed contract change (for example, an allowed format or public behavior changed). Such a change is limited to keeping the existing check current; it does not replace tests for new or changed logic. `unit-tester` reviews the change and reruns the suite. If a test reveals a defect in production code, the developer fixes the production code instead of changing the expected behavior in the test.
- For any change to visible behavior, a screen, an action, a state, or a user flow, UI/E2E tests are also created or updated. `ui-tester` writes and runs them after the change is implemented.
- Tests are added as part of the same task, not deferred to a separate future task. The orchestrator assigns `unit-tester` to every task that changes behavior and `ui-tester` to every task that changes visible behavior or a user flow.
- If the project does not yet have the relevant test runner or test command, this is not a reason to skip tests. `unit-tester` or `ui-tester` describes the smallest suitable setup and passes it to the orchestrator; the orchestrator assigns it to the configuration owner and resumes testing after setup.
- Separate tests by level: unit tests check isolated logic, integration/API tests check interactions between components, and UI/E2E tests check user actions and visible states. One level does not replace another when a task affects both.
- Do not weaken or remove checks to make a run pass.

## Verification Levels

- **Unit** — behavior of isolated logic and modules; required for every behavior change. `unit-tester` maps each changed behavior/rule to unit checks, covers applicable positive, negative, boundary, and regression scenarios, and runs the full suite. The developer for the changed stack communicates behavioral requirements and helps fix any production-code defect that is found; they are not responsible for authoring new unit coverage.
- **Integration/API** — interactions between components and API contracts; required when a task changes these interactions. The orchestrator assigns an owner for the checks based on the affected stack. This is a separate level and does not transfer responsibility for new unit tests from `unit-tester` to the developer.
- **UI/E2E** — visible screens, actions, states, errors, and user flows; required for any behavior change visible to the user. The owner is `ui-tester`.
- Additional checks, such as static security analysis, are assigned according to the task's risk and the availability of suitable tools.

## UI/E2E Completion Criteria

For any user-visible behavior change, `ui-tester` creates or updates tests covering the applicable screens, actions, states, important errors, user flows, and regressions, and runs the full applicable UI/E2E suite. Use the supplied approved prototype when one exists; record its path and assess the implemented experience against it. If a required test setup or check is unavailable, report the specific blocker and keep verification blocked or failed, not successful.

Record every warning from the UI/E2E run with its source, likely effect, classification, evidence, and residual risk. A warning is benign only when evidence shows it does not invalidate coverage or results; record any remaining risk. Classify a warning as material when it could invalidate coverage or results, and unresolved when its effect is not established. Errors always block; unresolved warnings block unless evidence establishes benign non-impact, and material warnings block while they could invalidate coverage or results. UI/E2E tests pass only when the full applicable suite completes without errors or unresolved/material warnings that could invalidate coverage or results. Never suppress a warning solely to obtain a pass.

The `ui-tester` report is saved to `tickets/<ID>-<slug>/UI_TEST_REPORT.md` and includes the prototype path when applicable; scenarios and test files; exact commands, exit codes, and actual results; every warning with its source, likely effect, classification, evidence, and residual risk; limitations, uncovered scenarios, and blockers. If tests cannot be run, record the specific reason; do not report the check as successful.

## Tools and Commands

- Before choosing a command, study the actual application structure, test configuration, and available scripts. Do not assume directory, runner, or command names.
- If a test runner is already configured, use it. If there is none, first prepare a specific minimal setup plan for the actual stack and pass it to the orchestrator; tests cannot be considered complete until setup and a test run have taken place.
- `unit-tester` runs the project's full applicable unit-test suite, not just new or affected tests. In the report, provide the exact commands, final exit code, warnings, and environment limitations.
- Project commands and coverage requirements have not yet been defined. Record confirmed commands and thresholds in this document when the relevant configuration is added; do not invent a universal coverage percentage. Evaluate completeness against the requirements and risks of the specific logic, not just the number of tests or overall percentage.

## Required Report and Completion Criteria

For a task that changes behavior, `unit-tester` provides the orchestrator with a report in `tickets/<ID>-<slug>/UNIT_TEST_REPORT.md`. For a task with UI/E2E checks, `ui-tester` provides a report in `tickets/<ID>-<slug>/UI_TEST_REPORT.md`. If the project uses another agreed location for its ticket folder, use that location.

Each report contains:

- scenarios checked and test files created or changed;
- for a unit report, map each changed behavior/rule to its covering checks and applicable positive, negative, boundary, and regression scenarios;
- for a unit report, record why any changed function without independent observable behavior needs no standalone test and identify the boundary-level test covering its effect;
- exact commands and their actual results;
- warnings and environment limitations;
- uncovered scenarios, defects, and blockers; explicitly state if there are no gaps.

The orchestrator does not close a task as completed and verified until all applicable reports have been received and the tests have passed. If tests cannot be created or run, `unit-tester` records the specific reason, uncovered scenarios, and owner of the next step; the verification status remains blocked or failed, not successful.