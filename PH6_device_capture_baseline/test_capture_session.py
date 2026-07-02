"""
test_capture_session.py
───────────────────────────
PH6 Phase 2B — capture_session test harness.

AUTHORITY_LEVEL: ZERO
LANE: LANE_2_OBSERVATION_ONLY
STATUS: PHASE_2B_IMPLEMENTATION — NOT RATIFIED, NOT PRODUCTION, NOT COMPLETE

Covers the 20 test cases required by Lane 1's Phase 2B implementation
authorization. A passing run is evidence the runner's fail-closed /
two-layer status contract holds under mocked module outputs — it is
not device validation and not a production or completion claim.
"""

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from capture_base import CaptureResult, CaptureStatus, canonical_json
import capture_session
from capture_session import (
    MODULE_REGISTRY,
    SESSION_STATUS_FAIL_CLOSED,
    SESSION_STATUS_OBSERVED,
    SESSION_STATUS_PARTIAL,
    new_session_id,
    run_session,
)


SESSION_ID_RE = re.compile(r"^PH6CAP_\d{8}_\d{6}Z_[0-9A-F]{8}$")


def _observed(module: str, **kw) -> CaptureResult:
    return CaptureResult(module=module, status=CaptureStatus.OBSERVED, observed_at_utc="t", **kw)


def _fail_closed(module: str, error_type: str = "mocked_failure", **kw) -> CaptureResult:
    return CaptureResult(module=module, status=CaptureStatus.FAIL_CLOSED, observed_at_utc="t",
                          error_type=error_type, **kw)


class TestSessionIdFormat(unittest.TestCase):
    # 1. Session ID format.
    def test_session_id_matches_approved_format(self):
        sid = new_session_id()
        self.assertRegex(sid, SESSION_ID_RE)

    def test_session_id_is_utc(self):
        sid = new_session_id()
        self.assertIn("Z_", sid)


class TestSessionDirectoryHandling(unittest.TestCase):
    # 2. Session directory creation.
    def test_session_directory_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("capture_session.capture_pi_system", return_value=_observed("pi_system_capture")):
                outcome = run_session(modules=["pi_system"], output_dir=tmp)
            self.assertTrue(Path(outcome.output_dir).is_dir())
            self.assertTrue(outcome.output_dir.endswith(outcome.session_id))

    # 3. Existing session directory fail-closed.
    def test_existing_session_directory_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixed_id = "PH6CAP_20260701_000000Z_DEADBEEF"
            (Path(tmp) / fixed_id).mkdir()
            with patch("capture_session.capture_pi_system", return_value=_observed("pi_system_capture")):
                outcome = run_session(modules=["pi_system"], output_dir=tmp, session_id=fixed_id)
            self.assertEqual(outcome.session_status, SESSION_STATUS_FAIL_CLOSED)
            self.assertEqual(outcome.error, "directory_exists")
            self.assertEqual(outcome.written_files, ())

    def test_allow_overwrite_permits_existing_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            fixed_id = "PH6CAP_20260701_000000Z_DEADBEEF"
            (Path(tmp) / fixed_id).mkdir()
            with patch("capture_session.capture_pi_system", return_value=_observed("pi_system_capture")):
                outcome = run_session(
                    modules=["pi_system"], output_dir=tmp, session_id=fixed_id, allow_overwrite=True
                )
            self.assertEqual(outcome.session_status, SESSION_STATUS_OBSERVED)


class TestModuleSelectionRequired(unittest.TestCase):
    # 4. Explicit module selection required.
    def test_empty_module_list_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcome = run_session(modules=[], output_dir=tmp)
        self.assertEqual(outcome.session_status, SESSION_STATUS_FAIL_CLOSED)
        self.assertEqual(outcome.error, "no_modules_selected")
        self.assertIsNone(outcome.output_dir)

    def test_unknown_module_selection_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcome = run_session(modules=["not_a_real_module"], output_dir=tmp)
        self.assertEqual(outcome.session_status, SESSION_STATUS_FAIL_CLOSED)
        self.assertIn("unknown_module_selection", outcome.error)


class TestEsp32TargetRequirements(unittest.TestCase):
    # 5. ESP32 selected without host/port fails closed.
    def test_esp32_without_target_fails_closed_module_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcome = run_session(modules=["esp32_network"], output_dir=tmp)
        self.assertEqual(outcome.module_statuses["esp32_network"], CaptureStatus.FAIL_CLOSED.value)
        self.assertEqual(outcome.session_status, SESSION_STATUS_FAIL_CLOSED)

    # 6. Invalid ESP32 port fails closed.
    def test_esp32_invalid_port_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcome = run_session(
                modules=["esp32_network"],
                output_dir=tmp,
                esp32_targets={"host": "10.0.0.5", "port": 99999},
            )
        self.assertEqual(outcome.module_statuses["esp32_network"], CaptureStatus.FAIL_CLOSED.value)


