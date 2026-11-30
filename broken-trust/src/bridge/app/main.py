#!/usr/bin/env python3
"""AERO-02: hex-line TCP bridge to one fresh QEMU per connection, stdlib only."""
import asyncio
from pathlib import Path
import shutil
import signal
import sys

from .config import Config
from .flag_loader import load_flag,FlagError
from .ltcp_watch import LtcpStreamWatcher,is_export_success
from .qemu_mgr import QemuInstance

BANNER_LINES=('# AERO-RELAY-02 BRIDGE 1.0',
              '# send LTCP/1 frames as lowercase hex, one frame per line')


class BridgeServer:
    def __init__(self,config,flag):
        self.config,self.flag=config,flag
        self.active=0
        self.clients={}

    async def handle(self,reader,writer):
        cfg=self.config
        task=asyncio.current_task()
        if self.active>=cfg.max_sessions:
            try:await self._send_lines(writer,('# BUSY, retry',))
            except (OSError,asyncio.TimeoutError):pass
            finally:await self._close(writer)
            return
        self.active+=1
        self.clients[task]=writer
        qemu=QemuInstance(cfg.firmware,qemu_bin=cfg.qemu_bin)
        try:
            # One outer deadline covers startup, reads AND both write directions.
            await asyncio.wait_for(self._run_session(reader,writer,qemu),cfg.hard_timeout)
        except asyncio.TimeoutError:
            try:await asyncio.wait_for(self._send_lines(writer,('# TIMEOUT',)),.1)
            except (asyncio.TimeoutError,OSError):pass
        except (OSError,RuntimeError):
            try:await self._send_lines(writer,('# ERR instance unavailable; reconnect',))
            except (OSError,asyncio.TimeoutError):pass
        finally:
            await qemu.stop()
            await self._close(writer)
            self.clients.pop(task,None)
            self.active-=1

    async def _run_session(self,reader,writer,qemu):
        await self._send_lines(writer,BANNER_LINES)
        await qemu.start()
        uart_reader,uart_writer=await asyncio.open_unix_connection(qemu.sock_path)
        try:
            await self._pump(reader,writer,uart_reader,uart_writer)
        finally:
            await self._close(uart_writer)

    async def _pump(self,client_reader,client_writer,uart_reader,uart_writer):
        cfg=self.config
        watcher=LtcpStreamWatcher()
        flag_sent=False

        async def qemu_to_client():
            nonlocal flag_sent
            while True:
                chunk=await uart_reader.read(4096)
                if not chunk:return
                lines=[]
                for byte in chunk:
                    frame=watcher.feed(byte)
                    if frame is None:continue
                    lines.append(frame.hex())
                    if not flag_sent and is_export_success(frame):
                        flag_sent=True
                        lines.append('FLAG '+self.flag)
                if lines:await self._send_lines(client_writer,lines)

        async def client_to_qemu():
            bad_lines=0
            while True:
                try:
                    raw=await asyncio.wait_for(client_reader.readline(),cfg.idle_timeout)
                except ValueError:
                    await self._send_lines(client_writer,('# ERR line too long',))
                    return
                if not raw:return
                try:line=raw.decode('ascii').strip()
                except UnicodeDecodeError:line=''
                data=_parse_hex_line(line,cfg.max_line_hex)
                if data is None:
                    bad_lines+=1
                    await self._send_lines(client_writer,('# ERR malformed line',))
                    if bad_lines>=cfg.bad_lines_limit:return
                    continue
                bad_lines=0
                uart_writer.write(data)
                await asyncio.wait_for(uart_writer.drain(),min(5,cfg.idle_timeout))

        tasks={asyncio.create_task(qemu_to_client()),asyncio.create_task(client_to_qemu())}
        try:
            done,_=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            for task in done:task.result()
        finally:
            for task in tasks:task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)

    async def _send_lines(self,writer,lines):
        writer.write(('\n'.join(lines)+'\n').encode('ascii'))
        await asyncio.wait_for(writer.drain(),min(5,self.config.idle_timeout))

    @staticmethod
    async def _close(writer):
        writer.close()
        try:await asyncio.wait_for(writer.wait_closed(),.25)
        except (OSError,asyncio.TimeoutError):writer.transport.abort()

    async def close(self):
        tasks=list(self.clients)
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)


def _parse_hex_line(line,max_hex):
    if not line or len(line)>max_hex or len(line)%2:return None
    if any(c not in '0123456789abcdefABCDEF' for c in line):return None
    return bytes.fromhex(line)


async def serve(config,flag):
    app=BridgeServer(config,flag)
    stop=asyncio.Event()
    loop=asyncio.get_running_loop()
    for signum in (signal.SIGTERM,signal.SIGINT):loop.add_signal_handler(signum,stop.set)
    listener=await asyncio.start_server(app.handle,config.host,config.port,
                                       limit=config.max_line_hex+1)
    print('AERO-02 bridge listening on %s:%d'%(config.host,config.port),flush=True)
    try:
        async with listener:await stop.wait()
    finally:await app.close()


def main():
    try:
        config=Config()
        flag=load_flag(config.flag_file)
        if not Path(config.firmware).is_file() or shutil.which(config.qemu_bin) is None:
            raise ValueError('firmware or QEMU unavailable')
    except (ValueError,FlagError):
        print('FATAL: check flag file, firmware, QEMU and bridge limits',file=sys.stderr)
        return 1
    try:asyncio.run(serve(config,flag))
    except OSError:
        print('FATAL: cannot bind bridge TCP listener',file=sys.stderr)
        return 1
    return 0


if __name__=='__main__':sys.exit(main())
