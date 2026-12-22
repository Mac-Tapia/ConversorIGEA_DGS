/** 086:RF-192 (usuario, 2026-12-21: «está dando información no válida, debería dar el estado actual»): la lista de
 * operaciones mostraba, por fecha, intentos ya reemplazados y cortes de días pasados junto a lo que corre. El estado
 * actual es lo que está en marcha y el último intento de cada operación de las últimas 24 h; lo demás va al historial,
 * sin borrarse. Una operación es la misma si tiene el mismo título y el mismo carril. */
export const VENTANA_ACTUAL_S = 24 * 3600;

type Operacion = { title: string; lane: string; status: string; created_at: number };

export function separarOperaciones<T extends Operacion>(operaciones: T[], ahora: number):
  { actuales: T[]; historial: T[] } {
  const actuales: T[] = [];
  const historial: T[] = [];
  const vistas = new Set<string>();
  for (const j of [...operaciones].sort((a, b) => b.created_at - a.created_at)) {
    const clave = `${j.lane}|${j.title}`;
    const enMarcha = j.status === 'queued' || j.status === 'running';
    const reemplazada = vistas.has(clave);
    vistas.add(clave);
    if (enMarcha || (!reemplazada && ahora - j.created_at <= VENTANA_ACTUAL_S)) actuales.push(j);
    else historial.push(j);
  }
  return { actuales, historial };
}
