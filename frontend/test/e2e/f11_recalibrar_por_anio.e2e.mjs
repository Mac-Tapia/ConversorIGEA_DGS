/**
 * F11 «Recalibrar por año» (086:RF-159 a RF-163; usuario, 05-12: «la nueva recalibración se debe hacer desde la web, con
 * los nuevos pronósticos máximos en cada año y con sus pronósticos de clientes fijos»). Sin DIgSILENT: el inventario de
 * proyectos y la proyección de la 030 se dan hechos, como F03; lo que se comprueba es la página y lo que envía.
 * 1. Sin proyección: el aviso y el botón para generarla.
 * 2. Con proyección: la tabla por alimentador y año, el detalle de fijas y SED al desplegar, y los selectores.
 * 3. La tasa manual (086:RF-164 a RF-166): vacía va el modelo; en % se guarda en fracción, la fila dice «manual» y un
 *    botón vuelve al modelo; un 422 se ve junto al campo; el resumen cuenta modelo y manual.
 * 4. «Recalibrar» envía el cuerpo del contrato (años, casos y alimentadores elegidos).
 */
import { test, expect, captura, comprobar_sin_citas, revisarAxe, sinRedNiErrores } from './comun.mjs';

const FLUJO = 'F11_recalibrar_por_anio';
const INVENTARIO = { folder: 'ConverterSmartGrid', projects: [{ name: 'P1', path: 'Prueba/P1', feeders: ['VA101', 'VA202'] }] };
const PROYECCION = {
  anio_base: 2026, anios: [2026, 2027, 2028], periodo_corto: [2027, 2028], aceptada: true, medicion: null,
  estudio: 'corto_plazo', norma: 'Norma del corto plazo', aviso: null,
  alimentadores: {
    VA101: { maximas_kw: { 2026: 1000, 2027: 1040, 2028: 1082 }, origen: 'aceptada', aviso: null,
      fijas: { 'CLIENTE A': { p_kw: { 2026: 200, 2027: 210, 2028: 220 }, origen: 'tasa_perfil' } },
      sed_actualizadas: { S001: { p_kw: { 2026: 50, 2027: 52, 2028: 54 } } } },
    VA202: { maximas_kw: { 2026: 800, 2027: 820, 2028: 841 }, origen: 'tasa_perfil', aviso: 'Sin medición de 2025.',
      historico_solido: false, motivo_historico: 'Un año de medición.' },
  },
  modelo: { nombre: 'TFT', validados: 3, total: 5 },
};

