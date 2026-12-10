"""Los rubros del PIDE que el diagnóstico de flujo no genera (072:RF-116, RF-118, RF-119).

Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo, art. 5.4 y 12.4: el
plan cubre, además de la ampliación y el reforzamiento, la calidad de suministro, la remodelación, la seguridad eléctrica
y de suministro, y la innovación tecnológica y la eficiencia energética. El 08-12 el conversor solo sacaba obras del flujo
de carga (bancos, reguladores, secciones, ternas, SED y SET) y esos cuatro rubros salían siempre vacíos.

Cada rubro tiene su fuente, y ninguna se suple con otra:

- la calidad y la seguridad de suministro, del estudio de confiabilidad de la spec 012 (SAIFI, SAIDI, ENS y los equipos que
  propuso su optimización) y de las contingencias con carga sin atender;
- la remodelación y la seguridad eléctrica, del estado y la antigüedad de cada instalación;
- la innovación y la eficiencia, de lo que propone la empresa con su costo y su beneficio.

Lo que falta no se inventa: un alimentador sin tolerancia, una instalación sin dato o una propuesta sin beneficio quedan
fuera con su motivo. Puro: no lee DIgSILENT ni ficheros.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .pide import CARACTER_DE_ALTERNATIVA, RUBRO_DE_ALTERNATIVA

#: Equipos con que la confiabilidad (spec 012) mejora la calidad de suministro (art. 12.4 b).
EQUIPOS_DE_CALIDAD = ('reconectador', 'seccionalizador', 'seccionador_bajo_carga')
#: Proyectos que la empresa puede proponer en el rubro d) del art. 12.4.
TIPOS_DE_LA_EMPRESA = ('ahorro_energetico', 'innovacion_tecnologica', 'eficiencia')
#: Estados de una instalación que piden remodelarla (art. 8.4 g: obsolescencia, fallas frecuentes o peligro).
ESTADOS_A_REMODELAR = ('malo', 'obsoleto', 'deteriorado', 'peligroso')


def _num(x: Any) -> float | None:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    return float(x) if math.isfinite(x) else None


def _alternativa(alternativa: str, alimentador: str | None, elemento: str, causa: str, problemas: list[str],
                 **extra: Any) -> dict[str, Any]:
    return {'alternativa': alternativa, 'rubro': RUBRO_DE_ALTERNATIVA[alternativa],
            'caracter': CARACTER_DE_ALTERNATIVA[alternativa], 'alimentador': alimentador, 'elemento': elemento,
            'causa': causa, 'problemas': problemas, 'ens_kwh': None, 'ens_evitada_kwh': None,
            'motivo_sin_ens': None, 'usuarios': None, 'km': None, **extra}


# ------------------------------------------------------------------ 072:RF-116
def alternativas_de_suministro(confiabilidad: Mapping[str, Mapping[str, Any]] | None,
                               contingencias: Iterable[Mapping[str, Any]] | None, *,
                               tolerancia: Mapping[str, float] | None) -> tuple[list[dict[str, Any]], list[str]]:
    """072:RF-116: mejora de la calidad de suministro (art. 12.4 b) y seguridad de suministro (art. 12.4 e).

    ``confiabilidad``: por alimentador, la fila de la spec 012 (``saifi``, ``saidi``, ``ens_kwh``, ``fiable``,
    ``motivo``, ``reconectadores`` con los equipos que propuso su optimización y ``mejora_kwh``, la ENS que evitan).
    ``tolerancia``: SAIFI y SAIDI que admite el perfil (NTCSE o NTCSER, según el sector); sin ella no se juzga, porque
    la tolerancia cambia con el sector típico y suponerla sería inventarla.

    ``contingencias``: la carga que queda sin atender al fallar un elemento (``kw_sin_atender``), las horas al año que
    dura esa falla (``horas_por_anio``, o ``tasa_falla_anual`` × ``horas_reparacion`` de la spec 012), y el
    ``punto_maniobra`` hacia el ``vecino`` con su ``margen_kw_vecino``. La transferencia solo va en un punto de maniobra
    (interruptor o seccionador), nunca a media línea, y hasta lo que el vecino admite.

    Devuelve las alternativas, cada una con la ENS que evita, y los avisos de lo que no se pudo formular.
    """
    alternativas: list[dict[str, Any]] = []
    avisos: list[str] = []
    conf = dict(confiabilidad or {})
    if conf and not tolerancia:
        avisos.append('el perfil no da la tolerancia de SAIFI y SAIDI: la calidad de suministro no se juzga')
    for alim, fila in sorted(conf.items()):
        if not tolerancia:
            break
        if fila.get('fiable') is False:
            avisos.append(f"{alim}: la confiabilidad no dio índices fiables ({fila.get('motivo') or 'sin motivo'})")
            continue
        fuera = []
        for indice, rotulo in (('saifi', 'SAIFI'), ('saidi', 'SAIDI')):
            valor, limite = _num(fila.get(indice)), _num(tolerancia.get(indice))
            if valor is not None and limite is not None and valor > limite:
                fuera.append(f'{alim}: {rotulo} {valor:g} sobre su tolerancia {limite:g}')
        if not fuera:
            continue
        equipos = [e for e in (fila.get('reconectadores') or ()) if isinstance(e, Mapping) and e.get('elemento')]
        if not equipos:
            avisos.append(f'{alim}: calidad de suministro fuera de tolerancia y la confiabilidad no propuso ningún '
                          'equipo candidato: falta su optimización de reconectadores')
            continue
        por_equipo: dict[str, list[str]] = {}
        for e in equipos:
            tipo = str(e.get('equipo') or 'reconectador')
            if tipo not in EQUIPOS_DE_CALIDAD:
                avisos.append(f"{alim}: equipo «{tipo}» de {e['elemento']} no es de calidad de suministro")
                continue
            por_equipo.setdefault(tipo, []).append(str(e['elemento']))
        mejora = _num(fila.get('mejora_kwh'))
        for tipo, elementos in sorted(por_equipo.items()):
            # La optimización da la mejora del conjunto: solo se atribuye si el conjunto es de un solo tipo de equipo.
            unico = len(por_equipo) == 1
            motivo = (None if mejora is not None and unico else
                      'la confiabilidad no dio la ENS que evitan' if mejora is None else
                      'la confiabilidad dio la mejora del conjunto de equipos, no la de cada tipo')
            alternativas.append(_alternativa(tipo, alim, ', '.join(sorted(elementos)), 'calidad_de_suministro',
                                             list(fuera), ens_kwh=_num(fila.get('ens_kwh')),
                                             ens_evitada_kwh=mejora if motivo is None else None,
                                             motivo_sin_ens=motivo))
    for c in contingencias or ():
        alim = c.get('alimentador')
        kw = _num(c.get('kw_sin_atender'))
        if not kw or kw <= 0:
            continue
        punto, vecino = c.get('punto_maniobra'), c.get('vecino')
        if not punto or not vecino:
            avisos.append(f"{alim}: {kw:g} kW sin atender al fallar {c.get('elemento')} y sin punto de maniobra hacia "
                          'otro alimentador: la transferencia solo va en un interruptor o seccionador')
            continue
        margen = _num(c.get('margen_kw_vecino'))
        if margen is not None and margen <= 0:
            avisos.append(f'{alim}: el vecino {vecino} no tiene margen para tomar la carga en contingencia')
            continue
        horas = _num(c.get('horas_por_anio'))
        if horas is None and _num(c.get('tasa_falla_anual')) is not None and _num(c.get('horas_reparacion')) is not None:
            horas = _num(c['tasa_falla_anual']) * _num(c['horas_reparacion'])
        transferible = min(kw, margen) if margen is not None else None
        motivo = (None if transferible is not None and horas is not None else
                  f'falta el margen de {vecino}' if transferible is None else
                  'faltan las horas de interrupción al año (tasa de falla y duración, spec 012)')
        alternativas.append(_alternativa(
            'enlace_alimentadores', alim, str(punto), 'carga_sin_atender_en_contingencia',
            [f"{alim}: {kw:g} kW sin atender al fallar {c.get('elemento')}; enlace con {vecino} en {punto}"],
            ens_evitada_kwh=transferible * horas if motivo is None else None, motivo_sin_ens=motivo,
            kw_transferible=transferible, vecino=vecino))
    return alternativas, avisos


# ------------------------------------------------------------------ 072:RF-118
def alternativas_de_remodelacion(instalaciones: Iterable[Mapping[str, Any]] | None, *, anio_00: int | None,
                                 vida_util_anios: int, horizonte: int, primer_anio: int,
                                 ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    """072:RF-118: remodelación (art. 12.4 c) y seguridad eléctrica (art. 12.4 e) por vida útil y estado.

    Cada instalación trae lo que de ella sepa la fuente: ``anio_instalacion``, ``estado``, ``conductor_fuera_de_norma``
    y ``distancias_seguridad`` («cumple» o «no_cumple»). La que pasa su vida útil se remodela en el año en que la pasa,
    nunca antes del primero del PIDE; la de estado malo, con el conductor fuera de norma o que no cumple las distancias,
    en el primero. La edad se cuenta desde el año 00 del estudio; sin él no se calcula. La instalación sin ningún dato de
    estado ni de antigüedad (o solo con el año de instalación y sin año 00) no se propone: va a la lista de sin dato.

    Devuelve las alternativas, las instalaciones sin dato y los avisos.
    """
    alternativas: list[dict[str, Any]] = []
    sin_dato: list[dict[str, Any]] = []
    avisos: list[str] = []
    sin_anio_00 = False
    for i in instalaciones or ():
        elemento, alim = str(i.get('elemento') or ''), i.get('alimentador')
        conocido = False
        remodelar: list[tuple[int, str]] = []
        anio_inst = i.get('anio_instalacion')
        if isinstance(anio_inst, int) and not isinstance(anio_inst, bool):
            if anio_00 is None:
                sin_anio_00 = True
            else:
                conocido = True
                edad = int(anio_00) - anio_inst
                anio = max(primer_anio, vida_util_anios - edad)
                if anio <= horizonte:
                    if edad >= vida_util_anios:
                        texto = f'pasa su vida útil: {edad} años de {vida_util_anios}'
                    else:
                        texto = f'cumple su vida útil de {vida_util_anios} años en el año {anio:02d}'
                    remodelar.append((anio, texto))
        tope = i.get('anio_instalacion_max')
        if not isinstance(anio_inst, int) and isinstance(tope, int) and not isinstance(tope, bool):
            # 072:RF-183: el año que la fuente solo acota (instalada a más tardar en ``tope``, por la fijación del VNR
            # en que ya figura) da una edad mínima. Basta para saber que pasó la vida útil; si no la pasa todavía, no se
            # sabe cuándo la pasará y no se programa: la instalación no es «sin dato», tiene su antigüedad acotada.
            if anio_00 is None:
                sin_anio_00 = True
            else:
                conocido = True
                edad_min = int(anio_00) - tope
                if edad_min >= vida_util_anios:
                    remodelar.append((primer_anio, f'pasa su vida útil: al menos {edad_min} años de {vida_util_anios} '
                                                   f'({i.get("origen_antiguedad") or "antigüedad acotada por la fuente"})'))
        if i.get('fallas_frecuentes'):
            # 072:RF-184: la instalación con fallas frecuentes del histórico (art. 8.4.g) se remodela en el primer año.
            conocido = True
            remodelar.append((primer_anio, str(i['fallas_frecuentes'])))
        estado = str(i.get('estado') or '').strip().lower()
        if estado:
            conocido = True
            if estado in ESTADOS_A_REMODELAR:
                remodelar.append((primer_anio, f'estado: {estado}'))
        if i.get('conductor_fuera_de_norma') is not None:
            conocido = True
            if i['conductor_fuera_de_norma']:
                remodelar.append((primer_anio, 'conductor fuera de norma'))
        distancias = str(i.get('distancias_seguridad') or '').strip().lower()
        if distancias:
            conocido = True
            if distancias == 'no_cumple':
                alternativas.append(_alternativa('seguridad_electrica', alim, elemento, 'distancias_de_seguridad',
                                                 [f'{elemento}: no cumple las distancias de seguridad del CNE'],
                                                 anio=primer_anio,
                                                 motivo='no cumple las distancias de seguridad del CNE',
                                                 usuarios=i.get('usuarios'), km=_num(i.get('km'))))
        if remodelar:
            anio = min(a for a, _ in remodelar)
            motivo = '; '.join(t for _, t in remodelar)
            alternativas.append(_alternativa('remodelacion', alim, elemento, 'vida_util_o_estado',
                                             [f'{elemento}: {motivo}'], anio=anio, motivo=motivo,
                                             usuarios=i.get('usuarios'), km=_num(i.get('km'))))
        if not conocido:
            sin_dato.append({'alimentador': alim, 'elemento': elemento,
                             'motivo': ('trae su año de instalación, pero falta el año 00 del estudio para su edad'
                                        if isinstance(anio_inst, int) and anio_00 is None else
                                        'sin año de instalación ni estado en la fuente')})
    if sin_anio_00:
        avisos.append('sin el año 00 del estudio no se calcula la edad de las instalaciones: la remodelación por vida '
                      'útil no se juzga')
    if sin_dato:
        avisos.append(f'{len(sin_dato)} instalaciones sin dato de estado ni de antigüedad, sin remodelación propuesta: '
                      + ', '.join(s['elemento'] for s in sin_dato[:20]))
    return alternativas, sin_dato, avisos


# ------------------------------------------------------------------ 072:RF-119
def propuestas_de_la_empresa(propuestas: Sequence[Mapping[str, Any]] | None, *, primer_anio: int,
                             ) -> tuple[list[dict[str, Any]], list[str]]:
    """072:RF-119: los proyectos de ahorro energético, innovación tecnológica y eficiencia que propone la empresa.

    Cada uno con ``codigo``, ``nombre``, ``tipo`` (de :data:`TIPOS_DE_LA_EMPRESA`), ``ci`` (su inversión) y
    ``beneficio_anual`` (lo que ahorra o rinde al año, en la moneda de trabajo); opcionales ``coym_anual``, ``anio``,
    ``alimentador``, ``usuarios`` y ``km``. Sin costo o sin beneficio no se pueden evaluar como las demás alternativas, y
    un tipo que no es de este rubro se formula por su propio camino: no se reciben y se dice por qué.
    """
    alternativas: list[dict[str, Any]] = []
    avisos: list[str] = []
    for n, p in enumerate(propuestas or (), start=1):
        codigo = str(p.get('codigo') or f'empresa {n}')
        tipo = p.get('tipo')
        if tipo not in TIPOS_DE_LA_EMPRESA:
            avisos.append(f'{codigo}: tipo «{tipo}» no es de ahorro energético, innovación tecnológica ni eficiencia')
            continue
        ci, beneficio = _num(p.get('ci')), _num(p.get('beneficio_anual'))
        if ci is None or ci <= 0 or beneficio is None:
            falta = ' ni '.join(n for n, v in (('costo', ci), ('beneficio anual', beneficio)) if v is None or
                                (n == 'costo' and v <= 0))
            avisos.append(f'{codigo}: sin {falta}, no se puede evaluar y no entra')
            continue
        anio = p.get('anio')
        anio = max(primer_anio, int(anio)) if isinstance(anio, int) and not isinstance(anio, bool) else primer_anio
        nombre = str(p.get('nombre') or codigo)
        alternativas.append(_alternativa(tipo, p.get('alimentador'), nombre, 'propuesta_de_la_empresa',
                                         [f'{codigo}: {nombre}'], anio=anio, codigo_empresa=codigo, nombre=nombre,
                                         ci=ci, beneficio_anual=beneficio, coym_anual=_num(p.get('coym_anual')),
                                         usuarios=p.get('usuarios'), km=_num(p.get('km'))))
    return alternativas, avisos


# 002:RF-3 (09-12): los nombres que usan otros módulos, públicos; el privado queda para este.
alternativa = _alternativa
