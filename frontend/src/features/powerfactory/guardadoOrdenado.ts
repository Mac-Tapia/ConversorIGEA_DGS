/**
 * 072:RF-45 (revisión de 1d, 18-11): el proyecto y los alimentadores elegidos se guardan en el espacio con PUT /options,
 * al momento en pantalla (optimista) y después con la respuesta del servidor. Cada respuesta se aplicaba aunque hubiera
 * otro envío más nuevo en vuelo: clic A, clic B, llega A y la pantalla vuelve a [A]; el clic C partía de [A] y B se
 * perdía aunque se había visto marcado. Y un fallo restauraba un estado viejo, también de otro espacio.
 *
 * Aquí solo la respuesta (o el fallo) del ÚLTIMO envío toca la pantalla, y solo si el espacio sigue siendo el mismo.
 *
 * Y cada envío sale cuando termina el anterior: el servidor atiende cada PUT en su propio hilo, así que dos en vuelo
 * podían aplicarse al revés. La e2e F11 y F14 del 09-12, con la máquina cargada: tras elegir el proyecto (lista vacía)
 * se marcó A1, el servidor pudo guardar A1 y después la lista vacía, y la pantalla quedaba en «0 de 1 marcados». En
 * fila, la respuesta del último ya trae los anteriores.
 */
export interface ConOpciones {
  id: string;
  options?: object | null;
}

/** El contador de envíos y la fila del último; vive en un ``useRef`` del componente, entre renders. */
export interface SecuenciaGuardado {
  current: number;
  cola?: Promise<void>;
}

export function crearGuardado<W extends ConOpciones>(
  leer: () => W,
  fijar: (w: W) => void,
  enviar: (id: string, cambio: Record<string, unknown>) => Promise<W>,
  secuencia: SecuenciaGuardado,
): (cambio: Record<string, unknown>) => Promise<void> {
  return (cambio) => {
    const actual = leer();
    fijar({ ...actual, options: { ...(actual.options ?? {}), ...cambio } });
    const mio = ++secuencia.current;
    const vigente = () => mio === secuencia.current && leer().id === actual.id;
    // La fila nunca queda rechazada: el fallo de un envío lo atiende su propio manejador y el siguiente sale igual.
    const hecho = (secuencia.cola ?? Promise.resolve()).then(() => enviar(actual.id, cambio)).then(
      (respuesta) => { if (vigente()) fijar(respuesta); },
      () => { if (vigente()) fijar(actual); },
    );
    secuencia.cola = hecho;
    return hecho;
  };
}
