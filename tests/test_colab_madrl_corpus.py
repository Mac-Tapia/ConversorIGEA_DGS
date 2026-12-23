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
    from convertersmartgrid.aplicacion import catalogo_obras
    from convertersmartgrid.aplicacion import dataset_regulatorio as dr

    # 118:RF-49: sin la base de obras del equipo, que entraba en ``base_obras/`` igual que el dataset regulatorio.
    monkeypatch.setattr(catalogo_obras, 'ruta_catalogo', lambda: tmp_path / 'sin_obras' / catalogo_obras.FICHERO)
    # 113:RF-133: sin el dataset regulatorio del equipo (CSG_DATASET_REGULATORIO o CSG_FUENTES_NORMATIVAS); con la
    # suite completa entraba en ``regulatorio/`` y el paquete de un solo proyecto ya no era el de siempre.
    monkeypatch.delenv(dr.VARIABLE, raising=False)
    monkeypatch.delenv(dr.VARIABLE_FUENTES, raising=False)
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


def test_114_rf124_rf133_la_web_pide_el_coordinador_y_los_otros_sistemas_para_las_dos_familias():
    """114:RF-123, RF-124, RF-133, 113:RF-137 — ``preparar`` pasa los otros proyectos y el coordinador a las dos
    familias de red: desde la auditoría del 2026-12-08 MASAC también aprende del coordinador (antes, solo MAPPO-GAT)."""
    import inspect

    fuente = inspect.getsource(ec.preparar)
    assert 'con_coordinador=True' in fuente and 'otros=otros' in fuente


# ------------------------------------------------------------------ 113:RF-124 a RF-128: lo del PIDE en el paquete
LIMITES = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100.0,
           'transformador_max_pct': None}


def _corrida_pide(raiz: Path) -> None:
    """Una corrida del PIDE de la web (``services.pide_ejecutar``) con la red inventada del Norte: la barra dos baja y
    el tramo sobre su capacidad; un caso con otro nombre, una línea rota y dos candidatas del mismo problema."""
    from convertersmartgrid.adaptadores.madrl_pide import fila_de_candidata, lectura_del_flujo
    from convertersmartgrid.aplicacion.pide_economia import Candidata, Evaluacion

    red = REDES['Sistema Inventado Norte']
    uno, dos = list(red['nodos'])
    tramo = red['ramas'][0]['id']
    lectura = lectura_del_flujo({uno: 1.0, dos: 0.90}, kv={uno: 10.0, dos: 10.0}, lineas={tramo: 120.0})
    corrida = raiz / 'agente' / 'pide' / 'Sistema_Inventado_Norte' / '20261209_010000_abcdef'
    corrida.mkdir(parents=True)
    lineas = [{'anio': 0, 'caso': 'Sin proyecto', 'lectura': lectura},
              {'anio': 4, 'caso': 'Cargas nuevas', 'lectura': lectura},
              {'anio': 4, 'caso': 'Otro caso', 'lectura': lectura}]
    (corrida / 'lecturas.jsonl').write_text(''.join(json.dumps(x) + '\n' for x in lineas) + '{roto\n',
                                            encoding='utf-8')

    def candidata(codigo, alternativa, ci):
        return Candidata(codigo, alternativa, 'ALIM-NORTE-INVENTADO:caida_de_tension', True,
                         Evaluacion(ci, {'van': -ci}, None, {'costo_kw': ci / 10}, ['aviso de ALIM-NORTE-INVENTADO']),
                         {'crecimiento_demanda': 0.0})
    (corrida / 'candidatas.json').write_text(json.dumps({
        'pesos': {'crecimiento_demanda': 1.0}, 'limites': LIMITES,
        'candidatas': [fila_de_candidata(candidata('AL01', 'bancos', 100.0)),
                       fila_de_candidata(candidata('AL02', 'cambio_seccion', 400.0))]}), encoding='utf-8')


