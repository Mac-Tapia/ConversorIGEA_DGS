"""113:RF-94 a RF-98: cuándo se reentrena una familia y que se reentrene solo en Colab (H100).

Usuario, 2026-12-06: «cuándo se debería reentrenar no debería ser cada vez que le da la gana: debe haber un requisito y
criterios»; «si existe un dataset ya, lo necesario es nuevo; con el mismo, de nada servirá reentrenar»; «todos deberían
lanzarse en H100». El 06-12 a las 04:26 la web entrenó el PINN en la RTX 4060 con 45 órdenes que el operador había
confirmado todas, y de 04:25 a 04:27 la cuenta de Colab que bajaba (24, 23, 22) pidió un ciclo por minuto.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion import criterios_reentreno as cr
from convertersmartgrid.aplicacion import entrenamiento_remoto as er

AHORA = datetime(2026, 12, 6, 10, 0, tzinfo=timezone(timedelta(hours=-5)))


def _ordenes(confirmadas: int, corregidas: int) -> list[dict]:
    return [{'origen': 'confirmado'}] * confirmadas + [{'origen': 'corregido'}] * corregidas


# ------------------------------------------------------------------------------------- RF-95: los tres criterios

def test_113_rf95_las_45_ordenes_confirmadas_no_piden_reentrenar_el_interprete():
    """113:RF-95 — el caso del 06-12: 45 órdenes nuevas, todas confirmadas, con modelo en uso: no hay volumen (mínimo
    50) ni necesidad (ninguna corregida). Antes bastaban 20 para entrenar."""
    d = cr.decidir('interprete_ordenes', nuevos=45, al_entrenar=0, hay_modelo_en_uso=True,
                   medida=cr.fraccion_corregidas(_ordenes(45, 0)), en_uso_desde=AHORA - timedelta(days=20), ahora=AHORA)
    assert d['recomendar'] is False
    assert d['criterios']['volumen']['cumple'] is False and d['criterios']['necesidad']['cumple'] is False


def test_113_rf95_con_volumen_y_sin_necesidad_los_datos_se_acumulan():
    """113:RF-95 — 80 órdenes nuevas, todas confirmadas, con un modelo de 20 días: el modelo en uso sirve."""
    d = cr.decidir('interprete_ordenes', nuevos=80, al_entrenar=100, hay_modelo_en_uso=True,
                   medida=cr.fraccion_corregidas(_ordenes(80, 0)), en_uso_desde=AHORA - timedelta(days=20),
                   ultimo_entrenamiento=AHORA - timedelta(days=30), ahora=AHORA)
    assert d['recomendar'] is False and 'se acumulan' in d['motivo']
    assert d['criterios']['volumen']['cumple'] is True


def test_113_rf95_con_volumen_necesidad_y_espera_se_recomienda_en_colab_h100():
    """113:RF-95 — 80 nuevas con 12 corregidas (15 % ≥ 10 %), último paquete hace 10 días: se recomienda, en la H100."""
    d = cr.decidir('interprete_ordenes', nuevos=80, al_entrenar=100, hay_modelo_en_uso=True,
                   medida=cr.fraccion_corregidas(_ordenes(68, 12)), en_uso_desde=AHORA - timedelta(days=20),
                   ultimo_entrenamiento=AHORA - timedelta(days=10), ahora=AHORA)
    assert d['recomendar'] is True and d['donde'] == 'Colab (H100)'
    assert all(c['cumple'] for c in d['criterios'].values())


def test_113_rf95_la_espera_minima_frena_un_reentreno_seguido():
    """113:RF-95 — con todo lo demás, a los 3 días del último paquete se espera a los 7."""
    d = cr.decidir('interprete_ordenes', nuevos=80, al_entrenar=100, hay_modelo_en_uso=True,
                   medida=0.5, en_uso_desde=AHORA - timedelta(days=20),
                   ultimo_entrenamiento=AHORA - timedelta(days=3), ahora=AHORA)
    assert d['recomendar'] is False and d['criterios']['espera']['cumple'] is False


def test_113_rf95_sin_modelo_en_uso_basta_el_volumen():
    """113:RF-95 — sin modelo en uso hay necesidad y no hay espera: 29 episodios de los agentes lo piden."""
    d = cr.decidir('masac_obras', nuevos=29, al_entrenar=0, hay_modelo_en_uso=False,
                   ultimo_entrenamiento=AHORA - timedelta(days=1), ahora=AHORA)
    assert d['recomendar'] is True and 'no hay modelo en uso' in d['motivo']


def test_113_rf95_un_modelo_viejo_se_reentrena_con_datos_nuevos():
    """113:RF-95 — sin medida que falle, un modelo de 200 días con volumen se reentrena."""
    d = cr.decidir('pinn_gemelo', nuevos=12, al_entrenar=40, hay_modelo_en_uso=True,
                   en_uso_desde=AHORA - timedelta(days=200), ahora=AHORA)
    assert d['recomendar'] is True and d['criterios']['necesidad']['edad_dias'] == 200


def test_113_rf95_una_familia_sin_criterio_no_se_decide():
    with pytest.raises(ValueError):
        cr.decidir('otra', nuevos=1, hay_modelo_en_uso=False)


# ------------------------------------------------------------------------------- RF-97: el mismo dataset no sale

def test_113_rf97_rf155_el_mismo_dataset_no_se_sube_ni_con_otro_codigo(tmp_path):
    """113:RF-97, RF-155 — preparar dos veces el mismo dataset: la segunda no sube nada, tampoco con otra revisión del
    código (cualquier commit la cambia); con un corpus cambiado, sí."""
    datos = tmp_path / 'datos'
    datos.mkdir()
    (datos / 'ordenes.jsonl').write_text('{"texto": "convierte el sistema"}\n', encoding='utf-8')
    destino = tmp_path / 'drive' / 'paquetes'
    revision, otra = 'a' * 40, 'b' * 40
    m = er.preparar_paquete(datos, familia='interprete_ordenes', revision=revision, destino=destino,
                            repositorio='usuario/repo')
    registro = tmp_path / 'preparados.json'
    er.registrar_preparado(registro, familia='interprete_ordenes', origen=datos, ejemplos=1, huella=m['huella'],
                           revision=revision)
    anterior = er.leer_preparados(registro)['interprete_ordenes']
    antes = sorted(p.name for p in destino.iterdir())
    with pytest.raises(er.DatasetRepetido, match='mismo dataset'):
        er.preparar_paquete(datos, familia='interprete_ordenes', revision=revision, destino=destino,
                            repositorio='usuario/repo', anterior=anterior)
    assert sorted(p.name for p in destino.iterdir()) == antes
    with pytest.raises(er.DatasetRepetido, match='mismo dataset'):
        er.preparar_paquete(datos, familia='interprete_ordenes', revision=otra, destino=destino,
                            repositorio='usuario/repo', anterior=anterior)
    assert sorted(p.name for p in destino.iterdir()) == antes


def _dataset_de_ordenes(carpeta, n):
    carpeta.mkdir(exist_ok=True)
    (carpeta / 'ordenes.jsonl').write_text(''.join(f'{{"texto": "orden {i}"}}\n' for i in range(n)),
                                           encoding='utf-8')


def test_113_rf155_solo_sale_un_dataset_mas_amplio_que_el_entrenado(tmp_path):
    """113:RF-155 — el intérprete entrenó con 100 órdenes: con 120 (20 nuevas) no sale, porque pide 50 nuevas y el
    20 % de las entrenadas; con 150, sí. El mensaje dice cuántas hay y cuántas faltan."""
    datos, destino = tmp_path / 'datos', tmp_path / 'drive' / 'paquetes'
    anterior = {'huella': 'f' * 64, 'revision': 'a' * 40, 'ejemplos': 100, 'preparado': '2026-12-06T10:00:00'}
    _dataset_de_ordenes(datos, 120)
    with pytest.raises(er.DatasetRepetido, match='20 nuevos.*al menos 50'):
        er.preparar_paquete(datos, familia='interprete_ordenes', revision='b' * 40, destino=destino,
                            repositorio='usuario/repo', anterior=anterior)
    assert not destino.exists() or not any(p.name.startswith('interprete') for p in destino.iterdir())
    _dataset_de_ordenes(datos, 150)
    m = er.preparar_paquete(datos, familia='interprete_ordenes', revision='b' * 40, destino=destino,
                            repositorio='usuario/repo', anterior=anterior)
    assert m['huella'] != anterior['huella']


def test_113_rf155_la_fraccion_manda_cuando_el_dataset_ya_es_grande():
    """113:RF-155 — con 1000 entrenadas, 60 nuevas no bastan (pide el 20 %: 200)."""
    anterior = {'huella': 'f' * 64, 'revision': 'a' * 40, 'ejemplos': 1000}
    with pytest.raises(er.DatasetRepetido, match='al menos 200'):
        er.exigir_dataset_nuevo(anterior, huella='e' * 64, revision='a' * 40, familia='interprete_ordenes',
                                ejemplos=1060)
    er.exigir_dataset_nuevo(anterior, huella='e' * 64, revision='a' * 40, familia='interprete_ordenes', ejemplos=1200)


def test_113_rf155_un_corpus_entero_crece_con_otra_huella():
    """113:RF-155 — el conocimiento del asistente (una norma nueva) cambia sin sumar filas: otra huella basta; la misma,
    no."""
    anterior = {'huella': 'f' * 64, 'revision': 'a' * 40, 'ejemplos': 300}
    er.exigir_dataset_nuevo(anterior, huella='e' * 64, revision='a' * 40, familia='asistente_conocimiento',
                            ejemplos=300)
    with pytest.raises(er.DatasetRepetido):
        er.exigir_dataset_nuevo(anterior, huella='f' * 64, revision='b' * 40, familia='asistente_conocimiento',
                                ejemplos=300)


# ------------------------------------------------------------------------- RF-98: la cuenta que baja no es nueva

def test_113_rf98_la_cuenta_de_colab_que_baja_no_pide_otro_ciclo(monkeypatch, tmp_path):
    """113:RF-98 — 24, 23, 22: un solo ciclo; 25 vuelve a pedirlo."""
    from convertersmartgrid.aplicacion.asistente import almacen, vigilancia

    monkeypatch.setattr(almacen, 'raiz', lambda: tmp_path)
    pedidos = []
    cuenta = {'colab': 24}
    v = vigilancia.Vigilante(listar_trabajos=list, reintentar=lambda _j: None, entrenar_gemelo=lambda: None,
                             entrenar_asistente=lambda: None, contar_nuevos=lambda: (0, 0),
                             contar_vinculados=lambda: dict(cuenta), repo=tmp_path, proceso_vivo=lambda _f: True,
                             ciclo=lambda motivos: pedidos.append(motivos))
    monkeypatch.setattr(vigilancia, 'toca_suite', lambda *_a, **_k: False)
    for n in (24, 23, 22):
        cuenta['colab'] = n
        v.tic()
    assert len(pedidos) == 1
    cuenta['colab'] = 25
    v.tic()
    assert len(pedidos) == 2


def _vigilante(monkeypatch, tmp_path, cuenta, ciclo):
    from convertersmartgrid.aplicacion.asistente import almacen, vigilancia

    monkeypatch.setattr(almacen, 'raiz', lambda: tmp_path)
    monkeypatch.setattr(vigilancia, 'toca_suite', lambda *_a, **_k: False)
    return vigilancia.Vigilante(listar_trabajos=list, reintentar=lambda _j: None, entrenar_gemelo=lambda: None,
                                entrenar_asistente=lambda: None, contar_nuevos=lambda: (0, cuenta['ordenes']),
                                repo=tmp_path, proceso_vivo=lambda _f: True, ciclo=ciclo)


def test_113_rf104_las_ordenes_que_vuelven_tras_un_ciclo_piden_otro(monkeypatch, tmp_path):
    """113:RF-104 — 45 órdenes, el ciclo las consume (0) y llegan 30: dos ciclos, no uno."""
    pedidos, cuenta = [], {'ordenes': 45}
    v = _vigilante(monkeypatch, tmp_path, cuenta, lambda motivos: pedidos.append(motivos))
    for n in (45, 0, 30):
        cuenta['ordenes'] = n
        v.tic()
    assert len(pedidos) == 2


def test_113_rf104_el_ciclo_no_admitido_se_pide_otra_vez_sin_repetir_el_aviso(monkeypatch, tmp_path):
    """113:RF-104 — mientras la web no admite el ciclo, se vuelve a pedir cada vuelta con los mismos motivos, pero el
    aviso «asistente:45» queda una sola vez en ``avisos.jsonl``; admitido, no se pide más."""
    from convertersmartgrid.aplicacion.asistente import almacen

    pedidos, cuenta, admite = [], {'ordenes': 45}, {'si': False}

    def ciclo(motivos):
        pedidos.append(list(motivos))
        return admite['si']

    v = _vigilante(monkeypatch, tmp_path, cuenta, ciclo)
    for _ in range(3):
        v.tic()
    admite['si'] = True
    v.tic()
    v.tic()
    assert len(pedidos) == 4 and all(p == pedidos[0] for p in pedidos)
    assert sum(1 for a in almacen.leer('avisos') if str(a.get('clave')).startswith('asistente:')) == 1


# ---------------------------------------------------------------- RF-94, RF-96: la web no entrena; recomienda

def test_113_rf94_sin_la_orden_explicita_el_ciclo_no_entrena_en_el_equipo(monkeypatch):
    from convertersmartgrid.presentacion.web import app

    monkeypatch.delenv('CSG_ENTRENAR_EN_EQUIPO', raising=False)
    assert app.entrenamiento_en_equipo() is False
    monkeypatch.setenv('CSG_ENTRENAR_EN_EQUIPO', '1')
    assert app.entrenamiento_en_equipo() is True


def test_113_rf156_el_boton_reentrenar_del_asistente_no_entrena_en_el_equipo(monkeypatch, tmp_path):
    """113:RF-156 — sin la orden expresa, «Reentrenar» del asistente no lanza ningún proceso: remite a Colab."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.services import UserError

    monkeypatch.delenv('CSG_ENTRENAR_EN_EQUIPO', raising=False)
    lanzados = []
    ctx = SimpleNamespace(run_process=lambda *a, **k: lanzados.append(a) or 0, log=lambda *_: None)
    ws = SimpleNamespace(id='ws1', out_dir=tmp_path)
    with pytest.raises(UserError, match='Entrenar en Colab'):
        services._asistente_entrenar(ws, ctx)
    assert lanzados == []


