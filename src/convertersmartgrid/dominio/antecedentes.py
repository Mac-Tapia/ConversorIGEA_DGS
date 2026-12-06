"""Antecedentes vigentes de un entregable: comparar con el aprobado, partir de sus costos y de sus obras (spec 116;
072:RF-79, RF-81 a RF-86).

Por qué (usuario, 2026-12-03): «el VAD existe actual, como el VNR; al trabajar uno nuevo se debe tomar como referencia
los cálculos y los archivos; y el PIDE también existe […] busca las obras». Un estudio nuevo no parte de cero: parte
del aprobado, y cada cifra que se aparta de él lleva su causa. Las dos carteras de PIDE de la empresa de referencia
mostraron por qué hace falta la causa: de un PIDE al siguiente, 34 alimentadores cambiaron de solución (de cambio de
calibre o regulador a remodelación por antigüedad) y la cartera pasó de unos 5 a 103 millones de dólares; sin causa,
una diferencia así no se distingue de un error.

Puro: sin E/S. La lectura de los libros y el catálogo están en ``aplicacion/antecedentes.py``.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

ENTREGABLES = ('pide', 'vad', 'vnr')
#: aprobado: el estudio fijado o aprobado (el vigente es el de periodo más reciente); anterior: un aprobado ya
#: sustituido; referencia: lo que acompaña sin ser lo aprobado (la alternativa descartada, una plantilla de otra empresa).
ROLES = ('aprobado', 'anterior', 'referencia')
#: 116:RF-8: igualdad relativa por defecto; las cifras de un libro de cálculo salen de sumas de Excel en otro orden.
TOLERANCIA_REL = 1e-6
ESTADOS_CIFRA = ('igual', 'con_causa', 'sin_causa', 'solo_vigente', 'solo_nuevo')
ESTADOS_OBRA = ('igual', 'otro_anio', 'otra_obra', 'solo_pide', 'solo_conversor')
SIN_CAUSA = 'sin causa'


class AntecedenteError(ValueError):
    """Un antecedente que no se puede registrar, leer o comparar."""


# ------------------------------------------------------------------ comparación con el vigente (116:RF-7 a RF-10)
def _numero(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


def comparar_cifras(nuevo: Mapping[str, Any], vigente: Mapping[str, Any], *, causas: Mapping[str, str] | None = None,
                    citas: Mapping[str, str] | None = None, tolerancia_rel: float | None = None) -> dict[str, Any]:
    """116:RF-7 a RF-10: cada cifra del vigente y del cálculo nuevo, por su clave, con su estado y su causa.

    Una cifra sin valor (``None``) en un lado es una que ese lado no tiene: se nombra, nunca se toma por cero. La
    comparación reproduce el vigente solo si no queda ninguna diferencia ni ninguna cifra sin pareja sin su causa.
    """
    causas, citas = dict(causas or {}), dict(citas or {})
    tol = TOLERANCIA_REL if tolerancia_rel is None else float(tolerancia_rel)
    filas = []
    for clave in sorted(set(nuevo) | set(vigente), key=str):
        v, n = _numero(vigente.get(clave)), _numero(nuevo.get(clave))
        if v is None and n is None:
            continue
        causa = str(causas.get(clave) or '').strip()
        fila = {'clave': clave, 'vigente': v, 'nuevo': n, 'diferencia': None, 'relativa': None, 'causa': causa,
                'cita': str(citas.get(clave) or '')}
        if v is None:
            fila['estado'] = 'solo_nuevo'
        elif n is None:
            fila['estado'] = 'solo_vigente'
        else:
            fila['diferencia'] = n - v
            fila['relativa'] = abs(n - v) / abs(v) if v else (0.0 if n == v else math.inf)
            if fila['relativa'] <= tol:
                fila['estado'] = 'igual'
            else:
                fila['estado'] = 'con_causa' if causa else 'sin_causa'
        filas.append(fila)
    resumen = {e: sum(1 for f in filas if f['estado'] == e) for e in ESTADOS_CIFRA}
    pendientes = [f for f in filas if f['estado'] == 'sin_causa'
                  or (f['estado'] in ('solo_vigente', 'solo_nuevo') and not f['causa'])]
    return {'filas': filas, 'resumen': resumen, 'tolerancia_rel': tol, 'reproduce': not pendientes,
            'pendientes': [f['clave'] for f in pendientes]}


def costos_con_referencia(vigente: Mapping[str, float], nuevos: Mapping[str, float], causas: Mapping[str, str], *,
                          origen_vigente: str) -> dict[str, Any]:
    """116:RF-11, RF-14: la tabla de módulos y costos de un estudio nuevo, partiendo de la del vigente.

    Se queda el costo del vigente, rotulado con su origen, salvo que el nuevo traiga su causa (una nueva resolución de
    costos, un inventario nuevo, otro sector típico u otra norma). Un costo distinto sin causa no entra: se dice y se
    queda el del vigente. Un módulo que el vigente no tiene entra solo con su causa.
    """
    tabla: dict[str, dict[str, Any]] = {}
    avisos: list[str] = []
    for modulo in sorted(set(vigente) | set(nuevos), key=str):
        causa = str(causas.get(modulo) or '').strip()
        v, n = _numero(vigente.get(modulo)), _numero(nuevos.get(modulo))
        if v is None:
            if n is None:
                continue
            if causa:
                tabla[modulo] = {'costo': n, 'origen': 'actualizado', 'causa': causa}
            else:
                avisos.append(f'{modulo}: módulo que el vigente no tiene, sin causa: no entra')
            continue
        if n is None or abs(n - v) <= TOLERANCIA_REL * max(abs(v), 1e-12):
            tabla[modulo] = {'costo': v, 'origen': origen_vigente, 'causa': ''}
        elif causa:
            tabla[modulo] = {'costo': n, 'origen': 'actualizado', 'causa': causa}
        else:
            tabla[modulo] = {'costo': v, 'origen': origen_vigente, 'causa': ''}
            avisos.append(f'{modulo}: {n} distinto del vigente {v} sin causa: se queda el vigente')
    return {'tabla': tabla, 'avisos': avisos}


# ------------------------------------------------------------------ obras de un PIDE (072:RF-79)
def _plano(texto: Any) -> str:
    t = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode().lower()
    return ' ' + re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9/._-]+', ' ', t)).strip() + ' '


#: 072:RF-79: familia de una obra por sus palabras, de la acción concreta a la genérica: «Remodelación, cambio de
#: nivel de tensión» es un cambio de tensión y «Transferencia del alimentador al nuevo» una transferencia. Las familias
#: que comparten nombre con las alternativas del PIDE del conversor (``pide.ALTERNATIVAS_POR_CAUSA``) son las mismas.
#: «transformaador» es una errata real de un anexo de valorización y se reconoce como tal.
FAMILIAS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ('calidad_suministro', ('reconectador', 'recloser', 'seccionalizador', 'calidad de suministro')),
    ('reguladores', ('regulador',)),
    ('bancos', ('banco de condensador', 'bancos de condensador', 'condensador', 'capacitor')),
    ('transferencia', ('transferencia', 'traspaso de carga')),
    ('cambio_tension', ('cambio de nivel de tension', 'cambio de tension', 'monofasico a trifasico',
                        'monofasica a trifasica', 'monofasicas a trifasicas', 'monofasicas a redes trifasicas',
                        'conversion a trifasico')),
    ('nueva_set', ('nueva set ', 'set nueva', 'nueva subestacion de potencia', 'subestacion de potencia nueva',
                   'nueva sep ', 'sep nueva')),
    ('transformador_potencia', ('transformador de potencia', 'transformaador de potencia', ' tp-')),
    ('nueva_sed', ('transformador de distribucion', 'transformadores de distribucion', 'nueva sed', 'sed nueva',
                   'subestacion de distribucion')),
    ('nuevo_alimentador', ('nuevo alimentador', 'nuevos alimentadores', 'alimentador nuevo', 'division del alimentador',
                           'division de alimentador', 'instalacion del alimentador', 'creacion red')),
    ('nueva_terna', ('nueva terna', 'segunda terna', 'doble terna')),
    ('cambio_seccion', ('cambio de calibre', 'cambio de seccion', 'repotenciacion', 'reconductor', 'cambio de conductor',
                        'modificacion red')),
    ('generacion_distribuida', ('generacion distribuida', 'grupo electrogeno', 'central termica', ' gd ')),
    ('remodelacion', ('remodelacion', 'renovacion', 'antiguedad', 'reemplazo de redes')),
)
FAMILIA_DESCONOCIDA = 'otra'

#: 072:RF-82: causas del diagnóstico del PIDE (``pide.ALTERNATIVAS_POR_CAUSA``) que resuelve cada familia de obra.
CAUSAS_DE_FAMILIA: dict[str, frozenset[str]] = {
    'bancos': frozenset({'caida_de_tension', 'factor_de_potencia', 'perdidas_sobre_reconocidas'}),
    'reguladores': frozenset({'caida_de_tension', 'sobretension'}),
    'cambio_seccion': frozenset({'caida_de_tension', 'conductor_insuficiente', 'perdidas_sobre_reconocidas'}),
    'nueva_terna': frozenset({'caida_de_tension', 'conductor_insuficiente'}),
    'nuevo_alimentador': frozenset({'caida_de_tension', 'conductor_insuficiente', 'cabecera_sobrecargada'}),
    'nueva_set': frozenset({'cabecera_sobrecargada'}),
    'transformador_potencia': frozenset({'cabecera_sobrecargada'}),
    'nueva_sed': frozenset({'transformador_sobrecargado'}),
    'transferencia': frozenset({'caida_de_tension', 'conductor_insuficiente', 'cabecera_sobrecargada'}),
    'remodelacion': frozenset({'caida_de_tension', 'conductor_insuficiente', 'perdidas_sobre_reconocidas'}),
    'cambio_tension': frozenset({'caida_de_tension', 'conductor_insuficiente', 'perdidas_sobre_reconocidas'}),
    'refuerzo_red': frozenset({'isla_sin_fuente'}),
    'generacion_distribuida': frozenset({'caida_de_tension', 'cabecera_sobrecargada'}),
    'calidad_suministro': frozenset(),
    FAMILIA_DESCONOCIDA: frozenset(),
}

#: 072:RF-86: por qué el conversor no propone una obra de esa familia aunque el PIDE la tenga.
CAUSA_NO_DIAGNOSTICADA: dict[str, str] = {
    'remodelacion': 'antigüedad de la red: el diagnóstico del conversor mide tensión, carga y pérdidas, no la '
                    'obsolescencia',
    'calidad_suministro': 'calidad de suministro (SAIFI y SAIDI): fuera del diagnóstico de tensión y carga del PIDE '
                          '(la confiabilidad es de la spec 012)',
    'generacion_distribuida': 'generación distribuida: no está entre las alternativas del PIDE del conversor',
    'cambio_tension': 'cambio de tensión o de fases: no está entre las alternativas del PIDE del conversor',
    'transferencia': 'transferencia de carga: la propone la escalera de obras (spec 098), no el PIDE',
    'transformador_potencia': 'transformador de potencia de la SET: es transmisión (PIT, spec 107)',
}


def familia_de_obra(texto: Any) -> str:
    """072:RF-79: la familia de una obra por las palabras de su nombre o su descripción; «otra» si ninguna."""
    plano = _plano(texto)
    for familia, palabras in FAMILIAS:
        if any(p in plano for p in palabras):
            return familia
    return FAMILIA_DESCONOCIDA


def normalizar_alimentador(texto: Any) -> tuple[str, ...]:
    """072:RF-78: los alimentadores de una celda, en mayúsculas, sin espacios, guiones ni subrayados, y sin los ceros a
    la izquierda de uno numérico: «TA-S01 / 0101» da («TAS01», «101»). Cada consultor escribe el mismo alimentador a
    su modo («0101» en un anexo, «101» en otro)."""
    if isinstance(texto, float) and texto.is_integer():
        texto = int(texto)
    salida = []
    for parte in re.split(r'[/;,]', str(texto if texto is not None else '')):
        limpio = re.sub(r'[\s_\-.]+', '', parte.upper())
        if not limpio:
            continue
        if limpio.isdigit():
            limpio = limpio.lstrip('0') or '0'
        salida.append(limpio)
    return tuple(dict.fromkeys(salida))


@dataclass(frozen=True)
class ObraCartera:
    """Una obra de la cartera de un PIDE, con la cita de su fila (072:RF-77)."""

    codigo: str
    familia: str
    alimentadores: tuple[str, ...]
    anio: int
    costo: float | None
    nombre: str = ''
    alternativa: str = ''
    #: libro, hoja, fila (de Excel) y sha256 del libro.
    cita: Mapping[str, Any] = field(default_factory=dict)
    #: Costos por componente (distribución, transmisión, GD…) con el rótulo de su columna.
    componentes: Mapping[str, float] = field(default_factory=dict)

    def como_dict(self) -> dict[str, Any]:
        return {'codigo': self.codigo, 'familia': self.familia, 'alimentadores': list(self.alimentadores),
                'anio': self.anio, 'costo': self.costo, 'nombre': self.nombre, 'alternativa': self.alternativa,
                'cita': dict(self.cita), 'componentes': dict(self.componentes)}


def _alimentador_de(propuesta: Mapping[str, Any]) -> str:
    a = normalizar_alimentador(propuesta.get('alimentador'))
    return a[0] if a else ''


# ------------------------------------------------------------------ obras vinculantes (072:RF-81 a RF-83)
def aplicar_vinculantes(propuestas: Sequence[Mapping[str, Any]], cartera: Sequence[ObraCartera], *,
                        anio_00: int) -> dict[str, Any]:
    """072:RF-81 a RF-83: las obras del PIDE aprobado vigente, en su año, antes de las propuestas.

    ``propuestas``: las del conversor, con ``alimentador``, ``anio`` (relativo al año 00), ``alternativa`` y ``causa``.
    Una obra de la cartera de un año anterior o igual al año 00 es de la red de partida (comprometida); las demás entran
    en su año relativo. Una propuesta queda cubierta, y no se propone, si una obra vinculante del mismo alimentador, de
    una familia que resuelve su causa, ya está en ese año o antes. Las vinculantes no se priorizan ni se recostean.
    """
    comprometidas, vinculantes = [], []
    cubre: dict[str, list[tuple[int, ObraCartera]]] = {}
    for o in sorted(cartera, key=lambda x: (x.anio, x.codigo)):
        relativo = int(o.anio) - int(anio_00)
        fila = {**o.como_dict(), 'anio_calendario': o.anio, 'anio': max(relativo, 0), 'vinculante': True}
        (comprometidas if relativo <= 0 else vinculantes).append(fila)
        for a in o.alimentadores:
            cubre.setdefault(a, []).append((max(relativo, 0), o))
    restantes, cubiertas = [], []
    for p in propuestas:
        por = next((o for anio, o in cubre.get(_alimentador_de(p), ())
                    if anio <= int(p.get('anio') or 0) and p.get('causa') in CAUSAS_DE_FAMILIA.get(o.familia, ())),
                   None)
        if por is None:
            restantes.append(p)
        else:
            cubiertas.append({'propuesta': dict(p), 'por': por.codigo, 'familia': por.familia,
                              'anio_calendario': por.anio})
    return {'comprometidas': comprometidas, 'vinculantes': vinculantes, 'cubiertas': cubiertas, 'propuestas': restantes}


# ------------------------------------------------------------------ reproducción (072:RF-85, RF-86)
def reproducir_cartera(conversor: Sequence[Mapping[str, Any]], cartera: Sequence[ObraCartera]) -> dict[str, Any]:
    """072:RF-85, RF-86: las obras del conversor frente a las de la cartera, por alimentador, familia y año.

    ``conversor``: ``codigo``, ``alimentador``, ``anio`` (de calendario) y ``alternativa`` (o ``familia``). Cada obra de
    la cartera se empareja, en su alimentador, con la del conversor de su familia; sin ella, con otra del conversor en
    ese alimentador; sin ninguna, queda solo en el PIDE con la causa por la que el conversor no la propone, o «sin
    causa». Lo que el conversor propone sin pareja queda «solo en el conversor».
    """
    libres = [dict(c, _fam=str(c.get('familia') or c.get('alternativa') or FAMILIA_DESCONOCIDA),
                   _alim=_alimentador_de(c)) for c in conversor]
    filas = []
    for o in sorted(cartera, key=lambda x: (x.anio, x.codigo)):
        for alim in o.alimentadores:
            mismas = [c for c in libres if c['_alim'] == alim and c['_fam'] == o.familia]
            otras = [c for c in libres if c['_alim'] == alim]
            fila = {'pide': o.codigo, 'conversor': None, 'alimentador': alim, 'familia_pide': o.familia,
                    'familia_conversor': None, 'anio_pide': o.anio, 'anio_conversor': None, 'cita': dict(o.cita)}
            par = min(mismas, key=lambda c: abs(int(c.get('anio') or 0) - o.anio)) if mismas else (
                otras[0] if otras else None)
            if par is None:
                fila['estado'] = 'solo_pide'
                fila['causa'] = CAUSA_NO_DIAGNOSTICADA.get(o.familia, SIN_CAUSA)
            else:
                libres.remove(par)
                fila.update(conversor=par.get('codigo'), familia_conversor=par['_fam'],
                            anio_conversor=int(par.get('anio') or 0))
                if par['_fam'] != o.familia:
                    fila['estado'] = 'otra_obra'
                    fila['causa'] = CAUSA_NO_DIAGNOSTICADA.get(o.familia, SIN_CAUSA)
                elif fila['anio_conversor'] != o.anio:
                    fila['estado'] = 'otro_anio'
                    d = fila['anio_conversor'] - o.anio
                    fila['causa'] = (f"el conversor la pide {abs(d)} {'año' if abs(d) == 1 else 'años'} "
                                     f"{'después' if d > 0 else 'antes'}: el año lo fija su proyección de la demanda")
                else:
                    fila['estado'], fila['causa'] = 'igual', ''
            filas.append(fila)
    for c in libres:
        filas.append({'pide': None, 'conversor': c.get('codigo'), 'alimentador': c['_alim'], 'familia_pide': None,
                      'familia_conversor': c['_fam'], 'anio_pide': None, 'anio_conversor': int(c.get('anio') or 0),
                      'cita': {}, 'estado': 'solo_conversor', 'causa': SIN_CAUSA})
    resumen = {e: sum(1 for f in filas if f['estado'] == e) for e in ESTADOS_OBRA}
    return {'filas': filas, 'resumen': resumen, 'sin_causa': sum(1 for f in filas if f['causa'] == SIN_CAUSA)}
