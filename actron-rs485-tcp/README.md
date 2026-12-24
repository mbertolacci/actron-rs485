# actron-rs485-tcp

Async TCP reader and protocol decoder for an ActronAir RS485 bus exposed by an
Ethernet serial bridge, such as the Waveshare RS485-to-Ethernet module.

This is deliberately read-first. The initial API can connect to a TCP bridge,
split the raw byte stream into known Actron native frames, and decode the
high-value status packets needed by a future Home Assistant integration.

The native protocol decoding is ported from the public findings in
[`awulf/Actron485`](https://github.com/awulf/Actron485).

## Capture

```bash
actron-rs485-tcp-capture --host 192.168.2.200 --port 4196 --seconds 20
```

For local development without installing the package:

```bash
PYTHONPATH=src python -m actron_rs485_tcp.cli --host 192.168.2.200 --port 4196
```

The command prints one JSON object per decoded frame.

## High-Level API

Use `ActronController` for applications. It keeps a background reader running,
stores the latest decoded state, and schedules writes after a bus cycle
boundary.

```python
from actron_rs485_tcp import ActronController, FanMode, OperatingMode

async with ActronController("192.168.2.200", 4196) as actron:
    state = await actron.wait_for_state()
    await actron.set_power(True)
    await actron.set_operating_mode(OperatingMode.HEAT)
    await actron.set_master_setpoint(20.5)
    await actron.set_fan_mode(FanMode.ESP)
    await actron.set_continuous_fan(False)
    await actron.set_zone_on(3, True)
```

Modes and fan modes can also be passed as strings, for example
`set_mode("heat")` and `set_fan_mode("auto")`.

### Rapid changes

Concurrent calls for the same control share a transmission until the next
write slot. Each caller waits for the write to complete. For example, to
change two zones with one mask, use
`await asyncio.gather(actron.set_zone_on(3, True), actron.set_zone_on(2, False))`.
The mask includes pending zone changes and the latest reports for untouched
zones. The latest temperature, mode or fan request wins within its group.
Different groups use separate bus cycles.

`state` holds the latest full report. `desired_state` overlays pending changes.
Assign a synchronous, zero-argument callback to `on_state_change` to receive
updates on the event loop. Check `zone_pending(zone)` and `climate_pending`
to distinguish requested values from confirmed ones. Each change clears on
a matching full report after transmission or after two full reports.
Disconnects discard outstanding changes.

Available high-level controls:

- `set_power(on)`
- `set_operating_mode(mode)` / `set_mode(mode)`
- `set_heat()`, `set_cool()`, `set_auto()`, `set_fan_only()`
- `set_master_setpoint(temperature)` / `set_temperature(temperature)`
- `set_fan_mode(fan_mode)` / `set_fan_speed(fan_mode)`
- `set_continuous_fan(on)`
- `set_zone_mask(mask)`
- `set_zone_on(zone, on)`
- `set_zone_setpoint_custom(zone, temperature, adjust_master=False)`
- `set_zone_setpoint_spoof(zone, temperature)`

`set_zone_setpoint_spoof()` is experimental and only useful for Ultima-style
zone setpoint behavior. It regenerates the last observed master-to-zone frame
with min/current/max setpoint fields forced to the requested temperature.

## Low-Level Writing

The first verified write is the native zone on/off command:

```python
from actron_rs485_tcp import ActronTcpClient, set_zone_on_command

current_mask = 0x23
payload = set_zone_on_command(current_mask, zone=3, on=True)  # b"\\x3d\\x27"

async with ActronTcpClient("192.168.2.200", 4196) as client:
    await client.write(payload)
```

For direct writes, schedule commands during the quiet period between bus
cycles. The high-level controller waits for an `E0` frame and then delays
briefly before writing.
