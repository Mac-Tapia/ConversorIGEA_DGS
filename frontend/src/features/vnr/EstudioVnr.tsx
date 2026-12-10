import { useCallback, useEffect, useState } from 'react';
import { api } from '../../api/client';
import { vnr, type VnrEstudio, type VnrProcedimiento } from '../../api/vnr';
import { AvisosTrabajo } from '../../shared/AvisosTrabajo';
import { useApp } from '../../shared/context';
import { ElegirFuente } from '../../shared/ElegirFuente';
import { FileDrop, GuardarSalida } from '../../shared/ui';
import type { Fuente } from '../../api/fuentes';
import { CostosEmpresaVnr } from './CostosEmpresaVnr';

const TIPO = 'vnr_estudio';
const SECTORES: [string, string][] = [
  ['urbano_alta', 'Urbano de alta densidad (cap. 6)'],
  ['urbano_media_baja', 'Urbano de media y baja densidad (cap. 7)'],
  ['urbano_rural', 'Urbano-rural (cap. 8)'],
  ['rural_ser', 'Rural y SER (cap. 9)'],
];
const ESTADO: Record<string, string> = { hecho: 'Hecho', falta: 'Falta', hueco: 'Hueco', regulador: 'Osinergmin' };
const miles = (v?: number | null) => (v == null ? '—' : v.toLocaleString('es-PE', { maximumFractionDigits: 2 }));
type Dict = Record<string, unknown>;
const num = (v: unknown) => (typeof v === 'number' ? v : null);

/**
 * Pestaña «Estudio VNR» (108 T28 y T67): el VNR según la Guía (RCD 232-2017-OS/CD) con su secuencia y su estado
 * (108:RF-61), el año de remisión que fija el corte y el plazo (RF-62), lo que el espacio ya tiene sin pedirlo (RF-63)
 * y el resultado con los cuatro formatos, la validación, las altas y bajas, la comparación y la fuente del inventario.
 */
