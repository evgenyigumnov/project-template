"""Unit coverage for the sequential workflow runner's failure boundaries."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

import run_workflow as runner


def worker_result(
    *,
    status: str = "completed",
    summary: str = "Worker finished",
    verification: list[dict[str, str]] | None = None,
) -> dict[str, object]:
    return {
        "status": status,
        "summary": summary,
        "files_changed": [],
        "verification": [] if verification is None else verification,
        "risks": [],
    }


def plan_for(*steps: tuple[str, tuple[str, ...]]) -> runner.Plan:
    return runner.validate_plan(
        {
            "version": 1,
            "goal": "Exercise workflow execution",
            "context": "",
            "steps": [
                {
                    "id": step_id,
                    "title": step_id,
                    "skill": "unit-tester",
                    "task": "Run this test step",
                    "context": "",
                    "acceptance": ["The step reports its expected result"],
                    "depends_on": list(dependencies),
                }
                for step_id, dependencies in steps
            ],
        }
    )


class ModelResolutionTests(unittest.TestCase):
    def test_workflow_model_environment_is_ignored_for_default_and_blank_cli_values(self) -> None:
        with mock.patch.dict(os.environ, {"PI_WORKFLOW_MODEL": "provider/env-must-be-ignored"}):
            for cli_model in (None, "", "   "):
                with self.subTest(cli_model=cli_model):
                    self.assertIsNone(runner._resolve_model(cli_model))

    def test_explicit_model_is_preserved_and_trimmed(self) -> None:
        with mock.patch.dict(os.environ, {"PI_WORKFLOW_MODEL": "provider/env-must-be-ignored"}):
            self.assertEqual(
                runner._resolve_model("  provider/explicit  "), "provider/explicit"
            )

    def test_unset_and_blank_environment_values_leave_model_unselected(self) -> None:
        with mock.patch.dict(os.environ):
            os.environ.pop("PI_WORKFLOW_MODEL", None)
            self.assertIsNone(runner._resolve_model(None))

        with mock.patch.dict(os.environ, {"PI_WORKFLOW_MODEL": "  \t"}):
            for cli_model in (None, "", "   "):
                with self.subTest(cli_model=cli_model):
                    self.assertIsNone(runner._resolve_model(cli_model))


class ChildEnvironmentTests(unittest.TestCase):
    def test_removes_only_parent_pi_session_metadata_and_sets_recursion_guards(self) -> None:
        base = {
            "PI_SESSION_ID": "parent-session-id",
            "PI_SESSION_FILE": "parent-session-file.jsonl",
            "PI_PROVIDER": "parent-provider",
            "PI_MODEL": "parent-model",
            "PI_REASONING_LEVEL": "parent-reasoning",
            "PI_CODING_AGENT_DIR": "C:/pi/agent",
            "PI_CODING_AGENT_SESSION_DIR": "C:/pi/sessions",
            "PI_PACKAGE_DIR": "C:/pi/packages",
            "PI_OFFLINE": "1",
            "OPENAI_API_KEY": "dummy-test-key",
            "HTTPS_PROXY": "https://proxy.example.test",
            "CUSTOM_SETTING": "preserved",
            "PI_WORKFLOW_CHILD": "0",
            "PI_WORKFLOW_DEPTH": "0",
        }

        child = runner.child_environment(base)

        for name in runner.PI_SESSION_METADATA_ENV:
            with self.subTest(name=name):
                self.assertNotIn(name, child)
        for name in (
            "PI_CODING_AGENT_DIR",
            "PI_CODING_AGENT_SESSION_DIR",
            "PI_PACKAGE_DIR",
            "PI_OFFLINE",
            "OPENAI_API_KEY",
            "HTTPS_PROXY",
            "CUSTOM_SETTING",
        ):
            with self.subTest(name=name):
                self.assertEqual(child[name], base[name])
        self.assertEqual(child["PI_WORKFLOW_CHILD"], "1")
        self.assertEqual(child["PI_WORKFLOW_DEPTH"], "1")
        self.assertEqual(base["PI_WORKFLOW_CHILD"], "0")
        self.assertEqual(base["PI_WORKFLOW_DEPTH"], "0")

    def test_windows_metadata_filter_matches_key_case_insensitively(self) -> None:
        base = {name.lower(): f"parent-{name}" for name in runner.PI_SESSION_METADATA_ENV}
        base["cUsToM_Setting"] = "preserved"

        with mock.patch.object(runner.os, "name", "nt"):
            child = runner.child_environment(base)

        metadata_keys = {name.lower() for name in runner.PI_SESSION_METADATA_ENV}
        self.assertTrue(metadata_keys.isdisjoint(child))
        self.assertEqual(child["cUsToM_Setting"], "preserved")

    def test_posix_filter_keeps_distinct_lowercase_names(self) -> None:
        base = {"PI_MODEL": "parent-model", "pi_model": "custom-value"}

        with mock.patch.object(runner.os, "name", "posix"):
            child = runner.child_environment(base)

        self.assertNotIn("PI_MODEL", child)
        self.assertEqual(child["pi_model"], "custom-value")


class RetryLimitParserTests(unittest.TestCase):
    def test_ordinary_retry_default_and_boundaries(self) -> None:
        self.assertEqual(runner.parser().parse_args(["plan.json"]).retries, 10)
        self.assertEqual(
            runner.parser().parse_args(["plan.json", "--retries", "0"]).retries,
            0,
        )
        self.assertEqual(
            runner.parser().parse_args(["plan.json", "--retries", "10"]).retries,
            10,
        )

    def test_ordinary_retry_rejects_values_outside_zero_through_ten(self) -> None:
        for value in ("-1", "11"):
            with self.subTest(value=value), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    runner.parser().parse_args(["plan.json", "--retries", value])
                self.assertEqual(raised.exception.code, 2)


class ParseWorkerResultTests(unittest.TestCase):
    def test_raw_json_is_strict_and_does_not_log_recovery(self) -> None:
        expected = worker_result(summary='Nested { braces } and an escaped quote: "ok"')
        recovery_log: list[str] = []

        actual = runner.parse_worker_result(
            json.dumps(expected), recovery_logger=recovery_log.append
        )

        self.assertEqual(actual, expected)
        self.assertEqual(recovery_log, [])

    def test_one_prose_and_fenced_result_logs_exactly_one_recovery(self) -> None:
        expected = worker_result()
        raw = json.dumps(expected)
        recovery_log: list[str] = []

        actual = runner.parse_worker_result(
            f"Result follows:\n```json\n{raw}\n```\nDone.",
            recovery_logger=recovery_log.append,
        )

        self.assertEqual(actual, expected)
        self.assertEqual(len(recovery_log), 1)
        self.assertIn("Recovered worker result", recovery_log[0])

    def test_two_schema_valid_objects_are_ambiguous(self) -> None:
        valid = json.dumps(worker_result())

        with self.assertRaisesRegex(runner.WorkflowError, "ambiguous"):
            runner.parse_worker_result(f"First: {valid}\nSecond: {valid}")

    def test_schema_invalid_wrapped_object_is_rejected(self) -> None:
        invalid = json.dumps({"status": "completed", "summary": "missing fields"})

        with self.assertRaisesRegex(runner.WorkflowError, "invalid worker result"):
            runner.parse_worker_result(f"Worker result: {invalid}")

    def test_malformed_and_unbalanced_wrapped_json_are_rejected(self) -> None:
        cases = (
            ("Preamble {status: completed}", "malformed JSON"),
            ('Preamble {"status":"completed"', "unbalanced JSON object"),
        )
        for text, error in cases:
            with self.subTest(text=text):
                with self.assertRaisesRegex(runner.WorkflowError, error):
                    runner.parse_worker_result(text)

    def test_duplicate_json_keys_are_rejected(self) -> None:
        raw = (
            '{"status":"completed","status":"failed","summary":"x",'
            '"files_changed":[],"verification":[],"risks":[]}'
        )

        with self.assertRaisesRegex(runner.WorkflowError, "duplicate JSON object key"):
            runner.parse_worker_result(raw)

    def test_non_finite_json_values_are_rejected(self) -> None:
        raw = (
            '{"status":"completed","summary":"x","files_changed":[],'
            '"verification":[],"risks":[NaN]}'
        )

        with self.assertRaisesRegex(runner.WorkflowError, "non-standard JSON value"):
            runner.parse_worker_result(raw)

    def test_escaped_and_nested_brace_boundaries_are_preserved(self) -> None:
        expected = worker_result(
            summary='Text with braces { and }, nested-looking {"x": {"y": "z"}}, and \\"quotes\\"',
            verification=[{"command": "echo {x}", "outcome": "ok"}],
        )
        raw = json.dumps(expected)
        recovery_log: list[str] = []

        actual = runner.parse_worker_result(
            f"Preamble\n```json\n{raw}\n```",
            recovery_logger=recovery_log.append,
        )

        self.assertEqual(actual, expected)
        self.assertEqual(len(recovery_log), 1)

    def test_non_schema_prose_objects_do_not_make_one_valid_result_ambiguous(self) -> None:
        expected = worker_result()
        raw = json.dumps(expected)
        text = (
            'Examples: {"kind":"note"} and {"count":2}. '
            f"The worker result is:\n```json\n{raw}\n```"
        )
        recovery_log: list[str] = []

        actual = runner.parse_worker_result(text, recovery_logger=recovery_log.append)

        self.assertEqual(actual, expected)
        self.assertEqual(len(recovery_log), 1)


class WorkspaceLockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def make_lock(self) -> runner.WorkspaceLock:
        with mock.patch.object(
            runner.tempfile, "gettempdir", return_value=str(self.root)
        ):
            return runner.WorkspaceLock(self.workspace)

    def test_existing_unlocked_stale_lock_file_can_be_reused(self) -> None:
        lock = self.make_lock()
        lock.path.write_text("10096\n", encoding="ascii")

        with lock:
            self.assertIsNotNone(lock.handle)

        self.assertEqual(lock.path.read_text(encoding="ascii"), f"{os.getpid()}\n")

    def test_overlapping_lock_for_same_workspace_is_rejected(self) -> None:
        first_lock = self.make_lock()
        second_lock = self.make_lock()

        with first_lock:
            try:
                with self.assertRaisesRegex(
                    runner.WorkflowError,
                    "another sequential Pi workflow is already running in this workspace",
                ):
                    second_lock.__enter__()
            finally:
                if second_lock.handle is not None:
                    second_lock.__exit__(None, None, None)
            self.assertIsNone(second_lock.handle)

    def test_released_lock_allows_subsequent_acquisition(self) -> None:
        first_lock = self.make_lock()
        with first_lock:
            self.assertIsNotNone(first_lock.handle)

        second_lock = self.make_lock()
        with second_lock:
            self.assertIsNotNone(second_lock.handle)

    def test_abrupt_child_exit_releases_lock_despite_stale_marker(self) -> None:
        lock = self.make_lock()
        runner_directory = Path(runner.__file__).parent.resolve()
        child_script = textwrap.dedent(
            f"""
            import os
            import sys
            from pathlib import Path
            from unittest import mock

            sys.path.insert(0, {str(runner_directory)!r})
            import run_workflow as runner

            workspace = Path({str(self.workspace)!r})
            with mock.patch.object(
                runner.tempfile, "gettempdir", return_value={str(self.root)!r}
            ):
                lock = runner.WorkspaceLock(workspace)
                lock.__enter__()
                print("lock acquired", os.getpid(), flush=True)
                os._exit(0)
            """
        )
        child = subprocess.run(
            [sys.executable, "-c", child_script],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

        self.assertEqual(child.returncode, 0, msg=child.stderr)
        child_pid = int(child.stdout.split()[2])
        self.assertNotEqual(child_pid, os.getpid())
        self.assertEqual(lock.path.read_text(encoding="ascii"), f"{child_pid}\n")

        with lock:
            self.assertIsNotNone(lock.handle)
        self.assertEqual(lock.path.read_text(encoding="ascii"), f"{os.getpid()}\n")


class FinalAssistantMessageTests(unittest.TestCase):
    def test_turn_end_recovers_text_when_message_end_contains_only_tool_calls(self) -> None:
        result_text = json.dumps(worker_result(summary="final response"))
        events = (
            {
                "type": "message_end",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "toolCall", "name": "read"}],
                    "stopReason": "toolUse",
                },
            },
            {
                "type": "turn_end",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": result_text}],
                    "stopReason": "stop",
                },
                "toolResults": [],
            },
        )

        with tempfile.TemporaryDirectory() as temporary:
            stream = Path(temporary) / "events.jsonl"
            stream.write_text(
                "".join(json.dumps(event) + "\n" for event in events),
                encoding="utf-8",
            )

            final = runner.read_final_assistant_message_details(stream)

        self.assertEqual(runner.parse_worker_result(final.text)["summary"], "final response")
        self.assertEqual(final.stop_reason, "stop")

    def test_agent_end_recovers_final_text_when_message_end_has_only_tool_calls(self) -> None:
        result_text = json.dumps(worker_result(summary="agent end response"))
        events = (
            {
                "type": "message_end",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "toolCall", "name": "bash"}],
                    "stopReason": "toolUse",
                },
            },
            {
                "type": "agent_end",
                "messages": [
                    {
                        "role": "assistant",
                        "content": [{"type": "text", "text": result_text}],
                        "stopReason": "stop",
                    }
                ],
                "willRetry": False,
            },
        )

        with tempfile.TemporaryDirectory() as temporary:
            stream = Path(temporary) / "events.jsonl"
            stream.write_text(
                "".join(json.dumps(event) + "\n" for event in events),
                encoding="utf-8",
            )

            final = runner.read_final_assistant_message_details(stream)

        self.assertEqual(runner.parse_worker_result(final.text)["summary"], "agent end response")
        self.assertEqual(final.stop_reason, "stop")

    def test_empty_agent_end_does_not_promote_an_older_completed_message(self) -> None:
        events = (
            {
                "type": "message_end",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": json.dumps(worker_result())}],
                    "stopReason": "stop",
                },
            },
            {
                "type": "agent_end",
                "messages": [
                    {
                        "role": "assistant",
                        "content": [],
                        "stopReason": "error",
                        "errorMessage": "final response failed",
                    }
                ],
                "willRetry": False,
            },
        )

        with tempfile.TemporaryDirectory() as temporary:
            stream = Path(temporary) / "events.jsonl"
            stream.write_text(
                "".join(json.dumps(event) + "\n" for event in events),
                encoding="utf-8",
            )

            final = runner.read_final_assistant_message_details(stream)

        self.assertEqual(final.text, "")
        self.assertEqual(final.stop_reason, "error")

    def test_later_agent_end_result_recovers_from_an_earlier_error_event(self) -> None:
        result_text = json.dumps(worker_result(summary="recovered result"))
        events = (
            {"type": "error", "message": "transient request error"},
            {
                "type": "agent_end",
                "messages": [
                    {
                        "role": "assistant",
                        "content": [{"type": "text", "text": result_text}],
                        "stopReason": "stop",
                    }
                ],
                "willRetry": False,
            },
        )

        with tempfile.TemporaryDirectory() as temporary:
            stream = Path(temporary) / "events.jsonl"
            stream.write_text(
                "".join(json.dumps(event) + "\n" for event in events),
                encoding="utf-8",
            )

            final = runner.read_final_assistant_message_details(stream)

        self.assertEqual(runner.parse_worker_result(final.text)["summary"], "recovered result")
        self.assertFalse(final.pi_error_event)

    def test_empty_terminal_assistant_message_keeps_its_stop_reason_and_error(self) -> None:
        events = (
            {
                "type": "message_end",
                "message": {
                    "role": "assistant",
                    "content": [],
                    "stopReason": "error",
                    "errorMessage": "provider connection failed",
                },
            },
        )

        with tempfile.TemporaryDirectory() as temporary:
            stream = Path(temporary) / "events.jsonl"
            stream.write_text(
                "".join(json.dumps(event) + "\n" for event in events),
                encoding="utf-8",
            )

            final = runner.read_final_assistant_message_details(stream)

        self.assertEqual(final.text, "")
        self.assertEqual(final.stop_reason, "error")
        self.assertEqual(final.error_message, "provider connection failed")


class WorkflowExecutionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.artifact_root = self.root / "artifacts"
        self.artifact_root.mkdir()
        self.live_log_path = self.root / "workflow.log"

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def run_plan(
        self,
        plan: runner.Plan,
        *,
        continue_on_error: bool,
        process_side_effect,
        retries: int = 0,
    ) -> dict[str, object]:
        skills = {step.id: self.root / f"{step.skill}.md" for step in plan.steps}
        with runner.LiveProgressLog(self.live_log_path) as live_log:
            with mock.patch.object(
                runner, "run_process", side_effect=process_side_effect
            ):
                return runner.run_workflow(
                    plan=plan,
                    pi_bin="unused-pi",
                    model=None,
                    workspace=self.workspace,
                    role_skills=skills,
                    timeout_seconds=10,
                    timeout_checkpoint_seconds=2,
                    retries=retries,
                    continue_on_error=continue_on_error,
                    max_summary_chars=1_000,
                    artifact_root=self.artifact_root,
                    live_log=live_log,
                )

    @staticmethod
    def outcome(
        status: str = "completed",
        *,
        returncode: int | None = 0,
        stop_reason: str | None = None,
        stdout: str | None = None,
        stderr: str = "",
        timed_out: bool = False,
        retryable: bool = True,
        output_error: str | None = None,
        pi_error_event: bool = False,
    ) -> runner.ProcessOutcome:
        return runner.ProcessOutcome(
            returncode=returncode,
            stdout=json.dumps(worker_result(status=status)) if stdout is None else stdout,
            stderr=stderr,
            timed_out=timed_out,
            retryable=retryable,
            stop_reason=stop_reason,
            output_error=output_error,
            pi_error_event=pi_error_event,
        )

    def test_dry_run_report_accounts_for_separate_retry_budgets(self) -> None:
        plan = plan_for(("first", ()))
        for retries, expected_attempts_max in ((0, 22), (10, 32)):
            with self.subTest(retries=retries):
                report = runner.dry_run_report(
                    plan=plan,
                    role_skills={
                        step.id: self.root / f"{step.skill}.md" for step in plan.steps
                    },
                    pi_bin="unused-pi",
                    model=None,
                    workspace=self.workspace,
                    retries=retries,
                    timeout_seconds=10,
                    timeout_checkpoint_seconds=2,
                    max_summary_chars=1_000,
                    continue_on_error=False,
                )

                self.assertEqual(report["ordinary_retries_max"], retries)
                self.assertEqual(report["result_format_retries_max"], 10)
                self.assertEqual(report["process_crash_retries_max"], 10)
                self.assertEqual(report["continuations_max"], 1)
                self.assertEqual(report["steps"][0]["ordinary_retries_max"], retries)
                self.assertEqual(report["steps"][0]["result_format_retries_max"], 10)
                self.assertEqual(report["steps"][0]["process_crash_retries_max"], 10)
                self.assertEqual(report["steps"][0]["continuations_max"], 1)
                self.assertEqual(
                    report["steps"][0]["attempts_max"], expected_attempts_max
                )

    def test_continue_on_error_skips_failed_and_transitive_dependencies(self) -> None:
        plan = plan_for(
            ("failed", ()),
            ("dependent", ("failed",)),
            ("transitive", ("dependent",)),
            ("independent", ()),
        )
        calls: list[str] = []

        def run_step(*_args, step_label: str, **_kwargs) -> runner.ProcessOutcome:
            calls.append(step_label)
            return self.outcome("failed" if step_label == "failed" else "completed")

        report = self.run_plan(
            plan, continue_on_error=True, process_side_effect=run_step
        )
        steps = {step["id"]: step for step in report["steps"]}

        self.assertEqual(calls, ["failed", "independent"])
        self.assertEqual(report["status"], "failed")
        self.assertEqual(steps["dependent"]["status"], "not_run")
        self.assertIn("failed (failed)", steps["dependent"]["reason"])
        self.assertEqual(steps["transitive"]["status"], "not_run")
        self.assertIn("dependent (skipped)", steps["transitive"]["reason"])
        self.assertEqual(steps["independent"]["status"], "completed")

    def test_default_behavior_stops_after_first_failure(self) -> None:
        plan = plan_for(("failed", ()), ("independent", ()), ("dependent", ("failed",)))
        calls: list[str] = []

        def run_step(*_args, step_label: str, **_kwargs) -> runner.ProcessOutcome:
            calls.append(step_label)
            return self.outcome("failed")

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step
        )
        steps = {step["id"]: step for step in report["steps"]}

        self.assertEqual(calls, ["failed"])
        self.assertEqual(report["status"], "failed")
        self.assertEqual(steps["independent"]["status"], "not_run")
        self.assertEqual(steps["dependent"]["status"], "not_run")
        self.assertEqual(steps["dependent"]["reason"], "an earlier step failed")

    def test_timed_out_worker_is_reported_failed_not_completed(self) -> None:
        plan = plan_for(("timed-out", ()))
        timeout = runner.ProcessOutcome(
            returncode=1,
            stdout="",
            stderr="",
            timed_out=True,
            timeout_reason="Pi worker timed out at its 1s maximum runtime",
            retryable=False,
        )

        report = self.run_plan(
            plan,
            continue_on_error=False,
            process_side_effect=lambda *_args, **_kwargs: timeout,
        )

        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["steps"][0]["status"], "failed")
        self.assertNotEqual(report["steps"][0]["status"], "completed")
        self.assertEqual(report["steps"][0]["process_crash_retries"], 0)

    def test_length_stop_reason_gets_one_same_role_continuation_before_dependency(self) -> None:
        plan = plan_for(("first", ()), ("dependent", ("first",)))
        outcomes = iter(
            (
                self.outcome(
                    returncode=1,
                    stdout='{"status":"completed","summary":"partial',
                    stop_reason="length",
                ),
                self.outcome(stdout=json.dumps(worker_result(summary="continued"))),
                self.outcome(),
            )
        )
        calls: list[tuple[str, str, int]] = []

        def run_step(*args, step_label: str, attempt: int, **_kwargs):
            calls.append((step_label, args[1], attempt))
            return next(outcomes)

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step, retries=1
        )
        steps = {step["id"]: step for step in report["steps"]}

        self.assertEqual([call[0] for call in calls], ["first", "first continuation", "dependent"])
        self.assertEqual(calls[0][2], calls[1][2])
        self.assertNotIn("one allowed continuation", calls[0][1])
        self.assertIn("one allowed continuation", calls[1][1])
        self.assertIn("Summary: continued", calls[2][1])
        self.assertEqual(steps["first"]["status"], "completed")
        self.assertEqual(steps["first"]["attempts"], 2)
        self.assertEqual(steps["first"]["result_format_retries"], 0)
        self.assertEqual(steps["first"]["process_crash_retries"], 0)
        self.assertEqual(steps["first"]["continuations"], 1)
        self.assertEqual(steps["dependent"]["status"], "completed")

    def test_clean_incomplete_json_gets_full_step_format_retry_with_dependencies(self) -> None:
        plan = plan_for(
            ("prerequisite", ()),
            ("incomplete", ("prerequisite",)),
            ("dependent", ("incomplete",)),
        )
        calls: list[tuple[str, str]] = []
        outcomes = iter(
            (
                self.outcome(
                    stdout=json.dumps(
                        worker_result(summary="Prerequisite completed")
                    )
                ),
                self.outcome(
                    stdout='{"status":"completed","summary":"unfinished',
                ),
                self.outcome(stdout=json.dumps(worker_result(summary="finished"))),
                self.outcome(
                    stdout=json.dumps(
                        worker_result(summary="Dependent completed")
                    )
                ),
            )
        )

        def run_step(*args, step_label: str, **_kwargs):
            calls.append((step_label, args[1]))
            return next(outcomes)

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step, retries=0
        )
        steps = {step["id"]: step for step in report["steps"]}

        self.assertEqual(
            [call[0] for call in calls],
            ["prerequisite", "incomplete", "incomplete", "dependent"],
        )
        retry_prompt = calls[2][1]
        self.assertIn("automatic full-step result-format retry 1/10", retry_prompt)
        self.assertIn("Step incomplete: incomplete", retry_prompt)
        self.assertIn("Run this test step", retry_prompt)
        self.assertIn("Summary: Prerequisite completed", retry_prompt)
        self.assertIn("Previous result-format diagnostic", retry_prompt)
        self.assertIn("unbalanced JSON object", retry_prompt)
        self.assertIn("must contain exactly these fields", retry_prompt)
        self.assertIn('"files_changed":["string"]', retry_prompt)
        self.assertNotIn("one allowed continuation", retry_prompt)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(steps["incomplete"]["attempts"], 2)
        self.assertEqual(steps["incomplete"]["result_format_retries"], 1)
        self.assertEqual(steps["incomplete"]["result_format_retries_max"], 10)
        self.assertEqual(steps["incomplete"]["ordinary_retries"], 0)
        self.assertEqual(steps["dependent"]["status"], "completed")
        self.assertIn("Summary: finished", calls[3][1])

    def test_schema_invalid_continuation_is_rejected_and_blocks_dependency(self) -> None:
        plan = plan_for(("first", ()), ("dependent", ("first",)))
        invalid_result = {
            "status": "completed",
            "summary": "missing risks",
            "files_changed": [],
            "verification": [],
        }
        outcomes = iter(
            (
                self.outcome(
                    stdout='{"status":"completed","summary":"partial',
                    stop_reason="length",
                ),
                self.outcome(stdout=json.dumps(invalid_result)),
            )
        )
        calls: list[str] = []

        def run_step(*args, step_label: str, **_kwargs):
            calls.append(step_label)
            return next(outcomes)

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step, retries=1
        )
        steps = {step["id"]: step for step in report["steps"]}

        self.assertEqual(calls, ["first", "first continuation"])
        self.assertEqual(report["status"], "failed")
        self.assertEqual(steps["first"]["attempts"], 2)
        self.assertEqual(steps["first"]["result_format_retries"], 0)
        self.assertIn("invalid worker result", steps["first"]["error"])
        self.assertEqual(steps["dependent"]["status"], "not_run")

    def test_noncompleted_continuation_result_does_not_unlock_dependency(self) -> None:
        plan = plan_for(("first", ()), ("dependent", ("first",)))
        outcomes = iter(
            (
                self.outcome(
                    stdout='{"status":"completed","summary":"partial',
                    stop_reason="length",
                ),
                self.outcome("blocked"),
            )
        )
        calls: list[str] = []

        def run_step(*_args, step_label: str, **_kwargs):
            calls.append(step_label)
            return next(outcomes)

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step, retries=1
        )
        steps = {step["id"]: step for step in report["steps"]}

        self.assertEqual(calls, ["first", "first continuation"])
        self.assertEqual(report["status"], "failed")
        self.assertEqual(steps["first"]["result"]["status"], "blocked")
        self.assertIn("worker returned status blocked", steps["first"]["error"])
        self.assertEqual(steps["dependent"]["status"], "not_run")

    def test_continuation_is_capped_at_one_even_if_continuation_is_truncated(self) -> None:
        plan = plan_for(("truncated-twice", ()))
        calls: list[str] = []
        outcomes = iter(
            (
                self.outcome(
                    returncode=1,
                    stdout='{"status":"completed","summary":"partial',
                    stop_reason="length",
                ),
                self.outcome(
                    returncode=1,
                    stdout='{"status":"completed","summary":"still partial',
                    stop_reason="length",
                ),
            )
        )

        def run_step(*_args, **_kwargs):
            calls.append("call")
            return next(outcomes)

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step, retries=1
        )

        self.assertEqual(len(calls), 2)
        self.assertEqual(report["status"], "failed")
        self.assertIn("Pi exited with code 1", report["steps"][0]["error"])
        self.assertEqual(report["steps"][0]["result_format_retries"], 0)

    def test_parser_errors_get_ten_full_step_retries_then_gate_dependency(self) -> None:
        valid = json.dumps(worker_result())
        cases = (
            (
                json.dumps({"status": "completed", "summary": "missing fields"}),
                "invalid worker result",
            ),
            (f"{valid} {valid}", "ambiguous"),
            ('Preamble {"other":"unfinished', "unbalanced JSON object"),
            ("plain text with no JSON object", "no recoverable JSON object"),
        )
        for stdout, expected_error in cases:
            with self.subTest(expected_error=expected_error):
                plan = plan_for(("invalid", ()), ("dependent", ("invalid",)))
                calls: list[str] = []

                def run_step(*_args, step_label: str, **_kwargs):
                    calls.append(step_label)
                    return self.outcome(stdout=stdout)

                report = self.run_plan(
                    plan,
                    continue_on_error=False,
                    process_side_effect=run_step,
                    retries=0,
                )
                steps = {step["id"]: step for step in report["steps"]}

                self.assertEqual(calls, ["invalid"] * 11)
                self.assertEqual(report["status"], "failed")
                self.assertIn(expected_error, steps["invalid"]["error"])
                self.assertEqual(steps["invalid"]["attempts"], 11)
                self.assertEqual(steps["invalid"]["attempts_max"], 22)
                self.assertEqual(steps["invalid"]["result_format_retries"], 10)
                self.assertEqual(steps["invalid"]["result_format_retries_max"], 10)
                self.assertEqual(steps["dependent"]["status"], "not_run")
                self.assertNotIn("continuation", steps["invalid"]["error"])

    def test_generic_process_failure_keeps_configured_retry_without_continuation(self) -> None:
        plan = plan_for(("retry-process", ()))
        calls: list[str] = []
        outcomes = iter(
            (
                self.outcome(returncode=2, stdout="", stderr="temporary process failure"),
                self.outcome(),
            )
        )

        def run_step(*args, **_kwargs):
            calls.append(args[1])
            return next(outcomes)

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step, retries=1
        )

        self.assertEqual(len(calls), 2)
        self.assertNotIn("one allowed continuation", calls[0])
        self.assertIn("This is a retry.", calls[1])
        self.assertNotIn("one allowed continuation", calls[1])
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["steps"][0]["attempts"], 2)
        self.assertEqual(report["steps"][0]["ordinary_retries"], 1)
        self.assertEqual(report["steps"][0]["result_format_retries"], 0)

    def test_abnormal_process_exit_retries_automatically_and_unblocks_dependent(self) -> None:
        plan = plan_for(("first", ()), ("dependent", ("first",)))
        calls: list[str] = []
        outcomes = iter(
            (
                self.outcome(
                    returncode=3221226505,
                    stdout="",
                    stderr="Pi process terminated abnormally",
                ),
                self.outcome(
                    stdout=json.dumps(
                        worker_result(summary="Recovered after process crash")
                    )
                ),
                self.outcome(),
            )
        )

        def run_step(*_args, step_label: str, **_kwargs):
            calls.append(step_label)
            return next(outcomes)

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step, retries=0
        )
        steps = {step["id"]: step for step in report["steps"]}

        self.assertEqual(calls, ["first", "first", "dependent"])
        self.assertEqual(report["status"], "completed")
        self.assertEqual(steps["first"]["status"], "completed")
        self.assertEqual(steps["first"]["attempts"], 2)
        self.assertEqual(steps["first"]["process_crash_retries"], 1)
        self.assertEqual(steps["first"]["process_crash_retries_max"], 10)
        self.assertEqual(steps["first"]["ordinary_retries"], 0)
        self.assertEqual(steps["first"]["ordinary_retries_max"], 0)
        self.assertEqual(steps["first"]["attempts_max"], 22)
        self.assertEqual(
            steps["first"]["result"]["summary"], "Recovered after process crash"
        )
        self.assertEqual(steps["dependent"]["status"], "completed")
        live_log = self.live_log_path.read_text(encoding="utf-8")
        self.assertIn("process-crash retry 1/10", live_log)
        self.assertIn("3221226505", live_log)

    def test_abnormal_process_retry_exhaustion_keeps_dependency_gated(self) -> None:
        plan = plan_for(("first", ()), ("dependent", ("first",)))
        calls: list[str] = []
        outcomes = iter(
            self.outcome(returncode=3221226505, stdout="") for _ in range(11)
        )

        def run_step(*_args, step_label: str, **_kwargs):
            calls.append(step_label)
            return next(outcomes)

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step, retries=0
        )
        steps = {step["id"]: step for step in report["steps"]}

        self.assertEqual(calls, ["first"] * 11)
        self.assertEqual(report["status"], "failed")
        self.assertEqual(steps["first"]["status"], "failed")
        self.assertEqual(steps["first"]["attempts"], 11)
        self.assertEqual(steps["first"]["attempts_max"], 22)
        self.assertEqual(steps["first"]["process_crash_retries"], 10)
        self.assertEqual(steps["first"]["process_crash_retries_max"], 10)
        self.assertEqual(steps["first"]["ordinary_retries"], 0)
        self.assertIn("Pi exited with code 3221226505", steps["first"]["error"])
        self.assertEqual(steps["dependent"]["status"], "not_run")
        live_log = self.live_log_path.read_text(encoding="utf-8")
        self.assertIn("exhausted the automatic process-crash retry limit (10)", live_log)

    def test_ordinary_retry_exhaustion_is_independent_of_automatic_retries(self) -> None:
        plan = plan_for(("ordinary", ()))
        calls: list[str] = []
        outcomes = iter(
            self.outcome(returncode=2, stdout="", stderr="temporary failure")
            for _ in range(11)
        )

        def run_step(*args, **_kwargs):
            calls.append(args[1])
            return next(outcomes)

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step, retries=10
        )

        step = report["steps"][0]
        self.assertEqual(report["status"], "failed")
        self.assertEqual(len(calls), 11)
        self.assertEqual(step["attempts"], 11)
        self.assertEqual(step["ordinary_retries"], 10)
        self.assertEqual(step["ordinary_retries_max"], 10)
        self.assertEqual(step["process_crash_retries"], 0)
        self.assertEqual(step["result_format_retries"], 0)

    def test_all_retry_budgets_are_independent_and_allow_thirty_two_worker_runs(self) -> None:
        plan = plan_for(("all-budgets", ()))
        calls: list[str] = []

        def run_step(*args, step_label: str, **_kwargs):
            calls.append(step_label)
            index = len(calls) - 1
            if index < 30:
                retry_type = index % 3
                if retry_type == 0:
                    return self.outcome(
                        returncode=2, stdout="", stderr="temporary process failure"
                    )
                if retry_type == 1:
                    return self.outcome(returncode=3221226505, stdout="")
                return self.outcome(stdout='{"status":"completed","summary":"invalid')
            if index == 30:
                return self.outcome(
                    stdout='{"status":"completed","summary":"partial',
                    stop_reason="length",
                )
            return self.outcome()

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step, retries=10
        )

        step = report["steps"][0]
        self.assertEqual(report["status"], "completed")
        self.assertEqual(len(calls), 32)
        self.assertEqual(step["attempts"], 32)
        self.assertEqual(step["attempts_max"], 32)
        self.assertEqual(step["ordinary_retries"], 10)
        self.assertEqual(step["ordinary_retries_max"], 10)
        self.assertEqual(step["process_crash_retries"], 10)
        self.assertEqual(step["process_crash_retries_max"], 10)
        self.assertEqual(step["result_format_retries"], 10)
        self.assertEqual(step["result_format_retries_max"], 10)
        self.assertEqual(step["continuations"], 1)

    def test_blocked_and_failed_worker_reports_keep_configured_retry(self) -> None:
        for worker_status in ("blocked", "failed"):
            with self.subTest(worker_status=worker_status):
                plan = plan_for(("retry-report", ()))
                calls: list[str] = []
                outcomes = iter((self.outcome(worker_status), self.outcome()))

                def run_step(*args, **_kwargs):
                    calls.append(args[1])
                    return next(outcomes)

                report = self.run_plan(
                    plan,
                    continue_on_error=False,
                    process_side_effect=run_step,
                    retries=1,
                )

                self.assertEqual(len(calls), 2)
                self.assertNotIn("one allowed continuation", calls[0])
                self.assertIn("This is a retry.", calls[1])
                self.assertEqual(report["status"], "completed")
                self.assertEqual(report["steps"][0]["attempts"], 2)
                self.assertEqual(report["steps"][0]["ordinary_retries"], 1)
                self.assertEqual(report["steps"][0]["result_format_retries"], 0)

    def test_hard_timeout_is_not_retried_or_continued(self) -> None:
        plan = plan_for(("timeout", ()))
        calls: list[str] = []
        timeout = self.outcome(
            returncode=1,
            stdout="",
            timed_out=True,
            retryable=False,
        )

        def run_step(*args, **_kwargs):
            calls.append(args[1])
            return timeout

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step, retries=1
        )

        self.assertEqual(len(calls), 1)
        self.assertNotIn("one allowed continuation", calls[0])
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["steps"][0]["attempts"], 1)
        self.assertEqual(report["steps"][0]["result_format_retries"], 0)
        self.assertEqual(report["steps"][0]["process_crash_retries"], 0)

    def test_historical_tool_error_does_not_override_authoritative_final_message(self) -> None:
        cases = (
            ("partial response", "length"),
            (json.dumps(worker_result(summary="recovered")), "stop"),
        )
        with tempfile.TemporaryDirectory() as temporary:
            stream = Path(temporary) / "events.jsonl"
            for text, stop_reason in cases:
                with self.subTest(stop_reason=stop_reason):
                    events = (
                        {
                            "type": "tool_execution_end",
                            "toolName": "bash",
                            "toolCallId": "ordinary-failure",
                            "isError": True,
                            "result": {"content": "command failed"},
                        },
                        {
                            "type": "message_end",
                            "message": {
                                "role": "assistant",
                                "content": text,
                                "stopReason": stop_reason,
                            },
                        },
                    )
                    stream.write_text(
                        "".join(json.dumps(event) + "\n" for event in events),
                        encoding="utf-8",
                    )

                    final = runner.read_final_assistant_message_details(stream)

                    self.assertEqual(final.text, text)
                    self.assertEqual(final.stop_reason, stop_reason)
                    self.assertFalse(final.pi_error_event)

    def test_historical_tool_failure_does_not_veto_length_continuation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            stream = Path(temporary) / "events.jsonl"
            events = (
                {
                    "type": "tool_execution_end",
                    "toolName": "bash",
                    "toolCallId": "ordinary-failure",
                    "isError": True,
                    "result": {"content": "command failed"},
                },
                {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": '{"status":"completed","summary":"partial',
                        "stopReason": "length",
                    },
                },
            )
            stream.write_text(
                "".join(json.dumps(event) + "\n" for event in events),
                encoding="utf-8",
            )
            final = runner.read_final_assistant_message_details(stream)

        plan = plan_for(("recover", ()))
        outcomes = iter(
            (
                self.outcome(
                    returncode=1,
                    stdout=final.text,
                    stop_reason=final.stop_reason,
                    pi_error_event=final.pi_error_event,
                ),
                self.outcome(stdout=json.dumps(worker_result(summary="recovered"))),
            )
        )
        calls: list[str] = []

        def run_step(*_args, step_label: str, **_kwargs):
            calls.append(step_label)
            return next(outcomes)

        report = self.run_plan(
            plan, continue_on_error=False, process_side_effect=run_step
        )

        self.assertFalse(final.pi_error_event)
        self.assertEqual(final.stop_reason, "length")
        self.assertEqual(calls, ["recover", "recover continuation"])
        self.assertEqual(report["status"], "completed")

    def test_final_aborted_and_error_stop_reasons_fail_without_continuation(self) -> None:
        for stop_reason in ("aborted", "error"):
            with self.subTest(stop_reason=stop_reason):
                plan = plan_for(("final-stop", ()))
                calls: list[str] = []

                def run_step(*args, **_kwargs):
                    calls.append(args[1])
                    return self.outcome(returncode=3221226505, stop_reason=stop_reason)

                report = self.run_plan(
                    plan, continue_on_error=False, process_side_effect=run_step
                )

                self.assertEqual(len(calls), 1)
                self.assertNotIn("one allowed continuation", calls[0])
                self.assertEqual(report["status"], "failed")
                self.assertEqual(report["steps"][0]["attempts"], 1)
                self.assertEqual(report["steps"][0]["result_format_retries"], 0)
                self.assertEqual(report["steps"][0]["process_crash_retries"], 0)

    def test_launch_output_and_pi_errors_do_not_use_format_retries(self) -> None:
        cases = (
            (
                "launch",
                runner.ProcessOutcome(
                    returncode=None,
                    stdout="",
                    stderr="",
                    launch_error="Pi executable could not be started",
                ),
            ),
            (
                "output",
                self.outcome(
                    stdout="not valid JSON",
                    output_error="no final assistant payload",
                ),
            ),
            (
                "pi-error",
                self.outcome(
                    stdout="not valid JSON",
                    stop_reason="error",
                    pi_error_event=True,
                ),
            ),
        )
        for label, outcome in cases:
            with self.subTest(failure=label):
                plan = plan_for((label, ()))
                calls = 0

                def run_step(*_args, **_kwargs):
                    nonlocal calls
                    calls += 1
                    return outcome

                report = self.run_plan(
                    plan,
                    continue_on_error=False,
                    process_side_effect=run_step,
                    retries=0,
                )

                self.assertEqual(calls, 1)
                self.assertEqual(report["status"], "failed")
                self.assertEqual(report["steps"][0]["attempts"], 1)
                self.assertEqual(report["steps"][0]["result_format_retries"], 0)
                self.assertEqual(report["steps"][0]["ordinary_retries"], 0)
                self.assertEqual(report["steps"][0]["process_crash_retries"], 0)

    def test_continuation_excerpt_never_exceeds_diagnostic_limit(self) -> None:
        excerpt = runner._continuation_excerpt(
            "partial output " * runner.MAX_DIAGNOSTIC_CHARS,
            "diagnostic " * runner.MAX_DIAGNOSTIC_CHARS,
        )

        self.assertLessEqual(len(excerpt), runner.MAX_DIAGNOSTIC_CHARS)
        self.assertTrue(excerpt.startswith("Partial worker output:\n"))
        self.assertIn("\nDiagnostic:\n", excerpt)

    def test_compact_json_round_trips_unicode_on_cp1251_stdout(self) -> None:
        value = {"summary": "Продолжение ✓", "files_changed": ["café.txt"]}
        encoded_stream = io.BytesIO()
        cp1251_stdout = io.TextIOWrapper(encoded_stream, encoding="cp1251")

        with contextlib.redirect_stdout(cp1251_stdout):
            runner._print_compact_json(value)
        cp1251_stdout.flush()
        rendered = encoded_stream.getvalue().decode("cp1251")

        self.assertTrue(rendered.isascii())
        self.assertEqual(json.loads(rendered), value)


class RunProcessTimeoutTests(unittest.TestCase):
    @staticmethod
    def command_that_stays_quiet(duration: float) -> list[str]:
        assistant_text = json.dumps(worker_result())
        script = textwrap.dedent(
            f"""
            import json, time
            def emit(event):
                print(json.dumps(event), flush=True)
            emit({{"type":"tool_execution_start","toolName":"bash","toolCallId":"quiet-1","args":{{"command":"quiet test command"}}}})
            time.sleep({duration!r})
            emit({{"type":"tool_execution_end","toolName":"bash","toolCallId":"quiet-1","result":{{"content":"done"}}}})
            emit({{"type":"message_end","message":{{"role":"assistant","content":{assistant_text!r}}}}})
            """
        )
        return [sys.executable, "-u", "-c", script]

    @staticmethod
    def command_with_empty_error_response() -> list[str]:
        event = {
            "type": "message_end",
            "message": {
                "role": "assistant",
                "content": [],
                "stopReason": "error",
                "errorMessage": "provider connection failed",
            },
        }
        script = "import json; print(json.dumps(" + repr(event) + "), flush=True)"
        return [sys.executable, "-u", "-c", script]

    def test_empty_final_response_reports_stop_reason_and_provider_error(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            with runner.LiveProgressLog(Path(temporary) / "progress.log") as live_log:
                outcome = runner.run_process(
                    self.command_with_empty_error_response(),
                    "test prompt",
                    cwd=Path.cwd(),
                    env=os.environ.copy(),
                    timeout_seconds=3,
                    timeout_checkpoint_seconds=2,
                    step_label="empty-error",
                    attempt=1,
                    live_log=live_log,
                )

        diagnostic = runner.process_diagnostic(outcome, timeout_seconds=3)
        self.assertEqual(outcome.returncode, 0)
        self.assertIn("stopReason=error", outcome.output_error or "")
        self.assertIn("provider connection failed", outcome.output_error or "")
        self.assertIn("stopReason=error", diagnostic or "")

    def test_quiet_active_command_survives_checkpoints_before_hard_timeout(self) -> None:
        command = self.command_that_stays_quiet(0.8)
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as temporary:
            with runner.LiveProgressLog(Path(temporary) / "progress.log") as live_log:
                with contextlib.redirect_stderr(stderr):
                    outcome = runner.run_process(
                        command,
                        "test prompt",
                        cwd=Path.cwd(),
                        env=os.environ.copy(),
                        timeout_seconds=4,
                        timeout_checkpoint_seconds=0.2,
                        step_label="quiet-command",
                        attempt=1,
                        live_log=live_log,
                    )

        self.assertFalse(outcome.timed_out)
        self.assertEqual(outcome.returncode, 0)
        self.assertEqual(runner.parse_worker_result(outcome.stdout)["status"], "completed")
        self.assertIn("timeout checkpoint", stderr.getvalue())
        self.assertIn("active shell command has had no update", stderr.getvalue())

    def test_hard_timeout_still_terminates_quiet_worker(self) -> None:
        command = self.command_that_stays_quiet(6)
        stderr = io.StringIO()
        started = time.monotonic()
        with tempfile.TemporaryDirectory() as temporary:
            with runner.LiveProgressLog(Path(temporary) / "progress.log") as live_log:
                with contextlib.redirect_stderr(stderr):
                    outcome = runner.run_process(
                        command,
                        "test prompt",
                        cwd=Path.cwd(),
                        env=os.environ.copy(),
                        timeout_seconds=0.5,
                        timeout_checkpoint_seconds=0.1,
                        step_label="hard-timeout",
                        attempt=1,
                        live_log=live_log,
                    )
        elapsed = time.monotonic() - started

        self.assertTrue(outcome.timed_out)
        self.assertFalse(outcome.retryable)
        self.assertIn("maximum runtime", outcome.timeout_reason or "")
        self.assertLess(elapsed, 5)
        self.assertIn("stopped:", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