def test_113_rf94_el_ciclo_automatico_solo_recomienda_y_examina_lo_de_colab(monkeypatch, tmp_path):
    """113:RF-94 — sin ``CSG_ENTRENAR_EN_EQUIPO`` el trabajo del ciclo no lanza ``aprendizaje_continuo.py plan``: anota
    las recomendaciones y corre la etapa de lo que vuelve de Colab."""
    from convertersmartgrid.aplicacion.asistente import almacen
    from convertersmartgrid.presentacion.web import app, services

    monkeypatch.delenv('CSG_ENTRENAR_EN_EQUIPO', raising=False)
    monkeypatch.setenv('CSG_AUTOENTRENAMIENTO', '1')
    monkeypatch.setattr(almacen, 'raiz', lambda: tmp_path / '_asistente')
    monkeypatch.setattr(app, '_espacios_de_aceptacion', set)
    monkeypatch.setattr(app, '_espacio_de_la_ultima_corrida', lambda _j, _e: 'ws1')
    decision = {'familia': 'masac_obras', 'recomendar': True, 'motivo': '29 episodios nuevos'}
    monkeypatch.setattr(services, 'anotar_recomendaciones_de_reentreno', lambda: [decision])
    etapas = []
    monkeypatch.setattr(app, 'etapa_vinculados', lambda ctx, ceder, raiz: etapas.append(raiz) or {'colab': []})

    class Ctx:
        def __init__(self):
            self.logs, self.procesos = [], []
            self.job = type('J', (), {'id': 'j1'})()

        def log(self, m):
            self.logs.append(m)

        def check_cancel(self):
            pass

        def pendientes(self):
            return []

        def run_process(self, orden, **_k):
            self.procesos.append(orden)
            return 0

    class Jobs:
        def __init__(self):
            self.fn = None

        def list(self):
            return []

        def submit(self, espacio, kind, titulo, fn, **_k):
            self.fn, self.kind = fn, kind
            return 'trabajo'

    jobs = Jobs()
    assert app.encolar_ciclo_aprendizaje(jobs, ['29 episodios'], gpu_de_otro=lambda: None) == 'trabajo'
    ctx = Ctx()
    salida = jobs.fn(ctx)
    # 050:RF-70: reconstruir el dataset v2 con sus fuentes nuevas no es entrenar.
    entrenos = [o for o in ctx.procesos if not str(o[1]).endswith('construir_dataset_entrenamiento.py')]
    assert entrenos == [] and etapas, 'entrenó en el equipo o no examinó lo de Colab'
    assert salida['estado'] == 'sin_entrenar_en_el_equipo' and salida['recomendaciones'] == [decision]
    assert any('29 episodios nuevos' in m for m in ctx.logs)