test('F11 recalibrar por año: sin proyección avisa; con ella, tabla, detalle, selectores y el cuerpo del contrato',
  async ({ web: page, externas, errores }, testInfo) => {
    await page.route('**/powerfactory/projects', (r) => (r.request().method() === 'GET' ? r.fulfill({ json: INVENTARIO }) : r.continue()));
    let conProyeccion = false;
    await page.route('**/api/demanda/proyeccion?*', (r) => (conProyeccion
      ? r.fulfill({ json: PROYECCION })
      : r.fulfill({ status: 404, json: { detail: 'No hay proyección de Prueba/P1.' } })));
    const enviados = [];
    await page.route('**/api/demanda/recalibrar-anios', (r) => {
      enviados.push(r.request().postDataJSON());
      return r.fulfill({ status: 400, json: { detail: 'Prueba: no se encola.' } });
    });
    // Las tasas de la 031: lo guardado vuelve en la siguiente lectura; fuera de rango, 422 con su motivo. La respuesta,
    // con la forma real (TasasDemandaRespuesta): lo guardado en «tasas» y el origen de cada calibrado en «alimentadores»,
    // que no es una tasa (086:RF-164: leerlo como tal marcaba «manual» a todos).
    const tasas = { alimentadores: {}, clientes: {} };
    const respuesta = () => ({ project: 'Prueba/P1', periodo: 2, tasa_perfil: 0.02,
      tasas: { ...tasas, autor: '', fecha: '2026-12-06T10:00:00' },
      alimentadores: Object.fromEntries(['VA101', 'VA202'].map((f) => [f, { origen: f in tasas.alimentadores ? 'manual' : 'perfil',
        aviso: '', historico_solido: f !== 'VA101', motivo: '', tasa_manual: tasas.alimentadores[f] ?? null }])) });
    const puestos = [];
    await page.route('**/api/demanda/tasas*', (r) => {
      if (r.request().method() === 'GET') return r.fulfill({ json: respuesta() });
      const cuerpo = r.request().postDataJSON();
      puestos.push(cuerpo);
      const v = Object.values(cuerpo.alimentadores ?? {})[0];
      if (v != null && (v < -0.2 || v > 0.5)) return r.fulfill({ status: 422, json: { detail: 'Fuera de -20 % a +50 %.' } });
      for (const [k, x] of Object.entries(cuerpo.alimentadores ?? {})) { if (x == null) delete tasas.alimentadores[k]; else tasas.alimentadores[k] = x; }
      return r.fulfill({ json: respuesta() });
    });
    await page.reload({ waitUntil: 'networkidle' });
    const panel = () => page.locator('[role="tabpanel"]:not([hidden])');
    await page.getByRole('tab', { name: 'Cargas en DIgSILENT', exact: true }).click();
    await panel().getByLabel(/^Proyecto \(/).selectOption('Prueba/P1');
    await panel().getByRole('button', { name: 'VA101' }).click();
    const seccion = panel().getByLabel('Recalibrar por año');
    await expect(seccion).toBeVisible();

    // 1. Sin proyección.
    await expect(seccion.getByText(/Sin proyección/)).toBeVisible();
    await expect(seccion.getByRole('button', { name: 'Generar la proyección' })).toBeVisible();
    await captura(page, FLUJO, '1_sin_proyeccion');

    // 2. Con proyección: otro proyecto y vuelta, para que la sección la lea de nuevo.
    conProyeccion = true;
    await page.reload({ waitUntil: 'networkidle' });
    await page.getByRole('tab', { name: 'Cargas en DIgSILENT', exact: true }).click();
    await panel().getByLabel(/^Proyecto \(/).selectOption('Prueba/P1');
    await expect(seccion.getByRole('columnheader', { name: '2026 (medida)' })).toBeVisible();
    await expect(seccion.getByRole('cell', { name: 'tasa del perfil' }).first()).toBeVisible();
    await expect(seccion.getByRole('cell', { name: 'Sin medición de 2025.', exact: true })).toBeVisible();
    await seccion.getByRole('button', { name: /VA101/ }).click();
    await expect(seccion.getByRole('cell', { name: 'CLIENTE A', exact: true })).toBeVisible();
    await expect(seccion.getByRole('cell', { name: 'SED S001', exact: true })).toBeVisible();
    await comprobar_sin_citas(page, seccion);
    await captura(page, FLUJO, '2_tabla_y_detalle');
    await revisarAxe(page, FLUJO, '2_tabla_y_detalle', testInfo);

    // 3. La tasa manual: la del modelo por defecto; VA202 (sin histórico sólido) la sugiere sin rellenarla.
    await expect(seccion.getByText('Modelo TFT · aceptada', { exact: true })).toBeVisible();
    await expect(seccion.getByText('Norma del corto plazo')).toBeVisible();
    await expect(seccion.getByLabel('Estudio')).toHaveValue('corto_plazo');
    const campo = seccion.getByLabel('Tasa manual de VA202 (%)');
    await expect(campo).toHaveValue('');
    await expect(seccion.getByText('2 alimentadores con el modelo', { exact: false })).toBeVisible();
    await campo.fill('80');
    await campo.press('Enter');
    await expect(seccion.getByRole('alert')).toContainText('Fuera de -20 % a +50 %.');
    await campo.fill('3,5');
    await campo.press('Enter');
    await expect.poll(() => puestos.at(-1)?.alimentadores?.VA202).toBe(0.035);
    await expect(seccion.getByText('1 con tasa manual', { exact: false })).toBeVisible();
    await expect(seccion.getByRole('button', { name: 'Modelo' })).toBeVisible();
    await captura(page, FLUJO, '3_tasa_manual');
    await seccion.getByRole('button', { name: 'Modelo' }).click();
    await expect.poll(() => puestos.at(-1)?.alimentadores?.VA202).toBeNull();
    await expect(campo).toHaveValue('');

    // 4. Algunos años, casos y alimentadores; el botón envía el cuerpo del contrato.
    await seccion.getByRole('checkbox', { name: '2028' }).uncheck();
    await seccion.getByRole('checkbox', { name: '«Con proyecto»' }).uncheck();
    await seccion.getByRole('checkbox', { name: 'VA202' }).uncheck();
    await seccion.getByRole('button', { name: 'Recalibrar', exact: true }).click();
    await expect.poll(() => enviados.length, { message: 'se envió la recalibración por año' }).toBe(1);
    expect(enviados[0]).toMatchObject({ project: 'Prueba/P1', estudio: 'corto_plazo', anios: [2027], casos: ['sin_proyecto', 'cargas_nuevas'],
      alimentadores: ['VA101'] });
    await captura(page, FLUJO, '4_enviado');
    // Los 404, 400 y 422 los da a propósito este recorrido (sin proyección, no encolar y la tasa fuera de rango).
    sinRedNiErrores(externas, errores.filter((e) => !/status of (400|404|422)\b/.test(String(e))));
  });
