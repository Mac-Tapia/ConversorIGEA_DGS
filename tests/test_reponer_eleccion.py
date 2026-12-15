"""042:RF-163 — nada empieza de cero si ya hubo una obra elegida: antes de la escalera se reponen las obras de la última
elección del alimentador que no tiene ninguna, y la escalera sigue desde ellas."""
from __future__ import annotations

import json
import os
import threading
import time

from convertersmartgrid.presentacion.web import services

PROYECTO = 'PRJ_SISTEMA'


class _Ws:
    def __init__(self, root):
        self.root = root
        self.obras: list[dict] = []
        self.obras_aplicadas: list[dict] = []
        self.lock = threading.RLock()

    def save(self):
        pass


def _corrida(root, nombre, alternativas, momento):
    ruta = root / 'runs' / nombre / 'salida' / 'alternativas_escalera.json'
    ruta.parent.mkdir(parents=True)
    ruta.write_text(json.dumps({PROYECTO: alternativas}), encoding='utf-8')
    os.utime(ruta, (momento, momento))


def _banco(f, q):
    return {'clase': 'condensador', 'alimentador': f, 'casos': ['Con proyecto'], 'barra': 'B1', 'q_kvar': q,
            'escalones': 1}


def test_042_rf163_la_ultima_eleccion_con_obras_de_cualquier_corrida(tmp_path):
    ahora = time.time()
    _corrida(tmp_path, 'a', {'F1': [{'nombre': 'vieja', 'elegida': True, 'obras': [_banco('F1', 450)]}]}, ahora - 100)
    _corrida(tmp_path, 'b', {'F1 · sin cargas nuevas, fuera de límites': [
        {'nombre': 'nueva', 'elegida': True, 'obras': [_banco('F1', 900)]},
        {'nombre': 'otra', 'elegida': False, 'obras': [_banco('F1', 1350)]}],
        'F2': [{'nombre': 'sin obras', 'elegida': True, 'obras': []}]}, ahora)
    ws = _Ws(tmp_path)
    assert services._ultima_eleccion_con_obras(ws, PROYECTO, 'F1')['nombre'] == 'nueva'
    assert services._ultima_eleccion_con_obras(ws, PROYECTO, 'F2') is None        # elegida sin obras: nada que reponer
    assert services._ultima_eleccion_con_obras(ws, PROYECTO, 'F3') is None


def test_042_rf163_se_reponen_y_la_escalera_parte_de_ellas(tmp_path, monkeypatch):
    _corrida(tmp_path, 'a', {f: [{'nombre': f'bancos {f}', 'elegida': True, 'obras': [_banco(f, 450)]}]
                             for f in ('F1', 'F2', 'F3')}, time.time())
    ws = _Ws(tmp_path)
    ws.obras_aplicadas = [{'project': PROYECTO, 'variacion': 'Obra_condensador_F3', 'obra': _banco('F3', 450)}]
    llamadas = []

    def ejecutar(ws_, ctx, project, feeders, ids, otro, **kw):
        llamadas.append((feeders, kw['origen'], kw['eleccion']['repuesta']))
        if feeders == ['F2']:                     # la red de hoy ya no tiene su barra: no se crea
            return {'aplicadas': [], 'informe': {'error': 'no existe la barra B1'}}
        ws_.obras = [o for o in ws_.obras if o['id'] not in ids]
        return {'aplicadas': list(ids)}

    monkeypatch.setattr(services, 'obras_ejecutar', ejecutar)
    avisos = []
    ctx = type('Ctx', (), {'log': lambda self, m: avisos.append(m)})()
    repuestos = services._reponer_ultima_eleccion(ws, ctx, PROYECTO, ['F1', 'F2', 'F3'], None)
    assert repuestos == ['F1']
    assert [c[0] for c in llamadas] == [['F1'], ['F2']]                      # F3 ya tiene sus obras: no se toca
    assert all(c[1] == services.ORIGEN_ESCALERA and c[2] for c in llamadas)
    assert ws.obras == []                                                    # lo que no se creó no queda pendiente
    assert any('F1: se reponen' in a for a in avisos)
    assert any('F2' in a and 'empieza sin ellas' in a and 'no existe la barra' in a for a in avisos)


def test_042_rf164_el_banco_en_modulos_normalizados():
    """042:RF-164 — 300 kvar pasa a 450 con el módulo de 450 en todas las tensiones; sin un módulo único no se adivina."""
    assert services.banco_normalizado(300, {10.0: 450, 22.9: 450}) == 450
    assert services.banco_normalizado(900, {10.0: 450, 22.9: 450}) is None
    assert services.banco_normalizado(1100, {10.0: 450}) == 900
    assert services.banco_normalizado(300, {10.0: 300, 22.9: 450}) is None
    assert services.banco_normalizado(300, None) is None


