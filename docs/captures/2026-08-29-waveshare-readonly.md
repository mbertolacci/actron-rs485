# 2026-08-29 Waveshare Read-Only Capture

Bridge: `192.168.2.200:4196`

Mode: TCP connect and read only. No bytes were written to the RS485 bridge.

Reference decoder: protocol findings from `awulf/Actron485`.

## Observed Traffic

In a 20 second sample the bridge returned 1000 bytes. The stream split cleanly
with fixed native Actron lengths:

| Frame | Count | Notes |
| --- | ---: | --- |
| `A0` | 10 | 23-byte current system state |
| `FE` | 10 | 19-byte unknown/status frame |
| `82` | 10 | master-to-zone 2 |
| `C2` | 10 | zone 2-to-master |
| `83` | 10 | master-to-zone 3 |
| `C3` | 10 | zone 3-to-master |
| `E0` | 10 | 32-byte per-zone state |
| `C1`, `C4`, `C5`, `C6` | 1 each | init/scan style zone-to-master frames |

No Modbus RTU frames were seen in this sample.

## Decoded State Example

Raw `A0`:

```text
a0 23 2b 27 2b 2a 27 27 27 27 27 23 00 a9 27 0a 00 c4 4f 33 15 50 be
```

Decoded:

| Field | Value |
| --- | --- |
| operating mode | heat |
| compressor mode | heating |
| master setpoint | 19.5 C |
| master temperature | 19.6 C |
| configured fan | ESP |
| running fan | high |
| continuous fan | false |
| fan active | true |
| zones on bitmap | `11000100` |
| zone setpoints | 19.5, 21.5, 21.0, 19.5, 19.5, 19.5, 19.5, 19.5 C |

## Decoded Zone Examples

Raw master-to-zone 2:

```text
82 cb d4 a3 2b 2b e5
```

Checksum passed. Decoded as zone 2, current temp 20.3 C, setpoint 21.5 C,
allowed range 17.5-21.5 C, zone on, compressor mode active, heating, damper
position 5.

Raw zone-to-master 2:

```text
c2 2b 82 2f 61
```

Checksum passed. Decoded as zone 2, on, setpoint 21.5 C, temp 20.3 C.

Raw zone-to-master 3:

```text
c3 2a 02 5d b3
```

Checksum passed. Decoded as zone 3, off, setpoint 21.0 C, temp 15.7 C.

## E0 Per-Zone State

Raw `E0`:

```text
e0 00 8c b6 a0 b0 81 80 80 27 2b 2a 27 27 27 27 27 3f 3f 06 23 0e 14 00 00 00 08 00 00 01 ff f9
```

Decoded zone temperatures:

```text
19.5, 20.3, 15.6, 16.3, 14.7, 19.4, 19.5, 19.5 C
```

Decoded damper positions:

```text
0.70, 1.00, 0.00, 0.00, 0.00, 0.40, 0.00, 0.00
```
