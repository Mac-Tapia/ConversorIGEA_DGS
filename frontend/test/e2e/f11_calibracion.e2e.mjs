/**
 * F11 Calibración de punta a punta (L7; 006:RF-1, 004:RF-40, 002:RF-46): en un navegador real y con DIgSILENT simulado
 * (tests/e2e_web_pf_simulado.py), el operador elige el proyecto, sube los libros de medición, busca la máxima de cabecera,
 * simula y ajusta en «Sin proyecto», y descarga la máxima en Excel. Con el proyecto LENTO cancela el ajuste a mitad y la
 * web lo dice; con FALLA, el error llega explicado junto a su alimentador. Libros sintéticos de
 * tests/e2e_libros_sinteticos.py (alimentador «A1», medidor «M1»), sin datos de ninguna empresa. axe en cada estado.
 *
 * Reanudar: el ajuste no se reanuda (/api/jobs/{id}/reanudar solo acepta «Con proyecto» y «Recalibrar»); se retoma
 * desde su factor guardado (028:RF-51), que la web no enseña: anotado en la spec 028 (RF-57, T28).
 */
import { readFileSync } from 'node:fs';
import { captura, revisarAxe, sinRedNiErrores } from './comun.mjs';
import { test, expect, cajaAjuste, cerrarResumen, elegirProyecto, esperarTrabajo, maximaDeA1, paso,
  sinErroresHttpEsperados, trabajoEnCurso, vincular } from './pf_simulado.mjs';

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

test('F11 calibración: un ajuste a mitad se cancela desde la barra de trabajos y la web lo dice',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    // LENTO: el guion espera a mitad del alimentador hasta que la web lo cancela.
    await vincular(page, wid, 'LENTO');
    const { dos } = await elegirProyecto(page, 'LENTO', ['A1']);
    await maximaDeA1(page, wid, dos);
    await cajaAjuste(page, dos).getByRole('button', { name: /^Ajustar A1 en DIgSILENT/ }).click();
    const enCurso = trabajoEnCurso(page, 'LENTO');
    await expect(enCurso).toBeVisible({ timeout: 60_000 });
    await revisarAxe(page, FLUJO, '3_en_curso', testInfo);
    await enCurso.getByRole('button', { name: 'Cancelar' }).click();
    expect((await esperarTrabajo(page, wid, 'ajuste_aplicar')).status).toBe('cancelled');
    await cerrarResumen(page);
    await expect(enCurso).toHaveCount(0);
    await expect(paso(page, '2 · Alimentadores y calibración').locator('[data-aviso-trabajo="ajuste_aplicar"]'))
      .toContainText('Trabajo cancelado');
    await captura(page, FLUJO, '3_cancelado');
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
