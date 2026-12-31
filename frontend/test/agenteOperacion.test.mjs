// 114:RF-185: los textos de la tarjeta del agente de operación.
import assert from 'node:assert/strict';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild';

const entrada = fileURLToPath(new URL('../src/features/asistente/textosOperacion.ts', import.meta.url));
const salida = await build({ entryPoints: [entrada], bundle: true, format: 'esm', write: false });
const m = await import(`data:text/javascript;base64,${Buffer.from(salida.outputFiles[0].text).toString('base64')}`);
const base = { entregable: 'pide', en_uso: true, hecho: false, marcador: { comparadas: 0, aciertos: 0 } };
const propuesta = { accion: 'convertir', texto: 'Convertir.', coincide_con_hoy: false, hoy: 'Importar.', pendientes: [], fallo: null };

test('114:RF-185: dice qué propone, qué falló, si ya está hecho o si falta su modelo', () => {
  assert.equal(m.textoPropuesta({ ...base, propuesta }), 'Convertir.');
  assert.equal(m.textoPropuesta({ ...base, propuesta: { ...propuesta, fallo: { modulo: 'estudios', sintoma: 'x' } } }),
    'Falló Estudios eléctricos. Convertir.');
  assert.match(m.textoPropuesta({ ...base, hecho: true }), /ya está hecho/);
  assert.match(m.textoPropuesta({ ...base, en_uso: false }), /Colab/);
  assert.match(m.textoComparacion(propuesta), /Importar/);
  assert.equal(m.textoMarcador(base.marcador), '');
  assert.equal(m.textoMarcador({ comparadas: 4, aciertos: 3 }), 'Acertó 3 de 4 pasos.');
});
