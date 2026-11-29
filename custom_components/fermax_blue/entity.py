"""Shared helpers for Fermax Blue monitor entities."""
from __future__ import annotations

from typing import Any

from homeassistant.helpers.entity import DeviceInfo

from .const import DOMAIN


def monitor_device_info(monitor: dict[str, Any], home_id: str) -> DeviceInfo:
    """Same device the door buttons use, so all entities group under one monitor."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{monitor['device_id']}_{monitor['device_name']}")},
        name=monitor["device_name"],
        manufacturer="Fermax",
        model="Blue Intercom",
        via_device=(DOMAIN, home_id),
    )