def test_113_rf124_rf125_rf126_el_paquete_lleva_el_diagnostico_y_las_candidatas_del_pide(entorno):
    """113:RF-124 a RF-126 — con las demostraciones del coordinador (RF-124, sus pruebas de la 114) van los ejemplos de
    diagnóstico de los casos, con la lectura de su flujo y su etiqueta, y las candidatas con su evaluación del art. 14;
    en el paquete, las barras de la etiqueta llevan el mismo seudónimo que en el grafo, nada del nombre sale, y Colab
    recalcula la recompensa con ``priorizar``, el mismo código del equipo."""
    from convertersmartgrid.adaptadores.madrl_pide import candidata_de, recompensa_por_criterio_pide

    _corrida_pide(entorno)
    ctx = _Ctx()
    datos, detalle = ec._dataset_madrl(ctx, entorno / 'p', 'Sistema Inventado Norte', con_coordinador=True)
    assert 'coordinador' in detalle
    assert detalle['pide']['diagnosticos'] == 2 and detalle['pide']['candidatas'] == 2 and not detalle['pide']['falta']
    ejemplos = [json.loads(x) for x in (datos / ec.DIAGNOSTICOS_PIDE).read_text(encoding='utf-8').splitlines()]
    assert [e['caso'] for e in ejemplos] == ['Sin proyecto', 'Cargas nuevas']
    red = REDES['Sistema Inventado Norte']
    assert ejemplos[0]['causas'] == {'caida_de_tension': [list(red['nodos'])[1]],
                                     'conductor_insuficiente': [red['ramas'][0]['id']]}
    assert 'cambio_seccion' in ejemplos[0]['alternativas']
    _m, paquete = _empaquetar(datos, entorno / 'paquetes')
    texto = _contenido(paquete / 'datos')
    for nombre in ('Inventado', 'Norte', 'Barra', 'Tramo', 'ALIM-NORTE', 'aviso de'):
        assert nombre not in texto, f'{nombre} sale a Colab'
    grafo = json.loads((paquete / 'datos' / 'grafo.json').read_text(encoding='utf-8'))
    sale = json.loads((paquete / 'datos' / ec.DIAGNOSTICOS_PIDE).read_text(encoding='utf-8').splitlines()[0])
    assert sale['causas']['caida_de_tension'][0] in grafo['nodos'], 'la etiqueta no nombra la barra del grafo'
    assert sale['causas']['caida_de_tension'][0] in sale['lectura']['flujo']['tensiones']['valores']
    assert sale['causas']['conductor_insuficiente'][0] in {r['id'] for r in grafo['ramas']}
    candidatas = json.loads((paquete / 'datos' / ec.CANDIDATAS_PIDE).read_text(encoding='utf-8'))
    problema = candidatas['candidatas'][0]['problema']
    assert problema.startswith('A') and problema.endswith(':caida_de_tension')
    filas = candidatas['candidatas']
    assert [f['codigo'][-5:] for f in filas] == ['-AL01', '-AL02'] and filas[0]['codigo'].startswith('S')
    r = recompensa_por_criterio_pide([candidata_de(f) for f in filas], {problema: filas[0]['codigo']}, candidatas['pesos'])
    assert r['por_problema'][problema]['valor'] == 1.0, 'la más barata es la elegida por la norma'
    r = recompensa_por_criterio_pide([candidata_de(f) for f in filas], {problema: filas[1]['codigo']}, candidatas['pesos'])
    assert 0 < r['por_problema'][problema]['valor'] < 1


def test_113_rf127_rf128_sin_corrida_del_pide_sale_sin_esa_parte_y_lo_descartado_se_cuenta(entorno):
    """113:RF-127, RF-128 — sin corrida del PIDE el paquete sale sin diagnóstico ni candidatas, el registro y la fila
    del panel lo dicen y el manifiesto lo lleva; con ella, la línea ilegible y el caso desconocido se cuentan."""
    import inspect

    ctx = _Ctx()
    datos, detalle = ec._dataset_madrl(ctx, entorno / 'sin', 'Sistema Inventado Norte', con_coordinador=True)
    assert detalle['pide']['falta'] == ['ejemplos de diagnóstico', 'candidatas del PIDE']
    assert not (datos / 'pide').exists()
    assert any('sin ejemplos de diagnóstico ni candidatas del PIDE' in m for m in ctx.registro)
    assert 'entra cuando se corra el PIDE' in ec._texto_pide(['Sistema Inventado Norte'])
    m = er.preparar_paquete(datos, familia='madrl_obras', revision=REV, repositorio='dueno/proyecto',
                            destino=entorno / 'paquetes', factibilidad=lambda c, f: {'factible': True},
                            opcionales={'pide': detalle['pide']})
    assert m['opcionales']['pide']['falta'] == ['ejemplos de diagnóstico', 'candidatas del PIDE']
    assert "'pide'" in inspect.getsource(ec.preparar), 'la web no pasa lo del PIDE al manifiesto'
    _corrida_pide(entorno)
    ctx = _Ctx()
    _datos, detalle = ec._dataset_madrl(ctx, entorno / 'con', 'Sistema Inventado Norte', con_coordinador=True)
    assert detalle['pide']['fuera'] == {'lecturas_ilegibles': 1, 'caso_desconocido': 1, 'sin_limites': 0}
    assert any('no entran: 1 lecturas ilegibles, 1 caso desconocido' in m for m in ctx.registro)
    assert 'con el diagnóstico y las candidatas del PIDE' in ec._texto_pide(['Sistema Inventado Norte'])

