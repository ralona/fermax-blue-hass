# Shared setup for the photo examples

[← All the automations](../README.md#interesting-automations)

The integration provides the photo of the visitor while the panel is still ringing, so other tools can look at it. These examples add what they see to the [doorbell notification](doorbell-notification.md): set that one up first.

- [Describe the visitor with AI](describe-visitor-ai.md)
- [Detect objects without a cloud](detect-objects.md)
- [Recognise faces with DeepFace](recognise-faces.md)

## Before you start

- The photo arrives ~3-4 s after the ring, and analysing it takes from under a second (local detector) to several seconds (AI). If someone answers first, there may be no photo.
- **Faces are personal data.** Add only people who agree, and check what the law says where you live, also about sending photos of visitors to a cloud provider.

## The script that updates the notification

All of them use it. The entity IDs are those of a monitor named `A32`: replace them with yours, and `notify.mobile_app_my_phone` with the notify action of your phone.

This script updates the notification without ringing again and keeps its buttons (they are handled by the [doorbell notification](doorbell-notification.md)). Add it in **Settings → Automations & Scenes → Scripts → Create script → Edit in YAML** and check that its entity ID is `script.doorbell_update_notification`:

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
