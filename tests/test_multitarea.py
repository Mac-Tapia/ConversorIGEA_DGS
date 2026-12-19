"""118:RF-93 a RF-103 — el modelo profundo de varias tareas con metaaprendizaje, con redes sorteadas y sin nombres reales."""
from __future__ import annotations

import json

import numpy as np
import pytest

pytest.importorskip('torch')

from convertersmartgrid.adaptadores.digital_twin import multitarea as mt                     # noqa: E402
from convertersmartgrid.adaptadores.digital_twin import multitarea_datos as datos            # noqa: E402

S = mt.S_BASE


def tarea(semilla: int, sistema: str = 's0', empresa: str = 'e0', *, seds: int = 14, medidas: int = 10, uso=None, sin_energia: bool = True) -> mt.Tarea:
    """Un alimentador radial sorteado. ``uso(kva)`` es la carga real de cada SED en p.u. de sus kVA."""
    rng = np.random.default_rng(semilla)
    n = seds + 1
    padre = np.array([rng.integers(max(0, i - 3), i) for i in range(1, n)])
    hijo = np.arange(1, n)
    a = np.concatenate([np.stack([padre, hijo]), np.stack([hijo, padre])], axis=1)
    z = np.tile((rng.uniform(0.2, 1.0, seds) * (1 + 0.8j)) * 0.4 / S, 2)
    kva = np.zeros(n)
    kva[1:] = rng.choice([25.0, 100.0, 400.0], seds)
    u = np.zeros(n)
    u[1:] = np.vectorize(uso or (lambda k: 0.4))(kva[1:])
    s = (u * kva / 1000.0 / S) * (1 + 0.3j)
    medida = np.zeros(n, dtype=bool)
    medida[rng.permutation(np.arange(1, n))[:medidas]] = True
    fuente = np.arange(n) == 0
    x = np.stack([np.full(n, 1.0), np.zeros(n), np.zeros(n), fuente.astype(float), np.ones(n)], axis=1)
    t = mt.Tarea(id=mt._huella(semilla), sistema=sistema, empresa=empresa, x=x, aristas=a, z=z, inom=np.full(2 * seds, 2.0 / S),
                 ru=np.ones(2 * seds), rw=np.ones(2 * seds), s_carga=s, s_shunt=np.zeros(n, dtype=complex), fuente=fuente,
                 alimentado=np.ones(n, dtype=bool), v=np.ones(n), mascara=np.ones(n, dtype=bool), kva=kva, medida=medida, 
                 cliente=np.zeros(n, dtype=bool), kwh=np.zeros(n) if sin_energia else 200.0 * u * kva, usuarios=np.full(n, 5.0),
                 carga_tramo=np.zeros(2 * seds), perdidas=1.0, huella=mt._huella(semilla, 'h'))
    t.v, _th, t.carga_tramo, t.perdidas, ok = mt.flujo_de(t, s)
    assert ok
    return t


def informe(**cambia):
    return {'feeder': 'F1', 'project': 'P', 'cuadrado': True, 'validacion_posterior_nativa': {'correcta': True}, 'sed': [],
            **cambia}


CHICA = dict(ocultas=16, pasos=2, contexto=4, pasos_internos=2)


@pytest.mark.parametrize('cambia', [{'cuadrado': False}, {'cancelado': True}, {'validacion_posterior_nativa': None},
                                    {'validacion_posterior_nativa': {'correcta': False, 'status': 'NO_CONVERGE'}}])
def test_una_calibracion_que_no_vale_no_es_tarea(cambia):
    """118:RF-93, RF-94 — solo enseña lo calibrado y confirmado en DIgSILENT."""
    assert mt.por_que_no_es_tarea(informe()) is None
    assert mt.por_que_no_es_tarea(informe(**cambia))


def test_solo_vale_la_lectura_con_las_cargas_de_su_calibracion():
    """118:RF-94 — la lectura de «Cargas nuevas», con su porcentaje, no enseña lo medido."""
    i = informe(sed=[{'sed': f'S{k}', 'kw': 100.0 + k} for k in range(10)])
    kw = {f'S{k}': 100.0 + k for k in range(10)}
    assert datos.lleva_la_calibracion(kw, i)
    assert not datos.lleva_la_calibracion({k: 1.1 * v for k, v in kw.items()}, i)


