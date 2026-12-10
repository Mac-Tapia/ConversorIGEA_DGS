/**
 * 117:RF-7, RF-12, RF-22, RF-23 (T13): en un equipo sin DIgSILENT, la calibración a la máxima de cabecera y los
 * estudios con el motor abierto, sobre la red de los alimentadores convertidos. Con DIgSILENT no se ve: se calibra y se
 * estudia en él (2.4 y 4.2), y el motor abierto corre a la vez dentro de sus estudios.
 */
import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { CalibracionAbierta, EstudioAbiertoGuardado, Job } from '../../api/types';
import { useApp } from '../../shared/context';
import { cuenta, fmtNum } from '../../shared/formato';
import { estudiosOfrecidos, filasDeCalibracion, motorDelEstudio } from './motorAbiertoLogica';

/** Vuelve a leer cuando termina un trabajo de esos tipos. */
function useAlTerminar(tipos: string[]): number {
  const { jobs } = useApp();
  const firma = Object.values(jobs).filter((j) => tipos.includes(j.kind) && j.status === 'done').map((j) => j.id).join('|');
  const [version, setVersion] = useState(0);
  useEffect(() => { setVersion((v) => v + 1); }, [firma]);
  return version;
}

/** 117:RF-12: 2.4 sin DIgSILENT: calibrar con el motor abierto los alimentadores marcados con la máxima de 2.2. */
export function CalibracionAbiertaPanel({ feeders, maxima }: { feeders: string[]; maxima: Job | undefined }) {
  const { ws, startJob, active } = useApp();
  const [calibraciones, setCalibraciones] = useState<CalibracionAbierta[]>([]);
  const version = useAlTerminar(['calibracion_abierta']);
  useEffect(() => {
    let vivo = true;
    api.calibracionesAbiertas(ws.id).then((r) => { if (vivo) setCalibraciones(r.calibraciones); })
      .catch(() => { if (vivo) setCalibraciones([]); });
    return () => { vivo = false; };
  }, [ws.id, version]);
  const ocupado = Boolean(active.abierto);
  const ultima = calibraciones[0];
  const porQue = !maxima ? 'Busque antes la máxima de cabecera (2.2).' : !feeders.length ? 'Marque los alimentadores.' : '';
  return (
    <div>
      <p className="small">Sin DIgSILENT, cada alimentador marcado se escala a su máxima de cabecera con el motor abierto,
        todos en el mismo flujo, sobre la red de su conversión.</p>
      <div className="row">
        <button className="btn" disabled={Boolean(porQue) || ocupado}
          onClick={() => maxima && void startJob(() => api.calibrarAbierto(ws.id, maxima.id, feeders))}>
          Calibrar con el motor abierto</button>
        {porQue && <small className="muted">{porQue}</small>}
      </div>
      {ultima && <TablaCalibracion cal={ultima} />}
    </div>
  );
}

function TablaCalibracion({ cal }: { cal: CalibracionAbierta }) {
  const filas = filasDeCalibracion(cal);
  return (
    <>
      <p className="small"><strong>Calibración {cal.token}</strong> con {cal.motor}{cal.version ? ` ${cal.version}` : ''}:
        {' '}{cal.cuadrados.length} de {cuenta(cal.alimentadores.length, 'alimentador', 'alimentadores')} cuadrados
        (tolerancia {fmtNum(cal.tolerancia * 100, 1)} %).</p>
      <div className="table-wrap table-short" role="region" aria-label="Calibración con el motor abierto" tabIndex={0}>
        <table className="table">
          <thead><tr><th>Alimentador</th><th className="num">Máxima (kW)</th><th className="num">Cabecera (kW)</th>
            <th className="num">Desvío (%)</th><th>Estado</th></tr></thead>
          <tbody>{filas.map((f) => (
            <tr key={f.alimentador}>
              <td>{f.alimentador}</td>
              <td className="num">{f.objetivoKw == null ? '—' : fmtNum(f.objetivoKw, 1)}</td>
              <td className="num">{f.cabeceraKw == null ? '—' : fmtNum(f.cabeceraKw, 1)}</td>
              <td className="num">{f.desvioPct == null ? '—' : fmtNum(f.desvioPct, 2)}</td>
              <td><span className={`badge ${f.cuadrado ? 'ok' : 'warn'}`}>{f.cuadrado ? 'cuadrado' : f.estado}</span>
                {f.motivo && <small className="muted"> {f.motivo}</small>}</td>
            </tr>
          ))}</tbody>
        </table>
      </div>
      {(cal.avisos ?? []).length > 0 && <details><summary className="small">{cuenta((cal.avisos ?? []).length, 'aviso', 'avisos')}</summary>
        <ul className="small">{(cal.avisos ?? []).map((a) => <li key={a}>{a}</li>)}</ul></details>}
    </>
  );
}

