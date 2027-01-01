"""Diet records and what the app does with them.

``schema`` says what the records may hold, with the types of ``types.json``. ``store`` keeps the
records, ``convert`` brings older ones to this version, ``calc`` computes every figure from them,
``views`` shapes the figures for the dashboards and the reading tools and ``dates`` decides which
day "today" is.
``tools`` is the registry of what the assistant can do with the records, ``tool_server``
offers those tools to a chat CLI and ``assistant.md`` is the assistant's instructions.
``http`` answers the dashboard's requests and ``records_cli`` prints the saved records.
"""

# What the chat service and the tool server it has a CLI start agree on.
SERVER_NAME = "diet"
TURN_SETTING = "DIET_TRACKER_TURN"          # "<conversation id>:<turn>"
TIMEZONE_SETTING = "DIET_TRACKER_TIMEZONE"  # IANA zone of the device the message came from
