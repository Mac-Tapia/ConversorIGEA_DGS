"""Spec 022, RF-98 a RF-101: la red de un proyecto se actualiza por diferencias con un archivo más nuevo, sin reconvertir.

Pisco (2026-12-03): el archivo del 23-10 traía PO101 y 7 SED, 18 tramos y 5 seccionadores más; las barras que numera el
conversor cambiaban de número aunque fueran las mismas (1 195 de 1 301 en el mismo sitio)."""
from __future__ import annotations

import random
import time

from convertersmartgrid.aplicacion import actualizacion_red as ar


def _dgs(barras, tramos=(), sed=(), alimentadores=(), tipos=()):
    """Un DGS leído mínimo: barras (nombre, lat, lon, kV), tramos (nombre, largo, ternas, FID del tipo)…"""
    return {
        'ElmTerm': {'rows_dict': [{'loc_name': n, 'GPSlat': str(la), 'GPSlon': str(lo), 'uknom': str(kv)}
                                  for n, la, lo, kv in barras]},
        'ElmLne': {'rows_dict': [{'loc_name': n, 'dline': str(km), 'nlnum': str(t), 'typ_id': ti}
                                 for n, km, t, ti in tramos]},
        'TypLne': {'rows_dict': [{'FID': fid, 'loc_name': nombre} for fid, nombre in tipos]},
        'ElmTr2': {'rows_dict': [{'loc_name': f'TR_{s}', 'ntnum': '1'} for s in sed]},
        'ElmLod': {'rows_dict': [{'loc_name': s, 'plini': '0.1', 'qlini': '0.02'} for s in sed]},
        'ElmFeeder': {'rows_dict': [{'loc_name': a} for a in alimentadores]},
    }


def test_022_rf98_las_barras_renumeradas_son_las_mismas_por_su_gps():
    """022:RF-98 — una barra que el conversor numeró de otra manera es la misma si está en el mismo sitio y a la misma
    tensión; otra tensión o a más de 5 m es otra barra."""
    assert hasattr(ar, 'emparejar_barras'), 'falta 022:RF-98'
    rng = random.Random(9801)
    viejas = [(str(1000 + i), -13.7 + rng.uniform(-0.05, 0.05), -76.2 + rng.uniform(-0.05, 0.05), 10.0)
              for i in range(rng.randint(30, 60))]
    desplazadas = [(str(5000 + i), la + 1e-6, lo, kv) for i, (_n, la, lo, kv) in enumerate(viejas)]
    otra_tension = ('9999', viejas[0][1], viejas[0][2], 22.9)
    lejos = ('9998', viejas[1][1] + 0.01, viejas[1][2], 10.0)
    d = ar.diferencias(_dgs(viejas), _dgs(desplazadas + [otra_tension, lejos]))
    assert d.barras_por_gps == len(viejas)
    assert all(d.barras[str(5000 + i)] == viejas[i][0] for i in range(len(viejas)))
    assert d.nuevos['ElmTerm'] == ['9998', '9999'] and d.quitados['ElmTerm'] == []
    # Pisco, 2026-12-03: el TXT del 23-10 reusó números para otros nodos (el 19952 nuevo es el 20592 viejo, y el 19952
    # viejo es otro) y dos nodos a 1,5 m se cruzaban: el mismo nombre en otro sitio no es la misma barra, y a 0 m gana.
    viejo = _dgs([('19952', -13.7174268, -76.2025329, 10.0), ('20002', -13.7173944, -76.2032191, 10.0),
                  ('19927', -13.7173811, -76.2032177, 10.0)])
    nuevo = _dgs([('20592', -13.7174268, -76.2025329, 10.0), ('19952', -13.7180000, -76.2040000, 10.0),
                  ('20564', -13.7173811, -76.2032177, 10.0), ('20642', -13.7173944, -76.2032191, 10.0)])
    d = ar.diferencias(viejo, nuevo)
    assert d.barras == {'20592': '19952', '20564': '19927', '20642': '20002'}
    assert d.nuevos['ElmTerm'] == ['19952']


def test_022_rf99_lo_nuevo_lo_cambiado_y_lo_quitado_por_su_nombre():
    """022:RF-99 — alimentadores, SED y tramos nuevos; tramos con otro largo, otros cables en paralelo u otro tipo; lo
    quitado solo se dice."""
    assert hasattr(ar, 'diferencias'), 'falta 022:RF-99'
    barras = [('A', -13.7, -76.2, 10.0), ('B', -13.71, -76.2, 10.0)]
    viejo = _dgs(barras, tramos=[('SEC_1', 1.0, 1, 't1'), ('SEC_2', 0.5, 1, 't1'), ('SEC_3', 0.2, 1, 't1')],
                 sed=['SE1'], alimentadores=['PA217', 'SC215'], tipos=[('t1', 'AA050')])
    nuevo = _dgs(barras, tramos=[('SEC_1', 1.0, 1, 'x'), ('SEC_2', 0.4, 1, 'x'), ('SEC_9', 0.3, 1, 'y')],
                 sed=['SE1', 'SE9'], alimentadores=['PA217', 'PO101'], tipos=[('x', 'AA050'), ('y', 'AA120')])
    d = ar.diferencias(viejo, nuevo)
    assert d.nuevos['ElmFeeder'] == ['PO101'] and d.quitados['ElmFeeder'] == ['SC215']
    assert d.nuevos['ElmTr2'] == ['TR_SE9'] and d.nuevos['ElmLod'] == ['SE9']
    assert d.nuevos['ElmLne'] == ['SEC_9'] and d.quitados['ElmLne'] == ['SEC_3']
    assert d.cambiados['ElmLne'] == {'SEC_2': {'dline': ('0.5', '0.4')}}, 'el mismo tipo con otro FID no es cambio'
    assert not d.vacio() and 'alimentadores: 1 nuevos' in d.resumen()
    assert ar.diferencias(viejo, viejo).vacio()


def test_022_rf102_fases_y_extremos_de_lo_que_ya_existe():
    """022:RF-102 — Pisco, 2026-12-03: en el archivo del 23-10 la SED SE30302 pasó de monofásica a trifásica (su barra y
    sus cubículos con otras fases) y el tramo SEC_1091_1062826 acaba en un nodo nuevo (se partió para la red nueva); el
    parche solo cambiaba el tipo y DIgSILENT rechazaba el flujo («the no. of phases (3)… must be less than or equal to
    the no. of phases (1) of the terminal»). Lo que existe toma del archivo nuevo las fases de sus barras y de sus
    cubículos y el nodo de cada extremo; una barra renumerada en el mismo sitio no es un cambio de extremo."""
    def red(barras, tramo_hasta, fases_b, fases_cub):
        return {
            'ElmTerm': {'rows_dict': [{'FID': f, 'loc_name': n, 'GPSlat': str(la), 'GPSlon': '-76.2', 'uknom': '10',
                                       'phtech': fases_b.get(n, '0')} for f, n, la in barras]},
            'ElmLne': {'rows_dict': [{'FID': 'L1', 'loc_name': 'SEC_1', 'dline': '1', 'nlnum': '1'}]},
            'StaCubic': {'rows_dict': [
                {'FID': 'C1', 'fold_id': barras[0][0], 'obj_id': 'L1', 'obj_bus': '0', 'it2p1': '0', 'it2p2': '1',
                 'it2p3': '2'},
                {'FID': 'C2', 'fold_id': tramo_hasta, 'obj_id': 'L1', 'obj_bus': '1', 'it2p1': fases_cub[0],
                 'it2p2': fases_cub[1], 'it2p3': fases_cub[2]}]},
        }
    viejo = red([('t1', 'A', -13.70), ('t2', 'B', -13.71)], 't2', {'B': '6'}, ('0', '0', '0'))
    # El archivo nuevo renumera A (A2, mismo sitio) y lleva el tramo a un nodo nuevo N trifásico.
    nuevo = red([('u1', 'A2', -13.70), ('u2', 'B', -13.71), ('u3', 'N', -13.705)], 'u3', {}, ('0', '1', '2'))
    d = ar.diferencias(viejo, nuevo)
    assert d.cambiados['ElmTerm'] == {'B': {'phtech': ('6', '0')}}
    cambio = d.cambiados['ElmLne']['SEC_1']
    assert cambio['barra1'] == ('B', 'N') and 'barra0' not in cambio, 'A2 es A renumerada: no es otro extremo'
    assert cambio['fases1'] == ('0,0,0', '0,1,2')
    assert ar.diferencias(viejo, viejo).vacio()


def _red(nlnum_l1: str, q_d1: str, con_f3: bool = False) -> dict:
    """Dos alimentadores desde la barra S de la SET, unidos por un seccionador abierto W; F3 opcional y nuevo."""
    barras = ['S', 'A', 'B', 'BT1', 'X', 'Y'] + (['Z'] if con_f3 else [])
    elementos = {'ElmCoup': [('C1', '1'), ('C2', '1'), ('W', '0')] + ([('C3', '1')] if con_f3 else []),
                 'ElmLne': [('L1', None), ('L2', None)], 'ElmTr2': [('T1', None)], 'ElmLod': [('D1', None)]}
    conexiones = {'C1': ('S', 'A'), 'L1': ('A', 'B'), 'T1': ('B', 'BT1'), 'D1': ('BT1',), 'C2': ('S', 'X'),
                  'L2': ('X', 'Y'), 'W': ('Y', 'B'), 'C3': ('S', 'Z')}
    dgs = {'ElmTerm': {'rows_dict': [{'FID': f'b{n}', 'loc_name': n, 'GPSlat': str(-13.7 - i / 1000), 'GPSlon': '-76.2',
                                      'uknom': '10'} for i, n in enumerate(barras)]}}
    for clase, filas in elementos.items():
        dgs[clase] = {'rows_dict': []}
        for nombre, on_off in filas:
            fila = {'FID': f'e{nombre}', 'loc_name': nombre}
            if on_off is not None:
                fila['on_off'] = on_off
            if clase == 'ElmLne':
                fila.update(dline='1', nlnum=nlnum_l1 if nombre == 'L1' else '1')
            if clase == 'ElmLod':
                fila.update(plini='0.1', qlini=q_d1)
            dgs[clase]['rows_dict'].append(fila)
    cubiculos = [{'FID': f'c{e}{k}', 'fold_id': f'b{b}', 'obj_id': f'e{e}', 'obj_bus': str(k)}
                 for e, bs in conexiones.items() if f'e{e}' in {r['FID'] for c in elementos for r in dgs[c]['rows_dict']}
                 for k, b in enumerate(bs)]
    dgs['StaCubic'] = {'rows_dict': cubiculos}
    dgs['ElmFeeder'] = {'rows_dict': [{'loc_name': f, 'obj_id': f'c{c}0'} for f, c in
                                      (('F1', 'C1'), ('F2', 'C2')) + ((('F3', 'C3'),) if con_f3 else ())]}
    return dgs


