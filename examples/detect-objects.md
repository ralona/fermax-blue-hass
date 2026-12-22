# Detect objects without a cloud

[← All the automations](../README.md#interesting-automations)

Adds what is in the photo to the notification, for example "1 person, 1 parcel".

**You need:** an object detector of your own with an HTTP API. The photo stays at home.

First do the [shared setup](photo-examples-setup.md): it has the script `script.doorbell_update_notification` used here.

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
