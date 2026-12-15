import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// 086:RF-145, RF-152, RF-154, RF-155, RF-158 a RF-163: lo que el operador hacía por consola, con su botón en la web
// (informe del 2026-12-05, lotes W2, W5, W6 y D5; y «Recalibrar por año», orden del usuario del 05-12).
const FRONT = fileURLToPath(new URL('../', import.meta.url));
const PF = join(FRONT, 'src/features/powerfactory');
const leer = (...p) => readFileSync(join(...p), 'utf8');

async function modulo(ruta) {
  const salida = await build({
    stdin: { contents: `export * from './${ruta}';`, resolveDir: FRONT, loader: 'ts' },
    bundle: true, format: 'cjs', platform: 'node', write: false,
  });
  const require = createRequire(import.meta.url);
  const m = { exports: {} };
  new Function('module', 'exports', 'require', salida.outputFiles[0].text)(m, m.exports, require);
  return m.exports;
}

test('086:RF-145 — el traslado del operador tiene botón, confirmación con la lista, progreso y resultado', async () => {
  const m = await modulo('src/features/powerfactory/operadorWeb');
  assert.equal(m.resumenTraslado({ bancos: [{}, {}], tramos: [{}], sin_trasladar: [] }), '2 bancos y 1 tramo');
  assert.equal(m.resumenTraslado({ bancos: [], tramos: [], sin_trasladar: [{}] }), 'Nada que trasladar; 1 cambio a mano');
  assert.equal(m.resultadoTraslado({ variacion: 'OPERADOR', bancos: { aplicado: ['B1'], ya_estaba: ['B2'] },
    tramos: { no_encontrado: ['T9'] } }), '1 cambio aplicado en «OPERADOR», 1 ya estaban, 1 no están en este proyecto.');
  const ui = leer(PF, 'BotonesOperador.tsx');
  assert.match(ui, /confirm\(`Trasladar a \$\{project\}`/);
  assert.match(ui, /'Trasladando…' : 'Trasladar'/);
  assert.match(ui, /api\.pfTrasladarOperador\(/);
  assert.match(leer(PF, 'DemandaMedida.tsx'), /<TrasladoOperador project=\{project\} \/>/);
});

test('086:RF-152 — las copias de prueba: solo en un espacio de pruebas, con la lista en la confirmación', () => {
  const ui = leer(FRONT, 'src/features/conversion/CopiasDePrueba.tsx');
  assert.match(ui, /api\.copiasDePrueba\(/);
  assert.match(ui, /api\.borrarCopiasDePrueba\(/);
  assert.match(ui, /'Borrar', true\)/, 'la confirmación es de peligro');
  assert.match(leer(FRONT, 'src/features/conversion/Modules.tsx'), /<CopiasDePrueba \/>/);
  assert.match(leer(FRONT, 'src/shared/pasoDeTrabajo.ts'), /pf_borrar_copias: 'sistema'/);
});

test('086:RF-154 — los avisos antes de lanzar informan y no desactivan ningún botón', () => {
  const ui = leer(PF, 'BotonesOperador.tsx');
  const avisos = ui.slice(ui.indexOf('export function AvisosAntesDeLanzar'), ui.indexOf('export function VeredictoOraculo'));
  assert.doesNotMatch(avisos, /disabled/);
  assert.match(leer(PF, 'AjusteCabecera.tsx'), /<AvisosAntesDeLanzar accion=\{recalibracion \? 'recalibrar' : 'calibrar'\}/);
  assert.match(leer(PF, 'DemandaMedida.tsx'), /<AvisosAntesDeLanzar accion="recalibrar"/);
  const cargas = leer(PF, 'CargasTab.tsx');
  assert.match(cargas, /<AvisosAntesDeLanzar accion="cargas"/);
  assert.match(cargas, /<AvisosAntesDeLanzar accion="con_proyecto"/);
});

test('086:RF-155 — el veredicto del oráculo del sistema, una vez aunque lo repitan los alimentadores', async () => {
  const m = await modulo('src/features/powerfactory/operadorWeb');
  const o = { modelo: 'PINN v3', cuadrado: true, evaluaciones: 12, factores: { 'NA205|Z1': 1, 'NA205|Z2': 1, global: 1 },
    apartados: { TM196: 'escala 13,7' }, sin_cuadre: { PA217: { oraculo_kw: 900, medida_kw: 1200 } } };
  const lineas = m.veredictoDelOraculo([{ status: 'OK', oraculo_arranque: o }, { status: 'OK', oraculo_arranque: o },
    { status: 'FUERA_DE_SERVICIO', oraculo_arranque: { modelo: null, motivo: 'x' } }]);
  assert.deepEqual(lineas, ['PINN v3: cuadra (12 evaluaciones).', 'NA205 en sus zonas (Z1, Z2).',
    'Apartó TM196: escala 13,7.', 'PA217 no puede cuadrar: da 900 kW y mide 1200 kW.']);
  assert.deepEqual(m.veredictoDelOraculo([{ status: 'OK', oraculo_arranque: { modelo: null, motivo: 'sin GPU' } }]),
    ['No se ejecutó: sin GPU.']);
  assert.deepEqual(m.veredictoDelOraculo([{ status: 'OK' }]), [], 'un informe viejo no avisa');
  assert.match(leer(PF, 'AjusteCabecera.tsx'), /<VeredictoOraculo informes=\{informes\} \/>/);
});

test('086:RF-156, RF-157, RF-158 — «Más opciones» de la recalibración con los nombres de RecalibrarIn (rama feat/l6-cadena-sistema-web)', async () => {
  const m = await modulo('src/features/powerfactory/operadorWeb');
  assert.deepEqual(m.cuerpoCadena(m.CADENA_VACIA), {}, 'sin tocar nada, la petición de siempre');
  const todo = { ...m.CADENA_VACIA, recalibrarTodo: true, maxima: 'comun', delArchivo: true, trasladarDe: ' P_VIEJO ',
    conProyecto: ['VA202'], cargasNuevas: 'c.xlsx', tipoCambio: '3,5', capex: 'k.xlsx', rehacer: true, integral: true,
    soloConjunto: true };
  assert.deepEqual(m.cuerpoCadena(todo), { recalibrar_todo: true, maxima: 'comun', transformadores_del_archivo: true,
    trasladar_desde: 'P_VIEJO', con_proyecto: ['VA202'], cargas_nuevas: 'c.xlsx', capex: 'k.xlsx', tipo_cambio: 3.5,
    rehacer_obras: true, obra_integral: true, solo_conjunto: true });
  const sinObras = m.cuerpoCadena({ ...todo, conProyecto: [] });
  assert.ok(!('rehacer_obras' in sinObras), 'las obras solo con «Con proyecto»');
  // 004:RF-133: el libro de cargas nuevas va también sin «Con proyecto»: se calibra y queda en su caso, sin obras.
  assert.equal(sinObras.cargas_nuevas, 'c.xlsx');
  assert.equal(m.faltaEnCadena({ ...m.CADENA_VACIA, tipoCambio: '0' }), 'El tipo de cambio es un número mayor que 0.');
  assert.equal(m.marcadasEnCadena(todo), 11);
  const pantalla = leer(PF, 'DemandaMedida.tsx');
  assert.match(pantalla, /a_su_maxima: aSuMaxima, \.\.\.cuerpoCadena\(cadena\)/);
  assert.match(pantalla, /<OpcionesRecalibrar estado=\{cadena\}/);
});

test('091:RF-36, RF-51 — «Resumen ejecutivo al final»: el flujo del sistema y el resumen de las obras en la misma orden', async () => {
  // Pisco (2026-12-12): el resumen por alimentador, con el inicio y el fin de cada obra, solo se pedía por la consola.
  const m = await modulo('src/features/powerfactory/operadorWeb');
  assert.equal(m.CADENA_VACIA.resumen, false);
  assert.deepEqual(m.cuerpoCadena({ ...m.CADENA_VACIA, resumen: true }), { estudios: ['flujo'], informe: true });
  assert.ok(!('informe' in m.cuerpoCadena(m.CADENA_VACIA)), 'sin marcarla, la petición de siempre');
  assert.match(leer(PF, 'BotonesOperador.tsx'), /poner\('resumen', e\.target\.checked\)\} \/> Resumen ejecutivo al final/);
});

test('086:RF-159, RF-160 — la tabla por año: medida, pronosticada, origen y el detalle de fijas y SED', async () => {
  const m = await modulo('src/features/powerfactory/porAnio');
  const a = { maximas_kw: { 2026: 1000, 2027: 1040.4 }, origen: 'tasa_perfil' };
  assert.deepEqual(m.filaMaximas(a, [2026, 2027, 2028]), [1000, 1040.4, null]);
  assert.equal(m.textoOrigen('aceptada'), 'aceptada');
  assert.equal(m.textoOrigen('validada_corto_plazo'), 'validada en el corto plazo');
  assert.equal(m.textoOrigen('tasa_alimentador'), 'tasa del alimentador');
  assert.equal(m.textoOrigen('tasa_perfil'), 'tasa del perfil');
  assert.equal(m.faltaPorAnio(null, m.ELECCION_TODOS), 'Falta la proyección.');
  const ui = leer(PF, 'RecalibrarPorAnio.tsx');
  assert.match(ui, /Generar la proyección/);
  assert.match(ui, /DetalleAlimentador/);
  assert.match(ui, /sed_actualizadas/);
  assert.match(leer(PF, 'DemandaMedida.tsx'), /<RecalibrarPorAnio project=\{project\} \/>/);
});

test('086:RF-161 — años, casos y alimentadores: todos o algunos, con el cuerpo del contrato de la 030', async () => {
  const m = await modulo('src/features/powerfactory/porAnio');
  assert.deepEqual(m.cuerpoPorAnio('w1', 'P', m.ELECCION_TODOS),
    { space: 'w1', project: 'P', anios: 'todos', casos: 'todos', alimentadores: 'todos' });
  assert.deepEqual(m.cuerpoPorAnio('w1', 'P', { anios: [2028, 2027], casos: ['con_proyecto', 'sin_proyecto'],
    alimentadores: ['VA202', 'VA101'] }), { space: 'w1', project: 'P', anios: [2027, 2028],
    casos: ['sin_proyecto', 'con_proyecto'], alimentadores: ['VA101', 'VA202'] });
  assert.deepEqual(m.alternar(null, 2027, [2027, 2028]), [2028], 'desmarcar uno de «todos»');
  assert.equal(m.alternar([2028], 2027, [2027, 2028]), null, 'marcarlos todos vuelve a «todos»');
  const p = { anio_base: 2026, anios: [2027], alimentadores: { VA101: { maximas_kw: {} } } };
  assert.equal(m.faltaPorAnio(p, { ...m.ELECCION_TODOS, casos: [] }), 'Elija al menos un caso.');
  assert.equal(m.faltaPorAnio(p, m.ELECCION_TODOS), '');
  // Las rutas, en un solo sitio: el resto del código no las escribe.
  assert.equal(Object.keys(m.RUTAS_POR_ANIO).length, 4);
  assert.doesNotMatch(leer(PF, 'RecalibrarPorAnio.tsx'), /\/api\/demanda/);
});

test('086:RF-162, RF-163 — progreso, cancelar y el resultado por año y caso', async () => {
  const m = await modulo('src/features/powerfactory/porAnio');
  // El result de «recalibrar_anios» (030): informes por año y caso, con sus alimentadores, problemas y contingencia.
  const r = m.resultadosPorAnio({ anio_base: 2026, resumen: {}, avisos: [], informes: [
    { anio: 2028, rol: 'sin_proyecto', caso: 'Año 02', escenario: 'E02', converge: true, problemas: [], perdidas_kw: 30,
      alimentadores: { VA101: { objetivo_kw: 600, lograda_kw: 599, fijas_kw: 200, escaladas_kw: 399, factor_escaladas: 1.02,
        bloque_kw: 0 }, VA202: { objetivo_kw: 500, lograda_kw: 500.2 } }, contingencia: null, saltado: null },
    { anio: 2027, rol: 'con_proyecto', caso: 'Año 01 CP', escenario: 'E01', converge: false,
      problemas: ['tensión en N12', { texto: 'sobrecarga en L3' }], alimentadores: {},
      contingencia: { motivo: 'N-1', simuladas: 3, no_convergen: ['L1'] } },
    { anio: 2027, rol: 'sin_proyecto', caso: 'Año 01', saltado: 'ya calibrado', alimentadores: {} }] });
  assert.deepEqual(r.map((x) => [x.anio, x.rol]), [[2027, 'sin_proyecto'], [2027, 'con_proyecto'], [2028, 'sin_proyecto']]);
  assert.equal(r[2].objetivo_kw, 1100);
  assert.equal(r[2].lograda_kw, 1099.2);
  assert.equal(r[2].alimentadores.VA202.fijas_kw, null, 'lo que no trae queda en null');
  assert.deepEqual(r[1].problemas, ['tensión en N12', 'sobrecarga en L3']);
  assert.equal(m.textoContingencia(r[1].contingencia), '3 simuladas; 1 no converge: L1; N-1');
  assert.equal(r[0].saltado, 'ya calibrado');
  assert.equal(r[0].objetivo_kw, null);
  assert.deepEqual(m.resultadosPorAnio(null), []);
  assert.equal(m.RUTAS_POR_ANIO.recalibrar, '/api/demanda/recalibrar-anios', 'la ruta confirmada de la 030');
  assert.deepEqual(m.cuerpoPorAnio('w1', 'P', m.ELECCION_TODOS, 'pide'),
    { space: 'w1', project: 'P', estudio: 'pide', anios: 'todos', casos: 'todos', alimentadores: 'todos' });
  const ui = leer(PF, 'RecalibrarPorAnio.tsx');
  assert.match(ui, /'Recalibrando…' : 'Recalibrar'/);
  assert.match(ui, /api\.cancelJob\(/);
  assert.match(ui, /function ResultadoPorAnio/, 'cada fila se despliega con sus alimentadores');
  assert.match(ui, /ESTUDIOS\.map/, 'el selector de estudio');
  assert.match(ui, /proy\?\.norma/, 'la norma del estudio');
});

test('086:RF-164 — la tasa manual en %, guardada en fracción; vacía vuelve al modelo; la del modelo, de su serie', async () => {
  const m = await modulo('src/features/powerfactory/porAnio');
  assert.equal(m.pctAFraccion('3,5'), 0.035);
  assert.equal(m.pctAFraccion(' -2 % '), -0.02);
  assert.equal(m.pctAFraccion(''), null, 'vacía: el modelo');
  assert.ok(Number.isNaN(m.pctAFraccion('tres')));
  assert.equal(m.fraccionAPct(0.035), '3,5');
  assert.equal(m.fraccionAPct(null), '');
  assert.ok(Math.abs(m.tasaDeLaSerie({ 2026: 1000, 2028: 1102.5 }, [2026, 2027, 2028]) - 0.05) < 1e-9);
  assert.equal(m.tasaDeLaSerie({ 2026: 1000 }, [2026, 2027]), null);
  assert.equal(m.RUTAS_POR_ANIO.tasas, '/api/demanda/tasas', 'las rutas de la 031, en el mismo adaptador');
  // La 031 devuelve las guardadas en «tasas» y, en «alimentadores», de dónde sale el corto plazo de cada uno
  // (TasasDemandaRespuesta). Leer «alimentadores» como las guardadas marcaba «manual» a todos los calibrados.
  const real = { project: 'P', periodo: 4, tasa_perfil: 0.02,
    tasas: { alimentadores: { VA202: 0.035 }, clientes: { C1: 0.01 }, autor: 'op', fecha: '2026-12-06T10:00:00' },
    alimentadores: { VA101: { origen: 'perfil', aviso: '', historico_solido: false, motivo: 'm', tasa_manual: null },
      VA202: { origen: 'manual', aviso: '', historico_solido: false, motivo: 'm', tasa_manual: 0.035 } } };
  assert.deepEqual(m.tasasDeLaRespuesta(real), { alimentadores: { VA202: 0.035 }, clientes: { C1: 0.01 } });
  assert.deepEqual(m.tasasDeLaRespuesta(null), m.SIN_TASAS);
  assert.match(leer(PF, 'TasaManual.tsx'), /tasasDeLaRespuesta\(t\)/, 'el campo lee las guardadas, no el origen');
  const campo = leer(PF, 'TasaManual.tsx');
  assert.doesNotMatch(campo, /\/api\/demanda/, 'el campo no escribe rutas');
  assert.match(campo, /sugerir && !manual/, 'solo se resalta como sugerencia sin histórico sólido');
  assert.match(campo, />Modelo<\/button>/, 'un botón vuelve al modelo');
  assert.match(campo, /badge warn">manual/);
  const ui = leer(PF, 'RecalibrarPorAnio.tsx');
  assert.match(ui, /Tasa manual \(%\)/);
  assert.match(ui, /sugerir=\{a\.historico_solido === false\}/);
  assert.match(ui, /\[ws\.id, project, estudio, generados, version\]/, 'al guardar, la tabla se relee');
});

test('086:RF-165 — la tabla cruzada tiene su columna «Tasa (%)» por cliente fijo', () => {
  const pantalla = leer(PF, 'DemandaMedida.tsx');
  assert.match(pantalla, />Tasa \(%\)<\/th>/);
  assert.match(pantalla, /<CampoTasa tipo="clientes" clave=\{c\.codigo\}/);
});

test('086:RF-166 — el modelo con su estado y, antes de «Recalibrar», cuántos con el modelo y cuántos a mano', async () => {
  const m = await modulo('src/features/powerfactory/porAnio');
  assert.equal(m.textoModelo({ nombre: 'TFT', validados: 3, total: 5 }), 'Modelo TFT · validada en 3 de 5');
  assert.equal(m.textoModelo({ nombre: 'TFT', estado: 'aceptada' }), 'Modelo TFT · aceptada');
  assert.equal(m.textoModelo({ nombre: 'TFT' }), 'Modelo TFT · sin validar');
  const t = { alimentadores: { VA202: 0.03 }, clientes: { C1: 0.02 } };
  assert.equal(m.resumenTasas(['VA101', 'VA202'], ['C1', 'C2'], t),
    '1 alimentador con el modelo y 1 con tasa manual; 1 cliente fijo con el modelo y 1 con tasa manual.');
  assert.equal(m.resumenTasas(['VA101'], [], m.SIN_TASAS), '1 alimentador con el modelo.');
  const ui = leer(PF, 'RecalibrarPorAnio.tsx');
  assert.match(ui, /resumenTasas\(elegidos, clientes, tasas\)/);
  assert.doesNotMatch(leer(PF, 'TasaManual.tsx'), /recalibrar/i, 'cambiar una tasa no recalibra');
});
