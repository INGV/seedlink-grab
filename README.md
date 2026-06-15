[![Build Status](https://github.com/INGV/seedlink-grab/actions/workflows/docker-build-push.yml/badge.svg?branch=main)](https://github.com/INGV/seedlink-grab/actions/workflows/docker-build-push.yml?query=branch%3Amain)
[![Docker Pulls](https://img.shields.io/docker/pulls/ingv/seedlink-grab)](https://hub.docker.com/r/ingv/seedlink-grab)
[![License](https://img.shields.io/github/license/INGV/seedlink-grab.svg)](https://github.com/INGV/seedlink-grab/blob/main/LICENSE)
[![GitHub issues](https://img.shields.io/github/issues/INGV/seedlink-grab.svg)](https://github.com/INGV/seedlink-grab/issues)

# seedlink-grab

Download time windows of miniSEED from a SeedLink station and plot the waveforms.
Built for the Nanometrics Centaur embedded SeedLink server (multi-station handshake),
reached through a local SSH tunnel.

## Prerequisite: the SSH tunnel

The container talks to the station through a tunnel running on the host:

```bash
ssh -N -L 18000:basiluzzo.dyn.ingv.it:18000 valentino@goose.int.ingv.it
```

The tunnel binds `127.0.0.1:18000` on the host; the container reaches it via
`host.docker.internal` (default `SEEDLINK_HOST`).

## Build

```bash
docker build -t seedlink-grab .
```

## Download + plot

Window is `origin - before` to `origin + after` (seconds). `--plot` renders a PNG.

```bash
docker run --rm -v "$PWD/data:/data" \
    --add-host=host.docker.internal:host-gateway \
    seedlink-grab download \
    --origin 2026-06-13T17:28:12 --before 10 --after 30 --plot
```

Output goes to the bind-mounted `data/` directory:
- `IV.BAZZO_<start>-<end>.mseed`
- `IV.BAZZO_<start>-<end>.png`

Explicit window instead of an origin:

```bash
... seedlink-grab download --start 2026-06-13T17:28:02 --end 2026-06-13T17:28:42
```

Other stations / channels:

```bash
... seedlink-grab download --net IV --station BAZZO \
    --channels 00HHZ,00HHN,00HHE --origin ... --plot
```

## One miniSEED per channel

When you need an explicit start/end window and a separate file for each channel,
use `download-channels`. You pass `NET / STA / CHA / LOC` and the time window;
the tool splits the SeedLink stream by channel (ObsPy) and writes one file each.

```bash
docker run --rm -v "$PWD/data:/data" \
    --add-host=host.docker.internal:host-gateway \
    seedlink-grab download-channels \
    --net IV --sta BAZZO --loc 00 --cha HHZ,HHN,HHE \
    --start 2026-06-13T17:28:02 --end 2026-06-13T17:28:42
```

Output (one per channel):
- `IV.BAZZO.00.HHZ__20260613T172802-20260613T172842.mseed`
- `IV.BAZZO.00.HHN__20260613T172802-20260613T172842.mseed`
- `IV.BAZZO.00.HHE__20260613T172802-20260613T172842.mseed`

Use `--loc --` (or `--loc ''`) for a blank location code.

`download-channels`: `--host --port --net --sta --cha --loc --start --end --out`

## Buffer extent (oldest data available)

`info` sends `INFO STREAMS` and prints, per channel, the oldest (`begin_time`) and
newest (`end_time`) data still in the SeedLink ring buffer. Useful to know how far
back you can request a window before it has rolled out of the buffer.

```bash
docker run --rm --add-host=host.docker.internal:host-gateway \
    seedlink-grab info --net IV --sta BAZZO
```

Output:
```
CHANNEL                BEGIN (UTC)            END (UTC)
IV.BAZZO.00.HHE        2026-06-13 10:02:11    2026-06-15 08:41:55
IV.BAZZO.00.HHN        2026-06-13 10:02:11    2026-06-15 08:41:55
IV.BAZZO.00.HHZ        2026-06-13 10:02:11    2026-06-15 08:41:55

oldest data available in buffer: 2026-06-13 10:02:11 UTC
```

Use `--raw` to dump the full INFO XML. `info`: `--host --port --net --sta --level --raw`

## Interactive viewer (port 8080)

```bash
docker run --rm -p 8080:8080 -v "$PWD/data:/data" \
    -e ORIGIN=2026-06-13T17:28:12 seedlink-grab serve
```

Open http://localhost:8080. Pick a file from the dropdown (defaults to the most
recent download); drag to box-zoom, scroll to zoom, shift-drag to pan, double-click
or "reset zoom" to restore. The red dashed line marks the origin time (`ORIGIN`).
Requires internet in the browser (Plotly is loaded from CDN).

## Plot an existing file

```bash
docker run --rm -v "$PWD/data:/data" seedlink-grab plot \
    --input /data/IV.BAZZO_20260613T172802-172842.mseed \
    --origin 2026-06-13T17:28:12
```

## Options

`download`: `--host --port --net --station --channels --origin --before --after --start --end --out --name --plot`
`plot`: `--input --out --origin`

Env: `SEEDLINK_HOST` (default `host.docker.internal`), `SEEDLINK_PORT` (default `18000`).

## Author

Valentino Lauciani <valentino.lauciani@ingv.it>

See [AUTHORS.md](AUTHORS.md).

## License

This project is licensed under the GNU Affero General Public License v3.0 - see the [LICENSE](LICENSE) file for details.
