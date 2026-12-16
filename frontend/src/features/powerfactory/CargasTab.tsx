import type { Alternativa, AvanceDisco } from '../../api/types';
import { fmtNum, cuenta, plural } from '../../shared/formato';
import { alcanceDe, plazoDe, porCosto, sorteosDe, tensionDe, valleDe } from './alternativas';
import { aDelNodo, camposDePropuesta, medidaDelFormulario as medida, textoDeLaConexion } from './ubicacionCarga';
import { useContext, useEffect, useRef, useState } from 'react';
import { api, download } from '../../api/client';
import { useApp } from '../../shared/context';
import { AvisosTrabajo } from '../../shared/AvisosTrabajo';
import type {
  AjusteInforme, AjusteResultado, CalibradaCambiada, CasoBaseEstado, CasoBaseResultado, CargaConectada, CargaIntegrada, CargasFeederInforme,
  CargasInforme, CargasMotivo, CargasPlan, CargasResultado, ConexionDeLaCarga, ConProyectoAlimentador, ConProyectoResultado, Economia,
  EscaleraResultado, Job, PfInventario, PfProject, PropuestaUbicacion, UbicacionCarga, UbicacionRechazada,
  VerificarInforme, VerificarResultado,
} from '../../api/types';
import { estadoVinculoProyecto, textoCausaVinculo, usoDeLaFuente } from '../../shared/projectBinding';
import { AvisosLibros } from './AvisosLibros';
import { AvisosAntesDeLanzar } from './BotonesOperador';
import { DemandaMedida } from './DemandaMedida';
import { EstudiosAbiertosPanel } from './MotorAbierto';
import { alimentadoresConvertidos } from './motorAbiertoLogica';
import { DeshacerLotes } from './DeshacerLotes';
import { EstudiosPF } from './EstudiosPF';
import { MapaCargas } from './MapaCargas';
import { ObrasPF } from './ObrasPF';
import { PfWarning } from '../../shared/PfWarning';
import { ImportarPfd } from './ImportarPfd';
import { InformesPF } from './InformesPF';
import { OperacionSet } from './OperacionSet';
import { TransferenciaPF } from './TransferenciaPF';
import { GemeloPIDE } from './GemeloPIDE';
import { ProcedimientoNormaPIDE, useProcedimientoPide } from './ProcedimientoPIDE';
import { DESTINO, PrefijoPasos, SeguirDondeQuedo, TipoDeAnalisis, estadoConDisco, useProyectoDelEspacio, useTiposAnalisis, type EstadoPasos } from './TipoDeAnalisis';
import type { ClaveTipoAnalisis } from '../../api/types';
import { AvisoBeta, MarcaBeta } from '../../shared/MarcaBeta';
import { MarcaValidacion } from '../../shared/MarcaValidacion';
import { betaActiva } from '../../shared/edicion';
import { Ayuda, FileDrop, Modal, Toggle, useToast } from '../../shared/ui';
import { textoCapexVigente, type CapexVigente } from './capexVigente';
import { PropuestaAgente } from './PropuestaAgente';
import { RESUMEN_SIN_CARGAS, proyectoDeEstudio, textosObras, type CargaAplicadaEnDisco, ofrecerObrasEstadoActual, porQueSinObrasAutomaticas } from './obrasEstadoActual';
import { AvisosPlegables } from '../../shared/AvisosPlegables';

const ANIO = new Date().getFullYear();

/** Campos de la evaluación técnico-económica: [clave, etiqueta, valor inicial, ayuda]. */
const COSTOS: [keyof Economia['costos'], string, string, string][] = [
  ['sed_fijo_usd', 'Coste fijo por SED (US$)', '', 'Obra civil, montaje, protección.'],
  ['trafo_usd_por_kva', 'Transformador (US$/kVA)', '', 'Por kVA de placa.'],
  ['linea_usd_por_km', 'Enlace (US$/km)', '', 'Línea nueva hasta la barra de conexión.'],
  ['vida_util_anios', 'Vida útil (años)', '30', ''],
  ['valor_residual_pct', 'Valor residual (%)', '0', 'Del valor original, al final de la vida útil.'],
  ['om_pct_anual', 'O&M (% anual)', '0', 'De la inversión, cada año.'],
];
const TEC: [string, string, string, string][] = [
  ['inicio', 'Año inicial', String(ANIO), 'La etapa debe activarse dentro del periodo.'],
  ['fin', 'Año final', String(ANIO + 20), ''],
  ['interes_pct', 'Tasa de descuento (%)', '12', ''],
  ['perdidas_usd_kwh', 'Pérdidas en carga (US$/kWh)', '', 'Pérdidas que dependen de la carga.'],
  ['perdidas_vacio_usd_kwh', 'Pérdidas en vacío (US$/kWh)', '', 'Pérdidas del hierro de los transformadores.'],
];

/**
 * Campos del formulario de una carga nueva. Las claves son las cabeceras de la plantilla:
 * el servidor pasa el formulario por el mismo lector que el libro, así que aquí no se
 * valida nada (habría dos definiciones de «fila válida»).
 *
 * Spec 004, RF-46: la demanda se escribe como kW y FP; con los cuatro campos de potencia a
 * la vista el operador no sabía cuáles llenar; kVAR y kVA de demanda siguen en el libro.
 *
 * 008:RF-25 a RF-27 (cambia 004:RF-47, usuario, 2026-10-31): los campos están en el propio
 * numeral 3.2, con el nombre de la carga (la «descripción» del libro de planificación, que
 * aún no tiene SED) y la ubicación en UTM X/Y, como la escribe ese libro; el FP propone
 * 0,98, el de las escaladas. Lat/Lon, la barra, el kVA del transformador (sin él, el
 * normalizado que cubre la demanda, 004:RF-52), la línea y la BT van plegados (`mas`).
 */
const NUEVA_CAMPOS: { key: string; label: string; help?: string; required?: boolean; mas?: boolean }[] = [
  { key: 'nombre', label: 'Nombre de la carga nueva', required: true, help: 'P. ej. el cliente o el proyecto.' },
  { key: 'SED', label: 'Código de la SED', help: 'En blanco: la carga se llama por su nombre.' },
  // Spec 025, RF-45: obligatorio; sin él la carga se rechaza y se dice.
  { key: 'alimentador', label: 'Alimentador', required: true },
  { key: 'Kw', label: 'Potencia activa (kW)', required: true },
  { key: 'FP', label: 'Factor de potencia', required: true, help: 'Entre 0 y 1; se propone 0,98.' },
  { key: 'CoordX', label: 'UTM X (m)', required: true, help: 'Este.' },
  { key: 'CoordY', label: 'UTM Y (m)', required: true, help: 'Norte.' },
  { key: 'kVA_instalado', label: 'Transformador (kVA)', mas: true, help: 'En blanco: el normalizado que cubre la demanda.' },
  { key: 'Lat', label: 'Latitud (WGS84)', mas: true, help: 'En lugar de UTM X/Y.' },
  { key: 'Lon', label: 'Longitud (WGS84)', mas: true },
  { key: 'barra', label: 'Barra de conexión', mas: true, help: 'Solo para forzar una barra; si no, la más cercana.' },
  { key: 'tipo_linea', label: 'Tipo de línea del enlace', mas: true, help: 'En blanco o si no existe: el de la red.' },
  { key: 'tension_bt_kv', label: 'Tensión de baja (kV)', mas: true, help: 'En blanco: la de un transformador del alimentador.' },
];
const TEXTO = new Set(['nombre', 'SED', 'barra', 'alimentador', 'tipo_linea']);
/** 008:RF-27: el FP que se propone; el operador lo cambia. */
const FP_PROPUESTO = '0,98';

const vacio = (): Record<string, string> =>
  Object.fromEntries(NUEVA_CAMPOS.map((c) => [c.key, c.key === 'FP' ? FP_PROPUESTO : '']));

/**
 * La carga del formulario como la lee el servidor, o ``null`` si el operador no escribió nada
 * (el FP propuesto solo no es una carga). 008:RF-27: «0,98» y «0.98» valen igual; el
 * servidor recibe el punto. Los vacíos no se envían: el lector los trata como ausentes.
 */
export function cargaDelFormulario(values: Record<string, string>): Record<string, string> | null {
  const llenos: Record<string, string> = {};
  for (const [k, v] of Object.entries(values)) {
    const t = v.trim();
    if (t) llenos[k] = TEXTO.has(k) ? t : t.replace(',', '.');
  }
  const escrito = Object.keys(llenos).some((k) => k !== 'FP') || llenos.FP !== FP_PROPUESTO.replace(',', '.');
  return escrito && Object.keys(llenos).length ? llenos : null;
}

/** Dónde quedaría la carga del formulario según la última simulación de esa carga (008:RF-28). */
function ubicacionSimulada(job: Job | undefined, sed: string): { c?: CargaConectada; motivo?: string } | null {
  if (!job || job.status !== 'done' || !job.result) return null;
  const inf = (job.result as CargasResultado).informe;
  for (const f of inf.feeders) {
    const c = (f.crearian ?? []).find((x) => x.sed === sed);
    if (c) return { c };
  }
  const m = [...inf.no_creadas, ...inf.ambiguas, ...inf.sin_alimentador].find((x) => x.sed === sed);
  return { motivo: m?.motivo ?? inf.plan_errores_de_fila?.[0] ?? 'DIgSILENT no informó dónde se conectaría.' };
}

/** Estado del último flujo de carga del proyecto (spec 008, RF-20). */
interface EstadoFlujo {
  converge: boolean;
  /** De dónde sale: la verificación, el ajuste o la última integración aplicada. */
  fuente: string;
  cuando: number;
}

/**
 * El último flujo del proyecto entre la verificación, el ajuste aplicado y la
 * integración aplicada. Un ajuste converge si cada alimentador ajustado terminó con
 * cabecera medida y sin error: que no cuadre no impide integrar (spec 007, RF-34).
 */
export function estadoFlujo(jobs: Job[], project: string): EstadoFlujo | null {
  let mejor: EstadoFlujo | null = null;
  for (const j of jobs) {
    if (!j.result || j.status === 'failed' || !project) continue;
    const cuando = j.finished_at ?? j.created_at;
    let e: EstadoFlujo | null = null;
    if (j.kind === 'pf_verificar' && j.result.project === project) {
      e = { converge: Boolean(j.result.informe?.flujo?.converged), fuente: 'verificación', cuando };
    } else if ((j.kind === 'ajuste_aplicar' || j.kind === 'ajuste_transformadores') && j.result.project === project) {
      const informes = ((j.result.informes ?? [j.result.informe]) as AjusteInforme[]).filter((i) => !i.no_empezado);
      e = { converge: informes.length > 0 && informes.every((i) => !i.error && i.cabecera != null),
        fuente: 'ajuste a la máxima', cuando };
    } else if (j.kind === 'cargas_aplicar' && (j.result.project ?? j.result.informe?.project_path) === project
      && j.result.informe?.flujo) {
      e = { converge: Boolean(j.result.informe.flujo.converged), fuente: 'última integración', cuando };
    }
    if (e && (!mejor || e.cuando >= mejor.cuando)) mejor = e;
  }
  return mejor;
}

/**
 * Cargas en un proyecto que ya existe en DIgSILENT (specs 004, 006 y 008).
 *
 * Es un módulo aparte de la conversión: no pide entradas cargadas en el espacio, y por
 * eso la pestaña se ve siempre (spec 008, RF-1). Sigue el orden del trabajo del
 * operador: 1, el proyecto; 2, sus alimentadores y la calibración a la máxima de
 * cabecera; 3, verificar que converge e integrar lo nuevo. Qué SED coincide y dónde se
 * conecta cada carga nueva lo decide el guion dentro del proyecto.
 */
/**
 * «Cargas en DIgSILENT» y, con ``modulo``, las pestañas «Corto plazo», «PIDE» y «Largo plazo» (072, módulos): el MISMO
 * componente y los mismos pasos, nunca una copia. Con un módulo, el tipo queda fijo y solo se enseñan sus secciones.
 */
export function CargasTab({ modulo }: { modulo?: ClaveTipoAnalisis } = {}) {
  return (
    <PrefijoPasos.Provider value={modulo ? `${modulo}-` : ''}>
      <CargasTabCuerpo modulo={modulo} />
    </PrefijoPasos.Provider>
  );
}

