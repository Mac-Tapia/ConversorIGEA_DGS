import { useEffect, useState } from 'react';
import { cuenta, plural } from '../../shared/formato';
import { api, type CriterioPerfil, type PerfilEstado } from '../../api/client';
import { useApp } from '../../shared/context';

/** Lo escrito en la casilla: un número con coma o punto, una lista u objeto JSON, o el texto tal cual. */
function leerValor(texto: string): unknown {
  const t = texto.trim();
  const numero = t.replace(/^(-?\d+),(\d+)$/, '$1.$2');
  try {
    return JSON.parse(numero);
  } catch {
    return t;
  }
}

export function textoDeValor(valor: unknown): string {
  if (valor === null || valor === undefined) return '';
  return typeof valor === 'string' ? valor : JSON.stringify(valor);
}

/**
 * 086:RF-181: el perfil propio con los criterios editados. Solo cambia la clave tocada: el resto de su sección se sigue
 * heredando (el servidor completa la sección clave a clave). Una casilla vacía quita la clave del perfil propio.
 */
export function perfilConCriterios(
  propio: Record<string, unknown>, cambios: Record<string, string>,
): Record<string, unknown> {
  const salida: Record<string, unknown> = JSON.parse(JSON.stringify(propio ?? {}));
  for (const [clave, texto] of Object.entries(cambios)) {
    const [seccion, nombre] = clave.split('.');
    const previa = salida[seccion];
    const nueva: Record<string, unknown> = previa && typeof previa === 'object' && !Array.isArray(previa)
      ? { ...(previa as Record<string, unknown>) } : {};
    if (texto.trim() === '') delete nueva[nombre];
    else nueva[nombre] = leerValor(texto);
    if (Object.keys(nueva).length) salida[seccion] = nueva;
    else delete salida[seccion];
  }
  return salida;
}

const ORIGEN: Record<CriterioPerfil['origen'], string> = {
  perfil: 'del perfil', norma: 'de la norma', falta: 'falta',
};

/**
 * 086:RF-59: un perfil guardado vuelve a leer el estado del servidor, que es de donde el resto de la página lee el
 * perfil. rc5 (2026-11-12): tras «Cargar perfil», el CRS de origen seguía diciendo «Sin perfil de empresa…» hasta
 * recargar, aunque la conversión ya usaba el CRS del perfil. Un perfil rechazado no cambia nada que releer.
 */
export async function guardarPerfil(
  guardar: () => Promise<PerfilEstado | undefined>, ponerAlDia: () => void,
): Promise<PerfilEstado | undefined> {
  const r = await guardar();
  if (r) ponerAlDia();
  return r;
}

/**
 * 086:RF-56: el perfil de la empresa se carga desde la web, no a mano en la carpeta de datos.
 * Se valida antes de guardar (como «validar-perfil»): con errores no se toca el que hay.
 */
export function PerfilEmpresa() {
  const { run, refreshHealth } = useApp();
  const [estado, setEstado] = useState<PerfilEstado | null>(null);
  const [perfil, setPerfil] = useState<File | null>(null);
  const [estructura, setEstructura] = useState<File | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [cambios, setCambios] = useState<Record<string, string>>({});

  useEffect(() => {
    void run(() => api.perfilEstado()).then((r) => r && setEstado(r));
  }, [run]);

  const guardar = async () => {
    if (!perfil) return;
    setOcupado(true);
    const r = await guardarPerfil(() => run(() => api.perfilGuardar(perfil, estructura)), refreshHealth);
    setOcupado(false);
    if (r) {
      setEstado(r);
      setPerfil(null);
      setEstructura(null);
    }
  };

  // 086:RF-181: los criterios editados se suben como un perfil más, con la misma validación que «Cargar perfil».
  const guardarCriterios = async () => {
    if (!estado || !Object.keys(cambios).length) return;
    const datos = perfilConCriterios(estado.propio ?? {}, cambios);
    const fichero = new File([JSON.stringify(datos, null, 2)], 'perfil_empresa.json', { type: 'application/json' });
    setOcupado(true);
    const r = await guardarPerfil(() => run(() => api.perfilGuardar(fichero, null)), refreshHealth);
    setOcupado(false);
    if (r) {
      setEstado(r);
      setCambios({});
    }
  };

  const necesarias = estado?.faltan.filter((f) => !f.opcional) ?? [];
  return (
    <section className="card">
      <header className="card-head"><h2>Perfil de la empresa</h2></header>
      <p className="muted">
        Las convenciones de su empresa: sistema de coordenadas, bancos por tensión, fichas propias, estructura de
        zonales y SET, informes. Se comprueba antes de guardar; si tiene errores, se queda el que hay.
      </p>
      {estado && (
        <p>
          {estado.existe ? <>Perfil activo en <code>{estado.ruta}</code>.</> : <>Todavía no hay perfil: el programa no supone nada.</>}
          {estado.errores.length > 0 && (
            <small className="alert alert-error">Errores: {estado.errores.join('; ')}</small>
          )}
        </p>
      )}
      <div className="options-grid">
        <label className="field">
          <span>Perfil (JSON)</span>
          <input type="file" accept=".json,application/json" disabled={ocupado}
            onChange={(e) => setPerfil(e.target.files?.[0] ?? null)} />
        </label>
        <label className="field">
          <span>Estructura de la empresa (JSON, si el perfil la nombra)</span>
          <input type="file" accept=".json,application/json" disabled={ocupado}
            onChange={(e) => setEstructura(e.target.files?.[0] ?? null)} />
        </label>
      </div>
      <button className="btn" disabled={!perfil || ocupado} onClick={() => void guardar()}>
        {ocupado ? 'Comprobando…' : 'Cargar perfil'}
      </button>
      {estado?.criterios && estado.criterios.length > 0 && (
        <details>
          <summary>Criterios de planeamiento</summary>
          <p className="muted">
            Lo de la norma se usa si el perfil no lo da; lo que falta detiene el estudio que lo necesita.
          </p>
          <div className="table-wrap"><table className="table">
            <thead><tr><th>Clave</th><th>Valor</th><th>Origen</th><th>Referencia</th></tr></thead>
            <tbody>
              {estado.criterios.map((c) => (
                <tr key={c.clave}>
                  <td><code>{c.clave}</code><br /><small>{c.funcion}</small></td>
                  <td>
                    <input aria-label={c.clave} disabled={ocupado}
                      value={cambios[c.clave] ?? (c.origen === 'perfil' ? textoDeValor(c.valor) : '')}
                      placeholder={c.origen === 'norma' ? textoDeValor(c.valor) : ''}
                      onChange={(e) => setCambios({ ...cambios, [c.clave]: e.target.value })} />
                  </td>
                  <td>{ORIGEN[c.origen]}{c.cita && <><br /><small>{c.cita}</small></>}</td>
                  <td>{textoDeValor(c.referencia)}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
          <button className="btn" disabled={!Object.keys(cambios).length || ocupado} onClick={() => void guardarCriterios()}>
            {ocupado ? 'Comprobando…' : 'Guardar criterios'}
          </button>
        </details>
      )}
      {necesarias.length > 0 && (
        <details>
          <summary>{plural(necesarias.length, 'Falta', 'Faltan')} {cuenta(necesarias.length, 'dato', 'datos')} que conviene dar</summary>
          <ul>
            {necesarias.map((f) => <li key={f.clave}><code>{f.clave}</code>: {f.funcion}. Sin él: {f.si_falta}</li>)}
          </ul>
        </details>
      )}
    </section>
  );
}
