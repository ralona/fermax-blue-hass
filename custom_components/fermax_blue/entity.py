"""Shared helpers for Fermax Blue monitor entities."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.util import slugify

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

# Entity IDs are English whatever the language of Home Assistant, so examples
# and automations work everywhere; the names shown stay translated.
# translation_key -> (English name, Spanish name: what older versions made the ID from)
ENTITY_NAMES: dict[str, tuple[str, str]] = {
    "timbre": ("Doorbell", "Timbre"),
    "ultima_visita": ("Last visitor", "Última visita"),
    "activar_llamadas": ("Enable calls in Home Assistant", "Activar llamadas en Home Assistant"),
    "transcribir": ("Transcribe calls", "Transcribir llamadas"),
    "camara": ("Live camera", "Cámara en directo"),
    "descolgar": ("Answer call", "Descolgar"),
    "colgar": ("Hang up", "Colgar"),
    "volumen_placa": ("Voice volume at the panel", "Volumen en la placa"),
    "transcripcion": ("Transcript", "Transcripción"),
}
# unique_id ending -> translation_key
_UNIQUE_ID_KEYS: dict[str, str] = {
    "timbre": "timbre",
    "ultima_visita": "ultima_visita",
    "activar_llamadas": "activar_llamadas",
    "transcribir": "transcribir",
    "camara": "camara",
    "descolgar": "descolgar",
    "colgar": "colgar",
    "volumen_placa": "volumen_placa",
    "transcripcion": "transcripcion",
}


def english_entity_id(domain: str, monitor: dict[str, Any], key: str) -> str:
    """``camera.a32_live_camera`` for the live camera of monitor A32, in any language."""
    name = f"{monitor['device_name']} {ENTITY_NAMES[key][0]}"
    return f"{domain}.{slugify(name)}"


@callback
def async_migrate_entity_ids(hass: HomeAssistant, entry_id: str) -> None:
    """Rename the Spanish entity IDs made by older versions to the English ones.

    Only IDs still exactly as Home Assistant generated them are renamed: an ID
    the user changed is theirs, and so is an English ID already taken.
    """
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    for entry in er.async_entries_for_config_entry(ent_reg, entry_id):
        key = next(
            (k for end, k in _UNIQUE_ID_KEYS.items() if entry.unique_id.endswith(f"_{end}")),
            None,
        )
        device = dev_reg.async_get(entry.device_id) if entry.device_id else None
        if key is None or device is None:
            continue
        domain, object_id = entry.entity_id.split(".", 1)
        english, spanish = ENTITY_NAMES[key]
        for name in {n for n in (device.name, device.name_by_user) if n}:
            if object_id != slugify(f"{name} {spanish}"):
                continue
            new_id = f"{domain}.{slugify(f'{name} {english}')}"
            if new_id != entry.entity_id and ent_reg.async_get(new_id) is None:
                ent_reg.async_update_entity(entry.entity_id, new_entity_id=new_id)
                _LOGGER.info("Fermax Blue: entity %s renamed to %s", entry.entity_id, new_id)
            break


@callback
def async_migrate_call_entities(hass: HomeAssistant, entry_id: str) -> None:
    """Adapt the entities of installs older than 3.0.0-beta.5 (runs once).

    - The "mute calls" switch is removed. Its replacement means the opposite, so
      it has another ID: an automation that muted must not enable calls unnoticed.
    - The answer button is hidden: "Start talking" on the camera answers too. It
      still works in automations, and the user can show it again.
    """
    ent_reg = er.async_get(hass)
    for entry in er.async_entries_for_config_entry(ent_reg, entry_id):
        if entry.unique_id.endswith("_silenciar"):
            ent_reg.async_remove(entry.entity_id)
        elif entry.unique_id.endswith("_descolgar") and entry.hidden_by is None:
            ent_reg.async_update_entity(entry.entity_id, hidden_by=er.RegistryEntryHider.INTEGRATION)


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
