"""Config flow: the household, and an AH account per subentry.

Adding the integration logs in to the first account. More accounts are added to the household as subentries, each
optionally linked to a person. Logging in uses the app's own login page: the user pastes the address it ends on,
or a refresh token that scripts/ah_login.py got from that page.
The household's options (which parts are on, how far back receipts are read) are asked at the start and can be
changed later.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryData,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
import voluptuous as vol

from .api import AhAuthError, AhClient, AhError
from .auth import LoginCodeError, extract_login_code, token_data
from .categories import CATEGORIES
from .const import (
    CONF_ADVICE_CATEGORIES,
    CONF_HISTORY,
    CONF_LOGIN_CODE,
    CONF_LOGIN_TOKEN,
    CONF_MEMBER_ID,
    CONF_PERSON,
    CONF_PERSONAL_DETAILS,
    CONF_PREVIOUSLY_BOUGHT,
    CONF_READ_RECEIPTS,
    CONF_SHOPPING_ADVICE,
    DEFAULT_OPTIONS,
    DOMAIN,
    HISTORY_CHOICES,
    LOGIN_SNIPPET,
    LOGIN_URL,
    PERSONAL_DETAIL_CHOICES,
    SUBENTRY_ACCOUNT,
)
from .models import AhTokens, Member

HOUSEHOLD_TITLE = "Albert Heijn"
# One of the two: the address of the login page (or its code), or a refresh token
LOGIN_FIELDS = {
    vol.Optional(CONF_LOGIN_CODE): TextSelector(),
    vol.Optional(CONF_LOGIN_TOKEN): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
}
LOGIN_SCHEMA = vol.Schema(LOGIN_FIELDS)
LOGIN_PLACEHOLDERS = {"login_url": LOGIN_URL, "snippet": LOGIN_SNIPPET}


def _person_schema(default: str | None) -> vol.Schema:
    return vol.Schema(
        {
            vol.Optional(CONF_PERSON, description={"suggested_value": default}): EntitySelector(
                EntitySelectorConfig(domain="person")
            )
        }
    )


def _options_schema(current: Mapping[str, Any]) -> vol.Schema:
    """The household's options, with the current ones (or the defaults) filled in."""
    values = {**DEFAULT_OPTIONS, **current}
    history = SelectSelector(
        SelectSelectorConfig(options=list(HISTORY_CHOICES), mode=SelectSelectorMode.DROPDOWN, translation_key="history")
    )
    # AH's own category names, as the advice shows them
    advice_categories = SelectSelector(
        SelectSelectorConfig(options=list(CATEGORIES), multiple=True, mode=SelectSelectorMode.DROPDOWN)
    )
    personal_details = SelectSelector(
        SelectSelectorConfig(
            options=list(PERSONAL_DETAIL_CHOICES),
            multiple=True,
            mode=SelectSelectorMode.DROPDOWN,
            translation_key="personal_details",
        )
    )
    return vol.Schema(
        {
            vol.Required(CONF_READ_RECEIPTS, default=values[CONF_READ_RECEIPTS]): BooleanSelector(),
            vol.Required(CONF_HISTORY, default=values[CONF_HISTORY]): history,
            vol.Required(CONF_SHOPPING_ADVICE, default=values[CONF_SHOPPING_ADVICE]): BooleanSelector(),
            vol.Required(
                CONF_ADVICE_CATEGORIES, default=list(values.get(CONF_ADVICE_CATEGORIES, CATEGORIES))
            ): advice_categories,
            vol.Required(CONF_PREVIOUSLY_BOUGHT, default=values[CONF_PREVIOUSLY_BOUGHT]): BooleanSelector(),
            vol.Optional(CONF_PERSONAL_DETAILS, default=list(values.get(CONF_PERSONAL_DETAILS, ()))): personal_details,
        }
    )


def _reconfigure_schema(person: str | None) -> vol.Schema:
    """Another person, and optionally a new login."""
    return _person_schema(person).extend(LOGIN_FIELDS)


def _ignore_tokens(_tokens: AhTokens) -> None:
    """Right after a login the tokens are new: a refresh during the flow is not expected and not kept."""


def wants_login(user_input: Mapping[str, Any]) -> bool:
    return bool((user_input.get(CONF_LOGIN_CODE) or "").strip() or (user_input.get(CONF_LOGIN_TOKEN) or "").strip())


async def _async_log_in(hass: HomeAssistant, user_input: Mapping[str, Any]) -> tuple[AhTokens, Member] | str:
    """Log in with the pasted address, code or refresh token, and read the member. The form error when it fails."""
    pasted = (user_input.get(CONF_LOGIN_CODE) or "").strip()
    refresh_token = (user_input.get(CONF_LOGIN_TOKEN) or "").strip()
    if pasted and refresh_token:
        return "two_logins"
    if not pasted and not refresh_token:
        return "no_login"
    session = async_get_clientsession(hass)
    try:
        if refresh_token:
            tokens = await AhClient.async_login_with_refresh_token(session, refresh_token)
        else:
            try:
                code = extract_login_code(pasted)
            except LoginCodeError:
                return "no_code"
            tokens = await AhClient.async_login(session, code)
        member = await AhClient(session, tokens, _ignore_tokens).async_member()
    except AhAuthError:
        return "invalid_token" if refresh_token else "invalid_code"
    except AhError:
        return "cannot_connect"
    return tokens, member


