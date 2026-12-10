/**
 * F12 Escaneo del alimentador de punta a punta (L7; 028:RF-1, 028:RF-10, 028:RF-30, 002:RF-46): en un navegador real y con
 * DIgSILENT simulado, el operador elige el proyecto y el alimentador, pulsa «Escanear en DIgSILENT» y ve lo detectado (los
 * bancos en servicio) y la tabla de solo lectura; el informe del escaneo queda entre las salidas del espacio y se descarga.
 * Con LENTO se cancela desde la barra de trabajos: la web avisa al guion con su fichero, el guion para entre dos
 * alimentadores y su informe, con los que faltan, se descarga desde la pestaña (028:RF-56); con FALLA el error de
 * DIgSILENT llega explicado en el aviso de su paso. axe en cada estado.
 *
 * Reanudar: el escaneo es de solo lectura y se repite entero; no tiene reanudación (no la necesita).
 */
import { readFileSync } from 'node:fs';
import { captura, revisarAxe, sinRedNiErrores } from './comun.mjs';
import { test, expect, canceladoPorFichero, cerrarResumen, contar, descargar, elegirProyecto, esperarTrabajo,
  guionConectado, leer, marcaRegistro, sinErroresHttpEsperados, trabajoEnCurso, vincular } from './pf_simulado.mjs';

const FLUJO = 'F12_escaneo';

test('F12 escaneo: lo que hay en DIgSILENT de A1, en solo lectura, con su informe descargable',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(300_000);
    await vincular(page, wid, 'E2E_SINT');
    const { dos } = await elegirProyecto(page, 'E2E_SINT', ['A1']);
    const escanear = dos.getByRole('button', { name: 'Escanear en DIgSILENT' });
    await expect(escanear).toBeEnabled();
    await escanear.click();
    expect((await esperarTrabajo(page, wid, 'pf_escaneo')).status).toBe('done');
    await cerrarResumen(page);

    const detectado = dos.getByRole('status').filter({ hasText: 'Detectado en DIgSILENT' });
    await expect(detectado).toContainText('A1: 1 banco en servicio en el alimentador.');
    await expect(dos.getByText(/Escaneo de E2E_SINT en «Sin proyecto»: solo lectura\./)).toBeVisible();
    await expect(dos.getByRole('cell', { name: /BC_A1 · A1_B2 · 300 kvar/ })).toBeVisible();
    await captura(page, FLUJO, '1_escaneo');
    await revisarAxe(page, FLUJO, '1_escaneo', testInfo);

    // El escaneo queda guardado en el espacio (lo lee la calibración) y su informe entre las salidas, descargable.
    const guardado = await leer(page, `/api/workspaces/${wid}/powerfactory/escaneo?project=E2E_SINT`);
    expect(JSON.stringify(guardado)).toContain('BC_A1');
    const salidas = await leer(page, `/api/workspaces/${wid}/outputs`);
    const informe = salidas.map((s) => s.path ?? s.name ?? s.rel ?? '').find((p) => /escaneo_[0-9a-f]+\.json$/.test(p));
    expect(informe, `el informe del escaneo entre las salidas: ${JSON.stringify(salidas.slice(0, 5))}`).toBeTruthy();
    expect(JSON.parse((await descargar(page, wid, informe)).toString('utf8')).alimentadores.A1.bancos).toHaveLength(1);
    // 028:RF-56: y desde la pestaña, junto al escaneo.
    const enlace = dos.getByRole('link', { name: 'Descargar el informe del escaneo' });
    await expect(enlace).toHaveAttribute('href', new RegExp(`${informe.split('/').pop()}`));
    const [bajada] = await Promise.all([page.waitForEvent('download'), enlace.click()]);
    expect(JSON.parse(readFileSync(await bajada.path(), 'utf8')).alimentadores.A1.bancos).toHaveLength(1);
    sinRedNiErrores(externas, errores);
  });

test('F12 escaneo: uno que no termina se cancela desde la barra; uno que DIgSILENT rechaza dice por qué',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(300_000);
    await vincular(page, wid, 'LENTO');
    let { dos } = await elegirProyecto(page, 'LENTO', ['A1']);
    const desde = marcaRegistro(page);
    await dos.getByRole('button', { name: 'Escanear en DIgSILENT' }).click();
    const enCurso = trabajoEnCurso(page, 'LENTO');
    await expect(enCurso).toBeVisible({ timeout: 60_000 });
    await revisarAxe(page, FLUJO, '2_en_curso', testInfo);
    // 028:RF-56: se cancela con el guion ya conectado, y para por su fichero, no porque la web lo mate.
    await guionConectado(page, 'escanear_alimentador_pf', desde);
    await enCurso.getByRole('button', { name: 'Cancelar' }).click();
    await canceladoPorFichero(page, await esperarTrabajo(page, wid, 'pf_escaneo'));
    await cerrarResumen(page);
    await expect(enCurso).toHaveCount(0);
    await expect(dos.locator('[data-aviso-trabajo="pf_escaneo"]').first()).toContainText('Trabajo cancelado');
    // Lo leído queda con los que faltan, y su informe se descarga desde la pestaña.
    await expect(dos.getByText(/Escaneo cancelado: faltan A1/)).toBeVisible();
    const [cortado] = await Promise.all([page.waitForEvent('download'),
      dos.getByRole('link', { name: 'Descargar el informe del escaneo' }).click()]);
    const leido = JSON.parse(readFileSync(await cortado.path(), 'utf8'));
    expect(leido.cancelado).toBe(true);
    expect(leido.pendientes).toEqual(['A1']);
    await captura(page, FLUJO, '2_cancelado');

    await vincular(page, wid, 'FALLA');
    ({ dos } = await elegirProyecto(page, 'FALLA', ['A1']));
    const antes = await contar(page, wid, 'pf_escaneo');
    await dos.getByRole('button', { name: 'Escanear en DIgSILENT' }).click();
    expect((await esperarTrabajo(page, wid, 'pf_escaneo', 120_000, antes)).status).toBe('failed');
    await cerrarResumen(page);
    const aviso = dos.locator('[data-aviso-trabajo="pf_escaneo"]').filter({ hasText: 'Trabajo fallido' }).first();
    await expect(aviso).toContainText('Escaneo de FALLA: DIgSILENT: A1 no tiene ElmFeeder con cabecera');
    expect(await aviso.innerText()).not.toMatch(/Traceback|Error 500|Internal Server Error|undefined|\[object Object\]/);
    await captura(page, FLUJO, '3_error_explicado');
    await revisarAxe(page, FLUJO, '3_error_explicado', testInfo);
    sinRedNiErrores(externas, sinErroresHttpEsperados(errores));
  });
