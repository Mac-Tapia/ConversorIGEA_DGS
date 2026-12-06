/**
 * F13 Cargas nuevas de punta a punta (L7; 004:RF-1, 004:RF-122, 008:RF-18, 002:RF-46): en un navegador real y con
 * DIgSILENT simulado, el operador elige el proyecto y el alimentador, verifica la convergencia (3.0), descarga la plantilla
 * del libro de cargas nuevas, la rellena con una carga y una demanda, revisa la integración, simula, aplica y descarga el
 * informe completo; el lote aplicado queda en «Lotes aplicados» para deshacerlo. Con LENTO, una simulación se cancela
 * desde la barra de trabajos y el resultado lo dice; con FALLA, el error de DIgSILENT llega explicado en su paso. Con
 * CARGAS_DESPACIO, deshacer un lote aplicado se cancela por el fichero de su guion y se puede volver a pedir (086:RF-184).
 * Libros escritos aquí desde la plantilla de la propia web, con nombres inventados. axe en cada estado.
 *
 * Reanudar: un lote de cargas no se reanuda (/api/jobs/{id}/reanudar no lo acepta); se vuelve a simular o a aplicar, y
 * lo aplicado se deshace por lote (007:RF-38).
 */
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { captura, revisarAxe, sinRedNiErrores } from './comun.mjs';
import { test, expect, canceladoPorFichero, guionConectado, marcaRegistro, cerrarResumen, contar, elegirProyecto, esperarTrabajo, ORIGEN, paso,
  sinErroresHttpEsperados, trabajoEnCurso, vincular } from './pf_simulado.mjs';

const FLUJO = 'F13_cargas';

/** La plantilla CSV de la web, rellenada con ``filas`` (objetos por columna): lo que haría el operador en su hoja. */
async function libroDesdePlantilla(page, wid, tipo, filas, ruta) {
  const r = await page.request.get(`${ORIGEN}/api/workspaces/${wid}/cargas/plantilla/${tipo}?format=csv`);
  expect(r.status(), `plantilla ${tipo}`).toBe(200);
  const texto = (await r.text()).replace(/^﻿/, '');
  const cabecera = texto.split(/\r?\n/)[0];
  const sep = cabecera.includes(';') ? ';' : ',';
  const columnas = cabecera.split(sep);
  const lineas = filas.map((f) => columnas.map((c) => (f[c] ?? '')).join(sep));
  writeFileSync(ruta, [cabecera, ...lineas].join('\n') + '\n', 'utf8');
  return ruta;
}

/** Hasta 3.3 con los dos libros y el plan revisado, en el modal «Plan para …». */
async function revisar(page, wid, project, testInfo) {
  const tres = paso(page, '3 · Integración de nuevas');
  mkdirSync(testInfo.outputDir, { recursive: true });
  const nuevas = await libroDesdePlantilla(page, wid, 'nuevas', [
    { SED: 'N1', alimentador: 'A1', barra: 'A1_B1', Kw: '10', kVA_instalado: '50' }], join(testInfo.outputDir, 'nuevas.csv'));
  const demandas = await libroDesdePlantilla(page, wid, 'demandas', [{ SED: 'S1', Kw: '100', Kvar: '20' }],
    join(testInfo.outputDir, 'demandas.csv'));
  // Con los libros ya cargados en el paso (una revisión anterior), sus casillas enseñan el fichero y no se vuelven a subir.
  if (!(await tres.getByText('nuevas.csv').count())) {
    const casilla = (texto) => tres.locator('.row').filter({ hasText: texto }).locator('input[type="file"]');
    await casilla('Libro de demandas').setInputFiles(demandas);
    await casilla('Libro de cargas nuevas').setInputFiles(nuevas);
  }
  await expect(tres.getByText('nuevas.csv')).toBeVisible();
  await tres.getByRole('button', { name: 'Revisar la integración (A1)' }).click();
  const modal = page.getByRole('dialog').filter({ hasText: `Plan para ${project}` });
  await expect(modal).toBeVisible({ timeout: 60_000 });
  await expect(modal).toContainText('1 demanda');
  await expect(modal).toContainText('1 carga nueva');
  return { tres, modal };
}