def account_title(member: Member) -> str:
    return member.first_name or member.id


def account_data(member: Member, tokens: AhTokens, person: str | None) -> dict[str, Any]:
    data: dict[str, Any] = {CONF_MEMBER_ID: member.id, **token_data(tokens)}
    if person:
        data[CONF_PERSON] = person
    return data


def _account_subentries(entry: ConfigEntry) -> list:
    return [subentry for subentry in entry.subentries.values() if subentry.subentry_type == SUBENTRY_ACCOUNT]


class AhConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._login: tuple[AhTokens, Member] | None = None
        self._account: ConfigSubentryData | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """One household: more accounts are added to it, not as another integration."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors: dict[str, str] = {}
        if user_input is not None:
            result = await _async_log_in(self.hass, user_input)
            if isinstance(result, str):
                errors["base"] = result
            else:
                self._login = result
                return await self.async_step_person()
        return self.async_show_form(
            step_id="user", data_schema=LOGIN_SCHEMA, errors=errors, description_placeholders=LOGIN_PLACEHOLDERS
        )

    async def async_step_person(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        tokens, member = self._login
        if user_input is not None:
            self._account = ConfigSubentryData(
                data=account_data(member, tokens, user_input.get(CONF_PERSON)),
                subentry_type=SUBENTRY_ACCOUNT,
                title=account_title(member),
                unique_id=member.id,
            )
            return await self.async_step_options()
        return self.async_show_form(
            step_id="person", data_schema=_person_schema(None), description_placeholders={"name": member.name}
        )

    async def async_step_options(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """What the integration does, and how far back it reads receipts the first time."""
        if user_input is not None:
            return self.async_create_entry(
                title=HOUSEHOLD_TITLE, data={}, options=user_input, subentries=[self._account]
            )
        return self.async_show_form(step_id="options", data_schema=_options_schema({}))

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """A login ran out or was revoked: log in again with that account, and its subentry gets the new tokens."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            result = await _async_log_in(self.hass, user_input)
            if isinstance(result, str):
                errors["base"] = result
            else:
                tokens, member = result
                subentry = next((s for s in _account_subentries(entry) if s.unique_id == member.id), None)
                if subentry is None:
                    return self.async_abort(reason="wrong_account")
                self.hass.config_entries.async_update_subentry(
                    entry, subentry, data={**subentry.data, **token_data(tokens)}
                )
                return self.async_update_reload_and_abort(entry)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=LOGIN_SCHEMA,
            errors=errors,
            description_placeholders={
                **LOGIN_PLACEHOLDERS,
                "accounts": ", ".join(s.title for s in _account_subentries(entry)),
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> AhOptionsFlow:
        return AhOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_ACCOUNT: AccountSubentryFlow}


class AhOptionsFlow(OptionsFlow):
    """Turn parts on or off, or read receipts further back. The integration reloads with the new options."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(step_id="init", data_schema=_options_schema(self.config_entry.options))


class AccountSubentryFlow(ConfigSubentryFlow):
    """Add an AH account to the household, or change its person or its login."""

    def __init__(self) -> None:
        self._login: tuple[AhTokens, Member] | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            result = await _async_log_in(self.hass, user_input)
            if isinstance(result, str):
                errors["base"] = result
            elif any(subentry.unique_id == result[1].id for subentry in _account_subentries(self._get_entry())):
                return self.async_abort(reason="already_configured")
            else:
                self._login = result
                return await self.async_step_person()
        return self.async_show_form(
            step_id="user", data_schema=LOGIN_SCHEMA, errors=errors, description_placeholders=LOGIN_PLACEHOLDERS
        )

    async def async_step_person(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        tokens, member = self._login
        if user_input is not None:
            return self.async_create_entry(
                title=account_title(member),
                data=account_data(member, tokens, user_input.get(CONF_PERSON)),
                unique_id=member.id,
            )
        return self.async_show_form(
            step_id="person", data_schema=_person_schema(None), description_placeholders={"name": member.name}
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            person = user_input.get(CONF_PERSON)
            data = {key: value for key, value in subentry.data.items() if key != CONF_PERSON}
            if person:
                data[CONF_PERSON] = person
            if wants_login(user_input):
                result = await _async_log_in(self.hass, user_input)
                if isinstance(result, str):
                    errors["base"] = result
                elif result[1].id != subentry.unique_id:
                    errors["base"] = "wrong_account"
                else:
                    data.update(token_data(result[0]))
            if not errors:
                entry = self._get_entry()
                result = self.async_update_and_abort(entry, subentry, data=data)
                if wants_login(user_input):
                    # The running client still has the old login; new tokens alone do not reload the household
                    self.hass.config_entries.async_schedule_reload(entry.entry_id)
                return result
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_reconfigure_schema(subentry.data.get(CONF_PERSON)),
            errors=errors,
            description_placeholders={**LOGIN_PLACEHOLDERS, "name": subentry.title},
        )
