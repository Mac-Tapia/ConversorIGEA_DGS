#!/bin/sh
# 090:RF-11 a RF-14: el catálogo de la arquitectura entra en cada commit y en cada fusión, leído del índice:
# en un árbol compartido puede haber cambios sin confirmar de otra sesión. Un documento no para un commit:
# si el generador falla se avisa y lo detiene la suite.
raiz=$(git rev-parse --show-toplevel)
comun=$(git rev-parse --git-common-dir)
case "$comun" in
  /*|?:*) ;;
  *) comun="$raiz/$comun" ;;
esac
python_de_git="${CSG_PYTHON:-}"
if [ -z "$python_de_git" ]; then
  for candidato in "$raiz/.venv/Scripts/python.exe" "$comun/../.venv/Scripts/python.exe" "$raiz/.venv/bin/python"; do
    if [ -x "$candidato" ]; then python_de_git="$candidato"; break; fi
  done
fi
[ -n "$python_de_git" ] || python_de_git=python
if ! "$python_de_git" "$raiz/tools/generar_arquitectura.py" --escribir --desde-indice --anadir --raiz "$raiz"; then
  echo "Aviso: no se pudo regenerar docs/ARQUITECTURA_CATALOGO.md; python tools/generar_arquitectura.py --escribir" >&2
fi
# 002:RF-59: el contrato de los módulos, igual. Un repositorio de prueba sin el generador no lo tiene: se salta.
contratos="$raiz/tools/generar_contratos_modulos.py"
if [ -f "$contratos" ] && ! "$python_de_git" "$contratos" --escribir --desde-indice --anadir --raiz "$raiz"; then
  echo "Aviso: no se pudo regenerar docs/CONTRATOS_MODULOS.md; python tools/generar_contratos_modulos.py --escribir" >&2
fi

# 090:RF-34 (05-12, el usuario: «esos archivos de imágenes se deben actualizar de forma automática según la modificación
# del diseño; siempre deben estar actualizados»): el C4, su estado real y sus imágenes salen en el mismo commit que el
# cambio que los mueve. Solo si cambió una entrada del diseño; las imágenes, además, solo si cambió su huella (lo decide
# el exportador con --si-cambia). Sin Node o sin navegador se avisa y no se para: la suite y la CI lo detienen (RF-35).
# CSG_C4_DESDE: la revisión contra la que comparar (post-merge pasa el primer padre de la fusión).
cd "$raiz" || exit 0
[ -f tools/generar_c4.py ] || exit 0
cambios=$(git diff --cached --name-only; [ -n "${CSG_C4_DESDE:-}" ] && git diff --name-only "$CSG_C4_DESDE" HEAD)
printf '%s\n' "$cambios" | grep -Eq '^(src/|tools/|config/modulos/|specs/[^/]+/(spec|tasks)\.md$|docs/ARQUITECTURA_CATALOGO\.md$|docs/architecture/(subsistemas\.json|arquitectura-interactiva-c4\.html|workspace\.dsl|pseudocodigo\.md|estado_inteligencia\.json)$|frontend/scripts/exportar-c4\.mjs$)' || exit 0
salidas="docs/ARQUITECTURA.md docs/architecture/workspace.dsl docs/architecture/arquitectura-interactiva-c4.html docs/architecture/estado_inteligencia.json docs/architecture/c4_exportacion.json docs/architecture/plano_flujo_arquitectura_converter_smart_grid.pdf"
# Lo que otra sesión dejó sin confirmar en una salida no entra en este commit: se regenera, pero no se añade.
ajenas=$(git diff --name-only -- $salidas 'docs/architecture/c4_vista_*.png')
if ! "$python_de_git" tools/generar_c4.py --escribir; then
  echo "Aviso: no se pudo poner al día el C4; python tools/generar_c4.py --escribir" >&2
fi
asistente="${CSG_ASISTENTE_REAL:-}"
# 065:RF-28, RF-34: sin la variable, la carpeta del asistente la dice runtime_paths (en desarrollo,
# <repositorio>/datos/registros/asistente); antes se buscaba en output/web/_asistente, que la migración vació.
[ -n "$asistente" ] || asistente=$(PYTHONPATH="$raiz/src" "$python_de_git" -c \
  "from convertersmartgrid.dominio.runtime_paths import ruta_componente; print(ruta_componente('_asistente'))" \
  2>/dev/null | tr -d '\r')
if [ -n "$asistente" ] && [ -d "$asistente" ]; then
  "$python_de_git" tools/generar_c4.py --estado-desde "$asistente" >/dev/null \
    || echo "Aviso: no se pudo leer el estado real de los modelos; python tools/generar_c4.py --estado-desde <asistente>" >&2
fi
if command -v node >/dev/null 2>&1 && [ -d "$raiz/frontend/node_modules/playwright-core" ]; then
  node frontend/scripts/exportar-c4.mjs --si-cambia \
    || echo "Aviso: no se pudieron dibujar las imágenes del C4; node frontend/scripts/exportar-c4.mjs" >&2
else
  echo "Aviso: sin Node o sin playwright-core en frontend/ no se redibujan las imágenes del C4; node frontend/scripts/exportar-c4.mjs" >&2
fi
for f in $salidas docs/architecture/c4_vista_*.png; do
  [ -f "$f" ] || continue
  printf '%s\n' "$ajenas" | grep -qxF "$f" && continue
  git add -- "$f"
done
exit 0
