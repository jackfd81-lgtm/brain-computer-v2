"""
capture_session.py
─────────────────────
PH6 Phase 2B — capture_session runner.

AUTHORITY_LEVEL: ZERO
LANE: LANE_2_OBSERVATION_ONLY
STATUS: PHASE_2B_IMPLEMENTATION — NOT RATIFIED, NOT PRODUCTION, NOT COMPLETE

Purpose: orchestrate one explicit, operator-triggered run of a caller-
specified set of Phase 2A observe-only capture modules, wrap each
result as an EvidencePacket, write canonical JSON artifacts to an
explicit output directory, and emit SHA-256 manifests.

This module adds no new capture logic and does not modify any Phase 2A
baseline file (capture_base.py, pi_system_capture.py,
camera_capture_probe.py, esp32_network_probe.py are imported unchanged).
It does not validate devices, does not scan networks, does not embed
default LAN targets, and never emits PASS/DROP at any layer.

Two-layer status model (Lane 1 ruling, Phase 2B):
    - Module status  : OBSERVED / NOT_VALIDATED / FAIL_CLOSED
                       (unchanged, from capture_base.CaptureStatus)
    - Session status : OBSERVED / PARTIAL_OBSERVATION / FAIL_CLOSED
                       (descriptive roll-up only; never PASS/DROP)

Lane 1 ruling on session_id placement (ACCEPTED_WITH_BOUNDARY):
    session_id MAY be added at artifact-write time as envelope/session
    metadata. session_id MUST NOT modify the frozen Phase 2A
    EvidencePacket dataclass unless separately ratified. This module
    complies: session_id/session_label/sequence are added to the
    dict *after* EvidencePacket.to_jsonable() runs, never to the
    dataclass itself.

Lane 1 ruling on session status roll-up (ACCEPTED):
    - >=1 module OBSERVED and >=1 module NOT_VALIDATED or FAIL_CLOSED
      => PARTIAL_OBSERVATION
    - all modules OBSERVED => OBSERVED
    - all modules FAIL_CLOSED => FAIL_CLOSED (this includes the
      single-module case, e.g. an ESP32-only session with a missing
      target: one module, that module fails closed, so the session
      has no usable observation path and is FAIL_CLOSED)
    - all modules NOT_VALIDATED (none OBSERVED, none FAIL_CLOSED):
      TEMPORARY_COMPATIBILITY_RULE — rolls up to PARTIAL_OBSERVATION
      until/unless a dedicated NO_VALIDATED_OBSERVATION session status
      is separately ratified and added to the enum. Not implemented
      here pending that ratification.
"""

from __future__ import annotations

import json
import secrets
import string
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from capture_base import (
    CaptureResult,
    CaptureStatus,
    canonical_json,
    make_evidence_packet,
    sha256_hex,
    utc_now_iso,
)
from pi_system_capture import capture_pi_system
from camera_capture_probe import probe_camera_devices
from esp32_network_probe import probe_esp32_network


SESSION_STATUS_OBSERVED = "OBSERVED"
SESSION_STATUS_PARTIAL = "PARTIAL_OBSERVATION"
SESSION_STATUS_FAIL_CLOSED = "FAIL_CLOSED"

_HEX_ALPHABET = string.digits + "ABCDEF"


def _session_id_suffix() -> str:
    """8 uppercase-hex characters, cryptographically random."""
    return "".join(secrets.choice(_HEX_ALPHABET) for _ in range(8))


def new_session_id(*, now: datetime | None = None) -> str:
    """Approved format: PH6CAP_YYYYMMDD_HHMMSSZ_<8HEX> (UTC only)."""
    moment = now or datetime.now(timezone.utc)
    stamp = moment.strftime("%Y%m%d_%H%M%S")
    return f"PH6CAP_{stamp}Z_{_session_id_suffix()}"


# Selector keys double as the approved filename short-labels.
# The `module` field inside each CaptureResult remains the true Phase 2A
# module name (e.g. "pi_system_capture") for provenance accuracy; the
# short key here is only the operator-facing selector / filename label.
def _run_pi_system(_targets: Mapping[str, Any]) -> CaptureResult:
    return capture_pi_system()


def _run_camera_probe(_targets: Mapping[str, Any]) -> CaptureResult:
    return probe_camera_devices()


def _run_esp32_network(targets: Mapping[str, Any]) -> CaptureResult:
    # No default target is ever substituted here. If host/port are
    # absent, probe_esp32_network's own existing fail-closed behavior
    # (explicit_target_required) applies untouched.
    return probe_esp32_network(targets.get("host"), targets.get("port"))


MODULE_REGISTRY: dict[str, Callable[[Mapping[str, Any]], CaptureResult]] = {
    "pi_system": _run_pi_system,
    "camera_probe": _run_camera_probe,
    "esp32_network": _run_esp32_network,
}


