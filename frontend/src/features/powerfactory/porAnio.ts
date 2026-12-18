/**
 * 086:RF-159 a RF-163: «Recalibrar por año» (usuario, 05-12: «la nueva recalibración se debe hacer desde la web, con los
 * nuevos pronósticos máximos en cada año y con sus pronósticos de clientes fijos»).
 *
 * El backend lo hace la 030 (`feat/030-casos-por-anio-corto-plazo`). Sus rutas están solo en ``RUTAS_POR_ANIO``: si cambia
 * un nombre, se cambia aquí y en ningún otro sitio. Lo demás es presentación pura, probada con ``node --test``.
 */
import { request } from '../../api/client';
import type { Job } from '../../api/types';

/**
 * Las rutas de la 030 (proyección y recalibración, confirmadas el 05-12: ``ProyeccionPorAnioRespuesta`` y
 * ``RecalibrarAniosPeticion``, tipo ``recalibrar_anios`` en el carril de la recalibración) y de la 031 (tasas manuales
 * y generar la proyección), en un solo sitio.
 */
export const RUTAS_POR_ANIO = {
  proyeccion: '/api/demanda/proyeccion',
  generar: '/api/demanda/proyeccion/generar',
  recalibrar: '/api/demanda/recalibrar-anios',
  tasas: '/api/demanda/tasas',
  encadenar: '/api/pide/encadenar',
} as const;

/** Los dos estudios de la proyección (030): la ventana y la norma las decide el servidor. */
export const ESTUDIOS = [
  { clave: 'corto_plazo', texto: 'Corto plazo' },
  { clave: 'pide', texto: 'PIDE' },
] as const;
export type Estudio = typeof ESTUDIOS[number]['clave'];

export type Serie = Record<string, number>;

export interface ProyeccionAlimentador {
  maximas_kw: Serie;
  origen?: string;
  aviso?: string | null;
  /** 086:RF-164: sin histórico sólido, la tasa manual se sugiere (no se rellena). */
  historico_solido?: boolean | null;
  motivo_historico?: string | null;
  fijas?: Record<string, { p_kw: Serie; origen?: string }>;
  sed_actualizadas?: Record<string, { p_kw: Serie }>;
}

/** El modelo elegido del pronóstico y su estado (aceptada, validada en N de M o sin validar). */
export interface ModeloPronostico {
  nombre?: string | null;
  estado?: string | null;
  validados?: number | null;
  total?: number | null;
}

export interface ProyeccionPorAnio {
  anio_base: number;
  anios: number[];
  periodo_corto?: number[] | null;
  estudio?: string | null;
  norma?: string | null;
  alimentadores: Record<string, ProyeccionAlimentador>;
  medicion?: { huella?: string | null; fecha?: string | null } | null;
  aceptada?: boolean | null;
  /** Sin datos, el servidor responde 200 con ``alimentadores: {}`` y este aviso. */
  aviso?: string | null;
  modelo?: ModeloPronostico | string | null;
}

/** Las tasas manuales guardadas, en fracción (0,035), como las da la 031. */
export interface TasasManuales {
  alimentadores: Record<string, number>;
  clientes: Record<string, number>;
  autor?: string | null;
  fecha?: string | null;
}
/** La respuesta de ``GET`` y ``PUT /api/demanda/tasas`` (031): lo guardado en ``tasas``. */
export interface RespuestaTasas {
  tasas: TasasManuales;
  alimentadores?: Record<string, { origen?: string; historico_solido?: boolean; motivo?: string; tasa_manual?: number | null }>;
}
export const SIN_TASAS: TasasManuales = { alimentadores: {}, clientes: {} };

/**
 * 086:RF-164: las tasas guardadas de la respuesta de la 031 (``TasasDemandaRespuesta``): van en ``tasas``; su
 * ``alimentadores`` de primer nivel es el origen del corto plazo de cada calibrado, no una tasa. Leerlo como tasas
 * marcaba «manual» a todos. Sin respuesta, todo con el modelo.
 */
export function tasasDeLaRespuesta(r: { tasas?: Partial<TasasManuales> | null } | null | undefined): TasasManuales {
  const t = r?.tasas;
  return { alimentadores: { ...(t?.alimentadores ?? {}) }, clientes: { ...(t?.clientes ?? {}) } };
}

