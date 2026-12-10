/**
 * 107:RF-225 y RF-226: el F-100 del periodo nuevo (`/api/pit/f100/…`, `web/rutas_pit_f100.py`). Las fuentes se suben
 * con la ruta común de fuentes de la empresa (`api/fuentes.ts`): cada subida relanza el libro en el servidor.
 */
import { request } from './client';
import type { components } from './esquema';

export type EstadoF100 = components['schemas']['EstadoF100'];
export type FuenteF100 = components['schemas']['FuenteF100'];
export type HojaF100 = components['schemas']['HojaF100'];
export type TrabajoF100 = components['schemas']['TrabajoF100'];

const ruta = (id: string) => `/api/pit/f100/${encodeURIComponent(id)}`;
const json = (cuerpo: unknown, method = 'POST') => ({
  method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo),
});

export const pitF100 = {
  estado: (id: string) => request<EstadoF100>(ruta(id)),
  ajustes: (id: string, anioBase: number | null) =>
    request<TrabajoF100>(`${ruta(id)}/ajustes`, json({ anio_base: anioBase }, 'PUT')),
  /** 107:RF-232: qué medidores van a cada columna de «Registros» cuando el formato no lo dice. */
  declarar: (id: string, registros: Record<string, string[]>) =>
    request<TrabajoF100>(`${ruta(id)}/ajustes`, json({ registros }, 'PUT')),
  /** 107:RF-236 y RF-229: la muestra de los modelos del F-107 y el instante de la máxima del SEIN del año base. */
  metodo: (id: string, cambios: { f107_muestra?: { desde?: number | null; hasta?: number | null };
    sein_maxima?: string | null }) => request<TrabajoF100>(`${ruta(id)}/ajustes`, json(cambios, 'PUT')),
  construir: (id: string, forzar = false) => request<TrabajoF100>(`${ruta(id)}/construir`, json({ forzar })),
  libroUrl: (id: string) => `${ruta(id)}/libro`,
};
