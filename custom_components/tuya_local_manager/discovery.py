"""Passive LAN discovery of Tuya devices via their UDP broadcasts."""

from __future__ import annotations

import asyncio
import json
import socket
import time
from collections.abc import Callable
from typing import Any

from homeassistant.core import HomeAssistant

from .const import LOGGER, UDP_PORTS


class _Protocol(asyncio.DatagramProtocol):
    def __init__(self, port: int, on_packet: Callable[[int, bytes, str], None]) -> None:
        self.port = port
        self.on_packet = on_packet

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        self.on_packet(self.port, data, addr[0])


class TuyaDiscovery:
    """Listens on 6666/6667/7000 and keeps gwId -> {ip, version, ...}."""

    def __init__(self, hass: HomeAssistant, on_found: Callable[[str, dict[str, Any]], None]) -> None:
        self.hass = hass
        self.found: dict[str, dict[str, Any]] = {}
        self.port_errors: dict[int, str] = {}
        self._on_found = on_found
        self._transports: list[asyncio.DatagramTransport] = []
        self._decrypt: Callable[[bytes], str] | None = None

    async def async_start(self) -> None:
        def _import() -> Callable[[bytes], str]:
            import tinytuya  # noqa: PLC0415

            return tinytuya.decrypt_udp

        self._decrypt = await self.hass.async_add_executor_job(_import)
        loop = asyncio.get_running_loop()
        for port in UDP_PORTS:
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                if hasattr(socket, "SO_REUSEPORT"):
                    try:
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
                    except OSError:
                        pass
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.bind(("", port))
                transport, _ = await loop.create_datagram_endpoint(
                    lambda p=port: _Protocol(p, self._handle), sock=sock
                )
                self._transports.append(transport)
            except OSError as err:
                self.port_errors[port] = str(err)
                LOGGER.warning("Cannot listen on UDP port %s: %s", port, err)

    def async_stop(self) -> None:
        for transport in self._transports:
            transport.close()
        self._transports.clear()

    def send_app_broadcast(self) -> None:
        """Ask v3.5 devices to announce themselves (they answer on port 7000)."""
        try:
            import tinytuya  # noqa: PLC0415  (already imported by async_start)

            payload = json.dumps({"from": "app", "ip": "0.0.0.0"}).encode()
            msg = tinytuya.TuyaMessage(
                0, tinytuya.REQ_DEVINFO, None, payload, 0, True, tinytuya.PREFIX_6699_VALUE, True
            )
            packed = tinytuya.pack_message(msg, hmac_key=tinytuya.udpkey)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.sendto(packed, ("255.255.255.255", 7000))
        except Exception as err:  # noqa: BLE001
            LOGGER.debug("App discovery broadcast failed: %s", err)

    def _handle(self, port: int, data: bytes, sender_ip: str) -> None:
        if self._decrypt is None:
            return
        try:
            text = self._decrypt(data)
            info = json.loads(text)
        except Exception:  # noqa: BLE001 - foreign/garbled packets are normal
            return
        if not isinstance(info, dict):
            return
        dev_id = info.get("gwId") or info.get("id")
        if not dev_id:
            return  # e.g. our own "from: app" broadcast echoed back
        record = {
            "ip": info.get("ip") or sender_ip,
            "version": str(info.get("version", "")) or None,
            "product_key": info.get("productKey"),
            "udp_port": port,
            "last_seen": time.time(),
        }
        is_new = dev_id not in self.found or self.found[dev_id]["ip"] != record["ip"]
        self.found[dev_id] = record
        if is_new:
            LOGGER.debug("Discovered Tuya device %s at %s (v%s)", dev_id, record["ip"], record["version"])
        self._on_found(dev_id, record)
