# Spec 099 — Cargas del libro duplicadas por el nombre del cliente

Estado: cumplida (2026-12-07: RF-13, el bloque es el del libro, T10; RF-14, a 25 m es la misma salvo el incremento, T11. 2026-12-07: RF-9 y RF-11 en el guion, T9. 2026-12-06: RF-12, el punto de la otra fila del mismo cliente, T8. 2026-12-03: RF-11, una variación por fila, con su código y sus pruebas, T7. 2026-11-08: T3 en DIgSILENT con CA191 + CHN192) · Fecha: 2026-11-07 · Origen: usuario, 2026-11-07, estudio de CA191 + CHN192: «considera uno solo de
Tierra Larga, la CH_23; la otra es duplicado; los duplicados no deben considerarse» y «debe hacer la comparativa con el
nombre del cliente».

## Contexto y objetivo

El libro de planificación `NuevosclientesMayoresv3.xlsx` trae dos filas de Tierra Larga en CA191: CH_20,
«SU-1770KW-Tierra Larga - Distrito el Camen- Provincia de chincha» (1 770 kW), y CH_23, «SU-1390KW-TierraLarga-Chincha»
(1 390 kW), del mismo expediente y a 2,6 km una de otra. 040:RF-1 solo une dos filas del mismo alimentador a 1 m o menos,
así que se creaban las dos y el alimentador recibía 3 160 kW de un solo cliente. El objetivo es reconocer el mismo cliente
por su nombre, en cualquier libro y de cualquier distribuidora, y quedarse con una sola fila: la última, que es la versión
vigente de la solicitud.

## Usuarios / actores

Operador que aplica las cargas nuevas en bloque desde la web («Cargas en DIgSILENT», 007 y 040).

## Requisitos funcionales (EARS)

- RF-1: ANTES de crear las cargas nuevas, EL SISTEMA tratará como el mismo cliente dos filas del mismo alimentador del
  libro cuyos nombres sean del mismo cliente (RF-2): creará solo la última del libro, no creará las anteriores y el informe
  dirá de cada una cuál es la que cuenta.
- RF-2: EL SISTEMA dará dos nombres por del mismo cliente cuando, quitadas las tildes, los signos, la potencia («1770KW»,
  «1,39 MW»), los números y las palabras que no distinguen a un cliente (tipo de solicitud, razón social y conectores),
  todas las palabras que distinguen al más corto estén en el otro, contando como una las palabras que un nombre escribe
  juntas y el otro separadas («TierraLarga» y «Tierra Larga»). Con una sola palabra distintiva, solo si los dos nombres
  son iguales: usuario, 2026-11-07, «PREDIO SUBLOTE N°01-FUNDO YANACA» y «YANACA» son clientes distintos.
- RF-3: Dos filas con el mismo cliente en alimentadores distintos del libro no son duplicadas (como 040:RF-2).
- RF-4: CUANDO dos filas del mismo alimentador están a 1 m o menos una de otra (040:RF-1), EL SISTEMA conservará también
  la última del libro. Cambia 040:RF-1, que conservaba la primera (usuario, 2026-11-07: «la última del libro»).
- RF-5: SI una variación de carga nueva ya creada guarda una fila que deja de contar por RF-1 o RF-4, ENTONCES EL SISTEMA
  la desactivará y la eliminará como 040:RF-6, solo si es una variación de carga nueva (040:RF-8), y lo dirá en el informe.
- RF-6: EL SISTEMA no usará nombres de clientes, de alimentadores ni de empresas en el código: las palabras que no
  distinguen a un cliente son del castellano de cualquier libro de solicitudes.
- RF-7: CUANDO el operador carga el libro de cargas nuevas en la web, EL SISTEMA mostrará en el plan, antes de simular
  o aplicar, cada fila repetida de los alimentadores o del sistema que se trabaja: la que no se crea, sus kW, la que
  cuenta, sus kW y si es por el mismo cliente o por el mismo punto (usuario, 2026-11-07: «en la web se debe informar al
  momento de cargar cuáles se repiten de ese alimentador o sistema que está trabajando»).

- RF-8: EL SISTEMA quitará del plan, al cargar el libro, las filas repetidas (RF-1, RF-4) de los alimentadores
  marcados: no llegarán a DIgSILENT. De una repetida solo viajará lo necesario para borrar la variación de
  carga nueva que se le creó antes (RF-5), que se buscará por su nombre o, si no, por su mismo punto (014:RF-30).
  Usuario, 2026-11-07: «no debe ir a DIgSILENT lo duplicado; eso debe bloquearse al momento de cargarlo; no se debe
  hacer trabajo doble ni gastar recursos». CH_20 se había creado el 2026-11-05 con su descripción y, buscada solo por
  su sigla, su variación quedaba activa y con CH_23 el flujo de «Cargas nuevas» no convergía.

## Relación con otras specs

