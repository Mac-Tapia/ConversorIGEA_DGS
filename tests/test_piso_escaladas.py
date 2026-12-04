"""Spec 095 (RF-5 a RF-8): un piso de 1 kW por SED escalada con potencia instalada, dentro del reparto.

Caso real (2026-12-03): un alimentador con sus fijas en el instante coincidente en el 82 % de su cabecera, una de ellas
un cliente de 3,5 MW que se queda fija (039:RF-28), dejaba a sus escaladas con un factor de 0,0493 y 20 de 156 bajo
1 kW; la calibración quedaba FALLO_VALIDACION_NATIVA por ESCALADAS_CASI_CERO (015:RF-71). Los datos de aquí son
sintéticos, con la misma forma.
"""
from __future__ import annotations

import math
import random

import fake_pf
import pytest
from apoyo import cargar_herramienta, contexto_nativo

from convertersmartgrid.dominio import ajuste_cabecera as ac

FP = 0.95
TAN = math.tan(math.acos(FP))


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_cabecera_pf_piso', tools_en_path=True)


def _reparto(disponible_kw: float, *, pequenas: int = 20, grandes: int = 136) -> ac.Reparto:
    """156 escaladas como las del caso: unas pequeñas de 10 a 15 kVA y el resto de 75 a 250 kVA, con dos fijas."""
    kva = {f'P{i:03d}': (10.0, 15.0)[i % 2] for i in range(pequenas)}
    kva |= {f'G{i:03d}': (75.0, 100.0, 160.0, 250.0)[i % 4] for i in range(grandes)}
    base = {s: (k * FP, k * FP * TAN) for s, k in kva.items()}
    fijas = {'F1': (3500.0, 700.0), 'F2': (2490.0, 500.0)}
    a = disponible_kw / sum(p for p, _q in base.values())
    origen = {**{s: 'cliente' for s in fijas}, **{s: 'escala' for s in base}}
    return ac.Reparto(fijas=fijas, base=base, origen=origen, kva={**kva, 'F1': 4000.0, 'F2': 3000.0},
                      a=a, b=a, solo_kw=True)


def _escaladas(rep: ac.Reparto) -> dict[str, ac.DemandaSed]:
    return {s: d for s, d in rep.demandas.items() if s in rep.base}


def _piso(rep: ac.Reparto) -> dict | None:
    assert hasattr(rep, 'piso'), 'el reparto no dice su piso'
    return rep.piso()


def _casi(*args, **kw):
    import inspect
    assert 'piso' in inspect.signature(ac.escaladas_casi_cero).parameters, 'la validación no conoce el piso'
    return ac.escaladas_casi_cero(*args, **kw)


def _comprobar_piso(rep: ac.Reparto) -> None:
    esc = _escaladas(rep)
    total = rep.a * sum(p for p, _q in rep.base.values())
    assert min(d.kw for d in esc.values()) >= ac.ESCALADA_CASI_CERO_KW - 1e-9, 'una escalada sigue bajo 1 kW'
    assert sum(d.kw for d in esc.values()) == pytest.approx(total, rel=1e-12), 'el piso cambió la suma de las escaladas'
    levantadas = {s for s, d in esc.items() if rep.a * rep.base[s][0] < ac.ESCALADA_CASI_CERO_KW}
    assert levantadas, 'el caso no tiene ninguna escalada bajo el piso'
    assert all(esc[s].kw == pytest.approx(ac.ESCALADA_CASI_CERO_KW) for s in levantadas)
    # Lo que se sube a las levantadas sale de las demás en proporción a su potencia: todas con la misma utilización.
    util = {round(d.kw / rep.base[s][0], 12) for s, d in esc.items() if s not in levantadas}
    assert len(util) == 1 and next(iter(util)) < rep.a, util
    # La Q de cada escalada sigue a su P con el FP de su base.
    assert all(d.kvar == pytest.approx(d.kw * TAN) for d in esc.values())


def test_095_rf5_el_piso_levanta_las_escaladas_bajo_1_kw_sin_cambiar_su_suma():
    """095:RF-5 — 885 kW para 156 escaladas con un factor de 0,046: las de 10 y 15 kVA quedaban entre 0,44 y 0,66 kW.
    Con el piso quedan en 1 kW, lo subido se descuenta de las demás en proporción a su potencia y la suma de las
    escaladas, la del reparto, no cambia: el cuadre con la cabecera es el mismo."""
    rep = _reparto(885.0)
    assert 0.045 < rep.a < ac.FACTOR_ESCALADAS_ANORMAL
    _comprobar_piso(rep)
    piso = _piso(rep)
    assert piso['aplicado'] and piso['alcanza'] and len(piso['levantadas']) == 20, piso
    # Con otro factor (el cuadre en DIgSILENT lo mueve), el piso se recalcula con él.
    _comprobar_piso(rep.con_factores(rep.a * 0.9))