@dataclass(frozen=True)
class SessionOutcome:
    """Return value for run_session(). Describes what happened; not an authority claim."""

    session_id: str
    session_status: str
    output_dir: str | None
    written_files: tuple[str, ...] = ()
    module_statuses: Mapping[str, str] = field(default_factory=dict)
    error: str | None = None

    def to_jsonable(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "session_status": self.session_status,
            "output_dir": self.output_dir,
            "written_files": list(self.written_files),
            "module_statuses": dict(self.module_statuses),
            "error": self.error,
            "authority": "ZERO",
        }


def run_session(
    *,
    modules: Sequence[str],
    output_dir: str,
    esp32_targets: Mapping[str, Any] | None = None,
    session_label: str | None = None,
    allow_overwrite: bool = False,
    session_id: str | None = None,
) -> SessionOutcome:
    """
    Run one explicit capture session.

    Required:
        modules      -- explicit, non-empty list of selector keys from
                         MODULE_REGISTRY. No "run everything" default.
        output_dir   -- explicit local directory under which a new,
                         uniquely named session subdirectory is created.

    Session-level fail-closed (nothing written) when:
        - `modules` is empty or contains an unknown selector key
        - `output_dir` is missing or cannot be created
        - the target session directory already exists and
          `allow_overwrite` is not True

    Module-level fail-closed (session still proceeds for other modules)
    when, e.g., esp32_network is selected without a target — that
    module's own existing explicit-target-required behavior applies
    unmodified; it does not abort the whole session.
    """
    sid = session_id or new_session_id()

    if not modules:
        return SessionOutcome(
            session_id=sid,
            session_status=SESSION_STATUS_FAIL_CLOSED,
            output_dir=None,
            error="no_modules_selected",
        )

    unknown = [m for m in modules if m not in MODULE_REGISTRY]
    if unknown:
        return SessionOutcome(
            session_id=sid,
            session_status=SESSION_STATUS_FAIL_CLOSED,
            output_dir=None,
            error=f"unknown_module_selection:{unknown!r}",
        )

    if not output_dir:
        return SessionOutcome(
            session_id=sid,
            session_status=SESSION_STATUS_FAIL_CLOSED,
            output_dir=None,
            error="missing_output_dir",
        )

    parent = Path(output_dir)
    session_dir = parent / sid

    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return SessionOutcome(
            session_id=sid,
            session_status=SESSION_STATUS_FAIL_CLOSED,
            output_dir=None,
            error=f"output_dir_not_writable:{exc!r}",
        )

    if session_dir.exists() and not allow_overwrite:
        return SessionOutcome(
            session_id=sid,
            session_status=SESSION_STATUS_FAIL_CLOSED,
            output_dir=str(session_dir),
            error="directory_exists",
        )

    try:
        session_dir.mkdir(parents=True, exist_ok=allow_overwrite)
    except OSError as exc:
        return SessionOutcome(
            session_id=sid,
            session_status=SESSION_STATUS_FAIL_CLOSED,
            output_dir=str(session_dir),
            error=f"session_dir_create_failed:{exc!r}",
        )

    targets = dict(esp32_targets or {})
    created_utc = utc_now_iso()
    written_files: list[str] = []
    module_statuses: dict[str, str] = {}
    manifest_entries: list[dict[str, Any]] = []

    for seq, key in enumerate(modules, start=1):
        runner = MODULE_REGISTRY[key]
        try:
            result: CaptureResult = runner(targets)
        except Exception as exc:  # noqa: BLE001 — session must never propagate; fail that module closed
            result = CaptureResult(
                module=key,
                status=CaptureStatus.FAIL_CLOSED,
                observed_at_utc=utc_now_iso(),
                error_type=f"unhandled_exception:{type(exc).__name__}",
                metadata={"exception_repr": repr(exc)},
            )

        packet = make_evidence_packet(result, created_at_utc=created_utc)
        packet_dict = packet.to_jsonable()
        # Session-layer addition only. EvidencePacket itself is
        # unmodified in capture_base.py; session_id/session_label/
        # sequence are added at this write-time wrapping layer so the
        # Phase 2A baseline file needs no changes.
        packet_dict["session_id"] = sid
        packet_dict["session_label"] = session_label
        packet_dict["sequence"] = seq

        filename = f"{sid}__{key}__{seq:04d}.json"
        file_path = session_dir / filename
        payload = canonical_json(packet_dict)
        file_path.write_text(payload, encoding="utf-8")

        written_files.append(filename)
        module_statuses[key] = result.status.value
        manifest_entries.append({
            "relative_path": filename,
            "sha256": sha256_hex(payload),
            "size_bytes": len(payload.encode("utf-8")),
            "artifact_type": "evidence_packet",
            "created_utc": created_utc,
            "session_id": sid,
        })

    statuses = set(module_statuses.values())
    if statuses == {CaptureStatus.OBSERVED.value}:
        session_status = SESSION_STATUS_OBSERVED
    elif statuses == {CaptureStatus.FAIL_CLOSED.value}:
        session_status = SESSION_STATUS_FAIL_CLOSED
    else:
        # Mixed statuses, or all NOT_VALIDATED, roll up to
        # PARTIAL_OBSERVATION per Lane 1 ruling. The all-NOT_VALIDATED
        # case is an explicit TEMPORARY_COMPATIBILITY_RULE pending
        # ratification of a dedicated NO_VALIDATED_OBSERVATION status;
        # do not silently promote it to that value without a separate
        # Lane 1 ruling adding it to the enum.
        session_status = SESSION_STATUS_PARTIAL

    session_index = {
        "session_id": sid,
        "session_label": session_label,
        "created_utc": created_utc,
        "modules_requested": list(modules),
        "modules_executed": list(module_statuses.keys()),
        "packet_files": written_files,
        "authority": "ZERO",
    }
    session_index_payload = canonical_json(session_index)
    (session_dir / "session_index.json").write_text(session_index_payload, encoding="utf-8")
    written_files.append("session_index.json")
    manifest_entries.append({
        "relative_path": "session_index.json",
        "sha256": sha256_hex(session_index_payload),
        "size_bytes": len(session_index_payload.encode("utf-8")),
        "artifact_type": "session_index",
        "created_utc": created_utc,
        "session_id": sid,
    })

    session_summary = {
        "session_id": sid,
        "session_label": session_label,
        "session_status": session_status,
        "created_utc": created_utc,
        "module_statuses": module_statuses,
        "authority": "ZERO",
        "ratification": "NONE",
        "production_readiness": "NOT_CLAIMED",
        "device_validation": "NOT_CLAIMED",
        "notes": [
            "session_status is descriptive only; it authorizes nothing and rejects nothing",
            "module statuses remain OBSERVED / NOT_VALIDATED / FAIL_CLOSED only",
        ],
    }
    session_summary_payload = canonical_json(session_summary)
    (session_dir / "session_summary.json").write_text(session_summary_payload, encoding="utf-8")
    written_files.append("session_summary.json")
    manifest_entries.append({
        "relative_path": "session_summary.json",
        "sha256": sha256_hex(session_summary_payload),
        "size_bytes": len(session_summary_payload.encode("utf-8")),
        "artifact_type": "session_summary",
        "created_utc": created_utc,
        "session_id": sid,
    })

    # MANIFEST.json — canonicalized structured manifest over everything
    # written so far. Does not list itself or MANIFEST_SHA256.txt
    # (self-referential hash exclusion, consistent with Phase 2A
    # precedent).
    manifest_json_obj = {
        "session_id": sid,
        "created_utc": created_utc,
        "artifacts": manifest_entries,
        "authority": "ZERO",
    }
    manifest_json_payload = canonical_json(manifest_json_obj)
    (session_dir / "MANIFEST.json").write_text(manifest_json_payload, encoding="utf-8")
    written_files.append("MANIFEST.json")

    # MANIFEST_SHA256.txt — flat external verification file, same
    # convention as the Phase 2A baseline's own manifest.
    manifest_lines = [
        f"{entry['sha256']}  {entry['relative_path']}  {entry['size_bytes']} bytes"
        for entry in manifest_entries
    ]
    manifest_txt_payload = "\n".join(manifest_lines) + "\n"
    (session_dir / "MANIFEST_SHA256.txt").write_text(manifest_txt_payload, encoding="utf-8")
    written_files.append("MANIFEST_SHA256.txt")

    return SessionOutcome(
        session_id=sid,
        session_status=session_status,
        output_dir=str(session_dir),
        written_files=tuple(written_files),
        module_statuses=module_statuses,
        error=None,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="PH6 Phase 2B capture_session runner (observe-only, Authority ZERO)."
    )
    parser.add_argument("--modules", nargs="+", required=True, choices=sorted(MODULE_REGISTRY.keys()))
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--esp32-host", default=None)
    parser.add_argument("--esp32-port", type=int, default=None)
    parser.add_argument("--label", default=None)
    parser.add_argument("--allow-overwrite", action="store_true")
    args = parser.parse_args()

    esp32_targets = None
    if args.esp32_host is not None or args.esp32_port is not None:
        esp32_targets = {"host": args.esp32_host, "port": args.esp32_port}

    outcome = run_session(
        modules=args.modules,
        output_dir=args.output_dir,
        esp32_targets=esp32_targets,
        session_label=args.label,
        allow_overwrite=args.allow_overwrite,
    )
    print(json.dumps(outcome.to_jsonable(), indent=2, sort_keys=True))
