# Copy this file to settings.py on the Pico and fill it in. settings.py is not committed.

SSID = "your-wifi-name"
PASSWORD = "your-wifi-password"

# Required. Every /api/ request must send this value in an X-Token header, and the dashboard asks
# for it. The firmware will not start with a short or default value. Make one with, for example:
#   python -c "import secrets; print(secrets.token_urlsafe(24))"
API_TOKEN = "change-this-to-a-long-random-string"
