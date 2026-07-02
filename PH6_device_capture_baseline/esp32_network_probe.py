"""Explicit-target ESP32 network observation scaffold.

No default LAN addresses are embedded. No range scan behavior is implemented.
"""

from __future__ import annotations

import socket

from capture_base import CaptureModuleBase, CaptureResult, CaptureStatus, utc_now_iso


class Esp32NetworkProbe(CaptureModuleBase):
    module_name = "esp32_network_probe"

    def __init__(self, host: str, port: int, timeout_seconds: float = 2.0) -> None:
        self.host = host
        self.port = port
        self.timeout_seconds = timeout_seconds

    def capture(self) -> CaptureResult:
        return probe_esp32_network(self.host, self.port, timeout_seconds=self.timeout_seconds)


def probe_esp32_network(host: str | None = None, port: int | None = None, *, timeout_seconds: float = 2.0) -> CaptureResult:
    if not host or port is None:
        return CaptureResult(
            module="esp32_network_probe",
            status=CaptureStatus.FAIL_CLOSED,
            observed_at_utc=utc_now_iso(),
            error_type="explicit_target_required",
            metadata={"reason": "host and port must be operator-provided"},
        )
    if not isinstance(port, int) or port < 1 or port > 65535:
        return CaptureResult(
            module="esp32_network_probe",
            status=CaptureStatus.FAIL_CLOSED,
            observed_at_utc=utc_now_iso(),
            error_type="invalid_port",
            metadata={"host": host, "port": port},
        )

    try:
        with socket.create_connection((host, port), timeout=timeout_seconds):
            return CaptureResult(
                module="esp32_network_probe",
                status=CaptureStatus.OBSERVED,
                observed_at_utc=utc_now_iso(),
                metadata={"host": host, "port": port, "timeout_seconds": timeout_seconds},
            )
    except (TimeoutError, ConnectionRefusedError, OSError) as exc:
        return CaptureResult(
            module="esp32_network_probe",
            status=CaptureStatus.NOT_VALIDATED,
            observed_at_utc=utc_now_iso(),
            error_type=type(exc).__name__,
            metadata={"host": host, "port": port, "timeout_seconds": timeout_seconds},
        )
