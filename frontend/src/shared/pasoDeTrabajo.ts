import type { Job } from '../api/types';

/**
 * Dónde sale el aviso de cada trabajo (086:RF-70 a RF-75).
 *
 * Usuario, 2026-11-12: arriba de la web se apilaban «Trabajo interrumpido: Cargar / listar alimentadores» dos veces,
 * con la copia de datos, y «estos mensajes deberían aparecer en el numeral que corresponde de la web». Además, las dos
 * interrupciones ya no valían: después el mismo «Cargar / listar» terminó bien. Cada aviso va ahora al paso cuyo botón
 * lanza el trabajo, y uno resuelto por un trabajo posterior del mismo ámbito deja de mostrarse.
 */
export const PASOS = {
  entradas: { titulo: '1 · Entrada de datos', pestana: null },
  alimentadores: { titulo: '2 · Alimentadores', pestana: null },
  catalogo: { titulo: 'Catálogo de parámetros', pestana: 'catalog' },
  sistema: { titulo: 'Sistema completo', pestana: 'system' },
  'pf-proyecto': { titulo: 'Cargas en DIgSILENT → 1 · Proyecto', pestana: 'cargas' },
  'pf-calibracion': { titulo: 'Cargas en DIgSILENT → 2 · Alimentadores y calibración', pestana: 'cargas' },
  'pf-nuevas': { titulo: 'Cargas en DIgSILENT → 3 · Integración de nuevas', pestana: 'cargas' },
  'pf-obras': { titulo: 'Cargas en DIgSILENT → 4.1 · Obras de mejora', pestana: 'cargas' },
  'pf-estudios': { titulo: 'Cargas en DIgSILENT → 4.2 · Estudios', pestana: 'cargas' },
  'pf-transferencia': { titulo: 'Cargas en DIgSILENT → 4.3 · Transferencia de carga', pestana: 'cargas' },
  'pf-informes': { titulo: 'Cargas en DIgSILENT → 4.4 · Informes', pestana: 'cargas' },
  'pf-planificacion': { titulo: 'Cargas en DIgSILENT → 5 · Planificación', pestana: 'cargas' },
  asistente: { titulo: 'Asistente', pestana: 'asistente' },
  // 105: el tablero de la evolución de los clientes fijos, en su propia pestaña.
  'clientes-fijos': { titulo: 'Evolución de clientes fijos', pestana: 'clientes_fijos' },
  vnr: { titulo: 'Estudio VNR', pestana: 'vnr' },
  // 107 T13: el diagnóstico y el expediente del PIT, en su pestaña.
  pit: { titulo: 'Estudio PIT', pestana: 'pit' },
  // 108 T29: el estudio de costos del VAD, en su pestaña.
  vad: { titulo: 'Estudio VAD', pestana: 'vad' },
  // 111: el estudio de una variación del plano, en su pestaña.
  plano: { titulo: 'Plano de la red', pestana: 'plano' },
} as const;

export type PasoId = keyof typeof PASOS;

/**
 * 086:RF-70, RF-71: cada `kind` del servidor con el paso que lo lanza; `null`, la zona general de arriba. La prueba
 * `frontend/test/avisosEnSuPaso.test.mjs` lee los `submit` del servidor y falla si falta alguno.
 */
