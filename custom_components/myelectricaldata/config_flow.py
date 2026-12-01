from collections.abc import Mapping
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AuthError, MyElectricalDataApi, MyElectricalDataError
from .const import DOMAIN, CONF_PDL, CONF_TOKEN

DATA_SCHEMA = vol.Schema({
    vol.Required(CONF_TOKEN): str,
    vol.Optional(CONF_PDL, default=""): str,
})

REAUTH_SCHEMA = vol.Schema({
    vol.Required(CONF_TOKEN): str,
})


class MyElectricalDataConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def _list_pdls(self, token: str) -> list[str]:
        api = MyElectricalDataApi(async_get_clientsession(self.hass), token)
        return await api.list_pdls()

    async def _check(self, token: str, pdl: str) -> tuple[str | None, dict[str, str]]:
        """Retourne (pdl retenu, erreurs)."""
        try:
            pdls = await self._list_pdls(token)
        except AuthError:
            return None, {"base": "invalid_auth"}
        except (aiohttp.ClientError, MyElectricalDataError):
            return None, {"base": "cannot_connect"}

        if not pdls:
            return None, {"base": "no_pdl"}
        if not pdl:
            if len(pdls) > 1:
                return None, {CONF_PDL: "multiple_pdl"}
            return pdls[0], {}
        if pdl not in pdls:
            return None, {CONF_PDL: "pdl_not_found"}
        return pdl, {}

    async def async_step_user(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            pdl, errors = await self._check(token, user_input.get(CONF_PDL, "").strip())
            if pdl:
                await self.async_set_unique_id(pdl)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Linky {pdl}",
                    data={CONF_PDL: pdl, CONF_TOKEN: token},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=DATA_SCHEMA,
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]):
        """Déclenché quand le client_secret est refusé (ex. ancien token V1)."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        errors: dict[str, str] = {}
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        if user_input is not None:
            token = user_input[CONF_TOKEN].strip()
            pdl, errors = await self._check(token, entry.data[CONF_PDL])
            if pdl:
                self.hass.config_entries.async_update_entry(
                    entry, data={**entry.data, CONF_TOKEN: token}
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=REAUTH_SCHEMA,
            description_placeholders={"pdl": entry.data[CONF_PDL]},
            errors=errors,
        )