def test_113_rf96_una_linea_solo_cuando_cambia_la_decision(monkeypatch, tmp_path):
    from convertersmartgrid.aplicacion.asistente import almacen
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(almacen, 'raiz', lambda: tmp_path)
    decisiones = [{'familia': 'pinn_gemelo', 'recomendar': False, 'motivo': '3 episodios nuevos: faltan'}]
    monkeypatch.setattr(services, 'recomendaciones_de_reentreno', lambda ahora=None, presupuesto_s=0: [dict(d) for d in decisiones])
    for _ in range(3):
        services.anotar_recomendaciones_de_reentreno()
    decisiones[0].update(recomendar=True, motivo='12 episodios nuevos y no hay modelo en uso')
    services.anotar_recomendaciones_de_reentreno()
    lineas = (tmp_path / 'aprendizaje' / 'reentreno.jsonl').read_text(encoding='utf-8').splitlines()
    assert len(lineas) == 2 and json.loads(lineas[-1])['resumen'] == {'pinn_gemelo': [True, decisiones[0]['motivo']]}


# ------------------------------------------------------------- RF-99: dos opciones, Colab por defecto; carril e hilos

def test_113_rf99_colab_es_la_opcion_por_defecto_con_drive(tmp_path):
    con = {o['donde']: o for o in er.opciones_de_entrenamiento(tmp_path)}
    assert con['colab']['por_defecto'] is True and con['local']['por_defecto'] is False
    assert con['local']['disponible'] is True and 'H100' in con['colab']['texto']
    sin = {o['donde']: o for o in er.opciones_de_entrenamiento(None)}
    assert sin['local']['por_defecto'] is True and sin['colab']['disponible'] is False


def test_113_rf99_reentrenar_la_pinn_va_en_el_carril_de_aprendizaje():
    from convertersmartgrid.presentacion.web import jobs

    assert jobs.carril_de('gemelo_entrenar') == 'aprendizaje'
    assert jobs.carril_de('asistente_entrenar') == 'aprendizaje'
    assert jobs.carril_de('aprendizaje:colab') == 'aprendizaje'


def test_113_rf99_un_entrenamiento_local_usa_la_mitad_de_los_hilos_y_prioridad_baja(monkeypatch):
    """113:RF-99, RF-112 — la mitad de los núcleos y prioridad baja; lo que fijó el operador al abrir la web se respeta,
    y el hilo único que pone una conversión en curso (065:RF-25) no se hereda."""
    import subprocess

    from convertersmartgrid.presentacion.web import jobs

    monkeypatch.setattr(jobs, 'HILOS_DEL_OPERADOR', {'MKL_NUM_THREADS': '3'})
    entorno, banderas = jobs.entorno_de_entrenamiento_local({'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1'},
                                                            nucleos=16)
    assert entorno['OMP_NUM_THREADS'] == '8' and entorno['OPENBLAS_NUM_THREADS'] == '8'
    assert entorno['MKL_NUM_THREADS'] == '3', 'lo que fijó el operador se respeta'
    assert banderas == getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)
    assert jobs.entorno_de_entrenamiento_local({}, nucleos=1)[0]['OMP_NUM_THREADS'] == '1'


