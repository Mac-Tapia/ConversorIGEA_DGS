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
    'madrl_obras': 'Política de obras (MADRL)',
    'masac_obras': 'Agente MASAC de obras',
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
        fila['dataset'] = 'Red del gemelo del proyecto elegido' if proyectos else ''
        fila['falta'] = None if proyectos else 'Ningún proyecto calibrado tiene aún su red en el gemelo.'
    elif familia == 'pinn_gemelo':
        fila['dataset'] = 'Episodios del gemelo de este equipo' if proyectos else ''
        fila['falta'] = None if proyectos else 'El gemelo aún no tiene episodios con su red: calibra un proyecto antes.'
    elif familia == 'asistente_conocimiento':
        # 072:RF-93: qué fuente falta, mirando solo si están sus ficheros; leer aquí los informes de todos los espacios
        # haría lento el panel. El trabajo vuelve a comprobarlo al construir, con lo que de verdad se lee.
        import os

        from ...adaptadores.estudios_elaborados import FUENTES_ESTUDIO, fuentes_de_antecedentes, fuentes_presentes
        from ...aplicacion.asistente.corpus_conocimiento import estudios_de_la_biblioteca
        from ...aplicacion.biblioteca_normativa import cargar_biblioteca
        from ...dominio.runtime_paths import raiz_datos_web
        # 072:RF-102, RF-103: también los antecedentes de la 116 y el PIT aprobado de la biblioteca.
        presentes = (fuentes_presentes(raiz_datos_web())
                     | fuentes_de_antecedentes(os.environ.get('CSG_ANTECEDENTES', '').strip() or None)
                     | {r['fuente'] for r in estudios_de_la_biblioteca(cargar_biblioteca())})
        faltan = [f for f in FUENTES_ESTUDIO if f not in presentes]
        fila['dataset'] = '' if faltan else 'Biblioteca normativa y estudios elaborados en la web'
        fila['falta'] = (f"Faltan estudios elaborados de: {', '.join(faltan)}." if faltan else None)
    elif familia == 'asistente_redaccion':
        hay = corpus_redaccion() is not None
        fila['dataset'] = 'Corpus de redacción sellado' if hay else ''
        fila['falta'] = None if hay else 'Falta el corpus de redacción revisado y sellado.'
    else:                                          # una familia nueva sin resolver todavía: se ve, pero no se prepara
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


def estado(ws: Any) -> dict[str, Any]:
    """113:RF-24, RF-32: el panel del espacio: dónde se entrena, una fila por familia y el enlace del cuaderno."""
    er = _er()
    from . import services
    general = services.colab_estado()
    drive = er.carpeta_drive()
    proyectos = _proyectos_con_red() if set(CON_GEMELO) & set(er.FAMILIAS) else []
    orden = [f for f in TITULOS if f in er.FAMILIAS] + sorted(set(er.FAMILIAS) - set(TITULOS))
    return {**general, 'filas': [_fila(ws, f, proyectos) for f in orden],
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


def previa(ws: Any, familia: str, proyecto: str | None = None) -> dict[str, Any]:
    """113:RF-31: qué sale y qué no, desde qué revisión y si Colab la verá; no prepara ni sube nada."""
    er = _er()
    from . import services
    fila = _exigir(ws, familia, proyecto)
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
    grafo = red_del_gemelo(BuferEpisodios().consultar(Consulta(proyecto=proyecto, caso='sin_proyecto')))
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
    grafo = _grafo_del_gemelo(proyecto)
    otros = [p for p in dict.fromkeys((p or '').strip() for p in otros) if p and p != proyecto]
    detalle = _red_en(ctx, datos, proyecto, grafo, con_parametros=con_parametros, ws=ws, con_episodios=con_episodios,
                      nombre=proyecto if not otros else 'el proyecto elegido')
    sal = _er().sal_colab() if otros or con_coordinador else b''
    if otros:
        from ...dominio.util import write_json_atomic
        comprobar = _factibilidad()
        sistemas = [{'seudonimo': _seudonimo(sal, 'S', proyecto), 'carpeta': '.', 'principal': True,
                     'huella': _huella_de_red(grafo, sal), **detalle}]
        fuera: list[dict[str, Any]] = []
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
                fuera.append({'seudonimo': seudo, 'motivo': 'no llega a norma con sus acciones',
                              'violaciones_sin_accion': sin_accion})
                ctx.log(f'Colab: el sistema {seudo} no sale: no llega a norma con sus acciones '
                        f"({cuenta(sin_accion, 'violación', 'violaciones')} sin ninguna que la corrija).")
                continue
            sistemas.append({'seudonimo': seudo, 'carpeta': f'sistemas/{seudo}', 'principal': False,
                             'huella': _huella_de_red(red, sal), **hecho})
        write_json_atomic(datos / 'sistemas.json', {'schema': ESQUEMA_SISTEMAS, 'sistemas': sistemas,
                                                    'fuera': fuera})
        ctx.log(f"Colab: {cuenta(len(sistemas), 'sistema', 'sistemas')} en el paquete"
                + (f"; {cuenta(len(fuera), 'sistema', 'sistemas')} fuera por no llegar a norma." if fuera else '.'))
        detalle['sistemas'] = [{k: s[k] for k in ('seudonimo', 'huella', 'barras')} for s in sistemas]
        detalle['sistemas_fuera'] = fuera
    if con_coordinador:
        detalle['coordinador'] = _demostraciones_del_coordinador(ctx, datos, sal)
    return datos, detalle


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
                + (f"; {cuenta['obras_fuera']} obras sin su elemento en la red no salen." if cuenta['obras_fuera']
                   else '.'))
    else:
        ctx.log(f'Colab: {nombre or proyecto} no tiene episodios de la escalera con obra medida en DIgSILENT; la política '
                'aprenderá solo con PPO.')
    return cuenta


