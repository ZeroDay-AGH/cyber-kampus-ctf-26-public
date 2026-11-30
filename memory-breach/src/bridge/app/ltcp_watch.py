# AERO-03 — parser strumienia LTCP/1 po stronie bridge'a.
"""Samodzielny parser strumienia LTCP/1 (semantyka jak w firmware).

feed(byte) zwraca surowe bajty zakonczonej, poprawnej ramki (lub None).
Uszkodzone ramki sa cicho odrzucane; parser resynchronizuje sie od
kolejnego bajtu. Bridge przekazuje ramki klientowi bez interpretacji.
"""

import zlib

MAGIC0, MAGIC1 = 0x4C, 0x54
VERSION = 0x01
MAX_PAYLOAD = 256
HEADER_SIZE = 12
CRC_SIZE = 4

_ST_MAGIC_L, _ST_MAGIC_T, _ST_HDR, _ST_PAYLOAD, _ST_CRC = range(5)
_HDR_LEN = 10  # wersja..len, bez magic


class LtcpStreamWatcher(object):
    """Parser strumienia bajtow z UART — pelne, poprawne ramki."""

    def __init__(self):
        self.state = _ST_MAGIC_L
        self.raw = bytearray()
        self.payload_len = 0

    def _resync(self, byte):
        self.raw = bytearray()
        self.payload_len = 0
        if byte == MAGIC0:
            self.state = _ST_MAGIC_T
        else:
            self.state = _ST_MAGIC_L

    def feed(self, byte):
        """Jeden bajt wejscia; zwraca bytes pelnej ramki albo None."""
        if self.state == _ST_MAGIC_L:
            if byte == MAGIC0:
                self.state = _ST_MAGIC_T
            return None
        if self.state == _ST_MAGIC_T:
            if byte == MAGIC1:
                self.state = _ST_HDR
                self.raw = bytearray()
                self.payload_len = 0
            elif byte == MAGIC0:
                pass
            else:
                self.state = _ST_MAGIC_L
            return None

        self.raw.append(byte)

        if self.state == _ST_HDR:
            if len(self.raw) == 1 and byte != VERSION:
                self._resync(byte)
                return None
            if len(self.raw) < _HDR_LEN:
                return None
            self.payload_len = self.raw[8] | (self.raw[9] << 8)
            if self.payload_len > MAX_PAYLOAD:
                self._resync(byte)
                return None
            self.state = _ST_CRC if self.payload_len == 0 else _ST_PAYLOAD
            return None

        if self.state == _ST_PAYLOAD:
            if len(self.raw) == _HDR_LEN + self.payload_len:
                self.state = _ST_CRC
            return None

        # _ST_CRC
        total = _HDR_LEN + self.payload_len + CRC_SIZE
        if len(self.raw) < total:
            return None
        body_len = _HDR_LEN + self.payload_len
        expected = zlib.crc32(bytes(self.raw[:body_len])) & 0xFFFFFFFF
        received = (self.raw[body_len]
                    | (self.raw[body_len + 1] << 8)
                    | (self.raw[body_len + 2] << 16)
                    | (self.raw[body_len + 3] << 24))
        frame = None
        if expected == received:
            frame = bytes((MAGIC0, MAGIC1)) + bytes(self.raw[:total])
        self.state = _ST_MAGIC_L
        self.raw = bytearray()
        self.payload_len = 0
        return frame
