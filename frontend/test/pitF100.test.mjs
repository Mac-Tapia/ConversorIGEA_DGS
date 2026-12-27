import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// 107:RF-225 y RF-226: «Datos de entrada del F-100» en la pestaña «Estudio PIT». Sin navegador: la vista pintada con
// un estado del servidor, y la matriz de sus rutas (cada una con su llamada en api/pitF100.ts y su prueba).
const RAIZ = fileURLToPath(new URL('../', import.meta.url));
const SRC = join(RAIZ, 'src');
const PANEL = join(SRC, 'features', 'pit', 'DatosF100.tsx');
const API = join(SRC, 'api', 'pitF100.ts');

const MATRIZ = {
  '/api/pit/f100/{wid}': { llamada: 'estado', prueba: 'test_107_rf222_rf223_rf224_construccion_en_el_espacio_por_huella' },
  '/api/pit/f100/{wid}/ajustes': { llamada: 'ajustes', prueba: 'test_107_rf225_subir_una_fuente_reconstruye_sin_pulsar' },
  '/api/pit/f100/{wid}/construir': { llamada: 'construir',
    prueba: 'test_107_rf225_subir_una_fuente_reconstruye_sin_pulsar' },
  '/api/pit/f100/{wid}/libro': { llamada: 'libroUrl', prueba: 'test_107_rf225_subir_una_fuente_reconstruye_sin_pulsar' },
};

