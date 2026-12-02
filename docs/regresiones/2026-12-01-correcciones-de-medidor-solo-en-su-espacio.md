# La calibración de un sistema no usaba las correcciones de medidor registradas en otro espacio

## Síntoma
El operador había corregido, alimentador por alimentador, el factor y el valor absoluto de dos medidores de cabecera. La calibración del sistema entero, que corrió en otro espacio de la web, los leyó sin corregir: un alimentador calibró a 30 474 kW cuando su medida corregida era 3 047 kW, y el aviso decía «Su medida no cabe en su red».

## Causa
Las correcciones (`correcciones_cabecera`, 039:RF-26, y `correcciones_medidor`, 039:RF-23) se guardaban solo en el `workspace.json` del espacio donde se registraron, y la calibración leía `ws.correcciones_cabecera` del espacio en curso. Un medidor es de la empresa, no del espacio: su corrección no puede depender de en qué espacio se calibra.

## Comprobación permanente
`services.correcciones_vigentes(ws, lista)` es la única lectura: las del espacio y las de un registro común de la empresa del perfil (`_empresa/<empresa>_correcciones.json`, o `CSG_EMPRESA_DATA`), ordenadas por su fecha de registro, la última manda. Registrar una corrección la escribe en los dos; la primera lectura llena el registro con las que ya estaban en todos los espacios. Toda calibración, de un alimentador, de una SET o de un sistema, la usa (039:RF-39). En DIgSILENT, la T22 de la spec 039.

## Prueba
- `tests/test_fijas_imposibles.py::test_039_rf39_las_correcciones_de_un_medidor_valen_en_cualquier_espacio`
