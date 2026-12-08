# ADR-015 · El unifilar se dibuja con React Flow y la disposición de ELK en un trabajador

- Estado: vigente
- Fecha: 2026-12-07
- Specs: spec 111, spec 082, spec 065
- Elementos C4: frontend, gisEditor, oracle, flowEngines
- Evidencia: `frontend/package.json~"@xyflow/react": "13.0.3"`, `frontend/package.json~"elkjs": "0.12.2"`, `frontend/src/features/plano/UnifilarFlujo.tsx::UnifilarFlujo`, `frontend/src/features/plano/logicaUnifilarFlujo.ts::LIMITE_NODOS_FLUJO`, `frontend/src/features/plano/logicaUnifilarFlujo.ts::OPCIONES_ELK`, `frontend/src/features/plano/disposicionElk.ts::disponer`, `frontend/src/features/plano/elkTrabajador.ts::elkjs`, `src/convertersmartgrid/adaptadores/oraculo.py~u_pu_fases`, `src/convertersmartgrid/adaptadores/resultados_plano.py~por_fase`, `src/convertersmartgrid/presentacion/web/api_contract.py::ValorFaseRespuesta`, `src/convertersmartgrid/presentacion/web/runtime.py::_referencias_js`
- Pendiente en: 111 T37 (ver el unifilar en un navegador real: un alimentador de prueba, elegir un elemento y pasar a la vista simple) y 111 T38 (el unifilar por fases con el flujo desequilibrado de una red real, en la web)

## Contexto

Usuario (2026-12-07): «implementa los unifilares con React Flow y ELK», tras la investigación de bibliotecas abiertas
para reemplazar los grids de DIgSILENT. El unifilar de la 111 (111:RF-23) se dibujaba en SVG propio
(`UnifilarRed.tsx`) con las barras puestas por anchura desde la fuente (`dominio/disposicion_unifilar.py`): nivel y
orden, sin rutas ortogonales, sin puertos para las maniobras y sin las fases de cada tramo. El frontend solo dependía de
`react` y `react-dom`.

Los resultados del motor abierto llegaban con un valor por elemento. En una red con tramos monofásicos el valor
equilibrado esconde la fase cargada: el mismo hueco que tenían los agentes (ADR-014).

## Decisión

1. React Flow 13 (`@xyflow/react`, MIT) dibuja el unifilar. Cada barra es un nodo, cada tramo una arista, cada
   maniobra un nodo de dos puertos sobre su tramo con su símbolo y su estado, y cada SED cuelga de su barra; con zoom,
   desplazamiento, minimapa y la misma selección del plano, la tabla y el inspector (111:RF-35, RF-2, RF-20).
2. ELK 0.12 (`elkjs`, EPL-2.0) coloca los nodos con su algoritmo `layered`: capas desde la cabecera hacia la derecha,
   el orden del servidor (`considerModelOrder`) y la colocación de Brandes y Köpf (`OPCIONES_ELK`); de su resultado
   solo se toman las posiciones (`posicionesDe`). Los tramos los dibuja React Flow como aristas en escalón
   (`type: 'step'`), y los dos puertos de una maniobra son sus dos `Handle`. ELK también calcula rutas ortogonales,
   pero hoy no se usan, y los nodos le llegan sin puertos: usarlas queda pendiente. Es el enfoque de la literatura para alimentadores casi
   radiales con pocos enlaces (Lendák y Kovačev, 2016, 2023). Corre en un trabajador (`elkTrabajador.ts`) para no
   bloquear la página, y la disposición se guarda por vista, con la clave del alimentador y su revisión (111:RF-38).
3. Cada tramo lleva sus fases, las de la fuente: trifásico, bifásico o monofásico con su trazo y sus letras. Un tramo
   sin fases conocidas se dice; no se supone trifásico (111:RF-36).
4. Con el flujo por fases (082:RF-22), el servidor da en cada capa el valor de cada fase con su banda (`por_fase`,
   desde `u_pu_fases` y `carga_pct_fases` de `oraculo.resultados_por_elemento`; `ValorFaseRespuesta` en el contrato).
   El navegador no decide ninguna banda (111:RF-15, RF-37). Con el flujo equilibrado lo dice y muestra un solo valor.