def test_022_rf104_solo_los_alimentadores_que_cambian_se_rehacen():
    """022:RF-104 — usuario, 2026-12-03: «si no había ninguna modificación al hacer la comparación de algún alimentador
    del sistema, ya no se toca, se mantiene y continúa con el flujo que le falta». Cada elemento es del alimentador que
    llega a él desde su cabecera, sin volver a la barra de la SET ni cruzar un seccionador abierto; la Q del archivo de
    una carga sola no cambia la red (la calibración reparte la medida de cabecera, 041)."""
    viejo = _red('1', '0.02')
    duenos = ar.alimentadores_de(viejo)
    assert duenos[('ElmLod', 'D1')] == {'F1'} and duenos[('ElmLne', 'L2')] == {'F2'}
    assert duenos[('ElmCoup', 'W')] == {'F1', 'F2'}, 'el seccionador abierto separa a los dos'
    assert ('ElmTerm', 'S') not in duenos, 'la barra de la SET no es de ningún alimentador'
    # Solo la Q de la carga: ningún alimentador cambia.
    r = ar.alimentadores_tocados(viejo, _red('1', '0.05'), ar.diferencias(viejo, _red('1', '0.05')))
    assert r['tocados'] == {} and r['sin_cambios'] == ['F1', 'F2'] and r['solo_demanda_del_archivo'] == {'F1': 1}
    # Dos cables en paralelo en L1 y un alimentador nuevo: F1 y F3 se rehacen; F2 se conserva.
    nuevo = _red('2', '0.02', con_f3=True)
    r = ar.alimentadores_tocados(viejo, nuevo, ar.diferencias(viejo, nuevo))
    assert sorted(r['tocados']) == ['F1', 'F3'] and r['sin_cambios'] == ['F2']
    assert 'cambiado ElmLne L1' in r['tocados']['F1']['ejemplos']
    # Un alimentador que el archivo ya no trae no se recalibra: se dice aparte.
    r = ar.alimentadores_tocados(nuevo, viejo, ar.diferencias(nuevo, viejo))
    assert r['alimentadores_quitados'] == ['F3'] and 'F3' not in r['tocados'] and 'F3' not in r['sin_cambios']


def test_022_rf140_el_tramo_con_su_seccionador_abierto_en_el_cubiculo_separa_los_alimentadores():
    """022:RF-140 — Chincha (2026-12-13): la reconstrucción por medida abrió un tramo de TM105 con un StaSwitch en su
    cubículo; el recorrido lo cruzaba y cinco SED quedaban en TM103 y TM105 a la vez (ASIGNACION_SED_AMBIGUA)."""
    dgs = _red('1', '0.02')
    dgs['ElmLne']['rows_dict'].append({'FID': 'eL3', 'loc_name': 'L3', 'dline': '1', 'nlnum': '1'})
    dgs['StaCubic']['rows_dict'] += [{'FID': 'cL30', 'fold_id': 'bY', 'obj_id': 'eL3', 'obj_bus': '0'},
                                     {'FID': 'cL31', 'fold_id': 'bB', 'obj_id': 'eL3', 'obj_bus': '1'}]
    cerrado = ar.alimentadores_de({**dgs, 'StaSwitch': {'rows_dict': [{'FID': 'sL3', 'fold_id': 'cL31', 'on_off': '1'}]}})
    assert cerrado[('ElmLod', 'D1')] == {'F1', 'F2'}, 'con el seccionador cerrado, F2 llega a D1'
    abierto = ar.alimentadores_de({**dgs, 'StaSwitch': {'rows_dict': [{'FID': 'sL3', 'fold_id': 'cL31', 'on_off': '0'}]}})
    assert abierto[('ElmLod', 'D1')] == {'F1'} and abierto[('ElmLne', 'L3')] == {'F2'}


def _espacio(tmp_path, binding):
    import threading
    from types import SimpleNamespace

    ws = SimpleNamespace(root=tmp_path / 'esp', lock=threading.Lock(), pf_project_bindings={binding.project: binding.as_dict()},
                         pf_projects={}, vinculos_compartidos=None, pf_inventory={}, guardado=0)
    ws.save = lambda: setattr(ws, 'guardado', ws.guardado + 1)
    return ws


def test_022_rf100_rf101_rf103_el_proyecto_existente_se_actualiza_y_pasa_a_la_fuente_nueva(tmp_path, monkeypatch):
    """022:RF-100, 022:RF-101 y 022:RF-103 — usuario, 2026-12-03: «si el proyecto ya existe en DIgSILENT no se reconvierte»; las
    diferencias van al guion de la red base, el vínculo pasa a la fuente nueva solo si el «Caso base» converge, y cargar
    la fuente (otra ejecución sin DGS) no impide encontrar el archivo convertido."""
    from types import SimpleNamespace

    import convertersmartgrid.adaptadores.validate as validate
    from convertersmartgrid.adaptadores.powerfactory_binding import PowerFactoryProjectBinding
    from convertersmartgrid.presentacion.web import services

    anterior = PowerFactoryProjectBinding(project='P_SISTEMA_X', folder='carpeta', source_run_id='viejo', source_mode='txt',
                                          source_fingerprint='h1', feeders=('F1', 'F2'), dgs_sha256={'SISTEMA_X': 'a'},
                                          native_inventory_sha256='n', native_reread={})
    ws = _espacio(tmp_path, anterior)
    rutas = {}
    for run, red in (('viejo', _red('1', '0.02')), ('nuevo', _red('2', '0.02', con_f3=True))):
        dgs = tmp_path / 'runs' / run / 'salida' / 'SISTEMA_X.dgs'
        dgs.parent.mkdir(parents=True)
        dgs.write_text(run, encoding='utf-8')
        rutas[str(dgs)] = red
    monkeypatch.setattr(validate, 'parse_dgs', lambda p: rutas[str(p)])
    monkeypatch.setattr(services, '_ejecucion_del_vinculo', lambda _ws, _raw: tmp_path / 'runs' / 'viejo')
    monkeypatch.setattr(services, 'carpeta_de', lambda _ws, _p=None: 'carpeta')
    nueva = SimpleNamespace(run_id='nuevo', mode='txt', fingerprint='h2', root=tmp_path / 'runs' / 'nuevo')
    ws.active_run = lambda: nueva
    planes, flujo = [], {'converged': False}
    monkeypatch.setattr(services, '_guion_pf', lambda _ws, _ctx, guion, plan, **_k: (
        planes.append((guion, plan)) or 0, {'flujo_caso_base': dict(flujo), 'avisos': []}, None))
    ctx = SimpleNamespace(log=lambda *_a: None)

    # Sin converger, el vínculo sigue con la fuente anterior (RF-103).
    try:
        services.actualizar_red(ws, ctx, 'P_SISTEMA_X')
        raise AssertionError('debía decir que el «Caso base» no converge')
    except services.UserError as exc:
        assert 'no converge' in str(exc)
    assert ws.pf_project_bindings['P_SISTEMA_X']['source_run_id'] == 'viejo'
    guion, plan = planes[-1]
    assert guion == 'actualizar_red_pf.py' and plan['dgs'].endswith('SISTEMA_X.dgs')       # RF-100: a la red base
    assert 'F3' in plan['diferencias']['nuevos']['ElmFeeder']
    # Convergido: pasa a la fuente nueva con el alimentador nuevo; lo quitado no se borra (RF-101).
    flujo['converged'] = True
    r = services.actualizar_red(ws, ctx, 'P_SISTEMA_X')
    vinculo = ws.pf_project_bindings['P_SISTEMA_X']
    assert (vinculo['source_run_id'], vinculo['source_fingerprint']) == ('nuevo', 'h2')
    assert 'F3' in vinculo['feeders'] and sorted(r['tocados']) == ['F1', 'F3'] and r['sin_cambios'] == ['F2']
    assert ws.pf_projects['SISTEMA_X'] == 'P_SISTEMA_X'
    # La misma fuente: no hay nada que hacer.
    assert services.actualizar_red(ws, ctx, 'P_SISTEMA_X').get('al_dia')


