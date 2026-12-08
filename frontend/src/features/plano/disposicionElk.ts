import type { GrafoElk, NodoElk } from './logicaUnifilarFlujo';

/**
 * 111:RF-35, RF-38: la disposición de ELK, calculada en un trabajador y guardada por vista. Si el navegador no tiene
 * trabajadores o ELK falla, la promesa se rechaza con el motivo y el unifilar pasa a la vista simple diciendo por qué.
 */
const guardadas = new Map<string, { children?: NodoElk[] }>();
let trabajador: Worker | null = null;
let siguiente = 0;
const pendientes = new Map<number, { resolver: (d: { children?: NodoElk[] }) => void; rechazar: (e: Error) => void }>();

function elTrabajador(): Worker {
  if (trabajador) return trabajador;
  if (typeof Worker === 'undefined') throw new Error('el navegador no admite trabajadores');
  trabajador = new Worker(new URL('./elkTrabajador.ts', import.meta.url), { type: 'module' });
  trabajador.onmessage = (evento: MessageEvent<{ id: number; dispuesto?: { children?: NodoElk[] }; error?: string }>) => {
    const p = pendientes.get(evento.data.id);
    if (!p) return;
    pendientes.delete(evento.data.id);
    if (evento.data.error || !evento.data.dispuesto) p.rechazar(new Error(evento.data.error ?? 'ELK no devolvió la disposición'));
    else p.resolver(evento.data.dispuesto);
  };
  trabajador.onerror = (evento) => {
    for (const p of pendientes.values()) p.rechazar(new Error(evento.message || 'el trabajador de ELK falló'));
    pendientes.clear();
    trabajador = null;
  };
  return trabajador;
}

export function disponer(clave: string, grafo: GrafoElk): Promise<{ children?: NodoElk[] }> {
  const guardada = guardadas.get(clave);
  if (guardada) return Promise.resolve(guardada);
  return new Promise((resolver, rechazar) => {
    let w: Worker;
    try { w = elTrabajador(); } catch (error) { rechazar(error as Error); return; }
    const id = ++siguiente;
    pendientes.set(id, {
      resolver: (d) => { guardadas.set(clave, d); resolver(d); },
      rechazar,
    });
    w.postMessage({ id, grafo });
  });
}
