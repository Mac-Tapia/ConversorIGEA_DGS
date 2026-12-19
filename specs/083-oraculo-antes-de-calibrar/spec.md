# Spec 083 — El oráculo antes de calibrar y recalibrar

Estado: cumplida (2026-12-04: T26 en DIgSILENT, NA205 de Nasca con el oráculo en sus zonas; reabierta y cerrada el 2026-11-19 con MEJ3-CALIB por orden del usuario) · Fecha: 2026-11-03 · Origen: petición del usuario

## Contexto y objetivo

Usuario, 2026-11-03: «debería ingresar el PINN como oráculo antes de calibrar y recalibrar para que sean más rápidas las
calibraciones en DIgSILENT» y «de qué sirve si lanzas de nuevo con los mismos problemas, no es eficiente». Hasta hoy cada intento
de la calibración era un flujo en DIgSILENT, hasta 30 por pasada, en un sistema de 22 alimentadores y unas 5 000 barras.

La búsqueda de factores corre primero en el oráculo y DIgSILENT arranca de lo hallado. DIgSILENT sigue siendo la referencia: el
oráculo propone el arranque, nunca da una calibración por buena (024, principio 1). No se entrena ningún modelo.

## Requisitos funcionales (EARS)

- RF-1: CUANDO se calibra o recalibra un proyecto, EL SISTEMA buscará antes con el oráculo el factor de cada alimentador, con la
  misma búsqueda de la calibración, y DIgSILENT arrancará de esos factores.
- RF-2: EL SISTEMA medirá en el oráculo cada alimentador como lo que consumen sus cargas más las pérdidas de sus ramas.
- RF-3: DONDE haya un PINN promovido cuyo dominio incluya la red, EL SISTEMA lo usará para la tensión; SI la red está fuera de su
  dominio (071:RF-2), ENTONCES decidirá el flujo físico, y dirá cuál usó.
- RF-4: SI el oráculo no converge o falla, ENTONCES EL SISTEMA lo dirá y calibrará con el arranque de siempre: nada se bloquea.
- RF-5: EL SISTEMA guardará en el informe el modelo usado, sus evaluaciones, sus segundos y los factores hallados, para medir la
  ganancia en flujos de DIgSILENT.
- RF-6: (cambiada por RF-37) EL SISTEMA usará este arranque también en un alimentador con central en su tramo, con sus zonas medidas cada una por su lado, y lo dirá.
- RF-7: SI un flujo no converge y ninguno ha convergido, ENTONCES EL SISTEMA probará las escaladas casi en cero; SI tampoco converge,
  la causa no son las escaladas: lo señalará y pasará al remedio siguiente sin gastar los medios caminos. En Pisco (2026-11-03), 15
  de 18 flujos no convergían con 20 SED fijas por encima de su transformador.
- RF-8: CUANDO el guion del sistema termina sin calibración válida y hay SED fijas con transformador propuesto, EL SISTEMA pedirá
  esos transformadores (020) y repetirá la calibración, sin que el operador lo pida.
- RF-9: CUANDO se recalibra, EL SISTEMA arrancará del factor de la última calibración de ese alimentador si el oráculo no halló uno.
- RF-10: EL SISTEMA dejará quieto el factor del alimentador que ya está dentro de tolerancia mientras los demás cuadran.
- RF-11: EL SISTEMA mantendrá cada factor dentro del intervalo donde ya sabe que está la solución (por debajo y por encima del objetivo);
  con otro remedio, ese intervalo se olvida porque la red ya no es la misma.
- RF-12: SI el error de los alimentadores deja de bajar en el cuadre conjunto, ENTONCES EL SISTEMA dará el paso con Broyden, que tiene en
  cuenta cómo un alimentador afecta a otro.
- RF-13: EL SISTEMA hará todo esto igual con uno, varios alimentadores, una SET o un sistema, y dirá en el informe qué método usó.
- RF-14: CUANDO un libro de clientes no traiga «maestro_lib», EL SISTEMA hallará la hoja de cada cliente por su contenido (su código en la
  cabecera de la hoja) y leerá su registro en las dos disposiciones: «FECHA, HORA, EA, ERI, POT» y «día, hora» con el último grupo «EA, ERI,
  ERC, Pot», en la fecha y hora de la barra. En Pisco (2026-11-03) los libros de enero a mayo no lo traen: las fijas iban con la potencia del
  mes, no con la coincidente, y en AL299 y PA297 sumaban más que la medida y pasaban todas a escaladas. Usuario: «la tabla cruzada de fijas
  debe ser también en la máxima fecha de las barras SET».
