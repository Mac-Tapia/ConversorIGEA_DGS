"""Los criterios de la Guía del VNR (RCD 232-2017-OS/CD) que el estudio tenía escritos pero no aplicaba en su flujo
(spec 108, RF-110 a RF-121): el alumbrado y la máxima demanda de cada SED en la zonificación (arts. 22.3, 22.4, 25.2),
el uso industrial en el mapa de BT (art. 22.8), el mapa de densidad que se entrega (art. 22.7), el tipo y las fases de
la SED existente (arts. 25.4 a 40.4), el material de las estructuras (arts. 23.1 a 41.3), el alumbrado con su tabla de
equivalencias por potencia (arts. 27 a 42 y Anexo 6, num. 3), sus pastorales, su control y sus postes (arts. 27.3 a
27.7), el reconocimiento de los equipos por su función y su calidad (arts. 24, 29, 34 y 39), las zonas históricas y
las calles angostas (arts. 43 y 44) y las tablas de las instalaciones adaptadas del Anexo 4, num. 4.

Revisión de la Guía unidad por unidad (2026-12-08): las funciones de ``vnr_guia`` estaban, pero ``estudio_vnr`` creaba
las SED sin alumbrado ni uso, pasaba a ``adaptar_sed`` el tipo «Todas», nunca marcaba un tramo de zona histórica y
conservaba cada luminaria con su código. Aquí está lo que lee el dato del expediente VNR-GIS y lo lleva a la regla; lo
que el expediente no trae queda como hueco con su motivo: nada se inventa.

Todo es puro: recibe el dato y el registro normativo, devuelve el resultado con su cita.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ...dominio.registro_normativo import RegistroNormativo
from ...dominio.util import cuenta
from .vnr_guia import HORAS_ANIO, REGLA_FC_AP, VnrGuiaError, Zonificacion, demanda_de_alumbrado


def _n(texto: str) -> str:
    """Mayúsculas sin tildes y con un solo espacio: el Anexo 2 y la base de parámetros no escriben igual."""
    t = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'\s+', ' ', t.upper()).strip()


def _regla(registro: RegistroNormativo, sector: str, rubro: str, fecha: str | None) -> tuple[dict, str]:
    v = registro.regla(f'vnr.adaptacion.{sector}.{rubro}', fecha)
    return v.regla.valor, f'{v.norma.acto}, {v.regla.articulo_o_anexo}'


# ============================================================== alumbrado público (RF-110, RF-117, RF-118)
#: La tecnología de una lámpara por las palabras de su descripción (Anexo 2 y ``admCodigosNorma``), en este orden.
_TECNOLOGIAS = (('VAPOR DE SODIO', 'Sodio'), ('VAPOR DE HG', 'Mercurio'), ('MERCURIO', 'Mercurio'),
                ('LUZ MIXTA', 'Luz mixta'), ('INCANDESCENTE', 'Incandescente'), ('FLUORESCENTE', 'Fluorescente'),
                ('HALOGENURO', 'Halogenuro'), ('AHORRADORA', 'Ahorradora'), ('LED', 'LED'), ('SODIO', 'Sodio'))
_NUMEROS = {'UN': 1, 'UNO': 1, 'UNA': 1, 'DOS': 2, 'TRES': 3, 'CUATRO': 4, 'CINCO': 5, 'SEIS': 6}


@dataclass(frozen=True)
class Luminaria:
    """Una luminaria por su descripción: su forma (la descripción con la potencia y la tecnología como huecos, para
    hallar el código adaptado de la misma forma), su tecnología, la potencia de cada lámpara y cuántas lámparas lleva
    (una corona de 6 reflectores con 2 lámparas lleva 12)."""

    plantilla: str
    tecnologia: str
    potencia_w: float
    lamparas: int = 1

    @property
    def total_w(self) -> float:
        return self.potencia_w * self.lamparas


def luminaria_de_descripcion(descripcion: str) -> Luminaria | None:
    """108:RF-110, RF-117: la luminaria de una descripción del Anexo 2 («LUMINARIA CON LAMPARA DE 70W VAPOR DE SODIO»,
    «CORONA METALICA DE 06 REFLECTORES CON 2 LAMPARAS DE 400 W VAPOR DE SODIO», «FAROLA TIPO ORNAMENTAL CON DOS
    BRAZOS, 80 W VAPOR DE Hg»); ``None`` si no dice su potencia o su tecnología."""
    d = re.sub(r'(\d)W\b', r'\1 W', _n(descripcion))
    potencias = list(re.finditer(r'(\d+(?:[.,]\d+)?) W\b', d))
    tec = next(((p, t) for p, t in _TECNOLOGIAS if p in d), None)
    if not potencias or tec is None:
        return None
    m = potencias[-1]
    lamparas = 1
    g = re.search(r'\bDE (\d+) (?:REFLECTORES|LUMINARIAS|LAMPARAS)\b', d)
    if g:
        lamparas *= int(g.group(1))
    g = re.search(r'\bCON (\d+) LAMPARAS\b', d)
    if g:
        lamparas *= int(g.group(1))
    g = re.search(r'\bCON (\w+) BRAZOS\b', d)
    if g and g.group(1) in _NUMEROS:
        lamparas *= _NUMEROS[g.group(1)]
    plantilla = (d[:m.start()] + '{W} W' + d[m.end():]).replace(tec[0], '{T}', 1)
    return Luminaria(plantilla, tec[1], float(m.group(1).replace(',', '.')), max(lamparas, 1))


def demanda_ap_kw(potencia_total_w: float, registro: RegistroNormativo, fecha: str | None = None) -> float:
    """108:RF-110 (art. 22.3): la demanda del AP asignada a su SED. La energía anual del alumbrado es su potencia
    instalada por las horas del año al factor de carga de la Guía (0,5); la demanda, la de ``demanda_de_alumbrado`` con
    el factor de coincidencia (1,0)."""
    if potencia_total_w < 0:
        raise VnrGuiaError(f'potencia de alumbrado negativa: {potencia_total_w} W')
    fc = float(registro.regla(REGLA_FC_AP, fecha).regla.valor)
    return demanda_de_alumbrado(potencia_total_w / 1000.0 * HORAS_ANIO * fc, registro, fecha)


@dataclass(frozen=True)
class LuminariaAdaptada:
    codigo: str
    tecnologia: str
    potencia_w: float
    cita: str
    nota: str = ''


def potencia_adaptada(tecnologia: str, potencia_w: float, sector: str, registro: RegistroNormativo,
                      anexo6: Mapping, *, fecha: str | None = None) -> tuple[str, float, str, str]:
    """108:RF-117: (tecnología adaptada, potencia adaptada en W, cita, nota) por la tabla del Anexo 6, num. 3, del
    sector (criterio de flujo luminoso, arts. 27.4, 32.4, 37.4 y 42.4), con la potencia de cada par «existente →
    adaptado». Una potencia que la tabla no trae toma la fila de la potencia existente inmediata superior (el flujo
    adaptado no queda por debajo) y la nota lo dice; por encima de la última fila, error. Los topes de sodio y de LED
    de los arts. 37.1, 37.2, 42.1 y 42.2 se aplican después."""
    c, cita = _regla(registro, sector, 'ap', fecha)
    tabla = next((t for t in anexo6.get('tablas', []) if str(t.get('tabla')) == str(c['tabla_anexo6'])), None)
    if tabla is None:
        raise VnrGuiaError(f'sin la Tabla N° {c["tabla_anexo6"]} del Anexo 6 registrada')
    fila = next((f for f in tabla['filas'] if _n(f['origen']) == _n(tecnologia)), None)
    if fila is None:
        raise VnrGuiaError(f'lámpara {tecnologia}: sin fila en la Tabla N° {c["tabla_anexo6"]} del Anexo 6')
    pares = sorted(fila.get('potencias') or [], key=lambda p: p['existente_w'])
    if not pares:
        raise VnrGuiaError(f'lámpara {tecnologia}: la Tabla N° {c["tabla_anexo6"]} del Anexo 6 no da sus potencias')
    nota = ''
    par = next((p for p in pares if abs(p['existente_w'] - potencia_w) < 1e-6), None)
    if par is None:
        par = next((p for p in pares if p['existente_w'] > potencia_w), None)
        if par is None:
            raise VnrGuiaError(f'lámpara {tecnologia} de {potencia_w:g} W: mayor que la última fila '
                               f'({pares[-1]["existente_w"]} W) de la Tabla N° {c["tabla_anexo6"]} del Anexo 6')
        nota = (f'{tecnologia} {potencia_w:g} W sin fila propia en la Tabla N° {c["tabla_anexo6"]}: se usa la de '
                f'{par["existente_w"]} W')
    adaptada, w = fila['valores'][0], float(par['adaptado_w'])
    tope = c.get('sodio_max_w') if adaptada == 'Sodio' else c.get('led_max_w')
    if tope and w > tope:
        w = float(tope)
    return adaptada, w, cita, nota


_INDICE_LUMINARIAS: dict[int, dict[tuple[str, str, float], str]] = {}


def codigo_de_luminaria(anexo2: Mapping, plantilla: str, tecnologia: str, potencia_w: float) -> str | None:
    """108:RF-117: el código del Anexo 2 de la luminaria de la misma forma (luminaria, farola, reflector, corona, con
    sus brazos) con la tecnología y la potencia adaptadas; ``None`` si el Anexo 2 no la tiene."""
    indice = _INDICE_LUMINARIAS.get(id(anexo2))
    if indice is None:
        indice = {}
        for c in anexo2.get('codigos', []):
            if not str(c.get('subcomponente', '')).startswith(('A4', 'B4')):
                continue
            lum = luminaria_de_descripcion(c['descripcion'])
            if lum is not None:
                indice.setdefault((lum.plantilla, lum.tecnologia, lum.potencia_w), c['codigo'])
        _INDICE_LUMINARIAS[id(anexo2)] = indice
    return indice.get((plantilla, tecnologia, float(potencia_w)))


def adaptar_luminaria_del_expediente(descripcion: str, sector: str, registro: RegistroNormativo, anexo6: Mapping,
                                     anexo2: Mapping, *, fecha: str | None = None) -> LuminariaAdaptada:
    """108:RF-117: la luminaria existente (por la descripción de su código) llevada a la tecnología y la potencia
    adaptadas y a su código del Anexo 2. Sin potencia o tecnología legibles, sin fila en el Anexo 6 o sin código
    adaptado en el Anexo 2, error con el motivo: quien llama la conserva con su código (art. 23.6) y lo nombra."""
    lum = luminaria_de_descripcion(descripcion)
    if lum is None:
        raise VnrGuiaError(f'«{descripcion}»: la descripción no dice la potencia o la tecnología de la lámpara')
    tecnologia, w, cita, nota = potencia_adaptada(lum.tecnologia, lum.potencia_w, sector, registro, anexo6,
                                                  fecha=fecha)
    codigo = codigo_de_luminaria(anexo2, lum.plantilla, tecnologia, w)
    if codigo is None:
        raise VnrGuiaError(f'«{descripcion}» → {tecnologia} {w:g} W: el Anexo 2 no tiene esa luminaria de la misma '
                           'forma')
    return LuminariaAdaptada(codigo, tecnologia, w, cita, nota)


def _brazos(d: str) -> int | None:
    for palabra, n in (('SIMPLE', 1), ('DOBLE', 2), ('TRIPLE', 3), ('CUADRUPLE', 4)):
        if palabra in d:
            return n
    return None


def _largo_m(d: str) -> float | None:
    m = re.search(r'(\d+(?:[.,]\d+)?) M\b', d)
    return float(m.group(1).replace(',', '.')) if m else None


def pastoral_adaptado(letra: str, sector: str, registro: RegistroNormativo, anexo2: Mapping, *,
                      fecha: str | None = None) -> tuple[str, str, str]:
    """108:RF-118: (letra del pastoral adaptado, cita, nota) por la Tabla N° 12 del Anexo 3. En los sectores urbanos
    de alta y de media y baja densidad se reconocen pastorales metálicos (arts. 27.3 y 32.3): uno de concreto pasa al
    metálico del mismo número de brazos y la longitud más cercana; en los demás, el reportado (arts. 37.3 y 42.3). «Q»
    (ninguno) se queda. Una letra que la tabla no trae, o un concreto sin metálico equivalente, error."""
    c, cita = _regla(registro, sector, 'ap', fecha)
    tabla = anexo2.get('pastorales') or {}
    letra = str(letra or '').strip().upper()
    if letra not in tabla:
        raise VnrGuiaError(f'pastoral «{letra}»: no está en la Tabla N° 12 del Anexo 3')
    d = _n(tabla[letra])
    if c.get('pastorales') != 'metalicos' or 'METALICO' in d or d == 'NINGUNO':
        return letra, cita, ''
    brazos, largo = _brazos(d), _largo_m(d)
    cand = [(k, _largo_m(_n(v))) for k, v in tabla.items() if 'METALICO' in _n(v) and _brazos(_n(v)) == brazos]
    cand = [(k, x) for k, x in cand if x is not None]
    if not cand or largo is None:
        raise VnrGuiaError(f'pastoral {letra} ({tabla[letra]}): sin pastoral metálico equivalente en la Tabla N° 12')
    elegido = min(cand, key=lambda kx: (abs(kx[1] - largo), kx[0]))[0]
    return elegido, cita, f'pastoral {letra} → {elegido} (metálico de {cuenta(brazos, "brazo", "brazos")}, {cita})'


def repartir_control(cantidad: int, longitudes: Mapping[str, float]) -> dict[str, int]:
    """108:RF-118 (arts. 27.5 y 32.5): la cantidad reportada de equipos de control del AP repartida entre las SED en
    proporción a su longitud de red de alumbrado, por el mayor resto (la suma es la reportada)."""
    total = sum(v for v in longitudes.values() if v > 0)
    if cantidad <= 0 or total <= 0:
        return {}
    cuotas = {s: cantidad * v / total for s, v in longitudes.items() if v > 0}
    salida = {s: int(math.floor(q)) for s, q in cuotas.items()}
    for s, _ in sorted(cuotas.items(), key=lambda kv: (-(kv[1] - math.floor(kv[1])), kv[0]))[:cantidad - sum(salida.values())]:
        salida[s] += 1
    return {s: n for s, n in sorted(salida.items()) if n}


def postes_de_ap(largo_m: float, vano_m: float) -> int:
    """108:RF-118 (arts. 27.6 y 32.6): los postes exclusivos de la red subterránea de AP de una SED, su longitud total
    entre el vano promedio de la Guía, redondeada (100 m con vanos de 33,33 m son 3 postes)."""
    if largo_m <= 0 or vano_m <= 0:
        return 0
    return max(1, int(round(largo_m / vano_m)))


# ============================================================== máxima demanda de la SED (RF-111)
def anio_de_la_md(anio_fijacion: int | None, registro: RegistroNormativo, fecha: str | None = None
                  ) -> tuple[int | None, str]:
    """108:RF-111 (art. 22.4): (año de la máxima demanda, cita): el previo al de la fijación del VNR que declara el
    expediente (``empEmpresa.AnhoFijacion``); sin él, ``None``."""
    v = registro.regla('vnr.md.anio', fecha)
    cita = f'{v.norma.acto}, {v.regla.articulo_o_anexo}'
    if v.regla.valor != 'previo_a_la_fijacion':
        raise VnrGuiaError(f'regla vnr.md.anio «{v.regla.valor}» desconocida ({cita})')
    return (int(anio_fijacion) - 1 if anio_fijacion else None), cita


LECTURAS_POR_DIA = 96  # 24 h con intervalos de 15 min (arts. 25.2, 30.2, 35.2 y 40.2)


def md_de_diagrama(lecturas: Iterable[tuple[object, object, float | None]], anio: int) -> tuple[float, int] | None:
    """108:RF-111: (máxima demanda, días completos) del diagrama de carga de la SED en ``anio``: la máxima de los días
    con sus 96 lecturas de 15 min; un día incompleto no sustenta nada. ``None`` si no hay ningún día completo."""
    por_dia: dict[str, dict[str, float]] = defaultdict(dict)
    for fecha, hora, kw in lecturas:
        dia = str(fecha)[:10]
        if kw is None or not dia.startswith(f'{anio}-'):
            continue
        h = str(hora).strip()
        h = h[11:16] if len(h) >= 16 else h[:5]
        por_dia[dia][h] = float(kw)
    completos = [d for d in por_dia.values() if len(d) >= LECTURAS_POR_DIA]
    if not completos:
        return None
    return max(max(d.values()) for d in completos), len(completos)


# ============================================================== SED existente (RF-114)
def tipo_y_fases_de_sed(descripcion: str) -> tuple[str, int] | None:
    """108:RF-114: (tipo existente, fases) de una SED por la descripción de su código («S.E. AEREA MONOPOSTE 1x10
    kVA», «S.E. COMPACTA PEDESTAL 250 kVA (3F)»), con los nombres de las tablas de los arts. 25.4, 25.5, 30.4, 35.4 y
    40.4 (SAM la monoposte, SAB la biposte). «(3F)» es trifásica; «1x», monofásica; «2x» y «3x», un banco de
    monofásicos que atiende la red trifásica (art. 25.6: no se reconoce el banco, se adapta a un transformador 3ø).
    ``None`` si no se puede leer."""
    d = _n(descripcion)
    if 'MONOPOSTE' in d:
        tipo = 'SAM Monoposte'
    elif 'BIPOSTE' in d:
        tipo = 'SAB Biposte'
    elif 'PEDESTAL' in d:
        tipo = 'Compacta Pedestal'
    elif 'BOVEDA' in d:
        tipo = 'Compacta Bóveda'
    elif 'CONVENCIONAL' in d:
        tipo = 'Convencional'
    else:
        return None
    if '(3F)' in d:
        return tipo, 3
    if re.search(r'\b1X\d', d):
        return tipo, 1
    if re.search(r'\b[23]X\d', d):
        return tipo, 3
    return None


def sed_subterranea(tipo: str, descripcion: str = '') -> bool:
    """Arts. 43.2 y 44.3: las SED subterráneas son las compactas pedestal y bóveda (y la convencional subterránea)."""
    return tipo in ('Compacta Pedestal', 'Compacta Bóveda') or 'SUBTERRANEA' in _n(descripcion)


# ============================================================== estructuras (RF-116)
def letra_de_postes(registro: RegistroNormativo, sector: str, nivel: str, anexo2: Mapping, *,
                    fecha: str | None = None) -> tuple[str, str]:
    """108:RF-116: (letra de la Tabla N° 11 del Anexo 3, cita) del material de las estructuras de la red aérea
    adaptada del sector y el nivel (concreto en los arts. 23.1, 26.5, 28.9, 31.5, 33.6 y 36.3; madera en los arts.
    38.6 y 41.3), por la regla ``postes`` del registro."""
    c, cita = _regla(registro, sector, nivel.lower(), fecha)
    material = _n(c.get('postes') or '')
    letra = next((k for k, v in (anexo2.get('estructuras') or {}).items() if _n(v) == material), None)
    if not material or letra is None:
        raise VnrGuiaError(f'sin el material de las estructuras de la red {nivel} del sector {sector} ({cita})')
    return letra, cita


# ============================================================== equipos de protección y seccionamiento (RF-119)
def troncales(tramos: Mapping[str, tuple[str, float]]) -> set[str]:
    """108:RF-119 (arts. 24.2, 29.2, 34.2 y 39.2, función en la red): los tramos MT de la troncal de cada salida, el
    camino más largo desde su cabecera (el tramo sin padre) siguiendo ``CodTramoMTPadre``. ``tramos``: tramo → (padre,
    largo en m). Un tramo de un ciclo sin cabecera no es troncal."""
    hijos: dict[str, list[str]] = defaultdict(list)
    raices = []
    for t, (padre, _) in tramos.items():
        if padre and padre != t and padre in tramos:
            hijos[padre].append(t)
        else:
            raices.append(t)
    orden, vistos, pila = [], set(), sorted(raices)
    while pila:
        t = pila.pop()
        if t in vistos:
            continue
        vistos.add(t)
        orden.append(t)
        pila.extend(sorted(hijos.get(t, ())))
    abajo: dict[str, float] = {}
    for t in reversed(orden):
        abajo[t] = float(tramos[t][1] or 0.0) + max((abajo[h] for h in hijos.get(t, ()) if h in abajo), default=0.0)
    salida: set[str] = set()
    for r in raices:
        t = r
        while t is not None and t not in salida:
            salida.add(t)
            opciones = [h for h in hijos.get(t, ()) if h in abajo]
            t = min(opciones, key=lambda h: (-abajo[h], h)) if opciones else None
    return salida


FUNCIONES = {'troncal': 'troncal de la red MT', 'lateral': 'lateral de la red MT', 'enlace': 'enlace de red MT',
             'cliente_mt': 'atención de clientes en MT', 'transformacion': 'transformación MT/BT'}


def funcion_de_equipo(*, tramo: str, sed: str, operacion: str, troncal: set[str], tramos: Iterable[str] | set[str],
                      seds_terceros: set[str]) -> str:
    """108:RF-119: la función del equipo en la red (num. 1 de los arts. 24.2, 29.2, 34.2 y 39.2): enlace si opera
    normalmente abierto (``CodEstadoOperacion`` NA), atención de clientes en MT si está en una SED de terceros,
    transformación MT/BT si está en una SED de la distribuidora, troncal o lateral por su tramo. Vacío si no se sabe
    dónde está: no se reconoce."""
    if str(operacion or '').strip().upper() == 'NA':
        return 'enlace'
    if sed:
        return 'cliente_mt' if sed in seds_terceros else 'transformacion'
    if tramo and tramo in troncal:
        return 'troncal'
    if tramo and tramo in tramos:
        return 'lateral'
    return ''


#: Los equipos que operan para la calidad de suministro por sí mismos (reconectadores y seccionalizadores).
_AUTOMATICOS = ('RE', 'SL')


def criterio_de_calidad(prefijo: str, mando: str) -> str:
    """108:RF-119 (num. 2 de los arts. 24.2, 29.2, 34.2 y 39.2): el criterio de operación del equipo para la calidad de
    suministro (SAIFI, SAIDI): automático o de mando remoto (``CodTipoMando`` R o A) acota la interrupción; local, no."""
    if str(prefijo).upper() in _AUTOMATICOS or str(mando or '').strip().upper() in ('R', 'A'):
        return 'automático o remoto: reduce SAIFI y SAIDI'
    return 'local'


def equipo_subterraneo_alojado(sed: str, instalacion: str) -> bool:
    """108:RF-119 (arts. 24.4 y 29.4): el equipo de la red subterránea se reconoce como protección si está en una SED,
    una subestación de seccionamiento u otra infraestructura que lo aloje (instalación interior, ``CodInstalacion`` I)."""
    return bool(sed) or str(instalacion or '').strip().upper() == 'I'


def pararrayos_reconocido(criterio: Mapping, region: Mapping | None) -> tuple[bool | None, str]:
    """108:RF-119 (arts. 29.5, 34.4 y 39.4): (reconocido, motivo) del pararrayos por la región del sistema que declara
    la empresa (``vnr.regiones`` del perfil: Tabla N° 29 del Anexo 3, y si se comprobó un nivel isoceráunico alto).
    En costa no se reconoce; en sierra y selva, solo con el nivel comprobado. ``None`` si la empresa no lo declara:
    quien llama conserva lo reportado y lo dice. En el sector urbano de alta densidad se mantiene (art. 24.5)."""
    if criterio.get('pararrayos') != 'sierra_selva_isoceraunico':
        return True, ''
    if not region:
        return None, 'sin la región del sistema (declare «vnr.regiones» en el perfil de la empresa)'
    r = str(region.get('region') or '').strip().upper()
    if r == 'CO':
        return False, 'sistema de costa: la Guía no reconoce pararrayos'
    if r in ('SI', 'SE'):
        alto = region.get('isoceraunico_alto')
        if alto is True:
            return True, ''
        if alto is False:
            return False, 'sin altos niveles isoceráunicos comprobados'
        return None, 'sin comprobar el nivel isoceráunico (declare «isoceraunico_alto» en «vnr.regiones»)'
    return None, f'región «{r}» fuera de la Tabla N° 29 del Anexo 3'


# ============================================================== tensión de MT no admitida en el sector (RF-146)
#: Las tensiones que el Anexo 6 (tablas 1 a 3) lleva a 10 kV con su propia tabla de secciones.
TENSIONES_DEL_ANEXO_6 = (2.3, 5.8)


def texto_kv(kv: float) -> str:
    return f'{kv:g}'.replace('.', ',') + ' kV'


def tension_adaptada(kv: float | None, sector: str, registro: RegistroNormativo, *,
                     fecha: str | None = None) -> tuple[float | None, str]:
    """108:RF-146 (arts. 23.1, 28, 33 y 38): la tensión de MT a la que se adapta una red y su cita; vacía si su sector
    ya la admite. El urbano de alta densidad solo admite 10 kV y 22,9 kV y el Anexo 6 solo trae la equivalencia de
    2,3 kV y 5,8 kV a 10 kV: una red de 13,2 kV (que en los demás sectores se admite) pasa a la admitida más próxima, y
    eso es una deducción, no un dato de la Guía, así que se dice («Reconstruir, no bloquear»)."""
    if kv is None:
        return kv, ''
    c, cita = _regla(registro, sector, 'mt', fecha)
    admitidas = sorted(float(x) for x in c.get('tensiones_kv') or ())
    if not admitidas or any(abs(kv - a) < 1e-6 for a in admitidas):
        return kv, ''
    destino = min(admitidas, key=lambda a: (abs(a - kv), a))
    lista = ' y '.join(texto_kv(a) for a in admitidas)
    if round(kv, 1) in TENSIONES_DEL_ANEXO_6 and destino == 10.0:
        return destino, f'{cita}: {texto_kv(kv)} a {texto_kv(destino)} con las tablas 1 a 3 del Anexo 6'
    return destino, (f'{cita} admite {lista}: {texto_kv(kv)} a {texto_kv(destino)}, deducida (la admitida más próxima, con la '
                     'sección a potencia constante y la normalizada más próxima, el método de las tablas 1 a 3 del '
                     'Anexo 6, que no traen esta tensión)')


def seccion_a_potencia_constante(anexo6: Mapping, material: str, seccion_mm2: float, kv: float,
                                 destino_kv: float) -> float:
    """108:RF-146: la sección que lleva la misma potencia a ``destino_kv`` (la corriente crece como kv/destino_kv) y,
    de las normalizadas del material en el Anexo 6, la más próxima (a igual distancia, la mayor). Es el método de las
    tablas 1 a 3 del Anexo 6: reproduce casi todas sus filas (la prueba lo mide)."""
    def filas(tipo: str) -> list[dict]:
        return [f for t in anexo6['tablas'] if t.get('tipo') == tipo and t.get('nivel', 'MT') == 'MT'
                for f in t['filas'] if _n(f['origen']) == _n(material)]
    propias = filas('tension')
    candidatas = sorted({float(f['seccion_mm2']) for f in propias or filas('tecnologia')})
    # Las tablas de tensión no bajan de la menor sección a la que llevan el material (16 mm2 en NYSY y N2YSY).
    destinos = [float(v) for f in propias for v in f['valores'] if isinstance(v, (int, float))]
    if destinos:
        candidatas = sorted({s for s in candidatas if s >= min(destinos)} | set(destinos))
    if not candidatas:
        raise VnrGuiaError(f'el Anexo 6 no trae secciones de {material} en MT para pasarlo de {texto_kv(kv)} a '
                           f'{texto_kv(destino_kv)}')
    objetivo = seccion_mm2 * kv / destino_kv
    return min(candidatas, key=lambda s: (abs(s - objetivo), -s))


# ============================================================== zonas históricas y calles angostas (RF-120)
#: 108:RF-147: la distancia horizontal de seguridad de MT a edificaciones (CNE-Suministro 2011, Tabla 234-1).
REGLA_DISTANCIA_CNE = 'cne.distancias_seguridad.edificaciones.horizontal_mt_m'


def distancia_minima_de_seguridad(registro: RegistroNormativo, fecha: str | None = None) -> tuple[float, str]:
    """108:RF-147 (art. 44.1): la distancia mínima de seguridad que decide si una calle angosta la cumple, con su cita."""
    v = registro.regla(REGLA_DISTANCIA_CNE, fecha)
    return float(v.regla.valor), f'{v.norma.acto}, {v.regla.articulo_o_anexo}'


def en_poligono(x: float, y: float, poligono: Sequence[tuple[float, float]]) -> bool:
    dentro = False
    n = len(poligono)
    for i in range(n):
        (ax, ay), (bx, by) = poligono[i], poligono[(i + 1) % n]
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / ((by - ay) or 1e-12) + ax:
            dentro = not dentro
    return dentro


def _dist_segmento(x, y, ax, ay, bx, by) -> float:
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    u = 0.0 if l2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / l2))
    return math.hypot(x - ax - u * dx, y - ay - u * dy)


class Especiales:
    """108:RF-120: dice si un punto está en una zona histórica o monumental (art. 43: dentro de un polígono de
    ``catZonaMonumental``) o en una calle angosta (art. 44.1: el eje de una vía de ancho declarado mayor que 0 y no
    mayor que el de la regla pasa a no más de su propio ancho del punto). Las vías van en una rejilla de 100 m: el
    expediente trae decenas de miles.

    108:RF-147: con ``distancia_minima_m`` (la del CNE), la calle angosta solo cuenta si no se puede cumplir esa
    distancia (art. 44.1): lo que queda hasta la fachada es medio ancho de la vía menos la distancia del punto a su eje.
    ``cumplen`` cuenta los puntos de calles angostas que la cumplen y por eso se adaptan como en cualquier calle."""

    CELDA = 100.0

    def __init__(self, monumentales: Iterable[Sequence[tuple[float, float]]],
                 vias: Iterable[tuple[float, Sequence[tuple[float, float]]]], ancho_max_m: float,
                 distancia_minima_m: float | None = None):
        self.distancia_minima_m = distancia_minima_m
        self.cumplen = 0
        self.poligonos = [(tuple(p), (min(a for a, _ in p), min(b for _, b in p), max(a for a, _ in p),
                                      max(b for _, b in p))) for p in monumentales if len(p) >= 3]
        self.rejilla: dict[tuple[int, int], list] = defaultdict(list)
        self.vias = 0
        for ancho, eje in vias:
            if not (0 < ancho <= ancho_max_m) or len(eje) < 2:
                continue
            self.vias += 1
            for (ax, ay), (bx, by) in zip(eje, eje[1:]):
                seg = (ax, ay, bx, by, ancho)
                for i in range(int((min(ax, bx) - ancho) // self.CELDA), int((max(ax, bx) + ancho) // self.CELDA) + 1):
                    for j in range(int((min(ay, by) - ancho) // self.CELDA),
                                   int((max(ay, by) + ancho) // self.CELDA) + 1):
                        self.rejilla[(i, j)].append(seg)

    def __bool__(self) -> bool:
        return bool(self.poligonos) or bool(self.vias)

    def __call__(self, x: float | None, y: float | None) -> str:
        if x is None or y is None:
            return ''
        for p, (x0, y0, x1, y1) in self.poligonos:
            if x0 <= x <= x1 and y0 <= y <= y1 and en_poligono(x, y, p):
                return 'historica'
        cumple = False
        for ax, ay, bx, by, ancho in self.rejilla.get((int(x // self.CELDA), int(y // self.CELDA)), ()):
            d = _dist_segmento(x, y, ax, ay, bx, by)
            if d > ancho:
                continue
            if self.distancia_minima_m is None or ancho / 2.0 - d < self.distancia_minima_m:
                return 'calle_angosta'
            cumple = True
        self.cumplen += cumple
        return ''


def ancho_de_calle_angosta(registro: RegistroNormativo, fecha: str | None = None) -> tuple[float, str]:
    v = registro.regla('vnr.adaptacion.calles_angostas', fecha)
    return float(v.regla.valor['ancho_calle_max_m']), f'{v.norma.acto}, {v.regla.articulo_o_anexo}'


# ============================================================== mapa de densidad (RF-113) y Anexo 4 (RF-121)
def mapa_geojson(mt: Zonificacion, bt: Zonificacion, *, crs: str = '') -> dict:
    """108:RF-113 (art. 22.7): los dos mapas de densidad de carga como se entregan: cada cuadrícula, de MT y de BT,
    con su origen, su lado, su zona (y la de su densidad si la predominante la cambió), su densidad, su demanda y sus
    SED, en coordenadas UTM del expediente."""
    features = []
    for z in (mt, bt):
        for c in z.cuadriculas:
            x0, y0, lado = float(c.x0), float(c.y0), float(c.lado_m)
            features.append({
                'type': 'Feature',
                'geometry': {'type': 'Polygon', 'coordinates': [[[x0, y0], [x0 + lado, y0], [x0 + lado, y0 + lado],
                                                                 [x0, y0 + lado], [x0, y0]]]},
                'properties': {'mapa': z.mapa, 'origen_x': x0, 'origen_y': y0, 'lado_m': lado, 'zona': c.zona,
                               'zona_calculada': c.zona_calculada or c.zona,
                               'densidad_mw_km2': round(c.densidad_mw_km2, 6), 'demanda_kw': round(c.demanda_kw, 3),
                               'seds': list(c.seds)}})
    salida = {'type': 'FeatureCollection', 'features': features,
              'citas': {**mt.citas, **bt.citas}}
    if crs:
        salida['crs'] = {'type': 'name', 'properties': {'name': crs}}
    return salida


_ZONA_T30 = {'Alta 1': '1', 'Alta 2': '2', 'Media': 'M', 'Baja': 'B'}


def codigo_de_zona(zona: str, corrosivo: bool, sector: str, anexo2: Mapping) -> str:
    """108:RF-121: el código de la zona de adaptación de la Tabla N° 30 del Anexo 3: MA, 1N/1C, 2N/2C, MN/MC y BN/BC en
    el sector urbano de alta densidad, que se adapta por zonas (arts. 23 a 27); ZN/ZC («otros») en los demás."""
    if sector != 'urbano_alta':
        codigo = 'ZC' if corrosivo else 'ZN'
    elif zona == 'Muy Alta':
        codigo = 'MA'
    else:
        codigo = _ZONA_T30.get(zona, '') + ('C' if corrosivo else 'N')
    if codigo not in (anexo2.get('zonas_adaptacion') or {}):
        raise VnrGuiaError(f'zona «{zona}» sin código en la Tabla N° 30 del Anexo 3')
    return codigo
