"""La red adaptada de la empresa modelo según los numerales 3, 4 y 6 y los Anexos 5 y 6 de los TdR del VAD
(108:RF-139 a RF-144, T77).

Por qué existe. Hasta el 2026-12-08 la empresa modelo se armaba sobre la traza real (rural) con el modelo geométrico
del Anexo 5 a medias (TRI_AREA, NTRI, pérdidas MT): faltaban la modalidad del estudio (3), las etapas del SEA (6.4) y
la comprobación de las características de la empresa modelo (6.1, 6.2); la zonificación con los Cuadros N° 10 y 11
(6.5); el costo total a 30 años de cada alternativa y la de mínimo costo (6.8, Anexo 5); la confiabilidad de la red
adaptada con tasas objetivo (6.11); los equipos de MT, la caracterización de circuitos y los entregables del Anexo 6;
el Cuadro N° 18 (6.8.3) y la valorización de las conexiones rurales (9.2.11). Todo número de la norma sale del
registro; las tasas objetivo, los costos y la red los declara el estudio.
"""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping
from typing import Any

from ...aplicacion.vad import VadError
from ...aplicacion.vad.calidad import Cliente, limite_de
from ...aplicacion.vad.complementos import Parte, filas, huellas, numero, reglas, texto
from ...aplicacion.vad.formulas import FormulaError, evaluar, variables
from ...aplicacion.vad.procedimiento import plazos_de_entrega
from ...dominio.registro_normativo import RegistroNormativo
from .modelo_urbano import formulas_de, resolver_tri_area, tasa_i

# ------------------------------------------- modalidad, etapas del SEA y características (3, 6.1, 6.2, 6.4; RF-139)
#: Etapa del SEA (su número en el 6.4) → las partes del estudio que la cumplen.
PARTES_DE_ETAPA = {'1': ('zonificacion',), '2': ('alternativas',), '3': ('costos_unitarios',),
                   '4': ('alternativas', 'cuadro_18'), '7': ('confiabilidad',), '8': ('coym_actividades',),
                   '9': ('coym_actividades',), '10': ('organizacion',), '11': ('organizacion',),
                   '12': ('cuadros_28_29',)}
#: Característica del 6.1 → la parte cuyo resultado la evidencia.
EVIDENCIA_6_1 = {'tecnologia_costo_beneficio': 'alternativas', 'instalaciones_adaptadas_con_holguras_justificadas':
                 'coym_actividades', 'organizacion_eficiente': 'organizacion',
                 'minimo_costo_total_presente': 'alternativas', 'economias_de_escala': 'coym_actividades',
                 'instrumentacion_minima': 'confiabilidad'}