def test_113_rf125_rf126_el_pide_de_la_web_deja_las_lecturas_y_las_candidatas_para_los_agentes(tmp_path):
    """113:RF-125, RF-126 — el guion del PIDE añade la lectura compacta de cada caso al fichero que pide la web (sin el
    nombre de las barras ni el balance por alimentador) y la web guarda las candidatas con los pesos y los límites; sin
    fichero, el guion no escribe nada."""
    from apoyo import cargar_herramienta
    from convertersmartgrid.aplicacion.pide_economia import Candidata, Evaluacion
    from convertersmartgrid.presentacion.web import services

    pf = cargar_herramienta('pide_pf.py', 'pide_pf_guion', tools_en_path=True)
    barra = 'ElmTerm:Red\\Sistema Inventado\\SED CLIENTE.ElmTerm'
    lectura = {'topologia': {'barras': {barra: {'nombre': 'SED CLIENTE', 'kv': 10.0}}},
               'flujo': {'tensiones': {'valores': {barra: 0.9}, 'sin_tension': []},
                         'cargabilidad': {'valores': {'lineas': {}, 'transformadores': {}}},
                         'balance': {'fp_cabeceras': {'ALIMENTADOR INVENTADO': 0.8}}}}
    ruta = tmp_path / 'lecturas.jsonl'
    pf._guardar_lectura({'lecturas_agentes': str(ruta)}, 4, 'cargas', lectura)
    pf._guardar_lectura({}, 4, 'sin', lectura)
    filas = [json.loads(x) for x in ruta.read_text(encoding='utf-8').splitlines()]
    assert [(f['anio'], f['caso']) for f in filas] == [(4, 'Cargas nuevas')]
    assert 'SED CLIENTE"' not in json.dumps(filas[0]) and 'ALIMENTADOR' not in json.dumps(filas[0])
    assert filas[0]['lectura']['topologia']['barras'] == {barra: {'kv': 10.0}}
    c = Candidata('AL01', 'bancos', 'X:caida_de_tension', True, Evaluacion(1.0, {}, None, {}), {})
    avisos: list[str] = []
    services._candidatas_para_los_agentes(tmp_path, [c], {'crecimiento_demanda': 1.0}, LIMITES, avisos)
    guardado = json.loads((tmp_path / 'candidatas.json').read_text(encoding='utf-8'))
    assert guardado['limites'] == LIMITES and guardado['candidatas'][0]['codigo'] == 'AL01' and not avisos

def test_113_rf125_rf126_el_entrenamiento_aprende_el_diagnostico_y_la_elegida_del_pide(tmp_path):
    """113:RF-125, RF-126 — ``--pide`` en las órdenes de las dos familias; con la carpeta del paquete, el diagnóstico
    aprendido acierta en los ejemplos que no vio y cada problema lleva la elegida por los criterios del PIDE; sin ella,
    se dice y el entrenamiento sigue."""
    from convertersmartgrid.adaptadores import madrl_pide as mp

    for familia in ('madrl_obras', 'masac_obras'):
        assert '--pide {datos}/pide' in er.FAMILIAS[familia]['entrenar'], familia
    carpeta = tmp_path / 'pide'
    carpeta.mkdir()
    ejemplos = []
    for i in range(10):
        b = f'ElmTerm:{i:016x}'
        # De 0,85 a 1,12 p.u.: bajas, normales y sobretensiones; los apartados (el 5.º y el 10.º) no caen en el umbral.
        lectura = mp.lectura_del_flujo({b: 0.85 + 0.03 * i, f'ElmTerm:{i + 100:016x}': 1.0},
                                       kv={b: 10.0, f'ElmTerm:{i + 100:016x}': 10.0})
        ejemplos.append({'anio': 0, 'lectura': lectura, **mp.ejemplo_de_diagnostico('Sin proyecto', lectura, LIMITES)})
    (carpeta / mp.FICHERO_DIAGNOSTICOS).write_text(''.join(json.dumps(e) + '\n' for e in ejemplos), encoding='utf-8')
    r = mp.lo_del_pide_del_paquete(carpeta)
    assert r['diagnostico']['ejemplos'] == 10 and r['diagnostico']['validacion'] == 2
    assert 0.94 < r['diagnostico']['limites']['tension_min_pu'] < 1.0       # entre la peor que cumple y la mejor baja
    assert r['diagnostico']['f1_medio'] == 1.0
    assert r['candidatas']['candidatas'] == 0 and 'sin candidatas' in mp.lineas_del_pide(r)[1]
    assert mp.lo_del_pide_del_paquete(tmp_path / 'no_esta') == {'usado': False, 'motivo': 'el paquete no trae lo del PIDE'}
    assert mp.lineas_del_pide({'usado': False, 'motivo': 'x'}) == ['PIDE: no se usa (x)']

