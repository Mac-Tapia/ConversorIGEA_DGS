import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// Spec 111, T37 (RF-35 a RF-39): el unifilar con React Flow y ELK, con sus fases. La lógica se prueba sin navegador y
// la disposición con el mismo ELK que corre en el trabajador de la página.
const FRONT = fileURLToPath(new URL('../', import.meta.url));
const PLANO = join(FRONT, 'src', 'features', 'plano');
const requerir = createRequire(import.meta.url);

let modulo;
async function cargar() {
  for (const f of ['logicaUnifilarFlujo.ts', 'UnifilarFlujo.tsx', 'disposicionElk.ts', 'elkTrabajador.ts'])
    assert.ok(existsSync(join(PLANO, f)), `falta src/features/plano/${f} (111:RF-35)`);
  if (modulo) return modulo;
  const salida = await build({
    stdin: {
      contents: `
        import { createElement } from 'react';
        import { renderToStaticMarkup } from 'react-dom/server';
        import { UnifilarFlujo } from './src/features/plano/UnifilarFlujo';
        import { InspectorElemento } from './src/features/plano/InspectorElemento';
        export * from './src/features/plano/logicaUnifilarFlujo';
        export const pintar = (props) => renderToStaticMarkup(createElement(UnifilarFlujo, props));
        export const pintarInspector = (props) => renderToStaticMarkup(createElement(InspectorElemento, props));`,
      resolveDir: FRONT, loader: 'tsx',
    },
    bundle: true, write: false, format: 'cjs', platform: 'node', packages: 'external', jsx: 'automatic',
  });
  const m = { exports: {} };
  new Function('require', 'module', 'exports', salida.outputFiles[0].text)(requerir, m, m.exports);
  modulo = m.exports;
  return modulo;
}

const barra = (codigo) => ({ codigo, nombre_pf: codigo, lat: null, lon: null, deducido: [], calidad: 'ok', avisos: [], errores: [] });
const tramo = (codigo, desde, hasta, fases = 'ABC') => ({ codigo, nombre_pf: codigo, desde, hasta, fases, tipo: 'AAAC',
  aereo: true, longitud_m: 100, vertices: [], paralelo_con: [], original: {}, deducido: [], calidad: 'ok', avisos: [] });
const vista = () => ({
  alimentador: 'A1', kv: 10, fuente: 'N0', source_crs: null, target_crs: 'EPSG:4326', sin_coordenadas: false, revision: 'r'.repeat(64),
  barras: ['N0', 'N1', 'N2', 'N3', 'N4'].map(barra),
  tramos: [tramo('T-1', 'N0', 'N1'), tramo('T-2', 'N1', 'N2'), tramo('T-3', 'N1', 'N3', 'AB'), tramo('T-4', 'N3', 'N4', 'C'),
    tramo('T-9', 'N2', 'NZ')],
  sed: [{ codigo: 'S-5', nombre_pf: 'S-5', barra: 'N4', tramo: null, kva: 25 }],
  maniobras: [{ codigo: 'SW-1', nombre_pf: 'SW-1', clase: 'seccionador', tramo: 'T-2', barra: null, estado: 'abierto' },
    { codigo: 'SW-1', nombre_pf: 'SW-1', clase: 'seccionador', tramo: 'T-2', barra: null, estado: 'abierto' }],
  tipos_de_linea: ['AAAC'], colisiones: [], avisos: [],
  unifilar: { fuente: 'N0', niveles: 4, ancho: 2, sin_alcanzar: [],
    barras: [{ codigo: 'N0', nivel: 0, orden: 0 }, { codigo: 'N1', nivel: 1, orden: 0 }, { codigo: 'N2', nivel: 2, orden: 0 },
      { codigo: 'N3', nivel: 2, orden: 1 }, { codigo: 'N4', nivel: 3, orden: 0 }] },
});

test('111:RF-36 cada tramo con sus fases; sin dato se dice, no se supone trifásico', async () => {
  const { fasesDe, fasesDeBarras } = await cargar();
  assert.deepEqual([fasesDe('ABC').numero, fasesDe('ab').numero, fasesDe('C').numero, fasesDe(null).numero], [3, 2, 1, 0]);
  assert.equal(fasesDe('').texto, 'fases sin dato');
  assert.match(fasesDe('C').texto, /monofásico \(C\)/);
  const f = fasesDeBarras(vista());
  assert.equal(f.get('N3').letras, 'ABC', 'la barra recibe las fases de todos sus tramos');
  assert.equal(f.get('N4').letras, 'C');
});

test('111:RF-35 la maniobra parte su tramo, la SED cuelga de su barra y lo que no está se cuenta', async () => {
  const { elementosUnifilar } = await cargar();
  const e = elementosUnifilar(vista());
  const ids = e.nodos.map((n) => n.id);
  assert.equal(ids.filter((i) => i === 'm:SW-1').length, 1, 'la maniobra de los dos extremos se dibuja una vez');
  assert.deepEqual(e.aristas.filter((a) => a.codigo === 'T-2').map((a) => [a.desde, a.hasta]), [['b:N1', 'm:SW-1'], ['m:SW-1', 'b:N2']]);
  assert.ok(e.aristas.some((a) => a.desde === 'b:N4' && a.hasta === 's:S-5' && a.conexion));
  assert.deepEqual(e.sinDibujar, ['T-9']);
  assert.equal(e.aristas.find((a) => a.codigo === 'T-4').fases.clase, 'unifilar-fases-1');
});

