from __future__ import annotations

from collections.abc import Iterable


def zones_to_mask(zones_on: Iterable[bool]) -> int:
    mask = 0
    for index, on in enumerate(zones_on):
        if index >= 8:
            raise ValueError("Actron supports up to 8 zones")
        if on:
            mask |= 1 << index
    return mask


def set_zone_mask_command(mask: int) -> bytes:
    if not 0 <= mask <= 0xFF:
        raise ValueError("zone mask must fit in one byte")
    return bytes((0x3D, mask))


def set_zone_on_command(current_mask: int, zone: int, on: bool) -> bytes:
    if not 1 <= zone <= 8:
        raise ValueError("zone must be in the range 1..8")
    if not 0 <= current_mask <= 0xFF:
        raise ValueError("current zone mask must fit in one byte")

    bit = 1 << (zone - 1)
    next_mask = current_mask | bit if on else current_mask & ~bit
    return set_zone_mask_command(next_mask)
