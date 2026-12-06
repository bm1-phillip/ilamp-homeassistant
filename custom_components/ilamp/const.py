"""Constants for the iLamp integration."""

DOMAIN = "ilamp"

# Option: refuse to turn a light on while no person is at home.
CONF_BLOCK_WHEN_AWAY = "block_turn_on_when_away"

MAIN_LIGHT = "main_light"
COLOR_LIGHT = "color_light"

# Suffix of the entity unique ID, unchanged so existing entities keep their IDs.
UNIQUE_ID_SUFFIX = {MAIN_LIGHT: "hauptlicht", COLOR_LIGHT: "farblicht"}
