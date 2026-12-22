# Ask who it is and read the answer in the notification

[← All the automations](../README.md#interesting-automations)

The panel asks "Who is it?" and what the visitor answers appears in the [doorbell notification](doorbell-notification.md) (same `tag`, so it updates that notification instead of sending another one). The first notification is not delayed: these automations run next to it.

The entity IDs are those of a monitor named `A32`: replace them with yours, and `notify.mobile_app_my_phone` with the notify action of your phone.

## 1. Ask who it is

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

## 2. Put the answer in the notification

It also works with any other call answered by Home Assistant.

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

The buttons of this notification are handled by the [doorbell notification](doorbell-notification.md). With several monitors, use the `device_id` of the `fermax_blue_transcription` event to pick the right entities and `tag`.

Keep in mind:
- **Replying answers the call**: the monitor and the phones stop ringing, as when someone picks up. Do it only when that is what you want (nobody home, at night…).
- The panel speaker opens ~3 s after answering; the message starts then. The ring lasts ~30 s, so there is time for a reply and an answer from the visitor.
- **Transcription** needs `switch.a32_transcribe_calls` on and a speech-to-text engine (see [Calls in Home Assistant](../README.md#calls-in-home-assistant-v300)). Only calls answered by Home Assistant are transcribed. Tell visitors their voice may be transcribed where the law requires it.