test('111:RF-35 ELK dispone el esquema desde la cabecera hacia la derecha', async () => {
  const { grafoElk, posicionesDe, OPCIONES_ELK } = await cargar();
  const ELK = requerir('elkjs/lib/elk.bundled.js');
  const grafo = grafoElk(vista());
  assert.equal(grafo.children[0].id, 'b:N0', 'la cabecera va primero en el orden del modelo');
  assert.equal(OPCIONES_ELK['elk.edgeRouting'], 'ORTHOGONAL');
  const pos = posicionesDe(await new ELK().layout(grafo));
  const x = (id) => pos.get(id).x;
  assert.ok(x('b:N0') < x('b:N1') && x('b:N1') < x('m:SW-1') && x('m:SW-1') < x('b:N2'), 'el recorrido no avanza a la derecha');
  assert.ok(x('b:N1') < x('b:N3') && x('b:N3') < x('b:N4') && x('b:N4') < x('s:S-5'));
});

test('111:RF-37 los valores por fase y su banda los da el servidor; sin ellos, ninguno', async () => {
  const { valoresPorFase, textoPorFase, hayValoresPorFase } = await cargar();
  const capas = { pintable: true, capas: {
    tension: { elementos: [{ codigo: 'N4', valor: 0.93, banda: 'baja', motor: 'abierto', incumple: null,
      por_fase: [{ fase: 'C', valor: 0.93, banda: 'baja' }] }, { codigo: 'N1', valor: 0.99, banda: 'normal', motor: 'abierto', incumple: null }] },
    cargabilidad: { elementos: [{ codigo: 'T-3', valor: 80, banda: 'normal', motor: 'abierto', incumple: null,
      por_fase: [{ fase: 'A', valor: 80, banda: 'normal' }, { fase: 'B', valor: 40, banda: 'normal' }] }] } } };
  const v = valoresPorFase(capas);
  assert.deepEqual([...v.keys()].sort(), ['N4', 'T-3']);
  assert.match(textoPorFase(v.get('N4').tension, 'p.u.'), /^C 0,93 p\.u\. \(baja\)$/);
  assert.equal(textoPorFase(v.get('T-3').cargabilidad, '%'), 'A 80 % · B 40 %');
  assert.ok(hayValoresPorFase(capas));
  assert.ok(!hayValoresPorFase({ ...capas, pintable: false }), 'pinta resultados no pintables');
});

test('111:RF-35 dos SED con el mismo código no repiten id: en la misma barra una, en otra barra las dos', async () => {
  // La fuente da una SED por carga: dos cargas con el mismo `sed_code` traen dos entradas con el mismo código. Con el
  // id solo del código, ELK se quedaba con un nodo y React Flow chocaba las claves.
  const { elementosUnifilar, grafoElk, posicionesDe } = await cargar();
  const v = vista();
  v.sed = [{ codigo: 'S-5', nombre_pf: 'S-5', barra: 'N4', tramo: null, kva: 25 },
    { codigo: 'S-5', nombre_pf: 'S-5', barra: 'N4', tramo: null, kva: 25 },
    { codigo: 'S-5', nombre_pf: 'S-5', barra: 'N2', tramo: null, kva: 50 }];
  const e = elementosUnifilar(v);
  const ids = (xs) => xs.map((x) => x.id);
  assert.equal(new Set(ids(e.nodos)).size, e.nodos.length, `ids de nodo repetidos: ${ids(e.nodos)}`);
  assert.equal(new Set(ids(e.aristas)).size, e.aristas.length, `ids de arista repetidos: ${ids(e.aristas)}`);
  const seds = e.nodos.filter((n) => n.tipo === 'sed');
  assert.deepEqual(seds.map((n) => [n.codigo, n.barra]), [['S-5', 'N4'], ['S-5', 'N2']]);
  const ELK = requerir('elkjs/lib/elk.bundled.js');
  const pos = posicionesDe(await new ELK().layout(grafoElk(v, e)));
  for (const n of seds) assert.ok(pos.has(n.id), `ELK no dispone ${n.id}`);
});

