#!/usr/bin/env python
"""La temperatura horaria histórica de un punto, del archivo público de Open-Meteo (reanálisis ERA5), para el pronóstico.

    python tools/clima_publico.py --latitud -14.07 --longitud -75.73 --desde 2024-12-01 --hasta 2026-11-27 \
        --salida exogenas/temperatura.csv

Deja un CSV con ``fecha_hora`` y ``temperatura_c`` (hora local del punto), el que lee ``leer_exogenas`` del pronóstico
(089:RF-126): el 2026-11-29 la competición de Colab entrenó sin clima y sus modelos no superaban al perfil semanal en la
máxima. Pide la salida ``clima_publico`` (086:RF-66): sin ella no abre la red. No necesita cuenta ni clave.

Códigos de salida: 0 hecho; 2 la salida a internet está apagada o el servicio no respondió; 1 error de uso.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / 'src') not in sys.path:
    sys.path.insert(0, str(REPO / 'src'))

URL = 'https://archive-api.open-meteo.com/v1/archive'
FUENTE = 'Open-Meteo, archivo histórico (reanálisis ERA5)'


def pedir(latitud: float, longitud: float, desde: date, hasta: date, *, abrir=urllib.request.urlopen) -> list[tuple[str, float]]:
    """Las horas y temperaturas del punto entre dos fechas, tal como las da el servicio; las horas sin dato no entran."""
    consulta = urllib.parse.urlencode({'latitude': f'{latitud:.4f}', 'longitude': f'{longitud:.4f}',
                                       'start_date': desde.isoformat(), 'end_date': hasta.isoformat(),
                                       'hourly': 'temperature_2m', 'timezone': 'auto'})
    with abrir(f'{URL}?{consulta}', timeout=60) as r:
        datos = json.loads(r.read().decode('utf-8'))
    horas = (datos.get('hourly') or {}).get('time') or []
    valores = (datos.get('hourly') or {}).get('temperature_2m') or []
    return [(h, float(v)) for h, v in zip(horas, valores) if v is not None]


def escribir(filas: list[tuple[str, float]], salida: Path) -> None:
    from convertersmartgrid.dominio.util import publicar_duradero
    import io
    texto = io.StringIO()
    w = csv.writer(texto, lineterminator='\n')
    w.writerow(('fecha_hora', 'temperatura_c', 'fuente'))
    for h, v in filas:
        w.writerow((h if len(h) > 16 else h + ':00', f'{v:.1f}', FUENTE))
    publicar_duradero(salida, texto.getvalue())


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--latitud', type=float, required=True)
    p.add_argument('--longitud', type=float, required=True)
    p.add_argument('--desde', type=date.fromisoformat, required=True, help='Primer día (AAAA-MM-DD)')
    p.add_argument('--hasta', type=date.fromisoformat, required=True, help='Último día (AAAA-MM-DD)')
    p.add_argument('--salida', type=Path, required=True, help='El CSV que se deja')
    a = p.parse_args(argv)
    if not (-90 <= a.latitud <= 90 and -180 <= a.longitud <= 180) or a.hasta < a.desde:
        print('Latitud, longitud o fechas imposibles.', file=sys.stderr)
        return 1
    from convertersmartgrid.dominio.salidas_red import salida_permitida
    if not salida_permitida('clima_publico'):                                    # 086:RF-66
        print('La salida a internet del clima público está apagada: no se pide la temperatura.', file=sys.stderr)
        return 2
    # Tres intentos: el 2026-11-29 la primera petición se cortó a los dos minutos (WinError 10060) y la siguiente
    # respondió en dos segundos.
    for intento in range(1, 4):
        try:
            filas = pedir(a.latitud, a.longitud, a.desde, a.hasta)
            break
        except (OSError, ValueError) as exc:
            print(f'El servicio de clima no respondió (intento {intento} de 3): {exc}', file=sys.stderr)
            if intento == 3:
                return 2
            time.sleep(5 * intento)
    if not filas:
        print('El servicio no devolvió ninguna hora con temperatura.', file=sys.stderr)
        return 2
    escribir(filas, a.salida)
    print(f'Temperatura: {len(filas)} horas de {filas[0][0]} a {filas[-1][0]} en {a.salida}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
