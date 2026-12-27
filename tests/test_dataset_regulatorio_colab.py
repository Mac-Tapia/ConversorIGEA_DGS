"""El dataset regulatorio de todas las distribuidoras en los paquetes de Colab y quién lo usa (113:RF-133 a RF-136,
114:RF-130 y RF-131).

Usuario, 2026-12-08: «¿dónde están los datasets que se hicieron de las descargas de Osinergmin de todas las empresas?»:
estaban en el equipo y ningún paquete los llevaba. Todo con concesionarias, cortes y cifras inventadas.
"""
from __future__ import annotations

import json

import numpy as np
import pytest

from convertersmartgrid.aplicacion import dataset_regulatorio as dr
from convertersmartgrid.dominio.retraso_obras import ANIOS_MAX, DistribucionRetraso, RetrasoError, validar
from convertersmartgrid.dominio.supervision_pit import FilaCumplimiento, Informe

SAL = b'sal-de-prueba-regulatorio-0812'
#: Seis concesionarias inventadas; una es «de prueba» (solo examina, 116:RF-19).
EMPRESAS = ('ALFA NORTE', 'BETA SUR', 'GAMMA CENTRO', 'DELTA ORIENTE', 'EPSILON LITORAL', 'ZETA ANDINA')
PRUEBA = 'ZETA ANDINA'


def _informes() -> list[Informe]:
    """Dos cortes por empresa: lo previsto para 2023 a los 0 y a los 24 meses de vencido, y un factor de frenaje que
    nombra a la empresa, a otra y a una subestación, con el cuadro del PDF pegado detrás."""
    out = []
    for corte, servicio in (('2023-12', 1), ('2025-12', 3)):
        inf = Informe(f'informe_{corte}.pdf', '2021-2025', corte)
        for i, e in enumerate(EMPRESAS):
            clave = e.replace(' ', '')
            inf.filas.append(FilaCumplimiento(clave, '2021-2025', corte, 2023, 4, min(servicio + i % 2, 4)))
            otra = EMPRESAS[(i + 1) % len(EMPRESAS)].title()
            inf.frenaje.append({'empresa': clave, 'corte': corte,
                                'factor': f'{e.title()} espera la firma de {otra} para la SET Rio Claro existente '
                                          f'En Servicio 1 25% En Ejecución 3 75% {e}'})
        out.append(inf)
    return out


def _dataset(destino, *, marca: bool = True):
    datos = dr.construir(_informes(), sal=SAL, prueba=[PRUEBA])
    if not marca:
        datos = {k: v for k, v in datos.items() if k != 'frenaje_sin_nombres'}
    dr.escribir(datos, destino)
    return destino


# ------------------------------------------------------------------------------ 113:RF-133: dónde está y qué sale
def test_113_rf133_el_vigente_es_el_mas_reciente_integro(tmp_path, monkeypatch):
    """113:RF-133 — ``CSG_DATASET_REGULATORIO`` (o, sin ella, ``CSG_FUENTES_NORMATIVAS``) guarda varios datasets: manda
    el más reciente que pasa sus huellas; uno roto se salta; sin ninguno, nada."""
    import os
    viejo = _dataset(tmp_path / 'dataset_regulatorio_20261201')
    nuevo = _dataset(tmp_path / 'dataset_regulatorio_20261208')
    os.utime(viejo, (1, 1))
    assert dr.vigente({dr.VARIABLE: str(tmp_path)}) == nuevo
    (nuevo / 'cumplimiento_entrenamiento.jsonl').write_text('{}\n', encoding='utf-8')     # a medio copiar
    assert dr.vigente({dr.VARIABLE: str(tmp_path)}) == viejo
    assert dr.vigente({dr.VARIABLE_FUENTES: str(tmp_path)}) == viejo
    assert dr.vigente({dr.VARIABLE: str(viejo)}) == viejo                       # la carpeta del dataset, también
    assert dr.vigente({dr.VARIABLE: str(tmp_path / 'no_existe')}) is None
    assert dr.vigente({}) is None


