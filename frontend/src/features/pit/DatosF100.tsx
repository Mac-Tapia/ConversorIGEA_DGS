import { useCallback, useEffect, useState } from 'react';
import { fuentes } from '../../api/fuentes';
import { pitF100, type EstadoF100, type HojaF100 } from '../../api/pitF100';
import { useApp } from '../../shared/context';
import { FileDrop } from '../../shared/ui';

/** 107:RF-226: el estado de cada hoja de entrada como lo lee el operador. */
const ESTADO_HOJA: Record<string, string> = {
  actualizada: 'Actualizada', sin_fuente: 'Sin fuente', sin_cambios: 'Sin cambios',
  publicada: 'Publicada',
};
export const LIBROS_F100 = '.xlsx,.xlsm,.xls,.xlsb';

const dos = (n: number) => String(n).padStart(2, '0');
/**
 * La fecha en la hora del equipo. El servidor la da con su zona (UTC): cortarla tal cual enseñaba «2026-12-10 02:24» a
 * una subida hecha a las 21:24 del 09-12 (recorrido de la T111). Sin zona, ya es la hora local y se corta.
 */
export const fecha = (iso?: string | null) => {
  if (!iso) return '';
  if (!/(Z|[+-]\d{2}:?\d{2})$/.test(iso)) return iso.slice(0, 16).replace('T', ' ');
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 16).replace('T', ' ');
  return `${d.getFullYear()}-${dos(d.getMonth() + 1)}-${dos(d.getDate())} ${dos(d.getHours())}:${dos(d.getMinutes())}`;
};

/** 107:RF-226: una hoja con su estado y, si dejó huecos, cuántas celdas y por qué. */
function FilaHoja({ h }: { h: HojaF100 }) {
  const celdas = (h.huecos ?? []).reduce((n, x) => n + x.celdas, 0);
  return (
    <tr>
      <td>{h.hoja}</td>
      <td className={h.estado === 'sin_fuente' ? 'text-warn' : undefined}>{ESTADO_HOJA[h.estado] ?? h.estado}</td>
      <td className="muted small">{celdas ? <span title={h.motivo}>{celdas} vacías</span> : ''}</td>
    </tr>
  );
}

/** Una columna de «Registros» del informe de la construcción (107:RF-231). */
interface ColumnaRegistros {
  letra: string; cabecera: string; origen?: string; motivo?: string;
  medidores?: string[]; alimentadores?: string[];
}

/**
 * 107:RF-231 y RF-232: de dónde sale cada barra de «Registros». Una barra que el formato no distingue (dos barras de la
 * misma tensión en una SET) pide sus medidores; lo declarado se guarda y relanza el libro.
 */
