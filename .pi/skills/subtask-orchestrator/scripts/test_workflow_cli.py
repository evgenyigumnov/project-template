"""Deterministic end-to-end coverage for the workflow runner's CLI flow.

The test starts the runner's real ``main(argv)`` CLI entry point in a subprocess
and supplies a local fake Pi executable. No live Pi process, model, or GPU is
used. Because tests may themselves run as a workflow child, the tiny bootstrap
mocks only the runner's outer recursion guard; it does not change either
PI_WORKFLOW_CHILD or PI_WORKFLOW_DEPTH.
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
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
import subprocess
import signal
import sys
import time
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
    "node_pid": os.environ.get("FAKE_PI_NODE_PID"),
}
with log_path.open("a", encoding="utf-8") as log:
    log.write(json.dumps(call, ensure_ascii=True) + "\n")

scenario = os.environ.get("FAKE_PI_SCENARIO", "success")

def emit(event):
    print(json.dumps(event, ensure_ascii=True), flush=True)

def append_lifecycle_pids(*pids):
    pid_file = Path(os.environ["LIFECYCLE_PID_FILE"])
    with pid_file.open("a", encoding="ascii") as output:
        for pid in pids:
            output.write(f"{pid}\n")

def assistant_result(value, stop_reason="stop"):
    emit({
        "type": "message_end",
        "message": {"role": "assistant", "content": value, "stopReason": stop_reason},
    })

if scenario == "surviving-descendant":
    child_script = (
        "import time; from pathlib import Path; time.sleep(10); "
        "Path(" + repr(os.environ["LIFECYCLE_SURVIVAL_MARKER"]) + ").write_text('survived', encoding='utf-8')"
    )
    child = subprocess.Popen([sys.executable, "-u", "-c", child_script])
    append_lifecycle_pids(os.getpid(), child.pid)
    while True:
        time.sleep(0.1)
elif scenario == "normal-exit-descendant" and step_id == "first":
    child_script = (
        "import time; from pathlib import Path; time.sleep(10); "
        "Path(" + repr(os.environ["LIFECYCLE_SURVIVAL_MARKER"]) + ").write_text('survived', encoding='utf-8')"
    )
    child = subprocess.Popen([sys.executable, "-u", "-c", child_script])
    append_lifecycle_pids(os.getpid(), child.pid)
    assistant_result(json.dumps({
        "status": "completed",
        "summary": "Completed while a detached descendant was still running",
        "files_changed": [],
        "verification": [],
        "risks": [],
    }, ensure_ascii=True))
elif step_id == "first" and not continuation:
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
import os
from pathlib import Path

sys.path.insert(0, sys.argv.pop(1))
sys.dont_write_bytecode = True
import run_workflow

# The test process is already inside a bounded worker. Keep inherited workflow
# guard variables untouched while exercising the actual CLI main function.
release_cleanup = os.environ.get("TEST_WINDOWS_CLEANUP_RELEASE")
if release_cleanup:
    query_job_status = run_workflow._query_windows_job_status
    def gated_query_job_status(job_handle):
        if not Path(release_cleanup).exists():
            blocked_cleanup = os.environ.get("TEST_WINDOWS_CLEANUP_BLOCKED")
            if blocked_cleanup:
                Path(blocked_cleanup).touch()
            raise OSError("injected PID-list query failure")
        return query_job_status(job_handle)
    run_workflow._query_windows_job_status = gated_query_job_status

recovery_state = os.environ.get("TEST_WINDOWS_GUARD_RECOVERY_STATE")
recovery_pid = os.environ.get("TEST_WINDOWS_GUARD_RECOVERY_PID")
if recovery_state and recovery_pid:
    recorded_process_state = run_workflow._windows_recorded_process_state
    target_pid = int(recovery_pid)
    def injected_recorded_process_state(pid, creation_filetime):
        if pid != target_pid:
            return "absent"
        if recovery_state == "active":
            return recorded_process_state(pid, creation_filetime)
        if recovery_state == "unverifiable":
            raise run_workflow.WorkflowError("injected recorded PID query failure")
        raise RuntimeError(f"unknown recovery test state: {recovery_state}")
    run_workflow._windows_recorded_process_state = injected_recorded_process_state

with mock.patch.object(run_workflow, "check_recursion_guard", return_value=None):
    raise SystemExit(run_workflow.main())
'''


class WorkflowCliEndToEndTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory(prefix="workflow-cli-e2e-")
        self.root = Path(self.temporary_directory.name)
        self.workspace = self.root / "workspace ' & guard"
        self.workspace.mkdir()
        self.local_app_data = self.root / "local-app-data"
        self.local_app_data.mkdir()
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

    def _create_fake_pi(self, directory: Path | None = None) -> Path:
        fake_pi_directory = directory or self.root
        fake_pi_directory.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            if shutil.which("node.exe") is None and shutil.which("node") is None:
                self.skipTest("Windows npm launcher integration requires node.exe on PATH")
        package_root = (
            fake_pi_directory / "node_modules" / "@earendil-works" / "pi-coding-agent"
            if os.name == "nt"
            else fake_pi_directory
        )
        helper = package_root / "fake_pi.py"
        helper.parent.mkdir(parents=True, exist_ok=True)
        helper.write_text(FAKE_PI_SOURCE, encoding="utf-8")
        if os.name == "nt":
            executable = fake_pi_directory / "pi.cmd"
            entrypoint = package_root / "dist" / "index.js"
            entrypoint.parent.mkdir(parents=True, exist_ok=True)
            entrypoint.write_text(
                "const { spawn } = require('node:child_process');\n"
                "const fs = require('node:fs');\n"
                "const path = require('node:path');\n"
                "if (process.env.LIFECYCLE_PID_FILE) {\n"
                "  fs.appendFileSync(process.env.LIFECYCLE_PID_FILE, `${process.pid}\\n`, 'ascii');\n"
                "}\n"
                "const childEnv = { ...process.env, FAKE_PI_NODE_PID: String(process.pid) };\n"
                "const child = spawn(process.env.FAKE_PI_PYTHON, [\n"
                "  path.resolve(__dirname, '..', 'fake_pi.py'), ...process.argv.slice(2)\n"
                "], { stdio: 'inherit', env: childEnv, windowsHide: true });\n"
                "child.on('error', error => { console.error(error); process.exit(1); });\n"
                "child.on('exit', (code, signal) => process.exit(signal ? 1 : (code ?? 1)));\n",
                encoding="utf-8",
            )
            (package_root / "package.json").write_text(
                json.dumps(
                    {
                        "name": "@earendil-works/pi-coding-agent",
                        "bin": {"pi": "dist/index.js"},
                    }
                ),
                encoding="utf-8",
            )
            executable.write_text(
                "@ECHO off\r\n"
                "GOTO start\r\n"
                ":find_dp0\r\n"
                "SET dp0=%~dp0\r\n"
                "EXIT /b\r\n"
                ":start\r\n"
                "CALL :find_dp0\r\n"
                '"%dp0%\\node_modules\\@earendil-works\\pi-coding-agent\\dist\\index.js" %*\r\n',
                encoding="utf-8",
            )
        else:
            executable = fake_pi_directory / "fake_pi"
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
        fake_pi_path: Path | None = None,
        timeout_seconds: int = 10,
        timeout_checkpoint_seconds: int = 2,
        env_overrides: dict[str, str] | None = None,
    ):
        call_log = self.root / f"calls-{scenario}.jsonl"
        live_log = self.root / f"live-{scenario}.log"
        env = os.environ.copy()
        env["FAKE_PI_CALL_LOG"] = str(call_log)
        env["FAKE_PI_SCENARIO"] = scenario
        env["FAKE_PI_PYTHON"] = sys.executable
        env["LOCALAPPDATA"] = str(self.local_app_data)
        env.pop("PI_WORKFLOW_MODEL", None)
        if workflow_model is not None:
            env["PI_WORKFLOW_MODEL"] = workflow_model
        if env_overrides:
            env.update(env_overrides)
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
            str(fake_pi_path or self.fake_pi),
            "--timeout-seconds",
            str(timeout_seconds),
            "--timeout-checkpoint-seconds",
            str(timeout_checkpoint_seconds),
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
            command.append(f"--model={model}")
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
        try:
            report = json.loads(stdout)
        except json.JSONDecodeError:
            report = None
        calls = (
            [json.loads(line) for line in call_log.read_text(encoding="utf-8").splitlines()]
            if call_log.exists()
            else []
        )
        return completed, report, calls, stdout, stderr

    def _worker_guard_path(self) -> Path:
        workspace_identity = os.path.normcase(os.path.realpath(str(self.workspace)))
        digest = hashlib.sha256(workspace_identity.encode("utf-8")).hexdigest()
        return self.local_app_data / "PiWorkflow" / "worker-guards" / f"{digest}.json"

    def _seed_worker_guard(
        self,
        *,
        runner_identity: dict[str, int] | None = None,
        workers: list[dict[str, int]] | None = None,
    ) -> Path:
        path = self._worker_guard_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "schema_version": 1,
            "workspace": os.path.normcase(os.path.realpath(str(self.workspace))),
            "runner": runner_identity
            or {"pid": 4_000_000_000, "creation_filetime": 1},
            "workers": workers or [],
            "created_time_ns": time.time_ns(),
            "token": "a" * 32,
        }
        path.write_text(json.dumps(record), encoding="utf-8")
        return path

    def _run_guard_recovery(
        self,
        *,
        confirm: bool = True,
        recovery_state: str | None = None,
        recovery_pid: int | None = None,
    ):
        call_log = self.root / "calls-guard-recovery.jsonl"
        env = os.environ.copy()
        env["LOCALAPPDATA"] = str(self.local_app_data)
        env["FAKE_PI_CALL_LOG"] = str(call_log)
        env["PYTHONIOENCODING"] = "cp1251"
        env.pop("TEST_WINDOWS_GUARD_RECOVERY_STATE", None)
        env.pop("TEST_WINDOWS_GUARD_RECOVERY_PID", None)
        if recovery_state is not None:
            env["TEST_WINDOWS_GUARD_RECOVERY_STATE"] = recovery_state
        if recovery_pid is not None:
            env["TEST_WINDOWS_GUARD_RECOVERY_PID"] = str(recovery_pid)
        command = [
            sys.executable,
            str(self.bootstrap),
            str(SCRIPT_DIR),
            "--workspace",
            str(self.workspace),
            "--recover-worker-guard",
        ]
        if confirm:
            command.append("--confirm-no-old-workers")
        completed = subprocess.run(
            command,
            cwd=SCRIPT_DIR,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=20,
            check=False,
        )
        stdout = completed.stdout.decode("cp1251")
        stderr = completed.stderr.decode("cp1251")
        calls = (
            [json.loads(line) for line in call_log.read_text(encoding="utf-8").splitlines()]
            if call_log.exists()
            else []
        )
        return completed, stdout, stderr, calls

    @staticmethod
    def _windows_process_identity(process: subprocess.Popen[bytes]) -> dict[str, int]:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetProcessTimes.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(wintypes.FILETIME),
            ctypes.POINTER(wintypes.FILETIME),
            ctypes.POINTER(wintypes.FILETIME),
            ctypes.POINTER(wintypes.FILETIME),
        ]
        kernel32.GetProcessTimes.restype = wintypes.BOOL
        creation = wintypes.FILETIME()
        exit_time = wintypes.FILETIME()
        kernel_time = wintypes.FILETIME()
        user_time = wintypes.FILETIME()
        if not kernel32.GetProcessTimes(
            wintypes.HANDLE(int(process._handle)),
            ctypes.byref(creation),
            ctypes.byref(exit_time),
            ctypes.byref(kernel_time),
            ctypes.byref(user_time),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        return {
            "pid": int(process.pid),
            "creation_filetime": (int(creation.dwHighDateTime) << 32)
            | int(creation.dwLowDateTime),
        }

    @staticmethod
    def _windows_pid_is_running(pid: int) -> bool:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if not handle:
            error = ctypes.get_last_error()
            if error == 87:  # ERROR_INVALID_PARAMETER means the PID no longer exists.
                return False
            raise ctypes.WinError(error)
        try:
            state = kernel32.WaitForSingleObject(handle, 0)
            if state == 258:  # WAIT_TIMEOUT means the process is still running.
                return True
            if state == 0:  # WAIT_OBJECT_0 means the process has exited.
                return False
            raise ctypes.WinError(ctypes.get_last_error())
        finally:
            kernel32.CloseHandle(handle)

    @staticmethod
    def _terminate_windows_pid(pid: int) -> None:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        kernel32.TerminateProcess.restype = wintypes.BOOL
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        handle = kernel32.OpenProcess(0x00100001, False, pid)  # SYNCHRONIZE | PROCESS_TERMINATE
        if not handle:
            return
        try:
            kernel32.TerminateProcess(handle, 1)
            kernel32.WaitForSingleObject(handle, 5_000)
        finally:
            kernel32.CloseHandle(handle)

    def _wait_for_windows_pid_exit(self, pid: int, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self._windows_pid_is_running(pid):
                return
            time.sleep(0.05)
        self.fail(f"worker process {pid} survived after its runner was terminated")

    def _wait_for_pid_file(
        self,
        pid_file: Path,
        expected_count: int,
        *,
        process: subprocess.Popen[bytes] | None = None,
        timeout: float = 10.0,
    ) -> list[int]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if pid_file.exists():
                try:
                    pids = [
                        int(line)
                        for line in pid_file.read_text(encoding="ascii").splitlines()
                    ]
                except (OSError, ValueError):
                    pids = []
                if len(pids) >= expected_count:
                    return pids
            if process is not None and process.poll() is not None:
                break
            time.sleep(0.05)
        self.fail(f"fake worker did not publish {expected_count} process IDs")
        return []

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

    @unittest.skipUnless(os.name == "nt", "Windows npm launcher resolution is required")
    def test_windows_npm_launcher_forwards_complex_model_argv_exactly(self) -> None:
        fake_pi_path = self._create_fake_pi(self.root / "fake Pi Ω tools")
        model = '-provider/model with "quotes" & %COMSPEC% Ω\\'

        completed, report, calls, _stdout, stderr = self._run_cli(
            "complex-direct-node-args",
            model=model,
            fake_pi_path=fake_pi_path,
        )

        self.assertEqual(completed.returncode, 0, msg=stderr)
        self.assertEqual(report["status"], "completed")
        self.assertEqual(len(calls), 3)
        for call in calls:
            args = call["args"]
            self.assertEqual(args[args.index("--model") + 1], model)
            self.assertTrue(call["node_pid"].isdigit())

    @unittest.skipUnless(os.name == "nt", "Windows npm launcher validation is required")
    def test_windows_unsupported_or_mismatched_npm_shims_fail_before_launch(self) -> None:
        unsupported = self.root / "unsupported-shim"
        self._create_fake_pi(unsupported)
        unsupported_shim = unsupported / "fake_pi.cmd"
        unsupported_shim.write_text("@ECHO off\r\n", encoding="utf-8")

        mismatch_shim = self._create_fake_pi(self.root / "mismatched-shim")
        mismatch_shim.write_text(
            mismatch_shim.read_text(encoding="utf-8").replace(
                "dist\\index.js", "dist\\other.js"
            ),
            encoding="utf-8",
        )

        wrong_package = self._create_fake_pi(self.root / "wrong-package")
        wrong_package_file = (
            wrong_package.parent
            / "node_modules"
            / "@earendil-works"
            / "pi-coding-agent"
            / "package.json"
        )
        package_data = json.loads(wrong_package_file.read_text(encoding="utf-8"))
        package_data["name"] = "untrusted-package"
        wrong_package_file.write_text(json.dumps(package_data), encoding="utf-8")

        escaping_bin = self._create_fake_pi(self.root / "escaping-bin")
        escaping_package_file = (
            escaping_bin.parent
            / "node_modules"
            / "@earendil-works"
            / "pi-coding-agent"
            / "package.json"
        )
        package_data = json.loads(escaping_package_file.read_text(encoding="utf-8"))
        package_data["bin"]["pi"] = "../../outside.js"
        escaping_package_file.write_text(json.dumps(package_data), encoding="utf-8")

        cases = (
            ("unsupported", unsupported_shim, "unsupported Windows batch"),
            ("mismatch", mismatch_shim, "does not reference"),
            ("wrong-package", wrong_package, "expected npm package"),
            ("escaping-bin", escaping_bin, "must stay inside"),
        )
        for name, shim, expected_error in cases:
            with self.subTest(name=name):
                completed, report, calls, _stdout, stderr = self._run_cli(
                    f"reject-npm-{name}", fake_pi_path=shim
                )
                self.assertEqual(completed.returncode, 2, msg=stderr)
                self.assertIsNone(report)
                self.assertEqual(calls, [])
                self.assertIn(expected_error, stderr)

    @unittest.skipUnless(os.name == "nt", "Windows Job Objects are required")
    def test_abrupt_runner_exit_terminates_worker_tree_before_later_run(self) -> None:
        pid_file = self.root / "worker-pids.txt"
        survival_marker = self.root / "worker-survived.txt"
        call_log = self.root / "calls-abrupt-exit.jsonl"
        live_log = self.root / "live-abrupt-exit.log"
        stdout_log = self.root / "runner-abrupt-exit.stdout"
        stderr_log = self.root / "runner-abrupt-exit.stderr"
        env = os.environ.copy()
        env["FAKE_PI_CALL_LOG"] = str(call_log)
        env["FAKE_PI_SCENARIO"] = "surviving-descendant"
        env["FAKE_PI_PYTHON"] = sys.executable
        env["LOCALAPPDATA"] = str(self.local_app_data)
        env["LIFECYCLE_PID_FILE"] = str(pid_file)
        env["LIFECYCLE_SURVIVAL_MARKER"] = str(survival_marker)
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
            "30",
            "--timeout-checkpoint-seconds",
            "20",
            "--retries",
            "0",
            "--live-log",
            str(live_log),
        ]
        process: subprocess.Popen[bytes] | None = None
        worker_pids: list[int] = []
        try:
            with stdout_log.open("wb") as stdout_file, stderr_log.open("wb") as stderr_file:
                process = subprocess.Popen(
                    command,
                    cwd=SCRIPT_DIR,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_file,
                    stderr=stderr_file,
                )

            worker_pids = self._wait_for_pid_file(
                pid_file, 3, process=process, timeout=10
            )
            guard_path = self._worker_guard_path()
            self.assertTrue(guard_path.exists(), "the runner did not persist its worker guard")
            guard_record = json.loads(guard_path.read_text(encoding="utf-8"))
            self.assertEqual(guard_record["runner"]["pid"], process.pid)
            self.assertEqual(
                [worker["pid"] for worker in guard_record["workers"]], [worker_pids[0]]
            )
            self.assertEqual(
                len(worker_pids),
                3,
                "expected direct Node launcher, fake Pi, and one descendant PID",
            )
            self.assertTrue(all(self._windows_pid_is_running(pid) for pid in worker_pids))

            # Terminate only the runner, as an outer session manager may do.
            # The Job Object must terminate Node, fake Pi, and its child.
            process.kill()
            process.wait(timeout=10)

            # The persistent marker, rather than the dead runner's file lock,
            # must gate an immediate same-workspace retry.
            blocked, blocked_report, blocked_calls, _blocked_stdout, blocked_stderr = self._run_cli(
                "success-immediately-after-abrupt-exit"
            )
            self.assertEqual(blocked.returncode, 2, msg=blocked_stderr)
            self.assertIsNone(blocked_report)
            self.assertEqual(blocked_calls, [])
            self.assertIn("previous Windows workflow ended without confirming worker cleanup", blocked_stderr)
            expected_workspace_literal = "'" + str(self.workspace).replace("'", "''") + "'"
            self.assertIn("PowerShell command: & ", blocked_stderr)
            self.assertIn(expected_workspace_literal, blocked_stderr)
            self.assertTrue(guard_path.exists(), "the abrupt-exit guard was removed automatically")

            for pid in worker_pids:
                self._wait_for_windows_pid_exit(pid)
            self.assertFalse(survival_marker.exists(), "the fake descendant ran after runner exit")
            self.assertTrue(guard_path.exists(), "the guard cleared before explicit recovery")

            recovered, recovery_stdout, recovery_stderr, recovery_calls = self._run_guard_recovery()
            self.assertEqual(recovered.returncode, 0, msg=recovery_stderr)
            self.assertIn("Cleared stale Windows worker guard", recovery_stdout)
            self.assertEqual(recovery_calls, [])
            self.assertFalse(guard_path.exists())

            # Explicit recovery is allowed only after every PID recorded by
            # the fixture and the descendant survival check are clear.
            completed, report, _calls, _stdout, _stderr = self._run_cli(
                "success-after-guard-recovery"
            )
            self.assertEqual(completed.returncode, 0)
            self.assertEqual(report["status"], "completed")
            self.assertFalse(any(self._windows_pid_is_running(pid) for pid in worker_pids))
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=10)
            if not worker_pids and pid_file.exists():
                worker_pids = [
                    int(line)
                    for line in pid_file.read_text(encoding="ascii").splitlines()
                ]
            for pid in reversed(worker_pids):
                self._terminate_windows_pid(pid)

    @unittest.skipUnless(os.name == "nt", "Windows worker Job Objects are required")
    def test_hard_timeout_terminates_worker_tree_before_later_run(self) -> None:
        pid_file = self.root / "worker-pids-timeout.txt"
        survival_marker = self.root / "worker-survived-timeout.txt"
        overrides = {
            "LIFECYCLE_PID_FILE": str(pid_file),
            "LIFECYCLE_SURVIVAL_MARKER": str(survival_marker),
        }
        worker_pids: list[int] = []
        try:
            completed, report, _calls, _stdout, stderr = self._run_cli(
                "surviving-descendant",
                retries=0,
                timeout_seconds=2,
                timeout_checkpoint_seconds=1,
                env_overrides=overrides,
            )
            if pid_file.exists():
                worker_pids = [
                    int(line) for line in pid_file.read_text(encoding="ascii").splitlines()
                ]
            self.assertGreaterEqual(len(worker_pids), 3)
            self.assertEqual(completed.returncode, 1, msg=stderr)
            self.assertEqual(report["steps"][0]["status"], "failed")
            for pid in worker_pids:
                self._wait_for_windows_pid_exit(pid)
            self.assertFalse(survival_marker.exists())

            later, later_report, _later_calls, _later_stdout, later_stderr = self._run_cli(
                "success-after-timeout"
            )
            self.assertEqual(later.returncode, 0, msg=later_stderr)
            self.assertEqual(later_report["status"], "completed")
            self.assertFalse(any(self._windows_pid_is_running(pid) for pid in worker_pids))
        finally:
            if not worker_pids and pid_file.exists():
                worker_pids = [
                    int(line) for line in pid_file.read_text(encoding="ascii").splitlines()
                ]
            for pid in reversed(worker_pids):
                self._terminate_windows_pid(pid)

    @unittest.skipUnless(os.name == "nt", "Windows worker Job Objects are required")
    def test_normal_worker_exit_terminates_detached_child_before_later_run(self) -> None:
        pid_file = self.root / "worker-pids-normal-exit.txt"
        survival_marker = self.root / "worker-survived-normal-exit.txt"
        overrides = {
            "LIFECYCLE_PID_FILE": str(pid_file),
            "LIFECYCLE_SURVIVAL_MARKER": str(survival_marker),
        }
        worker_pids: list[int] = []
        try:
            completed, report, _calls, _stdout, stderr = self._run_cli(
                "normal-exit-descendant",
                retries=0,
                env_overrides=overrides,
            )
            if pid_file.exists():
                worker_pids = [
                    int(line) for line in pid_file.read_text(encoding="ascii").splitlines()
                ]
            self.assertEqual(completed.returncode, 0, msg=stderr)
            self.assertEqual(report["status"], "completed")
            self.assertFalse(
                self._worker_guard_path().exists(),
                "normal confirmed cleanup left a stale Windows worker guard",
            )
            self.assertGreaterEqual(len(worker_pids), 4)
            for pid in worker_pids:
                self._wait_for_windows_pid_exit(pid)
            self.assertFalse(survival_marker.exists())

            later, later_report, _later_calls, _later_stdout, later_stderr = self._run_cli(
                "success-after-normal-exit"
            )
            self.assertEqual(later.returncode, 0, msg=later_stderr)
            self.assertEqual(later_report["status"], "completed")
            self.assertFalse(any(self._windows_pid_is_running(pid) for pid in worker_pids))
        finally:
            if not worker_pids and pid_file.exists():
                worker_pids = [
                    int(line) for line in pid_file.read_text(encoding="ascii").splitlines()
                ]
            for pid in reversed(worker_pids):
                self._terminate_windows_pid(pid)

    @unittest.skipUnless(os.name == "nt", "Windows worker guard recovery is required")
    def test_guard_recovery_refuses_active_worker_then_succeeds_after_exit_and_confirmation(self) -> None:
        previous_runner = subprocess.Popen(
            [sys.executable, "-c", "pass"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        runner_identity = self._windows_process_identity(previous_runner)
        previous_runner.wait(timeout=10)
        active_worker = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        worker_identity = self._windows_process_identity(active_worker)
        guard_path = self._seed_worker_guard(
            runner_identity=runner_identity,
            workers=[worker_identity],
        )
        try:
            missing_confirmation, _stdout, missing_stderr, missing_calls = (
                self._run_guard_recovery(confirm=False)
            )
            self.assertEqual(missing_confirmation.returncode, 2, msg=missing_stderr)
            self.assertIn("requires --confirm-no-old-workers", missing_stderr)
            self.assertEqual(missing_calls, [])
            self.assertTrue(guard_path.exists())

            blocked, _stdout, blocked_stderr, blocked_calls = self._run_guard_recovery()
            self.assertEqual(blocked.returncode, 2, msg=blocked_stderr)
            self.assertIn(f"PID {active_worker.pid} from the previous workflow is still active", blocked_stderr)
            self.assertEqual(blocked_calls, [])
            self.assertTrue(guard_path.exists(), "active recorded PID must keep the guard")
        finally:
            if active_worker.poll() is None:
                active_worker.terminate()
            active_worker.wait(timeout=10)

        recovered, recovery_stdout, recovery_stderr, recovery_calls = self._run_guard_recovery()
        self.assertEqual(recovered.returncode, 0, msg=recovery_stderr)
        self.assertIn("Cleared stale Windows worker guard", recovery_stdout)
        self.assertEqual(recovery_calls, [])
        self.assertFalse(guard_path.exists())

        # Query failures and malformed JSON are ambiguous; recovery must leave
        # either marker in place instead of allowing a later worker to start.
        target_pid = 4_000_000_001
        guard_path = self._seed_worker_guard(
            workers=[{"pid": target_pid, "creation_filetime": 1}]
        )
        blocked, _stdout, blocked_stderr, blocked_calls = self._run_guard_recovery(
            recovery_state="unverifiable",
            recovery_pid=target_pid,
        )
        self.assertEqual(blocked.returncode, 2, msg=blocked_stderr)
        self.assertIn("injected recorded PID query failure", blocked_stderr)
        self.assertEqual(blocked_calls, [])
        self.assertTrue(guard_path.exists(), "unverifiable identity must keep the guard")

        guard_path.write_text("{ malformed json", encoding="utf-8")
        malformed, _stdout, malformed_stderr, malformed_calls = self._run_guard_recovery()
        self.assertEqual(malformed.returncode, 2, msg=malformed_stderr)
        self.assertIn("cannot safely read stale Windows worker guard", malformed_stderr)
        self.assertEqual(malformed_calls, [])
        self.assertTrue(guard_path.exists(), "malformed marker must remain fail-closed")

    @unittest.skipUnless(os.name == "nt", "Windows workspace locks and Job Objects are required")
    def test_unconfirmed_cleanup_holds_workspace_lock_and_blocks_next_worker(self) -> None:
        pid_file = self.root / "worker-pids-blocked-cleanup.txt"
        survival_marker = self.root / "worker-survived-blocked-cleanup.txt"
        cleanup_release = self.root / "release-cleanup-query.txt"
        cleanup_blocked = self.root / "cleanup-query-blocked.txt"
        call_log = self.root / "calls-blocked-cleanup.jsonl"
        stdout_log = self.root / "runner-blocked-cleanup.stdout"
        stderr_log = self.root / "runner-blocked-cleanup.stderr"
        env = os.environ.copy()
        env["FAKE_PI_CALL_LOG"] = str(call_log)
        env["FAKE_PI_SCENARIO"] = "normal-exit-descendant"
        env["FAKE_PI_PYTHON"] = sys.executable
        env["LIFECYCLE_PID_FILE"] = str(pid_file)
        env["LIFECYCLE_SURVIVAL_MARKER"] = str(survival_marker)
        env["TEST_WINDOWS_CLEANUP_RELEASE"] = str(cleanup_release)
        env["TEST_WINDOWS_CLEANUP_BLOCKED"] = str(cleanup_blocked)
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
            "--retries",
            "0",
        ]
        process: subprocess.Popen[bytes] | None = None
        worker_pids: list[int] = []
        try:
            with stdout_log.open("wb") as stdout_file, stderr_log.open("wb") as stderr_file:
                process = subprocess.Popen(
                    command,
                    cwd=SCRIPT_DIR,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_file,
                    stderr=stderr_file,
                )

            worker_pids = self._wait_for_pid_file(pid_file, 3, process=process)
            deadline = time.monotonic() + 10
            while not cleanup_blocked.exists() and time.monotonic() < deadline:
                if process.poll() is not None:
                    self.fail(
                        "runner exited before the injected cleanup query failure; "
                        + stderr_log.read_text(encoding="utf-8", errors="replace")
                    )
                time.sleep(0.05)
            self.assertTrue(cleanup_blocked.exists(), "cleanup did not reach the injected query failure")
            self.assertIsNone(process.poll(), "runner returned while process cleanup was unconfirmed")
            calls_before_release = [
                json.loads(line) for line in call_log.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual([call["step"] for call in calls_before_release], ["first"])

            blocked, blocked_report, blocked_calls, _blocked_stdout, blocked_stderr = self._run_cli(
                "second-run-during-unconfirmed-cleanup"
            )
            self.assertEqual(blocked.returncode, 2, msg=blocked_stderr)
            self.assertIsNone(blocked_report)
            self.assertEqual(blocked_calls, [])
            self.assertIn("another sequential Pi workflow is already running", blocked_stderr)

            cleanup_release.touch()
            runner_exit = process.wait(timeout=10)
            self.assertEqual(runner_exit, 0, msg=stderr_log.read_text(encoding="utf-8", errors="replace"))
            report = json.loads(stdout_log.read_bytes().decode("cp1251"))
            self.assertEqual(report["status"], "completed")
            calls_after_release = [
                json.loads(line) for line in call_log.read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual([call["step"] for call in calls_after_release], ["first", "dependent"])
            self.assertFalse(survival_marker.exists())
            worker_pids = [
                int(line) for line in pid_file.read_text(encoding="ascii").splitlines()
            ]
            for pid in worker_pids:
                self._wait_for_windows_pid_exit(pid)

            later, later_report, _later_calls, _later_stdout, later_stderr = self._run_cli(
                "success-after-blocked-cleanup"
            )
            self.assertEqual(later.returncode, 0, msg=later_stderr)
            self.assertEqual(later_report["status"], "completed")
        finally:
            cleanup_release.touch()
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=10)
            if not worker_pids and pid_file.exists():
                worker_pids = [
                    int(line) for line in pid_file.read_text(encoding="ascii").splitlines()
                ]
            for pid in reversed(worker_pids):
                self._terminate_windows_pid(pid)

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