def test_113_rf133_sale_entrenamiento_y_validacion_y_la_prueba_se_queda(tmp_path):
    """113:RF-133, 116:RF-19 — el paquete lleva entrenamiento y validación con sus filas tal cual; la empresa de
    prueba no sale, ninguna empresa está en dos particiones y cada una va con su seudónimo."""
    origen = _dataset(tmp_path / 'dataset_regulatorio_x')
    m = dr.copiar_para_colab(origen, tmp_path / 'paquete' / 'regulatorio')
    salida = tmp_path / 'paquete' / 'regulatorio'
    assert sorted(p.name for p in salida.iterdir()) == sorted(
        [*(f'{t}_{p}.jsonl' for t in dr.CAMPOS for p in dr.PARTICIONES_COLAB), dr.MANIFIESTO_COLAB])
    texto = ''.join(p.read_text(encoding='utf-8') for p in salida.iterdir())
    for e in EMPRESAS:
        assert e not in texto and e.title() not in texto and e.replace(' ', '') not in texto
    prueba = dr.seudonimo(PRUEBA.replace(' ', ''), SAL)
    assert prueba not in texto, 'la empresa de prueba se queda en el equipo'
    assert m['resumen']['en_el_equipo']['prueba']['cumplimiento'] > 0
    leidos = dr.leer_de_colab(salida)
    empresas = {p: {f['empresa'] for t in leidos.values() for f in t[p]} for p in dr.PARTICIONES_COLAB}
    assert empresas['entrenamiento'] and not empresas['entrenamiento'] & empresas['validacion']
    assert sum(len(v) for v in leidos['cumplimiento'].values()) == sum(m['resumen']['filas']['cumplimiento'].values())


def test_113_rf133_un_dataset_que_no_puede_salir_no_sale(tmp_path):
    """113:RF-133 — una fila sin seudónimo, un campo sin revisar o una empresa en dos particiones paran la copia."""
    origen = _dataset(tmp_path / 'd')

    def reescribir(nombre, cambiar):
        ruta = origen / nombre
        filas = [json.loads(l) for l in ruta.read_text(encoding='utf-8').splitlines()]
        filas = cambiar(filas)
        ruta.write_text(''.join(json.dumps(f, ensure_ascii=False) + '\n' for f in filas), encoding='utf-8')
        m = json.loads((origen / dr.MANIFIESTO).read_text(encoding='utf-8'))
        m['ficheros'][nombre]['sha256'] = dr._sha_fichero(ruta)
        m['sha256'] = dr.hashlib.sha256(json.dumps(m['ficheros'], sort_keys=True).encode()).hexdigest()
        (origen / dr.MANIFIESTO).write_text(json.dumps(m), encoding='utf-8')

    reescribir('frenaje_validacion.jsonl', lambda fs: [{**fs[0], 'empresa': 'BETA SUR'}, *fs[1:]])
    with pytest.raises(dr.DatasetRegulatorioError, match='seudónimo'):
        dr.copiar_para_colab(origen, tmp_path / 'p1')
    origen = _dataset(tmp_path / 'd2')
    reescribir('cumplimiento_entrenamiento.jsonl', lambda fs: [{**fs[0], 'nombre': 'x'}, *fs[1:]])
    with pytest.raises(dr.DatasetRegulatorioError, match='campos sin revisar'):
        dr.copiar_para_colab(origen, tmp_path / 'p2')
    origen = _dataset(tmp_path / 'd3')
    val = json.loads((origen / 'cumplimiento_validacion.jsonl').read_text(encoding='utf-8').splitlines()[0])
    reescribir('cumplimiento_entrenamiento.jsonl', lambda fs: [*fs, val])
    with pytest.raises(dr.DatasetRegulatorioError, match='a la vez'):
        dr.copiar_para_colab(origen, tmp_path / 'p3')


# ----------------------------------------------------------------- 113:RF-136: el texto libre, sin nombres reales
def test_113_rf136_el_frenaje_sin_nombres_de_empresas_ni_de_instalaciones():
    """113:RF-136 — revisión del 2026-12-08: el texto de los factores traía la concesionaria, otra concesionaria, la
    subestación y el cuadro del PDF. Ahora cada empresa va con su seudónimo y la instalación con uno suyo."""
    datos = dr.construir(_informes(), sal=SAL, prueba=[PRUEBA])
    assert datos['frenaje_sin_nombres'] == dr.FRENAJE_SIN_NOMBRES
    for f in datos['frenaje']:
        for e in EMPRESAS:
            assert e.lower() not in f['factor'].lower(), f['factor']
        assert 'Rio Claro' not in f['factor'] and 'En Servicio' not in f['factor']
        assert f['factor'].startswith(f['empresa']) and 'SET INST_' in f['factor']


