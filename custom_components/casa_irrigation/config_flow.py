from homeassistant import config_entries
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig
import voluptuous as vol
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from .logic import display_zone, zone_number

DOMAIN = "casa_irrigation"


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        reg = er.async_get(self.hass)
        ids = sorted(
            e.entity_id
            for e in reg.entities.values()
            if e.platform == "rainbird" and e.domain == "switch" and not e.disabled
        )
        options = []
        controllers = list(dict.fromkeys(reg.async_get(i).config_entry_id for i in ids))
        for index, i in enumerate(ids, 1):
            state = self.hass.states.get(i)
            attrs = state.attributes if state else {}
            n = zone_number(i, attrs, index)
            name = display_zone(n, attrs.get("friendly_name"))
            title = name if name == f"{n}. zóna" else f"{n}. zóna · {name}"
            if len(controllers) > 1:
                controller = controllers.index(reg.async_get(i).config_entry_id) + 1
                title = f"{controller}. vezérlő · {title}"
            options.append({"label": title, "value": i})
        errors = {}
        if user_input:
            zones = list(dict.fromkeys(user_input["zones"]))
            if (
                zones
                and set(zones) <= set(ids)
                and len({reg.async_get(i).config_entry_id for i in zones}) == 1
            ):
                return self.async_create_entry(
                    title="Rain Bird zónavezérlés", data={**user_input, "zones": zones}
                )
            errors["base"] = "controller"
        weather = self.hass.states.async_entity_ids("weather")
        return self.async_show_form(
            step_id="user",
            errors=errors,
            data_schema=vol.Schema(
                {
                    vol.Required("zones", default=ids): SelectSelector(
                        SelectSelectorConfig(
                            options=options, multiple=True, mode=SelectSelectorMode.LIST
                        )
                    ),
                    vol.Required(
                        "weather",
                        default="weather.forecast_otthon"
                        if "weather.forecast_otthon" in weather
                        else next(iter(weather), ""),
                    ): EntitySelector(EntitySelectorConfig(domain="weather")),
                }
            ),
        )
