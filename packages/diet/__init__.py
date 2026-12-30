"""Diet records and what the app does with them.

``store`` keeps the records, ``tools`` is the registry of what the assistant can do with
them, ``tool_server`` offers those tools to a chat CLI, ``assistant.md`` is the assistant's
instructions, ``http`` answers the dashboard's requests and ``records_cli`` prints the
saved records.
"""

# What the chat service and the tool server it has a CLI start agree on.
SERVER_NAME = "diet"
TURN_SETTING = "DIET_TRACKER_TURN"          # "<conversation id>:<turn>"
TIMEZONE_SETTING = "DIET_TRACKER_TIMEZONE"  # IANA zone of the device the message came from