function TablaRegistros({ columnas, declaradas, enCurso, declarar }: {
  columnas: ColumnaRegistros[]; declaradas: Record<string, string[]>; enCurso: boolean;
  declarar?: (letra: string, medidores: string[]) => void;
}) {
  const [texto, setTexto] = useState<Record<string, string>>({});
  const kwh = columnas.filter((c) => /kwh/i.test(c.cabecera) && !/kvarh/i.test(c.cabecera));
  const pide = (c: ColumnaRegistros) => !!declaradas[c.letra] || /declárelo/.test(c.motivo ?? '');
  return (
    <details>
      <summary>Registros por barra ({kwh.filter((c) => c.origen).length}/{kwh.length})</summary>
      <table className="small" aria-label="Registros por barra">
        <tbody>
          {kwh.map((c) => (
            <tr key={c.letra}>
              <td>{c.letra}</td>
              <td>{c.cabecera.replace(/\s*\|\s*kWh$/i, '')}</td>
              <td className={c.origen ? undefined : 'text-warn'} title={c.motivo ?? ''}>
                {c.origen ? `${c.origen} · ${(c.medidores?.length ? c.medidores : c.alimentadores ?? []).join('+')}`
                  : 'Vacía'}
              </td>
              <td>
                {declarar && pide(c) && (
                  <span className="row">
                    <input aria-label={`Medidores de ${c.letra}`} placeholder="Medidor"
                      value={texto[c.letra] ?? (declaradas[c.letra] ?? []).join(', ')} disabled={enCurso}
                      onChange={(e) => setTexto({ ...texto, [c.letra]: e.target.value })} />
                    <button className="btn" disabled={enCurso}
                      onClick={() => declarar(c.letra, (texto[c.letra] ?? '').split(/[,;\s]+/).filter(Boolean))}>
                      Declarar
                    </button>
                  </span>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

type CambiosMetodo = Parameters<typeof pitF100.metodo>[1];

/** 107:RF-236 y RF-229: la muestra de los modelos del F-107 y la máxima del SEIN; se guardan al salir del campo. */
function AjustesMetodo({ estado, enCurso, guardar }: {
  estado: EstadoF100 | null; enCurso: boolean; guardar: (c: CambiosMetodo) => void;
}) {
  const [desde, setDesde] = useState('');
  const [hasta, setHasta] = useState('');
  const [sein, setSein] = useState('');
  const muestra = estado?.f107_muestra ?? {};
  useEffect(() => {
    setDesde(muestra.desde ? String(muestra.desde) : '');
    setHasta(muestra.hasta ? String(muestra.hasta) : '');
  }, [muestra.desde, muestra.hasta]);
  useEffect(() => { setSein(estado?.sein_maxima ?? ''); }, [estado?.sein_maxima]);
  const anio = (v: string) => (v.trim() ? Number(v) : null);
  const fijarMuestra = () => guardar({ f107_muestra: { desde: anio(desde), hasta: anio(hasta) } });
  return (
    <div className="row">
      <label className="field">
        <span>Muestra del F-107</span>
        <span className="row">
          <input value={desde} inputMode="numeric" placeholder="Desde" aria-label="Muestra del F-107 desde"
            onChange={(e) => setDesde(e.target.value)} onBlur={fijarMuestra} disabled={enCurso} />
          <input value={hasta} inputMode="numeric" placeholder="Hasta" aria-label="Muestra del F-107 hasta"
            onChange={(e) => setHasta(e.target.value)} onBlur={fijarMuestra} disabled={enCurso} />
        </span>
      </label>
      <label className="field">
        <span>Máxima del SEIN</span>
        <input value={sein} placeholder="AAAA-MM-DD HH:MM" aria-label="Máxima del SEIN"
          onChange={(e) => setSein(e.target.value)} onBlur={() => guardar({ sein_maxima: sein.trim() || null })}
          disabled={enCurso} />
      </label>
    </div>
  );
}

/** Lo que se sube para cada fuente: los libros de clientes y la medición van en un .zip; la proyección de la 031,
 * en su `tabla_n1.json`. */
const ACEPTA: Record<string, string> = {
  medicion: `${LIBROS_F100},.zip`, clientes: `${LIBROS_F100},.zip`, proyeccion: `${LIBROS_F100},.json`,
};

export interface VistaF100Props {
  estado: EstadoF100 | null;
  enCurso: boolean;
  anio: string;
  setAnio: (v: string) => void;
  subir: (clase: string, f?: File) => void;
  fijarAnio: () => void;
  reconstruir: () => void;
  libroUrl: string;
  declarar?: (letra: string, medidores: string[]) => void;
  metodo?: (cambios: CambiosMetodo) => void;
}

/**
 * 107:RF-226: lo que se ve, sin estado propio (así se prueba sin servidor). Una fila por fuente: cargada (fichero,
 * fecha, huella y, si viene de otro módulo, de cuál) o «Falta»; el libro construido; las hojas con su estado.
 */
export function VistaF100({ estado, enCurso, anio, setAnio, subir, fijarAnio, reconstruir, libroUrl, declarar,
  metodo }: VistaF100Props) {
  const cierre = estado?.cierre;
  const hojas = estado?.hojas ?? [];
  return (
    <section className="datos-f100" aria-label="Datos de entrada del F-100">
      <h3>Datos de entrada del F-100</h3>
      <table className="small" aria-label="Fuentes del F-100">
        <tbody>
          {(estado?.fuentes ?? []).map((f) => (
            <tr key={f.clase}>
              <td>{f.rotulo}</td>
              <td className={f.cargada ? undefined : 'text-warn'}>
                {f.cargada ? (
                  <span title={f.huella ?? ''}>
                    {f.nombre} · {fecha(f.fecha)} · {f.huella?.slice(0, 8)}
                    {f.origen && f.origen !== f.clase ? ` · de «${f.origen}»` : ''}
                  </span>
                ) : 'Falta'}
              </td>
              <td>
                <FileDrop entrada={`f100-${f.clase}`} compact accept={ACEPTA[f.clase] ?? LIBROS_F100} disabled={enCurso}
                  onFiles={(fs) => subir(f.clase, fs[0])}>{f.cargada ? 'Reemplazar' : 'Subir'}</FileDrop>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row">
        <label className="field">
          <span>Año base</span>
          <input value={anio} inputMode="numeric" placeholder="El de la medición" aria-label="Año base"
            onChange={(e) => setAnio(e.target.value)} onBlur={fijarAnio} disabled={enCurso} />
        </label>
        <button className="btn" onClick={reconstruir} disabled={enCurso}>Reconstruir</button>
        {enCurso && <small className="muted">Actualizando el libro…</small>}
      </div>
      {metodo && <AjustesMetodo estado={estado} enCurso={enCurso} guardar={metodo} />}
      {estado?.motivo && <p className="alert alert-warn">{estado.motivo}</p>}
      {estado?.libro && (
        <p className="small">
          <a href={libroUrl} download>{estado.libro}</a>
          {' · '}{fecha(estado.construido)} · {estado.huella?.slice(0, 8)}
          {cierre && (cierre.completo ? ' · completo' : ` · ${cierre.celdas_sin_fuente} celdas sin fuente`)}
          {cierre?.celdas_publicadas ? ` · ${cierre.celdas_publicadas} ya publicadas` : ''}
        </p>
      )}
      {hojas.length > 0 && (
        <details>
          <summary>Hojas de entrada ({hojas.filter((h) => h.estado !== 'sin_fuente').length}/{hojas.length})</summary>
          <table className="small" aria-label="Hojas de entrada del F-100">
            <tbody>{hojas.map((h) => <FilaHoja key={h.hoja} h={h} />)}</tbody>
          </table>
        </details>
      )}
      {(estado?.registros ?? []).length > 0 && (
        <TablaRegistros columnas={(estado?.registros ?? []) as unknown as ColumnaRegistros[]}
          declaradas={estado?.declaradas ?? {}} enCurso={enCurso} declarar={declarar} />
      )}
    </section>
  );
}

/**
 * 107:RF-225 y RF-226: «Datos de entrada del F-100». Cada subida se registra en las fuentes de la empresa con la ruta
 * común, y el servidor reconstruye el libro solo; aquí solo se relee al terminar.
 */
export function DatosF100() {
  const { ws, jobs, run } = useApp();
  const [estado, setEstado] = useState<EstadoF100 | null>(null);
  const [anio, setAnio] = useState('');
  const leer = useCallback(() => {
    void run(() => pitF100.estado(ws.id)).then((r) => { if (r) setEstado(r); });
  }, [run, ws.id]);
  const propios = Object.values(jobs).filter((j) => j.kind === 'pit_f100' && j.workspace_id === ws.id);
  const enCurso = propios.some((j) => ['queued', 'running'].includes(j.status));
  const terminados = propios.filter((j) => !['queued', 'running'].includes(j.status)).length;
  useEffect(leer, [leer, terminados]);
  useEffect(() => { if (estado?.anio_base) setAnio(String(estado.anio_base)); }, [estado?.anio_base]);

  return (
    <VistaF100
      estado={estado} enCurso={enCurso} anio={anio} setAnio={setAnio} libroUrl={pitF100.libroUrl(ws.id)}
      subir={(clase, f) => { if (f) void run(async () => { await fuentes.subir(ws.id, clase, f); leer(); }); }}
      fijarAnio={() => { void run(async () => { await pitF100.ajustes(ws.id, anio.trim() ? Number(anio) : null); leer(); }); }}
      reconstruir={() => { void run(async () => { await pitF100.construir(ws.id, true); leer(); }); }}
      metodo={(cambios) => { void run(async () => { await pitF100.metodo(ws.id, cambios); leer(); }); }}
      declarar={(letra, medidores) => {
        void run(async () => {
          await pitF100.declarar(ws.id, { ...(estado?.declaradas ?? {}), [letra]: medidores }); leer();
        });
      }}
    />
  );
}
