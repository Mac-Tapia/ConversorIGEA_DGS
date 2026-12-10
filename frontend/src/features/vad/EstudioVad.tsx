import { useCallback, useEffect, useState } from 'react';
import { api } from '../../api/client';
import {
  vad, type DestinoVad, type DetalleVad, type EstudioVadFila, type ObservacionVadDetalle, type OpcionesVad,
} from '../../api/vad';
import { AvisosTrabajo } from '../../shared/AvisosTrabajo';
import { useApp } from '../../shared/context';
import { ElegirFuente } from '../../shared/ElegirFuente';
import { GuardarSalida } from '../../shared/ui';

const TIPOS = ['vad_empresa_modelo', 'vad_informe_definitivo'];
const nombre = (rel: string) => rel.split('/').pop() ?? rel;
const destinoTexto = (d: DestinoVad) => `${d.tipo} ${d.id}`;
const ESTADO_ETAPA: Record<string, string> = { sin_empezar: 'sin empezar', incompleta: 'incompleta', completa: 'completa' };

/** La respuesta de una observación pendiente: texto, sustento y qué cambió en cada destino que afecta. */
function Responder({ o, onResponder }: { o: ObservacionVadDetalle; onResponder: (r: { respuesta: string; sustento: string;
  cambios: Record<string, string> }) => void }) {
  const [respuesta, setRespuesta] = useState('');
  const [sustento, setSustento] = useState('');
  const [cambios, setCambios] = useState<Record<string, string>>({});
  const completa = respuesta.trim() && sustento.trim() && o.afecta.every((d) => cambios[destinoTexto(d)]?.trim());
  return (
    <div className="form-grid">
      <label className="field"><span>Respuesta</span>
        <textarea value={respuesta} onChange={(e) => setRespuesta(e.target.value)} /></label>
      <label className="field"><span>Sustento</span>
        <input value={sustento} onChange={(e) => setSustento(e.target.value)} /></label>
      {o.afecta.map((d) => (
        <label key={destinoTexto(d)} className="field"><span>Qué cambió en {destinoTexto(d)}</span>
          <input value={cambios[destinoTexto(d)] ?? ''} placeholder="o «no cambia: …»"
            onChange={(e) => setCambios({ ...cambios, [destinoTexto(d)]: e.target.value })} /></label>
      ))}
      <button className="btn" disabled={!completa} onClick={() => onResponder({ respuesta, sustento, cambios })}>
        Responder
      </button>
    </div>
  );
}

/**
 * Pestaña «Estudio VAD» (108 T29): el estudio de costos con la empresa modelo eficiente. Crear el estudio, subir el caso y
 * armar la empresa modelo, registrar y responder las observaciones del regulador, y armar el Informe Definitivo.
 *
 * 108 T42: el TdR y el grupo se eligen de la biblioteca normativa y el periodo sale de la regla del grupo (RF-35, RF-37);
 * la empresa modelo se arma también con las fuentes vinculadas del espacio (RF-40), y las etapas del numeral 4.1 del TdR
 * se enseñan con su estado y lo que les falta (RF-43). Los primeros estados van en este orden: la prueba del panel los
 * sustituye por posición (estudios, elegido, detalle y, cuarto, las opciones).
 */