def test_095_rf5_el_piso_vale_tambien_en_el_reparto_probabilistico():
    """095:RF-5, 041:RF-1, 041:RF-5 — cada muestra del reparto probabilístico y su P50 también llevan el piso."""
    rep = _reparto(885.0)
    prob = ac.Probabilistico(dispersion=0.4, pendiente=0.0, n=30, semilla=3)
    azar = random.Random(prob.semilla)
    muestras = [ac.muestra_de_reparto(rep, prob, azar) for _ in range(prob.n)]
    for m in muestras:
        esc = _escaladas(m)
        assert min(d.kw for d in esc.values()) >= ac.ESCALADA_CASI_CERO_KW - 1e-9
        assert sum(d.kw for d in esc.values()) == pytest.approx(rep.a * sum(p for p, _ in rep.base.values()))
    kw = {s: [_escaladas(m)[s].kw for m in muestras] for s in rep.base}
    p50 = ac.reparto_p50(rep, kw)
    assert min(d.kw for d in _escaladas(p50).values()) >= ac.ESCALADA_CASI_CERO_KW - 1e-9


def test_095_rf6_si_ni_con_el_piso_alcanza_no_se_aplica_y_sigue_el_fallo():
    """095:RF-6 — con 120 kW para 156 escaladas (156 kW de pisos) el piso no se aplica: el reparto sigue proporcional y
    la validación dice que ni con el piso de 1 kW por SED alcanza."""
    rep = _reparto(120.0)
    esc = _escaladas(rep)
    assert all(d.kw == pytest.approx(rep.a * rep.base[s][0]) for s, d in esc.items())
    piso = _piso(rep)
    assert piso and not piso['aplicado'] and not piso['alcanza'], piso
    casi = _casi('A1', {s: d.kw for s, d in esc.items()}, rep.a, 5990.0, 6800.0,
                                  fijas_coincidentes=True, piso=piso)
    assert casi['invalida'] and casi['cantidad'] > 0, casi
    assert 'ni con un piso de 1 kW' in casi['aviso'] and '156' in casi['aviso'], casi['aviso']


def test_095_rf7_la_validacion_no_cuenta_las_levantadas_por_el_piso():
    """095:RF-7 — con las fijas coincidentes, las SED que el piso levantó no cuentan como casi en cero aunque el flujo
    las lea en 0,9999 kW, y el factor bajo no invalida: se avisa con el piso. Con las fijas del máximo de cada mes
    (015:RF-71, AL299) el factor bajo sigue invalidando."""
    rep = _reparto(885.0)
    piso = _piso(rep)
    kw = {s: (d.kw - 1e-4 if s in piso['levantadas'] else d.kw) for s, d in _escaladas(rep).items()}
    casi = _casi('A1', kw, rep.a, 5990.0, 7282.0, fijas_coincidentes=True, piso=piso)
    assert casi is not None and not casi['invalida'] and casi['cantidad'] == 0, casi
    assert sorted(casi['levantadas']) == sorted(piso['levantadas'])
    assert 'piso de 1 kW' in casi['aviso'] and '20' in casi['aviso'], casi['aviso']
    mes = _casi('A1', kw, rep.a, 5990.0, 7282.0, fijas_coincidentes=False, piso=piso)
    assert mes['invalida'], mes


# ---------------------------------------------------------------- en DIgSILENT simulado

def _app():
    # 40 SED en F1: la 1 es del cliente; de la 2 a la 9, 10 kVA; el resto, 400 kVA.
    return fake_pf.proyecto(alimentadores=('F1', 'F2'), cargas_por_alim=40, bt=True, flujo=True,
                            kva=lambda f, i: 10.0 if 2 <= i <= 9 else 400.0)