- RF-16: EL SISTEMA resolverá el oráculo con cualquiera de sus motores (Z-bus, Anderson, Newton con KLU, power-grid-model y OpenDSS) sobre la
  misma red ya factorizada, con la misma salida. Usuario, 2026-11-03: «estas opciones más debes implementar» y «debe adaptar lo ya existente».
- RF-17: POR DEFECTO EL SISTEMA usará el Z-bus y, si no converge, Newton, por lo medido en 5 000 barras: Anderson no mejoró en ningún nivel de
  carga en que convergió; `CSG_MOTOR_FLUJO` elige otro, y el informe dice cuál decidió.
- RF-18: SI un motor no está instalado, ENTONCES EL SISTEMA seguirá con otro: nada se bloquea por un motor.
- RF-19: EL SISTEMA dará con todos los motores las mismas tensiones en una misma red, dentro de 10⁻³ p.u.
- RF-20: DONDE haya oráculo, EL SISTEMA cuadrará y leerá en él las muestras del reparto probabilístico (041) y DIgSILENT confirmará solo el P50, que
  es lo que se escribe; sin oráculo, las muestras irán a DIgSILENT como siempre. Cambia 041:RF-8 en dónde corren los N flujos. En Pisco (2026-11-03), cuando
  por fin cuadró, eran 200 muestras por alimentador con 5 o más fijas, a unos 8 s por flujo: más de una hora. Usuario: «por qué demora la calibración si hemos
  implementado para su mejora».
- RF-21: EL SISTEMA guardará en el informe los segundos de cada etapa de la calibración y los dirá mientras corre, para saber dónde se va el tiempo sin suponerlo.
- RF-22: EL SISTEMA apagará y encenderá las variaciones una sola vez para marcar las cargas de todos los alimentadores, no una por alimentador: cada vez DIgSILENT
  rehace la red. En Pisco (2026-11-03) una calibración pasó minutos sin llegar a su primer flujo.
- RF-23: SI el oráculo no cuadró el arranque, ENTONCES EL SISTEMA lo probará con los factores ya cuadrados en DIgSILENT y, si converge, llevará a él las
  muestras del reparto probabilístico. En Pisco (2026-11-03) el arranque no convergió y las 200 muestras de cada alimentador fueron a DIgSILENT: más de una hora.
- RF-24: EL SISTEMA guardará la entrada del oráculo de la última calibración (grafo, nodos de las SED, ramas y factores) junto a la cola de DIgSILENT del
  equipo, la releerá y dirá dónde quedó o por qué no, para reproducir sin DIgSILENT por qué no converge; nunca va a git.
- RF-25: CUANDO las muestras del reparto probabilístico vayan a DIgSILENT, EL SISTEMA parará al llegar al tope de tiempo
  (`calibracion.reparto_probabilistico.tope_s` del perfil; sin él, 180 s por alimentador) con al menos 20 muestras, escribirá el P50 de las hechas y
  dirá cuántas fueron y por qué. Usuario, 2026-11-03: «si no te hago consulta seguimos esperando algo que nunca hubiera… debes evitar esas cosas».
- RF-26: CUANDO empieza una calibración, EL SISTEMA dejará en 0 los ajustes del flujo que cambian lo que consumen las cargas (`iopt_lev`, `iopt_pq`) que
  vengan de antes, en «Sin proyecto» y en «Con proyecto», y lo dirá; los remedios pueden volver a ponerlos. El caso del operador no se toca. En Pisco (2026-11-03) `iopt_lev=1` heredado hacía que 19 alimentadores cuadraran y
  ninguno quedara válido: SE30037 escribía 2 524 kW y consumía 1 578 kW.
  También vuelven a su valor de partida los demás remedios de la escalera que dejaron pasadas anteriores (`iStepAdapt` a 0,
  `itrlx` sin sus multiplicaciones por 3): en Nasca (2026-12-02) el ComLdf tenía `itrlx=675` (25·3³) e `iStepAdapt=1`.
- RF-27: EL SISTEMA guardará, al terminar cada calibración aunque falle o se cancele, lo que escribió en cada carga; una carga que sigue con eso no es un
  cambio manual (014:RF-10). En Pisco, lo escrito por corridas que no quedaron registradas salía «cambiado a mano» en 73 cargas de AL299 y tapaba a sus
  clientes fijos.