test('F13 cargas: plantilla, revisar, simular, aplicar y descargar el informe; el lote queda para deshacerlo',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    await vincular(page, wid, 'E2E_SINT');
    await elegirProyecto(page, 'E2E_SINT', ['A1']);
    const tres = paso(page, '3 · Integración de nuevas');

    // La plantilla del libro se descarga desde su paso (xlsx), como la usaría el operador.
    const plantilla = tres.locator('h4', { hasText: '3.3 · Cargas nuevas en bloque' });
    const [bajada] = await Promise.all([page.waitForEvent('download'),
      plantilla.getByRole('button', { name: 'Plantilla Excel' }).click()]);
    expect(bajada.suggestedFilename()).toMatch(/\.xlsx$/);
    expect(readFileSync(await bajada.path()).length).toBeGreaterThan(0);

    // 3.0: sin un flujo convergido no se aplica (008:RF-18); se verifica en DIgSILENT.
    await tres.getByRole('button', { name: 'Verificar la convergencia en DIgSILENT' }).click();
    expect((await esperarTrabajo(page, wid, 'pf_verificar')).status).toBe('done');
    await cerrarResumen(page);
    await expect(tres.locator('.badge', { hasText: 'Converge' })).toBeVisible();
    await revisarAxe(page, FLUJO, '0_convergencia', testInfo);

    let { modal } = await revisar(page, wid, 'E2E_SINT', testInfo);
    await revisarAxe(page, FLUJO, '1_plan', testInfo);
    await modal.getByRole('button', { name: 'Simular en DIgSILENT' }).click();
    expect((await esperarTrabajo(page, wid, 'cargas_simular')).status).toBe('done');
    await cerrarResumen(page);
    await expect(page.getByRole('heading', { name: 'Simulación en E2E_SINT' })).toBeVisible();
    await expect(page.getByText('Nada se ha escrito en el proyecto.')).toBeVisible();

    ({ modal } = await revisar(page, wid, 'E2E_SINT', testInfo));
    await modal.getByRole('button', { name: /^Aplicar \(1 alim\., en este orden\)/ }).click();
    expect((await esperarTrabajo(page, wid, 'cargas_aplicar')).status).toBe('done');
    await cerrarResumen(page);
    const resultado = page.locator('.step-box').filter({ has: page.getByRole('heading', { name: 'Aplicación en E2E_SINT' }) });
    await expect(resultado).toBeVisible();
    await captura(page, FLUJO, '2_aplicado');
    await revisarAxe(page, FLUJO, '2_aplicado', testInfo);

    // La salida: el informe completo, descargado desde el resultado (004:RF-122).
    const [informe] = await Promise.all([page.waitForEvent('download'),
      resultado.getByRole('link', { name: /^Descargar cargas_pf_aplicacion_.*\.json$/ }).click()]);
    const datos = JSON.parse(readFileSync(await informe.path(), 'utf8'));
    expect(datos.project).toBe('E2E_SINT');
    expect(datos.modo).toBe('aplicar');

    // El lote aplicado se puede deshacer desde su lista.
    await expect(page.getByText('Lotes aplicados')).toBeVisible();
    sinRedNiErrores(externas, errores);
  });