export const CASOS = [
  { clave: 'sin_proyecto', texto: '«Sin proyecto»' },
  { clave: 'cargas_nuevas', texto: '«Cargas nuevas»' },
  { clave: 'con_proyecto', texto: '«Con proyecto»' },
] as const;
export type Caso = typeof CASOS[number]['clave'];

/** Lo elegido: ``null`` es «todos». */
export interface EleccionPorAnio {
  anios: number[] | null;
  casos: Caso[] | null;
  alimentadores: string[] | null;
}
export const ELECCION_TODOS: EleccionPorAnio = { anios: null, casos: null, alimentadores: null };

export interface CuerpoRecalibrarPorAnio {
  space: string;
  project: string;
  anios: number[] | 'todos';
  casos: Caso[] | 'todos';
  alimentadores: string[] | 'todos';
  estudio?: Estudio;
}

/** «1-4, 8, 12» → [1, 2, 3, 4, 8, 12]; null si algo no es un año del 1 al 40 (118:RF-90). */
export function aniosEnCadena(texto: string): number[] | null {
  const anios = new Set<number>();
  for (const parte of texto.split(',').map((p) => p.trim())) {
    const m = /^(\d{1,2})(?:\s*-\s*(\d{1,2}))?$/.exec(parte);
    if (!m) return null;
    const desde = Number(m[1]);
    const hasta = m[2] === undefined ? desde : Number(m[2]);
    if (desde < 1 || hasta > 40 || hasta < desde) return null;
    for (let a = desde; a <= hasta; a += 1) anios.add(a);
  }
  return [...anios].sort((a, b) => a - b);
}

const q = (o: Record<string, string>) => new URLSearchParams(o).toString();

export const apiPorAnio = {
  proyeccion: (space: string, project: string, estudio?: Estudio) =>
    request<ProyeccionPorAnio>(`${RUTAS_POR_ANIO.proyeccion}?${q({ space, project, ...(estudio ? { estudio } : {}) })}`),
  generar: (space: string, project: string) =>
    request<Job>(RUTAS_POR_ANIO.generar, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ space, project }),
    }),
  recalibrar: (cuerpo: CuerpoRecalibrarPorAnio) =>
    request<Job>(RUTAS_POR_ANIO.recalibrar, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo),
    }),
  encadenar: (cuerpo: { space: string; project: string; alimentadores: string[]; anios: number[] }) =>
    request<Job>(RUTAS_POR_ANIO.encadenar, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo),
    }),
  tasas: (space: string, project: string) =>
    request<RespuestaTasas>(`${RUTAS_POR_ANIO.tasas}?${q({ space, project })}`),
  /** ``null`` borra la tasa y vuelve al modelo; fuera de -20 % a +50 % el servidor responde 422 con su motivo. */
  guardarTasas: (space: string, project: string, cambio: { alimentadores?: Record<string, number | null>;
    clientes?: Record<string, number | null> }) =>
    request<RespuestaTasas>(RUTAS_POR_ANIO.tasas, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ space, project, ...cambio }),
    }),
};

/** Aviso a las dos tablas (la de por año y la cruzada) de que cambió una tasa: cada una relee lo suyo. */
export const EVENTO_TASAS = 'csg-tasas-manuales';

/** 086:RF-164: lo escrito en % («3,5») en fracción (0,035); vacío es ``null`` (vuelve al modelo); otra cosa, ``NaN``. */
export function pctAFraccion(texto: string): number | null {
  const t = texto.trim().replace('%', '').replace(',', '.').trim();
  if (!t) return null;
  const v = Number(t);
  return Number.isFinite(v) ? Math.round(v * 1e4) / 1e6 : NaN;
}

/** La fracción en % para el campo («3,5»), sin ruido de coma flotante. */
export function fraccionAPct(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return '';
  return String(Math.round(v * 1e6) / 1e4).replace('.', ',');
}

/** La tasa anual media que da una serie entre el año base y el último año con valor; ``null`` sin dos valores. */
export function tasaDeLaSerie(s: Serie | undefined, anios: number[]): number | null {
  const ys = anios.filter((y) => typeof s?.[String(y)] === 'number' && s[String(y)] > 0);
  if (!s || ys.length < 2) return null;
  const [a, b] = [ys[0], ys[ys.length - 1]];
  return (s[String(b)] / s[String(a)]) ** (1 / (b - a)) - 1;
}

