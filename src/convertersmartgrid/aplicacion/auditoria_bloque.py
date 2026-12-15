"""Auditoría, alimentador por alimentador, de lo que el libro de cargas nuevas y la tasa de crecimiento piden frente a lo
que DIgSILENT tiene de verdad tras la recalibración (004:RF-139, RF-140).

Pisco (2026-12-12): la escalera midió dos horas AL209 en «Con proyecto» sin sus cargas nuevas, aunque cada carga se
había releído al escribirla (``error_relectura``). Esa relectura vale en el instante de escribir; después, una hora de
caso o una etapa pueden dejar la carga fuera del cálculo sin que nada lo diga. El usuario: «quiero saber si se ha
integrado la validación de la recalibración de los valores de los libros y su tasa de crecimiento: que esos valores
estén en DIgSILENT físico, alimentador por alimentador». Aquí solo se compara: la lectura la hace
``tools/auditar_bloque_pf.py`` y nada se escribe en el proyecto.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

#: Tolerancias de la relectura de una carga: las de ``error_relectura`` (``cargas_pf``), lo que DIgSILENT redondea.
TOL_REL = 1e-4
TOL_ABS_MW = 1e-6
#: 004:RF-140: la cabecera calibrada frente a la medida con su tasa; la misma tolerancia que el cuadre (091:RF-37).
TOL_CABECERA = 0.01

_COPIA = re.compile(r'\(\d+\)$')


#: DIgSILENT: 40 caracteres en ``loc_name``; la copia de una etapa recorta el nombre para que quepa su «(n)».
MAX_NOMBRE_PF = 40


def recortadas(vistas: Mapping[str, list], clave: str) -> list:
    """004:RF-144: la copia de una etapa con el nombre recortado. Pisco (2026-12-12): «SU_Fundo_El_Eden__propiedad_de_
    Agricola_» quedó en «Con proyecto» como «SU_Fundo_El_Eden__propiedad_de_Agr(2)» y se daba por ausente."""
    if len(clave) < MAX_NOMBRE_PF - 4:
        return []
    # 004:RF-148 (Nasca, 2026-12-12): el nombre sin su «_» final es un carácter más corto. «PLANTA_PROCESADORA_LOS_
    # ANGELES_DE_» (34) quedaba en 33 y no llegaba al mínimo de 34: la carga de 515 kW de NA205 salía «no está».
    return [x for k, v in vistas.items() if len(k) >= MAX_NOMBRE_PF - 8 and k != clave and clave.startswith(k)
            for x in v]


def nombre_base(nombre: str) -> str:
    """El nombre sin el «(n)» con que DIgSILENT distingue una copia en una etapa: «PI_12(1)» es «PI_12».

    004:RF-148 (Nasca, 2026-12-12): sin los «_» del final. «Electrificación del Predio “Líneas”» da
    «Electrificaci_n_del_Predio__L_neas_» y DIgSILENT la guarda sin el último «_»: se daba por ausente en NA203.
    """
    return _COPIA.sub('', str(nombre or '').strip()).rstrip('_')


def esperadas_por_alimentador(nuevas: Iterable[Mapping[str, Any]], alimentadores: Iterable[str],
                              nombre=lambda s: s) -> dict[str, dict[str, dict[str, Any]]]:
    """De las filas del libro aplicadas (``nuevas`` del plan de cargas), las de cada alimentador pedido: por carga (su
    nombre en DIgSILENT, ``nombre(sed)``), la P y la Q que deben estar y cuántas filas la forman (las partes de una
    misma carga se suman)."""
    pedidos = {str(f).strip() for f in alimentadores if str(f).strip()}
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for fila in nuevas or []:
        f = str(fila.get('alimentador') or '').strip()
        sed = str(fila.get('sed') or '').strip()
        if f not in pedidos or not sed:
            continue
        clave = nombre(sed)
        d = out.setdefault(f, {}).setdefault(clave, {'p_mw': 0.0, 'q_mvar': 0.0, 'filas': 0,
                                                     'anio_ingreso': fila.get('anio_ingreso')})
        d['p_mw'] += float(fila.get('plini_mw') if fila.get('plini_mw') is not None else float(fila.get('kw') or 0) / 1000)
        d['q_mvar'] += float(fila.get('qlini_mvar') if fila.get('qlini_mvar') is not None
                             else float(fila.get('kvar') or 0) / 1000)
        d['filas'] += 1
    return out


def es_duplicada(problema: str) -> bool:
    """004:RF-152: el problema de ``auditar_cargas`` que dice que una carga del libro está más de una vez."""
    return bool(re.search(r': está \d+ veces \(', problema))


def _distinto(a: float, b: float) -> bool:
    return abs(a - b) > TOL_ABS_MW + TOL_REL * abs(b)


def auditar_cargas(esperadas: Mapping[str, Mapping[str, Mapping[str, Any]]],
                   leidas: Mapping[str, Mapping[str, Mapping[str, Any]]],
                   apartadas: Iterable[str] = ()) -> dict[str, list[str]]:
    """004:RF-139: por alimentador, lo que no coincide entre el libro y DIgSILENT en un caso.

    ``leidas``: alimentador → nombre de la carga tal como está en DIgSILENT → ``p_mw``, ``q_mvar``, ``activa`` (en
    servicio y en el cálculo) y ``u`` (la tensión de su barra tras el flujo, ``None`` sin resultado). Cada carga del
    libro debe estar una sola vez, activa, con tensión y con su P y su Q.
    """
    out: dict[str, list[str]] = {}
    apartadas = [str(n) for n in apartadas if n]
    apartadas_base = {nombre_base(n) for n in apartadas}
    for f, cargas in esperadas.items():
        inicios = inicios_de_variaciones(apartadas, f)
        vistas: dict[str, list[tuple[str, Mapping[str, Any]]]] = {}
        for n, x in (leidas.get(f) or {}).items():
            vistas.setdefault(nombre_base(n), []).append((n, x))
        problemas: list[str] = []
        for clave, e in sorted(cargas.items()):
            halladas = vistas.get(nombre_base(clave)) or recortadas(vistas, nombre_base(clave))
            if not halladas and (nombre_base(clave) in apartadas_base
                                 or any(str(clave).startswith(i) for i in inicios)):
                continue                       # 004:RF-151: inactiva por impedir converger; va a la escalera
            if not halladas:
                problemas.append(f'{clave}: no está en DIgSILENT (el libro pide {e["p_mw"] * 1000:.1f} kW)')
                continue
            if len(halladas) > 1:
                problemas.append(f'{clave}: está {len(halladas)} veces ({", ".join(n for n, _x in halladas)})')
            n, x = halladas[0]
            if not x.get('activa'):
                problemas.append(f'{n}: está fuera de servicio o fuera del cálculo')
                continue
            if x.get('u') is None:
                problemas.append(f'{n}: su barra queda sin tensión tras el flujo')
            p, q = float(x.get('p_mw') or 0.0), float(x.get('q_mvar') or 0.0)
            if _distinto(p, e['p_mw']) or _distinto(q, e['q_mvar']):
                problemas.append(f'{n}: DIgSILENT tiene {p * 1000:.1f} kW y {q * 1000:.1f} kvar; el libro pide '
                                 f'{e["p_mw"] * 1000:.1f} kW y {e["q_mvar"] * 1000:.1f} kvar')
        if problemas:
            out[f] = problemas
    return out


def inicios_de_variaciones(apartadas: Iterable[str], alimentador: str) -> list[str]:
    """004:RF-151: el inicio del nombre de la carga en cada variación ``Carga_<carga>_<alimentador>_<fecha>`` apartada.

    Ica (2026-12-12): «Cargas nuevas» dejó inactiva ``Carga_RDP_HHUU_Lom_IN112_20261203_023555`` (el nombre de la
    variación, recortado a 40 caracteres) y la auditoría buscaba «RDP_HHUU_Lomas_de_Carhuas__Ica» por ese nombre: no
    coincidía y daba la carga por ausente. Del nombre de la variación queda el inicio del de la carga."""
    out = []
    marca = f'_{alimentador}'
    for a in apartadas:
        if not a.startswith('Carga_'):
            continue
        resto = a[len('Carga_'):]
        i = resto.rfind(marca)
        if i > 0 and (i + len(marca) == len(resto) or resto[i + len(marca)] == '_'):
            out.append(resto[:i])
    return out


def solo_fijas(plan: Mapping[str, Any]) -> bool:
    """004:RF-147: todas las SED del alimentador (``kva_entrada``) son de sus clientes fijos o de su grupo («SE30907-2»)."""
    seds = [str(s) for s in (plan.get('kva_entrada') or {})]
    fijas = {str(c.get('sed') or '').strip() for c in plan.get('clientes') or [] if c.get('sed')}
    return bool(seds) and bool(fijas) and all(re.sub(r'-\d+$', '', s) in fijas for s in seds)


def auditar_tasa(plan: Mapping[str, Any], cabecera_kw: float | None, crecimiento_pedido: float | None) -> list[str]:
    """004:RF-140: si la calibración de un alimentador lleva la tasa pedida y si la cabecera de «Sin proyecto» en
    DIgSILENT da su objetivo (la máxima medida con esa tasa, ``objetivo.kw`` de su plan de ajuste) dentro de la
    tolerancia del plan. Vacía si cuadra.

    Un alimentador que no se recalibra porque su huella es la misma (028:RF-47) conserva la calibración de antes: si
    aquella no llevaba la tasa, aquí se ve."""
    problemas: list[str] = []
    tasa_plan = float(plan.get('crecimiento') or 0.0)
    if crecimiento_pedido is not None and abs(tasa_plan - float(crecimiento_pedido)) > 1e-9:
        problemas.append(f'su calibración lleva una tasa del {100 * tasa_plan:g} % y se pidió el '
                         f'{100 * float(crecimiento_pedido):g} %')
    objetivo = plan.get('objetivo')
    objetivo_kw = objetivo.get('kw') if isinstance(objetivo, Mapping) else objetivo
    if objetivo_kw is None or float(objetivo_kw) <= 0:
        return problemas
    if cabecera_kw is None:
        problemas.append('su cabecera no tiene resultado en DIgSILENT')
        return problemas
    tolerancia = float(plan.get('tolerancia') or TOL_CABECERA)
    if solo_fijas(plan):
        # 004:RF-147: un alimentador dedicado (todas sus SED son de sus clientes fijos) no lleva la tasa: las fijas no
        # crecen (004:RF-127) y vale con la diferencia entre el medidor del cliente y el de la cabecera (039:RF-40).
        # Pisco (2026-12-12): PA219, solo SE30907 y su grupo, se daba por mal calibrado frente a la máxima más el 5 %.
        from ..dominio.ajuste_cabecera import FRACCION_DEDICADO

        medida = float(objetivo_kw) / (1.0 + tasa_plan)
        if FRACCION_DEDICADO[0] <= float(cabecera_kw) / medida <= FRACCION_DEDICADO[1]:
            return problemas
    dif = (float(cabecera_kw) - float(objetivo_kw)) / float(objetivo_kw)
    if abs(dif) > tolerancia:
        problemas.append(f'la cabecera en DIgSILENT da {float(cabecera_kw):,.1f} kW y su objetivo, la máxima medida con '
                         f'la tasa del {100 * tasa_plan:g} %, es {float(objetivo_kw):,.1f} kW ({100 * dif:+.2f} %, '
                         f'tolerancia {100 * tolerancia:g} %)')
    return problemas


def fijas_esperadas(plan: Mapping[str, Any], nombre=lambda s: s) -> dict[str, float]:
    """004:RF-140: la P (MW) que debe tener cada carga fija según el plan de ajuste: la suma de sus clientes en el
    instante de su registro, sin tasa (004:RF-127). Los clientes a su máxima (039) o sin registro no se comparan."""
    out: dict[str, float] = {}
    # 004:RF-150: las que liberó la calibración van con las escaladas por su kVA (039:RF-25): ya no son fijas.
    liberadas = {nombre(str(s).strip()) for s in plan.get('fijas_liberadas_aplicacion') or []}
    for c in plan.get('clientes') or []:
        sed = str(c.get('sed') or '').strip()
        if not sed or c.get('a_su_maxima') or c.get('p_registro_kw') is None or nombre(sed) in liberadas:
            continue
        out[nombre(sed)] = out.get(nombre(sed), 0.0) + float(c['p_registro_kw']) / 1000.0
    return out


def auditar_fijas(esperadas: Mapping[str, float], leidas: Mapping[str, float | None]) -> list[str]:
    """004:RF-140: las fijas cuya P en DIgSILENT no es la de su registro (p. ej., con la tasa encima)."""
    problemas: list[str] = []
    for n, p in sorted(esperadas.items()):
        # 004:RF-145: la fija de un cliente con grupo (SE30320, SE30320-2, SE30320-3) se reparte por kVA entre todas
        # (021); se compara la suma del grupo. Pisco (2026-12-12): SE30320 tenía 54,0 kW de los 394,5 de su cliente y
        # la auditoría la daba por mal calibrada (×0,137), con la cadena parada.
        grupo = [v for k, v in leidas.items() if v is not None and (k == n or re.fullmatch(re.escape(n) + r'-\d+', k))]
        x = sum(float(v) for v in grupo) if grupo else None
        if x is None:
            continue                                   # fuera de la red (``fijas_fuera_de_la_red``): no se juzga aquí
        if _distinto(float(x), p):
            veces = float(x) / p if p else float('inf')
            problemas.append(f'la fija {n} tiene {float(x) * 1000:.1f} kW en DIgSILENT y su registro {p * 1000:.1f} kW '
                             f'(×{veces:.4f})')
    return problemas
