"""Test whether a device answers locally with its local_key."""

from __future__ import annotations

import time
from typing import Any

from .const import LOCAL_TCP_PORT, PROBE_TIMEOUT, PROBE_VERSIONS


def _try(dev_id: str, ip: str, key: str, version: float) -> dict[str, Any]:
    import tinytuya  # noqa: PLC0415

    dev = tinytuya.Device(dev_id, ip, key, version=version, connection_timeout=PROBE_TIMEOUT)
    dev.set_socketRetryLimit(1)
    dev.set_socketPersistent(False)
    try:
        return dev.status() or {}
    finally:
        dev.close()


def tcp_reachable(ip: str) -> bool:
    import socket  # noqa: PLC0415

    try:
        with socket.create_connection((ip, LOCAL_TCP_PORT), timeout=PROBE_TIMEOUT):
            return True
    except OSError:
        return False


def probe_device(dev_id: str, ip: str, key: str, version: str | None) -> dict[str, Any]:
    """Blocking: query status locally. Returns a result dict for the store/UI."""
    started = time.monotonic()
    result: dict[str, Any] = {"at": time.time(), "ip": ip}
    if not tcp_reachable(ip):
        result.update(ok=False, error=f"TCP port {LOCAL_TCP_PORT} not reachable on {ip}")
        return result

    versions: list[float] = []
    if version:
        try:
            versions.append(float(version))
        except ValueError:
            pass
    versions += [v for v in PROBE_VERSIONS if v not in versions]

    last_error = "no answer"
    for ver in versions:
        try:
            data = _try(dev_id, ip, key, ver)
        except Exception as err:  # noqa: BLE001
            last_error = str(err)
            continue
        if "dps" in data:
            result.update(
                ok=True,
                version=str(ver),
                dps=data["dps"],
                ms=int((time.monotonic() - started) * 1000),
            )
            return result
        if data.get("Err"):
            last_error = f"Err {data.get('Err')}: {data.get('Error')}"
            # 914 = key/version mismatch: keep trying other versions
    result.update(ok=False, error=last_error, ms=int((time.monotonic() - started) * 1000))
    return result
