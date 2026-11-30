#!/usr/bin/env python3
# AERO-03 — bridge: serwerowa instancja organizatora.
"""AERO-03 bridge — TCP 7333, QEMU per polaczenie, FLAG po tokenie UART1.

Kolejnosc zycia sesji:
  1. ACCEPT: rezerwacja slotu polaczenia (global + per-IP) PRZED jakakolwiek
     kosztowna operacja; nadmiar -> jedna linia BUSY + rozlaczenie.
  2. Banner; oczekiwanie na PIERWSZA poprawna linie hex z absolutnym
     terminem FIRST_LINE_TIMEOUT (slowloris i polaczenia puste nie startuja
     zadnego QEMU). Niepoprawna pierwsza linia -> ERR + koniec.
  3. Dopiero po poprawnej linii: rezerwacja slotu QEMU (global + per-IP)
     + zezwolenie startu (rate limiter, czas monotoniczny) -> start QEMU
     w executorze (pętla asyncio nie blokuje).
  4. Pomping dwoch kanalow UART; ramki UART0 -> linie hex do klienta;
     token AERO3:SCUTTLE:ARMED na PRYWATNYM UART1 -> JEDNORAZOWO linia
     "FLAG <flaga>" z ograniczonym drain, PO CZYM sesja jest konczona:
     zamkniecie klienta (FLAG..EOF), potem zatrzymanie QEMU i zwolnienie
     jego slotu. Nie czekamy na rozlaczenie klienta ani IDLE.
  5. HARD_TIMEOUT zamyka klienta od ACCEPT (rowniez podczas startu i IO).
     Cleanup poza tym terminem nadal zajmuje slot QEMU do konca stopu.
  6. Sprzatanie jest idempotentne: cancel zadan,
     stop QEMU (terminate + krotkie wait + kill) w executorze, dokladnie
     jedno zwolnienie kazdego slotu, zamkniecie socketa z timeoutem.

Protokol linii (klient<->bridge) bez zmian: ramki LTCP/1 jako male hex,
linie '#' to komentarze, bridge NIE waliduje CRC (to robi urzadzenie).
Bridge NIGDY nie loguje flagi ani tresci ramek.
"""

import asyncio
from dataclasses import dataclass, field
import signal
import sys

from .config import Config, ConfigError
from .flag_loader import load_flag
from .limits import Limits, BusyError
from .ltcp_watch import LtcpStreamWatcher
from .supervisor_watch import SupervisorWatch
from .qemu_mgr import QemuInstance, stop_all

BANNER_LINES = (
    "# AERO-CORE-03 BRIDGE 1.0",
    "# wyslij ramki LTCP/1 jako male hex, jedna ramke na linie",
)