# ------------------------------------------------------------------- RF-100: cada destino con su presupuesto

def test_113_rf100_cada_destino_con_su_presupuesto_segun_sus_recursos(tmp_path):
    colab, local = er.presupuesto_de('colab'), er.presupuesto_de('local')
    assert colab['gpu'] == 'H100' and colab['vram_gib'] == 80 and colab['semillas'] == 3
    assert colab['ajustes'] == er.AJUSTES_GPU_GRANDE and colab['unidades_a_la_vez'] == er.PARALELO_MAX
    assert local['semillas'] == 1 and local['unidades_a_la_vez'] == 1 and local['tiempo_max_h'] == 6
    assert local['ajustes']['interprete_ordenes'] == '--afinar-lote 32'
    assert local['ajustes']['pronostico_demanda'] == '--lote 64'
    opciones = {o['donde']: o for o in er.opciones_de_entrenamiento(tmp_path)}
    assert 'H100' in opciones['colab']['presupuesto'] and '6 h' in opciones['local']['presupuesto']
    with pytest.raises(ValueError):
        er.presupuesto_de('otro')


def test_113_rf100_sin_ram_libre_el_entrenamiento_local_no_empieza(monkeypatch):
    from convertersmartgrid.presentacion.web import jobs

    monkeypatch.delenv('CSG_ENTRENAR_RAM_MIN_GIB', raising=False)
    assert jobs.entrena_en_el_equipo('gemelo_entrenar') and jobs.entrena_en_el_equipo('aprendizaje:abc')
    assert not jobs.entrena_en_el_equipo('colab_preparar') and not jobs.entrena_en_el_equipo('aprendizaje:colab')

    with pytest.raises(jobs.SinRamParaEntrenar, match='Colab'):
        jobs.exigir_ram_local(2.5)
    jobs.exigir_ram_local(6.0)
    assert jobs.presupuesto_local_s() == 6 * 3600


# ------------------------------------------------- RF-101 y RF-102: la vuelta de Colab no se pierde (auditoría 06-12)

def _paquete_y_candidato(tmp_path, *, revision_paquete, revision_candidato, nombre='c1', texto='convierte'):
    datos = tmp_path / f'datos_{nombre}'
    datos.mkdir()
    (datos / 'ordenes.jsonl').write_text(json.dumps({'texto': texto}) + '\n', encoding='utf-8')
    paquete = er.preparar_paquete(datos, familia='interprete_ordenes', revision=revision_paquete,
                                  destino=tmp_path / 'drive' / 'paquetes', repositorio='usuario/repo')
    c = tmp_path / 'drive' / 'candidatos' / nombre
    c.mkdir(parents=True)
    (c / 'modelo.bin').write_bytes(b'pesos')
    m = er.manifiesto_candidato(familia='interprete_ordenes', revision=revision_candidato, paquete=paquete['huella'],
                                semilla=11, entorno={'gpu': 'H100'}, hiperparametros={}, metricas={}, carpeta=c)
    (c / 'candidato.json').write_text(json.dumps(m), encoding='utf-8')
    return paquete, c


def test_113_rf101_un_candidato_de_una_revision_antecesora_se_trae(tmp_path):
    """113:RF-101 — Colab entrenó con la revisión A; la web avanzó a B: con A antecesora de B se trae; sin serlo, no."""
    vieja, nueva = 'a' * 40, 'b' * 40
    _paquete_y_candidato(tmp_path, revision_paquete=vieja, revision_candidato=vieja)
    paquetes = er.paquetes_de(tmp_path / 'drive' / 'paquetes')
    sin, = er.traer_candidatos(tmp_path / 'drive' / 'candidatos', tmp_path / 'traidos', revision=nueva,
                               paquetes=paquetes)
    assert sin['aceptado'] is False and 'revisión' in sin['motivo']
    con, = er.traer_candidatos(tmp_path / 'drive' / 'candidatos', tmp_path / 'traidos', revision=nueva,
                               paquetes=paquetes, antecesora=lambda r: r == vieja)
    assert con['aceptado'] is True


def test_113_rf102_cada_paquete_de_una_familia_conserva_su_dato_local(tmp_path):
    """113:RF-102 — dos paquetes del intérprete: el candidato del primero aún encuentra lo suyo."""
    registro = tmp_path / 'preparados.json'
    rev = 'a' * 40
    p1, _ = _paquete_y_candidato(tmp_path, revision_paquete=rev, revision_candidato=rev, nombre='c1', texto='uno')
    er.registrar_preparado(registro, familia='interprete_ordenes', origen=tmp_path / 'datos_c1', ejemplos=1,
                           huella=p1['huella'], revision=rev)
    p2, _ = _paquete_y_candidato(tmp_path, revision_paquete=rev, revision_candidato=rev, nombre='c2', texto='dos')
    er.registrar_preparado(registro, familia='interprete_ordenes', origen=tmp_path / 'datos_c2', ejemplos=1,
                           huella=p2['huella'], revision=rev)
    preparados = er.leer_preparados(registro)
    assert preparados['interprete_ordenes']['huella'] == p2['huella']
    assert er.preparado_de(preparados, 'interprete_ordenes', p1['huella'])['origen'].endswith('datos_c1')
    assert er.preparado_de(preparados, 'interprete_ordenes', p2['huella'])['origen'].endswith('datos_c2')
    assert er.preparado_de(preparados, 'interprete_ordenes', 'f' * 64) == {}


# ------------------------------------------------- RF-105: el modelo en uso de sus punteros, y lo nuevo desde él

