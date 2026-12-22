import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

// 086:RF-192 (usuario, 2026-12-21: «está dando información no válida, debería dar el estado actual»).
const ruta = (rel) => fileURLToPath(new URL(`../src/${rel}`, import.meta.url));
async function cargar() {
  const salida = await build({ entryPoints: [ruta('features/asistente/operacionesVigentes.ts')], bundle: true, write: false,
    format: 'esm', platform: 'node' });
  return import(`data:text/javascript;base64,${Buffer.from(salida.outputFiles[0].contents).toString('base64')}`);
}

test('086:RF-192: arriba lo que corre y el último intento de cada operación; lo reemplazado y lo viejo, al historial', async () => {
  const { separarOperaciones } = await cargar();
  const ahora = 1_000_000;
  const j = (id, title, status, horas, lane = 'aprendizaje') => ({ id, title, lane, status, created_at: ahora - horas * 3600 });
  const { actuales, historial } = separarOperaciones([
    j('viejo', 'Colab · Pronóstico', 'failed', 1),
    j('nuevo', 'Colab · Pronóstico', 'running', 0.2),
    j('corte', 'Optimizar «Con proyecto» · X', 'interrumpido', 30, 'obras'),
    j('lento', 'Optimizar «Con proyecto» · Y', 'running', 50, 'obras'),
    j('hecho', 'Proyección', 'done', 2, 'gemelo'),
  ], ahora);
  assert.deepEqual(actuales.map((x) => x.id), ['nuevo', 'hecho', 'lento'], 'lo que corre, aunque empezara hace días, es actual');
  assert.deepEqual(historial.map((x) => x.id).sort(), ['corte', 'viejo'], 'el fallo ya reintentado y el corte de otro día');
  const panel = readFileSync(ruta('features/asistente/MonitorAgente.tsx'), 'utf-8');
  assert.match(panel, /separarOperaciones\(operaciones, Date\.now\(\) \/ 1000\)/);
  assert.match(panel, /Historial \(\{historial\.length\}\)/, 'el historial se pliega, no se borra');
});