def modalidad_y_etapas(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                       fecha: str | None = None, partes: Mapping[str, Parte] | None = None) -> Parte:
    """108:RF-139: la modalidad del estudio por el número de suministros (estudio propio con empresa modelo o por
    sector típico con sistema modelo, 3) con la fecha de presentación del grupo (10); el estado de cada etapa del SEA
    (6.4) por las partes calculadas; cada característica de la empresa modelo con su evidencia (6.1); y cada restricción
    de la empresa de referencia con cómo la considera el estudio, en lo urbano y en lo rural (6.2)."""
    unidades = ('vad.tdr.3', 'vad.tdr.6', 'vad.tdr.6.1', 'vad.tdr.6.2', 'vad.tdr.6.4', 'vad.tdr.4.1.2')
    leidas, falta = reglas(registro, ('vad.estudio.modalidad', 'vad.empresa_modelo.etapas_sea',
                                      'vad.empresa_modelo.caracteristicas',
                                      'vad.anexo7.restricciones_empresa_referencia'), fecha)
    if falta:
        return Parte('modalidad_y_etapas', unidades, False, falta)
    partes = partes or {}
    mod = leidas['vad.estudio.modalidad'].valor
    sumi = numero(datos.get('suministros'), 'suministros de la empresa', positivo=True)
    tipo = mod['mayor_que_umbral'] if sumi > float(mod['umbral_suministros']) else mod['resto']
    grupo = datos.get('grupo')
    plazos = plazos_de_entrega(registro, int(grupo), fecha=fecha) if grupo is not None else {
        'hueco': 'el estudio no declara su grupo'}
    etapas = []
    for texto_etapa in leidas['vad.empresa_modelo.etapas_sea'].valor:
        num = texto_etapa.split(' ', 1)[0]
        claves = PARTES_DE_ETAPA.get(num, ())
        hechas = [c for c in claves if c in partes and partes[c].calculado]
        etapas.append({'etapa': texto_etapa, 'partes': list(claves),
                       'estado': 'hecha' if claves and len(hechas) == len(claves) else 'pendiente'})
    caracteristicas = {}
    for c in leidas['vad.empresa_modelo.caracteristicas'].valor:
        p = partes.get(EVIDENCIA_6_1.get(c, ''))
        caracteristicas[c] = {'evidencia': EVIDENCIA_6_1.get(c), 'cumple': bool(p and p.calculado)}
    consideradas = datos.get('restricciones_referencia') or {}
    restricciones = {r: str(consideradas.get(r) or '').strip()
                     for r in leidas['vad.anexo7.restricciones_empresa_referencia'].valor}
    sin = [r for r, v in restricciones.items() if not v]
    pendientes = [e['etapa'] for e in etapas if e['estado'] != 'hecha']
    faltan = [*(f'restricción sin considerar: {r}' for r in sin),
              *(f'característica sin evidencia: {c}' for c, v in caracteristicas.items() if not v['cumple'])]
    return Parte('modalidad_y_etapas', unidades, not faltan and not pendientes,
                 '; '.join([*faltan, *(f'etapa pendiente: {e}' for e in pendientes)]),
                 {'modalidad': tipo, 'modelo': mod['modelo'][tipo], 'suministros': sumi,
                  'presentacion': plazos.get('informe'), 'plazos': plazos, 'etapas': etapas,
                  'caracteristicas': caracteristicas, 'restricciones_referencia': restricciones},
                 (f'el Informe del Estudio se presenta a más tardar el {plazos["informe"]}',)
                 if plazos.get('informe') else (), huellas(leidas))


# ------------------------------------------------------------- zonificación (6.5, Cuadros N° 10 y 11; RF-140)
def _zona(densidad: float, cuadro: list[Mapping[str, Any]]) -> Mapping[str, Any]:
    for z in cuadro:
        if (z['desde'] is None or densidad >= z['desde']) and (z['hasta'] is None or densidad < z['hasta']):
            return z
    raise VadError(f'la densidad {densidad:g} MW/km2 no cae en ningún rango del Cuadro N° 10')


def _cuadriculas(puntos: list[tuple[float, float, float]], lado: float, borde: float) -> dict:
    """Cuadrículas de ``lado`` alineadas a múltiplos de su lado (las de 200 m, a múltiplos de 200 en UTM); las de borde (sin sus ocho vecinas con demanda)
    se parten en cuatro de ``borde``; las de demanda cero no existen (6.5.1)."""
    gruesa: dict[tuple[int, int], float] = defaultdict(float)
    for x, y, p in puntos:
        gruesa[(int(math.floor(x / lado)), int(math.floor(y / lado)))] += p
    gruesa = {k: v for k, v in gruesa.items() if v > 0}
    salida: dict[tuple[float, float, float], float] = {}
    for (i, j), p in gruesa.items():
        rodeada = all((i + a, j + b) in gruesa for a in (-1, 0, 1) for b in (-1, 0, 1) if (a, b) != (0, 0))
        if rodeada:
            salida[(i * lado, j * lado, lado)] = p
            continue
        finas: dict[tuple[int, int], float] = defaultdict(float)
        for x, y, q in puntos:
            if int(math.floor(x / lado)) == i and int(math.floor(y / lado)) == j:
                finas[(int(math.floor(x / borde)), int(math.floor(y / borde)))] += q
        for (a, b), q in finas.items():
            if q > 0:
                salida[(a * borde, b * borde, borde)] = q
    return salida


