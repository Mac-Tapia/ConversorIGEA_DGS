"""114:RF-117 (T51): las acciones de operación del conversor para los agentes, por el catálogo y el validador del
asistente. Datos sintéticos: un espacio de prueba con rutas inventadas y un ejecutor falso que solo anota."""
from __future__ import annotations

import numpy as np
import pytest

from convertersmartgrid.adaptadores import acciones_conversor as ac
from convertersmartgrid.aplicacion.asistente.tareas import TAREAS
from convertersmartgrid.dominio import reglas_conversor

FICHEROS = {
    'txt': {'red': 'C:/prueba/RED.txt', 'loads': 'C:/prueba/CARGA.txt', 'equipment': 'C:/prueba/EQUIPOS.txt'},
    'mdb': {'mdb': 'C:/prueba/red.mdb'},
    'vnr': {'vnr_package': 'C:/prueba/paquete_vnr.zip'},
}


class EjecutorFalso:
    def __init__(self, falla: set[str] = frozenset()) -> None:
        self.llamadas: list[tuple[str, dict, dict]] = []
        self.falla = falla

    def __call__(self, tarea, datos, extras):
        self.llamadas.append((tarea, dict(datos), dict(extras)))
        if tarea in self.falla:
            raise RuntimeError('la ruta respondió 500')
        if tarea == 'buscar_maxima':
            # Como el trabajo de la máxima de la web: su id y sus resultados (la ``ultima_maxima`` de calibrar).
            return {'id': 'job-maxima-1', 'result': {'resultados': [{'alimentador': 'AL01', 'medidor': 'M1'}]}}
        return {'ok': True, 'tarea': tarea}


def _espacio(clase='txt', **kw):
    base = {'ficheros': FICHEROS[clase], 'alimentadores': ('AL01', 'AL02'), 'proyecto': 'PRUEBA', 'sistemas': ('SIS1',),
                'sets': ('SET1',), 'periodo': '2026'}
    base.update(kw)
    return ac.EspacioDePrueba(**base)


def _indice(acc, tarea, casilla=None):
    return next(i for i, a in enumerate(acc.acciones) if a.tarea == tarea and (casilla is None or a.casilla == casilla))


def test_114_rf117_las_tareas_de_operacion_son_del_catalogo():
    """114:RF-117: cada acción sale del catálogo del asistente; ninguna tarea nombrada falta en él."""
    assert ac.TAREAS_NO_ENCONTRADAS == ()
    for clase in ac.CLASES_FUENTE:
        for a in ac.acciones_del_espacio(_espacio(clase)):
            assert a.tarea in TAREAS
            obligatorios = {d.nombre for d in TAREAS[a.tarea].datos if d.obligatorio}
            assert obligatorios <= set(a.datos)


@pytest.mark.parametrize('clase', ac.CLASES_FUENTE)
def test_114_rf117_un_agente_carga_cada_clase_de_fuente_y_lee_los_libros(clase):
    """114:RF-117 (T51): con «escribe» autorizado, el agente asigna las casillas de su clase, carga la fuente y lee los
    libros del espacio de prueba, todo por el catálogo de tareas."""
    ejecutor = EjecutorFalso()
    acc = ac.AccionesConversor(_espacio(clase), ejecutor, autorizados=('escribe',))
    for casilla in ac.CASILLAS_OBLIGATORIAS[clase]:
        obs, info = acc.ejecutar(_indice(acc, 'asignar_entrada', casilla))
        assert info['resultado'] == 'ejecutada', info
    obs, info = acc.ejecutar(_indice(acc, 'cargar_fuente'))
    assert info['resultado'] == 'ejecutada', info
    for tarea in ('consultar_datos', 'cruzar_clientes', 'buscar_maxima'):
        obs, info = acc.ejecutar(_indice(acc, tarea))
        assert info['resultado'] == 'ejecutada', info
    tareas = [t for t, _, _ in ejecutor.llamadas]
    assert tareas[-4:] == ['cargar_fuente', 'consultar_datos', 'cruzar_clientes', 'buscar_maxima']
    entradas = [e['entrada'] for t, _, e in ejecutor.llamadas if t == 'asignar_entrada']
    assert {e['casilla'] for e in entradas} == set(ac.CASILLAS_OBLIGATORIAS[clase])
    v = obs['observation']
    assert v.shape == (ac.TAM_OBSERVACION,) and v.dtype == np.float32
    assert v[len(ac.RESULTADOS) + len(ac.EFECTOS_OBSERVADOS) + ac.CLASES_FUENTE.index(clase)] == 1.0