def test_022_rf123_la_misma_fuente_con_otro_dgs_se_actualiza(tmp_path, monkeypatch):
    """022:RF-123 — Pisco, 2026-12-07: la SET de PO101 pasó a «SET Pampa de Ocas» en el perfil; con el mismo TXT la web
    decía «no hay nada que actualizar». La misma fuente convertida otra vez con otro DGS se actualiza; con el mismo DGS,
    o sin otra conversión que la del vínculo, sigue al día."""
    import hashlib
    from types import SimpleNamespace

    import convertersmartgrid.adaptadores.validate as validate
    from convertersmartgrid.adaptadores.powerfactory_binding import PowerFactoryProjectBinding
    from convertersmartgrid.presentacion.web import services

    rutas = {}
    for run, red in (('viejo', _red('1', '0.02')), ('nuevo', _red('2', '0.02'))):
        dgs = tmp_path / 'runs' / run / 'salida' / 'SISTEMA_X.dgs'
        dgs.parent.mkdir(parents=True)
        dgs.write_text(run, encoding='utf-8')
        rutas[str(dgs)] = red
    huella = hashlib.sha256(b'viejo').hexdigest()
    anterior = PowerFactoryProjectBinding(project='P_SISTEMA_X', folder='carpeta', source_run_id='viejo', source_mode='txt',
                                          source_fingerprint='h1', feeders=('F1', 'F2'),
                                          dgs_sha256={'SISTEMA_X': huella}, native_inventory_sha256='n',
                                          native_reread={})
    ws = _espacio(tmp_path, anterior)
    monkeypatch.setattr(validate, 'parse_dgs', lambda p: rutas[str(p)])
    monkeypatch.setattr(services, '_ejecucion_del_vinculo', lambda _ws, _raw: tmp_path / 'runs' / 'viejo')
    monkeypatch.setattr(services, 'carpeta_de', lambda _ws, _p=None: 'carpeta')
    monkeypatch.setattr(services, '_ultima_actualizacion', lambda *_a: {})
    monkeypatch.setattr(services, 'pendientes_de_la_actualizacion', lambda *_a: [])
    planes = []
    monkeypatch.setattr(services, '_guion_pf', lambda _ws, _ctx, guion, plan, **_k: (
        planes.append(plan) or 0, {'flujo_caso_base': {'converged': True}, 'avisos': []}, None))
    ctx = SimpleNamespace(log=lambda *_a: None)
    # Solo la conversión del vínculo: al día.
    ws.active_run = lambda: SimpleNamespace(run_id='viejo', mode='txt', fingerprint='h1', root=tmp_path / 'runs' / 'viejo')
    assert services.actualizar_red(ws, ctx, 'P_SISTEMA_X').get('al_dia') and not planes
    # La misma fuente convertida otra vez, con otro DGS: se actualiza.
    ws.active_run = lambda: SimpleNamespace(run_id='nuevo', mode='txt', fingerprint='h1', root=tmp_path / 'runs' / 'nuevo')
    r = services.actualizar_red(ws, ctx, 'P_SISTEMA_X')
    assert not r.get('al_dia') and len(planes) == 1 and 'F1' in r['tocados']
    assert ws.pf_project_bindings['P_SISTEMA_X']['source_run_id'] == 'nuevo'
    # Ya actualizado con ese DGS: al día otra vez.
    assert services.actualizar_red(ws, ctx, 'P_SISTEMA_X').get('al_dia') and len(planes) == 1


def test_022_rf125_la_copia_aceptada_sobrevive_a_la_reconversion_de_la_misma_ejecucion(tmp_path, monkeypatch):
    """022:RF-125 — Pisco, 2026-12-07: reconvertir la misma fuente reescribió el DGS de la ejecución del vínculo; la
    actualización lo comparó consigo mismo y los nombres viejos se quedaron en DIgSILENT. Al aceptar, el DGS se copia
    con su huella; la actualización compara el archivo nuevo con esa copia aunque sea la misma ejecución."""
    import hashlib
    from types import SimpleNamespace

    import convertersmartgrid.adaptadores.validate as validate
    from convertersmartgrid.adaptadores.powerfactory_binding import PowerFactoryProjectBinding
    from convertersmartgrid.presentacion.web import services

    carpeta = tmp_path / 'esp' / 'runs' / 'r1'
    salida = carpeta / 'salida' / 'SISTEMA_X.dgs'
    salida.parent.mkdir(parents=True)
    salida.write_bytes(b'aceptado')
    huella = hashlib.sha256(b'aceptado').hexdigest()
    assert services.conservar_dgs_aceptados(carpeta, {'SISTEMA_X': huella}) and not services.conservar_dgs_aceptados(
        carpeta, {'SISTEMA_X': huella}), 'una copia, una vez'
    copia = services.dgs_aceptado(carpeta, 'SISTEMA_X', huella)
    assert copia is not None and copia.parent.name == 'aceptados'
    assert not services.conservar_dgs_aceptados(carpeta, {'OTRO': huella}), 'sin su DGS no se copia nada'
    salida.write_bytes(b'reconvertido')                                       # la reconversión reescribe la salida
    assert services.dgs_aceptado(carpeta, 'SISTEMA_X', huella) == copia
    rutas = {str(copia): _red('1', '0.02'), str(salida): _red('2', '0.02')}
    anterior = PowerFactoryProjectBinding(project='P_SISTEMA_X', folder='carpeta', source_run_id='r1', source_mode='txt',
                                          source_fingerprint='h1', feeders=('F1', 'F2'),
                                          dgs_sha256={'SISTEMA_X': huella}, native_inventory_sha256='n',
                                          native_reread={})
    ws = _espacio(tmp_path, anterior)
    monkeypatch.setattr(validate, 'parse_dgs', lambda p: rutas[str(p)])
    monkeypatch.setattr(services, '_ejecucion_del_vinculo', lambda _ws, _raw: carpeta)
    monkeypatch.setattr(services, 'carpeta_de', lambda _ws, _p=None: 'carpeta')
    planes = []
    monkeypatch.setattr(services, '_guion_pf', lambda _ws, _ctx, guion, plan, **_k: (
        planes.append(plan) or 0, {'flujo_caso_base': {'converged': True}, 'avisos': []}, None))
    ws.active_run = lambda: SimpleNamespace(run_id='r1', mode='txt', fingerprint='h1', root=carpeta)
    r = services.actualizar_red(ws, SimpleNamespace(log=lambda *_a: None), 'P_SISTEMA_X')
    assert not r.get('al_dia') and len(planes) == 1 and 'F1' in r['tocados']
    assert ws.pf_project_bindings['P_SISTEMA_X']['dgs_sha256'] == {'SISTEMA_X': hashlib.sha256(b'reconvertido').hexdigest()}
    assert services.dgs_aceptado(carpeta, 'SISTEMA_X', hashlib.sha256(b'reconvertido').hexdigest()) is not None


def test_022_rf105_cada_alimentador_dice_que_trae_el_archivo_y_que_ya_estaba(tmp_path, monkeypatch):
    """022:RF-105 — usuario, 2026-12-03: «se escaneó todo el sistema y no había nuevas SED y nuevos tramos, verdad, según
    los nuevos TXT»; el escaneo decía «0 tramos nuevos» (lo del operador) y el archivo del 23-10 traía 7 SED y 18 tramos
    que ya estaban en DIgSILENT. Cada alimentador dice lo nuevo, lo cambiado y lo quitado del archivo, y la actualización
    distingue lo que copia de lo que ya estaba, sin un guion aparte: «debe ser parte del flujo del conversor»."""
    from types import SimpleNamespace

    import convertersmartgrid.adaptadores.validate as validate
    from convertersmartgrid.adaptadores.powerfactory_binding import PowerFactoryProjectBinding
    from convertersmartgrid.presentacion.web import services

    viejo, nuevo = _red('1', '0.02'), _red('2', '0.02', con_f3=True)
    r = ar.alimentadores_tocados(viejo, nuevo, ar.diferencias(viejo, nuevo))
    assert r['tocados']['F1']['conteo'] == {'cambiado': {'ElmLne': 1}}
    assert r['tocados']['F3']['conteo']['nuevo'] == {'ElmFeeder': 1, 'ElmCoup': 1, 'ElmTerm': 1}
    assert ar.frase_conteo(r['tocados']['F1']['conteo']) == 'cambian 1 tramo'
    assert ar.frase_conteo({'nuevo': {'ElmTr2': 5, 'ElmLne': 11, 'ElmCoup': 1}, 'quitado': {'ElmLne': 4}}) == (
        '5 SED nuevas, 11 tramos nuevos, 1 seccionador nuevo; se quitan 4 tramos')
    assert ar.frase_conteo({}) == 'sin cambios de red'
    # El alimentador que el archivo ya no trae cuenta lo que se quitó, aparte de los que se recalibran.
    r = ar.alimentadores_tocados(nuevo, viejo, ar.diferencias(nuevo, viejo))
    assert 'F3' in r['quitados_del_archivo'] and 'F3' not in r['tocados']

    anterior = PowerFactoryProjectBinding(project='P_SISTEMA_X', folder='carpeta', source_run_id='viejo', source_mode='txt',
                                          source_fingerprint='h1', feeders=('F1', 'F2'), dgs_sha256={'SISTEMA_X': 'a'},
                                          native_inventory_sha256='n', native_reread={})
    ws = _espacio(tmp_path, anterior)
    rutas = {}
    for run, red in (('viejo', viejo), ('nuevo', nuevo)):
        dgs = tmp_path / 'runs' / run / 'salida' / 'SISTEMA_X.dgs'
        dgs.parent.mkdir(parents=True)
        dgs.write_text(run, encoding='utf-8')
        rutas[str(dgs)] = red
    monkeypatch.setattr(validate, 'parse_dgs', lambda p: rutas[str(p)])
    monkeypatch.setattr(services, '_ejecucion_del_vinculo', lambda _ws, _raw: tmp_path / 'runs' / 'viejo')
    monkeypatch.setattr(services, 'carpeta_de', lambda _ws, _p=None: 'carpeta')
    ws.active_run = lambda: SimpleNamespace(run_id='nuevo', mode='txt', fingerprint='h2', root=tmp_path / 'runs' / 'nuevo')
    informe = {'flujo_caso_base': {'converged': True}, 'avisos': [], 'copiados': {'ElmCoup': ['C3']},
               'ya_estaban': {'ElmFeeder': ['F3'], 'ElmTerm': ['Z']}}
    monkeypatch.setattr(services, '_guion_pf', lambda *_a, **_k: (0, informe, None))
    lineas: list[str] = []
    res = services.actualizar_red(ws, SimpleNamespace(log=lineas.append), 'P_SISTEMA_X')
    assert res['copiados'] == {'ElmCoup': 1} and res['ya_estaban'] == {'ElmFeeder': 1, 'ElmTerm': 1}
    texto = '\n'.join(lineas)
    assert 'F1: cambian 1 tramo' in texto
    assert 'se copia 1 seccionador nuevo; ya estaba 1 barra nueva, 1 alimentador nuevo, que no se duplica' in texto
    # 022:RF-107: al retomar, la red ya está al día pero lo que cambió sigue pendiente de recalibrar.
    lineas.clear()
    otra = services.actualizar_red(ws, SimpleNamespace(log=lineas.append), 'P_SISTEMA_X')
    assert otra['al_dia'] and sorted(otra['tocados']) == ['F1', 'F3'] and otra['pendientes_de_la_ultima']
    # 022:RF-119 (Pisco, 2026-12-04: los siete seguían «pendientes» tras recalibrarse válidos): el que ya tiene una
    # calibración cuadrada posterior a la actualización deja de estar pendiente; uno sin cuadrar o anterior, no.
    despues = time.time() + 5
    ws.calibraciones = {'P_SISTEMA_X': {'F1': {'cuadrado': True, 'recorded_at': despues}},
                        'P_SISTEMA_X@2025': {'F3': {'cuadrado': False, 'recorded_at': despues}}}
    otra = services.actualizar_red(ws, SimpleNamespace(log=lineas.append), 'P_SISTEMA_X')
    assert otra['tocados'] == ['F3'] and otra['pendientes_de_la_ultima']
    ws.calibraciones['P_SISTEMA_X@2025']['F3']['cuadrado'] = True
    otra = services.actualizar_red(ws, SimpleNamespace(log=lineas.append), 'P_SISTEMA_X')
    assert otra['al_dia'] and not otra.get('pendientes_de_la_ultima') and otra['tocados'] == {}


