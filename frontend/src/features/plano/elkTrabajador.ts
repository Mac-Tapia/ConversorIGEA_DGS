/// <reference lib="webworker" />
/**
 * 111:RF-35: ELK en un trabajador, fuera del hilo de la página: la disposición de un alimentador de cientos de barras
 * no congela la pestaña. Recibe el grafo de `logicaUnifilarFlujo.grafoElk` y devuelve el mismo grafo con sus `x`, `y`,
 * o el mensaje del error para que la página pase a la vista simple (111:RF-38).
 */
import ELK from 'elkjs/lib/elk.bundled.js';

const elk = new ELK();

self.onmessage = async (evento: MessageEvent<{ id: number; grafo: unknown }>) => {
  const { id, grafo } = evento.data;
  try {
    const dispuesto = await elk.layout(grafo as Parameters<typeof elk.layout>[0]);
    self.postMessage({ id, dispuesto });
  } catch (error) {
    self.postMessage({ id, error: error instanceof Error ? error.message : String(error) });
  }
};
