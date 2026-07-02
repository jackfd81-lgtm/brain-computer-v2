"""Camera device observation scaffold."""

from __future__ import annotations

from pathlib import Path

from capture_base import CaptureModuleBase, CaptureResult, CaptureStatus, run_subprocess_observed, utc_now_iso


class CameraCaptureProbe(CaptureModuleBase):
    module_name = "camera_capture_probe"

    def capture(self) -> CaptureResult:
        return probe_camera_devices()


def probe_camera_devices(*, dev_root: str = "/dev") -> CaptureResult:
    nodes = _video_nodes(dev_root)
    libcamera = run_subprocess_observed(
        ["libcamera-hello", "--list-cameras"],
        module="camera_capture_probe",
        timeout_seconds=5.0,
        metadata={"optional": True},
    )
    status = CaptureStatus.OBSERVED if nodes or libcamera.status is CaptureStatus.OBSERVED else CaptureStatus.NOT_VALIDATED
    return CaptureResult(
        module="camera_capture_probe",
        status=status,
        observed_at_utc=utc_now_iso(),
        command=("list", str(Path(dev_root) / "video*")),
        stdout="\n".join(nodes),
        stderr=libcamera.stderr,
        metadata={
            "video_nodes": nodes,
            "libcamera_status": libcamera.status.value,
            "libcamera_stdout": libcamera.stdout,
            "libcamera_error_type": libcamera.error_type,
        },
    )


def _video_nodes(dev_root: str) -> list[str]:
    try:
        root = Path(dev_root)
        return sorted(str(path) for path in root.glob("video*"))
    except (OSError, PermissionError):
        return []
