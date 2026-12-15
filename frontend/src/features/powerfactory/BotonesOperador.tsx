/**
 * 086:RF-145, RF-154, RF-155, RF-158: botones y campos que el operador usaba por consola (informe del 2026-12-05).
 * Microcopia corta: el detalle va al Registro del trabajo.
 */
import { useEffect, useState } from 'react';
import { api, type AccionConAvisos, type AvisoAntesDeLanzar, type CambiosOperador } from '../../api/client';
import { useApp } from '../../shared/context';
import { useConfirm } from '../../shared/ui';
import {
  type EstadoCadena, marcadasEnCadena, resultadoTraslado, resumenTraslado, veredictoDelOraculo,
  type InformeTraslado, type OraculoArranque,
} from './operadorWeb';

/** 086:RF-153, RF-154: los avisos antes de lanzar. Informan; el botón sigue activo. */
export function AvisosAntesDeLanzar({ accion, project, feeders = [] }: {
  accion: AccionConAvisos; project: string; feeders?: string[];
}) {
  const { ws, active } = useApp();
  const [avisos, setAvisos] = useState<AvisoAntesDeLanzar[]>([]);
  const clave = feeders.join(',');
  const ocupado = active.digsilent?.id ?? '';
  useEffect(() => {
    let vivo = true;
    if (!project) { setAvisos([]); return; }
    api.antesDeLanzar(ws.id, accion, project, feeders)
      .then((r) => { if (vivo) setAvisos(r.avisos); })
      .catch(() => { if (vivo) setAvisos([]); });                // sin avisos no se impide nada
    return () => { vivo = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ws.id, accion, project, clave, ocupado, ws.calibraciones]);
  if (!avisos.length) return null;
  return (
    <div className="avisos-antes" role="status" aria-label="Antes de lanzar">
      {avisos.map((a) => <p key={a.clave + a.texto} className="alert alert-warn small">{a.texto}</p>)}
    </div>
  );
}

/** 086:RF-155: el veredicto del oráculo del sistema en la calibración (083:RF-38). */
export function VeredictoOraculo({ informes }: { informes: { status?: string; oraculo_arranque?: OraculoArranque | null }[] }) {
  const lineas = veredictoDelOraculo(informes);
  if (!lineas.length) return null;
  return (
    <div className="alert alert-info small" aria-label="Veredicto del oráculo">
      <strong>Oráculo</strong>
      <ul>{lineas.map((l) => <li key={l}>{l}</li>)}</ul>
    </div>
  );
}

/**
 * 086:RF-145: llevar a «Sin proyecto» de ``project`` los bancos y tramos que el operador cambió en otro proyecto escaneado
 * de la misma red (028:RF-49). Pisco (02-12): solo se podía con el escaneo en un JSON y la consola.
 */
export function TrasladoOperador({ project }: { project: string }) {
  const { ws, jobs, active, startJob } = useApp();
  const confirm = useConfirm();
  const [origenes, setOrigenes] = useState<string[]>([]);
  const [origen, setOrigen] = useState('');
  const [cambios, setCambios] = useState<CambiosOperador | null>(null);
  const [error, setError] = useState('');
  const escaneos = Object.values(jobs).filter((j) => j.kind === 'pf_escaneo' && j.status === 'done').length;
  useEffect(() => {
    let vivo = true;
    setOrigen(''); setCambios(null);
    if (!project) return;
    api.pfCambiosOperador(ws.id, '', project).then((r) => { if (vivo) setOrigenes(r.origenes); })
      .catch(() => { if (vivo) setOrigenes([]); });
    return () => { vivo = false; };
  }, [ws.id, project, escaneos]);
  useEffect(() => {
    let vivo = true;
    setCambios(null); setError('');
    if (!origen) return;
    api.pfCambiosOperador(ws.id, origen, project).then((r) => { if (vivo) setCambios(r); })
      .catch((e: Error) => { if (vivo) setError(e.message); });
    return () => { vivo = false; };
  }, [ws.id, origen, project]);
  const ultimo = Object.values(jobs).filter((j) => j.kind === 'pf_traslado_operador' && j.title.endsWith(`· ${project}`)).pop();
  const corriendo = ultimo && (ultimo.status === 'running' || ultimo.status === 'queued');
  if (!project || !origenes.length) return null;
  const vacio = !cambios || (!cambios.bancos.length && !cambios.tramos.length);
  const trasladar = async () => {
    if (!cambios || vacio) return;
    const si = await confirm(`Trasladar a ${project}`, <>
      <p>{resumenTraslado(cambios)}, de «{origen}» a «Sin proyecto» de «{project}», en los mismos nodos y tramos.</p>
      <ul className="small">
        {cambios.bancos.map((b) => <li key={`b${String(b.banco)}`}>Banco {String(b.banco)} en {String(b.barra)}</li>)}
        {cambios.tramos.map((t) => <li key={`t${String(t.tramo)}`}>Tramo {String(t.tramo)}</li>)}
      </ul>
      {cambios.sin_trasladar.length > 0 && <p className="muted small">A mano: {cambios.sin_trasladar
        .map((x) => `${x.que} ${x.nombre}`).join(', ')}.</p>}
    </>, 'Trasladar');
    if (si) await startJob(() => api.pfTrasladarOperador(ws.id, project, { bancos: cambios.bancos, tramos: cambios.tramos }));
  };
  return (
    <div className="row" aria-label="Traslado del operador">
      <label className="field"><span>Cambios del operador de</span>
        <select value={origen} onChange={(e) => setOrigen(e.target.value)} disabled={Boolean(corriendo)}>
          <option value="">— proyecto escaneado —</option>
          {origenes.map((o) => <option key={o} value={o}>{o}</option>)}
        </select></label>
      {cambios && <small className="muted">{resumenTraslado(cambios)}</small>}
      {error && <small className="muted">{error}</small>}
      <button className="btn btn-pf" disabled={vacio || Boolean(active.digsilent) || Boolean(corriendo)}
        title="En los mismos nodos y tramos; lo que ya está no se duplica" onClick={() => void trasladar()}>
        {corriendo ? 'Trasladando…' : 'Trasladar'}</button>
      {ultimo?.status === 'done' && ultimo.result && (
        <small className="muted">{resultadoTraslado(ultimo.result as unknown as InformeTraslado)}</small>)}
      {ultimo?.status === 'failed' && <small className="muted">No se trasladó: {ultimo.error}</small>}
    </div>
  );
}

/** 086:RF-158: lo que la consola de ``sistema_web.py`` ofrecía y la recalibración no, plegado por defecto. */
export function OpcionesRecalibrar({ estado, cambiar, candidatos, origenes, disabled }: {
  estado: EstadoCadena; cambiar: (e: EstadoCadena) => void; candidatos: string[]; origenes: string[]; disabled: boolean;
}) {
  const poner = <K extends keyof EstadoCadena>(k: K, v: EstadoCadena[K]) => cambiar({ ...estado, [k]: v });
  const n = marcadasEnCadena(estado);
  return (
    <details className="step-box" aria-label="Más opciones de la recalibración">
      <summary className="small">Más opciones{n ? ` (${n})` : ''}</summary>
      <div className="row">
        <label className="check small" title="También los ya calibrados con la misma medida y criterio">
          <input type="checkbox" checked={estado.recalibrarTodo} disabled={disabled}
            onChange={(e) => poner('recalibrarTodo', e.target.checked)} /> Recalibrar todo</label>
        <label className="field small"><span>Máxima</span>
          <select value={estado.maxima} disabled={disabled}
            onChange={(e) => poner('maxima', e.target.value as EstadoCadena['maxima'])}>
            <option value="propia">Propia de cada alimentador</option>
            <option value="comun">Común del sistema</option>
          </select></label>
        <label className="check small">
          <input type="checkbox" checked={estado.delArchivo} disabled={disabled}
            onChange={(e) => poner('delArchivo', e.target.checked)} /> Transformadores del archivo</label>
        {origenes.length > 0 && <label className="field small"><span>Antes, cambios del operador de</span>
          <select value={estado.trasladarDe} disabled={disabled} onChange={(e) => poner('trasladarDe', e.target.value)}>
            <option value="">— ninguno —</option>
            {origenes.map((o) => <option key={o} value={o}>{o}</option>)}
          </select></label>}
        {/* 004:RF-133: sin «Con proyecto», el libro se pone en su caso («Cargas nuevas»), sin obras. */}
        <label className="field small" title="Sin marcar «Con proyecto», las cargas quedan en su caso, sin obras">
          <span>Libro de cargas nuevas</span>
          <input value={estado.cargasNuevas} disabled={disabled} placeholder="opcional"
            onChange={(e) => poner('cargasNuevas', e.target.value)} /></label>
        <label className="check small" title="Flujo del sistema con su cuadre y resumen de las obras por alimentador">
          <input type="checkbox" checked={estado.resumen} disabled={disabled}
            onChange={(e) => poner('resumen', e.target.checked)} /> Resumen ejecutivo al final</label>
      </div>
      {candidatos.length > 0 && (
        <fieldset className="step-box" aria-label="Después, «Con proyecto»">
          <legend className="small">Después, «Con proyecto» de</legend>
          <div className="row">
            {candidatos.map((a) => (
              <label key={a} className="check small">
                <input type="checkbox" checked={estado.conProyecto.includes(a)} disabled={disabled}
                  onChange={(e) => poner('conProyecto', e.target.checked
                    ? [...estado.conProyecto, a] : estado.conProyecto.filter((x) => x !== a))} /> {a}</label>
            ))}
          </div>
          {estado.conProyecto.length > 0 && (
            <div className="row">
              <label className="field small"><span>Tipo de cambio</span>
                <input value={estado.tipoCambio} inputMode="decimal" size={7} disabled={disabled}
                  onChange={(e) => poner('tipoCambio', e.target.value)} /></label>
              <label className="field small"><span>Libro CAPEX</span>
                <input value={estado.capex} disabled={disabled} placeholder="el vigente"
                  onChange={(e) => poner('capex', e.target.value)} /></label>
              <label className="check small"><input type="checkbox" checked={estado.rehacer} disabled={disabled}
                onChange={(e) => poner('rehacer', e.target.checked)} /> Rehacer obras</label>
              <label className="check small" title="Sin escalera: alimentador nuevo o SET nueva según la zona">
                <input type="checkbox" checked={estado.integral} disabled={disabled}
                  onChange={(e) => poner('integral', e.target.checked)} /> Obra integral</label>
              <label className="check small" title="Sin evaluar de nuevo ninguna escalera">
                <input type="checkbox" checked={estado.soloConjunto} disabled={disabled}
                  onChange={(e) => poner('soloConjunto', e.target.checked)} /> Solo la confirmación conjunta</label>
            </div>
          )}
        </fieldset>
      )}
    </details>
  );
}
