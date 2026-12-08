# Decisiones de arquitectura (ADR)

Un ADR por decisión de frontera (034:RF-36): qué se decidió, por qué, qué se descartó, qué contratos toca y cómo
se vuelve atrás. Acompañan al C4: el AS-IS (`../workspace.dsl`) describe lo que existe y el TO-BE
(`../workspace_to_be.dsl`) solo lo que cambia una frontera; cada elemento nuevo del TO-BE cita su ADR (034:RF-37).

`tests/test_interactive_architecture.py` lee estos ficheros y los compara con el código, así que el formato es
estricto.

## Índice

- [ADR-001](ADR-001-monolito-modular-por-capas.md) · Monolito modular por capas, con puertos y adaptadores
- [ADR-002](ADR-002-fachada-de-servicios-por-delegacion.md) · La fachada `web/services.py` se parte por delegación
- [ADR-003](ADR-003-contrato-openapi-generado.md) · La frontera entre la web y la API es el OpenAPI generado
- [ADR-004](ADR-004-escritura-duradera-del-estado.md) · Todo fichero de estado se publica con el escritor duradero común
- [ADR-005](ADR-005-avisos-en-lugar-de-excepciones-mudas.md) · Un fallo de dato se avisa con su causa
- [ADR-006](ADR-006-dxf-garantizado-dwg-opcional.md) · Planos y unifilares en DXF garantizado; el DWG, opcional
- [ADR-007](ADR-007-colas-locales-por-carriles.md) · Trabajos en colas locales por carriles; DIgSILENT, en serie
- [ADR-008](ADR-008-mcp-local-y-de-solo-lectura.md) · El MCP del proyecto es local, por stdio y de solo lectura
- [ADR-009](ADR-009-editor-del-plano-sobre-el-mismo-modelo.md) · El editor sobre el plano usa el mismo modelo
- [ADR-010](ADR-010-fuentes-de-la-empresa-y-red-del-espacio.md) · Los módulos toman la red y los libros del espacio
- [ADR-011](ADR-011-matriz-normativa-de-vinculos-entre-modulos.md) · Los vínculos entre módulos, una matriz citada en la norma
- [ADR-012](ADR-012-carril-de-red-para-lo-que-espera-a-internet.md) · Lo que espera a internet va en su propio carril
- [ADR-013](ADR-013-estudios-por-anio-desde-la-proyeccion.md) · Los estudios por año salen de la proyección aceptada
- [ADR-014](ADR-014-madrl-tras-un-escudo-de-reglas-sobre-el-motor-abierto.md) · El MADRL toma el control tras un escudo de reglas común y sobre el motor abierto
- [ADR-015](ADR-015-unifilar-con-react-flow-y-elk.md) · El unifilar se dibuja con React Flow y la disposición de ELK en un trabajador

## Formato

Fichero `ADR-NNN-<nombre-kebab>.md`. El número no se reutiliza ni se cambia: las pruebas y el TO-BE lo citan.

```
# ADR-NNN · Título

- Estado: vigente | pendiente | sustituida | retirada
- Fecha: AAAA-MM-DD
- Specs: NNN:RF-n, … o «spec NNN»
- Elementos C4: identificadores del AS-IS o del TO-BE
- Tareas: NNN Tn, …                      (opcional)
- Evidencia: `ruta::nombre`, …           (opcional)
- Consumidores: `ruta::nombre`, …        (opcional)
- Pendiente en: tarea o trabajo que lo cierra (obligatorio si está pendiente)
- Sustituida por: ADR-NNN (obligatorio si está sustituida)
- Motivo: … (obligatorio si está retirada)

## Contexto
## Decisión
## Alternativa descartada
## Consecuencias
## Contratos afectados
## Vuelta atrás
```

Las formas de la evidencia:

| Forma | Se cumple cuando |
| --- | --- |
| `ruta.py::nombre` en «Evidencia» | el módulo define `nombre` en su nivel superior (función, clase o asignación) |
| `ruta.py::nombre` en «Consumidores» | el módulo usa `nombre` (lo importa o lo nombra) |
| `pyproject.toml::dep:paquete` | `paquete` está en `[project].dependencies`: es obligatorio, no un extra |
| `ruta::palabra` (no Python) | la palabra está en el fichero |
| `ruta~texto` | el texto literal está en el fichero |

Las rutas son relativas al repositorio; una absoluta o con `..` es un error.

## Estados y lo que exige la prueba

- **vigente** (034:RF-38): toda su evidencia está en el código y todas sus tareas están cerradas. Si el código deja
  de declararla, la prueba falla con el ADR y lo que falta.
- **pendiente** (034:RF-39): aceptada, sin terminar. Dice qué la cierra («Pendiente en») y qué evidencia o qué
  tareas lo demostrarán. Cuando el código ya lo declara todo, la prueba falla por ADR desfasado: se pasa a vigente
  en el mismo cambio que la cierra.
- **sustituida**: nombra el ADR que la sustituye, que tiene que existir.
- **retirada**: dice su motivo.

Una cita a un RF que su spec no define, a una tarea o a un fichero que no existen, un campo o una sección que
faltan y un elemento C4 que no está en ningún modelo hacen fallar la prueba (034:RF-41).
