import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import {
  LIBROS_RED, leerAnios, pit, type AreaPit, type AreasPit, type CapacidadesPit, type PasoPit, type ProcedimientoPit,
} from '../../api/pit';
import type { Job } from '../../api/types';
import { AvisosTrabajo } from '../../shared/AvisosTrabajo';
import { useApp } from '../../shared/context';
import { ElegirFuente } from '../../shared/ElegirFuente';
import { fuentes, type Fuente, type RedDelEspacio } from '../../api/fuentes';
import { FileDrop, GuardarSalida } from '../../shared/ui';
import { DatosF100 } from './DatosF100';
import { PfdPit } from './PfdPit';

interface ResultadoDiagnostico {
  salida_relativa?: string | null; completo?: boolean; avisos?: string[]; motor?: string; motivo?: string;
}
interface ResultadoExpediente {
  tipo?: string; estado?: string; carpeta_relativa?: string | null; salidas_relativas?: Record<string, string>;
  pendientes?: { causa?: string }[]; libro_f000?: { motivo?: string }; motivo?: string;
  estudio_digsilent?: { completo?: boolean; salida_relativa?: string | null };
}

/** 107:RF-23: el nombre de cada motor como lo lee el operador. */
const NOMBRE_MOTOR: Record<string, string> = { abierto: 'Motor abierto', digsilent: 'DIgSILENT' };
/** 107:RF-24: un trabajo que terminó con resultado, también incompleto o sin converger, se enseña con su motivo. */
const CON_RESULTADO = ['done', 'parcial', 'no_converge'];
/**
 * 086:RF-184: también el fallido y el cancelado: «ultimo» solo tomaba los terminados, y tras un diagnóstico fallido la
 * sección seguía enseñando el anterior, bueno, como si fuera el de ahora (recorrido e2e f16, L7).
 */
const TERMINADOS = [...CON_RESULTADO, 'failed', 'cancelled'];

const nombre = (rel: string) => rel.split('/').pop() ?? rel;
/** 107:RF-19: una entrada de la empresa elegida (su fuente) o subida ahora, que queda en la empresa (109:RF-25). */
type Entrada = Fuente | File | null;

/** El último trabajo terminado de un tipo en este espacio, también fallido o cancelado. */
function ultimo<R>(jobs: Record<string, Job>, wsId: string, kind: string): Job<R> | undefined {
  return Object.values(jobs).filter((j) => j.kind === kind && j.workspace_id === wsId && TERMINADOS.includes(j.status))
    .pop();
}

/** El resultado del último trabajo si terminó con él, y si no, por qué no hay ninguno: su error o la cancelación. */
function terminado<R>(job: Job<R> | undefined): { result?: R; fallo?: string } {
  if (!job) return {};
  if (job.status === 'failed') return { fallo: `fallido: ${job.error || 'vea el Registro de trabajos'}` };
  // Un cancelado puede traer lo que alcanzó a hacer; se enseña, y se dice que no está completo.
  if (job.status === 'cancelled') return { result: job.result ?? undefined, fallo: 'cancelado: no está completo' };
  return { result: job.result };
}

const ESTADO_PASO: Record<PasoPit['estado'], string> = { hecho: 'Hecho', listo: 'Listo', falta: 'Falta' };

/** 107:RF-53: sin áreas válidas, por qué y cómo declararla; las apartadas, con su motivo. */
export function MotivoSinAreas({ datos }: { datos: AreasPit | null }) {
  if (!datos) return null;
  return (
    <>
      {datos.areas.length === 0 && datos.motivo && (
        <div className="alert alert-warn" role="status">
          <p><strong>Sin área de demanda:</strong> {datos.motivo}</p>
          {datos.como_declarar && <p className="small">Cómo declararla: {datos.como_declarar}</p>}
        </div>
      )}
      {(datos.rechazadas?.length ?? 0) > 0 && (
        <details className="small">
          <summary>Áreas del perfil fuera del catálogo ({datos.rechazadas!.length})</summary>
          <ul>{datos.rechazadas!.map((a) => <li key={a.codigo}>{a.motivo}</li>)}</ul>
        </details>
      )}
    </>
  );
}

