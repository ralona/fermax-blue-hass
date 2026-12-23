# Fermax Blue Home Assistant Integration

A custom Home Assistant integration for controlling Fermax Blue intercom doors through their API.

## Features

- **Easy Configuration**: Simple email/password setup through Home Assistant UI
- **Device Discovery**: Automatically discovers your home and door devices
- **Door Control**: Individual button entities for each door with "Open Door" action
- **Real-time Doorbell**: Event entity fired the moment someone rings, with the door (exterior/interior)
- **Visitor Photo**: Image entity with a frame of the live video, ~3-4 s after the ring
- **Enable Calls**: Switch to choose whether calls reach Home Assistant (e.g. off at night)
- **Calls in Home Assistant** (v3.0.0+): watch the panel live, answer, talk and hang up from Home Assistant, like a phone call
- **Voice messages**: play an audio file through the panel speaker (e.g. "Who is it?"), with adjustable volume
- **Transcription**: what the visitor says, as text, using the speech-to-text engine of your Assist pipeline
- **Marketplace Compatible**: Can be installed and updated through the Home Assistant Marketplace (formerly HACS)

## What's New in 3.0.0

> 3.0.0 is still in beta. The latest stable version is 2.2.2.

- **Answer the doorbell from Home Assistant**: see the visitor live, talk, open the door and hang up
- **Voice messages**: the panel says a text or plays an audio file, also from automations
- **Transcription** of what the visitor says
- **Check your automations if you come from 2.2.x**: entity IDs are now in English, and **Enable calls** replaces **Mute calls** and works the other way round

[Full 3.0.0 changelog](changelogs/3.0.0.md) · [All versions](CHANGELOG.md)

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

> Tip: configure the integration with a **guest user** of your installation, since Home Assistant becomes one more push destination of that user.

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

### Doorbell entities

Each monitor gets these entities (IDs shown for a monitor named `A32`). The IDs are in English whatever the language of Home Assistant, so automations work the same everywhere; the names you see are translated.