def _dataset_pinn(ctx: Any, carpeta: Path) -> tuple[Path, dict[str, Any]]:
    """113:RF-62: los episodios del gemelo por la orden de ``tools/``, sin GPU; la prueba y el reparto se quedan aquí."""
    from ...adaptadores.powerfactory_env import project_root
    from . import services
    informe, para_colab = carpeta / 'preparar.json', carpeta / 'para_colab'
    orden = [sys.executable, str(services.tools_dir() / 'digital_twin_entrenar.py'), '--preparar-colab',
             str(para_colab), '--output-json', str(informe)]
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
    return destino / 'colab', {k: hecho.get(k) for k in ('por_particion', 'por_fuente', 'normas_por_entregable')}


def _factibilidad():
    """114:RF-34: la comprobación de las familias de obras, del adaptador del entorno."""
    from ...adaptadores.masac_entorno import factibilidad_de_carpeta

    return factibilidad_de_carpeta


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
                                            con_episodios=familia == 'madrl_obras',        # 113:RF-89
                                            otros=otros, familia=familia,                  # 114:RF-123
                                            con_coordinador=familia == 'madrl_obras')      # 114:RF-124
        else:
            raise UserError(f'Esta familia aún no se prepara desde la web: {familia}.')
    except BaseException:
        shutil.rmtree(carpeta, ignore_errors=True)   # una preparación a medias no se confunde con un dataset
        raise
    ctx.check_cancel()
    ctx.progress(1, 2, 'Subiendo el paquete a Drive')
    try:
        m = er.preparar_paquete(datos, familia=familia, revision=revision, destino=drive / 'paquetes',
                                repositorio=repositorio, factibilidad=_factibilidad(),
                                anterior=er.leer_preparados(services.registro_colab()).get(familia))   # 113:RF-97
    except (er.PaqueteProhibido, ValueError, OSError) as exc:
        raise UserError(f'No se preparó el paquete: {exc}') from exc
    er.registrar_preparado(services.registro_colab(), familia=familia, origen=datos, ejemplos=er.ejemplos_de(datos),
                           huella=m['huella'], revision=m['revision'])
    nombre = f'{familia}_{m["revision"][:8]}_{m["huella"][:8]}'
    ctx.progress(2, 2, 'Paquete en Drive')
    ctx.log(f"Colab: paquete {nombre} en Drive, {cuenta(len(m['ficheros']), 'fichero', 'ficheros')}; "
            f"{m['anonimizacion']['detalle']}.")
    for aviso in avisos:
        ctx.log(f'Colab: {aviso}')
    return {'familia': familia, 'titulo': fila['titulo'], 'paquete': nombre, 'huella': m['huella'],
            'ficheros': len(m['ficheros']), 'anonimizacion': m['anonimizacion']['detalle'], 'detalle': detalle,
            'avisos': avisos, 'colab': er.url_colab(m['revision'], repositorio=repositorio)}
