import type { CapasPlano, ValorFase, VistaPlano } from '../../api/plano';

/**
 * 111:RF-35 a RF-38: el unifilar de React Flow y ELK, sin React ni ELK. Aquí solo se arma el grafo que ELK dispone y
 * los nodos y aristas que dibuja React Flow, con los códigos de la vista (111:RF-2). Ninguna regla eléctrica: las fases
 * son las de la fuente (`fases` de cada tramo) y las bandas de cada fase las decide el servidor (111:RF-37).
 *
 * La investigación del 2026-12-07 para reemplazar los grids de DIgSILENT eligió React Flow (MIT) con el algoritmo
 * `layered` de ELK (EPL-2.0): Sugiyama con rutas ortogonales y respeto del orden del modelo, el mismo enfoque de la
 * literatura para alimentadores casi radiales.
 */

/** 111:RF-38: por encima, la vista simple (React Flow aguanta del orden de mil nodos con fluidez). */
export const LIMITE_NODOS_FLUJO = 1500;
export const ANCHO_BARRA = 14;
export const ALTO_BARRA = 14;
export const LADO_MANIOBRA = 18;
export const ANCHO_SED = 22;
export const ALTO_SED = 22;

/** Las opciones de ELK: capas de la cabecera hacia la derecha, rutas ortogonales y el orden del servidor. */
export const OPCIONES_ELK: Record<string, string> = {
  'elk.algorithm': 'layered',
  'elk.direction': 'RIGHT',
  'elk.edgeRouting': 'ORTHOGONAL',
  'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
  'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF',
  'elk.spacing.nodeNode': '22',
  'elk.layered.spacing.nodeNodeBetweenLayers': '48',
  'elk.separateConnectedComponents': 'true',
};

export type NodoElk = { id: string; width: number; height: number; x?: number; y?: number };
export type AristaElk = { id: string; sources: string[]; targets: string[] };
export type GrafoElk = { id: string; layoutOptions: Record<string, string>; children: NodoElk[]; edges: AristaElk[] };

export type TipoNodo = 'barra' | 'maniobra' | 'sed';
export type NodoUnifilar = { id: string; tipo: TipoNodo; codigo: string; ancho: number; alto: number;
  /** La maniobra: su tramo y su estado; la SED: su barra. */
  tramo?: string; estado?: string; clase?: string; barra?: string; kva?: number | null };
export type AristaUnifilar = { id: string; codigo: string; desde: string; hasta: string; fases: Fases;
  /** La conexión de una SED con su barra: no es un tramo de la fuente. */
  conexion?: boolean };

export type Fases = { letras: string; numero: 0 | 1 | 2 | 3; clase: string; texto: string };

/**
 * 111:RF-36: las fases de un tramo como las da la fuente. Un tramo sin fases conocidas se dice, no se supone
 * trifásico.
 */
export function fasesDe(letras: string | null | undefined): Fases {
  const propias = ['A', 'B', 'C'].filter((f) => (letras ?? '').toUpperCase().includes(f)).join('');
  const numero = propias.length as 0 | 1 | 2 | 3;
  if (numero === 0) return { letras: '', numero, clase: 'unifilar-fases-desconocidas', texto: 'fases sin dato' };
  const nombre = numero === 3 ? 'trifásico' : numero === 2 ? 'bifásico' : 'monofásico';
  return { letras: propias, numero, clase: `unifilar-fases-${numero}`, texto: `${nombre} (${propias})` };
}

/** 111:RF-36: las fases que llegan a cada barra: las de sus tramos. */
export function fasesDeBarras(vista: VistaPlano): Map<string, Fases> {
  const letras = new Map<string, Set<string>>();
  for (const t of vista.tramos) {
    for (const b of [t.desde, t.hasta]) {
      const s = letras.get(b) ?? new Set<string>();
      for (const f of fasesDe(t.fases).letras) s.add(f);
      letras.set(b, s);
    }
  }
  return new Map([...letras].map(([b, s]) => [b, fasesDe([...s].sort().join(''))]));
}

/**
 * 111:RF-35: los nodos y las aristas del unifilar. Cada barra es un nodo; cada tramo, una arista; una maniobra sobre
 * un tramo parte su tramo en dos con su nodo de dos puertos; una maniobra en una barra se dibuja en la barra; cada SED
 * cuelga de su barra (o del extremo final de su tramo). Lo que no tiene sus dos extremos en la vista se cuenta.
 */
