"""Read headerless Oracle dungeon room layouts from editable and compiled ROMs."""
from __future__ import annotations

from dataclasses import dataclass

LEGACY_ROOM_COUNT = 0x128
V2_BASE = 0x140
V2_COUNT = 0x150
METADATA_PC = 0x07FE80
HEADER_OPERAND_PC = 0xB5DD
HEADER_BANK_PC = 0xB5E7


def lorom_span(rom: bytes, address: int, size: int) -> int:
    """Resolve a table in one upper LoROM page, including its FastROM mirror."""
    bank, offset = divmod(address, 0x10000)
    pc = (bank & 0x7F) * 0x8000 + (offset & 0x7FFF)
    if (not 0 <= bank <= 0xFF or bank in (0x7E, 0x7F)
            or offset < 0x8000 or offset + size > 0x10000 or pc + size > len(rom)):
        raise ValueError(f"Invalid LoROM span at ${address:06X} for {size} bytes")
    return pc


@dataclass(frozen=True)
class RoomLayout:
    version: int = 0
    count: int = LEGACY_ROOM_COUNT
    ext_header_table: int = 0
    sprite_table_v1: int = 0
    sprite_table_v2: int = 0

    @classmethod
    def read(cls, rom: bytes) -> RoomLayout:
        header = rom[METADATA_PC:METADATA_PC + 32]
        if header[:4] != b"OOSR":
            return cls()
        if len(header) != 32:
            raise ValueError("Truncated OOSR room descriptor")
        version = int.from_bytes(header[4:6], "little")
        count = int.from_bytes(header[6:8], "little")
        sprites = int.from_bytes(header[8:12], "little")
        if version == 1 and LEGACY_ROOM_COUNT <= count <= V2_BASE:
            return cls(version, count, sprite_table_v1=sprites)
        split = int.from_bytes(header[18:20], "little")
        if version == 2 and V2_BASE < count <= V2_COUNT and split == V2_BASE:
            headers = int.from_bytes(header[20:24], "little")
            lorom_span(rom, headers, 2 * (count - V2_BASE))
            layout = cls(version, count, headers, sprites, int.from_bytes(header[24:28], "little"))
            lorom_span(rom, layout.primary_header_address(rom), V2_BASE * 2)
            return layout
        raise ValueError(f"Unsupported OOSR room descriptor (version {version}, count {count})")

    def primary_header_address(self, rom: bytes) -> int:
        if len(rom) <= HEADER_BANK_PC:
            raise ValueError("ROM truncated before room-header pointer")
        operand = int.from_bytes(rom[HEADER_OPERAND_PC:HEADER_OPERAND_PC + 3], "little")
        if rom[HEADER_OPERAND_PC - 1] == 0x22:
            # OOSR2_LoadHeaderPtr dispatches low IDs via CPX #$0280 / BCC,
            # whose destination replays LDA.l table,X / RTL. The JSL operand
            # points at code, and may move as other routines in the bank grow.
            if self.version != 2:
                raise ValueError("Unexpected JSL at the room-header lookup")
            target = lorom_span(rom, operand, 5)
            if rom[target:target + 4] != bytes.fromhex("E0 80 02 90"):
                raise ValueError("Unrecognized OOSR v2 room-header dispatcher")
            delta = int.from_bytes(rom[target + 4:target + 5], "little", signed=True)
            fallback = lorom_span(rom, (operand & 0xFF0000) | ((operand + 5 + delta) & 0xFFFF), 5)
            if rom[fallback] != 0xBF or rom[fallback + 4] != 0x6B:
                raise ValueError("Invalid OOSR v2 base-header fallback")
            operand = int.from_bytes(rom[fallback + 1:fallback + 4], "little")
        elif self.version == 2 and rom[HEADER_OPERAND_PC - 1] != 0xBF:
            raise ValueError("Unexpected opcode at OOSR v2 room-header lookup")
        return operand

    def header_pc(self, rom: bytes, room_id: int) -> int:
        if not 0 <= room_id < self.count:
            raise ValueError(f"Room ID {room_id} outside layout capacity {self.count}")
        if room_id >= V2_BASE:
            slot = lorom_span(rom, self.ext_header_table, 2 * (self.count - V2_BASE))
            slot += 2 * (room_id - V2_BASE)
            bank = self.ext_header_table >> 16
        else:
            table = self.primary_header_address(rom)
            slot = lorom_span(rom, table, 2 * min(self.count, V2_BASE)) + 2 * room_id
            bank = rom[HEADER_BANK_PC]
        pointer = int.from_bytes(rom[slot:slot + 2], "little")
        return lorom_span(rom, (bank << 16) | pointer, 14)