def _plan(kw, clientes):
    return {'project': 'P', 'feeder': 'F1', 'stamp': '20261203_120000',
            'variacion': 'Ajuste_F1_20261203_120000',
            'objetivo': {'kw': kw, 'kvar': kw * 0.25, 'medidor': 'M1', 'alimentador': 'F1',
                         'fecha': '2026-07-03 10:00:00'},
            'clientes': list(clientes), 'kva_entrada': {}, 'tolerancia': 0.01, 'max_flujos': None,
            'criterio_fijas': 'coincidente',
            'project_binding': {'native_reread': {
                'status': 'VERIFICADO_PERSISTENCIA',
                'capacitor_reread': {'status': 'VERIFICADO_PERSISTENCIA', 'expected': 3},
            }},
            'native_action_context': contexto_nativo('P', ['F1'], 'ajuste'),
            'caso_base_sin_verificar': {}}


def _carga(app, nombre):
    return next(o for o in app.proyecto.GetContents('*.ElmLod', 1) if o.loc_name == nombre)


def test_095_rf8_el_guion_escribe_el_piso_y_la_calibracion_vale(guion):
    """095:RF-8, 095:RF-7 — la calibración entera en un DIgSILENT simulado: un cliente de 2 450 kW en una cabecera de
    3 000 kW deja a las escaladas con un factor bajo 0,05 y a las de 10 kVA bajo 1 kW. El guion escribe a cada escalada
    su factor de escala con el piso, cada una consume al menos 1 kW y la validación nativa no falla por
    ESCALADAS_CASI_CERO ni por un reparto no proporcional."""
    app = _app()
    clientes = [{'codigo': '700000001', 'sed': 'F1_S1', 'pot': 2450.0, 'ea': 1.0, 'eri': 0.25}]
    informe, rc = guion.ejecutar(app, _plan(3000.0, clientes))
    validacion = informe.get('validacion_posterior_nativa') or {}
    tipos = [f['tipo'] for f in validacion.get('fallos') or []]
    assert 'ESCALADAS_CASI_CERO' not in tipos and 'REPARTO_P_NO_PROPORCIONAL' not in tipos, (tipos, informe.get('motivo'))
    assert validacion.get('status') == 'VALIDO', (tipos, informe.get('motivo'))
    assert informe['factor_escala'] < ac.FACTOR_ESCALADAS_ANORMAL, informe['factor_escala']
    pequenas = [_carga(app, f'F1_S{i}') for i in range(2, 10)]
    grandes = [_carga(app, f'F1_S{i}') for i in range(10, 41)]
    assert all(c.plini * c.scale0 * 1000.0 >= ac.ESCALADA_CASI_CERO_KW - 1e-6 for c in pequenas), \
        [c.plini * c.scale0 * 1000.0 for c in pequenas]
    assert len({round(c.scale0, 9) for c in grandes}) == 1
    assert all(c.scale0 > grandes[0].scale0 for c in pequenas)
    casi = informe.get('escaladas_casi_cero') or {}
    assert sorted(casi.get('levantadas') or []) == sorted(c.loc_name for c in pequenas), casi


def test_095_rf7_sin_ninguna_escalada_casi_en_cero_el_factor_bajo_solo_avisa_aunque_el_piso_no_levante():
    """095:RF-7 — PA217, 2026-12-03 (segunda corrida): con el reparto probabilístico (041) ninguna escalada quedaba bajo
    1 kW sin el piso, que no levantaba ninguna, y el factor de 0,0484 seguía invalidando con fijas coincidentes. Lo que
    pide la regla es que ninguna quede casi en cero; con las fijas del máximo de cada mes el factor bajo sigue
    invalidando (015:RF-71)."""
    from convertersmartgrid.dominio.ajuste_cabecera import escaladas_casi_cero

    escaladas = {f'S{i}': 1.5 + i for i in range(10)}
    coincidente = escaladas_casi_cero('F1', escaladas, 0.048, 820.0, 1000.0, fijas_coincidentes=True, piso=None)
    assert coincidente['invalida'] is False and 'la calibración vale' in coincidente['aviso']
    del_mes = escaladas_casi_cero('F1', escaladas, 0.048, 820.0, 1000.0, fijas_coincidentes=False, piso=None)
    assert del_mes['invalida'] is True


def test_022_rf112_el_plan_sin_ajustes_responde_sin_reventar():
    """022:RF-112 — Nasca, 2026-12-03: PU202 y PU203, los únicos elegidos, sin medida válida; el plan solo tenía
    cabeceras que abrir y reventaba al responder tomando el primer ajuste (IndexError)."""
    import inspect

    from convertersmartgrid.presentacion.web import services

    fuente = inspect.getsource(services.ajuste_plan)
    assert fuente.index('if not ajustes:\n') < fuente.index('primero = ajustes[0]')
