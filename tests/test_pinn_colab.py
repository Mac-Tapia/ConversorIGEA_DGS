"""El oráculo PINN del gemelo entrena en Colab y se examina aquí, con las puertas de siempre.

Spec 113: 113:RF-58, 113:RF-59, 113:RF-60 y 113:RF-61; spec 045: 045:RF-19. El 2026-11-28 el usuario ordenó que «todo
lo referido al entrenamiento será cerrado con entrenamiento con Colab» y que «el entrenamiento tiene que ser uno solo
completo». Sin GPU: el ajuste de los miembros es un doble, porque aquí se prueba qué sale del equipo, qué ve Colab y qué
decide la puerta local; que la red aprenda lo prueba ``test_digital_twin_oraculo`` en CUDA. Con nombres sintéticos.
"""
from __future__ import annotations

import copy
import json
import random

import numpy as np
import pytest

torch = pytest.importorskip('torch')

from apoyo import cargar_herramienta, contrato_fisico
from test_calibracion_independiente import _conjunto, _Doble
from test_digital_twin_episode import _payload

from convertersmartgrid.adaptadores.digital_twin import oraculo as orc
from convertersmartgrid.adaptadores.digital_twin.buffer import BuferEpisodios
from convertersmartgrid.aplicacion import entrenamiento_remoto as er
from convertersmartgrid.dominio.digital_twin.episode import leer_episodio

REV = 'c' * 40
#: Lo que nunca puede salir: la estructura del proyecto, el alimentador, un cliente y el nombre del proyecto.
NOMBRES = ('ALIMFALSO', 'CLIENTEFALSO', 'PROYECTOFALSO', 'ElmNet')


def _red(rnd: random.Random, r: int, n: int) -> dict:
    """Una red radial con los nombres que da DIgSILENT: rutas de objeto con la red, el alimentador y un cliente."""
    nombre = [f'ElmTerm:Red\\ALIMFALSO{r}.ElmNet\\B{i}_CLIENTEFALSO.ElmTerm' for i in range(n)]
    nodos = {nombre[i]: {'kv': 10.0, 'p_mw': 0.0 if i == 0 else rnd.uniform(0.05, 0.25),
                         'q_mvar': 0.0 if i == 0 else rnd.uniform(0.01, 0.08), 'fuente': i == 0,
                         'v_pu': 1.0 if i == 0 else None} for i in range(n)}
    ramas = [{'id': f'ElmLne:Red\\ALIMFALSO{r}.ElmNet\\L{i}.ElmLne', 'desde': nombre[rnd.randrange(max(0, i - 3), i)],
              'hasta': nombre[i], 'cerrada': True, 'r_ohm': rnd.uniform(0.2, 0.8), 'x_ohm': rnd.uniform(0.2, 0.6),
              'inom_ka': 0.2} for i in range(1, n)]
    return {'version': orc.VERSION_GRAFO, **contrato_fisico(), 'nodos': nodos, 'ramas': ramas}


def _bufer(raiz, semilla: int = 5) -> BuferEpisodios:
    """Cuatro redes con escenarios de demanda, cada uno su familia: hay entrenamiento, validación, calibración y prueba."""
    rnd = random.Random(semilla)
    bufer = BuferEpisodios(raiz)
    for r, n in enumerate((6, 8, 9, 11)):
        base = _red(rnd, r, n)
        for k in range(18):
            g = copy.deepcopy(base)
            factor = rnd.uniform(0.7, 1.3)
            for nodo in g['nodos'].values():
                nodo['p_mw'] *= factor
                nodo['q_mvar'] *= factor
            p = _payload(clase='counterfactual')
            p['nativo'].update(project='PROYECTOFALSO', feeders=[f'ALIMFALSO{r}'])
            p['accion']['escenario'] = {'factor_carga': factor, 'tramos_abiertos': [f'T{r}_{k}']}
            p['topologia'] = {'grafo': g}
            pred = orc.ModeloRadial().predecir(g)
            p['flujo']['tensiones'] = {'unidad': 'p.u.', 'valores': dict(zip(pred['ids'], map(float, pred['v']),
                                                                            strict=True))}
            bufer.guardar(leer_episodio(p))
    return bufer


@pytest.fixture
def almacen_temporal(tmp_path, monkeypatch):
    """La sal de los seudónimos y el registro de modelos en temporales: nada del equipo se toca."""
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    return tmp_path


