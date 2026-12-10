import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import { pit, type EstadoPfd, type PasoPfd, type PfdCargado } from '../../api/pit';
import { useApp } from '../../shared/context';
import { FileDrop, GuardarSalida } from '../../shared/ui';

const ESTADO_PASO: Record<PasoPfd['estado'], string> = { hecho: 'Hecho', listo: 'Listo', falta: 'Falta', espera: 'Espera' };
/** 107:RF-178: cada grupo de barras del F-121 como lo lee el ingeniero. */
const GRUPO: Record<string, string> = {
  carga: 'En una carga', reparto: 'Partida', otro_valor: 'Otro valor', fuera: 'Fuera del área', sin_carga: 'Sin carga',
};
const DESCARGA: Record<string, string> = {
  json: 'Análisis (JSON)', xlsx: 'Análisis (Excel)', resultado_json: 'Diferencias (JSON)',
  resultado_xlsx: 'Diferencias (Excel)', pfd: '.pfd construido',
};
const nombre = (rel: string) => rel.split('/').pop() ?? rel;

/** 107:RF-172: los pasos de la Norma Tarifas con su numeral y su estado en el flujo del .pfd. */
export function PasosDelPfd({ pasos }: { pasos: PasoPfd[] }) {
  if (!pasos.length) return null;
  return (
    <ol className="small" aria-label="Pasos del .pfd">
      {pasos.map((p) => (
        <li key={p.id}>
          <strong>{p.nombre}</strong> <span className="muted">num. {p.numeral}</span>{' '}
          <span className={`chip chip-${p.estado}`}>{ESTADO_PASO[p.estado]}</span> <span className="muted">{p.motivo ?? p.que}</span>
        </li>
      ))}
    </ol>
  );
}

/** 107:RF-183, RF-188, RF-189: el resumen del análisis y el de la construcción, con sus descargas. */
export function ResultadosPfd({ estado, wsId }: { estado: EstadoPfd; wsId: string }) {
  const a = estado.analisis;
  const c = estado.construccion;
  return (
    <>
      {a && (
        <section aria-label="Análisis del .pfd">
          <p><strong>{a.proyecto}</strong> · {a.recuento.casos} casos · {a.recuento.escenarios} escenarios ·{' '}
            {a.recuento.variaciones} variaciones ({a.reprogramadas} reprogramadas)</p>
          <p className="small">F-121 en: {a.carpetas_con_f121.join(', ') || '—'} · redes del área:{' '}
            {a.redes_area.join(', ') || '—'}</p>
          <p className="small">{a.barras} barras: {Object.entries(a.grupos)
            .map(([g, n]) => `${GRUPO[g] ?? g} ${n}`).join(' · ')}</p>
          {a.huecos.length > 0 && (
            <details className="small">
              <summary>Barras que no cuadran ({a.huecos.length})</summary>
              <ul>{a.huecos.map((h, i) => <li key={i}>{h.barra ? `${h.barra}: ` : ''}{h.causa}</li>)}</ul>
            </details>
          )}
        </section>
      )}
      {c && (
        <section aria-label="Construcción del .pfd">
          <p className={c.misma ? 'alert alert-ok' : 'alert alert-warn'}>
            {c.misma ? 'Igual al original' : `${c.diferencias} diferencias con el original`}
            {c.cargas_comparadas ? ` · cargas iguales ${c.cargas_iguales} de ${c.cargas_comparadas}` : ''}
          </p>
          {c.por_tipo && Object.keys(c.por_tipo).length > 0 && (
            <p className="small">{Object.entries(c.por_tipo).map(([t, n]) => `${t} ${n}`).join(' · ')}</p>
          )}
          {c.error && <p className="alert alert-error">{c.error}</p>}
        </section>
      )}
      {Object.entries(estado.descargas).map(([k, rel]) => (
        <GuardarSalida key={k} url={api.fileUrl(wsId, rel, true)} nombre={DESCARGA[k] ?? nombre(rel)} rel={rel} />
      ))}
    </>
  );
}

/**
 * El .pfd del PIT en la pestaña «Estudio PIT» (107:RF-161 a RF-189): cargar el vigente (subido o por su ruta) con su
 * periodo, o elegir uno ya importado en la carpeta del PIT; el F-100 del espacio con su periodo; analizarlo frente a su
 * F-121; construir sobre una copia (del propio vigente sin sus obras del periodo, o del .pfd anterior) y compararlo.
 */
