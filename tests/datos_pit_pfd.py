"""Datos sintéticos del PIT sobre un .pfd (spec 107, RF-161 a RF-184): un diagnóstico ``csg-pfd-diagnostico-v1`` como el
de ``tools/pfd_diagnostico.py`` y un F-100 con su F-121, inventados. Ninguna empresa ni red real: la forma es la de una
fijación (diagnóstico por año, alternativas por sistema, valorización con horizonte largo, variaciones por plan)."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import openpyxl

PRJ = '\\Usuario.IntUser\\PIT-PRUEBA.IntFolder\\Modelo vigente.IntPrj'
ANIOS = (2026, 2027)

#: barra → P del F-121 por año (MW).
F121 = {
    'ABC010': {2026: 5.0, 2027: 5.5, 2032: 7.0},      # en una carga
    'PQR010': {2026: 4.0, 2027: 4.4, 2032: 5.0},      # en una carga
    'DEFNO010': {2026: 10.0, 2027: 11.0, 2032: 12.0},  # repartida en dos cargas (60 % y 40 %)
    'GHI010': {2026: 3.0, 2027: 3.3, 2032: 4.0},      # con otro valor
    'JKL010': {2026: 2.0, 2027: 2.2, 2032: 2.5},      # fuera del área, en la red troncal
    'MNO220': {2026: 8.0, 2027: 8.8, 2032: 9.0},      # sin carga
}


def _t(anio: int) -> float:
    return datetime(anio, 3, 1, tzinfo=timezone.utc).timestamp()


def _carga(red: str, sitio: str, nombre: str, p: float) -> dict:
    return {'carga': nombre, 'ruta': f'{PRJ}\\Network Model.IntPrjfolder\\Network Data.IntPrjfolder\\{red}.ElmNet\\'
                                     f'{sitio}.ElmSite\\{nombre}.ElmLod',
            'alimentador': None, 'p_mw': p, 'q_mvar': p / 3, 'escala': 1.0, 'fuera_de_servicio': False}


def cargas_del_anio(anio: int, *, con_f121: bool = True) -> list[dict]:
    f = {b: v.get(anio, 0.0) for b, v in F121.items()}
    k = 1.0 if con_f121 else 1.137                   # la valorización lleva otra demanda
    area = [_carga('AREA', 'SET Abc', 'lod abc10', round(f['ABC010'] * k, 2)),
            _carga('AREA', 'SET Pqr', 'lod pqr10', round(f['PQR010'] * k, 2)),
            _carga('AREA', 'SET Defno', 'lod defno10a', round(f['DEFNO010'] * 0.6 * k, 2)),
            _carga('AREA', 'SET Defno', 'lod defno10b', round(f['DEFNO010'] * 0.4 * k, 2)),
            _carga('AREA', 'SET Ghi', 'lod ghi10', round(f['GHI010'] * 1.5 * k, 2))]
    troncal = [_carga('TRONCAL', f'S{i}', f'lod t{i}', 50.0 + 3.7 * i) for i in range(40)]
    troncal.append(_carga('TRONCAL', 'SET Jkl', 'lod jkl10', round(f['JKL010'] * k, 2)))
    return area + troncal


def _caso(carpeta: str, anio: int, *, con_f121: bool = True, escenario: str | None = None) -> dict:
    nombre = str(anio)
    esc = escenario or nombre
    return {'caso': nombre, 'ruta': f'{PRJ}\\Study Cases.IntPrjfolder\\{carpeta}.IntFolder\\{nombre}.IntCase',
            'hora_estudio': _t(anio), 'fecha_estudio': datetime.fromtimestamp(_t(anio), timezone.utc)
            .strftime('%Y-%m-%d %H:%M:%S'),
            'escenario': esc, 'escenario_ruta': f'{PRJ}\\Network Model.IntPrjfolder\\Operation Scenarios.IntPrjfolder\\'
                                                f'{carpeta}.IntFolder\\{esc}.IntScenario',
            'variaciones_activas': [], 'variaciones_rutas': [], 'cargas': cargas_del_anio(anio, con_f121=con_f121)}


def _carpeta_ruta(carpeta: str) -> str:
    return '\\'.join(f'{p}.IntFolder' for p in carpeta.split('\\'))


def _variacion(carpeta: str, nombre: str, anio_etapa: int) -> dict:
    ruta = f'{PRJ}\\Network Model.IntPrjfolder\\Variations.IntPrjfolder\\{_carpeta_ruta(carpeta)}\\{nombre}.IntScheme'
    t = datetime(anio_etapa, 1, 1, tzinfo=timezone.utc).timestamp()
    return {'variacion': nombre, 'ruta': ruta, 'etapas': [{
        'etapa': 'Etapa', 'ruta': ruta + '\\Etapa.IntSstage', 'instante': t, 'fecha': f'{anio_etapa}-01-01 00:00:00',
        'anio': anio_etapa, 'excluida': False, 'cambios': [{'tipo': 'alta', 'clase': 'ElmTerm', 'nombre': 'B'}],
        'altas': 1, 'bajas': 0, 'cambiados': 0}]}


def diagnostico(*, variaciones: list[dict] | None = None, casos: list[dict] | None = None,
                sha: str = 'a' * 64) -> dict:
    """El diagnóstico de un .pfd de referencia: «1. DIAGNOSTICO» y «ALTERNATIVAS\\SIS\\ALT 1» con el F-121 en sus
    cargas, «2. SER» con otra demanda y el horizonte largo (2032), y variaciones de dos planes, una reprogramada."""
    if casos is None:
        casos = [*[_caso('1. DIAGNOSTICO', a) for a in ANIOS],
                 *[_caso('ALTERNATIVAS\\SIS\\ALT 1', a) for a in ANIOS],
                 *[_caso('2. SER', a, con_f121=False) for a in (*ANIOS, 2032)]]
        for c in casos:
            partes = c['ruta'].split('\\Study Cases.IntPrjfolder\\')
            carpeta = partes[1].rsplit('\\', 1)[0].replace('.IntFolder', '')
            c['ruta'] = f'{partes[0]}\\Study Cases.IntPrjfolder\\{_carpeta_ruta(carpeta)}\\{c["caso"]}.IntCase'
            c['escenario_ruta'] = (f'{PRJ}\\Network Model.IntPrjfolder\\Operation Scenarios.IntPrjfolder\\'
                                   f'{_carpeta_ruta(carpeta)}\\{c["escenario"]}.IntScenario')
    if variaciones is None:
        variaciones = [_variacion('Variaciones\\1. PI 2017-2021', '2019_Obra_A', 2020),     # reprogramada
                       _variacion('Variaciones\\1. PI 2017-2021', '2018_Obra_B', 2018),
                       _variacion('Variaciones\\2. PI 2025-2029\\Alternativa 1', '2027_Nueva', 2027)]
    escenarios = [{'escenario': c['escenario'], 'ruta': c['escenario_ruta'], 'casos': [c['caso']]} for c in casos]
    escenarios.append({'escenario': 'Suelto', 'ruta': f'{PRJ}\\Operation Scenarios.IntPrjfolder\\4. OTROS.IntFolder\\'
                                                      'Suelto.IntScenario', 'casos': []})
    return {'esquema': 'csg-pfd-diagnostico-v1', 'fichero': 'modelo.pfd', 'sha256': sha,
            'proyectos': [{'proyecto': 'Modelo vigente', 'red': {'redes': [{'red': 'AREA'}, {'red': 'TRONCAL'}]},
                           'casos': casos, 'escenarios': escenarios, 'variaciones': variaciones}]}


def variacion(carpeta: str, nombre: str, anio_etapa: int) -> dict:
    return _variacion(carpeta, nombre, anio_etapa)


def libro_f100(ruta: Path, *, periodo: str = '2025 - 2029', anios=(2024, 2025, 2026, 2027, 2028, 2029, 2030, 2031,
                                                                     2032)) -> Path:
    """Un F-100 con su F-121 por barra (cabecera SISTEMA, SUBESTACIÓN, BARRA, TENSIÓN y la fila de los años)."""
    wb = openpyxl.Workbook()
    hoja = wb.active
    hoja.title = 'F-121'
    hoja.append([f'PLAN DE INVERSIONES {periodo}'])
    hoja.append(['ÁREA DE DEMANDA: 99'])
    hoja.append(['SISTEMA', 'SUBESTACIÓN', 'BARRA', 'TENSIÓN (kV)', 'MÁXIMA DEMANDA (MW)'])
    hoja.append([None, None, None, None, *anios])
    for barra, serie in F121.items():
        kv = 220 if barra.endswith('220') else 10
        hoja.append(['SIS', f'SET {barra[:3].title()}', barra, kv, *[serie.get(a, serie.get(2032)) for a in anios]])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    wb.save(ruta)
    return ruta
