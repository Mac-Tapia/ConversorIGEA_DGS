import { fmtNum, cuenta, plural } from '../../shared/formato';
import { Ayuda } from '../../shared/ui';
import { useEffect, useMemo, useState } from 'react';
import { api } from '../../api/client';
import { useApp } from '../../shared/context';
import type {
  AjusteInforme, AjustePlan, AjusteResultado, BalanceCabecera, CambioEnLaRed, CentralTermica, ConductoresFicha,
  ConsumoDistinto, CriterioFijas, Job, MaximaCabecera, MaximaConCentral, SedSobrecargada, WorkspaceState,
} from '../../api/types';
import { CurvaCabecera } from './CurvaCabecera';
import { notaDeLaMedida, puEscrito, tensionesTocadas, tensionInicial, tensionValida } from './tensionFuente';
import { PerfilTension } from './PerfilTension';
import { AvisosAntesDeLanzar, VeredictoOraculo } from './BotonesOperador';
import { curvasEnMemoria } from './tablaMaxima';
import { AvisosPlegables } from '../../shared/AvisosPlegables';
import { tasaDeCrecimiento } from './operadorWeb';

const pct = (x: number | null | undefined) => (x == null ? '—' : `${x >= 0 ? '+' : ''}${fmtNum(x * 100, 2)} %`);


/**
 * Ajuste de las demandas de los alimentadores a su máxima de cabecera (spec 006, RF-23).
 *
 * Toma la máxima que se ve en la tabla de arriba y el proyecto del paso 1. Las SED con
 * clientes importantes llevan su P y Q; las demás se reparten por su potencia instalada y
 * suben con un mismo factor de escala hasta que la cabecera dé la máxima (spec 015,
 * RF-43, RF-44). Todo queda en el escenario de «Sin proyecto», sin variaciones. Con varios
 * alimentadores marcados se ajustan uno tras otro en un solo trabajo (spec 008, RF-12).
 */
/** 035:RF-21: n.º de la siguiente recalibración de esos alimentadores; 0 si aún no tienen calibración. */
export function numeroDeRecalibracion(calibraciones: WorkspaceState['calibraciones'], project: string,
  feeders: string[]): number {
  const hechas = Object.entries(calibraciones ?? {})
    .filter(([clave]) => clave.split('@')[0] === project.trim())
    .flatMap(([, porFeeder]) => feeders.filter((f) => porFeeder[f]).map((f) => porFeeder[f].recalibracion + 1));
  return hechas.length ? Math.max(...hechas) : 0;
}

