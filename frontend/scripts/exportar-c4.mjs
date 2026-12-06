// Exporta el C4 interactivo a una PNG por vista y al plano PDF (spec 090, RF-26).
//
// Uso, desde la raíz del repositorio:  node frontend/scripts/exportar-c4.mjs [--salida docs/architecture]
//
// Hasta el 25-11 las PNG y el PDF se sacaban a mano desde la página, y el PDF del 17-11 se quedó sin las vistas del PIT,
// de los motores abiertos y de los carriles. Ahora salen de la misma página que se versiona: se compila con
// tools/build_interactive_architecture.py, se abre en Chromium (el Playwright fijado en frontend/) y se fotografía cada
// pestaña. El PDF lleva una portada, una página por vista y otra por bloque de pseudocódigo. Si una pestaña no dibuja su
// vista, la orden falla y la nombra.
//
// 090:RF-34 y RF-35 (05-12, el usuario: «esos archivos de imágenes se deben actualizar de forma automática según la
// modificación del diseño»): cada vista se revisa en el navegador (ningún texto fuera de su caja, ni encimado con otro,
// ni una etiqueta bajo una caja o sobre otra etiqueta) y, si pasa, se deja c4_exportacion.json con la huella de las
// entradas, la de cada PNG y la del PDF. Con --si-cambia no dibuja nada si la huella es la registrada: los ganchos de
// .githooks/ lo llaman en cada commit sin redibujar lo que no cambió.
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { chromium } from 'playwright-core';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const argumentos = process.argv.slice(2);
if (argumentos.includes('--help') || argumentos.includes('-h')) {
  console.log('Uso: node frontend/scripts/exportar-c4.mjs [--salida docs/architecture] [--si-cambia]\n'
    + 'Una PNG por vista (c4_vista_<vista>.png) y plano_flujo_arquitectura_converter_smart_grid.pdf (090:RF-26),\n'
    + 'revisadas en el navegador y registradas con su huella en c4_exportacion.json (090:RF-34, RF-35).\n'
    + '--si-cambia: no dibuja si la huella de las entradas es la registrada.');
  process.exit(0);
}
const i = argumentos.indexOf('--salida');
const SALIDA = path.resolve(RAIZ, i >= 0 ? argumentos[i + 1] : 'docs/architecture');
const PDF = path.join(SALIDA, 'plano_flujo_arquitectura_converter_smart_grid.pdf');
const MANIFIESTO = path.join(SALIDA, 'c4_exportacion.json');

