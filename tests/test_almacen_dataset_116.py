"""Spec 116, RF-43 a RF-54: la base viva del dataset regulatorio, sus versiones, la calidad y los episodios.

Todo con filas inventadas, con seudónimos de juguete: ningún nombre ni dato de una distribuidora."""
from __future__ import annotations

import csv
import json
import sqlite3
from datetime import datetime

import pytest

from convertersmartgrid.aplicacion import almacen_dataset as ad
from convertersmartgrid.aplicacion import calidad_dataset as cd
from convertersmartgrid.aplicacion import dataset_regulatorio as dr

SAL = b'sal-de-prueba'
EA, EB, EZ = (dr.seudonimo(n, SAL) for n in ('EMPA', 'EMPB', 'EMPZ'))


def _obra(emp, codigo, *, particion='entrenamiento', costo=100.0, anio=2042, kv=22.9, estado='aprobada', **kw):
    return {'empresa': emp, 'periodo': '2041-2045', 'obra': f'OBR_{emp[-4:]}_{codigo}', 'tipo': 'linea',
            'modulo': 'Nueva terna 22,9 kV', 'nivel_tension_kv': kv, 'metrado': 1.5, 'unidad': 'km', 'costo': costo,
            'moneda': 'USD', 'costo_primera_etapa': costo, 'anio_entrada': anio, 'estado_regulador': estado,
            'etapa': 'aprobacion', 'etapas': ['propuesta', 'aprobacion'], 'documento': f'DOC_{codigo}',
            'particion': particion, **kw}


def _dataset(obras, documentos=()):
    return {'cumplimiento': [], 'frenaje': [], 'elementos': [], 'sanciones': [], 'obras_pit': list(obras),
            'obras_vad': [], 'obras_pide': [], 'elementos_vnr': [], 'documentos': list(documentos),
            'estructuras': [], 'resumen': {'empresas': 2}, 'frenaje_sin_nombres': dr.FRENAJE_SIN_NOMBRES}


def _obras_base():
    return [_obra(EA, i) for i in range(30)] + [_obra(EB, i, particion='validacion', costo=50.0) for i in range(5)]


def test_rf43_rf44_la_base_se_consulta_y_sus_exportaciones_cuentan_lo_mismo(tmp_path):
    """116:RF-43, RF-44, RF-45 — una base SQLite con su tabla por entregable, la partición como columna, índices y la
    clave natural; el Parquet, el CSV y el JSONL de la versión con las mismas filas que la base, y el Excel solo con
    los resúmenes."""
    m = dr.escribir_version(_dataset(_obras_base()), tmp_path, fecha=datetime(2026, 12, 17, 10))
    base = tmp_path / dr.BASE
    cn = sqlite3.connect(base)
    try:
        n_e = cn.execute("SELECT COUNT(*) FROM obras_pit WHERE particion='entrenamiento' AND vigente=1").fetchone()[0]
        indices = {r[1] for r in cn.execute("PRAGMA index_list('obras_pit')")}
    finally:
        cn.close()
    assert n_e == 30 and {'u_obras_pit', 'i_obras_pit_empresa', 'i_obras_pit_periodo', 'i_obras_pit_particion'} <= indices
    carpeta = tmp_path / f'{dr.PREFIJO}v0001_20261217_100000'
    assert m['carpeta'] == str(carpeta) and m['version'] == 1
    assert ad.leer_parquet(carpeta / 'parquet' / 'obras_pit_entrenamiento.parquet').__len__() == 30
    assert len(ad.leer_parquet(carpeta / 'parquet' / 'obras_pit_validacion.parquet')) == 5
    with (carpeta / 'csv' / 'obras_pit.csv').open(encoding='utf-8-sig') as f:
        assert sum(1 for _ in csv.DictReader(f)) == 35
    assert m['ficheros']['obras_pit_entrenamiento.jsonl']['filas'] == 30
    leido = dr.leer(carpeta)
    assert len(leido['obras_pit']['entrenamiento']) == 30 and leido['obras_pit']['entrenamiento'][0]['etapas'] == [
        'propuesta', 'aprobacion']
    from openpyxl import load_workbook
    hojas = load_workbook(carpeta / ad.CALIDAD_XLSX, read_only=True).sheetnames
    assert set(hojas) == {'resumen', 'cuarentena', 'nulos', 'puerta'}
    with pytest.raises(ad.AlmacenError, match='Excel admite'):
        ad.escribir_calidad(tmp_path / 'x.xlsx', {'todo': (['a'], [[1]] * ad.FILAS_EXCEL)})
    # RF-44: una exportación tocada no pasa ``verificar``.
    (carpeta / 'csv' / 'obras_pit.csv').write_text('otra cosa', encoding='utf-8')
    with pytest.raises(dr.DatasetRegulatorioError, match='obras_pit.csv'):
        dr.verificar(carpeta)


