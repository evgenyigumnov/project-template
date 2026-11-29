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
                    retries=0,
                    continue_on_error=continue_on_error,
                    max_summary_chars=1_000,
                    artifact_root=self.artifact_root,
                    live_log=live_log,
                )

    @staticmethod
    def outcome(status: str) -> runner.ProcessOutcome:
        return runner.ProcessOutcome(
            returncode=0,
            stdout=json.dumps(worker_result(status=status)),
            stderr="",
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
