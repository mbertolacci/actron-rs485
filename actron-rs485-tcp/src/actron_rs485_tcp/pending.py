"""Desired controls, separate from the last report received from the AC."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Generic, Literal, TypeVar

from .commands import (
    set_continuous_fan_command,
    set_master_setpoint_command,
    set_operating_mode_command,
    set_zone_mask_command,
    zones_to_mask,
)
from .models import FanMode, OperatingMode, SystemState

Group = Literal["zones", "temperature", "mode", "fan"]
T = TypeVar("T")


@dataclass
class Change(Generic[T]):
    value: T
    reports_left: int | None = None

    def sent(self) -> None:
        # A later zone mask may include an earlier, still unconfirmed zone.
        # Don't restart its expiry on every write to another zone.
        if self.reports_left is None:
            self.reports_left = 2

    def resolved(self, reported: object) -> bool:
        if self.reports_left is None:
            return False
        self.reports_left -= 1
        return self.value == reported or self.reports_left == 0


@dataclass
class PendingChanges:
    zones: dict[int, Change[bool]] = field(default_factory=dict)
    temperature: Change[float] | None = None
    mode: Change[OperatingMode] | None = None
    speed: Change[FanMode] | None = None
    continuous: Change[bool] | None = None

    @property
    def climate_pending(self) -> bool:
        return any((self.temperature, self.mode, self.speed, self.continuous))

    def reconcile(self, report: SystemState) -> None:
        for zone, change in list(self.zones.items()):
            if change.resolved(report.zones_on[zone - 1]):
                del self.zones[zone]
        if self.temperature and self.temperature.resolved(report.setpoint):
            self.temperature = None
        if self.mode and self.mode.resolved(report.operating_mode):
            self.mode = None
        if self.speed and self.speed.resolved(report.fan_mode):
            self.speed = None
        if self.continuous and self.continuous.resolved(report.continuous_fan):
            self.continuous = None

    def apply(self, report: SystemState) -> SystemState:
        if not self.zones and not self.climate_pending:
            return report
        zones = list(report.zones_on)
        for zone, change in self.zones.items():
            zones[zone - 1] = change.value
        return replace(
            report,
            zones_on=tuple(zones),
            setpoint=self.temperature.value if self.temperature else report.setpoint,
            operating_mode=self.mode.value if self.mode else report.operating_mode,
            fan_mode=self.speed.value if self.speed else report.fan_mode,
            continuous_fan=self.continuous.value if self.continuous else report.continuous_fan,
        )

    def prepare_write(self, group: Group, report: SystemState | None) -> bytes:
        """Build a command at the write slot and mark only these changes sent."""
        if group == "zones":
            # A full mask can also be requested before the first report.
            assert report or len(self.zones) == 8
            zones = list(report.zones_on) if report else [False] * 8
            for zone, change in self.zones.items():
                zones[zone - 1] = change.value
                change.sent()
            return set_zone_mask_command(zones_to_mask(zones))
        if group == "temperature":
            assert self.temperature
            self.temperature.sent()
            return set_master_setpoint_command(self.temperature.value)
        if group == "mode":
            assert self.mode
            self.mode.sent()
            return set_operating_mode_command(self.mode.value)
        if report:
            speed = self.speed.value if self.speed else report.fan_mode
            continuous = self.continuous.value if self.continuous else report.continuous_fan
        else:
            assert self.speed and self.continuous
            speed, continuous = self.speed.value, self.continuous.value
        try:
            command = set_continuous_fan_command(speed, continuous)
        except ValueError:
            # The wall controller may have changed the speed to an unknown
            # value while a continuous-only request was waiting for a slot.
            self.continuous = None
            raise
        if self.speed:
            self.speed.sent()
        if self.continuous:
            self.continuous.sent()
        return command