/** 107:RF-58: los pasos del estudio en el orden de la Norma Tarifas, con su estado, y los formatos exigidos. */
export function PasosDeLaNorma({ proc }: { proc: ProcedimientoPit | null }) {
  return (
    <section className="procedimiento-pit" aria-label="Procedimiento de la norma">
      <h3>Procedimiento de la norma</h3>
      {proc && (
        <>
          <p className="muted small">{proc.norma.acto || 'Sin secuencia en la biblioteca normativa'}</p>
          <ol>
            {proc.pasos.map((p) => (
              <li key={p.id}>
                <strong>{p.nombre}</strong> <span className="muted small">num. {p.numeral}</span>{' '}
                <span className={`chip chip-${p.estado}`}>{ESTADO_PASO[p.estado]}</span>
                {p.detalle && <span className="small"> · {p.detalle}</span>}
                {p.falta && <span className="small"> · falta: {p.falta}</span>}
              </li>
            ))}
          </ol>
          {proc.huecos.length > 0 && (
            <p className="alert alert-warn small">Huecos de la norma: {proc.huecos.join('; ')}</p>
          )}
          {proc.formatos.length > 0 && (
            <details>
              <summary>Formatos exigidos ({proc.formatos.length})</summary>
              <table className="small" aria-label="Formatos exigidos">
                <thead><tr><th>Formato</th><th>Título</th><th>Plantilla</th></tr></thead>
                <tbody>{proc.formatos.map((f) => (
                  <tr key={f.codigo}><td>{f.codigo}</td><td>{f.titulo}</td><td>{f.transcrito ? 'transcrita' : 'sin transcribir'}</td></tr>
                ))}</tbody>
              </table>
            </details>
          )}
        </>
      )}
    </section>
  );
}

/**
 * Pestaña «Estudio PIT» (107 T13): el diagnóstico de la red del área y el expediente del Plan de Inversiones en
 * Transmisión, como trabajos del carril engine, y el registro de las observaciones de Osinergmin. Desde la 107:RF-52
 * a RF-58, el área, el periodo, los años y los pasos salen de la Norma Tarifas de la biblioteca normativa, y la
 * demanda del libro F-100.
 */