test('F13 cargas: deshacer un lote aplicado se cancela por el fichero de su guion y queda para pedirlo otra vez',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    // CARGAS_DESPACIO aplica bien; solo deshacer espera a que lo cancelen (086:RF-184).
    await vincular(page, wid, 'CARGAS_DESPACIO');
    await elegirProyecto(page, 'CARGAS_DESPACIO', ['A1']);
    const tres = paso(page, '3 · Integración de nuevas');
    await tres.getByRole('button', { name: 'Verificar la convergencia en DIgSILENT' }).click();
    expect((await esperarTrabajo(page, wid, 'pf_verificar')).status).toBe('done');
    await cerrarResumen(page);
    const { modal } = await revisar(page, wid, 'CARGAS_DESPACIO', testInfo);
    await modal.getByRole('button', { name: /^Aplicar \(1 alim\., en este orden\)/ }).click();
    expect((await esperarTrabajo(page, wid, 'cargas_aplicar')).status).toBe('done');
    await cerrarResumen(page);

    const lotes = page.locator('section').filter({ has: page.getByRole('heading', { name: 'Lotes aplicados' }) });
    await lotes.getByRole('button', { name: 'Deshacer…' }).click();
    const marca = marcaRegistro(page);
    await page.getByRole('dialog').getByRole('button', { name: 'Deshacer', exact: true }).click();
    const enCurso = trabajoEnCurso(page, 'Deshacer cargas');
    await expect(enCurso).toBeVisible({ timeout: 60_000 });
    await guionConectado(page, 'falso_cargas_pf.py', marca);
    await enCurso.getByRole('button', { name: 'Cancelar' }).click();
    await canceladoPorFichero(page, await esperarTrabajo(page, wid, 'cargas_deshacer', 180_000));
    await cerrarResumen(page);
    // Cancelado no es deshecho: el lote sigue ofreciéndose para deshacerlo otra vez.
    await expect(lotes.getByRole('button', { name: 'Deshacer…' })).toBeVisible();
    await captura(page, FLUJO, '5_deshacer_cancelado');
    await revisarAxe(page, FLUJO, '5_deshacer_cancelado', testInfo);
    sinRedNiErrores(externas, errores);
  });

test('F13 cargas: una simulación se cancela desde la barra y una que DIgSILENT rechaza dice por qué',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    await vincular(page, wid, 'LENTO');
    await elegirProyecto(page, 'LENTO', ['A1']);
    let { modal } = await revisar(page, wid, 'LENTO', testInfo);
    await modal.getByRole('button', { name: 'Simular en DIgSILENT' }).click();
    const enCurso = trabajoEnCurso(page, 'LENTO');
    await expect(enCurso).toBeVisible({ timeout: 60_000 });
    await revisarAxe(page, FLUJO, '3_en_curso', testInfo);
    await enCurso.getByRole('button', { name: 'Cancelar' }).click();
    expect((await esperarTrabajo(page, wid, 'cargas_simular')).status).toBe('cancelled');
    await cerrarResumen(page);
    await expect(page.getByText('Cancelado: el alimentador en curso terminó y no se empezó ninguno más.')).toBeVisible();
    await captura(page, FLUJO, '3_cancelado');

    await vincular(page, wid, 'FALLA');
    await elegirProyecto(page, 'FALLA', ['A1']);
    ({ modal } = await revisar(page, wid, 'FALLA', testInfo));
    const antes = await contar(page, wid, 'cargas_simular');
    await modal.getByRole('button', { name: 'Simular en DIgSILENT' }).click();
    expect((await esperarTrabajo(page, wid, 'cargas_simular', 120_000, antes)).status).toBe('failed');
    await cerrarResumen(page);
    const aviso = paso(page, '3 · Integración de nuevas').locator('[data-aviso-trabajo="cargas_simular"]')
      .filter({ hasText: 'Trabajo fallido' }).first();
    await expect(aviso).toContainText('no tiene ElmFeeder con cabecera en el proyecto FALLA');
    expect(await aviso.innerText()).not.toMatch(/Traceback|Error 500|Internal Server Error|undefined|\[object Object\]/);
    await captura(page, FLUJO, '4_error_explicado');
    await revisarAxe(page, FLUJO, '4_error_explicado', testInfo);
    sinRedNiErrores(externas, sinErroresHttpEsperados(errores));
  });
