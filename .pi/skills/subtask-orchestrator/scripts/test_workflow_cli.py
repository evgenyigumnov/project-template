"""Deterministic end-to-end coverage for the workflow runner's CLI flow.

The test starts the runner's real ``main(argv)`` CLI entry point in a subprocess
and supplies a local fake Pi executable. No live Pi process, model, or GPU is
used. Because tests may themselves run as a workflow child, the tiny bootstrap
mocks only the runner's outer recursion guard; it does not change either
PI_WORKFLOW_CHILD or PI_WORKFLOW_DEPTH.
"""

from __future__ import annotations

import json
import os
import signal
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT_DIR = Path(__file__).resolve().parent
EXPECTED_CRASH_CODES = (
    {"3221226505", "-1073740791"}
    if os.name == "nt"
    else {str(-signal.SIGTERM)}
)


FAKE_PI_SOURCE = r'''from __future__ import annotations

import json
import os
import re
import signal
import sys
from pathlib import Path

prompt = sys.stdin.buffer.read().decode("utf-8")
args = sys.argv[1:]
skill = args[args.index("--skill") + 1]
match = re.search(r"^Step ([a-z0-9_-]+):", prompt, re.MULTILINE)
if match is None:
    raise SystemExit("step id missing from prompt")
step_id = match.group(1)
continuation = "This is the one allowed continuation of an incomplete response." in prompt
format_retry = "This is automatic full-step result-format retry " in prompt
log_path = Path(os.environ["FAKE_PI_CALL_LOG"])
prior_calls = (
    [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    if log_path.exists()
    else []
)
attempt_for_step = sum(
    1
    for prior_call in prior_calls
    if prior_call["step"] == step_id and not prior_call["continuation"]
) + 1
call = {
    "step": step_id,
    "skill": skill,
    "args": args,
    "continuation": continuation,
    "format_retry": format_retry,
    "prompt": prompt,
}
with log_path.open("a", encoding="utf-8") as log:
    log.write(json.dumps(call, ensure_ascii=True) + "\n")

scenario = os.environ.get("FAKE_PI_SCENARIO", "success")

def emit(event):
    print(json.dumps(event, ensure_ascii=True), flush=True)

def assistant_result(value, stop_reason="stop"):
    emit({
        "type": "message_end",
        "message": {"role": "assistant", "content": value, "stopReason": stop_reason},
    })

if step_id == "first" and not continuation:
    if scenario.startswith("process-crash") and (
        scenario == "process-crash-exhausted" or attempt_for_step == 1
    ):
        if os.name == "nt":
            raise SystemExit(3221226505)
        os.kill(os.getpid(), signal.SIGTERM)
    elif scenario.startswith("process-crash"):
        assistant_result(json.dumps({
            "status": "completed",
            "summary": "Recovered after simulated process crash",
            "files_changed": [],
            "verification": [],
            "risks": [],
        }, ensure_ascii=True))
    elif scenario == "tool-use-exit" or (
        scenario.startswith("tool-use-retry") and attempt_for_step == 1
    ):
        assistant_result(
            [
                {
                    "type": "toolCall",
                    "id": "call-1",
                    "name": "bash",
                    "arguments": {"command": "ls"},
                }
            ],
            "toolUse",
        )
    elif scenario == "multi-tool-final":
        assistant_messages = []
        for tool_id, tool_name, tool_args, output in (
            ("call-read", "read", {"path": "README.md"}, "README read"),
            (
                "call-write",
                "write",
                {"path": "hello.txt", "content": "Hello, world!\\n"},
                "Hello World file written",
            ),
        ):
            tool_message = {
                "role": "assistant",
                "content": [
                    {
                        "type": "toolCall",
                        "id": tool_id,
                        "name": tool_name,
                        "arguments": tool_args,
                    }
                ],
                "stopReason": "toolUse",
            }
            assistant_messages.append(tool_message)
            emit({"type": "message_end", "message": tool_message})
            emit(
                {
                    "type": "tool_execution_start",
                    "toolCallId": tool_id,
                    "toolName": tool_name,
                    "args": tool_args,
                }
            )
            tool_result = {"content": [{"type": "text", "text": output}]}
            emit(
                {
                    "type": "tool_execution_end",
                    "toolCallId": tool_id,
                    "toolName": tool_name,
                    "result": tool_result,
                    "isError": False,
                }
            )
            emit(
                {
                    "type": "turn_end",
                    "message": tool_message,
                    "toolResults": [tool_result],
                }
            )
        final_message = {
            "role": "assistant",
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {
                            "status": "completed",
                            "summary": "Completed after multiple tool calls",
                            "files_changed": ["hello.txt"],
                            "verification": [
                                {
                                    "command": "read README.md; write hello.txt",
                                    "outcome": "both tool calls completed",
                                }
                            ],
                            "risks": [],
                        },
                        ensure_ascii=True,
                    ),
                }
            ],
            "stopReason": "stop",
        }
        assistant_messages.append(final_message)
        emit({"type": "message_end", "message": final_message})
        emit({"type": "turn_end", "message": final_message, "toolResults": []})
        emit({"type": "agent_end", "messages": assistant_messages, "willRetry": False})
        emit({"type": "agent_settled", "aborted": False})
    elif scenario.startswith("tool-use-retry"):
        assistant_result(json.dumps({
            "status": "completed",
            "summary": "Completed on explicit retry",
            "files_changed": [],
            "verification": [],
            "risks": [],
        }, ensure_ascii=True))
    elif scenario.startswith("format-invalid"):
        if scenario == "format-invalid-success" and attempt_for_step > 1:
            assistant_result(json.dumps({
                "status": "completed",
                "summary": "Backend task completed after format retry",
                "files_changed": ["backend/src/main.rs"],
                "verification": [
                    {"command": "cargo build", "outcome": "passed"}
                ],
                "risks": [],
            }, ensure_ascii=True))
        else:
            invalid_result = {
                "status": "completed",
                "summary": "Backend task was implemented and verified",
                "verification": [],
                "scaffold": {"connection": "configured"},
                "auth": {"login": "implemented"},
                "task_crud": {"routes": "implemented"},
                "api_documentation": {"updated": True},
                "limitations": [],
            }
            fence = chr(96) * 3
            assistant_result(
                fence + "json\n"
                + json.dumps(invalid_result, ensure_ascii=True)
                + "\n" + fence
            )
    else:
        assistant_result('{"status":"completed","summary":"partial', "length")
elif step_id == "first" and continuation and scenario == "invalid-continuation":
    invalid = json.dumps({
        "status": "completed",
        "summary": "Looks complete but misses a required field",
        "files_changed": [],
        "verification": [],
    }, ensure_ascii=True)
    assistant_result(invalid)
elif step_id == "first" and continuation:
    # This historical ordinary tool failure must not veto the final valid result.
    emit({
        "type": "tool_execution_end",
        "toolName": "bash",
        "toolCallId": "ordinary-failure",
        "isError": True,
        "result": {"content": "deterministic command failed"},
    })
    assistant_result(json.dumps({
        "status": "completed",
        "summary": "Продолжение ✓",
        "files_changed": [],
        "verification": [],
        "risks": [],
    }, ensure_ascii=True))
elif step_id == "dependent":
    assistant_result(json.dumps({
        "status": "completed",
        "summary": "Dependent step ran after valid completion",
        "files_changed": [],
        "verification": [],
        "risks": [],
    }, ensure_ascii=True))
else:
    raise SystemExit("unexpected fake Pi invocation")
'''


