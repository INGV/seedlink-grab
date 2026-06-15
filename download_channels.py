#!/usr/bin/env python3
"""Download a time window from a SeedLink server and write ONE miniSEED per channel.

Given an explicit start/end window and a NET/STA/CHA/LOC selection, this connects
to the SeedLink server (reusing the multi-station handshake in seedlink_download.py),
splits the returned records by trace id with ObsPy, and writes one file per channel
into the output directory (a Docker bind volume in the containerized usage).

Output naming: NET.STA.LOC.CHA__<start>-<end>.mseed
"""
import argparse
import io
import os
import sys
from datetime import timezone

from obspy import read

from seedlink_download import download, parse_iso


def _selector(loc, cha):
    """Build a SeedLink selector from a location and channel code.

    SeedLink concatenates the (2-char) location and (3-char) channel codes, e.g.
    loc="00", cha="HHZ" -> "00HHZ". A blank/"--" location yields a bare channel.
    """
    loc = (loc or "").strip()
    if loc in ("", "--"):
        return cha
    return f"{loc}{cha}"


def _safe_loc(loc):
    """Filesystem-friendly location token: blank location becomes '--'."""
    loc = (loc or "").strip()
    return loc if loc not in ("", "--") else "--"


def main():
    ap = argparse.ArgumentParser(
        description="Download a SeedLink time window and save one miniSEED per channel")
    ap.add_argument("--host", default=os.environ.get("SEEDLINK_HOST", "discovery.ms.ingv.it"),
                    help="SeedLink server hostname or IP (or set SEEDLINK_HOST)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("SEEDLINK_PORT", "39962")))
    ap.add_argument("--net", required=True, help="network code, e.g. IV")
    ap.add_argument("--sta", required=True, help="station code, e.g. BAZZO")
    ap.add_argument("--cha", required=True,
                    help="comma-separated channel codes, e.g. HHZ,HHN,HHE")
    ap.add_argument("--loc", default="00",
                    help="location code, e.g. 00 (use '--' or '' for blank)")
    ap.add_argument("--start", required=True, help="window start UTC, e.g. 2026-06-13T17:28:02")
    ap.add_argument("--end", required=True, help="window end UTC, e.g. 2026-06-13T17:28:42")
    ap.add_argument("--out", default="/data", help="output directory (bind volume)")
    args = ap.parse_args()

    start = parse_iso(args.start)
    end = parse_iso(args.end)
    channels = [c.strip() for c in args.cha.split(",") if c.strip()]
    if not channels:
        ap.error("--cha is empty")

    selectors = [_selector(args.loc, c) for c in channels]

    print(f"SeedLink {args.host}:{args.port}  {args.net}.{args.sta} "
          f"loc={_safe_loc(args.loc)} {channels}")
    print(f"window {start:%Y-%m-%dT%H:%M:%S} -> {end:%Y-%m-%dT%H:%M:%S} UTC")

    server, records, n = download(args.host, args.port, args.net, args.sta,
                                  selectors, start, end)
    print(f"server: {server}")
    if n == 0:
        sys.stderr.write("no data received (window outside buffer, or wrong station/channels)\n")
        sys.exit(2)

    # Parse the concatenated raw records and split by channel (trace id).
    st = read(io.BytesIO(records))
    st.merge(method=1)  # stitch contiguous records per channel
    print(f"received {n} records, {len(st)} channel stream(s)")

    os.makedirs(args.out, exist_ok=True)
    written = 0
    for cha in channels:
        sub = st.select(network=args.net, station=args.sta, channel=cha)
        if len(sub) == 0:
            sys.stderr.write(f"warning: no data for channel {cha}\n")
            continue
        loc_tok = _safe_loc(args.loc)
        name = (f"{args.net}.{args.sta}.{loc_tok}.{cha}__"
                f"{start:%Y%m%dT%H%M%S}-{end:%Y%m%dT%H%M%S}.mseed")
        path = os.path.join(args.out, name)
        # split() undoes merge masking so gappy data writes as valid miniSEED
        sub.split().write(path, format="MSEED")
        size = os.path.getsize(path)
        print(f"saved {cha:>4} -> {path}  ({size} bytes)")
        written += 1

    if written == 0:
        sys.stderr.write("no channel files written\n")
        sys.exit(2)
    print(f"done: {written} file(s) in {args.out}")


if __name__ == "__main__":
    main()
