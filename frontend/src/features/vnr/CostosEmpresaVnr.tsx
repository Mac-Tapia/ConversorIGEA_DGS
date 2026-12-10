import { useEffect, useState } from 'react';
import { vnr, type CostoEmpresa, type SinCostoSicodi } from '../../api/vnr';
import { useApp } from '../../shared/context';

const clave = (p: { codigo: string; tension: string; secundario: string; sector: string }) =>
  `${p.codigo}|${p.tension}|${p.secundario}|${p.sector}`;

/**
 * 108:RF-158 y RF-159: las partidas que el SICODI vigente no costea, con la casilla para cargar su costo y su sustento
 * (órdenes de compra, contratos, facturas o estudios; Guía RCD 232-2017, art. 16.3). El servidor valida; el estudio
 * siguiente las valoriza con ese costo, anotado.
 */
export function CostosEmpresaVnr({ partidas, moneda, ocupado }: { partidas: SinCostoSicodi[]; moneda?: string | null;
  ocupado: boolean }) {
  const { ws, run } = useApp();
  const [cargados, setCargados] = useState<Record<string, CostoEmpresa>>({});
  const [borrador, setBorrador] = useState<Record<string, { costo: string; fuente: string }>>({});
  const [guardando, setGuardando] = useState(false);

  useEffect(() => {
    void vnr.costosEmpresa(ws.id)
      .then((r) => setCargados(Object.fromEntries(r.costos.map((c) => [clave(c), c]))))
      .catch(() => setCargados({}));
  }, [ws.id]);

  const editar = (k: string, campo: 'costo' | 'fuente', valor: string) =>
    setBorrador((b) => ({ ...b, [k]: { costo: b[k]?.costo ?? '', fuente: b[k]?.fuente ?? '', [campo]: valor } }));
  const nuevos = partidas.flatMap((p) => {
    const b = borrador[clave(p)];
    return b && (b.costo.trim() || b.fuente.trim())
      ? [{ codigo: p.codigo, tension: p.tension, secundario: p.secundario, sector: p.sector,
        costo: Number(b.costo.replace(',', '.')), fuente: b.fuente.trim() }]
      : [];
  });
  const guardar = async () => {
    setGuardando(true);
    const r = await run(() => vnr.cargarCostosEmpresa(ws.id, nuevos));
    setGuardando(false);
    if (r) {
      setCargados(Object.fromEntries(r.costos.map((c) => [clave(c), c])));
      setBorrador({});
    }
  };

  return (
    <details open>
      <summary>Sin costo en el SICODI vigente ({partidas.length})</summary>
      <p className="muted">
        Se miden y no tienen valor. Cargue el costo de la empresa con su sustento (art. 16.3) y vuelva a calcular.
      </p>
      <div className="table-wrap table-short" role="region" aria-label="Partidas sin costo en el SICODI" tabIndex={0}>
        <table className="table">
          <thead>
            <tr><th>Código</th><th>Clave</th><th>Cantidad</th><th>Costo ({moneda || 'moneda del SICODI'})</th>
              <th>Sustento</th></tr>
          </thead>
          <tbody>
            {partidas.map((p) => {
              const k = clave(p);
              const c = cargados[k];
              return (
                <tr key={k} title={p.motivo}>
                  <td>{p.codigo}</td>
                  <td>{p.tension}/{p.secundario}/{p.sector}</td>
                  <td>{p.cantidad.toLocaleString('es-PE', { maximumFractionDigits: 3 })}</td>
                  <td>
                    <input type="number" min="0" step="any" aria-label={`Costo de ${p.codigo}`} disabled={ocupado}
                      placeholder={c ? String(c.costo) : ''} value={borrador[k]?.costo ?? ''}
                      onChange={(e) => editar(k, 'costo', e.target.value)} />
                  </td>
                  <td>
                    <input aria-label={`Sustento de ${p.codigo}`} disabled={ocupado}
                      placeholder={c ? c.fuente : 'factura, orden de compra…'} value={borrador[k]?.fuente ?? ''}
                      onChange={(e) => editar(k, 'fuente', e.target.value)} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="row">
        <button className="btn" onClick={() => void guardar()} disabled={ocupado || guardando || nuevos.length === 0}>
          {guardando ? 'Guardando…' : 'Guardar costos'}
        </button>
      </div>
    </details>
  );
}
