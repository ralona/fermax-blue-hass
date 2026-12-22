# Fermax Blue Home Assistant Integration

A custom Home Assistant integration for controlling Fermax Blue intercom doors through their API.

## Features

- **Easy Configuration**: Simple email/password setup through Home Assistant UI
- **Device Discovery**: Automatically discovers your home and door devices
- **Door Control**: Individual button entities for each door with "Open Door" action
- **Real-time Doorbell**: Event entity fired the moment someone rings, with the door (exterior/interior)
- **Visitor Photo**: Image entity with a frame of the live video, ~3-4 s after the ring
- **Mute Calls**: Switch to stop calls reaching Home Assistant (e.g. at night)
- **Marketplace Compatible**: Can be installed and updated through the Home Assistant Marketplace (formerly HACS)

## Installation

### Marketplace (Recommended)

Since Home Assistant **2026.11**, HACS is built into Home Assistant and is called the **Marketplace**. There is nothing to install first. If you used HACS, Home Assistant moves what you had installed, this integration included, to the Marketplace by itself.

This integration is not in the Marketplace catalog, so you add it from its link. For that, the Marketplace asks you to connect a (free) GitHub account the first time.

[![Open this repository in the Marketplace of your Home Assistant.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=ralona&repository=fermax-blue-hass&category=integration)

Use the button above, or do it by hand:

1. Go to **Settings** → **Marketplace** (administrators only). The first time, read and accept the warning about community content.
2. In the top right corner, select **Add from link**
3. In **GitHub link**, enter `https://github.com/ralona/fermax-blue-hass` and select **Add**. If it asks you to connect GitHub, follow the steps on the screen. If it asks for the **Type**, choose **Integration**.
4. Open **Fermax Blue** in the list (the one from `ralona/fermax-blue-hass`: the catalog has another project with a similar name), select **Install**, check the version and select **Install** again
5. If Home Assistant asks for a restart (**Settings** → **System** → **Repairs**), restart it
6. Continue with [Configuration](#configuration)

**Updates** appear in **Settings** → **Updates**. Restart Home Assistant after each one.

**Pre-releases (betas):** the Marketplace only offers stable versions by default. To install a beta, open the page of the repository, select the three dots menu → **Install another version** and choose it. To also be offered new betas as updates, go to **Settings** → **Devices & services** → **Marketplace** → **Fermax Blue**, enable the **Pre-release** entity (it is disabled by default) and turn it on.

### HACS (Home Assistant 2026.10 or older)

The Marketplace does not exist in these versions; use [HACS](https://hacs.xyz/):

1. Open HACS, click the three dots in the top right corner and select **Custom repositories**
2. Add `https://github.com/ralona/fermax-blue-hass` with the type **Integration**
3. Search for "Fermax Blue" in HACS, open it and click **Download**
4. Restart Home Assistant

### Manual Installation

1. Download the latest release from GitHub
2. Extract the files
3. Copy the `custom_components/fermax_blue` folder to your Home Assistant's `custom_components` directory
4. Restart Home Assistant

## Configuration

1. In Home Assistant, go to **Settings** → **Devices & Services**
2. Click **Add Integration**
3. Search for "Fermax Blue"
4. Enter your Fermax Blue app credentials:
   - **Email**: Your Fermax Blue account email
   - **Password**: Your Fermax Blue account password
5. Click **Submit**

The integration will automatically discover your home and door devices.

## Usage

After configuration, you will see:

- **Home Device**: Your main dwelling/home
- **Door Devices**: Individual devices for each door/access point
- **Button Entities**: "Open Door" buttons for each door

### Using the Door Buttons

- In the Home Assistant UI, you can press the "Open Door" button for any door
- Buttons can be used in automations and scripts
- Each button press will authenticate with Fermax Blue and open the specified door

### Example Automation

```yaml
automation:
  - alias: "Open Main Door at 8 AM"
    trigger:
      - platform: time
        at: "08:00:00"
    action:
      - service: button.press
        target:
          entity_id: button.main_door_open_door
```

### Doorbell entities (v2.2.0+)

Each monitor gets these entities (IDs shown for an English install with a monitor named `A32`; in Spanish they are `event.a32_timbre`, `image.a32_ultima_visita`…):

| Entity | What it does |
|---|---|
| `event.a32_doorbell` | Fires **the moment someone rings** (`ring`) and when the call ends (`fin_llamada`). Attributes: `puerta` (door name, e.g. Exterior/Interior), `clave_puerta` (door key: `GENERAL`, `ZERO`…), `id_llamada` and, on `fin_llamada`, `perdida` (missed). |
| `image.a32_last_visitor` | Photo of the visitor taken from the **live video while it rings** (~3-4 s after the ring). Attributes: `puerta`, `origen` (`directo` or `registro`), `segundos_tras_timbre`. |
| `switch.a32_mute_calls_in_home_assistant` | Stops calls reaching Home Assistant (e.g. at night). The monitor and phones keep ringing. |
| `button.a32_<door>_open_door` | Opens that door. |

### Example: doorbell notification with photo and "Open door" button

Sends a notification to your phone **as soon as someone rings**, with the door they are calling from, updates it with the photo a few seconds later (without ringing again), and adds a button that opens **the door that is ringing**.

1. Go to **Settings → Automations & Scenes → Create automation → ⋮ → Edit in YAML** and paste the automation below.
2. Replace `notify.mobile_app_my_phone` with your phone's notify action (**Developer tools → Actions**, search `notify.mobile_app`).
3. Check the entity IDs of your monitor and doors (**Settings → Devices & services → Fermax Blue**) and adapt the `doors` map: each `AccessDoorKey` (`GENERAL`, `ZERO`…) points to the button of that door.

```yaml
alias: "Doorbell: notification with photo and open door"
mode: parallel
triggers:
  - trigger: state
    entity_id: event.a32_doorbell
    not_from: unavailable
    id: ring
  - trigger: event
    event_type: mobile_app_notification_action
    id: open
actions:
  - choose:
      # 1) Someone rings: notify at once, then add the photo
      - conditions:
          - condition: trigger
            id: ring
          - condition: template
            value_template: "{{ trigger.to_state.attributes.event_type == 'ring' }}"
        sequence:
          - variables:
              doors:  # AccessDoorKey -> button that opens that door
                GENERAL: button.a32_exterior_open_door
                ZERO: button.a32_interior_open_door
              started: "{{ now().timestamp() }}"
              door: "{{ trigger.to_state.attributes.puerta | default('unknown') }}"
              button: "{{ doors.get(trigger.to_state.attributes.clave_puerta, '') }}"
              title: "🔔 Someone at the {{ door | lower }} door"
              message: "{{ now().strftime('%H:%M:%S') }}"
              buttons: >-
                {{ [{'action': 'FERMAX_OPEN:' ~ button, 'title': 'Open ' ~ (door | lower)}]
                   if button else [] }}
          - action: notify.mobile_app_my_phone
            data:
              title: "{{ title }}"
              message: "{{ message }}"
              data:
                tag: fermax_a32
                channel: Doorbell
                importance: high
                priority: high
                ttl: 0
                actions: "{{ buttons }}"
          # Wait for the photo of this call (live video, ~3-4 s)
          - wait_template: >-
              {{ states('image.a32_last_visitor') not in ['unknown', 'unavailable']
                 and as_timestamp(states('image.a32_last_visitor'), 0) > started | float - 10 }}
            timeout: 45
            continue_on_timeout: false
          - action: notify.mobile_app_my_phone
            data:
              title: "{{ title }}"
              message: "{{ message }}"
              data:
                tag: fermax_a32  # same tag: replaces the first notification
                channel: Doorbell
                importance: high
                priority: high
                ttl: 0
                alert_once: true  # do not ring again
                actions: "{{ buttons }}"
                image: "/api/image_proxy/image.a32_last_visitor?t={{ now().timestamp() | int }}"

      # 2) "Open" pressed in the notification: open that door
      - conditions:
          - condition: trigger
            id: open
          - condition: template  # only these buttons can be pressed
            value_template: >-
              {{ trigger.event.data.action in [
                   'FERMAX_OPEN:button.a32_exterior_open_door',
                   'FERMAX_OPEN:button.a32_interior_open_door'] }}
        sequence:
          - variables:
              button: "{{ trigger.event.data.action.split(':', 1)[1] }}"
          - action: button.press
            target:
              entity_id: "{{ button }}"
          - action: notify.mobile_app_my_phone
            data:
              title: "🚪 Door opened"
              message: "{{ state_attr(button, 'friendly_name') }} · {{ now().strftime('%H:%M:%S') }}"
              data:
                tag: fermax_a32
                channel: Doorbell
                alert_once: true
```

Notes:
- **Several monitors:** add their `event.*_doorbell` to the trigger and use `{{ trigger.entity_id }}` to pick the matching image, buttons and `tag`.
- **Security:** the allow-list in the second branch means the notification can only press the door buttons you list there.
- **Lock screen:** Android lets you press notification buttons on the lock screen. If you prefer to unlock first, set it on the notification channel (*Doorbell*) in Android settings.
- The photo arrives ~3-4 s after the ring. If live video is not available on your system, it arrives when the call ends (the integration falls back to the call log photo).

> Tip: configure the integration with a **guest user** of your installation, since Home Assistant becomes one more push destination of that user.

## Device Structure

The integration creates the following device hierarchy with enhanced naming (v2.0.0+):

```
Fermax Blue Home
├── Telefonillo Casa 1 (Device)
│   ├── Telefonillo Casa 1 Portal Open Door (Button)
│   └── Telefonillo Casa 1 Garaje Open Door (Button)
└── Telefonillo Casa 2 (Device)
    ├── Telefonillo Casa 2 Exterior Open Door (Button)
    └── Telefonillo Casa 2 Portero Open Door (Button)
```

### Enhanced Device Naming (v2.0.0)

- **Device Names**: Each intercom/telefonillo is identified by its configured name
- **Button Names**: Format is "Device Name Door Name Open Door" 
- **Multi-Building Support**: Perfect for users with multiple properties or intercoms
- **Clear Identification**: Easy to distinguish between different locations

## Troubleshooting

### Authentication Issues

- Verify your email and password are correct
- Check that your Fermax Blue account is active
- Ensure you have proper permissions to control the doors

### Connection Problems

- Check your internet connection
- Verify that Fermax Blue services are operational
- Look at Home Assistant logs for detailed error messages

### Device Not Appearing

- Restart the integration: **Settings** → **Devices & Services** → **Fermax Blue** → **⋮** → **Reload**
- Check logs for API errors
- Verify your account has access to the devices

## API Information

This integration uses the Fermax Blue API to:
- Authenticate with your account credentials
- Discover available devices and doors
- Send door open commands

API calls are made over HTTPS and include proper authentication tokens.

## Support

For issues and feature requests, please visit the [GitHub Issues](https://github.com/ralona/fermax-blue-hass/issues) page.

## Buy Me a Coffee

If you find this integration useful and want to support its development, you can buy me a coffee!

[![Buy Me A Coffee](https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png)](https://www.buymeacoffee.com/ralona)

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

## Credits

Based on the excellent work by [marcosav](https://github.com/marcosav/fermax-blue-intercom) for understanding the Fermax Blue API.