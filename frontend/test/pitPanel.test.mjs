import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

// Spec 107 T13 (P10d): la pestaña «Estudio PIT». Sin navegador: el panel pintado con su contexto, la matriz de cobertura
// de las rutas del PIT (cada ruta con su llamada, su control en la pantalla y su prueba del servidor) y los años.
const RAIZ = fileURLToPath(new URL('../', import.meta.url));
const SRC = join(RAIZ, 'src');
const PANEL = join(SRC, 'features', 'pit', 'EstudioPit.tsx');
const API = join(SRC, 'api', 'pit.ts');

/** 107 T13: la matriz de cobertura. Ruta → función de api/pit.ts → lo que la pide en la pantalla → prueba del servidor. */
const MATRIZ = {
  '/api/pit/areas': { llamada: 'areas', pantalla: 'Área de demanda', prueba: 'test_rutas_propias_capacidades_y_areas' },
  '/api/pit/capacidades': { llamada: 'capacidades', pantalla: 'Motor', prueba: 'test_rutas_propias_capacidades_y_areas' },
  '/api/pit/entradas': { llamada: 'entradas', pantalla: 'Libro de la red',
    prueba: 'test_107_t13_entradas_admite_los_cuatro_formatos_de_excel' },
  '/api/pit/diagnostico': { llamada: 'diagnostico', pantalla: 'Diagnosticar', prueba: 'test_diagnostico_en_cola_con_progreso' },
  '/api/pit/expediente': { llamada: 'expediente', pantalla: 'Armar el expediente',
    prueba: 'test_expediente_en_cola_de_punta_a_punta' },
  '/api/pit/observaciones': { llamada: 'observaciones', pantalla: 'Registrar observaciones',
    prueba: 'test_fuera_del_espacio_y_observaciones' },
  '/api/pit/procedimiento': { llamada: 'procedimiento', pantalla: 'Procedimiento de la norma',
    prueba: 'test_107_rf58_el_procedimiento_de_la_norma_por_su_ruta' },
  // 107:RF-19: la red del área desde su proyecto de DIgSILENT, como libro de la red de la empresa.
  '/api/pit/red/digsilent': { llamada: 'redDePf', pantalla: 'Tomar la red de DIgSILENT',
    prueba: 'test_107_rf19_rf25_la_red_del_area_desde_digsilent_queda_como_libro_de_la_empresa' },
  // 107:RF-161 a RF-189: el .pfd del PIT (sus pruebas del servidor, en tests/test_pit_pfd_web.py).
  '/api/pit/pfd': { llamada: 'pfdCargar', pantalla: 'Registrar el .pfd',
    prueba: 'test_107_rf161_la_web_sube_el_pfd_y_guarda_su_huella' },
  '/api/pit/pfd/releer': { llamada: 'pfdReleer', pantalla: 'Releer la carpeta',
    prueba: 'test_107_rf173_rf174_los_ya_cargados_se_eligen_sin_reimportar' },
  '/api/pit/pfd/elegir': { llamada: 'pfdElegir', pantalla: 'El .pfd del PIT',
    prueba: 'test_107_rf173_rf174_los_ya_cargados_se_eligen_sin_reimportar' },
  '/api/pit/pfd/analizar': { llamada: 'pfdAnalizar', pantalla: 'Analizar con el F-100',
    prueba: 'test_107_rf183_analizar_y_construir_en_cola_con_sus_descargas' },
  '/api/pit/pfd/construir': { llamada: 'pfdConstruir', pantalla: 'Construir y comparar',
    prueba: 'test_107_rf183_analizar_y_construir_en_cola_con_sus_descargas' },
};

