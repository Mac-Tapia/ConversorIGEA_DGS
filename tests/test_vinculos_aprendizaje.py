"""050:RF-52, RF-53, RF-56 a RF-66: los datasets de los agentes de obras, del pronóstico 089 y los candidatos de Colab,
vinculados de verdad con el ciclo común y con el registro 043.

Usuario, 2026-12-04: «la actualización de los modelos debe ser automática; el conversor reentrena cuando hay datos
suficientes y los datasets quedan vinculados de verdad con los modelos de pronóstico, MADRL y Colab». Hasta entonces
MASAC y MAPPO-GAT corrían solo en Colab o a mano, el pronóstico 089 solo dejaba su ``competicion.json`` y «traer» dejaba
el candidato de Colab con ``activado: False`` sin pasar su puerta local. Todo es sintético y mínimo, en ``tmp_path``:
nada entrena, nada abre DIgSILENT y no hay ninguna red real.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
from convertersmartgrid.aplicacion.asistente import vigilancia
from convertersmartgrid.aplicacion.model_registry import RegistroModelo

PAQUETE = 'a' * 64
REVISION = 'b' * 40


def _sha(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _episodios(carpeta: Path, fuente: str, empresa: str, n: int) -> Path:
    ruta = carpeta / fuente / f'{empresa}.jsonl'
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open('a', encoding='utf-8') as f:
        for i in range(n):
            f.write(json.dumps({'schema': 'convertersmartgrid-agent-episode-v1', 'i': i}) + '\n')
    return ruta


def _traido(traidos: Path, familia: str, nombre: str = 'cand1', paquete: str = PAQUETE, **extra) -> Path:
    carpeta = traidos / familia / nombre
    (carpeta / 'modelo').mkdir(parents=True)
    (carpeta / 'modelo' / 'modelo.json').write_text('{"politica": "masac"}', encoding='utf-8')
    (carpeta / 'candidato.json').write_text(json.dumps({
        'schema': 'convertersmartgrid-colab-candidato-v1', 'familia': familia, 'revision': REVISION,
        'paquete': paquete, 'semilla': 11, 'artefactos': [], **extra}), encoding='utf-8')
    return carpeta


def _pasa(metricas):
    def examinar(_carpeta, _m, _prep):
        return {'pasa': True, 'motivos': [], 'metricas': dict(metricas), 'reapertura': {'ok': True}}
    return examinar


# ------------------------------------------------------------------ RF-56, RF-57, RF-52: la vigilancia los cuenta

def test_050_rf56_cuenta_episodios_de_agentes_y_libros_de_cabecera_sin_abrirlos(tmp_path):
    """050:RF-56 — las líneas nuevas de los episodios, por fuente y empresa, y los libros de cabecera nuevos o
    cambiados de cada espacio, desde el corte; sin abrirlos: una línea que no es JSON también cuenta."""
    episodios = tmp_path / 'episodios'
    _episodios(episodios, 'TXT', 'empresa_a', 3)
    (episodios / 'grafos').mkdir()
    (episodios / 'grafos' / f'{"c" * 64}.json').write_text('{}', encoding='utf-8')
    cabecera = tmp_path / 'cabecera'
    cabecera.mkdir()
    (cabecera / 'ene.xlsx').write_bytes(b'uno')
    traidos = tmp_path / 'traidos'
    actual = ac.datos_vinculados(episodios=episodios, cabeceras={'esp1': {'cabecera': str(cabecera)}}, traidos=traidos)
    assert actual['agentes'] == {'TXT/empresa_a': 3}
    assert ac.nuevos_vinculados(actual, {}) == {'agentes': 3, 'cabecera': 1, 'colab': 0, 'ordenes': 0}
    assert ac.nuevos_vinculados(actual, actual) == {'agentes': 0, 'cabecera': 0, 'colab': 0, 'ordenes': 0}
    with (episodios / 'TXT' / 'empresa_a.jsonl').open('a', encoding='utf-8') as f:
        f.write('esto no es json\n')
    _episodios(episodios, 'MDB', 'empresa_b', 2)
    (cabecera / 'feb.xlsx').write_bytes(b'dos')
    (cabecera / 'ene.xlsx').write_bytes(b'uno y mas')
    despues = ac.datos_vinculados(episodios=episodios, cabeceras={'esp1': {'cabecera': str(cabecera)}},
                                  traidos=traidos)
    assert despues['agentes'] == {'TXT/empresa_a': 4, 'MDB/empresa_b': 2}
    assert ac.nuevos_vinculados(despues, actual) == {'agentes': 3, 'cabecera': 2, 'colab': 0, 'ordenes': 0}


def test_050_rf57_los_umbrales_con_nombre_disparan_el_ciclo(tmp_path):
    """050:RF-57 — 10 episodios de los agentes, 1 libro de cabecera o 1 candidato traído sin puerta piden el ciclo
    común; por debajo, nada."""
    assert (vigilancia.MINIMO_EPISODIOS_AGENTES, vigilancia.MINIMO_LIBROS_CABECERA,
            vigilancia.MINIMO_CANDIDATOS_COLAB) == (10, 1, 1)
    debajo = vigilancia.revisar_modelos(episodios_nuevos=0, ordenes_nuevas=0,
                                        vinculados={'agentes': 9, 'cabecera': 0, 'colab': 0})
    assert debajo == []
    avisos = vigilancia.revisar_modelos(episodios_nuevos=0, ordenes_nuevas=0,
                                        vinculados={'agentes': 10, 'cabecera': 1, 'colab': 1})
    assert {a.clave for a in avisos} == {'agentes:10', 'cabecera:1', 'colab:1'}
    assert {a.accion for a in avisos} == {'entrenar_vinculados'}


def test_050_rf52_los_episodios_de_los_agentes_abren_el_ciclo_comun(tmp_path, monkeypatch):
    """050:RF-52 — la vigilancia lanza el ciclo común con los episodios nuevos de los agentes, aunque el gemelo y las
    órdenes no tengan nada nuevo; si el ciclo no se admite, el aviso queda para la vuelta siguiente."""
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    monkeypatch.setattr(vigilancia, 'toca_suite', lambda *a, **k: False)
    pedidos = []
    v = vigilancia.Vigilante(listar_trabajos=list, reintentar=lambda _t: None, entrenar_gemelo=lambda: None,
                             entrenar_asistente=lambda: None, contar_nuevos=lambda: (0, 0), repo=tmp_path,
                             contar_vinculados=lambda: {'agentes': 12, 'cabecera': 0, 'colab': 0},
                             ciclo=lambda motivos: pedidos.append(motivos) or False)
    v.tic(fecha=None)
    assert len(pedidos) == 1 and any('agentes de obras' in m for m in pedidos[0]), pedidos
    v.tic(fecha=None)
    assert len(pedidos) == 2, 'un ciclo no admitido se pide otra vez'


def test_050_rf58_el_corte_avanza_solo_con_la_etapa_bien_terminada(tmp_path, monkeypatch):
    """050:RF-58 — tras la etapa de las familias vinculadas, el corte de los episodios y de las cabeceras que se
    registraron avanza; la que falló no; si la etapa falla, nada avanza, y si cede, el ciclo cede."""
    from convertersmartgrid.aplicacion.asistente import almacen
    from convertersmartgrid.presentacion.web import agente_sombra, app, services
    from convertersmartgrid.presentacion.web.jobs import CEDIDO

    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    # 113:RF-88: la etapa trae antes lo nuevo de Drive; aquí, una carpeta temporal vacía y nunca la unidad real.
    monkeypatch.setenv('CSG_DRIVE_COLAB', str(tmp_path / 'drive'))
    episodios = tmp_path / 'episodios'
    _episodios(episodios, 'TXT', 'empresa_a', 12)
    cab_a, cab_b = tmp_path / 'cab_a', tmp_path / 'cab_b'
    for c in (cab_a, cab_b):
        c.mkdir()
        (c / 'ene.xlsx').write_bytes(b'x')
    cabeceras = {'esp_a': {'cabecera': str(cab_a), 'medidores': None},
                 'esp_b': {'cabecera': str(cab_b), 'medidores': None}}
    monkeypatch.setattr(agente_sombra, 'episodios_de_agentes', lambda: episodios)
    monkeypatch.setattr(services, 'cabeceras_de_espacios', lambda: cabeceras)
    assert services.aprendizaje_nuevos_vinculados(episodios) == {'agentes': 12, 'cabecera': 2, 'colab': 0, 'ordenes': 0}

    def ctx(codigo, informe=None):
        def run_process(cmd, **_k):
            if informe is not None:
                salida = Path(cmd[cmd.index('--salida') + 1])
                salida.parent.mkdir(parents=True, exist_ok=True)
                salida.write_text(json.dumps(informe), encoding='utf-8')
            return codigo
        return SimpleNamespace(check_cancel=lambda: None, job=SimpleNamespace(id='j1'), log=lambda _m: None,
                               run_process=run_process)

    raiz_ap = tmp_path / 'asistente' / 'aprendizaje'
    app.etapa_vinculados(ctx(1), lambda: None, raiz_ap)
    assert services.aprendizaje_nuevos_vinculados(episodios) == {'agentes': 12, 'cabecera': 2, 'colab': 0, 'ordenes': 0}
    with pytest.raises(app._CicloCedido):
        app.etapa_vinculados(ctx(CEDIDO), lambda: None, raiz_ap)
    assert services.aprendizaje_nuevos_vinculados(episodios)['agentes'] == 12
    informe = {'agentes': {'estado': 'anotado'},
               'pronostico': [{'espacio': 'esp_a', 'estado': 'registrado'}, {'espacio': 'esp_b', 'estado': 'error'}],
               'colab': []}
    app.etapa_vinculados(ctx(0, informe), lambda: None, raiz_ap)
    assert services.aprendizaje_nuevos_vinculados(episodios) == {'agentes': 0, 'cabecera': 1, 'colab': 0, 'ordenes': 0}
    assert (almacen.leer_json('vigilancia') or {}).get('vinculados'), 'el corte queda en vigilancia.json'


# ------------------------------------------------------------------ RF-59: el dataset de los agentes en 043

def test_050_rf59_el_ciclo_anota_el_dataset_de_episodios_en_043_de_masac_y_mappo(tmp_path):
    """050:RF-59 — el dataset de episodios de MASAC y de MAPPO-GAT, con líneas y huella por fuente y empresa, queda en
    el registro 043 de cada una, con su entrenamiento en Colab; sin episodios no se anota nada."""
    registro = RegistroModelo(tmp_path / 'registro')
    vacio = ac.anotar_dataset_agentes(registro, tmp_path / 'sin_episodios')
    assert vacio['estado'] == 'sin_episodios'
    assert registro.dataset_vigente('masac_obras') is None
    episodios = tmp_path / 'episodios'
    ruta = _episodios(episodios, 'TXT', 'empresa_a', 4)
    r = ac.anotar_dataset_agentes(registro, episodios)
    assert r['estado'] == 'anotado'
    for familia in ('masac_obras', 'madrl_obras'):
        d = registro.dataset_vigente(familia)
        assert d['por_fichero'] == {'TXT/empresa_a': {'lineas': 4, 'sha256': _sha(ruta)}}
        assert d['lineas'] == 4 and d['entrenamiento'] == 'colab' and len(d['huella']) == 64


def test_050_rf59_la_etapa_del_ciclo_corre_desde_su_herramienta(tmp_path):
    """050:RF-59, 050:RF-64 — ``aprendizaje_continuo.py vinculados`` anota los episodios en 043 y examina lo traído:
    una familia sin puerta local automática queda bloqueada por datos, con su motivo, sin activarse."""
    herramienta = cargar_herramienta('aprendizaje_continuo.py')
    episodios = tmp_path / 'episodios'
    _episodios(episodios, 'TXT', 'empresa_a', 2)
    traidos = tmp_path / 'traidos'
    # 074:RF-34 y 113:RF-157: desde el 2026-12-09 todas las familias tienen su puerta; una sin examinador queda bloqueada.
    _traido(traidos, 'familia_sin_puerta')
    preparados = tmp_path / 'preparados.json'
    preparados.write_text(json.dumps({'familia_sin_puerta': {'huella': PAQUETE, 'origen': str(tmp_path / 'red')}}),
                          encoding='utf-8')
    salida = tmp_path / 'informe.json'
    with contextlib.redirect_stdout(io.StringIO()):
        rc = herramienta.main(['vinculados', '--registro', str(tmp_path / 'registro'), '--episodios', str(episodios),
                               '--traidos', str(traidos), '--preparados', str(preparados), '--salida', str(salida)])
    assert rc == 0
    informe = json.loads(salida.read_text(encoding='utf-8'))
    assert (informe.get('agentes') or {}).get('estado') == 'anotado'
    filas = informe.get('colab') or []
    assert len(filas) == 1
    fila = filas[0]
    assert fila['status'] == 'BLOQUEADO_POR_DATOS' and fila['activado'] is False and fila['motivos']
    registro = RegistroModelo(tmp_path / 'registro')
    assert registro.dataset_vigente('masac_obras')['lineas'] == 2
    assert (registro.activo('familia_sin_puerta') is None
            and registro.ultimo('familia_sin_puerta')['status'] == 'BLOQUEADO_POR_DATOS')
    assert ac.candidatos_sin_puerta(traidos) == []


# ------------------------------------------------------------------ RF-60, RF-61: el pronóstico 089 en 043

def _competicion(wape_perfil: float, wape_ingenuo: float) -> dict:
    return {'status': 'EVALUADO', 'ganador': None, 'mejor_perfil': 'perfil_calendario', 'horizonte_dias': 7,
            'origenes': ['2026-10-01T00:00:00', '2026-10-08T00:00:00'], 'objetivos': 3, 'huella_dataset': 'd' * 64,
            'perfiles': {'semanal': {'wape_prueba': 0.3}, 'perfil_calendario': {'wape_prueba': wape_perfil}},
            'referencias': {'ingenuo_estacional': {'wape_prueba': wape_ingenuo}}}


def test_050_rf60_el_pronostico_queda_con_un_unico_candidato_registrado(tmp_path):
    """050:RF-60 — el método de perfil ganador queda en 043 por espacio, clase y magnitud, con la huella de su
    dataset y la de su informe; la misma competición no crea otro candidato."""
    registro = RegistroModelo(tmp_path / 'registro')
    informe = tmp_path / 'competicion.json'
    comp = _competicion(0.10, 0.20)
    informe.write_text(json.dumps(comp), encoding='utf-8')
    r = ac.registrar_pronostico(registro, espacio='esp1', clase='cabecera', magnitud='kW', competicion=comp,
                                informe=informe)
    nombre = ac.nombre_pronostico('esp1', 'cabecera', 'kW')
    assert r['registro'] == nombre and nombre.startswith('pronostico_cabecera_kw_')
    assert r['status'] == 'PROMOVIDO' and registro.activo(nombre)['candidate_id'] == r['candidate_id']
    detalle = registro.detalle(nombre, r['candidate_id'])
    assert detalle['model_manifest']['metodo'] == 'perfil_calendario'
    assert detalle['dataset_manifest']['huella_dataset'] == 'd' * 64
    assert detalle['artifacts'] == {'competicion.json': _sha(informe)}
    otra = ac.registrar_pronostico(registro, espacio='esp1', clase='cabecera', magnitud='kW', competicion=comp,
                                   informe=informe)
    assert otra['candidate_id'] == r['candidate_id']
    assert len(list((tmp_path / 'registro' / nombre / 'candidates').iterdir())) == 1
    assert ac.nombre_pronostico('esp2', 'cabecera', 'kW') != nombre


def test_050_rf61_el_perfil_que_no_gana_al_ingenuo_queda_rechazado(tmp_path):
    """050:RF-61 — un perfil que no baja el WAPE de la referencia ingenua estacional se registra rechazado, con su
    motivo, y no se pone en uso."""
    registro = RegistroModelo(tmp_path / 'registro')
    informe = tmp_path / 'competicion.json'
    comp = _competicion(0.25, 0.20)
    informe.write_text(json.dumps(comp), encoding='utf-8')
    r = ac.registrar_pronostico(registro, espacio='esp1', clase='cabecera', magnitud='kW', competicion=comp,
                                informe=informe)
    assert r['status'] == 'RECHAZADO' and 'ingenu' in ' '.join(r['motivos'])
    assert registro.activo(r['registro']) is None


# ------------------------------------------------------------------ RF-62 a RF-66, RF-53: la puerta local de lo traído

def test_050_rf62_rf63_el_traido_pasa_solo_su_puerta_y_queda_en_043(tmp_path):
    """050:RF-62, 050:RF-63 — el candidato traído queda pendiente; su puerta local corre sin el operador y queda en
    043 con su decisión, su diagnóstico y la huella de su candidato.json; pasa y se promueve."""
    traidos = tmp_path / 'traidos'
    carpeta = _traido(traidos, 'masac_obras')
    assert ac.candidatos_sin_puerta(traidos) == [carpeta]
    registro = RegistroModelo(tmp_path / 'registro')
    preparados = {'masac_obras': {'huella': PAQUETE, 'origen': str(tmp_path / 'red')}}
    r = ac.puerta_local_de_traido(carpeta, registro=registro, preparados=preparados,
                                  examinadores={'masac_obras': _pasa({'costo': 5.0})})
    assert r['status'] == 'PROMOVIDO' and r['activado'] is True
    assert registro.activo('masac_obras')['candidate_id'] == r['candidate_id']
    detalle = registro.detalle('masac_obras', r['candidate_id'])
    assert detalle['model_manifest']['candidato_sha256'] == _sha(carpeta / 'candidato.json')
    assert detalle['model_manifest']['origen'] == 'colab'
    assert ac.candidatos_sin_puerta(traidos) == []

    otra = _traido(traidos, 'masac_obras', 'cand2')

    def no_pasa(_c, _m, _p):
        return {'pasa': False, 'motivos': ['pierde frente a la escalera'], 'metricas': {'costo': 3.0},
                'reapertura': {'ok': True}}
    r2 = ac.puerta_local_de_traido(otra, registro=registro, preparados=preparados, examinadores={'masac_obras': no_pasa})
    assert r2['status'] == 'RECHAZADO' and r2['activado'] is False
    assert registro.detalle('masac_obras', r2['candidate_id'])['decision']['diagnostico'] == ['pierde frente a la escalera']
    assert registro.activo('masac_obras')['candidate_id'] == r['candidate_id']


def test_050_rf53_una_version_que_empeora_el_conjunto_no_se_publica(tmp_path):
    """050:RF-53, 050:RF-63 — pasa su puerta individual pero empeora la medida del miembro activo: no se publica
    (RF-7: un empate tampoco acredita mejora)."""
    traidos = tmp_path / 'traidos'
    registro = RegistroModelo(tmp_path / 'registro')
    preparados = {'masac_obras': {'huella': PAQUETE, 'origen': str(tmp_path / 'red')}}
    primero = ac.puerta_local_de_traido(_traido(traidos, 'masac_obras', 'c1'), registro=registro,
                                        preparados=preparados, examinadores={'masac_obras': _pasa({'costo': 5.0})})
    assert primero['activado'] is True
    peor = ac.puerta_local_de_traido(_traido(traidos, 'masac_obras', 'c2'), registro=registro, preparados=preparados,
                                     examinadores={'masac_obras': _pasa({'costo': 7.0})})
    assert peor['status'] == 'RECHAZADO' and any('empeora' in m for m in peor['motivos'])
    igual = ac.puerta_local_de_traido(_traido(traidos, 'masac_obras', 'c3'), registro=registro, preparados=preparados,
                                      examinadores={'masac_obras': _pasa({'costo': 5.0})})
    assert igual['status'] == 'RECHAZADO' and any('empate' in m for m in igual['motivos'])
    assert registro.activo('masac_obras')['candidate_id'] == primero['candidate_id']


def test_050_rf64_sin_su_paquete_o_sin_su_dato_local_queda_bloqueado(tmp_path):
    """050:RF-64 — otro paquete que el último preparado aquí, o una puerta que no encuentra su dato local: bloqueado
    por datos con lo que falta, sin examinar ni activar."""
    traidos = tmp_path / 'traidos'
    registro = RegistroModelo(tmp_path / 'registro')
    llamadas = []

    def examinar(c, m, p):
        llamadas.append(c)
        return {'falta': 'falta la red local con que se preparó el paquete'}
    viejo = _traido(traidos, 'masac_obras', 'viejo', paquete='e' * 64)
    r = ac.puerta_local_de_traido(viejo, registro=registro,
                                  preparados={'masac_obras': {'huella': PAQUETE, 'origen': str(tmp_path)}},
                                  examinadores={'masac_obras': examinar})
    assert r['status'] == 'BLOQUEADO_POR_DATOS' and llamadas == [] and 'paquete' in r['motivos'][0]
    sin_red = _traido(traidos, 'masac_obras', 'sin_red')
    r2 = ac.puerta_local_de_traido(sin_red, registro=registro,
                                   preparados={'masac_obras': {'huella': PAQUETE, 'origen': str(tmp_path)}},
                                   examinadores={'masac_obras': examinar})
    assert r2['status'] == 'BLOQUEADO_POR_DATOS' and r2['motivos'] == ['falta la red local con que se preparó el paquete']
    assert registro.activo('masac_obras') is None and ac.candidatos_sin_puerta(traidos) == []


def _pronostico_traido(tmp_path: Path, *, huella_colab: str, wape_modelo_extra: float) -> tuple[Path, dict]:
    """Un espacio con su dataset preparado para Colab y un candidato del pronóstico con sus pares de prueba."""
    espacio = tmp_path / 'web' / 'esp1'
    origen = espacio / 'output' / 'colab' / 'pronostico_demanda' / '20261204_000000' / 'dataset'
    origen.mkdir(parents=True)
    (espacio / 'workspace.json').write_text('{"id": "esp1"}', encoding='utf-8')
    (origen / 'dataset.json').write_text(json.dumps({'huella': 'd' * 64}), encoding='utf-8')
    carpeta = _traido(tmp_path / 'traidos', 'pronostico_demanda')
    reales = np.array([[100.0, 110.0, 90.0, 100.0], [50.0, 55.0, 45.0, 50.0]])
    perfil = reales * 1.10
    modelo = reales * (1.0 + wape_modelo_extra)
    np.savez(carpeta / 'competicion_pares.npz', series=np.array(['A', 'B']), origen=np.array('2026-10-08'),
             paso_min=np.array(15), reales=reales, **{'m:perfil_calendario': perfil, 'm:nhits': modelo})
    comp = {'status': 'EVALUADO', 'ganador': 'nhits', 'mejor_perfil': 'perfil_calendario', 'clase': 'cabecera',
            'magnitud': 'kW', 'huella_dataset': huella_colab,
            'pares_prueba': {'fichero': 'competicion_pares.npz', 'sha256': _sha(carpeta / 'competicion_pares.npz')}}
    (carpeta / 'competicion.json').write_text(json.dumps(comp), encoding='utf-8')
    return carpeta, {'pronostico_demanda': {'huella': PAQUETE, 'origen': str(origen)}}


def test_050_rf65_la_puerta_del_pronostico_traido_mide_de_nuevo_en_la_cpu(tmp_path):
    """050:RF-65 — el candidato del pronóstico pasa si su dataset es el preparado aquí y el ganador mejora al perfil
    en la mejora fijada, medido otra vez con sus pares de prueba; queda en el registro de su espacio, clase y magnitud."""
    carpeta, preparados = _pronostico_traido(tmp_path, huella_colab='d' * 64, wape_modelo_extra=0.02)
    m = json.loads((carpeta / 'candidato.json').read_text(encoding='utf-8'))
    r = ac.examinar_pronostico_traido(carpeta, m, preparados['pronostico_demanda'], mejora_wape=0.02)
    assert r['pasa'] is True, r
    assert r['metricas']['wape_prueba'] == pytest.approx(0.02) and r['metricas']['wape_perfil'] == pytest.approx(0.10)
    assert r['registro'] == ac.nombre_pronostico('esp1', 'cabecera', 'kW')
    registro = RegistroModelo(tmp_path / 'registro')
    examinar = lambda c, mm, p: ac.examinar_pronostico_traido(c, mm, p, mejora_wape=0.02)  # noqa: E731
    d = ac.puerta_local_de_traido(carpeta, registro=registro, preparados=preparados,
                                  examinadores={'pronostico_demanda': examinar})
    assert d['status'] == 'PROMOVIDO' and registro.activo(r['registro'])['candidate_id'] == d['candidate_id']


def test_050_rf65_un_pronostico_de_otro_dataset_o_sin_mejora_no_pasa(tmp_path):
    """050:RF-65 — con otro dataset que el preparado aquí, o sin la mejora fijada sobre el perfil, no pasa."""
    carpeta, preparados = _pronostico_traido(tmp_path / 'a', huella_colab='f' * 64, wape_modelo_extra=0.02)
    m = json.loads((carpeta / 'candidato.json').read_text(encoding='utf-8'))
    r = ac.examinar_pronostico_traido(carpeta, m, preparados['pronostico_demanda'], mejora_wape=0.02)
    assert r['pasa'] is False and any('dataset' in x for x in r['motivos'])
    carpeta, preparados = _pronostico_traido(tmp_path / 'b', huella_colab='d' * 64, wape_modelo_extra=0.099)
    m = json.loads((carpeta / 'candidato.json').read_text(encoding='utf-8'))
    r = ac.examinar_pronostico_traido(carpeta, m, preparados['pronostico_demanda'], mejora_wape=0.02)
    assert r['pasa'] is False and any('perfil' in x for x in r['motivos'])


def test_050_rf66_lo_que_su_puerta_ya_registro_no_se_registra_otra_vez(tmp_path):
    """050:RF-66 — la PINN y el intérprete registran en 043 desde su propia puerta: se anota su decisión y no se crea
    otro candidato."""
    traidos = tmp_path / 'traidos'
    carpeta = _traido(traidos, 'pinn_gemelo')
    registro = RegistroModelo(tmp_path / 'registro')

    def examinar(_c, _m, _p):
        return {'registrado': {'status': 'RECHAZADO', 'promovido': False, 'motivo': 'no mejora la física'}}
    r = ac.puerta_local_de_traido(carpeta, registro=registro,
                                  preparados={'pinn_gemelo': {'huella': PAQUETE, 'origen': str(tmp_path)}},
                                  examinadores={'pinn_gemelo': examinar})
    assert r['status'] == 'RECHAZADO' and r['registrado_por_su_puerta'] is True and r['activado'] is False
    assert not (tmp_path / 'registro').exists() or not any((tmp_path / 'registro').iterdir())
    assert ac.candidatos_sin_puerta(traidos) == []
    assert os.path.isfile(str(carpeta) + ac.SUFIJO_PUERTA)


# --------------------------------------------- 113:RF-107: lo que la puerta no llegó a examinar se examina otra vez

def test_113_rf107_el_traido_que_no_se_pudo_examinar_queda_pendiente_sin_marca(tmp_path):
    """113:RF-107 — la GPU de otro: el candidato no se registra ni se marca, y el ciclo siguiente lo examina."""
    traidos = tmp_path / 'traidos'
    carpeta = _traido(traidos, 'pinn_gemelo')
    registro = RegistroModelo(tmp_path / 'registro')
    preparados = {'pinn_gemelo': {'huella': PAQUETE, 'origen': str(tmp_path / 'gemelo')}}
    r = ac.puerta_local_de_traido(carpeta, registro=registro, preparados=preparados,
                                  examinadores={'pinn_gemelo': lambda *_a: {'reintentar': 'la GPU la tiene la suite'}})
    assert r['status'] == 'PENDIENTE' and r['motivos'] == ['la GPU la tiene la suite']
    assert ac.candidatos_sin_puerta(traidos) == [carpeta]
    assert not (tmp_path / 'registro' / 'pinn_gemelo').exists()


def test_113_rf107_la_pinn_ocupada_y_la_decision_del_interprete_se_leen_bien(tmp_path, monkeypatch):
    """113:RF-107 — un informe de la PINN sin decisión (``sin_gpu``) pide reintentar; el del intérprete deja su decisión
    dentro de ``ordenes``, y su estado y sus fallos llegan al registro de la puerta."""
    herramienta = cargar_herramienta('aprendizaje_continuo.py')
    monkeypatch.setattr(herramienta, '_informe_de', lambda _orden, _salida: (3, {'entrenado': False, 'sin_gpu': True,
                                                                                 'motivo': 'sin GPU CUDA'}))
    assert herramienta._examinar_pinn(tmp_path / 'c', {}, {}) == {'reintentar': 'sin GPU CUDA'}
    monkeypatch.setattr(herramienta, '_informe_de', lambda _orden, _salida: (0, {'status': 'RECHAZADO',
                                                                                 'promovido': False}))
    assert herramienta._examinar_pinn(tmp_path / 'c', {}, {})['registrado']['status'] == 'RECHAZADO'
    informe = {'ordenes': {'status': 'RECHAZADO', 'promovido': False, 'candidate_id': 'c1',
                           'decision': {'status': 'RECHAZADO', 'fallos': ['acierto_tarea 0.955 bajo 0.98']}},
               'training_completed': True}
    hecho = herramienta._decision_del_interprete(0, informe)['registrado']
    assert hecho['status'] == 'RECHAZADO' and hecho['candidate_id'] == 'c1'
    assert hecho['fallos'] == ['acierto_tarea 0.955 bajo 0.98']
    assert 'reintentar' in herramienta._decision_del_interprete(2, {'status': 'BLOQUEADO_POR_DATOS',
                                                                    'error': 'se conserva una ejecución existente'})


# --------------------------------------------- 050:RF-67: el intérprete con validación cruzada, con su puerta sola

def test_050_rf67_el_interprete_con_validacion_cruzada_pasa_su_puerta_sola(tmp_path, monkeypatch):
    """050:RF-67 — auditoría del 06-12: los tres candidatos de ``interprete_ordenes_cruzada`` volvieron de Colab y
    quedaron «bloqueados por datos» porque su familia no tenía examinador. Su puerta es la del intérprete
    (``asistente_entrenar.py --examinar-colab <candidato> --corpus <corpus>``), con el corpus del ``preparar.json`` de su
    paquete; su decisión se anota como la deja la herramienta (113:RF-107) y, si no llega a decidir, queda pendiente."""
    herramienta = cargar_herramienta('aprendizaje_continuo.py')
    preparacion = tmp_path / 'colab' / 'interprete_ordenes_cruzada' / '20261206_000000'
    corpus = preparacion / 'preparar_integral' / 'corpus'
    corpus.mkdir(parents=True)
    (preparacion / 'preparar.json').write_text(json.dumps({'preparado': True, 'corpus_completo': str(corpus)}),
                                               encoding='utf-8')
    preparados = tmp_path / 'preparados.json'
    preparados.write_text(json.dumps({'interprete_ordenes_cruzada': {'huella': PAQUETE,
                                                                     'origen': str(preparacion / 'para_colab')}}),
                          encoding='utf-8')
    traidos = tmp_path / 'traidos'
    carpeta = _traido(traidos, 'interprete_ordenes_cruzada')
    ordenes = []
    monkeypatch.setattr(herramienta, '_informe_de', lambda orden, _salida: ordenes.append(orden) or (0, {
        'ordenes': {'status': 'PROMOVIDO', 'promovido': True, 'candidate_id': 'c9',
                    'decision': {'status': 'PROMOVIDO', 'fallos': []}}, 'training_completed': True}))
    salida = tmp_path / 'informe.json'
    with contextlib.redirect_stdout(io.StringIO()):
        assert herramienta.main(['vinculados', '--registro', str(tmp_path / 'registro'), '--traidos', str(traidos),
                                 '--preparados', str(preparados), '--salida', str(salida)]) == 0
    fila = json.loads(salida.read_text(encoding='utf-8'))['colab'][0]
    assert fila['status'] == 'PROMOVIDO' and fila['registrado_por_su_puerta'] is True, fila
    assert fila['candidate_id'] == 'c9' and fila['activado'] is True
    assert len(ordenes) == 1 and ordenes[0][1].endswith('asistente_entrenar.py')
    orden = ordenes[0]
    assert orden[orden.index('--examinar-colab') + 1] == str(carpeta) and orden[orden.index('--corpus') + 1] == str(corpus)
    assert 'interprete_ordenes_cruzada' not in ac.SIN_PUERTA_AUTOMATICA
    otro = _traido(traidos, 'interprete_ordenes_cruzada', 'cand2')
    monkeypatch.setattr(herramienta, '_informe_de', lambda _orden, _salida: (2, None))
    r = ac.puerta_local_de_traido(otro, registro=RegistroModelo(tmp_path / 'registro'),
                                  preparados=json.loads(preparados.read_text(encoding='utf-8')),
                                  examinadores={'interprete_ordenes_cruzada': herramienta._examinar_interprete})
    assert r['status'] == 'PENDIENTE' and ac.candidatos_sin_puerta(traidos) == [otro]


def test_089_rf137_la_emision_de_colab_aprobada_llega_a_la_proyeccion(tmp_path):
    """089:RF-137, 089:RF-135 — un pronóstico de Colab que pasa su puerta local y trae su emisión (``pronostico.json`` con
    ``maximas``) la deja en 043 con el candidato, y la proyección del espacio la usa sin conjunto del 050; sin ella,
    el modelo aprobado no tenía nada con que entrar en la proyección (vuelve sin pesos)."""
    from convertersmartgrid.adaptadores import proyeccion_anual as pa

    carpeta, preparados = _pronostico_traido(tmp_path, huella_colab='d' * 64, wape_modelo_extra=0.02)
    (carpeta / 'pronostico.json').write_text(json.dumps({'marca': 'pronostico', 'clase': 'cabecera', 'maximas': {
        'cabecera:A:kW': {'valor': 123.5, 'algorithm': 'nhits', 'unit': 'kW'}}}), encoding='utf-8')
    registro = RegistroModelo(tmp_path / 'registro')
    examinar = lambda c, mm, p: ac.examinar_pronostico_traido(c, mm, p, mejora_wape=0.02)  # noqa: E731
    d = ac.puerta_local_de_traido(carpeta, registro=registro, preparados=preparados,
                                  examinadores={'pronostico_demanda': examinar})
    assert d['status'] == 'PROMOVIDO', d
    nombre = ac.nombre_pronostico('esp1', 'cabecera', 'kW')
    assert 'pronostico.json' in registro.detalle(nombre, d['candidate_id'])['artifacts']
    ciclo = pa.ganador_del_ciclo(en_uso=lambda _f: None, espacio='esp1', registro=registro)
    assert ciclo['usado'] is True and ciclo['maximas'] == {'cabecera:A:kW': 123.5}
    assert ciclo['grupos']['cabecera|kW'] == {'registro': nombre, 'candidate_id': d['candidate_id'], 'metodo': 'nhits',
                                              'tipo': 'modelo', 'origen': 'colab', 'emision': 'traida'}