function CargasTabCuerpo({ modulo }: { modulo?: ClaveTipoAnalisis }) {
  const { ws, run, startJob, active, jobs, health, pf, feeders: filasAlimentadores } = useApp();
  const pref = useContext(PrefijoPasos);
  // 117:RF-7, RF-12, RF-22 (T13): sin DIgSILENT no hay proyecto que elegir; se calibra y se estudia con el motor
  // abierto sobre los alimentadores convertidos del espacio.
  const sinMotorPf = Boolean(pf && !pf.available);
  const convertidos = alimentadoresConvertidos(filasAlimentadores);
  const [ordenAbierto, setOrdenAbierto] = useState<string[]>([]);
  // 072 (módulos): lo que enseña cada pestaña, de los pasos de su tipo (pasosDelTipo); sin módulo, todo.
  const verNuevas = !modulo || modulo === 'corto_plazo';
  const verObras = !modulo || modulo !== 'largo_plazo';
  const verPlan = !modulo || modulo !== 'corto_plazo';
  // 072:RF-45: el proyecto y sus alimentadores son del espacio, los mismos en las cuatro pestañas de DIgSILENT.
  const { project, order, setOrder, elegir } = useProyectoDelEspacio();
  const [buscaProyecto, setBuscaProyecto] = useState('');
  const [filter, setFilter] = useState('');
  const [demandas, setDemandas] = useState<File | null>(null);
  const [nuevas, setNuevas] = useState<File | null>(null);
  const [minima, setMinima] = useState('');
  // 030:RF-29: el libro con potencias por año se parte en una carga por año de ingreso.
  const [porParte, setPorParte] = useState(false);
  // 008:RF-25: el formulario está en la página; la carga es lo que tenga escrito.
  const [values, setValues] = useState<Record<string, string>>(vacio);
  const nueva = cargaDelFormulario(values);
  // 008:RF-28: el trabajo de «Conectar al NMT más cercano» de esta carga.
  const [conectarId, setConectarId] = useState<string | null>(null);
  const [plan, setPlan] = useState<CargasPlan | null>(null);
  // 004:RF-80: lo que la web midió de la carga del formulario: su rechazo con la propuesta, o su nodo más cercano.
  const [rechazoNueva, setRechazoNueva] = useState<UbicacionRechazada | null>(null);
  const [ubicacionNueva, setUbicacionNueva] = useState<UbicacionCarga | null>(null);
  const [tecOn, setTecOn] = useState(false);
  // Spec 007, RF-4: el operador puede quitar la base y aplicar sobre lo activo.
  const [sinBase, setSinBase] = useState(false);
  const [eco, setEco] = useState<Record<string, string>>(
    Object.fromEntries([...COSTOS, ...TEC].map(([k, , v]) => [k, v])));
  const toast = useToast();
  // 072:RF-29 y RF-43: el tipo es el de la pestaña del módulo; «Cargas en DIgSILENT» no lo vuelve a elegir (ni lo
  // recuerda del navegador): el corto plazo, el PIDE y el largo plazo tienen su pestaña.
  const tipo: ClaveTipoAnalisis | null = modulo ?? null;
  const [anioPresentacion, setAnioPresentacion] = useState('');
  const { tipos, error: errorTipos } = useTiposAnalisis(anioPresentacion);

  const hayNuevas = Boolean(nuevas || nueva);
  // 002:RF-40: cada paso mira el carril de su módulo; DIgSILENT lo turna el servidor y el trabajo dice a quién espera.
  const pfBusy = Boolean(active.cargas);
  const digsilentBusy = Boolean(active.digsilent);
  const obrasBusy = Boolean(active.obras);
  const todos = Object.values(jobs);

  // El resultado del último «Leer proyectos» que terminó bien. Usar la fuente del vínculo
  // devuelve la misma lista con el vínculo recalculado, sin volver a abrir DIgSILENT (018:RF-10).
  const lastRead = todos.filter((j) => (j.kind === 'pf_projects' || j.kind === 'pf_adoptar_fuente')
    && j.status === 'done').pop();
  // 018:RF-13: sin lectura en esta sesión (p. ej. tras reiniciar la web), la última guardada.
  const [guardado, setGuardado] = useState<PfInventario | null>(null);
  useEffect(() => {
    let vivo = true;
    api.pfProjectsGuardados(ws.id).then((r) => { if (vivo) setGuardado(r); }).catch(() => undefined);
    return () => { vivo = false; };
  }, [ws.id]);
  const inventario = (lastRead?.result ?? (guardado?.projects.length ? guardado : null)) as PfInventario | null;
  const projects = inventario?.projects ?? [];
  // El proyecto se identifica por su ruta en la carpeta: dos SI293 en subcarpetas
  // distintas son dos proyectos (spec 005, RF-16).
  const ruta = (p: PfProject) => p.path ?? p.name;
  const current = projects.find((p) => ruta(p) === project) ?? null;
  // 018:RF-19 ampliada: 4 y 5 pueden trabajar con otro proyecto de DIgSILENT, ya calibrado y ajustado allí.
  const [estudioProyecto, setEstudioProyecto] = useState('');
  const [estudioFeeders, setEstudioFeeders] = useState<string[]>([]);
  const estudio = proyectoDeEstudio(estudioProyecto, estudioFeeders, current ? project : '', order);
  const deEstudio = projects.find((p) => ruta(p) === estudio.proyecto) ?? null;
  const bindingState = estadoVinculoProyecto(current);
  const bindingBlocked = bindingState.bloqueado;
  const usoFuente = usoDeLaFuente(current);
  const adoptando = todos.some((j) => j.kind === 'pf_adoptar_fuente' && (j.status === 'queued' || j.status === 'running'));
  const adoptarFallo = todos.filter((j) => j.kind === 'pf_adoptar_fuente').pop();
  // 018:RF-11: sin fuente activa se usa la del vínculo sin preguntar; una vez por proyecto,
  // para que un fallo no se repita en bucle.
  const adoptados = useRef(new Set<string>());
  useEffect(() => {
    if (!current || usoFuente !== 'automatico' || adoptando || active.digsilent) return;
    const clave = ruta(current);
    if (adoptados.current.has(clave)) return;
    adoptados.current.add(clave);
    void startJob(() => api.pfAdoptarFuente(ws.id, clave));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current, usoFuente, adoptando, active.digsilent]);
  // RF-4: filtrar por parte de la ruta; el elegido sigue en la lista aunque no coincida.
  const q = buscaProyecto.trim().toLowerCase();
  const filtrados = projects.filter((p) => !q || ruta(p).toLowerCase().includes(q) || ruta(p) === project);
  // Un trabajo cancelado también deja informe: dice qué alimentadores no se empezaron.
  const lastRun = todos
    .filter((j) => (j.kind === 'cargas_simular' || j.kind === 'cargas_aplicar') && j.result)
    .pop();
  const resultado = (lastRun?.result ?? null) as CargasResultado | null;
  // Spec 025, RF-44: la última escalera de obras sobre el proyecto de ese informe.
  const lastEscalera = todos.filter((j) => j.kind === 'obras_escalera' && j.result
    && (j.result as EscaleraResultado).project === resultado?.informe.project).pop();
  const escalera = (lastEscalera?.result ?? null) as EscaleraResultado | null;
  // Spec 042: la última optimización de «Con proyecto» de ese proyecto.
  const lastConProyecto = todos.filter((j) => j.kind === 'obras_con_proyecto' && j.result
    // 086:RF-77: sin cargas integradas, la del proyecto abierto (obras para el estado actual).
    && (j.result as ConProyectoResultado).escalera_por_cargas?.project === (resultado?.informe.project ?? project)).pop();
  const conProyecto = (lastConProyecto?.result ?? null) as ConProyectoResultado | null;
  const flujo = estadoFlujo(todos, project);
  const lastCheck = todos.filter((j) => j.kind === 'pf_verificar' && j.result?.project === project).pop();
  const verificado = (lastCheck?.result ?? null) as VerificarResultado | null;
  // Spec 015: el «Caso base» de cada alimentador. La última verificación manda sobre el
  // estado leído con «Leer proyectos», que puede ser de antes.
  const lastBase = todos.filter((j) => j.kind === 'pf_verificar_base' && j.result?.project === project).pop();
  const casoBaseRes = (lastBase?.result ?? null) as CasoBaseResultado | null;
  const estadoBase: Record<string, CasoBaseEstado> = { ...(current?.binding?.native_reread.caso_base ?? {}) };
  for (const x of casoBaseRes?.feeders ?? []) {
    estadoBase[x.feeder] = { status: x.status, fallos: [], flujo: x.flujo,
      comprobaciones: Object.fromEntries(Object.entries(x.comprobaciones ?? {}).map(([k, v]) => [k, v.pass])) };
  }
  // 078:RF-17: el flujo no bloquea la calibración (015:RF-40); lo físico, sí.
  const sinVerificar = order.filter((f) => !CALIBRAN.includes(estadoBase[f]?.status));
  // Spec 007, RF-1: la base es el último ajuste aplicado de este proyecto. RF-40: sin ninguno
  // en la sesión (tras reiniciar la web u otro espacio), el último guardado en disco.
  const [ajusteDisco, setAjusteDisco] = useState<Job | null>(null);
  // 042:RF-113: el libro CAPEX vigente, para la casilla en blanco de las obras.
  const [capexVigente, setCapexVigente] = useState<CapexVigente | null>(null);
  useEffect(() => { let vivo = true; api.capexVigente(ws.id).then((r) => { if (vivo) setCapexVigente(r.vigente ?? null); })
    .catch(() => undefined); return () => { vivo = false; }; }, [ws.id]);
  // 072:RF-33: lo demás que consta en disco (cargas, flujos de «Con proyecto», informes).
  const [avanceDisco, setAvanceDisco] = useState<AvanceDisco | null>(null);
  // Un trabajo terminado en esta sesión cambia lo que hay en disco: se vuelve a leer.
  const terminados = todos.filter((j) => j.status === 'done').length;
  // 072:RF-113: en «PIDE» y «Largo plazo», los pasos de la norma (biblioteca normativa) con lo que tiene el espacio.
  const tipoNorma = modulo === 'pide' || modulo === 'largo_plazo' ? modulo : null;
  const { proc: procNorma, error: errorNorma } = useProcedimientoPide(project, tipoNorma, anioPresentacion, terminados);
  const anioDeducido = procNorma && procNorma.origen_anio !== 'escrito' ? procNorma.anio_presentacion : null;
  useEffect(() => {
    setAjusteDisco(null);
    setAvanceDisco(null);
    if (!project) return;
    let vivo = true;
    api.ajusteUltimo(ws.id, project).then(({ ajuste, avance }) => {
      if (vivo) setAvanceDisco(avance ?? null);
      if (!vivo || !ajuste) return;
      setAjusteDisco({ id: ajuste.id, kind: 'ajuste_aplicar', title: 'Ajuste guardado', workspace_id: ws.id,
        lane: 'calibracion', usa_digsilent: true, status: 'done', progress: null, result: ajuste, error: null,
        created_at: ajuste.finished_at, started_at: null, finished_at: ajuste.finished_at, cancel_requested: false });
    }).catch(() => undefined);
    return () => { vivo = false; };
  }, [ws.id, project, terminados]);
  // Spec 020, RF-28: los transformadores nuevos recalibran; su ajuste también hace de base.
  const baseJob = todos.filter((j) => (j.kind === 'ajuste_aplicar' || j.kind === 'ajuste_transformadores')
    && j.result?.project === project
    && j.status !== 'failed').pop() ?? ajusteDisco ?? undefined;
  const ajusteBase = (baseJob?.result ?? null) as AjusteResultado | null;
  const informesBase = ajusteBase ? (ajusteBase.informes ?? [ajusteBase.informe]) : [];
  const conBase = Boolean(baseJob) && !sinBase
    && informesBase.some((i) => !i.error && !i.no_empezado);
  // Un ajuste nuevo vuelve a proponerse como base aunque se quitara la anterior.
  useEffect(() => { setSinBase(false); setPlan(null); }, [baseJob?.id]);

  const visible = (current?.feeders ?? []).filter((f) => f.toLowerCase().includes(filter.trim().toLowerCase()));
  const toggle = (f: string) => setOrder((o) => (o.includes(f) ? o.filter((x) => x !== f) : [...o, f]));
  // RF-6: al elegir un proyecto se marcan todos sus alimentadores.
  const choose = (name: string) => {
    elegir(name, projects.find((p) => ruta(p) === name)?.feeders ?? []);
    setPlan(null);
  };

  /** Solo convierte texto a número; las reglas las valida la API (economia.py). */
  const economia = (): Economia | null | undefined => {
    if (!tecOn || !hayNuevas) return null;
    const num = (k: string) => Number((eco[k] ?? '').trim().replace(',', '.') || '0');
    const malos = [...COSTOS, ...TEC].filter(([k]) => Number.isNaN(num(k))).map(([, l]) => l);
    if (malos.length) { toast('error', 'Dato no numérico', malos.join(', ')); return undefined; }
    return {
      costos: Object.fromEntries(COSTOS.map(([k]) => [k, num(k)])) as Economia['costos'],
      tec: {
        inicio: num('inicio'), fin: num('fin'), interes_pct: num('interes_pct'),
        perdidas_usd_kwh: num('perdidas_usd_kwh'), perdidas_vacio_usd_kwh: num('perdidas_vacio_usd_kwh'),
        puntos: 'anual',
      },
    };
  };

  const prepare = async () => {
    const e = economia();
    if (e === undefined) return;
    const m = minima.trim().replace(',', '.');
    const p = await run(() => api.cargasPlan(ws.id, project, order, demandas, nuevas, nueva, e,
      conBase ? baseJob!.id : null, m === '' ? null : Number(m), porParte && !!nuevas));
    if (p) { setPlan(p); medidaDelFormulario(p); }
  };

  /** 004:RF-80: el rechazo o el nodo más cercano de la carga del formulario, junto al formulario. */
  const medidaDelFormulario = (p: CargasPlan) => {
    const { rechazo, ubicacion } = medida(p);
    setRechazoNueva(rechazo);
    setUbicacionNueva(ubicacion);
  };

  /** 004:RF-74: la propuesta se copia en el formulario solo si el operador la elige; luego se vuelve a revisar. */
  const usarPropuesta = (pr: PropuestaUbicacion) => {
    setValues((v) => ({ ...v, ...camposDePropuesta(pr) }));
    setPlan(null);
    setConectarId(null);
    setRechazoNueva(null);
    setUbicacionNueva(null);
  };

  const ejecutar = async (simular: boolean) => {
    if (!plan) return;
    const job = await startJob(() => (simular ? api.cargasSimular : api.cargasAplicar)(ws.id, plan.token));
    if (job) setPlan(null);
  };

  const cambiarNueva = (key: string, valor: string) => {
    setValues((v) => ({ ...v, [key]: valor }));
    setPlan(null);
    setConectarId(null);
    setRechazoNueva(null);
    setUbicacionNueva(null);
  };

  // 008:RF-26: CoordX/CoordY se pasan a GPS con el CRS del espacio o del perfil de empresa.
  const crs = ws.options.source_crs || health.perfil_empresa?.crs_origen || '';
  const alimentadoresNueva = order.length ? order : (current?.feeders ?? []);
  const nombreNueva = nueva ? (nueva.SED || nueva.nombre || '') : '';
  const ubicada = Boolean(nueva && ((nueva.CoordX && nueva.CoordY) || (nueva.Lat && nueva.Lon) || nueva.barra));
  const faltaParaConectar = !nueva ? 'Escriba la carga.'
    : !nombreNueva ? 'Falta el nombre de la carga.'
      : !nueva.alimentador ? 'Elija el alimentador.'
        : !nueva.Kw ? 'Falta la potencia (kW).'
          : !ubicada ? 'Faltan las coordenadas UTM X e Y.' : '';
  const conectarJob = conectarId ? jobs[conectarId] : undefined;
  const ubicacion = ubicacionSimulada(conectarJob, nombreNueva);

  /**
   * 008:RF-28: simula solo esta carga en su alimentador, sin escribir en el proyecto. El nodo
   * lo elige el guion con la misma regla que al aplicar (016:RF-78); aquí no se duplica.
   */
  const conectar = async () => {
    if (!nueva || faltaParaConectar) return;
    const m = minima.trim().replace(',', '.');
    const p = await run(() => api.cargasPlan(ws.id, project, [nueva.alimentador], null, null, nueva, null,
      conBase ? baseJob!.id : null, m === '' ? null : Number(m)));
    if (!p) return;
    medidaDelFormulario(p);
    if (!p.applicable) {
      toast('error', 'La carga no se puede conectar', p.row_errors.join(' · ') || 'Revise los datos.');
      return;
    }
    const job = await startJob(() => api.cargasSimular(ws.id, p.token));
    if (job) setConectarId(job.id);
  };

  const campoNueva = (c: (typeof NUEVA_CAMPOS)[number]) => (
    <label key={c.key} className="field">
      <span>{c.label}{c.required && <span className="req">*</span>}</span>
      {c.key === 'alimentador' ? (
        <select value={values.alimentador} onChange={(e) => cambiarNueva('alimentador', e.target.value)}>
          <option value="">— elija —</option>
          {alimentadoresNueva.map((f) => <option key={f} value={f}>{f}</option>)}
        </select>
      ) : (
        <input value={values[c.key]} inputMode={TEXTO.has(c.key) ? undefined : 'decimal'}
          onChange={(e) => cambiarNueva(c.key, e.target.value)} />
      )}
      {c.help && <small className="muted">{c.help}</small>}
      {c.key === 'CoordX' && !crs && (
        <small className="alert alert-warn">Sin CRS de origen: elíjalo en Opciones o en el perfil de empresa, o use
          Lat/Lon en «Más opciones».</small>
      )}
    </label>
  );

  const plantilla = (tipo: 'demandas' | 'nuevas') => (
    <span className="row">
      <button className="btn btn-sm btn-ghost" onClick={() => run(() => download(api.cargasPlantillaUrl(ws.id, tipo, 'xlsx')))}>Plantilla Excel</button>
      <button className="btn btn-sm btn-ghost" onClick={() => run(() => download(api.cargasPlantillaUrl(ws.id, tipo, 'csv')))}>CSV</button>
    </span>
  );
  // RF-20: aplicar solo con el último flujo del proyecto convergido; simular, siempre (RF-21).
  const porQueNoAplicar = !flujo
    ? 'Verifique antes la convergencia (3.0) o ajuste a la máxima en el paso 2.'
    : !flujo.converge ? `El último flujo del proyecto (${flujo.fuente}) no converge: corríjalo y vuelva a verificar.` : '';
  const quien = order.length === 1 ? order[0] : `${order.length} alimentadores`;
  // 072:RF-33: lo que consta de cada paso, con los trabajos de este proyecto en la sesión.
  const delProyecto = (kind: string) => todos.some((j) => j.kind === kind && j.status === 'done'
    && (j.result as { project?: string } | null)?.project === project);
  const ultimoPide = todos.filter((j) => j.kind === 'pide' && j.status === 'done'
    && (j.result as { project?: string } | null)?.project === project).pop();
  const plazoPide = (ultimoPide?.result as { plazo?: string | null; modo?: string } | null) ?? null;
  const estadoSesion: EstadoPasos = {
    proyecto: Boolean(current), alimentadores: order.length > 0,
    calibrado: Boolean(baseJob) && informesBase.some((i) => !i.error && !i.no_empezado),
    cargas: resultado?.informe.project === project && resultado?.informe.modo !== 'simular',
    conProyecto: Boolean(escalera || conProyecto) || delProyecto('obras_aplicar'),
    informes: todos.some((j) => (j.kind === 'informe_estudio' || j.kind === 'informe_factibilidad') && j.status === 'done'),
    pide: Boolean(plazoPide) && plazoPide?.plazo !== 'largo_plazo',
    largo: plazoPide?.plazo === 'largo_plazo',
  };
  const estadoPasos = estadoConDisco(estadoSesion, avanceDisco, order);
  // 086:RF-141: una simulación no escribe nada ni trae la escalera en su resultado: solo tapa el bloque de obras
  // automáticas una aplicación real de cargas en este proyecto (2026-11-27, SEN0001 de LL202 simulada).
  const paraObras = { proyecto: current ? project : null, alimentadores: order, calibrado: estadoPasos.calibrado,
    proyectoDeCargas: resultado && resultado.informe.modo !== 'simular' ? resultado.informe.project ?? null : null };
  const sinObrasAutomaticas = porQueSinObrasAutomaticas(paraObras);
  // 042:RF-114 (usuario, 2026-12-03: «no debe haber dos botones repetidos»): el «Con proyecto» optimizado, con sus
  // «Aplicar en «Con proyecto»», se ve en un solo sitio. Con una simulación de cargas en pantalla y el bloque de obras del
  // estado actual abierto, salía dos veces, con los mismos botones en las dos tablas.
  const obrasEnSuBloque = verObras && ofrecerObrasEstadoActual(paraObras);
  const calibrados = informesBase.filter((i) => !i.error && !i.no_empezado).map((i) => i.feeder);

  return (
    <div className="module">
      <Ayuda>Trabaja sobre un proyecto que <strong>ya existe</strong> en DIgSILENT, sin convertir nada: verifica
        el «Caso base», calibra las demandas a la máxima de cabecera en «Sin proyecto» y, sobre esa red, integra
        demandas y cargas nuevas en «Con proyecto», cada carga nueva en su <strong>variación</strong>.</Ayuda>
      <PfWarning />

      {/* 072:RF-43: el recuadro del tipo (fijo, con su ficha, su norma y sus pasos) solo en la pestaña de su módulo. */}
      {modulo && <TipoDeAnalisis tipo={tipo} onTipo={() => undefined} fijo
        anio={anioPresentacion} onAnio={setAnioPresentacion} tipos={tipos} error={errorTipos}
        estado={estadoPasos} planificacion anioDeducido={anioDeducido} />}
      {tipoNorma && <div className="step-box"><ProcedimientoNormaPIDE proc={procNorma} error={errorNorma} /></div>}
      {current && <SeguirDondeQuedo avance={avanceDisco} calibrados={calibrados} order={order} />}

      <div className="step-box" id={pref + DESTINO.proyecto} tabIndex={-1}>
        <h3>1 · Proyecto de DIgSILENT</h3>
        <div className="row">
          <button className="btn" disabled={digsilentBusy} onClick={() => startJob(() => api.pfProjects(ws.id))}>
            {projects.length ? 'Volver a leer proyectos' : 'Leer proyectos de DIgSILENT'}
          </button>
        </div>
        {/* 086:RF-70: cada paso con los avisos de los trabajos que lanza. */}
        <AvisosTrabajo paso="pf-proyecto" />
        {/* 004:RF-118: un .pfd se importa en la carpeta de la empresa; después se vuelve a leer la lista. */}
        <ImportarPfd onImportado={() => void startJob(() => api.pfProjects(ws.id))} />
        {projects.length > 0 ? (
          <div className="row">
            <label className="field">
              <span>Buscar</span>
              <input className="search" type="search" placeholder="parte del nombre o de la carpeta…" value={buscaProyecto}
                onChange={(e) => setBuscaProyecto(e.target.value)} />
            </label>
            <label className="field">
              <span>Proyecto ({filtrados.length} de {projects.length})</span>
              <select value={project} onChange={(e) => choose(e.target.value)}>
                <option value="">— elija un proyecto —</option>
                {filtrados.map((p) => (
                  <option key={ruta(p)} value={ruta(p)}>
                    {ruta(p).split('/').join(' / ')} ({p.feeders.length} alim.)
                  </option>
                ))}
              </select>
            </label>
          </div>
        ) : !inventario?.aviso && (
          <small className="muted">Lee los proyectos de la carpeta de importación de DIgSILENT.</small>
        )}
        {projects.length > 0 && q && !projects.some((p) => ruta(p).toLowerCase().includes(q)) && (
          <small className="alert alert-warn">Ningún proyecto coincide con «{buscaProyecto.trim()}».</small>
        )}
        {inventario?.aviso && <small className="alert alert-warn">{inventario.aviso}</small>}
        {inventario?.exists && inventario.folder && (
          <small className="muted">
            Carpeta «{inventario.folder}»{projects.length ? '' : ': sin proyectos todavía'}.
          </small>
        )}
        {current?.binding && !current.binding_blocked_reason ? (
          <div className="callout">
            <strong>Proyecto vinculado y relectura identificada</strong>
            <div className="kv-grid">
              <span>Ejecución fuente</span><code>{current.binding.source_run_id}</code>
              <span>Huella fuente</span><code>{current.binding.source_fingerprint.slice(0, 12)}…</code>
              <span>Alimentadores</span><span>{current.binding.feeders.join(', ')}</span>
              <span>Última relectura nativa</span>
              <span>{current.binding.native_reread.status} · {current.binding.native_inventory_sha256.slice(0, 12)}…
                {current.native_reread_at ? ` · ${new Date(current.native_reread_at * 1000).toLocaleString('es-PE')}` : ''}</span>
            </div>
            {current.native_warning && <small className="alert alert-warn">{current.native_warning}</small>}
            {(current.binding_warnings ?? []).map((warning) => (
              <div className="alert alert-warn" key={warning.code}>
                <strong>{warning.message}</strong>
                {warning.elements.length > 0 && (
                  <details>
                    <summary>{cuenta(warning.elements.length, 'elemento modificado', 'elementos modificados')}</summary>
                    <ul className="small">{warning.elements.map((element) => (
                      <li key={`${element.change}:${element.class}:${element.full_name}`}>
                        {element.change === 'added' ? 'Agregado' : element.change === 'removed' ? 'Eliminado' : 'Modificado'}:
                        {' '}<code>{element.class}</code> {element.full_name}
                      </li>
                    ))}</ul>
                  </details>
                )}
              </div>
            ))}
          </div>
        ) : current && (adoptando || usoFuente === 'automatico') ? (
          <small className="alert">Usando en este espacio la ejecución fuente con la que se aceptó el proyecto
            ({current.binding?.source_run_id})…</small>
        ) : current && usoFuente === 'boton' ? (
          <div className="alert alert-warn">
            <p>{textoCausaVinculo(current)}</p>
            <button className="btn btn-sm" disabled={Boolean(active.digsilent)}
              onClick={() => startJob(() => api.pfAdoptarFuente(ws.id, ruta(current)))}>
              Usar la fuente con la que se aceptó ({current.binding?.source_run_id})
            </button>
            <small className="muted"> Las entradas cargadas aquí no se tocan; solo cambia la ejecución activa.</small>
          </div>
        ) : current ? (
          <small className="alert alert-warn">
            {adoptarFallo?.status === 'failed' && adoptarFallo.error ? `${adoptarFallo.error} ` : ''}
            {textoCausaVinculo(current)}
          </small>
        ) : null}
        {current?.binding && !bindingBlocked && (
          <>
            <h4>1.1 · Caso base</h4>
            <Ayuda>El modelo físico se verifica frente al archivo original: GPS y trazado, conexiones, diagrama
              y capacidades. El grupo de conexión y la tensión de baja de las SED se corrigen solos. La convergencia se prueba
              al importar el DGS (antes, con el oráculo y las cargas del archivo); aquí no se corre el flujo. Si falla algo
              físico, corríjalo en el «Caso base» de DIgSILENT y vuelva a verificar; sin él verificado no se calibra.</Ayuda>
            <div className="row">
              <button className="btn" disabled={digsilentBusy || !order.length}
                onClick={() => startJob(() => api.pfVerificarBase(ws.id, project, order))}
                title="Lee y compara; solo corrige el grupo y la tensión de baja de los transformadores">
                Verificar el Caso base{order.length ? ` (${quien})` : ''}
              </button>
            </div>
            <CasoBase estado={estadoBase} ultimo={casoBaseRes} />
          </>
        )}
      </div>

      <fieldset disabled={bindingBlocked} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
      <div className="step-box" id={pref + DESTINO.calibracion} tabIndex={-1}>
        <h3>2 · Alimentadores y calibración{current ? ` de ${current.name}` : ''} <MarcaValidacion estudio="calibracion" motor="digsilent" /></h3>
        <AvisosTrabajo paso="pf-calibracion" />
        {!current ? <>{sinMotorPf ? <>
          {/* 117:RF-7, RF-12 (T13): sin DIgSILENT, los alimentadores convertidos y la calibración abierta. */}
          <Ayuda>DIgSILENT no está en este equipo: se calibra con el motor abierto, sobre la red de los alimentadores
            convertidos, con la máxima de cabecera de sus libros.</Ayuda>
          {convertidos.length === 0 ? <p className="muted">Convierta antes los alimentadores (pestaña «Conversión»).</p> : <>
            <div className="toolbar">
              <button className="btn btn-sm btn-ghost" onClick={() => setOrdenAbierto(convertidos)}>Marcar todos</button>
              <button className="btn btn-sm btn-ghost" disabled={!ordenAbierto.length} onClick={() => setOrdenAbierto([])}>Ninguno</button>
              <span className="muted">{ordenAbierto.length} de {convertidos.length} {plural(ordenAbierto.length, 'marcado', 'marcados')}</span>
            </div>
            <div className="chips" role="group" aria-label="Alimentadores convertidos">
              {convertidos.map((f) => (
                <button key={f} type="button" className={`chip ${ordenAbierto.includes(f) ? 'on' : ''}`}
                  aria-pressed={ordenAbierto.includes(f)}
                  onClick={() => setOrdenAbierto((o) => (o.includes(f) ? o.filter((x) => x !== f) : [...o, f]))}>{f}</button>
              ))}
            </div>
          </>}
          {/* Sin proyecto, las novedades de los libros las enseña aquí DemandaMedida (2.1), no la pestaña: nunca las dos (104:RF-20). */}
          <DemandaMedida project="" feeders={ordenAbierto} abierto />
        </> : <>
          <p className="muted">Elija un proyecto en el paso 1.</p>
          {/* 104:RF-20: los libros son del espacio, no del proyecto: sin proyecto elegido, sus novedades se ven aquí, en
              «Cargas en DIgSILENT»; con proyecto, en «2.1 · Libros de medición» (DemandaMedida). Nunca las dos. */}
          {!modulo && <AvisosLibros />}
        </>}</> : <>
          <Ayuda>Se calibran y se integran los alimentadores marcados, en el orden en que se marcan. El instante de
            la máxima lo decide el tipo de análisis que se elija abajo: alimentadores, SET o sistema eléctrico.</Ayuda>
          <div className="toolbar">
            <input className="search" type="search" placeholder="Filtrar alimentadores…" value={filter}
              onChange={(e) => setFilter(e.target.value)} />
            <button className="btn btn-sm btn-ghost" onClick={() =>
              setOrder((o) => [...o, ...visible.filter((f) => !o.includes(f))])}>Marcar los visibles</button>
            <button className="btn btn-sm btn-ghost" disabled={!order.length} onClick={() => setOrder([])}>Ninguno</button>
            <span className="muted">{order.length} de {current.feeders.length} {plural(order.length, 'marcado', 'marcados')}</span>
          </div>
          {current.feeders.length === 0 ? (
            <p className="empty">El proyecto no tiene alimentadores (ElmFeeder ni redes).</p>
          ) : (
            <div className="chips">
              {visible.map((f) => {
                const n = order.indexOf(f);
                return (
                  <button key={f} className={`chip ${n >= 0 ? 'on' : ''}`} onClick={() => toggle(f)}
                    title="El número es el orden de calibración e integración">
                    {n >= 0 ? `${n + 1}. ` : ''}{f}
                  </button>
                );
              })}
            </div>
          )}
          {bindingBlocked && (
            // Sin vínculo no aparece el paso 1.1, así que «verifíquelos en 1.1» apuntaría a nada.
            <small className="alert alert-warn">Todavía no se puede calibrar este proyecto: vea el aviso del paso 1.</small>
          )}
          {!bindingBlocked && current.binding && sinVerificar.length > 0 && (
            <small className="alert alert-warn">Sin «Caso base» verificado no se calibran: {sinVerificar.join(', ')}.
              Verifíquelos en el paso 1.1.</small>
          )}
          {/* Spec 004, RF-40: la demanda medida va en esta misma pestaña; spec 008, RF-7: con los marcados. */}
          <DemandaMedida project={project} feeders={order} />
        </>}
      </div>

      {/* 117:RF-7, RF-22, RF-23 (T13): sin DIgSILENT, los estudios del motor abierto sobre su calibración. */}
      {sinMotorPf && !current && <div className="step-box">
        <h3>Estudios con el motor abierto</h3>
        <AvisosTrabajo paso="pf-estudios" />
        <EstudiosAbiertosPanel />
      </div>}

      {verNuevas && <div className="step-box" id={pref + DESTINO.nuevas} tabIndex={-1}>
        <h3>3 · Integración de nuevas</h3>
        <AvisosTrabajo paso="pf-nuevas" />
        {!current ? <p className="muted">Elija un proyecto en el paso 1.</p> : <>
          <Ayuda>Sobre la red calibrada y con el flujo convergido. Las tres partes son optativas: use las que
            necesite y revíselas juntas; se aplican en este orden en cada alimentador.</Ayuda>

          <Base informes={informesBase} activa={conBase} hay={Boolean(baseJob)} order={order}
            onQuitar={() => { setSinBase(true); setPlan(null); }} onUsar={() => { setSinBase(false); setPlan(null); }}
            onMarcar={(fs) => setOrder(fs)} />

          <h4>3.0 · Convergencia</h4>
          <div className="row">
            <button className="btn" disabled={digsilentBusy || !project} onClick={() => startJob(() => api.pfVerificar(ws.id, project, order))}
              title="Flujo de carga con las variaciones activas; no escribe en el proyecto">
              Verificar la convergencia en DIgSILENT
            </button>
            {flujo && (
              <span className={`badge ${flujo.converge ? 'ok' : 'err'}`}>
                {flujo.converge ? 'Converge' : 'No converge'} · {flujo.fuente}
              </span>
            )}
          </div>
          {verificado && <Verificacion inf={verificado.informe} />}

          <h4>3.1 · Demandas en bloque {plantilla('demandas')}</h4>
          <div className="row">
            <FileDrop entrada="demandas" compact accept=".xlsx,.csv" onFiles={([f]) => { setDemandas(f); setPlan(null); }}>
              <span>{demandas
                ? <><strong>{demandas.name}</strong> · reemplazar: soltar otro o <u>elegir</u></>
                : <>Libro de demandas: soltar o <u>elegir</u></>}</span>
            </FileDrop>
            {demandas && <button className="btn btn-ghost btn-sm" onClick={() => { setDemandas(null); setPlan(null); }}>Quitar</button>}
          </div>

          <h4>3.2 · Una carga nueva</h4>
          <Ayuda>Con las coordenadas, la SED queda en su sitio en DIgSILENT y se conecta al nodo de media
            más cercano de su alimentador. Se valida al revisar, con las mismas reglas que el libro.</Ayuda>
          <div className="form-grid">
            {NUEVA_CAMPOS.filter((c) => !c.mas).map(campoNueva)}
            <details className="span-2" open={NUEVA_CAMPOS.some((c) => c.mas && values[c.key]?.trim())}>
              <summary>Más opciones: Lat/Lon, transformador, barra, línea y tensión de baja</summary>
              <div className="form-grid">{NUEVA_CAMPOS.filter((c) => c.mas).map(campoNueva)}</div>
            </details>
          </div>
          <div className="row">
            <button className="btn" disabled={pfBusy || !project || Boolean(faltaParaConectar)} onClick={conectar}
              title={faltaParaConectar || 'Simula solo esta carga en DIgSILENT; no escribe en el proyecto'}>
              Conectar al NMT más cercano
            </button>
            {nueva && <button className="btn btn-ghost btn-sm" onClick={() => {
              setValues(vacio()); setPlan(null); setConectarId(null); setRechazoNueva(null); setUbicacionNueva(null);
            }}>Limpiar</button>}
            {nueva && faltaParaConectar && <small className="muted">{faltaParaConectar}</small>}
            {nueva && !faltaParaConectar && pfBusy && (
              <small className="muted">DIgSILENT está ocupado con otro trabajo; se podrá al terminar.</small>
            )}
          </div>
          {conectarJob && (conectarJob.status === 'queued' || conectarJob.status === 'running') && (
            <p className="muted">Buscando en DIgSILENT el nodo de media más cercano…</p>
          )}
          {rechazoNueva && (
            <div className="alert alert-error" role="alert">
              <p>{rechazoNueva.mensaje}</p>
              {(rechazoNueva.propuestas ?? []).length > 0 && (
                <div className="row">{rechazoNueva.propuestas!.map((pr) => (
                  <button key={pr.texto} className="btn btn-sm" onClick={() => usarPropuesta(pr)}
                    title="Copia la corrección en el formulario; después, vuelva a conectar">
                    Usar {pr.texto} (a {fmtNum(pr.distancia_m)} m del nodo {pr.nodo})</button>
                ))}</div>
              )}
            </div>
          )}
          {ubicacionNueva && !rechazoNueva && (
            <p className="muted">La carga queda {aDelNodo(ubicacionNueva)} de {ubicacionNueva.alimentador}
              {' '}({ubicacionNueva.fuente}).</p>
          )}
          {conectarJob?.status === 'failed' && <p className="alert alert-error">{conectarJob.error}</p>}
          {ubicacion?.c && (
            <p className="alert alert-ok">Se conectaría en {conexion(ubicacion.c)}. Para crearla: «Revisar la integración» y
              «Aplicar».</p>
          )}
          {ubicacion?.motivo && <p className="alert alert-warn">No se conectaría: {ubicacion.motivo}</p>}

          <h4>3.3 · Cargas nuevas en bloque {plantilla('nuevas')}</h4>
          <div className="row">
            <FileDrop entrada="cargas_nuevas" compact accept=".xlsx,.csv" onFiles={([f]) => { setNuevas(f); setPlan(null); }}>
              <span>{nuevas
                ? <><strong>{nuevas.name}</strong> · reemplazar: soltar otro o <u>elegir</u></>
                : <>Libro de cargas nuevas: soltar o <u>elegir</u></>}</span>
            </FileDrop>
            {nuevas && <button className="btn btn-ghost btn-sm" onClick={() => { setNuevas(null); setPlan(null); }}>Quitar</button>}
          </div>
          <small className="muted">Un libro puede traer varios alimentadores. Una SED que no está en los marcados se
            omite y se informa; no es un error.</small>
          <Toggle label="Una carga por año de ingreso" checked={porParte && !!nuevas} disabled={!nuevas}
            onChange={(v) => { setPorParte(v); setPlan(null); }}
            hint="Para libros con la potencia de cada cliente repartida por años" />
          <label className="field">
            <span>Distancia mínima a una barra (m)</span>
            <input value={minima} inputMode="decimal" placeholder="en blanco: partir siempre"
              onChange={(e) => { setMinima(e.target.value); setPlan(null); }} />
            <small className="muted">Cada carga va en sus coordenadas y se conecta en el punto más cercano de la red de
              media de su alimentador, partiendo el tramo con una barra nueva; si ese punto queda más cerca
              de una barra que esta distancia, se conecta en la barra.</small>
          </label>

          <Toggle label="Evaluación técnico-económica de las cargas nuevas (valor actual neto en DIgSILENT)"
            checked={tecOn && hayNuevas} disabled={!hayNuevas} onChange={setTecOn}
            hint="Lanza ComTececo con la inversión de la variación" />
          {tecOn && hayNuevas && (
            <div className="form-grid">
              {[...COSTOS, ...TEC].map(([k, label, , help]) => (
                <label key={k} className="field">
                  <span>{label}</span>
                  <input value={eco[k]} inputMode="decimal" onChange={(e) => setEco((v) => ({ ...v, [k]: e.target.value }))} />
                  {help && <small className="muted">{help}</small>}
                </label>
              ))}
            </div>
          )}
          <div className="row">
            <button className="btn btn-primary" disabled={!order.length || (!demandas && !hayNuevas)} onClick={prepare}>
              Revisar la integración ({quien})
            </button>
            {!order.length && <small className="muted">Marque al menos un alimentador en el paso 2.</small>}
            {order.length > 0 && !demandas && !hayNuevas && <small className="muted">Añada al menos una de 3.1, 3.2 o 3.3.</small>}
          </div>
          {porQueNoAplicar && <small className="muted">Se podrá simular; para aplicar: {porQueNoAplicar}</small>}
          {/* 086:RF-154: informan; los botones siguen activos. */}
          {order.length > 0 && <AvisosAntesDeLanzar accion="cargas" project={project} feeders={order} />}
        </>}
      </div>}

      {(resultado || obrasEnSuBloque) && (
        <AvisosAntesDeLanzar accion="con_proyecto" project={resultado?.informe.project ?? project} feeders={order} />)}

      {resultado && <Informe resultado={resultado} cancelado={lastRun?.status === 'cancelled'} capexVigente={capexVigente}
        escalera={escalera} conProyecto={obrasEnSuBloque ? null : conProyecto} ocupado={obrasBusy}
        onEscalera={(feeders, tipoCambio, capex) => startJob(() => api.obrasEscalera(ws.id, {
          project: resultado.informe.project, feeders, anio_casos: resultado.informe.anio_casos ?? null,
          tipo_cambio: tipoCambio, capex }))}
        onConProyecto={(feeders, tipoCambio, capex, nuevos, setNombre, directo, porAlimentador, rehacer) => startJob(() => api.obrasConProyecto(ws.id, {
          project: resultado.informe.project, feeders, anio_casos: resultado.informe.anio_casos ?? null,
          tipo_cambio: tipoCambio, capex, alimentadores_nuevos: nuevos,
          set_nueva_nombre: setNombre, directo_set_nueva: directo,
          escalera_primero: porAlimentador, rehacer_obras: rehacer }))}
        onAplicarAparte={(feeder, nombre) => startJob(() => api.obrasAparte(ws.id, {
          project: resultado.informe.project, feeder, nombre }))} />}

      {/* 017:RF-109, RF-124: dónde están las cargas nuevas y dónde se conectaron, sobre calles o satélite. */}
      {resultado && lastRun?.kind === 'cargas_aplicar' && resultado.informe.project && (
        <MapaCargas project={resultado.informe.project} anio={resultado.informe.anio_casos ?? null} />
      )}

      {/* 086:RF-77: sin cargas nuevas integradas, el estado actual calibrado también puede violar límites. */}
      {obrasEnSuBloque && (
        <ObrasEstadoActual project={project} feeders={order} ocupado={obrasBusy} conProyecto={conProyecto} capexVigente={capexVigente}
          cargas={avanceDisco?.cargas ?? []}
          onCorregir={(tipoCambio, capex, rehacer) => startJob(() => api.obrasConProyecto(ws.id, {
            project, feeders: order, anio_casos: null, tipo_cambio: tipoCambio, capex,
            escalera_primero: true, rehacer_obras: rehacer }))}
          onAplicarAparte={(feeder, nombre) => startJob(() => api.obrasAparte(ws.id, { project, feeder, nombre }))} />)}

      {verObras && current && order.length > 0 && betaActiva(health, 'set_nueva') && <>
        <AvisoBeta clave="set_nueva" />
        <OperacionSet wsId={ws.id} project={project} feeders={order} ocupado={obrasBusy}
          jobs={todos} startJob={startJob} />
      </>}

      {/* Spec 011, RF-42 y RF-98: con el mismo proyecto y los mismos alimentadores marcados. */}
      {verObras && <div className="step-box" id={pref + DESTINO.obras} tabIndex={-1}>
        <h3>4 · Obras y estudios <MarcaValidacion estudio="obras" motor="digsilent" /></h3>
        <div className="row">
          <label className="field"><span>Proyecto que se estudia</span>
            <select value={estudioProyecto || (current ? project : '')}
              onChange={(e) => {
                const r = e.target.value;
                setEstudioProyecto(r === project ? '' : r);
                setEstudioFeeders(projects.find((p) => ruta(p) === r)?.feeders ?? []);
              }}>
              <option value="">— elija un proyecto de DIgSILENT —</option>
              {projects.map((p) => <option key={ruta(p)} value={ruta(p)}>{ruta(p).split('/').join(' / ')}
                {ruta(p) === project ? ' (el del paso 1)' : ''}</option>)}
            </select>
          </label>
          {estudio.propio && deEstudio && (
            <div className="chips" role="group" aria-label="Alimentadores que se estudian">
              {deEstudio.feeders.map((f) => (
                <button key={f} type="button" className={`chip${estudioFeeders.includes(f) ? ' on' : ''}`}
                  aria-pressed={estudioFeeders.includes(f)}
                  onClick={() => setEstudioFeeders((xs) => xs.includes(f) ? xs.filter((x) => x !== f) : [...xs, f])}>{f}</button>))}
            </div>)}
        </div>
        {estudio.propio && <p className="small muted">Se estudia «{estudio.proyecto}» tal como está en DIgSILENT, con su calibración y
          sus ajustes manuales: aquí no se calibra. Los estudios, las obras, los informes y la planificación (PIDE y largo
          plazo) usan este proyecto; los pasos 1 a 3 siguen con el suyo.</p>}
        {/* 086:RF-70: sin proyecto o sin alimentadores no se ven 4.1 a 4.4; sus avisos, aquí. */}
        {(!estudio.proyecto || !estudio.feeders.length) && <AvisosTrabajo paso={['pf-obras', 'pf-estudios', 'pf-transferencia', 'pf-informes']} />}
        {!estudio.proyecto ? <p className="muted">Elija un proyecto aquí o en el paso 1.</p> : !estudio.feeders.length
          ? <p className="muted">Marque al menos un alimentador{estudio.propio ? ' del proyecto' : ' en el paso 2'}.</p> : <>
            {/* 086:RF-141: dónde está la propuesta automática de obras, o qué falta para tenerla. */}
            {sinObrasAutomaticas ? <p className="small muted">{sinObrasAutomaticas}</p> : (
              <p className="small">El conversor propone las obras solo, de menor a mayor costo:{' '}
                <button type="button" className="btn btn-sm" onClick={() => document.getElementById(pref + DESTINO.obrasAutomaticas)
                  ?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>Ir a «Proponer obras automáticamente»</button>
                {' '}4.1 es para añadir una obra a mano.</p>)}
            {/* 118:RF-37: la base de obras común a todos los sistemas, con lo aplicado y la cartera, en Excel. */}
            <p className="small"><a className="link" href="/api/obras/catalogo.xlsx" download="catalogo_obras.xlsx">
              Descargar la base de obras (Excel)</a></p>
            <h4>4.1 · Obras de mejora</h4>
            <AvisosTrabajo paso="pf-obras" />
            <ObrasPF project={estudio.proyecto} feeders={estudio.feeders} />
            <span id={pref + DESTINO.estudios} tabIndex={-1} />
            <h4>4.2 · Estudios</h4>
            <AvisosTrabajo paso="pf-estudios" />
            <EstudiosPF project={estudio.proyecto} feeders={estudio.feeders}
              casos={(estudio.propio ? deEstudio : current)?.cases ?? []}
              ajusteJobId={estudio.propio ? null : baseJob?.id ?? null}
              faltaRecalibrar={estudio.propio ? [] : informesBase.filter((i) => !i.error && !i.no_empezado
                && order.includes(i.feeder) && i.tipo_ajuste?.tipo === 'CALIBRACION').map((i) => i.feeder)} />
            <h4>4.3 · Transferencia de carga</h4>
            <AvisosTrabajo paso="pf-transferencia" />
            <TransferenciaPF project={estudio.proyecto} feeders={estudio.feeders} />
            {/* Spec 017 (RF-73 cambiado: en 4.4, no en un paso 5): con lo que ya guardó la web. */}
            {/* 072:RF-33: el destino de «Ir al paso» de los informes, sin cambiar su título. */}
            <span id={pref + DESTINO.informes} tabIndex={-1} />
            <h4>4.4 · Informes</h4>
            <AvisosTrabajo paso="pf-informes" />
            <InformesPF project={estudio.proyecto} feeders={estudio.feeders} />
          </>}
      </div>}

      {/* Spec 024: el PIDE y el gemelo digital, con el mismo proyecto y alimentadores. */}
      {verPlan && <div className="step-box" id={pref + DESTINO.planificacion} tabIndex={-1}>
        <h3>5 · Planificación PIDE y gemelo digital</h3>
        <AvisosTrabajo paso="pf-planificacion" />
        {!estudio.proyecto ? <p className="muted">Elija un proyecto en el paso 1 o en «Proyecto que se estudia» del paso 4.</p>
          : <GemeloPIDE project={estudio.proyecto} feeders={estudio.feeders} plazo={tipo} anio={anioPresentacion}
            onAnio={setAnioPresentacion} tipos={tipos} capexVigente={capexVigente?.nombre ?? null}
            anioDeducido={anioDeducido} />}
      </div>}
      {/* 086:RF-70: con la planificación apagada, un aviso suyo anterior no se pierde. */}
      {!verPlan && <AvisosTrabajo paso="pf-planificacion" />}
      </fieldset>

      {/* WEB-RUTAS (007:RF-38): deshacer un lote ya aplicado, con confirmación y su resumen. */}
      <DeshacerLotes />

      {plan && (
        <Modal wide title={`Plan para ${plan.project}`} onClose={() => setPlan(null)} actions={<>
          <button className="btn" onClick={() => setPlan(null)}>Cerrar</button>
          <button className="btn" disabled={!plan.applicable || pfBusy} onClick={() => ejecutar(true)}
            title="Dice qué coincide y dónde se conectaría cada carga, sin escribir en el proyecto">
            Simular en DIgSILENT
          </button>
          <button className="btn btn-pf" disabled={!plan.applicable || pfBusy || Boolean(porQueNoAplicar)}
            title={porQueNoAplicar || undefined} onClick={() => ejecutar(false)}>
            Aplicar ({plan.feeders.length} alim., en este orden)
          </button>
        </>}>
          <p>Alimentadores: {plan.feeders.join(' → ')}
            {plan.base ? <> · base: <span className="mono">{plan.base.variaciones.join(', ') || `calibración de ${plan.base.feeders.join(', ')} en «Sin proyecto»`}</span></> : ' · sin base del ajuste'}</p>
          <p>{cuenta(plan.n_demandas, 'demanda', 'demandas')} en el escenario de «Sin proyecto» y
            {' '}{cuenta(plan.n_nuevas, 'carga nueva', 'cargas nuevas')}, <strong>cada una en su propia variación</strong>. Se aplican primero las
            demandas, después la carga del formulario y después las del libro; cada carga se mide con la base y sin las
            demás, y al terminar queda activa solo la base. Simule para ver qué coincide antes de aplicar.</p>
          <AvisosPlegables avisos={plan.avisos} />
          {plan.calibradas_cambiadas.length > 0 && <Calibradas xs={plan.calibradas_cambiadas} />}
          {porQueNoAplicar && <p className="alert alert-warn">Para aplicar: {porQueNoAplicar}</p>}
          {!plan.applicable && <p className="alert alert-error">Ninguna fila válida: no hay nada que aplicar.</p>}
          {plan.row_errors.length > 0 && (
            <div className="alert alert-warn"><strong>{cuenta(plan.row_errors.length, 'fila con error', 'filas con error')}: {plural(plan.row_errors.length, 'se omite', 'se omiten')}, el resto se aplica.</strong>
              <ul>{plan.row_errors.slice(0, 30).map((e) => <li key={e}>{e}</li>)}</ul>
              {plan.row_errors.length > 30 && <small>… y {plan.row_errors.length - 30} más.</small>}</div>
          )}
          {plan.omitidas_por_el_operador.length > 0 && (
            <p className="muted">Marcadas «omitir» en el libro: {lista(plan.omitidas_por_el_operador)}</p>
          )}
          {(plan.repetidas ?? []).length > 0 && (
            <div className="alert alert-warn">
              <strong>{cuenta(plan.repetidas!.length, 'fila repetida', 'filas repetidas')} en el libro de {plan.feeders.join(', ')}: {plural(plan.repetidas!.length, 'no se crea', 'no se crean')};
                cuenta la última fila del mismo cliente.</strong>
              <div className="table-wrap table-short" role="region" aria-label="Filas repetidas del libro" tabIndex={0}>
                <table>
                  <thead><tr><th>Alimentador</th><th>No se crea</th><th>kW</th><th>Cuenta</th><th>kW</th><th>Por</th></tr></thead>
                  <tbody>{plan.repetidas!.map((r) => (
                    <tr key={r.sed}>
                      <td>{r.alimentador}</td>
                      <td><span className="mono">{r.sed}</span> {r.descripcion}</td>
                      <td>{r.kw != null ? fmtNum(r.kw) : '—'}</td>
                      <td><span className="mono">{r.cuenta}</span> {r.cuenta_descripcion}</td>
                      <td>{r.cuenta_kw != null ? fmtNum(r.cuenta_kw) : '—'}</td>
                      <td>{r.motivo}</td>
                    </tr>))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
          {plan.sin_datos.length > 0 && <p className="muted">Sin demanda en el libro: {lista(plan.sin_datos)}</p>}
          {plan.nuevas.length > 0 && (
            <div className="table-wrap table-short" role="region" aria-label="Cargas nuevas del plan" tabIndex={0}>
              <table className="table">
                <thead><tr><th>Carga nueva</th><th className="num">kVA</th><th className="num">kW</th><th className="num">kVAR</th>
                  <th>Conexión</th><th>Alimentador</th><th>Ubicación</th></tr></thead>
                <tbody>{plan.nuevas.map((n) => (
                  <tr key={`${n.hoja}-${n.sed}`}><td className="strong">{n.sed}</td><td className="num">{fmtNum(n.kva_instalado)}</td>
                    <td className="num">{fmtNum(n.kw, 1)}</td><td className="num">{fmtNum(n.kvar, 1)}</td>
                    <td className="small">{n.barra ? `barra ${n.barra}` : `GPS ${fmtNum(n.lat ?? 0, 5)}, ${fmtNum(n.lon ?? 0, 5)}`}</td>
                    <td className="small">{n.alimentador || '—'}</td>
                    <td className="small">{n.ubicacion ? aDelNodo(n.ubicacion) : '—'}</td></tr>
                ))}</tbody>
              </table>
            </div>
          )}
          {plan.tec && (
            <p className="muted">Al final: evaluación técnico-económica {plan.tec.inicio}–{plan.tec.fin} al {plan.tec.interes_pct} %
              sobre la variación.</p>
          )}
        </Modal>
      )}
    </div>
  );
}

/** Recuadro de la base: el ajuste sobre el que se integra (spec 007, RF-1 a RF-5, RF-34). */
function Base({ informes, activa, hay, order, onQuitar, onUsar, onMarcar }: {
  informes: AjusteInforme[]; activa: boolean; hay: boolean; order: string[];
  onQuitar: () => void; onUsar: () => void; onMarcar: (fs: string[]) => void;
}) {
  if (!hay) {
    return <p className="muted">Sin ajuste aplicado en este proyecto: la integración se aplica sobre las variaciones que
      estén activas en DIgSILENT.</p>;
  }
  const buenos = informes.filter((i) => !i.error && !i.no_empezado);
  const feeders = buenos.map((i) => i.feeder);
  const otros = order.length !== feeders.length || order.some((f) => !feeders.includes(f));
  return (
    <div className={activa ? 'alert alert-ok' : 'alert'}>
      <p><strong>Base (sin proyecto)</strong>: {activa ? 'las cargas se integran sobre el ajuste a la máxima.'
        : 'quitada: se aplica sobre lo que esté activo en DIgSILENT.'}</p>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Alimentador</th><th>Calibración</th><th className="num">Máxima (kW)</th><th>Cuadró</th></tr></thead>
          <tbody>{informes.map((i) => (
            <tr key={i.feeder}><td className="strong">{i.feeder}</td>
              {/* Spec 015: en el escenario de «Sin proyecto»; un ajuste de antes, en su variación. */}
              <td className="mono small">{i.variacion ?? i.escenario ?? '—'}</td>
              <td className="num">{i.objetivo ? fmtNum(i.objetivo.kw, 1) : '—'}</td>
              <td className="small">{i.error ? `fuera de la base: ${i.error}` : i.no_empezado ? 'no se empezó'
                : i.cuadrado ? 'sí' : `no${i.desvio?.kw != null ? ` (${signo(i.desvio.kw * 100, 2)} %)` : ''}: se usa igual`}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <div className="row">
        {activa ? <button className="btn btn-sm btn-ghost" onClick={onQuitar}>Quitar base</button>
          : <button className="btn btn-sm" onClick={onUsar}>Usar la base</button>}
        {activa && otros && feeders.length > 0 && (
          <button className="btn btn-sm btn-ghost" onClick={() => onMarcar(feeders)}>
            Marcar los alimentadores de la base ({feeders.join(', ')})</button>
        )}
      </div>
    </div>
  );
}

/** SED que el ajuste calibró y el libro de demandas cambia (spec 007, RF-21). */
function Calibradas({ xs }: { xs: CalibradaCambiada[] }) {
  return (
    <details className="alert alert-warn"><summary>SED calibradas por el ajuste que el libro de demandas cambia: {xs.length}</summary>
      <ul className="small">{xs.map((x) => (
        <li key={x.sed}><strong>{x.sed}</strong>: {fmtNum(x.calibrada.kw ?? 0, 1)} → {fmtNum(x.libro.kw, 1)} kW
          ({fmtNum(x.calibrada.kvar ?? 0, 1)} → {fmtNum(x.libro.kvar, 1)} kVAR); manda el libro.</li>
      ))}</ul>
    </details>
  );
}

const signo = (x: number | null | undefined, d = 1) => (x == null ? '—' : `${x >= 0 ? '+' : ''}${fmtNum(x, d)}`);

/** Cada carga nueva frente al estado sin proyecto (spec 007, RF-13, RF-23, RF-30, RF-33). */
function PorCarga({ cargas, sin }: { cargas: CargaIntegrada[]; sin: CargasInforme['sin_proyecto'] }) {
  return (
    <div className="table-wrap table-short" role="region" aria-label="Cargas nuevas frente a «Sin proyecto»" tabIndex={0}>
      <table className="table">
        <thead><tr><th>Carga</th><th>Alimentador</th><th>Variación</th><th>Barra</th><th className="num">m</th>
          <th className="num">Δ kW cabecera</th><th className="num">Δ kVAR</th><th className="num">Δ pérdidas kW</th>
          <th className="num">Δ V mín (p.u.)</th><th>Converge</th><th>Técnico-económica</th></tr></thead>
        <tbody>{cargas.map((c) => (
          <tr key={c.variacion}>
            <td className="strong">{c.sed}{c.nota && <div className="muted small">{c.nota}</div>}</td>
            <td>{c.alimentador}</td><td className="mono small">{c.variacion}</td>
            <td className="small">{c.barra} <span className="muted">({c.criterio})</span>{linea(c)}</td>
            <td className="num">{c.distancia_m != null ? fmtNum(c.distancia_m) : '—'}</td>
            <td className="num">{signo(c.delta?.kw)}</td><td className="num">{signo(c.delta?.kvar)}</td>
            <td className="num">{signo(c.delta?.perdidas_kw, 2)}</td><td className="num">{signo(c.delta?.vm_min, 4)}</td>
            <td>{c.con_proyecto ? (c.con_proyecto.converged ? 'sí' : <span className="badge err">no</span>) : '—'}</td>
            <td className="small">{c.tecnico_economico ? (c.tecnico_economico.ok
              ? (c.tecnico_economico.resumen ?? []).slice(-1)[0] ?? 'hecha' : c.tecnico_economico.error ?? 'falló') : '—'}</td>
          </tr>
        ))}</tbody>
      </table>
      {sin && <small className="muted">Sin proyecto (base y demandas): {Object.entries(sin.feeders).map(([f, x]) =>
        `${f} ${x.cabecera ? `${fmtNum(x.cabecera.kw, 1)} kW` : x.motivo ?? '—'}`).join(' · ')}.</small>}
    </div>
  );
}

const COMPROBACIONES: [string, string][] = [
  ['gps_barras', 'GPS barras'], ['trazado_lineas', 'Trazado líneas'], ['conectividad', 'Conexiones'],
  ['diagrama', 'Diagrama'], ['capacidades', 'Capacidades'], ['flujo', 'Flujo'],
];

const CALIBRAN: (CasoBaseEstado['status'] | undefined)[] = ['VERIFICADO', 'CONVERGE_SIN_SERVIR', 'NO_CONVERGE', 'SIN_DATO_DE_FLUJO'];

/** Rótulo y color de un «Caso base» (078:RF-25, RF-26); un vínculo viejo guarda VERIFICADO con el flujo en ✗. */
function rotuloCasoBase(e: CasoBaseEstado): [string, 'ok' | 'warn' | 'err'] {
  if (e.status === 'NO_VERIFICADO') return ['Sin verificar', 'err'];
  if (e.status === 'NO_CONVERGE' || e.comprobaciones?.flujo === false) return ['No converge', 'err'];
  if (e.status === 'SIN_DATO_DE_FLUJO') return ['Sin dato de flujo', 'warn'];
  if (e.status === 'CONVERGE_SIN_SERVIR') return ['Converge sin servir todo', 'warn'];   // 081:RF-15
  return ['Verificado', 'ok'];
}

/** «Caso base» de cada alimentador y avisos de la última verificación (spec 015, RF-9). */
function CasoBase({ estado, ultimo }: { estado: Record<string, CasoBaseEstado>; ultimo: CasoBaseResultado | null }) {
  const feeders = Object.keys(estado).sort();
  if (!feeders.length) return <small className="muted">Ningún alimentador verificado todavía.</small>;
  const motivos = Object.fromEntries((ultimo?.feeders ?? []).map((x) => [x.feeder, x]));
  return (
    <div className="table-wrap">
      <table className="table">
        <thead><tr><th>Alimentador</th><th>Caso base</th>{COMPROBACIONES.map(([k, l]) => <th key={k}>{l}</th>)}</tr></thead>
        <tbody>{feeders.map((f) => {
          const e = estado[f];
          const [rotulo, tono] = rotuloCasoBase(e);
          const motivo = motivos[f]?.motivo ?? (tono === 'ok' ? null : e.flujo?.motivo);
          return (
            <tr key={f}>
              <td className="strong">{f}</td>
              <td><span className={`badge ${tono}`}>{rotulo}</span>
                {motivo && <small className="muted"> {motivo}</small>}</td>
              {COMPROBACIONES.map(([k]) => (
                <td key={k}>{e.comprobaciones?.[k] == null ? '—' : e.comprobaciones[k] ? '✓' : '✗'}</td>
              ))}
            </tr>
          );
        })}</tbody>
      </table>
      {(ultimo?.feeders ?? []).filter((x) => x.avisos?.length).map((x) => (
        <details key={x.feeder}>
          <summary>{x.feeder}: {cuenta(x.avisos!.length, 'aviso', 'avisos')}</summary>
          <ul className="small">{x.avisos!.map((a) => <li key={a}>{a}</li>)}</ul>
        </details>
      ))}
    </div>
  );
}

/** Resultado de «Verificar la convergencia» (spec 008, RF-19). */
function Verificacion({ inf }: { inf: VerificarInforme }) {
  const f = inf.flujo;
  return (
    <div className={f?.converged ? 'alert alert-ok' : 'alert alert-error'}>
      <p>Flujo de carga con lo activo: <strong>{f?.converged ? 'converge' : 'no converge'}</strong>
        {f?.vm_min != null && <> · tensión mínima {fmtNum(f.vm_min, 3)} p.u. ({f.vm_min_bus}),
          máxima {fmtNum(f.vm_max ?? 0, 3)} p.u. ({f.vm_max_bus})</>}</p>
      <small className="muted">Variaciones activas: {inf.variaciones_activas?.length ? inf.variaciones_activas.join(', ') : 'ninguna'}
        {inf.escenario ? ` · escenario ${inf.escenario}` : ''}</small>
      {/* 008:RF-31: lo del conversor que está apagado, sin encenderlo. */}
      {(inf.variaciones_del_conversor_apagadas ?? []).map((v) => (
        <p key={v.variacion} className="small"><span className="badge warn">Apagada</span> {v.aviso}</p>
      ))}
      {/* 008:RF-30: por qué no converge, con las palabras de DIgSILENT; plegado si es largo. */}
      {!f?.converged && (inf.mensajes ?? []).length > 0 && (
        (inf.mensajes ?? []).length > 2 ? (
          <details>
            <summary className="small">DIgSILENT: {inf.mensajes![inf.mensajes!.length - 1]}</summary>
            <ul className="small">{inf.mensajes!.map((m, i) => <li key={i}><code>{m}</code></li>)}</ul>
          </details>
        ) : (
          <ul className="small">{inf.mensajes!.map((m, i) => <li key={i}><code>{m}</code></li>)}</ul>
        )
      )}
      {inf.feeders.length > 0 && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Alimentador</th><th className="num">kW cabecera</th><th className="num">kVAR cabecera</th><th /></tr></thead>
            <tbody>{inf.feeders.map((x) => (
              <tr key={x.feeder}><td className="strong">{x.feeder}</td>
                <td className="num">{x.cabecera ? fmtNum(x.cabecera.kw, 1) : '—'}</td>
                <td className="num">{x.cabecera ? fmtNum(x.cabecera.kvar, 1) : '—'}</td>
                <td className="small">{x.motivo ?? ''}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function lista(xs: string[], n = 12): string {
  return xs.slice(0, n).join(', ') + (xs.length > n ? ` … (${xs.length})` : '');
}

function motivos(titulo: string, xs: CargasMotivo[], tono: 'warn' | 'error') {
  if (!xs.length) return null;
  return (
    <details className={`alert alert-${tono}`}>
      <summary>{titulo}: {xs.length}</summary>
      <ul className="small">{xs.slice(0, 200).map((x) => <li key={`${x.sed}-${x.motivo}`}><strong>{x.sed}</strong>: {x.motivo}</li>)}</ul>
    </details>
  );
}

function conexion(c: CargaConectada) {
  const dist = c.distancia_m != null ? ` a ${fmtNum(c.distancia_m)} m` : '';
  return <>{c.barra} <span className="muted">({c.criterio}{dist})</span>{linea(c)}</>;
}

/** 004:RF-72, RF-76, RF-78: el nodo más cercano medido antes de conectar, la línea de conexión y la carga que reemplaza. */
function linea(c: ConexionDeLaCarga) {
  const texto = textoDeLaConexion(c);
  return texto ? <div className="muted small">{texto}</div> : null;
}

/** Informe del guion por alimentador: lo que se actualizó o se crearía, y lo omitido (RF-20). */
/** 004:RF-77: una carga nueva que ya está en DIgSILENT, como la devuelve el guion. */
interface FichaExistente {
  sed: string; existente: string; alimentador: string | null; variaciones: string[]; kw: number; kvar: number;
  lat: number | null; lon: number | null; utm: number[] | null; accion: 'se reutiliza' | 'se reemplaza' | 'se actualiza su potencia'; cambios: string[];
}

/**
 * 004:RF-77: antes de conectar, las cargas nuevas (solas o del bloque) que ya están en DIgSILENT, con su nombre, su punto y
 * su potencia, y si se reutilizan o se reemplazan: nunca se conectan dos veces. Antes solo un aviso de texto lo decía
 * (SECA001 y SECA0001 en CA191, 2026-11-13).
 */
function YaEnElProyecto({ fichas, simular }: { fichas: FichaExistente[]; simular: boolean }) {
  if (!fichas.length) return null;
  const punto = (f: FichaExistente) => f.utm
    ? `UTM ${fmtNum(f.utm[0], 0)} E, ${fmtNum(f.utm[1], 0)} N`
    : f.lat != null && f.lon != null ? `${fmtNum(f.lat, 6)}, ${fmtNum(f.lon, 6)}` : '—';
  return (
    <div className="alert alert-warn">
      <strong>Ya está{fichas.length > 1 ? 'n' : ''} en DIgSILENT {fichas.length} carga{fichas.length > 1 ? 's' : ''} de este
        lote</strong>: {simular ? 'al aplicar' : 'se'} {fichas.every((f) => f.accion !== 'se reemplaza')
        ? 'reutiliza (con la potencia del libro si cambió)' : 'reutiliza o reemplaza'} la existente; nunca se conecta otra vez.
      <div className="table-wrap"><table className="table">
        <thead><tr><th>Carga pedida</th><th>Ya existe como</th><th>Alimentador</th><th>Coordenadas</th><th>kW</th><th>kvar</th>
          <th>Qué se hace</th></tr></thead>
        <tbody>{fichas.map((f) => (
          <tr key={`${f.sed}-${f.existente}`}>
            <td>{f.sed}</td><td title={f.variaciones.join(', ')}>{f.existente}</td><td>{f.alimentador ?? '—'}</td>
            <td className="small">{punto(f)}</td><td>{fmtNum(f.kw, 0)}</td><td>{fmtNum(f.kvar, 0)}</td>
            <td>{f.accion}{f.cambios.length ? ` (cambió ${f.cambios.join(', ')})` : ''}</td>
          </tr>))}</tbody>
      </table></div>
    </div>
  );
}

function Informe({ resultado, cancelado, escalera, conProyecto, ocupado, onEscalera, onConProyecto, capexVigente = null,
  onAplicarAparte }: {
  onAplicarAparte?: AplicarAparte;
  capexVigente?: CapexVigente | null;
  resultado: CargasResultado; cancelado: boolean; escalera: EscaleraResultado | null;
  conProyecto: ConProyectoResultado | null; ocupado: boolean;
  onEscalera: (feeders: string[], tipoCambio: number | null, capex: string) => void;
  onConProyecto: (feeders: string[], tipoCambio: number | null, capex: string, nuevos: number,
    setNombre: string, directo: boolean, porAlimentador: boolean, rehacer: boolean) => void;
}) {
  const { health, ws } = useApp();
  // Spec 042, RF-6: cuántos alimentadores nuevos puede tener la SET nueva.
  const [nuevos, setNuevos] = useState('4');
  const nNuevos = Number(nuevos);
  const nuevosValido = Number.isInteger(nNuevos) && nNuevos >= 1 && nNuevos <= 20;
  // 052:RF-19, 063:RF-34: el nombre de la SET nueva y, sin escalera, todas las cargas a ella.
  const [setNombre, setSetNombre] = useState('');
  const [directo, setDirecto] = useState(false);
  // 042:RF-76: por alimentador, con sus alternativas; rehacer borra sus obras: nunca por defecto.
  const [porAlimentador, setPorAlimentador] = useState(true);
  const [rehacer, setRehacer] = useState(false);
  // Spec 025, RF-67: el tipo de cambio lo escribe el operador; no sale del perfil.
  const [tipoCambio, setTipoCambio] = useState('');
  // RF-53: el libro CAPEX de la empresa, por su ruta en este equipo.
  const [capex, setCapex] = useState('');
  const tc = Number(tipoCambio.replace(',', '.'));
  const tcValido = tipoCambio.trim() !== '' && Number.isFinite(tc) && tc > 0;
  const inf: CargasInforme = resultado.informe;
  const simular = inf.modo === 'simular';
  const juntas = inf.no_convergen_juntas;
  const conCargas = inf.feeders.filter((f) => (f.creadas ?? []).length > 0).map((f) => f.feeder);
  const feedersEscalera = conCargas.length ? conCargas : inf.feeders.map((f) => f.feeder);
  return (
    <div className="step-box">
      <h3>{simular ? 'Simulación' : 'Aplicación'} en {inf.project}{inf.variacion ? ` · variación ${inf.variacion}` : ''}</h3>
      {simular && <p className="muted">Nada se ha escrito en el proyecto.</p>}
      <YaEnElProyecto fichas={(inf as { ya_en_digsilent?: FichaExistente[] }).ya_en_digsilent ?? []} simular={simular} />
      {(inf.cancelado || cancelado) && <p className="alert alert-warn">Cancelado: el alimentador en curso terminó y no se empezó ninguno más.</p>}
      <AvisosPlegables avisos={inf.avisos} />
      {inf.flujo && (
        <p className={inf.flujo.converged ? '' : 'alert alert-error'}>
          Flujo de carga con la variación activa: <strong>{inf.flujo.converged ? 'converge' : 'no converge'}</strong>
          {inf.flujo.vm_min != null && <> · tensión mínima {fmtNum(inf.flujo.vm_min, 3)} p.u. ({inf.flujo.vm_min_bus}),
            máxima {fmtNum(inf.flujo.vm_max ?? 0, 3)} p.u. ({inf.flujo.vm_max_bus})</>}
        </p>
      )}
      {(inf.variaciones_activas_inicio || inf.variaciones_activas_fin) && (
        <small className="muted">Variaciones activas al empezar: {(inf.variaciones_activas_inicio ?? []).join(', ') || 'ninguna'}
          {' '}· al terminar: {(inf.variaciones_activas_fin ?? []).join(', ') || 'ninguna'}.</small>
      )}
      {juntas && !simular && (
        <div className="alert alert-error">
          <strong>«{juntas.caso}» no converge con sus {juntas.cargas.length} cargas nuevas.</strong>{' '}
          {juntas.solas_que_no_convergen.length
            ? <>Solas tampoco: {lista(juntas.solas_que_no_convergen)}.</>
            : <>Cada una sola, sí.</>}
          {juntas.basta_quitar_una_de.length > 0 && <> Basta quitar una de: {lista(juntas.basta_quitar_una_de)}.</>}
        </div>
      )}
      {/* 042:RF-81: también si converge: con barras bajas también hacen falta obras. */}
      {!simular && (
        <div className="step-box">
          <div className="row">
            <label className="small">Tipo de cambio{' '}
              <input type="text" inputMode="decimal" size={7} value={tipoCambio} placeholder="p. ej. 3,495"
                aria-label="Tipo de cambio de los precios de pérdidas a la moneda del costo"
                onChange={(e) => setTipoCambio(e.target.value)} />
            </label>
            <label className="small">Libro CAPEX{' '}
              <input type="text" size={34} value={capex} placeholder={textoCapexVigente(capexVigente)}
                aria-label="Ruta del libro CAPEX de la empresa" onChange={(e) => setCapex(e.target.value)} />
            </label>
            <button className="btn btn-sm btn-primary" disabled={ocupado || (tipoCambio.trim() !== '' && !tcValido)}
              onClick={() => onEscalera(feedersEscalera, tcValido ? tc : null, capex.trim())}>
              Proponer obras en escalera
            </button>
            {betaActiva(health, 'set_nueva') && <>
            <label className="small">Alimentadores nuevos{' '}
              <input type="number" min={1} max={20} step={1} value={nuevos} style={{ width: '4em' }}
                aria-label="Alimentadores nuevos que puede tener la SET nueva" onChange={(e) => setNuevos(e.target.value)} />
            </label>
            <button className="btn btn-sm" disabled={ocupado || !capex.trim() || !nuevosValido
              || (tipoCambio.trim() !== '' && !tcValido)}
              onClick={() => onConProyecto(feedersEscalera, tcValido ? tc : null, capex.trim(), nNuevos,
                setNombre.trim(), directo, porAlimentador && !directo, rehacer && !directo)}>
              Optimizar «Con proyecto» con SET nueva <MarcaBeta clave="set_nueva" />
            </button>
            <label className="small">Nombre de la SET nueva{' '}
              <input type="text" size={18} maxLength={40} value={setNombre} aria-label="Nombre de la SET nueva"
                onChange={(e) => setSetNombre(e.target.value)} />
            </label>
            <label className="small"><input type="checkbox" checked={directo}
              onChange={(e) => setDirecto(e.target.checked)} /> Directo a SET nueva, sin escalera</label>
            <label className="small"><input type="checkbox" checked={porAlimentador && !directo} disabled={directo}
              onChange={(e) => setPorAlimentador(e.target.checked)} /> Por alimentador, con hasta 3 alternativas</label>
            <label className="small" title="Borra las obras de estos alimentadores en «Con proyecto» y las evalúa de nuevo">
              <input type="checkbox" checked={rehacer && !directo} disabled={directo}
                onChange={(e) => setRehacer(e.target.checked)} /> Rehacer las obras ya aplicadas</label>
            </>}
            <small className="muted">
              Bancos, regulador, terna y cambio de sección en {lista(feedersEscalera)}, varias variantes y sus
              combinaciones en «{juntas?.caso ?? 'Con proyecto'}»; gana la de menor costo anual entre las que cumplen. El tipo de
              cambio pasa los precios de pérdidas (en la moneda de su publicación) a la del costo
              (la del libro CAPEX): unidades de la primera por una de la segunda.
              {tipoCambio.trim() !== '' && !tcValido ? ' El tipo de cambio tiene que ser un número mayor que 0.'
                : !tcValido ? ' Si los precios de pérdidas están en otra moneda, el servidor lo pedirá.' : ''}
              {ocupado ? ' Espere a que termine el trabajo de DIgSILENT en curso.' : ''}
            </small>
            <small className="muted">
              «Optimizar» mete las cargas nuevas de mayor a menor potencia y aplica la escalera hasta donde la red
              existente cumple; las demás pasan, con sus ramas, a una SET nueva del módulo PIT del libro CAPEX,
              dimensionada a la vida útil con el crecimiento medido y el factor de seguridad, en el centro de carga.
              {!capex.trim() ? ' Necesita la ruta del libro CAPEX.' : ''}
              {!nuevosValido ? ' Los alimentadores nuevos van de 1 a 20.' : ''}
            </small>
          </div>
        </div>
      )}
      {inf.cargas_nuevas && <CargasNuevasCaso c={inf.cargas_nuevas} />}
      {escalera && <Escalera r={escalera} />}
      {conProyecto && <ConProyecto r={conProyecto} onAplicarAparte={onAplicarAparte} ocupado={ocupado} />}
      {(inf.cargas ?? []).length > 0 && <PorCarga cargas={inf.cargas!} sin={inf.sin_proyecto} />}
      {(inf.calibradas_cambiadas ?? []).length > 0 && <Calibradas xs={inf.calibradas_cambiadas!} />}
      {inf.tecnico_economico && (
        <details><summary>Evaluación técnico-económica: {inf.tecnico_economico.ok ? 'hecha' : inf.tecnico_economico.error ?? 'falló'}</summary>
          <pre className="report">{(inf.tecnico_economico.resumen ?? []).join('\n')}</pre></details>
      )}
      <div className="table-wrap table-short" role="region" aria-label="Cargas por alimentador" tabIndex={0}>
        <table className="table">
          <thead><tr><th>Alimentador</th><th className="num">{simular ? 'Se actualizarían' : 'Actualizadas'}</th>
            <th className="num">{simular ? 'Se crearían' : 'Creadas'}</th><th className="num">Fallos</th></tr></thead>
          <tbody>{inf.feeders.map((f) => <FilaFeeder key={f.feeder} f={f} simular={simular} />)}</tbody>
        </table>
      </div>
      {motivos('SED sin coincidencia en los alimentadores elegidos (omitidas)', inf.sin_alimentador, 'warn')}
      {motivos('Ambiguas (omitidas)', inf.ambiguas, 'warn')}
      {motivos('Cargas nuevas no creadas', inf.no_creadas, 'warn')}
      {(inf.plan_errores_de_fila ?? []).length > 0 && (
        <p className="muted">{cuenta(inf.plan_errores_de_fila!.length, 'fila con error', 'filas con error')} en los libros {plural(inf.plan_errores_de_fila!.length, 'no se envió', 'no se enviaron')}.</p>
      )}
      {/* 004:RF-122: el informe completo se descarga desde aquí; antes solo se nombraba y había que buscarlo en
          «Resultados» (lo encontró el recorrido F13 de cargas). */}
      <p className="row small muted">Informe completo: {resultado.report}{' '}
        <a className="btn btn-sm btn-ghost" href={api.fileUrl(ws.id, resultado.report, true)} download={resultado.report}
          aria-label={`Descargar ${resultado.report}`}>Descargar</a></p>
    </div>
  );
}

/** Spec 025, RF-61 a RF-66: la situación real con las cargas nuevas y sin obras. */
function CargasNuevasCaso({ c }: { c: NonNullable<CargasInforme['cargas_nuevas']> }) {
  const fuera = c.no_convergen;
  return (
    <div className={`alert ${fuera.length ? 'alert-warn' : ''}`}>
      <strong>«{c.caso}»</strong>: copia de «Sin proyecto» con las cargas nuevas, sin obras.{' '}
      {c.converge === false
        ? 'No converge ni sin cargas nuevas.'
        : <>Converge con {cuenta(c.activas.length, 'carga nueva', 'cargas nuevas')}{fuera.length ? `; ${fuera.length} quedan inactivas porque con ellas ya no converge` : ''}.</>}
      {fuera.length > 0 && (
        <ul className="small">{fuera.map((x) => <li key={x.variacion}>{x.texto ?? x.variacion}</li>)}</ul>
      )}
    </div>
  );
}

/** 042:RF-83: el diseño de una SET nueva, sola o de cada zona, y la variación creada. */
function SetNuevaVista({ s }: { s: ConProyectoResultado['set_nueva'] }) {
  const u = s.ubicacion_final ?? s.ubicacion;
  return (
    <>
      {s.obra && (s.obra.error
        ? <p className="alert alert-error">No se creó la obra: {s.obra.error}</p>
        : s.obra.variacion ? <p className="small">Variación creada: <strong>{s.obra.variacion}</strong></p> : null)}
      {s.diseno && (
        <p className="small">Potencia de diseño: ({fmtNum(s.diseno.kva_trasladado, 0)} kVA trasladados +{' '}
          {fmtNum(s.diseno.kva_nuevas, 0)} kVA nuevos) × {fmtNum(s.diseno.factor_crecimiento, 3)} (crecimiento{' '}
          {fmtNum(100 * s.diseno.tasa_ponderada, 2)} %/año, {s.diseno.anios} años) × {fmtNum(s.diseno.factor_seguridad, 2)}{' '}
          = <strong>{fmtNum(s.diseno.kva_diseno / 1000, 1)} MVA</strong>.</p>
      )}
      {s.modulo
        ? <p className="small">Módulo PIT: <strong>{s.modulo.descripcion}</strong> · {fmtNum(s.modulo.costo, 0)} {s.modulo.moneda}</p>
        : s.motivo_modulo && <p className="alert alert-warn">{s.motivo_modulo}</p>}
      {u && (
        <p className="small">Ubicación: {fmtNum(u.lat, 6)}, {fmtNum(u.lon, 6)}
          {u.utm ? ` · ${u.utm.crs} ${fmtNum(u.utm.este, 0)} E, ${fmtNum(u.utm.norte, 0)} N` : ''}
          {s.ubicacion ? ` · dispersión de los sorteos ${fmtNum(s.ubicacion.dispersion_m, 0)} m` : ''}
          {s.ubicacion_final ? (s.ubicacion_final.cumple ? ' · tensiones dentro de los límites'
            : ' · ningún punto probado deja todas las tensiones dentro de los límites') : ''}</p>
      )}
      {/* 073:RF-30, RF-40: la SET nueva también se comprueba en valle; la frase es la del servidor, que sin
          valle medido dice «no comprobado en valle» (RF-31). */}
      {s.oraculo?.valle_texto && <p className="small">En valle, con la SET nueva: {s.oraculo.valle_texto}</p>}
      {(s.ramas ?? []).length > 0 && (
        <div className="table-wrap table-short" role="region" aria-label="Ramas hacia la SET nueva" tabIndex={0}>
          <table className="table">
            <thead><tr><th>Alimentador</th><th>Rama desde</th><th>Se abre</th><th className="num">Barras</th>
              <th className="num">kW existentes</th><th>Cargas nuevas</th></tr></thead>
            <tbody>{s.ramas!.map((x) => (
              <tr key={`${x.alimentador}/${x.nodo}`}><td>{x.alimentador}</td><td>{x.nodo}</td><td>{x.entrada}</td>
                <td className="num">{fmtNum(x.barras)}</td><td className="num">{fmtNum(x.kw_existente, 0)}</td>
                <td className="small">{x.destino.join(', ')}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </>
  );
}

/** 086:RF-77: obras para el estado actual, sin cargas nuevas: solo los alimentadores que violan límites las llevan. */
function ObrasEstadoActual({ project = '', feeders, ocupado, conProyecto, cargas, onCorregir, capexVigente = null, onAplicarAparte }: {
  /** 114:RF-7: el proyecto de las obras, para la propuesta del agente en sombra. */
  project?: string;
  onAplicarAparte?: AplicarAparte;
  capexVigente?: CapexVigente | null;
  feeders: string[]; ocupado: boolean; conProyecto: ConProyectoResultado | null; cargas: CargaAplicadaEnDisco[];
  onCorregir: (tipoCambio: number | null, capex: string, rehacer: boolean) => void;
}) {
  const pref = useContext(PrefijoPasos);
  const textos = textosObras(cargas, feeders);
  const [tipoCambio, setTipoCambio] = useState('');
  const [capex, setCapex] = useState('');
  const [rehacer, setRehacer] = useState(false);
  const tc = Number(tipoCambio.replace(',', '.'));
  const tcValido = tipoCambio.trim() !== '' && Number.isFinite(tc) && tc > 0;
  return (
    <div className="step-box" id={pref + DESTINO.obrasAutomaticas} tabIndex={-1}>
      <h3>{textos.titulo}</h3>
      <p className="muted small">{lista(feeders)}: {textos.ayuda}</p>
      <div className="row">
        <label className="small">Tipo de cambio{' '}
          <input type="text" inputMode="decimal" size={7} value={tipoCambio} placeholder="p. ej. 3,495"
            aria-label="Tipo de cambio de los precios de pérdidas a la moneda del costo"
            onChange={(e) => setTipoCambio(e.target.value)} />
        </label>
        <label className="small">Libro CAPEX{' '}
          <input type="text" size={34} value={capex} placeholder={textoCapexVigente(capexVigente)}
            aria-label="Ruta del libro CAPEX de la empresa" onChange={(e) => setCapex(e.target.value)} />
        </label>
        <label className="small" title="Borra las obras de la escalera en estos alimentadores y las evalúa de nuevo">
          <input type="checkbox" checked={rehacer} onChange={(e) => setRehacer(e.target.checked)} /> Rehacer obras</label>
        <button className="btn btn-sm btn-primary" disabled={ocupado || (tipoCambio.trim() !== '' && !tcValido)}
          onClick={() => onCorregir(tcValido ? tc : null, capex.trim(), rehacer)}>
          {textos.boton}
        </button>
      </div>
      {conProyecto && <ConProyecto r={conProyecto} onAplicarAparte={onAplicarAparte} ocupado={ocupado} />}
      {/* 114:RF-7: el agente propone junto a la regla actual, sin aplicar; las obras se aplican con los botones de arriba. */}
      {project && <PropuestaAgente project={project} feeders={feeders} />}
    </div>
  );
}

/** 042:RF-114: aplicar en «Con proyecto» una obra de «Obra aparte»: alimentador y nombre de su variante. */
type AplicarAparte = (feeder: string, nombre: string) => void;

/** Spec 042, RF-12: qué carga va a la red existente y cuál a la SET nueva, y su diseño. */
function ConProyecto({ r, onAplicarAparte, ocupado = false }: { r: ConProyectoResultado; onAplicarAparte?: AplicarAparte;
  ocupado?: boolean }) {
  const e = r.escalera_por_cargas;
  const s = r.set_nueva;
  return (
    <div className="step-box">
      <h4>«Con proyecto» optimizado</h4>
      {e.orden.length > 0
        ? <p>Caben en la red existente con obras <strong>{e.caben}</strong> de {e.orden.length} cargas nuevas
          ({e.pruebas ? `de mayor a menor potencia; ${e.pruebas.length} escaleras medidas` : 'por alimentador'}).</p>
        // 086:RF-77: sin cargas nuevas, lo que se midió es el estado actual y sus obras.
        : <p>{RESUMEN_SIN_CARGAS}</p>}
      {e.a_set_nueva.length > 0 && (
        <p className="small">A la SET nueva: {lista(e.a_set_nueva.map((c) => `${c.sed} (${c.alimentador})`))}</p>
      )}
      {Object.entries(e.por_alimentador ?? {}).map(([f, a]) => (
        <AlternativasDe key={f} f={f} a={a} moneda={e.escalera?.moneda ?? ''} ocupado={ocupado}
          onAplicar={onAplicarAparte ? (nombre) => onAplicarAparte(f, nombre) : undefined} />))}
      {e.escalera && <Escalera r={e.escalera} />}
      {s.avisos.map((x) => <p key={x} className="muted small">{x}</p>)}
      {s.zonas
        ? s.zonas.map((z) => (
          <div key={z.zona}>
            <p><strong>Zona {z.zona}</strong>: {fmtNum(z.kw / 1000, 2)} MW ·{' '}
              {z.solucion === 'expreso' ? 'alimentador expreso desde su SET' : 'SET nueva'} · {lista(z.cargas)}</p>
            <SetNuevaVista s={z} />
          </div>))
        : <SetNuevaVista s={s} />}
    </div>
  );
}

/** 042:RF-58, RF-77: una tabla de alternativas, de menor a mayor costo anual. */
function TablaAlternativas({ lista, moneda, onAplicar, ocupado = false }: { lista: Alternativa[]; moneda: string;
  onAplicar?: (nombre: string) => void; ocupado?: boolean }) {
  const dinero = (x: number | null) => (x == null ? '—' : `${fmtNum(x, 0)} ${moneda}`);
  return (
    <div className="table-wrap table-short" role="region" aria-label="Alternativas de obras" tabIndex={0}>
      <table className="table">
        <thead><tr><th className="num">N.º</th><th>Obras</th><th className="num">Inversión</th>
          <th className="num">Costo anual</th><th>Sorteos</th><th>En valle</th><th className="num">Mínima de media p.u.</th>
          <th>Alcance</th><th>Plazo</th>
          {/* 042:RF-114: una obra aparte no está aplicada: se recomienda, y se aplica con su botón. */}
          {onAplicar ? <><th>Recomendada</th><th /></> : <th>Se aplica</th>}</tr></thead>
        <tbody>{porCosto(lista).map((x) => (
          <tr key={x.nombre} className={x.elegida ? 'strong' : ''}>
            <td className="num">{x.numero}</td>
            <td>{x.nombre}{x.factor ? <div className="muted small">dimensionada con factor {fmtNum(x.factor, 2)}</div> : null}</td>
            <td className="num">{dinero(x.inversion)}</td><td className="num">{dinero(x.costo_anual)}</td>
            <td>{sorteosDe(x)}</td><td>{valleDe(x)}</td><td className="num">{tensionDe(x)}</td><td>{alcanceDe(x)}</td>
            <td>{plazoDe(x)}</td><td>{x.elegida ? 'Sí' : 'No'}</td>
            {onAplicar && <td><button type="button" className={`btn btn-sm${x.elegida ? ' btn-primary' : ''}`}
              disabled={ocupado} onClick={() => onAplicar(x.nombre)}>Aplicar en «Con proyecto»</button></td>}
          </tr>))}</tbody>
      </table>
    </div>
  );
}

/** 042:RF-77: lo que paga la carga y, aparte, lo que no: esto último no está en «Con proyecto». */
function AlternativasDe({ f, a, moneda, onAplicar, ocupado = false }: { f: string; a: ConProyectoAlimentador; moneda: string;
  onAplicar?: (nombre: string) => void; ocupado?: boolean }) {
  const aparte = [['déficit previo', a.deficit_previo], ['sin comparación', a.sin_comparacion]] as const;
  return (
    <div>
      <p><strong>{f}</strong>: {cuenta(a.cargas, 'carga', 'cargas')}, {fmtNum(a.kw / 1000, 2)} MW ·{' '}
        {a.ya_cumple ? 'ya cumple, sin obra para la carga'
          : a.cumple ? 'cumple con obra' : <span className="badge err">la escalera no basta</span>}</p>
      {(a.alternativas ?? []).length > 0 && <TablaAlternativas lista={a.alternativas!} moneda={moneda} />}
      {aparte.map(([rotulo, d]) => d && (
        <div key={rotulo}>
          <p className="small"><strong>Obra aparte, {rotulo}</strong>: {cuenta(d.barras.length, 'barra', 'barras')} bajo el límite que
            la carga no causa. No está en «Con proyecto» ni en sus flujos; se midió con la máxima, sin sorteos.</p>
          <TablaAlternativas lista={d.alternativas} moneda={moneda} onAplicar={onAplicar} ocupado={ocupado} />
        </div>))}
    </div>
  );
}

/** 086:RF-48: las barras bajo el límite que la obra deja como estaban o de las que no hay comparación. */
function barrasAjenas(v: EscaleraResultado['alimentadores'][number]['tabla'][number]): number {
  return (v.bajo_limite?.previo.length ?? 0) + (v.bajo_limite?.sin_comparacion.length ?? 0);
}

/** Spec 025, RF-54 a RF-56: cada variante probada, la elegida y por qué no las demás. */
function Escalera({ r }: { r: EscaleraResultado }) {
  const dinero = (x: number | null) => (x == null ? '—' : `${fmtNum(x, 0)} ${r.moneda}`);
  return (
    <div className="step-box">
      <h4>Obras en escalera{r.anio_casos ? ` · casos de ${r.anio_casos}` : ''} · {r.sorteos} sorteos
        {r.tipo_cambio ? ` · tipo de cambio ${fmtNum(r.tipo_cambio, 3)}` : ''}</h4>
      {r.avisos.map((x) => <p key={x} className="muted small">{x}</p>)}
      {r.alimentadores.map((a) => (
        <div key={a.alimentador}>
          <p><strong>{a.alimentador}</strong>:{' '}
            {a.ya_cumple ? <>ya cumple tal como está, sin obra para las cargas</>
              : a.elegida ? <>se aplica «{a.elegida}»</>
              : <span className="badge err">ninguna cumple{a.mas_cercana ? `; la más cercana, «${a.mas_cercana}»` : ''}</span>}
          </p>
          {a.avisos.map((x) => <div key={x} className="muted small">{x}</div>)}
          {a.tabla.length > 0 && (
            <div className="table-wrap table-short" role="region" aria-label={`Variantes de ${a.alimentador}`} tabIndex={0}>
              <table className="table">
                <thead><tr><th>Variante</th><th>Con la máxima</th><th>Tensión que deja</th>
                  <th className="num">Sorteos que cumplen</th>
                  <th>En valle</th>
                  <th className="num">Inversión</th><th className="num">Costo anual</th><th>Por qué no</th></tr></thead>
                <tbody>{a.tabla.map((v) => (
                  <tr key={v.nombre} className={v.nombre === a.elegida ? 'strong' : ''}>
                    <td>{v.nombre}
                      {/* 063:RF-31: nodo de MT de cada banco y nodos de inicio y fin de los tramos. */}
                      {(v.ubicacion ?? []).map((u) => <div key={u} className="muted small">{u}</div>)}</td>
                    {/* 086:RF-50: con barras bajas que ella no causa, cumple para la carga, no para el alimentador. */}
                    <td>{v.error ? <span className="badge err">error</span> : !v.maxima ? 'no cumple'
                      : barrasAjenas(v) > 0 ? 'cumple para las cargas' : 'cumple'}</td>
                    {/* 063:RF-28: cuánto mejora cada escalón, también cuando no basta. */}
                    <td className="small">{Object.entries(v.u_cargas ?? {}).filter(([, u]) => u != null)
                      .map(([b, u]) => `${b}: ${fmtNum(u as number, 3)} p.u.`).join(' · ')}
                      {v.u_min_mt != null && <div className="muted">mínima de media {fmtNum(v.u_min_mt, 3)} p.u.</div>}
                      {barrasAjenas(v) > 0 && <div className="muted">{cuenta(barrasAjenas(v), 'barra', 'barras')} bajo el límite que esta obra no resuelve</div>}</td>
                    <td className="num">{v.fraccion == null ? '—' : `${fmtNum(100 * v.fraccion, 0)} %`}</td>
                    {/* 073:RF-30: la tensión máxima en valle, con su nodo y su fecha, o por qué no se comprobó. */}
                    <td className="small">{v.valle_texto ?? '—'}</td>
                    <td className="num">{dinero(v.inversion)}</td>
                    <td className="num">{dinero(v.costo_anual)}</td>
                    <td className="small">{v.error ?? v.motivo}</td>
                  </tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function FilaFeeder({ f, simular }: { f: CargasFeederInforme; simular: boolean }) {
  const act = (simular ? f.actualizarian : f.actualizadas) ?? [];
  const cre = (simular ? f.crearian : f.creadas) ?? [];
  const fallos = f.fallos ?? [];
  const kw = (foto: Record<string, unknown>) => (typeof foto.plini === 'number' ? fmtNum(foto.plini * 1000, 1) : '—');
  const kwDespues = (d: Record<string, unknown>) => (typeof d.kw === 'number' ? fmtNum(d.kw, 1) : kw(d));
  return <>
    <tr>
      <td className="strong">{f.feeder}</td>
      <td className="num">{fmtNum(act.length)}</td>
      <td className="num">{fmtNum(cre.length)}</td>
      <td className="num">{fallos.length ? <span className="badge err">{fallos.length}</span> : 0}</td>
    </tr>
    {(act.length > 0 || cre.length > 0 || fallos.length > 0) && <tr><td colSpan={4}>
      <details><summary>Detalle</summary>
        {act.length > 0 && <ul className="small">{act.slice(0, 200).map((a) => (
          <li key={a.sed}>{a.sed}: {kw(a.antes)} → {kwDespues(a.despues)} kW</li>))}</ul>}
        {cre.length > 0 && <ul className="small">{cre.map((c) => (
          <li key={c.sed}><strong>{c.sed}</strong> en {conexion(c)}{c.variacion ? ` · variación ${c.variacion}` : ''} · línea {c.tipo_linea ?? '—'}
            {c.origen_tipo_linea ? ` (${c.origen_tipo_linea})` : ''} · {fmtNum(c.tension_mt_kv ?? 0, 2)}/{fmtNum(c.tension_bt_kv ?? 0, 2)} kV
            {c.aviso ? ` · ${c.aviso}` : ''}</li>))}</ul>}
        {fallos.length > 0 && <ul className="small">{fallos.map((x) => <li key={x.sed}><strong>{x.sed}</strong>: {x.error}</li>)}</ul>}
      </details>
    </td></tr>}
  </>;
}
