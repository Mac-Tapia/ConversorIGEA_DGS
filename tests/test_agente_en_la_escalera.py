"""La disposición de las acciones de MASAC, la puerta sola de MAPPO-GAT y el agente promovido en la escalera de obras
(114:RF-135 a RF-140; 074:RF-34 y RF-35)."""
from __future__ import annotations

import inspect
import json
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from convertersmartgrid.adaptadores import masac_entorno as me
from convertersmartgrid.adaptadores.madrl_obras import CONTRATO_ACCIONES, EntornoError, ParametrosObras, exigir_contrato
from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente, ParametrosAgente, red_sintetica
from convertersmartgrid.dominio import reglas_conversor

OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, costo_terna_km=20.0, candidatos=3, max_bancos=2, max_pasos=5)


def _p() -> ParametrosAgente:
    return ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4,
                            paso_consigna_pu=None, max_tomas=0, max_transferencias=0, max_consignas=0)


def _dims_de_otra_disposicion(p: ParametrosAgente) -> dict[str, list[int]]:
    """Las del candidato del 29-11: tres acciones de alimentador menos que las de hoy con los mismos parámetros (allí
    8 frente a 11), y su observación, tres valores menos por hueco."""
    hoy = me.dimensiones_de(p)
    return {n: ([o - 9, a - 3] if n == 'alimentador' else [o, a]) for n, (o, a) in hoy.items()}


# ------------------------------------------------------------------ 114:RF-135 a RF-137: la disposición de MASAC
def test_114_rf135_la_huella_de_la_disposicion_sale_del_codigo_y_esta_fijada(monkeypatch):
    """114:RF-135 — la huella de la disposición es la fijada para ``escalera-v1``; si el código mueve un hueco (aquí, los
    puntos de banco), la huella cambia sola, sin que nadie tenga que acordarse de cambiar la etiqueta del contrato."""
    assert me.huella_disposicion() == me.HUELLA_DISPOSICION_ESCALERA_V1, (
        'la disposición de acciones cambió: suba CONTRATO_ACCIONES y fije la huella nueva')
    monkeypatch.setattr(me, 'PUNTOS_DE_BANCO', me.PUNTOS_DE_BANCO + 1)
    assert me.huella_disposicion() != me.HUELLA_DISPOSICION_ESCALERA_V1
    from convertersmartgrid.aplicacion.entrenamiento_remoto import disposicion_de

    assert disposicion_de({'factibilidad': {'disposicion': 'abc'}}) == 'abc' and disposicion_de({}) is None


