/**
 * F11 Calibración de punta a punta (L7; 006:RF-1, 004:RF-40, 002:RF-46): en un navegador real y con DIgSILENT simulado
 * (tests/e2e_web_pf_simulado.py), el operador elige el proyecto, sube los libros de medición, busca la máxima de cabecera,
 * simula y ajusta en «Sin proyecto», y descarga la máxima en Excel. Con el proyecto LENTO cancela el ajuste a mitad y la
 * web lo dice; con FALLA, el error llega explicado junto a su alimentador. Libros sintéticos de
 * tests/e2e_libros_sinteticos.py (alimentador «A1», medidor «M1»), sin datos de ninguna empresa. axe en cada estado.
 *
 * Reanudar: el ajuste no se reanuda (/api/jobs/{id}/reanudar solo acepta «Con proyecto» y «Recalibrar»); se retoma
 * desde su factor guardado (028:RF-51): cancelado por su fichero y lanzado otra vez, 2.4 dice desde qué factor sigue,
 * y del resultado se descargan las entradas de la calibración y su informe (028:RF-57).
 */
import { readFileSync } from 'node:fs';
import { captura, revisarAxe, sinRedNiErrores } from './comun.mjs';
import { test, expect, cajaAjuste, canceladoPorFichero, cerrarResumen, contar, elegirProyecto, esperarTrabajo,
  guionConectado, marcaRegistro, maximaDeA1, paso, sinErroresHttpEsperados, trabajoEnCurso,
  vincular } from './pf_simulado.mjs';

const FLUJO = 'F11_calibracion';

test('F11 calibración: libros, máxima de cabecera, simular y ajustar A1 en «Sin proyecto», con la máxima en Excel',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    await vincular(page, wid, 'E2E_SINT');
    const { dos } = await elegirProyecto(page, 'E2E_SINT', ['A1']);
    await revisarAxe(page, FLUJO, '0_proyecto_elegido', testInfo);

    await maximaDeA1(page, wid, dos);
    await captura(page, FLUJO, '1_maxima');
    await revisarAxe(page, FLUJO, '1_maxima', testInfo);

    // La salida descargable de la calibración: la máxima (y los clientes) en un libro Excel.
    const [bajada] = await Promise.all([page.waitForEvent('download'),
      dos.getByRole('button', { name: 'Descargar máxima y clientes en Excel' }).click()]);
    expect(bajada.suggestedFilename()).toMatch(/\.xlsx$/);
    expect(readFileSync(await bajada.path()).length).toBeGreaterThan(0);

    // 2.4: simular no escribe; ajustar calibra «Sin proyecto». El trabajo sale en la barra con su progreso.
    const ajuste = cajaAjuste(page, dos);
    await ajuste.getByRole('button', { name: 'Simular', exact: true }).click();
    expect((await esperarTrabajo(page, wid, 'ajuste_simular')).status).toBe('done');
    await cerrarResumen(page);
    await ajuste.getByRole('button', { name: /^Ajustar A1 en DIgSILENT/ }).click();
    const hecho = await esperarTrabajo(page, wid, 'ajuste_aplicar');
    expect(hecho.status, JSON.stringify(hecho.error)).toBe('done');
    await cerrarResumen(page);
    // Con la primera calibración hecha, el mismo botón es la recalibración n.º 1 (035:RF-21).
    await expect(ajuste.getByRole('button', { name: /^Recalibrar A1 \(n\.º 1\) en DIgSILENT/ })).toBeVisible();
    await captura(page, FLUJO, '2_calibrado');
    await revisarAxe(page, FLUJO, '2_calibrado', testInfo);
    sinRedNiErrores(externas, errores);
  });