export function PfdPit({ area }: { area: string }) {
  const { ws, jobs, active, startJob, run } = useApp();
  const [estado, setEstado] = useState<EstadoPfd | null>(null);
  const [fichero, setFichero] = useState<File | null>(null);
  const [ruta, setRuta] = useState('');
  const [periodo, setPeriodo] = useState('');
  const [elegido, setElegido] = useState('');
  const [rol, setRol] = useState<'referencia' | 'base'>('referencia');
  const [sobreReferencia, setSobreReferencia] = useState(true);
  const ocupado = Boolean(active.planeamiento);
  const hechos = Object.values(jobs).filter((j) => j.kind === 'pit_pfd' && j.workspace_id === ws.id).length;

  useEffect(() => {
    void run(() => pit.pfd(ws.id)).then((r) => { if (r) setEstado(r); });
  }, [run, ws.id, hechos]);

  const recargar = () => run(() => pit.pfd(ws.id)).then((r) => { if (r) setEstado(r); });
  const pedido = { workspace_id: ws.id, area, periodo: periodo || null };
  const cargar = () => run(async () => {
    const r = await pit.pfdCargar(ws.id, periodo, area, fichero ?? ruta.trim());
    await recargar();
    return r;
  });
  const elegir = () => run(async () => {
    const r = await pit.pfdElegir({ ...pedido, rol, proyecto: elegido });
    await recargar();
    return r;
  });
  const cargado: PfdCargado | undefined = estado?.ya_cargados.find((c) => c.proyecto === elegido);
  const listoCarga = Boolean(area && /^\d{4}-\d{4}$/.test(periodo) && (fichero || ruta.trim()));
  const listoAnalisis = Boolean(estado?.f100 && estado?.referencia && estado?.f121?.listo !== false);
  const listoConstruir = Boolean(estado?.analisis && (sobreReferencia || estado?.base));

  return (
    <section className="pfd-pit" aria-label="El .pfd del PIT">
      <h3>El .pfd del PIT</h3>
      {estado?.falta_carpeta && <p className="alert alert-warn">{estado.falta_carpeta}</p>}
      <div className="form-grid">
        <label className="field">
          <span>Periodo del .pfd</span>
          <input value={periodo} placeholder="AAAA-BBBB" disabled={ocupado} aria-invalid={Boolean(periodo) &&
            !/^\d{4}-\d{4}$/.test(periodo)} onChange={(e) => setPeriodo(e.target.value)} />
        </label>
        <FileDrop entrada="pit-pfd" compact accept=".pfd" onFiles={(f) => setFichero(f[0] ?? null)}>
          {fichero ? fichero.name : 'Archivo .pfd'}
        </FileDrop>
        <label className="field">
          <span>o su ruta</span>
          <input value={ruta} disabled={ocupado || Boolean(fichero)} onChange={(e) => setRuta(e.target.value)} />
        </label>
        <button className="btn" onClick={cargar} disabled={ocupado || !listoCarga}>Registrar el .pfd</button>
      </div>
      <div className="row">
        <button className="btn" onClick={() => startJob(() => pit.pfdReleer({ workspace_id: ws.id }))}
          disabled={ocupado || !estado?.carpeta}>Releer la carpeta</button>
        {(estado?.ya_cargados.length ?? 0) > 0 && (
          <>
            <select aria-label="Ya cargado" value={elegido} disabled={ocupado} onChange={(e) => setElegido(e.target.value)}>
              <option value="">Ya cargado…</option>
              {estado!.ya_cargados.map((c) => (
                <option key={c.proyecto} value={c.proyecto}>{c.proyecto}{c.periodo ? ` (${c.periodo})` : ''}</option>
              ))}
            </select>
            <select aria-label="Rol" value={rol} disabled={ocupado}
              onChange={(e) => setRol(e.target.value as 'referencia' | 'base')}>
              <option value="referencia">Vigente</option>
              <option value="base">Anterior</option>
            </select>
            <button className="btn" onClick={elegir}
              disabled={ocupado || !elegido || !(periodo || cargado?.periodo)}>Elegir</button>
          </>
        )}
      </div>
      <p className="small">
        Vigente: {estado?.referencia ? `${estado.referencia.proyecto} (${estado.referencia.periodo})` : '—'} ·
        Anterior: {estado?.base ? `${estado.base.proyecto} (${estado.base.periodo})` : '—'} ·
        F-100: {estado?.f100 ? `${estado.f100.nombre}${estado.f100.periodo ? ` (${estado.f100.periodo})` : ''}` : '—'}
      </p>
      {estado?.aviso_periodo && (
        <p className="alert alert-warn small">{estado.aviso_periodo.aviso} ({estado.aviso_periodo.cita})</p>
      )}
      {estado?.f100 && estado.f121 && !estado.f121.listo && (
        <p className="alert alert-warn small">{estado.f121.motivo}</p>
      )}
      <PasosDelPfd pasos={estado?.pasos ?? []} />
      <div className="row">
        <button className="btn" disabled={ocupado || !listoAnalisis}
          onClick={() => startJob(() => pit.pfdAnalizar({ ...pedido, rol: 'referencia' }))}>Analizar con el F-100</button>
        <label className="chip">
          <input type="checkbox" checked={sobreReferencia} disabled={ocupado}
            onChange={(e) => setSobreReferencia(e.target.checked)} />
          Sobre el vigente
        </label>
        <button className="btn btn-primary" disabled={ocupado || !listoConstruir}
          onClick={() => startJob(() => pit.pfdConstruir({ ...pedido, rol: sobreReferencia ? 'referencia' : 'base',
            sobre_referencia: sobreReferencia }))}>Construir y comparar</button>
      </div>
      {estado && <ResultadosPfd estado={estado} wsId={ws.id} />}
    </section>
  );
}
