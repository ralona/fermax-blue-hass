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

### Example: doorbell notification with photo, "Answer" and "Open door" buttons

Sends a notification to your phone **as soon as someone rings**, with the door they are calling from, updates it with the photo a few seconds later (without ringing again), and adds two buttons:

- **📞 Answer**: opens Home Assistant on the live camera of the panel. Press **Start talking** and the call is answered: you see and hear the visitor and they hear you, like a phone call. End it with **Hang up** (`button.a32_hang_up`). Needs the requirements of [Calls in Home Assistant](#calls-in-home-assistant-v300). Tapping the notification itself opens the same screen.
- **Open**: opens **the door that is ringing**.
- **💬 Reply**: type a text in the notification and the panel says it aloud (it answers the call). See [automatic replies](#example-automatic-replies-and-what-the-visitor-says-in-the-notification) for more.

1. Go to **Settings → Automations & Scenes → Create automation → ⋮ → Edit in YAML** and paste the automation below.
2. Replace `notify.mobile_app_my_phone` with your phone's notify action (**Developer tools → Actions**, search `notify.mobile_app`).
3. Check the entity IDs of your monitor and doors (**Settings → Devices & services → Fermax Blue**) and adapt the `doors` map: each `AccessDoorKey` (`GENERAL`, `ZERO`…) points to the button of that door.

```yaml
alias: "Doorbell: notification with photo, answer and open door"
mode: parallel
triggers:
  - trigger: state
    entity_id: event.a32_doorbell
    not_from: unavailable
    id: ring
  - trigger: event
    event_type: mobile_app_notification_action
    id: open
  - trigger: event
    event_type: mobile_app_notification_action
    event_data:
      action: FERMAX_REPLY_A32
    id: reply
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
              call_screen: "/?more-info-entity-id=camera.a32_live_camera"
              buttons: >-
                {{ [{'action': 'URI', 'title': '📞 Answer', 'uri': call_screen}]
                   + ([{'action': 'FERMAX_OPEN:' ~ button, 'title': 'Open ' ~ (door | lower)}]
                      if button else [])
                   + [{'action': 'FERMAX_REPLY_A32', 'title': '💬 Reply',
                       'behavior': 'textInput', 'textInputButtonTitle': 'Say it'}] }}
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
                clickAction: "{{ call_screen }}"  # Android: tap opens the call
                url: "{{ call_screen }}"  # iOS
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
                clickAction: "{{ call_screen }}"
                url: "{{ call_screen }}"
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

      # 3) "Reply" typed in the notification: the panel says it
      - conditions:
          - condition: trigger
            id: reply
          - condition: template
            value_template: "{{ (trigger.event.data.reply_text | default('')) | trim != '' }}"
        sequence:
          - action: fermax_blue.say
            target:
              entity_id: camera.a32_live_camera
            data:
              message: "{{ trigger.event.data.reply_text | trim }}"
```

Notes:
- **Several monitors:** add their `event.*_doorbell` to the trigger and use `{{ trigger.entity_id }}` to pick the matching image, buttons and `tag`.
- **Security:** the allow-list in the second branch means the notification can only press the door buttons you list there.
- **Android shows at most 3 buttons** per notification: Answer, Open and Reply fill them.
- **Answer** is a link, not an action: it only opens the camera, and the call is answered when you press **Start talking**. Pressing it after the call ended shows the panel without calling anyone.
- **Lock screen:** Android lets you press notification buttons on the lock screen. If you prefer to unlock first, set it on the notification channel (*Doorbell*) in Android settings.
- The photo arrives ~3-4 s after the ring. If live video is not available on your system, it arrives when the call ends (the integration falls back to the call log photo).

### Example: automatic replies, and what the visitor says in the notification

With `fermax_blue.say` Home Assistant can answer the visitor by itself, and with transcription on, what the visitor answers appears in the notification of the [example above](#example-doorbell-notification-with-photo-answer-and-open-door-buttons) (same `tag`, so it updates that notification instead of sending another one). The first notification is not delayed: these automations run next to it.

Keep in mind:
- **Replying answers the call**: the monitor and the phones stop ringing, as when someone picks up. Do it only when that is what you want (nobody home, at night…).
- The panel speaker opens ~3 s after answering; the message starts then. The ring lasts ~30 s, so there is time for a reply and an answer from the visitor.
- **Transcription** needs `switch.a32_transcribe_calls` on and a speech-to-text engine (see [Calls in Home Assistant](#calls-in-home-assistant-v300)). Only calls answered by Home Assistant are transcribed. Tell visitors their voice may be transcribed where the law requires it.

**1) Nobody home: answer and ask the visitor to leave the parcel**

```yaml
alias: "Doorbell: automatic reply when nobody is home"
mode: single
triggers:
  - trigger: state
    entity_id: event.a32_doorbell
    not_from: unavailable
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type == 'ring' }}"
  - condition: numeric_state  # nobody home
    entity_id: zone.home
    below: 1
actions:
  - delay: 8  # give someone at home a chance to answer first
  - condition: state  # still ringing: nobody answered on the monitor or a phone
    entity_id: camera.a32_live_camera
    attribute: sonando
    state: true
  - action: fermax_blue.say
    target:
      entity_id: camera.a32_live_camera
    data:
      message: "Hello. I can't come to the door right now. If it is a parcel, please leave it with the concierge. Thank you."
  - delay: 20  # the message (~9 s) and some time for the visitor to reply
  - condition: state  # do not hang up on someone talking from the camera
    entity_id: camera.a32_live_camera
    attribute: mirando
    state: false
  - action: button.press
    target:
      entity_id: button.a32_hang_up
```

**2) Ask who it is, and put the answer in the notification**

```yaml
alias: "Doorbell: ask who it is"
mode: single
triggers:
  - trigger: state
    entity_id: event.a32_doorbell
    not_from: unavailable
conditions:
  - condition: template
    value_template: "{{ trigger.to_state.attributes.event_type == 'ring' }}"
  - condition: time  # only at night, for example
    after: "22:00:00"
    before: "08:00:00"
actions:
  - action: switch.turn_on
    target:
      entity_id: switch.a32_transcribe_calls
  - action: fermax_blue.say
    target:
      entity_id: camera.a32_live_camera
    data:
      message: "Hello, who is it?"
```

```yaml
alias: "Doorbell: what the visitor says, in the notification"
mode: queued
triggers:
  - trigger: event
    event_type: fermax_blue_transcription
actions:
  - action: notify.mobile_app_my_phone
    data:
      title: "🗣️ Visitor at the door"
      message: "{{ state_attr('sensor.a32_transcript', 'conversacion') | map(attribute='texto') | join(' · ') if state_attr('sensor.a32_transcript', 'conversacion') else trigger.event.data.text }}"
      data:
        tag: fermax_a32  # updates the doorbell notification
        channel: Doorbell
        alert_once: true
        image: "/api/image_proxy/image.a32_last_visitor?t={{ now().timestamp() | int }}"
        clickAction: "/?more-info-entity-id=camera.a32_live_camera"
        url: "/?more-info-entity-id=camera.a32_live_camera"
        actions:
          - action: URI
            title: "📞 Answer"
            uri: "/?more-info-entity-id=camera.a32_live_camera"
          - action: FERMAX_OPEN:button.a32_exterior_open_door
            title: "Open exterior"
          - action: FERMAX_REPLY_A32
            title: "💬 Reply"
            behavior: textInput
            textInputButtonTitle: "Say it"
```

The buttons of this notification are handled by the doorbell automation above. With several monitors, use the `device_id` of the `fermax_blue_transcription` event to pick the right entities and `tag`.

### Example: describe the visitor, detect parcels and recognise faces

The integration provides the photo of the visitor while the panel is still ringing, so other tools can look at it. These examples add what they see to the notification of the [first example](#example-doorbell-notification-with-photo-answer-and-open-door-buttons), and can also speak through the panel.

| Example | What you need besides this integration | Where the photo goes |
|---|---|---|
| 1) Describe the visitor, detect a parcel | An AI integration with [AI Task](https://www.home-assistant.io/integrations/ai_task/) that accepts images (Google Gemini, OpenAI, Ollama…) | To that provider; it stays at home with a local model |
| 2) Detect objects without a cloud | An object detector of your own with an HTTP API | Stays at home |
| 3) Recognise faces | [DeepFace](https://github.com/serengil/deepface) in a Docker container | Stays at home |

Before you start:
- The photo arrives ~3-4 s after the ring, and analysing it takes from under a second (local detector) to several seconds (AI). If someone answers first, there may be no photo.
- **Faces are personal data.** Add only people who agree, and check what the law says where you live, also about sending photos of visitors to a cloud provider.

All of them use this script, which updates the notification without ringing again and keeps its buttons (they are handled by the first example). Add it in **Settings → Automations & Scenes → Scripts → Create script → Edit in YAML** and check that its entity ID is `script.doorbell_update_notification`:

```yaml
alias: "Doorbell update notification"
mode: queued
fields:
  message:
    required: true
    selector:
      text:
sequence:
  - variables:
      doors:  # AccessDoorKey -> button that opens that door
        GENERAL: button.a32_exterior_open_door
        ZERO: button.a32_interior_open_door
      button: "{{ doors.get(state_attr('event.a32_doorbell', 'clave_puerta'), '') }}"
      door: "{{ state_attr('event.a32_doorbell', 'puerta') | default('unknown', true) | lower }}"
      call_screen: "/?more-info-entity-id=camera.a32_live_camera"
  - condition: template  # door already opened in this call: keep that notification
    value_template: >-
      {{ not button
         or as_timestamp(states(button), 0) < as_timestamp(states('event.a32_doorbell'), 0) }}
  - action: notify.mobile_app_my_phone
    data:
      title: "🔔 Someone at the {{ door }} door"
      message: "{{ message }}"
      data:
        tag: fermax_a32  # same tag: replaces the doorbell notification
        channel: Doorbell
        importance: high
        priority: high
        ttl: 0
        alert_once: true
        image: "/api/image_proxy/image.a32_last_visitor?t={{ now().timestamp() | int }}"
        clickAction: "{{ call_screen }}"
        url: "{{ call_screen }}"
        actions: >-
          {{ [{'action': 'URI', 'title': '📞 Answer', 'uri': call_screen}]
             + ([{'action': 'FERMAX_OPEN:' ~ button, 'title': 'Open ' ~ door}] if button else [])
             + [{'action': 'FERMAX_REPLY_A32', 'title': '💬 Reply',
                 'behavior': 'textInput', 'textInputButtonTitle': 'Say it'}] }}
```

**1) Describe the visitor with AI and, if it is a parcel and nobody is home, say where to leave it**

```yaml
alias: "Doorbell: describe the visitor"
mode: single
triggers:
  - trigger: state
    entity_id: image.a32_last_visitor
    not_from: unavailable
conditions:
  - condition: template  # live photo of a call that is ringing now
    value_template: >-
      {{ state_attr('camera.a32_live_camera', 'sonando')
         and trigger.to_state.attributes.origen == 'directo' }}
actions:
  - action: ai_task.generate_data  # add entity_id to use another AI than the default one
    data:
      task_name: Doorbell visitor
      instructions: >-
        This photo was taken by the intercom at the street door when someone rang.
        Describe only what you see. Do not guess names.
      structure:
        description:
          description: Who is there and what they carry, in one short sentence
          required: true
          selector:
            text:
        people:
          description: Number of people in the photo
          required: true
          selector:
            number:
        parcel:
          description: True only if a parcel or a delivery uniform is clearly visible
          required: true
          selector:
            boolean:
      attachments:
        media_content_id: media-source://image/image.a32_last_visitor
        media_content_type: image/jpeg
    response_variable: ai
  - action: script.doorbell_update_notification
    data:
      message: "{{ '📦 ' if ai.data.parcel else '' }}{{ ai.data.description }}"
  # From here on, optional: speak to the courier when nobody is home
  - condition: template
    value_template: "{{ ai.data.parcel }}"
  - condition: numeric_state
    entity_id: zone.home
    below: 1
  - condition: state  # nobody answered in the meantime
    entity_id: camera.a32_live_camera
    attribute: sonando
    state: true
  - action: fermax_blue.say
    target:
      entity_id: camera.a32_live_camera
    data:
      message: "Hello. Please leave the parcel with the concierge. Thank you."
  - delay: 15  # the message and some time for the visitor to reply
  - condition: state  # do not hang up on someone talking from the camera
    entity_id: camera.a32_live_camera
    attribute: mirando
    state: false
  - action: button.press
    target:
      entity_id: button.a32_hang_up
```

Do not run the optional part together with the [automatic reply when nobody is home](#example-automatic-replies-and-what-the-visitor-says-in-the-notification): both would speak in the same call. And do not let the AI open the door: anyone can carry a box.

**2) Detect objects at home, without a cloud**

Home Assistant has no object detector of its own. If you run one (for example a YOLO model behind a small web service) that can read the `/media` folder, call it with a `rest_command`. This example expects an answer like `{"summary": "1 person, 1 parcel"}`; adapt the URL and the field to yours. In `configuration.yaml`:

```yaml
rest_command:
  detect_objects:
    url: "http://my-detector.local:8099/detect?file=fermax_a32.jpg"
    timeout: 10
```

```yaml
alias: "Doorbell: objects in the photo"
mode: single
triggers:
  - trigger: state
    entity_id: image.a32_last_visitor
    not_from: unavailable
conditions:
  - condition: template  # live photo of a call that is ringing now
    value_template: >-
      {{ state_attr('camera.a32_live_camera', 'sonando')
         and trigger.to_state.attributes.origen == 'directo' }}
actions:
  - action: image.snapshot
    target:
      entity_id: image.a32_last_visitor
    data:
      filename: /media/fermax_a32.jpg
  - action: rest_command.detect_objects
    response_variable: detector
  - condition: template
    value_template: "{{ detector.status == 200 and detector.content.summary | default('') != '' }}"
  - action: script.doorbell_update_notification
    data:
      message: "{{ detector.content.summary }}"
```

**3) Recognise a face and say who it is**

[DeepFace](https://github.com/serengil/deepface) compares two photos and says how different the faces are. Run it on a computer of your network (the image is for amd64 and uses ~600 MB of memory), with a key of your own:

```yaml
services:
  deepface:
    image: serengil/deepface:latest
    restart: unless-stopped
    environment:
      DEEPFACE_AUTH_TOKEN: YOUR_KEY
    volumes:
      - ./weights:/root/.deepface  # keeps the downloaded models
    ports:
      - "5000:5000"
```

In the Home Assistant configuration folder, create `faces` with:
- One photo per person, with only their face: `anna.jpg`, `bob.jpg`… A photo taken by the panel itself works better than a portrait.
- `deepface.header`, a text file with one line: `Authorization: Bearer YOUR_KEY`. This way the key does not appear in the configuration.

In `configuration.yaml`, and then restart Home Assistant:

```yaml
shell_command:
  compare_face: >-
    curl -s -m 20 -H @/config/faces/deepface.header
    -F "img1=@/media/fermax_a32.jpg" -F "img2=@/config/faces/{{ person }}.jpg"
    -F model_name=Facenet512 -F detector_backend=yunet
    http://my-deepface.local:5000/verify
```

```yaml
alias: "Doorbell: known faces"
mode: single
triggers:
  - trigger: state
    entity_id: image.a32_last_visitor
    not_from: unavailable
conditions:
  - condition: template  # live photo of a call that is ringing now
    value_template: >-
      {{ state_attr('camera.a32_live_camera', 'sonando')
         and trigger.to_state.attributes.origen == 'directo' }}
actions:
  - variables:
      people: ["anna", "bob"]  # names of the photos in /config/faces
      max_distance: 0.3  # 0 = same photo; lower is stricter. Set it with your own photos
      name: ""
  - action: image.snapshot
    target:
      entity_id: image.a32_last_visitor
    data:
      filename: /media/fermax_a32.jpg
  - repeat:  # one person after another, until one matches
      sequence:
        - action: shell_command.compare_face
          data:
            person: "{{ people[repeat.index - 1] }}"
          response_variable: api
        - variables:
            name: >-
              {{ people[repeat.index - 1]
                 if (api.stdout | from_json(default={})).get('distance', 1) <= max_distance else '' }}
      until: "{{ name != '' or repeat.index >= people | count }}"
  - condition: template
    value_template: "{{ name != '' }}"
  - action: script.doorbell_update_notification
    data:
      message: "🙂 It looks like {{ name }}"
```

If there is no face, nobody matches or DeepFace does not answer, nothing happens: the normal notification stays as it was. The first comparison after installing DeepFace fails or takes long, because it downloads the models (~190 MB). After that, each person takes about 1-2 s.

**Opening the door by face.** A printed photo or a phone screen can fool face recognition, so never use it as the only key. Looking down, backlight and movement also make it fail often: keep another way to get in. If you still want it, add these actions to the end of the automation above. They open the door only if that person's phone is arriving home too, and then welcome them:

```yaml
  - condition: template  # second check: that person's phone has just arrived or is very near
    value_template: >-
      {% set phone = {'anna': 'device_tracker.anna_phone'}.get(name, '') %}
      {% set near = distance(phone) if phone and has_value(phone) else none %}
      {{ phone != '' and has_value(phone)
         and (now() - states[phone].last_changed < timedelta(minutes=5)
              if is_state(phone, 'home') else near is number and near < 0.3) }}
  - condition: state  # still ringing: nobody answered and the visitor has not left
    entity_id: camera.a32_live_camera
    attribute: sonando
    state: true
  - action: button.press
    target:
      entity_id: button.a32_exterior_open_door
  - action: fermax_blue.say
    target:
      entity_id: camera.a32_live_camera
    data:
      message: "Welcome home"
  - delay: 4
  - condition: state
    entity_id: camera.a32_live_camera
    attribute: mirando
    state: false
  - action: button.press
    target:
      entity_id: button.a32_hang_up
```

- `anna` is the name of the photo, and the tracker must be the one of the Home Assistant app on her phone, with location allowed. `0.3` is in km (or miles, depending on your unit system).
- A phone that is already at home does not open: otherwise a photo of somebody who is inside would be enough. During the 5 minutes after Home Assistant restarts, phones at home also count as just arrived.

> Tip: configure the integration with a **guest user** of your installation, since Home Assistant becomes one more push destination of that user.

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