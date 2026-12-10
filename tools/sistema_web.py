#!/usr/bin/env python
"""Un sistema eléctrico de punta a punta por la web: convertir, importar y calibrar (022:RF-56).

Hace lo mismo que el operador en la web, con la misma API y los mismos trabajos, para no
repetir a mano (o con guiones sueltos) la cadena de cada zonal. Nasca, Pisco, Ica y
Chincha (2026-10-18) se probaron así, uno tras otro y cada uno en su proyecto:

1. espera los trabajos en curso del espacio y carga la fuente si no lo está;
2. convierte por sistema eléctrico y lo importa en DIgSILENT, salvo que el espacio ya
   tenga el proyecto de ese sistema (``--reconvertir`` lo rehace); sin ese vínculo y sin
   ``--reconvertir``, si la carpeta de DIgSILENT ya tiene un proyecto del grupo, para en vez
   de importar, porque importar lo borraría (005:RF-24);
3. sube los libros de demanda de ``--demanda-dir``, busca la máxima por barra de SET de los
   alimentadores con medidor, cruza los clientes y prepara el plan de la calibración;
4. aplica la calibración del sistema entero (``--transformadores`` antes simula y cambia
   los transformadores de las fijas sobrecargadas).

Qué carpeta es cada libro (medidores, cabecera, clientes, suministros) se reconoce por su
contenido, no por su nombre (025:RF-25b): cada empresa organiza sus carpetas a su manera.
Cualquiera se puede dar por opción. ``--periodo`` es un mes (``2026-07``) o un año entero
(``2025``, 025:RF-25): la calibración de otro año va a sus propios casos («Sin proyecto
2025»), sin tocar los de siempre.

Con ``--red`` en vez de ``--zonal``, lo mismo para uno o varios alimentadores (unidos en un
proyecto si son varios), cada uno calibrado con su propia máxima y no la de su barra
(028:RF-24, RF-25); sin ``--reconvertir`` y con el proyecto ya importado, es la recalibración.

Un corte de la conexión con la web mientras trabaja no la corta: se reintenta.

La cadena sigue, si se pide, hasta el final sin pasos a mano (091:RF-36): tras calibrar, las cargas nuevas
(``--cargas-nuevas``) y «Con proyecto» (``--con-proyecto``); después, los estudios (``--estudios``) sobre la última
calibración del proyecto y el resumen ejecutivo de esa corrida (``--informe``). La calibración, al aplicarse, pone antes
en operación los equipos del operador que no operan (028:RF-52).

Cada paso deja en el registro de la cadena su estado, su huella y su error (002:RF-50), en
``<datos de la web>/<espacio>/cadena/<grupo>.json`` o en ``--registro-cadena``, y una copia en ``--resumen-json``. Lo
hecho con la misma huella no se repite (002:RF-48, 091:RF-37). Con ``--cancel-file``, al aparecer el fichero se
cancela el trabajo de la web en curso, no se empieza otro y se sale con el código 4 (002:RF-49); todo va por las rutas
de la web, en su carril y con la reserva de DIgSILENT de su trabajo (002:RF-51).

    python tools/sistema_web.py --espacio 47a003aac1f84cc6 --zonal Pisco \\
        --demanda-dir referencia --periodo 2025
    python tools/sistema_web.py --espacio 5f11283a33c94ea5 --red IN191 TA295 \\
        --demanda-dir referencia --periodo 2026-07 --reconvertir

Códigos de salida: 0 calibrado y válido, 1 calibrado con fallos, 2 no se pudo llegar, 4 cancelado.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

# 022:RF-124: el paquete de este árbol, no el instalado de otro checkout. Pisco, 2026-12-07: lanzado desde un worktree sin
# PYTHONPATH, importó el src del árbol principal, anterior a la migración de los datos (065:RF-34); buscó las
# calibraciones en la carpeta vieja y dio SI112 por «nunca calibrado» un minuto después de calibrarlo.
_SRC_PROPIO = Path(__file__).resolve().parents[1] / 'src'
if (_SRC_PROPIO / 'convertersmartgrid').is_dir() and str(_SRC_PROPIO) not in sys.path[:1]:
    sys.path.insert(0, str(_SRC_PROPIO))

from convertersmartgrid.aplicacion.demanda_medida import (MAX_ALIMENTADORES_ANALISIS, TIPOS_DEMANDA, DemandaError,
                                     clasificar_carpeta_demanda, descubrir_libro_suministros)
from convertersmartgrid.adaptadores.pf_arnes import huella_del_plan
from convertersmartgrid.aplicacion.actualizacion_red import frase_conteo
from convertersmartgrid.dominio.sesion_web import cabeceras_locales
from convertersmartgrid.dominio.util import nombre_seguro, write_json_atomic
if str(Path(__file__).resolve().parent) not in sys.path:  # ``_plural``, también cargado suelto (086:RF-110)
    sys.path.append(str(Path(__file__).resolve().parent))
from _plural import cuenta  # noqa: E402

# 086:RF-9: un trabajo que cortó un reinicio de la web queda «interrumpido»; sin él aquí, el cliente lo esperaba para siempre
# (PE192 de prueba, 2026-11-07: «Esperando Optimizar Con proyecto» de un Pisco ya cortado).
TERMINADOS = ('done', 'parcial', 'no_converge', 'failed', 'cancelled', 'interrumpido')
#: Sin estos dos no hay calibración; sin clientes o suministros, todo por kVA (013:RF-13).
NECESARIOS = ('medidores', 'cabecera')
#: 086:RF-139: lo que la web calcula en la misma petición (el cruce de clientes y el plan del ajuste) espera hasta
#: este plazo. Con 300 s, Pisco desde VNR-GIS (21 alimentadores, 26-11) cortaba, reintentaba y la web volvía a
#: empezar: dos horas de «la web no respondió» sin avanzar.
PLAZO_SINCRONO_S = 3600.0


#: 002:RF-49: código de salida de una cadena cancelada; lo hecho queda y la siguiente orden lo retoma por su huella.
CANCELADO = 4


class Cancelado(Exception):
    """002:RF-49: se pidió cancelar la cadena; el trabajo de la web en curso ya se canceló."""


#: Dónde deja la lista de lo que no quedó calibrado (081:RF-21); la web la pasa con ``--resumen-json``.
_RESUMEN: list[Path] = []


def _fusionar_resumen(datos: dict) -> None:
    """Escribe ``datos`` en ``--resumen-json`` sin borrar lo que ya escribió otro paso de la cadena (002:RF-50)."""
    if not _RESUMEN:
        return
    ruta = _RESUMEN[0]
    try:
        actual = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    except (OSError, ValueError):
        actual = {}
    ruta.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(ruta, {**(actual if isinstance(actual, dict) else {}), **datos})


class Cadena:
    """002:RF-48, RF-50: el registro de la cadena: por paso, su estado, su huella, su trabajo y su error.

    Pisco (2026-12-05, orden del usuario: «todo tiene que fluir sin tu intervención»): un paso cortado o fallido se
    veía solo en el registro del trabajo; ahora queda escrito, y la orden siguiente sabe qué ya está hecho y con qué.
    """

    def __init__(self, ruta: Path | str | None = None):
        self.ruta = Path(ruta) if ruta else None
        self.datos: dict = {'pasos': {}}
        self.actual: str | None = None
        if self.ruta is not None and self.ruta.is_file():
            try:
                leido = json.loads(self.ruta.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                leido = None
            if isinstance(leido, dict) and isinstance(leido.get('pasos'), dict):
                self.datos = leido

    def paso(self, nombre: str) -> dict:
        return dict(self.datos['pasos'].get(nombre) or {})

    def hecho(self, nombre: str, huella: str) -> bool:
        """002:RF-48: el paso ya terminó bien con esta misma huella."""
        p = self.paso(nombre)
        return p.get('estado') == 'hecho' and p.get('huella') == huella

    def empezar(self, nombre: str) -> None:
        self.actual = nombre
        self.anotar(nombre, 'en_curso')

    def anotar(self, nombre: str, estado: str, **campos) -> None:
        paso = {k: v for k, v in self.paso(nombre).items() if k != 'error'}
        self.datos['pasos'][nombre] = {**paso, **campos, 'estado': estado, 'fecha': time.strftime('%Y-%m-%dT%H:%M:%S')}
        self.guardar()

    def error(self, texto: str) -> None:
        """002:RF-50: el error, en el paso en curso."""
        if self.actual:
            self.anotar(self.actual, 'error', error=texto)

    def guardar(self) -> None:
        if self.ruta is not None:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            write_json_atomic(self.ruta, self.datos)
        _fusionar_resumen({'cadena': self.datos})


#: La cadena de esta orden (la fija ``main``); sin registro en las pruebas que llaman a ``correr`` directamente.
CADENA = Cadena()


def sin_cuadrar_de_la_cadena(cadena: Cadena) -> tuple[list[str], list[str]]:
    """091:RF-47: los alimentadores que el último cuadre dejó en «no cuadra»: (a recalibrar, por revisar).

    Por revisar son los que ya se recalibraron por su cuadre y siguen sin cuadrar: recalibrarlos en cada orden sería un
    bucle que no arregla nada (la causa no es la demanda: una transferencia, una SED compartida). Siguen en la lista
    mientras no cuadren; al cuadrar salen solos, y un descuadre posterior vuelve a recalibrarse una vez.
    """
    no_cuadran = [c['alimentador'] for c in cadena.paso('estudios').get('cuadre') or []
                  if c.get('estado') == 'no cuadra' and c.get('alimentador')]
    ya = {a.upper() for a in cadena.paso('calibracion').get('recalibrados_por_cuadre') or []}
    return [a for a in no_cuadran if a.upper() not in ya], [a for a in no_cuadran if a.upper() in ya]


def _error(texto: str, **_kw) -> None:
    """Dice el error y lo deja escrito en el paso en curso de la cadena (002:RF-50)."""
    print(f'ERROR: {texto}', flush=True)
    CADENA.error(texto)


def ruta_de_la_cadena(espacio: str, grupo: str) -> Path:
    """002:RF-50: el registro de la cadena de un proyecto, dentro de los datos de su espacio en la web."""
    from convertersmartgrid.dominio.runtime_paths import raiz_datos_web

    return raiz_datos_web() / nombre_seguro(espacio) / 'cadena' / f'{nombre_seguro(grupo, maximo=60)}.json'


def _es_aprendizaje(trabajo: dict) -> bool:
    """050:RF-54: el ciclo de aprendizaje es libre e independiente: ninguna calibración lo espera. Se reconoce por su
    carril o, si una web no lo trae, por su tipo (``aprendizaje:automatico``, TM103 de Chincha el 2026-12-04)."""
    return trabajo.get('lane') == 'aprendizaje' or str(trabajo.get('kind') or '').startswith('aprendizaje')


class Web:
    """La API de la web con reintentos: el servidor ocupado puede cortar una consulta."""

    def __init__(self, url: str, espacio: str, *, reintentos: int = 30, pausa: float = 10.0,
                 cancelar: Path | str | None = None):
        self.url, self.espacio = url.rstrip('/'), espacio
        self.reintentos, self.pausa = reintentos, pausa
        #: 002:RF-49: el fichero que crea la web al cancelar el trabajo que lanzó esta orden.
        self.cancelar = Path(cancelar) if cancelar else None
        self.http = requests.Session()
        # Sin reutilizar la conexión: entre consultas se espera 5 s, lo mismo que la web la
        # mantiene abierta, y la reutilizada llegaba ya cerrada («la web no respondió
        # (ConnectionError)» cada pocos segundos con un alimentador VNR-GIS, 2026-11-01).
        self.http.headers['Connection'] = 'close'

    #: 086:RF-132: veces que un paso espera a que se libere su carril, ocupado por otro trabajo, antes de rendirse.
    ESPERAS_CARRIL = 6

    def _una(self, metodo: str, ruta: str, **kw):
        for intento in range(self.reintentos):
            try:
                # 086:RF-19: se lee cada vez, porque un reinicio de la web a media corrida cambia el token.
                self.http.headers.update(cabeceras_locales(self.url))
                propio = os.environ.get('CSG_TRABAJO_PROPIO', '')
                if propio:
                    # 086:RF-132: los pasos de este trabajo entran en la reserva de DIgSILENT de su espacio
                    # (``jobs.CABECERA_TRABAJO_PROPIO``); las acciones de otros esperan o se rechazan antes de empezar.
                    self.http.headers['X-CSG-Trabajo-Propio'] = propio
                return self.http.request(metodo, self.url + ruta, **{'timeout': 300, **kw})
            except requests.RequestException as exc:
                if intento + 1 == self.reintentos:
                    raise
                print(f'  la web no respondió ({exc.__class__.__name__}); reintento', flush=True)
                time.sleep(self.pausa)
        raise RuntimeError(f'{metodo} {ruta}: sin intentos')  # solo con reintentos=0

    def _esperar_a_los_demas(self, rechazo: str = '') -> None:
        """086:RF-132: espera a los trabajos del espacio que no son de este proceso, sin cortarlos.

        002:RF-41: solo a los del carril que la web dijo ocupado («carril «demanda»» en su 409); los de otros módulos
        no ocupan el del paso. Sin carril en el rechazo (una web anterior), a todos salvo el aprendizaje.
        """
        propio = os.environ.get('CSG_TRABAJO_PROPIO', '')
        carril = re.search(r'carril «(\w+)»', rechazo)
        otros = [t for t in self._pedir('GET', f'/api/workspaces/{self.espacio}').get('jobs') or []
                 if t.get('status') not in TERMINADOS and t.get('id') != propio
                 and (t.get('lane') == carril.group(1) if carril
                      # 050:RF-54: el ciclo de aprendizaje va en su carril y nunca ocupa el de un paso del conversor.
                      else not _es_aprendizaje(t))]
        for trabajo in otros:
            print(f"  su carril lo tiene «{trabajo.get('title')}»: se espera a que termine", flush=True)
            self.esperar(trabajo)
        if not otros:
            time.sleep(self.pausa)

    def _pedir(self, metodo: str, ruta: str, **kw):
        for vuelta in range(self.ESPERAS_CARRIL + 1):
            r = self._una(metodo, ruta, **kw)
            # 086:RF-132 (amplía 028:RF-21): una acción del operador entre dos pasos ocupaba el carril y el paso
            # siguiente recibía «Ya hay un trabajo en curso»: la recalibración se caía a media corrida. Ahora espera.
            if (r.status_code == 409 and metodo == 'POST' and 'Ya hay un trabajo en curso' in r.text
                    and vuelta < self.ESPERAS_CARRIL):
                self._esperar_a_los_demas(r.text)
                continue
            break
        if r.status_code >= 300:
            raise RuntimeError(f'{metodo} {ruta}: {r.status_code} {r.text[:1500]}')
        return r.json()

    def cancelada(self) -> bool:
        """002:RF-49: la web pidió cancelar la cadena."""
        return bool(self.cancelar is not None and self.cancelar.exists())

    def get(self, ruta: str, **kw):
        return self._pedir('GET', f'/api/workspaces/{self.espacio}{ruta}', **kw)

    def post(self, ruta: str, **kw):
        if self.cancelada():
            # 002:RF-49: cancelada la cadena, no se lanza ni se escribe nada más.
            raise Cancelado(f'cancelada antes de {ruta}')
        return self._pedir('POST', f'/api/workspaces/{self.espacio}{ruta}', **kw)

    def put(self, ruta: str, **kw):
        if self.cancelada():
            raise Cancelado(f'cancelada antes de {ruta}')
        return self._pedir('PUT', f'/api/workspaces/{self.espacio}{ruta}', **kw)

    def trabajo(self, ident: str) -> dict:
        """El estado y el resultado de un trabajo de la web (091:RF-49: el de unos estudios ya hechos)."""
        return self._pedir('GET', f'/api/jobs/{ident}') or {}

    def esperar(self, trabajo: dict, limite_s: float = 6 * 3600) -> dict:
        fin = time.monotonic() + limite_s
        visto = None
        pedida = False
        while time.monotonic() < fin:
            estado = self._pedir('GET', f"/api/jobs/{trabajo['id']}")
            if estado['status'] in TERMINADOS:
                if pedida or estado['status'] == 'cancelled':
                    # 002:RF-50: cancelado desde la web (el operador o la API) es lo mismo que por el fichero: la cadena
                    # para y la orden siguiente retoma por su huella. Ica (2026-12-09): la escalera cancelada por la API
                    # se tomó por terminada y la cadena lanzó «Estudios» sobre un «Con proyecto» a medias.
                    raise Cancelado(f"«{trabajo.get('title')}» terminó «{estado['status']}»"
                                    + (' tras pedir cancelarlo' if pedida else ' (cancelado desde la web)'))
                return estado
            if self.cancelada() and not pedida:
                # 002:RF-49: el trabajo en curso se cancela por la web (que avisa a su guion por su fichero y termina lo
                # que tiene entre manos) y se espera a que termine, sin empezar otro paso.
                print(f"  Cancelación pedida: se cancela «{trabajo.get('title')}» y no se empieza otro paso", flush=True)
                self._una('POST', f"/api/jobs/{trabajo['id']}/cancel")
                pedida = True
                continue
            # 042:RF-138: el avance que da la web, en el registro de la corrida, cada vez que cambia.
            avance = estado.get('progress') or None
            if avance and avance != visto:
                visto = avance
                print(f"  avance: {avance.get('index')}/{avance.get('total')} · {avance.get('label') or ''} "
                      f"({time.strftime('%H:%M')})", flush=True)
            time.sleep(5)
        raise TimeoutError(f"{trabajo.get('title')}: sin terminar en {limite_s / 3600:g} h")


def _escribir_resumen(estado: dict) -> None:
    resultado = estado.get('result') or {}
    _fusionar_resumen({'estado_trabajo': estado.get('status'), 'pendientes': resultado.get('pendientes') or []})


def _terminado(estado: dict) -> bool:
    # 081:RF-20, RF-23: «parcial» y «no_converge» terminaron con su resultado: se sigue y se dice.
    if estado.get('status') in ('done', 'parcial', 'no_converge'):
        return True
    _error(f"trabajo {estado.get('id', '')}: {estado.get('status')}; "
          f"{estado.get('error') or ''}", flush=True)
    return False


#: 039:RF-41: los alimentadores que no valieron en la última calibración, para seguir a «Con proyecto» sin ellos.
SIN_VALIDAR: list[str] = []
#: 022:RF-112: los alimentadores sin medición de cabecera válida que quedaron fuera de servicio, con su causa.
FUERA_DE_SERVICIO: dict[str, str] = {}
#: 022:RF-114: los alimentadores sin ninguna carga en la red, en servicio con su línea, con lo que dice su informe.
SOLO_RED: dict[str, str] = {}


def _veredicto_del_oraculo(informes: list) -> None:
    """El veredicto del oráculo, una vez por proyecto: zonas, apartados y lo que no cuadra (083:RF-38).

    Nasca, 2026-12-04: la recalibración con NA205 en sus dos zonas terminó bien, pero el veredicto quedaba solo en el
    informe; ni este resumen ni la web lo decían y la 083 T26 no se podía comprobar.
    """
    calibrados = [i for i in informes if i.get('status') not in ('FUERA_DE_SERVICIO', 'SOLO_RED')]
    vistos: list[dict] = []
    for inf in calibrados:
        o = inf.get('oraculo_arranque')
        if not isinstance(o, dict) or any(o == v for v in vistos):   # el mismo veredicto vale para todo el proyecto
            continue
        vistos.append(o)
        if not o.get('modelo'):
            print(f"  oráculo: no se ejecutó ({o.get('motivo') or 'sin causa'}).", flush=True)
            continue
        print(f"  oráculo ({o['modelo']}): {o.get('evaluaciones')} evaluaciones en {o.get('segundos')} s; "
              f"{'cuadra' if o.get('cuadrado') else o.get('motivo') or 'no cuadra'}.", flush=True)
        zonas: dict[str, list[str]] = {}
        for clave in o.get('factores') or {}:
            if '|' in str(clave):
                f, z = str(clave).split('|', 1)
                zonas.setdefault(f, []).append(z)
        for f, zs in sorted(zonas.items()):
            print(f"  oráculo: {f} en sus zonas ({', '.join(zs)}).", flush=True)
        for k, c in sorted((o.get('apartados') or {}).items()):
            print(f"  oráculo: apartó {k}: {(c or {}).get('texto') if isinstance(c, dict) else c}.", flush=True)
        for k, x in sorted((o.get('sin_cuadre') or {}).items()):
            print(f"  oráculo: {k} no puede cuadrar: da {x.get('oraculo_kw')} kW y mide {x.get('medida_kw')} kW.",
                  flush=True)
    if calibrados and not vistos:
        print('  oráculo: el informe no trae su veredicto.', flush=True)


def _resumen(estado: dict) -> tuple[int, int]:
    """Imprime el resultado de la calibración; devuelve (válidos, con fallos)."""
    validos = fallidos = 0
    SIN_VALIDAR.clear()
    SOLO_RED.clear()
    resultado = estado.get('result') or {}
    sistema = resultado.get('sistema') or {}
    if sistema.get('sin_medidor'):
        print(f"Sin medidor de cabecera: {', '.join(sistema['sin_medidor'])}")
    for inf in resultado.get('informes', []):
        for f, d in (inf.get('fuera_de_servicio') or {}).items():           # 022:RF-112
            FUERA_DE_SERVICIO[str(f)] = str((d or {}).get('causa') or '')
    for inf in resultado.get('informes', []):
        # 022:RF-113: el que estaba fuera de servicio y ahora se calibró (PU202 y PU203 con su barra) vuelve a las obras.
        if inf.get('status') != 'FUERA_DE_SERVICIO' and inf.get('feeder'):
            FUERA_DE_SERVICIO.pop(str(inf['feeder']), None)
    if FUERA_DE_SERVICIO:
        print('Fuera de servicio, sin medición de cabecera válida: '
              + '; '.join(f'{f} ({c})' for f, c in sorted(FUERA_DE_SERVICIO.items())), flush=True)
    _veredicto_del_oraculo(resultado.get('informes', []))
    op = resultado.get('operacion') or {}                                       # 028:RF-52
    for motivo in op.get('corregidos') or []:
        print(f"  en operación antes de calibrar ({op.get('variacion')}): {motivo}", flush=True)
    for motivo in op.get('sin_arreglo') or []:
        print(f'  equipo del operador sin arreglo automático: {motivo}', flush=True)
    for inf in resultado.get('informes', []):
        if inf.get('status') == 'FUERA_DE_SERVICIO':                         # 022:RF-112: ni válido ni fallido
            continue
        if inf.get('status') == 'SOLO_RED':
            # 022:RF-114: sin ninguna carga en la red no hay qué calibrar (Pisco, SI114): ni válido ni fallido.
            SOLO_RED[str(inf.get('feeder'))] = str((inf.get('solo_red') or {}).get('texto') or '')
            print(f"  {inf.get('feeder')}: solo red, sin cargas que calibrar", flush=True)
            continue
        val = inf.get('validacion_posterior_nativa') or {}
        estados = ([val.get('status')] if 'status' in val
                   else [x.get('status') for x in val.values() if isinstance(x, dict)])
        ok = bool(inf.get('cuadrado')) and bool(estados) and all(e == 'VALIDO' for e in estados)
        validos, fallidos = validos + ok, fallidos + (not ok)
        if not ok:
            SIN_VALIDAR.append(str(inf.get('feeder')))
        desvio = (inf.get('desvio') or {}).get('kw')
        remedios = [x.get('remedio') for x in inf.get('remedios') or []]
        print(f"  {inf.get('feeder')}: {inf.get('status')}, {inf.get('flujos')} flujos"
              + (f', desvío {desvio:+.2%}' if desvio is not None else '')
              + (f", remedios {remedios}" if remedios else '')
              + f", validación {'/'.join(map(str, estados)) or '-'}", flush=True)
        # 015:RF-68: cada SED no fija, escalada y con su parte de la demanda.
        partes = ([val['participacion']] if 'participacion' in val
                  else [x['participacion'] for x in val.values()
                        if isinstance(x, dict) and 'participacion' in x])
        for part in partes:
            print(f"    {part['fijas']} fijas; {part['escaladas']} escaladas: {part['con_escala']} con "
                  f"factor de escala, {part['con_potencia']} con potencia instalada, "
                  f"{part['consumen'] if part['consumen'] is not None else '-'} consumen en el flujo"
                  + (f"; sin potencia instalada: {', '.join(part['sin_potencia_instalada'][:10])}"
                     if part['sin_potencia_instalada'] else ''), flush=True)
        for h in (inf.get('historial') or [])[:1]:
            if not h.get('converge'):
                print(f"    primer flujo: {h.get('motivo')}", flush=True)
    return validos, fallidos


def medidas_de(maxima: dict) -> dict[str, float]:
    """kW de cada alimentador en la máxima buscada (la de su barra o la suya)."""
    out: dict[str, float] = {}
    for x in maxima.get('resultados', []):
        if not x.get('error') and x.get('alimentador') and x.get('kw') is not None:
            out[x['alimentador']] = out.get(x['alimentador'], 0.0) + float(x['kw'])
    return out


def medida_de(alimentador: str, medidas: dict[str, float], barras: list[dict]) -> float:
    """Su medida o, sin medidor, la de su barra menos las de los demás (022:RF-59)."""
    if alimentador in medidas:
        return medidas[alimentador]
    barra = next((b for b in barras if alimentador in b.get('alimentadores', [])), None)
    # 022:RF-84: una barra de media sin registro en el instante de su barra de 60 kV no da
    # medida; la de 60 kV lleva además las pérdidas del transformador y no se reparte.
    if barra is None or barra.get('kw') is None or barra.get('alta'):
        return 0.0
    return float(barra['kw']) - sum(medidas.get(a, 0.0) for a in barra['alimentadores']
                                    if a != alimentador)


def resolver_libro_suministros(demanda_dir: Path) -> Path:
    """Elige por contenido el libro vigente, sin depender de nombres de empresa o periodo."""
    tipos, avisos = clasificar_carpeta_demanda(demanda_dir)
    if 'suministros' not in tipos:
        raise DemandaError(' '.join(a for a in avisos if '(suministros)' in a))
    return descubrir_libro_suministros(tipos['suministros'])


def libros_de_la_demanda(demanda_dir: Path, dados: dict[str, Path | None] | None = None
                         ) -> tuple[dict[str, Path], list[str]]:
    """Los libros de la demanda: los dados por opción y, los demás, por su contenido
    (025:RF-25b, RF-25c). Sin medidores o sin cabecera no se sigue."""
    dados = {t: p for t, p in (dados or {}).items() if p}
    tipos, avisos = clasificar_carpeta_demanda(demanda_dir) if demanda_dir.is_dir() else ({}, [])
    libros = {**tipos, **dados}
    avisos = [a for a in avisos if not any(f'({t})' in a for t in libros)]
    faltan = [t for t in NECESARIOS if t not in libros]
    if faltan:
        raise DemandaError(' '.join(avisos) or ('Faltan: ' + ', '.join(TIPOS_DEMANDA[t] for t in faltan)))
    if libros.get('suministros') and libros['suministros'].is_dir():
        libros['suministros'] = descubrir_libro_suministros(libros['suministros'])
    return libros, avisos


def grupo_de_set(zonal: str, set_electrica: str) -> str:
    from convertersmartgrid.dominio.estructura import clave

    return nombre_seguro(f'SISTEMA_{zonal}_{clave(set_electrica)}', maximo=60).upper()


def _transformadores_pedidos(estado: dict) -> dict[str, list[str]]:
    """Por alimentador, las SED fijas sobre su transformador con ficha propuesta (020) en un resultado de la calibración."""
    pedidos = {}
    for inf in (estado.get('result') or {}).get('informes', []):
        seds = [x['sed'] for x in inf.get('fijas_sobre_su_transformador') or []
                if (x.get('propuesta') or {}).get('kva') and len(x.get('transformadores') or []) == 1]
        if seds:
            pedidos[inf['feeder']] = seds
            print(f"Transformadores nuevos en {inf['feeder']}: {', '.join(seds)}", flush=True)
    return pedidos


def _caso_base_verificado(web: Web, proyecto: str, grupo: str) -> bool:
    """Paso 1.1 del flujo normal, y dice cómo quedó (015:RF-13). Nada para el flujo: lo que no quede verificado lo dice la web.

    Este guion pasaba de importar a calibrar: en Pisco (2026-11-03) ningún alimentador se habría calibrado.
    Devuelve ``True`` si el proyecto vinculado ya no está en DIgSILENT (018:RF-17).
    """
    grupos = web.get('').get('groups') or []
    feeders = next((g.get('feeders') for g in grupos if g.get('name') == grupo), None) or [grupo]
    try:
        estado = web.esperar(web.post('/powerfactory/caso-base', json={'project': proyecto, 'feeders': feeders}))
    except RuntimeError as exc:
        print(f'AVISO: «Caso base» sin verificar: {exc}; se sigue.', flush=True)
        return False
    filas = (estado.get('result') or {}).get('feeders') or []
    if filas and all(f.get('proyecto_ausente') for f in filas):
        print(f"El proyecto {proyecto} ya no está en DIgSILENT: {filas[0].get('motivo')}", flush=True)
        return True
    malos = [f.get('feeder') for f in filas if f.get('status') != 'VERIFICADO']
    print(f"Caso base: {estado['status']} {'VERIFICADO' if filas and not malos else malos}", flush=True)
    if not _terminado(estado) or not filas or malos:
        motivos = [f"{f.get('feeder')}: {f.get('motivo')}" for f in filas if f.get('status') != 'VERIFICADO'
                   and f.get('motivo')]
        print(f"AVISO: «Caso base» sin verificar: {motivos or malos or estado.get('error')}; se sigue.",
              flush=True)
    return False


class NoSeImporta(Exception):
    """005:RF-24: importar borraría un proyecto de la carpeta que el operador no pidió reemplazar."""


def _comprobar_que_no_borra(web: Web, grupo: str) -> None:
    """005:RF-24: sin vínculo ni ``--reconvertir``, para si la importación borraría otro proyecto del grupo (005:RF-22).

    Copia de PA297 (2026-11-13): un espacio nuevo, sin vínculo, convertía e importaba ``PA297`` sin preguntar, y la
    005:RF-22 habría borrado ``20261112-113130_CSG_TXT_PA297``, el que el usuario ya había trabajado. La lista se
    lee de DIgSILENT con «Leer proyectos», no de la guardada: un espacio nuevo puede no tenerla, o tenerla vieja.
    """
    from convertersmartgrid.adaptadores.carpeta_pf import proyectos_que_borraria

    estado = web.esperar(web.post('/powerfactory/projects'))
    if not _terminado(estado) or estado.get('status') != 'done':
        raise NoSeImporta(f'no se pudo leer la carpeta de proyectos de DIgSILENT ({estado.get("error") or estado["status"]}),'
                          f' y sin ella no se sabe qué borraría importar {grupo}; no se importa.')
    rutas = [str(p.get('path') or p.get('name') or '') for p in (estado.get('result') or {}).get('projects') or []]
    existentes = proyectos_que_borraria(rutas, grupo, web.get('').get('source_mode'))
    if existentes:
        raise NoSeImporta(
            f"el espacio no tiene vínculo con un proyecto de DIgSILENT para {grupo}, y en la carpeta ya está "
            f"{', '.join(existentes)}: importarlo de nuevo lo borraría. No se importa. Para seguir con "
            'ese proyecto, vincule el espacio con él (use el espacio de la web que lo importó, spec 018); para '
            'reemplazarlo, repita con --reconvertir, que lo borrará al importar.')


def causa_de_la_conversion(estado: dict) -> str:
    """086:RF-142: por qué no se convirtió: el error del grupo, el de cada alimentador o el del trabajo.

    Aceptación del 2026-11-27: con un alimentador, la causa iba solo en el manifiesto y la orden decía «ERROR: None».
    """
    res = estado.get('result') or {}
    por_alimentador = '; '.join(f'{f}: {e}' for f, e in (res.get('errores') or {}).items())
    return (res.get('error') or por_alimentador or estado.get('error')
            or f"la conversión terminó «{res.get('status') or estado.get('status')}» sin decir la causa")


def _convertir_e_importar(web: Web, *, red: list[str], zonal: str | None, set_electrica: str | None,
                          grupo: str, proteger: bool = False) -> tuple[str, str | None]:
    """Convierte los alimentadores (``red``) o el sistema y los importa en DIgSILENT; devuelve el grupo y su proyecto.

    El mismo paso al empezar y cuando el proyecto vinculado ya no existe (018:RF-17). Con ``proteger``, antes de
    importar comprueba que no se borrará otro proyecto del grupo (005:RF-24), o lanza :class:`NoSeImporta`.
    """
    if red:
        unir = len(red) > 1
        estado = web.esperar(web.post('/convert', json={'feeders': red, 'unir': unir,
                                                        'nombre': grupo if unir else ''}))
        res = estado.get('result') or {}
        print(f"Conversión: {estado['status']} {res.get('status') or ''} {grupo}", flush=True)
        resumen = res.get('summary') or {}
        convertido = (res.get('status') == 'ok' if unir else
                      resumen.get('status') == 'completed' and resumen.get('ok') == 1
                      and not any(resumen.get(k) for k in ('failed', 'skipped', 'not_processed')))
    else:
        pedido = {'zonales': [], 'sets': [set_electrica]} if set_electrica else {'zonales': [zonal]}
        estado = web.esperar(web.post('/convert/sistema', json=pedido))
        res = estado.get('result') or {}
        print(f"Conversión: {estado['status']} {res.get('status')} {res.get('group')}", flush=True)
        if res.get('sin_medidor_de_cabecera'):                                          # 022:RF-97
            print(f"Sin medidor de cabecera, fuera de servicio y fuera de la conversión: "
                  f"{', '.join(res['sin_medidor_de_cabecera'])}", flush=True)
        convertido = res.get('status') == 'ok'
        grupo = res.get('group') or grupo
    if estado['status'] != 'done' or not convertido:
        _error(f'{causa_de_la_conversion(estado)}')
        return grupo, None
    if proteger:
        # Tras convertir, con el grupo que dio la conversión: es el nombre del DGS que se importa.
        _comprobar_que_no_borra(web, grupo)
    estado = web.esperar(web.post('/powerfactory/flow', json={'feeders': [grupo]}))
    print(f"DIgSILENT: {estado['status']} {(estado.get('result') or {}).get('lines')}", flush=True)
    if not _terminado(estado):
        return grupo, None
    proyecto = (web.get('').get('pf_projects') or {}).get(grupo)
    if proyecto is None:
        _error(f"la importación no dejó proyecto: {estado.get('error')}")
    return grupo, proyecto


def nombre_del_grupo(zonal: str | None, *, red: list[str] | None = None, grupo: str | None = None,
                     set_electrica: str | None = None) -> str:
    """El nombre del proyecto unido en la web, el mismo que le da la conversión."""
    if red:
        # 028:RF-25: un alimentador con su código; varios, unidos con el nombre de la web.
        return nombre_seguro((grupo or '').strip() or (red[0] if len(red) == 1 else
                             '_'.join(red[:4]) + ('_ETC' if len(red) > 4 else '')), maximo=60)
    if set_electrica:
        # 070:RF-21: el mismo nombre que da ``sistema_seleccion`` a una SET sola (022:RF-82).
        return grupo_de_set(zonal, set_electrica)
    return f'SISTEMA_{zonal.upper()}'


def sin_calibracion_valida(proyecto: str, alimentadores: list[str]) -> dict[str, str]:
    """022:RF-111: los ``alimentadores`` del proyecto sin una calibración aplicada que valga, con su motivo.

    Se mira la última calibración aplicada de cada uno en todos los espacios de la web, porque el proyecto de DIgSILENT
    es uno (018): Pisco se calibró el 01-12 en un espacio y se recalibró el 03-12 en otro. Vale la que cuadró o la que
    solo cayó por otro alimentador (039:RF-47).
    """
    from convertersmartgrid.adaptadores.entradas_calibracion import ajustes_del_proyecto
    from convertersmartgrid.dominio.comprobacion_flujo import calibracion_valida
    from convertersmartgrid.dominio.runtime_paths import raiz_datos_web

    raiz = raiz_datos_web()
    espacios = sorted(p for p in raiz.iterdir() if p.is_dir()) if raiz.is_dir() else []
    ultimo: dict[str, dict] = {}
    fuera: dict[str, str] = {}
    for ajuste in sorted(ajustes_del_proyecto(proyecto, espacios, fuera_de_servicio=True), key=lambda a: a['fecha']):
        alim = str(ajuste['informe'].get('feeder') or '').upper()
        ultimo[alim] = ajuste['informe']
        fuera.pop(alim, None)                       # calibrado después: ya no está fuera de servicio
        for f, d in (ajuste['informe'].get('fuera_de_servicio') or {}).items():
            fuera[str(f).upper()] = str((d or {}).get('causa') or 'sin medición de cabecera válida')
    FUERA_DE_SERVICIO.clear()
    faltan = {}
    for alimentador in alimentadores:
        informe = ultimo.get(alimentador.upper())
        if alimentador.upper() in fuera:
            # 022:RF-112: sin medición válida se dejó fuera de servicio; no se calibra otra vez ni pasa a las obras.
            FUERA_DE_SERVICIO[alimentador] = fuera[alimentador.upper()]
        elif informe is None:
            faltan[alimentador] = 'nunca calibrado'
        elif not calibracion_valida(informe):
            faltan[alimentador] = str(informe.get('status') or 'no cuadró')
    return faltan


def correr(web: Web, zonal: str | None, *, demanda_dir: Path, periodo: str | None,
           reconvertir: bool, transformadores: bool, tension_pu: float | None,
           bancos: bool, solo: list[str] | None = None, trasladar: Path | None = None,
           reconstruir: list[str] | None = None,
           libros: dict[str, Path] | None = None,
           red: list[str] | None = None, grupo: str | None = None,
           criterio_fijas: str = 'coincidente', set_electrica: str | None = None,
           maximo_mes: list[str] | None = None,
           a_su_maxima: list[str] | None = None, proyecto_existente: str | None = None,
           del_archivo: bool = False, correcciones: list[tuple[str, float]] | None = None,
           maxima: str = 'comun', reconstruidos: frozenset[str] = frozenset(),
           recalibrar_todo: bool = False, topes: dict[str, float] | None = None) -> int:
    red = list(dict.fromkeys(a.strip().upper() for a in red or [] if a.strip()))
    CADENA.empezar('conversion')                                              # 002:RF-50
    if bool(red) == bool(zonal) or (grupo and not red) or (red and reconstruir):
        _error('elija --zonal o --red; --grupo requiere --red y --reconstruir requiere --zonal.')
        return 2
    if len(red) > MAX_ALIMENTADORES_ANALISIS:                                  # 070:RF-57
        _error(f'el análisis por alimentadores es de 1 a {MAX_ALIMENTADORES_ANALISIS}; son {len(red)}: '
              'use el análisis por SET o por sistema eléctrico (--zonal, --set).')
        return 2
    if set_electrica and (not zonal or reconstruir):
        _error('--set va con su --zonal y no admite --reconstruir.')
        return 2
    if len(red) == 1 and grupo and grupo != red[0]:
        _error('un alimentador usa su código como grupo; --grupo solo nombra redes unidas.')
        return 2
    if libros is None:
        try:
            libros, avisos = libros_de_la_demanda(demanda_dir)
        except DemandaError as exc:
            _error(f'{exc}')
            return 2
        for aviso in avisos:
            print(f'  aviso: {aviso}', flush=True)
    # El trabajo de la web que lanzó este proceso (el botón «Recalibrar», el asistente) no se
    # espera: se esperaba a sí mismo y el «Recalibrar» de Chincha no empezó nunca (2026-10-28).
    # 050:RF-54: tampoco el ciclo de aprendizaje, que va en su carril y sin DIgSILENT: la recalibración de TM103
    # (Chincha, 2026-12-04) estuvo parada esperándolo hasta que se canceló a mano.
    propio = os.environ.get('CSG_TRABAJO_PROPIO', '')
    for trabajo in [t for t in web.get('')['jobs'] if t['status'] not in TERMINADOS and t['id'] != propio
                    and not _es_aprendizaje(t)]:
        print(f"Esperando «{trabajo['title']}»…", flush=True)
        web.esperar(trabajo)
    if not web.get('').get('loaded'):
        print('Cargando la fuente…', flush=True)
        if not _terminado(web.esperar(web.post('/load'))):
            return 2
    grupo = nombre_del_grupo(zonal, red=red, grupo=grupo, set_electrica=set_electrica)
    # 101:RF-17: un proyecto que ya está en DIgSILENT (también el convertido en otro espacio, 018:RF-18) se calibra tal
    # cual: nunca se convierte ni se importa. LL202 (27-11) no estaba en el registro del espacio y se habría reimportado.
    proyecto = proyecto_existente or (web.get('').get('pf_projects') or {}).get(grupo)
    if proyecto_existente and reconvertir:
        _error('--proyecto calibra un proyecto existente: no admite --reconvertir.')
        return 2
    # 022:RF-115 (Chincha, 2026-12-04): el vínculo nombraba un proyecto que ya no estaba en DIgSILENT, la cola pasó a
    # otro Chincha con --proyecto y este tomó por diferencias la red de la fuente (SET nueva, SED movidas, sin vuelta
    # atrás) cuando solo se pedía recalibrar. Sin vínculo (LL202, 101:RF-17) se sigue como siempre.
    vinculado = (web.get('').get('pf_projects') or {}).get(grupo)
    if proyecto_existente and vinculado and vinculado != proyecto_existente:
        _error(f'{grupo} está vinculado a {vinculado} en este espacio y {proyecto_existente} es otro proyecto del '
              'mismo sistema: no se actualiza ni se recalibra. Vincule el que corresponde o importe uno nuevo con '
              '--reconvertir.', flush=True)
        return 2
    existia = proyecto is not None and not reconvertir
    if proyecto is None or reconvertir:
        if 'medidores' in libros:
            # 022:RF-97: la tabla de equivalencias, antes de convertir: el alimentador sin medidor de cabecera está fuera
            # de servicio y la conversión del sistema lo deja fuera.
            web.post('/demanda/medidores/path', json={'path': str(libros['medidores'])})
        try:
            grupo, proyecto = _convertir_e_importar(web, red=red, zonal=zonal, set_electrica=set_electrica,
                                                    grupo=grupo, proteger=not reconvertir)
        except NoSeImporta as exc:
            _error(f'{exc}', flush=True)
            return 2
        if proyecto is None:
            return 2
    print(f'Proyecto: {proyecto}', flush=True)
    # 002:RF-48: un proyecto ya importado no se convierte de nuevo; se dice en el registro.
    CADENA.anotar('conversion', 'hecho', proyecto=proyecto,
                  nota='ya importado: se actualiza por diferencias' if existia else 'convertido e importado')
    por_actualizacion = existia and solo is None                       # 022:RF-111: sin --alimentadores
    if existia:
        # 022:RF-100 a RF-104: el proyecto ya importado toma por diferencias el archivo que se acaba de convertir, sin
        # reconvertir; solo se recalibran los alimentadores que cambian, y los demás se quedan como están.
        cambios = actualizar_red_del_proyecto(web, proyecto)
        if cambios is None:
            return 2
        # 028:RF-47: con --recalibrar-todo, todos; Pisco (2026-12-04, máxima propia de 2026) se quedó en los 7 que cambiaban.
        if solo is None and cambios.get('tocados') and not recalibrar_todo:
            solo = sorted(cambios['tocados'])
            print(f"  Se recalibran solo los que cambian: {', '.join(solo)}", flush=True)
    # 086:RF-13: aquí pasan importar, retomar y la vuelta de ``--reconstruir``: al retomar no se verificaba
    # y la calibración decía «no está verificado» o dejaba fuera a sus alimentadores. Lo que se va a
    # reconstruir no: se verifica lo nuevo en su vuelta.
    if not reconstruir and _caso_base_verificado(web, proyecto, grupo):
        if proyecto_existente:                                                 # 101:RF-17: nunca se reimporta
            _error(f'el proyecto {proyecto} no está en DIgSILENT: con --proyecto no se convierte ni se importa '
                  'de nuevo.', flush=True)
            return 2
        # 018:RF-17: el vínculo nombra un proyecto que ya no está en DIgSILENT. PE10 de prueba (2026-11-10): el DGS
        # de antes es de otra ejecución y la web no lo deja importar (SOURCE_RUN_MISMATCH); se convierte de nuevo
        # desde la fuente cargada, que da el mismo DGS, y se importa. No se borra nada: el anterior ya no existe.
        print(f'Se convierte e importa de nuevo {grupo}.', flush=True)
        if not web.get('').get('loaded') and not _terminado(web.esperar(web.post('/load'))):
            return 2
        anterior = proyecto
        # 005:RF-24: el vinculado ya no está, pero otra versión del grupo en la carpeta sí, y la 005:RF-22 la borraría.
        try:
            grupo, proyecto = _convertir_e_importar(web, red=red, zonal=zonal, set_electrica=set_electrica,
                                                    grupo=grupo, proteger=not reconvertir)
        except NoSeImporta as exc:
            _error(f'{exc}', flush=True)
            return 2
        if proyecto is None or proyecto == anterior:
            _error(f'la importación de {grupo} no dejó un proyecto nuevo en DIgSILENT.')
            return 2
        print(f'Proyecto: {proyecto}', flush=True)
        if _caso_base_verificado(web, proyecto, grupo):
            _error(f'el proyecto recién importado {proyecto} no se encuentra en DIgSILENT.')
            return 2
    if trasladar is not None and trasladar_operador(web, proyecto, trasladar):              # 028:RF-49
        return 2
    a_recalibrar, por_revisar = sin_cuadrar_de_la_cadena(CADENA)               # 091:RF-47, antes de empezar
    CADENA.empezar('calibracion')                                              # 002:RF-50
    CADENA.anotar('calibracion', 'en_curso', recalibrados_por_cuadre=sorted({*a_recalibrar, *por_revisar}))
    if por_revisar:
        print('  Siguen sin cuadrar tras recalibrarlos por su cuadre: ' + ', '.join(por_revisar)
              + ': calibración por revisar (no se recalibran otra vez).', flush=True)
    for tipo in TIPOS_DEMANDA:
        if tipo in libros:
            print(f'  {TIPOS_DEMANDA[tipo]}: {libros[tipo]}', flush=True)
            web.post(f'/demanda/{tipo}/path', json={'path': str(libros[tipo])})
    # 025:RF-28, RF-34: el índice por año de la cabecera, el mismo que ve el operador.
    if not _terminado(web.esperar(web.post('/demanda/cabecera/indexar'))):
        return 2
    # 039:RF-30: la corrección de un medidor de cabecera (039:RF-26), como en 2.2, antes de buscar la máxima: factor y
    # valor absoluto desde enero del año del periodo. LL202 (L-LL122, 27-11): su hoja estaba en décimas de kW.
    for medidor, factor in correcciones or []:
        desde = f'{periodo[:4]}-01' if periodo and periodo[:4].isdigit() else ''
        web.put('/demanda/cabecera/correccion', json={
            'medidor': medidor, 'factor': factor, 'absoluto': True, 'desde': desde,
            'motivo': 'registrado por sistema_web.py (--corregir-cabecera)'})
        print(f'  corrección de {medidor}: ×{factor:g} y valor absoluto' + (f' desde {desde}' if desde else ''),
              flush=True)
    if 'clientes' in libros:
        if not _terminado(web.esperar(web.post('/demanda/clientes/indexar'))):
            return 2
    sistema = web.get('/demanda/sistema', params={'project': proyecto, 'todos': bool(red)})['sistema']
    if sistema is None:
        _error(f'no se encontraron los alimentadores del proyecto {proyecto}.')
        return 2
    if red and set(red) != {a.upper() for a in sistema['alimentadores']}:
        _error(f'los alimentadores de {proyecto} no coinciden con --red.')
        return 2
    if por_actualizacion and not recalibrar_todo:
        # 022:RF-111 (Pisco, 2026-12-03): además de los que cambian, los que no tienen una calibración válida, en ningún
        # espacio. El 03-12 se recalibraron solo los 7 que cambiaban, y PA110 (sin validar el 01-12) y AL107, SI114,
        # PA218 y PI101 (nunca calibrados) se quedaron así, rotulados «sin medidor». Lo que ya vale no se repite.
        faltan = sin_calibracion_valida(proyecto, list(sistema.get('medidores') or {}))
        # 091:RF-47 (Ica, 2026-12-08): una calibración «válida» cuyo cuadre no cuadró no vale: se recalibra una vez.
        con_medidor = {a.upper(): a for a in sistema.get('medidores') or {}}
        for a in a_recalibrar:
            if a.upper() in con_medidor and con_medidor[a.upper()] not in faltan:
                faltan[con_medidor[a.upper()]] = 'no cuadró con su máxima'
        nuevos = {a: m for a, m in faltan.items() if a.upper() not in {s.upper() for s in solo or []}}
        if nuevos:
            print('  Sin una calibración válida, se calibran también: '
                  + ', '.join(f'{a} ({m})' for a, m in sorted(nuevos.items())), flush=True)
        if solo is None and not faltan:
            print('  Todos los alimentadores con medidor tienen una calibración válida y la red no cambió: no se '
                  'recalibra (--recalibrar-todo para rehacerla).', flush=True)
            CADENA.anotar('calibracion', 'hecho', proyecto=proyecto, nota='al día: ninguno que recalibrar')
            return 0
        solo = sorted({*(solo or []), *faltan})
    # ``solo``: una parte del sistema, con el resto en los mismos flujos y la demanda del
    # archivo, para aislar qué alimentador impide converger (Chincha, 2026-10-18).
    # 028:RF-41: la máxima se busca con todos los medidores del sistema, y solo el plan se limita a los elegidos.
    # Pisco (2026-11-05): con solo los de AL299 y PA297 el instante salió el 10-abr 12:00, el registro de maniobra
    # que 028:RF-39 descarta con todos, y no el del sistema (23-ene 12:15).
    elegidos = {a.upper() for a in solo or []}
    # 039:RF-7, RF-8: los marcados con «máximo del mes»; los demás, el criterio general.
    por_alimentador = {a.upper(): 'maximo_mes' for a in maximo_mes or []}
    # 039:RF-16: los clientes a su máxima; sin --a-su-maxima, la web usa los guardados en el espacio.
    con_a_su_maxima = {} if a_su_maxima is None else {'a_su_maxima': list(a_su_maxima)}
    pares = [{'alimentador': a, 'medidor': m}
             for a, ms in sistema['medidores'].items() for m in ms]
    if elegidos and not elegidos & {p['alimentador'].upper() for p in pares}:
        _error(f"ninguno de {', '.join(sorted(elegidos))} tiene medidor en el sistema.")
        return 2
    print(f"{sistema['grupo']}: {len(sistema['alimentadores'])} alimentadores, "
          f"{len({p['alimentador'] for p in pares})} con medidor", flush=True)
    if not pares:
        print('Ningún alimentador del sistema tiene medidor: no hay qué calibrar.')
        CADENA.error('ningún alimentador del sistema tiene medidor: no hay qué calibrar')
        return 2
    # 022:RF-88: dónde está cada central del libro, con la propuesta del perfil, como la ve
    # el operador en la web (la de Nasca en el tramo de NA295; CT_PEDREG en su barra).
    centrales = web.get('/demanda/centrales').get('centrales') or []
    # 021:RF-25, RF-33: la central de un alimentador del sistema (la de Nasca en NA295), con sus
    # tres medidores y su barra, del perfil: sin ella NA295 se calibraba con su cabecera, que
    # es la demanda menos la generación (usuario, 2026-10-28).
    from convertersmartgrid.aplicacion.escaneo import nodo_de_central
    from convertersmartgrid.dominio.perfil_empresa import PerfilError, centrales_termicas, datos_perfil

    # 028:RF-15: lo que hay en DIgSILENT (centrales y bancos puestos a mano) antes de calibrar;
    # la central del perfil sin barra toma la de su generador.
    # 028:RF-52: aquí solo se lee; los equipos del operador que no operan se ponen en operación al aplicar la calibración,
    # en el mismo trabajo y justo antes de calibrar.
    CADENA.empezar('escaneo')                                                  # 002:RF-50
    estado = web.esperar(web.post('/powerfactory/escanear', json={
        'project': proyecto, 'feeders': sistema['alimentadores']}))
    if not _terminado(estado):
        CADENA.error(str(estado.get('error') or estado.get('status')))
        return 2
    escaneo = estado.get('result') or {}
    CADENA.anotar('escaneo', 'hecho', trabajo=estado.get('id'), alimentadores=len(escaneo.get('resumen') or {}))
    CADENA.actual = 'calibracion'
    for a, r in (escaneo.get('resumen') or {}).items():
        if (r['generadores'] or r['bancos'] or r['cargas_cambiadas']
                or r.get('tramos_nuevos') or r.get('tramos_cambiados')):
            print(f"  escaneo {a}: {cuenta(r['generadores'], 'generador', 'generadores')}, "
                  f"{cuenta(r['bancos'], 'banco', 'bancos')}, "
                  f"{cuenta(r['cargas_cambiadas'], 'carga cambiada', 'cargas cambiadas')}, "
                  f"{cuenta(r.get('tramos_nuevos', 0), 'tramo nuevo', 'tramos nuevos')}, "
                  f"{cuenta(r.get('tramos_cambiados', 0), 'tramo cambiado', 'tramos cambiados')} a mano por el "
                  'operador (lo del archivo nuevo va en «Red actualizada»)', flush=True)
    try:
        perfil = centrales_termicas(datos_perfil())
    except PerfilError:
        perfil = {}
    del_perfil = {}
    for a, c in perfil.items():
        if a.upper() not in {x.upper() for x in sistema['alimentadores']}:
            continue
        nodo = c.get('nodo') or nodo_de_central(escaneo, a)
        if nodo:
            del_perfil[a] = {**c, 'nodo': nodo}
        else:
            print(f'  aviso: la central de {a} del perfil no tiene barra ni generador en DIgSILENT; '
                  'se calibra sin ella', flush=True)
    for a in sistema['alimentadores']:
        if a not in del_perfil and nodo_de_central(escaneo, a):
            print(f'  aviso: {a} tiene un generador en {nodo_de_central(escaneo, a)} sin medidores de '
                  'central en el perfil; elíjalos en la web para calibrar por zonas', flush=True)
    ya = {p['medidor'] for p in pares}
    for a, c in del_perfil.items():
        for m in (c['generacion'], c['llegada'], c['salida']):
            if m not in ya:
                pares.append({'alimentador': f'Central {a}', 'medidor': m})
        print(f"  central de {a} en la barra {c['nodo']}: {c['generacion']}, {c['llegada']}, {c['salida']}",
              flush=True)
    del_sistema = {a.upper() for a in sistema['alimentadores']}
    tramo = {c['medidor']: c['tramo'] for c in centrales
             if c.get('tramo') and c['tramo'].upper() in del_sistema}
    for c in centrales:
        print(f"  central {c['medidor']} ({c['set'] or 'sin SET'}, {c['kv']} kV): "
              + (f"en el tramo de {c['tramo']}" if c.get('tramo') else 'en la barra'), flush=True)
    # 028:RF-27, RF-28: un sistema, por barra; un proyecto de alimentadores, su único instante común.
    # 086:RF-126: con ``--maxima propia``, cada alimentador en su propia máxima (no coincidente), en los tres análisis:
    # la búsqueda sin barra, sin instante común y sin coincidente, la misma que pide la web; sus fijas, en el instante
    # de la máxima de su alimentador (039:RF-1). El usuario lo pidió el 2026-12-01 para el sistema Ica.
    comun = maxima != 'propia'
    maxima = web.esperar(web.post('/demanda/cabecera/buscar', json={
        'medidores': pares, 'periodo': periodo, 'por_barra': not red and comun, 'centrales_tramo': tramo,
        # 028:RF-31: un sistema entero, en el instante común de sus barras de 60 kV; 070:RF-60: una SET, su barra.
        'sistema_60kv': not red and not set_electrica and comun,
        'coincidente': bool(red) and comun, 'centrales': {a: {k: c[k] for k in ('generacion', 'llegada', 'salida')}
                                                          for a, c in del_perfil.items()},
        # 039:RF-43: el balance de cada medidor con los kVA de sus SED los toma del DGS del proyecto si no hay fuente.
        'project': proyecto, 'topes': dict(topes or {})}))                       # 022:RF-116
    if not _terminado(maxima):
        return 2
    res = maxima.get('result') or {}
    for b in sorted(res.get('barras', []),
                    key=lambda x: (x.get('set', ''), not x.get('alta'), -float(x.get('kv') or 0))):
        trafos = b.get('transformadores') or {}
        medidos = ' + '.join(f'{m} ({trafos[m]})' if trafos.get(m) else m
                             for m in b.get('medidores') or [])
        kw = 'sin registro' if b.get('kw') is None else f"{b['kw']:,.1f} kW"
        centrales_b = b.get('centrales') or []
        print(f"  barra {b['clave']}: {kw} el {b['fecha']} [{medidos}]"
              + (f" en el instante de {b['de_alta']}" if b.get('de_alta') else '')
              + (f"; centrales {', '.join(c['medidor'] for c in centrales_b)}" if centrales_b else '')
              + (f" ({', '.join(b['alimentadores'])})" if b.get('alimentadores') else ''), flush=True)
    for aviso in res.get('avisos', []):
        print(f'  aviso: {aviso}', flush=True)
    # Los de una central («Central NA295», 022:RF-88) solo traen su curva al mismo instante:
    # no son cabeceras de alimentador y el plan los rechazaba (PROJECT_BINDING_FEEDER_MISMATCH,
    # Nasca, 2026-10-27), como ya los deja fuera la web al elegir los del ajuste.
    # 022:RF-112 (Nasca, 2026-12-03): los elegidos sin medida válida (PU202 y PU203, sin registro en el instante del
    # sistema) también van al plan, que los deja fuera de servicio con su causa. Fuera de la lista, el plan recibía una
    # lista vacía, la tomaba por «todos» y paraba en los tres medidores de la central de NA205.
    medidores = [x['medidor'] for x in res.get('resultados', [])
                 if x.get('medidor') and not str(x.get('alimentador') or '').lower().startswith('central ')
                 and (not x.get('error') or (elegidos and str(x.get('alimentador') or '').upper() in elegidos))
                 and (not elegidos or str(x.get('alimentador') or '').upper() in elegidos)]        # 028:RF-41
    if elegidos and not medidores:
        print(f"Ninguno de {', '.join(sorted(elegidos))} tiene medidor en la máxima: no hay nada que calibrar.",
              flush=True)
        return 0
    if reconstruir:
        # 022:RF-57 a RF-61: con las medidas de esta máxima, se reconvierte uniendo cada uno a
        # la red de su vecino, se importa de nuevo y se calibra el proyecto nuevo.
        medidas = medidas_de(res)
        pedidos = {a: medida_de(a, medidas, res.get('barras', [])) for a in reconstruir}
        print(f'Reconstruir por medida: {pedidos}', flush=True)
        estado = web.esperar(web.post('/convert/sistema', json={
            'zonales': [zonal], 'reconstruir': pedidos, 'medidas_kw': medidas}))
        resultado = estado.get('result') or {}
        if estado['status'] != 'done' or resultado.get('status') != 'ok':
            _error(f"{resultado.get('error') or estado.get('error')}")
            return 2
        for r in ((resultado.get('estructura') or {}).get('reconstrucciones') or []):
            print(f"  {r['texto']}", flush=True)
        estado = web.esperar(web.post('/powerfactory/flow', json={'feeders': [resultado['group']]}))
        print(f"DIgSILENT: {estado['status']} {(estado.get('result') or {}).get('lines')}", flush=True)
        if not _terminado(estado):
            return 2
        return correr(web, zonal, demanda_dir=demanda_dir, periodo=periodo, reconvertir=False,
                      transformadores=transformadores, tension_pu=tension_pu, bancos=bancos,
                      solo=solo, libros=libros, criterio_fijas=criterio_fijas, maximo_mes=maximo_mes,
                      a_su_maxima=a_su_maxima, maxima='propia' if not comun else 'comun',
                      reconstruidos=reconstruidos | frozenset(reconstruir), topes=topes)
    if 'clientes' in libros and 'suministros' in libros and (not periodo or len(periodo) == 7):
        # Con un año entero no hay un mes que cruzar aquí: el plan cruza cada alimentador
        # con el libro del mes de su máxima (025:RF-10). Como el front (035:RF-1), con la
        # máxima de cada alimentador: así usa el libro de su mes o el anterior (035:RF-17).
        # Solo con el periodo, SM298 (2026-10-29) paraba: no hay libro de clientes de 2026-10.
        del_sistema = {a.upper() for a in sistema['alimentadores']}
        maximas = {x['alimentador']: {k: x.get(k) for k in ('fecha', 'kw', 'kvar', 'fp')}
                   for x in res.get('resultados', [])
                   if not x.get('error') and x.get('fecha')
                   and str(x.get('alimentador') or '').upper() in del_sistema}
        web.post('/demanda/clientes/cruzar', json={
            'alimentadores': sistema['alimentadores'], 'periodo': periodo,
            'criterio': criterio_fijas, 'criterio_por_alimentador': por_alimentador, **con_a_su_maxima,
            **({'maximas': maximas} if maximas else {})}, timeout=PLAZO_SINCRONO_S)              # 086:RF-139
    # El vínculo exige que la última relectura de DIgSILENT vea el proyecto (spec 018): tras
    # importar, Chincha (2026-10-18) dio PROJECT_BINDING_PROJECT_MISMATCH sin ella.
    if not _terminado(web.esperar(web.post('/powerfactory/projects'))):
        return 2
    plan = web.post('/demanda/ajuste/plan', json={
        'project': proyecto, 'job_id': maxima['id'], 'medidores': medidores,
        'completar_bancos': bancos, 'tension_fuente_pu': tension_pu,
        # 083:RF-31: sin la opción de simular antes, el guion cambia los transformadores en la misma pasada.
        'transformadores_automaticos': not transformadores,
        'centrales': del_perfil, 'criterio_fijas': criterio_fijas,             # 039:RF-1
        'criterio_por_alimentador': por_alimentador, **con_a_su_maxima,        # 039:RF-8, RF-16
        'transformadores_del_archivo': del_archivo,                             # 101:RF-16
        'recalibrar_todo': recalibrar_todo},                                    # 028:RF-47
        timeout=PLAZO_SINCRONO_S)                                              # 086:RF-139
    for aviso in plan.get('avisos', []):
        if 'por su banco propio' not in aviso:  # las fijas compensadas por su banco, una por cliente: no se repiten
            print(f'  aviso: {aviso}', flush=True)
    if not plan.get('token') and plan.get('al_dia'):
        # 028:RF-47: todos calibrados ya con la misma medida: nada que calibrar; sigue (a «Con proyecto», si se pidió).
        print(f"Calibración: al día ({', '.join(plan['al_dia'])}); no se repite.", flush=True)
        CADENA.anotar('calibracion', 'hecho', proyecto=proyecto, nota=f"al día: {', '.join(plan['al_dia'])}")
        return 0
    # 022:RF-96: el que mide más de lo que su red puede dar se reconstruye por medida sin que se pida, una vez: en
    # Chincha (2026-12-01) TM106 medía 3 420 kW con 11 kW de red en la fuente y su red estaba en TM104.
    # Solo con un donante de su misma SET: en Nasca (2026-12-01) LL203 medía 30 MW por su medidor, no por otra red.
    auto = sorted({str(x['alimentador']) for x in plan.get('red_insuficiente') or []
                   if x.get('alimentador') and x.get('donantes')
                   and str(x['alimentador']).upper() not in {r.upper() for r in reconstruidos}})
    if auto and zonal and not red and not set_electrica:
        print(f"Reconstrucción por medida, sin pedirla: {', '.join(auto)}", flush=True)
        return correr(web, zonal, demanda_dir=demanda_dir, periodo=periodo, reconvertir=False,
                      transformadores=transformadores, tension_pu=tension_pu, bancos=bancos, solo=solo,
                      reconstruir=sorted(set(reconstruidos) | set(auto)), libros=libros, criterio_fijas=criterio_fijas,
                      maximo_mes=maximo_mes, a_su_maxima=a_su_maxima,
                      proyecto_existente=proyecto_existente, del_archivo=del_archivo, correcciones=correcciones,
                      maxima='propia' if not comun else 'comun', reconstruidos=reconstruidos | frozenset(auto),
                      topes=topes)
    # 022:RF-116 (Chincha, 2026-12-04): PE104 y PN106 medían en febrero lo que hoy lleva también la SET CHN, que empezó a
    # medir en julio, y su red de la fuente vigente no puede darlo; sin un vecino que lleve su red, su máxima propia se
    # busca otra vez, una vez, tras su último registro por encima de lo que esa red da a su placa: con el límite de la
    # carga cíclica, PE104 quedaba en 4 956 kW el 21 de julio, aún con la red de antes; con su placa, 2 391 kW en
    # septiembre, la de su red de hoy.
    # 022:RF-118: también el que ya se reconstruyó con la red de su vecino y sigue sin caber (TM103 con la de TM104).
    ya = {r.upper() for r in reconstruidos}
    nuevos = {str(x['medidor']): float(x['capacidad_kw']) for x in plan.get('red_insuficiente') or []
              if (not x.get('donantes') or str(x.get('alimentador') or '').upper() in ya)
              and x.get('medidor') and x.get('capacidad_kw') and str(x['medidor']) not in (topes or {})}
    if nuevos and not comun:
        print('Máxima propia en la ventana más reciente en que le basta lo que su red da a su placa: '
              + ', '.join(f'{m} ({kw:,.0f} kW)' for m, kw in sorted(nuevos.items())), flush=True)
        return correr(web, zonal, demanda_dir=demanda_dir, periodo=periodo, reconvertir=False,
                      transformadores=transformadores, tension_pu=tension_pu, bancos=bancos, solo=solo,
                      set_electrica=set_electrica, libros=libros, criterio_fijas=criterio_fijas,
                      maximo_mes=maximo_mes, a_su_maxima=a_su_maxima, proyecto_existente=proyecto_existente,
                      del_archivo=del_archivo, maxima='propia', reconstruidos=reconstruidos,
                      recalibrar_todo=recalibrar_todo, topes={**(topes or {}), **nuevos})
    token = plan.get('token')
    if not token:
        # 022:RF-117: ninguno que calibrar y nada que repetir (ya con su tope o sin red que lo dé).
        _error('ningún alimentador se puede calibrar: ' + ', '.join(
            f"{x.get('alimentador')} ({float(x.get('medido_kw') or 0):,.0f} kW medidos, su red da "
            f"{float(x.get('capacidad_kw') or 0):,.0f} kW)" for x in plan.get('red_insuficiente') or []), flush=True)
        return 2
    ultimo = None
    if transformadores:
        # 022:RF-62: los de todos los alimentadores y una sola recalibración del proyecto.
        sim = web.esperar(web.post(f'/demanda/ajuste/{token}/simular'))
        if not _terminado(sim):
            return 2
        pedidos = _transformadores_pedidos(sim)
        if pedidos:
            ultimo = web.esperar(web.post(f'/demanda/ajuste/{token}/transformadores',
                                          json={'por_alimentador': pedidos}))
    if ultimo is None:
        ultimo = web.esperar(web.post(f'/demanda/ajuste/{token}/aplicar'))
    print(f"Calibración: {ultimo['status']} {ultimo.get('error') or ''}", flush=True)
    if not _terminado(ultimo):
        return 2
    # 083:RF-8: sin calibración válida y con SED fijas por encima de su transformador, se piden sin esperar a la opción.
    validos, fallidos = _resumen(ultimo)                 # una vez: imprime, y el resumen salía repetido
    if not transformadores and fallidos and (pedidos := _transformadores_pedidos(ultimo)):
        print('Sin calibración válida y con SED fijas sobre su transformador: se cambian y se repite.', flush=True)
        ultimo = web.esperar(web.post(f'/demanda/ajuste/{token}/transformadores', json={'por_alimentador': pedidos}))
        print(f"Calibración: {ultimo['status']} {ultimo.get('error') or ''}", flush=True)
        if not _terminado(ultimo):
            return 2
        validos, fallidos = _resumen(ultimo)
    _escribir_resumen(ultimo)
    print(f'{cuenta(validos, "válido", "válidos")}, {fallidos} con fallos.')
    # 022:RF-112: Nasca (2026-12-04) solo tenía por calibrar PU202 y PU203, los dos sin medida de cabecera y fuera de
    # servicio; «0 válidos, 0 con fallos» paraba el sistema antes de las cargas nuevas aunque nada había fallado.
    rc = 0 if (validos or FUERA_DE_SERVICIO or SOLO_RED) and not fallidos else 1
    CADENA.anotar('calibracion', 'hecho' if rc == 0 else 'con_fallos', proyecto=proyecto, trabajo=ultimo.get('id'),
                  validos=validos, fallidos=fallidos, sin_validar=list(SIN_VALIDAR),
                  operacion=((ultimo.get('result') or {}).get('operacion') or {}).get('corregidos') or [])
    return rc


def aplicar_cargas_nuevas(web: Web, proyecto: str, feeders: list[str], libro: Path) -> int:
    """El paso 3 de la web con el libro de cargas nuevas, solo en esos alimentadores (007:RF-40, 042:RF-31).

    Pisco de prueba (2026-11-07): «Con proyecto» respondió «Ningún alimentador marcado tiene cargas nuevas aplicadas»
    porque el proyecto recién calibrado aún no las tenía. La base es el último ajuste guardado del proyecto, como en la web.
    """
    CADENA.empezar('cargas_nuevas')                                           # 002:RF-50
    ajuste = (web.get('/demanda/ajuste/ultimo', params={'project': proyecto}) or {}).get('ajuste') or {}
    if not ajuste.get('id'):
        print(f'{proyecto}: sin ajuste guardado: calibre antes de aplicar cargas nuevas.', flush=True)
        CADENA.error('sin ajuste guardado: calibre antes de aplicar cargas nuevas')
        return 1
    with Path(libro).open('rb') as fh:
        plan = web.post('/lote/plan', data={'project': proyecto, 'feeders': list(feeders), 'ajuste_job_id': ajuste['id']},
                        files={'create_file': (Path(libro).name, fh)})
    for aviso in plan.get('avisos') or []:
        print(f'  aviso: {aviso}', flush=True)
    for error in plan.get('row_errors') or []:
        print(f'  error del libro: {error}', flush=True)
    if not plan.get('applicable'):
        print(f'{proyecto}: el plan de cargas no es aplicable; no se aplica nada.', flush=True)
        CADENA.error('el plan de cargas no es aplicable: ' + '; '.join(map(str, plan.get('row_errors') or []))[:1500])
        return 1
    # 007:RF-29: el guion solo crea las de los alimentadores marcados; el libro trae las de todos (107 en Pisco).
    marcados = {str(f).strip().upper() for f in feeders}
    suyas = [n for n in plan.get('nuevas') or [] if str(n.get('alimentador') or '').strip().upper() in marcados]
    print(f"{proyecto}: {len(suyas)} cargas nuevas de {', '.join(feeders)} (de {plan.get('n_nuevas', len(suyas))} del libro); "
          'se aplican', flush=True)
    estado = web.esperar(web.post(f"/lote/{plan['token']}/apply"), limite_s=6 * 3600)
    print(f"Cargas nuevas: {estado['status']}" + (f" — {estado.get('error')}" if estado.get('error') else ''), flush=True)
    if estado['status'] != 'done':
        CADENA.error(str(estado.get('error') or estado['status']))
        return 1
    CADENA.anotar('cargas_nuevas', 'hecho', trabajo=estado.get('id'), cargas=len(suyas))
    # 042:RF-152: lo que el guion midió en «Con proyecto» tras el bloque; ``con_proyecto_tras_bloque`` decide con ello.
    BLOQUE['verificado'] = ((estado.get('result') or {}).get('informe') or {}).get('con_proyecto_verificado')
    return 0


#: 042:RF-152: la verificación de «Con proyecto» de la última aplicación del bloque en esta corrida.
BLOQUE: dict = {'verificado': None}


def con_proyecto_tras_bloque(web: Web, proyecto: str, feeders: list[str], verificado: dict | None, *,
                             rehacer_obras: bool = False, **kw) -> int:
    """042:RF-153: tras actualizar el bloque de cargas nuevas, los alimentadores que ya tienen obras en «Con proyecto»
    no reabren la escalera: se dice si el caso converge, con lo que diga DIgSILENT si no, y las obras no se tocan; los
    que no tienen ninguna (desde cero) siguen el flujo normal con su escalera.

    Usuario (Pisco, 2026-12-07): «en caso con proyecto déjalos los proyectos u obras, solo verifica si converge, ya no
    hagas cambios» y «cada vez que actualicemos las cargas nuevas en bloque así debe ser la metodología, pero si es
    desde cero continúa el flujo como está en el conversor con su escalera normal». Sin verificación (una web anterior)
    o con ``--rehacer-obras``, que lo pide el operador, el flujo de siempre para todos."""
    if not verificado or rehacer_obras:
        return con_proyecto(web, proyecto, feeders, **({'rehacer_obras': True} if rehacer_obras else {}), **kw)
    con_obras = {f: o for f, o in (verificado.get('con_obras') or {}).items() if f in feeders}
    desde_cero = [f for f in feeders if f not in con_obras]
    # 042:RF-155: el que no tiene obras y con el bloque converge dentro de la norma no sube la escalera: solo se verifica.
    # Nasca (2026-12-08): la retoma relanzaba «desde cero» a LL202, LL204, NA102 y NA101, ya medidos la noche anterior.
    medidos = set(verificado.get('estados') or {})
    if verificado.get('converge') and not verificado.get('norma_error') and medidos:
        fuera_todos = verificado.get('fuera_de_norma') or {}
        cumplen_sin_obras = [f for f in desde_cero if f in medidos and f not in fuera_todos]
        if cumplen_sin_obras:
            print(f'«{verificado.get("caso") or "Con proyecto"}» converge y cumple la norma sin obras en '
                  f'{", ".join(cumplen_sin_obras)}: solo se verifican', flush=True)  # 042:RF-155
            desde_cero = [f for f in desde_cero if f not in cumplen_sin_obras]
            if not con_obras and not desde_cero:
                CADENA.empezar('con_proyecto')                                    # 002:RF-50
                CADENA.anotar('con_proyecto', 'hecho', solo_verificado=True, alimentadores=cumplen_sin_obras,
                              converge=True)
                return 0
    # 042:RF-154: los que tienen obras y, con el bloque nuevo, quedan fuera de norma siguen la escalera desde ellas.
    fuera = ({f: m for f, m in (verificado.get('fuera_de_norma') or {}).items() if f in con_obras}
             if verificado.get('converge') else {})
    rc = 0
    if con_obras:
        CADENA.empezar('con_proyecto')                                        # 002:RF-50
        caso = verificado.get('caso') or 'Con proyecto'
        for f, obras in con_obras.items():
            print(f'  {f}: ya tiene sus obras ({", ".join(obras)}): no se tocan', flush=True)
        if verificado.get('converge') and fuera:
            # Nasca (2026-12-07): NA205 tenía obras, convergía y quedó al 248 %; solo verificar lo dejaba así.
            for f, motivo in fuera.items():
                print(f'  {f}: fuera de norma con el bloque nuevo ({motivo}): la escalera sigue desde sus obras, sin '
                      'rehacerlas ni quitarlas', flush=True)
            en_norma = [f for f in con_obras if f not in fuera]
            if en_norma:
                print(f'«{caso}» converge y cumple la norma en {", ".join(en_norma)}: solo se verifican', flush=True)
            if verificado.get('norma_error'):
                print(f"  la norma no se pudo medir en todos: {verificado['norma_error']}", flush=True)
            return con_proyecto(web, proyecto, list(fuera) + desde_cero, desde_sus_obras=True, **kw)
        if verificado.get('converge'):
            print(f'«{caso}» converge con el bloque nuevo y sus obras; la escalera no se reabre en '
                  f'{", ".join(con_obras)}', flush=True)
            if verificado.get('norma_error'):
                print(f"  la norma no se pudo medir: {verificado['norma_error']}", flush=True)
            CADENA.anotar('con_proyecto', 'hecho', solo_verificado=True, alimentadores=list(con_obras),
                          converge=True)
        elif desde_cero:
            # Las cargas de los que empiezan de cero aún no tienen obra: su escalera es la que debe hacerlo converger.
            # 087:RF-91: la escalera de la web reabre la de uno de ellos si una carga suya es la que impide converger.
            print(f'«{caso}» aún no converge; las obras de {", ".join(con_obras)} se conservan y sigue la escalera '
                  f'de {", ".join(desde_cero)}; si una carga de ellos impide converger, su escalera se reabre para ella '
                  'desde sus obras', flush=True)
        else:
            mensajes = '; '.join(map(str, verificado.get('mensajes') or [])) or 'sin mensajes de DIgSILENT'
            print(f'«{caso}» no converge con el bloque nuevo: {mensajes}. Las obras no se cambian: revíselo o '
                  'relance con --rehacer-obras.', flush=True)
            CADENA.error(f'«{caso}» no converge con el bloque nuevo: {mensajes}'[:1500])
            rc = 1
    if desde_cero:
        print(f'Desde cero, por la escalera: {", ".join(desde_cero)}', flush=True)
        rc = con_proyecto(web, proyecto, desde_cero, **kw)
    return rc


def con_proyecto(web: Web, proyecto: str, feeders: list[str], *, tipo_cambio: float | None = None,
                 capex: str | None = None, rehacer_obras: bool = False, obra_integral: bool = False,
                 solo_conjunto: bool = False, desde_sus_obras: bool = False) -> int:
    """042:RF-31: «Con proyecto» del sistema ya calibrado, sin nadie mirando, y su estadística (081:RF-72).

    Pisco (2026-11-03): el usuario pidió que lo que falta se lance y cierre solo. Si ya corre un «Con proyecto»
    de ese proyecto, se espera a él en vez de lanzar otro; uno ya terminado no se adopta: se lanza de nuevo.
    """
    inicio = time.strftime('%Y-%m-%dT%H:%M:%S')
    CADENA.empezar('con_proyecto')                                            # 002:RF-50
    trabajo = None
    for j in reversed(web.get('').get('jobs') or []):
        if j.get('kind') == 'obras_con_proyecto' and proyecto in str(j.get('title')) and j.get('status') in (
                'queued', 'running'):
            trabajo = j
            break
    if trabajo is None:
        print(f'«Con proyecto» de {proyecto}: se lanza para {", ".join(feeders)}', flush=True)
        trabajo = web.post('/pf/obras/con-proyecto', json={
            'project': proyecto, 'feeders': feeders,
            # 087:RF-54: a la obra integral sin repetir la escalera ya hecha (usuario, 2026-11-04, CHI291).
            **({'directo_set_nueva': True} if obra_integral else {'escalera_primero': True}),
            **({'tipo_cambio': tipo_cambio} if tipo_cambio else {}), **({'capex': capex} if capex else {}),
            **({'rehacer_obras': True} if rehacer_obras else {}),
            # 042:RF-154: sus obras se quedan; la escalera sigue desde ellas.
            **({'desde_sus_obras': True} if desde_sus_obras else {}),
            # 087:RF-73: solo la confirmación conjunta, con las obras aprobadas activas y sin evaluar escaleras.
            **({'solo_conjunto': True} if solo_conjunto else {})})
    else:
        print(f"«Con proyecto» de {proyecto}: se espera el trabajo {trabajo['id']} ya lanzado", flush=True)
    if trabajo.get('started_at'):
        inicio = time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(float(trabajo['started_at'])))
    estado = web.esperar(trabajo, limite_s=12 * 3600)
    resultado = estado.get('result') or {}
    print(f"Trabajo {estado['id']}: {estado['status']}" + (f" — {estado.get('error')}" if estado.get('error') else ''),
          flush=True)
    por_cargas = resultado.get('escalera_por_cargas') or {}
    # El resultado anida la escalera en ``escalera_por_cargas``: sin esto, una corrida buena no listaba ninguna obra.
    filas = ((por_cargas.get('escalera') or resultado.get('escalera') or {}).get('alimentadores')
             or resultado.get('alimentadores') or [])
    for f in filas:
        e = f.get('elegida')
        print(f"  {f.get('alimentador')}: " + ('ya cumple' if f.get('ya_cumple') else
              f"obra {e.get('nombre') if isinstance(e, dict) else e}" if e else 'ninguna variante cumple'), flush=True)
        for a in f.get('alternativas') or []:                                  # 042:RF-58
            print(f"    alternativa {a['numero']}: {a['nombre']}: {a['costo_anual']:,.0f} al año"
                  + (f", definitiva: {a['definitiva']}, aguanta {a.get('aguanta_anios')} años" if a.get('definitiva') is not None else '')
                  + (', se aplica' if a['elegida'] else ''), flush=True)
    for f, datos in (por_cargas.get('por_alimentador') or {}).items():          # 042:RF-65
        for clave, rotulo in (('deficit_previo', 'déficit previo'), ('sin_comparacion', 'sin comparación')):
            for a in (datos.get(clave) or {}).get('alternativas') or []:
                print(f"  {f}, {rotulo}: alternativa {a['numero']}: {a['nombre']}", flush=True)
    # 042:RF-156: los que fallaron se dicen con su motivo; los demás quedaron hechos y la próxima orden solo los retoma.
    fallidos = por_cargas.get('fallidos') or resultado.get('fallidos') or []
    for f in fallidos:
        motivo = ((por_cargas.get('por_alimentador') or {}).get(f) or {}).get('error') or 'sin motivo'
        print(f'  {f}: su escalera falló ({motivo}); queda pendiente', flush=True)  # 042:RF-156
    for clave in ('zonas', 'expresos', 'set_nueva', 'aplicadas'):
        if resultado.get(clave):
            print(f'  {clave}: {json.dumps(resultado[clave], ensure_ascii=False, default=str)[:600]}', flush=True)
    try:
        from convertersmartgrid.dominio import estadistica_ordenes as eo
        from convertersmartgrid.adaptadores import pf_arnes

        ordenes = [o for o in eo.leer(pf_arnes.ruta_cola()) if o['fecha'] >= inicio]
        for r in eo.descriptiva(ordenes):
            print(f"  DIgSILENT {r['guion']}: {r['n']} órdenes, {r['tasa_fallos']:.0%} fallidas, {r['horas']:.2f} h, "
                  f"mediana {r['mediana_s']:.0f} s", flush=True)
    except Exception as exc:  # noqa: BLE001 - la estadística no decide el resultado
        print(f'  sin estadística de órdenes: {exc}', flush=True)
    _fusionar_resumen(json.loads(json.dumps({'trabajo': estado['id'], 'estado': estado['status'],
                                             'resultado': resultado}, default=str)))
    if estado['status'] != 'done':
        CADENA.error(str(estado.get('error') or estado['status']))
        return 1
    # 091:RF-37: las obras que quedaron, en la huella de los estudios: otras obras, otros estudios.
    if fallidos:
        # 042:RF-156: no se da por hecho: la cadena se retoma y la escalera solo repite los fallidos (su huella).
        CADENA.error('escalera fallida en ' + ', '.join(fallidos))
        return 1
    CADENA.anotar('con_proyecto', 'hecho', trabajo=estado['id'], alimentadores=list(feeders),
                  huella_obras=huella_del_plan({'aplicadas': resultado.get('aplicadas'),
                                                'elegidas': [(f.get('alimentador'), f.get('elegida')) for f in filas]}))
    return 0


#: 091:RF-41: el estudio con que termina toda orden si no pide otros: el flujo, que da la cabecera y las violaciones.
ESTUDIO_DEL_DIAGNOSTICO = 'flujo'


def cuadre_y_diagnostico(web: Web, proyecto: str, feeders: list[str], resultado: dict) -> tuple[int, dict]:
    """091:RF-39, RF-40: con el flujo del sistema entero, el cuadre de la máxima de cada alimentador en «Sin proyecto» y
    el diagnóstico de «Con proyecto» frente a los límites de la norma. No cambia nada en DIgSILENT: lo dice. Devuelve 1
    si algún alimentador no cuadra (la máxima del libro no es la que da DIgSILENT); fuera de norma no es un fallo de la
    cadena, es lo que el diagnóstico tiene que decir.

    Usuario (2026-12-07): «la verificación y contrastación del cuadre con la ejecución total de flujo con máximas demandas
    también debe estar implementada» y «al final se debe hacer un diagnóstico para ver si con proyecto no existen
    problemas o están fuera de los límites de la normativa». Pisco: la sonda a mano leyó PA218 a +5,0 %."""
    from convertersmartgrid.aplicacion.resumen_casos import (cuadre_de_la_maxima, diagnostico_con_proyecto,
                                                             vale_para_el_cuadre)

    # 091:RF-42: la última calibración de cada alimentador, no solo la del último ajuste del proyecto (Nasca, 07-12: 12 de
    # 13 salían «sin máxima calibrada» porque NA205 se recalibró aparte después); con su criterio y sus zonas.
    respuesta = web.get('/demanda/ajuste/ultimo', params={'project': proyecto, 'por_alimentador': 'true'}) or {}
    informes = dict(respuesta.get('por_alimentador') or {})
    # Lo que falta se completa con el último ajuste, con el mismo filtro que ``por_alimentador``: un intento fallido o
    # una calibración de «Sin proyecto 2025» no entraron en el flujo de «Sin proyecto» y daban un «no cuadra» falso;
    # mejor «sin máxima calibrada», que es lo cierto.
    for i in ((respuesta.get('ajuste') or {}).get('informes') or []):
        if i.get('feeder') and vale_para_el_cuadre(i):
            informes.setdefault(str(i['feeder']), i)
    # 091:RF-48: el alimentador dedicado con diferencia de medidores, con la cabecera que dejó su calibración.
    objetivos = {f: {**(i.get('objetivo') or {}), 'tolerancia': i.get('tolerancia'),
                     'criterio': i.get('criterio_cuadre'), 'zonas': i.get('zonas'), 'central': i.get('central'),
                     'dedicado': i.get('dedicado'), 'cabecera_calibrada_kw': (i.get('cabecera') or {}).get('kw')}
                 for f, i in informes.items()}
    alims = list(feeders) or sorted(objetivos)
    filas = resultado.get('resultados') or []
    hecho = {'cuadre': cuadre_de_la_maxima(filas, objetivos, alims),
             'diagnostico': diagnostico_con_proyecto(filas, resultado.get('violaciones') or [], alims)}
    return imprimir_cuadre_y_diagnostico(hecho), hecho


def imprimir_cuadre_y_diagnostico(hecho: dict) -> int:
    """091:RF-39, RF-40: el cuadre y el diagnóstico en la salida, también los de una corrida retomada; 1 si alguno no
    cuadra."""
    print('Cuadre de la máxima con el flujo del sistema («Sin proyecto»):', flush=True)
    for c in hecho.get('cuadre') or []:
        cifras = (f"máxima {c['maxima_kw']:,.1f} kW, DIgSILENT {c['cabecera_kw']:,.1f} kW, diferencia "
                  f"{c['diferencia_kw']:+,.1f} kW ({c['diferencia_pct']:+.2f} %, tolerancia {c['tolerancia_pct']:.1f} %): "
                  if c.get('diferencia_kw') is not None else '')
        if c.get('criterio') == 'por zonas de la central':                     # 091:RF-43
            deciden = c.get('zonas_que_deciden')
            # 021:RF-45: la zona quieta (solo clientes fijos) se dice, pero no decide el cuadre.
            zonas = ', '.join(f'{z} {p:+.2f} %' + ('' if deciden is None or z in deciden else ' (quieta, no decide)')
                              for z, p in (c.get('zonas_pct') or {}).items())
            cifras = (f"máxima {c['maxima_kw']:,.1f} kW con la central ({c.get('generacion_kw') or 0:,.1f} kW), por "
                      f"zonas: {zonas}; cabecera DIgSILENT {c['cabecera_kw']:,.1f} kW frente a "
                      f"{c['cabecera_calibrada_kw']:,.1f} kW de la calibración ({c['diferencia_pct']:+.2f} %, tolerancia "
                      f"{c['tolerancia_pct']:.1f} %): ")
        elif c.get('criterio') == 'alimentador dedicado':                      # 091:RF-48
            cifras = (f"máxima {c['maxima_kw']:,.1f} kW, su cliente y sus pérdidas dan "
                      f"{c['cabecera_calibrada_kw']:,.1f} kW ({c['medidores_pct']:+.2f} %); DIgSILENT "
                      f"{c['cabecera_kw']:,.1f} kW ({c['diferencia_pct']:+.2f} % de la calibración, tolerancia "
                      f"{c['tolerancia_pct']:.1f} %): ")
        print(f"  {c['alimentador']}: {cifras}{c['estado']}", flush=True)
        if c.get('estado') == 'diferencia de medidores':
            print('    revise el medidor del cliente o el de la cabecera: la calibración no cambia las fijas.', flush=True)
    print('Diagnóstico de «Con proyecto» frente a la norma:', flush=True)
    for d in hecho.get('diagnostico') or []:
        detalle = '; '.join(f"{v['tipo']} en {v['elemento']}: {v['valor']} (límite {v['limite']})"
                            for v in d['violaciones'][:5])
        resto = len(d['violaciones']) - 5
        print(f"  {d['alimentador']}: {d['estado']}" + (f': {detalle}' if detalle else '')
              + (f' y {resto} más' if resto > 0 else ''), flush=True)
    no_cuadran = [c['alimentador'] for c in hecho.get('cuadre') or [] if c['estado'] == 'no cuadra']
    if no_cuadran:
        print(f"No cuadran con su máxima: {', '.join(no_cuadran)}: revise su calibración.", flush=True)
    return 1 if no_cuadran else 0


def estudios_e_informe(web: Web, proyecto: str, feeders: list[str], estudios: list[str], *,
                       informe: bool = False) -> int:
    """091:RF-36 a RF-38: los estudios sobre la última calibración del proyecto y, si se pide, su resumen ejecutivo.

    Usuario (2026-12-05): «todo tiene que fluir sin tu intervención». La cadena terminaba en las obras y los estudios y el
    informe se lanzaban a mano desde la web. La huella reúne el proyecto, los alimentadores, los estudios, la calibración
    (su trabajo y cuándo terminó) y las obras de «Con proyecto»: con la misma, no se repiten (091:RF-37). Un fallo queda
    escrito en su paso sin borrar lo anterior (091:RF-38).
    """
    previo = CADENA.paso('estudios')                     # antes de empezar, que lo marca «en_curso»
    CADENA.empezar('estudios')
    ajuste = (web.get('/demanda/ajuste/ultimo', params={'project': proyecto}) or {}).get('ajuste') or {}
    huella = huella_del_plan({'proyecto': proyecto, 'alimentadores': sorted(feeders), 'estudios': list(estudios),
                              'ajuste': ajuste.get('id'), 'terminado': ajuste.get('finished_at'),
                              'obras': CADENA.paso('con_proyecto').get('huella_obras')})
    if previo.get('estado') == 'hecho' and previo.get('huella') == huella:
        print(f"Estudios de {proyecto}: ya hechos con la misma calibración y obras (corrida {previo.get('token')}); "
              'no se repiten.', flush=True)
        CADENA.anotar('estudios', 'hecho')
        token = previo.get('token')
        # 091:RF-49: el cuadre y el diagnóstico se rehacen con el criterio vigente sobre el resultado guardado de esa
        # corrida, sin repetir ningún flujo. Nasca (usuario, 2026-12-10): la corrida retomada repetía el diagnóstico de
        # antes, que juzgaba las barras de baja de las SED (042:RF-155), y hubo que quitar el paso a mano; «el conversor
        # debe ser adaptable, acomodarse en algo ya hecho… y continuar». Sin el trabajo, lo guardado (091:RF-41).
        from convertersmartgrid.aplicacion.estudios_pf import violaciones_vigentes

        resultado = vigentes = None
        if previo.get('trabajo'):
            try:
                resultado = web.trabajo(previo['trabajo']).get('result') or None
            except RuntimeError as exc:
                print(f'  el resultado de la corrida {token} no está en la web ({exc}): se dice el guardado.', flush=True)
        if resultado:
            vigentes = violaciones_vigentes(resultado)
        if vigentes is not None:
            rc_cuadre, hecho_cuadre = cuadre_y_diagnostico(web, proyecto, feeders,
                                                           {**resultado, 'violaciones': vigentes})
            CADENA.anotar('estudios', 'hecho', **hecho_cuadre)
        else:
            # 091:RF-41: sin el resultado, lo guardado de esa corrida; sin ellos (anterior a la 091:RF-39), nada.
            rc_cuadre = imprimir_cuadre_y_diagnostico(previo) if previo.get('cuadre') else 0
    else:
        plan = web.post('/pf/estudios/plan', json={
            'project': proyecto, 'feeders': list(feeders), 'estudios': list(estudios),
            **({'ajuste_job_id': ajuste['id']} if ajuste.get('id') else {})})
        token = plan.get('token')
        if not token:
            CADENA.error('el plan de los estudios no se pudo preparar: ' + '; '.join(map(str, plan.get('avisos') or [])))
            return 1
        CADENA.anotar('estudios', 'en_curso', token=token, huella=None)
        for aviso in plan.get('avisos') or []:
            print(f'  aviso: {aviso}', flush=True)
        estado = web.esperar(web.post(f'/pf/estudios/{token}/ejecutar'), limite_s=12 * 3600)
        resultado = estado.get('result') or {}
        fallidos = [f"{e.get('estudio')} en {e.get('caso')}: {e.get('error')}"
                    for e in resultado.get('estudios') or [] if e.get('error')]
        print(f"Estudios: {estado['status']}" + (f" — {estado.get('error')}" if estado.get('error') else ''),
              flush=True)
        if estado['status'] != 'done':
            CADENA.error(str(estado.get('error') or estado['status']))
            return 1
        if fallidos:
            # 091:RF-38: sin huella, para que la orden siguiente los repita; los terminados se retoman (002:RF-48).
            for f in fallidos:
                print(f'  {f}', flush=True)
            # 091:RF-46: el cuadre y el diagnóstico con lo que sí se estudió. Ica (2026-12-08): «Con proyecto» no
            # convergió y la orden terminaba sin el cuadre de «Sin proyecto», que sí tenía su flujo.
            _rc, hecho_cuadre = cuadre_y_diagnostico(web, proyecto, feeders, resultado)
            CADENA.anotar('estudios', 'con_fallos', token=token, fallidos=fallidos, **hecho_cuadre)
            return 1
        rc_cuadre, hecho_cuadre = cuadre_y_diagnostico(web, proyecto, feeders, resultado)       # 091:RF-39, RF-40
        CADENA.anotar('estudios', 'hecho', token=token, huella=huella, trabajo=estado.get('id'), **hecho_cuadre)
    if not informe:
        return rc_cuadre
    huella_informe = huella_del_plan({'token': token})
    ya = CADENA.hecho('informe', huella_informe)
    CADENA.empezar('informe')
    if ya:
        print(f"Resumen ejecutivo de la corrida {token}: ya hecho ({CADENA.paso('informe').get('docx')}).", flush=True)
        CADENA.anotar('informe', 'hecho')
        return rc_cuadre
    try:
        hecho = web.post(f'/pf/estudios/{token}/resumen')
    except RuntimeError as exc:
        CADENA.error(str(exc))
        return 1
    print(f"Resumen ejecutivo: {hecho.get('docx')}", flush=True)
    for hueco in hecho.get('huecos') or []:
        print(f'  hueco: {hueco}', flush=True)
    CADENA.anotar('informe', 'hecho', huella=huella_informe, token=token, docx=hecho.get('docx'),
                  xlsx=hecho.get('xlsx'))
    return rc_cuadre


def _procesos_de_la_maquina() -> tuple[list[tuple[int, list[str]]], set[int]]:
    """Los procesos vivos con su línea de órdenes, y los propios: este, sus antecesores (el lanzador del ``.venv``,
    que repite la misma línea) y sus hijos."""
    import psutil

    yo = psutil.Process()
    propios = {yo.pid} | {p.pid for p in yo.parents()} | {p.pid for p in yo.children(recursive=True)}
    procesos = []
    for proc in psutil.process_iter(['pid', 'cmdline']):
        try:
            procesos.append((proc.info['pid'], list(proc.info.get('cmdline') or [])))
        except (psutil.Error, OSError):  # un proceso que desaparece o que no se deja mirar
            continue
    return procesos, propios


def trasladar_operador(web: Web, proyecto: str, ruta: Path) -> int:
    """028:RF-49: los cambios del operador de otro proyecto (el escaneo guardado de ese proyecto, o la lista ya sacada de
    él) en «Sin proyecto» de ``proyecto``, antes de calibrar: la calibración cuenta con ellos. Pisco (2026-12-02): al
    reconvertir con un archivo más nuevo se perdían los bancos y los cables en paralelo que había puesto el usuario."""
    from convertersmartgrid.aplicacion.escaneo import cambios_del_operador

    datos = json.loads(Path(ruta).read_text(encoding='utf-8'))
    cambios = cambios_del_operador(datos) if 'alimentadores' in datos else datos
    print(f"Cambios del operador a trasladar: {cuenta(len(cambios.get('bancos') or []), 'banco', 'bancos')} y "
          f"{cuenta(len(cambios.get('tramos') or []), 'tramo', 'tramos')}", flush=True)
    estado = web.esperar(web.post('/powerfactory/trasladar-operador', json={'project': proyecto, 'cambios': cambios}))
    if not _terminado(estado):
        return 2
    r = estado.get('result') or {}
    t, b = r.get('tramos') or {}, r.get('bancos') or {}
    print(f"  trasladados {len(t.get('aplicado') or [])} tramos y {len(b.get('aplicado') or [])} bancos; "
          f"ya estaban {len(t.get('ya_estaba') or []) + len(b.get('ya_estaba') or [])}; "
          f"no están en el proyecto {len(t.get('no_encontrado') or []) + len(b.get('sin_barra') or [])}", flush=True)
    for aviso in r.get('avisos') or []:
        print(f'  aviso: {aviso}', flush=True)
    return 0


def actualizar_red_del_proyecto(web: Web, proyecto: str) -> dict | None:
    """022:RF-100 a RF-104: el proyecto ya importado toma por diferencias la red de la conversión activa del espacio.

    Pisco (2026-12-03): con el archivo de la red del 23-10, reconvertir perdía los bancos y los cables en paralelo del
    usuario; aquí se integran solo lo nuevo y lo cambiado, y se dice qué alimentadores cambian. ``None`` si falló.
    """
    estado = web.esperar(web.post('/powerfactory/actualizar-red', json={'project': proyecto}))
    if not _terminado(estado):
        _error(f"no se pudo actualizar la red de {proyecto}: {estado.get('error')}", flush=True)
        return None
    r = estado.get('result') or {}
    if r.get('al_dia') or r.get('sin_conversion'):
        print(f'  La red de {proyecto} ya es la del archivo convertido: no se toca.', flush=True)
        rep = r.get('reparado') or {}
        if rep.get('gps'):                                                        # 022:RF-108
            print('  Trazado y punto del archivo puestos al día: '
                  + ', '.join(f'{n} {c}' for c, n in sorted(rep['gps'].items())), flush=True)
        if rep.get('alimentadores_a_su_carpeta'):                                 # 115:RF-4
            print(f"  Alimentadores llevados a su carpeta: {', '.join(rep['alimentadores_a_su_carpeta'])}", flush=True)
        if rep.get('etiquetas_de_alimentador'):                                   # 022:RF-110
            print('  Etiqueta de alimentador puesta al día: '
                  + ', '.join(f'{n} a {f}' for f, n in sorted(rep['etiquetas_de_alimentador'].items())), flush=True)
        if r.get('pendientes_de_la_ultima'):                                   # 022:RF-107
            print(f"  Siguen pendientes de la última actualización: {', '.join(r.get('tocados') or [])}", flush=True)
        return r
    print(f"  Red actualizada por diferencias: cambian {', '.join(r.get('tocados') or []) or 'ninguno'}; se conservan "
          f"{len(r.get('sin_cambios') or [])} alimentadores tal como están", flush=True)
    # 022:RF-105: qué trae el archivo nuevo en cada alimentador, y qué ya estaba en DIgSILENT sin duplicarse.
    for f, ficha in {**(r.get('tocados') or {}), **(r.get('quitados_del_archivo') or {})}.items():
        if isinstance(ficha, dict) and ficha.get('conteo'):
            print(f"    {f}: {frase_conteo(ficha['conteo'])}", flush=True)
    if r.get('sed_nuevas'):
        print(f"  SED nuevas en el archivo: {', '.join(r['sed_nuevas'])}", flush=True)
    if r.get('ya_estaban'):
        print(f"  Ya estaban en DIgSILENT (no se duplican): {frase_conteo({'nuevo': r['ya_estaban']})}", flush=True)
    if r.get('copiados'):
        print(f"  Copiados ahora a DIgSILENT: {frase_conteo({'nuevo': r['copiados']})}", flush=True)
    if r.get('alimentadores_quitados'):
        print(f"  El archivo ya no trae {', '.join(r['alimentadores_quitados'])}: quedan en el proyecto sin borrar",
              flush=True)
    return r


def otro_guion_del_espacio(espacio: str, *, procesos=None, propios=None) -> int | None:
    """100:RF-15: el PID de otro ``sistema_web.py`` vivo sobre el mismo espacio de la web, o None.

    El 25-11 dos aceptaciones lanzaron a la vez este guion sobre el mismo espacio: cada uno importaba el mismo
    alimentador y la retirada de las versiones anteriores (005:RF-22) borraba el proyecto que el otro tenía en cola.
    """
    if procesos is None:
        procesos, propios = _procesos_de_la_maquina()
    propios = set(propios or ())
    for pid, cmd in procesos:
        if pid in propios or not any(str(c).replace('\\', '/').endswith('sistema_web.py') for c in cmd):
            continue
        valores = [cmd[i + 1] for i, c in enumerate(cmd[:-1]) if c == '--espacio']
        valores += [c.split('=', 1)[1] for c in cmd if str(c).startswith('--espacio=')]
        if espacio in valores:
            return pid
    return None


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Convierte, importa y calibra un sistema eléctrico '
                                            'entero por la web (spec 022 y 025)')
    p.add_argument('--espacio', required=True, help='Id del espacio de trabajo de la web')
    destino = p.add_mutually_exclusive_group(required=True)
    destino.add_argument('--zonal', help='Zonal de la estructura de la empresa')
    destino.add_argument('--red', nargs='+', metavar='COD',
                         help='Uno o varios alimentadores, unidos si son varios (028:RF-25)')
    p.add_argument('--grupo', help='Con --red, el nombre del proyecto unido en la web')
    p.add_argument('--set', dest='set_electrica', metavar='SET',
                   help='Con --zonal, solo esta SET, calibrada con la máxima de su barra (070:RF-21, RF-60)')
    p.add_argument('--demanda-dir', type=Path, required=True,
                   help='Carpeta con los libros de demanda; cada uno se reconoce por su contenido')
    p.add_argument('--medidores', type=Path, help='Libro de medidores por alimentador')
    p.add_argument('--cabecera', type=Path, help='Libro o carpeta (con sus años) de la cabecera')
    p.add_argument('--clientes', type=Path, help='Libro o carpeta de los clientes importantes')
    p.add_argument('--suministros', type=Path, help='Libro o carpeta de suministros')
    p.add_argument('--periodo', help='Mes AAAA-MM o año entero AAAA de la medición (025:RF-25)')
    p.add_argument('--url', default='http://127.0.0.1:8765', help='Dirección de la web')
    p.add_argument('--reconvertir', action='store_true',
                   help='Convertir e importar aunque el espacio ya tenga el proyecto')
    p.add_argument('--transformadores', action='store_true',
                   help='Cambiar antes los transformadores de las fijas sobrecargadas (spec 020)')
    p.add_argument('--tension-pu', type=float, help='Tensión en la fuente en p.u. (021:RF-61)')
    p.add_argument('--sin-bancos', action='store_true', help='No poner los bancos que faltan')
    p.add_argument('--reconstruir', nargs='+', metavar='COD',
                   help='Unir estos a la red vecina por el tramo que falta y repartir por medida '
                        '(022:RF-57 a RF-61); reconvierte e importa de nuevo')
    # 086:RF-126 (usuario, 2026-12-04: «desde el inicio dije que iba a ser con su máxima de cada alimentador y sus fijas
    # en el coincidente de cada alimentador»): por defecto, la propia; Pisco y Nasca se calibraron con el común de julio.
    p.add_argument('--maxima', choices=('comun', 'propia'), default='propia',
                   help='Instante de la calibración: la máxima propia de cada alimentador, no coincidente, con sus fijas '
                        'en ese instante (por defecto), o el común del análisis (086:RF-126)')
    p.add_argument('--criterio-fijas', choices=('coincidente', 'maximo_mes'), default='coincidente',
                   help='Fijas en el instante de la máxima de cabecera o en su máximo del mes (039:RF-1)')
    p.add_argument('--maximo-mes', nargs='+', metavar='COD', default=[],
                   help='Estos alimentadores toman sus fijas con su máximo del mes; los demás, '
                        'con --criterio-fijas (039:RF-7)')
    p.add_argument('--a-su-maxima', nargs='*', metavar='CLIENTE', default=None,
                   help='Estos clientes fijos van con la P y la Q de su máxima del mes; sin la opción, los '
                        'marcados en la tabla cruzada de la web, y vacía, ninguno (039:RF-12, RF-16)')
    p.add_argument('--alimentadores', nargs='+', metavar='COD',
                   help='Calibrar solo estos; los demás del sistema, con la demanda del archivo')
    p.add_argument('--resumen-json', type=Path, help='Dónde dejar la lista de lo que no quedó calibrado (081:RF-21)')
    p.add_argument('--con-proyecto', nargs='+', metavar='COD',
                   help='Tras calibrar (o ya calibrado), «Con proyecto» de estos alimentadores y su estadística (042:RF-31)')
    p.add_argument('--proyecto', help='Con --con-proyecto, el proyecto de DIgSILENT ya calibrado: no se calibra de nuevo; '
                   'sin él, el proyecto existente que se calibra con --red, sin convertir ni importar (101:RF-17)')
    p.add_argument('--recalibrar-todo', action='store_true',
                   help='Recalibra también los ya calibrados con la misma medida, criterio y correcciones (028:RF-47)')
    p.add_argument('--transformadores-del-archivo', action='store_true',
                   help='Calibra partiendo de los transformadores del archivo, sin los que agrandó una calibración '
                        'anterior (101:RF-16)')
    p.add_argument('--corregir-cabecera', nargs=2, action='append', metavar=('MEDIDOR', 'FACTOR'), default=[],
                   help='Registra la corrección de un medidor de cabecera (factor y valor absoluto) antes de buscar '
                        'la máxima (039:RF-30); se puede repetir')
    p.add_argument('--tipo-cambio', type=float, help='Con --con-proyecto, moneda local por dólar')
    p.add_argument('--rehacer-obras', action='store_true',
                   help='Con --con-proyecto, retira las obras de esos alimentadores y las evalúa de nuevo (042:RF-60)')
    p.add_argument('--capex', help='Con --con-proyecto, el libro CAPEX: costea las obras y elige la SET nueva (042:RF-7)')
    p.add_argument('--cargas-nuevas', type=Path,
                   help='Con --con-proyecto, el libro de cargas nuevas: se aplican antes en esos alimentadores (042:RF-31)')
    p.add_argument('--trasladar-operador', type=Path, metavar='ESCANEO_JSON',
                   help='Antes de calibrar, lleva a «Sin proyecto» los bancos y tramos que el operador cambió en otro '
                        'proyecto de la misma red: el escaneo de ese proyecto (028:RF-49)')
    p.add_argument('--obra-integral', action='store_true',
                   help='Con --con-proyecto, sin escalera: alimentador nuevo o SET nueva según la zona (087:RF-54)')
    p.add_argument('--solo-conjunto', action='store_true',
                   help='Con --con-proyecto, solo la confirmación conjunta del sistema, con sus obras aprobadas y las '
                        'rondas donde no converge; sin evaluar de nuevo ninguna escalera (087:RF-73)')
    p.add_argument('--estudios', nargs='+', metavar='ESTUDIO',
                   help='Al final, estos estudios sobre la última calibración y las obras del proyecto (091:RF-36); sin '
                        'ella, el flujo del sistema para el cuadre y el diagnóstico (091:RF-41)')
    p.add_argument('--sin-diagnostico', action='store_true',
                   help='Sin el flujo final del cuadre de la máxima y del diagnóstico de «Con proyecto» (091:RF-41)')
    p.add_argument('--informe', action='store_true',
                   help='Con --estudios, el resumen ejecutivo de esa corrida (091:RF-36, 017:RF-142)')
    p.add_argument('--cancel-file', type=Path,
                   help='Si aparece este fichero, se cancela el trabajo en curso y se sale con el código 4 (002:RF-49)')
    p.add_argument('--registro-cadena', type=Path,
                   help='Dónde dejar el registro de la cadena: estado, huella y error de cada paso (002:RF-50)')
    args = p.parse_args(argv)
    _RESUMEN[:] = [args.resumen_json] if args.resumen_json else []
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
    except (AttributeError, ValueError):
        pass
    otro = otro_guion_del_espacio(args.espacio)                                       # 100:RF-15
    if otro is not None:
        # Código 1 (fallo, no recuperable): repetirlo mientras el otro sigue haría lo mismo.
        _error(f'otro sistema_web.py (proceso {otro}) trabaja ya sobre el espacio {args.espacio}: dos a la vez '
              'importan el mismo alimentador y cada importación borra el proyecto que el otro tiene en cola. '
              'Espere a que termine o cancélelo, y vuelva a lanzar esta orden.')
        return 1
    grupo = nombre_del_grupo(args.zonal, red=args.red, grupo=args.grupo, set_electrica=args.set_electrica)
    global CADENA
    CADENA = Cadena(args.registro_cadena or ruta_de_la_cadena(args.espacio, args.proyecto or grupo))   # 002:RF-50
    web = Web(args.url, args.espacio, cancelar=args.cancel_file)                                     # 002:RF-49
    try:
        rc = _calibrar_y_obras(args, web)
        # 091:RF-41: toda orden termina con el flujo del sistema, para el cuadre de la máxima y el diagnóstico de «Con
        # proyecto», salvo que se pida lo contrario; el usuario (2026-12-07) lo hacía a mano con una sonda.
        args.estudios = list(args.estudios or [])
        if not args.sin_diagnostico and ESTUDIO_DEL_DIAGNOSTICO not in args.estudios:
            args.estudios.insert(0, ESTUDIO_DEL_DIAGNOSTICO)
        if args.estudios and rc in (0, 1):
            # 091:RF-36: tras la calibración o las obras, los estudios y el informe, en ese orden. Un alimentador
            # sin validar (rc 1) no impide estudiar los demás: la web los deja fuera con su motivo (011:RF-14).
            proyecto = args.proyecto or (web.get('').get('pf_projects') or {}).get(grupo)
            if not proyecto:
                _error(f'no hay proyecto de DIgSILENT de {grupo} para los estudios')
                return 2
            rc = estudios_e_informe(web, proyecto, list(args.con_proyecto or args.alimentadores or []),
                                    args.estudios, informe=args.informe) or rc
        return rc
    except Cancelado as exc:
        # 002:RF-49: lo hecho se queda; la orden siguiente lo retoma por su huella (002:RF-48).
        print(f'Cancelado: {exc}', flush=True)
        if CADENA.actual:
            CADENA.anotar(CADENA.actual, 'cancelado')
        return CANCELADO
    except (RuntimeError, TimeoutError, DemandaError, requests.RequestException) as exc:
        _error(f'{exc}')
        return 2


def _calibrar_y_obras(args: argparse.Namespace, web: Web) -> int:
    """La conversión, la calibración, las cargas nuevas y «Con proyecto» de la orden (022:RF-56, 042:RF-31)."""
    pendientes = (sin_calibracion_valida(args.proyecto, list(args.con_proyecto))
                  if args.con_proyecto and args.proyecto and args.zonal else {})
    for f in [f for f in args.alimentadores or [] if f in FUERA_DE_SERVICIO]:
        # 022:RF-113: el pedido por su nombre se calibra otra vez (PU202 y PU203, Nasca, 2026-12-04, con su barra).
        pendientes[f] = f'fuera de servicio ({FUERA_DE_SERVICIO.pop(f)}): se calibra otra vez'
    if args.recalibrar_todo:
        # 022:RF-113: al recalibrar todo, lo de antes no decide: Pisco (2026-12-04), con la máxima propia de 2026, PA110 y
        # PA218 se calibran con su medidor (039:RF-42); quién queda fuera lo dice esta calibración, después.
        pendientes = {**pendientes, **{f: f'fuera de servicio ({c}): se calibra otra vez'
                                       for f, c in FUERA_DE_SERVICIO.items()}}
        FUERA_DE_SERVICIO.clear()
    if FUERA_DE_SERVICIO and args.con_proyecto:
        # 022:RF-112 (usuario, 2026-12-03): sin medición válida, fuera de servicio y fuera de «Con proyecto».
        print('Fuera de servicio, sin medición de cabecera válida, y fuera de «Con proyecto»: '
              + '; '.join(f'{f} ({c})' for f, c in sorted(FUERA_DE_SERVICIO.items())), flush=True)
        args.con_proyecto = [f for f in args.con_proyecto if f not in FUERA_DE_SERVICIO]
        if not args.con_proyecto:
            return 0
    if pendientes:
        # 022:RF-111: «Con proyecto» nunca sobre un alimentador sin calibrar; se calibra antes, en la misma orden, y solo
        # él. Pisco (03-12) buscó obras con PA110 sin validar.
        print('Sin una calibración válida, se calibran antes de «Con proyecto»: '
              + ', '.join(f'{a} ({m})' for a, m in sorted(pendientes.items())), flush=True)
    if args.con_proyecto and args.proyecto and not pendientes and not args.recalibrar_todo and not args.alimentadores:
        try:
            if args.cargas_nuevas and aplicar_cargas_nuevas(web, args.proyecto, args.con_proyecto, args.cargas_nuevas):
                return 1
            # 042:RF-153: tras el bloque, solo se verifica lo que ya tiene obras; lo demás, por la escalera.
            return con_proyecto_tras_bloque(
                web, args.proyecto, args.con_proyecto, BLOQUE['verificado'] if args.cargas_nuevas else None,
                tipo_cambio=args.tipo_cambio, capex=args.capex, rehacer_obras=args.rehacer_obras,
                obra_integral=args.obra_integral, solo_conjunto=args.solo_conjunto)
        except (RuntimeError, TimeoutError, requests.RequestException) as exc:
            _error(f'{exc}')
            return 2
    try:
        demanda_dir = args.demanda_dir.resolve()
        # Relativa, dentro de la carpeta de la demanda («--medidores medidores.xlsx»); pero si ya
        # existe tal como se escribió, esa: con «output/…/demanda_<empresa>/medidores.xlsx» se pegaba
        # dos veces la carpeta y la web decía «No existe» (caso real, 2026-11-01).
        dados = {t: (p.resolve() if p.is_absolute() or p.exists() else demanda_dir / p)
                 for t, p in (('medidores', args.medidores), ('cabecera', args.cabecera),
                              ('clientes', args.clientes), ('suministros', args.suministros)) if p}
        libros, avisos = libros_de_la_demanda(demanda_dir, dados)
        for aviso in avisos:
            print(f'  aviso: {aviso}', flush=True)
        rc = correr(web, args.zonal, demanda_dir=demanda_dir,
                    periodo=args.periodo, reconvertir=args.reconvertir,
                    transformadores=args.transformadores, tension_pu=args.tension_pu,
                    bancos=not args.sin_bancos, solo=args.alimentadores, trasladar=args.trasladar_operador,
                    reconstruir=args.reconstruir, libros=libros,
                    red=args.red, grupo=args.grupo, criterio_fijas=args.criterio_fijas,
                    maximo_mes=args.maximo_mes, a_su_maxima=args.a_su_maxima,
                    set_electrica=args.set_electrica, proyecto_existente=args.proyecto,
                    del_archivo=args.transformadores_del_archivo, recalibrar_todo=args.recalibrar_todo,
                    correcciones=[(m, float(f)) for m, f in args.corregir_cabecera], maxima=args.maxima)
        con_proyecto_de = [f for f in args.con_proyecto or [] if f not in FUERA_DE_SERVICIO]     # 022:RF-112
        if FUERA_DE_SERVICIO and args.con_proyecto and not con_proyecto_de:
            print('Todos los pedidos para «Con proyecto» quedaron fuera de servicio: ninguno pasa a las obras.', flush=True)
            return rc if rc != 1 else 0
        if rc == 1 and con_proyecto_de and SIN_VALIDAR and [f for f in con_proyecto_de if f not in SIN_VALIDAR]:
            # 039:RF-41 (usuario, 2026-12-01): los que no valen no impiden que el resto del sistema pase a «Con proyecto».
            print(f"Sin validar, fuera de «Con proyecto» y para revisar: {', '.join(SIN_VALIDAR)}; los demás siguen.",
                  flush=True)
            con_proyecto_de = [f for f in con_proyecto_de if f not in SIN_VALIDAR]
        elif rc or not con_proyecto_de:
            return rc
        # CA191 + CHN192 (098 T6, 2026-11-08): con --con-proyecto y sin --proyecto calibraba y terminaba sin
        # «Con proyecto», aunque la ayuda dice «tras calibrar». Sigue con el proyecto recién calibrado (042:RF-31).
        grupo = nombre_del_grupo(args.zonal, red=args.red, grupo=args.grupo, set_electrica=args.set_electrica)
        proyecto = args.proyecto or (web.get('').get('pf_projects') or {}).get(grupo)
        if not proyecto:
            _error(f'no hay proyecto de DIgSILENT de {grupo} para «Con proyecto»')
            return 2
        if args.cargas_nuevas and aplicar_cargas_nuevas(web, proyecto, con_proyecto_de, args.cargas_nuevas):
            return 1
        rc_obras = con_proyecto_tras_bloque(                                  # 042:RF-153
            web, proyecto, con_proyecto_de, BLOQUE['verificado'] if args.cargas_nuevas else None,
            tipo_cambio=args.tipo_cambio, capex=args.capex, rehacer_obras=args.rehacer_obras,
            obra_integral=args.obra_integral, solo_conjunto=args.solo_conjunto)
        return rc_obras or rc                                                   # 039:RF-41: los sin validar se dicen
    except (RuntimeError, TimeoutError, DemandaError, requests.RequestException) as exc:
        _error(f'{exc}')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