- RF-28: CUANDO el oráculo converge, EL SISTEMA arrancará DIgSILENT de sus factores aunque no cuadre algún alimentador, y nombrará el que no puede
  cuadrar porque sus fijas más sus pérdidas ya pasan de la medida, con las dos cifras. En Pisco (2026-11-03) PA219 (fija de 4 163 kW, medida 4 289 kW)
  quedaba un 2,2 % arriba con sus escaladas casi en cero, y por él se tiraban los factores de los otros 17, que ya estaban dentro del 1 %.
- RF-29: CUANDO empieza una calibración, EL SISTEMA dejará activas en «Sin proyecto» y «Con proyecto» las variaciones del conversor del proyecto
  (`SED_NTP_`, `Fichas_`), y lo dirá si alguna estaba apagada. Una orden que termina con fallo restituye el estado (064:RF-5) y las apaga si las activó ella,
  salvo que la calibración haya dejado grabado el reparto (015:RF-69): entonces se quedan activas (064:RF-11), porque las cargas grabadas son las que
  convergieron con esos transformadores y esas fichas. Choque resuelto el 2026-11-20: la calibración terminó en VIOLACION_FISICA con el reparto grabado
  (código 2), el servidor apagó `SED_NTP_`, las cargas quedaron sobre los kVA del archivo (hasta el 2 048 %) y ni la verificación ni el gemelo
  convergían. 015:RF-69 no cambia; sin nada grabado, la restitución sigue como antes.
  Pisco (2026-11-03): cada calibración no válida deshacía los transformadores puestos; la siguiente veía SE30037 con 300 kVA en vez de 6 × 630 kVA, no
  convergía y los proponía de nuevo, iguales.
- RF-30: SI un alimentador sigue por encima de su medida con las escaladas al mínimo (por debajo del 5 % de su factor inicial) y el exceso no pasa del 10 % de
  sus fijas, ENTONCES EL SISTEMA bajará sus fijas en esa proporción y lo dirá por SED, con lo que tenían y lo que quedan; con más exceso no las toca y lo
  nombra (RF-28). Fijas y medida de cabecera son dos medidas y pueden no ser coherentes. PA219 (Pisco, 2026-11-03): cliente 4 163 kW más 216 kW de pérdidas
  frente a 4 289 kW medidos en cabecera. Usuario: «deben entrar todos, analizar las mediciones y corregirlas».
- RF-15: EL SISTEMA comparará la Q escrita con el margen que deja la precisión de DIgSILENT en el modo P y cos φ (10⁻⁵ de la P), porque con
  un factor de potencia casi 1 un cos φ de precisión simple no reproduce una Q pequeña, y eso no es un fallo del reparto.
  Aclaración (2026-12-03): los factores de Q de las escaladas se dan por iguales hasta un 0,1 % entre sí, la precisión del FP
  medido; LL203 (Nasca) quedó sin validar con 44 de 160 escaladas a 0,09701 frente a 0,09695, sin efecto en el flujo.
- Aclaración de RF-15 (Chincha, 2026-12-18): con un FP casi 1 el margen es el que deja un cos φ de precisión simple, que
  crece al acercarse la Q a cero (hasta 3,5·10⁻⁴ de la P).
- RF-31: CUANDO la calibración se pide en modo automático y en DIgSILENT hay SED fijas sobre su transformador con ficha propuesta,
  EL SISTEMA pondrá esos transformadores en la misma pasada, antes de calibrar, en vez de calibrar en falso y repetir (cambia
  RF-8, que queda como respaldo). En PRUEBA_007 (2026-11-06), SE20497 pedía 1 429 kW en 160 kVA: cada calibración fallaba
  la primera vez y se repetía entera. Usuario: «debe buscar la solución, no seguir intentando».
- RF-32: CUANDO el oráculo arranca la calibración sobre una red con ramas de una o dos fases, EL SISTEMA declarará en su informe
  la representación «equilibrado (aproximación)», cuántas ramas hay de cada número de fases y que la desviación frente al flujo
  desequilibrado no se mide con ese grafo, en vez de callarlo (H12, auditoría del 2026-11-14; el automático es secuencia
  positiva por RF-17 y la calibración queda fuera de alcance del desequilibrado por 082 y 057).
- Aclaración de RF-32 (B4, 2026-11-14): una rama sin dato de fases, o con un valor que no es 1, 2 ni 3, no se supone
  trifásica en silencio: EL SISTEMA la contará aparte en el informe como «sin dato» y la nota dirá que, si alguna no es
  trifásica, el equilibrado también es una aproximación; un valor ilegible no detendrá el arranque con el oráculo (una
  excepción ahí apagaría el oráculo entero por RF-4).
