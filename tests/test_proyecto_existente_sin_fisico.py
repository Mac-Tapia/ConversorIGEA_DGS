"""101:RF-28 ('sin_fichas_bancos_ni_aperturas_al_recalibrar') — Spec 101 (RF-21, RF-23): en una recalibración o en un proyecto de DIgSILENT que el conversor no creó, nada físico.

Auditoría del 2026-12-11 sobre NA(1) y PI(1), copias hechas a mano en DIgSILENT: la calibración marcada «sin cambios
físicos» reasignaba 1 927 y 2 979 tramos a su ficha, ponía los bancos existentes a su máxima, abría la cabecera de AL107
por falta de medida y el escaneo ponía en operación los equipos apagados del operador. El usuario: «la recalibración sin
modificación física, pero si existe algo físico que no deja converger, se debe corregir». Los dobles de DIgSILENT y de la
web de estas pruebas son sintéticos.
"""
from __future__ import annotations

import json

import pytest

from apoyo import cargar_herramienta


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_cabecera_pf_existente', tools_en_path=True)


class _Linea:
    def __init__(self, nombre):
        self.loc_name = nombre
        self.typ_id = None


class _Alims:
    def __init__(self, lineas):
        self._lineas = lineas

    def objetos(self, feeder, clase):
        return list(self._lineas) if clase == 'ElmLne' else []


@pytest.mark.parametrize('plan', [{'project': 'P', 'recalibracion': 1},
                                  {'project': 'P(1)', 'recalibracion': 0, 'solo_demandas': True}])
def test_101_rf21_rf23_los_tramos_no_cambian_de_tipo(guion, monkeypatch, plan):
    """101:RF-21, RF-23 — en una recalibración o en un proyecto existente, los conductores no se pasan a su ficha: el
    tipo de cada tramo es del operador. La primera calibración de un proyecto propio sí los pone."""
    llamadas = []
    monkeypatch.setattr(guion, 'poner_fichas', lambda *a, **k: llamadas.append(a) or {'cambios': []})
    informes = [{'avisos': []}]
    guion._conductores_con_ficha(object(), plan, ['F1'], _Alims([_Linea('L1')]), informes)
    assert llamadas == []
    assert 'omitido' in informes[0]['conductores_ficha']
    guion._conductores_con_ficha(object(), {'project': 'P', 'recalibracion': 0}, ['F1'], _Alims([_Linea('L1')]),
                                 [{'avisos': []}])
    assert len(llamadas) == 1


def test_101_rf23_el_proyecto_existente_tambien_deja_fuera_de_servicio_a_los_sin_medicion(guion, monkeypatch):
    """101:RF-23 enmendado, con 022:RF-112 — en un proyecto existente, el alimentador sin medición válida también se deja
    fuera de servicio en su escenario: es operación, no un cambio de la red (usuario, 11-12: «las fuentes que no tienen
    medición se desactivan»)."""
    monkeypatch.setattr(guion, '_causas_fuera_de_servicio', lambda planes: {'AL107': 'sin medición'})
    abiertos = []
    monkeypatch.setattr(guion, 'activar_proyecto', lambda *a, **k: object())
    monkeypatch.setattr(guion, 'anio_del_plan', lambda plan: None)

    class _Esc:
        def Save(self):
            pass

    class _Caso:
        loc_name = 'Sin proyecto'

        def Activate(self):
            pass

    class _App:
        def GetActiveStudyCase(self):
            return None

        def GetActiveScenario(self):
            return _Esc()

    monkeypatch.setattr(guion, 'caso_del_sistema', lambda app, clave, anio: _Caso() if clave == 'sin' else None)
    monkeypatch.setattr(guion, '_fuera_de_servicio',
                        lambda app, prj, causas, abrir=True: abiertos.append(dict(causas)) or {f: 'abierta' for f in causas})
    hecho = guion._abrir_en_sin_proyecto(_App(), [{'project': 'P(1)', 'feeder': 'AL107', 'solo_demandas': True}])
    assert abiertos == [{'AL107': 'sin medición'}]
    assert hecho['fuera_de_servicio']['AL107']['hecho'] == 'abierta'
    assert any('AL107' in a and 'Fuera de servicio' in a for a in hecho['avisos'])


