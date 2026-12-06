/**
 * F15 Estudios de punta a punta (L7; 011:RF-17, 011:RF-131, 017:RF-142, 002:RF-46): en un navegador real y con DIgSILENT
 * simulado, el operador prepara el flujo de carga en 4.2, revisa el plan, lo ejecuta, ve cada caso «hecho» y descarga
 * los resultados en CSV y el resumen ejecutivo. Con LENTO un estudio a mitad se cancela desde la barra y la web conserva
 * lo terminado; con FALLA el error de DIgSILENT sale en la fila del caso, explicado. Nombres inventados; axe en cada estado.
 *
 * Sin calibración (011:RF-131) se estudia cada caso tal como está, y la corrida guarda el rol de «Sin proyecto» y «Con
 * proyecto» (086:RF-183): el informe de 4.4 encuentra el flujo y se genera. El estudio a mitad para por el fichero de
 * cancelación de su guion (086:RF-183). Reanudar: un estudio no se reanuda, se ejecuta de nuevo.
 */
import { readFileSync } from 'node:fs';
import { captura, revisarAxe, sinRedNiErrores } from './comun.mjs';
import { test, expect, canceladoPorFichero, guionConectado, marcaRegistro, cerrarResumen, contar, elegirProyecto, esperarTrabajo, paso,
  sinErroresHttpEsperados, trabajoEnCurso, vincular } from './pf_simulado.mjs';

const FLUJO = 'F15_estudios';

/** 4.2 hasta el plan: «Preparar los estudios» con el flujo elegido, y el modal «Estudios en …». */
async function prepararFlujo(page, project) {
  const cuatro = paso(page, '4 · Obras y estudios');
  await cuatro.scrollIntoViewIfNeeded();
  const preparar = cuatro.getByRole('button', { name: /^Preparar los estudios \(\d+\)$/ });
  await expect(preparar).toBeVisible({ timeout: 60_000 });
  await expect(preparar).toHaveText('Preparar los estudios (1)');
  await preparar.click();
  const modal = page.getByRole('dialog').filter({ hasText: `Estudios en ${project}` });
  await expect(modal).toBeVisible({ timeout: 60_000 });
  await expect(modal).toContainText('Alimentadores: A1');
  return { cuatro, modal };
}

test('F15 estudios: preparar, ejecutar el flujo y descargar los resultados y el resumen ejecutivo',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    await vincular(page, wid, 'E2E_SINT');
    await elegirProyecto(page, 'E2E_SINT', ['A1']);
    const { cuatro, modal } = await prepararFlujo(page, 'E2E_SINT');
    await revisarAxe(page, FLUJO, '1_plan', testInfo);
    await modal.getByRole('button', { name: 'Ejecutar en DIgSILENT' }).click();
    const hecho = await esperarTrabajo(page, wid, 'estudios', 180_000);
    expect(hecho.status, JSON.stringify(hecho.error)).toBe('done');
    await cerrarResumen(page);

    const resultado = cuatro.locator('.alert').filter({ has: page.getByText('Estudios en E2E_SINT', { exact: true }) });
    await expect(resultado).toBeVisible();
    const filas = resultado.locator('tbody tr');
    await expect(filas.first()).toBeVisible();
    for (const fila of await filas.all()) await expect(fila.locator('td').last()).toHaveText('hecho');
    await captura(page, FLUJO, '2_hecho');
    await revisarAxe(page, FLUJO, '2_hecho', testInfo);

    // Las salidas: los resultados por alimentador en CSV y el resumen ejecutivo de la corrida (017:RF-142).
    const csv = resultado.getByRole('link', { name: /^estudios_resultados_.*\.csv$/ });
    const [bajada] = await Promise.all([page.waitForEvent('download'), csv.click()]);
    expect(readFileSync(await bajada.path(), 'utf8')).toContain('A1');
    await resultado.getByRole('button', { name: 'Resumen ejecutivo' }).click();
    const docx = resultado.getByRole('link', { name: /\.docx$/ });
    await expect(docx).toBeVisible({ timeout: 60_000 });
    const [resumen] = await Promise.all([page.waitForEvent('download'), docx.click()]);
    expect(readFileSync(await resumen.path()).length).toBeGreaterThan(0);

    // 086:RF-183: sin calibrar, el informe de 4.4 encuentra el flujo de «Sin proyecto» de esta corrida y se genera.
    await expect(cuatro.getByText(/^Estado actual \(«Sin proyecto»\): estudio_sin_flujo_/)).toBeVisible({ timeout: 60_000 });
    for (const [etiqueta, valor] of [['Tensión mínima (p.u.) *', '0.95'], ['Tensión máxima (p.u.) *', '1.05'],
      ['Cargabilidad máxima (%) *', '100']]) {
      const campo = cuatro.getByLabel(etiqueta, { exact: true });
      if (await campo.count()) await campo.fill(valor);
    }
    const generar = cuatro.getByRole('button', { name: 'Generar informe de estudio' });
    await expect(generar).toBeEnabled({ timeout: 30_000 });
    await generar.click();
    const informe = await esperarTrabajo(page, wid, 'informe_estudio', 180_000);
    expect(informe.status, JSON.stringify(informe.error)).toBe('done');
    await cerrarResumen(page);
    const word = cuatro.getByRole('link', { name: 'Descargar Word' }).first();
    await expect(word).toBeVisible({ timeout: 60_000 });
    const [doc] = await Promise.all([page.waitForEvent('download'), word.click()]);
    expect(readFileSync(await doc.path()).length).toBeGreaterThan(0);
    await captura(page, FLUJO, '2b_informe_sin_calibrar');
    await revisarAxe(page, FLUJO, '2b_informe_sin_calibrar', testInfo);
    sinRedNiErrores(externas, errores);
  });

