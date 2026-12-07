# Spec 115 — Elementos y tipos de DIgSILENT según su manual: un catálogo para el conversor, el motor abierto y la web

Estado: aprobada (2026-12-05: falta T4, solo su comprobación en DIgSILENT, y T7) · Fecha: 2026-12-03 · Origen: orden del usuario del 2026-12-03

## Contexto y objetivo

El usuario, 2026-12-03: «los elementos y tipos según el manual de DIgSILENT deben tenerlo bien claro, implementado en el
conversor, para que haga las correcciones y actualizaciones en físico en DIgSILENT; para eso debe leer todo el manual de
DIgSILENT que está en la ventana de ayuda; además debe actualizar a la par el motor de open source, los mapas, la web,
frontend».

Ese mismo día, la actualización de Pisco por diferencias (022:RF-100 a RF-109) mostró lo que pasa sin esas reglas: los
elementos de una SET nueva se copiaron en la red con más barras, y no en una red propia activa en todos los casos. Los
tramos con otro extremo conservaron su trazado viejo, y la verificación no encontraba el sistema.

Se leyeron, de la instalación local de PowerFactory 2024:

- `Dgs/DGS_Documentation.pdf` y los ejemplos V5 a V7 (50 clases, 720 atributos);
- las referencias técnicas de `Help/TechRef/` (29 clases de distribución, con su modelo de flujo);
- `Help/UserManual_en.pdf` y `Help/PythonReference_en.pdf` (47 reglas del modelo de datos y de la API).

Los extractos, con su página, se quedan fuera de git; esta spec los convierte en un catálogo del conversor y en
requisitos para cada parte que los usa.

## Requisitos funcionales

- RF-1: EL SISTEMA tendrá un catálogo de las clases de DIgSILENT que usa (`recursos/pf_catalogo.json`), con su
  referencia al manual. De cada elemento dirá su tipo, cuántas barras une y si es de red, de demanda o de operación. De
  cada atributo dirá su unidad y su significado, y si es dato de red (cambia la topología o la impedancia) o de operación
  (P y Q de una carga, escala y estado de un interruptor, UserManual §15). Un módulo de dominio lo leerá, y el
  conversor, el actualizador, la verificación, el motor abierto y la web lo tomarán de ahí, sin listas propias.
- RF-2: CUANDO compare dos DGS, EL SISTEMA tomará del catálogo las clases de red y los atributos de operación que no
  cuentan como cambio de la red (hoy `SOLO_DEMANDA` y `CLASES_DE_RED`, escritos a mano).
- RF-3: CUANDO empareje un objeto por su nombre, EL SISTEMA lo hará por clase y nombre dentro de su red o su
  subestación. Un nombre repetido en dos carpetas lo dirá en un aviso y no tomará el primero (DGS_Documentation p. 52:
  el nombre solo es único en su carpeta).
- RF-4: EL SISTEMA creará un alimentador nuevo en la carpeta de alimentadores del proyecto
  (`GetDataFolder('ElmFeeder', 1)`, UserManual §14.6) y no dentro de una red. CUANDO actualice un proyecto, aunque
  ya esté al día, EL SISTEMA llevará a esa carpeta el alimentador que una actualización anterior dejó en una red
  (Pisco, 2026-12-03: PO101, en la red de la SET 33, no tenía cargas para DIgSILENT y la calibración decía «No hay
  demanda que escalar»).
- RF-5: CUANDO escriba en la red base un atributo que una etapa de «Sin proyecto» o «Con proyecto» también cambia, EL
  SISTEMA lo dirá en un aviso con la etapa (`GetTouchingStageObjects`, PythonReference p. 20), porque la etapa tapa el
  valor de la red base (UserManual §4.5.6).
- RF-6: EL SISTEMA escribirá en el DGS el identificador de la fuente en `chr_name` y marcará lo que crea con la entrada
  `Source` de la tabla General (`dat_src`, DGS_Documentation p. 7 y p. 52), para distinguir en DIgSILENT lo del conversor
  de lo que añadió el operador. Las líneas base de la 001 se regeneran con su orden en el mismo cambio.
- RF-7: EL motor abierto calculará como DIgSILENT (TechRef) lo que hoy simplifica:
  - (a) la susceptancia de las líneas, con media Y en cada extremo (OverheadLineModels, ec. 6 a 9);
  - (b) la reactancia del transformador como xsc = √(zsc² − rsc²), con su rama magnetizante (2-W-Transformer, ec. 4 a 6);
  - (c) el modelo de carga de su tipo, con P y Q por separado, y el escalado de la demanda
    (P0 = plini·scale0·scalelf·scalezone, GeneralLoad ec. 1, 2 y 4);
  - (d) las cargas de BT y MT (ElmLodlv, ElmLodlvp, ElmLodmv): las suma o dice que no las representa, nunca las pierde
    en silencio;
  - (e) los bancos referidos a su tensión nominal (Shunt);
  - (f) la carga de las ramas como el máximo de sus dos extremos, con la corriente nominal del monofásico sin √3.
- RF-8: LA web y los mapas nombrarán los resultados del flujo con las variables y unidades del catálogo (m:Psum en kW,
  m:u en p.u., c:loading en %, CommonResultVariables_LoadFlow), las mismas en las tablas, la leyenda del plano y los
  informes.
- RF-9: CUANDO la fuente dé la tensión de un banco de condensadores como la fase-neutro de sus unidades en estrella (a un
  10 % de la de su barra entre √3 y a más de un 25 % de la de la barra), EL SISTEMA escribirá en el DGS la de línea
  (por √3) y lo anotará como corrección. DIgSILENT toma ``ushnm`` como tensión de línea (Shunt, Bcap = Qcap/Ur²): 6 kV en
  una barra de 10 kV entregan (10/6)² = 2,8 veces sus kvar. Un banco de 10,5 kV en 10 kV es de línea y no se toca.

## Fuera de alcance

- Los modelos dinámicos (RMS y EMT) y las protecciones (049) que no entran en el flujo de carga.
- Los controles de tensión de las fuentes y de las tomas automáticas en el motor abierto: siguen rechazados con su
  motivo hasta que lo pida otra spec (TechRef 9 del informe del 2026-12-03).

## Relación con otras specs

- Amplía la 022 (RF-100 a RF-109, actualización por diferencias) y la 083 (motor abierto), y la 010 (trazado GPS) en
  la verificación.
- La 103 (cualquier versión de DIgSILENT): el catálogo es el de PowerFactory 2024; una clase o un atributo que otra
  versión no tenga se dice como en la 103.
