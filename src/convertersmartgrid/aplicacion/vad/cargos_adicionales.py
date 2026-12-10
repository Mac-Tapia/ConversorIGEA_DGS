"""Los cargos adicionales de la etapa III de los TdR del VAD: calidad, SMI e innovación (108:RF-88 a RF-95).

Por qué existe. Hasta el 2026-12-08 la spec 108 dejaba «fuera de alcance» el factor de reajuste del VADMT por calidad de
suministro (TdR 4.1.3.c, 7.3 y 8.8.2), el plan de despliegue de sistemas de medición inteligente (4.1.3.b, 7.2, 8.8.4 y
Anexo N° 8) y los proyectos de innovación tecnológica y eficiencia energética (4.1.3.a, 7.1 y 8.8.1); el procedimiento
los nombraba como huecos. La matriz de cobertura de los TdR los dejó sin código: los TdR se cubren enteros.

Qué es de la norma y qué de la empresa. Cada número de la norma sale del registro, con su cita
(``config/vad/tdr_vad_2026_cargos_adicionales.json``): la tasa (remisión al art. 79 de la LCE), los topes (1 % de los
ingresos y 5 % del VADMT), los 4 años, las fórmulas del VPRA, del cargo y del B/C, el valor de la ENS, el horizonte de 30
años y la vida del medidor. Lo que solo la empresa puede dar (ingresos del año anterior, metas de SAIFI y SAIDI,
costos, zonas, beneficios, memoria técnica) es entrada declarada del estudio (contrato ``cargos_adicionales_vad_v1``);
lo que falta es un hueco con su nombre, nunca un cero.

Lo que el TdR deja a Osinergmin (la determinación del factor de reajuste, la aprobación de los proyectos, el cargo
unitario del SMI) el conversor lo PROPONE con el método que dice la interpretación de cada regla, y lo dice.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ...dominio.registro_normativo import (
    RegistroError,
    RegistroNormativo,
    ReglaRemitida,
    regla_remitida,
)
from ...dominio.util import frc
from . import VadError
from .calidad import cuadro_costos
from .formulas import FormulaError, evaluar

CONTRATO = 'cargos_adicionales_vad_v1'
#: Los rubros de la etapa III que calcula este módulo, en el orden del numeral 4.1.3.
RUBROS = ('innovacion', 'smi', 'reajuste_calidad')
NOMBRE_RUBRO = {
    'innovacion': 'proyectos de innovación tecnológica y/o eficiencia energética',
    'smi': 'plan de despliegue de SMI (Anexo N° 8)',
    'reajuste_calidad': 'factor de reajuste del VADMT por calidad de suministro',
}
TASA = 'vad.cargos.tasa'
VIDA_VAD = 'vad.vida_util_anios'
R_CALIDAD = ('vad.cargos.calidad.tope_vadmt', 'vad.cargos.calidad.valor_ens', 'vad.cargos.calidad.seguimiento',
             TASA, VIDA_VAD)
R_INNOVACION = ('vad.cargos.innovacion.tope_ingresos', 'vad.cargos.innovacion.anios', 'vad.cargos.innovacion.memoria',
                'vad.formula.innovacion_vpra', 'vad.formula.innovacion_cargo', TASA)
R_SMI = ('vad.cargos.smi.evaluacion', 'vad.formula.smi_beneficio_costo', 'vad.cargos.smi.despliegue',
         'vad.cargos.smi.reconocimiento', TASA)
#: Todas las reglas que lee el módulo (las comprueba la prueba del registro real).
REGLAS_USADAS = tuple(dict.fromkeys((*R_CALIDAD, *R_INNOVACION, *R_SMI)))
HORAS_ANIO = 8760
_PERIODO = re.compile(r'^(\d{4})-(\d{4})$')


@dataclass(frozen=True)
class Rubro:
    """Un rubro de la etapa III: si se calculó, su resultado, o el hueco que lo impide, con las reglas usadas."""

    clave: str
    calculado: bool
    hueco: str = ''
    resultado: Mapping[str, Any] = field(default_factory=dict)
    avisos: tuple[str, ...] = ()
    reglas: Mapping[str, str] = field(default_factory=dict)

    def como_dict(self) -> dict[str, Any]:
        return {'clave': self.clave, 'nombre': NOMBRE_RUBRO[self.clave], 'calculado': self.calculado,
                'hueco': self.hueco, 'resultado': dict(self.resultado), 'avisos': list(self.avisos),
                'reglas': dict(self.reglas)}


# ------------------------------------------------------------------------------------------------ utilidades
def _reglas(registro: RegistroNormativo, claves: Iterable[str],
            fecha: str | None) -> tuple[dict[str, ReglaRemitida], str]:
    """Las reglas pedidas, o el hueco que nombra las que faltan o no obligan: sin ellas no se supone ningún valor."""
    leidas: dict[str, ReglaRemitida] = {}
    faltan, no_obligan = [], []
    for c in claves:
        try:
            leidas[c] = regla_remitida(registro, c, fecha)
        except RegistroError:
            faltan.append(c)
            continue
        if not leidas[c].obligatoria:
            no_obligan.append(c)
    partes = []
    if faltan:
        partes.append(f'la biblioteca normativa no trae {", ".join(faltan)}')
    if no_obligan:
        partes.append(f'{", ".join(no_obligan)} no obligan (norma no comprobada o sin cita)')
    return leidas, '; '.join(partes)


def _huellas(reglas: Mapping[str, ReglaRemitida]) -> dict[str, str]:
    return {c: rv.huella() for c, rv in reglas.items()}


def _num(valor: Any, donde: str, *, positivo: bool = False) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor) or valor < 0 \
            or (positivo and valor == 0):
        raise VadError(f'{donde} tiene que ser un número {"mayor que cero" if positivo else "no negativo"}, '
                       f'no {valor!r}')
    return float(valor)


def _serie(valor: Any, donde: str, largo: int) -> list[float]:
    if not isinstance(valor, (list, tuple)) or len(valor) != largo:
        raise VadError(f'{donde} tiene que traer {largo} valores, uno por año, no {valor!r}')
    return [_num(x, f'{donde}, año {i}') for i, x in enumerate(valor, 1)]


def _tasa(reglas: Mapping[str, ReglaRemitida]) -> float:
    return _num(reglas[TASA].valor, f'la tasa del registro ({TASA})')


def anios_del_periodo(periodo: str) -> int:
    """Los años del periodo de fijación «AAAA-AAAA» del estudio (2026-2030: 4)."""
    m = _PERIODO.match(str(periodo or '').strip())
    if not m or int(m.group(2)) <= int(m.group(1)):
        raise VadError(f'el periodo del estudio tiene que ser «AAAA-AAAA», no {periodo!r}')
    return int(m.group(2)) - int(m.group(1))


# --------------------------------------------------------------------------- calidad de suministro (RF-89 a RF-91)
def _sistema_calidad(registro: RegistroNormativo, s: Mapping[str, Any], *, anios: int, tope: float, vida: float,
                     tasa: float, valor_ens: float, fecha: str | None) -> tuple[dict[str, Any], list[str]]:
    nombre = str(s.get('sistema') or '')
    avisos: list[str] = []
    real = {k: _num(s.get(f'{k}_real'), f'{k.upper()} real de {nombre}') for k in ('saifi', 'saidi')}
    objetivos = s.get('objetivos')
    if not isinstance(objetivos, list) or len(objetivos) != anios:
        n = len(objetivos) if isinstance(objetivos, list) else 0
        raise VadError(f'trae {n} valores objetivo y el periodo de fijación tiene {anios} años: va uno por año')
    metas = []
    for k, o in enumerate(objetivos, 1):
        if not isinstance(o, Mapping):
            raise VadError(f'el objetivo del año {k} no es un objeto con «saifi» y «saidi»')
        meta = {i: _num(o.get(i), f'el objetivo de {i.upper()} del año {k}') for i in ('saifi', 'saidi')}
        for i in ('saifi', 'saidi'):
            if meta[i] > real[i]:
                raise VadError(f'el objetivo de {i.upper()} del año {k} ({meta[i]:g}) es peor que el real de partida '
                               f'({real[i]:g})')
        metas.append(meta)
    if all(metas[-1][i] >= real[i] for i in ('saifi', 'saidi')):
        raise VadError('el objetivo del último año no mejora ni el SAIFI ni el SAIDI reales: no hay mejora que '
                       'remunerar')
    inv = cuadro_costos(registro, 22, dict(s.get('inversion') or {}), s.get('inversion_otros'), fecha)
    coym = cuadro_costos(registro, 23, dict(s.get('coym') or {}), s.get('coym_otros'), fecha)
    if inv.total <= 0 and coym.total <= 0:
        raise VadError('no trae ni la inversión (Cuadro N° 22) ni el COyM (Cuadro N° 23) de la propuesta')
    remuneracion = _num(s.get('remuneracion_vadmt_anual'), 'la remuneración anual del VADMT del sistema',
                        positivo=True)
    anualidad = inv.total * frc(tasa, vida)
    costo = anualidad + coym.total
    limite = tope * remuneracion
    if costo > limite + 1e-9:
        raise VadError(f'el costo anual de la propuesta ({costo:,.2f}) supera el {tope * 100:g} % del VADMT '
                       f'({limite:,.2f})')
    salida: dict[str, Any] = {
        'estado': 'calculado', 'anio_real': s.get('anio_real'), 'real': real, 'objetivos': metas,
        'inversion': inv.total, 'coym': coym.total, 'anualidad_inversion': anualidad, 'costo_anual': costo,
        'remuneracion_vadmt_anual': remuneracion, 'tope': limite, 'factor': 1.0 + costo / remuneracion,
        'sin_dimensionar': {'cuadro_22': list(inv.sin_dimensionar), 'cuadro_23': list(coym.sin_dimensionar)}}
    energia = s.get('energia_anual_kwh')
    if energia is None:
        avisos.append(f'{nombre}: sin la energía anual del sistema no se valora la ENS evitada (evaluación '
                      'técnico-económica pendiente)')
    else:
        ens = (real['saidi'] - metas[-1]['saidi']) * _num(energia, f'la energía anual de {nombre}') / HORAS_ANIO
        salida.update({'ens_evitada_kwh': ens, 'beneficio_ens': ens * valor_ens,
                       'beneficio_costo': (ens * valor_ens) / costo if costo else None})
    return salida, avisos


def factor_reajuste_calidad(registro: RegistroNormativo, datos: Mapping[str, Any] | None, *, anios_periodo: int,
                            ambito_fonafe: bool | None = None, fecha: str | None = None) -> Rubro:
    """108:RF-89 a RF-91: por sistema, el factor de reajuste propuesto FR = 1 + C/R con C la anualidad de la inversión
    del Cuadro N° 22 más el COyM del Cuadro N° 23 y R la remuneración anual del VADMT; sin factor (con su motivo) si los
    objetivos no son uno por año, alguno empeora, el último no mejora o C pasa del tope registrado."""
    clave = 'reajuste_calidad'
    if not datos:
        return Rubro(clave, False, 'el estudio no trae la propuesta de mejora de la calidad de suministro (SAIFI y '
                                   'SAIDI reales y objetivo por sistema, inversión, COyM y remuneración del VADMT)')
    reglas, hueco = _reglas(registro, R_CALIDAD, fecha)
    if hueco:
        return Rubro(clave, False, hueco)
    sistemas = datos.get('sistemas')
    if not isinstance(sistemas, list) or not sistemas:
        return Rubro(clave, False, 'la propuesta de calidad no trae ningún sistema eléctrico', reglas=_huellas(reglas))
    tope = _num(reglas['vad.cargos.calidad.tope_vadmt'].valor, 'el tope del VADMT del registro')
    valor_ens = _num(reglas['vad.cargos.calidad.valor_ens'].valor, 'el valor de la ENS del registro')
    vida = _num(reglas[VIDA_VAD].valor, 'la vida útil del registro', positivo=True)
    seguimiento = reglas['vad.cargos.calidad.seguimiento'].valor
    tasa = _tasa(reglas)
    por_sistema: dict[str, dict[str, Any]] = {}
    avisos: list[str] = []
    retirar: list[str] = []
    for s in sistemas:
        nombre = str((s or {}).get('sistema') or '') if isinstance(s, Mapping) else ''
        if not nombre or nombre in por_sistema:
            raise VadError(f'un sistema de la propuesta de calidad sin nombre o repetido: {nombre!r}')
        try:
            por_sistema[nombre], propios = _sistema_calidad(registro, s, anios=anios_periodo, tope=tope, vida=vida,
                                                            tasa=tasa, valor_ens=valor_ens, fecha=fecha)
        except VadError as exc:
            por_sistema[nombre] = {'estado': 'hueco', 'motivo': str(exc), 'factor': None}
            continue
        avisos += propios
        # TdR 7.3: en el FONAFE los proyectos de calidad del PIDE van en el factor y salen de la anualidad del PIDE.
        pide = [str(p) for p in s.get('proyectos_pide') or ()]
        if pide and ambito_fonafe:
            retirar += pide
        elif pide:
            avisos.append(f'{nombre}: declara proyectos del PIDE y la empresa no está en el ámbito del FONAFE: no se '
                          'retiran de ningún PIDE')
    fallidos = {k: v['motivo'] for k, v in por_sistema.items() if v['estado'] == 'hueco'}
    hueco = '; '.join(f'{k}: {m}' for k, m in fallidos.items())
    resultado = {'sistemas': por_sistema, 'retirar_del_pide': sorted(set(retirar)),
                 'seguimiento_desde_anio': seguimiento.get('desde_anio') if isinstance(seguimiento, Mapping) else None,
                 'determina': 'Osinergmin (el conversor propone el factor con la valuación de la propuesta)'}
    return Rubro(clave, not fallidos, hueco, resultado, tuple(avisos), _huellas(reglas))


# ---------------------------------------------------------------------------------------- plan SMI (RF-92, RF-93)
def _total(cuadro: Any, donde: str) -> float:
    if not isinstance(cuadro, Mapping) or not cuadro:
        raise VadError(f'falta {donde} (sus partidas en US$)')
    return math.fsum(_num(v, f'{donde}, {k}') for k, v in cuadro.items())


def _zona_smi(z: Mapping[str, Any], *, anios_max: int, horizonte: int, vida: int, tasa: float,
              formula: str) -> dict[str, Any]:
    if not isinstance(z.get('sed'), list) or not z['sed']:
        raise VadError('no trae la lista de las SED que componen la zona')
    medidores = z.get('medidores_por_anio')
    if not isinstance(medidores, list) or not 1 <= len(medidores) <= anios_max:
        n = len(medidores) if isinstance(medidores, list) else 0
        raise VadError(f'el cronograma trae {n} años y va del Año 1 al Año {anios_max}')
    instal = [_num(x, f'medidores del año {k}') for k, x in enumerate(medidores, 1)]
    n = math.fsum(instal)
    if n <= 0:
        raise VadError('el cronograma no instala ningún medidor')
    capex = _total(z.get('cuadro4'), 'el Cuadro N° 4 (costos de inversión)')
    opex = _total(z.get('cuadro5'), 'el Cuadro N° 5 (costos de operación y mantenimiento)')
    beneficio = _total(z.get('cuadro6'), 'el Cuadro N° 6 (beneficios)')
    cpm, opm, bpm = capex / n, opex / n, beneficio / n
    serie = [0.0] * (horizonte + 1)
    for k, x in enumerate(instal, 1):
        if k <= horizonte:
            serie[k] = x
    costos, beneficios, acumulado = [], [], 0.0
    for t in range(horizonte + 1):
        acumulado += serie[t]
        repone = serie[t - vida] if t >= vida else 0.0
        costos.append(cpm * (serie[t] + repone) + opm * acumulado)
        beneficios.append(bpm * acumulado)
    try:
        bc = evaluar(formula, {'B': beneficios, 'C': costos, 'r': tasa})
    except FormulaError as exc:
        raise VadError(f'el B/C no se puede calcular: {exc}') from exc
    instalados = [math.fsum(instal[:k]) for k in range(1, len(instal) + 1)]
    operacion: dict[str, float] = {}
    for anio, m in (z.get('en_operacion') or {}).items():
        k = int(anio)
        if k < 1:
            raise VadError(f'en operación comercial: el año {anio!r} no es del cronograma')
        tope = instalados[min(k, len(instalados)) - 1]
        cant = _num(m, f'medidores en operación comercial del año {k}')
        if cant > tope + 1e-9:
            raise VadError(f'declara {cant:g} medidores en operación comercial el año {k} y solo hay {tope:g} '
                           'instalados según su cronograma')
        operacion[str(k)] = cant
    return {'estado': 'calculado', 'nombre': str(z.get('nombre') or ''), 'sed': list(z['sed']), 'medidores': n,
            'cronograma': instal, 'costo_inversion_por_medidor': cpm, 'costo_oym_por_medidor': opm,
            'beneficio_por_medidor': bpm, 'beneficio_costo': bc, 'conveniente': bc >= 1.0,
            'flujos': {'costos': costos, 'beneficios': beneficios}, 'en_operacion': operacion,
            'caracterizacion': dict(z.get('caracterizacion') or {})}


def plan_smi(registro: RegistroNormativo, datos: Mapping[str, Any] | None, *, fecha: str | None = None) -> Rubro:
    """108:RF-92, RF-93: el B/C a 30 años de cada zona de despliegue y de la concesión, con la reposición del medidor a
    su vida útil; la priorización por B/C; y lo reconocido de cada año por los medidores en operación comercial de las
    zonas convenientes."""
    clave = 'smi'
    if not datos:
        return Rubro(clave, False, 'el estudio no trae el plan de despliegue de SMI (zonas, SED, cronograma y Cuadros '
                                   'N° 4, 5 y 6)')
    reglas, hueco = _reglas(registro, R_SMI, fecha)
    if hueco:
        return Rubro(clave, False, hueco)
    zonas = datos.get('zonas')
    if not isinstance(zonas, list) or not zonas:
        return Rubro(clave, False, 'el plan SMI no trae ninguna zona de despliegue', reglas=_huellas(reglas))
    ev, desp = reglas['vad.cargos.smi.evaluacion'].valor, reglas['vad.cargos.smi.despliegue'].valor
    horizonte, vida = int(ev['horizonte_anios']), int(ev['vida_util_medidor_anios'])
    anios_max = int(desp['anios_cronograma'])
    tasa = _tasa(reglas)
    formula = str(reglas['vad.formula.smi_beneficio_costo'].valor)
    por_zona: dict[str, dict[str, Any]] = {}
    for z in zonas:
        codigo = str((z or {}).get('codigo') or '') if isinstance(z, Mapping) else ''
        if not codigo or codigo in por_zona:
            raise VadError(f'una zona de despliegue sin código o repetida: {codigo!r}')
        try:
            por_zona[codigo] = _zona_smi(z, anios_max=anios_max, horizonte=horizonte, vida=vida, tasa=tasa,
                                         formula=formula)
        except VadError as exc:
            por_zona[codigo] = {'estado': 'hueco', 'motivo': str(exc)}
    calculadas = {k: v for k, v in por_zona.items() if v['estado'] == 'calculado'}
    avisos = [f'la zona {k} no demuestra su conveniencia (B/C {v["beneficio_costo"]:.3f} < 1): no entra en el '
              'reconocimiento' for k, v in calculadas.items() if not v['conveniente']]
    integral = None
    if calculadas:
        largo = horizonte + 1
        cs = [math.fsum(v['flujos']['costos'][t] for v in calculadas.values()) for t in range(largo)]
        bs = [math.fsum(v['flujos']['beneficios'][t] for v in calculadas.values()) for t in range(largo)]
        integral = {'beneficio_costo': evaluar(formula, {'B': bs, 'C': cs, 'r': tasa})}
    # Anexo 8, num. 7 y TdR 8.8.4: solo los medidores en operación comercial con conformidad, de zonas convenientes.
    factor = frc(tasa, vida)
    por_anio: dict[str, float] = {}
    for v in calculadas.values():
        v['costo_anual_por_medidor'] = v['costo_inversion_por_medidor'] * factor + v['costo_oym_por_medidor']
        if not v['conveniente']:
            continue
        for anio, cant in v['en_operacion'].items():
            por_anio[anio] = por_anio.get(anio, 0.0) + cant * v['costo_anual_por_medidor']
    reconocimiento = {'por_anio': dict(sorted(por_anio.items(), key=lambda x: int(x[0]))),
                      'motivo': '' if por_anio else ('ningún medidor declarado en operación comercial con la '
                                                     'conformidad de Osinergmin en una zona conveniente: no hay '
                                                     'cargo que aplicar todavía'),
                      'cargo_unitario': 'lo fija Osinergmin; el estudio propone el costo anual por medidor de cada zona'}
    fallidas = {k: v['motivo'] for k, v in por_zona.items() if v['estado'] == 'hueco'}
    resultado = {'zonas': por_zona, 'integral': integral,
                 'priorizacion': sorted(calculadas, key=lambda k: (-calculadas[k]['beneficio_costo'], k)),
                 'reconocimiento': reconocimiento, 'horizonte_anios': horizonte, 'vida_util_medidor_anios': vida}
    return Rubro(clave, not fallidas, '; '.join(f'{k}: {m}' for k, m in fallidas.items()), resultado, tuple(avisos),
                 _huellas(reglas))


# ----------------------------------------------------------------------------------------- innovación (RF-94)
def _memoria_incompleta(memoria: Any, campos: Sequence[str]) -> list[str]:
    if not isinstance(memoria, Mapping):
        return list(campos)
    # Un campo vacío, un booleano o una cifra económica escrita como texto no sostienen la memoria del TdR 4.1.3.b:
    # Osinergmin prioriza por TIR y VAN, así que tienen que ser números.
    vacio = (lambda v: v is None or isinstance(v, bool) or (isinstance(v, str) and not v.strip()))
    no_numero = (lambda c, v: c in ('tir', 'van', 'periodo_retorno') and not isinstance(v, (int, float)))
    return [c for c in campos if vacio(memoria.get(c)) or no_numero(c, memoria.get(c))]


def cargo_innovacion(registro: RegistroNormativo, datos: Mapping[str, Any] | None, *,
                     ambito_fonafe: bool | None = None, obras_pide: Iterable[str] = (),
                     fecha: str | None = None) -> Rubro:
    """108:RF-94: la memoria técnica de cada proyecto, su VPRA con la fórmula registrada, la hoja consolidada por TIR y
    VAN, lo reconocido hasta el tope de los ingresos del año anterior y el cargo por nivel (VPRA / POT_NT-0)."""
    clave = 'innovacion'
    if not datos:
        return Rubro(clave, False, 'el estudio no trae los proyectos de innovación tecnológica y/o eficiencia '
                                   'energética (memoria técnica, costos por año, ingresos del año anterior)')
    reglas, hueco = _reglas(registro, R_INNOVACION, fecha)
    if hueco:
        return Rubro(clave, False, hueco)
    proyectos = datos.get('proyectos')
    if not isinstance(proyectos, list) or not proyectos:
        return Rubro(clave, False, 'no trae ningún proyecto de innovación o eficiencia', reglas=_huellas(reglas))
    tope = _num(reglas['vad.cargos.innovacion.tope_ingresos'].valor, 'el tope del registro') * _num(
        datos.get('ingresos_anio_anterior'), 'los ingresos registrados del año anterior al de la fijación',
        positivo=True)
    pot0 = datos.get('pot0')
    if not isinstance(pot0, Mapping) or not pot0:
        return Rubro(clave, False, 'no trae la potencia máxima del año 0 por nivel de tensión («pot0»)',
                     reglas=_huellas(reglas))
    pot = {str(n): _num(p, f'la potencia del año 0 de {n}', positivo=True) for n, p in pot0.items()}
    anios = int(reglas['vad.cargos.innovacion.anios'].valor)
    tasa = _tasa(reglas)
    memoria = reglas['vad.cargos.innovacion.memoria'].valor
    campos, campo_ee = list(memoria['campos']), str(memoria['eficiencia_energetica'])
    f_vpra, f_cargo = (str(reglas[c].valor) for c in ('vad.formula.innovacion_vpra', 'vad.formula.innovacion_cargo'))
    factor = frc(tasa, anios)
    en_pide = {str(o) for o in obras_pide}
    filas: list[dict[str, Any]] = []
    vistos: set[str] = set()
    for p in proyectos:
        pid = str((p or {}).get('id') or '') if isinstance(p, Mapping) else ''
        if not pid or pid in vistos:
            raise VadError(f'un proyecto de innovación sin «id» o repetido: {pid!r}')
        vistos.add(pid)
        fila: dict[str, Any] = {'id': pid, 'tipo': p.get('tipo'), 'nivel': str(p.get('nivel') or ''),
                                'aprobado': p.get('aprobado') is True, 'vpra': None, 'motivo': ''}
        mem = p.get('memoria') if isinstance(p.get('memoria'), Mapping) else {}
        fila.update({k: mem.get(k) for k in ('tir', 'van', 'periodo_retorno')})
        try:
            if p.get('tipo') not in ('innovacion', 'eficiencia'):
                raise VadError(f'el tipo tiene que ser «innovacion» o «eficiencia», no {p.get("tipo")!r}')
            if fila['nivel'] not in pot:
                raise VadError(f'el nivel {fila["nivel"]!r} no tiene su potencia del año 0')
            faltan = _memoria_incompleta(p.get('memoria'), campos)
            if faltan:
                raise VadError(f'a la memoria técnica le falta: {", ".join(faltan)}')
            if p['tipo'] == 'eficiencia' and not (isinstance(p.get(campo_ee), (int, float))
                                                  and not isinstance(p.get(campo_ee), bool) and p[campo_ee] > 0):
                raise VadError('un proyecto de eficiencia energética tiene que cuantificar la reducción de los costos '
                               f'de generación («{campo_ee}»)')
            inv = _serie(p.get('inversion'), 'la inversión', anios)
            oym = _serie(p.get('oym'), 'el OyM', anios)
            # 108:RF-135 (7.1): los costos remanentes de las instalaciones que el proyecto reemplaza son parte del
            # costo reconocido; se anualizan con la inversión del año en que se retiran.
            if p.get('remanente') is not None:
                rem = _serie(p['remanente'], 'el costo remanente de lo reemplazado', anios)
                inv = [a + b for a, b in zip(inv, rem)]
                fila['remanente'] = math.fsum(rem)
            avnr = [math.fsum(inv[:n]) * factor for n in range(1, anios + 1)]
            fila['vpra'] = evaluar(f_vpra, {'aVNR': avnr, 'OyM': oym, 'i': tasa})
            fila['costos'] = [round(a + b, 10) for a, b in zip(inv, oym)]
            fila['beneficios'] = p.get('beneficios')
        except (VadError, FormulaError) as exc:
            fila.update(estado='no_admisible', motivo=str(exc))
            filas.append(fila)
            continue
        if (p.get('en_pide') or pid in en_pide) and ambito_fonafe:
            fila.update(estado='duplicado_pide', motivo='está también en el PIDE: no se presentan los mismos proyectos '
                                                        'en los dos')
        else:
            fila['estado'] = 'admisible'
        filas.append(fila)
    # 7.1.i03: la priorización por los indicadores; el tope se llena en ese orden, sin partir un proyecto.
    admisibles = sorted((f for f in filas if f['estado'] == 'admisible'),
                        key=lambda f: (-float(f['tir']), -float(f['van']), f['id']))
    acumulado = 0.0
    for prioridad, f in enumerate(admisibles, 1):
        f['prioridad'] = prioridad
        if acumulado + f['vpra'] <= tope + 1e-9:
            acumulado += f['vpra']
            f['estado'] = 'reconocido'
        else:
            f.update(estado='excede_tope', motivo=f'no cabe en el {_pct(reglas)} de los ingresos del año anterior '
                                                  f'({tope:,.2f}): ya se reconocen {acumulado:,.2f}')
    otros = [f for f in filas if f['estado'] not in ('reconocido', 'excede_tope')]
    hoja = [*admisibles, *otros]
    por_nivel: dict[str, dict[str, Any]] = {}
    for nivel, p in pot.items():
        vpra = math.fsum(f['vpra'] for f in admisibles if f['estado'] == 'reconocido' and f['nivel'] == nivel)
        vpra_ap = math.fsum(f['vpra'] for f in admisibles if f['estado'] == 'reconocido' and f['nivel'] == nivel
                            and f['aprobado'])
        por_nivel[nivel] = {'vpra': vpra, 'pot0': p, 'cargo': evaluar(f_cargo, {'VPRA': vpra, 'POT0': p}),
                            'cargo_aprobado': evaluar(f_cargo, {'VPRA': vpra_ap, 'POT0': p})}
    anexo = [{'proyecto': f['id'], 'rubro': 'eficiencia energética' if f['tipo'] == 'eficiencia'
              else 'innovación tecnológica', 'costos': f.get('costos'), 'beneficios': f.get('beneficios')}
             for f in hoja if f.get('costos') is not None]
    avisos = [f'{f["id"]}: {f["motivo"]}' for f in hoja if f['estado'] not in ('reconocido',)]
    if not any(f['aprobado'] for f in admisibles if f['estado'] == 'reconocido'):
        avisos.append('ningún proyecto reconocido está aprobado por Osinergmin: el cargo es propuesto')
    reconocidos = [f for f in hoja if f['estado'] == 'reconocido']
    hueco = '' if reconocidos else 'ningún proyecto de innovación es admisible: ' + '; '.join(
        f'{f["id"]}: {f["motivo"]}' for f in hoja)
    resultado = {'tope': tope, 'reconocido': acumulado, 'hoja_consolidada': hoja, 'por_nivel': por_nivel,
                 'anexo3_8': anexo, 'anios': anios}
    return Rubro(clave, bool(reconocidos), hueco, resultado, tuple(avisos), _huellas(reglas))


def _pct(reglas: Mapping[str, ReglaRemitida]) -> str:
    return f'{float(reglas["vad.cargos.innovacion.tope_ingresos"].valor) * 100:g} %'


# ------------------------------------------------------------------------------------ los tres rubros (RF-95)
def evaluar_cargos(registro: RegistroNormativo, datos: Mapping[str, Any] | None, *, periodo: str,
                   fecha: str | None = None) -> dict[str, Rubro]:
    """108:RF-95: los tres rubros de la etapa III con la entrada declarada del estudio (contrato
    ``cargos_adicionales_vad_v1``); el que no trae su parte queda con su hueco."""
    datos = datos or {}
    if datos and datos.get('contrato') != CONTRATO:
        raise VadError(f'los cargos adicionales del estudio no siguen el contrato {CONTRATO} '
                       f'(trae {datos.get("contrato")!r})')
    fonafe = datos.get('ambito_fonafe')
    if fonafe is not None and not isinstance(fonafe, bool):
        raise VadError(f'«ambito_fonafe» tiene que ser verdadero o falso, no {fonafe!r}')
    obras_pide = [str(o) for o in datos.get('obras_pide') or ()]
    return {
        'innovacion': cargo_innovacion(registro, datos.get('innovacion'), ambito_fonafe=fonafe, obras_pide=obras_pide,
                                       fecha=fecha),
        'smi': plan_smi(registro, datos.get('smi'), fecha=fecha),
        'reajuste_calidad': factor_reajuste_calidad(registro, datos.get('reajuste_calidad'),
                                                    anios_periodo=anios_del_periodo(periodo), ambito_fonafe=fonafe,
                                                    fecha=fecha),
    }


def paso_de_linea(rubros: Mapping[str, Rubro]) -> dict[str, Any]:
    """El estado del paso «cargos_adicionales» de la línea: por rubro, si se calculó y su hueco (lo lee el
    procedimiento para no nombrar como pendiente lo que ya está)."""
    todos = all(r.calculado for r in rubros.values())
    return {'estado': 'OK' if todos else 'INCOMPLETO',
            'rubros': {k: {'calculado': r.calculado, 'hueco': r.hueco} for k, r in rubros.items()}}