def test_101_rf21_los_tipos_se_comparan_por_su_nombre_completo(guion):
    """101:RF-21 — dos envoltorios del mismo objeto de DIgSILENT son el mismo tipo: la API devuelve otro en cada lectura
    y, comparando con ``is``, todos los tramos «cambiaban» (NA(1) y PI(1), 11-12)."""
    class _Obj:
        def __init__(self, nombre):
            self._n = nombre

        def GetFullName(self):
            return self._n

    assert guion._misma_pf(_Obj('Lib\\Tipos\\AAAC 50.TypLne'), _Obj('Lib\\Tipos\\AAAC 50.TypLne'))
    assert not guion._misma_pf(_Obj('Lib\\Tipos\\AAAC 50.TypLne'), _Obj('Lib\\Tipos\\AAAC 70.TypLne'))
    assert not guion._misma_pf(None, _Obj('x'))


def test_007_rf37_los_avisos_de_la_base_dicen_lo_que_paso():
    """007:RF-37 — el aviso de la base dice el estado de cada alimentador que no cuadró: SI114 (SOLO_RED) y LL203 (cuadró
    en kW y falló su validación) se leían como «no cuadró, error en la cabecera» (11-12)."""
    from convertersmartgrid.aplicacion.cargas_pf import _avisos_de_la_base

    largo = 'LL203: 127 de 162 SED escaladas quedan por debajo de 1 kW ' + 'SE80150, ' * 80
    avisos = _avisos_de_la_base({'ajustes': [
        {'feeder': 'SI114', 'cuadrado': False, 'status': 'SOLO_RED', 'desvio': {'kw': 0.0}},
        {'feeder': 'LL203', 'cuadrado': False, 'status': 'NO_VALIDADO', 'motivo': largo, 'desvio': {'kw': 0.0005}},
        {'feeder': 'NA102', 'cuadrado': False, 'desvio': {'kw': 0.03}},
        {'feeder': 'NA101', 'cuadrado': True}]})
    assert avisos[0] == 'SI114 no tiene SED que calibrar (solo red): se usa como está.'
    assert avisos[1].startswith('El ajuste de LL203 no se validó: LL203: 127 de 162') and len(avisos[1]) < 420
    assert avisos[2] == 'El ajuste de NA102 no cuadró (error en la cabecera +3.00%): se usa igual como base.'
    assert len(avisos) == 3


def test_004_rf127_el_crecimiento_no_se_aplica_dos_veces(tmp_path, capsys):
    """004:RF-127 — si la calibración del caso ya llevó la tasa, escalar el caso la aplicaría dos veces: no se escala, y se
    dice antes de conectar con DIgSILENT."""
    herramienta = cargar_herramienta('crecimiento_caso_pf.py', 'crecimiento_caso_pf_doble', tools_en_path=True)
    plan = tmp_path / 'ajuste_cabecera_x.json'
    plan.write_text(json.dumps({'feeder': 'LL203', 'crecimiento': 0.07}), encoding='utf-8')
    rc = herramienta.main(['--proyecto', 'P', '--caso', 'Cargas nuevas', '--factor', '1.07',
                           '--output-json', str(tmp_path / 'inf.json'), '--planes-calibracion', str(plan)])
    assert rc == 2
    assert 'ya lleva un crecimiento de 7.00%' in capsys.readouterr().out
    assert not (tmp_path / 'inf.json').exists()


def test_101_rf23_sin_releer_digsilent_el_proyecto_se_trata_como_existente(capsys):
    """101:RF-23 — si la lista de DIgSILENT no se puede releer, el proyecto se trata como existente (solo demandas): la
    actualización de la red por diferencias cambiaría lo físico de una copia del operador."""
    sistema = cargar_herramienta('sistema_web.py', 'sistema_web_sin_releer', tools_en_path=True)

    class _Web:
        def get(self, ruta):
            return {'projects': []}

        def post(self, ruta, *a, **k):
            return {'id': 'x'}

        def esperar(self, trabajo):
            return {'status': 'error'}

    assert sistema.sin_conversion(_Web(), 'P(1)') is True
    assert 'se trata como existente' in capsys.readouterr().out