def test_114_rf117_tarea_fuera_del_catalogo_no_se_ejecuta():
    """114:RF-117: una tarea que no está en el catálogo (o un índice que no es una acción) no se ejecuta y su motivo
    entra en la observación."""
    ejecutor = EjecutorFalso()
    acc = ac.AccionesConversor(_espacio(), ejecutor, autorizados=('escribe',),
                               acciones=[ac.AccionConversor('borrar_proyecto', {})])
    obs, info = acc.ejecutar(0)
    assert info['resultado'] == 'fuera_de_catalogo' and 'borrar_proyecto' in info['motivo']
    assert obs['observation'][ac.RESULTADOS.index('fuera_de_catalogo')] == 1.0
    assert obs['action_mask'].tolist() == [0]
    obs, info = acc.ejecutar(7)
    assert info['resultado'] == 'fuera_de_catalogo'
    assert ejecutor.llamadas == []


def test_114_rf117_lo_que_rechaza_el_validador_no_se_ejecuta():
    """114:RF-117: el mismo validador de órdenes del asistente: un alimentador que no es del espacio o un dato que la
    tarea no admite no llegan al ejecutor."""
    ejecutor = EjecutorFalso()
    acciones = [ac.AccionConversor('convertir', {'alimentadores': ['OTRO99']}),
                ac.AccionConversor('convertir', {'sed': 'X1'})]
    acc = ac.AccionesConversor(_espacio(), ejecutor, autorizados=('escribe',), acciones=acciones)
    _, info = acc.ejecutar(0)
    assert info['resultado'] == 'rechazada_por_validador' and 'alimentadores' in info['motivo']
    obs, info = acc.ejecutar(1)
    assert info['resultado'] == 'rechazada_por_validador' and 'sed' in info['motivo']
    assert obs['observation'][ac.RESULTADOS.index('rechazada_por_validador')] == 1.0
    assert ejecutor.llamadas == []


def test_114_rf117_efecto_sin_confirmacion_del_operador_no_se_ejecuta():
    """114:RF-117 (086:RF-24): sin autorización, lo que escribe o gasta la licencia espera al operador; leer, no."""
    ejecutor = EjecutorFalso()
    acc = ac.AccionesConversor(_espacio(), ejecutor)
    obs, info = acc.ejecutar(_indice(acc, 'asignar_entrada', 'red'))
    assert info['resultado'] == 'pide_confirmacion' and 'escribe' in info['motivo']
    assert obs['observation'][len(ac.RESULTADOS) + ac.EFECTOS_OBSERVADOS.index('escribe')] == 1.0
    _, info = acc.ejecutar(_indice(acc, 'estado'))
    assert info['resultado'] == 'ejecutada'
    # Con «escribe» pero sin la licencia, calibrar en DIgSILENT sigue esperando.
    acc2 = ac.AccionesConversor(_espacio(), EjecutorFalso(), autorizados=('escribe',))
    _, info = acc2.ejecutar(_indice(acc2, 'calibrar'))
    assert info['resultado'] == 'pide_confirmacion' and 'usa_licencia' in info['motivo']
    assert [t for t, _, _ in ejecutor.llamadas] == ['estado']


def test_114_rf117_reglas_del_conversor_y_fuentes_que_no_se_mezclan():
    """114:RF-117 (RF-109, 059:RF-4): en la recalibración no hay obras físicas, y en un espacio TXT no entra una base de
    Access."""
    autorizados = ('escribe', 'usa_licencia')
    acc = ac.AccionesConversor(_espacio(recalibracion=True), EjecutorFalso(), autorizados=autorizados)
    obs, info = acc.ejecutar(_indice(acc, 'obras_escalera'))
    assert info['resultado'] == 'regla_del_conversor'
    assert info['reglas'] == ['recalibracion_sin_cambios_fisicos'] and '101:RF-21' in info['motivo']
    assert obs['observation'][ac.RESULTADOS.index('regla_del_conversor')] == 1.0
    assert info['huella_reglas'] == reglas_conversor.huella()

    mezcla = ac.EspacioDePrueba(ficheros={**FICHEROS['txt'], **FICHEROS['mdb']}, alimentadores=('AL01',))
    ejecutor = EjecutorFalso()
    acc = ac.AccionesConversor(mezcla, ejecutor, autorizados=('escribe',))
    assert acc.ejecutar(_indice(acc, 'asignar_entrada', 'red'))[1]['resultado'] == 'ejecutada'
    _, info = acc.ejecutar(_indice(acc, 'asignar_entrada', 'mdb'))
    assert info['resultado'] == 'regla_del_conversor' and '059:RF-4' in info['motivo']
    assert info['reglas'] == ['fuentes_sin_mezclar']
    assert reglas_conversor.regla(info['reglas'][0]).cita == '059:RF-4'
    assert [e['entrada']['casilla'] for _, _, e in ejecutor.llamadas] == ['red']


