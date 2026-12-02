# Dos aceptaciones en la misma carpeta se borraron el proyecto la una a la otra

## Síntoma
El caso TXT de varios alimentadores falló con «Escaneo de …: no existe el proyecto» y, después, «error inesperado del guion: AttributeError: 'NoneType' object has no attribute 'GetContents'»; el segundo intento se cortó a la espera de «Actualizar libros de cabecera».

## Causa
Una aceptación programada parecía terminada (su ventana decía «Listo») y se relanzó otra a mano con la misma carpeta de salida y el mismo espacio. Cada importación retiró el proyecto de la otra (005:RF-22, `eliminar_versiones_anteriores`), y la calibración siguió con un proyecto que ya no existía: `Alimentadores(app, None, …)`.

## Comprobación permanente
Una aceptación por carpeta de salida, con candado y PID (100:RF-14); `sistema_web.py` no convierte ni importa si otro proceso trabaja en el mismo espacio (100:RF-15); la retirada de versiones conserva las que tienen trabajos pendientes (100:RF-16); y el guion da un informe claro si el proyecto ya no está (100:RF-17). Commit 51f3a20c.

## Prueba
- `tests/test_aceptacion_version.py::test_100_rf14_otra_aceptacion_viva_en_la_misma_salida_no_deja_correr_ningun_caso`
- `tests/test_aceptacion_version.py::test_100_rf14_la_orden_sale_con_3_si_otra_aceptacion_tiene_la_salida`
- `tests/test_sistema_web.py::test_100_rf15_otro_guion_vivo_sobre_el_mismo_espacio_no_deja_convertir_ni_importar`
- `tests/test_carpeta_pf.py::test_100_rf16_la_retirada_de_versiones_conserva_las_que_tienen_trabajos_pendientes`
- `tests/test_ajuste_proyecto_guion.py::test_100_rf17_el_proyecto_que_ya_no_esta_da_un_informe_claro_y_no_un_error_interno`
