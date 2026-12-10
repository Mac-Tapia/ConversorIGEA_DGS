"""Los estudios que el conversor ya elaboró en los espacios de la web, leídos como pares «datos → sección» (072:RF-91).

Orden del usuario del 2026-12-06: «el RAG va a entrenar con la biblioteca de normas, CAPEX, SICODI, con PIT ya
elaborado, con PIDE ya elaborado, con las obras ya propuestas […] con los módulos del PIT». Aquí no se calcula nada:
se leen los ficheros que dejaron los generadores de cada entregable y se devuelve, por sección, los datos con que se
escribió y el texto que el conversor escribió con ellos:

* PIT: ``expedientes_pit/<área>/<periodo>/memoria.json`` (criterios, entradas y resultados de cada sección, con la
  metodología que el expediente redactó, 107:RF-14) y el resumen ejecutivo; los módulos estándar de cada obra de sus
  alternativas (``alternativas.json``, el costeo de ``modulos_estandar``);
* PIDE: los módulos ``<n>_<clave>_<token>.docx`` con su ``.json`` (072:RF-21); cada título en negrita abre una sección;
* obras: ``salida/alternativas_escalera.json``, con la tabla y las notas que pone el informe (042:RF-58, 098:RF-37);
* CAPEX: el recibo de procedencia del libro (072:RF-28) de cada módulo del PIDE y de cada obra aplicada;
* SICODI: ``salida/vnr/resultado_vnr.json``, con la resolución y la huella de los costos (108:RF-20).

Donde el conversor no redacta prosa (CAPEX, SICODI, módulos del PIT, resumen ejecutivo del PIT) la sección es su ficha
legible, armada aquí con las mismas cifras, y así se declara (``forma: ficha``). Cada registro lleva los nombres de la
distribuidora que trae (empresa, proyecto, SET, alimentador, SED, cliente) para que el corpus que sale a Colab los
cambie por seudónimos; el índice local los conserva (072:RF-100). Un fichero que no se lee se cuenta y se sigue.
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ..dominio.util import MemoPorFichero

#: Las fuentes de estudios del corpus de conocimiento (072:RF-91); «normas» sale de la biblioteca, no de un espacio.
FUENTES_ESTUDIO = ('capex', 'sicodi', 'pit', 'pide', 'obras', 'modulos_pit')
#: Claves de los datos de un estudio cuyos valores son nombres de la distribuidora, y la clase de su seudónimo.
CLAVES_NOMBRE = {'empresa': 'empresa', 'proyecto': 'proyecto', 'pf_project': 'proyecto', 'area': 'area',
                 'alimentador': 'alimentador', 'alimentadores': 'alimentador', 'feeder': 'alimentador',
                 'feeders': 'alimentador', 'set': 'set', 'subestacion': 'set', 'sed': 'sed', 'seds': 'sed',
                 'cliente': 'cliente', 'clientes': 'cliente', 'titular': 'empresa', 'instalacion': 'set',
                 'barra': 'barra', 'sistema': 'sistema', 'zonal': 'sistema', 'sector': None, 'nombre': 'nombre'}
#: Lo que de un recibo de CAPEX no sale nunca, ni al índice: la ruta del libro en el equipo (072:RF-69).
_RUTA = ('ruta', 'path', 'docx', 'json', 'libro')


def _leer_json(ruta: Path) -> Any:
    try:
        return json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _sin_rutas(valor: Any) -> Any:
    """Los datos sin rutas de este equipo: un recibo de CAPEX lleva la del libro, con el nombre de la empresa."""
    if isinstance(valor, Mapping):
        return {str(k): _sin_rutas(v) for k, v in valor.items() if str(k) not in _RUTA}
    if isinstance(valor, list):
        return [_sin_rutas(v) for v in valor]
    return valor


def _nombres(valor: Any, out: dict[str, set[str]] | None = None, clase: str | None = None) -> dict[str, set[str]]:
    """Los nombres de la distribuidora que llevan los datos: los valores de :data:`CLAVES_NOMBRE`, recorridos enteros."""
    out = {} if out is None else out
    if isinstance(valor, Mapping):
        for k, v in valor.items():
            _nombres(v, out, CLAVES_NOMBRE.get(str(k).lower()))
    elif isinstance(valor, list):
        for v in valor:
            _nombres(v, out, clase)
    elif clase and isinstance(valor, str) and len(valor.strip()) >= 3 and re.search(r'[A-Za-z]', valor):
        out.setdefault(clase, set()).add(valor.strip())
    return out


def _juntar(*fuentes: Mapping[str, Iterable[str]]) -> dict[str, list[str]]:
    out: dict[str, set[str]] = {}
    for f in fuentes:
        for clase, nombres in f.items():
            out.setdefault(clase, set()).update(n for n in nombres if n)
    return {c: sorted(v) for c, v in sorted(out.items())}


def _cifra(x: Any, decimales: int = 2) -> str:
    """Una cifra con coma decimal y espacio de millares, como la escriben los informes del conversor."""
    try:
        v = float(x)
    except (TypeError, ValueError):
        return str(x)
    texto = f'{v:,.{decimales}f}'.replace(',', ' ').replace('.', ',')
    return texto


def _registro(fuente: str, espacio: str, documento: str, seccion: str, datos: Any, texto: str, forma: str,
              nombres: Mapping[str, Iterable[str]], tipo: str | None = None) -> dict[str, Any]:
    return {'fuente': fuente, 'tipo': tipo or fuente, 'espacio': espacio, 'documento': documento, 'seccion': seccion,
            'datos': _sin_rutas(datos), 'texto': texto.strip(), 'forma': forma, 'nombres': _juntar(nombres)}


# ------------------------------------------------------------------------------------------------- PIT y sus módulos
def _pit(raiz: Path, espacio: str, base: Mapping[str, Iterable[str]]) -> list[dict[str, Any]]:
    out = []
    for carpeta in sorted(p for p in (raiz / 'expedientes_pit').glob('*/*') if p.is_dir()):
        rel = carpeta.relative_to(raiz).as_posix()
        nombres = _juntar(base, {'area': {carpeta.parent.name}})
        memoria = _leer_json(carpeta / 'memoria.json')
        for seccion, contenido in sorted((memoria or {}).items()) if isinstance(memoria, dict) else ():
            if not isinstance(contenido, Mapping) or not str(contenido.get('metodologia') or '').strip():
                continue
            datos = {k: contenido.get(k) for k in ('criterios', 'entradas', 'resultados')}
            out.append(_registro('pit', espacio, f'{rel}/memoria.json', seccion, datos,
                                 str(contenido['metodologia']), 'informe', _juntar(nombres, _nombres(datos))))
        resumen = _leer_json(carpeta / 'resumen_ejecutivo.json')
        if isinstance(resumen, Mapping):
            out.append(_registro('pit', espacio, f'{rel}/resumen_ejecutivo.json', 'resumen ejecutivo', resumen,
                                 _ficha_resumen_pit(resumen), 'ficha', _juntar(nombres, _nombres(resumen))))
        alternativas = _leer_json(carpeta / 'alternativas.json')
        for alt in (alternativas or {}).get('alternativas') or () if isinstance(alternativas, Mapping) else ():
            for i, elemento in enumerate(_modulos_de(alt)):
                datos = {'alternativa': alt.get('nombre'), **elemento}
                out.append(_registro('modulos_pit', espacio, f'{rel}/alternativas.json',
                                     f"{alt.get('nombre')} · módulo {i + 1}", datos, _ficha_modulo(datos), 'ficha',
                                     _juntar(nombres, _nombres(datos))))
    return out


def _modulos_de(alternativa: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Los elementos valorados con su módulo estándar (``codigo``) de una alternativa del PIT, en su orden."""
    hallados: list[dict[str, Any]] = []

    def recorrer(v: Any) -> None:
        if isinstance(v, Mapping):
            if v.get('codigo') and ('costo' in v or 'cantidad' in v):
                hallados.append({k: v.get(k) for k in ('codigo', 'tipo_obra', 'tipo', 'nombre', 'cantidad', 'unidad',
                                                       'zona', 'costo', 'moneda', 'ambito', 'fuente', 'nivel',
                                                       'ubicacion') if v.get(k) not in (None, '')})
                return
            for x in v.values():
                recorrer(x)
        elif isinstance(v, list):
            for x in v:
                recorrer(x)

    recorrer(alternativa.get('inversion_detalle') or {})
    return hallados