def test_114_rf136_reproduce_el_rechazo_del_candidato_masac_y_ahora_dice_la_causa(tmp_path):
    """114:RF-136 — reproducción del rechazo del 06-12: un candidato con la etiqueta ``escalera-v1`` y otra disposición de
    acciones pasaba el contrato (RF-103) y la sombra lo juzgaba contra la red («otros huecos de acción … de esta red»).
    Ahora la puerta no lo mide y dice que se entrenó con otra disposición, con su revisión."""
    from apoyo import cargar_herramienta

    from convertersmartgrid.adaptadores.masac_sombra import SombraError, proponer_en_sombra

    grafo = red_sintetica(7, sistemas=1, sets=1, alimentadores=1, barras=7, carga_mw=0.4)
    p = _p()
    viejas = _dims_de_otra_disposicion(p)
    assert EntornoAgente(grafo, p).dimensiones() != {n: tuple(d) for n, d in viejas.items()}
    manifiesto = {'politica': 'masac', 'dims': viejas, 'acciones': CONTRATO_ACCIONES, 'reglas': reglas_conversor.huella(),
                  'parametros': asdict(p)}
    # El fallo tal como se vio: la etiqueta no lo detecta y la sombra culpa a la red.
    exigir_contrato(manifiesto, 'La política MASAC')
    with pytest.raises(SombraError, match='huecos de acción.*de esta red'):
        proponer_en_sombra(grafo, p, SimpleNamespace(dims={n: tuple(d) for n, d in viejas.items()}))
    # La causa, antes de medir.
    motivo = me.motivo_de_disposicion({**manifiesto, 'revision': 'bdb72a42ffff'}, p, 'La política MASAC')
    assert 'otra disposición de acciones' in motivo and 'bdb72a42' in motivo and 'no es la red' in motivo
    assert 'alimentador' in motivo and f"{viejas['alimentador'][1]} frente a" in motivo
    otra = me.motivo_de_disposicion({**manifiesto, 'dims': {n: list(d) for n, d in me.dimensiones_de(p).items()},
                                     'disposicion': 'f' * 64}, p)
    assert 'otra disposición de huecos' in otra
    hoy = {**manifiesto, 'dims': {n: list(d) for n, d in me.dimensiones_de(p).items()},
           'disposicion': me.huella_disposicion()}
    assert me.motivo_de_disposicion(hoy, p) is None
    # La puerta de verdad: sin pesos que cargar, sale antes de medir y lo deja en su informe.
    modelo = tmp_path / 'modelo'
    modelo.mkdir()
    (modelo / 'modelo.json').write_text(json.dumps(manifiesto), encoding='utf-8')
    (tmp_path / 'grafo.json').write_text(json.dumps(grafo), encoding='utf-8')
    (tmp_path / 'parametros.json').write_text(json.dumps(asdict(p)), encoding='utf-8')
    masac = cargar_herramienta('masac_agente.py')
    assert masac.main(['examinar', '--modelo', str(modelo), '--grafo', str(tmp_path / 'grafo.json'), '--parametros',
                       str(tmp_path / 'parametros.json'), '--salida', str(tmp_path / 'x.json'),
                       '--revision', 'bdb72a42ffff']) == 2
    r = json.loads((tmp_path / 'x.json').read_text(encoding='utf-8'))
    assert r['pasa'] is False and 'otra disposición de acciones' in r['motivos'][0]


def test_114_rf137_el_mismo_dataset_se_reempaqueta_si_cambio_la_disposicion(tmp_path):
    """114:RF-137 — con la misma huella de datos, otra disposición sí se vuelve a empaquetar (la misma, no: 113:RF-155),
    y lo preparado guarda la disposición."""
    from convertersmartgrid.aplicacion.entrenamiento_remoto import (
        DatasetRepetido,
        exigir_dataset_nuevo,
        leer_preparados,
        registrar_preparado,
    )

    anterior = {'revision': 'a' * 8, 'huella': 'h' * 64, 'disposicion': 'vieja', 'ejemplos': 29}
    exigir_dataset_nuevo(anterior, huella='h' * 64, revision='b' * 8, familia='masac_obras', ejemplos=29,
                         disposicion='nueva')
    with pytest.raises(DatasetRepetido):
        exigir_dataset_nuevo(anterior, huella='h' * 64, revision='b' * 8, familia='masac_obras', ejemplos=29,
                             disposicion='vieja')
    with pytest.raises(DatasetRepetido):
        exigir_dataset_nuevo({**anterior, 'disposicion': None}, huella='h' * 64, revision='b' * 8)
    registro = tmp_path / 'preparados.json'
    registrar_preparado(registro, familia='masac_obras', origen=tmp_path, ejemplos=29, huella='h' * 64,
                        revision='b' * 8, disposicion='nueva')
    assert leer_preparados(registro)['masac_obras']['disposicion'] == 'nueva'


# ------------------------------------------------------------------ 074:RF-34, RF-35: la puerta sola de MAPPO-GAT
PAQUETE = 'c' * 64


def _red_en(carpeta: Path, semilla: int) -> dict:
    carpeta.mkdir(parents=True, exist_ok=True)
    grafo = red_sintetica(semilla, sistemas=1, sets=1, alimentadores=1, barras=6, carga_mw=0.3)
    (carpeta / 'grafo.json').write_text(json.dumps(grafo), encoding='utf-8')
    return grafo


