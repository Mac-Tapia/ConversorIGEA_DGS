/** 115:RF-8: los resultados del flujo con la variable de DIgSILENT y la unidad del catálogo
 * (`dominio/variables_resultado.py`), los mismos en las tablas, la leyenda del plano y los informes. La prueba
 * `test_catalogo_pf.py -k rf8` comprueba que esta lista es la del catálogo. */
export const VARIABLES_RESULTADO = {
  tension: { nombre: 'Tensión', variable: 'm:u', unidad: 'p.u.' },
  corriente: { nombre: 'Corriente', variable: 'm:I:bus1', unidad: 'A' },
  cargabilidad: { nombre: 'Cargabilidad', variable: 'c:loading', unidad: '%' },
  potencia_activa: { nombre: 'Potencia activa', variable: 'm:Psum:bus1', unidad: 'kW' },
  potencia_reactiva: { nombre: 'Potencia reactiva', variable: 'm:Qsum:bus1', unidad: 'kvar' },
  perdidas: { nombre: 'Pérdidas', variable: 'c:Ploss', unidad: 'kW' },
} as const;

export type ClaveResultado = keyof typeof VARIABLES_RESULTADO;

/** «Tensión (p.u.)», o con otro nombre («Cabecera (kW)»); la variable de DIgSILENT va en `title`. */
export function encabezado(clave: ClaveResultado, nombre?: string): { texto: string; title: string } {
  const v = VARIABLES_RESULTADO[clave];
  return { texto: `${nombre ?? v.nombre} (${v.unidad})`, title: v.variable };
}

/** El nombre de una magnitud del plano («tension») o la clave tal cual si no es un resultado del flujo. */
export function nombreDe(clave: string): string {
  return clave in VARIABLES_RESULTADO ? VARIABLES_RESULTADO[clave as ClaveResultado].nombre : clave;
}
