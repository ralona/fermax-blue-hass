# Describe the visitor with AI

[← All the automations](../README.md#interesting-automations)

Adds to the notification who is there and whether they carry a parcel. If it is a parcel and nobody is home, the panel can say where to leave it.

**You need:** an AI integration with [AI Task](https://www.home-assistant.io/integrations/ai_task/) that accepts images (Google Gemini, OpenAI, Ollama…). The photo goes to that provider; it stays at home with a local model.

First do the [shared setup](photo-examples-setup.md): it has the script `script.doorbell_update_notification` used here.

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

Do not run the optional part together with the [automatic reply when nobody is home](nobody-home-reply.md): both would speak in the same call. And do not let the AI open the door: anyone can carry a box.
