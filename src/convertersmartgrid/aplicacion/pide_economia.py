"""Evaluación económica y priorización del PIDE (spec 024, T14; RF-33, RF-34, RF-54 a RF-59).

Art. 14 de la norma prepublicada con la RM 428-2017-MEM/DM: costo de inversión (CI),
de operación y mantenimiento (COyM) y de pérdidas (CP); costo anual = anualidad del CI
+ COyM + CP, con 30 años de vida útil y la tasa del art. 79 de la LCE; VAN y TIR. Además,
el flujo de caja de la empresa (privada) con las tarifas del pliego y su tasa, porque el
usuario lo pidió el 2026-10-21 («tarifas, costos de energía vendida por la potencia nueva
instalada de nuevos clientes para un horizonte de 20 años, tasa a privados»).

Art. 15: entre las alternativas factibles técnica y económicamente, primero las de menor
costo/kW, costo/kW.h, costo/usuario y costo/km con rentabilidad aceptable; después los
criterios del art. 15.3 con los pesos del perfil. Puro: no lee DIgSILENT.

072:RF-47 (auditoría PM-09): cada peso y criterio del ranking cita su norma con el estado legal que da el registro
normativo (:func:`traza_normativa_pide`), como el PIT y el VAD. Mientras la RM 428-2017-MEM/DM figure «prepublicada»,
el ranking es un criterio de una norma prepublicada y nunca sale como vigente.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from typing import Any

from .formatos_pide import filas_de_obras
from .pide import RUBRO_DE_ALTERNATIVA
from .pide_alternativas import (
    comparar_con_ejecutados,
    completar_obras,
    con_recursos,
    costo_de_perdidas,
    criterios_de,
    evaluacion_tecnica,
    metrado_de,
    perdidas_con_la_obra,
)
from ..dominio.registro_normativo import RegistroError, RegistroNormativo
from ..dominio.util import finite_or_none, frc
from .valle import frase_valle

#: Palabras de la denominación de una obra del CAPEX → alternativa del PIDE (RF-54).
#: Se prueban en este orden: «transformador de potencia» es de una SET, no de una SED.
PALABRAS_ALTERNATIVA = (
    # 072:RF-116, RF-118: antes que «sed» y que «enlace», que son de otras alternativas: «remodelación de SED» es una
    # remodelación y un «seccionador de enlace» es el punto de maniobra de la seguridad de suministro.
    ('remodelacion', ('remodelacion', 'renovacion de red')),
    ('seguridad_electrica', ('distancia de seguridad', 'distancias de seguridad', 'seguridad electrica')),
    ('reconectador', ('reconectador', 'recloser')),
    ('seccionalizador', ('seccionalizador',)),
    ('enlace_alimentadores', ('seccionador de enlace', 'punto de maniobra')),
    ('seccionador_bajo_carga', ('seccionador bajo carga', 'seccionador de potencia')),
    ('nueva_set', ('subestacion de transformacion', 'transformador de potencia', ' set ', 'nueva set')),
    ('bancos', ('banco de condensador', 'bancos de condensador', 'compensacion reactiva')),
    ('reguladores', ('regulador',)),
    ('nueva_terna', ('terna',)),
    ('cambio_seccion', ('cambio de seccion', 'cambio de conductor', 'reconductor', 'repotenci')),
    ('refuerzo_red', ('enlace', 'interconexion', 'migracion', 'transferencia', 'refuerzo')),
    ('nuevo_alimentador', ('nuevo alimentador', 'alimentador nuevo', 'nuevos alimentadores')),
    ('nueva_sed', ('sed', 'subestacion de distribucion', 'transformador de distribucion')),
)


class EconomiaPideError(ValueError):
    """Falta un dato del perfil o del libro: se dice cuál, nunca se supone (RF-58e)."""


def _plano(texto: Any) -> str:
    s = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode()
    return f" {re.sub(r'[^a-z0-9]+', ' ', s.lower()).strip()} "


# ------------------------------------------------------------------ libro CAPEX (RF-54 a 56)
@dataclass(frozen=True)
class ObraCapex:
    nombre: str
    zona: str
    objetivo: str
    descripcion: str
    unidad: str
    cantidad: float | None
    costo_unitario: float | None
    inversion: float | None
    alternativa: str | None


def alternativa_de(*textos: str) -> str | None:
    """La alternativa del PIDE que nombra una obra del CAPEX, o ``None``."""
    plano = _plano(' '.join(textos))
    for alternativa, palabras in PALABRAS_ALTERNATIVA:
        # Al principio de palabra: «repotenci» vale para «repotenciación».
        if any(re.search(rf'\b{re.escape(p.strip())}', plano) for p in palabras):
            return alternativa
    return None




#: Nombres de columna con que se reconoce una hoja del CAPEX cuando el perfil no declara ninguno
#: (086:RF-119). Son los rótulos habituales de un presupuesto de inversiones, de cualquier empresa:
#: el perfil que trae los suyos manda sobre estos.
COLUMNAS_CAPEX: dict[str, tuple[str, ...]] = {
    'nombre': ('Proyecto', 'Obra', 'Denominación', 'Nombre del proyecto', 'Nombre de la obra', 'Nombre'),
    'zona': ('Zona',),
    'objetivo': ('Objetivo',),
    'descripcion': ('Descripción',),
    'inversion': ('Inversión total', 'Inversión', 'Monto total'),
    'cantidad': ('Cantidad',),
    'unidad': ('Und', 'Unidad', 'U.M.'),
    'costo_unitario': ('Costo Unitario', 'Precio Unitario', 'C.U.'),
}
#: Filas en que se busca la cabecera al reconocer una hoja por su contenido: una hoja sin
#: cabecera de CAPEX no se recorre entera.
FILAS_PARA_CABECERA = 50


def _cabecera_capex(filas, nombres: Mapping[str, Sequence[str]], marca: str | None,
                    limite: int | None = None) -> tuple[dict[str, int], dict[str, str]] | None:
    """Índice de cada columna en la primera fila que es cabecera, y el rótulo hallado.

    Con ``marca`` (la del perfil) la cabecera es la primera fila que la contiene, como siempre;
    sin ella, la primera que tiene el nombre de la obra y su costo unitario (086:RF-119).
    Consume ``filas`` hasta la cabecera: lo que queda son las obras.
    """
    for n, fila in enumerate(filas):
        if limite is not None and n >= limite:
            return None
        planos = [_plano(v) for v in fila]
        indice: dict[str, int] = {}
        rotulo: dict[str, str] = {}
        for clave, opciones in nombres.items():
            for opcion in opciones:
                if _plano(opcion) in planos:
                    indice[clave] = planos.index(_plano(opcion))
                    rotulo[clave] = opcion
                    break
        if (marca in planos) if marca else ('nombre' in indice and 'costo_unitario' in indice):
            return indice, rotulo
    return None


def _obras_de_filas(filas, indice: Mapping[str, int], rotulo_nombre: str) -> list[ObraCapex]:
    def celda(fila, clave):
        i = indice.get(clave)
        return fila[i] if i is not None and i < len(fila) else None

    obras = []
    for fila in filas:
        nombre = celda(fila, 'nombre')
        if not nombre or _plano(nombre) == _plano(rotulo_nombre):
            continue
        textos = [str(celda(fila, k) or '') for k in ('nombre', 'objetivo', 'descripcion')]
        obras.append(ObraCapex(str(nombre).strip(), str(celda(fila, 'zona') or ''),
                               str(celda(fila, 'objetivo') or ''), str(celda(fila, 'descripcion') or ''),
                               str(celda(fila, 'unidad') or ''), finite_or_none(celda(fila, 'cantidad')),
                               finite_or_none(celda(fila, 'costo_unitario')), finite_or_none(celda(fila, 'inversion')),
                               alternativa_de(*textos)))
    return obras


def leer_capex(ruta: Path | str, config: Mapping[str, Any]) -> tuple[list[ObraCapex], list[str]]:
    """Obras del libro CAPEX con su alternativa del PIDE, por los nombres del perfil.

    Solo se leen las columnas del perfil: responsables, líderes y contratos del libro no
    salen de aquí (RF-56). Devuelve las obras y los avisos (RF-55): hoja o columna que no
    está y alternativas del PIDE sin ninguna obra en el libro.

    Sin hoja en el perfil, se leen las hojas que lo son por su contenido (086:RF-119): el
    trabajo de obras del 19-11 falló buscando una hoja llamada «None».
    """
    from contextlib import closing
    from openpyxl import load_workbook

    columnas = dict(config.get('columnas') or {})
    hoja_nombre = config.get('hoja')
    with closing(load_workbook(ruta, read_only=True, data_only=True)) as libro:
        if hoja_nombre:
            if hoja_nombre not in libro.sheetnames:
                raise EconomiaPideError(f'el libro no tiene la hoja «{hoja_nombre}» del perfil')
            filas = libro[hoja_nombre].iter_rows(values_only=True)
            marca = _plano(config.get('fila_cabecera_contiene') or columnas.get('costo_unitario'))
            indice, _ = _cabecera_capex(filas, {c: (n,) for c, n in columnas.items()}, marca) or ({}, {})
            faltan = [c for c in columnas if c not in indice]
            if 'nombre' in faltan or 'costo_unitario' in faltan:
                raise EconomiaPideError(f'no se encontraron las columnas {faltan} en «{hoja_nombre}»')
            avisos = [f'columna «{columnas[c]}» del perfil no encontrada' for c in faltan]
            obras = _obras_de_filas(filas, indice, columnas['nombre'])
        else:
            obras, avisos = _capex_por_contenido(libro, config, columnas)
    # Las alternativas que se costean con el libro: los proyectos de la empresa traen su propio costo (072:RF-119).
    sin = sorted({a for a, _ in PALABRAS_ALTERNATIVA} - {o.alternativa for o in obras if o.alternativa})
    if sin:
        avisos.append(f'alternativas del PIDE sin obra en el libro CAPEX: {", ".join(sin)}')
    return obras, avisos


def _capex_por_contenido(libro, config: Mapping[str, Any],
                         columnas: Mapping[str, str]) -> tuple[list[ObraCapex], list[str]]:
    """Todas las hojas con nombre de obra y costo unitario en su cabecera (086:RF-119)."""
    nombres = {c: (n,) for c, n in columnas.items()} if columnas else COLUMNAS_CAPEX
    marca = _plano(config['fila_cabecera_contiene']) if config.get('fila_cabecera_contiene') else None
    obras: list[ObraCapex] = []
    leidas: list[str] = []
    otras: list[str] = []
    faltan_por_hoja: list[str] = []
    for nombre_hoja in libro.sheetnames:
        filas = libro[nombre_hoja].iter_rows(values_only=True)
        hallada = _cabecera_capex(filas, nombres, marca, FILAS_PARA_CABECERA)
        if not hallada or 'nombre' not in hallada[0] or 'costo_unitario' not in hallada[0]:
            otras.append(nombre_hoja)
            continue
        indice, rotulo = hallada
        leidas.append(nombre_hoja)
        faltan = [c for c in nombres if c not in indice]
        if faltan and columnas:
            faltan_por_hoja.append(f'«{nombre_hoja}»: ' + ', '.join(f'«{columnas[c]}»' for c in faltan))
        obras.extend(_obras_de_filas(filas, indice, rotulo['nombre']))
    if not leidas:
        def opciones(clave):
            return ' o '.join(f'«{n}»' for n in nombres.get(clave) or COLUMNAS_CAPEX[clave])
        raise EconomiaPideError(
            'ninguna hoja del libro parece un CAPEX: se buscó una fila de cabecera con el nombre de la obra '
            f'({opciones("nombre")}) y su costo unitario ({opciones("costo_unitario")}) en las hojas '
            + ', '.join(f'«{h}»' for h in libro.sheetnames)
            + '. Declare en el perfil la hoja (planificacion.capex.hoja) y los nombres de sus columnas '
            '(planificacion.capex.columnas, al menos «nombre» y «costo_unitario»).')
    avisos = [f'el perfil no declara la hoja del CAPEX: se leyó por su contenido {", ".join(f"«{h}»" for h in leidas)}']
    if otras:
        avisos.append('hojas del libro CAPEX sin cabecera de obras y costos, no leídas: '
                      + ', '.join(f'«{h}»' for h in otras))
    if faltan_por_hoja:
        avisos.append('columnas del perfil no encontradas en ' + '; '.join(faltan_por_hoja))
    return obras, avisos


def costos_por_alternativa(obras: Iterable[ObraCapex]) -> dict[str, dict[str, Any]]:
    """Costo unitario de cada alternativa: la mediana de sus obras, con su unidad y cuántas."""
    grupos: dict[str, list[ObraCapex]] = {}
    for o in obras:
        if o.alternativa and o.costo_unitario:
            grupos.setdefault(o.alternativa, []).append(o)
    out = {}
    for alt, lista in grupos.items():
        unidades = sorted({o.unidad for o in lista if o.unidad})
        out[alt] = {'costo_unitario': median(o.costo_unitario for o in lista),
                    'unidad': unidades[0] if len(unidades) == 1 else '/'.join(unidades),
                    'obras': len(lista), 'denominacion': lista[0].nombre,
                    # 087:RF-36: de qué filas del libro sale, para citarlas.
                    'proyectos': [f'{o.nombre} ({o.zona}): {o.descripcion[:60]}' for o in lista]}
    return out


def costos_en_moneda_de_trabajo(costos: Mapping[str, Mapping[str, Any]],
                                escala: float | None) -> dict[str, dict[str, Any]]:
    """Los costos del libro en la moneda de trabajo, con la escala del perfil (025:RF-77), una sola vez.

    Es la regla de la escalera (``escalera_optima.costos_de_alternativas``) para el PIDE: el libro de Empresa A
    está en miles de dólares y el PIDE lo tomaba en dólares (hallazgo H1, 2026-11-14). Con costos y sin
    escala no se supone 1: :class:`EconomiaPideError`. Cada costo guarda la ``escala_aplicada``, y uno que ya
    la trae no se vuelve a escalar.
    """
    if any(c.get('costo_unitario') for c in costos.values()) and not escala:
        raise EconomiaPideError('el perfil no dice en qué escala está el libro CAPEX respecto de la moneda de '
                                'trabajo: escalera.escala_capex, p. ej. 1000 si está en miles')
    if not escala:                                     # sin costos que escalar
        return {alt: dict(c) for alt, c in costos.items()}
    out = {}
    for alt, c in costos.items():
        if c.get('escala_aplicada') is not None or not c.get('costo_unitario'):
            out[alt] = dict(c)
            continue
        out[alt] = {**c, 'costo_unitario': float(c['costo_unitario']) * float(escala), 'escala_aplicada': escala}
    return out


# ------------------------------------------------------------------ art. 14 (RF-57, RF-58)
# El FRC (``frc``) es ``util.frc``, la única fórmula del conversor (UNA-TASA); se importa de ahí y se reexporta.
#: 072:RF-117: por qué el costo anual no lleva la calidad del servicio cuando no se pudo valorar.
MOTIVO_SIN_CALIDAD = ('sin la energía no suministrada valorizada (confiabilidad de la spec 012 y costo de la ENS del '
                      'perfil): el costo anual no lleva la calidad del servicio')


#: 072:RF-117: las obras del flujo (bancos, secciones, SED…) no tienen un estudio de confiabilidad con y sin ellas.
SIN_CALIDAD_MEDIDA = 'la confiabilidad con la obra no se midió: la energía no suministrada que deja no se conoce'


def costo_calidad(ens_kwh: float | None, costo_ens_kwh: float | None) -> float | None:
    """072:RF-117: el costo anual de la calidad del servicio, la energía no suministrada (kWh/a) por su costo unitario.

    Sin la ENS de la spec 012 o sin el costo de la ENS del perfil no hay costo: ``None``, nunca 0, que haría de la
    alternativa que más energía deja sin servir la más barata.
    """
    ens, costo = finite_or_none(ens_kwh), finite_or_none(costo_ens_kwh)
    if ens is None or costo is None:
        return None
    return max(0.0, ens) * costo


def costo_anual(ci: float | None, coym: float | None, cp: float | None, *, tasa: float,
                vida: int, cc: float | None = None, motivo_sin_calidad: str | None = None) -> dict[str, Any]:
    """Costo anual = anualidad del CI + COyM + CP (art. 14.4); lo que falta queda dicho.

    072:RF-16 (H5, 2026-11-14): sin alguno de los tres, el costo anual queda vacío y ``falta`` dice cuál. Antes valía
    anualidad + lo que hubiera, y los formatos lo escribían como si estuviera completo.

    072:RF-117: con ``cc`` (:func:`costo_calidad`), la Norma Criterios y Metodología … del PIDE (prepublicada), Anexo,
    art. 5.3.2, suma también el costo de la calidad del servicio; ``partes`` dice cuánto y qué % del costo anual es de
    cada uno. Sin ``cc`` el costo anual se queda en los tres del art. 14.4 y ``calidad`` dice por qué; la calidad no
    vuelve incompleto el costo anual, porque solo las alternativas que cambian la confiabilidad tienen con qué medirla.
    """
    anualidad = ci * frc(tasa, vida) if ci is not None else None
    falta = [n for n, v in (('inversión', ci), ('COyM', coym), ('pérdidas', cp)) if v is None]
    total = anualidad + coym + cp + (cc or 0.0) if not falta else None
    partes: dict[str, dict[str, float | None]] = {}
    if total is not None:
        valores = {'anualidad': anualidad, 'coym': coym, 'cp': cp, **({'cc': cc} if cc is not None else {})}
        partes = {k: {'valor': v, 'pct': 100 * v / total if total else None} for k, v in valores.items()}
    return {'anualidad': anualidad, 'coym': coym, 'cp': cp, 'cc': cc,
            'costo_anual': total, 'completo': not falta, 'falta': falta, 'partes': partes,
            'calidad': None if cc is not None else (motivo_sin_calidad or MOTIVO_SIN_CALIDAD)}


def valor_kw_perdidas(plan: Mapping[str, Any], *, factor_carga: float | None,
                      precio_compra_kwh: float | None) -> float | None:
    """Lo que vale evitar 1 kW de pérdidas en la máxima, en valor presente de la vida útil.

    La energía perdida sale del factor de pérdidas de Buller y Woodrow (0,3·fc + 0,7·fc²)
    con el factor de carga del perfil, y se valora a su precio de compra. Sin factor de
    carga o sin precio no hay valor: no se inventa (RF-58e, 024:RF-70).
    """
    if factor_carga is None or precio_compra_kwh is None:
        return None
    return _valor_anual_kw_perdido(factor_carga, precio_compra_kwh) / frc(float(plan['tasa_regulada']), int(plan['vida_util_anios']))


def _valor_anual_kw_perdido(factor_carga: float, precio_compra_kwh: float) -> float:
    return 8760 * (0.3 * factor_carga + 0.7 * factor_carga ** 2) * precio_compra_kwh


def _entre_anios(medidas: Mapping[int, float], anio: int) -> float:
    """El valor de un año entre dos medidos, en línea recta; fuera de ellos, el más cercano."""
    anios = sorted(medidas)
    if anio <= anios[0]:
        return medidas[anios[0]]
    if anio >= anios[-1]:
        return medidas[anios[-1]]
    hasta = next(a for a in anios if a >= anio)
    desde = max(a for a in anios if a < anio)
    return medidas[desde] + (medidas[hasta] - medidas[desde]) * (anio - desde) / (hasta - desde)


def evaluar_con_y_sin(inversiones: Mapping[int, float], perdidas_sin: Mapping[int, float], perdidas_con: Mapping[int, float],
                      plan: Mapping[str, Any], *, factor_carga: float | None,
                      precio_compra_kwh: float | None) -> dict[str, Any]:
    """La cartera frente a no hacerla: lo que ahorra en pérdidas cada año, medido (072:RF-14).

    Es la evaluación del art. 14 con los dos casos del mismo año; DIgSILENT mide cada uno. El ahorro de
    pérdidas es el único beneficio que el flujo mide: la energía no servida y la calidad quedan fuera,
    así que un VAN negativo aquí no dice que la obra no se justifique. ``inversiones``: lo que se
    invierte cada año, porque una obra del año 08 no se paga en el año 00.
    """
    comunes = {a: v for a, v in perdidas_sin.items() if v is not None and perdidas_con.get(a) is not None}
    if not any(inversiones.values()):
        return {'hueco': 'sin costo de la cartera: falta el libro CAPEX o el costo oficial'}
    if not comunes:
        return {'hueco': 'faltan las pérdidas de «Con proyecto» en los años del estudio (072:RF-12)'}
    if factor_carga is None or precio_compra_kwh is None:
        return {'hueco': 'faltan el factor de carga o el precio de compra para valorar las pérdidas'}
    ahorro = {a: comunes[a] - float(perdidas_con[a]) for a in comunes}
    horizonte = int(plan['horizonte_anios'])
    valor = _valor_anual_kw_perdido(factor_carga, precio_compra_kwh)
    por_anio = {t: _entre_anios(ahorro, t) for t in range(1, horizonte + 1)}
    flujos = [-float(inversiones.get(0, 0.0))] + [por_anio[t] * valor - float(inversiones.get(t, 0.0))
                                                  for t in range(1, horizonte + 1)]
    avisos = []
    if max(ahorro) < horizonte:
        avisos.append(f'el ahorro del año {max(ahorro):02d} se mantiene hasta el {horizonte:02d}: no hay caso medido después')
    return {'ahorro_kw': por_anio, 'flujos': flujos, 'van': van(flujos, float(plan['tasa_regulada'])),
            'tir': tir(flujos), 'avisos': avisos}


def van(flujos: Sequence[float], tasa: float) -> float:
    """Valor actual neto de flujos anuales desde el año 0."""
    return sum(f / (1 + tasa) ** t for t, f in enumerate(flujos))


def tir(flujos: Sequence[float]) -> float | None:
    """Tasa interna de retorno por bisección; ``None`` si no cambia de signo."""
    lo, hi = -0.99, 10.0
    f_lo, f_hi = van(flujos, lo), van(flujos, hi)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = van(flujos, mid)
        if abs(f_mid) < 1e-9:
            return mid
        if f_lo * f_mid < 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def retorno(flujos: Sequence[float]) -> float | None:
    """Años hasta recuperar la inversión (flujo acumulado ≥ 0), con interpolación."""
    acumulado = 0.0
    for t, f in enumerate(flujos):
        anterior = acumulado
        acumulado += f
        if t > 0 and acumulado >= 0 > anterior:
            return t - 1 + (-anterior / f if f else 0)
    return None


# ------------------------------------------------------------------ flujo privado (RF-58c, d)
def ingreso_anual_kw(kw: float, tarifa: Mapping[str, Any], *, factor_carga: float,
                     fraccion_punta: float) -> float:
    """Lo que factura en un año 1 kW nuevo con la opción tarifaria dada (sin IGV).

    Energía: kW × factor de carga × 8760 h a su cargo (en MT3, punta y fuera de punta con
    ``fraccion_punta``). Potencia: generación y distribución, por mes.
    """
    energia = kw * factor_carga * 8760
    if 'energia_kwh' in tarifa:
        por_energia = energia * tarifa['energia_kwh']
    else:
        por_energia = energia * (fraccion_punta * tarifa['energia_punta_kwh']
                                 + (1 - fraccion_punta) * tarifa['energia_fuera_punta_kwh'])
    por_potencia = 12 * kw * (tarifa.get('potencia_generacion_kw_mes', 0.0)
                              + tarifa.get('potencia_distribucion_kw_mes', 0.0))
    return por_energia + por_potencia


def plan_en_moneda_de_trabajo(plan: Mapping[str, Any], *, moneda_trabajo: str | None,
                              tipo_cambio: float | None) -> tuple[dict[str, Any], list[str]]:
    """La planificación con las tarifas y el precio de compra en la moneda de trabajo (025:RF-67, RF-77; H4).

    El CAPEX va en la moneda de trabajo (``costos_en_moneda_de_trabajo``); las tarifas del pliego y el precio de
    compra, en la de ``tarifas.moneda`` (una distribuidora real: PEN). Si no coinciden, se dividen una vez por el tipo de
    cambio que escribe el operador (unidades de la moneda de las tarifas por una de la de trabajo, como en la
    escalera). Sin él no se supone 1: las tarifas y el precio de compra quedan fuera, la evaluación privada y el
    valor de las pérdidas no se calculan (024:RF-58e) y se dice. El plan de entrada no cambia.
    """
    out = dict(plan)
    out['moneda_trabajo'] = moneda_trabajo
    tarifas = dict(plan.get('tarifas') or {})
    de = tarifas.get('moneda')
    if not tarifas or not de or not moneda_trabajo or de == moneda_trabajo:
        return out, []
    if not tipo_cambio or float(tipo_cambio) <= 0:
        out['tarifas'] = {'moneda': de}
        out['precio_compra_kwh'] = None
        return out, [f'las tarifas y el precio de compra están en {de} y el CAPEX en {moneda_trabajo}: sin el tipo '
                     f'de cambio ({de} por {moneda_trabajo}) no se hacen la evaluación privada ni el valor de las '
                     'pérdidas']
    tc = float(tipo_cambio)
    out['tarifas'] = {k: ({c: (v / tc if isinstance(v, (int, float)) and not isinstance(v, bool) else v)
                           for c, v in opcion.items()} if isinstance(opcion, Mapping) else opcion)
                      for k, opcion in tarifas.items()}
    out['tarifas'].update(moneda=moneda_trabajo, moneda_del_pliego=de, tipo_cambio_aplicado=tc)
    if plan.get('precio_compra_kwh') is not None:
        out['precio_compra_kwh'] = float(plan['precio_compra_kwh']) / tc
    return out, []


@dataclass
class Evaluacion:
    ci: float | None
    regulada: dict[str, Any]
    privada: dict[str, Any] | None
    indicadores: dict[str, float | None]
    avisos: list[str] = field(default_factory=list)
    #: 025:RF-68 (H4 y H5): la evaluación privada no se hizo porque las tarifas están en otra moneda sin tipo de cambio.
    sin_tipo_de_cambio: bool = False


def evaluar(ci: float | None, *, kw_nuevos: float, usuarios: int, km: float, coym_anual: float | None,
            cp_anual: float | None, plan: Mapping[str, Any], factor_carga: float | None,
            precio_compra_kwh: float | None, opcion: str, fraccion_punta: float = 5 / 24,
            crecimiento: float = 0.0, cc_anual: float | None = None, beneficio_anual: float | None = None,
            motivo_sin_calidad: str | None = None) -> Evaluacion:
    """Evaluación regulada (art. 14) y privada (flujo de 20 años) de una alternativa.

    072:RF-16 (H5, 2026-11-14): ``ci`` None es una obra sin costo, no una gratuita: anualidad, indicadores y
    evaluación privada quedan vacíos. Un costo que falta (COyM o CP) no se toma por 0 sin decirlo: el costo anual y el
    valor actual de los costos quedan vacíos, y el flujo privado lleva ``completo`` y ``falta``.

    072:RF-117: ``cc_anual`` es el costo de la calidad del servicio que deja la alternativa (:func:`costo_calidad`); entra
    en el costo anual y en el valor actual de los costos. ``motivo_sin_calidad`` dice por qué falta.

    072:RF-116, RF-119: ``beneficio_anual`` es lo que la alternativa evita o ahorra al año (la ENS evitada valorizada, o
    el beneficio que declara la empresa). Con él, la regulada lleva la VAN de ese beneficio neto del COyM a la tasa
    regulada, su TIR y su beneficio/costo: la medida con que se evalúan las alternativas que no venden energía nueva.
    """
    avisos = []
    vida, tasa_r = int(plan['vida_util_anios']), float(plan['tasa_regulada'])
    horizonte = int(plan['horizonte_anios'])
    regulada = costo_anual(ci, coym_anual, cp_anual, tasa=tasa_r, vida=vida, cc=cc_anual,
                           motivo_sin_calidad=motivo_sin_calidad)
    regulada['van_costos'] = (van([-ci] + [-coym_anual - cp_anual - (cc_anual or 0.0)] * horizonte, tasa_r)
                              if regulada['completo'] else None)
    regulada.update(beneficio_anual=beneficio_anual, van_beneficio=None, tir_beneficio=None, beneficio_costo=None)
    if beneficio_anual is not None and ci:
        flujos_b = [-ci] + [beneficio_anual - (coym_anual or 0.0)] * horizonte
        van_b = van(flujos_b, tasa_r)
        regulada.update(van_beneficio=van_b, tir_beneficio=tir(flujos_b), beneficio_costo=(van_b + ci) / ci)
        if coym_anual is None:
            avisos.append('VAN del beneficio sin COyM: queda por encima de la real')
    if ci is None:
        avisos.append('sin costo: falta el libro CAPEX o el costo oficial de esta alternativa')
    elif not regulada['completo']:
        avisos.append(f"costo anual incompleto, sin {' ni '.join(regulada['falta'])}: el perfil o el flujo no lo dan")
    energia_anual = kw_nuevos * (factor_carga or 0) * 8760
    conocido = ci is not None
    indicadores = {
        'costo_kw': ci / kw_nuevos if conocido and kw_nuevos else None,
        'costo_kwh': ci / energia_anual if conocido and energia_anual else None,
        'costo_usuario': ci / usuarios if conocido and usuarios else None,
        'costo_km': ci / km if conocido and km else None,
    }
    moneda_tarifas, moneda_trabajo = (plan.get('tarifas') or {}).get('moneda'), plan.get('moneda_trabajo')
    if moneda_tarifas and moneda_trabajo and moneda_tarifas != moneda_trabajo:
        # 025:RF-77 (H4): ingresos en una moneda menos inversión en otra no es una VAN.
        avisos.append(f'evaluación privada sin hacer: las tarifas están en {moneda_tarifas} y el CAPEX en '
                      f'{moneda_trabajo} (plan_en_moneda_de_trabajo)')
        return Evaluacion(ci, regulada, None, indicadores, avisos, sin_tipo_de_cambio=True)
    if ci is None:
        return Evaluacion(ci, regulada, None, indicadores, avisos)
    tarifa = (plan.get('tarifas') or {}).get(opcion)
    tasa_p = plan.get('tasa_privada')
    if tarifa is None or tasa_p is None or factor_carga is None or precio_compra_kwh is None:
        avisos.append('evaluación privada sin hacer: faltan tarifa, tasa privada, factor de carga '
                      'o precio de compra')
        return Evaluacion(ci, regulada, None, indicadores, avisos)
    flujos = [-ci]
    for t in range(1, horizonte + 1):
        kw = kw_nuevos * (1 + crecimiento) ** t
        ingresos = ingreso_anual_kw(kw, tarifa, factor_carga=factor_carga, fraccion_punta=fraccion_punta)
        compra = kw * factor_carga * 8760 * precio_compra_kwh
        flujos.append(ingresos - compra - (coym_anual or 0) - (cp_anual or 0))
    # 072:RF-16 (H5): el flujo sin COyM o sin CP no se presenta como completo. La cifra se conserva porque los costos
    # que faltan solo la bajarían: una VAN negativa sin ellos también lo es con ellos.
    falta = [n for n, v in (('COyM', coym_anual), ('pérdidas', cp_anual)) if v is None]
    if falta:
        avisos.append(f"flujo privado sin {' ni '.join(falta)}: la VAN y la TIR quedan por encima de las reales")
    beneficios = sum(f / (1 + tasa_p) ** t for t, f in enumerate(flujos) if t > 0)
    privada = {'van': van(flujos, float(tasa_p)), 'tir': tir(flujos), 'retorno_anios': retorno(flujos),
               'beneficio_costo': beneficios / ci if ci else None, 'flujos': flujos,
               'completo': not falta, 'falta': falta}
    # 072:RF-141: la VAN del art. 14.4 se descuenta a la tasa del art. 79 de la LCE (la regulada), no a la privada; el
    # Formato N° 09 lleva esta, y la privada queda como lectura de la empresa.
    regulada['van_tasa_regulada'] = van(flujos, tasa_r)
    regulada['tir'] = privada['tir']
    return Evaluacion(ci, regulada, privada, indicadores, avisos)


# ------------------------------------------------------------------ art. 15 (RF-33, RF-34)
@dataclass
class Candidata:
    codigo: str
    alternativa: str
    problema: str
    cumple_norma: bool
    evaluacion: Evaluacion
    criterios: dict[str, float] = field(default_factory=dict)   # 0 a 1, del art. 15.3
    puntaje: float = 0.0
    sobredimensionada: bool = False
    descartada: str | None = None
    #: 072:RF-146: indicadores por encima de los de proyectos ejecutados de su tipo (art. 14.3): fuera por costo elevado.
    costo_elevado: str | None = None

    @property
    def rubro(self) -> str:
        return RUBRO_DE_ALTERNATIVA.get(self.alternativa, 'ampliacion_reforzamiento')

    @property
    def nueva_demanda(self) -> bool:
        """072:RF-115: atiende demanda que crece (nuevos suministros y los reforzamientos que causan)."""
        return bool(self.criterios.get('crecimiento_demanda'))


INDICADORES = ('costo_kw', 'costo_kwh', 'costo_usuario', 'costo_km')


def priorizar(candidatas: Sequence[Candidata], pesos: Mapping[str, float]) -> list[Candidata]:
    """Orden del art. 15 (RF-33, RF-34, RF-58b).

    1. Fuera: las que no cumplen la norma y las de rentabilidad no aceptable (VAN privado
       negativo cuando lo hay).
    2. Puntaje: por cada indicador de costo, el menor de todas entre el suyo (1 para la más
       barata); más los criterios del art. 15.3 por sus pesos. Mayor puntaje, antes.
    3. Para un mismo problema, las que cumplen con mayor costo que la elegida quedan
       marcadas como sobredimensionadas.
    4. 072:RF-16 (H5, 2026-11-14): una sin costo no se compara con las que lo tienen. Antes valía 0 y ganaba el
       desempate como la más barata; ahora va tras todas las que tienen costo, ordenada por sus criterios, con su
       aviso, y nunca deja sobredimensionada a otra.
    """
    validas = []
    for c in candidatas:
        if not c.cumple_norma:
            c.descartada = 'no cumple la norma'
        elif c.costo_elevado:
            c.descartada = c.costo_elevado
        elif (c.rubro == 'ampliacion_reforzamiento' and c.evaluacion.privada is not None
              and c.evaluacion.privada['van'] < 0):
            # Solo la ampliación se paga con la energía que vende; el mejoramiento se
            # justifica por la calidad que exige la norma (art. 12.4 b).
            c.descartada = 'rentabilidad no aceptable (VAN privado negativo)'
        elif (c.rubro == 'innovacion_eficiencia'
              and (van_b := (c.evaluacion.regulada or {}).get('van_beneficio')) is not None and van_b < 0):
            # 072:RF-119: un proyecto de ahorro o innovación solo se justifica por su beneficio; si no lo paga, no es
            # factible económicamente (art. 15). La calidad y la seguridad, en cambio, las exige la norma.
            c.descartada = 'rentabilidad no aceptable (VAN de su beneficio negativo)'
        else:
            validas.append(c)
    minimos = {i: min((v for c in validas if (v := c.evaluacion.indicadores.get(i))), default=None)
               for i in INDICADORES}
    for c in validas:
        p = 0.0
        for i, m in minimos.items():
            v = c.evaluacion.indicadores.get(i)
            if m and v:
                p += m / v
        p += sum(float(pesos.get(k, 0)) * float(v) for k, v in c.criterios.items())
        c.puntaje = p
    sin_costo = [c for c in validas if c.evaluacion.ci is None]
    for c in sin_costo:
        c.evaluacion.avisos.append('sin costo: se prioriza tras las obras que lo tienen (art. 15)')
    # 072:RF-115: en primera instancia, los problemas de nueva demanda (Norma del PIDE, prepublicada, Anexo, art. 5.4).
    # Por problema, no por candidata: dentro de un mismo problema sigue ganando la de menor costo (el banco antes que el
    # cambio de sección, aunque la sección cuente como ampliación).
    nuevos = {c.problema for c in validas if c.nueva_demanda}
    orden = (sorted((c for c in validas if c.evaluacion.ci is not None),
                    key=lambda c: (c.problema not in nuevos, -c.puntaje, c.evaluacion.ci, c.codigo))
             + sorted(sin_costo, key=lambda c: (c.problema not in nuevos, -c.puntaje, c.codigo)))
    elegida: dict[str, Candidata] = {}
    for c in orden:
        if c.problema not in elegida:
            elegida[c.problema] = c
        elif (c.evaluacion.ci is not None and elegida[c.problema].evaluacion.ci is not None
              and c.evaluacion.ci > elegida[c.problema].evaluacion.ci):
            c.sobredimensionada = True
    return orden + [c for c in candidatas if c.descartada]


# ------------------------------------------------------------------ base normativa del ranking (072:RF-47)
#: El acto cuyos criterios y metodología sigue el ranking (art. 14 y 15 del proyecto que prepublica).
ACTO_CRITERIOS_PIDE = 'RM 428-2017-MEM/DM'
#: La regla del registro que dice qué es ese acto (hoy, un proyecto prepublicado para comentarios).
REGLA_CRITERIOS_PIDE = 'vinculo.pide.criterios_en_consulta'
LEYENDA_PREPUBLICADA = 'criterio de una norma prepublicada (sin vigencia comprobada)'
LEYENDA_HEURISTICO = 'heurístico, no conforme'
#: El artículo de la metodología de cada indicador y de cada criterio del ranking.
ARTICULO_DE_INDICADOR = 'art. 15.2 (indicadores de costo de las alternativas factibles)'
ARTICULO_DE_CRITERIO = 'art. 15.3 (criterios de priorización, con los pesos del perfil)'


def _dia_siguiente(fecha: str) -> str:
    return (date.fromisoformat(fecha[:10]) + timedelta(days=1)).isoformat()


def traza_normativa_pide(registro: RegistroNormativo | None, fecha: str | None = None, *,
                         acto: str = ACTO_CRITERIOS_PIDE) -> dict[str, Any]:
    """072:RF-47: la norma del ranking del PIDE con su estado legal, leída del registro normativo.

    Vigente solo si el registro la da ``vigente_comprobada`` o ``modificada``, no es solo de referencia y ``fecha`` cae
    en su vigencia. La vigencia sale del texto de la norma (``vigencia_desde`` y ``vigencia_hasta``, su cláusula); solo si
    calla, del día siguiente de su publicación (art. 109 de la Constitución). Una norma ``prepublicada`` da
    :data:`LEYENDA_PREPUBLICADA`; ``no_verificada``, ``derogada``, fuera de vigencia, ausente del registro o sin
    registro, :data:`LEYENDA_HEURISTICO`, siempre con su motivo. Nunca cambia un número del ranking.
    """
    traza: dict[str, Any] = {'acto': acto, 'titulo': '', 'estado': 'no_verificada', 'vigente': False,
                             'condicion': 'heuristico', 'leyenda': LEYENDA_HEURISTICO, 'motivo': '', 'cita': acto,
                             'vigencia_desde': '', 'vigencia_hasta': '', 'vigencia_motivo': '', 'sha256': '',
                             'fecha_consulta': fecha or ''}
    if registro is None:
        traza['motivo'] = 'sin registro normativo consultado: el estado legal de la norma no se comprobó'
        return traza
    try:
        norma = registro.norma(acto)
    except RegistroError as exc:
        traza['motivo'] = f'{exc}: el estado legal de la norma no se comprobó'
        return traza
    regla = next((r for r in norma.reglas if r.clave == REGLA_CRITERIOS_PIDE), norma.reglas[0] if norma.reglas else None)
    cita = acto
    if regla is not None:
        cita = ', '.join(x for x in (acto, regla.articulo_o_anexo, f'pág. {regla.pagina}' if regla.pagina else '') if x)
    estado = norma.estado_juridico
    desde, hasta = norma.vigencia_desde, norma.vigencia_hasta
    if estado == 'prepublicada':
        vigencia_motivo = 'un proyecto prepublicado no entra en vigencia'
    elif desde:
        vigencia_motivo = 'cláusula de vigencia de la norma'
    elif norma.fecha_publicacion and estado in ('vigente_comprobada', 'modificada'):
        desde = _dia_siguiente(norma.fecha_publicacion)
        vigencia_motivo = ('la norma calla su vigencia: rige desde el día siguiente de su publicación '
                           '(art. 109 de la Constitución)')
    else:
        vigencia_motivo = 'sin cláusula de vigencia ni fecha de publicación en el registro'
    dia = str(fecha)[:10] if fecha else None
    en_vigencia = dia is None or ((not desde or desde <= dia) and (not hasta or dia <= hasta))
    # Como Norma.obligatoria_en (107:RF-8): la modificada obliga solo con su vigencia declarada.
    vigente = (not norma.solo_referencia and en_vigencia
               and (estado == 'vigente_comprobada' or (estado == 'modificada' and bool(desde))))
    traza.update(titulo=norma.titulo, estado=estado, vigente=vigente, cita=cita, vigencia_desde=desde,
                 vigencia_hasta=hasta, vigencia_motivo=vigencia_motivo, sha256=norma.sha256)
    if vigente:
        traza.update(condicion='conforme', leyenda=f'criterio de una norma vigente ({estado})',
                     motivo=f'{acto} figura «{estado}» en el registro normativo, en vigencia'
                            + (f' el {dia}' if dia else ''))
    elif estado == 'prepublicada':
        explicacion = regla.interpretacion if regla is not None and regla.interpretacion else norma.nota
        traza.update(condicion='prepublicada', leyenda=LEYENDA_PREPUBLICADA,
                     motivo=f'{acto} figura «prepublicada» en el registro normativo'
                            + (f': {explicacion}' if explicacion else ''))
    else:
        if norma.solo_referencia:
            por = f'es solo de referencia ({norma.solo_referencia})'
        elif estado in ('vigente_comprobada', 'modificada'):
            por = (f'figura «{estado}» pero ' + (f'el {dia} ' if dia else '')
                   + f'está fuera de su vigencia ({vigencia_motivo})')
        else:
            por = f'figura «{estado}» en el registro normativo'
        traza.update(condicion='heuristico', leyenda=LEYENDA_HEURISTICO, motivo=f'{acto} {por}')
    return traza


def criterios_con_su_norma(traza: Mapping[str, Any], pesos: Mapping[str, float]) -> list[dict[str, Any]]:
    """072:RF-47: cada indicador (art. 15.2) y cada criterio con su peso (art. 15.3) del ranking, con la norma, su estado
    legal y su leyenda; ninguno sale como vigente si su norma no lo está."""
    comun = {'norma': traza['acto'], 'estado': traza['estado'], 'vigente': bool(traza['vigente']),
             'leyenda': traza['leyenda'], 'motivo': traza['motivo']}
    filas = [{'criterio': i, 'articulo': ARTICULO_DE_INDICADOR, 'peso': None, **comun} for i in INDICADORES]
    claves = list(pesos) + [k for k in CRITERIOS_DEL_RANKING if k not in pesos]
    filas += [{'criterio': k, 'articulo': ARTICULO_DE_CRITERIO, 'peso': pesos.get(k), **comun} for k in claves]
    return filas


#: Los criterios del art. 15.3 que puntúa la propuesta, aunque el perfil no les dé peso.
CRITERIOS_DEL_RANKING = ('subsanacion_calidad', 'crecimiento_demanda')


# ------------------------------------------------------------------ propuesta (RF-45 a RF-47)
#: Causas de calidad del art. 15.3 («subsanación de deficiencias por calidad de producto»).
CAUSAS_DE_CALIDAD = ('caida_de_tension', 'factor_de_potencia', 'sobretension')


def con_y_sin_de_las_aplicadas(obras: Iterable[Mapping[str, Any]], anios: Iterable[Mapping[str, Any]],
                               plan: Mapping[str, Any], *, factor_carga: float | None,
                               precio_compra_kwh: float | None) -> dict[str, Any]:
    """Con y sin proyecto de lo que está en «Con proyecto»: solo las obras aplicadas (072:RF-14).

    Una cartera de diez obras con dos construidas compararía el costo de diez con el ahorro de dos.
    """
    inversiones: dict[int, float] = {}
    for o in obras:
        if o.get('variacion_autonoma'):
            if not o.get('ci'):
                # 072:RF-16 (H5): una obra aplicada sin costo no vale 0; la cartera sin ella sería otra cartera.
                return {'hueco': f"sin costo de la obra aplicada {o.get('codigo') or o['variacion_autonoma']}: falta "
                                 'el libro CAPEX o el costo oficial'}
            inversiones[int(o['anio'])] = inversiones.get(int(o['anio']), 0.0) + float(o['ci'])
    anios = list(anios)
    return evaluar_con_y_sin(inversiones, {a['anio']: a.get('perdidas_kw') for a in anios},
                             {a['anio']: (a.get('con_proyecto') or {}).get('perdidas_kw') for a in anios}, plan,
                             factor_carga=factor_carga, precio_compra_kwh=precio_compra_kwh)


def _problemas_por_anio(informe: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Cada problema con el primer año en que aparece en DIgSILENT (RF-51, RF-53)."""
    primero: dict[tuple, dict] = {}
    for fila in sorted(informe.get('anios') or [], key=lambda a: a['anio']):
        for p in fila.get('problemas') or []:
            clave = (p.get('causa'), p.get('elemento'))
            if clave not in primero:
                primero[clave] = {**p, 'anio': fila['anio']}
    return list(primero.values())