def test_rf46_dos_construcciones_seguidas_solo_suman_lo_nuevo(tmp_path):
    """116:RF-46 — la segunda construcción inserta lo nuevo, actualiza lo cambiado, marca de baja lo que ya no viene
    (sin borrarlo), deja igual lo demás y sube la versión; cada versión con su carpeta y su huella."""
    dr.escribir_version(_dataset(_obras_base()), tmp_path, fecha=datetime(2026, 12, 17, 10))
    segunda = _obras_base()[1:]                                  # la 0 ya no viene
    segunda[1] = {**segunda[1], 'costo': 999.0}                  # la 2 cambia
    segunda.append(_obra(EA, 99))                                # una nueva
    m = dr.escribir_version(_dataset(segunda), tmp_path, fecha=datetime(2026, 12, 18, 10))
    vb = m['version_base']
    assert m['version'] == 2 and (vb['nuevas'], vb['cambiadas'], vb['bajas']) == (1, 1, 1)
    assert vb['detalle']['obras_pit']['iguales'] == 33
    todas = ad.filas(tmp_path / dr.BASE, 'obras_pit', todas=True)
    assert len(todas) == 36                                      # nada se borró
    baja = next(f for f in todas if f['obra'].endswith('_0') and f['empresa'] == EA)
    assert baja['vigente'] == 0 and baja['version_baja'] == 2 and baja['version_alta'] == 1
    cambiada = next(f for f in todas if f['obra'].endswith('_2') and f['empresa'] == EA)
    assert cambiada['costo'] == 999.0 and cambiada['version_cambio'] == 2
    assert [v['version'] for v in ad.versiones(tmp_path / dr.BASE)] == [1, 2]
    assert dr.vigente({dr.VARIABLE: str(tmp_path)}).name.startswith(f'{dr.PREFIJO}v0002_')
    # Las dos versiones siguen verificando contra la base (cada una con su huella).
    for c in tmp_path.glob(f'{dr.PREFIJO}v*'):
        dr.verificar(c)
    # Una construcción sin las tablas de los expedientes (solo los informes) no las da de baja.
    m3 = dr.escribir_version({k: v for k, v in _dataset([]).items() if k not in dr.TABLAS_EXPEDIENTES}, tmp_path,
                             fecha=datetime(2026, 12, 19))
    assert m3['version'] == 3 and 'obras_pit' not in m3['version_base']['detalle']
    assert len(ad.filas(tmp_path / dr.BASE, 'obras_pit')) == 35


def test_rf47_un_estudio_elaborado_entra_con_su_marca(tmp_path):
    """116:RF-47 — los estudios de la web (``estudios_elaborados``) entran a ``documentos`` con ``origen = conversor``,
    con seudónimo y sin los nombres que el registro declara; los del regulador siguen con el suyo."""
    registros = [{'fuente': 'pide', 'tipo': 'pide', 'espacio': 'esp1', 'documento': 'Informe PIDE', 'seccion': '3.1',
                  'datos': {'periodo': '2027'}, 'texto': 'El alimentador NORTE01 de Empresa Gamma se refuerza.',
                  'forma': 'seccion', 'nombres': {'alimentador': ['NORTE01']}}]
    docs = dr.documentos_de_estudios(registros, empresa='Empresa Gamma', sal=SAL)
    assert docs[0]['origen'] == 'conversor' and docs[0]['entregable'] == 'pide' and docs[0]['periodo'] == '2027'
    assert 'NORTE01' not in docs[0]['texto'] and 'Gamma' not in docs[0]['texto']
    del_regulador = {'empresa': EA, 'entregable': 'pit', 'periodo': '2041', 'etapa': 'propuesta',
                     'tipo_documento': 'informe', 'documento': 'DOC_x', 'parte': 1, 'texto': 'Memoria descriptiva',
                     'particion': 'entrenamiento'}
    m = dr.escribir_version(_dataset(_obras_base(), [del_regulador, *docs]), tmp_path,
                            fecha=datetime(2026, 12, 17), origenes=('regulador', 'conversor'))
    filas = dr.leer(m['carpeta'], ('entrenamiento', 'validacion', 'prueba'))['documentos']
    origenes = sorted(f['origen'] for p in filas.values() for f in p)
    assert origenes == ['conversor', 'regulador']