def test_113_rf105_el_modelo_en_uso_y_lo_nuevo_salen_de_los_punteros_de_cada_familia(monkeypatch, tmp_path):
    """113:RF-105 — sin corte en ``vigilancia.json``: el PINN del puntero ``promovido.json`` del gemelo y el intérprete
    del suyo cuentan como modelos en uso, con la fecha del puntero; lo nuevo es lo posterior a esa fecha."""
    import json
    import os
    from datetime import datetime

    from convertersmartgrid.presentacion.web import services

    asistente, gemelo, agente = tmp_path / 'asistente', tmp_path / 'gemelo', tmp_path / 'agente'
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(asistente))
    monkeypatch.setenv('CSG_TWIN_DATA', str(gemelo))
    monkeypatch.setenv('CSG_AGENTE_DATA', str(agente))
    (gemelo / 'modelos').mkdir(parents=True)
    (gemelo / 'modelos' / 'promovido.json').write_text(
        json.dumps({'version': 'v1', 'fecha': '2026-11-30T13:27:45-05:00'}), encoding='utf-8')
    (asistente / 'modelos' / 'ordenes').mkdir(parents=True)
    (asistente / 'modelos' / 'ordenes' / 'promovido.json').write_text(
        json.dumps({'version': 'prov-1', 'fecha': '2026-11-12T20:22:51-05:00'}), encoding='utf-8')
    objetos = gemelo / 'objetos' / 'ab'
    objetos.mkdir(parents=True)
    corte = datetime.fromisoformat('2026-11-30T13:27:45-05:00').timestamp()
    for i in range(15):
        f = objetos / f'{i}.json'
        f.write_text('{}', encoding='utf-8')
        os.utime(f, (corte + (3600 if i >= 3 else -3600),) * 2)
    filas = [{'fecha': '2026-11-01T10:00:00-05:00', 'texto': 'a', 'origen': 'confirmado'}] * 4
    filas += [{'fecha': '2026-12-01T10:00:00-05:00', 'texto': 'b', 'origen': 'corregido'}]
    (asistente / 'ejemplos.jsonl').write_text(''.join(json.dumps(f) + '\n' for f in filas), encoding='utf-8')

    assert services.asistente_nuevos() == (12, 1)
    # 113:RF-185: la recomendación mira si cada episodio enseña; aquí se prueba solo la fecha del corte.
    from convertersmartgrid.adaptadores.digital_twin import episodios_utiles
    from convertersmartgrid.dominio.util import MemoPorFichero
    monkeypatch.setattr(episodios_utiles, '_ENSENA', MemoPorFichero())
    monkeypatch.setattr(episodios_utiles, '_a_quien_ensena', lambda _r: {'pinn_gemelo': True, 'pinn_fases': False})
    decisiones = {d['familia']: d for d in services.recomendaciones_de_reentreno(
        ahora=datetime.fromisoformat('2026-12-06T10:00:00-05:00'))}
    pinn = decisiones['pinn_gemelo']['criterios']
    assert pinn['volumen']['nuevos'] == 12 and pinn['volumen']['al_entrenar'] == 3
    assert pinn['necesidad']['edad_dias'] == 5 and 'no hay modelo en uso' not in pinn['necesidad']['motivos']
    interprete = decisiones['interprete_ordenes']['criterios']
    assert interprete['volumen']['nuevos'] == 1 and interprete['necesidad']['edad_dias'] == 23
    assert decisiones['madrl_obras']['criterios']['necesidad']['motivos'] == ['no hay modelo en uso']


def test_113_rf106_un_paquete_anterior_sin_revision_no_bloquea_el_nuevo():
    """113:RF-106 — el registro del 30-11 no guarda su revisión: no se sabe con qué se entrenó y el paquete sale;
    con una revisión registrada, el mismo dataset no."""
    from convertersmartgrid.aplicacion import entrenamiento_remoto as er

    viejo = {'huella': 'fb1eb9da' * 8, 'preparado': '2026-11-30T13:22:57'}
    er.exigir_dataset_nuevo(viejo, huella='fb1eb9da' * 8, revision='b' * 40)
    with pytest.raises(er.DatasetRepetido):
        er.exigir_dataset_nuevo({**viejo, 'revision': 'b' * 40}, huella='fb1eb9da' * 8, revision='b' * 40)


# ------------------------------------------------- RF-109: escrituras concurrentes sin perder ni romper nada

