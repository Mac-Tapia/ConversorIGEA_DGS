"""La puerta del aprendizaje en alimentadores no vistos y la orden que lo confirma en DIgSILENT (spec 074, T8).

El 2026-11-21 el bloque de GPU informó que nada aplicaba ``puerta_del_aprendizaje`` sobre redes que el modelo no
vio: la política GATv2 se medía en la misma red de su entrenamiento. Aquí se declara la separación, se sella con su
huella antes de aplicar (si cambia después, la puerta no corre: elegir los no vistos tras ver el resultado sería
medir a favor) y se decide «pasa» o «archivar» con la medida de cada red (074:RF-6, RF-13, RF-14).

Nada de aquí escribe en DIgSILENT: lo que pasa se confirma por la ruta de la spec 011 en la web, solo en un proyecto
de prueba (074:RF-10). El piloto que no pasa se archiva con su medida, sin integrarlo en el flujo.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ..aplicacion.escalera_optima import BIBLIOTECA_TIPOS
from ..dominio.util import write_json_atomic
from ..dominio.util import sha256_file
# 2026-12-09: el manifiesto del modelo y la huella de las redes viven en madrl_obras. Aquí los importaba
# madrl_politica (guardar_mappo) y este módulo importaba madrl_politica (obras_de_la_politica): un ciclo entre los dos
# que la guarda de capas (002:RF-4) no admite. Los nombres siguen aquí para quien los llama desde la puerta.
from .madrl_obras import (  # noqa: F401 - alimentadores_de, sed_de, red_declarada y manifiesto_modelo, por la puerta
    ESQUEMA_MODELO,
    Accion,
    ParametrosObras,
    alimentadores_de,
    huella_contenido,
    huella_grafo,
    manifiesto_modelo,
    puerta_del_aprendizaje,
    red_declarada,
    sed_de,
    zonas_por_alimentador,
)

ESQUEMA_SEPARACION = 'convertersmartgrid-madrl-separacion-v1'
ESQUEMA_ORDEN = 'convertersmartgrid-madrl-confirmacion-v1'
#: Solo un proyecto cuyo nombre empieza así recibe las obras aprendidas: los proyectos trabajados no se tocan en una
#: prueba (como las copias ``PRUEBA064_`` de la restitución, spec 064).
PREFIJO_PRUEBA = 'PRUEBA'
#: Las obras del piloto son las de «Con proyecto» (spec 074, alcance).
CASO_OBRAS = 'Con proyecto'
SEPARACION = 'separacion.json'


class PuertaError(ValueError):
    """Una separación, un modelo o una orden con los que la puerta no se puede aplicar."""


_huella = huella_contenido


# Auditoría D.2 (2026-11-24): la huella de un fichero es una sola, la de dominio/util; este nombre queda por quien lo llama.
huella_fichero = sha256_file


#: 074:RF-34: la carpeta, junto al dataset preparado (fuera de lo que sale a Colab), con las redes no vistas selladas.
NO_VISTOS = 'no_vistos'
#: 074:RF-34: el sello de cada red no vista: su huella, tomada al preparar el paquete, antes de entrenar.
SELLO_NO_VISTO = 'sello.json'


def sellar_no_visto(origen: Path | str, destino: Path | str, *, proyecto: str) -> str:
    """074:RF-34: aparta la red de ``origen`` (su ``grafo.json`` y sus parámetros) en ``destino`` y la sella con la huella
    de su grafo antes de entrenar; devuelve esa huella. Lo que haya en ``destino`` se reemplaza."""
    import shutil

    origen, destino = Path(origen), Path(destino)
    grafo = json.loads((origen / 'grafo.json').read_text(encoding='utf-8'))
    shutil.rmtree(destino, ignore_errors=True)
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(origen), str(destino))
    h = huella_grafo(grafo)
    write_json_atomic(destino / SELLO_NO_VISTO, {'huella': h, 'proyecto': str(proyecto)})
    return h


def redes_no_vistas(carpeta: Path | str) -> tuple[list[Path], str | None]:
    """074:RF-34: los ``grafo.json`` de las redes no vistas selladas de ``carpeta``, o por qué no se puede medir.

    Una red cuyo grafo ya no da la huella de su sello no se usa: elegir o cambiar los no vistos después de entrenar
    sería medir a favor (074:RF-13)."""
    base = Path(carpeta) / NO_VISTOS
    sellos = sorted(base.glob(f'*/{SELLO_NO_VISTO}')) if base.is_dir() else []
    if not sellos:
        return [], ('el paquete no dejó redes no vistas selladas en este equipo (hacen falta al menos cuatro sistemas '
                    'para apartar uno); la puerta se reintenta sola cuando estén')
    grafos = []
    for sello in sellos:
        ruta = sello.parent / 'grafo.json'
        try:
            esperada = json.loads(sello.read_text(encoding='utf-8'))['huella']
            grafo = json.loads(ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError, KeyError) as exc:
            return [], f'la red no vista {sello.parent.name} no se lee ({exc})'
        if huella_grafo(grafo) != esperada:
            return [], f'la red no vista {sello.parent.name} cambió después de sellarla: no se mide con ella'
        grafos.append(ruta)
    return grafos, None


def obras_de_la_politica(grafo: Mapping[str, Any], parametros: ParametrosObras, politica: Any, *,
                         factor_valle: float | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Lo que elige la política MAPPO-GAT en ``grafo``, sin azar: su medida en el entorno y cada obra como la guarda la
    web (``obra_de``).

    La usan la puerta (``tools/madrl_puerta.py``) y la escalera de la web cuando la política está promovida (114:RF-138):
    las dos leen las mismas obras de la misma manera. 114:RF-166: con el ``factor_valle`` del entrenamiento; sin él, una
    obra que da sobretensión en valle pasaba la puerta, y la política veía una red distinta de la que aprendió."""
    from .madrl_obras import EntornoObras, EntornoPlano
    from .madrl_politica import evaluar_politica

    plano = EntornoPlano(EntornoObras(grafo, zonas_por_alimentador(grafo), parametros, factor_valle=factor_valle,
                                      por_fases=bool(getattr(politica, 'fases', False))))       # 114:RF-167
    aprendido = evaluar_politica(plano, politica)
    obras = [{'agente': a, 'tipo': x.tipo, 'elemento': x.elemento, 'costo': x.costo, 'km': float(x.km or 0.0),
              'obra': obra_de(x, parametros)}
             for a, hechas in sorted(plano.e.hechas.items())
             for x in (plano.e.acciones[a][i] for i in sorted(hechas - plano.e.retiradas[a]))]
    return aprendido, obras


