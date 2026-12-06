/**
 * 086:RF-145, RF-155, RF-158: lo que el operador ve y elige en la web en lugar de la consola (informe del 2026-12-05).
 * Solo presenta lo que decide el servidor: qué se traslada, qué avisa y qué opción es válida lo dice la API.
 */
import type { CambiosOperador, OpcionesCadena } from '../../api/client';
import { cuenta } from '../../shared/formato';

/** 086:RF-145: «2 bancos y 1 tramo», y lo que va a mano aparte. */
export function resumenTraslado(c: Pick<CambiosOperador, 'bancos' | 'tramos' | 'sin_trasladar'>): string {
  const partes = [c.bancos.length && cuenta(c.bancos.length, 'banco', 'bancos'),
    c.tramos.length && cuenta(c.tramos.length, 'tramo', 'tramos')].filter(Boolean);
  const base = partes.length ? partes.join(' y ') : 'Nada que trasladar';
  return c.sin_trasladar.length ? `${base}; ${cuenta(c.sin_trasladar.length, 'cambio', 'cambios')} a mano` : base;
}

/** Lo que dice el guion del traslado (028:RF-49) en una línea. */
export interface InformeTraslado {
  variacion?: string;
  bancos?: { aplicado?: string[]; ya_estaba?: string[]; sin_barra?: string[] };
  tramos?: { aplicado?: string[]; ya_estaba?: string[]; no_encontrado?: string[] };
  avisos?: string[];
}

export function resultadoTraslado(r: InformeTraslado): string {
  const n = (xs?: string[]) => xs?.length ?? 0;
  const b = r.bancos ?? {}, t = r.tramos ?? {};
  const aplicados = n(b.aplicado) + n(t.aplicado);
  const ya = n(b.ya_estaba) + n(t.ya_estaba);
  const faltan = n(b.sin_barra) + n(t.no_encontrado);
  return `${cuenta(aplicados, 'cambio aplicado', 'cambios aplicados')}${r.variacion ? ` en «${r.variacion}»` : ''}`
    + (ya ? `, ${ya} ya estaban` : '') + (faltan ? `, ${faltan} no están en este proyecto` : '') + '.';
}

/** El veredicto del oráculo que trae cada informe de la calibración (083:RF-38). */
export interface OraculoArranque {
  modelo?: string | null;
  motivo?: string | null;
  evaluaciones?: number | null;
  segundos?: number | null;
  cuadrado?: boolean | null;
  factores?: Record<string, unknown>;
  apartados?: Record<string, { texto?: string } | string>;
  sin_cuadre?: Record<string, { oraculo_kw?: number; medida_kw?: number }>;
}

/**
 * 086:RF-155: el veredicto del oráculo del sistema, una vez por proyecto: modelo, si cuadra, alimentadores en sus zonas,
 * lo que apartó y lo que no puede cuadrar. Nasca (04-12): solo lo decía el resumen de la consola (083:RF-38).
 */
export function veredictoDelOraculo(informes: { status?: string; oraculo_arranque?: OraculoArranque | null }[]): string[] {
  const calibrados = informes.filter((i) => i.status !== 'FUERA_DE_SERVICIO' && i.status !== 'SOLO_RED');
  const vistos: string[] = [];
  const lineas: string[] = [];
  for (const inf of calibrados) {
    const o = inf.oraculo_arranque;
    if (!o || typeof o !== 'object') continue;
    const firma = JSON.stringify(o);
    if (vistos.includes(firma)) continue;
    vistos.push(firma);
    if (!o.modelo) { lineas.push(`No se ejecutó: ${o.motivo || 'sin causa'}.`); continue; }
    lineas.push(`${o.modelo}: ${o.cuadrado ? 'cuadra' : (o.motivo || 'no cuadra')}`
      + (o.evaluaciones != null ? ` (${cuenta(o.evaluaciones, 'evaluación', 'evaluaciones')})` : '') + '.');
    const zonas: Record<string, string[]> = {};
    Object.keys(o.factores ?? {}).filter((k) => k.includes('|')).forEach((k) => {
      const [f, z] = [k.slice(0, k.indexOf('|')), k.slice(k.indexOf('|') + 1)];
      (zonas[f] ??= []).push(z);
    });
    Object.entries(zonas).sort().forEach(([f, zs]) => lineas.push(`${f} en sus zonas (${zs.join(', ')}).`));
    Object.entries(o.apartados ?? {}).sort().forEach(([k, c]) =>
      lineas.push(`Apartó ${k}: ${typeof c === 'string' ? c : c?.texto ?? ''}.`));
    Object.entries(o.sin_cuadre ?? {}).sort().forEach(([k, x]) =>
      lineas.push(`${k} no puede cuadrar: da ${x.oraculo_kw ?? '—'} kW y mide ${x.medida_kw ?? '—'} kW.`));
  }
  // Un informe anterior a la 083 no lo trae: no se avisa en cada calibración vieja.
  return lineas;
}

/** Lo que el operador marca en «Más opciones» de la recalibración (086:RF-158). */
export interface EstadoCadena {
  recalibrarTodo: boolean;
  maxima: 'propia' | 'comun';
  delArchivo: boolean;
  trasladarDe: string;
  conProyecto: string[];
  cargasNuevas: string;
  tipoCambio: string;
  capex: string;
  rehacer: boolean;
  integral: boolean;
  soloConjunto: boolean;
}

export const CADENA_VACIA: EstadoCadena = {
  recalibrarTodo: false, maxima: 'propia', delArchivo: false, trasladarDe: '', conProyecto: [],
  cargasNuevas: '', tipoCambio: '', capex: '', rehacer: false, integral: false,
  soloConjunto: false,
};

/** 086:RF-158: por qué no se puede lanzar con lo marcado, o '' si vale. El servidor vuelve a comprobarlo (rama feat/l6-cadena-sistema-web). */
export function faltaEnCadena(e: EstadoCadena): string {
  const tc = Number(e.tipoCambio.replace(',', '.'));
  if (e.tipoCambio.trim() && !(Number.isFinite(tc) && tc > 0)) return 'El tipo de cambio es un número mayor que 0.';
  return '';
}

/** 086:RF-156: solo lo marcado, con los nombres de RecalibrarIn (rama feat/l6-cadena-sistema-web); sin alimentadores de «Con proyecto», nada de las obras. */
export function cuerpoCadena(e: EstadoCadena): OpcionesCadena {
  const c: OpcionesCadena = {};
  if (e.recalibrarTodo) c.recalibrar_todo = true;
  if (e.maxima === 'comun') c.maxima = 'comun';
  if (e.delArchivo) c.transformadores_del_archivo = true;
  if (e.trasladarDe.trim()) c.trasladar_desde = e.trasladarDe.trim();
  if (e.conProyecto.length) {
    c.con_proyecto = [...e.conProyecto];
    if (e.cargasNuevas.trim()) c.cargas_nuevas = e.cargasNuevas.trim();
    if (e.capex.trim()) c.capex = e.capex.trim();
    const tc = Number(e.tipoCambio.replace(',', '.'));
    if (e.tipoCambio.trim() && Number.isFinite(tc) && tc > 0) c.tipo_cambio = tc;
    if (e.rehacer) c.rehacer_obras = true;
    if (e.integral) c.obra_integral = true;
    if (e.soloConjunto) c.solo_conjunto = true;
  }
  return c;
}

/** Cuántas opciones marcó, para el rótulo de «Más opciones» sin abrirlo. */
export function marcadasEnCadena(e: EstadoCadena): number {
  return Object.keys(cuerpoCadena(e)).length;
}
