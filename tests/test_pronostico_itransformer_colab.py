"""089:RF-131 a RF-134 — iTransformer en la cabecera por Colab, de punta a punta en la CPU (089 T18).

Caso que lo motivó (089 T7, 2026-11-23): iTransformer con las 84 series de la cabecera no cupo en la GPU del equipo
(6,69 GiB pedidos y 6,68 libres) y la corrida de Colab del 2026-11-29 no lo llevó; el informe tampoco decía con qué
paso de ventanas se midió cada red, y el paquete llevaba el código de cada alimentador tal cual (MEJ7-NOMBRES).

Todo es sintético y mínimo, en ``tmp_path``: tres alimentadores y una empresa inventados, dos pasos de entrenamiento y
un día de horizonte. La red corre en la CPU solo aquí (el conversor la exige en CUDA, 089:RF-62); la VRAM se simula
justa para que el multivariante tenga que espaciar sus ventanas (089:RF-119). Nada abre DIgSILENT, Drive ni Colab.
"""
from __future__ import annotations

import contextlib
import json
import shlex
from pathlib import Path

import numpy as np
import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.adaptadores import pronostico_demanda as pd_
from convertersmartgrid.adaptadores.digital_twin.pronostico import Objetivo
from convertersmartgrid.adaptadores.pronostico_demanda import CurvaCompacta
from convertersmartgrid.aplicacion import entrenamiento_remoto as er
from convertersmartgrid.aplicacion import trabajadores_ml as tml

#: Inventados: ningún alimentador ni empresa real entra en el repositorio (MEJ7-NOMBRES).
ALIMENTADORES = ('AL901', 'AL902', 'AL903')
EMPRESA = 'Distribuidora Ficticia del Sur'
REVISION = 'c' * 40
SAL = b'sal-de-prueba-089-t18'


def _seudonimos():
    """Los de la preparación para Colab (089:RF-133); se leen del módulo para que falten por aserción."""
    assert hasattr(pd_, 'seudonimos_para_colab'), 'el paquete saca el código de cada alimentador tal cual (RF-133)'
    return pd_.seudonimos_para_colab


def _armar(carpeta: Path, dias: int = 40) -> None:
    """Un dataset guardado como el de ``--guardar-dataset``: cabecera y escaladas por alimentador, y un cliente fijo."""
    inicio = np.datetime64('2026-01-01T00:15', 'ns')
    t = np.arange(inicio, inicio + np.timedelta64(dias, 'D'), np.timedelta64(15, 'm'))
    bloque = np.arange(len(t)) % 96
    rng = np.random.default_rng(18)
    objetivos = []
    for i, al in enumerate(ALIMENTADORES):
        base = (300.0 + 60 * i) * (1 + .3 * np.sin(2 * np.pi * bloque / 96)) * (1 + .02 * rng.standard_normal(len(t)))
        fuente = {'medidor': f'{EMPRESA} {al} M1', 'libros': [f'{EMPRESA} {al}.xlsx'], 'avisos': [f'{al}: llega hasta'],
                  'central_descontada': False, 'inicio_base': str(t[0])[:19], 'sentido': 'directo'}
        objetivos += [Objetivo('cabecera', al, 'kW', 'kW', CurvaCompacta(t, base), fuente),
                      Objetivo('cabecera', al, 'kVAR', 'kVAR', CurvaCompacta(t, .3 * base), fuente),
                      Objetivo('escaladas', al, 'kW', 'kW', CurvaCompacta(t, .6 * base), {**fuente, 'clientes_fijos': 1})]
    # La clave del alimentador de un cliente llega escrita de otra forma que en la cabecera (089:RF-16).
    objetivos.append(Objetivo('cliente', 'S0012345', 'kW', 'kW', CurvaCompacta(t, 40 + 5 * np.sin(2 * np.pi * bloque / 96)),
                              {'libros': [f'{EMPRESA} clientes.xlsx'], 'avisos': [], 'alimentador': 'al901 ',
                               'inicio_base': str(t[0])[:19]}))
    dataset = pd_.Dataset(objetivos, [{'objetivo': f'cabecera:{ALIMENTADORES[0]}X', 'motivo': f'apartado en {EMPRESA}'}],
                          [{'libro': f'{EMPRESA}.xlsx'}], {'cabecera': str(t[-1])[:19]}, avisos=[f'{EMPRESA}: un aviso'])
    pd_.guardar_dataset(dataset, carpeta)