/** 117:RF-7, RF-22, RF-23: los estudios del motor abierto sobre la última calibración abierta, con su motor y su estado. */
export function EstudiosAbiertosPanel() {
  const { ws, startJob, active } = useApp();
  const [oferta, setOferta] = useState<{ ofrecidos: string[]; no: { estudio: string; motivo: string }[] } | null>(null);
  const [calibraciones, setCalibraciones] = useState<CalibracionAbierta[]>([]);
  const [estudios, setEstudios] = useState<EstudioAbiertoGuardado[]>([]);
  const [elegidos, setElegidos] = useState<string[]>([]);
  const [caso, setCaso] = useState('Sin proyecto');
  const version = useAlTerminar(['calibracion_abierta', 'estudio_abierto']);
  useEffect(() => {
    let vivo = true;
    api.motorAbierto().then((r) => { if (vivo) setOferta(estudiosOfrecidos(r.estudios)); }).catch(() => undefined);
    return () => { vivo = false; };
  }, []);
  useEffect(() => {
    let vivo = true;
    api.calibracionesAbiertas(ws.id).then((r) => { if (vivo) setCalibraciones(r.calibraciones); }).catch(() => undefined);
    api.estudiosAbiertos(ws.id).then((r) => { if (vivo) setEstudios(r.estudios); }).catch(() => undefined);
    return () => { vivo = false; };
  }, [ws.id, version]);
  const cal = calibraciones[0];
  const alternar = (e: string) => setElegidos((x) => (x.includes(e) ? x.filter((y) => y !== e) : [...x, e]));
  return (
    <div>
      {!cal ? <p className="muted">Calibre antes con el motor abierto (2.4).</p> : <>
        <p className="small">Sobre la calibración {cal.token} ({cuenta(cal.alimentadores.length, 'alimentador', 'alimentadores')}).</p>
        <div className="row">
          <label className="field"><span>Caso</span>
            <select value={caso} onChange={(e) => setCaso(e.target.value)}>
              {(cal.casos ?? []).map((c) => <option key={c} value={c}>{c}</option>)}
            </select></label>
        </div>
        <div className="chips" role="group" aria-label="Estudios del motor abierto">
          {(oferta?.ofrecidos ?? []).map((e) => (
            <button key={e} type="button" className={`chip ${elegidos.includes(e) ? 'on' : ''}`}
              aria-pressed={elegidos.includes(e)} onClick={() => alternar(e)}>{e}</button>
          ))}
        </div>
        <div className="row">
          <button className="btn" disabled={!elegidos.length || Boolean(active.abierto)}
            onClick={() => void startJob(() => api.estudiarAbierto(ws.id, cal.proyecto, caso, elegidos))}>
            Estudiar con el motor abierto</button>
        </div>
      </>}
      {oferta && oferta.no.length > 0 && <details><summary className="small">
        {cuenta(oferta.no.length, 'estudio no disponible', 'estudios no disponibles')} con el motor abierto</summary>
        <ul className="small">{oferta.no.map((n) => <li key={n.estudio}><code>{n.estudio}</code>: {n.motivo}</li>)}</ul>
      </details>}
      {estudios.length > 0 && (
        <div className="table-wrap table-short" role="region" aria-label="Estudios del motor abierto" tabIndex={0}>
          <table className="table">
            <thead><tr><th>Estudio</th><th>Caso</th><th>Motor</th><th>Estado</th></tr></thead>
            <tbody>{estudios.map((e) => {
              const estado = e.entregado ? String(e.motores?.[e.entregado]?.estado ?? '') : 'sin calcular';
              return (
                <tr key={e.id ?? e.estudio}>
                  <td>{e.estudio}</td><td>{e.caso ?? ''}</td><td>{motorDelEstudio(e)}</td>
                  <td><span className={`badge ${estado === 'hecho' ? 'ok' : 'warn'}`}>{estado}</span></td>
                </tr>
              );
            })}</tbody>
          </table>
        </div>
      )}
    </div>
  );
}