def test_113_rf136_un_dataset_sin_limpiar_saca_solo_el_cumplimiento(tmp_path):
    """113:RF-136 — un dataset construido antes de la limpieza (sin su marca) saca el cumplimiento, que son cifras con
    seudónimo, y deja el frenaje en el equipo diciendo por qué."""
    origen = _dataset(tmp_path / 'viejo', marca=False)
    m = dr.copiar_para_colab(origen, tmp_path / 'p')
    assert m['resumen']['filas']['frenaje'] == {'entrenamiento': 0, 'validacion': 0}
    assert m['resumen']['filas']['cumplimiento']['entrenamiento'] > 0
    # 113:RF-164: el remedio es el botón de la web, no una orden de la consola.
    assert 'vuelva a construirlo' in m['resumen']['frenaje_fuera'] and 'tools/' not in m['resumen']['frenaje_fuera']
    assert dr.leer(origen)['frenaje']['entrenamiento'], 'en el equipo sigue entero'


# ------------------------------------------------------------- 114:RF-130: la distribución del retraso de entrada
def _filas(*pares, empresa='EMP_0000000001'):
    """(meses vencidos, previstos, en servicio)."""
    return [{'empresa': empresa, 'meses_vencido': m, 'previstos': p, 'en_servicio': s} for m, p, s in pares]


def test_114_rf130_la_acumulada_sale_de_la_fraccion_en_servicio_por_anio_vencido():
    """114:RF-130 — a los 0 años de vencido entra el 25 %, al año el 50 %, a los dos el 62,5 % (pesado por lo previsto);
    lo que no entró va al año siguiente al último medido; los años aún no vencidos y las filas sin previstos no
    cuentan; una fila posterior con menos en servicio no hace bajar la acumulada."""
    d = DistribucionRetraso.de_cumplimiento(_filas((0, 4, 1), (5, 4, 1), (12, 8, 4), (24, 4, 3), (30, 4, 2),
                                                   (-6, 4, 0), (12, 0, 0)))
    assert d.acumulada == pytest.approx((0.25, 0.5, 0.625, 1.0), abs=1e-6)
    assert sum(d.probabilidades) == pytest.approx(1.0)
    assert d.media == pytest.approx(0.25 * 1 + 0.125 * 2 + 0.375 * 3)
    assert DistribucionRetraso.de_dict(d.como_dict()) == d
    with pytest.raises(RetrasoError):
        DistribucionRetraso.de_cumplimiento(_filas((-3, 4, 1)))
    assert len(DistribucionRetraso.de_cumplimiento(_filas((999, 4, 1))).acumulada) == ANIOS_MAX + 2


def test_114_rf130_sortear_con_semilla_reproduce_y_sigue_la_distribucion():
    """114:RF-130 — con la misma semilla, los mismos retrasos; con muchas, la frecuencia de cada año es su
    probabilidad."""
    d = DistribucionRetraso((0.2, 0.7, 1.0), 10, 3)
    a = [d.sortear(np.random.default_rng(7)) for _ in range(3)]
    assert a == [d.sortear(np.random.default_rng(7)) for _ in range(3)]
    rng = np.random.default_rng(1)
    muestra = np.bincount([d.sortear(rng) for _ in range(20000)], minlength=3) / 20000
    assert muestra == pytest.approx(d.probabilidades, abs=0.02)


def test_116_rf19_la_validacion_se_mide_con_otras_empresas():
    """116:RF-19 — lo aprendido con unas empresas se mide con las de validación (KS y retraso medio); sin filas de
    validación, se dice y no se mide."""
    d = DistribucionRetraso.de_cumplimiento(_filas((0, 4, 1), (12, 4, 2), (24, 4, 4)))
    igual = validar(d, _filas((0, 4, 1), (12, 4, 2), (24, 4, 4), empresa='EMP_0000000002'))
    assert igual['medida'] and igual['ks'] == pytest.approx(0.0) and igual['error_media_anios'] == pytest.approx(0)
    otra = validar(d, _filas((0, 4, 4), empresa='EMP_0000000003'))
    assert otra['ks'] == pytest.approx(0.75) and otra['media_validacion'] == pytest.approx(0.0)
    assert validar(d, [])['medida'] is False


