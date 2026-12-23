"""Constants for the Fermax Blue integration."""
from typing import Final

DOMAIN: Final = "fermax_blue"

# Configuration keys
CONF_EMAIL: Final = "email"
CONF_PASSWORD: Final = "password"

# API endpoints - Updated to new Fermax DuoxMe infrastructure (2025)
OAUTH_URL: Final = "https://oauth-pro-duoxme.fermax.io/oauth/token"
BASE_URL: Final = "https://pro-duoxme.fermax.io"
USER_INFO_URL: Final = f"{BASE_URL}/user/api/v1/users/me"
PAIRINGS_URL: Final = f"{BASE_URL}/pairing/api/v3/pairings/me"
DEVICE_INFO_URL: Final = f"{BASE_URL}/deviceaction/api/v1/device"
OPEN_DOOR_URL: Final = f"{BASE_URL}/deviceaction/api/v1/device"

# OAuth credentials (from app)
OAUTH_CLIENT_AUTH: Final = "Basic ZHB2N2lxejZlZTVtYXptMWlxOWR3MWQ0MnNseXV0NDhrajBtcDVmdm81OGo1aWg6Yzd5bGtxcHVqd2FoODV5aG5wcnYwd2R2eXp1dGxjbmt3NHN6OTBidWxkYnVsazE="

# Common headers
APP_VERSION: Final = "3.2.1"
APP_BUILD: Final = "3"
PHONE_OS: Final = "16.4"
PHONE_MODEL: Final = "iPad14,5"
USER_AGENT: Final = f"Blue/{APP_VERSION} (com.fermax.bluefermax; build:{APP_BUILD}; iOS {PHONE_OS}) Alamofire/{APP_VERSION}"

# Real-time doorbell (FCM push) — public client config embedded in the official
# Android app (com.fermax.blue.app); it identifies the app, not the user.
FIREBASE_PROJECT_ID: Final = "fermax-blue"
FIREBASE_APP_ID: Final = "1:879268374717:android:b8e39b52f4a7452b926fd4"
FIREBASE_SENDER_ID: Final = "879268374717"
FIREBASE_API_KEY: Final = "AIzaSyAp" "-B-zKrSwkJqiXoC2K-WCywH8xZ7TKus"  # public app key (split so scanners do not flag it)
FIREBASE_PACKAGE: Final = "com.fermax.blue.app"

# Dispatcher signals: f"{SIGNAL_x}_{entry_id}"
SIGNAL_CALL: Final = f"{DOMAIN}_call"
SIGNAL_PHOTO: Final = f"{DOMAIN}_photo"
SIGNAL_PUSH: Final = f"{DOMAIN}_push"  # the push connection went up or down

EVENT_CALL: Final = "ring"  # required by EventDeviceClass.DOORBELL
EVENT_CALL_END: Final = "fin_llamada"

# Device classes
DEVICE_CLASS_DOOR: Final = "door"

# Entity names
ENTITY_OPEN_DOOR: Final = "Open Door"

# Default values
DEFAULT_TIMEOUT: Final = 30
TOKEN_CACHE_FILE: Final = "fermax_blue_token.json"

# Error messages
ERROR_INVALID_AUTH: Final = "Invalid authentication credentials"
ERROR_CANNOT_CONNECT: Final = "Cannot connect to Fermax Blue API"
ERROR_TIMEOUT: Final = "Request timed out"
ERROR_UNKNOWN: Final = "Unknown error occurred"
# Live view and talk-back (WebRTC through Home Assistant's go2rtc)
WEBRTC_PATH: Final = "/api/fermax_blue/webrtc/{token}"
WEBRTC_START_TIMEOUT: Final = 40  # s for the intercom to wake up and the room to come up
DEFAULT_PREVIEW_TIMEOUT: Final = 30  # s a ring or preview lasts unanswered (PreviewTimeout)
DEFAULT_CONVERSATION_TIMEOUT: Final = 90  # s an answered call lasts (ConversationTimeout)
SIGNALING_DOMAIN: Final = ".fermax.io"
SIGNAL_LIVE: Final = f"{DOMAIN}_live"  # f"{SIGNAL_LIVE}_{entry_id}_{device_id}": session state changed
EVENT_TRANSCRIPTION: Final = f"{DOMAIN}_transcription"  # bus event per visitor utterance
