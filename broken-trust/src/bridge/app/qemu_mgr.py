"""Async lifetime of one real firmware instance; private UART socket per client."""
import asyncio
from pathlib import Path
import shutil
import tempfile


class QemuInstance:
    def __init__(self, firmware, qemu_bin='qemu-system-arm', machine='mps2-an385',
                 prefix='aero02-bridge-'):
        self.firmware,self.qemu_bin,self.machine=firmware,qemu_bin,machine
        self.prefix=prefix
        self.process=None
        self.sock_path=None
        self._tmpdir=None

    async def start(self,timeout=10):
        if not Path(self.firmware).is_file():
            raise RuntimeError('firmware file is unavailable')
        self._tmpdir=tempfile.mkdtemp(prefix=self.prefix)
        self.sock_path=str(Path(self._tmpdir)/'uart.sock')
        try:
            creation=asyncio.create_task(asyncio.create_subprocess_exec(
                self.qemu_bin,'-M',self.machine,'-kernel',self.firmware,
                '-display','none','-monitor','none','-nic','user,restrict=on','-chardev',
                'socket,id=uart0,path=%s,server=on,wait=on'%self.sock_path,
                '-serial','chardev:uart0','-serial','null','-serial','null','-serial','null',
                '-no-reboot',stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL))
            # Retain ownership even if the session expires during process creation.
            try:
                self.process=await asyncio.shield(creation)
            except asyncio.CancelledError:
                self.process=await creation
                raise
            deadline=asyncio.get_running_loop().time()+timeout
            while not Path(self.sock_path).exists():
                if self.process.returncode is not None:
                    raise RuntimeError('QEMU exited during startup')
                if asyncio.get_running_loop().time()>=deadline:
                    raise RuntimeError('QEMU startup timed out')
                await asyncio.sleep(.01)
        except BaseException:
            await self.stop()
            raise

    async def stop(self):
        process,self.process=self.process,None
        try:
            if process is not None:
                if process.returncode is None:
                    try:process.terminate()
                    except ProcessLookupError:pass
                try:
                    await asyncio.wait_for(process.wait(),2)
                except asyncio.TimeoutError:
                    try:process.kill()
                    except ProcessLookupError:pass
                    await process.wait()
        finally:
            if self._tmpdir is not None:
                shutil.rmtree(self._tmpdir,ignore_errors=True)
                self._tmpdir=None
                self.sock_path=None
