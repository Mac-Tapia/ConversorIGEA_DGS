// 008:RF-32 (usuario, 2026-12-06): los avisos de lectura de un libro o de un plan van plegados. El libro de cargas nuevas
// de Nasca dejó 117 avisos «sin kVAR ni FP» y «sin kVA_instalado», uno por globo, y la pestaña entera era una pared
// amarilla que tapaba el botón de aplicar. Hasta dos se ven; desde el tercero, una línea con su número y el detalle al
// desplegarla, como ya hacía la convergencia con lo que informa DIgSILENT (008:RF-30).

/** Cuántos avisos se ven sin desplegar. */
export const AVISOS_A_LA_VISTA = 2;

/** Los avisos sin repetir, en su orden. */
export function avisosUnicos(avisos: readonly string[]): string[] {
  return [...new Set(avisos.filter((a) => a && a.trim()))];
}

export function AvisosPlegables({ avisos, clase = 'alert alert-warn', titulo }: {
  avisos: readonly string[];
  /** La clase de cada aviso a la vista (y de la línea plegada). */
  clase?: string;
  /** Qué son, para la línea plegada: «avisos del libro». Por defecto, «avisos». */
  titulo?: string;
}) {
  const unicos = avisosUnicos(avisos);
  if (unicos.length === 0) return null;
  if (unicos.length <= AVISOS_A_LA_VISTA) return <>{unicos.map((a) => <p key={a} className={clase}>{a}</p>)}</>;
  return (
    <details className={`avisos-plegables ${clase}`}>
      <summary>{unicos.length} {titulo ?? 'avisos'}: ver el detalle</summary>
      <ul className="small">{unicos.map((a) => <li key={a}>{a}</li>)}</ul>
    </details>
  );
}
