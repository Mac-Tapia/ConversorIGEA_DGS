/** Los carriles de trabajo del servidor (`web/jobs.LANES`) con el nombre que ve el operador.
 *
 * Uno por módulo (002:RF-40): la barra de trabajos dice en qué módulo corre cada uno, y DIgSILENT es un recurso que el
 * trabajo dice esperar en su avance. Un carril nuevo del servidor sin nombre aquí hace fallar `test/carriles.test.mjs`. */
export const NOMBRE_CARRIL: Record<string, string> = {
  conversion: 'Conversión',
  digsilent: 'DIgSILENT',
  demanda: 'Demanda',
  calibracion: 'Calibración',
  recalibracion: 'Recalibración',
  cargas: 'Cargas nuevas',
  obras: 'Obras y estudios',
  abierto: 'Motor abierto',
  planeamiento: 'Planeamiento',
  gemelo: 'Gemelo',
  agentes: 'Agentes',
  asistente: 'Asistente',
  aprendizaje: 'Aprendizaje',
  correo: 'Correo',
  red: 'Red',
  control: 'Control',
  datos: 'Datos',
};

/** El nombre de un carril; uno desconocido se enseña tal cual, nunca como otro carril. */
export function nombreCarril(lane: string): string {
  return NOMBRE_CARRIL[lane] ?? lane;
}