def _traido(traidos: Path, familia: str = 'madrl_obras') -> Path:
    carpeta = traidos / familia / 'cand1'
    (carpeta / 'modelo').mkdir(parents=True)
    (carpeta / 'modelo' / 'modelo.json').write_text(json.dumps({'politica': 'gatv2', 'reglas': 'x'}), encoding='utf-8')
    (carpeta / 'candidato.json').write_text(json.dumps({'familia': familia, 'paquete': PAQUETE, 'revision': 'r1'}),
                                            encoding='utf-8')
    return carpeta


def test_074_rf34_el_sistema_apartado_queda_sellado_y_la_puerta_corre_sola(tmp_path, monkeypatch):
    """074:RF-34 — la red apartada queda sellada con su huella; la puerta de MAPPO-GAT ya no es manual: corre
    ``madrl_puerta.py aplicar`` en la GPU con las redes selladas y las del entrenamiento, y si el registro la promueve la
    instala en ``modelo_mappo`` con su familia y su versión."""
    from apoyo import cargar_herramienta

    from convertersmartgrid.adaptadores.madrl_puerta import NO_VISTOS, redes_no_vistas, sellar_no_visto
    from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
    from convertersmartgrid.aplicacion.model_registry import RegistroModelo
    from convertersmartgrid.presentacion.web import agente_sombra

    assert 'madrl_obras' not in ac.SIN_PUERTA_AUTOMATICA
    paquete = tmp_path / 'colab' / 'madrl_obras' / '20261209'
    _red_en(paquete / 'red', 1)
    _red_en(paquete / 'red' / 'sistemas' / 'S2', 2)
    _red_en(paquete / 'apartada', 3)
    huella = sellar_no_visto(paquete / 'apartada', paquete / NO_VISTOS / 'S4', proyecto='P4')
    grafos, motivo = redes_no_vistas(paquete)
    assert motivo is None and grafos == [paquete / NO_VISTOS / 'S4' / 'grafo.json'] and len(huella) == 64
    herramienta = cargar_herramienta('aprendizaje_continuo.py')
    ordenes = []

    def informe_de(orden, salida):
        ordenes.append(orden)
        salida.parent.mkdir(parents=True, exist_ok=True)
        informe = {'decision': 'pasa', 'puerta': {'motivo': 'mejora'}, 'medidas': [{'aprendido': {'costo': 7.5}}]}
        salida.write_text(json.dumps(informe), encoding='utf-8')
        return 0, informe
    monkeypatch.setattr(herramienta, '_informe_de', informe_de)
    monkeypatch.setenv('CSG_AGENTE_DATA', str(tmp_path / 'agente'))
    carpeta = _traido(tmp_path / 'traidos')
    preparados = {'madrl_obras': {'huella': PAQUETE, 'origen': str(paquete / 'red')}}
    fila = ac.puerta_local_de_traido(carpeta, registro=RegistroModelo(tmp_path / 'registro'), preparados=preparados,
                                     examinadores={'madrl_obras': herramienta._examinar_mappo})
    assert fila['status'] == 'PROMOVIDO' and fila['activado'] is True, fila
    orden = ordenes[0]
    assert orden[1].endswith('madrl_puerta.py') and orden[2] == 'aplicar'
    assert orden[orden.index('--no-vistos') + 1] == str(grafos[0])
    assert orden[orden.index('--dispositivo') + 1] == 'cuda'
    entrenadas = orden[orden.index('--entrenada') + 1:orden.index('--dispositivo')]
    assert entrenadas == [str(paquete / 'red' / 'grafo.json'), str(paquete / 'red' / 'sistemas' / 'S2' / 'grafo.json')]
    instalada = agente_sombra.carpeta_politica_obras()
    assert fila['instalado'] == str(instalada)
    assert agente_sombra.promocion_de(instalada) == {'familia': 'madrl_obras', 'version': fila['candidate_id']}
    # Una red sellada que cambia después no se usa.
    (paquete / NO_VISTOS / 'S4' / 'grafo.json').write_text('{"nodos": []}', encoding='utf-8')
    assert 'cambió después de sellarla' in redes_no_vistas(paquete)[1]


