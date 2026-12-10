/**
 * F17 Estudio VNR de punta a punta (108 T67; 108:RF-61 a RF-67, RF-74): en un navegador real, sobre un paquete VNR-GIS
 * sintético cargado por «Entrada de datos» y un SICODI sintético (zip con Instalacion.txt), el operador abre «Estudio
 * VNR» y ve la secuencia de la Guía con el estado de cada paso, el corte y el plazo del año de remisión, la red del
 * espacio sin pedirla; sube el SICODI con su resolución; el estudio pide el sector del SICODI nombrando el del
 * inventario y los del libro (RF-63) y, elegido, entrega los cuatro formatos, la validación previa, la comparación con
 * el VNR vigente y la fuente del inventario. Al volver a abrir la pestaña, la moneda y el SICODI de la empresa ya vienen
 * puestos; el estudio del año siguiente determina las altas y bajas frente al inventario archivado del corte anterior.
 * Datos inventados; axe en cada estado; las salidas se descargan.
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { captura, carpetaDe, revisarAxe, sinRedNiErrores } from './comun.mjs';
import { test, expect, cerrarResumen, contar, descargar, esperarTrabajo, leer, sinErroresHttpEsperados }
  from './pf_simulado.mjs';
import { ALIMENTADORES, capaTramos, zip } from './vnr_sintetico.mjs';

const FLUJO = 'F17_estudio_vnr';
const SECTOR = 'ST2';
const RESOLUCION = 'RES-SINT-001';
const CABECERA = ['SECTOR TIPICO', 'GRUPO', 'FAMILIA', 'COD COSTINVER', 'COD TEN NOMI', 'DSC TEN NOMI', 'COD SECUNDARIO',
  'DSC SECUNDARIO', 'NOMBRE', 'COSTO MAT', 'COSTO STOCK', 'COSTO MO', 'COSTO TRANS', 'COSTO OBRA',
  'COSTO GASTOS GNRAL', 'COSTO INGENIERIA', 'COSTO INTERCALARIO', 'TOTAL'];

/** Un SICODI sintético con la forma del zip público (Instalacion.txt separado por tabuladores); costos inventados. */
function escribirSicodi(ruta) {
  const filas = [CABECERA.join('\t')];
  // El aluminio desnudo de 95 mm² al que la Guía adapta el cobre protegido de 50 mm² del paquete, en 10 kV («D») y
  // estructura «C»; y una fila de otro código, que el estudio no pide.
  for (const [codigo, letra, estructura] of [['AA09503', 'D', 'C'], ['XS0001', 'G', 'E_SINT']]) {
    filas.push([SECTOR, 'G1', 'RED MT SINTETICA', codigo, letra, 'TENSION SINT', estructura, 'ESTRUCTURA SINT',
      `NOMBRE ${codigo}`, ...Array(8).fill('1.0'), '1500.0'].join('\t'));
  }
  writeFileSync(ruta, zip({ 'sicodi/Instalacion.txt': filas.join('\n') }));
  return ruta;
}

/**
 * El paquete de F01 con un código de red que el Anexo 2 de la Guía sabe leer (cobre protegido de 50 mm², tres
 * conductores, en 10 kV): con «AA120» los cuatro tramos quedaban como huecos y el estudio valía 0.
 */
function escribirPaquete(ruta) {
  const capa = capaTramos();
  for (const f of capa.features) f.properties.CODNORMA = 'CP05003D';
  writeFileSync(ruta, zip({ 'capas/Tramo_MT.geojson': JSON.stringify(capa) }));
  return ruta;
}

/** La casilla de un campo de la pestaña por el texto de su rótulo. */
const campo = (vnr, rotulo) => vnr.locator('.field').filter({ has: vnr.page().locator('span', { hasText: rotulo }) }).first();

async function cargarPaquete(page, ruta) {
  await page.getByRole('radio', { name: 'VNR-GIS' }).click();
  const casilla = page.locator('.slot').filter({ hasText: 'Paquete o base VNR-GIS' });
  await casilla.locator('input[type="file"]').setInputFiles(ruta);
  await expect(page.getByText(/Paquete VNR-GIS listo/)).toBeVisible({ timeout: 60_000 });
  await page.getByRole('button', { name: 'Cargar / listar alimentadores' }).click();
  const resumen = page.getByRole('dialog').filter({ hasText: 'Alimentadores leídos' });
  await expect(resumen).toBeVisible({ timeout: 120_000 });
  await page.keyboard.press('Escape');
  await expect(resumen).toBeHidden();
}