def test_el_codigo_del_alimentador_sale_de_su_interruptor():
    """118:RF-93 — la subred nombra el alimentador por su interruptor y la calibración por su código."""
    assert datos.codigo_de('ElmCoup:Red.IntPrjfolder\\\\SET 1.ElmNet\\\\CAB_F1.ElmCoup') == 'F1' == datos.codigo_de('F1')


def test_los_proyectos_que_comparten_alimentadores_son_un_solo_sistema():
    """118:RF-97 — la copia de un sistema con otro nombre no puede quedar al otro lado del examen."""
    s = datos.sistemas([('P1', 'A1'), ('P1', 'A2'), ('P2', 'B1'), ('COPIA(1)', 'A2'), ('COPIA(1)', 'A9'), ('SOLO', 'A9')])
    assert s['P1'] == s['COPIA(1)'] == s['SOLO'] != s['P2']


def test_sin_entrenar_es_lo_que_hay_en_uso_y_la_demanda_suma_la_cabecera():
    """118:RF-95 — las cuatro magnitudes, y de partida son el reparto por kVA y su flujo."""
    t = tarea(1)
    torch = mt.torch_ml()
    cfg = mt.Configuracion(**CHICA)
    w = mt.vista(t, mt.partir(t, np.random.default_rng(0)))
    d = mt.tensores(t, w)
    red = mt.crear_red(cfg)
    sal, ref = mt.salidas(red, t, w, d, torch.zeros(1, cfg.contexto)), mt.referencia(d)
    assert set(sal) == set(mt.MAGNITUDES)
    for k in mt.MAGNITUDES:
        assert torch.allclose(sal[k], ref[k], atol=1e-6)
    torch.nn.init.normal_(red.sed[-1].weight)                       # y con cualquier peso sigue sumando lo mismo
    assert float(red.demanda(d, torch.zeros(1, cfg.contexto))[0].detach().sum()) == pytest.approx(
        float(t.s_carga.real[w.ocultas].sum()), rel=1e-5)


def test_la_adaptacion_usa_solo_lo_conocido_y_dice_cuanto():
    """118:RF-96 — el contexto no cambia si cambia la carga de una SED escondida, y sin mediciones bastantes no adapta."""
    t = tarea(2, uso=lambda k: 0.1 if k < 50 else 0.7)
    torch = mt.torch_ml()
    cfg = mt.Configuracion(**CHICA)
    torch.manual_seed(0)
    red = mt.crear_red(cfg)
    torch.nn.init.normal_(red.sed[-1].weight, std=0.1)
    esc = mt.partir(t, np.random.default_rng(3), 0.4)
    ctx, n = mt.adaptar(red, t, t.medida & ~esc, cfg, np.random.default_rng(0), {'demanda': 0.1})
    assert n == int((t.medida & ~esc).sum()) and float(ctx.detach().abs().sum()) > 0
    i, j = np.flatnonzero(esc)[:2]
    t.s_carga[[i, j]] += np.array([-1, 1]) * 0.01 / S               # el mismo total en otras dos SED escondidas
    otro, _n = mt.adaptar(red, t, t.medida & ~esc, cfg, np.random.default_rng(0), {'demanda': 0.1})
    assert torch.allclose(ctx, otro, atol=1e-6)
    pocas = np.zeros(len(t.medida), dtype=bool)
    pocas[np.flatnonzero(t.medida)[:3]] = True
    assert mt.adaptar(red, t, pocas, cfg, np.random.default_rng(0), {'demanda': 0.1})[1] == 0


def test_aprende_la_regla_comun_y_la_lleva_a_un_sistema_apartado():
    """118:RF-97, RF-98, RF-99 — con una regla común de uso por tamaño, mejora al reparto por kVA en cada sistema apartado."""
    ts = [tarea(100 + k, f's{k % 2}', uso=lambda k: 0.15 if k < 50 else (0.4 if k < 200 else 0.7)) for k in range(16)]
    ex = mt.examinar(ts, mt.Configuracion(epocas=12, lr=5e-3, **CHICA))
    assert sorted(ex['grupos']) == ['s0', 's1'] and ex['decision']['se_usa']
    for g in ex['grupos'].values():
        assert g['magnitudes']['demanda']['razon'] < 0.6 and g['segundos'] > 0
        assert {'modelo', 'referencia', 'n', 'razon'} <= set(g['magnitudes']['tension'])


