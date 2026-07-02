# PH6 Device Capture Integrated Scaffold Candidate

Status: `INTEGRATED_DRAFT_CANDIDATE`

Authority: ZERO. This packet is not ratified, not production, and not a completion claim.

## Purpose

This packet reconciles two non-identical PH6 device capture scaffold drafts into one reviewable candidate.

Integrated design choices:

- Preserve explicit `CaptureStatus`: `OBSERVED`, `NOT_VALIDATED`, `FAIL_CLOSED`.
- Preserve `CaptureModuleBase` / `CaptureResult` module contract.
- Add `EvidencePacket`, `canonical_json()`, and SHA-256 payload hashing.
- Preserve observe-only behavior.
- Require explicit ESP32 host and port. No hardcoded LAN defaults. No range scan behavior.
- Preserve raw stdout/stderr/metadata where applicable.
- Keep PH6_SOURCE untouched.
- Gate 033 remains unopened.

## Files

- `capture_base.py`
- `pi_system_capture.py`
- `camera_capture_probe.py`
- `esp32_network_probe.py`
- `test_capture_scaffold_minimal.py`

Generated support files:

- `README_AGENT_NEUTRAL.md`
- `BUILD_VERIFICATION.txt`
- `NEXT_AGENT_PROMPT.txt`
- `MANIFEST_SHA256.txt`

## Verification Commands

```bash
python3 -m py_compile capture_base.py pi_system_capture.py camera_capture_probe.py esp32_network_probe.py test_capture_scaffold_minimal.py
python3 test_capture_scaffold_minimal.py
python3 -m unittest -v test_capture_scaffold_minimal.py
```

`python3 test_capture_scaffold_minimal.py` is evidentiary because this file includes a `unittest.main()` runner.

## Boundary

No device validation is claimed by this scaffold. Mock-based tests prove only the scaffold contract and fail-closed behavior under controlled inputs.