def _valle_de_la_obra(de_alimentador: Mapping[str, Any] | None, alternativa: str) -> dict[str, Any]:
    """Lo que el valle dice de una obra (073:RF-29, RF-31, RF-40): bancos y proyectos. ``modulos`` y la
    tensión de arriba son del banco; las demás, de ``por_alternativa``, medida por quien la evalúa."""
    d = de_alimentador or {}
    if alternativa != 'bancos':
        otra = (d.get('por_alternativa') or {}).get(alternativa) or {}
        return {'comprobado': otra.get('valle') is not None, 'modulos_admisibles': None, 'texto': frase_valle(otra)}
    return {'comprobado': bool(d.get('comprobado')), 'modulos_admisibles': d.get('modulos'), 'texto': frase_valle(d)}


def _obra_011(alternativa: str, alimentador: str | None, elemento: str, kv: float | None,
              bancos_kvar: Mapping[float, float] | None) -> tuple[dict | None, str | None]:
    """La obra de la spec 011 que construye la alternativa, o el motivo de no tenerla."""
    if not alimentador:
        return None, 'no se sabe el alimentador del problema'
    if alternativa == 'bancos':
        if kv is None or not bancos_kvar:
            return None, 'falta el tamaño de banco por tensión en el perfil'
        kvar = min(bancos_kvar.items(), key=lambda x: abs(x[0] - kv))[1]
        return {'clase': 'condensador', 'alimentador': alimentador, 'barra': elemento,
                'q_kvar': kvar, 'escalones': 1, 'casos': ['Con proyecto']}, None
    if alternativa == 'nueva_terna':
        return {'clase': 'terna', 'alimentador': alimentador,
                'tramos': [elemento.removesuffix('.ElmLne')], 'casos': ['Con proyecto']}, None
    return None, (f'«{alternativa}» necesita elegir un tipo de la biblioteca o un diseño: queda '
                  'propuesta para el operador')