def test_la_energia_de_cada_sed_entra_en_lo_que_ve_el_modelo(tmp_path):
    """118:RF-95 — con la energía, el reparto que le toca a cada SED escondida es el suyo y no el de sus kVA."""
    t = tarea(5, uso=lambda k: 0.1 if k < 50 else 0.7, sin_energia=False)
    w = mt.vista(t, mt.partir(t, np.random.default_rng(1)))
    x, _e = mt._entradas(t, w)
    real = t.s_carga.real[w.ocultas] / (t.kva[w.ocultas] / 1000 / S)
    assert x[w.ocultas, 15] == pytest.approx(real, rel=1e-6) and not x[~w.ocultas, 15].any()
    (tmp_path / 'c.txt').write_text('[CUSTOMER LOADS]\nFORMAT_CUSTOMERLOADS=SectionID,DeviceNumber,KWH,NumberOfCustomer\n'
                                    'S1,DEV_1_2_SED9,100.5,3\nS1,DEV_1_2_SED9,10,1\n', encoding='utf-8')
    assert datos.energia_de_txt(tmp_path / 'c.txt') == {'SED9': (110.5, 4.0)}


def test_el_examen_no_toma_por_verdad_el_reparto_de_la_calibracion():
    """118:RF-98 — una SED sin medición no se esconde ni se da por sabida: su carga es un reparto por kVA, no un dato."""
    t = tarea(5)
    sin = (t.kva > 0) & ~t.medida & ~t.cliente
    escondidas = mt.partir(t, np.random.default_rng(1))
    w = mt.vista(t, escondidas)
    assert sin.any() and np.array_equal(w.ocultas, escondidas) and not mt.sabidas(t, w)[sin].any()
    assert not mt._entradas(t, w)[0][sin, 5].any()                      # ni su carga entra como si fuera medida
    assert np.array_equal(mt.vista(t).ocultas, sin)                     # al usarlo, son justo las que se estiman


def test_el_ensayo_entre_alimentadores_no_autoriza_el_uso(monkeypatch):
    """118:RF-99 — solo autoriza el examen con un sistema entero apartado."""
    monkeypatch.setattr(mt, 'decidir', lambda g: {'se_usa': True, 'motivos': [], 'razon_media': 0.5})
    ex = mt.examinar([tarea(k) for k in range(5)], mt.Configuracion(epocas=1, **CHICA), por='alimentador')
    assert len(ex['grupos']) == mt.PARTES and not ex['decision']['se_usa'] and ex['decision']['motivos']


def test_el_examen_no_entrena_con_el_sistema_apartado(monkeypatch):
    """118:RF-97, 118:RF-103 — ni el sistema ni la empresa apartados entran, tampoco su misma red leída en otro proyecto."""
    ts = [tarea(k, f's{k % 2}', f'e{k % 2}') for k in range(4)]
    ts[1].huella = ts[0].huella
    vistos = []
    real = mt.entrenar
    monkeypatch.setattr(mt, 'entrenar', lambda t, cfg, **k: vistos.append(t) or real(t, cfg, **k))
    for por in ('sistema', 'empresa'):
        vistos.clear()
        mt.examinar(ts, mt.Configuracion(epocas=1, **CHICA), por=por)
        for g, dentro in zip(sorted({getattr(t, por) for t in ts}), vistos, strict=True):
            assert dentro and all(getattr(t, por) != g for t in dentro)
            assert not {t.huella for t in dentro} & {t.huella for t in ts if getattr(t, por) == g}
    with pytest.raises(mt.SinTareas):
        mt.examinar(ts[:1], por='empresa')


def grupo(razon):
    return {'razon_media': razon, 'magnitudes': {'demanda': {}}}