export function AjusteCabecera({ project, maxima, feeders, desconectados, centrales = {}, criterioFijas = 'coincidente',
  criterioPorAlimentador = {}, aSuMaxima, faltaCruce = false }: {
  project: string; maxima: Job | undefined; feeders: string[]; desconectados: Set<string>;
  /** 039:RF-1: el criterio de las fijas elegido en la tabla cruzada (2.3). */
  criterioFijas?: CriterioFijas;
  /** 039:RF-8: el de los alimentadores marcados en el desplegable de 2.3. */
  criterioPorAlimentador?: Record<string, CriterioFijas>;
  /** 039:RF-16: los clientes marcados «a su máxima» en 2.3; sin ellos, los guardados en el espacio. */
  aSuMaxima?: string[];
  /** 091:RF-17: hay libros de clientes y su tabla cruzada aún no está a la vista. */
  faltaCruce?: boolean;
  /** Spec 021: central térmica declarada en 2.2, por alimentador, con sus tres medidores. */
  centrales?: Record<string, CentralTermica>;
}) {
  const { ws, run, startJob, active, jobs } = useApp();
  const [elegido, setElegido] = useState<Record<string, string>>({});
  const [tolerancia, setTolerancia] = useState('1');
  // 004:RF-128: la tasa de crecimiento de la máxima de cabecera, en %; vacía, sin crecimiento.
  const [crecimiento, setCrecimiento] = useState('');
  // 021:RF-61, RF-79, RF-80: por alimentador; sin tocar, la medida; lo que escriba el operador manda y vacío deja la
  // fuente como está.
  const [tensionEscrita, setTensionEscrita] = useState<Record<string, string>>({});
  // Otra máxima buscada trae otra medida: lo escrito para la anterior no vale para esta.
  useEffect(() => { setTensionEscrita({}); }, [maxima?.id]);
  // 021:RF-64: los bancos que falten para el kVAR medido.
  const [completarBancos, setCompletarBancos] = useState(false);
  // 101:RF-16: recalibrar desde los transformadores del archivo, sin los que agrandó una calibración anterior.
  const [delArchivo, setDelArchivo] = useState(false);
  const [plan, setPlan] = useState<AjustePlan | null>(null);
  const pfBusy = Boolean(active.calibracion);

  const filas = useMemo(() => ((maxima?.result?.resultados ?? []) as MaximaCabecera[]).filter((r) => !r.error), [maxima]);
  // Un grupo por alimentador marcado con máxima, en el orden de los marcados.
  const grupos = useMemo(() => {
    const por = new Map<string, MaximaCabecera[]>();
    for (const r of filas) {
      const a = r.alimentador || '';
      if (feeders.length && !feeders.includes(a)) continue;
      por.set(a, [...(por.get(a) ?? []), r]);
    }
    const orden = [...feeders.filter((f) => por.has(f)), ...[...por.keys()].filter((a) => !feeders.includes(a))];
    return orden.map((a) => ({ alimentador: a, filas: por.get(a)! }));
  }, [filas, feeders]);
  // RF-13: con varios medidores en un alimentador hay que elegir el de su cabecera.
  const medidores = grupos.map((g) => (g.filas.length === 1 ? g.filas[0].medidor : elegido[g.alimentador] ?? ''));
  const sinElegir = grupos.filter((_g, i) => !medidores[i]).map((g) => g.alimentador || '—');
  // Spec 021, RF-34 y RF-90: con central, el registro de la máxima de la cabecera de cada alimentador, de las
  // curvas que ya leyó la máxima (memoria del servidor, sin volver a abrir los libros).
  const [conCentral, setConCentral] = useState<Record<string, MaximaConCentral | string>>({});
  const firmaCentrales = JSON.stringify(centrales);
  // 086:RF-135: solo se piden las curvas que el servidor tiene; si no, se vuelve a buscar la máxima.
  const conCurvas = curvasEnMemoria(ws.curvas_cabecera, maxima?.id);
  useEffect(() => {
    if (!maxima || !conCurvas) { setConCentral({}); return; }
    let vivo = true;
    const pedidas = grupos.map((g, i) => ({ g, medidor: medidores[i] || g.filas[0].medidor }))
      .filter(({ g }) => centrales[g.alimentador])
      .map(({ g, medidor }) => api.demandaCentral(ws.id, maxima.id, g.alimentador, medidor, centrales[g.alimentador])
        .then((r): [string, MaximaConCentral | string] => [g.alimentador, r])
        .catch((e: Error): [string, MaximaConCentral | string] => [g.alimentador, e.message]));
    Promise.all(pedidas).then((xs) => { if (vivo) setConCentral(Object.fromEntries(xs)); });
    return () => { vivo = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ws.id, maxima?.id, conCurvas, firmaCentrales, medidores.join('|')]);
  const tol = Number(tolerancia.replace(',', '.')) / 100;
  const tolValida = Number.isFinite(tol) && tol >= 0.001 && tol <= 0.1;
  const tasa = tasaDeCrecimiento(crecimiento);
  // 021:RF-79: la medida de la fila del medidor elegido como cabecera de cada alimentador.
  const medidaDe = (i: number) => {
    const g = grupos[i];
    return (g.filas.find((r) => r.medidor === medidores[i]) ?? g.filas[0]).tension_fuente ?? null;
  };
  const fuentes = grupos.map((g, i) => {
    const medida = medidaDe(i);
    const tocada = g.alimentador in tensionEscrita;
    const texto = tocada ? tensionEscrita[g.alimentador] : tensionInicial(medida);
    return { alimentador: g.alimentador, medida, tocada, texto, pu: puEscrito(texto) };
  });
  // Solo los que tocó el operador: los demás los decide el servidor con la medida (021:RF-79).
  const delMaximo = new Set(grupos.map((g) => g.alimentador));
  const tensionesFuente = tensionesTocadas(Object.fromEntries(Object.entries(tensionEscrita).filter(([a]) => delMaximo.has(a))));
  const uValida = fuentes.every((f) => !f.tocada || tensionValida(f.texto));

  const ultimo = Object.values(jobs)
    .filter((j) => (j.kind === 'ajuste_simular' || j.kind === 'ajuste_aplicar'
      || j.kind === 'ajuste_transformadores') && j.result
      && (j.result as { project?: string }).project === project)   // 091:RF-23: el de otro proyecto no es este
    .pop();
  const resultado = (ultimo?.result ?? null) as AjusteResultado | null;
  const informes = resultado ? (resultado.informes ?? [resultado.informe]) : [];

  const falta = !maxima ? 'Busque antes la máxima de cabecera.'
    : faltaCruce ? 'Cruce los clientes en 2.3 y revise la tabla: el ajuste escribe lo que ella muestra.'
    : !grupos.length ? 'Ningún alimentador marcado tiene máxima: no hay objetivo.'
      : sinElegir.length ? `Elija el medidor de la cabecera de ${sinElegir.join(', ')}.`
        : !project ? 'Elija el proyecto de DIgSILENT en el paso 1.'
          : !tolValida ? 'La tolerancia va de 0,1 % a 10 %.'
          : tasa === undefined ? 'La tasa de crecimiento va de 0 % a 100 %.'
            : !uValida ? 'La tensión en la fuente va de 0,90 a 1,10 pu.' : '';

  const lanzar = async (simular: boolean) => {
    if (!maxima || falta) return;
    const p = await run(() => api.ajustePlan(ws.id, {
      project, job_id: maxima.id, medidor: '', medidores, tolerancia: tol, desconectados: [...desconectados],
      // Spec 021: la central de cada alimentador que la tiene; el guion calibra por zonas.
      centrales, tensiones_fuente: tensionesFuente, completar_bancos: completarBancos, transformadores_del_archivo: delArchivo, criterio_fijas: criterioFijas,
      criterio_por_alimentador: criterioPorAlimentador, ...(aSuMaxima ? { a_su_maxima: aSuMaxima } : {}),
      ...(tasa ? { crecimiento: tasa } : {}),
    }));
    if (!p) return;
    setPlan(p);
    // 022:RF-117: sin token, ninguno cabe en su red; sus avisos dicen cuánto mide y cuánto da (TM103, 2026-12-04).
    if (!p.token) return;
    await startJob(() => (simular ? api.ajusteSimular : api.ajusteAplicar)(ws.id, p.token));
  };
  const quien = grupos.length === 1 ? grupos[0].alimentador : `${grupos.length} alimentadores`;
  // 035:RF-21: con la primera calibración hecha, este mismo paso es la recalibración n.º k.
  const recalibracion = numeroDeRecalibracion(ws.calibraciones, project, grupos.map((g) => g.alimentador));

  return (
    <div className="step-box">
      <h4>Ajustar a la máxima en DIgSILENT</h4>
      <Ayuda>Se calibra en «Sin proyecto», la copia del «Caso base» verificado. Las SED con clientes
        importantes llevan su P y Q (fijas, factor de escala 1); las demás se reparten por su potencia instalada (kVA),
        con el FP del perfil, y suben todas con el mismo <strong>factor de escala</strong> de DIgSILENT hasta que la cabecera dé la máxima, con
        las pérdidas del flujo. Queda en el escenario de «Sin proyecto», sin variaciones; el «Caso base» no cambia.</Ayuda>
      {grupos.some((g) => g.filas.length > 1) && (
        <div className="row">
          {grupos.filter((g) => g.filas.length > 1).map((g) => (
            <label key={g.alimentador} className="field">
              <span>Medidor de la cabecera de {g.alimentador || '—'}</span>
              <select value={elegido[g.alimentador] ?? ''} onChange={(e) => setElegido((x) => ({ ...x, [g.alimentador]: e.target.value }))}>
                <option value="">— elija —</option>
                {g.filas.map((r) => <option key={r.medidor} value={r.medidor}>{r.medidor} · {fmtNum(r.kw, 1)} kW</option>)}
              </select>
            </label>
          ))}
        </div>
      )}
      {maxima && grupos.length > 0 && !conCurvas && (
        <p className="muted small">Para ver las curvas de esta máxima, vuelva a buscarla.</p>
      )}
      {maxima && grupos.length > 0 && conCurvas && (
        // RF-38: por defecto, la del medidor que da el objetivo del primer alimentador.
        <CurvaCabecera wsId={ws.id} jobId={maxima.id} inicial={medidores[0] || grupos[0].filas[0].medidor}
          opciones={grupos.flatMap((g) => g.filas.map((r) => ({
            medidor: r.medidor, etiqueta: `${g.alimentador || '—'} · ${r.medidor} · ${fmtNum(r.kw, 1)} kW`,
          })))}
          // 021:RF-17, RF-22: con varios alimentadores, una curva por cada uno, con el
          // medidor que el operador eligió como cabecera o, mientras no elija, el primero.
          series={grupos.flatMap((g, i) => {
            const m = medidores[i] || g.filas[0].medidor;
            const a = g.alimentador || m;
            const cabecera = { clave: a, etiqueta: `${g.alimentador || '—'} · ${m}`, medidor: m };
            const c = centrales[g.alimentador];
            if (!c) return [cabecera];
            // 021:RF-47, RF-48: con central, también la generación, la llegada, la salida y
            // la demanda calculada; la máxima de demanda (el objetivo) y la de cabecera,
            // cada una con su punto.
            return [cabecera,
              { clave: `${a}·demanda`, etiqueta: `${a} · demanda (objetivo)`, medidor: m, demanda: { alimentador: a, central: c } },
              { clave: `${a}·generacion`, etiqueta: `${a} · generación ${c.generacion}`, medidor: c.generacion },
              { clave: `${a}·llegada`, etiqueta: `${a} · llegada ${c.llegada}`, medidor: c.llegada },
              { clave: `${a}·salida`, etiqueta: `${a} · salida ${c.salida}`, medidor: c.salida }];
          })} />
      )}
      {Object.entries(conCentral).map(([a, r]) => (
        <div key={a} className={`alert ${typeof r === 'string' || r.error ? 'alert-warn' : 'alert-info'} central-resumen`}>
          {typeof r === 'string' ? <><strong>{a}</strong>, central declarada: {r}</>
            : r.error ? <><strong>{a}</strong>, central declarada: {r.error}.</>
              : (
                <>
                  <strong>{a} con central</strong>: {r.coincidente ? 'demanda en el registro coincidente' : 'máxima de demanda'}{' '}
                  <strong>{fmtNum(r.demanda_kw, 1)} kW</strong> el {r.fecha}
                  {' '}= aguas arriba {fmtNum(r.arriba_kw, 1)} kW + aguas abajo {fmtNum(r.abajo_kw, 1)} kW; la central
                  generaba {fmtNum(r.generacion_kw, 1)} kW y por la cabecera entraban {fmtNum(r.cabecera_kw, 1)} kW.
                  {r.maxima_cabecera && !r.coincidente && <> La máxima de cabecera, {fmtNum(r.maxima_cabecera.kw, 1)} kW el {r.maxima_cabecera.fecha}, no es la de la demanda.</>}
                  {r.coincidente && <> Se calibra en este registro, el mismo para todos los alimentadores.</>}
                  {r.descartados > 0 && !r.coincidente && <> {cuenta(r.descartados, 'registro descartado', 'registros descartados')}: aguas arriba fuera de lo normal.</>}
                  {r.avisos.map((x) => <span key={x}> Aviso: {x}.</span>)}
                </>
              )}
        </div>
      ))}
      <div className="row">
        <label className="field">
          <span>Tolerancia (%)</span>
          <input value={tolerancia} inputMode="decimal" size={5} onChange={(e) => setTolerancia(e.target.value)} />
        </label>
        <label className="field" title="La máxima de cada cabecera × (1 + tasa); las fijas no crecen">
          <span>Crecimiento (%)</span>
          <input value={crecimiento} inputMode="decimal" size={5} placeholder="0" onChange={(e) => setCrecimiento(e.target.value)} />
        </label>
        {/* 021:RF-79 a RF-82: una por alimentador, con la medida por defecto y de dónde sale. */}
        {fuentes.map((f) => (
          <label key={f.alimentador} className="field"
            title="Consigna de la red externa en «Caso base», «Sin proyecto» y «Con proyecto»; vacío, la que tenga">
            <span>Tensión en la fuente{fuentes.length > 1 ? ` de ${f.alimentador || '—'}` : ''} (pu)</span>
            <input value={f.texto} inputMode="decimal" size={7} placeholder="actual"
              aria-label={`Tensión en la fuente de ${f.alimentador || '—'} (pu)`}
              onChange={(e) => setTensionEscrita((x) => ({ ...x, [f.alimentador]: e.target.value }))} />
            {f.medida && !f.tocada && <small className="muted">{notaDeLaMedida(f.medida)}</small>}
            {f.tocada && <small className="muted">{f.texto.trim() ? 'indicada por el operador' : 'vacía: la fuente queda como está'}
              {f.medida && <> · <button type="button" className="btn btn-sm btn-ghost"
                onClick={() => setTensionEscrita((x) => { const n = { ...x }; delete n[f.alimentador]; return n; })}>
                volver a la medida</button></>}</small>}
          </label>
        ))}
        <label className="check" title="Tras un primer cuadre, bancos del tamaño del perfil en la troncal para el kVAR medido; después recalibra">
          <input type="checkbox" checked={completarBancos} onChange={(e) => setCompletarBancos(e.target.checked)} />
          {' '}Poner los bancos que falten
        </label>
        <label className="check" title="Quita los transformadores que agrandó una calibración anterior (SED_NTP_) y cambia solo los que pida esta máxima">
          <input type="checkbox" checked={delArchivo} onChange={(e) => setDelArchivo(e.target.checked)} />
          {' '}Partir de los transformadores del archivo
        </label>
        <button className="btn" disabled={Boolean(falta) || pfBusy} onClick={() => lanzar(true)}
          title="El reparto por SED antes de las pérdidas, sin escribir en el proyecto">Simular</button>
        <button className="btn btn-pf" disabled={Boolean(falta) || pfBusy} onClick={() => lanzar(false)}>
          {recalibracion ? `Recalibrar ${grupos.length ? quien : ''} (n.º ${recalibracion})` : `Ajustar ${grupos.length ? quien : ''}`} en DIgSILENT
        </button>
      </div>
      {/* 086:RF-154: informan; el botón sigue activo. */}
      <AvisosAntesDeLanzar accion={recalibracion ? 'recalibrar' : 'calibrar'} project={project} feeders={feeders} />
      {/* 035:RF-22: qué se cuadra en cada una, sin lugar a dudas. */}
      <p className="alert small">{recalibracion > 0
        ? <><strong>Recalibración n.º {recalibracion}: se cuadran la P (kW) y la Q (kvar)</strong>, la Q con ±1 % variando
          solo el FP de las escaladas entre el del perfil y 1, con los bancos que haya a su máxima capacidad y las fijas a escala 1;
          si con las escaladas a FP 1 la Q sigue por encima, se acepta por kW y se recomienda revisar los bancos para que los
          valide el evaluador. Las fijas, con el criterio elegido en 2.3. Con la máxima
          elegida arriba (del alimentador o de su barra y SET) y la tabla cruzada, sobre la red que hay ahora en DIgSILENT (SED y
          transformadores nuevos, bancos, tramos y cambios a mano, escaneados antes de aplicar).</>
        : <><strong>Calibración: solo se cuadra la P (kW).</strong> La Q (kvar) se informa; se cuadra en la recalibración, que
          se activa en cuanto esta queda hecha.</>}</p>
      {falta && <small className="muted">{falta}</small>}
      {!falta && grupos.length > 1 && (
        <small className="muted">Orden: {grupos.map((g, i) => `${g.alimentador} (${medidores[i]})`).join(' → ')}. Si uno falla,
          se sigue con el siguiente.</small>
      )}
      {plan && (
        <div className="callout">
          <strong>Contrato de datos demostrado antes de ajustar</strong>
          <div className="kv-grid">
            <span>Ejecución fuente</span><code>{plan.source.source_run_id}</code>
            <span>Huella fuente</span><code>{plan.source.source_fingerprint.slice(0, 12)}…</code>
            <span>Proyecto nativo vinculado</span>
            <span>{plan.project_binding.native_reread.status} · {plan.project_binding.native_inventory_sha256.slice(0, 12)}…</span>
            {/* Spec 025, RF-24: en qué año y en qué caso queda esta calibración. */}
            {plan.caso && <>
              <span>Se calibra en</span>
              <span>«{plan.caso}»{plan.anio_medicion ? ` con la medición de ${plan.anio_medicion}` : ''}
                {plan.anio_casos ? '; los casos de otro año no se tocan' : ''}</span>
            </>}
            {(plan.ajustes ?? []).map((x) => (
              <div style={{ display: 'contents' }} key={x.feeder}>
                <span>{x.feeder}: período</span>
                <span>{x.periodo.status === 'CLIENT_PERIOD_MATCH'
                  ? `${x.periodo.maxima} = ${x.client_evidence.file} (${x.periodo.clientes})`
                  : `${x.periodo.maxima ?? '—'} · sin libro de clientes`}</span>
                <span>{x.feeder}: reparto</span>
                <span>{cuenta(x.n_sed_fijas, 'SED fija', 'SED fijas')} · {cuenta(x.n_sed_escaladas_estimadas, 'SED escalada', 'SED escaladas')}</span>
                {/* 021:RF-83: la consigna de su fuente y de dónde sale. */}
                <span>{x.feeder}: fuente</span>
                <span>{x.tension_fuente
                  ? `${x.tension_fuente.pu == null ? `${fmtNum(x.tension_fuente.kv ?? 0, 3)} kV` : `${fmtNum(x.tension_fuente.pu, 4)} pu`}, ${x.tension_fuente_origen ?? ''}`
                  : 'queda como está'}</span>
                {/* 028:RF-57: arranca del factor de la calibración que se interrumpió con esta misma medida. */}
                {x.retoma && <>
                  <span>{x.feeder}: retoma</span>
                  <span data-retoma={x.feeder}>Sigue desde el factor de escala {fmtNum(x.retoma.factor_escala, 4)} de la
                    calibración {x.retoma.cancelado ? 'cancelada' : 'interrumpida'}, con la misma medida: no empieza de nuevo.</span>
                </>}
              </div>
            ))}
          </div>
          {plan.client_evidence.fingerprint && (
            <small className="muted">Huella del libro de clientes: {plan.client_evidence.fingerprint}</small>
          )}
        </div>
      )}
      {plan && <AvisosPlegables avisos={plan.avisos} />}
      {/* 081:RF-24, RF-34: la verdad del trabajo; lo calibrado sigue abajo. */}
      {resultado?.caso_base_cambio && <p className="alert alert-error">{resultado.caso_base_cambio.texto}</p>}
      {(ultimo?.status === 'parcial' || ultimo?.status === 'no_converge') && (resultado?.pendientes?.length ?? 0) > 0 && (
        <div className="alert alert-warn">
          <strong>{ultimo?.status === 'parcial' ? 'Calibración parcial' : 'Ningún alimentador quedó calibrado'}:</strong>
          <ul>{resultado?.pendientes?.map((p) => <li key={p.alimentador}>{p.alimentador} ({p.estado}): {p.motivo}</li>)}</ul>
        </div>
      )}
      {/* 086:RF-155 (083:RF-38): el veredicto del oráculo del sistema, que antes solo daba la consola. */}
      <VeredictoOraculo informes={informes} />
      {informes.map((inf, i) => (
        inf.no_empezado
          ? <p key={inf.feeder} className="alert alert-warn">{inf.feeder}: cancelado antes de empezar.</p>
          : inf.error
            ? <p key={inf.feeder} className="alert alert-error"><strong>{inf.feeder}</strong>: {inf.error}</p>
            : <InformeAjuste key={`${inf.feeder}-${ultimo?.id}`} inf={inf}
              report={resultado?.reports?.[i] ?? resultado?.report ?? ''}
              cancelado={ultimo?.status === 'cancelled'} token={resultado?.token ?? plan?.token ?? null} />
      ))}
      {/* 028:RF-57: las entradas con que se calibró y el informe, desde el resultado del ajuste. */}
      {resultado && (resultado.entradas || resultado.report) && (
        <p className="row small">
          {resultado.entradas && <a className="btn btn-sm btn-ghost" href={api.fileUrl(ws.id, resultado.entradas, true)}
            download={resultado.entradas}>Descargar las entradas de la calibración</a>}
          {(resultado.reports?.length ? resultado.reports : [resultado.report]).filter(Boolean).map((r) => (
            <a key={r} className="btn btn-sm btn-ghost" href={api.fileUrl(ws.id, r, true)} download={r}>
              Descargar el informe {(resultado.reports?.length ?? 0) > 1 ? r : ''}</a>))}
        </p>
      )}
    </div>
  );
}

function InformeAjuste({ inf, report, cancelado, token }: {
  inf: AjusteInforme; report: string; cancelado: boolean; token: string | null;
}) {
  const [filtro, setFiltro] = useState('');
  const simular = inf.modo === 'simular';
  const filas = useMemo(() => {
    const f = filtro.trim().toLowerCase();
    const xs = inf.sed ?? [];
    return f ? xs.filter((x) => x.sed.toLowerCase().includes(f)) : xs;
  }, [inf.sed, filtro]);
  const o = inf.objetivo;
  // Spec 015, RF-44: el mismo factor (scale0) en todas las escaladas, el del último flujo que
  // convergió. Antes salía de después/antes, que con el reparto por kVA ya no es el factor.
  // 008:RF-16: calibrados a la vez (021:RF-54), el historial trae el factor de cada alimentador; la web
  // pintaba «[object Object]» (PRUEBA_007, 2026-11-06).
  const factorDe = (a: number | Record<string, number> | null | undefined): number | null =>
    a == null ? null : typeof a === 'number' ? a : (a[inf.feeder] ?? null);
  const ultimoFlujo = [...(inf.historial ?? [])].reverse().find((h) => h.converge && factorDe(h.a) != null);
  const factor = factorDe(ultimoFlujo?.a);
  // Spec 015, RF-49, RF-69: la validación física no pasó; el reparto queda grabado sin validar
  // (las de antes de la RF-69 se revertían).
  const revertida = inf.status === 'FALLO_VALIDACION_NATIVA' || inf.calibracion_revertida;
  // 091:RF-25: una recalibración cuya Q no cuadró no es «cuadrado»: TM192, 115 kvar frente a −426 medidos.
  const conQ = inf.tipo_ajuste?.cuadra === 'P_Y_Q';
  const qCuadrada = inf.cuadrado_q ?? inf.cuadre_q?.estado === 'CUADRADA';
  const validacion = inf.validacion_posterior_nativa;
  const consumoDistinto = validacion?.fallos.find((f) => f.tipo === 'CONSUMO_DISTINTO_DE_LO_ESCRITO');
  const fallosEscritura = (inf.fallos ?? []).filter((x) => !x.detalle);
  return (
    <div className="step-box">
      <h4>{simular ? 'Simulación' : 'Ajuste'} de {inf.feeder} en {inf.project}
        {inf.escenario ? ` · escenario «${inf.escenario}»` : inf.variacion ? ` · variación ${inf.variacion}` : ''}</h4>
      {sedPropuestas(inf).length > 0 && (
        <SedSobrecargadas inf={inf} token={token} />
      )}
      {inf.conductores_ficha && <ConductoresConFicha r={inf.conductores_ficha} />}
      {inf.transformadores_implementados && <TransformadoresImplementados inf={inf} />}
      {(inf.cambios_en_la_red ?? []).length > 0 && <CambiosEnLaRed filas={inf.cambios_en_la_red!} />}
      {/* 021:RF-83: qué tensión se puso en la fuente y de dónde salió. */}
      {inf.tension_fuente && <p className="small">Tensión en la fuente: {inf.tension_fuente.pu == null ? '—'
        : `${fmtNum(inf.tension_fuente.pu, 4)} pu`}, {inf.tension_fuente.texto}
        {(inf.consigna_fuente ?? []).length > 0 && <> · {(inf.consigna_fuente ?? []).map((c) => `${c.fuente} ${fmtNum(c.despues, 4)} pu`).join(', ')}</>}</p>}
      {simular && <Ayuda>Nada se ha escrito en el proyecto. Es el reparto antes de las pérdidas: al ajustar,
        las SED repartidas suben lo que pidan las pérdidas.</Ayuda>}
      {!simular && revertida && (
        <p className="alert alert-error">
          La validación física en DIgSILENT no pasa: las cargas no consumen en el flujo lo que tienen
          escrito o falta su resultado. La calibración no es válida.{' '}
          {inf.calibracion_sin_validar
            ? 'El reparto que cuadró queda grabado: cada SED no fija con su parte, para corregir la causa.'
            : 'Las cargas vuelven a como estaban y no se grabó nada.'}
        </p>
      )}
      {!simular && !revertida && (
        <p className={!inf.cuadrado ? 'alert alert-error' : conQ && !qCuadrada ? 'alert alert-warn' : 'alert alert-ok'}>
          {inf.cuadrado
            ? <>{conQ && qCuadrada ? 'Cuadrados kW y kVAR' : 'Cuadrado de kW'} al {fmtNum((inf.tolerancia ?? 0) * 100, 1)} % en {cuenta(inf.flujos, 'flujo', 'flujos')} de carga
              {inf.status ? ` · ${inf.status}` : ''}.{' '}
              {!conQ ? 'La Q se cuadra en la recalibración.'
                : qCuadrada ? '' : 'La recalibración solo cuadró la P: la Q no llega a la medida; el motivo está en los avisos.'}</>
            : <>No cumple el {fmtNum((inf.tolerancia ?? 0) * 100, 1)} %: {inf.motivo}. El escenario queda con el último reparto
              que convergió.</>}
        </p>
      )}
      {(inf.cancelado || cancelado) && <p className="alert alert-warn">Cancelado: terminó el flujo en curso.</p>}
      <AvisosPlegables avisos={inf.avisos} />
      {o && (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th /><th className="num">kW</th><th className="num">kVAR</th></tr></thead>
            <tbody>
              <tr><td>Objetivo ({o.medidor}{o.fecha ? `, ${o.fecha}` : ''})</td>
                <td className="num">{fmtNum(o.kw, 1)}</td><td className="num">{fmtNum(o.kvar, 1)}</td></tr>
              {inf.totales_sin_perdidas && <tr><td>Suma de las SED, sin pérdidas</td>
                <td className="num">{fmtNum(inf.totales_sin_perdidas.kw, 1)}</td>
                <td className="num">{fmtNum(inf.totales_sin_perdidas.kvar, 1)}</td></tr>}
              {inf.cabecera && <tr><td>Entra por la cabecera</td>
                <td className="num">{fmtNum(inf.cabecera.kw, 1)}</td><td className="num">{fmtNum(inf.cabecera.kvar, 1)}</td></tr>}
              {inf.cabecera_con_escenario && <tr><td>Con el escenario {(inf.escenarios ?? [])[0]?.escenario ?? ''} activo</td>
                <td className="num">{fmtNum(inf.cabecera_con_escenario.kw, 1)}</td>
                <td className="num">{fmtNum(inf.cabecera_con_escenario.kvar, 1)}</td></tr>}
              {inf.perdidas && inf.perdidas.kw != null && <tr><td>Pérdidas</td>
                <td className="num">{fmtNum(inf.perdidas.kw, 1)}</td><td className="num">{fmtNum(inf.perdidas.kvar ?? 0, 1)}</td></tr>}
              {inf.factor_potencia_cargas && <tr><td>Factor de potencia</td>
                <td colSpan={2}>Fijas: {inf.factor_potencia_cargas.fijas} · Escaladas:{' '}
                  {inf.factor_potencia_cargas.escaladas == null ? 'el de cada SED en el archivo original'
                    : `${fmtNum(inf.factor_potencia_cargas.escaladas, 2)} (${inf.factor_potencia_cargas.escaladas_origen})`}
                  {inf.factor_potencia_cargas.escaladas_reparto
                    ? `, repartidas por ${inf.factor_potencia_cargas.escaladas_reparto}` : ''}</td></tr>}
              {factor != null && <tr><td>Factor de escala de las SED escaladas</td>
                <td className="num">{fmtNum(factor, 4)}</td><td className="num">—</td></tr>}
              {inf.desvio && <tr><td>Error</td><td className="num">{pct(inf.desvio.kw)}</td>
                <td className="num">{inf.solo_kw ? 'solo se cuadra el kW' : pct(inf.desvio.kvar)}</td></tr>}
              {inf.tipo_ajuste && <tr><td>Tipo</td><td colSpan={2}>{inf.tipo_ajuste.tipo === 'RECALIBRACION'
                ? `Recalibración n.º ${inf.tipo_ajuste.numero}` : 'Calibración'} · cuadra {inf.tipo_ajuste.cuadra === 'P_Y_Q'
                ? 'P (kW) y Q (kvar)' : 'solo la P (kW)'}</td></tr>}
              {(inf.fijas_a_su_maxima ?? []).length > 0 && <tr><td title="subidos a su máxima del mes en la tabla cruzada; su subida se descuenta de las escaladas">
                Clientes a su máxima</td><td colSpan={2}>{inf.fijas_a_su_maxima!.map((c) =>
                  `${c.codigo}${c.nombre ? ` (${c.nombre})` : ''} en ${c.sed}: ${fmtNum(c.p_kw, 1)} kW y ${fmtNum(c.q_kvar, 1)} kvar`
                  + (c.fecha ? `, registro ${c.fecha}` : ', POT y EA/ERI del mes')).join(' · ')}</td></tr>}
              {inf.cuadre_q && <tr><td title="con la medida coherente la Q se cuadra con la de las escaladas; si no, queda la de DIgSILENT con su FP de perfil">
                Q con bancos ({(inf.bancos_en_servicio ?? []).length} en servicio, {fmtNum(inf.cuadre_q.bancos_kvar, 0)} kvar)</td>
                <td className="num">{inf.cuadre_q.estado === 'CUADRADA' ? 'cuadrada'
                  : inf.cuadre_q.estado === 'MEDIDA_INCOHERENTE_ALTA' || inf.cuadre_q.estado === 'MEDIDA_INCOHERENTE_BAJA'
                    ? `medida no coherente: Q de DIgSILENT ${fmtNum(inf.cuadre_q.cabecera_kvar ?? 0, 1)} kvar (${fmtNum(inf.cuadre_q.diferencia_kvar ?? 0, 1)} kvar); con FP ${fmtNum(inf.cuadre_q.extremo?.fp_escaladas ?? 1, 3)} daba ${fmtNum(inf.cuadre_q.extremo?.cabecera_kvar ?? 0, 1)}`
                  : 'sin Q en las escaladas'}</td>
                <td className="num">FP escaladas {inf.cuadre_q.fp_escaladas == null ? '—' : fmtNum(inf.cuadre_q.fp_escaladas, 3)}</td></tr>}
              {inf.unidades && <tr><td>Unidades en DIgSILENT</td>
                <td colSpan={2}>{Object.entries(inf.unidades.leidas).map(([a, u]) => `${a} ${u ?? '—'}`).join(' · ')}
                  {inf.unidades.correctas ? '' : ' — no son MW/Mvar: no se escribió nada'}</td></tr>}
              {inf.kvar_no_bloqueante && !inf.cuadre_q && <tr><td>Diferencia de kVAR (no bloqueante)</td>
                <td className="num">—</td>
                <td className="num">{inf.kvar_no_bloqueante.diferencia_kvar == null ? 'sin lectura'
                  : `${fmtNum(inf.kvar_no_bloqueante.diferencia_kvar, 2)} kVAR · ${pct(inf.kvar_no_bloqueante.diferencia_relativa)}`}
                  {' · '}{inf.kvar_no_bloqueante.status}</td></tr>}
            </tbody>
          </table>
        </div>
      )}
      {!simular && inf.perfil_tension && <PerfilTension perfil={inf.perfil_tension} feeder={inf.feeder} />}
      {validacion?.balance && <BalanceFisico b={validacion.balance} />}
      {inf.probabilistico && <RepartoProbabilistico p={inf.probabilistico} medidas={inf.sed_medidas ?? []} />}
      {(inf.fijas_compensadas ?? []).length > 0 && (
        <details className="alert alert-warn" open>
          <summary>Clientes fijos compensados por su banco propio: {inf.fijas_compensadas!.length}</summary>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>SED</th><th>Cliente</th><th className="num">P (kW)</th><th className="num">FP real (EA/ERI)</th>
                <th className="num">FP corregido</th><th className="num">Q real (kvar)</th><th className="num">Q modelada (kvar)</th></tr></thead>
              <tbody>{inf.fijas_compensadas!.map((c) => (
                <tr key={`${c.sed}-${c.cliente}`}><td>{c.sed}</td><td>{c.cliente}</td>
                  <td className="num">{fmtNum(c.p_kw, 1)}</td><td className="num">{fmtNum(c.fp_ea_eri, 3)}</td>
                  <td className="num">{fmtNum(c.fp_escrito, 3)}</td><td className="num">{fmtNum(c.q_ea_eri_kvar, 1)}</td>
                  <td className="num">{fmtNum(c.q_escrita_kvar, 1)}</td></tr>))}</tbody>
            </table>
          </div>
        </details>
      )}
      {inf.bancos && (
        <details>
          <summary>Bancos de condensadores instalados en el proyecto: {inf.bancos.length}
            {(inf.bancos_puestos_a_maxima ?? []).length > 0
              ? ` · ${cuenta(inf.bancos_puestos_a_maxima!.length, 'puesto', 'puestos')} a su máxima capacidad` : ''}</summary>
          <small className="muted">Trabajan a su máxima capacidad (todos los escalones, en servicio); lo que
            entregan es su potencia por el cuadrado de la tensión de su barra.</small>
          {inf.bancos.length === 0 ? <small className="muted">El alimentador no tiene bancos en el proyecto.</small> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Banco</th><th>Barra</th><th className="num">Escalones</th><th className="num">kvar nominales</th>
                  <th className="num">kvar en el flujo</th><th className="num">Tensión (p.u.)</th><th>Estado</th></tr></thead>
                <tbody>{inf.bancos.map((b) => (
                  <tr key={`${b.barra ?? ''}-${b.banco}`}><td>{b.banco}</td><td>{b.barra ?? '—'}</td>
                    <td className="num">{b.escalones ?? '—'}</td>
                    <td className="num">{b.q_nominal_kvar == null ? '—' : fmtNum(b.q_nominal_kvar, 0)}</td>
                    <td className="num">{b.q_flujo_kvar == null ? '—' : fmtNum(b.q_flujo_kvar, 0)}</td>
                    <td className="num">{b.u_pu == null ? '—' : fmtNum(b.u_pu, 3)}</td>
                    <td>{b.en_servicio ? 'en servicio' : 'fuera de servicio'}</td></tr>))}</tbody>
              </table>
            </div>
          )}
        </details>
      )}
      {consumoDistinto?.cargas && consumoDistinto.cargas.length > 0 && (
        <ConsumoDistintoLista cargas={consumoDistinto.cargas} />
      )}
      {(inf.remedios ?? []).length > 0 && (
        <details open={!inf.cuadrado}><summary>Remedios para converger: {inf.remedios!.length}</summary>
          <ul className="small">{inf.remedios!.map((r) => (
            <li key={r.remedio}><strong>{r.remedio}</strong>{r.cambios.length ? `: ${r.cambios.join('; ')}` : ''}</li>))}</ul>
          <small className="muted">{inf.ajustes_del_flujo_conservados
            ? `Se quedan en el flujo de «Sin proyecto» para que converja: ${Object.entries(inf.ajustes_del_flujo_conservados).map(([k, v]) => `${k}=${v}`).join(', ')}.`
            : 'Los ajustes del flujo de carga se devolvieron a su valor al terminar.'}</small>
        </details>
      )}
      {inf.relectura_cargas_nativas && (
        <details>
          <summary>Relectura nativa de cargas: {inf.relectura_cargas_nativas.status} · {inf.relectura_cargas_nativas.cantidad} SED</summary>
          <small className="muted">P/Q/FP, estado e i_scale releídos después del flujo. Población:{' '}
            {Object.entries(inf.relectura_cargas_nativas.poblacion).map(([k, v]) => `${k}=${v}`).join(' · ')}</small>
        </details>
      )}
      {inf.diagnostico && <Diagnostico d={inf.diagnostico} />}
      {(inf.omitidas ?? []).length > 0 && (
        <details className="alert alert-warn"><summary>SED de clientes que no están en el alimentador: {inf.omitidas!.length}</summary>
          <ul className="small">{inf.omitidas!.map((x) => <li key={x.sed}><strong>{x.sed}</strong>: {x.motivo}
            {x.clientes ? ` (clientes ${x.clientes})` : ''}</li>)}</ul></details>
      )}
      {(inf.desconectadas ?? []).length > 0 && (
        <details className="alert alert-warn"><summary>SED fuera de servicio por clientes desmarcados: {inf.desconectadas!.length}</summary>
          <ul className="small">{inf.desconectadas!.map((x) => <li key={x.sed}><strong>{x.sed}</strong>: clientes {x.clientes.join(', ')}</li>)}</ul>
        </details>
      )}
      {fallosEscritura.length > 0 && (
        <details className="alert alert-error"><summary>SED que DIgSILENT no dejó escribir: {fallosEscritura.length}</summary>
          <ul className="small">{fallosEscritura.map((x, i) => (
            <li key={`${x.sed ?? ''}-${i}`}><strong>{x.sed}</strong>: {x.error}</li>))}</ul></details>
      )}
      {filas.length > 0 || filtro ? <>
        <input className="search" type="search" placeholder="Filtrar SED…" value={filtro} onChange={(e) => setFiltro(e.target.value)} />
        <div className="table-wrap table-short" role="region" aria-label="Demandas por SED" tabIndex={0}>
          <table className="table">
            <thead><tr><th>SED</th><th>Demanda de</th><th className="num">kVA</th><th className="num">kW antes</th>
              <th className="num">kW {simular ? 'sin pérdidas' : 'después'}</th><th className="num">kVAR {simular ? 'sin pérdidas' : 'después'}</th>
              <th className="num">FP</th></tr></thead>
            <tbody>{filas.map((x) => (
              <tr key={x.sed}>
                <td className="strong">{x.sed}</td>
                <td className="small">{x.origen === 'cliente' ? `clientes ${x.clientes.join(', ')}`
                  : x.origen === 'escala' ? 'escalada (factor de escala)' : 'reparto por kVA'}</td>
                <td className="num" title={x.kva_de === 'entrada' ? 'De la entrada original: sin transformador en DIgSILENT' : undefined}>
                  {x.kva == null ? '—' : fmtNum(x.kva)}{x.kva_de === 'entrada' ? ' *' : ''}</td>
                <td className="num">{fmtNum(x.antes.kw, 1)}</td>
                <td className="num">{fmtNum(x.despues.kw, 1)}</td>
                <td className="num">{fmtNum(x.despues.kvar, 1)}</td>
                <td className="num" title={(x.derivaciones ?? []).map((d) => `${d.cliente}: ${d.metodo}`).join('; ') || undefined}>
                  {fmtNum(x.despues.fp, 4)}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
        <small className="muted">* kVA de la entrada original. Informe completo: {report}, en «Resultados».</small>
      </> : null}
    </div>
  );
}

/** 041:RF-6, RF-9: el reparto probabilístico de las escaladas, de mayor a menor potencia: lo
 * escrito (P50) y sus bandas, la probabilidad de sobrecarga de cada SED y la de una barra fuera
 * de banda; y las SED que quedaron fijas por su demanda medida en «3.1 Demandas en bloque». */
function RepartoProbabilistico({ p, medidas }: {
  p: NonNullable<AjusteInforme['probabilistico']>; medidas: NonNullable<AjusteInforme['sed_medidas']>;
}) {
  const v = (x: number | null | undefined, d = 1) => (x == null ? '—' : fmtNum(x, d));
  const pct = (x: number | null | undefined) => (x == null ? '—' : `${fmtNum(100 * x, 0)} %`);
  const riesgo = p.sed.filter((s) => (s.prob_sobrecarga ?? 0) > 0).length;
  return (
    <details className="step-box" open={riesgo > 0}>
      <summary className="strong">Reparto probabilístico de las escaladas: {p.validas} de {p.muestras} repartos
        cuadrados · escrito {p.escrito === 'P50' ? 'el P50' : 'el determinista'} · {riesgo} SED con probabilidad
        de sobrecarga{p.prob_tension_fuera != null ? ` · barra fuera de banda en ${pct(p.prob_tension_fuera)}` : ''}</summary>
      <p className="small muted">Cada SED escalada con su factor propio, más cargada cuanto mayor su potencia
        (pendiente {v(p.pendiente, 2)}, dispersión {v(p.dispersion, 2)}, de {p.fuente}); semilla {p.semilla}: la misma
        semilla repite estos números.</p>
      {medidas.length > 0 && <p className="small">{medidas.length} SED fijas por su demanda medida en «3.1 Demandas en
        bloque», fuera del sorteo: {medidas.map((m) => m.sed).join(', ')}.</p>}
      <div className="table-wrap table-short" role="region" aria-label="Reparto probabilístico por SED" tabIndex={0}>
        <table className="table table-ajustada">
          <thead><tr><th>SED</th><th className="num">kVA</th><th className="num">kW P05</th><th className="num">kW P50</th>
            <th className="num">kW P95</th><th className="num">Carga P50</th><th className="num">Carga P95</th>
            <th className="num" title="Fracción de repartos en que su transformador pasa del 100 %">P(sobrecarga)</th></tr></thead>
          <tbody>{p.sed.map((s) => (
            <tr key={s.sed}><td className="strong">{s.sed}</td><td className="num">{v(s.kva, 0)}</td>
              <td className="num">{v(s.kw_p05)}</td><td className="num strong">{v(s.kw_p50)}</td><td className="num">{v(s.kw_p95)}</td>
              <td className="num">{s.carga_p50 == null ? '—' : `${v(s.carga_p50, 0)} %`}</td>
              <td className="num">{s.carga_p95 == null ? '—' : `${v(s.carga_p95, 0)} %`}</td>
              <td className="num">{(s.prob_sobrecarga ?? 0) > 0
                ? <span className="badge err">{pct(s.prob_sobrecarga)}</span> : pct(s.prob_sobrecarga)}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </details>
  );
}

function Diagnostico({ d }: { d: NonNullable<AjusteInforme['diagnostico']> }) {
  const sed = d.sed_por_encima_de_su_transformador ?? [];
  return (
    <details className="alert alert-warn" open>
      <summary>Por qué no convergió</summary>
      <ul className="small">
        {d.tension_minima && <li>Tensión mínima: {fmtNum(d.tension_minima.u_pu, 3)} p.u. en {d.tension_minima.barra}.</li>}
        {d.n_barras_sin_tension > 0 && <li>{cuenta(d.n_barras_sin_tension, 'barra sin tensión o aislada', 'barras sin tensión o aisladas')}:
          {' '}{d.barras_sin_tension.join(', ')}{d.n_barras_sin_tension > d.barras_sin_tension.length ? '…' : ''}</li>}
        {d.sobrecargados.length > 0 && <li>Sobrecargados: {d.sobrecargados.map((x) =>
          `${x.elemento} (${fmtNum(x.carga_pct, 0)} %)`).join(', ')}</li>}
        {sed.length > 0 && <li>SED que pedían más que su transformador: {sed.map((x) =>
          `${x.sed} (${fmtNum(x.carga_kva, 0)} de ${fmtNum(x.kva, 0)} kVA)`).join(', ')}</li>}
        {!d.tension_minima && !d.n_barras_sin_tension && !d.sobrecargados.length && !sed.length &&
          <li>Sin causa clara en los resultados: revise el alimentador en DIgSILENT.</li>}
      </ul>
    </details>
  );
}

/** Spec 015, RF-50: la cabecera con lo que consumen las cargas en el flujo, frente a lo escrito. */
function BalanceFisico({ b }: { b: BalanceCabecera }) {
  const kw = (x: number | null) => (x == null ? 'sin resultado' : fmtNum(x, 1));
  const consumido = b.fijas_consumida_kw == null || b.escaladas_consumida_kw == null
    ? null : b.fijas_consumida_kw + b.escaladas_consumida_kw;
  return (
    <details open={Boolean(b.causa_probable)}>
      <summary>Balance físico de la cabecera: lo que consumen las cargas en el flujo</summary>
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th /><th className="num">Escrito (kW)</th><th className="num">Consumido en el flujo (kW)</th></tr></thead>
          <tbody>
            <tr><td>SED fijas (clientes importantes)</td>
              <td className="num">{kw(b.fijas_escrita_kw)}</td><td className="num">{kw(b.fijas_consumida_kw)}</td></tr>
            <tr><td>SED escaladas</td>
              <td className="num">{kw(b.escaladas_escrita_kw)}</td><td className="num">{kw(b.escaladas_consumida_kw)}</td></tr>
            <tr><td>Suma de las cargas</td>
              <td className="num">{fmtNum(b.escrita_kw, 1)}</td><td className="num">{kw(consumido)}</td></tr>
            <tr><td>Pérdidas (cabecera menos lo consumido)</td>
              <td className="num">—</td><td className="num">{kw(b.perdidas_kw)}</td></tr>
            <tr><td><strong>Entra por la cabecera</strong></td>
              <td className="num">—</td><td className="num"><strong>{fmtNum(b.cabecera_kw, 1)}</strong></td></tr>
          </tbody>
        </table>
      </div>
      {b.causa_probable && <p className="alert alert-warn">Causa probable: {b.causa_probable}.</p>}
    </details>
  );
}

/** Spec 015, RF-49: las cargas que no consumen lo suyo, primero las fijas y las que más se apartan. */
function ConsumoDistintoLista({ cargas }: { cargas: ConsumoDistinto[] }) {
  const orden = [...cargas].sort((a, b) => (a.clase === b.clase ? 0 : a.clase === 'FIJA' ? -1 : 1));
  const fijas = cargas.filter((c) => c.clase === 'FIJA').length;
  return (
    <details className="alert alert-error" open={fijas > 0}>
      <summary>Cargas que no consumen lo escrito: {cargas.length} ({fijas} fijas)</summary>
      <div className="table-wrap table-short" role="region" aria-label="Cargas que no consumen lo escrito" tabIndex={0}>
        <table className="table">
          <thead><tr><th>SED</th><th>Clase</th><th className="num">P escrita (kW)</th>
            <th className="num">P consumida (kW)</th><th className="num">Tensión (p.u.)</th></tr></thead>
          <tbody>{orden.map((c) => (
            <tr key={c.sed}><td>{c.sed}</td><td>{c.clase === 'FIJA' ? 'fija' : 'escalada'}</td>
              <td className="num">{fmtNum(c.p_escrita_kw, 1)}</td><td className="num">{fmtNum(c.p_consumida_kw, 1)}</td>
              <td className="num">{c.u_pu == null ? '—' : fmtNum(c.u_pu, 3)}</td></tr>
          ))}</tbody>
        </table>
      </div>
    </details>
  );
}

const instalada = (x: SedSobrecargada) => {
  const trs = x.transformadores ?? [];
  if (trs.length !== 1) return `${fmtNum(x.kva, 0)} kVA`;
  const t = trs[0];
  return `${t.unidades > 1 ? `${t.unidades} × ` : ''}${fmtNum(t.kva, 0)} kVA · ${t.tipo ?? '—'}`;
};

/**
 * Spec 020, RF-3 a RF-14: las SED fijas por encima del 100 % de su potencia instalada, al
 * principio del resultado, con la propuesta de transformadores nuevos por SED (todas
 * marcadas) y el botón que los implementa en «Sin proyecto» y vuelve a calibrar. En PA297
 * (2026-10-16) SE30940 pedía 3818 kVA sobre 400 kVA y solo se veía en un desplegable.
 */
/**
 * Spec 032, RF-20 a RF-22: tras calibrar, las SED fijas y escaladas sobre el umbral del perfil;
 * al simular (sin flujo calibrado), las fijas por encima del 100 % de la 020.
 */
function sedPropuestas(inf: AjusteInforme): SedSobrecargada[] {
  return inf.sed_sobre_umbral?.sed ?? inf.fijas_sobre_su_transformador ?? [];
}

/** Spec 032, RF-28: las que pasan del 100 % se distinguen de las que están entre el umbral y el 100 %. */
function Nivel({ x, umbral }: { x: SedSobrecargada; umbral: number | undefined }) {
  const sobre100 = x.nivel ? x.nivel === 'sobre_100' : x.carga_pct > 100;
  return sobre100
    ? <span className="badge err">más del 100 %</span>
    : <span className="badge warn">{umbral ? `${fmtNum(umbral, 0)}–100 %` : 'bajo el 100 %'}</span>;
}

function SedSobrecargadas({ inf, token }: { inf: AjusteInforme; token: string | null }) {
  const { ws, startJob, active } = useApp();
  const sobre = sedPropuestas(inf);
  const umbral = inf.sed_sobre_umbral?.umbral_carga_pct;
  const mas100 = sobre.filter((x) => (x.nivel ? x.nivel === 'sobre_100' : x.carga_pct > 100)).length;
  const conPropuesta = sobre.filter((x) => x.propuesta?.kva != null);
  const [marcadas, setMarcadas] = useState<Set<string>>(() => new Set(conPropuesta.map((x) => x.sed)));
  const pfBusy = Boolean(active.calibracion);
  const causa = inf.sobrecarga_causa_probable;
  const fichas = inf.fichas_transformador_sed;
  const alternar = (sed: string) => setMarcadas((m) => {
    const n = new Set(m);
    if (n.has(sed)) n.delete(sed); else n.add(sed);
    return n;
  });
  const implementar = () => {
    if (!token || !marcadas.size) return;
    void startJob(() => api.ajusteTransformadores(ws.id, token, inf.feeder, [...marcadas]));
  };
  const motivoBoton = !token ? 'Vuelva a simular: falta el plan del ajuste.'
    : !marcadas.size ? 'Marque al menos una SED.' : pfBusy ? 'DIgSILENT está ocupado con otro trabajo.' : '';
  return (
    <div className={causa ? 'alert alert-error' : 'alert alert-warn'}>
      <strong>{inf.sed_sobre_umbral
        ? `${sobre.length} SED sobre el ${fmtNum(umbral ?? 100, 0)} % de su potencia instalada tras calibrar `
          + `(${mas100} por encima del 100 %).`
        : `${cuenta(sobre.length, 'SED fija sobrecargada', 'SED fijas sobrecargadas')}: ${plural(sobre.length, 'pide', 'piden')} más que su potencia instalada.`}</strong>
      {causa
        ? <p>Es la causa probable de que la calibración no converja o no sea válida. Implemente los transformadores
          propuestos y se volverá a calibrar.</p>
        : <p>La calibración sigue igual; con estas SED el flujo puede no converger o las cargas no consumir lo escrito.</p>}
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th /><th>SED</th><th>Clientes</th><th className="num">Demanda (kVA)</th><th>Instalada</th>
            <th className="num">Carga</th><th>Nivel</th><th>Propuesta</th><th className="num">Po / Pc (W)</th>
            <th className="num">Io / uk (%)</th><th className="num">Carga prevista</th></tr></thead>
          <tbody>{sobre.map((x) => {
            const p = x.propuesta;
            const hay = p?.kva != null;
            return (
              <tr key={x.sed}>
                <td>{hay && <input type="checkbox" aria-label={`Implementar ${x.sed}`} checked={marcadas.has(x.sed)}
                  disabled={pfBusy} onChange={() => alternar(x.sed)} />}</td>
                <td><strong>{x.sed}</strong></td>
                <td>{x.tipo === 'escalada' ? <span className="muted">escalada</span>
                  : x.clientes.join(', ') || 'cambio manual'}</td>
                <td className="num">{fmtNum(x.kva_carga, 0)}</td>
                <td>{instalada(x)}</td>
                <td className="num">{fmtNum(x.carga_pct, 0)} %</td>
                <td><Nivel x={x} umbral={umbral} /></td>
                {hay
                  ? <><td>{(p!.unidades ?? 1) > 1 ? `${p!.unidades} × ` : ''}{fmtNum(p!.kva!, 0)} kVA
                      <br /><small className="muted">{p!.norma}</small></td>
                    <td className="num">{fmtNum(p!.po_w ?? 0, 0)} / {fmtNum(p!.pc_w ?? 0, 0)}</td>
                    <td className="num">{fmtNum(p!.io_pct ?? 0, 2)} / {fmtNum(p!.uk_pct ?? 0, 1)}</td>
                    <td className="num">{fmtNum(p!.carga_pct_prevista ?? 0, 0)} %</td></>
                  : <td colSpan={4}><small className="muted">Sin propuesta: {p?.motivo ?? 'sin datos'}.</small></td>}
              </tr>
            );
          })}</tbody>
        </table>
      </div>
      {fichas?.falta && <p className="small">Sin propuesta: {fichas.falta}.</p>}
      {(fichas?.avisos ?? []).map((a) => <p key={a} className="small">{a}</p>)}
      {conPropuesta.length > 0 && (
        <div className="row">
          <button className="btn btn-pf" disabled={Boolean(motivoBoton)} title={motivoBoton || undefined}
            onClick={implementar}>Implementar transformadores ({marcadas.size})</button>
          <small className="muted">Se cambian en «Sin proyecto», en su variación SED_NTP_{inf.project}; el «Caso base»
            conserva los kVA del archivo. Con un tipo propio de la ficha
            {fichas?.umbral_carga_pct ? ` (máxima al ${fmtNum(fichas.umbral_carga_pct, 0)} % o menos)` : ''}; los tipos
            existentes no se tocan. Después se vuelve a calibrar.</small>
        </div>
      )}
    </div>
  );
}

/**
 * Spec 032, RF-16 a RF-19: los conductores con los parámetros de su ficha en «Sin proyecto», con
 * el valor del archivo (el del «Caso base») y el de la ficha, por código.
 */
function ConductoresConFicha({ r }: { r: ConductoresFicha }) {
  if (r.error) return <p className="alert alert-warn">{r.error}</p>;
  if (r.aviso && !r.cambios.length) return <p className="small muted">{r.aviso}</p>;
  return (
    <div className="table-wrap">
      <strong>Conductores con su ficha en «Sin proyecto»{r.variacion ? ` (variación ${r.variacion})` : ''}:
        {' '}{cuenta(new Set(r.cambios.map((c) => c.codigo)).size, 'código', 'códigos')}</strong>
      <p className="small muted">El «Caso base» sigue con los parámetros del archivo.</p>
      {r.cambios.length > 0 && (
        <table className="small">
          <thead><tr><th>Código</th><th>Parámetro</th><th className="num">Archivo</th><th className="num">Ficha</th>
            <th className="num">Variación</th><th className="num">Tramos</th><th className="num">km</th><th>Fuente</th></tr></thead>
          <tbody>{r.cambios.map((c) => (
            <tr key={`${c.tipo}-${c.parametro}`}>
              <td className="mono">{c.codigo}</td><td className="mono">{c.parametro}</td>
              <td className="num">{fmtNum(c.archivo, 4)} {c.unidad}</td><td className="num">{fmtNum(c.ficha, 4)} {c.unidad}</td>
              <td className="num">{c.variacion_pct === null ? '—' : `${fmtNum(c.variacion_pct, 1)} %`}</td>
              <td className="num">{c.tramos}</td><td className="num">{fmtNum(c.km, 2)}</td>
              <td className="muted">{c.fuente}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
      {r.sin_ficha.length > 0 && <p className="small">Sin ficha (quedan como en el archivo): {r.sin_ficha.join(', ')}.</p>}
      {r.omitidos.map((o) => <p key={o.tipo} className="small">{o.codigo}: {o.motivo}.</p>)}
      {r.rechazos.map((t) => <p key={t} className="small">{t}.</p>)}
    </div>
  );
}

/** Spec 020, RF-60 a RF-62: cada cambio en la red, lo original existente y lo nuevo. */
function CambiosEnLaRed({ filas }: { filas: CambioEnLaRed[] }) {
  const pot = (p: number | null, u: string) => (p === null ? '—' : `${fmtNum(p, u === 'pu' ? 3 : 0)} ${u}`);
  return (
    <div className="table-wrap">
      <strong>Cambios en la red: {filas.length}</strong>
      <table className="small">
        <thead><tr><th>SED</th><th>Elemento</th><th>Original existente</th><th>Potencia instalada</th>
          <th>Nuevo</th><th>Potencia nueva</th><th>Motivo</th></tr></thead>
        <tbody>{filas.map((f) => (
          <tr key={`${f.clase}-${f.elemento}`}>
            <td className="mono">{f.sed || '—'}</td><td className="mono">{f.elemento}</td>
            <td>{f.original.descripcion}</td><td className="num">{pot(f.original.potencia, f.original.unidad)}</td>
            <td>{f.nuevo.descripcion}</td><td className="num">{pot(f.nuevo.potencia, f.nuevo.unidad)}</td>
            <td className="muted">{f.motivo}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

/** Spec 020, RF-24, RF-26, RF-32: lo que se cambió y si la recalibración salió válida. */
function TransformadoresImplementados({ inf }: { inf: AjusteInforme }) {
  const t = inf.transformadores_implementados!;
  const r = inf.resultado_transformadores;
  const ok = r?.status === 'VALIDO';
  return (
    <div className={!r ? 'alert alert-warn' : ok ? 'alert alert-ok' : 'alert alert-error'}>
      <strong>Transformadores nuevos en «Sin proyecto»: {t.cambios.length}</strong>
      {r && <p>{ok ? 'La calibración salió válida con ellos.'
        : `Se quedan, pero no salió: ${r.motivos.join('; ')}.`}</p>}
      {!r && t.cambios.length > 0 && <p>Quedan en la red; falta calibrar.</p>}
      {t.cambios.length > 0 && (
        <ul className="small">{t.cambios.map((c) => (
          <li key={c.sed}><strong>{c.sed}</strong> ({c.transformador}): {c.antes.unidades} × {fmtNum(c.antes.kva, 0)} kVA
            ({c.antes.tipo ?? '—'}) → {c.despues.unidades} × {fmtNum(c.despues.kva, 0)} kVA ({c.despues.tipo})</li>
        ))}</ul>
      )}
      {t.omitidas.length > 0 && (
        <ul className="small">{t.omitidas.map((o) => <li key={o.sed}>{o.sed}: no cambiado, {o.motivo}.</li>)}</ul>
      )}
    </div>
  );
}
