/**
 * 111 T37 (RF-35, RF-36, RF-38) y T38 (RF-37) — el unifilar de React Flow y ELK en navegador real, sobre el espacio
 * sintético sorteado de `preparar.mjs` (la semilla sale en el registro), en claro y en oscuro:
 *
 * - T37: el esquema de un alimentador se ve (cada barra de la vista, desde su cabecera y con la leyenda de fases); se
 *   elige un elemento con un clic en el esquema y queda resaltado y en el inspector; se pasa a la «Vista simple» con la
 *   misma selección, y se vuelve al esquema.
 * - T38: un alimentador con un tramo monofásico (la fuente sintética da fases variadas: ABC, AB y A) se estudia con el
 *   motor abierto; el servidor corre el flujo desequilibrado y el unifilar enseña la tensión de cada fase de la barra
 *   al final del tramo monofásico y la cargabilidad de su única fase, con la leyenda «Por fase».
 *
 * Las capturas y el resultado del estudio quedan en `output/e2e/<revisión>/111_unifilar/` (fuera de git). axe sin
 * infracciones graves ni críticas; sin red (`sin_red.ts`) y sin citas a la vista.
 */
import AxeBuilder from '@axe-core/playwright';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { comprobar_sin_citas, expect, test, type Locator, type Page } from './sin_red';
import { evidenciaDe } from '../test/e2e/entorno.mjs';

const WCAG = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
const FRONT = resolve(dirname(fileURLToPath(import.meta.url)), '..');

type Tramo = { codigo: string; desde: string; hasta: string; fases: string | null };
type Vista = { alimentador: string; fuente: string; barras: { codigo: string }[]; tramos: Tramo[];
  unifilar: { fuente: string | null; barras: { codigo: string }[] } };
type ValorFase = { fase: string; valor: number; banda: string };
type Capas = { pintable: boolean; motivo?: string; motor: string; motor_texto: string; flujo?: string;
  capas: Record<string, { elementos: { codigo: string; valor: unknown; banda: string; por_fase?: ValorFase[] }[] }> };

function carpeta(proyecto: string): string {
  const dir = join(evidenciaDe(FRONT), '111_unifilar', proyecto);
  mkdirSync(dir, { recursive: true });
  return dir;
}

async function api<T>(page: Page, ruta: string, id = process.env.CSG_E2E_ESPACIO!): Promise<T> {
  const espacio = encodeURIComponent(id);
  const r = await page.request.get(`${process.env.CSG_E2E_BASE}/api/workspaces/${espacio}${ruta}`);
  expect(r.ok(), `${ruta}: ${r.status()}`).toBeTruthy();
  return (await r.json()) as T;
}

async function vistaDe(page: Page, alimentador: string, id?: string): Promise<Vista> {
  const d = await api<{ vistas: Vista[] }>(page, `/plano?${new URLSearchParams({ alimentador })}`, id);
  expect(d.vistas.length, 'la API da la vista del alimentador').toBe(1);
  return d.vistas[0];
}

async function sinInfraccionesGraves(page: Page, estado: string): Promise<void> {
  const r = await new AxeBuilder({ page }).withTags(WCAG).exclude('iframe.map-frame').analyze();
  const graves = r.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')
    .map((v) => `${v.id}: ${v.nodes.map((n) => `${n.target.join(' ')} — ${n.failureSummary}`).join(' | ')}`);
  expect(graves, `axe en «${estado}»`).toEqual([]);
}

/** Abre «Plano de la red» y devuelve su región (cierra antes el diálogo de la conversión que preparó el espacio). */
async function abrirPlano(page: Page, entrada = process.env.CSG_E2E_ENTRADA!): Promise<Locator> {
  await page.goto(entrada, { waitUntil: 'networkidle' });
  const dialogo = page.getByRole('dialog');
  if (await dialogo.isVisible()) {
    await page.keyboard.press('Escape');
    if (await dialogo.isVisible()) await dialogo.getByRole('button', { name: 'Cerrar' }).click();
    await expect(dialogo).toBeHidden();
  }
  await page.getByRole('tablist', { name: 'Módulos' }).getByRole('tab', { name: 'Plano de la red' }).click();
  const seccion = page.getByRole('region', { name: 'Plano de la red' });
  await expect(seccion).toBeVisible();
  return seccion;
}