#: 072:RF-114: por qué un rubro del art. 12.4 queda sin obras. Los rubros c) a e) no los genera el diagnóstico de flujo:
#: dependen de datos de estado y antigüedad, de la confiabilidad en contingencia o de lo que proponga la empresa.
MOTIVO_RUBRO_VACIO = {
    'ampliacion_reforzamiento': 'el diagnóstico no dejó falta de capacidad ni demanda nueva que atender',
    'mejoramiento': 'el diagnóstico no dejó problemas de calidad de producto, de suministro ni de pérdidas',
    'remodelacion': 'sin datos de antigüedad ni de estado de las instalaciones para proponerla',
    'innovacion_eficiencia': 'sin proyectos propuestos por la empresa',
    'seguridad': 'sin alternativas de seguridad eléctrica ni de seguridad de suministro en el diagnóstico',
}


def resumen_por_rubro(obras: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """072:RF-114: por cada rubro del art. 12.4 de la Norma del PIDE (prepublicada, Anexo), que agrupa lo del art. 5.4,
    cuántas obras propone el PIDE y su inversión (las descartadas no cuentan); un rubro vacío lleva su motivo.

    Usuario (2026-12-08): «para el PIDE consideraste del anexo 1 del artículo 5.4 todo lo que debe considerar». El
    conversor solo proponía ampliación y reforzamiento y mejoramiento, y los otros tres rubros no se veían."""
    from .pide import RUBROS
    lista = [o for o in obras if not o.get('descartada')]
    salida = []
    for rubro in RUBROS:
        suyas = [o for o in lista if o.get('rubro') == rubro]
        costos = [o['ci'] for o in suyas if o.get('ci') is not None]
        salida.append({'rubro': rubro, 'obras': len(suyas),
                       'nueva_demanda': sum(1 for o in suyas if o.get('demanda') == 'nueva'),
                       'inversion': sum(costos) if costos else None,
                       'sin_costo': len(suyas) - len(costos),
                       'motivo': None if suyas else MOTIVO_RUBRO_VACIO.get(rubro, 'sin obras')})
    return salida


#: Causas de los rubros b) y e) que subsanan la calidad o la seguridad de suministro (art. 15.3).
CAUSAS_DE_SUMINISTRO = ('calidad_de_suministro', 'carga_sin_atender_en_contingencia')
#: Lo que dice la obra que no construye una obra de la spec 011: se diseña con el operador o la propone la empresa.
_SIN_OBRA_011 = {
    'remodelacion': 'la remodelación se diseña sobre la instalación existente: queda propuesta para el operador',
    'seguridad_electrica': 'la obra de seguridad se diseña con el levantamiento de campo: queda propuesta para el operador',
    'enlace_alimentadores': 'el enlace se maniobra en su punto de maniobra: queda propuesto para el operador',
}


def _perdidas_de(obra: Mapping[str, Any], plan: Mapping[str, Any], anios: Sequence[Mapping[str, Any]],
                 medidas: Mapping[str, Mapping[str, Any]] | None, factor_carga: float | None,
                 precio_compra_kwh: float | None) -> dict[str, Any]:
    """072:RF-140: las pérdidas con la alternativa y su costo de energía y de potencia, con su origen o su motivo."""
    kw, origen = perdidas_con_la_obra(obra, anios, medidas)
    cp = costo_de_perdidas(kw, factor_carga=factor_carga, precio_energia_kwh=precio_compra_kwh,
                           precio_potencia_kw_mes=finite_or_none(plan.get('precio_potencia_kw_mes')))
    return {**cp, 'kw': kw, 'origen': origen if kw is not None else None,
            'motivo': cp['motivo'] if kw is not None else origen}


def _costo_elevado(c: Candidata, plan: Mapping[str, Any]) -> None:
    """072:RF-146: la evaluación económica inicial (art. 11.6 b, 14.3) frente a los proyectos ejecutados del perfil."""
    comp = comparar_con_ejecutados(c.alternativa, c.evaluacion.indicadores, plan.get('indicadores_ejecutados'),
                                   plan.get('tolerancia_indicadores_pct'))
    if comp['excede']:
        c.costo_elevado = 'elevados costos frente a proyectos ejecutados (art. 14.3): ' + ', '.join(
            f"{e['indicador']} {e['valor']:,.2f} > {e['referencia']:,.2f}" for e in comp['excede'])


def _otros_rubros(n: int, candidatas: list[Candidata], filas_obra: list[dict[str, Any]], avisos: list[str],
                  plan: Mapping[str, Any], *, costos: Mapping[str, Mapping[str, Any]],
                  confiabilidad: Mapping[str, Mapping[str, Any]] | None,
                  contingencias: Sequence[Mapping[str, Any]] | None,
                  instalaciones: Sequence[Mapping[str, Any]] | None,
                  propuestas_empresa: Sequence[Mapping[str, Any]] | None, anio_00: int | None,
                  coym_pct_anual: float | None, factor_carga: float | None, precio_compra_kwh: float | None,
                  usuarios_por_alimentador: Mapping[str, int] | None, anios_inf: Sequence[Mapping[str, Any]] = (),
                  perdidas_medidas: Mapping[str, Mapping[str, Any]] | None = None,
                  habilitaciones: Sequence[Mapping[str, Any]] | None = None
                  ) -> tuple[int, list[dict[str, Any]]]:
    """072:RF-116 a RF-119: las alternativas de los rubros que el flujo no genera, evaluadas como las demás.

    Las de suministro llevan como beneficio la ENS que evitan y como costo de calidad la que dejan, las dos al costo de
    la ENS del perfil (``costo_ens_kwh``); las de la empresa, su beneficio declarado; la remodelación y la seguridad
    eléctrica, solo su costo. Todas van en el primer año del PIDE salvo la que trae el suyo. Devuelve el último número de
    obra y las instalaciones sin dato de estado.
    """
    from .pide_rubros import (
        TIPOS_DE_LA_EMPRESA,
        alternativas_de_remodelacion,
        alternativas_de_suministro,
        propuestas_de_la_empresa,
    )

    primer = min(plan.get('anios_pide') or [4])
    costo_ens = finite_or_none(plan.get('costo_ens_kwh'))
    conf = dict(confiabilidad or {})
    otras, av = alternativas_de_suministro(conf, contingencias, tolerancia=plan.get('tolerancia_calidad_suministro'))
    avisos += av
    sin_dato: list[dict[str, Any]] = []
    if instalaciones is not None:
        remodelar, sin_dato, av = alternativas_de_remodelacion(
            instalaciones, anio_00=anio_00, vida_util_anios=int(plan['vida_util_anios']),
            horizonte=int(plan['horizonte_anios']), primer_anio=primer)
        otras += remodelar
        avisos += av
    empresa, av = propuestas_de_la_empresa(propuestas_empresa, primer_anio=primer)
    otras += empresa
    avisos += av
    # 072:RF-167: las instalaciones nuevas para habilitaciones urbanas y usuarios no atendidos (art. 12.4 a), deducidas
    # del crecimiento de las altas de la red cargada (``pide_datos_empresa.habilitaciones_urbanas``).
    otras += [dict(h) for h in habilitaciones or ()]
    for a in otras:
        n += 1
        codigo = f'AL{n:02d}'
        alt, alim = a['alternativa'], a.get('alimentador')
        if alt in TIPOS_DE_LA_EMPRESA:
            ci, denominacion = a['ci'], a['nombre']
            coym = a.get('coym_anual')
        else:
            costo = costos.get(alt) or {}
            ci = float(costo['costo_unitario']) if costo.get('costo_unitario') else None
            denominacion, coym = costo.get('denominacion'), None
        if coym is None and coym_pct_anual is not None and ci:
            coym = ci * float(coym_pct_anual) / 100
        beneficio = cc = None
        motivo_calidad = SIN_CALIDAD_MEDIDA
        if alt in TIPOS_DE_LA_EMPRESA:
            beneficio = a['beneficio_anual']
        elif a['causa'] in CAUSAS_DE_SUMINISTRO:
            ens_sin = a.get('ens_kwh')
            if ens_sin is None:
                ens_sin = finite_or_none((conf.get(alim) or {}).get('ens_kwh'))
            evitada = a.get('ens_evitada_kwh')
            if costo_ens is None:
                motivo_calidad = 'el perfil no da el costo de la energía no suministrada'
            elif evitada is None:
                motivo_calidad = a.get('motivo_sin_ens') or 'no se conoce la ENS que evita'
            else:
                beneficio = costo_calidad(evitada, costo_ens)
                if ens_sin is None:
                    motivo_calidad = 'la confiabilidad no dio la ENS del alimentador'
                else:
                    cc = costo_calidad(ens_sin - evitada, costo_ens)
        usuarios = a.get('usuarios') or (usuarios_por_alimentador or {}).get(alim)
        # 072:RF-140: las que no cambian el flujo pierden lo del alimentador sin obra; las demás, solo si se midió.
        perd = _perdidas_de({**a, 'anio': int(a.get('anio', primer))}, plan, anios_inf, perdidas_medidas,
                            factor_carga, precio_compra_kwh)
        # 072:RF-167: una habilitación urbana trae la demanda nueva que atiende; las demás alternativas de estos rubros no.
        kw_nuevos = float(a.get('kw_nuevos') or 0.0)
        energia = kw_nuevos * factor_carga * 8760 if kw_nuevos and factor_carga else None
        ev = evaluar(ci, kw_nuevos=kw_nuevos, usuarios=usuarios or 0, km=a.get('km') or 0, coym_anual=coym,
                     cp_anual=perd['cp'],
                     plan=plan, factor_carga=factor_carga, precio_compra_kwh=precio_compra_kwh,
                     opcion=str(plan.get('opcion_tarifaria_mt') or 'MT3'), cc_anual=cc, beneficio_anual=beneficio,
                     motivo_sin_calidad=motivo_calidad)
        # 072:RF-148: los seis criterios del art. 15.3; la calidad de suministro también subsana la calidad (como antes).
        criterios = criterios_de({**a, 'kw_nuevos': kw_nuevos, 'energia_kwh': energia})
        criterios['subsanacion_calidad'] = max(criterios['subsanacion_calidad'], criterios['calidad_suministro'])
        c = Candidata(codigo, alt, f"{alim}:{a['causa']}:{a['elemento']}", True, ev, criterios)
        _costo_elevado(c, plan)
        candidatas.append(c)
        filas_obra.append({'codigo': codigo, 'anio': int(a.get('anio', primer)), 'alternativa': alt,
                           'rubro': a['rubro'], 'caracter': a['caracter'], 'alimentador': alim,
                           'elemento': a['elemento'], 'causa': a['causa'], 'problemas': a['problemas'][:20],
                           'denominacion': denominacion, 'ci': ci, 'kw_nuevos': kw_nuevos, 'energia_kwh': energia,
                           'usuarios': usuarios, 'km': a.get('km'), 'ens_kwh': a.get('ens_kwh'),
                           'ens_evitada_kwh': a.get('ens_evitada_kwh'), 'motivo': a.get('motivo'),
                           'kva_sed': a.get('kva_sed'), 'km_bt': a.get('km_bt'), 'perdidas': perd,
                           'codigo_empresa': a.get('codigo_empresa'), 'obra_011': None,
                           **({'deducido': True} if a.get('deducido') else {}),
                           'motivo_sin_obra': a.get('motivo_sin_obra') or _SIN_OBRA_011.get(
                               alt, 'la propone la empresa: se ejecuta con su diseño' if alt in TIPOS_DE_LA_EMPRESA
                               else 'el equipo se ubica con la optimización de la confiabilidad: queda propuesto para '
                                    'el operador'),
                           'candidata': c,
                           # El valle comprueba la tensión con bancos y obras de flujo; estas no la cambian.
                           'valle': {'comprobado': None, 'modulos_admisibles': None,
                                     'texto': 'no aplica: la obra no cambia la tensión'}})
    return n, sin_dato


def propuesta_pide(informe: Mapping[str, Any], plan: Mapping[str, Any], *,
                   costos: Mapping[str, Mapping[str, Any]], bancos_kvar: Mapping[float, float] | None,
                   factor_carga: float | None = None, precio_compra_kwh: float | None = None,
                   valle: Mapping[str, Mapping[str, Any]] | None = None,
                   coym_pct_anual: float | None = None, registro: RegistroNormativo | None = None,
                   fecha_norma: str | None = None, vinculantes: Sequence[Any] = (),
                   anio_00: int | None = None, confiabilidad: Mapping[str, Mapping[str, Any]] | None = None,
                   contingencias: Sequence[Mapping[str, Any]] | None = None,
                   instalaciones: Sequence[Mapping[str, Any]] | None = None,
                   propuestas_empresa: Sequence[Mapping[str, Any]] | None = None,
                   usuarios_por_alimentador: Mapping[str, int] | None = None,
                   perdidas_medidas: Mapping[str, Mapping[str, Any]] | None = None,
                   sistema_de: Mapping[str, str] | None = None,
                   densidad: Mapping[str, Any] | None = None,
                   habilitaciones: Sequence[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Del diagnóstico año a año a las obras priorizadas, con su evaluación (RF-45, RF-52,
    RF-57 a RF-59), su obra de la spec 011 si se puede construir sola (RF-47) y las filas
    de los formatos (RF-63).

    073:RF-28, RF-29, RF-40: ``valle``, por alimentador, ``comprobado``, ``modulos`` y su tensión, y
    ``por_alternativa`` para las obras que no son bancos. El módulo que se propone sigue siendo uno,
    y nunca más de los que admite; sin dato, «no comprobado en valle». Una obra que se midió y no
    cumple en valle queda descartada.

    072:RF-22: ``coym_pct_anual`` es el COyM del perfil en % de la inversión, el mismo dato que usa la
    escalera (025:RF-53). Antes se pasaba siempre None y F10 a F12 salían sin COyM aunque el perfil lo
    diera; sin inversión conocida, el COyM tampoco se conoce y queda vacío.

    072:RF-47: ``registro`` es el registro normativo (lo carga quien llama, como en el PIT) y ``fecha_norma`` el día en
    que se juzga la vigencia. La propuesta lleva ``normativa`` (:func:`traza_normativa_pide` con sus ``criterios``) y
    cada obra su ``normativa`` resumida; sin registro, el ranking es heurístico y lo dice. Ningún número cambia.

    072:RF-81 a RF-83: ``vinculantes`` son las obras de la cartera del PIDE aprobado vigente (``ObraCartera``, de
    ``antecedentes.obras_vinculantes``) y ``anio_00`` el año 00 del estudio. Entran en su año, con su código y su costo,
    sin candidata en la priorización; la obra que propondría el conversor para un alimentador que ya cubren, en ese año
    o después y para la misma causa, no se propone y se dice cuál la cubre.

    072:RF-116 a RF-119 (:func:`_otros_rubros`): ``confiabilidad`` (filas de la spec 012 por alimentador) y
    ``contingencias`` dan la calidad y la seguridad de suministro; ``instalaciones`` (estado y antigüedad), la
    remodelación y la seguridad eléctrica; ``propuestas_empresa``, la innovación y la eficiencia. Sin ellas, esos rubros
    salen vacíos con su motivo. ``usuarios_por_alimentador`` da el costo por usuario del art. 15.2.

    072:RF-140 a RF-152: ``perdidas_medidas`` (por alimentador y alternativa, las pérdidas con ella) da el costo de
    pérdidas de cada alternativa; ``sistema_de`` ubica cada obra en su sistema y su ámbito (LCE o LGER, concesión o
    ZRT); ``densidad`` (:func:`pide_alternativas.densidad_por_anio`), las características por zona. Los datos del perfil
    (``planificacion``) dan los precios, la estructura de costos del VNR, las actividades de OyM del VAD, los
    indicadores de proyectos ejecutados, los recursos por año y la empresa modelo; sin ellos, cada cosa queda vacía con
    su motivo. La salida lleva además la ``evaluacion_tecnica`` de cada alternativa en los años del estudio.

    072:RF-167: ``habilitaciones`` son las instalaciones nuevas para habilitaciones urbanas y usuarios no atendidos
    (:func:`pide_datos_empresa.habilitaciones_urbanas`), deducidas de la red cargada y evaluadas como las demás.
    """
    from ..dominio.antecedentes import aplicar_vinculantes
    from .pide import (
        ALTERNATIVAS_POR_CAUSA,
        CARACTER_DE_ALTERNATIVA,
        Problema,
        plan_por_etapas,
    )

    avisos: list[str] = []
    if vinculantes and anio_00 is None:
        avisos.append('obras del PIDE aprobado sin el año 00 del estudio: no se pueden poner en su año y no se usan')
        vinculantes = ()
    del_aprobado = aplicar_vinculantes([], list(vinculantes), anio_00=int(anio_00)) if vinculantes else None
    cubiertas: list[dict[str, Any]] = []
    # 042:RF-155: la tensión de una barra de baja no es problema ni pide obra (usuario, 2026-12-10); un informe guardado
    # antes de la regla puede traerla y aquí se descarta.
    problemas = [p for p in _problemas_por_anio(informe)
                 if not (p.get('tipo') == 'tension' and p.get('kv') is not None and float(p['kv']) < 1.0)]
    anios = sorted(informe.get('anios') or [], key=lambda a: a['anio'])
    cab0 = (anios[0].get('cabeceras_kw') or {}) if anios else {}
    por_alim: dict[str | None, list[dict]] = {}
    for p in problemas:
        por_alim.setdefault(p.get('alimentador'), []).append(p)
    costo_rel = {a: c['costo_unitario'] for a, c in costos.items()}
    if not costos:
        avisos.append('sin libro CAPEX: las obras van sin costo y se eligen por menor intervención')
    candidatas, filas_obra = [], []
    n = 0
    valle = valle or {}
    for alimentador, lista in sorted(por_alim.items(), key=lambda x: str(x[0])):
        de_valle = valle.get(alimentador)
        sin_modulos = bool(de_valle and de_valle.get('comprobado') and de_valle.get('modulos') == 0)
        if sin_modulos:
            avisos.append(f'{alimentador}: el valle no admite ningún módulo de banco: se toma la alternativa '
                          'siguiente de cada causa.')
        obras = plan_por_etapas([Problema(p['tipo'], p['elemento'], p.get('valor'), p.get('limite'),
                                          p['causa'], p.get('evidencia', ''), int(p['anio']))
                                 for p in lista if p.get('causa') in ALTERNATIVAS_POR_CAUSA],
                                anios_pide=plan.get('anios_pide') or [4], costo_relativo=costo_rel or None,
                                vetadas=('bancos',) if sin_modulos else ())
        for o in obras:
            if del_aprobado is not None:
                cubierta = aplicar_vinculantes([{'alimentador': alimentador, 'anio': o.anio, 'alternativa': o.alternativa,
                                                 'causa': o.causa, 'elemento': o.elemento}],
                                               list(vinculantes), anio_00=int(anio_00))['cubiertas']
                if cubierta:
                    cubiertas += cubierta
                    avisos.append(f"{alimentador}: {o.alternativa} por {o.causa} del año {o.anio} no se propone: la "
                                  f"cubre la obra vinculante {cubierta[0]['por']} del PIDE aprobado")
                    continue
            n += 1
            codigo = f'AL{n:02d}'
            grupo = [p for p in lista if p['causa'] == o.causa and any(
                x.startswith(f"{p['elemento']}:") for x in o.problemas)]
            # El banco va en la barra de media más baja del grupo, donde más sube la tensión.
            mt = [p for p in grupo if (p.get('kv') or 0) >= 1 and p.get('valor') is not None]
            sitio = min(mt, key=lambda p: p['valor']) if mt else (grupo[0] if grupo else {})
            elemento = sitio.get('elemento', o.elemento)
            costo = costos.get(o.alternativa)
            # 072:RF-16 (H5): sin costo, la inversión queda vacía; 0 la hacía la más barata en la priorización.
            ci = float(costo['costo_unitario']) if costo and costo.get('costo_unitario') else None
            if costo and str(costo.get('unidad', '')).lower().startswith('km'):
                avisos.append(f'{codigo}: costo por km con 1 km supuesto; el largo lo da el diseño')
            cab_obra = next((a.get('cabeceras_kw') or {} for a in anios if a['anio'] >= o.anio), cab0)
            kw = 0.0
            if o.rubro == 'ampliacion_reforzamiento' and alimentador:
                kw = max(0.0, (cab_obra.get(alimentador) or 0) - (cab0.get(alimentador) or 0))
            coym = ci * float(coym_pct_anual) / 100 if coym_pct_anual is not None and ci else None
            # Art. 15.2: costo por usuario y por km solo con su dato. Los usuarios, los del alimentador que la obra
            # atiende; el largo, el de los tramos que cambia, si el diagnóstico lo trae de todos. Antes iban siempre 0 y
            # el indicador salía vacío aunque el dato existiera. El costo de las pérdidas de la obra sigue vacío: el
            # diagnóstico mide con y sin la cartera entera, no con y sin cada obra.
            # 072:RF-142: el metrado de la obra (usuarios, km MT, kVA de SED, km BT), con el motivo de lo que falta.
            met = metrado_de({'alternativa': o.alternativa, 'alimentador': alimentador}, grupo,
                             usuarios_por_alimentador)
            usuarios, km = met['usuarios'], met['km']
            # 072:RF-140: el costo de las pérdidas con la alternativa; antes iba siempre None y el costo anual del art.
            # 14.4 nunca se completaba.
            perd = _perdidas_de({'alimentador': alimentador, 'alternativa': o.alternativa, 'anio': o.anio}, plan,
                                anios, perdidas_medidas, factor_carga, precio_compra_kwh)
            ev = evaluar(ci, kw_nuevos=kw, usuarios=usuarios or 0, km=km or 0, coym_anual=coym, cp_anual=perd['cp'],
                         plan=plan, factor_carga=factor_carga, precio_compra_kwh=precio_compra_kwh,
                         opcion=str(plan.get('opcion_tarifaria_mt') or 'MT3'),
                         motivo_sin_calidad=SIN_CALIDAD_MEDIDA)
            # 072:RF-148: los seis criterios del art. 15.3 (antes, dos).
            criterios = criterios_de({'kw_nuevos': kw, 'energia_kwh': kw * factor_carga * 8760 if factor_carga else None,
                                      'causa': o.causa, 'alternativa': o.alternativa})
            # 073:RF-28: una causa que solo se resuelve con bancos se queda sin obra, con su motivo.
            banco_vetado = sin_modulos and o.alternativa == 'bancos'
            c = Candidata(codigo, o.alternativa, f'{alimentador}:{o.causa}', not banco_vetado, ev, criterios)
            _costo_elevado(c, plan)                                                    # 072:RF-146
            obra, motivo = _obra_011(o.alternativa, alimentador, elemento, sitio.get('kv'), bancos_kvar)
            if banco_vetado:
                obra, motivo = None, 'el valle no admite ningún módulo y la causa no tiene otra alternativa (073:RF-28)'
            en_valle = _valle_de_la_obra(de_valle, o.alternativa)
            if not en_valle['comprobado']:
                avisos.append(f'{codigo}: {o.alternativa} de {alimentador}: no comprobado en valle.')
            if (de_valle or {}).get('por_alternativa', {}).get(o.alternativa, {}).get('valle') is False:
                c.cumple_norma, obra, motivo = False, None, 'no cumple en valle (073:RF-40)'
            candidatas.append(c)
            filas_obra.append({'codigo': codigo, 'anio': o.anio, 'alternativa': o.alternativa,
                               'rubro': o.rubro, 'caracter': CARACTER_DE_ALTERNATIVA[o.alternativa],
                               'alimentador': alimentador, 'elemento': elemento,
                               'causa': o.causa, 'problemas': o.problemas[:20],
                               'denominacion': (costo or {}).get('denominacion'), 'ci': ci, 'kw_nuevos': kw,
                               'usuarios': usuarios, 'km': km, 'kva_sed': met['kva_sed'], 'km_bt': met['km_bt'],
                               'metrado_motivos': met['motivos'], 'perdidas': perd,
                               'kv': sitio.get('kv'), 'utm': sitio.get('utm'),
                               'energia_kwh': kw * factor_carga * 8760 if factor_carga else None,
                               'obra_011': obra, 'motivo_sin_obra': motivo, 'candidata': c, 'valle': en_valle})
    n, sin_dato_de_estado = _otros_rubros(
        n, candidatas, filas_obra, avisos, plan, costos=costos, confiabilidad=confiabilidad,
        contingencias=contingencias, instalaciones=instalaciones, propuestas_empresa=propuestas_empresa,
        anio_00=anio_00, coym_pct_anual=coym_pct_anual, factor_carga=factor_carga,
        precio_compra_kwh=precio_compra_kwh, usuarios_por_alimentador=usuarios_por_alimentador, anios_inf=anios,
        perdidas_medidas=perdidas_medidas, habilitaciones=habilitaciones)
    pesos = plan.get('pesos_art_15_3') or {}
    orden = priorizar(candidatas, pesos)
    traza = traza_normativa_pide(registro, fecha_norma)
    normativa = {**traza, 'criterios': criterios_con_su_norma(traza, pesos)}
    de_la_obra = {k: traza[k] for k in ('acto', 'estado', 'vigente', 'leyenda', 'cita')}
    prioridad = {c.codigo: i + 1 for i, c in enumerate(orden)}
    sin_costo = [c.codigo for c in candidatas if c.evaluacion.ci is None]
    if costos and sin_costo:
        avisos.append(f"{', '.join(sin_costo)} sin costo en el libro CAPEX: van tras las obras con costo en la "
                      'priorización')
    for f in filas_obra:
        c = f.pop('candidata')
        f.update(demanda='nueva' if c.nueva_demanda else 'existente',                  # 072:RF-115
                 prioridad=prioridad[c.codigo], puntaje=c.puntaje, sobredimensionada=c.sobredimensionada,
                 descartada=c.descartada, regulada=c.evaluacion.regulada, privada=c.evaluacion.privada,
                 indicadores=c.evaluacion.indicadores, avisos=c.evaluacion.avisos,
                 sin_tipo_de_cambio=c.evaluacion.sin_tipo_de_cambio, normativa=dict(de_la_obra))
        if f['descartada'] and 'valle' in str(f['motivo_sin_obra']):
            f['descartada'] = 'no cumple en valle: ' + str(f['motivo_sin_obra'])
    filas_obra.sort(key=lambda f: f['prioridad'])
    # 072:RF-147: la selección se corta en los recursos disponibles de cada año, en el orden de prioridad (art. 15.1).
    avisos += con_recursos(filas_obra, plan.get('recursos_por_anio'))
    # 072:RF-143 a RF-145, RF-150 a RF-152: desglose, ítems, OyM por actividades, empresa modelo, densidad y ámbito.
    avisos += completar_obras(filas_obra, plan=plan, sistema_de=sistema_de, densidad=densidad)
    salida = {'obras': filas_obra, 'avisos': avisos, 'formatos': filas_de_obras(filas_obra, anios),
              'normativa': normativa, 'por_rubro': resumen_por_rubro(filas_obra),
              'sin_dato_de_estado': sin_dato_de_estado,
              # 072:RF-149: tensión, cargabilidad y confiabilidad de cada alternativa en los años del estudio.
              'evaluacion_tecnica': evaluacion_tecnica(filas_obra, anios, confiabilidad),
              # 113:RF-126: las candidatas con su evaluación, para la recompensa del PIDE de los agentes. No son JSON: quien
              # llama las saca antes de guardar la propuesta (``services.pide_ejecutar``).
              '_candidatas': list(candidatas), 'pesos_art_15_3': dict(pesos)}
    if del_aprobado is not None:
        # 072:RF-81, RF-83: las del PIDE aprobado, aparte: ni se priorizan ni se recostean.
        salida.update(vinculantes=del_aprobado['vinculantes'], comprometidas=del_aprobado['comprometidas'],
                      cubiertas=cubiertas)
        avisos.append(f"{len(del_aprobado['vinculantes'])} obras vinculantes del PIDE aprobado en su año y "
                      f"{len(del_aprobado['comprometidas'])} ya en la red de partida")
    return salida