def zonificacion(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                 fecha: str | None = None) -> Parte:
    """108:RF-140: por ciudad, las cuadrículas de densidad MT (MT+BT) y BT de los clientes georreferenciados con su
    demanda máxima simultánea real (nunca la contratada), alineadas a UTM, partidas en el borde y sin las de demanda
    cero (6.5.1); cada cuadrícula MT con su zona del Cuadro N° 10 y su color, y su tipo de red MT y BT del Cuadro N° 11,
    salvo las industriales y las de restricciones (zonas históricas o monumentales, 5.10), que se nombran para su
    evaluación (6.5.2); el plano por ciudad (rectángulos con su zona) y la densidad MT y BT de cada ciudad."""
    unidades = ('vad.tdr.6.5', 'vad.tdr.6.5.1', 'vad.tdr.6.5.2', 'vad.tdr.9.2.i04')
    leidas, falta = reglas(registro, ('vad.zonas.densidad', 'vad.zonas.cuadriculas', 'vad.zonas.tipo_red'), fecha)
    if falta:
        return Parte('zonificacion', unidades, False, falta)
    cuadro10, cuad = leidas['vad.zonas.densidad'].valor, leidas['vad.zonas.cuadriculas'].valor
    tipo_red = leidas['vad.zonas.tipo_red'].valor['por_zona']
    clientes = filas(datos, 'clientes', ('ciudad', 'x', 'y', 'demanda_kw', 'nivel'),
                     numericas=('x', 'y', 'demanda_kw'))
    if any(str(c.get('origen_demanda') or '').lower() == 'contratada' for c in clientes):
        raise VadError('la densidad se calcula con la potencia máxima real, nunca con la contratada (6.5.1)')
    especiales = [(texto(r.get('zona'), 'zona especial'), r) for r in datos.get('zonas_especiales') or []]

    def especial(x: float, y: float) -> str:
        for nombre, r in especiales:
            if r['xmin'] <= x < r['xmax'] and r['ymin'] <= y < r['ymax']:
                return f'{nombre} ({r.get("tipo")})'
        return ''
    ciudades: dict[str, Any] = {}
    for ciudad in sorted({c['ciudad'] for c in clientes}):
        cc = [c for c in clientes if c['ciudad'] == ciudad]
        mt = _cuadriculas([(c['x'], c['y'], c['demanda_kw'] / 1000) for c in cc],
                          cuad['mt']['consolidada_m'], cuad['mt']['borde_m'])
        bt = _cuadriculas([(c['x'], c['y'], c['demanda_kw'] / 1000) for c in cc if c['nivel'] == 'BT'],
                          cuad['bt']['consolidada_m'], cuad['bt']['borde_m'])
        plano, por_zona = [], defaultdict(lambda: {'cuadriculas': 0, 'area_km2': 0.0, 'mw': 0.0})
        for (x0, y0, lado), mw in sorted(mt.items()):
            area = (lado / 1000) ** 2
            z = _zona(mw / area, cuadro10)
            esp = especial(x0 + lado / 2, y0 + lado / 2)
            red = {'mt': 'a evaluar', 'bt': 'a evaluar'} if esp else tipo_red[z['zona']]
            plano.append({'x0': x0, 'y0': y0, 'lado_m': lado, 'mw': mw, 'densidad': mw / area, 'zona': z['zona'],
                          'color': z['color'], 'red_mt': red['mt'], 'red_bt': red['bt'], 'especial': esp})
            pz = por_zona[z['zona']]
            pz['cuadriculas'] += 1
            pz['area_km2'] += area
            pz['mw'] += mw
        area_mt = math.fsum((s / 1000) ** 2 for (_, _, s) in mt)
        area_bt = math.fsum((s / 1000) ** 2 for (_, _, s) in bt)
        ciudades[ciudad] = {'plano': plano, 'por_zona': dict(por_zona),
                            'densidad_mt': math.fsum(mt.values()) / area_mt if area_mt else None,
                            'densidad_bt': math.fsum(bt.values()) / area_bt if area_bt else None,
                            'cuadriculas_bt': len(bt)}
    return Parte('zonificacion', unidades, True, '', {'ciudades': ciudades}, (), huellas(leidas))


# -------------------------------------------- alternativas a 30 años y costo total (6.8, Anexo 5; RF-141)
OBJETIVO = 'CTOTAL'
COMPONENTES = ('CI_INICIAL', 'CI_FUTURO', 'C_MANT', 'C_PERD')


