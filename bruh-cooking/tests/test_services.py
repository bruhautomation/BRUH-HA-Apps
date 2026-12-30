"""The services brAIn calls: appliances by name, every answer in words, every refusal raised."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bruh_cooking.appliance import Kind
from custom_components.bruh_cooking.const import CONF_ALLOW_UNTESTED_CONTROL, DOMAIN
from custom_components.bruh_cooking.presets import BUILTIN_PRESETS, SHORT_COOK_BELOW_C

from .common import JOULE, OVEN, OVEN_IDLE, FakeSocket, call, csj, push, real_oven


async def ask(hass: HomeAssistant, service: str, **data: Any) -> dict[str, Any]:
    return await hass.services.async_call(DOMAIN, service, data, blocking=True, return_response=True)


async def test_status_names_every_appliance(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket
) -> None:
    await push(hass, socket, OVEN_IDLE, csj("ACTIVE", 3, timeRemaining=240, bathTemp=55.1))
    answer = await ask(hass, "get_status")
    by_name = {a["name"]: a for a in answer["appliances"]}
    assert set(by_name) == {"Countertop", "Kitchen Oven"}
    joule = by_name["Countertop"]
    assert (joule["kind"], joule["state"], joule["cooking"]) == ("sous_vide", "cooking", True)
    assert (joule["current_temperature"], joule["target_temperature"]) == (55.1, 56.0)
    assert joule["time_remaining_minutes"] == 4
    assert joule["control_allowed"] is True
    oven = by_name["Kitchen Oven"]
    assert (oven["kind"], oven["state"], oven["mode"]) == ("oven", "idle", "bake")
    assert oven["next_cook"]["mode"] == "bake"
    # One by name.
    answer = await ask(hass, "get_status", appliance="kitchen oven")
    assert [a["name"] for a in answer["appliances"]] == ["Kitchen Oven"]


async def test_the_name_a_person_gave_the_device_wins(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket
) -> None:
    registry = dr.async_get(hass)
    device = registry.async_get_device(identifiers={(DOMAIN, JOULE)})
    registry.async_update_device(device.id, name_by_user="Sous Vide")
    answer = await ask(hass, "get_status", appliance="sous vide")
    assert [a["name"] for a in answer["appliances"]] == ["Sous Vide"]
    # By device id and by serial too.
    for key in (device.id, JOULE):
        answer = await ask(hass, "get_status", appliance=key)
        assert answer["appliances"][0]["device_id"] == device.id


async def test_an_unknown_or_ambiguous_appliance_is_refused_with_the_names(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    with pytest.raises(ServiceValidationError) as err:
        await ask(hass, "stop", appliance="toaster")
    assert err.value.translation_key == "unknown_appliance"
    assert err.value.translation_placeholders["names"] == "Countertop, Kitchen Oven"
    # Two appliances and none named: which one?
    with pytest.raises(ServiceValidationError) as err:
        await ask(hass, "stop")
    assert err.value.translation_key == "which_appliance"


async def test_start_by_name_with_a_preset_and_an_override(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, client: MagicMock
) -> None:
    await push(hass, socket, OVEN_IDLE, csj("IDLE", 0, setPoint=None, cookId=None))
    answer = await ask(hass, "start", appliance="countertop", preset="steak_medium_rare")
    assert answer["started"] is True and answer["temperature"] == 56
    assert answer["duration_minutes"] == 90
    steps = client.load_manual_recipe.await_args.args[3]
    assert steps[0]["holdingTemperature"] == 56.0
    # Anything said beside the preset wins.
    answer = await ask(hass, "start", appliance="countertop", preset="Steak medium rare", temperature=54)
    assert client.load_manual_recipe.await_args.args[3][0]["holdingTemperature"] == 54.0
    # The oven waits for Start on its panel, and says so.
    answer = await ask(hass, "start", appliance="oven", mode="air_fry")
    assert answer["mode"] == "air_fry"
    assert "Start" in answer["message"]
    assert client.load_manual_recipe.await_args.args[0] == OVEN


async def test_start_refusals_raise(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, client: MagicMock
) -> None:
    await push(hass, socket, OVEN_IDLE, csj("IDLE", 0, setPoint=None, cookId=None))
    with pytest.raises(ServiceValidationError) as err:
        await ask(hass, "start", appliance="countertop", preset="no such thing")
    assert err.value.translation_key == "unknown_preset"
    with pytest.raises(ServiceValidationError) as err:
        await ask(hass, "start", appliance="countertop", preset="frozen_fries")
    assert err.value.translation_key == "preset_does_not_fit"
    with pytest.raises(ServiceValidationError) as err:
        await ask(hass, "start", appliance="countertop", mode="bake")
    assert err.value.translation_key == "mode_oven_only"
    # Already cooking: stop it first, rather than a second cook over the first.
    await push(hass, socket, csj("ACTIVE", 3, timeRemaining=240))
    with pytest.raises(ServiceValidationError) as err:
        await ask(hass, "start", appliance="countertop", temperature=60)
    assert err.value.translation_key == "already_cooking"
    client.load_manual_recipe.assert_not_awaited()


async def test_untested_models_stay_monitor_only(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, client: MagicMock
) -> None:
    from custom_components.bruh_cooking.appliance import MODELS

    MODELS_TESTED = MODELS["CSJ100"].tested
    try:
        object.__setattr__(MODELS["CSJ100"], "tested", False)
        await push(hass, socket, csj("IDLE", 0, setPoint=None, cookId=None))
        with pytest.raises(ServiceValidationError) as err:
            await ask(hass, "start", appliance="countertop", temperature=60)
        assert err.value.translation_key == "untested_control"
        hass.config_entries.async_update_entry(entry, options={CONF_ALLOW_UNTESTED_CONTROL: True})
        assert (await ask(hass, "start", appliance="countertop", temperature=60))["started"]
    finally:
        object.__setattr__(MODELS["CSJ100"], "tested", MODELS_TESTED)


async def test_stop_and_continue(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, client: MagicMock
) -> None:
    await push(hass, socket, csj("IDLE", 0, setPoint=None, cookId=None))
    answer = await ask(hass, "stop", appliance="countertop")
    assert answer["stopped"] is False
    client.stop_recipe.assert_not_awaited()
    with pytest.raises(ServiceValidationError) as err:
        await ask(hass, "continue_cook", appliance="countertop")
    assert err.value.translation_key == "nothing_to_continue"

    await push(hass, socket, csj("ACTIVE", 2))
    answer = await ask(hass, "continue_cook", appliance="countertop")
    assert answer["continued"] is True
    client.finish_wait.assert_awaited_once_with(JOULE, "CSJ100", {})
    answer = await ask(hass, "stop", appliance="countertop")
    assert answer["stopped"] is True
    assert client.stop_recipe.await_args.args == (JOULE, "CSJ100")


async def test_presets_are_the_ones_each_appliance_can_cook(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    answer = await ask(hass, "get_presets", appliance="countertop")
    ids = {p["id"] for p in answer["presets"]}
    assert "steak_medium_rare" in ids and "frozen_fries" not in ids
    every = await ask(hass, "get_presets")
    fries = next(p for p in every["presets"] if p["id"] == "frozen_fries")
    assert fries["fits"] == ["Kitchen Oven"] and fries["mode"] == "air_fry"


async def test_a_preset_that_does_not_pasteurize_says_so(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    answer = await ask(hass, "get_presets", appliance="countertop")
    notes = {p["id"]: p["note"] for p in answer["presets"]}
    raw = {
        p.id
        for p in BUILTIN_PRESETS
        if p.kind is Kind.SOUS_VIDE and p.settings["temperature_c"] < SHORT_COOK_BELOW_C
    }
    assert "steak_rare" in raw
    # At or above 54.5 °C, but not held long enough at the centre.
    raw |= {"steak_medium_rare", "white_fish", "shrimp"}
    assert {i for i, note in notes.items() if "does not pasteurize" in (note or "")} == raw


async def test_with_nothing_set_up_the_services_say_so(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await ask(hass, "get_status", appliance="countertop")
    assert err.value.translation_key == "no_appliances"
    assert await ask(hass, "get_status") == {"appliances": []}


async def test_an_offline_appliance_reports_no_temperatures(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket
) -> None:
    await push(hass, socket, OVEN_IDLE, csj("ACTIVE", 3, timeRemaining=240, bathTemp=55.1))
    answer = await ask(hass, "get_status", appliance="countertop")
    assert answer["appliances"][0]["current_temperature"] == 55.1
    # The last reading survives on the status object once the appliance drops off.
    entry.runtime_data.appliances[JOULE].status.online = False
    answer = await ask(hass, "get_status", appliance="countertop")
    offline = answer["appliances"][0]
    assert offline["online"] is False
    assert offline["current_temperature"] is None
    assert offline["time_remaining_minutes"] is None


async def test_the_registry_is_not_asked_by_identifiers(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Home Assistant deprecates the identifier lookup; lists of this entry's devices are stable."""

    def refuse(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("device_registry.async_get_device is deprecated")

    monkeypatch.setattr(dr.DeviceRegistry, "async_get_device", refuse)
    await push(hass, socket, OVEN_IDLE, csj("ACTIVE", 3, bathTemp=55.1))
    answer = await ask(hass, "get_status", appliance="countertop")
    assert answer["appliances"][0]["device_id"] is not None
    coordinator = entry.runtime_data
    coordinator._update_sw_version(coordinator.appliances[JOULE])


async def test_an_offline_appliance_says_how_long_and_why(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket
) -> None:
    await push(hass, socket, csj("ACTIVE", 3, bathTemp=55.1))
    answer = (await ask(hass, "get_status", appliance="countertop"))["appliances"][0]
    assert "offline_reason" not in answer and answer["last_contact"]

    # The cloud answers but the appliance does not.
    await push(hass, socket, csj("OFFLINE", 0))
    answer = (await ask(hass, "get_status", appliance="countertop"))["appliances"][0]
    assert answer["offline_cause"] == "device"
    assert answer["offline_reason"].startswith(
        "The appliance is not answering and has not been heard from for "
    )
    state = hass.states.get("sensor.countertop_status")
    assert state.state == "offline" and state.attributes["offline_cause"] == "device"

    # Breville refusing the sign-in is told apart.
    entry.runtime_data.auth_failed = True
    answer = (await ask(hass, "get_status", appliance="countertop"))["appliances"][0]
    assert answer["offline_cause"] == "sign_in"


async def test_an_online_appliance_is_never_reported_offline_for_a_sign_in_flag(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket
) -> None:
    await push(hass, socket, csj("ACTIVE", 3, bathTemp=55.1))
    entry.runtime_data.auth_failed = True
    answer = (await ask(hass, "get_status", appliance="countertop"))["appliances"][0]
    assert answer["online"] is True and "offline_reason" not in answer


async def test_stop_reaches_a_cook_an_error_stopped(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, client: MagicMock
) -> None:
    """A tipped or dry Joule, or an oven with an error, keeps its cook and may carry on."""
    await push(hass, socket, csj("ACTIVE", 3, timeRemaining=240), real_oven(1))
    await push(
        hass, socket, csj("ACTIVE", 3, errorState=1, eventReason=1),
        real_oven(2, errors=[{"code": 1, "ts": 1}]),
    )
    for name, switch in (("countertop", "switch.countertop_cook"), ("kitchen oven", "switch.kitchen_oven_cook")):
        described = (await ask(hass, "get_status", appliance=name))["appliances"][0]
        assert (described["state"], described["cooking"]) == ("error", True)
        # On, so the panel offers Stop and not Start.
        assert hass.states.get(switch).state == "on"
        with pytest.raises(ServiceValidationError) as err:
            await ask(hass, "start", appliance=name)
        assert err.value.translation_key == "already_cooking"
        with pytest.raises(ServiceValidationError):
            await call(hass, "switch", "turn_on", switch)
        client.load_manual_recipe.assert_not_awaited()
        client.stop_recipe.reset_mock()
        assert (await ask(hass, "stop", appliance=name))["stopped"] is True
        client.stop_recipe.assert_awaited_once()
    # An error with no cook on the appliance is not one.
    await push(
        hass, socket, csj("IDLE", 0, errorState=1, eventReason=1, cookId=None),
        real_oven(3, state="idle", errors=[{"code": 1, "ts": 1}]),
    )
    client.stop_recipe.reset_mock()
    for name in ("countertop", "kitchen oven"):
        assert (await ask(hass, "stop", appliance=name))["stopped"] is False
    client.stop_recipe.assert_not_awaited()
    assert hass.states.get("switch.countertop_cook").state == "off"


async def test_out_of_contact_nothing_starts_and_a_stop_says_what_it_could_not_do(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, client: MagicMock
) -> None:
    await push(hass, socket, csj("IDLE", 0, setPoint=None, cookId=None))
    await push(hass, socket, csj("OFFLINE", 0))
    with pytest.raises(ServiceValidationError) as err:
        await ask(hass, "start", appliance="countertop", temperature=60)
    assert err.value.translation_key == "cannot_start_offline"
    assert "plugged in" in str(err.value)
    client.load_manual_recipe.assert_not_awaited()
    answer = await ask(hass, "stop", appliance="countertop")
    assert answer["stopped"] is False
    assert answer["message"].endswith("No cook was running when it was last heard from.")

    # Cooking when contact went: somebody has to go and stop it.
    await push(hass, socket, csj("ACTIVE", 3, timeRemaining=240))
    await push(hass, socket, csj("OFFLINE", 0))
    with pytest.raises(ServiceValidationError) as err:
        await ask(hass, "stop", appliance="countertop")
    assert err.value.translation_key == "cannot_stop_offline"
    client.stop_recipe.assert_not_awaited()


async def test_with_the_live_connection_down_status_is_not_live_and_a_stop_is_still_sent(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, client: MagicMock
) -> None:
    await push(hass, socket, csj("ACTIVE", 1, bathTemp=30.0), real_oven(1))
    entry.runtime_data._set_connected(False)
    for described in (await ask(hass, "get_status"))["appliances"]:
        assert (described["state"], described["cooking"]) == ("offline", None)
        assert described["waiting_for_continue"] is False
        assert [described[key] for key in ("target_temperature", "preheat_percent", "ends_at")] == [None] * 3
        assert "started_at" in described["last_cook"]
    answer = await ask(hass, "stop", appliance="countertop")
    client.stop_recipe.assert_awaited_once()
    assert "cannot be seen" in answer["message"]


async def test_a_start_answers_with_what_was_sent(
    hass: HomeAssistant, entry: MockConfigEntry, socket: FakeSocket, client: MagicMock
) -> None:
    await push(hass, socket, OVEN_IDLE, csj("IDLE", 0, setPoint=None, cookId=None))

    async def start(**data: Any) -> tuple[Any, Any, str]:
        answer = await ask(hass, "start", appliance="oven", **data)
        steps = client.load_manual_recipe.await_args.args[3]
        phase = next(p for s in steps if s["stepType"] == "default" for p in s["phases"] if p.get("seconds"))
        assert answer["temperature"] == phase.get("temperatureCelsius")
        assert answer["duration_minutes"] * 60 == phase["seconds"]
        return answer["temperature"], answer["duration_minutes"], answer["message"]

    assert (await start(mode="roast", temperature=190, duration="00:50:00"))[2].endswith("before it heats.")
    temperature, minutes, message = await start(mode="air_fry", temperature=300, duration="01:30:00")
    assert (temperature, minutes) == (250, 60)
    assert "set to 250 °C" in message and "set to 1 h." in message
    temperature, minutes, message = await start(mode="slow_cook", level="low", duration="01:00:00")
    assert minutes == 240 and "set to 4 h." in message
    temperature, minutes, message = await start(mode="broil", temperature=200)
    assert temperature is None and "left out" in message
    # A Joule cook longer than the model allows is refused, as its temperature is.
    client.load_manual_recipe.reset_mock()
    with pytest.raises(HomeAssistantError) as err:
        await ask(hass, "start", appliance="countertop", temperature=60, duration="120:00:00")
    assert err.value.translation_key == "start_failed"
    client.load_manual_recipe.assert_not_awaited()
