import { useState } from 'react';
import { api } from '../../api/client';
import type { AsistenteRespuesta } from '../../api/types';
import { useApp } from '../../shared/context';
import { ENTREGABLES, nombreDe, textoComparacion, textoMarcador, textoPropuesta, type RespuestaOperacion } from './textosOperacion';

/** 114:RF-185: el agente que opera el conversor, en prueba: propone el paso siguiente y no ejecuta nada. Lo que es una
 * tarea pasa a la consola como un plan más, con su confirmación. */
export function AgenteOperacion({ onPlan }: { onPlan: (texto: string, r: AsistenteRespuesta) => void }) {
  const { ws, startJob, jobs, active } = useApp();
  const [entregable, setEntregable] = useState('calibracion');
  const [trabajo, setTrabajo] = useState<string | null>(null);
  const [pasado, setPasado] = useState<string | null>(null);
  const job = trabajo ? jobs[trabajo] : undefined;
  const r = job?.status === 'done' ? (job.result as unknown as RespuestaOperacion & { plan: AsistenteRespuesta['plan'] | null }) : null;
  const marcador = r ? textoMarcador(r.marcador) : '';
  const pedir = async () => {
    const j = await startJob(() => api.agenteOperacion(ws.id, entregable));
    if (j) setTrabajo(j.id);
  };
  return (
    <details>
      <summary className="small">Agente de operación (en prueba)</summary>
      <div className="stack small">
        <div className="row">
          <label className="field"><span>Qué quiere dejar hecho</span>
            <select value={entregable} onChange={(e) => setEntregable(e.target.value)}>
              {ENTREGABLES.map(([m, t]) => <option key={m} value={m}>{t}</option>)}</select></label>
          <button className="btn btn-sm" disabled={Boolean(active.asistente)} onClick={() => void pedir()}>
            Proponer el paso siguiente</button>
        </div>
        {job?.status === 'failed' && <p className="alert alert-error">{job.error}</p>}
        {r && (
          <div className="stack">
            <p><b>{textoPropuesta(r)}</b></p>
            {r.propuesta && <p className="muted">{textoComparacion(r.propuesta)}</p>}
            {r.propuesta && r.propuesta.pendientes.length > 1 &&
              <p>Falta: {r.propuesta.pendientes.map(nombreDe).join(' → ')}</p>}
            {r.plan && pasado !== trabajo && (
              <button className="btn btn-sm" onClick={() => {
                onPlan(r.plan!.texto, { plan: r.plan } as AsistenteRespuesta);
                setPasado(trabajo);
              }}>Revisar el plan</button>)}
            {marcador && <p className="muted">{marcador}</p>}
          </div>)}
      </div>
    </details>
  );
}
