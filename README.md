# iLamp for Home Assistant

Custom integration for Bluetooth ceiling lamps that speak the **i_Lamp** protocol: a white ring light (main light) with adjustable brightness and colour temperature, plus an RGB light (colour light) with effects. The protocol is based on the work in [OzDomer/ilamp](https://github.com/OzDomer/ilamp).

The connection is kept open permanently, so the lights react immediately and their state is pushed by the lamp.

## Supported devices

Tested with a ceiling lamp that has a white ring and an RGB light and uses the i_Lamp protocol. Other lamps using the same protocol should work as well. If yours does, or does not, please open an issue.

## Requirements

- Home Assistant 2025.2 or newer with working [Bluetooth](https://www.home-assistant.io/integrations/bluetooth/) (a local adapter or an [ESPHome Bluetooth proxy](https://esphome.io/components/bluetooth_proxy.html) with active connections).
- The lamp must be in radio range. A weak signal (around −90 dBm and below) leads to frequent disconnects; a Bluetooth proxy close to the lamp helps.
- Close the lamp's phone app: the lamp accepts only one connection at a time.

## Installation

### HACS

1. In HACS, open the menu → *Custom repositories*, add `https://github.com/bm1-phillip/ilamp-homeassistant` with the category *Integration*.
2. Install *iLamp* and restart Home Assistant.

### Manual

Copy `custom_components/ilamp` into the `custom_components` folder of your Home Assistant configuration and restart Home Assistant.

## Setup

1. Switch the lamp on at the wall switch.
2. *Settings → Devices & services → Add integration → iLamp*.
3. Enter a name and the Bluetooth address of the lamp (format `AA:BB:CC:DD:EE:FF`). You find the address in the Bluetooth advertisement monitor of Home Assistant or with a scanner app such as *nRF Connect*.

Repeat for each lamp. Every lamp becomes one device with two light entities.

## Options

*Settings → Devices & services → iLamp → Configure*:

| Option | Default | Effect |
| --- | --- | --- |
| Only turn on when someone is home | off | Refuses to turn a light on while no `person` in Home Assistant is at home. Turning off always works. |

## Functions

| Entity | Supports |
| --- | --- |
| Main light | on/off, brightness (16 levels), colour temperature 2700–6500 K |
| Color light | on/off, brightness, RGB colour, effects: normal, pulse, music, rainbow, candle, sleep |

Every command is confirmed by reading the state back from the lamp. If the lamp does not confirm, the action fails with an error instead of reporting a state that is not true, so automations notice it.

## Data updates

The integration listens for the lamp's Bluetooth advertisements and connects as soon as it is heard. While connected it sends a heartbeat every 0.5 seconds (required by the lamp) and receives state changes as notifications. After a disconnect it reconnects on its own.

## Known limitations

- Any command for one light switches the other light off. This is how the lamp works.
- Without power at the wall switch the lamp cannot be reached; both lights are then *unavailable*. After switching the power on, it usually takes a few seconds until the lights are available again.
- The lamp is not discovered automatically yet; enter its address by hand.

## Examples

Turn the lamp off when everybody leaves, but wait for it if the wall switch was just turned on:

```yaml
sequence:
  - wait_template: "{{ not is_state('light.ceiling_lamp_main_light', 'unavailable') }}"
    timeout: 30
    continue_on_timeout: true
  - if: "{{ is_state('light.ceiling_lamp_main_light', 'unavailable') }}"
    then:
      - stop: Ceiling lamp is unreachable
        error: true
  - action: light.turn_off
    target:
      entity_id:
        - light.ceiling_lamp_main_light
        - light.ceiling_lamp_color_light
```

## Troubleshooting

- **Lights stay unavailable**: check that the lamp has power, that the phone app is closed, and that Home Assistant hears the lamp (Bluetooth advertisement monitor). "No backend with an available connection slot" in the log means that no adapter or proxy in range has a free connection.
- **Debug log**: add this to `configuration.yaml` and restart:

  ```yaml
  logger:
    logs:
      custom_components.ilamp: debug
  ```

## Removal

*Settings → Devices & services → iLamp*, remove each entry, then uninstall the integration in HACS (or delete `custom_components/ilamp`) and restart Home Assistant.

## Development

```bash
uv venv -p 3.14 .venv && uv pip install -p .venv/bin/python -r requirements_test.txt
.venv/bin/python -m pytest --cov
```

The state of the [integration quality scale](https://developers.home-assistant.io/docs/core/integration-quality-scale/) is tracked in [quality_scale.yaml](custom_components/ilamp/quality_scale.yaml).

## License

MIT, see [LICENSE](LICENSE).
