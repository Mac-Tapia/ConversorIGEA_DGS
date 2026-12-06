import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import { LIBROS_RED, leerAnios, pit, type AreaPit, type CapacidadesPit } from '../../api/pit';
import type { Job } from '../../api/types';
import { AvisosTrabajo } from '../../shared/AvisosTrabajo';
import { useApp } from '../../shared/context';
import { ElegirFuente } from '../../shared/ElegirFuente';
import { fuentes, type Fuente, type RedDelEspacio } from '../../api/fuentes';
import { FileDrop, GuardarSalida } from '../../shared/ui';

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

/**
 * Pestaña «Estudio PIT» (107 T13): el diagnóstico de la red del área y el expediente del Plan de Inversiones en
 * Transmisión, como trabajos del carril engine, y el registro de las observaciones de Osinergmin.
 */
export function EstudioPit() {
  const { ws, jobs, active, startJob, run } = useApp();
  const [areas, setAreas] = useState<AreaPit[]>([]);
  const [caps, setCaps] = useState<CapacidadesPit | null>(null);
  const [area, setArea] = useState('');
  const [periodo, setPeriodo] = useState('');
  const [aniosTexto, setAniosTexto] = useState('');
  const [motor, setMotor] = useState('abierto');
  const [proyectoPf, setProyectoPf] = useState('');
  const [libro, setLibro] = useState<Entrada>(null);
  const [proyeccion, setProyeccion] = useState<Entrada>(null);
  const [alternativas, setAlternativas] = useState<Entrada>(null);
  const [empresa, setEmpresa] = useState('');
  const [red, setRed] = useState<RedDelEspacio | null>(null);
  const [elegida, setElegida] = useState('');
  const [obs, setObs] = useState<File | null>(null);

  useEffect(() => {
    void run(() => pit.areas()).then((r) => {
      if (!r) return;
      setAreas(r.areas);
      setEmpresa(r.empresa ?? '');
      setArea((a) => a || r.areas[0]?.codigo || '');
    });
    // 107:RF-19: la red convertida del espacio, si la hay; sin carga, no hay nada que decir.
    fuentes.red(ws.id).then((r) => setRed(r.disponible === false ? null : r)).catch(() => setRed(null));
    void run(() => pit.capacidades()).then((r) => { if (r) setCaps(r); });
  }, [run, ws.id]);

  // 107:RF-23: con DIgSILENT el trabajo va a su carril, y la red y la demanda son las del proyecto de transmisión.
  const conMotorPf = motor === 'digsilent';
  const ocupado = Boolean(active.planeamiento);
  const anios = leerAnios(aniosTexto);
  const listo = Boolean(area && anios && (conMotorPf || (libro && proyeccion)));
  const pf = conMotorPf && proyectoPf.trim() ? { proyecto_pf: proyectoPf.trim() } : {};
  const listoExpediente = Boolean(area && anios && libro && proyeccion) && Boolean(periodo.trim())
    && (!alternativas || Boolean(elegida.trim()));

  /** El id de la fuente de cada entrada; lo subido se registra antes en la empresa y lo usan todos los módulos. */
  const idDe = async (e: Entrada, clase: string) => (e instanceof File ? (await fuentes.subir(ws.id, clase, e)).id : e?.id ?? null);
  const diagnosticar = () => startJob(async () => pit.diagnostico({
    workspace_id: ws.id, area, anios: anios!, motor, ...pf,
    fuente_red_area: await idDe(libro, 'red_area'), fuente_proyeccion: await idDe(proyeccion, 'proyeccion'),
  }));
  const armar = () => startJob(async () => {
    const alt = await idDe(alternativas, 'alternativas');
    return pit.expediente({
      workspace_id: ws.id, area, periodo: periodo.trim(), anios: anios!, motor, ...pf,
      fuente_red_area: await idDe(libro, 'red_area'), fuente_proyeccion: await idDe(proyeccion, 'proyeccion'),
      fuente_alternativas: alt, alternativa_elegida: alt ? elegida.trim() : null,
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
      <div className="form-grid">
        <label className="field">
          <span>Área de demanda</span>
          <select value={area} disabled={ocupado} onChange={(e) => setArea(e.target.value)}>
            {areas.map((a) => <option key={a.codigo} value={a.codigo}>{a.codigo}</option>)}
          </select>
        </label>
        <label className="field">
          <span>Años</span>
          <input value={aniosTexto} placeholder="2027-2031" disabled={ocupado} aria-invalid={Boolean(aniosTexto) && !anios}
            onChange={(e) => setAniosTexto(e.target.value)} />
        </label>
        <label className="field">
          <span>Periodo del plan</span>
          <input value={periodo} placeholder="2025-2029" disabled={ocupado} onChange={(e) => setPeriodo(e.target.value)} />
        </label>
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
        <ElegirFuente clase="proyeccion" etiqueta="Proyección de la demanda" accept=".json" disabled={ocupado}
          onElegir={setProyeccion} />
        <ElegirFuente clase="alternativas" etiqueta="Alternativas (opcional)" accept=".json" disabled={ocupado}
          onElegir={setAlternativas} />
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
