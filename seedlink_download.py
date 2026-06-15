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


class SeedLinkError(RuntimeError):
    """A SeedLink server refused or dropped the connection."""


def _send(sock, line, wait=0.3):
    try:
        sock.sendall(line.encode("ascii") + b"\r\n")
        time.sleep(wait)
        return sock.recv(4096)
    except socket.timeout:
        return b""
    except (BrokenPipeError, ConnectionResetError) as exc:
        # the server closed the connection mid-handshake
        raise SeedLinkError(
            f"connection closed by the server while sending {line.split()[0]!r} "
            f"({exc}). The SeedLink server is reachable but rejected the session - "
            f"it may restrict access by IP or require a tunnel into its network."
        ) from exc


def _sl_time(dt):
    return f"{dt.year},{dt.month:02d},{dt.day:02d},{dt.hour:02d},{dt.minute:02d},{dt.second:02d}"


def download(host, port, net, station, channels, start, end, timeout=10.0):
    sock = socket.create_connection((host, port), timeout=timeout)
    sock.settimeout(timeout)

    banner = _send(sock, "HELLO")
    if not banner or b"ERROR" in banner:
        sock.close()
        raise SeedLinkError(
            f"server did not accept HELLO (replied {banner!r}). The host is reachable "
            f"but is not serving SeedLink to this client - it may restrict access by IP "
            f"or require a tunnel into its network."
        )
    server = banner.decode("latin-1").strip().splitlines()[0]

    resp = _send(sock, f"STATION {station} {net}")
    if b"OK" not in resp:
        sock.close()
        raise SeedLinkError(
            f"STATION {net}.{station} rejected (replied {resp!r}); "
            f"the station may not be served by this server."
        )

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


def split_channels(s):
    """Split a channel argument into codes; accepts ',' or '.' as separators.

    e.g. "HHZ,HHN,HHE" or "HHZ.HHN" -> ["HHZ", "HHN", "HHE"] / ["HHZ", "HHN"].
    """
    return [c.strip() for c in s.replace(".", ",").split(",") if c.strip()]


def safe_loc(loc):
    """Filesystem-friendly location token: a blank location becomes '--'."""
    loc = (loc or "").strip()
    return loc if loc not in ("", "--") else "--"


def selector(loc, cha):
    """Build a SeedLink selector from a location and channel code.

    SeedLink concatenates the (2-char) location and (3-char) channel codes, e.g.
    loc="00", cha="HHZ" -> "00HHZ". A blank/omitted location yields a bare channel
    code, which the server matches against any location.
    """
    loc = (loc or "").strip()
    if loc in ("", "--"):
        return cha
    return f"{loc}{cha}"


def main():
    ap = argparse.ArgumentParser(description="SeedLink time-window miniSEED downloader")
    ap.add_argument("--host", default=os.environ.get("SEEDLINK_HOST"),
                    help="SeedLink server hostname or IP (required; or set SEEDLINK_HOST)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("SEEDLINK_PORT", "39962")),
                    help="SeedLink server port (default 39962)")
    ap.add_argument("--net", required=True, help="network code, e.g. IV")
    ap.add_argument("--sta", required=True, help="station code, e.g. MSSA")
    ap.add_argument("--cha", required=True,
                    help="channel code(s); one or more separated by ',' or '.', "
                         "e.g. HHZ,HHN,HHE or HHZ.HHN")
    ap.add_argument("--loc", help="location code, e.g. 00 (optional; omit for any location)")
    # Either an origin time with offsets, or an explicit start/end
    ap.add_argument("--origin", help="origin time UTC, e.g. 2026-06-13T17:28:12")
    ap.add_argument("--before", type=float, default=10.0, help="seconds before origin")
    ap.add_argument("--after", type=float, default=30.0, help="seconds after origin")
    ap.add_argument("--start", help="explicit window start UTC (overrides --origin)")
    ap.add_argument("--end", help="explicit window end UTC (overrides --origin)")
    ap.add_argument("--out", default="/data", help="output directory")
    ap.add_argument("--name", help="output filename (default auto; mseed format only)")
    ap.add_argument("--format", default="mseed", choices=["mseed", "sac"],
                    help="output format (default mseed; sac is converted via ObsPy, "
                         "one file per channel)")
    ap.add_argument("--plot", action="store_true", help="also render a PNG next to the output")
    args = ap.parse_args()

    if not args.host:
        ap.error("--host is required (or set the SEEDLINK_HOST environment variable)")

    if args.start and args.end:
        start = parse_iso(args.start)
        end = parse_iso(args.end)
    elif args.origin:
        origin = parse_iso(args.origin)
        start = origin - timedelta(seconds=args.before)
        end = origin + timedelta(seconds=args.after)
    else:
        ap.error("provide --origin (with --before/--after) or both --start and --end")

    chans = split_channels(args.cha)
    if not chans:
        ap.error("--cha is empty")
    selectors = [selector(args.loc, c) for c in chans]

    print(f"SeedLink {args.host}:{args.port}  {args.net}.{args.sta} "
          f"loc={safe_loc(args.loc)} {chans}")
    print(f"window {start:%Y-%m-%dT%H:%M:%S} -> {end:%Y-%m-%dT%H:%M:%S} UTC")

    try:
        server, records, n = download(args.host, args.port, args.net, args.sta,
                                      selectors, start, end)
    except SeedLinkError as exc:
        sys.stderr.write(f"error: {exc}\n")
        sys.exit(2)
    print(f"server: {server}")
    if n == 0:
        sys.stderr.write("no data received (window outside buffer, or wrong station/channels)\n")
        sys.exit(2)

    os.makedirs(args.out, exist_ok=True)
    stem = f"{args.net}.{args.sta}_{start:%Y%m%dT%H%M%S}-{end:%H%M%S}"
    plot_source = tmp_path = None

    if args.format == "mseed":
        # raw passthrough: the records already are valid miniSEED
        name = args.name or f"{stem}.mseed"
        plot_source = os.path.join(args.out, name)
        with open(plot_source, "wb") as f:
            f.write(records)
        print(f"saved {n} records ({len(records)} bytes) -> {plot_source}")
    else:
        # SAC holds a single trace per file, so convert and split by channel
        import io
        from obspy import read as _read
        st = _read(io.BytesIO(records))
        st.merge(method=1)
        for cha_stream in {tr.id for tr in st}:
            traces = st.select(id=cha_stream).split()
            multi = len(traces) > 1
            for idx, tr in enumerate(traces, start=1):
                suffix = f"__part{idx}" if multi else ""
                path = os.path.join(args.out, f"{cha_stream}__{stem}{suffix}.sac")
                tr.write(path, format="SAC")
                print(f"saved {cha_stream} -> {path}  ({os.path.getsize(path)} bytes)")
        if args.plot:
            # plot() reads a file; hand it the stream via a temporary miniSEED
            import tempfile
            tmp = tempfile.NamedTemporaryFile(suffix=".mseed", delete=False)
            st.split().write(tmp.name, format="MSEED")
            tmp.close()
            plot_source = tmp_path = tmp.name

    if args.plot:
        from plot_waveforms import plot
        png = os.path.join(args.out, f"{stem}.png")
        origin = args.origin and parse_iso(args.origin)
        plot(plot_source, png, origin=origin)
        print(f"plot -> {png}")

    if tmp_path:
        os.unlink(tmp_path)


if __name__ == "__main__":
    main()