/** 086:RF-166: el modelo elegido y su estado, en una línea. */
export function textoModelo(m: ProyeccionPorAnio['modelo'], aceptada?: boolean | null): string {
  if (!m) return aceptada ? 'Modelo: aceptada' : 'Modelo sin nombre';
  if (typeof m === 'string') return `Modelo ${m}`;
  const estado = m.estado === 'aceptada' || aceptada ? 'aceptada'
    : m.validados != null && m.total ? `validada en ${m.validados} de ${m.total}` : m.estado || 'sin validar';
  return `Modelo ${m.nombre || 'sin nombre'} · ${estado}`;
}

/** 086:RF-166: el resumen antes de «Recalibrar»: cuántos van con el modelo y cuántos con tasa manual. */
export function resumenTasas(alimentadores: string[], clientes: string[], t: TasasManuales): string {
  const am = alimentadores.filter((a) => a in t.alimentadores).length;
  const cm = clientes.filter((c) => c in t.clientes).length;
  const parte = (n: number, m: number, uno: string, varios: string) =>
    `${n - m} ${n - m === 1 ? uno : varios} con el modelo${m ? ` y ${m} con tasa manual` : ''}`;
  return [parte(alimentadores.length, am, 'alimentador', 'alimentadores'),
    clientes.length ? parte(clientes.length, cm, 'cliente fijo', 'clientes fijos') : ''].filter(Boolean).join('; ') + '.';
}

/** 086:RF-161: el cuerpo del contrato; una lista vacía no se envía: sería «ninguno», no «todos». */
export function cuerpoPorAnio(space: string, project: string, e: EleccionPorAnio,
  estudio?: Estudio): CuerpoRecalibrarPorAnio {
  return {
    space, project, ...(estudio ? { estudio } : {}),
    anios: e.anios?.length ? [...e.anios].sort((a, b) => a - b) : 'todos',
    casos: e.casos?.length ? CASOS.map((c) => c.clave).filter((c) => e.casos!.includes(c)) : 'todos',
    alimentadores: e.alimentadores?.length ? [...e.alimentadores].sort() : 'todos',
  };
}

/** Por qué no se puede lanzar, o '' si vale. */
export function faltaPorAnio(p: ProyeccionPorAnio | null, e: EleccionPorAnio): string {
  if (!p || !Object.keys(p.alimentadores).length) return 'Falta la proyección.';
  if (e.anios && !e.anios.length) return 'Elija al menos un año.';
  if (e.casos && !e.casos.length) return 'Elija al menos un caso.';
  if (e.alimentadores && !e.alimentadores.length) return 'Elija al menos un alimentador.';
  return '';
}

/** Marca o desmarca ``x`` en una elección en la que ``null`` es «todos» y ``universo`` lo que hay. */
export function alternar<T>(actual: T[] | null, x: T, universo: T[]): T[] | null {
  const base = actual ?? universo;
  const nueva = base.includes(x) ? base.filter((y) => y !== x) : [...base, x];
  return nueva.length === universo.length && universo.every((u) => nueva.includes(u)) ? null : nueva;
}

const ORIGENES: Record<string, string> = {
  aceptada: 'aceptada', validada: 'validada en el corto plazo', validada_corto_plazo: 'validada en el corto plazo',
  tasa_alimentador: 'tasa del alimentador', tasa_perfil: 'tasa del perfil', medida: 'medida',
};

/** 086:RF-159: el origen de una máxima en palabras del operador. */
export function textoOrigen(origen?: string | null): string {
  if (!origen) return '—';
  return ORIGENES[origen] ?? origen.replace(/_/g, ' ');
}

/** Una fila de la tabla: año 00 medido y cada año pronosticado, con huecos como ``null``. */
export function filaMaximas(a: ProyeccionAlimentador, anios: number[]): (number | null)[] {
  return anios.map((y) => {
    const v = a.maximas_kw?.[String(y)];
    return typeof v === 'number' && Number.isFinite(v) ? v : null;
  });
}

