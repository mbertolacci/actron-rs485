import unittest

from actron_rs485_tcp import ActronController
from actron_rs485_tcp.commands import (
    master_to_zone_from_state,
    set_continuous_fan_command,
    set_fan_mode_command,
    set_master_setpoint_command,
    set_operating_mode_command,
    set_power_command,
    set_zone_mask_command,
    set_zone_on_command,
    set_zone_setpoint_custom_command,
    set_zone_setpoint_spoof_command,
    zones_to_mask,
)
from actron_rs485_tcp.models import FanMode, OperatingMode
from actron_rs485_tcp.protocol import FrameDecoder, decode_frame


CAPTURE_PREFIX = bytes.fromhex(
    "a0 23 2b 27 2b 2a 27 27 27 27 27 23 00 a9 27 0a 00 c4 4f 33 15 50 be "
    "fe 50 cf 00 e6 00 d2 00 c3 00 c3 00 ca 00 c3 00 c3 00 02 "
    "82 cb d4 a3 2b 2b e5 "
    "c2 2b 82 2f 61 "
    "83 9c 80 23 2a 2b e8 "
    "c3 2a 02 5d b3 "
    "e0 00 8c b6 a0 b0 81 80 80 27 2b 2a 27 27 27 27 27 3f 3f 06 23 0e 14 00 00 00 08 00 00 01 ff f9"
)


class ProtocolTest(unittest.TestCase):
    def test_public_controller_imports(self) -> None:
        self.assertIs(ActronController.__name__, "ActronController")

    def test_zone_command_generation(self) -> None:
        self.assertEqual(zones_to_mask((True, True, False, False, False, True, False, False)), 0x23)
        self.assertEqual(set_zone_mask_command(0x27), bytes.fromhex("3d 27"))
        self.assertEqual(set_zone_on_command(0x23, zone=3, on=True), bytes.fromhex("3d 27"))
        self.assertEqual(set_zone_on_command(0x27, zone=3, on=False), bytes.fromhex("3d 23"))

    def test_core_command_generation(self) -> None:
        self.assertEqual(set_master_setpoint_command(19.5), bytes.fromhex("3a 27"))
        self.assertEqual(set_operating_mode_command(OperatingMode.HEAT), bytes.fromhex("3c 09"))
        self.assertEqual(set_operating_mode_command("heat"), bytes.fromhex("3c 09"))
        self.assertEqual(set_operating_mode_command(OperatingMode.COOL), bytes.fromhex("3c 0a"))
        self.assertEqual(set_operating_mode_command(OperatingMode.AUTO), bytes.fromhex("3c 0c"))
        self.assertEqual(set_power_command(OperatingMode.OFF_HEAT, True), bytes.fromhex("3c 09"))
        self.assertEqual(set_power_command(OperatingMode.HEAT, False), bytes.fromhex("3c 01"))
        self.assertIsNone(set_power_command(OperatingMode.OFF_HEAT, False))

    def test_fan_command_generation(self) -> None:
        self.assertEqual(set_fan_mode_command(FanMode.LOW), bytes.fromhex("3b 01"))
        self.assertEqual(set_fan_mode_command(FanMode.MEDIUM), bytes.fromhex("3b 02"))
        self.assertEqual(set_fan_mode_command(FanMode.HIGH), bytes.fromhex("3b 03"))
        self.assertEqual(set_fan_mode_command(FanMode.ESP), bytes.fromhex("3b 04"))
        self.assertEqual(set_fan_mode_command("auto"), bytes.fromhex("3b 04"))
        self.assertEqual(set_fan_mode_command(FanMode.ESP_CONTINUOUS), bytes.fromhex("3b 08"))
        self.assertEqual(set_continuous_fan_command(FanMode.ESP, True), bytes.fromhex("3b 08"))
        self.assertEqual(set_continuous_fan_command(FanMode.ESP_CONTINUOUS, False), bytes.fromhex("3b 04"))

    def test_zone_setpoint_command_generation(self) -> None:
        self.assertEqual(set_zone_setpoint_custom_command(2, 21.5, True), bytes.fromhex("3f 02 2b 01"))

        master_to_zone = decode_frame(FrameDecoder().feed(CAPTURE_PREFIX)[2]).payload
        assert master_to_zone is not None
        self.assertEqual(master_to_zone_from_state(master_to_zone), bytes.fromhex("82 cb d4 a3 2b 2b e5"))
        self.assertEqual(set_zone_setpoint_spoof_command(master_to_zone, 21.0), bytes.fromhex("82 cb d4 aa 2a 2a e0"))

    def test_decoder_splits_known_frames(self) -> None:
        decoder = FrameDecoder()
        frames = decoder.feed(CAPTURE_PREFIX)
        self.assertEqual(
            [frame.kind for frame in frames],
            [
                "state",
                "stat2_unknown",
                "master_to_zone",
                "zone_to_master",
                "master_to_zone",
                "zone_to_master",
                "ultima_state",
            ],
        )

    def test_decode_a0_state(self) -> None:
        frame = FrameDecoder().feed(CAPTURE_PREFIX)[0]
        decoded = decode_frame(frame).payload
        self.assertIsNotNone(decoded)
        assert decoded is not None
        self.assertEqual(decoded.setpoint, 19.5)
        self.assertEqual(decoded.temperature, 19.6)
        self.assertEqual(decoded.operating_mode.name, "HEAT")
        self.assertEqual(decoded.compressor_mode.value, "heating")
        self.assertEqual(decoded.fan_mode.value, "esp")
        self.assertEqual(decoded.running_fan_mode.value, "high")
        self.assertEqual(decoded.zones_on, (True, True, False, False, False, True, False, False))
        self.assertEqual(decoded.zone_setpoints, (19.5, 21.5, 21.0, 19.5, 19.5, 19.5, 19.5, 19.5))

    def test_decode_zone_pair_checksums(self) -> None:
        frames = FrameDecoder().feed(CAPTURE_PREFIX)
        master_to_zone = decode_frame(frames[2]).payload
        zone_to_master = decode_frame(frames[3]).payload

        assert master_to_zone is not None
        assert zone_to_master is not None
        self.assertIs(master_to_zone.checksum_ok, True)
        self.assertEqual(master_to_zone.zone, 2)
        self.assertEqual(master_to_zone.temperature, 20.3)
        self.assertEqual(master_to_zone.setpoint, 21.5)
        self.assertEqual(master_to_zone.damper_position, 5)

        self.assertIs(zone_to_master.checksum_ok, True)
        self.assertEqual(zone_to_master.zone, 2)
        self.assertEqual(zone_to_master.mode.value, "on")
        self.assertEqual(zone_to_master.setpoint, 21.5)
        self.assertEqual(zone_to_master.temperature, 20.3)

    def test_decode_ultima_state(self) -> None:
        frame = FrameDecoder().feed(CAPTURE_PREFIX)[-1]
        decoded = decode_frame(frame).payload
        self.assertIsNotNone(decoded)
        assert decoded is not None
        self.assertEqual(decoded.zone_temperatures, (19.5, 20.3, 15.6, 16.3, 14.7, 19.4, 19.5, 19.5))
        self.assertEqual(decoded.zone_setpoints, (19.5, 21.5, 21.0, 19.5, 19.5, 19.5, 19.5, 19.5))
        self.assertEqual(decoded.zones_on, (True, True, False, False, False, True, False, False))
        self.assertEqual(decoded.zone_damper_positions, (0.7, 1.0, 0.0, 0.0, 0.0, 0.4, 0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