def test_113_rf109_el_corte_de_la_vigilancia_no_pierde_actualizaciones_a_la_vez(monkeypatch, tmp_path):
    """113:RF-109 — ocho hilos suman uno cada uno a ``vigilancia.json`` 25 veces: quedan las 200."""
    import threading

    from convertersmartgrid.aplicacion.asistente import almacen

    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path))

    def sumar(d):
        d['n'] = int(d.get('n') or 0) + 1

    hilos = [threading.Thread(target=lambda: [almacen.actualizar_json('vigilancia', sumar) for _ in range(25)])
             for _ in range(8)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert almacen.leer_json('vigilancia')['n'] == 200


def test_113_rf109_una_linea_rota_no_tumba_los_episodios_de_los_agentes(tmp_path):
    """113:RF-109 — un corte a mitad de escribir deja una línea rota: se salta y lo demás se lee."""
    from convertersmartgrid.adaptadores import coordinacion_agentes as ca

    ruta = tmp_path / 'txt' / 'EMPA.jsonl'
    ruta.parent.mkdir(parents=True)
    ruta.write_text('{"tipo": "a"}\n{"tipo": "b", "proced\n{"tipo": "c"}\n', encoding='utf-8')
    assert [e['tipo'] for e in ca._leer(ruta)] == ['a', 'c']


# ------------------------------------------------- RF-110: cancelar mientras el carril lo empieza

def test_113_rf110_un_trabajo_cancelado_antes_de_empezar_no_corre():
    """113:RF-110 — si la cancelación llega antes de que el carril lo pase a en curso, su cuerpo no corre."""
    from convertersmartgrid.presentacion.web.jobs import QUEUED, Job, JobManager

    corrio = []
    manager = JobManager(lambda *_a: None)
    try:
        job = Job(kind='prueba', title='prueba', workspace_id='w', lane='fondo', fn=lambda _ctx: corrio.append(1))
        job.cancel.set()
        manager._run(job)
        assert corrio == [] and job.status == QUEUED and job.started_at is None
    finally:
        manager.shutdown(timeout_s=5)


# ------------------------------------------------- RF-111: el ciclo de Colab no espera al operador

def test_113_rf111_el_ciclo_de_colab_se_encola_con_trabajos_del_operador_y_la_gpu_ocupada(monkeypatch, tmp_path):
    """113:RF-111 — sin entrenar en el equipo, un trabajo del operador en curso o la GPU de otro no lo rechazan."""
    from convertersmartgrid.aplicacion.asistente import almacen
    from convertersmartgrid.presentacion.web import app

    monkeypatch.delenv('CSG_ENTRENAR_EN_EQUIPO', raising=False)
    monkeypatch.setenv('CSG_AUTOENTRENAMIENTO', '1')
    monkeypatch.setattr(almacen, 'raiz', lambda: tmp_path / '_asistente')
    monkeypatch.setattr(app, '_espacios_de_aceptacion', set)
    monkeypatch.setattr(app, '_espacio_de_la_ultima_corrida', lambda _j, _e: 'ws1')
    operador = type('T', (), {'status': 'running', 'kind': 'calibracion', 'title': 'Calibrar'})()

    class Jobs:
        def list(self):
            return [operador]

        def submit(self, espacio, kind, titulo, fn, **_k):
            self.kind = kind
            return 'trabajo'

    jobs = Jobs()
    assert app.encolar_ciclo_aprendizaje(jobs, ['colab:3'], gpu_de_otro=lambda: 'la suite') == 'trabajo'
    assert jobs.kind == 'aprendizaje:colab'


# ------------------------------------------------- RF-113: el turno de DIgSILENT no se borra a otro

def test_113_rf113_el_turno_ajeno_no_se_borra_mientras_otro_tiene_la_guardia(tmp_path):
    """113:RF-113 — con la guardia en manos de otro proceso, liberar un dueño muerto no borra nada: se vuelve a mirar."""
    import json

    from convertersmartgrid.adaptadores import pf_arnes
    from convertersmartgrid.aplicacion.training_coordinator import abrir_guardia_exclusiva

    ruta = tmp_path / 'turno.json'
    dueno = {'pid': 999999, 'guion': 'obras_pf.py'}
    ruta.write_text(json.dumps(dueno), encoding='utf-8')
    otro = abrir_guardia_exclusiva(ruta.with_name(ruta.name + '.guard'))
    try:
        import time
        t = time.monotonic()
        pf_arnes._borrar_si_sigue(ruta, pf_arnes.leer_turno(ruta))
        assert ruta.is_file() and time.monotonic() - t < 15
    finally:
        otro.close()
    pf_arnes._borrar_si_sigue(ruta, pf_arnes.leer_turno(ruta))
    assert not ruta.is_file()


# ------------------------------------------------- RF-114: DIgSILENT solo desde su primera orden

def test_113_rf114_el_ajuste_corre_sus_pasos_sin_digsilent_mientras_otro_lo_tiene():
    """113:RF-114 — un ajuste empieza aunque otro trabajo tenga DIgSILENT: lo pedirá en su primera orden a él."""
    from convertersmartgrid.presentacion.web.jobs import FINISHED, Job, JobManager

    vistos = []
    manager = JobManager(lambda *_a: None)
    try:
        otro = Job(kind='pf_projects', title='Leer proyectos', workspace_id='w', lane='fondo', fn=lambda _c: None)
        manager.digsilent._dueno = otro
        job = Job(kind='ajuste_aplicar', title='Ajustar', workspace_id='w', lane='fondo', usa_digsilent=True,
                  fn=lambda ctx: vistos.append((ctx.tomar_digsilent is not None, manager.digsilent.dueno is otro)))
        manager._run(job)
        assert vistos == [(True, True)] and job.status in FINISHED
        assert manager.digsilent.dueno is otro, 'el ajuste no suelta lo que no tomó'
    finally:
        manager.digsilent._dueno = None
        manager.shutdown(timeout_s=5)


def test_113_rf115_la_memoria_de_los_trabajos_tiene_un_tope_comun():
    """113:RF-115: un proceso que no cabe en la memoria común espera diciendo quién la tiene; se cancela esperando;
    arranca al soltarse, y uno solo arranca aunque pase del presupuesto."""
    import threading

    from convertersmartgrid.presentacion.web.jobs import PresupuestoMemoria

    memoria = PresupuestoMemoria(lambda: 10.0)
    solo = memoria.reservar(25.0, 'Grande', lambda: False, lambda q: None)
    assert solo is not None
    memoria.soltar(solo)

    a = memoria.reservar(6.0, 'Calibración', lambda: False, lambda q: None)
    avisos: list[str] = []
    cancelar = threading.Event()
    assert memoria.reservar(6.0, 'Pronóstico', cancelar.is_set,
                            lambda q: (avisos.append(q), cancelar.set())) is None
    assert avisos == ['Calibración']

    resultado: list = []
    hilo = threading.Thread(target=lambda: resultado.append(
        memoria.reservar(6.0, 'Pronóstico', lambda: False, lambda q: None)))
    hilo.start()
    hilo.join(0.5)
    assert hilo.is_alive() and not resultado
    memoria.soltar(a)
    hilo.join(5)
    assert resultado and resultado[0] is not None
    assert memoria.en_uso() == 6.0


def test_113_rf116_el_ganador_de_colab_deja_su_emision_con_las_maximas():
    """113:RF-116: el ganador se ajusta con toda la historia y emite la máxima del día siguiente de cada objetivo; el
    conjunto promedia sus miembros y el combinado mezcla con el perfil por el peso de su primer tramo."""
    from datetime import datetime, timedelta

    import numpy as np

    from convertersmartgrid.adaptadores import pronostico_demanda as pd_

    inicio = datetime(2026, 1, 1)
    curva = [(inicio + timedelta(minutes=15 * i), 100.0 + (i % 96)) for i in range(96 * 40)]
    o = pd_.Objetivo(clase='cabecera', ident='A1', magnitud='kW', unidad='kW', curva=curva)
    vistos: list[tuple] = []

    class Falso:
        def __init__(self, nombre, semilla=0, **_k):
            self.nombre = nombre

        def ajustar(self, objetivos, hasta, pasos, exogenas, semilla):
            vistos.append((self.nombre, str(hasta)[:16], pasos))

        def predecir_todos(self, objetivos, hasta, pasos, exogenas):
            return {x.nombre: np.full(pasos, 500.0 if self.nombre == 'nhits' else 300.0) for x in objetivos}

    assert pd_.emitir_ganador([o], {'ganador': None}) is None
    e = pd_.emitir_ganador([o], {'ganador': 'nhits'}, fabrica=Falso)
    assert vistos == [('nhits', str(np.datetime64(curva[-1][0]))[:16], 96)]
    assert e['maximas']['cabecera:A1:kW']['valor'] == 500.0 and e['metodo'] == 'nhits'
    e = pd_.emitir_ganador([o], {'ganador': 'conjunto', 'modelos': {'conjunto': {'miembros': ['nhits', 'tft']}}},
                           fabrica=Falso)
    assert e['maximas']['cabecera:A1:kW']['valor'] == 400.0
    perfil = float(np.nanmax(pd_.predecir('semanal', *pd_.arreglos(o),
                                          pd_.malla(pd_.arreglos(o)[0][-1], pd_.arreglos(o)[0][-1] + np.timedelta64(1, 'D')))))
    e = pd_.emitir_ganador([o], {'ganador': 'combinado', 'mejor_perfil': 'semanal',
                                 'modelos': {'combinado': {'miembros': ['nhits', 'semanal'],
                                                           'pesos_por_tramo': {'0-1d': 0.0, '1-7d': 1.0}}}},
                           fabrica=Falso)
    assert abs(e['maximas']['cabecera:A1:kW']['valor'] - perfil) < 1e-6

# ------------------------------------------------- RF-177: los agentes, desde su último candidato entrenado

def test_113_rf177_los_episodios_de_los_agentes_se_cuentan_desde_su_ultimo_candidato(monkeypatch, tmp_path):
    """113:RF-177 — caso real del 14-12: 288 episodios de cuatro sistemas, el corte del ciclo ya en 288 (anotó el
    dataset sin entrenar) y un único MASAC rechazado hecho con 29. MASAC ve 259 nuevos de los 29; MAPPO-GAT, sin ningún
    candidato, los 288."""
    import json
    from datetime import datetime

    from convertersmartgrid.aplicacion import aprendizaje_continuo as ac
    from convertersmartgrid.aplicacion.model_registry import RegistroModelo
    from convertersmartgrid.presentacion.web import services

    assert ac.episodios_desde_el_entrenamiento({'txt/E': 5}, None) == (5, 0)
    assert ac.episodios_desde_el_entrenamiento({'txt/E': 5, 'mdb/E': 2},
                                               {'por_fichero': {'txt/E': {'lineas': 3}}}) == (4, 3)

    asistente, agente = tmp_path / 'asistente', tmp_path / 'agente'
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(asistente))
    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    monkeypatch.setenv('CSG_AGENTE_DATA', str(agente))
    (agente / 'episodios' / 'txt').mkdir(parents=True)
    (agente / 'episodios' / 'txt' / 'E.jsonl').write_text('{}\n' * 288, encoding='utf-8')
    asistente.mkdir(parents=True, exist_ok=True)
    (asistente / 'vigilancia.json').write_text(json.dumps({'vinculados': {'agentes': {'txt/E': 288}}}),
                                              encoding='utf-8')
    from convertersmartgrid.aplicacion.asistente import almacen
    RegistroModelo(almacen.ruta('model_registry')).registrar_candidato(
        'masac_obras', model_manifest={'familia': 'masac_obras'},
        dataset_manifest={'dataset_vigente': {'lineas': 29, 'por_fichero': {'txt/E': {'lineas': 29}}}},
        metrics={}, decision={'status': 'RECHAZADO', 'gates': {'approved': False}}, smoke_reload={'ok': False})

    decisiones = {d['familia']: d['criterios']['volumen'] for d in services.recomendaciones_de_reentreno(
        ahora=datetime.fromisoformat('2026-12-14T17:00:00-05:00'))}
    assert (decisiones['masac_obras']['nuevos'], decisiones['masac_obras']['al_entrenar']) == (259, 29)
    assert (decisiones['madrl_obras']['nuevos'], decisiones['madrl_obras']['al_entrenar']) == (288, 0)
    assert decisiones['madrl_obras']['cumple'] and decisiones['masac_obras']['cumple']


