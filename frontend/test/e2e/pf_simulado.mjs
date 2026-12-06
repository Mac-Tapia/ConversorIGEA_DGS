/**
 * Base de los recorridos por módulo f11 a f16 (L7, 002:RF-46): la web con DIgSILENT simulado
 * (tests/e2e_web_pf_simulado.py, su propio puerto y su temporal), con la misma guarda que comun.mjs: sin red, sin errores
 * de la página y axe en cada estado. Nada de DIgSILENT real: el guion falso contesta como sus guiones y tres proyectos
 * simulados dan los tres caminos del operador: E2E_SINT (bien), LENTO (espera a que lo cancelen) y FALLA (error explicado).
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { test as base, expect } from '@playwright/test';
import { carpetaPfE2E, puertoPfE2E } from './entorno.mjs';

export const ORIGEN = `http://127.0.0.1:${puertoPfE2E()}`;
const LOCALES = new Set(['127.0.0.1', 'localhost', '[::1]']);

function token() {
  const ruta = join(carpetaPfE2E(), 'sesiones', `${puertoPfE2E()}.json`);
  return JSON.parse(readFileSync(ruta, 'utf8')).token;
}

// 086:RF-183, RF-184: el registro de un trabajo se borra al terminar (/api/jobs/{id}/registro vacío), así que el que
// paró por su fichero se comprueba con las líneas que la web mandó a la página por el WebSocket del espacio, como las
// vio el operador en «Registro».
const registros = new WeakMap();

export const test = base.extend({
  externas: async ({ context }, use) => {
    const cortadas = [];
    await context.route('**/*', (ruta) => {
      const url = new URL(ruta.request().url());
      if (['data:', 'blob:'].includes(url.protocol) || LOCALES.has(url.hostname)) return ruta.continue();
      cortadas.push(url.href);
      return ruta.abort('internetdisconnected');
    });
    await use(cortadas);
  },
  errores: async ({ page }, use) => {
    const lista = [];
    page.on('pageerror', (e) => lista.push(`pageerror: ${e.message}`));
    page.on('console', (m) => { if (m.type() === 'error') lista.push(`console: ${m.text()}`); });
    await use(lista);
  },
  /** Un espacio nuevo en la web con DIgSILENT simulado, abierto en el navegador: { page, wid }. */
  pf: async ({ page, externas, errores }, use) => {
    void externas; void errores;
    const lineas = [];
    registros.set(page, lineas);
    page.on('websocket', (ws) => ws.on('framereceived', ({ payload }) => {
      try {
        for (const ev of [].concat(JSON.parse(String(payload)))) {
          if (ev?.data?.job && typeof ev.data.text === 'string') lineas.push({ job: ev.data.job, text: ev.data.text });
        }
      } catch { /* un latido o un mensaje que no es JSON */ }
    }));
    await page.goto(`${ORIGEN}/?acceso=${encodeURIComponent(token())}`);
    await expect(page.getByRole('heading', { name: 'ConverterSmartGrid', level: 1 })).toBeVisible({ timeout: 60_000 });
    const wid = (await enviar(page, '/api/workspaces')).id;
    await page.goto(`${ORIGEN}/?espacio=${wid}`);
    await expect(page.locator('.ws-id span[title]')).toHaveAttribute('title', wid, { timeout: 30_000 });
    await cerrarResumen(page);
    await use({ page, wid });
    // Un recorrido que cae a mitad deja su trabajo en un carril: se cancela, para que el siguiente no lo encuentre ocupado.
    const vivos = ((await leer(page, `/api/workspaces/${wid}`)).jobs ?? [])
      .filter((j) => ['queued', 'running'].includes(j.status));
    for (const j of vivos) await page.request.post(`${ORIGEN}/api/jobs/${j.id}/cancel`, { headers: { Origin: ORIGEN } });
    if (vivos.length) {
      await expect.poll(async () => ((await leer(page, `/api/workspaces/${wid}`)).jobs ?? [])
        .filter((j) => ['queued', 'running'].includes(j.status)).length, { timeout: 150_000 }).toBe(0);
    }
  },
});

export { expect };

/** Como la web: lo que cambia algo lleva su Origin (sin él, 403); si falla, se dice con su cuerpo. */
export async function enviar(page, ruta, datos) {
  const r = await page.request.post(`${ORIGEN}${ruta}`, { headers: { Origin: ORIGEN }, ...(datos ? { data: datos } : {}) });
  expect(r.ok(), `POST ${ruta}: ${r.status()} ${await r.text()}`).toBeTruthy();
  return r.json();
}

export async function leer(page, ruta) {
  // Una lectura que se corta a mitad (ECONNRESET, o un cuerpo que llega truncado al cerrarse una conexión vieja en
  // Windows) se repite: es una lectura, no cambia nada, y el corte no es de la web.
  for (let intento = 1; ; intento += 1) {
    try {
      const r = await page.request.get(`${ORIGEN}${ruta}`);
      expect(r.ok(), `GET ${ruta}: ${r.status()}`).toBeTruthy();
      return JSON.parse(await r.text());
    } catch (e) {
      if (intento >= 3 || !/ECONNRESET|socket hang up|JSON/.test(String(e))) throw e;
    }
  }
}

