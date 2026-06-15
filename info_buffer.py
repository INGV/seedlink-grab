#!/usr/bin/env python3
"""Query a SeedLink server with INFO STREAMS and report each channel's buffer extent.

The server answers INFO requests with a sequence of 512-byte miniSEED log records
whose data payload is ASCII XML. We reassemble that XML (extracting each record's
data section via the SEED fixed-header offsets) and print, per channel, the oldest
(begin_time) and newest (end_time) data still held in the ring buffer.
"""
import argparse
import os
import socket
import struct
import sys
import xml.etree.ElementTree as ET

from seedlink_download import _send

REC = 512  # miniSEED record length used by the SeedLink INFO response


def fetch_info(host, port, level="STREAMS", timeout=10.0):
    sock = socket.create_connection((host, port), timeout=timeout)
    sock.settimeout(timeout)
    banner = _send(sock, "HELLO")
    server = banner.decode("latin-1").strip().splitlines()[0] if banner else "?"

    sock.sendall(f"INFO {level}\r\n".encode("ascii"))
    buf = b""
    while True:
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            break
        buf += chunk
    sock.close()
    return server, buf


def extract_xml(buf):
    """Reassemble the ASCII XML carried in the INFO miniSEED records."""
    out = bytearray()
    i = 0
    n = len(buf)
    while i + 8 <= n:
        # INFO records may be wrapped in the 8-byte "SL" SeedLink header.
        if buf[i:i + 2] == b"SL" and i + 8 + REC <= n:
            rec = buf[i + 8:i + 8 + REC]
            i += 8 + REC
        elif i + REC <= n:
            rec = buf[i:i + REC]
            i += REC
        else:
            break
        if len(rec) < 48:
            continue
        # SEED fixed header: number of samples @30, data start offset @44.
        # Try both byte orders; pick the one giving a plausible data section.
        doff = nsamp = None
        for endian in (">", "<"):
            ns = struct.unpack(endian + "H", rec[30:32])[0]
            do = struct.unpack(endian + "H", rec[44:46])[0]
            if 48 <= do < REC and 0 < ns <= REC - do:
                doff, nsamp = do, ns
                break
        if doff is None:
            out += rec[56:].rstrip(b"\x00")  # fallback: skip header + blockette 1000
        else:
            out += rec[doff:doff + nsamp]
    return out.decode("latin-1", errors="replace")


def parse_streams(xml_text):
    start = xml_text.find("<seedlink")
    if start < 0:
        start = xml_text.find("<")
    end = xml_text.rfind("</seedlink>")
    end = end + len("</seedlink>") if end >= 0 else xml_text.rfind(">") + 1
    doc = xml_text[start:end] if start >= 0 else xml_text
    root = ET.fromstring(doc)

    rows = []
    for st in root.iter("station"):
        net = st.get("network", "")
        sta = st.get("name", "")
        for stream in st.findall("stream"):
            loc = stream.get("location", "")
            seed = stream.get("seedname") or stream.get("seedchannel") or ""
            begin = stream.get("begin_time", "")
            endt = stream.get("end_time", "")
            rows.append((net, sta, loc, seed, begin, endt))
    return rows


def main():
    ap = argparse.ArgumentParser(
        description="Report the SeedLink ring-buffer extent (oldest/newest data per channel)")
    ap.add_argument("--host", default=os.environ.get("SEEDLINK_HOST"),
                    help="SeedLink server hostname or IP (required; or set SEEDLINK_HOST)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("SEEDLINK_PORT", "39962")),
                    help="SeedLink server port (default 39962)")
    ap.add_argument("--net", help="filter by network code")
    ap.add_argument("--sta", help="filter by station code")
    ap.add_argument("--level", default="STREAMS", choices=["STREAMS", "STATIONS"],
                    help="INFO level (default STREAMS)")
    ap.add_argument("--raw", action="store_true", help="dump the raw INFO XML and exit")
    args = ap.parse_args()

    if not args.host:
        ap.error("--host is required (or set the SEEDLINK_HOST environment variable)")

    server, buf = fetch_info(args.host, args.port, level=args.level)
    print(f"server: {server}  ({len(buf)} bytes)")
    if not buf:
        sys.stderr.write("no INFO response received\n")
        sys.exit(2)

    xml_text = extract_xml(buf)
    if args.raw:
        print(xml_text)
        return

    try:
        rows = parse_streams(xml_text)
    except ET.ParseError as exc:
        sys.stderr.write(f"could not parse INFO XML ({exc}); try --raw\n")
        sys.exit(2)

    if args.net:
        rows = [r for r in rows if r[0] == args.net]
    if args.sta:
        rows = [r for r in rows if r[1] == args.sta]

    if not rows:
        sys.stderr.write("no streams found (check --net/--sta, or try --raw)\n")
        sys.exit(2)

    print(f"{'CHANNEL':<22} {'BEGIN (UTC)':<22} {'END (UTC)':<22}")
    oldest = None
    for net, sta, loc, seed, begin, endt in sorted(rows):
        cid = f"{net}.{sta}.{loc or '--'}.{seed}"
        print(f"{cid:<22} {begin:<22} {endt:<22}")
        if begin and (oldest is None or begin < oldest):
            oldest = begin
    if oldest:
        print(f"\noldest data available in buffer: {oldest} UTC")


if __name__ == "__main__":
    main()