| Entity | What it does |
|---|---|
| `event.a32_doorbell` | Fires **the moment someone rings** (`ring`) and when the call ends (`fin_llamada`). Attributes: `puerta` (door name, e.g. Exterior/Interior), `clave_puerta` (door key: `GENERAL`, `ZERO`…), `id_llamada` and, on `fin_llamada`, `perdida` (missed). |
| `image.a32_last_visitor` | Photo of the visitor taken from the **live video while it rings** (~3-4 s after the ring). Attributes: `puerta`, `origen` (`directo` or `registro`), `segundos_tras_timbre`. |
| `switch.a32_enable_calls_in_home_assistant` | On: calls reach Home Assistant. Turn it off to stop them (e.g. at night); the monitor and phones keep ringing. Each monitor has its own switch: with two intercoms, turn it off only for the one you do not want notifications from. |
| `binary_sensor.fermax_blue_doorbell_connection` | On while Home Assistant is connected to the service that delivers the calls (one per account, not per monitor). See [Doorbell Stops Working](#doorbell-stops-working). |
| `button.a32_<door>_open_door` | Opens that door. During a call answered in Home Assistant it opens the door of that call. |

### Calls in Home Assistant (v3.0.0+)

Home Assistant can take the doorbell call like the Fermax app does: see the visitor, answer, talk, open the door and hang up.

> [!IMPORTANT]
> **To talk from the camera you must turn on a Home Assistant preview (beta) feature.** It is off by default: go to **Settings → System → Labs** and turn on **Two-way audio** (Home Assistant 2026.12 or later). Without it there is no **Start talking** button. Home Assistant says it is still in development and may change. It also needs HTTPS: see [Requirements](#call-requirements).
>
> You do not need it to see and hear the panel, or for the `fermax_blue.say` and `fermax_blue.send_audio` actions.

| Entity | What it does |
|---|---|
| `camera.a32_live_camera` | Live video and audio of the panel. Opening it while it rings shows the visitor; opening it when nobody rings wakes the panel (like "auto-on" in the app). With two-way audio on, the **Start talking** button answers the call. Attributes: `sonando` (a call is ringing), `descolgada` (answered by Home Assistant), `mirando` (somebody has the camera open). |
| `button.a32_hang_up` | Ends the call. Closing the camera also ends it, 5 s after the last viewer closes it. |
| `number.a32_voice_volume_at_the_panel` | Gain (0-18 dB, default 9) for what Home Assistant says through the panel speaker. A limiter avoids distortion. |
| `switch.a32_transcribe_calls` | Transcribes what the visitor says in calls answered by Home Assistant (off by default). |
| `sensor.a32_transcript` | Last sentence of the visitor; attribute `conversacion` has the whole call. Each sentence also fires the `fermax_blue_transcription` event. |

Action **`fermax_blue.send_audio`** (target: the camera, field `file`) answers the call if needed and plays an audio file through the panel speaker, e.g. a recorded "Who is it?". The file must be in a folder Home Assistant may read (`/media`, or `allowlist_external_dirs`).

Action **`fermax_blue.say`** (target: the camera, field `message`) does the same with a text: Home Assistant's text-to-speech turns it into voice, by default with the voice of your preferred voice assistant (Settings → Voice assistants); `tts_entity` and `language` choose another one. The panel speaker opens about 3 s after answering, so the message starts then. The action ends when the message **starts**: to hang up afterwards, wait for as long as it lasts and then press `button.a32_hang_up` (otherwise the call stays open until the conversation times out, ~90 s).

```yaml
action: fermax_blue.say
target:
  entity_id: camera.a32_live_camera
data:
  message: "Please leave it in the mailbox. Thank you."
```

Closing the camera leaves the call: 5 s after the last viewer closes it, Home Assistant leaves the room (an answered call is hung up), instead of staying until the ring or the conversation times out.

#### Call requirements

- **go2rtc** (included in Home Assistant with `default_config`), for the live video in the browser and the app.
- **Talking from the camera:** Home Assistant **2026.12+** with **Settings → System → Labs → Two-way audio** turned on, and Home Assistant opened over **HTTPS** (browsers and the apps only give the microphone to secure connections; Home Assistant Cloud or your own certificate both work). A local `http://` address is not enough, also in the app at home: see [Cannot talk to the panel](#cannot-talk-to-the-panel-no-start-talking-button-or-a-microphone-error).
- **Transcription:** a speech-to-text engine in your preferred Assist pipeline (**Settings → Voice assistants**), e.g. Home Assistant Cloud or Whisper. Tell visitors their voice may be transcribed where the law requires it.

Notes:
- Only calls answered by Home Assistant can be transcribed: the panel sends its audio only to the device that answers.

## Interesting Automations

Ready to copy, each one on its own page. Start with the doorbell notification: most of the others build on it.

| Automation | What it does | What you need besides this integration |
|---|---|---|
| 🔔 [Doorbell notification](examples/doorbell-notification.md) | Photo of the visitor on your phone, with buttons to answer, open the door or type a reply that the panel says aloud | The Home Assistant app on your phone, and a text-to-speech voice for the replies |
| 📦 [Reply when nobody is home](examples/nobody-home-reply.md) | Answers, asks to leave the parcel and hangs up | A text-to-speech voice |
| 🗣️ [Ask who it is](examples/ask-who-it-is.md) | The panel asks, and what the visitor says appears in the notification | A text-to-speech voice and a speech-to-text engine |
| 🤖 [Describe the visitor with AI](examples/describe-visitor-ai.md) | Says who is there and if they bring a parcel; it can tell the courier where to leave it | An AI integration that accepts images |
| 🔍 [Detect objects without a cloud](examples/detect-objects.md) | Adds, for example, "1 person, 1 parcel" to the notification | An object detector of your own |
| 🙂 [Recognise faces](examples/recognise-faces.md) | Adds the name of the visitor; it can also open the door and welcome them | DeepFace in Docker |

The last three share a [small setup](examples/photo-examples-setup.md).

## Device Structure

The integration creates the following device hierarchy with these names:

```
Fermax Blue Home
├── Telefonillo Casa 1 (Device)
│   ├── Telefonillo Casa 1 Portal Open Door (Button)
│   └── Telefonillo Casa 1 Garaje Open Door (Button)
└── Telefonillo Casa 2 (Device)
    ├── Telefonillo Casa 2 Exterior Open Door (Button)
    └── Telefonillo Casa 2 Portero Open Door (Button)
```

### Device Naming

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

### Doorbell Stops Working

Calls arrive through a permanent connection to Google's push service. If it goes down and does not come back by itself, the integration connects again after 2 minutes, then with longer waits (up to 5 minutes) while it keeps failing.

`binary_sensor.fermax_blue_doorbell_connection` shows whether it is connected, and its attribute `reconexiones` how many times the integration had to bring it back since it was loaded. To get a notice when it stays down:

```yaml
alias: Doorbell connection lost
triggers:
  - trigger: state
    entity_id: binary_sensor.fermax_blue_doorbell_connection
    to: "off"
    for: "00:15:00"
actions:
  - action: notify.mobile_app_your_phone
    data:
      message: "Home Assistant has not been receiving doorbell calls for 15 minutes."
```

The sensor watches the connection, not Fermax: if it is on and rings do not arrive, check `switch.*_enable_calls_in_home_assistant`.

### Cannot Talk to the Panel (no "Start talking" button, or a microphone error)

Browsers and the Home Assistant apps only give the microphone to pages opened over **HTTPS**. Seeing and hearing the panel works over plain HTTP; talking does not. A common case: at home Home Assistant is opened at `http://192.168.x.x:8123`, and the camera shows *"Your browser blocks the microphone because your connection to Home Assistant is not secured using HTTPS"*.

1. Check that **Settings → System → Labs → Two-way audio** is on (Home Assistant 2026.12+). Without it there is no talk button at all.
2. Open Home Assistant over HTTPS:
   - **Home Assistant Cloud (Nabu Casa):** use your remote URL (`https://….ui.nabu.casa`), also at home.
   - **Your own certificate** (Let's Encrypt, a reverse proxy…): use that `https://` address.
3. **Companion app:** at home the app usually switches to the internal URL of the server, which is often `http://`. In the app go to **Settings → Companion app → (your server)** and either set the internal URL to an `https://` address or remove it (and its home Wi-Fi networks), so the app always uses the HTTPS one.
4. Allow the microphone for the browser or the app when asked (or in the phone settings, if you denied it before).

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

This integration stands on the work of these projects. Thank you!

| Project | What it gave this integration |
|---|---|
| [marcosav/fermax-blue-intercom](https://github.com/marcosav/fermax-blue-intercom) | How the Fermax Blue API works: sign-in, devices and opening doors. |
| [bvis/fermax-blue-hass](https://github.com/bvis/fermax-blue-hass) | The live call: video, audio, talk-back and answering through the Fermax signaling server. `streaming.py` and `webrtc_bridge.py` are adapted from it (MIT, see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)). |
| [sdb9696/firebase-messaging](https://github.com/sdb9696/firebase-messaging) | Receiving the doorbell push notifications in real time. |
| [aiortc/aiortc](https://github.com/aiortc/aiortc) | WebRTC in Python: the audio and video of the call. |
| [skymaze/pymediasoup](https://github.com/skymaze/pymediasoup) | The mediasoup client used to join the Fermax video room. |
| [miguelgrinberg/python-socketio](https://github.com/miguelgrinberg/python-socketio) | The connection to the Fermax signaling server. |