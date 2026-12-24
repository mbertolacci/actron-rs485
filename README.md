# Actron RS485

Control an ActronAir ducted air conditioner locally from Home Assistant using
a TCP-to-RS485 bridge. Tested with a Waveshare Ethernet bridge on the same
RS485 bus as an ActronAir ACM-2.

The integration adds one climate entity for power, heating, cooling, auto
mode, fan-only mode, target temperature and fan speed. Fan options include
ESP (Auto) and continuous airflow. Eight switches control individual zones
on or off. The temperature setting applies to the whole system.

## Install in Home Assistant

1. Configure the bridge as a transparent TCP server and make sure Home
   Assistant can reach it.
2. Copy **both** directories below into your Home Assistant configuration
   directory, preserving these paths relative to `configuration.yaml`.
   - [`custom_components/actron_rs485/`](custom_components/actron_rs485/)
   - [`actron-rs485-tcp/`](actron-rs485-tcp/)
3. Restart Home Assistant. Go to **Settings → Devices & services → Add
   integration** and search for **Actron RS485**.
4. Enter a name, the bridge's IP address and its TCP port (default `4196`).
   Rename the zone switches and disable any unused ones in Home Assistant.

## Python library

The [standalone Python library](actron-rs485-tcp/README.md) also supports
read-only bus captures and direct control without Home Assistant.

Thanks to [awulf/Actron485](https://github.com/awulf/Actron485) for the
protocol decoding work this project builds on.