def test_113_rf184_el_mismo_dataset_termina_bien_sin_subir_y_no_como_fallo(tmp_path, monkeypatch):
    """113:RF-184 — el 21-12 el paquete de multitarea, con el mismo dataset que ya se entrenó, salía en rojo como
    «Falló» y el operador lo leía como algo roto. El trabajo termina bien, dice que no hay datos nuevos y no sube nada."""
    from convertersmartgrid.presentacion.web import entrenar_colab as ec
    from convertersmartgrid.presentacion.web import services

    class Ctx:
        def __init__(self):
            self.registro = []

        def log(self, m):
            self.registro.append(m)

        def progress(self, *a):
            pass

        def check_cancel(self):
            pass

    datos = tmp_path / 'datos'
    datos.mkdir()
    monkeypatch.setattr(ec, '_exigir', lambda ws, f, p, o: {'titulo': 'Modelo multitarea'})
    monkeypatch.setattr(ec, '_carpeta_nueva', lambda ws, f, p: tmp_path / 'carpeta')
    monkeypatch.setattr(ec, '_dataset_nuevo', lambda ws, ctx, f, c: (datos, {}))
    monkeypatch.setattr(services, 'git_web', lambda *a: 'a' * 40 if a[0] == 'rev-parse' else
                        ('origin/rama' if a[0] == 'branch' else ('' if a[0] == 'status' else
                                                                 'https://github.com/dueno/proyecto.git')))
    monkeypatch.setattr(services, 'registro_colab', lambda: tmp_path / 'preparados.json')
    monkeypatch.setattr(er, 'carpeta_drive', lambda environ=None: tmp_path / 'drive')

    def repetido(*_a, **_k):
        raise er.DatasetRepetido('es el mismo dataset (huella 297a5807) con que ya se entrenó')

    monkeypatch.setattr(er, 'preparar_paquete', repetido)
    ctx = Ctx()
    r = ec.preparar(None, ctx, 'multitarea_red')
    assert r['repetido'] is True and 'mismo dataset' in r['motivo'] and 'paquete' not in r
    assert not (tmp_path / 'drive' / 'paquetes').exists(), 'subió algo'
    assert any('mismo dataset' in m for m in ctx.registro)


# ------------------------------------------------- RF-185: solo cuentan los episodios que enseñan a cada PINN

def _bufer_con_episodios(monkeypatch, tmp_path):
    """Un búfer con dos episodios equilibrados anteriores al modelo en uso y, posteriores, uno equilibrado, tres
    desequilibrados con sus fases, uno rechazado y uno ilegible. Devuelve la lista de lo leído."""
    import json
    import os
    from datetime import datetime
    from types import SimpleNamespace

    from test_pinn_fases_csg3f import _episodio, _grafo

    from convertersmartgrid.adaptadores.digital_twin import episodios_utiles
    from convertersmartgrid.dominio.util import MemoPorFichero

    gemelo = tmp_path / 'gemelo'
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    monkeypatch.setenv('CSG_TWIN_DATA', str(gemelo))
    monkeypatch.setenv('CSG_AGENTE_DATA', str(tmp_path / 'agente'))
    monkeypatch.delenv('CSG_CACHE_HOME', raising=False)
    (gemelo / 'modelos').mkdir(parents=True)
    (gemelo / 'modelos' / 'promovido.json').write_text(
        json.dumps({'version': 'v1', 'fecha': '2026-11-30T13:27:45-05:00'}), encoding='utf-8')
    corte = datetime.fromisoformat('2026-11-30T13:27:45-05:00').timestamp()
    tensiones = {'S': 1.0, 'A': 0.99, 'B': 0.98, 'C': 0.98, 'D': 0.98, 'BT': 0.97}
    equilibrado = _episodio(_grafo(iopt_net=0, letras=False), tensiones)
    por_fases = _episodio(_grafo(), tensiones, {n: [v] * 3 for n, v in tensiones.items()})
    rechazado = _episodio(_grafo(iopt_net=0, letras=False), tensiones)
    rechazado.clase = SimpleNamespace(value='rejected')
    episodios, leidos = {}, []
    for i, (e, horas) in enumerate([(equilibrado, -2), (equilibrado, -1), (equilibrado, 1), (por_fases, 2),
                                    (por_fases, 3), (por_fases, 4), (rechazado, 5), (None, 6)]):
        ident = f'{i:064x}'
        episodios[ident] = e
        f = gemelo / 'objetos' / ident[:2] / f'{ident}.json'
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('{}', encoding='utf-8')
        os.utime(f, (corte + horas * 3600,) * 2)

    def leer(ruta):
        leidos.append(ruta.stem)
        if episodios[ruta.stem] is None:
            raise ValueError('ilegible')
        return episodios[ruta.stem]
    monkeypatch.setattr(episodios_utiles, '_leer_fichero', leer)
    monkeypatch.setattr(episodios_utiles, '_ENSENA', MemoPorFichero())
    return leidos