test('111:RF-37 la leyenda dice «equilibrado» solo si el motor lo corrió; DIgSILENT sin fases no lo afirma', async () => {
  const { estadoFlujo, pintar } = await cargar();
  const sin = { pintable: true, capas: { tension: { elementos: [{ codigo: 'N1', valor: 0.99, banda: 'normal', motor: 'abierto', incumple: null }] } } };
  assert.equal(estadoFlujo(null), null);
  assert.equal(estadoFlujo({ ...sin, pintable: false }), null);
  assert.equal(estadoFlujo({ ...sin, flujo: 'equilibrado' }), 'equilibrado');
  assert.equal(estadoFlujo({ ...sin, flujo: 'DIgSILENT' }), 'sinFases', 'DIgSILENT no da fases: no es «equilibrado»');
  assert.equal(estadoFlujo({ ...sin, flujo: 'desequilibrado' }), 'sinFases');
  assert.equal(estadoFlujo(sin), 'sinFases', 'sin decir el flujo, no se supone equilibrado');
  const con = { pintable: true, flujo: 'desequilibrado', capas: { tension: { elementos: [{ codigo: 'N4', valor: 0.93,
    banda: 'baja', motor: 'abierto', incumple: null, por_fase: [{ fase: 'C', valor: 0.93, banda: 'baja' }] }] } } };
  assert.equal(estadoFlujo(con), 'porFase');
  // La leyenda va con el esquema también mientras ELK lo dispone.
  const html = pintar({ vista: vista(), elegido: null, capas: { ...sin, flujo: 'DIgSILENT' }, onElegir: () => {} });
  assert.doesNotMatch(html, /Flujo equilibrado/);
  assert.match(html, /Sin valores por fase/);
});

test('111:RF-37 el inspector muestra la tensión de cada fase de la barra y la cargabilidad de cada fase del tramo', async () => {
  const { valoresPorFase, pintarInspector } = await cargar();
  const capas = { pintable: true, flujo: 'desequilibrado', capas: {
    tension: { elementos: [{ codigo: 'N4', valor: 1.07, banda: 'alta', motor: 'abierto', incumple: null,
      por_fase: [{ fase: 'A', valor: 0.99, banda: 'normal' }, { fase: 'B', valor: 1.07, banda: 'alta' }] }] },
    cargabilidad: { elementos: [{ codigo: 'T-4', valor: 120, banda: 'sobrecarga', motor: 'abierto', incumple: null,
      por_fase: [{ fase: 'C', valor: 120, banda: 'sobrecarga' }] }] } } };
  const v = valoresPorFase(capas);
  const b = vista().barras[4];
  const barraHtml = pintarInspector({ elemento: { clase: 'barra', codigo: 'N4', alimentador: 'A1', dato: b }, porFase: v.get('N4') });
  assert.match(barraHtml, /Tensión por fase/);
  assert.match(barraHtml, /<dt>A<\/dt><dd>0,99 p\.u\. <span[^>]*>normal<\/span>/);
  assert.match(barraHtml, /<dt>B<\/dt><dd>1,07 p\.u\. <span[^>]*>alta<\/span>/);
  const t = { ...vista().tramos[3], errores: [] };
  const tramoHtml = pintarInspector({ elemento: { clase: 'tramo', codigo: 'T-4', alimentador: 'A1', dato: t }, porFase: v.get('T-4') });
  assert.match(tramoHtml, /Cargabilidad por fase[\s\S]*<dt>C<\/dt><dd>120 % <span[^>]*>sobrecarga<\/span>/);
  assert.doesNotMatch(pintarInspector({ elemento: { clase: 'barra', codigo: 'N1', alimentador: 'A1', dato: b } }), /por fase/,
    'con el flujo equilibrado no hay valores por fase que enseñar');
});

test('111:RF-38 una vista demasiado grande va a la vista simple y lo dice; la disposición se guarda por vista', async () => {
  const { motivoVistaSimple, claveDisposicion, LIMITE_NODOS_FLUJO, pintar } = await cargar();
  assert.equal(motivoVistaSimple(vista()), null);
  const grande = vista();
  grande.barras = Array.from({ length: LIMITE_NODOS_FLUJO + 1 }, (_x, i) => barra(`B${i}`));
  assert.match(motivoVistaSimple(grande), /más de los \d+ que el esquema dibuja/);
  assert.notEqual(claveDisposicion(vista()), claveDisposicion(grande));
  const html = pintar({ vista: grande, elegido: null, capas: null, onElegir: () => {} });
  assert.match(html, /Se muestra la vista simple/);
  assert.match(html, /<svg role="img"[^>]*>[\s\S]*data-codigo="N0"/, 'el respaldo no dibuja la vista simple');
  // Sin respaldo, el esquema se dispone fuera del hilo de la página: mientras, lo dice.
  assert.match(pintar({ vista: vista(), elegido: null, capas: null, onElegir: () => {} }), /Disponiendo el esquema/);
});

test('111:RF-39 las bibliotecas del unifilar, fijadas y libres', () => {
  const paquete = JSON.parse(readFileSync(join(FRONT, 'package.json'), 'utf8'));
  for (const [nombre, licencia] of [['@xyflow/react', /MIT/], ['elkjs', /EPL-2\.0/]]) {
    assert.match(paquete.dependencies[nombre] ?? '', /^\d+\.\d+\.\d+$/, `${nombre} sin versión fijada`);
    const propio = JSON.parse(readFileSync(join(FRONT, 'node_modules', ...nombre.split('/'), 'package.json'), 'utf8'));
    assert.match(String(propio.license), licencia, `${nombre}: licencia ${propio.license}`);
  }
  assert.ok(!paquete.dependencies.gojs && !paquete.dependencies['@joint/plus'], 'el unifilar no depende de bibliotecas de pago');
});
