# PH6 Phase 2B — `capture_session` Runner Proposal

STATUS: PROPOSAL_ONLY — NOT IMPLEMENTED
AUTHORITY: ZERO
RATIFICATION: NONE
PRODUCTION: NOT CLAIMED
PH6_SOURCE: NOT REFERENCED, NOT MODIFIED
GATE_033: NOT OPENED
NEXT_ACTION_REQUIRED: Jack / Lane 1 explicit authorization before any code is written

This document proposes the design for a `capture_session` runner that
would sit on top of the accepted Phase 2A baseline
(`PH6_device_capture_integrated_candidate`). It contains no code. It is
submitted for Lane 1 review and ruling only.

---

## 1. Purpose

Phase 2A produced four independent, observe-only capture modules
(`capture_base`, `pi_system_capture`, `camera_capture_probe`,
`esp32_network_probe`) that each return one `CaptureResult` /
`EvidencePacket` when called directly. Phase 2B's only proposed job is
**orchestration + persistence**: call a caller-specified set of these
modules once, wrap each result, write the results to disk as JSON, and
emit a SHA-256 manifest over what was written.

The runner adds no new capture logic, no new device interaction, and no
new authority. It is a thin, observe-only sequencing and persistence
layer.

## 2. Non-goals (explicit)

- No PASS/DROP, no validation, no scoring, no ranking of results.
- No implicit or default ESP32 targets. No scanning, sweeping, or
  address-range iteration.
- No modification of Phase 2A module internals.
- No PH6_SOURCE interaction of any kind.
- No claim that a session's output constitutes device validation,
  production readiness, or ratification.
- No network calls beyond what an invoked Phase 2A module itself makes
  (i.e. the runner does not add its own network behavior).
- No scheduling, daemonization, or repeated/looping execution in this
  proposal — a session is one explicit, operator-triggered run.

## 3. Inputs (all explicit — no defaults that resolve to action)

| Input | Required | Notes |
|---|---|---|
| `modules` | yes | Explicit list of which Phase 2A modules to invoke this session (e.g. `["pi_system_capture"]`). No "run everything" default. |
| `esp32_targets` | only if `esp32_network_probe` is in `modules` | List of explicit `(host, port)` pairs. Absence when the module is selected is a fail-closed condition, not a skip. |
| `output_dir` | yes | Local, operator-specified path. No default write location outside what's given. |
| `timeout_s` overrides | optional | Per-module override of the Phase 2A default timeout; falls back to each module's own default if omitted. |
| `session_label` | optional | Free-text operator note stored in the session manifest; not interpreted, not validated for meaning. |

If a required input is missing or malformed, the runner fails closed
for that module (or the whole session, per §6) rather than guessing or
defaulting to a broader action.

## 4. Session flow (proposed)

1. Validate inputs per §3. Any invalid input for a selected module
   produces a `FAIL_CLOSED` record for that module — the session
   continues for the remaining valid modules rather than aborting
   entirely, unless the failure is structural (e.g. no writable
   `output_dir`), in which case the whole session fails closed.
2. For each selected module, invoke it exactly once with the given
   inputs, using the module's existing `CaptureModuleBase.capture()` /
   equivalent entry point from Phase 2A. The runner does not alter
   what the module returns.
3. Wrap each raw result in an `EvidencePacket` (using the existing
   Phase 2A `EvidencePacket` / `canonical_json()` / SHA-256
   payload-hash pattern already established in the accepted baseline —
   not a new format).
4. Write each packet as its own JSON file under `output_dir`, named
   deterministically (e.g. `<session_id>__<module_name>.json`).
5. Compute SHA-256 over each written file and record it, plus session
   metadata (`session_label`, start/end UTC timestamps, modules
   requested, modules actually run, authority level), into a single
   `SESSION_MANIFEST_SHA256.txt` / `.json` in `output_dir`.
6. Print or return a session summary: per-module status
   (`OBSERVED` / `NOT_VALIDATED` / `FAIL_CLOSED`), file paths, hashes.
   No aggregate verdict is computed or displayed — statuses are
   reported per module, not rolled up into a session-level pass/fail.

