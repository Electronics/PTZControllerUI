#!/usr/bin/env python3
"""
UDP-to-serial bridge for Panasonic AW-HE40 (RS-422).

Receives ASCII PTZ command strings as UDP datagrams and writes them to a
serial port, enforcing the minimum inter-command interval the camera requires.
During any cooldown window the bridge keeps only the most recently received
command, so stale joystick positions are discarded automatically.

Query protocol: prefix a command with '?' to request a response.  The bridge
strips the '?', sends the bare command to serial, waits up to QUERY_TIMEOUT
seconds for a reply, then sends the reply back to the requesting UDP address.

Run this on the machine with the RS-422 cable:

    python serial_bridge.py COM4
    python serial_bridge.py /dev/ttyUSB0 --udp-port 1259 --debug

The PTZControllerUI connects to this machine's IP on the bridge port.
"""
import argparse
import logging
import socket
import time

import serial

BRIDGE_PORT = 1259
BAUD = 38400
MIN_INTERVAL = 0.0   # seconds — Panasonic minimum between commands
QUERY_TIMEOUT = 0.25  # seconds — how long to wait for a serial response

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("bridge")


def main():
    parser = argparse.ArgumentParser(description="Panasonic AW-HE40 UDP→serial bridge")
    parser.add_argument("port", help="Serial port, e.g. COM4 or /dev/ttyUSB0")
    parser.add_argument("--udp-port", type=int, default=BRIDGE_PORT, metavar="PORT",
                        help=f"UDP port to listen on (default {BRIDGE_PORT})")
    parser.add_argument("--baud", type=int, default=BAUD,
                        help=f"Serial baud rate (default {BAUD})")
    parser.add_argument("--debug", action="store_true",
                        help="Log every command sent")
    args = parser.parse_args()

    if args.debug:
        log.setLevel(logging.DEBUG)

    ser = serial.Serial(args.port, args.baud, timeout=0)
    log.info("Opened %s at %d baud", args.port, args.baud)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", args.udp_port))
    sock.setblocking(False)
    log.info("Listening on UDP port %d  —  bridge ready", args.udp_port)

    latest = None
    last_sent = 0.0
    last_client_addr = None

    while True:
        # Drain all queued datagrams, keeping only the most recent
        try:
            while True:
                data, addr = sock.recvfrom(256)
                last_client_addr = addr
                latest = data.decode("ascii", errors="replace").strip()
                log.debug("RX %s → %r", addr, latest)
        except BlockingIOError:
            pass

        now = time.monotonic()
        if latest is not None and now - last_sent >= MIN_INTERVAL:
            is_query = latest.startswith("?")
            cmd = latest[1:] if is_query else latest
            ser.reset_input_buffer()
            ser.write((cmd + "\r").encode("ascii"))
            log.debug("TX %r", cmd)
            last_sent = now
            latest = None

            if is_query and last_client_addr is not None:
                resp = _read_serial_response(ser)
                if resp:
                    log.debug("QRY RX %r", resp)
                    sock.sendto(resp, last_client_addr)
        else:
            time.sleep(0.001)


def _read_serial_response(ser) -> bytes:
    """Read one CR-terminated response line from serial, up to QUERY_TIMEOUT."""
    buf = b""
    deadline = time.monotonic() + QUERY_TIMEOUT
    while time.monotonic() < deadline:
        waiting = ser.in_waiting
        if waiting:
            buf += ser.read(waiting)
            if b"\r" in buf:
                break
        else:
            time.sleep(0.001)
    return buf.strip()


if __name__ == "__main__":
    main()
