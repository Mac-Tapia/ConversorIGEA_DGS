"""Entrenar en Colab Pro desde la web, sin rutas: cada familia con su dataset resuelto por el sistema (spec 113).

El 2026-11-28 el usuario vio el panel que pedía escribir la familia y la carpeta de un dataset, y el cuaderno que pedía
elegir la GPU y escribir el paquete, y dijo: «debería ya estar listo y deberían ya servir esos botones para escoger y
ejecutar desde ahí». Aquí cada familia de :data:`~convertersmartgrid.aplicacion.entrenamiento_remoto.FAMILIAS` dice de
dónde sale su dataset con lo que el equipo ya tiene (RF-24 a RF-28): el intérprete, del almacén del asistente; MADRL,
de la red que el gemelo capturó del proyecto elegido; el pronóstico, de la cabecera cargada en el espacio; la
redacción, de su corpus sellado; y, desde que el usuario pidió el 2026-11-28 que «el entrenamiento tiene que ser uno
solo completo» (RF-58), el agente MASAC de la red del gemelo con los parámetros de su modo sombra (RF-63) y el oráculo
PINN del búfer del gemelo entero (RF-62). El botón de cada fila es la confirmación de un solo uso de RF-4 y lanza un trabajo
que prepara el dataset y su paquete (RF-29, RF-30). El empaquetado y la anonimización son los de siempre
(``preparar_paquete``, RF-5, RF-6, RF-18, RF-21 a RF-23): este módulo solo resuelve y encadena.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import shutil
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from ...dominio.util import cuenta, publicar_duradero
from .requisitos import UserError

#: Las filas del panel, en el orden en que el operador las lee, con su nombre para la web.
TITULOS = {
    'interprete_ordenes': 'Intérprete de órdenes',
    'interprete_ordenes_cruzada': 'Intérprete de órdenes con validación cruzada',
    'pronostico_demanda': 'Pronóstico de demanda',
    # Usuario, 2026-12-08: «MADRL es general»: es la familia de los dos agentes, no el nombre de uno. Desde el 03-12 las
    # obras las propone MAPPO-GAT y MASAC hace las transferencias entre 2 o 3 alimentadores (114 T23 a T26).
    'madrl_obras': 'MADRL · MAPPO-GAT de obras',
    'masac_obras': 'MADRL · MASAC de transferencias',
    'pinn_gemelo': 'Oráculo PINN del gemelo',
    'asistente_redaccion': 'Asistente de redacción',
    'asistente_conocimiento': 'Asistente que conoce normas y estudios',
}

#: 113:RF-31: qué sale y qué se queda, en corto; el detalle de cada anonimización va en el manifiesto del paquete.
SALE = {
    'interprete_ordenes': ('Entrenamiento y selección de las órdenes, con seudónimos y sin nombres de lugar',
                           'Calibración, pruebas selladas, órdenes humanas y la sal de los seudónimos'),
    'interprete_ordenes_cruzada': ('Lo mismo y las órdenes confirmadas, anonimizadas',
                                   'Calibración, pruebas selladas y la sal de los seudónimos'),
    'pronostico_demanda': ('Curvas de cabecera por alimentador',
                           'Libros de la distribuidora, sus nombres y los clientes'),
    'madrl_obras': ('Red del gemelo del proyecto, con seudónimos',
                    'Nombres de barras, SED y clientes'),
    'masac_obras': ('Red del gemelo del proyecto, con seudónimos, y los límites de su modo sombra',
                    'Nombres de barras, SED y clientes, y la sal de los seudónimos'),
    'pinn_gemelo': ('Episodios de entrenamiento, validación y calibración del gemelo, con seudónimos',
                    'La prueba, los proyectos y la sal de los seudónimos'),
    'asistente_redaccion': ('Entrenamiento y selección del corpus de redacción, ya anonimizados',
                            'Prueba, calibración, rutas y documentos de origen'),
    'asistente_conocimiento': ('Normas y estudios elaborados, con seudónimos, y su informe de calidad',
                               'Prueba, examen de la metodología, nombres reales y la sal de los seudónimos'),
}

#: Las del intérprete comparten preparación; la cruzada añade sus órdenes confirmadas (113:RF-21).
INTERPRETE = ('interprete_ordenes', 'interprete_ordenes_cruzada')
#: Las que entrenan con la red que el gemelo capturó de un proyecto: el operador elige cuál (113:RF-26, RF-63).
RED_DEL_GEMELO = ('madrl_obras', 'masac_obras')
#: Las que necesitan saber qué proyectos tienen red en el gemelo; la PINN, para decir si el búfer tiene alguna (RF-62).
CON_GEMELO = (*RED_DEL_GEMELO, 'pinn_gemelo')

# 113:RF-140 a RF-150 (usuario, 2026-12-08: «sí, crea las familias que falten en Colab»): el alumno generativo de órdenes
# (047 T7), el clasificador de informes (043 T13) y la PINN por fases (082 T12) solo entrenaban en este equipo; ahora
# tienen su fila, su paquete y su puerta local como las demás.
TITULOS.update({
    'asistente_ordenes_llm': 'Alumno generativo de órdenes',
    'clasificador_informes': 'Clasificador de informes',
    'pinn_fases': 'Oráculo PINN por fases',
    'multitarea_red': 'Modelo multitarea con metaaprendizaje',
    'masac_operacion': 'MADRL · MASAC de operación del conversor',
})
SALE.update({
    'asistente_ordenes_llm': ('Entrenamiento y selección del corpus de órdenes sellado, con seudónimos y sin rutas',
                              'Prueba, calibración, órdenes humanas reservadas y las fuentes de cada fila'),
    'clasificador_informes': ('Informes de entrenamiento con los nombres ocultos, y las plantillas',
                              'Los informes de prueba, los nombres reales y la sal de los seudónimos'),
    'pinn_fases': ('Episodios desequilibrados del gemelo con la tensión de cada fase, con seudónimos',
                   'La prueba, los proyectos y la sal de los seudónimos'),
    'multitarea_red': ('Alimentadores calibrados y confirmados en DIgSILENT: su red, cargas y tensiones, sin nombres',
                       'Los nombres de redes, SED y empresa, y la sal de las huellas'),
    'masac_operacion': ('Cuánto tardó y cómo terminó cada trabajo de la web, sin nombres',
                        'Los errores, los parámetros y los espacios de esos trabajos'),
})
#: Las familias de este bloque: su fila y su dataset se resuelven en ``_fila_nueva`` y ``_dataset_nuevo``.
FAMILIAS_NUEVAS = ('asistente_ordenes_llm', 'clasificador_informes', 'pinn_fases', 'multitarea_red', 'masac_operacion')


def _er():
    from ...aplicacion import entrenamiento_remoto as er
    return er


# ------------------------------------------------------------------ de dónde sale el dataset de cada familia

def _ordenes_del_almacen() -> dict[str, int]:
    """113:RF-25: las partes del corpus integral que sale a Colab, no solo las confirmadas.

    El 06-12 el panel decía «45 órdenes» con 899 del maestro, 91 de plata y 529 «ninguna» en el mismo almacén: el
    operador creyó que el paquete llevaba solo las confirmadas. Las reservadas para el examen no salen y no se cuentan.
    """
    from ...aplicacion.asistente import almacen, ordenes_maestro
    from ...aplicacion.asistente.maestro_real import leer_etiquetas, leer_ninguna
    partes = {'confirmadas': 0, 'maestro': 0, 'plata': 0, 'ninguna': 0}
    lectores = {'confirmadas': lambda r: almacen.leer('ejemplos'),
                'maestro': lambda r: ordenes_maestro.leer(r)[0],
                'plata': lambda r: leer_etiquetas(r)[0],
                'ninguna': lambda r: leer_ninguna(r)[0]}
    for parte, leer in lectores.items():
        try:
            partes[parte] = len(leer(almacen.raiz()))
        except (OSError, ValueError):        # una parte ilegible no tumba el panel: cuenta cero y las demás siguen
            partes[parte] = 0
    return partes


def texto_corpus(partes: dict[str, int]) -> str:
    """La fila del panel: el total y de dónde sale, sin rutas (113:RF-24)."""
    total = sum(partes.values())
    if not total:
        return ''
    nombres = {'confirmadas': ('confirmada', 'confirmadas'), 'maestro': ('del maestro', 'del maestro'),
               'plata': ('de plata', 'de plata'), 'ninguna': ('«ninguna»', '«ninguna»')}
    detalle = [f'{n} {nombres[k][0] if n == 1 else nombres[k][1]}' for k, n in partes.items() if n]
    return f"{cuenta(total, 'orden', 'órdenes')} del asistente ({', '.join(detalle)})"


def _proyectos_con_red() -> list[str]:
    """113:RF-26: los proyectos con red capturada en el búfer del gemelo (el mismo que usa la 074)."""
    from ...adaptadores.digital_twin.buffer import BuferEpisodios
    try:
        return BuferEpisodios().proyectos_con_red()
    except (OSError, ValueError) as exc:          # un búfer ilegible no tumba el panel: la fila dice qué falta
        import logging
        logging.getLogger(__name__).warning('búfer del gemelo ilegible: %s', exc)
        return []


def _hay_cabecera(ws: Any) -> bool:
    demanda = getattr(ws, 'demanda', None) or {}
    return all((demanda.get(t) or {}).get('path') and Path(demanda[t]['path']).exists()
               for t in ('cabecera', 'medidores'))


def corpus_redaccion() -> Path | None:
    """113:RF-24, RF-28: el corpus de redacción sellado más reciente: el último que se preparó o el del almacén.

    Se busca en ``<almacén del asistente>/redaccion`` (donde lo deja ``corpus_redaccion_pide.py --sellar``) y en el
    registro de lo preparado; vale el que declara ser de redacción. Sin ninguno, la fila dice qué falta.
    """
    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.corpus_redaccion import TIPO_CORPUS, tipo_corpus
    er = _er()
    from . import services
    candidatos = []
    anterior = er.leer_preparados(services.registro_colab()).get('asistente_redaccion') or {}
    if anterior.get('origen'):
        candidatos.append(Path(str(anterior['origen'])))
    raiz = almacen.ruta('redaccion')                                            # 065:RF-28: rag/redaccion
    if raiz.is_dir():
        candidatos += sorted((p for p in raiz.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
    return next((p for p in candidatos if p.is_dir() and tipo_corpus(p) == TIPO_CORPUS), None)


#: El nombre con que el conversor importa la red unida de un sistema: ``<sello>_CSG_<fuente>_SISTEMA_<zonal>``
#: (``nombre_de_importacion`` y la unión por sistema de ``services``).
_RED_DE_SISTEMA = re.compile(r'^(\d{8}-\d{6})_CSG_([A-Za-z]+)_(SISTEMA_.+)$')


def redes_de_sistema(proyectos: Sequence[str]) -> list[str]:
    """113:RF-130: lo que «Entrenar todo» sube a MADRL y MASAC: la importación más reciente de cada sistema eléctrico.

    Usuario, 2026-12-08: «un solo botón… con los dataset completo»; el 07-12: «los MADRL deben entrenar con 4 sistemas
    eléctricos». El búfer del gemelo tenía ~100 proyectos con red el 08-12: pruebas, alimentadores sueltos y la misma red
    reimportada desde TXT, Access y VNR-GIS; subirlos todos repetía sistemas y mezclaba fuentes en un paquete (una fuente
    por vez, RF-15). Se queda la red unida de cada sistema, la última de cada uno, de la fuente de la importación más
    reciente; la más reciente va primero (es la principal del paquete)."""
    ultimos: dict[tuple[str, str], tuple[str, str]] = {}
    for p in proyectos:
        m = _RED_DE_SISTEMA.match(p or '')
        if m is None:
            continue
        clave = (m.group(2).upper(), m.group(3).upper())
        if clave not in ultimos or m.group(1) > ultimos[clave][0]:
            ultimos[clave] = (m.group(1), p)
    if not ultimos:
        return []
    fuente = max(ultimos.items(), key=lambda kv: kv[1][0])[0][0]
    return [p for _s, p in sorted((v for k, v in ultimos.items() if k[0] == fuente), reverse=True)]


def _fila(ws: Any, familia: str, proyectos: list[str] | None) -> dict[str, Any]:
    """Una fila del panel: su dataset resuelto o lo que le falta (113:RF-24 a RF-28)."""
    fila: dict[str, Any] = {'familia': familia, 'titulo': TITULOS.get(familia, familia), 'listo': False,
                            'dataset': '', 'falta': None, 'proyectos': None}
    if familia in INTERPRETE:
        partes = _ordenes_del_almacen()
        fila['dataset'] = texto_corpus(partes)
        fila['falta'] = None if fila['dataset'] else 'Aún no hay órdenes del asistente.'
    elif familia == 'pronostico_demanda':
        hay = _hay_cabecera(ws)
        fila['dataset'] = 'Medición de cabecera del espacio' if hay else ''
        fila['falta'] = None if hay else 'Falta cargar la medición de cabecera y los medidores en este espacio.'
    elif familia in RED_DEL_GEMELO:
        fila['proyectos'] = list(proyectos or [])
        fila['sistemas'] = redes_de_sistema(fila['proyectos'])
        fila['dataset'] = (f"Red del gemelo del proyecto elegido{_texto_pide(fila['proyectos'])}{_texto_regulatorio()}"
                           if proyectos else '')
        fila['falta'] = None if proyectos else 'Ningún proyecto calibrado tiene aún su red en el gemelo.'
    elif familia == 'pinn_gemelo':
        fila['dataset'] = 'Episodios del gemelo de este equipo' if proyectos else ''
        fila['falta'] = None if proyectos else 'El gemelo aún no tiene episodios con su red: calibra un proyecto antes.'
    elif familia == 'asistente_conocimiento':
        # 072:RF-93: qué fuente falta, mirando solo si están sus ficheros; leer aquí los informes de todos los espacios
        # haría lento el panel. El trabajo vuelve a comprobarlo al construir, con lo que de verdad se lee.
        from ...adaptadores.estudios_elaborados import FUENTES_ESTUDIO, fuentes_de_antecedentes, fuentes_presentes
        from ...aplicacion.antecedentes import ruta_configuracion
        from ...aplicacion.asistente.corpus_conocimiento import estudios_de_la_biblioteca
        from ...aplicacion.biblioteca_normativa import cargar_biblioteca
        from ...dominio.runtime_paths import raiz_datos_web
        # 072:RF-102, RF-103: también los antecedentes de la 116 y el PIT aprobado de la biblioteca.
        presentes = (fuentes_presentes(raiz_datos_web())
                     | fuentes_de_antecedentes(ruta_configuracion())
                     | {r['fuente'] for r in estudios_de_la_biblioteca(cargar_biblioteca())})
        faltan = [f for f in FUENTES_ESTUDIO if f not in presentes]
        fila['dataset'] = '' if faltan else f'Biblioteca normativa y estudios elaborados en la web{_texto_regulatorio()}'
        fila['falta'] = (f"Faltan estudios elaborados de: {', '.join(faltan)}." if faltan else None)
    elif familia == 'asistente_redaccion':
        hay = corpus_redaccion() is not None
        fila['dataset'] = 'Corpus de redacción sellado' if hay else ''
        fila['falta'] = None if hay else 'Falta el corpus de redacción revisado y sellado.'
    elif familia in FAMILIAS_NUEVAS:               # 113:RF-140 a RF-150
        _fila_nueva(familia, fila)
    else:                                        # una familia nueva sin resolver todavía: se ve, pero no se prepara
        fila['falta'] = 'Esta familia aún no se prepara desde la web.'
    fila['listo'] = fila['falta'] is None
    return fila


def _cuaderno() -> dict[str, Any]:
    """113:RF-32: el cuaderno en la revisión de este equipo, si GitHub la tiene; si no, por qué no se abre."""
    er = _er()
    from . import services
    revision = services.git_web('rev-parse', 'HEAD').strip()
    if not revision:
        return {'url': None, 'motivo': 'No se lee la revisión del programa.'}
    if not services.git_web('branch', '-r', '--contains', revision).strip():
        return {'url': None, 'motivo': 'Esta revisión no está en GitHub: súbela para abrir el cuaderno.'}
    try:
        repositorio = er.repositorio_de(services.git_web('remote', 'get-url', 'origin'))
        return {'url': er.url_colab(revision, repositorio=repositorio), 'motivo': None}
    except ValueError as exc:
        return {'url': None, 'motivo': str(exc)}


#: 113:RF-173: el criterio de reentreno (``criterios_reentreno.CRITERIOS``) que decide cada familia del panel; la
#: validación cruzada entrena con las mismas órdenes que el intérprete y comparte su decisión.
CRITERIO_DE = {'interprete_ordenes_cruzada': 'interprete_ordenes'}
def _recomendar_filas(filas: list[dict[str, Any]], decisiones: Sequence[dict[str, Any]]) -> None:
    """113:RF-173, RF-175: si «Abrir en Colab» sube cada fila y, si no, por qué: sube la que el criterio de reentreno
    recomienda (dataset más amplio y necesidad, RF-95, RF-155); las demás no se suben.

    Usuario, 2026-12-09: el botón principal subía todas las familias listas aunque no tuvieran datos nuevos que
    enseñar, y «debo entrenar todo de una vez, nada por partes»: un clic sube todas las recomendadas juntas."""
    por_familia = {str(d.get('familia')): d for d in decisiones}
    for fila in filas:
        decision = por_familia.get(CRITERIO_DE.get(fila['familia'], fila['familia']))
        fila['recomendada'] = bool(decision and decision.get('recomendar'))
        fila['por_que'] = (f"{str(decision.get('motivo') or '').rstrip('.')}." if decision is not None
                           else 'Sin criterio de reentreno: no se sube con «Abrir en Colab».')

def estado(ws: Any) -> dict[str, Any]:
    """113:RF-24, RF-32: el panel del espacio: dónde se entrena, una fila por familia y el enlace del cuaderno."""
    er = _er()
    from . import services
    general = services.colab_estado()
    drive = er.carpeta_drive()
    proyectos = _proyectos_con_red() if set(CON_GEMELO) & set(er.FAMILIAS) else []
    orden = [f for f in TITULOS if f in er.FAMILIAS] + sorted(set(er.FAMILIAS) - set(TITULOS))
    filas = [_fila(ws, f, proyectos) for f in orden]
    _recomendar_filas(filas, general.get('recomendaciones') or [])           # 113:RF-173, RF-175
    return {**general, 'filas': filas,
            'cuaderno': _cuaderno() if drive is not None else {'url': None, 'motivo': 'Sin carpeta de Google Drive.'}}


def _exigir(ws: Any, familia: str, proyecto: str | None, otros: Sequence[str] = ()) -> dict[str, Any]:
    er = _er()
    if familia not in er.FAMILIAS:
        raise UserError(f'Familia desconocida: {familia}.')
    if er.carpeta_drive() is None:
        raise UserError('Sin carpeta de Google Drive para Colab: entrena en este equipo, o instala Drive para '
                        'escritorio.')
    fila = _fila(ws, familia, _proyectos_con_red() if familia in CON_GEMELO else None)
    if fila['falta']:
        raise UserError(fila['falta'])
    if familia in RED_DEL_GEMELO:
        proyecto = (proyecto or '').strip()
        if not proyecto:
            raise UserError('Elige el proyecto cuya red se entrena.')
        # 114:RF-123: también cada otro proyecto cuya red va en el mismo paquete.
        for p in [proyecto, *((o or '').strip() for o in otros)]:
            if p and p not in fila['proyectos']:
                raise UserError(f'El proyecto «{p}» no tiene red en el gemelo: calíbralo antes.')
    elif otros:
        raise UserError(f'{TITULOS.get(familia, familia)} no entrena con la red de varios proyectos.')
    return fila


def previa(ws: Any, familia: str, proyecto: str | None = None, otros: Sequence[str] = ()) -> dict[str, Any]:
    """113:RF-31: qué sale y qué no, desde qué revisión y si Colab la verá; no prepara ni sube nada."""
    er = _er()
    from . import services
    fila = _exigir(ws, familia, proyecto, otros)
    revision = services.git_web('rev-parse', 'HEAD').strip()
    sale, no_sale = SALE.get(familia, ('', ''))
    return {'familia': familia, 'titulo': fila['titulo'], 'sale': sale, 'no_sale': no_sale,
            'anonimizacion': er.detalle_anonimizacion(familia),
            'revision': revision,
            'en_github': bool(revision and services.git_web('branch', '-r', '--contains', revision).strip()),
            'cambios_sin_commit': len(er.cambios_sin_commit(services.git_web('status', '--porcelain')))}


# ------------------------------------------------------------------ el trabajo: resolver, empaquetar, decir qué salió

def _carpeta_nueva(ws: Any, familia: str, proyecto: str | None) -> Path:
    """Una carpeta por preparación: el intérprete exige una vacía, y la anterior queda para su puerta local."""
    sello = datetime.now().strftime('%Y%m%d_%H%M%S')
    parte = hashlib.sha256(proyecto.encode('utf-8')).hexdigest()[:12] if proyecto else ''
    carpeta = Path(ws.out_dir) / 'colab' / familia / '_'.join(x for x in (sello, parte) if x)
    carpeta.mkdir(parents=True, exist_ok=False)
    return carpeta


def _dataset_interprete(ws: Any, ctx: Any, familia: str, carpeta: Path) -> tuple[Path, dict[str, Any]]:
    """113:RF-25: el corpus de la vía integral desde el almacén, partido y sin nombres, por la orden de ``tools/``."""
    from ...adaptadores.powerfactory_env import project_root
    from ...aplicacion.asistente import almacen
    from . import services
    vocab = almacen.guardar_json('vocabulario', services.asistente_vocabulario(ws))
    informe, para_colab = carpeta / 'preparar.json', carpeta / 'para_colab'
    orden = [sys.executable, str(services.tools_dir() / 'asistente_entrenar.py'), '--vocabulario', str(vocab),
             '--output-json', str(informe), '--preparar-colab', str(para_colab)]
    if familia == 'interprete_ordenes_cruzada':
        orden.append('--validacion-cruzada')
    ctx.log('Colab: preparando el corpus del intérprete con las órdenes del asistente…')
    rc = ctx.run_process(orden, cwd=str(project_root()))
    try:
        hecho = json.loads(informe.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        hecho = {}
    if rc != 0 or not hecho.get('preparado'):
        raise UserError(f"No se preparó el corpus del intérprete (código {rc}): "
                        f"{hecho.get('error') or hecho.get('motivo') or 'sin informe'}.")
    # La puerta local examina con el corpus completo, que se queda aquí (113:RF-20): va al Registro, no a la fila.
    ctx.log(f"Colab: el corpus completo queda en {hecho.get('corpus_completo')} para la puerta local.")
    filas = hecho.get('filas') or {}
    detalle = {'filas': filas, 'confirmadas': (hecho.get('confirmadas') or {}).get('ordenes')}
    return para_colab, detalle


def _dataset_pronostico(ws: Any, ctx: Any, carpeta: Path) -> tuple[Path, dict[str, Any]]:
    """089:RF-124, 113:RF-27, RF-78: el dataset completo del pronóstico para Colab, con sus tres clases y el calendario.

    El 2026-11-29 la corrida de Colab solo compitió la cabecera en kW: el dataset llevaba solo la cabecera, sin clientes
    fijos (y sin ellos no hay escaladas) ni calendario. Ahora van los clientes y los suministros del espacio si los
    tiene, el calendario de feriados del perfil y, en el paquete, el código de cada cliente con un seudónimo estable.
    """
    from ...adaptadores.pronostico_demanda import Fuentes
    from ...aplicacion import entrenamiento_remoto as er
    from . import services
    # 089:RF-127: las mismas exógenas que la proyección anual del PIDE, de la misma carpeta del espacio.
    exo = services.exogenas_del_espacio(ws, ctx)
    fuentes = Fuentes(cabecera=services.demanda_ruta(ws, 'cabecera'),
                      equivalencia=services.demanda_ruta(ws, 'medidores'), alias=services.demanda_alias(),
                      clientes=services.clientes_para_pronosticar(ws),
                      patron_clientes=services.perfil_de(ws).patron_libro_clientes,
                      suministros=(services.demanda_ruta(ws, 'suministros') if services.hay_suministros(ws)
                                   else None),
                      exogenas=exo['carpeta'])
    datos = carpeta / 'dataset'
    sal = er.sal_colab()
    resumen = ctx.en_proceso(dataset_para_colab, fuentes, carpeta / 'armado', datos, sal, exo['anual'])
    if not (datos / 'dataset.json').is_file():
        raise UserError('No se armó el dataset del pronóstico: revisa el Registro.')
    # 089:RF-125, RF-126: viajan con el dataset y la orden las pide aparte; sin ninguna, la carpeta va vacía.
    if exo['carpeta'] is not None:
        shutil.copytree(exo['carpeta'], datos / 'exogenas', dirs_exist_ok=True)
    (datos / 'exogenas').mkdir(exist_ok=True)
    # perfil_del_dataset da una fila por clase y magnitud; el 2026-11-29 este aviso la leía como un diccionario y el
    # dataset ya armado acababa en «AttributeError».
    por_clase = {f"{x['clase']} {x['magnitud']}": x['series'] for x in (resumen or {}).get('por_clase') or []}
    ctx.log(f"Colab: dataset del pronóstico con {sum(por_clase.values())} series "
            f"({', '.join(f'{k} {v}' for k, v in sorted(por_clase.items()))}); "
            f"{resumen.get('renombrados', 0)} clientes con seudónimo; calendario {'sí' if exo['calendario'] else 'no'}; "
            f"temperatura {'sí' if exo['temperatura'] else 'no'}; PBI y población {'sí' if exo['anual'] else 'no'}.")
    return datos, {'series': (resumen or {}).get('objetivos'), 'por_clase': por_clase,
                   'clientes_con_seudonimo': resumen.get('renombrados', 0), 'calendario': exo['calendario'],
                   'temperatura': exo['temperatura'], 'anuales': exo['anual'] is not None}


def dataset_para_colab(fuentes: Any, armado: Path, datos: Path, sal: bytes, anual: Path | None, *, progreso=None,
                       log=None, cancelado=None) -> dict[str, Any]:
    """113:RF-78, 089:RF-127: el dataset con sus exógenas y el registro anual, y cada cliente con su seudónimo.

    Corre en el proceso aparte del trabajo (``ctx.en_proceso``): leer los libros de clientes pesa cientos de MB.
    """
    import hmac

    from ...adaptadores.proyeccion_anual import leer_exogenas_anuales
    from ...adaptadores.pronostico_demanda import leer_exogenas, regenerar_dataset, seudonimos_para_colab
    if log:
        log('Colab: leyendo la medición de cabecera y los clientes del espacio…')
    registro = leer_exogenas_anuales(anual) if anual else None
    resumen = regenerar_dataset(fuentes, armado, anuales=registro)
    exogenas = leer_exogenas(fuentes.exogenas) if fuentes.exogenas else None
    # 089:RF-133: también cada alimentador, con la misma sal; antes su código salía tal cual en el paquete.
    hecho = seudonimos_para_colab(
        armado, datos, cliente=lambda c: 'C' + hmac.new(sal, str(c).encode('utf-8'), 'sha256').hexdigest()[:12],
        alimentador=lambda a: 'A' + hmac.new(sal, str(a).encode('utf-8'), 'sha256').hexdigest()[:12],
        exogenas=exogenas, anuales=registro)
    shutil.rmtree(armado, ignore_errors=True)
    return {**resumen, 'renombrados': hecho['renombrados'], 'alimentadores_con_seudonimo': hecho['alimentadores'],
            'huella': hecho['huella']}


#: 114:RF-123: el índice de los sistemas de un paquete de MADRL con varias redes.
ESQUEMA_SISTEMAS = 'csg-madrl-sistemas-v1'
#: 114:RF-124: dónde van, en el paquete de MADRL, las demostraciones del coordinador de las carteras de PIDE.
DEMOSTRACIONES_COORDINADOR = Path('coordinador') / 'demostraciones.jsonl'


def _grafo_del_gemelo(proyecto: str) -> dict[str, Any]:
    """113:RF-26: la red que el gemelo capturó del «Sin proyecto» del proyecto, o lo que falta."""
    from ...adaptadores.digital_twin.buffer import BuferEpisodios, Consulta
    from ...adaptadores.digital_twin.evolutivo import red_del_gemelo
    grafo = red_del_gemelo(BuferEpisodios().con_la_red(Consulta(proyecto=proyecto, caso='sin_proyecto')))
    if grafo is None:
        raise UserError(f'No hay red capturada de «{proyecto}»: calíbralo antes y el gemelo la guarda.')
    return grafo


def _seudonimo(sal: bytes, prefijo: str, texto: str) -> str:
    """113:RF-23: un seudónimo estable con la sal del equipo (la misma de la red y del intérprete); la sal no sale."""
    return prefijo + hmac.new(sal, texto.encode('utf-8'), 'sha256').hexdigest()[:12]


def _red_en(ctx: Any, destino: Path, proyecto: str, grafo: dict[str, Any], *, con_parametros: bool, ws: Any,
            con_episodios: bool, nombre: str) -> dict[str, Any]:
    """Una red en ``destino``: ``grafo.json``, sus ``parametros.json`` del modo sombra y sus episodios de la escalera.

    ``nombre`` es lo que dice el registro: el proyecto en un paquete de una red, como siempre; su seudónimo en uno de
    varias, para que el registro del trabajo no liste juntos los proyectos que salen."""
    from ...dominio.util import write_json_atomic
    if con_parametros:
        from dataclasses import asdict

        from .agente_sombra import parametros_de_red
        # 114:RF-28, RF-29: el valle de su medición y los costos de la escalera, los alimentadores del vínculo.
        feeders = list(((getattr(ws, 'pf_project_bindings', None) or {}).get(proyecto) or {}).get('feeders') or [])
        write_json_atomic(destino / 'parametros.json',
                          asdict(parametros_de_red(grafo, None, ws=ws, feeders=feeders, log=ctx.log)))
    write_json_atomic(destino / 'grafo.json', grafo)
    ctx.log(f"Colab: red de {nombre} con {len(grafo.get('nodos') or {})} barras.")
    detalle: dict[str, Any] = {'barras': len(grafo.get('nodos') or {})}
    if con_episodios:
        # Revisión del 07-12: el aviso de «sin episodios» escribía el nombre real del otro proyecto en el registro;
        # el filtro sigue con el proyecto, el texto con lo que se muestra.
        detalle['episodios'] = _episodios_de_la_escalera(ctx, destino, proyecto, grafo, nombre=nombre)
    return detalle


def _huella_de_red(grafo: dict[str, Any], sal: bytes) -> str:
    """114:RF-123: la huella de la red tal como sale (con sus seudónimos), la misma ``huella_grafo`` con que la puerta
    sella las redes vistas y no vistas (074:RF-13, 114:RF-122): así se compara directamente que una red «no vista» no
    iba entre los sistemas del paquete. Revisión del 07-12: antes era una copia propia, cortada a 16 cifras."""
    from ...adaptadores.madrl_puerta import huella_grafo
    return huella_grafo(_er().grafo_sin_nombres(grafo, sal))


def _motivo_fuera(factible: dict[str, Any]) -> str:
    """114:RF-34, RF-164: por qué una red no entra en el paquete, sin el motivo con sus elementos (113:RF-23)."""
    return ('ya cumple la norma y no enseña ninguna obra' if factible.get('ya_cumple')
            else 'no llega a norma con sus acciones')


def _dataset_madrl(ctx: Any, carpeta: Path, proyecto: str, *, con_parametros: bool = False, ws: Any = None,
                   con_episodios: bool = False, otros: Sequence[str] = (),
                   con_coordinador: bool = False, familia: str = 'madrl_obras') -> tuple[Path, dict[str, Any]]:
    """113:RF-26: la red que el gemelo capturó del proyecto; el paquete la saca con seudónimos (113:RF-23).

    Para MASAC (``con_parametros``, RF-63) van además los límites y costos de su modo sombra en la web, los mismos que
    relee su puerta local: una política entrenada con otros no se compararía con la misma vara (114:RF-26).

    114:RF-123 (usuario, 2026-12-07: «los MADRL deben entrenar con 4 sistemas eléctricos»): con ``otros``, el paquete
    lleva además la red de cada otro proyecto en ``sistemas/<seudónimo>/``, con sus parámetros y sus episodios, y un
    ``sistemas.json`` con el seudónimo, la huella y las barras de cada uno; la del proyecto elegido sigue arriba, como
    hasta hoy, para que las órdenes de ``FAMILIAS`` no cambien. Una red de otro proyecto con la que ninguna acción llega
    a norma no sale (114:RF-34, como la principal) y se dice. Con un solo proyecto el paquete es el de siempre.

    114:RF-124: con ``con_coordinador``, las demostraciones del coordinador de las carteras de PIDE
    (:func:`_demostraciones_del_coordinador`).
    """
    datos = carpeta / 'red'
    otros = [p for p in dict.fromkeys((p or '').strip() for p in otros) if p and p != proyecto]
    apartada: dict[str, Any] | None = None
    for _intento in range(len(otros) + 1):
        grafo = _grafo_del_gemelo(proyecto)
        detalle = _red_en(ctx, datos, proyecto, grafo, con_parametros=con_parametros, ws=ws,
                          con_episodios=con_episodios, nombre=proyecto if not otros else 'el proyecto elegido')
        if not otros or apartada is not None:
            break
        factible = dict(_factibilidad()(datos, familia))
        if factible.get('factible'):
            break
        # 114:RF-158 (21-12, MASAC): la red elegida no llegaba a norma y el paquete entero caía con «ni la escalera ni
        # NSGA-II llegan a norma», aunque el otro sistema sí llegaba; MAPPO-GAT, con la misma lista, salió. La que no
        # llega se aparta como cualquier otro sistema (RF-34) y entrena como principal la primera de las demás.
        sal_p = _er().sal_colab()
        motivo = _motivo_fuera(factible)
        apartada = {'seudonimo': _seudonimo(sal_p, 'S', proyecto), 'motivo': motivo,
                    'violaciones_sin_accion': len(factible.get('sin_accion') or [])}
        ctx.log(f"Colab: la red del proyecto elegido ({apartada['seudonimo']}) {motivo}; "
                'entrena como principal la del siguiente sistema.')
        shutil.rmtree(datos, ignore_errors=True)
        proyecto, otros = otros[0], otros[1:]
    sal = _er().sal_colab() if otros or con_coordinador else b''
    reservado: dict[str, Any] | None = None
    if otros:
        from ...dominio.util import write_json_atomic
        comprobar = _factibilidad()
        sistemas = [{'seudonimo': _seudonimo(sal, 'S', proyecto), 'carpeta': '.', 'principal': True,
                     'huella': _huella_de_red(grafo, sal), **detalle}]
        fuera: list[dict[str, Any]] = [apartada] if apartada else []
        for otro in otros:
            seudo = _seudonimo(sal, 'S', otro)
            destino = datos / 'sistemas' / seudo
            red = _grafo_del_gemelo(otro)
            hecho = _red_en(ctx, destino, otro, red, con_parametros=con_parametros, ws=ws,
                            con_episodios=con_episodios, nombre=f'el sistema {seudo}')
            factible = dict(comprobar(destino, familia))
            if not factible.get('factible'):
                # 114:RF-34: lo mismo que la principal; entrenar con una red que nada deja en norma gasta GPU.
                shutil.rmtree(destino, ignore_errors=True)
                # Revisión del 07-12: el motivo de la factibilidad cita el agente («p. ej. ElmCoup:…\<proyecto>\…»),
                # metido en la frase, y el paquete solo cambia las cadenas que son enteras una ruta: copiado tal cual
                # sacaba a Colab el nombre del sistema que justamente no salía. Fuera y en el registro, solo la cuenta.
                sin_accion = len(factible.get('sin_accion') or [])
                fuera.append({'seudonimo': seudo, 'motivo': _motivo_fuera(factible),
                              'violaciones_sin_accion': sin_accion})
                ctx.log(f'Colab: el sistema {seudo} no sale: {_motivo_fuera(factible)} '
                        f"({cuenta(sin_accion, 'violación', 'violaciones')} sin ninguna que la corrija).")
                continue
            sistemas.append({'seudonimo': seudo, 'carpeta': f'sistemas/{seudo}', 'principal': False,
                             'huella': _huella_de_red(red, sal), 'proyecto': otro, **hecho})
        if len(sistemas) >= MINIMO_PARA_RESERVAR:
            # 113:RF-123 (114:RF-122): con los cuatro sistemas, el último de los otros se queda en el equipo como
            # sistema no visto: la puerta local mide en él la generalización, y no sale a Colab, como lo sellado. Qué
            # proyecto es queda solo aquí, fuera del paquete.
            reservado = sistemas.pop()
            from ...adaptadores.madrl_puerta import NO_VISTOS, sellar_no_visto
            # 074:RF-34: su red se queda en el equipo, fuera de ``red/`` (lo que sale), sellada con su huella antes de
            # entrenar: la puerta automática de MAPPO-GAT mide en ella sin que nadie la busque. Hasta el 2026-12-09 se
            # borraba aquí y la puerta solo la podía lanzar el operador a mano.
            no_visto = sellar_no_visto(datos / reservado['carpeta'], carpeta / NO_VISTOS / reservado['seudonimo'],
                                       proyecto=reservado['proyecto'])
            write_json_atomic(carpeta / 'reservado.json', {**{k: reservado[k] for k in ('proyecto', 'seudonimo', 'huella')},
                                                           'sello_local': no_visto})
            ctx.log(f"Colab: el sistema {reservado['seudonimo']} se queda en el equipo, sin ver, para la puerta local.")
        for s in sistemas:
            s.pop('proyecto', None)
        write_json_atomic(datos / 'sistemas.json', {
            'schema': ESQUEMA_SISTEMAS, 'sistemas': sistemas, 'fuera': fuera,
            **({'reservado': {k: reservado[k] for k in ('seudonimo', 'huella')}} if reservado else {})})
        ctx.log(f"Colab: {cuenta(len(sistemas), 'sistema', 'sistemas')} en el paquete"
                + (f"; {cuenta(len(fuera), 'sistema', 'sistemas')} fuera." if fuera else '.'))
        detalle['sistemas'] = [{k: s[k] for k in ('seudonimo', 'huella', 'barras')} for s in sistemas]
        detalle['sistemas_fuera'] = fuera
        if reservado:
            detalle['sistema_reservado'] = reservado['seudonimo']                       # 113:RF-123
    if con_coordinador:
        # 116:RF-27: lo registrado en el espacio entra antes en el almacén, sin un paso aparte del operador.
        from ...adaptadores.antecedentes import carteras_al_almacen
        from ...adaptadores.coordinacion_agentes import AlmacenEpisodios
        from .agente_sombra import raiz_agente
        lineas, avisos = (carteras_al_almacen(ws.root, AlmacenEpisodios(raiz_agente() / 'episodios'))
                          if getattr(ws, 'root', None) else ([], []))
        for linea in [*lineas, *(f'aviso: {a}' for a in avisos)]:
            ctx.log(f'Carteras de PIDE: {linea}')
        detalle['coordinador'] = _demostraciones_del_coordinador(ctx, datos, sal)
        # 113:RF-125 a RF-128; lo del PIDE del sistema reservado tampoco sale (RF-123).
        salen = [p for p in (proyecto, *otros) if not reservado or p != reservado['proyecto']]
        detalle['pide'] = _pide_para_los_agentes(ctx, datos, sal, salen)
    detalle['regulatorio'] = _regulatorio_en(ctx, datos / 'regulatorio')        # 113:RF-133
    detalle['base_obras'] = _base_obras_en(ctx, datos / 'base_obras')            # 118:RF-49
    return datos, detalle


def _base_obras_en(ctx: Any, destino: Path) -> dict[str, Any]:
    """118:RF-45, RF-49: la base de obras (``catalogo_obras.exportar_para_colab``) en ``destino``: el catálogo de
    parámetros, el prior de acciones y los ejemplos que el entorno puede aprender, con el resumen de lo que no entra.

    Usuario, 2026-12-15: «cada obra nueva se guarda en la base y alimenta el entrenamiento del MADRL». Sin base, o con
    una que no se lee, el paquete sale igual, sin ella, y se dice por qué."""
    import sqlite3
    from ...aplicacion import catalogo_obras
    try:
        rutas = catalogo_obras.exportar_para_colab(destino)
        resumen = json.loads(rutas['resumen.json'].read_text(encoding='utf-8'))
    except (catalogo_obras.CatalogoError, sqlite3.Error, OSError, ValueError) as exc:
        shutil.rmtree(destino, ignore_errors=True)
        ctx.log(f'Colab: la base de obras no sale ({exc}); la política se entrena sin ella.')
        return {'incluida': False, 'motivo': str(exc)}
    if not resumen.get('leidas'):
        # Una instalación nueva tiene la base vacía: cuatro ficheros sin ninguna obra solo engordan el paquete.
        shutil.rmtree(destino, ignore_errors=True)
        ctx.log('Colab: la base de obras aún no tiene obras; la política se entrena sin ella.')
        return {'incluida': False, 'motivo': 'la base de obras está vacía'}
    fuera = ', '.join(f'{n} por {m}' for m, n in (resumen.get('motivos') or {}).items() if n)
    ctx.log(f"Colab: la base de obras con {cuenta(int(resumen.get('entran') or 0), 'ejemplo', 'ejemplos')}"
            + (f'; no entran {fuera}.' if fuera else '.'))
    return {'incluida': True, **resumen}


def _regulatorio_en(ctx: Any, destino: Path) -> dict[str, Any]:
    """113:RF-133, RF-135: el dataset regulatorio vigente (116:RF-18), entrenamiento y validación, en ``destino``.

    Usuario, 2026-12-08: «¿dónde están los datasets que se hicieron de las descargas de Osinergmin de todas las
    empresas?»: estaban en el equipo y ningún paquete los llevaba. Sin dataset, o con uno que no está íntegro, el paquete
    sale igual, sin él, y se dice por qué; la política se entrena como antes.

    113:RF-163: sin dataset vigente, o con uno rechazado, y con los informes de la supervisión del PIT en el equipo, se
    construye aquí, antes de armar el paquete, con el mismo trabajo que lanza su botón."""
    from ...aplicacion import dataset_regulatorio as dr
    motivo = dataset_regulatorio_pendiente()
    if motivo and informes_de_supervision() is not None:
        ctx.log(f'Colab: {motivo}; se construye el dataset regulatorio antes del paquete.')
        try:
            construir_dataset_regulatorio(ctx)
        except UserError as exc:
            ctx.log(f'Colab: {exc}')
    carpeta = dr.vigente()
    if carpeta is None:
        # 113:RF-164: el aviso dice la acción de la web que lo construye, no una orden de la consola.
        ctx.log('Colab: no hay dataset regulatorio en este equipo; el paquete sale sin él. Constrúyalo con '
                f'«{BOTON_DATASET_REGULATORIO}» en «Entrenar en Colab Pro».')
        return {'incluido': False, 'motivo': 'no hay dataset regulatorio en este equipo'}
    try:
        m = dr.copiar_para_colab(carpeta, destino)
    except dr.DatasetRegulatorioError as exc:
        shutil.rmtree(destino, ignore_errors=True)
        ctx.log(f'Colab: el dataset regulatorio no sale ({exc}); el paquete sale sin él. Constrúyalo de nuevo con '
                f'«{BOTON_DATASET_REGULATORIO}» en «Entrenar en Colab Pro».')
        return {'incluido': False, 'motivo': str(exc)}
    r = m['resumen']
    ctx.log(f"Colab: dataset regulatorio con {cuenta(r['empresas']['entrenamiento'], 'empresa', 'empresas')} de "
            f"entrenamiento y {cuenta(r['empresas']['validacion'], 'empresa', 'empresas')} de validación; las de prueba "
            'se quedan en el equipo.')
    return {'incluido': True, 'origen': m['origen_sha256'][:12], **r}


#: 113:RF-163: el trabajo de la web que construye el dataset regulatorio, y el botón que lo lanza.
TIPO_DATASET_REGULATORIO = 'dataset_regulatorio'
BOTON_DATASET_REGULATORIO = 'Construir el dataset regulatorio'
#: 113:RF-163: la carpeta del corpus regulatorio con los PDF de la supervisión del PIT (``corpus_regulatorio``).
CLASE_SUPERVISION = 'pit_supervision'


def dataset_regulatorio_pendiente() -> str | None:
    """113:RF-163: ``None`` si el dataset regulatorio vigente puede ir a Colab; si no, por qué hay que construirlo."""
    from ...aplicacion import dataset_regulatorio as dr
    carpeta = dr.vigente()
    if carpeta is None:
        return 'no hay dataset regulatorio en este equipo'
    try:
        return dr.frenaje_admitido(dr.verificar(carpeta))
    except dr.DatasetRegulatorioError as exc:
        return str(exc)


def informes_de_supervision(environ: Any = None) -> Path | None:
    """113:RF-163: la carpeta ``pit_supervision`` del corpus regulatorio, en la carpeta de fuentes normativas o un nivel
    por debajo (donde la deja la descarga del corpus). ``None`` si no está o no tiene ningún PDF."""
    import os
    from ...aplicacion import dataset_regulatorio as dr
    env = os.environ if environ is None else environ
    texto = (env.get(dr.VARIABLE_FUENTES) or '').strip()
    if not texto or not Path(texto).is_dir():
        return None
    raiz = Path(texto)
    candidatas = [raiz / CLASE_SUPERVISION, *sorted(p / CLASE_SUPERVISION for p in raiz.iterdir() if p.is_dir())]
    return next((c for c in candidatas if c.is_dir() and any(c.rglob('*.pdf'))), None)


#: 116:RF-28: el fichero de siglas del corpus regulatorio (``corpus_regulatorio.py --siglas``).
SIGLAS_CORPUS = Path('_catalogo_regulador') / 'siglas.json'
VARIABLE_SIGLAS = 'CSG_SIGLAS_CORPUS'


def siglas_del_corpus(informes: Path, environ: Any = None) -> Path | None:
    """116:RF-28: las siglas del corpus: las de ``CSG_SIGLAS_CORPUS`` o las del corpus donde están los informes."""
    import os
    env = os.environ if environ is None else environ
    texto = (env.get(VARIABLE_SIGLAS) or '').strip()
    for c in ([Path(texto)] if texto else []) + [informes.parent / SIGLAS_CORPUS, informes / SIGLAS_CORPUS]:
        if c.is_file():
            return c
    return None


def construir_dataset_regulatorio(ctx: Any, environ: Any = None) -> dict[str, Any]:
    """113:RF-163: construye el dataset regulatorio con ``tools/dataset_regulatorio.py`` desde los informes de la
    supervisión del PIT, en una carpeta nueva junto a los anteriores (nunca pisa uno): el más reciente íntegro es el
    vigente. El informe local, con el texto original de lo que no se leyó, se queda fuera del dataset."""
    import os
    from ...adaptadores.powerfactory_env import project_root, tools_dir
    from ...aplicacion import dataset_regulatorio as dr
    env = os.environ if environ is None else environ
    informes = informes_de_supervision(env)
    if informes is None:
        raise UserError('No hay informes de la supervisión del PIT en la carpeta de fuentes normativas: descargue el '
                        'corpus regulatorio y vuelva a intentarlo.')
    destino = dr.destino_nuevo(env)                                                            # 116:RF-37
    informe = destino.parent / f'{destino.name}_informe.json'
    ctx.log(f'Dataset regulatorio: leyendo los informes de la supervisión del PIT ({informes.name}).')
    # 116:RF-43: la base viva y única en la carpeta del dataset; cada construcción es una versión a su lado.
    orden = [sys.executable, str(tools_dir() / 'dataset_regulatorio.py'), '--informes', str(informes),
             '--base', str(destino.parent), '--output-json', str(informe)]
    from ...dominio.runtime_paths import ruta_datos
    espacios = ruta_datos('espacios', environ=env)
    if espacios.is_dir():                                                                      # 116:RF-47
        orden += ['--espacios', str(espacios)]
    siglas = siglas_del_corpus(informes, env)
    if siglas is not None:                                                                     # 116:RF-28
        orden += ['--siglas', str(siglas)]
    else:
        ctx.log('Dataset regulatorio: sin las siglas del corpus, cada escritura de una empresa cuenta como otra.')
    # 116:RF-34: los expedientes del corpus ya leídos (``tools/expedientes_corpus.py``) entran con sus tablas por
    # entregable, sus documentos y sus estructuras; sin lecturas, el dataset sale como antes.
    from ...adaptadores.lector_corpus import hay_lecturas, trabajo_por_defecto
    trabajo = trabajo_por_defecto(env)
    if hay_lecturas(trabajo):
        orden += ['--expedientes', str(trabajo), '--corpus', str(informes.parent)]
    else:
        ctx.log('Dataset regulatorio: los expedientes del corpus aún no se han leído; entran al correr '
                'tools/expedientes_corpus.py.')
    codigo = ctx.run_process(orden, cwd=str(project_root()))
    if codigo != 0:
        raise UserError(f'El dataset regulatorio no se construyó (código {codigo}): el Registro dice por qué.')
    ctx.log(f'Dataset regulatorio actualizado en {destino.parent}: el paquete de Colab lleva su última versión.')
    return {'destino': str(destino.parent), 'codigo': codigo}


def _texto_pide(proyectos: Sequence[str]) -> str:
    """113:RF-127: lo que dice la fila de una familia de agentes de obras de lo que lleva del PIDE."""
    corrida = next((c for c in map(_ultima_corrida_pide, proyectos) if c is not None), None)
    return ', con el diagnóstico y las candidatas del PIDE' if corrida is not None \
        else ' (el diagnóstico del PIDE entra cuando se corra el PIDE en la web)'


def _texto_regulatorio() -> str:
    """113:RF-135: lo que dice la fila de una familia que lleva el dataset regulatorio."""
    from ...aplicacion import dataset_regulatorio as dr
    return ' y el dataset regulatorio' if dr.vigente() is not None else ' (sin el dataset regulatorio)'


def _demostraciones_del_coordinador(ctx: Any, datos: Path, sal: bytes) -> dict[str, int]:
    """114:RF-124: las obras de las carteras de PIDE (episodios de antecedentes de la 116:RF-15 en el almacén de los
    agentes) como demostraciones del coordinador, con seudónimos para la empresa, el alimentador, el proyecto y el
    libro de donde salió cada una (113:RF-23).

    Las elige ``madrl_pide.demostraciones_de_coordinador`` (aprobado con peso 1, anterior con 0,5; la referencia no
    enseña). El seudónimo del alimentador lleva su empresa: «101» de dos distribuidoras son alimentadores distintos y
    las fuentes no se mezclan. Sin carteras en el almacén el paquete sale igual, sin demostraciones, y se dice.
    """
    from ...adaptadores.coordinacion_agentes import AlmacenEpisodios
    from ...adaptadores.madrl_pide import demostraciones_de_coordinador
    from .agente_sombra import raiz_agente
    demos, contadas = demostraciones_de_coordinador(AlmacenEpisodios(raiz_agente() / 'episodios').episodios(tipo='obras'))
    filas = []
    for d in demos:
        empresa = str(d.get('empresa') or '')
        cita = dict(d.get('cita') or {})
        filas.append({**d,
                      'empresa': _seudonimo(sal, 'E', f'empresa:{empresa}'),
                      'alimentador': _seudonimo(sal, 'A', f'alimentador:{empresa}:{d["alimentador"]}'),
                      'proyecto': _seudonimo(sal, 'P', f"proyecto:{empresa}:{d.get('proyecto') or ''}"),
                      'cita': ({'libro': _seudonimo(sal, 'L', f"libro:{cita['libro']}")} if cita.get('libro') else {})
                      | ({'fila': cita['fila']} if 'fila' in cita else {})})
    if not filas:
        ctx.log('Colab: el almacén de los agentes no tiene carteras de PIDE (antecedentes); el coordinador sale sin '
                'demostraciones.')
        return contadas
    ruta = datos / DEMOSTRACIONES_COORDINADOR
    ruta.parent.mkdir(parents=True, exist_ok=True)
    publicar_duradero(ruta, ''.join(json.dumps(f, ensure_ascii=False, sort_keys=True) + '\n' for f in filas))
    fuera = [f"{v} {k.replace('_', ' ')}" for k, v in contadas.items() if k != 'demostraciones' and v]
    ctx.log(f"Colab: {cuenta(len(filas), 'demostración', 'demostraciones')} del coordinador de las carteras de PIDE"
            + (f"; no entran: {', '.join(fuera)}." if fuera else '.'))
    return contadas


#: 113:RF-123: desde cuántos sistemas en el paquete uno se reserva como no visto (los cuatro de la empresa de prueba:
#: entrenan tres y la puerta local mide en el cuarto). Con menos, todos entrenan: reservar dejaría una sola red.
MINIMO_PARA_RESERVAR = 4

#: 113:RF-125, RF-126: dónde van, en el paquete de MADRL, los ejemplos de diagnóstico y las candidatas del PIDE.
DIAGNOSTICOS_PIDE = Path('pide') / 'diagnosticos.jsonl'
CANDIDATAS_PIDE = Path('pide') / 'candidatas.json'


def _ultima_corrida_pide(proyecto: str) -> Path | None:
    """113:RF-125: la corrida del PIDE más reciente del proyecto que dejó algo para los agentes
    (``services.pide_ejecutar``, en ``pide/<proyecto>/<fecha>``)."""
    from ...dominio.util import nombre_seguro
    from .agente_sombra import raiz_agente
    raiz = raiz_agente() / 'pide' / nombre_seguro(proyecto)
    corridas = sorted((p for p in raiz.iterdir() if p.is_dir() and any(p.iterdir())), reverse=True) \
        if raiz.is_dir() else []
    return corridas[0] if corridas else None


def _leer_json(ruta: Path) -> dict[str, Any]:
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _ejemplos_de_la_corrida(corrida: Path, limites: Any, sal: bytes, fuera: dict[str, int]) -> list[dict[str, Any]]:
    """113:RF-125, RF-128: los ejemplos de diagnóstico de las lecturas de una corrida; lo que no entra, contado."""
    from ...adaptadores.madrl_pide import CASOS_DIAGNOSTICO, ejemplo_de_diagnostico
    filas: list[dict[str, Any]] = []
    lecturas = corrida / 'lecturas.jsonl'
    if not lecturas.is_file():
        return filas
    for linea in lecturas.read_text(encoding='utf-8').splitlines():
        if not linea.strip():
            continue
        try:
            fila = json.loads(linea)
            lectura = fila['lectura']
            flujo = lectura['flujo']
            rutas = [*flujo['tensiones']['valores'], *(v for g in flujo['cargabilidad']['valores'].values() for v in g)]
        except (ValueError, KeyError, TypeError, AttributeError):
            fuera['lecturas_ilegibles'] += 1
            continue
        if fila.get('caso') not in CASOS_DIAGNOSTICO:
            fuera['caso_desconocido'] += 1
            continue
        if not limites:
            fuera['sin_limites'] += 1
            continue
        # La etiqueta se calcula sobre la lectura con seudónimos (el elemento del diagnóstico es el final de la ruta:
        # con la ruta original sería el nombre de la barra) y cada elemento vuelve a su ruta; el paquete pone después a
        # todo el seudónimo de su red, una sola vez (113:RF-23), como al grafo.
        de_vuelta = {_er().grafo_sin_nombres(r, sal): r for r in rutas}
        ejemplo = ejemplo_de_diagnostico(fila['caso'], _er().grafo_sin_nombres(lectura, sal), limites)
        ejemplo['causas'] = {c: sorted(de_vuelta.get(e, e) for e in elementos)
                             for c, elementos in ejemplo['causas'].items()}
        filas.append({'anio': fila.get('anio'), 'lectura': lectura, **ejemplo})
    return filas


def _pide_para_los_agentes(ctx: Any, datos: Path, sal: bytes, proyectos: Sequence[str]) -> dict[str, Any]:
    """113:RF-125 a RF-128 (usuario, 2026-12-07: «los MADRL también deberán aprender a diagnosticar los casos sin
    proyecto, casos con carga, y en el caso con proyecto deberán proponer nuevas obras según la fórmula de los criterios
    de selección de alternativas del PIDE»): de la última corrida del PIDE de la web de cada proyecto cuya red lleva el
    paquete, los ejemplos de diagnóstico de los tres casos y las candidatas con su evaluación del art. 14.

    Cada lectura sale con el seudónimo de su red: el paquete le pone el de ``grafo_sin_nombres`` con la sal del grafo, y
    los elementos de su etiqueta son las mismas rutas, no el nombre de la barra. El alimentador de cada candidata, con
    el seudónimo de los del coordinador, y su código, con el del sistema (dos corridas numeran AL01 cada una). Lo que
    falta sale sin esa parte y se dice; lo que no entra se cuenta con su motivo."""
    from ...dominio.perfil_empresa import datos_perfil
    resumen: dict[str, Any] = {'diagnosticos': 0, 'candidatas': 0, 'falta': [],
                               'fuera': {'lecturas_ilegibles': 0, 'caso_desconocido': 0, 'sin_limites': 0}}
    empresa = str((datos_perfil() or {}).get('empresa') or '')
    filas: list[dict[str, Any]] = []
    salen: list[dict[str, Any]] = []
    pesos: dict[str, Any] = {}
    for proyecto in proyectos:
        corrida = _ultima_corrida_pide(proyecto)
        if corrida is None:
            continue
        candidatas = _leer_json(corrida / 'candidatas.json')
        filas += _ejemplos_de_la_corrida(corrida, candidatas.get('limites'), sal, resumen['fuera'])
        pesos = pesos or dict(candidatas.get('pesos') or {})
        sistema = _seudonimo(sal, 'S', proyecto)
        for c in candidatas.get('candidatas') or []:
            alimentador, _, causa = str(c.get('problema') or '').rpartition(':')
            seudo = _seudonimo(sal, 'A', f'alimentador:{empresa}:{alimentador}') if alimentador else ''
            salen.append({**c, 'codigo': f"{sistema}-{c.get('codigo')}", 'problema': f'{seudo}:{causa}'})
    if filas:
        ruta = datos / DIAGNOSTICOS_PIDE
        ruta.parent.mkdir(parents=True, exist_ok=True)
        publicar_duradero(ruta, ''.join(json.dumps(f, ensure_ascii=False, sort_keys=True) + '\n' for f in filas))
    else:
        resumen['falta'].append('ejemplos de diagnóstico')
    if salen:
        ruta = datos / CANDIDATAS_PIDE
        ruta.parent.mkdir(parents=True, exist_ok=True)
        publicar_duradero(ruta, json.dumps({'pesos': pesos, 'candidatas': salen}, ensure_ascii=False, sort_keys=True))
    else:
        resumen['falta'].append('candidatas del PIDE')
    resumen.update(diagnosticos=len(filas), candidatas=len(salen))
    fuera = [f"{v} {k.replace('_', ' ')}" for k, v in resumen['fuera'].items() if v]
    if resumen['falta']:
        ctx.log('Colab: sin ' + ' ni '.join(resumen['falta']) + ' del PIDE (corra el PIDE en la web para tenerlos); '
                'los agentes entrenan sin esa parte.')
    if filas or salen:
        ctx.log(f"Colab: {cuenta(len(filas), 'ejemplo', 'ejemplos')} de diagnóstico y "
                f"{cuenta(len(salen), 'candidata', 'candidatas')} del PIDE"
                + (f"; no entran: {', '.join(fuera)}." if fuera else '.'))
    return resumen

def _episodios_de_la_escalera(ctx: Any, datos: Path, proyecto: str, grafo: dict[str, Any], *,
                              nombre: str | None = None) -> dict[str, int]:
    """113:RF-89, 114:RF-56: los episodios de la escalera del proyecto, para que MAPPO-GAT los imite en Colab.

    Van en ``episodios/colab/obras.jsonl`` (la forma que lee ``AlmacenEpisodios``, sin el nombre de la distribuidora
    en la carpeta) y el paquete les pone los mismos seudónimos que a la red. Sin episodios, el paquete sale igual y la
    política aprende solo con PPO, y se dice. ``nombre`` es lo que dice el registro (el seudónimo en un paquete de
    varias redes, 114:RF-123); ``proyecto`` solo filtra los episodios.
    """
    from ...adaptadores.coordinacion_agentes import AlmacenEpisodios, episodios_obras_para_colab
    from .agente_sombra import raiz_agente
    episodios, cuenta = episodios_obras_para_colab(
        AlmacenEpisodios(raiz_agente() / 'episodios').episodios(tipo='obras'), grafo, proyecto=proyecto)
    if episodios:
        ruta = datos / 'episodios' / 'colab' / 'obras.jsonl'
        ruta.parent.mkdir(parents=True, exist_ok=True)
        publicar_duradero(ruta, ''.join(json.dumps(e, ensure_ascii=False) + '\n' for e in episodios))
        ctx.log(f"Colab: {cuenta['episodios']} episodios de la escalera con {cuenta['obras']} obras para imitar"
                + (f"; {cuenta['obras_fuera']} obras sin su elemento en la red no salen" if cuenta['obras_fuera']
                   else '')
                # 114:RF-148: las clases sin acción en el entorno se dicen aparte; no son elementos que falten.
                + (f"; {cuenta['obras_sin_accion']} obras de una clase sin acción en el entorno (transformador, "
                   'enlace, migración) no se imitan' if cuenta.get('obras_sin_accion') else '') + '.')
    else:
        ctx.log(f'Colab: {nombre or proyecto} no tiene episodios de la escalera con obra medida en DIgSILENT; la política '
                'aprenderá solo con PPO.')
    return cuenta


def _dataset_pinn(ctx: Any, carpeta: Path, arquitectura: str | None = None) -> tuple[Path, dict[str, Any]]:
    """113:RF-62: los episodios del gemelo por la orden de ``tools/``, sin GPU; la prueba y el reparto se quedan aquí.

    113:RF-149: con ``arquitectura`` (``csg3f``, la PINN por fases), los episodios que enseñan a esa arquitectura."""
    from ...adaptadores.powerfactory_env import project_root
    from . import services
    informe, para_colab = carpeta / 'preparar.json', carpeta / 'para_colab'
    orden = [sys.executable, str(services.tools_dir() / 'digital_twin_entrenar.py'), '--preparar-colab',
             str(para_colab), '--output-json', str(informe), *(['--arquitectura', arquitectura] if arquitectura else [])]
    ctx.log('Colab: preparando los episodios del gemelo para la PINN…')
    rc = ctx.run_process(orden, cwd=str(project_root()))
    try:
        hecho = json.loads(informe.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        hecho = {}
    if rc != 0 or not hecho.get('preparado'):
        raise UserError(f"No se prepararon los episodios del gemelo (código {rc}): "
                        f"{hecho.get('error') or hecho.get('motivo') or 'sin informe'}.")
    ctx.log(f"Colab: {hecho.get('prueba_en_el_equipo', 0)} episodios de prueba se quedan en el equipo para la puerta.")
    return para_colab, {'filas': hecho.get('filas') or {}}


def _dataset_redaccion(ctx: Any, carpeta: Path) -> tuple[Path, dict[str, Any]]:
    """113:RF-57: la exportación para Colab del último corpus sellado: entrenamiento y selección, sin rutas (RF-53).

    El sellado entero no sale: lleva la prueba y la calibración, que se quedan para la puerta local (RF-6).
    """
    from ...aplicacion.asistente.corpus_redaccion import exportar_para_colab
    corpus = corpus_redaccion()
    if corpus is None:
        raise UserError('Falta el corpus de redacción revisado y sellado.')
    try:
        m = exportar_para_colab(corpus, carpeta / 'para_colab')
    except ValueError as exc:
        raise UserError(f'No se preparó el corpus de redacción para Colab: {exc}') from exc
    ctx.log(f"Colab: corpus de redacción con {cuenta(m['por_particion']['entrenamiento'], 'ejemplo', 'ejemplos')} "
            'de entrenamiento; prueba y calibración se quedan en el equipo.')
    return carpeta / 'para_colab', {'por_particion': m['por_particion'], 'sellado': m['sellado']['dataset_hash'][:12]}


def _dataset_conocimiento(ctx: Any) -> tuple[Path, dict[str, Any]]:
    """072:RF-89 a RF-101: el corpus de normas y estudios por la orden de ``tools/``; sale su carpeta ``colab``.

    Se construye siempre en la misma carpeta del almacén del asistente: con los mismos datos no se reescribe nada y el
    paquete tiene la misma huella, así que no vuelve a salir. La prueba y el examen se quedan en ``local``.
    """
    from ...adaptadores.powerfactory_env import project_root
    from ...aplicacion.asistente import almacen
    from ...dominio.runtime_paths import raiz_datos_web
    from . import services
    destino = almacen.ruta('conocimiento')                                      # 065:RF-28: rag/conocimiento
    informe = destino.with_name('conocimiento_construir.json')
    orden = [sys.executable, str(services.tools_dir() / 'corpus_conocimiento.py'), 'construir', '--destino',
             str(destino), '--espacios', str(raiz_datos_web()), '--output-json', str(informe)]
    ctx.log('Colab: juntando la biblioteca normativa y los estudios elaborados de los espacios…')
    informe.unlink(missing_ok=True)
    rc = ctx.run_process(orden, cwd=str(project_root()))
    try:
        hecho = json.loads(informe.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        hecho = {}
    if rc != 0:
        faltan = hecho.get('faltan') or []
        raise UserError('El corpus de conocimiento no sale: '
                        + (f"faltan {', '.join(faltan)}." if faltan else f"{hecho.get('motivo') or hecho.get('error')}."))
    ctx.log(f"Colab: corpus de conocimiento con {hecho.get('por_particion')} ejemplos por partición; "
            f"por fuente {hecho.get('por_fuente')}.")
    regulatorio = hecho.get('regulatorio') or {'incluido': False, 'motivo': 'el corpus no dice si lo leyó'}
    if not regulatorio.get('incluido'):                                          # 113:RF-135
        ctx.log(f"Colab: el corpus de conocimiento sale sin el dataset regulatorio ({regulatorio.get('motivo')}).")
    return destino / 'colab', {**{k: hecho.get(k) for k in ('por_particion', 'por_fuente', 'normas_por_entregable')},
                               'regulatorio': regulatorio}


# ------------------------------------------------------------------ 113:RF-140 a RF-150: las familias que faltaban

def corpus_ordenes_v7() -> Path | None:
    """113:RF-145: el corpus v7 de órdenes sellado más reciente, en ``<almacén del asistente>/ordenes_llm``.

    ``llm_destilar.py sellar --destino`` lo deja ahí; vale el que es v7 y está sellado (su manifiesto trae la huella)."""
    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.corpus_contrato_llm import es_v7
    raiz = almacen.ruta('ordenes_llm')
    if not raiz.is_dir():
        return None
    for p in sorted((p for p in raiz.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            sellado = bool(json.loads((p / 'dataset_manifest.json').read_text(encoding='utf-8')).get('dataset_hash'))
        except (OSError, ValueError, AttributeError):
            continue
        if sellado and es_v7(p):
            return p
    return None

# 002:RF-3 (09-12): vive en el gemelo, que la web consulta sin importarse a sí misma en ciclo; se reexporta aquí
# para quien la llamaba por este módulo.
from ...adaptadores.digital_twin.pinn_fases import hay_episodios_por_fases  # noqa: E402,F401


def _fila_nueva(familia: str, fila: dict[str, Any]) -> None:
    """113:RF-140 a RF-150: el dataset de las familias nuevas o lo que les falta, sin rutas (113:RF-24)."""
    if familia == 'asistente_ordenes_llm':
        hay = corpus_ordenes_v7() is not None
        fila['dataset'] = 'Corpus v7 de órdenes sellado, del maestro Claude' if hay else ''
        fila['falta'] = None if hay else 'Falta el corpus v7 de órdenes sellado.'
    elif familia == 'clasificador_informes':
        from ...aplicacion.asistente.clasificador import origenes_de_informes
        try:
            partes = {k: sum(v.values()) for k, v in origenes_de_informes().items()}
        except (OSError, ValueError):
            partes = {'entrenamiento': 0, 'prueba': 0}
        hay = partes['entrenamiento'] > 0 and partes['prueba'] > 0
        fila['dataset'] = (f"{cuenta(partes['entrenamiento'], 'informe', 'informes')} de entrenamiento; "
                           f"{partes['prueba']} de prueba se quedan aquí") if hay else ''
        fila['falta'] = None if hay else 'Faltan informes del operador para entrenar y para la prueba.'
    elif familia == 'pinn_fases':
        hay = hay_episodios_por_fases()
        fila['dataset'] = 'Episodios desequilibrados del gemelo, con la tensión de cada fase' if hay else ''
        fila['falta'] = None if hay else ('El gemelo aún no tiene episodios desequilibrados con la tensión de cada '
                                          'fase: calibra con fases un proyecto antes.')

    elif familia == 'multitarea_red':
        from ...adaptadores.digital_twin.multitarea_datos import conjunto_vigente
        from ...aplicacion.entrenamiento_remoto import ejemplos_de
        conjunto = conjunto_vigente()
        fila['dataset'] = f'{ejemplos_de(conjunto)} calibraciones confirmadas en DIgSILENT' if conjunto else ''
        fila['falta'] = None if conjunto else 'Faltan calibraciones confirmadas en DIgSILENT reunidas para este modelo.'
    elif familia == 'masac_operacion':
        from . import services
        n = services.trabajos_del_agente()
        fila['dataset'] = f"{cuenta(n, 'trabajo terminado', 'trabajos terminados')} y el simulador del conversor" if n else ''
        fila['falta'] = None if n else 'Faltan trabajos terminados en la web.'


def _dataset_operacion(carpeta: Path) -> tuple[Path, dict[str, Any]]:
    """113:RF-187: lo que tardó y cómo terminó cada trabajo, sin nombres."""
    from ...adaptadores.operacion_politica import OperacionError, preparar
    from .jobs import registro_de_terminados
    try:
        r = preparar(registro_de_terminados(), carpeta)
    except OperacionError as exc:
        raise UserError(f'No se preparó el paquete: {exc}.') from exc
    return carpeta, {'trabajos': r['trabajos'], 'modulos_medidos': len(r['duraciones'])}


def _dataset_ordenes_llm(ctx: Any, carpeta: Path) -> tuple[Path, dict[str, Any]]:
    """113:RF-145: la exportación para Colab del corpus v7 sellado: entrenamiento y selección, sin rutas."""
    from ...aplicacion.asistente.corpus_contrato_llm import exportar_para_colab_v7
    corpus = corpus_ordenes_v7()
    if corpus is None:
        raise UserError('Falta el corpus v7 de órdenes sellado.')
    try:
        m = exportar_para_colab_v7(corpus, carpeta / 'para_colab')
    except (ValueError, OSError) as exc:
        raise UserError(f'No se preparó el corpus de órdenes para Colab: {exc}') from exc
    ctx.log(f"Colab: corpus de órdenes con {cuenta(m['por_particion']['entrenamiento'], 'ejemplo', 'ejemplos')} de "
            'entrenamiento; prueba, calibración y las órdenes humanas reservadas se quedan en el equipo.')
    return carpeta / 'para_colab', {'por_particion': m['por_particion'], 'sellado': m['sellado']['dataset_hash'][:12]}


def _dataset_informes(ctx: Any, carpeta: Path) -> tuple[Path, dict[str, Any]]:
    """113:RF-140: los informes de entrenamiento sin nombres y las plantillas, por la orden de ``tools/``."""
    from ...adaptadores.powerfactory_env import project_root
    from . import services
    informe, para_colab = carpeta / 'preparar.json', carpeta / 'para_colab'
    orden = [sys.executable, str(services.tools_dir() / 'asistente_entrenar.py'), '--solo', 'informes',
             '--arquitectura', 'vectores', '--preparar-colab', str(para_colab), '--output-json', str(informe)]
    ctx.log('Colab: preparando los informes del operador para el clasificador…')
    rc = ctx.run_process(orden, cwd=str(project_root()))
    try:
        hecho = json.loads(informe.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        hecho = {}
    if rc != 0 or not hecho.get('preparado'):
        raise UserError(f"No se prepararon los informes (código {rc}): {hecho.get('error') or 'sin informe'}.")
    ctx.log(f"Colab: {hecho.get('prueba_en_el_equipo', 0)} informes de prueba se quedan en el equipo para la puerta.")
    return para_colab, {'filas': hecho.get('filas') or {}}


def _dataset_nuevo(ws: Any, ctx: Any, familia: str, carpeta: Path) -> tuple[Path, dict[str, Any]]:
    """113:RF-140 a RF-150: el dataset de cada familia nueva."""
    if familia == 'asistente_ordenes_llm':
        return _dataset_ordenes_llm(ctx, carpeta)
    if familia == 'clasificador_informes':
        return _dataset_informes(ctx, carpeta)
    if familia == 'masac_operacion':
        return _dataset_operacion(carpeta)
    if familia == 'multitarea_red':                                               # 118:RF-102: ya sellado y sin nombres
        from ...adaptadores.digital_twin.multitarea_datos import conjunto_vigente
        if (conjunto := conjunto_vigente()) is None:
            raise UserError('Faltan las tareas del modelo multitarea.')
        return conjunto, {}
    return _dataset_pinn(ctx, carpeta, 'csg3f')                                   # pinn_fases


def _factibilidad():
    """114:RF-34: la comprobación de las familias de obras, del adaptador del entorno."""
    from ...adaptadores.masac_entorno import factibilidad_de_carpeta

    return factibilidad_de_carpeta


def _cuaderno_de(revision: str) -> bytes:
    """113:RF-132: el cuaderno tal como está en ``revision``, en bytes: ``git_web`` decodifica con la página de códigos
    de Windows y estropearía las tildes del cuaderno; vacío si git no lo da."""
    import subprocess
    from . import services
    try:
        r = subprocess.run(['git', '-C', str(services.raiz_del_programa()), 'show', f'{revision}:{_er().CUADERNO}'],
                           capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return b''
    return r.stdout if r.returncode == 0 else b''


def preparar(ws: Any, ctx: Any, familia: str, proyecto: str | None = None,
             otros: Sequence[str] = ()) -> dict[str, Any]:
    """113:RF-29, RF-30: el trabajo del botón: resuelve el dataset, lo empaqueta en Drive y dice qué salió.

    114:RF-123: ``otros`` son los demás proyectos cuya red va en el mismo paquete de MADRL o MASAC (uno por sistema)."""
    er = _er()
    from . import services
    fila = _exigir(ws, familia, proyecto, otros)
    proyecto = (proyecto or '').strip() or None
    otros = [o for o in dict.fromkeys((o or '').strip() for o in otros) if o and o != proyecto]
    drive = er.carpeta_drive()
    revision = services.git_web('rev-parse', 'HEAD').strip()
    if not revision:
        # Auditoría del 06-12: la web instalada (fuera del repositorio) no tiene revisión que Colab pueda clonar; antes
        # caía más abajo con «el remoto origin no es de GitHub: (vacío)».
        raise UserError('Colab clona el código de esta web desde GitHub, y esta web no se abrió desde el repositorio: '
                        'ábrala con el acceso del repositorio (run_gui.bat) para preparar paquetes.')
    avisos = []
    if not services.git_web('branch', '-r', '--contains', revision).strip():
        avisos.append('La revisión no está en GitHub: súbela antes de abrir Colab.')
    cambios = er.cambios_sin_commit(services.git_web('status', '--porcelain'))
    if cambios:
        avisos.append(f"{cuenta(len(cambios), 'cambio', 'cambios')} sin commit: Colab no los verá.")
    try:
        repositorio = er.repositorio_de(services.git_web('remote', 'get-url', 'origin'))
    except ValueError as exc:
        raise UserError(f'No se preparó el paquete: {exc}') from exc
    ctx.progress(0, 2, f"Preparando {fila['titulo']}")
    carpeta = _carpeta_nueva(ws, familia, '|'.join([proyecto, *otros]) if proyecto and otros else proyecto)
    try:
        if familia == 'asistente_redaccion':
            datos, detalle = _dataset_redaccion(ctx, carpeta)
        elif familia == 'asistente_conocimiento':
            datos, detalle = _dataset_conocimiento(ctx)
        elif familia in INTERPRETE:
            datos, detalle = _dataset_interprete(ws, ctx, familia, carpeta)
        elif familia == 'pronostico_demanda':
            datos, detalle = _dataset_pronostico(ws, ctx, carpeta)
        elif familia == 'pinn_gemelo':
            datos, detalle = _dataset_pinn(ctx, carpeta)
        elif familia in RED_DEL_GEMELO:
            datos, detalle = _dataset_madrl(ctx, carpeta, proyecto or '',
                                            con_parametros=True, ws=ws,     # 074:RF-15: también MADRL
                                            # 113:RF-89; auditoría del 2026-12-08: también MASAC, que los lleva a
                                            # su memoria (114:RF-56) y aprende del coordinador (114:RF-124).
                                            con_episodios=True, otros=otros, familia=familia,      # 114:RF-123
                                            con_coordinador=True)
        elif familia in FAMILIAS_NUEVAS:          # 118:RF-108: nadie llamaba a esta función y el botón fallaba
            datos, detalle = _dataset_nuevo(ws, ctx, familia, carpeta)
        else:
            raise UserError(f'Esta familia aún no se prepara desde la web: {familia}.')
    except BaseException:
        shutil.rmtree(carpeta, ignore_errors=True)   # una preparación a medias no se confunde con un dataset
        raise
    ctx.check_cancel()
    ctx.progress(1, 2, 'Subiendo el paquete a Drive')
    try:
        m = er.preparar_paquete(datos, familia=familia, revision=revision, destino=drive / 'paquetes',
                                # 113:RF-127, RF-128: lo que falta y lo que no entró, también en el manifiesto.
                                opcionales={k: detalle[k] for k in ('regulatorio', 'coordinador', 'pide')
                                            if k in detalle} or None,
                                repositorio=repositorio, factibilidad=_factibilidad(),
                                anterior=er.anterior_entrenado(services.registro_colab(), familia,     # 113:RF-186
                                                               er.carpetas_de_candidatos(drive)))
    except er.DatasetRepetido as exc:
        # 113:RF-184 (21-12): el mismo dataset ya entrenado no es un fallo; la web lo pintaba en rojo como «Falló» y el
        # operador lo leía como algo roto. El trabajo termina bien, dice que no hay datos nuevos y no sube nada.
        ctx.progress(2, 2, 'Sin datos nuevos: no se sube')
        ctx.log(f'Colab: {fila["titulo"]}: {exc}')
        return {'familia': familia, 'titulo': fila['titulo'], 'repetido': True, 'motivo': str(exc),
                'avisos': [*avisos, str(exc)], 'colab': er.url_colab(revision, repositorio=repositorio)}
    except (er.PaqueteProhibido, ValueError, OSError) as exc:
        raise UserError(f'No se preparó el paquete: {exc}') from exc
    er.registrar_preparado(services.registro_colab(), familia=familia, origen=datos, ejemplos=er.ejemplos_de(datos),
                           huella=m['huella'], revision=m['revision'],
                           disposicion=er.disposicion_de(m))                                    # 114:RF-137
    if familia == 'asistente_conocimiento':
        services.anotar_fuentes_conocimiento()      # 113:RF-150: el corte de sus fuentes, con el paquete ya en Drive
    nombre =f'{familia}_{m["revision"][:8]}_{m["huella"][:8]}'
    # 113:RF-132 (usuario, 2026-12-08: «el cuaderno del local debe estar actualizado»): la copia del cuaderno en Drive
    # era del 05-12 mientras el paquete era de hoy; abierta desde Drive, entrenaba con celdas viejas. Cada paquete deja
    # a su lado el cuaderno de su misma revisión.
    cuaderno = _cuaderno_de(m['revision'])
    if cuaderno:
        publicar_duradero(drive / Path(er.CUADERNO).name, cuaderno)
    else:
        avisos.append('No se actualizó el cuaderno de Drive: ábrelo con el enlace de Colab.')
    ctx.progress(2, 2, 'Paquete en Drive')
    ctx.log(f"Colab: paquete {nombre} en Drive, {cuenta(len(m['ficheros']), 'fichero', 'ficheros')}; "
            f"{m['anonimizacion']['detalle']}.")
    for aviso in avisos:
        ctx.log(f'Colab: {aviso}')
    return {'familia': familia, 'titulo': fila['titulo'], 'paquete': nombre, 'huella': m['huella'],
            'ficheros': len(m['ficheros']), 'anonimizacion': m['anonimizacion']['detalle'], 'detalle': detalle,
            'avisos': avisos, 'colab': er.url_colab(m['revision'], repositorio=repositorio)}
