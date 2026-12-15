"""Trazado de una línea nueva por las vías públicas (spec 016, RF-81 a RF-87).

El enlace entre alimentadores iba en recta entre sus dos extremos, cruzando terrenos, y
la línea real tiene que ir por la vía para cumplir las distancias mínimas de seguridad
(usuario, 2026-10-16, Procedimiento 228 de Osinergmin). Un servidor OSRM sobre
OpenStreetMap da la ruta por la vía, con sus curvas, y lo lejos que queda cada extremo de
ella. Solo salen las coordenadas de los dos extremos (constitución P9, RF-83), y solo si
el perfil de empresa habilita el enrutador (RF-86).

Este módulo no importa ``powerfactory``: lo usa el guion de obras dentro de DIgSILENT.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from ..dominio.salidas_red import DestinoNoPermitido, motivo_apagada, pedir_a_destino_fijado, salida_permitida

Punto = tuple[float, float]
RADIO_TIERRA_M = 6_371_008.8
TIEMPO_POR_DEFECTO_S = 10.0


def distancia_m(a: Punto, b: Punto) -> float:
    """Haversine entre dos (lat, lon)."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * RADIO_TIERRA_M * math.asin(math.sqrt(h))


@dataclass
class Ruta:
    """Los puntos de la línea (lat, lon), de un extremo al otro, y cómo se obtuvieron."""

    puntos: list[Punto]
    largo_m: float
    recta_m: float
    por_via: bool
    servicio: str = ''
    fuera_de_via_m: float = 0.0
    avisos: list[str] = field(default_factory=list)

    def resumen(self) -> dict[str, Any]:
        """Lo que va al informe de la obra (RF-87)."""
        return {'por_via': self.por_via, 'largo_m': round(self.largo_m, 1),
                'recta_m': round(self.recta_m, 1), 'fuera_de_via_m': round(self.fuera_de_via_m, 1),
                'servicio': self.servicio, 'puntos': len(self.puntos)}


def _pedir(url: str, tiempo_s: float) -> bytes:
    """086:RF-22: la URL del perfil iba tal cual a ``urlopen``, que abre también ``file://`` y la propia máquina y
    sigue redirecciones. Va por la misma función que ArcGIS: valida tras resolver, conecta a esa IP (rebinding) y un
    3xx es ``DestinoNoPermitido``. Sin ``requests`` (intérprete de DIgSILENT 2021) es ``SinClienteHttp``, un
    ``OSError``: el enlace va en recta y lo dice (RF-85)."""
    r = pedir_a_destino_fijado(url, timeout=tiempo_s,
                               cabeceras={'User-Agent': 'convertersmartgrid (enlace por la via)'})
    r.raise_for_status()
    return r.content


def _recta(a: Punto, b: Punto, avisos: list[str] | None = None, servicio: str = '') -> Ruta:
    d = distancia_m(a, b)
    return Ruta([a, b], d, d, False, servicio, 0.0, list(avisos or []))


#: 016:RF-97: la URL de Directions de Google Maps y la variable de entorno de su clave si el perfil no da otra. La clave
#: nunca va en el perfil ni en git: el perfil solo dice en qué variable está.
URL_GOOGLE = 'https://maps.googleapis.com/maps/api/directions/json'
CLAVE_GOOGLE_ENV = 'CSG_GOOGLE_MAPS_KEY'


def decodificar_polilinea(texto: str) -> list[Punto]:
    """La polilínea codificada de Google (algoritmo publicado de Google Maps) en (lat, lon)."""
    puntos, i, lat, lon = [], 0, 0, 0
    while i < len(texto):
        valores = []
        for _ in range(2):
            resultado, desplazamiento = 0, 0
            while True:
                b = ord(texto[i]) - 63
                i += 1
                resultado |= (b & 0x1F) << desplazamiento
                desplazamiento += 5
                if b < 0x20:
                    break
            valores.append(~(resultado >> 1) if resultado & 1 else resultado >> 1)
        lat += valores[0]
        lon += valores[1]
        puntos.append((lat / 1e5, lon / 1e5))
    return puntos