def test_se_usa_solo_si_mejora_un_diez_por_ciento_sin_empeorar_ningun_sistema():
    """118:RF-99"""
    assert mt.decidir({'a': grupo(0.8), 'b': grupo(0.9)})['se_usa']
    for malo in ({'a': grupo(0.95), 'b': grupo(0.94)}, {'a': grupo(0.5), 'b': grupo(1.02)}, {'a': grupo(0.5)},
                 {'a': grupo(0.5), 'b': {'razon_media': 0.5, 'magnitudes': {}}}, {'a': grupo(0.5), 'b': grupo(None)}):
        d = mt.decidir(malo)
        assert not d['se_usa'] and d['motivos']


def test_lo_que_predice_es_una_propuesta_y_fuera_de_lo_aprendido_decide_la_fisica():
    """118:RF-100, 118:RF-101"""
    ts = [tarea(k) for k in range(3)]
    m = mt.entrenar(ts, mt.Configuracion(epocas=1, **CHICA))
    p = mt.predecir(m, ts[0])
    assert p['confirmar_en_digsilent'] and p['calculo'] == 'modelo' and p['mediciones_usadas'] == 10
    lejos = tarea(50)
    lejos.x[:, 0] = 3.0                                             # otra tensión que la red no vio nunca
    p = mt.predecir(m, lejos)
    assert p['calculo'] == 'fisica' and p['motivo'] and p['mediciones_usadas'] == 0
    w = mt.vista(lejos)
    assert p['tension'] == pytest.approx(w.v, abs=1e-6)


def test_la_version_guarda_tareas_huellas_y_examen_sin_nombres(tmp_path):
    """118:RF-99, RF-102 — y la que no pasó su examen solo se abre en sombra."""
    ts = [tarea(k, f's{k}') for k in range(2)]
    mt.guardar_tareas(ts, tmp_path / 'd')
    leidas = mt.leer_tareas(tmp_path / 'd')
    assert [t.id for t in leidas] == [t.id for t in ts] and np.array_equal(leidas[1].s_carga, ts[1].s_carga)
    m = mt.entrenar(leidas, mt.Configuracion(epocas=1, **CHICA))
    ex = {'decision': mt.decidir({'a': grupo(1.2), 'b': grupo(0.9)})}
    mt.guardar(m, ex, tmp_path / 'v1')
    guardado = json.loads((tmp_path / 'v1' / 'modelo.json').read_text(encoding='utf-8'))
    assert {tuple(x) for x in guardado['meta']['tareas']} == {(t.id, t.huella) for t in ts} and guardado['examen'] == ex
    with pytest.raises(ValueError, match='no pasó su examen'):
        mt.cargar(tmp_path / 'v1')
    otra = mt.cargar(tmp_path / 'v1', en_sombra=True)
    assert mt.predecir(otra, ts[0])['demanda_kw'] == pytest.approx(mt.predecir(m, ts[0])['demanda_kw'], rel=1e-5)
    (tmp_path / 'd' / 'tareas.npz').write_bytes(b'otra cosa')
    with pytest.raises(ValueError, match='manifiesto'):
        mt.leer_tareas(tmp_path / 'd')


def test_los_datos_no_llevan_el_nombre_del_alimentador_ni_de_la_empresa(tmp_path):
    """118:RF-102"""
    from types import SimpleNamespace
    b = tarea(7)
    m = SimpleNamespace(**{a: getattr(b, a) for a in ('x', 'aristas', 'z', 'inom', 'ru', 'rw', 's_carga', 's_shunt', 'fuente',
                                                      'alimentado', 'v', 'mascara')},
                        ids=[f'n{i}' for i in range(len(b.kva))], ramas=['r'] * b.aristas.shape[1])
    nombres = {f'n{i}': f'SEDSECRETA{i}_BT' for i in range(1, len(b.kva))}
    i = informe(feeder='ALIMSECRETO', project='PROYSECRETO',
                sed=[{'sed': f'SEDSECRETA{k}', 'kva': 100, 'origen': 'cliente' if k % 2 else 'escala', 'medida': k % 4 == 1,
                      'clientes': k % 4 == 3} for k in range(1, 15)],
                perdidas={'kw': 12.0})
    b.s_carga[1] = 1e-11                                            # el cero que se escribe en DIgSILENT
    t = mt.tarea_de(m, i, nombres, {}, sistema='SISTSECRETO',
                    sal='x', empresa='EMPSECRETA')
    assert int(t.medida.sum()) == 3 and int(t.cliente.sum()) == 3 and int((t.kva > 0).sum()) == 13 and t.perdidas == pytest.approx(12 / 1000 / S)
    mt.guardar_tareas([t], tmp_path)
    with np.load(tmp_path / 'tareas.npz') as z:
        claves = ' '.join(z.files)
    i['sed'][4] |= {'kva': 1, 'medida': True}                       # SED 5: 1 kVA, muy por debajo de lo que consume
    i['sed'][8] |= {'medida': False}                                # SED 9: puesta a mano
    t = mt.tarea_de(m, i, nombres, {}, sistema='S', sal='x')
    assert int(t.medida.sum()) == 1 and not t.cliente[[5, 9]].any()
    assert 'SECRET' not in (tmp_path / 'manifiesto.json').read_text(encoding='utf-8') + claves


