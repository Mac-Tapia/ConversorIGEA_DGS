/**
 * 086:RF-159 a RF-163: «Recalibrar por año», con la máxima pronosticada de cada año y las fijas pronosticadas por cliente.
 * Microcopia corta: el detalle va al Registro del trabajo.
 */
import { Fragment, useEffect, useState } from 'react';
import { api } from '../../api/client';
import { useApp } from '../../shared/context';
import { fmtNum } from '../../shared/formato';
import {
  alternar, apiPorAnio, CASOS, cuerpoPorAnio, ELECCION_TODOS, ESTUDIOS, faltaPorAnio, filaMaximas, resultadosPorAnio,
  resumenTasas, textoCaso, textoContingencia, textoModelo, textoOrigen, type Caso, type EleccionPorAnio, type Estudio,
  type ProyeccionPorAnio, type ResultadoAnioCaso,
} from './porAnio';
import { CampoTasa, useTasas } from './TasaManual';

export function RecalibrarPorAnio({ project }: { project: string }) {
  const { ws, jobs, active, startJob } = useApp();
  const [proy, setProy] = useState<ProyeccionPorAnio | null>(null);
  const [error, setError] = useState('');
  const [abierto, setAbierto] = useState('');
  const [eleccion, setEleccion] = useState<EleccionPorAnio>(ELECCION_TODOS);
  const [jobId, setJobId] = useState('');
  // 086:RF-159: el estudio de la proyección (030): corto plazo o PIDE, cada uno con su norma.
  const [estudio, setEstudio] = useState<Estudio>('corto_plazo');
  // 086:RF-164: con una tasa manual guardada, la proyección se relee con su origen «manual».
  const { tasas, guardar, version } = useTasas(project);
  const generados = Object.values(jobs).filter((j) => j.id === jobId && j.status === 'done').length;
  useEffect(() => { setEleccion(ELECCION_TODOS); setAbierto(''); setJobId(''); }, [ws.id, project]);
  useEffect(() => {
    let vivo = true;
    setProy(null); setError('');
    if (!project) return;
    apiPorAnio.proyeccion(ws.id, project, estudio).then((p) => { if (vivo) setProy(p); })
      .catch((e: Error) => { if (vivo) setError(e.message); });
    return () => { vivo = false; };
  }, [ws.id, project, estudio, generados, version]);
  if (!project) return null;

  const anios = proy ? [proy.anio_base, ...proy.anios.filter((a) => a !== proy.anio_base)] : [];
  const pronosticados = anios.slice(1);
  const alims = proy ? Object.keys(proy.alimentadores).sort() : [];
  const falta = faltaPorAnio(proy, eleccion);
  const trabajo = jobId ? jobs[jobId] : undefined;
  const corriendo = trabajo && (trabajo.status === 'running' || trabajo.status === 'queued');
  const resultados = trabajo?.status === 'done' ? resultadosPorAnio(trabajo.result) : [];
  const lanzar = async () => {
    const j = await startJob(() => apiPorAnio.recalibrar(cuerpoPorAnio(ws.id, project, eleccion, estudio)));
    if (j) setJobId(j.id);
  };
  const generar = async () => {
    const j = await startJob(() => apiPorAnio.generar(ws.id, project));
    if (j) setJobId(j.id);
  };
  const marcado = <T,>(sel: T[] | null, x: T) => sel === null || sel.includes(x);
  // 086:RF-166: cuántos van con el modelo y cuántos con tasa manual, de lo elegido.
  const elegidos = eleccion.alimentadores ?? alims;
  const clientes = [...new Set(elegidos.flatMap((f) => Object.keys(proy?.alimentadores[f]?.fijas ?? {})))];

  return (
    <div className="step-box" aria-label="Recalibrar por año">
      <h4>2.6 · Recalibrar por año</h4>
      <div className="row">
        <label className="field small"><span>Estudio</span>
          <select value={estudio} disabled={Boolean(corriendo)} onChange={(e) => setEstudio(e.target.value as Estudio)}>
            {ESTUDIOS.map((x) => <option key={x.clave} value={x.clave}>{x.texto}</option>)}
          </select></label>
        {proy?.norma && <small className="muted">{proy.norma}</small>}
      </div>
      {error && <p className="alert alert-warn small">Sin proyección: {error}</p>}
      {!error && proy?.aviso && <p className="alert alert-warn small">{proy.aviso}</p>}
      {(error || (proy && !alims.length)) && (
        <button className="btn" disabled={Boolean(active.digsilent) || Boolean(corriendo)} onClick={() => void generar()}>
          Generar la proyección</button>)}
      {proy && alims.length > 0 && <>
        {proy.aceptada === false && <p className="alert alert-warn small">La proyección no está aceptada.</p>}
        <p className="small">{textoModelo(proy.modelo, proy.aceptada)}</p>
        <div className="table-wrap table-short" role="region" aria-label="Proyección por año" tabIndex={0}>
          <table className="table">
            <thead><tr><th>Alimentador</th>
              {anios.map((a, i) => <th key={a} className="num">{i === 0 ? `${a} (medida)` : a}</th>)}
              <th>Origen</th><th title="Opcional: vacía, va el modelo">Tasa manual (%)</th><th>Aviso</th></tr></thead>
            <tbody>
              {alims.map((f) => {
                const a = proy.alimentadores[f];
                const abiertoF = abierto === f;
                return (
                  <Fragment key={f}>
                    <tr>
                      <td><button className="btn btn-sm btn-ghost" aria-expanded={abiertoF}
                        onClick={() => setAbierto(abiertoF ? '' : f)}>{abiertoF ? '▾' : '▸'} {f}</button></td>
                      {filaMaximas(a, anios).map((v, i) => <td key={anios[i]} className="num">{v == null ? '—' : fmtNum(v)}</td>)}
                      <td>{f in tasas.alimentadores ? 'manual' : textoOrigen(a.origen)}</td>
                      <td><CampoTasa tipo="alimentadores" clave={f} tasa={tasas.alimentadores[f]} guardar={guardar}
                        sugerir={a.historico_solido === false} motivo={a.motivo_historico} disabled={Boolean(corriendo)} /></td>
                      <td className="small">{a.aviso ?? ''}</td>
                    </tr>
                    {abiertoF && <tr><td colSpan={anios.length + 4}><DetalleAlimentador a={a} anios={anios} /></td></tr>}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
        <small className="muted">kW de la máxima de cada año.</small>

        <fieldset className="step-box" aria-label="Qué recalibrar">
          <div className="row">
            <span className="small">Años</span>
            {pronosticados.map((y) => (
              <label key={y} className="check small"><input type="checkbox" checked={marcado(eleccion.anios, y)}
                disabled={Boolean(corriendo)}
                onChange={() => setEleccion((e) => ({ ...e, anios: alternar(e.anios, y, pronosticados) }))} /> {y}</label>))}
          </div>
          <div className="row">
            <span className="small">Casos</span>
            {CASOS.map((c) => (
              <label key={c.clave} className="check small"><input type="checkbox" checked={marcado(eleccion.casos, c.clave)}
                disabled={Boolean(corriendo)}
                onChange={() => setEleccion((e) => ({
                  ...e, casos: alternar<Caso>(e.casos, c.clave, CASOS.map((x) => x.clave)) }))} /> {c.texto}</label>))}
          </div>
          <div className="row">
            <span className="small">Alimentadores</span>
            {alims.map((f) => (
              <label key={f} className="check small"><input type="checkbox" checked={marcado(eleccion.alimentadores, f)}
                disabled={Boolean(corriendo)}
                onChange={() => setEleccion((e) => ({ ...e, alimentadores: alternar(e.alimentadores, f, alims) }))} /> {f}</label>))}
          </div>
        </fieldset>
      </>}
      {proy && alims.length > 0 && <small className="muted" aria-label="Con qué se recalibra">
        {resumenTasas(elegidos, clientes, tasas)}</small>}
      <div className="row">
        <button className="btn btn-pf" disabled={Boolean(falta) || Boolean(active.digsilent) || Boolean(corriendo)}
          title={falta || undefined} onClick={() => void lanzar()}>
          {corriendo ? 'Recalibrando…' : 'Recalibrar'}</button>
        {corriendo && trabajo && <button className="btn btn-ghost" onClick={() => void api.cancelJob(trabajo.id)}>Cancelar</button>}
        {falta && proy && <small className="muted">{falta}</small>}
        {trabajo?.status === 'failed' && <small className="muted">No terminó: {trabajo.error}</small>}
        {trabajo?.status === 'cancelled' && <small className="muted">Cancelado.</small>}
      </div>
      {resultados.length > 0 && <ResultadoPorAnio resultados={resultados} />}
    </div>
  );
}

/** 086:RF-163: una fila por año y caso; al desplegar, sus alimentadores. Problemas y contingencia, resaltados. */
function ResultadoPorAnio({ resultados }: { resultados: ResultadoAnioCaso[] }) {
  const [abierta, setAbierta] = useState('');
  const kw = (v: number | null) => (v == null ? '—' : fmtNum(v));
  return (
    <div className="table-wrap table-short" role="region" aria-label="Resultado por año y caso" tabIndex={0}>
      <table className="table">
        <thead><tr><th>Año</th><th>Caso</th><th className="num">Objetivo kW</th><th className="num">Lograda kW</th>
          <th className="num">Pérdidas kW</th><th>Converge</th><th>Problemas</th></tr></thead>
        <tbody>{resultados.map((r) => {
          const clave = `${r.anio}-${r.rol}-${r.caso}`;
          const abiertaR = abierta === clave;
          const alerta = r.problemas.length > 0 || (r.contingencia?.no_convergen.length ?? 0) > 0 || r.converge === false;
          return (
            <Fragment key={clave}>
              <tr className={alerta ? 'alert-warn' : undefined}>
                <td><button className="btn btn-sm btn-ghost" aria-expanded={abiertaR}
                  onClick={() => setAbierta(abiertaR ? '' : clave)}>{abiertaR ? '▾' : '▸'} {r.anio}</button></td>
                <td title={[r.caso, r.escenario].filter(Boolean).join(' · ')}>{textoCaso(r.rol || r.caso)}</td>
                {r.saltado ? <td colSpan={4} className="muted small">Saltado: {r.saltado}</td> : <>
                  <td className="num">{kw(r.objetivo_kw)}</td>
                  <td className="num">{kw(r.lograda_kw)}</td>
                  <td className="num">{kw(r.perdidas_kw)}</td>
                  <td>{r.converge == null ? '—' : r.converge ? 'sí' : <strong>no</strong>}</td>
                </>}
                <td className="small">{r.problemas.length ? <strong>{r.problemas.length}</strong> : '—'}</td>
              </tr>
              {abiertaR && <tr><td colSpan={7}>
                {r.problemas.length > 0 && <ul className="alert alert-warn small">{r.problemas.map((x) => <li key={x}>{x}</li>)}</ul>}
                {r.contingencia && <p className={`alert small ${r.contingencia.no_convergen.length ? 'alert-warn' : ''}`}>
                  Contingencia: {textoContingencia(r.contingencia)}</p>}
                <table className="table">
                  <thead><tr><th>Alimentador</th><th className="num">Objetivo</th><th className="num">Lograda</th>
                    <th className="num">Fijas</th><th className="num">Escaladas</th><th className="num">Factor</th>
                    <th className="num">Bloque</th></tr></thead>
                  <tbody>{Object.entries(r.alimentadores).sort(([x], [y]) => x.localeCompare(y)).map(([f, a]) => (
                    <tr key={f}><td>{f}</td><td className="num">{kw(a.objetivo_kw)}</td><td className="num">{kw(a.lograda_kw)}</td>
                      <td className="num">{kw(a.fijas_kw)}</td><td className="num">{kw(a.escaladas_kw)}</td>
                      <td className="num">{a.factor_escaladas == null ? '—' : fmtNum(a.factor_escaladas, 3)}</td>
                      <td className="num">{kw(a.bloque_kw)}</td></tr>))}</tbody>
                </table>
              </td></tr>}
            </Fragment>
          );
        })}</tbody>
      </table>
      <small className="muted">kW. Despliegue un año para ver sus alimentadores.</small>
    </div>
  );
}

/** 086:RF-159: al desplegar, las fijas y las SED actualizadas de cada año. */
function DetalleAlimentador({ a, anios }: { a: ProyeccionPorAnio['alimentadores'][string]; anios: number[] }) {
  const fijas = Object.entries(a.fijas ?? {}).sort(([x], [y]) => x.localeCompare(y));
  const sed = Object.entries(a.sed_actualizadas ?? {}).sort(([x], [y]) => x.localeCompare(y));
  const celdas = (s: Record<string, number>) => anios.map((y) => (
    <td key={y} className="num">{typeof s[String(y)] === 'number' ? fmtNum(s[String(y)]) : '—'}</td>));
  if (!fijas.length && !sed.length) return <small className="muted">Sin fijas ni SED actualizadas.</small>;
  return (
    <table className="table">
      <thead><tr><th>Fija o SED</th>{anios.map((y) => <th key={y} className="num">{y}</th>)}<th>Origen</th></tr></thead>
      <tbody>
        {fijas.map(([c, x]) => <tr key={`f${c}`}><td>{c}</td>{celdas(x.p_kw)}<td>{textoOrigen(x.origen)}</td></tr>)}
        {sed.map(([s, x]) => <tr key={`s${s}`}><td>SED {s}</td>{celdas(x.p_kw)}<td>actualizada</td></tr>)}
      </tbody>
    </table>
  );
}
