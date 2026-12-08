"""Con qué sale a Colab el MADRL y qué se usa al volver: 114:RF-113, RF-123 y RF-124 (tarjeta c6, T57 y T61).

Usuario (2026-12-07): «los MADRL deben entrenar con 4 sistemas eléctricos», «ya existen muchas obras en los PIDE; ahí
busca e implementa para el entrenamiento de los MADRL» y «el conversor aplicará las lecciones aprendidas […]; esto mismo
debe ser aplicado para el entrenamiento de MADRL, ya que tomará el control». Estas pruebas arman el paquete con redes y
carteras sintéticas (ningún sistema, alimentador ni empresa real), sin GPU, sin Drive y sin DIgSILENT.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion import entrenamiento_remoto as er
from convertersmartgrid.dominio import reglas_conversor as rc
from convertersmartgrid.presentacion.web import agente_sombra
from convertersmartgrid.presentacion.web import entrenar_colab as ec

REV = 'd' * 40
SAL = b'sal-sintetica-de-prueba'


def _red(nombre: str) -> dict:
    """Una red sintética con las rutas de DIgSILENT de un sistema inventado: el paquete debe quitarles el nombre."""
    barra = f'ElmTerm:Red\\{nombre}\\Barra Uno.ElmTerm'
    otra = f'ElmTerm:Red\\{nombre}\\Barra Dos.ElmTerm'
    return {'nodos': {barra: {'v': 1.0, 'fuente': True}, otra: {'v': 0.97}},
            'ramas': [{'id': f'ElmLne:Red\\{nombre}\\Tramo Uno.ElmLne', 'desde': barra, 'hasta': otra, 'km': 1.5}]}


REDES = {'Sistema Inventado Norte': _red('Sistema Inventado Norte'),
         'Sistema Inventado Sur': _red('Sistema Inventado Sur'),
         'Sistema Inventado Este': _red('Sistema Inventado Este'),
         'Sistema Inventado Imposible': _red('Sistema Inventado Imposible')}


class _Ctx:
    def __init__(self) -> None:
        self.registro: list[str] = []

    def log(self, mensaje: str) -> None:
        self.registro.append(mensaje)


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    """Las redes del gemelo, la sal y el almacén de los agentes, todo en temporales."""
    monkeypatch.setattr(ec, '_grafo_del_gemelo', lambda proyecto: json.loads(json.dumps(REDES[proyecto])))
    monkeypatch.setattr(er, '_sal_colab', lambda: SAL)
    # 114:RF-34: la factibilidad de verdad corre la escalera; aquí la del sistema «Imposible» no llega a norma, y su
    # motivo cita al agente dentro de la frase, como el de ``factibilidad_obras`` (revisión del 07-12).
    monkeypatch.setattr(ec, '_factibilidad', lambda: lambda carpeta, familia: (
        {'factible': False, 'sin_accion': [{'agente': 'x'}],
         'motivo': 'no sale a Colab: 1 violación sin ninguna acción que la corrija; p. ej. '
                   'ElmCoup:Red\\Sistema Inventado Imposible\\XX101_CAB.ElmCoup con subtensión en máxima'}
        if 'Imposible' in (carpeta / 'grafo.json').read_text(encoding='utf-8') else {'factible': True}))
    monkeypatch.setattr(agente_sombra, 'raiz_agente', lambda: tmp_path / 'agente')
    return tmp_path


def _empaquetar(datos: Path, destino: Path, familia: str = 'madrl_obras') -> tuple[dict, Path]:
    m = er.preparar_paquete(datos, familia=familia, revision=REV, repositorio='dueno/proyecto', destino=destino,
                            factibilidad=lambda c, f: {'factible': True})
    return m, destino / f"{familia}_{REV[:8]}_{m['huella'][:8]}"


def _contenido(paquete: Path) -> str:
    return '\n'.join(p.read_text(encoding='utf-8') for p in sorted(paquete.rglob('*')) if p.is_file())


# ------------------------------------------------------------------ RF-123: las redes de varios sistemas
def test_114_rf123_el_paquete_de_madrl_lleva_un_grafo_por_sistema_con_su_seudonimo(entorno):
    """114:RF-123 — con varios proyectos, el elegido sigue arriba (la orden de ``FAMILIAS`` no cambia) y cada otro va
    en ``sistemas/<seudónimo>/`` con su huella (la ``huella_grafo`` de la puerta, sobre la red que sale); uno que no
    llega a norma no sale y se dice; ningún nombre sale, ni en el paquete ni en el registro, tampoco por el aviso de
    «sin episodios» (el camino de ``preparar``, con el almacén vacío) ni por el motivo de la factibilidad."""
    from convertersmartgrid.adaptadores.madrl_puerta import huella_grafo

    ctx = _Ctx()
    datos, detalle = ec._dataset_madrl(ctx, entorno / 'uno', 'Sistema Inventado Norte', con_episodios=True,
                                       otros=['Sistema Inventado Sur', 'Sistema Inventado Este',
                                              'Sistema Inventado Imposible', 'Sistema Inventado Norte'])
    indice = json.loads((datos / 'sistemas.json').read_text(encoding='utf-8'))
    assert indice['schema'] == ec.ESQUEMA_SISTEMAS
    assert [s['principal'] for s in indice['sistemas']] == [True, False, False]
    assert indice['sistemas'][0]['carpeta'] == '.'
    for s in indice['sistemas'][1:]:
        assert s['seudonimo'].startswith('S') and (datos / s['carpeta'] / 'grafo.json').is_file()
    assert len({s['seudonimo'] for s in indice['sistemas']}) == 3 and len({s['huella'] for s in indice['sistemas']}) == 3
    assert len(indice['fuera']) == 1 and indice['fuera'][0]['violaciones_sin_accion'] == 1
    assert [s['seudonimo'] for s in detalle['sistemas']] == [s['seudonimo'] for s in indice['sistemas']]
    assert any('no tiene episodios de la escalera' in m for m in ctx.registro), 'no pasó por el aviso de episodios'
    assert not any('Sur' in m or 'Este' in m or 'Imposible' in m for m in ctx.registro), 'el registro lista proyectos'
    _m, paquete = _empaquetar(datos, entorno / 'paquetes')
    texto = _contenido(paquete / 'datos')
    for nombre in ('Inventado', 'Norte', 'Sur', 'Este', 'Imposible', 'Barra', 'Tramo', 'XX101'):
        assert nombre not in texto, f'{nombre} sale a Colab'
    for s in indice['sistemas']:
        sale = json.loads((paquete / 'datos' / s['carpeta'] / 'grafo.json').read_text(encoding='utf-8'))
        assert s['huella'] == huella_grafo(sale), 'la huella del índice no es la que sella la puerta'
    assert (paquete / 'datos' / 'grafo.json').is_file(), 'la orden de entrenamiento lee {datos}/grafo.json'
    assert er.orden_de_entrenamiento('madrl_obras', datos='D', salida='S').count('--grafo D/grafo.json') == 1


def test_114_rf123_con_un_solo_proyecto_el_paquete_es_el_de_siempre_y_con_la_misma_semilla_el_mismo(entorno):
    """114:RF-123 — sin otros proyectos no hay ``sistemas.json`` ni ``sistemas/``; y el mismo pedido da los mismos
    ficheros byte a byte (determinismo), también con varios sistemas."""
    datos, detalle = ec._dataset_madrl(_Ctx(), entorno / 'solo', 'Sistema Inventado Norte')
    assert sorted(p.name for p in datos.iterdir()) == ['grafo.json'] and 'sistemas' not in detalle
    a, _ = ec._dataset_madrl(_Ctx(), entorno / 'a', 'Sistema Inventado Norte', otros=['Sistema Inventado Sur'])
    b, _ = ec._dataset_madrl(_Ctx(), entorno / 'b', 'Sistema Inventado Norte', otros=['Sistema Inventado Sur'])
    ficheros = sorted(p.relative_to(a).as_posix() for p in a.rglob('*') if p.is_file())
    assert ficheros == sorted(p.relative_to(b).as_posix() for p in b.rglob('*') if p.is_file())
    assert all((a / f).read_bytes() == (b / f).read_bytes() for f in ficheros)


def test_114_rf123_otro_proyecto_sin_red_en_el_gemelo_se_dice_antes_de_preparar(entorno, monkeypatch):
    """114:RF-123 — cada otro proyecto se comprueba como el elegido; una familia que no es de red no acepta varios."""
    from convertersmartgrid.presentacion.web.requisitos import UserError

    monkeypatch.setattr(ec, '_proyectos_con_red', lambda: ['Sistema Inventado Norte'])
    monkeypatch.setattr(er, 'carpeta_drive', lambda environ=None: entorno / 'drive')
    with pytest.raises(UserError, match='Sistema Inventado Sur'):
        ec._exigir(None, 'madrl_obras', 'Sistema Inventado Norte', ['Sistema Inventado Sur'])
    assert ec._exigir(None, 'madrl_obras', 'Sistema Inventado Norte', [])['listo']
    familia = 'pinn_gemelo'
    assert familia in er.FAMILIAS and familia not in ec.RED_DEL_GEMELO
    monkeypatch.setattr(ec, '_fila', lambda ws, f, proyectos: {'falta': None, 'listo': True, 'proyectos': []})
    with pytest.raises(UserError, match='no entrena con la red de varios proyectos'):
        ec._exigir(None, familia, None, ['X'])
    assert ec._exigir(None, familia, None, [])['listo']


# ------------------------------------------------------------------ RF-113: la huella de las reglas
def test_114_rf113_el_paquete_lleva_la_huella_de_las_reglas_y_un_candidato_con_otra_no_se_trae(entorno):
    """114:RF-113 — el manifiesto del paquete de obras lleva ``reglas_conversor.huella()``; el candidato que vuelve de
    un paquete con otra huella se rechaza diciendo las dos; con la misma, se trae."""
    datos, _ = ec._dataset_madrl(_Ctx(), entorno / 'r', 'Sistema Inventado Norte')
    m, _paquete = _empaquetar(datos, entorno / 'paquetes')
    assert m['reglas'] == rc.huella()
    candidato = entorno / 'candidato'
    (candidato / 'modelo').mkdir(parents=True)
    (candidato / 'modelo' / 'modelo.json').write_text('{}', encoding='utf-8')
    (candidato / 'candidato.json').write_text(json.dumps(er.manifiesto_candidato(
        familia='madrl_obras', revision=REV, paquete=m['huella'], semilla=11, entorno={}, hiperparametros={},
        metricas={}, carpeta=candidato)), encoding='utf-8')
    assert er.verificar_candidato(candidato, revision=REV, paquetes={m['huella']: m})['familia'] == 'madrl_obras'
    viejo = {**m, 'reglas': '0' * 16}
    with pytest.raises(er.CandidatoRechazado, match=f"huella {'0' * 16}.*{rc.huella()}"):
        er.verificar_candidato(candidato, revision=REV, paquetes={m['huella']: viejo})


def test_114_rf113_una_politica_con_otra_huella_no_se_usa_y_se_dice_por_que(tmp_path, monkeypatch):
    """114:RF-113 — la web (``exigir_politica_de_obras``) y la carga de la MAPPO-GAT (``cargar_mappo``, la de la
    puerta) rechazan una política sin huella o con otra, con su motivo; la del registro de hoy se usa."""
    from convertersmartgrid.adaptadores import madrl_obras as mo
    from convertersmartgrid.adaptadores import madrl_politica as mp
    from convertersmartgrid.presentacion.web.requisitos import UserError

    assert mo.motivo_de_reglas({'reglas': rc.huella()}) is None
    assert 'antes del registro' in mo.motivo_de_reglas({})
    assert 'huella 1234' in mo.motivo_de_reglas({'reglas': '1234'})
    with pytest.raises(mo.EntornoError, match='vuelva a entrenarla'):
        mo.exigir_reglas({'reglas': '1234'})
    base = {'observacion': mp.OBSERVACION, 'acciones': mo.CONTRATO_ACCIONES}
    monkeypatch.setattr(agente_sombra, 'carpeta_politica_obras', lambda: tmp_path)
    for manifiesto, sale in (({**base, 'reglas': '1234'}, 'huella 1234'), (base, 'antes del registro')):
        (tmp_path / 'modelo.json').write_text(json.dumps(manifiesto), encoding='utf-8')
        with pytest.raises(UserError, match=sale):
            agente_sombra.exigir_politica_de_obras()
    (tmp_path / 'modelo.json').write_text(json.dumps({**base, 'reglas': rc.huella()}), encoding='utf-8')
    assert agente_sombra.exigir_politica_de_obras() == tmp_path
    gat = {'politica': 'gatv2', 'observacion': mp.OBSERVACION, 'tipos_obra': list(mp.TIPOS_OBRA),
           'magnitudes_obra': list(mp.MAGNITUDES_OBRA), 'reglas': '1234'}
    with pytest.raises(mp.PoliticaError, match='huella 1234'):       # antes de abrir los pesos o torch
        mp.cargar_mappo(tmp_path, gat)


def test_114_rf113_lo_que_entrena_deja_la_huella_de_las_reglas_en_su_manifiesto():
    """114:RF-113 — ``manifiesto_modelo`` (MAPPO-GAT, el que guarda ``madrl_entrenar.py``) lleva la huella del registro
    del código que entrenó; ``guardar_masac`` la pone igual (se comprueba en su código, sin abrir torch)."""
    import inspect

    from convertersmartgrid.adaptadores import masac_politica
    from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
    from convertersmartgrid.adaptadores.madrl_puerta import manifiesto_modelo

    p = ParametrosObras(tension_min_pu=0.95, tension_max_pu=1.05, cargabilidad_max_pct=100.0, banco_mvar=0.3,
                        costo_banco=1.0)
    m = manifiesto_modelo(politica='gatv2', ocultas=8, cabezas=1, parametros=p, entrenamiento=[], huella_pesos='x')
    assert m['reglas'] == rc.huella()
    assert "'reglas': reglas_conversor.huella()" in inspect.getsource(masac_politica.guardar_masac)


# ------------------------------------------------------------------ RF-124: las demostraciones del coordinador
def _cartera(etiqueta, empresa, alimentador, anio, obras, *, libro='cartera_inventada.xlsx'):
    return {'schema': 'convertersmartgrid-agent-episode-v1', 'tipo': 'obras', 'alimentador': alimentador,
            'proyecto': f'PIDE {empresa}', 'anio_casos': anio, 'resultado': 'con_obra',
            'separacion': {'fuente': 'pide', 'empresa': empresa}, 'procedencia': {'etiqueta': etiqueta},
            'elegida': {'obras': obras, 'inversion': 1000.0, 'anios': [anio]}, 'cita': {'libro': libro, 'fila': 7}}


def test_114_rf124_el_paquete_lleva_las_demostraciones_del_coordinador_con_seudonimos(entorno):
    """114:RF-124 — las carteras de PIDE del almacén salen como demostraciones del coordinador, con su peso (1 el
    aprobado, 0,5 el anterior; la referencia no), con seudónimos para empresa, alimentador, proyecto y libro; el mismo
    alimentador de dos empresas lleva seudónimos distintos y nada del nombre real sale en el paquete."""
    almacen = entorno / 'agente' / 'episodios' / 'pide'
    almacen.mkdir(parents=True)
    filas = [_cartera('pide_aprobado', 'EMPRESA INVENTADA UNO', '0101', 2029, [{'familia': 'nuevo_alimentador'}]),
             _cartera('pide_anterior', 'EMPRESA INVENTADA UNO', 'AL-2', 2023,
                      [{'nombre': 'Instalación de banco de condensadores'}]),
             _cartera('pide_referencia', 'EMPRESA INVENTADA UNO', 'AL-3', 2030, [{'familia': 'cambio_tension'}]),
             _cartera('pide_aprobado', 'EMPRESA INVENTADA DOS', '101', 2028, [{'familia': 'remodelacion'}])]
    (almacen / 'empresas.jsonl').write_text(''.join(json.dumps(f) + '\n' for f in filas), encoding='utf-8')
    ctx = _Ctx()
    datos, detalle = ec._dataset_madrl(ctx, entorno / 'c', 'Sistema Inventado Norte', con_coordinador=True)
    assert detalle['coordinador']['demostraciones'] == 3 and detalle['coordinador']['otras_etiquetas'] == 1
    demos = [json.loads(x) for x in (datos / ec.DEMOSTRACIONES_COORDINADOR).read_text(encoding='utf-8').splitlines()]
    assert [d['peso'] for d in demos] == [1.0, 0.5, 1.0]
    assert demos[0]['familias'] == ['nuevo_alimentador'] and demos[0]['causas'] and demos[0]['anio'] == 2029
    assert demos[0]['alimentador'] != demos[2]['alimentador'], 'el 101 de dos empresas no es el mismo alimentador'
    assert demos[0]['empresa'] == demos[1]['empresa'] != demos[2]['empresa']
    assert all(d['alimentador'].startswith('A') and d['empresa'].startswith('E') for d in demos)
    assert demos[0]['cita']['fila'] == 7 and demos[0]['cita']['libro'].startswith('L')
    assert any('3 demostraciones del coordinador' in m for m in ctx.registro)
    _m, paquete = _empaquetar(datos, entorno / 'paquetes')
    texto = _contenido(paquete / 'datos')
    for nombre in ('EMPRESA', 'INVENTADA', 'AL-2', '0101', 'cartera_inventada', 'PIDE '):
        assert nombre not in texto, f'{nombre} sale a Colab'
    assert (paquete / 'datos' / ec.DEMOSTRACIONES_COORDINADOR).is_file()


def test_114_rf124_sin_carteras_el_paquete_sale_sin_demostraciones_y_se_dice(entorno):
    """114:RF-124 — sin episodios de antecedentes en el almacén, el paquete sale igual, sin el fichero, y se dice."""
    ctx = _Ctx()
    datos, detalle = ec._dataset_madrl(ctx, entorno / 'v', 'Sistema Inventado Norte', con_coordinador=True)
    assert detalle['coordinador']['demostraciones'] == 0
    assert not (datos / ec.DEMOSTRACIONES_COORDINADOR).exists()
    assert any('sin demostraciones' in m for m in ctx.registro)


def test_114_rf124_la_web_pide_el_coordinador_y_los_otros_sistemas_solo_para_madrl():
    """114:RF-123, RF-124 — ``preparar`` pasa los otros proyectos a las dos familias de red y el coordinador solo a la
    MAPPO-GAT (MASAC no tiene coordinador de cartera)."""
    import inspect

    fuente = inspect.getsource(ec.preparar)
    assert "con_coordinador=familia == 'madrl_obras'" in fuente and 'otros=otros' in fuente
