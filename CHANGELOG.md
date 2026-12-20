# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.0.0] - Unreleased

### Added
- **Calls in Home Assistant**: `camera.*_live_camera` shows the panel live (video and audio) through go2rtc. Opened while it rings it shows the visitor; opened otherwise it wakes the panel (auto-on). With the Labs feature *Two-way audio* (Home Assistant 2026.12+, HTTPS) its **Start talking** button answers the call and sends your voice to the panel.
- **Hang up** button per monitor. During a call answered in Home Assistant the door buttons open the door of that call.
- **`fermax_blue.send_audio`** action: answers if needed and plays an audio file through the panel speaker. Audio goes out at real time, and starts 3 s after answering, when the panel speaker is ready.
- **`fermax_blue.say`** action (beta.4): says a text through the panel with text-to-speech (voice of the preferred voice assistant, or `tts_entity`/`language`), answering the ringing call if needed.
- **Voice volume at the panel** (`number.*_voice_volume_at_the_panel`, 0-18 dB, default 9) with a soft limiter.
- **Transcription** of the visitor in calls answered by Home Assistant (`switch.*_transcribe_calls`, off by default): `sensor.*_transcript` and the `fermax_blue_transcription` event, using the speech-to-text engine of the preferred Assist pipeline. Home Assistant's own messages are not transcribed.
- README: doorbell notification example with an **Answer** button that opens the call screen.
- README: **💬 Reply** button in the doorbell notification (typed text said at the panel), automatic replies (nobody home, "who is it?") and what the visitor says added to the notification.
- README: examples that look at the photo of the visitor: description and parcels with AI, object detection at home and face recognition.
- Camera attributes `sonando` and `descolgada` documented, and new `mirando` (beta.6): somebody has the camera open. The automatic reply example of the README uses it to hang up without cutting off someone who is talking.

### Changed
- If the push connection fails at startup, the integration retries after 2 minutes.
- **Entity IDs in English** (beta.3) whatever the language of Home Assistant (`event.a32_doorbell`, `camera.a32_live_camera`, `button.a32_answer_call`…); the names shown stay translated. Existing Spanish IDs (`event.a32_timbre`, `camera.a32_camara_en_directo`…) are renamed on startup; IDs changed by hand are kept. **Update automations, scripts and dashboards that use the old Spanish IDs.**
- **Enable calls in Home Assistant** switch (beta.5) replaces **Mute calls in Home Assistant** and works the other way round: on means that calls reach Home Assistant. It has a new ID, `switch.*_enable_calls_in_home_assistant`, and the old switch is removed. What you had set in Fermax is kept. **Update automations, scripts and dashboards that use `switch.*_mute_calls_in_home_assistant`, and swap `turn_on` and `turn_off` in them.**
- The **Answer** button of earlier betas is removed (beta.6): **Start talking** on the camera, `fermax_blue.say` and `fermax_blue.send_audio` answer by themselves. **Remove `button.*_answer_call` from automations, scripts and dashboards that use it.**
- README: credits for the projects this integration builds on, and how to mute only one of several intercoms.
- **Closing the camera leaves the call**: 5 s after the last viewer closes `camera.*_live_camera` Home Assistant leaves the room (an answered call is hung up), instead of staying connected until the ring or the conversation times out (30/90 s). Reopening within those 5 s, or another open viewer, keeps it; a message being played with `send_audio` finishes first.

### Fixed
- **Call delay** (beta.2): the audio to the viewer and to the panel no longer falls behind during the call. Every short stall of Home Assistant used to add delay that never went away (5-10 s after a minute, measured in a simulation: +0.8 s per 0.8 s stall). Now silence goes out on time while the panel says nothing, and audio that piled up is dropped, so the delay stays around 0.1 s.
- **Transcription with Home Assistant Cloud** (beta.4): when the preferred voice assistant has no speech-to-text engine, the fallback engine got the plain language ("es"), which Home Assistant Cloud rejects (it only takes "es-ES", "es-MX"…). The language is now matched to the engine's own tags, preferring the country set in Home Assistant.
- **Transcription** (beta.6): sentences that speech-to-text engines such as Whisper make up from noise ("Subtítulos por la comunidad de Amara.org", "Thanks for watching") are no longer taken as words of the visitor.
- **Slow start of live calls** (beta.7): joining a call no longer asks a public STUN server for the address of Home Assistant, which Fermax does not need. On computers with several network interfaces each of the three connections of a call could wait 5 s for it, so the first words were heard up to 15 s late.