let modulo;
async function cargar() {
  if (modulo) return modulo;
  assert.ok(existsSync(PANEL), 'falta src/features/pit/EstudioPit.tsx (107 T13)');
  assert.ok(existsSync(API), 'falta src/api/pit.ts (107 T13)');
  const salida = await build({
    stdin: {
      contents: `
        import { createElement } from 'react';
        import { renderToStaticMarkup } from 'react-dom/server';
        import { Ctx } from './src/shared/context';
        import { EstudioPit, MotivoSinAreas, PasosDeLaNorma } from './src/features/pit/EstudioPit';
        export { leerAnios, pit, LIBROS_RED } from './src/api/pit';
        export const pintarPasos = (proc) => renderToStaticMarkup(createElement(PasosDeLaNorma, { proc }));
        export const pintarAreas = (datos) => renderToStaticMarkup(createElement(MotivoSinAreas, { datos }));
        export * from './src/shared/pasoDeTrabajo';
        export const pintar = (jobs = {}, active = {}) => renderToStaticMarkup(createElement(Ctx.Provider, { value: {
          ws: { id: 'W', loaded: false, missing_inputs: [], no_disponibles: [], avisos_datos: [], options: {}, inputs: {} },
          health: { copia_datos: { vencida: false }, capabilities: {}, edicion: { producto: true, beta: [] } },
          feeders: [], outputs: [], selected: [], setSelected: () => {}, active, pf: null, jobs,
          run: async () => undefined, setWs: () => {}, startJob: async () => undefined,
          refresh: async () => undefined, refreshHealth: () => {},
        } }, createElement(EstudioPit)));`,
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

const expediente = {
  id: 'j2', kind: 'pit_expediente', status: 'done', workspace_id: 'W', lane: 'planeamiento', title: 'Expediente PIT',
  result: { tipo: 'DE DIAGNÓSTICO, no presentable a Osinergmin', estado: 'incompleto',
    carpeta_relativa: 'expedientes_pit/AD-X/2025-2029',
    salidas_relativas: { resumen: 'expedientes_pit/AD-X/2025-2029/resumen.json' },
    pendientes: [{ causa: 'sin alternativas: no hay comparación ni programa' }],
    libro_f000: { motivo: 'sin CSG_FUENTES_NORMATIVAS' } },
};

test('107 T13 la matriz de cobertura: cada ruta del PIT del contrato tiene su llamada, su control y su prueba', async () => {
  const esquema = readFileSync(join(SRC, 'api', 'esquema.ts'), 'utf-8');
  // Las del F-100 del periodo nuevo tienen su propia matriz en pitF100.test.mjs (su llamada vive en api/pitF100.ts).
  const rutas = [...esquema.matchAll(/^ {2}"(\/api\/pit\/(?!f100\/)[^"]+)": \{/gm)].map((m) => m[1]).sort();
  assert.deepEqual(rutas, Object.keys(MATRIZ).sort(), 'una ruta del PIT sin fila en la matriz, o una fila que sobra');
  const { pit, pintar } = await cargar();
  const api = readFileSync(API, 'utf-8');
  const html = pintar({ j2: expediente });
  // 065:RF-9: test_frontend_rutas prueba una copia del frontend sola; allí no están las pruebas del servidor.
  const pruebas = ['test_pit_web.py', 'test_pit_pfd_web.py'].map((f) => join(RAIZ, '..', 'tests', f));
  const servidor = pruebas.every((f) => existsSync(f)) ? pruebas.map((f) => readFileSync(f, 'utf-8')).join('\n') : null;
  for (const [ruta, fila] of Object.entries(MATRIZ)) {
    assert.equal(typeof pit[fila.llamada], 'function', `${ruta}: falta pit.${fila.llamada}`);
    assert.ok(api.includes(`'${ruta}'`), `${ruta}: api/pit.ts no la llama`);
    assert.ok(html.includes(fila.pantalla), `${ruta}: la pantalla no tiene «${fila.pantalla}»`);
    if (servidor) assert.ok(servidor.includes(`def ${fila.prueba}(`), `${ruta}: falta su prueba ${fila.prueba}`);
  }
});

test('107 T13 el libro de la red en los cuatro formatos, y los botones apagados hasta tener lo que piden', async () => {
  const { pintar, LIBROS_RED } = await cargar();
  assert.equal(LIBROS_RED, '.xlsx,.xlsm,.xls,.xlsb');
  const html = pintar();
  assert.ok(html.includes('accept=".xlsx,.xlsm,.xls,.xlsb"'), html);
  assert.match(html, /<button[^>]*disabled=""[^>]*>Diagnosticar<\/button>/);
  assert.match(html, /<button[^>]*disabled=""[^>]*>Armar el expediente<\/button>/);
  assert.ok(!html.includes('Registrar observaciones'), 'sin expediente no se registran observaciones');
  const ocupado = pintar({}, { planeamiento: { id: 'otro' } });
  assert.ok(ocupado.includes('Hay otro trabajo del motor en curso.'));
});

test('107 T13 el expediente terminado: su tipo, sus salidas para guardar, sus pendientes y sus observaciones', async () => {
  const { pintar } = await cargar();
  const html = pintar({ j2: expediente });
  assert.ok(html.includes('DE DIAGNÓSTICO, no presentable a Osinergmin'));
  assert.ok(html.includes('resumen.json'), 'la salida se ofrece para guardar');
  assert.ok(html.includes('Pendientes (1)') && html.includes('sin alternativas: no hay comparación ni programa'));
  assert.ok(html.includes('F-000: sin CSG_FUENTES_NORMATIVAS'));
  assert.ok(html.includes('Registrar observaciones'));
});

test('107 T13 sus trabajos avisan en su pestaña', async () => {
  const { PASOS, pasoDeTrabajo } = await cargar();
  assert.equal(PASOS.pit.pestana, 'pit');
  assert.equal(pasoDeTrabajo('pit_diagnostico'), 'pit');
  assert.equal(pasoDeTrabajo('pit_expediente'), 'pit');
  const app = readFileSync(join(SRC, 'app', 'App.tsx'), 'utf-8');
  assert.match(app, /\{ id: 'pit', label: 'Estudio PIT', el: <EstudioPit \/>, entradas: false \}/);
});

test('107 T13 los años: sueltos, por tramos y sin repetir; lo que no es un año no pasa', async () => {
  const { leerAnios } = await cargar();
  assert.deepEqual(leerAnios('2027-2029, 2026 2027'), [2026, 2027, 2028, 2029]);
  assert.equal(leerAnios(''), null);
  assert.equal(leerAnios('2029-2027'), null);
  assert.equal(leerAnios('dos mil'), null);
});

test('107:RF-19 las entradas del PIT salen de las fuentes de la empresa, y lo subido queda en ella', async () => {
  const { pintar } = await cargar();
  const html = pintar();
  for (const e of ['Libro de la red', 'Proyección de la demanda', 'Alternativas (opcional)']) assert.ok(html.includes(e), e);
  const panel = readFileSync(PANEL, 'utf-8');
  for (const c of ['red_area', 'proyeccion', 'alternativas', 'red_partida', 'f200']) assert.ok(panel.includes(`<ElegirFuente clase="${c}"`), c);
  // Con los ids de sus fuentes, nunca con rutas de una subida suelta; lo subido se registra antes en la empresa.
  assert.ok(panel.includes('fuente_red_area') && panel.includes('fuente_proyeccion') && panel.includes('fuente_alternativas'));
  assert.ok(panel.includes('fuentes.subir(ws.id, clase, e)') && !panel.includes('pit.entradas('));
  assert.ok(panel.includes('Red del espacio:') && panel.includes('no es la empresa del perfil'));
});

test('107:RF-53, RF-55, RF-56 el área dice por qué falta, el periodo y los años son de la norma y el F-100 es la demanda',
  async () => {
    const { pintar, pintarAreas } = await cargar();
    const html = pintar();
    const panel = readFileSync(PANEL, 'utf-8');
    // El periodo es una lista de la norma, no un texto libre; los años, los de la programación del periodo.
    assert.match(html, /<span>Periodo del plan<\/span><select/);
    assert.ok(!panel.includes('placeholder="2025-2029"') && !panel.includes('placeholder="2027-2031"'));
    assert.ok(panel.includes('proc?.anios.programacion'));
    assert.ok(panel.includes('<ElegirFuente clase="pit"') && html.includes('Libro de demanda F-100'));
    assert.ok(panel.includes('fuente_f100'));
    const sin = pintarAreas({ areas: [], motivo: 'pit.areas: el perfil no declara ningún área de demanda',
      como_declarar: 'declare el área en el perfil de la empresa (config/perfil_empresa.json)',
      rechazadas: [{ codigo: 'ZONA-X', titulares: [], set: [], motivo: "'ZONA-X' no es un Área de Demanda del catálogo" }] });
    assert.ok(sin.includes('Sin área de demanda') && sin.includes('el perfil no declara ningún área'), sin);
    assert.ok(sin.includes('Cómo declararla') && sin.includes('perfil_empresa.json'), sin);
    assert.ok(sin.includes('Áreas del perfil fuera del catálogo (1)'), sin);
  });

test('107:RF-58 los pasos de la norma en su orden, con su numeral, su estado y lo que falta', async () => {
  const { pintarPasos } = await cargar();
  const html = pintarPasos({
    norma: { acto: 'RCD 217-2013-OS/CD', version: '', origen: '' }, periodos: [], periodo: '2029-2033', area: '8',
    anios: {}, areas: { areas: [] }, huecos: ['pit.norma_tarifas.5.9.9'],
    pasos: [
      { id: 'demanda', nombre: 'Proyección de la demanda', numeral: '5.9.1 y 5.9.2', estado: 'hecho', detalle: 'F-100' },
      { id: 'red', nombre: 'Sistema eléctrico en operación', numeral: '5.9.1', estado: 'falta', falta: 'el libro de la red' },
    ],
    formatos: [{ codigo: 'F-101', grupo: 'F-101 a F-124', titulo: 'FACTOR DE CARGA', transcrito: true }],
  });
  assert.ok(html.indexOf('Proyección de la demanda') < html.indexOf('Sistema eléctrico en operación'), html);
  assert.ok(html.includes('num. 5.9.1 y 5.9.2') && html.includes('Hecho') && html.includes('Falta'), html);
  assert.ok(html.includes('falta: el libro de la red') && html.includes('Huecos de la norma: pit.norma_tarifas.5.9.9'));
  assert.ok(html.includes('Formatos exigidos (1)') && html.includes('FACTOR DE CARGA'), html);
});

test('086:RF-184 el diagnóstico y el expediente fallidos o cancelados se enseñan con su motivo, no el anterior bueno',
  async () => {
    const { pintar } = await cargar();
    const bueno = { id: 'd1', kind: 'pit_diagnostico', status: 'done', workspace_id: 'W', lane: 'planeamiento',
      title: 'Diagnóstico PIT', result: { completo: true, motor: 'abierto', salida_relativa: 'pit/diag_viejo.json' } };
    const fallido = { ...bueno, id: 'd2', status: 'failed', result: null,
      error: 'el libro de la red no tiene las columnas del perfil: barra, tension_kv' };
    const html = pintar({ d1: bueno, d2: fallido });
    assert.ok(html.includes('Diagnóstico fallido: el libro de la red no tiene las columnas del perfil'), html);
    assert.ok(!html.includes('diag_viejo.json'), 'el diagnóstico anterior no pasa por el de ahora');
    const cancelado = pintar({ d1: bueno, e1: { ...expediente, id: 'e1', status: 'cancelled', result: null } });
    assert.ok(cancelado.includes('Expediente cancelado: no está completo'), cancelado);
    // Un cancelado con lo que alcanzó a hacer lo enseña, y avisa de que no está completo.
    const conParte = pintar({ e2: { ...expediente, id: 'e2', status: 'cancelled' } });
    assert.ok(conParte.includes('Expediente cancelado: no está completo') && conParte.includes('resumen.json'), conParte);
  });
