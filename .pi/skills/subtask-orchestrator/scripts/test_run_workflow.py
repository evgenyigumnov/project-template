"""Unit coverage for the sequential workflow runner's failure boundaries."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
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


class WindowsWorkerContainmentTests(unittest.TestCase):
    def test_job_assignment_failure_fails_closed_before_worker_launch(self) -> None:
        import ctypes

        kernel32 = mock.Mock()
        kernel32.CreateJobObjectW.return_value = 123
        kernel32.SetInformationJobObject.return_value = True
        kernel32.AssignProcessToJobObject.return_value = False
        kernel32.CloseHandle.return_value = True

        with (
            mock.patch.object(runner.os, "name", "nt"),
            mock.patch.object(runner, "_WINDOWS_WORKER_JOB_HANDLE", None),
            mock.patch.object(ctypes, "WinDLL", return_value=kernel32, create=True),
            mock.patch.object(ctypes, "get_last_error", return_value=5, create=True),
            mock.patch.object(
                ctypes,
                "WinError",
                side_effect=lambda code: OSError(f"Windows error {code}"),
                create=True,
            ),
        ):
            with self.assertRaisesRegex(runner.WorkflowError, "Pi workers were not started"):
                runner.ensure_windows_worker_containment()

        kernel32.CloseHandle.assert_called_once_with(123)

        with tempfile.TemporaryDirectory() as temporary:
            with runner.LiveProgressLog(Path(temporary) / "progress.log") as live_log:
                with (
                    mock.patch.object(
                        runner,
                        "ensure_windows_worker_containment",
                        side_effect=runner.WorkflowError("containment setup failed"),
                    ),
                    mock.patch.object(runner.subprocess, "Popen") as popen,
                ):
                    with self.assertRaisesRegex(
                        runner.WorkflowError, "containment setup failed"
                    ):
                        runner.run_process(
                            ["fake-pi"],
                            "test prompt",
                            cwd=Path(temporary),
                            env=os.environ.copy(),
                            timeout_seconds=3,
                            timeout_checkpoint_seconds=1,
                            step_label="containment-failure",
                            attempt=1,
                            live_log=live_log,
                        )
                    popen.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows Job Object admission limits are required")
    def test_concurrent_process_join_and_freeze_cannot_escape_cleanup_snapshot(self) -> None:
        import ctypes
        from ctypes import wintypes
        import threading

        job_handle = runner._create_windows_kill_on_close_job()
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        first_worker: subprocess.Popen[bytes] | None = None
        in_flight_worker: subprocess.Popen[bytes] | None = None
        try:
            first_worker = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=0,
            )
            self.assertTrue(
                kernel32.AssignProcessToJobObject(
                    wintypes.HANDLE(job_handle), wintypes.HANDLE(int(first_worker._handle))
                ),
                msg=str(ctypes.WinError(ctypes.get_last_error())),
            )

            # This suspended candidate models a process creation already in
            # flight when cleanup freezes the job's admission limit. Race the
            # actual association against the update; either it joins before the
            # freeze and must appear in the cleanup snapshot, or the OS rejects it.
            in_flight_worker = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=0x00000004,  # CREATE_SUSPENDED
            )
            barrier = threading.Barrier(3)
            association: dict[str, int | bool] = {}
            freeze_failure: list[BaseException] = []

            def join_candidate() -> None:
                barrier.wait(timeout=5)
                joined = kernel32.AssignProcessToJobObject(
                    wintypes.HANDLE(job_handle),
                    wintypes.HANDLE(int(in_flight_worker._handle)),
                )
                association["joined"] = bool(joined)
                association["error"] = 0 if joined else ctypes.get_last_error()

            def freeze_admission() -> None:
                barrier.wait(timeout=5)
                try:
                    runner._set_windows_job_active_process_limit(job_handle, 0)
                except BaseException as exc:
                    freeze_failure.append(exc)

            joiner = threading.Thread(target=join_candidate, daemon=True)
            freezer = threading.Thread(target=freeze_admission, daemon=True)
            joiner.start()
            freezer.start()
            barrier.wait(timeout=5)
            joiner.join(timeout=5)
            freezer.join(timeout=5)
            self.assertFalse(joiner.is_alive(), "process association race did not finish")
            self.assertFalse(freezer.is_alive(), "worker-job freeze did not finish")
            self.assertEqual(freeze_failure, [])

            pids, active_count = runner._query_windows_job_status(job_handle)
            if association["joined"]:
                self.assertIn(in_flight_worker.pid, pids)
                self.assertEqual(active_count, 2)
            else:
                self.assertEqual(association["error"], 1816)  # ERROR_NOT_ENOUGH_QUOTA
                self.assertNotIn(in_flight_worker.pid, pids)
                self.assertEqual(active_count, 1)

            first_worker._windows_worker_job_handle = job_handle
            self.assertTrue(
                runner._terminate_and_close_windows_worker_job(first_worker, timeout_ms=1_000)
            )
            self.assertIsNotNone(first_worker.poll())
            if association["joined"]:
                self.assertIsNotNone(in_flight_worker.poll())
        finally:
            if first_worker is not None and hasattr(
                first_worker, "_windows_worker_job_handle"
            ):
                kernel32.CloseHandle(wintypes.HANDLE(job_handle))
            for child in (in_flight_worker, first_worker):
                if child is not None:
                    if child.poll() is None:
                        child.kill()
                    child.wait(timeout=5)

    def test_cleanup_captures_new_job_pid_and_waits_on_verified_handles(self) -> None:
        import ctypes

        process = mock.Mock()
        process.returncode = 0
        process.pid = 500
        process._handle = 1500
        process._windows_worker_job_handle = 900
        process.wait.return_value = 0
        events: list[tuple[str, object]] = []
        terminated_handles: set[int] = set()
        handles = {101: 1101, 202: 1202}
        kernel32 = mock.Mock()
        kernel32.CloseHandle.return_value = True

        def query_status(_job_handle):
            if len(terminated_handles) == 3:
                value = ((), 0)
            elif not events:
                value = ((500, 101), 2)
            else:
                # A child joins between the initial and stable snapshots.
                value = ((500, 101, 202), 3)
            events.append(("snapshot", value[0]))
            return value

        def check_membership(handle, _job_handle):
            events.append(("membership", handle))
            return True

        def wait_member(handle, timeout_ms):
            events.append(("wait", handle))
            if timeout_ms == 0 or handle not in terminated_handles:
                return 258
            return 0

        def terminate_member(handle):
            events.append(("terminate", handle))
            terminated_handles.add(handle)

        with (
            mock.patch.object(ctypes, "WinDLL", return_value=kernel32, create=True),
            mock.patch.object(runner, "_set_windows_job_active_process_limit") as freeze,
            mock.patch.object(
                runner, "_query_windows_job_status", side_effect=query_status
            ),
            mock.patch.object(
                runner,
                "_open_windows_job_member_process",
                side_effect=lambda pid: handles[pid],
            ),
            mock.patch.object(
                runner, "_is_windows_process_in_job", side_effect=check_membership
            ),
            mock.patch.object(
                runner, "_terminate_windows_job_member", side_effect=terminate_member
            ),
            mock.patch.object(runner, "_wait_windows_job_member", side_effect=wait_member),
            mock.patch.object(
                runner, "_close_windows_job_member_handle", side_effect=lambda *args: None
            ),
            mock.patch.object(runner.time, "sleep", return_value=None),
        ):
            self.assertTrue(runner._terminate_and_close_windows_worker_job(process))

        freeze.assert_called_once_with(900, 0)
        self.assertNotIn("_windows_worker_job_handle", process.__dict__)
        self.assertEqual(
            [value for name, value in events if name == "terminate"], [1500, 1101, 1202]
        )
        first_termination = next(
            index for index, (name, _value) in enumerate(events) if name == "terminate"
        )
        membership_checks = [
            index for index, (name, _value) in enumerate(events) if name == "membership"
        ]
        self.assertEqual(len(membership_checks), 3)
        self.assertTrue(all(index < first_termination for index in membership_checks))
        self.assertTrue(
            all(value in {1500, 1101, 1202} for name, value in events if name == "wait")
        )
        kernel32.CloseHandle.assert_called_once_with(mock.ANY)

    def test_cleanup_retries_api_failures_without_returning_unconfirmed(self) -> None:
        import ctypes

        failure_sites = (
            "freeze",
            "query",
            "open",
            "membership",
            "terminate",
            "wait",
            "close-member",
            "close-job",
        )
        for failure_site in failure_sites:
            with self.subTest(failure_site=failure_site):
                process = mock.Mock()
                process.returncode = 0
                process.pid = 501
                process._handle = 1501
                process._windows_worker_job_handle = 901
                process.wait.return_value = 0
                state = {"failed": False, "terminated": False}
                kernel32 = mock.Mock()

                def close_job(_handle):
                    fail_once("close-job")
                    return True

                kernel32.CloseHandle.side_effect = close_job

                def fail_once(site: str) -> None:
                    if site == failure_site and not state["failed"]:
                        state["failed"] = True
                        raise OSError(f"injected {site} failure")

                def query_status(_job_handle):
                    fail_once("query")
                    return ((), 0) if state["terminated"] else ((501, 101), 2)

                def open_member(_pid):
                    fail_once("open")
                    return 1101

                def check_membership(_handle, _job_handle):
                    fail_once("membership")
                    return True

                def terminate_member(_handle):
                    fail_once("terminate")
                    state["terminated"] = True

                def wait_member(_handle, timeout_ms):
                    fail_once("wait")
                    if timeout_ms == 0 or not state["terminated"]:
                        return 258
                    return 0

                def set_limit(_job_handle, _limit):
                    fail_once("freeze")

                def close_member(_handle, process=None):
                    if process is None:
                        fail_once("close-member")

                with (
                    mock.patch.object(ctypes, "WinDLL", return_value=kernel32, create=True),
                    mock.patch.object(
                        runner, "_set_windows_job_active_process_limit", side_effect=set_limit
                    ) as freeze,
                    mock.patch.object(
                        runner, "_query_windows_job_status", side_effect=query_status
                    ),
                    mock.patch.object(
                        runner, "_open_windows_job_member_process", side_effect=open_member
                    ),
                    mock.patch.object(
                        runner, "_is_windows_process_in_job", side_effect=check_membership
                    ),
                    mock.patch.object(
                        runner,
                        "_terminate_windows_job_member",
                        side_effect=terminate_member,
                    ),
                    mock.patch.object(
                        runner, "_wait_windows_job_member", side_effect=wait_member
                    ),
                    mock.patch.object(
                        runner,
                        "_close_windows_job_member_handle",
                        side_effect=close_member,
                    ),
                    mock.patch.object(runner.time, "sleep", return_value=None),
                    mock.patch.object(ctypes, "get_last_error", return_value=5, create=True),
                    mock.patch.object(
                        ctypes,
                        "WinError",
                        side_effect=lambda code: OSError(f"Windows error {code}"),
                        create=True,
                    ),
                ):
                    self.assertTrue(runner._terminate_and_close_windows_worker_job(process))

                self.assertTrue(state["failed"])
                self.assertTrue(state["terminated"])
                self.assertGreaterEqual(freeze.call_count, 1)
                self.assertGreaterEqual(kernel32.CloseHandle.call_count, 1)

    def test_cleanup_keeps_job_open_and_blocks_until_query_recovers(self) -> None:
        import ctypes

        process = mock.Mock()
        process.returncode = 0
        process.pid = 502
        process._handle = 1502
        process._windows_worker_job_handle = 902
        process.wait.return_value = 0
        query_failed = threading.Event()
        release_query = threading.Event()
        state = {"terminated": False}
        result: list[bool] = []
        failure: list[BaseException] = []
        kernel32 = mock.Mock()
        kernel32.CloseHandle.return_value = True

        def query_status(_job_handle):
            if not release_query.is_set():
                query_failed.set()
                raise OSError("injected persistent query failure")
            return ((), 0) if state["terminated"] else ((502, 101), 2)

        def wait_member(_handle, timeout_ms):
            if timeout_ms == 0 or not state["terminated"]:
                return 258
            return 0

        def terminate_member(_handle):
            state["terminated"] = True

        def run_cleanup():
            try:
                result.append(runner._terminate_and_close_windows_worker_job(process))
            except BaseException as exc:  # Capture thread failures for the test thread.
                failure.append(exc)

        worker = threading.Thread(target=run_cleanup, daemon=True)
        with (
            mock.patch.object(ctypes, "WinDLL", return_value=kernel32, create=True),
            mock.patch.object(runner, "_set_windows_job_active_process_limit"),
            mock.patch.object(runner, "_query_windows_job_status", side_effect=query_status),
            mock.patch.object(
                runner, "_open_windows_job_member_process", return_value=1101
            ),
            mock.patch.object(runner, "_is_windows_process_in_job", return_value=True),
            mock.patch.object(
                runner, "_terminate_windows_job_member", side_effect=terminate_member
            ),
            mock.patch.object(runner, "_wait_windows_job_member", side_effect=wait_member),
            mock.patch.object(
                runner,
                "_close_windows_job_member_handle",
                side_effect=lambda *args: None,
            ),
        ):
            worker.start()
            try:
                self.assertTrue(query_failed.wait(2), "cleanup did not reach the injected query")
                self.assertTrue(worker.is_alive(), "cleanup returned while PID enumeration was uncertain")
                kernel32.CloseHandle.assert_not_called()
                self.assertEqual(result, [])
                release_query.set()
                worker.join(timeout=5)
                self.assertFalse(worker.is_alive(), "cleanup did not finish after enumeration recovered")
            finally:
                release_query.set()
                worker.join(timeout=5)

        self.assertEqual(failure, [])
        self.assertEqual(result, [True])
        kernel32.CloseHandle.assert_called_once_with(mock.ANY)

    def test_job_status_query_grows_pid_buffer_and_checks_accounting_count(self) -> None:
        import ctypes
        from ctypes import wintypes

        class JobObjectBasicAccountingInformation(ctypes.Structure):
            _fields_ = [
                ("TotalUserTime", ctypes.c_longlong),
                ("TotalKernelTime", ctypes.c_longlong),
                ("ThisPeriodTotalUserTime", ctypes.c_longlong),
                ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
                ("TotalPageFaultCount", wintypes.DWORD),
                ("TotalProcesses", wintypes.DWORD),
                ("ActiveProcesses", wintypes.DWORD),
                ("TotalTerminatedProcesses", wintypes.DWORD),
            ]

        expected_pids = tuple(range(4000, 4035))
        kernel32 = mock.Mock()

        def query_information(_handle, info_class, info, buffer_size, _returned):
            base = ctypes.cast(info, ctypes.c_void_p).value
            if info_class == 3:  # JobObjectBasicProcessIdList
                words = ctypes.cast(base, ctypes.POINTER(wintypes.DWORD))
                if buffer_size < 8 + len(expected_pids) * ctypes.sizeof(ctypes.c_size_t):
                    words[0] = len(expected_pids)
                    words[1] = 32
                    return False
                words[0] = len(expected_pids)
                words[1] = len(expected_pids)
                process_ids = (ctypes.c_size_t * len(expected_pids)).from_address(base + 8)
                for index, pid in enumerate(expected_pids):
                    process_ids[index] = pid
                return True
            if info_class == 1:  # JobObjectBasicAccountingInformation
                accounting = ctypes.cast(
                    base, ctypes.POINTER(JobObjectBasicAccountingInformation)
                ).contents
                accounting.ActiveProcesses = len(expected_pids)
                return True
            self.fail(f"unexpected job information class: {info_class}")

        kernel32.QueryInformationJobObject.side_effect = query_information

        with (
            mock.patch.object(ctypes, "WinDLL", return_value=kernel32, create=True),
            mock.patch.object(ctypes, "get_last_error", side_effect=[122], create=True),
        ):
            pids, active_count = runner._query_windows_job_status(77)

        self.assertEqual(pids, expected_pids)
        self.assertEqual(active_count, len(expected_pids))
        self.assertEqual(kernel32.QueryInformationJobObject.call_count, 3)


@unittest.skipUnless(os.name == "nt", "Windows npm launcher resolution is required")
class WindowsNpmLauncherValidationTests(unittest.TestCase):
    @staticmethod
    def create_fixture(temporary: str) -> tuple[Path, Path, Path, Path]:
        prefix = Path(temporary)
        shim = prefix / "pi.cmd"
        package_root = (
            prefix / "node_modules" / "@earendil-works" / "pi-coding-agent"
        )
        entrypoint = package_root / "dist" / "index.js"
        node_executable = prefix / "node.exe"
        entrypoint.parent.mkdir(parents=True)
        entrypoint.write_text("// fixture entrypoint\n", encoding="utf-8")
        node_executable.write_bytes(b"fixture node executable")
        (package_root / "package.json").write_text(
            json.dumps(
                {
                    "name": "@earendil-works/pi-coding-agent",
                    "bin": {"pi": "dist/index.js"},
                }
            ),
            encoding="utf-8",
        )
        shim.write_text(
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
        return shim, package_root, entrypoint, node_executable

    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory(
            prefix="pi npm launcher with spaces "
        )
        self.shim, self.package_root, self.entrypoint, self.node_executable = (
            self.create_fixture(self.temporary_directory.name)
        )

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_build_command_resolves_recognized_npm_shim_to_direct_node_argv(self) -> None:
        model = '-provider/name with "quotes" and Ω\\'
        skill_path = Path(self.temporary_directory.name) / "skill with spaces" / "SKILL.md"

        command = runner.build_command(
            pi_bin=str(self.shim), model=model, skill_path=skill_path
        )

        self.assertEqual(command[:2], [str(self.node_executable), str(self.entrypoint)])
        self.assertEqual(command[command.index("--skill") + 1], str(skill_path))
        self.assertEqual(command[command.index("--model") + 1], model)

    def test_unsupported_batch_launcher_name_is_rejected(self) -> None:
        unsupported = self.shim.with_name("fake_pi.cmd")
        unsupported.write_text(self.shim.read_text(encoding="utf-8"), encoding="utf-8")

        with self.assertRaisesRegex(runner.WorkflowError, "unsupported Windows batch"):
            runner._resolve_windows_npm_pi_launcher(str(unsupported), set())

    def test_relative_batch_launcher_path_is_rejected(self) -> None:
        with self.assertRaisesRegex(runner.WorkflowError, "path must be absolute"):
            runner._resolve_windows_npm_pi_launcher("pi.cmd", set())

    def test_mismatched_shim_target_is_rejected(self) -> None:
        shim_text = self.shim.read_text(encoding="utf-8")
        self.shim.write_text(
            shim_text.replace(r"dist\index.js", r"dist\other.js"),
            encoding="utf-8",
        )

        with self.assertRaisesRegex(runner.WorkflowError, "does not reference"):
            runner._resolve_windows_npm_pi_launcher(str(self.shim), set())

    def test_unexpected_npm_package_name_is_rejected(self) -> None:
        package_file = self.package_root / "package.json"
        metadata = json.loads(package_file.read_text(encoding="utf-8"))
        metadata["name"] = "untrusted-package"
        package_file.write_text(json.dumps(metadata), encoding="utf-8")

        with self.assertRaisesRegex(runner.WorkflowError, "expected npm package"):
            runner._resolve_windows_npm_pi_launcher(str(self.shim), set())

    def test_bin_entry_escaping_package_root_is_rejected(self) -> None:
        package_file = self.package_root / "package.json"
        metadata = json.loads(package_file.read_text(encoding="utf-8"))
        metadata["bin"]["pi"] = "../../outside.js"
        package_file.write_text(json.dumps(metadata), encoding="utf-8")

        with self.assertRaisesRegex(runner.WorkflowError, "must stay inside"):
            runner._resolve_windows_npm_pi_launcher(str(self.shim), set())

    def test_package_root_symlink_escape_is_rejected_when_symlinks_are_available(self) -> None:
        external_directory = tempfile.TemporaryDirectory(prefix="external-npm-package-")
        self.addCleanup(external_directory.cleanup)
        external_root = Path(external_directory.name)
        package_link = self.shim.parent / "node_modules" / "@earendil-works" / "pi-coding-agent"
        shutil.rmtree(package_link)
        try:
            package_link.symlink_to(external_root, target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f"directory symlinks unavailable: {exc}")

        with self.assertRaisesRegex(runner.WorkflowError, "outside its launcher prefix"):
            runner._resolve_windows_npm_pi_launcher(str(self.shim), set())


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
