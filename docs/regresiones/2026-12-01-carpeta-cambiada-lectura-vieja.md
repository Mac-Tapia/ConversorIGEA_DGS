# Al cambiar la carpeta de DIgSILENT del espacio, la verificación comparaba con la carpeta anterior

## Síntoma
Por orden del operador, el espacio dejó de importar en una carpeta de aceptación y pasó a la carpeta de trabajo de la empresa. La importación fue a la carpeta nueva, pero la verificación del «Caso base» falló con `PROJECT_BINDING_FOLDER_MISMATCH`.

## Causa
La comprobación del vínculo compara la carpeta del proyecto con la última lectura de proyectos guardada en el espacio (`ws.pf_inventory`), y esa lectura era de la carpeta anterior: cambiar la empresa del espacio no la descartaba.

## Comprobación permanente
Cambiar `empresa_espacio` en las opciones del espacio vacía `pf_inventory` (018:RF-22): la siguiente comprobación lee la carpeta nueva. Si la empresa no cambia, la lectura se conserva.

## Prueba
- `tests/test_carpeta_por_empresa.py::test_018_rf22_al_cambiar_la_empresa_la_lectura_de_la_carpeta_anterior_no_vale`