def _resolver(formulas: Mapping[str, tuple[str, str]], valores: dict[str, Any]) -> dict[str, Any]:
    """Evalúa las fórmulas del registro cuyo dato está completo, hasta que ninguna más se pueda (punto fijo)."""
    cambio = True
    while cambio:
        cambio = False
        for nombre, (txt, _) in formulas.items():
            if nombre in valores:
                continue
            vs = variables(txt)
            if all(v in valores for v in vs):
                try:
                    valores[nombre] = evaluar(txt, {v: valores[v] for v in vs})
                    cambio = True
                except FormulaError:
                    continue
    return valores


def _faltan(formulas: Mapping[str, tuple[str, str]], valores: Mapping[str, Any], nombre: str,
            vistos: set[str] | None = None) -> set[str]:
    vistos = vistos if vistos is not None else set()
    if nombre in valores or nombre in vistos:
        return set()
    vistos.add(nombre)
    if nombre not in formulas:
        return {nombre}
    out: set[str] = set()
    for v in variables(formulas[nombre][0]):
        out |= _faltan(formulas, valores, v, vistos)
    return out


def alternativas(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                 fecha: str | None = None) -> Parte:
    """108:RF-141: el costo total de cada alternativa de red integrada MT + SED + BT de cada zona (nivel de tensión,
    conexión del neutro, tecnología, tamaño de transformadores, número de circuitos), CTOTAL = CI_INICIAL + CI_FUTURO
    + C_MANT + C_PERD con las fórmulas del Anexo 5 del registro (MAD o resto), a 30 años con la tasa del art. 79 y
    TRI_AREA en forma cerrada; la de mínimo costo de cada zona, con el cuadro comparativo de todas (6.6.1, 6.6.2, 6.8,
    6.8.1, 9.2.d). Una alternativa a la que le falta un dato queda fuera con los símbolos que le faltan."""
    unidades = ('vad.tdr.6.6', 'vad.tdr.6.6.1', 'vad.tdr.6.6.2', 'vad.tdr.6.8', 'vad.tdr.6.8.1', 'vad.tdr.9.2.d',
                'vad.tdr.anexo.5', 'vad.tdr.anexo5.1', 'vad.tdr.anexo5.2')
    leidas, falta = reglas(registro, ('vad.anexo5.mad.futuro',), fecha)
    if falta:
        return Parte('alternativas', unidades, False, falta)
    horizonte = int(leidas['vad.anexo5.mad.futuro'].valor['horizonte_anios'])
    i = tasa_i(registro, fecha).tasa
    zonas = datos.get('zonas')
    if not isinstance(zonas, list) or not zonas:
        raise VadError('«zonas» es la lista de zonas con su rama del Anexo 5 («mad» o «resto») y sus alternativas')
    salida, avisos = {}, []
    for z in zonas:
        nombre = texto(z.get('zona'), 'zona')
        rama = z.get('rama')
        formulas = formulas_de(registro, rama, fecha)
        comparativo = []
        for a in z.get('alternativas') or []:
            alt = texto(a.get('alternativa'), f'{nombre}: alternativa')
            for c in ('tension_kv', 'neutro', 'tecnologia'):
                if a.get(c) in (None, ''):
                    raise VadError(f'{nombre}/{alt}: falta {c} (6.6.1 y 6.6.2)')
            if a['neutro'] not in ('rigido', 'aislado'):
                raise VadError(f'{nombre}/{alt}: el neutro es «rigido» o «aislado», no {a["neutro"]!r}')
            valores: dict[str, Any] = {**{k: float(v) for k, v in (a.get('valores') or {}).items()},
                                       'i': i, 'anio': [1.0] * horizonte}
            if 'TRI_AREA' not in valores:
                sol = resolver_tri_area(valores, registro, rama, fecha)
                if sol.tri_area is not None:
                    valores.update(TRI_AREA=sol.tri_area, R_BT=sol.r_bt, NTRI=sol.ntri)
            _resolver(formulas, valores)
            fila = {'alternativa': alt, 'tension_kv': a['tension_kv'], 'neutro': a['neutro'],
                    'tecnologia': a['tecnologia'], **{c: valores.get(c) for c in (OBJETIVO, *COMPONENTES)}}
            if OBJETIVO not in valores:
                fila['faltan'] = sorted(_faltan(formulas, valores, OBJETIVO))
                avisos.append(f'{nombre}/{alt}: sin costo total, faltan {", ".join(fila["faltan"])}')
            comparativo.append(fila)
        validas = [f for f in comparativo if f.get(OBJETIVO) is not None]
        elegida = min(validas, key=lambda f: (f[OBJETIVO], f['alternativa'])) if validas else None
        salida[nombre] = {'rama': rama, 'comparativo': comparativo,
                          'elegida': elegida['alternativa'] if elegida else None}
    sin = [k for k, v in salida.items() if v['elegida'] is None]
    return Parte('alternativas', unidades, not sin, '; '.join(f'zona {k}: ninguna alternativa con costo total'
                                                              for k in sin),
                 {'zonas': salida, 'horizonte_anios': horizonte, 'tasa': i}, tuple(avisos), huellas(leidas))


