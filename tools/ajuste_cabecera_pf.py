#!/usr/bin/env python
"""Ajusta las demandas de un alimentador a su máxima de cabecera en DIgSILENT (spec 006).

Recibe el plan de ``services.ajuste_plan``: el proyecto, el alimentador, el objetivo (la
máxima medida), los clientes importantes cruzados de ese alimentador y el kVA de cada
SED en la entrada original. El reparto y el cuadre son de ``convertersmartgrid.dominio.ajuste_cabecera``;
aquí está lo que toca DIgSILENT:

- Las cargas de SED del alimentador y el kVA de cada una: el de los transformadores
  conectados a su barra y, si no hay, el de la entrada original (RF-10, RF-24).
- Lo que entra por la cabecera: el flujo de la rama del cubículo del ``ElmFeeder``.
- Los remedios del flujo de carga (RF-16): ajustes del ``ComLdf`` que se guardan antes y
  se restituyen al final, porque son del caso de estudio del operador y no de la
  variación; el informe dice cuáles hicieron falta para converger (RF-17).
- El diagnóstico cuando no converge (RF-15).

Spec 015: se calibra en «Sin proyecto», la copia del «Caso base» verificado, y solo se
cambian las cargas: demanda, estado de servicio y marca fija o escalable (RF-16, RF-20).
La demanda se escribe y se mide con el escenario de «Sin proyecto» activo, que es donde
queda; no se crea ni se apaga ninguna variación (RF-26), y el «Caso base» conserva su
demanda (RF-19). La marca fija o escalable es dato de la red en DIgSILENT y la ven todos
los casos (RF-37). Si existe «Con proyecto», su escenario recibe la misma demanda
(014:RF-4). No se comprueba nada de la red: eso es de la verificación del «Caso base»
(RF-17).

    python tools/ajuste_cabecera_pf.py --plan plan.json --output-json informe.json \\
        [--simular] [--cancel-file cancelar.flag]

Códigos de salida: 0 cuadrado (o simulado), 2 sin cuadrar o con fallos, 3 sin API.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import traceback
from contextlib import contextmanager
from dataclasses import replace
import os
import time
from pathlib import Path
from typing import Any

from cargas_pf import (
    _en_sed,
    u_minima_de_fases,
    adaptar_banco,
    cifras_de_banco,
    es_trifasica,
    fases_de_barra,
    Alimentadores,
    _num,
    activar_proyecto,
    cabecera_de,
    clave_pf,
    detalle_cabecera,
    error_de_unidades,
    error_inesperado,
    error_relectura,
    escribir_carga,
    leer_cabecera,
    leer_red,
    medir_cabecera,
    nombre_libre,
    nombre_pf,
    potencia,
    unidades_del_proyecto,
)
from casos_pf import NOMBRES, casos_del_proyecto, es_de_carga_nueva, preparar_sin, sin_a_con_proyecto
from casos_pf import anio_del_plan, caso_cargas_nuevas, nombre_caso
from casos_pf import caso as caso_del_sistema
import transferencia_operador_pf as transferencia_pf
from _plural import cuenta, plural

from convertersmartgrid.adaptadores.carpeta_pf import proyecto_ausente
from convertersmartgrid.dominio.comprobacion_flujo import huella_de_caso
from convertersmartgrid.dominio import reglas_conversor
from convertersmartgrid.aplicacion.demanda_medida import BANDA_TENSION_FUENTE_PU, origen_de_la_tension
from convertersmartgrid.dominio.native_action import native_action_block_report
from convertersmartgrid.dominio.ajuste_cabecera import ESCALADA_CASI_CERO_KW, SOLO_RED, escaladas_casi_cero

#: Tensión (p.u.) por debajo de la cual una barra cuenta como caída en el diagnóstico.
TENSION_CAIDA = 0.5
#: Elementos sobrecargados que se listan en el diagnóstico, de más a menos cargado.
MAX_SOBRECARGAS = 20
#: Lo que una carga consume en el flujo frente a lo escrito (015:RF-49): con cargas PQ
#: DIgSILENT da lo escrito a 1e-12; CA191 (2026-10-15) consumía el 73 % por u².
CONSUMO_REL = 1e-3
CONSUMO_ABS = 0.01
#: Margen del factor de potencia de las escaladas frente al pedido (015:RF-67).
FP_MARGEN = 1e-3
#: Ajustes del ``ComLdf`` que cambian lo que consume una carga (015:RF-51).
AJUSTES_QUE_CAMBIAN_EL_CONSUMO = {
    'iopt_lev': 'adaptación automática del modelo',
    'iopt_pq': 'dependencia de la tensión de las cargas',
}


# =========================================================================== lectura
def kva_en_pf(carga) -> float | None:
    """kVA de los transformadores conectados a la barra de la carga, sumados.

    En los DGS del conversor la carga de la SED cuelga de la barra de baja de su
    transformador; con varios transformadores en paralelo en la misma barra, la SED
    tiene la suma. Un ``ElmTr2`` con ``ntnum`` unidades en paralelo cuenta ``ntnum``
    veces su tipo: en PA297 (2026-10-16) SE30940 quedó con 8 × 630 kVA de la NTP
    370.400 y, sin ``ntnum``, se veía con 630 kVA al 606 %.
    """
    try:
        barra = carga.bus1.cterm
        conectados = list(barra.GetConnectedElements())
    except Exception:  # noqa: BLE001 - carga sin conectar
        return None
    total = 0.0
    for e in conectados:
        if e.GetClassName() != 'ElmTr2':
            continue
        strn = _num(getattr(e, 'typ_id', None), 'strn') if getattr(e, 'typ_id', None) else None
        if strn:
            total += strn * 1000.0 * max(1, int(_num(e, 'ntnum') or 1))
    return total or None


def _alimentadores_nativos(obj) -> set[str]:
    from cargas_pf import alimentadores_nativos

    return alimentadores_nativos(obj)


def _clave_objeto_nativo(obj):
    """Identidad estable aun si la API entrega otro wrapper del mismo objeto."""
    try:
        return 'pf', str(obj.GetFullName())
    except Exception:  # noqa: BLE001 - el doble y versiones antiguas admiten id
        return 'py', id(obj)


def cargas_sed(alims: Alimentadores, feeder: str, *, audit: dict | None = None) -> tuple[dict, list[dict]]:
    """Carga de cada SED, uniendo topología y la etiqueta nativa del alimentador.

    En CA191, ``ElmFeeder.GetObjs('ElmLod')`` devolvía 95 cargas aunque el proyecto tenía
    168 ``ElmLod`` con ``p:alimentador=CA191``. La topología sigue admitiendo proyectos
    antiguos sin esa columna, pero una etiqueta no vacía y contradictoria excluye el objeto.
    """
    from convertersmartgrid.aplicacion.demanda_medida import clave_codigo

    clave_feeder = clave_codigo(feeder)
    candidatos: dict[tuple[str, object], object] = {}
    topologia = list(alims.objetos(feeder, 'ElmLod'))
    topologia_aceptada = []
    contradictorias = []
    # 022:RF-127: la etiqueta vencida no manda; la carga es del alimentador que la alimenta.
    try:
        vencidas = alims.etiquetas_vencidas()
    except Exception:  # noqa: BLE001 - sin poder comprobarlo, la regla de siempre
        vencidas = {}
    def _clave_pf(obj):
        try:
            return str(obj.GetFullName())
        except Exception:  # noqa: BLE001 - justificado: sin nombre completo no hay etiqueta vencida que buscar
            return None    # justificado: y la carga sigue la regla de siempre (sus etiquetas, 022:RF-127)
    for obj in topologia:
        etiquetas = {clave_codigo(x) for x in _alimentadores_nativos(obj)}
        duenio = vencidas.get(_clave_pf(obj))
        if duenio is not None and duenio != feeder:                          # 022:RF-127
            contradictorias.append(obj)
        elif not etiquetas or clave_feeder in etiquetas or duenio == feeder:
            topologia_aceptada.append(obj)
            candidatos[_clave_objeto_nativo(obj)] = obj
        else:
            contradictorias.append(obj)
    try:
        globales = alims.app.GetCalcRelevantObjects('*.ElmLod')
    except Exception:  # noqa: BLE001 - la selección topológica sigue disponible
        globales = []
    etiquetadas = []
    for obj in globales:
        duenio = vencidas.get(_clave_pf(obj))
        if duenio is not None and duenio != feeder:                          # 022:RF-127
            continue
        if clave_feeder in {clave_codigo(x) for x in _alimentadores_nativos(obj)}:
            etiquetadas.append(obj)
            candidatos.setdefault(_clave_objeto_nativo(obj), obj)

    por_nombre: dict[str, list] = {}
    for obj in candidatos.values():
        if not int(getattr(obj, 'outserv', 0) or 0):
            por_nombre.setdefault(obj.loc_name, []).append(obj)
    unicas = {n: objs[0] for n, objs in por_nombre.items() if len(objs) == 1}
    ambiguas = [{'sed': n, 'motivo': f'{len(objs)} cargas con ese nombre en {feeder}'}
                for n, objs in por_nombre.items() if len(objs) > 1]
    wrappers = topologia_aceptada + etiquetadas
    population = {
        'algoritmo': 'UNION_TOPOLOGIA_Y_P_ALIMENTADOR',
        'topologia_wrappers': len(topologia),
        'topologia_aceptada': len(topologia_aceptada),
        'etiqueta_wrappers': len(etiquetadas),
        'contradictorias_excluidas': len(contradictorias),
        'etiquetas_vencidas': sum(1 for d in vencidas.values() if d == feeder),
        'duplicados_colapsados': len(wrappers) - len({_clave_objeto_nativo(o) for o in wrappers}),
        'union_objetos': len(candidatos),
        'cargas_activas_unicas': len(unicas),
        'nombres_ambiguos': len(ambiguas),
    }
    cargas_sed.last_audit = population
    if audit is not None:
        audit.update(population)
    return unicas, ambiguas


def kva_por_sed(cargas: dict, kva_entrada: dict) -> tuple[dict, dict]:
    """kVA de cada SED y de dónde salió: ``pf`` o ``entrada`` (RF-10)."""
    from convertersmartgrid.aplicacion.demanda_medida import clave_codigo

    entrada = {clave_codigo(k): v for k, v in (kva_entrada or {}).items()}
    kva, origen = {}, {}
    for sed, obj in cargas.items():
        v = kva_en_pf(obj)
        if v:
            kva[sed], origen[sed] = v, 'pf'
            continue
        v = entrada.get(clave_codigo(sed))
        kva[sed], origen[sed] = (v, 'entrada') if v else (None, '')
    return kva, origen


#: 015:RF-77: la utilización media de las SED de un alimentador por encima de la cual falta carga en su red convertida.
UTILIZACION_MEDIA_MAX = 0.6


def kva_para_reparto(kva: dict, kva_origen: dict, kva_entrada: dict) -> dict:
    """095:RF-4: el kVA con que se reparten las escaladas: el instalado de la fuente (TXT, MDB o VNR-GIS) si se conoce, y
    si no el de DIgSILENT; una SED sin servicio sigue fuera (015:RF-76). Solo para repartir: la sobrecarga de un
    transformador se mide con el de DIgSILENT (020).

    LL203 (27-11): 5 614 kVA en la fuente y 138 455 en DIgSILENT, tras una calibración con una máxima diez veces mayor
    que agrandó sus transformadores (101); las escaladas se repartían por ellos (SE80153 con 6 300 kVA).
    """
    from convertersmartgrid.aplicacion.demanda_medida import clave_codigo

    entrada = {clave_codigo(k): v for k, v in (kva_entrada or {}).items()}
    out = {}
    for sed, k in kva.items():
        fuente = entrada.get(clave_codigo(sed))
        out[sed] = k if kva_origen.get(sed) == 'sin servicio' or not fuente else fuente
    return out


def escaladas_sin_servicio(app, cargas: dict, fijas) -> list[str]:
    """015:RF-76 — las escaladas cuya barra DIgSILENT da sin tensión por la red (``IsEnergized`` a 0).

    Una maniobra abierta las deja sin camino a la fuente: no consumen nada en el flujo, y repartirles
    por su kVA las da por servidas. El 26-11, SM116_SM117 desde VNR-GIS: SE42162 (160 kVA) cuelga del
    tramo 313492 con su seccionador 883730 abierto; desde TXT y MDB trae 0 kW, pero VNR-GIS le pone
    136 kW nominales y la validación física invalidaba la calibración. Se devuelven en orden, para el
    informe; si DIgSILENT no sabe la tensión de ninguna barra, ninguna.
    """
    ldf = app.GetFromStudyCase('ComLdf')
    if ldf is not None:
        ldf.Execute()          # la topología del último cálculo; converja o no, IsEnergized ya la tiene
    sin, sabe = set(), False
    for b in app.GetCalcRelevantObjects('*.ElmTerm') or []:
        try:
            estado = int(b.IsEnergized())
        except (AttributeError, TypeError, ValueError):     # sin el dato, esa barra no cuenta
            estado = -1
        sabe = sabe or estado in (0, 1)
        if estado == 0:
            sin.add(b.GetFullName())
    if not sabe or not sin:
        return []
    out = []
    for sed in sorted(cargas):
        if sed in fijas:
            continue
        try:
            barra = cargas[sed].bus1.cterm
        except AttributeError:                               # una carga sin conectar no tiene barra
            barra = None
        if barra is not None and barra.GetFullName() in sin:
            out.append(sed)
    return out


# =========================================================================== remedios del flujo
class Remedios:
    """Ajustes del ``ComLdf`` de la escalera (RF-16): se guardan para restituirlos."""

    def __init__(self, app):
        self.ldf = app.GetFromStudyCase('ComLdf')
        self.originales: dict = {}

    def aplicar(self, nombre: str, ajustes: dict) -> list[str]:
        cambios = []
        for attr, valor in ajustes.items():
            if not self._tiene(attr):
                cambios.append(f'{attr}: no existe en esta versión de DIgSILENT')
                continue
            antes = getattr(self.ldf, attr)
            self.originales.setdefault(attr, antes)
            nuevo = antes * valor[1] if isinstance(valor, tuple) else valor
            setattr(self.ldf, attr, nuevo)
            cambios.append(f'{attr}: {antes} → {nuevo}')
            # Sin flecha ni comillas angulares: a mano, la consola de Windows es cp1252.
            print(f'  remedio "{nombre}": {attr} {antes} -> {nuevo}')
        return cambios

    def _tiene(self, attr) -> bool:
        try:
            return bool(self.ldf.HasAttribute(attr))
        except Exception:  # noqa: BLE001 - versiones sin HasAttribute
            return hasattr(self.ldf, attr)

    def aplicados(self) -> dict:
        """Los valores que dejaron los remedios, por atributo."""
        return {attr: getattr(self.ldf, attr) for attr in self.originales}

    @staticmethod
    def aplicar_en(ldf, valores: dict) -> None:
        """Los mismos ajustes en el ComLdf de otro caso (015:RF-46)."""
        for attr, valor in valores.items():
            setattr(ldf, attr, valor)

    def restituir(self) -> dict:
        for attr, valor in self.originales.items():
            setattr(self.ldf, attr, valor)
        return dict(self.originales)


# =========================================================================== diagnóstico
def diagnostico(alims: Alimentadores, feeder: str, cargas: dict, kva: dict,
                fallido=None) -> dict:
    """Por qué no converge (RF-15), con los resultados del último flujo que convergió.

    Sin ninguno convergido solo se puede mirar lo escrito: transformadores con más carga
    que su potencia, como ``SE50111`` en 260924.mdb (1.197 kW sobre 50 kVA), que dejaba su
    barra de baja en 0,6 p.u. y estancaba el Newton de toda la red.
    """
    barras = alims.objetos(feeder, 'ElmTerm')
    sin_tension, tensiones = [], []
    for b in barras:
        u = u_minima_de_fases(b) if b.HasResults() else None                  # 082:RF-29: la peor fase
        if u is None or u < TENSION_CAIDA:
            sin_tension.append(b.loc_name)
        else:
            tensiones.append((u, b.loc_name))
    sobrecargas = []
    for clase in ('ElmTr2', 'ElmLne'):
        for e in alims.objetos(feeder, clase):
            carga = _num(e, 'c:loading')
            if carga is not None and carga > 100.0:
                sobrecargas.append({'elemento': e.loc_name, 'clase': clase, 'carga_pct': carga})
    sobrecargas.sort(key=lambda x: -x['carga_pct'])
    out = {'barras_sin_tension': sin_tension[:MAX_SOBRECARGAS],
           'n_barras_sin_tension': len(sin_tension),
           'sobrecargados': sobrecargas[:MAX_SOBRECARGAS]}
    if tensiones:
        u, nombre = min(tensiones)
        out['tension_minima'] = {'barra': nombre, 'u_pu': u}
    if fallido is not None:
        # El reparto que no convergió: qué SED pedían más que su transformador.
        excedidas = []
        for sed, d in fallido.demandas.items():
            k = kva.get(sed)
            s = math.hypot(d.kw, d.kvar)
            if k and s > k:
                excedidas.append({'sed': sed, 'kva': k, 'carga_kva': s})
        excedidas.sort(key=lambda x: -x['carga_kva'] / x['kva'])
        out['sed_por_encima_de_su_transformador'] = excedidas[:MAX_SOBRECARGAS]
    return out


# =========================================================================== escenario
# =========================================================================== spec 014
def _ruta_de_lo_escrito(proyecto: str) -> Path:
    """Dónde queda lo que la aplicación escribió en cada carga de un proyecto (083:RF-27)."""
    from convertersmartgrid.adaptadores.pf_arnes import ruta_turno

    nombre = ''.join(c if c.isalnum() or c in '-_' else '_' for c in proyecto)
    return ruta_turno().parent / 'escrito' / f'{nombre}.json'


def guardar_lo_escrito(proyecto: str, cargas_por_alimentador: dict) -> None:
    """Lo que tiene escrito cada carga al terminar una calibración, aunque falle o se cancele (083:RF-27)."""
    ruta = _ruta_de_lo_escrito(proyecto)
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
        for cargas in cargas_por_alimentador.values():
            for sed, obj in cargas.items():
                try:
                    datos[sed] = list(potencia(obj))
                except Exception:  # noqa: BLE001 - una carga que no se lee no tumba el registro
                    continue
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(datos), encoding='utf-8')
    except Exception as exc:  # noqa: BLE001 - es un registro de ayuda; la calibración sigue
        print(f'  lo escrito por la aplicación no se guardó ({type(exc).__name__}: {exc}).', flush=True)


def lo_escrito(proyecto: str) -> dict:
    """Lo que la aplicación dejó escrito la última vez en cada carga del proyecto, o vacío (083:RF-27)."""
    try:
        ruta = _ruta_de_lo_escrito(proyecto)
        return json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    except Exception:  # noqa: BLE001 - sin registro se compara como siempre
        return {}


#: 083:RF-35: el estado del diario mientras una orden escribe cargas.
DIARIO_ESCRIBIENDO = 'escribiendo cargas'


def _ruta_del_diario(proyecto: str) -> Path:
    """El diario de la orden que escribe cargas en un proyecto, junto a lo escrito (083:RF-35)."""
    ruta = _ruta_de_lo_escrito(proyecto)
    return ruta.with_name(f'{ruta.stem}.diario.json')


def leer_diario(proyecto: str) -> dict:
    """El diario abierto del proyecto, o vacío si no hay ninguna orden a medias (083:RF-35)."""
    try:
        ruta = _ruta_del_diario(proyecto)
        datos = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    except Exception:  # noqa: BLE001 - un diario ilegible no tumba la orden; se dice al abrir el siguiente
        return {}
    return datos if isinstance(datos, dict) else {}


def abrir_diario(proyecto: str, cargas_por_alimentador: dict, *, orden: str = 'calibración') -> str | None:
    """083:RF-35: antes de escribir ninguna carga, el diario «escribiendo cargas» con su token y lo que tenía cada una.

    Solo van las cargas que la orden va a escribir (las cambiadas a mano quedan fuera, 014:RF-11). Si ya hay un diario de
    una orden cortada, se suma a él y cada carga conserva lo que tenía antes de la primera: es lo que dejó la última
    calibración que terminó. Una carga cortada a medias (086 T33: 47 cargas de un alimentador tras matar el servidor)
    salía después como cambio a mano. Devuelve el token, o ``None`` si no se pudo escribir (se dice y la orden sigue).
    """
    import uuid

    from convertersmartgrid.dominio.util import write_json_atomic

    token = uuid.uuid4().hex[:10]
    try:
        datos = leer_diario(proyecto)
        datos['estado'] = DIARIO_ESCRIBIENDO
        datos['proyecto'] = proyecto
        datos.setdefault('ordenes', []).append({'token': token, 'orden': orden, 'pid': os.getpid(),
                                                'inicio': time.strftime('%Y-%m-%d %H:%M:%S')})
        por_alimentador = datos.setdefault('cargas', {})
        for feeder, cargas in cargas_por_alimentador.items():
            fila = por_alimentador.setdefault(str(feeder), {})
            for sed, obj in cargas.items():
                if sed in fila:
                    continue
                try:
                    fila[sed] = {'antes': list(potencia(obj)), 'token': token}
                except Exception:  # noqa: BLE001  # justificado: una carga que no se lee no tumba el diario
                    continue
        write_json_atomic(_ruta_del_diario(proyecto), datos)
    except Exception as exc:  # noqa: BLE001 - es un registro de ayuda, como lo escrito (083:RF-27)
        print(f'  el diario de la orden no se abrió ({type(exc).__name__}: {exc}); si se corta, '
              'sus cargas saldrán como cambiadas a mano.', flush=True)
        return None
    return token


def cerrar_diario(proyecto: str, alimentadores) -> None:
    """083:RF-35: la orden terminó de escribir (bien, con fallo o cancelada): sus alimentadores salen del diario.

    Lo que quede de otro alimentador de una orden cortada sigue abierto hasta que otra orden lo escriba.
    """
    from convertersmartgrid.dominio.util import write_json_atomic

    ruta = _ruta_del_diario(proyecto)
    try:
        datos = leer_diario(proyecto)
        cargas = {f: c for f, c in (datos.get('cargas') or {}).items()
                  if f not in {str(a) for a in alimentadores} and c}
        if not cargas:
            ruta.unlink(missing_ok=True)
            return
        vivos = {d.get('token') for c in cargas.values() for d in c.values()}
        datos['cargas'] = cargas
        datos['ordenes'] = [o for o in datos.get('ordenes') or [] if o.get('token') in vivos]
        write_json_atomic(ruta, datos)
    except Exception as exc:  # noqa: BLE001 - es un registro de ayuda; la orden ya terminó
        print(f'  el diario de la orden no se cerró ({type(exc).__name__}: {exc}).', flush=True)


def cargas_a_medias(proyecto: str, feeder: str) -> dict:
    """083:RF-35: las cargas de ``feeder`` que dejó escritas una orden interrumpida, con lo que tenían antes."""
    return dict((leer_diario(proyecto).get('cargas') or {}).get(str(feeder)) or {})


def orden_cortada(proyecto: str, cortadas: dict) -> str:
    """El nombre de la orden interrumpida que dejó ``cortadas``, para el aviso: su token y su hora."""
    tokens = {d.get('token') for d in cortadas.values()}
    ordenes = [o for o in leer_diario(proyecto).get('ordenes') or [] if o.get('token') in tokens]
    if not ordenes:
        return 'una orden interrumpida'
    o = ordenes[0]
    return f"la {o.get('orden') or 'orden'} {o.get('token')} del {o.get('inicio')}, interrumpida"


def cargas_dejadas_a_medias(proyecto: str, feeder: str, cargas: dict) -> tuple[list[dict], dict]:
    """083:RF-35: las cargas de una orden cortada que ya no tienen lo que tenían antes de ella, y todas las del diario.

    Las primeras son las que dejó a medias; ninguna del diario cuenta como cambio a mano: la orden cortada ya había
    apartado las del operador antes de escribir.
    """
    cortadas = cargas_a_medias(proyecto, feeder)
    filas = []
    for sed, d in sorted(cortadas.items()):
        obj = cargas.get(sed)
        antes = d.get('antes') or []
        if obj is None or len(antes) != 2:
            continue
        ahora = potencia(obj)
        if not all(_cerca(a, b, rel=1e-3, abs_=0.01) for a, b in zip(ahora, antes)):
            filas.append({'sed': sed, 'antes': {'kw': antes[0], 'kvar': antes[1]},
                          'ahora': {'kw': ahora[0], 'kvar': ahora[1]}})
    return filas, cortadas


#: 083:RF-26: el valor de partida del ``itrlx`` del ComLdf (el de DIgSILENT); la escalera lo multiplica por 3.
ITRLX_DE_PARTIDA = 25


def _remedios_heredados(ldf) -> dict:
    """Los remedios de la escalera que dejaron pasadas anteriores (``ESCALERA`` de ``dominio.ajuste_cabecera``): el paso
    automático y las iteraciones multiplicadas por 3. Nasca (2026-12-02): tras tres pasadas fallidas el ComLdf tenía
    ``itrlx=675`` (25·3³) e ``iStepAdapt=1``, y la recalibración partía de ahí. Un ``itrlx`` que el operador puso y no es
    25·3ⁿ no se toca."""
    out: dict = {}
    try:
        paso = int(getattr(ldf, 'iStepAdapt', 0) or 0)
        if paso:
            out['iStepAdapt'] = (paso, 0)
        itrlx = int(getattr(ldf, 'itrlx', ITRLX_DE_PARTIDA) or ITRLX_DE_PARTIDA)
    except (TypeError, ValueError, AttributeError):
        return out
    v = itrlx
    while v > ITRLX_DE_PARTIDA and v % 3 == 0:
        v //= 3
    if v == ITRLX_DE_PARTIDA and itrlx != v:
        out['itrlx'] = (itrlx, v)
    return out


def ajustes_heredados_a_cero(app) -> dict:
    """Los ajustes del flujo que cambian el consumo, a 0 al empezar, y los demás remedios de la escalera que vengan de
    antes, a su valor de partida (083:RF-26); devuelve los que estaban activos con su valor de antes."""
    activos = {k: v for k, v in ajustes_del_flujo(app).items() if v}
    try:
        ldf = app.GetFromStudyCase('ComLdf')
    except Exception:  # noqa: BLE001 - sin caso activo no hay ajuste que tocar
        return activos
    for attr in activos:
        setattr(ldf, attr, 0)
    otros = _remedios_heredados(ldf)
    for attr, (_antes, partida) in otros.items():
        setattr(ldf, attr, partida)
    activos.update({k: antes for k, (antes, _p) in otros.items()})
    if activos:
        print('  ajustes del flujo heredados de antes, a su valor de partida: '
              + ', '.join(f'{k}={v}' for k, v in activos.items()) + '.', flush=True)
    return activos


def heredados_en_los_casos(app, sin, con) -> dict:
    """083:RF-26 en «Sin» y «Con proyecto», que tienen cada uno su ComLdf; sin caso del sistema no se toca el del operador."""
    if sin is None:
        return {}
    activo = app.GetActiveStudyCase()
    heredados: dict = {}
    for caso in (sin, con):
        if caso is not None:
            caso.Activate()
            heredados.update(ajustes_heredados_a_cero(app))
    if activo is not None:
        activo.Activate()
    return heredados


#: 014:RF-35: por debajo de esto (kW) la carga está a cero, y una carga a cero no es una demanda que el operador escribió.
KW_A_CERO = 0.01


def cambios_manuales(cargas: dict, ultima: dict | None, escrito: dict | None = None,
                     a_medias=None, a_cero: list | None = None) -> tuple[list[dict], str | None]:
    """Cargas cuya demanda difiere de la que dejó la última calibración (014:RF-10 a RF-13).

    La demanda de ahora se lee con el escenario de «Sin proyecto» activo, que es la que
    manda. La de la calibración la guarda la web de su informe (015, T8): desde la spec
    015 la calibración no deja variación en la que leerla. Sin calibración anterior no hay
    con qué comparar (RF-13). ``a_medias``: las cargas que dejó escritas una orden interrumpida (083:RF-35), que no
    son del operador. ``a_cero``: si se da, recibe las cargas en servicio que están a cero y la calibración había dejado
    con demanda (014:RF-35); no son cambios a mano y se recalibran.
    """
    ultima = ultima or {}
    grabadas = ultima.get('sed') or {}
    if not grabadas:
        return [], None
    nombre = ultima.get('nombre') or 'la última calibración'
    # Con la P y la Q escritas guardadas, se compara con ellas: el operador cambia lo escrito,
    # y el factor de escala de las escaladas lo mueve el propio conversor (SM298, 2026-10-28:
    # scale0 de 0,10214 a 0,10305 entre dos calibraciones y 257 cargas «a mano», que tapaban
    # a los clientes importantes). Un registro antiguo, sin ellas, sigue con lo que consume.
    escritas = ultima.get('escrita') or {}
    out = []
    escrito = escrito or {}
    for sed, obj in cargas.items():
        if sed not in grabadas or sed in (a_medias or ()):
            continue
        # 083:RF-27: si sigue con lo que la aplicación escribió la última vez, no la tocó el operador.
        if sed in escrito and all(_cerca(a, b, rel=1e-3, abs_=0.01) for a, b in zip(potencia(obj), escrito[sed])):
            continue
        ahora, antes = potencia_efectiva(obj), tuple(grabadas[sed])
        if sed in escritas and None not in escritas[sed]:
            if all(_cerca(a, b, rel=1e-3, abs_=0.01) for a, b in zip(potencia(obj), escritas[sed])):
                continue
        elif all(_cerca(a, b, rel=1e-3, abs_=0.01) for a, b in zip(ahora, antes)):
            continue
        fila = {'sed': sed, 'calibracion': nombre,
                'manual': {'kw': ahora[0], 'kvar': ahora[1]},
                'ajuste': {'kw': antes[0], 'kvar': antes[1]}}
        # 014:RF-35: PO101 (recalibración del 2026-12-11 19:26): 51 cargas estaban a 1e-7 kW y se conservaron «a mano»;
        # sumaban 1 321 kW y la escala de las demás subió a 6,17 (SE31074, de 160 kVA, con 967 kW). Una SED en servicio
        # nunca queda a cero: no es una demanda del operador y se recalibra.
        if abs(ahora[0]) < KW_A_CERO and abs(antes[0]) >= KW_A_CERO and not int(getattr(obj, 'outserv', 0) or 0):
            if a_cero is not None:
                a_cero.append(fila)
            continue
        out.append(fila)
    return out, nombre


#: 014:RF-36: cuántas cargas sin medición movidas con un mismo factor son un reparto y no cambios del operador.
REPARTO_MINIMO, REPARTO_REL = 3, 0.01


def manuales_de_la_recalibracion(manuales: list[dict], con_medicion,
                                  todas=None) -> tuple[list[dict], list[dict], list[dict]]:
    """014:RF-36: al recalibrar, qué diferencias son del operador: ``(suyas, con medición nueva, de un reparto)``.

    Ica (2026-12-18): el 17-12 el conversor escribió 883 SED medidas y repartió el resto sin registrarlo como calibración;
    la recalibración tomó 1 100 cargas por «cambiadas a mano», las dejó fijas y IC103 dio 5 881 kW contra 4 761. La SED con
    medición nueva (cliente fijo o SED medida) va con ella; las demás, movidas todas con el mismo factor, son de un reparto.
    ``todas``: las SED del alimentador; si ninguna sin medición queda libre, no habría con qué cuadrar la cabecera y se
    recalibran (IN216, dos SED: 68 kW fijos contra 64 medidos).
    """
    from convertersmartgrid.dominio.numeros_medidos import clave_codigo

    con_medicion = {clave_codigo(str(s)) for s in con_medicion}
    medidas = [m for m in manuales if clave_codigo(str(m['sed'])) in con_medicion]
    resto = [m for m in manuales if clave_codigo(str(m['sed'])) not in con_medicion]
    factor = {str(m['sed']): m['manual']['kw'] / m['ajuste']['kw'] for m in resto if abs(m['ajuste']['kw']) >= KW_A_CERO}
    reparto: list[dict] = []
    if len(factor) >= REPARTO_MINIMO:
        centro = sorted(factor.values())[len(factor) // 2]
        iguales = {s for s, f in factor.items() if _cerca(f, centro, rel=REPARTO_REL, abs_=0.0)}
        if len(iguales) >= REPARTO_MINIMO and 2 * len(iguales) > len(resto):
            reparto = [m for m in resto if str(m['sed']) in iguales]
    if todas is not None and resto and not reparto:
        libres = {clave_codigo(str(s)) for s in todas} - con_medicion - {clave_codigo(str(m['sed'])) for m in resto}
        if not libres:
            reparto = list(resto)
    ids = {id(m) for m in reparto}
    return [m for m in resto if id(m) not in ids], medidas, reparto


def asegurar_marcas(app, cargas: dict, base, escenario) -> dict:
    """015:RF-37 (26-11): la marca fija o escalable, comprobada donde se valida y reescrita si algo la tapa.

    Se escribe en la red con las variaciones del conversor apagadas; al volver a encenderlas el escenario de operación
    activo puede reponer un valor viejo. En SM218 (proyecto del 29-10) las hermanas de SE40812 y SE40852 quedaban
    con i_scale=1 en «Sin proyecto» y 0 en el «Caso base», sin variación que las grabara, y la calibración salía
    FALLO_VALIDACION_NATIVA. Con el escenario activo, cada marca distinta de la esperada se reescribe (va al escenario) y
    el escenario se guarda; la que aun así no queda se devuelve para nombrarla.
    """
    if escenario is not None and app.GetActiveScenario() is not escenario:
        escenario.Activate()
    base = set(base)

    def esperado(sed: str) -> int:
        return 1 if sed in base else 0

    malas = sorted(s for s, o in cargas.items() if int(getattr(o, 'i_scale', 0) or 0) != esperado(s))
    for sed in malas:
        cargas[sed].i_scale = esperado(sed)
    if malas and escenario is not None:
        escenario.Save()
    return {'reescritas': malas,
            'sin_corregir': [s for s in malas if int(getattr(cargas[s], 'i_scale', 0) or 0) != esperado(s)]}


def _decir_marcas(informe: dict, r: dict, feeder: str = '') -> None:
    """015:RF-37: lo que reescribió :func:`asegurar_marcas`, en el informe y en un aviso."""
    if not r['reescritas']:
        return
    informe.setdefault('marcas_reescritas', []).extend(r['reescritas'])
    texto = (f"{feeder + ': ' if feeder else ''}{cuenta(len(r['reescritas']), 'carga', 'cargas')} con la marca fija o "
             f"escalable tapada por el escenario «Sin proyecto» (un valor de una calibración anterior): reescrita en él y "
             f"guardado: {', '.join(r['reescritas'][:20])}.")
    if r['sin_corregir']:
        texto += f" No quedó en {', '.join(r['sin_corregir'][:20])}: revise su marca en DIgSILENT."
    informe['avisos'].append(texto)


def aviso_sin_central(central: dict) -> str:
    """El caso con proyecto sin el generador de la central: qué hacer, según de quién sea.

    La central que puso el operador no tiene variación propia (``variacion`` vacía): NA205, 10-12, decía
    «active su variación None».
    """
    if central.get('variacion'):
        return f"«Con proyecto» no tiene la central: active su variación {central['variacion']}."
    return (f"«Con proyecto» no tiene el generador {central.get('generador')} que puso el operador: la central "
            'queda como esté en ese caso; póngalo en servicio allí para que lleve la P y Q medidas.')


def generador_de_la_central(app, nombre: str | None):
    """021:RF-92: el generador de la central en el caso activo, en servicio, aunque estuviera fuera de servicio.

    Usuario (2026-12-12): «toda central debe estar en servicio en todos los casos, sin excepción». NA205 (Nasca): el
    generador CT_NASCA_205 que puso el operador estaba fuera de servicio en «Con proyecto»; ``GetCalcRelevantObjects``
    no lo devolvía y la calibración solo avisaba «póngalo en servicio allí», así que los estudios de «Con proyecto»
    corrían sin la central. Se busca en los datos de red del proyecto (no solo entre los relevantes para el cálculo) y se
    pone en servicio; lo escrito va al escenario activo, como su P y su Q.
    """
    if not nombre:
        return None
    from convertersmartgrid.aplicacion.escaneo import CLASES_GENERADOR

    # La del operador puede ser una máquina síncrona (``ElmSym``), no solo un ``ElmGenstat``.
    gen = next((o for c in CLASES_GENERADOR for o in (app.GetCalcRelevantObjects(f'*.{c}') or [])
                if o.loc_name == nombre), None)
    if gen is None:
        proyecto = app.GetActiveProject()
        gen = next((o for c in CLASES_GENERADOR
                    for o in ((proyecto.GetContents(f'*.{c}', 1) if proyecto is not None else None) or [])
                    if o.loc_name == nombre), None)
    if gen is not None and int(getattr(gen, 'outserv', 0) or 0):
        gen.outserv = 0
    return gen


@contextmanager
def _centrales_apagadas(app):
    """Las variaciones de central apagadas mientras se escribe dato de red (015:RF-37).

    Su etapa sigue grabando aunque se desactive y se vuelva a activar (sonda del
    2026-10-17): una marca fija o escalable escrita con ella activa queda dentro de la
    variación y la pisa cada vez que se activa. En el sistema Nasca (2026-10-18), la
    restauración de una pasada no válida dejó 167 cargas en «Central_NA295» y las fijas de
    NA293 salían escalables en la validación.
    """
    # Spec 032: las de los conductores con su ficha y de los transformadores de SED también
    # son del conversor y graban; la marca escrita con ellas activas caería en su etapa.
    activas = [v for v in (app.GetActiveNetworkVariations() or [])
               if v.loc_name.startswith(PREFIJOS_QUE_GRABAN)]
    for v in activas:
        v.Deactivate()
    try:
        yield
    finally:
        for v in activas:
            v.Activate()


def nombres_de_variaciones_activas(app) -> set[str]:
    """Nombres de las variaciones activas en el caso de estudio activo."""
    return {v.loc_name for v in (app.GetActiveNetworkVariations() or [])}


def _cargas_nuevas_con_la_demanda_de_sin(app, anio, escenario_sin, preps: dict, informes: dict) -> None:
    """042:RF-200: el escenario de «Cargas nuevas», copia otra vez del de «Sin proyecto» ya guardado con la recalibración.

    Las cargas del bloque están en sus variaciones, que el caso conserva activas: no se apartan ni se tocan. Sin el caso,
    o si DIgSILENT no deja copiar el escenario, se dice en el informe de cada alimentador; nunca se salta en silencio.
    """
    from casos_pf import _escenario_renovado, nombre_cargas_nuevas

    nuevas = caso_cargas_nuevas(app, anio)
    activo = app.GetActiveStudyCase()
    if nuevas is None:
        for f in preps:
            informes[f]['avisos'].append(f'El proyecto no tiene «{nombre_cargas_nuevas(anio)}»: la demanda recalibrada '
                                         'llega a él al insertar las cargas del bloque.')
        return
    try:
        nuevas.Activate()
        actual = app.GetActiveScenario()
        nombre = actual.loc_name if actual is not None else nombre_cargas_nuevas(anio)
        copiado = _escenario_renovado(app, nuevas, nombre, escenario_sin)
        cargas = sorted(v.loc_name for v in (app.GetActiveNetworkVariations() or []) if es_de_carga_nueva(v))
        for f, p in preps.items():
            informes[f]['escenarios'].append({'escenario': copiado, 'caso': nuevas.loc_name,
                                              'copia_de': escenario_sin.loc_name,
                                              'cargas': len(p['cargas']) - len(p['con_manual']), 'fallos': []})
            informes[f]['avisos'].append(f'«{nuevas.loc_name}»: escenario copiado otra vez de «{escenario_sin.loc_name}» '
                                         f'con la demanda recalibrada; sus {len(cargas)} cargas del bloque siguen activas.')
    except Exception as exc:  # noqa: BLE001 - se dice en cada alimentador, la calibración de «Sin proyecto» vale
        for f in preps:
            informes[f]['fallos'].append({'sed': None, 'error': f'«{nuevas.loc_name}» no recibió la demanda recalibrada: '
                                                                  f'{type(exc).__name__}: {exc}'})
    finally:
        if activo is not None and app.GetActiveStudyCase() is not activo:
            activo.Activate()


def variaciones_que_no_tiene_sin(app, de_sin: set[str]) -> list:
    """025:RF-88: apaga en el caso activo las variaciones que «Sin proyecto» no tiene, y las devuelve para reactivarlas.

    La demanda calibrada se escribe en «Con proyecto» y «Cargas nuevas» con la misma red que se calibró: las cargas
    nuevas y las obras de sus variaciones no entran en el cuadre ni se tocan (usuario, 2026-12-04). Vale para cualquier
    sistema, alimentador y empresa: se compara con las variaciones activas de «Sin proyecto», no con un nombre fijo.
    """
    apartadas = [v for v in (app.GetActiveNetworkVariations() or []) if v.loc_name not in de_sin]
    for v in apartadas:
        v.Deactivate()
    return apartadas


def _apartar_cargas_nuevas(app, estado: dict) -> list[str]:
    """Saca de la red del caso activo las variaciones de carga nueva (014:RF-6, RF-7).

    Las cargas nuevas de la 007 solo existen por su variación: desactivarla en el caso en
    que se mide las deja fuera del cuadre sin escribir nada en el escenario ni en una
    etapa, y ``_devolver_cargas_nuevas`` las vuelve a dejar como estaban (RF-8).
    """
    activas = [v for v in (app.GetActiveNetworkVariations() or []) if es_de_carga_nueva(v)]
    for v in activas:
        v.Deactivate()
    if activas:
        estado['apartadas'].append((app.GetActiveStudyCase(), activas))
    return sorted(v.loc_name for v in activas)


def _devolver_cargas_nuevas(app, estado: dict) -> None:
    """RF-8: también si el ajuste falla o se cancela."""
    if not estado['apartadas']:
        return
    previo = app.GetActiveStudyCase()
    for caso, variaciones in estado['apartadas']:
        if caso is not None and app.GetActiveStudyCase() is not caso:
            caso.Activate()
        for v in variaciones:
            v.Activate()
    if previo is not None and app.GetActiveStudyCase() is not previo:
        previo.Activate()


# =========================================================================== orquestación
def bancos_instalados(alims: Alimentadores, feeder: str) -> list[dict]:
    """Bancos de condensadores del alimentador en el proyecto, tal como están (015:RF-60).

    Los del propio proyecto y nada más: en CA191 el operador los instaló a mano en barras
    nuevas («Terminal», partiendo un tramo) y el usuario pidió, el 2026-10-15, no tomar nada
    de otro proyecto ni de otro alimentador. Se toman los del ``ElmFeeder``, los etiquetados
    con el alimentador y, si el proyecto solo tiene este alimentador, todos los del cálculo,
    porque en CA191 el ``ElmFeeder`` no alcanzaba las barras de los bancos.
    """
    filas = []
    for o in _objetos_banco(alims, feeder):
        try:
            barra = o.bus1.cterm
        except Exception:  # noqa: BLE001 - banco sin conectar
            barra = None
        escalon = _num(o, 'qcapn')
        pasos = _num(o, 'ncapa') or 1.0
        q_flujo = _num(o, 'm:Qsum:bus1')
        filas.append({
            'banco': o.loc_name,
            'barra': getattr(barra, 'loc_name', None),
            'kv': getattr(barra, 'uknom', None),
            'q_nominal_kvar': None if escalon is None else escalon * pasos * 1000.0,
            'q_flujo_kvar': None if q_flujo is None else -q_flujo * 1000.0,
            'u_pu': u_minima_de_fases(barra) if barra is not None else None,       # 082:RF-29
            'en_servicio': not int(getattr(o, 'outserv', 0) or 0),
            'escalones': f"{int(pasos)} de {int(_num(o, 'ncapx') or pasos)}",
        })
    return sorted(filas, key=lambda x: (str(x['barra']), x['banco']))


def bancos_en_servicio(alims: Alimentadores, feeder: str) -> list[str]:
    """Los bancos del alimentador que entregan reactiva: con ellos se cuadra la Q (035:RF-5).

    SM298 (2026-10-29) tiene siete de 450 kvar en servicio; con la Q solo informada, la de
    cabecera quedaba donde la dejaran las escaladas a FP 0,98.
    """
    return sorted(o.loc_name for o in _objetos_banco(alims, feeder)
                  if not int(getattr(o, 'outserv', 0) or 0) and (_num(o, 'ncapa') or 0) > 0
                  and (_num(o, 'qcapn') or 0) > 0)


def informe_de_la_q(rep, med, objetivo, q_estado: str | None, bancos: list[dict],
                    extremo: dict | None = None) -> tuple[dict, str | None]:
    """Lo que dice el informe del cuadre de la Q, y su aviso (035:RF-9, RF-11, RF-28 a RF-30).

    Con la medida incoherente, la Q de cabecera es la que dio DIgSILENT con las escaladas a su
    FP de perfil por encima, o en su FP mínimo por debajo (035:RF-33), y el informe dice el flujo del extremo que lo demostró.
    """
    from convertersmartgrid.dominio.ajuste_cabecera import Q_INCOHERENTE_ALTA, Q_INCOHERENTES

    kvar = med.kvar if med is not None else None
    diferencia = kvar - objetivo.kvar if q_estado in Q_INCOHERENTES and kvar is not None else None
    datos = {
        'estado': q_estado, 'coherente': q_estado not in Q_INCOHERENTES,
        'factor_p': rep.a, 'factor_q': rep.b,
        'fp_escaladas': rep.fp_escaladas(), 'cabecera_kvar': kvar,
        'objetivo_kvar': objetivo.kvar, 'diferencia_kvar': diferencia, 'extremo': extremo,
        'bancos_kvar': sum(b.get('q_flujo_kvar') or 0.0 for b in bancos if b.get('en_servicio')),
    }
    aviso = None
    if q_estado in Q_INCOHERENTES and kvar is not None and extremo:
        cual = ('por encima aun con las escaladas a FP 1: le haría falta reactiva negativa'
                if q_estado == Q_INCOHERENTE_ALTA else
                f"por debajo aun con las escaladas a FP {extremo['fp_escaladas']:.3f}, su mínimo")
        aviso = (f"Medida de cabecera no coherente: {objetivo.kvar:,.1f} kvar medidos y la red da "
                 f"{extremo['cabecera_kvar']:,.1f} kvar {cual}. No se cuadra la Q: queda la de "
                 + ('DIgSILENT con las escaladas a su FP de perfil, ' if q_estado == Q_INCOHERENTE_ALTA else
                    f"DIgSILENT con las escaladas en su FP mínimo {rep.fp_escaladas():.3f}, ")    # 035:RF-33
                 + f'{kvar:,.1f} kvar '
                 f'({diferencia:+,.1f} kvar); ajuste aceptado por kW.')
    elif q_estado == 'SIN_BASE':
        aviso = ('Las escaladas no tienen Q (FP 1 en el perfil): la Q de cabecera no se puede '
                 'cuadrar; ajuste aceptado por kW.')
    return datos, aviso


#: Flujos de cada muestra del reparto probabilístico: parte del factor ya cuadrado (041).
MAX_FLUJOS_MUESTRA = 6


def lectura_probabilistica(alims: Alimentadores, feeder: str, cargas: dict, rep,
                           banda: list | tuple | None) -> dict:
    """Lo que se lee de un flujo de una muestra (041:RF-6): la cargabilidad del transformador
    de cada escalada (el más cargado de su barra) y si alguna barra queda fuera de la banda."""
    carga = {}
    for sed in rep.base:
        obj = cargas.get(sed)
        valores = [c for e in (_elm_tr2(obj) if obj is not None else [])
                   if (c := _num(e, 'c:loading')) is not None]
        carga[sed] = max(valores) if valores else None
    fuera = None
    if banda:
        us = [u for b in alims.objetos(feeder, 'ElmTerm')
              if b.HasResults() and (u := u_minima_de_fases(b)) is not None and u > TENSION_CAIDA]  # 082:RF-29
        fuera = any(u < banda[0] or u > banda[1] for u in us) if us else None
    return {'carga': carga, 'fuera_de_banda': fuera}


def preparar_probabilistico(plan: dict, rep):
    """Los parámetros del reparto probabilístico, o por qué no se hace (041:RF-3).

    De las fijas del mismo alimentador si hay bastantes; si no, los del perfil que manda la
    web; sin ninguno, nada, y se dice.
    """
    from convertersmartgrid.dominio.ajuste_cabecera import (MINIMO_FIJAS_PROBABILISTICO, N_PROBABILISTICO,
                                          Probabilistico, probabilistico_de_fijas)

    cfg = plan.get('probabilistico') or {}
    if not cfg or not rep.base:
        return None, None
    n, semilla = int(cfg.get('n') or N_PROBABILISTICO), int(cfg.get('semilla') or 0)
    prob = probabilistico_de_fijas(rep, n=n, semilla=semilla)
    perfil = cfg.get('perfil') or {}
    if prob is None and perfil:
        # 095:RF-3: del perfil solo la dispersión; la utilización esperada es la misma para toda escalada.
        pend = float(perfil.get('pendiente') or 0.0)
        prob = Probabilistico(dispersion=float(perfil['dispersion']), pendiente=0.0, n=n, semilla=semilla,
                              fuente='perfil de empresa' + (f' (pendiente {pend:g} ignorada)' if pend else ''))
    if prob is None:
        # 041:RF-12: con pocas fijas, la dispersión de las fijas medidas de toda la empresa (LL202, 14-12: 3 fijas).
        from convertersmartgrid.dominio.ajuste_cabecera import probabilistico_de_empresa
        prob = probabilistico_de_empresa([tuple(par) for par in cfg.get('empresa') or []], n=n, semilla=semilla)
    if prob is None:
        return None, (f'Reparto probabilístico no hecho: menos de {MINIMO_FIJAS_PROBABILISTICO} '
                      'fijas con kVA para estimar la dispersión, ni en el alimentador ni en la empresa, y sin '
                      '«calibracion.reparto_probabilistico» en el perfil.')
    return prob, None


def probabilistico_de_un_alimentador(res, objetivo, flujo, leer, prob, *, tolerancia: float,
                                     max_flujos: int, remedio, cancelado, con_q: bool,
                                     fp_minimo, oraculo=None, feeder: str = '', banda=None,
                                     tope: float | None = None) -> tuple:
    """N repartos cuadrados y el P50 cuadrado entero, que queda escrito (041:RF-1 a RF-8).

    Cada muestra cuadra la P desde el factor ya cuadrado, con la Q de las escaladas del cuadre
    determinista; el P50 se cuadra como cualquier calibración (P y, si la medida es coherente,
    Q). Si el P50 no cuadra, la red vuelve al determinista y se dice.
    """
    from convertersmartgrid.dominio.ajuste_cabecera import Medida, cuadrar, montecarlo

    def cuadrar_muestra(m):
        if oraculo is not None:                                       # 083:RF-20
            def del_oraculo(rep):
                c = oraculo({feeder: rep})
                return Medida(c.converge, kw=c.kw.get(feeder), kvar=c.kvar.get(feeder), motivo=c.motivo)

            r = cuadrar(m, objetivo, del_oraculo, tolerancia=tolerancia, max_flujos=MAX_FLUJOS_MUESTRA, cancelado=cancelado)
            return (r.reparto, oraculo.lectura(feeder, r.reparto, banda)) if r.cuadrado else (None, {})
        r = cuadrar(m, objetivo, flujo, tolerancia=tolerancia, max_flujos=MAX_FLUJOS_MUESTRA,
                    remedio=remedio, cancelado=cancelado)
        return (r.reparto, leer(r.reparto)) if r.cuadrado else (None, {})

    resumen, p50 = montecarlo(res.reparto, prob, cuadrar_muestra, cancelado=cancelado,
                              progreso=lambda n, m, t: print(f'  {t}', flush=True)
                              if n % 20 == 0 or n == m else None,
                              tope_s=None if oraculo is not None else tope)                       # 083:RF-25
    final = cuadrar(p50.con_q() if con_q else p50, objetivo, flujo, tolerancia=tolerancia,
                    max_flujos=max_flujos, remedio=remedio, cancelado=cancelado, con_q=con_q,
                    fp_minimo_escaladas=fp_minimo)
    if final.cuadrado:
        resumen['escrito'] = 'P50'
        return final, resumen
    resumen['escrito'] = 'DETERMINISTA'
    resumen['aviso'] = (f'El reparto P50 no cuadró ({final.motivo}): queda el determinista.')
    res.medida = flujo(res.reparto)
    return res, resumen


def revision_de_bancos(feeder: str, med, objetivo, con_q: bool,
                       q_estado: str | None) -> dict | None:
    """La recomendación de revisar los bancos del alimentador, para el evaluador (035:RF-20).

    El usuario, el 2026-10-29: si no existen bancos «se debe recomendar revisar el proyecto del
    alimentador para su implementación o revisión de los bancos existentes, donde el evaluador
    debe validar». También cuando, al recalibrar, la medida de cabecera no es coherente con la
    red (035:RF-28, RF-31).
    """
    from convertersmartgrid.dominio.ajuste_cabecera import Q_INCOHERENTES, TOLERANCIA_Q, cuadrado_kvar

    kvar = med.kvar if med is not None and med.converge else None
    if kvar is None or (con_q and q_estado not in Q_INCOHERENTES):
        return None
    if not con_q and cuadrado_kvar(kvar, objetivo):
        return None
    diferencia = kvar - objetivo.kvar
    que = ('implementar bancos de condensadores' if not con_q
           else 'revisar los bancos existentes o implementar los que falten')
    return {
        'motivo': 'SIN_BANCOS' if not con_q else 'MEDIDA_INCOHERENTE',
        'cabecera_kvar': kvar, 'objetivo_kvar': objetivo.kvar, 'diferencia_kvar': diferencia,
        'tolerancia': TOLERANCIA_Q,
        'aviso': (f'{feeder}: la Q de cabecera da {kvar:,.1f} kvar frente a {objetivo.kvar:,.1f} '
                  f'medidos ({diferencia:+,.1f} kvar, fuera de ±{TOLERANCIA_Q:.0%}). Revise en el '
                  f'proyecto del alimentador {que}; el evaluador debe validarlo.'),
    }


def bancos_a_su_maxima_capacidad(alims: Alimentadores, feeder: str) -> list[dict]:
    """Cada banco existente con todos sus escalones y en servicio (015:RF-66).

    El usuario, 2026-10-15: «los bancos existentes deben trabajar a su máxima capacidad».
    Se escribe con el escenario de «Sin proyecto» activo; devuelve lo que cambió.
    """
    cambios = []
    for o in _objetos_banco(alims, feeder):
        antes = {'escalones': _num(o, 'ncapa'), 'en_servicio': not int(getattr(o, 'outserv', 0) or 0)}
        maximo = _num(o, 'ncapx')
        if maximo and (antes['escalones'] or 0) < maximo:
            o.ncapa = int(maximo)
        if not antes['en_servicio']:
            o.outserv = 0
        despues = {'escalones': _num(o, 'ncapa'),
                   'en_servicio': not int(getattr(o, 'outserv', 0) or 0)}
        if despues != antes:
            escalon = _num(o, 'qcapn')
            barra, sed = _barra_y_sed(o)
            cambios.append({'banco': o.loc_name, 'barra': barra, 'sed': sed,
                            'kvar_escalon': None if escalon is None else escalon * 1000.0,
                            'antes': antes, 'despues': despues})
    return cambios


def _barra_y_sed(o) -> tuple[str | None, str | None]:
    """La barra de un banco y la SED en la que está, si está dentro de una (021:RF-11)."""
    try:
        barra = o.bus1.cterm
    except Exception:  # noqa: BLE001 - banco sin conectar
        return None, None
    padre = barra.GetParent() if hasattr(barra, 'GetParent') else None
    sed = (padre.loc_name if padre is not None and getattr(padre, 'GetClassName', lambda: '')()
           == 'ElmSubstat' else None)
    return getattr(barra, 'loc_name', None), sed


def _clave_de_cabecera(elm) -> str | None:
    """La clave de la barra de cabecera de un alimentador, o ``None`` si no se lee (021:RF-81)."""
    barra = cabecera_de(elm) if elm is not None else None
    try:
        return clave_pf(barra) if barra is not None else None
    except Exception:  # noqa: BLE001 - una barra sin nombre completo no tiene fuente que casar
        return None


def tension_del_plan(plan: dict) -> dict | None:
    """La consigna de la fuente del plan (021:RF-79): la de la web, o la de un plan anterior que
    solo traía ``tension_fuente_pu`` (la del operador)."""
    if plan.get('tension_fuente'):
        return dict(plan['tension_fuente'])
    pu = plan.get('tension_fuente_pu')
    return {'origen': 'operador', 'pu': float(pu)} if pu else None


def consigna_en_pu(tension: dict | None, uknom: float | None) -> tuple[float | None, str | None]:
    """La consigna en pu de una red externa y, si no se pone, por qué (021:RF-75, RF-82).

    La medida va en kV y se pasa a pu con la nominal de la barra de esa red externa en DIgSILENT;
    sin ella, con la de la conversión que trae el plan. La del operador va tal cual.
    """
    if not tension:
        return None, None
    pu = tension.get('pu')
    if tension.get('origen') == 'medida' and tension.get('kv') and uknom:
        pu = float(tension['kv']) / float(uknom)
    if pu is None:
        return None, ('tensión medida en kV sin la nominal de la barra de su fuente: no se pasa a pu y la fuente '
                      'queda como está')
    bajo, alto = BANDA_TENSION_FUENTE_PU
    if tension.get('origen') == 'medida' and not bajo <= pu <= alto:
        return None, (f'la tensión medida da {pu:.4f} pu con {uknom or tension.get("nominal_kv")} kV nominales, fuera '
                      f'de {bajo:.2f} a {alto:.2f}: no se aplica sola; escríbala en la web si la confirma')
    return round(float(pu), 4), None


def consigna_por_fuente(tensiones: dict[str, dict], cabeceras: dict[str, str | None]):
    """La consigna de cada red externa según los alimentadores que salen de su barra (021:RF-81).

    ``tensiones``: la consigna de cada alimentador calibrado (``tension_del_plan``); ``cabeceras``:
    la clave de la barra de cabecera de cada uno (la del cubículo de su ``ElmFeeder``, que el DGS pone
    en la barra de su fuente). Una fuente de varios alimentadores con medidas distintas toma su
    promedio, y se dice. Una que no es de ninguno toma la consigna solo si todos tienen la misma
    (lo de antes con un valor del operador, RF-61); si no, queda como está. Devuelve una función
    ``ElmXnet → (pu | None, origen | None)`` con sus ``avisos``.
    """
    avisos: dict[str, None] = {}
    distintas = {json.dumps(t, sort_keys=True, default=str) for t in tensiones.values()}

    def consigna(x) -> tuple[float | None, str | None]:
        try:
            barra = x.bus1.cterm
        except Exception:  # noqa: BLE001 - red externa sin conectar
            barra = None
        clave = clave_pf(barra) if barra is not None else None
        suyas = [f for f in tensiones if clave is not None and cabeceras.get(f) == clave]
        if not suyas:
            # Una medida es de la barra de su SET: Pisco, 2026-12-07, al recalibrar solo PA111 su medida de
            # la SET 32 (10,313 kV) fue a todas las fuentes de 10 kV, también a la de la SET 35 de PO101.
            if len(distintas) != 1 or any(t.get('origen') == 'medida' for t in tensiones.values()):
                avisos[f'{x.loc_name}: no es la fuente de ningún alimentador con consigna; queda como está '
                       '(021:RF-81).'] = None
                return None, None
            suyas = list(tensiones)[:1]
        valores = []
        for f in suyas:
            pu, aviso = consigna_en_pu(tensiones[f], _num(barra, 'uknom') if barra is not None else None)
            if aviso:
                avisos[f'{f}: {aviso}'] = None
            if pu is not None:
                valores.append((f, pu))
        if not valores:
            return None, None
        pu = round(sum(v for _f, v in valores) / len(valores), 4)
        if len({v for _f, v in valores}) > 1:
            avisos[f'{x.loc_name}: es la fuente de {", ".join(f for f, _v in valores)}, con '
                   + ', '.join(f'{v:.4f}' for _f, v in valores) + f' pu; se pone su promedio, {pu:.4f} pu '
                   '(021:RF-81).'] = None
        origen = '; '.join(f'{f}: {origen_de_la_tension(tensiones[f])}' for f, _v in valores)
        return pu, origen

    consigna.avisos = avisos
    return consigna


def fijar_consigna_de_la_fuente(app, pu, casos: list) -> list[dict]:
    """La tensión en la fuente, en cada red externa (021:RF-61, RF-79 a RF-83).

    NA293 y NA295, de 22,9 kV (2026-10-17), no convergían con su carga fija: 0,906 pu en
    SE50290 con la fuente a 1,0 pu; el usuario: «puede enviar desde la fuente con 1,05 pu».
    ``pu``: la misma para todas, o una función ``ElmXnet → (pu, origen)`` (``consigna_por_fuente``)
    con la de cada fuente: la medida de PA297 en Pisco, 23,536 kV a las 2026-03-03 10:00, son
    1,0278 pu a 22,9 kV (2026-11-12).
    Es dato de operación: va al escenario de cada caso (``casos``, el primero el que se
    calibra) y se guarda. Deja activo el primero y devuelve lo que cambió en él.
    """
    cambios = []
    for n, caso in enumerate(c for c in casos if c is not None):
        caso.Activate()
        for x in app.GetCalcRelevantObjects('*.ElmXnet') or []:
            valor, origen = pu(x) if callable(pu) else (pu, None)
            if valor is None:
                continue
            antes = _num(x, 'usetp')
            if antes is not None and math.isclose(antes, valor, abs_tol=1e-6):
                continue
            x.usetp = valor
            if n == 0:
                barra, _sed = _barra_y_sed(x)
                cambios.append({'fuente': x.loc_name, 'barra': barra, 'antes': antes, 'despues': valor,
                                **({'origen': origen} if origen else {})})
        escenario = app.GetActiveScenario()
        if escenario is not None:
            escenario.Save()
    primero = next((c for c in casos if c is not None), None)
    if primero is not None:
        primero.Activate()
    return cambios


def cambios_en_la_red(informe: dict) -> list[dict]:
    """Cada elemento de la red que cambió la calibración, con lo original y lo nuevo (020:RF-60, RF-61).

    El usuario, el 2026-10-17, tras los 6 transformadores de NA293: «todos los cambios que
    se hacen se deben reportar como original existente con su potencia instalada y el
    valor de potencia cambiada con sus respectivos códigos SED». Un transformador, como
    unidades × kVA y su total; un banco, como escalones conectados × kvar por escalón.
    """
    filas = []
    for c in (informe.get('transformadores_implementados') or {}).get('cambios') or []:
        lados = {}
        for lado, x in (('original', c['antes']), ('nuevo', c['despues'])):
            unidades, kva = x.get('unidades'), x.get('kva')
            total = unidades * kva if unidades is not None and kva is not None else None
            lados[lado] = {'descripcion': f"{unidades} × {kva:g} kVA ({x.get('tipo') or '—'})"
                           if total is not None else (x.get('tipo') or '—'),
                           'potencia': total, 'unidad': 'kVA'}
        filas.append({'sed': c['sed'], 'elemento': c['transformador'], 'clase': 'transformador',
                      **lados, 'motivo': 'transformador nuevo con su ficha'})
    for x in informe.get('consigna_fuente') or []:                     # 021:RF-62
        filas.append({'sed': x.get('barra') or '', 'elemento': x['fuente'], 'clase': 'fuente',
                      'original': {'descripcion': 'consigna de tensión'
                                   + ('' if x['antes'] is None else f" {x['antes']:.3f} pu"),
                                   'potencia': x['antes'], 'unidad': 'pu'},
                      'nuevo': {'descripcion': f"consigna de tensión {x['despues']:.3f} pu",
                                'potencia': x['despues'], 'unidad': 'pu'},
                      # 021:RF-83: de dónde sale: la medida, con su fecha y su medidor, o el operador.
                      'motivo': ('tensión en la fuente ' + x['origen'] if x.get('origen')
                                 else 'tensión en la fuente indicada por el operador')})
    for b in informe.get('bancos_nuevos') or []:                         # 021:RF-69
        filas.append({'sed': b.get('barra') or '', 'elemento': b['banco'], 'clase': 'banco',
                      'original': {'descripcion': 'no existe', 'potencia': 0.0, 'unidad': 'kvar'},
                      'nuevo': {'descripcion': f"banco nuevo de {b['kvar']:g} kvar en {b['kv']:g} kV",
                                'potencia': b['kvar'], 'unidad': 'kvar'},
                      'motivo': 'banco que faltaba para el kVAR medido'})
    for b in informe.get('bancos_puestos_a_maxima') or []:
        q = b.get('kvar_escalon')
        lados = {}
        for lado, x in (('original', b['antes']), ('nuevo', b['despues'])):
            pasos = x.get('escalones')
            servicio = '' if x.get('en_servicio') else ', fuera de servicio'
            lados[lado] = {
                'descripcion': (f'{pasos:g} {plural(pasos, "escalón", "escalones")} × {q:g} kvar{servicio}' if pasos is not None
                                and q is not None else f'{pasos} {plural(pasos, "escalón", "escalones")}{servicio}'),
                'potencia': (pasos * q if pasos is not None and q is not None
                             and x.get('en_servicio') else 0.0 if not x.get('en_servicio') else None),
                'unidad': 'kvar'}
        filas.append({'sed': b.get('sed') or b.get('barra') or '', 'elemento': b['banco'],
                      'clase': 'banco', **lados,
                      'motivo': 'banco existente a su máxima capacidad'})
    return filas


def _objetos_banco(alims: Alimentadores, feeder: str) -> list:
    """Los ``ElmShnt`` del alimentador en el proyecto (los de :func:`bancos_instalados`)."""
    from convertersmartgrid.aplicacion.demanda_medida import clave_codigo

    clave = clave_codigo(feeder)
    candidatos = {_clave_objeto_nativo(o): o for o in alims.objetos(feeder, 'ElmShnt')}
    try:
        relevantes = list(alims.app.GetCalcRelevantObjects('*.ElmShnt') or [])
    except Exception:  # noqa: BLE001 - sin cálculo, los del ElmFeeder
        relevantes = []
    solo_este = set(alims.elm) <= {feeder}
    for o in relevantes:
        if solo_este or clave in {clave_codigo(x) for x in _alimentadores_nativos(o)}:
            candidatos.setdefault(_clave_objeto_nativo(o), o)
    return list(candidatos.values())


def fijas_sobre_su_transformador(fijas: dict, kva: dict) -> list[dict]:
    """Fijas cuya demanda supera la potencia instalada de su SED (015:RF-59).

    En CA191 (2026-10-15) un cliente pedía 248 kW en SE20859, de 50 kVA (496 %), y otro
    201 kW en SE21082, de 100 kVA: o el cruce los lleva a otra SED o el
    transformador está mal. No se puede saber cuál; se nombra y se sigue calibrando.

    118:RF-77: con los kVA de su propia SED, que es la que lleva entera la demanda del cliente.
    """
    out = []
    for sed, f in sorted(fijas.items()):
        k = kva.get(sed)
        s = math.hypot(f.kw, f.kvar)
        if k and s > k:
            out.append({'sed': sed, 'clientes': list(f.clientes), 'p_kw': f.kw,
                        'kva_carga': s, 'kva': k, 'carga_pct': 100.0 * s / k})
    return sorted(out, key=lambda x: -x['carga_pct'])


def kva_de_la_fuente(nombres, kva_entrada: dict) -> dict:
    """015:RF-75: los kVA de cada SED en la fuente (DGS o TXT), sin las variaciones de DIgSILENT; ``None`` sin dato."""
    from convertersmartgrid.aplicacion.demanda_medida import clave_codigo

    entrada = {clave_codigo(k): v for k, v in (kva_entrada or {}).items()}
    return {s: entrada.get(clave_codigo(s)) for s in nombres}


def plausibilidad_del_plan(plan: dict, objetivo, cargas: dict, kva: dict, fijas: dict, fp_cargas) -> dict:
    """015:RF-73, 006:RF-47: la plausibilidad de las fijas de un alimentador con lo que trae el plan.

    La evidencia de la curva de cada cliente frente a su cabecera la pone la web en ``evidencia_fijas``; los kVA del
    grupo salen de la fuente (``kva_entrada``, 015:RF-75), y el factor inicial con los kVA de las escaladas de
    DIgSILENT, como :func:`reparto_inicial`. Las fijas sin cliente (cambios manuales, demandas medidas de la SED) son
    del operador: no se ponen en duda (014:RF-10).
    """
    from convertersmartgrid.dominio.ajuste_cabecera import hermanas_de, horas_del_mes, kva_de_grupo, plausibilidad_fijas

    con_cliente = {s: f for s, f in fijas.items() if f.clientes}
    fuente = kva_de_la_fuente(cargas, plan.get('kva_entrada') or {})
    libres = [s for s in cargas if s not in fijas]
    grupo = {h for s in fijas for h in hermanas_de(s, libres)}
    fp = fp_cargas or objetivo.fp
    p_base = sum((kva.get(s) or 0.0) * fp for s in libres if s not in grupo)
    out = plausibilidad_fijas(objetivo, con_cliente, p_base_escaladas=p_base,
                              kva_grupo={s: kva_de_grupo(s, fuente, cargas) for s in con_cliente},
                              evidencia=plan.get('evidencia_fijas'), horas_mes=horas_del_mes(objetivo.fecha),
                              otras_fijas_kw=sum(f.kw for s, f in fijas.items() if s not in con_cliente),
                              del_operador=[x.get('codigo') for x in plan.get('fijas_a_su_maxima') or []
                                            if x.get('codigo')])                                   # 039:RF-29
    for x in out['fijas']:
        x['kva_sed'] = fuente.get(x['sed'])                    # 118:RF-77: los de su SED, que la lleva entera
    return out


def anotar_kva_de_la_fuente(informe: dict, kva_entrada: dict) -> None:
    """015:RF-75 (amplía RF-68): en cada SED del informe, además de ``kva`` (``kva_de``), ``kva_fuente`` y ``kva_grupo``.

    Con ``SED_NTP_`` encendida el informe decía 3 150 kVA (``kva_de: pf``) y ocultaba los 100 kVA de la fuente.
    """
    from convertersmartgrid.dominio.ajuste_cabecera import kva_de_grupo

    filas = [x for x in informe.get('sed') or [] if isinstance(x, dict) and x.get('sed')]
    if not filas:
        return
    fuente = kva_de_la_fuente([x['sed'] for x in filas], kva_entrada)
    for x in filas:
        x['kva_fuente'] = fuente[x['sed']]
        x['kva_grupo'] = kva_de_grupo(x['sed'], fuente, fuente)


def transformadores_de(carga) -> list[dict]:
    """Los ElmTr2 de la barra de la carga, con lo que hace falta para proponer otro (020:RF-9).

    Los mismos que suma :func:`kva_en_pf`: la carga de la SED cuelga de su barra de baja.
    """
    try:
        conectados = list(carga.bus1.cterm.GetConnectedElements())
    except Exception:  # noqa: BLE001 - carga sin conectar
        return []
    out = []
    for e in conectados:
        if e.GetClassName() != 'ElmTr2':
            continue
        tipo = getattr(e, 'typ_id', None)
        at, bt = _num(tipo, 'utrn_h'), _num(tipo, 'utrn_l')
        out.append({
            'transformador': e.loc_name, 'tipo': getattr(tipo, 'loc_name', None),
            'kva': (_num(tipo, 'strn') or 0.0) * 1000.0,
            'unidades': max(1, int(_num(e, 'ntnum') or 1)),
            'kv_at': at, 'v_bt': None if bt is None else bt * 1000.0,
            'grupo': (f"{getattr(tipo, 'tr2cn_h', '') or ''}{getattr(tipo, 'tr2cn_l', '') or ''}"
                      f"{_num(tipo, 'nt2ag') or 0:g}") if tipo is not None else None,
        })
    return sorted(out, key=lambda t: t['transformador'])


def fichas_del_plan(plan: dict) -> tuple[dict | None, str | None]:
    """Las tablas de fichas de transformador del perfil que manda la web, validadas (020:RF-31)."""
    if plan.get('transformadores_sed') is None:
        return None, None
    from convertersmartgrid.dominio.perfil_empresa import PerfilError, transformadores_sed
    try:
        return transformadores_sed(
            {'calibracion': {'transformadores_sed': plan['transformadores_sed']}}), None
    except PerfilError as exc:
        return None, str(exc)


def sed_sobre_el_umbral(plan: dict, cargas: dict, kva: dict, fijas: dict, apagar: dict,
                        plausibilidad: dict | None = None) -> dict:
    """Las SED, fijas y escaladas, que tras calibrar pasan del umbral del perfil, con su
    propuesta (032:RF-20, RF-21, RF-25, RF-28).

    La demanda es la que consume cada carga en «Sin proyecto» calibrado: la escrita por su
    factor de escala, que en las escaladas solo da el flujo (scale0). Sin tablas en el perfil
    el umbral es el 100 % y se listan sin propuesta. ``plausibilidad`` (015:RF-73, 020:RF-64): la de las fijas;
    sin ella, la del plan.
    """
    from convertersmartgrid.aplicacion.trafos_sed import sed_sobre_umbral

    fichas, motivo = fichas_del_plan(plan)
    umbral = float(fichas['umbral_carga_pct']) if fichas else 100.0
    demandas = {sed: math.hypot(*potencia_efectiva(o)) for sed, o in cargas.items()
                if sed not in apagar and not int(getattr(o, 'outserv', 0) or 0)}
    lista = sed_sobre_umbral(demandas, kva, umbral)
    for x in lista:
        f = fijas.get(x['sed'])
        x['tipo'] = 'fija' if f is not None else 'escalada'
        x['clientes'] = list(f.clientes) if f is not None else []
    proponer_transformadores(lista, cargas, fichas, motivo,
                             plausibilidad=plausibilidad if plausibilidad is not None else plan.get('plausibilidad_fijas'),
                             medidas=claves_medidas(plan))
    return {'umbral_carga_pct': umbral, 'sed': lista}


def claves_medidas(plan: dict) -> set[str]:
    """118:RF-85: las SED del plan con su propia medición, por su código."""
    from convertersmartgrid.aplicacion.demanda_medida import clave_codigo

    return {clave_codigo(str(d['sed'])) for d in plan.get('sed_medidas') or []}


def proponer_transformadores(sobre: list[dict], cargas: dict, fichas: dict | None,
                             motivo_sin_fichas: str | None = None, *, plausibilidad: dict | None = None,
                             medidas=()) -> None:
    """Pone en cada SED sobrecargada sus transformadores y la propuesta (020:RF-6 a RF-12).

    101:RF-15, 020:RF-64: con la ``plausibilidad`` de las fijas (015:RF-73), la propuesta parte de los kVA de la fuente
    del grupo de la SED: si ya la llevan no se propone nada; una fija a revisar no se dimensiona; y si se propone porque
    la media del mes del cliente no cabe en esos kVA, se anota «kVA de la fuente incoherente con la medida» con las dos
    cifras. Una distribuidora real puso 5 × 630 kVA con una fija inflada por el factor de su medidor.

    118:RF-85 (usuario, 2026-12-17): las ``medidas`` (las SED con su propia medición) conservan la potencia instalada del
    archivo aunque pasen del 100 %: su cargabilidad real es lo que se quiere ver, y otro transformador la ocultaría.
    """
    from convertersmartgrid.aplicacion.demanda_medida import clave_codigo
    from convertersmartgrid.aplicacion.trafos_sed import nombre_tipo, proponer

    filas = {x['sed']: x for x in (plausibilidad or {}).get('fijas') or [] if isinstance(x, dict) and x.get('sed')}
    for x in sobre:
        trs = transformadores_de(cargas[x['sed']]) if x['sed'] in cargas else []
        x['transformadores'] = trs
        if clave_codigo(x['sed']) in medidas:
            x['propuesta'] = {'kva': None, 'motivo': 'medida en la propia SED: conserva su potencia instalada'}
            continue
        if x.get('tipo') == 'escalada':
            # 118:RF-86: su demanda es un reparto, no una medida. En una red real la calibración subió 180 SED así (una de
            # 160 a 2 520 kVA para 53 kVA) por una cabecera mal leída, y se quedaron con ese transformador al corregirla.
            x['propuesta'] = {'kva': None, 'motivo': 'escalada: conserva su potencia instalada'}
            continue
        pl = filas.get(x['sed']) or {}
        kg = pl.get('kva_sed') if 'kva_sed' in pl else pl.get('kva_grupo')             # 118:RF-77
        umbral = float(fichas['umbral_carga_pct']) if fichas else 100.0
        # 039:RF-29: la que se queda fija (marcada por el operador o con pocos registros sobre su cabecera) tiene su dato
        # aceptado: se dimensiona. PA217 (27-11): SE30940 a su máxima del año (3 957 kW) en 400 kVA quedaba sin propuesta
        # y la calibración no convergía.
        if pl.get('a_revisar') and not pl.get('queda_fija'):
            x['propuesta'] = {'kva': None, 'motivo': 'fija a revisar: no se dimensiona con un dato dudoso'}
            x['aviso'] = f"{x['sed']}: fija a revisar; sin propuesta de transformador."
            continue
        if kg and not pl.get('kva_fuente_incoherente') and x['kva_carga'] <= kg * umbral / 100.0 + 1e-9:
            x['propuesta'] = {'kva': None, 'motivo': f'tiene {kg:,.0f} kVA en la fuente y la lleva'}
            x['kva_grupo'] = kg
            continue
        if fichas is None:
            x['propuesta'] = {'kva': None, 'motivo': motivo_sin_fichas or
                              'el perfil de empresa no trae tablas de fichas de '
                              'transformadores (calibracion.transformadores_sed)'}
        elif len(trs) != 1:
            x['propuesta'] = {'kva': None, 'motivo': (
                f'la SED tiene {len(trs)} transformadores: no se sabe cuál cambiar'
                if trs else 'la SED no tiene transformador en DIgSILENT')}
        else:
            p = proponer(x['kva_carga'], trs[0]['kv_at'], fichas['tablas'],
                         fichas['umbral_carga_pct'])
            if p['kva'] is not None:
                p['tipo_nuevo'] = nombre_tipo(p['kva'], p['codigo'], trs[0]['kv_at'],
                                              trs[0]['v_bt'], trs[0]['grupo'])
                inc = pl.get('kva_fuente_incoherente')
                if inc:
                    # 101:RF-15: una reconstrucción legítima, pero dicha, con las dos cifras.
                    p['reconstruccion'] = {
                        'motivo': 'kVA de la fuente incoherente con la medida', 'p_media_kw': inc.get('p_media_kw'),
                        'kva_grupo': inc.get('kva_grupo'),
                        'texto': (f"kVA de la fuente incoherente con la medida: media del mes "
                                  f"{inc.get('p_media_kw') or 0:,.0f} kW con {inc.get('kva_grupo') or 0:,.0f} kVA")}
            x['propuesta'] = p


#: Datos de la ficha en el tipo de DIgSILENT: atributo → (clave de la propuesta, factor).
FICHA_EN_TIPO = {'strn': ('kva', 1e-3), 'pfe': ('po_w', 1e-3), 'pcutr': ('pc_w', 1e-3),
                 'curmg': ('io_pct', 1.0), 'uktr': ('uk_pct', 1.0), 'uk0tr': ('uk_pct', 1.0)}


def _elm_tr2(carga) -> list:
    try:
        return sorted((e for e in carga.bus1.cterm.GetConnectedElements()
                       if e.GetClassName() == 'ElmTr2'), key=lambda e: e.loc_name)
    except Exception:  # noqa: BLE001 - carga sin conectar
        return []


def implementar_transformadores(app, cargas: dict, cambios: list[dict],
                                proyecto: str = '') -> dict:
    """Los transformadores nuevos de las SED marcadas, en «Sin proyecto» (020:RF-18 a RF-24).

    Se llama con «Sin proyecto» activo y antes de leer los kVA de la calibración, que así
    ya ve los nuevos. En PA297 (2026-10-16) se hizo a mano (015, T26): tipo propio copiado
    del actual (tensiones, grupo, secuencia cero) con la ficha de la NTP, y ``ntnum``
    unidades en paralelo; ningún tipo existente se toca, porque lo comparten otras SED.

    Spec 032 (cambia 020:RF-16): van en la variación ``SED_NTP_<proyecto>``, no en la red,
    porque la red la comparte el «Caso base», que conserva los kVA del archivo (RF-1, RF-23).
    """
    # La variación de una central (021:RF-37) es del conversor y está activa en «Sin
    # proyecto»: se apaga mientras se escriben y se vuelve a encender, como al marcar las
    # cargas fijas o escalables. En NA293 + NA295 (2026-10-17) la de NA295 bloqueaba los
    # transformadores de NA293.
    activas = list(app.GetActiveNetworkVariations() or [])
    centrales = [v for v in activas if v.loc_name.startswith(PREFIJO_CENTRAL)]
    # 032:RF-12: la etapa del operador que graba (sus tramos y ternas a mano) no detiene nada:
    # los transformadores se graban en «SED_NTP_» y la grabación vuelve a la suya al terminar.
    ajena = _etapa_ajena(app)
    for v in centrales:
        v.Deactivate()
    try:
        hecho = _implementar_transformadores(app, cargas, cambios, proyecto)
    finally:
        for v in centrales:
            v.Activate()
        aviso = _devolver_grabacion(app, ajena) if cambios else None
    if aviso:
        hecho.setdefault('avisos', []).append(aviso)
    return hecho


def _implementar_transformadores(app, cargas: dict, cambios: list[dict], proyecto: str) -> dict:
    from convertersmartgrid.aplicacion.demanda_medida import clave_codigo
    from convertersmartgrid.aplicacion.trafos_sed import nombre_tipo

    variacion = None
    avisos: list[str] = []
    if cambios:
        try:
            variacion, _creada = variacion_grabando(app, nombre_de_la_propia(app, PREFIJO_SED_NTP, proyecto, avisos),
                                                    'sed_ntp')
        except RuntimeError as exc:
            return {'error': f'Los transformadores no se pudieron escribir: {exc}.',
                    'cambios': [], 'omitidas': []}
    equip = app.GetProjectFolder('equip')
    tipos = {t.loc_name: t for t in (equip.GetContents('*.TypTr2', 1) if equip else [])}
    por_clave = {clave_codigo(s): o for s, o in cargas.items()}
    hechos, omitidas, sin_cambio = [], [], []
    for c in cambios:
        sed, p = c['sed'], c.get('propuesta') or {}
        carga = cargas.get(sed) or por_clave.get(clave_codigo(sed))
        trs = _elm_tr2(carga) if carga is not None else []
        if carga is None or len(trs) != 1 or trs[0].loc_name != c.get('transformador'):
            omitidas.append({'sed': sed, 'motivo': (
                'la SED no está en el alimentador' if carga is None else
                f'la SED tiene {len(trs)} transformadores' if len(trs) != 1 else
                f"su transformador es {trs[0].loc_name}, no {c.get('transformador')}: la red "
                'cambió desde la propuesta; vuelva a simular')})
            continue
        tr = trs[0]
        actual = tr.typ_id
        info = transformadores_de(carga)[0]
        nombre = nombre_tipo(p['kva'], p.get('codigo') or '', info['kv_at'], info['v_bt'],
                             info['grupo'])
        nuevo = tipos.get(nombre)
        if (nuevo is not None and actual is nuevo
                and max(1, int(_num(tr, 'ntnum') or 1)) == int(p['unidades'])):
            # 020:RF-24: al recalibrar se vuelven a mandar los ya marcados; si la SED ya los tiene no es un
            # cambio. Pisco y PE192 (2026-11-06): el aviso decía «4 × 630 kVA → 4 × 630 kVA».
            sin_cambio.append({'sed': sed, 'transformador': tr.loc_name, 'tipo': nombre,
                               'kva': p['kva'], 'unidades': int(p['unidades'])})
            continue
        if nuevo is not None:
            # 020:RF-21, RF-22: el tipo propio de un cambio anterior vale si tiene la ficha.
            distinto = next(((a, _num(nuevo, a), p[k] * f) for a, (k, f) in FICHA_EN_TIPO.items()
                             if not math.isclose(_num(nuevo, a) or 0.0, p[k] * f,
                                                 rel_tol=1e-4, abs_tol=1e-6)), None)
            if distinto is not None:
                a, tiene, pide = distinto
                tiene = 'nada' if tiene is None else f'{tiene:g}'
                omitidas.append({'sed': sed, 'motivo': (
                    f'ya existe el tipo {nombre} con {a}={tiene} y la ficha pide {pide:g}: '
                    'no se toca un tipo existente')})
                continue
        else:
            nuevo = actual.GetParent().AddCopy(actual, nombre)
            for a, (k, f) in FICHA_EN_TIPO.items():
                setattr(nuevo, a, p[k] * f)
            tipos[nombre] = nuevo
        antes = {'tipo': getattr(actual, 'loc_name', None), 'kva': info['kva'],
                 'unidades': info['unidades']}
        tr.typ_id = nuevo
        tr.ntnum = int(p['unidades'])
        hechos.append({'sed': sed, 'transformador': tr.loc_name, 'antes': antes,
                       'despues': {'tipo': nombre, 'kva': p['kva'], 'unidades': int(p['unidades']),
                                   'norma': p.get('norma')}})
    return {'cambios': hechos, 'omitidas': omitidas, 'sin_cambio': sin_cambio,
            'variacion': getattr(variacion, 'loc_name', None), 'avisos': avisos}


def resultado_transformadores(cambiados: list[dict], sobre: list[dict], fijas: dict,
                              cargas: dict, fichas: dict, *, calibracion_valida: bool,
                              validacion: dict | None, remedios, motivo,
                              caso: str = NOMBRES['sin']) -> dict:
    """Lo que dejan los transformadores nuevos en la recalibración (020:RF-26, RF-32).

    La sobrecarga era lo que no dejaba converger ni validar (PA297, 2026-10-16: válida a
    −0,34 % tras el cambio). Si aun así la calibración no sale, ya no es la causa, y se dice
    qué sigue fallando en vez de repetir el aviso de la sobrecarga.
    """
    umbral = fichas.get('umbral_carga_pct')
    sobre_umbral = []
    for h in cambiados:
        f = fijas.get(h['sed'])
        kva = kva_en_pf(cargas[h['sed']]) if h['sed'] in cargas else None
        if f is None or not kva or umbral is None:
            continue
        pct = 100.0 * math.hypot(f.kw, f.kvar) / kva
        if pct > umbral + 1e-6:
            sobre_umbral.append({'sed': h['sed'], 'carga_pct': pct, 'kva': kva})
    motivos = []
    if not calibracion_valida:
        fallo = next((f for f in (validacion or {}).get('fallos') or []
                      if f.get('tipo') == 'CONSUMO_DISTINTO_DE_LO_ESCRITO'), None)
        if fallo:
            motivos.append(f"{fallo['cantidad']} cargas no consumen en el flujo lo que tienen "
                           'escrito')
        usados = [r['remedio'] for r in remedios or [] if r.get('cambios')]
        if usados:
            motivos.append('el flujo necesitó ' + ', '.join(usados))
        if motivo:
            motivos.append(str(motivo))
        if not motivos:
            motivos.append('la calibración no cuadra con la máxima de cabecera')
    if sobre:
        motivos.append(f'{len(sobre)} SED {plural(len(sobre), "fija sigue", "fijas siguen")} por encima de su potencia instalada: '
                       + ', '.join(f"{x['sed']} ({x['carga_pct']:,.0f} %)" for x in sobre[:10]))
    if sobre_umbral:
        motivos.append(f'{len(sobre_umbral)} SED {plural(len(sobre_umbral), "cambiada", "cambiadas")} por encima del umbral del '
                       f'{umbral:g} %: ' + ', '.join(f"{x['sed']} ({x['carga_pct']:,.0f} %)"
                                                    for x in sobre_umbral))
    status = 'VALIDO' if not motivos else 'FALLO'
    aviso = None
    if status == 'FALLO':
        aviso = (f"TRANSFORMADORES: {cuenta(len(cambiados), 'cambiado', 'cambiados')} en «{caso}», que se "
                 + plural(len(cambiados), 'queda', 'quedan') + ', pero ' + ('la calibración no es válida' if not calibracion_valida
                                    else 'la comprobación no pasa')
                 + '; la sobrecarga ya no es la causa. Sigue fallando: ' + '; '.join(motivos)
                 + '.')
    return {'status': status, 'calibracion_valida': calibracion_valida,
            'sobrecargadas': [x['sed'] for x in sobre], 'sobre_umbral': sobre_umbral,
            'motivos': motivos, 'aviso': aviso}


def aviso_sobrecarga(sobre: list[dict]) -> str:
    """020:RF-4: la sobrecarga como causa probable de que la calibración no salga."""
    con = sum(1 for x in sobre if (x.get('propuesta') or {}).get('kva'))
    return (f'SOBRECARGA: {len(sobre)} SED {plural(len(sobre), "fija pide", "fijas piden")} más que su potencia '
            f'instalada y {plural(len(sobre), "es", "son")} la causa probable de que la calibración no converja o no sea válida: '
            + ', '.join(f"{x['sed']} ({x['carga_pct']:,.0f} %)" for x in sobre[:10])
            + (f'. Hay propuesta de transformadores nuevos para {con}: márquelas e '
               'implemente los transformadores.' if con else
               '. Sin propuesta de transformadores nuevos: corrija el transformador o el '
               'cruce del cliente en DIgSILENT.'))


def _por_sed(reparto, cargas, kva_origen, antes, fijas):
    filas = []
    for sed, d in reparto.demandas.items():
        apparent = math.hypot(d.kw, d.kvar)
        fija = fijas.get(sed)
        filas.append({
            'sed': sed, 'origen': d.origen, 'kva': d.kva, 'kva_de': kva_origen.get(sed) or None,
            'clientes': fija.clientes if fija else [],
            'antes': {'kw': antes[sed][0], 'kvar': antes[sed][1]},
            'despues': {
                'kw': d.kw, 'kvar': d.kvar,
                'fp': abs(d.kw) / apparent if apparent else 1.0,
            },
            'derivaciones': list(fija.derivaciones) if fija else [],
            'avisos': list(fija.avisos) if fija else [],
        })
    return filas


def factor_de_escala(obj) -> float:
    """``scale0`` de la carga: el factor de escala de DIgSILENT, normalmente 1."""
    try:
        valor = float(getattr(obj, 'scale0', 1.0))
    except (TypeError, ValueError):
        return 1.0
    return valor if math.isfinite(valor) else 1.0


def potencia_efectiva(obj) -> tuple[float, float]:
    """kW y kVAR que consume la carga: los escritos por su factor de escala (015:RF-44)."""
    p_kw, q_kvar = potencia(obj)
    k = factor_de_escala(obj)
    return p_kw * k, q_kvar * k


def escribir_reparto(cargas: dict, rep, omitir=frozenset()) -> list[dict]:
    """Escribe un reparto como DIgSILENT lo escala (015:RF-43, RF-44).

    Las fijas reciben su P y Q y factor 1; las escaladas conservan la P y la Q de su base
    (las del archivo original) y llevan todas el mismo factor de escala. ``omitir``: las
    que no se escriben (cambio manual de demanda, 014:RF-11). Devuelve los fallos.
    """
    fallos = []
    # 035:RF-7: con la Q cuadrada aparte, su base va por b/a y un solo scale0 (= a) da a P y
    # a Q su factor: DIgSILENT no tiene otro factor de escala solo para la Q de una carga.
    k_q = rep.b / rep.a if not rep.solo_kw and rep.a else 1.0
    # 095:RF-8: con el piso, cada escalada lleva su propio scale0 (el común en las que no tocó); la base no cambia, así
    # que el operador sigue viendo en plini lo de su fuente y los cambios a mano se detectan igual (014:RF-10).
    escalas = rep.escalas() if hasattr(rep, 'escalas') else {}
    for sed, d in rep.demandas.items():
        if sed in omitir:
            continue
        obj = cargas[sed]
        try:
            if sed in rep.base:
                bp, bq = rep.base[sed]
                bq *= k_q
                escala = escalas.get(sed, rep.a)
                if not all(_cerca(a, b) for a, b in zip(potencia(obj), (bp, bq))):
                    escribir_carga(obj, bp / 1000.0, bq / 1000.0)
                obj.scale0 = escala
                # 014:RF-4: la base también en el escenario de este caso (CA191: «Con
                # proyecto» se quedaba con la del archivo, ver ``potencia``).
                escrita = potencia(obj)
                error = (f'scale0={factor_de_escala(obj)}, esperado {escala}'
                         if not math.isclose(factor_de_escala(obj), escala, rel_tol=1e-6)
                         else f'base {escrita[0]:.3f}/{escrita[1]:.3f} kW/kvar en el escenario, '
                              f'esperada {bp:.3f}/{bq:.3f}'
                         if not (_cerca(escrita[0], bp)
                                 and _cerca(escrita[1], bq, abs_=max(1e-3, margen_de_q(bp, bq)))) else None)
            else:
                escribir_carga(obj, d.kw / 1000.0, d.kvar / 1000.0)
                obj.scale0 = 1.0
                error = error_relectura(obj, d.kw / 1000.0, d.kvar / 1000.0)
        except Exception as exc:  # noqa: BLE001 - una SED no tumba el ajuste
            error = f'{type(exc).__name__}: {exc}'
        if error:
            fallos.append({'sed': sed, 'error': error})
    return fallos


def _foto_cargas_nativas(cargas: dict) -> list[dict]:
    """Relectura efectiva P/Q/FP, estado y bandera de escala de cada carga SED."""
    fotos = []
    for sed, obj in sorted(cargas.items()):
        p_kw, q_kvar = potencia_efectiva(obj)
        apparent = math.hypot(p_kw, q_kvar)
        try:
            full_name = str(obj.GetFullName())
        except Exception:  # noqa: BLE001 - dobles y versiones antiguas
            full_name = str(getattr(obj, 'loc_name', sed))
        fotos.append({
            'sed': sed, 'full_name': full_name, 'p_kw': p_kw, 'q_kvar': q_kvar,
            'fp': abs(p_kw) / apparent if apparent else 1.0,
            'outserv': int(getattr(obj, 'outserv', 0) or 0),
            'i_scale': int(getattr(obj, 'i_scale', 0) or 0),
            'mode_inp': str(getattr(obj, 'mode_inp', '') or ''),
            'escrita': dict(zip(('p_kw', 'q_kvar'), potencia(obj))),
            'scale0': factor_de_escala(obj),
        })
    return fotos


def consumo_nativo(cargas: dict) -> tuple[float | None, float | None]:
    """Suma P/Q efectiva de todas las cargas; incompleta significa no verificable."""
    resultados = []
    for obj in cargas.values():
        p = _num(obj, 'm:Psum:bus1')
        q = _num(obj, 'm:Qsum:bus1')
        if p is None or q is None:
            return None, None
        resultados.append((p * 1000.0, q * 1000.0))
    return sum(p for p, _ in resultados), sum(q for _, q in resultados)


def ajustes_del_flujo(app) -> dict:
    """Ajustes del ``ComLdf`` activo que cambian el consumo de las cargas (015:RF-51)."""
    out = {}
    try:
        ldf = app.GetFromStudyCase('ComLdf')
    except Exception:  # noqa: BLE001 - sin caso activo no hay ajuste que nombrar
        return out
    for attr in AJUSTES_QUE_CAMBIAN_EL_CONSUMO:
        try:
            out[attr] = int(ldf.GetAttribute(attr) or 0)
        except Exception:  # noqa: BLE001 - versiones y dobles sin el atributo
            pass
    return out


def _tension_de_la_barra(obj) -> float | None:
    try:
        return u_minima_de_fases(obj.bus1.cterm)                               # 082:RF-29
    except Exception:  # noqa: BLE001 - dobles o carga sin conectar
        return None


def _consume_lo_escrito(consumido: float, escrito: float) -> bool:
    return math.isclose(consumido, escrito, rel_tol=CONSUMO_REL, abs_tol=CONSUMO_ABS)


#: La Q que no reproduce un cos φ de precisión simple con un FP casi 1, sobre la P (083:RF-15).
MARGEN_Q_DE_P = 1e-5
#: 083:RF-15: el paso de un cos φ de precisión simple junto a 1 (2⁻²⁴), con el que DIgSILENT guarda la Q.
PASO_DEL_FP = 2.0 ** -24


def margen_de_q(p: float, q: float) -> float:
    """Los kVAR que DIgSILENT no reproduce de una carga de ``p`` y ``q`` (083:RF-15).

    Con tan φ = √(2·(1 − cos φ)), un paso del cos φ mueve la tangente paso/tan φ, hasta √(2·paso) si la Q es nula. CA105 de
    Chincha (2026-12-18), con sus escaladas a FP 0,99999986, se quedó sin validar por 0,004 kVAR en 36,75 kW.
    """
    if not p:
        return 0.0
    techo = math.sqrt(2.0 * PASO_DEL_FP)
    return abs(p) * max(MARGEN_Q_DE_P, min(techo, 2.0 * PASO_DEL_FP / max(abs(q / p), 1e-12)))


#: 083:RF-15: diferencia relativa admitida entre los factores de Q de las escaladas (la del FP medido, tres cifras).
REL_REPARTO_Q = 1e-3


#: 025:RF-82: lo que DIgSILENT guarda de un dato real (precisión simple): por debajo, el mismo valor.
MISMA_DEMANDA = 1e-6


def _cerca(actual: float, esperado: float, *, rel: float = 1e-4,
           abs_: float = 1e-3) -> bool:
    """Comparación de relectura en kW/kVAR, más estricta que el cuadre de cabecera."""
    return math.isclose(actual, esperado, rel_tol=rel, abs_tol=abs_)


def validar_cargas_nativas(cargas: dict, reparto, medida, objetivo, tolerancia: float,
                           *, ambiguas=(), apagar=None,
                           ajustes_flujo: dict | None = None,
                           fp_escaladas: float | None = None,
                           manuales=frozenset(), dedicado: bool = False,
                           fijas_coincidentes: bool = False) -> tuple[dict, object | None]:
    """Demuestra si el reparto ya existe en la red efectiva sin escribirla.

    ``dedicado``: el alimentador vale por 039:RF-38 con sus escaladas al mínimo a propósito; en cero se avisan sin
    invalidar (039:RF-40).

    Las fijas deben coincidir con su P/Q calculada. Las escalables no se comparan contra
    el reparto *inicial* —el cuadre cambia su factor para cubrir pérdidas—, sino que deben
    compartir un mismo factor P/base y Q/base. Finalmente el flujo nativo debe converger y
    la cabecera debe cumplir el objetivo. Devuelve también el reparto reconstruido desde
    la relectura, para informar exactamente lo que ya existe.

    015:RF-47 a RF-52: lo escrito no basta. Tras un flujo convergente cada fija tiene que
    consumir su P y su Q, y cada escalada su P por el factor de escala; si no, no es
    válida. En CA191 (2026-10-15) la relectura de lo escrito daba «válido» mientras las
    fijas consumían el 73 % por la adaptación automática del modelo del ``ComLdf``.
    """
    apagar = apagar or {}
    fallos: list[dict] = []
    if ambiguas:
        fallos.append({'tipo': 'CARGAS_AMBIGUAS', 'cantidad': len(ambiguas)})
    if not medida.converge or medida.kw is None:
        fallos.append({'tipo': 'FLUJO_NO_CONVERGE', 'detalle': medida.motivo})
    elif abs(medida.kw - objetivo.kw) > tolerancia * max(abs(objetivo.kw), 1e-9):
        fallos.append({
            'tipo': 'CABECERA_FUERA_TOLERANCIA', 'actual_kw': medida.kw,
            'objetivo_kw': objetivo.kw, 'tolerancia': tolerancia,
        })

    factores_p: list[tuple[str, float]] = []
    factores_q: list[tuple[str, float]] = []
    margen_q: dict[str, float] = {}           # 083:RF-15: lo que la precisión de DIgSILENT no reproduce
    detalles = []
    fisicas: list[dict] = []
    sin_resultado: list[str] = []
    fp_distinto: list[dict] = []
    # 095:RF-7, RF-8: el piso da a cada escalada levantada (y a las que pagaron lo subido) su propio factor; aquí se
    # comparan con el común quitándoles esa relación, que es la del reparto, no un reparto distinto.
    escalas = reparto.escalas() if hasattr(reparto, 'escalas') else {}
    piso = reparto.piso() if hasattr(reparto, 'piso') else None
    for sed, demanda in reparto.demandas.items():
        obj = cargas.get(sed)
        if obj is None:
            fallos.append({'tipo': 'SED_FALTANTE', 'sed': sed})
            continue
        p_kw, q_kvar = potencia_efectiva(obj)
        escalable = sed in reparto.base
        esperado_i_scale = 1 if escalable else 0
        actual_i_scale = int(getattr(obj, 'i_scale', 0) or 0)
        errores = []
        if int(getattr(obj, 'outserv', 0) or 0) != 0:
            errores.append('fuera de servicio')
        if actual_i_scale != esperado_i_scale:
            errores.append(f'i_scale={actual_i_scale}, esperado {esperado_i_scale}')
        if escalable:
            base_p, base_q = reparto.base[sed]
            rel = escalas[sed] / reparto.a if sed in escalas and reparto.a else 1.0
            if abs(base_p) <= 1e-12:
                if not _cerca(p_kw, 0.0):
                    errores.append(f'P={p_kw:.6f} kW con base P nula')
            elif sed not in manuales:
                # 014:RF-10: la cambiada a mano conserva su demanda y no lleva el factor común;
                # en Chincha (2026-10-18) SE20027, con su transformador nuevo, era la primera y
                # hacía «no proporcionales» a las demás.
                factores_p.append((sed, p_kw / base_p / rel))
            if abs(base_q) <= 1e-12:
                if not _cerca(q_kvar, 0.0):
                    errores.append(f'Q={q_kvar:.6f} kVAR con base Q nula')
            elif sed not in manuales:
                factores_q.append((sed, q_kvar / base_q / rel))
                margen_q[sed] = margen_de_q(p_kw / rel, q_kvar / rel) / abs(base_q)
        else:
            if not _cerca(p_kw, demanda.kw):
                errores.append(f'P={p_kw:.6f} kW, esperada {demanda.kw:.6f}')
            if not _cerca(q_kvar, demanda.kvar):
                errores.append(f'Q={q_kvar:.6f} kVAR, esperada {demanda.kvar:.6f}')
        # 015:RF-67: cada escalada con demanda, con el FP de las escaladas.
        if escalable and fp_escaladas is not None and p_kw > CONSUMO_ABS:
            fp_escrito = abs(p_kw) / math.hypot(p_kw, q_kvar)
            if abs(fp_escrito - fp_escaladas) > FP_MARGEN:
                errores.append(f'FP escrito {fp_escrito:.4f}, esperado {fp_escaladas:.4f}')
                fp_distinto.append({'sed': sed, 'fp': fp_escrito, 'donde': 'escrito'})
        # 015:RF-47, RF-48, RF-52: lo que consume en el flujo, frente a lo escrito.
        consumo_p = consumo_q = tension = None
        errores_fisicos = []
        if medida.converge:
            consumo_p = _num(obj, 'm:Psum:bus1')
            consumo_q = _num(obj, 'm:Qsum:bus1')
            consumo_p = None if consumo_p is None else consumo_p * 1000.0
            consumo_q = None if consumo_q is None else consumo_q * 1000.0
            tension = _tension_de_la_barra(obj)
            if consumo_p is None:
                sin_resultado.append(sed)
                errores_fisicos.append('el flujo no publica su P consumida: no verificada')
            elif not _consume_lo_escrito(consumo_p, p_kw):
                errores_fisicos.append(f'consume P={consumo_p:.3f} kW, escrita {p_kw:.3f} kW')
            if (not escalable and consumo_q is not None
                    and not _consume_lo_escrito(consumo_q, q_kvar)):
                errores_fisicos.append(
                    f'consume Q={consumo_q:.3f} kVAR, escrita {q_kvar:.3f} kVAR')
            if (escalable and fp_escaladas is not None and consumo_p is not None
                    and consumo_q is not None and consumo_p > CONSUMO_ABS):
                fp_flujo = abs(consumo_p) / math.hypot(consumo_p, consumo_q)
                if abs(fp_flujo - fp_escaladas) > FP_MARGEN:
                    errores_fisicos.append(f'FP en el flujo {fp_flujo:.4f}, esperado '
                                           f'{fp_escaladas:.4f}')
                    fp_distinto.append({'sed': sed, 'fp': fp_flujo, 'donde': 'flujo'})
            if errores_fisicos and consumo_p is not None:
                fisicas.append({
                    'sed': sed, 'clase': 'ESCALABLE' if escalable else 'FIJA',
                    'p_escrita_kw': p_kw, 'p_consumida_kw': consumo_p,
                    'q_escrita_kvar': q_kvar, 'q_consumida_kvar': consumo_q,
                    'u_pu': tension,
                })
        detalles.append({
            'sed': sed, 'clase': 'ESCALABLE' if escalable else 'FIJA',
            'p_kw': p_kw, 'q_kvar': q_kvar, 'i_scale': actual_i_scale,
            'p_consumida_kw': consumo_p, 'q_consumida_kvar': consumo_q, 'u_pu': tension,
            'correcta': not errores and not errores_fisicos,
            'errores': errores + errores_fisicos,
        })
        if errores:
            fallos.append({'tipo': 'CARGA_INCORRECTA', 'sed': sed, 'errores': errores})

    for sed, obj in apagar.items():
        if int(getattr(obj, 'outserv', 0) or 0) != 1:
            fallos.append({'tipo': 'SED_DESCONECTADA_ACTIVA', 'sed': sed})
    if fp_distinto:
        fallos.append({'tipo': 'FP_ESCALADAS_DISTINTO', 'esperado': fp_escaladas,
                       'cantidad': len(fp_distinto), 'sed': fp_distinto})
    if sin_resultado:
        fallos.append({'tipo': 'CARGAS_SIN_RESULTADO_DEL_FLUJO',
                       'cantidad': len(sin_resultado), 'sed': sin_resultado})
    causa = None
    if fisicas:
        # 015:RF-51: el ajuste del flujo que vuelve las cargas dependientes de la tensión.
        activos = [f'{AJUSTES_QUE_CAMBIAN_EL_CONSUMO[k]} ({k}={v})'
                   for k, v in (ajustes_flujo or {}).items() if v]
        causa = ('el flujo de carga tiene activa la ' + ' y la '.join(activos)
                 if activos else None)
        fallos.append({
            'tipo': 'CONSUMO_DISTINTO_DE_LO_ESCRITO', 'cantidad': len(fisicas),
            'fijas': sum(1 for f in fisicas if f['clase'] == 'FIJA'),
            'causa_probable': causa,
            'cargas': sorted(fisicas,
                             key=lambda f: -abs(f['p_escrita_kw'] - f['p_consumida_kw'])),
        })

    def factor_comun(factores, magnitud, margen=None):
        if not factores:
            return None
        referencia = factores[0][1]
        margen = margen or {}
        # 083:RF-15: la Q sale del FP, que se mide con tres cifras; LL203 (Nasca, 2026-12-03) quedó sin validar por 44 de
        # 160 escaladas con su factor de Q un 0,06 % distinto (0,09701 frente a 0,09695), sin efecto en el flujo.
        rel = REL_REPARTO_Q if magnitud == 'Q' else 1e-4
        distintos = [{'sed': sed, 'factor': factor} for sed, factor in factores
                     if not math.isclose(factor, referencia, rel_tol=rel,
                                         abs_tol=max(1e-6, margen.get(sed, 0.0), margen.get(factores[0][0], 0.0)))]
        if distintos:
            fallos.append({'tipo': f'REPARTO_{magnitud}_NO_PROPORCIONAL',
                           'referencia': referencia, 'distintos': distintos})
        return referencia

    factor_p = factor_comun(factores_p, 'P')
    factor_q = factor_comun(factores_q, 'Q', margen_q)
    if factor_q is not None:
        esperado_q = factor_p if reparto.solo_kw and factor_p is not None else reparto.b
        if not math.isclose(factor_q, esperado_q, rel_tol=REL_REPARTO_Q,                  # 083:RF-15
                            abs_tol=max([1e-6, *margen_q.values()])):
            fallos.append({
                'tipo': 'FACTOR_Q_INCORRECTO', 'factor_q': factor_q,
                'esperado': esperado_q, 'solo_kw': reparto.solo_kw,
            })
    # Las perdidas se demuestran con el consumo efectivo del ultimo flujo, no con
    # ``plini``. En PowerFactory una carga dependiente de tension puede consumir en
    # terminal menos que su potencia escrita; comparar cabecera contra ``plini`` daba
    # perdidas negativas falsas aun cuando todas las cargas se habian releido bien.
    total_p, total_q = consumo_nativo(cargas)
    consumo_origen = 'RESULTADOS_CARGAS_NATIVAS'
    if total_p is None:
        # Algunos modelos/dobles no publican resultados por ElmLod aunque el ComLdf si
        # publique la cabecera. En ese caso se conserva la comprobacion historica sobre
        # las entradas; cuando los resultados existen, como en CA191, siempre prevalecen.
        total_p = sum(potencia_efectiva(obj)[0] for obj in cargas.values())
        total_q = sum(potencia_efectiva(obj)[1] for obj in cargas.values())
        consumo_origen = 'ENTRADAS_CARGAS_NATIVAS'
    if medida.converge and medida.kw is not None:
        ruido = max(0.1, abs(objetivo.kw) * 1e-4)
        if medida.kw - total_p < -ruido:
            fallos.append({'tipo': 'PERDIDAS_ACTIVAS_NEGATIVAS',
                           'cabecera_kw': medida.kw, 'cargas_kw': total_p})

    # 015:RF-50: el balance físico de la cabecera, con lo que consumen las cargas.
    balance = None
    if medida.converge and medida.kw is not None:
        def suma(clase, campo):
            valores = [d[campo] for d in detalles if d['clase'] == clase]
            return None if any(v is None for v in valores) else sum(valores)

        fijas_kw = suma('FIJA', 'p_consumida_kw')
        escaladas_kw = suma('ESCALABLE', 'p_consumida_kw')
        consumido = (None if fijas_kw is None or escaladas_kw is None
                     else fijas_kw + escaladas_kw)
        balance = {
            'cabecera_kw': medida.kw,
            'fijas_consumida_kw': fijas_kw, 'fijas_escrita_kw': suma('FIJA', 'p_kw'),
            'escaladas_consumida_kw': escaladas_kw,
            'escaladas_escrita_kw': suma('ESCALABLE', 'p_kw'),
            'escrita_kw': sum(d['p_kw'] for d in detalles),
            'perdidas_kw': None if consumido is None else medida.kw - consumido,
            'ajustes_del_flujo': dict(ajustes_flujo or {}),
            'causa_probable': causa,
        }

    # 015:RF-68: que toda SED no fija esté escalada y tome su parte se demuestra carga por
    # carga, no se supone (usuario, 2026-10-28: «todos los trafos o SED no fijos deben ser
    # escalados y participar en la distribución de carga»). En Chincha, de 1183 escaladas, las
    # 4 sin potencia instalada eran cargas en un trafomix M… o en un regulador, no SED.
    escaladas = [d for d in detalles if d['clase'] == 'ESCALABLE']
    sin_potencia = sorted(s for s in reparto.base if abs(reparto.base[s][0]) <= 1e-12)
    participacion = {
        'fijas': sum(1 for d in detalles if d['clase'] == 'FIJA'),
        'escaladas': len(escaladas),
        'con_escala': sum(1 for d in escaladas if d['i_scale'] == 1),
        'con_potencia': len(escaladas) - len(sin_potencia),
        'consumen': (sum(1 for d in escaladas if (d['p_consumida_kw'] or 0) >= ESCALADA_CASI_CERO_KW
                         or d['sed'] in ((piso or {}).get('levantadas') or ()))                 # 095:RF-7
                     if medida.converge else None),
        'factor_comun': factor_p,
        'sin_potencia_instalada': sin_potencia,
    }
    # 015:RF-71: ninguna SED casi en cero (usuario, 2026-11-06): las escaladas con potencia instalada bajo 1 kW, con lo
    # que consumen en el flujo (o lo escrito, sin flujo), y un factor común anormal, con su causa por alimentador.
    con_kw = {d['sed']: (d['p_consumida_kw'] if medida.converge and d['p_consumida_kw'] is not None else d['p_kw'])
              for d in escaladas if d['sed'] not in sin_potencia}
    casi = escaladas_casi_cero(getattr(objetivo, 'alimentador', '') or getattr(objetivo, 'medidor', '')
                               or 'El alimentador', con_kw,
                               factor_p if factor_p is not None else getattr(reparto, 'a', None),
                               sum(d['p_kw'] for d in detalles if d['clase'] == 'FIJA'), objetivo.kw,
                               fijas_coincidentes=fijas_coincidentes,                     # 039:RF-41
                               una_fija=sum(d['clase'] == 'FIJA' and d['p_kw'] > 0 for d in detalles) == 1,
                               piso=piso,                                                 # 095:RF-6, RF-7
                               perdidas_kw=(medida.kw - total_p if medida.converge and medida.kw is not None
                                            else None))                                   # 101:RF-27
    participacion['casi_cero'] = casi
    if casi and casi['invalida'] and dedicado:
        # 039:RF-40: Ica (2026-12-01): las fijas llenaban la cabecera (412,7 de 412,7 kW) y el alimentador valía con sus
        # pérdidas, pero sus 5 escaladas en cero lo invalidaban, y con él a los 30 del sistema.
        casi = {**casi, 'invalida': False, 'aviso': casi['aviso'] + ' Las escaladas quedan al mínimo porque sus fijas '
                'llenan la cabecera.'}
        participacion['casi_cero'] = casi
    if casi and casi['invalida']:
        fallos.append({'tipo': 'ESCALADAS_CASI_CERO', 'cantidad': casi['cantidad'], 'sed': casi['sed'],
                       'factor': casi['factor'], 'fijas_kw': casi['fijas_kw'], 'cabecera_kw': casi['cabecera_kw'],
                       'aviso': casi['aviso']})
    reconstruido = None
    if not fallos:
        a = reparto.a if factor_p is None else factor_p
        b = reparto.b if factor_q is None else factor_q
        reconstruido = reparto.con_factores(a, b)
    return {
        'status': 'VALIDO' if not fallos else 'REQUIERE_DISTRIBUCION',
        'correcta': not fallos,
        'fallos': fallos,
        'cargas': detalles,
        'factor_p': factor_p,
        'factor_q': factor_q,
        'consumo_cargas_efectivo': {'kw': total_p, 'kvar': total_q,
                                    'origen': consumo_origen},
        'balance': balance,
        'participacion': participacion,
        'fp_escaladas': {'esperado': fp_escaladas, 'distintas': len(fp_distinto)},
        'cabecera': ({'kw': medida.kw, 'kvar': medida.kvar}
                     if medida.converge else None),
    }, reconstruido


def sincronizar_con_proyecto(app, con, sin, cargas: dict, reparto, omitir, apagar) -> dict:
    """Deja en el escenario de «Con proyecto» la demanda calibrada de «Sin proyecto» (014:RF-4).

    Solo escribe las cargas que difieren; las cambiadas a mano (``omitir``) no se tocan. También sirve para «Cargas
    nuevas» (025:RF-88): ``con`` es el caso que se actualiza, y sus variaciones que «Sin proyecto» no tiene (cargas
    nuevas, obras) se apartan mientras se escribe y se devuelven después.
    """
    sin.Activate()
    de_sin = nombres_de_variaciones_activas(app)
    con.Activate()
    apartadas = variaciones_que_no_tiene_sin(app, de_sin)
    try:
        return _sincronizar_en_el_caso(app, sin, cargas, reparto, omitir, apagar)
    finally:
        if apartadas:
            con.Activate()
            for v in apartadas:
                v.Activate()
            sin.Activate()


def _sincronizar_en_el_caso(app, sin, cargas: dict, reparto, omitir, apagar) -> dict:
    """El cuerpo de :func:`sincronizar_con_proyecto`, con el caso ya activo y sus variaciones apartadas."""
    escenario = app.GetActiveScenario()
    distintas = []
    for sed, d in reparto.demandas.items():
        if sed in omitir:
            continue
        p, q = potencia_efectiva(cargas[sed])
        # 025:RF-82: «Con proyecto» lleva la demanda de «Sin proyecto» tal cual, no a una diezmilésima: con la tolerancia
        # de relectura (1e-4) SE30421 de Pisco (11-12) se quedaba en 0,324261 frente a 0,324236 MW de «Sin proyecto» y,
        # con otras 12, la comparación de los dos casos decía que no eran iguales.
        if not (_cerca(p, d.kw, rel=MISMA_DEMANDA, abs_=0.0) and _cerca(q, d.kvar, rel=MISMA_DEMANDA, abs_=0.0)):
            distintas.append(sed)
    fallos = []
    if distintas and escenario is not None:
        iguales = set(reparto.demandas) - set(distintas)
        with _centrales_apagadas(app):                                  # 015:RF-37
            fallos = escribir_reparto(cargas, reparto, set(omitir) | iguales)
        for obj in apagar.values():
            obj.outserv = 1
        escenario.Save()
    resultado = {'escenario': getattr(escenario, 'loc_name', None),
                 'corregidas': len(distintas), 'fallos': fallos}
    sin.Activate()
    return resultado



# =========================================================================== central (spec 021)
#: Prefijo del generador y de la variación de la central que crea el conversor (RF-36).
PREFIJO_CENTRAL = 'Central_'
#: Spec 032: lo que el catálogo cambia en «Sin proyecto», cada clase en su variación del
#: proyecto (usuario, 2026-10-28: «cada uno en cada variación, por más que esté en una sola
#: fecha»), activas en «Sin proyecto» y «Con proyecto» y nunca en el «Caso base».
PREFIJO_FICHAS = 'Fichas_'
PREFIJO_SED_NTP = 'SED_NTP_'
#: Variaciones del conversor que graban y que se apagan al escribir dato de red (015:RF-37).
PREFIJOS_QUE_GRABAN = (PREFIJO_CENTRAL, PREFIJO_FICHAS, PREFIJO_SED_NTP)
#: El tipo de línea con la ficha es una copia del del archivo con este sufijo (032:RF-9).
SUFIJO_FICHA = '_FICHA'
#: Atributos de ``TypLne`` que compara la ficha; ``InomAir`` acompaña a ``sline``, como en
#: el DGS, donde valen lo mismo.
ATRIBUTOS_TIPO_LINEA = ('rline', 'xline', 'rline0', 'xline0', 'bline', 'sline', 'InomAir')


def barra_en_la_red(barra, kv_red: float):
    """021:RF-87: la barra de la red de media del alimentador por donde entra la central.

    Una central a otra tensión que su alimentador entra por su transformador: su barra (10 kV) no la une ninguna línea a
    la cabecera (22,9 kV), así que el camino se busca desde el otro lado del transformador, el de la tensión de la red.
    NA205 (Nasca, 2026-12-02): el usuario puso el generador en CT_B10KV con un transformador de 12,5 MVA 10/22,9 kV, y la
    calibración decía «el nodo CT_B10KV no está en el alimentador o no tiene camino cerrado desde su cabecera».
    """
    if barra is None or abs(float(getattr(barra, 'uknom', 0.0) or 0.0) - float(kv_red)) < 0.5:
        return barra
    for cub in barra.GetContents('*.StaCubic') or []:
        tr = getattr(cub, 'obj_id', None)
        if tr is None or tr.GetClassName() != 'ElmTr2' or int(getattr(tr, 'outserv', 0) or 0):
            continue
        for lado in ('bushv', 'buslv'):
            otra = getattr(getattr(tr, lado, None), 'cterm', None)
            if (otra is not None and not _misma_pf(otra, barra)
                    and abs(float(getattr(otra, 'uknom', 0.0) or 0.0) - float(kv_red)) < 0.5):
                return otra
    return barra


def _misma_pf(a, b) -> bool:
    try:
        return a is not None and b is not None and a.GetFullName() == b.GetFullName()
    except Exception:  # noqa: BLE001
        return a is b


def barra_de_la_central(app, elm, nodo: str):
    """La barra ``nodo`` del alimentador y la parte aguas abajo (021:RF-38, RF-39).

    El ``ElmFeeder`` da sus objetos según la última topología calculada: se corre un
    flujo antes de leer la red. Devuelve ``(barra, subárbol, aviso)`` o lanza
    ``ValueError`` con el nodo y el alimentador. Fuera del camino más largo (la troncal)
    no se rechaza: en el NA295 del TXT (sistema Nasca, 2026-10-18) ese camino va por otra
    rama, a 37 km, y la central 1720 queda en serie en la suya, a 15 km; las zonas solo
    piden lo de aguas abajo de su barra, que es lo que miden su llegada y su salida.
    """
    from cargas_pf import cabecera_de, leer_red

    from convertersmartgrid.dominio.troncal import TroncalError, aguas_abajo
    from convertersmartgrid.dominio.troncal import troncal as troncal_de

    app.GetFromStudyCase('ComLdf').Execute()
    cabecera = cabecera_de(elm)
    if cabecera is None:
        raise ValueError(f'{elm.loc_name}: el alimentador no dice su cabecera')
    barras = {b.loc_name: b for b in elm.GetObjs('ElmTerm')}
    barra = barras.get(nodo)
    if barra is None:
        raise ValueError(f'la barra {nodo!r} de la central no está en el alimentador {elm.loc_name}')
    red = leer_red(elm, cabecera)
    # 021:RF-87: la central a otra tensión entra por su transformador; las zonas se cuentan desde su barra de media.
    en_red = barra_en_la_red(barra, float(getattr(cabecera, 'uknom', 0.0) or 0.0)) or barra
    if en_red is not barra:
        nodo = en_red.loc_name
    try:
        tronco = troncal_de(red, cabecera.loc_name)
        parte = aguas_abajo(red, cabecera.loc_name, nodo)
    except TroncalError as exc:
        raise ValueError(f'{elm.loc_name}: {exc}') from None
    tramos = red.por_nombre()
    en_troncal = {cabecera.loc_name} | {b for t in tronco.tramos
                                        for b in (tramos[t].desde, tramos[t].hasta)}
    aviso = (None if nodo in en_troncal else
             f'la barra {nodo!r} de la central no está en el camino más largo de {elm.loc_name}: '
             'se calibra por zonas con lo que tiene aguas abajo de ella')
    if parte.entrada is None:
        raise ValueError(f'la barra {nodo!r} es la cabecera de {elm.loc_name}: ahí no hay zona '
                         'aguas arriba')
    return barra, parte, aviso


def barra_mt_de(carga) -> str | None:
    """La barra de media de una carga: la suya o, si cuelga de una SED, la de alta de su
    transformador (con barra propia, la del alimentador; 021:RF-12)."""
    term = getattr(getattr(carga, 'bus1', None), 'cterm', None)
    if term is None:
        return None
    if float(getattr(term, 'uknom', 0) or 0) >= 1.0:
        return term.loc_name
    for cub in term.GetContents('*.StaCubic') or []:
        tr = getattr(cub, 'obj_id', None)
        if tr is not None and tr.GetClassName() == 'ElmTr2':
            alta = getattr(getattr(tr, 'bushv', None), 'cterm', None)
            if alta is not None:
                padre = alta.GetParent()
                # Sin barra propia, la de alta es la de dentro de la SED; su acoplador la une
                # a la del alimentador, que es la que está en la red.
                if padre is not None and padre.GetClassName() == 'ElmSubstat':
                    for c in alta.GetContents('*.StaCubic') or []:
                        acople = getattr(c, 'obj_id', None)
                        if acople is not None and acople.GetClassName() == 'ElmCoup':
                            for lado in ('bus1', 'bus2'):
                                otra = getattr(getattr(acople, lado, None), 'cterm', None)
                                if otra is not None and not _misma_pf(otra, alta):
                                    return otra.loc_name
                return alta.loc_name
    return term.loc_name


def cargas_por_zona(cargas: dict, aguas_abajo_barras) -> tuple[dict, dict]:
    """Las cargas de aguas arriba y las de aguas abajo de la central (021:RF-39)."""
    abajo = set(aguas_abajo_barras)
    arriba_z, abajo_z = {}, {}
    for sed, obj in cargas.items():
        (abajo_z if barra_mt_de(obj) in abajo else arriba_z)[sed] = obj
    return arriba_z, abajo_z


def variacion_de_la_central(app, feeder: str):
    """La variación de la central de ``feeder`` que creó el conversor, o ``None``."""
    carpeta = app.GetProjectFolder('scheme')
    nombre = f'{PREFIJO_CENTRAL}{feeder}'
    return next((v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])
                 if v.loc_name == nombre or v.loc_name.startswith(nombre + '(')), None)


def apartar_centrales_del_conversor(app, feeder: str, central: dict) -> list[str]:
    """021:RF-93: con la central del operador, las variaciones de central que creó antes el conversor no quedan activas
    en el caso activo; devuelve las que se desactivaron.

    Nasca (2026-12-12, sonda en DIgSILENT): en «Con proyecto» de NA205 estaban en servicio el generador del operador
    CT_NASCA_205 y las dos centrales viejas del conversor, ``Central_NA205`` y ``Central_NA205(1)``, de las variaciones
    ``Central_NA205`` y ``Central_NA205_2``: la central inyectaba tres veces. «Sin proyecto» ya las apartaba (028:RF-13);
    «Con proyecto» no. Nada se borra: la variación se desactiva en ese caso.
    """
    if not central.get('del_operador'):
        return []
    apartadas = []
    for v in list(app.GetActiveNetworkVariations() or []):
        if es_central_del_conversor(v.loc_name, feeder):
            v.Deactivate()
            apartadas.append(v.loc_name)
    return apartadas


def relectura_de_la_central(app, feeder: str, central: dict, casos: dict) -> dict:
    """021:RF-92, RF-93 (T35): tras escribir, cada caso releído: el generador del operador en servicio y ninguna
    ``Central_<alimentador>`` del conversor activa.

    Nasca (2026-12-12): NA205 quedó con el generador CT_NASCA_205 fuera de servicio en «Con proyecto» y con dos centrales
    viejas del conversor activas; la calibración lo había corregido, pero el informe no decía cómo quedó cada caso y no
    había con qué comprobarlo sin una sonda. Solo se lee: no se cambia nada (lo corrigen RF-92 y RF-93 al escribir).
    """
    from convertersmartgrid.aplicacion.escaneo import CLASES_GENERADOR

    nombre = central.get('generador')
    out = {}
    for rol, caso in casos.items():
        caso.Activate()
        activas = sorted(v.loc_name for v in (app.GetActiveNetworkVariations() or [])
                         if es_central_del_conversor(v.loc_name, feeder))
        gen = next((o for c in CLASES_GENERADOR for o in (app.GetCalcRelevantObjects(f'*.{c}') or [])
                    if o.loc_name == nombre), None) if nombre else None
        out[rol] = {'caso': caso.loc_name, 'generador': nombre,
                    'generador_en_servicio': gen is not None and not int(getattr(gen, 'outserv', 0) or 0),
                    'centrales_del_conversor_activas': activas}
    return out


def aviso_de_la_relectura(feeder: str, relectura: dict) -> str:
    """021:RF-92, RF-93 (T35): una línea para el registro, con lo que dio cada caso."""
    mal = [f"«{r['caso']}»" + ('' if r['generador_en_servicio'] else ' sin el generador en servicio')
           + (f" con {', '.join(r['centrales_del_conversor_activas'])} activas"
              if r['centrales_del_conversor_activas'] else '')
           for r in relectura.values()
           if not r['generador_en_servicio'] or r['centrales_del_conversor_activas']]
    casos = ', '.join(f"«{r['caso']}»" for r in relectura.values())
    gen = next(iter(relectura.values()))['generador'] if relectura else '?'
    if mal:
        return f'{feeder}: central {gen} releída: ' + '; '.join(mal) + '.'
    return f'{feeder}: central {gen} releída en servicio y sola en {casos}.'


def es_central_del_conversor(nombre: str, feeder: str) -> bool:
    """021:RF-93: ``Central_<alimentador>`` y las que DIgSILENT o el conversor numeraron (``(1)``, ``_2``)."""
    return bool(re.fullmatch(re.escape(f'{PREFIJO_CENTRAL}{feeder}') + r'(\(\d+\)|_\d+)?', str(nombre)))


def para_devolver(apartadas: list, no_vuelven: set[str]) -> list:
    """021:RF-94: lo apartado por 025:RF-88 que vuelve a activarse; las centrales viejas del conversor no vuelven si la
    central es la del operador. Nasca (2026-12-12): «Sin proyecto» no tiene ``Central_NA205`` ni ``Central_NA205_2``,
    así que RF-88 las apartaba con las obras y el ``finally`` las reactivaba: la central inyectaba tres veces."""
    return [v for v in apartadas if v.loc_name not in no_vuelven]


def variacion_propia(app, nombre: str):
    """La variación ``nombre`` del proyecto (o la que DIgSILENT renombró ``nombre(n)``)."""
    carpeta = app.GetProjectFolder('scheme')
    return next((v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])
                 if v.loc_name == nombre or v.loc_name.startswith(nombre + '(')), None)


#: La etapa que ``cargas_pf.crear_variacion`` pone en cada variación del conversor de ese prefijo: es la firma de las
#: creadas antes de la marca (086:RF-87).
#: «Reposicion_» (101:RF-29): lo físico que la copia no trae de su proyecto de origen, repuesto por el conversor.
PREFIJO_REPOSICION = 'Reposicion_'
ETAPA_DE_PREFIJO = {PREFIJO_FICHAS: 'fichas', PREFIJO_SED_NTP: 'sed_ntp', PREFIJO_REPOSICION: 'reposicion'}


def _rol_de_variacion(prefijo: str) -> str:
    """La marca de una variación del conversor en su ``desc``, como la de los casos (``casos_pf.rol_de``)."""
    return f'variacion:{prefijo}'


def _tiene_etapa_del_conversor(variacion, prefijo: str) -> bool:
    """Sin marca: ¿lleva la etapa ``Etapa_<etiqueta>`` que crea el conversor? Una hecha a mano no la lleva."""
    from cargas_pf import nombre_pf

    etiqueta = ETAPA_DE_PREFIJO.get(prefijo)
    if etiqueta is None:
        return False
    etapa = nombre_pf(f'Etapa_{etiqueta}')
    contenido = getattr(variacion, 'GetContents', None)
    etapas = (contenido('*.IntSstage') or []) if contenido is not None else []
    return any(s.loc_name == etapa or s.loc_name.startswith(etapa + '(') for s in etapas)


def marcar_variacion_del_conversor(variacion, prefijo: str) -> None:
    """Deja la marca del conversor en la variación (086:RF-87); si DIgSILENT no la acepta, no falla: la reconoce su etapa."""
    from casos_pf import _marcar, rol_de

    try:
        if rol_de(variacion) != _rol_de_variacion(prefijo):
            _marcar(variacion, _rol_de_variacion(prefijo))
    except Exception:  # noqa: BLE001 - la marca ayuda a reconocerla; sin ella queda su etapa como firma
        pass


def nombre_de_la_propia(app, prefijo: str, proyecto: str, avisos: list | None = None) -> str:
    """El nombre de la variación del conversor con ese prefijo: la del proyecto, o la que ya trae (086:RF-87).

    Copia PRUEBA064_184942 de PA297 (2026-11-12): la copia trae ``Fichas_<original>`` y la calibración, que buscaba
    ``Fichas_PRUEBA064_184942``, creaba otra al lado; la restitución de la 064 no la deshacía en «Con proyecto».
    Se reconoce por su marca del conversor (la de los casos, en ``desc``) y, en las creadas antes de la marca, por la
    etapa que crea el conversor; nunca solo por el prefijo, porque una ``Fichas_prueba`` hecha a mano por el operador
    se tomaría por la del conversor y se grabaría dentro (sus cambios se avisan, nunca se tocan). Si hay varias, no
    se elige ninguna: el orden alfabético no dice cuál es la vigente en una copia de una copia; se avisa y se graba
    en la del proyecto.
    """
    from casos_pf import rol_de

    propio = f'{prefijo}{proyecto}'
    if variacion_propia(app, propio) is not None:
        return propio
    carpeta = app.GetProjectFolder('scheme')
    candidatas = [v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else []) if v.loc_name.startswith(prefijo)]
    marcadas = [v for v in candidatas if rol_de(v) == _rol_de_variacion(prefijo)]
    elegibles = marcadas or [v for v in candidatas if _tiene_etapa_del_conversor(v, prefijo)]
    nombres = sorted({v.loc_name.split('(')[0] for v in elegibles})
    ids = {id(v) for v in elegibles}
    ajenas = sorted(v.loc_name for v in candidatas if id(v) not in ids)
    if ajenas and avisos is not None:
        avisos.append(f'{", ".join(ajenas)} empieza por «{prefijo}» pero no es una variación del conversor: no se toca.')
    if len(nombres) == 1:
        return nombres[0]
    if len(nombres) > 1 and avisos is not None:
        avisos.append(f'Hay varias variaciones del conversor con «{prefijo}» ({", ".join(nombres)}) y no se sabe cuál es '
                      f'la vigente: no se elige ninguna y se graba en {propio}. Desactive o borre las que sobran.')
    return propio


def _etapa_ajena(app):
    """La etapa que graba si no es de una variación del conversor (032:RF-12), o ``None``."""
    from convertersmartgrid.aplicacion.escaneo import origen_de

    etapa = app.GetRecordingStage()
    if etapa is None:
        return None
    padre = getattr(etapa, 'GetParent', None)
    variacion = padre() if padre is not None else None
    nombre = getattr(variacion, 'loc_name', '') or ''
    if nombre.startswith(PREFIJOS_QUE_GRABAN) or origen_de('', nombre)['origen'] == 'conversor':
        return None
    return etapa


def _nombre_de_etapa(etapa) -> str:
    padre = getattr(etapa, 'GetParent', None)
    variacion = padre() if padre is not None else None
    return getattr(variacion, 'loc_name', '') or etapa.loc_name


def _devolver_grabacion(app, etapa) -> str | None:
    """Deja otra vez grabando la etapa del operador tras escribir en una del conversor (032:RF-12).

    El operador mete tramos y ternas a mano en su variación, y su etapa se queda grabando;
    antes eso detenía las fichas y los transformadores (usuario, 2026-10-28: «esto no debería
    bloquear nada»). Con otras etapas activas de la misma fecha DIgSILENT puede no dejarla
    grabar a la primera: se apartan las demás, como en :func:`variacion_grabando`.
    """
    from cargas_pf import _misma

    if etapa is None:
        return None
    nombre = _nombre_de_etapa(etapa)
    if not _misma(app.GetRecordingStage(), etapa):
        etapa.Activate(1)
    if not _misma(app.GetRecordingStage(), etapa):
        padre = etapa.GetParent()
        otras = [v for v in (app.GetActiveNetworkVariations() or []) if not _misma(v, padre)]
        for v in otras:
            v.Deactivate()
        etapa.Activate(1)
        for v in otras:
            v.Activate()
    if not _misma(app.GetRecordingStage(), etapa):
        return (f'«{nombre}» estaba grabando y no volvió a grabar: actívela de nuevo en '
                'DIgSILENT para seguir con sus cambios.')
    return (f'«{nombre}», del operador, estaba grabando: lo del conversor se grabó en su '
            'propia variación y la grabación volvió a «' + nombre + '».')


def _etapas_al_dia(app, informes: list[dict]) -> None:
    """:func:`cargas_pf.etapas_al_dia` en «Sin proyecto», dicho en cada informe."""
    from cargas_pf import etapas_al_dia, reguladores_al_dia

    subidas = etapas_al_dia(app)
    parados = reguladores_al_dia(app)                                   # 118:RF-88: con las etapas ya aplicadas
    if parados:
        for inf in informes:
            inf['avisos'].append(f"El flujo de «Sin proyecto» no movía las tomas y {', '.join(parados)} no regulaba: se "
                                 'activa el ajuste automático de tomas.')
    if subidas:
        for inf in informes:
            inf['avisos'].append('La etapa de ' + ', '.join(subidas) + ' quedaba después de la '
                                 'hora de «Sin proyecto» y no se aplicaba: se adelanta para '
                                 'calibrar con todos los cambios hechos en la red.')


def variaciones_del_conversor_activas(app, proyecto: str, sin, con) -> list[str]:
    """083:RF-29: ``SED_NTP_`` y ``Fichas_`` activas en los casos del sistema; devuelve las que estaban apagadas."""
    from cargas_pf import _misma, nombre_pf

    if sin is None:
        return []
    activo = app.GetActiveStudyCase()
    encendidas: list[str] = []
    for caso in (sin, con):
        if caso is None:
            continue
        caso.Activate()
        for prefijo in (PREFIJO_FICHAS, PREFIJO_SED_NTP):
            v = variacion_propia(app, nombre_pf(f'{prefijo}{proyecto}'))
            if v is not None and not any(_misma(v, a) for a in (app.GetActiveNetworkVariations() or [])):
                v.Activate()
                encendidas.append(f'{v.loc_name} en «{caso.loc_name}»')
    if activo is not None:
        activo.Activate()
    if encendidas:
        print('  variaciones del conversor que estaban apagadas, activas de nuevo: ' + ', '.join(encendidas) + '.',
              flush=True)
    return encendidas


def _fases_del_tipo(tipo) -> int | None:
    return None if tipo is None else int(_num(tipo, 'nt2ph') or 3)


def tipo_ntp_con_fases(etapa, base, tipos: dict, fases: int):
    """``(tipo, nuevo)``: el tipo de la etapa con las fases de la red base (022:RF-130).

    Misma potencia: el de la red, que ya tiene sus fases. Otra potencia (una ficha de la NTP): copia del de la red con la
    ficha de la etapa, con el sufijo de fases de las variantes del DGS (054:RF-2) para no pisar el tipo que comparten otras
    SED. ``None`` si ese nombre ya existe con otras fases.
    """
    import re

    if math.isclose(_num(etapa, 'strn') or 0.0, _num(base, 'strn') or 0.0, rel_tol=1e-6, abs_tol=1e-9):
        return base, False
    nombre = f"{re.sub(r'_[123]F$', '', etapa.loc_name)}_{fases}F"
    ya = tipos.get(nombre)
    if ya is not None:
        return (ya, False) if _fases_del_tipo(ya) == fases else (None, False)
    nuevo = base.GetParent().AddCopy(base, nombre)
    for a in FICHA_EN_TIPO:
        setattr(nuevo, a, _num(etapa, a))
    tipos[nombre] = nuevo
    return nuevo, True


def _extremos(linea) -> tuple:
    return tuple(sorted(getattr(getattr(getattr(linea, lado, None), 'cterm', None), 'loc_name', '') or ''
                        for lado in ('bus1', 'bus2')))


def fichas_con_la_red(app, proyecto: str) -> dict:
    """022:RF-131: los tramos de ``Fichas_`` con las fases y la longitud que tiene hoy la red base.

    La etapa de ``Fichas_`` guarda el tramo entero, no solo su ficha: tras la actualización por diferencias (022:RF-102)
    seguía con el tipo y el largo de antes. Pisco (2026-12-11): SEC_1091_903921 pasó a trifásico en la red base y la
    etapa lo dejaba con ``AA05003D_10kV_FICHA_2F``; la fase C de SE30466 caía a 0,58 p.u. y AL105 no validaba. Se queda
    la ficha del conductor con las fases de la red, y el largo de la red; un tramo que la red unió a otras barras no se
    toca (se dice). Se llama con «Sin proyecto» activo; solo escribe en ``Fichas_``, que es del conversor.
    """
    from cargas_pf import _misma, nombre_pf, tipo_de_linea_con_fases

    vacio = {'cambios': [], 'omitidas': []}
    variacion = variacion_propia(app, nombre_pf(f'{PREFIJO_FICHAS}{proyecto}'))
    if variacion is None or not any(_misma(v, variacion) for v in (app.GetActiveNetworkVariations() or [])):
        return vacio
    en_etapa = {o.loc_name for s in variacion.GetContents('*.IntSstage') or [] for o in s.GetContents('*.ElmLne') or []}
    red = app.GetProjectFolder('netdat')
    por_nombre: dict[str, list] = {}
    for t in (red.GetContents('*.ElmLne', 1) if red is not None and en_etapa else []) or []:
        if t.loc_name in en_etapa:
            por_nombre.setdefault(t.loc_name, []).append(t)
    lineas = {n: v[0] for n, v in por_nombre.items() if len(v) == 1}
    if not lineas:
        return vacio

    def leer(l):
        t = l.typ_id
        return {'tipo': t, 'fases': None if t is None else int(_num(t, 'nlnph') or 3),
                'dline': _num(l, 'dline'), 'extremos': _extremos(l)}

    con_etapa = {n: leer(l) for n, l in lineas.items()}
    variacion.Deactivate()
    try:
        base = {n: leer(l) for n, l in lineas.items()}
    finally:
        variacion.Activate()
    distintos = [n for n in sorted(lineas) if con_etapa[n]['tipo'] is not None and base[n]['tipo'] is not None
                 and (con_etapa[n]['fases'] != base[n]['fases']
                      or not math.isclose(con_etapa[n]['dline'] or 0.0, base[n]['dline'] or 0.0, rel_tol=1e-6,
                                          abs_tol=1e-6))]
    if not distintos:
        return vacio
    ajena = _etapa_ajena(app)
    hechos, omitidas = [], []
    try:
        variacion_grabando(app, variacion.loc_name, 'fichas')
        prj = app.GetActiveProject()
        for n in distintos:
            antes, ahora = con_etapa[n], base[n]
            if antes['extremos'] != ahora['extremos']:
                omitidas.append({'elemento': n, 'motivo': f"la red lo une a {' y '.join(ahora['extremos'])} y la etapa a "
                                                          f"{' y '.join(antes['extremos'])}: revíselo"})
                continue
            l, cambio = lineas[n], {'elemento': n}
            if antes['fases'] != ahora['fases']:
                tipo, _nuevo = tipo_de_linea_con_fases(prj, antes['tipo'].GetParent(), antes['tipo'], ahora['fases'])
                l.typ_id = tipo
                cambio.update(antes=antes['tipo'].loc_name, despues=tipo.loc_name, fases_antes=antes['fases'],
                              fases=ahora['fases'])
            if not math.isclose(antes['dline'] or 0.0, ahora['dline'] or 0.0, rel_tol=1e-6, abs_tol=1e-6):
                l.dline = ahora['dline']
                cambio.update(dline_antes=antes['dline'], dline=ahora['dline'])
            hechos.append(cambio)
    finally:
        _devolver_grabacion(app, ajena)
    if hechos:
        print('  Fichas_ con las fases y el largo de la red: ' + ', '.join(h['elemento'] for h in hechos)  # 022:RF-131
              + '.', flush=True)
    return {'cambios': hechos, 'omitidas': omitidas}


def etapas_del_conversor_con_la_red(app, proyecto: str) -> dict:
    """022:RF-130, RF-131: ``SED_NTP_`` y ``Fichas_`` al día con la red base, antes de calibrar."""
    ntp, fichas = sed_ntp_con_las_fases_de_la_red(app, proyecto), fichas_con_la_red(app, proyecto)
    return {'cambios': ntp['cambios'] + fichas['cambios'], 'omitidas': ntp['omitidas'] + fichas['omitidas']}


def sed_ntp_con_las_fases_de_la_red(app, proyecto: str) -> dict:
    """022:RF-130: los transformadores de ``SED_NTP_`` con las fases que tiene hoy la red base.

    La actualización por diferencias (022:RF-102) cambia en la red base las fases de una SED, pero la etapa de
    ``SED_NTP_`` guarda el tipo de antes y en «Sin proyecto» manda la etapa. Pisco (2026-12-11): SE30466 y SE30302 pasaron
    a trifásicas con el TXT de octubre; su ``TR_50kVA_1F`` monofásico (D/D) de la etapa dejaba la barra de baja sin
    secuencia positiva y su carga en triángulo no consumía nada, y AL105 y SI112 no validaron. Se llama con «Sin proyecto»
    activo; solo escribe en ``SED_NTP_``, que es del conversor (101:RF-18).
    """
    from cargas_pf import _misma, nombre_pf

    variacion = variacion_propia(app, nombre_pf(f'{PREFIJO_SED_NTP}{proyecto}'))
    if variacion is None or not any(_misma(v, variacion) for v in (app.GetActiveNetworkVariations() or [])):
        return {'cambios': [], 'omitidas': []}
    en_etapa = {o.loc_name for s in variacion.GetContents('*.IntSstage') or [] for o in s.GetContents('*.ElmTr2') or []}
    red = app.GetProjectFolder('netdat')
    por_nombre: dict[str, list] = {}
    for t in (red.GetContents('*.ElmTr2', 1) if red is not None and en_etapa else []) or []:
        if t.loc_name in en_etapa:
            por_nombre.setdefault(t.loc_name, []).append(t)
    trafos = {n: v[0] for n, v in por_nombre.items() if len(v) == 1}
    if not trafos:
        return {'cambios': [], 'omitidas': []}
    con_etapa = {n: t.typ_id for n, t in trafos.items()}
    variacion.Deactivate()
    try:
        base = {n: t.typ_id for n, t in trafos.items()}
    finally:
        variacion.Activate()
    distintos = [n for n in sorted(trafos) if con_etapa[n] is not None and base[n] is not None
                 and _fases_del_tipo(con_etapa[n]) != _fases_del_tipo(base[n])]
    if not distintos:
        return {'cambios': [], 'omitidas': []}
    ajena = _etapa_ajena(app)
    centrales = [v for v in (app.GetActiveNetworkVariations() or []) if v.loc_name.startswith(PREFIJO_CENTRAL)]
    for v in centrales:
        v.Deactivate()
    hechos, omitidas = [], []
    try:
        variacion_grabando(app, variacion.loc_name, 'sed_ntp')
        equip = app.GetProjectFolder('equip')
        tipos = {t.loc_name: t for t in (equip.GetContents('*.TypTr2', 1) if equip else [])}
        for n in distintos:
            antes, fases = con_etapa[n], _fases_del_tipo(base[n])
            nuevo, _creado = tipo_ntp_con_fases(antes, base[n], tipos, fases)
            if nuevo is None:
                omitidas.append({'transformador': n, 'motivo': 'ya hay un tipo con su nombre y otras fases'})
                continue
            trafos[n].typ_id = nuevo
            hechos.append({'transformador': n, 'antes': antes.loc_name, 'fases_antes': _fases_del_tipo(antes),
                           'despues': nuevo.loc_name, 'fases': fases})
    finally:
        for v in centrales:
            v.Activate()
        _devolver_grabacion(app, ajena)
    if hechos:
        print('  SED_NTP con las fases de la red: '                                    # 022:RF-130
              + ', '.join(f"{h['transformador']} {h['antes']} → {h['despues']}" for h in hechos) + '.', flush=True)
    return {'cambios': hechos, 'omitidas': omitidas}


def _aviso_fases_ntp(fases_ntp: dict) -> str:
    def frase(h):
        quien = h.get('transformador') or h.get('elemento')
        partes = []
        if 'despues' in h:
            partes.append(f"de {h['antes']} ({h['fases_antes']} fases) a {h['despues']} ({h['fases']} fases)")
        if 'dline' in h:
            partes.append(f"largo de {h['dline_antes']:.3f} a {h['dline']:.3f} km")
        return f"{quien} {' y '.join(partes)}"
    partes = [frase(h) for h in fases_ntp['cambios']]
    partes += [f"{o.get('transformador') or o.get('elemento')}: {o['motivo']}" for o in fases_ntp['omitidas']]
    return ('La red base cambió elementos que «SED_NTP_» o «Fichas_» sobrescribían; en esas variaciones quedan con las '
            'fases y el largo de la red: ' + '; '.join(partes) + '.')         # 022:RF-130, RF-131


def conservar_lo_grabado(planes: list[dict], resultados: list[tuple[dict, int]]) -> list[str]:
    """083:RF-29 con 015:RF-69 y 064:RF-11: si la calibración no cuadra pero dejó el reparto grabado, sus variaciones se quedan.

    El reparto grabado es el que convergió con los transformadores de ``SED_NTP_`` y las fichas de ``Fichas_``. El servidor
    restituía el estado con cualquier código distinto de 0 y las apagaba; las cargas quedaban sobre los kVA del archivo
    (hasta el 2 048 %) y la verificación y el gemelo no convergían (diagnóstico del 2026-11-20). Si no se grabó nada, o
    termina bien, no se pide nada y la restitución sigue como siempre. Devuelve los nombres pedidos.
    """
    from cargas_pf import nombre_pf

    from convertersmartgrid.adaptadores import pf_estado

    nombres: list[str] = []
    grabados = []
    for plan, (informe, codigo) in zip(planes, resultados):
        if not codigo or informe.get('modo') == 'simular' or not informe.get('escenarios'):
            continue
        grabados.append(informe)
        for prefijo in (PREFIJO_FICHAS, PREFIJO_SED_NTP):
            nombre = nombre_pf(f"{prefijo}{plan['project']}")
            if nombre not in nombres:
                nombres.append(nombre)
    if nombres:
        pf_estado.conservar_tras_fallo(nombres)
        for informe in grabados:
            informe['variaciones_conservadas'] = list(nombres)
        print('  el reparto queda grabado: ' + ', '.join(nombres) + ' se quedan activas aunque la '
              'calibración no cuadre.', flush=True)
    return nombres


def variacion_grabando(app, nombre: str, etiqueta: str):
    """La variación ``nombre`` activa y con su etapa grabando; se crea si no existe (032:RF-8, RF-13).

    Reutilizarla y no crear otra en cada calibración es lo que evita duplicar los cambios.
    Con otras etapas activas de la misma fecha DIgSILENT puede no dejarla grabar (SI293,
    2026-10-12): se apartan las demás, se activa la etapa y se reactivan, como
    ``cargas_pf.crear_variacion``. Si aun así no graba, error: escribir sin etapa iría a la
    red que comparte el «Caso base».
    """
    from cargas_pf import _misma, crear_variacion, nombre_pf

    nombre = nombre_pf(nombre)
    variacion = variacion_propia(app, nombre)
    # 086:RF-87: la marca del conversor, al crearla y en las de antes de la marca, para reconocerla en sus copias.
    prefijo = next((p for p in ETAPA_DE_PREFIJO if nombre.startswith(p)), None)
    if variacion is None:
        variacion, _etapa = crear_variacion(app, nombre, etiqueta)
        if prefijo is not None:
            marcar_variacion_del_conversor(variacion, prefijo)
        return variacion, True
    if prefijo is not None:
        marcar_variacion_del_conversor(variacion, prefijo)
    if not any(_misma(v, variacion) for v in (app.GetActiveNetworkVariations() or [])):
        variacion.Activate()
    etapas = sorted(variacion.GetContents('*.IntSstage') or [],
                    key=lambda s: int(getattr(s, 'tAcTime', 0) or 0))
    if not etapas:
        raise RuntimeError(f'la variación {variacion.loc_name} no tiene etapa: bórrela y vuelva '
                           'a calibrar')
    etapa = etapas[-1]
    etapa.Activate(1)
    if not _misma(app.GetRecordingStage(), etapa):
        otras = [v for v in (app.GetActiveNetworkVariations() or []) if not _misma(v, variacion)]
        for v in otras:
            v.Deactivate()
        etapa.Activate(1)
        for v in otras:
            v.Activate()
    if not _misma(app.GetRecordingStage(), etapa):
        raise RuntimeError(f'la etapa {etapa.loc_name} de {variacion.loc_name} no quedó grabando: '
                           'no se escribe nada')
    return variacion, False


def poner_fichas(app, proyecto: str, lineas, fichas: dict) -> dict:
    """Los conductores de ``lineas`` con su ficha, en la variación ``Fichas_<proyecto>`` (032:RF-8 a RF-19).

    El «Caso base» lleva lo que trae el archivo (032:RF-2). Aquí cada ``TypLne`` con ficha
    distinta tiene su copia ``<tipo>_FICHA`` en la biblioteca y la etapa reasigna a ella sus
    líneas: los tipos no los graba una variación, así que cambiar el del archivo cambiaría
    también el «Caso base» (032:RF-9). Código, material, sección y qué tramo usa qué
    conductor no cambian (RF-15). Devuelve el informe de RF-16 a RF-19.
    """
    from convertersmartgrid.aplicacion.catalog import cambios_de_ficha
    from convertersmartgrid.dominio.naming import codigo_de_tipo_linea

    out: dict[str, Any] = {'variacion': None, 'cambios': [], 'sin_ficha': [], 'omitidos': [],
                           'rechazos': [], 'tramos_reasignados': 0}
    if not fichas:
        out['aviso'] = ('Sin catálogo de fichas de conductor: los conductores quedan como en '
                        'el archivo.')
        return out
    equip = app.GetProjectFolder('equip')
    tipos = {t.loc_name: t for t in (equip.GetContents('*.TypLne', 1) if equip else [])}
    grupos: dict[str, tuple[Any, list]] = {}
    for ln in lineas:
        tipo = getattr(ln, 'typ_id', None)
        if tipo is None or tipo.GetClassName() != 'TypLne':
            continue
        nombre = tipo.loc_name
        # Recalibrar: la línea ya lleva el tipo con la ficha; se parte del del archivo.
        base = tipos.get(nombre[:-len(SUFIJO_FICHA)]) if nombre.endswith(SUFIJO_FICHA) else tipo
        if base is not None:
            grupos.setdefault(base.loc_name, (base, []))[1].append(ln)
    pendientes = []
    for nombre, (base, lns) in sorted(grupos.items()):
        codigo = codigo_de_tipo_linea(nombre)
        ficha = fichas.get(codigo)
        if ficha is None:                                                       # RF-18
            out['sin_ficha'].append(codigo)
            continue
        actuales = {a: _num(base, a) for a in ATRIBUTOS_TIPO_LINEA}
        km = sum(_num(ln, 'dline') or 0.0 for ln in lns)
        nuevos, cambios, rechazos = cambios_de_ficha(codigo, actuales, ficha, tramos=len(lns),
                                                     km=km)
        out['rechazos'] += rechazos                                             # RF-19
        if not nuevos:
            continue
        if 'sline' in nuevos and (actuales.get('InomAir') or 0.0) > 0.0:
            nuevos['InomAir'] = nuevos['sline']
        destino = nombre + SUFIJO_FICHA
        existente = tipos.get(destino)
        if existente is not None:                                               # RF-10, RF-11
            esperado = {a: (nuevos[a] if a in nuevos else actuales.get(a))
                        for a in ATRIBUTOS_TIPO_LINEA}
            distinto = next(((a, _num(existente, a), v) for a, v in esperado.items()
                             if v is not None and not math.isclose(
                                 _num(existente, a) or 0.0, v, rel_tol=1e-4, abs_tol=1e-9)), None)
            if distinto is not None:
                a, tiene, pide = distinto
                out['omitidos'].append({'codigo': codigo, 'tipo': destino, 'motivo': (
                    f'ya existe el tipo {destino} con {a}={tiene} y la ficha pide {pide:g}: no se '
                    'toca un tipo existente')})
                continue
        out['cambios'] += [{'codigo': c.codigo, 'tipo': nombre, 'parametro': c.atributo_pf,
                            'unidad': c.unidad, 'archivo': c.antes, 'ficha': c.despues,
                            'variacion_pct': c.variacion_pct, 'tramos': c.tramos,
                            'km': round(c.km, 4), 'fuente': c.fuente} for c in cambios]
        pendientes.append((base, destino, existente, nuevos, lns))
    out['sin_ficha'] = sorted(set(out['sin_ficha']))
    por_hacer = [x for x in pendientes
                 if x[2] is None or any(not _misma_pf(ln.typ_id, x[2]) for ln in x[4])]
    # Con ``is`` la API devolvía otro envoltorio del mismo tipo en cada lectura y todo tramo «cambiaba»: NA(1) y PI(1)
    # (11-12) reasignaron 1 927 y 2 979 tramos que ya tenían su tipo. Se compara por su nombre completo.
    if not por_hacer:
        variacion = variacion_propia(app, nombre_de_la_propia(app, PREFIJO_FICHAS, proyecto,
                                                              out.setdefault('avisos_variacion', [])))
        out['variacion'] = getattr(variacion, 'loc_name', None)
        return out
    # RF-12: con la etapa del operador grabando (sus tramos y ternas a mano), los conductores
    # se graban en «Fichas_» y la grabación vuelve a la suya; antes no se cambiaba nada.
    ajena = _etapa_ajena(app)
    try:
        variacion, creada = variacion_grabando(app, nombre_de_la_propia(app, PREFIJO_FICHAS, proyecto,
                                                                        out.setdefault('avisos_variacion', [])),
                                               'fichas')
        out['variacion'], out['variacion_creada'] = variacion.loc_name, creada
        for base, destino, existente, nuevos, lns in por_hacer:
            tipo = existente
            if tipo is None:
                tipo = base.GetParent().AddCopy(base, destino)
                for a, v in nuevos.items():
                    setattr(tipo, a, v)
                tipos[destino] = tipo
            for ln in lns:
                if not _misma_pf(ln.typ_id, tipo):
                    ln.typ_id = tipo
                    out['tramos_reasignados'] += 1
    finally:
        aviso = _devolver_grabacion(app, ajena)
        if ajena is None:
            _grabar_en_la_ultima_del_conversor(app)
    if aviso:
        out['aviso_grabacion'] = aviso
    return out


def _grabar_en_la_ultima_del_conversor(app) -> None:
    """083:RF-29: la grabación, en la última etapa del conversor, para que se apliquen todas.

    Con una etapa grabando, DIgSILENT trabaja a su fecha y no aplica las posteriores. CA191 + CHN192 (2026-11-05,
    medido con una sonda): con «Etapa_fichas» grabando, TR_SE20701 era de 50 kVA; con «Etapa_sed_ntp», de 2 × 630. La
    recalibración dejaba grabando las fichas, medía sin los transformadores nuevos y las fijas caían a 0,52 p.u.
    """
    from cargas_pf import _misma

    etapas = [s for v in (app.GetActiveNetworkVariations() or [])
              if v.loc_name.startswith((PREFIJO_FICHAS, PREFIJO_SED_NTP))
              for s in v.GetContents('*.IntSstage') or []]
    graba = app.GetRecordingStage()
    if not etapas or graba is None:
        return
    ultima = max(etapas, key=lambda s: int(getattr(s, 'tAcTime', 0) or 0))
    if not _misma(graba, ultima) and int(getattr(graba, 'tAcTime', 0) or 0) < int(getattr(ultima, 'tAcTime', 0) or 0):
        ultima.Activate(1)


def _catalogo_en_con(app, sin, con, informes: list[dict]) -> None:
    """Las variaciones del catálogo de «Sin proyecto», activas también en «Con proyecto» si ya
    existe (032:RF-27); si no, ``preparar_con`` las activa al crearlo."""
    if sin is None or con is None:
        return
    from casos_pf import es_del_catalogo, operador_a_con_proyecto

    carpeta = app.GetProjectFolder('scheme')
    propias = [v for v in (carpeta.GetContents('*.IntScheme', 1) if carpeta else [])
               if es_del_catalogo(v)]
    if not propias:
        return
    activadas = operador_a_con_proyecto(app, {'sin': sin, 'con': con}, propias)
    for inf in informes:
        if activadas:
            inf['avisos'].append('Activadas también en «Con proyecto»: ' + ', '.join(activadas)
                                 + '.')


def _conductores_con_ficha(app, plan: dict, feeders: list[str], alims, informes: list[dict]) -> None:
    """:func:`poner_fichas` con las líneas de ``feeders`` y el resultado en cada informe
    (032:RF-16, RF-17). No bloquea la calibración: un fallo se avisa."""
    if sin_cambios_fisicos(plan):
        # 101:RF-21, RF-23: en una recalibración o en un proyecto existente los tramos se quedan con el tipo que tienen.
        # NA(1) y PI(1) (11-12): «tramos_reasignados» 1 927 y 2 979 con la calibración marcada sin cambios físicos.
        for inf in informes:
            inf['conductores_ficha'] = {'omitido': 'recalibración o proyecto existente: los tramos no cambian de tipo'}
        return
    lineas = [ln for f in feeders for ln in alims.objetos(f, 'ElmLne')]
    try:
        r = poner_fichas(app, plan['project'], lineas, plan.get('fichas_conductores') or {})
    except RuntimeError as exc:
        r = {'error': f'Los conductores con su ficha no se pudieron poner: {exc}'}
    for inf in informes:
        inf['conductores_ficha'] = r
        if r.get('error'):
            inf['avisos'].append(r['error'])
        if r.get('aviso_grabacion'):
            inf['avisos'].append(r['aviso_grabacion'])
        inf['avisos'].extend(r.get('avisos_variacion') or [])                     # 086:RF-87
        if not r.get('error') and r.get('cambios'):
            codigos = sorted({c['codigo'] for c in r['cambios']})
            inf['avisos'].append(
                f"{cuenta(len(codigos), 'conductor', 'conductores')} con los parámetros de su ficha en «Sin proyecto» "
                f"(variación {r.get('variacion')}): " + ', '.join(codigos[:30])
                + '; el «Caso base» sigue con los del archivo.')


def generador_del_operador(app, barra):
    """Un generador que no creó el conversor, conectado a ``barra`` (028:RF-13); primero el que está en servicio.

    021:RF-92: también el que está fuera de servicio (se buscan los datos de red del proyecto): quien llama lo pone en
    servicio. Sin esto, con el del operador apagado el conversor creaba otra central encima.
    """
    from convertersmartgrid.aplicacion.escaneo import CLASES_GENERADOR, origen_de

    proyecto = app.GetActiveProject()
    for todos in (False, True):
        for clase in CLASES_GENERADOR:
            objetos = ((proyecto.GetContents(f'*.{clase}', 1) if proyecto is not None else None) if todos
                       else app.GetCalcRelevantObjects(f'*.{clase}')) or []
            for o in objetos:
                if (not todos and int(getattr(o, 'outserv', 0) or 0)) or origen_de(o.loc_name)['origen'] != 'operador':
                    continue
                if _misma_pf(getattr(getattr(o, 'bus1', None), 'cterm', None), barra):
                    return o
    return None


def central_en_sin_proyecto(app, barra, feeder: str, p_kw: float, q_kvar: float) -> dict:
    """El generador de la central en su barra, con la P y Q medidas (021:RF-35, RF-36).

    Va en su variación ``Central_<alimentador>``, activa en «Sin proyecto» (y en «Con
    proyecto», que es su copia, 014), nunca en el «Caso base» (RF-37). Si ya está, solo se
    le escriben la P y la Q, en el escenario. Sonda del 2026-10-17 en una copia de NA293 +
    NA295: un ``ElmGenstat`` con ``av_mode='constq'`` inyecta lo escrito (5,0 MW y −0,4
    Mvar), y la etapa que lo crea sigue grabando aunque se desactive y active la
    variación: por eso el ajuste escribe antes la marca fija o escalable (red) y después
    crea la central.
    """
    from cargas_pf import crear_variacion, nombre_pf

    nombre = nombre_pf(f'{PREFIJO_CENTRAL}{feeder}')
    variacion = variacion_de_la_central(app, feeder)
    propio = generador_del_operador(app, barra)
    if propio is not None:
        # 028:RF-13: el usuario pone a mano la central de NA295 (2026-10-28); otra del conversor
        # en la misma barra inyectaría dos veces. Se usa la suya con lo medido en el instante.
        if variacion is not None and variacion.loc_name in {
                v.loc_name for v in (app.GetActiveNetworkVariations() or [])}:
            variacion.Deactivate()
        # 021:RF-88: lo medido solo lo inyecta con la Q fija. NA205 (Nasca, 2026-12-02): el del operador controlaba la
        # tensión (``constv``), ignoraba la Q escrita (−0,6 Mvar medidos) y pedía 7,4 Mvar: el flujo no convergía.
        modo = getattr(propio, 'av_mode', None)
        cambio_modo = modo not in (None, 'constq')
        if cambio_modo:
            propio.av_mode = 'constq'
        if int(getattr(propio, 'outserv', 0) or 0):
            propio.outserv = 0                                                  # 021:RF-92: siempre en servicio
        propio.pgini = p_kw / 1000.0
        propio.qgini = q_kvar / 1000.0
        return {'generador': propio.loc_name, 'barra': barra.loc_name, 'creado': False,
                'del_operador': True, 'variacion': None, 'p_kw': p_kw, 'q_kvar': q_kvar,
                **({'modo_anterior': modo} if cambio_modo else {}),
                'aviso': f'la central es el generador {propio.loc_name} que puso el operador en '
                         f'{barra.loc_name}: lleva la P y Q medidas y no se crea otro'
                         + (f'; pasa de controlar la tensión ({modo}) a P y Q fijas para la calibración'
                            if cambio_modo else '')}
    if variacion is not None and variacion.loc_name not in {
            v.loc_name for v in (app.GetActiveNetworkVariations() or [])}:
        variacion.Activate()
    # 021:RF-92: el que está fuera de servicio también es el suyo: se pone en servicio, no se crea otro encima.
    gen = generador_de_la_central(app, nombre)
    creado = gen is None
    if creado:
        variacion, _etapa = crear_variacion(app, nombre, 'central')
        red = barra.GetParent()
        while red is not None and red.GetClassName() != 'ElmNet':
            red = red.GetParent()
        gen = (red or barra.GetParent()).CreateObject('ElmGenstat', nombre)
        cub = barra.CreateObject('StaCubic', f'Cub_{nombre}')
        gen.bus1 = cub
        gen.sgn = max(1.2 * math.hypot(p_kw, q_kvar) / 1000.0, 0.1)
        gen.av_mode = 'constq'
        gen.ip_ctrl = 0
        gen.mode_inp = 'PQ'
    gen.pgini = p_kw / 1000.0
    gen.qgini = q_kvar / 1000.0
    limpiados = _limpiar_etapa_de_la_central(variacion, gen.loc_name)
    return {'generador': gen.loc_name, 'barra': barra.loc_name, 'creado': creado,
            'variacion': getattr(variacion, 'loc_name', None), 'p_kw': p_kw, 'q_kvar': q_kvar,
            **({'cambios_ajenos_quitados': limpiados} if limpiados else {})}


def _limpiar_mensajes(app) -> None:
    try:
        app.GetOutputWindow().Clear()
    except Exception:  # noqa: BLE001, S110 - sin ventana de salida no hay mensajes
        pass


def _mensajes_del_flujo(app, tope: int = 8) -> str:
    """Lo que dice DIgSILENT de un flujo que no converge: dónde está el problema.

    El sistema Pisco (2026-10-18) no convergía en ningún flujo de la calibración y el
    informe solo decía «código 1»; los mensajes nombran la barra o la isla.
    """
    try:
        lineas = [str(x).strip() for x in (app.GetOutputWindow().GetContent() or [])]
    except Exception:  # noqa: BLE001 - versiones sin ventana de salida
        return ''
    claves = ('error', 'not converge', 'no converge', 'isolated', 'aislad', 'exceed',
              'max.', 'maximum', 'mismatch', 'singular', 'voltage', 'tensión')
    utiles = [ln for ln in lineas if ln and any(k in ln.lower() for k in claves)]
    return (': ' + ' | '.join(utiles[-tope:])) if utiles else ''


def _limpiar_etapa_de_la_central(variacion, generador: str) -> int:
    """Deja en la etapa de la central solo su generador y su cubículo (021:RF-37, 015:RF-37).

    Lo demás que haya grabado (las 167 cargas de «Central_NA295» del sistema Nasca,
    2026-10-18) no es de la central y pisaba la marca fija o escalable de la red.
    """
    if variacion is None:
        return 0
    ajenos = [obj for etapa in (variacion.GetContents('*.IntSstage', 1) or [])
              for obj in (etapa.GetContents('*', 1) or [])
              if not ((obj.GetClassName() == 'ElmGenstat' and obj.loc_name == generador) or (
                  obj.GetClassName() == 'StaCubic' and obj.loc_name == f'Cub_{generador}'))]
    if not ajenos:
        return 0
    # Con la variación activa, DIgSILENT no deja borrar lo de su etapa: ``Delete`` da 1 y
    # el registro sigue (sonda en el sistema Nasca, 2026-10-18: «quitaba» 167 cargas en cada
    # ajuste y seguían ahí). Desactivada, da 0; al reactivarla, recalcula con la red.
    variacion.Deactivate()
    try:
        quitados = sum(1 for obj in ajenos if obj.Delete() == 0)
    finally:
        variacion.Activate()
    return quitados


def medir_zonas(app, elm, barra, entrada: str):
    """Flujo y lo que da cada zona (021:RF-40, RF-41, RF-44).

    Aguas arriba: lo que entra por la cabecera más lo que sale de la barra de la central
    hacia la SET (la llegada); aguas abajo: lo que sale de ella por las demás ramas. En la
    sonda, ``m:Psum:busN`` del extremo de cada línea en la barra es lo que sale de ella.
    """
    return leer_zonas(medir_cabecera(app, elm), barra, entrada)


def barra_de_las_zonas(barra, entrada: str):
    """021:RF-89: la barra donde se separan las zonas. Si la de la central no tiene la ``entrada`` y solo la une un
    transformador (la central tras el suyo), es la del otro lado de ese transformador.

    NA205 (Nasca, 2026-12-03): el operador puso la central en CT_B10KV (10 kV) con un transformador de 12,5 MVA a la
    red de 22,9 kV; medida en CT_B10KV, «aguas abajo» era siempre lo que genera la central (9 655 kW frente a 9 114
    medidos), las 61 escaladas de esa zona se quedaban en cero y el sistema entero no se calibraba.
    """
    ramas = [getattr(c, 'obj_id', None) for c in barra.GetContents('*.StaCubic') or []]
    ramas = [r for r in ramas if r is not None and r.GetClassName() in ('ElmLne', 'ElmCoup', 'ElmTr2')]
    if any(r.loc_name == entrada for r in ramas):
        return barra
    trafos = [r for r in ramas if r.GetClassName() == 'ElmTr2']
    if len(ramas) != 1 or len(trafos) != 1:
        return barra
    t = trafos[0]
    for lado in ('bushv', 'buslv'):
        otra = getattr(getattr(t, lado, None), 'cterm', None)
        if otra is not None and not _misma_pf(otra, barra):
            return otra
    return barra


def leer_zonas(cab, barra, entrada: str):
    """Las zonas de :func:`medir_zonas` con el último flujo y la cabecera ya leída: en
    el ajuste de un proyecto (021:RF-54) un flujo sirve a todos los alimentadores."""
    from convertersmartgrid.dominio.ajuste_cabecera import MedidaZonas

    if not cab.converge:
        return MedidaZonas(False, motivo=cab.motivo)
    de_la_central = barra
    barra = barra_de_las_zonas(barra, entrada)                                         # 021:RF-89
    llegada = [0.0, 0.0]
    salida = [0.0, 0.0]
    for cub in barra.GetContents('*.StaCubic') or []:
        rama = getattr(cub, 'obj_id', None)
        if rama is None or rama.GetClassName() not in ('ElmLne', 'ElmCoup', 'ElmTr2'):
            continue
        if barra is not de_la_central and rama.GetClassName() == 'ElmTr2' and any(
                _misma_pf(getattr(getattr(rama, x, None), 'cterm', None), de_la_central) for x in ('bushv', 'buslv')):
            continue                    # 021:RF-89: el transformador de la central es su inyección, no una salida
        if rama.GetClassName() == 'ElmTr2':
            # Una SED en la misma barra de la central: su transformador es una salida más.
            lado = 'hv' if _misma_pf(getattr(rama, 'bushv', None), cub) else 'lv'
        else:
            lado = 1 if _misma_pf(getattr(rama, 'bus1', None), cub) else 2
        p = _num(rama, f'm:Psum:bus{lado}')
        q = _num(rama, f'm:Qsum:bus{lado}')
        if p is None:
            return MedidaZonas(False, motivo=f'sin resultados en {rama.loc_name}')
        destino = llegada if rama.loc_name == entrada else salida
        destino[0] += p * 1000.0
        destino[1] += (q or 0.0) * 1000.0
    return MedidaZonas(True, arriba_kw=cab.kw + llegada[0], arriba_kvar=cab.kvar + llegada[1],
                       abajo_kw=salida[0], abajo_kvar=salida[1],
                       cabecera_kw=cab.kw, cabecera_kvar=cab.kvar)


def _preparar_central(app, plan: dict, informe: dict, *, elm, feeder: str, cargas: dict,
                      kva: dict, fijas_libro: dict, fp_cargas, ambiguas) -> dict | tuple[dict, int]:
    """Las dos zonas de un alimentador con una central en su troncal (spec 021, RF-35 a RF-45).

    Las cargas se separan por la barra de la central: las de aguas arriba se ajustan a lo
    que entra por la cabecera y por la llegada, y las de aguas abajo a la salida, cada
    zona con su factor de escala (RF-40, RF-41). La central lleva la P y Q que medía en
    el registro de la máxima de demanda (RF-35). Devuelve lo que necesita el cuadre o
    ``(informe, código)`` si no se puede.
    """
    from convertersmartgrid.dominio.ajuste_cabecera import AjusteError, objetivo_zonas_de, reparto_inicial
    from convertersmartgrid.aplicacion.demanda_medida import clave_codigo

    central = plan['central']
    # 095:RF-4: el reparto por el kVA de la fuente; las que llegan sin kVA (sin servicio, 015:RF-76) siguen sin él.
    kva_reparto = kva_para_reparto(kva, {s: 'sin servicio' for s, v in kva.items() if not v},
                                   plan.get('kva_entrada') or {})
    try:
        objetivo = objetivo_zonas_de(central['maxima'])
    except AjusteError as exc:
        return {**informe, 'error': str(exc)}, 2
    try:
        barra, parte, aviso = barra_de_la_central(app, elm, str(central.get('nodo') or '').strip())
    except ValueError as exc:
        return {**informe, 'error': str(exc)}, 2                                    # RF-38
    if aviso:
        informe['avisos'].append(aviso)
    arriba, abajo = cargas_por_zona(cargas, parte.barras)                          # RF-39
    zonas = {'arriba': arriba, 'abajo': abajo}
    # ``fijas_de`` las da por su código de SED tal como viene en el libro; se reparten por
    # la zona de la carga con ese código.
    fijas_z = {z: {k: f for k, f in fijas_libro.items()
                   if any(clave_codigo(s) == clave_codigo(f.sed) for s in c)}
               for z, c in zonas.items()}
    fuera = [f.sed for k, f in fijas_libro.items()
             if not any(k in fijas_z[z] for z in zonas)]
    try:
        repartos = {z: reparto_inicial(o, fijas_z[z], {s: potencia(c) for s, c in zonas[z].items()},
                                       kva_reparto, fp=fp_cargas)
                    for z, o in (('arriba', objetivo.arriba), ('abajo', objetivo.abajo))}
    except AjusteError as exc:
        return {**informe, 'error': f'{feeder} con central: {exc}'}, 2
    fijas = {s: f for f in fijas_libro.values() for s in cargas
             if clave_codigo(s) == clave_codigo(f.sed)}
    informe.update(
        objetivo=plan['objetivo'], tolerancia=float(plan.get('tolerancia', 0.01)),
        ambiguas=ambiguas,
        central={'barra': barra.loc_name, 'entrada': parte.entrada,
                 'generacion_kw': objetivo.generacion_kw,
                 'generacion_kvar': objetivo.generacion_kvar, 'fecha': objetivo.fecha,
                 'cargas_aguas_arriba': len(arriba), 'cargas_aguas_abajo': len(abajo)},
        omitidas=[{'sed': s, 'motivo': 'no está en el alimentador del proyecto', 'clientes': ''}
                  for s in fuera],
        criterio_cuadre='ZONAS_DE_LA_CENTRAL')
    informe['avisos'].append(
        f'{feeder} con central en {barra.loc_name}: {cuenta(len(arriba), "carga", "cargas")} aguas arriba y '
        f'{len(abajo)} aguas abajo; se calibra cada zona con su factor de escala.')
    for r in repartos.values():
        informe['avisos'] += [a for a in r.avisos if a not in informe['avisos']]
    return {'objetivo': objetivo, 'barra': barra, 'parte': parte, 'zonas': zonas,
            'repartos': repartos, 'fijas': fijas}


def _ejecutar_con_central(app, plan: dict, informe: dict, *, alims, elm, feeder: str,
                          cargas: dict, kva: dict, kva_origen: dict, fijas_libro: dict,
                          fp_cargas, apagar: dict, manuales: list, ambiguas, sin, con,
                          inicial, escenario, simular: bool, cancelado) -> tuple[dict, int]:
    """El ajuste de un alimentador con una central en su troncal (spec 021, RF-35 a RF-45).

    Sin central, :func:`_ejecutar` sigue como siempre (RF-46).
    """
    from convertersmartgrid.dominio.ajuste_cabecera import MAX_FLUJOS, Medida, cuadrar_zonas

    zc = _preparar_central(app, plan, informe, elm=elm, feeder=feeder, cargas=cargas, kva=kva,
                           fijas_libro=fijas_libro, fp_cargas=fp_cargas, ambiguas=ambiguas)
    if isinstance(zc, tuple):
        return zc
    objetivo, barra, parte = zc['objetivo'], zc['barra'], zc['parte']
    zonas, repartos, fijas = zc['zonas'], zc['repartos'], zc['fijas']
    arriba, abajo = zonas['arriba'], zonas['abajo']
    tolerancia = informe['tolerancia']
    antes = {s: potencia_efectiva(o) for s, o in cargas.items()}
    if simular:
        informe['sed'] = (_por_sed(repartos['arriba'], arriba, kva_origen, antes, fijas)
                          + _por_sed(repartos['abajo'], abajo, kva_origen, antes, fijas))
        informe['zonas'] = {z: dict(zip(('kw', 'kvar'), r.totales())) for z, r in repartos.items()}
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
        return informe, 0

    heredados = heredados_en_los_casos(app, sin, con)                  # 083:RF-26
    if heredados:
        informe['ajustes_heredados_a_cero'] = heredados
    remedios = Remedios(app)
    fallos: list[dict] = []
    con_manual = {m['sed'] for m in manuales}
    informe['escenario'] = escenario.loc_name
    abrir_diario(plan['project'], {feeder: {s: o for s, o in cargas.items() if s not in con_manual}})  # 083:RF-35
    try:
        # La marca fija o escalable es dato de red (015:RF-37): se escribe con la variación
        # de la central apagada, para que no caiga en su etapa, que sigue grabando.
        previa = variacion_de_la_central(app, feeder)
        if previa is not None and previa.loc_name in {
                v.loc_name for v in (app.GetActiveNetworkVariations() or [])}:
            previa.Deactivate()
        with _centrales_apagadas(app):              # 032: y las de fichas y SED, que graban
            for z, r in repartos.items():
                for sed in r.demandas:
                    zonas[z][sed].i_scale = 1 if sed in r.base else 0
            # 015:RF-72 (amplía RF-66): con central en el tramo, los bancos existentes también a su máxima, antes de
            # medir y fuera de la etapa de la central.
            al_maximo = [] if sin_cambios_fisicos(plan) else bancos_a_su_maxima_capacidad(alims, feeder)   # 101:RF-21
        if al_maximo:
            informe['bancos_puestos_a_maxima'] = al_maximo
            informe['avisos'].append(
                'Bancos existentes puestos a su máxima capacidad (todos los escalones, en '
                'servicio): ' + ', '.join(c['banco'] for c in al_maximo) + '.')
        for obj in apagar.values():
            obj.outserv = 1
        informe['central'].update(central_en_sin_proyecto(                     # RF-35, RF-36
            app, barra, feeder, objetivo.generacion_kw, objetivo.generacion_kvar))

        def flujo(rep_arriba, rep_abajo):
            fallos.clear()
            with _centrales_apagadas(app):                              # 015:RF-37
                fallos.extend(escribir_reparto(arriba, rep_arriba, con_manual))
                fallos.extend(escribir_reparto(abajo, rep_abajo, con_manual))
            return medir_zonas(app, elm, barra, parte.entrada)

        res = cuadrar_zonas(repartos['arriba'], repartos['abajo'], objetivo, flujo,
                            tolerancia=tolerancia,
                            max_flujos=int(plan.get('max_flujos') or MAX_FLUJOS),
                            remedio=remedios.aplicar, cancelado=cancelado,
                            progreso=lambda n, m, t: print(f'  {t}'))
        m = res.medida
        informe.update(
            cuadrado=res.cuadrado, motivo=res.motivo or None, cancelado=res.cancelado,
            flujos=res.flujos, remedios=res.remedios, historial=res.historial,
            zonas=res.resumen(), fallos=list(fallos),
            cabecera=({'kw': m.cabecera_kw, 'kvar': m.cabecera_kvar}
                      if m is not None and m.converge else None))
        informe['avisos'] += [a for a in res.avisos if a not in informe['avisos']]
        if m is not None and m.converge and objetivo.cabecera_kw is not None:
            informe['avisos'].append(
                f'Cabecera calculada {m.cabecera_kw:,.1f} kW frente a {objetivo.cabecera_kw:,.1f} kW '
                f'medidos el {objetivo.fecha}, con la central dando {objetivo.generacion_kw:,.1f} kW.')
        # 015:RF-47 a RF-52, por zona: cada una contra lo que entra en ella.
        validaciones = {}
        for z, rep, kw, kvar, obj_z in (
                ('arriba', res.arriba, m.arriba_kw if m else None, m.arriba_kvar if m else None,
                 objetivo.arriba),
                ('abajo', res.abajo, m.abajo_kw if m else None, m.abajo_kvar if m else None,
                 objetivo.abajo)):
            if rep is None or m is None or not m.converge or z not in res.ajustables:
                continue
            validaciones[z], _ = validar_cargas_nativas(
                zonas[z], rep, Medida(True, kw, kvar), obj_z, tolerancia, apagar=apagar,
                ajustes_flujo=ajustes_del_flujo(app),
                fp_escaladas=None if rep.todo_escala else (fp_cargas or obj_z.fp),
                manuales=con_manual)
        informe['validacion_posterior_nativa'] = validaciones
        for v in validaciones.values():
            _avisar_casi_cero(informe, v)                                    # 015:RF-71
        invalida = [z for z, v in validaciones.items() if not v['correcta']]
        if res.cuadrado and invalida:
            informe['cuadrado'] = False
            informe['status'] = 'FALLO_VALIDACION_NATIVA'
            informe['avisos'].append('La validación de lo que consumen las cargas no es '
                                     'correcta en la zona ' + ', '.join(invalida) + '.')
        elif not res.cuadrado:
            informe['status'] = ('NO_CONVERGE' if m is None or not m.converge
                                 else 'VIOLACION_FISICA')
            informe['avisos'].append(f'NO cumple el {tolerancia:.1%} en las dos zonas: '
                                     f'{res.motivo}.')
        else:
            informe['status'] = 'OK'
        if res.arriba is not None and res.abajo is not None:
            informe['sed'] = (_por_sed(res.arriba, arriba, kva_origen, antes, fijas)
                              + _por_sed(res.abajo, abajo, kva_origen, antes, fijas))
        # 015:RF-49: lo que no consume lo escrito no se guarda (como en el del proyecto).
        if res.arriba is not None and res.abajo is not None and not (res.cuadrado and invalida):
            _devolver_la_transferencia()                                     # 098:RF-6
            escenario.Save()
            informe['escenarios'] = [{'escenario': escenario.loc_name,
                                      'cargas': len(cargas) - len(con_manual), 'fallos': []}]
            if con is not None:
                # 014:RF-4 y RF-31: «Con proyecto» con la misma demanda, la misma central
                # (su variación) y su P y Q en su escenario.
                informe['sin_a_con'] = sin_a_con_proyecto(app, casos_del_proyecto(app, anio_del_plan(plan)))
                informe['avisos'] += informe['sin_a_con']['avisos']
                con.Activate()
                esc_con = app.GetActiveScenario()
                if esc_con is not None:
                    fallos_con = (escribir_reparto(arriba, res.arriba, con_manual)
                                  + escribir_reparto(abajo, res.abajo, con_manual))
                    for obj in apagar.values():
                        obj.outserv = 1
                    centrales_apartadas = apartar_centrales_del_conversor(app, feeder, informe['central'])  # 021:RF-93
                    if centrales_apartadas:
                        informe['avisos'].append(f"«Con proyecto»: {', '.join(centrales_apartadas)} desactivadas; la central es "
                                                 f"el generador {informe['central'].get('generador')} del operador.")
                    gen = generador_de_la_central(app, informe['central'].get('generador'))     # 021:RF-92
                    if gen is not None:
                        gen.pgini = objetivo.generacion_kw / 1000.0
                        gen.qgini = objetivo.generacion_kvar / 1000.0
                    else:
                        informe['avisos'].append(aviso_sin_central(informe['central']))
                    esc_con.Save()
                    informe['escenarios'].append({'escenario': esc_con.loc_name,
                                                  'cargas': len(cargas) - len(con_manual),
                                                  'fallos': fallos_con})
                    informe['fallos'] = informe.get('fallos', []) + fallos_con
                sin.Activate()
    finally:
        guardar_lo_escrito(plan['project'], {feeder: {s: o for s, o in cargas.items() if s not in con_manual}})  # 083:RF-27
        cerrar_diario(plan['project'], [feeder])                                                             # 083:RF-35
        if sin is not None and remedios.originales and informe.get('cuadrado'):
            informe['ajustes_del_flujo_conservados'] = remedios.aplicados()
        else:
            restituidos = remedios.restituir()
            if restituidos:
                informe['ajustes_restituidos'] = restituidos
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    return informe, (0 if informe.get('cuadrado') and not informe.get('fallos') else 2)


def _factor_minimo_sin_converger(historial, clave: str | None = None) -> float | None:
    """El menor factor de las escaladas con el que el flujo no convergió antes del primero
    que sí, o ``None`` si convergió sin remedios. En el ajuste de un proyecto el historial
    lleva un factor por alimentador (021:RF-55): ``clave`` dice cuál; NA293 + NA295
    (2026-10-17) acabó en un ``TypeError`` comparando los diccionarios."""
    menor = None
    for paso in historial or []:
        if paso.get('converge'):
            return menor
        a = paso.get('a')
        if isinstance(a, dict):
            a = a.get(clave)
        if a is not None and (menor is None or a < menor):
            menor = a
    return menor


def aviso_consumo_fisico(validacion: dict, historial=None, sobre=None,
                         clave: str | None = None) -> str | None:
    """El aviso de 015:RF-49 a RF-51 para el operador, o ``None`` si todas consumen bien.

    Con el ``historial`` del cuadre y las fijas ``sobre`` su transformador (RF-59) dice
    además por qué hizo falta el ajuste del flujo. En PA297 (2026-10-16) el aviso culpaba a
    ``iopt_lev`` y no al modelo: sin él no convergía ni con las escaladas al 0,5 % de su
    kVA, porque SE30940 recibía los 3800 kW de su cliente sobre un transformador de
    400 kVA (955 %); lo que hay que corregir en DIgSILENT es ese transformador o el cruce.
    """
    fallo = next((f for f in validacion.get('fallos') or []
                  if f.get('tipo') == 'CONSUMO_DISTINTO_DE_LO_ESCRITO'), None)
    if fallo is None:
        return None
    fijas = [c for c in fallo['cargas'] if c['clase'] == 'FIJA']
    partes = [f"{fallo['cantidad']} cargas no consumen en el flujo lo que tienen escrito"]
    if fijas:
        escrita = sum(c['p_escrita_kw'] for c in fijas)
        consumida = sum(c['p_consumida_kw'] for c in fijas)
        peor = fijas[0]
        tension = '' if peor['u_pu'] is None else f" a {peor['u_pu']:.3f} pu"
        partes.append(f'{len(fijas)} fijas: {escrita:,.1f} kW escritos, {consumida:,.1f} kW '
                      f"consumidos (la que más, {peor['sed']}: {peor['p_escrita_kw']:,.1f} → "
                      f"{peor['p_consumida_kw']:,.1f} kW{tension})")
    if fallo.get('causa_probable'):
        partes.append('causa probable: ' + fallo['causa_probable'])
    minimo = _factor_minimo_sin_converger(historial, clave)
    if fallo.get('causa_probable') and minimo is not None:
        partes.append(f'sin ese ajuste el flujo no converge ni con las escaladas al '
                      f'{minimo:.1%} de su kVA, así que lo impiden las fijas')
    if sobre:
        lista = ', '.join(f"{s['sed']} {s['kva_carga']:,.0f} kVA en {s['kva']:,.0f} kVA "
                          f"({s['carga_pct']:.0f} %)" for s in sobre[:5])
        partes.append(f'{len(sobre)} SED {plural(len(sobre), "fija pide", "fijas piden")} más que su transformador ({lista}): '
                      'corrija en «Sin proyecto» su transformador o el cruce del cliente '
                      'con su SED y vuelva a calibrar (015:RF-59)')
    return ('VALIDACION_FISICA: ' + '; '.join(partes)
            + '. La calibración no es válida y las cargas vuelven a como estaban.')


def aviso_casi_cero(validacion: dict | None) -> str | None:
    """El aviso de las escaladas casi en cero de un alimentador, con sus SED y su causa (015:RF-71), o ``None``."""
    casi = ((validacion or {}).get('participacion') or {}).get('casi_cero')
    return casi['aviso'] if casi else None


def _avisar_casi_cero(informe: dict, validacion: dict | None) -> None:
    """015:RF-71: el aviso en el informe del alimentador, una vez, y el recuento para la web."""
    aviso = aviso_casi_cero(validacion)
    if aviso:
        informe['escaladas_casi_cero'] = validacion['participacion']['casi_cero']
        if aviso not in informe.setdefault('avisos', []):
            informe['avisos'].append(aviso)
            print(f'  {aviso}', flush=True)


def _leer_huella_caso_base(app, anio: int | None) -> dict | None:
    """La huella del «Caso base»: sus cargas y su flujo (081:RF-33), sin escribir (081:RF-13).

    Con el caso activo de antes al volver. Las cargas son las del caso, no las de los alimentadores
    calibrados: lo que comparte la red puede cambiar en cualquiera.
    """
    from collections import Counter

    base = caso_del_sistema(app, 'base', anio)
    if base is None:
        return None
    activo = app.GetActiveStudyCase()
    base.Activate()
    try:
        rc = app.GetFromStudyCase('ComLdf').Execute()
        objetos = list(app.GetCalcRelevantObjects('*.ElmLod') or [])
        veces = Counter(o.loc_name for o in objetos)
        filas, kw = [], 0.0
        for obj in objetos:
            p_kw, q_kvar = potencia(obj)
            filas.append({'nombre': obj.GetFullName() if veces[obj.loc_name] > 1 else obj.loc_name,
                          'p_kw': p_kw, 'q_kvar': q_kvar, 'escala': factor_de_escala(obj),
                          'en_servicio': not int(getattr(obj, 'outserv', 0) or 0)})
            consumo = _num(obj, 'm:Psum:bus1') if not rc else None
            kw = None if consumo is None or kw is None else kw + 1000.0 * consumo
        return huella_de_caso(filas, {'converge': not rc, 'return_code': int(rc or 0), 'kw': kw})
    finally:
        if activo is not None:
            activo.Activate()


def _huella_antes(app, estado: dict, anio: int | None) -> None:
    """La huella antes de escribir nada de la calibración (086:RF-14), una sola vez: con bancos el proyecto se
    recorre dos veces, y tomarla en la segunda taparía lo que hubiera cambiado la primera.

    Tras fijar la consigna: el «Caso base» la lleva a propósito (063:RF-29) y no es un cambio que avisar.
    Vigila, no decide: si no se puede leer, se dice y se calibra.
    """
    if 'huella_antes' in estado:
        return
    estado['huella_anio'] = anio
    try:
        estado['huella_antes'] = _leer_huella_caso_base(app, anio)
    except Exception as exc:  # noqa: BLE001 - la huella no puede parar la calibración
        estado['huella_antes'] = None
        estado['huella_aviso'] = f'{type(exc).__name__}: {exc}'


def _huella_despues(app, estado: dict, informe: dict) -> None:
    """Pone ``caso_base_huella`` en el informe: la guarda de 081 lee ahí y nadie la escribía (086:RF-14).

    Una por proyecto, en el primer informe: lleva todas sus cargas. También tras una calibración que
    falla, que es cuando el «Caso base» dejó de converger (docs/regresiones).
    """
    if 'huella_antes' not in estado:                       # al simular, o si no se llegó a escribir nada
        return
    antes, aviso = estado['huella_antes'], estado.get('huella_aviso')
    if antes is not None:
        try:
            despues = _leer_huella_caso_base(app, estado.get('huella_anio'))
            if despues is not None:
                informe['caso_base_huella'] = {'antes': antes, 'despues': despues}
        except Exception as exc:  # noqa: BLE001 - lo calibrado queda: se dice que no se pudo comparar
            aviso = f'{type(exc).__name__}: {exc}'
    if 'caso_base_huella' not in informe:
        informe.setdefault('avisos', []).append(
            'No se pudo tomar la huella del «Caso base»: no se comprobó que la calibración lo dejara igual'
            + (f' ({aviso}).' if aviso else ' (no se encontró el caso).'))


def ejecutar(app, plan: dict, *, simular: bool = False, cancelado=lambda: False) -> tuple[dict, int]:
    """Simula o aplica el ajuste. Devuelve (informe, código de salida)."""
    estado = {'apartadas': []}
    try:
        informe, rc = _ejecutar(app, plan, simular=simular, cancelado=cancelado, estado=estado)
    finally:
        _devolver_cargas_nuevas(app, estado)
    anotar_kva_de_la_fuente(informe, plan.get('kva_entrada') or {})         # 015:RF-75
    _huella_despues(app, estado, informe)                               # 086:RF-14
    cambios = cambios_en_la_red(informe)                                # 020:RF-60
    if cambios:
        informe['cambios_en_la_red'] = cambios
    return informe, rc


def _preparar_alimentador(app, plan: dict, informe: dict, *, alims, feeder: str,
                          simular: bool, cancelado) -> dict | tuple[dict, int]:
    """Lo de un alimentador antes del cuadre: sus cargas, las fijas, las desconectadas, los
    cambios manuales y el reparto inicial (o ``central``, para el de zonas).

    La comparten el ajuste de un alimentador (:func:`_ejecutar`) y el de todos los de un
    proyecto a la vez (:func:`ejecutar_proyecto`, 021:RF-54). Devuelve ``(informe,
    código)`` si el alimentador no se puede calibrar.
    """
    from convertersmartgrid.dominio.ajuste_cabecera import (AjusteError, Fija, Objetivo, fijas_de,
                                                           medidas_que_no_caben, reparto_inicial, sed_desconectadas)
    from convertersmartgrid.aplicacion.demanda_medida import clave_codigo

    cargas, ambiguas = cargas_sed(alims, feeder)
    poblacion_nativa = dict(getattr(cargas_sed, 'last_audit', {}) or {
        'algoritmo': 'SELECCION_NATIVA_DEL_ALIMENTADOR',
        'cargas_activas_unicas': len(cargas), 'nombres_ambiguos': len(ambiguas),
    })
    if not cargas and not ambiguas:
        # 022:RF-114: sin ninguna carga en la red (Pisco, SI114: 127 m de línea y ninguna SED) no hay nada que repartir;
        # se dice, sin contarlo como un fallo de la calibración.
        from convertersmartgrid.dominio.ajuste_cabecera import solo_red
        hecho = solo_red(feeder, plan.get('objetivo') or {})
        aviso = hecho.pop('aviso')
        return {**informe, **hecho, 'objetivo': plan.get('objetivo'), 'avisos': [*informe['avisos'], aviso]}, 0
    # 020:RF-16 a RF-24: los transformadores nuevos que marcó el operador, antes de leer
    # los kVA, para que la calibración ya cuente con ellos (RF-25).
    if plan.get('transformadores') and not simular:
        hecho = implementar_transformadores(app, cargas, plan['transformadores'],
                                            plan.get('project') or '')
        informe['transformadores_implementados'] = hecho
        if hecho.get('error'):
            return {**informe, 'error': hecho['error']}, 2
        for o in hecho['omitidas']:
            informe['avisos'].append(f"{o['sed']}: transformador no cambiado: {o['motivo']}.")
        for o in hecho.get('sin_cambio') or []:                                 # 020:RF-24
            informe['avisos'].append(f"{o['sed']}: ya tiene {o['unidades']} × {o['kva']:g} kVA ({o['tipo']}); "
                                     'no se cambia.')
        informe['avisos'].extend(hecho.get('avisos') or [])                 # 032:RF-12
        if hecho['cambios']:
            informe['avisos'].append(
                f"{cuenta(len(hecho['cambios']), 'transformador nuevo', 'transformadores nuevos')} en «{nombre_caso('sin', anio_del_plan(plan))}», en la "
                'red: ' + '; '.join(
                    f"{h['sed']} {h['antes']['unidades']} × {h['antes']['kva']:,.0f} kVA → "
                    f"{h['despues']['unidades']} × {h['despues']['kva']:g} kVA "
                    f"({h['despues']['tipo']})" for h in hecho['cambios']) + '.')
        if cancelado():
            # 020:RF-27: lo escrito queda; la calibración no llegó a correr.
            informe['cancelado'] = True
            informe['avisos'].append('Cancelado después de cambiar los transformadores: quedan '
                                     'en la red y falta calibrar.')
            return informe, 0
    # RF-26: la SED cuyos clientes desmarcó todos el operador sale del reparto y su carga
    # queda fuera de servicio en el escenario; repartirle por kVA sería volver a cargarla.
    apagar, desconectadas, avisos_desc = {}, [], []
    por_clave = {clave_codigo(s): s for s in cargas}
    for sed, nis in sed_desconectadas(plan.get('desconectados') or [],
                                      plan.get('clientes') or []).items():
        nombre = por_clave.get(clave_codigo(sed))
        if nombre is None:
            avisos_desc.append(f'{sed} (clientes desmarcados {", ".join(nis)}) no está en '
                               f'{feeder}: no hay carga que desconectar.')
            continue
        apagar[nombre] = cargas.pop(nombre)
        desconectadas.append({'sed': nombre, 'clientes': nis})
    kva, kva_origen = kva_por_sed(cargas, plan.get('kva_entrada') or {})
    objetivo = Objetivo(**plan['objetivo'])
    # Las SED de los clientes se emparejan con las cargas por su código: las fijas toman
    # el nombre de la carga de DIgSILENT.
    # 015:RF-53, RF-54, RF-56: las fijas, con el EA/ERI de la tabla cruzada; las escaladas,
    # con el factor del perfil si lo hay (Empresa A, 0,98) y si no con el del archivo.
    fp_cargas = plan.get('factor_potencia_cargas')
    fp_min_fijas = plan.get('factor_potencia_minimo_fijas')
    informe['factor_potencia_cargas'] = {
        # 091:RF-28: SE20066 (TM192) quedó en FP 0,15 con su registro, y el texto decía «a 0,98» (004:RF-66).
        'fijas': ('su registro del instante de la máxima, con su FP; sin registro, el cociente EA/ERI del mes'
                  + (f', llevado a {fp_min_fijas:.2f} por su banco propio si baja de ese mínimo' if fp_min_fijas else '')),
        'escaladas': fp_cargas or Objetivo(**plan['objetivo']).fp,
        'escaladas_origen': 'perfil de empresa' if fp_cargas else 'máxima de cabecera',
        # 015:RF-44: la P base de cada escalada, su potencia instalada por ese factor.
        'escaladas_reparto': 'potencia instalada (kVA) de cada SED'}
    fijas_libro = fijas_de(plan.get('clientes') or [], objetivo, fp_min_fijas)
    # 015:RF-62, RF-63: los clientes compensados por su banco propio, dichos uno a uno.
    compensadas = [{'sed': f.sed, 'cliente': d['cliente'], 'p_kw': d['p_kw'],
                    **d['compensado']}
                   for f in fijas_libro.values() for d in f.derivaciones if d.get('compensado')]
    if compensadas:
        informe['fijas_compensadas'] = compensadas
        informe['avisos'].append(
            f'{cuenta(len(compensadas), "cliente fijo", "clientes fijos")} con FP por debajo de {fp_min_fijas:.2f} en su '
            f'EA/ERI {plural(len(compensadas), "se escribe", "se escriben")} a {fp_min_fijas:.2f}, como compensados por su banco propio: '
            + '; '.join(f"{c['sed']} FP {c['fp_ea_eri']:.3f} → {c['fp_escrito']:.3f} "
                        f"(Q {c['q_ea_eri_kvar']:,.1f} → {c['q_escrita_kvar']:,.1f} kvar)"
                        for c in compensadas) + '.')
    # 041:RF-9: la SED con su demanda medida en «3.1 Demandas en bloque» entra fija, como las
    # de la tabla cruzada, con la medida de la SED entera; no se escala ni entra al sorteo.
    medidas = []
    ceden = medidas_que_no_caben(objetivo.kw, {k: f.kw for k, f in fijas_libro.items()}, plan.get('sed_medidas') or [])
    if ceden:                                                                      # 004:RF-161
        informe['sed_medidas_escaladas'] = ceden
        informe['avisos'].append(
            f'{feeder}: sus clientes fijos y sus SED medidas piden más que su cabecera ({objetivo.kw:,.1f} kW); '
            f'{cuenta(len(ceden), "SED", "SED")} sin dato a la hora de la máxima (van con el máximo de otro mes) se '
            'reparten con las escaladas: ' + ', '.join(ceden) + '.')
    if plan.get('version_medidas'):
        informe['version_medidas'] = plan['version_medidas']                        # 118:RF-84
    for d in plan.get('sed_medidas') or []:
        if str(d['sed']) in ceden:
            continue
        clave = clave_codigo(str(d['sed']))
        antes = fijas_libro.get(clave)
        fijas_libro[clave] = Fija(str(d['sed']), float(d['kw']), float(d['kvar']), avisos=[
            'demanda medida de la SED en «3.1 Demandas en bloque»'
            + (f'; reemplaza la de sus clientes ({antes.kw:,.1f} kW)' if antes else '') + '.'])
        medidas.append({'sed': d['sed'], 'kw': float(d['kw']), 'kvar': float(d['kvar']),
                        'reemplaza_clientes': antes is not None})
    if medidas:
        informe['sed_medidas'] = medidas
        informe['avisos'].append(f'{len(medidas)} SED con su demanda medida en «3.1 Demandas en '
                                 'bloque» quedan fijas a escala 1.')
    # 014:RF-10 a RF-12: una demanda cambiada a mano entra fija con su valor y no se
    # sobrescribe; gana sobre el cliente importante de la misma SED.
    # 083:RF-35: lo que dejó escrito una orden interrumpida no es del operador: se recalibra.
    a_medias, cortadas = cargas_dejadas_a_medias(plan.get('project') or '', feeder, cargas)
    a_cero: list[dict] = []
    manuales, ultimo = cambios_manuales(cargas, plan.get('ultima_calibracion'), lo_escrito(plan.get('project') or ''),
                                        a_medias=cortadas, a_cero=a_cero)
    if a_cero:
        informe['cargas_a_cero_recalibradas'] = a_cero                             # 014:RF-35
        informe['avisos'].append(
            f'{cuenta(len(a_cero), "carga", "cargas")} de {feeder} en servicio '
            + plural(len(a_cero), 'estaba', 'estaban') + ' a cero y la calibración anterior '
            + plural(len(a_cero), 'la dejó', 'las dejó') + ' con demanda: no es un cambio a mano y se recalibra: '
            + '; '.join(f"{m['sed']} (antes {m['ajuste']['kw']:,.1f} kW)" for m in a_cero[:30])
            + (f' y {len(a_cero) - 30} más' if len(a_cero) > 30 else '') + '.')
    if a_medias:
        informe['cargas_de_una_orden_cortada'] = a_medias
        informe['avisos'].append(
            f'{cuenta(len(a_medias), "carga", "cargas")} de {feeder} '
            + plural(len(a_medias), 'la dejó', 'las dejó') + f' a medias {orden_cortada(plan.get("project") or "", cortadas)}: '
            + plural(len(a_medias), 'no es un cambio a mano y se recalibra.', 'no son cambios a mano y se recalibran.'))
    if 'manuales_de_la_primera' in plan:
        # 021:RF-64: en la segunda pasada, solo los que ya eran a mano en la primera; los
        # demás difieren porque la primera escribió su reparto.
        de_la_primera = set(plan['manuales_de_la_primera'])
        manuales = [m for m in manuales if m['sed'] in de_la_primera]
    # 039:RF-29: la SED cuyo cliente el operador marcó «a su máxima» va con esa máxima: la marca es posterior y explícita, y
    # gana al cambio a mano (014:RF-10). PA217 (27-11): SE30940 escrita a mano en 3,8 MW para corregir una liberación.
    marcadas = {clave_codigo(x['sed']) for x in plan.get('fijas_a_su_maxima') or [] if x.get('sed')}
    reemplazados = [m for m in manuales if clave_codigo(m['sed']) in marcadas]
    if reemplazados:
        manuales = [m for m in manuales if m not in reemplazados]
        informe['manuales_reemplazados'] = reemplazados
        informe['avisos'].append(
            f"{', '.join(m['sed'] for m in reemplazados)}: el cambio a mano ("
            + ', '.join(f"{m['manual']['kw']:,.1f} kW" for m in reemplazados)
            + ') se reemplaza por la máxima de su cliente marcado «a su máxima» en la tabla cruzada.')
    if plan.get('recalibracion'):
        manuales, con_medicion, de_reparto = manuales_de_la_recalibracion(manuales, [*fijas_libro, *ceden],
                                                                                cargas)  # 014:RF-36
        if con_medicion or de_reparto:
            informe['manuales_recalibrados'] = {'con_medicion': con_medicion, 'de_reparto': de_reparto}
            informe['avisos'].append(
                f'{cuenta(len(con_medicion), "carga", "cargas")} con medición nueva y '
                f'{cuenta(len(de_reparto), "carga", "cargas")} movidas con un mismo factor difieren de {ultimo}: no son '
                'cambios a mano y se recalibran.')
    for m in manuales:
        fijas_libro[clave_codigo(m['sed'])] = Fija(
            m['sed'], m['manual']['kw'], m['manual']['kvar'],
            avisos=['cambio manual: se conserva su demanda.'])
    if manuales:
        informe['cargas_manuales'] = manuales
        informe['avisos'].append(
            f'{cuenta(len(manuales), "carga", "cargas")} con la demanda cambiada a mano respecto de {ultimo}: '
            + plural(len(manuales), 'queda fija con su valor y no se sobrescribe: ',
                     'quedan fijas con su valor y no se sobrescriben: ') + '; '.join(
                f"{m['sed']} {m['manual']['kw']:.1f} kW (el ajuste dejó "
                f"{m['ajuste']['kw']:.1f} kW)" for m in manuales[:50]))
    comun = dict(cargas=cargas, ambiguas=ambiguas, poblacion_nativa=poblacion_nativa,
                 apagar=apagar, desconectadas=desconectadas, avisos_desc=avisos_desc, kva=kva,
                 kva_origen=kva_origen, objetivo=objetivo, fp_cargas=fp_cargas,
                 fijas_libro=fijas_libro, manuales=manuales)
    fijas = {s: f for f in fijas_libro.values() for s in cargas
             if clave_codigo(s) == clave_codigo(f.sed)}
    # 015:RF-73, 006:RF-47: el dato de cada fija, antes de cambiar ningún transformador y de ningún flujo.
    # 039:RF-25 (enmienda de 015:RF-73 y 006:RF-47, usuario, 21-11-2026): una fija imposible ya no para el alimentador.
    # La web ya buscó la causa (039:RF-24) y corrigió lo que tenía explicación; la que queda se libera (su SED va con
    # las escaladas por su potencia instalada) y el alimentador se calibra con el resto, con la hipótesis en el informe.
    plaus = plausibilidad_del_plan(plan, objetivo, cargas,                       # 095:RF-4
                                   kva_para_reparto(kva, kva_origen, plan.get('kva_entrada') or {}), fijas, fp_cargas)
    informe['plausibilidad_fijas'] = plaus
    comun['plausibilidad'] = plaus
    if plaus['estado']:
        informe['fijas_a_revisar'] = plaus
        informe['avisos'].append(plaus['texto'])
        liberadas = {clave_codigo(s) for s in plaus.get('liberadas') or []}
        if liberadas:
            informe['fijas_liberadas'] = [
                {'sed': x['sed'], 'clientes': x['clientes'], 'p_kw': x['p_kw'],
                 'motivos': [m['codigo'] for m in x['motivos']],
                 'diagnostico': [m['diagnostico'] for m in x['motivos'] if m.get('diagnostico')]}
                for x in plaus['fijas'] if clave_codigo(x['sed']) in liberadas]
            for k in [k for k, f in fijas_libro.items() if clave_codigo(f.sed) in liberadas]:
                del fijas_libro[k]
            fijas = {s: f for s, f in fijas.items() if clave_codigo(s) not in liberadas}
    # 015:RF-59: un cliente que pide más que el transformador de su SED, nombrado; 118:RF-77: el de su SED, no el grupo.
    sobre = fijas_sobre_su_transformador(fijas, kva)
    # 020:RF-6 a RF-12: la propuesta de transformadores nuevos, con las fichas del perfil
    # que manda la web en el plan; se validan aquí con la misma lectura que el perfil.
    fichas, motivo_fichas = fichas_del_plan(plan)
    informe['fichas_transformador_sed'] = (
        {'umbral_carga_pct': fichas['umbral_carga_pct'],
         'normas': [t['norma'] for t in fichas['tablas']], 'avisos': fichas['avisos']}
        if fichas else {'falta': motivo_fichas or 'el perfil de empresa no trae tablas de '
                        'fichas de transformadores (calibracion.transformadores_sed)'})
    if sobre:
        proponer_transformadores(sobre, cargas, fichas, motivo_fichas, plausibilidad=plaus, medidas=claves_medidas(plan))
    if (sobre and plan.get('transformadores_automaticos') and not simular
            and not plan.get('transformadores') and not sin_cambios_fisicos(plan)):      # 101:RF-21
        # 083:RF-31: los transformadores de la ficha en esta misma pasada, antes de calibrar. PRUEBA_007
        # (2026-11-06): con SE20497 (1 429 kW en 160 kVA) la calibración fallaba siempre la primera vez
        # y se repetía entera tras cambiarlo (083:RF-8).
        cambios = [{'sed': x['sed'], 'transformador': x['transformadores'][0]['transformador'],
                    'propuesta': x['propuesta']} for x in sobre
                   if (x.get('propuesta') or {}).get('kva') and len(x.get('transformadores') or []) == 1]
        if cambios:
            hecho = implementar_transformadores(app, cargas, cambios, plan.get('project') or '')
            informe['transformadores_implementados'] = hecho
            if hecho.get('error'):
                return {**informe, 'error': hecho['error']}, 2
            informe['avisos'].extend(hecho.get('avisos') or [])
            if hecho['cambios']:
                informe['avisos'].append(
                    f"{cuenta(len(hecho['cambios']), 'transformador', 'transformadores')} de la ficha "
                    f"{plural(len(hecho['cambios']), 'puesto', 'puestos')} antes de calibrar, en la misma "
                    'pasada: ' + ', '.join(h['sed'] for h in hecho['cambios']) + '.')
                kva, kva_origen = kva_por_sed(cargas, plan.get('kva_entrada') or {})
                comun.update(kva=kva, kva_origen=kva_origen)
                sobre = fijas_sobre_su_transformador(fijas, kva)
                if sobre:
                    proponer_transformadores(sobre, cargas, fichas, motivo_fichas, plausibilidad=plaus,
                                             medidas=claves_medidas(plan))
    if sobre:
        informe['fijas_sobre_su_transformador'] = sobre
        informe['avisos'].append(
            f'{len(sobre)} SED {plural(len(sobre), "fija", "fijas")} con más demanda que su potencia instalada; revise el '
            'cruce del cliente con su SED o el transformador: ' + '; '.join(
                f"{x['sed']} ({', '.join(x['clientes']) or 'cambio manual'}) "
                f"{x['kva_carga']:,.0f} kVA en {x['kva']:,.0f} kVA ({x['carga_pct']:,.0f} %)"
                for x in sobre))
    # 015:RF-76: la escalada sin tensión por una maniobra abierta no entra al reparto: queda en 0 kW, como sin kVA.
    sin_servicio = [] if simular else escaladas_sin_servicio(app, cargas, fijas)
    if sin_servicio:
        for s in sin_servicio:
            kva[s], kva_origen[s] = None, 'sin servicio'
        comun.update(kva=kva, kva_origen=kva_origen)
        informe['escaladas_sin_servicio'] = sin_servicio
        informe['avisos'].append(
            f'{cuenta(len(sin_servicio), "SED escalada", "SED escaladas")} sin tensión por la red (una maniobra '
            f'abierta la deja sin camino a la fuente) {plural(len(sin_servicio), "queda", "quedan")} en 0 kW y fuera '
            'del reparto: ' + ', '.join(sin_servicio[:20]) + '.')
    if plan.get('central'):
        # Spec 021: una central en el troncal; se calibra por zonas (RF-35 a RF-45). Las fijas
        # sobre su transformador se miran antes, también con central: en NA295 (2026-10-17)
        # SE50293 pedía 1 392 kW en 125 kVA, el flujo no convergía y no se avisaba (020:RF-1).
        return {**comun, 'central': True, 'fijas': fijas, 'sobre': sobre}
    try:
        reparto = reparto_inicial(objetivo, fijas_libro,                        # 095:RF-4: kVA de la fuente
                                  {s: potencia(o) for s, o in cargas.items()},
                                  kva_para_reparto(kva, kva_origen, plan.get('kva_entrada') or {}),
                                  fp=fp_cargas, kwh=plan.get('kwh_entrada'))    # 015:RF-74, 118:RF-77
    except AjusteError as exc:
        return {**informe, 'error': str(exc), 'ambiguas': ambiguas}, 2
    if (reparto.causa or {}).get('estado') == 'NO_CALIBRABLE':
        # 006:RF-46: sin escaladas con kVA no hay qué repartir; no se escribe nada y las fijas no se escalan.
        return {**informe, 'error': reparto.causa['texto'], 'no_calibrable': reparto.causa,
                'ambiguas': ambiguas, 'avisos': informe['avisos'] + reparto.avisos}, 2
    antes = {s: potencia_efectiva(o) for s, o in cargas.items()}
    antes_nativo = _foto_cargas_nativas(cargas)
    antes_apagar = {s: int(getattr(o, 'outserv', 0) or 0) for s, o in apagar.items()}
    desde_entrada = sorted(s for s, o in kva_origen.items() if o == 'entrada')
    if desde_entrada:
        informe['avisos'].append(f'{len(desde_entrada)} SED sin transformador con potencia en '
                                 'DIgSILENT: su kVA sale de la entrada original: '
                                 + ', '.join(desde_entrada[:50]))
    informe.update(objetivo=plan['objetivo'], tolerancia=plan.get('tolerancia', 0.01),
                   omitidas=reparto.omitidas, ambiguas=ambiguas,
                   todo_escala=reparto.todo_escala, solo_kw=reparto.solo_kw,
                   desconectadas=desconectadas)
    informe['avisos'] += avisos_desc + reparto.avisos
    # 038:RF-9: una fija cuya SED no está en el alimentador en DIgSILENT se dice en los avisos, no solo en «omitidas»:
    # su kW lo llevan las escaladas hasta que se actualice el alimentador o se inserte la SED.
    for o in reparto.omitidas or []:
        if isinstance(o, dict) and o.get('motivo') == 'no está en el alimentador del proyecto':
            informe['avisos'].append(f"Fija en {o.get('sed')} ({o.get('clientes') or 'sin clientes'}): su SED no está en "
                                     f"{plan.get('feeder')} en DIgSILENT; no entra en la calibración. Actualice el "
                                     'alimentador o dé las coordenadas de la SED para insertarla.')
    # 095:RF-4: el informe dice de dónde sale el kVA con que se repartió cada SED (la fuente, si se conoce).
    fuente = kva_de_la_fuente(cargas, plan.get('kva_entrada') or {})
    comun['kva_origen'] = {s: 'entrada' if fuente.get(s) and o != 'sin servicio' else o for s, o in kva_origen.items()}
    agrandadas = sorted(s for s, k in kva.items() if k and fuente.get(s) and k > 1.5 * fuente[s])
    if agrandadas:
        informe['avisos'].append(
            f"{cuenta(len(agrandadas), 'SED tiene', 'SED tienen')} en DIgSILENT más de 1,5 veces el kVA de la fuente "
            f"({', '.join(agrandadas[:20])}{'…' if len(agrandadas) > 20 else ''}): se reparte por el de la fuente "
            'y no por el de DIgSILENT; si los agrandó una calibración anterior, recalibre partiendo de los transformadores '
            'del archivo.')
    # 015:RF-77: PN106 (27-11) llevaba de media 2 410 kW con 3 725 kVA de SED en la fuente (65 %), y medía 2,5 veces lo
    # que facturan sus clientes; sus vecinos de la misma SET, del 25 al 33 %. Falta carga en la red convertida o el
    # medidor incluye otra red (una transferencia cerrada en campo): se dice, sin parar.
    media = plan.get('promedio_kw')
    instalado = sum(v for v in kva_para_reparto(kva, kva_origen, plan.get('kva_entrada') or {}).values() if v)
    if media and instalado and float(media) > UTILIZACION_MEDIA_MAX * instalado:
        informe['carga_de_mas'] = {'media_kw': float(media), 'kva_instalado': instalado,
                                   'utilizacion': float(media) / instalado}
        informe['avisos'].append(
            f"{feeder}: su cabecera lleva de media {float(media):,.0f} kW, el {100 * float(media) / instalado:,.0f} % de "
            f"los {instalado:,.0f} kVA de sus SED: falta carga en la red convertida (clientes de media tensión) o el "
            'medidor incluye otra red (una transferencia cerrada en campo). Las escaladas quedarán sobrecargadas.')
    return {**comun, 'central': False, 'reparto': reparto, 'fijas': fijas, 'sobre': sobre,
            'antes': antes, 'antes_nativo': antes_nativo, 'antes_apagar': antes_apagar}


def avisos_de_la_medida(plan: dict) -> list[str]:
    """022:RF-120: los avisos de la medida del alimentador que trae el plan (la potencia de su barra, 022:RF-113).

    El 05-12, en un sistema real, los alimentadores sin potencia propia se calibraban con la de su barra y el informe de
    la calibración no lo decía: solo quedaba en el Registro del trabajo que buscó la máxima.
    """
    return [str(a) for a in plan.get('avisos_de_la_medida') or []]


def _ejecutar(app, plan: dict, *, simular: bool, cancelado, estado: dict) -> tuple[dict, int]:
    from convertersmartgrid.dominio.ajuste_cabecera import (
        MAX_FLUJOS,
        cuadrado_kvar,
        cuadrar,
        kvar_difference,
    )

    feeder = plan['feeder']
    # 022:RF-120: la medida de su barra (RF-113) va en el informe desde el principio, también si falla.
    informe = {'project': plan['project'], 'feeder': feeder,
               'modo': 'simular' if simular else 'aplicar', 'avisos': avisos_de_la_medida(plan), 'cancelado': False}
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return {**informe, 'error': proyecto_ausente(plan['project'], plan.get('folder'))}, 2   # 100:RF-17
    alims = Alimentadores(app, proyecto, [feeder])
    elm = alims.elm.get(feeder)
    if elm is None or getattr(elm, 'obj_id', None) is None:
        return {**informe, 'error': f'{feeder} no tiene ElmFeeder con cabecera en el proyecto: '
                                    'no se puede medir lo que entra por ella.'}, 2
    # 015:RF-16, RF-17: se calibra en «Sin proyecto», la copia del «Caso base»
    # verificado; si aún no existe se crea, y sin «Caso base» verificado no se calibra.
    # Al simular no se crea nada: se lee en el caso activo.
    inicial = app.GetActiveStudyCase()
    # 025:RF-14, RF-18: con ``anio_casos``, en «Sin proyecto <año>» y solo en sus casos.
    anio = anio_del_plan(plan)
    sin = caso_del_sistema(app, 'sin', anio)
    if sin is None and not simular:
        pedido = {'project': plan['project'], 'folder': plan.get('folder'), 'feeders': [feeder],
                  'anio_casos': anio}
        if 'caso_base_sin_verificar' in plan:
            pedido['caso_base_sin_verificar'] = plan['caso_base_sin_verificar']
        preparado, rc = preparar_sin(app, pedido)
        if rc:
            return {**informe, 'error': preparado.get('error')}, 2
        informe['casos_preparados'] = preparado.get('casos')
        sin = caso_del_sistema(app, 'sin', anio)
        inicial = app.GetActiveStudyCase()
    if sin is not None:
        sin.Activate()
        informe['caso'] = nombre_caso('sin', anio)
        if not simular:
            _etapas_al_dia(app, [informe])
    informe['unidades'] = unidades_del_proyecto(app)                    # 035:RF-14, RF-16
    if error_de_unidades(informe['unidades']) and not simular:
        return {**informe, 'error': error_de_unidades(informe['unidades'])}, 2
    con = caso_del_sistema(app, 'con', anio)
    # 083:RF-29, RF-36: antes de leer los generadores y los bancos; con ellas apagadas por una orden cortada no se ven.
    encendidas = variaciones_del_conversor_activas(app, plan['project'], sin, con)
    if encendidas:
        informe['variaciones_encendidas'] = encendidas
    if not simular:
        fases_ntp = etapas_del_conversor_con_la_red(app, plan['project'])              # 022:RF-130, RF-131
        if fases_ntp['cambios'] or fases_ntp['omitidas']:
            informe['sed_ntp_fases'] = fases_ntp
            informe['avisos'].append(_aviso_fases_ntp(fases_ntp))
    if not plan.get('central'):
        # 028:RF-18: un generador del operador sin central declarada se calibra tal como está.
        from convertersmartgrid.aplicacion.escaneo import CLASES_GENERADOR, origen_de

        propios = [g for c in CLASES_GENERADOR for g in alims.objetos(feeder, c)
                   if not int(getattr(g, 'outserv', 0) or 0) and origen_de(g.loc_name)['origen'] == 'operador']
        if propios:
            informe['generadores_del_operador'] = [
                {'generador': g.loc_name, 'p_kw': 1000.0 * float(getattr(g, 'pgini', 0.0) or 0.0)} for g in propios]
            informe['avisos'].append(
                f"{feeder}: se calibra con {', '.join(g.loc_name for g in propios)} tal como está en la red; "
                'la cabecera medida es la demanda menos su generación.')
    escenario = app.GetActiveScenario()
    if escenario is None and not simular:
        # Sin escenario, lo escrito iría a la red que comparten los casos y cambiaría el
        # «Caso base» (015:RF-19).
        return {**informe, 'error': f"«{nombre_caso('sin', anio)}» no tiene escenario de "
                                    'operación: la calibración se graba en él.'}, 2
    apartadas = _apartar_cargas_nuevas(app, estado)
    if apartadas:
        informe['cargas_nuevas_apartadas'] = apartadas
        informe['avisos'].append('Cargas nuevas fuera del ajuste mientras se mide (vuelven al '
                                 'terminar): ' + ', '.join(apartadas))
    tension = tension_del_plan(plan)                                    # 021:RF-61, RF-79
    if tension and not simular:
        # 063:RF-29: también el «Caso base» (usuario, 2026-11-01: «en caso base, caso con cargas y
        # caso con proyecto, fuente a 1,02 p.u.»). 086:RF-88: también «Cargas nuevas», que desde la 025:RF-79 solo se
        # rehace al insertar una carga: PA297 (2026-11-12) se quedó a 1,025 p.u. con la fuente ya en 1,0278.
        consigna = consigna_por_fuente({feeder: tension}, {feeder: _clave_de_cabecera(elm)})
        informe['consigna_fuente'] = fijar_consigna_de_la_fuente(
            app, consigna, [sin, con, caso_del_sistema(app, 'base', anio), caso_cargas_nuevas(app, anio)])
        informe['tension_fuente'] = {**tension, 'texto': origen_de_la_tension(tension)}     # 021:RF-83
        informe['avisos'] += list(consigna.avisos)
        escenario = app.GetActiveScenario()
    if not simular:
        _huella_antes(app, estado, anio)                               # 086:RF-14
        escenario = app.GetActiveScenario()
        # 032:RF-14: los conductores con su ficha antes del primer flujo.
        _conductores_con_ficha(app, plan, [feeder], alims, [informe])
    p = _preparar_alimentador(app, plan, informe, alims=alims, feeder=feeder,
                              simular=simular, cancelado=cancelado)
    if isinstance(p, tuple):
        return p
    if not simular:
        _catalogo_en_con(app, sin, con, [informe])                     # 032:RF-27
    if p['central']:
        return _ejecutar_con_central(
            app, plan, informe, alims=alims, elm=elm, feeder=feeder, cargas=p['cargas'],
            kva=p['kva'], kva_origen=p['kva_origen'], fijas_libro=p['fijas_libro'],
            fp_cargas=p['fp_cargas'], apagar=p['apagar'], manuales=p['manuales'],
            ambiguas=p['ambiguas'], sin=sin, con=con, inicial=inicial, escenario=escenario,
            simular=simular, cancelado=cancelado)
    (cargas, ambiguas, poblacion_nativa, apagar, kva, kva_origen, objetivo, fp_cargas,
     manuales, reparto, fijas, sobre, antes, antes_nativo, antes_apagar) = (
        p[k] for k in ('cargas', 'ambiguas', 'poblacion_nativa', 'apagar', 'kva', 'kva_origen',
                       'objetivo', 'fp_cargas', 'manuales', 'reparto', 'fijas', 'sobre',
                       'antes', 'antes_nativo', 'antes_apagar'))

    if simular:
        informe['bancos'] = bancos_instalados(alims, feeder)
        informe['sed'] = _por_sed(reparto, cargas, kva_origen, antes, fijas)
        informe['totales_sin_perdidas'] = dict(zip(('kw', 'kvar'), reparto.totales()))
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
        return informe, 0
    # 015:RF-26: la calibración ya no crea ni apaga variaciones. Las de ajustes de antes de
    # la spec 015 que sigan activas no se tocan (014:RF-3); se dicen.
    viejos = sorted(v.loc_name for v in (app.GetActiveNetworkVariations() or [])
                    if v.loc_name.startswith('Ajuste_'))
    if viejos:
        informe['variaciones_de_ajustes_previos'] = viejos
        informe['avisos'].append('Ajustes de antes de la spec 015 activos en «Sin proyecto» '
                                 '(no se tocan; la calibración va al escenario): '
                                 + ', '.join(viejos))
    # 015:RF-66: los bancos existentes, a su máxima capacidad antes de medir; en una recalibración o en un proyecto
    # existente, como estén (101:RF-21, RF-23): sus escalones y su servicio son del operador.
    al_maximo = [] if sin_cambios_fisicos(plan) else bancos_a_su_maxima_capacidad(alims, feeder)
    if al_maximo:
        informe['bancos_puestos_a_maxima'] = al_maximo
        informe['avisos'].append(
            'Bancos existentes puestos a su máxima capacidad (todos los escalones, en '
            'servicio): ' + ', '.join(c['banco'] for c in al_maximo) + '.')
    # 035:RF-22, RF-24: la primera calibración solo cuadra la P; la recalibración, P y Q, con
    # bancos o sin ellos, salvo si escalan todas (las fijas cambiarían su Q, 035:RF-6).
    con_bancos = bancos_en_servicio(alims, feeder)
    recal = int(plan.get('recalibracion') or 0)
    con_q = recal > 0 and not reparto.todo_escala
    informe['bancos_en_servicio'] = con_bancos
    informe['tipo_ajuste'] = {'tipo': 'RECALIBRACION' if recal else 'CALIBRACION', 'numero': recal,
                              'cuadra': 'P_Y_Q' if con_q else 'P'}
    informe['criterio_fijas'] = plan.get('criterio_fijas')                      # 039:RF-6
    informe['fijas_a_su_maxima'] = plan.get('fijas_a_su_maxima') or []          # 039:RF-18
    informe['a_su_maxima_marcados'] = plan.get('a_su_maxima_marcados') or []    # 028:RF-47, su huella
    # Idempotencia nativa: antes de escribir una carga se demuestra si el estado efectivo
    # ya contiene el mismo reparto y cuadre.
    medida_previa = medir_cabecera(app, elm)
    validacion_previa, reparto_nativo = validar_cargas_nativas(
        cargas, reparto, medida_previa, objetivo, float(informe['tolerancia']),
        ambiguas=ambiguas, apagar=apagar, ajustes_flujo=ajustes_del_flujo(app),
        fp_escaladas=None if reparto.todo_escala else (fp_cargas or objetivo.fp),
    )
    if (con_q and validacion_previa['correcta']
            and not cuadrado_kvar(medida_previa.kvar, objetivo)):
        # 035:RF-13: el reparto de kW ya estaba, pero no la Q medida: se vuelve a cuadrar.
        validacion_previa['correcta'] = False
        validacion_previa['fallos'].append({'tipo': 'Q_CABECERA_SIN_CUADRAR',
                                            'cabecera_kvar': medida_previa.kvar,
                                            'objetivo_kvar': objetivo.kvar})
    informe['validacion_previa_nativa'] = validacion_previa
    if validacion_previa['correcta'] and reparto_nativo is not None:
        fotos = _foto_cargas_nativas(cargas)
        # Las pérdidas salen del mismo consumo efectivo con que se validó, no de
        # ``reparto_nativo.totales()`` (la ``plini`` escrita): en CA191 reabierto, con
        # NO_REDISTRIBUIR, el informe daba -846 kW de pérdidas mientras el flujo aplicado
        # sobre el mismo estado daba +499,8 kW.
        efectivo = validacion_previa.get('consumo_cargas_efectivo') or {}
        p_cargas, q_cargas = reparto_nativo.totales()
        if efectivo.get('kw') is not None:
            p_cargas, q_cargas = efectivo['kw'], efectivo.get('kvar')
        e_kw = ((medida_previa.kw - objetivo.kw) / abs(objetivo.kw)
                if objetivo.kw else medida_previa.kw - objetivo.kw)
        e_kvar = ((medida_previa.kvar - objetivo.kvar) /
                  (abs(objetivo.kvar) if objetivo.kvar else abs(objetivo.kw) or 1.0)
                  if medida_previa.kvar is not None else None)
        q_audit = kvar_difference(medida_previa, objetivo, float(informe['tolerancia']))
        informe.update(
            decision_carga_nativa={
                'status': 'YA_CARGADO_VALIDADO', 'accion': 'NO_REDISTRIBUIR',
                'bloquea': False, 'origen': 'ESTADO_EFECTIVO',
            },
            cuadrado=True, status=q_audit['status'], kvar_no_bloqueante=q_audit,
            cabecera={'kw': medida_previa.kw, 'kvar': medida_previa.kvar},
            medicion_cabecera=detalle_cabecera(elm), flujos=1, fallos=[],
            bancos=bancos_instalados(alims, feeder),
            historial=[{'flujo': 1, 'origen': 'RELECTURA_PREVIA',
                        'converge': True, 'kw': medida_previa.kw,
                        'kvar': medida_previa.kvar}],
            perdidas={'kw': medida_previa.kw - p_cargas,
                      'kvar': (medida_previa.kvar - q_cargas
                               if medida_previa.kvar is not None and q_cargas is not None
                               else None)},
            consumo_cargas_efectivo=(dict(efectivo) if efectivo.get('kw') is not None
                                     else None),
            perdidas_de=efectivo.get('origen') or 'ENTRADAS_NOMINALES',
            desvio={'kw': e_kw, 'kvar': e_kvar},
            criterio_cuadre='KW_ONLY', reparto_solo_kw=reparto_nativo.solo_kw,
            sed=_por_sed(reparto_nativo, cargas, kva_origen, antes, fijas),
            escenario=escenario.loc_name,
            relectura_cargas_nativas={
                'status': 'VERIFICADO_PERSISTENCIA', 'antes': fotos, 'despues': fotos,
                'cantidad': len(fotos), 'poblacion': poblacion_nativa,
            },
        )
        # 014:RF-4: aunque «Sin proyecto» ya esté calibrado, «Con proyecto» tiene que tener
        # la misma demanda; en CA191 (2026-10-15) consumía 3861 kW frente a 5264.
        if con is not None:
            informe['con_proyecto'] = sincronizar_con_proyecto(
                app, con, sin, cargas, reparto_nativo,
                {m['sed'] for m in manuales}, apagar)
            if informe['con_proyecto']['corregidas']:
                informe['avisos'].append(
                    f"«Con proyecto» no tenía la demanda de «Sin proyecto» en "
                    f"{cuenta(informe['con_proyecto']['corregidas'], 'carga', 'cargas')}: se le escribió "
                    '.')
            # 014:RF-31 a RF-34: y lo demás hecho en «Sin proyecto», como los bancos a su
            # máxima capacidad (015:RF-66) o uno creado a mano.
            informe['sin_a_con'] = sin_a_con_proyecto(app, casos_del_proyecto(app, anio_del_plan(plan)))
            informe['avisos'] += informe['sin_a_con']['avisos']
        # 025:RF-88: «Cargas nuevas» con la misma demanda calibrada, sin tocar sus cargas nuevas ni sus obras.
        nuevas = caso_cargas_nuevas(app, anio_del_plan(plan))
        if nuevas is not None:
            informe['cargas_nuevas'] = sincronizar_con_proyecto(
                app, nuevas, sin, cargas, reparto_nativo, {m['sed'] for m in manuales}, apagar)
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
        return informe, 0 if not ((informe.get('con_proyecto') or {}).get('fallos')
                                  or (informe.get('cargas_nuevas') or {}).get('fallos')) else 2
    informe['decision_carga_nativa'] = {
        'status': 'REQUIERE_DISTRIBUCION', 'accion': 'DISTRIBUIR_Y_CUADRAR',
        'bloquea': False,
    }
    heredados = heredados_en_los_casos(app, sin, con)                  # 083:RF-26
    if heredados:
        informe['ajustes_heredados_a_cero'] = heredados
    remedios = Remedios(app)
    fallos: list[dict] = []
    fallos_desc: list[dict] = []
    fallo_validacion_nativa = False
    con_manual = {m['sed'] for m in manuales}
    informe['escenario'] = escenario.loc_name
    abrir_diario(plan['project'], {feeder: {s: o for s, o in cargas.items() if s not in con_manual}})  # 083:RF-35
    try:
        # RF-18, RF-19 de la 011 y 015:RF-37: fija o escalable. DIgSILENT guarda la marca en
        # la red que comparten los casos, no en el escenario (sonda T1 de la 015); el
        # «Caso base» la ve, pero conserva su demanda porque en él no se calibra.
        with _centrales_apagadas(app):                                  # 015:RF-37
            for sed in reparto.demandas:
                cargas[sed].i_scale = 1 if sed in reparto.base else 0
        _decir_marcas(informe, asegurar_marcas(app, {s: cargas[s] for s in reparto.demandas if s in cargas},
                                               reparto.base, escenario))
        # RF-26: en el escenario, como la demanda.
        for sed, obj in apagar.items():
            try:
                obj.outserv = 1
            except Exception as exc:  # noqa: BLE001 - una SED no tumba el ajuste
                fallos_desc.append({'sed': sed, 'error': f'{type(exc).__name__}: {exc}'})

        def flujo(rep):
            fallos.clear()
            # 014:RF-11: la demanda manual no se escribe.
            fallos.extend(escribir_reparto(cargas, rep, con_manual))
            medida = medir_cabecera(app, elm)
            if medida.converge:
                carga_kw, carga_kvar = consumo_nativo(cargas)
                if carga_kw is not None and carga_kvar is not None:
                    medida = replace(
                        medida, carga_kw=carga_kw, carga_kvar=carga_kvar,
                    )
            return medida

        # 083:RF-1, RF-9, RF-13: lo mismo con un solo alimentador.
        para_muestras: dict = {}
        factor_inicial = reparto.a                                      # 086:RF-124: el de antes del oráculo
        de_uno, informe['oraculo_arranque'] = _arranque_del_oraculo(
            app, alims, {feeder: {'central': False, 'cargas': cargas}}, {feeder: reparto}, {feeder: objetivo}, (),
            float(plan.get('tolerancia', 0.01)), para_muestras)
        if not informe['oraculo_arranque'].get('arranque'):
            de_uno = _desde_la_ultima_calibracion(de_uno, {feeder: plan})
        de_uno = _desde_la_retoma(de_uno, {feeder: plan})                                         # 028:RF-51
        reparto = de_uno[feeder]
        res = cuadrar(reparto, objetivo, flujo,
                      tolerancia=float(plan.get('tolerancia', 0.01)),
                      max_flujos=int(plan.get('max_flujos') or MAX_FLUJOS),
                      remedio=remedios.aplicar, cancelado=cancelado,
                      progreso=lambda n, m, t: print(f'  {t}'), con_q=con_q,
                      fp_minimo_escaladas=plan.get('factor_potencia_minimo_escaladas'),
                      factor_inicial=factor_inicial)
        informe['cuadre_metodos'] = {**res.metodos, 'fijas_sospechosas': res.fijas_sospechosas}  # 083:RF-13
        if res.imposible:
            informe['imposible'] = res.imposible                                             # 086:RF-124
        if res.dedicado:
            # 039:RF-38: vale con sus fijas a escala 1, sus pérdidas y la tolerancia de medida; se valida con ese margen.
            informe['dedicado'] = res.dedicado
            informe['avisos'].append(res.dedicado['texto'])
        from convertersmartgrid.dominio.ajuste_cabecera import fijas_corregidas

        if res.reparto is not None and fijas_corregidas(reparto, res.reparto):              # 083:RF-30
            informe['fijas_corregidas'] = fijas_corregidas(reparto, res.reparto)
            informe['avisos'].append(f'{feeder}: las fijas y sus pérdidas pasan de la medida de cabecera; se bajan: '
                                     + ', '.join(f"{c['sed']} {c['antes_kw']:,.1f} a {c['despues_kw']:,.1f} kW"
                                                 for c in informe['fijas_corregidas']) + '.')
        if res.reparto is not None:
            informe['factor_escala'] = res.reparto.a                  # 083:RF-9
        if res.cuadrado and res.reparto is not None and not res.cancelado:
            prob, motivo = preparar_probabilistico(plan, res.reparto)          # 041
            if motivo:
                informe['avisos'].append(motivo)
            if prob is not None:
                print(f'Reparto probabilístico de {feeder}: {prob.n} repartos, {prob.fuente}.',
                      flush=True)
                res, informe['probabilistico'] = probabilistico_de_un_alimentador(
                    res, objetivo, flujo,
                    lambda r: lectura_probabilistica(alims, feeder, cargas, r,
                                                     plan.get('banda_tension')),
                    prob, tolerancia=float(plan.get('tolerancia', 0.01)),
                    max_flujos=int(plan.get('max_flujos') or MAX_FLUJOS),
                    remedio=remedios.aplicar, cancelado=cancelado, con_q=con_q,
                    fp_minimo=plan.get('factor_potencia_minimo_escaladas'),
                    oraculo=para_muestras.get('flujo') if informe['oraculo_arranque'].get('cuadrado')
                    else oraculo_para_muestras(para_muestras.get('flujo'), {feeder: res.reparto}),     # 083:RF-23
                    feeder=feeder, banda=plan.get('banda_tension'), tope=tope_de_muestras(plan))
                if informe['probabilistico'].get('aviso'):
                    informe['avisos'].append(informe['probabilistico']['aviso'])
        e_kw, e_kvar = res.errores()
        p_kw, p_kvar = res.perdidas()
        informe.update(
            cuadrado=res.cuadrado, motivo=res.motivo or None, cancelado=res.cancelado,
            flujos=res.flujos, remedios=res.remedios, historial=res.historial,
            cabecera=({'kw': res.medida.kw, 'kvar': res.medida.kvar}
                      if res.medida is not None and res.medida.converge else None),
            # «desvio» y no «error»: la web toma «error» por un fallo y mostraba un ajuste
            # que sí cuadró (SI293, −0,14 % y −0,41 %) como error con este diccionario.
            perdidas={'kw': p_kw, 'kvar': p_kvar}, desvio={'kw': e_kw, 'kvar': e_kvar},
            consumo_cargas_efectivo=(
                {'kw': res.medida.carga_kw, 'kvar': res.medida.carga_kvar}
                if res.medida is not None and res.medida.carga_kw is not None else None),
            perdidas_de=('RESULTADOS_CARGAS_NATIVAS'
                         if res.medida is not None and res.medida.carga_kw is not None
                         else 'ENTRADAS_NOMINALES'),
            criterio_cuadre='KW_Y_KVAR' if con_q else 'KW_ONLY', solo_kw=not con_q,
            reparto_solo_kw=(res.reparto.solo_kw if res.reparto is not None else
                             reparto.solo_kw),
            fallos=fallos_desc + list(fallos),
        )
        informe['medicion_cabecera'] = detalle_cabecera(elm)
        # 015:RF-60: los bancos instalados, con lo que entregan en el último flujo.
        informe['bancos'] = bancos_instalados(alims, feeder)
        informe['avisos'] += [a for a in res.avisos if a not in informe['avisos']]
        if res.cuadrado and res.medida is not None:
            q_audit = kvar_difference(res.medida, objetivo, float(informe['tolerancia']))
            informe['status'] = q_audit['status']
            informe['kvar_no_bloqueante'] = q_audit
            if q_audit['status'] == 'AVISO_KVAR':
                native = q_audit['red_nativa_kvar']
                difference = q_audit['diferencia_kvar']
                detail = ('sin lectura de kVAR' if native is None else
                          f'{native:,.2f} kVAR frente a {objetivo.kvar:,.2f} kVAR '
                          f'(diferencia {difference:+,.2f} kVAR)')
                if not con_q:
                    informe['avisos'].append(
                        'AVISO_KVAR: ajuste aceptado por kW; la red nativa DIgSILENT resulta '
                        f'{detail}. La diferencia reactiva se informa y no bloquea la conversión, '
                        'el ajuste ni los estudios.')
            if con_q:
                # 035:RF-11: la Q también, con los bancos como están.
                informe['cuadre_q'], aviso_q = informe_de_la_q(
                    res.reparto, res.medida, objetivo, res.q_estado, informe['bancos'], res.q_extremo)
                informe['status'] = 'OK' if res.q_estado == 'CUADRADA' else 'AVISO_KVAR'
                informe['cuadrado_q'] = res.q_estado == 'CUADRADA'                 # 091:RF-24
                if aviso_q:
                    informe['avisos'].append(aviso_q)
            revision = (revision_de_bancos(feeder, res.medida, objetivo, con_q, res.q_estado)
                        if recal else None)
            if revision:                                                # 035:RF-20
                informe['revision_bancos'] = revision
                informe['avisos'].append(revision['aviso'])
        else:
            informe['status'] = ('NO_CONVERGE' if res.medida is None or
                                  not res.medida.converge else 'VIOLACION_FISICA')
        if res.reparto is not None and res.medida is not None:
            validacion_posterior, _reparto_verificado = validar_cargas_nativas(
                cargas, res.reparto, res.medida, objetivo,
                float((res.dedicado or {}).get('tolerancia') or informe['tolerancia']),      # 039:RF-38
                ambiguas=ambiguas, apagar=apagar, ajustes_flujo=ajustes_del_flujo(app),
                # 035:RF-12: con la Q cuadrada, el FP que resultó para las escaladas.
                fp_escaladas=(None if res.reparto.todo_escala else res.reparto.fp_escaladas()
                              if con_q else (fp_cargas or objetivo.fp)),
                manuales=con_manual, dedicado=bool(res.dedicado),                # 039:RF-40
                fijas_coincidentes=plan.get('criterio_fijas') == 'coincidente',  # 039:RF-41
            )
            informe['validacion_posterior_nativa'] = validacion_posterior
            _avisar_casi_cero(informe, validacion_posterior)                 # 015:RF-71
            if not simular:
                perfil_de_tension(app, alims, feeder, informe, plan.get('banda_tension'))   # 094:RF-1, RF-3, RF-10
            if res.cuadrado and not informe['fallos'] and validacion_posterior['correcta']:
                informe['resultado_carga_nativa'] = {
                    'status': 'APLICADO_Y_VALIDADO', 'bloquea': False,
                }
            elif res.cuadrado and not validacion_posterior['correcta']:
                fallo_validacion_nativa = True
                informe['resultado_carga_nativa'] = {
                    'status': 'FALLO_VALIDACION_NATIVA', 'bloquea': True,
                }
                informe['status'] = 'FALLO_VALIDACION_NATIVA'
                informe['cuadrado'] = False
                aviso = aviso_consumo_fisico(validacion_posterior, res.historial,
                                             informe.get('fijas_sobre_su_transformador'))
                if aviso:
                    informe['avisos'].append(aviso)
                    informe['motivo'] = informe.get('motivo') or aviso          # 081:RF-19
                informe['fallos'].extend({
                    'sed': fallo.get('sed'),
                    'error': f"validación nativa: {fallo.get('tipo')}",
                    'detalle': fallo,
                } for fallo in validacion_posterior['fallos'])
                # 015:RF-69: no se revierte: volver a como estaban dejaba las escaladas con la
                # demanda del archivo, cero (SL194 + SM197, 2026-10-28). El reparto que cuadró
                # se queda grabado y la calibración, dicha no válida.
                informe['calibracion_sin_validar'] = True
                informe['avisos'].append(
                    'La calibración no es válida (validación física), pero el reparto que cuadró '
                    'queda grabado: cada SED no fija con su parte.')
        if res.reparto is not None:
            informe['sed'] = _por_sed(res.reparto, cargas, kva_origen, antes, fijas)
            # 032:RF-20: con la demanda que dejó la calibración, fijas y escaladas.
            if res.medida is not None and res.medida.converge:
                informe['sed_sobre_umbral'] = sed_sobre_el_umbral(plan, cargas, kva, fijas, apagar,
                                                                  informe.get('plausibilidad_fijas'))
            despues_nativo = _foto_cargas_nativas(cargas)
            informe['relectura_cargas_nativas'] = {
                'status': ('FALLO_VALIDACION_NATIVA' if fallo_validacion_nativa else
                           'VERIFICADO_PERSISTENCIA' if not informe['fallos'] else
                           'AVISO_RELECTURA'),
                'antes': antes_nativo, 'despues': despues_nativo,
                'cantidad': len(despues_nativo), 'poblacion': poblacion_nativa,
            }
        if any(not h['converge'] for h in res.historial) or not res.cuadrado:
            fallido = next((reparto.con_factores(h['a'], h['b'])
                            for h in res.historial if not h['converge']), None)
            informe['diagnostico'] = diagnostico(alims, feeder, cargas, kva, fallido)
        if res.cancelado:
            informe['avisos'].append('Cancelado: el escenario queda con el último reparto '
                                     'que convergió.')
        if not res.cuadrado:
            informe['avisos'].append(
                f'NO cumple el {informe["tolerancia"]:.1%}: {res.motivo}. El escenario queda '
                'con el último reparto que convergió.')
        if sobre and (fallo_validacion_nativa or not res.cuadrado):
            informe['sobrecarga_causa_probable'] = True
            informe['avisos'].append(aviso_sobrecarga(sobre))
        cambiados = (informe.get('transformadores_implementados') or {}).get('cambios') or []
        if cambiados:
            informe['resultado_transformadores'] = resultado_transformadores(
                cambiados, sobre, fijas, cargas, plan.get('transformadores_sed') or {},
                calibracion_valida=bool(res.cuadrado and not fallo_validacion_nativa),
                validacion=informe.get('validacion_posterior_nativa'),
                remedios=res.remedios, motivo=res.motivo,
                caso=nombre_caso('sin', anio_del_plan(plan)))
            if informe['resultado_transformadores']['status'] != 'VALIDO':
                informe['avisos'].append(informe['resultado_transformadores']['aviso'])
        if res.reparto is not None:
            _devolver_la_transferencia()                                     # 098:RF-6
            escenario.Save()
            informe['escenarios'] = [{'escenario': escenario.loc_name,
                                      'cargas': len(res.reparto.demandas) - len(con_manual),
                                      'fallos': []}]
            if con is not None:
                # 014:RF-4: «Con proyecto» sigue sobre la red calibrada; su escenario es suyo.
                con.Activate()
                esc_con = app.GetActiveScenario()
                if esc_con is not None:
                    fallos_con = escribir_reparto(cargas, res.reparto, con_manual)
                    for _sed, obj in apagar.items():
                        obj.outserv = 1
                    esc_con.Save()
                    informe['escenarios'].append({'escenario': esc_con.loc_name,
                                                  'cargas': len(res.reparto.demandas) - len(con_manual),
                                                  'fallos': fallos_con})
                    informe['fallos'] += fallos_con
                sin.Activate()
    finally:
        guardar_lo_escrito(plan['project'], {feeder: {s: o for s, o in cargas.items() if s not in con_manual}})  # 083:RF-27
        cerrar_diario(plan['project'], [feeder])                                                             # 083:RF-35
        # 015:RF-46: en «Sin proyecto», caso del sistema, los ajustes del flujo que hicieron
        # falta se quedan para que el caso siga convergiendo (CA191 desde cero, 2026-10-14:
        # cuadró con «adaptación automática del modelo» y, restituida, no convergía). Si no
        # cuadró o se revirtió, se restituyen, como en el caso del operador (006:RF-16).
        if (sin is not None and remedios.originales
                and (informe.get('cuadrado') or fallo_validacion_nativa)):
            aplicados = remedios.aplicados()
            informe['ajustes_del_flujo_conservados'] = aplicados
            if con is not None:
                con.Activate()
                remedios.aplicar_en(app.GetFromStudyCase('ComLdf'), aplicados)
            informe['avisos'].append(
                'Ajustes del flujo de carga que se quedan en «Sin proyecto»'
                + (' y «Con proyecto»' if con is not None else '') + ' para que converja: '
                + ', '.join(f'{k}={v}' for k, v in aplicados.items()) + '.')
        else:
            restituidos = remedios.restituir()
            if restituidos:
                informe['ajustes_restituidos'] = restituidos
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    return informe, (0 if informe.get('cuadrado') and not informe.get('fallos') else 2)


#: 101:RF-18: lo que la calibración graba en «SED_NTP_»; cualquier otra clase es del operador.
CLASES_DE_SED_NTP = frozenset({'ElmTr2', 'TypTr2'})


def _transformadores_del_caso(app) -> dict:
    """Nombre completo de cada ``ElmTr2`` del caso activo → (tipo, unidades, kVA)."""
    out = {}
    for tr in app.GetCalcRelevantObjects('*.ElmTr2') or []:
        tipo = tr.typ_id
        unidades = max(1, int(_num(tr, 'ntnum') or 1))
        out[tr.GetFullName()] = (tr, tipo, unidades, (_num(tipo, 'strn') or 0.0) * 1000.0 * unidades if tipo else 0.0)
    return out


def restituir_transformadores_del_caso_base(app, variacion, plan: dict) -> dict:
    """101:RF-18: los transformadores de «Sin proyecto» vuelven a los del «Caso base», grabados en ``SED_NTP_``.

    LL203 (27-11): borrar con ``Delete`` los cambios de transformadores de la etapa no los deshacía (el informe decía «se
    deshicieron 167» y DIgSILENT seguía con 67 895 kVA frente a 5 069 del archivo); sus pérdidas en vacío y su
    magnetización (1 072 kW y 2 069 kvar) dejaban las escaladas en casi cero. Se escribe en la etapa de la variación el
    tipo y las unidades del «Caso base», se vuelve a leer y, si los kVA no coinciden, es un error: no se calibra encima.
    """
    from casos_pf import caso as caso_del_sistema

    avisos: list[str] = []
    inicial = app.GetActiveStudyCase()
    base = caso_del_sistema(app, 'base')
    sin = caso_del_sistema(app, 'sin', anio_del_plan(plan)) or caso_del_sistema(app, 'sin', None)
    if base is None or sin is None:
        return {'restituidos': [], 'kva_antes': 0.0, 'kva_despues': 0.0, 'kva_caso_base': 0.0, 'avisos': avisos,
                'error': 'no hay «Caso base» o «Sin proyecto» para restituir los transformadores'}
    try:
        base.Activate()
        de_base = {n: (tipo, u, kva) for n, (_tr, tipo, u, kva) in _transformadores_del_caso(app).items()}
        sin.Activate()
        ajena = _etapa_ajena(app)
        actuales = _transformadores_del_caso(app)
        kva_antes = sum(x[3] for x in actuales.values())
        variacion_grabando(app, variacion.loc_name, 'sed_ntp')
        restituidos = []
        for n, (tr, tipo, u, _kva) in actuales.items():
            b = de_base.get(n)
            if b is None or (_misma_pf(tipo, b[0]) and u == b[1]):     # por nombre completo, no por envoltorio
                continue
            tr.typ_id, tr.ntnum = b[0], b[1]
            restituidos.append(tr.loc_name)
        aviso = _devolver_grabacion(app, ajena)
        if aviso:
            avisos.append(aviso)
        despues = _transformadores_del_caso(app)
        kva_despues = sum(x[3] for x in despues.values())
        kva_base = sum(x[2] for n, x in de_base.items() if n in despues)
        error = None
        if not math.isclose(kva_despues, kva_base, rel_tol=1e-3):
            error = (f'los transformadores de «{sin.loc_name}» no volvieron a los del «Caso base»: '
                     f'{kva_despues:,.0f} kVA frente a {kva_base:,.0f}; no se calibra encima')
        return {'restituidos': restituidos, 'kva_antes': kva_antes, 'kva_despues': kva_despues,
                'kva_caso_base': kva_base, 'avisos': avisos, 'error': error}
    finally:
        if inicial is not None:
            inicial.Activate()


#: 101:RF-19: veces el kVA del «Caso base» desde las que un transformador de «Sin proyecto» está agrandado.
VECES_AGRANDADO = 1.5
#: 101:RF-19: parte de los transformadores agrandados desde la que es la huella de una calibración con la máxima inflada.
PARTE_AGRANDADA = 0.5


def agrandados_por_una_calibracion_anterior(app, plan: dict) -> dict | None:
    """101:RF-19: si en «Sin proyecto» más de la mitad de los transformadores tiene más de 1,5 veces el kVA del «Caso
    base», los agrandó una calibración con la máxima inflada; devuelve las cifras, o ``None``.

    LL203 (27-11): calibrada con la hoja de cabecera en décimas de kW, quedó con 67 895 kVA frente a 5 069 del archivo
    (167 de 167 SED); recalibrar con la máxima corregida los conservaba y sus pérdidas dejaban las escaladas en cero. Una
    calibración legítima solo agranda las pocas SED sobrecargadas, que la calibración vuelve a dimensionar.
    """
    from casos_pf import caso as caso_del_sistema

    inicial = app.GetActiveStudyCase()
    base = caso_del_sistema(app, 'base')
    sin = caso_del_sistema(app, 'sin', anio_del_plan(plan)) or caso_del_sistema(app, 'sin', None)
    if base is None or sin is None or base is sin:
        return None
    try:
        base.Activate()
        de_base = {n: x[3] for n, x in _transformadores_del_caso(app).items()}
        sin.Activate()
        de_sin = {n: x[3] for n, x in _transformadores_del_caso(app).items()}
    finally:
        if inicial is not None:
            inicial.Activate()
    comunes = [n for n in de_sin if de_base.get(n)]
    agrandados = [n for n in comunes if de_sin[n] > VECES_AGRANDADO * de_base[n]]
    if not comunes or len(agrandados) <= PARTE_AGRANDADA * len(comunes):
        return None
    return {'agrandados': len(agrandados), 'transformadores': len(comunes),
            'kva_sin': sum(de_sin[n] for n in comunes), 'kva_base': sum(de_base[n] for n in comunes)}


def transformadores_de_los_que_no_se_calibran(app, planes: list[dict]) -> dict:
    """101:RF-20: al calibrar solo parte de un proyecto, los alimentadores que no se calibran ponen en cada SED cuya demanda
    escrita supera su potencia instalada el transformador de su ficha.

    Pisco (2026-12-07): al recalibrar solo AL209 y PA217, la restitución devolvió al «Caso base» los 1 303 transformadores
    del proyecto; las fijas de AL108, PA108, PA111, PI103 y SI112 quedaron con su medida sobre 40 a 400 kVA (SE30197, 512 kW
    en 40 kVA, al 985 %) y el flujo solo convergía con la adaptación del modelo. Solo las que pasan del 100 %: las demás
    las dimensiona la calibración de su alimentador. Devuelve lo hecho para el informe.
    """
    from convertersmartgrid.aplicacion.trafos_sed import sed_sobre_umbral

    proyecto = activar_proyecto(app, planes[0]['project'], planes[0].get('folder'))
    calibrados = {p['feeder'] for p in planes}
    otros = sorted({f.loc_name for f in (proyecto.GetContents('*.ElmFeeder', 1) if proyecto else [])} - calibrados)
    sin = caso_del_sistema(app, 'sin', anio_del_plan(planes[0])) or caso_del_sistema(app, 'sin', None)
    if not otros or sin is None:
        return {'alimentadores': otros, 'sed': [], 'cambios': []}
    inicial = app.GetActiveStudyCase()
    try:
        sin.Activate()
        alims = Alimentadores(app, proyecto, otros)
        cargas: dict = {}
        for f in otros:
            cargas.update(cargas_sed(alims, f)[0])
        kva, _origen = kva_por_sed(cargas, {})
        demandas = {s: math.hypot(*potencia_efectiva(o)) for s, o in cargas.items()
                    if not int(getattr(o, 'outserv', 0) or 0)}
        sobre = sed_sobre_umbral(demandas, kva, 100.0)
        for x in sobre:
            # 118:RF-86: una fija va a escala 1; con otra escala es una SED del reparto.
            escala = getattr(cargas[x['sed']], 'scale0', None)
            x['tipo'] = 'escalada' if escala is not None and abs(float(escala) - 1.0) > 1e-6 else 'fija'
        fichas, motivo = fichas_del_plan(planes[0])
        proponer_transformadores(sobre, cargas, fichas, motivo)
        cambios = [{'sed': x['sed'], 'transformador': x['transformadores'][0]['transformador'],
                    'propuesta': x['propuesta']} for x in sobre
                   if (x.get('propuesta') or {}).get('kva') and len(x.get('transformadores') or []) == 1]
        hecho = (implementar_transformadores(app, cargas, cambios, planes[0].get('project') or '') if cambios
                 else {'cambios': [], 'omitidas': [], 'avisos': []})
    finally:
        if inicial is not None:
            inicial.Activate()
    return {'alimentadores': otros, 'sed': sobre, **hecho}


def retirar_transformadores_de_la_calibracion(app, plan: dict) -> dict:
    """101:RF-16: quita la variación ``SED_NTP_`` del conversor de este proyecto: los transformadores vuelven a los del
    archivo y la calibración cambia después solo los que su máxima pida (RF-1 a RF-6).

    LL202 y LL203 (27-11): calibradas con una máxima diez veces mayor (hojas en décimas de kW), quedaron con sus
    transformadores agrandados 2,5 y 25 veces; corregida la máxima, recalibrar los conservaba (020:RF-24). Solo la del
    conversor (su marca o su etapa, :func:`nombre_de_la_propia`), solo de este proyecto (084:RF-24); antes se desactiva en
    cada caso donde está activa. Devuelve lo hecho para el informe.
    """
    from convertersmartgrid.adaptadores.pf_arnes import borrar_en_su_proyecto

    proyecto = app.GetActiveProject()
    avisos: list[str] = []
    nombre = nombre_de_la_propia(app, PREFIJO_SED_NTP, plan.get('project') or '', avisos)
    variacion = variacion_propia(app, nombre)
    if variacion is None:
        return {'retirada': None, 'avisos': avisos}
    # 101:RF-18: lo que el operador grabó con esta etapa activa es suyo (LL203, 27-11: su regulador existente de 5 MW y su
    # barra quedaron dentro de «SED_NTP_»): no se borra la variación; solo se deshacen sus transformadores, y se dice.
    grabado = [o for e in variacion.GetContents('*.IntSstage', 1) or [] for o in e.GetContents('*', 1) or []]
    ajenos = [o for o in grabado if o.GetClassName() not in CLASES_DE_SED_NTP]
    if ajenos:
        conservados = sorted({f'{o.loc_name} ({o.GetClassName()})' for o in ajenos})
        hecho = restituir_transformadores_del_caso_base(app, variacion, plan)
        avisos += hecho.get('avisos') or []
        avisos.append(f"{nombre} tiene cambios que no son de transformadores ({', '.join(conservados[:10])}): se "
                      f"conservan; los transformadores vuelven a los del «Caso base» ({len(hecho['restituidos'])} "
                      f"cambiados; {hecho['kva_antes']:,.0f} → {hecho['kva_despues']:,.0f} kVA). Conviene pasar esos "
                      'cambios a una variación propia.')
        return {'retirada': None, 'transformadores_deshechos': hecho['restituidos'], 'conservados': conservados,
                'variacion': nombre, 'kva_antes': hecho['kva_antes'], 'kva_despues': hecho['kva_despues'],
                'kva_caso_base': hecho['kva_caso_base'], 'avisos': avisos, 'error': hecho.get('error')}
    inicial = app.GetActiveStudyCase()
    casos = []
    try:
        for caso in app.GetProjectFolder('study').GetContents('*.IntCase', 1) or []:
            caso.Activate()
            if any(v.loc_name == variacion.loc_name for v in app.GetActiveNetworkVariations() or []):
                variacion.Deactivate()
                casos.append(caso.loc_name)
    finally:
        if inicial is not None:
            inicial.Activate()
    borrar_en_su_proyecto(variacion, proyecto)
    return {'retirada': nombre, 'casos': casos, 'avisos': avisos}


def bancos_imposibles(bancos_kvar: float, objetivo: dict) -> bool:
    """039:RF-44: los bancos de una calibración anterior no pueden pasar de la potencia medida de su cabecera (kW + |kvar|):
    un banco de la calibración solo cubre lo que falta de Q hasta la medida (021:RF-66)."""
    kw, kvar = abs(float(objetivo.get('kw') or 0.0)), abs(float(objetivo.get('kvar') or 0.0))
    return kw > 0 and bancos_kvar > kw + kvar


def retirar_bancos_de_la_calibracion(app, planes: list[dict]) -> dict:
    """039:RF-44: quita los bancos que puso una calibración anterior (``BC_CAL_<alimentador>_``, 021:RF-66) cuando suman
    más kvar que la potencia medida ahora en su cabecera (:func:`bancos_imposibles`), antes de calibrar.

    LL101 (Nasca, 2026-12-03): calibrado con su medidor diez veces alto, la calibración le puso 45 bancos de 300 kvar
    (13,8 Mvar para 0,6 MW); corregido el medidor (RF-43), la recalibración los conservaba («ya tiene bancos de la
    calibración; no se ponen más», y al recalibrar no se ponen, 035:RF-26) y ningún flujo del sistema convergía («Newton
    algorithm stagnated»). Son del conversor y se calcularon con la medida errónea: se borran con su cubículo, con las
    variaciones apartadas (se crearon en la red, :func:`poner_bancos`), y la calibración decide de nuevo los que falten.
    Solo los de este proyecto (084:RF-24); los del operador no llevan ese prefijo y no se tocan.
    """
    from convertersmartgrid.adaptadores.pf_arnes import borrar_en_su_proyecto

    proyecto = app.GetActiveProject()
    if proyecto is None:
        return {}
    objetivos = {p['feeder']: p.get('objetivo') or {} for p in planes if p.get('feeder')}
    prefijos = {f'BC_CAL_{f}_': f for f in objetivos}
    de: dict[str, list] = {}
    for o in proyecto.GetContents('*.ElmShnt', 1) or []:
        f = next((f for x, f in prefijos.items() if o.loc_name.startswith(x)), None)
        if f is not None:
            de.setdefault(f, []).append(o)
    pedidos = {}
    for f, objs in de.items():
        kvar = 1000.0 * sum(float(getattr(o, 'qcapn', 0.0) or 0.0) * max(1, int(getattr(o, 'ncapa', 1) or 1))
                            for o in objs)
        if bancos_imposibles(kvar, objetivos[f]):
            pedidos[f] = (f"{kvar:,.0f} kvar frente a {float(objetivos[f].get('kw') or 0):,.0f} kW y "
                          f"{float(objetivos[f].get('kvar') or 0):,.0f} kvar medidos")
    avisos: list[str] = []
    bancos = [o for f in pedidos for o in de[f]]
    if not bancos:
        return {}
    ajena = _etapa_ajena(app)
    activas = list(app.GetActiveNetworkVariations() or [])
    for v in activas:
        v.Deactivate()
    retirados: dict[str, list[str]] = {}
    try:
        if app.GetRecordingStage() is not None:
            avisos.append('Una etapa sigue grabando con todas las variaciones apartadas: los bancos de la calibración '
                          'anterior no se retiran, porque el borrado iría a ella y no a la red.')
            bancos = []
        for b in bancos:
            feeder = next(f for x, f in prefijos.items() if b.loc_name.startswith(x))
            cub = getattr(b, 'bus1', None)
            nombre = b.loc_name
            borrar_en_su_proyecto(b, proyecto)
            if cub is not None and getattr(cub, 'loc_name', '').startswith('Cub_BC_CAL_'):
                borrar_en_su_proyecto(cub, proyecto)
            retirados.setdefault(feeder, []).append(nombre)
    finally:
        for v in activas:
            v.Activate()
        aviso = _devolver_grabacion(app, ajena)
    if aviso:
        avisos.append(aviso)
    for f, nombres in retirados.items():
        avisos.append(f"{f}: {cuenta(len(nombres), 'banco', 'bancos')} de una calibración anterior retirados "
                      f'({pedidos[f]}); la calibración decide de nuevo los que falten.')
    return {'retirados': retirados, 'avisos': avisos}


#: 101:RF-26: por debajo de este factor de escala, las escaladas casi no consumen: un flujo que no converge así no es de la
#: demanda sino de la red.
FACTOR_CASI_CERO = 0.01


def falla_sin_demanda(historial: list[dict] | None) -> bool:
    """101:RF-26: si algún flujo del historial, con todos sus factores de escala casi en cero, no convergió.

    Pisco(1) (2026-12-11): el segundo flujo, con las escaladas a ×0,001, tampoco convergía; la causa eran 26 bancos del
    operador retirados (RF-23), no la demanda, y se buscó en las cargas antes de mirar lo físico."""
    for paso in historial or []:
        a = paso.get('a')
        valores = a.values() if isinstance(a, dict) else [a]          # un alimentador solo: el factor, sin diccionario
        factores = [float(v) for v in valores if isinstance(v, (int, float))]
        if paso.get('converge') is False and factores and max(factores) < FACTOR_CASI_CERO:
            return True
    return False


def sin_cambios_fisicos(plan: dict) -> bool:
    """101:RF-21: una recalibración (con calibración anterior en esos casos, 035:RF-21) solo escala demandas: no cambia
    transformadores ni bancos. Solo «Partir de los transformadores del archivo» (RF-16), que lo pide el operador, los
    cambia.

    Usuario (2026-12-07, Pisco): «la recalibración sin tocar lo físico, con la actualización de cargas máximas, pero sí al
    final se debe hacer un diagnóstico para ver si con proyecto no existen problemas o están fuera de los límites de la
    normativa» (el diagnóstico es la 091:RF-40)."""
    # 114:RF-109: el mismo registro de reglas que leen los agentes de obras: ninguno propone obras en una recalibración.
    modo = reglas_conversor.modo_de_trabajo(recalibracion=int(plan.get('recalibracion') or 0) > 0,
                                            transformadores_del_archivo=bool(plan.get('transformadores_del_archivo')),
                                            proyecto_existente=bool(plan.get('solo_demandas')))     # 101:RF-23
    return not reglas_conversor.obras_admitidas(modo)


def ejecutar_proyecto(app, planes: list[dict], *, simular: bool = False,
                      cancelado=lambda: False) -> list[tuple[dict, int]]:
    """El ajuste de los alimentadores de un proyecto, todos a la vez (021:RF-54 a RF-60).

    El usuario, el 2026-10-17, al ir a aplicar NA293 y después NA295: «la calibración se
    debe hacer por proyecto en DIgSILENT; si es un alimentador se hace de ese y dos o más
    se hacen de todas según el proyecto, no de forma independiente». Comparten la red
    (la SET, la central de NA295, los enlaces): cuadrar uno y después otro deja al primero
    con lo que movió el segundo. Con un plan, o al simular (no hay flujos), cada uno como
    siempre (RF-60). Devuelve un ``(informe, código)`` por plan, en su orden.
    """
    if all(p.get('solo_fuera_de_servicio') for p in planes):
        # 022:RF-112: nada que calibrar, solo cabeceras que abrir (Pisco, 2026-12-03: los cinco pendientes sin medición).
        return _solo_fuera_de_servicio(app, planes, simular=simular)
    # 101:RF-21: con todos en recalibración, nada físico: ni bancos nuevos ni restituciones ni transformadores de ficha.
    recalibracion = all(sin_cambios_fisicos(p) for p in planes)
    bancos = any(p.get('completar_bancos') and not sin_cambios_fisicos(p) for p in planes)   # 021:RF-64
    barra = any(p.get('barra_set') for p in planes)                     # 022:RF-41b
    if simular:
        return [ejecutar(app, p, simular=simular, cancelado=cancelado) for p in planes]
    abiertos = _abrir_en_sin_proyecto(app, planes)                      # 022:RF-112
    # 098:RF-3: la transferencia del operador, desactivada mientras se calibra; vuelve a estar en el ``finally``,
    # también si algo revienta o se cancela (098:RF-5). Igual con uno, con todos los del proyecto (021:RF-54) y por SET.
    global _RED_DE_LA_FUENTE
    red = _red_de_la_fuente(app, planes)
    _RED_DE_LA_FUENTE = red
    retirados = None
    agrandados = None
    # 101:RF-23: un proyecto que el conversor no creó (018:RF-25) se recalibra solo en demandas: lo físico es del operador
    # y no se retira nada, tampoco lo que parezca del conversor. Pisco(1) (11-12): su variación ``SED_NTP_`` y sus bancos
    # ``BC_CAL_`` vinieron con la copia y llevaban el trabajo del operador; retirarlos dejó la red sin converger ni con
    # las cargas casi a cero.
    solo_demandas = any(p.get('solo_demandas') for p in planes)
    if not solo_demandas and not recalibracion and not any(p.get('transformadores_del_archivo') for p in planes):   # 101:RF-19, RF-21
        activar_proyecto(app, planes[0]['project'], planes[0].get('folder'))
        agrandados = agrandados_por_una_calibracion_anterior(app, planes[0])
    if not solo_demandas and (agrandados or any(p.get('transformadores_del_archivo') for p in planes)):   # 101:RF-16
        activar_proyecto(app, planes[0]['project'], planes[0].get('folder'))
        retirados = retirar_transformadores_de_la_calibracion(app, planes[0])
        if agrandados:
            retirados['automatico'] = agrandados
            retirados.setdefault('avisos', []).insert(0, (
                f"{agrandados['agrandados']} de {agrandados['transformadores']} transformadores tenían en «Sin "
                f"proyecto» más de {VECES_AGRANDADO:g} veces su kVA del «Caso base» ({agrandados['kva_sin']:,.0f} "
                f"frente a {agrandados['kva_base']:,.0f} kVA): los agrandó una calibración anterior y se parte de los "
                'del archivo.'))
        if retirados.get('error'):                                                  # 101:RF-18
            return [({'project': p.get('project'), 'feeder': p.get('feeder'), 'error': retirados['error'],
                      'transformadores_retirados': retirados, 'avisos': list(retirados.get('avisos') or [])}, 2)
                    for p in planes]
    # 101:RF-20: con la restitución en esta corrida o en una anterior (Pisco, 07-12: la de las 12:53 ya estaba hecha y la
    # siguiente no restituía nada), los que no se calibran no se quedan con SED por encima de su potencia instalada.
    demas = {} if recalibracion else transformadores_de_los_que_no_se_calibran(app, planes)    # 101:RF-21
    if demas.get('error'):
        return [({'project': p.get('project'), 'feeder': p.get('feeder'), 'error': demas['error'],
                  'transformadores_de_los_que_no_se_calibran': demas}, 2) for p in planes]
    avisos_demas = []
    if demas.get('cambios'):
        avisos_demas.append(
            f"{cuenta(len(demas['cambios']), 'transformador', 'transformadores')} de la ficha en los alimentadores que "
            'no se calibran, cuya demanda pasaba de su potencia instalada: '
            + '; '.join(f"{h['sed']} {h['antes']['unidades']} × {h['antes']['kva']:,.0f} kVA → "
                        f"{h['despues']['unidades']} × {h['despues']['kva']:g} kVA" for h in demas['cambios']) + '.')
    sin_propuesta = [x['sed'] for x in demas.get('sed') or [] if not (x.get('propuesta') or {}).get('kva')]
    if sin_propuesta:
        avisos_demas.append('Sin transformador de la ficha (más de uno en la SED o sin ficha), por encima de su potencia '
                            'instalada, en los que no se calibran: ' + ', '.join(sin_propuesta) + '.')
    activar_proyecto(app, planes[0]['project'], planes[0].get('folder'))
    bancos_retirados = (None if recalibracion or solo_demandas                       # 101:RF-21, RF-23
                        else retirar_bancos_de_la_calibracion(app, planes))           # 039:RF-44
    try:
        if len(planes) == 1 and not bancos and not barra:
            resultados = [ejecutar(app, p, simular=simular, cancelado=cancelado) for p in planes]
        else:
            estado = {'apartadas': []}
            try:
                if bancos:
                    resultados = _con_bancos_que_faltan(app, planes, cancelado=cancelado, estado=estado)
                else:
                    resultados = _ejecutar_proyecto(app, planes, cancelado=cancelado, estado=estado)
            finally:
                _devolver_cargas_nuevas(app, estado)
            if resultados:
                _huella_despues(app, estado, resultados[0][0])                  # 086:RF-14
    finally:
        _RED_DE_LA_FUENTE = None
        if red is not None:
            red.restituir()
            if red.inicial is not None and app.GetActiveStudyCase() is not red.inicial:
                red.inicial.Activate()
    if red is not None:
        _anotar_la_transferencia(red, planes, resultados)                  # 098:RF-7
    abiertos = _fuera_los_vacios(app, planes, resultados, abiertos)                 # 022:RF-114
    for i, (inf, _rc) in enumerate(resultados or []):
        if isinstance(inf, dict) and abiertos:                                  # 022:RF-112
            inf.setdefault('avisos', []).extend(abiertos['avisos'])
            inf.update(fuera_de_servicio=abiertos['fuera_de_servicio'], en_servicio=abiertos.get('en_servicio') or {})
        if isinstance(inf, dict) and falla_sin_demanda(inf.get('historial')):    # 101:RF-26
            inf['falla_sin_demanda'] = True
            inf.setdefault('avisos', []).insert(0, (
                'El flujo no converge ni con las escaladas casi a cero: el fallo es de la red (lo físico: bancos, '
                'transformadores, maniobras), no de la demanda; revise qué cambió en lo físico antes de tocar las cargas.'))
        if isinstance(inf, dict) and i < len(planes):
            anotar_kva_de_la_fuente(inf, planes[i].get('kva_entrada') or {})   # 015:RF-75
            if sin_cambios_fisicos(planes[i]):                                  # 101:RF-21
                inf['sin_cambios_fisicos'] = True
                if planes[i].get('solo_demandas'):                              # 101:RF-24: entra en su huella
                    inf['solo_demandas'] = True
                inf.setdefault('avisos', []).append(
                    'Recalibración: solo se escalan las demandas; transformadores y bancos quedan como estaban y lo que '
                    'no cabe va al diagnóstico de «Con proyecto».')
            if demas.get('alimentadores'):                                      # 101:RF-20
                inf['transformadores_de_los_que_no_se_calibran'] = demas
                inf.setdefault('avisos', []).extend(avisos_demas)
            if bancos_retirados:                                                # 039:RF-44
                inf['bancos_retirados'] = bancos_retirados.get('retirados')
                inf.setdefault('avisos', []).extend(bancos_retirados.get('avisos') or [])
            if retirados is not None:                                           # 101:RF-16
                inf['transformadores_retirados'] = retirados
                inf.setdefault('avisos', []).append(
                    f"Transformadores del archivo: se quitó {retirados['retirada']} (activa en "
                    f"{', '.join(retirados.get('casos') or []) or 'ningún caso'}); la calibración cambia solo los que pide "
                    'su máxima.' if retirados.get('retirada') else
                    'Transformadores del archivo: ' + ' '.join(retirados.get('avisos') or [])
                    if retirados.get('transformadores_deshechos') is not None else
                    'Transformadores del archivo: el proyecto no tenía transformadores cambiados por la calibración.')
    return resultados


#: La transferencia del operador desactivada durante la calibración en curso (098:RF-3), o ``None``.
_RED_DE_LA_FUENTE = None


def _red_de_la_fuente(app, planes: list[dict]):
    """098:RF-3, RF-5: en el caso donde se calibra, lo pendiente de una orden anterior restituido y la transferencia del
    operador desactivada. ``None`` sin proyecto ni «Sin proyecto»: la primera calibración lo crea desde el «Caso base»,
    y lo que el operador haga después aún no está."""
    plan = planes[0]
    proyecto = activar_proyecto(app, plan['project'], plan.get('folder'))
    if proyecto is None:
        return None
    anio = anio_del_plan(plan)
    sin = caso_del_sistema(app, 'sin', anio)
    if sin is None:
        return None
    red = transferencia_pf.RedDeLaFuente(app, {**plan, **{k: next((p[k] for p in planes if p.get(k)), None)
                                                          for k in ('tramos_dgs', 'abiertos_dgs', 'dgs_fuente')}})
    red.inicial = app.GetActiveStudyCase()
    try:
        red.restituir_pendientes(casos_del_proyecto(app, anio))
        sin.Activate()
        alims = Alimentadores(app, proyecto, [p['feeder'] for p in planes])
        red.preparar(alims, sin, [p['feeder'] for p in planes])
    except Exception as exc:  # noqa: BLE001 - reconocer la transferencia no impide calibrar (098:RF-8)
        red.restituir()
        red.deshecha = True
        red.avisos.append((None, f'No se pudo desactivar la transferencia del operador ({type(exc).__name__}: {exc}); '
                                 'se calibra con la red como está.'))
    return red


def _devolver_la_transferencia() -> None:
    """098:RF-6: antes de guardar la calibración, otra vez la red del operador. El escenario y lo que pasa a «Con
    proyecto» (014:RF-31) la llevan: con la transferencia desactivada, la copia a «Con proyecto» la habría cortado."""
    if _RED_DE_LA_FUENTE is not None:
        _RED_DE_LA_FUENTE.restituir()


def _anotar_la_transferencia(red, planes: list[dict], resultados) -> None:
    """098:RF-7, RF-4: en el informe de cada alimentador, lo que se desactivó, que se restituyó y su evidencia."""
    datos = red.informe()
    if datos is None:
        return
    for plan, (inf, _rc) in zip(planes, resultados):
        f = plan.get('feeder')
        propias = [z for z in datos['zonas'] if f in (z['desde'], z['hacia'])]
        generales = [texto for afecta, texto in red.avisos if afecta is None]
        if not propias and not generales:
            continue
        inf['transferencias_del_operador'] = {**datos, 'zonas': propias}
        inf.setdefault('avisos', [])
        inf['avisos'] += [texto for afecta, texto in red.avisos if afecta is None or f in afecta]
        if datos['desactivada_mientras_se_calibra'] and any(not z['motivo'] for z in propias):
            inf['avisos'].append('La transferencia del operador vuelve a estar como la dejó en «'
                                 + (getattr(red.caso, 'loc_name', '') or '') + '»'
                                 + (': comprobado elemento por elemento' if datos['restituida']
                                    else ': NO se pudo comprobar, revise ' + ', '.join(
                                        e['nombre'] for e in datos['evidencia'] if not e['ok']))
                                 + '.')
            aviso = transferencia_pf.aviso_de_la_medida(plan)
            if aviso:
                inf['avisos'].append(aviso)


def _deficit(inf: dict, plan: dict) -> tuple[float | None, float | None]:
    """(kVAR de la red, kVAR medido) del alimentador tras un cuadre (021:RF-64)."""
    zonas = inf.get('zonas') or {}
    if plan.get('central'):
        m = (plan['central'] or {}).get('maxima') or {}
        red = (None if zonas.get('arriba_kvar') is None or zonas.get('abajo_kvar') is None
               else zonas['arriba_kvar'] + zonas['abajo_kvar'])
        medido = (None if m.get('arriba_kvar') is None or m.get('abajo_kvar') is None
                  else m['arriba_kvar'] + m['abajo_kvar'])
        return red, medido
    return (inf.get('cabecera') or {}).get('kvar'), (plan.get('objetivo') or {}).get('kvar')


def _q_escrita(inf: dict) -> float | None:
    """La Q escrita a las cargas del alimentador en la pasada (021:RF-70), o None."""
    filas = inf.get('sed') or []
    if not filas:
        return None
    return sum(float((x.get('despues') or {}).get('kvar') or 0.0) for x in filas)


def _cuadro_en_kw(inf: dict, plan: dict) -> bool:
    """Si el alimentador quedó en su objetivo de kW tras la primera pasada (021:RF-64)."""
    tol = float(plan.get('tolerancia', 0.01))
    zonas = inf.get('zonas') or {}
    if plan.get('central'):
        pares = [(zonas.get('arriba_kw'), zonas.get('arriba_objetivo_kw')),
                 (zonas.get('abajo_kw'), zonas.get('abajo_objetivo_kw'))]
        return all(m is not None and o and abs(m - o) <= tol * abs(o) for m, o in pares)
    desvio = (inf.get('desvio') or {}).get('kw')
    return desvio is not None and abs(desvio) <= tol


def barras_para_bancos(red, cabecera: str, n: int, validas: set[str] | None = None) -> list[str]:
    """Las barras de la troncal más cercanas a 2k/(2n+1) de su largo (021:RF-66); una barra
    no se repite. Con ``validas``, solo esas: un banco trifásico no cabe en una barra de menos
    fases (054:RF-10), y los que faltan los pone ``poner_bancos`` en otras (081:RF-68)."""
    from convertersmartgrid.dominio.ajuste_cabecera import distancias_de_bancos
    from convertersmartgrid.dominio.troncal import troncal as troncal_de

    t = troncal_de(red, cabecera)
    tramos = red.por_nombre()
    puntos, d, actual = [], 0.0, cabecera
    for nombre in t.tramos:
        tramo = tramos[nombre]
        actual = tramo.hasta if tramo.desde == actual else tramo.desde
        d += tramo.largo_m
        puntos.append((d, actual))
    out: list[str] = []
    for objetivo in distancias_de_bancos(t.largo_m, n):
        libres = [(abs(x - objetivo), b) for x, b in puntos
                  if b not in out and (validas is None or b in validas)]
        if libres:
            out.append(min(libres)[1])
    return out


def poner_bancos(app, alims, sin, base, con, pedidos: dict[str, tuple[int, float]],
                 avisos: list[str] | None = None) -> list[dict]:
    """Los bancos que faltan, en la troncal de cada alimentador (021:RF-66, RF-67).

    Se crean en la red, con las variaciones activas apartadas, como los transformadores
    (020:RF-17); en servicio en los escenarios de «Sin proyecto» y «Con proyecto» y fuera de
    servicio en el del «Caso base», que sigue como se verificó.
    """
    avisos = [] if avisos is None else avisos
    sin.Activate()
    # Spec 032: también las de los conductores con su ficha y los transformadores de SED, que
    # son del conversor y graban (CA191 desde cero, 2026-10-28: con «Fichas_» activa se
    # negaba). Y las del operador (032:RF-29): sus tramos y ternas a mano dejaban la
    # calibración entera en «tiene variaciones activas o una etapa grabando». Se apartan solo
    # mientras se crean los bancos y vuelven activas, con su etapa grabando.
    ajena = _etapa_ajena(app)
    activas = list(app.GetActiveNetworkVariations() or [])
    for v in activas:
        v.Deactivate()
    creados: list[dict] = []
    objetos = []
    try:
        if app.GetRecordingStage() is not None:
            avisos.append('Una etapa sigue grabando con todas las variaciones apartadas: los '
                          'bancos que faltan no se ponen, porque irían a ella y no a la red.')
            pedidos = {}
        for feeder, (n, kvar) in pedidos.items():
            elm = alims.elm[feeder]
            cab = cabecera_de(elm)
            # 022:RF-148: nunca en la barra de una SED. En Pisco (2026-12-16) la troncal de PA108 y la de AL105 acaban en
            # la barra de media de un cliente, y el último banco quedó allí, dentro de la SED y sin verse en el plano.
            barras = {b.loc_name: b for b in elm.GetObjs('ElmTerm') if not _en_sed(b)}
            trifasicas = {x for x, b in barras.items() if es_trifasica(b)}
            red_alim = leer_red(elm, cab)
            elegidas = barras_para_bancos(red_alim, cab.loc_name, n, trifasicas)
            if len(elegidas) < n:
                # 081:RF-68 (cambia 054:RF-10): sin barra trifásica, los que faltan van con las fases de
                # otra barra de la troncal; antes no se ponían, y la calibración se quedaba sin esos kvar.
                elegidas += barras_para_bancos(red_alim, cab.loc_name, n - len(elegidas), set(barras) - trifasicas)
            if len(elegidas) < n:
                avisos.append(f'{feeder}: su troncal solo tiene {cuenta(len(elegidas), "barra", "barras")} para '
                              f'{cuenta(n, "banco pedido", "bancos pedidos")} de {kvar:g} kvar; una barra no repite banco.')
            for k, nombre in enumerate(elegidas, 1):
                barra = barras[nombre]
                red = barra.GetParent()
                banco = red.CreateObject('ElmShnt', nombre_libre(red, 'ElmShnt', f'BC_CAL_{feeder}_{k}'))
                cub = barra.CreateObject('StaCubic', nombre_pf(f'Cub_{banco.loc_name}'))
                cub.obj_id, cub.obj_bus = banco, 0
                banco.shtype = 2                               # condensador
                banco.ushnm = float(barra.uknom)
                banco.qcapn = kvar / 1000.0
                banco.ncapx = banco.ncapa = 1
                banco.i_cont, banco.iswitch = 0, 0
                fases = fases_de_barra(barra)
                adaptar_banco(banco, fases)
                if fases < 3:
                    avisos.append(f'{feeder}: banco {banco.loc_name} en {nombre}, que no lleva las tres fases y no '
                                  f'quedan barras que las lleven: {cifras_de_banco(kvar, float(barra.uknom), fases)}')
                objetos.append(banco.loc_name)
                creados.append({'feeder': feeder, 'banco': banco.loc_name, 'barra': nombre,
                                'kv': float(barra.uknom), 'kvar': kvar, 'fases': fases})
    finally:
        for v in activas:
            v.Activate()
        aviso = _devolver_grabacion(app, ajena)
    if aviso:
        avisos.append(aviso)
    for caso, fuera in ((base, 1), (sin, 0), (con, 0)):
        if caso is None:
            continue
        caso.Activate()
        for o in app.GetCalcRelevantObjects('*.ElmShnt') or []:
            if o.loc_name in objetos:
                o.outserv = fuera
        escenario = app.GetActiveScenario()
        if escenario is not None:
            escenario.Save()
    sin.Activate()
    return creados


def trasladar_transformadores_de_la_primera(primera: dict, segunda: dict) -> None:
    """101:RF-14: los transformadores que puso la primera pasada (083:RF-31) quedan en el informe que vale.

    La primera pasada mide y no se guarda; los cambia en «Sin proyecto», y la segunda ya ve los nuevos y no tiene nada
    que anotar. CA191 + CHN192 de prueba (2026-11-10): SE20701 quedó con 3 × 630 kVA en «SED_NTP_» y ningún informe lo
    decía; el día anterior, en el proyecto del operador, no se supo quién los había cambiado.
    """
    hecho = primera.get('transformadores_implementados') or {}
    if not hecho.get('cambios') or (segunda.get('transformadores_implementados') or {}).get('cambios'):
        return
    segunda['transformadores_implementados'] = {**hecho, 'pasada': 'primera'}
    segunda.setdefault('avisos', [])
    # El aviso de los transformadores de la ficha puestos en la primera pasada, por su texto (no por una cita); sin
    # «puesto»/«puestos», que concuerda con la cuenta (086:RF-110).
    segunda['avisos'] += [a for a in primera.get('avisos') or []
                          if 'antes de calibrar, en la misma pasada' in a and a not in segunda['avisos']]


def _con_bancos_que_faltan(app, planes: list[dict], *, cancelado, estado: dict) -> list[tuple[dict, int]]:
    """Calibra, pone los bancos que faltan y recalibra, en la misma ejecución (021:RF-64 a RF-68)."""
    from convertersmartgrid.dominio.ajuste_cabecera import bancos_que_faltan, tamano_de_banco
    from convertersmartgrid.aplicacion.escaneo import origen_de

    primera = _ejecutar_proyecto(app, planes, cancelado=cancelado, estado=estado, solo_medir=True)
    # 014:RF-10: los cambios a mano son los que vio la primera pasada. Ella escribe el reparto
    # sin guardarlo, y la segunda, al comparar con la calibración anterior, tomaba lo escrito
    # por la primera como cambios a mano: en SM298 (2026-10-28), 257 escaladas y las 15 fijas
    # de los clientes importantes, todas «a mano», y el scale0 de 0,10214 a 0,10305.
    for plan, (inf, _rc) in zip(planes, primera):
        plan['manuales_de_la_primera'] = [m['sed'] for m in inf.get('cargas_manuales') or []]
    pedidos, avisos = {}, []
    proyecto = activar_proyecto(app, planes[0]['project'], planes[0].get('folder'))
    if proyecto is None:
        # 100:RF-17: el 25-11 el proyecto ya no estaba (lo borró la importación de otra versión del mismo alimentador);
        # la primera pasada lo dijo en su informe y aquí ``Alimentadores(app, None, …)`` reventaba con «'NoneType'
        # object has no attribute 'GetContents'», que era lo único que llegaba a la web.
        motivo = proyecto_ausente(planes[0]['project'], planes[0].get('folder'))
        return [({**inf, 'error': inf.get('error') or motivo}, rc or 2) for inf, rc in primera]
    alims = Alimentadores(app, proyecto, [p['feeder'] for p in planes])
    for plan, (inf, _rc) in zip(planes, primera):
        f = plan['feeder']
        # La etapa adelantada en la primera pasada (035:RF-23) ya no lo está en la segunda:
        # el aviso pasa al informe que vale.
        avisos += [a for a in inf.get('avisos') or []
                   if a.startswith('La etapa de ') and a not in avisos]
        if inf.get('error') or alims.elm.get(f) is None:
            continue
        if int(plan.get('recalibracion') or 0):
            # 035:RF-26: al recalibrar, la Q la cuadran las escaladas con los bancos que ya
            # hay a su máxima capacidad; el usuario: «solo debes escalar las cargas».
            avisos.append(f'{f}: recalibración: la Q se cuadra con el FP de las escaladas; no se '
                          'ponen bancos.')
            continue
        q_escrita = None
        if inf.get('remedios'):
            # RF-70: con remedios del flujo (cargas como impedancia) el kVAR de la red no es
            # el de lo escrito: Chincha (2026-10-18) puso 36 bancos sin converger. La Q que
            # se escribió a las cargas sí lo es, y sin bancos CA191 no converge nunca.
            q_escrita = _q_escrita(inf)
            if q_escrita is None or plan.get('central'):
                avisos.append(f'{f}: la primera pasada necesitó remedios del flujo y no hay Q '
                              'escrita con la que comparar; no se calcula qué bancos faltan.')
                continue
        elif not _cuadro_en_kw(inf, plan):
            # Solo con el kW del alimentador en su objetivo el kVAR de la red dice lo que
            # falta: en NA295 del TXT (2026-10-18) no cuadraba y puso 10 bancos sin sentido.
            avisos.append(f'{f}: no cuadró en kW en la primera pasada; no se calcula qué '
                          'bancos faltan.')
            continue
        # Los del ElmFeeder y los que llevan su nombre: un banco recién creado no está en el
        # alimentador hasta que un flujo recalcula su topología.
        por_nombre = [o for o in app.GetCalcRelevantObjects('*.ElmShnt') or []
                      if o.loc_name.startswith(f'BC_CAL_{f}_')]
        ya = sorted({o.loc_name for o in [*_objetos_banco(alims, f), *por_nombre]
                     if origen_de(o.loc_name)['origen'] == 'conversor'})
        if ya:
            # 028:RF-14: en Nasca (2026-10-28) se acumulaban entre corridas (8 en NA295); lo que
            # ya hay lo cuenta el flujo y lo demás lo decide el operador.
            avisos.append(f"{f}: ya tiene {cuenta(len(ya), 'banco', 'bancos')} de la calibración ({', '.join(ya)}); "
                          'no se ponen más.')
            continue
        q_red, q_medido = _deficit(inf, plan)
        cab = cabecera_de(alims.elm[f])
        kv = float(cab.uknom) if cab is not None else None
        por_tension = {float(k): float(v) for k, v in (plan.get('bancos_kvar_por_tension') or {}).items()}
        tamano = tamano_de_banco(por_tension, kv)
        if tamano is None:
            avisos.append(f'{f}: el perfil no trae tamaño de banco para {kv} kV; no se ponen.')
            continue
        if q_escrita is not None:
            q_red = q_escrita
            avisos.append(f'{f}: sin flujo que converja, los bancos se calculan con la Q escrita '
                          f'de las cargas ({q_escrita:,.0f} kVAR), sin pérdidas.')
        n = bancos_que_faltan(q_red, q_medido, tamano)
        if q_red is None:
            avisos.append(f'{f}: el flujo no convergió en la primera pasada; no se sabe qué falta.')
        elif n:
            pedidos[f] = (n, tamano)
            avisos.append(f'{f}: la red da {q_red:,.0f} kVAR frente a {q_medido:,.0f} medidos: '
                          f'{cuenta(n, "banco", "bancos")} de {tamano:g} kvar.')
        else:
            avisos.append(f'{f}: la red da {q_red:,.0f} kVAR frente a {q_medido:,.0f} medidos: '
                          'no falta ningún banco.')
    creados = []
    if pedidos and not cancelado():
        anio = anio_del_plan(planes[0])                                  # 025:RF-18
        creados = poner_bancos(app, alims, caso_del_sistema(app, 'sin', anio),
                               caso_del_sistema(app, 'base'), caso_del_sistema(app, 'con', anio),
                               pedidos, avisos)
    # RF-68: la calibración que vale, con los bancos y los ajustes del flujo restituidos.
    segunda = _ejecutar_proyecto(app, planes, cancelado=cancelado, estado=estado)
    for plan, (inf, _rc), (previo, _rp) in zip(planes, segunda, primera):
        inf['bancos_nuevos'] = [b for b in creados if b['feeder'] == plan['feeder']]
        trasladar_transformadores_de_la_primera(previo, inf)
        inf['avisos'] = avisos + inf['avisos']
        cambios = cambios_en_la_red(inf)                                  # RF-69
        if cambios:
            inf['cambios_en_la_red'] = cambios
    return segunda


def _nombre_barra_set(set_codigo: str, kv: float) -> str:
    """El nombre de la barra de SET en el DGS unido por SET (``combine.estructurar``)."""
    from convertersmartgrid.dominio.naming import sufijo_tension

    return f"B_{set_codigo.replace(' ', '')}_{sufijo_tension(kv)}"


def _centrales_de_barra(app, preps: dict, informes: dict) -> None:
    """La central medida en una barra de SET, con su P y Q en el registro de la barra (022:RF-44).

    CT_PEDREG en la barra de 10 kV de Pedregal: un generador estático en esa barra, como la
    central de 021:RF-35. Una vez por barra, aunque la compartan varios alimentadores.
    """
    hechas = set()
    terminales = None
    for f, p in preps.items():
        b = p['plan'].get('barra_set') or {}
        centrales = [c for c in b.get('centrales') or [] if c.get('kw') is not None]
        if not centrales or b.get('clave') in hechas:
            continue
        hechas.add(b.get('clave'))
        if terminales is None:
            terminales = {t.loc_name: t for t in (app.GetCalcRelevantObjects('*.ElmTerm') or [])}
        nombre = _nombre_barra_set(b['set'], float(b['kv']))
        barra = None if b.get('suelta') else terminales.get(nombre)
        if barra is None:
            informes[f]['avisos'].append(f"{b['clave']}: la barra {nombre} no está en el proyecto; "
                                         'su central no se pone.')
            continue
        for c in centrales:
            hecho = central_en_sin_proyecto(app, barra, nombre.replace('B_', '', 1),
                                            float(c['kw']), float(c.get('kvar') or 0.0))
            for g in preps:
                if (preps[g]['plan'].get('barra_set') or {}).get('clave') == b['clave']:
                    informes[g].setdefault('centrales_de_barra', []).append(
                        {'medidor': c['medidor'], 'kw': c['kw'], 'kvar': c.get('kvar'), **hecho})


def _barras_frente_a_su_medidor(preps: dict, informes: dict) -> None:
    """Lo que dan las cabeceras de cada barra de SET frente a su medidor (022:RF-41b)."""
    por_barra: dict[str, list[str]] = {}
    for f, p in preps.items():
        b = p['plan'].get('barra_set')
        if b:
            por_barra.setdefault(b['clave'], []).append(f)
    for clave, feeders in por_barra.items():
        b = preps[feeders[0]]['plan']['barra_set']
        cabeceras = [(informes[f].get('cabecera') or {}).get('kw') for f in feeders]
        red = sum(cabeceras) if all(x is not None for x in cabeceras) else None
        central = sum(float(c.get('kw') or 0.0) for c in b.get('centrales') or [])
        fila = {'clave': clave, 'fecha': b.get('fecha'), 'medido_kw': b.get('kw'),
                'alimentadores_en_la_barra': b.get('alimentadores'), 'calibrados': feeders,
                'cabeceras_kw': red, 'central_kw': central or None,
                'desvio': (None if red is None or not b.get('kw') else
                           (red - central - float(b['kw'])) / abs(float(b['kw'])))}
        for f in feeders:
            informes[f]['barra_set'] = fila
            # 022:RF-84: una barra de media sin registro en el instante de su barra de 60 kV
            # no tiene medida con la que comparar.
            if red is not None and b.get('kw') is not None:
                informes[f]['avisos'].append(
                    f"{clave}: las cabeceras de {', '.join(feeders)} dan {red:,.1f} kW"
                    + (f' menos {central:,.1f} kW de su central' if central else '')
                    + f" frente a {float(b['kw']):,.1f} kW del medidor de barra el {b.get('fecha')}"
                    + ('' if set(feeders) >= set(b.get('alimentadores') or []) else
                       ' (no están todos sus alimentadores)') + '.')


def _clave_zona(feeder: str, zona: str) -> str:
    return f'{feeder}|{zona}'


class Cronometro:
    """Los segundos de cada etapa, en el informe y mientras corre (083:RF-21)."""

    def __init__(self) -> None:
        self.inicio = self.ultimo = time.perf_counter()
        self.etapas: dict[str, float] = {}

    def marca(self, etapa: str) -> None:
        ahora = time.perf_counter()
        self.etapas[etapa] = round(self.etapas.get(etapa, 0.0) + ahora - self.ultimo, 2)
        print(f'  tiempo {etapa}: {ahora - self.ultimo:.1f} s (total {ahora - self.inicio:.1f} s)', flush=True)
        destino = os.environ.get('CSG_AJUSTE_TIEMPOS')
        if destino:
            with open(destino, 'a', encoding='utf-8') as f:
                f.write(f'{time.strftime("%H:%M:%S")} {etapa}: {ahora - self.ultimo:.1f} s (total {ahora - self.inicio:.1f} s)\n')
        self.ultimo = ahora


def _desde_la_retoma(repartos: dict, planes: dict) -> dict:
    """028:RF-51: el factor del último flujo bueno de la calibración interrumpida con la misma medida, también sobre el
    arranque del oráculo: es lo que ya midió DIgSILENT (Ica, 2026-12-04, cancelada para que Nasca fuera primero)."""
    salen = dict(repartos)
    for f, plan in planes.items():
        a = (plan.get('retoma') or {}).get('factor_escala')
        if f in salen and isinstance(a, (int, float)) and a > 0 and not getattr(salen[f], 'causa', None):
            salen[f] = salen[f].con_factores(float(a))
            print(f'  {f}: se retoma la calibración interrumpida desde su factor {a:.4g}.', flush=True)
    return salen


def _desde_la_ultima_calibracion(repartos: dict, planes: dict) -> dict:
    """Al recalibrar, el factor de la última calibración de cada alimentador, si lo guardó (083:RF-9)."""
    salen = dict(repartos)
    for f, plan in planes.items():
        a = (plan.get('ultima_calibracion') or {}).get('factor_escala')
        if f in salen and isinstance(a, (int, float)) and a > 0 and not getattr(salen[f], 'causa', None):   # 006:RF-46: el imposible, al mínimo
            salen[f] = salen[f].con_factores(float(a))
    return salen


def guardar_entrada_del_oraculo(grafo, nodos, ramas, trafos, repartos, objetivos) -> Path | None:
    """La entrada del oráculo, para reproducir sin DIgSILENT por qué no converge (083:RF-24).

    Junto a la cola de DIgSILENT (``pf_arnes.ruta_turno``), que este mismo proceso ya escribe: en la carpeta temporal no
    quedaba (Pisco, 2026-11-03) y no lo decía. Se relee al escribir y la ruta va al registro.
    """
    from convertersmartgrid.adaptadores.pf_arnes import ruta_turno

    ruta = ruta_turno().parent / 'oraculo' / 'entrada_oraculo.json'
    try:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps({
            'grafo': grafo, 'nodos': nodos, 'ramas': ramas, 'trafos': trafos,
            # 083:RF-24: con ``origen`` y ``kva``: sin ellos ``Reparto.demandas`` no da ninguna carga y la copia
            # «convergía» vacía (Chincha, 2026-12-04).
            'repartos': {f: {'a': r.a, 'b': r.b, 'base': r.base, 'fijas': r.fijas, 'solo_kw': r.solo_kw,
                             'origen': r.origen, 'kva': r.kva} for f, r in repartos.items()},
            'objetivos': {f: {'kw': o.kw, 'kvar': o.kvar} for f, o in objetivos.items()}}, default=str), encoding='utf-8')
        if not ruta.is_file() or ruta.stat().st_size == 0:
            print(f'  oráculo: su entrada no quedó en {ruta}.', flush=True)
            return None
        print(f'  oráculo: entrada guardada en {ruta}.', flush=True)
        return ruta
    except Exception as exc:  # noqa: BLE001 - guardar ayuda a diagnosticar; no frena la calibración
        print(f'  oráculo: su entrada no se guardó ({type(exc).__name__}: {exc}).', flush=True)
        return None


def tope_de_muestras(plan: dict) -> float:
    """Los segundos que pueden ir a DIgSILENT las muestras de un alimentador (083:RF-25): el del perfil o el de por defecto."""
    from convertersmartgrid.dominio.ajuste_cabecera import TOPE_MUESTRAS_S

    valor = (plan.get('probabilistico') or {}).get('tope_s')
    try:
        return float(valor) if valor else TOPE_MUESTRAS_S
    except (TypeError, ValueError):
        return TOPE_MUESTRAS_S


def oraculo_para_muestras(oraculo, repartos: dict) -> Any:
    """El oráculo para las muestras si converge con los factores ya cuadrados en DIgSILENT (083:RF-23); si no, ``None``."""
    if oraculo is None or not repartos:
        return None
    try:
        return oraculo if oraculo(repartos).converge else None
    except Exception as exc:  # noqa: BLE001 - el oráculo acelera, no decide
        print(f'  oráculo: no se usa en las muestras ({type(exc).__name__}: {exc}).', flush=True)
        return None


def perfil_de_tension(app, alims, feeder: str, informe: dict, banda=None) -> None:
    """El perfil de tensión del alimentador al final de la calibración, con el último flujo (094:RF-1, RF-10, RF-11).

    Va después del cuadre de P y de la recalibración de P y Q, con los bancos existentes en servicio: es el estado
    que quedó calibrado. Lo usan los estudios para ubicar los bancos sin volver a leer DIgSILENT (RF-2). Si la Q no
    quedó cuadrada, el perfil lo dice con su desvío (RF-11). Nada se bloquea por él: si no se puede, se avisa.
    """
    try:
        import importlib.util
        import sys

        from convertersmartgrid.aplicacion.perfil_tension import RAMAL_LARGO_KM, ejes, perfil

        # El lector del grafo es un guion hermano. Cargado desde la suite, su carpeta no está en la ruta: se carga por
        # su fichero, sin dejar la carpeta en la ruta ni su nombre registrado. Dejarla cambiaba el arranque del oráculo
        # (083) de las calibraciones siguientes y, con él, cuántos flujos hacían (test_cancelar, 2026-11-06).
        snap = sys.modules.get('digital_twin_snapshot_pf')
        if snap is None:
            ruta = Path(__file__).resolve().parent / 'digital_twin_snapshot_pf.py'
            spec = importlib.util.spec_from_file_location('_csg_snapshot_del_perfil', ruta)
            snap = importlib.util.module_from_spec(spec)
            carpeta, puesta = str(ruta.parent), str(ruta.parent) not in sys.path
            if puesta:
                sys.path.insert(0, carpeta)
            try:
                spec.loader.exec_module(snap)
            finally:
                if puesta:
                    sys.path.remove(carpeta)
        proyecto = app.GetActiveProject()
        raiz = snap.clave_pf(proyecto)
        g = snap.grafo(app, proyecto, raiz, [feeder])
        # El largo de cada tramo, como en obras_pf.datos_oraculo: el grafo del gemelo no lo trae y sin él toda la red
        # quedaba a 0 km (AL299, 2026-11-06), sin distancias en el perfil ni ramales largos.
        largos = {snap._id(ln, raiz): float(getattr(ln, 'dline', 0.0) or 0.0) for ln in alims.objetos(feeder, 'ElmLne')}
        for r in g.get('ramas') or []:
            if r.get('id') in largos:
                r['largo_km'] = largos[r['id']]
        barras = alims.objetos(feeder, 'ElmTerm')
        # 082:RF-29 (T12): el perfil con la peor fase de cada barra, la que juzga la norma.
        u = {b.loc_name: v for b in barras if b.HasResults() and (v := u_minima_de_fases(b)) is not None and v > 0}
        puntos = perfil(g, u, list(u))
        todos = ejes(g, puntos, ramal_largo_km=RAMAL_LARGO_KM)                  # RF-16
        camino = todos[0] if todos else []
        datos = {'puntos': [{k: p[k] for k in ('barra', 'km', 'u')} for p in puntos],
                 'troncal': [p['barra'] for p in camino],
                 'ramales_largos': [[p['barra'] for p in e] for e in todos[1:]],
                 'cabecera': {'medida': {k: (informe.get('objetivo') or {}).get(k) for k in ('kw', 'kvar')},
                              'simulada': informe.get('cabecera')},
                 'q_cuadrada': informe.get('status') != 'AVISO_KVAR', 'bancos_en_servicio': informe.get('bancos_en_servicio'),
                 # 094:RF-3: el límite con que lo muestran la web y el informe, el del perfil de la empresa.
                 'banda': [float(x) for x in banda] if banda else None}
        if not datos['q_cuadrada']:                                               # RF-11
            desvio = (informe.get('desvio') or {}).get('kvar')
            datos['aviso'] = ('perfil con la Q de cabecera sin cuadrar (AVISO_KVAR'
                              + (f', {desvio:+.1%}' if isinstance(desvio, (int, float)) else '') + '); las ubicaciones '
                              'de bancos que salgan de él llevan ese aviso')
        informe['perfil_tension'] = datos
        if camino:
            print(f'  perfil de tensión de {feeder}: {len(puntos)} barras de media; de {camino[0]["u"]:.4f} p.u. a '
                  f'{camino[-1]["u"]:.4f} p.u. en {camino[-1]["km"]:.2f} km.', flush=True)
    except Exception as exc:  # noqa: BLE001 - el perfil informa, no decide la calibración
        informe.setdefault('avisos', []).append(f'Perfil de tensión de {feeder} no calculado: {type(exc).__name__}: '
                                                f'{exc} (094:RF-1).')


def _arranque_del_oraculo(app, alims, preps: dict, repartos: dict, objetivos: dict, quietas, tolerancia: float,
                          salida: dict | None = None) -> tuple[dict, dict]:
    """Los factores de arranque del oráculo, antes de gastar flujos de DIgSILENT (083:RF-1).

    Nada se bloquea por él: si falla o no cuadra, lo dice y la calibración arranca como siempre (083:RF-4).
    """
    # 083:RF-37 (Nasca, 2026-12-04): la central de NA205 apagaba el oráculo para todo el proyecto, y LL204, con una máxima
    # de 5 348 kW que su red no puede llevar, llegó a DIgSILENT sin que nada lo viera antes. Usuario: «los errores de Nasca,
    # solo de los LL, debió fijarse también el oráculo»; «el oráculo sí debería ejecutarse también con centrales». El grafo
    # ya lleva la central con su generación (021:RF-35): el alimentador con central entra con sus dos zonas, como en
    # DIgSILENT, cada una con sus SED y sus tramos (aguas abajo, los de ``parte.tramos``).
    try:
        from convertersmartgrid.adaptadores.oraculo_calibracion import arranque_con_oraculo
        from convertersmartgrid.dominio.ajuste_cabecera import ZONAS as ZONAS_CENTRAL
        from digital_twin_snapshot_pf import _barra, _id, clave_pf
        from digital_twin_snapshot_pf import grafo as leer_grafo

        proyecto = app.GetActiveProject()
        raiz = clave_pf(proyecto)
        g = leer_grafo(app, proyecto, raiz, list(preps))
        nodos, ramas = {}, {}
        for f, p in preps.items():
            objetos = [o for clase in ('ElmLne', 'ElmTr2') for o in alims.objetos(f, clase)]
            if not p['central']:
                nodos[f] = {sed: _barra(getattr(obj, 'bus1', None), raiz) for sed, obj in p['cargas'].items()}
                ramas[f] = [_id(o, raiz) for o in objetos]
                continue
            abajo = set(p['zc']['parte'].tramos)                               # 083:RF-37: sus zonas
            for z in ZONAS_CENTRAL:
                nodos[_clave_zona(f, z)] = {sed: _barra(getattr(obj, 'bus1', None), raiz)
                                            for sed, obj in p['zc']['zonas'][z].items()}
                ramas[_clave_zona(f, z)] = [_id(o, raiz) for o in objetos
                                            if (getattr(o, 'loc_name', None) in abajo) == (z == 'abajo')]
        pinn = None
        try:
            from convertersmartgrid.adaptadores.digital_twin.buffer import BuferEpisodios
            from convertersmartgrid.adaptadores.digital_twin.oraculo import cargar_para

            # 083:RF-3, 071:RF-2: fuera de su dominio decide el físico; 082:RF-108: la PINN de la ranura de esta red.
            pinn = cargar_para(BuferEpisodios(), g)
        except Exception as exc:  # noqa: BLE001 - sin PINN decide el flujo físico
            print(f'  oráculo: sin PINN ({exc}); decide el flujo físico.', flush=True)
        trafos = {sed: [_id(e, raiz) for e in _elm_tr2(obj)] for p in preps.values() for sed, obj in p['cargas'].items()}
        guardar_entrada_del_oraculo(g, nodos, ramas, trafos, repartos, objetivos)          # 083:RF-24
        r = arranque_con_oraculo(g, nodos, ramas, repartos, objetivos, quietas=quietas, tolerancia=tolerancia, pinn=pinn,
                                 trafos_de=trafos)
        if salida is not None:
            salida['flujo'] = r.flujo                                 # 083:RF-20
        print(f"  oráculo ({r.modelo}): {r.evaluaciones} evaluaciones en {r.segundos:.1f} s; "
              f"{'cuadra' if r.cuadrado else r.motivo}.", flush=True)
        for k, x in r.sin_cuadre.items():
            print(f"  oráculo: {k} no puede cuadrar: con sus escaladas casi en cero da {x['oraculo_kw']:,.1f} kW y mide "
                  f"{x['medida_kw']:,.1f} kW; sus fijas suman {x['fijas_kw']:,.1f} kW.", flush=True)
        informe = r.informe()
        # 083:RF-28: si converge, sus factores son mejor arranque que los de siempre aunque alguno no cuadre.
        informe['arranque'] = bool(r.repartos)
        return (r.repartos if r.repartos else repartos), informe
    except Exception as exc:  # noqa: BLE001 - el oráculo acelera, no decide: nada se bloquea (083:RF-4)
        print(f'  oráculo: {type(exc).__name__}: {exc}; arranque de siempre.', flush=True)
        return repartos, {'modelo': None, 'motivo': f'{type(exc).__name__}: {exc}'}


def _ejecutar_proyecto(app, planes: list[dict], *, cancelado, estado: dict,
                       solo_medir: bool = False) -> list[tuple[dict, int]]:
    """``solo_medir``: cuadra y mide sin guardar nada (la primera pasada de 021:RF-64)."""
    from convertersmartgrid.dominio.ajuste_cabecera import (
        MAX_FLUJOS, ZONAS, AjusteError, Medida, MedidaConjunta, avisos_de_zonas,
        cuadrar_conjunto, fijas_corregidas, kvar_difference, preparar_zonas)

    crono = Cronometro()                                              # 083:RF-21
    feeders = [p['feeder'] for p in planes]
    nombre = planes[0]['project']
    informes = {p['feeder']: {'project': nombre, 'feeder': p['feeder'], 'modo': 'aplicar',
                              'avisos': avisos_de_la_medida(p),                       # 022:RF-120
                              'cancelado': False, 'tiempos': crono.etapas} for p in planes}
    salida: dict[str, tuple[dict, int]] = {}

    def todos(error: str) -> list[tuple[dict, int]]:
        return [salida.get(f) or ({**informes[f], 'error': error}, 2) for f in feeders]

    if len({p['project'] for p in planes}) > 1 or len(set(feeders)) < len(feeders):
        return todos('los planes no son de un mismo proyecto con alimentadores distintos: '
                     'se calibra un proyecto cada vez (021:RF-54)')
    proyecto = activar_proyecto(app, nombre, planes[0].get('folder'))
    if proyecto is None:
        return todos(proyecto_ausente(nombre, planes[0].get('folder')))                    # 100:RF-17
    crono.marca('activar el proyecto')
    alims = Alimentadores(app, proyecto, feeders)
    crono.marca('leer los alimentadores')
    for f in feeders:
        elm = alims.elm.get(f)
        if elm is None or getattr(elm, 'obj_id', None) is None:
            salida[f] = ({**informes[f], 'error': f'{f} no tiene ElmFeeder con cabecera en el '
                          'proyecto: no se puede medir lo que entra por ella.'}, 2)
    validos = [p for p in planes if p['feeder'] not in salida]
    if not validos:
        return todos('ningún alimentador se puede calibrar')
    # 015:RF-16, RF-17: en «Sin proyecto»; si aún no existe se crea, con todos. 025:RF-18:
    # todos los planes de un proyecto son del mismo año; si no, no se calibra.
    anios = {anio_del_plan(p) for p in validos}
    if len(anios) > 1:
        return todos('los planes son de años distintos (' + ', '.join(
            str(a or 'sin año') for a in sorted(anios, key=str)) + '): se calibra un año cada vez')
    anio = next(iter(anios))
    inicial = app.GetActiveStudyCase()
    sin = caso_del_sistema(app, 'sin', anio)
    if sin is None:
        pedido = {'project': nombre, 'folder': planes[0].get('folder'),
                  'feeders': [p['feeder'] for p in validos], 'anio_casos': anio}
        sin_verificar = {}
        for p in validos:
            sin_verificar.update(p.get('caso_base_sin_verificar') or {})
        if any('caso_base_sin_verificar' in p for p in validos):
            pedido['caso_base_sin_verificar'] = sin_verificar
        preparado, rc = preparar_sin(app, pedido)
        if rc:
            return todos(preparado.get('error') or f"«{nombre_caso('sin', anio)}» no se pudo preparar")
        for f in feeders:
            informes[f]['casos_preparados'] = preparado.get('casos')
        sin = caso_del_sistema(app, 'sin', anio)
        inicial = app.GetActiveStudyCase()
    sin.Activate()
    crono.marca('activar el caso')
    _etapas_al_dia(app, [informes[f] for f in feeders])
    crono.marca('etapas de las variaciones')
    unidades = unidades_del_proyecto(app)                               # 035:RF-14, RF-16
    for f in feeders:
        informes[f]['unidades'] = unidades
    if error_de_unidades(unidades):
        return todos(error_de_unidades(unidades))
    con = caso_del_sistema(app, 'con', anio)
    encendidas = variaciones_del_conversor_activas(app, nombre, sin, con)          # 083:RF-29
    for f in feeders:
        if encendidas:
            informes[f]['variaciones_encendidas'] = encendidas
    fases_ntp = etapas_del_conversor_con_la_red(app, nombre)                          # 022:RF-130, RF-131
    if fases_ntp['cambios'] or fases_ntp['omitidas']:
        for f in feeders:
            informes[f]['sed_ntp_fases'] = fases_ntp
            informes[f]['avisos'].append(_aviso_fases_ntp(fases_ntp))
    escenario = app.GetActiveScenario()
    if escenario is None:
        return todos(f"«{nombre_caso('sin', anio)}» no tiene escenario de operación: la "
                     'calibración se graba en él (015:RF-26).')
    apartadas = _apartar_cargas_nuevas(app, estado)
    # 021:RF-61, RF-79, RF-81: cada fuente con la consigna de los alimentadores que salen de su barra.
    tensiones = {p['feeder']: t for p in validos if (t := tension_del_plan(p))}
    por_fuente = consigna_por_fuente(tensiones, {f: _clave_de_cabecera(alims.elm.get(f)) for f in tensiones})
    consigna = (fijar_consigna_de_la_fuente(app, por_fuente, [sin, con, caso_del_sistema(app, 'base', anio),
                                                              caso_cargas_nuevas(app, anio)])   # 086:RF-88
                if tensiones else [])                                    # 063:RF-29
    _huella_antes(app, estado, anio)                                     # 086:RF-14
    escenario = app.GetActiveScenario()
    for f in feeders:
        if tensiones:
            informes[f]['consigna_fuente'] = consigna
            informes[f]['avisos'] += [a for a in por_fuente.avisos if a not in informes[f]['avisos']]
        if f in tensiones:
            informes[f]['tension_fuente'] = {**tensiones[f], 'texto': origen_de_la_tension(tensiones[f])}
    # 032:RF-14: los conductores de todo el proyecto con su ficha, antes del primer flujo.
    crono.marca('consigna y unidades')
    _conductores_con_ficha(app, validos[0], [p['feeder'] for p in validos], alims,
                           [informes[p['feeder']] for p in validos])
    crono.marca('conductores con ficha')
    preps: dict[str, dict] = {}
    for plan in validos:
        f = plan['feeder']
        inf = informes[f]
        inf['caso'] = nombre_caso('sin', anio)
        if apartadas:
            inf['cargas_nuevas_apartadas'] = apartadas
            inf['avisos'].append('Cargas nuevas fuera del ajuste mientras se mide (vuelven al '
                                 'terminar): ' + ', '.join(apartadas))
        p = _preparar_alimentador(app, plan, inf, alims=alims, feeder=f, simular=False,
                                  cancelado=cancelado)
        if isinstance(p, tuple):
            salida[f] = p
            continue
        p.update(plan=plan, elm=alims.elm[f], con_manual={m['sed'] for m in p['manuales']})
        if p['central']:
            zc = _preparar_central(app, plan, inf, elm=p['elm'], feeder=f, cargas=p['cargas'],
                                   kva=p['kva'], fijas_libro=p['fijas_libro'],
                                   fp_cargas=p['fp_cargas'], ambiguas=p['ambiguas'])
            if isinstance(zc, tuple):
                salida[f] = zc
                continue
            try:
                zc['repartos'], zc['quietas'] = preparar_zonas(zc['repartos']['arriba'],
                                                               zc['repartos']['abajo'])
            except AjusteError as exc:
                salida[f] = ({**inf, 'error': f'{f} con central: {exc}'}, 2)
                continue
            inf['avisos'] += avisos_de_zonas(zc['quietas'])
            p['zc'] = zc
            p['antes'] = {s: potencia_efectiva(o) for s, o in p['cargas'].items()}
        preps[f] = p
    if not preps:
        return todos('ningún alimentador se puede calibrar')
    _catalogo_en_con(app, sin, con, [informes[f] for f in preps])          # 032:RF-27
    fuera = [f for f in feeders if f not in preps]
    # 086:RF-126: con la máxima de cada alimentador (no coincidente) los instantes no ocurrieron juntos: se dice, sin bloquear.
    aviso_instantes = aviso_de_instantes({f: (p['plan'].get('objetivo') or {}).get('fecha') for f, p in preps.items()})
    for f in preps:
        inf = informes[f]
        inf['calibrado_con'] = [x for x in preps if x != f]                       # RF-59
        if aviso_instantes:
            inf['avisos'].append(aviso_instantes)
            inf['instantes_no_coincidentes'] = True
        if solo_medir:
            inf['avisos'].append('Primera pasada para medir lo que falta: no se guarda.')
        inf['escenario'] = escenario.loc_name
        inf['decision_carga_nativa'] = {'status': 'REQUIERE_DISTRIBUCION',
                                        'accion': 'CUADRAR_EL_PROYECTO', 'bloquea': False}
        inf['avisos'].append('Calibrado a la vez que ' + ', '.join(inf['calibrado_con'])
                             + ', en los mismos flujos de carga.'
                             if inf['calibrado_con'] else
                             'Único alimentador del proyecto que se pudo calibrar.')
        if fuera:
            inf['avisos'].append('Fuera de la calibración del proyecto (vea su informe): '
                                 + ', '.join(fuera) + '.')
    viejos = sorted(v.loc_name for v in (app.GetActiveNetworkVariations() or [])
                    if v.loc_name.startswith('Ajuste_'))
    for f, p in preps.items():
        inf = informes[f]
        if viejos:
            inf['variaciones_de_ajustes_previos'] = viejos
            inf['avisos'].append('Ajustes de antes de la spec 015 activos en «Sin proyecto» (no '
                                 'se tocan; la calibración va al escenario): ' + ', '.join(viejos))
        plan_f = next((pl for pl in validos if pl['feeder'] == f), validos[0])
        al_maximo = ([] if sin_cambios_fisicos(plan_f)                              # 101:RF-21, RF-23
                     else bancos_a_su_maxima_capacidad(alims, f))                   # 015:RF-66, RF-72: con central también
        if al_maximo:
            inf['bancos_puestos_a_maxima'] = al_maximo
            inf['avisos'].append(
                'Bancos existentes puestos a su máxima capacidad (todos los escalones, en '
                'servicio): ' + ', '.join(c['banco'] for c in al_maximo) + '.')

    # 035:RF-22, RF-24: al recalibrar, cada alimentador cuadra también su Q, con bancos o sin.
    con_q = []
    for f, p in preps.items():
        recal = int(p['plan'].get('recalibracion') or 0)
        if not p['central']:
            informes[f]['bancos_en_servicio'] = bancos_en_servicio(alims, f)
            if recal and not p['reparto'].todo_escala:
                con_q.append(f)
        # 091:RF-20: el de central también dice su tipo (cuadra solo la P, por zonas). Sin él, NA205
        # recalibrado el 10-12 salía en los estudios como «ajuste anterior a la spec 091».
        informes[f]['tipo_ajuste'] = {
            'tipo': 'RECALIBRACION' if recal else 'CALIBRACION', 'numero': recal,
            'cuadra': 'P_Y_Q' if f in con_q else 'P'}
        informes[f]['criterio_fijas'] = p['plan'].get('criterio_fijas')         # 039:RF-6
        informes[f]['fijas_a_su_maxima'] = p['plan'].get('fijas_a_su_maxima') or []   # 039:RF-18
        informes[f]['a_su_maxima_marcados'] = p['plan'].get('a_su_maxima_marcados') or []   # 028:RF-47
    # Un factor por alimentador, o por zona si tiene central (RF-55).
    repartos, objetivos, quietas = {}, {}, set()
    for f, p in preps.items():
        if p['central']:
            zc = p['zc']
            for z in ZONAS:
                repartos[_clave_zona(f, z)] = zc['repartos'][z]
                objetivos[_clave_zona(f, z)] = getattr(zc['objetivo'], z)
            quietas |= {_clave_zona(f, z) for z in zc['quietas']}
        else:
            repartos[f], objetivos[f] = p['reparto'], p['objetivo']
    tolerancia = min(float(p['plan'].get('tolerancia', 0.01)) for p in preps.values())
    max_flujos = max(int(p['plan'].get('max_flujos') or MAX_FLUJOS) for p in preps.values())
    heredados = heredados_en_los_casos(app, sin, con)                  # 083:RF-26
    for f in preps:
        if heredados:
            informes[f]['ajustes_heredados_a_cero'] = heredados
    remedios = Remedios(app)
    fallos: dict[str, list] = {f: [] for f in preps}
    invalidos: list[str] = []
    res = None
    guardado = False          # el escenario con la demanda calibrada, guardado
    # 083:RF-35: también las de los alimentadores con central, que se escriben por zonas.
    abrir_diario(nombre, {f: {s: o for s, o in p['cargas'].items() if s not in p['con_manual']}
                          for f, p in preps.items()}, orden='calibración del proyecto')
    try:
        # La marca fija o escalable es dato de red (015:RF-37): se escribe con todas las
        # variaciones de las centrales apagadas, para que la de NA293 no caiga en la etapa
        # de la central de NA295, que sigue grabando.
        # También las de las centrales de barra (022:RF-44), que no son de un alimentador.
        for v in list(app.GetActiveNetworkVariations() or []):
            if v.loc_name.startswith(PREFIJO_CENTRAL):
                v.Deactivate()
        crono.marca('preparar los alimentadores')
        with _centrales_apagadas(app):              # 032: y las de fichas y SED, que graban; 083:RF-22: una vez
            for p in preps.values():
                if p['central']:
                    for z, r in p['zc']['repartos'].items():
                        for sed in r.demandas:
                            p['zc']['zonas'][z][sed].i_scale = 1 if sed in r.base else 0
                else:
                    for sed in p['reparto'].demandas:
                        p['cargas'][sed].i_scale = 1 if sed in p['reparto'].base else 0
        for f, p in preps.items():                                                 # 015:RF-37 (26-11)
            if not p['central']:
                _decir_marcas(informes[f], asegurar_marcas(
                    app, {s: p['cargas'][s] for s in p['reparto'].demandas if s in p['cargas']}, p['reparto'].base,
                    app.GetActiveScenario()), f)
        crono.marca('marcar fijas y escaladas')
        for f, p in preps.items():
            for sed, obj in p['apagar'].items():                                   # 006:RF-26
                try:
                    obj.outserv = 1
                except Exception as exc:  # noqa: BLE001 - una SED no tumba el ajuste
                    fallos[f].append({'sed': sed, 'error': f'{type(exc).__name__}: {exc}'})
        desc = {f: list(x) for f, x in fallos.items()}
        for f, p in preps.items():
            if p['central']:
                o = p['zc']['objetivo']
                informes[f]['central'].update(central_en_sin_proyecto(       # 021:RF-35, RF-36
                    app, p['zc']['barra'], f, o.generacion_kw, o.generacion_kvar))
        _centrales_de_barra(app, preps, informes)                        # 022:RF-44

        def flujo(reps):
            # Con la central activa, la carga escrita se grababa entera en su etapa, con la
            # marca escalable de otra pasada: 14 fijas de NA293 en «Central_NA295» (sistema
            # Nasca, 2026-10-18). Se escribe con las centrales apagadas (015:RF-37).
            crono.marca('entre flujos')
            with _centrales_apagadas(app):
                for f, p in preps.items():
                    if p['central']:
                        zs = p['zc']['zonas']
                        fallos[f] = desc[f] + [x for z in ZONAS for x in escribir_reparto(
                            zs[z], reps[_clave_zona(f, z)], p['con_manual'])]
                    else:
                        fallos[f] = desc[f] + escribir_reparto(p['cargas'], reps[f],
                                                               p['con_manual'])
            _limpiar_mensajes(app)
            crono.marca('escribir las cargas')
            rc = app.GetFromStudyCase('ComLdf').Execute()
            crono.marca('flujo en DIgSILENT')
            if rc != 0 or not app.IsLdfValid():
                return MedidaConjunta(False, motivo=f'el flujo de carga no converge (código {rc})'
                                      + _mensajes_del_flujo(app))
            kw, kvar, carga, extra = {}, {}, {}, {}
            for f, p in preps.items():
                cab = leer_cabecera(p['elm'])
                if p['central']:
                    mz = leer_zonas(cab, p['zc']['barra'], p['zc']['parte'].entrada)
                    if not mz.converge:
                        return MedidaConjunta(False, motivo=f'{f}: {mz.motivo}')
                    extra[f] = mz
                    for z in ZONAS:
                        kw[_clave_zona(f, z)] = getattr(mz, f'{z}_kw')
                        kvar[_clave_zona(f, z)] = getattr(mz, f'{z}_kvar')
                    continue
                if not cab.converge:
                    return MedidaConjunta(False, motivo=f'{f}: {cab.motivo}')
                ck, cq = consumo_nativo(p['cargas'])
                if ck is not None and cq is not None:
                    cab = replace(cab, carga_kw=ck, carga_kvar=cq)
                extra[f], kw[f], kvar[f], carga[f] = cab, cab.kw, cab.kvar, cab.carga_kw
            return MedidaConjunta(True, kw=kw, kvar=kvar, carga_kw=carga, extra=extra)

        # 083:RF-1: la búsqueda corre primero en el oráculo y DIgSILENT arranca de lo hallado.
        crono.marca('centrales y demás')
        para_muestras: dict = {}
        # 086:RF-124: «escaladas al mínimo» (083:RF-30) se mide contra el factor de antes del oráculo.
        factores_iniciales = {f: r.a for f, r in repartos.items()}
        repartos, del_oraculo = _arranque_del_oraculo(app, alims, preps, repartos, objetivos, quietas, tolerancia, para_muestras)
        crono.marca('oráculo')
        if not del_oraculo.get('arranque'):
            repartos = _desde_la_ultima_calibracion(repartos, {f: p['plan'] for f, p in preps.items()})  # 083:RF-9
        # 083:RF-37, 039:RF-51: el que en el oráculo rompe el flujo común entra en DIgSILENT quieto, con su último reparto
        # bueno, y los demás se cuadran sin él; ninguno espera a que DIgSILENT lo descubra.
        # Una zona de central se aparta por su alimentador (``NA205|abajo`` es de NA205).
        apartados = {k: c for k, c in (del_oraculo.get('apartados') or {}).items()
                     if k.split('|')[0] in informes and k in repartos}
        if apartados:
            quietas = set(quietas) | set(apartados)
            for k, causa in apartados.items():
                informes[k.split('|')[0]]['imposible'] = causa
                informes[k.split('|')[0]]['avisos'].append(
                    f"{causa.get('texto')} Lo vio el oráculo antes de DIgSILENT.")  # 083:RF-37
                print(f"  oráculo: {causa.get('texto')}", flush=True)
        repartos = _desde_la_retoma(repartos, {f: p['plan'] for f, p in preps.items() if f not in apartados})  # 028:RF-51
        for inf in informes.values():
            inf['oraculo_arranque'] = del_oraculo                     # 083:RF-5
        res = cuadrar_conjunto(repartos, objetivos, flujo, quietas=quietas,
                               tolerancia=tolerancia, max_flujos=max_flujos,
                               remedio=remedios.aplicar, cancelado=cancelado,
                               progreso=lambda n, m, t: print(f'  {t}'), con_q=con_q,
                               fp_minimo_escaladas=next(
                                   (p['plan'].get('factor_potencia_minimo_escaladas')
                                    for p in preps.values()), None),
                               factores_iniciales=factores_iniciales)
        for f, inf in informes.items():
            inf['cuadre_metodos'] = {**res.metodos, 'fijas_sospechosas': res.fijas_sospechosas}  # 083:RF-13
            if f in res.imposibles:
                inf['imposible'] = res.imposibles[f]                                         # 086:RF-124
            if res.repartos and f in res.repartos and f in preps and preps[f].get('reparto') is not None:
                cambios = fijas_corregidas(preps[f]['reparto'], res.repartos[f])            # 083:RF-30
                if cambios:
                    inf['fijas_corregidas'] = cambios
                    aviso = (f'{f}: las fijas y sus pérdidas pasan de la medida de cabecera; se bajan: '
                             + ', '.join(f"{c['sed']} {c['antes_kw']:,.1f} a {c['despues_kw']:,.1f} kW" for c in cambios)
                             + '.')
                    inf['avisos'].append(aviso)
                    print(f'  {aviso}', flush=True)
            if res.repartos and f in res.repartos:
                inf['factor_escala'] = res.repartos[f].a              # 083:RF-9
        crono.marca('cuadre')
        if res.cuadrado and res.repartos and not res.cancelado:
            res = _probabilistico_del_proyecto(
                res, preps, informes, objetivos, flujo, alims, quietas=quietas,
                tolerancia=tolerancia, max_flujos=max_flujos,
                cancelado=cancelado, con_q=con_q, oraculo=para_muestras.get('flujo') if del_oraculo.get('cuadrado')
                else oraculo_para_muestras(para_muestras.get('flujo'), res.repartos))           # 083:RF-23
        crono.marca('reparto probabilístico')
        medidas = res.medida.extra if res.medida is not None and res.medida.converge else {}
        reps = res.repartos or {}
        fallido = next((h for h in res.historial if not h['converge']), None)
        for f, p in preps.items():
            inf = informes[f]
            inf.update(cuadrado=res.cuadrado, motivo=res.motivo or None,
                       cancelado=res.cancelado, flujos=res.flujos, remedios=res.remedios,
                       historial=res.historial, fallos=list(fallos[f]))
            if p['central']:
                ok = _cerrar_central_en_proyecto(app, f, p, inf, reps, medidas.get(f), res,
                                                 tolerancia, Medida)
            else:
                ok = _cerrar_alimentador_en_proyecto(app, alims, f, p, inf, reps.get(f),
                                                     medidas.get(f), res, tolerancia,
                                                     fallido, kvar_difference,
                                                     con_q=f in con_q)
            if not ok:
                invalidos.append(f)
        # 039:RF-41 (usuario, 2026-12-01): un alimentador que no vale solo por el reparto de sus escaladas no estropea el
        # flujo común: no vale él y los demás siguen. En los sistemas de ese día, 2 o 3 así dejaban sin validar a 17, 23 y
        # 30 alimentadores y sin «Con proyecto».
        # 039:RF-47 (usuario, 2026-12-03: «por uno solo no debió invalidar los demás; solo debió quedar y corregir de forma
        # inmediata el que está fallando»): cada alimentador vale por su propia validación, también cuando otro falla
        # por lo que consumen sus cargas. Antes (015:RF-49) Pisco quedó el 01-12 con 0 válidos de 17 por AL108 y PA110,
        # aunque los otros 15 cuadraban con su medida y su validación era VALIDO.
        for f in invalidos:
            inf = informes[f]
            inf['cuadrado'] = False
            # 015:RF-69: el reparto que cuadró se queda; volver atrás dejaba las escaladas en cero, con la demanda del
            # archivo (SL194 + SM197, 2026-10-28).
            inf['calibracion_sin_validar'] = True
            causa = 'el reparto de sus escaladas' if _fallo_solo_de_su_reparto(inf) else 'lo que consumen sus cargas'
            inf['avisos'].append(f'{f} no vale por {causa}; los demás alimentadores del proyecto se validan cada uno con '
                                 'su medida y la suya vale.')
        if res.repartos is not None and not solo_medir:
            _devolver_la_transferencia()                                     # 098:RF-6
            escenario.Save()
            # 015:RF-46 (Chincha, 2026-12-18): no hace falta que cuadre el proyecto entero. Con ``res.cuadrado``, PN104 a
            # −10,6 % devolvió las iteraciones a 25 con la demanda de los otros ya escrita, y los casos no convergían.
            guardado = True
            for f, p in preps.items():
                informes[f]['escenarios'] = [{'escenario': escenario.loc_name,
                                              'cargas': len(p['cargas']) - len(p['con_manual']),
                                              'fallos': []}]
            # 025:RF-88 (usuario, 2026-12-04: «¿y por qué el caso con cargas no?»; «es como estar actualizando todas las
            # demandas sin deshacer nada; siempre va a ocurrir: actualizar demandas con el cierre del año»): la demanda
            # calibrada va también a «Cargas nuevas», que solo se rehacía al insertar una carga (025:RF-79) y se quedaba con
            # la demanda de antes. Solo las SED; las cargas nuevas y las obras están en sus variaciones y no se tocan.
            sincronia = None
            de_sin = nombres_de_variaciones_activas(app)        # «Sin proyecto» sigue activo aquí
            # 042:RF-200 (usuario, CA101 de Chincha, 2026-12-14): «Cargas nuevas» es copia de «Sin proyecto» con las
            # cargas del bloque; su demanda es la del escenario de «Sin proyecto» recién guardado, copiado otra vez. Con
            # el reparto escrito caso a caso la recalibración de CA101 no lo nombró en el informe y se quedó con la
            # demanda de antes, sin ningún aviso.
            _cargas_nuevas_con_la_demanda_de_sin(app, anio, escenario, preps, informes)
            for caso_extra in [c for c in (con,) if c is not None]:
                if caso_extra is con:
                    # 014:RF-31: lo hecho a mano en «Sin proyecto», también en «Con proyecto».
                    sincronia = sin_a_con_proyecto(app, casos_del_proyecto(app, anio))
                # 014:RF-4: «Con proyecto» (y «Cargas nuevas») con la misma demanda y las mismas centrales.
                caso_extra.Activate()
                esc_con = app.GetActiveScenario()
                fallos_con = {f: [] for f in preps}
                # 025:RF-88 (usuario, 2026-12-04: «para ser actualización de las demandas máximas en los casos con cargas
                # y proyecto debe desactivar las variaciones para no afectar el cuadre»): las variaciones que «Sin
                # proyecto» no tiene (cargas nuevas, obras) se apartan mientras se escribe y se devuelven después.
                apartadas = variaciones_que_no_tiene_sin(app, de_sin) if esc_con is not None else []
                no_vuelven: set[str] = set()                                # 021:RF-94
                if esc_con is not None:
                    try:
                        gens = {o.loc_name: o for o in (app.GetCalcRelevantObjects('*.ElmGenstat') or [])}
                        for f, p in preps.items():
                            if p['central']:
                                zs = p['zc']['zonas']
                                with _centrales_apagadas(app):              # 015:RF-37
                                    fallos_con[f] = [x for z in ZONAS for x in escribir_reparto(
                                        zs[z], reps[_clave_zona(f, z)], p['con_manual'])]
                                o = p['zc']['objetivo']
                                # 021:RF-94 (Nasca, 2026-12-12): con su propio nombre. Guardadas en ``apartadas``, borraban la
                                # lista de RF-88 (obras y cargas nuevas apartadas para escribir) y el ``finally`` ya no las
                                # devolvía: las 10 obras de «Con proyecto» quedaron desactivadas tras recalibrar NA205.
                                centrales_apartadas = apartar_centrales_del_conversor(app, f, informes[f]['central'])
                                if informes[f]['central'].get('del_operador'):
                                    centrales_apartadas += [v.loc_name for v in apartadas
                                                            if es_central_del_conversor(v.loc_name, f)]
                                    no_vuelven |= set(centrales_apartadas)
                                if centrales_apartadas:
                                    informes[f]['avisos'].append(
                                        f"«Con proyecto»: {', '.join(centrales_apartadas)} desactivadas; la central es el "
                                        f"generador {informes[f]['central'].get('generador')} del operador.")
                                gen = (gens.get(informes[f]['central'].get('generador'))
                                       or generador_de_la_central(app, informes[f]['central'].get('generador')))
                                if gen is not None and int(getattr(gen, 'outserv', 0) or 0):
                                    gen.outserv = 0                                  # 021:RF-92
                                if gen is not None:
                                    gen.pgini = o.generacion_kw / 1000.0
                                    gen.qgini = o.generacion_kvar / 1000.0
                                else:
                                    informes[f]['avisos'].append(aviso_sin_central(informes[f]['central']))
                            else:
                                with _centrales_apagadas(app):              # 015:RF-37
                                    fallos_con[f] = escribir_reparto(p['cargas'], reps[f],
                                                                     p['con_manual'])
                            for obj in p['apagar'].values():
                                obj.outserv = 1
                        esc_con.Save()
                    finally:
                        apartadas = para_devolver(apartadas, no_vuelven)     # 021:RF-94
                        for v in apartadas:
                            v.Activate()
                for f, p in preps.items():
                    inf = informes[f]
                    if caso_extra is con:
                        inf['sin_a_con'] = sincronia
                        inf['avisos'] += sincronia['avisos']
                    if apartadas:
                        inf['avisos'].append(f'«{caso_extra.loc_name}»: demanda actualizada con '
                                             + ', '.join(sorted(v.loc_name for v in apartadas))
                                             + ' apartadas mientras se escribía; activas otra vez.')
                    if esc_con is not None:
                        inf['escenarios'].append({'escenario': esc_con.loc_name,
                                                  'cargas': len(p['cargas']) - len(p['con_manual']),
                                                  'fallos': fallos_con[f]})
                        inf['fallos'] += fallos_con[f]
                # 021 T35: cada caso releído con la central del operador; lo que dio va al informe y al registro.
                for f, p in preps.items():
                    if p['central'] and informes[f]['central'].get('del_operador'):
                        relectura = relectura_de_la_central(app, f, informes[f]['central'],
                                                            casos_del_proyecto(app, anio))
                        informes[f]['central_relectura'] = relectura
                        informes[f]['avisos'].append(aviso_de_la_relectura(f, relectura))
                sin.Activate()
    finally:
        # 083:RF-27: solo lo que escribió la aplicación; lo cambiado a mano no se escribe y sigue siendo del operador.
        guardar_lo_escrito(nombre, {f: {s: o for s, o in p['cargas'].items() if s not in p['con_manual']}
                                    for f, p in preps.items() if not p['central']})
        cerrar_diario(nombre, list(preps))                                            # 083:RF-35
        # 015:RF-46: un solo ComLdf para el proyecto; sus ajustes se quedan si cuadró. 041:RF-11: y si algún alimentador
        # vale con ellos; si ninguno vale, se restituyen y la siguiente calibración no los hereda.
        if remedios.originales and guardado and len(invalidos) < len(preps):
            aplicados = remedios.aplicados()
            if con is not None:
                con.Activate()
                remedios.aplicar_en(app.GetFromStudyCase('ComLdf'), aplicados)
            for f in preps:
                informes[f]['ajustes_del_flujo_conservados'] = aplicados
                informes[f]['avisos'].append(
                    'Ajustes del flujo de carga que se quedan en «Sin proyecto»'
                    + (' y «Con proyecto»' if con is not None else '') + ' para que converja: '
                    + ', '.join(f'{k}={v}' for k, v in aplicados.items()) + '.')
        else:
            restituidos = remedios.restituir()
            if restituidos:
                for f in preps:
                    informes[f]['ajustes_restituidos'] = restituidos
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            inicial.Activate()
    _barras_frente_a_su_medidor(preps, informes)                        # 022:RF-41b
    for f in preps:
        inf = informes[f]
        salida[f] = (inf, 0 if inf.get('cuadrado') and not inf.get('fallos') else 2)
    for inf, _rc in salida.values():
        cambios = cambios_en_la_red(inf)                                # 020:RF-60
        if cambios:
            inf['cambios_en_la_red'] = cambios
    return [salida[f] for f in feeders]


def _probabilistico_del_proyecto(res, preps: dict, informes: dict, objetivos, flujo, alims, *,
                                  quietas, tolerancia: float, max_flujos: int,
                                  cancelado, con_q, oraculo=None):
    """El reparto probabilístico de cada alimentador sin central del proyecto (041).

    Las muestras de uno se cuadran con los demás quietos, en el mismo flujo de todo el
    proyecto (021:RF-54); al final, todos los P50 juntos se cuadran como la calibración.
    Con ``oraculo``, las muestras corren en él y DIgSILENT confirma los P50 (083:RF-20): en Pisco
    eran 200 flujos por alimentador, a unos 8 s cada uno.

    041:RF-11: ni las muestras ni el P50 llevan los remedios de la escalera. Pisco, 2026-12-07: una muestra de PA217
    que no convergía activó en el ComLdf del proyecto el paso automático y la adaptación del modelo (``iopt_lev=1``);
    se quedaron para las demás muestras y el flujo final, las cargas no consumieron lo escrito y AL209 y PA217
    fallaron la validación, con los ajustes guardados en «Sin» y «Con proyecto». La muestra que no converge se
    descarta, y el P50 que no converge sin ellos deja el determinista, que convergió sin ellos.
    """
    from convertersmartgrid.dominio.ajuste_cabecera import cuadrar_conjunto, montecarlo

    p50s = {}
    en_paralelo: list[dict] = []                                        # 041:RF-12
    for f, p in preps.items():
        if p['central'] or f not in res.repartos:
            continue
        prob, motivo = preparar_probabilistico(p['plan'], res.repartos[f])
        if motivo:
            informes[f]['avisos'].append(motivo)
        if prob is None:
            continue
        otras = set(quietas) | {k for k in res.repartos if k != f}
        if oraculo is not None:
            # 041:RF-12: con el oráculo, los repartos de todos van juntos, en paralelo, después de este bucle.
            en_paralelo.append({'alimentador': f, 'reparto': res.repartos[f], 'prob': prob, 'repartos': res.repartos,
                                'objetivos': objetivos, 'oraculo': oraculo, 'quietas': otras, 'tolerancia': tolerancia,
                                'max_flujos': MAX_FLUJOS_MUESTRA, 'banda': p['plan'].get('banda_tension')})
            continue
        print(f'Reparto probabilístico de {f}: {prob.n} repartos, {prob.fuente}.', flush=True)

        def cuadrar_muestra(m, f=f, p=p, otras=otras):
            if oraculo is not None:                                   # 083:RF-20
                r = cuadrar_conjunto({**res.repartos, f: m}, objetivos, oraculo, quietas=otras,
                                     tolerancia=tolerancia, max_flujos=MAX_FLUJOS_MUESTRA, cancelado=cancelado)
                if not r.cuadrado:
                    return None, {}
                return r.repartos[f], oraculo.lectura(f, r.repartos[f], p['plan'].get('banda_tension'))
            r = cuadrar_conjunto({**res.repartos, f: m}, objetivos, flujo, quietas=otras,
                                 tolerancia=tolerancia, max_flujos=MAX_FLUJOS_MUESTRA,
                                 cancelado=cancelado)
            if not r.cuadrado:
                return None, {}
            return r.repartos[f], lectura_probabilistica(alims, f, p['cargas'], r.repartos[f],
                                                         p['plan'].get('banda_tension'))

        resumen, p50s[f] = montecarlo(res.repartos[f], prob, cuadrar_muestra, cancelado=cancelado,
                                      progreso=lambda n, m, t: print(f'  {t}', flush=True)
                                      if n % 20 == 0 or n == m else None,
                                      tope_s=None if oraculo is not None else tope_de_muestras(p['plan']))  # 083:RF-25
        if resumen.get('aviso_tope'):
            informes[f]['avisos'].append(resumen['aviso_tope'])
            print(f"  {resumen['aviso_tope']}", flush=True)
        if resumen.get('convergencia'):                                          # 041:RF-10
            print(f"  {f}: {resumen['convergencia']}", flush=True)
        informes[f]['probabilistico'] = resumen
    if en_paralelo:
        # 041:RF-12 (mejora continua): todos a la vez, cada uno en su proceso con su copia del oráculo; lo mismo que en serie.
        from convertersmartgrid.dominio.ajuste_cabecera import montecarlo_en_paralelo

        print(f"Reparto probabilístico de {', '.join(t['alimentador'] for t in en_paralelo)}: en paralelo con el "
              'oráculo.', flush=True)
        hechos, flujos, aviso = montecarlo_en_paralelo(en_paralelo, cancelado=cancelado,
                                                       avisar=lambda t: print(f'  AVISO: {t}', flush=True))
        oraculo.evaluaciones = int(getattr(oraculo, 'evaluaciones', 0) or 0) + flujos
        for t in en_paralelo:
            f = t['alimentador']
            if f not in hechos:
                continue
            resumen, p50s[f] = hechos[f]
            if aviso:
                informes[f]['avisos'].append(aviso)
            print(f"  {f}: {resumen.get('muestras_hechas', t['prob'].n)} de {t['prob'].n} repartos, {t['prob'].fuente}.",
                  flush=True)
            if resumen.get('convergencia'):                                      # 041:RF-10
                print(f"  {f}: {resumen['convergencia']}", flush=True)
            informes[f]['probabilistico'] = resumen
    if not p50s:
        return res
    final = cuadrar_conjunto({**res.repartos, **{f: (r.con_q() if f in con_q else r)
                                                 for f, r in p50s.items()}},
                             objetivos, flujo, quietas=quietas, tolerancia=tolerancia,
                             max_flujos=max_flujos, cancelado=cancelado,
                             con_q=con_q, fp_minimo_escaladas=next(
                                 (p['plan'].get('factor_potencia_minimo_escaladas')
                                  for p in preps.values()), None))
    escrito = 'P50' if final.cuadrado else 'DETERMINISTA'
    for f in p50s:
        informes[f]['probabilistico']['escrito'] = escrito
        if not final.cuadrado:
            informes[f]['avisos'].append(f'El reparto P50 no cuadró ({final.motivo}): queda el '
                                         'determinista.')
    if final.cuadrado:
        return final
    res.medida = flujo(res.repartos)
    return res


def aviso_de_instantes(fechas: dict) -> str:
    """086:RF-126: si los alimentadores del proyecto se calibran en instantes distintos (la máxima de cada uno), el aviso
    con la fecha y hora de cada uno; con un solo instante, nada."""
    con_fecha = {f: str(x) for f, x in fechas.items() if x}
    if len(set(con_fecha.values())) < 2:
        return ''
    return ('Máxima de cada alimentador (no coincidente): ' + '; '.join(f'{f} el {x}' for f, x in sorted(con_fecha.items()))
            + '. Esos instantes no ocurrieron juntos: los flujos del proyecto suman demandas de momentos distintos.')


def _fuera_de_servicio(app, proyecto, causas: dict[str, str], *, abrir: bool = True) -> dict[str, str]:
    """022:RF-112: los alimentadores sin una medición de cabecera válida, con su cabecera abierta en el escenario de la
    calibración: no se calibran ni entran en los flujos del sistema.

    Usuario, 2026-12-03: «los que no tienen medición no deberían pasar, en este caso solo desactivarlos, y no es
    necesario calibrar si no tienen fuente». Pisco: AL107 y SI114 sin kW positivo en su máxima, y PA110 y PA218 con el
    medidor de un cliente, no el de su cabecera. Se abre el interruptor del cubículo con que se define su
    ``ElmFeeder``; sin interruptor, la rama de la cabecera queda fuera de servicio. Se escribe en el escenario activo.
    Devuelve lo hecho por alimentador.

    ``abrir=False`` (022:RF-113) lo deshace: PU202 y PU203 (Nasca, 2026-12-04) quedaron fuera de servicio sin potencia
    propia y vuelven a servicio al calibrarse con su barra.
    """
    verbo = 'abrir' if abrir else 'cerrar'
    alims = Alimentadores(app, proyecto, list(causas))
    hecho: dict[str, str] = {}
    for f in causas:
        elm = alims.elm.get(f)
        cubiculo = getattr(elm, 'obj_id', None) if elm is not None else None
        if cubiculo is None:
            hecho[f] = f'sin ElmFeeder ni cubículo de cabecera: no se pudo {verbo}'
            continue
        interruptores = list(cubiculo.GetContents('*.StaSwitch') or [])
        if interruptores:
            for sw in interruptores:
                sw.on_off = 0 if abrir else 1
            hecho[f] = 'cabecera abierta' if abrir else 'cabecera cerrada otra vez'
            continue
        rama = getattr(cubiculo, 'obj_id', None)
        if rama is None:
            hecho[f] = f'el cubículo de cabecera no tiene rama: no se pudo {verbo}'
            continue
        rama.outserv = 1 if abrir else 0
        hecho[f] = f"{rama.loc_name} {'fuera de servicio' if abrir else 'en servicio otra vez'}"
    return hecho


def _causas_fuera_de_servicio(planes: list[dict]) -> dict[str, str]:
    causas: dict[str, str] = {}
    for p in planes:
        causas.update(p.get('fuera_de_servicio') or {})
    return causas


def _abrir_en_sin_proyecto(app, planes: list[dict]) -> dict:
    """022:RF-112: abre las cabeceras de los alimentadores sin medición válida en «Sin proyecto» y en «Con proyecto» del
    año del plan, cada uno en su escenario, que se guarda; el caso activo vuelve a ser el que era. Devuelve lo hecho y
    el aviso, o nada si no hay ninguno."""
    causas = _causas_fuera_de_servicio(planes)
    # 022:RF-113: los que una calibración anterior dejó fuera de servicio y ahora se calibran.
    volver = {f: 'se calibra' for p in planes for f in p.get('en_servicio') or [] if f not in causas}
    if not causas and not volver:
        return {}
    # 022:RF-112 también en un proyecto existente (101:RF-23 enmendado el 11-12): abrir la cabecera del que no tiene
    # medición es operación, en su escenario, no un cambio de la red. Usuario (11-12, Pisco): «las fuentes que no tienen
    # medición se desactivan; eso ya está definido». La versión anterior dejaba AL107 y PI101 en servicio sin calibrar.
    proyecto = activar_proyecto(app, planes[0]['project'], planes[0].get('folder'))
    if proyecto is None:
        return {}
    anio = anio_del_plan(planes[0])
    inicial = app.GetActiveStudyCase()
    hecho: dict[str, str] = {}
    cerrados: dict[str, str] = {}
    casos = []
    try:
        for clave in ('sin', 'con'):
            caso = caso_del_sistema(app, clave, anio)
            if caso is None:
                continue
            caso.Activate()
            escenario = app.GetActiveScenario()
            if escenario is None:
                continue
            if causas:
                hecho = _fuera_de_servicio(app, proyecto, causas)
            if volver:
                cerrados = _fuera_de_servicio(app, proyecto, volver, abrir=False)
            escenario.Save()
            casos.append(nombre_caso(clave, anio))
    finally:
        if inicial is not None:
            inicial.Activate()
    if not casos:
        hecho = {f: 'sin «Sin proyecto» con escenario: no se pudo abrir' for f in causas}
        cerrados = {f: 'sin «Sin proyecto» con escenario: no se pudo cerrar' for f in volver}
    en = f" (en {', '.join(f'«{c}»' for c in casos)})" if casos else ''
    avisos = []
    if hecho:
        avisos.append('Fuera de servicio, sin medición de cabecera válida' + en + ': '
                      + '; '.join(f'{f} ({causas[f]}; {hecho[f]})' for f in hecho) + '.')
    if cerrados:
        avisos.append('En servicio otra vez, porque ahora se calibran' + en + ': '
                      + '; '.join(f'{f} ({cerrados[f]})' for f in cerrados) + '.')
    return {'fuera_de_servicio': {f: {'causa': causas[f], 'hecho': hecho[f]} for f in hecho},
            'en_servicio': cerrados, 'avisos': avisos, 'casos': casos}


def _fuera_los_vacios(app, planes: list[dict], resultados, abiertos: dict | None) -> dict | None:
    """022:RF-114 (enmendado el 2026-12-11): el alimentador sin ninguna SED ni cliente, solo con su fuente y su línea, queda
    fuera de servicio como el que no tiene medición; devuelve lo abierto, junto con lo que ya se abrió.

    Usuario (Pisco, SI114, 127 m de línea y 25 kW en su cabecera): «lo que no tiene medición, o tramos y redes con solo
    fuente, también se deja sin servicio; luego no se hace nada en estos»."""
    vacios = {inf['feeder']: inf['solo_red']['texto'] for inf, _rc in resultados or []
              if isinstance(inf, dict) and inf.get('status') == SOLO_RED and inf.get('feeder')}
    if not vacios:
        return abiertos
    nuevos = _abrir_en_sin_proyecto(app, [{**planes[0], 'fuera_de_servicio': vacios, 'en_servicio': []}])
    if not nuevos:
        return abiertos
    for inf, _rc in resultados:
        if isinstance(inf, dict) and inf.get('feeder') in nuevos['fuera_de_servicio']:
            inf['status'] = 'FUERA_DE_SERVICIO'
    previos = abiertos or {}
    return {'avisos': [*previos.get('avisos', []), *nuevos['avisos']],
            'fuera_de_servicio': {**previos.get('fuera_de_servicio', {}), **nuevos['fuera_de_servicio']},
            'en_servicio': previos.get('en_servicio') or {}}


def _solo_fuera_de_servicio(app, planes: list[dict], *, simular: bool) -> list[tuple[dict, int]]:
    """022:RF-112: planes sin nada que calibrar, solo cabeceras que abrir; un informe por plan, sin cuadre."""
    abiertos = ({'fuera_de_servicio': {f: {'causa': c, 'hecho': 'simulado: no se abre'}
                                       for f, c in _causas_fuera_de_servicio(planes).items()}, 'avisos': []}
                if simular else _abrir_en_sin_proyecto(app, planes))
    return [({'project': p.get('project'), 'feeder': p.get('feeder'), 'modo': 'simular' if simular else 'aplicar',
              'status': 'FUERA_DE_SERVICIO', 'cuadrado': False, 'cancelado': False,
              'avisos': list(abiertos.get('avisos') or []),
              'fuera_de_servicio': abiertos.get('fuera_de_servicio') or {}}, 0) for p in planes]


#: 039:RF-41: los fallos de validación que son del reparto de un alimentador y no del flujo común del proyecto.
FALLOS_DEL_REPARTO = frozenset({'ESCALADAS_CASI_CERO'})


def _fallo_solo_de_su_reparto(inf: dict) -> bool:
    """039:RF-41: el alimentador no vale solo por el reparto de sus escaladas (015:RF-71), no por lo que consumen sus
    cargas ni por el flujo: su fallo no invalida a los demás del proyecto (015:RF-49 es para el consumo)."""
    val = inf.get('validacion_posterior_nativa') or {}
    partes = [val] if 'fallos' in val or 'status' in val else [x for x in val.values() if isinstance(x, dict)]
    tipos = {str(x.get('tipo')) for v in partes for x in v.get('fallos') or [] if isinstance(x, dict)}
    return bool(tipos) and tipos <= FALLOS_DEL_REPARTO


def _cerrar_alimentador_en_proyecto(app, alims, feeder: str, p: dict, inf: dict, rep, med,
                                    res, tolerancia: float, fallido, kvar_difference,
                                    con_q: bool = False) -> bool:
    """El informe de un alimentador sin central tras el cuadre del proyecto (RF-59), como el
    de :func:`_ejecutar`; ``False`` si lo que consumen sus cargas no es lo escrito."""
    objetivo = p['objetivo']
    inf['medicion_cabecera'] = detalle_cabecera(p['elm'])
    inf['bancos'] = bancos_instalados(alims, feeder)                               # 015:RF-60
    inf.update(criterio_cuadre='KW_Y_KVAR' if con_q else 'KW_ONLY', solo_kw=not con_q,
               reparto_solo_kw=(rep or p['reparto']).solo_kw)
    if med is not None:
        p_cargas = med.carga_kw if med.carga_kw is not None else rep.totales()[0]
        q_cargas = med.carga_kvar if med.carga_kvar is not None else rep.totales()[1]
        q_audit = kvar_difference(med, objetivo, tolerancia)
        inf.update(
            cabecera={'kw': med.kw, 'kvar': med.kvar},
            perdidas={'kw': med.kw - p_cargas,
                      'kvar': med.kvar - q_cargas if med.kvar is not None else None},
            desvio={'kw': res.desvio(feeder), 'kvar': q_audit['diferencia_relativa']},
            consumo_cargas_efectivo=({'kw': med.carga_kw, 'kvar': med.carga_kvar}
                                     if med.carga_kw is not None else None),
            perdidas_de=('RESULTADOS_CARGAS_NATIVAS' if med.carga_kw is not None
                         else 'ENTRADAS_NOMINALES'))
        # 086:RF-124: el que cumple en el último flujo común cuadra aunque otro del proyecto no pueda.
        # Solo cuando lo que no cuadra son otros alimentadores imposibles; las pérdidas negativas (098:RF-3) u otra causa
        # del proyecto entero no dan por cuadrado a ninguno.
        cumple = res.cuadrado or (bool(res.imposibles) and feeder not in res.imposibles and res.cumple(feeder)
                                  and res.q_resuelta(feeder, con_q))                        # 039:RF-64
        if cumple:
            inf['status'] = q_audit['status']
            inf['kvar_no_bloqueante'] = q_audit
            if q_audit['status'] == 'AVISO_KVAR' and not con_q:
                inf['avisos'].append(
                    'AVISO_KVAR: ajuste aceptado por kW; la red nativa DIgSILENT resulta '
                    f"{q_audit['red_nativa_kvar']:,.2f} kVAR frente a {objetivo.kvar:,.2f} kVAR. "
                    'La diferencia reactiva se informa y no bloquea.')
            if con_q and rep is not None:
                # 035:RF-11: la Q también, con los bancos como están.
                inf['cuadre_q'], aviso_q = informe_de_la_q(rep, med, objetivo,
                                                           res.q_estado.get(feeder), inf['bancos'],
                                                           res.q_extremo.get(feeder))
                inf['status'] = 'OK' if res.q_estado.get(feeder) == 'CUADRADA' else 'AVISO_KVAR'
                inf['cuadrado_q'] = res.q_estado.get(feeder) == 'CUADRADA'         # 091:RF-24
                if aviso_q:
                    inf['avisos'].append(aviso_q)
            revision = (revision_de_bancos(feeder, med, objetivo, con_q, res.q_estado.get(feeder))
                        if int(p['plan'].get('recalibracion') or 0) else None)
            if revision:                                                # 035:RF-20
                inf['revision_bancos'] = revision
                inf['avisos'].append(revision['aviso'])
    cumple = med is not None and (res.cuadrado or (bool(res.imposibles) and feeder not in res.imposibles
                                                   and res.cumple(feeder)
                                                   and res.q_resuelta(feeder, con_q)))        # 039:RF-64
    if not res.cuadrado and cumple:
        # 086:RF-124: cuadra en el mismo flujo común; lo que no cuadra es otro del proyecto, y se nombra.
        inf['cuadrado'] = True
        inf['motivo'] = None
        otros = ', '.join(sorted(res.imposibles)) or 'otro alimentador del proyecto'
        inf['avisos'].append(f'Cumple el {tolerancia:.1%} en el flujo común del proyecto; el proyecto no cuadra entero '
                             f'por {otros}. El escenario queda con ese reparto común.')
    elif not res.cuadrado:
        inf['status'] = 'NO_CONVERGE' if med is None else 'VIOLACION_FISICA'
        causa = res.imposibles.get(feeder)
        if causa:
            inf['motivo'] = causa['texto']                                               # 086:RF-124
        inf['avisos'].append(f'NO cumple el {tolerancia:.1%} en todo el proyecto: '
                             f"{causa['texto'] if causa else res.motivo}. "
                             'El escenario queda con el último reparto común que convergió.')
    valido = True
    dedicado = res.dedicados.get(feeder)                                                   # 039:RF-38
    if dedicado and dedicado['texto'] not in inf['avisos']:
        inf['dedicado'] = dedicado
        inf['avisos'].append(dedicado['texto'])
    if rep is not None and med is not None:
        validacion, _ = validar_cargas_nativas(
            p['cargas'], rep, med, objetivo, float(dedicado['tolerancia']) if dedicado else tolerancia,
            ambiguas=p['ambiguas'], dedicado=bool(dedicado),                                # 039:RF-40
            fijas_coincidentes=p['plan'].get('criterio_fijas') == 'coincidente',           # 039:RF-41
            apagar=p['apagar'], ajustes_flujo=ajustes_del_flujo(app),
            fp_escaladas=(None if rep.todo_escala else rep.fp_escaladas() if con_q
                          else (p['fp_cargas'] or objetivo.fp)),               # 035:RF-12
            manuales=p['con_manual'])
        inf['validacion_posterior_nativa'] = validacion
        _avisar_casi_cero(inf, validacion)                                   # 015:RF-71
        perfil_de_tension(app, alims, feeder, inf, p['plan'].get('banda_tension'))   # 094:RF-1, RF-3, RF-10
        if cumple and not validacion['correcta']:
            valido = False
            inf['status'] = 'FALLO_VALIDACION_NATIVA'
            inf['resultado_carga_nativa'] = {'status': 'FALLO_VALIDACION_NATIVA', 'bloquea': True}
            aviso = aviso_consumo_fisico(validacion, res.historial,
                                         inf.get('fijas_sobre_su_transformador'), feeder)
            if aviso:
                inf['avisos'].append(aviso)
            # 081:RF-19: el motivo del fallo; vacío, el Registro decía «None» (CA191, 2026-11-09) y, con un fallo que no
            # es de consumo (las escaladas casi en cero), el primer aviso común del proyecto, de otro alimentador (24-11).
            aviso = aviso or next((str(x['aviso']) for x in validacion['fallos'] if x.get('aviso')), None)
            if aviso:
                inf['motivo'] = inf.get('motivo') or aviso
            inf['fallos'].extend({'sed': x.get('sed'), 'error': f"validación nativa: {x.get('tipo')}",
                                  'detalle': x} for x in validacion['fallos'])
        elif res.cuadrado and not inf['fallos']:
            inf['resultado_carga_nativa'] = {'status': 'APLICADO_Y_VALIDADO', 'bloquea': False}
    if rep is not None:
        inf['sed'] = _por_sed(rep, p['cargas'], p['kva_origen'], p['antes'], p['fijas'])
        if med is not None:                                                     # 032:RF-20
            inf['sed_sobre_umbral'] = sed_sobre_el_umbral(p['plan'], p['cargas'], p['kva'],
                                                          p['fijas'], p['apagar'], p.get('plausibilidad'))
        despues = _foto_cargas_nativas(p['cargas'])
        inf['relectura_cargas_nativas'] = {
            'status': ('FALLO_VALIDACION_NATIVA' if not valido else
                       'VERIFICADO_PERSISTENCIA' if not inf['fallos'] else 'AVISO_RELECTURA'),
            'antes': p['antes_nativo'], 'despues': despues, 'cantidad': len(despues),
            'poblacion': p['poblacion_nativa']}
    if fallido is not None or not res.cuadrado:
        a = (fallido or {}).get('a', {}).get(feeder)
        inf['diagnostico'] = diagnostico(alims, feeder, p['cargas'], p['kva'],
                                         p['reparto'].con_factores(a) if a is not None else None)
    if p['sobre'] and (not valido or not res.cuadrado):
        inf['sobrecarga_causa_probable'] = True
        inf['avisos'].append(aviso_sobrecarga(p['sobre']))
    cambiados = (inf.get('transformadores_implementados') or {}).get('cambios') or []
    if cambiados:
        inf['resultado_transformadores'] = resultado_transformadores(
            cambiados, p['sobre'], p['fijas'], p['cargas'],
            p['plan'].get('transformadores_sed') or {},
            calibracion_valida=bool(res.cuadrado and valido),
            validacion=inf.get('validacion_posterior_nativa'), remedios=res.remedios,
            motivo=res.motivo, caso=nombre_caso('sin', anio_del_plan(p['plan'])))
        if inf['resultado_transformadores']['status'] != 'VALIDO':
            inf['avisos'].append(inf['resultado_transformadores']['aviso'])
    return valido


def _cerrar_central_en_proyecto(app, feeder: str, p: dict, inf: dict, reps: dict, mz, res,
                                tolerancia: float, Medida) -> bool:
    """El informe de un alimentador con central tras el cuadre del proyecto (RF-59), como
    el de :func:`_ejecutar_con_central`; ``False`` si una zona no consume lo escrito."""
    zc = p['zc']
    objetivo = zc['objetivo']
    rep = {z: reps.get(_clave_zona(feeder, z)) for z in ('arriba', 'abajo')}
    inf['zonas'] = {
        'factor_arriba': rep['arriba'].a if rep['arriba'] else None,
        'factor_abajo': rep['abajo'].a if rep['abajo'] else None,
        'arriba_kw': mz.arriba_kw if mz else None, 'arriba_objetivo_kw': objetivo.arriba.kw,
        'abajo_kw': mz.abajo_kw if mz else None, 'abajo_objetivo_kw': objetivo.abajo.kw,
        'cabecera_calculada_kw': mz.cabecera_kw if mz else None,
        'arriba_kvar': mz.arriba_kvar if mz else None, 'abajo_kvar': mz.abajo_kvar if mz else None,
        'cabecera_medida_kw': objetivo.cabecera_kw, 'generacion_kw': objetivo.generacion_kw,
        'generacion_kvar': objetivo.generacion_kvar,
        'zonas_ajustadas': [z for z in ('arriba', 'abajo')
                            if _clave_zona(feeder, z) in res.ajustables]}
    inf['cabecera'] = {'kw': mz.cabecera_kw, 'kvar': mz.cabecera_kvar} if mz else None
    if mz is not None and objetivo.cabecera_kw is not None:
        inf['avisos'].append(
            f'Cabecera calculada {mz.cabecera_kw:,.1f} kW frente a {objetivo.cabecera_kw:,.1f} kW '
            f'medidos el {objetivo.fecha}, con la central dando {objetivo.generacion_kw:,.1f} kW.')
    validaciones = {}
    if mz is not None:
        for z, kw, kvar, obj_z in (('arriba', mz.arriba_kw, mz.arriba_kvar, objetivo.arriba),
                                   ('abajo', mz.abajo_kw, mz.abajo_kvar, objetivo.abajo)):
            if rep[z] is None or _clave_zona(feeder, z) not in res.ajustables:
                continue
            validaciones[z], _ = validar_cargas_nativas(
                zc['zonas'][z], rep[z], Medida(True, kw, kvar), obj_z, tolerancia,
                apagar=p['apagar'], ajustes_flujo=ajustes_del_flujo(app),
                fp_escaladas=None if rep[z].todo_escala else (p['fp_cargas'] or obj_z.fp),
                manuales=p['con_manual'])
    inf['validacion_posterior_nativa'] = validaciones
    for v in validaciones.values():
        _avisar_casi_cero(inf, v)                                            # 015:RF-71
    invalida = [z for z, v in validaciones.items() if not v['correcta']]
    if res.cuadrado and invalida:
        inf['status'] = 'FALLO_VALIDACION_NATIVA'
        inf['avisos'].append('La validación de lo que consumen las cargas no es correcta en la '
                             'zona ' + ', '.join(invalida) + '.')
    elif not res.cuadrado:
        inf['status'] = 'NO_CONVERGE' if mz is None else 'VIOLACION_FISICA'
        inf['avisos'].append(f'NO cumple el {tolerancia:.1%} en todo el proyecto: {res.motivo}.')
    else:
        inf['status'] = 'OK'
    if rep['arriba'] is not None and rep['abajo'] is not None:
        inf['sed'] = (_por_sed(rep['arriba'], zc['zonas']['arriba'], p['kva_origen'], p['antes'], zc['fijas'])
                      + _por_sed(rep['abajo'], zc['zonas']['abajo'], p['kva_origen'], p['antes'], zc['fijas']))
    return not (res.cuadrado and invalida)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Ajuste de las demandas a la máxima de cabecera')
    # 021:RF-54: varios ``--plan`` (uno por alimentador del proyecto, cada uno con su
    # ``--output-json`` en el mismo orden) se calibran a la vez.
    p.add_argument('--plan', required=True, action='append')
    p.add_argument('--output-json', required=True, action='append')
    p.add_argument('--simular', action='store_true', help='Reparto sin escribir (RF-20)')
    p.add_argument('--cancel-file', help='Si aparece, termina el flujo en curso (RF-22)')
    args = p.parse_args(argv)
    if len(args.plan) != len(args.output_json):
        p.error('un --output-json por cada --plan, en el mismo orden')

    def escribir(ruta, informe) -> None:
        Path(ruta).write_text(json.dumps(informe, indent=2, ensure_ascii=False, default=str)
                              + '\n', encoding='utf-8')

    planes, salidas, codigos = [], [], []
    for ruta_plan, ruta_salida in zip(args.plan, args.output_json):
        plan = json.loads(Path(ruta_plan).read_text(encoding='utf-8'))
        blocked = native_action_block_report(plan, 'ajuste')
        if blocked:
            escribir(ruta_salida, blocked)
            print(blocked['error'])
            codigos.append(2)
            continue
        planes.append(plan)
        salidas.append(ruta_salida)
    if not planes:
        return max(codigos)
    # 019:RF-1 a RF-6: turno del motor de la máquina, reintento con el motor ocupado y
    # primera línea al responder, comunes a todos los guiones.
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, conectar

    try:
        app = conectar('ajuste_cabecera_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    flag = Path(args.cancel_file) if args.cancel_file else None
    try:
        resultados = ejecutar_proyecto(app, planes, simular=args.simular,
                                       cancelado=lambda: bool(flag and flag.exists()))
    except Exception as exc:  # noqa: BLE001 - el informe dice el error en vez de perderse
        # «Ajustar SI293 a la máxima» (2026-10-10) acabó con el código 1 y sin informe: la
        # web solo podía decir «vea el Registro». La traza sigue yendo al Registro.
        traceback.print_exc()
        resultados = [(error_inesperado(plan, args.simular, exc), 1) for plan in planes]
    conservar_lo_grabado(planes, resultados)                             # 083:RF-29, 064:RF-11
    for ruta, (informe, codigo) in zip(salidas, resultados):
        escribir(ruta, informe)
        print(f'Informe: {ruta}')
        codigos.append(codigo)
    return max(codigos)


if __name__ == '__main__':
    raise SystemExit(main())
