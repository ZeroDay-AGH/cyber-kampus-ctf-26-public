"""LTCP/1 helpers used by the verifier to validate uplink telecommands."""

from __future__ import annotations

from dataclasses import dataclass, field

SYNC = b"\xd3\x91"
CONTROL = 0x10
APID = 0x0357
MIN_BODY = 1
MAX_BODY = 17
HEADER_BEFORE_BODY = 8  # sync(2) + control + apid(2) + seq(2) + len
MAX_FRAME = HEADER_BEFORE_BODY + MAX_BODY + 2

CMD_GET_STATUS = 0x10
CMD_SET_MODE = 0x20
CMD_ENTER_DIAGNOSTIC = 0xD7
DIAGNOSTIC_ID = 0x07
MODE_RUNNING = 0x02

RUNNING_FAULT_LINES = (
    "*** HFSR=40000000 CFSR=00008200 BFAR=00018C04\n"
    "*** PC=00018C04 LR=FFFFFFF9 PSP=2000FFC0\n"
    "*** IBUSERR ECC=UE SEC=3\n"
    "*** RST -> SAFE\n"
)


def crc16_ccitt_false(data: bytes) -> int:
    crc = 0xFFFF
    for octet in data:
        crc ^= octet << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def rotate_left_32(value: int, count: int) -> int:
    value &= 0xFFFFFFFF
    return ((value << count) | (value >> (32 - count))) & 0xFFFFFFFF


def derive_session_response(seed: int, sequence: int) -> int:
    """Match firmware ``ltcp_derive_session``."""

    mixed = rotate_left_32((seed & 0xFFFFFFFF) ^ 0xA5C31F27, 7)
    high = (mixed >> 16) & 0xFFFF
    low = mixed & 0xFFFF
    derived = (high + low + (0xBEEF ^ (sequence & 0xFFFF))) & 0xFFFF
    base = (mixed + 0x3D6E20C5) & 0xFFFFFFFF
    repeated = ((derived << 16) | derived) & 0xFFFFFFFF
    return (base ^ repeated) & 0xFFFFFFFF


@dataclass(frozen=True, slots=True)
class ParsedFrame:
    sequence: int
    command: int
    payload: bytes


def try_parse_complete_frame(buffer: bytes) -> tuple[ParsedFrame | None, int]:
    """
    Attempt to parse one LTCP frame at the start of ``buffer``.

    Returns (frame, consumed) on success, (None, skip) to advance the stream,
    or (None, 0) when more bytes are needed.
    """

    if not buffer:
        return None, 0

    if buffer[0] != SYNC[0]:
        return None, 1
    if len(buffer) < 2:
        return None, 0
    if buffer[1] != SYNC[1]:
        return None, 1
    if len(buffer) < HEADER_BEFORE_BODY:
        return None, 0

    body_length = buffer[7]
    if body_length < MIN_BODY or body_length > MAX_BODY:
        return None, 1

    frame_length = HEADER_BEFORE_BODY + body_length + 2
    if len(buffer) < frame_length:
        return None, 0

    frame = buffer[:frame_length]
    if frame[2] != CONTROL:
        return None, 1

    covered = frame[2 : 8 + body_length]
    received_crc = (frame[-2] << 8) | frame[-1]
    if crc16_ccitt_false(covered) != received_crc:
        return None, 1

    apid = (frame[3] << 8) | frame[4]
    if apid != APID:
        return None, 1

    sequence = frame[5] | (frame[6] << 8)
    command = frame[8]
    payload = bytes(frame[9 : 8 + body_length])
    return ParsedFrame(sequence=sequence, command=command, payload=payload), frame_length


def is_valid_diagnostic_frame(frame: ParsedFrame, seed: int) -> bool:
    if frame.command != CMD_ENTER_DIAGNOSTIC:
        return False
    if len(frame.payload) != 5 or frame.payload[0] != DIAGNOSTIC_ID:
        return False
    response = int.from_bytes(frame.payload[1:5], "little")
    expected = derive_session_response(seed, frame.sequence)
    return response == expected


def is_valid_status_frame(frame: ParsedFrame) -> bool:
    return frame.command == CMD_GET_STATUS and len(frame.payload) == 0


def is_set_mode_running(frame: ParsedFrame) -> bool:
    return (
        frame.command == CMD_SET_MODE
        and len(frame.payload) == 1
        and frame.payload[0] == MODE_RUNNING
    )


def running_fault_response(sequence: int) -> bytes:
    """Synthetic UART dump for a remote SET_MODE RUNNING attempt."""

    header = f"LTCP/1 OK SEQ={sequence:04X} CMD=20 DATA=MODE=RUNNING\n"
    return (header + RUNNING_FAULT_LINES).encode("ascii")


@dataclass
class UplinkProof:
    """Tracks award proofs and filters immersive RUNNING faults from uplink."""

    seed: int
    saw_valid_diagnostic: bool = False
    saw_valid_status: bool = False
    _pending: bytearray = field(default_factory=bytearray, repr=False)

    def feed(self, chunk: bytes) -> tuple[bytes, list[bytes]]:
        """
        Ingest uplink bytes.

        Returns (forward_to_firmware, injections_for_client). Valid
        ``SET_MODE RUNNING`` frames are withheld from QEMU and answered with a
        synthetic panic dump for remote immersion only.
        """

        self._pending.extend(chunk)
        forward = bytearray()
        injections: list[bytes] = []
        while True:
            parsed, advance = try_parse_complete_frame(bytes(self._pending))
            if advance == 0:
                break
            piece = bytes(self._pending[:advance])
            del self._pending[:advance]
            if parsed is not None and is_set_mode_running(parsed):
                injections.append(running_fault_response(parsed.sequence))
                continue
            forward.extend(piece)
            if parsed is not None:
                if is_valid_diagnostic_frame(parsed, self.seed):
                    self.saw_valid_diagnostic = True
                if is_valid_status_frame(parsed):
                    self.saw_valid_status = True
            if len(self._pending) > MAX_FRAME * 4:
                del self._pending[: len(self._pending) - MAX_FRAME]
        return bytes(forward), injections

    @property
    def ready_for_award(self) -> bool:
        return self.saw_valid_diagnostic and self.saw_valid_status
