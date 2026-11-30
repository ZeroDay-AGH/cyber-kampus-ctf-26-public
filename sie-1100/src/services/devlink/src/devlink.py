#!/usr/bin/env python3
"""
Link controller for the SIE-1100 lab setup.

Bridges the appliance's product serial port (a QEMU pci-serial chardev
socket) to the simulated device's serial port (a second QEMU process),
and controls whether the link is attached.

The appliance decides: its management worker reports the configured
port state here after every apply. While detached, bytes from the device
have no path into the appliance at all -- the device keeps pushing, and
its frames are dropped at this boundary. Nothing on the appliance side
declines to read them.

This is lab infrastructure, not a guest service. It holds no product
interface of its own.

usage:
    devlink.py --prod SOCK --listen SOCK --control HOST:PORT [--wire-log PATH]
"""
import argparse
import socket
import sys
import threading
import time

LOCK = threading.Lock()
STATE = {"attached": False}
STATS = {"fwd_up": 0, "fwd_down": 0, "dropped": 0}


def log(msg):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())
    sys.stderr.write("[devlink] %s %s\n" % (stamp, msg))
    sys.stderr.flush()


def gate(sock, peer, is_device, wire_log):
    """Forward sock -> peer while open; honor the attach gate."""
    try:
        while True:
            try:
                data = sock.recv(65536)
            except socket.timeout:
                # Periodic wake-up so the gate notices state changes
                # even when the wire is silent.
                continue
            except OSError:
                break
            if not data:
                break
            with LOCK:
                attached = STATE["attached"]
                if attached:
                    STATS["fwd_up" if is_device else "fwd_down"] += len(data)
                else:
                    STATS["dropped"] += len(data)
                    continue
            try:
                peer.sendall(data)
            except OSError:
                break
            if is_device and wire_log:
                try:
                    wire_log.write(data)
                    wire_log.flush()
                except OSError:
                    wire_log = None
    except OSError:
        pass
    finally:
        try:
            sock.close()
        except OSError:
            pass


def pump(client, server, wire_log):
    """Link one device-side connection to the appliance side."""
    t1 = threading.Thread(target=gate,
                          args=(client, server, True, wire_log), daemon=True)
    t2 = threading.Thread(target=gate,
                          args=(server, client, False, None), daemon=True)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    log("device disconnected")


def control_listener(addr, family):
    host, port = addr.rsplit(":", 1)
    srv = socket.socket(family, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, int(port)))
    srv.listen(4)
    log("control listening on %s" % addr)
    while True:
        conn, _ = srv.accept()
        try:
            raw = conn.recv(64).decode(errors="replace").strip().lower()
            with LOCK:
                if raw == "attach":
                    STATE["attached"] = True
                elif raw == "detach":
                    STATE["attached"] = False
                up = STATE["attached"]
            if raw == "state":
                conn.sendall(("up\n" if up else "down\n").encode())
            else:
                conn.sendall(("ok %s\n" % ("up" if up else "down")).encode())
            log("link %s (%s)" % ("up" if up else "down", raw or "query"))
        except OSError:
            pass
        finally:
            conn.close()


def stats_printer():
    while True:
        time.sleep(30)
        with LOCK:
            log("stats: to-appliance=%dB to-device=%dB dropped=%dB state=%s"
                % (STATS["fwd_up"], STATS["fwd_down"], STATS["dropped"],
                   "up" if STATE["attached"] else "down"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prod", required=True,
                    help="unix socket the appliance product UART listens on")
    ap.add_argument("--listen", required=True,
                    help="unix socket for the device QEMU to connect to")
    ap.add_argument("--control", required=True,
                    help="HOST:PORT control channel for the appliance")
    ap.add_argument("--wire-log", default=None,
                    help="optional file that mirrors device-side bytes")
    args = ap.parse_args()

    threading.Thread(target=stats_printer, daemon=True).start()

    is_unix_control = False
    host = args.control
    try:
        socket.inet_pton(socket.AF_INET, host.rsplit(":", 1)[0])
        family = socket.AF_INET
    except OSError:
        family = socket.AF_UNIX
    threading.Thread(target=control_listener,
                     args=(args.control, family), daemon=True).start()

    wire_log = open(args.wire_log, "ab") if args.wire_log else None

    # Device side first: the device QEMU connects here, so the socket
    # must exist before anything else waits on it. The appliance side
    # is started after, and reconnects across appliance reboots.
    if args.listen.startswith("/"):
        dfamily = socket.AF_UNIX
        daddr = args.listen
        try:
            import os
            os.unlink(daddr)
        except OSError:
            pass
    else:
        dfamily = socket.AF_INET
        dhost, dport = args.listen.rsplit(":", 1)
        daddr = (dhost, int(dport))
    dsrv = socket.socket(dfamily, socket.SOCK_STREAM)
    dsrv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    dsrv.bind(daddr)
    dsrv.listen(1)
    log("waiting for the device on %s" % args.listen)

    # Appliance side: connect to the product UART socket, reconnecting
    # across appliance reboots.
    prod = None

    def connect_prod():
        nonlocal prod
        while True:
            try:
                s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                s.connect(args.prod)
                s.settimeout(1.0)
                log("connected to appliance product port")
                return s
            except OSError:
                try:
                    s.close()
                except OSError:
                    pass
                time.sleep(0.5)

    prod = connect_prod()

    while True:
        client, _ = dsrv.accept()
        client.settimeout(1.0)
        log("device connected")
        # Re-establish the appliance side in case the appliance rebooted.
        try:
            prod.sendall(b"")
        except OSError:
            prod.close()
            prod = connect_prod()
        prod.settimeout(1.0)
        pump(client, prod, wire_log)


if __name__ == "__main__":
    main()