def _ficha_modulo(d: Mapping[str, Any]) -> str:
    partes = [f"La alternativa {d.get('alternativa')} valora la obra"
              + (f" «{d['nombre']}»" if d.get('nombre') else '')
              + (f" de clase {d.get('tipo_obra') or d.get('tipo')}" if d.get('tipo_obra') or d.get('tipo') else '')
              + f" con el módulo estándar {d.get('codigo')}"]
    if d.get('cantidad') is not None:
        partes.append(f"cantidad {_cifra(d['cantidad'], 3)}" + (f" {d['unidad']}" if d.get('unidad') else ''))
    if d.get('zona'):
        partes.append(f"zona {d['zona']}")
    if d.get('costo') is not None:
        partes.append(f"inversión {_cifra(d['costo'])} {d.get('moneda') or ''}".rstrip())
    if d.get('fuente'):
        partes.append(f"costo de {d['fuente']}")
    return '; '.join(partes) + '.'


def _ficha_resumen_pit(r: Mapping[str, Any]) -> str:
    alt = r.get('alternativa') or {}
    dem = r.get('demanda') or {}
    prog = r.get('programa') or {}
    lineas = [f"Resumen ejecutivo del PIT del área {r.get('area')}."]
    anios = [f"{a.get('anio')}: {_cifra(a.get('demanda_mw'))} MW" for a in dem.get('por_anio') or ()]
    if anios:
        lineas.append('Demanda proyectada por año (' + str(dem.get('motor') or 'sin motor') + '): ' + '; '.join(anios) + '.')
    if alt:
        inversion = ', '.join(f'{_cifra(v)} {m}' for m, v in sorted((alt.get('inversion') or {}).items()))
        vp = ', '.join(f'{_cifra(v)} {m}' for m, v in sorted((alt.get('valor_presente') or {}).items()))
        lineas.append(f"Alternativa elegida: {alt.get('nombre')}, {alt.get('posicion')} de {alt.get('de')} por valor "
                      f"presente; inversión {inversion or 'sin valorar'}; valor presente {vp or 'sin calcular'}.")
    filas = prog.get('filas') or ()
    if filas:
        lineas.append('Programa de inversiones: ' + '; '.join(
            f"{f.get('anio')} {f.get('accion')} {f.get('elemento')} ({f.get('titular')})" for f in filas) + '.')
    for aviso in r.get('avisos') or ():
        lineas.append(f'Aviso: {aviso}.')
    return '\n'.join(lineas)