def test_la_pinn_sale_a_colab_sin_prueba_y_con_seudonimos(almacen_temporal):
    """113:RF-59 — del búfer salen solo entrenamiento, validación y calibración, con cada ruta de objeto de sus grafos y
    sus tensiones cambiada por un seudónimo estable y la familia también; la prueba y el proyecto se quedan aquí, y el
    paquete se arma y se verifica como el de cualquier familia."""
    digital_twin_entrenar = cargar_herramienta('digital_twin_entrenar.py')
    tmp = almacen_temporal
    bufer = _bufer(tmp / 'gemelo')
    destino, informe = tmp / 'local' / 'para_colab', tmp / 'local' / 'preparar.json'
    assert digital_twin_entrenar.main(['--preparar-colab', str(destino), '--output-json', str(informe),
                                       '--raiz', str(bufer.raiz)]) == 0
    hecho = json.loads(informe.read_text(encoding='utf-8'))
    assert hecho['preparado'] is True and hecho['prueba_en_el_equipo'] >= orc.MIN_EPISODIOS_PRUEBA
    assert sorted(p.name for p in destino.iterdir()) == ['calibracion.jsonl', 'cfg.json', 'entrenamiento.jsonl',
                                                         'validacion.jsonl']
    ids_prueba = set(hecho['particiones_ids']['prueba'])
    for parte in orc.PARTICIONES_COLAB:
        texto = (destino / f'{parte}.jsonl').read_text(encoding='utf-8')
        for nombre in NOMBRES:
            assert nombre not in texto, (parte, nombre)
        filas = [json.loads(x) for x in texto.splitlines() if x.strip()]
        assert [f['id'] for f in filas] == hecho['particiones_ids'][parte]
        assert not {f['id'] for f in filas} & ids_prueba
        for f in filas:
            assert set(f['grafo']['nodos']) == set(f['tensiones']), 'la misma barra, el mismo seudónimo'
            assert all(k.startswith('ElmTerm:') for k in f['grafo']['nodos'])
    # La misma red da la misma muestra, salvo los nombres: misma topología y mismos valores eléctricos.
    fila = json.loads((destino / 'entrenamiento.jsonl').read_text(encoding='utf-8').splitlines()[0])
    original = bufer.leer(fila['id'])
    m_sale, m_aqui = orc.muestra(fila['grafo'], fila['tensiones']), orc.muestra_de_episodio(original)
    assert m_sale.x.shape == m_aqui.x.shape and m_sale.aristas.shape == m_aqui.aristas.shape
    assert sorted(m_sale.v.tolist()) == pytest.approx(sorted(m_aqui.v.tolist()))
    # Seudónimos estables: preparar otra vez da los mismos.
    otra = tmp / 'local' / 'otra'
    assert digital_twin_entrenar.main(['--preparar-colab', str(otra), '--output-json', str(tmp / 'otra.json'),
                                       '--raiz', str(bufer.raiz)]) == 0
    assert (otra / 'entrenamiento.jsonl').read_bytes() == (destino / 'entrenamiento.jsonl').read_bytes()
    m = er.preparar_paquete(destino, familia='pinn_gemelo', revision=REV, destino=tmp / 'drive', repositorio='d/p')
    assert m['anonimizacion']['modo'] == 'en_origen'
    assert sorted(f['ruta'] for f in m['ficheros']) == sorted(p.name for p in destino.iterdir())
    assert er.verificar_paquete(next((tmp / 'drive').iterdir()))['huella'] == m['huella']


def test_preparar_para_colab_no_pide_la_gpu(almacen_temporal, monkeypatch):
    """113:RF-59 — preparar no ajusta nada: funciona sin CUDA y sin el turno de la GPU."""
    from convertersmartgrid.aplicacion import training_coordinator

    digital_twin_entrenar = cargar_herramienta('digital_twin_entrenar.py')

    def sin_gpu(*_a, **_k):
        raise training_coordinator.SinGPU('sin GPU en la prueba')

    monkeypatch.setattr(orc, 'dispositivo', sin_gpu)
    monkeypatch.setattr('convertersmartgrid.aplicacion.trabajadores_ml.turno_gpu', sin_gpu)
    bufer = _bufer(almacen_temporal / 'gemelo')
    informe = almacen_temporal / 'preparar.json'
    assert digital_twin_entrenar.main(['--preparar-colab', str(almacen_temporal / 'para_colab'), '--output-json',
                                       str(informe), '--raiz', str(bufer.raiz)]) == 0
    assert json.loads(informe.read_text(encoding='utf-8'))['preparado'] is True


def _paquete_minimo(carpeta, *, con_prueba=False):
    grafo = _red(random.Random(1), 0, 5)
    tensiones = {n: 1.0 for n in grafo['nodos']}
    carpeta.mkdir(parents=True)
    partes = (*orc.PARTICIONES_COLAB, 'prueba') if con_prueba else orc.PARTICIONES_COLAB
    for k, parte in enumerate(partes):
        (carpeta / f'{parte}.jsonl').write_text(json.dumps({'id': f'ep{k}', 'grafo': grafo, 'tensiones': tensiones,
                                                            'familia': f'f{k}'}) + '\n', encoding='utf-8')
    (carpeta / 'cfg.json').write_text(json.dumps(orc.Entrenamiento().__dict__), encoding='utf-8')
    return carpeta