def _con_seudonimos(tmp_path: Path) -> Path:
    """El dataset preparado para Colab dentro de un espacio de la web, como lo deja ``entrenar_colab``."""
    import hmac

    espacio = tmp_path / 'web' / 'esp1'
    espacio.mkdir(parents=True)
    (espacio / 'workspace.json').write_text('{"id": "esp1"}', encoding='utf-8')
    armado, datos = tmp_path / 'armado', espacio / 'output' / 'colab' / 'pronostico_demanda' / '20261205_000000' / 'dataset'
    _armar(armado)
    _seudonimos()(armado, datos,
                  cliente=lambda c: 'C' + hmac.new(SAL, str(c).encode(), 'sha256').hexdigest()[:12],
                  alimentador=lambda a: 'A' + hmac.new(SAL, str(a).encode(), 'sha256').hexdigest()[:12])
    (datos / 'exogenas').mkdir()
    return datos


def _paquete(tmp_path: Path, datos: Path, variantes=('cabecera_kW', 'cabecera_kVAR')) -> tuple[dict, Path]:
    drive = tmp_path / 'drive'
    m = er.preparar_paquete(datos, familia='pronostico_demanda', revision=REVISION, destino=drive / 'paquetes',
                            repositorio='ejemplo/repo', variantes=list(variantes))
    return m, drive / 'paquetes' / f'pronostico_demanda_{REVISION[:8]}_{m["huella"][:8]}'


def _ultimo_modelos(argv: list[str]) -> str:
    """Lo que argparse se queda: el último ``--modelos`` de la orden."""
    return [argv[i + 1] for i, a in enumerate(argv) if a == '--modelos'][-1]


def test_089_rf131_la_cabecera_de_colab_compite_itransformer_y_los_clientes_no():
    """089:RF-131 — las variantes de la cabecera, en kW y en kVAR, compiten iTransformer con las demás redes y
    LightGBM; los clientes y las escaladas siguen con la orden de la familia."""
    familia = er.FAMILIAS['pronostico_demanda']
    for variante, debe in (('cabecera_kW', True), ('cabecera_kVAR', True), ('cliente_kW', False),
                           ('escaladas_kVAR', False)):
        orden = shlex.split(er.orden_de_entrenamiento('pronostico_demanda', datos='D', salida='S'))
        modelos = _ultimo_modelos(orden + shlex.split(familia['variantes'][variante])).split(',')
        assert ('itransformer' in modelos) is debe, (variante, modelos)
        assert {'nhits', 'patchtst', 'tft', 'gru', 'lightgbm'} <= set(modelos), (variante, modelos)
        assert set(modelos) <= set(pd_.CANDIDATOS)


def test_089_rf133_el_paquete_no_lleva_alimentadores_ni_empresa(tmp_path):
    """089:RF-133 — cada alimentador sale con un seudónimo, el mismo en su cabecera, sus escaladas y el alimentador de
    su cliente; ni su código ni el nombre de la empresa quedan en ningún fichero del paquete, y el paquete reabre."""
    datos = _con_seudonimos(tmp_path)
    m, paquete = _paquete(tmp_path, datos)
    assert er.verificar_paquete(paquete)['variantes'] == ['cabecera_kVAR', 'cabecera_kW']
    for ruta in sorted(p for p in paquete.rglob('*') if p.is_file()):
        crudo = ruta.read_bytes().decode('latin-1').casefold()
        for prohibido in (*ALIMENTADORES, EMPRESA, 'ficticia'):
            assert prohibido.casefold() not in crudo, f'{ruta.name} lleva «{prohibido}»'
    abierto = pd_.abrir_dataset(paquete / 'datos')
    assert abierto.huella == json.loads((datos / 'dataset.json').read_text(encoding='utf-8'))['huella']
    por_clase: dict[str, set[str]] = {}
    for o in abierto.objetivos:
        por_clase.setdefault(o.clase, set()).add(o.ident)
    assert len(por_clase['cabecera']) == 3 and por_clase['cabecera'] == por_clase['escaladas']
    cliente = next(o for o in abierto.objetivos if o.clase == 'cliente')
    assert cliente.ident.startswith('C') and cliente.fuente['alimentador'] in por_clase['cabecera'], \
        'el cliente apunta a su alimentador con el mismo seudónimo que la cabecera'