## 5. Output shape (proposed, illustrative only — not final schema)

```
output_dir/
  <session_id>__pi_system_capture.json
  <session_id>__camera_capture_probe.json
  <session_id>__esp32_network_probe.json
  SESSION_MANIFEST_SHA256.txt
```

Each `<session_id>__<module>.json` contains exactly one `EvidencePacket`
as already defined by the Phase 2A baseline — no new packet fields are
proposed here. `SESSION_MANIFEST_SHA256.txt` lists each output filename,
its SHA-256, byte size, and the session metadata block described in
§4.5.

## 6. Fail-closed matrix (session-level, in addition to each module's
own internal fail-closed behavior)

| Condition | Session behavior |
|---|---|
| `output_dir` missing / not writable | Whole session fails closed; nothing written |
| A selected module name doesn't match a known Phase 2A module | That entry fails closed with `unknown_module`; other valid modules still run |
| `esp32_network_probe` selected with no `esp32_targets` | That module's entry fails closed with `missing_target_host_or_port` (module's own existing behavior — runner does not substitute a default) |
| A module raises an unexpected exception | Session catches it, records `FAIL_CLOSED` / `unhandled_exception` for that module only, continues with remaining modules |
| Disk write failure mid-session | Session fails closed for the remaining unwritten entries; already-written files and their hashes are still reported, not silently discarded |
| Manifest computation failure | Session reports `FAIL_CLOSED` for manifest generation; per-module JSON files already written remain on disk and are reported as such |

No condition in this matrix results in a PASS, DROP, or any status
outside the existing three-value vocabulary at the module level. The
session-level report is a roll-up of per-module statuses, not a new
verdict category.

## 7. Authority boundary

- `capture_session` authority: ZERO. Identical posture to the Phase 2A
  modules it orchestrates.
- The runner does not ratify, validate, or elevate anything it
  persists. Writing a file to disk is not evidence of correctness —
  only of what was observed.
- No PH6_SOURCE file is read, written, or referenced by this design.
- No Gate 033 content is created or implied.
- Jack / Lane 1 remains sole ratification authority over whether any
  session's output is later used for anything beyond Phase 2B review.

## 8. Open questions for Lane 1 ruling before implementation

1. **Session ID format** — timestamp-based (e.g. UTC ISO with
   filesystem-safe separators) vs. operator-supplied? Proposal default:
   timestamp-based, to keep provenance deterministic and avoid
   collision/guessing.
2. **Partial-failure session semantics** — confirmed above that a
   structural failure (bad `output_dir`) aborts the whole session while
   a single bad module input only fails that module. Confirm this
   split is correct, or specify a stricter all-or-nothing policy.
3. **Manifest format** — plain SHA256SUMS-style text (consistent with
   `MANIFEST_SHA256.txt` precedent) vs. JSON. Proposal default: both,
   for machine- and human-readability, mirroring the integrated
   candidate's own `MANIFEST_SHA256.txt` convention.
4. **Retention** — this proposal does not address whether/how old
   session outputs are pruned or archived. Left explicitly out of
   scope pending Lane 1 direction.
5. **Naming** — is `capture_session.py` the correct module name, or
   should it live under a subpackage (e.g. `PH6_device_capture/session/`)?
   No file has been created; naming is open pending ruling.

---

## Disposition requested

This proposal seeks a Lane 1 ruling on:
(a) whether the overall design in §1–§7 is acceptable to build against,
(b) answers to the open questions in §8, and
(c) explicit authorization to begin implementation.

No code will be written for this runner until that authorization is
given.

FINAL CLASSIFICATION:

```
STATUS: PHASE_2B_PROPOSAL_SUBMITTED
IMPLEMENTATION: NOT STARTED
RATIFICATION: NONE
PRODUCTION: NOT CLAIMED
PH6_SOURCE: UNTOUCHED
GATE_033: NOT OPENED
AUTHORITY: ZERO
NEXT_ACTION: AWAITING LANE 1 RULING ON §8 AND IMPLEMENTATION AUTHORIZATION
```

[[END_PH6_DEVICE_CAPTURE_PHASE_2B_PROPOSAL]]
