import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import { useApp } from '../../shared/context';
import type { PideProcedimiento } from '../../api/types';

/**
 * 072:RF-113: el procedimiento de la norma del PIDE en las pestañas «PIDE» y «Largo plazo».
 *
 * Por qué: el usuario, el 2026-12-06, «PIT, VAD, PIDE, VNR deben seguir el procedimiento de sus normativas». Hasta
 * entonces la pestaña enseñaba los pasos de la web (proyecto, calibración, obras, informes), no los de la norma, y pedía
 * a mano el libro CAPEX y el año aunque el espacio ya los tenía. Aquí cada paso sale de la biblioteca normativa (la API
 * lo lee con ``registro.regla``), con su artículo, sus formatos y lo que le falta en este espacio. No se escribe ningún
 * año ni artículo en el código.
 */

/** De dónde sale el año de presentación, en las palabras del operador (072:RF-107). */
export const ORIGEN_ANIO: Record<NonNullable<PideProcedimiento['origen_anio']>, string> = {
  escrito: 'el escrito', perfil: 'el del perfil de la empresa', pide_aprobado: 'el siguiente al PIDE aprobado vigente',
};

/** El estado jurídico de la norma en una frase: una prepublicada no obliga, y se dice. */
export function textoEstadoNorma(norma: PideProcedimiento['norma']): string {
  const acto = norma.acto ?? 'la norma del PIDE';
  if (norma.obligatoria) return `Según ${acto}.`;
  return `Según ${acto}. Estado jurídico: ${norma.estado ?? 'sin estado'}; se sigue como metodología, no obliga.`;
}

/** Los años del estudio en una línea: año 00, histórico y detalle del PIDE (arts. 7.2 y 11.2). */
export function textoAnios(p: PideProcedimiento): string | null {
  const a = p.anios;
  if (!a) return null;
  const detalle = a.detalle_pide.map((x) => x.calendario);
  const largo = a.largo_plazo.map((x) => x.calendario);
  const tramo = p.tipo === 'largo_plazo' ? `alternativas en ${largo.join(', ')}`
    : `detalle del PIDE ${detalle[0]}–${detalle[detalle.length - 1]}`;
  return `Presentación ${a.anio_presentacion} (${ORIGEN_ANIO[p.origen_anio ?? 'escrito']}): año 00 ${a.anio_base}, `
    + `histórico ${a.historico.desde}–${a.historico.hasta}, ${tramo}, horizonte hasta ${a.fin_horizonte}.`;
}

/** Vista pura: la norma, los años y cada paso con su estado. */
export function ProcedimientoNormaPIDE({ proc, error }: { proc: PideProcedimiento | null; error: string }) {
  if (error) return <p role="alert" className="alert alert-error">{error}</p>;
  if (!proc) return null;
  const anios = textoAnios(proc);
  return (
    <div className="procedimiento-norma">
      <h4>Procedimiento de la norma</h4>
      <p className="small muted">{textoEstadoNorma(proc.norma)}</p>
      {anios ? <p className="small">{anios}</p>
        : proc.huecos.map((h) => <p key={h} className="alert alert-warn small">Falta el {h}.</p>)}
      <ol className="pasos-tipo">
        {proc.pasos.map((p) => (
          <li key={p.clave}>
            <span className={`badge ${p.estado === 'listo' ? 'ok' : 'warn'}`}>{p.estado === 'listo' ? 'listo' : 'falta'}</span>{' '}
            <span>{p.titulo}</span> <small className="muted">— {p.articulo}
              {p.formatos.length > 0 && `; ${p.formatos.map((f) => f.codigo).join(', ')}`}</small>
            {p.falta.length > 0 && <small className="muted"> · Falta: {p.falta.join('; ')}</small>}
          </li>))}
      </ol>
    </div>
  );
}

/** Lee el procedimiento del espacio para el proyecto, el tipo y el año escrito (vacío: el que deduzca la API). */
export function useProcedimientoPide(project: string, tipo: 'pide' | 'largo_plazo' | null, anio: string, recarga = 0) {
  const { ws } = useApp();
  const [proc, setProc] = useState<PideProcedimiento | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    if (!tipo) { setProc(null); return; }
    let vivo = true;
    const n = Number(anio.trim());
    const valido = /^\d{4}$/.test(anio.trim()) ? n : null;
    api.pideProcedimiento(ws.id, project, tipo, valido)
      .then((r) => { if (vivo) { setProc(r); setError(''); } })
      .catch((e: unknown) => { if (vivo) { setProc(null); setError(e instanceof Error ? e.message : String(e)); } });
    return () => { vivo = false; };
  }, [ws.id, project, tipo, anio, recarga]);
  return { proc, error };
}
