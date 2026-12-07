# Spec 008 — Pestaña «Cargas en DIgSILENT» en tres pasos

Estado: cumplida (ampliada el 2026-12-06 por orden del usuario: los avisos plegados desde el tercero, RF-32, T11) · cumplida (reabierta el 2026-11-20 por el diagnóstico de «no converge» tras una calibración no válida: RF-30 y RF-31, T10) · cumplida (2026-11-08: T7 confirmada por el usuario en DIgSILENT con PRUEBA_007; revisión 033 del 2026-10-29) · aprobada (2026-10-10) · Fecha: 2026-10-10 · Origen: uso real con SI293, 2026-10-10

## Contexto y objetivo

El operador trabaja sobre un proyecto que ya está en DIgSILENT, en este orden (usuario,
2026-10-10):

1. Elige el proyecto de DIgSILENT.
2. Calibra: busca la máxima de cabecera de cada alimentador del proyecto (uno o varios),
   sube los clientes importantes como demandas fijas y reparte el resto por kVA hasta
   que la cabecera dé la máxima (spec 006).
3. Verifica que el flujo de carga converge con la red calibrada y, solo entonces,
   integra lo nuevo: demandas en bloque, una carga nueva y cargas nuevas en bloque. Las
   tres son optativas, pero cada una tiene que funcionar cuando se usa.

La pestaña de hoy no sigue ese orden: tiene el paso 2 «Qué aplicar» antes de los
alimentadores, la calibración al final y solo para un alimentador, y la pestaña no se
ve hasta cargar entradas en el espacio, aunque no las use (spec 004, RF-1). Además, el
2026-10-10 «Ajustar SI293 a la máxima» terminó con «el guion terminó con el código 1 sin
dejar informe»: un error inesperado del guion se perdía en el Registro.

## Usuarios / actores

- Ingeniero de planificación que, desde la web, calibra y amplía un proyecto existente
  de DIgSILENT.
- DIgSILENT PowerFactory 2024, por su API de Python, en el carril `powerfactory`.

## Historias de usuario

- H1: Como ingeniero quiero abrir la pestaña de cargas sin convertir nada, porque trabajo
  sobre un proyecto que ya está en DIgSILENT.
- H2: Como ingeniero quiero calibrar todos los alimentadores del proyecto de una vez,
  para no repetir el ajuste uno a uno.
- H3: Como ingeniero quiero comprobar que la red calibrada converge antes de integrar
  cargas, para no estudiar cargas sobre una red que no resuelve.

## Requisitos funcionales (EARS)

Acceso

- RF-1: EL SISTEMA mostrará la pestaña «Cargas en DIgSILENT» aunque el espacio no tenga
  entradas cargadas.
- RF-2: MIENTRAS el espacio no tenga entradas cargadas, EL SISTEMA ocultará las pestañas
  que las necesitan.

Pasos

- RF-3: EL SISTEMA presentará la pestaña en tres pasos numerados: «1 · Proyecto de
  DIgSILENT», «2 · Alimentadores y calibración» y «3 · Integración de nuevas».

Paso 1 — Proyecto

- RF-4: CUANDO se han leído los proyectos, EL SISTEMA permitirá filtrarlos escribiendo
  parte de su ruta y elegir uno de la lista filtrada.
- RF-5: SI el filtro no deja ningún proyecto, ENTONCES EL SISTEMA dirá que ninguno
  coincide.

Paso 2 — Alimentadores y calibración

- RF-6: CUANDO se elige un proyecto, EL SISTEMA marcará todos sus alimentadores, que el
  operador podrá desmarcar y ordenar.
- RF-7: EL SISTEMA usará los alimentadores marcados para la calibración y para la
  integración.
- RF-8: CUANDO el operador busca los medidores, EL SISTEMA los buscará en el libro de
  medidores para cada alimentador marcado.
- RF-9: SI un alimentador marcado no está en el libro de medidores, ENTONCES EL SISTEMA lo
  dirá con su nombre y dejará escribir su medidor a mano.
- RF-10: EL SISTEMA buscará la máxima de cabecera de todos los medidores elegidos en un
  solo trabajo.
- RF-11: EL SISTEMA cruzará los clientes importantes de los alimentadores marcados.
- RF-12: CUANDO el operador ajusta, EL SISTEMA ajustará uno tras otro, en un solo
  trabajo, cada alimentador marcado que tenga máxima, cada uno en su propia variación.
  Cambiado por 021:RF-54 (2026-10-17): los de un proyecto se calibran a la vez.
- RF-13: SI un alimentador tiene más de un medidor con máxima, ENTONCES EL SISTEMA pedirá
  el medidor de su cabecera antes de ajustar.
- RF-14: SI el ajuste de un alimentador falla o no cuadra, ENTONCES EL SISTEMA seguirá
  con el siguiente y lo informará en ese alimentador.
  Cambiado por 021:RF-57: el que no se puede preparar queda fuera; los demás, juntos.
- RF-15: SI el operador cancela el ajuste, ENTONCES EL SISTEMA terminará el alimentador
  en curso y no empezará otro.
  Cambiado por 021:RF-58: cancelar termina la calibración del proyecto entero.
- RF-16: EL SISTEMA mostrará el informe del ajuste por alimentador.
- RF-17: SI un guion de DIgSILENT de esta pestaña termina por un error inesperado,
  ENTONCES EL SISTEMA escribirá un informe con el tipo y el mensaje del error, que la web
  mostrará en lugar de «sin dejar informe».

Paso 3 — Integración de nuevas

- RF-18: EL SISTEMA permitirá verificar la convergencia del proyecto, con las variaciones
  que tenga activas, sin escribir en él.
