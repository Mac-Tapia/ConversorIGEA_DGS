// 117:RF-7, RF-12, RF-22, RF-23 (T13): sin DIgSILENT, la web calibra y estudia con el motor abierto. Lo que decide el
// servidor (qué estudio ofrece, si un alimentador cuadra) llega hecho; aquí solo se ordena para enseñarlo.

/** Lo mínimo de una fila de la tabla de alimentadores para saber si está convertido. */
export interface FilaConvertible { feeder: string; conversion: { status: string | null } | null }

/** Los alimentadores convertidos del espacio, en el orden de la tabla: los que tienen red para el motor abierto. */
export function alimentadoresConvertidos(filas: FilaConvertible[] | undefined): string[] {
  // Antes de leer la tabla del espacio (o en un contexto sin ella) no hay ninguno.
  return (filas ?? []).filter((f) => f.conversion?.status === 'ok').map((f) => f.feeder);
}

/** Lo que se enseña de cada alimentador de una calibración abierta, con las claves del informe de DIgSILENT. */
export interface FilaCalibracionAbierta {
  alimentador: string; objetivoKw: number | null; cabeceraKw: number | null; desvioPct: number | null;
  cuadrado: boolean; estado: string; motivo: string;
}

interface InformeAbierto {
  status?: string; cuadrado?: boolean; motivo?: string;
  objetivo?: { kw?: number | null } | null; cabecera?: { kw?: number | null } | null; desvio?: { kw?: number | null } | null;
}

/** 117:RF-12: una fila por alimentador calibrado y otra por cada uno que quedó sin máxima, con su motivo. */
export function filasDeCalibracion(cal: { informes: Record<string, unknown>; sin_maxima?: Record<string, string> }):
  FilaCalibracionAbierta[] {
  const filas: FilaCalibracionAbierta[] = Object.entries(cal.informes).map(([alimentador, valor]) => {
    const inf = valor as InformeAbierto;
    const desvio = inf.desvio?.kw;
    return {
      alimentador, objetivoKw: inf.objetivo?.kw ?? null, cabeceraKw: inf.cabecera?.kw ?? null,
      desvioPct: typeof desvio === 'number' ? desvio * 100 : null, cuadrado: Boolean(inf.cuadrado),
      estado: inf.status ?? '', motivo: inf.motivo ?? '',
    };
  });
  for (const [alimentador, motivo] of Object.entries(cal.sin_maxima ?? {})) {
    filas.push({ alimentador, objetivoKw: null, cabeceraKw: null, desvioPct: null, cuadrado: false,
      estado: 'SIN_CALIBRAR', motivo });
  }
  return filas.sort((a, b) => a.alimentador.localeCompare(b.alimentador));
}

/** 117:RF-22: los estudios que el motor abierto ofrece en este equipo; los demás, aparte, con su motivo. */
export function estudiosOfrecidos(estudios: { estudio: string; ofrecido: boolean; motivo: string }[]):
  { ofrecidos: string[]; no: { estudio: string; motivo: string }[] } {
  return {
    ofrecidos: estudios.filter((e) => e.ofrecido).map((e) => e.estudio),
    no: estudios.filter((e) => !e.ofrecido).map((e) => ({ estudio: e.estudio, motivo: e.motivo })),
  };
}

/** 117:RF-23: el motor que calculó un estudio guardado, con su versión, o por qué no se calculó. */
export function motorDelEstudio(e: { entregado?: string | null; motores?: Record<string, Record<string, unknown>>;
  notas?: string[] }): string {
  if (!e.entregado) return `sin calcular: ${(e.notas ?? []).join('; ') || 'sin motivo'}`;
  const m = e.motores?.[e.entregado] ?? {};
  const motor = String(m.motor ?? e.entregado);
  return m.version ? `${motor} ${String(m.version)}` : motor;
}
