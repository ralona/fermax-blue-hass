# Doorbell notification with photo and buttons

[← All the automations](../README.md#interesting-automations)

Sends a notification to your phone **as soon as someone rings**, with the door they are calling from, updates it with the photo a few seconds later (without ringing again), and adds two buttons:

- **📞 Answer**: opens Home Assistant on the live camera of the panel. Press **Start talking** and the call is answered: you see and hear the visitor and they hear you, like a phone call. End it with **Hang up** (`button.a32_hang_up`). Needs the requirements of [Calls in Home Assistant](../README.md#calls-in-home-assistant-v300). Tapping the notification itself opens the same screen.
- **Open**: opens **the door that is ringing**.
- **💬 Reply**: type a text in the notification and the panel says it aloud (it answers the call). The panel can also talk by itself: see [nobody home](nobody-home-reply.md).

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