def test_114_rf117_precondiciones_y_fallo_del_ejecutor_en_la_observacion():
    """114:RF-117: convertir sin fuente cargada no llega al ejecutor; un fallo del ejecutor es un resultado, no un
    cierre, y su motivo queda en la observación."""
    ejecutor = EjecutorFalso(falla={'cargar_fuente'})
    acc = ac.AccionesConversor(_espacio(), ejecutor, autorizados=('escribe',))
    _, info = acc.ejecutar(_indice(acc, 'convertir'))
    assert info['resultado'] == 'precondicion'
    _, info = acc.ejecutar(_indice(acc, 'cargar_fuente'))
    assert info['resultado'] == 'precondicion' and 'ninguna casilla' in info['motivo']
    acc.ejecutar(_indice(acc, 'asignar_entrada', 'red'))
    _, info = acc.ejecutar(_indice(acc, 'cargar_fuente'))
    assert info['resultado'] == 'precondicion' and 'loads, equipment' in info['motivo']
    assert acc.ejecutar(_indice(acc, 'convertir'))[1]['resultado'] == 'precondicion'
    for casilla in ac.CASILLAS_OBLIGATORIAS['txt']:
        acc.ejecutar(_indice(acc, 'asignar_entrada', casilla))
    obs, info = acc.ejecutar(_indice(acc, 'cargar_fuente'))
    assert info['resultado'] == 'fallo_del_ejecutor' and '500' in info['motivo']
    assert obs['observation'][ac.RESULTADOS.index('fallo_del_ejecutor')] == 1.0
    # Con las casillas puestas y la fuente sin cargar, convertir no se rechaza: carga antes, como la web.
    assert obs['action_mask'][_indice(acc, 'convertir')] == 1


def test_114_rf117_mismas_entradas_mismas_acciones_y_observaciones():
    """114:RF-117: determinismo: el mismo espacio da la misma lista, la misma huella y la misma observación."""
    def corrida():
        acc = ac.AccionesConversor(_espacio(), EjecutorFalso(), autorizados=('escribe',))
        obs = [acc.ejecutar(i)[0]['observation'].tolist() for i in range(len(acc.acciones))]
        return acc.huella, [a.clave() for a in acc.acciones], obs
    assert corrida() == corrida()
    otra = ac.AccionesConversor(_espacio(alimentadores=('AL01',)), EjecutorFalso())
    assert otra.huella != corrida()[0]


def _necesitan_fuente_de_la_web() -> set[str]:
    """``services._NECESITAN_FUENTE`` leído del fuente, sin importar la web entera (FastAPI y sus 17 000 líneas)."""
    import ast
    from pathlib import Path
    ruta = Path(__file__).resolve().parents[1] / 'src/convertersmartgrid/presentacion/web/services.py'
    for nodo in ast.parse(ruta.read_text(encoding='utf-8')).body:
        if isinstance(nodo, ast.Assign) and any(getattr(t, 'id', '') == '_NECESITAN_FUENTE' for t in nodo.targets):
            return set(ast.literal_eval(nodo.value))
    raise AssertionError('services._NECESITAN_FUENTE no está')


def test_114_rf117_las_precondiciones_de_fuente_son_las_de_la_web():
    """114:RF-117: las tareas que piden la fuente y las casillas de cada clase son las del conversor (la web y la
    instantánea de entrada), no una copia que se separe: leer los libros no pide la red."""
    from convertersmartgrid.dominio.sources.snapshot import MODE_SLOTS
    from convertersmartgrid.presentacion.web.workspace import SLOTS
    assert set(ac.NECESITAN_FUENTE) == _necesitan_fuente_de_la_web()
    assert ac.CASILLAS_DE_FUENTE == {c: tuple(MODE_SLOTS[c]) for c in ac.CLASES_FUENTE}
    for clase in ac.CLASES_FUENTE:
        assert set(ac.CASILLAS_OBLIGATORIAS[clase]) == {s for s, d in SLOTS.items()
                                                        if d['grupo'] == clase and d['obligatorio']}
    # Un espacio con un proyecto importado y sus libros, sin TXT/MDB/VNR: el agente lee los libros.
    sin_fuente = ac.EspacioDePrueba(alimentadores=('AL01',), proyecto='PRUEBA', periodo='2026-03')
    acc = ac.AccionesConversor(sin_fuente, EjecutorFalso())
    mascara = acc.mascara()
    for tarea in ('consultar_datos', 'buscar_maxima', 'cruzar_clientes'):
        assert mascara[_indice(acc, tarea)] == 1, tarea
    assert acc.ejecutar(_indice(acc, 'buscar_maxima'))[1]['resultado'] == 'ejecutada'


