"""Constants for Tuya Local Manager."""

from __future__ import annotations

import logging

DOMAIN = "tuya_local_manager"
LOGGER = logging.getLogger(__package__)

PANEL_URL = "tuya-local"
PANEL_COMPONENT = "tuya-local-manager-panel"
PANEL_STATIC_URL = f"/{DOMAIN}_static"

STORAGE_KEY = f"{DOMAIN}.data"
STORAGE_VERSION = 1

# Config entry data
CONF_SOURCE = "source"
SOURCE_TUYA_ENTRY = "tuya_entry"
SOURCE_QR = "qr"
CONF_TUYA_ENTRY_ID = "tuya_entry_id"

# Own Smart Life login (fallback source); same fields as the core tuya integration
CONF_USER_CODE = "user_code"
CONF_TOKEN_INFO = "token_info"
CONF_TERMINAL_ID = "terminal_id"
CONF_ENDPOINT = "endpoint"
TUYA_CLIENT_ID = "HA_3y9q4ak7g4ephrvke"
TUYA_SCHEMA = "haauthorize"

# Local protocol
UDP_PORTS = (6666, 6667, 7000)
LOCAL_TCP_PORT = 6668
PROBE_VERSIONS = (3.3, 3.4, 3.5, 3.1)
PROBE_TIMEOUT = 3

# Tuya categories of battery devices that sleep and are rarely reachable on the LAN
SLEEPY_CATEGORIES = {
    "wsdcg",  # temperature & humidity sensor
    "mcs",  # door/window contact
    "pir",  # motion sensor
    "ywbj",  # smoke detector
    "rqbj",  # gas detector
    "sj",  # water leak
    "wkcz",
    "zd",  # vibration
    "ldcg",  # light sensor
    "co2bj",
    "sos",
}
