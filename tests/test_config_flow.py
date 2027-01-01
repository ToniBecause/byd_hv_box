"""Config-flow tests for password-safe forms."""

import asyncio
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "byd_hv_box"
MISSING = object()


class Marker:
    def __init__(self, key, default=MISSING):
        self.key = key
        self.default = default

    def __repr__(self):
        if self.default is MISSING:
            return f"Required({self.key!r})"
        return f"Required({self.key!r}, default={self.default!r})"


class Schema:
    def __init__(self, fields):
        self.fields = fields

    def extend(self, fields):
        return Schema({**self.fields, **fields})

    def __repr__(self):
        return f"Schema({self.fields!r})"


class ConfigFlow:
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__()

    def async_show_form(self, **kwargs):
        return kwargs

    def async_update_reload_and_abort(self, entry, *, data_updates):
        return {"entry": entry, "data_updates": data_updates}

    def _get_reconfigure_entry(self):
        return self.entry

    def _get_reauth_entry(self):
        return self.entry


def _install_import_stubs():
    vol = types.ModuleType("voluptuous")
    vol.Schema = Schema
    vol.Required = lambda key, default=MISSING: Marker(key, default)
    sys.modules["voluptuous"] = vol

    homeassistant = types.ModuleType("homeassistant")
    config_entries = types.ModuleType("homeassistant.config_entries")
    config_entries.ConfigEntry = type("ConfigEntry", (), {})
    config_entries.ConfigFlow = ConfigFlow
    config_entries.ConfigFlowResult = dict
    config_entries.OptionsFlowWithReload = type("OptionsFlowWithReload", (), {})
    const = types.ModuleType("homeassistant.const")
    const.CONF_HOST = "host"
    const.CONF_PASSWORD = "password"
    const.CONF_USERNAME = "username"
    core = types.ModuleType("homeassistant.core")
    core.callback = lambda function: function
    helpers = types.ModuleType("homeassistant.helpers")
    selector = types.ModuleType("homeassistant.helpers.selector")
    selector.TextSelector = lambda config: ("selector", config)
    selector.TextSelectorConfig = lambda **kwargs: kwargs
    selector.TextSelectorType = SimpleNamespace(PASSWORD="password")
    sys.modules.update(
        {
            "homeassistant": homeassistant,
            "homeassistant.config_entries": config_entries,
            "homeassistant.const": const,
            "homeassistant.core": core,
            "homeassistant.helpers": helpers,
            "homeassistant.helpers.selector": selector,
        }
    )
    homeassistant.config_entries = config_entries
    homeassistant.const = const
    homeassistant.core = core
    homeassistant.helpers = helpers
    helpers.selector = selector

    package = types.ModuleType("byd_hv_box")
    package.__path__ = [str(COMPONENT)]
    sys.modules["byd_hv_box"] = package
    sensor = types.ModuleType("byd_hv_box.sensor")
    sensor.validate_connection = lambda *args: "ok"
    sys.modules["byd_hv_box.sensor"] = sensor
    spec = importlib.util.spec_from_file_location(
        "byd_hv_box.config_flow", COMPONENT / "config_flow.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


config_flow = _install_import_stubs()


def _field(schema, key):
    return next(marker for marker in schema.fields if marker.key == key)


def _entry():
    return SimpleNamespace(
        data={
            "host": "192.0.2.10",
            "username": "battery-user",
            "password": "stored-secret",
            "id_prefix": "original-id",
        }
    )


class PasswordFormTests(unittest.TestCase):
    def form_schema(self, step):
        flow = config_flow.BydHvBoxConfigFlow()
        flow.entry = _entry()
        if step == "reconfigure":
            result = asyncio.run(flow.async_step_reconfigure())
        else:
            result = asyncio.run(flow.async_step_reauth_confirm())
        schema = result["data_schema"]
        self.assertNotIn("stored-secret", repr(schema))
        password = _field(schema, "password")
        self.assertIs(password.default, MISSING)
        return schema

    def test_reconfigure_keeps_nonsecret_defaults_but_not_password(self):
        schema = self.form_schema("reconfigure")
        self.assertEqual(_field(schema, "host").default, "192.0.2.10")
        self.assertEqual(_field(schema, "username").default, "battery-user")
        self.assertIsInstance(_field(schema, "password"), Marker)

    def test_reauth_keeps_username_default_but_not_password(self):
        schema = self.form_schema("reauth")
        self.assertEqual(_field(schema, "username").default, "battery-user")
        self.assertIsInstance(_field(schema, "password"), Marker)

    def test_reconfigure_requires_and_saves_new_password(self):
        flow = config_flow.BydHvBoxConfigFlow()
        entry = _entry()
        flow.entry = entry

        class Hass:
            async def async_add_executor_job(self, function, *args):
                return function(*args)

        flow.hass = Hass()
        with mock.patch.object(config_flow, "validate_connection", return_value="ok"):
            result = asyncio.run(
                flow.async_step_reconfigure(
                    {
                        "host": entry.data["host"],
                        "username": "updated-user",
                        "password": "new-secret",
                    }
                )
            )

        self.assertEqual(result["data_updates"]["password"], "new-secret")
        self.assertEqual(result["data_updates"]["username"], "updated-user")
        self.assertEqual(result["data_updates"]["id_prefix"], "original-id")
        self.assertNotEqual(result["data_updates"]["password"], "")

    def test_reconfigure_does_not_replace_password_after_invalid_blank_submission(self):
        flow = config_flow.BydHvBoxConfigFlow()
        entry = _entry()
        flow.entry = entry

        class Hass:
            async def async_add_executor_job(self, function, *args):
                return function(*args)

        flow.hass = Hass()
        with mock.patch.object(
            config_flow, "validate_connection", return_value="invalid_auth"
        ):
            result = asyncio.run(
                flow.async_step_reconfigure(
                    {"host": entry.data["host"], "username": "battery-user", "password": ""}
                )
            )

        self.assertEqual(result["errors"]["base"], "invalid_auth")
        self.assertEqual(entry.data["password"], "stored-secret")

    def test_reauth_requires_and_saves_new_password(self):
        flow = config_flow.BydHvBoxConfigFlow()
        entry = _entry()
        flow.entry = entry

        class Hass:
            async def async_add_executor_job(self, function, *args):
                return function(*args)

        flow.hass = Hass()
        with mock.patch.object(config_flow, "validate_connection", return_value="ok"):
            result = asyncio.run(
                flow.async_step_reauth_confirm(
                    {"username": "updated-user", "password": "new-secret"}
                )
            )

        self.assertEqual(result["data_updates"]["password"], "new-secret")
        self.assertEqual(result["data_updates"]["username"], "updated-user")


if __name__ == "__main__":
    unittest.main()