/** Un alimentador en un año y un caso: lo que pidió, lo que logró y cómo se repartió. */
export interface AlimentadorAnioCaso {
  objetivo_kw: number | null;
  lograda_kw: number | null;
  fijas_kw: number | null;
  escaladas_kw: number | null;
  factor_escaladas: number | null;
  bloque_kw: number | null;
}

/** Un informe del trabajo ``recalibrar_anios`` (030), leído sin suponer más de lo que trae. */
export interface ResultadoAnioCaso {
  anio: number;
  rol: string;
  caso: string;
  escenario: string;
  converge: boolean | null;
  saltado: string | null;
  objetivo_kw: number | null;
  lograda_kw: number | null;
  perdidas_kw: number | null;
  alimentadores: Record<string, AlimentadorAnioCaso>;
  problemas: string[];
  contingencia: { motivo: string; simuladas: number | null; no_convergen: string[] } | null;
}

const num = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const suma = (xs: (number | null)[]) => (xs.some((x) => x != null) ? xs.reduce<number>((s, x) => s + (x ?? 0), 0) : null);
const texto = (x: unknown): string => (typeof x === 'string' ? x
  : x && typeof x === 'object' ? String((x as Record<string, unknown>).texto ?? (x as Record<string, unknown>).motivo
    ?? JSON.stringify(x)) : String(x));

/** 086:RF-162, RF-163: los ``informes`` por año y caso del resultado, con la suma de sus alimentadores. */
export function resultadosPorAnio(result: unknown): ResultadoAnioCaso[] {
  const r = (result ?? {}) as { informes?: unknown };
  const xs = Array.isArray(r.informes) ? r.informes : [];
  return (xs as Record<string, unknown>[]).filter((x) => x && typeof x === 'object').map((x) => {
    const alims: Record<string, AlimentadorAnioCaso> = {};
    for (const [f, a] of Object.entries((x.alimentadores ?? {}) as Record<string, Record<string, unknown>>)) {
      alims[f] = { objetivo_kw: num(a?.objetivo_kw), lograda_kw: num(a?.lograda_kw), fijas_kw: num(a?.fijas_kw),
        escaladas_kw: num(a?.escaladas_kw), factor_escaladas: num(a?.factor_escaladas), bloque_kw: num(a?.bloque_kw) };
    }
    const c = x.contingencia as Record<string, unknown> | null | undefined;
    const vals = Object.values(alims);
    return {
      anio: Number(x.anio),
      rol: String(x.rol ?? ''),
      caso: String(x.caso ?? ''),
      escenario: String(x.escenario ?? ''),
      converge: typeof x.converge === 'boolean' ? x.converge : null,
      saltado: x.saltado ? (typeof x.saltado === 'string' ? x.saltado : 'saltado') : null,
      objetivo_kw: suma(vals.map((a) => a.objetivo_kw)),
      lograda_kw: suma(vals.map((a) => a.lograda_kw)),
      perdidas_kw: num(x.perdidas_kw),
      alimentadores: alims,
      problemas: Array.isArray(x.problemas) ? x.problemas.map(texto) : [],
      contingencia: c && typeof c === 'object' ? {
        motivo: String(c.motivo ?? ''), simuladas: num(c.simuladas),
        no_convergen: Array.isArray(c.no_convergen) ? c.no_convergen.map(texto) : [],
      } : null,
    };
  }).sort((a, b) => a.anio - b.anio || ordenRol(a.rol) - ordenRol(b.rol));
}

const ordenRol = (rol: string) => {
  const i = CASOS.findIndex((c) => c.clave === rol);
  return i < 0 ? CASOS.length : i;
};

/** La contingencia en corto: «3 simuladas, 1 no converge: L1». */
export function textoContingencia(c: ResultadoAnioCaso['contingencia']): string {
  if (!c) return '';
  const partes = [c.simuladas != null ? `${c.simuladas} simuladas` : '',
    c.no_convergen.length ? `${c.no_convergen.length} no ${c.no_convergen.length === 1 ? 'converge' : 'convergen'}: ${c.no_convergen.join(', ')}` : '',
    c.motivo].filter(Boolean);
  return partes.join('; ');
}

/** El texto del caso para la tabla de resultados. */
export function textoCaso(clave: string): string {
  return CASOS.find((c) => c.clave === clave)?.texto ?? clave;
}