/** Lo que dejaría importar y aceptar el proyecto en DIgSILENT: su vínculo con el «Caso base» verificado. */
export async function vincular(page, wid, project = 'E2E_SINT', feeders = undefined) {
  return enviar(page, '/__sim/vincular', { wid, project, ...(feeders ? { feeders } : {}) });
}

/** Cierra el resumen de un trabajo largo si se abrió al terminar (Escape, como el operador). */
export async function cerrarResumen(page) {
  const abierto = page.locator('dialog[open]');
  await abierto.first().waitFor({ state: 'visible', timeout: 3_000 }).catch(() => undefined);
  if (await abierto.count()) {
    await page.keyboard.press('Escape');
    await expect(abierto).toHaveCount(0);
  }
}

/** El paso de «Cargas en DIgSILENT» cuyo título empieza por ``titulo`` («1 · Proyecto», «2 · Alimentadores»…). */
export function paso(page, titulo) {
  return page.locator('.step-box').filter({ has: page.getByRole('heading', { level: 3, name: new RegExp(`^${titulo}`) }) });
}

/**
 * Abre «Cargas en DIgSILENT», lee los proyectos del DIgSILENT simulado, elige ``project`` y marca ``feeders`` en el
 * paso 2, como el operador.
 */
export async function elegirProyecto(page, project, feeders) {
  await page.getByRole('tab', { name: 'Cargas en DIgSILENT' }).click();
  const uno = paso(page, '1 · Proyecto de DIgSILENT');
  await uno.getByRole('button', { name: /leer proyectos/i }).click();
  const selector = uno.getByLabel(/^Proyecto \(/);
  await expect(selector.locator('option', { hasText: project })).toHaveCount(1, { timeout: 60_000 });
  await cerrarResumen(page);
  await selector.selectOption({ label: `${project} (${(await opcion(selector, project))})` });
  const dos = paso(page, '2 · Alimentadores y calibración');
  // El espacio recuerda los marcados de antes (072:RF-45): se parte de ninguno, como el operador que elige otros.
  const ninguno = dos.getByRole('button', { name: 'Ninguno', exact: true });
  await expect(ninguno).toBeVisible({ timeout: 30_000 });
  if (await ninguno.isEnabled()) await ninguno.click();
  await expect(dos.getByText(/^0 de \d+ marcados?$/)).toBeVisible();
  for (const f of feeders) await dos.getByRole('button', { name: f, exact: true }).click();
  await expect(dos.getByText(new RegExp(`^${feeders.length} de \\d+ marcados?$`))).toBeVisible();
  return { uno, dos };
}

async function opcion(selector, project) {
  const texto = await selector.locator('option', { hasText: project }).innerText();
  return texto.slice(texto.lastIndexOf('(') + 1, texto.lastIndexOf(')'));
}

/** El trabajo en curso de la barra de trabajos con ese título, y su botón «Cancelar». */
export function trabajoEnCurso(page, titulo) {
  return page.locator('.jobbar .job').filter({ hasText: titulo });
}

/** Los trabajos del espacio de un tipo, del servidor (para comprobar su estado final sin adivinar en la pantalla). */
export async function trabajos(page, wid, kind) {
  // Los últimos 20 del espacio, en orden, como los recibe la web al abrirlo.
  return ((await leer(page, `/api/workspaces/${wid}`)).jobs ?? []).filter((j) => j.kind === kind);
}

/** Cuántos trabajos de ``kind`` tiene ya el espacio: lo que se pasa a ``esperarTrabajo`` antes de lanzar otro igual. */
export async function contar(page, wid, kind) {
  return (await trabajos(page, wid, kind)).length;
}

/**
 * Espera a que el último trabajo de ``kind`` termine y devuelve su estado final. Con ``antes`` (lo que dio ``contar``
 * antes de lanzarlo), espera a que exista uno nuevo: si no, el anterior del mismo tipo ya terminado pasaría por este.
 */
export async function esperarTrabajo(page, wid, kind, timeout = 120_000, antes = 0) {
  let ultimo;
  await expect.poll(async () => {
    const xs = await trabajos(page, wid, kind);
    ultimo = xs[xs.length - 1];
    if (xs.length <= antes) return 'en curso';
    return ultimo && !['queued', 'running'].includes(ultimo.status) ? ultimo.status : 'en curso';
  }, { timeout, message: `el trabajo ${kind} no terminó` }).not.toBe('en curso');
  return ultimo;
}

/** Cuántas líneas del Registro llegaron ya a la página: la marca desde la que mira ``guionConectado``. */
export function marcaRegistro(page) {
  return (registros.get(page) ?? []).length;
}

/**
 * Espera a que el guion ``guion`` (su orden «$ … guion») conecte con DIgSILENT después de ``desde``. Hasta entonces la
 * web lo cancela matándolo, a propósito: un guion colgado en la conexión no vería nunca su fichero (jobs.run_process).
 * Así que un recorrido que quiere ver la parada por el fichero cancela solo con el guion ya conectado, como el operador
 * que cancela a mitad de un alimentador.
 */
export async function guionConectado(page, guion, desde = 0) {
  await expect.poll(() => {
    const lineas = (registros.get(page) ?? []).slice(desde).map((l) => l.text);
    const orden = lineas.findLastIndex((t) => t.startsWith('$ ') && t.includes(guion));
    return orden >= 0 && lineas.slice(orden + 1).some((t) => t.includes('Conectado a DIgSILENT'));
  }, { message: `el guion ${guion} conectó con DIgSILENT`, timeout: 120_000 }).toBe(true);
}

/**
 * 086:RF-183, RF-184: el trabajo cancelado paró por el fichero de cancelación de su guion, no porque la web lo matara:
 * la web avisó con el fichero y el guion (el doble de DIgSILENT) lo vio y paró entre dos pasos, según su registro.
 */
export async function canceladoPorFichero(page, job) {
  expect(job.status).toBe('cancelled');
  const texto = () => (registros.get(page) ?? []).filter((l) => l.job === job.id).map((l) => l.text).join('\n');
  await expect.poll(texto, { message: 'la web avisó al guion con su fichero', timeout: 15_000 }).toContain('Cancelación pedida');
  await expect.poll(texto, { message: 'el guion vio el fichero y paró entre dos pasos', timeout: 15_000 })
    .toContain('Visto el fichero de cancelación');
}

/** Descarga una salida del espacio y comprueba que existe y no está vacía; devuelve su contenido. */
export async function descargar(page, wid, rel) {
  const ruta = rel.split('/').map(encodeURIComponent).join('/');
  const r = await page.request.get(`${ORIGEN}/api/workspaces/${wid}/files/${ruta}?download=1`);
  expect(r.status(), `descarga de ${rel}`).toBe(200);
  const cuerpo = await r.body();
  expect(cuerpo.length, `${rel} no está vacío`).toBeGreaterThan(0);
  return cuerpo;
}

/** Sube un libro de 2.1 a su casilla, como el operador (soltar o elegir). */
export async function subirLibro(dos, titulo, ruta) {
  const casilla = dos.locator('div.field').filter({ has: dos.page().locator('span', { hasText: titulo }) }).first();
  await casilla.locator('input[type="file"]:not([webkitdirectory])').setInputFiles(ruta);
  await expect(casilla.locator('strong').first()).toBeVisible({ timeout: 30_000 });
}

/** 2.1 y 2.2: los libros sintéticos del alimentador A1 y su máxima de cabecera, por la pestaña. */
export async function maximaDeA1(page, wid, dos) {
  const libros = await enviar(page, '/__sim/libros', { wid });
  await subirLibro(dos, 'Medidor por alimentador', libros.medidores);
  await subirLibro(dos, 'Medición de cabecera', `${libros.cabecera}/2026/s.xlsx`);
  await cerrarResumen(page);
  await dos.getByRole('button', { name: 'Buscar medidores de A1' }).click();
  await expect(dos.getByRole('button', { name: 'M1', exact: true })).toBeVisible({ timeout: 60_000 });
  const anio = dos.getByLabel('Año de las mediciones');
  if (await anio.count()) await anio.selectOption('2026');
  const antes = await contar(page, wid, 'demanda_cabecera');
  await dos.getByRole('button', { name: /^Buscar la máxima \(1 medidor\)/ }).click();
  expect((await esperarTrabajo(page, wid, 'demanda_cabecera', 120_000, antes)).status).toBe('done');
  await cerrarResumen(page);
}

/** La caja «Ajustar a la máxima en DIgSILENT» de 2.4. */
export const cajaAjuste = (page, dos) => dos.locator('.step-box')
  .filter({ has: page.getByRole('heading', { name: 'Ajustar a la máxima en DIgSILENT' }) });

/** Calibra A1 en «Sin proyecto» por la pestaña (lo que f11 recorre en detalle), para los módulos que van después. */
export async function calibrarA1(page, wid, dos) {
  await maximaDeA1(page, wid, dos);
  const antes = await contar(page, wid, 'ajuste_aplicar');
  await cajaAjuste(page, dos).getByRole('button', { name: /^Ajustar A1 en DIgSILENT/ }).click();
  const hecho = await esperarTrabajo(page, wid, 'ajuste_aplicar', 120_000, antes);
  expect(hecho.status, JSON.stringify(hecho.error)).toBe('done');
  await cerrarResumen(page);
}

/** Las de la API de 4xx son errores esperados de un recorrido que prueba un error: no son fallos de la página. */
export const sinErroresHttpEsperados = (errores) => errores.filter((e) => !/status of 4\d\d/.test(e));
