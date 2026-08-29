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
