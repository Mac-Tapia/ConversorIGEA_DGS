"""041:RF-11: ni las muestras del reparto probabilístico ni su P50 llevan los remedios de la escalera.

Pisco, 2026-12-07: una muestra de PA217 que no convergía activó en el ComLdf del proyecto el paso automático y la
adaptación del modelo (``iopt_lev=1``); se quedaron para las demás muestras y el flujo final, las cargas no consumieron
lo escrito y AL209 y PA217 fallaron la validación, con los ajustes guardados en «Sin» y «Con proyecto».
"""
from __future__ import annotations

import inspect


def test_041_rf11_las_muestras_y_el_p50_no_activan_remedios(monkeypatch):
    from apoyo import cargar_herramienta

    import convertersmartgrid.dominio.ajuste_cabecera as dominio

    guion = cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_rf11_041', tools_en_path=True)
    assert 'remedio' not in inspect.signature(guion._probabilistico_del_proyecto).parameters
    llamadas = []
    original = dominio.cuadrar_conjunto

    def cuadrar(*a, **k):
        llamadas.append(k.get('remedio'))
        return original(*a, **k)

    monkeypatch.setattr(dominio, 'cuadrar_conjunto', cuadrar)
    from test_oraculo_calibracion import _datos, _grafo, _id, _reparto

    from convertersmartgrid.adaptadores.oraculo_calibracion import FlujoOraculo
    from convertersmartgrid.dominio.ajuste_cabecera import Objetivo, Probabilistico

    nodos, ramas = _datos()
    flujo = FlujoOraculo(_grafo(), nodos, ramas, trafos_de={'SA': [_id('T1', 'ElmLne')], 'SB': [_id('T2', 'ElmLne')]})
    obj = {'F': Objetivo(1200.0, 200.0, 'M')}
    res = original({'F': _reparto()}, obj, flujo, tolerancia=0.01)
    assert res.cuadrado
    prob = Probabilistico(dispersion=0.2, pendiente=0.0, n=6, semilla=5, fuente='prueba')
    monkeypatch.setattr(guion, 'preparar_probabilistico', lambda _plan, _rep: (prob, None))
    monkeypatch.setattr(guion, 'lectura_probabilistica', lambda *_a: {'carga': {}, 'fuera_de_banda': False})
    preps = {'F': {'central': False, 'plan': {'banda_tension': [0.95, 1.05]}, 'cargas': {}}}
    informes = {'F': {'avisos': []}}
    # Sin oráculo: las muestras corren en el flujo «de DIgSILENT», que es donde se activaban los remedios.
    guion._probabilistico_del_proyecto(res, preps, informes, obj, flujo, None, quietas=(), tolerancia=0.01,
                                       max_flujos=10, cancelado=lambda: False, con_q=())
    assert llamadas and all(r is None for r in llamadas), llamadas