def test_089_rf134_lightgbm_en_la_gpu_toma_el_turno_y_la_cpu_no(tmp_path, monkeypatch):
    """089:RF-134 — LightGBM con ``--lightgbm-gpu`` toma el turno de la 106 como las redes; en la CPU, ninguno."""
    assert hasattr(pd_, 'pide_gpu') and hasattr(tml, 'turno_gpu_si'), 'LightGBM en la GPU entrena sin turno (RF-134)'
    assert pd_.pide_gpu(['lightgbm'], lightgbm_gpu=True) and pd_.pide_gpu(['itransformer'])
    assert not pd_.pide_gpu(['lightgbm']) and not pd_.pide_gpu([], lightgbm_gpu=True)
    candado = tmp_path / 'gpu.lock'
    monkeypatch.setenv('CSG_ML_GPU_LOCK', str(candado))
    monkeypatch.delenv('CSG_GPU_PARENT_TOKEN', raising=False)
    monkeypatch.delenv('CSG_GPU_ESPERA_S', raising=False)
    with tml.turno_gpu_si('prueba-cpu', False):
        assert not candado.exists()
    with tml.turno_gpu_si('prueba-gpu', True):
        assert candado.exists() and json.loads(candado.read_text(encoding='utf-8'))['model'] == 'prueba-gpu'
    assert not candado.exists()

    # La herramienta: con LightGBM solo y en la GPU, el turno se pide; sin la opción, no.
    herramienta = cargar_herramienta('pronostico_demanda.py', 'pronostico_demanda_rf134')
    datos = tmp_path / 'ds'
    _armar(datos)
    pedidos = []

    @contextlib.contextmanager
    def turno(nombre):
        pedidos.append(nombre)
        yield
    monkeypatch.setattr(tml, 'turno_gpu', turno)
    monkeypatch.setattr(pd_, 'backtest_modelos', lambda *a, **k: {'status': 'EVALUADO', 'ganador': None, 'motivo': '-'})
    for extra, esperado in ((['--lightgbm-gpu'], ['pronostico-demanda']), ([], [])):
        pedidos.clear()
        salida = tmp_path / f'comp{len(extra)}.json'
        assert herramienta.main(['--dataset', str(datos), '--modelos', 'lightgbm', '--output-json', str(salida),
                                 *extra]) == 0
        assert pedidos == esperado, (extra, pedidos)


@pytest.fixture
def red_en_cpu(monkeypatch, tmp_path):
    """La red de verdad en la CPU, con la VRAM simulada justa para que espacie sus ventanas al doble (089:RF-119)."""
    pytest.importorskip('neuralforecast', reason='neuralforecast no está instalado: la red no se puede ensayar')
    from convertersmartgrid.adaptadores.digital_twin import adaptador_neuralforecast as anf
    from convertersmartgrid.adaptadores.digital_twin import oraculo
    from convertersmartgrid.aplicacion import training_coordinator as tc

    original = anf.argumentos_modelo

    def en_cpu(*a, **k):
        return {**original(*a, **k), 'accelerator': 'cpu'}
    monkeypatch.setattr(anf, 'argumentos_modelo', en_cpu)
    monkeypatch.setattr(oraculo, 'dispositivo', lambda *_a, **_k: 'cpu')
    monkeypatch.setattr(tc, 'exigir_memoria_ml', lambda *_a, **_k: {})
    monkeypatch.setattr(pd_, 'memoria_gpu_libre', lambda: 10 ** 9)
    monkeypatch.setattr(pd_, 'bytes_red_entrenando', lambda *_a, **_k: 0)
    # Las ventanas con el paso de un día no caben en lo libre; con el doble, sí.
    monkeypatch.setattr(pd_, 'bytes_ventanas_entrenamiento',
                        lambda series, largo, contexto, horizonte, canales, paso: 10 ** 12 if paso < 2 * pd_.PASO_VENTANAS
                        else 1)
    monkeypatch.setenv('CSG_ML_GPU_LOCK', str(tmp_path / 'gpu.lock'))
    monkeypatch.delenv('CSG_GPU_PARENT_TOKEN', raising=False)
    monkeypatch.delenv('CSG_GPU_ESPERA_S', raising=False)


