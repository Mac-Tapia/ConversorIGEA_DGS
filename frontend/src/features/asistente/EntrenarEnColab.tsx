import { useEffect, useRef, useState } from 'react';
import { api } from '../../api/client';
import { useApp } from '../../shared/context';
import type { ColabFila, ColabPanel, ColabPreviaFila, ColabTraer, Job } from '../../api/types';
import {
  BOTON_ABRIR, BOTON_COLAB, BOTON_PREPARAR, BOTON_PREVIA, BOTON_TRAER, DETALLE, destinoColab, destinoFinal, planTodo,
  puedePreparar, resumenColab, textoPaquete, textoPrevia, tituloTrabajo, turnoColab, yaSubido,
} from './textosColab';

/** 113: entrenar en Colab Pro como opción; entrenar en este equipo sigue igual sin Drive (RF-16). Sin rutas: cada
 * familia trae su dataset resuelto por el servidor, y su botón prepara y sube el paquete en un trabajo (RF-24 a RF-32).
 * 113:RF-165 a RF-168 (usuario, 2026-12-09: «en la web solo debería estar el botón Open in Colab»): un único botón
 * principal, «Abrir en Colab», sube cada familia lista con su dataset completo (lo que hacía «Entrenar todo en Colab»,
 * RF-130) y lleva al cuaderno la pestaña que abrió el clic; el orden de entrenamiento lo decide el cuaderno (RF-170).
 * 113:RF-173 a RF-175 (usuario, 2026-12-09: «debo entrenar todo de una vez, nada por partes»): el clic sube juntas todas
 * las familias listas que recomienda el criterio de reentreno; las demás no, y dice por qué.
 * Lo de cada familia queda, sin quitarse, en «Detalle por familia». */
type Plan = { familia: string; proyecto: string | null; otros: string[] };

