# PH6 Device Capture — Integrated Candidate Verification Report

STATUS: WORKING_BASELINE_CANDIDATE
RATIFICATION: NONE
PRODUCTION: NOT CLAIMED
DEVICE_VALIDATION: NOT CLAIMED
PH6_SOURCE: UNTOUCHED
GATE_033: NOT OPENED
AUTHORITY: ZERO
NEXT_PHASE: BLOCKED UNTIL LANE 1 ACCEPTS PHASE 2A BASELINE

This report documents an independent re-verification of
`PH6_device_capture_integrated_candidate.zip`, executed fresh in a clean
review directory per Lane 1 direction. It confirms — it does not
ratify — the audit findings already accepted by Lane 1.

---

## 1. Review directory

```
/home/claude/PH6_device_capture_review/PH6_device_capture_integrated/
```

Unpacked directly from `PH6_device_capture_integrated_candidate.zip`
(no reuse of prior session artifacts).

## 2. Zip identity

| File | SHA-256 |
|---|---|
| `PH6_device_capture_integrated_candidate.zip` | `32d3dad98c817fe282908b3db5a67da97e9e9b0919c090598ccde66b0294a65a` |

Matches Lane 1's verified value exactly.

## 3. Manifest hash recomputation (fresh unpack)

| File | SHA-256 | Match |
|---|---|---|
| BUILD_VERIFICATION.txt | `c539cb5fd98bf3479236a9537cdb82a5a6142ae03b2a3ea8be36e43b4bafbd57` | ✅ |
| NEXT_AGENT_PROMPT.txt | `79d946a84ef9418393652d0ab8121fbe73ed777dd6c7df4bfb39370674be2c9a` | ✅ |
| README_AGENT_NEUTRAL.md | `7b3e71e577af6fe21b7efed9eb464bd980fbb50b31f66e9b35db177f95612f59` | ✅ |
| camera_capture_probe.py | `1f881a4eeb8fcce3cd398352de02424bbe7c8c6e74963881c43d78d7745a15d2` | ✅ |
| capture_base.py | `f0e1bea8896a713ced7c979cedb62b2af596b1db6b2054ae6e7333ab90dd1aa7` | ✅ |
| esp32_network_probe.py | `e54238a35597932ebdb4dd663084f4cdcf1f050fc708f011185fe65ed2af38c9` | ✅ |
| pi_system_capture.py | `7193a5495a74f2c7d0818498aa095b4555808e72c92fa192183926bde719a4e6` | ✅ |
| test_capture_scaffold_minimal.py | `e8cf3178c043d2411a38501ac08be16f607d570a22cc7f200941955f8baaae5f` | ✅ |

8/8 recomputed hashes match `MANIFEST_SHA256.txt`. No drift.

## 4. Compile

```
$ python3 -m py_compile capture_base.py pi_system_capture.py \
    camera_capture_probe.py esp32_network_probe.py test_capture_scaffold_minimal.py
returncode: 0
```

## 5. Test execution — three independent invocation paths

| Command | Result |
|---|---|
| `python3 test_capture_scaffold_minimal.py` | 18 tests, **OK**, returncode 0 |
| `python3 -m unittest -v test_capture_scaffold_minimal.py` | 18 tests, **OK**, returncode 0 |
| `python3 -m pytest -v test_capture_scaffold_minimal.py` | **18 passed**, returncode 0 |

Test classes: `CaptureBaseTests` (8), `PiSystemTests` (3),
`CameraProbeTests` (2), `Esp32ProbeTests` (4), `BoundaryTests` (1) = 18.

All three runners agree. The direct-script run is genuine evidence here
(the file has a real `unittest.main()` entry point), unlike the earlier
packet fork.

## 6. PASS/DROP vocabulary check

```python
>>> [s.value for s in CaptureStatus]
['OBSERVED', 'NOT_VALIDATED', 'FAIL_CLOSED']
```

`grep -rn '"PASS"' / '"DROP"'` across all `.py` files: no matches.
Confirmed programmatically via `test_status_vocabulary_exact` and
`test_forbidden_status_terms_not_enum_members`.

## 7. ESP32 explicit-target requirement

`probe_esp32_network()` returns `FAIL_CLOSED` / `explicit_target_required`
when `host` is falsy or `port` is `None`, and `FAIL_CLOSED` /
`invalid_port` for out-of-range ports. No default arguments resolve to a
usable target — a caller must supply both.

## 8. No hardcoded ESP32 IP defaults

`grep -rE '([0-9]{1,3}\.){3}[0-9]{1,3}'` across all `.py` files: the only
IPv4-shaped literals are `192.0.2.1` in `test_capture_scaffold_minimal.py`
— the RFC 5737 TEST-NET-1 documentation address, used only inside test
fixtures. No production defaults, no LAN addresses embedded in
`esp32_network_probe.py` itself. `grep -rniE 'scan|sweep'`: no scanning
or range-sweep logic present anywhere.

## 9. PH6_SOURCE / Gate 033

No PH6_SOURCE path was read, written, or referenced during this review.
No Gate 033 file was created, referenced, or opened. Confirmed by
omission — this session's only filesystem writes were inside
`/home/claude/PH6_device_capture_review/` and
`/mnt/user-data/outputs/PH6_device_capture_baseline/`.

---

## Disposition

All 9 Lane 1 required checks re-confirmed independently, from a clean
unpack, with fresh command execution (not reused output). No
discrepancies found between this run and Lane 1's own audit.

Per Lane 1 ruling:
- **Working baseline candidate:** `PH6_device_capture_integrated_candidate.zip` (18-test integrated design)
- **Archived, non-ratified draft inputs:** original 19-test class-based scaffold; first packet fork (5-test, function-based)

Baseline copied to `/mnt/user-data/outputs/PH6_device_capture_baseline/`
for the working tree.

`test_capture_scaffold_minimal.pdf` remains flagged stale — it reflects
the archived original scaffold, not this baseline.

**Next step:** awaiting Lane 1 acceptance of this Phase 2A baseline before Phase 2B (capture_session runner writing CaptureResult/EvidencePacket JSON + manifest to disk) may begin.

[[END_PH6_DEVICE_CAPTURE_INTEGRATED_BASELINE_DIRECTION]]