/** Pasa a la vista «Unifilar» y espera a que ELK disponga el esquema. */
async function abrirUnifilar(seccion: Locator, alimentador: string): Promise<Locator> {
  const boton = seccion.getByRole('group', { name: 'Vista' }).getByRole('button', { name: 'Unifilar', exact: true });
  await boton.click();
  await expect(boton).toHaveAttribute('aria-pressed', 'true');
  const esquema = seccion.getByRole('region', { name: `Unifilar del alimentador ${alimentador}` });
  await expect(esquema.locator('.unifilar-flujo-barra[data-codigo]').first()).toBeVisible({ timeout: 60_000 });
  return esquema;
}

const nodoBarra = (esquema: Locator, codigo: string) => esquema.locator(`.react-flow__node[data-id="b:${codigo}"]`);

test('111 T37 — el unifilar de React Flow se ve, se elige un elemento y se pasa a la vista simple', async ({ page }, info) => {
  test.setTimeout(300_000);
  console.log(`[111 T37] semilla ${process.env.CSG_E2E_SEMILLA} · ${info.project.name}`);
  const dir = carpeta(info.project.name);
  const seccion = await abrirPlano(page);
  const alimentador = await seccion.getByRole('combobox', { name: /^Alimentador\b/ }).inputValue();
  const vista = await vistaDe(page, alimentador);

  // 1. El esquema se ve: cada barra de la vista es un nodo, la cabecera marcada, y la leyenda de las fases.
  const esquema = await abrirUnifilar(seccion, alimentador);
  const codigos = await esquema.locator('.unifilar-flujo-barra[data-codigo]')
    .evaluateAll((els) => els.map((e) => e.getAttribute('data-codigo')));
  expect(new Set(codigos)).toEqual(new Set(vista.barras.map((b) => b.codigo)));
  await expect(esquema.locator(`.unifilar-fuente[data-codigo="${vista.fuente}"]`)).toHaveCount(1);
  await expect(seccion.getByRole('list', { name: 'Fases' })).toContainText('Monofásico');
  await expect(esquema.locator('.react-flow__edge').first()).toBeAttached();
  await page.screenshot({ path: join(dir, 'T37_1_esquema.png'), fullPage: true });
  await sinInfraccionesGraves(page, 'esquema');

  // 2. Se elige una barra con un clic en el esquema: se anuncia, se resalta y la describe el inspector.
  const elegida = vista.barras.map((b) => b.codigo).find((c) => c !== vista.fuente) ?? vista.fuente;
  await nodoBarra(esquema, elegida).click();
  await expect(seccion.getByRole('status').first()).toHaveText(`${elegida} seleccionado.`);
  await expect(esquema.locator(`.unifilar-flujo-barra[data-codigo="${elegida}"]`)).toHaveClass(/unifilar-elegido/);
  await expect(seccion.locator('[aria-label="Elemento seleccionado"]').first()).toContainText(elegida);
  await page.screenshot({ path: join(dir, 'T37_2_elegido.png'), fullPage: true });

  // 3. A la vista simple, con la misma selección; y de vuelta al esquema.
  const herramientas = seccion.getByRole('toolbar', { name: `Unifilar del alimentador ${alimentador}` });
  const simple = herramientas.getByRole('button', { name: 'Vista simple' });
  await simple.click();
  await expect(simple).toHaveAttribute('aria-pressed', 'true');
  const dibujo = seccion.getByRole('img', { name: `Unifilar del alimentador ${alimentador}` });
  await expect(dibujo).toBeVisible();
  await expect(seccion.locator('.react-flow')).toHaveCount(0);
  await expect(dibujo.locator(`circle[data-codigo="${elegida}"]`)).toHaveClass(/unifilar-elegido/);
  await page.screenshot({ path: join(dir, 'T37_3_vista_simple.png'), fullPage: true });
  await sinInfraccionesGraves(page, 'vista simple');

  await herramientas.getByRole('button', { name: 'Esquema' }).click();
  await expect(nodoBarra(esquema, elegida)).toBeVisible({ timeout: 60_000 });
  await expect(esquema.locator(`.unifilar-flujo-barra[data-codigo="${elegida}"]`)).toHaveClass(/unifilar-elegido/);
  await comprobar_sin_citas(page, 'el unifilar');
  writeFileSync(join(dir, 'T37_resultado.json'), JSON.stringify({ semilla: process.env.CSG_E2E_SEMILLA, alimentador,
    barras: codigos.length, elegida, vistas: ['esquema', 'vista simple', 'esquema'] }, null, 1));
});