export function EntrenarEnColab() {
  const { ws, run, startJob, jobs, active } = useApp();
  const [panel, setPanel] = useState<ColabPanel | null>(null);
  const [leyendo, setLeyendo] = useState(false);
  const [traidos, setTraidos] = useState<ColabTraer | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  // La pestaña se abre en el clic (fuera de él, el navegador la bloquea) y espera a los trabajos lanzados. Las familias
  // que faltan esperan su turno en ``pendientes``: una a la vez, porque la web admite un trabajo por carril (RF-179).
  // 113:RF-181: la cola se guarda en la sesión del navegador: el 21-12 una recarga con F5 la perdió tras el primer paquete
  // y las otras siete familias no se lanzaron. Al volver, se retoma sin pestaña y el enlace de Colab queda en el aviso.
  const espera = useRef<{ ventana: Window | null; ids: string[]; pendientes: Plan[]; ocupado: boolean;
    ultimo: string | null } | null>(null);
  const claveCola = `colab_cola:${ws.id}`;
  const guardarCola = () => {
    const e = espera.current;
    if (e) sessionStorage.setItem(claveCola, JSON.stringify({ ids: e.ids, pendientes: e.pendientes }));
    else sessionStorage.removeItem(claveCola);
  };
  const leer = () => {
    setLeyendo(true);
    void run(() => api.colabPanel(ws.id)).then((r) => r && setPanel(r)).finally(() => setLeyendo(false));
  };
  const colab = panel?.opciones.find((o) => o.donde === 'colab');
  // 113:RF-99: Colab (H100) por defecto con Drive; este equipo, solo si se elige.
  const porDefecto = panel?.opciones.find((o) => o.por_defecto);

  const llevar = (ventana: Window | null, destino: { url: string | null }) => {
    const final = destinoFinal(destino, panel?.cuaderno.url);
    if (final.url && ventana && !ventana.closed) ventana.location.href = final.url;
    else ventana?.close();
    setAviso(final.url && (!ventana || ventana.closed) ? `${final.aviso} ${final.url}` : final.aviso);
  };

  useEffect(() => {
    const guardada = sessionStorage.getItem(claveCola);
    if (!guardada || espera.current) return;
    try {
      const g = JSON.parse(guardada) as { ids: string[]; pendientes: Plan[] };
      espera.current = { ventana: null, ids: g.ids, pendientes: g.pendientes, ocupado: false, ultimo: null };
      setAviso('Retomando la subida a Drive de las familias que faltaban…');
    } catch { sessionStorage.removeItem(claveCola); }
  }, [ws.id]);

  useEffect(() => {
    const e = espera.current;
    // Solo el trabajo lanzado en esta página puede no estar aún en la lista; los de antes de una recarga, si no están,
    // ya terminaron.
    const trabajos = e?.ids.map((id) => jobs[id] ?? (id === e.ultimo ? undefined : { status: 'done' }));
    if (!e || !trabajos || e.ocupado || turnoColab(trabajos, e.pendientes.length) === 'esperar') return;
    void avanzar();
  }, [jobs]);

  const abrirPestana = (): Window | null => {
    const ventana = window.open('', '_blank');
    if (ventana) ventana.document.title = 'Preparando el paquete para Colab…';
    return ventana;
  };

  // El clic es la confirmación del operador: pide la previa con su confirmación de un solo uso y la gasta (RF-29). Una
  // familia que falla no frena a las demás (RF-167): cada una es su propio trabajo, lanzado cuando acaba el anterior
  // (RF-179); la previa se pide en su turno, para que su confirmación no caduque esperando.
  const avanzar = async () => {
    const e = espera.current;
    if (!e) return;
    e.ocupado = true;
    while (e.pendientes.length > 0) {
      const p = e.pendientes.shift() as Plan;
      const previa = await run(() => api.colabPreviaFila(ws.id, p.familia, p.proyecto, p.otros));
      if (!previa?.confirmacion) continue;
      const job = await startJob(() => api.colabPrepararFila(ws.id, p.familia, p.proyecto, previa.confirmacion as string,
        p.otros));
      if (!job) continue;
      e.ids.push(job.id);
      e.ultimo = job.id;
      guardarCola();
      const total = e.ids.length + e.pendientes.length;
      setAviso(`Subiendo a Drive el paquete ${e.ids.length} de ${total}: ${previa.titulo}; Colab se abre al terminar.`);
      e.ocupado = false;
      return;
    }
    espera.current = null;
    guardarCola();
    llevar(e.ventana, e.ids.length === 0 ? { url: null } : destinoColab(e.ids.map((id) => jobs[id]).filter(Boolean)));
    if (e.ids.length > 0) leer();
  };
  const lanzar = (planes: Plan[], saltarSubidos = false) => {
    const ahora = Date.now() / 1000;
    const todos = Object.values(jobs);
    const titulo = (familia: string) => panel?.filas.find((f) => f.familia === familia)?.titulo ?? familia;
    const nuevos = saltarSubidos ? planes.filter((p) => !yaSubido(todos, titulo(p.familia), ahora)) : planes;
    espera.current = { ventana: abrirPestana(), ids: [], pendientes: [...nuevos], ocupado: false, ultimo: null };
    void avanzar();
  };
  const listas = panel ? planTodo(panel.filas) : [];
  const resumen = panel ? resumenColab(panel.filas) : null;
  const sinDestino = listas.length === 0 && !panel?.cuaderno.url;
  return (
    <details onToggle={(e) => { if ((e.target as HTMLDetailsElement).open) leer(); }}>
      <summary className="small">Entrenar en Colab Pro</summary>
      {!panel && leyendo && <p className="muted small" role="status">Leyendo las familias…</p>}
      {panel && !colab?.disponible && <p className="muted small">Sin Google Drive para escritorio: se entrena en este
        equipo.</p>}
      {panel && colab?.disponible && <div className="stack">
        <div className="row">
          <button className="btn btn-primary" disabled={sinDestino || Boolean(active.aprendizaje)}
            title={sinDestino ? (panel.cuaderno.motivo ?? undefined) : undefined}
            onClick={() => void lanzar(listas, true)}>{BOTON_COLAB}</button>
        </div>
        {resumen && <p className="small">{resumen.sube}</p>}
        {!panel.cuaderno.url && panel.cuaderno.motivo && <p className="muted small">{panel.cuaderno.motivo}</p>}
        {aviso && <p className="small" role="status">{aviso}</p>}
        {resumen && resumen.sinRecomendar.length > 0 && <details>
          <summary className="muted small">Listas que no suben ({resumen.sinRecomendar.length})</summary>
          <ul className="small">{resumen.sinRecomendar.map((t) => <li key={t}>{t}</li>)}</ul>
        </details>}
        {resumen && resumen.noListas.length > 0 && <details>
          <summary className="muted small">No listas ({resumen.noListas.length})</summary>
          <ul className="small">{resumen.noListas.map((t) => <li key={t}>{t}</li>)}</ul>
        </details>}
        {/* 113:RF-165: lo que se veía antes, sin quitarse, plegado. */}
        <details>
          <summary className="small">{DETALLE}</summary>
          <div className="stack">
            {porDefecto && <p className="small">Por defecto: {porDefecto.texto}.</p>}
            <ul className="small">{panel.opciones.map((o) => <li key={o.donde}>{o.texto}: {o.presupuesto}</li>)}</ul>
            {panel.reentrenar.map((r) => <p key={String(r.familia)} className="small">
              <strong>{String(r.familia)}: {String(r.nuevos)} ejemplos nuevos</strong> desde el último paquete
              ({String(r.ejemplos_al_preparar)} → {String(r.ejemplos)}). Hay datos nuevos; el criterio de reentreno decide.</p>)}
            {/* 113:RF-95, RF-96: solo las familias que cumplen los tres criterios; el resto, con su motivo, en el título. */}
            {panel.recomendaciones?.filter((r) => r.recomendar).map((r) => <p key={`rec-${String(r.familia)}`}
              className="small" title="Volumen, necesidad y espera">
              <strong>Reentrenar {String(r.familia)} en Colab (H100):</strong> {String(r.motivo)}.</p>)}
            <ul className="stack">
              {panel.filas.map((f) => <FilaColab key={f.familia} fila={f} jobs={jobs} ocupado={Boolean(active.aprendizaje)}
                entrenar={(proyecto, otros) => void lanzar([{ familia: f.familia, proyecto, otros }])}
                previa={(proyecto) => run(() => api.colabPreviaFila(ws.id, f.familia, proyecto))} />)}
            </ul>
            <div className="row">
              {panel.cuaderno.url
                ? <a className="btn btn-ghost" href={panel.cuaderno.url} target="_blank" rel="noreferrer">{BOTON_ABRIR}</a>
                : <span className="muted small">{panel.cuaderno.motivo}</span>}
              <button className="btn btn-ghost"
                onClick={() => void run(api.colabTraer).then((r) => r && setTraidos(r))}>{BOTON_TRAER}</button>
              {/* 113:RF-163: el mismo trabajo que corre solo al preparar un paquete sin dataset regulatorio vigente. */}
              <button className="btn btn-ghost" disabled={Boolean(active.aprendizaje)}
                title="Desde los informes de la supervisión del PIT de la carpeta de fuentes normativas"
                onClick={() => void startJob(() => api.colabDatasetRegulatorio(ws.id))}>Construir el dataset regulatorio</button>
            </div>
            {traidos && <ul className="small">
              {traidos.candidatos.length === 0 && <li>No hay candidatos en Drive.</li>}
              {traidos.candidatos.map((c) => <li key={String(c.candidato)}>{String(c.candidato)}:{' '}
                {c.aceptado ? `traído sin activar; su puerta: ${String(c.puerta)}` : String(c.motivo)}</li>)}
            </ul>}
          </div>
        </details>
      </div>}
    </details>
  );
}

function FilaColab({ fila, jobs, ocupado, entrenar, previa }: {
  fila: ColabFila;
  jobs: Record<string, Job>;
  ocupado: boolean;
  entrenar: (proyecto: string | null, otros: string[]) => void;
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
        <button className="btn btn-ghost" disabled={!puedePreparar(fila, proyecto, ocupado)}
          onClick={() => { setVista(null); entrenar(elegido, []); }}>{BOTON_PREPARAR}</button>
      </div>
      {fila.listo && fila.por_que && <p className="muted small">{fila.por_que}</p>}
      {vista && <p className="small">{textoPrevia(vista)}</p>}
      {trabajo?.status === 'done' && trabajo.result && <p className="small">{textoPaquete(trabajo.result)}</p>}
    </li>
  );
}
