"""Parse ZYTO Hand Cradle serial byte stream."""

from __future__ import annotations

from dataclasses import dataclass, field

CALIBRATION_OHMS = 47000
CALIBRATION_MEASUREMENT = 32


def convert_tag_to_contact_number(tag: int) -> int:
    tag %= 64
    num = 6 - (tag - 32)
    if num < 1 or num > 6:
        return -1
    return num


def is_tag(byte_value: int) -> bool:
    return convert_tag_to_contact_number(byte_value) != -1


def get_tag_count(data: bytes, tag_on_first_byte: bool) -> int:
    if not data:
        return 0
    if len(data) == 1:
        return 1 if tag_on_first_byte and is_tag(data[0]) else 0
    count = 0
    if tag_on_first_byte:
        for i in range(0, len(data), 2):
            if is_tag(data[i]):
                count += 1
    else:
        for i in range(1, len(data), 2):
            if is_tag(data[i]):
                count += 1
    return count


def detect_tag_on_first_byte(data: bytes) -> bool:
    first = get_tag_count(data, True)
    second = get_tag_count(data, False)
    if first == 0 and second == 0:
        return True
    return first >= second


def iter_samples(data: bytes, tag_on_first_byte: bool):
    if tag_on_first_byte:
        for i in range(0, len(data) - 1, 2):
            contact = convert_tag_to_contact_number(data[i])
            if contact != -1:
                yield contact, data[i + 1]
    else:
        for i in range(1, len(data) - 1, 2):
            contact = convert_tag_to_contact_number(data[i])
            if contact != -1 and i + 1 < len(data):
                yield contact, data[i + 1]


def measurement_to_ohms(raw: int) -> float | None:
    if raw <= 0:
        return None
    return CALIBRATION_OHMS * CALIBRATION_MEASUREMENT / raw


@dataclass
class CradleStreamParser:
    tag_on_first_byte: bool | None = None
    pending: bytes = field(default_factory=bytes)

    def feed(self, chunk: bytes) -> list[tuple[int, int, float | None]]:
        self.pending += chunk
        if self.tag_on_first_byte is None and len(self.pending) >= 8:
            self.tag_on_first_byte = detect_tag_on_first_byte(self.pending)
        if self.tag_on_first_byte is None:
            return []

        data = self.pending
        samples: list[tuple[int, int, float | None]] = []

        if self.tag_on_first_byte:
            pair_len = (len(data) // 2) * 2
            for contact, raw in iter_samples(data[:pair_len], True):
                samples.append((contact, raw, measurement_to_ohms(raw)))
            self.pending = data[pair_len:]
        else:
            sub_len = (len(data[1:]) // 2) * 2
            for contact, raw in iter_samples(data[: 1 + sub_len], False):
                samples.append((contact, raw, measurement_to_ohms(raw)))
            self.pending = data[1 + sub_len :]

        return samples
