"""SmartRemoter key fob presses replayed from captured hub traffic."""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from yolink_test_helpers import make_coordinator, make_device, make_device_id

from custom_components.yolocal.api.mqtt import DeviceEvent
from custom_components.yolocal.event import build_event_entities

CAPTURES = Path(__file__).resolve().parents[1] / "captures/devices/SmartRemoter-1"
PRESS_CAPTURES = [f"mqtt_{index:04d}.json" for index in range(1, 11)]

# The order the buttons were pressed during the capture.
CAPTURED_PRESSES = [
    (1, "short_press"),
    (1, "long_press"),
    (2, "short_press"),
    (2, "long_press"),
    (3, "short_press"),
    (3, "long_press"),
    (4, "short_press"),
    (4, "long_press"),
    (1, "short_press"),
    (1, "short_press"),
]


def load(name: str) -> dict:
    return json.loads((CAPTURES / name).read_text())


def set_now(monkeypatch, now: datetime) -> None:
    monkeypatch.setattr(
        "custom_components.yolocal.coordinator.dt_util.utcnow", lambda: now
    )
    monkeypatch.setattr(
        "custom_components.yolocal.coordinator.monotonic", lambda: now.timestamp()
    )


def sent_at(payload: dict) -> datetime:
    return datetime.fromtimestamp(payload["time"] / 1000, UTC)


def make_fob(model: str | None = "YS3604-UC"):
    """Return a coordinator, fob device, and listening button entities."""
    coordinator = make_coordinator()
    device = make_device(device_id="SmartRemoter-1", device_type="SmartRemoter", model=model)
    coordinator._devices[device.device_id] = device
    buttons = build_event_entities(coordinator, device)
    for button in buttons:
        asyncio.run(button.async_added_to_hass())
    return coordinator, device, buttons


def record_presses(coordinator, device) -> list[tuple[int, str]]:
    presses: list[tuple[int, str]] = []
    coordinator.register_button_press_listener(
        device.device_id, lambda button, kind: presses.append((button, kind))
    )
    return presses


def deliver(coordinator, monkeypatch, payload: dict, delay=timedelta(milliseconds=50)):
    set_now(monkeypatch, sent_at(payload) + delay)
    coordinator._on_device_event(DeviceEvent.from_payload(payload))


def captured_payload(name: str) -> dict:
    return load(name)["mqtt_payload"]


def test_only_captured_fob_models_get_button_events() -> None:
    """A YS3604 fob gets four buttons; uncaptured models and other devices none."""
    coordinator = make_coordinator()
    fob = make_device(device_id="fob", device_type="SmartRemoter", model="YS3604-UC")
    assert [entity.unique_id for entity in build_event_entities(coordinator, fob)] == [
        "fob_button_1",
        "fob_button_2",
        "fob_button_3",
        "fob_button_4",
    ]
    for device_type, model in (
        ("SmartRemoter", "YS3614-UC"),
        ("SmartRemoter", None),
        ("DoorSensor", "YS7704-UC"),
        ("GarageDoor", "YS4906-UC"),
    ):
        other = make_device(device_id=make_device_id(), device_type=device_type, model=model)
        assert build_event_entities(coordinator, other) == []


def test_captured_presses_decode_to_buttons_and_press_types(monkeypatch) -> None:
    """keyMask is one bit per button: 1, 2, 4, 8 are buttons 1 to 4."""
    coordinator, device, _buttons = make_fob()
    presses = record_presses(coordinator, device)
    for name in PRESS_CAPTURES:
        deliver(coordinator, monkeypatch, captured_payload(name))
    assert presses == CAPTURED_PRESSES


def test_each_button_entity_fires_only_its_own_presses(monkeypatch) -> None:
    """Every entity sees its own presses, including the quick double press."""
    coordinator, _device, buttons = make_fob()
    for name in PRESS_CAPTURES:
        deliver(coordinator, monkeypatch, captured_payload(name))
    fired = {
        button.unique_id: getattr(button, "triggered_events", []) for button in buttons
    }
    assert fired == {
        "SmartRemoter-1_button_1": [
            "short_press",
            "long_press",
            "short_press",
            "short_press",
        ],
        "SmartRemoter-1_button_2": ["short_press", "long_press"],
        "SmartRemoter-1_button_3": ["short_press", "long_press"],
        "SmartRemoter-1_button_4": ["short_press", "long_press"],
    }
    assert [button.state_writes for button in buttons] == [4, 2, 2, 2]


def test_press_updates_fob_state(monkeypatch) -> None:
    """A press still refreshes battery and contact like any other report."""
    coordinator, device, _buttons = make_fob()
    payload = captured_payload("mqtt_0001.json")
    deliver(coordinator, monkeypatch, payload)
    state = coordinator.get_state(device.device_id)
    assert state["state"]["battery"] == 4
    assert state["online"] is True
    assert state["lastContactAt"] == (sent_at(payload) + timedelta(milliseconds=50)).isoformat()


