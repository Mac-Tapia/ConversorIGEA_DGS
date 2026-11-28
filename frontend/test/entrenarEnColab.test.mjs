import assert from 'node:assert/strict';
import test from 'node:test';
import { build } from 'esbuild';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

// Spec 113 (2026-11-28): el usuario vio el panel que pedía la familia y la ruta de un dataset y dijo «debería ya estar
// listo y deberían ya servir esos botones para escoger y ejecutar desde ahí».
const ruta = (rel) => fileURLToPath(new URL(`../src/${rel}`, import.meta.url));
const fuente = (rel) => readFileSync(ruta(rel), 'utf-8');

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

test('113:RF-29, RF-32: cada fila con su botón, que gasta la confirmación de la previa en un trabajo; «Abrir Colab» y «Traer los candidatos»', async () => {
  const { BOTON_PREPARAR, BOTON_ABRIR, BOTON_TRAER, BOTON_PREVIA } = await cargar();
  assert.equal(BOTON_PREPARAR, 'Preparar y subir a Drive');
  assert.equal(BOTON_ABRIR, 'Abrir Colab');
  assert.equal(BOTON_TRAER, 'Traer los candidatos');
  assert.equal(BOTON_PREVIA, 'Qué sale');
  const panel = fuente('features/asistente/EntrenarEnColab.tsx');
  assert.match(panel, /startJob\(\(\) => api\.colabPrepararFila\(ws\.id, familia, proyecto, p\.confirmacion\)\)/);
  assert.match(panel, /href=\{panel\.cuaderno\.url\} target="_blank"/);
  assert.match(panel, /api\.colabTraer/);
  const cliente = fuente('api/client.ts');
  assert.match(cliente, /\$\{ws\(id\)\}\/entrenamiento\/colab\/preparar`, json\('POST', \{ familia, proyecto, confirmacion \}\)/);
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
