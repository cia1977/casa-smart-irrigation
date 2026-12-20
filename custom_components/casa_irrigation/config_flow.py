from homeassistant import config_entries
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.selector import EntitySelector, EntitySelectorConfig
import voluptuous as vol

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
                    vol.Required("zones", default=ids): EntitySelector(
                        EntitySelectorConfig(
                            domain="switch", integration="rainbird", multiple=True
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