class BridgeServer(object):
    def __init__(self, config, flag):
        self.config = config
        self.flag = flag
        self.limits = Limits(config)
        self._sessions = set()
        self._cleanups = set()

    async def handle(self, reader, writer):
        cfg = self.config
        loop = asyncio.get_running_loop()
        accepted = loop.time()
        peer = writer.get_extra_info("peername")
        ip = peer[0] if peer else "?"
        task = asyncio.current_task()
        self._sessions.add(task)
        conn_ticket = None
        resources = _SessionResources()
        try:
            try:
                conn_ticket = await self.limits.acquire_conn(ip)
            except BusyError as exc:
                await self._send_lines(writer, ("# BUSY %s, retry" % exc,),
                                       timeout=min(2.0, cfg.drain_timeout))
                return
            # Jeden termin obejmuje banner, pierwsza linie, start i cale IO.
            # Cleanup moze trwac dluzej, ale klient jest juz rozlaczony,
            # a slot QEMU pozostaje zajety az do rzeczywistego stopu.
            await asyncio.wait_for(
                self._run_session(reader, writer, ip, accepted, resources),
                timeout=max(0.0, accepted + cfg.hard_timeout - loop.time()))
        except asyncio.TimeoutError:
            # close() moze czekac bez konca na flush do nieczytajacego peer'a.
            self._abort(writer)
        except (ConnectionError, BrokenPipeError):
            pass
        except asyncio.CancelledError:
            self._abort(writer)
            raise
        except Exception as exc:  # brama sesji; nie loguj danych klienta
            print("bridge: blad sesji (%s)" % type(exc).__name__,
                  file=sys.stderr, flush=True)
        finally:
            # FLAG zostala juz drainowana. EOF nie czeka na stop emulatora.
            writer.close()
            cleanup = asyncio.create_task(
                self._cleanup(writer, ip, conn_ticket, resources,
                              accepted + cfg.hard_timeout))
            self._cleanups.add(cleanup)
            cleanup.add_done_callback(self._cleanup_done)
            try:
                await asyncio.shield(cleanup)
            finally:
                self._sessions.discard(task)

    async def _run_session(self, reader, writer, ip, accepted, resources):
        cfg = self.config
        loop = asyncio.get_running_loop()
        await self._send_lines(writer, BANNER_LINES, timeout=cfg.drain_timeout)
        line = await self._read_first_line(
            reader, accepted + cfg.first_line_timeout)
        if line is None:
            return
        data = _parse_hex_line(line, cfg.max_line_hex)
        if data is None:
            await self._send_lines(writer, ("# ERR malformed line",),
                                   timeout=cfg.drain_timeout)
            return
        try:
            resources.qemu_ticket = await self.limits.acquire_qemu(ip)
            await self.limits.allow_qemu_start(ip)
        except BusyError as exc:
            # Zachowaj ticket, jesli slot przyznano przed odmowa rate limitera.
            await self._send_lines(writer, ("# BUSY %s, retry" % exc,),
                                   timeout=cfg.drain_timeout)
            return

        qemu = resources.qemu = QemuInstance(cfg.firmware, qemu_bin=cfg.qemu_bin)
        await self._start_qemu(loop, qemu)
        uart0_reader, uart0_writer = await asyncio.open_unix_connection(qemu.sock0_path)
        resources.uart_writers.append(uart0_writer)
        await self._run_qemu_operation(loop, qemu.wait_sock1)
        uart1_reader, uart1_writer = await asyncio.open_unix_connection(qemu.sock1_path)
        resources.uart_writers.append(uart1_writer)
        await self._pump(reader, writer, uart0_reader, uart0_writer,
                         uart1_reader, accepted + cfg.hard_timeout,
                         first_data=data)

    def _cleanup_done(self, task):
        self._cleanups.discard(task)
        if not task.cancelled() and task.exception() is not None:
            # Nie zwalniamy slotu emulatora, ktorego stop sie nie powiodl.
            print("bridge: blad sprzatania (%s)" % type(task.exception()).__name__,
                  file=sys.stderr, flush=True)

    async def _cleanup(self, writer, ip, conn_ticket, resources, deadline):
        for uart in resources.uart_writers:
            uart.close()
        await self._close(writer, timeout=min(
            5.0, max(0.0, deadline - asyncio.get_running_loop().time())))
        if conn_ticket is not None:
            await self.limits.release_conn(ip, conn_ticket)
        if resources.qemu is not None:
            await self._stop_qemu(asyncio.get_running_loop(), resources.qemu)
        if resources.qemu_ticket is not None:
            await self.limits.release_qemu(ip, resources.qemu_ticket)
        await asyncio.gather(*(self._close(w) for w in resources.uart_writers))

    async def close(self):
        """Zakoncz sesje i poczekaj na cleanup PRZED zamknieciem petli."""
        sessions = list(self._sessions)
        for task in sessions:
            task.cancel()
        await asyncio.gather(*sessions, return_exceptions=True)
        while self._cleanups:
            await asyncio.gather(*list(self._cleanups), return_exceptions=True)

    async def _run_qemu_operation(self, loop, operation):
        future = loop.run_in_executor(None, operation)
        # Future nie moze zniknac przy anulowaniu asyncio: watek nadal zyje.
        # Odbierz rowniez jego ewentualny pozniejszy wyjatek.
        future.add_done_callback(_consume_exception)
        done, _ = await asyncio.wait([future], timeout=self.config.qemu_start_wait)
        if not done:
            raise asyncio.TimeoutError
        return future.result()

    async def _start_qemu(self, loop, qemu):
        await self._run_qemu_operation(loop, qemu.start)

    async def _stop_qemu(self, loop, qemu):
        qemu.request_stop()  # Event: nie czeka na Popen ani blokade watku
        await loop.run_in_executor(None, qemu.stop)

    async def _read_first_line(self, reader, deadline):
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            return None
        try:
            raw = await asyncio.wait_for(reader.readline(), timeout=remaining)
        except asyncio.TimeoutError:
            return None
        return raw.decode("ascii", "replace").strip() if raw else None

    async def _pump(self, client_reader, client_writer,
                    uart0_reader, uart0_writer, uart1_reader,
                    deadline, first_data=None):
        cfg = self.config
        watcher = LtcpStreamWatcher()
        supervisor = SupervisorWatch()
        flag_sent = False

        async def client_to_uart():
            bad_lines = 0
            if first_data is not None:
                uart0_writer.write(first_data)
                await asyncio.wait_for(uart0_writer.drain(), cfg.drain_timeout)
            while True:
                try:
                    raw = await asyncio.wait_for(client_reader.readline(),
                                                 cfg.idle_timeout)
                except asyncio.TimeoutError:
                    if not flag_sent:
                        await self._send_lines(client_writer, ("# TIMEOUT",),
                                               timeout=cfg.drain_timeout)
                    return
                if not raw or flag_sent:
                    return
                line = raw.decode("ascii", "replace").strip()
                if not line:
                    continue
                data = _parse_hex_line(line, cfg.max_line_hex)
                if data is None:
                    bad_lines += 1
                    await self._send_lines(client_writer, ("# ERR malformed line",),
                                           timeout=cfg.drain_timeout)
                    if bad_lines >= cfg.bad_lines_limit:
                        return
                    continue
                bad_lines = 0
                uart0_writer.write(data)
                await asyncio.wait_for(uart0_writer.drain(), cfg.drain_timeout)

        async def uart0_to_client():
            while True:
                chunk = await uart0_reader.read(4096)
                if not chunk or flag_sent:
                    return
                lines = []
                for byte in chunk:
                    frame = watcher.feed(byte)
                    if frame is not None:
                        lines.append(frame.hex())
                if lines:
                    await self._send_lines(client_writer, lines,
                                           timeout=cfg.drain_timeout)

        async def uart1_to_flag():
            nonlocal flag_sent
            while True:
                chunk = await uart1_reader.read(4096)
                if not chunk:
                    return
                for byte in chunk:
                    if supervisor.feed(byte) and not flag_sent:
                        flag_sent = True
                        print("bridge: sekwencja autodestrukcji potwierdzona "
                              "(kanal supervisorowy)", flush=True)
                        await self._send_lines(client_writer,
                                               ("FLAG %s" % self.flag,),
                                               timeout=cfg.drain_timeout)
                        return

        tasks = [asyncio.create_task(fn()) for fn in
                 (client_to_uart, uart0_to_client, uart1_to_flag)]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if flag_sent:
                # Sukces ma pierwszenstwo przed koncem drugiego kanalu.
                # Zatrzymaj pozostale wyjscia i pozwol FLAG dokonczyc drain
                # (ograniczony DRAIN_TIMEOUT i nadrzednym HARD_TIMEOUT).
                for task in tasks[:2]:
                    task.cancel()
                await tasks[2]
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    @staticmethod
    async def _send_lines(writer, lines, timeout=10.0):
        for text in lines:
            writer.write((text + "\n").encode("ascii"))
        await asyncio.wait_for(writer.drain(), timeout=timeout)

    @staticmethod
    async def _close(writer, timeout=5.0):
        writer.close()
        if timeout <= 0:
            BridgeServer._abort(writer)
            return
        try:
            await asyncio.wait_for(writer.wait_closed(), timeout=timeout)
        except (OSError, asyncio.TimeoutError):
            BridgeServer._abort(writer)

    @staticmethod
    def _abort(writer):
        transport = getattr(writer, "transport", None)
        if transport is not None:
            transport.abort()
        else:
            writer.close()