#: 113:RF-23: un seudónimo del paquete de Colab, ``Clase:`` y 16 cifras hexadecimales.
SEUDONIMO = re.compile(r'^[A-Za-z0-9]+:[0-9a-f]{16}$')


def parametros_de(manifiesto: Mapping[str, Any]) -> ParametrosObras:
    """Los mismos límites y costos del entrenamiento: con otros, la puerta compararía otra cosa."""
    if manifiesto.get('esquema') != ESQUEMA_MODELO:
        raise PuertaError('El modelo no trae su manifiesto del piloto: entrénelo con --modelo-salida.')
    return ParametrosObras(**manifiesto['parametros'])


def sellar_separacion(manifiesto: Mapping[str, Any], no_vistos: Sequence[Mapping[str, Any]],
                      entrenadas: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """La separación entre lo visto y lo no visto, comprobada y sellada antes de aplicar nada (074:RF-13).

    074:RF-20: si el modelo se entrenó con seudónimos (el paquete de Colab), sus alimentadores no se pueden comparar con
    los de las redes no vistas: se pide la red de entrenamiento local (``entrenadas``) y se comparan las SED por su nombre
    corto. El 2026-11-30 AL209 pasó por no vista y comparte SE20731-2 y SE20731-3 con la red de Pisco del entrenamiento."""
    entrenamiento = list(manifiesto.get('entrenamiento') or [])
    if not entrenamiento:
        raise PuertaError('El modelo no dice con qué redes se entrenó: sin eso no hay alimentadores «no vistos».')
    if not no_vistos:
        raise PuertaError('Falta al menos una red no vista.')
    con_seudonimos = any(SEUDONIMO.match(str(a)) for r in entrenamiento for a in r.get('alimentadores') or [])
    if con_seudonimos and not entrenadas:
        raise PuertaError('El modelo se entrenó con seudónimos (paquete de Colab): dé la red de entrenamiento local con '
                          '--entrenada para comprobar que las no vistas no comparten SED con ella.')
    sed_vistas = {s for r in entrenadas for s in r.get('sed') or []}
    for red in no_vistos:
        comunes = sorted(sed_vistas.intersection(red.get('sed') or []))
        if comunes:
            raise PuertaError(f"{red['nombre']}: comparte {len(comunes)} SED con la red de entrenamiento, empezando por "
                              f'{comunes[0]}: no es una red no vista.')
    huellas = {r['huella'] for r in entrenamiento}
    vistos = {a for r in entrenamiento for a in r.get('alimentadores') or []}
    propios: set[str] = set()
    for red in no_vistos:
        if not red.get('alimentadores'):
            raise PuertaError(f"{red['nombre']}: la red no tiene ningún alimentador con fuente.")
        if red['huella'] in huellas:
            raise PuertaError(f"{red['nombre']}: es una de las redes del entrenamiento, no una no vista.")
        repetidos = sorted(vistos.intersection(red['alimentadores']))
        if repetidos:
            raise PuertaError(f"{red['nombre']}: {len(repetidos)} de sus alimentadores ya se vieron al entrenar, "
                              f"empezando por {repetidos[0]}.")
        dobles = sorted(propios.intersection(red['alimentadores']))
        if dobles:
            raise PuertaError(f"{red['nombre']}: repite alimentadores de otra red no vista, empezando por {dobles[0]}.")
        propios.update(red['alimentadores'])
    datos = {'esquema': ESQUEMA_SEPARACION, 'modelo': manifiesto['huella_pesos'], 'parametros': manifiesto['parametros'],
             'entrenamiento': entrenamiento, 'no_vistos': [dict(r) for r in no_vistos],
             **({'entrenadas_locales': [{k: r[k] for k in ('nombre', 'huella')} for r in entrenadas]}
                if entrenadas else {})}
    return {**datos, 'sello': _huella(datos)}


def sello_valido(separacion: Mapping[str, Any]) -> bool:
    datos = {k: v for k, v in separacion.items() if k != 'sello'}
    return bool(separacion.get('sello')) and separacion['sello'] == _huella(datos)


def fijar_separacion(carpeta: Path, separacion: Mapping[str, Any]) -> dict[str, Any]:
    """Escribe la separación sellada; si la carpeta ya tiene otra, no la cambia: la puerta no corre con ella."""
    ruta = Path(carpeta) / SEPARACION
    if ruta.is_file():
        previa = json.loads(ruta.read_text(encoding='utf-8'))
        if not sello_valido(previa):
            raise PuertaError(f'{ruta}: la separación guardada no conserva su sello; use una carpeta nueva.')
        if previa['sello'] != separacion['sello']:
            raise PuertaError(f'{ruta}: ya hay otra separación sellada en esta carpeta; los no vistos no se cambian '
                              'después de aplicar, use una carpeta nueva.')
        return previa
    Path(carpeta).mkdir(parents=True, exist_ok=True)
    write_json_atomic(ruta, separacion)
    return dict(separacion)


def _partes(ident: str) -> tuple[str, str] | None:
    """``ElmTerm:…\\<alimentador>.ElmNet\\<barra>.ElmTerm`` → (alimentador, barra); otra forma no se adivina."""
    _clase, _sep, ruta = str(ident).partition(':')
    trozos = [t for t in ruta.replace('/', '\\').split('\\') if t]
    redes = [t for t in trozos[:-1] if t.endswith('.ElmNet')]
    if not trozos or not redes or '.' not in trozos[-1]:
        return None
    return redes[-1].removesuffix('.ElmNet'), trozos[-1].rsplit('.', 1)[0]


def obra_de(accion: Accion, p: ParametrosObras) -> dict[str, Any] | None:
    """La obra como la guarda la web (``Obra.a_dict`` de la spec 011), o ``None`` si su ruta no dice dónde va."""
    partes = _partes(accion.elemento)
    if partes is None:
        return None
    alimentador, nombre = partes
    # 114:RF-98, RF-100: la obra de línea va por su camino (``ramas``) y el banco con el módulo de la tensión de su
    # alimentador (``q_mvar``); hasta el 2026-12-06 se guardaba un solo tramo y el banco de ``banco_mvar``.
    tramos = [t[1] for t in (_partes(r) for r in (accion.ramas or (accion.elemento,))) if t is not None]
    if accion.tipo == 'banco':
        q = accion.q_mvar if accion.q_mvar is not None else p.banco_mvar
        return {'clase': 'condensador', 'alimentador': alimentador, 'casos': [CASO_OBRAS], 'barra': nombre,
                'q_kvar': round(q * 1000, 3), 'escalones': 1}
    if accion.tipo == 'terna':
        return {'clase': 'terna', 'alimentador': alimentador, 'casos': [CASO_OBRAS], 'tramos': tramos}
    if accion.tipo == 'seccion':
        obra = {'clase': 'seccion', 'alimentador': alimentador, 'casos': [CASO_OBRAS], 'tramos': tramos}
        if accion.conductor:
            obra['tipo'] = {'nombre': accion.conductor[0], 'clase': 'TypLne', 'origen': 'otro',
                            'proyecto': BIBLIOTECA_TIPOS}
        return obra
    if accion.tipo == 'regulador':
        # Como ``escalera_optima._regulador_en``: consigna en el centro de la banda del perfil. La unidad no viaja en la
        # acción del agente, así que la obra no lleva ``tipo``.
        return {'clase': 'regulador', 'alimentador': alimentador, 'casos': [CASO_OBRAS], 'tramo': nombre,
                'consigna_pu': (p.tension_min_pu + p.tension_max_pu) / 2, 'rango_pct': 10.0, 'pasos': 16}
    return None


def decidir(separacion: Mapping[str, Any], medidas: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """«pasa» o «archivar», con la medida de cada red no vista y el sello de su separación (074:RF-6, RF-14)."""
    if not sello_valido(separacion):
        raise PuertaError('La separación no conserva su sello: la puerta no se aplica.')
    nombres = [r['nombre'] for r in separacion['no_vistos']]
    if [m['nombre'] for m in medidas] != nombres:
        raise PuertaError('Las redes medidas no son las de la separación sellada.')
    puerta = puerta_del_aprendizaje([m['aprendido'] for m in medidas], [m['referencia'] for m in medidas])
    decision = 'pasa' if puerta['sigue'] else 'archivar'
    return {'decision': decision, 'puerta': puerta, 'sello_separacion': separacion['sello'],
            'modelo': separacion['modelo'], 'medidas': [dict(m) for m in medidas],
            'integrado_en_flujo': False,
            'siguiente': ('confirmar en DIgSILENT, en un proyecto de prueba, por la ruta de las obras de la web'
                          if decision == 'pasa' else 'el piloto se archiva con esta medida, sin integrarlo en el flujo')}


def exigir_proyecto_de_prueba(espacio: str, proyecto: str) -> str:
    """El proyecto donde se confirma: uno de prueba, nunca uno ya trabajado; se comprueba antes de medir."""
    proyecto = str(proyecto or '').strip()
    if not proyecto.startswith(PREFIJO_PRUEBA):
        raise PuertaError(f'La confirmación va solo en un proyecto de prueba, cuyo nombre empieza por '
                          f'«{PREFIJO_PRUEBA}»: no en {proyecto!r}.')
    if not str(espacio or '').strip():
        raise PuertaError('Falta el espacio de trabajo de la web.')
    return proyecto


def orden_confirmacion(informe: Mapping[str, Any], *, espacio: str, proyecto: str) -> dict[str, Any]:
    """Los pasos de la web que confirman lo elegido en DIgSILENT: guardar las obras, simularlas y aplicarlas (074:RF-10)."""
    if informe.get('decision') != 'pasa':
        raise PuertaError('Solo se confirma en DIgSILENT lo que pasa la puerta; lo demás se archiva.')
    proyecto = exigir_proyecto_de_prueba(espacio, proyecto)
    obras, sin_sitio = [], []
    for m in informe['medidas']:
        for o in m.get('obras_aprendidas') or []:
            (obras if o.get('obra') else sin_sitio).append(o)
    if sin_sitio:
        raise PuertaError(f'{len(sin_sitio)} obras no dicen su alimentador ni su barra en DIgSILENT, empezando por '
                          f"{sin_sitio[0]['elemento']}: no se adivinan.")
    if not obras:
        raise PuertaError('Lo aprendido no elige ninguna obra: no hay nada que confirmar en DIgSILENT.')
    feeders = sorted({o['obra']['alimentador'] for o in obras})
    datos = {'esquema': ESQUEMA_ORDEN, 'sello_separacion': informe['sello_separacion'], 'modelo': informe['modelo'],
             'espacio': espacio, 'proyecto': proyecto, 'feeders': feeders, 'obras': [o['obra'] for o in obras],
             'pasos': ['POST /api/workspaces/{espacio}/obras, una por obra',
                       'POST /api/workspaces/{espacio}/pf/obras/simular con project, feeders e ids',
                       'POST /api/workspaces/{espacio}/pf/obras/aplicar con los mismos']}
    return {**datos, 'huella': _huella(datos)}


def orden_valida(orden: Mapping[str, Any], separacion: Mapping[str, Any]) -> None:
    """Antes de tocar DIgSILENT: la orden íntegra, de esta separación y para un proyecto de prueba."""
    datos = {k: v for k, v in orden.items() if k != 'huella'}
    if orden.get('esquema') != ESQUEMA_ORDEN or orden.get('huella') != _huella(datos):
        raise PuertaError('La orden de confirmación no conserva su huella: prepárela de nuevo con la puerta.')
    if not sello_valido(separacion) or orden['sello_separacion'] != separacion['sello']:
        raise PuertaError('La orden no es de la separación sellada de su carpeta.')
    if not str(orden.get('proyecto') or '').startswith(PREFIJO_PRUEBA):
        raise PuertaError(f'La confirmación va solo en un proyecto de prueba («{PREFIJO_PRUEBA}…»).')
