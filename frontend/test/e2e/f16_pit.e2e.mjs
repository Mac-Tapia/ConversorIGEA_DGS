/**
 * F16 Estudio PIT de punta a punta (L7; 107:RF-19, 107:RF-23, 107:RF-24, 002:RF-46): en un navegador real, con el perfil
 * del PIT sintético de tests/datos_pit.py, el operador abre «Estudio PIT», elige el área, los años y el periodo, sube el
 * libro de la red y la proyección, diagnostica con el motor abierto y arma el expediente; las salidas quedan guardables
 * y se descargan. Con un libro sin las columnas del perfil, el diagnóstico falla y el aviso del paso y la sección del
 * diagnóstico lo explican (086:RF-184). Con DIgSILENT (simulado), el diagnóstico se cancela por el fichero de su guion
 * (086:RF-184). Datos inventados; axe en cada estado.
 *
 * Cancelar y reanudar: el PIT no tiene reanudación (/api/jobs/{id}/reanudar no lo acepta); se cancela desde la barra de
 * trabajos como cualquier otro, y se repite entero.
 */
import { captura, revisarAxe, sinRedNiErrores } from './comun.mjs';
import { test, expect, canceladoPorFichero, guionConectado, marcaRegistro, cerrarResumen, descargar, enviar, esperarTrabajo, sinErroresHttpEsperados,
  trabajoEnCurso, trabajos } from './pf_simulado.mjs';

const FLUJO = 'F16_pit';

// El perfil es de la web entera: el siguiente recorrido vuelve a encontrar el de la empresa ficticia.
test.afterEach(async ({ page }) => { await enviar(page, '/__sim/perfil', { tipo: 'ficticia' }); });

/** La pestaña con el perfil del PIT sintético; devuelve lo que escribió el servidor (área, años y rutas). */
async function abrirPit(page) {
  const datos = await enviar(page, '/__sim/perfil', { tipo: 'pit' });
  await page.reload();
  await page.getByRole('tab', { name: 'Estudio PIT' }).click();
  const pit = page.locator('.estudio-pit');
  await expect(pit).toBeVisible({ timeout: 30_000 });
  await expect(pit.getByRole('combobox', { name: 'Área de demanda' })).toHaveValue(datos.area, { timeout: 30_000 });
  // El periodo y sus años de programación los propone la norma (107:RF-55); los del caso sintético son otros, así que
  // se quitan los propuestos y se escriben los del caso en «Otros años necesarios».
  await expect(pit.getByRole('combobox', { name: 'Periodo del plan' })).not.toHaveValue('', { timeout: 30_000 });
  const programados = pit.getByRole('group', { name: 'Años' }).getByRole('checkbox');
  await expect(programados.first()).toBeVisible({ timeout: 30_000 });
  for (const casilla of await programados.all()) await casilla.uncheck();
  await pit.getByRole('textbox', { name: 'Otros años necesarios' })
    .fill(`${Math.min(...datos.anios)}-${Math.max(...datos.anios)}`);
  return { pit, datos };
}

/** Sube un fichero a la casilla de una entrada de ElegirFuente («Libro de la red», «Proyección de la demanda»). */
async function subir(pit, etiqueta, ruta) {
  const casilla = pit.locator('.field').filter({ has: pit.page().locator('span', { hasText: etiqueta }) }).first();
  await casilla.locator('input[type="file"]').setInputFiles(ruta);
}