def test_114_rf117_convertir_con_las_casillas_puestas_carga_antes():
    """114:RF-117: con las casillas obligatorias y la fuente sin cargar, convertir pasa con ``cargar_antes`` (como
    ``services._asistente_requisitos``) y la fuente queda cargada."""
    ejecutor = EjecutorFalso()
    acc = ac.AccionesConversor(_espacio(), ejecutor, autorizados=('escribe',))
    for casilla in ac.CASILLAS_OBLIGATORIAS['txt']:
        acc.ejecutar(_indice(acc, 'asignar_entrada', casilla))
    _obs, info = acc.ejecutar(_indice(acc, 'convertir'))
    assert info['resultado'] == 'ejecutada'
    assert ejecutor.llamadas[-1][2].get('cargar_antes') is True and acc.cargada
    acc.ejecutar(_indice(acc, 'unir'))
    assert 'cargar_antes' not in ejecutor.llamadas[-1][2]


def test_114_rf117_datos_obligatorios_que_faltan_no_llegan_al_ejecutor():
    """114:RF-117: el validador de órdenes no exige los obligatorios; la puerta sí, como ``plan.faltan`` en la web."""
    ejecutor = EjecutorFalso()
    acc = ac.AccionesConversor(_espacio(), ejecutor, autorizados=('escribe', 'usa_licencia'),
                               acciones=[ac.AccionConversor('calibrar', {}), ac.AccionConversor('convertir_set', {})])
    _, info = acc.ejecutar(0)
    assert info['resultado'] == 'rechazada_por_validador' and 'proyecto' in info['motivo']
    _, info = acc.ejecutar(1)
    assert info['resultado'] == 'rechazada_por_validador' and 'set' in info['motivo']
    assert acc.mascara().tolist() == [0, 0] and ejecutor.llamadas == []


def test_114_rf117_requisitos_del_plan_antes_del_ejecutor():
    """114:RF-117 (070:RF-24): calibrar sin máxima buscada y un cruce con un año no llegan al ejecutor; tras buscar la
    máxima, calibrar la recibe en ``ultima_maxima``. Ninguna acción generada cruza con un periodo que no sea AAAA-MM."""
    for periodo in ('2026', '2026-03', None):
        for a in ac.acciones_del_espacio(_espacio(periodo=periodo)):
            if a.tarea == 'cruzar_clientes' and 'periodo' in a.datos:
                assert ac.MES.match(a.datos['periodo']), a
    ejecutor = EjecutorFalso()
    anual = ac.AccionConversor('cruzar_clientes', {'alimentadores': ['AL01'], 'periodo': '2026'})
    acc = ac.AccionesConversor(_espacio(), ejecutor, autorizados=('escribe', 'usa_licencia'),
                               acciones=[*ac.acciones_del_espacio(_espacio()), anual])
    _, info = acc.ejecutar(len(acc.acciones) - 1)
    assert info['resultado'] == 'precondicion' and 'AAAA-MM' in info['motivo']
    obs, info = acc.ejecutar(_indice(acc, 'calibrar'))
    assert info['resultado'] == 'precondicion' and 'la máxima' in info['motivo']
    assert obs['action_mask'][_indice(acc, 'calibrar')] == 0 and ejecutor.llamadas == []
    acc.ejecutar(_indice(acc, 'buscar_maxima'))
    obs, info = acc.ejecutar(_indice(acc, 'calibrar'))
    assert info['resultado'] == 'ejecutada'
    assert ejecutor.llamadas[-1][2]['ultima_maxima']['id'] == 'job-maxima-1'


