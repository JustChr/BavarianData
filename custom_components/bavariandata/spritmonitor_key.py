"""The Spritmonitor application id this release ships with.

Empty in git on purpose, like ``abrp_key.py``: the release workflow writes the
project's id in from a GitHub secret before it builds the zip. Spritmonitor
identifies a client by it; it is not a login and grants nothing on its own. A
copy from git has none, and the Spritmonitor screen asks for one of the user's
own (Spritmonitor's API page hands one out under "Request token").
"""

PROJECT_APP_ID = ""
