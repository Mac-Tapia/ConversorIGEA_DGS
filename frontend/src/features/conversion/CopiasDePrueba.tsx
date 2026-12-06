/**
 * 086:RF-152: borrar desde la web las copias de DIgSILENT que dejó la aceptación o una prueba en este espacio.
 * El servidor decide cuáles (RF-147); aquí se ven, se marcan y se confirman. En un espacio del operador no aparece nada.
 */
import { useEffect, useState } from 'react';
import { api, type CopiasDePrueba as Copias } from '../../api/client';
import { useApp } from '../../shared/context';
import { cuenta } from '../../shared/formato';
import { useConfirm } from '../../shared/ui';

export function CopiasDePrueba() {
  const { ws, jobs, active, startJob } = useApp();
  const confirm = useConfirm();
  const [datos, setDatos] = useState<Copias | null>(null);
  const [marcadas, setMarcadas] = useState<string[]>([]);
  const ultimo = Object.values(jobs).filter((j) => j.kind === 'pf_borrar_copias').pop();
  const terminados = Object.values(jobs).filter((j) => j.kind === 'pf_borrar_copias' && j.status !== 'running'
    && j.status !== 'queued').length;
  useEffect(() => {
    let vivo = true;
    api.copiasDePrueba(ws.id).then((r) => { if (vivo) { setDatos(r); setMarcadas([]); } })
      .catch(() => { if (vivo) setDatos(null); });
    return () => { vivo = false; };
  }, [ws.id, terminados]);
  if (!datos?.de_prueba) return null;
  const corriendo = ultimo && (ultimo.status === 'running' || ultimo.status === 'queued');
  const borrar = async () => {
    if (!marcadas.length) return;
    const si = await confirm('Borrar en DIgSILENT', <>
      <p>Se borran {cuenta(marcadas.length, 'proyecto', 'proyectos')} de prueba. No se deshace.</p>
      <ul className="small">{marcadas.map((n) => <li key={n}><code>{n}</code></li>)}</ul>
    </>, 'Borrar', true);
    if (si) await startJob(() => api.borrarCopiasDePrueba(ws.id, marcadas));
  };
  const r = ultimo?.result as { borrados?: string[]; no_encontrados?: string[]; fallidos?: unknown[]; siguen?: string[] }
    | undefined;
  return (
    <div className="step-box" aria-label="Copias de prueba en DIgSILENT">
      <h3>Copias de prueba en DIgSILENT</h3>
      {datos.copias.length === 0 ? <p className="muted small">{datos.motivo}</p> : (
        <div className="row">
          {datos.copias.map((c) => (
            <label key={c.nombre} className="check small" title={`Carpeta ${c.carpeta}`}>
              <input type="checkbox" checked={marcadas.includes(c.nombre)} disabled={Boolean(corriendo)}
                onChange={(e) => setMarcadas((m) => e.target.checked ? [...m, c.nombre] : m.filter((x) => x !== c.nombre))} />
              {' '}{c.nombre}</label>
          ))}
          <button className="btn btn-danger" disabled={!marcadas.length || Boolean(corriendo) || Boolean(active.digsilent)}
            onClick={() => void borrar()}>{corriendo ? 'Borrando…' : 'Borrar marcadas'}</button>
        </div>
      )}
      {r && !corriendo && (
        <small className="muted">{cuenta(r.borrados?.length ?? 0, 'borrada', 'borradas')}
          {(r.no_encontrados?.length ?? 0) > 0 ? `, ${r.no_encontrados?.length} ya no estaban` : ''}
          {((r.fallidos?.length ?? 0) + (r.siguen?.length ?? 0)) > 0
            ? `, ${(r.fallidos?.length ?? 0) + (r.siguen?.length ?? 0)} sin borrar: vea el Registro` : ''}.</small>
      )}
      {ultimo?.status === 'failed' && <small className="muted">No se borró: {ultimo.error}</small>}
    </div>
  );
}