### Notes
- The live call code is adapted from [bvis/fermax-blue-hass](https://github.com/bvis/fermax-blue-hass) (MIT); see `THIRD_PARTY_NOTICES.md`.

## [2.2.2] - 2026-12-04

### Added
- **Integration icon**: `brand/icon.png` (256×256) with the Fermax Blue icon. Home Assistant 2026.12 shows it in Settings → Devices & services without waiting for the brands repository; older versions ignore it.

## [2.2.1] - 2026-11-30

### Fixed
- **The last visitor photo survives restarts**: `image.*_last_visitor` no longer goes back to *unknown* after restarting Home Assistant; the last photo and its attributes are kept in `.storage`.

## [2.2.0] - 2026-11-29

### Added
- **Real-time doorbell**: Home Assistant registers as one more app client of the account and receives calls by push (FCM) the moment someone rings (~0.1 s, measured).
- **Doorbell event** per monitor (`event.*_doorbell`): `ring` on each call and `fin_llamada` when it ends, with the door (`puerta`: Exterior/Interior, from the Fermax door names) and `perdida` for missed calls.
- **Last visitor image** per monitor (`image.*_last_visitor`): a frame from the **live video while it rings** (~3-4.5 s after the ring, measured), joining the call as a viewer only (never picks up or hangs up). Falls back to the panel photo of the call registry, which Fermax only publishes when the call ends (~30 s if unanswered).
- The live-video stack (`aiortc`, `pymediasoup`, `python-socketio`) is installed when the integration starts; if it cannot be installed, everything else keeps working and the photo uses the fallback.
- **Mute calls in Home Assistant** switch per monitor (Fermax "Do not disturb" for this client only; the monitor and phones still ring).

### Notes
- Use a guest user of your installation for Home Assistant: the integration becomes one more push destination of that user.
- Fermax signs its pushes (`dh=…; p256ecdsa=…`); the integration decrypts them itself, avoiding the "Invalid EC key" error of `firebase-messaging`.

## [2.1.1] - 2025-01-14

### Fixed
- **Spanish API Responses**: Enhanced response validation to properly recognize Spanish success messages like "la puerta abierta"
- **Response Logging**: Changed unclear responses from ERROR to WARNING level since they still succeed

### Technical Improvements
- Added Spanish success indicators: "abierta", "abierto", "puerta abierta"
- Added Spanish error indicators: "cerrada", "bloqueada"

## [2.1.0] - 2025-01-14

### Fixed
- **Token Expiration**: Fixed issue where integration would fail after ~1 week due to expired tokens
- **Token Refresh**: Implemented proactive token refresh 5 minutes before expiration
- **API Response Validation**: Improved door open response validation to detect "KO" errors correctly
- **Error Messages**: Added user-friendly error messages in Spanish for common failures

### Added
- **Token Persistence**: Tokens are now stored persistently and survive Home Assistant restarts
- **Enhanced Logging**: Added detailed debug logging for troubleshooting authentication issues
- **Automatic Token Renewal**: Coordinator now automatically renews tokens during updates
- **Better Error Handling**: Improved error handling throughout the integration

### Changed
- **Update Interval**: Reduced from 30 to 15 minutes for faster detection of issues
- **Authentication Flow**: Enhanced with retry logic and better error recovery
- **Door Open Logic**: Now properly validates API responses instead of assuming success

### Technical Improvements
- Added `_needs_refresh()` method with 5-minute buffer before token expiration
- Implemented token storage using Home Assistant's Store helper
- Enhanced error propagation from API to UI with specific error types
- Improved logging throughout authentication and API call flow

## [2.0.0] - 2025-01-13

### Added
- Enhanced device naming with telefonillo identification
- Improved door device detection and naming

## [1.0.0] - 2025-01-16

### Added
- Initial release of Fermax Blue Home Assistant integration
- Email/password authentication via config flow
- Automatic device discovery for doors and access points
- Button entities for door control ("Open Door" action)
- HACS compatibility for easy installation and updates
- Support for multiple door devices per home
- Robust error handling and token refresh
- Spanish and English translations
- Comprehensive documentation and installation guide

### Features
- **Authentication**: Secure credential storage with automatic token refresh
- **Device Discovery**: Automatically finds all paired doors and access points
- **Door Control**: Individual button entities for each door
- **Home Assistant Integration**: Native UI integration with device registry
- **Multi-language Support**: English and Spanish translations
- **HACS Support**: Easy installation via Home Assistant Community Store

### Technical Details
- Uses Fermax Blue API v2 endpoints
- Implements async/await patterns for Home Assistant compatibility
- Proper device and entity management
- Coordinator pattern for efficient API usage
- Comprehensive error handling and logging

### Configuration
- Simple setup through Home Assistant UI
- Validates credentials during setup
- Automatic device discovery after authentication
- No manual configuration required

## [1.1.0] - 2025-01-16

### Changed
- Complete rewrite of API client with real Fermax Blue endpoints
- Implemented OAuth2 authentication flow
- Updated to use actual API structure from reverse-engineered app
- Improved error handling and logging
- Fixed authentication issues

### Fixed
- Authentication now uses correct OAuth flow
- API endpoints match actual Fermax Blue service
- Proper handling of access tokens and refresh tokens
- Device discovery now uses pairings endpoint

### Technical Changes
- Uses OAuth endpoint: `https://oauth.blue.fermax.com/oauth/token`
- Implements proper headers mimicking iOS app
- AccessId structure matches API requirements
- Token refresh mechanism implemented

## [2.0.0] - 2025-07-24

### Added
- **Enhanced Device Naming**: Devices now display "Device Name Door Name" format
- **Multi-Intercom Support**: Perfect identification for users with multiple telefonillos
- **Improved Device Organization**: Each intercom is properly identified by its configured name

### Changed
- Device names now combine intercom name with door name (e.g., "Telefonillo Casa 1 Portal")
- Removed hyphen from device names for cleaner appearance
- Updated device hierarchy to better reflect multiple building/property setups

### Technical Changes
- Modified `fermax_integration.py` to include device name in door naming
- Updated `button.py` to use device-specific identification
- Enhanced device info structure for better Home Assistant integration

## [Unreleased]

### Planned
- Add support for additional Fermax Blue features
- Implement device status monitoring
- Add automation triggers for door events
- Enhanced error recovery and offline handling
- Additional language translations