def test_rf48_un_corte_a_mitad_deja_la_version_anterior(tmp_path, monkeypatch):
    """116:RF-48 — si la actualización se corta, la transacción se deshace: la base queda en la versión anterior con
    sus filas y su huella."""
    dr.escribir_version(_dataset(_obras_base()), tmp_path, fecha=datetime(2026, 12, 17))
    base = tmp_path / dr.BASE
    antes = (ad.versiones(base), ad.filas(base, 'obras_pit', todas=True))
    original = ad._a_sql
    llamadas = {'n': 0}

    def corta(columna, v):
        llamadas['n'] += 1
        if llamadas['n'] > 200:
            raise KeyboardInterrupt('corte a mitad')
        return original(columna, v)

    monkeypatch.setattr(ad, '_a_sql', corta)
    nuevas = _obras_base() + [_obra(EA, 100 + i) for i in range(20)]
    with pytest.raises(KeyboardInterrupt):
        dr.escribir_version(_dataset(nuevas), tmp_path, fecha=datetime(2026, 12, 18))
    assert llamadas['n'] > 200
    assert (ad.versiones(base), ad.filas(base, 'obras_pit', todas=True)) == antes
    assert ad.version_actual(base) == 1


def test_rf48_el_reentreno_solo_se_propone_con_filas_nuevas(tmp_path):
    """116:RF-48 — ``propuesta_de_reentreno`` cuenta lo nuevo desde la versión del modelo en uso y lo pasa a la regla
    de 113:RF-95; sin filas nuevas, nunca se propone."""
    dr.escribir_version(_dataset(_obras_base()), tmp_path, fecha=datetime(2026, 12, 17))
    sin = dr.propuesta_de_reentreno(tmp_path, 'madrl_obras', 1, hay_modelo_en_uso=True)
    assert sin['recomendar'] is False and sin['filas_nuevas'] == 0
    dr.escribir_version(_dataset(_obras_base() + [_obra(EA, 200 + i) for i in range(15)]), tmp_path,
                        fecha=datetime(2026, 12, 18))
    con = dr.propuesta_de_reentreno(tmp_path, 'madrl_obras', 1, hay_modelo_en_uso=True)
    assert con['filas_nuevas'] >= 15 and con['version_base'] == 2 and con['criterios']['volumen']


def test_rf50_un_valor_fuera_de_rango_va_a_cuarentena(tmp_path):
    """116:RF-49, RF-50 — una tensión en voltios sin convertir, un año imposible y una página de OCR que es ruido no
    entran al entrenamiento: quedan en la tabla ``cuarentena`` con su causa."""
    malas = [_obra(EA, 500, kv=22900.0), _obra(EA, 501, anio=2104)]
    ruido = {'empresa': EA, 'entregable': 'pit', 'periodo': '2041', 'etapa': 'propuesta', 'tipo_documento': 'informe',
             'documento': 'DOC_r', 'parte': 1, 'texto': '~~ ¦¦ ;; ## ** �', 'particion': 'entrenamiento'}
    m = dr.escribir_version(_dataset(_obras_base() + malas, [ruido]), tmp_path, fecha=datetime(2026, 12, 17))
    cuarentena = ad.filas(tmp_path / dr.BASE, dr.CUARENTENA)
    causas = sorted(q['causa'] for q in cuarentena)
    assert len(causas) == 3 and any('nivel_tension_kv fuera de rango' in c for c in causas)
    assert any('anio_entrada fuera de rango' in c for c in causas) and 'texto roto (OCR o codificación)' in causas
    entrenamiento = dr.leer(m['carpeta'])['obras_pit']['entrenamiento']
    assert len(entrenamiento) == 30 and not dr.leer(m['carpeta'])['documentos']['entrenamiento']
    assert m[dr.CALIDAD]['cuarentena']['filas'] == 3


