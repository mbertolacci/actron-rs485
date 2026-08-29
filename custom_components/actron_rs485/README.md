# Actron RS485 Home Assistant Integration

Custom Home Assistant integration for ActronAir systems connected through a
TCP-to-RS485 bridge.

## Entities

- One climate entity for the main Actron system.
- Eight zone switch entities named `Zone 1` through `Zone 8`.

Zones are always created so they can be renamed, assigned to areas, or disabled
with Home Assistant's normal entity controls.

## Configuration

Add the integration from the Home Assistant UI and provide:

- name
- TCP bridge host
- TCP bridge port

The default port is `4196`.

## Local Development

This repository currently keeps the Python protocol library in
`actron-rs485-tcp/src`. The custom component includes a small import shim so it
can load that sibling library during local development. If the library is later
published to PyPI, the integration manifest should move to a normal package
requirement.
