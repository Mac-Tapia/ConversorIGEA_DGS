/** 108 T28 y T67: la API del estudio VNR (Guía del VNR, RCD 232-2017-OS/CD), con los tipos del contrato. */
import { json, request } from './client';
import type { components } from './esquema';
import type { Job } from './types';

export type VnrEstudio = components['schemas']['VnrEstudioRespuesta'];
/** 108:RF-159: el costo sustentado de la empresa (Guía art. 16.3) para lo que el SICODI vigente no costea. */
export type CostoEmpresa = components['schemas']['CostoEmpresa'];
export type CostosEmpresa = components['schemas']['CostosEmpresa'];
/** 108:RF-158: una partida sin costo en el SICODI vigente, por su clave. */
export type SinCostoSicodi = components['schemas']['SinCostoSicodi'];
export type VnrProcedimiento = components['schemas']['VnrProcedimientoRespuesta'];
export type PasoGuia = components['schemas']['PasoGuiaRespuesta'];

export interface PeticionVnr {
  sector: string;
  /** 108:RF-62: el año de remisión; de él salen el corte y el plazo (art. 19.2). */
  anio_remision?: number;
  /** 108:RF-63: sin ellos, los del espacio (el sector del inventario, la resolución del SICODI, la moneda anterior). */
  sector_sicodi?: string;
  resolucion?: string;
  moneda?: string;
  /** Sin él, la red VNR-GIS que dejó la carga del espacio (109:RF-26). */
  canonical?: File | null;
  /** El libro subido, o el id de la fuente de la empresa (109:RF-25); sin ninguno, el vigente. */
  sicodi?: File | string | null;
  /** 108:RF-65: el inventario del corte anterior; sin él, el archivado del espacio o el VNR vigente. */
  anterior?: File | null;
}

const base = (id: string) => `/api/workspaces/${encodeURIComponent(id)}/vnr`;

export const vnr = {
  estado: (id: string) => request<VnrEstudio>(`${base(id)}/estudio`),
  costosEmpresa: (id: string) => request<CostosEmpresa>(`${base(id)}/costos_empresa`),
  cargarCostosEmpresa: (id: string, costos: CostoEmpresa[]) =>
    request<CostosEmpresa>(`${base(id)}/costos_empresa`, json('POST', { costos })),
  procedimiento: (id: string, anioRemision: number) =>
    request<VnrProcedimiento>(`${base(id)}/procedimiento?anio_remision=${anioRemision}`),
  lanzar: (id: string, p: PeticionVnr) => {
    const fd = new FormData();
    fd.append('sector', p.sector);
    if (p.anio_remision) fd.append('anio_remision', String(p.anio_remision));
    if (p.sector_sicodi) fd.append('sector_sicodi', p.sector_sicodi);
    if (p.resolucion) fd.append('resolucion', p.resolucion);
    if (p.moneda) fd.append('moneda', p.moneda);
    if (p.canonical) fd.append('canonical', p.canonical, p.canonical.name);
    if (p.anterior) fd.append('anterior', p.anterior, p.anterior.name);
    if (p.sicodi instanceof File) fd.append('sicodi', p.sicodi, p.sicodi.name);
    else if (p.sicodi) fd.append('fuente_sicodi', p.sicodi);
    return request<Job>(`${base(id)}/estudio`, { method: 'POST', body: fd });
  },
};