def test_074_rf35_sin_redes_selladas_queda_pendiente_con_su_motivo(tmp_path, monkeypatch):
    """074:RF-35 — sin redes no vistas selladas, o si la puerta no decide, el candidato queda pendiente con el motivo
    anotado junto a él, sin la marca de su puerta: el ciclo siguiente lo vuelve a examinar solo."""
    from apoyo import cargar_herramienta

    from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
    from convertersmartgrid.aplicacion.model_registry import RegistroModelo

    paquete = tmp_path / 'colab' / 'madrl_obras' / '20261209'
    _red_en(paquete / 'red', 1)
    herramienta = cargar_herramienta('aprendizaje_continuo.py')
    traidos = tmp_path / 'traidos'
    carpeta = _traido(traidos)
    preparados = {'madrl_obras': {'huella': PAQUETE, 'origen': str(paquete / 'red')}}
    fila = ac.puerta_local_de_traido(carpeta, registro=RegistroModelo(tmp_path / 'registro'), preparados=preparados,
                                     examinadores={'madrl_obras': herramienta._examinar_mappo})
    assert fila['status'] == 'PENDIENTE' and 'se reintenta sola' in fila['motivos'][0]
    nota = json.loads(Path(str(carpeta) + ac.SUFIJO_PENDIENTE).read_text(encoding='utf-8'))
    assert nota['motivos'] == fila['motivos']
    assert ac.candidatos_sin_puerta(traidos) == [carpeta]
    # Con la red sellada pero sin decisión de la puerta (la GPU de otro), también queda pendiente.
    from convertersmartgrid.adaptadores.madrl_puerta import NO_VISTOS, sellar_no_visto

    _red_en(paquete / 'apartada', 3)
    sellar_no_visto(paquete / 'apartada', paquete / NO_VISTOS / 'S4', proyecto='P4')
    monkeypatch.setattr(herramienta, '_informe_de', lambda _orden, _salida: (1, None))
    assert 'sin decisión' in herramienta._examinar_mappo(carpeta, {}, preparados['madrl_obras'])['reintentar']


# ------------------------------------------------------------------ 114:RF-138 a RF-140: el agente en la escalera
PROCEDENCIA = {'familia': 'madrl_obras', 'version': 'cand-7'}


def _propuesta() -> dict:
    banco = {'clase': 'condensador', 'alimentador': 'F1', 'casos': ['Con proyecto'], 'barra': 'B3', 'q_kvar': 300.0,
             'escalones': 1}
    seccion = {'clase': 'seccion', 'alimentador': 'F1', 'casos': ['Con proyecto'], 'tramos': ['L1', 'L2'],
               'tipo': {'nombre': 'AAAC 120', 'clase': 'TypLne'}}
    terna = {'clase': 'terna', 'alimentador': 'F1', 'casos': ['Con proyecto'], 'tramos': ['L3']}
    return {'procedencia': dict(PROCEDENCIA), 'obras': [
        {'agente': 'alimentador:F1', 'tipo': 'banco', 'km': 0.0, 'obra': banco},
        {'agente': 'alimentador:F1', 'tipo': 'seccion', 'km': 0.5, 'obra': seccion},
        {'agente': 'alimentador:F1', 'tipo': 'terna', 'km': 0.0, 'obra': terna},
        {'agente': 'alimentador:F2', 'tipo': 'banco', 'km': 0.0, 'obra': {**banco, 'alimentador': 'F2'}}]}