def test_114_rf131_el_paquete_da_la_distribucion_al_entrenamiento_o_dice_por_que_no(tmp_path):
    """114:RF-131 — lo que ``madrl_entrenar.py`` y ``masac_agente.py entrenar`` guardan con el candidato: la
    distribución aprendida con entrenamiento y su medida con validación; sin la carpeta, ``usado: False``."""
    dr.copiar_para_colab(_dataset(tmp_path / 'd'), tmp_path / 'regulatorio')
    r = dr.retraso_del_paquete(tmp_path / 'regulatorio')
    assert r['usado'] and r['distribucion']['acumulada'][-1] == 1.0 and r['validacion']['medida']
    assert dr.retraso_del_paquete(tmp_path / 'no_existe') == {'usado': False,
                                                              'motivo': 'el paquete no trae el dataset regulatorio'}
    assert dr.retraso_del_paquete(None)['usado'] is False


# ------------------------------------------------------------- 114:RF-130: las vinculantes en el entorno por años
def _entorno_con_vinculante(**opciones):
    from test_madrl_anios import _entorno
    e, u = _entorno(1.0, 1.0, **opciones)
    agente, banco = next((a, x) for a, h in e.entorno.huecos.items() for x in h if x is not None and x.tipo == 'banco')
    return e, u, {'anio': 2027, 'agente': agente, 'tipo': 'banco', 'elemento': banco.elemento}


def test_114_rf130_la_vinculante_entra_en_su_anio_sin_distribucion():
    """114:RF-130 — sin distribución, la obra aprobada está en la red desde su año, sin que el agente la elija ni la
    pague, y el episodio es reproducible como antes."""
    from convertersmartgrid.adaptadores.madrl_anios import EntornoAnios, escalera_por_anios
    from test_madrl_anios import ANIOS, P
    e0, u, v = _entorno_con_vinculante()
    e = EntornoAnios(u.grafo, P, ANIOS, factores={}, estructura=u.estructura, vinculantes=[v])
    e.reset(seed=1)
    base = float(u.grafo['nodos'][v['elemento']].get('banco_q_mvar') or 0.0)
    assert float(e.grafo_del_anio(0)['nodos'][v['elemento']].get('banco_q_mvar') or 0.0) == pytest.approx(base)
    assert float(e.grafo_del_anio(1)['nodos'][v['elemento']]['banco_q_mvar']) > base
    r = escalera_por_anios(e)
    assert [x['anio_entrada'] for x in r['vinculantes']] == [2027]
    assert r['costo_obras'] == pytest.approx(sum(o['costo'] for o in r['obras'])), 'la aprobada no se cobra'
    assert escalera_por_anios(e) == r


def test_114_rf130_con_distribucion_el_anio_de_entrada_se_sortea_con_la_semilla():
    """114:RF-130 — con la distribución del dataset regulatorio, cada episodio sortea el retraso con su semilla: la
    misma semilla da el mismo año; con varias, unas veces entra a tiempo y otras tarde."""
    from convertersmartgrid.adaptadores.madrl_anios import AniosError, EntornoAnios
    from test_madrl_anios import ANIOS, P
    _e, u, v = _entorno_con_vinculante()

    def entrada(semilla, dist):
        e = EntornoAnios(u.grafo, P, ANIOS, factores={}, estructura=u.estructura, vinculantes=[v], retraso=dist)
        e.reset(seed=semilla)
        return e.vinculadas[0].anio_entrada

    siempre_tarde = DistribucionRetraso((0.0, 1.0), 1, 1)
    assert {entrada(s, siempre_tarde) for s in range(5)} == {2028}
    mitad = DistribucionRetraso((0.5, 1.0), 1, 1)
    assert entrada(3, mitad) == entrada(3, mitad)
    assert {entrada(s, mitad) for s in range(30)} == {2027, 2028}
    with pytest.raises(AniosError, match='no ofrece'):
        EntornoAnios(u.grafo, P, ANIOS, factores={}, estructura=u.estructura,
                     vinculantes=[{**v, 'elemento': 'NO_EXISTE'}])