5. Si ELK falla, el navegador no tiene trabajadores o la vista pasa de `LIMITE_NODOS_FLUJO` (1500) elementos, se
   muestra la vista simple de antes y se dice por qué; el operador pasa de una a otra (111:RF-38).
6. Las dos bibliotecas van con su versión fijada y su licencia; el unifilar no tiene dependencias de pago (111:RF-39).

El validador de la compilación (`runtime._referencias_js`, 065:RF-3) dejó de tomar por recurso el texto de un mensaje:
ELK trae «placed the edge from "+c+" to …» y React Flow avisa con «import '@xyflow/${a}/dist/style.css'», y la
compilación se rechazaba por un recurso «assets/+c+» que no existe.

## Alternativa descartada

- GoJS: no es libre. Su licencia es comercial y de pago, y la evaluación lleva marca de agua.
- JointJS: el núcleo es MPL-2.0, pero la virtualización para muchos objetos y los widgets avanzados son de JointJS+, de
  pago.
- maxGraph: sigue en 0.x y no tiene componente React oficial.
- Cytoscape.js: no es un editor de esquemas, y su dibujo en WebGL es provisional y sin aristas por segmentos.
- El visor de PowSyBl (single-line-diagram, `@powsybl/network-viewer`): da unifilares de subestación o de nivel de
  tensión, pensados para transmisión, no para un alimentador de cientos de barras. Pide una JVM nativa en el servidor
  (pypowsybl), y el paquete de React completo arrastra MUI y react-intl, ajenos a la pila del frontend. Se queda como
  candidato para el unifilar de una SET, sin decidir.
- dagre: también dispone por capas, pero no tiene una opción para respetar el orden de las barras que fija el
  servidor, como `considerModelOrder` en `layered`.
- Seguir con el SVG propio y mejorar su disposición: sería reescribir a mano la colocación por capas que `layered` ya
  resuelve. Se queda como respaldo (punto 5).

## Consecuencias

- El frontend gana dos dependencias de ejecución. ELK es EPL-2.0, copyleft débil por fichero: se usa sin modificar y
  se declara en el inventario.
- React Flow pierde fluidez con miles de nodos en el DOM. Un alimentador que pase del límite va a la vista simple;
  plegar ramales o un dibujo en WebGL para vistas mayores quedan sin decidir, y el presupuesto de 111:RF-30 se sigue
  midiendo como hasta ahora.
- La disposición se guarda en memoria de la página por vista: al volver no se recalcula, y una revisión nueva de la red
  tiene otra clave y se dispone de nuevo.
- El unifilar muestra lo que calcula el servidor. Las fases y sus bandas vienen de la vista y de las capas; un cambio
  en `por_fase` es un cambio de contrato para él.

## Contratos afectados

`ValorFaseRespuesta` y el campo `por_fase` de las capas del plano en la API (y su `esquema.ts` generado, ADR-003), las
`fases` de cada tramo en la vista del plano y la clave de la disposición por alimentador y revisión.

## Vuelta atrás

`UnifilarRed.tsx` y `disposicion_unifilar.py` siguen en el árbol como vista simple. Quitar `UnifilarFlujo` y las dos
dependencias deja el unifilar de antes; los valores por fase siguen en las capas y en el inspector.

## Referencias

- React Flow, disposición con ELK y rendimiento: <https://reactflow.dev/learn/layouting/layouting>,
  <https://reactflow.dev/learn/advanced-use/performance>
- ELK `layered`: <https://eclipse.dev/elk/reference/algorithms/org-eclipse-elk-layered.html>;
  elkjs en un trabajador: <https://github.com/kieler/elkjs>
- Lendák y Kovačev, «Algorithms for drawing weakly meshed distribution substation areas», IEEE SMC 2016,
  DOI 10.1109/smc.2016.7844397; versión de revista, Expert Systems with Applications 2023,
  DOI 10.1016/j.eswa.2022.118733.
- Hong et al., «Substation One-Line Diagram Automatic Generation and Visualization», IEEE PES ISGT Asia 2019,
  arXiv 1903.09495.
- Licencias y alternativas: <https://gojs.net/latest/pricing>, <https://jointjs.com/license>,
  <https://github.com/maxGraph/maxGraph>, <https://blog.js.cytoscape.org/2025/01/13/webgl-preview/>,
  <https://powsybl.readthedocs.io/projects/powsybl-diagram/latest/single_line_diagrams/>