def test_el_candidato_de_colab_se_vuelve_a_examinar_aqui_con_sus_modelos(tmp_path, monkeypatch):
    """118:RF-106, 118:RF-107 — la orden de Colab y la puerta local, por el camino de los guiones; la decisión sale de medir
    otra vez, no del ``modelo.json`` que trae, y un modelo que vio el grupo de su examen tumba la versión."""
    import importlib.util
    from pathlib import Path
    ruta = Path(__file__).resolve().parents[1] / 'tools' / 'multitarea.py'
    esp = importlib.util.spec_from_file_location('guion_multitarea', ruta)
    guion = importlib.util.module_from_spec(esp)
    esp.loader.exec_module(guion)
    datos, cand, puerta = tmp_path / 'datos', tmp_path / 'cand', tmp_path / 'puerta.json'
    mt.guardar_tareas([tarea(k, f's{k % 2}') for k in range(4)], datos)
    chica = [x for k, v in CHICA.items() for x in (f'--{k}', str(v)) if k in ('ocultas', 'pasos', 'contexto')]
    assert guion.main(['colab', '--datos', str(datos), '--salida', str(cand), '--semilla', '11', '--epocas', '1', *chica]) == 0
    resumen = json.loads((cand / 'resumen.json').read_text(encoding='utf-8'))
    assert set(resumen['examen']) == {'s0', 's1'} and resumen['ensayo'] and resumen['configuracion']['semilla'] == 11

    d = json.loads((cand / 'modelo' / 'modelo.json').read_text(encoding='utf-8'))
    d['se_usa'], d['examen']['decision'] = True, {'se_usa': True, 'motivos': []}        # lo que dice el candidato no decide
    (cand / 'modelo' / 'modelo.json').write_text(json.dumps(d), encoding='utf-8')
    orden = ['comprobar', '--candidato', str(cand), '--datos', str(datos), '--salida', str(puerta)]
    assert guion.main(orden) == 0
    r = json.loads(puerta.read_text(encoding='utf-8'))
    assert r['decision'] == resumen['decision'] and not r['decision']['se_usa'] and not r['ensayo']['decision']['se_usa']
    for g, x in resumen['examen'].items():
        assert r['examen']['grupos'][g]['razon_media'] == pytest.approx(x['razon_media'], rel=1e-4)

    f = cand / 'examen_sistema' / 'apartado_0' / 'modelo.json'
    d = json.loads(f.read_text(encoding='utf-8'))
    d['meta']['tareas'].append([tarea(0).id, 'otra'])
    f.write_text(json.dumps(d), encoding='utf-8')
    assert guion.main(orden) == 2 and 'entrenó con' in json.loads(puerta.read_text(encoding='utf-8'))['error']