def test_114_rf138_la_propuesta_promovida_es_una_variante_mas_de_la_escalera(tmp_path, monkeypatch):
    """114:RF-138 — sin política promovida no hay propuesta (la escalera sigue como hoy); con ella, lo que propone en la
    red del oráculo es una variante más de cada alimentador, con su procedencia y sus cantidades para el costo, y la
    escalera de la web la recibe por su gancho."""
    from convertersmartgrid.adaptadores import madrl_puerta
    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.aplicacion import obras_del_agente as oda
    from convertersmartgrid.presentacion.web import agente_sombra, services
    from convertersmartgrid.presentacion.web.agente_sombra_api import registrar_rutas_agente

    monkeypatch.setenv('CSG_AGENTE_DATA', str(tmp_path / 'agente'))
    assert agente_sombra.obras_del_agente_para_la_escalera({}) is None
    carpeta = agente_sombra.carpeta_politica_obras()
    carpeta.mkdir(parents=True)
    manifiesto = madrl_puerta.manifiesto_modelo(politica='gatv2', ocultas=32, cabezas=2, parametros=OBRAS,
                                                entrenamiento=[], huella_pesos='0' * 64, acciones=CONTRATO_ACCIONES)
    (carpeta / 'modelo.json').write_text(json.dumps(manifiesto), encoding='utf-8')
    assert agente_sombra.obras_del_agente_para_la_escalera({}) is None, 'instalada en sombra, sin promover'
    (carpeta / agente_sombra.PROMOCION).write_text(json.dumps(PROCEDENCIA), encoding='utf-8')
    monkeypatch.setattr(agente_sombra, 'politica_de_obras', lambda: object())
    monkeypatch.setattr(madrl_puerta, 'obras_de_la_politica', lambda *_a, **_k: ({'costo': 1.0}, _propuesta()['obras']))
    propuesta = agente_sombra.obras_del_agente_para_la_escalera({'nodos': []})
    assert propuesta['procedencia'] == PROCEDENCIA and len(propuesta['obras']) == 4

    vs, descartes = oda.variantes_del_agente('F1', propuesta, lambda x: str(x).upper())
    assert len(vs) == 1 and vs[0].procedencia == PROCEDENCIA and vs[0].escalones == ('bancos', 'seccion')
    assert vs[0].cantidades == {'bancos': 1.0, 'seccion': 0.5} and len(vs[0].obras) == 2
    assert [d['motivo'] for d in descartes] == ['su terna no trae los km del camino']
    p = SimpleNamespace(coym_pct_anual=None, precio_perdidas_kwh=None, precio_perdidas_kw_mes=None, tasa=0.12, vida=30)
    costos = {'bancos': {'costo_unitario': 9000, 'unidad': 'u'}, 'cambio_seccion': {'costo_unitario': 30000,
                                                                                   'unidad': 'km'}}
    assert eo.costo(vs[0], costos, p, perdidas_kw=None, factor_perdidas=None)['inversion'] == pytest.approx(24000.0)
    assert oda.variantes_del_agente('F1', None) == ([], [])

    registrar_rutas_agente(SimpleNamespace(post=lambda *a, **k: (lambda f: f), get=lambda *a, **k: (lambda f: f)),
                           ws_or_404=None, submit=None)
    assert agente_sombra.obras_del_agente_para_la_escalera in services.OBRAS_DEL_AGENTE_EN_LA_ESCALERA
    assert agente_sombra.guardar_propuesta_descartada in services.AL_DESCARTAR_PROPUESTA_DEL_AGENTE
    fuente = inspect.getsource(services._preparar_oraculo)
    assert 'for proponer in OBRAS_DEL_AGENTE_EN_LA_ESCALERA' in fuente and 'oda.variantes_del_agente' in fuente


def test_114_rf139_la_elegida_del_agente_queda_trazada_con_su_modelo():
    """114:RF-139 — si DIgSILENT confirma la variante del agente, la fila lleva la familia y la versión de su modelo, y
    la elección guardada con la obra también."""
    from convertersmartgrid.aplicacion import obras_del_agente as oda
    from convertersmartgrid.presentacion.web import services

    vs, _ = oda.variantes_del_agente('F1', _propuesta())
    regla = SimpleNamespace(nombre='bancos 1×300 kvar', procedencia=None, obras=[])
    por_nombre = {vs[0].nombre: vs[0], regla.nombre: regla}
    decision = {'elegida': vs[0].nombre, 'tabla': [{'nombre': vs[0].nombre, 'maxima': True},
                                                   {'nombre': regla.nombre, 'maxima': False}]}
    r = oda.tras_digsilent('F1', decision, por_nombre)
    assert r == {'procedencia_elegida': PROCEDENCIA, 'descartes': []}
    fuente = inspect.getsource(services.obras_escalera)
    assert "fila['procedencia_elegida']" in fuente and "'procedencia': dict(v_e.procedencia)" in fuente


