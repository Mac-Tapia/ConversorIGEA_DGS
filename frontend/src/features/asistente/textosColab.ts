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

export const BOTON_PREPARAR = 'Preparar y subir a Drive';
export const BOTON_PREVIA = 'Qué sale';
export const BOTON_ABRIR = 'Abrir Colab';
export const BOTON_TRAER = 'Traer los candidatos';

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