test('111 T38 — tras el estudio con el motor abierto, el unifilar enseña la tensión de cada fase en un tramo monofásico',
  async ({ page }, info) => {
    test.setTimeout(600_000);
    console.log(`[111 T38] semilla ${process.env.CSG_E2E_SEMILLA} · ${info.project.name}`);
    const dir = carpeta(info.project.name);
    // El espacio de `preparar.mjs` con un alimentador que acaba en un tramo monofásico (ABC, AB y A).
    const espacio = process.env.CSG_E2E_ESPACIO_FASES!;
    expect(espacio, 'preparar.mjs dio el espacio con el tramo monofásico').toBeTruthy();
    const seccion = await abrirPlano(page, process.env.CSG_E2E_ENTRADA_FASES!);
    const selector = seccion.getByRole('combobox', { name: /^Alimentador\b/ });

    // El alimentador con un tramo monofásico entre dos barras de su vista (la fuente sintética da ABC, AB y A).
    const opciones = await selector.locator('option').evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value));
    let alimentador = '';
    let mono: Tramo | undefined;
    const vistos: Record<string, string[]> = {};
    for (const a of opciones.filter(Boolean)) {
      const v = await vistaDe(page, a, espacio);
      vistos[a] = v.tramos.map((t) => `${t.codigo}:${t.fases}`);
      const barras = new Set(v.barras.map((b) => b.codigo));
      mono = v.tramos.find((t) => (t.fases ?? '').replace(/[^ABC]/g, '').length === 1 && barras.has(t.desde) && barras.has(t.hasta));
      if (mono) { alimentador = a; break; }
    }
    expect(mono, `algún alimentador del espacio sintético trae un tramo monofásico: ${JSON.stringify(vistos)}`).toBeTruthy();
    if ((await selector.inputValue()) !== alimentador) await selector.selectOption(alimentador);

    // Una variación del caso, sin cambios, estudiada con el motor abierto (sin licencia de DIgSILENT en la prueba).
    const caso = `Fases ${alimentador} (${info.project.name})`;
    const campoCaso = seccion.getByLabel('Caso', { exact: true });
    await campoCaso.fill(caso);
    await seccion.getByRole('button', { name: 'Nueva variación' }).click();
    await expect(seccion.getByRole('status').first()).toHaveText(`Variación abierta sobre ${alimentador}.`);
    await seccion.getByRole('button', { name: 'Estudiar', exact: true }).click();
    await expect(seccion.getByText('Estudie la variación para ver sus resultados.')).toBeHidden({ timeout: 170_000 });

    const lista = await api<{ variaciones: { id: string; caso: string }[]; estudiadas: string[] }>(
      page, `/plano/variaciones?${new URLSearchParams({ alimentador })}`, espacio);
    const id = lista.variaciones.find((v) => v.caso === caso)?.id;
    expect(id && lista.estudiadas.includes(id), 'la variación quedó estudiada').toBeTruthy();
    const capas = await api<Capas>(page, `/plano/resultados?${new URLSearchParams({ variacion: id! })}`, espacio);
    expect(capas.pintable, capas.motivo ?? 'resultados pintables').toBeTruthy();
    expect(capas.motor, 'el estudio corrió con el motor abierto').toBe('abierto');
    expect(capas.flujo, 'con un tramo monofásico el motor corre el flujo desequilibrado').toBe('desequilibrado');
    const tension = capas.capas.tension.elementos.find((e) => e.codigo === mono!.hasta);
    const carga = capas.capas.cargabilidad.elementos.find((e) => e.codigo === mono!.codigo);
    expect(tension?.por_fase?.length, `la barra ${mono!.hasta} trae su tensión por fase`).toBeGreaterThan(0);
    expect(carga?.por_fase?.map((f) => f.fase), `el tramo monofásico ${mono!.codigo} solo trae su fase`)
      .toEqual([mono!.fases!.replace(/[^ABC]/g, '')]);

    // La barra de arriba del tramo monofásico junta más de una fase (la del tramo bifásico que llega): cada una con su
    // tensión.
    const arriba = capas.capas.tension.elementos.find((e) => e.codigo === mono!.desde);
    expect(arriba?.por_fase?.length, `la barra ${mono!.desde} trae la tensión de más de una fase`).toBeGreaterThan(1);

    // En el unifilar: la leyenda dice «Por fase» y cada barra elegida enseña la tensión de cada una de sus fases, en el
    // inspector (fase, valor y banda) y en la etiqueta del nodo.
    const esquema = await abrirUnifilar(seccion, alimentador);
    await expect(seccion.getByRole('list', { name: 'Fases' })).toContainText('Por fase');
    const inspector = seccion.locator('[aria-label="Elemento seleccionado"]').first();
    const NUM = new Intl.NumberFormat('es', { maximumFractionDigits: 3, useGrouping: false });
    const verBarra = async (codigo: string, valores: ValorFase[], captura: string) => {
      await nodoBarra(esquema, codigo).click();
      await expect(seccion.getByRole('status').first()).toHaveText(`${codigo} seleccionado.`);
      await expect(inspector.getByRole('heading', { name: 'Tensión por fase' })).toBeVisible();
      const filas = inspector.locator('dl.datos').first();
      await expect(filas.locator('dt')).toHaveText(valores.map((f) => f.fase));
      await expect(filas.locator('dd')).toHaveText(valores.map((f) => `${NUM.format(f.valor)} p.u. ${f.banda}`));
      const etiqueta = await nodoBarra(esquema, codigo).getAttribute('aria-label');
      for (const f of valores) expect(etiqueta).toContain(`${f.fase} ${NUM.format(f.valor)} p.u.`);
      await page.screenshot({ path: join(dir, captura), fullPage: true });
    };
    await verBarra(mono!.desde, arriba!.por_fase!, 'T38_1_tension_por_fase_arriba.png');
    await sinInfraccionesGraves(page, 'unifilar por fases');
    await verBarra(mono!.hasta, tension!.por_fase!, 'T38_1_tension_por_fase.png');

    // El tramo monofásico, elegido con el buscador: su única fase en el inspector y rotulada en el esquema.
    await seccion.getByLabel('Buscar por código').fill(mono!.codigo);
    await seccion.locator('#plano-hallados').getByRole('button', { name: mono!.codigo, exact: true }).click();
    await expect(seccion.getByRole('status').first()).toHaveText(`${mono!.codigo} seleccionado.`);
    await expect(inspector.getByRole('heading', { name: 'Cargabilidad por fase' })).toBeVisible();
    await expect(esquema.locator(`.react-flow__edge[data-id^="t:${mono!.codigo}:"]`).first()).toHaveClass(/unifilar-elegido/);
    await page.screenshot({ path: join(dir, 'T38_2_tramo_monofasico.png'), fullPage: true });
    await comprobar_sin_citas(page, 'el unifilar por fases');

    writeFileSync(join(dir, 'T38_resultado.json'), JSON.stringify({ semilla: process.env.CSG_E2E_SEMILLA, alimentador,
      caso, motor: capas.motor, motor_texto: capas.motor_texto, flujo: capas.flujo, tramo_monofasico: mono,
      tension_barra_arriba: arriba, tension_barra: tension, cargabilidad_tramo: carga }, null, 1));
  });
