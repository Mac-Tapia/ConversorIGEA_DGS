"""Los formatos del Sistema Eléctrico a Remunerar (F-201 a F-211, sin el F-205 ni el F-208), celda a celda en su
plantilla oficial (107:RF-158).

Por qué: los cálculos del planeamiento (``planeamiento``: capacidad óptima, cargabilidad con la no coincidente,
redistribución, alimentadores de MT, sección óptima) y el programa de la alternativa elegida no llegaban a ningún
formato: F-201 a F-211 salían como plantilla «sin mapeo». Estas plantillas no tienen una fila de ejemplo que se repita
como las de la demanda: son secciones apiladas (una SET de 6 filas, un SET de 5, una línea de 1) dentro de grupos
(«SET MAT/AT», «SET AT/MT», «LÍNEAS MAT»…). Cada formato escribe sus secciones en orden desde la primera fila del grupo;
si no caben en las filas que reserva la plantilla, dice dónde insertar las que faltan (``insertar_en``) y las de abajo
ya cuentan con ellas. Los rótulos de la plantilla se comprueban antes de escribir; los textos de ejemplo de las filas
usadas o sobrantes se vacían con su motivo; un valor que falta sale vacío con su causa, nunca supuesto.

Los formatos que lee PIT-C (vínculos del Gráfico 2) son estas mismas celdas: aquí no se escribe ningún libro.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from ...dominio.pit import PitError
from ...dominio.registro_normativo import RegistroNormativo
from .plantillas import MOTOR, comprobar as _comprobar, letra as _letra, numero as _numero, plantilla as _plantilla

__all__ = ['CONSTRUCTORES', 'FUENTE', 'EQUIPOS_F209', 'equipamiento_por_set', 'fuente_ser', 'mapeador',
           'resumen_por_area']

#: Clave de la fuente de estos formatos en ``llenado.llenar_formatos``: ``{'fuente', 'area', ...}`` con lo que pide
#: cada constructor (ver cada ``_fNNN``).
FUENTE = 'ser'
#: Los equipos de cada SET del F-209, en el orden de sus filas (11 a 23), y el tipo de elemento o de celda del
#: programa que cuenta en cada uno.
EQUIPOS_F209 = (('Celda de Línea', 'celda:linea'), ('Celda de Transformador', 'celda:transformador'),
                ('Celda de Alimentadores', 'celda:alimentador'), ('Celda de Compensador', 'celda:compensador'),
                ('Celda de Acoplamiento', 'celda:acoplamiento'), ('Celda de Medición', 'celda:medicion'),
                ('Transformador de Potencia', 'trafo'), ('Compensador', 'compensacion'),
                ('S.S.A.A', 'ssaa'), ('Obras Civiles Generales', 'obras_civiles'),
                ('Edificio de Control', 'edificio_control'), ('Red de Tierra Profunda', 'red_tierra'),
                ('Instalaciones Eléctricas al Exterior', 'instalaciones_exterior'))
_VACIADA = 'texto de ejemplo de la plantilla en una fila del formato: se deja vacía'


class _Hoja:
    """Las celdas de un formato con su traza: rótulos comprobados, filas por grupo e inserciones."""

    def __init__(self, registro: RegistroNormativo, codigo: str, fuente: Mapping[str, Any], fecha: str | None):
        if not str((fuente or {}).get('nombre') or '').strip() or not str(fuente.get('huella') or '').strip():
            raise PitError(f'{codigo}: la fuente necesita su nombre y su huella')
        self.codigo = codigo
        self.plantilla, rv = _plantilla(registro, codigo, fecha)
        self.regla = {'clave': rv.regla.clave, 'norma': rv.norma.acto, 'estado': rv.estado, 'pagina': rv.regla.pagina,
                      'huella': rv.huella()}
        self.base = {'fuente': {'nombre': str(fuente['nombre']), 'huella': str(fuente['huella'])}, 'motor': MOTOR,
                     'regla': self.regla}
        self.celdas: list[dict[str, Any]] = []
        self.huecos: list[dict[str, Any]] = []
        self.insertar: dict[str, int] = {}
        self.insertar_en: list[dict[str, Any]] = []
        self.avisos: list[str] = []
        self.desplazamiento = 0

    def rotulo(self, fila: int, letra: str, texto: str) -> None:
        _comprobar(self.codigo, self.plantilla, fila, letra, texto)

    def rotulo_nivel(self, fila: int, letra: str, nivel: str) -> None:
        """El rótulo de un nivel de tensión («MAT (…)»): su primera palabra es el nivel; lo de dentro es de la norma."""
        hallado = str(self.plantilla.get((fila, letra)) or '')
        if (hallado.split() or [''])[0] != nivel:
            raise PitError(f'{self.codigo}: el mapeo espera el nivel {nivel} en {letra}{fila} y la plantilla trae '
                           f'{hallado!r}; la plantilla cambió y hay que revisar config/pit_mapeo_formatos.json')

    def poner(self, fila_plantilla: int, letra: str, campo: str, valor: Any, calculo: str, *, bloque: str = 'datos',
              motivo: str | None = None, fila_real: int | None = None, limpiar: bool = False,
              origen: Mapping[str, Any] | None = None) -> None:
        fila = fila_real if fila_real is not None else fila_plantilla + self.desplazamiento
        traza = {**self.base, 'campo': campo, 'calculo': calculo}
        if valor is None:
            traza['motivo'] = motivo or f'la fuente no trae «{campo}»'
        c = {'id': f'{self.codigo}!{bloque}:{fila}:{letra}', 'cuadro': self.codigo, 'bloque': bloque, 'fila': fila,
             'campo': campo, 'columna': letra, 'celda': f'{self.codigo}!{letra}{fila}', 'valor': valor,
             'traza': traza, '_plantilla': (fila_plantilla, letra)}
        if limpiar:
            c['limpiar'] = True
        if origen and valor is not None:
            # 107:RF-130: la celda sale de otro formato (art. 30.2, Gráfico 2); ``vinculos_formatos`` la vincula.
            c['origen'] = dict(origen)
        self.celdas.append(c)

    def grupo(self, bloque: str, inicio: int, fin: int, usadas: int) -> int:
        """Reserva ``usadas`` filas desde ``inicio`` (plantilla) en un grupo que llega a ``fin``; devuelve la fila real
        de inicio y deja dicho dónde insertar las que faltan. Las filas sobrantes de la plantilla se vacían."""
        capacidad = fin - inicio + 1
        real = inicio + self.desplazamiento
        if usadas > capacidad:
            extra = usadas - capacidad
            self.insertar[bloque] = extra
            self.insertar_en.append({'hoja': self.codigo, 'bloque': bloque, 'fila': real + capacidad, 'filas': extra})
        for f in range(inicio, fin + 1):
            for (fp, letra), texto in self.plantilla.items():
                if fp == f and texto.strip():
                    self.poner(f, letra, 'ejemplo', None, 'texto de ejemplo de la plantilla', bloque=bloque,
                               motivo=_VACIADA, fila_real=real + (f - inicio), limpiar=True)
        return real

    def cerrar_grupo(self, bloque: str) -> None:
        self.desplazamiento += self.insertar.get(bloque, 0)

    def resultado(self) -> dict[str, Any]:
        return {'codigo': self.codigo, 'celdas': self.celdas, 'huecos': self.huecos, 'filas_a_insertar': self.insertar,
                'insertar_en': self.insertar_en, 'grupos_a_insertar': {}, 'regla': self.regla, 'avisos': self.avisos}


def _cabecera(h: _Hoja, fila: int, rotulo: str, letra: str, campo: str, valor: Any) -> None:
    h.rotulo(fila, 'A', rotulo)
    h.poner(fila, letra, campo, valor, 'dato del estudio', bloque='cabecera',
            motivo=f'el estudio no declara «{campo}»', fila_real=fila)


def _r(v: Any, nd: int = 2) -> Any:
    return round(float(v), nd) if isinstance(v, (int, float)) else None


def _anios_columnas(h: _Hoja, fila_rotulo: int, desde: str, primero: int, ultimo: int) -> dict[int, str]:
    """Año → letra de la serie de años de la plantilla (comprobada contra sus rótulos)."""
    salida = {}
    for k, a in enumerate(range(primero, ultimo + 1)):
        letra = _letra(_numero(desde) + k)
        h.rotulo(fila_rotulo, letra, str(a))
        salida[a] = letra
    return salida


# ------------------------------------------------------------------------------------------------------- F-201
def _f201(registro: RegistroNormativo, e: Mapping[str, Any], fecha: str | None) -> dict[str, Any]:
    """``optimas``: zona (``centrica``, ``periferica``) → resultado de ``planeamiento.capacidad_optima_set``;
    ``criterios``: zona → textos; ``metodologia`` (referencia bibliográfica) va como aviso si falta."""
    h = _Hoja(registro, 'F-201', e['fuente'], fecha)
    _cabecera(h, 4, 'ÁREA DE DEMANDA:', 'B', 'area', e.get('area'))
    _cabecera(h, 5, 'SISTEMA ELÉCTRICO:', 'B', 'sistema', e.get('sistema'))
    for zona, titulo, f_crit, f_res, f_opt in (('centrica', 'SUBESTACIÓN URBANA CÉNTRICA', 9, 14, 18),
                                               ('periferica', 'SUBESTACIÓN URBANA PERIFÉRICA', 21, 26, 30)):
        h.rotulo(f_crit - 2, 'A', titulo)
        h.rotulo(f_res - 1, 'A', 'Potencia MVA')
        h.rotulo(f_res - 1, 'B', 'Costo total US$')
        h.rotulo(f_opt, 'A', '3. Capacidad Óptima (MVA)')
        opt = (e.get('optimas') or {}).get(zona)
        crit = list((e.get('criterios') or {}).get(zona) or ())
        real = h.grupo(f'criterios_{zona}', f_crit, f_crit + 2, len(crit))
        for i, t in enumerate(crit):
            h.poner(f_crit + min(i, 2), 'A', 'criterio', f'- {t}', 'criterio asumido (num. 12.1.8.e)',
                    bloque=f'criterios_{zona}', fila_real=real + i)
        h.cerrar_grupo(f'criterios_{zona}')
        filas = list((opt or {}).get('filas') or ())
        real = h.grupo(f'potencias_{zona}', f_res, f_res + 3, len(filas))
        for i, f in enumerate(filas):
            fp = f_res + min(i, 3)
            h.poner(fp, 'A', 'mva', _r(f['mva']), 'tamaño del Módulo Estándar', bloque=f'potencias_{zona}',
                    fila_real=real + i)
            h.poner(fp, 'B', 'costo_total', _r(f['costo_total']), 'inversión + OyM a valor presente (nota 1)',
                    bloque=f'potencias_{zona}', fila_real=real + i)
        h.cerrar_grupo(f'potencias_{zona}')
        motivo = None if opt else f'el estudio no evalúa la SET urbana {zona}'
        h.poner(f_opt, 'B', 'optima_mva', _r((opt or {}).get('optima_mva')), 'la de menor costo total (nota 2)',
                bloque=f'optima_{zona}', motivo=motivo)
    if not e.get('metodologia'):
        h.avisos.append('F-201: el estudio no declara la metodología con su referencia bibliográfica')
    return h.resultado()


# ------------------------------------------------------------------------------------------- F-202 y F-203
def _secciones_set(h: _Hoja, sets: Sequence[Mapping[str, Any]], anios: dict[int, str], comentarios: bool) -> None:
    """Cada SET en su sección (MAX. DEM., una fila por devanado, P. INST. y FACTOR DE USO; con transformadores de tres
    devanados, el factor de uso de cada devanado, nota del formato) y, al pie, los totales de las SET AT/MT (filas 50
    y 51). La máxima demanda va sin decimales (nota 1) y la potencia instalada con dos (nota 2)."""
    h.rotulo(50, 'A', 'MAX. DEM. TOTAL SET AT/MT (MVA)')
    h.rotulo(51, 'A', 'POTENCIA INSTALADA TOTAL (MVA)')
    totales = {'demanda': {}, 'instalada': {}}
    for grupo, inicio, fin in (('MAT/AT', 10, 29), ('AT/MT', 30, 49)):
        propios = [s for s in sets if s.get('nivel') == grupo]
        usadas = sum(2 + len(s['trafos']) + max(1, len(s.get('factores') or ())) for s in propios)
        bloque = f'set_{grupo}'
        real = h.grupo(bloque, inicio, fin, usadas)
        f = real
        for s in propios:
            def fila(campo: str, desc: str, serie: Mapping[int, Any], *, nd: int = 2, lado=None, kv=None,
                     anio=None, calc='', motivo=None):
                nonlocal f
                fp = min(inicio + (f - real), fin)
                h.poner(fp, 'A', 'sistema', s.get('sistema'), 'dato del estudio', bloque=bloque, fila_real=f,
                        motivo='el estudio no declara el sistema eléctrico de la SET')
                h.poner(fp, 'B', 'set', s['set'], 'dato del estudio', bloque=bloque, fila_real=f)
                h.poner(fp, 'C', campo, desc, 'rótulo de la fila', bloque=bloque, fila_real=f)
                if lado is not None:
                    h.poner(fp, 'D', 'lado', lado, 'dato del transformador', bloque=bloque, fila_real=f)
                    h.poner(fp, 'E', 'kv', kv, 'dato del transformador', bloque=bloque, fila_real=f,
                            motivo='la red no trae la tensión del devanado')
                    h.poner(fp, 'F', 'anio_fabricacion', anio, 'dato del transformador', bloque=bloque, fila_real=f,
                            motivo='la red no trae el año de fabricación')
                for a, letra in anios.items():
                    h.poner(fp, letra, campo, _r(serie.get(a), nd), calc, bloque=bloque, fila_real=f,
                            motivo=motivo or f'sin valor del año {a}')
                if comentarios and campo == 'factor_uso':
                    h.poner(fp, 'AL', 'comentario', s.get('comentario'), 'medidas de la redistribución',
                            bloque=bloque, fila_real=f, motivo='sin redistribución en esta SET')
                f += 1
            fila('max_dem', 'MAX. DEM.', s['demanda'], nd=0, motivo=None if s['demanda'] else s.get('motivo'),
                 calc='máxima demanda no coincidente de la SET (MVA, F-120), sin decimales (nota 1)')
            for t in s['trafos']:
                fila('trafo', t['id'], t.get('demanda') or {}, nd=0, lado=t.get('lado'), kv=t.get('kv'),
                     anio=t.get('anio_fabricacion'), motivo=t.get('motivo'), calc='máxima demanda del devanado (MVA), sin decimales (nota 1)')
            fila('p_inst', 'P. INST.', s['instalada'], calc='potencia ONAF instalada (MVA), dos decimales (nota 2)')
            factores = list(s.get('factores') or ())
            if not factores:
                factores = [('FACTOR DE USO', {a: (s['demanda'][a] / s['instalada'][a])
                                               if s['instalada'].get(a) and s['demanda'].get(a) is not None else None
                                               for a in anios})]
            for desc, uso in factores:
                fila('factor_uso', desc, uso, calc='máxima demanda / potencia instalada')
                excede = [a for a, v in uso.items() if v is not None and v > 1]
                if excede and comentarios:
                    h.avisos.append(f'{h.codigo}: {s["set"]} {desc} mayor que 1 en {excede}: tras la redistribución '
                                    'no debería quedar ninguno en el horizonte')
            if grupo == 'AT/MT':
                for clave in ('demanda', 'instalada'):
                    for a in anios:
                        if s[clave].get(a) is not None:
                            totales[clave][a] = totales[clave].get(a, 0.0) + float(s[clave][a])
        h.cerrar_grupo(bloque)
    for fila_p, clave, campo, nd in ((50, 'demanda', 'total_max_dem', 0), (51, 'instalada', 'total_p_inst', 2)):
        for a, letra in anios.items():
            h.poner(fila_p, letra, campo, _r(totales[clave].get(a), nd), f'suma de las SET AT/MT del año {a}',
                    bloque='totales', motivo='sin SET AT/MT en el estudio')


def _sets_desde_filas(filas: Sequence[Mapping[str, Any]], niveles: Mapping[str, str],
                      sistemas: Mapping[str, str]) -> list[dict[str, Any]]:
    """Las filas de ``planeamiento.cargabilidad_no_coincidente`` agrupadas por SET para el F-202. La demanda y la
    potencia de la SET cuentan cada transformador una vez (por su devanado mayor, el primario): sumar los tres
    devanados de uno de tres contaría tres veces la misma carga. Con transformadores de tres devanados, el factor de
    uso va por devanado (nota del formato)."""
    sets: dict[str, dict[str, Any]] = {}
    por_trafo: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for f in filas:
        s = sets.setdefault(str(f['set']), {'set': f['set'], 'nivel': niveles.get(str(f['set'])),
                                            'sistema': sistemas.get(str(f['set'])), 'trafos': [], 'demanda': {},
                                            'instalada': {}, 'factores': []})
        s['trafos'].append({'id': f'{f["trafo"]}:{f["devanado"]}', 'lado': f['devanado'], 'kv': f.get('kv'),
                            'anio_fabricacion': f.get('anio_fabricacion'), 'demanda': f['demanda_mva'],
                            'capacidad': float(f['capacidad_mva']), 'motivo': f.get('motivo')})
        if f.get('motivo'):
            s.setdefault('motivo', f['motivo'])
        por_trafo.setdefault((str(f['set']), str(f['trafo'])), []).append(f)
    tres = {k for k, devs in por_trafo.items() if len(devs) > 1}
    for (s_id, _t), devs in por_trafo.items():
        s = sets[s_id]
        mayor = max(devs, key=lambda d: float(d['capacidad_mva']))
        for a, v in mayor['demanda_mva'].items():
            s['demanda'][a] = s['demanda'].get(a, 0.0) + v
        # 107:RF-356: con obras, la potencia de un transformador solo cuenta los años en que está en servicio.
        for a, mva in (mayor.get('capacidad_por_anio') or
                       dict.fromkeys(mayor['demanda_mva'], float(mayor['capacidad_mva']))).items():
            s['instalada'][a] = s['instalada'].get(a, 0.0) + mva
    for s_id, s in sets.items():
        if any(k[0] == s_id for k in tres):
            s['factores'] = [(f'FACTOR DE USO {t["id"]}', {a: v / t['capacidad'] for a, v in t['demanda'].items()})
                             for t in s['trafos']]
    return list(sets.values())


def _f202(registro: RegistroNormativo, e: Mapping[str, Any], fecha: str | None) -> dict[str, Any]:
    """``cargabilidad``: filas de ``planeamiento.cargabilidad_no_coincidente`` (años del horizonte 0 a 30);
    ``niveles`` y ``sistemas``: SET → «MAT/AT» o «AT/MT» y su sistema eléctrico."""
    h = _Hoja(registro, 'F-202', e['fuente'], fecha)
    _cabecera(h, 5, 'ÁREA DE DEMANDA', 'B', 'area', e.get('area'))
    anios = _anios_columnas(h, 8, 'G', 0, 30)
    sets = _sets_desde_filas(e.get('cargabilidad') or (), e.get('niveles') or {}, e.get('sistemas') or {})
    sin = [s['set'] for s in sets if s['nivel'] not in ('MAT/AT', 'AT/MT')]
    if sin:
        raise PitError(f'F-202: SET sin nivel MAT/AT o AT/MT declarado: {sin}')
    _secciones_set(h, sets, anios, comentarios=False)
    h.avisos += [f'F-202: {a}' for a in e.get('avisos') or ()]
    for s in sets:
        for t in s['trafos']:
            supera = next((a for a in sorted(t['demanda']) if t['demanda'][a] is not None and
                           t['demanda'][a] > t['capacidad']), None)
            if supera is not None:
                h.avisos.append(f'F-202: {s["set"]} {t["id"]} supera su capacidad en el año {supera}')
    return h.resultado()


def _f203(registro: RegistroNormativo, e: Mapping[str, Any], fecha: str | None) -> dict[str, Any]:
    """La demanda de las SET tras la redistribución (rotaciones y traspasos de ``planeamiento.medidas_sin_inversion`` y
    ``transferencia_mt``), con los transformadores y SET nuevos (nota 1): ``cargabilidad`` (filas de
    ``planeamiento.cargabilidad_no_coincidente`` con la demanda redistribuida), ``niveles``, ``sistemas`` y
    ``comentarios`` (SET → texto de la medida)."""
    h = _Hoja(registro, 'F-203', e['fuente'], fecha)
    _cabecera(h, 5, 'ÁREA DE DEMANDA', 'B', 'area', e.get('area'))
    h.rotulo(7, 'AL', 'COMENTARIOS')
    anios = _anios_columnas(h, 8, 'G', 0, 30)
    sets = _sets_desde_filas(e.get('cargabilidad') or (), e.get('niveles') or {}, e.get('sistemas') or {})
    sin = [s['set'] for s in sets if s['nivel'] not in ('MAT/AT', 'AT/MT')]
    if sin:
        raise PitError(f'F-203: SET sin nivel MAT/AT o AT/MT declarado: {sin}')
    for s in sets:
        s['comentario'] = (e.get('comentarios') or {}).get(str(s['set']))
    _secciones_set(h, sets, anios, comentarios=True)
    h.avisos += [f'F-203: {a}' for a in e.get('avisos') or ()]
    return h.resultado()


# ------------------------------------------------------------------------------------------------------- F-204
def _f204(registro: RegistroNormativo, e: Mapping[str, Any], fecha: str | None) -> dict[str, Any]:
    """``alimentadores``: filas de ``planeamiento.alimentadores_mt`` (años del horizonte), ``sistemas`` y ``kv``
    (SET → valor)."""
    h = _Hoja(registro, 'F-204', e['fuente'], fecha)
    _cabecera(h, 4, 'ÁREA DE DEMANDA:', 'B', 'area', e.get('area'))
    anios = _anios_columnas(h, 7, 'E', 0, 30)
    for f, t in ((8, 'Demanda (1)'), (9, 'Capacidad por Alimentador (2)'), (10, 'Alimentadores Existentes'),
                 (11, 'Alimentadores Necesarios'), (12, 'Nuevos Alimentadores')):
        h.rotulo(f, 'C', t)
    filas = [x for x in e.get('alimentadores') or () if not x.get('motivo')]
    for x in e.get('alimentadores') or ():
        if x.get('motivo'):
            h.huecos.append({'bloque': 'sets', 'causa': f'{x["set"]}: {x["motivo"]}'})
    real = h.grupo('sets', 8, 22, 5 * len(filas))
    for k, x in enumerate(filas):
        for j, (campo, rot) in enumerate((('demanda_mw', 'Demanda'), ('capacidad_mw', 'Capacidad por Alimentador'),
                                          ('existentes', 'Alimentadores Existentes'),
                                          ('necesarios', 'Alimentadores Necesarios'),
                                          ('nuevos', 'Nuevos Alimentadores'))):
            f = real + 5 * k + j
            fp = min(8 + 5 * k + j, 22)
            h.poner(fp, 'A', 'sistema', (e.get('sistemas') or {}).get(x['set']), 'dato del estudio', bloque='sets',
                    fila_real=f)
            h.poner(fp, 'B', 'set', x['set'], 'dato del estudio', bloque='sets', fila_real=f)
            h.poner(fp, 'C', campo, rot, 'rótulo de la fila', bloque='sets', fila_real=f)
            h.poner(fp, 'D', 'kv', x.get('kv') or (e.get('kv') or {}).get(x['set']), 'dato de la red', bloque='sets', fila_real=f)
            for a, letra in anios.items():
                d = x['anios'].get(a)
                v = None if d is None else (round(x['capacidad_mw']) if campo == 'capacidad_mw' else
                                            round(d[campo]) if campo == 'demanda_mw' else d[campo])
                # Demanda → SER (Gráfico 2): la demanda no coincidente de la SET en el año a es la suma de la de sus
                # barras en el F-120, sin decimales como la escribe este formato.
                fila_con = {'set': x['set'], **({'tension_kv': x['kv']} if x.get('kv') is not None else {})}
                origen = ({'formato': 'F-120', 'fila_con': fila_con, 'campo': f'potencia_mw[{a}]',
                           'suma': True, 'redondeo': 0} if campo == 'demanda_mw' else None)
                h.poner(fp, letra, campo, v, 'num. 12.1.8.a: demanda no coincidente / capacidad por alimentador',
                        bloque='sets', fila_real=f, motivo=f'sin demanda del año {a}', origen=origen)
    h.cerrar_grupo('sets')
    return h.resultado()


# ------------------------------------------------------------------------------------------------------- F-206
_F206_LINEA = (('A', 'nombre'), ('B', 'codigo'), ('C', 'kv'), ('D', 'ternas'), ('E', 'tipo_conductor'),
               ('F', 'seccion_mm2'), ('G', 'peso_kg_m'), ('H', 'longitud_km'), ('I', 'max_i_ka'), ('J', 'r_ohm_per_km'),
               ('K', 'x_ohm_per_km'), ('L', 'g_mho_per_km'), ('M', 'b_mho_per_km'), ('N', 'guarda_numero'),
               ('O', 'guarda_tipo'), ('P', 'guarda_seccion_mm2'))
_F206_TRAFO2 = (('A', 'id'), ('B', 'codigo'), ('C', 'set'), ('D', 'sn_mva'), ('E', 'vn_hv_kv'), ('F', 'vn_lv_kv'),
                ('G', 'grupo_conexion'), ('H', 'taps'), ('I', 'vk_percent'), ('J', 'pcu_percent'), ('K', 'pfe_percent'),
                ('L', 'tipo_regulacion'), ('M', 'peso_kg'), ('N', 'peso_cobre_kg'))
_F206_TRAFO3 = (('A', 'id'), ('B', 'codigo'), ('C', 'set'), ('D', 'sn_hv_mva'), ('E', 'sn_mv_mva'), ('F', 'sn_lv_mva'),
                ('G', 'vn_hv_kv'), ('H', 'vn_mv_kv'), ('I', 'vn_lv_kv'), ('J', 'grupo_conexion'), ('K', 'taps'),
                ('L', 'vk_hv_percent'), ('M', 'vk_mv_percent'), ('N', 'vk_lv_percent'), ('O', 'pcu_ps_percent'),
                ('P', 'pcu_pt_percent'), ('Q', 'pcu_st_percent'), ('R', 'pfe_percent'), ('S', 'tipo_regulacion'),
                ('T', 'peso_kg'), ('U', 'peso_cobre_kg'))
_F206_COMP = (('A', 'tipo_compensador'), ('B', 'codigo'), ('C', 'set'), ('D', 'kv'))
#: Las columnas de cada clase de compensador (filas 42 a 44 de la plantilla): un capacitor no llena las del síncrono
#: ni las del SVC, y esas celdas no son huecos.
_F206_COMP_CLASE = {'sincrono': (('E', 'q_ind_mvar'), ('F', 'q_cap_mvar'), ('G', 'velocidad_rpm'), ('H', 'polos')),
                    'svc': (('I', 'q_ind_mvar'), ('J', 'q_cap_mvar')),
                    'capacitor': (('K', 'q_mvar'), ('L', 'bancos'), ('M', 'condensadores_por_banco'),
                                  ('N', 'mvar_por_condensador'))}


def _derivados(el: Mapping[str, Any]) -> dict[str, Any]:
    """Los campos del F-206 que la red escribe de otra forma: el nombre de la línea (SET de envío – SET de recepción) y
    G y B por km desde la capacitancia (nF/km a 60 Hz si la red no da su frecuencia)."""
    d = dict(el)
    if el.get('tipo') == 'linea':
        d.setdefault('nombre', f'{el.get("desde")} - {el.get("hasta")}')
        d.setdefault('codigo', el.get('id'))
        if isinstance(el.get('c_nf_per_km'), (int, float)) and 'b_mho_per_km' not in el:
            d['b_mho_per_km'] = 2 * math.pi * float(el.get('frecuencia_hz') or 60) * float(el['c_nf_per_km']) * 1e-9
        d.setdefault('ternas', 2 if el.get('doble_terna') else 1)
    if el.get('tipo') == 'trafo2' and isinstance(el.get('vkr_percent'), (int, float)):
        d.setdefault('pcu_percent', el['vkr_percent'])
    return d


def _f206(registro: RegistroNormativo, e: Mapping[str, Any], fecha: str | None) -> dict[str, Any]:
    """``altas``: los elementos nuevos de la alternativa seleccionada (``linea``, ``trafo2``, ``trafo3``,
    ``compensacion``), con los parámetros del libro de la red. Cada parámetro que pide el formato y la alta no trae
    sale vacío con su causa y se cuenta en ``huecos``."""
    h = _Hoja(registro, 'F-206', e['fuente'], fecha)
    _cabecera(h, 4, 'ÁREA DE DEMANDA :', 'B', 'area', e.get('area'))
    h.rotulo(6, 'A', 'LÍNEAS DE TRANSMISIÓN')
    h.rotulo(19, 'A', 'TRANSFORMADORES DE POTENCIA DE DOS DEVANADOS')
    h.rotulo(30, 'A', 'TRANSFORMADORES DE POTENCIA DE TRES DEVANADOS')
    h.rotulo(40, 'A', 'EQUIPOS DE COMPENSACIÓN')
    altas = [_derivados(a) for a in e.get('altas') or ()]
    for tipo, inicio, fin, columnas in (('linea', 11, 15, _F206_LINEA), ('trafo2', 23, 27, _F206_TRAFO2),
                                        ('trafo3', 33, 37, _F206_TRAFO3), ('compensacion', 45, 49, _F206_COMP)):
        propios = [a for a in altas if a.get('tipo') == tipo]
        real = h.grupo(tipo, inicio, fin, len(propios))
        faltan: dict[str, list[str]] = {}
        for i, a in enumerate(propios):
            propias = columnas
            if tipo == 'compensacion':
                clase = _F206_COMP_CLASE.get(str(a.get('clase') or '').lower())
                if clase is None:
                    h.huecos.append({'bloque': tipo, 'causa': f'{a.get("id")}: sin clase de compensador (sincrono, '
                                                              'svc o capacitor): no se sabe qué columnas llena'})
                propias = columnas + (clase or ())
            for letra, campo in propias:
                v = a.get(campo)
                if v is None:
                    faltan.setdefault(str(a.get('id')), []).append(campo)
                # Sin redondear: G y B por km son del orden de 1e-6 y los decimales de cada concepto los pone
                # ``libros.aplicar_decimales`` (art. 29.2).
                h.poner(min(inicio + i, fin), letra, campo, v,
                        'parámetro de la alta de la alternativa seleccionada', bloque=tipo, fila_real=real + i,
                        motivo=f'la alta {a.get("id")} no trae {campo}')
        for eid, campos in faltan.items():
            h.huecos.append({'bloque': tipo, 'causa': f'{eid}: falta {", ".join(campos)} que pide el F-206'})
        h.cerrar_grupo(tipo)
    return h.resultado()


# ------------------------------------------------------------------------------------------------------- F-207
def _f207(registro: RegistroNormativo, e: Mapping[str, Any], fecha: str | None) -> dict[str, Any]:
    """``proyecto`` y ``seccion``: resultado de ``planeamiento.seccion_optima`` (filas por módulo, la óptima)."""
    h = _Hoja(registro, 'F-207', e['fuente'], fecha)
    _cabecera(h, 4, 'ÁREA DE DEMANDA:', 'B', 'area', e.get('area'))
    _cabecera(h, 5, 'PROYECTO', 'B', 'proyecto', e.get('proyecto'))
    for letra, t in (('A', 'Alternativa'), ('B', 'Módulo Estándar'), ('C', 'INVERSIÓN'), ('D', 'OYM'),
                     ('E', 'PÉRDIDAS'), ('F', 'US$')):
        h.rotulo(8, letra, t)
    h.rotulo(14, 'A', 'Sección Óptima :')
    sec = e.get('seccion') or {}
    filas = [f for f in sec.get('filas') or () if f.get('admisible')]
    real = h.grupo('alternativas', 9, 13, len(filas))
    for i, f in enumerate(filas):
        fp = min(9 + i, 13)
        for letra, campo, v, calc in (('A', 'alternativa', f'Alternativa {i + 1} ({f.get("seccion_mm2")} mm²)',
                                       'sección evaluada'),
                                      ('B', 'modulo', f.get('codigo'), 'Módulo Estándar de la línea'),
                                      ('C', 'inversion', _r(f['inversion']), 'inversión del año 1'),
                                      ('D', 'oym', _r(f['oym']), 'valor presente de 30 años (nota 2)'),
                                      ('E', 'perdidas', _r(f['perdidas']), 'valor presente de 30 años (nota 2)'),
                                      ('F', 'total', _r(f['total']), 'inversión + OyM + pérdidas')):
            h.poner(fp, letra, campo, v, calc, bloque='alternativas', fila_real=real + i)
    h.cerrar_grupo('alternativas')
    h.poner(14, 'B', 'seccion_optima', sec.get('optima'), 'el módulo de menor costo total (num. 12.1.8.b)',
            bloque='optima', motivo=sec.get('motivo') or 'sin evaluación de secciones')
    return h.resultado()


# --------------------------------------------------------------------------------------- F-209, F-210 y F-211
def _anio_rel(alta: Mapping[str, Any], anio_1: int) -> int:
    return int(alta['anio']) - anio_1 + 1


def _clase_f209(el: Mapping[str, Any]) -> str | None:
    if el.get('tipo') == 'celda':
        return f'celda:{el.get("funcion")}'
    if el.get('tipo') in ('trafo2', 'trafo3'):
        return 'trafo'
    return el.get('tipo')


def equipamiento_por_set(altas: Sequence[Mapping[str, Any]], anio_1: int) -> dict[str, Any]:
    """F-209: por SET, una fila por elemento que entra en los años 1 a 10 del programa (nota 1 del formato: «cada
    elemento se debe consignar en una fila»), en el orden de los equipos del formato, con su año de puesta en servicio
    y los datos de la alta. ``fuera``: las altas que no son de ningún equipo del formato o no dicen su SET (no se
    descartan en silencio)."""
    orden = {c: i for i, (_, c) in enumerate(EQUIPOS_F209)}
    rotulos = dict((c, r) for r, c in EQUIPOS_F209)
    sets: dict[str, list[dict[str, Any]]] = {}
    fuera: list[str] = []
    for a in altas:
        el = a.get('elemento') if isinstance(a.get('elemento'), Mapping) else a
        clase, s = _clase_f209(el), el.get('set')
        anio = _anio_rel(a, anio_1)
        if not 1 <= anio <= 10:
            continue  # fuera del horizonte de 10 años del formato
        if clase in ('linea', 'barra'):
            continue  # las líneas van en el F-210; una barra nueva es parte de su SET, no un equipo del formato
        if clase not in orden or not s:
            fuera.append(f'{el.get("id")}: {"sin SET" if not s else f"«{clase}» no es un equipo del F-209"}')
            continue
        desc = rotulos[clase]
        if clase == 'celda:linea' and el.get('destino'):
            desc = f'Celda de Línea a {el["destino"]}'
        sets.setdefault(str(s), []).append({
            'clase': clase, 'descripcion': desc, 'codigo': el.get('id'), 'kv': el.get('kv'),
            'tecnologia': el.get('tecnologia'), 'tipo': el.get('tipo_equipo'), 'barra': el.get('tipo_barra'),
            'modulo': a.get('codigo_modulo') or el.get('codigo_modulo'), 'anio': anio})
    for filas in sets.values():
        filas.sort(key=lambda x: (orden[x['clase']], x['anio'], str(x['codigo'])))
    return {'sets': sets, 'fuera': fuera}


def _f209(registro: RegistroNormativo, e: Mapping[str, Any], fecha: str | None) -> dict[str, Any]:
    """``altas`` (con ``anio`` calendario y ``elemento``), ``anio_1`` y ``sets``: SET → ``nivel`` (MAT/AT o AT/MT),
    ``region`` (Costa, Sierra o Selva), ``altitud`` (m) y ``zona`` (Urbana o Rural). Cada elemento en su fila con «0»
    los años anteriores a su puesta en servicio y «1» desde ese año (nota 1)."""
    h = _Hoja(registro, 'F-209', e['fuente'], fecha)
    _cabecera(h, 4, 'ÁREA DE DEMANDA:', 'B', 'area', e.get('area'))
    _cabecera(h, 5, 'SISTEMA ELÉCTRICO', 'B', 'sistema', e.get('sistema'))
    anios = _anios_columnas(h, 8, 'H', 1, 10)
    for i, (rot, _c) in enumerate(EQUIPOS_F209):
        h.rotulo(11 + i, 'B', rot if i else 'Celda de Línea a (Nombre subestacion destino)')
    equipo = equipamiento_por_set(e.get('altas') or (), int(e['anio_1']))
    for causa in equipo['fuera']:
        h.huecos.append({'bloque': 'equipos', 'causa': causa})
    datos_set = e.get('sets') or {}
    sin_nivel = [s for s in equipo['sets'] if (datos_set.get(s) or {}).get('nivel') not in ('MAT/AT', 'AT/MT')]
    if sin_nivel:
        raise PitError(f'F-209: SET sin nivel MAT/AT o AT/MT declarado: {sorted(sin_nivel)}')
    for grupo, rot, inicio, fin in (('MAT/AT', 'SET MAT/AT/MT', 10, 39), ('AT/MT', 'SET AT/MT', 42, 71)):
        h.rotulo(inicio - 1, 'A', rot)
        propios = sorted(s for s in equipo['sets'] if datos_set[s]['nivel'] == grupo)
        bloque = f'set_{grupo}'
        real = h.grupo(bloque, inicio, fin, sum(1 + len(equipo['sets'][s]) for s in propios))
        f = real
        for s in propios:
            fp = min(inicio + (f - real), fin)
            d = datos_set.get(s) or {}
            h.poner(fp, 'A', 'set', s, 'SET del programa', bloque=bloque, fila_real=f)
            for letra_r, letra_v, campo, rot_c in (('H', 'I', 'region', 'Región:'), ('K', 'L', 'altitud', 'Altitud:'),
                                                   ('N', 'O', 'zona', 'Zona:')):
                h.poner(fp, letra_r, f'rotulo_{campo}', rot_c, 'rótulo de la plantilla', bloque=bloque, fila_real=f)
                h.poner(fp, letra_v, campo, d.get(campo), 'dato de la SET del perfil', bloque=bloque, fila_real=f,
                        motivo=f'el perfil no declara la {campo} de la SET {s}')
            f += 1
            for x in equipo['sets'][s]:
                fp = min(inicio + (f - real), fin)
                h.poner(fp, 'B', 'equipo', x['descripcion'], 'equipo del formato', bloque=bloque, fila_real=f)
                for letra, campo in (('A', 'codigo'), ('C', 'kv'), ('D', 'tecnologia'), ('E', 'tipo'),
                                     ('F', 'barra'), ('G', 'modulo')):
                    h.poner(fp, letra, campo, x.get(campo), 'dato de la alta del programa', bloque=bloque,
                            fila_real=f, motivo=f'la alta {x["codigo"]} no trae {campo}')
                for a, letra in anios.items():
                    h.poner(fp, letra, 'en_servicio', 1 if a >= x['anio'] else 0,
                            'nota 1: «0» antes de la puesta en servicio y «1» desde ese año', bloque=bloque,
                            fila_real=f)
                f += 1
        h.cerrar_grupo(bloque)
    return h.resultado()


def _nivel_kv(kv: Any) -> str | None:
    if not isinstance(kv, (int, float)):
        return None
    return 'MAT' if kv >= 138 else 'AT' if kv >= 30 else None


def _f210(registro: RegistroNormativo, e: Mapping[str, Any], fecha: str | None) -> dict[str, Any]:
    """``altas`` (líneas con ``anio``, ``elemento`` y ``codigo_modulo``), ``anio_1``: cada línea en su grupo MAT o
    AT con el código modular en el año en que entra (nota 1)."""
    h = _Hoja(registro, 'F-210', e['fuente'], fecha)
    _cabecera(h, 4, 'ÁREA DE DEMANDA:', 'B', 'area', e.get('area'))
    _cabecera(h, 5, 'SISTEMA ELÉCTRICO A REMUNERAR:', 'B', 'sistema', e.get('sistema'))
    anios = _anios_columnas(h, 9, 'G', 1, 10)
    lineas = [a for a in e.get('altas') or () if (a.get('elemento') or {}).get('tipo') == 'linea']
    for grupo, rot, inicio, fin in (('MAT', 'LÍNEAS DE TRANSMISIÓN MAT', 11, 16), ('AT', 'LÍNEAS DE TRANSMISIÓN AT',
                                                                                    18, 23)):
        h.rotulo(inicio - 1, 'A', rot)
        propias = [a for a in lineas if _nivel_kv(a['elemento'].get('kv')) == grupo]
        real = h.grupo(grupo, inicio, fin, len(propias))
        for i, a in enumerate(propias):
            el, fp = a['elemento'], min(inicio + i, fin)
            valores = (('A', 'nombre', f'{el.get("desde")} - {el.get("hasta")}'), ('B', 'codigo', el.get('id')),
                       ('C', 'titular', el.get('titular')), ('D', 'tramo', el.get('tramo')), ('E', 'kv', el.get('kv')),
                       ('F', 'longitud_km', _r(el.get('longitud_km'))))
            for letra, campo, v in valores:
                h.poner(fp, letra, campo, v, 'dato de la alta del programa', bloque=grupo, fila_real=real + i,
                        motivo=f'la alta {el.get("id")} no trae {campo}')
            rel = _anio_rel(a, int(e['anio_1']))
            for anio, letra in anios.items():
                v = (a.get('codigo_modulo') or el.get('codigo_modulo')) if anio == rel else None
                h.poner(fp, letra, 'codigo_modulo', v, 'código modular en el año de entrada (nota 1)', bloque=grupo,
                        fila_real=real + i, motivo='la línea no entra ese año' if anio != rel else
                        'la alta no trae su código de módulo')
        h.cerrar_grupo(grupo)
    return h.resultado()


def resumen_por_area(red: Sequence[Mapping[str, Any]], altas: Sequence[Mapping[str, Any]], bajas: Mapping[str, int],
                     anio_1: int) -> dict[int, dict[str, dict[str, float]]]:
    """F-211: por año 0 a 10 y nivel (MAT, AT), el número y la longitud de las líneas (la doble terna duplica la
    longitud, nota 1) y el número de SET y su potencia (por la tensión de su lado primario), con la red existente, las
    altas del programa hasta ese año y sin las bajas (``bajas``: id → año relativo de su baja)."""
    salida: dict[int, dict[str, dict[str, float]]] = {}
    for anio in range(0, 11):
        vivos = [dict(x) for x in red if bajas.get(str(x.get('id')), 99) > anio]
        vivos += [dict(a['elemento']) for a in altas if _anio_rel(a, anio_1) <= anio]
        por = {n: {'lineas': 0, 'km': 0.0, 'set': 0, 'mva': 0.0} for n in ('MAT', 'AT')}
        primario: dict[str, float] = {}
        for el in vivos:
            if el.get('tipo') == 'linea' and _nivel_kv(el.get('kv')):
                n = _nivel_kv(el['kv'])
                por[n]['lineas'] += 1
                por[n]['km'] += float(el.get('longitud_km') or 0) * (2 if el.get('doble_terna') else 1)
            elif el.get('tipo') in ('trafo2', 'trafo3') and el.get('set'):
                kv = float(el.get('vn_hv_kv') or el.get('kv') or 0)
                primario[str(el['set'])] = max(primario.get(str(el['set']), 0.0), kv)
                n = _nivel_kv(kv)
                if n:
                    por[n]['mva'] += float(el.get('sn_mva') or el.get('sn_hv_mva') or 0)
        for s, kv in primario.items():
            n = _nivel_kv(kv)
            if n:
                por[n]['set'] += 1
        salida[anio] = por
    return salida


def _f211(registro: RegistroNormativo, e: Mapping[str, Any], fecha: str | None) -> dict[str, Any]:
    """``red`` (elementos existentes), ``altas``, ``bajas`` y ``anio_1``: el resumen del área por año y nivel."""
    h = _Hoja(registro, 'F-211', e['fuente'], fecha)
    _cabecera(h, 4, 'ÁREA DE DEMANDA:', 'B', 'area', e.get('area'))
    # Las tensiones de cada nivel son texto de la plantilla oficial (registro ``pit.formato.F-211``), no del código
    # (107:RF-11): aquí solo se comprueba qué nivel lleva cada columna.
    h.rotulo_nivel(6, 'B', 'MAT')
    h.rotulo_nivel(6, 'F', 'AT')
    res =resumen_por_area(e.get('red') or (), e.get('altas') or (), e.get('bajas') or {}, int(e['anio_1']))
    for anio in range(0, 11):
        fp = 9 + anio
        h.rotulo(fp, 'A', str(anio))
        for nivel, letras in (('MAT', 'BCDE'), ('AT', 'FGHI')):
            r = res[anio][nivel]
            for letra, campo, v in zip(letras, ('lineas', 'km', 'set', 'mva'),
                                       (r['lineas'], round(r['km'], 2), r['set'], round(r['mva']))):
                h.poner(fp, letra, f'{nivel.lower()}_{campo}', v, 'resumen de F-209 y F-210 del año', bloque='anios')
    return h.resultado()


_SER_PLANEAMIENTO = ('F-201', 'F-202', 'F-203', 'F-204', 'F-207')


def _con_red(el: Mapping[str, Any], barras: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """El elemento con lo que los formatos piden y el libro de la red da de otra forma: la tensión de una línea o de un
    compensador (la de su barra), la SET de un transformador (la de su barra de alta), la pérdida en el hierro en %
    de la potencia y el código (el ``id`` que propone el titular, nota 2 del F-206)."""
    d = dict(el)
    barra = barras.get(str(el.get('desde') or el.get('hv') or el.get('barra') or '')) or {}
    if d.get('kv') is None and barra.get('kv') is not None:
        d['kv'] = barra['kv']
    if not d.get('set') and barra.get('set'):
        d['set'] = barra['set']
    d.setdefault('codigo', el.get('id'))
    sn = el.get('sn_mva') or el.get('sn_hv_mva')
    if isinstance(el.get('pfe_kw'), (int, float)) and isinstance(sn, (int, float)) and sn:
        d.setdefault('pfe_percent', float(el['pfe_kw']) / (float(sn) * 1000) * 100)
    return d


def fuente_ser(red: Any, cambios: Sequence[Mapping[str, Any]], *, anio_1: int, area: str, fuente: Mapping[str, Any],
               sistema: str | None = None, declarados: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """La fuente ``ser`` de ``llenado`` desde el programa de la alternativa elegida: F-206 (las altas con sus
    parámetros), F-209 (el equipamiento de cada SET), F-210 (las líneas) y F-211 (el resumen con la red existente,
    las altas y las bajas) salen de los ``cambios`` y de la red del área (``RedArea``). F-201 a F-204 y F-207 son
    cálculos del planeamiento con datos que el libro de la red no trae (los Módulos Estándares de transformación, la
    demanda no coincidente por SET, los alimentadores y las secciones): entran si el área los declara
    (``declarados``: código → datos, de ``planeamiento``); si no, su formato sale con la causa.
    ``declarados['sets']`` da la región, la altitud y la zona de cada SET (F-209)."""
    declarados = dict(declarados or {})
    elementos = getattr(red, 'elementos', {}) or {}
    barras = {str(b['id']): b for b in elementos.get('barra') or ()}
    altas, bajas = [], {}
    for c in cambios:
        e = c.get('elemento')
        if c.get('accion') == 'alta' and isinstance(e, Mapping):
            altas.append({'anio': int(c['anio']), 'elemento': _con_red(e, barras),
                          'codigo_modulo': c.get('codigo_modulo') or e.get('codigo_modulo')})
        elif c.get('accion') == 'baja':
            bajas[str(e.get('id') if isinstance(e, Mapping) else e)] = int(c['anio']) - anio_1 + 1
    # La red agrupa sus elementos por tipo; cada uno lleva el suyo para el resumen del F-211.
    existentes = [_con_red({'tipo': t, **x}, barras) for t in ('linea', 'trafo2', 'trafo3')
                  for x in elementos.get(t) or ()]
    sets: dict[str, dict[str, Any]] = {}
    for b in barras.values():
        if b.get('set') and isinstance(b.get('kv'), (int, float)):
            s = sets.setdefault(str(b['set']), {'kv': 0.0})
            s['kv'] = max(s['kv'], float(b['kv']))
    for a in altas:
        s = a['elemento'].get('set')
        if s and str(s) not in sets and isinstance(a['elemento'].get('kv'), (int, float)):
            sets[str(s)] = {'kv': float(a['elemento']['kv'])}
    datos_sets = {s: {'nivel': 'MAT/AT' if v['kv'] >= 138 else 'AT/MT',
                      **((declarados.get('sets') or {}).get(s) or {})} for s, v in sets.items()}
    formatos: dict[str, Any] = {
        'F-206': {'altas': [a['elemento'] for a in altas]},
        'F-209': {'sistema': sistema, 'altas': altas, 'anio_1': anio_1, 'sets': datos_sets},
        'F-210': {'sistema': sistema, 'altas': altas, 'anio_1': anio_1},
        'F-211': {'red': existentes, 'altas': altas, 'bajas': bajas, 'anio_1': anio_1}}
    for codigo in _SER_PLANEAMIENTO:
        if declarados.get(codigo) is not None:
            formatos[codigo] = {'sistema': sistema, **declarados[codigo]}
    return {'fuente': dict(fuente), 'area': area, 'formatos': formatos}


#: Formato → constructor. Cada uno lee de la fuente ``ser`` lo suyo (ver la documentación de cada uno).
CONSTRUCTORES = {'F-201': _f201, 'F-202': _f202, 'F-203': _f203, 'F-204': _f204, 'F-206': _f206, 'F-207': _f207,
                 'F-209': _f209, 'F-210': _f210, 'F-211': _f211}


def mapeador(codigo: str):
    """El mapeador de ``llenado`` del formato: toma su parte de la fuente ``ser`` (``fuente['formatos'][codigo]``)
    con la ``fuente`` y el ``area`` comunes."""
    def llenar(registro: RegistroNormativo, entrada: Mapping[str, Any], fecha: str | None) -> dict[str, Any]:
        propio = (entrada.get('formatos') or {}).get(codigo)
        if propio is None:
            # El estudio puede traer unos formatos del SER y no otros (sin altas de líneas no hay F-210 que llenar):
            # el que falta sale sin celdas, con su causa, sin parar el expediente.
            return {'codigo': codigo, 'celdas': [], 'filas_a_insertar': {}, 'insertar_en': [],
                    'grupos_a_insertar': {}, 'regla': None, 'avisos': [],
                    'huecos': [{'bloque': 'formato', 'causa': f'la fuente «{FUENTE}» no trae los datos de {codigo}'}]}
        return CONSTRUCTORES[codigo](registro, {'fuente': entrada['fuente'], 'area': entrada.get('area'), **propio},
                                     fecha)
    return llenar
