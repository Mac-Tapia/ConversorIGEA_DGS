"""Las instalaciones no eléctricas (INE) del VNR: las reportadas, las adaptadas y su D1 por unidad de gestión (Guía del
VNR, RCD 232-2017-OS/CD, arts. 45 a 49; Anexo 4, Tablas N° 30 a 32, 53 y 54; 108:RF-103 a RF-106).

Hasta el 2026-12-08 el estudio VNR no leía ninguna INE: el D1 salía siempre con sus filas como hueco y la matriz de
cobertura marcaba los arts. 45 a 49 como «falta». Ahora el expediente trae sus predios y su equipamiento de INE
(``vnr_expediente.anexos_del_expediente``) y aquí se dimensionan con las Tablas N° 19 a 36 del texto de la Guía
(``config/vnr/guia_tablas.json``, cada cifra comprobada en su cita por ``tools/normativa/generar_vnr_anexo3_ine.py``).

Cómo se leen las tablas donde el texto no da una fórmula cerrada (cada lectura, en su función):

- El dimensionamiento va por unidad de gestión (45.1) y nunca pasa lo reportado en el mismo subcomponente: lo que la
  empresa no reportó queda en cero por ese tope, y se dice.
- Lo que la Guía reconoce «por lo reportado» o «siempre que la empresa demuestre su existencia» (45.2, 48.4, 49.2 y
  49.4) se toma tal como lo reporta la empresa.
- El costo unitario es el medio de lo reportado en el subcomponente (45.2: «a partir de la revisión de la información
  reportada»); sin costo reportado, la fila queda como hueco, nunca en cero.
- Los clientes de una unidad de gestión son sus suministros, por la SED que los alimenta; los trabajadores, los de sus
  unidades orgánicas.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .vnr_guia import FilaFormato, Formato

#: Estados del Anexo 3 (Tabla N° 10) que se valorizan: lo existente, lo nuevo y lo modificado (art. 9.5).
VALORIZABLES = ('E', 'N', 'M', '')
FUNCIONARIOS = ('GE', 'SU', 'JE')
#: 108:RF-104: lo que se reconoce por lo reportado (45.2, 48.4, 49.2 y 49.4): la Guía no da ratio.
POR_LO_REPORTADO = ('C4', 'D1', 'D2', 'D3', 'D4', 'E1', 'E3', 'E4', 'E5', 'F2', 'F3', 'G3', 'G4', 'G5', 'G6', 'G7',
                    'G8', 'G9', 'G10', 'H1')


@dataclass
class IneUnidad:
    """Las INE de una unidad de gestión: reportadas y adaptadas por subcomponente (Anexo 3, grupo 5)."""

    ug: str
    tipo: str
    clientes: int
    trabajadores: dict[str, float]
    reportado: dict[str, dict[str, Any]] = field(default_factory=dict)
    dimensionado: dict[str, float] = field(default_factory=dict)
    adaptado: dict[str, float] = field(default_factory=dict)
    notas: list[str] = field(default_factory=list)

    def costo_medio(self, sco: str) -> float | None:
        r = self.reportado.get(sco)
        return None if not r or r['costo_medio'] is None else r['costo_medio']


def _valorizable(fila: Mapping) -> bool:
    return str(fila.get('estado') or '').upper() in VALORIZABLES and str(fila.get('propiedad') or '').upper() != 'T'


def reportadas(ine: Mapping[str, Any]) -> dict[str, dict[str, dict[str, Any]]]:
    """108:RF-103: las INE reportadas (Anexo 4, Tablas N° 30 y 32) por unidad de gestión y subcomponente, con su
    cantidad (m² o unidades), su valor y su costo medio. Lo de terceros (Propiedad T) y lo proyectado o retirado no
    entra."""
    salida: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for tipo, cantidad in (('predios', 'superficie'), ('equipos', 'cantidad')):
        for r in ine.get(tipo, ()):
            if not _valorizable(r) or not r.get('sco'):
                continue
            d = salida[r.get('ug') or ''].setdefault(r['sco'], {'cantidad': 0.0, 'valor': 0.0, 'sin_costo': 0,
                                                                'elementos': []})
            q = float(r.get(cantidad) or 0.0)
            d['cantidad'] += q
            d['elementos'].append(r['codigo'])
            if r.get('costo_unitario') is None:
                d['sin_costo'] += 1
            else:
                d['valor'] += q * float(r['costo_unitario'])
    for por in salida.values():
        for d in por.values():
            d['costo_medio'] = (None if d['sin_costo'] or not d['cantidad'] else d['valor'] / d['cantidad'])
    return {k: dict(v) for k, v in salida.items()}


def clientes_por_ug(elementos: Iterable[Any]) -> tuple[Counter, int]:
    """108:RF-104: los suministros (convencionales y no convencionales) de cada unidad de gestión, por la de su SED.
    Devuelve la cuenta y los suministros sin unidad de gestión."""
    lista = list(elementos)
    ug_de_sed = {e.fila: e.datos.get('ug', '') for e in lista if e.elemento in ('sed', 'subestacion')}
    cuenta: Counter = Counter()
    sin = 0
    for e in lista:
        if e.elemento in ('suministro', 'suministro_nc'):
            ug = ug_de_sed.get(e.sed, '')
            if ug:
                cuenta[ug] += int(e.cantidad)
            else:
                sin += int(e.cantidad)
    return cuenta, sin


def trabajadores_por_ug(organizacion: Mapping[str, Any]) -> dict[str, Counter]:
    """108:RF-104: los trabajadores de cada unidad de gestión por cargo (Anexo 3, Tabla N° 24)."""
    uo = organizacion.get('unidades_organicas', {})
    salida: dict[str, Counter] = defaultdict(Counter)
    for r in organizacion.get('recursos_humanos', ()):
        ug = uo.get(r['unidad_organica'], {}).get('ug', '')
        salida[ug][r['cargo']] += float(r['cantidad'] or 0.0)
    return dict(salida)


def _gerencias_de_linea(organizacion: Mapping[str, Any], ug: str) -> int:
    """Tabla N° 32: una camioneta por gerencia de línea: la unidad orgánica de línea (LI, Tabla N° 21) que tiene un
    gerente."""
    con_ge = {r['unidad_organica'] for r in organizacion.get('recursos_humanos', ()) if r['cargo'] == 'GE'
              and r['cantidad']}
    return sum(1 for k, u in organizacion.get('unidades_organicas', {}).items()
               if u.get('ug') == ug and u.get('tipo') == 'LI' and k in con_ge)


def _pickups_operativos(n: int, t33: Mapping) -> int:
    if n >= 100_000:  # «Cada 100000 clientes»: (2, 1, 2) por cada cien mil completos
        return sum(t33['pickup_4x4_cada_100000']) * (n // 100_000)
    for desde, hasta, cols in [*t33['pickup_4x2'], *t33['pickup_4x4']]:
        if desde <= n < hasta:
            return sum(cols)
    return 0


def _gruas(n: int, g: Mapping) -> int:
    if n < g['desde']:
        return 0
    return 1 + max(0, n - g['primera_hasta']) // g['una_cada_adicionales']


def _banos_comunes(total: float, t26: Mapping) -> float:
    for hasta, m2 in t26['banos_comunes_m2']:
        if total <= hasta:
            return float(m2)
    ultimo = t26['banos_comunes_m2'][-1]
    return float(ultimo[1]) + math.ceil((total - ultimo[0]) / 60.0) * t26['banos_por_cada_60_adicionales_m2']


def _centros(n: int, t22: Mapping) -> tuple[int, int, int]:
    """Tabla N° 22: un Tipo 1 por cada 200 mil clientes; el resto, un Tipo 2 si llega a 100 mil o un Tipo 3 si no."""
    t1 = n // (t22['tipo_1']['cada_miles'] * 1000)
    resto = n - t1 * t22['tipo_1']['cada_miles'] * 1000
    t2 = 1 if resto >= t22['tipo_2']['desde_miles'] * 1000 else 0
    t3 = 1 if 0 < resto < t22['tipo_2']['desde_miles'] * 1000 else 0
    return t1, t2, t3


def dimensionar(ug: str, tipo: str, clientes: int, trabajadores: Mapping[str, float], organizacion: Mapping,
                guia: Mapping) -> tuple[dict[str, float], list[str]]:
    """108:RF-104: el metrado de las INE de una unidad de gestión con las Tablas N° 19 a 36 (arts. 46 a 49), antes del
    tope de 45.1. Devuelve el metrado por subcomponente y las notas de lo que no se aplica."""
    g = guia['ine']
    t46, t47, t48, t49 = g['art_46'], g['art_47'], g['art_48'], g['art_49']
    notas: list[str] = []
    total = float(sum(trabajadores.values()))
    # Vehículos (art. 48)
    autos = sum(trabajadores.get(c, 0.0) * n for c, n in t48['tabla_32']['automovil_por_funcionario'].items())
    pickups_gl = _gerencias_de_linea(organizacion, ug) * t48['tabla_32']['pickup_por_gerencia_de_linea']
    pickups_op = _pickups_operativos(clientes, t48['tabla_33'])
    gruas = _gruas(clientes, t48['tabla_33']['grua_ap'])
    montacargas = clientes // t48['tabla_34']['montacargas_cada_clientes']
    notas.append('Tabla N° 33: el camión TcT se reconoce solo si la empresa demuestra su adquisición; queda en lo '
                 'reportado del C2')
    m: dict[str, float] = {'C1': autos + pickups_gl, 'C2': float(pickups_op + gruas), 'C3': float(montacargas)}
    camionetas = pickups_gl + pickups_op
    # Terrenos y edificios para almacenes (arts. 46 y 47, Tablas N° 19, 20, 24 y 25)
    t19, t20 = t46['tabla_19'], t46['tabla_20']
    carga = montacargas * t19['estacionamiento_m2']['montacargas'] + gruas * t19['estacionamiento_m2']['camion_grua']
    maniobra_a1 = t19['maniobra_max_m2'] if (montacargas + gruas) else 0.0
    m['A1'] = carga + maniobra_a1
    livianos = autos * t20['estacionamiento_m2']['automovil'] + camionetas * t20['estacionamiento_m2']['camioneta']
    # «Se comparten las áreas de maniobra con el almacén de equipos»: sin maniobra propia si el A1 ya la tiene.
    m['A2'] = livianos + (0.0 if maniobra_a1 or not (autos + camionetas) else t20['maniobra_max_m2'])
    m['B1'] = (montacargas * t47['tabla_24']['montacargas'] + gruas * t47['tabla_24']['camion_grua'])
    m['B2'] = autos * t47['tabla_25']['automovil'] + camionetas * t47['tabla_25']['camioneta']
    # Oficinas (Tablas N° 26 y 27): solo la sede (SC) tiene laboratorio, centro de control, comedor, servicios médicos
    # y ascensores.
    t26, t27 = t47['tabla_26'], t47['tabla_27']
    base = sum(trabajadores.get(c, 0.0) * a for c, a in t26['oficina_por_empleado_m2'].items())
    base += sum(trabajadores.get(c, 0.0) * a for c, a in t26['sala_reunion_por_funcionario_m2'].items())
    base += sum(trabajadores.get(c, 0.0) * a for c, a in t26['bano_por_funcionario_m2'].items())
    comunes = total - sum(trabajadores.get(c, 0.0) for c in FUNCIONARIOS)
    base += _banos_comunes(comunes, t26) if comunes > 0 else 0.0
    base += t27['recepcion_m2'] + total * t27['transito_por_empleado_m2']
    notas.append('Tabla N° 27: la cobranza y la atención al público van por empleado de esa área, que el Anexo 4 no '
                 'declara: no se dimensionan')
    if tipo == 'SC':
        base += (t27['laboratorio_medidores_m2'] + t27['centro_control_m2'] + t27['servicios_medicos_m2']
                 + t27['comedor_base_m2'] + t27['comedor_por_comensal_m2'] * min(total, t27['comedor_max_comensales']))
    piso = t46['tabla_21']['piso_max_m2'].get(tipo)
    if piso is None:
        notas.append(f'unidad de gestión de tipo «{tipo}» fuera de la Tabla N° 25: sin piso máximo ni almacenes')
        pisos = 1
    else:
        pisos = max(1, math.ceil(base / piso))
        if tipo == 'SC' and pisos >= t27['ascensor_desde_piso']:
            base += t27['ascensor_por_piso_m2'] * (pisos - t27['ascensor_desde_piso'] + 1)
    m['B3'] = base * (1.0 + t27['transito_interior'])
    t1, t2, t3 = _centros(clientes, t46['tabla_22'])
    t28 = t47['tablas_28_30']
    m['B4'] = t1 * t28['tipo_1'] + t2 * t28['tipo_2'] + t3 * t28['tipo_3']
    m['B5'] = t47['tabla_31']['materiales_m2'].get(tipo, 0.0)
    m['A3'] = m['B3'] / pisos * (1.0 + t46['tabla_21']['areas_libres'])
    m['A4'] = m['B4'] * (1.0 + t46['tabla_22']['areas_libres'])
    t23 = t46['tabla_23']
    m['A5'] = t23['materiales_m2'].get(tipo, 0.0) + t23['desechos_m2'].get(tipo, 0.0)
    # Equipos de oficina y TIC (art. 49, Tablas N° 35 y 36)
    m['F1'] = sum(trabajadores.get(c, 0.0) * sum(v) for c, v in t49['tabla_35'].items())
    t36 = t49['tabla_36']  # laptop, PC, monitor, teléfono móvil, impresora
    m['G1'] = sum(trabajadores.get(c, 0.0) * sum(v[:3]) for c, v in t36.items())
    m['E2'] = sum(trabajadores.get(c, 0.0) * v[3] for c, v in t36.items())
    m['G2'] = (sum(trabajadores.get(c, 0.0) * v[4] for c, v in t36.items())
               + (math.ceil(total / t49['impresora_cada_trabajadores']) if total else 0))
    return m, notas


def adaptar(reportado: Mapping[str, Mapping[str, Any]], dimensionado: Mapping[str, float]) -> tuple[dict[str, float],
                                                                                                     list[str]]:
    """108:RF-104, art. 45.1: lo adaptado es lo dimensionado sin pasar lo reportado; lo que va por lo reportado (45.2,
    48.4, 49.2 y 49.4) es lo reportado."""
    adaptado: dict[str, float] = {}
    notas: list[str] = []
    for sco in sorted(set(dimensionado) | set(reportado)):
        rep = float(reportado.get(sco, {}).get('cantidad') or 0.0)
        if sco in POR_LO_REPORTADO or sco not in dimensionado:
            adaptado[sco] = rep
        else:
            adaptado[sco] = min(dimensionado[sco], rep)
            if dimensionado[sco] > rep:
                notas.append(f'{sco}: {dimensionado[sco]:.2f} dimensionado, tope en lo reportado {rep:.2f} (45.1)')
    return adaptado, notas


def ine_de_la_empresa(anexos: Mapping[str, Any], elementos: Iterable[Any], guia: Mapping) -> dict[str, IneUnidad]:
    """108:RF-103, RF-104: por unidad de gestión, lo reportado, lo dimensionado y lo adaptado."""
    org = anexos.get('organizacion', {})
    rep = reportadas(anexos.get('ine', {}))
    clientes, sin_ug = clientes_por_ug(elementos)
    trab = trabajadores_por_ug(org)
    ugs = sorted(set(org.get('unidades_gestion', {})) | set(rep) | set(clientes) | set(trab))
    salida: dict[str, IneUnidad] = {}
    for ug in ugs:
        tipo = org.get('unidades_gestion', {}).get(ug, {}).get('tipo', '')
        u = IneUnidad(ug, tipo, clientes.get(ug, 0), dict(trab.get(ug, {})), rep.get(ug, {}))
        u.dimensionado, u.notas = dimensionar(ug, tipo, u.clientes, u.trabajadores, org, guia)
        u.adaptado, notas = adaptar(u.reportado, u.dimensionado)
        u.notas += notas
        if not u.reportado:
            u.notas.append('la unidad de gestión no reporta INE: lo adaptado es cero por el tope de 45.1')
        salida[ug] = u
    if sin_ug and salida:
        next(iter(salida.values())).notas.append(f'{sin_ug} suministros sin unidad de gestión: no cuentan como '
                                                 'clientes de ninguna')
    return salida


def partidas_ine(unidades: Mapping[str, IneUnidad]) -> tuple[list[tuple[str, float, float]], list[str]]:
    """108:RF-105: lo adaptado como partidas de ``calcular_vnr`` (descripción, cantidad, costo unitario) y los huecos
    de lo que no tiene costo reportado."""
    partidas: list[tuple[str, float, float]] = []
    huecos: list[str] = []
    for ug, u in sorted(unidades.items()):
        for sco, q in sorted(u.adaptado.items()):
            if not q:
                continue
            cu = u.costo_medio(sco)
            if cu is None:
                huecos.append(f'INE {sco} de la unidad de gestión {ug}: sin costo unitario reportado (45.2)')
            else:
                partidas.append((f'{ug} {sco}', q, cu))
    return partidas, huecos


def formato_d1_por_ug(u: IneUnidad, anexo5: Mapping, *, moneda: str = '') -> Formato:
    """108:RF-105: el D1 de una unidad de gestión: por rubro (A a H) lo adaptado y su valor; un rubro con algún
    subcomponente sin costo reportado queda como hueco, nunca en cero."""
    filas = []
    for f in anexo5['filas']:
        if f['grupo'] != '4':
            continue
        letra = f['item']
        scos = {s: q for s, q in u.adaptado.items() if s[:1] == letra and q}
        cant = sum(scos.values())
        faltan = sorted(s for s in scos if u.costo_medio(s) is None)
        if faltan:
            filas.append(FilaFormato('4', letra, f['descripcion'], f['unidad'], cant, None, None,
                                     tuple(f'{s} sin costo unitario reportado (45.2)' for s in faltan)))
            continue
        total = sum(q * u.costo_medio(s) for s, q in scos.items())
        filas.append(FilaFormato('4', letra, f['descripcion'], f['unidad'], cant, total / cant if cant else None,
                                 total / 1000.0))
    return Formato('D1', anexo5['formatos']['D1'], f'unidad de gestión {u.ug}', moneda, tuple(filas), (), u.ug,
                   cabecera=(('Unidad de gestión', u.ug), ('Tipo', u.tipo), ('Clientes', str(u.clientes))))


def tablas_53_54(unidades: Mapping[str, IneUnidad], ine: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """108:RF-106, Anexo 4, Tablas N° 53 y 54: lo adaptado de cada subcomponente se reparte entre sus predios y
    equipos reportados, en el orden de su identificador y hasta lo que reporta cada uno."""
    salida: dict[str, list[dict[str, Any]]] = {'tabla_53': [], 'tabla_54': []}
    for tabla, tipo, campo in (('tabla_53', 'predios', 'superficie'), ('tabla_54', 'equipos', 'cantidad')):
        por: dict[tuple[str, str], list] = defaultdict(list)
        for r in ine.get(tipo, ()):
            if _valorizable(r) and r.get('sco'):
                por[(r.get('ug') or '', r['sco'])].append(r)
        for (ug, sco), filas in sorted(por.items()):
            resto = unidades[ug].adaptado.get(sco, 0.0) if ug in unidades else 0.0
            for r in sorted(filas, key=lambda x: x['codigo']):
                q = min(float(r.get(campo) or 0.0), resto)
                resto -= q
                salida[tabla].append({'codigo': r['codigo'], 'ug': ug, 'subcomponente': sco,
                                      'cantidad_adaptada': round(q, 2), 'costo_unitario': r.get('costo_unitario')})
    return salida
