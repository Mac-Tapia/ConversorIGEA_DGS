/**
 * 113: los textos del panel «Entrenar en Colab Pro», aparte para probarlos sin React. El usuario, el 2026-11-28:
 * «debería ya estar listo y deberían ya servir esos botones para escoger y ejecutar desde ahí».
 */

export interface PreviaCorta {
  sale: string;
  no_sale: string;
  en_github: boolean;
  cambios_sin_commit: number;
}

export interface PaqueteHecho {
  paquete: string;
  ficheros: number;
  anonimizacion: string;
  avisos?: string[];
}

// 113:RF-129 (usuario, 2026-12-08: «un solo botón entrenar en Colab»): el clic sube el paquete y abre Colab.
export const BOTON_PREPARAR = 'Entrenar en Colab';
// 113:RF-165, RF-166 (usuario, 2026-12-09: «en la web solo debería estar el botón Open in Colab»): el único botón
// principal; sube cada familia lista (lo que hacía «Entrenar todo en Colab») y abre el cuaderno.
export const BOTON_COLAB = 'Abrir en Colab';
export const DETALLE = 'Detalle por familia';
export const BOTON_PREVIA = 'Qué sale';
// 113:RF-165: abre el cuaderno sin subir nada; antes «Abrir Colab», que se confundía con el botón principal.
export const BOTON_ABRIR = 'Solo abrir el cuaderno';
export const BOTON_TRAER = 'Traer los candidatos';

/** Una familia lista para preparar: con su dataset y, si entrena con la red del gemelo, con algún proyecto. */
function lista(f: { listo: boolean; proyectos: string[] | null }): boolean {
  return f.listo && (f.proyectos === null || f.proyectos.length > 0);
}

/** 113:RF-173: lo que sube «Abrir en Colab», todo en el mismo clic: lo listo que el criterio de reentreno recomienda
 * (dataset más amplio y necesidad). Una fila sin ``recomendada`` (servidor anterior) no sube. */
function sube(f: { listo: boolean; proyectos: string[] | null; recomendada?: boolean }): boolean {
  return lista(f) && f.recomendada === true;
}

/** 113:RF-168, RF-175: qué sube el botón; de cada familia que no está lista, por qué; y de cada lista que no sube, el
 * motivo del criterio de reentreno; sin rutas (RF-24). */
export function resumenColab(filas: { titulo: string; listo: boolean; falta?: string | null;
  proyectos: string[] | null; recomendada?: boolean; por_que?: string | null }[]):
  { sube: string; noListas: string[]; sinRecomendar: string[] } {
  const suben = filas.filter(sube);
  return {
    sube: suben.length > 0 ? `Sube: ${suben.map((f) => f.titulo).join(', ')}.`
      : 'Ninguna familia recomendada: abre el cuaderno con lo que ya está en Drive.',
    noListas: filas.filter((f) => !lista(f)).map((f) => `${f.titulo}: ${f.falta || 'sin proyecto con red.'}`),
    sinRecomendar: filas.filter((f) => lista(f) && !sube(f))
      .map((f) => `${f.titulo}: ${f.por_que || 'el criterio de reentreno no la recomienda.'}`),
  };
}

/** 113:RF-167: adónde va la pestaña del clic: el cuaderno del primer paquete que llegó a Drive o, si no llegó
 * ninguno, el de la revisión del programa (entrena lo que ya está en Drive); con el aviso que lo dice. */
export function destinoFinal(destino: { url: string | null }, cuaderno: string | null | undefined):
  { url: string | null; aviso: string } {
  if (destino.url) {
    return { url: destino.url, aviso: 'Colab abierto: «Entorno de ejecución → Ejecutar todo» cuando Drive sincronice.' };
  }
  if (cuaderno) return { url: cuaderno, aviso: 'Ningún paquete nuevo llegó a Drive (mira el Registro); Colab entrena lo que ya hay.' };
  return { url: null, aviso: 'Ningún paquete llegó a Drive y el cuaderno no se abre: mira el Registro.' };
}

/** El título del trabajo que lanza el botón; el mismo que da el servidor («Colab · <familia>»). */
export function tituloTrabajo(titulo: string): string {
  return `Colab · ${titulo}`;
}