export function EstudioVnr() {
  const { ws, jobs, active, startJob, run } = useApp();
  const [estado, setEstado] = useState<VnrEstudio | null>(null);
  const [proc, setProc] = useState<VnrProcedimiento | null>(null);
  const [anioRemision, setAnioRemision] = useState(String(new Date().getFullYear()));
  const [canonical, setCanonical] = useState<File | null>(null);
  const [sicodi, setSicodi] = useState<Fuente | File | null>(null);
  const [sector, setSector] = useState('urbano_media_baja');
  const [sectorSicodi, setSectorSicodi] = useState('');
  const [moneda, setMoneda] = useState('');
  // 108:RF-63: la resolución se toma de la fuente registrada; un libro que se sube aquí no la trae, y el servidor la
  // exige (400 «Indique la resolución de los costos del SICODI que sube»). Sin este campo, subir un SICODI desde la
  // pestaña no podía calcular nunca (prueba en el navegador del 2026-12-09, 108 T67).
  const [resolucion, setResolucion] = useState('');

  const anio = Number(anioRemision);
  const anioValido = Number.isInteger(anio) && anio >= 1991 && anio <= 2200;
  const leer = useCallback(() => {
    void run(() => vnr.estado(ws.id)).then((e) => { if (e) setEstado(e); });
  }, [run, ws.id]);
  const terminado = Object.values(jobs)
    .filter((j) => j.kind === TIPO && j.workspace_id === ws.id && !['queued', 'running'].includes(j.status))
    .map((j) => j.id).pop();
  useEffect(leer, [leer, terminado]);
  useEffect(() => {
    if (!anioValido) return;
    void vnr.procedimiento(ws.id, anio).then((p) => {
      setProc(p);
      setMoneda((m) => m || p.moneda || '');
      const propios = p.sectores_inventario.filter((s) => p.sectores_sicodi.includes(s));
      setSectorSicodi((s) => s || (propios.length === 1 ? propios[0] : ''));
    }).catch(() => setProc(null));
  }, [ws.id, anio, anioValido, terminado]);

  const enCurso = Object.values(jobs).some((j) => j.kind === TIPO && j.workspace_id === ws.id
    && ['queued', 'running'].includes(j.status));
  const ocupado = Boolean(active.planeamiento);
  const conRed = Boolean(canonical || proc?.red?.disponible);
  const conSicodi = Boolean(sicodi || proc?.sicodi);
  const opciones = proc?.sectores_sicodi.length ? proc.sectores_sicodi : proc?.sectores_inventario ?? [];
  const subido = sicodi instanceof File;
  const listo = conRed && conSicodi && anioValido && Boolean(moneda.trim()) && (!subido || Boolean(resolucion.trim()));
  const lanzar = () => listo && startJob(() => vnr.lanzar(ws.id, {
    sector, anio_remision: anio, sector_sicodi: sectorSicodi || undefined, moneda: moneda.trim(), canonical,
    resolucion: subido ? resolucion.trim() : undefined, sicodi: subido ? sicodi : sicodi?.id }));
  const r = estado && estado.libro ? estado : null;
  const cal = proc?.calendario;
  const expediente = proc?.red?.expediente as Dict | null | undefined;
  const fuente = r?.fuente_inventario as Dict | null | undefined;
  const incidencias = num((r?.validacion as Dict | null | undefined)?.incidencias);
  const ab = r?.altas_bajas as Dict | null | undefined;
  const comp = r?.comparacion_vigente as Dict | null | undefined;

  return (
    <div className="estudio-vnr">
      <AvisosTrabajo paso="vnr" />
      {proc && (
        <ol className="pasos-guia" aria-label="Secuencia de la Guía del VNR">
          {proc.secuencia.map((p) => (
            <li key={p.orden} data-estado={p.estado} title={p.detalle}>
              <span>{p.paso}</span> <small className="muted">{p.citas.join(', ')}</small>{' '}
              <strong>{ESTADO[p.estado] ?? p.estado}</strong>
            </li>
          ))}
        </ol>
      )}
      <div className="form-grid">
        <label className="field">
          <span>Año de remisión</span>
          <input type="number" value={anioRemision} disabled={ocupado} onChange={(e) => setAnioRemision(e.target.value)} />
          {cal && <small className="muted">Corte {String(cal.corte)} · plazo {String(cal.limite)}</small>}
        </label>
        <div className="field">
          <span>Inventario VNR-GIS</span>
          {expediente
            ? <p className="muted">Expediente completo ({miles(num(expediente.elementos))} elementos)</p>
            : Boolean(proc?.red?.disponible) && !canonical && <p className="muted">Red del espacio ({String(proc?.red?.alimentadores ?? 0)} alimentadores)</p>}
          <FileDrop entrada="vnr-inventario" compact accept=".json" disabled={ocupado}
            onFiles={(f) => setCanonical(f[0] ?? null)}>{canonical ? canonical.name : 'Otro canonical.json'}</FileDrop>
        </div>
        <ElegirFuente clase="sicodi" etiqueta="SICODI" accept=".xlsx,.xlsm,.xls,.xlsb,.zip"
          disabled={ocupado} onElegir={setSicodi} />
        {proc?.sicodi && !sicodi && <small className="muted">{proc.sicodi.nombre as string} · {String(proc.sicodi.resolucion ?? 'sin resolución')}</small>}
        {subido && (
          <label className="field">
            <span>Resolución del SICODI</span>
            <input value={resolucion} placeholder="La que aprueba sus costos" disabled={ocupado}
              onChange={(e) => setResolucion(e.target.value)} />
          </label>
        )}
        <label className="field">
          <span>Sector típico (Guía)</span>
          <select value={sector} disabled={ocupado} onChange={(e) => setSector(e.target.value)}>
            {SECTORES.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
          </select>
        </label>
        <label className="field">
          <span>Sector del SICODI</span>
          <select value={sectorSicodi} disabled={ocupado} onChange={(e) => setSectorSicodi(e.target.value)}>
            <option value="">El del inventario</option>
            {opciones.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
        </label>
        <label className="field">
          <span>Moneda</span>
          <input value={moneda} placeholder="USD o PEN" disabled={ocupado} onChange={(e) => setMoneda(e.target.value)} />
        </label>
      </div>
      <div className="row">
        <button className="btn btn-primary" onClick={lanzar} disabled={ocupado || !listo}>
          {enCurso ? 'Calculando…' : 'Calcular el VNR'}
        </button>
        {ocupado && !enCurso && <small className="muted">Hay otro trabajo del motor en curso.</small>}
      </div>
      {r && (
        <section className="resultado-vnr" aria-label="Resultado del estudio VNR">
          <p>
            <strong>VNR {r.completo ? '' : r.vnr_total_declarado ? '(con partidas sin costo en el SICODI) '
              : '(incompleto) '}</strong>
            {miles(r.vnr_total ?? r.vnr_ie)} {r.moneda} · sector {r.sector_sicodi}
            {r.calendario && <> · al {String(r.calendario.corte)}</>}
          </p>
          {fuente && <p className="muted">Inventario: {String(fuente.origen)}{fuente.via ? ` (${String(fuente.via)})` : ''}</p>}
          <GuardarSalida url={api.fileUrl(ws.id, r.libro!, true)} nombre="formatos_vnr.xlsx" rel={r.libro!} />
          {r.formatos && <p className="muted">Formatos: {Object.keys(r.formatos).join(', ')}</p>}
          {incidencias != null && <p className="muted">Validación previa: {incidencias} incidencias</p>}
          {ab && (ab.error
            ? <p className="muted">Altas y bajas: {String(ab.error)}</p>
            : <p className="muted">Altas {String(ab.altas)} · bajas {String(ab.bajas)} · modificadas {String(ab.modificadas)}</p>)}
          {r.libro_altas_bajas && <GuardarSalida url={api.fileUrl(ws.id, r.libro_altas_bajas, true)}
            nombre="altas_bajas_vnr.xlsx" rel={r.libro_altas_bajas} />}
          {comp && <p className="muted">{String(comp.resumen ?? comp.aviso ?? '')}</p>}
          {(r.sistemas?.length ?? 0) > 0 && (
            <div className="table-wrap table-short" role="region" aria-label="VNR por sistema" tabIndex={0}>
            <table className="table">
              <thead><tr><th>Sistema</th><th>Sector</th><th>VNR</th></tr></thead>
              <tbody>
                {r.sistemas!.map((s) => (
                  <tr key={String(s.sistema)}>
                    <td>{String(s.nombre || s.sistema)}</td>
                    <td>{String(s.sector_guia ?? '')}</td>
                    <td>{miles((s.completo ? s.vnr_total : s.vnr_ie) as number | null | undefined)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          )}
          {r.mapa && <GuardarSalida url={api.fileUrl(ws.id, r.mapa, true)} nombre="mapa_densidad.geojson" rel={r.mapa} />}
          {r.anexo4 && <GuardarSalida url={api.fileUrl(ws.id, r.anexo4, true)} nombre="anexo4_adaptadas.json"
            rel={r.anexo4} />}
          {(r.sin_costo_sicodi?.length ?? 0) > 0 && (
            <CostosEmpresaVnr partidas={r.sin_costo_sicodi ?? []} moneda={r.moneda}
              ocupado={ocupado} />
          )}
          {(r.partidas_sin_costo?.length ?? 0) + (r.huecos?.length ?? 0) > 0 && (
            <details>
              <summary>Huecos ({(r.partidas_sin_costo?.length ?? 0) + (r.huecos?.length ?? 0)})</summary>
              <ul>{[...(r.partidas_sin_costo ?? []), ...(r.huecos ?? [])].map((h) => <li key={h}>{h}</li>)}</ul>
            </details>
          )}
        </section>
      )}
      {estado && !r && <p className="muted">Aún no hay un estudio VNR en este espacio.</p>}
    </div>
  );
}
