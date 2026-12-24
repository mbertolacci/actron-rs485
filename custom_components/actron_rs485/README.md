# Actron RS485 Home Assistant Integration

Custom Home Assistant integration for ActronAir systems connected through a
TCP-to-RS485 bridge.

## Entities

- One climate entity for the main Actron system.
- Eight zone switch entities named `Zone 1` through `Zone 8`.

Zones are always created so they can be renamed, assigned to areas, or disabled
with Home Assistant's normal entity controls.

Switches and climate controls display requests immediately. Rapid zone changes
share a single write when they arrive before the same bus slot. Unrelated wall
controller changes appear as soon as the AC reports them. If the AC still
disagrees after two full reports following a write, the display returns to the
reported value. Pending requests are discarded on disconnection.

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

From the repository root, run the controller tests with
`PYTHONPATH=actron-rs485-tcp/src python -m unittest discover -s actron-rs485-tcp/tests`.
With Home Assistant installed, run the entity tests with
`python -m unittest discover -s tests`. Both suites run without the physical AC.