test('F16 PIT: diagnóstico y expediente del área con el motor abierto, con sus salidas descargables',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    const { pit, datos } = await abrirPit(page);
    await subir(pit, 'Libro de la red', datos.red);
    await subir(pit, 'Proyección de la demanda', datos.proyeccion);
    await revisarAxe(page, FLUJO, '0_entradas', testInfo);

    await pit.getByRole('button', { name: 'Diagnosticar' }).click();
    const diag = await esperarTrabajo(page, wid, 'pit_diagnostico', 300_000);
    expect(['done', 'parcial', 'no_converge'], JSON.stringify(diag.error)).toContain(diag.status);
    await cerrarResumen(page);
    const seccion = pit.getByRole('region', { name: 'Diagnóstico del PIT' });
    await expect(seccion).toContainText(/Diagnóstico (completo|incompleto) · Motor abierto/);
    await captura(page, FLUJO, '1_diagnostico');
    await revisarAxe(page, FLUJO, '1_diagnostico', testInfo);
    // La salida del diagnóstico: guardable desde la sección y descargable del espacio.
    const [hecho] = (await trabajos(page, wid, 'pit_diagnostico')).slice(-1);
    expect(hecho.result.salida_relativa, 'el diagnóstico deja su salida').toBeTruthy();
    await expect(seccion.getByRole('button', { name: /^Guardar .* en una carpeta$/ })).toBeVisible();
    await descargar(page, wid, hecho.result.salida_relativa);

    await pit.getByRole('button', { name: 'Armar el expediente' }).click();
    const exp = await esperarTrabajo(page, wid, 'pit_expediente', 300_000);
    expect(['done', 'parcial', 'no_converge'], JSON.stringify(exp.error)).toContain(exp.status);
    await cerrarResumen(page);
    const expediente = pit.getByRole('region', { name: 'Expediente del PIT' });
    await expect(expediente).toBeVisible();
    const salidas = Object.values(exp.result.salidas_relativas ?? {});
    expect(salidas.length, 'el expediente deja sus ficheros').toBeGreaterThan(0);
    await expect(expediente.getByRole('button', { name: /^Guardar .* en una carpeta$/ })).toHaveCount(
      salidas.length + (exp.result.estudio_digsilent?.salida_relativa ? 1 : 0));
    for (const rel of salidas) await descargar(page, wid, rel);
    await captura(page, FLUJO, '2_expediente');
    await revisarAxe(page, FLUJO, '2_expediente', testInfo);
    sinRedNiErrores(externas, errores);
  });

test('F16 PIT: un libro de la red sin las columnas del perfil se rechaza explicado en el aviso del paso',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(300_000);
    const { pit, datos } = await abrirPit(page);
    await subir(pit, 'Libro de la red', datos.red_rota);
    await subir(pit, 'Proyección de la demanda', datos.proyeccion);
    await pit.getByRole('button', { name: 'Diagnosticar' }).click();
    const fallido = await esperarTrabajo(page, wid, 'pit_diagnostico', 300_000);
    expect(fallido.status).toBe('failed');
    await cerrarResumen(page);
    const aviso = pit.locator('[data-aviso-trabajo="pit_diagnostico"]').filter({ hasText: 'Trabajo fallido' }).first();
    await expect(aviso).toBeVisible();
    // Lo que dice es el error del servidor, sin traza ni código HTTP.
    expect(fallido.error?.message ?? String(fallido.error)).toBeTruthy();
    expect(await aviso.innerText()).not.toMatch(/Traceback|Error 500|Internal Server Error|undefined|\[object Object\]/);
    // 086:RF-184: la sección del diagnóstico enseña el fallido con su motivo, no el último que terminó bien.
    const seccion = pit.getByRole('region', { name: 'Diagnóstico del PIT' });
    await expect(seccion).toContainText('Diagnóstico fallido:');
    await expect(seccion).toContainText(fallido.error);
    await captura(page, FLUJO, '3_error_explicado');
    await revisarAxe(page, FLUJO, '3_error_explicado', testInfo);
    sinRedNiErrores(externas, sinErroresHttpEsperados(errores));
  });

test('F16 PIT: con DIgSILENT, el diagnóstico se cancela por el fichero de su guion y la sección lo dice',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(300_000);
    const { pit } = await abrirPit(page);
    // El DIgSILENT simulado: LENTO espera en el guion del PIT hasta que lo cancelen (086:RF-184).
    await pit.getByRole('combobox', { name: 'Motor' }).selectOption({ label: 'DIgSILENT' });
    await pit.getByRole('textbox', { name: 'Proyecto de DIgSILENT' }).fill('LENTO');
    const marca = marcaRegistro(page);
    await pit.getByRole('button', { name: 'Diagnosticar' }).click();
    const enCurso = trabajoEnCurso(page, 'Diagnóstico PIT');
    await expect(enCurso).toBeVisible({ timeout: 60_000 });
    await guionConectado(page, 'falso_pit_pf.py', marca);
    await enCurso.getByRole('button', { name: 'Cancelar' }).click();
    await canceladoPorFichero(page, await esperarTrabajo(page, wid, 'pit_diagnostico', 180_000));
    await cerrarResumen(page);
    await expect(pit.getByRole('region', { name: 'Diagnóstico del PIT' })).toContainText('Diagnóstico cancelado');
    await captura(page, FLUJO, '4_cancelado');
    await revisarAxe(page, FLUJO, '4_cancelado', testInfo);
    sinRedNiErrores(externas, errores);
  });