CLI_BOOTSTRAP = r'''import sys
from unittest import mock

sys.path.insert(0, sys.argv.pop(1))
sys.dont_write_bytecode = True
import run_workflow

# The test process is already inside a bounded worker. Keep inherited workflow
# guard variables untouched while exercising the actual CLI main function.
with mock.patch.object(run_workflow, "check_recursion_guard", return_value=None):
    raise SystemExit(run_workflow.main())
'''


class WorkflowCliEndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory(prefix="workflow-cli-e2e-")
        self.root = Path(self.temporary_directory.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        for skill in ("unit-tester", "technical-writer"):
            skill_file = self.workspace / ".pi" / "skills" / skill / "SKILL.md"
            skill_file.parent.mkdir(parents=True, exist_ok=True)
            skill_file.write_text("# Deterministic test skill\n", encoding="utf-8")
        self.fake_pi = self._create_fake_pi()
        self.plan = self.root / "plan.json"
        self.plan.write_text(
            json.dumps(
                {
                    "version": 1,
                    "goal": "Check bounded continuation and dependency gating",
                    "context": "Deterministic CLI E2E",
                    "steps": [
                        {
                            "id": "first",
                            "title": "First step",
                            "skill": "unit-tester",
                            "task": "Return a completed worker result",
                            "context": "",
                            "acceptance": ["A completed result is required"],
                            "depends_on": [],
                        },
                        {
                            "id": "dependent",
                            "title": "Dependent step",
                            "skill": "technical-writer",
                            "task": "Run only after the first step completed",
                            "context": "",
                            "acceptance": ["The first step completed"],
                            "depends_on": ["first"],
                        },
                    ],
                },
                ensure_ascii=True,
            ),
            encoding="utf-8",
        )
        self.bootstrap = self.root / "runner_cli_bootstrap.py"
        self.bootstrap.write_text(CLI_BOOTSTRAP, encoding="utf-8")
        self.last_artifacts_dir: Path | None = None

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def _create_fake_pi(self) -> Path:
        helper = self.root / "fake_pi.py"
        helper.write_text(FAKE_PI_SOURCE, encoding="utf-8")
        if os.name == "nt":
            executable = self.root / "fake_pi.cmd"
            executable.write_text(
                "@echo off\r\n"
                + f'"{sys.executable}" "%~dp0fake_pi.py" %*\r\n',
                encoding="utf-8",
            )
        else:
            executable = self.root / "fake_pi"
            executable.write_text(
                "#!/bin/sh\n"
                + f"exec {shlex.quote(sys.executable)} "
                + '"$(dirname "$0")/fake_pi.py" "$@"\n',
                encoding="utf-8",
            )
            executable.chmod(0o755)
        return executable

    def _run_cli(
        self,
        scenario: str,
        *,
        retries: int | None = 0,
        model: str | None = None,
        workflow_model: str | None = None,
        retain_artifacts: bool = False,
    ):
        call_log = self.root / f"calls-{scenario}.jsonl"
        live_log = self.root / f"live-{scenario}.log"
        env = os.environ.copy()
        env["FAKE_PI_CALL_LOG"] = str(call_log)
        env["FAKE_PI_SCENARIO"] = scenario
        env.pop("PI_WORKFLOW_MODEL", None)
        if workflow_model is not None:
            env["PI_WORKFLOW_MODEL"] = workflow_model
        # Force the runner's stdout stream to emulate the reported Windows code page.
        env["PYTHONIOENCODING"] = "cp1251"
        command = [
            sys.executable,
            str(self.bootstrap),
            str(SCRIPT_DIR),
            str(self.plan),
            "--workspace",
            str(self.workspace),
            "--pi-bin",
            str(self.fake_pi),
            "--timeout-seconds",
            "10",
            "--timeout-checkpoint-seconds",
            "2",
            "--live-log",
            str(live_log),
        ]
        if retries is not None:
            command.extend(["--retries", str(retries)])
        self.last_artifacts_dir = None
        if retain_artifacts:
            self.last_artifacts_dir = self.root / f"artifacts-{scenario}"
            command.extend(["--artifacts-dir", str(self.last_artifacts_dir)])
        if model is not None:
            command.extend(["--model", model])
        completed = subprocess.run(
            command,
            cwd=SCRIPT_DIR,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
        stdout = completed.stdout.decode("cp1251")
        stderr = completed.stderr.decode("cp1251")
        report = json.loads(stdout)
        calls = [json.loads(line) for line in call_log.read_text(encoding="utf-8").splitlines()]
        return completed, report, calls, stdout, stderr

    def assert_worker_command(self, calls, *, model: str | None) -> None:
        for call in calls:
            with self.subTest(step=call["step"], model=model):
                args = call["args"]
                self.assertIn("--mode", args)
                self.assertEqual(args[args.index("--mode") + 1], "json")
                self.assertIn("--no-session", args)
                self.assertIn("--no-skills", args)
                self.assertIn("--skill", args)
                self.assertEqual(args[args.index("--skill") + 1], call["skill"])
                expected_skill = {
                    "first": "unit-tester",
                    "dependent": "technical-writer",
                }[call["step"]]
                self.assertTrue(
                    call["skill"].replace("\\", "/").endswith(
                        f"/{expected_skill}/SKILL.md"
                    )
                )
                if model is None:
                    self.assertNotIn("--model", args)
                else:
                    self.assertIn("--model", args)
                    self.assertEqual(args[args.index("--model") + 1], model)

    def test_environment_model_is_ignored_and_worker_flags_remain_intact(self) -> None:
        for index, workflow_model in enumerate((None, "", "provider/env-must-be-ignored")):
            with self.subTest(workflow_model=workflow_model):
                completed, report, calls, _stdout, _stderr = self._run_cli(
                    f"env-{index}", workflow_model=workflow_model
                )

                self.assertEqual(completed.returncode, 0)
                self.assertEqual(report["status"], "completed")
                self.assertEqual(len(calls), 3)
                self.assert_worker_command(calls, model=None)

    def test_explicit_model_override_is_trimmed_and_takes_precedence(self) -> None:
        completed, report, calls, _stdout, _stderr = self._run_cli(
            "explicit-model",
            model="  provider/explicit  ",
            workflow_model="provider/env-must-be-ignored",
        )

        self.assertEqual(completed.returncode, 0)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(len(calls), 3)
        self.assert_worker_command(calls, model="provider/explicit")

    def test_length_continuation_runs_once_then_gates_dependent_and_roundtrips_unicode(
        self,
    ) -> None:
        completed, report, calls, stdout, _stderr = self._run_cli("success")

        self.assertEqual(completed.returncode, 0)
        self.assertEqual(report["status"], "completed")
        self.assertEqual([call["step"] for call in calls], ["first", "first", "dependent"])
        self.assertEqual([call["continuation"] for call in calls], [False, True, False])
        self.assertEqual(calls[0]["skill"], calls[1]["skill"])
        self.assertTrue(calls[0]["skill"].replace("\\", "/").endswith("unit-tester/SKILL.md"))
        self.assertIn("one allowed continuation", calls[1]["prompt"])
        self.assertIn("Summary: Продолжение ✓", calls[2]["prompt"])
        self.assertEqual(report["steps"][0]["attempts"], 2)
        self.assertEqual(report["steps"][0]["result_format_retries"], 0)
        self.assertEqual(report["steps"][0]["continuations"], 1)
        self.assertEqual(report["steps"][1]["status"], "completed")
        # The final JSON was emitted on a cp1251-configured stdout, yet preserves Unicode.
        self.assertTrue(stdout.isascii())
        self.assertEqual(report["steps"][0]["result"]["summary"], "Продолжение ✓")
        self.assertEqual(json.loads(stdout), report)

    def test_default_ordinary_retries_are_ten_and_zero_disables_them(self) -> None:
        default_run, default_report, default_calls, _stdout, _stderr = self._run_cli(
            "tool-use-retry-default", retries=None
        )

        self.assertEqual(default_run.returncode, 0)
        self.assertEqual(default_report["status"], "completed")
        self.assertEqual(
            [call["step"] for call in default_calls], ["first", "first", "dependent"]
        )
        self.assertEqual(default_report["steps"][0]["attempts"], 2)
        self.assertEqual(default_report["steps"][0]["ordinary_retries"], 1)
        self.assertEqual(default_report["steps"][0]["ordinary_retries_max"], 10)
        self.assertEqual(default_report["steps"][0]["attempts_max"], 32)
        self.assertEqual(default_report["steps"][0]["result_format_retries_max"], 10)
        self.assertEqual(default_report["steps"][0]["process_crash_retries_max"], 10)
        self.assertEqual(default_report["steps"][0]["continuations"], 0)
        self.assertEqual(default_report["steps"][1]["status"], "completed")

        disabled_run, disabled_report, disabled_calls, _stdout, _stderr = self._run_cli(
            "tool-use-retry-disabled", retries=0
        )

        self.assertEqual(disabled_run.returncode, 1)
        self.assertEqual(disabled_report["status"], "failed")
        self.assertEqual([call["step"] for call in disabled_calls], ["first"])
        self.assertEqual(disabled_report["steps"][0]["attempts"], 1)
        self.assertEqual(disabled_report["steps"][0]["ordinary_retries"], 0)
        self.assertEqual(disabled_report["steps"][0]["ordinary_retries_max"], 0)
        self.assertEqual(disabled_report["steps"][1]["status"], "not_run")

        retry_run, retry_report, retry_calls, _stdout, _stderr = self._run_cli(
            "tool-use-retry-explicit", retries=1
        )
        self.assertEqual(retry_run.returncode, 0)
        self.assertEqual(retry_report["steps"][0]["ordinary_retries_max"], 1)
        self.assertEqual(len(retry_calls), 3)

    def test_nonzero_process_exit_retries_automatically_and_unblocks_dependent(self) -> None:
        completed, report, calls, _stdout, _stderr = self._run_cli(
            "process-crash-recovered", retries=0
        )

        self.assertEqual(completed.returncode, 0)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(
            [call["step"] for call in calls], ["first", "first", "dependent"]
        )
        self.assertFalse(calls[0]["continuation"])
        self.assertFalse(calls[1]["continuation"])
        self.assertIn("This is a retry.", calls[1]["prompt"])
        first_step = report["steps"][0]
        self.assertEqual(first_step["status"], "completed")
        self.assertEqual(first_step["attempts"], 2)
        self.assertEqual(first_step["process_crash_retries"], 1)
        self.assertEqual(first_step["process_crash_retries_max"], 10)
        self.assertEqual(first_step["ordinary_retries"], 0)
        self.assertEqual(first_step["result"]["summary"], "Recovered after simulated process crash")
        self.assertEqual(report["process_crash_retries_max"], 10)
        self.assertEqual(report["steps"][1]["status"], "completed")
        live_log = (self.root / "live-process-crash-recovered.log").read_text(
            encoding="utf-8"
        )
        self.assertIn("automatic process-crash retry 1/10", live_log)
        self.assertTrue(
            any(f"code {code}" in live_log for code in EXPECTED_CRASH_CODES)
        )

    def test_process_crash_retry_exhaustion_fails_and_gates_dependent(self) -> None:
        completed, report, calls, _stdout, _stderr = self._run_cli(
            "process-crash-exhausted", retries=0
        )

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(report["status"], "failed")
        self.assertEqual([call["step"] for call in calls], ["first"] * 11)
        first_step = report["steps"][0]
        self.assertEqual(first_step["status"], "failed")
        self.assertEqual(first_step["attempts"], 11)
        self.assertEqual(first_step["attempts_max"], 22)
        self.assertEqual(first_step["process_crash_retries"], 10)
        self.assertEqual(first_step["process_crash_retries_max"], 10)
        self.assertEqual(first_step["ordinary_retries"], 0)
        self.assertTrue(
            any(
                f"Pi exited with code {code}" in first_step["error"]
                for code in EXPECTED_CRASH_CODES
            )
        )
        self.assertEqual(report["steps"][1]["status"], "not_run")
        live_log = (self.root / "live-process-crash-exhausted.log").read_text(
            encoding="utf-8"
        )
        self.assertIn("exhausted the automatic process-crash retry limit (10)", live_log)
        self.assertNotIn("attempt 12/", live_log)

    def test_multi_tool_worker_returns_final_result_in_one_attempt(self) -> None:
        completed, report, calls, _stdout, _stderr = self._run_cli("multi-tool-final")

        self.assertEqual(completed.returncode, 0)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(report["steps"][0]["attempts"], 1)
        self.assertEqual(
            [call["step"] for call in calls], ["first", "dependent"]
        )
        self.assertEqual(
            report["steps"][0]["result"]["summary"],
            "Completed after multiple tool calls",
        )
        self.assertEqual(
            report["steps"][0]["result"]["files_changed"], ["hello.txt"]
        )
        self.assertIn("Tool calls are intermediate steps", calls[0]["prompt"])
        self.assertIn(
            "Make exactly one tool call in each assistant response. "
            "Wait for its result before choosing the next action; never batch or parallelize tool calls.",
            calls[0]["prompt"],
        )

    def test_schema_invalid_continuation_is_capped_and_blocks_dependent(self) -> None:
        completed, report, calls, _stdout, _stderr = self._run_cli("invalid-continuation")

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(report["status"], "failed")
        self.assertEqual([call["step"] for call in calls], ["first", "first"])
        self.assertEqual([call["continuation"] for call in calls], [False, True])
        self.assertEqual(calls[0]["skill"], calls[1]["skill"])
        self.assertEqual(report["steps"][0]["attempts"], 2)
        self.assertEqual(report["steps"][0]["result_format_retries"], 0)
        self.assertEqual(report["steps"][1]["status"], "not_run")
        self.assertIn("invalid worker result", report["steps"][0]["error"])

    def test_schema_invalid_result_retries_full_step_and_unlocks_dependent(self) -> None:
        completed, report, calls, _stdout, _stderr = self._run_cli(
            "format-invalid-success", retries=0
        )

        self.assertEqual(completed.returncode, 0)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(
            [call["step"] for call in calls], ["first", "first", "dependent"]
        )
        self.assertEqual(calls[0]["skill"], calls[1]["skill"])
        self.assertEqual(
            [call["continuation"] for call in calls], [False, False, False]
        )
        self.assertEqual(
            [call["format_retry"] for call in calls], [False, True, False]
        )
        retry_prompt = calls[1]["prompt"]
        self.assertIn("automatic full-step result-format retry 1/10", retry_prompt)
        self.assertIn("Task: Return a completed worker result", retry_prompt)
        self.assertIn("A completed result is required", retry_prompt)
        self.assertIn("Previous result-format diagnostic", retry_prompt)
        self.assertIn(
            "missing: files_changed, risks; unexpected: api_documentation, auth, "
            "limitations, scaffold, task_crud",
            retry_prompt,
        )
        self.assertIn("must contain exactly these fields", retry_prompt)
        self.assertIn('"files_changed":["string"]', retry_prompt)
        self.assertEqual(report["steps"][0]["attempts"], 2)
        self.assertEqual(report["steps"][0]["result_format_retries"], 1)
        self.assertEqual(report["steps"][0]["result_format_retries_max"], 10)
        self.assertEqual(report["steps"][0]["ordinary_retries"], 0)
        self.assertEqual(report["steps"][1]["status"], "completed")
        self.assertIn(
            "Summary: Backend task completed after format retry",
            calls[2]["prompt"],
        )

    def test_schema_invalid_result_exhausts_ten_retries_and_gates_dependent(self) -> None:
        completed, report, calls, _stdout, _stderr = self._run_cli(
            "format-invalid-exhausted", retries=0
        )

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(report["status"], "failed")
        self.assertEqual([call["step"] for call in calls], ["first"] * 11)
        self.assertEqual(
            [call["format_retry"] for call in calls], [False, *([True] * 10)]
        )
        self.assertEqual(report["result_format_retries_max"], 10)
        self.assertEqual(report["steps"][0]["attempts"], 11)
        self.assertEqual(report["steps"][0]["attempts_max"], 22)
        self.assertEqual(report["steps"][0]["result_format_retries"], 10)
        self.assertEqual(report["steps"][0]["result_format_retries_max"], 10)
        self.assertIn("invalid worker result", report["steps"][0]["error"])
        self.assertEqual(report["steps"][1]["status"], "not_run")
        live_log = (self.root / "live-format-invalid-exhausted.log").read_text(
            encoding="utf-8"
        )
        self.assertIn("exhausted the result-format retry limit (10)", live_log)
        self.assertNotIn("attempt 12/", live_log)

    def test_tool_use_without_terminal_response_fails_closed_and_retains_stream_opt_in(
        self,
    ) -> None:
        completed, report, calls, _stdout, _stderr = self._run_cli(
            "tool-use-exit", retain_artifacts=True
        )

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(report["status"], "failed")
        self.assertEqual([call["step"] for call in calls], ["first"])
        self.assertFalse(calls[0]["continuation"])
        self.assertEqual(report["steps"][0]["status"], "failed")
        self.assertIn("stopReason=toolUse", report["steps"][0]["error"])
        self.assertEqual(report["steps"][0]["result_format_retries"], 0)
        self.assertEqual(report["steps"][1]["status"], "not_run")

        retained_stream = (
            self.last_artifacts_dir
            / "01-first"
            / "attempt-1"
            / "worker-events.jsonl"
        )
        self.assertTrue(retained_stream.is_file())
        events = [
            json.loads(line)
            for line in retained_stream.read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["type"], "message_end")
        self.assertEqual(events[0]["message"]["stopReason"], "toolUse")

    def test_failed_tool_use_stream_is_not_retained_without_artifacts_opt_in(self) -> None:
        completed, report, calls, _stdout, _stderr = self._run_cli("tool-use-exit")

        self.assertEqual(completed.returncode, 1)
        self.assertEqual(report["status"], "failed")
        self.assertEqual([call["step"] for call in calls], ["first"])
        self.assertEqual(report["steps"][1]["status"], "not_run")
        self.assertIsNone(self.last_artifacts_dir)
        self.assertEqual(list(self.root.rglob("worker-events.jsonl")), [])

    def test_successful_attempt_streams_are_removed_when_artifacts_are_retained(self) -> None:
        completed, report, _calls, _stdout, _stderr = self._run_cli(
            "success", retain_artifacts=True
        )

        self.assertEqual(completed.returncode, 0)
        self.assertEqual(report["status"], "completed")
        artifacts = self.last_artifacts_dir
        failed_attempt_stream = artifacts / "01-first" / "attempt-1" / "worker-events.jsonl"
        successful_continuation_stream = (
            artifacts / "01-first" / "attempt-1" / "continuation" / "worker-events.jsonl"
        )
        successful_dependent_stream = (
            artifacts / "02-dependent" / "attempt-1" / "worker-events.jsonl"
        )

        self.assertTrue(failed_attempt_stream.is_file())
        self.assertFalse(successful_continuation_stream.exists())
        self.assertFalse(successful_dependent_stream.exists())


if __name__ == "__main__":
    unittest.main()
