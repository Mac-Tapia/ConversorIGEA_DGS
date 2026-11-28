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
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from ...dominio.util import cuenta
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

def _ordenes_del_almacen() -> int:
    from ...aplicacion.asistente import almacen
    try:
        return len(almacen.leer('ejemplos'))
    except (OSError, ValueError):
        return 0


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
    raiz = almacen.raiz() / 'redaccion'
    if raiz.is_dir():
        candidatos += sorted((p for p in raiz.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime, reverse=True)
    return next((p for p in candidatos if p.is_dir() and tipo_corpus(p) == TIPO_CORPUS), None)


def _fila(ws: Any, familia: str, proyectos: list[str] | None) -> dict[str, Any]:
    """Una fila del panel: su dataset resuelto o lo que le falta (113:RF-24 a RF-28)."""
    fila: dict[str, Any] = {'familia': familia, 'titulo': TITULOS.get(familia, familia), 'listo': False,
                            'dataset': '', 'falta': None, 'proyectos': None}
    if familia in INTERPRETE:
        n = _ordenes_del_almacen()
        fila['dataset'] = f"{cuenta(n, 'orden', 'órdenes')} del asistente" if n else ''
        fila['falta'] = None if n else 'Aún no hay órdenes del asistente.'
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


def _exigir(ws: Any, familia: str, proyecto: str | None) -> dict[str, Any]:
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
        if proyecto not in fila['proyectos']:
            raise UserError(f'El proyecto «{proyecto}» no tiene red en el gemelo: calíbralo antes.')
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


def dataset_de_cabecera(fuentes: Any, carpeta: Path, *, progreso=None, log=None, cancelado=None) -> dict[str, Any]:
    """113:RF-27: el dataset limpio del pronóstico con su huella, en un proceso aparte (lo llama ``ctx.en_proceso``)."""
    from ...adaptadores.pronostico_demanda import regenerar_dataset
    if log:
        log('Colab: leyendo la medición de cabecera del espacio…')
    return regenerar_dataset(fuentes, carpeta)


def _dataset_pronostico(ws: Any, ctx: Any, carpeta: Path) -> tuple[Path, dict[str, Any]]:
    """113:RF-27: solo la cabecera y los medidores del espacio: sin clientes, que el modelo de Colab no usa."""
    from ...adaptadores.pronostico_demanda import Fuentes
    from . import services
    fuentes = Fuentes(cabecera=services.demanda_ruta(ws, 'cabecera'),
                      equivalencia=services.demanda_ruta(ws, 'medidores'), alias=services.demanda_alias())
    datos = carpeta / 'dataset'
    resumen = ctx.en_proceso(dataset_de_cabecera, fuentes, datos)
    if not (datos / 'dataset.json').is_file():
        raise UserError('No se armó el dataset de la cabecera: revisa el Registro.')
    return datos, {'series': (resumen or {}).get('objetivos')}


def _dataset_madrl(ctx: Any, carpeta: Path, proyecto: str, *, con_parametros: bool = False
                   ) -> tuple[Path, dict[str, Any]]:
    """113:RF-26: la red que el gemelo capturó del proyecto; el paquete la saca con seudónimos (113:RF-23).

    Para MASAC (``con_parametros``, RF-63) van además los límites y costos de su modo sombra en la web, los mismos que
    relee su puerta local: una política entrenada con otros no se compararía con la misma vara (114:RF-26).
    """
    from ...adaptadores.digital_twin.buffer import BuferEpisodios, Consulta
    from ...adaptadores.digital_twin.evolutivo import red_del_gemelo
    from ...dominio.util import write_json_atomic
    grafo = red_del_gemelo(BuferEpisodios().consultar(Consulta(proyecto=proyecto, caso='sin_proyecto')))
    if grafo is None:
        raise UserError(f'No hay red capturada de «{proyecto}»: calíbralo antes y el gemelo la guarda.')
    datos = carpeta / 'red'
    if con_parametros:
        from dataclasses import asdict

        from .agente_sombra import parametros_de_red
        write_json_atomic(datos / 'parametros.json', asdict(parametros_de_red(grafo, None)))
    write_json_atomic(datos / 'grafo.json', grafo)
    ctx.log(f"Colab: red de {proyecto} con {len(grafo.get('nodos') or {})} barras.")
    return datos, {'barras': len(grafo.get('nodos') or {})}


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


def preparar(ws: Any, ctx: Any, familia: str, proyecto: str | None = None) -> dict[str, Any]:
    """113:RF-29, RF-30: el trabajo del botón: resuelve el dataset, lo empaqueta en Drive y dice qué salió."""
    er = _er()
    from . import services
    fila = _exigir(ws, familia, proyecto)
    proyecto = (proyecto or '').strip() or None
    drive = er.carpeta_drive()
    revision = services.git_web('rev-parse', 'HEAD').strip()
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
    carpeta = _carpeta_nueva(ws, familia, proyecto)
    try:
        if familia == 'asistente_redaccion':
            datos, detalle = _dataset_redaccion(ctx, carpeta)
        elif familia in INTERPRETE:
            datos, detalle = _dataset_interprete(ws, ctx, familia, carpeta)
        elif familia == 'pronostico_demanda':
            datos, detalle = _dataset_pronostico(ws, ctx, carpeta)
        elif familia == 'pinn_gemelo':
            datos, detalle = _dataset_pinn(ctx, carpeta)
        elif familia in RED_DEL_GEMELO:
            datos, detalle = _dataset_madrl(ctx, carpeta, proyecto or '',
                                            con_parametros=familia == 'masac_obras')
        else:
            raise UserError(f'Esta familia aún no se prepara desde la web: {familia}.')
    except BaseException:
        shutil.rmtree(carpeta, ignore_errors=True)   # una preparación a medias no se confunde con un dataset
        raise
    ctx.check_cancel()
    ctx.progress(1, 2, 'Subiendo el paquete a Drive')
    try:
        m = er.preparar_paquete(datos, familia=familia, revision=revision, destino=drive / 'paquetes',
                                repositorio=repositorio)
    except (er.PaqueteProhibido, ValueError, OSError) as exc:
        raise UserError(f'No se preparó el paquete: {exc}') from exc
    er.registrar_preparado(services.registro_colab(), familia=familia, origen=datos, ejemplos=er.ejemplos_de(datos),
                           huella=m['huella'])
    nombre = f'{familia}_{m["revision"][:8]}_{m["huella"][:8]}'
    ctx.progress(2, 2, 'Paquete en Drive')
    ctx.log(f"Colab: paquete {nombre} en Drive, {cuenta(len(m['ficheros']), 'fichero', 'ficheros')}; "
            f"{m['anonimizacion']['detalle']}.")
    for aviso in avisos:
        ctx.log(f'Colab: {aviso}')
    return {'familia': familia, 'titulo': fila['titulo'], 'paquete': nombre, 'huella': m['huella'],
            'ficheros': len(m['ficheros']), 'anonimizacion': m['anonimizacion']['detalle'], 'detalle': detalle,
            'avisos': avisos, 'colab': er.url_colab(m['revision'], repositorio=repositorio)}