class TestMockedModuleWrites(unittest.TestCase):
    # 7. Successful mocked pi_system packet write.
    def test_pi_system_packet_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("capture_session.capture_pi_system",
                       return_value=_observed("pi_system_capture", stdout="Linux x")):
                outcome = run_session(modules=["pi_system"], output_dir=tmp)
            self.assertEqual(outcome.module_statuses["pi_system"], "OBSERVED")
            packet_files = [f for f in outcome.written_files if "pi_system" in f and f.endswith(".json")]
            self.assertEqual(len(packet_files), 1)
            self.assertTrue((Path(outcome.output_dir) / packet_files[0]).exists())

    # 8. Successful mocked camera packet write.
    def test_camera_packet_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("capture_session.probe_camera_devices",
                       return_value=_observed("camera_capture_probe", stdout="video0")):
                outcome = run_session(modules=["camera_probe"], output_dir=tmp)
            self.assertEqual(outcome.module_statuses["camera_probe"], "OBSERVED")
            packet_files = [f for f in outcome.written_files if "camera_probe" in f]
            self.assertEqual(len(packet_files), 1)

    # 9. Successful mocked ESP32 packet write with explicit target.
    def test_esp32_packet_written_with_explicit_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("capture_session.probe_esp32_network") as mock_probe:
                mock_probe.return_value = _observed("esp32_network_probe")
                outcome = run_session(
                    modules=["esp32_network"],
                    output_dir=tmp,
                    esp32_targets={"host": "10.0.0.5", "port": 23},
                )
            mock_probe.assert_called_once_with("10.0.0.5", 23)
            self.assertEqual(outcome.module_statuses["esp32_network"], "OBSERVED")


