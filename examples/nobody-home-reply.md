# Automatic reply when nobody is home

[← All the automations](../README.md#interesting-automations)

When someone rings and nobody is home, Home Assistant answers, asks the visitor to leave the parcel and hangs up.

The entity IDs are those of a monitor named `A32`: replace them with yours.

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

Keep in mind:
- **Replying answers the call**: the monitor and the phones stop ringing, as when someone picks up. Do it only when that is what you want (nobody home, at night…).
- The panel speaker opens ~3 s after answering; the message starts then. The ring lasts ~30 s, so there is time for a reply and an answer from the visitor.
- With transcription on, what the visitor answers can appear in your notification: see [ask who it is](ask-who-it-is.md).