export function elementosUnifilar(vista: VistaPlano): {
  nodos: NodoUnifilar[]; aristas: AristaUnifilar[]; sinDibujar: string[]; maniobrasEnBarra: Map<string, string[]>;
} {
  const barras = new Set(vista.barras.map((b) => b.codigo));
  const nodos: NodoUnifilar[] = vista.barras.map((b) => ({ id: `b:${b.codigo}`, tipo: 'barra', codigo: b.codigo,
    ancho: ANCHO_BARRA, alto: ALTO_BARRA }));
  const enTramo = new Map<string, typeof vista.maniobras>();
  const maniobrasEnBarra = new Map<string, string[]>();
  for (const m of vista.maniobras) {
    if (m.tramo) enTramo.set(m.tramo, [...(enTramo.get(m.tramo) ?? []), m]);
    else if (m.barra) maniobrasEnBarra.set(m.barra, [...(maniobrasEnBarra.get(m.barra) ?? []), m.codigo]);
  }
  const aristas: AristaUnifilar[] = [];
  const sinDibujar: string[] = [];
  const vistas = new Set<string>();
  for (const t of vista.tramos) {
    if (!barras.has(t.desde) || !barras.has(t.hasta)) { sinDibujar.push(t.codigo); continue; }
    const fases = fasesDe(t.fases);
    // Una misma maniobra puede venir dos veces (una por extremo de su tramo): se dibuja una.
    const propias = (enTramo.get(t.codigo) ?? []).filter((m) => {
      if (vistas.has(m.codigo)) return false;
      vistas.add(m.codigo);
      return true;
    });
    let anterior = `b:${t.desde}`;
    propias.forEach((m, i) => {
      const id = `m:${m.codigo}`;
      nodos.push({ id, tipo: 'maniobra', codigo: m.codigo, ancho: LADO_MANIOBRA, alto: LADO_MANIOBRA, tramo: t.codigo,
        estado: m.estado, clase: m.clase });
      aristas.push({ id: `t:${t.codigo}:${i}`, codigo: t.codigo, desde: anterior, hasta: id, fases });
      anterior = id;
    });
    aristas.push({ id: `t:${t.codigo}:${propias.length}`, codigo: t.codigo, desde: anterior, hasta: `b:${t.hasta}`, fases });
  }
  const finDeTramo = new Map(vista.tramos.map((t) => [t.codigo, t.hasta]));
  // 111:RF-35: la fuente da una SED por carga (`model.seds`), así que dos cargas con el mismo `sed_code` traen dos
  // entradas con el mismo código. Con el id solo del código, ELK se quedaba con un nodo (su mapa de ids pisa el
  // primero) y React Flow chocaba las claves: una SED desaparecía sin aviso. En la misma barra es la misma SED y se
  // dibuja una vez; en otra barra, se dibuja también, con su barra en el id.
  const seds = new Set<string>();
  const codigosSed = new Set<string>();
  for (const s of vista.sed) {
    const barra = s.barra && barras.has(s.barra) ? s.barra : (s.tramo ? finDeTramo.get(s.tramo) : undefined);
    if (!barra || !barras.has(barra)) { sinDibujar.push(s.codigo); continue; }
    if (seds.has(`${s.codigo}|${barra}`)) continue;
    const sufijo = codigosSed.has(s.codigo) ? `@${barra}` : '';
    seds.add(`${s.codigo}|${barra}`);
    codigosSed.add(s.codigo);
    const id = `s:${s.codigo}${sufijo}`;
    nodos.push({ id, tipo: 'sed', codigo: s.codigo, ancho: ANCHO_SED, alto: ALTO_SED, barra, kva: s.kva });
    aristas.push({ id: `c:${s.codigo}${sufijo}`, codigo: s.codigo, desde: `b:${barra}`, hasta: id, fases: fasesDe(null),
      conexion: true });
  }
  return { nodos, aristas, sinDibujar, maniobrasEnBarra };
}

/** 111:RF-35: el grafo que dispone ELK, con la cabecera primero (el orden del modelo lo respeta `layered`). */
export function grafoElk(vista: VistaPlano, e = elementosUnifilar(vista)): GrafoElk {
  const fuente = vista.unifilar.fuente ? `b:${vista.unifilar.fuente}` : null;
  const orden = new Map(vista.unifilar.barras.map((b) => [`b:${b.codigo}`, b.nivel * 1e6 + b.orden]));
  const hijos = [...e.nodos].sort((a, b) => (a.id === fuente ? -1 : b.id === fuente ? 1 : 0)
    || (orden.get(a.id) ?? Number.MAX_SAFE_INTEGER) - (orden.get(b.id) ?? Number.MAX_SAFE_INTEGER));
  return {
    id: 'unifilar', layoutOptions: OPCIONES_ELK,
    children: hijos.map((n) => ({ id: n.id, width: n.ancho, height: n.alto })),
    edges: e.aristas.map((a) => ({ id: a.id, sources: [a.desde], targets: [a.hasta] })),
  };
}

