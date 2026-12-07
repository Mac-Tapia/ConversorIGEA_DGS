import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// 2026-12-06: el libro de cargas nuevas de Nasca dejó 117 avisos «sin kVAR ni FP» y «sin kVA_instalado», uno por globo,
// y la pestaña «Cargas en DIgSILENT» era una pared amarilla. 008:RF-32: hasta dos a la vista; desde el tercero, plegados.
let modulo;
async function cargar() {
  if (modulo) return modulo;
  const salida = await build({
    stdin: {
      contents: `
        import { createElement } from 'react';
        import { renderToStaticMarkup } from 'react-dom/server';
        import { AvisosPlegables } from './src/shared/AvisosPlegables';
        export function pintar(props) { return renderToStaticMarkup(createElement(AvisosPlegables, props)); }`,
      resolveDir: fileURLToPath(new URL('../', import.meta.url)), loader: 'tsx',
    },
    bundle: true, write: false, format: 'cjs', platform: 'node', packages: 'external', jsx: 'automatic',
  });
  const m = { exports: {} };
  new Function('require', 'module', 'exports', salida.outputFiles[0].text)(createRequire(import.meta.url), m, m.exports);
  modulo = m.exports;
  return modulo;
}

test('008:RF-32 hasta dos avisos se ven; desde el tercero van plegados con su número', async () => {
  const { pintar } = await cargar();
  assert.equal(pintar({ avisos: [] }), '');
  const dos = pintar({ avisos: ['fila 2: sin kVAR ni FP', 'fila 3: sin kVA_instalado'] });
  assert.doesNotMatch(dos, /<details/);
  assert.equal((dos.match(/<p class="alert alert-warn">/g) || []).length, 2);

  const filas = Array.from({ length: 117 }, (_, i) => `hoja ActualizacionDemanda2026, fila ${i + 2}: sin kVAR ni FP`);
  const muchos = pintar({ avisos: [...filas, filas[0]], titulo: 'avisos del libro' });
  assert.match(muchos, /^<details class="avisos-plegables alert alert-warn">/);
  assert.match(muchos, /<summary>117 avisos del libro: ver el detalle<\/summary>/);   // sin repetir
  assert.doesNotMatch(muchos, /<details[^>]* open/);                                  // plegado al llegar
  assert.equal((muchos.match(/<li>/g) || []).length, 117);                             // nada se pierde
});

test('008:RF-32 ninguna lista de avisos de la web pinta un globo por aviso', () => {
  const raiz = fileURLToPath(new URL('../src/', import.meta.url));
  const globoPorAviso = /\.map\(\((\w+)\) => <p (?:key=\{\1\} )?className="alert alert-warn[^"]*"(?: key=\{\1\})?>\{\1\}<\/p>\)/;
  const malos = [];
  const recorrer = (d) => {
    for (const n of readdirSync(d)) {
      const p = join(d, n);
      if (statSync(p).isDirectory()) recorrer(p);
      else if (p.endsWith('.tsx') && globoPorAviso.test(readFileSync(p, 'utf8'))) malos.push(p.slice(raiz.length));
    }
  };
  recorrer(raiz);
  assert.deepEqual(malos, []);
});
