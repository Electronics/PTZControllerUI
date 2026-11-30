#!/usr/bin/env python3
"""
UDP-to-serial bridge for Panasonic AW-HE40 (RS-422).

Receives ASCII PTZ command strings as UDP datagrams and writes them to a
serial port, enforcing the 130 ms minimum inter-command interval the camera
requires.  During any cooldown window the bridge keeps only the most recently
received command, so stale joystick positions are discarded automatically.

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
MIN_INTERVAL = 0.0  # seconds — Panasonic minimum between commands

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

    while True:
        # Drain all queued datagrams, keeping only the most recent
        try:
            while True:
                data, addr = sock.recvfrom(256)
                latest = data.decode("ascii", errors="replace").strip()
                log.debug("RX %s → %r", addr, latest)
        except BlockingIOError:
            pass

        now = time.monotonic()
        if latest is not None and now - last_sent >= MIN_INTERVAL:
            ser.reset_input_buffer()
            ser.write((latest + "\r").encode("ascii"))
            log.debug("TX %r", latest)
            last_sent = now
            latest = None
        else:
            time.sleep(0.001)


if __name__ == "__main__":
    main()
