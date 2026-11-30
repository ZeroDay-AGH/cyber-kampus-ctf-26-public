# AERO-03 — obserwator prywatnego kanalu supervisorowego (UART1).
"""Skanowanie linii ASCII z UART1; wykrycie tokenu sekwencji autodestrukcji.

Token (dokladna linia): AERO3:SCUTTLE:ARMED
Detekcja tokenu jest JEDYNYM zrodlem sygnalu sukcesu dla bridge'a —
kanal UART1 nie jest przekazywany do klienta i klient nie moze na niego
pisac, wiec sygnalu nie da sie sfalszowac z zewnatrz.
"""

TOKEN = "AERO3:SCUTTLE:ARMED"


class SupervisorWatch(object):
    """Akumulator linii; detected raz po pierwszym wystapieniu tokenu."""

    def __init__(self):
        self._buf = bytearray()
        self.detected = False

    def feed(self, byte):
        """Jeden bajt UART1; zwraca True w chwili wykrycia tokenu."""
        if self.detected:
            return False
        if byte in (0x0A, 0x0D):
            line = self._buf.decode("ascii", "replace").strip()
            self._buf = bytearray()
            if line == TOKEN:
                self.detected = True
                return True
            return False
        self._buf.append(byte)
        # zabezpieczenie przed nadmiarowo dluga linia bez konca
        if len(self._buf) > 256:
            self._buf = self._buf[-64:]
        return False