# ------------------------------------------------- confiabilidad de la red adaptada (6.11; RF-142)
def confiabilidad(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
                  fecha: str | None = None) -> Parte:
    """108:RF-142: sobre los circuitos representativos de la red adaptada (secciones con su longitud, sus clientes y su
    protección), una falla en una sección interrumpe a los clientes aguas abajo de la protección más cercana aguas
    arriba (reconectador, seccionalizador, cut-out o la cabecera); con las tasas de avería objetivo y las de
    interrupción por mantenimiento preventivo (cero donde es factible el TCT) y los tiempos de reposición objetivo
    resultan el SAIFI y el SAIDI esperables; la distribución real de la empresa, escalada a esas medias, da el
    porcentaje de clientes que excede N y D por semestre de la NTCSE o NTCSER (Cuadro N° 21, 6.11, Anexo 3.7, 9.2.j)."""
    unidades = ('vad.tdr.6.11', 'vad.tdr.6.11.i01', 'vad.tdr.6.11.i02', 'vad.tdr.6.11.i03', 'vad.tdr.6.11.i04',
                'vad.tdr.6.11.i05', 'vad.tdr.9.2.j', 'vad.tdr.anexo3.7')
    leidas, falta = reglas(registro, ('vad.req.6_11.pautas_suministro', 'vad.req.6_11.cuadro_21'), fecha)
    if falta:
        return Parte('confiabilidad', unidades, False, falta)
    tasas = datos.get('tasas_objetivo') or {}
    for k in ('falla_km_anio', 'mantenimiento_km_anio', 'reposicion_h'):
        if not isinstance(tasas.get(k), Mapping) or not tasas[k]:
            raise VadError(f'«tasas_objetivo.{k}» es {{zona: valor}} (6.11, pautas 2, 3 y 5)')
    circuitos = filas(datos, 'circuitos', ('circuito', 'zona', 'norma', 'nivel', 'servicio', 'sector_tipico',
                                           'secciones'))
    resultado, cuadro21 = {}, defaultdict(lambda: {'clientes': 0.0, 'ci': 0.0, 'cmi': 0.0, 'excede_n': 0.0,
                                                  'excede_d': 0.0})
    for c in circuitos:
        secs = {texto(s.get('seccion'), f'{c["circuito"]}: seccion'): s for s in c['secciones']}
        hijos = defaultdict(list)
        for k, s in secs.items():
            if s.get('padre'):
                if s['padre'] not in secs:
                    raise VadError(f'{c["circuito"]}: la sección {k} cuelga de {s["padre"]!r}, que no está')
                hijos[s['padre']].append(k)

        def abajo(k: str) -> float:
            return numero(secs[k].get('clientes'), f'{c["circuito"]}, {k}, clientes') + math.fsum(abajo(h)
                                                                                               for h in hijos[k])

        def protegida(k: str) -> str:
            while secs[k].get('padre') and not secs[k].get('proteccion'):
                k = secs[k]['padre']
            return k
        total = abajo(next(k for k, s in secs.items() if not s.get('padre')))
        z = c['zona']
        lam, mant, rep = (numero(tasas[t].get(z), f'tasa objetivo {t} de {z}') for t in
                          ('falla_km_anio', 'mantenimiento_km_anio', 'reposicion_h'))
        ci = cmi = 0.0
        for k, s in secs.items():
            largo = numero(s.get('longitud_km'), f'{c["circuito"]}, {k}, longitud')
            afectados = abajo(protegida(k))
            m = 0.0 if s.get('tct') else mant
            ci += (lam + m) * largo * afectados
            cmi += (lam + m) * largo * afectados * rep
        saifi, saidi = ci / total, cmi / total
        lim = limite_de(registro, Cliente(c['circuito'], c['zona'], c['nivel'], c['norma'], c['sector_tipico'],
                                          c['servicio']), fecha)
        dist = c.get('distribucion_real') or []
        exc_n = exc_d = None
        if dist and lim.n is not None:
            mn = math.fsum(x['n'] for x in dist) / len(dist)
            md = math.fsum(x['d'] for x in dist) / len(dist)
            # Semestre: la mitad de lo anual; la curva real escalada a la media objetivo.
            exc_n = sum(1 for x in dist if (x['n'] * saifi / mn if mn else 0) / 2 > lim.n) / len(dist)
            exc_d = sum(1 for x in dist if (x['d'] * saidi / md if md else 0) / 2 > lim.d) / len(dist)
        resultado[c['circuito']] = {'saifi': saifi, 'saidi': saidi, 'n_semestre': saifi / 2, 'd_semestre': saidi / 2,
                                    'limite_n': lim.n, 'limite_d': lim.d, 'excede_n': exc_n, 'excede_d': exc_d}
        fila = cuadro21[(z, c['nivel'])]
        fila['clientes'] += total
        fila['ci'] += ci
        fila['cmi'] += cmi
        fila['excede_n'] += (exc_n or 0) * total
        fila['excede_d'] += (exc_d or 0) * total
    c21 = {f'{z} / {nivel}': {'frecuencia': v['ci'] / v['clientes'] / 2, 'duracion': v['cmi'] / v['clientes'] / 2,
                              'pct_excede_n': v['excede_n'] / v['clientes'], 'pct_excede_d': v['excede_d'] / v['clientes']}
           for (z, nivel), v in cuadro21.items()}
    sin_dist = [k for k, v in resultado.items() if v['excede_n'] is None]
    return Parte('confiabilidad', unidades, not sin_dist,
                 '; '.join(f'{k}: sin la distribución real de la empresa no se da el % que excede' for k in sin_dist),
                 {'circuitos': resultado, 'cuadro_21': c21}, (), huellas(leidas))