def test_114_rf117_los_requisitos_inyectados_completan_los_extras_o_paran():
    """114:RF-117 (070:RF-2 a RF-15): con los requisitos del plan de la web inyectados, lo que falte para el plan entra
    en el motivo y en la máscara, y lo que completen (los medidores de la máxima) llega al ejecutor."""
    def requisitos(tarea, datos, extras):
        if tarea == 'buscar_maxima':
            extras['maxima'] = {'medidores': [{'alimentador': a, 'medidor': f'M-{a}'} for a in datos['alimentadores']]}
            return []
        return ['los medidores: ninguno de esos alimentadores tiene medidor en el libro'] if tarea == 'consultar_datos' \
            else []
    ejecutor = EjecutorFalso()
    acc = ac.AccionesConversor(_espacio(), ejecutor, requisitos=requisitos)
    obs, info = acc.ejecutar(_indice(acc, 'consultar_datos'))
    assert info['resultado'] == 'precondicion' and 'medidor' in info['motivo']
    assert obs['action_mask'][_indice(acc, 'consultar_datos')] == 0
    acc.ejecutar(_indice(acc, 'buscar_maxima'))
    assert ejecutor.llamadas[-1][2]['maxima']['medidores'][0] == {'alimentador': 'AL01', 'medidor': 'M-AL01'}

def test_114_rf117_t51_el_agente_carga_y_lee_por_la_web_real(tmp_path, monkeypatch):
    """114:RF-117 (T51): con el ejecutor real (``ejecutor_web``: los pasos del asistente por la API de la web y sus
    consultas por ``services.consulta_del_agente``), el agente asigna las tres casillas de unos TXT sintéticos, carga
    la fuente y lee el estado y los alimentadores del espacio; una base Access encima no entra y no llega a la web."""
    from fastapi.testclient import TestClient

    from convertersmartgrid.aplicacion.asistente.ejecutor import ClienteWeb
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import create_app
    from synthetic_export import CRS_SINTETICO, ExportSpec, write_export

    for nombre, valor in (('CSG_ASISTENTE_DATA', tmp_path / 'asistente'), ('CSG_TWIN_DATA', tmp_path / 'gemelo'),
                          ('CSG_WEB_FRONTEND', tmp_path / 'sin_front'), ('CSG_ML_GPU_LOCK', tmp_path / 'gpu.lock')):
        monkeypatch.setenv(nombre, str(valor))
    red, carga, equipo = write_export(ExportSpec(feeders=3, seed=11), tmp_path / 'export')
    base = tmp_path / 'otra.mdb'
    base.write_bytes(b'\x00\x01\x00\x00Standard Jet DB\x00' + b'\x00' * 64)
    app = create_app(tmp_path / 'web')
    with TestClient(app) as cliente:
        app.state.asistente_http = cliente
        wid = cliente.post('/api/workspaces').json()['id']
        cliente.put(f'/api/workspaces/{wid}/options', json={'include_geography': False, 'source_crs': CRS_SINTETICO})
        llamadas = []

        def consulta(tarea, datos, texto):
            llamadas.append(tarea)
            return services.consulta_del_agente(app.state.store.get(wid))(tarea, datos, texto)

        web = ac.ejecutor_web(ClienteWeb(cliente, 'http://testserver', wid, intervalo_s=0.05), consulta)
        espacio = ac.EspacioDePrueba(ficheros={'red': str(red), 'loads': str(carga), 'equipment': str(equipo),
                                               'mdb': str(base)})
        acc = ac.AccionesConversor(espacio, web, autorizados=('escribe',))
        for casilla in ac.CASILLAS_OBLIGATORIAS['txt']:
            info = acc.ejecutar(_indice(acc, 'asignar_entrada', casilla))[1]
            assert info['resultado'] == 'ejecutada', info
        info = acc.ejecutar(_indice(acc, 'cargar_fuente'))[1]
        assert info['resultado'] == 'ejecutada', info
        filas = services.feeder_rows(app.state.store.get(wid))
        assert len(filas) == 3
        info = acc.ejecutar(_indice(acc, 'estado'))[1]
        assert info['resultado'] == 'ejecutada' and info['salida']['texto'].startswith('Fuente cargada'), info
        lectura = next(i for i, a in enumerate(acc.acciones) if a.tarea == 'consultar_datos'
                       and a.texto == dict(ac.LECTURAS)['alimentadores'])
        info = acc.ejecutar(lectura)[1]
        assert info['resultado'] == 'ejecutada' and info['salida']['encontrado'], info
        assert len(info['salida']['filas']) == len(filas) and llamadas == ['estado', 'consultar_datos']
        info = acc.ejecutar(_indice(acc, 'asignar_entrada', 'mdb'))[1]
        assert info['resultado'] == 'regla_del_conversor', info
        assert cliente.get(f'/api/workspaces/{wid}').json()['inputs'].get('mdb') in (None, {}), 'la base llegó a la web'