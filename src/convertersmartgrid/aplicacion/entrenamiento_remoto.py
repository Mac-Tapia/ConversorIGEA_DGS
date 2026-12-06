"""Entrenamiento en Colab como una opción más del local: paquete, cuaderno y vuelta del candidato (spec 113).

El 2026-11-26 el usuario pidió entrenar en Colab Pro «con todos los datasets reales» y que el modelo vuelva para
integrarse en la operación; y añadió: «todo lo que se está haciendo para Google Colab debe ser una opción, que no
limite ni impida el entrenamiento local». Por eso aquí no hay otro entrenamiento: el cuaderno ejecuta en Colab las
mismas órdenes de ``tools/`` que se ejecutan en el equipo, y lo que vuelve pasa por las mismas puertas locales
(113:RF-16). Este módulo solo hace lo que el viaje añade:

* el paquete: qué datos salen, con su huella y su manifiesto; nunca un conjunto sellado ni un dato crudo de la
  distribuidora (RF-5, RF-6);
* la vuelta: el candidato se acepta solo si su revisión, sus artefactos y el paquete con que se entrenó cuadran, y se
  deja en una carpeta local sin activarlo; su puerta es la orden local de su familia (RF-10, RF-11);
* el aviso de datos nuevos para reentrenar (RF-13).

No usa la red: el paquete se escribe en la carpeta de Google Drive de escritorio (``G:/Mi unidad/...``), que Drive
sincroniza solo y Colab monta; así no depende del OAuth de la 109. Sin esa carpeta, la opción Colab no aparece y lo
local sigue igual.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from ..dominio.util import write_json_atomic
from .asistente.corpus_redaccion import ARCHIVO_PROCEDENCIA_LOCAL, rutas_del_equipo, sin_nombres

SCHEMA_PAQUETE = 'csg-paquete-colab-v1'
SCHEMA_CANDIDATO = 'csg-candidato-colab-v1'
CUADERNO = 'notebooks/ConverterSmartGrid.ipynb'
#: Variable que fija la carpeta de Drive; si no, la de Google Drive de escritorio, si existe.
VARIABLE_DRIVE = 'CSG_DRIVE_COLAB'
DRIVE_ESCRITORIO = Path('G:/Mi unidad/ConverterSmartGrid/colab')

#: 113:RF-6: los datos crudos de la distribuidora nunca salen (TXT, Access, copias de SQL Server, libros, DGS y PFD).
EXTENSIONES_CRUDAS = frozenset({'.txt', '.mdb', '.accdb', '.bak', '.xlsx', '.xlsm', '.xls', '.xlsb', '.dgs', '.pfd'})
#: 113:RF-6: ni los conjuntos sellados de evaluación; se reconocen por el nombre de su carpeta o fichero.
_SELLADO = re.compile(r'(?i)(sellad|sealed|^prueba(\.|_|$)|^test(\.|_|$)|holdout)')
#: 113:RF-51: lo que un dataset guarda solo para este equipo y el paquete deja fuera, diciéndolo: la procedencia local
#: de un corpus sellado (072:RF-70) lleva la ruta de sus fuentes, con el nombre de la empresa y las carpetas del equipo.
LOCALES_QUE_NO_SALEN = frozenset({ARCHIVO_PROCEDENCIA_LOCAL})

#: 089: las redes y LightGBM que compiten en Colab en todas las clases del pronóstico.
MODELOS_PRONOSTICO = 'nhits,patchtst,tft,gru,lightgbm'

#: 113:RF-5: qué se anonimiza en cada familia. «texto»: cada cadena de los JSONL pasa por ``sin_nombres`` (072:RF-49);
#: «en_origen»: el dataset ya se construyó anonimizado y su propio manifiesto lleva la huella de cada fichero, así que se
#: copia byte a byte (anonimizarlo otra vez cambiaría sus bytes y su orden lo rechazaría en Colab); «tal_cual»: la red
#: y las curvas son lo que el modelo aprende y van como están. El manifiesto del paquete dice cuál se aplicó.
FAMILIAS: dict[str, dict[str, Any]] = {
    # 072 T9b: el alumno de redacción del PIDE; su orden y su reanudación (047:RF-84) están comprobadas con su --help.
    # Sus datos son la exportación para Colab del corpus sellado (``asistente_qlora.py preparar-colab``, 113:RF-53):
    # solo entrenamiento y selección, sin rutas ni custodia, anonimizados al sellar (``en_origen``). El sellado entero
    # no sale (lleva la prueba, RF-6); la puerta local examina con él y comprueba que el candidato salió de esa
    # exportación (RF-56).
    'asistente_redaccion': {'anonimizacion': 'en_origen',
                            'entrenar': 'tools/asistente_qlora.py entrenar --dataset {datos} --salida {salida} '
                                        '--epocas {epocas} --semilla {semilla} --descargar-base',
                            'reanudar': '--reanudar {punto}',
                            # Solo el QLoRA exige el experimento del plan; antes el cuaderno lo añadía a toda orden, y
                            # cualquier otro guion habría salido con «unrecognized arguments» (113 T8, 2026-11-27).
                            'autorizar': '--experimento-autorizado {experimento}',
                            'puerta': 'tools/asistente_qlora.py evaluar'},
    # 113 T8 (2026-11-27): cada orden de abajo se ensayó en el equipo con datos sintéticos, empaquetados con
    # ``preparar_paquete`` y entrenados desde la carpeta ``datos`` del paquete, como lo hará Colab.
    # 089: la competición de pronóstico de cabecera sobre el dataset limpio que deja ``--guardar-dataset`` (Parquet con
    # su huella; nunca los libros). Las curvas son lo que aprende: van tal cual. Las redes que pesan en el equipo
    # (nhits, patchtst, tft, gru) son las que ganan en Colab; los pasos y la puerta son los fijados en la 089, así que
    # ``{epocas}`` no cambia nada aquí y cada semilla es un candidato. No guarda pesos: el candidato es su informe con
    # el ganador, y la puerta local vuelve a medir en el equipo con la misma orden y el mismo dataset.
    'pronostico_demanda': {'anonimizacion': 'tal_cual',
                           'entrenar': 'tools/pronostico_demanda.py --dataset {datos} --exogenas {datos}/exogenas '
                                       f'--modelos {MODELOS_PRONOSTICO} '
                                       '--semilla {semilla} --output-json {salida}/competicion.json',
                           # 113:RF-77, 089:RF-124: cada clase y magnitud es su propia competición, con su candidato.
                           # El 2026-11-29 solo se compitió la cabecera en kW y la 089 T7 pide todas.
                           # 089:RF-131: la cabecera compite además iTransformer, que en la 089 T7 no cupo en la GPU
                           # del equipo (2026-11-23) y la corrida de Colab del 29-11 no llevó. Va en su variante (el
                           # cuaderno añade sus argumentos detrás de la orden y argparse se queda con el último
                           # ``--modelos``): es multivariante y ve todas las series a la vez, y en la cabecera son
                           # decenas; los clientes son cientos y siguen con las demás redes.
                           'variantes': {f'{clase}_{magnitud}': f'--clase {clase} --magnitud {magnitud}'
                                         + (f' --modelos {MODELOS_PRONOSTICO},itransformer' if clase == 'cabecera'
                                            else '')
                                         for clase in ('cabecera', 'cliente', 'escaladas')
                                         for magnitud in ('kW', 'kVAR')},
                           'puerta': 'tools/pronostico_demanda.py --dataset'},
    # 074: la política GATv2 con crítico central sobre el grafo del oráculo (``grafo.json`` en el paquete); deja sus
    # pesos y su manifiesto en ``{salida}/modelo`` para ``madrl_puerta.py aplicar``, que la mide en las redes que no
    # vio, y esas se quedan en el equipo (113:RF-6). Límites, banco y 40 iteraciones son los de la corrida de la 074
    # T7 (2026-11-21); la puerta los relee del manifiesto del modelo. MaskablePPO no entra: su espacio de acciones es
    # el de su red y no se guarda para otra (074:RF-13). Sin punto de control: cada semilla se rehace entera.
    # 074:RF-15: los límites ya no van escritos aquí (0,95, 1,05, 100 % y un banco de 0,3 Mvar a costo 1, para
    # cualquier empresa): salen del perfil y de la medición en el ``parametros.json`` del paquete, como en MASAC.
    # 113:RF-89, 114:RF-56 (2026-12-05): con los episodios de la escalera del proyecto en ``{datos}/episodios``, con los
    # mismos seudónimos que su red, la política los imita antes de PPO; sin ellos (un paquete sin episodios), solo PPO.
    # Hasta entonces el paquete no los llevaba y la 114 T27 no se podía lanzar en Colab.
    'madrl_obras': {'anonimizacion': 'grafo', 'factibilidad': True,                 # 074:RF-27
                    'entrenar': 'tools/madrl_entrenar.py --grafo {datos}/grafo.json --parametros {datos}/parametros.json '
                                '--politica gatv2 '
                                '--iteraciones 40 --semilla {semilla} --dispositivo cuda --salida {salida}/resultado.json '
                                '--modelo-salida {salida}/modelo --metricas {salida}/metricas.csv '      # 074:RF-33
                                '--episodios {datos}/episodios',
                    'puerta': 'tools/madrl_puerta.py aplicar'},
    # 069/079: el intérprete de órdenes (113:RF-18 a RF-20). Su guion leía el almacén del asistente y entrenaba con las
    # puertas dentro, y la prueba sellada no sale (RF-6); ahora ``--preparar-colab`` deja aquí el corpus entero y saca
    # su entrenamiento y su selección sin nombres (``en_origen``: ya anonimizado, se copia byte a byte), Colab entrena
    # y elige con ``--solo-entrenar`` y la puerta local calibra, mide y registra con el corpus entero. Con ``--afinar``,
    # como las corridas reales de la 079 y la 070 (la de la 070 T28 la cortó la memoria del equipo el 2026-11-24); las
    # épocas son las de la vía integral: ``{epocas}`` es el perfil del QLoRA y no aplica aquí. Esta va sin validación
    # cruzada y no saca ninguna orden humana; con ella, la familia de abajo. Sin punto de control: cada semilla se
    # rehace entera.
    'interprete_ordenes': {'anonimizacion': 'en_origen',
                           'entrenar': 'tools/asistente_entrenar.py --solo-entrenar {datos} --afinar '
                                       '--semillas {semilla} --descargar-codificador '
                                       '--output-json {salida}/resumen.json',
                           'puerta': 'tools/asistente_entrenar.py --examinar-colab'},
    # 113:RF-21: la misma, con la validación cruzada de la 070 (075:RF-35), la de la corrida de la 070 T28 que la
    # memoria del equipo cortó el 2026-11-24 en la vuelta 2 de 5. El usuario autorizó el 2026-11-27 que sus órdenes
    # humanas salgan anonimizadas; su paquete se prepara con ``--preparar-colab --validacion-cruzada`` y lleva
    # ``confirmadas.json`` con lo que entrena de cada una ya decidido aquí. La puerta es la misma y lee la sal local.
    'interprete_ordenes_cruzada': {'anonimizacion': 'en_origen',
                                   'entrenar': 'tools/asistente_entrenar.py --solo-entrenar {datos} --afinar '
                                               '--validacion-cruzada --semillas {semilla} --descargar-codificador '
                                               '--output-json {salida}/resumen.json',
                                   'puerta': 'tools/asistente_entrenar.py --examinar-colab'},
    # 113:RF-58 (orden del usuario del 2026-11-28: «el entrenamiento tiene que ser uno solo completo»): el agente
    # MASAC de obras (114:RF-24 a RF-27), con la red del gemelo del proyecto y los parámetros de su modo sombra en el
    # paquete (``grafo.json`` y ``parametros.json``, con seudónimos de 113:RF-23). Las redes van en CUDA y el entorno en
    # la CPU; 200 episodios por semilla frente a los 30 de la primera política de la web, y cada semilla es un
    # candidato. La puerta local la mide en la red real frente a la escalera y a NSGA-II; si pasa, queda en la web, en
    # sombra (actuar pide DIgSILENT, 114:RF-8). ``{epocas}`` no aplica. Sin punto de control: cada semilla se rehace.
    'masac_obras': {'anonimizacion': 'grafo', 'factibilidad': True,                 # 114:RF-34
                    'entrenar': 'tools/masac_agente.py entrenar --grafo {datos}/grafo.json '
                                '--parametros {datos}/parametros.json --episodios 200 --semilla {semilla} '
                                '--dispositivo cuda --salida {salida}/resultado.json --modelo-salida {salida}/modelo '
                                '--metricas {salida}/metricas.csv',                                   # 114:RF-66
                    'puerta': 'tools/masac_agente.py examinar'},
    # 113:RF-59 a RF-61: el oráculo PINN del gemelo (045). ``--preparar-colab`` deja aquí el reparto de custodia y saca
    # entrenamiento, validación y calibración con seudónimos (``en_origen``: ya anonimizado, se copia byte a byte); la
    # prueba no sale. Colab ajusta con ``--solo-entrenar`` y deja el candidato en ``{salida}/modelo``, fuera de
    # cualquier búfer; la puerta local lo examina con las puertas de siempre (045:RF-19) y la prueba de aquí. Las épocas
    # y la parada temprana son las del paquete: ``{epocas}`` no aplica. Sin punto de control: cada semilla se rehace.
    'pinn_gemelo': {'anonimizacion': 'en_origen',
                    'entrenar': 'tools/digital_twin_entrenar.py --solo-entrenar {datos} --salida {salida}/modelo '
                                '--semilla {semilla} --output-json {salida}/resumen.json',
                    'puerta': 'tools/digital_twin_entrenar.py --examinar-colab'},
    # Fuera, con su motivo (113:RF-58): la GRU temporal del gemelo (digital_twin_temporal_entrenar.py) lee los libros de
    # medición, que son datos crudos (RF-6); su red es pequeña y cabe en el equipo, y la GRU ya va a Colab dentro de
    # ``pronostico_demanda``.
}

_DETALLE_ANONIMIZACION = {
    'texto': 'nombres de empresa, sede, instalación y lugares ocultos al empaquetar',
    'en_origen': 'anonimizado al construir el dataset; copiado byte a byte',
    'tal_cual': 'red y curvas tal cual: es lo que aprende el modelo',
    'grafo': 'topología y valores eléctricos tal cual; cada objeto de DIgSILENT con un seudónimo estable',
}


def detalle_anonimizacion(familia: str) -> str:
    """113:RF-31: qué se anonimiza en una familia, con las palabras del manifiesto del paquete."""
    return _DETALLE_ANONIMIZACION[FAMILIAS[familia]['anonimizacion']]


#: Dónde se puede entrenar. «local» siempre (113:RF-16).
LOCAL, COLAB = 'local', 'colab'


class PaqueteProhibido(ValueError):
    """El paquete llevaría algo que nunca sale del equipo (113:RF-6)."""


class CandidatoRechazado(ValueError):
    """El candidato traído no cuadra con su revisión, sus artefactos o su paquete (113:RF-10)."""


def _sha(ruta: Path) -> str:
    with ruta.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def _canonico(valor: Any) -> bytes:
    return json.dumps(valor, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


#: 113:RF-74, RF-75: lo que una GPU grande (38 GiB o más: A100, H100, RTX PRO 6000) permite y la del equipo (8 GiB) no,
#: añadido al final de la orden de su familia (argparse se queda con el último valor). El 2026-11-29 el intérprete afinaba
#: con lotes de 32 y el pronóstico con 64, los de la RTX 4060, y el usuario pidió el entrenamiento oficial «con todas las
#: épocas para llegar a convergencia»: el intérprete y la PINN paran por su paciencia y no por su tope, MADRL y MASAC
#: tienen el presupuesto medido en la red de un sistema real (dos iteraciones de MADRL y su NSGA-II, 491 s; un episodio de MASAC,
#: 6,6 s). Viven aquí y no en el cuaderno, que no nombra familias (RF-58).
GPU_GRANDE_GIB = 38
AJUSTES_GPU_GRANDE: dict[str, str] = {
    'interprete_ordenes': '--afinar-lote 128 --afinar-epocas 30',
    'interprete_ordenes_cruzada': '--afinar-lote 128 --afinar-epocas 30',
    'pronostico_demanda': '--lote 256',
    'pinn_gemelo': '--epocas 1000',
    # 074:RF-16, RF-28: los de referencia de PPO, leídos en su código: tasa 5e-4, recorte del gradiente en 10 (MAPPO,
    # Yu et al., 2022, github.com/marlbenchmark/on-policy, onpolicy/config.py), 10 épocas (Stable-Baselines3
    # ``n_epochs``; MAPPO aconseja como mucho 10 en tareas difíciles) y GAE con λ = 0,95 (los dos); el recorte 0,2, γ 0,99
    # y la entropía 0,01 ya eran los suyos. 400 iteraciones son solo el techo: para tras 10 evaluaciones sin mejorar.
    # 074:RF-28, RF-31 (2026-12-03): 32 episodios por iteración en 4 minilotes y GATv2 de 128 con 4 cabezas. En la corrida
    # bdb72a42 hacía un paso de gradiente con todo el lote por época, con 8 episodios y una GAT de 32 con 2 cabezas.
    'madrl_obras': ('--iteraciones 400 --evaluar-cada 10 --paciencia 10 --tasa 0.0005 --epocas 10 --gae-lambda 0.95 '
                    '--recorte-gradiente 10 --episodios-por-iteracion 32 --minilotes 4 --ocultas 128 --cabezas 4'),
    # 114:RF-31: los de referencia, cada uno con su fuente: γ 0,99, tasas 3e-4, redes 2×256, lote 256, τ 0,005 y
    # memoria de 10⁶ (Haarnoja et al., 2018, arXiv 1812.05905, tabla de hiperparámetros de SAC; las tasas y la memoria,
    # también Christodoulou, 2019, arXiv 1910.07207, tabla 2); entropía objetivo 0,2 de la máxima y recorte del
    # gradiente en 5 (BenchMARL, conf/algorithm/masac.yaml y conf/experiment/base_experiment.yaml, la formulación que
    # sigue masac_politica.py). Cuatro actualizaciones por paso, las de siempre: cada paso es un flujo de carga de la
    # red entera y es lo caro; con una sola (Haarnoja) mil episodios de cuatro pasos aprenderían muy poco.
    # 114:RF-65 (2026-12-03): memoria de 10⁵. Con 1000 episodios de pocos pasos, una de 10⁶ no se llena nunca y guarda
    # hasta el final las transiciones de la política al azar del principio.
    'masac_obras': ('--episodios 1000 --evaluar-cada 25 --descuento 0.99 --tasa-actor 0.0003 --tasa-critico 0.0003 '
                    '--tasa-alfa 0.0003 --tau 0.005 --ocultas 256 --lote 256 --memoria 100000 --inicio 1000 '
                    '--entropia-objetivo 0.2 --recorte-gradiente 5 --paciencia 8'),
}
#: 113:RF-77: unidades que entrenan a la vez en una GPU grande: con las seis variantes del pronóstico y sus tres semillas
#: hay 18; nueve a la vez caben de sobra en 80 GiB y dejan CPU para LightGBM.
PARALELO_MAX = 9
#: 113:RF-81: núcleos de CPU mínimos de cada unidad: a la vez van las que dejan a cada una los suyos, y el cuaderno
#: reparte los núcleos entre ellas (OMP_NUM_THREADS y afines). El 2026-11-30, nueve unidades con todos los núcleos cada
#: una dejaron N-HiTS en 2645 s por origen frente a 107 s en la misma A100 con tres.
HILOS_POR_UNIDAD = 2
#: 113:RF-80: el grupo de cada familia, una celda del cuaderno por grupo: un fallo de un grupo no obliga a repetir los
#: demás y una celda se puede relanzar sola (usuario, 2026-11-29). El cuaderno nombra grupos, nunca familias (RF-58).
GRUPOS: dict[str, str] = {'pronostico_demanda': 'pronostico', 'pinn_gemelo': 'gemelo',
                          'asistente_redaccion': 'lenguaje', 'interprete_ordenes': 'lenguaje',
                          'interprete_ordenes_cruzada': 'lenguaje', 'madrl_obras': 'obras', 'masac_obras': 'obras'}
#: 113:RF-75: el experimento autorizado del asistente de redacción admite una o dos épocas (asistente_qlora.py, 072 T9b).
EPOCAS_MAXIMAS: dict[str, int] = {'asistente_redaccion': 2}
#: 113:RF-75: el fichero de Drive con estos ajustes, para los paquetes de una revisión que aún no los trae.
ARCHIVO_AJUSTES = 'ajustes_colab.json'

#: 113:RF-91: las tareas de entrenamiento abiertas que se cierran en Colab, cada una con su celda en el cuaderno: qué
#: entrena, con qué datos del paquete, la GPU, el tiempo, lo que hace falta antes y lo que deja en Drive para que la web
#: lo traiga sola (113:RF-88). Viven aquí y no en el cuaderno, que no nombra familias (RF-58). Los tiempos son los
#: medidos en la A100 de 80 GiB de Colab del 28-11 al 01-12 (``candidatos/resumen_corrida.csv``), con las semillas a la
#: vez; una tarea sin familias se cumple con cualquier corrida y su celda enseña la evidencia.
#: Usuario, 2026-12-05: «todo debe estar listo para el entrenamiento y lo lanzaré yo».
#: `pendiente` dice qué falta integrar en la revisión de los paquetes: su celda no entrena hasta que se quite.
_DEJA_CANDIDATO = ('candidatos/<paquete>_e<épocas>_s<semilla>[_<variante>]/ con candidato.json (lo último que se '
                   'escribe), metricas.csv, tiempos.json y registro.txt; la web lo trae sola')
TAREAS_COLAB: dict[str, dict[str, Any]] = {
    '089 T18': {'familias': ['pronostico_demanda'], 'variantes': ['cabecera_kW', 'cabecera_kVAR'],
                'pendiente': 'el lote L5 (iTransformer en la cabecera, rama feat/l5-itransformer-colab)',
                'que': 'iTransformer compite en la cabecera, en kW y en kVAR, con N-HiTS, PatchTST, TFT, GRU y LightGBM',
                'datos': 'curvas de cabecera del espacio, alimentadores y clientes con seudónimo, y sus exógenas',
                'gpu': 'A100', 'tiempo': '2 a 3 h (cabecera sin iTransformer: 1,8 h)',
                'previo': 'el lote L5 (iTransformer en la variante de cabecera, 089:RF-131) integrado en la revisión '
                          'con que se prepara el paquete del pronóstico',
                'deja': 'competicion.json con el paso de cada red por origen; ' + _DEJA_CANDIDATO},
    '113 T7': {'familias': ['asistente_redaccion'],
               'que': 'ensayo real del asistente de redacción (QLoRA) en la A100, con sus tiempos',
               'datos': 'exportación para Colab del corpus de redacción sellado: entrenamiento y selección',
               'gpu': 'A100', 'tiempo': '35 min',
               'previo': 'el corpus de redacción revisado y sellado (072 T9b)',
               'deja': 'el adaptador QLoRA de cada semilla; ' + _DEJA_CANDIDATO},
    '113 T26': {'familias': ['pronostico_demanda'],
                'que': 'reparto de núcleos entre unidades (RF-81) e interrupción que corta la cola (RF-82)',
                'datos': 'el paquete del pronóstico, sus seis variantes',
                'gpu': 'A100', 'tiempo': '3 a 4 h; para RF-82, interrumpir la celda a los pocos minutos',
                'previo': '',
                'deja': 'la celda dice cuántas unidades van a la vez y con cuántos hilos; el primer origen de N-HiTS '
                        'debe tardar menos de 1322 s (la mitad de 2645 s) en registro.txt; ' + _DEJA_CANDIDATO},
    '113 T28': {'familias': [],
                'que': 'el uso de la GPU y de la CPU, una fila por minuto, mientras entrena cualquier celda',
                'datos': 'ninguno propio', 'gpu': 'A100', 'tiempo': 'el de la celda que se ejecute',
                'previo': 'haber ejecutado al menos una celda de entrenamiento',
                'deja': 'candidatos/uso_recursos.csv', 'evidencia': 'candidatos/uso_recursos.csv'},
    '113 T29': {'familias': ['asistente_redaccion'],
                'que': 'las semillas del asistente de redacción bajan su base NF4 fijada y entrenan',
                'datos': 'exportación para Colab del corpus de redacción sellado',
                'gpu': 'A100', 'tiempo': '35 min', 'previo': 'el corpus de redacción sellado (072 T9b)',
                'deja': 'registro.txt sin «couldn\'t connect to huggingface.co»; ' + _DEJA_CANDIDATO},
    '113 T30': {'familias': ['masac_obras'],
                'que': 'MASAC con los ajustes de la GPU grande (1000 episodios, hiperparámetros de referencia)',
                'datos': 'la red del gemelo del proyecto con seudónimos y los límites de su modo sombra',
                'gpu': 'A100', 'tiempo': '20 a 30 min',
                'previo': 'el paquete de MASAC del proyecto preparado en la web con la revisión vigente',
                'deja': 'candidato.json con hiperparametros.ajuste_gpu «--episodios 1000 …»; ' + _DEJA_CANDIDATO},
    '114 T7': {'familias': ['madrl_obras'], 'pendiente': 'la integración I0 de los agentes de obras de la 114',
               'que': 'fase 1 de obras: MAPPO-GAT en la red de un sistema real (el candidato de obras, 114:RF-55)',
               'datos': 'la red del gemelo del sistema con seudónimos, sus parámetros y sus episodios si los hay',
               'gpu': 'A100', 'tiempo': '1 a 3 h (medido: 44 min a 2,7 h)',
               'previo': 'el paquete de obras del sistema preparado en la web con la revisión vigente',
               'deja': 'modelo/ con la política y su manifiesto para madrl_puerta.py; ' + _DEJA_CANDIDATO},
    '114 T21': {'familias': ['madrl_obras', 'masac_obras'],
                'pendiente': 'la integración I0 de los agentes de obras de la 114',
                'que': 'un ciclo completo de obras y transferencias con los episodios de los cuatro sistemas',
                'datos': 'un paquete de obras (MAPPO-GAT) y uno de MASAC por sistema, con su red y sus episodios',
                'gpu': 'A100', 'tiempo': '3 a 5 h (cuatro sistemas, uno tras otro)',
                'previo': 'los paquetes de los cuatro sistemas preparados en la web; el ciclo de la 050 abre en el '
                          'equipo con los episodios nuevos',
                'deja': _DEJA_CANDIDATO + '; la puerta local del ciclo (050) lo examina en el mismo ciclo'},
    '114 T27': {'familias': ['madrl_obras'], 'pendiente': 'la integración I0 de los agentes de obras de la 114',
                'que': 'MAPPO-GAT imita los episodios de la escalera del sistema y luego aprende con PPO',
                'datos': 'la red del sistema y sus episodios con obra medidos en DIgSILENT, con los mismos seudónimos',
                'gpu': 'A100', 'tiempo': '1 a 3 h',
                'previo': 'los episodios de la escalera del sistema (114 T16) en el almacén del agente; el paquete los '
                          'lleva solo al prepararlo en la web (113:RF-89)',
                'deja': 'metricas.csv por iteración y resultado.json con la imitación; ' + _DEJA_CANDIDATO},
    '070 T28': {'familias': ['interprete_ordenes_cruzada'],
                'que': 'el intérprete con las paráfrasis de la 070 T28 y su validación cruzada',
                'datos': 'entrenamiento y selección del corpus integral, con seudónimos, y las órdenes humanas '
                         'confirmadas que autorizó el usuario (113:RF-21)',
                'gpu': 'A100', 'tiempo': '2 h (medido: 1,7 a 1,9 h)',
                'previo': 'el paquete del intérprete con validación cruzada preparado en la web con la revisión vigente',
                'deja': 'validacion_colab.json y resumen.json; ' + _DEJA_CANDIDATO},
    '050 T4b': {'familias': sorted(FAMILIAS),
                'que': 'todas las familias del ciclo, para que el equipo las examine y publique como conjunto',
                'datos': 'los paquetes de todas las familias',
                'gpu': 'A100', 'tiempo': 'la suma de las demás: 8 a 12 h, en una o varias sesiones',
                'previo': 'los paquetes de todas las familias preparados en la web con la revisión vigente',
                'deja': _DEJA_CANDIDATO + '; el ciclo de la 050 publica el conjunto en el equipo'},
    '072 T9b': {'familias': ['asistente_redaccion'],
                'que': 'el asistente de redacción del PIDE con lo aprobado en la revisión del corpus',
                'datos': 'exportación para Colab del corpus de redacción sellado tras la revisión',
                'gpu': 'A100', 'tiempo': '35 min',
                'previo': 'la revisión humana del corpus registrada (tools/corpus_redaccion_pide.py --decisiones … '
                          '--revisor …) y el corpus sellado otra vez, antes de preparar su paquete',
                'deja': 'el adaptador QLoRA; la puerta local (asistente_qlora.py evaluar) lo examina con la prueba '
                        'sellada; ' + _DEJA_CANDIDATO},
}


def ajustes_colab() -> dict[str, Any]:
    """113:RF-74, RF-75: los ajustes que el cuaderno aplica a cada familia, sin que el cuaderno nombre ninguna."""
    return {'schema': 'csg-ajustes-colab-v1', 'gpu_grande_gib': GPU_GRANDE_GIB, 'paralelo_max': PARALELO_MAX,
            'hilos_por_unidad': HILOS_POR_UNIDAD,
            'grupos': dict(GRUPOS),
            'gpu_grande': dict(AJUSTES_GPU_GRANDE), 'epocas_maximas': dict(EPOCAS_MAXIMAS),
            'tareas': {k: dict(v) for k, v in TAREAS_COLAB.items()}}                 # 113:RF-91


def escribir_ajustes(drive: Path) -> Path:
    """113:RF-75: deja en Drive los ajustes vigentes, junto a la carpeta de paquetes."""
    from ..dominio.util import write_json_atomic
    ruta = Path(drive) / ARCHIVO_AJUSTES
    write_json_atomic(ruta, ajustes_colab())
    return ruta


def carpeta_drive(environ: Mapping[str, str] | None = None) -> Path | None:
    """La carpeta de Drive para Colab, o ``None`` si no hay: entonces solo se ofrece lo local (113:RF-16)."""
    entorno = os.environ if environ is None else environ
    if entorno.get(VARIABLE_DRIVE):
        return Path(entorno[VARIABLE_DRIVE])
    # Drive para escritorio crea «Mi unidad»; la carpeta del proyecto dentro se crea al preparar el primer paquete.
    return DRIVE_ESCRITORIO if DRIVE_ESCRITORIO.parent.parent.is_dir() else None


def opciones_de_entrenamiento(drive: Path | None) -> list[dict[str, Any]]:
    """Las opciones que ve el operador: este equipo siempre; Colab solo con su carpeta de Drive (113:RF-16)."""
    opciones = [{'donde': LOCAL, 'disponible': True, 'texto': 'En este equipo'}]
    opciones.append({'donde': COLAB, 'disponible': drive is not None, 'texto': 'En Colab Pro',
                     **({} if drive is not None else {'motivo': 'sin carpeta de Google Drive'})})
    return opciones


def repositorio_de(remoto: str) -> str:
    """«dueño/repositorio» de GitHub desde la URL del remoto ``origin`` (https o ssh).

    El nombre no se fija en el código: sale del clon, así un clon con otro nombre o una bifurcación abre su propio
    cuaderno, y Colab clona el mismo repositorio del que salió el paquete (plan 113).
    """
    m = re.fullmatch(r'(?:https://(?:[^@/]+@)?github\.com/|git@github\.com:)([\w.-]+/[\w.-]+?)(?:\.git)?/?',
                     remoto.strip())
    if not m:
        raise ValueError(f'el remoto origin no es de GitHub: {remoto.strip() or "(vacío)"}')
    return m.group(1)


def url_colab(revision: str, *, repositorio: str, cuaderno: str = CUADERNO) -> str:
    """El cuaderno en la revisión exacta, abierto desde GitHub: el código de Colab es el del commit (plan 113)."""
    if not re.fullmatch(r'[0-9a-f]{40}', revision):
        raise ValueError('la revisión debe ser un commit completo de 40 caracteres')
    if not re.fullmatch(r'[\w.-]+/[\w.-]+', repositorio):
        raise ValueError(f'repositorio de GitHub inválido: {repositorio}')
    return f'https://colab.research.google.com/github/{repositorio}/blob/{revision}/{cuaderno}'


def cambios_sin_commit(porcelana: str) -> list[str]:
    """113:RF-4: los ficheros con cambios sin commit (salida de ``git status --porcelain``); Colab no los vería."""
    return [linea[3:] for linea in porcelana.splitlines() if linea.strip()]


def prohibidos(ficheros: Iterable[Path], raiz: Path) -> list[str]:
    """113:RF-6: lo que no puede salir: datos crudos y conjuntos sellados, con su motivo."""
    malos = []
    for ruta in ficheros:
        rel = ruta.relative_to(raiz)
        if ruta.suffix.lower() in EXTENSIONES_CRUDAS:
            malos.append(f'{rel.as_posix()}: dato crudo de la distribuidora ({ruta.suffix.lower()})')
        elif any(_SELLADO.search(parte) for parte in rel.parts):
            malos.append(f'{rel.as_posix()}: conjunto sellado de evaluación')
    return malos


def _ficheros_que_salen(origen: Path) -> tuple[list[Path], list[str]]:
    """Los ficheros del dataset que irían en el paquete y los que se quedan en el equipo por ser locales (113:RF-51)."""
    todos = sorted(p for p in origen.rglob('*') if p.is_file())
    fuera = [p.relative_to(origen).as_posix() for p in todos if p.name in LOCALES_QUE_NO_SALEN]
    return [p for p in todos if p.name not in LOCALES_QUE_NO_SALEN], fuera


def _no_sale(ficheros: Iterable[Path], origen: Path) -> list[str]:
    """113:RF-6 y RF-52: lo prohibido, y un corpus de redacción sellado con rutas del equipo.

    No se limpia: sus fuentes entran en la huella de cada ejemplo y en la del corpus, y quitarlas lo invalidaría.
    """
    return prohibidos(ficheros, origen) + [
        f'{donde}: rutas de este equipo (sellado antes de 072:RF-69); vuelve a sellar el corpus con '
        'tools/corpus_redaccion_pide.py --sellar' for donde in rutas_del_equipo(origen)]


def _anonimizar_valor(valor: Any, catalogo) -> Any:
    if isinstance(valor, str):
        return sin_nombres(valor, catalogo)
    if isinstance(valor, list):
        return [_anonimizar_valor(v, catalogo) for v in valor]
    if isinstance(valor, dict):
        return {k: _anonimizar_valor(v, catalogo) for k, v in valor.items()}
    return valor


#: 113:RF-6: campos de los metadatos de un dataset que nunca salen del equipo, en cualquier modo: dicen los libros de la
#: distribuidora de los que salió (su nombre y su ruta). El ``dataset.json`` de ``pronostico_demanda.py
#: --guardar-dataset`` los lleva (113 T8, 2026-11-27); las curvas, que son lo que se aprende, sí salen.
CAMPOS_QUE_NO_SALEN = {'dataset.json': ('libros', 'avisos', 'apartados'),
                       'perfil.json': ('avisos', 'motivos_apartados')}
#: Aclaración de 113:RF-6 (2026-11-28): lo mismo dentro de cada serie (``objetivos[].fuente`` lleva los libros y el
#: medidor de los que salió), en lo apartado (``libro:<nombre>`` y sus motivos) y en los avisos del ``perfil.json``.
#: Quitarlos del todo rompía la lectura en Colab, porque ``abrir_dataset`` pide ``libros`` y ``apartados``; por eso
#: salen vacíos, y la huella, que es de las curvas, sigue valiendo.
CAMPOS_DE_SERIE_QUE_NO_SALEN = ('libros', 'avisos', 'medidor')


def _metadatos_sin_libros(datos: dict, quitar: Iterable[str]) -> dict:
    """113:RF-6: el ``dataset.json`` con sus campos de libros vacíos, también por serie; lo demás, tal cual."""
    limpio = {k: ([] if isinstance(v, list) else None) if k in quitar else v for k, v in datos.items()}
    if isinstance(limpio.get('objetivos'), list):
        limpio['objetivos'] = [{**o, 'fuente': {k: v for k, v in o['fuente'].items()
                                                if k not in CAMPOS_DE_SERIE_QUE_NO_SALEN}}
                               if isinstance(o, dict) and isinstance(o.get('fuente'), dict) else o
                               for o in limpio['objetivos']]
    return limpio


#: 113:RF-23: la ruta de un objeto de DIgSILENT en un grafo («ElmTerm:Network Model…\LL203.ElmNet\…_SEPALMAR.ElmTerm»).
_RUTA_PF = re.compile(r'^((?:Elm|Sta|Typ|Int)[A-Za-z0-9]*):(.+)$')
#: 113:RF-23: la sal de los seudónimos, la misma del corpus del intérprete (113:RF-18); nunca sale del equipo.
SAL_COLAB = 'colab/sal_seudonimos.bin'


def _sal_colab() -> bytes:
    import secrets

    from .asistente import almacen
    ruta = almacen.raiz() / SAL_COLAB
    if not ruta.is_file():
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(secrets.token_bytes(32))
    return ruta.read_bytes()


def sal_colab() -> bytes:
    """113:RF-23, RF-59: la sal de los seudónimos de este equipo, para los guiones que preparan su dataset (la PINN)."""
    return _sal_colab()


def grafo_sin_nombres(valor: Any, sal: bytes) -> Any:
    """113:RF-23: el grafo con cada ruta de objeto de DIgSILENT cambiada por un seudónimo estable de su misma clase.

    El 2026-11-28 el grafo de LL203 para MADRL llevaba la estructura del proyecto, los códigos de SED y el nombre de un
    cliente en una barra (``…_SEPALMAR``); el modelo aprende de la topología y los valores eléctricos, no de los
    nombres. La misma ruta da siempre el mismo seudónimo, así que la red queda igual de conectada.
    """
    import hmac

    def seudo(texto: str) -> str:
        m = _RUTA_PF.match(texto)
        if not m:
            return texto
        return f'{m.group(1)}:' + hmac.new(sal, texto.encode('utf-8'), hashlib.sha256).hexdigest()[:16]

    if isinstance(valor, dict):
        return {seudo(k) if isinstance(k, str) else k: grafo_sin_nombres(v, sal) for k, v in valor.items()}
    if isinstance(valor, list):
        return [grafo_sin_nombres(v, sal) for v in valor]
    return seudo(valor) if isinstance(valor, str) else valor

def _copiar(origen: Path, destino: Path, modo: str, catalogo) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    quitar = CAMPOS_QUE_NO_SALEN.get(origen.name.lower())
    if quitar:
        try:
            datos = json.loads(origen.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            datos = None
        if isinstance(datos, dict):
            write_json_atomic(destino, _metadatos_sin_libros(datos, quitar))
            return
    if modo == 'grafo' and origen.suffix.lower() == '.json':                       # 113:RF-23
        write_json_atomic(destino, grafo_sin_nombres(json.loads(origen.read_text(encoding='utf-8')), _sal_colab()))
        return
    if modo == 'grafo' and origen.suffix.lower() == '.jsonl':                      # 113:RF-89
        # Los episodios de la escalera, con la misma sal que su red: la obra de cada uno nombra el mismo seudónimo que
        # la barra o el tramo del grafo. Antes un JSONL salía copiado tal cual, con las rutas de DIgSILENT.
        sal = _sal_colab()
        with origen.open(encoding='utf-8') as f, destino.open('w', encoding='utf-8', newline='\n') as g:
            for linea in f:
                if linea.strip():
                    g.write(json.dumps(grafo_sin_nombres(json.loads(linea), sal), ensure_ascii=False) + '\n')
        return
    if modo == 'texto' and origen.suffix.lower() == '.jsonl':
        with origen.open(encoding='utf-8') as f, destino.open('w', encoding='utf-8', newline='\n') as g:
            for linea in f:
                if linea.strip():
                    g.write(json.dumps(_anonimizar_valor(json.loads(linea), catalogo), ensure_ascii=False) + '\n')
        return
    shutil.copy2(origen, destino)


def preparar_paquete(origen: Path | str, *, familia: str, revision: str, destino: Path | str,
                     repositorio: str, catalogo=None, ahora: Callable[[], datetime] = datetime.now,
                     variantes: Sequence[str] | None = None,
                     factibilidad: Callable[[Path, str], Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Deja en ``destino`` el paquete de un dataset con su manifiesto; nada a medias (113:RF-4, RF-5, RF-6, RF-9).

    Se escribe en una carpeta temporal junto al destino y se publica con un solo ``rename``: Drive nunca sincroniza un
    paquete incompleto. Devuelve el manifiesto. Con ``variantes``, el paquete entrena solo esas de su familia
    (113:RF-83), y su huella las cuenta: el mismo dataset con otras variantes es otro paquete.

    114:RF-34, 074:RF-27: una familia de obras pide ``factibilidad(carpeta, familia)`` (la de
    ``adaptadores.masac_entorno.factibilidad_de_carpeta``, que esta capa no importa) y no sale si con sus acciones no
    se puede llegar a norma. El 2026-12-01 salió la red real de un sistema que ninguna acción dejaba en norma y se
    gastaron tres semillas en una A100.
    """
    if familia not in FAMILIAS:
        raise ValueError(f'familia desconocida: {familia} (conocidas: {", ".join(sorted(FAMILIAS))})')
    elegidas = sorted(set(variantes or ()))
    conocidas = FAMILIAS[familia].get('variantes') or {}
    ajenas = [v for v in elegidas if v not in conocidas]
    if ajenas:
        raise ValueError(f'{familia} no tiene las variantes {", ".join(ajenas)} '
                         f'(tiene: {", ".join(sorted(conocidas)) or "ninguna"})')
    url_colab(revision, repositorio=repositorio)           # valida la revisión y el repositorio
    origen, destino = Path(origen), Path(destino)
    comprobada = None
    if FAMILIAS[familia].get('factibilidad'):
        if factibilidad is None:
            raise ValueError(f'{familia} pide la comprobación de factibilidad antes de salir a Colab')
        comprobada = dict(factibilidad(origen, familia))
        if not comprobada.get('factible'):
            raise PaqueteInfactible(str(comprobada.get('motivo') or 'no llega a norma con sus acciones'))
    ficheros, locales = _ficheros_que_salen(origen)
    if not ficheros:
        raise ValueError(f'{origen}: el dataset no tiene ficheros')
    malos = _no_sale(ficheros, origen)
    if malos:
        raise PaqueteProhibido('no sale del equipo: ' + '; '.join(malos))
    modo = FAMILIAS[familia]['anonimizacion']
    destino.mkdir(parents=True, exist_ok=True)
    temporal = destino / f'.preparando_{os.getpid()}'
    shutil.rmtree(temporal, ignore_errors=True)
    try:
        lista = []
        for ruta in ficheros:
            rel = ruta.relative_to(origen).as_posix()
            copia = temporal / 'datos' / rel
            _copiar(ruta, copia, modo, catalogo)
            lista.append({'ruta': rel, 'sha256': _sha(copia), 'bytes': copia.stat().st_size,
                          'sha256_origen': _sha(ruta)})
        huella = hashlib.sha256(_canonico(lista if not elegidas else {'ficheros': lista, 'variantes': elegidas})).hexdigest()
        manifiesto = {
            'schema': SCHEMA_PAQUETE, 'familia': familia, 'revision': revision, 'repositorio': repositorio,
            'huella': huella,
            'creado': ahora().isoformat(timespec='seconds'), 'origen': origen.name,
            'anonimizacion': {'modo': modo, 'detalle': _DETALLE_ANONIMIZACION[modo]},
            'excluidos': 'datos crudos (TXT, MDB, .bak, libros, DGS, PFD) y conjuntos sellados (113:RF-6)',
            'locales_fuera': locales,                       # 113:RF-51
            'ficheros': lista,
        }
        if elegidas:
            manifiesto['variantes'] = elegidas              # 113:RF-83
        if comprobada is not None:                          # 114:RF-34: con qué llegó a norma
            manifiesto['factibilidad'] = {k: comprobada.get(k) for k in ('factible', 'escalera', 'nsga2', 'agentes',
                                                                          'sin_acciones')}
        write_json_atomic(temporal / 'manifiesto.json', manifiesto)
        final = destino / f'{familia}_{revision[:8]}_{huella[:8]}'
        if final.exists():                                  # el mismo paquete ya está: misma huella, mismo contenido
            shutil.rmtree(temporal)
            return verificar_paquete(final)
        os.replace(temporal, final)
        escribir_ajustes(destino.parent)    # 113:RF-75: con cada paquete, los ajustes vigentes junto a la carpeta
        return manifiesto
    finally:
        shutil.rmtree(temporal, ignore_errors=True)


