"""El pronóstico completo y las mismas exógenas para el corto y el largo plazo (2026-11-29).

Spec 089: 089:RF-124, 089:RF-125, 089:RF-126, 089:RF-127 y 089:RF-128; spec 113: 113:RF-78 (los clientes con seudónimo).
Con datos sintéticos y los públicos del repositorio (feriados nacionales y cifras del INEI): ningún dato de la
distribuidora entra aquí.
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from convertersmartgrid.adaptadores import pronostico_demanda as pd_
from convertersmartgrid.aplicacion import entrenamiento_remoto as er
from convertersmartgrid.dominio import perfil_empresa as pe

RAIZ = Path(__file__).resolve().parents[1]
PERFIL = json.loads((RAIZ / 'config' / 'perfiles' / 'electro_dunas.json').read_text(encoding='utf-8'))


def test_089_rf124_el_pronostico_de_colab_compite_todas_sus_clases_y_magnitudes():
    """089:RF-124 — el 2026-11-29 la corrida de Colab solo compitió la cabecera en kW: la familia compite las tres
    clases en kW y en kVAR, y su orden lee las exógenas que viajan con el dataset."""
    familia = er.FAMILIAS['pronostico_demanda']
    # 089:RF-131: la cabecera añade sus modelos (iTransformer) detrás de su clase y magnitud.
    assert sorted(v.split(' --modelos ')[0] for v in familia['variantes'].values()) == sorted(
        f'--clase {c} --magnitud {m}' for c in ('cabecera', 'cliente', 'escaladas') for m in ('kW', 'kVAR'))
    assert '--exogenas {datos}/exogenas' in familia['entrenar']


def test_089_rf125_el_calendario_de_feriados_es_el_del_pais_del_perfil(tmp_path):
    """089:RF-125 — sin feriados el modelo no ve los días que cambian la punta: el perfil declara su país y el
    calendario público se lee como no laborable; sin la clave no se supone ninguno (P13)."""
    carpeta = pe.calendario_feriados(PERFIL, RAIZ)
    exo = pd_.leer_exogenas(carpeta)
    assert date(2026, 7, 28) in exo.no_laborables and date(2025, 12, 25) in exo.no_laborables
    assert date(2026, 11, 1) not in exo.no_laborables, 'un domingo feriado ya tiene la forma del domingo'
    assert pe.calendario_feriados({}, RAIZ) is None
    with pytest.raises(pe.PerfilError, match='dos letras'):
        pe.calendario_feriados({'calendario_feriados': 'Peru'}, RAIZ)
    with pytest.raises(pe.PerfilError, match='no hay calendario'):
        pe.calendario_feriados({'calendario_feriados': 'ZZ'}, tmp_path)


def test_089_rf126_la_temperatura_publica_del_punto_del_perfil(tmp_path, monkeypatch):
    """089:RF-126 — la temperatura horaria del punto del perfil, del archivo público de Open-Meteo, en el CSV que lee
    el pronóstico; con la salida a internet apagada no se pide (086:RF-66)."""
    punto = pe.punto_de_clima(PERFIL)
    assert punto is not None and -90 <= punto['latitud'] <= 90 and punto['desde'] == '2024-12-01'
    assert pe.punto_de_clima({}) is None
    with pytest.raises(pe.PerfilError):
        pe.punto_de_clima({'clima': {'latitud': 200, 'longitud': 0, 'desde': '2024-01-01'}})
    sys.path.insert(0, str(RAIZ / 'tools'))
    import clima_publico

    class Respuesta:
        def __init__(self, url):
            self.url = url

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({'hourly': {'time': ['2026-01-01T00:00', '2026-01-01T01:00', '2026-01-01T02:00'],
                                          'temperature_2m': [21.5, None, 20.25]}}).encode('utf-8')

    pedidas = []
    filas = clima_publico.pedir(-14.07, -75.73, date(2026, 1, 1), date(2026, 1, 1),
                                abrir=lambda url, timeout: pedidas.append(url) or Respuesta(url))
    assert 'temperature_2m' in pedidas[0] and 'archive-api.open-meteo.com' in pedidas[0]
    assert filas == [('2026-01-01T00:00', 21.5), ('2026-01-01T02:00', 20.25)], 'una hora sin dato se inventó'
    clima_publico.escribir(filas, tmp_path / 'temperatura.csv')
    exo = pd_.leer_exogenas(tmp_path)
    assert exo.temperatura == {datetime(2026, 1, 1, 0): 21.5, datetime(2026, 1, 1, 2): 20.2}
    monkeypatch.setenv('CSG_SALIDA_CLIMA_PUBLICO', '0')
    assert clima_publico.main(['--latitud', '1', '--longitud', '1', '--desde', '2026-01-01', '--hasta', '2026-01-02',
                               '--salida', str(tmp_path / 'x.csv')]) == 2


def _dataset(raiz: Path) -> Path:
    t = np.arange(np.datetime64('2026-01-01T00:00'), np.datetime64('2026-01-08T00:00'), np.timedelta64(15, 'm'))
    v = np.linspace(1, 2, len(t))
    curva = pd_.CurvaCompacta(t, v)
    objetivos = [pd_.Objetivo('cabecera', 'A01', 'kW', 'kW', curva, {'alimentador': 'A01'}),
                 pd_.Objetivo('cliente', '7001234', 'kW', 'kW', curva, {'alimentador': 'A01'}),
                 pd_.Objetivo('cliente', '7001234', 'kVAR', 'kVAR', curva, {'alimentador': 'A01'}),
                 pd_.Objetivo('cliente', '7005678', 'kW', 'kW', curva, {'alimentador': 'A01'})]
    dataset = pd_.Dataset(objetivos, [], [], '2026-01-07', None, '')
    pd_.guardar_dataset(dataset, raiz / 'origen')
    return raiz / 'origen'


def test_113_rf78_los_clientes_salen_con_seudonimo_y_el_dataset_se_abre_en_colab(tmp_path):
    """113:RF-78 — el código de suministro identifica a un cliente: en el paquete va con un seudónimo estable (el mismo
    en kW y en kVAR), la cabecera tal cual, y el dataset se abre con su huella y las de sus exógenas."""
    origen = _dataset(tmp_path)
    carpeta = pe.calendario_feriados(PERFIL, RAIZ)
    exo = pd_.leer_exogenas(carpeta)
    from convertersmartgrid.adaptadores.proyeccion_anual import leer_exogenas_anuales
    registro = leer_exogenas_anuales(pe.exogenas_anuales(PERFIL, RAIZ)[0])
    hecho = pd_.renombrar_objetivos(origen, tmp_path / 'destino', 'cliente', lambda c: 'C' + str(c)[::-1][:4],
                                    exogenas=exo, anuales=registro)
    assert hecho['renombrados'] == 2
    abierto = pd_.abrir_dataset(tmp_path / 'destino')
    idents = sorted({(o.clase, o.ident) for o in abierto.objetivos})
    assert idents == [('cabecera', 'A01'), ('cliente', 'C4321'), ('cliente', 'C8765')]
    texto = (tmp_path / 'destino' / 'dataset.json').read_text(encoding='utf-8')
    assert '7001234' not in texto and '7005678' not in texto
    huellas = json.loads(texto)['huellas_exogenas']
    assert huellas == pd_.huellas_de_exogenas(exo, registro) and huellas['anuales'] == registro.huella
    with pytest.raises(ValueError, match='mismo nombre'):
        pd_.renombrar_objetivos(origen, tmp_path / 'otro', 'cliente', lambda c: 'C')


def test_089_rf127_el_corto_y_el_largo_plazo_usan_las_mismas_exogenas(tmp_path, monkeypatch):
    """089:RF-127 — el 2026-11-29 el usuario pidió que «las proyecciones deben ser iguales ya sea para corto y largo
    plazo con las mismas variables exógenas»: una carpeta del espacio con el calendario y la temperatura, y el registro
    de PBI y población del perfil, para el dataset de Colab y para la proyección anual del PIDE."""
    ruta, region = pe.exogenas_anuales(PERFIL, RAIZ)
    from convertersmartgrid.adaptadores.proyeccion_anual import leer_exogenas_anuales
    registro = leer_exogenas_anuales(ruta)
    assert region in registro.regiones().values() and {c.variable for c in registro.cifras} == {'pbi', 'poblacion'}
    assert pe.exogenas_anuales({}, RAIZ) is None
    with pytest.raises(pe.PerfilError):
        pe.exogenas_anuales({'exogenas_anuales': {'registro': '../fuera', 'region': 'X'}}, RAIZ)

    from convertersmartgrid.presentacion.web import entrenar_colab, services
    monkeypatch.setattr(pe, 'datos_perfil', lambda *a, **k: PERFIL)
    ordenes = []

    def correr(orden, cwd=None):
        ordenes.append(orden)
        salida = Path(orden[orden.index('--salida') + 1])
        salida.write_text('fecha_hora,temperatura_c,fuente\n2026-01-01T00:00,21.0,x\n', encoding='utf-8')
        return 0

    ws = SimpleNamespace(plans_dir=tmp_path / 'planes')
    ctx = SimpleNamespace(log=lambda m: None, run_process=correr)
    exo = services.exogenas_del_espacio(ws, ctx)
    assert exo['anual'] == ruta and exo['region'] == region and exo['calendario'] and exo['temperatura']
    assert sorted(p.name for p in exo['carpeta'].iterdir()) == ['feriados.csv', 'temperatura.csv']
    assert services.exogenas_del_espacio(ws, ctx) == exo and len(ordenes) == 1, 'la temperatura se pide en cada orden'
    # Las dos vías, la misma función y el mismo registro.
    import inspect
    assert 'exogenas_del_espacio(ws, ctx)' in inspect.getsource(entrenar_colab._dataset_pronostico)
    # 031:RF-31: el PIDE y la calibración proyectan con la misma función.
    pide = inspect.getsource(services._proyectar_el_proyecto)
    assert '_proyectar_el_proyecto(' in inspect.getsource(services._pronostico_primero)
    assert 'exogenas_del_espacio(ws, ctx)' in pide and "exogenas_anuales=exo['anual'], region=exo['region']" in pide
    # La firma de la proyección anual cambia con el calendario o la temperatura, como la de 15 minutos.
    from convertersmartgrid.adaptadores import proyeccion_anual as pa
    fuentes = pd_.Fuentes(cabecera=tmp_path, equivalencia=tmp_path, exogenas=exo['carpeta'])
    pedidos = []
    monkeypatch.setattr(pa, '_firma_de_fuentes', lambda f, pedido: pedidos.append(dict(pedido)) or 'firma')
    monkeypatch.setattr(pa, 'pronostico_al_dia', lambda carpeta, firma: {'ruta': 'hecha'})
    for _ in range(2):
        assert pa.pronosticar_estudio(fuentes, carpeta=tmp_path / 'p', proyecto='P', anio_base=2026, anio_corto=4,
                                      anio_fin=10, exogenas_anuales=ruta, region=region, ciclo={})['reutilizada']
        (exo['carpeta'] / 'temperatura.csv').write_text('fecha_hora,temperatura_c\n2026-01-01T00:00,25.0\n',
                                                        encoding='utf-8')
    assert pedidos[0]['exogenas'] == registro.huella and pedidos[0]['calendario'] and pedidos[0]['clima']
    assert pedidos[0]['clima'] != pedidos[1]['clima'] and pedidos[0]['calendario'] == pedidos[1]['calendario']
    ayuda = subprocess.run([sys.executable, str(RAIZ / 'tools' / 'proyeccion_anual.py'), '--help'],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', check=True,
                           env={**__import__('os').environ, 'PYTHONIOENCODING': 'utf-8'}).stdout
    assert '--exogenas-anuales' in ayuda and '--exogenas ' in ayuda


def test_089_rf124_el_pronostico_lee_la_carpeta_entera_de_clientes(tmp_path, monkeypatch):
    """089:RF-124 — el 2026-11-29 un espacio con 22 libros mensuales de clientes dejaba el PIDE y el dataset de Colab sin
    clientes: la ruta de demanda da el libro de un solo mes (el de cruzar clientes) y falla con varios. El pronóstico lee
    la carpeta entera, con el patrón de libros del perfil."""
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.requisitos import UserError
    clientes = tmp_path / 'clientes'
    clientes.mkdir()
    ws = SimpleNamespace(demanda={'cabecera': {'path': str(tmp_path)}, 'medidores': {'path': str(tmp_path)},
                                  'clientes': {'path': str(clientes), 'vigente': True,
                                               'catalogo': [{'activo': True, 'mes': '2026-01'},
                                                            {'activo': True, 'mes': '2026-02'}]}})

    def ruta(_ws, tipo, **_k):
        if tipo == 'clientes':
            raise UserError('La carpeta tiene 2 libros mensuales activos')
        return tmp_path

    monkeypatch.setattr(services, '_demanda_ruta', ruta)
    monkeypatch.setattr(services, 'hay_suministros', lambda _ws: False)
    monkeypatch.setattr(services, 'perfil_de', lambda _ws: SimpleNamespace(patron_libro_clientes='CLI*'))
    fuentes = services._fuentes_de_demanda(ws, ['A01'])
    assert fuentes is not None and fuentes.clientes == clientes and fuentes.patron_clientes == 'CLI*'
    assert services.clientes_para_pronosticar(SimpleNamespace(demanda={})) is None


def test_089_rf128_una_q_casi_siempre_en_cero_no_da_restos_enormes():
    """089:RF-128 — el 2026-11-29 unas escaladas en kVAR casi siempre en cero tenían escala nula y un resto de 7,9e9, y
    LightGBM predijo millones de kVAR en otra serie: la escala no baja de un cuarto del percentil 95; en kW no cambia."""
    t = np.arange(np.datetime64('2026-01-01T00:00'), np.datetime64('2026-01-15T00:00'), np.timedelta64(15, 'm'))
    q = np.full(len(t), 0.0005)                        # casi cero, pero no cero: la mediana no basta como escala
    q[::10] = 300.0                                    # los bancos entran a ratos
    rng = np.random.default_rng(0)
    p = 100 + 30 * np.sin(np.arange(len(t)) / 96 * 2 * np.pi) + rng.normal(0, 3, len(t))
    assert pd_.escala_de_serie(q) > 0 and pd_.escala_de_serie(p) == pytest.approx(float(np.median(np.abs(p))))
    o = pd_.Objetivo('escaladas', 'A01', 'kVAR', 'kVAR', pd_.CurvaCompacta(t, q), {})
    _malla, resto, escala, _t, _y = pd_._resto_normalizado(o, t[-1], None)
    assert np.nanmax(np.abs(resto)) < 50, 'la escala nula de la Q vuelve a dar restos enormes'
    assert pd_.escala_de_serie(np.zeros(10)) == 1.0


def test_089_rf129_el_conjunto_con_el_perfil_elige_su_peso_por_tramo_en_la_eleccion():
    """089:RF-129 — el 2026-11-30, en la cabecera en kVAR, las redes ganaban al perfil semanal a un día y perdían a 28: el
    combinado toma el modelo donde acierta y el perfil donde no, con el peso de cada tramo elegido en los orígenes de
    elección; el origen de prueba no lo mueve, y compite en la competición con sus miembros y pesos."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_pronostico_demanda import _Falso, _objetivos_ml
    assert hasattr(pd_, 'combinar_con_perfil'), 'no hay conjunto combinado con el perfil'
    paso, largo = 4, 12                                   # tres tramos de cuatro registros: días 0-1, 1-2 y 2-3
    real = np.ones(largo)
    # El modelo acierta el primer tramo y se aparta en el último; el perfil, al revés.
    modelo = np.r_[np.ones(4), np.full(4, 1.5), np.full(4, 3.0)]
    perfil = np.r_[np.full(4, 2.0), np.full(4, 1.5), np.ones(4)]
    reales = {('s', 'e1'): real, ('s', 'e2'): real, ('s', 'p'): np.full(largo, 9.0)}
    de_modelo = {k: modelo for k in reales}
    de_perfil = {k: perfil for k in reales}
    salida, pesos = pd_.combinar_con_perfil(de_modelo, de_perfil, reales, ['e1', 'e2'], (1, 2), pd_.PESOS_COMBINADO,
                                            paso=paso)
    assert pesos == {'0-1d': 1.0, '1-2d': 1.0, '2-3d': 0.0}, pesos
    assert np.allclose(salida[('s', 'p')], np.r_[np.ones(4), np.full(4, 1.5), np.ones(4)])
    # La prueba ('p', con reales en 9) no mueve los pesos: con otros reales en la prueba, los mismos.
    reales[('s', 'p')] = np.full(largo, -5.0)
    assert pd_.combinar_con_perfil(de_modelo, de_perfil, reales, ['e1', 'e2'], (1, 2), pd_.PESOS_COMBINADO,
                                   paso=paso)[1] == pesos
    r = pd_.backtest_modelos(_objetivos_ml(), ['bueno'], horizonte_dias=7, origenes=3,
                             fabrica=lambda n, **k: _Falso(1.0))
    combinado = r['modelos'].get('combinado')
    assert combinado and combinado['status'] == 'EVALUADO', 'el combinado no compite'
    assert combinado['miembros'][0] == 'bueno' and combinado['miembros'][1] == r['mejor_perfil']
    assert set(combinado['pesos_por_tramo']) == {'0-1d', '1-7d'}
    assert set(combinado['puerta']) == {'wape', 'maxima', 'cobertura'}


