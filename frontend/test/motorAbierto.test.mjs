import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// 117 T13: sin DIgSILENT la web calibra con el motor abierto (RF-12) y estudia sobre esa calibración (RF-7, RF-22,
// RF-23). Antes de la T13 la pestaña «Cargas en DIgSILENT» sin DIgSILENT solo decía «Elija un proyecto»: no había
// con qué calibrar ni estudiar aunque los alimentadores estuvieran convertidos.
const FRONT = fileURLToPath(new URL('../', import.meta.url));
const fuente = (r) => readFileSync(join(FRONT, r), 'utf-8');

async function logica() {
  const salida = await build({
    stdin: { contents: `export * from './src/features/powerfactory/motorAbiertoLogica';`, resolveDir: FRONT, loader: 'ts' },
    bundle: true, format: 'cjs', platform: 'node', write: false,
  });
  const require = createRequire(import.meta.url);
  const m = { exports: {} };
  new Function('module', 'exports', 'require', salida.outputFiles[0].text)(m, m.exports, require);
  return m.exports;
}

test('117:RF-12 solo los alimentadores convertidos tienen red para el motor abierto', async () => {
  const { alimentadoresConvertidos } = await logica();
  const filas = [
    { feeder: 'B', conversion: { status: 'ok' } },
    { feeder: 'A', conversion: { status: 'error' } },
    { feeder: 'C', conversion: null },
    { feeder: 'D', conversion: { status: 'ok' } },
  ];
  assert.deepEqual(alimentadoresConvertidos(filas), ['B', 'D']);
});

test('117:RF-12 la calibración abierta se enseña por alimentador, con los que quedaron sin máxima', async () => {
  const { filasDeCalibracion } = await logica();
  const filas = filasDeCalibracion({
    informes: { F2: { status: 'OK', cuadrado: true, objetivo: { kw: 1000 }, cabecera: { kw: 1004 }, desvio: { kw: 0.004 } } },
    sin_maxima: { F1: 'sin medición de cabecera' },
  });
  assert.deepEqual(filas.map((f) => f.alimentador), ['F1', 'F2']);
  assert.equal(filas[0].estado, 'SIN_CALIBRAR');
  assert.equal(filas[0].motivo, 'sin medición de cabecera');
  assert.equal(filas[1].cuadrado, true);
  assert.ok(Math.abs(filas[1].desvioPct - 0.4) < 1e-9);
});

test('117:RF-22 los estudios no ofrecidos van aparte con su motivo; RF-23 cada guardado dice su motor', async () => {
  const { estudiosOfrecidos, motorDelEstudio } = await logica();
  const o = estudiosOfrecidos([
    { estudio: 'flujo', ofrecido: true, motivo: '' },
    { estudio: 'armonicos', ofrecido: false, motivo: 'sin motor abierto' },
  ]);
  assert.deepEqual(o.ofrecidos, ['flujo']);
  assert.deepEqual(o.no, [{ estudio: 'armonicos', motivo: 'sin motor abierto' }]);
  assert.equal(motorDelEstudio({ entregado: 'abierto', motores: { abierto: { motor: 'pandapower', version: '3.1' } } }),
    'pandapower 3.1');
  assert.match(motorDelEstudio({ entregado: null, notas: ['no converge'] }), /sin calcular: no converge/);
});

test('117:RF-7 RF-12 sin DIgSILENT la pestaña ofrece calibrar y estudiar con el motor abierto', () => {
  const cargas = fuente('src/features/powerfactory/CargasTab.tsx');
  assert.match(cargas, /<DemandaMedida project="" feeders=\{ordenAbierto\} abierto \/>/,
    'sin DIgSILENT la demanda medida no se ofrece sobre los convertidos');
  // 117 T13: sin el motor de DIgSILENT (no solo sin DIgSILENT instalado), el paso de los estudios abiertos.
  assert.match(cargas, /sinMotorPf && !current && <div className="step-box">[\s\S]*?<EstudiosAbiertosPanel \/>/,
    'sin DIgSILENT no están los estudios del motor abierto');
  const demanda = fuente('src/features/powerfactory/DemandaMedida.tsx');
  assert.match(demanda, /<CalibracionAbiertaPanel /, 'la máxima no lleva a la calibración abierta');
  const panel = fuente('src/features/powerfactory/MotorAbierto.tsx');
  assert.match(panel, /api\.calibrarAbierto\(/);
  assert.match(panel, /api\.estudiarAbierto\(/);
  const cliente = fuente('src/api/client.ts');
  assert.match(cliente, /\/calibracion-abierta/);
  const pasos = fuente('src/shared/pasoDeTrabajo.ts');
  assert.match(pasos, /calibracion_abierta: 'pf-calibracion'/);
});
