import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// Spec 107, RF-161 a RF-189: el panel del .pfd del PIT. Sin navegador: el panel pintado con su contexto, los pasos con
// su numeral y estado, el análisis con las barras que no cuadran y la construcción con su comparación y descargas.
const RAIZ = fileURLToPath(new URL('../', import.meta.url));
const SRC = join(RAIZ, 'src');

let modulo;
async function cargar() {
  if (modulo) return modulo;
  const salida = await build({
    stdin: {
      contents: `
        import { createElement } from 'react';
        import { renderToStaticMarkup } from 'react-dom/server';
        import { Ctx } from './src/shared/context';
        import { PfdPit, PasosDelPfd, ResultadosPfd } from './src/features/pit/PfdPit';
        export { pasoDeTrabajo } from './src/shared/pasoDeTrabajo';
        export const pintarPasos = (pasos) => renderToStaticMarkup(createElement(PasosDelPfd, { pasos }));
        export const pintarResultados = (estado) => renderToStaticMarkup(createElement(ResultadosPfd, { estado, wsId: 'W' }));
        export const pintar = (active = {}) => renderToStaticMarkup(createElement(Ctx.Provider, { value: {
          ws: { id: 'W', loaded: false, missing_inputs: [], no_disponibles: [], avisos_datos: [], options: {}, inputs: {} },
          health: { copia_datos: { vencida: false }, capabilities: {}, edicion: { producto: true, beta: [] } },
          feeders: [], outputs: [], selected: [], setSelected: () => {}, active, pf: null, jobs: {},
          run: async () => undefined, setWs: () => {}, startJob: async () => undefined,
          refresh: async () => undefined, refreshHealth: () => {},
        } }, createElement(PfdPit, { area: 'AD99' })));`,
      resolveDir: RAIZ, loader: 'tsx',
    },
    bundle: true, write: false, format: 'cjs', platform: 'node', packages: 'external', jsx: 'automatic',
  });
  const m = { exports: {} };
  globalThis.localStorage ??= { getItem: () => null, setItem: () => {} };
  new Function('require', 'module', 'exports', salida.outputFiles[0].text)(createRequire(import.meta.url), m, m.exports);
  modulo = m.exports;
  return modulo;
}

const ESTADO = {
  carpeta: 'PIT-X', falta_carpeta: null, registrados: [], ya_cargados: [],
  referencia: { proyecto: 'Vigente', periodo: '2025-2029', area: 'AD99', origen: 'ya cargado' }, base: null,
  f100: { nombre: 'F-100.xlsx', huella: 'h', periodo: '2025-2029', origen: 'libro' }, aviso_periodo: null,
  analisis: {
    proyecto: 'Vigente', recuento: { casos: 142, escenarios: 184, variaciones: 556 }, carpetas_casos: [],
    carpetas_plan: 80, reprogramadas: 52, redes_area: ['AREA_08'], carpetas_con_f121: ['1. DIAGNOSTICO'], barras: 45,
    grupos: { carga: 26, reparto: 2, otro_valor: 5, fuera: 2, sin_carga: 10 },
    huecos: [{ barra: 'MARCO220', grupo: 'sin_carga', causa: 'barra de 220 kV: cliente libre o nodo de transmisión' }],
  },
  construccion: { misma: true, diferencias: 0, por_tipo: {}, cargas_comparadas: 3684, cargas_iguales: 3684 },
  pasos: [], descargas: { xlsx: 'expedientes_pit/pfd/analisis.xlsx', resultado_xlsx: 'expedientes_pit/pfd/resultado.xlsx' },
};

test('107:RF-161, RF-173 el panel: registrar con su periodo, releer y los botones apagados hasta tener lo que piden',
  async () => {
    const { pintar } = await cargar();
    const html = pintar();
    assert.ok(html.includes('El .pfd del PIT') && html.includes('Periodo del .pfd'), html);
    assert.ok(html.includes('accept=".pfd"'), 'el .pfd se sube con su extensión');
    for (const b of ['Registrar el .pfd', 'Releer la carpeta', 'Analizar con el F-100', 'Construir y comparar']) {
      assert.match(html, new RegExp(`<button[^>]*disabled=""[^>]*>${b.replace('.', '\\.')}</button>`), b);
    }
    assert.ok(html.includes('Sobre el vigente'), 'construir sobre el vigente (RF-187) se elige');
  });

test('107:RF-172 los pasos con su numeral y su estado', async () => {
  const { pintarPasos } = await cargar();
  const html = pintarPasos([
    { id: 'demanda', nombre: 'Proyección de la demanda', numeral: '5.9.1', estado: 'hecho', que: 'el F-100' },
    { id: 'diagnostico', nombre: 'Diagnóstico', numeral: '5.9.3', estado: 'listo', que: 'la estructura' },
  ]);
  assert.ok(html.includes('num. 5.9.1') && html.includes('Hecho') && html.includes('Listo'), html);
  assert.equal(pintarPasos([]), '');
});

test('107:RF-183, RF-188, RF-189 el análisis con las barras que no cuadran y la construcción comparada', async () => {
  const { pintarResultados } = await cargar();
  const html = pintarResultados(ESTADO);
  assert.ok(html.includes('142 casos') && html.includes('52 reprogramadas'), html);
  assert.ok(html.includes('En una carga 26') && html.includes('Sin carga 10'), html);
  assert.ok(html.includes('Barras que no cuadran (1)') && html.includes('MARCO220: barra de 220 kV: cliente libre'));
  assert.ok(html.includes('Igual al original') && html.includes('cargas iguales 3684 de 3684'), html);
  assert.ok(html.includes('Análisis (Excel)') && html.includes('Diferencias (Excel)'), html);
  const distinto = pintarResultados({ ...ESTADO, construccion: { misma: false, diferencias: 2,
    por_tipo: { carga_p: 1, variacion_que_falta: 1 } } });
  assert.ok(distinto.includes('2 diferencias con el original') && distinto.includes('carga_p 1'), distinto);
});

test('107:RF-172 el trabajo del .pfd avisa en la pestaña del PIT, y el panel está en ella', async () => {
  const { pasoDeTrabajo } = await cargar();
  assert.equal(pasoDeTrabajo('pit_pfd'), 'pit');
  const panel = readFileSync(join(SRC, 'features', 'pit', 'EstudioPit.tsx'), 'utf-8');
  assert.ok(panel.includes('<PfdPit area={area} />'));
});