def test_113_rf123_con_cuatro_sistemas_uno_se_queda_sin_ver_en_el_equipo(entorno, monkeypatch):
    """113:RF-123 (114:RF-122) — con los cuatro sistemas, entrenan tres y el último de los otros se reserva: su red no
    sale (ni su carpeta, ni su nombre), el índice dice su seudónimo y su huella, y qué proyecto es queda solo en el
    equipo, fuera del paquete; con tres sistemas, todos entrenan (la prueba de arriba)."""
    monkeypatch.setitem(REDES, 'Sistema Inventado Oeste', _red('Sistema Inventado Oeste'))
    ctx = _Ctx()
    datos, detalle = ec._dataset_madrl(ctx, entorno / 'cuatro', 'Sistema Inventado Norte',
                                       otros=['Sistema Inventado Sur', 'Sistema Inventado Este',
                                              'Sistema Inventado Oeste'])
    indice = json.loads((datos / 'sistemas.json').read_text(encoding='utf-8'))
    assert len(indice['sistemas']) == 3 and detalle['sistema_reservado'] == indice['reservado']['seudonimo']
    reservado = indice['reservado']['seudonimo']
    assert not (datos / 'sistemas' / reservado).exists()
    assert all('proyecto' not in s for s in indice['sistemas'])
    local = json.loads((entorno / 'cuatro' / 'reservado.json').read_text(encoding='utf-8'))
    sello = local.pop('sello_local')
    assert local == {'proyecto': 'Sistema Inventado Oeste', 'seudonimo': reservado,
                     'huella': indice['reservado']['huella']}
    # 074:RF-34: su red queda en el equipo, fuera de lo que sale, sellada antes de entrenar para la puerta automática.
    from convertersmartgrid.adaptadores.madrl_puerta import redes_no_vistas
    grafos, motivo = redes_no_vistas(entorno / 'cuatro')
    assert motivo is None and [g.parent.name for g in grafos] == [reservado]
    assert json.loads((grafos[0].parent / 'sello.json').read_text(encoding='utf-8'))['huella'] == sello
    assert any('se queda en el equipo, sin ver' in m for m in ctx.registro)
    _m, paquete = _empaquetar(datos, entorno / 'paquetes')
    assert 'Oeste' not in _contenido(paquete / 'datos')

def test_114_rf158_si_la_red_elegida_no_llega_a_norma_entrena_como_principal_la_siguiente(entorno):
    """114:RF-158 — el 21-12 el paquete de MASAC cayó entero porque la red del proyecto elegido no llegaba a norma,
    aunque el otro sistema sí llegaba. La elegida se aparta como cualquier otro sistema (RF-34), con su seudónimo y sin
    su nombre en el registro, y la primera de las demás pasa a ser la principal."""
    ctx = _Ctx()
    datos, detalle = ec._dataset_madrl(ctx, entorno / 'rota', 'Sistema Inventado Imposible', con_episodios=True,
                                       otros=['Sistema Inventado Sur', 'Sistema Inventado Este'],
                                       familia='masac_obras')
    assert 'Imposible' not in (datos / 'grafo.json').read_text(encoding='utf-8')
    indice = json.loads((datos / 'sistemas.json').read_text(encoding='utf-8'))
    assert [s['principal'] for s in indice['sistemas']] == [True, False]
    assert len(indice['fuera']) == 1 and indice['fuera'][0]['seudonimo'].startswith('S')
    assert detalle['sistemas_fuera'] == indice['fuera']
    assert any('no llega a norma' in m and 'principal' in m for m in ctx.registro)
    assert not any('Imposible' in m or 'Sur' in m for m in ctx.registro), 'el registro lista proyectos'