# ---------------------------------------------------------- 113:RF-134: el frenaje en el corpus de conocimiento
def test_113_rf134_un_fragmento_por_factor_y_empresa_con_sus_cortes_y_su_particion():
    """113:RF-134 — el mismo factor repetido mes a mes es un fragmento con todos sus cortes, citable, con la empresa
    bajo su seudónimo y la partición de su empresa."""
    from convertersmartgrid.aplicacion.asistente.corpus_conocimiento import ejemplos_de_supervision
    frenaje = {'entrenamiento': [{'empresa': 'EMP_0000000001', 'corte': c, 'factor': 'Demora  en la servidumbre.'}
                                 for c in ('2024-01', '2024-02')],
               'validacion': [{'empresa': 'EMP_0000000002', 'corte': '2024-01', 'factor': 'Lluvias intensas.'}]}
    ej = ejemplos_de_supervision(frenaje)
    assert len(ej) == 2
    a = next(e for e in ej if e['particion'] == 'entrenamiento')
    assert a['citas'] == ['supervisión PIT 2024-01', 'supervisión PIT 2024-02']
    assert 'EMP_0000000001' in a['entrada'] and 'Demora en la servidumbre.' in a['salida']
    assert a['fuente'] == 'supervision_pit' and a['norma'] == 'PIT'


def test_113_rf134_la_particion_de_la_empresa_manda_y_un_casi_duplicado_va_a_la_mas_reservada():
    """113:RF-134, 116:RF-19 — un ejemplo con su partición la conserva; si un casi duplicado lo junta con otro de otra
    partición, los dos van a la más reservada: una empresa de validación nunca entrena."""
    from convertersmartgrid.aplicacion.asistente.corpus_conocimiento import particionar
    ej = [{'fuente': 'supervision_pit', 'norma': 'PIT', 'tipo': 'supervision', 'grupo': 'supervision:A',
           'particion': 'entrenamiento'},
          {'fuente': 'supervision_pit', 'norma': 'PIT', 'tipo': 'supervision', 'grupo': 'supervision:B',
           'particion': 'validacion', 'grupo_partido': 'supervision:A'},
          {'fuente': 'supervision_pit', 'norma': 'PIT', 'tipo': 'supervision', 'grupo': 'supervision:C',
           'particion': 'entrenamiento'}]
    p = particionar(ej)
    assert p['validacion'] == [0, 1] and p['entrenamiento'] == [2] and p['prueba'] == []


def test_113_rf134_el_corpus_lleva_el_frenaje_y_sin_el_sale_igual(tmp_path, espacios):
    """113:RF-134 — con el frenaje, el corpus lo lleva como fuente opcional (la puerta de calidad lo declara y pasa);
    sin él, el corpus es el de siempre: su falta no bloquea."""
    from test_corpus_conocimiento import _construir
    textos = ('La servidumbre de paso del tramo sigue sin acuerdo con los propietarios de los predios.',
              'El proveedor entregó los transformadores de potencia con nueve meses de atraso.',
              'La certificación ambiental quedó observada y se presentó de nuevo ante la autoridad.',
              'El concurso de la obra civil se declaró desierto dos veces por falta de postores.',
              'Las comunidades del área pidieron consulta previa antes del inicio de los trabajos.',
              'La conexión con el sistema de transmisión esperó el estudio de operatividad aprobado.')
    frenaje = {'entrenamiento': [{'empresa': f'EMP_00000000{i:02d}', 'corte': '2024-01', 'factor': t}
                                 for i, t in enumerate(textos)],
               'validacion': [{'empresa': 'EMP_0000000099', 'corte': '2024-02',
                               'factor': 'Las lluvias intensas impidieron el izaje de estructuras durante tres meses.'}]}
    con = _construir(tmp_path / 'con', espacios, supervision=frenaje)
    # 116:RF-40: los documentos de los expedientes son otra fuente opcional, y la historia de los planes (RF-66), otra; aquí no hay.
    assert con['por_fuente_opcional'] == {'supervision_pit': 7, 'expedientes_regulatorios': 0, 'historia_planes': 0}
    filas = {p: [json.loads(l) for l in (tmp_path / 'con' / 'colab' / f'{p}.jsonl').read_text(
        encoding='utf-8').splitlines()] for p in ('entrenamiento', 'validacion')}
    sup = {p: [f for f in v if f['fuente'] == 'supervision_pit'] for p, v in filas.items()}
    assert len(sup['validacion']) == 1 and 'EMP_0000000099' in sup['validacion'][0]['texto']
    assert all('EMP_0000000099' not in f['texto'] for f in sup['entrenamiento'])
    sin = _construir(tmp_path / 'sin', espacios)
    assert sin['por_fuente_opcional'] == {'supervision_pit': 0, 'expedientes_regulatorios': 0, 'historia_planes': 0}