export function EstudioPit() {
  const { ws, jobs, active, startJob, run } = useApp();
  const [datosAreas, setDatosAreas] = useState<AreasPit | null>(null);
  const [proc, setProc] = useState<ProcedimientoPit | null>(null);
  const [caps, setCaps] = useState<CapacidadesPit | null>(null);
  const [area, setArea] = useState('');
  const [periodo, setPeriodo] = useState('');
  const [quitados, setQuitados] = useState<number[]>([]);
  const [aniosTexto, setAniosTexto] = useState('');
  const [motor, setMotor] = useState('abierto');
  const [proyectoPf, setProyectoPf] = useState('');
  const [libro, setLibro] = useState<Entrada>(null);
  const [f100, setF100] = useState<Entrada>(null);
  const [proyeccion, setProyeccion] = useState<Entrada>(null);
  const [alternativas, setAlternativas] = useState<Entrada>(null);
  const [partida, setPartida] = useState<Entrada>(null);
  const [f200, setF200] = useState<Entrada>(null);
  const [porAnios, setPorAnios] = useState(false);
  const [red, setRed] = useState<RedDelEspacio | null>(null);
  const [elegida, setElegida] = useState('');
  const [obs, setObs] = useState<File | null>(null);
  const areas: AreaPit[] = datosAreas?.areas ?? [];
  const empresa = datosAreas?.empresa ?? '';

  useEffect(() => {
    void run(() => pit.areas(ws.id)).then((r) => {
      if (!r) return;
      setDatosAreas(r);
      setArea((a) => a || r.areas[0]?.codigo || '');
    });
    // 107:RF-19: la red convertida del espacio, si la hay; sin carga, no hay nada que decir.
    fuentes.red(ws.id).then((r) => setRed(r.disponible === false ? null : r)).catch(() => setRed(null));
    void run(() => pit.capacidades()).then((r) => { if (r) setCaps(r); });
  }, [run, ws.id]);

  // 107:RF-55, RF-58: el procedimiento del área y del periodo; sin periodo elegido, el que propone la norma.
  useEffect(() => {
    void run(() => pit.procedimiento(ws.id, area, periodo)).then((r) => {
      if (!r) return;
      setProc(r);
      setPeriodo((p) => p || r.periodo);
    });
  }, [run, ws.id, area, periodo, f100, libro]);

  // 107:RF-23: con DIgSILENT el trabajo va a su carril, y la red y la demanda son las del proyecto de transmisión.
  const conMotorPf = motor === 'digsilent';
  const ocupado = Boolean(active.planeamiento);
  // 107:RF-55: los años de la programación (5.9.4) del periodo, y los que «resulten necesarios», añadidos aparte.
  const programacion = proc?.anios.programacion ?? [];
  const extra = aniosTexto.trim() ? leerAnios(aniosTexto) : [];
  const anios = extra === null ? null
    : [...new Set([...programacion.filter((a) => !quitados.includes(a)), ...extra])].sort((a, b) => a - b);
  const pasoDe = (id: string) => proc?.pasos.find((p) => p.id === id);
  const hayDemanda = Boolean(f100 || proyeccion) || pasoDe('demanda')?.estado === 'hecho'
    || pasoDe('demanda')?.estado === 'listo';
  const hayRed = Boolean(libro) || pasoDe('red')?.estado === 'hecho';
  const listo = Boolean(area && anios?.length && (conMotorPf || (hayRed && hayDemanda)));
  const pf = conMotorPf && proyectoPf.trim() ? { proyecto_pf: proyectoPf.trim() } : {};
  const listoExpediente = Boolean(area && anios?.length && hayRed && hayDemanda && periodo)
    && (!alternativas || Boolean(elegida.trim()));

  /** El id de la fuente de cada entrada; lo subido se registra antes en la empresa y lo usan todos los módulos. */
  const idDe = async (e: Entrada, clase: string) => (e instanceof File ? (await fuentes.subir(ws.id, clase, e)).id : e?.id ?? null);
  // 107:RF-56: sin proyección elegida, el servidor toma la demanda del F-100 (el elegido o el vigente).
  const demanda = async () => ({
    fuente_f100: await idDe(f100, 'pit'), fuente_proyeccion: await idDe(proyeccion, 'proyeccion'),
  });
  const diagnosticar = () => startJob(async () => pit.diagnostico({
    workspace_id: ws.id, area, anios: anios!, periodo: periodo || null, motor, ...pf,
    fuente_red_area: await idDe(libro, 'red_area'), ...(await demanda()),
  }));
  const armar = () => startJob(async () => {
    const alt = await idDe(alternativas, 'alternativas');
    return pit.expediente({
      workspace_id: ws.id, area, periodo, anios: anios!, motor, ...pf,
      fuente_red_area: await idDe(libro, 'red_area'), ...(await demanda()),
      fuente_alternativas: alt, alternativa_elegida: alt ? elegida.trim() : null,
      por_anios: porAnios,
      fuente_red_partida: await idDe(partida, 'red_partida'), fuente_f200: partida ? await idDe(f200, 'f200') : null,
    });
  });
  const otraEmpresa = Boolean(red?.empresa && empresa && red.empresa.trim().toLowerCase() !== empresa.trim().toLowerCase());

  const { result: diag, fallo: falloDiag } = terminado(ultimo<ResultadoDiagnostico>(jobs, ws.id, 'pit_diagnostico'));
  const { result: exp, fallo: falloExp } = terminado(ultimo<ResultadoExpediente>(jobs, ws.id, 'pit_expediente'));
  const registrar = () => obs && exp?.carpeta_relativa && run(async () => {
    const datos = JSON.parse(await obs.text()) as { observaciones: Record<string, unknown>[];
      referencias: Record<string, Record<string, unknown>> };
    return pit.observaciones({ workspace_id: ws.id, expediente: exp.carpeta_relativa!, ...datos });
  });

  return (
    <div className="estudio-pit">
      <AvisosTrabajo paso="pit" />
      <MotivoSinAreas datos={datosAreas} />
      <div className="form-grid">
        <label className="field">
          <span>Área de demanda</span>
          <select value={area} disabled={ocupado} onChange={(e) => setArea(e.target.value)}>
            {areas.map((a) => (
              <option key={a.codigo} value={a.codigo}>
                {a.nombre ?? a.codigo}{a.origen && a.origen !== 'perfil' ? ` (${a.origen})` : ''}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Periodo del plan</span>
          <select value={periodo} disabled={ocupado} onChange={(e) => { setPeriodo(e.target.value); setQuitados([]); }}>
            {(proc?.periodos ?? []).map((p) => (
              <option key={p.codigo} value={p.codigo}>{p.codigo} ({p.estado})</option>
            ))}
          </select>
        </label>
        <fieldset className="field">
          <legend>Años</legend>
          {programacion.map((a) => (
            <label key={a} className="chip">
              <input type="checkbox" checked={!quitados.includes(a)} disabled={ocupado}
                onChange={(e) => setQuitados((q) => (e.target.checked ? q.filter((x) => x !== a) : [...q, a]))} />
              {a}
            </label>
          ))}
          <input value={aniosTexto} placeholder="Otros años necesarios (5.9.4)" aria-label="Otros años necesarios"
            disabled={ocupado}
            aria-invalid={extra === null} onChange={(e) => setAniosTexto(e.target.value)} />
        </fieldset>
        <label className="field">
          <span>Motor</span>
          <select value={motor} disabled={ocupado} onChange={(e) => setMotor(e.target.value)}>
            {(caps?.motores ?? ['abierto']).map((m) => (
              <option key={m} value={m} disabled={m === 'digsilent' && !caps?.licencia}>{NOMBRE_MOTOR[m] ?? m}</option>
            ))}
          </select>
        </label>
        {conMotorPf && (
          <label className="field">
            <span>Proyecto de DIgSILENT</span>
            <input value={proyectoPf} placeholder="El del perfil de la empresa" disabled={ocupado}
              onChange={(e) => setProyectoPf(e.target.value)} />
          </label>
        )}
        <ElegirFuente clase="red_area" etiqueta="Libro de la red" accept={LIBROS_RED} disabled={ocupado} onElegir={setLibro} />
        <button className="btn" disabled={ocupado || !area || !conMotorPf}
          title={conMotorPf ? 'Exporta la red del proyecto en una copia que se borra y la guarda como libro de la red'
            : 'Elija el motor DIgSILENT: la red sale de su proyecto de transmisión'}
          onClick={() => startJob(() => pit.redDePf({ workspace_id: ws.id, area, ...pf }))}>
          Tomar la red de DIgSILENT
        </button>
        <ElegirFuente clase="pit" etiqueta="Libro de demanda F-100" accept={LIBROS_RED} disabled={ocupado}
          onElegir={setF100} />
        <details className="field">
          <summary>Sin F-100: proyección en JSON</summary>
          <ElegirFuente clase="proyeccion" etiqueta="Proyección de la demanda" accept=".json" disabled={ocupado}
            onElegir={setProyeccion} />
        </details>
        <ElegirFuente clase="alternativas" etiqueta="Alternativas (opcional)" accept=".json" disabled={ocupado}
          onElegir={setAlternativas} />
        <ElegirFuente clase="red_partida" etiqueta="Obras ya aprobadas (opcional)" accept=".json" disabled={ocupado}
          onElegir={setPartida} />
        {partida && (
          <ElegirFuente clase="f200" etiqueta="Libro F-200" accept={LIBROS_RED} disabled={ocupado} onElegir={setF200} />
        )}
        <label className="chip">
          <input type="checkbox" checked={porAnios} disabled={ocupado} onChange={(e) => setPorAnios(e.target.checked)} />
          Estudio año a año
        </label>
        {alternativas && (
          <label className="field">
            <span>Alternativa elegida</span>
            <input value={elegida} disabled={ocupado} onChange={(e) => setElegida(e.target.value)} />
          </label>
        )}
      </div>
      {red && (
        <p className={otraEmpresa ? 'alert alert-warn' : 'muted small'}>
          Red del espacio: {red.fuente}{red.empresa ? ` · ${red.empresa}` : ''}
          {otraEmpresa ? ` — no es la empresa del perfil (${empresa}).` : ''}
        </p>)}
      <PasosDeLaNorma proc={proc} />
      <DatosF100 />
      <PfdPit area={area} />
      <div className="row">
        <button className="btn" onClick={diagnosticar} disabled={ocupado || !listo}>Diagnosticar</button>
        <button className="btn btn-primary" onClick={armar} disabled={ocupado || !listoExpediente}>Armar el expediente</button>
        {ocupado && <small className="muted">Hay otro trabajo del motor en curso.</small>}
      </div>
      {caps && (
        <details>
          <summary>Qué calcula cada motor</summary>
          <table className="small" aria-label="Alcance de cada motor">
            <thead><tr><th>Motor</th><th>Estudio</th><th>Alcance</th></tr></thead>
            <tbody>{caps.matriz.map((c) => (
              <tr key={`${c.motor}-${c.estudio}`}><td>{c.motor}</td><td>{c.estudio}</td><td>{c.alcance}</td></tr>
            ))}</tbody>
          </table>
        </details>
      )}
      {falloDiag && !diag && (
        <section className="resultado-pit" aria-label="Diagnóstico del PIT">
          <p className="alert alert-error"><strong>Diagnóstico {falloDiag}</strong></p>
        </section>
      )}
      {diag && (
        <section className="resultado-pit" aria-label="Diagnóstico del PIT">
          {falloDiag && <p className="alert alert-warn">Diagnóstico {falloDiag}</p>}
          <p><strong>Diagnóstico {diag.completo ? 'completo' : 'incompleto'}</strong>
            {diag.motor ? ` · ${NOMBRE_MOTOR[diag.motor] ?? diag.motor}` : ''}
            {diag.avisos?.length ? ` · ${diag.avisos.length} avisos` : ''}</p>
          {diag.motivo && <p className="alert alert-warn">{diag.motivo}</p>}
          {diag.salida_relativa && (
            <GuardarSalida url={api.fileUrl(ws.id, diag.salida_relativa, true)} nombre={nombre(diag.salida_relativa)}
              rel={diag.salida_relativa} />
          )}
        </section>
      )}
      {falloExp && !exp && (
        <section className="resultado-pit" aria-label="Expediente del PIT">
          <p className="alert alert-error"><strong>Expediente {falloExp}</strong></p>
        </section>
      )}
      {exp && (
        <section className="resultado-pit" aria-label="Expediente del PIT">
          {falloExp && <p className="alert alert-warn">Expediente {falloExp}</p>}
          <p><strong>{exp.tipo}</strong> · {exp.estado}</p>
          {exp.motivo && <p className="alert alert-warn">{exp.motivo}</p>}
          {exp.estudio_digsilent?.salida_relativa && (
            <GuardarSalida url={api.fileUrl(ws.id, exp.estudio_digsilent.salida_relativa, true)}
              nombre={nombre(exp.estudio_digsilent.salida_relativa)} rel={exp.estudio_digsilent.salida_relativa} />
          )}
          {Object.entries(exp.salidas_relativas ?? {}).map(([k, rel]) => (
            <GuardarSalida key={k} url={api.fileUrl(ws.id, rel, true)} nombre={nombre(rel)} rel={rel} />
          ))}
          {exp.libro_f000?.motivo && <p className="muted">F-000: {exp.libro_f000.motivo}</p>}
          {(exp.pendientes?.length ?? 0) > 0 && (
            <details>
              <summary>Pendientes ({exp.pendientes!.length})</summary>
              <ul>{exp.pendientes!.map((p, i) => <li key={i}>{p.causa}</li>)}</ul>
            </details>
          )}
          {exp.carpeta_relativa && (
            <div className="row">
              <FileDrop entrada="pit-observaciones" compact accept=".json"
                onFiles={(f) => setObs(f[0] ?? null)}>{obs ? obs.name : 'Observaciones (JSON)'}</FileDrop>
              <button className="btn" onClick={registrar} disabled={!obs}>Registrar observaciones</button>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