def test_042_rf164_el_banco_de_la_escalera_se_cambia_por_el_normalizado(tmp_path, monkeypatch):
    ws = _Ws(tmp_path)
    ws.obras_aplicadas = [
        {'project': PROYECTO, 'variacion': 'Obra_condensador_F1', 'obra': _banco('F1', 300),
         'origen': services.ORIGEN_ESCALERA, 'eleccion': {'nombre': 'bancos 1×300 kvar'}},
        {'project': PROYECTO, 'variacion': 'Obra_condensador_F2', 'obra': _banco('F2', 300),
         'origen': services.ORIGEN_OPERADOR},                              # del operador: nunca se toca
        {'project': PROYECTO, 'variacion': 'Obra_condensador_F3', 'obra': _banco('F3', 900),
         'origen': services.ORIGEN_ESCALERA}]
    retiradas, aplicadas = [], []
    monkeypatch.setattr(services, '_retirar_obras', lambda ws_, ctx, p, f, a, variaciones=None, **k:
                        retiradas.extend(variaciones))

    def ejecutar(ws_, ctx, project, feeders, ids, otro, **kw):
        aplicadas.extend(o['q_kvar'] for o in ws_.obras if o['id'] in ids)
        ws_.obras = [o for o in ws_.obras if o['id'] not in ids]
        return {'aplicadas': list(ids)}

    monkeypatch.setattr(services, 'obras_ejecutar', ejecutar)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.bancos_del_perfil_activo',
                        lambda: {10.0: 450.0, 22.9: 450.0})
    ctx = type('Ctx', (), {'log': lambda self, m: None})()
    assert services._normalizar_bancos(ws, ctx, PROYECTO, None) == ['F1']
    assert retiradas == ['Obra_condensador_F1'] and aplicadas == [450.0]


def test_042_rf165_el_costo_anual_dice_su_moneda_que_es_y_su_inversion():
    """042:RF-165 — Pisco (2026-12-12): «284,550 al año» no decía la moneda ni qué cifra era."""
    from convertersmartgrid.presentacion.web.services import texto_costo_anual

    texto = texto_costo_anual(284550.07, 2292103.2, 'USD')
    assert texto == ('costo anual equivalente 284,550 USD al año (anualidad de la inversión, COyM y pérdidas; '
                     'inversión 2,292,103 USD)')
    sin = texto_costo_anual(1000.0, None, None)
    assert '(en la moneda del perfil)' in sin and 'inversión' not in sin.split(';')[-1].replace('anualidad de la inversión', '')


def test_042_rf171_la_elegida_sin_aplicar_se_repone_con_las_obras_que_guardo_al_elegirse(tmp_path):
    # Pisco (2026-12-12): PA217 eligió una terna y la corrida se canceló antes de aplicarla.
    _corrida(tmp_path, 'a', {'F1': [{'nombre': 'terna', 'elegida': True, 'obras_propuestas': [_banco('F1', 450)]}],
                             'F2': [{'nombre': 'otra', 'elegida': False, 'obras_propuestas': [_banco('F2', 450)]}]},
             time.time())
    ws = _Ws(tmp_path)
    repuesta = services._ultima_eleccion_con_obras(ws, PROYECTO, 'F1')
    assert repuesta['nombre'] == 'terna' and repuesta['obras'] == [_banco('F1', 450)]
    assert services._ultima_eleccion_con_obras(ws, PROYECTO, 'F2') is None        # solo la elegida se repone
    fuente = __import__("pathlib").Path(services.__file__).read_text(encoding='utf-8')
    assert "alternativa['obras_propuestas'] = [dict(o) for o in obras_de[alternativa['nombre']]]" in fuente


def test_042_rf195_el_cumple_guardado_vale_con_las_mismas_cargas_propias(tmp_path):
    """042:RF-195 — Chincha (2026-12-13), usuario: «elige obras para los alimentadores que faltan, sin repetir ni
    rehacer». Al recrear una carga de PE104 cambió la huella de todos y CA101, CA105, CA206, PE102 y PE103,
    ya resueltos, volvían al oráculo y a DIgSILENT. Vale el «cumple» guardado con las mismas cargas propias (cuántas y
    sus kW); con una carga más, otros kW u otro alimentador, no."""
    from types import SimpleNamespace

    ws = SimpleNamespace(root=tmp_path)
    ruta = services._ruta_resultados_escalera(ws)
    ruta.parent.mkdir(parents=True)
    ruta.write_text(json.dumps({'P': {'CA101': {'resultado': 'cumple', 'cuando': '2026-12-13T10:00:00',
                                                'por_feeder': {'cargas': 2, 'kw': 1500.0}},
                                      'CA105': {'resultado': 'a_set_nueva', 'por_feeder': {'cargas': 2, 'kw': 1500.0}}}}),
                    encoding='utf-8')
    cargas = [{'kw': 1000.0}, {'kw': 500.0}]
    assert services._resultado_por_sus_cargas(ws, 'P', 'CA101', cargas)['resultado'] == 'cumple'
    assert services._resultado_por_sus_cargas(ws, 'P', 'CA101', cargas + [{'kw': 1.0}]) is None
    assert services._resultado_por_sus_cargas(ws, 'P', 'CA101', [{'kw': 1000.0}, {'kw': 600.0}]) is None
    assert services._resultado_por_sus_cargas(ws, 'P', 'CA105', cargas) is None, 'solo un «cumple» se reutiliza'
    assert services._resultado_por_sus_cargas(ws, 'Q', 'CA101', cargas) is None