- Amplía 040:RF-1 (mismo punto) con el nombre del cliente y cambia cuál de las dos cuenta (RF-4).
- 040:RF-3 (ampliación de una SED existente) se mira después: la fila que cuenta puede ser una ampliación.

## Criterios de aceptación

- En el libro real, solo CH_20 → CH_23 (CA191), NA_28 → NA_36 (NA293) y NA_19 → NA_35 (NA295); YANACA no sale.
- RF-9: CUANDO el libro trae el expediente de cada solicitud (columna «EXP» o «Expediente»), EL SISTEMA tratará como
  cargas distintas dos filas con expedientes distintos aunque repitan el cliente (RF-1, RF-4); por el punto manda RF-14.
  La segunda carga del mismo nombre se nombrará con su expediente, recortando antes el nombre para que el expediente
  quepa en los 40 caracteres de DIgSILENT. Usuario, 2026-12-03, con el libro V4 de solicitudes: «no existen
  duplicados»; SUREXPORT (PA217) va con dos expedientes y 1900 y 1600 kW, y la segunda se rechazaba por repetir el
  nombre. Pisco (2026-12-07): el nombre recortado de la segunda era el de la primera.
- RF-10: EL SISTEMA saltará, con un aviso, la fila con demanda sin cliente, alimentador, barra ni expediente: es la fila
  de totales al pie del libro (V4, 2026-12-03), no una carga, y salía como error «sin barra ni coordenadas».
- RF-11: EL SISTEMA no dará a dos filas del libro la misma variación de carga nueva: la que lleva el nombre entero de la
  fila es de esa fila y otra no la tomará por su nombre recortado (040:RF-12), la que una fila reemplaza (004:RF-76) no la
  reutilizará otra, y una carga creada con otro expediente (guardado en su huella) no es la de la fila. Nasca
  (2026-12-03): dos filas del mismo cliente en NA205, con expedientes distintos, quedaron las dos activas: la primera
  reemplazaba la variación anterior y la segunda, con el nombre recortado igual, la reutilizaba. La variación que una
  fila reutiliza tampoco la toma ni la borra otra fila del mismo envío, ni siquiera la que sale duplicada: Pisco
  (2026-12-07), la segunda de SUREXPORT pedía borrar la variación que reutilizaba la primera.
- RF-12: SI una fila del libro no trae barra ni coordenadas y otra fila del mismo cliente (RF-2) y del mismo alimentador
  sí las trae, ENTONCES EL SISTEMA le dará el punto de esa otra fila y lo dirá en un aviso con las dos filas. Pisco
  (2026-12-06): la primera solicitud de SUREXPORT en PA217, de 1 900 kW, no repetía sus coordenadas y se omitía.
- RF-13: CUANDO se aplique un libro de cargas nuevas, EL SISTEMA retirará, con su variación, cada carga nueva que el
  conversor creó en un alimentador marcado y que ninguna fila del libro reclama ya: la fila reclama la carga cuya
  huella guarda su expediente y, sin ninguna, la de su nombre (o la recortada para su sufijo) en su alimentador, si su
  huella no guarda otro expediente. Toda fila del libro cuenta, también la que sale con error; sin libro (la carga del
  formulario) no se retira nada, y una carga sin huella no se toca. El informe lo dice carga a carga. Pisco
  (2026-12-07): el libro v2_1 deja una sola solicitud de SUREXPORT (PA217), Huayruro (AL209) y Castrovirreyna (CHI201),
  y las del libro anterior (1 900, 1 000 y 405 kW) seguían activas en «Cargas nuevas» y «Con proyecto».
- RF-14: EL SISTEMA tratará como la misma carga nueva dos que estén a 25 m o menos en el mismo alimentador, en el libro
  (cuenta la última, RF-4) y frente a las ya creadas en DIgSILENT (se reutiliza la creada o, si cambió, se reemplaza
  en el punto del libro: la conexión va precisa en su coordenada, 004:RF-76), SALVO que una de las dos sea un
  incremento de potencia: entonces van las dos. El incremento lo dice el tipo de la solicitud (columna «DOCUMENTO» o
  «Tipo de solicitud»: «Incremento de potencia», «Ampliación de carga»; «Ampliación vigencia de proyecto» no lo es) y,
  sin esa columna, la descripción («AMPC …», «AMP …», «AMPLIACION DE CARGA …», «Incrementar …», 040:RF-14); la carga
  creada lo guarda en su huella. Usuario (2026-12-07): «la comparación para inserción puede ser en radio de 100 metros:
  si está una carga nueva, entonces es duplicado», y luego «ponle 25 metros»; «si es incremento se meten ambos» y «la columna DOCUMENTO … para ver
  si es incremento de potencia o factibilidad, para eliminar por estar cercanas las coordenadas»; MACHU PICCHU FOODS SAC
  (AL209) es un incremento y su nombre no lo dice.

- `grep -rnoE "099:RF-[0-9]+" tests | sort -u` lista RF-1 a RF-14.