/** Lo que sale y lo que se queda, en una línea, con lo que impediría a Colab ver el código. */
export function textoPrevia(p: PreviaCorta): string {
  const partes = [`Sale: ${p.sale}.`, `No sale: ${p.no_sale}.`];
  if (!p.en_github) partes.push('La revisión no está en GitHub: súbela antes.');
  if (p.cambios_sin_commit > 0) {
    partes.push(`${p.cambios_sin_commit} ${p.cambios_sin_commit === 1 ? 'cambio' : 'cambios'} sin commit: Colab no los verá.`);
  }
  return partes.join(' ');
}

/** El resultado del trabajo: nombre del paquete, sus ficheros y qué se anonimizó. */
export function textoPaquete(r: PaqueteHecho): string {
  const ficheros = `${r.ficheros} ${r.ficheros === 1 ? 'fichero' : 'ficheros'}`;
  return [`Paquete ${r.paquete} en Drive, ${ficheros}; ${r.anonimizacion}.`, ...(r.avisos ?? [])].join(' ');
}

/** Se prepara solo una fila con su dataset, con su proyecto si lo pide y sin otro trabajo del asistente en curso. */
export function puedePreparar(fila: { listo: boolean; proyectos: string[] | null }, proyecto: string,
  ocupado: boolean): boolean {
  if (!fila.listo || ocupado) return false;
  return fila.proyectos === null || fila.proyectos.includes(proyecto);
}

/** 113:RF-130, RF-173: lo que sale con «Abrir en Colab»: cada familia lista que el criterio de reentreno recomienda (antes, todas las listas: subían paquetes sin datos nuevos que la 113:RF-155 rechazaba), y en
 * las de la red del gemelo, la red de cada sistema eléctrico que el servidor elige (``sistemas``: la más reciente de
 * cada uno, de una sola fuente) en un mismo paquete, la primera como principal y las demás como ``otros``
 * (114:RF-123). Sin ninguna red de sistema, el proyecto más reciente solo: subir todos los del gemelo repetía redes y
 * mezclaba fuentes (08-12: ~100 proyectos). */
export function planTodo(filas: { familia: string; listo: boolean; proyectos: string[] | null;
  sistemas?: string[] | null; recomendada?: boolean }[]): { familia: string; proyecto: string | null; otros: string[] }[] {
  // Una familia de la red sin ningún proyecto no se lanza: el servidor la rechazaría (113:RF-131).
  return filas.filter(sube).map((f) => {
    if (f.proyectos === null) return { familia: f.familia, proyecto: null, otros: [] };
    const redes = f.sistemas && f.sistemas.length > 0 ? f.sistemas : [f.proyectos[f.proyectos.length - 1]];
    return { familia: f.familia, proyecto: redes[0], otros: redes.slice(1) };
  });
}

/** 113:RF-180: una familia cuyo paquete ya llegó a Drive en las últimas horas no se vuelve a preparar con el botón
 * principal: el 21-12 el pronóstico tardó 25 min en subir y, al recargar la página, volver a pulsar lo repetía. */
export const RECIENTE_S = 12 * 3600;
export function yaSubido(trabajos: { kind: string; title: string; status: string; finished_at?: number | null }[],
  titulo: string, ahora: number): boolean {
  return trabajos.some((j) => j.kind === 'colab_preparar' && j.title === tituloTrabajo(titulo) && j.status === 'done'
    && j.finished_at != null && ahora - j.finished_at <= RECIENTE_S);
}

/** 113:RF-179: la web admite un trabajo por carril y espacio (002:RF-41), así que las familias se lanzan una tras otra:
 * el 21-12 el clic lanzó las ocho juntas, siete volvieron con 409 y la pestaña de Colab se quedó en blanco. Un trabajo
 * recién lanzado que aún no llegó a la lista cuenta como en curso: si no, la siguiente familia chocaría con él. */
export function turnoColab(trabajos: ({ status: string } | undefined)[], pendientes: number): 'esperar' | 'lanzar' | 'fin' {
  if (trabajos.some((j) => !j || j.status === 'queued' || j.status === 'running')) return 'esperar';
  return pendientes > 0 ? 'lanzar' : 'fin';
}

/** 113:RF-129: qué hacer con la pestaña de Colab abierta al clic, según cómo acabaron los trabajos lanzados. */
export function destinoColab(trabajos: { status: string; result?: { colab?: string } | null }[]):
  { listo: boolean; url: string | null } {
  if (trabajos.length === 0 || trabajos.some((j) => j.status === 'queued' || j.status === 'running')) {
    return { listo: false, url: null };
  }
  const url = trabajos.find((j) => j.status === 'done' && j.result?.colab)?.result?.colab ?? null;
  return { listo: true, url };
}
