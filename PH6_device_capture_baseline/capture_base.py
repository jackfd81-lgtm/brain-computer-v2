"""PH6 device capture base contract.

Authority: ZERO. This module observes and preserves evidence-shaped records.
It does not validate devices, ratify results, or assert production readiness.
"""

from __future__ import annotations

import dataclasses
import enum
import hashlib
import json
import shutil
import subprocess
import time
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence


class CaptureStatus(str, enum.Enum):
    """Capture status vocabulary for observe-only scaffold records."""

    OBSERVED = "OBSERVED"
    NOT_VALIDATED = "NOT_VALIDATED"
    FAIL_CLOSED = "FAIL_CLOSED"


@dataclasses.dataclass(frozen=True)
class CaptureResult:
    """Single capture attempt result.

    The record separates observation from interpretation. A result may preserve
    raw command output without claiming that the observed source is correct.
    """

    module: str
    status: CaptureStatus
    observed_at_utc: str
    command: tuple[str, ...] = ()
    returncode: int | None = None
    stdout: str = ""
    stderr: str = ""
    error_type: str | None = None
    metadata: Mapping[str, Any] = dataclasses.field(default_factory=dict)

    def to_jsonable(self) -> dict[str, Any]:
        return {
            "module": self.module,
            "status": self.status.value,
            "observed_at_utc": self.observed_at_utc,
            "command": list(self.command),
            "returncode": self.returncode,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "error_type": self.error_type,
            "metadata": _jsonable(self.metadata),
        }


@dataclasses.dataclass(frozen=True)
class EvidencePacket:
    """Canonical preservation wrapper for one capture result."""

    schema: str
    packet_type: str
    created_at_utc: str
    authority: str
    result: CaptureResult
    payload_sha256: str

    def to_jsonable(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "packet_type": self.packet_type,
            "created_at_utc": self.created_at_utc,
            "authority": self.authority,
            "result": self.result.to_jsonable(),
            "payload_sha256": self.payload_sha256,
        }


class CaptureModuleBase:
    """Base contract for scaffold capture modules."""

    module_name = "capture_module_base"

    def capture(self) -> CaptureResult:
        raise NotImplementedError("capture modules must implement capture()")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def canonical_json(value: Mapping[str, Any]) -> str:
    """Return deterministic JSON used for hashes and manifests."""

    return json.dumps(_jsonable(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(data: str | bytes) -> str:
    payload = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(payload).hexdigest()


def make_evidence_packet(result: CaptureResult, *, created_at_utc: str | None = None) -> EvidencePacket:
    created = created_at_utc or utc_now_iso()
    payload = result.to_jsonable()
    payload_hash = sha256_hex(canonical_json(payload))
    return EvidencePacket(
        schema="ph6.device_capture.evidence_packet.v0.1",
        packet_type="device_capture_observation",
        created_at_utc=created,
        authority="ZERO",
        result=result,
        payload_sha256=payload_hash,
    )


def run_subprocess_observed(
    command: Sequence[str],
    *,
    module: str,
    timeout_seconds: float = 5.0,
    metadata: Mapping[str, Any] | None = None,
) -> CaptureResult:
    """Run a command and return an observe-only CaptureResult.

    Missing executables, timeouts, and OS-level execution failures close safely.
    Non-zero command exits are preserved as not validated observations.
    """

    meta = dict(metadata or {})
    command_tuple = tuple(str(part) for part in command)
    now = utc_now_iso()

    if not command_tuple:
        return CaptureResult(
            module=module,
            status=CaptureStatus.FAIL_CLOSED,
            observed_at_utc=now,
            command=(),
            error_type="empty_command",
            metadata=meta,
        )

    executable = command_tuple[0]
    if shutil.which(executable) is None:
        return CaptureResult(
            module=module,
            status=CaptureStatus.FAIL_CLOSED,
            observed_at_utc=now,
            command=command_tuple,
            error_type="missing_command",
            metadata=meta,
        )

    try:
        completed = subprocess.run(
            list(command_tuple),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return CaptureResult(
            module=module,
            status=CaptureStatus.FAIL_CLOSED,
            observed_at_utc=now,
            command=command_tuple,
            stdout=exc.stdout or "",
            stderr=exc.stderr or "",
            error_type="timeout",
            metadata={**meta, "timeout_seconds": timeout_seconds},
        )
    except PermissionError:
        return CaptureResult(
            module=module,
            status=CaptureStatus.FAIL_CLOSED,
            observed_at_utc=now,
            command=command_tuple,
            error_type="permission_error",
            metadata=meta,
        )
    except OSError as exc:
        return CaptureResult(
            module=module,
            status=CaptureStatus.FAIL_CLOSED,
            observed_at_utc=now,
            command=command_tuple,
            error_type=type(exc).__name__,
            stderr=str(exc),
            metadata=meta,
        )

    status = CaptureStatus.OBSERVED if completed.returncode == 0 else CaptureStatus.NOT_VALIDATED
    return CaptureResult(
        module=module,
        status=status,
        observed_at_utc=now,
        command=command_tuple,
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        metadata=meta,
    )


def _jsonable(value: Any) -> Any:
    if dataclasses.is_dataclass(value):
        return _jsonable(dataclasses.asdict(value))
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)