def test_114_rf140_lo_descartado_del_agente_queda_como_episodio(tmp_path):
    """114:RF-140 — la variante del agente que no cumple en el oráculo o que DIgSILENT no confirma se descarta con su
    motivo y queda como episodio ``propuesta_agente`` (una vez); la que cumple pero sale más cara no se descarta."""
    from convertersmartgrid.adaptadores import coordinacion_agentes as ca
    from convertersmartgrid.aplicacion import obras_del_agente as oda
    from convertersmartgrid.presentacion.web import services

    vs, _ = oda.variantes_del_agente('F1', _propuesta())
    v = vs[0]
    oraculo = oda.descartes_del_oraculo('F1', {'tabla': [{'nombre': v.nombre, 'cumple': False,
                                                          'motivos': ['B3 a 0,93 p.u.']}]}, vs)
    assert oraculo[0]['quien'] == 'oraculo' and 'B3 a 0,93 p.u.' in oraculo[0]['motivo']
    assert oda.descartes_del_oraculo('F1', {'tabla': [{'nombre': v.nombre, 'cumple': True}]}, vs) == []
    regla = SimpleNamespace(nombre='terna', procedencia=None, obras=[])
    falla = oda.tras_digsilent('F1', {'elegida': 'terna', 'tabla': [
        {'nombre': v.nombre, 'maxima': False, 'motivo': 'L1 al 112 %'}, {'nombre': 'terna', 'maxima': True}]},
        {v.nombre: v, 'terna': regla})
    assert falla['procedencia_elegida'] is None and falla['descartes'][0]['quien'] == 'digsilent'
    assert 'L1 al 112 %' in falla['descartes'][0]['motivo']
    mas_cara = oda.tras_digsilent('F1', {'elegida': 'terna', 'tabla': [{'nombre': v.nombre, 'maxima': True},
                                                                       {'nombre': 'terna', 'maxima': True}]},
                                  {v.nombre: v, 'terna': regla})
    assert mas_cara['descartes'] == []

    separacion = {'fuente': 'txt', 'empresa': 'E1', 'huella_fuente': 'a' * 64}
    almacen = ca.AlmacenEpisodios(tmp_path / 'episodios')
    ep = ca.episodio_de_propuesta_descartada(falla['descartes'][0], proyecto='P', separacion=separacion)
    assert ep['tipo'] == 'propuesta_agente' and ep['modelo'] == PROCEDENCIA and ep['quien'] == 'digsilent'
    assert almacen.guardar(ep) is True
    assert almacen.guardar(ca.episodio_de_propuesta_descartada(falla['descartes'][0], proyecto='P',
                                                               separacion=separacion)) is False
    assert len(almacen.episodios(tipo='propuesta_agente')) == 1
    with pytest.raises(ca.CoordinacionError):
        ca.episodio_de_propuesta_descartada({**oraculo[0], 'quien': 'otro'}, proyecto='P', separacion=separacion)

    registro, guardados = [], []
    ctx = SimpleNamespace(log=registro.append)
    antes = list(services.AL_DESCARTAR_PROPUESTA_DEL_AGENTE)
    services.AL_DESCARTAR_PROPUESTA_DEL_AGENTE[:] = [lambda _ws, _ctx, proyecto, d: guardados.append((proyecto, d))]
    try:
        agente: dict = {}
        services._descartar_del_agente(None, ctx, ' P ', oraculo + oraculo, agente)
    finally:
        services.AL_DESCARTAR_PROPUESTA_DEL_AGENTE[:] = antes
    assert [p for p, _d in guardados] == ['P'] and len(agente['descartes']) == 1
    assert 'se descarta' in registro[0] and 'RF-' not in registro[0]