# ---------------------------------------------------------------- 113:RF-135: el paquete y la fila del panel
def test_113_rf135_el_paquete_de_obras_lleva_el_dataset_y_lo_dice_o_dice_por_que_no(tmp_path, monkeypatch):
    """113:RF-135 — el trabajo del botón deja el dataset en ``regulatorio/`` del paquete de MADRL y lo anota en su
    manifiesto (``opcionales``); la fila del panel lo dice. Sin dataset, el paquete sale igual y dice por qué."""
    from apoyo import esperar_trabajo
    from test_entrenamiento_remoto import _grafo_con_nombres, _guardar_red, _web

    from convertersmartgrid.aplicacion import entrenamiento_remoto as er
    from convertersmartgrid.dominio import perfil_empresa

    monkeypatch.setattr(perfil_empresa, 'bancos_kvar_por_tension', lambda _d: {10.0: 300.0})
    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    monkeypatch.delenv(dr.VARIABLE_FUENTES, raising=False)
    monkeypatch.setenv(dr.VARIABLE, str(_dataset(tmp_path / 'reg' / 'dataset_regulatorio_1').parent))
    with _web(tmp_path, monkeypatch) as c:
        monkeypatch.setenv(er.VARIABLE_DRIVE, str(tmp_path / 'drive'))
        wid = c.post('/api/workspaces', json={'name': 'colab'}).json()['id']
        _guardar_red('PRUEBA_COLAB', _grafo_con_nombres())
        ruta = f'/api/workspaces/{wid}/entrenamiento/colab'
        filas = {f['familia']: f for f in c.get(ruta).json()['filas']}
        assert 'dataset regulatorio' in filas['madrl_obras']['dataset'] and 'sin' not in filas['madrl_obras']['dataset']

        def preparar(familia):
            cuerpo = {'familia': familia, 'proyecto': 'PRUEBA_COLAB'}
            previa = c.post(ruta + '/previa', json=cuerpo).json()
            r = c.post(ruta + '/preparar', json={**cuerpo, 'confirmacion': previa['confirmacion']})
            assert r.status_code == 202, r.text
            job = esperar_trabajo(c, r.json())
            assert job['status'] == 'done', job
            return tmp_path / 'drive' / 'paquetes' / job['result']['paquete']

        paquete = preparar('madrl_obras')
        m = json.loads((paquete / 'manifiesto.json').read_text(encoding='utf-8'))
        assert m['opcionales']['regulatorio']['incluido'] is True
        assert (paquete / 'datos' / 'regulatorio' / dr.MANIFIESTO_COLAB).is_file()
        assert dr.retraso_del_paquete(paquete / 'datos' / 'regulatorio')['usado']
        assert '--regulatorio {datos}/regulatorio' in er.FAMILIAS['madrl_obras']['entrenar']
        assert '--regulatorio {datos}/regulatorio' in er.FAMILIAS['masac_obras']['entrenar']

        monkeypatch.setenv(dr.VARIABLE, str(tmp_path / 'vacia'))
        filas = {f['familia']: f for f in c.get(ruta).json()['filas']}
        assert 'sin el dataset regulatorio' in filas['masac_obras']['dataset']
        paquete = preparar('masac_obras')
        m = json.loads((paquete / 'manifiesto.json').read_text(encoding='utf-8'))
        assert m['opcionales']['regulatorio'] == {'incluido': False, 'motivo': 'no hay dataset regulatorio en este equipo'}
        assert not (paquete / 'datos' / 'regulatorio').exists()


# fixture de los espacios sintéticos del corpus de conocimiento
from test_corpus_conocimiento import espacios  # noqa: E402,F401