class TestSessionStatusRollup(unittest.TestCase):
    # 10. Mixed module result produces PARTIAL_OBSERVATION.
    def test_mixed_results_partial_observation(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("capture_session.capture_pi_system", return_value=_observed("pi_system_capture")), \
                 patch("capture_session.probe_camera_devices", return_value=_fail_closed("camera_capture_probe")):
                outcome = run_session(modules=["pi_system", "camera_probe"], output_dir=tmp)
        self.assertEqual(outcome.session_status, SESSION_STATUS_PARTIAL)

    # 11. All module failures produce session FAIL_CLOSED.
    def test_all_failures_session_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("capture_session.capture_pi_system", return_value=_fail_closed("pi_system_capture")), \
                 patch("capture_session.probe_camera_devices", return_value=_fail_closed("camera_capture_probe")):
                outcome = run_session(modules=["pi_system", "camera_probe"], output_dir=tmp)
        self.assertEqual(outcome.session_status, SESSION_STATUS_FAIL_CLOSED)

    # 12. All modules observed produce session OBSERVED.
    def test_all_observed_session_observed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("capture_session.capture_pi_system", return_value=_observed("pi_system_capture")), \
                 patch("capture_session.probe_camera_devices", return_value=_observed("camera_capture_probe")):
                outcome = run_session(modules=["pi_system", "camera_probe"], output_dir=tmp)
        self.assertEqual(outcome.session_status, SESSION_STATUS_OBSERVED)

    # Lane 1 ruling: all-NOT_VALIDATED rolls up to PARTIAL_OBSERVATION
    # (TEMPORARY_COMPATIBILITY_RULE pending a dedicated
    # NO_VALIDATED_OBSERVATION status, not yet ratified/added).
    def test_all_not_validated_rolls_up_to_partial_observation(self):
        def _not_validated(module: str) -> CaptureResult:
            return CaptureResult(module=module, status=CaptureStatus.NOT_VALIDATED,
                                  observed_at_utc="t", error_type="mocked")

        with tempfile.TemporaryDirectory() as tmp:
            with patch("capture_session.capture_pi_system", return_value=_not_validated("pi_system_capture")), \
                 patch("capture_session.probe_camera_devices", return_value=_not_validated("camera_capture_probe")):
                outcome = run_session(modules=["pi_system", "camera_probe"], output_dir=tmp)
        self.assertEqual(outcome.session_status, SESSION_STATUS_PARTIAL)

    # Lane 1 ruling: single-module ESP32-only session with a missing
    # target must roll up to session FAIL_CLOSED (no usable
    # observation path exists in a one-module session that fails).
    def test_esp32_only_missing_target_session_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcome = run_session(modules=["esp32_network"], output_dir=tmp)
        self.assertEqual(outcome.module_statuses["esp32_network"], CaptureStatus.FAIL_CLOSED.value)
        self.assertEqual(outcome.session_status, SESSION_STATUS_FAIL_CLOSED)


class TestManifests(unittest.TestCase):
    def _run_basic_session(self, tmp):
        with patch("capture_session.capture_pi_system", return_value=_observed("pi_system_capture")):
            return run_session(modules=["pi_system"], output_dir=tmp)

    # 13. MANIFEST_SHA256.txt contains all written artifacts.
    def test_manifest_sha256_txt_lists_all_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcome = self._run_basic_session(tmp)
            manifest_txt = (Path(outcome.output_dir) / "MANIFEST_SHA256.txt").read_text()
            # Every artifact except the two manifest files themselves should appear.
            for f in outcome.written_files:
                if f in ("MANIFEST.json", "MANIFEST_SHA256.txt"):
                    continue
                self.assertIn(f, manifest_txt)

    # 14. MANIFEST.json contains structured records.
    def test_manifest_json_structure(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcome = self._run_basic_session(tmp)
            manifest = json.loads((Path(outcome.output_dir) / "MANIFEST.json").read_text())
            self.assertIn("artifacts", manifest)
            required_keys = {"relative_path", "sha256", "size_bytes", "artifact_type", "created_utc", "session_id"}
            for entry in manifest["artifacts"]:
                self.assertTrue(required_keys.issubset(entry.keys()))


class TestCanonicalJsonStability(unittest.TestCase):
    # 15. Canonical JSON is stable across repeated serialization.
    def test_canonical_json_stable(self):
        a = canonical_json({"b": 2, "a": 1, "nested": {"z": 1, "y": 2}})
        b = canonical_json({"nested": {"y": 2, "z": 1}, "a": 1, "b": 2})
        self.assertEqual(a, b)
        self.assertEqual(a, canonical_json(json.loads(a)))


class TestBoundaryVocabulary(unittest.TestCase):
    # 16. No PASS/DROP literals in emitted output.
    def test_no_pass_drop_in_written_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("capture_session.capture_pi_system", return_value=_observed("pi_system_capture")), \
                 patch("capture_session.probe_camera_devices", return_value=_fail_closed("camera_capture_probe")):
                outcome = run_session(modules=["pi_system", "camera_probe"], output_dir=tmp)
            allowed_module_statuses = {s.value for s in CaptureStatus}
            allowed_session_statuses = {SESSION_STATUS_OBSERVED, SESSION_STATUS_PARTIAL, SESSION_STATUS_FAIL_CLOSED}
            for fname in outcome.written_files:
                content = (Path(outcome.output_dir) / fname).read_text()
                if fname.endswith(".json"):
                    # Structural check: every status-shaped value
                    # actually parses into the allowed vocabularies.
                    data = json.loads(content)
                    if isinstance(data, dict) and "session_status" in data:
                        self.assertIn(data["session_status"], allowed_session_statuses)
                    if isinstance(data, dict) and "module_statuses" in data:
                        for v in data["module_statuses"].values():
                            self.assertIn(v, allowed_module_statuses)
                # Substring check as a secondary guard, applied only to
                # the machine-facing packet files (not human-readable
                # session_summary.json, which is free to explain the
                # absence of PASS/DROP in prose).
                if fname != "session_summary.json":
                    self.assertNotIn("PASS", content)
                    self.assertNotIn("DROP", content)

    # 17. No hardcoded LAN IP defaults (static source check on the
    #     runner module itself; test fixtures elsewhere may legitimately
    #     use RFC 5737 documentation addresses).
    def test_no_hardcoded_ip_literals_in_runner_source(self):
        source = Path(capture_session.__file__).read_text()
        ipv4_pattern = re.compile(r"(\d{1,3}\.){3}\d{1,3}")
        self.assertIsNone(ipv4_pattern.search(source))

    # 18. No scan/range behavior — behavioral check: exactly one probe
    #     call per session-level module selection, never a loop over
    #     multiple candidate targets.
    def test_esp32_probe_called_exactly_once_per_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("capture_session.probe_esp32_network") as mock_probe:
                mock_probe.return_value = _observed("esp32_network_probe")
                run_session(
                    modules=["esp32_network"],
                    output_dir=tmp,
                    esp32_targets={"host": "10.0.0.5", "port": 23},
                )
            self.assertEqual(mock_probe.call_count, 1)

    # 19. PH6_SOURCE path not touched (static source check + behavioral
    #     check that all written paths stay under the given output_dir).
    def test_no_ph6_source_reference_in_runner_source(self):
        source = Path(capture_session.__file__).read_text()
        self.assertNotIn("PH6_SOURCE", source)

    def test_all_written_paths_stay_under_output_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("capture_session.capture_pi_system", return_value=_observed("pi_system_capture")):
                outcome = run_session(modules=["pi_system"], output_dir=tmp)
            for fname in outcome.written_files:
                self.assertNotIn("..", fname)
                resolved = (Path(outcome.output_dir) / fname).resolve()
                self.assertTrue(str(resolved).startswith(str(Path(tmp).resolve())))

    # 20. Gate 033 not referenced.
    def test_no_gate_033_reference_in_runner_source(self):
        source = Path(capture_session.__file__).read_text().lower()
        self.assertNotIn("gate_033", source)
        self.assertNotIn("gate 033", source)


class TestModuleRegistryIntegrity(unittest.TestCase):
    def test_registry_keys_match_approved_selectors(self):
        self.assertEqual(set(MODULE_REGISTRY.keys()), {"pi_system", "camera_probe", "esp32_network"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
