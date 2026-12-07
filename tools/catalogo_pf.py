"""Genera el catálogo de las clases de DIgSILENT que usa el conversor (115:RF-1).

El usuario, 2026-12-03: «los elementos y tipos según el manual de DIgSILENT deben tenerlo bien claro, implementado en el
conversor, para que haga las correcciones y actualizaciones en físico en DIgSILENT». Ese día la actualización de Pisco
por diferencias tenía sus listas de clases y de atributos escritas a mano en dos sitios (``actualizacion_red.py`` y
``actualizar_red_pf.py``), y no coincidían en orden ni en alcance.

Lee los extractos de la documentación de PowerFactory (fuera de git: ``dgs_atributos.json``, ``techref_elementos.json``
y ``manual_modelo_datos.json``, sacados de ``Dgs/DGS_Documentation.pdf``, ``Help/TechRef/`` y
``Help/UserManual_en.pdf``) y el esquema del DGS del conversor (``schemas/pf21_dgs_1_8_4.json``), y escribe
``src/convertersmartgrid/recursos/pf_catalogo.json``: por cada clase que escribe el DGS, su papel, cuántas barras une,
su tipo y sus atributos con unidad, significado, naturaleza (red, operación, identidad, geografía o gráfico) y
referencia. Las decisiones del conversor (qué se compara al actualizar, qué recorre un alimentador) están aquí, en
``DECISIONES``; lo demás sale del manual. Se vuelve a ejecutar cuando cambia el esquema o la versión de DIgSILENT (103).

    python tools/catalogo_pf.py --extractos <carpeta de los extractos> [--salida <json>]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ESQUEMA = ROOT / 'src' / 'convertersmartgrid' / 'schemas' / 'pf21_dgs_1_8_4.json'
SALIDA = ROOT / 'src' / 'convertersmartgrid' / 'recursos' / 'pf_catalogo.json'

#: Lo que decide el conversor de cada clase. ``rol``: red (une barras), demanda, fuente, compensacion, regulacion,
#: barra, maniobra, contenedor, tipo, grafico o general. ``barras``: cuántas barras une. ``recorre``: un alimentador
#: pasa por ella desde su cabecera (022:RF-104), en este orden. ``compara``: atributos de la red base que cuentan como
#: cambio al actualizar por diferencias (022:RF-100); ``compara_tipo``: también el nombre de su tipo. ``renombra``: la
#: clase cambia de nombre sin copiarse cuando la estructura del perfil renombra su SET (022:RF-121), en este orden (la
#: red, la subestación, su barra y la fuente de la barra).
DECISIONES: dict[str, dict[str, Any]] = {
    'ElmLne': {'rol': 'red', 'barras': 2, 'tipo': 'TypLne', 'recorre': 1, 'compara': ['dline', 'nlnum'],
               'compara_tipo': True},
    'ElmCoup': {'rol': 'maniobra', 'barras': 2, 'tipo': 'TypSwitch', 'recorre': 2, 'compara': ['on_off', 'nphase']},
    'ElmTr2': {'rol': 'red', 'barras': 2, 'tipo': 'TypTr2', 'recorre': 3, 'compara': ['ntnum'], 'compara_tipo': True},
    'ElmLod': {'rol': 'demanda', 'barras': 1, 'tipo': 'TypLod', 'recorre': 4, 'compara': ['plini', 'qlini', 'i_sym']},
    'ElmShnt': {'rol': 'compensacion', 'barras': 1, 'recorre': 5, 'compara': ['qcapn', 'ncapx']},
    'ElmVoltreg': {'rol': 'regulacion', 'barras': 2, 'tipo': 'TypVoltreg', 'recorre': 6, 'compara': []},
    'ElmXnet': {'rol': 'fuente', 'barras': 1, 'recorre': 7, 'compara': [], 'renombra': 4},
    'ElmTerm': {'rol': 'barra', 'barras': 0, 'tipo': 'TypBar', 'recorre': 8, 'renombra': 3},
    'ElmFeeder': {'rol': 'contenedor', 'barras': 0, 'compara': []},
    'ElmGenstat': {'rol': 'fuente', 'barras': 1},
    'ElmSym': {'rol': 'fuente', 'barras': 1, 'tipo': 'TypSym'},
    'ElmTr3': {'rol': 'red', 'barras': 3, 'tipo': 'TypTr3'},
    'ElmLodlv': {'rol': 'demanda', 'barras': 1, 'tipo': 'TypLodlv'},
    'ElmLodmv': {'rol': 'demanda', 'barras': 1},
    'ElmLodlvp': {'rol': 'demanda', 'barras': 0},
    'StaCubic': {'rol': 'conexion', 'barras': 1},
    'StaSwitch': {'rol': 'maniobra', 'barras': 0},
    'ElmNet': {'rol': 'contenedor', 'barras': 0, 'renombra': 1},
    'ElmSubstat': {'rol': 'contenedor', 'barras': 0, 'renombra': 2},
    'ElmTrfstat': {'rol': 'contenedor', 'barras': 0},
    'ElmZone': {'rol': 'contenedor', 'barras': 0},
    'ElmArea': {'rol': 'contenedor', 'barras': 0},
    # La documentación del DGS no la trae: el manual la describe como el grupo de una celda dentro de la SET.
    'ElmBay': {'rol': 'contenedor', 'barras': 0, 'referencia': 'UserManual §11.2.7.3 (Substation Bays)'},
    'IntFolder': {'rol': 'contenedor', 'barras': 0},
    'General': {'rol': 'general', 'barras': 0},
}

#: Cómo se nombra cada clase al operador (022:RF-105): singular, plural y si es femenino, en el orden en que se dicen.
#: El 2026-12-03 estaban escritos a mano en ``actualizacion_red.py``, en dos listas con otro orden y otros nombres (la
#: red externa era «fuentes» en una y «redes externas» en la otra).
NOMBRES_OPERADOR: dict[str, tuple[str, str, bool]] = {
    'ElmTr2': ('SED', 'SED', True), 'ElmLne': ('tramo', 'tramos', False),
    'ElmCoup': ('seccionador', 'seccionadores', False), 'ElmTerm': ('barra', 'barras', True),
    'ElmLod': ('carga', 'cargas', True), 'ElmShnt': ('banco', 'bancos', False),
    'ElmFeeder': ('alimentador', 'alimentadores', False), 'ElmXnet': ('red externa', 'redes externas', True),
}

#: Atributos de operación (UserManual §15: lo que cambia un caso o un escenario, no la red): la P y la Q de una carga y
#: su escala, el estado de un interruptor, el despacho de una fuente, los escalones en servicio de un banco.
OPERACION = frozenset({'plini', 'qlini', 'slini', 'coslini', 'pf_recap', 'mode_inp', 'scale0', 'i_scale',
                       'plinir', 'plinis', 'plinit', 'qlinir', 'qlinis', 'qlinit', 'on_off', 'outserv',
                       'pgini', 'qgini', 'sgini', 'cosgini', 'usetp', 'phiini', 'ncapa', 'Sset', 'nntap', 'av_mode'})
IDENTIDAD = frozenset({'FID', 'OP', 'loc_name', 'fold_id', 'obj_id', 'obj_bus', 'for_name', 'chr_name', 'cpZone',
                       'cpArea', 'cpSubstat', 'dat_src'})
GEOGRAFIA = frozenset({'GPSlat', 'GPSlon', 'GPScoords'})
GRAFICO = frozenset({'pDiagram', 'icolor', 'iorient', 'pDataObj', 'sSymNam', 'iRot', 'rCenterX', 'rCenterY',
                     'rSizeX', 'rSizeY', 'iLevel', 'iVis', 'iCollapsed', 'Ndatapoints', 'xy'})


def _naturaleza(atributo: str, rol: str) -> str:
    if rol == 'grafico' or atributo in GRAFICO:
        return 'grafico'
    if atributo in IDENTIDAD:
        return 'identidad'
    if atributo in GEOGRAFIA:
        return 'geografia'
    if atributo in OPERACION:
        return 'operacion'
    return 'red'


def _columnas(cabecera: str) -> list[str]:
    """``$$ElmLod;FID(a:40);…;GPScoords:MATRIX`` → ``['FID', …, 'GPScoords']``."""
    return [re.split(r'[(:]', c, maxsplit=1)[0] for c in cabecera.split(';')[1:] if c]


def _texto(x: Any) -> str:
    return x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)


def generar(extractos: Path, esquema: Path = ESQUEMA) -> dict[str, Any]:
    dgs = json.loads((extractos / 'dgs_atributos.json').read_text(encoding='utf-8'))
    tr = json.loads((extractos / 'techref_elementos.json').read_text(encoding='utf-8'))
    md = json.loads((extractos / 'manual_modelo_datos.json').read_text(encoding='utf-8'))
    # Lo que la documentación no describe, lo describe el propio DIgSILENT (``--leer-digsilent``).
    ruta_pf = extractos / DESCRIPCIONES_PF
    del_pf = json.loads(ruta_pf.read_text(encoding='utf-8')) if ruta_pf.is_file() else {}
    esq = json.loads(esquema.read_text(encoding='utf-8'))
    tablas = esq['tables']
    clases: dict[str, Any] = {}
    for clase, cabecera in sorted(tablas.items()):
        doc = dgs.get(clase) or {}
        tecnica = tr.get(clase) or {}
        dec = DECISIONES.get(clase) or {}
        rol = dec.get('rol') or ('tipo' if clase.startswith('Typ') else
                                 'grafico' if clase.startswith('IntGrf') else 'otro')
        params = {**(tecnica.get('parametros_elemento') or {}), **(tecnica.get('parametros_tipo') or {})}
        atributos = {}
        for a in _columnas(cabecera):
            d = (doc.get('atributos') or {}).get(a) or {}
            p = params.get(a) or {}
            f = (del_pf.get(clase) or {}).get(a) or {}
            significado = d.get('significado') or p.get('significado') or ''
            referencia = d.get('fuente') or (tecnica.get('referencia') if p else None)
            if not significado and f.get('descripcion'):
                significado, referencia = f['descripcion'], REFERENCIA_PF
            atributos[a] = {
                'unidad': d.get('unidad') or p.get('unidad') or f.get('unidad') or None,
                'significado': significado,
                'naturaleza': _naturaleza(a, rol),
                'referencia': referencia or doc.get('referencia') or dec.get('referencia'),
            }
        entrada: dict[str, Any] = {
            'descripcion': doc.get('descripcion') or '',
            'referencia': doc.get('referencia') or tecnica.get('referencia') or dec.get('referencia') or '',
            'rol': rol,
            'barras': dec.get('barras', 0),
            'tipo': dec.get('tipo') or (tecnica.get('tipo') if isinstance(tecnica.get('tipo'), str) else None),
            'atributos': atributos,
        }
        if 'recorre' in dec:
            entrada['recorre_alimentador'] = dec['recorre']
        if 'renombra' in dec:                                                   # 022:RF-121
            entrada['renombra'] = dec['renombra']
        if 'compara' in dec:
            entrada['compara'] = dec['compara']
            entrada['compara_tipo'] = bool(dec.get('compara_tipo'))
        if tecnica:
            entrada['modelo_flujo'] = _texto(tecnica.get('modelo_flujo') or '')
            entrada['resultados'] = tecnica.get('resultados_flujo') or {}
            entrada['referencia_techref'] = tecnica.get('referencia') or ''
        if doc.get('faltan_utiles'):
            entrada['faltan_utiles'] = doc['faltan_utiles']
        clases[clase] = entrada
    comunes = tr.get('resultados_comunes_elementos') or {}
    reglas = {k: {'regla': v.get('regla', ''), 'referencia': v.get('referencia', ''), 'api': v.get('api') or []}
              for k, v in md.items() if k.startswith('MD') and isinstance(v, dict)}
    return {
        'version': 'PowerFactory 2024',
        'fuentes': {'dgs': 'Dgs/DGS_Documentation.pdf', 'techref': 'Help/TechRef/',
                    'manual': 'Help/UserManual_en.pdf, Help/PythonReference_en.pdf'},
        'esquema': esq.get('profile'),
        'clases': clases,
        'resultados_comunes': {'referencia': comunes.get('referencia', ''),
                               'variables': comunes.get('resultados_flujo') or {}},
        'reglas_modelo': reglas,
        'nombres_operador': {c: list(v) for c, v in NOMBRES_OPERADOR.items() if c in clases},
    }


#: Descripción y unidad de cada atributo, tal como las da DIgSILENT (su ventana de ayuda las toma del mismo sitio).
DESCRIPCIONES_PF = 'descripciones_pf.json'
REFERENCIA_PF = 'PowerFactory 2024: Application.GetAttributeDescription y GetAttributeUnit (PythonReference)'


def leer_de_digsilent(app: Any, esquema: Path = ESQUEMA) -> dict[str, dict[str, dict[str, str]]]:
    """De cada clase y atributo del esquema, la descripción y la unidad que da DIgSILENT."""
    tablas = json.loads(esquema.read_text(encoding='utf-8'))['tables']
    out: dict[str, dict[str, dict[str, str]]] = {}
    for clase, cabecera in sorted(tablas.items()):
        for a in dict.fromkeys(_columnas(cabecera)):
            if a in ('FID', 'OP') or clase == 'General':
                continue
            try:
                desc, uni = app.GetAttributeDescription(clase, a), app.GetAttributeUnit(clase, a)
            except Exception:  # noqa: BLE001 — un atributo que esta versión no tiene se dice (103)
                desc, uni = '', ''
            out.setdefault(clase, {})[a] = {'descripcion': (desc or '').strip(), 'unidad': (uni or '').strip()}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--extractos', type=Path, required=True,
                    help='carpeta con dgs_atributos.json, techref_elementos.json y manual_modelo_datos.json')
    ap.add_argument('--salida', type=Path, default=SALIDA, help=f'JSON de salida (por defecto {SALIDA})')
    ap.add_argument('--leer-digsilent', action='store_true',
                    help=f'antes, pide a DIgSILENT la descripción y la unidad de cada atributo y las guarda en '
                         f'{DESCRIPCIONES_PF} junto a los extractos (espera su turno, 019)')
    a = ap.parse_args(argv)
    if a.leer_digsilent:
        from convertersmartgrid.adaptadores.pf_arnes import conectar

        descripciones = leer_de_digsilent(conectar('catalogo_pf'))
        (a.extractos / DESCRIPCIONES_PF).write_text(json.dumps(descripciones, ensure_ascii=False, indent=1) + '\n',
                                                    encoding='utf-8')
        print(f'{sum(len(v) for v in descripciones.values())} atributos descritos por DIgSILENT', flush=True)
    cat = generar(a.extractos)
    a.salida.write_text(json.dumps(cat, ensure_ascii=False, indent=1, sort_keys=False) + '\n', encoding='utf-8')
    print(f"{len(cat['clases'])} clases, {sum(len(c['atributos']) for c in cat['clases'].values())} atributos, "
          f"{len(cat['reglas_modelo'])} reglas → {a.salida}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