function python() {
  const venv = path.join(RAIZ, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
  return existsSync(venv) ? venv : 'python';
}

function sha256(ruta) {
  return createHash('sha256').update(readFileSync(ruta)).digest('hex');
}

function generarC4(...args) {
  return spawnSync(python(), ['tools/generar_c4.py', ...args], { cwd: RAIZ, encoding: 'utf-8' });
}

if (argumentos.includes('--si-cambia')) {
  const al_dia = generarC4('--comprobar-imagenes');
  if (al_dia.status === 0) {
    console.log('C4: las imágenes ya corresponden al diseño; no se redibujan');
    process.exit(0);
  }
}
const huella = generarC4('--huella');
if (huella.status !== 0) {
  console.error(`no se pudo calcular la huella: ${huella.stderr || huella.stdout}`);
  process.exit(1);
}

// Lo mismo que se comprobó en 1920x1080 y 1366x768 el 05-12: el contexto decía «Entregables … output/web/…» cortado y
// las etiquetas de las flechas quedaban bajo las cajas.
function revisarVista() {
  const caja = el => { const b = el.getBBox(); return { x: b.x, y: b.y, w: b.width, h: b.height }; };
  const cruza = (a, b, holgura = 1) => a.x < b.x + b.w - holgura && b.x < a.x + a.w - holgura
    && a.y < b.y + b.h - holgura && b.y < a.y + a.h - holgura;
  const fallos = [];
  const nodos = [...document.querySelectorAll('#c4-nodes > g')].map(g => ({ id: g.dataset.nodeId, r: caja(g.querySelector('rect')), g }));
  for (const n of nodos) {
    const textos = [...n.g.querySelectorAll('text')].filter(t => t.textContent.trim()).map(t => ({ t: t.textContent, r: caja(t) }));
    textos.forEach((a, k) => {
      if (a.r.x + a.r.w > n.r.x + n.r.w - 2 || a.r.y + a.r.h > n.r.y + n.r.h + 1 || a.r.y < n.r.y) fallos.push(`texto fuera de ${n.id}: «${a.t}»`);
      if (/…$|\.\.\.$/.test(a.t)) fallos.push(`texto cortado en ${n.id}: «${a.t}»`);
      // La caja de un texto de 11-12 px mide 15-16 de alto con su interlineado: dos líneas seguidas, a 15 px, se tocan
      // 1 o 2 px sin que se vea. Encimadas de verdad (el título sobre la tecnología) se cruzan mucho más.
      for (const b of textos.slice(k + 1)) if (cruza(a.r, b.r, 4)) fallos.push(`textos encimados en ${n.id}: «${a.t}» y «${b.t}»`);
    });
  }
  const etiquetas = [...document.querySelectorAll('.c4-edge-label')].map(t => ({ t: t.textContent, r: caja(t) }));
  etiquetas.forEach((e, k) => {
    for (const n of nodos) if (cruza(e.r, n.r)) fallos.push(`etiqueta «${e.t}» bajo la caja ${n.id}`);
    for (const o of etiquetas.slice(k + 1)) if (cruza(e.r, o.r)) fallos.push(`etiquetas encimadas «${e.t}» y «${o.t}»`);
  });
  return fallos;
}

function escapar(texto) {
  return texto.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
}

const temporal = mkdtempSync(path.join(tmpdir(), 'c4-'));
try {
  const compilado = spawnSync(python(), ['tools/build_interactive_architecture.py', '--output-dir', temporal],
    { cwd: RAIZ, encoding: 'utf-8' });
  if (compilado.status !== 0) {
    console.error(`no se pudo compilar la página: ${compilado.stderr || compilado.stdout}`);
    process.exit(1);
  }
  const navegador = await chromium.launch();
  try {
    const pagina = await navegador.newPage({ viewport: { width: 2000, height: 1300 }, deviceScaleFactor: 1 });
    await pagina.emulateMedia({ reducedMotion: 'reduce' });
    await pagina.goto(pathToFileURL(path.join(temporal, 'index.html')).href);
    const vistas = await pagina.$$eval('[data-view]', botones => botones.map(b => ({ id: b.dataset.view, nombre: b.textContent.trim() })));
    const fotos = [];
    for (const vista of vistas) {
      await pagina.click(`[data-view="${vista.id}"]`);
      const cajas = await pagina.$$eval('#c4-nodes > g', g => g.length);
      if (!cajas) {
        console.error(`la pestaña «${vista.nombre}» (${vista.id}) no dibuja ninguna caja: falta su vista en «views»`);
        process.exit(1);
      }
      const titulo = await pagina.$eval('#c4-detail-title', el => el.textContent.trim());
      const fallos = await pagina.evaluate(revisarVista);
      const png = path.join(SALIDA, `c4_vista_${vista.id}.png`);
      await pagina.locator('.c4-canvas').screenshot({ path: png });
      fotos.push({ ...vista, titulo, png, fallos });
      console.log(`vista ${vista.id}: ${path.relative(RAIZ, png)}${fallos.length ? ` (${fallos.length} textos mal puestos)` : ''}`);
    }
    const malas = fotos.filter(f => f.fallos.length);
    if (malas.length) {
      for (const f of malas) console.error(`${f.id}: ${f.fallos.join('; ')}`);
      console.error('textos cortados o encimados: corrija la vista en arquitectura-interactiva-c4.html (090:RF-30)');
      process.exit(1);
    }
    const bloques = await pagina.$$eval('.c4-pseudo-block', ds => ds.map(d => ({
      titulo: d.querySelector('summary').textContent.trim(), codigo: d.querySelector('pre').textContent })));
    if (!bloques.length) {
      console.error('la página no trae el pseudocódigo: python tools/generar_c4.py --escribir');
      process.exit(1);
    }
    const leyenda = await pagina.$eval('.c4-legend', el => el.textContent.trim());
    const revision = (readFileSync(path.join(RAIZ, 'docs/architecture/workspace.dsl'), 'utf-8').match(/revisión (\w+)/) || [])[1] || '';
    const hojas = [
      `<section class="hoja portada"><h1>Arquitectura C4 — ConverterSmartGrid</h1><p>${escapar(leyenda)}</p>`
        + `<p>Revisión del C4: ${escapar(revision)}. Vistas: ${fotos.map(f => escapar(f.nombre)).join(', ')}.</p>`
        + '<p>Fuente: docs/architecture/workspace.dsl, arquitectura-interactiva-c4.html y pseudocodigo.md (spec 090).</p></section>',
      ...fotos.map(f => `<section class="hoja"><h2>${escapar(f.nombre)} — ${escapar(f.titulo)}</h2>`
        // Incrustada: una página creada con setContent no carga file://, y el PDF del 25-11 salió con las vistas en blanco.
        + `<img src="data:image/png;base64,${readFileSync(f.png).toString('base64')}" alt="${escapar(f.titulo)}"></section>`),
      ...bloques.map(b => `<section class="hoja"><h2>Pseudocódigo — ${escapar(b.titulo)}</h2><pre>${escapar(b.codigo)}</pre></section>`),
    ];
    const impresion = await navegador.newPage();
    await impresion.setContent(`<!doctype html><html lang="es"><head><meta charset="utf-8"><style>
      @page { size: A3 landscape; margin: 12mm; }
      body { font-family: Inter, ui-sans-serif, system-ui, sans-serif; color: #17202a; margin: 0; }
      .hoja { page-break-after: always; break-after: page; height: 100%; }
      .hoja:last-child { page-break-after: auto; break-after: auto; }
      h1 { font-size: 28px; margin: 40mm 0 8mm; } h2 { font-size: 18px; margin: 0 0 4mm; }
      img { display: block; max-width: 100%; max-height: 245mm; margin: 0 auto; }
      pre { font-size: 14px; line-height: 1.45; white-space: pre-wrap; }
    </style></head><body>${hojas.join('\n')}</body></html>`, { waitUntil: 'load' });
    const rotas = await impresion.$$eval('img', imgs => imgs.filter(i => !i.complete || !i.naturalWidth).map(i => i.alt));
    if (rotas.length) {
      console.error(`el plano saldría con vistas en blanco: ${rotas.join(', ')}`);
      process.exit(1);
    }
    await impresion.pdf({ path: PDF, format: 'A3', landscape: true, printBackground: true });
    console.log(`plano: ${path.relative(RAIZ, PDF)} (${hojas.length} páginas)`);
    const vistasRegistro = Object.fromEntries(fotos.map(f => [f.id, { png: path.basename(f.png), sha256: sha256(f.png), fallos: [] }]));
    writeFileSync(MANIFIESTO, JSON.stringify({
      huella: huella.stdout.trim(),
      vistas: vistasRegistro,
      pdf: { archivo: path.basename(PDF), sha256: sha256(PDF), paginas: hojas.length },
    }, null, 2) + '\n', 'utf-8');
    console.log(`registro: ${path.relative(RAIZ, MANIFIESTO)}`);
  } finally {
    await navegador.close();
  }
} finally {
  rmSync(temporal, { recursive: true, force: true });
}