test('F15 estudios: uno a mitad se cancela desde la barra; uno que DIgSILENT rechaza lo dice en su fila',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    await vincular(page, wid, 'LENTO');
    await elegirProyecto(page, 'LENTO', ['A1']);
    let { cuatro, modal } = await prepararFlujo(page, 'LENTO');
    const marca = marcaRegistro(page);
    await modal.getByRole('button', { name: 'Ejecutar en DIgSILENT' }).click();
    const enCurso = trabajoEnCurso(page, 'LENTO');
    await expect(enCurso).toBeVisible({ timeout: 60_000 });
    await revisarAxe(page, FLUJO, '3_en_curso', testInfo);
    await guionConectado(page, 'falso_estudios_pf.py', marca);
    await enCurso.getByRole('button', { name: 'Cancelar' }).click();
    // 086:RF-183: el estudio a mitad para por el fichero de cancelación de su guion.
    await canceladoPorFichero(page, await esperarTrabajo(page, wid, 'estudios', 180_000));
    await cerrarResumen(page);
    await expect(enCurso).toHaveCount(0);
    await captura(page, FLUJO, '3_cancelado');

    await vincular(page, wid, 'FALLA');
    await elegirProyecto(page, 'FALLA', ['A1']);
    ({ cuatro, modal } = await prepararFlujo(page, 'FALLA'));
    const antes = await contar(page, wid, 'estudios');
    await modal.getByRole('button', { name: 'Ejecutar en DIgSILENT' }).click();
    const terminado = await esperarTrabajo(page, wid, 'estudios', 180_000, antes);
    expect(['done', 'failed']).toContain(terminado.status);
    await cerrarResumen(page);
    // El error llega explicado junto al caso (o en el aviso del paso si el trabajo entero falló), sin traza.
    const explicado = cuatro.getByText(/no tiene ElmFeeder con cabecera en el proyecto FALLA/).first();
    await expect(explicado).toBeVisible();
    expect(await explicado.innerText()).not.toMatch(/Traceback|Error 500|Internal Server Error|undefined|\[object Object\]/);
    await captura(page, FLUJO, '4_error_explicado');
    await revisarAxe(page, FLUJO, '4_error_explicado', testInfo);
    sinRedNiErrores(externas, sinErroresHttpEsperados(errores));
  });
