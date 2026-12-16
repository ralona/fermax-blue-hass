"""Button platform for Fermax Blue integration."""
import logging
from typing import Any, Dict

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.exceptions import HomeAssistantError

from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, ENTITY_OPEN_DOOR, SIGNAL_LIVE
from .entity import english_entity_id, monitor_device_info
from .fermax_integration import FermaxBlueIntegration

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Fermax Blue button entities based on a config entry."""
    coordinator = hass.data[DOMAIN][config_entry.entry_id]
    integration: FermaxBlueIntegration = coordinator.integration
    
    entities = []
    
    # Get door devices and create button entities
    door_devices = integration.get_door_devices()
    home_info = integration.get_home_info()
    
    for door in door_devices:
        entities.append(
            FermaxBlueDoorButton(
                integration=integration,
                door_data=door,
                home_info=home_info,
                config_entry=config_entry,
            )
        )
    
    listener = hass.data[DOMAIN].get(f"{config_entry.entry_id}_push")
    controls = listener.controls if listener else {}
    for door in entities:
        door._control = controls.get(door._door_data["device_id"])
    home_id = home_info.get("id", "unknown")
    for monitor in integration.get_monitors():
        if control := controls.get(monitor["device_id"]):
            entities.append(FermaxAnswerButton(config_entry, control, monitor, home_id))
            entities.append(FermaxHangUpButton(config_entry, control, monitor, home_id))

    async_add_entities(entities)


class FermaxBlueDoorButton(ButtonEntity):
    """Fermax Blue door button entity."""

    def __init__(
        self,
        integration: FermaxBlueIntegration,
        door_data: Dict[str, Any],
        home_info: Dict[str, Any],
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the button entity."""
        self._integration = integration
        self._door_data = door_data
        self._home_info = home_info
        self._config_entry = config_entry
        self._control = None  # FermaxCallControl of the monitor, set at setup
        
        # Entity attributes
        self._attr_name = f"{door_data['name']} {ENTITY_OPEN_DOOR}"
        self._attr_unique_id = f"{config_entry.entry_id}_{door_data['id']}_open"
        self._attr_icon = "mdi:door-open"
        
        # Device info - usar el device_name para el dispositivo
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{door_data['device_id']}_{door_data.get('device_name', 'Telefonillo')}")},
            name=door_data.get("device_name", "Telefonillo"),
            manufacturer="Fermax",
            model="Blue Intercom",
        )

    async def async_press(self) -> None:
        """Handle the button press."""
        try:
            # Access ID is already an AccessId object in door_data
            access_id = self._door_data["access_id"]
            
            _LOGGER.debug(f"Attempting to open door {self._door_data['name']}")
            
            success = False
            context = self._control.incall_context() if self._control else None
            if context:
                # In a call the panel only obeys the in-call order (it opens the calling door)
                success = await self._integration.open_door_incall(**context)
            if not success:
                success = await self._integration.open_door(
                    device_id=self._door_data["device_id"],
                    access_id=access_id,
                )
            
            if success:
                _LOGGER.info(f"Door {self._door_data['name']} opened successfully")
            else:
                _LOGGER.error(f"Failed to open door {self._door_data['name']} - API returned failure")
                raise HomeAssistantError(
                    f"No se pudo abrir la puerta {self._door_data['name']}. "
                    f"Por favor, verifique la conexión con el servidor Fermax."
                )
                
        except HomeAssistantError:
            raise
        except Exception as err:
            _LOGGER.error(f"Error opening door {self._door_data['name']}: {type(err).__name__}: {err}")
            
            # Provide user-friendly error messages
            if "auth" in str(err).lower():
                raise HomeAssistantError(
                    f"Error de autenticación al abrir la puerta. "
                    f"Por favor, reconfigure la integración con sus credenciales."
                )
            elif "timeout" in str(err).lower():
                raise HomeAssistantError(
                    f"Tiempo de espera agotado al intentar abrir la puerta. "
                    f"Verifique su conexión a internet."
                )
            elif "connect" in str(err).lower():
                raise HomeAssistantError(
                    f"No se pudo conectar con el servidor Fermax. "
                    f"Verifique su conexión a internet o intente más tarde."
                )
            else:
                raise HomeAssistantError(f"Error al abrir la puerta: {err}")

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        return self._integration.access_token is not None

class _CallButton(ButtonEntity):
    """Base of the call buttons of a monitor."""

    _attr_has_entity_name = True

    def __init__(self, entry: ConfigEntry, control: Any, monitor: Dict[str, Any], home_id: str) -> None:
        self._control = control
        self._attr_unique_id = f"{entry.entry_id}_{monitor['device_id']}_{self._attr_translation_key}"
        self.entity_id = english_entity_id("button", monitor, self._attr_translation_key)
        self._attr_device_info = monitor_device_info(monitor, home_id)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_LIVE}_{self._control.entry_id}_{self._control.device_id}",
                self.async_write_ha_state,
            )
        )

    @property
    def available(self) -> bool:
        return self._control.available


class FermaxAnswerButton(_CallButton):
    """Answer the ringing call from Home Assistant (the monitor and phones stop ringing).

    Talk through the camera; without a microphone the visitor hears silence.
    Hidden by default: "Start talking" on the camera answers too. For automations.
    """

    _attr_translation_key = "descolgar"
    _attr_icon = "mdi:phone-in-talk"
    _attr_entity_registry_visible_default = False

    async def async_press(self) -> None:
        if not await self._control.answer():
            raise HomeAssistantError("No hay ninguna llamada sonando que descolgar")


class FermaxHangUpButton(_CallButton):
    """Leave the call: an answered call ends for everyone, a watched one keeps ringing."""

    _attr_translation_key = "colgar"
    _attr_icon = "mdi:phone-hangup"

    async def async_press(self) -> None:
        await self._control.stop_stream()