# ------------------------------------------------- Anexo 6: equipos de MT, circuitos y entregables (RF-143)
R_ANEXO6 = ('vad.anexo6.equipos_mt.reconectadores', 'vad.anexo6.equipos_mt.seccionalizadores',
            'vad.anexo6.equipos_mt.cut_out', 'vad.anexo6.equipos_mt.criterios', 'vad.anexo6.caracterizacion_circuito',
            'vad.anexo6.entregables')
CARACTERIZACION = ('potencia_max_kw', 'tension_kv', 'salidas_mt', 'salidas_bt', 'proporcion_fases', 'corriente_troncal_a',
                   'km_bt_por_sed')


def _reconectadores_por_cuadro(cuadro: list[Mapping[str, Any]], tension: float, troncal_km: float) -> int:
    """El número de reconectadores del cuadro del Anexo 6 por tensión y longitud del troncal (fuera de rango, 0)."""
    for f in cuadro:
        # El registro escribe «tension_kV» como en el cuadro del TdR: «10» y «22.9 o más».
        t = str(f.get('tension_kV', f.get('tension_kv', '')))
        if (t == '10' and tension <= 10) or (t != '10' and tension >= 22.9):
            claves = sorted((k for k in f if k.startswith('troncal_')), key=len)
            for k in claves:
                partes = k.split('_')
                if partes[1] == 'mayor':
                    if troncal_km > float(partes[2]):
                        return int(f[k])
                elif float(partes[1]) <= troncal_km <= float(partes[2]):
                    return int(f[k])
    return 0


