#!/usr/bin/env bash
set -euo pipefail

CMD="${1:-help}"
shift || true

case "${CMD}" in
    download)
        exec python3 /app/seedlink_download.py "$@"
        ;;
    download-channels)
        exec python3 /app/download_channels.py "$@"
        ;;
    info)
        exec python3 /app/info_buffer.py "$@"
        ;;
    plot)
        exec python3 /app/plot_waveforms.py "$@"
        ;;
    serve)
        exec python3 /app/serve.py "$@"
        ;;
    help|--help|-h)
        cat <<'EOF'
seedlink-grab — download miniSEED from a SeedLink station and plot waveforms

Subcommands:
  download            download a time window of miniSEED into /data (single file)
  download-channels   download a window and write ONE miniSEED per channel
  info                show the ring-buffer extent (oldest/newest data per channel)
  plot                render a miniSEED file to PNG
  serve               start the interactive web viewer on port 8080

Examples (run from the project directory):

  # build
  docker build -t seedlink-grab .

  # download HHZ/HHN/HHE around an origin time (-10s / +30s) and plot
  # --host/--net/--sta/--cha required; --loc optional; --cha may list channels (',' or '.')
  # --port defaults to 18000 (basiluzzo); discovery.ms.ingv.it uses 39962
  docker run --rm -v "$PWD/data:/data" \
      seedlink-grab download \
      --host discovery.ms.ingv.it --port 39962 \
      --net IV --sta BAZZO --loc 00 --cha HHZ,HHN,HHE \
      --origin 2026-06-13T17:28:12 --before 10 --after 30 --plot

  # one miniSEED per channel for an explicit window (NET/STA/CHA/LOC)
  docker run --rm -v "$PWD/data:/data" \
      seedlink-grab download-channels \
      --host discovery.ms.ingv.it --port 39962 \
      --net IV --sta BAZZO --loc 00 --cha HHZ,HHN,HHE \
      --start 2026-06-13T17:28:02 --end 2026-06-13T17:28:42

  # how far back does the ring buffer go?
  docker run --rm seedlink-grab info \
      --host discovery.ms.ingv.it --port 39962 --net IV --sta BAZZO

  # just plot an existing file
  docker run --rm -v "$PWD/data:/data" seedlink-grab plot \
      --input /data/IV.BAZZO_20260613T172802-172842.mseed \
      --origin 2026-06-13T17:28:12

  # interactive viewer on http://localhost:8080
  docker run --rm -p 8080:8080 -v "$PWD/data:/data" \
      -e ORIGIN=2026-06-13T17:28:12 seedlink-grab serve

Environment:
  SEEDLINK_HOST (required if --host is not given; no default)
  SEEDLINK_PORT (default 18000)
EOF
        ;;
    *)
        echo "unknown subcommand: ${CMD}" >&2
        exec "$0" help
        ;;
esac
