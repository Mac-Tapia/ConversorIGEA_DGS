/**
 * F14 Obras y «Con proyecto» de punta a punta (L7; 011:RF-69, 011:RF-138, 086:RF-77, 096:RF-10, 114:RF-7, 070:RF-97, 002:RF-46):
 * en un navegador real y con DIgSILENT simulado, el operador lee barras, tramos y tipos del proyecto, define un banco de
 * condensadores en 4.1, lo simula, lo aplica y descarga el informe desde el resultado. Con el alimentador calibrado,
 * «Corregir el estado actual en «Con proyecto»» se cancela a mitad por el fichero de su guion (OBRAS_DESPACIO, 086:RF-184)
 * y se reanuda desde su aviso; con
 * OBRAS_ROTAS el error de DIgSILENT llega explicado; y el agente en sombra propone junto a la regla actual, sin aplicar,
 * y el operador confirma. Nombres inventados; axe en cada estado.
 */
import { readFileSync } from 'node:fs';
import { captura, revisarAxe, sinRedNiErrores } from './comun.mjs';
import { test, expect, calibrarA1, canceladoPorFichero, guionConectado, marcaRegistro, cerrarResumen, contar, elegirProyecto, enviar, esperarTrabajo, paso,
  sinErroresHttpEsperados, trabajoEnCurso, trabajos, vincular } from './pf_simulado.mjs';

const FLUJO = 'F14_obras';

// Cada recorrido deja el perfil de la ficticia como estaba: el siguiente parte del perfil de siempre.
test.afterEach(async ({ pf: { page } }) => { await enviar(page, '/__sim/perfil', { tipo: 'ficticia' }); });

/** El bloque «Obras para el estado actual» (086:RF-77), que aparece con el alimentador calibrado. */
const bloqueEstadoActual = (page) => page.locator('.step-box')
  .filter({ has: page.getByRole('heading', { level: 3, name: 'Obras para el estado actual' }) });

test('F14 obras: 4.1 lee el proyecto, define un banco, lo simula, lo aplica y descarga el informe',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    await vincular(page, wid, 'E2E_SINT');
    await elegirProyecto(page, 'E2E_SINT', ['A1']);
    const cuatro = paso(page, '4 · Obras y estudios');
    await cuatro.scrollIntoViewIfNeeded();

    await cuatro.getByRole('button', { name: 'Leer barras, tramos y tipos de DIgSILENT' }).click();
    expect((await esperarTrabajo(page, wid, 'obras_bibliotecas')).status).toBe('done');
    await cerrarResumen(page);
    await expect(cuatro.getByRole('button', { name: 'Volver a leer barras, tramos y tipos' })).toBeVisible();

    // Un banco de condensadores en la barra leída, activo en «Con proyecto».
    await cuatro.getByRole('combobox', { name: 'Obra', exact: true }).selectOption({ label: 'Banco de condensadores' });
    await cuatro.getByRole('combobox', { name: 'Barra', exact: true }).selectOption('A1_B2');
    await cuatro.getByRole('textbox', { name: 'Potencia reactiva total (kvar)' }).fill('300');
    await cuatro.getByRole('textbox', { name: 'Número de escalones' }).fill('1');
    await cuatro.getByRole('button', { name: 'Añadir obra' }).click();
    await expect(cuatro.getByRole('heading', { name: 'Obras definidas (1)' })).toBeVisible();
    await revisarAxe(page, FLUJO, '1_obra_definida', testInfo);

    await cuatro.getByRole('button', { name: 'Simular las obras' }).click();
    expect((await esperarTrabajo(page, wid, 'obras_simular')).status).toBe('done');
    await cerrarResumen(page);
    await expect(cuatro.getByText('Simulación de las obras')).toBeVisible();
    await expect(cuatro.getByText(': nada se ha escrito en el proyecto.')).toBeVisible();

    await cuatro.getByRole('button', { name: 'Aplicar las obras' }).click();
    const aplicado = await esperarTrabajo(page, wid, 'obras_aplicar');
    expect(aplicado.status, JSON.stringify(aplicado.error)).toBe('done');
    await cerrarResumen(page);
    await expect(cuatro.getByText('Aplicación de las obras')).toBeVisible();
    // Lo aplicado sale de las obras pendientes del espacio (011:RF-95).
    await expect(cuatro.getByRole('heading', { name: 'Obras definidas (0)' })).toBeVisible();
    await captura(page, FLUJO, '2_aplicada');
    await revisarAxe(page, FLUJO, '2_aplicada', testInfo);

    // La salida: el informe de la aplicación, desde el mismo resultado (011:RF-138).
    const [informe] = await Promise.all([page.waitForEvent('download'),
      cuatro.getByRole('link', { name: /^Descargar .*obras_aplicacion.*\.json$/ }).click()]);
    const datos = JSON.parse(readFileSync(await informe.path(), 'utf8'));
    expect(datos.modo).toBe('aplicar');
    expect(datos.obras[0].variacion).toBe('Obra_condensador_1');
    sinRedNiErrores(externas, errores);
  });