def verificar_paquete(carpeta: Path | str) -> dict[str, Any]:
    """Relee un paquete y comprueba cada huella; lo usa la primera celda del cuaderno antes de entrenar."""
    carpeta = Path(carpeta)
    manifiesto = json.loads((carpeta / 'manifiesto.json').read_text(encoding='utf-8'))
    if manifiesto.get('schema') != SCHEMA_PAQUETE:
        raise ValueError(f'{carpeta}: no es un paquete de Colab ({manifiesto.get("schema")})')
    for f in manifiesto['ficheros']:
        ruta = carpeta / 'datos' / f['ruta']
        if not ruta.is_file() or _sha(ruta) != f['sha256']:
            raise ValueError(f'{carpeta.name}: {f["ruta"]} no coincide con su huella')
    variantes = manifiesto.get('variantes')              # 113:RF-83: la huella cuenta las variantes pedidas
    contenido = manifiesto['ficheros'] if not variantes else {'ficheros': manifiesto['ficheros'], 'variantes': variantes}
    if hashlib.sha256(_canonico(contenido)).hexdigest() != manifiesto['huella']:
        raise ValueError(f'{carpeta.name}: la lista de ficheros no coincide con la huella del paquete')
    return manifiesto


def manifiesto_candidato(*, familia: str, revision: str, paquete: str, semilla: int, entorno: Mapping[str, Any],
                         hiperparametros: Mapping[str, Any], metricas: Mapping[str, Any], carpeta: Path | str,
                         pruebas: Iterable[Mapping[str, Any]] = (),
                         ahora: Callable[[], datetime] = datetime.now) -> dict[str, Any]:
    """113:RF-8, RF-9: lo que deja el cuaderno junto a cada candidato, con todas las pruebas de la búsqueda."""
    carpeta = Path(carpeta)
    artefactos = [{'ruta': p.relative_to(carpeta).as_posix(), 'sha256': _sha(p)}
                  for p in sorted(carpeta.rglob('*')) if p.is_file() and p.name != 'candidato.json']
    return {'schema': SCHEMA_CANDIDATO, 'familia': familia, 'revision': revision, 'paquete': paquete,
            'semilla': semilla, 'entorno': dict(entorno), 'hiperparametros': dict(hiperparametros),
            'metricas': dict(metricas), 'pruebas': [dict(p) for p in pruebas], 'artefactos': artefactos,
            'creado': ahora().isoformat(timespec='seconds')}


