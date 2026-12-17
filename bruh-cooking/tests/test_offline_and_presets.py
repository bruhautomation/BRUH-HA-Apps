"""An offline appliance's entities, and the Preset select."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from .common import FakeSocket, call, csj, push
from .test_services import ask


async def _offline_for(hass: HomeAssistant, freezer, minutes: int) -> None:
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def test_offline_past_the_grace_is_a_problem_said_with_the_controls(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, freezer
) -> None:
    # Heard from idle, then the appliance drops off: no cook was open.
    await push(hass, socket, csj("STOPPED", 0), csj("OFFLINE", 0))
    await _offline_for(hass, freezer, 5)
    assert hass.states.get("binary_sensor.countertop_problem").state == "off"
    await _offline_for(hass, freezer, 6)
    problem = hass.states.get("binary_sensor.countertop_problem")
    assert problem.state == "on"
    assert problem.attributes["cause"] == "offline"
    assert problem.attributes["offline_reason"] and problem.attributes["offline_to_try"]

    # Offline is not a device error: Status says it, Error does not.
    assert hass.states.get("sensor.countertop_error").state == "none"
    assert "offline_reason" not in hass.states.get("sensor.countertop_error").attributes

    # The controls that are unavailable are named where they can be read.
    assert hass.states.get("switch.countertop_cook").state == STATE_UNAVAILABLE
    status = hass.states.get("sensor.countertop_status").attributes
    assert status["unavailable_controls"] == ["switch.countertop_cook", "button.countertop_continue"]
    assert status["unavailable_controls_reason"].startswith("Cook and Continue are unavailable")
    answer = (await ask(hass, "get_status", appliance="countertop"))["appliances"][0]
    assert answer["unavailable_controls"] == status["unavailable_controls"]

    # Back in contact, nothing of that remains.
    await push(hass, socket, csj("STOPPED", 0))
    assert hass.states.get("binary_sensor.countertop_problem").state == "off"
    assert "unavailable_controls" not in hass.states.get("sensor.countertop_status").attributes


async def test_a_preset_sets_the_next_cook_and_starts_nothing(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, client
) -> None:
    await push(hass, socket, csj("STOPPED", 0), csj("OFFLINE", 0))
    assert hass.states.get("number.countertop_cook_time").attributes["zero_minutes"]
    await call(hass, "select", "select_option", "select.countertop_preset", option="salmon")
    assert hass.states.get("select.countertop_preset").state == "salmon"
    assert float(hass.states.get("number.countertop_target_temperature").state) == 50
    assert float(hass.states.get("number.countertop_cook_time").state) == 45
    client.load_manual_recipe.assert_not_called()
    answer = (await ask(hass, "get_status", appliance="countertop"))["appliances"][0]
    assert answer["next_cook"]["matching_preset"] == "salmon"
    assert "number.countertop_cook_time" in answer["next_cook"]["set_by"]
    assert "Cook time" in answer["next_cook"]["summary"]

    # A setting changed by hand is no longer the preset.
    await call(hass, "number", "set_value", "number.countertop_cook_time", value=60)
    assert hass.states.get("select.countertop_preset").state == "unknown"


async def test_never_seen_online_gives_no_outage_length(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, freezer
) -> None:
    # Offline from the first report: when it went offline is not known, so the
    # start of watching is not presented as the start of the outage.
    await push(hass, socket, csj("OFFLINE", 0))
    await _offline_for(hass, freezer, 37 * 60 + 6)
    answer = (await ask(hass, "get_status", appliance="countertop"))["appliances"][0]
    assert answer["offline_since"] is None and answer["last_contact"] is None
    assert answer["not_seen_since"]
    assert "has not been seen since BRUH Cooking started watching for it" in answer["offline_reason"]
    assert "37 h" not in answer["offline_reason"] and " ago" not in answer["offline_reason"]
    for entity in ("sensor.countertop_status", "binary_sensor.countertop_problem"):
        attrs = hass.states.get(entity).attributes
        assert attrs["offline_since"] is None
        assert attrs["not_seen_since"] == answer["not_seen_since"]
        assert "has not been seen since BRUH Cooking started watching for it on " in attrs["offline_reason"]

    # Seen online, then gone: the real last-seen time, and how long.
    await push(hass, socket, csj("STOPPED", 0))
    seen = dt_util.now().isoformat(timespec="seconds")
    await push(hass, socket, csj("OFFLINE", 0))
    await _offline_for(hass, freezer, 90)
    answer = (await ask(hass, "get_status", appliance="countertop"))["appliances"][0]
    assert answer["offline_since"] == answer["last_contact"] == seen
    assert "not_seen_since" not in answer
    assert "has not been heard from for 1 h 30 min" in answer["offline_reason"]
    attrs = hass.states.get("sensor.countertop_status").attributes
    assert attrs["offline_since"] == seen and "not_seen_since" not in attrs
