/**
 * 108 T29: la API del estudio de costos del VAD (`web/vad_api.py`), con los tipos del contrato. El armado de la empresa
 * modelo y el Informe Definitivo son trabajos del motor: la ruta devuelve el trabajo y se sigue en el Registro.
 */
import { request } from './client';
import type { components } from './esquema';
import type { Job } from './types';

export type CrearEstudioVad = components['schemas']['CrearEstudioVad'];
export type ObservacionVad = components['schemas']['ObservacionVad'];
export type RespuestaVad = components['schemas']['RespuestaVad'];

export interface EstudioVadFila {
  id: string; empresa: string; grupo: number; periodo: string; version_tdr: string; estado: string;
  armado?: { terminado?: boolean; cancelado?: boolean; sistemas?: Record<string, string> } | null;
}
export interface DestinoVad { tipo: string; id: string }
export interface ObservacionVadDetalle {
  numero: string; fecha: string; texto: string; estado: 'pendiente' | 'respondida'; afecta: DestinoVad[];
  respuesta: string; sustento: string; cambios: Record<string, string>;
}
export interface SistemaArmado {
  estado: string; motivo?: string; paso?: string; error?: string; sin_entrada?: string[];
  pasos?: Record<string, { completo?: boolean; huecos?: string[]; avisos?: string[] }>;
}
export interface DocumentoDefinitivo {
  documento: string; ruta: string | null; ruta_relativa: string | null; motivo: string; huecos?: string[];
  pdf_relativa?: string | null; motivo_pdf?: string;
}
export interface DetalleVad {
  estudio: EstudioVadFila;
  armado: { terminado?: boolean; cancelado?: boolean; error?: string; sistemas: Record<string, SistemaArmado> } | null;
  observaciones: ObservacionVadDetalle[];
  pendientes: string[];
  destinos: DestinoVad[];
  aviso_destinos: string;
  informe_definitivo: { documentos: DocumentoDefinitivo[]; huecos: string[] } | null;
  salidas: string[];
  /** 108 T30: el estado de cada paso de la línea del VAD tras la empresa modelo. */
  linea: { terminada?: boolean; pasos: Record<string, { estado: string; motivo?: string; error?: string }> } | null;
  /** 108 T42 (RF-43): las etapas del numeral 4.1 del TdR con su estado y lo que falta; o el hueco sin la regla. */
  procedimiento?: { hueco: string; etapas: EtapaVad[] } | null;
  /** 108 T41 (RF-41): la fuente del espacio de cada formato del Anexo 2 y de cada paso de la empresa modelo. */
  fuentes?: { formatos: FuenteFormatoVad[]; pasos: { paso: string; fuente: string; presente: boolean }[] } | null;
  /** 108:RF-82: las fechas límite del numeral 10 del TdR; o el hueco sin la regla. */
  plazos?: PlazosVad | null;
}
export interface PlazosVad {
  hueco: string; cita?: string; nota?: string;
  informe?: string | null; informe_motivo?: string;
  definitivo?: string | null; definitivo_motivo?: string;
}
export interface EtapaVad {
  numero: string; numeral: string; nombre: string; estado: 'sin_empezar' | 'incompleta' | 'completa' | string;
  falta: string[]; cita: string; alcance?: string;
}
export interface FuenteFormatoVad {
  id: string; fuentes: string[]; estado: 'fuente_en_el_espacio' | 'falta_fuente' | 'sin_fuente' | string; motivo: string;
}
/** 108 T39 (RF-37): los TdR de la biblioteca normativa con sus grupos de fijación y las etapas registradas. */
export interface OpcionesVad {
  tdr: { acto: string; titulo?: string; version: string; estado: string; obliga: boolean;
    grupos: { grupo: number; periodo: string; articulo: string; cita: string }[] }[];
  etapas: { numero: string; numeral: string; nombre: string }[];
  hueco_etapas: string;
}

const base = (wid: string) => `/api/workspaces/${encodeURIComponent(wid)}/vad`;
const json = (body: unknown): RequestInit => ({
  method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
});

export const vad = {
  estudios: (wid: string) => request<{ estudios: EstudioVadFila[] }>(`${base(wid)}/estudios`),
  /** 108 T39: el TdR, sus grupos y su periodo salen de la biblioteca normativa, no se escriben a mano. */
  opciones: (wid: string) => request<OpcionesVad>(`${base(wid)}/opciones`),
  crear: (wid: string, p: CrearEstudioVad) => request<EstudioVadFila>(`${base(wid)}/estudios`, json(p)),
  detalle: (wid: string, estudio: string) => request<DetalleVad>(`${base(wid)}/${encodeURIComponent(estudio)}`),
  /**
   * El caso: un .zip con `sistemas.json` y las tablas que nombra, o la fuente `vad_caso` de la empresa por su id
   * (109:RF-25); sin ninguno, el servidor usa la vigente de la empresa.
   */
  armar: (wid: string, estudio: string, caso: File | { id: string } | null) => {
    const fd = new FormData();
    if (caso instanceof File) fd.append('files', caso, caso.name);
    else if (caso) fd.append('fuente_vad_caso', caso.id);
    return request<Job>(`${base(wid)}/${encodeURIComponent(estudio)}/armar`, { method: 'POST', body: fd });
  },
  /** 108 T41 (RF-40): la empresa modelo con los sistemas de la red convertida y las fuentes vinculadas del espacio. */
  armarDesdeEspacio: (wid: string, estudio: string) => {
    const fd = new FormData();
    fd.append('origen', 'espacio');
    return request<Job>(`${base(wid)}/${encodeURIComponent(estudio)}/armar`, { method: 'POST', body: fd });
  },
  observar: (wid: string, estudio: string, o: ObservacionVad) =>
    request<{ numero: string; estado: string }>(`${base(wid)}/${encodeURIComponent(estudio)}/observaciones`, json(o)),
  responder: (wid: string, estudio: string, numero: string, r: RespuestaVad) =>
    request<{ numero: string; estado: string }>(
      `${base(wid)}/${encodeURIComponent(estudio)}/observaciones/${encodeURIComponent(numero)}/respuesta`, json(r)),
  informeDefinitivo: (wid: string, estudio: string) =>
    request<Job>(`${base(wid)}/${encodeURIComponent(estudio)}/informe-definitivo`, { method: 'POST' }),
};