def verificar_candidato(carpeta: Path | str, *, revision: str,
                        paquetes: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """113:RF-10: el candidato vale si es de esta revisión, de un paquete conocido de su familia y está entero.

    ``paquetes`` son los manifiestos de los paquetes preparados aquí, por su huella. Lanza
    :class:`CandidatoRechazado` con el motivo; si vale, devuelve su manifiesto.
    """
    carpeta = Path(carpeta)
    ruta = carpeta / 'candidato.json'
    if not ruta.is_file():
        raise CandidatoRechazado(f'{carpeta.name}: sin candidato.json')
    m = json.loads(ruta.read_text(encoding='utf-8'))
    if m.get('schema') != SCHEMA_CANDIDATO:
        raise CandidatoRechazado(f'{carpeta.name}: formato desconocido ({m.get("schema")})')
    if m.get('revision') != revision:
        raise CandidatoRechazado(f'{carpeta.name}: entrenado con la revisión {str(m.get("revision"))[:8]}, '
                                 f'y la de este equipo es {revision[:8]}')
    # 113:RF-87: el de su familia con esa huella, aunque otra familia comparta los mismos datos.
    paquete = paquetes.get(f"{m.get('familia')}:{m.get('paquete')}") or paquetes.get(m.get('paquete'))
    if paquete is None:
        raise CandidatoRechazado(f'{carpeta.name}: su paquete {str(m.get("paquete"))[:8]} no salió de este equipo')
    if paquete.get('familia') != m.get('familia'):
        raise CandidatoRechazado(f'{carpeta.name}: familia {m.get("familia")} con un paquete de '
                                 f'{paquete.get("familia")}')
    if not m.get('artefactos'):
        raise CandidatoRechazado(f'{carpeta.name}: sin artefactos')
    for a in m['artefactos']:
        p = carpeta / a['ruta']
        if not p.is_file() or _sha(p) != a['sha256']:
            raise CandidatoRechazado(f'{carpeta.name}: {a["ruta"]} falta o no coincide con su huella')
    return m


def traer_candidatos(origen: Path | str, destino: Path | str, *, revision: str,
                     paquetes: Mapping[str, Mapping[str, Any]],
                     solo: Iterable[str] | None = None) -> list[dict[str, Any]]:
    """113:RF-10, RF-11: copia a ``destino`` los candidatos que cuadran, sin activar nada; los demás, con su motivo.

    Cada aceptado queda en ``destino/<familia>/<carpeta>`` con la orden local de su puerta, la misma que examina a un
    candidato entrenado en el equipo (113:RF-16). ``solo`` limita a esas carpetas (113:RF-88: lo que aún no se trajo).

    113:RF-88: un candidato que no se puede leer o copiar (Drive aún lo baja, un ``candidato.json`` a medias) queda con
    su motivo y los demás siguen; antes, un JSON a medias cortaba el «traer» de todos con su excepción.
    """
    origen, destino = Path(origen), Path(destino)
    elegidos = None if solo is None else set(solo)
    resultados = []
    for carpeta in sorted(p for p in origen.iterdir() if p.is_dir()) if origen.is_dir() else []:
        if elegidos is not None and carpeta.name not in elegidos:
            continue
        temporal = None
        try:
            m = verificar_candidato(carpeta, revision=revision, paquetes=paquetes)
            puerta = FAMILIAS[m['familia']]['puerta']
            final = destino / m['familia'] / carpeta.name
            if not final.exists():
                temporal = final.with_name(f'.trayendo_{carpeta.name}')
                shutil.rmtree(temporal, ignore_errors=True)
                shutil.copytree(carpeta, temporal)
                verificar_candidato(temporal, revision=revision, paquetes=paquetes)
                os.replace(temporal, final)
                temporal = None
        except KeyError as e:
            resultados.append({'candidato': carpeta.name, 'aceptado': False,
                               'motivo': f'{carpeta.name}: familia desconocida en este equipo ({e})'})
            continue
        except (ValueError, OSError) as e:                  # CandidatoRechazado es un ValueError
            motivo = str(e) or repr(e)
            resultados.append({'candidato': carpeta.name, 'aceptado': False,
                               'motivo': motivo if motivo.startswith(carpeta.name) else f'{carpeta.name}: {motivo}'})
            continue
        finally:
            if temporal is not None:
                shutil.rmtree(temporal, ignore_errors=True)
        resultados.append({'candidato': carpeta.name, 'aceptado': True, 'familia': m['familia'],
                           'carpeta': str(final), 'puerta': puerta, 'activado': False})
    return resultados


#: 113:RF-88: lo que «traer» automático vio en Drive y no cuadró, con la firma de su carpeta y la revisión con que se
#: miró: no se vuelve a verificar (con sus huellas) en cada vuelta de la vigilancia, sino cuando algo de eso cambia.
REGISTRO_RECHAZADOS = 'rechazados_al_traer.json'


def firma_de_carpeta(carpeta: Path | str) -> str:
    """113:RF-88: ficheros, bytes y última fecha de una carpeta, sin leer su contenido.

    Drive para escritorio baja un resultado fichero a fichero: el ``candidato.json`` puede llegar antes que los pesos.
    Lo que se rechazó a medias se mira otra vez cuando su carpeta cambia, y no en cada vuelta."""
    n = total = ultima = 0
    for p in Path(carpeta).rglob('*'):
        if p.is_file():
            st = p.stat()
            n, total, ultima = n + 1, total + st.st_size, max(ultima, st.st_mtime_ns)
    return f'{n}:{total}:{ultima}'


def _ya_traido(destino: Path, nombre: str) -> bool:
    """El candidato ya está en ``destino/<familia>/<nombre>``, de cualquier familia: se mira sin abrir su manifiesto."""
    return destino.is_dir() and any((d / nombre).is_dir() for d in destino.iterdir() if d.is_dir())


def leer_rechazados(registro: Path | str) -> dict[str, dict[str, Any]]:
    """113:RF-88: el registro de rechazados; uno ilegible o ausente es vacío (como mucho, se verifica otra vez)."""
    try:
        datos = json.loads(Path(registro).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in datos.items() if isinstance(v, dict)} if isinstance(datos, dict) else {}


def por_traer(origen: Path | str, destino: Path | str, *, rechazados: Mapping[str, Mapping[str, Any]],
              revision: Callable[[], str]) -> list[Path]:
    """113:RF-88: las carpetas de resultados de Drive que aún no están traídas, sin leer sus artefactos.

    Barato para la vigilancia de cada minuto: una lista de Drive y otra de lo traído; solo un rechazado anterior se
    compara por su firma y la revisión (que se pide una vez y solo entonces). Una carpeta sin ``candidato.json`` es una
    corrida que Colab aún no terminó (lo escribe al final, con las huellas de sus artefactos) y no cuenta."""
    origen, destino = Path(origen), Path(destino)
    if not origen.is_dir():
        return []
    rev: list[str] = []
    salida = []
    for carpeta in sorted(p for p in origen.iterdir() if p.is_dir() and not p.name.startswith('.')):
        if _ya_traido(destino, carpeta.name) or not (carpeta / 'candidato.json').is_file():
            continue
        visto = rechazados.get(carpeta.name)
        if visto is not None:
            if not rev:
                rev.append(revision())
            if visto.get('revision') == rev[0] and visto.get('firma') == firma_de_carpeta(carpeta):
                continue
        salida.append(carpeta)
    return salida


def traer_nuevos(origen: Path | str, destino: Path | str, *, revision: str,
                 paquetes: Callable[[], Mapping[str, Mapping[str, Any]]], registro: Path | str,
                 ahora: Callable[[], datetime] = datetime.now) -> list[dict[str, Any]]:
    """113:RF-88: trae solo lo de Drive que aún no está, con las comprobaciones de «traer» (RF-10, RF-11).

    Lo traído no se sobrescribe ni se borra, y en Drive no se escribe nada: el registro de rechazados vive en el
    equipo (``registro``). Un rechazado queda con su motivo y no para a los demás. ``paquetes`` se lee solo si hay algo
    que traer: son los manifiestos de Drive, y la vigilancia no debe abrirlos cada minuto."""
    origen, destino, registro = Path(origen), Path(destino), Path(registro)
    rechazados = leer_rechazados(registro)
    pendientes = por_traer(origen, destino, rechazados=rechazados, revision=lambda: revision)
    if not pendientes:
        return []
    resultados = traer_candidatos(origen, destino, revision=revision, paquetes=paquetes(),
                                  solo={p.name for p in pendientes})
    for r in resultados:
        if r.get('aceptado'):
            rechazados.pop(r['candidato'], None)
        else:
            rechazados[r['candidato']] = {'firma': firma_de_carpeta(origen / r['candidato']), 'revision': revision,
                                          'motivo': r.get('motivo'), 'visto': ahora().isoformat(timespec='seconds')}
    registro.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(registro, rechazados)
    return resultados


def paquetes_de(carpeta: Path | str) -> dict[str, dict[str, Any]]:
    """Los manifiestos de los paquetes de una carpeta, por su huella (los que salieron de este equipo).

    113:RF-87: también por ``familia:huella``. MADRL y MASAC se preparan con el mismo grafo y salen con la misma huella;
    el 2026-11-30 «traer» rechazó los tres candidatos de MADRL con «familia madrl_obras con un paquete de masac_obras»
    porque solo quedaba el último paquete leído de esa huella."""
    carpeta = Path(carpeta)
    hallados = {}
    for m in sorted(carpeta.glob('*/manifiesto.json')) if carpeta.is_dir() else []:
        dato = json.loads(m.read_text(encoding='utf-8'))
        if dato.get('schema') == SCHEMA_PAQUETE:
            hallados[dato['huella']] = dato
            hallados[f"{dato.get('familia')}:{dato['huella']}"] = dato
    return hallados


def orden_de_entrenamiento(familia: str, *, datos: str, salida: str, semilla: int = 11, epocas: int = 1) -> str:
    """La orden de ``tools/`` que entrena una familia: la misma en el equipo y en el cuaderno (113:RF-14, RF-16)."""
    if familia not in FAMILIAS:
        raise ValueError(f'familia desconocida: {familia}')
    return FAMILIAS[familia]['entrenar'].format(datos=datos, salida=salida, semilla=semilla, epocas=epocas)


def hay_datos_nuevos(actuales: int, al_entrenar: int, *, minimo_relativo: float = 0.2,
                     minimo_absoluto: int = 50) -> bool:
    """113:RF-13: proponer reentrenar cuando los ejemplos crecieron lo bastante desde el último entrenamiento."""
    nuevos = actuales - al_entrenar
    return nuevos >= minimo_absoluto and (al_entrenar <= 0 or nuevos / al_entrenar >= minimo_relativo)


#: 113:RF-13: lo que se preparó para cada familia, en local (el almacén del asistente), para saber cuándo creció.
REGISTRO_PREPARADOS = 'preparados.json'


def ejemplos_de(carpeta: Path | str) -> int:
    """Los ejemplos de un dataset: líneas no vacías de sus JSONL, sin contar los conjuntos sellados (113:RF-6)."""
    carpeta = Path(carpeta)
    total = 0
    for ruta in sorted(carpeta.rglob('*.jsonl')) if carpeta.is_dir() else ():
        if any(_SELLADO.search(parte) for parte in ruta.relative_to(carpeta).parts):
            continue
        with ruta.open(encoding='utf-8', errors='replace') as f:
            total += sum(1 for linea in f if linea.strip())
    return total


def registrar_preparado(registro: Path | str, *, familia: str, origen: Path | str, ejemplos: int, huella: str,
                        ahora: Callable[[], datetime] = datetime.now) -> dict[str, Any]:
    """113:RF-13: anota la carpeta y los ejemplos con que se preparó la familia; el último paquete manda."""
    registro = Path(registro)
    datos = leer_preparados(registro)
    datos[familia] = {'origen': str(Path(origen)), 'ejemplos': int(ejemplos), 'huella': huella,
                      'preparado': ahora().isoformat(timespec='seconds')}
    registro.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(registro, datos)
    return datos[familia]


def leer_preparados(registro: Path | str) -> dict[str, Any]:
    """El registro de lo preparado; uno ilegible o ausente es un registro vacío (nunca bloquea entrenar en local)."""
    try:
        datos = json.loads(Path(registro).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in datos.items() if isinstance(v, dict)} if isinstance(datos, dict) else {}


def avisos_de_reentreno(registro: Path | str) -> list[dict[str, Any]]:
    """113:RF-13: las familias cuyo dataset creció lo bastante desde que se preparó, para proponer reentrenarlas.

    Se vuelve a contar la misma carpeta que se empaquetó: el 2026-11-26 el corpus de redacción de la 072 tenía sus
    ejemplos en JSONL, y lo que el operador añade al reconstruirlo es lo que hay que comparar.
    """
    avisos = []
    for familia, dato in sorted(leer_preparados(registro).items()):
        origen = Path(str(dato.get('origen', '')))
        if familia not in FAMILIAS or not origen.is_dir():
            continue
        antes, ahora_n = int(dato.get('ejemplos') or 0), ejemplos_de(origen)
        if hay_datos_nuevos(ahora_n, antes):
            avisos.append({'familia': familia, 'origen': str(origen), 'ejemplos_al_preparar': antes,
                           'ejemplos': ahora_n, 'nuevos': ahora_n - antes, 'preparado': dato.get('preparado')})
    return avisos


def previa_paquete(origen: Path | str, *, familia: str) -> dict[str, Any]:
    """113:RF-4: lo que subiría, antes de que el operador confirme: ficheros, tamaño, anonimización y lo prohibido."""
    if familia not in FAMILIAS:
        raise ValueError(f'familia desconocida: {familia} (conocidas: {", ".join(sorted(FAMILIAS))})')
    origen = Path(origen)
    if not origen.is_dir():
        raise ValueError(f'{origen}: no es una carpeta')
    ficheros, _locales = _ficheros_que_salen(origen)
    modo = FAMILIAS[familia]['anonimizacion']
    return {'ficheros': len(ficheros), 'bytes': sum(p.stat().st_size for p in ficheros),
            'prohibidos': _no_sale(ficheros, origen), 'anonimizacion': _DETALLE_ANONIMIZACION[modo]}


class PaqueteInfactible(ValueError):
    """114:RF-34: con las acciones del entorno ningún método llega a norma: entrenar no aprendería nada."""


class SinGpu(RuntimeError):
    """Colab sin GPU: entrenar ahí no aportaría nada frente al equipo."""


def perfil_colab(gpu: str | None, vram_gib: float | None) -> dict[str, Any]:
    """Lo que se entrena en Colab según su GPU, para que Colab Pro aporte frente al equipo (orden del 2026-11-26).

    El usuario: «debe preparar para Colab Pro, si no, de nada serviría usar Colab». El equipo tiene una RTX 4060 de
    8 GB y entrena una época con una semilla; una A100 o una H100 entrena tres épocas con tres semillas en el mismo
    tiempo, y cada semilla es un candidato que pasa sus puertas por su cuenta (elegir entre varias semillas es la
    búsqueda que admite el QLoRA, 113:RF-8). La orden es la misma de ``tools/``: solo cambian sus parámetros (RF-16).
    """
    if not gpu or not vram_gib:
        raise SinGpu('Colab no asignó GPU: en «Entorno de ejecución → Cambiar tipo», elige A100, H100 o L4.')
    if vram_gib >= 38:
        epocas, semillas, nota = 3, [11, 12, 13], 'GPU grande: tres épocas y tres semillas'
    elif vram_gib >= 20:
        epocas, semillas, nota = 2, [11, 12], 'L4: dos épocas y dos semillas'
    else:
        epocas, semillas, nota = 1, [11], ('GPU como la del equipo: en Colab Pro elige A100 o L4 para que aporte; '
                                           'con esta se entrena lo mismo que en el equipo')
    return {'gpu': gpu, 'vram_gib': round(float(vram_gib), 1), 'epocas': epocas, 'semillas': semillas, 'nota': nota}