def test_rf51_las_estadisticas_salen_solo_de_entrenamiento(tmp_path):
    """116:RF-51 — media, desviación, mínimo y máximo de cada característica con la partición de entrenamiento; la de
    validación (otro costo) no las mueve; van en el manifiesto de la versión y en el del paquete de Colab."""
    m = dr.escribir_version(_dataset(_obras_base()), tmp_path, fecha=datetime(2026, 12, 17))
    costo = m['estadisticas']['obras_pit']['costo']
    assert costo['n'] == 30 and costo['media'] == 100.0 and costo['minimo'] == 100.0 and costo['maximo'] == 100.0
    z = cd.normalizar({'costo': 100.0, 'metrado': 3.0}, 'obras_pit', {'obras_pit': {'metrado': {'media': 1.5,
                                                                                               'desviacion': 0.5}}})
    assert z == {'costo': 100.0, 'metrado': 3.0}
    paquete = dr.copiar_para_colab(m['carpeta'], tmp_path / 'colab')
    assert paquete['version'] == 1 and paquete['estadisticas'] == m['estadisticas']
    assert paquete['parquet']['parquet/obras_pit_entrenamiento.parquet']['filas'] == 30


def test_rf52_el_paquete_no_sale_con_la_calidad_en_rojo(tmp_path):
    """116:RF-52 — más de la quinta parte de una tabla en cuarentena pone la puerta en rojo, con su motivo en el Excel
    y en el manifiesto; ``copiar_para_colab`` no saca ese dataset."""
    malas = [_obra(EA, 300 + i, kv=13200.0) for i in range(20)]
    m = dr.escribir_version(_dataset(_obras_base() + malas), tmp_path, fecha=datetime(2026, 12, 17))
    assert m[dr.CALIDAD]['puerta'] == 'rojo' and 'obras_pit' in m[dr.CALIDAD]['motivos'][0]
    with pytest.raises(dr.DatasetRegulatorioError, match='calidad del dataset está en rojo'):
        dr.copiar_para_colab(m['carpeta'], tmp_path / 'colab')
    # Una caída de más de la mitad de las filas respecto de la versión anterior también es rojo.
    inf = cd.informe({'obras_pit': [{}] * 10}, [], anterior={'obras_pit': 40})
    assert inf['puerta'] == 'rojo' and 'pierde' in inf['motivos'][0]


def test_rf53_episodio_desde_un_expediente_con_su_tupla():
    """116:RF-53 — una cartera inventada da un episodio por empresa, entregable y periodo; un paso por año con la
    observación, la acción (familias de obra y su escalón de los entornos, 114:RF-124), la recompensa con sus términos,
    la transición al año siguiente y el fin; lo que el expediente no trae queda en ``faltantes``."""
    from convertersmartgrid.adaptadores.episodios_regulatorios import OBSERVACION_DEL_FLUJO, episodios_de_obras
    obras = [_obra(EA, 1, anio=2042), _obra(EA, 2, anio=2042, estado='observada'), _obra(EA, 3, anio=2044),
             _obra(EA, 4, anio=None)]
    episodios, pasos = episodios_de_obras({'obras_pit': obras})
    assert len(episodios) == 1 and episodios[0]['tarea'] == 'pit' and episodios[0]['pasos'] == 2
    assert episodios[0]['marca'] == 'expediente' and 'anio_entrada de 1 obras' in episodios[0]['faltantes']
    p0, p1 = pasos
    assert json.loads(p0['observacion'])['anio'] == 2042 and json.loads(p0['siguiente']) == {'anio': 2044}
    accion = json.loads(p0['accion'])
    assert accion['inversion_usd'] == 200.0 and accion['metrado_km'] == 3.0 and len(accion['obras']) == 2
    assert json.loads(p0['recompensa_terminos']) == {'costo_usd': -200.0, 'aprobacion_regulador': 0.0}
    assert p0['recompensa'] == 0.0 and p0['hecho'] == 0 and p1['hecho'] == 1 and json.loads(p1['siguiente']) is None
    assert set(OBSERVACION_DEL_FLUJO) <= set(p0['faltantes'])
    # Los episodios pasan la calidad y entran a la base con su tabla.
    limpias, cuarentena = cd.limpiar({'pasos': pasos, 'episodios': episodios},
                                     {t: dr.CAMPOS[t] for t in ('pasos', 'episodios')})
    assert not cuarentena and len(limpias['pasos']) == 2
