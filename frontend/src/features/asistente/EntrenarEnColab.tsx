import { useState } from 'react';
import { api } from '../../api/client';
import { useApp } from '../../shared/context';
import type { ColabFila, ColabPanel, ColabPreviaFila, ColabTraer, Job } from '../../api/types';
import {
  BOTON_ABRIR, BOTON_PREPARAR, BOTON_PREVIA, BOTON_TRAER, puedePreparar, textoPaquete, textoPrevia, tituloTrabajo,
} from './textosColab';

/** 113: entrenar en Colab Pro como opción; entrenar en este equipo sigue igual sin Drive (RF-16). Sin rutas: cada
 * familia trae su dataset resuelto por el servidor, y su botón prepara y sube el paquete en un trabajo (RF-24 a RF-32). */
export function EntrenarEnColab() {
  const { ws, run, startJob, jobs, active } = useApp();
  const [panel, setPanel] = useState<ColabPanel | null>(null);
  const [traidos, setTraidos] = useState<ColabTraer | null>(null);
  const leer = () => void run(() => api.colabPanel(ws.id)).then((r) => r && setPanel(r));
  const colab = panel?.opciones.find((o) => o.donde === 'colab');
  // 113:RF-99: Colab (H100) por defecto con Drive; este equipo, solo si se elige.
  const porDefecto = panel?.opciones.find((o) => o.por_defecto);
  // El clic es la confirmación del operador: pide la previa con su confirmación de un solo uso y la gasta (RF-29).
  const preparar = async (familia: string, proyecto: string | null) => {
    const p = await run(() => api.colabPreviaFila(ws.id, familia, proyecto));
    if (p) await startJob(() => api.colabPrepararFila(ws.id, familia, proyecto, p.confirmacion));
  };
  return (
    <details onToggle={(e) => { if ((e.target as HTMLDetailsElement).open) leer(); }}>
      <summary className="small">Entrenar en Colab Pro</summary>
      {panel?.reentrenar.map((r) => <p key={String(r.familia)} className="small">
        <strong>{String(r.familia)}: {String(r.nuevos)} ejemplos nuevos</strong> desde el último paquete
        ({String(r.ejemplos_al_preparar)} → {String(r.ejemplos)}). Hay datos nuevos; el criterio de reentreno decide.</p>)}
      {porDefecto && <p className="small">Por defecto: {porDefecto.texto}.</p>}
      {panel && <ul className="small">{panel.opciones.map((o) => <li key={o.donde}>{o.texto}: {o.presupuesto}</li>)}</ul>}
      {/* 113:RF-95, RF-96: solo las familias que cumplen los tres criterios; el resto, con su motivo, en el título. */}
      {panel?.recomendaciones?.filter((r) => r.recomendar).map((r) => <p key={`rec-${String(r.familia)}`}
        className="small" title="Volumen, necesidad y espera">
        <strong>Reentrenar {String(r.familia)} en Colab (H100):</strong> {String(r.motivo)}.</p>)}
      {panel && !colab?.disponible && <p className="muted small">Sin Google Drive para escritorio: se entrena en este
        equipo.</p>}
      {panel && colab?.disponible && <div className="stack">
        <ul className="stack">
          {panel.filas.map((f) => <FilaColab key={f.familia} fila={f} jobs={jobs} ocupado={Boolean(active.aprendizaje)}
            preparar={(proyecto) => void preparar(f.familia, proyecto)}
            previa={(proyecto) => run(() => api.colabPreviaFila(ws.id, f.familia, proyecto))} />)}
        </ul>
        <div className="row">
          {panel.cuaderno.url
            ? <a className="btn btn-ghost" href={panel.cuaderno.url} target="_blank" rel="noreferrer">{BOTON_ABRIR}</a>
            : <span className="muted small">{panel.cuaderno.motivo}</span>}
          <button className="btn btn-ghost"
            onClick={() => void run(api.colabTraer).then((r) => r && setTraidos(r))}>{BOTON_TRAER}</button>
        </div>
        {traidos && <ul className="small">
          {traidos.candidatos.length === 0 && <li>No hay candidatos en Drive.</li>}
          {traidos.candidatos.map((c) => <li key={String(c.candidato)}>{String(c.candidato)}:{' '}
            {c.aceptado ? `traído sin activar; su puerta: ${String(c.puerta)}` : String(c.motivo)}</li>)}
        </ul>}
      </div>}
    </details>
  );
}

function FilaColab({ fila, jobs, ocupado, preparar, previa }: {
  fila: ColabFila;
  jobs: Record<string, Job>;
  ocupado: boolean;
  preparar: (proyecto: string | null) => void;
  previa: (proyecto: string | null) => Promise<ColabPreviaFila | undefined>;
}) {
  const [proyecto, setProyecto] = useState(fila.proyectos?.[0] ?? '');
  const [vista, setVista] = useState<ColabPreviaFila | null>(null);
  const elegido = fila.proyectos === null ? null : proyecto;
  // El último trabajo de esta familia, por su título: también tras recargar la página. El detalle va al Registro.
  const trabajo = Object.values(jobs).filter((j) => j.kind === 'colab_preparar' && j.title === tituloTrabajo(fila.titulo))
    .sort((a, b) => b.created_at - a.created_at)[0];
  return (
    <li>
      <strong>{fila.titulo}</strong>{' '}
      <span className="muted small">{fila.listo ? fila.dataset : fila.falta}</span>
      {fila.proyectos !== null && fila.proyectos.length > 0 && <label className="small">{' '}Proyecto{' '}
        <select value={proyecto} onChange={(e) => { setProyecto(e.target.value); setVista(null); }}>
          {fila.proyectos.map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
      </label>}
      <div className="row">
        <button className="btn btn-ghost" disabled={!fila.listo}
          onClick={() => void previa(elegido).then((p) => p && setVista(p))}>{BOTON_PREVIA}</button>
        <button className="btn btn-primary" disabled={!puedePreparar(fila, proyecto, ocupado)}
          onClick={() => { setVista(null); preparar(elegido); }}>{BOTON_PREPARAR}</button>
      </div>
      {vista && <p className="small">{textoPrevia(vista)}</p>}
      {trabajo?.status === 'done' && trabajo.result && <p className="small">{textoPaquete(trabajo.result)}</p>}
    </li>
  );
}