def test_el_paquete_de_colab_sale_del_ultimo_conjunto_y_cuenta_sus_calibraciones(tmp_path, monkeypatch):
    """118:RF-102, RF-106 — sin conjunto, la web dice qué falta; con él, sale entero y sin la sal de sus huellas."""
    from types import SimpleNamespace

    from convertersmartgrid.aplicacion import entrenamiento_remoto as er
    from convertersmartgrid.presentacion.web import entrenar_colab as ec
    from convertersmartgrid.presentacion.web import services
    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    fila = {'dataset': '', 'falta': None}
    ec._fila_nueva('multitarea_red', fila)
    assert fila['falta'] and services._tareas_multitarea_desde(None) == (0, 0)
    conjunto = tmp_path / 'gemelo' / 'multitarea' / 'a'
    mt.guardar_tareas([tarea(k, f's{k % 2}') for k in range(4)], conjunto)
    (conjunto.parent / 'a.sal').write_text('secreta', encoding='ascii')
    ec._fila_nueva('multitarea_red', fila)
    assert fila['falta'] is None and fila['dataset'].startswith('4 ')
    assert services._tareas_multitarea_desde(None) == (4, 0)
    assert services._tareas_multitarea_desde('2099-01-01T00:00:00') == (0, 4)
    datos, _ = ec._dataset_nuevo(None, SimpleNamespace(log=lambda _m: None), 'multitarea_red', tmp_path)
    m = er.preparar_paquete(datos, familia='multitarea_red', revision='a' * 40, destino=tmp_path / 'paquetes', repositorio='d/r')
    assert {f['ruta'] for f in m['ficheros']} == {'manifiesto.json', 'tareas.npz'}
    paquete = next((tmp_path / 'paquetes').glob('multitarea_red_*'))
    assert len(mt.leer_tareas(paquete / 'datos')) == 4 and er.verificar_paquete(paquete)


def _version(tmp_path, monkeypatch, *, se_usa: bool = False):
    """Una versión pequeña, instalada como la deja el examen de este equipo."""
    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    ts = [tarea(k) for k in range(3)]
    for t in ts:
        t.usuarios[0] = 0.0                                             # la cabecera no es una SED: no tiene clientes
    m = mt.entrenar(ts, mt.Configuracion(epocas=1, **CHICA))
    mt.guardar(m, {'decision': {'se_usa': True, 'motivos': []}}, tmp_path / 'cand' / 'modelo')
    return datos.instalar_version(tmp_path / 'cand' / 'modelo', {'se_usa': se_usa, 'motivos': [] if se_usa else ['x']})


def _calibrado(monkeypatch, b, *, feeder='F1'):
    """La lectura del gemelo y el informe de calibración de una red sorteada: 10 SED medidas y 4 repartidas."""
    from types import SimpleNamespace

    n = len(b.kva)
    m = SimpleNamespace(**{a: getattr(b, a) for a in ('x', 'aristas', 'z', 'inom', 'ru', 'rw', 's_carga', 's_shunt', 'fuente',
                                                      'alimentado', 'v', 'mascara')},
                        ids=[f'n{i}' for i in range(n)], ramas=['r'] * b.aristas.shape[1], alimentador=f'CAB_{feeder}.ElmCoup')
    monkeypatch.setattr(datos, 'muestras_por_alimentador', lambda *a, **k: ([m], {}))
    kw = b.s_carga.real * S * 1000.0
    inf = informe(feeder=feeder, sed=[
        {'sed': f'SE{i}', 'kva': float(b.kva[i]), 'origen': 'cliente' if b.medida[i] else 'escala',
         'avisos': ['demanda medida de la SED'] if b.medida[i] else [], 'despues': {'kw': float(kw[i])}}
        for i in range(1, n)])
    lectura = {'project': 'P', 'flujo_converge': True, 'flujo': {}, 'topologia': {
        'grafo': {'nodos': {}}, 'barras': {f'n{i}': {'nombre': f'SE{i}_BT'} for i in range(n)}}}
    return lectura, inf