def test_022_rf108_el_trazado_y_el_punto_se_toman_del_archivo():
    """022:RF-108 — Pisco (2026-12-03): 8 tramos SEC_1091_* con otro extremo conservaban el trazado viejo y el «Caso
    base» no verificaba. Lo que está en los dos toma el GPS del archivo; lo del operador, que el archivo no trae, no."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
    import actualizar_red_pf as guion

    class Obj:
        def __init__(self, nombre, **kw):
            self.loc_name = nombre
            self.__dict__.update(kw)

        def SetAttribute(self, k, v):
            setattr(self, k, v)

    class Raiz:
        def __init__(self, *objs):
            self.objs = objs

        def GetContents(self, patron, _r=0):
            clase = patron.split('.')[-1]
            return [o for o in self.objs if o.clase == clase]

    tmp = Raiz(Obj('L1', clase='ElmLne', GPScoords=[[-13.1, -76.1], [-13.2, -76.2]]),
               Obj('N2', clase='ElmTerm', GPSlat=-13.3, GPSlon=-76.3))
    l1 = Obj('L1', clase='ElmLne', GPScoords=[[-13.1, -76.1]])
    a_mano = Obj('L9', clase='ElmLne', GPScoords=[[-13.5, -76.5]])
    n1 = Obj('N1', clase='ElmTerm', GPSlat=-13.0, GPSlon=-76.0)
    hecho = guion._sincronizar_gps(tmp, Raiz(l1, a_mano, n1), {'N2': 'N1'}, [])
    assert hecho == {'ElmLne': ['L1'], 'ElmTerm': ['N1']}
    assert l1.GPScoords == [[-13.1, -76.1], [-13.2, -76.2]] and (n1.GPSlat, n1.GPSlon) == (-13.3, -76.3)
    assert a_mano.GPScoords == [[-13.5, -76.5]], 'lo del operador no se toca'
    assert guion._sincronizar_gps(tmp, Raiz(l1, n1), {'N2': 'N1'}, []) == {}, 'una segunda vez no cambia nada'


def test_022_rf109_la_red_de_una_set_nueva_se_crea_activa_y_con_sus_elementos():
    """022:RF-109 — Pisco (2026-12-03): los elementos de «Pisco SET 35 Pampa de Ocas» se habían copiado en la red con más
    barras. Se crea la red, se activa en cada caso de estudio (``ElmNet.Activate`` solo actúa en el caso activo) y sus
    raíces pasan a ella con ``Move``; las redes que ya tiene el proyecto no se tocan."""
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
    import actualizar_red_pf as guion

    activo = {'caso': None}

    class Obj:
        def __init__(self, nombre, clase, padre=None, hijos=()):
            self.loc_name, self.clase, self.padre, self.hijos = nombre, clase, padre, list(hijos)
            for h in self.hijos:
                h.padre = self
            self.activa_en: list[str] = []

        def GetClassName(self):
            return self.clase

        def GetParent(self):
            return self.padre

        def GetFullName(self):
            return f'{self.padre.GetFullName() if self.padre else ""}\\{self.loc_name}.{self.clase}'

        def GetContents(self, patron='*', recursivo=0):
            clase = patron.split('.')[-1] if '.' in patron else None
            out = []
            for h in self.hijos:
                if clase is None or h.clase == clase:
                    out.append(h)
                if recursivo:
                    out += h.GetContents(patron, 1)
            return out

        def CreateObject(self, clase, nombre):
            nuevo = Obj(nombre, clase, self)
            self.hijos.append(nuevo)
            return nuevo

        def Move(self, o):
            o.padre.hijos.remove(o)
            o.padre = self
            self.hijos.append(o)
            return 0

        def Activate(self):
            if self.clase == 'IntCase':
                activo['caso'] = self
            else:
                self.activa_en.append(activo['caso'].loc_name)
            return 0

    casos = Obj('Casos', 'IntFolder', hijos=[Obj('Caso base', 'IntCase'), Obj('Sin proyecto', 'IntCase')])
    app = type('App', (), {'GetActiveStudyCase': lambda self: casos.hijos[0],
                           'GetProjectFolder': lambda self, n: casos})()
    tmp = Obj('tmp', 'IntFolder', hijos=[Obj('SET 31', 'ElmNet', hijos=[Obj('L1', 'ElmLne')]),
                                         Obj('SET 35', 'ElmNet', hijos=[Obj('SUB35', 'ElmSubstat'), Obj('L5', 'ElmLne'),
                                                                        Obj('PO101', 'ElmFeeder')])])
    sub35, l5, l1 = Obj('SUB35', 'ElmSubstat'), Obj('L5', 'ElmLne'), Obj('L1', 'ElmLne')
    red_base = Obj('netdat', 'IntFolder', hijos=[Obj('SET 31', 'ElmNet', hijos=[l1, sub35, l5])])
    hecho = guion._redes_a_su_sitio(app, tmp, red_base, [])
    assert hecho == {'SET 35': ['ElmSubstat SUB35', 'ElmLne L5']}
    nueva = next(r for r in red_base.hijos if r.loc_name == 'SET 35')
    assert nueva.activa_en == ['Caso base', 'Sin proyecto'], 'activa en todos los casos de estudio'
    assert sub35.padre is nueva and l5.padre is nueva and l1.padre.loc_name == 'SET 31'
    assert guion._redes_a_su_sitio(app, tmp, red_base, []) == {}, 'una segunda vez no hace nada'


def test_022_rf106_una_red_de_set_nueva_no_impide_verificar_el_sistema():
    """022:RF-106 — Pisco (2026-12-03): el archivo nuevo trae la red «Pisco SET 35 Pampa de Ocas» y ya no «Pisco SET SC»;
    la verificación decía «No está la red SISTEMA_PISCO en el proyecto» y ningún alimentador se calibraba."""
    import sys
    from pathlib import Path
    from types import SimpleNamespace

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
    import powerfactory_acceptance as pa

    class Red(SimpleNamespace):
        def GetContents(self, *_a):
            return []

        def GetClassName(self):
            return 'ElmNet'

    redes = [Red(loc_name='SEIN'), Red(loc_name='SET 31'), Red(loc_name='SET SC')]
    carpeta = SimpleNamespace(GetContents=lambda *_a: redes)
    app = SimpleNamespace(GetProjectFolder=lambda _n: carpeta)
    todas = pa._find_networks(app, ['SEIN', 'SET 31'])
    assert [r.loc_name for r in todas.objetos] == ['SEIN', 'SET 31'] and todas.faltan == []
    con_nueva = pa._find_networks(app, ['SEIN', 'SET 31', 'SET 35'])
    assert con_nueva is not None and con_nueva.faltan == ['SET 35']
    assert len(con_nueva.objetos) == 3, 'se verifica con todas las redes del proyecto'
    assert pa._find_networks(app, ['OTRA']) is None

def _guion():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
    import actualizar_red_pf as guion
    return guion


class _Pf:
    """Objeto de DIgSILENT mínimo: nombre, clase y carpeta."""

    def __init__(self, nombre, clase, padre=None, **kw):
        self.loc_name, self.clase, self.padre = nombre, clase, padre
        self.__dict__.update(kw)

    def GetClassName(self):
        return self.clase

    def GetParent(self):
        return self.padre


def test_115_rf3_un_nombre_repetido_en_dos_carpetas_se_empareja_por_su_carpeta_o_se_dice():
    """115:RF-3 — el nombre solo es único dentro de su carpeta (DGS_Documentation p. 52): la barra «B_10kV» de dos
    subestaciones no se toma por la primera que aparezca. Se empareja por su subestación; si no hay cómo, no se toca y
    se dice, y tampoco se copia otra vez (cuenta como que ya está)."""
    guion = _guion()
    s1, s2 = _Pf('SE1', 'ElmSubstat'), _Pf('SE2', 'ElmSubstat')
    b1, b2 = _Pf('B_10kV', 'ElmTerm', s1), _Pf('B_10kV', 'ElmTerm', s2)
    unica = _Pf('N7', 'ElmTerm', _Pf('SET 31', 'ElmNet'))
    raiz = type('R', (), {'GetContents': lambda self, p, r=0: [b1, b2, unica]})()
    guion._AMBIGUOS.clear()
    indice = guion._por_nombre(raiz, 'ElmTerm')
    del_tmp = _Pf('B_10kV', 'ElmTerm', _Pf('SE2', 'ElmSubstat'))
    assert indice.get('B_10kV', como=del_tmp) is b2, 'por su subestación'
    assert indice.get('N7') is unica and not guion._AMBIGUOS
    assert indice.get('B_10kV') is None and 'B_10kV' in indice, 'sin carpeta que la distinga: ni la primera ni copia'
    assert indice.get('B_10kV', como=_Pf('B_10kV', 'ElmTerm', _Pf('SE9', 'ElmSubstat'))) is None
    assert guion._AMBIGUOS == {'ElmTerm B_10kV (en 2 carpetas)'}


def test_115_rf4_el_alimentador_nuevo_va_en_la_carpeta_de_alimentadores():
    """115:RF-4 — el alimentador nuevo se crea en ``GetDataFolder('ElmFeeder', 1)`` (UserManual §14.6), no en la red;
    solo si DIgSILENT no da la carpeta, en la red."""
    guion = _guion()
    carpeta, red = _Pf('Feeders', 'IntFolder'), _Pf('SET 31', 'ElmNet')
    pedidos = []

    class App:
        def GetDataFolder(self, clase, crear=0):
            pedidos.append((clase, crear))
            return carpeta

    assert guion.carpeta_de_alimentadores(App(), red) is carpeta and pedidos == [('ElmFeeder', 1)]
    sin = type('A', (), {'GetDataFolder': lambda self, c, i=0: None})()
    assert guion.carpeta_de_alimentadores(sin, red) is red


def test_115_rf5_lo_que_tapa_una_etapa_se_dice_con_la_etapa_y_su_variacion():
    """115:RF-5 — un atributo escrito en la red base que una etapa de «Con proyecto» también cambia no se ve en sus
    casos (UserManual §4.5.6): se dice con la etapa y la variación (``GetTouchingStageObjects``)."""
    guion = _guion()
    variacion = _Pf('Con proyecto', 'IntScheme')
    etapa = _Pf('Obras 2026', 'IntSstage', variacion)
    en_etapa = _Pf('L1', 'ElmLne', etapa, dline=2.5)
    tramo = _Pf('L1', 'ElmLne', _Pf('SET 31', 'ElmNet'), dline=2.0)
    app = type('A', (), {'GetTouchingStageObjects': lambda self, o: [en_etapa] if o is tramo else []})()
    avisos: list[str] = []
    guion._avisar_etapas(app, tramo, ['dline'], avisos)
    assert len(avisos) == 1 and 'Obras 2026' in avisos[0] and 'Con proyecto' in avisos[0] and '(dline)' in avisos[0]
    guion._avisar_etapas(app, _Pf('L2', 'ElmLne'), ['dline'], avisos)
    assert len(avisos) == 1, 'sin etapa que lo toque, nada que decir'
    viejo = type('A', (), {})()
    guion._avisar_etapas(viejo, tramo, ['dline'], avisos)
    assert len(avisos) == 1, 'una versión sin la función no falla (103)'


def test_115_rf3_un_nombre_repetido_en_el_dgs_no_se_compara_con_el_primero():
    """115:RF-3 — dos tramos con el mismo nombre (en dos redes) no se emparejan con el primero que aparezca: se dicen
    como repetidos y no cuentan como nuevos, cambiados ni quitados; los demás se comparan como siempre."""
    barras = [('A', -13.7, -76.2, 10.0)]
    viejo = _dgs(barras, tramos=[('SEC_1', 1.0, 1, 't'), ('SEC_1', 2.0, 1, 't'), ('SEC_2', 0.5, 1, 't')],
                 tipos=[('t', 'AA050')])
    nuevo = _dgs(barras, tramos=[('SEC_1', 3.0, 1, 't'), ('SEC_2', 0.4, 1, 't')], tipos=[('t', 'AA050')])
    d = ar.diferencias(viejo, nuevo)
    assert d.repetidos == {'ElmLne': ['SEC_1']} and d.a_dict()['repetidos'] == {'ElmLne': ['SEC_1']}
    assert d.cambiados['ElmLne'] == {'SEC_2': {'dline': ('0.5', '0.4')}}
    assert 'SEC_1' not in d.nuevos['ElmLne'] + d.quitados['ElmLne']


def _dgs_con_redes(tramos=(), barras=()):
    """Un DGS leído con dos redes y una SET en cada una: tramos (FID de su red, nombre, largo) y barras (FID de su
    carpeta, nombre, fases)."""
    return {
        'ElmNet': {'rows_dict': [{'FID': 'n1', 'loc_name': 'Pisco SET 31'}, {'FID': 'n2', 'loc_name': 'Pisco SET 33'}]},
        'ElmSubstat': {'rows_dict': [{'FID': 's1', 'loc_name': 'SET 31', 'fold_id': 'n1'},
                                     {'FID': 's2', 'loc_name': 'SET 33', 'fold_id': 'n2'}]},
        'ElmTerm': {'rows_dict': [{'FID': f'b{i}', 'loc_name': n, 'fold_id': c, 'GPSlat': '', 'GPSlon': '',
                                   'uknom': '10', 'phtech': f} for i, (c, n, f) in enumerate(barras)]},
        'ElmLne': {'rows_dict': [{'FID': f'l{i}', 'loc_name': n, 'fold_id': r, 'dline': str(km), 'nlnum': '1'}
                                 for i, (r, n, km) in enumerate(tramos)]},
    }


def test_115_rf3_dos_objetos_del_mismo_nombre_en_dos_redes_se_emparejan_por_su_red():
    """115:RF-3 — Pisco (2026-12-03): la red de la SET 33 se creó aparte y su barra «B_10kV» tiene el mismo nombre que
    la de la SET 31; el tramo «L1» también está en las dos redes. Cada uno se compara con el de su red o su subestación
    (``carpeta\\nombre``), no con el primero que aparezca; el nombre repetido se dice. Si en una misma carpeta hay dos,
    no se comparan y también se dice."""
    sep = ar.SEPARADOR_CARPETA
    viejo = _dgs_con_redes(tramos=[('n1', 'L1', 1.0), ('n2', 'L1', 2.0), ('n1', 'L2', 0.5)],
                           barras=[('s1', 'B_10kV', '0'), ('s2', 'B_10kV', '0'), ('n1', 'N7', '0')])
    nuevo = _dgs_con_redes(tramos=[('n2', 'L1', 2.5), ('n1', 'L1', 1.0), ('n1', 'L2', 0.5), ('n2', 'L1b', 0.1)],
                           barras=[('s2', 'B_10kV', '6'), ('s1', 'B_10kV', '0'), ('n1', 'N7', '0')])
    d = ar.diferencias(viejo, nuevo)
    assert d.repetidos == {'ElmLne': ['L1'], 'ElmTerm': ['B_10kV']}
    assert d.cambiados['ElmLne'] == {f'Pisco SET 33{sep}L1': {'dline': ('2.0', '2.5')}}
    assert d.nuevos['ElmLne'] == ['L1b'] and d.quitados['ElmLne'] == []
    assert d.barras == {f'SET 31{sep}B_10kV': f'SET 31{sep}B_10kV', f'SET 33{sep}B_10kV': f'SET 33{sep}B_10kV',
                        'N7': 'N7'}
    assert d.cambiados['ElmTerm'] == {f'SET 33{sep}B_10kV': {'phtech': ('0', '6')}}
    assert d.nuevos['ElmTerm'] == [] and d.quitados['ElmTerm'] == [] and d.ambiguos == {}
    assert ar.nombre_y_carpeta(f'SET 33{sep}B_10kV') == ('B_10kV', 'SET 33')
    assert ar.nombre_y_carpeta('N7') == ('N7', None)
    # Dos «L1» en la misma red del proyecto: ni se comparan ni cuentan como nuevos o quitados.
    doble = _dgs_con_redes(tramos=[('n1', 'L1', 1.0), ('n1', 'L1', 3.0), ('n2', 'L1', 2.0)])
    d = ar.diferencias(doble, _dgs_con_redes(tramos=[('n1', 'L1', 1.5), ('n2', 'L1', 2.0)]))
    assert d.ambiguos == {'ElmLne': [f'Pisco SET 31{sep}L1']} and d.a_dict()['ambiguos'] == d.ambiguos
    assert d.cambiados['ElmLne'] == {} and d.nuevos['ElmLne'] == [] and d.quitados['ElmLne'] == []


def _dgs_set(codigo: str, nombre: str = '') -> dict:
    """Una SET con su red, su subestación, su barra (en el mismo sitio siempre), su fuente y la cabecera de PO101."""
    red = f'Pisco {codigo}' + (f' {nombre}' if nombre else '')
    barra, fuente = f"B_{codigo.replace(' ', '')}_10kV", f'External Grid {codigo} 10kV'
    return {
        'ElmNet': {'rows_dict': [{'FID': 'n1', 'loc_name': 'Pisco SET 33'}, {'FID': 'n2', 'loc_name': red}]},
        'ElmSubstat': {'rows_dict': [{'FID': 's2', 'loc_name': codigo + (f' {nombre}' if nombre else ''),
                                      'fold_id': 'n2'}]},
        'ElmTerm': {'rows_dict': [
            {'FID': 'b1', 'loc_name': barra, 'fold_id': 's2', 'GPSlat': '-13.7225820', 'GPSlon': '-76.1534347',
             'uknom': '10', 'phtech': '0'},
            {'FID': 'b2', 'loc_name': 'NODE_2030_1193054_PO101', 'fold_id': 'n2', 'GPSlat': '-13.7225820',
             'GPSlon': '-76.1534000', 'uknom': '10', 'phtech': '0'}]},
        'ElmXnet': {'rows_dict': [{'FID': 'x1', 'loc_name': fuente, 'fold_id': 'n2'}]},
        'ElmCoup': {'rows_dict': [{'FID': 'k1', 'loc_name': 'CAB_PO101', 'fold_id': 'n2'}]},
        'StaCubic': {'rows_dict': [
            {'FID': 'c1', 'fold_id': 'b1', 'obj_id': 'x1', 'obj_bus': '0', 'it2p1': '0', 'it2p2': '1', 'it2p3': '2'},
            {'FID': 'c2', 'fold_id': 'b1', 'obj_id': 'k1', 'obj_bus': '0', 'it2p1': '0', 'it2p2': '1', 'it2p3': '2'},
            {'FID': 'c3', 'fold_id': 'b2', 'obj_id': 'k1', 'obj_bus': '1', 'it2p1': '0', 'it2p2': '1', 'it2p3': '2'}]},
    }


def test_022_rf121_una_set_que_cambia_de_nombre_se_renombra_y_no_se_copia():
    """022:RF-121 — Pisco, 2026-12-07: la SET de PO101, «SET 35 Pampa de Ocas», cambió de nombre en el perfil y volvió
    al suyo. Con un nombre distinto, la red, la subestación, su barra y su fuente son las mismas (la barra en el mismo
    sitio y la fuente en ella): se renombran en los dos sentidos, no cuentan como nuevas ni quitadas y no se copia una
    segunda fuente."""
    d = ar.diferencias(_dgs_set('SET 35', 'Pampa de Ocas'), _dgs_set('SET Pampa de Ocas'))
    assert d.renombrados == {
        'ElmNet': {'Pisco SET 35 Pampa de Ocas': 'Pisco SET Pampa de Ocas'},
        'ElmSubstat': {'SET 35 Pampa de Ocas': 'SET Pampa de Ocas'},
        'ElmTerm': {'B_SET35_10kV': 'B_SETPampadeOcas_10kV'},
        'ElmXnet': {'External Grid SET 35 10kV': 'External Grid SET Pampa de Ocas 10kV'}}
    assert d.nuevos['ElmXnet'] == [] and d.quitados['ElmXnet'] == []
    assert d.nuevos['ElmTerm'] == [] and d.barras['B_SETPampadeOcas_10kV'] == 'B_SET35_10kV'
    assert not d.vacio() and 'renombrad' in d.resumen() and d.a_dict()['renombrados'] == d.renombrados
    assert ar.diferencias(_dgs_set('SET 35', 'Pampa de Ocas'), _dgs_set('SET 35', 'Pampa de Ocas')).vacio()
    vuelta = ar.diferencias(_dgs_set('SET Pampa de Ocas'), _dgs_set('SET 35', 'Pampa de Ocas'))
    assert vuelta.renombrados['ElmSubstat'] == {'SET Pampa de Ocas': 'SET 35 Pampa de Ocas'}
    assert vuelta.renombrados['ElmXnet'] == {'External Grid SET Pampa de Ocas 10kV': 'External Grid SET 35 10kV'}
    # Una fuente nueva en otra barra no es un renombre: sigue siendo nueva.
    otra = _dgs_set('SET Pampa de Ocas')
    otra['ElmTerm']['rows_dict'][0]['GPSlat'] = '-13.80'
    d = ar.diferencias(_dgs_set('SET 35', 'Pampa de Ocas'), otra)
    assert 'ElmXnet' not in d.renombrados and d.nuevos['ElmXnet'] == ['External Grid SET Pampa de Ocas 10kV']


def test_022_rf121_el_guion_renombra_en_el_proyecto_y_es_idempotente():
    """022:RF-121 — el guion pone el nombre nuevo a cada objeto de la red base; si ya lo tiene (una segunda
    actualización), no hace nada; el cubículo de la fuente toma el nombre de la suya."""
    guion = _guion()
    red = _Pf('Pisco SET 35 Pampa de Ocas', 'ElmNet')
    sub = _Pf('SET 35 Pampa de Ocas', 'ElmSubstat', red)
    barra = _Pf('B_SET35_10kV', 'ElmTerm', sub)
    fuente = _Pf('External Grid SET 35 10kV', 'ElmXnet', red)
    cub = _Pf('Cub_Source_SET 35 10kV', 'StaCubic', barra, obj_id=fuente)
    por_clase = {'ElmNet': [red], 'ElmSubstat': [sub], 'ElmTerm': [barra], 'ElmXnet': [fuente], 'StaCubic': [cub]}
    raiz = type('R', (), {'GetContents': lambda self, p, r=0: por_clase.get(p.split('.')[-1], [])})()
    ren = {'ElmNet': {'Pisco SET 35 Pampa de Ocas': 'Pisco SET Pampa de Ocas'},
           'ElmSubstat': {'SET 35 Pampa de Ocas': 'SET Pampa de Ocas'},
           'ElmTerm': {'B_SET35_10kV': 'B_SETPampadeOcas_10kV'},
           'ElmXnet': {'External Grid SET 35 10kV': 'External Grid SET Pampa de Ocas 10kV'}}
    avisos: list[str] = []
    hecho = guion._renombrar(raiz, ren, avisos)
    assert (red.loc_name, sub.loc_name, barra.loc_name, fuente.loc_name) == (
        'Pisco SET Pampa de Ocas', 'SET Pampa de Ocas', 'B_SETPampadeOcas_10kV', 'External Grid SET Pampa de Ocas 10kV')
    assert cub.loc_name == 'Cub_Source_SET Pampa de Ocas 10kV'
    assert len(hecho) == 4 and not avisos
    assert guion._renombrar(raiz, ren, avisos) == [] and not avisos, 'una segunda vez no cambia nada'
    barras_map = {'B_SETPampadeOcas_10kV': 'B_SET35_10kV', 'N1': 'N1'}
    assert guion._barras_renombradas(barras_map, ren) == {'B_SETPampadeOcas_10kV': 'B_SETPampadeOcas_10kV', 'N1': 'N1'}


def test_022_rf121_el_diagrama_de_la_red_renombrada_toma_su_nombre():
    """022:RF-121, 022:RF-126 — Pisco, 2026-12-07: al devolver la red a «Pisco SET 35 Pampa de Ocas», su diagrama seguía llamándose
    «Pisco SET PAMPA DE OCAS». El diagrama cuya red es la renombrada toma el nombre nuevo; el de otra red no se toca."""
    guion = _guion()
    red = _Pf('Pisco SET PAMPA DE OCAS', 'ElmNet')
    otra = _Pf('Pisco SET 33', 'ElmNet')
    dib = _Pf('Pisco SET PAMPA DE OCAS', 'IntGrfnet', pDataFolder=red)
    dib_otra = _Pf('Pisco SET 33', 'IntGrfnet', pDataFolder=otra)
    raiz = type('R', (), {'GetContents': lambda self, p, r=0: [red, otra] if p.endswith('ElmNet') else []})()
    dia = type('D', (), {'GetContents': lambda self, p, r=0: [dib, dib_otra] if p.endswith('IntGrfnet') else []})()
    ren = {'ElmNet': {'Pisco SET PAMPA DE OCAS': 'Pisco SET 35 Pampa de Ocas'}}
    avisos: list[str] = []
    hecho = guion._renombrar(raiz, ren, avisos, dia)
    assert red.loc_name == dib.loc_name == 'Pisco SET 35 Pampa de Ocas'
    assert dib_otra.loc_name == 'Pisco SET 33' and not avisos
    assert 'IntGrfnet Pisco SET 35 Pampa de Ocas' in hecho


class _Obj(_Pf):
    """Con nombre completo (el proyecto en la raíz) y lo que contiene."""

    def __init__(self, nombre, clase, padre=None, hijos=(), **kw):
        super().__init__(nombre, clase, padre, **kw)
        self.hijos = list(hijos)
        self.borrado = False
        for h in self.hijos:
            h.padre = self

    def GetFullName(self):
        return (self.padre.GetFullName() + '\\' if self.padre is not None else '') + f'{self.loc_name}.{self.clase}'

    def GetContents(self, patron='*', recursivo=0):
        clase = patron.split('.')[-1] if '.' in patron else None
        out = []
        for h in self.hijos:
            if clase is None or h.clase == clase:
                out.append(h)
            if recursivo:
                out += h.GetContents(patron, 1)
        return out

    def Delete(self):
        self.borrado = True
        self.padre.hijos.remove(self)

    def AddCopy(self, o):
        copia = _Obj(o.loc_name, o.clase, self, hijos=[_Obj(h.loc_name, h.clase, pDataObj=getattr(h, 'pDataObj', None))
                                                        for h in o.hijos], pDataFolder=getattr(o, 'pDataFolder', None))
        self.hijos.append(copia)
        return copia


def test_022_rf122_la_red_sin_diagrama_toma_el_del_archivo_con_sus_objetos():
    """022:RF-122 — Pisco, 2026-12-07: el usuario buscó PO101 por sus coordenadas y no lo halló: la red de su SET no tenía
    diagrama y su barra y su fuente no estaban dibujadas en ninguno (sus tramos, en el de la SET 33). Cada red del
    proyecto sin diagrama toma el del archivo nuevo, con su red y cada gráfico apuntando al objeto del proyecto (la barra
    renumerada, por su pareja); el gráfico de lo que el proyecto no tiene se quita. Una red con diagrama no se toca."""
    guion = _guion()
    tmp_red = _Obj('Pisco SET Pampa de Ocas', 'ElmNet', hijos=[_Obj('B_SETPampadeOcas_10kV', 'ElmTerm'),
                                                               _Obj('External Grid SET Pampa de Ocas 10kV', 'ElmXnet'),
                                                               _Obj('N_NUEVO', 'ElmTerm'), _Obj('N9', 'ElmTerm')])
    b_t, x_t, n_t, n9_t = tmp_red.hijos
    tmp_dia = _Obj('Pisco SET Pampa de Ocas', 'IntGrfnet', pDataFolder=tmp_red,
                   hijos=[_Obj('G1', 'IntGrf', pDataObj=b_t), _Obj('G2', 'IntGrf', pDataObj=x_t),
                          _Obj('G3', 'IntGrf', pDataObj=n_t), _Obj('G4', 'IntGrf', pDataObj=n9_t),
                          _Obj('T', 'IntGrf', pDataObj=None)])
    tmp = _Obj('TMP', 'IntPrj', hijos=[_Obj('Network Data', 'IntPrjfolder', hijos=[tmp_red]),
                                       _Obj('Diagrams', 'IntPrjfolder', hijos=[tmp_dia])])
    red = _Obj('Pisco SET Pampa de Ocas', 'ElmNet', hijos=[_Obj('B_SETPampadeOcas_10kV', 'ElmTerm'),
                                                           _Obj('External Grid SET Pampa de Ocas 10kV', 'ElmXnet'),
                                                           _Obj('N1', 'ElmTerm')])
    b, x, n1 = red.hijos
    otra = _Obj('Pisco SET 33', 'ElmNet')
    dia_33 = _Obj('Pisco SET 33', 'IntGrfnet', pDataFolder=otra)
    datos = _Obj('Network Data', 'IntPrjfolder', hijos=[red, otra])
    dia = _Obj('Diagrams', 'IntPrjfolder', hijos=[dia_33])
    proyecto = _Obj('PISCO', 'IntPrj', hijos=[datos, dia])
    avisos: list[str] = []
    hechos = guion._diagramas_que_faltan(proyecto, tmp, datos, dia, {'N9': 'N1'}, avisos)
    assert hechos == ['Pisco SET Pampa de Ocas']
    [nuevo] = [d for d in dia.hijos if d.loc_name == 'Pisco SET Pampa de Ocas']
    assert nuevo.pDataFolder is red
    por = {g.loc_name: g.pDataObj for g in nuevo.hijos}
    assert por == {'G1': b, 'G2': x, 'G4': n1, 'T': None}, 'el gráfico de N_NUEVO, que el proyecto no tiene, se quita'
    assert any('1 gráfico' in a for a in avisos)
    assert guion._diagramas_que_faltan(proyecto, tmp, datos, dia, {}, []) == [], 'ya tiene su diagrama'


def test_115_rf3_el_guion_busca_por_carpeta_y_nombre():
    """115:RF-3 — la clave ``carpeta\\nombre`` de la comparación se busca en el proyecto por su carpeta: la de otra
    carpeta no es la misma, aunque el nombre sí."""
    guion = _guion()
    sep = ar.SEPARADOR_CARPETA
    s1, s2 = _Pf('SET 31', 'ElmSubstat'), _Pf('SET 33', 'ElmSubstat')
    b1, b2 = _Pf('B_10kV', 'ElmTerm', s1), _Pf('B_10kV', 'ElmTerm', s2)
    unica = _Pf('N7', 'ElmTerm', _Pf('Pisco SET 31', 'ElmNet'))
    raiz = type('R', (), {'GetContents': lambda self, p, r=0: [b1, b2, unica]})()
    guion._AMBIGUOS.clear()
    indice = guion._por_nombre(raiz, 'ElmTerm')
    assert indice.get(f'SET 33{sep}B_10kV') is b2 and indice.get(f'SET 31{sep}B_10kV') is b1
    assert indice.get(f'Pisco SET 31{sep}N7') is unica
    assert indice.get(f'SET 99{sep}B_10kV') is None and f'SET 99{sep}B_10kV' not in indice
    assert indice.get(f'Otra{sep}N7') is None and f'Otra{sep}N7' not in indice and f'SET 33{sep}B_10kV' in indice
    assert not guion._AMBIGUOS, 'con su carpeta no hay nada ambiguo'


def test_115_rf4_un_alimentador_que_quedo_en_una_red_pasa_a_su_carpeta():
    """115:RF-4 — Pisco (2026-12-03): PO101 quedó dentro de la red «Pisco SET 33», ``GetObjs`` no le daba cargas y la
    calibración decía «No hay demanda que escalar». La actualización lo lleva a la carpeta de alimentadores; los que ya
    están en ella no se tocan."""
    guion = _guion()
    carpeta = _Pf('Feeders', 'IntFolder')
    red = _Pf('Pisco SET 33', 'ElmNet')
    po101, al108 = _Pf('PO101', 'ElmFeeder', red), _Pf('AL108', 'ElmFeeder', carpeta)
    movidos = []

    def mover(o):
        movidos.append(o.loc_name)
        o.padre = carpeta
        return 0

    carpeta.Move = mover
    app = type('A', (), {'GetDataFolder': lambda self, c, i=0: carpeta})()
    red_base = type('R', (), {'GetContents': lambda self, p, r=0: [po101, al108]})()
    avisos: list[str] = []
    assert guion._alimentadores_a_su_carpeta(app, red_base, avisos) == ['PO101']
    assert po101.padre is carpeta and movidos == ['PO101'] and not avisos
    assert guion._alimentadores_a_su_carpeta(app, red_base, avisos) == [], 'una segunda vez no hace nada'
    from convertersmartgrid.presentacion.web import services
    assert 'alimentadores_en_carpeta' in services.REPARACIONES_DE_LA_ACTUALIZACION


def test_022_rf110_la_etiqueta_del_alimentador_es_la_del_archivo():
    """022:RF-110 — Pisco (2026-12-03): las 88 cargas que pasaron a PO101 seguían con ``p:alimentador`` = AL108 y la
    calibración daba a AL108 −1 089 kW de pérdidas. La etiqueta pasa a la del archivo; lo que el archivo no trae, lo que
    ya está bien y las clases sin la extensión no se tocan."""
    guion = _guion()

    class Carga(_Pf):
        def GetAttribute(self, k):
            if not hasattr(self, 'etiqueta'):
                raise AttributeError(k)
            return self.etiqueta

        def SetAttribute(self, k, v):
            self.etiqueta = v

    movida, suya, del_operador = Carga('SE30983', 'ElmLod', etiqueta=['AL108']), Carga('SE1', 'ElmLod', etiqueta=['AL108']), \
        Carga('X9', 'ElmLod', etiqueta=['AL108'])
    sin_extension = Carga('TIE', 'ElmCoup')
    objetos = {'ElmLod': [movida, suya, del_operador], 'ElmCoup': [sin_extension]}
    red_base = type('R', (), {'GetContents': lambda self, p, r=0: objetos.get(p.split('.')[-1], [])})()
    duenos = {('ElmLod', 'SE30983'): {'PO101'}, ('ElmLod', 'SE1'): {'AL108'}, ('ElmCoup', 'TIE'): {'AL108'}}
    avisos: list[str] = []
    hecho = guion._etiquetas_de_alimentador(red_base, duenos, avisos)
    assert hecho == {'PO101': ['ElmLod SE30983 (era AL108)']} and not avisos
    assert movida.etiqueta == ['PO101'] and suya.etiqueta == ['AL108'] and del_operador.etiqueta == ['AL108']
    assert guion._etiquetas_de_alimentador(red_base, duenos, avisos) == {}, 'una segunda vez no hace nada'


def test_022_rf135_solo_se_recalibra_el_que_movio_sed_que_cuentan():
    """Usuario, 2026-12-12: «siempre cuando se haya hecho parche de muchos transformadores; si no hay cambios no
    debería recalibrar». Con el 1 % de su potencia instalada, como la tolerancia del cuadre."""
    tocados = {
        'F1': {'kva_sed': {'movidos': 250.0, 'total': 5000.0}},    # 5 %: se recalibra
        'F2': {'kva_sed': {'movidos': 25.0, 'total': 8000.0}},     # 0,3 %: la cabecera sigue cuadrando
        'F3': {'kva_sed': {'movidos': 0.0, 'total': 3000.0}},      # solo tramos o maniobras
        'F4': {'total': 3},                                         # sin SED en el parche
    }
    assert ar.recalibrar_por_la_red(tocados) == ['F1']
    assert ar.recalibrar_por_la_red({}) == []


def test_022_rf135_los_kva_de_sed_movidos_por_alimentador():
    viejo = {'TypTr2': {'rows_dict': [{'FID': 't1', 'strn': '0.1'}]},
             'ElmTr2': {'rows_dict': [{'loc_name': 'TR_A', 'typ_id': 't1'}, {'loc_name': 'TR_Q', 'typ_id': 't1'}]}}
    nuevo = {'TypTr2': {'rows_dict': [{'FID': 'u1', 'strn': '0.1'}, {'FID': 'u2', 'strn': '0.25'}]},
             'ElmTr2': {'rows_dict': [{'loc_name': 'TR_A', 'typ_id': 'u1'}, {'loc_name': 'TR_N', 'typ_id': 'u2'}]}}
    dif = ar.Diferencias(nuevos={'ElmTr2': ['TR_N']}, quitados={'ElmTr2': ['TR_Q']})
    de_nuevo = {('ElmTr2', 'TR_A'): {'F1'}, ('ElmTr2', 'TR_N'): {'F1'}}
    de_viejo = {('ElmTr2', 'TR_A'): {'F1'}, ('ElmTr2', 'TR_Q'): {'F1'}}
    assert ar.kva_de_sed_movidos(viejo, nuevo, dif, de_viejo, de_nuevo) == {'F1': {'movidos': 350.0, 'total': 350.0}}


def test_022_rf136_solo_una_fuente_mas_reciente_actualiza(tmp_path):
    import json
    import os

    def ejecucion(nombre, cabecera):
        carpeta = tmp_path / nombre
        (carpeta / 'originales').mkdir(parents=True)
        (carpeta / 'originales' / 'RED.txt').write_text(cabecera, encoding='latin-1')
        (carpeta / 'source_manifest.json').write_text(json.dumps({'files': [
            {'slot': 'red', 'path': 'originales/RED.txt', 'source_path': ''}]}), encoding='utf-8')
        return carpeta

    agosto = ar.fecha_de_la_fuente(ejecucion('a', '[GENERAL]\nDATE=03/08/2026 10:36:31\n'))
    octubre = ar.fecha_de_la_fuente(ejecucion('o', '[GENERAL]\nDATE=23/10/2026 09:53:20\n'))
    assert agosto and octubre and octubre > agosto
    assert ar.fuente_mas_reciente(octubre, agosto)
    assert not ar.fuente_mas_reciente(octubre, octubre)        # la misma fecha: no se hace nada
    assert not ar.fuente_mas_reciente(agosto, octubre)
    assert ar.fuente_mas_reciente(None, agosto)                # sin fecha, manda la huella
    # Una base o un paquete sin fecha propia: la del fichero original.
    original = tmp_path / 'base.mdb'
    original.write_bytes(b'x')
    os.utime(original, (1_700_000_000, 1_700_000_000))
    carpeta = tmp_path / 'm'
    carpeta.mkdir()
    (carpeta / 'source_manifest.json').write_text(json.dumps({'files': [
        {'slot': 'mdb', 'path': 'originales/base.mdb', 'source_path': str(original)}]}), encoding='utf-8')
    assert ar.fecha_de_la_fuente(carpeta) == 1_700_000_000


def _guion_actualizar():
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
    import actualizar_red_pf as guion
    return guion


def test_022_rf133_los_parches_van_en_su_variacion_con_el_nombre_del_archivo():
    """022:RF-133 — usuario, 2026-12-12: «esos nuevos parches deben ir en su nueva variación en DIgSILENT sin afectar lo que ya
    existe». Una variación por archivo, y sin nada nuevo, cambiado o renombrado no se graba ninguna."""
    from pathlib import Path

    guion = _guion_actualizar()
    assert guion.nombre_de_la_variacion({'etiqueta': 'RED_231026', 'dgs': 'x'}) == 'Red_231026'
    assert guion.nombre_de_la_variacion({'etiqueta': 'Base Jul25 1', 'dgs': 'x'}) == 'Red_Base_Jul25_1'
    assert not guion.hay_que_grabar({'nuevos': {'ElmLne': []}, 'cambiados': {}, 'renombrados': {}})
    assert guion.hay_que_grabar({'nuevos': {'ElmTr2': ['TR_SE1']}})
    assert guion.hay_que_grabar({'cambiados': {'ElmLne': {'L1': {'dline': (1, 2)}}}})
    texto = Path(guion.__file__).read_text(encoding='utf-8')
    assert "variacion_grabando(app, nombre_de_la_variacion(plan), 'actualizacion_red')" in texto
    assert "casos['sin'].Activate()" in texto, 'se graba sobre «Sin proyecto», no en la red base'


def test_022_rf133_lo_que_ya_esta_se_busca_tambien_en_la_variacion():
    guion = _guion_actualizar()

    class O:
        def __init__(self, nombre, ruta):
            self.loc_name, self._ruta = nombre, ruta

        def GetFullName(self):
            return self._ruta

        def GetParent(self):
            return None

    class Raiz:
        def __init__(self, *objs):
            self.objs = objs

        def GetContents(self, _p, _r=0):
            return list(self.objs)

    base = Raiz(O('N1', 'red\\N1'))
    variacion = Raiz(O('N2', 'var\\N2'), O('N1', 'red\\N1'))         # el mismo objeto por las dos vías no se repite
    vista = guion._vista(base, variacion, 'ElmTerm')
    assert set(vista) == {'N1', 'N2'} and not vista.repetidos
    assert set(guion._vista(base, None, 'ElmTerm')) == {'N1'}


def test_022_rf134_la_variacion_entra_en_sin_proyecto_cargas_nuevas_y_con_proyecto():
    """022:RF-134 — usuario, 2026-12-12: «esas variaciones deben entrar en los demás casos, Sin proyecto, con cargas y con proyecto,
    como actualización». El «Caso base» no la lleva; si ya está activa en un caso, no se activa otra vez."""
    guion = _guion_actualizar()
    activas: dict[str, list] = {'Sin proyecto': [], 'Cargas nuevas': [], 'Con proyecto': []}
    estado = {'caso': None}

    class Var:
        loc_name = 'Red_231026'

        def GetFullName(self):
            return 'Red_231026'

        def Activate(self):
            activas[estado['caso']].append(self)
            return 0

    class Caso:
        def __init__(self, nombre):
            self.loc_name = nombre

        def Activate(self):
            estado['caso'] = self.loc_name

    class App:
        def GetActiveNetworkVariations(self):
            return activas[estado['caso']]

    v = Var()
    activas['Con proyecto'].append(v)                                   # ya estaba: no se duplica
    hechos = guion._activar_en_los_casos(App(), v, [Caso('Sin proyecto'), Caso('Cargas nuevas'), None,
                                                    Caso('Con proyecto')], [])
    assert hechos == ['Sin proyecto', 'Cargas nuevas', 'Con proyecto']
    assert all(len(x) == 1 for x in activas.values())


def test_022_rf133_solo_se_borra_el_temporal_del_conversor():
    """022:RF-133 — usuario, 2026-12-12: «en DIgSILENT y el DGS no debe haber duplicados ni copias». El temporal en que se lee el DGS
    nuevo, si una orden cortada lo dejó, se borra; ningún proyecto del operador ni de un sistema se toca."""
    guion = _guion_actualizar()
    assert guion.es_temporal_del_conversor('TMP_ACT_20261212104500')
    for otro in ('TMP_ACT_', 'TMP_ACT_copia', '20261201-185159_CSG_TXT_SISTEMA_X', 'TMP_ACT_20261212104500(1)'):
        assert not guion.es_temporal_del_conversor(otro)


def test_118_rf68_rf69_la_cabecera_pasa_a_la_set_del_archivo_con_su_fuente(monkeypatch):
    """118:RF-68, 118:RF-69 — la cabecera en la barra de la SET del archivo, con la consigna de cada caso; la fuente antigua,
    fuera de servicio; las barras, en la red de sus tramos, y la hoja, en su red. Repetido, nada."""
    from types import SimpleNamespace as N

    guion = _guion()

    class O:
        def __init__(self, nombre, clase, padre=None, **k):
            self.loc_name, self.clase, self.padre, self.hijos = nombre, clase, padre, []
            self.__dict__.update(k)
            if padre is not None:
                padre.hijos.append(self)

        def SetAttribute(self, nombre, valor):
            setattr(self, nombre, valor)

        def GetClassName(self):
            return self.clase

        def GetParent(self):
            return self.padre

        def GetFullName(self):
            return (self.padre.GetFullName() if self.padre else '') + f'\\{self.loc_name}.{self.clase}'

        def GetContents(self, patron='*', rec=0):
            out = []
            for h in self.hijos:
                out += [h] if patron in ('*', f'*.{h.clase}') else []
                out += h.GetContents(patron, 1) if rec else []
            return out

        def Move(self, o):
            o.padre.hijos.remove(o)
            o.padre = self
            self.hijos.append(o)
            return 0

    def montar():
        raiz = O('netdat', 'IntPrjfolder')
        vieja, nueva, vecina = (O(n, 'ElmNet', raiz, pDiagram=None) for n in ('SET VIEJA', 'SET 35', 'SET 33'))
        bv, bn = O('B_VIEJA', 'ElmTerm', vieja, uknom=10.0), O('B_35', 'ElmTerm', nueva, uknom=10.0)
        xv = O('XV', 'ElmXnet', vieja, usetp=1.03, phiini=0.0, outserv=0)
        xn = O('XN', 'ElmXnet', nueva, usetp=1.0, phiini=0.0, outserv=0)
        cab, linea = O('CAB_A1', 'ElmCoup', nueva), O('L1', 'ElmLne', nueva)
        O('cv', 'StaCubic', bv, obj_id=xv)
        O('cn', 'StaCubic', bn, obj_id=xn)
        cub = O('cc', 'StaCubic', bv, obj_id=cab, obj_bus=0)
        nodo = O('N1', 'ElmTerm', vecina, uknom=10.0)
        O('c1', 'StaCubic', nodo, obj_id=linea)
        elm = O('A1', 'ElmFeeder', raiz, obj_id=cub, GetObjs=lambda _c: [nodo])
        hoja = O('SET 35', 'IntGrfnet', O('dia', 'IntFolder'), pDataFolder=nueva)
        for o, x in ((xv, 1.0), (xn, 1.0), (bv, 5.0), (bn, 5.0)):
            O(f'G_{o.loc_name}', 'IntGrf', hoja, pDataObj=o, rCenterX=x, rCenterY=x, iVis=1)
        return N(raiz=raiz, nueva=nueva, bn=bn, xv=xv, xn=xn, elm=elm, nodo=nodo, hoja=hoja, bv=bv)

    r, guardados, activo = montar(), [], []
    casos = [O(n, 'IntCase', Activate=lambda n=n: activo.append(n)) for n in ('Sin proyecto', 'Caso base')]
    etapa = {'Sin proyecto': 'la de una obra'}
    app = N(GetProjectFolder=lambda _n: N(GetContents=lambda *_a: casos), GetActiveStudyCase=lambda: next((c for c in casos if activo and c.loc_name == activo[-1]), casos[0]),
            GetRecordingStage=lambda: etapa.get(activo[-1]),
            GetActiveScenario=lambda: N(Save=lambda: guardados.append(activo[-1])) if activo[-1] != 'Caso base' else None)
    avisos = []
    monkeypatch.setattr(guion, 'casos_del_proyecto', lambda _a: {'base': casos[1], 'sin': casos[0]})
    todo = guion.cabecera_como_en_el_archivo(app, r.hoja.padre, r.raiz, {'A1': 'B_35', 'OTRO': 'B_35'}, avisos)
    hecho = todo['cabeceras_a_su_set']
    assert todo['barras_a_su_red'] == {'A1': 1} and todo['hojas_a_sus_redes'] == ['SET 35']
    assert activo[-1] == 'Sin proyecto' and todo['simbolos_ocultos'] == 2
    assert {g.loc_name for g in r.hoja.hijos if not g.iVis} == {'G_XV', 'G_B_VIEJA'}
    assert hecho == {'A1': {'de': 'B_VIEJA', 'a': 'B_35', 'fuente': 'XN', 'fuente_fuera': True}} and not avisos
    assert r.elm.obj_id.GetParent() is r.bn and (r.xn.usetp, r.xn.outserv, r.xv.outserv) == (1.03, 0, 1)
    # Lo que el caso hereda de la red base no se escribe otra vez: iría a la etapa de la obra que esté grabando.
    assert guardados == []
    assert guion.cabeceras_a_su_set(app, r.raiz, {'A1': 'B_35'}, avisos) == {}
    assert r.nodo.padre is r.nueva
    assert guion.barras_con_sus_tramos(app, r.raiz, 'A1') == []
    assert r.nueva.pDiagram is r.hoja
    assert guion.hojas_a_sus_redes(r.hoja.padre, r.raiz) == []
    otra = montar()
    otra.bn.uknom = 22.9
    assert guion.cabeceras_a_su_set(app, otra.raiz, {'A1': 'B_35'}, avisos) == {} and 'A1' in avisos[0]
    assert otra.elm.obj_id.GetParent() is otra.bv
    etapa['Caso base'] = 'una etapa'
    quieta = montar()
    assert guion.cabecera_como_en_el_archivo(app, quieta.hoja.padre, quieta.raiz, {'A1': 'B_35'}, avisos) == {}
    assert quieta.elm.obj_id.GetParent() is quieta.bv and 'grabando' in avisos[-1]
