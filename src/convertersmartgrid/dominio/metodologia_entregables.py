"""La metodología de cada entregable, leída de la biblioteca normativa: un solo punto para los agentes, el gemelo, los
optimizadores y el asistente (114:RF-68 a RF-70).

Por qué existe. El 2026-12-03 el usuario pidió que «el LLM, los MADRL, los algoritmos avanzados, PINN y otros» conozcan
«su propia normativa y metodología de cálculo de VAD, PIDE, PIT, VNR». La biblioteca ya tenía las reglas citadas y las
usaban los módulos del PIT, del VAD y del VNR, pero los agentes de obras medían con los límites del perfil
(``estudios``) y costeaban con un banco y un km de terna sueltos, y el gemelo juzgaba con los mismos límites del perfil.

Aquí no se copia ninguna cifra: cada entregable dice QUÉ claves de la biblioteca forman su metodología (la tasa, la vida
útil, el horizonte, el criterio de selección, la fuente de costos, las tolerancias de tensión, la cargabilidad) y su
secuencia de cálculo; los valores, la norma, el artículo y si obligan los da el registro en la fecha del estudio. Una
clave que falta o es ambigua es un hueco nombrado, nunca un valor del código (114:RF-69). Las claves del PIT son las de
``dominio/pit/norma.py`` y ``adaptadores/pit/diagnostico.py``.

La cita de cada regla tiene la forma ``normativa:<acto>#<clave>``, la misma de los fragmentos del asistente
(``aplicacion/asistente/corpus_normativo.py``): así una respuesta del asistente y un episodio de un agente citan igual.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .pit import norma as norma_pit
from .registro_normativo import RegistroError, RegistroNormativo, regla_remitida

ENTREGABLES = ('pit', 'pide', 'vad', 'vnr', 'estudios')
#: Prefijo de una cita normativa, el de ``corpus_normativo.PREFIJO``.
PREFIJO_CITA = 'normativa:'

R_NIVELES = 'pit.diagnostico.niveles_tension_rangos_kv'
R_NTCSE = 'calidad.tension.tolerancia_ntcse'
R_NTCSER = 'calidad.tension.tolerancia_ntcser'
R_FU = 'pit.factor_utilizacion_max'
R_AREA15 = 'pit.area15.criterios_desempeno'
R_COYM = 'pit.coym_pct'

#: 114:RF-78: el orden de la escalera del PIT, de la obra más barata a la mayor, como la de distribución (bancos,
#: sección, terna, regulador, SET nueva; 042, 098:RF-45): la compensación reactiva, el transformador en paralelo en la
#: SET (su ampliación), la terna en paralelo de la línea y, al final, la SET nueva.
ESCALONES_PIT = ('compensacion', 'transformador', 'terna', 'set_nueva')

_COMUNES_TENSION = {'niveles_tension': R_NIVELES, 'tolerancia_tension': R_NTCSE}

#: Por entregable, cada aspecto de su metodología y la clave de la biblioteca que lo da.
ASPECTOS: dict[str, dict[str, str]] = {
    'pit': {
        'tasa_actualizacion': 'pit.tasa_actualizacion',
        'vida_util_anios': 'pit.vida_util_anios',
        'horizonte_alternativas_anios': norma_pit.HORIZONTE,
        'horizonte_demanda_anios': 'pit.horizonte_demanda_anios',
        'anios_programacion': norma_pit.ANIOS,
        'criterio_seleccion': 'pit.criterio_alternativas',
        'costo_total': 'pit.costo_total',
        'coym': R_COYM,
        'coym_metodo': 'pit.coym_metodo',
        'fuente_costos': 'pit.reserva.costo_fuente',
        'segunda_alternativa_max_pct': 'pit.reemplazo_segunda_alternativa_max_pct',
        'criterio_tension': 'pit.diagnostico.tension_criterio',
        'cargabilidad_at_mat': R_FU,
        'n_1': norma_pit.N1,
        'factor_potencia_mt': norma_pit.FACTOR_POTENCIA,
        'reserva_metodo': 'pit.reserva.metodo',
        **_COMUNES_TENSION,
    },
    'pide': {
        'tasa_actualizacion': 'vad.tasa_actualizacion',
        'vida_util_anios': 'vad.vida_util_anios',
        'frc': 'vad.frc',
        'anios': 'vad.pide.anios',
        'formula': 'vad.formula.pide_ajustado',
        'alcance': 'vinculo.pide.alcance',
        'presentacion': 'vinculo.pide.estudio_antes_del_vad',
        'criterios_priorizacion': 'vinculo.pide.criterios_en_consulta',
        'tolerancia_tension_ser': R_NTCSER,
        **_COMUNES_TENSION,
    },
    'vad': {
        'tasa_actualizacion': 'vad.tasa_actualizacion',
        'vida_util_anios': 'vad.vida_util_anios',
        'frc': 'vad.frc',
        'modelo_urbano': 'vad.anexo5.metodo',
        'modelo_rural': 'vad.anexo6.sed',
        # 108:RF-45: las etapas del numeral 4.1 del TdR, que ordenan la secuencia del VAD (SECUENCIA_POR_ETAPA).
        'etapas': 'vad.etapas',
        'tolerancia_tension_ser': R_NTCSER,
        **_COMUNES_TENSION,
    },
    # 108:RF-60, RF-70: el procedimiento de la Guía del VNR (RCD 232-2017-OS/CD) en su orden, del art. 9 al art. 20; la
    # web, los agentes y el asistente lo leen de aquí (orden del usuario del 2026-12-06).
    'vnr': {
        'vigencia': 'vnr.guia.vigencia',
        'identificadores': 'vnr.informacion.identificadores',
        'datos_altas_bajas': 'vnr.informacion.altas_bajas',
        'utm_zonas': 'vnr.informacion.utm_zonas',
        'fecha_corte': 'vnr.remision.fecha',
        'validacion': 'vnr.validacion.previa',
        'etapas': 'vnr.procedimiento.etapas',
        'costos': 'vnr.valorizacion.costos_ie',
        'componentes': 'vnr.costos_estandar.componentes',
        'instalaciones': 'vnr.costos_estandar.instalaciones',
        'md_anio': 'vnr.md.anio',
        'cuadriculas': 'vnr.cuadricula.lados_m',
        'zonas': 'vnr.zonas.densidad',
        'zonificacion': 'vnr.zonificacion.proceso',
        'mapas': 'vnr.zonificacion.mapas',
        'metrado': 'vnr.valorizacion.metrado_adaptado',
        'ine': 'vnr.adaptacion.ine',
        'formula': 'vnr.formula',
        'altas_bajas': 'vnr.altas_bajas.etapas',
        'formatos': 'vnr.remision.formatos',
    },
    'estudios': {
        'tolerancia_tension_ser': R_NTCSER,
        'cargabilidad_at_mat': R_FU,
        'n_1': norma_pit.N1,
        **_COMUNES_TENSION,
    },
}

#: La secuencia de cálculo de cada entregable: (texto del paso, aspectos que usa).
SECUENCIAS: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    'pit': (
        ('proyectar la demanda del área a su horizonte y tomar los años de la programación',
         ('horizonte_demanda_anios', 'anios_programacion', 'factor_potencia_mt')),
        ('diagnosticar cada año: tensión por barra según su nivel y la NTCSE, cargabilidad de líneas y SET de AT y MAT '
         'con el factor de utilización, N-1 donde la demanda lo exige',
         ('niveles_tension', 'criterio_tension', 'tolerancia_tension', 'cargabilidad_at_mat', 'n_1')),
        ('proponer las obras con la escalera de módulos estándar (compensación, transformador, terna, SET nueva), cada '
         'una con su módulo de la Base de Datos de Módulos Estándar vigente',
         ('fuente_costos',)),
        ('valorar cada alternativa: inversión de sus módulos, COyM como porcentaje de la inversión por ubicación y nivel, '
         'pérdidas', ('coym', 'coym_metodo', 'costo_total')),
        ('elegir la de mínimo costo total en valor presente dentro del horizonte de comparación, a la tasa de la LCE',
         ('criterio_seleccion', 'horizonte_alternativas_anios', 'tasa_actualizacion', 'vida_util_anios',
          'segunda_alternativa_max_pct')),
        ('evaluar la reserva compartida por la reducción del valor esperado de la ENS', ('reserva_metodo',)),
    ),
    'pide': (
        ('acotar el plan a las clases de obra que admite la ley', ('alcance', 'presentacion')),
        ('diagnosticar la red de distribución con la NTCSE (la NTCSER en los SER)',
         ('niveles_tension', 'tolerancia_tension', 'tolerancia_tension_ser')),
        ('proponer las obras con la escalera de distribución y su costo de módulos estándar', ()),
        ('anualizar con la tasa de la LCE y la vida útil (FRC) en los años del PIDE',
         ('tasa_actualizacion', 'vida_util_anios', 'frc', 'anios')),
        ('ajustar el VAD con la fórmula del PIDE', ('formula',)),
        ('priorizar con los criterios del proyecto prepublicado, como referencia', ('criterios_priorizacion',)),
    ),
    'vad': (
        ('diagnosticar la calidad con la NTCSE (la NTCSER en los SER)',
         ('niveles_tension', 'tolerancia_tension', 'tolerancia_tension_ser')),
        ('optimizar la red urbana con el modelo geométrico y la rural con el georreferenciado',
         ('modelo_urbano', 'modelo_rural')),
        ('anualizar con la tasa de la LCE y la vida útil', ('tasa_actualizacion', 'vida_util_anios', 'frc')),
    ),
    'vnr': (
        ('reunir la información técnica y geográfica de las instalaciones: identificadores únicos en su tabla, fechas de '
         'puesta en servicio y de retiro, coordenadas UTM de una sola zona', ('identificadores', 'datos_altas_bajas',
                                                                               'utm_zonas')),
        ('fijar la fecha de corte (31 de diciembre del año anterior al de remisión) y el plazo de remisión, en la '
         'vigencia de la guía', ('fecha_corte', 'vigencia')),
        ('validar la información antes de remitirla; el regulador la valida, la verifica en campo y observa',
         ('validacion', 'etapas')),
        ('tomar los costos estándar de inversión de la última fijación por sector típico, con sus componentes',
         ('costos', 'componentes', 'instalaciones')),
        ('zonificar por densidad de carga con la máxima demanda del año previo: cuadrículas, zonas y mapas de MT y BT',
         ('md_anio', 'cuadriculas', 'zonas', 'zonificacion', 'mapas')),
        ('adaptar el metrado con los criterios del sector típico y adaptar las instalaciones no eléctricas',
         ('metrado', 'ine')),
        ('calcular el VNR al 31 de diciembre con su fórmula', ('formula',)),
        ('determinar las altas y bajas del año', ('altas_bajas',)),
        ('entregar los formatos A1, B1, C1 y D1', ('formatos',)),
    ),
    'estudios': (
        ('juzgar la tensión de cada barra con la tolerancia de su nivel',
         ('niveles_tension', 'tolerancia_tension', 'tolerancia_tension_ser')),
        ('juzgar la cargabilidad: factor de utilización en AT y MAT; la de MT, del perfil', ('cargabilidad_at_mat',)),
        ('aplicar el N-1 donde la demanda lo exige', ('n_1',)),
    ),
}


#: 108:RF-45: con la regla de las etapas del TdR, la secuencia del VAD es la del numeral 4.1, etapa por etapa; cada etapa
#: suma los aspectos que la biblioteca da para ella (las tolerancias y los modelos en la II, la anualidad en la IV). Usuario,
#: 2026-12-06: «el VAD también tiene su norma de metodología y procedimientos»; antes el asistente respondía «¿cómo se
#: elabora el VAD?» con tres pasos de cálculo sin las etapas ni sus numerales.
SECUENCIA_POR_ETAPA: dict[str, tuple[str, tuple[str, ...]]] = {
    'I': ('reunir la información de la empresa en los formatos con prefijo A del Anexo N° 2', ()),
    'II': ('diagnosticar la calidad con la NTCSE (la NTCSER en los SER) y optimizar la red urbana con el modelo '
           'geométrico y la rural con el georreferenciado; sus análisis van en los formatos con prefijo B',
           ('niveles_tension', 'tolerancia_tension', 'tolerancia_tension_ser', 'modelo_urbano', 'modelo_rural')),
    'III': ('evaluar los cargos adicionales: innovación, SMI, reajuste por calidad y el PIDE aprobado (FONAFE)', ()),
    'IV': ('determinar el VAD por sistema y ponderarlo a nivel empresa, anualizando con la tasa de la LCE y la vida útil',
           ('tasa_actualizacion', 'vida_util_anios', 'frc')),
}


def _secuencia_por_etapas(entregable: str, reglas: Mapping[str, 'Cita']) -> tuple['Paso', ...] | None:
    """La secuencia del VAD desde ``vad.etapas``; ``None`` si no hay la regla o no es una lista de etapas."""
    cita = reglas.get('etapas') if entregable == 'vad' else None
    if cita is None or not isinstance(cita.valor, list):
        return None
    pasos = []
    for e in cita.valor:
        if not isinstance(e, Mapping):
            return None
        numero = str(e.get('numero', ''))
        extra, aspectos = SECUENCIA_POR_ETAPA.get(numero, ('', ()))
        texto = f"Etapa {numero} (numeral {e.get('numeral', '')} del TdR): {e.get('nombre', '')}" + (
            f'; {extra}' if extra else '')
        pasos.append(Paso(len(pasos) + 1, texto, ('etapas',) + aspectos))
    return tuple(pasos) or None


class MetodologiaError(ValueError):
    """Un entregable que no existe; el mensaje dice los que hay."""


@dataclass(frozen=True)
class Cita:
    """Una regla de la metodología tal como la usa quien la aplica."""

    aspecto: str
    clave: str
    acto: str
    articulo: str
    valor: Any
    obligatoria: bool
    estado: str
    #: Si la clave remite a otra (``mismas_que``), la que da el valor; vacío si no remite.
    principal: str = ''

    @property
    def fuente(self) -> str:
        return f'{PREFIJO_CITA}{self.acto}#{self.clave}'

    def como_dict(self) -> dict[str, Any]:
        return {'aspecto': self.aspecto, 'clave': self.clave, 'norma': self.acto, 'articulo': self.articulo,
                'valor': self.valor, 'obligatoria': self.obligatoria, 'estado': self.estado,
                'principal': self.principal, 'fuente': self.fuente}


@dataclass(frozen=True)
class Paso:
    orden: int
    texto: str
    aspectos: tuple[str, ...]


@dataclass(frozen=True)
class Metodologia:
    entregable: str
    fecha: str | None
    reglas: Mapping[str, Cita]
    huecos: tuple[str, ...]
    secuencia: tuple[Paso, ...]

    def valor(self, aspecto: str) -> Any:
        """El valor del aspecto, o ``None`` si es un hueco."""
        c = self.reglas.get(aspecto)
        return None if c is None else c.valor

    def cita(self, aspecto: str) -> str | None:
        c = self.reglas.get(aspecto)
        return None if c is None else c.fuente

    def citas(self, aspectos: tuple[str, ...] | None = None) -> tuple[str, ...]:
        """Las citas de los aspectos pedidos (de todos, sin pedir), sin repetir y en orden."""
        quienes = self.reglas if aspectos is None else {a: self.reglas[a] for a in aspectos if a in self.reglas}
        return tuple(sorted({c.fuente for c in quienes.values()}))

    def como_dict(self) -> dict[str, Any]:
        return {'entregable': self.entregable, 'fecha': self.fecha,
                'reglas': {a: c.como_dict() for a, c in sorted(self.reglas.items())},
                'huecos': list(self.huecos),
                'secuencia': [{'orden': p.orden, 'texto': p.texto, 'aspectos': list(p.aspectos),
                               'citas': list(self.citas(p.aspectos))} for p in self.secuencia]}


def metodologia(registro: RegistroNormativo, entregable: str, fecha: str | None = None) -> Metodologia:
    """La metodología de ``entregable`` en ``fecha`` (114:RF-68, RF-69): cada aspecto con su regla vigente, siguiendo las
    remisiones ``mismas_que`` (la tasa del VAD y del PIDE es la del art. 79 de la LCE), y lo que falta como hueco."""
    if entregable not in ASPECTOS:
        raise MetodologiaError(f'el entregable {entregable!r} no existe; los hay: {", ".join(ENTREGABLES)}')
    reglas: dict[str, Cita] = {}
    huecos: list[str] = []
    for aspecto, clave in ASPECTOS[entregable].items():
        try:
            r = regla_remitida(registro, clave, fecha)
        except RegistroError as exc:
            huecos.append(f'{aspecto}: {exc}')
            continue
        principal = r.principal.regla.clave if r.principal is not r.remision else ''
        reglas[aspecto] = Cita(aspecto, clave, r.remision.norma.acto, r.remision.regla.articulo_o_anexo, r.valor,
                               r.obligatoria, r.remision.estado, principal)
    secuencia = _secuencia_por_etapas(entregable, reglas) or tuple(
        Paso(i + 1, texto, aspectos) for i, (texto, aspectos) in enumerate(SECUENCIAS[entregable]))
    return Metodologia(entregable, fecha, reglas, tuple(huecos), secuencia)


# ------------------------------------------------------------------ límites por nivel de tensión (114:RF-70)
def _en_rango(kv: float, r: Mapping[str, Any]) -> bool:
    if 'kv' in r:
        return any(abs(kv - float(x)) < 1e-6 for x in r['kv'])
    ok = True
    if 'desde_kv' in r:
        ok &= kv >= float(r['desde_kv'])
    if 'mayor_que_kv' in r:
        ok &= kv > float(r['mayor_que_kv'])
    if 'menor_que_kv' in r:
        ok &= kv < float(r['menor_que_kv'])
    if 'hasta_kv' in r:
        ok &= kv <= float(r['hasta_kv'])
    return ok


def nivel_de_tension(registro: RegistroNormativo, kv: float, fecha: str | None = None) -> tuple[str | None, Cita | None]:
    """El nivel (MAT, AT, MT, BT) de ``kv`` según los rangos de la biblioteca, con su cita; ``(None, None)`` sin la
    regla o si ``kv`` no cae en ninguno (una barra de 150 kV no es MAT ni AT por los rangos del Anexo)."""
    try:
        r = registro.regla(R_NIVELES, fecha)
    except RegistroError:
        return None, None
    cita = Cita('niveles_tension', R_NIVELES, r.norma.acto, r.regla.articulo_o_anexo, r.regla.valor, r.obligatoria,
                r.estado)
    for nivel, rango in (r.regla.valor or {}).items():
        if isinstance(rango, Mapping) and _en_rango(float(kv), rango):
            return str(nivel), cita
    return None, cita


@dataclass(frozen=True)
class LimitesNorma:
    """Los límites de una barra o red de ``kv``: lo que la norma no da es ``None`` y su hueco lo nombra."""

    kv: float
    nivel: str | None
    tension_min_pu: float | None
    tension_max_pu: float | None
    cargabilidad_max_pct: float | None
    #: La cargabilidad admitida en N-1: solo el Área 15 la da (sobrecargas no permitidas).
    cargabilidad_n1_pct: float | None = None
    citas: tuple[Cita, ...] = ()
    huecos: tuple[str, ...] = field(default_factory=tuple)

    def fuentes(self) -> tuple[str, ...]:
        return tuple(sorted({c.fuente for c in self.citas}))


def _cita(registro: RegistroNormativo, aspecto: str, clave: str, fecha: str | None) -> Cita | None:
    try:
        r = registro.regla(clave, fecha)
    except RegistroError:
        return None
    return Cita(aspecto, clave, r.norma.acto, r.regla.articulo_o_anexo, r.regla.valor, r.obligatoria, r.estado)


def limites_por_nivel(registro: RegistroNormativo, kv: float, *, ser: bool = False, area15: bool = False,
                      fecha: str | None = None) -> LimitesNorma:
    """Los límites de la norma para una red de ``kv`` (114:RF-70).

    - Tensión: la tolerancia de la NTCSE en el punto de entrega (num. 5.1.2: ±5 % en todos los niveles); en un sistema
      eléctrico rural (``ser``), la de la NTCSER (num. 4.1.2: ±6 % en MT, ±7,5 % en BT), que en AT y MAT no da ninguna
      y queda como hueco, sin tomar la de la NTCSE (como ``diagnostico._tolerancia`` del PIT).
    - Cargabilidad: en AT y MAT, el factor de utilización máximo de la Norma Tarifas (art. 12.1.6: 1,0 en operación
      normal, líneas y SET). En MT y BT la biblioteca no trae ninguna: hueco, y la da el perfil (rotulada así).
    - En N-1, solo el Área 15 (``area15``) da la sobrecarga admitida («no permitidas», RM 129-2009, art. 10).
    """
    nivel, c_nivel = nivel_de_tension(registro, kv, fecha)
    citas: list[Cita] = [c_nivel] if c_nivel is not None else []
    huecos: list[str] = []
    if nivel is None:
        huecos.append(f'{kv:g} kV: sin nivel de tensión en la biblioteca ({R_NIVELES})')
        return LimitesNorma(float(kv), None, None, None, None, None, tuple(citas), tuple(huecos))
    vmin = vmax = None
    clave = R_NTCSER if ser else R_NTCSE
    c = _cita(registro, 'tolerancia_tension_ser' if ser else 'tolerancia_tension', clave, fecha)
    if c is None:
        huecos.append(f'tensión: la biblioteca no trae {clave}')
    else:
        tol = (c.valor or {}).get(nivel) if ser else (c.valor or {}).get('general')
        if tol is None:
            huecos.append(f'tensión: {c.acto} no da tolerancia en {nivel}' + (' (la NTCSER solo en MT y BT)' if ser else ''))
        else:
            vmin, vmax = 1.0 - float(tol), 1.0 + float(tol)
            citas.append(c)
    carga = None
    if nivel in ('AT', 'MAT'):
        c = _cita(registro, 'cargabilidad_at_mat', R_FU, fecha)
        if c is None:
            huecos.append(f'cargabilidad: la biblioteca no trae {R_FU}')
        else:
            carga = float(c.valor) * 100.0
            citas.append(c)
    else:
        huecos.append(f'cargabilidad en {nivel}: la biblioteca no la trae; la da el perfil')
    carga_n1 = None
    if area15:
        c = _cita(registro, 'cargabilidad_n1', R_AREA15, fecha)
        sobre = ((c.valor or {}).get('sobrecargas') or {}) if c is not None else {}
        if c is not None and str(sobre.get('emergencia') or '').casefold().startswith('no permitida'):
            carga_n1 = 100.0
            citas.append(c)
        else:
            huecos.append(f'cargabilidad en N-1: la biblioteca no trae {R_AREA15} con las sobrecargas de emergencia')
    else:
        huecos.append('cargabilidad en N-1: fuera del Área 15 la biblioteca no la trae')
    return LimitesNorma(float(kv), nivel, vmin, vmax, carga, carga_n1, tuple(citas), tuple(huecos))


# ------------------------------------------------------------------ criterios del N-1 (114 T43, RF-69, RF-70)
#: La redundancia N-1 se exige por encima de esta demanda (num. 12.3.1 de la Norma Tarifas, texto de la RCD 018-2018).
R_N1_DEMANDA = 'pit.n1_demanda_min_mw'
#: Los criterios N-1 que declara el estudio del PIT de un área (Vol. IV del AD8), registrados solo como referencia.
R_N1_REFERENCIA = 'pit.n1.criterios_desempeno_referencia'
#: Las lecciones de los pronunciamientos de Osinergmin (IT 595 a 601-2026-GRT), una clave por lección.
PREFIJO_LECCIONES = 'pit.leccion_osinergmin.'
#: Origen de los límites del N-1: la norma que obliga, una referencia rotulada o ninguno (hueco).
ORIGENES_N1 = ('norma', 'referencia', 'hueco')


@dataclass(frozen=True)
class CriteriosN1:
    """Los límites con que se juzga una contingencia N-1 en una red de ``kv``, con su origen y su rótulo.

    ``origen`` es ``norma`` si los da una regla que obliga (el Área 15, RM 129-2009), ``referencia`` si los da una
    regla que no obliga (la propuesta del AD8, o la RM 129 sin vigencia comprobada) y ``hueco`` si ninguna; en ese caso
    los límites son ``None`` y ``huecos`` lo nombra (114:RF-69). Nunca hay un valor del código."""

    kv: float
    origen: str
    tension_min_pu: float | None
    tension_max_pu: float | None
    cargabilidad_max_pct: float | None
    #: El rótulo con que se muestran los límites que no obligan: el acto y su motivo de ``solo_referencia``.
    rotulo: str = ''
    #: La demanda desde la que se exige la redundancia N-1 (MW), con su cita; ``None`` si la biblioteca no la trae.
    demanda_min_mw: float | None = None
    citas: tuple[Cita, ...] = ()
    huecos: tuple[str, ...] = ()
    #: Las lecciones de Osinergmin vigentes en la fecha: clave, acto, lección, a qué se aplica y su fuente.
    lecciones: tuple[Mapping[str, Any], ...] = ()

    @property
    def completos(self) -> bool:
        """Con tensión y carga: se puede armar la vara del N-1 sin suponer nada."""
        return None not in (self.tension_min_pu, self.tension_max_pu, self.cargabilidad_max_pct)

    def fuentes(self) -> tuple[str, ...]:
        return tuple(sorted({c.fuente for c in self.citas}))

    def como_dict(self) -> dict[str, Any]:
        return {'kv': self.kv, 'origen': self.origen, 'tension_min_pu': self.tension_min_pu,
                'tension_max_pu': self.tension_max_pu, 'cargabilidad_max_pct': self.cargabilidad_max_pct,
                'rotulo': self.rotulo, 'demanda_min_mw': self.demanda_min_mw, 'fuentes': list(self.fuentes()),
                'huecos': list(self.huecos), 'lecciones': [dict(x) for x in self.lecciones]}


def _emergencia_area15(valor: Mapping[str, Any], kv: float) -> tuple[float, float] | None:
    """El rango de emergencia de la RM 129-2009 (art. 10) para ``kv``: el tramo con ``desde_kv``/``hasta_kv`` que lo
    contiene; entre 138 y 220 kV no hay ninguno (decisión del registro) y queda hueco."""
    for tramo in valor.get('emergencia_pu') or ():
        if isinstance(tramo, Mapping) and _en_rango(float(kv), tramo) and len(tramo.get('rango') or ()) == 2:
            lo, hi = tramo['rango']
            return float(lo), float(hi)
    return None


def lecciones_osinergmin(registro: RegistroNormativo, fecha: str | None = None,
                         aplica_a: str | None = None) -> tuple[dict[str, Any], ...]:
    """Las lecciones de los pronunciamientos de Osinergmin vigentes en ``fecha`` (``pit.leccion_osinergmin.*``), en
    orden de su clave; con ``aplica_a``, solo las que dicen aplicarse ahí (``n1``, ``escalera``, ``agentes_obras``…).
    Cada una con su acto y su fuente para citarla; ninguna obliga (114 T43)."""
    out = []
    for norma in registro.normas.values():
        if not norma.vigente_en(fecha):
            continue
        for r in norma.reglas:
            if not r.clave.startswith(PREFIJO_LECCIONES) or not isinstance(r.valor, Mapping):
                continue
            ambitos = tuple(r.valor.get('aplica_a') or ())
            if aplica_a is not None and aplica_a not in ambitos:
                continue
            out.append({'clave': r.clave, 'acto': norma.acto, 'leccion': r.valor.get('leccion', ''),
                        'aplica_a': list(ambitos), 'comprobacion': r.valor.get('comprobacion', ''),
                        'pagina': r.pagina, 'lineas': r.lineas, 'fuente': f'{PREFIJO_CITA}{norma.acto}#{r.clave}'})
    return tuple(sorted(out, key=lambda x: x['clave']))


def criterios_n1(registro: RegistroNormativo, kv: float, *, area15: bool = False,
                 fecha: str | None = None) -> CriteriosN1:
    """Los criterios del N-1 para una red de ``kv`` según la biblioteca (114 T43; RF-69, RF-70).

    - En el Área de Demanda 15 (``area15``), los de la RM 129-2009-MEM/DM (art. 10, por la remisión del num. 12.3.2 de
      la Norma Tarifas): la tensión de emergencia de su tramo de kV y las sobrecargas «no permitidas» (100 %).
    - Fuera de ella, la Norma Tarifas no da rangos ni sobrecarga: se usan, rotulados como referencia, los que el registro
      trae como tal (``pit.n1.criterios_desempeno_referencia``: ±10 % de la tensión operativa y hasta 120 %, de la
      propuesta del PIT del AD8), y si no los trae, hueco.
    - Siempre, la demanda desde la que se exige la redundancia (``pit.n1_demanda_min_mw``) y las lecciones de Osinergmin
      que se aplican al N-1."""
    citas: list[Cita] = []
    huecos: list[str] = []
    vmin = vmax = carga = None
    origen, rotulo = 'hueco', ''
    if area15:
        c = _cita(registro, 'criterios_n1', R_AREA15, fecha)
        rango = _emergencia_area15(c.valor or {}, kv) if c is not None else None
        sobre = ((c.valor or {}).get('sobrecargas') or {}) if c is not None else {}
        if c is None:
            huecos.append(f'N-1 en el Área 15: la biblioteca no trae {R_AREA15}')
        else:
            if rango is None:
                huecos.append(f'tensión en N-1: {c.acto} no da rango de emergencia para {kv:g} kV')
            else:
                vmin, vmax = rango
            if str(sobre.get('emergencia') or '').casefold().startswith('no permitida'):
                carga = 100.0
            else:
                huecos.append(f'cargabilidad en N-1: {c.acto} no da las sobrecargas de emergencia')
            citas.append(c)
            origen = 'norma' if c.obligatoria else 'referencia'
            if not c.obligatoria:
                rotulo = f'referencia: {c.acto} ({c.estado}), no obliga en la fecha'
    else:
        c = _cita(registro, 'criterios_n1', R_N1_REFERENCIA, fecha)
        if c is None:
            huecos.append(f'N-1 fuera del Área 15: la Norma Tarifas no da rangos ni sobrecarga y la biblioteca no trae '
                          f'{R_N1_REFERENCIA}')
        else:
            v = c.valor or {}
            if v.get('tension_desviacion_pu') is not None:
                d = float(v['tension_desviacion_pu'])
                vmin, vmax = 1.0 - d, 1.0 + d
            else:
                huecos.append(f'tensión en N-1: {c.acto} no da la desviación admitida')
            if v.get('sobrecarga_max_pct') is not None:
                carga = float(v['sobrecarga_max_pct'])
            else:
                huecos.append(f'cargabilidad en N-1: {c.acto} no da la sobrecarga admitida')
            citas.append(c)
            # Una propuesta de otra empresa nunca obliga (su norma es solo de referencia): se rotula siempre.
            origen = 'norma' if c.obligatoria else 'referencia'
            motivo = registro.norma(c.acto).solo_referencia
            rotulo = '' if c.obligatoria else f'referencia: {c.acto}' + (f' ({motivo})' if motivo else '')
    demanda = None
    c = _cita(registro, 'redundancia_n1', R_N1_DEMANDA, fecha)
    if c is None:
        huecos.append(f'redundancia N-1: la biblioteca no trae {R_N1_DEMANDA}')
    else:
        demanda = float(c.valor)
        citas.append(c)
    return CriteriosN1(float(kv), origen, vmin, vmax, carga, rotulo, demanda, tuple(citas), tuple(huecos),
                       lecciones_osinergmin(registro, fecha, aplica_a='n1'))


# ------------------------------------------------------------------ valor presente de la metodología (114:RF-73)
def factor_valor_presente(tasa: float, horizonte_anios: int, coym_pct: float | None = None) -> float:
    """Lo que vale en valor presente, al horizonte y a la tasa del entregable, una unidad de inversión con su COyM anual
    (``coym_pct`` % de la inversión desde el año 1, como el flujo del PIT: 11.3 de la RCD 217-2013). Sin COyM, 1."""
    if tasa <= -1 or horizonte_anios < 0:
        raise MetodologiaError(f'tasa {tasa} u horizonte {horizonte_anios} imposibles')
    anualidades = sum((1.0 + tasa) ** -t for t in range(1, int(horizonte_anios) + 1))
    return 1.0 + (float(coym_pct or 0.0) / 100.0) * anualidades


def coym_pct_de(met: Metodologia, ubicacion: str, nivel: str) -> float | None:
    """El porcentaje de COyM del cuadro (``pit.coym_pct``) por ubicación y nivel; ``None`` si no está o no es cuadro."""
    v = met.valor('coym')
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if not isinstance(v, Mapping):
        return None
    fila = (v.get('porcentajes') or {}).get(str(ubicacion).strip().lower()) or {}
    pct = fila.get(nivel)
    return None if pct is None else float(pct)