async function abrirPestana(page) {
  await page.getByRole('tab', { name: /^Estudio VNR/ }).click();
  const vnr = page.locator('.estudio-vnr');
  await expect(vnr).toBeVisible({ timeout: 30_000 });
  return vnr;
}

async function calcular(page, wid, vnr) {
  const antes = await contar(page, wid, 'vnr_estudio');
  const boton = vnr.getByRole('button', { name: 'Calcular el VNR' });
  await expect(boton).toBeEnabled();
  await boton.click();
  const job = await esperarTrabajo(page, wid, 'vnr_estudio', 300_000, antes);
  await cerrarResumen(page);
  return job;
}

test('F17 Estudio VNR: secuencia, año de remisión, selectores, formatos, validación, altas y bajas, comparación y fuente',
  async ({ pf: { page, wid }, externas, errores }, testInfo) => {
    test.setTimeout(600_000);
    const carpeta = testInfo.outputPath('entradas');
    mkdirSync(carpeta, { recursive: true });
    await cargarPaquete(page, escribirPaquete(join(carpeta, 'VNR_sintetico.zip')));
    const sicodi = escribirSicodi(join(carpeta, 'sicodi_sintetico.zip'));

    // 1. RF-61: la secuencia de la Guía con su numeral y su estado, la misma que da el servidor para el espacio.
    let vnr = await abrirPestana(page);
    const anioRem = vnr.getByRole('spinbutton', { name: 'Año de remisión' });
    await anioRem.fill('2026');
    const proc = await leer(page, `/api/workspaces/${wid}/vnr/procedimiento?anio_remision=2026`);
    const pasos = vnr.getByRole('list', { name: 'Secuencia de la Guía del VNR' }).getByRole('listitem');
    await expect(pasos).toHaveCount(proc.secuencia.length);
    const ESTADO = { hecho: 'Hecho', falta: 'Falta', hueco: 'Hueco', regulador: 'Osinergmin' };
    for (const [i, p] of proc.secuencia.entries()) {
      await expect(pasos.nth(i)).toContainText(p.paso);
      await expect(pasos.nth(i)).toContainText(ESTADO[p.estado] ?? p.estado);
      for (const c of p.citas) await expect(pasos.nth(i)).toContainText(c);
    }
    expect(proc.secuencia[0].estado, 'con la red cargada, el primer paso está hecho').toBe('hecho');

    // 2. RF-62: el año de remisión fija el corte (31-12 del anterior) y el plazo (último día hábil de febrero).
    await expect(vnr).toContainText(`Corte ${proc.calendario.corte} · plazo ${proc.calendario.limite}`);
    expect(proc.calendario.corte).toBe('2025-12-31');
    await anioRem.fill('2027');
    const proc27 = await leer(page, `/api/workspaces/${wid}/vnr/procedimiento?anio_remision=2027`);
    await expect(vnr).toContainText(`Corte ${proc27.calendario.corte} · plazo ${proc27.calendario.limite}`);
    await anioRem.fill('2026');
    await expect(vnr).toContainText(`Corte ${proc.calendario.corte}`);

    // 3. RF-63: la red del espacio, sin pedirla. El SICODI se sube con su resolución, y la moneda se escribe la primera vez.
    await expect(vnr).toContainText(`Red del espacio (${ALIMENTADORES.length} alimentadores)`);
    await campo(vnr, 'SICODI').locator('input[type="file"]').setInputFiles(sicodi);
    const resolucion = vnr.getByRole('textbox', { name: 'Resolución del SICODI' });
    await expect(resolucion).toBeVisible();
    await expect(vnr.getByRole('button', { name: 'Calcular el VNR' })).toBeDisabled();
    await resolucion.fill(RESOLUCION);
    await vnr.getByRole('textbox', { name: 'Moneda' }).fill('USD');
    await captura(page, FLUJO, '1_entradas');
    await revisarAxe(page, FLUJO, '1_entradas', testInfo);

    // 4. RF-63: el inventario no declara un sector del SICODI: el estudio lo pide, nombrando los del inventario y los del
    // libro; el selector ofrece entonces los del SICODI.
    const fallido = await calcular(page, wid, vnr);
    expect(fallido.status).toBe('failed');
    const motivo = String(fallido.error?.message ?? fallido.error);
    expect(motivo).toContain('elija el sector típico del SICODI');
    expect(motivo).toContain(SECTOR);
    const aviso = vnr.locator('[data-aviso-trabajo="vnr_estudio"]').first();
    await expect(aviso).toContainText('elija el sector típico del SICODI');
    expect(await aviso.innerText()).not.toMatch(/Traceback|Error 500|Internal Server Error|undefined|\[object Object\]/);
    const sectorSicodi = vnr.getByRole('combobox', { name: 'Sector del SICODI' });
    await expect(sectorSicodi.locator('option', { hasText: SECTOR })).toHaveCount(1, { timeout: 30_000 });
    await sectorSicodi.selectOption(SECTOR);
    await captura(page, FLUJO, '2_sector_pedido');

    // 5. RF-66, RF-64, RF-67, RF-74: el resultado con los cuatro formatos, la validación, la comparación y la fuente.
    const primero = await calcular(page, wid, vnr);
    expect(primero.status, JSON.stringify(primero.error)).toBe('done');
    const res = await leer(page, `/api/workspaces/${wid}/vnr/estudio`);
    const resultado = vnr.getByRole('region', { name: 'Resultado del estudio VNR' });
    // Los cuatro tramos adaptados y valorizados con el SICODI: un VNR completo y mayor que cero.
    expect([res.tramos_mt, res.completo, res.vnr_total > 0], JSON.stringify(res.partidas_sin_costo)).toEqual([4, true, true]);
    await expect(resultado).not.toContainText('(incompleto)');
    await expect(resultado).toContainText(`USD · sector ${SECTOR}`);
    await expect(resultado).toContainText(`al ${res.calendario.corte}`);
    await expect(resultado).toContainText('Formatos: A1, B1, C1, D1');
    expect(Object.keys(res.formatos)).toEqual(['A1', 'B1', 'C1', 'D1']);
    await expect(resultado).toContainText(`Validación previa: ${res.validacion.incidencias} incidencias`);
    await expect(resultado).toContainText(`Inventario: ${res.fuente_inventario.origen}`);
    expect(res.fuente_inventario.origen).toBe('red convertida para el simulador');
    const comparacion = String(res.comparacion_vigente.resumen ?? res.comparacion_vigente.aviso ?? '');
    expect(comparacion, 'el estudio dice cómo se compara con el VNR vigente').toBeTruthy();
    await expect(resultado).toContainText(comparacion);
    await expect(resultado.getByRole('button', { name: /^Guardar .* en una carpeta$/ }).first()).toBeVisible();
    await descargar(page, wid, res.libro);
    await captura(page, FLUJO, '3_resultado');
    await revisarAxe(page, FLUJO, '3_resultado', testInfo);

    // 6. RF-63: al volver, la moneda del primer estudio y el SICODI de la empresa (con su resolución) ya vienen puestos.
    await page.reload();
    await expect(page.locator('.ws-id span[title]')).toHaveAttribute('title', wid, { timeout: 30_000 });
    await cerrarResumen(page);
    vnr = await abrirPestana(page);
    await expect(vnr.getByRole('textbox', { name: 'Moneda' })).toHaveValue('USD', { timeout: 30_000 });
    await expect(vnr.getByRole('combobox', { name: 'SICODI: de la empresa' })).toContainText(RESOLUCION);
    await expect(vnr.getByRole('textbox', { name: 'Resolución del SICODI' })).toHaveCount(0);

    // 7. RF-65: el estudio del año siguiente toma el inventario archivado del corte anterior y determina altas y bajas.
    await vnr.getByRole('spinbutton', { name: 'Año de remisión' }).fill('2027');
    await vnr.getByRole('combobox', { name: 'Sector del SICODI' }).selectOption(SECTOR);
    const segundo = await calcular(page, wid, vnr);
    expect(segundo.status, JSON.stringify(segundo.error)).toBe('done');
    const res2 = await leer(page, `/api/workspaces/${wid}/vnr/estudio`);
    expect(res2.altas_bajas?.origen).toContain(`corte ${res.calendario.corte}`);
    const resultado2 = vnr.getByRole('region', { name: 'Resultado del estudio VNR' });
    await expect(resultado2).toContainText(
      `Altas ${res2.altas_bajas.altas} · bajas ${res2.altas_bajas.bajas} · modificadas ${res2.altas_bajas.modificadas}`);
    await expect(resultado2).toContainText(`al ${res2.calendario.corte}`);
    await descargar(page, wid, res2.libro_altas_bajas);
    await captura(page, FLUJO, '4_altas_bajas');
    await revisarAxe(page, FLUJO, '4_altas_bajas', testInfo);
    writeFileSync(join(carpetaDe(FLUJO), 'resultado.json'), JSON.stringify({ primero: res, segundo: res2 }, null, 1));
    sinRedNiErrores(externas, sinErroresHttpEsperados(errores));
  });