test('F14 «Con proyecto»: se cancela a mitad, se reanuda desde su aviso, y un error de DIgSILENT dice por qué',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(600_000);
    // OBRAS_DESPACIO calibra bien; su escalera espera a mitad hasta que la web la cancela.
    await vincular(page, wid, 'OBRAS_DESPACIO');
    let { dos } = await elegirProyecto(page, 'OBRAS_DESPACIO', ['A1']);
    await calibrarA1(page, wid, dos);
    let bloque = bloqueEstadoActual(page);
    let marca = marcaRegistro(page);
    await bloque.getByRole('button', { name: 'Corregir el estado actual en «Con proyecto»' }).click();
    const enCurso = trabajoEnCurso(page, 'OBRAS_DESPACIO');
    await expect(enCurso).toBeVisible({ timeout: 60_000 });
    await revisarAxe(page, FLUJO, '3_en_curso', testInfo);
    await guionConectado(page, 'falso_obras_pf.py', marca);
    await enCurso.getByRole('button', { name: 'Cancelar' }).click();
    const cancelado = await esperarTrabajo(page, wid, 'obras_con_proyecto', 180_000);
    expect(cancelado.status, JSON.stringify(cancelado.error)).toBe('cancelled');
    await canceladoPorFichero(page, cancelado);
    await cerrarResumen(page);
    const aviso = paso(page, '3 · Integración de nuevas').locator('[data-aviso-trabajo="obras_con_proyecto"]').first();
    await expect(aviso).toContainText('Trabajo cancelado');
    await captura(page, FLUJO, '3_cancelado');

    // 096:RF-10: «Reanudar» relanza la misma petición, sin rehacer lo hecho; el nuevo trabajo vuelve a correr.
    marca = marcaRegistro(page);
    await aviso.getByRole('button', { name: 'Reanudar' }).click();
    await expect.poll(async () => (await trabajos(page, wid, 'obras_con_proyecto')).length,
      { timeout: 60_000, message: 'el trabajo reanudado' }).toBe(2);
    await expect(enCurso).toBeVisible({ timeout: 60_000 });
    await guionConectado(page, 'falso_obras_pf.py', marca);
    await enCurso.getByRole('button', { name: 'Cancelar' }).click();
    await canceladoPorFichero(page, await esperarTrabajo(page, wid, 'obras_con_proyecto', 180_000));
    await cerrarResumen(page);

    // OBRAS_ROTAS: DIgSILENT rechaza las obras; el error llega con su alimentador, sin traza.
    await vincular(page, wid, 'OBRAS_ROTAS');
    ({ dos } = await elegirProyecto(page, 'OBRAS_ROTAS', ['A1']));
    await calibrarA1(page, wid, dos);
    bloque = bloqueEstadoActual(page);
    const antes = await contar(page, wid, 'obras_con_proyecto');
    await bloque.getByRole('button', { name: 'Corregir el estado actual en «Con proyecto»' }).click();
    expect((await esperarTrabajo(page, wid, 'obras_con_proyecto', 180_000, antes)).status).toBe('failed');
    await cerrarResumen(page);
    const fallo = paso(page, '3 · Integración de nuevas').locator('[data-aviso-trabajo="obras_con_proyecto"]')
      .filter({ hasText: 'Trabajo fallido' }).first();
    await expect(fallo).toContainText('no tiene ElmFeeder con cabecera en el proyecto OBRAS_ROTAS');
    expect(await fallo.innerText()).not.toMatch(/Traceback|Error 500|Internal Server Error|undefined|\[object Object\]/);
    await captura(page, FLUJO, '4_error_explicado');
    await revisarAxe(page, FLUJO, '4_error_explicado', testInfo);
    sinRedNiErrores(externas, sinErroresHttpEsperados(errores));
  });

test('F14 agente en sombra: propone junto a la regla actual, sin aplicar, y el operador confirma',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(420_000);
    await vincular(page, wid, 'E2E_SINT');
    const { dos } = await elegirProyecto(page, 'E2E_SINT', ['A1']);
    await calibrarA1(page, wid, dos);
    // La red capturada de A1 y la política instalada (114:RF-55), como las dejaría la calibración y el ciclo.
    await enviar(page, '/__sim/agente', { wid, project: 'E2E_SINT', feeder: 'A1' });
    // La tarjeta lee la red guardada al abrirse: se vuelve a abrir el proyecto, ya calibrado.
    await page.reload();
    await elegirProyecto(page, 'E2E_SINT', ['A1']);
    const agente = bloqueEstadoActual(page).locator('.card').filter({ has: page.getByRole('button', { name: 'Pedir propuesta del agente' }) });
    // 114:RF-97: la ficticia no da banco para 10 kV: la tarjeta lo pide y no deja pedir la propuesta sin él.
    const pedir = agente.getByRole('button', { name: 'Pedir propuesta del agente' });
    const banco = agente.getByRole('spinbutton', { name: 'Banco (kvar)' });
    await expect(banco).toBeVisible();
    await expect(pedir).toBeDisabled();
    await banco.fill('300');
    await pedir.click();
    const hecho = await esperarTrabajo(page, wid, 'agente_sombra', 180_000);
    expect(hecho.status, JSON.stringify(hecho.error)).toBe('done');
    await cerrarResumen(page);
    await expect(agente).toContainText('Regla actual:');
    await captura(page, FLUJO, '5_propuesta');
    await revisarAxe(page, FLUJO, '5_propuesta', testInfo);
    // Confirmar solo enseña al agente: no lanza ningún trabajo de obras.
    // La red de juguete pide dos bancos: dos decisiones, y confirmar una deja la otra por decidir.
    const botones = agente.getByRole('button', { name: 'Confirmar' });
    const pendientes = await botones.count();
    if (pendientes) {
      await botones.first().click();
      await expect(botones).toHaveCount(pendientes - 1);
    } else {
      await expect(agente).toContainText('El agente no propone cambios.');
    }
    expect(await trabajos(page, wid, 'obras_aplicar')).toHaveLength(0);
    sinRedNiErrores(externas, errores);
  });
