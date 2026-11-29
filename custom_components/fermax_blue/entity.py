"""Shared helpers for Fermax Blue monitor entities."""
from __future__ import annotations

from typing import Any

from homeassistant.helpers.entity import DeviceInfo

from .const import DOMAIN


def monitor_device_info(monitor: dict[str, Any], home_id: str) -> DeviceInfo:
    """Same device the door buttons use, so all entities group under one monitor.

    No `via_device`: Home Assistant deprecated it (removal in 2027.8) and it already
    raises when an entity is added outside the integration frame (update_before_add).
    """
    return DeviceInfo(
        identifiers={(DOMAIN, f"{monitor['device_id']}_{monitor['device_name']}")},
        name=monitor["device_name"],
        manufacturer="Fermax",
        model="Blue Intercom",
    )