# ------------------------------------------------------------------------------------------------------- PIDE y CAPEX
def _parrafos_docx(ruta: Path) -> list[tuple[bool, str]]:
    """(es título, texto) de cada párrafo y fila de tabla del cuerpo, en orden: un título es un párrafo todo en negrita,
    como lo escribe ``informe_docx.Escritor.titulo`` (los informes del conversor no usan el estilo «Heading»)."""
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    documento = docx.Document(str(ruta))
    out: list[tuple[bool, str]] = []
    for hijo in documento.element.body.iterchildren():
        etiqueta = hijo.tag.rsplit('}', 1)[-1]
        if etiqueta == 'p':
            p = Paragraph(hijo, documento)
            texto = p.text.strip()
            estilo = (p.style.name if p.style is not None else '').lower()
            # El índice y la tabla de figuras repiten los títulos con su página: ruido, no texto (informes del PIDE de
            # una distribuidora, 2026-12-06: 157 párrafos «table of figures» en un solo informe).
            if not texto or estilo.startswith(('toc', 'table of figures', 'tabla de ilustraciones')):
                continue
            runs = [r for r in p.runs if r.text.strip()]
            # Un título es el párrafo todo en negrita del conversor, o el de estilo «Heading»/«Título» de un informe
            # escrito en Word por un consultor.
            titulo = estilo.startswith(('heading', 'título', 'titulo')) or (bool(runs) and all(r.bold for r in runs))
            out.append((titulo and len(texto) <= 200, texto))
        elif etiqueta == 'tbl':
            for fila in Table(hijo, documento).rows:
                celdas = [c.text.strip() for c in fila.cells]
                if any(celdas):
                    out.append((False, ' | '.join(celdas)))
    return out


def secciones_docx(ruta: Path) -> list[tuple[str, str]]:
    """(título, texto) de cada sección de un informe Word del conversor; lo de antes del primer título es «portada»."""
    secciones: list[tuple[str, list[str]]] = [('portada', [])]
    for es_titulo, texto in _parrafos_docx(ruta):
        if es_titulo:
            secciones.append((texto, []))
        else:
            secciones[-1][1].append(texto)
    return [(t, '\n'.join(c)) for t, c in secciones if c]


def _pide(raiz: Path, espacio: str, base: Mapping[str, Iterable[str]], carpetas: list[Path]) -> list[dict[str, Any]]:
    out = []
    for salida in carpetas:
        for meta_ruta in sorted(salida.glob('*.json')):
            meta = _leer_json(meta_ruta)
            docx_ruta = meta_ruta.with_suffix('.docx')
            if not (isinstance(meta, Mapping) and meta.get('modulo') and meta.get('entregable')) or not docx_ruta.is_file():
                continue
            rel = docx_ruta.relative_to(raiz).as_posix()
            datos = {k: meta.get(k) for k in ('modulo', 'entregable', 'estudio', 'huecos', 'por_llenar')}
            nombres = _juntar(base, _nombres(meta))
            try:
                secciones = secciones_docx(docx_ruta)
            except Exception:  # noqa: BLE001 - un Word ilegible no tumba los demás: se queda sin secciones
                secciones = []
            for titulo, texto in secciones:
                out.append(_registro('pide', espacio, rel, titulo, {**datos, 'seccion': titulo}, texto, 'informe',
                                     nombres))
            if isinstance(meta.get('procedencia_capex'), Mapping):
                out.append(_capex(espacio, f'{rel} · CAPEX', meta['procedencia_capex'], nombres,
                                  {'modulo': meta.get('modulo')}))
    return out


