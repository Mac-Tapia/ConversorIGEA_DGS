/** 114:RF-185: los textos de la tarjeta del agente de operación, sin React para probarlos con node. */
export interface PropuestaOperacion {
  accion: string; tarea: string | null; texto: string; pide_permiso: boolean; coincide_con_hoy: boolean; hoy: string;
  pendientes: string[]; fallo: { modulo: string; sintoma: string } | null;
}
export interface RespuestaOperacion {
  entregable: string; en_uso: boolean; hecho: boolean; propuesta?: PropuestaOperacion;
  marcador: { comparadas: number; aciertos: number };
}

/** Lo que se le puede pedir, en el orden del flujo. */
export const ENTREGABLES: [string, string][] = [
  ['calibracion', 'Calibración'], ['cargas_nuevas', 'Cargas nuevas'], ['obras', 'Obras de mejora'],
  ['estudios', 'Estudios eléctricos'], ['informes', 'Informes'], ['pide', 'PIDE'], ['pit', 'PIT'], ['vad', 'VAD'],
  ['vnr', 'VNR'], ['conversion', 'Conversión'], ['importacion', 'Importación en DIgSILENT'], ['escaneo', 'Escaneo'],
  ['demanda', 'Demanda máxima'], ['proyeccion', 'Proyección de la demanda'],
];
export const nombreDe = (modulo: string): string => ENTREGABLES.find(([m]) => m === modulo)?.[1] ?? modulo;

/** Qué propone, o por qué no propone nada. */
export function textoPropuesta(r: RespuestaOperacion): string {
  if (r.hecho) return `${nombreDe(r.entregable)}: ya está hecho.`;
  if (!r.en_uso || !r.propuesta) return 'El agente aún no está entrenado: su modelo se trae de Colab.';
  const { fallo, texto } = r.propuesta;
  return fallo ? `Falló ${nombreDe(fallo.modulo)}. ${texto}` : texto;
}

export function textoComparacion(p: PropuestaOperacion): string {
  return p.coincide_con_hoy ? 'Es lo mismo que haría hoy el conversor.' : `Hoy el conversor haría otra cosa: ${p.hoy}`;
}

export function textoMarcador(m: RespuestaOperacion['marcador']): string {
  return m.comparadas === 0 ? '' : `Acertó ${m.aciertos} de ${m.comparadas} pasos.`;
}