- RF-33: (orden del usuario del 19-11, revisión de la calibración de cargas; enmienda RF-28 y RF-30) CUANDO el oráculo
  entrega su arranque, EL SISTEMA tomará de él solo los factores de cada alimentador sobre los repartos con que entró:
  DIgSILENT arranca con las fijas a escala 1 y la corrección de fijas de RF-30 solo se aplica tras medir con el flujo de
  DIgSILENT y con su tope. Antes el oráculo podía rebajarlas con su modelo aproximado y DIgSILENT nunca las subía.
- RF-34: (misma orden; enmienda RF-30) EL SISTEMA medirá el tope del 10 % de RF-30 contra las fijas con que entró el
  cuadre, sumando lo ya corregido: varias correcciones seguidas no bajan las fijas más del 10 % en total, y lo que pase
  de ahí deja el alimentador imposible con su causa (086:RF-124).
- RF-35: (086 T33, corte a media calibración) ANTES de escribir ninguna carga, EL SISTEMA dejará junto a lo escrito
  (RF-27) un diario «escribiendo cargas» con el token de la orden, su hora y lo que tenía cada carga que va a escribir;
  las cambiadas a mano no entran (014:RF-11). La orden lo cierra al terminar, bien, con fallo o cancelada. SI al empezar
  otra orden queda un diario abierto, ENTONCES sus cargas no serán cambios a mano (014:RF-10): se recalibran, y el
  informe y el escaneo dicen cuáles dejó a medias, con lo que tenían antes y lo que tienen. Lo de otro alimentador sigue
  en el diario hasta que una orden lo escriba. Los cambios a mano reales siguen siendo del operador: aviso, nunca se
  sobrescriben ni se borran. En la prueba de corte del 2026-11-20 la orden cortada dejó escritas 47 cargas de un
  alimentador, la siguiente las tomó por manuales («quedan fijas con su valor») y el alimentador quedó sin calibrar.
  Variante elegida (decisión del implementador, 2026-11-20): recalibrar y no reponer desde la calibración anterior.
  Reponer sería otra escritura que también se puede cortar, y la calibración que sigue las escribe de todos modos.
- RF-36: (086 T33) CUANDO empieza el escaneo (028:RF-15, RF-16) o una calibración, EL SISTEMA encenderá en «Sin» y
  «Con proyecto» las variaciones del conversor (`Fichas_`, `SED_NTP_`) antes de leer los generadores y los bancos, y lo
  dirá, como RF-29. Mientras escribe, la calibración las apaga (015:RF-37) y un kill impide volver a encenderlas. En la
  prueba de corte del 2026-11-20, con ellas apagadas, el escaneo no vio la central ni los 8 bancos y el plan siguiente
  calibró sin ellos. Las variaciones del operador no se tocan.

- RF-37: (cambia RF-6; Nasca, 2026-12-04: la central de NA205 apagaba el oráculo para todo el proyecto y LL204, con una máxima que
  su red no podía llevar, llegó a DIgSILENT sin que nada lo viera; usuario: «los errores de Nasca, solo de los LL, debió
  fijarse también el oráculo» y «el oráculo sí debería ejecutarse también con centrales») CUANDO un proyecto tenga
  alimentadores con central, EL SISTEMA ejecutará el oráculo igual, con cada uno de esos alimentadores en sus dos zonas
  (sus SED y sus tramos aguas arriba y aguas abajo de la central) y la central con su generación en el grafo. El
  alimentador o la zona que el oráculo aparte por romper el flujo común (039:RF-51) entrará en DIgSILENT quieto, con su
  último reparto bueno y su causa, y los demás se cuadrarán sin él.
- RF-38: (Nasca, 2026-12-04: la recalibración con NA205 en sus zonas terminó bien, pero el veredicto del oráculo quedaba solo
  en el informe y nada lo decía) CUANDO termine la calibración de un sistema, EL SISTEMA dirá en su resumen, una vez por
  proyecto, el veredicto del oráculo: modelo, evaluaciones y si cuadra, los alimentadores con central en sus zonas, lo que
  apartó con su causa y lo que no puede cuadrar; y si el informe no trae veredicto, lo dirá.
## Fuera de alcance

- Entrenar la PINN con redes nuevas: es del gobierno de modelos (045, 071).
- Lo que modela el flujo físico (bancos, tramos, desequilibrado): spec 082.
- La corrección del oráculo al convertir una red unida (`reglas.py`).

## Fundamento

Reutiliza la búsqueda de `ajuste_cabecera.cuadrar_conjunto` (021:RF-54) y `optimizacion_oraculo.Oraculo` (052).