def _capex(espacio: str, documento: str, recibo: Mapping[str, Any], nombres: Mapping[str, Iterable[str]],
           contexto: Mapping[str, Any]) -> dict[str, Any]:
    datos = {**dict(contexto), 'procedencia_capex': _sin_rutas(recibo)}
    fuente = (recibo.get('fuente') or {}) if isinstance(recibo.get('fuente'), Mapping) else {}
    partes = ['Los costos de inversión salen del libro CAPEX leído por el lector único del conversor'
              + (f" ({recibo['lector']})" if recibo.get('lector') else '')]
    if recibo.get('hoja'):
        partes.append(f"hoja {recibo['hoja']}")
    if fuente.get('sha256'):
        partes.append(f"huella sha256 {fuente['sha256']}" + (f", {fuente['bytes']} bytes" if fuente.get('bytes') else ''))
    if recibo.get('lectura_utc'):
        partes.append(f"leído el {recibo['lectura_utc']}")
    if recibo.get('unidades'):
        partes.append('unidades ' + json.dumps(recibo['unidades'], ensure_ascii=False, sort_keys=True))
    if recibo.get('unidades_no_declaradas'):
        partes.append('unidades no declaradas: ' + ', '.join(map(str, recibo['unidades_no_declaradas'])))
    for k, v in sorted(contexto.items()):
        partes.append(f'{k} {v}')
    return _registro('capex', espacio, documento, 'procedencia del CAPEX', datos, '; '.join(partes) + '.', 'ficha',
                     _juntar(nombres, _nombres(contexto)))


def _capex_de_obras(espacio: str, ws: Mapping[str, Any], base: Mapping[str, Iterable[str]]) -> list[dict[str, Any]]:
    out = []
    for i, obra in enumerate(ws.get('obras_aplicadas') or ()):
        eleccion = (obra or {}).get('eleccion') or {} if isinstance(obra, Mapping) else {}
        recibo = eleccion.get('procedencia_capex') if isinstance(eleccion, Mapping) else None
        if isinstance(recibo, Mapping):
            contexto = {k: obra.get(k) for k in ('tipo', 'alimentador', 'proyecto', 'costo', 'moneda') if obra.get(k)}
            out.append(_capex(espacio, f'workspace.json · obras_aplicadas[{i}]', recibo, base, contexto))
    return out


# --------------------------------------------------------------------------------------------------- obras y SICODI
def _obras(raiz: Path, espacio: str, base: Mapping[str, Iterable[str]], carpetas: list[Path]) -> list[dict[str, Any]]:
    from .informes import filas_alternativas_escalera, notas_alternativas_escalera
    out = []
    for salida in carpetas:
        ruta = salida / 'alternativas_escalera.json'
        datos = _leer_json(ruta)
        if not isinstance(datos, Mapping):
            continue
        rel = ruta.relative_to(raiz).as_posix()
        for proyecto, por_alim in sorted(datos.items()):
            for alim, lista in sorted((por_alim or {}).items()) if isinstance(por_alim, Mapping) else ():
                if not isinstance(lista, list) or not lista:
                    continue
                try:
                    cabecera, filas = filas_alternativas_escalera({alim: lista})
                    notas = notas_alternativas_escalera({alim: lista})
                except (KeyError, TypeError, ValueError):
                    continue        # un formato anterior que el informe de hoy ya no lee
                texto = '\n'.join([' | '.join(cabecera), *(' | '.join(map(str, f)) for f in filas), *notas])
                nombres = _juntar(base, {'proyecto': {proyecto}, 'alimentador': {alim}}, _nombres(lista))
                out.append(_registro('obras', espacio, rel, f'alternativas de {alim}',
                                     {'proyecto': proyecto, 'alimentador': alim, 'alternativas': lista}, texto,
                                     'informe', nombres))
    return out


def _sicodi(raiz: Path, espacio: str, base: Mapping[str, Iterable[str]], carpetas: list[Path]) -> list[dict[str, Any]]:
    out = []
    for salida in carpetas:
        ruta = salida / 'vnr' / 'resultado_vnr.json'
        d = _leer_json(ruta)
        if not isinstance(d, Mapping) or not (d.get('sicodi') or d.get('huella_sicodi')):
            continue
        datos = {k: v for k, v in d.items() if k != 'libro'}
        lineas = [f"VNR del sector {d.get('sector')} valorizado con los costos del SICODI {d.get('sicodi')} "
                  f"(sector SICODI {d.get('sector_sicodi')}, huella {d.get('huella_sicodi')}), en {d.get('moneda')}.",
                  f"Fórmula: {d.get('formula')}.",
                  f"VNR de instalaciones eléctricas {_cifra(d.get('vnr_ie'))}, no eléctricas {_cifra(d.get('vnr_ine'))}, "
                  f"total {_cifra(d.get('vnr_total'))} {d.get('moneda')}; "
                  + ('completo.' if d.get('completo') else 'con huecos.')]
        if d.get('partidas_sin_costo'):
            lineas.append('Partidas sin costo: ' + '; '.join(map(str, d['partidas_sin_costo'])) + '.')
        anual = d.get('anualidad_vnr_real') or {}
        if isinstance(anual, Mapping) and anual.get('anualidad') is not None:
            lineas.append(f"Anualidad del VNR real {_cifra(anual['anualidad'])} con factor "
                          f"{_cifra(anual.get('factor'), 6)} y vida útil de {anual.get('vida_util_anios')} años.")
        out.append(_registro('sicodi', espacio, ruta.relative_to(raiz).as_posix(), 'VNR con el SICODI', datos,
                             '\n'.join(lineas), 'ficha', _juntar(base, _nombres(datos)), tipo='sicodi'))
    return out


