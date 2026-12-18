#!/usr/bin/env python
"""Actualiza por diferencias la red de un proyecto de DIgSILENT con un DGS más nuevo, sin reconvertir (022:RF-100, RF-101).

Pisco (2026-12-03): el archivo de la red del 23-10 traía PO101 con su fuente de la SET 35, 7 SED, 18 tramos y 5
seccionadores más; reconvertir el sistema perdía los bancos y los cables en paralelo que el usuario había puesto en
«Sin proyecto». Aquí:

1. El DGS nuevo se importa en un proyecto temporal de la carpeta (nombre sin sello, que la 005:RF-22 no toca).
2. En el proyecto de trabajo, con «Sin proyecto» activo y la variación de la actualización grabando (022:RF-133:
   ``Red_<archivo>``, una por cada archivo nuevo; la red base y el «Caso base» conservan los datos originales, 032), se
   copian con ``PasteCopy`` desde el temporal los elementos nuevos que dice el plan
   (``aplicacion.actualizacion_red.diferencias``): barras, tramos, seccionadores, SED (su subestación entera), fuentes y
   alimentadores. Las referencias a lo que no se copia se anulan y se rehacen aquí: cada elemento copiado se une con
   sus cubículos a su barra del proyecto (por nombre o por la pareja del GPS) o a la copiada; los tipos que faltan se
   copian a la biblioteca del proyecto y los que ya están se usan por su nombre.
3. Los tramos y las SED cambiados toman su largo, sus cables en paralelo y su tipo nuevos, en esa variación.
4. Lo quitado no se borra: puede tener encima trabajo del operador; se dice.
5. La variación se activa también en «Cargas nuevas» y «Con proyecto» (022:RF-134); un flujo en «Sin proyecto» dice si
   converge; el proyecto temporal se borra.

Las variaciones del operador y del conversor de «Sin proyecto», el caso con cargas y «Con proyecto» no se tocan.
Sin diferencias no se llama a este guion y no se crea ninguna variación.

    python tools/actualizar_red_pf.py --plan plan.json --output-json informe.json

El plan lleva ``project``, ``folder``, ``dgs`` (el nuevo) y ``diferencias`` (``Diferencias.a_dict()``).
Códigos de salida: 0 hecho, 2 no se pudo (el informe dice por qué), 3 sin API.
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cargas_pf import _misma, activar_proyecto, carpeta_de_alimentadores, flujo_de_carga  # noqa: E402
from _plural import cuenta  # noqa: E402
from casos_pf import casos_del_proyecto  # noqa: E402

from convertersmartgrid.aplicacion.actualizacion_red import nombre_y_carpeta  # noqa: E402
from convertersmartgrid.dominio import catalogo_pf  # noqa: E402

#: Las clases del alimentador que cuelgan de una barra, del catálogo de DIgSILENT (115:RF-2).
CONECTADOS = catalogo_pf.clases_conectadas()
#: El orden en que se copian: las fuentes primero, que la subestación de la SET entra entera con ellas (115:RF-1).
COPIA_EN_ORDEN = tuple(sorted(CONECTADOS, key=lambda c: catalogo_pf.clase(c)['rol'] != 'fuente'))
#: Las de la red y la demanda llevan un tipo de la biblioteca del proyecto (TypLne, TypTr2, TypLod): se busca por su
#: nombre al copiarlas (115:RF-1).
CON_TIPO_DE_BIBLIOTECA = {c: catalogo_pf.clase(c)['tipo'] for c in CONECTADOS
                          if catalogo_pf.clase(c)['rol'] in ('red', 'demanda') and catalogo_pf.clase(c)['tipo']}


#: Nombres repetidos que no se pudieron emparejar en esta orden (115:RF-3), para el aviso del informe.
_AMBIGUOS: set[str] = set()


def _padre(o) -> str:
    p = o.GetParent() if o is not None else None
    return f'{p.GetClassName()}:{p.loc_name}' if p is not None else ''


class _Indice(dict):
    """Clase y nombre → objeto. 115:RF-3: en DIgSILENT el nombre solo es único dentro de su carpeta
    (DGS_Documentation p. 52); uno repetido en dos carpetas no se toma por el primero que aparezca: se empareja por su
    carpeta (la subestación o la red del mismo nombre que la del otro proyecto) o, si no se puede, se dice."""

    def __init__(self, clase: str, objetos) -> None:
        super().__init__()
        self.clase = clase
        self.repetidos: dict[str, list] = {}
        for o in objetos:
            n = o.loc_name
            if n in self.repetidos:
                self.repetidos[n].append(o)
            elif dict.__contains__(self, n):
                self.repetidos[n] = [dict.pop(self, n), o]
            else:
                dict.__setitem__(self, n, o)

    def _en_carpeta(self, clave: str):
        """``carpeta\\nombre`` (la clave de la comparación para un nombre repetido) → (hay alguno, el objeto o None)."""
        nombre, carpeta = nombre_y_carpeta(clave)
        candidatos = self.repetidos.get(nombre) or ([dict.get(self, nombre)] if dict.__contains__(self, nombre) else [])
        mismos = [o for o in candidatos if o.GetParent() is not None and o.GetParent().loc_name == carpeta]
        return bool(mismos), (mismos[0] if len(mismos) == 1 else None)

    def __contains__(self, nombre) -> bool:              # un repetido también «ya está»: no se copia otra vez
        if dict.__contains__(self, nombre):
            return True
        if nombre_y_carpeta(nombre)[1] is not None:
            return self._en_carpeta(nombre)[0]
        return nombre in self.repetidos

    def get(self, nombre, default=None, como=None):
        if dict.__contains__(self, nombre):
            return dict.get(self, nombre)
        if nombre_y_carpeta(nombre)[1] is not None:
            hay, objeto = self._en_carpeta(nombre)
            if hay and objeto is None:
                _AMBIGUOS.add(f'{self.clase} {nombre} (repetido en su carpeta)')
            return objeto if objeto is not None else default
        if nombre not in self.repetidos:
            return dict.get(self, nombre, default)
        if como is not None:
            mismos = [o for o in self.repetidos[nombre] if _padre(o) == _padre(como)]
            if len(mismos) == 1:
                return mismos[0]
        _AMBIGUOS.add(f'{self.clase} {nombre} (en {len(self.repetidos[nombre])} carpetas)')
        return default


def _por_nombre(raiz, clase: str) -> _Indice:
    return _Indice(clase, raiz.GetContents(f'*.{clase}', 1) or [])


def _alimentadores_a_su_carpeta(app, red_base, avisos: list[str]) -> list[str]:
    """115:RF-4: un alimentador que quedó dentro de una red (una actualización anterior lo creó allí) pasa a la carpeta
    de alimentadores. Pisco (2026-12-03): PO101 estaba en la red «Pisco SET 33 Alto la Luna», ``GetObjs`` no le daba
    ninguna carga y la calibración decía «No hay demanda que escalar»."""
    carpeta = carpeta_de_alimentadores(app, None)
    if carpeta is None:
        return []
    movidos = []
    for f in red_base.GetContents('*.ElmFeeder', 1) or []:
        padre = f.GetParent()
        if padre is None or padre.GetClassName() != 'ElmNet':
            continue
        if carpeta.Move(f):
            avisos.append(f'el alimentador {f.loc_name} está en la red {padre.loc_name} y DIgSILENT no lo movió a '
                          'la carpeta de alimentadores')
            continue
        movidos.append(f.loc_name)
    return movidos


#: 022:RF-110: la extensión de datos con el alimentador de cada elemento (UserManual §19.3).
ETIQUETA_ALIMENTADOR = 'p:alimentador'


def _etiquetas_de_alimentador(red_base, duenos: dict, avisos: list[str]) -> dict[str, list[str]]:
    """022:RF-110: la etiqueta ``p:alimentador`` de cada elemento, la del archivo nuevo. ``duenos``: ``(clase, nombre)``
    → alimentadores del archivo (``actualizacion_red.alimentadores_de``). Devuelve, por alimentador nuevo, lo que pasó a
    él."""
    hecho: dict[str, list[str]] = {}
    clases = sorted({c for c, _n in duenos})
    for clase in clases:
        for o in red_base.GetContents(f'*.{clase}', 1) or []:
            suyos = duenos.get((clase, o.loc_name)) or set()
            if len(suyos) != 1:
                continue
            nuevo = next(iter(suyos))
            try:
                actual = o.GetAttribute(ETIQUETA_ALIMENTADOR)
            except Exception:  # noqa: BLE001 - la clase sin la extensión (o el proyecto): no se toca
                break
            valores = actual if isinstance(actual, (list, tuple)) else [actual]
            ahora = [str(v).strip() for v in valores if str(v or '').strip()]
            if ahora == [nuevo]:
                continue
            try:
                o.SetAttribute(ETIQUETA_ALIMENTADOR, [nuevo] if isinstance(actual, (list, tuple)) else nuevo)
            except Exception as exc:  # noqa: BLE001 - se dice y se sigue
                avisos.append(f'{clase} {o.loc_name}: no se pudo poner {ETIQUETA_ALIMENTADOR}={nuevo} ({exc})')
                continue
            hecho.setdefault(nuevo, []).append(f'{clase} {o.loc_name}' + (f" (era {', '.join(ahora)})" if ahora else ''))
    return hecho


def _avisar_etapas(app, objeto, atributos, avisos: list[str]) -> None:
    """115:RF-5: lo escrito en la red base no se ve en un caso cuya variación tiene una etapa que toca el mismo objeto,
    porque la etapa tapa el valor de la red base (UserManual §4.5.6); se dice con la etapa y su variación
    (``GetTouchingStageObjects``, PythonReference p. 20)."""
    try:
        etapas = app.GetTouchingStageObjects(objeto) or []
    except Exception:  # noqa: BLE001 # justificado: una versión sin la función no lo dice (103)
        return
    for s in etapas:
        tapa = [a for a in atributos if a != 'tipo' and getattr(s, a, None) is not None]
        etapa = s.GetParent()
        variacion = etapa.GetParent() if etapa is not None else None
        avisos.append(f"{objeto.GetClassName()} {objeto.loc_name}: se cambió en la red base ({', '.join(atributos)}), "
                      f"pero la etapa {getattr(etapa, 'loc_name', '?')} de la variación "
                      f"{getattr(variacion, 'loc_name', '?')} también lo toca"
                      + (f" ({', '.join(tapa)})" if tapa else '') + '; en sus casos manda la etapa')


def _cubiculos(objeto_raiz) -> list:
    return list(objeto_raiz.GetContents('*.StaCubic', 1) or [])


def _copiar(destino, objeto, avisos: list[str]):
    """``AddCopy`` con el proyecto de destino activo. Sonda del 2026-12-03 sobre una copia de Pisco: copia barras, tramos
    y subestaciones de otro proyecto; ``PasteCopy`` devolvía ``[1, None]`` sin copiar nada."""
    nuevo = destino.AddCopy(objeto)
    if nuevo is None:
        avisos.append(f'DIgSILENT no copió {objeto.GetClassName()} {objeto.loc_name}')
    return nuevo


def _de_otro_proyecto(objeto, proyecto) -> bool:
    """Si ``objeto`` no es del proyecto de destino (la copia dejó una referencia al temporal)."""
    if objeto is None:
        return False
    try:
        return not objeto.GetFullName().startswith(proyecto.GetFullName().rsplit('.', 1)[0])
    except Exception:  # noqa: BLE001 - sin nombre completo, no se toca
        return False


def _reasignar(copias: list, proyecto, tipos: dict, biblioteca, avisos: list[str]) -> int:
    """Lo copiado que aún apunta al temporal pasa a apuntar a lo del proyecto: los cubículos a su elemento copiado (por
    clase y nombre dentro de la misma copia) y los tipos a los de la biblioteca (o copiados a ella)."""
    hechos = 0
    for raiz in copias:
        dentro = {(o.GetClassName(), o.loc_name): o for o in (raiz.GetContents('*', 1) or [])}
        dentro[(raiz.GetClassName(), raiz.loc_name)] = raiz
        for o in dentro.values():
            if o.GetClassName() == 'StaCubic':
                ref = getattr(o, 'obj_id', None)
                if _de_otro_proyecto(ref, proyecto):
                    nuevo = dentro.get((ref.GetClassName(), ref.loc_name))
                    if nuevo is not None:
                        o.obj_id = nuevo
                        hechos += 1
                    else:
                        o.Delete()
            t = getattr(o, 'typ_id', None)
            if _de_otro_proyecto(t, proyecto):
                if t.loc_name not in tipos:
                    copia = _copiar(biblioteca, t, avisos)
                    if copia is not None:
                        tipos[t.loc_name] = copia
                if t.loc_name in tipos:
                    o.typ_id = tipos[t.loc_name]
                    hechos += 1
    return hechos


def _tipo(objeto_tmp, biblioteca, tipos: dict[str, Any], avisos: list[str]):
    """El tipo del proyecto con el nombre del del temporal; si falta, se copia a la biblioteca."""
    t = getattr(objeto_tmp, 'typ_id', None)
    if t is None:
        return None
    nombre = t.loc_name
    if nombre not in tipos:
        copia = _copiar(biblioteca, t, avisos)
        if copia is not None:
            tipos[nombre] = copia
    return tipos.get(nombre)


def _poner(objeto, atributo: str, valor, avisos: list[str]) -> None:
    """Escribe un atributo leído del DGS (texto) con el tipo que tiene en DIgSILENT."""
    try:
        actual = getattr(objeto, atributo)
        objeto.SetAttribute(atributo, int(float(valor)) if isinstance(actual, int) else
                            float(valor) if isinstance(actual, float) else valor)
    except Exception as exc:  # noqa: BLE001 - se dice y se sigue con lo demás
        avisos.append(f'{objeto.loc_name}.{atributo}: no se pudo poner {valor!r} ({exc})')


def _gps_distinto(a, b) -> bool:
    try:
        fa = [[round(float(x), 7) for x in fila] for fila in (a or [])]
        fb = [[round(float(x), 7) for x in fila] for fila in (b or [])]
    except (TypeError, ValueError):
        return False
    return fa != fb


def _sincronizar_gps(tmp, red_base, barras_map: dict[str, str], avisos: list[str],
                     app=None) -> dict[str, list[str]]:
    """022:RF-108: el trazado (``GPScoords``) de cada tramo y el punto de cada barra, como en el archivo nuevo.

    Solo lo que está en los dos: por nombre, y las barras renumeradas por su pareja del GPS. Devuelve lo cambiado.
    """
    hecho: dict[str, list[str]] = {}
    lineas = _por_nombre(red_base, 'ElmLne')
    for nombre, o in _por_nombre(tmp, 'ElmLne').items():
        e = lineas.get(nombre, como=o)
        nuevo = getattr(o, 'GPScoords', None)
        if e is None or not nuevo or not _gps_distinto(getattr(e, 'GPScoords', None), nuevo):
            continue
        try:
            e.SetAttribute('GPScoords', [list(fila) for fila in nuevo])
            hecho.setdefault('ElmLne', []).append(nombre)
            if app is not None:
                _avisar_etapas(app, e, ['GPScoords'], avisos)
        except Exception as exc:  # noqa: BLE001 - se dice y se sigue
            avisos.append(f'ElmLne {nombre}: no se pudo poner su trazado GPS ({exc})')
    barras = _por_nombre(red_base, 'ElmTerm')
    for nombre, o in _por_nombre(tmp, 'ElmTerm').items():
        b = barras.get(barras_map.get(nombre, nombre), como=o)
        lat, lon = getattr(o, 'GPSlat', None), getattr(o, 'GPSlon', None)
        if b is None or not lat or not lon:
            continue
        if not _gps_distinto([[getattr(b, 'GPSlat', 0), getattr(b, 'GPSlon', 0)]], [[lat, lon]]):
            continue
        b.GPSlat, b.GPSlon = float(lat), float(lon)
        hecho.setdefault('ElmTerm', []).append(b.loc_name)
    return hecho


def _red_de(obj):
    """La red (``ElmNet``) que contiene ``obj``, o ``None``."""
    padre = obj.GetParent() if obj is not None else None
    while padre is not None and padre.GetClassName() != 'ElmNet':
        padre = padre.GetParent()
    return padre


def _redes_a_su_sitio(app, tmp, red_base, avisos: list[str]) -> dict[str, list[str]]:
    """022:RF-109: cada red de SET del archivo que el proyecto no tiene se crea y sus elementos pasan a ella.

    Pisco (2026-12-03): el archivo trae la red «Pisco SET 35 Pampa de Ocas» (la de PO101) y la actualización había
    copiado sus elementos en la red con más barras. Según el manual (UserManual §4.5.5, §8.3 y §12.3; PythonReference
    p. 57, 76 y 115) una red es una carpeta de Network Data que solo cuenta si el caso activo la referencia, y
    ``ElmNet.Activate`` actúa solo sobre el caso activo: se activa caso por caso. ``Move`` equivale a cortar y pegar
    y actualiza las referencias; mueve la raíz (la subestación entera, la barra o el tramo) con sus cubículos. Las
    redes que el proyecto ya tiene no se tocan, ni lo que el operador puso en ellas.
    """
    hecho: dict[str, list[str]] = {}
    del_proyecto = _por_nombre(red_base, 'ElmNet')
    nuevas = {n: r for n, r in _por_nombre(tmp, 'ElmNet').items() if n not in del_proyecto}
    if not nuevas:
        return hecho
    inicial = app.GetActiveStudyCase()
    carpeta_casos = app.GetProjectFolder('study')
    casos = list(carpeta_casos.GetContents('*.IntCase', 1) or []) if carpeta_casos is not None else []
    for nombre, red_tmp in sorted(nuevas.items()):
        red = red_base.CreateObject('ElmNet', nombre)
        if red is None:
            avisos.append(f'no se pudo crear la red {nombre}')
            continue
        for atributo in ('frnom',):
            if getattr(red_tmp, atributo, None) is not None:
                _poner(red, atributo, getattr(red_tmp, atributo), avisos)
        for caso in casos:
            caso.Activate()
            if red.Activate():
                avisos.append(f'la red {nombre} no se activó en el caso {caso.loc_name}')
        if inicial is not None:
            inicial.Activate()
        movidos: list[str] = []
        for hijo in red_tmp.GetContents() or []:
            clase = hijo.GetClassName()
            if clase in ('ElmFeeder', 'IntGrfnet', 'IntFolder'):
                continue
            o = _por_nombre(red_base, clase).get(hijo.loc_name, como=hijo)
            if o is None or _misma(_red_de(o), red):
                continue
            if red.Move(o):
                avisos.append(f'{clase} {hijo.loc_name}: DIgSILENT no lo movió a la red {nombre}')
                continue
            movidos.append(f'{clase} {hijo.loc_name}')
        hecho[nombre] = movidos
    return hecho


#: 118:RF-68: lo que la calibración pone en la fuente de una SET y va con ella a la del archivo.
DATOS_DE_FUENTE = ('usetp', 'phiini', 'snss', 'rntxn', 'snssmin', 'rntxnmin')


def _barra_unica(red_base, nombre: str):
    halladas = [b for b in red_base.GetContents('*.ElmTerm', 1) or [] if b.loc_name == nombre]
    return halladas[0] if len(halladas) == 1 else None


def cabeceras_a_su_set(app, red_base, destinos: dict[str, str], avisos: list[str]) -> dict[str, dict]:
    """118:RF-68: la cabecera de cada alimentador, en la barra de SET que dice el archivo (``destinos``: alimentador →
    barra), con la tensión de su fuente en cada caso.

    Pisco (2026-12-16): PO101 se añadió con una actualización cuya SET se llamaba de otra manera; la siguiente creó la SET
    del archivo, vacía, y la cabecera siguió en la antigua: en el diagrama, dos fuentes en el mismo punto y ninguna en la
    SET del alimentador. La fuente antigua, si no alimenta nada más, queda fuera de servicio; no se borra nada.

    Se llama con el «Caso base» activo y sin etapa grabando (``cabecera_como_en_el_archivo``): lo demás lo hereda."""
    hecho: dict[str, dict] = {}
    alims = {f.loc_name: f for f in red_base.GetContents('*.ElmFeeder', 1) or []}
    carpeta = app.GetProjectFolder('study')
    casos = list(carpeta.GetContents('*.IntCase', 1) or []) if carpeta is not None else []
    inicial = app.GetActiveStudyCase()

    def fuentes(barra):
        return [c.obj_id for c in _cubiculos(barra) if getattr(c, 'obj_id', None) is not None
                and c.obj_id.GetClassName() == 'ElmXnet']

    for nombre, destino in sorted(destinos.items()):
        elm = alims.get(nombre)
        cub = getattr(elm, 'obj_id', None) if elm is not None else None
        barra = _barra_unica(red_base, destino)
        if cub is None or barra is None or _misma(cub.GetParent(), barra):
            continue
        vieja, elemento = cub.GetParent(), getattr(cub, 'obj_id', None)
        de, a = fuentes(vieja), fuentes(barra)
        if elemento is None or len(de) != 1 or len(a) != 1 or abs(float(vieja.uknom) - float(barra.uknom)) > 1e-6:
            avisos.append(f'{nombre}: su cabecera no pasa de {vieja.loc_name} a {destino}: se espera una fuente en cada '
                          'barra, a la misma tensión nominal')
            continue
        # La consigna y el estado de una fuente son del escenario de cada caso: se leen antes de mover nada.
        datos = []
        for caso in casos:
            caso.Activate()
            datos.append((caso, {k: getattr(de[0], k) for k in DATOS_DE_FUENTE if hasattr(de[0], k)}))
        if inicial is not None:
            inicial.Activate()
        nuevo = _mover_cubiculo(cub, barra, elemento, int(getattr(cub, 'obj_bus', 0) or 0))
        elm.obj_id = nuevo
        sola = not [c for c in _cubiculos(vieja) if getattr(c, 'obj_id', None) is not None
                    and not _misma(c.obj_id, de[0])]
        # Primero la red base (``inicial``); después, en cada caso, solo lo que su escenario tenga distinto. Escribirlo en
        # todos lo grabaría en la etapa activa, que es de una obra o de las fichas (118:RF-64).
        for caso, valores in sorted(datos, key=lambda d: 0 if inicial is not None and _misma(d[0], inicial) else 1):
            caso.Activate()
            pedido = [(a[0], k, v) for k, v in valores.items()] + [(a[0], 'outserv', 0)]
            pedido += [(de[0], 'outserv', 1)] if sola else []
            distintos = [(o, k, v) for o, k, v in pedido if getattr(o, k) != v]
            escenario = app.GetActiveScenario()
            if distintos and escenario is None and app.GetRecordingStage() is not None:
                avisos.append(f'{nombre}: en {caso.loc_name} la fuente no se pone: se grabaría en la variación de otra obra')
                continue
            for o, k, v in distintos:
                _poner(o, k, v, avisos)
            if distintos and escenario is not None:
                escenario.Save()
        if inicial is not None:
            inicial.Activate()
        hecho[nombre] = {'de': vieja.loc_name, 'a': barra.loc_name, 'fuente': a[0].loc_name, 'fuente_fuera': sola}
    return hecho


def barras_con_sus_tramos(app, red_base, alimentador: str) -> list[str]:
    """118:RF-69: las barras de un alimentador guardadas en la red de otra SET, cuando todos sus tramos están en una misma
    red, pasan a ella (99 nodos de PO101 estaban en la de la SET vecina)."""
    elm = next((f for f in red_base.GetContents('*.ElmFeeder', 1) or [] if f.loc_name == alimentador), None)
    movidas = []
    for barra in (elm.GetObjs('ElmTerm') if elm is not None else None) or []:
        if barra.GetParent().GetClassName() != 'ElmNet':
            continue
        redes = {r.GetFullName(): r for c in _cubiculos(barra) if getattr(c, 'obj_id', None) is not None
                 and c.obj_id.GetClassName() == 'ElmLne' for r in [_red_de(c.obj_id)] if r is not None}
        if len(redes) != 1 or _misma(_red_de(barra), destino := next(iter(redes.values()))):
            continue
        if destino.Move(barra) == 0:
            movidas.append(barra.loc_name)
    return movidas


def hojas_a_sus_redes(proyecto, red_base) -> list[str]:
    """118:RF-69: cada red con su diagrama en ``pDiagram``: sin él, DIgSILENT no abre la hoja de la red."""
    hechas = []
    hojas = {d.pDataFolder.GetFullName(): d for d in proyecto.GetContents('*.IntGrfnet', 1) or []
             if getattr(d, 'pDataFolder', None) is not None}
    nombres = {d.loc_name: d for d in proyecto.GetContents('*.IntGrfnet', 1) or []}
    for red in red_base.GetContents('*.ElmNet', 1) or []:
        hoja = hojas.get(red.GetFullName()) or nombres.get(red.loc_name)
        if hoja is not None and getattr(red, 'pDiagram', None) is None:
            red.pDiagram = hoja
            hechas.append(red.loc_name)
    return hechas


def simbolos_de_la_fuente_fuera(proyecto, red_base) -> int:
    """118:RF-69: oculta, sin borrarlos, los símbolos de una fuente fuera de servicio y de su barra vacía cuando otra
    fuente en servicio está dibujada en su mismo punto: se veían dos fuentes para un solo alimentador."""
    ocultos, por_hoja = 0, {}
    de_cabecera = {k for k in catalogo_pf.clases() if catalogo_pf.clase(k)['rol'] in ('fuente', 'barra')}
    for g in proyecto.GetContents('*.IntGrf', 1) or []:
        o = getattr(g, 'pDataObj', None)
        if o is not None and o.GetClassName() in de_cabecera:
            por_hoja.setdefault(g.GetParent().GetFullName(), []).append((g, o))
    for hoja in por_hoja.values():
        puntos = {(round(g.rCenterX), round(g.rCenterY)) for g, o in hoja if o.GetClassName() == 'ElmXnet' and not o.outserv}
        fuera = [(g, o) for g, o in hoja if o.GetClassName() == 'ElmXnet' and o.outserv
                 and (round(g.rCenterX), round(g.rCenterY)) in puntos]
        for g, fuente in fuera:
            barra = next((b for b in red_base.GetContents('*.ElmTerm', 1) or []
                          if any(_misma(getattr(k, 'obj_id', None), fuente) for k in _cubiculos(b))), None)
            sola = barra is not None and sum(getattr(k, 'obj_id', None) is not None for k in _cubiculos(barra)) == 1
            for s in [g, *(h for h, o in hoja if sola and _misma(o, barra))]:
                if s.iVis:
                    s.iVis, ocultos = 0, ocultos + 1
    return ocultos


def cabecera_como_en_el_archivo(app, proyecto, red_base, destinos: dict[str, str], avisos: list[str]) -> dict[str, Any]:
    """118:RF-68, RF-69, en el «Caso base» y sin etapa grabando: es la red base la que se repara, no una variación."""
    base, inicial = casos_del_proyecto(app).get('base'), app.GetActiveStudyCase()
    if base is None:
        return {}
    base.Activate()
    try:
        if app.GetRecordingStage() is not None:
            avisos.append('hay una etapa grabando en el «Caso base»: las cabeceras no se llevan a su SET')
            return {}
        hechas = cabeceras_a_su_set(app, red_base, destinos, avisos)
        return {'cabeceras_a_su_set': hechas,
                'barras_a_su_red': {f: len(b) for f in sorted(destinos)
                                    if (b := barras_con_sus_tramos(app, red_base, f))},
                'hojas_a_sus_redes': hojas_a_sus_redes(proyecto, red_base),
                'simbolos_ocultos': simbolos_de_la_fuente_fuera(proyecto, red_base)}
    finally:
        if inicial is not None:
            inicial.Activate()


#: 022:RF-121: el orden del renombre, de la carpeta a lo que contiene, desde el catálogo (115:RF-1).
ORDEN_RENOMBRE = catalogo_pf.renombrables()
#: El prefijo con que el conversor nombra la red externa de una SET (``adaptadores.dgs``): su cubículo lleva el resto.
PREFIJO_FUENTE = 'External Grid '


def _renombrar(red_base, renombrados: dict, avisos: list[str], dia=None) -> list[str]:
    """022:RF-121: cada objeto de la red base que solo cambió de nombre toma el del archivo nuevo, sin copiarse.

    Pisco, 2026-12-07: la SET de PO101, «SET 35 Pampa de Ocas», cambió de nombre en el perfil; copiar la red y la
    fuente nuevas habría dejado dos fuentes. Lo que ya tiene el nombre nuevo (una segunda actualización) no se toca. El
    cubículo de la fuente (``Cub_Source_<fuente>``) toma el de la suya, y el diagrama de una red renombrada (en ``dia``),
    el de su red: al volver al nombre de antes, el diagrama seguía llamándose «Pisco SET PAMPA DE OCAS»."""
    hecho: list[str] = []
    for clase in ORDEN_RENOMBRE:
        pares = renombrados.get(clase) or {}
        if not pares:
            continue
        indice = _por_nombre(red_base, clase)
        for viejo, nuevo in sorted(pares.items()):
            o = indice.get(viejo)
            if o is None:
                if nuevo not in indice:
                    avisos.append(f'{clase} {viejo}: no está en el proyecto; no se renombra a {nuevo}')
                continue
            nombre_v, nombre_n = nombre_y_carpeta(viejo)[0], nombre_y_carpeta(nuevo)[0]
            cubiculos = []
            if clase == 'ElmXnet':
                cubiculos = [c for c in red_base.GetContents('*.StaCubic', 1) or []
                             if _misma(getattr(c, 'obj_id', None), o)]
            elif clase == 'ElmNet' and dia is not None:
                for d in dia.GetContents('*.IntGrfnet', 1) or []:
                    if _misma(getattr(d, 'pDataFolder', None), o) and nombre_v in d.loc_name:
                        d.loc_name = d.loc_name.replace(nombre_v, nombre_n)
                        hecho.append(f'IntGrfnet {d.loc_name}')
            o.loc_name = nombre_n
            hecho.append(f'{clase} {nombre_v} → {nombre_n}')
            base_v, base_n = nombre_v.removeprefix(PREFIJO_FUENTE), nombre_n.removeprefix(PREFIJO_FUENTE)
            for c in cubiculos:
                if base_v in c.loc_name:
                    c.loc_name = c.loc_name.replace(base_v, base_n)
    return hecho


def _barras_renombradas(barras_map: dict[str, str], renombrados: dict) -> dict[str, str]:
    """022:RF-121: el mapa barra del archivo → barra del proyecto, con el nombre nuevo de las renombradas."""
    ren = renombrados.get('ElmTerm') or {}
    return {n: ren.get(v, v) for n, v in barras_map.items()}


def _diagramas_que_faltan(proyecto, tmp, red_base, dia, barras_map: dict[str, str], avisos: list[str]) -> list[str]:
    """022:RF-122: cada red del proyecto sin diagrama toma el del archivo nuevo, con sus objetos del proyecto.

    Pisco, 2026-12-07: el usuario buscó PO101 por sus coordenadas y no lo halló: la red de su SET no tenía diagrama y su
    barra y su fuente no estaban dibujadas en ninguno; sus tramos, solo en el de la SET 33. El diagrama del temporal se
    copia en la carpeta de diagramas, su red pasa a ser la del proyecto (``pDataFolder``) y cada gráfico apunta al objeto
    del proyecto por su clase y su nombre (una barra renumerada, por su pareja del GPS); el de lo que el proyecto no tiene
    se quita y se dice. Una red que ya tiene diagrama no se toca."""
    if dia is None:
        return []
    dibujadas = set()
    for d in proyecto.GetContents('*.IntGrfnet', 1) or []:
        red = getattr(d, 'pDataFolder', None)
        if red is not None:
            dibujadas.add(red.GetFullName())
    del_tmp: dict[str, Any] = {}
    for d in tmp.GetContents('*.IntGrfnet', 1) or []:
        red = getattr(d, 'pDataFolder', None)
        del_tmp.setdefault(red.loc_name if red is not None else d.loc_name, d)
    indices: dict[str, _Indice] = {}
    hechos: list[str] = []
    for red in red_base.GetContents('*.ElmNet', 1) or []:
        if red.GetFullName() in dibujadas or red.loc_name not in del_tmp:
            continue
        copia = _copiar(dia, del_tmp[red.loc_name], avisos)
        if copia is None:
            continue
        copia.pDataFolder = red
        quitados = 0
        for g in copia.GetContents('*.IntGrf', 1) or []:
            ref = getattr(g, 'pDataObj', None)
            if ref is None or not _de_otro_proyecto(ref, proyecto):
                continue
            clase = ref.GetClassName()
            nombre = barras_map.get(ref.loc_name, ref.loc_name) if clase == 'ElmTerm' else ref.loc_name
            if clase not in indices:
                indices[clase] = _por_nombre(red_base, clase)
            objeto = indices[clase].get(nombre, como=ref)
            if objeto is not None:
                g.pDataObj = objeto
            else:
                g.Delete()
                quitados += 1
        if quitados:
            avisos.append(f'{red.loc_name}: diagrama del archivo nuevo; '
                          f'{cuenta(quitados, "gráfico", "gráficos")} de objetos que el '
                          'proyecto no tiene, quitados')
        hechos.append(red.loc_name)
    return hechos


def _mover_cubiculo(cub, barra, elemento, lado: int):
    """Lleva el cubículo a otra barra con lo que tenga dentro (su interruptor); si DIgSILENT no lo mueve, se rehace.

    Si ya está en esa barra (una segunda actualización, 022:RF-103), no se toca: rehacerlo perdería su interruptor."""
    padre = cub.GetParent()
    if padre is not None and _misma(padre, barra):
        return cub
    if barra.Move(cub) == 0:
        return cub
    nuevo = barra.CreateObject('StaCubic', cub.loc_name)
    for k in ('it2p1', 'it2p2', 'it2p3'):
        setattr(nuevo, k, getattr(cub, k, 0))
    cub.Delete()
    nuevo.obj_id, nuevo.obj_bus = elemento, lado
    return nuevo


#: 022:RF-133: el prefijo de la variación de cada actualización de la red por diferencias.
PREFIJO_ACTUALIZACION = 'Red_'


def nombre_de_la_variacion(plan: dict) -> str:
    """022:RF-133: ``Red_<archivo>`` (el nombre del fichero de la red sin su prefijo), una por archivo nuevo: así se
    sabe de qué archivo viene cada parche y uno posterior no se mezcla con el anterior. Sin etiqueta en el plan, la
    fecha del DGS nuevo."""
    import re

    etiqueta = str(plan.get('etiqueta') or '').strip()
    if not etiqueta:
        etiqueta = datetime.fromtimestamp(Path(plan['dgs']).stat().st_mtime).strftime('%y%m%d')
    etiqueta = re.sub(r'(?i)^red[_\s-]*', '', etiqueta)
    etiqueta = re.sub(r'[^0-9A-Za-z_]+', '_', etiqueta).strip('_') or 'actualizacion'
    return f'{PREFIJO_ACTUALIZACION}{etiqueta}'[:40]


def hay_que_grabar(dif: dict) -> bool:
    """022:RF-133: solo con algo nuevo, cambiado o renombrado se graba una variación; la orden que solo repara el trazado
    o las etiquetas de una actualización anterior (022:RF-108, RF-110) no crea ninguna."""
    return any(any((dif.get(k) or {}).values()) for k in ('nuevos', 'cambiados', 'renombrados'))


def _vista(red_base, variacion, clase: str) -> '_Indice':
    """022:RF-133 con 022:RF-103: lo que ya está, en la red base y en la variación de la actualización (lo que añade una
    etapa vive en ella, no en la red base): una segunda orden con el mismo archivo no copia nada otra vez."""
    vistos, objetos = set(), []
    for raiz in (red_base, variacion):
        if raiz is None:
            continue
        for o in raiz.GetContents(f'*.{clase}', 1) or []:
            clave = o.GetFullName()
            if clave not in vistos:
                vistos.add(clave)
                objetos.append(o)
    return _Indice(clase, objetos)


def _activar_en_los_casos(app, variacion, casos: list, avisos: list[str]) -> list[str]:
    """022:RF-134: la variación de la actualización, activa en cada caso de trabajo, encima de lo que ya tiene."""
    hechos = []
    for caso in casos:
        if caso is None:
            continue
        caso.Activate()
        if not any(_misma(v, variacion) for v in (app.GetActiveNetworkVariations() or [])):
            if variacion.Activate():
                avisos.append(f'la variación {variacion.loc_name} no se activó en el caso {caso.loc_name}')
                continue
        hechos.append(caso.loc_name)
    return hechos


#: El proyecto temporal en que se lee el DGS nuevo: es del conversor y de una sola orden.
PREFIJO_TEMPORAL = 'TMP_ACT_'


def es_temporal_del_conversor(nombre: str) -> bool:
    """El temporal de esta orden se reconoce por su prefijo y su sello (``TMP_ACT_20261212104500``); ningún otro."""
    import re

    return bool(re.fullmatch(re.escape(PREFIJO_TEMPORAL) + r'\d{14}', str(nombre or '')))


def borrar_temporales_viejos(app, carpeta: str | None, avisos: list[str]) -> list[str]:
    """Los temporales que dejó una orden cortada, en la carpeta de los proyectos: se leen por su nombre y se borran."""
    from convertersmartgrid.adaptadores.carpeta_pf import buscar_carpeta

    try:
        destino = buscar_carpeta(app.GetCurrentUser(), carpeta)
    except Exception:  # noqa: BLE001 - sin la carpeta no hay temporales que buscar
        return []
    borrados = []
    for p in (destino.GetContents('*.IntPrj') or []) if destino is not None else []:
        if not es_temporal_del_conversor(p.loc_name):
            continue
        if p.Delete():
            avisos.append(f'no se pudo borrar el temporal {p.loc_name} de una orden anterior: bórrelo a mano')
            continue
        borrados.append(p.loc_name)
    return borrados


def _red_destino(proyecto):
    """La red (``ElmNet``) del proyecto donde van los elementos nuevos: la que tiene más barras."""
    redes = list(proyecto.GetContents('*.ElmNet', 1) or [])
    return max(redes, key=lambda r: len(r.GetContents('*.ElmTerm', 1) or []), default=None)


def ejecutar(app, plan: dict) -> tuple[dict, int]:
    """Aplica las diferencias del plan en la variación de la actualización (022:RF-133). Devuelve (informe, código)."""
    from powerfactory_acceptance import import_dgs_file

    dif = plan.get('diferencias') or {}
    if not dif and plan.get('dgs_proyecto'):
        # Sin diferencias en el plan, se calculan con el DGS con que se creó el proyecto.
        from convertersmartgrid.adaptadores.validate import parse_dgs
        from convertersmartgrid.aplicacion.actualizacion_red import diferencias

        dif = diferencias(parse_dgs(plan['dgs_proyecto']), parse_dgs(plan['dgs'])).a_dict()
    nuevos = dif.get('nuevos') or {}
    barras_map: dict[str, str] = dict(dif.get('barras') or {})
    informe: dict[str, Any] = {'project': plan.get('project'), 'avisos': [], 'copiados': {}, 'cambiados': {},
                               'quitados_sin_borrar': {k: v for k, v in (dif.get('quitados') or {}).items() if v},
                               'temporal': None}
    avisos: list[str] = informe['avisos']
    _AMBIGUOS.clear()
    # 115:RF-3: los nombres repetidos se emparejan por su carpeta y se dicen; solo los repetidos dentro de la misma
    # carpeta no se tocan. Un plan anterior a esa distinción no trae «ambiguos»: sus repetidos no se tocan.
    ambiguos = dif.get('ambiguos') if 'ambiguos' in dif else dif.get('repetidos')
    for clase, nombres in (ambiguos or {}).items():
        _AMBIGUOS.update(f'{clase} {n} (repetido en el DGS)' for n in nombres)
    if 'ambiguos' in dif and any((dif.get('repetidos') or {}).values()):
        avisos.append('nombres repetidos en dos carpetas, emparejados por su carpeta: ' + ', '.join(
            f'{clase} {n}' for clase, ns in sorted(dif['repetidos'].items()) for n in ns[:20]))
    # Usuario, 2026-12-12: «en DIgSILENT y el DGS no debe haber duplicados ni copias; se trabaja en los originales». El
    # temporal solo sirve para leer el DGS nuevo y se borra al final; el que dejó una orden cortada se borra aquí.
    informe['temporales_borrados'] = borrar_temporales_viejos(app, plan.get('folder'), avisos)
    temporal_nombre = f"{PREFIJO_TEMPORAL}{datetime.now().strftime('%Y%m%d%H%M%S')}"
    imp = import_dgs_file(app, Path(plan['dgs']), project_name=temporal_nombre, carpeta=plan.get('folder'))
    if not imp.get('ok'):
        return {**informe, 'error': 'no se pudo importar el DGS nuevo: ' + '; '.join(imp.get('errors') or [])}, 2
    informe['temporal'] = imp.get('project_name')
    from convertersmartgrid.adaptadores.carpeta_pf import buscar_proyecto

    tmp = buscar_proyecto(app, imp['project_name'], plan.get('folder'))
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None or tmp is None:
        return {**informe, 'error': f"no está el proyecto {plan['project']!r} o el temporal"}, 2
    casos = casos_del_proyecto(app)
    inicial = app.GetActiveStudyCase()
    variacion = None
    grabar = hay_que_grabar(dif)
    try:
        if casos.get('base') is None:
            return {**informe, 'error': 'falta el «Caso base»'}, 2
        if grabar:
            # 022:RF-133 (usuario, 2026-12-12): «esos nuevos parches deben ir en su nueva variación en DIgSILENT sin
            # afectar lo que ya existe». Se graba sobre «Sin proyecto», con sus variaciones del operador y del conversor
            # activas: lo que ya existe y la red base no se tocan, y la variación se reutiliza si ya está (comprobar
            # antes de crear).
            if casos.get('sin') is None:
                return {**informe, 'error': 'falta «Sin proyecto»: la variación de la actualización se graba sobre él'}, 2
            from ajuste_cabecera_pf import variacion_grabando

            casos['sin'].Activate()
            variacion, creada = variacion_grabando(app, nombre_de_la_variacion(plan), 'actualizacion_red')
            informe['variacion'] = {'nombre': variacion.loc_name, 'creada': bool(creada)}
        else:
            casos['base'].Activate()                  # solo reparaciones de una actualización anterior (022:RF-108)
            if app.GetRecordingStage() is not None:
                return {**informe, 'error': 'hay una etapa grabando en el «Caso base»: no se repara nada'}, 2
        # Solo la red base y la variación de la actualización: en las demás variaciones hay copias de los mismos objetos
        # con su nombre (Pisco, 2026-12-03: los tramos partidos se tomaban de una etapa y sus extremos no se movían).
        red_base = app.GetProjectFolder('netdat') or proyecto
        # 0. 022:RF-121: lo que solo cambió de nombre se renombra antes de buscar nada por su nombre.
        renombrados = dif.get('renombrados') or {}
        if renombrados:
            informe['renombrados'] = _renombrar(red_base, renombrados, avisos, app.GetProjectFolder('dia'))
            barras_map = _barras_renombradas(barras_map, renombrados)
        red = _red_destino(red_base)
        biblioteca = app.GetProjectFolder('equip') or proyecto
        tipos = {}
        for clase_tipo in CON_TIPO_DE_BIBLIOTECA.values():
            tipos.update(_por_nombre(biblioteca, clase_tipo))
        barras = _vista(red_base, variacion, 'ElmTerm')
        tmp_barras = _por_nombre(tmp, 'ElmTerm')
        copia: dict[tuple[str, str], Any] = {}

        # 1. Barras nuevas, sin sus cubículos (se rehacen abajo).
        # 022:RF-103: lo que ya está en la red base (una actualización anterior) no se copia otra vez.
        ya = informe.setdefault('ya_estaban', {})
        for nombre in nuevos.get('ElmTerm') or []:
            t = tmp_barras.get(nombre)
            if t is None or t.GetParent().GetClassName() == 'ElmSubstat':
                continue                              # las de dentro de una SED van con su subestación
            if nombre in barras:
                ya.setdefault('ElmTerm', []).append(nombre)
                continue
            c = _copiar(red, t, avisos)
            if c is not None:
                for cub in _cubiculos(c):
                    cub.Delete()
                barras[nombre] = c
                copia[('ElmTerm', nombre)] = c
        # 2. Elementos nuevos; los de una SED, con su subestación entera.
        subestaciones_hechas: set[str] = set()
        for clase in COPIA_EN_ORDEN:
            tmp_objs = _por_nombre(tmp, clase)
            en_base = _vista(red_base, variacion, clase)
            subs_base = _vista(red_base, variacion, 'ElmSubstat')
            for nombre in nuevos.get(clase) or []:
                o = tmp_objs.get(nombre)
                if o is None:
                    continue
                if nombre in en_base:                 # 022:RF-103
                    ya.setdefault(clase, []).append(nombre)
                    continue
                padre = o.GetParent()
                if padre is not None and padre.GetClassName() == 'ElmSubstat':
                    if padre.loc_name in subestaciones_hechas:
                        continue
                    if padre.loc_name in subs_base:
                        ya.setdefault('ElmSubstat', []).append(padre.loc_name)
                        subestaciones_hechas.add(padre.loc_name)
                        continue
                    sub = _copiar(red, padre, avisos)
                    subestaciones_hechas.add(padre.loc_name)
                    if sub is not None:
                        copia[('ElmSubstat', padre.loc_name)] = sub
                        for hijo_clase in catalogo_pf.clases_del_alimentador():
                            for h in sub.GetContents(f'*.{hijo_clase}', 1) or []:
                                copia[(hijo_clase, h.loc_name)] = h
                                if hijo_clase == 'ElmTerm':
                                    barras[h.loc_name] = h
                    continue
                c = _copiar(red, o, avisos)
                if c is not None:
                    copia[(clase, nombre)] = c
        # Hasta aquí solo se copiaron subestaciones, barras y las clases del alimentador: todo es raíz.
        raices = list(copia.values())
        informe['referencias_reasignadas'] = _reasignar(raices, proyecto, tipos, biblioteca, avisos)
        # 3. Tipos y cubículos de lo copiado: cada lado a su barra del proyecto, por nombre o por su pareja del GPS.
        tmp_por_clase = {k: _por_nombre(tmp, k) for k in CONECTADOS}
        sin_barra: list[str] = []
        barras_copiadas: dict[tuple[str, str], Any] = {}
        subestaciones_pf = _vista(red_base, variacion, 'ElmSubstat')

        def sin_cubiculos_de_fuera(barra, subestacion) -> None:
            # Se quedan los cubículos de los equipos de la propia subestación copiada (las celdas de una SET); los que
            # apuntan fuera (al temporal) se rehacen con su elemento copiado.
            dentro = subestacion.GetFullName()
            for cub in _cubiculos(barra):
                o = getattr(cub, 'obj_id', None)
                if o is None or not o.GetFullName().startswith(dentro):
                    cub.Delete()

        def barra_del_proyecto(barra_tmp):
            """022:RF-100: la barra del proyecto de una del temporal, por su nombre o su pareja del GPS; si el proyecto
            no la tiene, se copia en su nodo exacto: suelta, dentro de su SED existente o con la subestación entera de
            una SET nueva."""
            # 115:RF-3: una barra de nombre repetido está en el mapa como «carpeta\nombre».
            en_carpeta = f'{barra_tmp.GetParent().loc_name}\\{barra_tmp.loc_name}'
            clave = barras_map.get(en_carpeta) or barras_map.get(barra_tmp.loc_name, barra_tmp.loc_name)
            barra = barras.get(clave, como=barra_tmp)
            if barra is not None or clave in barras:
                return barra                          # 115:RF-3: una repetida sin pareja no se copia otra vez
            padre_tmp = barra_tmp.GetParent()
            if padre_tmp.GetClassName() == 'ElmSubstat':
                sub_pf = subestaciones_pf.get(padre_tmp.loc_name)
                if sub_pf is None:
                    # La subestación de una SET nueva (B_SET35_10kV de PO101, Pisco 2026-12-03) entra entera.
                    sub_pf = _copiar(red, padre_tmp, avisos)
                    subestaciones_hechas.add(padre_tmp.loc_name)
                    if sub_pf is None:
                        return None
                    subestaciones_pf[padre_tmp.loc_name] = sub_pf
                    barras_copiadas[('ElmSubstat', padre_tmp.loc_name)] = sub_pf
                    for h in sub_pf.GetContents('*.ElmTerm', 1) or []:
                        sin_cubiculos_de_fuera(h, sub_pf)
                        barras.setdefault(h.loc_name, h)
                    return barras.get(barra_tmp.loc_name)
                # Un nodo interno nuevo de una SED que ya existe (NODE_2010_328535_SE30366 con su seccionador nuevo,
                # Pisco 2026-12-03) se copia dentro de ella: por GPS no se distingue, todos sus nodos están en el
                # mismo sitio.
                destino = sub_pf
            else:
                destino = red
            barra = _copiar(destino, barra_tmp, avisos)
            if barra is not None:
                for cub in _cubiculos(barra):
                    cub.Delete()
                barras[barra_tmp.loc_name] = barra
                barras_copiadas[('ElmTerm', barra_tmp.loc_name)] = barra
            return barra
        for (clase, nombre), c in list(copia.items()):
            if clase not in CONECTADOS:
                continue
            original = tmp_por_clase[clase].get(nombre)
            if original is None:
                continue
            if clase in CON_TIPO_DE_BIBLIOTECA:
                t = _tipo(original, biblioteca, tipos, avisos)
                if t is not None:
                    c.typ_id = t
            for cub_tmp in [x for x in _cubiculos(tmp) if _misma(getattr(x, 'obj_id', None), original)]:
                barra_tmp = cub_tmp.GetParent()
                barra = barra_del_proyecto(barra_tmp)
                if barra is None:
                    sin_barra.append(f'{nombre} ({barra_tmp.loc_name})')
                    continue
                if any(_misma(getattr(x, 'obj_id', None), c) for x in _cubiculos(barra)):
                    continue                          # dentro de una subestación copiada ya venía unido
                cub = barra.CreateObject('StaCubic', f'Cub_{nombre_y_carpeta(nombre)[0]}'[:40])
                cub.obj_id, cub.obj_bus = c, int(getattr(cub_tmp, 'obj_bus', 0) or 0)
        copia.update(barras_copiadas)
        if sin_barra:
            avisos.append(f"sin su barra en el proyecto (no se unen): {', '.join(sorted(set(sin_barra))[:20])}")
        # 4. Alimentadores nuevos: su cubículo de cabecera en la barra del proyecto.
        tmp_alims = _por_nombre(tmp, 'ElmFeeder')
        alims_base = _vista(red_base, variacion, 'ElmFeeder')
        for nombre in nuevos.get('ElmFeeder') or []:
            if nombre in alims_base:                  # 022:RF-103
                informe.setdefault('ya_estaban', {}).setdefault('ElmFeeder', []).append(nombre)
                continue
            o = tmp_alims.get(nombre)
            cab_tmp = getattr(o, 'obj_id', None) if o is not None else None
            if cab_tmp is None:
                continue
            elemento = getattr(cab_tmp, 'obj_id', None)
            barra = barras.get(barras_map.get(cab_tmp.GetParent().loc_name, cab_tmp.GetParent().loc_name))
            cub = next((x for x in _cubiculos(barra) if elemento is not None and _misma(getattr(x, 'obj_id', None),
                        copia.get((elemento.GetClassName(), elemento.loc_name)))), None) if barra is not None else None
            if cub is None:
                avisos.append(f'{nombre}: no se halló su cabecera en el proyecto; el alimentador no se crea')
                continue
            alim = carpeta_de_alimentadores(app, red).CreateObject('ElmFeeder', nombre_y_carpeta(nombre)[0])
            alim.obj_id = cub
            alim.iorient = int(getattr(o, 'iorient', 0) or 0)
            copia[('ElmFeeder', nombre)] = alim
        # 5. Cambios en lo que ya existe, en la red base (022:RF-102): atributos, tipo, fases de barras y cubículos, y el
        #    nodo de cada extremo (Pisco: SE30302 pasó de monofásica a trifásica; SEC_1091_1062826 se partió y acaba en un
        #    nodo nuevo).
        cambiados = dif.get('cambiados') or {}
        # Los cubículos por (elemento, lado): en la copia de Pisco ``GetCubicle`` y ``bus1``/``bus2`` daban ``None`` con
        # los cubículos en su sitio; se buscan por lo que apuntan.
        cubiculo: dict[tuple[str, int], Any] = {}
        for x in [*_cubiculos(red_base), *(_cubiculos(variacion) if variacion is not None else [])]:
            o = getattr(x, 'obj_id', None)
            if o is not None:
                cubiculo[(o.GetFullName(), int(getattr(x, 'obj_bus', 0) or 0))] = x
        for nombre, d in (cambiados.get('ElmTerm') or {}).items():
            b = barras.get(nombre)
            if b is not None and 'phtech' in d:
                b.phtech = int(float(d['phtech'][1]))
                informe['cambiados'].setdefault('ElmTerm', []).append(nombre)
        for clase, por_elemento in cambiados.items():
            if clase not in CONECTADOS:
                continue
            del_proyecto = _vista(red_base, variacion, clase)
            originales = _por_nombre(tmp, clase)
            for nombre, d in por_elemento.items():
                e = del_proyecto.get(nombre, como=originales.get(nombre))
                if e is None:
                    continue
                _avisar_etapas(app, e, [a for a in d if not a.startswith(('barra', 'fases'))] or list(d), avisos)
                for atributo, (_viejo, valor) in d.items():
                    if atributo == 'tipo' or atributo.startswith(('barra', 'fases')):
                        continue
                    _poner(e, atributo, valor, avisos)
                if 'tipo' in d and originales.get(nombre) is not None:
                    t = _tipo(originales[nombre], biblioteca, tipos, avisos)
                    if t is not None:
                        e.typ_id = t
                for lado in sorted({k[5:] for k in d if k.startswith('barra')} | {k[5:] for k in d if k.startswith('fases')}):
                    cub = cubiculo.get((e.GetFullName(), int(lado)))
                    if cub is None:
                        avisos.append(f'{clase} {nombre}: sin cubículo en el lado {lado}')
                        continue
                    if f'barra{lado}' in d:
                        destino = d[f'barra{lado}'][1]
                        barra_tmp = tmp_barras.get(destino)
                        barra = barra_del_proyecto(barra_tmp) if barra_tmp is not None else None
                        if barra is None:
                            avisos.append(f'{clase} {nombre}: no está su barra nueva {destino}')
                        else:
                            cub = _mover_cubiculo(cub, barra, e, int(lado))
                    if f'fases{lado}' in d and cub is not None:
                        for k, v in zip(('it2p1', 'it2p2', 'it2p3'), d[f'fases{lado}'][1].split(',')):
                            _poner(cub, k, v, avisos)
                informe['cambiados'].setdefault(clase, []).append(nombre)
        copia.update(barras_copiadas)                 # también las barras que se copiaron para los extremos
        # 6. 022:RF-108: el trazado y el punto son datos del archivo. Pisco (2026-12-03): 8 tramos SEC_1091_* con otro
        #    extremo y otro largo conservaban el trazado viejo, y la verificación del «Caso base» los daba «sin su
        #    trazado GPS» y no verificaba ningún alimentador. Solo lo que está en los dos, por nombre (las barras, con su
        #    pareja del GPS); lo que el operador añadió a mano no viene en el archivo y no se toca.
        informe['gps_actualizado'] = _sincronizar_gps(tmp, red_base, barras_map, avisos, app)
        # 7. 022:RF-109: la red de una SET nueva, creada y activa en todos los casos, con sus elementos.
        informe['redes_nuevas'] = _redes_a_su_sitio(app, tmp, red_base, avisos)
        # 7b. 022:RF-122: la red sin diagrama, con el del archivo nuevo.
        informe['diagramas_nuevos'] = _diagramas_que_faltan(proyecto, tmp, red_base, app.GetProjectFolder('dia'),
                                                             barras_map, avisos)
        # 7c. 118:RF-68, RF-69: la cabecera en la SET del archivo, sus barras en su red y la hoja de cada red.
        informe.update(cabecera_como_en_el_archivo(app, proyecto, red_base, {
            f.loc_name: f.obj_id.GetParent().loc_name for f in tmp.GetContents('*.ElmFeeder', 1) or []
            if getattr(f, 'obj_id', None) is not None}, avisos))
        # 8. 115:RF-4: los alimentadores, en su carpeta, también los que una actualización anterior dejó en una red.
        informe['alimentadores_a_su_carpeta'] = _alimentadores_a_su_carpeta(app, red_base, avisos)
        # 9. 022:RF-110: la etiqueta del alimentador de cada elemento, la del archivo nuevo.
        from convertersmartgrid.adaptadores.validate import parse_dgs
        from convertersmartgrid.aplicacion.actualizacion_red import alimentadores_de

        informe['etiquetas_de_alimentador'] = _etiquetas_de_alimentador(
            red_base, alimentadores_de(parse_dgs(plan['dgs'])), avisos)
        for (clase, nombre) in copia:
            informe['copiados'].setdefault(clase, []).append(nombre)
        if _AMBIGUOS:
            avisos.append('nombres repetidos sin una carpeta que los distinga, que no se tocan: '
                          + ', '.join(sorted(_AMBIGUOS)[:20]))
        if variacion is not None:
            # 022:RF-134 (usuario, 2026-12-12): «esas variaciones deben entrar en los demás casos, Sin proyecto, con
            # cargas y con proyecto, como actualización». El «Caso base» se queda con los datos originales (032).
            from casos_pf import caso_cargas_nuevas

            informe['variacion']['casos'] = _activar_en_los_casos(
                app, variacion, [casos.get('sin'), caso_cargas_nuevas(app), casos.get('con')], avisos)
            casos['sin'].Activate()
            flujo = flujo_de_carga(app)
            informe['flujo_sin_proyecto'] = {k: flujo.get(k) for k in ('converged', 'ldf_valid', 'return_code')
                                             if k in flujo}
        else:
            casos['base'].Activate()
            flujo = flujo_de_carga(app)
            informe['flujo_caso_base'] = {k: flujo.get(k) for k in ('converged', 'ldf_valid', 'return_code')
                                          if k in flujo}
    finally:
        if inicial is not None:
            inicial.Activate()
        try:
            tmp.Delete()                              # el temporal es del conversor y de esta orden
        except Exception:  # noqa: BLE001 - si no se puede, se dice; no tapa el resultado
            avisos.append(f"no se pudo borrar el proyecto temporal {informe['temporal']}: bórrelo a mano")
    return informe, 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Actualiza por diferencias la red de un proyecto de DIgSILENT con un DGS '
                                            'más nuevo, sin reconvertir ni tocar los cambios del operador (spec 022)')
    p.add_argument('--plan', required=True)
    p.add_argument('--output-json', required=True)
    args = p.parse_args(argv)
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    salida = Path(args.output_json)
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, conectar

    try:
        app = conectar('actualizar_red_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    try:
        informe, codigo = ejecutar(app, plan)
    except Exception as exc:  # noqa: BLE001 - el informe queda siempre escrito (008:RF-17)
        informe, codigo = {'project': plan.get('project'), 'error': repr(exc), 'traza': traceback.format_exc()}, 1
    salida.write_text(json.dumps(informe, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    copiados = {k: len(v) for k, v in (informe.get('copiados') or {}).items()}
    print(f"Actualización de {plan.get('project')}: copiados {copiados}; cambiados "
          f"{ {k: len(v) for k, v in (informe.get('cambiados') or {}).items()} }; variación {(informe.get('variacion') or {}).get('nombre') or '(ninguna)'}; flujo "
          f"{informe.get('flujo_sin_proyecto') or informe.get('flujo_caso_base')}. Código {codigo}", flush=True)
    for aviso in informe.get('avisos') or []:
        print(f'  aviso: {aviso}', flush=True)
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())
