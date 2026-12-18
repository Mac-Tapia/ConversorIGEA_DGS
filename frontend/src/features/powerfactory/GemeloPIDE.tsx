import { fmtNum, cuenta } from '../../shared/formato';
import { Ayuda } from '../../shared/ui';
import { useEffect, useId, useState } from 'react';
import { api } from '../../api/client';
import { useApp } from '../../shared/context';
import { MarcaValidacion } from '../../shared/MarcaValidacion';
import { CampoAnioPresentacion, motivoAnio } from './TipoDeAnalisis';
import type { ClaveTipoAnalisis, EpisodioResumen, ObraPIDE, PideResultado, PideAnualResultado, PideFuentes, PideSolicitud,
  TiposAnalisis } from '../../api/types';
import { AvisosPlegables } from '../../shared/AvisosPlegables';
import { aniosEnCadena, apiPorAnio } from './porAnio';

const RUBRO: Record<string, string> = {
  ampliacion_reforzamiento: 'Ampliación y reforzamiento', mejoramiento: 'Mejoramiento',
  remodelacion: 'Remodelación', innovacion_eficiencia: 'Innovación y eficiencia', seguridad: 'Seguridad',
};

/**
 * 5 · Planificación PIDE y gemelo digital (spec 024).
 *
 * Con el proyecto y los alimentadores de los pasos 1 y 2: diagnostica cada año del
 * horizonte en DIgSILENT, propone y prioriza las obras (art. 14 y 15 de la norma del PIDE)
 * y aplica solas en «Con proyecto» las que se construyen sin diseño, tras simularlas. El
 * gemelo aprende de cada acción y de los escenarios que simula en una copia del proyecto.
 */
/** Las clases de episodio del gemelo, en las palabras del operador; la clave interna queda en el «title». */
const CLASES_EPISODIO: Record<string, [string, string]> = {
  accepted: ['Aceptado', 'ok'], counterfactual: ['Escenario simulado', 'ok'], quarantine: ['En revisión', 'warn'],
  converged_with_violations: ['Converge con violaciones', 'err'], rejected: ['Rechazado', 'err'],
  not_converged: ['No converge', 'err'],
};

/** Los casos y acciones que guardan los episodios, como los nombra la web. */
export const TEXTO_EPISODIO: Record<string, string> = {
  sin_proyecto: 'Sin proyecto', con_proyecto: 'Con proyecto', cargas_nuevas: 'Cargas nuevas', caso_base: 'Caso base',
  ajuste: 'Calibración', cargas: 'Cargas nuevas', estudios: 'Estudios', obras: 'Obras', transferencia: 'Transferencia',
};

export function claseDeEpisodio(clase: string): [string, string] {
  return CLASES_EPISODIO[clase] ?? [clase.replace(/_/g, ' '), 'err'];
}