export const PASO_DE_TRABAJO: Record<string, PasoId | null> = {
  // 1 · Entrada de datos: las publicaciones oficiales de VNR-GIS.
  vnr_publications: 'entradas', vnr_download: 'entradas',
  // 109: la nube se maneja desde «Cuentas de nube», en la columna de la entrada de datos.
  nube_importar: 'entradas', nube_versiones: 'entradas', nube_traer: 'entradas',
  nube_publicar: 'entradas', nube_compartir: 'entradas',
  // 2 · Alimentadores: cargar, reconstruir, convertir, descargar e importar con su flujo.
  load: 'alimentadores', diagnose: 'alimentadores', reconstruct: 'alimentadores', convert: 'alimentadores',
  convert_group: 'alimentadores', archive: 'alimentadores', powerfactory: 'alimentadores',
  catalog: 'catalogo',
  clientes_fijos_evolucion: 'clientes-fijos',
  vnr_estudio: 'vnr',
  plano_estudiar: 'plano',
  system: 'sistema',
  // 086:RF-152: borrar las copias de prueba de DIgSILENT, desde la pestaña del sistema.
  pf_borrar_copias: 'sistema',
  // Cargas en DIgSILENT.
  pf_projects: 'pf-proyecto', pfd_diagnostico: 'pf-proyecto', pf_adoptar_fuente: 'pf-proyecto', pf_verificar_base: 'pf-proyecto',
  // 028:RF-49: el traslado de los cambios del operador va tras verificar el «Caso base» y antes de calibrar.
  pf_traslado_operador: 'pf-proyecto',
  // 022:RF-100: la actualización por diferencias del proyecto existente, también antes de calibrar.
  pf_actualizar_red: 'pf-proyecto',
  recalibrar: 'pf-calibracion', pf_escaneo: 'pf-calibracion', demanda_cabecera: 'pf-calibracion',
  demanda_comparar_fijas: 'pf-calibracion', demanda_clientes_index: 'pf-calibracion',
  demanda_cabecera_index: 'pf-calibracion', ajuste_simular: 'pf-calibracion', ajuste_aplicar: 'pf-calibracion',
  ajuste_transformadores: 'pf-calibracion',
  // 031:RF-31: la proyección anual que encola la carga de la medición va antes de calibrar; su aviso, en la calibración.
  proyeccion_anual: 'pf-calibracion',
  // 030:RF-25 (086:RF-162): la recalibración por año se sigue en la calibración, donde se lanza.
  recalibrar_anios: 'pf-calibracion',
  // 117:RF-12 (T13): sin DIgSILENT la calibración la hace el motor abierto, desde el mismo paso de la máxima.
  calibracion_abierta: 'pf-calibracion',
  pf_verificar: 'pf-nuevas', cargas_simular: 'pf-nuevas', cargas_aplicar: 'pf-nuevas', cargas_deshacer: 'pf-nuevas',
  obras_escalera: 'pf-nuevas', obras_con_proyecto: 'pf-nuevas', obras_retirar: 'pf-nuevas', set_nueva_operacion: 'pf-nuevas',
  // 114:RF-7: la propuesta del agente en sombra vive junto a las obras automáticas.
  agente_sombra: 'pf-nuevas',
  obras_bibliotecas: 'pf-obras', obras_simular: 'pf-obras', obras_aplicar: 'pf-obras',
  estudios: 'pf-estudios', estudio: 'pf-estudios', sesion: 'pf-estudios', guiones_listar: 'pf-estudios',
  guion_ejecutar: 'pf-estudios', protecciones_capacidades: 'pf-estudios', protecciones_fallas: 'pf-estudios',
  protecciones_ajustes: 'pf-estudios',
  mapa_cargas_digsilent: 'pf-nuevas', entradas_estudios: 'pf-estudios',
  datos_confiabilidad: 'pf-estudios',
  // 117: los estudios del motor abierto, los mismos de 4.2 sin DIgSILENT; su aviso, junto a los de DIgSILENT.
  estudio_abierto: 'pf-estudios',
  transferencia: 'pf-transferencia',
  informe_estudio: 'pf-informes', informe_factibilidad: 'pf-informes', informe_documentos: 'pf-informes',
  informe_trafo: 'pf-informes', informe_trafo_cargas: 'pf-informes',
  correo_envio: 'pf-informes',
  pide: 'pf-planificacion', pide_encadenado: 'pf-planificacion', pide_demanda: 'pf-planificacion', gemelo_aprender: 'pf-planificacion', gemelo_deriva: 'pf-planificacion',
  gemelo_pronostico: 'pf-planificacion', gemelo_temporal: 'pf-planificacion', gemelo_entrenar: 'pf-planificacion',
  gemelo_evaluar: 'pf-planificacion',
  // 107 T13: el diagnóstico de la red del área y el expediente del PIT se lanzan desde la pestaña «Estudio PIT», y su
  // aviso sale allí.
  pit_diagnostico: 'pit',
  pit_expediente: 'pit',
  // 107:RF-172: el flujo del .pfd del PIT, en la misma pestaña.
  pit_pfd: 'pit',
  // El F-100 del periodo nuevo se rehace solo al subir una de sus fuentes; su aviso sale en la misma pestaña.
  pit_f100: 'pit',
  asistente: 'asistente', asistente_control: 'asistente', asistente_interpretar: 'asistente',
  asistente_entrenar: 'asistente', asistente_mejora: 'asistente', asistente_indice: 'asistente', asistente_revision: 'asistente',
  agente_proyecto: 'asistente',
  // 113: «Preparar y subir a Drive» del panel «Entrenar en Colab Pro», dentro del asistente.
  colab_preparar: 'asistente',
  // 113:RF-163: «Construir el dataset regulatorio», en el mismo panel de Colab.
  dataset_regulatorio: 'asistente',
  // 108 T29: la empresa modelo y el Informe Definitivo del VAD se lanzan desde la pestaña «Estudio VAD» (también el
  // asistente usa la ruta de la empresa modelo); su aviso sale allí.
  vad_empresa_modelo: 'vad',
  vad_informe_definitivo: 'vad',
  // Sin botón propio en un paso: los lanza el servidor solo, o van al espacio aparte de VNR-GIS (`_vnr`).
  libros_nuevos: null, aprendizaje: null, download: null, vnr_export_cymdist: null, vnr_export_dgs: null,
  // 027:RF-83: el dataset del PIDE lo encola el servidor solo, al registrar el PIDE vigente de la empresa.
  pide_dataset: null,
  // 086:RF-85: la copia de los datos se lanza desde su aviso, en la zona general de arriba; su fallo sale allí.
  copia_datos: null,
};