def test_089_rf131_rf132_la_tuberia_de_colab_en_cpu(tmp_path, red_en_cpu):
    """089:RF-131, RF-132, RF-133; 050:RF-65; 113:RF-10 — paquete con seudónimos, la orden de Colab de la variante de la
    cabecera con iTransformer, el informe con el paso de ventanas de cada origen, el candidato traído y su puerta local,
    que lo promueve o lo rechaza con su diagnóstico."""
    from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
    from convertersmartgrid.aplicacion.model_registry import RegistroModelo

    datos = _con_seudonimos(tmp_path)
    m, paquete = _paquete(tmp_path, datos, variantes=('cabecera_kW',))
    # «Colab»: la orden de la familia y la de su variante, desde la carpeta del paquete; al final, lo que hace esta
    # prueba ligera (dos pasos, un día de horizonte, tres orígenes) y solo la red que se ensaya.
    salida = tmp_path / 'drive' / 'candidatos' / f'{paquete.name}_e1_s11_cabecera_kW'
    # Las rutas van después de partir la orden: en Colab son ``/content/...``; las de Windows, con sus barras invertidas
    # y el espacio del usuario, ``shlex`` las rompería.
    reales = {'@DATOS@': str(paquete / 'datos'), '@SALIDA@': str(salida)}

    def con_rutas(x: str) -> str:
        for marca, ruta in reales.items():
            x = x.replace(marca, ruta)
        return x
    orden = [con_rutas(x) for x in shlex.split(er.orden_de_entrenamiento('pronostico_demanda', datos='@DATOS@',
                                                                         salida='@SALIDA@', semilla=11))]
    orden += shlex.split(er.FAMILIAS['pronostico_demanda']['variantes']['cabecera_kW'])
    assert 'itransformer' in _ultimo_modelos(orden)
    orden += ['--modelos', 'itransformer', '--pasos', '2', '--lote', '8', '--contexto-dias', '2', '--horizonte-dias', '1',
              '--origenes', '3']
    assert orden[0] == 'tools/pronostico_demanda.py'
    herramienta = cargar_herramienta('pronostico_demanda.py', 'pronostico_demanda_rf131')
    assert herramienta.main(orden[1:]) == 0
    comp = json.loads((salida / 'competicion.json').read_text(encoding='utf-8'))
    red = comp['modelos']['itransformer']
    assert red['status'] == 'EVALUADO', red
    assert {'wape_prueba', 'metricas', 'tiempos', 'puerta'} <= set(red)
    # 089:RF-132: por origen, con qué paso entrenó y cuál era el original.
    assert [x['origen'] for x in red['ajuste_por_origen']] == comp['origenes']
    assert {(x['paso_ventanas_original'], x['paso_ventanas']) for x in red['ajuste_por_origen']} == {
        (pd_.PASO_VENTANAS, 2 * pd_.PASO_VENTANAS)}
    assert comp['clase'] == 'cabecera' and comp['magnitud'] == 'kW'
    assert comp['huella_dataset'] == json.loads((datos / 'dataset.json').read_text(encoding='utf-8'))['huella']
    assert (salida / comp['pares_prueba']['fichero']).is_file()

    # El candidato que deja el cuaderno, y «traer» en el equipo.
    (salida / 'candidato.json').write_text(json.dumps(er.manifiesto_candidato(
        familia='pronostico_demanda', revision=REVISION, paquete=m['huella'], semilla=11, entorno={'gpu': 'cpu'},
        hiperparametros={'variante': 'cabecera_kW'}, metricas={}, carpeta=salida)), encoding='utf-8')
    traidos = tmp_path / 'traidos'
    hecho = er.traer_candidatos(tmp_path / 'drive' / 'candidatos', traidos, revision=REVISION,
                                paquetes=er.paquetes_de(tmp_path / 'drive' / 'paquetes'))
    assert [r['aceptado'] for r in hecho] == [True], hecho
    carpeta = Path(hecho[0]['carpeta'])

    # La puerta local: mide otra vez en la CPU con los pares que trae, sobre el dataset preparado aquí.
    registro = RegistroModelo(tmp_path / 'registro')
    decision = ac.puerta_local_de_traido(
        carpeta, registro=registro, preparados={'pronostico_demanda': {'huella': m['huella'], 'origen': str(datos)}},
        examinadores={'pronostico_demanda': lambda c, mm, p: ac.examinar_pronostico_traido(
            c, mm, p, mejora_wape=pd_.PUERTA['mejora_wape'])})
    assert decision['status'] in ('PROMOVIDO', 'RECHAZADO'), decision
    assert decision['registro'] == ac.nombre_pronostico('esp1', 'cabecera', 'kW')
    if comp['ganador'] is None:
        assert decision['status'] == 'RECHAZADO' and any('ningún modelo' in x for x in decision['motivos']), decision
    if decision['status'] == 'RECHAZADO':
        assert decision['motivos'], 'un rechazo dice su diagnóstico'
    else:
        assert registro.activo(decision['registro'])['candidate_id'] == decision['candidate_id']
    assert Path(str(carpeta) + ac.SUFIJO_PUERTA).is_file()
