#!/usr/bin/env python3
"""Download a time window from a SeedLink server and write ONE miniSEED per channel.

Given a single NET/STA, an optional LOC, and one or more channels, this connects to
the SeedLink server (reusing the handshake in seedlink_download.py), splits the
returned records by trace id with ObsPy, and writes one file per channel into the
output directory (a Docker bind volume in the containerized usage).

Output naming: NET.STA.LOC.CHA__<start>-<end>.mseed
"""
import argparse
import io
import os
import sys

from obspy import read

from seedlink_download import (
    SeedLinkError, download, parse_iso, safe_loc, selector, split_channels)


def main():
    ap = argparse.ArgumentParser(
        description="Download a SeedLink time window and save one miniSEED per channel")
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
    ap.add_argument("--start", required=True, help="window start UTC, e.g. 2026-06-13T17:28:02")
    ap.add_argument("--end", required=True, help="window end UTC, e.g. 2026-06-13T17:28:42")
    ap.add_argument("--out", default="/data", help="output directory (bind volume)")
    ap.add_argument("--format", default="mseed", choices=["mseed", "sac"],
                    help="output format (default mseed; sac is converted via ObsPy)")
    args = ap.parse_args()

    if not args.host:
        ap.error("--host is required (or set the SEEDLINK_HOST environment variable)")

    start = parse_iso(args.start)
    end = parse_iso(args.end)
    channels = split_channels(args.cha)
    if not channels:
        ap.error("--cha is empty")

    selectors = [selector(args.loc, c) for c in channels]

    print(f"SeedLink {args.host}:{args.port}  {args.net}.{args.sta} "
          f"loc={safe_loc(args.loc)} {channels}")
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

    # Parse the concatenated raw records and split by channel (trace id).
    st = read(io.BytesIO(records))
    st.merge(method=1)  # stitch contiguous records per channel
    print(f"received {n} records, {len(st)} channel stream(s)")

    fmt = args.format.lower()
    ext = fmt
    obspy_fmt = "MSEED" if fmt == "mseed" else "SAC"

    os.makedirs(args.out, exist_ok=True)
    written = 0
    for cha in channels:
        sub = st.select(network=args.net, station=args.sta, channel=cha)
        if len(sub) == 0:
            sys.stderr.write(f"warning: no data for channel {cha}\n")
            continue
        loc_tok = safe_loc(sub[0].stats.location)  # use the actual data location
        stem = (f"{args.net}.{args.sta}.{loc_tok}.{cha}__"
                f"{start:%Y%m%dT%H%M%S}-{end:%Y%m%dT%H%M%S}")
        # split() undoes merge masking so gappy data writes cleanly
        traces = sub.split()
        if fmt == "sac" and len(traces) > 1:
            # SAC holds a single trace per file; emit one file per contiguous segment
            for idx, tr in enumerate(traces, start=1):
                path = os.path.join(args.out, f"{stem}__part{idx}.{ext}")
                tr.write(path, format=obspy_fmt)
                print(f"saved {cha:>4} -> {path}  ({os.path.getsize(path)} bytes)")
        else:
            path = os.path.join(args.out, f"{stem}.{ext}")
            traces.write(path, format=obspy_fmt)
            print(f"saved {cha:>4} -> {path}  ({os.path.getsize(path)} bytes)")
        written += 1

    if written == 0:
        sys.stderr.write("no channel files written\n")
        sys.exit(2)
    print(f"done: {written} file(s) in {args.out}")


if __name__ == "__main__":
    main()
