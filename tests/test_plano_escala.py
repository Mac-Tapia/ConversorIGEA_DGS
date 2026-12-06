"""Spec 111, RF-33 (BP-33, lote L11): el plano de 200 alimentadores dentro del presupuesto, medido en CPU.

La red es la de la medición de escala (``spec_de_escala``, 112:RF-20), sintética y sin datos de ninguna distribuidora.
Se mide lo que tarda el servidor en construir las 200 vistas (modelo, geografía y ``plano_red.vista``) y la página
(``pagina_plano.pagina``), y lo que tarda la página en dibujarse en un Chromium sin cabeza, dentro de un
``<iframe sandbox="allow-scripts">`` como en la pestaña, hasta su aviso «listo». Sin DIgSILENT, sin GPU y sin la web del
operador: un servidor HTTP local de un solo uso en un puerto libre sirve la página.

Antes del arreglo (05-12), el guion de la página tardaba 3,6 a 4,1 s en Edge con el equipo libre (8,8 s con el equipo
cargado): el control de capas rehacía su lista entera cada vez que una de las 200 capas de alimentador entraba en el mapa.
Después, 0,3 s.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import statistics
import subprocess
import time
from pathlib import Path

import pytest

from test_frontend_rutas import _dependencias

#: 111:RF-30 y RF-34: el plano de 200 alimentadores se dibuja en ≤ 12 s (servidor y navegador juntos).
PRESUPUESTO_S = 12.0
#: 111:RF-34: el dibujo de la página en el navegador. Con el control de capas antes del encuadre pasaba de 3,6 s con el
#: equipo libre; después, 0,3 s. El umbral deja margen para un equipo cargado sin dejar pasar el coste cuadrático.
UMBRAL_DIBUJO_S = 2.0
ALIMENTADORES = 200
REPETICIONES = 3

#: Sirve la página por HTTP en un puerto libre de 127.0.0.1 y la abre en un iframe sandbox de una página del mismo
#: origen, como la pestaña «Plano de la red»; mide hasta el «listo» de la página. Escribe una línea JSON con los ms.
_GUION = r"""
import { createServer } from 'node:http';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
const [paquete, ruta, reps] = process.argv.slice(1);
const { chromium } = createRequire(paquete)('@playwright/test');
const html = readFileSync(ruta);
const srv = createServer((req, res) => {
  res.writeHead(200, { 'content-type': 'text/html; charset=utf-8' });
  res.end(req.url.startsWith('/pagina') ? html : '<!doctype html><title>pestaña</title><body></body>');
}).listen(0, '127.0.0.1');
await new Promise((ok) => srv.once('listening', ok));
const base = `http://127.0.0.1:${srv.address().port}`;
let nav;
try { nav = await chromium.launch(); } catch { nav = await chromium.launch({ channel: 'msedge' }); }
const ms = [];
try {
  for (let i = 0; i < Number(reps); i++) {
    const ctx = await nav.newContext({ viewport: { width: 1440, height: 1000 } });
    await ctx.route('**/*', (r) => (new URL(r.request().url()).hostname === '127.0.0.1' ? r.continue() : r.abort()));
    const p = await ctx.newPage();
    await p.goto(base + '/');
    ms.push(await p.evaluate((src) => new Promise((ok, mal) => {
      const m = document.createElement('iframe');
      m.setAttribute('sandbox', 'allow-scripts');
      m.style.width = '1200px';
      m.style.height = '800px';
      const t0 = performance.now();
      const reloj = setTimeout(() => mal(new Error('la página del plano no avisó «listo» en 120 s')), 120000);
      window.addEventListener('message', (e) => {
        if (e.source === m.contentWindow && e.data && e.data.tipo === 'listo') { clearTimeout(reloj); ok(performance.now() - t0); }
      });
      m.src = src;
      document.body.appendChild(m);
    }), `${base}/pagina?${i}`));
    await ctx.close();
  }
  console.log(JSON.stringify({ ms, navegador: nav.version() }));
} finally {
  await nav.close();
  srv.close();
}
"""


@pytest.fixture(scope='module')
def plano_200(tmp_path_factory):
    """Las 200 vistas de la red de escala y su página, con lo que tardó el servidor en cada parte."""
    from convertersmartgrid.adaptadores.geography import build_geography, geography_to_dict
    from convertersmartgrid.adaptadores.pagina_plano import pagina
    from convertersmartgrid.adaptadores.plano_red import vista
    from convertersmartgrid.dominio.benchmarks.sintetico import spec_de_escala
    from convertersmartgrid.dominio.model import build_feeder_model
    from synthetic_export import CRS_SINTETICO, load_export

    carpeta = tmp_path_factory.mktemp('plano_escala')
    ds = load_export(spec_de_escala(ALIMENTADORES), carpeta / 'export')
    t0 = time.perf_counter()
    vistas = []
    for net in ds.feeder_ids():
        m = build_feeder_model(ds, net, strict=True, include_geography=True)
        geo = geography_to_dict(build_geography(ds, m, source_crs=CRS_SINTETICO), m)
        vistas.append({**vista(m, geo), 'revision': 'e' * 64})
    t1 = time.perf_counter()
    html = pagina(vistas)
    t2 = time.perf_counter()
    ruta = carpeta / 'pagina.html'
    ruta.write_text(html, encoding='utf-8')
    return {'vistas': vistas, 'html': html, 'ruta': ruta, 'vistas_s': t1 - t0, 'pagina_s': t2 - t1}


def _dibujar(ruta: Path, repeticiones: int) -> dict:
    node = shutil.which('node')
    dependencias = _dependencias()
    if node is None or dependencias is None or not (dependencias / '@playwright' / 'test').is_dir():
        pytest.skip('Falta Node.js o `npm ci` en frontend: el dibujo del plano no se puede medir.')
    paquete = dependencias.parent / 'package.json'
    if not paquete.is_file():
        paquete = dependencias / '@playwright' / 'test' / 'package.json'
    r = subprocess.run([node, '--input-type=module', '-e', _GUION, str(paquete), str(ruta), str(repeticiones)],
                       capture_output=True, text=True, encoding='utf-8', timeout=600,
                       env={k: v for k, v in os.environ.items() if k != 'NODE_TEST_CONTEXT'})
    if r.returncode != 0 and re.search(r"Executable doesn't exist|browserType\.launch", r.stderr):
        pytest.skip(f'Sin Chromium de Playwright ni Edge (npx playwright install chromium): {r.stderr[-300:]}')
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_111_rf34_la_red_de_escala_es_la_de_200_alimentadores(plano_200):
    """111:RF-34 — la medición es con la red de escala entera: 200 alimentadores en la página, todos sus tramos."""
    vistas = plano_200['vistas']
    assert len(vistas) == ALIMENTADORES
    m = re.search(r'<script type="application/json" id="datos-plano">(.*?)</script>', plano_200['html'], re.S)
    datos = json.loads(m.group(1))
    assert len(datos['vistas']) == ALIMENTADORES
    assert sum(len(v['tramos']) for v in datos['vistas']) == sum(len(v['tramos']) for v in vistas) > 10_000


def test_111_rf34_el_control_de_capas_se_crea_con_el_mapa_ya_encuadrado(plano_200):
    """111:RF-34 — creado antes del encuadre, cada capa de alimentador que entraba al mapa rehacía la lista entera del
    control (coste cuadrático en el número de alimentadores)."""
    html = plano_200['html']
    encuadre = html.index('map.fitBounds(todo.getBounds()')
    # El de los fondos (con la salida de teselas) solo lleva capas base y puede ir antes; el de las capas del plano, no.
    assert html.index('L.control.layers(null, capasControl') > encuadre, \
        'el control de capas se crea antes de encuadrar el mapa'
    assert '.toLocaleString(' not in html.split('<script type="application/json"')[1], \
        'un formateador nuevo en cada número'
    assert re.search(r'id="datos-plano">\{"vistas":\[\{"alimentador":', html), 'los datos llevan espacios de más'


def test_111_rf34_el_plano_de_200_alimentadores_cabe_en_el_presupuesto(plano_200):
    """111:RF-30, RF-34 — vistas, página y dibujo en un Chromium sin cabeza, en CPU: el dibujo dentro de su umbral y
    todo junto en ≤ 12 s."""
    medida = _dibujar(plano_200['ruta'], REPETICIONES)
    dibujo_s = statistics.median(medida['ms']) / 1000
    servidor_s = plano_200['vistas_s'] + plano_200['pagina_s']
    detalle = (f"vistas {plano_200['vistas_s']:.2f} s, página {plano_200['pagina_s']:.2f} s "
               f"({len(plano_200['html'].encode()) / 1e6:.2f} MB), dibujo {[round(x) for x in medida['ms']]} ms "
               f"en {medida['navegador']}")
    print(f'[111:RF-34] {ALIMENTADORES} alimentadores: {detalle}')
    assert dibujo_s <= UMBRAL_DIBUJO_S, f'el dibujo supera {UMBRAL_DIBUJO_S} s: {detalle}'
    assert servidor_s + dibujo_s <= PRESUPUESTO_S, f'el plano supera {PRESUPUESTO_S} s: {detalle}'
