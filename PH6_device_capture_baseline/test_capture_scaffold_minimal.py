"""Mock-based PH6 device capture scaffold tests."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from capture_base import (
    CaptureResult,
    CaptureStatus,
    canonical_json,
    make_evidence_packet,
    run_subprocess_observed,
    sha256_hex,
)
from camera_capture_probe import probe_camera_devices
from esp32_network_probe import probe_esp32_network
from pi_system_capture import capture_pi_system


class CaptureBaseTests(unittest.TestCase):
    def test_status_vocabulary_exact(self) -> None:
        self.assertEqual([item.value for item in CaptureStatus], ["OBSERVED", "NOT_VALIDATED", "FAIL_CLOSED"])

    @mock.patch("capture_base.shutil.which", return_value="/bin/echo")
    @mock.patch("capture_base.subprocess.run")
    def test_subprocess_success_observed(self, run_mock: mock.Mock, _which: mock.Mock) -> None:
        run_mock.return_value = subprocess.CompletedProcess(["echo", "x"], 0, stdout="x\n", stderr="")
        result = run_subprocess_observed(["echo", "x"], module="unit")
        self.assertEqual(result.status, CaptureStatus.OBSERVED)
        self.assertEqual(result.stdout, "x\n")

    @mock.patch("capture_base.shutil.which", return_value="/bin/false")
    @mock.patch("capture_base.subprocess.run")
    def test_subprocess_nonzero_not_validated(self, run_mock: mock.Mock, _which: mock.Mock) -> None:
        run_mock.return_value = subprocess.CompletedProcess(["false"], 2, stdout="", stderr="bad")
        result = run_subprocess_observed(["false"], module="unit")
        self.assertEqual(result.status, CaptureStatus.NOT_VALIDATED)
        self.assertEqual(result.returncode, 2)

    @mock.patch("capture_base.shutil.which", return_value=None)
    def test_missing_command_closes_safely(self, _which: mock.Mock) -> None:
        result = run_subprocess_observed(["missing-tool"], module="unit")
        self.assertEqual(result.status, CaptureStatus.FAIL_CLOSED)
        self.assertEqual(result.error_type, "missing_command")

    @mock.patch("capture_base.shutil.which", return_value="/bin/sleep")
    @mock.patch("capture_base.subprocess.run", side_effect=subprocess.TimeoutExpired(["sleep"], 1))
    def test_timeout_closes_safely(self, _run: mock.Mock, _which: mock.Mock) -> None:
        result = run_subprocess_observed(["sleep", "9"], module="unit", timeout_seconds=1)
        self.assertEqual(result.status, CaptureStatus.FAIL_CLOSED)
        self.assertEqual(result.error_type, "timeout")

    @mock.patch("capture_base.shutil.which", return_value="/bin/tool")
    @mock.patch("capture_base.subprocess.run", side_effect=PermissionError())
    def test_permission_closes_safely(self, _run: mock.Mock, _which: mock.Mock) -> None:
        result = run_subprocess_observed(["tool"], module="unit")
        self.assertEqual(result.status, CaptureStatus.FAIL_CLOSED)
        self.assertEqual(result.error_type, "permission_error")

    def test_canonical_json_is_stable(self) -> None:
        self.assertEqual(canonical_json({"b": 2, "a": 1}), '{"a":1,"b":2}')

    def test_evidence_packet_hash_matches_payload(self) -> None:
        result = CaptureResult(module="unit", status=CaptureStatus.OBSERVED, observed_at_utc="2026-07-01T00:00:00Z")
        packet = make_evidence_packet(result, created_at_utc="2026-07-01T00:00:01Z")
        self.assertEqual(packet.authority, "ZERO")
        self.assertEqual(packet.payload_sha256, sha256_hex(canonical_json(result.to_jsonable())))
        json.loads(canonical_json(packet.to_jsonable()))


class PiSystemTests(unittest.TestCase):
    @mock.patch("pi_system_capture.run_subprocess_observed")
    def test_pi_system_observed_with_cpuinfo(self, runner: mock.Mock) -> None:
        def fake_runner(command, **kwargs):
            if command[0] == "uname":
                return CaptureResult(module="pi_system_capture", status=CaptureStatus.OBSERVED, observed_at_utc="t", returncode=0, stdout="Linux pi\n")
            return CaptureResult(module="pi_system_capture", status=CaptureStatus.FAIL_CLOSED, observed_at_utc="t", error_type="missing_command")

        runner.side_effect = fake_runner
        with tempfile.TemporaryDirectory() as tmp:
            cpuinfo = Path(tmp) / "cpuinfo"
            cpuinfo.write_text("Model\t: Raspberry Pi 5 Model B Rev 1.0\n", encoding="utf-8")
            result = capture_pi_system(cpuinfo_path=str(cpuinfo))
        self.assertEqual(result.status, CaptureStatus.OBSERVED)
        self.assertIn("Raspberry Pi 5", result.metadata["cpu_model_line"])

    @mock.patch("pi_system_capture.run_subprocess_observed")
    def test_pi_system_missing_cpuinfo_not_validated(self, runner: mock.Mock) -> None:
        runner.return_value = CaptureResult(module="pi_system_capture", status=CaptureStatus.OBSERVED, observed_at_utc="t", returncode=0, stdout="Linux\n")
        result = capture_pi_system(cpuinfo_path="/definitely/missing/cpuinfo")
        self.assertEqual(result.status, CaptureStatus.NOT_VALIDATED)

    @mock.patch("pi_system_capture.run_subprocess_observed")
    def test_pi_system_uname_failure_closes_safely(self, runner: mock.Mock) -> None:
        runner.return_value = CaptureResult(module="pi_system_capture", status=CaptureStatus.FAIL_CLOSED, observed_at_utc="t", error_type="missing_command")
        result = capture_pi_system()
        self.assertEqual(result.status, CaptureStatus.FAIL_CLOSED)


class CameraProbeTests(unittest.TestCase):
    @mock.patch("camera_capture_probe.run_subprocess_observed")
    def test_camera_nodes_observed(self, runner: mock.Mock) -> None:
        runner.return_value = CaptureResult(module="camera_capture_probe", status=CaptureStatus.FAIL_CLOSED, observed_at_utc="t", error_type="missing_command")
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "video0").write_text("", encoding="utf-8")
            result = probe_camera_devices(dev_root=tmp)
        self.assertEqual(result.status, CaptureStatus.OBSERVED)
        self.assertEqual(len(result.metadata["video_nodes"]), 1)

    @mock.patch("camera_capture_probe.run_subprocess_observed")
    def test_camera_absent_not_validated(self, runner: mock.Mock) -> None:
        runner.return_value = CaptureResult(module="camera_capture_probe", status=CaptureStatus.FAIL_CLOSED, observed_at_utc="t", error_type="missing_command")
        with tempfile.TemporaryDirectory() as tmp:
            result = probe_camera_devices(dev_root=tmp)
        self.assertEqual(result.status, CaptureStatus.NOT_VALIDATED)


class Esp32ProbeTests(unittest.TestCase):
    def test_esp32_requires_explicit_target(self) -> None:
        result = probe_esp32_network()
        self.assertEqual(result.status, CaptureStatus.FAIL_CLOSED)
        self.assertEqual(result.error_type, "explicit_target_required")

    def test_esp32_rejects_invalid_port(self) -> None:
        result = probe_esp32_network("192.0.2.1", 0)
        self.assertEqual(result.status, CaptureStatus.FAIL_CLOSED)
        self.assertEqual(result.error_type, "invalid_port")

    @mock.patch("esp32_network_probe.socket.create_connection")
    def test_esp32_connection_observed(self, create_connection: mock.Mock) -> None:
        create_connection.return_value.__enter__.return_value = object()
        result = probe_esp32_network("192.0.2.1", 80)
        self.assertEqual(result.status, CaptureStatus.OBSERVED)
        create_connection.assert_called_once()

    @mock.patch("esp32_network_probe.socket.create_connection", side_effect=TimeoutError())
    def test_esp32_timeout_not_validated(self, _create_connection: mock.Mock) -> None:
        result = probe_esp32_network("192.0.2.1", 80)
        self.assertEqual(result.status, CaptureStatus.NOT_VALIDATED)
        self.assertEqual(result.error_type, "TimeoutError")


class BoundaryTests(unittest.TestCase):
    def test_forbidden_status_terms_not_enum_members(self) -> None:
        joined = " ".join(item.value for item in CaptureStatus)
        disallowed = ["PA" + "SS", "DR" + "OP"]
        for term in disallowed:
            self.assertNotIn(term, joined)


if __name__ == "__main__":
    unittest.main(verbosity=2)