/**
 * 086:RF-72: los que se repiten con sus mismos datos: no llevan más parámetro que el espacio. Uno con proyecto o
 * alimentadores elegidos se repite desde su botón, con lo que el operador tenga marcado.
 */
export const REPETIBLES = ['load', 'pf_projects', 'demanda_clientes_index', 'demanda_cabecera_index',
  'vnr_publications'] as const;

const cuando = (j: Job) => j.finished_at ?? j.created_at ?? 0;

const CON_AVISO = ['interrumpido', 'failed', 'cancelled'];

/** El paso de un trabajo; `aprendizaje:<huella>` es el tipo `aprendizaje`. Uno sin paso, `null`. */
export function pasoDeTrabajo(kind: string): PasoId | null {
  return PASO_DE_TRABAJO[kind.split(':')[0]] ?? null;
}

/**
 * 086:RF-73: el ámbito de un trabajo. El servidor escribe en el título el proyecto y los alimentadores
 * («Recalibrar · PROYECTO · AL299»); el reintento del vigilante añade « (reintento)» al mismo título.
 */
export function ambitoDe(j: Job): string {
  return `${j.workspace_id}\u0000${j.kind}\u0000${j.title.replace(/ \(reintento\)$/, '')}`;
}

/** 086:RF-73: después terminó bien otro del mismo tipo y ámbito. */
export function resuelto(j: Job, todos: Job[]): boolean {
  const ambito = ambitoDe(j);
  return todos.some((o) => o.id !== j.id && o.status === 'done' && (o.created_at ?? 0) > (j.created_at ?? 0)
    && ambitoDe(o) === ambito);
}

export type Calibraciones = Record<string, Record<string, { aplicada?: number | null }>>;

/**
 * 086:RF-190: uno interrumpido o cancelado de un proyecto que después se calibró ya no vale ni se retoma: lo que haya
 * que hacer parte de la calibración nueva. Uno fallido sigue avisando: su causa puede repetirse.
 */
export function superado(j: Job, calibraciones: Calibraciones = {}): boolean {
  const paso = pasoDeTrabajo(j.kind);
  if (!['interrumpido', 'cancelled'].includes(j.status) || !paso || PASOS[paso].pestana !== PASOS['pf-calibracion'].pestana) return false;
  return Object.entries(calibraciones).some(([clave, alimentadores]) => j.title.includes(clave.split('@')[0])
    && Object.values(alimentadores).some((c) => (c.aplicada ?? 0) > cuando(j)));
}

export interface Aviso {
  job: Job;
  /** Los anteriores del mismo ámbito, también sin resolver ni ver: un solo aviso, no uno por intento. */
  anteriores: Job[];
  paso: PasoId | null;
}

/** 086:RF-70, RF-73: los avisos sin ver ni resolver del espacio, uno por ámbito, el más reciente primero. */
export function avisosDeTrabajos(jobs: Record<string, Job>, espacio: string, vistos: readonly string[],
  calibraciones: Calibraciones = {}): Aviso[] {
  const todos = Object.values(jobs).filter((j) => j.workspace_id === espacio);
  const grupos = new Map<string, Job[]>();
  for (const j of todos) {
    if (!CON_AVISO.includes(j.status) || vistos.includes(j.id) || j.resuelto || resuelto(j, todos)
      || superado(j, calibraciones)) continue;
    const clave = ambitoDe(j);
    grupos.set(clave, [...(grupos.get(clave) ?? []), j]);
  }
  return [...grupos.values()]
    .map((g) => g.sort((a, b) => cuando(b) - cuando(a)))
    .map((g) => ({ job: g[0], anteriores: g.slice(1), paso: pasoDeTrabajo(g[0].kind) }))
    .sort((a, b) => cuando(b.job) - cuando(a.job));
}

/** 086:RF-71, RF-75: van arriba los que no tienen paso o cuyo paso está en una pestaña que hoy no se ofrece. */
export function esGeneral(a: Aviso, pestanas: readonly string[]): boolean {
  if (a.paso === null) return true;
  const pestana = PASOS[a.paso].pestana;
  return pestana !== null && !pestanas.includes(pestana);
}

/** 086:RF-75: cuántos avisos esperan en cada pestaña, para decirlo en su nombre. */
export function avisosPorPestana(avisos: Aviso[], pestanas: readonly string[]): Record<string, number> {
  const cuenta: Record<string, number> = {};
  for (const a of avisos) {
    const pestana = a.paso ? PASOS[a.paso].pestana : null;
    if (pestana && pestanas.includes(pestana)) cuenta[pestana] = (cuenta[pestana] ?? 0) + 1;
  }
  return cuenta;
}