def test_089_rf130_lightgbm_en_la_gpu_y_de_vuelta_a_la_cpu_sin_ella(monkeypatch):
    """089:RF-130 — el 2026-11-30 LightGBM tardaba 500 s por origen en la CPU de Colab mientras la A100 esperaba: con
    ``lightgbm_gpu`` entrena en la GPU (OpenCL); sin ella vuelve a la CPU y lo dice, y la opción no llega a las redes."""
    import sys
    from pathlib import Path
    import lightgbm as lgb
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from test_pronostico_demanda import _objetivos_ml
    red = pd_.fabrica_modelo('nhits', lightgbm_gpu=True, pasos=5)
    assert 'lightgbm_gpu' not in getattr(red, 'ajustes', {}), 'la opción de LightGBM llega a una red'
    modelo = pd_.fabrica_modelo('lightgbm', lightgbm_gpu=True, pasos=5)
    assert getattr(modelo, 'gpu', False), 'LightGBM no recibe la GPU'
    pedidos = []
    original = lgb.train

    def sin_gpu(params, *a, **k):
        pedidos.append(params.get('device_type', 'cpu'))
        if params.get('device_type') == 'gpu':
            raise lgb.basic.LightGBMError('No OpenCL device found')
        return original(params, *a, **k)
    monkeypatch.setattr(lgb, 'train', sin_gpu)
    objetivos = _objetivos_ml()
    hasta = max(pd_.arreglos(o)[0][-1] for o in objetivos) - np.timedelta64(7, 'D')
    modelo.ajustar(objetivos, hasta, 96, None, 0)
    assert pedidos == ['gpu', 'cpu'] and modelo.dispositivo == 'cpu' and 'OpenCL' in modelo.motivo_cpu
    # Medido el 2026-11-30 en el equipo: en la GPU por OpenCL aprende un origen en 113 s frente a 43 s en la CPU, con el
    # mismo WAPE; la GPU grande de Colab no lo pide (es una opción, no el valor por defecto).
    from convertersmartgrid.aplicacion import entrenamiento_remoto as er
    assert '--lightgbm-gpu' not in er.AJUSTES_GPU_GRANDE['pronostico_demanda']
