"""Config flow: pick the existing Tuya integration as source, or log in with a Smart Life QR code."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntryState, ConfigFlow, ConfigFlowResult
from homeassistant.helpers import selector

from .const import (
    CONF_ENDPOINT,
    CONF_SOURCE,
    CONF_TERMINAL_ID,
    CONF_TOKEN_INFO,
    CONF_TUYA_ENTRY_ID,
    CONF_USER_CODE,
    DOMAIN,
    SOURCE_QR,
    SOURCE_TUYA_ENTRY,
    TUYA_CLIENT_ID,
    TUYA_SCHEMA,
)

try:
    import probatio as vol
except ImportError:  # pragma: no cover
    import voluptuous as vol


class TuyaLocalManagerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the setup."""

    VERSION = 1

    def __init__(self) -> None:
        self._login = None
        self._user_code = ""
        self._qr_code = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        tuya_entries = [
            e for e in self.hass.config_entries.async_entries("tuya") if e.state is ConfigEntryState.LOADED
        ]
        if user_input is not None:
            choice = user_input[CONF_SOURCE]
            if choice == SOURCE_QR:
                return await self.async_step_qr_user()
            return self.async_create_entry(
                title="Tuya Local Manager",
                data={CONF_SOURCE: SOURCE_TUYA_ENTRY, CONF_TUYA_ENTRY_ID: choice},
            )

        options = [
            selector.SelectOptionDict(value=e.entry_id, label=f"Tuya integration: {e.title}")
            for e in tuya_entries
        ]
        options.append(selector.SelectOptionDict(value=SOURCE_QR, label="Own Smart Life login (QR code)"))
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SOURCE, default=options[0]["value"]): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.LIST)
                    )
                }
            ),
        )

    async def _async_get_qr(self, user_code: str) -> tuple[bool, dict[str, Any]]:
        from tuya_sharing import LoginControl  # noqa: PLC0415

        if self._login is None:
            self._login = LoginControl()
        response = await self.hass.async_add_executor_job(
            self._login.qr_code, TUYA_CLIENT_ID, TUYA_SCHEMA, user_code
        )
        if response.get("success"):
            self._user_code = user_code
            self._qr_code = response["result"]["qrcode"]
            return True, response
        return False, response

    def _scan_schema(self):
        return vol.Schema(
            {
                vol.Optional("QR"): selector.QrCodeSelector(
                    config=selector.QrCodeSelectorConfig(
                        data=f"tuyaSmart--qrLogin?token={self._qr_code}",
                        scale=5,
                        error_correction_level=selector.QrErrorCorrectionLevel.QUARTILE,
                    )
                )
            }
        )

    async def async_step_qr_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"msg": "", "code": ""}
        if user_input is not None:
            ok, response = await self._async_get_qr(user_input[CONF_USER_CODE])
            if ok:
                return await self.async_step_scan()
            errors["base"] = "login_error"
            placeholders = {"msg": str(response.get("msg", "Unknown error")), "code": str(response.get("code", 0))}
        return self.async_show_form(
            step_id="qr_user",
            data_schema=vol.Schema({vol.Required(CONF_USER_CODE): str}),
            errors=errors,
            description_placeholders=placeholders,
        )

    async def async_step_scan(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="scan", data_schema=self._scan_schema())

        ok, info = await self.hass.async_add_executor_job(
            self._login.login_result, self._qr_code, TUYA_CLIENT_ID, self._user_code
        )
        if not ok:
            await self._async_get_qr(self._user_code)
            return self.async_show_form(
                step_id="scan",
                data_schema=self._scan_schema(),
                errors={"base": "login_error"},
                description_placeholders={"msg": str(info.get("msg", "")), "code": str(info.get("code", 0))},
            )
        return self.async_create_entry(
            title=f"Tuya Local Manager ({info.get('username', 'Smart Life')})",
            data={
                CONF_SOURCE: SOURCE_QR,
                CONF_USER_CODE: self._user_code,
                CONF_TOKEN_INFO: {
                    "t": info["t"],
                    "uid": info["uid"],
                    "expire_time": info["expire_time"],
                    "access_token": info["access_token"],
                    "refresh_token": info["refresh_token"],
                },
                CONF_TERMINAL_ID: info[CONF_TERMINAL_ID],
                CONF_ENDPOINT: info[CONF_ENDPOINT],
            },
        )