def test_la_propuesta_dice_cuantas_mediciones_uso_y_no_se_escribe(tmp_path, monkeypatch):
    """118:RF-96, RF-100, 118:RF-101 — la demanda de las SED sin medición, con las mediciones que usó; en sombra mientras no
    pase su examen aquí, diga lo que diga la versión; una red que no conoce va con la física, y se dice."""
    destino = _version(tmp_path, monkeypatch)
    ruta, aprobada = datos.version_instalada()
    assert ruta == destino and not aprobada, 'decide el examen de este equipo, no el que trae la versión'
    b = tarea(0)
    lectura, inf = _calibrado(monkeypatch, b)
    modelo = mt.cargar(ruta, en_sombra=True)
    energia = {f'SE{i}': (0.0, 5.0) for i in range(1, 15)}
    p = datos.proponer(lectura, [inf], modelo, aprobado=False, energia=energia)['F1']
    assert p['mediciones_usadas'] == 10 and p['calculo'] == 'modelo' and p['en_sombra'] and p['confirmar_en_digsilent']
    assert {x['sed'] for x in p['sed']} == {f'SE{i}' for i in range(1, 15) if not b.medida[i]}
    assert sum(x['kw_calibracion'] for x in p['sed']) == pytest.approx(
        float(b.s_carga.real[(b.kva > 0) & ~b.medida].sum()) * S * 1000.0, abs=0.05)
    assert '10 SED medidas' in datos.frase_de_propuesta('F1', p) and 'En sombra' in datos.frase_de_propuesta('F1', p)

    b.x[:, 0] = 3.0                                                    # una tensión que la red no vio nunca
    lejos = datos.proponer(lectura, [inf], modelo, aprobado=True, energia=energia)['F1']
    assert lejos['calculo'] == 'fisica' and lejos['mediciones_usadas'] == 0 and 'cálculo físico' in \
        datos.frase_de_propuesta('F1', lejos)
    assert datos.proponer(lectura, [{**inf, 'cuadrado': False}], modelo, aprobado=True)['F1'] == {'sin_propuesta': 'no cuadra'}
    otras = {**inf, 'sed': [{**s, 'despues': {'kw': 2 * s['despues']['kw'] + 10}} for s in inf['sed']]}
    assert 'otras cargas' in datos.proponer(lectura, [otras], modelo, aprobado=True)['F1']['sin_propuesta']


def test_la_calibracion_de_la_web_trae_la_propuesta_en_su_informe(tmp_path, monkeypatch):
    """118:RF-96, RF-100 — tras calibrar, el informe en disco y el del trabajo llevan la propuesta; sin versión instalada la
    calibración queda exactamente igual, y un fallo del modelo se dice y no la tumba."""
    import os
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    b = tarea(0)
    lectura, inf = _calibrado(monkeypatch, b)
    salida = tmp_path / 'salida'
    salida.mkdir()
    report = salida / 'ajuste_cabecera_aplicacion_x.json'
    report.write_text(json.dumps(inf), encoding='utf-8')
    ruta = salida / 'gemelo_lectura_x.json'
    ruta.write_text(json.dumps({**lectura, 'relleno': ' ' * datos.LECTURA_MINIMA}), encoding='utf-8')
    os.utime(report, (1000, 1000))
    textos: list[str] = []
    cargas = tmp_path / 'cargas.txt'
    cargas.write_text('', encoding='utf-8')
    monkeypatch.setattr(datos, 'energia_de_txt', lambda ruta: {f'SE{i}': (0.0, 5.0) for i in range(1, 15)})
    ws = SimpleNamespace(out_dir=salida, input_path=lambda ranura: str(cargas) if ranura == 'loads' else '')
    ctx = SimpleNamespace(log=textos.append)

    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'vacio'))
    informes = [json.loads(json.dumps(inf))]
    services._propuesta_multitarea(ws, ctx, informes, [report])
    assert textos == [] and 'propuesta_multitarea' not in informes[0] and report.stat().st_mtime == 1000

    version = _version(tmp_path, monkeypatch, se_usa=True)
    services._propuesta_multitarea(ws, ctx, informes, [report])
    guardada = json.loads(report.read_text(encoding='utf-8'))
    assert guardada['propuesta_multitarea'] == informes[0]['propuesta_multitarea']
    assert guardada['propuesta_multitarea']['mediciones_usadas'] == 10 and not guardada['propuesta_multitarea']['en_sombra']
    assert guardada['propuesta_multitarea']['version'] == version.name and guardada['sed'] == inf['sed']
    assert any('no se escribe sin confirmarla' in t for t in textos)

    textos.clear()
    os.utime(report, (1000, 1000))                                      # otra calibración, anterior a su lectura
    monkeypatch.setattr(datos, 'proponer', lambda *a, **k: 1 / 0)
    services._propuesta_multitarea(ws, ctx, [json.loads(json.dumps(inf))], [report])
    assert len(textos) == 1 and 'ZeroDivisionError' in textos[0]