@dataclass
class _SessionResources:
    qemu: object = None
    qemu_ticket: object = None
    uart_writers: list = field(default_factory=list)


def _consume_exception(future):
    if not future.cancelled():
        future.exception()


def _parse_hex_line(line, max_hex):
    """Linia hex -> bajty ramki; None przy bledzie (BEZ interpretacji CRC)."""
    if not line or len(line) > max_hex or len(line) % 2 != 0:
        return None
    try:
        return bytes.fromhex(line)
    except ValueError:
        return None


def main():
    try:
        config = Config().validate()
    except ConfigError as exc:
        print("FATAL: konfiguracja: %s" % exc, file=sys.stderr)
        return 1
    try:
        flag = load_flag(config.flag_file)
    except Exception as exc:  # noqa: BLE001 — brama startowa
        print("FATAL: %s" % exc, file=sys.stderr)
        return 1
    print("bridge: flaga OK, firmware=%s, port=%d" % (config.firmware,
          config.port), flush=True)
    print("bridge: limity: conns=%d/ip=%d qemu=%d/ip=%d "
          "rate=%g/%g burst=%g/%g first_line=%gs idle=%gs hard=%gs"
          % (config.max_connections, config.max_conns_per_ip,
             config.max_qemus, config.max_qemus_per_ip,
             config.qemu_start_rate, config.qemu_start_rate_per_ip,
             config.qemu_start_burst, config.qemu_start_burst_per_ip,
             config.first_line_timeout, config.idle_timeout,
             config.hard_timeout), flush=True)

    server = BridgeServer(config, flag)

    async def run():
        # limit bufora readline: nadmiarowa linia nie laduje w pamiec
        srv = await asyncio.start_server(server.handle, config.host,
                                         config.port, limit=16384)
        addrs = ", ".join(str(sock.getsockname()) for sock in srv.sockets)
        print("bridge: nasluch na %s" % addrs, flush=True)
        stopping = asyncio.Event()
        loop = asyncio.get_running_loop()
        loop.add_signal_handler(signal.SIGTERM, stopping.set)
        try:
            async with srv:
                await stopping.wait()
        finally:
            await server.close()
            loop.remove_signal_handler(signal.SIGTERM)

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    finally:
        stop_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