export function EstudioVad() {
  const { ws, jobs, active, startJob, run } = useApp();
  const [estudios, setEstudios] = useState<EstudioVadFila[]>([]);
  const [elegido, setElegido] = useState('');
  const [detalle, setDetalle] = useState<DetalleVad | null>(null);
  const [opciones, setOpciones] = useState<OpcionesVad | null>(null);
  const [grupo, setGrupo] = useState('1');
  const [tdr, setTdr] = useState('');
  // 109:RF-25: el caso de la empresa (clase «vad_caso»): el vigente, otro de la lista o uno subido.
  const [caso, setCaso] = useState<File | { id: string } | null>(null);
  const [obs, setObs] = useState({ numero: '', fecha: '', texto: '', destino: '' });

  const leer = useCallback(() => {
    void run(() => vad.estudios(ws.id)).then((r) => {
      if (!r) return;
      setEstudios(r.estudios);
      setElegido((e) => e || r.estudios[0]?.id || '');
    });
  }, [run, ws.id]);
  const leerDetalle = useCallback(() => {
    if (elegido) void run(() => vad.detalle(ws.id, elegido)).then((d) => { if (d) setDetalle(d); });
  }, [run, ws.id, elegido]);
  const terminado = Object.values(jobs)
    .filter((j) => TIPOS.includes(j.kind) && j.workspace_id === ws.id && !['queued', 'running'].includes(j.status))
    .map((j) => j.id).pop();
  useEffect(leer, [leer, terminado]);
  useEffect(leerDetalle, [leerDetalle, terminado]);
  useEffect(() => { void run(() => vad.opciones(ws.id)).then((o) => { if (o) setOpciones(o); }); }, [run, ws.id]);

  const ocupado = Boolean(active.planeamiento);
  // El TdR elegido, o el primero de la biblioteca; el grupo, uno de los que registra; el periodo, el de su regla.
  const tdrElegido = opciones?.tdr.find((t) => t.acto === tdr) ?? opciones?.tdr[0];
  const grupoElegido = tdrElegido?.grupos.find((g) => String(g.grupo) === grupo) ?? tdrElegido?.grupos[0];
  const crear = () => run(async () => {
    if (!tdrElegido || !grupoElegido) return;
    const e = await vad.crear(ws.id, { grupo: grupoElegido.grupo, version_tdr: tdrElegido.acto });
    setElegido(e.id);
    leer();
  });
  const registrar = () => {
    const [tipo, ...resto] = obs.destino.split(' ');
    void run(async () => {
      await vad.observar(ws.id, elegido, { numero: obs.numero.trim(), fecha: obs.fecha, texto: obs.texto.trim(),
        afecta: [{ tipo, id: resto.join(' ') }] });
      setObs({ numero: '', fecha: '', texto: '', destino: '' });
      leerDetalle();
    });
  };
  const d = detalle && detalle.estudio.id === elegido ? detalle : null;
  const inf = d?.informe_definitivo;

  return (
    <div className="estudio-vad">
      <AvisosTrabajo paso="vad" />
      <div className="form-grid">
        {estudios.length > 0 && <label className="field"><span>Estudio</span>
          <select value={elegido} onChange={(e) => setElegido(e.target.value)}>
            {estudios.map((e) => <option key={e.id} value={e.id}>{`G${e.grupo} ${e.periodo} · ${e.estado}`}</option>)}
          </select></label>}
        <label className="field"><span>Términos de referencia</span>
          <select value={tdrElegido?.acto ?? ''} onChange={(e) => setTdr(e.target.value)}>
            {!opciones?.tdr.length && <option value="">—</option>}
            {opciones?.tdr.map((t) => <option key={t.acto} value={t.acto}>{`${t.acto} · ${t.version} · ${t.estado}`}</option>)}
          </select></label>
        <label className="field"><span>Grupo</span>
          <select value={grupoElegido ? String(grupoElegido.grupo) : ''} onChange={(e) => setGrupo(e.target.value)}>
            {!grupoElegido && <option value="">—</option>}
            {tdrElegido?.grupos.map((g) => <option key={g.grupo} value={String(g.grupo)}>{`Grupo ${g.grupo} · ${g.periodo}`}</option>)}
          </select></label>
      </div>
      {grupoElegido && <p className="muted small">{`Periodo del grupo: ${grupoElegido.periodo} (${grupoElegido.cita})`}</p>}
      <div className="row">
        <button className="btn" onClick={crear} disabled={!tdrElegido || !grupoElegido}>
          Crear estudio</button>
        {(!tdrElegido || !grupoElegido) &&
          <span className="muted">Para crearlo: elija el TdR y el grupo de la biblioteca normativa.</span>}
      </div>

      {d && (
        <>
          <section aria-label="Empresa modelo">
            <div className="row">
              <button className="btn btn-primary" disabled={ocupado}
                onClick={() => startJob(() => vad.armarDesdeEspacio(ws.id, elegido))}>Armar desde el espacio</button>
              <small className="muted">Con los sistemas de la red convertida y las fuentes vinculadas.</small>
            </div>
            <ElegirFuente clase="vad_caso" etiqueta="Caso (zip con sistemas.json y sus tablas)" accept=".zip"
              disabled={ocupado} onElegir={setCaso} />
            <div className="row">
              <button className="btn btn-primary" disabled={ocupado || !caso}
                onClick={() => startJob(() => vad.armar(ws.id, elegido, caso))}>Armar la empresa modelo</button>
              {ocupado && <small className="muted">Hay otro trabajo del motor en curso.</small>}
            </div>
            {d.armado && (
              <ul className="small">
                {Object.entries(d.armado.sistemas).map(([s, r]) => (
                  <li key={s}><strong>{s}</strong> · {r.estado}
                    {r.error ? ` · ${r.error}` : ''}
                    {Object.values(r.pasos ?? {}).some((p) => p.huecos?.length)
                      ? ` · ${Object.values(r.pasos ?? {}).reduce((n, p) => n + (p.huecos?.length ?? 0), 0)} huecos` : ''}</li>
                ))}
              </ul>
            )}
          </section>

          {d.procedimiento && (
            <section aria-label="Procedimiento del TdR">
              <h3>Procedimiento del TdR</h3>
              {d.procedimiento.hueco && <p className="muted">{d.procedimiento.hueco}</p>}
              {d.plazos && (d.plazos.hueco
                ? <p className="muted">{d.plazos.hueco}</p>
                : (
                  <p className="small" title={`${d.plazos.cita ?? ''} · ${d.plazos.nota ?? ''}`}>
                    {`Informe: ${d.plazos.informe ?? d.plazos.informe_motivo} · Definitivo: `
                      + `${d.plazos.definitivo ?? d.plazos.definitivo_motivo}`}
                  </p>
                ))}
              <ul className="small">
                {d.procedimiento.etapas.map((e) => (
                  <li key={e.numero} title={e.cita}>
                    <strong>{`Etapa ${e.numero} · ${e.nombre} (numeral ${e.numeral})`}</strong> · {ESTADO_ETAPA[e.estado] ?? e.estado}
                    {e.falta.length > 0 && <ul>{e.falta.map((f) => <li key={f}>{f}</li>)}</ul>}
                  </li>
                ))}
              </ul>
              {d.fuentes && (
                <details>
                  <summary>{`Formatos del Anexo 2 (${d.fuentes.formatos.filter((f) => f.estado !== 'fuente_en_el_espacio').length} sin fuente)`}</summary>
                  <ul className="small">
                    {d.fuentes.formatos.filter((f) => f.estado !== 'fuente_en_el_espacio')
                      .map((f) => <li key={f.id}>{`${f.id} · ${f.motivo}`}</li>)}
                  </ul>
                </details>
              )}
            </section>
          )}

          {d.linea && (
            <section aria-label="Línea del VAD">
              <h3>Línea del VAD</h3>
              <ul className="small">
                {Object.entries(d.linea.pasos).map(([p, r]) => (
                  <li key={p}><strong>{p}</strong> · {r.estado}{r.motivo || r.error ? ` · ${r.motivo || r.error}` : ''}</li>
                ))}
              </ul>
            </section>
          )}

          <section aria-label="Observaciones del regulador">
            <h3>Observaciones ({d.pendientes.length} pendientes)</h3>
            {d.aviso_destinos && <p className="muted">{d.aviso_destinos}</p>}
            <div className="form-grid">
              <label className="field"><span>Número</span>
                <input value={obs.numero} onChange={(e) => setObs({ ...obs, numero: e.target.value })} /></label>
              <label className="field"><span>Fecha</span>
                <input type="date" value={obs.fecha} onChange={(e) => setObs({ ...obs, fecha: e.target.value })} /></label>
              <label className="field"><span>Afecta a</span>
                <select value={obs.destino} onChange={(e) => setObs({ ...obs, destino: e.target.value })}>
                  <option value="">—</option>
                  {d.destinos.map((x) => <option key={destinoTexto(x)} value={destinoTexto(x)}>{destinoTexto(x)}</option>)}
                </select></label>
              <label className="field"><span>Texto</span>
                <textarea value={obs.texto} onChange={(e) => setObs({ ...obs, texto: e.target.value })} /></label>
            </div>
            <button className="btn" onClick={registrar}
              disabled={!obs.numero.trim() || !obs.fecha || !obs.texto.trim() || !obs.destino}>Registrar observación</button>
            {d.observaciones.map((o) => (
              <details key={o.numero}>
                <summary>{o.numero} · {o.estado} · {o.afecta.map(destinoTexto).join(', ')}</summary>
                <p>{o.texto}</p>
                {o.estado === 'pendiente'
                  ? <Responder o={o} onResponder={(r) => void run(async () => {
                    await vad.responder(ws.id, elegido, o.numero, r);
                    leerDetalle();
                  })} />
                  : <p className="muted">{o.respuesta} ({o.sustento})</p>}
              </details>
            ))}
          </section>

          <section aria-label="Informe Definitivo">
            <div className="row">
              <button className="btn btn-primary" disabled={ocupado || d.pendientes.length > 0}
                onClick={() => startJob(() => vad.informeDefinitivo(ws.id, elegido))}>Armar el Informe Definitivo</button>
              {d.pendientes.length > 0 && <small className="muted">Antes, responda las observaciones.</small>}
            </div>
            {inf && (
              <ul className="small">
                {inf.documentos.map((doc) => (
                  <li key={doc.documento}>
                    {doc.ruta_relativa
                      ? <>{doc.documento}{' '}
                        <GuardarSalida url={api.fileUrl(ws.id, doc.ruta_relativa, true)} nombre={nombre(doc.ruta_relativa)}
                          rel={doc.ruta_relativa} /></>
                      : <span>{doc.documento}: <span className="muted">{doc.motivo}</span></span>}
                  </li>
                ))}
              </ul>
            )}
            {inf && inf.huecos.length > 0 && (
              <details><summary>Huecos ({inf.huecos.length})</summary>
                <ul>{inf.huecos.map((h) => <li key={h}>{h}</li>)}</ul></details>
            )}
          </section>

          {d.salidas.length > 0 && (
            <details>
              <summary>Salidas ({d.salidas.length})</summary>
              {d.salidas.map((s) => <GuardarSalida key={s} url={api.fileUrl(ws.id, s, true)} nombre={nombre(s)} rel={s} />)}
            </details>
          )}
        </>
      )}
      {!estudios.length && <p className="muted">Aún no hay un estudio del VAD en este espacio.</p>}
    </div>
  );
}
