"""Dataset regulatorio de todas las distribuidoras, partido por empresa y con seudónimos para Colab (116:RF-18, RF-19).

Usuario, 2026-12-08: «tienen que hacer el dataset para todas las empresas distribuidoras; este conversor es universal;
también los de inteligencia artificial deben operar para todas las empresas». Cada fila es una concesionaria en un mes de
corte de la supervisión del PIT y un año previsto de su periodo: elementos previstos, en servicio y la brecha, con los
meses que lleva vencido ese año. Los factores de frenaje van aparte, uno por fila, para que un clasificador o el
asistente aprendan por qué se retrasa un plan.

RF-19: ninguna empresa está a la vez en dos particiones. Las de prueba las elige quien construye (las que el conversor
usa para examinar, nunca para entrenar); de las demás, la validación sale por la huella de su seudónimo (estable entre
corridas) y el resto entrena. Así la validación mide si lo aprendido vale para una empresa que el modelo no vio.

El nombre de cada empresa no sale del equipo: va un seudónimo con la sal local de Colab (113:RF-23); el informe del
dataset dice cuántas empresas, filas e informes hay y qué filas de los informes no se pudieron leer.
"""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Iterable, Mapping

from convertersmartgrid.dominio.supervision_pit import Informe, clave_empresa
from convertersmartgrid.dominio.util import publicar_duradero, write_json_atomic

PARTICIONES = ('entrenamiento', 'validacion', 'prueba')
#: Una de cada tantas empresas que no son de prueba va a validación (por la huella de su seudónimo).
CADA_VALIDACION = 5


def seudonimo(empresa: str, sal: bytes) -> str:
    return 'EMP_' + hashlib.sha256(sal + empresa.encode('utf-8')).hexdigest()[:10]


def particion_de(empresa: str, *, prueba: set[str], sal: bytes) -> str:
    if empresa in prueba:
        return 'prueba'
    huella = int(hashlib.sha256(b'particion' + sal + empresa.encode('utf-8')).hexdigest(), 16)
    return 'validacion' if huella % CADA_VALIDACION == 0 else 'entrenamiento'


def _meses_vencido(anio: int | None, corte: str) -> int | None:
    """Meses desde el fin del año previsto (diciembre) hasta el corte; negativo si aún no vence; None sin año (la fila
    es el periodo entero) o sin corte."""
    if not corte or anio is None:
        return None
    return (int(corte[:4]) - anio) * 12 + int(corte[5:7]) - 12


def construir(informes: Iterable[Informe], *, sal: bytes, prueba: Iterable[str] = (),
              alias: Mapping[str, str] | None = None) -> dict:
    """Las filas de cumplimiento y de frenaje, con seudónimo y partición, y el resumen.

    ``alias``: nombre del informe → nombre canónico (p. ej. una concesionaria que un periodo escribe con su sigla y otro
    con su razón social). Sin él, cada escritura es una empresa.
    """
    canon = {clave_empresa(k): clave_empresa(v) for k, v in (alias or {}).items()}
    prueba = {canon.get(clave_empresa(p), clave_empresa(p)) for p in prueba}
    filas: dict[tuple, dict] = {}
    frenaje, descartadas, leidos = [], [], 0
    for inf in informes:
        leidos += 1
        descartadas += [{'informe': inf.nombre, 'linea': d} for d in inf.descartadas]
        for f in inf.filas:
            empresa = canon.get(f.empresa, f.empresa)
            # El mismo corte puede venir en dos informes (una reedición): manda el último leído.
            filas[(empresa, f.periodo, f.corte, f.anio)] = {
                'empresa': seudonimo(empresa, sal), 'periodo': f.periodo, 'corte': f.corte, 'anio_previsto': f.anio,
                'previstos': f.previstos, 'en_servicio': f.en_servicio, 'pendientes': f.previstos - f.en_servicio,
                'concluido_sin_acta': f.concluido_sin_acta,
                'cumplimiento': round(f.en_servicio / f.previstos, 4) if f.previstos else None,
                'meses_vencido': _meses_vencido(f.anio, f.corte),
                'particion': particion_de(empresa, prueba=prueba, sal=sal)}
        for fr in inf.frenaje:
            empresa = canon.get(fr['empresa'], fr['empresa'])
            frenaje.append({'empresa': seudonimo(empresa, sal), 'corte': fr['corte'], 'factor': fr['factor'],
                            'particion': particion_de(empresa, prueba=prueba, sal=sal)})
    cumplimiento = sorted(filas.values(), key=lambda r: (r['empresa'], r['periodo'], r['corte'],
                                                          r['anio_previsto'] or 0))
    vistas = {f['empresa'] for f in cumplimiento} | {f['empresa'] for f in frenaje}
    por_particion = Counter(r['particion'] for r in cumplimiento)
    return {'cumplimiento': cumplimiento, 'frenaje': frenaje, 'descartadas': descartadas,
            'resumen': {'informes': leidos, 'empresas': len(vistas),
                        'empresas_por_particion': {p: len({r['empresa'] for r in cumplimiento + frenaje
                                                           if r['particion'] == p}) for p in PARTICIONES},
                        'filas_por_particion': {p: por_particion.get(p, 0) for p in PARTICIONES},
                        'factores_frenaje': len(frenaje), 'lineas_descartadas': len(descartadas),
                        'cortes': sorted({r['corte'] for r in cumplimiento if r['corte']})}}


def escribir(dataset: dict, destino: Path | str) -> dict:
    """Una carpeta nueva con un JSONL por tabla y partición y su manifiesto con huellas; nunca pisa otra."""
    destino = Path(destino)
    if destino.exists() and any(destino.iterdir()):
        raise ValueError(f'{destino} ya tiene contenido: el dataset anterior no se pisa.')
    destino.mkdir(parents=True, exist_ok=True)
    ficheros = {}
    for tabla in ('cumplimiento', 'frenaje'):
        for p in PARTICIONES:
            filas = [{k: v for k, v in r.items() if k != 'particion'} for r in dataset[tabla] if r['particion'] == p]
            ruta = destino / f'{tabla}_{p}.jsonl'
            publicar_duradero(ruta, ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in filas))
            ficheros[ruta.name] = {'filas': len(filas), 'sha256': hashlib.sha256(ruta.read_bytes()).hexdigest()}
    manifiesto = {'resumen': dataset['resumen'], 'ficheros': ficheros,
                  'sha256': hashlib.sha256(json.dumps(ficheros, sort_keys=True).encode()).hexdigest()}
    write_json_atomic(destino / 'dataset_manifest.json', manifiesto)
    # Lo que no se leyó se queda en el equipo con su línea original (lleva nombres): sirve para mejorar el lector.
    return manifiesto