def anexo6(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
           fecha: str | None = None) -> Parte:
    """108:RF-143: por alimentador rural, los reconectadores del cuadro del Anexo 6 por tensión y longitud del troncal
    (como mucho los registrados en serie), cada reconectador y seccionalizador trifásico con su prueba económica C ≤
    Pmsalv × Tfp × Trep × Laap × CuENS × Kim × Kadap (Kim registrado), el unipolar dentro de su corriente y su potencia,
    y los cut-out de cada SED con su fusible y su coordinación (6.8.2, Anexo 6); la caracterización de cada circuito
    con las variables registradas y su grupo por tensión y fase predominante (6.8.2.a); y los entregables: archivos del
    flujo en su formato y en uno importable, y la hoja de cálculo por sector típico (6.8.2.b)."""
    unidades = ('vad.tdr.6.8.2', 'vad.tdr.6.8.2.a', 'vad.tdr.6.8.2.b', 'vad.tdr.anexo.6')
    leidas, falta = reglas(registro, R_ANEXO6, fecha)
    if falta:
        return Parte('anexo6', unidades, False, falta)
    rec, sec, cut = (leidas[k].valor for k in R_ANEXO6[:3])
    kim = float(rec['Kim'])
    circuitos = filas(datos, 'circuitos', ('circuito', *CARACTERIZACION, 'troncal_km', 'equipos'),
                      numericas=('potencia_max_kw', 'tension_kv', 'salidas_mt', 'salidas_bt', 'corriente_troncal_a',
                                 'km_bt_por_sed', 'troncal_km'))
    salida, grupos, problemas = {}, defaultdict(list), []
    for c in circuitos:
        fases = c['proporcion_fases']
        if not isinstance(fases, Mapping) or abs(math.fsum(float(v) for v in fases.values()) - 1) > 1e-6:
            raise VadError(f'{c["circuito"]}: la proporción de circuitos mono, bi y trifásicos suma 1')
        predominante = max(sorted(fases), key=lambda k: fases[k])
        grupos[f'{c["tension_kv"]:g} kV / {predominante}'].append(c['circuito'])
        recomendados = min(_reconectadores_por_cuadro(rec['cuadro'], c['tension_kv'], c['troncal_km']),
                           int(rec['max_en_serie']))
        evaluados = []
        for e in c['equipos']:
            tipo = e.get('tipo')
            nombre = f'{c["circuito"]}/{e.get("id")}'
            if tipo in ('reconectador', 'seccionalizador_trifasico', 'seccionalizador_unipolar'):
                limite = math.prod(numero(e.get(k), f'{nombre}, {k}') for k in ('Pmsalv', 'Tfp', 'Trep', 'Laap',
                                                                                  'CuENS')) * kim
                if tipo != 'seccionalizador_unipolar':
                    limite *= numero(e.get('Kadap'), f'{nombre}, Kadap')
                ok = numero(e.get('costo'), f'{nombre}, costo') <= limite
                if tipo == 'seccionalizador_unipolar':
                    u = sec['unipolar']
                    ok = ok and numero(e.get('corriente_a'), f'{nombre}, corriente') <= u['corriente_carga_max_A'] \
                        and float(e['Pmsalv']) <= u['Pmsalv_max_kW']
                evaluados.append({'equipo': nombre, 'tipo': tipo, 'limite': limite, 'conviene': ok})
            elif tipo == 'cut_out':
                fus = numero(e.get('fusible_a'), f'{nombre}, fusible')
                prot = e.get('protector_a')
                ok = fus <= float(cut['fusible_max_A']) and (prot is None or float(prot) >= 2 * fus)
                evaluados.append({'equipo': nombre, 'tipo': tipo, 'conviene': ok})
            else:
                raise VadError(f'{nombre}: tipo de equipo {tipo!r}')
        n_rec = sum(1 for e in evaluados if e['tipo'] == 'reconectador' and e['conviene'])
        if n_rec > int(rec['max_en_serie']):
            problemas.append(f'{c["circuito"]}: {n_rec} reconectadores en serie, más de {rec["max_en_serie"]}')
        salida[c['circuito']] = {'reconectadores_cuadro': recomendados, 'equipos': evaluados,
                                 'fase_predominante': predominante}
    ent = datos.get('entregables') or {}
    req = leidas['vad.anexo6.entregables'].valor
    faltan_ent = [k for k in req if not ent.get(k)]
    if ent.get('hoja_de_calculo') and not ent.get('sectores_tipicos'):
        faltan_ent.append('la hoja de cálculo agrupada por sector típico')
    motivo = '; '.join([*problemas, *(f'falta el entregable {k}' for k in faltan_ent)])
    return Parte('anexo6', unidades, not motivo, motivo,
                 {'circuitos': salida, 'grupos': dict(grupos), 'entregables': {k: ent.get(k) for k in req},
                  'kim': kim}, (), huellas(leidas))


