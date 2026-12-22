import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

// Spec 113 (2026-11-28): el usuario vio el panel que pedía la familia y la ruta de un dataset y dijo «debería ya estar
// listo y deberían ya servir esos botones para escoger y ejecutar desde ahí».
const ruta = (rel) => fileURLToPath(new URL(`../src/${rel}`, import.meta.url));
// Sin depender de los finales de línea: con core.autocrlf el árbol de trabajo trae CRLF aunque el índice guarde LF
// (09-12: 113:RF-167 caía en un worktree recién sacado, y no por el código).
const fuente = (rel) => readFileSync(ruta(rel), 'utf-8').replace(/\r\n/g, '\n');

async function cargar() {
  const entrada = ruta('features/asistente/textosColab.ts');
  assert.ok(existsSync(entrada), 'faltan los textos del panel de Colab (113:RF-29)');
  const salida = await build({ entryPoints: [entrada], bundle: true, write: false, format: 'esm', platform: 'node' });
  return import(`data:text/javascript;base64,${Buffer.from(salida.outputFiles[0].contents).toString('base64')}`);
}

test('113:RF-24: una fila por familia del servidor, sin ningún campo de ruta que escribir', () => {
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  assert.doesNotMatch(panel, /<input/, 'el operador no escribe rutas ni familias');
  assert.doesNotMatch(panel, /Carpeta del dataset/);
  assert.match(panel, /panel\.filas\.map\(/);
  assert.match(panel, /api\.colabPanel\(ws\.id\)/);
  assert.doesNotMatch(panel, /RF-\d+</, 'sin citar requisitos en lo que ve el operador');
});

test('113:RF-26: MADRL elige su proyecto en un desplegable con los proyectos con red', () => {
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  assert.match(panel, /fila\.proyectos\.map\(\(p\) => <option key=\{p\} value=\{p\}>/);
});

test('113:RF-29, RF-32, RF-129, RF-165: cada fila con su botón «Entrenar en Colab», que gasta la confirmación de la previa en un trabajo; «Solo abrir el cuaderno» y «Traer los candidatos»', async () => {
  const { BOTON_PREPARAR, BOTON_ABRIR, BOTON_TRAER, BOTON_PREVIA } = await cargar();
  assert.equal(BOTON_PREPARAR, 'Entrenar en Colab');
  assert.equal(BOTON_ABRIR, 'Solo abrir el cuaderno', 'no se confunde con el botón principal «Abrir en Colab»');
  assert.equal(BOTON_TRAER, 'Traer los candidatos');
  assert.equal(BOTON_PREVIA, 'Qué sale');
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  assert.match(panel, /startJob\(\(\) => api\.colabPrepararFila\(ws\.id, p\.familia, p\.proyecto, previa\.confirmacion as string,/);
  assert.match(panel, /href=\{panel\.cuaderno\.url\} target="_blank"/);
  assert.match(panel, /api\.colabTraer/);
  const cliente = fuente('api/client.ts');
  assert.match(cliente, /\$\{ws\(id\)\}\/entrenamiento\/colab\/preparar`, json\('POST', \{ familia, proyecto, otros, confirmacion \}\)/);
});

test('113:RF-28: sin dataset, o con otro trabajo del asistente en curso, el botón no se pulsa', async () => {
  const { puedePreparar } = await cargar();
  assert.equal(puedePreparar({ listo: false, proyectos: null }, '', false), false);
  assert.equal(puedePreparar({ listo: true, proyectos: null }, '', true), false);
  assert.equal(puedePreparar({ listo: true, proyectos: null }, '', false), true);
  assert.equal(puedePreparar({ listo: true, proyectos: ['P1'] }, 'P2', false), false);
  assert.equal(puedePreparar({ listo: true, proyectos: ['P1'] }, 'P1', false), true);
});

test('113:RF-30, RF-31: la previa y el resultado, en una línea y en español', async () => {
  const { textoPrevia, textoPaquete, tituloTrabajo } = await cargar();
  assert.equal(textoPrevia({ sale: 'Curvas de cabecera', no_sale: 'Libros', en_github: true, cambios_sin_commit: 0 }),
    'Sale: Curvas de cabecera. No sale: Libros.');
  assert.equal(textoPrevia({ sale: 'A', no_sale: 'B', en_github: false, cambios_sin_commit: 1 }),
    'Sale: A. No sale: B. La revisión no está en GitHub: súbela antes. 1 cambio sin commit: Colab no los verá.');
  assert.equal(textoPaquete({ paquete: 'madrl_obras_aaaa_bbbb', ficheros: 1, anonimizacion: 'con seudónimos' }),
    'Paquete madrl_obras_aaaa_bbbb en Drive, 1 fichero; con seudónimos.');
  assert.equal(textoPaquete({ paquete: 'p', ficheros: 2, anonimizacion: 'x', avisos: ['Súbela.'] }),
    'Paquete p en Drive, 2 ficheros; x. Súbela.');
  assert.equal(tituloTrabajo('Pronóstico de demanda'), 'Colab · Pronóstico de demanda');
});

test('113:RF-58, RF-62, RF-63: el panel no nombra ninguna familia: MASAC y la PINN salen solas de las filas del servidor', () => {
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  const textos = fuente('features/asistente/textosColab.ts');
  for (const familia of ['madrl_obras', 'masac_obras', 'pinn_gemelo', 'interprete_ordenes', 'pronostico_demanda']) {
    assert.doesNotMatch(panel + textos, new RegExp(familia), `sin la familia ${familia} escrita en la web`);
  }
  // El desplegable de proyecto lo decide la fila (MADRL y MASAC lo traen; la PINN no).
  assert.match(panel, /fila\.proyectos !== null && fila\.proyectos\.length > 0/);
  assert.match(panel, /const elegido = fila\.proyectos === null \? null : proyecto;/);
});

// Usuario, 2026-12-08: «desde la web debería lanzar directo a Colab… un solo botón entrenar en Colab, todo debe estar
// actualizado el Colab con los dataset completo».
test('113:RF-129: un solo clic sube el paquete y abre Colab: la pestaña se abre en el clic y va al cuaderno al terminar', async () => {
  const { destinoColab } = await cargar();
  assert.deepEqual(destinoColab([]), { listo: false, url: null });
  assert.deepEqual(destinoColab([{ status: 'running' }]), { listo: false, url: null });
  assert.deepEqual(destinoColab([{ status: 'done', result: { colab: 'https://colab/x' } }, { status: 'queued' }]),
    { listo: false, url: null }, 'espera a todos los paquetes lanzados');
  assert.deepEqual(destinoColab([{ status: 'failed' }, { status: 'done', result: { colab: 'https://colab/x' } }]),
    { listo: true, url: 'https://colab/x' });
  assert.deepEqual(destinoColab([{ status: 'failed' }]), { listo: true, url: null }, 'ninguno llegó: se cierra');
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  assert.match(panel, /window\.open\('', '_blank'\)/, 'la pestaña se abre en el clic, si no el navegador la bloquea');
  assert.match(panel, /ventana\.location\.href = final\.url/);
  assert.doesNotMatch(panel, /Preparar y subir a Drive/);
});

// 21-12: el clic lanzó las ocho familias juntas; la web admite un trabajo por carril (002:RF-41), siete volvieron con 409
// y la pestaña de Colab se quedó en blanco.
test('113:RF-179: las familias se lanzan una tras otra: la siguiente espera a que acabe la anterior', async () => {
  const { turnoColab } = await cargar();
  assert.equal(turnoColab([], 8), 'lanzar');
  assert.equal(turnoColab([{ status: 'running' }], 7), 'esperar');
  assert.equal(turnoColab([undefined], 7), 'esperar', 'el recién lanzado que no llegó a la lista cuenta como en curso');
  assert.equal(turnoColab([{ status: 'done' }, { status: 'failed' }], 6), 'lanzar', 'una que falla no frena a las demás');
  assert.equal(turnoColab([{ status: 'done' }], 0), 'fin');
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  assert.match(panel, /pendientes\.shift\(\)/, 'una familia por turno');
  assert.doesNotMatch(panel, /for \(const p of planes\)/, 'nada de lanzarlas todas en el mismo clic');
});

test('113:RF-180, RF-181: no repite un paquete ya subido y la cola sobrevive a una recarga', async () => {
  const { yaSubido } = await cargar();
  const ahora = 1_000_000;
  const j = (status, horas, title = 'Colab · Pronóstico de demanda') => ({ kind: 'colab_preparar', title, status, finished_at: ahora - horas * 3600 });
  assert.equal(yaSubido([j('done', 1)], 'Pronóstico de demanda', ahora), true);
  assert.equal(yaSubido([j('failed', 1)], 'Pronóstico de demanda', ahora), false, 'un fallo no cuenta');
  assert.equal(yaSubido([j('done', 13)], 'Pronóstico de demanda', ahora), false, 'de hace más de 12 h, se vuelve a subir');
  assert.equal(yaSubido([j('done', 1, 'Colab · Otra')], 'Pronóstico de demanda', ahora), false);
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  assert.match(panel, /sessionStorage\.setItem\(claveCola/, 'la cola se guarda en la sesión');
  assert.match(panel, /sessionStorage\.getItem\(claveCola\)/, 'y se retoma al volver');
  assert.match(panel, /void lanzar\(listas, true\)/, 'el botón principal salta lo ya subido');
});

test('113:RF-130, RF-166: «Abrir en Colab» sube cada familia lista y recomendada con su dataset completo, y en las de la red todos sus proyectos', async () => {
  const { BOTON_COLAB, planTodo } = await cargar();
  assert.equal(BOTON_COLAB, 'Abrir en Colab');
  assert.deepEqual(planTodo([
    { familia: 'a', listo: true, proyectos: null, recomendada: true },
    { familia: 'b', listo: false, proyectos: null, recomendada: true },
    { familia: 'c', listo: true, proyectos: ['P1', 'P2', 'P3', 'S1', 'S2'], sistemas: ['S2', 'S1'], recomendada: true },
    { familia: 'd', listo: true, proyectos: [], recomendada: true },
    { familia: 'e', listo: true, proyectos: ['P1', 'P2'], sistemas: [], recomendada: true },
  ]), [
    { familia: 'a', proyecto: null, otros: [] },
    { familia: 'c', proyecto: 'S2', otros: ['S1'] },
    { familia: 'e', proyecto: 'P2', otros: [] },
  ], 'las redes de sistema que elige el servidor; sin ninguna, el proyecto más reciente solo');
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  assert.match(panel, /onClick=\{\(\) => void lanzar\(listas, true\)\}>\{BOTON_COLAB\}/);
});

// Usuario, 2026-12-09, viendo el panel con una fila por familia, «Qué sale» y su botón, y abajo «Abrir Colab» y «Traer
// los candidatos»: «cuál es el orden de ejecución; todo esto debería estar en el cuaderno y en la web solo debería estar
// el botón Open in Colab».
test('113:RF-165: un único botón principal; lo de cada familia, sin quitarse, en «Detalle por familia»', async () => {
  const { DETALLE } = await cargar();
  assert.equal(DETALLE, 'Detalle por familia');
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  assert.equal((panel.match(/btn-primary/g) || []).length, 1, 'un solo botón principal');
  assert.match(panel, /className="btn btn-primary"[^>]*\n?[^>]*onClick=\{\(\) => void lanzar\(listas, true\)\}>\{BOTON_COLAB\}/);
  const detalle = panel.indexOf('<summary className="small">{DETALLE}</summary>');
  assert.ok(detalle > panel.indexOf('{BOTON_COLAB}'), 'el detalle va plegado, después del botón');
  // Nada se quita de la web: las filas, «Qué sale», preparar una familia, «Solo abrir el cuaderno», «Traer los
  // candidatos», el dataset regulatorio, las opciones y las recomendaciones siguen, dentro del detalle.
  for (const pieza of ['panel.filas.map((f) => <FilaColab', '{BOTON_ABRIR}', '{BOTON_TRAER}',
    'Construir el dataset regulatorio', 'panel.opciones.map(', 'panel.recomendaciones', 'panel.reentrenar.map(']) {
    const i = panel.indexOf(pieza);
    assert.ok(i > detalle, `«${pieza}» no está dentro de «Detalle por familia»`);
  }
  assert.match(panel, /\{BOTON_PREVIA\}/);
  assert.match(panel, /\{BOTON_PREPARAR\}/);
});

test('113:RF-168: el resumen dice qué sube y, de cada familia no lista, por qué', async () => {
  const { resumenColab } = await cargar();
  const r = resumenColab([
    { titulo: 'Pronóstico de demanda', listo: true, falta: null, proyectos: null, recomendada: true },
    { titulo: 'Oráculo PINN', listo: false, falta: 'El gemelo aún no tiene episodios.', proyectos: null },
    { titulo: 'MADRL', listo: true, falta: null, proyectos: [], recomendada: true },
    { titulo: 'MASAC', listo: true, falta: null, proyectos: ['S1'], recomendada: true },
  ]);
  assert.equal(r.sube, 'Sube: Pronóstico de demanda, MASAC.');
  assert.deepEqual(r.noListas, ['Oráculo PINN: El gemelo aún no tiene episodios.', 'MADRL: sin proyecto con red.']);
  assert.equal(resumenColab([{ titulo: 'A', listo: false, falta: 'x', proyectos: null }]).sube,
    'Ninguna familia recomendada: abre el cuaderno con lo que ya está en Drive.');
});

// Usuario, 2026-12-09: el botón principal subía todas las familias listas; «debo entrenar todo de una vez, nada por
// partes»: un clic sube juntas todas las que recomienda el criterio de reentreno, y las no recomendadas no se suben.
test('113:RF-173, RF-175: «Abrir en Colab» sube juntas todas las listas que recomienda el criterio; de las demás dice por qué', async () => {
  const { planTodo, resumenColab } = await cargar();
  const filas = [
    { familia: 'a', titulo: 'A', listo: true, proyectos: null, recomendada: true, por_que: '60 órdenes nuevas.' },
    { familia: 'b', titulo: 'B', listo: true, proyectos: null, recomendada: false,
      por_que: '3 órdenes nuevas: faltan para el mínimo de 50.' },
    { familia: 'c', titulo: 'C', listo: true, proyectos: null },
    { familia: 'd', titulo: 'D', listo: false, proyectos: null, recomendada: true, falta: 'Sin datos.' },
    { familia: 'e', titulo: 'E', listo: true, proyectos: ['S1'], sistemas: ['S1'], recomendada: true },
  ];
  assert.deepEqual(planTodo(filas).map((p) => p.familia), ['a', 'e'], 'todas las recomendadas listas, ninguna otra');
  const r = resumenColab(filas);
  assert.equal(r.sube, 'Sube: A, E.');
  assert.deepEqual(r.sinRecomendar, ['B: 3 órdenes nuevas: faltan para el mínimo de 50.',
    'C: el criterio de reentreno no la recomienda.']);
  assert.deepEqual(r.noListas, ['D: Sin datos.']);
  assert.deepEqual(planTodo(filas.map((f) => ({ ...f, recomendada: false }))), [], 'nada recomendado: no sube nada');
});

test('113:RF-174: un solo clic lanza todos los paquetes recomendados y espera a todos antes de abrir el cuaderno', () => {
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  assert.match(panel, /const listas = panel \? planTodo\(panel\.filas\) : \[\];/);
  assert.match(panel, /onClick=\{\(\) => void lanzar\(listas, true\)\}>\{BOTON_COLAB\}/);
  assert.match(panel, /pendientes: \[\.\.\.nuevos\]/, 'cada familia recomendada, desde el mismo clic (una tras otra, RF-179)');
  assert.match(panel, /espera\.current = null;\r?\n\s+guardarCola\(\);\r?\n\s+llevar\(e\.ventana/, 'el cuaderno se abre cuando terminan todas');
});
test('113:RF-167: si ningún paquete llega a Drive, el clic abre igual el cuaderno de la revisión del programa', async () => {
  const { destinoFinal } = await cargar();
  assert.equal(destinoFinal({ url: 'https://colab/paquete' }, 'https://colab/programa').url, 'https://colab/paquete');
  const sin = destinoFinal({ url: null }, 'https://colab/programa');
  assert.equal(sin.url, 'https://colab/programa');
  assert.match(sin.aviso, /Ningún paquete nuevo/);
  assert.equal(destinoFinal({ url: null }, null).url, null);
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  assert.match(panel, /e\.ids\.length === 0 \? \{ url: null \}/, 'sin trabajos, va al cuaderno');
});