- RF-19: CUANDO termina la verificación, EL SISTEMA informará si el flujo converge, las
  tensiones mínima y máxima y lo que entra por la cabecera de cada alimentador marcado.
- RF-20: MIENTRAS el último flujo del proyecto elegido —verificación, ajuste aplicado o
  integración aplicada— no haya convergido, EL SISTEMA no permitirá aplicar la integración y dirá por qué.
- RF-21: EL SISTEMA permitirá simular la integración aunque la red no esté verificada.
- RF-22: EL SISTEMA presentará la integración en tres partes optativas, en este orden:
  «3.1 Demandas en bloque», «3.2 Una carga nueva» y «3.3 Cargas nuevas en bloque».
- RF-23: EL SISTEMA permitirá revisar y aplicar cualquier combinación no vacía de las tres
  partes.
- RF-24: CUANDO se aplica la integración, EL SISTEMA aplicará en cada alimentador las
  demandas en bloque, después la carga nueva del formulario y después las del libro.

Cambio del 2026-10-31 (usuario: «en este numeral de una sola carga nueva debe haber campos
para ingresar desde web de forma manual como la potencia, coordenadas UTM X Y, factor de
potencia editable por defecto 0,98 y un botón para conectar al NMT más cercano» y «un campo
debe haber para el nombre de la carga nueva»):

- RF-25: EL SISTEMA mostrará los campos de la carga nueva en el propio numeral 3.2, sin
  ventana aparte: nombre de la carga nueva, código de la SED (optativo; en blanco, la carga
  se llama por su nombre), alimentador (uno de los del proyecto), potencia activa (kW),
  factor de potencia y coordenadas UTM X e Y. El nombre es la columna «nombre»/«descripción»
  del libro de cargas nuevas.
- RF-26: (cambia 004:RF-47) EL SISTEMA pedirá a la vista la ubicación en UTM (CoordX/CoordY,
  en el CRS del espacio o del perfil de empresa); Lat/Lon, la barra forzada, el kVA del
  transformador, el tipo de línea y la tensión de baja irán plegados. SI no hay CRS de
  origen, ENTONCES EL SISTEMA lo dirá junto a las coordenadas UTM.
- RF-27: EL SISTEMA propondrá un factor de potencia de 0,98, que el operador puede cambiar;
  los números se aceptan con coma o con punto decimal.
- RF-28: CUANDO el operador pulsa «Conectar al NMT más cercano», EL SISTEMA simulará en
  DIgSILENT solo esa carga sobre su alimentador, sin escribir en el proyecto, y mostrará en
  el numeral 3.2 el nodo de media tensión donde se conectaría, a qué distancia y con qué
  criterio (el mismo de 016:RF-78 que usa la aplicación).
- RF-29: (amplía RF-19, con la regla de 063:RF-43 y RF-44) EL SISTEMA juzgará las tensiones mínima y máxima del
  flujo entre las barras con tensión, en media tensión si las hay, y dirá aparte las barras sin tensión (islas
  sin fuente, como la de un tramo fuera de servicio abierto por sus dos extremos, 080:RF-55): una barra a 0 p.u.
  no es la tensión mínima del alimentador.

Ampliación del 2026-11-20 (diagnóstico `PM_IMPL/DIAG_NOCONV`): tras una calibración no válida la
verificación decía «no converge» con solo `return_code 1`; DIgSILENT decía que el Newton agotaba
las iteraciones, y la causa era `SED_NTP_` apagada (083:RF-29, 064:RF-11).

- RF-30: (amplía RF-19, con 025:RF-66) CUANDO el flujo de la verificación no converge, EL SISTEMA
  dirá en el informe y en la tarjeta de convergencia de la web lo que informa DIgSILENT de ese flujo
  (sus errores y advertencias), plegado si son más de dos líneas.
- RF-31: (amplía RF-19, sin cambiar RF-18) SI existen `Fichas_<proyecto>` o `SED_NTP_<proyecto>` y
  no están activas, ENTONCES la verificación y la lectura del gemelo lo avisarán sin activarlas:
  cuántos transformadores tiene su etapa y, leído sin activar, cuántos quedan por encima del 100 %
  con lo activo; la web lo enseña en la tarjeta de convergencia.
- RF-32: (amplía RF-30, usuario, 2026-12-06) CUANDO una tarjeta de la web tenga más de dos avisos (lectura de
  un libro, de un plan, de la demanda o de las entradas de un estudio), EL SISTEMA los enseñará plegados en una
  sola línea con su número, sin repetidos, y el detalle al desplegarla; con uno o dos, a la vista. Ningún aviso
  ocupa su propio globo cuando hay más de dos.

## Casos límite

- Proyecto con un solo alimentador: el paso 2 funciona igual, con uno.
- Proyecto con muchos alimentadores: sin tope fijo; el ajuste los recorre en un trabajo.
- Alimentador sin medidor en el libro ni a mano: no se ajusta y se dice.
- Misma SED en el formulario y en el libro de cargas nuevas: se crea la del formulario y
  la del libro se informa como repetida (spec 004, RF-15).
- Lecturas de proyectos de antes de la spec 005, sin ruta: se filtra por el nombre.

## Fuera de alcance

- Una variación por carga nueva y la base del ajuste (spec 007).
- Importar a DIgSILENT un fichero `.pfd` desde la web.
- Volver a ajustar después de integrar cargas.

## Criterios de finalización

- `grep -rnoE "008:RF-[0-9]+" tests | sort -u` lista RF-1 a RF-32.
- Suite completa en verde, también las pruebas de las specs 004, 006 y 007.
- `npx tsc --noEmit -p .` y `npm run build` en `frontend/` correctos.
- Prueba real en DIgSILENT con un proyecto de dos alimentadores, a cargo del usuario.
