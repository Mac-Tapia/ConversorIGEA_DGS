import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

// 086:RF-181 (2026-12-05): los criterios que el código traía fijos (bancos, secciones, crecimiento, SET nueva) se editan
// en la misma pantalla «Perfil de la empresa»; lo editado se sube como perfil propio, sin perder lo que se hereda.
let modulo;
async function cargar() {
  if (modulo) return modulo;
  const salida = await build({
    stdin: {
      contents: `export { perfilConCriterios, textoDeValor } from './src/features/conversion/PerfilEmpresa';`,
      resolveDir: fileURLToPath(new URL('../', import.meta.url)), loader: 'tsx',
    },
    bundle: true, write: false, format: 'cjs', platform: 'node', packages: 'external', jsx: 'automatic',
  });
  const m = { exports: {} };
  new Function('require', 'module', 'exports', salida.outputFiles[0].text)(createRequire(import.meta.url), m, m.exports);
  modulo = m.exports;
  return modulo;
}

test('086:RF-181 solo cambia la clave tocada y conserva la herencia y lo demás de la sección', async () => {
  const { perfilConCriterios } = await cargar();
  const propio = { perfil: 'referencia', planificacion: { tasa_regulada: 0.12 } };
  const nuevo = perfilConCriterios(propio, { 'planificacion.crecimiento_demanda_anual': '0,05' });
  assert.deepEqual(nuevo, { perfil: 'referencia', planificacion: { tasa_regulada: 0.12, crecimiento_demanda_anual: 0.05 } });
  assert.deepEqual(propio, { perfil: 'referencia', planificacion: { tasa_regulada: 0.12 } }, 'no toca el original');
});

test('086:RF-181 lee listas y objetos JSON, y una casilla vacía quita la clave', async () => {
  const { perfilConCriterios } = await cargar();
  const nuevo = perfilConCriterios({ escalera: { secciones_normalizadas: ['A'] } }, {
    'escalera.secciones_normalizadas': '',
    'calibracion.bancos_kvar_por_tension': '{"13.2": 300}',
  });
  assert.deepEqual(nuevo, { calibracion: { bancos_kvar_por_tension: { '13.2': 300 } } });
});

test('086:RF-180 el valor se enseña como se escribiría', async () => {
  const { textoDeValor } = await cargar();
  assert.equal(textoDeValor(null), '');
  assert.equal(textoDeValor(0.03), '0.03');
  assert.equal(textoDeValor(['AA05003D']), '["AA05003D"]');
});