test('F11 calibración: un ajuste a mitad se cancela, se retoma desde su factor y se descargan sus entradas',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    // LENTO: el guion espera a mitad del alimentador hasta que la web lo cancela.
    await vincular(page, wid, 'LENTO');
    const { dos } = await elegirProyecto(page, 'LENTO', ['A1']);
    await maximaDeA1(page, wid, dos);
    const ajuste = cajaAjuste(page, dos);
    const desde = marcaRegistro(page);
    await ajuste.getByRole('button', { name: /^Ajustar A1 en DIgSILENT/ }).click();
    const enCurso = trabajoEnCurso(page, 'LENTO');
    await expect(enCurso).toBeVisible({ timeout: 60_000 });
    await revisarAxe(page, FLUJO, '3_en_curso', testInfo);
    // Cancelado con el guion ya conectado: para por su fichero y deja el factor del último flujo bueno (028:RF-51).
    await guionConectado(page, 'ajuste_cabecera_pf', desde);
    await enCurso.getByRole('button', { name: 'Cancelar' }).click();
    await canceladoPorFichero(page, await esperarTrabajo(page, wid, 'ajuste_aplicar'));
    await cerrarResumen(page);
    await expect(enCurso).toHaveCount(0);
    await expect(paso(page, '2 · Alimentadores y calibración').locator('[data-aviso-trabajo="ajuste_aplicar"]'))
      .toContainText('Trabajo cancelado');
    await captura(page, FLUJO, '3_cancelado');

    // 028:RF-57: lanzado otra vez con la misma medida, 2.4 dice desde qué factor sigue, junto al alimentador.
    const antes = await contar(page, wid, 'ajuste_aplicar');
    await ajuste.getByRole('button', { name: /^(Ajustar|Recalibrar) A1( \(n\.º \d+\))? en DIgSILENT/ }).click();
    await expect(ajuste.locator('[data-retoma="A1"]')).toContainText(/Sigue desde el factor de escala 1[.,]25/);
    const hecho = await esperarTrabajo(page, wid, 'ajuste_aplicar', 120_000, antes);
    expect(hecho.status, JSON.stringify(hecho.error)).toBe('done');
    await cerrarResumen(page);
    // Las entradas de la calibración y su informe, desde el resultado del ajuste.
    const [entradas] = await Promise.all([page.waitForEvent('download'),
      ajuste.getByRole('link', { name: 'Descargar las entradas de la calibración' }).click()]);
    expect(entradas.suggestedFilename()).toMatch(/^entradas_calibracion_.*\.xlsx$/);
    expect(readFileSync(await entradas.path()).length).toBeGreaterThan(0);
    const [informe] = await Promise.all([page.waitForEvent('download'),
      ajuste.getByRole('link', { name: /^Descargar el informe/ }).first().click()]);
    expect(informe.suggestedFilename()).toMatch(/^ajuste_cabecera_aplicacion_.*\.json$/);
    await captura(page, FLUJO, '3_retomado');
    await revisarAxe(page, FLUJO, '3_retomado', testInfo);
    sinRedNiErrores(externas, errores);
  });

test('F11 calibración: un ajuste que DIgSILENT rechaza dice por qué, junto a su alimentador',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    // FALLA: DIgSILENT no tiene la cabecera; el error llega con su alimentador, sin traza ni código HTTP.
    await vincular(page, wid, 'FALLA');
    const { dos } = await elegirProyecto(page, 'FALLA', ['A1']);
    await maximaDeA1(page, wid, dos);
    await cajaAjuste(page, dos).getByRole('button', { name: /^Ajustar A1 en DIgSILENT/ }).click();
    const fallido = await esperarTrabajo(page, wid, 'ajuste_aplicar');
    expect(fallido.status).toBe('failed');
    await cerrarResumen(page);
    const aviso = dos.locator('[data-aviso-trabajo="ajuste_aplicar"]').first();
    await expect(aviso).toContainText('no tiene ElmFeeder con cabecera');
    expect(await aviso.innerText()).not.toMatch(/Traceback|Error 500|Internal Server Error|undefined|\[object Object\]/);
    await captura(page, FLUJO, '4_error_explicado');
    await revisarAxe(page, FLUJO, '4_error_explicado', testInfo);
    sinRedNiErrores(externas, sinErroresHttpEsperados(errores));
  });
