import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { existsSync } from 'node:fs';

/** Spec 072, T48: el procedimiento de la norma del PIDE en las pestañas «PIDE» y «Largo plazo», sin servidor. */
const RAIZ = fileURLToPath(new URL('..', import.meta.url));
const FICHERO = 'src/features/powerfactory/ProcedimientoPIDE.tsx';

async function cargar() {
  // Sin el componente, la prueba cae por su aserción y no por un error del empaquetador.
  assert.ok(existsSync(new URL(`../${FICHERO}`, import.meta.url)), `falta ${FICHERO}`);
  const salida = await build({ stdin: { contents: `
    import { createElement } from 'react';
    import { renderToStaticMarkup } from 'react-dom/server';
    import { ProcedimientoNormaPIDE, textoAnios, textoEstadoNorma } from './${FICHERO.replace('.tsx', '')}';
    import { GemeloPIDE } from './src/features/powerfactory/GemeloPIDE';
    import { TipoDeAnalisis } from './src/features/powerfactory/TipoDeAnalisis';
    import { Ctx } from './src/shared/context';
    export { textoAnios, textoEstadoNorma };
    export const vista = (props) => renderToStaticMarkup(createElement(ProcedimientoNormaPIDE, props));
    export const tipo = (props) => renderToStaticMarkup(createElement(TipoDeAnalisis, {
      onTipo: () => undefined, onAnio: () => undefined, error: '', planificacion: true, ...props }));
    export const gemelo = (props) => renderToStaticMarkup(createElement(Ctx.Provider, { value: {
      ws:{id:'W'}, jobs:{}, active:{}, health:{edicion:{producto:true,beta:[]}},
      run: async (f) => f(), startJob: async (f) => f() } },
      createElement(GemeloPIDE, {project:'P',feeders:['F1'],plazo:'pide',anio:'',onAnio:()=>undefined,tipos:null,...props})));`,
    resolveDir: RAIZ, loader: 'tsx' },
    bundle: true, write: false, format: 'cjs', platform: 'node', jsx: 'automatic' });
  const modulo = { exports: {} };
  new Function('require', 'module', 'exports', salida.outputFiles[0].text)(createRequire(import.meta.url), modulo, modulo.exports);
  return modulo.exports;
}

const cita = (articulo) => ({ acto: 'Norma de prueba', articulo, estado: 'prepublicada', obligatoria: false });
const paso = (clave, orden, etapa, titulo, articulo, formatos, falta = []) => ({
  clave, orden, etapa, titulo, articulo, cita: cita(articulo), formatos: formatos.map((c) => ({ codigo: c, nombre: c })),
  entradas: [], falta, estado: falta.length ? 'falta' : 'listo' });
const cal = (xs, base) => xs.map((a) => ({ relativo: a, calendario: base + a }));
const PROC = {
  tipo: 'pide', norma: { acto: 'Norma de prueba', estado: 'prepublicada', obligatoria: false },
  etapas: {}, project: 'P', capex: { nombre: 'capex.xlsx', origen: 'perfil' }, huecos: [],
  anio_presentacion: 2031, origen_anio: 'pide_aprobado',
  anios: { anio_presentacion: 2031, anio_base: 2030, historico: { desde: 2021, hasta: 2030, cita: cita('art. 7.2') },
    horizonte_anios: 20, fin_horizonte: 2050, tabla_1: cal([0, 4, 8, 12, 16, 20], 2030),
    largo_plazo: cal([4, 8, 12, 16, 20], 2030), detalle_pide: cal([4, 5, 6, 7], 2030), citas: {} },
  pasos: [
    paso('mercado', 1, 'largo_plazo', 'Análisis del mercado eléctrico', 'art. 7', ['F01'], ['proyección aceptada (031)']),
    paso('diagnostico', 2, 'largo_plazo', 'Diagnóstico del sistema', 'art. 8', ['F02', 'F06']),
    paso('formulacion_pide', 5, 'pide', 'Formulación del PIDE', 'art. 12', ['F08']),
  ],
};

test('072:RF-113 la pestaña enseña los pasos de la norma en su orden, con su artículo, sus formatos y lo que falta', async () => {
  const { vista } = await cargar();
  const html = vista({ proc: PROC, error: '' });
  const i = ['Análisis del mercado eléctrico', 'Diagnóstico del sistema', 'Formulación del PIDE'].map((t) => html.indexOf(t));
  assert.ok(i.every((x) => x > 0) && i[0] < i[1] && i[1] < i[2], 'en el orden de la norma');
  for (const t of ['art. 7', 'art. 8', 'art. 12', 'F01', 'F02, F06', 'F08', 'Falta: proyección aceptada (031)']) {
    assert.ok(html.includes(t), t);
  }
  assert.equal((html.match(/badge ok/g) ?? []).length, 2);
  assert.equal((html.match(/badge warn/g) ?? []).length, 1);
  assert.ok(html.includes('no obliga'), 'la prepublicada no se presenta como obligatoria');
});

test('072:RF-113, 072:RF-107 los años salen del procedimiento y se dice de dónde sale el año de presentación', async () => {
  const { textoAnios, vista } = await cargar();
  const t = textoAnios(PROC);
  for (const x of ['Presentación 2031', 'siguiente al PIDE aprobado', 'año 00 2030', 'histórico 2021–2030',
    'detalle del PIDE 2034–2037', 'hasta 2050']) assert.ok(t.includes(x), x);
  assert.ok(textoAnios({ ...PROC, tipo: 'largo_plazo' }).includes('alternativas en 2034, 2038, 2042, 2046, 2050'));
  const sin = vista({ proc: { ...PROC, anios: null, anio_presentacion: null, origen_anio: null,
    huecos: ['año de presentación (art. 7.2)'] }, error: '' });
  assert.ok(sin.includes('Falta el año de presentación (art. 7.2)'));
  assert.ok(vista({ proc: null, error: 'Norma del PIDE: falta' }).includes('role="alert"'));
});

test('072:RF-113 con el año deducido, «Planificar» no se da por rechazado y el paso 5 dice qué CAPEX y año usa', async () => {
  const { tipo, gemelo } = await cargar();
  const TIPOS = { norma: { acto: 'N', titulo: '', estado_juridico: 'prepublicada', vigente: false, nota: '' }, estudio: null,
    periodo_corto: 4, ciclo_anios: 4, anio_presentacion_perfil: null, anio_presentacion_rango: { min: 2000, max: 2100 },
    tipos: [] };
  const NADA = { proyecto: false, alimentadores: false, calibrado: false, cargas: false, conProyecto: false, informes: false,
    pide: false, largo: false };
  assert.ok(tipo({ tipo: 'pide', anio: '', tipos: TIPOS, estado: NADA }).includes('«Planificar» se rechaza'));
  const con = tipo({ tipo: 'pide', anio: '', tipos: TIPOS, estado: NADA, anioDeducido: 2030 });
  assert.ok(!con.includes('«Planificar» se rechaza'), 'con el PIDE aprobado registrado no se rechaza');
  assert.ok(con.includes('el siguiente al PIDE aprobado: 2030'));
  const html = gemelo({ capexVigente: 'capex_2026.xlsx', anioDeducido: 2030 });
  assert.ok(html.includes('vacía: capex_2026.xlsx'), 'la casilla del CAPEX dice cuál usa si queda vacía');
  assert.ok(html.includes('vacío: 2030'), 'el año dice cuál usa si queda vacío');
});
