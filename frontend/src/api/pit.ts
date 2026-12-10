/**
 * 107 T13: la API del PIT (`/api/pit/…`, `web/rutas_pit.py`), con los tipos del contrato. El diagnóstico y el
 * expediente son trabajos del carril engine: el servidor da su id y aquí se lee el trabajo para seguirlo.
 */
import { request } from './client';
import type { components } from './esquema';
import type { Job } from './types';

export type PedidoDiagnostico = components['schemas']['PedidoDiagnostico'];
export type PedidoExpediente = components['schemas']['PedidoExpediente'];
export type PedidoObservaciones = components['schemas']['PedidoObservaciones'];

/** 107:RF-53, RF-54: un área del catálogo de la norma (con su nombre oficial) o la deducida del F-100. */
export interface AreaPit {
  codigo: string; titulares: string[]; set: string[]; nombre?: string; oficial?: boolean; origen?: string;
  huecos?: string[];
}
/** 107:RF-53: las áreas válidas, las apartadas con su motivo, y sin ninguna, por qué y cómo declararla. */
export interface AreasPit {
  areas: AreaPit[]; empresa?: string; motivo?: string; como_declarar?: string;
  rechazadas?: (AreaPit & { motivo: string })[]; avisos?: string[];
}
export interface CitaNorma { clave: string; norma: string; articulo: string; estado?: string; fuente?: string }
/** 107:RF-58: un paso del estudio en el orden de la norma (5.9) y su estado en el espacio. */
export interface PasoPit {
  id: string; nombre: string; numeral: string; formatos?: string; estado: 'hecho' | 'listo' | 'falta';
  detalle?: string; falta?: string; cita?: CitaNorma;
}
export interface PeriodoPit { codigo: string; desde: string; hasta: string; estado: string; cita?: CitaNorma }
export interface FormatoPit { codigo: string; grupo: string; titulo: string; transcrito: boolean }
/** 107:RF-55 a RF-58: el procedimiento del PIT leído de la biblioteca normativa. */
export interface ProcedimientoPit {
  norma: { acto: string; version: string; origen: string };
  periodos: PeriodoPit[]; periodo: string; area: string;
  anios: { anio_1?: number; programacion?: number[]; horizonte_demanda?: number[];
    horizonte_alternativas?: number[]; huecos?: string[] };
  areas: AreasPit; pasos: PasoPit[]; formatos: FormatoPit[]; huecos: string[];
  demanda_f100?: { nombre: string; area?: string; anios?: number[]; error?: string } | null;
  red?: Record<string, { origen: string; nombre: string } | string>;
}
export interface CapacidadPit { motor: string; estudio: string; alcance: string; texto: string }
export interface CapacidadesPit { motores: string[]; licencia: boolean; matriz: CapacidadPit[] }

/** El libro de la red en los cuatro formatos del lector común; la proyección y las alternativas, en JSON. */
export const LIBROS_RED = '.xlsx,.xlsm,.xls,.xlsb';

const RUTA_PROCEDIMIENTO = '/api/pit/procedimiento';
const RUTA_PFD = '/api/pit/pfd';

const json = (body: unknown): RequestInit => ({
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
});
const trabajo = async (r: Promise<{ job: string }>) =>
  request<Job>(`/api/jobs/${encodeURIComponent((await r).job)}`);

/** 107:RF-161 a RF-189: el .pfd del PIT en el espacio y en la carpeta del PIT de DIgSILENT. */
export type PedidoPfd = components['schemas']['PedidoPfd'];
export interface PfdRegistrado { id: string; nombre: string; huella: string; periodo: string; area: string; vigente: boolean }
export interface PfdCargado { proyecto: string; sha256?: string | null; periodo: string; area: string; registrado: boolean }
export interface PfdElegido { proyecto: string; periodo: string; area: string; origen: string; copia?: string }
export interface PasoPfd {
  id: string; nombre: string; numeral: string; estado: 'hecho' | 'listo' | 'falta' | 'espera'; que: string; motivo?: string;
}
export interface HuecoPfd { barra?: string; grupo?: string; causa: string }
export interface ResumenAnalisisPfd {
  proyecto?: string; recuento: { casos: number; escenarios: number; variaciones: number };
  carpetas_casos: { carpeta: string; casos: number; anios: number[] }[]; carpetas_plan: number; reprogramadas: number;
  redes_area: string[]; carpetas_con_f121: string[]; barras: number; grupos: Record<string, number>; huecos: HuecoPfd[];
}
export interface ConstruccionPfd {
  misma: boolean; diferencias: number; por_tipo?: Record<string, number>; cargas_comparadas?: number | null;
  cargas_iguales?: number | null; pfd?: string | null; error?: string | null;
}
export interface EstadoPfd {
  carpeta: string | null; falta_carpeta: string | null; registrados: PfdRegistrado[]; ya_cargados: PfdCargado[];
  referencia: PfdElegido | null; base: PfdElegido | null;
  f100: { nombre: string; huella: string; periodo: string | null; origen: string } | null;
  aviso_periodo: { aviso: string; cita: string; bloquea: boolean } | null;
  /** 107:RF-204: si el F-100 trae el F-121; sin él, el diagnóstico espera. */
  f121?: { listo: boolean; barras: number; anios: number[]; motivo: string };
  analisis: ResumenAnalisisPfd | null; construccion: ConstruccionPfd | null;
  pasos: PasoPfd[]; descargas: Record<string, string>;
}