def test_colab_rechaza_un_paquete_con_prueba(tmp_path):
    """113:RF-60 — un paquete que trae la prueba se rechaza antes de entrenar."""
    with pytest.raises(ValueError, match='prueba'):
        orc.leer_paquete_colab(_paquete_minimo(tmp_path / 'datos', con_prueba=True))


def test_colab_ajusta_y_deja_el_candidato_sin_prueba_ni_promocion(tmp_path, monkeypatch):
    """113:RF-60 — Colab ajusta los miembros con el código de aquí, con la semilla pedida, y deja el candidato en su
    carpeta de salida: sin medir ninguna prueba, sin registrarlo y sin promover nada."""
    vistos = []

    def miembro(ms, cfg, inicial=None, log=None, validacion=(), historial=None, al_validar=None, terminos=None):
        vistos.append((len(ms), len(validacion), cfg.semilla, inicial))
        historial.append((0, 0.001))
        return {'peso': torch.zeros(1)}

    monkeypatch.setattr(orc, 'entrenar_miembro', miembro)
    monkeypatch.setattr(orc, 'dispositivo', lambda: 'doble')
    monkeypatch.setattr(orc, 'calibrar_conforme', lambda _o, calib: 0.5 if calib else None)
    for prohibida in ('guardar', 'promover', '_decidir_promocion', 'examinar_candidato', 'mae'):
        monkeypatch.setattr(orc, prohibida, lambda *_a, **_k: pytest.fail('Colab no examina ni promueve'))
    salida = tmp_path / 'candidato' / 'modelo'
    r = orc.entrenar_colab(_paquete_minimo(tmp_path / 'datos'), salida, semilla=21, epocas=1)
    assert [v[2] for v in vistos] == [21, 22, 23] and all(v[3] is None for v in vistos), 'desde cero, sus semillas'
    meta = json.loads((salida / 'modelo.json').read_text(encoding='utf-8'))
    assert meta['schema'] == orc.SCHEMA_COLAB and meta['origen'] == 'colab' and meta['cfg']['epocas'] == 1
    assert set(meta['particiones_ids']) == set(orc.PARTICIONES_COLAB) and 'prueba' not in meta['particiones']
    assert sorted(p.name for p in salida.glob('miembro_*.pt')) == [f'miembro_{i}.pt' for i in range(orc.MIEMBROS)]
    assert r['cuantil_colab'] == 0.5


@pytest.fixture
def puerta(tmp_path, monkeypatch):
    """La puerta local con el doble de ``test_calibracion_independiente``: mide, decide y cuenta lo que ve."""
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    muestras, ids = _conjunto(random.Random(7))
    registro = {'calibrados': [], 'promovidos': [], 'examinados': 0}
    errores = {'candidato': 0.002, 'fisica': 0.003}

    def mae(modelo, ms):
        ms = list(ms)
        return (errores['fisica'] if isinstance(modelo, orc.ModeloMallado) else errores['candidato']) if ms else None

    def guardar(oraculo, bufer, meta):
        oraculo.version = 'v1'
        carpeta = bufer.raiz / 'modelos' / 'v1'
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / 'modelo.json').write_text(json.dumps(meta, default=str), encoding='utf-8')
        return carpeta

    original = orc.examinar_candidato

    def examinar(*a, **k):
        registro['examinados'] += 1
        return original(*a, **k)

    calibrar = orc.calibrar_conforme
    monkeypatch.setattr(orc, '_muestras', lambda *_a: (muestras, ids))
    monkeypatch.setattr(orc, 'OraculoPINN', _Doble)
    monkeypatch.setattr(orc, 'entrenar_miembro', lambda *_a, **_k: {'peso': 0})
    monkeypatch.setattr(orc, 'dispositivo', lambda: 'doble')
    monkeypatch.setattr(orc, 'manifiesto', lambda *_a: {})
    monkeypatch.setattr(orc, 'guardar', guardar)
    monkeypatch.setattr(orc, 'cargar', lambda *_a: None)
    monkeypatch.setattr(orc, 'mae', mae)
    monkeypatch.setattr(orc, 'calibrar_conforme',
                        lambda o, calib: registro['calibrados'].append([id(m) for m in calib]) or calibrar(o, calib))
    monkeypatch.setattr(orc, 'promover', lambda _b, version, _m: registro['promovidos'].append(version))
    monkeypatch.setattr(orc, 'examinar_candidato', examinar)
    bufer = BuferEpisodios(tmp_path / 'gemelo')
    _bloqueo, prep = orc._preparar_ajuste(bufer, orc.Consulta(), None, orc.Puertas(), None, lambda _m: None)
    return {'bufer': bufer, 'prep': prep, 'registro': registro, 'errores': errores, 'tmp': tmp_path}


