#!/usr/bin/env python3
"""Tiny interactive miniSEED viewer (Flask + Plotly).

Serves the contents of DATA_DIR; the browser does zoom/pan/box-select natively.
"""
import glob
import os
from datetime import datetime, timezone

from flask import Flask, jsonify, request, Response
from obspy import read, UTCDateTime

DATA_DIR = os.environ.get("DATA_DIR", "/data")
DEFAULT_ORIGIN = os.environ.get("ORIGIN", "")

app = Flask(__name__)


def list_files():
    # oldest first, newest last -> the UI defaults to the most recent download
    files = sorted(glob.glob(os.path.join(DATA_DIR, "*.mseed")), key=os.path.getmtime)
    return [os.path.basename(f) for f in files]


@app.route("/api/files")
def api_files():
    return jsonify(list_files())


@app.route("/api/data")
def api_data():
    name = request.args.get("file") or (list_files() or [None])[-1]
    if not name:
        return jsonify({"error": "no mseed files in data dir"}), 404
    path = os.path.join(DATA_DIR, os.path.basename(name))
    if not os.path.exists(path):
        return jsonify({"error": f"not found: {name}"}), 404

    origin_str = request.args.get("origin", DEFAULT_ORIGIN)
    origin = None
    if origin_str:
        try:
            origin = UTCDateTime(origin_str)
        except Exception:
            origin = None

    st = read(path)
    st.merge(method=1, fill_value=None)
    st.sort(["channel"])

    ref = origin if origin is not None else st[0].stats.starttime
    traces = []
    for tr in st:
        y = tr.data
        # masked (gap) -> null so Plotly breaks the line
        if hasattr(y, "filled"):
            import numpy as np
            y = np.where(y.mask, None, y.data).tolist() if y.mask is not False else y.tolist()
        else:
            y = y.tolist()
        traces.append({
            "id": tr.id,
            "channel": tr.stats.channel,
            "x0": float(tr.stats.starttime - ref),     # seconds relative to ref
            "dx": float(tr.stats.delta),
            "y": y,
            "starttime": tr.stats.starttime.isoformat(),
            "sr": tr.stats.sampling_rate,
            "npts": tr.stats.npts,
        })

    return jsonify({
        "file": name,
        "origin": origin.isoformat() if origin is not None else None,
        "ref": ref.isoformat(),
        "ref_is_origin": origin is not None,
        "traces": traces,
    })


INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>miniSEED viewer</title>
<script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
<style>
  body { font-family: system-ui, sans-serif; margin: 0; background:#fafafa; color:#222; }
  header { padding: 10px 16px; background:#1a1a1a; color:#eee; display:flex; gap:14px; align-items:center; flex-wrap:wrap;}
  header b { font-weight:600; }
  select, button { font-size: 14px; padding: 4px 8px; }
  #meta { font-size: 13px; color:#bbb; }
  #plot { width: 100%; height: calc(100vh - 56px); }
  .hint { font-size:12px; color:#999; }
</style>
</head>
<body>
<header>
  <b>miniSEED viewer</b>
  <label>file <select id="file"></select></label>
  <button id="reset">reset zoom</button>
  <span id="meta"></span>
  <span class="hint">drag = box zoom · scroll/double-click · shift-drag = pan</span>
</header>
<div id="plot"></div>
<script>
async function loadFiles() {
  const r = await fetch('api/files'); const files = await r.json();
  const sel = document.getElementById('file');
  sel.innerHTML = '';
  files.forEach(f => { const o = document.createElement('option'); o.value=f; o.textContent=f; sel.appendChild(o); });
  if (files.length) { sel.value = files[files.length-1]; await draw(); }
}

function buildTraces(d) {
  const axes = ['y','y2','y3','y4','y5','y6'];
  return d.traces.map((t,i) => ({
    type: 'scattergl', mode: 'lines',
    name: t.channel, line: { width: 0.8 },
    x0: t.x0, dx: t.dx, y: t.y,
    xaxis: 'x', yaxis: axes[i] || 'y',
    hovertemplate: t.channel + '  t=%{x:.2f}s  %{y}<extra></extra>',
  }));
}

function buildLayout(d) {
  const n = d.traces.length;
  const gap = 0.06, h = (1 - gap*(n-1)) / n;
  const layout = {
    margin: {l:70, r:20, t:10, b:40},
    showlegend: false, hovermode: 'x unified',
    xaxis: { title: d.ref_is_origin ? 'seconds from origin time' : 'seconds from window start',
             anchor: 'y'+(n>1?n:''), showspikes:true, spikemode:'across', spikethickness:1 },
    shapes: [], annotations: [],
  };
  for (let i=0;i<n;i++){
    const top = 1 - i*(h+gap);
    const key = 'yaxis' + (i?i+1:'');
    layout[key] = { domain: [top-h, top], title: d.traces[i].channel, zeroline:false };
    if (d.ref_is_origin) {
      layout.shapes.push({ type:'line', xref:'x', yref: i?('y'+(i+1)):'y',
        x0:0, x1:0, y0:0, y1:1, ysizemode:'scaled',
        line:{color:'#cc2222', width:1, dash:'dash'} });
    }
  }
  if (d.ref_is_origin) {
    layout.shapes = [{ type:'line', xref:'x', yref:'paper', x0:0, x1:0, y0:0, y1:1,
      line:{color:'#cc2222', width:1, dash:'dash'} }];
    layout.annotations = [{ xref:'x', yref:'paper', x:0, y:1, text:'OT', showarrow:false,
      font:{color:'#cc2222', size:11}, xanchor:'left', yanchor:'bottom' }];
  }
  return layout;
}

async function draw() {
  const file = document.getElementById('file').value;
  const r = await fetch('api/data?file=' + encodeURIComponent(file));
  const d = await r.json();
  if (d.error) { document.getElementById('meta').textContent = d.error; return; }
  document.getElementById('meta').textContent =
    d.ref + (d.ref_is_origin ? '  (origin)' : '  (start)') + '  ·  ' +
    d.traces.map(t => t.channel + ' ' + t.npts + 'pts@' + t.sr + 'Hz').join('  ·  ');
  Plotly.newPlot('plot', buildTraces(d), buildLayout(d), {responsive:true, scrollZoom:true});
}

document.getElementById('file').addEventListener('change', draw);
document.getElementById('reset').addEventListener('click', () => Plotly.relayout('plot', {'xaxis.autorange':true}));
loadFiles();
</script>
</body>
</html>"""


@app.route("/")
def index():
    return Response(INDEX_HTML, mimetype="text/html")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    app.run(host="0.0.0.0", port=port)
