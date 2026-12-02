# La web dejó de responder a mitad de una aceptación

## Síntoma
Dos casos (TXT de un sistema y MDB de un alimentador) agotaron sus intentos: la orden reintentó 30 veces «la web no respondió (ConnectionError); reintento» y terminó con «Max retries exceeded … [WinError 10061] … denegó expresamente dicha conexión».

## Causa
Causa sin confirmar. La web del puerto 8765 dejó de escuchar mientras la calibración del primer intento seguía en DIgSILENT; no queda registro de la web de esa franja. Relanzada sobre la misma revisión, la aceptación dio por buenos los dos casos sin cambiar código, así que no es un defecto de la conversión. Lo confirmaría el registro de la web de la próxima vez que ocurra.

## Comprobación permanente
La orden reintenta cuando la web corta y relee la sesión en cada intento (086:RF-19); la aceptación trata el corte como recuperable, relanza hasta los intentos de la matriz y retoma sin repetir lo aceptado (100:RF-5). Si vuelve a ocurrir, el registro de la web se guarda con el caso.

## Prueba
- `tests/test_sistema_web.py::test_la_web_que_corta_se_reintenta`
- `tests/test_aceptacion_version.py::test_100_rf5_recorrido_relanza_lo_recuperable_hasta_los_intentos_y_retoma_sin_repetir_lo_aceptado`
