FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    MPLBACKEND=Agg \
    SEEDLINK_HOST=discovery.ms.ingv.it \
    SEEDLINK_PORT=39962

WORKDIR /app

# libgomp1: OpenMP runtime for scipy/numpy.
# build-essential: obspy has no arm64 wheel and compiles a C extension from source.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY seedlink_download.py download_channels.py info_buffer.py plot_waveforms.py serve.py entrypoint.sh ./
RUN chmod +x entrypoint.sh

# Bind-mount target for downloaded miniSEED / plots
VOLUME ["/data"]

# Interactive web viewer
EXPOSE 8080

ENTRYPOINT ["./entrypoint.sh"]
CMD ["help"]