def _candidato_de_colab(carpeta, particiones_ids):
    carpeta.mkdir(parents=True)
    for i in range(orc.MIEMBROS):
        torch.save({'peso': torch.zeros(1)}, carpeta / f'miembro_{i}.pt')
    cfg = orc.Entrenamiento(exponente_carga=1.0).__dict__
    (carpeta / 'modelo.json').write_text(json.dumps({
        'schema': orc.SCHEMA_COLAB, 'origen': 'colab', 'cfg': cfg, 'miembros': orc.MIEMBROS,
        'particiones_ids': particiones_ids, 'validacion': [{'curva': [[0, 0.001]]}] * orc.MIEMBROS,
        'terminos_por_epoca': []}), encoding='utf-8')
    return carpeta


def test_la_puerta_local_examina_lo_de_colab_con_la_prueba_de_aqui(puerta):
    """113:RF-61 — la PINN de Colab pasa por las mismas puertas que una de aquí: calibra con lo que vio Colab, mide la
    prueba del búfer local y solo entonces se promueve; su configuración no cambia al examinarla."""
    prep, registro = puerta['prep'], puerta['registro']
    vistos = {k: prep['particiones_ids'][k] for k in orc.PARTICIONES_COLAB}
    carpeta = _candidato_de_colab(puerta['tmp'] / 'traido', vistos)
    r = orc.examinar_colab(puerta['bufer'], carpeta, reabrir=lambda _c: {'ok': True})
    assert r['promovido'] is True and registro['promovidos'] == ['v1'] and registro['examinados'] == 1
    assert registro['calibrados'] == [[id(m) for m in prep['grupos']['calibracion']]]
    assert r['particiones']['prueba'] == len(prep['grupos']['prueba'])
    meta = json.loads((puerta['bufer'].raiz / 'modelos' / 'v1' / 'modelo.json').read_text(encoding='utf-8'))
    assert meta['origen'] == 'colab' and meta['herencia']['usada'] is False
    # Peor que la física en la prueba de aquí: no se promueve, con su motivo.
    puerta['errores']['candidato'] = 0.004
    r = orc.examinar_colab(puerta['bufer'], carpeta, reabrir=lambda _c: {'ok': True})
    assert r['promovido'] is False and r['fallos'] and registro['promovidos'] == ['v1']


@pytest.mark.parametrize('trampa', ['prueba_en_entrenamiento', 'otra_particion', 'ya_no_esta'])
def test_lo_que_vio_colab_no_puede_ser_de_la_prueba_ni_de_otra_particion(puerta, trampa):
    """113:RF-61 — si un episodio que vio Colab está aquí en la prueba, en otra partición o ya no está, el candidato se
    rechaza con su motivo, sin examinarlo ni promover nada."""
    prep = puerta['prep']
    vistos = {k: list(prep['particiones_ids'][k]) for k in orc.PARTICIONES_COLAB}
    if trampa == 'prueba_en_entrenamiento':
        vistos['entrenamiento'].append(prep['particiones_ids']['prueba'][0])
    elif trampa == 'otra_particion':
        vistos['entrenamiento'].append(prep['particiones_ids']['validacion'][0])
    else:
        vistos['calibracion'].append('episodio-que-ya-no-esta')
    r = orc.examinar_colab(puerta['bufer'], _candidato_de_colab(puerta['tmp'] / 'traido', vistos),
                           reabrir=lambda _c: {'ok': True})
    assert r.get('status') == 'RECHAZADO' and r['promovido'] is False and r['motivo']
    assert puerta['registro']['examinados'] == 0 and puerta['registro']['promovidos'] == []


def test_aqui_y_en_colab_las_mismas_puertas(puerta):
    """045:RF-19 — entrenar aquí y examinar lo de Colab pasan por la misma función de puertas, que decide lo mismo."""
    r_aqui = orc.entrenar(puerta['bufer'], reabrir=lambda _c: {'ok': True})
    assert puerta['registro']['examinados'] == 1 and r_aqui['promovido'] is True
    vistos = {k: puerta['prep']['particiones_ids'][k] for k in orc.PARTICIONES_COLAB}
    r_colab = orc.examinar_colab(puerta['bufer'], _candidato_de_colab(puerta['tmp'] / 'traido', vistos),
                                 reabrir=lambda _c: {'ok': True})
    assert puerta['registro']['examinados'] == 2
    assert r_colab['promovido'] is r_aqui['promovido'] and r_colab['fallos'] == r_aqui['fallos']
    assert r_colab['particiones'] == r_aqui['particiones']
    assert np.isclose(r_colab['mae_v'], r_aqui['mae_v'])