/** 111:RF-38: la vista simple, y por qué, si la vista es demasiado grande para el esquema. */
export function motivoVistaSimple(vista: VistaPlano): string | null {
  const n = vista.barras.length + vista.maniobras.length + vista.sed.length;
  return n > LIMITE_NODOS_FLUJO
    ? `La vista tiene ${n} elementos, más de los ${LIMITE_NODOS_FLUJO} que el esquema dibuja con fluidez.`
    : null;
}

/** 111:RF-38: la disposición se guarda por vista: el mismo alimentador en la misma revisión no se recalcula. */
export function claveDisposicion(vista: VistaPlano): string {
  const revision = (vista as { revision?: string | null }).revision ?? '';
  return `${vista.alimentador}|${revision}|${vista.barras.length}|${vista.tramos.length}|${vista.maniobras.length}|${vista.sed.length}`;
}

/** Las posiciones de ELK por id de nodo (la esquina superior izquierda, como las usa React Flow). */
export function posicionesDe(dispuesto: { children?: NodoElk[] }): Map<string, { x: number; y: number }> {
  return new Map((dispuesto.children ?? []).map((n) => [n.id, { x: n.x ?? 0, y: n.y ?? 0 }]));
}

export type ValoresPorFase = { tension?: ValorFase[]; cargabilidad?: ValorFase[] };

/** 111:RF-37: los valores por fase de cada elemento, como los da el servidor. Sin flujo por fases, ninguno. */
export function valoresPorFase(capas: CapasPlano | null): Map<string, ValoresPorFase> {
  const salida = new Map<string, ValoresPorFase>();
  if (!capas?.pintable) return salida;
  for (const magnitud of ['tension', 'cargabilidad'] as const) {
    for (const e of capas.capas[magnitud]?.elementos ?? []) {
      if (!e.por_fase?.length) continue;
      salida.set(e.codigo, { ...(salida.get(e.codigo) ?? {}), [magnitud]: e.por_fase });
    }
  }
  return salida;
}

// Coma decimal, como el resto de la web y los informes (`resultados_plano._numero`).
const NUMERO = new Intl.NumberFormat('es', { maximumFractionDigits: 3, useGrouping: false });

/** 111:RF-37, RF-13: el texto de los valores por fase, con lo que incumple dicho en palabras. */
export function textoPorFase(valores: ValorFase[] | undefined, unidad: string): string {
  return (valores ?? []).map((v) => `${v.fase} ${NUMERO.format(v.valor)} ${unidad}${v.banda === 'normal' ? '' : ` (${v.banda})`}`)
    .join(' · ');
}

/** 111:RF-37: si alguna capa trae valores por fase. */
export function hayValoresPorFase(capas: CapasPlano | null): boolean {
  return valoresPorFase(capas).size > 0;
}

/**
 * 111:RF-37: qué dice la leyenda del flujo. «Equilibrado» solo si el servidor dice que el motor corrió el equilibrado
 * (`flujo`); que falten valores por fase no basta: los resultados de DIgSILENT no los traen aunque haya corrido un
 * desequilibrado, y el oráculo desequilibrado con todo sin alimentar tampoco. Entonces se dice que no hay valores por
 * fase, sin afirmar un flujo que nadie calculó.
 */
export function estadoFlujo(capas: CapasPlano | null): 'porFase' | 'equilibrado' | 'sinFases' | null {
  if (!capas?.pintable) return null;
  if (hayValoresPorFase(capas)) return 'porFase';
  return capas.flujo === 'equilibrado' ? 'equilibrado' : 'sinFases';
}

export type FilaFase = { fase: string; texto: string; banda: string; fuera: boolean };

/** 111:RF-37: cada fase en una fila, con su valor y la banda del servidor, para el inspector. */
export function filasPorFase(valores: ValorFase[] | undefined, unidad: string): FilaFase[] {
  return (valores ?? []).map((v) => ({ fase: v.fase, texto: `${NUMERO.format(v.valor)} ${unidad}`, banda: v.banda,
    fuera: v.banda !== 'normal' }));
}
