/**
 * 086:RF-164 a RF-166: la tasa de crecimiento manual, opcional, de un alimentador o de un cliente fijo (usuario, 05-12:
 * «es una opción de manual, pero su flujo es usar los pronósticos que hizo el modelo elegido»). Vacía, va el modelo;
 * nada se rellena solo. Se guarda con la 031 (``RUTAS_POR_ANIO.tasas``); cambiarla no recalibra.
 */
import { useCallback, useEffect, useState } from 'react';
import { useApp } from '../../shared/context';
import { apiPorAnio, EVENTO_TASAS, fraccionAPct, pctAFraccion, SIN_TASAS, type TasasManuales } from './porAnio';

type Tipo = 'alimentadores' | 'clientes';

/** Las tasas del proyecto; las dos tablas se avisan por ``EVENTO_TASAS`` y releen. */
export function useTasas(project: string) {
  const { ws } = useApp();
  const [tasas, setTasas] = useState<TasasManuales>(SIN_TASAS);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const otra = () => setVersion((v) => v + 1);
    window.addEventListener(EVENTO_TASAS, otra);
    return () => window.removeEventListener(EVENTO_TASAS, otra);
  }, []);
  useEffect(() => {
    let vivo = true;
    if (!project) { setTasas(SIN_TASAS); return; }
    apiPorAnio.tasas(ws.id, project)
      .then((t) => { if (vivo) setTasas({ alimentadores: t.alimentadores ?? {}, clientes: t.clientes ?? {} }); })
      .catch(() => { if (vivo) setTasas(SIN_TASAS); });             // sin la 031, todo va con el modelo
    return () => { vivo = false; };
  }, [ws.id, project, version]);
  /** Guarda (o borra con ``null``) y devuelve el motivo si el servidor la rechaza, o '' si quedó. */
  const guardar = useCallback(async (tipo: Tipo, clave: string, valor: number | null): Promise<string> => {
    try {
      await apiPorAnio.guardarTasas(ws.id, project, { [tipo]: { [clave]: valor } });
    } catch (e) {
      return (e as Error).message;
    }
    window.dispatchEvent(new Event(EVENTO_TASAS));
    return '';
  }, [ws.id, project]);
  return { tasas, guardar, version };
}

/** El campo de una fila: vacío y discreto; resaltado solo como sugerencia; con «manual» y «Modelo» si hay tasa. */
export function CampoTasa({ tipo, clave, tasa, sugerir, motivo, guardar, disabled }: {
  tipo: Tipo; clave: string; tasa: number | undefined; sugerir?: boolean; motivo?: string | null;
  guardar: (tipo: Tipo, clave: string, valor: number | null) => Promise<string>; disabled?: boolean;
}) {
  const [texto, setTexto] = useState(fraccionAPct(tasa));
  const [error, setError] = useState('');
  useEffect(() => { setTexto(fraccionAPct(tasa)); setError(''); }, [tasa]);
  const manual = tasa != null;
  const enviar = async (valor: number | null) => {
    if (Number.isNaN(valor)) { setError('Escriba un número en %.'); return; }
    if (valor === (tasa ?? null)) return;
    setError(await guardar(tipo, clave, valor));
  };
  return (
    <span className={`tasa-manual${sugerir && !manual ? ' sugerida' : ''}`}>
      <input size={5} style={sugerir && !manual ? { background: 'var(--warn-soft)', borderColor: 'var(--warn)' } : undefined} inputMode="decimal" value={texto} disabled={disabled}
        aria-label={`Tasa manual de ${clave} (%)`} aria-invalid={error ? true : undefined}
        placeholder={sugerir && !manual ? '%' : ''}
        title={sugerir && !manual ? (motivo || 'Sin histórico sólido: puede fijar la tasa a mano') : 'Opcional: vacía, va el modelo'}
        onChange={(e) => setTexto(e.target.value)}
        onBlur={() => void enviar(pctAFraccion(texto))}
        onKeyDown={(e) => { if (e.key === 'Enter') void enviar(pctAFraccion(texto)); }} />
      {manual && <> <span className="badge warn">manual</span>
        <button className="btn btn-sm btn-ghost" disabled={disabled} onClick={() => void enviar(null)}
          title="Borra la tasa manual">Modelo</button></>}
      {sugerir && !manual && motivo && <small className="muted"> {motivo}</small>}
      {error && <small className="alert-error small" role="alert"> {error}</small>}
    </span>
  );
}