def test_copy_received_on_both_hub_interfaces_fires_once(monkeypatch) -> None:
    """The same press delivered twice (dual-host MQTT) is one press."""
    coordinator, device, _buttons = make_fob()
    presses = record_presses(coordinator, device)
    payload = captured_payload("mqtt_0001.json")
    deliver(coordinator, monkeypatch, payload)
    deliver(coordinator, monkeypatch, copy.deepcopy(payload))
    assert presses == [(1, "short_press")]


def test_replayed_press_after_restart_does_not_fire(monkeypatch) -> None:
    """A press already claimed in the contact ledger does not fire again."""
    coordinator, device, _buttons = make_fob()
    payload = captured_payload("mqtt_0001.json")
    deliver(coordinator, monkeypatch, payload)
    coordinator._recent_mqtt_events.clear()  # The short dedup window is in memory only.
    presses = record_presses(coordinator, device)
    deliver(coordinator, monkeypatch, payload)
    assert presses == []


def test_polled_state_never_fires_a_press(monkeypatch) -> None:
    """getState returns the last press minutes later; polling must not replay it."""
    coordinator, device, buttons = make_fob()
    presses = record_presses(coordinator, device)
    for name in ("http_initial.json", "http_poll_after_presses.json"):
        capture = load(name)
        set_now(monkeypatch, datetime.fromisoformat(capture["captured_at"]))

        async def get_state_with_retry(_device, data=capture["response"]["data"]):
            return copy.deepcopy(data)

        coordinator._async_get_state_with_retry = get_state_with_retry
        asyncio.run(coordinator._async_update_data())

    assert coordinator.get_state(device.device_id)["state"]["event"] == {
        "keyMask": 1,
        "type": "Press",
    }
    assert presses == []
    assert all(not getattr(button, "triggered_events", []) for button in buttons)


def test_late_press_updates_state_but_does_not_fire(monkeypatch, caplog) -> None:
    """A press delivered minutes late is contact evidence, not an instruction."""
    coordinator, device, _buttons = make_fob()
    presses = record_presses(coordinator, device)
    payload = captured_payload("mqtt_0001.json")
    deliver(coordinator, monkeypatch, payload, delay=timedelta(minutes=2))
    assert presses == []
    assert coordinator.get_state(device.device_id)["online"] is True
    assert "Ignoring button 1 short_press" in caplog.text

    deliver(
        coordinator,
        monkeypatch,
        captured_payload("mqtt_0002.json"),
        delay=timedelta(seconds=59),
    )
    assert presses == [(1, "long_press")]


@pytest.mark.parametrize(
    "press",
    [
        {"keyMask": 0, "type": "LongPress"},  # As getState reported before any press.
        {"keyMask": 3, "type": "Press"},
        {"keyMask": 16, "type": "Press"},
        {"keyMask": True, "type": "Press"},
        {"keyMask": "1", "type": "Press"},
        {"keyMask": 1, "type": "DoublePress"},
        {"keyMask": 1},
        None,
    ],
)
def test_unrecognized_presses_are_ignored(monkeypatch, press) -> None:
    """Only a known button bit with a known press type fires."""
    coordinator, device, _buttons = make_fob()
    presses = record_presses(coordinator, device)
    payload = captured_payload("mqtt_0001.json")
    if press is None:
        del payload["data"]["event"]
    else:
        payload["data"]["event"] = press
    deliver(coordinator, monkeypatch, payload)
    assert presses == []
    assert coordinator.get_state(device.device_id)["state"]["battery"] == 4


def test_other_fob_reports_do_not_fire(monkeypatch) -> None:
    """Only StatusChange is a press; another report carrying the last press is not."""
    coordinator, device, _buttons = make_fob()
    presses = record_presses(coordinator, device)
    payload = captured_payload("mqtt_0001.json")
    payload["event"] = "SmartRemoter.Report"
    deliver(coordinator, monkeypatch, payload)
    assert presses == []


def test_removed_button_stops_listening(monkeypatch) -> None:
    """Removing an entity unsubscribes it, and the last one clears the device."""
    coordinator, device, buttons = make_fob()
    first, *others = buttons
    asyncio.run(first.async_remove())
    deliver(coordinator, monkeypatch, captured_payload("mqtt_0001.json"))
    assert not getattr(first, "triggered_events", [])

    for button in others:
        asyncio.run(button.async_remove())
    assert device.device_id not in coordinator._button_press_listeners


def test_captured_device_list_reports_smart_remoter_type() -> None:
    """The hub lists the fob as type SmartRemoter."""
    capture = load("device_list.json")
    assert [entry["type"] for entry in capture["data"]["devices"]] == ["SmartRemoter"]
