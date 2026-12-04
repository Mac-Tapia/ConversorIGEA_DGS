"""022:RF-116: la máxima propia de la red de hoy, tras el último registro que esa red no puede dar.

Chincha, 2026-12-04: PE104 medía 5 912 kW en febrero y su red de la fuente vigente solo puede dar 5 055 kW; la SET CHN
Chincha Nueva empezó a medir el 27 de julio con parte de su red y desde agosto PE104 lleva unos 2 400 kW. Series
sintéticas; ningún dato de una empresa.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest
from apoyo import cargar_herramienta

from convertersmartgrid.aplicacion.demanda_medida import (MaximaCabecera, Registro, maxima_de_registros,
                                                          serie_tras_el_tope)


def _serie(hasta_cambio: float, despues: float, cambio: datetime, fin: datetime) -> list[Registro]:
    """Registros de 15 minutos del año: ``hasta_cambio`` kW antes de ``cambio`` y ``despues`` desde entonces."""
    out, f = [], datetime(2026, 1, 1)
    while f <= fin:
        kw = hasta_cambio if f < cambio else despues
        # Una punta diaria a las 19:00 para que la máxima sostenida tenga fecha.
        if f.hour == 19:
            kw *= 1.05
        out.append(Registro(fecha=f, valores={'kw': kw, 'kvar': kw * 0.3}))
        f += timedelta(minutes=15)
    return out


def test_022_rf116_la_maxima_se_busca_tras_el_ultimo_registro_por_encima_del_tope():
    """022:RF-116 — con un tope de 5 055 kW, la máxima de 2026 es la de después del cambio de red, y se dice."""
    regs = _serie(5600.0, 2300.0, datetime(2026, 7, 27), datetime(2026, 10, 31, 23, 45))
    sin = maxima_de_registros(regs, MaximaCabecera(medidor='L-X', alimentador='X'), '2026')
    assert sin.kw == pytest.approx(5600.0 * 1.05) and sin.desde_tope is None
    con = maxima_de_registros(regs, MaximaCabecera(medidor='L-X', alimentador='X'), '2026', tope_kw=5055.0)
    assert con.kw == pytest.approx(2300.0 * 1.05)
    assert datetime.fromisoformat(str(con.fecha)) >= datetime(2026, 7, 27) and con.desde_tope.startswith('2026-07-26')
    assert any('red de hoy' in a for a in con.avisos)


def test_022_rf116_sin_un_mes_tras_el_tope_no_cambia():
    """022:RF-116 — si tras el último registro por encima no queda un mes medido, la máxima es la de siempre."""
    regs = _serie(5600.0, 2300.0, datetime(2026, 10, 20), datetime(2026, 10, 31, 23, 45))
    con = maxima_de_registros(regs, MaximaCabecera(medidor='L-X', alimentador='X'), '2026', tope_kw=5055.0)
    assert con.kw == pytest.approx(5600.0 * 1.05) and con.desde_tope is None
    assert any('no hay una ventana de 30 días' in a for a in con.avisos)
    # Nada por encima del tope: la serie entera.
    serie = {r.fecha: r.valores['kw'] for r in regs}
    assert serie_tras_el_tope(serie, '2026', 9000.0) == (None, None, None)


def test_022_rf118_la_ventana_mas_reciente_en_que_su_red_le_basta():
    """022:RF-118 — TM103 (Chincha, 2026-12-04): 100 kW hasta el 16 de agosto, una transferencia que su red de la fuente no
    tiene desde entonces (1 200 kW) y menos de un mes al final: su máxima es la de la ventana más reciente de un mes en
    que su red le basta, con las dos fechas en el aviso."""
    out, f = [], datetime(2026, 1, 1)
    while f <= datetime(2026, 10, 31, 23, 45):
        kw = 1200.0 if f >= datetime(2026, 8, 16) else (600.0 if datetime(2026, 6, 1) <= f < datetime(2026, 6, 18) else 100.0)
        if f.hour == 19:
            kw *= 1.05
        out.append(Registro(fecha=f, valores={'kw': kw, 'kvar': kw * 0.3}))
        f += timedelta(minutes=15)
    con = maxima_de_registros(out, MaximaCabecera(medidor='L-X', alimentador='X'), '2026', tope_kw=256.0)
    assert con.kw == pytest.approx(105.0)
    assert con.desde_tope.startswith('2026-06-17') and con.hasta_tope.startswith('2026-08-16')
    assert any('ventana más reciente' in a for a in con.avisos)
    tras, desde, hasta = serie_tras_el_tope({r.fecha: r.valores['kw'] for r in out}, '2026', 256.0)
    assert min(tras) > desde and max(tras) < hasta


@pytest.fixture(scope='module')
def herramienta():
    return cargar_herramienta('sistema_web.py', 'sistema_web_tope')


def test_022_rf116_sistema_web_repite_la_busqueda_con_el_tope(herramienta):
    """022:RF-116 — el que no cabe en su red y no tiene vecino donante vuelve a buscar su máxima con lo que su red da a
    su placa como tope, una vez; con donante va a la reconstrucción (022:RF-96)."""
    from test_sistema_web import LIBROS, VALIDO, WebFalsa

    class Web(WebFalsa):
        def __init__(self):
            super().__init__(proyecto='P_PISCO', informes=[VALIDO])
            self.busquedas, self.planes = [], 0

        def post(self, ruta, **kw):
            if ruta == '/demanda/cabecera/buscar':
                self.busquedas.append(kw['json'])
            if ruta == '/demanda/ajuste/plan':
                self.llamadas.append(('POST', ruta))
                self.planes += 1
                if self.planes == 1:
                    return {'token': 't', 'avisos': [], 'red_insuficiente': [
                        {'alimentador': 'PI192', 'medidor': 'L-PI192', 'medido_kw': 5912.0, 'capacidad_kw': 3561.0,
                         'donantes': []}]}
                return {'token': 't', 'avisos': []}
            if ruta == '/powerfactory/caso-base':
                self.llamadas.append(('POST', ruta))
                return {'id': ruta, 'title': ruta}
            return super().post(ruta, **kw)

    web = Web()
    web.actualizar = lambda *a, **k: {'tocados': []}
    original = herramienta.actualizar_red_del_proyecto
    herramienta.actualizar_red_del_proyecto = lambda *_a, **_k: {'tocados': []}
    try:
        herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026', reconvertir=False,
                           transformadores=False, tension_pu=None, bancos=True, libros=LIBROS, maxima='propia')
    finally:
        herramienta.actualizar_red_del_proyecto = original
    assert len(web.busquedas) == 2, 'una búsqueda más, con el tope'
    assert web.busquedas[0]['topes'] == {} and web.busquedas[1]['topes'] == {'L-PI192': 3561.0}
    assert web.planes == 2


def test_022_rf118_el_reconstruido_que_sigue_sin_caber_busca_con_el_tope(herramienta):
    """022:RF-118 — TM103 ya reconstruido con la red de TM104 seguía sin caber y, como «tenía donante», ni se reconstruía
    otra vez ni buscaba su máxima con el tope: ahora la busca, una vez."""
    from test_sistema_web import LIBROS, VALIDO, WebFalsa

    class Web(WebFalsa):
        def __init__(self):
            super().__init__(proyecto='P_PISCO', informes=[VALIDO])
            self.busquedas, self.planes = [], 0

        def post(self, ruta, **kw):
            if ruta == '/demanda/cabecera/buscar':
                self.busquedas.append(kw['json'])
            if ruta == '/demanda/ajuste/plan':
                self.llamadas.append(('POST', ruta))
                self.planes += 1
                if self.planes == 1:
                    return {'token': 't', 'avisos': [], 'red_insuficiente': [
                        {'alimentador': 'PI192', 'medidor': 'L-PI192', 'medido_kw': 1601.0, 'capacidad_kw': 256.0,
                         'donantes': ['PI191']}]}
                return {'token': 't', 'avisos': []}
            if ruta == '/powerfactory/caso-base':
                self.llamadas.append(('POST', ruta))
                return {'id': ruta, 'title': ruta}
            return super().post(ruta, **kw)

    web = Web()
    original = herramienta.actualizar_red_del_proyecto
    herramienta.actualizar_red_del_proyecto = lambda *_a, **_k: {'tocados': []}
    try:
        herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026', reconvertir=False,
                           transformadores=False, tension_pu=None, bancos=True, libros=LIBROS, maxima='propia',
                           reconstruidos=frozenset({'PI192'}))
    finally:
        herramienta.actualizar_red_del_proyecto = original
    assert [b['topes'] for b in web.busquedas] == [{}, {'L-PI192': 256.0}]


def test_022_rf117_el_plan_sin_ajustes_dice_los_que_no_caben():
    """022:RF-117 — sin ningún alimentador que calibrar, el plan devuelve los que no caben en su red, sin token; sin
    ninguno, el error de siempre."""
    from convertersmartgrid.presentacion.web import services

    fila = {'alimentador': 'PI192', 'medidor': 'L-PI192', 'medido_kw': 5912.0, 'capacidad_kw': 3561.0, 'donantes': []}
    plan = services.plan_sin_ajustes([fila], ['aviso'])
    assert plan['token'] is None and plan['red_insuficiente'] == [fila] and plan['avisos'] == ['aviso']
    with pytest.raises(services.UserError, match='Ningún alimentador se puede calibrar'):
        services.plan_sin_ajustes([], ['aviso'])


def test_022_rf117_sistema_web_repite_con_el_tope_cuando_no_queda_ninguno(herramienta):
    """022:RF-117 — Chincha, 2026-12-04: al recalibrar solo PE104 y PN106 ninguno cabía y el plan no traía token; la
    búsqueda se repite con el tope igual, y si el segundo plan tampoco trae ninguno, se para con su causa."""
    from test_sistema_web import LIBROS, VALIDO, WebFalsa

    class Web(WebFalsa):
        def __init__(self):
            super().__init__(proyecto='P_PISCO', informes=[VALIDO])
            self.busquedas, self.planes = [], 0

        def post(self, ruta, **kw):
            if ruta == '/demanda/cabecera/buscar':
                self.busquedas.append(kw['json'])
            if ruta == '/demanda/ajuste/plan':
                self.llamadas.append(('POST', ruta))
                self.planes += 1
                return {'token': None, 'avisos': [], 'feeders': [], 'ajustes': [], 'red_insuficiente': [
                    {'alimentador': 'PI192', 'medidor': 'L-PI192', 'medido_kw': 5912.0, 'capacidad_kw': 3561.0,
                     'donantes': []}]}
            return super().post(ruta, **kw)

    web = Web()
    original = herramienta.actualizar_red_del_proyecto
    herramienta.actualizar_red_del_proyecto = lambda *_a, **_k: {'tocados': []}
    try:
        rc = herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026', reconvertir=False,
                                transformadores=False, tension_pu=None, bancos=True, libros=LIBROS, maxima='propia')
    finally:
        herramienta.actualizar_red_del_proyecto = original
    assert [b['topes'] for b in web.busquedas] == [{}, {'L-PI192': 3561.0}]
    assert web.planes == 2 and rc == 2