let modulo;
async function cargar() {
  if (modulo) return modulo;
  assert.ok(existsSync(PANEL), 'falta src/features/pit/DatosF100.tsx');
  const salida = await build({
    stdin: {
      contents: `
        import { createElement } from 'react';
        import { renderToStaticMarkup } from 'react-dom/server';
        import { VistaF100, LIBROS_F100, fecha } from './src/features/pit/DatosF100';
        export { pitF100 } from './src/api/pitF100';
        export { LIBROS_F100, fecha };
        export * from './src/shared/pasoDeTrabajo';
        const nada = () => {};
        export const pintar = (estado, enCurso = false) => renderToStaticMarkup(createElement(VistaF100, {
          estado, enCurso, anio: estado?.anio_base ? String(estado.anio_base) : '', setAnio: nada, subir: nada,
          fijarAnio: nada, reconstruir: nada, libroUrl: '/api/pit/f100/W/libro', declarar: nada }));`,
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
  fuentes: [
    { clase: 'f100', rotulo: 'F-100 vigente', plantilla: true, cargada: true, nombre: 'F-100_AD.xlsx',
      huella: 'abcdef0123456789', fecha: '2026-12-09T10:15:00', id: 'f1', origen: 'f100' },
    { clase: 'medicion', rotulo: 'Medición de cabecera', cargada: true, nombre: 'medicion.xlsx',
      huella: '99887766aa', fecha: '2026-12-08T09:00:00', id: 'f2', origen: 'demanda' },
    { clase: 'ventas', rotulo: 'Ventas (SICOM)', cargada: false },
  ],
  hojas: [
    { hoja: 'F-106', tipo: 'entrada', estado: 'actualizada', escritas: 30 },
    { hoja: 'F-105', tipo: 'entrada', estado: 'sin_fuente', motivo: 'sin ventas',
      huecos: [{ hoja: 'F-105', columna: 'E', cabecera: 'TOTAL', celdas: 30, motivo: 'sin ventas' }] },
    { hoja: 'Registros', tipo: 'entrada', estado: 'sin_cambios' },
  ],
  construido: '2026-12-09T10:20:00', huella: '0123456789abcdef', libro: 'F-100_AD_periodo_2026.xlsx',
  anio_base: 2026, al_dia: true, cierre: { huecos: 1, celdas_sin_fuente: 30, calculadas: ['F-121'], completo: false },
};

test('107:RF-226 la matriz: cada ruta del F-100 del contrato tiene su llamada y su prueba del servidor', async () => {
  const esquema = readFileSync(join(SRC, 'api', 'esquema.ts'), 'utf-8');
  const rutas = [...esquema.matchAll(/^ {2}"(\/api\/pit\/f100\/[^"]+)": \{/gm)].map((m) => m[1]).sort();
  assert.deepEqual(rutas, Object.keys(MATRIZ).sort(), 'una ruta del F-100 sin fila en la matriz, o una que sobra');
  const { pitF100 } = await cargar();
  const api = readFileSync(API, 'utf-8');
  assert.ok(api.includes('/api/pit/f100/'), 'api/pitF100.ts no llama a sus rutas');
  const pruebas = join(RAIZ, '..', 'tests', 'test_pit_f100_periodo.py');
  const servidor = existsSync(pruebas) ? readFileSync(pruebas, 'utf-8') : null;
  for (const [ruta, fila] of Object.entries(MATRIZ)) {
    assert.equal(typeof pitF100[fila.llamada], 'function', `${ruta}: falta pitF100.${fila.llamada}`);
    if (servidor) assert.ok(servidor.includes(`def ${fila.prueba}(`), `${ruta}: falta su prueba ${fila.prueba}`);
  }
});

test('107:RF-225 una fila por fuente: cargada con su fichero y su origen, o «Falta», y siempre para subir', async () => {
  const { pintar, LIBROS_F100 } = await cargar();
  const html = pintar(ESTADO);
  assert.ok(html.includes('Datos de entrada del F-100'));
  assert.ok(html.includes('F-100_AD.xlsx') && html.includes('2026-12-09 10:15') && html.includes('abcdef01'), html);
  // La medición sale de la que ya cargó la calibración, y se dice de dónde.
  assert.ok(html.includes('medicion.xlsx') && html.includes('de «demanda»'), html);
  assert.ok(!html.includes('de «f100»'), 'la fuente propia no repite su origen');
  assert.match(html, /Ventas \(SICOM\)<\/td><td class="text-warn">Falta<\/td>/);
  assert.equal((html.match(/>Reemplazar</g) ?? []).length, 2);
  assert.equal((html.match(/>Subir</g) ?? []).length, 1);
  assert.ok(html.includes(`accept="${LIBROS_F100}"`));
});

test('107:RF-226 el libro con su fecha y su huella, y cada hoja con su estado', async () => {
  const { pintar } = await cargar();
  const html = pintar(ESTADO);
  assert.ok(html.includes('href="/api/pit/f100/W/libro"') && html.includes('F-100_AD_periodo_2026.xlsx'), html);
  assert.ok(html.includes('2026-12-09 10:20') && html.includes('01234567') && html.includes('30 celdas sin fuente'));
  assert.ok(html.includes('Hojas de entrada (2/3)'), html);
  for (const e of ['Actualizada', 'Sin fuente', 'Sin cambios', '30 vacías']) assert.ok(html.includes(e), e);
  assert.ok(html.includes('value="2026"'), 'el año base del periodo nuevo a la vista');
});

test('107:RF-330 lo que se conserva de lo ya publicado se dice, y no cuenta como hoja sin fuente', async () => {
  const { pintar } = await cargar();
  const hojas = [{ hoja: 'F-104', tipo: 'entrada', estado: 'publicada', conservadas: 120 }];
  const html = pintar({ ...ESTADO, hojas, cierre: { ...ESTADO.cierre, celdas_publicadas: 120 } });
  assert.ok(html.includes('Publicada') && html.includes('120 ya publicadas') && html.includes('Hojas de entrada (1/1)'), html);
  assert.ok(!pintar(ESTADO).includes('ya publicadas'));
});

test('107:RF-225 mientras se reconstruye no se sube ni se pulsa; sin texto de sobra', async () => {
  const { pintar, pasoDeTrabajo } = await cargar();
  const html = pintar(ESTADO, true);
  assert.ok(html.includes('Actualizando el libro…'));
  assert.match(html, /<button[^>]*disabled=""[^>]*>Reconstruir<\/button>/);
  const vacio = pintar(null);
  assert.ok(!vacio.includes('Hojas de entrada') && !vacio.includes('celdas sin fuente'), vacio);
  // Sin requisitos ni specs en lo que lee el operador.
  assert.doesNotMatch(pintar(ESTADO), /RF-\d|spec \d/i);
  assert.equal(pasoDeTrabajo('pit_f100'), 'pit');
  const panel = readFileSync(join(SRC, 'features', 'pit', 'EstudioPit.tsx'), 'utf-8');
  assert.ok(panel.includes('<DatosF100 />'), 'el panel va en la pestaña «Estudio PIT»');
});

test('107:RF-231 y RF-232 cada barra de «Registros» con su origen; la que el formato no distingue pide su medidor', async () => {
  const { pintar, pitF100 } = await cargar();
  const registros = [
    { letra: 'C', cabecera: 'ALFA | Barra 10kV | kWh', origen: 'medidor', medidores: ['B-AA1T1'] },
    { letra: 'D', cabecera: 'ALFA | Barra 10kV | kVARh', origen: 'medidor', medidores: ['B-AA1T1'] },
    { letra: 'E', cabecera: 'BETA | Barra 10kV | kWh', motivo: 'SET 2 10 kV tiene 2 columnas (E, F): declárelo' },
    { letra: 'G', cabecera: 'GAMMA | Barra 22.9kV | kWh', origen: 'alimentadores', alimentadores: ['CC201', 'CC202'] },
  ];
  const html = pintar({ ...ESTADO, registros, declaradas: {} });
  assert.ok(html.includes('Registros por barra (2/3)'), html);
  assert.ok(html.includes('medidor · B-AA1T1') && html.includes('alimentadores · CC201+CC202'), html);
  assert.ok(html.includes('aria-label="Medidores de E"') && !html.includes('aria-label="Medidores de C"'), html);
  assert.ok(!html.includes('kVARh'), 'una fila por barra, no por magnitud');
  assert.equal(typeof pitF100.declarar, 'function');
  assert.ok(!pintar(ESTADO).includes('Registros por barra'), 'sin informe, sin tabla');
});

test('107:RF-226 las fechas del panel van en la hora del equipo, no en la UTC del servidor', async () => {
  const { fecha } = await cargar();
  // Sin zona, ya es la hora local: se corta tal cual.
  assert.equal(fecha('2026-12-09T10:15:00'), '2026-12-09 10:15');
  // Con zona (la que da el servidor), la hora del equipo: la misma que pinta Date en este proceso.
  const d = new Date('2026-12-10T02:24:00Z');
  const dos = (n) => String(n).padStart(2, '0');
  const local = `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())} ${dos(d.getHours())}:${dos(d.getMinutes())}`;
  assert.equal(fecha('2026-12-10T02:24:00Z'), local);
  assert.equal(fecha('2026-12-10T02:24:00+00:00'), local);
  assert.equal(fecha(null), '');
});