# ------------------------------------------ Cuadro N° 18 y conexiones rurales (6.8.3, 9.2.11; RF-144)
def cuadro_18(registro: RegistroNormativo, datos: Mapping[str, Any], *, periodo: str,
              fecha: str | None = None) -> Parte:
    """108:RF-144: el Cuadro N° 18 del VNR no eléctrico con cada fila del registro desde su lista detallada
    (descripción, cantidad, precio unitario y costo total que cuadra), el total de la empresa y su reparto a MT, SED y
    BT en proporción al VNR eléctrico de cada una (6.8.3, 9.2.e); y la valorización de las conexiones eléctricas rurales
    de cada SER, cantidad por costo unitario (9.2.11)."""
    unidades = ('vad.tdr.6.8.3', 'vad.tdr.9.2.e', 'vad.tdr.9.2.c', 'vad.tdr.9.2.i11')
    leidas, falta = reglas(registro, ('vad.req.6_8_3.cuadro_18', 'vad.req.6_8_3.lista_detallada',
                                      'vad.req.6_8_3.reparto_mt_bt_sed'), fecha)
    if falta:
        return Parte('cuadro_18', unidades, False, falta)
    filas18 = [f[0] for f in leidas['vad.req.6_8_3.cuadro_18'].valor['filas'] if f[0] != 'Total Empresa']
    listas = datos.get('listas') or {}
    raras = sorted(set(listas) - set(filas18))
    if raras:
        raise VadError(f'filas que no son del Cuadro N° 18: {", ".join(raras)}')
    cuadro, total = {}, 0.0
    for f in filas18:
        items = listas.get(f) or []
        sub = 0.0
        cant = 0.0
        for k, it in enumerate(items, 1):
            q = numero(it.get('cantidad'), f'{f}, ítem {k}, cantidad')
            pu = numero(it.get('precio_unitario'), f'{f}, ítem {k}, precio unitario')
            ct = numero(it.get('costo_total'), f'{f}, ítem {k}, costo total')
            texto(it.get('descripcion'), f'{f}, ítem {k}, descripción')
            if abs(q * pu - ct) > 1e-6 * max(1.0, ct):
                raise VadError(f'{f}, ítem {k}: cantidad × precio unitario = {q * pu:g} y el costo total es {ct:g}')
            sub += ct
            cant += q
        cuadro[f] = {'cantidad': cant, 'total_miles': sub / 1000}
        total += sub
    vnr = datos.get('vnr_electrico') or {}
    base = math.fsum(numero(vnr.get(k), f'VNR eléctrico {k}') for k in ('MT', 'SED', 'BT') if k in vnr)
    reparto = {k: total * float(vnr[k]) / base for k in ('MT', 'SED', 'BT') if k in vnr} if base else {}
    conexiones = {}
    for c in datos.get('conexiones_rurales') or []:
        ser = texto(c.get('ser'), 'conexiones rurales: ser')
        conexiones[ser] = conexiones.get(ser, 0.0) + numero(c.get('cantidad'), f'{ser}, cantidad') * numero(
            c.get('costo_unitario'), f'{ser}, costo unitario')
    huecos = [h for h, ok in (('el VNR eléctrico de MT, SED y BT para el reparto', reparto),
                              ('las conexiones rurales de los SER', conexiones)) if not ok]
    return Parte('cuadro_18', unidades, not huecos, '; '.join(f'falta {h}' for h in huecos),
                 {'cuadro_18': cuadro, 'total_empresa_miles': total / 1000, 'reparto': reparto,
                  'conexiones_rurales': conexiones}, (), huellas(leidas))
