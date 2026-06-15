[![Build Status](https://github.com/INGV/seedlink-grab/actions/workflows/docker-build-push.yml/badge.svg?branch=main)](https://github.com/INGV/seedlink-grab/actions/workflows/docker-build-push.yml?query=branch%3Amain)
[![Docker Pulls](https://img.shields.io/docker/pulls/ingv/seedlink-grab)](https://hub.docker.com/r/ingv/seedlink-grab)
[![License](https://img.shields.io/github/license/INGV/seedlink-grab.svg)](https://github.com/INGV/seedlink-grab/blob/main/LICENSE)
[![GitHub issues](https://img.shields.io/github/issues/INGV/seedlink-grab.svg)](https://github.com/INGV/seedlink-grab/issues)

# seedlink-grab

Download time windows of miniSEED from a SeedLink station and plot the waveforms.
Built for the Nanometrics Centaur embedded SeedLink server (multi-station handshake),
reached directly over the network.

`--host` is required (no default; or set `SEEDLINK_HOST`). `--port` defaults to the
standard SeedLink port `18000`. Different servers listen on different ports, e.g.
`basiluzzo.dyn.ingv.it:18000` or `discovery.ms.ingv.it:39962` — pass `--port`
accordingly. A wrong port shows up as `Connection refused`.

## Build

```bash
docker build -t seedlink-grab .
```

## Download + plot

`--net`, `--sta` and `--cha` are required; `--loc` is optional (omit for any
location). `--cha` takes one or more channels separated by `,` or `.`
(e.g. `HHZ,HHN,HHE` or `HHZ.HHN`). Window is `origin - before` to `origin + after`
(seconds); `--plot` renders a PNG.

```bash
docker run --rm -v "$PWD/data:/data" \
    seedlink-grab download \
    --host basiluzzo.dyn.ingv.it --port 18000 \
    --net IV --sta BAZZO --loc 00 --cha HHZ,HHN,HHE \
    --origin 2026-06-13T17:28:12 --before 10 --after 30 --plot
```

Output goes to the bind-mounted `data/` directory:
- `IV.BAZZO_<start>-<end>.mseed`
- `IV.BAZZO_<start>-<end>.png`

Explicit window instead of an origin:

```bash
... seedlink-grab download --host basiluzzo.dyn.ingv.it --port 18000 \
    --net IV --sta BAZZO --cha HHZ.HHN \
    --start 2026-06-13T17:28:02 --end 2026-06-13T17:28:42
```

## One miniSEED per channel

When you need an explicit start/end window and a separate file for each channel,
use `download-channels`. You pass `NET / STA / CHA` (required) plus an optional `LOC`
and the time window; the tool splits the SeedLink stream by channel (ObsPy) and writes
one file each. `--cha` accepts multiple channels separated by `,` or `.`.

```bash
docker run --rm -v "$PWD/data:/data" \
    seedlink-grab download-channels \
    --host basiluzzo.dyn.ingv.it --port 18000 \
    --net IV --sta BAZZO --loc 00 --cha HHZ,HHN,HHE \
    --start 2026-06-13T17:28:02 --end 2026-06-13T17:28:42
```

Output (one per channel):
- `IV.BAZZO.00.HHZ__20260613T172802-20260613T172842.mseed`
- `IV.BAZZO.00.HHN__20260613T172802-20260613T172842.mseed`
- `IV.BAZZO.00.HHE__20260613T172802-20260613T172842.mseed`

Omit `--loc` (or pass `--loc --`) to match any/blank location code.

Add `--format sac` to write SAC instead of miniSEED (converted with ObsPy). Since SAC
holds a single trace per file, a channel with internal gaps yields one file per
contiguous segment (`...__part1.sac`, `...__part2.sac`, ...).

```bash
docker run --rm -v "$PWD/data:/data" \
    seedlink-grab download-channels \
    --host basiluzzo.dyn.ingv.it --port 18000 \
    --net IV --sta BAZZO --loc 00 --cha HHZ,HHN,HHE \
    --start 2026-06-13T17:28:02 --end 2026-06-13T17:28:42 --format sac
```

`download-channels`: `--host --port --net --sta --cha --loc --start --end --out --format`

## Buffer extent (oldest data available)

`info` sends `INFO STREAMS` and prints, per channel, the oldest (`begin_time`) and
newest (`end_time`) data still in the SeedLink ring buffer. Useful to know how far
back you can request a window before it has rolled out of the buffer.

```bash
docker run --rm seedlink-grab info \
    --host discovery.ms.ingv.it --port 39962 --net IV --sta BAZZO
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

`download`: `--host --port --net --sta --cha --loc --origin --before --after --start --end --out --name --format --plot`
`plot`: `--input --out --origin`

`--format` (both `download` and `download-channels`): `mseed` (default) or `sac`. SAC is
converted with ObsPy; one file per channel (and per contiguous segment if gappy).

Env: `SEEDLINK_HOST` (required if `--host` is omitted; no default), `SEEDLINK_PORT` (default `18000`).

## Author

Valentino Lauciani <valentino.lauciani@ingv.it>

See [AUTHORS.md](AUTHORS.md).

## License

This project is licensed under the GNU Affero General Public License v3.0 - see the [LICENSE](LICENSE) file for details.
