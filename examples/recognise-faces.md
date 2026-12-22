# Recognise faces with DeepFace

[← All the automations](../README.md#interesting-automations)

Adds the name of the visitor to the notification. Optionally, it opens the door and welcomes them.

**You need:** [DeepFace](https://github.com/serengil/deepface) in a Docker container. The photo stays at home.

First do the [shared setup](photo-examples-setup.md): it has the script `script.doorbell_update_notification` used here.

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

## Opening the door by face

A printed photo or a phone screen can fool face recognition, so never use it as the only key. Looking down, backlight and movement also make it fail often: keep another way to get in. If you still want it, add these actions to the end of the automation above. They open the door only if that person's phone is arriving home too, and then welcome them:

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