def test_113_rf185_cada_pinn_cuenta_solo_los_episodios_que_le_ensenan(monkeypatch, tmp_path):
    """113:RF-185 — el 22-12 el aviso daba 525 episodios nuevos de la PINN del gemelo y ninguno le enseñaba: eran de
    flujo desequilibrado. Cada familia cuenta los suyos, y un episodio ya leído no se vuelve a leer."""
    from datetime import datetime

    from convertersmartgrid.presentacion.web import services

    leidos = _bufer_con_episodios(monkeypatch, tmp_path)
    ahora = datetime.fromisoformat('2026-12-22T18:00:00-05:00')
    d = {x['familia']: x for x in services.recomendaciones_de_reentreno(ahora=ahora, presupuesto_s=60)}
    v = d['pinn_gemelo']['criterios']['volumen']
    assert (v['nuevos'], v['al_entrenar'], v['por_revisar'], v['cumple']) == (1, 2, 0, False)
    f = d['pinn_fases']['criterios']['volumen']
    assert (f['nuevos'], f['al_entrenar'], f['por_revisar']) == (3, 0, 0)
    assert 'parcial' not in d['pinn_gemelo']['motivo'] and len(leidos) == 8
    services.recomendaciones_de_reentreno(ahora=ahora, presupuesto_s=60)
    assert len(leidos) == 8


def test_113_rf185_sin_tiempo_para_leerlos_el_aviso_dice_que_la_cuenta_es_parcial(monkeypatch, tmp_path):
    """113:RF-185 — leer el búfer real lleva minutos: una vista del panel no espera, no recomienda con lo que no ha
    leído y lo dice; lo que ya se leyó se cuenta aunque no quede tiempo."""
    from datetime import datetime

    from convertersmartgrid.presentacion.web import services

    leidos = _bufer_con_episodios(monkeypatch, tmp_path)
    ahora = datetime.fromisoformat('2026-12-22T18:00:00-05:00')

    def pinn():
        return next(x for x in services.recomendaciones_de_reentreno(ahora=ahora, presupuesto_s=0)
                    if x['familia'] == 'pinn_gemelo')
    d = pinn()
    assert d['criterios']['volumen']['por_revisar'] == 8 and not leidos
    assert not d['recomendar'] and 'cuenta parcial' in d['motivo']
    services.recomendaciones_de_reentreno(ahora=ahora, presupuesto_s=60)
    d = pinn()
    assert d['criterios']['volumen']['nuevos'] == 1 and 'parcial' not in d['motivo']


def _registro_con(tmp_path, *paquetes):
    registro = tmp_path / 'preparados.json'
    for i, (huella, ejemplos) in enumerate(paquetes):
        er.registrar_preparado(registro, familia='masac_obras', origen=tmp_path, ejemplos=ejemplos, huella=huella,
                               revision='a' * 40, ahora=lambda i=i: datetime(2026, 12, 10 + i))
    return registro


def test_113_rf186_un_paquete_que_nadie_entreno_no_impide_preparar_otro(tmp_path):
    """113:RF-186 — el 27-12 MASAC pedía 98 episodios más que los de un paquete sin candidato; sin entrenar, sale."""
    registro = _registro_con(tmp_path, ('f' * 64, 489))
    anterior = er.anterior_entrenado(registro, 'masac_obras', [tmp_path / 'candidatos', tmp_path / 'no_existe'])
    assert anterior == {}
    er.exigir_dataset_nuevo(anterior, huella='e' * 64, revision='b' * 40, familia='masac_obras', ejemplos=489)
    assert er.anterior_entrenado(tmp_path / 'sin_registro.json', 'masac_obras', [tmp_path]) == {}


@pytest.mark.parametrize('prueba', ['drive', 'traido', 'registro'])
def test_113_rf186_se_compara_con_el_ultimo_que_si_entreno(tmp_path, prueba):
    """113:RF-186 — con dos paquetes, manda el que dejó candidato (o el que Colab ya empezó en Drive), no el último
    preparado; y con ese el mismo dataset sigue sin salir."""
    registro = _registro_con(tmp_path, ('e' * 64, 100), ('f' * 64, 489))
    base = tmp_path / 'candidatos'
    if prueba == 'drive':
        (base / f'masac_obras_{"a" * 8}_{"e" * 8}_e1_s11').mkdir(parents=True)
    else:
        ruta = base / ('masac_obras/uno/candidato.json' if prueba == 'traido' else
                       'masac_obras/candidates/uno/dataset_manifest.json')
        ruta.parent.mkdir(parents=True)
        ruta.write_text(json.dumps({'paquete': 'e' * 64}), encoding='utf-8')
        (ruta.parent.parent / 'roto').mkdir()
        (ruta.parent.parent / 'roto' / ruta.name).write_text('{', encoding='utf-8')
    anterior = er.anterior_entrenado(registro, 'masac_obras', [base])
    assert (anterior['huella'], anterior['ejemplos']) == ('e' * 64, 100)
    with pytest.raises(er.DatasetRepetido, match='mismo dataset'):
        er.exigir_dataset_nuevo(anterior, huella='e' * 64, revision='b' * 40, familia='masac_obras', ejemplos=100)
    assert er.anterior_entrenado(registro, 'madrl_obras', [base]) == {}


def test_113_rf186_la_web_y_la_orden_comparan_con_lo_entrenado():
    """113:RF-186 — ninguno de los tres caminos que preparan un paquete compara con lo solo preparado."""
    raiz = Path(__file__).resolve().parents[1]
    for ruta in ('src/convertersmartgrid/presentacion/web/entrenar_colab.py',
                 'src/convertersmartgrid/presentacion/web/services.py', 'tools/entrenamiento_remoto.py'):
        texto = (raiz / ruta).read_text(encoding='utf-8')
        assert 'anterior=er.anterior_entrenado(' in texto and 'anterior=er.leer_preparados(' not in texto, ruta