# ------------------------------------------------------------------------------------------------- el espacio entero
def _nombres_del_espacio(ws: Mapping[str, Any]) -> dict[str, set[str]]:
    """Los nombres que el espacio declara: proyectos de DIgSILENT, grupos y alimentadores, y los datos de la empresa."""
    out = _nombres({'datos_empresa': ws.get('datos_empresa') or {}})
    for clave, clase in (('pf_projects', 'proyecto'), ('groups', 'alimentador')):
        valor = ws.get(clave) or {}
        if isinstance(valor, Mapping):
            out.setdefault(clase, set()).update(str(k) for k in valor if len(str(k)) >= 3)
    empresa = (ws.get('datos_empresa') or {}) if isinstance(ws.get('datos_empresa'), Mapping) else {}
    for k in ('razon_social', 'nombre', 'empresa', 'sigla'):
        if isinstance(empresa.get(k), str) and len(empresa[k].strip()) >= 3:
            out.setdefault('empresa', set()).add(empresa[k].strip())
    return out


def estudios_del_espacio(raiz: Path | str) -> list[dict[str, Any]]:
    """Los registros «datos → sección» de un espacio (072:RF-91), en un orden fijo: el corpus sale idéntico byte a byte
    mientras el espacio no cambie."""
    raiz = Path(raiz)
    ws = _leer_json(raiz / 'workspace.json')
    if not isinstance(ws, Mapping):
        return []
    espacio = str(ws.get('id') or raiz.name)
    base = _nombres_del_espacio(ws)
    carpetas = [c for c in [raiz / 'salida', *sorted((raiz / 'runs').glob('*/salida'))] if c.is_dir()]
    return (_pit(raiz, espacio, base) + _pide(raiz, espacio, base, carpetas) + _capex_de_obras(espacio, ws, base)
            + _obras(raiz, espacio, base, carpetas) + _sicodi(raiz, espacio, base, carpetas))


def estudios_de(raiz_espacios: Path | str) -> list[dict[str, Any]]:
    """Los de todos los espacios de la web (072:RF-91): cada carpeta con su ``workspace.json``."""
    raiz = Path(raiz_espacios)
    if not raiz.is_dir():
        return []
    return [r for p in sorted(raiz.iterdir()) if (p / 'workspace.json').is_file() for r in estudios_del_espacio(p)]


#: 113:RF-172: si un JSON de resultados (o el ``workspace.json``) trae la procedencia del CAPEX, por su ruta, tamaño y
#: fecha. El 2026-12-09 mirarlo leía unos 2500 JSON y 285 MB de ``workspace.json`` en cada vista del panel de Colab.
_CON_CAPEX = MemoPorFichero('fuentes_con_capex')


def _trae_capex(ruta: Path) -> bool:
    return _CON_CAPEX(ruta, lambda p: 'procedencia_capex' in p.read_text(encoding='utf-8', errors='replace'))


def fuentes_presentes(raiz_espacios: Path | str) -> set[str]:
    """Qué fuentes de estudios tienen al menos un fichero en algún espacio, sin abrir los Word: lo mira el panel de
    Colab de la web, que no puede tardar lo que tarda leer todos los informes (072:RF-93).

    113:RF-172: el CAPEX se busca hasta encontrarlo una vez, y cada JSON se lee una sola vez mientras no cambie."""
    try:
        return _fuentes_presentes(Path(raiz_espacios))
    finally:
        _CON_CAPEX.guardar()


def _fuentes_presentes(raiz: Path) -> set[str]:
    hay: set[str] = set()
    if not raiz.is_dir():
        return hay
    for e in (p for p in raiz.iterdir() if (p / 'workspace.json').is_file()):
        pit = list(e.glob('expedientes_pit/*/*'))
        if any((c / 'memoria.json').is_file() or (c / 'resumen_ejecutivo.json').is_file() for c in pit):
            hay.add('pit')
        if any((c / 'alternativas.json').is_file() for c in pit):
            hay.add('modulos_pit')
        carpetas = [c for c in [e / 'salida', *e.glob('runs/*/salida')] if c.is_dir()]
        for c in carpetas:
            if any(d.with_suffix('.json').is_file() for d in c.glob('*.docx')):
                hay.add('pide')
            if (c / 'alternativas_escalera.json').is_file():
                hay.add('obras')
            if (c / 'vnr' / 'resultado_vnr.json').is_file():
                hay.add('sicodi')
            if 'capex' not in hay and any(_trae_capex(p) for p in c.glob('*.json')):
                hay.add('capex')
        if 'capex' not in hay and _trae_capex(e / 'workspace.json'):
            hay.add('capex')
    return hay


