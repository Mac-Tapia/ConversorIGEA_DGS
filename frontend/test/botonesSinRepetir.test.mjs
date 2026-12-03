import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync, readdirSync, statSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// Usuario, 2026-12-03: «el frontend debe corregirse y deben estar actualizados los botones en la web en su lugar; no debe
// haber dos botones repetidos». Cada prueba falla si vuelve uno de los repetidos que se quitaron ese día.
const raiz = fileURLToPath(new URL('..', import.meta.url));
const leer = (rel) => readFileSync(join(raiz, rel), 'utf8');
const veces = (texto, trozo) => texto.split(trozo).length - 1;

function fuentes(dir) {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? fuentes(p) : /\.tsx?$/.test(n) ? [p] : [];
  });
}

test('039:RF-17 un solo botón de recalibrar por la vía de 028:RF-21, después de 2.4 y con los criterios de 2.3', () => {
  const todo = fuentes(join(raiz, 'src')).map((p) => readFileSync(p, 'utf8')).join('\n');
  assert.equal(veces(todo, 'api.recalibrar('), 1, 'dos botones lanzaban la misma recalibración');
  const demanda = leer('src/features/powerfactory/DemandaMedida.tsx');
  assert.equal(veces(demanda, 'Recalibrar con estos criterios'), 0);
  assert.equal(veces(demanda, '<Recalibrar '), 1);
  // En su lugar: tras «2.4 · Escalar las demás cargas y ajustar», no encima de «2.1 · Libros de medición».
  assert.ok(demanda.indexOf('<Recalibrar ') > demanda.indexOf('<AjusteCabecera '), 'la recalibración va tras 2.4');
  assert.match(demanda, /periodoTabla=\{periodo\} maximoMesTabla=\{maximoMes\} aSuMaxima=\{aSuMaxima\}/);
  // El rótulo no repite el «Recalibrar (n.º k)» de 2.4, que hace otra cosa (la máxima elegida arriba).
  assert.match(demanda, /'Escanear y recalibrar'/);
  assert.doesNotMatch(demanda, /: 'Recalibrar'\}/);
});

test('042:RF-114 el «Con proyecto» optimizado y sus «Aplicar en «Con proyecto»» se ven en un solo sitio', () => {
  const cargas = leer('src/features/powerfactory/CargasTab.tsx');
  assert.match(cargas, /const obrasEnSuBloque = verObras && ofrecerObrasEstadoActual\(paraObras\);/);
  assert.match(cargas, /conProyecto=\{obrasEnSuBloque \? null : conProyecto\}/);
  assert.match(cargas, /\{obrasEnSuBloque && \(\s*<ObrasEstadoActual /);
});

test('«Diagnosticar» no se repite con acciones distintas en la misma vista', () => {
  // El panel de alimentadores está siempre a la vista, sobre las pestañas: su rótulo no puede ser el de una pestaña.
  const reconstruccion = leer('src/features/conversion/ReconstructionPanel.tsx');
  const sistema = leer('src/features/conversion/Modules.tsx');
  const pit = leer('src/features/pit/EstudioPit.tsx');
  assert.match(reconstruccion, />Diagnosticar la reconstrucción</);
  assert.doesNotMatch(reconstruccion, />Diagnosticar</);
  assert.doesNotMatch(sistema, />Diagnosticar</);
  assert.match(sistema, /Ver qué datos faltan/);
  assert.match(pit, />Diagnosticar</, 'el de «Estudio PIT» se queda: es el único con ese rótulo');
});

test('descargar y cargar en DIgSILENT van en su fila, no dentro de «Por SET»', () => {
  const feeders = leer('src/features/conversion/FeedersPanel.tsx');
  const desde = feeders.indexOf('<span>Por SET:</span>');
  const filaSet = feeders.slice(desde, feeders.indexOf('</div>', desde));
  assert.ok(desde > 0);
  assert.doesNotMatch(filaSet, /pfFlow|DescargaZip/);
  assert.equal(veces(feeders, 'Cargar en DIgSILENT + flujo'), 2, 'el de la selección y el de cada DGS unido, con el mismo rótulo');
});
