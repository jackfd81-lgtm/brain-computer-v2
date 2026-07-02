"""Raspberry Pi system observation scaffold."""

from __future__ import annotations

from pathlib import Path

from capture_base import CaptureModuleBase, CaptureResult, CaptureStatus, run_subprocess_observed, utc_now_iso


class PiSystemCapture(CaptureModuleBase):
    module_name = "pi_system_capture"

    def capture(self) -> CaptureResult:
        return capture_pi_system()


def capture_pi_system(*, cpuinfo_path: str = "/proc/cpuinfo") -> CaptureResult:
    uname_result = run_subprocess_observed(["uname", "-a"], module="pi_system_capture")
    if uname_result.status is CaptureStatus.FAIL_CLOSED:
        return uname_result

    cpu_model = _read_cpu_model(cpuinfo_path)
    throttled = run_subprocess_observed(
        ["vcgencmd", "get_throttled"],
        module="pi_system_capture",
        timeout_seconds=3.0,
        metadata={"optional": True},
    )

    status = CaptureStatus.OBSERVED if cpu_model is not None else CaptureStatus.NOT_VALIDATED
    metadata = {
        "uname_stdout_sha256_source": "stdout_preserved_in_result",
        "cpu_model_line": cpu_model,
        "vcgencmd_status": throttled.status.value,
        "vcgencmd_stdout": throttled.stdout,
        "vcgencmd_error_type": throttled.error_type,
    }
    return CaptureResult(
        module="pi_system_capture",
        status=status,
        observed_at_utc=utc_now_iso(),
        command=("uname", "-a"),
        returncode=uname_result.returncode,
        stdout=uname_result.stdout,
        stderr=uname_result.stderr,
        metadata=metadata,
    )


def _read_cpu_model(cpuinfo_path: str) -> str | None:
    try:
        text = Path(cpuinfo_path).read_text(encoding="utf-8", errors="replace")
    except (OSError, PermissionError):
        return None
    for line in text.splitlines():
        lowered = line.lower()
        if "model" in lowered or "hardware" in lowered or "revision" in lowered:
            return line.strip()
    return None