def _ruta_google(a: Punto, b: Punto, config: Mapping[str, Any], pedir: Callable[[str, float], bytes]) -> Ruta:
    """016:RF-97: la ruta por las vías con Google Maps Directions. Usuario (2026-12-12): «el trazo del alimentador nuevo
    debe ser por las vías, rutas; debes usar el Google Maps para eso». Como con OSRM, solo salen las coordenadas de los
    dos extremos (RF-83), y sin clave o sin respuesta el enlace va en recta y se dice (RF-85)."""
    import os
    from urllib.parse import urlencode

    servicio = 'google'
    clave = os.environ.get(str(config.get('clave_env') or CLAVE_GOOGLE_ENV), '').strip()
    if not clave:
        return _recta(a, b, [f"Sin la clave de Google Maps en {config.get('clave_env') or CLAVE_GOOGLE_ENV}: el enlace "
                             'va en recta.'], servicio)
    tiempo = float(config.get('tiempo_max_s') or TIEMPO_POR_DEFECTO_S)
    consulta = (str(config.get('url') or URL_GOOGLE) + '?'
                + urlencode({'origin': f'{a[0]:.6f},{a[1]:.6f}', 'destination': f'{b[0]:.6f},{b[1]:.6f}',
                             'mode': str(config.get('perfil') or 'driving'), 'key': clave}))
    try:
        datos = json.loads(pedir(consulta, tiempo).decode('utf-8'))
        if datos.get('status') != 'OK':
            raise KeyError(str(datos.get('status')))
        tramo_g = datos['routes'][0]['legs'][0]
        tramo = [p for paso in tramo_g['steps'] for p in decodificar_polilinea(paso['polyline']['points'])]
        por_la_via = float(tramo_g['distance']['value'])
        inicio = (float(tramo_g['start_location']['lat']), float(tramo_g['start_location']['lng']))
        fin = (float(tramo_g['end_location']['lat']), float(tramo_g['end_location']['lng']))
    except DestinoNoPermitido as exc:                                      # 086:RF-22
        return _recta(a, b, [f'{exc} El enlace va en recta.'], servicio)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:     # RF-85
        motivo = f'no halló ruta ({exc})' if isinstance(exc, (KeyError, IndexError)) else 'no respondió'
        return _recta(a, b, [f'Google Maps {motivo}: el enlace va en recta.'], servicio)
    accesos = [distancia_m(a, inicio), distancia_m(fin, b)]
    puntos = [a] + [p for p in dict.fromkeys(tramo) if p not in (a, b)] + [b]
    avisos = []
    maximo = float(config.get('fuera_de_via_max_m') or 0.0)
    for extremo, metros in zip(('origen', 'destino'), accesos):            # RF-84
        if maximo and metros > maximo:
            avisos.append(f'El {extremo} del enlace queda a {metros:.0f} m de la vía más cercana '
                          f'(máximo {maximo:g} m): revise las distancias mínimas de seguridad.')
    return Ruta(puntos, por_la_via + sum(accesos), distancia_m(a, b), True, servicio, sum(accesos), avisos)


def ruta_por_vias(a: Punto, b: Punto, config: Mapping[str, Any] | None, *,
                  pedir: Callable[[str, float], bytes] = _pedir) -> Ruta:
    """La ruta de ``a`` a ``b`` por la vía, o la recta si no hay enrutador o no responde."""
    config = config or {}
    servicio = str(config.get('servicio') or '').strip().lower()
    if not servicio:                                                   # RF-86
        return _recta(a, b)
    if not salida_permitida('vias'):                                   # 086:RF-22
        return _recta(a, b, [f'{motivo_apagada("vias")} El enlace va en recta.'], servicio)
    if servicio == 'google':                                           # 016:RF-97
        ruta = _ruta_google(a, b, config, pedir)
        # Sin clave o sin respuesta de Google, el enrutador de respaldo del perfil (OSRM) antes que la recta.
        if not ruta.por_via and isinstance(config.get('respaldo'), Mapping):
            otra = ruta_por_vias(a, b, config['respaldo'], pedir=pedir)
            otra.avisos = ruta.avisos + otra.avisos
            return otra
        return ruta
    if servicio != 'osrm':
        return _recta(a, b, [f'Enrutador de vías {servicio!r} desconocido: el enlace va en recta.'])
    url = str(config.get('url') or '').rstrip('/')
    perfil = str(config.get('perfil') or 'driving')
    tiempo = float(config.get('tiempo_max_s') or TIEMPO_POR_DEFECTO_S)
    # RF-83: solo las dos coordenadas, lon,lat como pide OSRM.
    consulta = (f'{url}/route/v1/{perfil}/{a[1]:.6f},{a[0]:.6f};{b[1]:.6f},{b[0]:.6f}'
                f'?overview=full&geometries=geojson')
    try:
        datos = json.loads(pedir(consulta, tiempo).decode('utf-8'))
        ruta = datos['routes'][0]
        tramo = [(float(lat), float(lon)) for lon, lat in ruta['geometry']['coordinates']]
        accesos = [float(w.get('distance') or 0.0) for w in datos.get('waypoints') or []][:2]
        por_la_via = float(ruta['distance'])
    except DestinoNoPermitido as exc:                                      # 086:RF-22, sin bloquear (RF-85)
        return _recta(a, b, [f'{exc} El enlace va en recta.'], servicio)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:     # RF-85
        motivo = 'no halló ruta' if isinstance(exc, (KeyError, IndexError)) else f'no respondió ({exc})'
        return _recta(a, b, [f'El enrutador de vías {motivo}: el enlace va en recta.'], servicio)
    accesos += [0.0] * (2 - len(accesos))
    puntos = [a] + [p for p in tramo if p not in (a, b)] + [b]
    avisos = []
    maximo = float(config.get('fuera_de_via_max_m') or 0.0)
    for extremo, metros in zip(('origen', 'destino'), accesos):            # RF-84
        if maximo and metros > maximo:
            avisos.append(f'El {extremo} del enlace queda a {metros:.0f} m de la vía más cercana '
                          f'(máximo {maximo:g} m): revise las distancias mínimas de seguridad.')
    return Ruta(puntos, por_la_via + sum(accesos), distancia_m(a, b), True, servicio,
                sum(accesos), avisos)
