#!/usr/bin/env python3
"""Download a time window of miniSEED from a SeedLink server (multi-station mode).

Tested against the Nanometrics Centaur embedded SeedLink server (SEEDLINK v3.1),
which requires the STATION/SELECT/TIME/END handshake.
"""
import argparse
import os
import socket
import sys
import time
from datetime import datetime, timedelta, timezone

PACKET_LEN = 520          # 8-byte SeedLink header + 512-byte miniSEED record
MINISEED_LEN = 512


def _send(sock, line, wait=0.3):
    sock.sendall(line.encode("ascii") + b"\r\n")
    time.sleep(wait)
    try:
        return sock.recv(4096)
    except socket.timeout:
        return b""


def _sl_time(dt):
    return f"{dt.year},{dt.month:02d},{dt.day:02d},{dt.hour:02d},{dt.minute:02d},{dt.second:02d}"


def download(host, port, net, station, channels, start, end, timeout=10.0):
    sock = socket.create_connection((host, port), timeout=timeout)
    sock.settimeout(timeout)

    banner = _send(sock, "HELLO")
    server = banner.decode("latin-1").strip().splitlines()[0] if banner else "?"

    resp = _send(sock, f"STATION {station} {net}")
    if b"ERROR" in resp:
        sock.close()
        raise RuntimeError(f"STATION rejected: {resp!r}")

    for chan in channels:
        r = _send(sock, f"SELECT {chan}")
        if b"OK" not in r:
            sys.stderr.write(f"warning: SELECT {chan} -> {r!r}\n")

    r = _send(sock, f"TIME {_sl_time(start)} {_sl_time(end)}")
    if b"OK" not in r:
        sock.close()
        raise RuntimeError(f"TIME rejected: {r!r}")

    sock.sendall(b"END\r\n")  # start the transfer

    buf = b""
    while True:
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            break
        buf += chunk
        # server terminates a time-window stream with a bare "END"
        tail = buf[-(PACKET_LEN + 8):]
        if tail.rstrip().endswith(b"END") and (len(buf) % PACKET_LEN) != 0:
            break
    sock.close()

    records = bytearray()
    n = 0
    i = 0
    while i + PACKET_LEN <= len(buf):
        if buf[i:i + 2] != b"SL":
            i += 1
            continue
        records += buf[i + 8:i + PACKET_LEN]
        n += 1
        i += PACKET_LEN
    return server, bytes(records), n


def parse_iso(s):
    # accept "YYYY-MM-DDTHH:MM:SS" or "YYYY-MM-DD HH:MM:SS" (UTC assumed)
    s = s.strip().replace(" ", "T")
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def main():
    ap = argparse.ArgumentParser(description="SeedLink time-window miniSEED downloader")
    ap.add_argument("--host", default=os.environ.get("SEEDLINK_HOST", "discovery.ms.ingv.it"),
                    help="SeedLink server hostname or IP (or set SEEDLINK_HOST)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("SEEDLINK_PORT", "39962")))
    ap.add_argument("--net", default="IV")
    ap.add_argument("--station", default="BAZZO")
    ap.add_argument("--channels", default="00HHZ,00HHN,00HHE",
                    help="comma-separated SeedLink selectors, e.g. 00HHZ,00HHN,00HHE")
    # Either an origin time with offsets, or an explicit start/end
    ap.add_argument("--origin", help="origin time UTC, e.g. 2026-06-13T17:28:12")
    ap.add_argument("--before", type=float, default=10.0, help="seconds before origin")
    ap.add_argument("--after", type=float, default=30.0, help="seconds after origin")
    ap.add_argument("--start", help="explicit window start UTC (overrides --origin)")
    ap.add_argument("--end", help="explicit window end UTC (overrides --origin)")
    ap.add_argument("--out", default="/data", help="output directory")
    ap.add_argument("--name", help="output filename (default auto)")
    ap.add_argument("--plot", action="store_true", help="also render a PNG next to the mseed")
    args = ap.parse_args()

    if args.start and args.end:
        start = parse_iso(args.start)
        end = parse_iso(args.end)
    elif args.origin:
        origin = parse_iso(args.origin)
        start = origin - timedelta(seconds=args.before)
        end = origin + timedelta(seconds=args.after)
    else:
        ap.error("provide --origin (with --before/--after) or both --start and --end")

    channels = [c.strip() for c in args.channels.split(",") if c.strip()]

    print(f"SeedLink {args.host}:{args.port}  {args.net}.{args.station}  {channels}")
    print(f"window {start:%Y-%m-%dT%H:%M:%S} -> {end:%Y-%m-%dT%H:%M:%S} UTC")

    server, records, n = download(args.host, args.port, args.net, args.station,
                                  channels, start, end)
    print(f"server: {server}")
    if n == 0:
        sys.stderr.write("no data received (window outside buffer, or wrong station/channels)\n")
        sys.exit(2)

    os.makedirs(args.out, exist_ok=True)
    name = args.name or (f"{args.net}.{args.station}_"
                         f"{start:%Y%m%dT%H%M%S}-{end:%H%M%S}.mseed")
    path = os.path.join(args.out, name)
    with open(path, "wb") as f:
        f.write(records)
    print(f"saved {n} records ({len(records)} bytes) -> {path}")

    if args.plot:
        from plot_waveforms import plot
        png = os.path.splitext(path)[0] + ".png"
        origin = args.origin and parse_iso(args.origin)
        plot(path, png, origin=origin)
        print(f"plot -> {png}")


if __name__ == "__main__":
    main()