/** La fecha del episodio en la hora del equipo: «13 nov 2026, 18:23», no «2026-11-13T23:23:22+00:00». */
export function fechaDeEpisodio(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('es-PE', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

/** Cuántos avisos se ven por episodio; el resto se cuenta. */
const AVISOS_A_LA_VISTA = 2;

/**
 * Los avisos sin la ruta de DIgSILENT: «tensión 0.9468 p.u. en ElmTerm:Network Model.IntPrjfolder\\…\\11799.ElmTerm
 * fuera de 0.95–1.05 (NTCSE)» se lee «barra 11799 a 0,9468 p.u., fuera de 0,95–1,05 (NTCSE)» (usuario, 2026-11-13).
 */
export function avisoDeEpisodio(texto: string): string {
  const CLASE: Record<string, string> = { ElmTerm: 'barra', ElmLne: 'línea', ElmTr2: 'transformador', ElmLod: 'carga' };
  // La ruta lleva espacios («Network Model.IntPrjfolder\Network Data…»): va de «ElmX:» hasta el último tramo, el que
  // no sigue con otra «\».
  let t = texto.replace(/Elm\w+:[^\n]*?\\([^\\\s]+)\.(Elm\w+)(?![\\\w])/g,
    (_m, nombre: string, clase: string) => `${CLASE[clase] ?? clase} ${nombre}`);
  t = t.replace(/^tensión (\d+(?:\.\d+)?) p\.u\. en (barra \S+) fuera de/, (_m, u: string, b: string) => `${b} a ${u} p.u., fuera de`);
  return t.replace(/(\d)\.(\d)/g, '$1,$2');
}

export function avisosDeEpisodio(avisos: string[]): string {
  const textos = [...new Set(avisos.map(avisoDeEpisodio))];
  const resto = textos.length - AVISOS_A_LA_VISTA;
  return textos.slice(0, AVISOS_A_LA_VISTA).join(' · ') + (resto > 0 ? ` · y ${resto} más` : '');
}

export function GemeloPIDE({ project, feeders, plazo = null, anio: anioExterno, onAnio, tipos = null, capexVigente = null,
  anioDeducido = null }: {
  project: string; feeders: string[];
  /** 072:RF-29: el tipo de análisis elegido arriba; con él, el año de presentación es el mismo campo. */
  plazo?: ClaveTipoAnalisis | null; anio?: string; onAnio?: (a: string) => void; tipos?: TiposAnalisis | null;
  /** 072:RF-113: el libro CAPEX vigente del espacio, el que usa la API si la casilla queda vacía (042:RF-113). */
  capexVigente?: string | null;
  /** 072:RF-107: el año que la API usa sin año escrito (perfil o PIDE aprobado vigente). */
  anioDeducido?: number | null;
}) {
  const { ws, startJob, active, jobs, run } = useApp();
  const [capex, setCapex] = useState('');
  const [anioPropio, setAnioPropio] = useState('');
  const anio = anioExterno ?? anioPropio;
  const setAnio = onAnio ?? setAnioPropio;
  const [formato01, setFormato01] = useState('');
  const [implementar, setImplementar] = useState(true);
  // 072:RF-18, 025:RF-67: el tipo de cambio lo escribe el operador; la moneda del costo sale del perfil (086:RF-28).
  const [tipoCambio, setTipoCambio] = useState('');
  const [moneda, setMoneda] = useState<string | null>(null);
  const tcEscrito = tipoCambio.trim() !== '';
  const tcValido = tipoDeCambio(tipoCambio) !== null;
  // Lo que impide «Planificar», visible junto a su campo y enlazado al botón (no solo en el title).
  const ids = useId();
  const idMotivo = { tipo_cambio: `${ids}-tc`, anio: `${ids}-anio` } as const;
  const bloqueo = motivoPlanificar({ tipoCambio, anio, tipos });
  // 072:RF-34, RF-35: el largo plazo plantea las obras; el corto plazo no se planifica aquí (pasos 2 a 4).
  const plazoPeticion = planificacionDe(plazo);
  const aplicar = implementar && plazoPeticion !== 'largo_plazo';
  const [n, setN] = useState(20);
  const [episodios, setEpisodios] = useState<EpisodioResumen[]>([]);
  const pfBusy = Boolean(active.planeamiento || active.gemelo);
  const ultima = Object.values(jobs).filter((j) => j.kind === 'pide' && j.result &&
    (j.result as { project?: string }).project === project).pop();
  const r = (ultima?.result ?? null) as PideResultado | PideAnualResultado | null;
  const [modo, setModo] = useState<'historico' | 'anual' | 'cadena'>('historico');
  const aprendido = Object.values(jobs).filter((j) => j.kind === 'gemelo_aprender' && j.result).pop();

  const cargarEpisodios = async () => {
    const e = await run(() => api.gemeloEpisodios(ws.id, { proyecto: project }));
    if (e) setEpisodios(e);
  };
  useEffect(() => { if (project) void cargarEpisodios(); }, [project, ultima?.id, aprendido?.id]);  // eslint-disable-line react-hooks/exhaustive-deps
  // La moneda del perfil, solo para el rótulo: si no llega, no se supone ninguna (086:RF-28).
  useEffect(() => {
    if (!project) return;
    let vigente = true;
    api.informesContexto(ws.id, project, feeders).then((c) => { if (vigente) setMoneda(c.moneda); }).catch(() => undefined);
    return () => { vigente = false; };
  }, [ws.id, project, feeders.join('|')]);  // eslint-disable-line react-hooks/exhaustive-deps

  const decidir = async (o: ObraPIDE, decision: 'aceptada' | 'rechazada' | 'modificada') => {
    await run(() => api.pideDecision(ws.id, { project, codigo: o.codigo, decision }));
  };

  if (!feeders.length) return <p className="muted">Marque al menos un alimentador en el paso 2.</p>;
  return (
    <div>
      <h4>5.1 · Plan de inversiones (PIDE) <MarcaValidacion estudio={plazoPeticion === 'largo_plazo' ? 'largo_plazo' : 'pide'}
        motor="digsilent" /></h4>
      <label className="field"><span>Flujo de planeamiento</span>
        <select value={modo} disabled={pfBusy} onChange={(e) => setModo(e.target.value as typeof modo)}>
          <option value="historico">Diagnóstico y propuesta del horizonte</option>
          <option value="anual">Continuación anual desde corto plazo aceptado</option>
          <option value="cadena">Años en cadena, con obras solo donde no se cumple</option>
        </select></label>
      {modo === 'cadena' ? <FormularioPideEnCadena busy={pfBusy || !project} encadenar={(anios) => startJob(() =>
        apiPorAnio.encadenar({ space: ws.id, project, alimentadores: feeders, anios }))} /> : modo === 'anual' ? <FormularioPideAnual key={`${ws.id}:${project}:${feeders.join('|')}`} ws={ws.id}
        project={project} feeders={feeders} busy={pfBusy} planificar={(body) => startJob(() => api.pide(ws.id, body))} /> : <>
      <Ayuda>Diagnóstico de «Sin proyecto» en DIgSILENT para cada año del horizonte, obras por rubro con su
        costo, evaluación (art. 14) y prioridad (art. 15). Los bancos y las ternas se simulan y, si funcionan, se aplican
        solos en «Con proyecto», cada uno en su variación para poder deshacerlo.</Ayuda>
      <div className="row">
        <label className="field grow"><span>Libro CAPEX (ruta en el servidor, opcional)</span>
          <input className="search" value={capex} placeholder={capexVigente ? `vacía: ${capexVigente}` : 'p. ej. D:\\…\\capex.xlsx'}
            onChange={(e) => setCapex(e.target.value)} /></label>
        <CampoAnioPresentacion anio={anio} onAnio={setAnio} tipos={tipos}
          placeholder={anioDeducido ? `vacío: ${anioDeducido}` : 'sin él, sin módulos'}
          idMotivo={idMotivo.anio} />
        <label className="field grow"><span>Formato 01 de la empresa (ruta en el servidor, opcional)</span>
          <input className="search" value={formato01} placeholder="p. ej. D:\…\formato01.xlsx"
            onChange={(e) => setFormato01(e.target.value)} /></label>
        <label className="field"><span>Tipo de cambio{moneda ? ` (a ${moneda})` : ''}, opcional</span>
          <input type="text" inputMode="decimal" size={8} value={tipoCambio} placeholder="p. ej. 3,495"
            aria-label="Tipo de cambio de los precios de pérdidas a la moneda del costo"
            aria-invalid={tcEscrito && !tcValido} aria-describedby={tcEscrito && !tcValido ? idMotivo.tipo_cambio : undefined}
            onChange={(e) => setTipoCambio(e.target.value)} />
          {tcEscrito && !tcValido && <small id={idMotivo.tipo_cambio} className="alert alert-warn">{MOTIVO_TIPO_CAMBIO}</small>}
        </label>
        <label className="check" title={plazoPeticion === 'largo_plazo' ? 'El plan de largo plazo plantea las obras; no las aplica.' : undefined}>
          <input type="checkbox" checked={aplicar} disabled={plazoPeticion === 'largo_plazo'}
            onChange={(e) => setImplementar(e.target.checked)} /> Aplicar solas las obras que funcionan</label>
        <button className="btn btn-pf" disabled={pfBusy || !project || bloqueo !== null}
          aria-describedby={bloqueo ? idMotivo[bloqueo.causa] : undefined}
          onClick={() => startJob(() => api.pide(ws.id, cuerpoPlanificar(project, feeders, plazo, {
            capex, anio, formato01, implementar, tipoCambio })))}>
          {plazoPeticion === 'largo_plazo' ? 'Planificar el largo plazo' : plazoPeticion === 'pide' ? 'Planificar como PIDE' : 'Planificar'}
        </button>
      </div>
      {plazo === 'corto_plazo' && <p className="small muted">Tipo elegido: corto plazo. Se resuelve en los pasos 2 a 4
        («Con proyecto» y sus informes); aquí se planifican el PIDE y el largo plazo, que escriben los dos entregables
        si no elige uno de ellos arriba.</p>}
      {plazoPeticion && <p className="small muted">{plazoPeticion === 'largo_plazo'
        ? 'Tipo elegido: planeamiento de largo plazo. Se escriben solo sus módulos (F01 a F07) y las obras se plantean, sin aplicarlas.'
        : 'Tipo elegido: PIDE. Se escriben sus módulos (F08 a F15) y los del plan de largo plazo que consume (F01 a F07).'}</p>}
      </>}
      {r && ('modo' in r && r.modo === 'anual'
        ? <VistaPideAnual r={r} ws={ws.id} /> : <ResultadoPIDE r={r as PideResultado} ws={ws.id} decidir={decidir} tipos={tipos} />)}

      {/* 086:RF-15 (usuario, 2026-11-13): el gemelo, también en la edición de producto. */}
      <>
      <h4>5.2 · Gemelo digital <MarcaValidacion estudio="gemelo" motor="pinn" /></h4>
      <Ayuda>Aprende de cada acción en DIgSILENT. Aquí simula escenarios (demanda y tramos fuera de servicio)
        en una copia del proyecto, que se borra al terminar, y reentrena el modelo si toca.</Ayuda>
      <div className="row">
        <label className="field"><span>Escenarios</span>
          <input type="number" min={1} max={200} value={n} onChange={(e) => setN(Number(e.target.value) || 1)} /></label>
        <button className="btn btn-pf" disabled={pfBusy || !project}
          onClick={() => startJob(() => api.gemeloAprender(ws.id, { project, feeders, n }))}>Aprender</button>
        <button className="btn btn-ghost btn-sm" onClick={() => void cargarEpisodios()}>Actualizar</button>
        <button className="btn btn-ghost btn-sm"
          title="Episodios nuevos y fuera del dominio del modelo por familia, y si conviene reentrenar"
          onClick={() => startJob(() => api.gemeloDeriva(ws.id))}>Revisar deriva</button>
        <button className="btn btn-ghost btn-sm" title="Deja en uso el modelo del gemelo promovido antes del actual"
          onClick={() => void run(() => api.volverModelo('gemelo'))}>Volver al modelo anterior</button>
      </div>
      {episodios.length > 0 && (
        <div className="table-wrap table-short" role="region" aria-label="Episodios del gemelo" tabIndex={0}>
          <table className="table">
            <thead><tr><th>Fecha</th><th>Caso</th><th>Clase</th><th>Acción</th><th>Avisos</th></tr></thead>
            <tbody>{episodios.slice(-50).reverse().map((e) => {
              const [texto, tono] = claseDeEpisodio(e.clase);
              return (
                <tr key={e.episode_id}>
                  <td className="small" title={e.creado}>{fechaDeEpisodio(e.creado)}</td>
                  <td>{TEXTO_EPISODIO[e.caso] ?? e.caso}</td>
                  <td><span className={`badge ${tono}`} title={e.clase}>{texto}</span></td>
                  <td className="small">{e.accion ? TEXTO_EPISODIO[e.accion] ?? e.accion : '—'}</td>
                  <td className="small">{avisosDeEpisodio([...e.bloqueos, ...e.violaciones])}</td>
                </tr>);
            })}</tbody>
          </table>
        </div>
      )}
      </>
    </div>
  );
}

/** 072:RF-29: qué tipo va en la petición: el corto plazo no se planifica aquí, así que no lo lleva. */
export function planificacionDe(plazo: ClaveTipoAnalisis | null): 'pide' | 'largo_plazo' | null {
  return plazo === 'pide' || plazo === 'largo_plazo' ? plazo : null;
}

/** 072:RF-34, RF-35: el cuerpo de «Planificar»; en largo plazo nunca pide aplicar obras. */
export function cuerpoPlanificar(project: string, feeders: string[], plazo: ClaveTipoAnalisis | null,
  f: { capex: string; anio: string; formato01: string; implementar: boolean; tipoCambio?: string }): PideSolicitud {
  const tipo = planificacionDe(plazo);
  // 072:RF-18, 025:RF-67: el tipo de cambio va SOLO si el operador lo escribe; sin él, la llamada no cambia.
  const tc = tipoDeCambio(f.tipoCambio ?? '');
  return { project, feeders, capex: f.capex.trim() || null, anio_presentacion: f.anio.trim() ? Number(f.anio) : null,
    formato_01: f.formato01.trim() || null, implementar: f.implementar && tipo !== 'largo_plazo',
    ...(tipo ? { plazo: tipo } : {}), ...(tc !== null ? { tipo_cambio: tc } : {}) };
}

const MOTIVO_TIPO_CAMBIO = 'El tipo de cambio debe ser un número mayor que cero.';

/**
 * 072:RF-18, RF-36: lo que impide «Planificar» con lo escrito, y en qué campo está, para enlazarlo al botón; ``null`` si
 * nada. El texto se ve junto a su campo, una sola vez; el botón solo lo señala (antes iba solo en su title).
 */
export function motivoPlanificar(f: { tipoCambio: string; anio: string; tipos: TiposAnalisis | null }):
  { causa: 'tipo_cambio' | 'anio'; texto: string } | null {
  if (f.tipoCambio.trim() !== '' && tipoDeCambio(f.tipoCambio) === null) return { causa: 'tipo_cambio', texto: MOTIVO_TIPO_CAMBIO };
  const anio = motivoAnio(f.anio, f.tipos);
  return anio ? { causa: 'anio', texto: anio } : null;
}

/** El tipo de cambio escrito, con coma o punto decimal; null si está vacío o no es un número positivo. */
export function tipoDeCambio(texto: string): number | null {
  const t = texto.trim();
  if (!t) return null;
  const n = Number(t.replace(',', '.'));
  return Number.isFinite(n) && n > 0 ? n : null;
}

/** 072:RF-32: los documentos del estudio agrupados por su entregable, con las claves de módulo del servidor. */
export function porEntregable(ficheros: string[], tipos: TiposAnalisis | null): { titulo: string; ficheros: string[] }[] {
  const grupos = (tipos?.tipos ?? []).filter((t) => t.clave !== 'corto_plazo').map((t) => ({
    titulo: t.titulo, claves: t.entregables.map((e) => e.clave), ficheros: [] as string[] }));
  const otros: string[] = [];
  for (const f of ficheros) {
    // «3_formulacion_pide_<token>.docx»: el número y la clave del módulo, como los escribe el servidor.
    const clave = f.replace(/^\d+_/, '');
    const g = grupos.find((x) => x.claves.some((c) => clave.startsWith(`${c}_`)));
    (g ? g.ficheros : otros).push(f);
  }
  return [...grupos.filter((g) => g.ficheros.length).map(({ titulo, ficheros: fs }) => ({ titulo, ficheros: fs })),
    ...(otros.length ? [{ titulo: 'Documentos del estudio', ficheros: otros }] : [])];
}

function ResultadoPIDE({ r, ws, decidir, tipos }: { r: PideResultado; ws: string;
  decidir: (o: ObraPIDE, d: 'aceptada' | 'rechazada' | 'modificada') => void; tipos: TiposAnalisis | null }) {
  return (
    <div className="alert">
      <AvisosPlegables avisos={r.avisos} />
      <p className="small">Años: {r.anios.map((a) => `${String(a.anio).padStart(2, '0')} (${cuenta(a.problemas, 'problema', 'problemas')}, mín. ${fmtNum(a.vm_min ?? null, 3)} p.u.)`).join(' · ')}</p>
      {r.implementadas.map((x) => <p key={x.codigo} className="alert alert-ok">{x.codigo} {x.alternativa}: {x.aviso}</p>)}
      <div className="table-wrap table-short" role="region" aria-label="Obras del plan por año" tabIndex={0}>
        <table className="table">
          <thead><tr><th>Prioridad</th><th>Año</th><th>Rubro</th><th>Obra</th><th>Dónde</th><th>Inversión</th>
            <th>Costo anual</th><th>Estado</th><th>Decisión</th></tr></thead>
          <tbody>{r.obras.map((o) => (
            <tr key={o.codigo}>
              <td>{o.prioridad}</td><td>{String(o.anio).padStart(2, '0')}</td><td className="small">{RUBRO[o.rubro] ?? o.rubro}</td>
              <td className="strong">{o.codigo} · {o.denominacion ?? o.alternativa}</td>
              <td className="small">{o.alimentador} · {o.elemento}</td>
              <td>{fmtNum(o.ci, 0)}</td><td>{fmtNum(o.regulada?.costo_anual ?? null, 0)}</td>
              <td className="small">{o.variacion_autonoma ? `aplicada (${o.variacion_autonoma})`
                : o.descartada ?? (o.sobredimensionada ? 'sobredimensionada' : o.motivo_sin_obra ?? 'propuesta')}</td>
              <td><div className="chips">
                {(['aceptada', 'rechazada', 'modificada'] as const).map((d) => (
                  <button key={d} className="chip" onClick={() => decidir(o, d)}>{d}</button>))}
              </div></td>
            </tr>))}</tbody>
        </table>
      </div>
      <a className="btn btn-sm btn-ghost" href={api.fileUrl(ws, r.formatos, true)}>Formatos 01 a 15 · {r.formatos}</a>
      {porEntregable(r.informes_planeamiento ?? [], tipos).map((g) => (
        <div key={g.titulo} className="row"><span className="small strong">{g.titulo}:</span>
          {g.ficheros.map((f) => <a key={f} className="btn btn-sm btn-ghost" href={api.fileUrl(ws, f, true)}>{f}</a>)}</div>))}
      {r.con_y_sin && (
        <p className="small">Con y sin proyecto: {r.con_y_sin.hueco
          ?? `VAN ${fmtNum(r.con_y_sin.van ?? null, 0)}, TIR ${r.con_y_sin.tir != null ? `${fmtNum(r.con_y_sin.tir * 100, 2)} %` : 'no tiene'}; solo mide el ahorro de pérdidas`}</p>)}
      {r.huecos && r.huecos.length > 0 && (
        <details><summary className="small">Datos que faltan en los formatos ({r.huecos.length})</summary>
          <ul className="small">{r.huecos.map((h) => (
            <li key={`${h.formato}-${h.campo}-${h.motivo}`}>{h.formato}{h.campo ? ` · ${h.campo}` : ''}: {h.motivo}</li>))}</ul>
        </details>)}
    </div>
  );
}

/** 072:RF-25, 072:RF-28: obras físicas explícitas, ninguna inferida por su nombre. */
export function cuerpoPideAnual(project: string, feeders: string[], fuentes: PideFuentes,
  estudio: string, fin: number, texto: string): PideSolicitud {
  if (!project || !feeders.length) throw new Error('Elija proyecto y alimentadores.');
  if (!/^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$/.test(estudio)) throw new Error('Indique un identificador de estudio nuevo.');
  if (!Number.isInteger(fin) || fin <= fuentes.corto_plazo.anio) throw new Error('El año final debe continuar el corto plazo.');
  const obras = texto.split(/\r?\n/).filter((x) => x.trim()).map((linea) => {
    const partes = linea.split('|');
    const anio = Number(partes[0]?.trim()); const variacion = partes[1]?.trim() ?? '';
    if (partes.length !== 2 || !Number.isInteger(anio) || anio <= fuentes.corto_plazo.anio || anio > fin ||
      !/[\\/]/.test(variacion) || !variacion.endsWith('.IntScheme')) {
      throw new Error('Cada obra requiere año relativo e identidad completa de variación física, separados por |.');
    }
    return { anio, variacion };
  });
  if (new Set(obras.map((o) => o.variacion)).size !== obras.length) throw new Error('Una obra física no puede repetirse.');
  return { project, feeders, modo: 'anual', anual: { estudio_id: estudio, anio_fin: fin,
    corto_plazo: fuentes.corto_plazo, proyeccion_anual: fuentes.proyeccion_anual, obras_por_anio: obras } };
}

/** 072:RF-18, 072:RF-24: archivos del operador; subir no es aceptar el modelo. */
export function FormularioPideAnual({ ws, project, feeders, busy, planificar }: {
  ws: string; project: string; feeders: string[]; busy: boolean;
  planificar: (body: PideSolicitud) => Promise<unknown> }) {
  const [perfil, setPerfil] = useState<File | null>(null);
  const [evaluacion, setEvaluacion] = useState<File | null>(null);
  const [corto, setCorto] = useState<File | null>(null);
  const [fuentes, setFuentes] = useState<PideFuentes | null>(null);
  const [estudio, setEstudio] = useState(''); const [fin, setFin] = useState('');
  const [obras, setObras] = useState(''); const [error, setError] = useState('');
  const [subiendo, setSubiendo] = useState(false);
  const subir = async () => {
    if (!perfil || !evaluacion || !corto) { setError('Seleccione los tres archivos JSON.'); return; }
    setError(''); setSubiendo(true); setFuentes(null);
    try { setFuentes(await api.pideFuentes(ws, perfil, evaluacion, corto)); }
    catch (e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setSubiendo(false); }
  };
  const iniciar = async () => {
    try {
      if (!fuentes) throw new Error('Cargue las tres fuentes del estudio.');
      const body = cuerpoPideAnual(project, feeders, fuentes, estudio.trim(), Number(fin), obras);
      setError(''); await planificar(body);
    } catch (e) { setError(e instanceof Error ? e.message : String(e)); }
  };
  return <section>
    <Ayuda>Continúa copias del corto plazo con demanda P/Q anual aceptada por carga y, cuando corresponde,
      por fase. Cada obra se conserva en los años siguientes. Sin evaluación anual aceptada, datos físicos completos
      u obra suficiente, el estudio se bloquea. No se extrapola el pronóstico de 28 días.</Ayuda>
    <fieldset disabled={busy || subiendo}>
      <legend>Fuentes del estudio anual</legend>
      <div className="row">
        <label className="field grow"><span>Perfil anual (JSON)</span><input type="file" accept=".json,application/json"
          onChange={(e) => { setPerfil(e.target.files?.[0] ?? null); setFuentes(null); }} /></label>
        <label className="field grow"><span>Evaluación del modelo (JSON)</span><input type="file" accept=".json,application/json"
          onChange={(e) => { setEvaluacion(e.target.files?.[0] ?? null); setFuentes(null); }} /></label>
        <label className="field grow"><span>Evidencia del corto plazo (JSON)</span><input type="file" accept=".json,application/json"
          onChange={(e) => { setCorto(e.target.files?.[0] ?? null); setFuentes(null); }} /></label>
        <button className="btn btn-ghost" disabled={!perfil || !evaluacion || !corto} onClick={() => void subir()}>Cargar fuentes</button>
      </div>
      <p className="small muted">La evaluación debe identificar modelo, dataset, año base y horizonte anual aceptado.
        Subir estos archivos conserva su procedencia; no concede aceptación científica.</p>
      {fuentes && <div className="alert"><p>Corto plazo: año {fuentes.corto_plazo.anio}, base {fuentes.corto_plazo.anio_base}.</p>
        <p className="small">Caso: {fuentes.corto_plazo.caso}<br />Escenario: {fuentes.corto_plazo.escenario}</p>
        <p className="small">Obras iniciales: {fuentes.corto_plazo.variaciones.join(' · ') || 'ninguna declarada'}</p>
        <FuentesPide fuentes={fuentes.fuentes} /></div>}
      <div className="row">
        <label className="field grow"><span>Identificador del estudio (nuevo)</span><input value={estudio}
          onChange={(e) => setEstudio(e.target.value)} placeholder="Identificador único, sin sobrescribir estudios" /></label>
        <label className="field"><span>Año relativo final</span><input type="number" min={(fuentes?.corto_plazo.anio ?? 4) + 1}
          value={fin} onChange={(e) => setFin(e.target.value)} /></label>
      </div>
      <label className="field"><span>Obras físicas por año</span><textarea value={obras} rows={4}
        onChange={(e) => setObras(e.target.value)} placeholder="Una línea por obra: año relativo | identidad completa de variación física" /></label>
      <p className="small muted">Use las variaciones físicas ya preparadas en el proyecto. Puede dejar la lista vacía para
        diagnosticar; ante el primer incumplimiento sin obra suficiente, el estudio se detiene y lo informa.</p>
      <button className="btn btn-pf" disabled={!project || !fuentes} onClick={() => void iniciar()}>Continuar año a año</button>
      <p className="small muted">Cancelar en el Registro termina la etapa en curso y restituye el estado original;
        conserva el informe y las copias parciales. La restitución se confirma por relectura.</p>
    </fieldset>
    {error && <p role="alert" className="alert alert-err">{error}</p>}
  </section>;
}

function FuentesPide({ fuentes }: { fuentes: Record<string, unknown> }) {
  return <details><summary>Fuentes y huellas</summary><dl className="small">
    {Object.entries(fuentes).map(([k, v]) => <div key={k}><dt>{k.replaceAll('_', ' ')}</dt><dd>{String(v)}</dd></div>)}
  </dl></details>;
}

/** 072:RF-26, 072:RF-27: conserva resultado parcial y separa las aceptaciones. */
export function VistaPideAnual({ r, ws }: { r: PideAnualResultado; ws: string }) {
  const medida = (m?: PideAnualResultado['anios'][number]['antes']) => m
    ? `${m.converge ? 'Converge' : 'No converge'} · ${m.cumple ? 'Cumple' : 'Incumple'} · ${cuenta(m.problemas.length, 'problema', 'problemas')}`
    : 'Sin medir';
  return <section className="alert">
    <h4>Resultado anual: {r.estado.replaceAll('_', ' ')}</h4>
    <p className="small">Proyecto: {r.project} · Alimentadores: {r.feeders.join(' · ')}</p>
    {r.error && <p role="alert" className="alert alert-err">{r.error}</p>}
    {(r.avisos ?? []).map((a, i) => <p key={i} className="alert alert-warn">{a}</p>)}
    <p>Aceptación nativa pendiente. La ejecución y la convergencia no acreditan aceptación eléctrica o científica.</p>
    <p>Restitución: <strong>{r.restitucion?.ok ? 'Confirmada por relectura' : 'Sin confirmar'}</strong>
      {r.restitucion?.diferencias.length ? ` · ${r.restitucion.diferencias.join(' · ')}` : ''}</p>
    {r.primer_anio_incumplimiento != null && <p>Primer incumplimiento: año relativo {r.primer_anio_incumplimiento}.</p>}
    <div className="table-wrap"><table className="table"><thead><tr><th>Año</th><th>Antes de obras</th><th>Después</th><th>Obras y casos</th></tr></thead>
      <tbody>{r.anios.map((a) => <tr key={a.anio}><td>{a.anio_calendario} (año {a.anio})</td>
        <td>{medida(a.antes)}</td><td>{medida(a.despues)}</td><td className="small">
          <p>Aplicadas: {a.obras_aplicadas.join(' · ') || 'ninguna'}</p>
          <p>Acumuladas: {a.obras_acumuladas?.join(' · ') || 'sin relectura'}</p>
          {Object.entries(a.casos).map(([rol, caso]) => <p key={rol}>{rol}: {caso}</p>)}</td></tr>)}</tbody></table></div>
    <FuentesPide fuentes={r.fuentes} />
    {r.report && <a className="btn btn-ghost btn-sm" href={api.fileUrl(ws, r.report)} target="_blank" rel="noreferrer">Informe anual JSON</a>}
    <p className="small muted">Pendientes: revisión humana de entregables y costos de la fuente oficial exigida cuando no estén acreditados.</p>
  </section>;
}

/** 118:RF-90: cada año parte del «Con proyecto» del anterior; la escalera solo toca el alimentador fuera de norma. */
function FormularioPideEnCadena({ busy, encadenar }: { busy: boolean; encadenar: (anios: number[]) => void }) {
  const [texto, setTexto] = useState('1-4');
  const anios = aniosEnCadena(texto);
  return (
    <div className="row">
      <label className="field"><span>Años</span>
        <input type="text" size={16} value={texto} placeholder="p. ej. 1-4, 8, 12" aria-invalid={anios === null}
          onChange={(e) => setTexto(e.target.value)} /></label>
      <button className="btn btn-pf" disabled={busy || anios === null} onClick={() => { if (anios) encadenar(anios); }}>
        Encadenar los años</button>
      {anios === null && <small className="alert alert-warn">Escriba años del 1 al 40, p. ej. 1-4, 8, 12.</small>}
    </div>
  );
}