export const pit = {
  /** 107:RF-172 a RF-176: lo que el módulo enseña del flujo del .pfd. */
  pfd: (workspaceId: string) => request<EstadoPfd>(`${RUTA_PFD}?workspace_id=${encodeURIComponent(workspaceId)}`),
  /** 107:RF-161, RF-162: el .pfd subido (o por su ruta) con el periodo que declara el operador. */
  pfdCargar: (workspaceId: string, periodo: string, area: string, origen: File | string) => {
    const fd = new FormData();
    fd.append('workspace_id', workspaceId);
    fd.append('periodo', periodo);
    fd.append('area', area);
    if (typeof origen === 'string') fd.append('ruta', origen); else fd.append('file', origen, origen.name);
    return request<PfdRegistrado & { reemplaza: string | null }>(RUTA_PFD, { method: 'POST', body: fd });
  },
  pfdReleer: (p: PedidoPfd) => trabajo(request<{ job: string }>('/api/pit/pfd/releer', json(p))),
  pfdElegir: (p: PedidoPfd) => request<PfdElegido>('/api/pit/pfd/elegir', json(p)),
  pfdAnalizar: (p: PedidoPfd) => trabajo(request<{ job: string }>('/api/pit/pfd/analizar', json(p))),
  pfdConstruir: (p: PedidoPfd) => trabajo(request<{ job: string }>('/api/pit/pfd/construir', json(p))),
  /** Las áreas del perfil y su empresa (107:RF-19: para avisar si la red del espacio es de otra); con el espacio, la
   * del F-100 si el perfil no declara ninguna (107:RF-54). */
  areas: (workspaceId?: string) => request<AreasPit>(
    workspaceId ? `/api/pit/areas?workspace_id=${encodeURIComponent(workspaceId)}` : '/api/pit/areas'),
  /** 107:RF-58: los pasos de la Norma Tarifas con su estado, los periodos y años de la norma y los formatos. */
  procedimiento: (workspaceId: string, area = '', periodo = '') => request<ProcedimientoPit>(
    `${RUTA_PROCEDIMIENTO}?${new URLSearchParams({ workspace_id: workspaceId, area, periodo })}`),
  capacidades: () => request<CapacidadesPit>('/api/pit/capacidades'),
  /** Sube los ficheros al espacio (`entradas_pit/…`) y devuelve sus rutas, en el mismo orden. La usa el asistente; la
   * pestaña sube por las fuentes de la empresa (107:RF-19). */
  entradas: (workspaceId: string, files: File[]) => {
    const fd = new FormData();
    fd.append('workspace_id', workspaceId);
    for (const f of files) fd.append('files', f, f.name);
    return request<{ rutas: string[] }>('/api/pit/entradas', { method: 'POST', body: fd });
  },
  /** 107:RF-19: la red del área desde su proyecto de DIgSILENT, como libro de la red de la empresa. */
  redDePf: (p: { workspace_id: string; area: string; proyecto_pf?: string }) =>
    trabajo(request<{ job: string }>('/api/pit/red/digsilent', json(p))),
  diagnostico: (p: PedidoDiagnostico) => trabajo(request<{ job: string }>('/api/pit/diagnostico', json(p))),
  expediente: (p: PedidoExpediente) => trabajo(request<{ job: string }>('/api/pit/expediente', json(p))),
  observaciones: (p: PedidoObservaciones) =>
    request<{ observaciones: number; fichero: string }>('/api/pit/observaciones', json(p)),
};

/** «2026, 2027-2029» → [2026, 2027, 2028, 2029]; `null` si algo no es un año. */
export function leerAnios(texto: string): number[] | null {
  const anios = new Set<number>();
  for (const parte of texto.split(/[,;\s]+/).filter(Boolean)) {
    const m = /^(\d{4})(?:-(\d{4}))?$/.exec(parte);
    if (!m) return null;
    const desde = Number(m[1]);
    const hasta = Number(m[2] ?? m[1]);
    if (hasta < desde || hasta - desde > 50) return null;
    for (let a = desde; a <= hasta; a += 1) anios.add(a);
  }
  return anios.size ? [...anios].sort((a, b) => a - b) : null;
}
