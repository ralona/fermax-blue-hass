"""Entity IDs are English in any language; older Spanish IDs are renamed."""
from __future__ import annotations

from contextlib import ExitStack
import json
from pathlib import Path
from unittest.mock import patch

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.fermax_blue.const import DOMAIN
from custom_components.fermax_blue.entity import ENTITY_NAMES

from .test_call_control import FakeSession
from .test_push import MONITOR, _patches

TRANSLATIONS = Path(__file__).parent.parent / "custom_components" / "fermax_blue" / "translations"

ENGLISH_IDS = {
    "camera.a32_live_camera",
    "button.a32_answer_call",
    "button.a32_hang_up",
    "event.a32_doorbell",
    "image.a32_last_visitor",
    "number.a32_voice_volume_at_the_panel",
    "sensor.a32_transcript",
    "switch.a32_transcribe_calls",
    "switch.a32_enable_calls_in_home_assistant",
}


def _entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data={"email": "a@b.c", "password": "x"}, unique_id="a@b.c")
    entry.add_to_hass(hass)
    return entry


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    with ExitStack() as stack:
        for p in _patches(live=True):
            stack.enter_context(p)
        stack.enter_context(patch("custom_components.fermax_blue.streaming.FermaxStreamSession", FakeSession))
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)


def test_names_match_translations():
    """The English and Spanish names used for IDs are the translated names."""
    en = json.loads((TRANSLATIONS / "en.json").read_text())["entity"]
    es = json.loads((TRANSLATIONS / "es.json").read_text())["entity"]
    by_key = {k: (en[p][k]["name"], es[p][k]["name"]) for p in en for k in en[p]}
    assert by_key == ENTITY_NAMES


async def test_spanish_install_gets_english_ids(hass: HomeAssistant):
    hass.config.language = "es"
    entry = _entry(hass)
    await _setup(hass, entry)
    ids = {e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)}
    assert ENGLISH_IDS <= ids
    # The names shown stay in Spanish
    assert hass.states.get("camera.a32_live_camera").attributes["friendly_name"] == "A32 Cámara en directo"


async def test_old_spanish_ids_are_renamed_but_custom_ones_kept(hass: HomeAssistant):
    hass.config.language = "es"
    entry = _entry(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, f"{MONITOR}_A32")}, name="A32"
    )
    ent_reg = er.async_get(hass)
    old = {
        "camara": ("camera", "a32_camara_en_directo"),
        "descolgar": ("button", "a32_descolgar"),
        "timbre": ("event", "a32_timbre"),
        "silenciar": ("switch", "a32_silenciar_llamadas_en_home_assistant"),
        "volumen_placa": ("number", "a32_volumen_en_la_placa"),
        "colgar": ("button", "puerta_colgar"),  # changed by the user: stays
    }
    for suffix, (domain, object_id) in old.items():
        ent_reg.async_get_or_create(
            domain, DOMAIN, f"{entry.entry_id}_{MONITOR}_{suffix}",
            suggested_object_id=object_id, config_entry=entry, device_id=device.id,
        )

    await _setup(hass, entry)

    ids = {e.entity_id for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)}
    assert {
        "camera.a32_live_camera", "button.a32_answer_call", "event.a32_doorbell",
        "switch.a32_enable_calls_in_home_assistant", "number.a32_voice_volume_at_the_panel",
    } <= ids
    assert "button.puerta_colgar" in ids
    assert "button.a32_hang_up" not in ids
    assert not any(i.endswith(("camara_en_directo", "a32_descolgar", "a32_timbre")) for i in ids)


async def test_update_removes_mute_switch_and_hides_answer_once(hass: HomeAssistant):
    entry = _entry(hass)
    ent_reg = er.async_get(hass)
    for domain, suffix, object_id in (
        ("switch", "silenciar", "a32_mute_calls_in_home_assistant"),
        ("button", "descolgar", "a32_answer_call"),
        ("button", "colgar", "a32_hang_up"),
    ):
        ent_reg.async_get_or_create(
            domain, DOMAIN, f"{entry.entry_id}_{MONITOR}_{suffix}",
            suggested_object_id=object_id, config_entry=entry,
        )
    await _setup(hass, entry)

    assert entry.minor_version == 2
    assert ent_reg.async_get("switch.a32_mute_calls_in_home_assistant") is None
    assert hass.states.get("switch.a32_mute_calls_in_home_assistant") is None
    assert hass.states.get("switch.a32_enable_calls_in_home_assistant").state == "on"
    answer = ent_reg.async_get("button.a32_answer_call")
    assert answer.hidden_by is er.RegistryEntryHider.INTEGRATION
    assert hass.states.get("button.a32_answer_call") is not None  # still usable
    assert ent_reg.async_get("button.a32_hang_up").hidden_by is None

    # Shown again by the user: a restart does not hide it
    ent_reg.async_update_entity("button.a32_answer_call", hidden_by=None)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await _setup(hass, entry)
    assert ent_reg.async_get("button.a32_answer_call").hidden_by is None


async def test_new_install_hides_answer(hass: HomeAssistant):
    entry = _entry(hass)
    await _setup(hass, entry)
    ent_reg = er.async_get(hass)
    assert ent_reg.async_get("button.a32_answer_call").hidden_by is er.RegistryEntryHider.INTEGRATION
    assert ent_reg.async_get("button.a32_hang_up").hidden_by is None