def recuento(registros: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """Cuántos registros hay de cada fuente de estudios, con las que no tienen ninguno en cero."""
    cuenta = dict.fromkeys(FUENTES_ESTUDIO, 0)
    for r in registros:
        cuenta[str(r.get('fuente'))] = cuenta.get(str(r.get('fuente')), 0) + 1
    return cuenta


# ----------------------------------------------------------- 072:RF-102: los antecedentes de la spec 116, como forma
#: 072:RF-19, RF-102: lo que enseña un entregable de otra empresa: la redacción, el formato y cómo se aplica la
#: metodología; nunca sus cifras como verdad eléctrica de nuestra red. Va en cada registro y en cada ejemplo.
USO_ANTECEDENTE = 'forma'
#: Filas de una hoja de cálculo por ejemplo: una tabla de costos se lee por bloques con su cabecera repetida.
FILAS_POR_BLOQUE = 40
#: Hojas de más filas que estas son datos crudos (el SICODI trae 166 458 filas de detalle por armado): no son texto
#: que se aprenda, y el mismo libro las resume en sus hojas de reporte, que sí entran. Se cuentan como omitidas.
TOPE_FILAS_HOJA = 2000
#: Columnas de las obras extraídas de un PIDE (``obras_csv``) que nombran algo de la distribuidora.
_CSV_NOMBRES = {'sede': 'sede', 'sistema': 'sistema', 'set': 'set', 'alimentador': 'alimentador'}


def _antecedente(fuente: str, a: Mapping[str, Any], documento: str, seccion: str, datos: Any, texto: str, forma: str,
                 nombres: Mapping[str, Iterable[str]]) -> dict[str, Any]:
    r = _registro(fuente, f"antecedente {a.get('entregable')} {a.get('periodo')}", documento, seccion, datos, texto,
                  forma, nombres)
    r['uso'] = USO_ANTECEDENTE
    return r


def _nombres_antecedente(a: Mapping[str, Any]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    if str(a.get('empresa') or '').strip():
        out['empresa'] = {str(a['empresa']).strip()}
    for clase, lista in (a.get('nombres') or {}).items():
        out.setdefault(str(clase), set()).update(str(n) for n in lista if str(n).strip())
    return out


def variantes_de_alimentador(codigo: str) -> set[str]:
    """Las formas en que un informe escribe el alimentador que la cartera normaliza (116, ``normalizar_alimentador``
    quita guiones, espacios y ceros): «QX01» está en el libro como «QX-01» o «QX 01», y «101» como «0101». Todas se
    cambian por el mismo seudónimo (RF-92); si no, el nombre del proyecto («Remodelación del alimentador QX-01») lo
    dejaría a la vista."""
    out = {codigo}
    m = re.fullmatch(r'([A-Z]+)(\d+)', codigo)
    if m:
        out |= {f'{m[1]}-{m[2]}', f'{m[1]} {m[2]}', f'{m[1]}_{m[2]}'}
    if codigo.isdigit() and len(codigo) < 4:
        out.add(codigo.zfill(4))
    return out


def _obras_csv(ruta: Path) -> list[dict[str, str]]:
    import csv
    with ruta.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def _ficheros_de_informes(rutas: Iterable[Any]) -> list[Path]:
    out: list[Path] = []
    for r in rutas:
        p = Path(str(r))
        if p.is_dir():
            out += sorted(x for x in p.rglob('*') if x.suffix.lower() in ('.docx', '.pdf') and not x.name.startswith('~$'))
        elif p.is_file():
            out.append(p)
    return out


def secciones_pdf(ruta: Path) -> list[tuple[str, str]]:
    """(«página n», texto) de cada página con texto de un PDF; los informes escaneados no dan ninguna."""
    from pypdf import PdfReader
    out = []
    for i, pagina in enumerate(PdfReader(str(ruta)).pages, 1):
        texto = (pagina.extract_text() or '').strip()
        if texto:
            out.append((f'página {i}', texto))
    return out


def _bloques_de_libro(ruta: Path) -> tuple[list[tuple[str, int, int, list[list[Any]]]], list[str]]:
    """Las hojas de un libro por bloques de :data:`FILAS_POR_BLOQUE` filas con su cabecera, por el lector común
    (calamine; nunca COM). Las hojas de más de :data:`TOPE_FILAS_HOJA` filas se omiten y se nombran."""
    from ..aplicacion.demanda_medida import abrir_libro, iterar_filas_de_hoja
    libro = abrir_libro(ruta)
    bloques, omitidas = [], []
    for hoja in libro.sheet_names:
        filas = []
        for fila in iterar_filas_de_hoja(libro, hoja):
            filas.append(fila)
            if len(filas) > TOPE_FILAS_HOJA:
                break
        if len(filas) > TOPE_FILAS_HOJA:
            omitidas.append(hoja)
            continue
        filas = [f for f in filas if any(str(c).strip() for c in f)]
        if not filas:
            continue
        cabecera, cuerpo = filas[0], filas[1:] or []
        for i in range(0, max(len(cuerpo), 1), FILAS_POR_BLOQUE):
            bloques.append((hoja, i + 2, i + 1 + len(cuerpo[i:i + FILAS_POR_BLOQUE]),
                            [cabecera, *cuerpo[i:i + FILAS_POR_BLOQUE]]))
    return bloques, omitidas


def _celda(v: Any) -> str:
    if isinstance(v, float):
        return _cifra(v) if v != int(v) else str(int(v))
    return str(v).strip()


def _tabla(filas: list[list[Any]]) -> str:
    out = []
    for f in filas:
        celdas = [_celda(c) for c in f]
        while celdas and not celdas[-1]:
            celdas.pop()
        if any(celdas):
            out.append(' | '.join(celdas))
    return '\n'.join(out)


def _de_libro(fuente: str, a: Mapping[str, Any], ruta: Path, nombres, que: str) -> tuple[list[dict], list[str]]:
    out = []
    bloques, omitidas = _bloques_de_libro(ruta)
    for hoja, desde, hasta, filas in bloques:
        out.append(_antecedente(fuente, a, ruta.name, f'{hoja} · filas {desde} a {hasta}',
                                {'libro': ruta.name, 'hoja': hoja, 'filas': [desde, hasta], 'contenido': que},
                                f'{que}, hoja «{hoja}», filas {desde} a {hasta}:\n{_tabla(filas)}', 'ficha', nombres))
    return out, [f'{ruta.name} › {h}: más de {TOPE_FILAS_HOJA} filas de datos crudos, omitida' for h in omitidas]


def _de_cartera(a: Mapping[str, Any], nombres: dict[str, set[str]]) -> tuple[list[dict], list[str]]:
    """Las obras y su CAPEX de la cartera de un PIDE registrado (116:RF-1, 072:RF-77): las obras por año y el costo de
    cada una con su cita de libro, hoja y fila."""
    from ..aplicacion.antecedentes import leer_cartera
    ruta = Path(str(a.get('ruta')))
    r = leer_cartera(ruta, hoja=a.get('hoja') or None, alternativa=str(a.get('alternativa') or ''),
                     total_control=a.get('total_control'))
    for o in r['obras']:
        for codigo in o.alimentadores:
            nombres.setdefault('alimentador', set()).update(variantes_de_alimentador(codigo))
    out = []
    por_anio: dict[int, list] = {}
    for o in r['obras']:
        por_anio.setdefault(o.anio, []).append(o)
    for anio, obras in sorted(por_anio.items()):
        lineas = [f"Obras del PIDE {a.get('periodo')} ({a.get('rol')}, {a.get('alternativa') or 'alternativa elegida'}) "
                  f'que entran en {anio}:']
        lineas += [f'- {o.codigo}: {o.nombre or o.familia} ({o.familia}), alimentador {", ".join(o.alimentadores)}'
                   for o in obras]
        out.append(_antecedente('obras', a, ruta.name, f'obras de {anio}', {'anio': anio, 'obras': [
            {k: v for k, v in o.como_dict().items() if k not in ('cita', 'costo', 'componentes')} for o in obras]},
            '\n'.join(lineas), 'ficha', nombres))
    for o in r['obras']:
        comp = '; '.join(f'{k} {_cifra(v)}' for k, v in sorted(o.componentes.items()))
        out.append(_antecedente('capex', a, ruta.name, f'costo de {o.codigo}', o.como_dict(),
                                f'La obra {o.codigo} ({o.familia}, {o.anio}) cuesta {_cifra(o.costo)}'
                                + (f' ({comp})' if comp else '') + f" según {o.cita.get('libro')} › {o.cita.get('hoja')}"
                                f" › fila {o.cita.get('fila')}, libro con sha256 {str(o.cita.get('sha256'))[:16]}.",
                                'ficha', nombres))
    if r.get('control'):
        c = r['control']
        out.append(_antecedente('capex', a, ruta.name, 'total de control', c,
                                f"La cartera suma {_cifra(c['leido'])} frente al total de control {_cifra(c['esperado'])}"
                                f" ({'coincide' if c['coincide'] else 'diferencia ' + _cifra(c['diferencia'])}); "
                                f"{a.get('nota') or ''}".strip(), 'ficha', nombres))
    return out, list(r.get('avisos') or [])


def _de_csv(a: Mapping[str, Any], ruta: Path, nombres: dict[str, set[str]]) -> list[dict]:
    filas = _obras_csv(ruta)
    for f in filas:
        for col, clase in _CSV_NOMBRES.items():
            if str(f.get(col) or '').strip():
                nombres.setdefault(clase, set()).add(str(f[col]).strip())
    por_sede: dict[str, list[dict]] = {}
    for f in filas:
        por_sede.setdefault(str(f.get('sede') or 'sin sede'), []).append(f)
    out = []
    for sede, lista in sorted(por_sede.items()):
        lineas = [f"Obras propuestas en el {lista[0].get('pide') or 'PIDE'} para la sede {sede}:"]
        for f in lista:
            lineas.append(f"- {f.get('codigo')}: {f.get('tipo')} en {f.get('set')}, alimentador {f.get('alimentador')}, "
                          f"año {f.get('anio')} ({f.get('plazo')}), {f.get('costo')} {f.get('moneda')}; "
                          f"{f.get('alternativa')}, elegida: {f.get('elegida')}"
                          + (f"; descartadas: {f['descartadas']}" if f.get('descartadas') else '')
                          + (f"; motivo: {f['motivo']}" if f.get('motivo') else '') + '.')
        datos = [{k: v for k, v in f.items() if k not in ('fichero', 'hoja', 'fila')} for f in lista]
        out.append(_antecedente('obras', a, ruta.name, f'obras de la sede {sede}', datos, '\n'.join(lineas), 'ficha',
                                nombres))
    return out


_LIBRO = ('.xlsx', '.xlsm', '.xls', '.xlsb')


def _contenido(a: Mapping[str, Any], ruta: Path) -> str:
    """``contenido`` declarado, o el que se deduce de la entrada de la 116 sin él: un libro del VNR es su cálculo, y un
    libro cuyo nombre dice SICODI es la base de costos (la configuración de este equipo lo registra como antecedente
    del VAD, con esa nota)."""
    declarado = str(a.get('contenido') or '').lower()
    if declarado or ruta.suffix.lower() not in _LIBRO:
        return declarado
    if 'sicodi' in ruta.name.lower():
        return 'sicodi'
    return 'vnr_calculo' if a.get('entregable') == 'vnr' else ''


def fuentes_de_antecedentes(configuracion: Path | str | None) -> set[str]:
    """Qué fuentes daría la configuración de antecedentes, mirando solo sus entradas y que sus ficheros estén (el panel
    de la web, 072:RF-93)."""
    from ..aplicacion.antecedentes import leer_configuracion
    if not configuracion or not Path(str(configuracion)).is_file():
        return set()
    hay: set[str] = set()
    for a in leer_configuracion(configuracion):
        ruta = Path(str(a.get('ruta') or ''))
        contenido = _contenido(a, ruta)
        if contenido in ('sicodi', 'vnr_calculo') and ruta.is_file():
            hay.add('sicodi')
        elif a.get('entregable') == 'pide' and ruta.is_file() and ruta.suffix.lower() in ('.xlsx', '.xlsm', '.xls', '.xlsb'):
            hay |= {'obras', 'capex'}
        if a.get('obras_csv') and Path(str(a['obras_csv'])).is_file():
            hay.add('obras')
        if _ficheros_de_informes(a.get('informes') or ()):
            hay.add('pide')
    return hay


def estudios_de_antecedentes(configuracion: Path | str) -> tuple[list[dict[str, Any]], list[str]]:
    """072:RF-102: los entregables elaborados registrados como antecedentes (la configuración local de la 116,
    ``CSG_ANTECEDENTES``): las obras y su CAPEX de la cartera de un PIDE, las obras ya extraídas (``obras_csv``), las
    secciones de sus informes (``informes``: Word o PDF, o carpetas con ellos) y los libros de costos (``contenido``:
    ``sicodi`` o ``vnr_calculo``). Cada registro lleva ``uso: forma`` (072:RF-19). Lo que no se lee se dice y se sigue;
    ninguna ruta ni nombre está en el código."""
    from ..aplicacion.antecedentes import leer_configuracion
    out: list[dict[str, Any]] = []
    avisos: list[str] = []
    for i, a in enumerate(leer_configuracion(configuracion), 1):
        nombres = _nombres_antecedente(a)
        ruta = Path(str(a.get('ruta') or ''))
        contenido = _contenido(a, ruta)
        propios: list[dict] = []
        try:
            if a.get('obras_csv') and Path(str(a['obras_csv'])).is_file():
                propios += _de_csv(a, Path(str(a['obras_csv'])), nombres)
            if contenido in ('sicodi', 'vnr_calculo') and ruta.is_file():
                que = ('Costos unitarios del SICODI' if contenido == 'sicodi'
                       else 'Cálculo del VNR valorizado con los costos del SICODI')
                hechos, av = _de_libro('sicodi', a, ruta, nombres, que)
                propios += hechos
                avisos += av
            elif a.get('entregable') == 'pide' and ruta.suffix.lower() in ('.xlsx', '.xlsm', '.xls', '.xlsb') \
                    and ruta.is_file():
                hechos, av = _de_cartera(a, nombres)
                propios += hechos
                avisos += av
            for doc in _ficheros_de_informes(a.get('informes') or ()):
                try:
                    secciones = secciones_docx(doc) if doc.suffix.lower() == '.docx' else secciones_pdf(doc)
                except Exception as exc:  # noqa: BLE001 - un informe ilegible no tumba los demás
                    avisos.append(f'antecedente {i}: {doc.name} no se lee ({type(exc).__name__})')
                    continue
                for titulo, texto in secciones:
                    propios.append(_antecedente('pide', a, doc.name, titulo, {'seccion': titulo}, texto, 'informe',
                                                nombres))
        except Exception as exc:  # noqa: BLE001 - un antecedente que no se lee se dice y los demás siguen
            avisos.append(f'antecedente {i}: {type(exc).__name__}: {exc}')
            continue
        # Los nombres que salen de las obras valen para todo el antecedente: sus informes nombran las mismas sedes.
        juntos = _juntar(nombres)
        for r in propios:
            r['nombres'] = _juntar(r['nombres'], juntos)
        out += propios
    return out, avisos

