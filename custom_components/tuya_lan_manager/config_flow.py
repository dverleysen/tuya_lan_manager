"""Config flow: log in with the Smart Life app (QR code)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import selector
from tuya_sharing import LoginControl

from .const import (
    CONF_ENDPOINT,
    CONF_SOURCE,
    CONF_TERMINAL_ID,
    CONF_TOKEN_INFO,
    CONF_USER_CODE,
    DOMAIN,
    SOURCE_QR,
    TUYA_CLIENT_ID,
    TUYA_SCHEMA,
)

try:
    import probatio as vol
except ImportError:  # pragma: no cover
    import voluptuous as vol


class TuyaLocalManagerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the setup and re-authentication."""

    VERSION = 1

    def __init__(self) -> None:
        self._login: LoginControl | None = None
        self._user_code = ""
        self._qr_code = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self.async_step_qr_user(user_input)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Log in again: the token expired, or the entry still used the old 'existing Tuya integration' source."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="reauth_confirm")
        return await self.async_step_qr_user()

    async def _async_get_qr(self, user_code: str) -> tuple[bool, dict[str, Any]]:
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
            data_schema=vol.Schema({vol.Required(CONF_USER_CODE, default=self._user_code): str}),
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
        title = f"Tuya LAN Manager ({info.get('username', 'Smart Life')})"
        data = {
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
        }
        if self.source == "reauth":
            return self.async_update_reload_and_abort(self._get_reauth_entry(), title=title, data=data)
        return self.async_create_entry(title=title, data=data)
