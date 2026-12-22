"""022:RF-56 — ``tools/sistema_web.py``: un sistema eléctrico de punta a punta por la web."""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import random

import pytest
from apoyo import cargar_herramienta
from openpyxl import Workbook

SEMILLA = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))


@pytest.fixture(scope='module')
def herramienta():
    return cargar_herramienta('sistema_web.py', 'sistema_web_prueba')


class WebFalsa:
    """Responde como la web: el espacio, los trabajos y la demanda de un sistema."""

    def __init__(self, proyecto=None, informes=None):
        self.llamadas: list[tuple[str, str]] = []
        self.proyecto = proyecto
        self.informes = informes or []
        self.esperados: list[str] = []

    def get(self, ruta, **kw):
        self.llamadas.append(('GET', ruta))
        if ruta == '':
            return {'loaded': True, 'jobs': [{'id': 'v', 'title': 'viejo', 'status': 'running'}],
                    'pf_projects': {'SISTEMA_PISCO': self.proyecto} if self.proyecto else {}}
        if ruta == '/demanda/sistema':
            return {'sistema': {'grupo': 'SISTEMA_PISCO', 'alimentadores': ['PI192', 'PI191'],
                                'medidores': {'PI192': ['L-PI192'], 'PI191': []}}}
        if ruta == '/powerfactory/projects':                             # 018:RF-25: todos con su conversión
            return {'projects': getattr(self, 'proyectos_pf', None) or [
                {'name': n, 'binding': {'project': n}} for n in ('P_EXISTENTE', 'P_OTRO', 'P_VINCULADO', 'P_PISCO')]}
        if ruta == '/demanda/centrales':                                 # 022:RF-88
            return {'centrales': [
                {'medidor': 'CT_X', 'kv': 22.9, 'set': 'SET 71', 'tramo': 'PI192'},
                {'medidor': 'CT_Y', 'kv': 10.0, 'set': 'SET 71', 'tramo': ''}]}
        raise AssertionError(ruta)

    def post(self, ruta, **kw):
        self.llamadas.append(('POST', ruta))
        if ruta == '/demanda/cabecera/buscar':
            # 022:RF-88: la central del perfil va en el tramo; la otra, en su barra.
            assert kw['json']['centrales_tramo'] == {'CT_X': 'PI192'}, kw['json']
        if ruta == '/powerfactory/flow':
            self.proyecto = 'P_PISCO'
        if ruta == '/demanda/ajuste/plan':
            # 022:RF-112: el medidor sin dato también va al plan, que deja su alimentador fuera de servicio.
            assert kw['json']['medidores'][0] == 'L-PI192' and set(kw['json']['medidores']) <= {'L-PI192', 'L-PI141'}
            return {'token': 't', 'avisos': ['PI191 sin medidor']}
        return {'id': ruta, 'title': ruta}

    def esperar(self, trabajo):
        self.esperados.append(trabajo['id'])
        if trabajo['id'] == '/convert/sistema':
            return {'status': 'done', 'result': {'status': 'ok', 'group': 'SISTEMA_PISCO'}}
        if trabajo['id'] == '/powerfactory/caso-base':
            return {'status': 'done', 'result': {'feeders': [
                {'feeder': 'F', 'status': getattr(self, 'caso_base', 'VERIFICADO')}]}}
        if trabajo['id'] == '/demanda/cabecera/buscar':
            return {'id': 'max', 'status': 'done', 'result': {
                'barras': [{'clave': 'SET 71 10 kV', 'kw': 5456.3, 'fecha': '2026-07-21 18:45',
                            'alimentadores': ['PI191', 'PI192']}],
                'resultados': [{'medidor': 'L-PI192', 'alimentador': 'PI192', 'kw': 1000.0},
                               {'medidor': 'L-PI141', 'error': 'sin dato'},
                               # 022:RF-88: la central en tramo, no al plan.
                               {'medidor': 'CT_X', 'alimentador': 'Central PI192', 'kw': 50.0}]}}
        if trabajo['id'].endswith('/aplicar'):
            return {'status': 'done', 'result': {
                'sistema': {'sin_medidor': ['PI191']}, 'informes': self.informes}}
        return {'status': 'done', 'result': {}}


LIBROS = {'medidores': Path('libros/m.xlsx'), 'cabecera': Path('libros/cab'),
          'clientes': Path('libros/cli'), 'suministros': Path('libros/cualquier-nombre.xlsx')}
T_2025 = datetime(2025, 3, 1, 10, 15)


def _correr(herramienta, web, **kw):
    return herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'),
                              periodo=kw.get('periodo', '2026-07'),
                              reconvertir=kw.get('reconvertir', False), transformadores=False,
                              tension_pu=None, bancos=True, libros=LIBROS)


def test_con_un_anio_entero_no_cruza_un_mes_y_sube_cada_libro(herramienta):
    """025:RF-25 — ``--periodo 2025``: la máxima del año; el cruce del plan va por el mes de
    cada máxima, así que no se manda un cruce de mes; cada libro va a su hueco y la
    cabecera se indexa por año."""
    web = WebFalsa(informes=[VALIDO])
    assert _correr(herramienta, web, periodo='2025') == 0
    rutas = [r for _m, r in web.llamadas]
    assert '/demanda/clientes/cruzar' not in rutas
    assert all(f'/demanda/{t}/path' in rutas for t in LIBROS)
    assert '/demanda/cabecera/indexar' in rutas


def test_los_libros_se_reconocen_por_su_contenido(herramienta, tmp_path):
    """025:RF-25b, RF-25c — sin nombres de carpeta de ninguna empresa; lo dado por opción
    manda; sin medición de cabecera no se sigue."""
    def libro(path, filas):
        path.parent.mkdir(parents=True, exist_ok=True)
        wb = Workbook()
        for f in filas:
            wb.active.append(f)
        wb.save(path)

    libro(tmp_path / 'x' / 'rel.xlsx', [['Codigo Alimentador', 'Medidor'], ['F1', 'M1']])
    libro(tmp_path / 'y' / '2025' / 'm.xlsx', [['Local Time', 'kW tot'], [T_2025, 1.0]])
    (tmp_path / 'z').mkdir()
    _libro_suministros(tmp_path / 'z' / 'padron.xlsx', 2)
    libros, _avisos = herramienta.libros_de_la_demanda(tmp_path)
    assert libros['medidores'] == tmp_path / 'x' / 'rel.xlsx'
    assert libros['cabecera'] == tmp_path / 'y'
    assert libros['suministros'] == tmp_path / 'z' / 'padron.xlsx'
    otro = tmp_path / 'otra cabecera'
    libros, _ = herramienta.libros_de_la_demanda(tmp_path, {'cabecera': otro})
    assert libros['cabecera'] == otro
    vacia = tmp_path / 'vacia'
    vacia.mkdir()
    with pytest.raises(herramienta.DemandaError, match='medición de cabecera'):
        herramienta.libros_de_la_demanda(vacia)


def _libro_suministros(path: Path, cantidad: int) -> None:
    libro = Workbook()
    hoja = libro.active
    hoja.append(['Suministro Act', 'SED', 'RADIAL'])
    for indice in range(cantidad):
        hoja.append([f'NIS-{indice}', f'SED-{indice}', f'AL-{indice}'])
    libro.save(path)


def test_el_libro_de_suministros_se_descubre_por_contenido(herramienta, tmp_path):
    """004:RF-58/RF-59 — cualquier nombre sirve y, con varios compatibles, se usa el que contiene
    más suministros actuales en vez de fijar un nombre o bloquear la ejecución."""
    carpeta = tmp_path / '3.-suministrocliente'
    carpeta.mkdir()
    _libro_suministros(carpeta / 'copia-con-nombre-arbitrario.xlsx', 1)
    vigente = carpeta / 'entrega-sin-fecha.xlsx'
    _libro_suministros(vigente, 3)
    libro_invalido = Workbook()
    libro_invalido.save(carpeta / 'notas.xlsx')

    assert herramienta.resolver_libro_suministros(tmp_path) == vigente


VALIDO = {'feeder': 'PI192', 'cuadrado': True, 'status': 'OK', 'flujos': 5,
          'desvio': {'kw': 0.0}, 'validacion_posterior_nativa': {'status': 'VALIDO'}}


def test_convierte_importa_y_calibra_el_sistema(herramienta, capsys):
    """022:RF-56 — sin proyecto del sistema: espera lo que corre, convierte, importa y
    calibra con los medidores que dio la máxima; dice los sin medidor."""
    web = WebFalsa(informes=[VALIDO])
    assert _correr(herramienta, web) == 0
    assert web.esperados[0] == 'v', 'primero lo que estaba en curso'
    rutas = [r for _m, r in web.llamadas]
    assert rutas.index('/convert/sistema') < rutas.index('/powerfactory/flow') < rutas.index(
        '/powerfactory/caso-base') < rutas.index('/demanda/ajuste/plan') < rutas.index('/demanda/ajuste/t/aplicar')
    salida = capsys.readouterr().out
    assert 'Proyecto: P_PISCO' in salida and 'Sin medidor de cabecera: PI191' in salida
    assert '1 válido, 0 con fallos.' in salida


def test_sin_caso_base_verificado_lo_dice_y_sigue(herramienta, capsys):
    """015:RF-13 — el guion hace el paso 1.1; si no queda verificado lo dice, y nada para el flujo."""
    web = WebFalsa(informes=[VALIDO])
    web.caso_base = 'NO_VERIFICADO'
    assert _correr(herramienta, web) == 0
    assert '/demanda/ajuste/plan' in [r for _m, r in web.llamadas]
    assert 'sin verificar' in capsys.readouterr().out


def test_sin_calibracion_valida_pide_los_transformadores(herramienta, capsys):
    """083:RF-8 — con SED fijas sobre su transformador y fichas propuestas, se cambian y se repite sin la opción."""
    malo = {'feeder': 'PI192', 'cuadrado': False, 'status': 'NO_CONVERGE', 'flujos': 3, 'fijas_sobre_su_transformador': [
        {'sed': 'S1', 'propuesta': {'kva': 250}, 'transformadores': ['T1']}]}
    web = WebFalsa(informes=[malo])
    _correr(herramienta, web)
    assert ('POST', '/demanda/ajuste/t/transformadores') in web.llamadas
    assert 'se cambian y se repite' in capsys.readouterr().out


def test_retoma_el_proyecto_ya_importado(herramienta):
    """022:RF-56 — con el proyecto del sistema ya en el espacio no se vuelve a convertir; con
    ``--reconvertir``, sí."""
    web = WebFalsa(proyecto='P_PISCO', informes=[VALIDO])
    assert _correr(herramienta, web) == 0
    assert ('POST', '/convert/sistema') not in web.llamadas
    web = WebFalsa(proyecto='P_PISCO', informes=[VALIDO])
    _correr(herramienta, web, reconvertir=True)
    assert ('POST', '/convert/sistema') in web.llamadas


def test_al_retomar_tambien_verifica_el_caso_base(herramienta, capsys):
    """086:RF-13 — retomar no importa de nuevo, pero el «Caso base» se verifica igual, antes del plan."""
    web = WebFalsa(proyecto='P_PISCO', informes=[VALIDO])
    assert _correr(herramienta, web) == 0
    rutas = [r for _m, r in web.llamadas]
    assert '/powerfactory/flow' not in rutas
    assert rutas.count('/powerfactory/caso-base') == 1
    assert rutas.index('/powerfactory/caso-base') < rutas.index('/demanda/ajuste/plan')
    assert 'Caso base: done VERIFICADO' in capsys.readouterr().out


def test_al_retomar_la_verificacion_que_no_se_puede_pedir_no_para(herramienta, capsys):
    """086:RF-13, 015:RF-13 — si la web rechaza la verificación se dice y se sigue: nada bloquea aquí."""
    web = WebFalsa(proyecto='P_PISCO', informes=[VALIDO])
    original = web.post

    def post(ruta, **kw):
        if ruta == '/powerfactory/caso-base':
            raise RuntimeError('POST /powerfactory/caso-base: 400 sin vínculo')
        return original(ruta, **kw)

    web.post = post
    assert _correr(herramienta, web) == 0
    salida = capsys.readouterr().out
    assert 'sin verificar' in salida and 'sin vínculo' in salida


class WebConProyectoBorrado(WebFalsa):
    """El vínculo de la web nombra un proyecto que ya no está en DIgSILENT (PE10 de prueba, 2026-11-10)."""

    def post(self, ruta, **kw):
        if ruta == '/powerfactory/caso-base':
            self.pedido = kw['json']['project']
        return super().post(ruta, **kw)

    def esperar(self, trabajo):
        if trabajo['id'] == '/powerfactory/caso-base' and self.pedido == 'P_BORRADO':
            self.esperados.append(trabajo['id'])
            return {'status': 'done', 'result': {'feeders': [
                {'feeder': 'F', 'status': 'NO_VERIFICADO', 'proyecto_ausente': True,
                 'motivo': "No existe el proyecto 'P_BORRADO'"}]}}
        return super().esperar(trabajo)


def test_018_rf17_un_proyecto_borrado_se_importa_de_nuevo(herramienta, capsys):
    """018:RF-17 — se convierte de nuevo desde la fuente cargada, se importa y se calibra el proyecto nuevo."""
    web = WebConProyectoBorrado(proyecto='P_BORRADO', informes=[VALIDO])
    assert _correr(herramienta, web) == 0
    rutas = [r for _m, r in web.llamadas]
    assert rutas.count('/powerfactory/caso-base') == 2
    assert (rutas.index('/powerfactory/caso-base') < rutas.index('/convert/sistema') < rutas.index('/powerfactory/flow')
            < rutas.index('/demanda/ajuste/plan'))
    # Si la importación no deja un proyecto nuevo, para: no calibra lo que no existe.
    web = WebConProyectoBorrado(proyecto='P_BORRADO', informes=[VALIDO])
    web.esperar_original = web.esperar
    web.esperar = lambda t: ({'status': 'failed', 'error': 'sin licencia'} if t['id'] == '/powerfactory/flow'
                             else web.esperar_original(t))
    assert _correr(herramienta, web) == 2
    assert '/demanda/ajuste/plan' not in [r for _m, r in web.llamadas]
    salida = capsys.readouterr().out
    assert 'ya no está en DIgSILENT' in salida and 'Proyecto: P_PISCO' in salida


def test_018_rf16_el_informe_de_un_proyecto_sin_activar():
    """018:RF-16 — la aceptación escribe el motivo y si el proyecto falta, antes de salir con el código 2."""
    pa = cargar_herramienta('powerfactory_acceptance.py', 'aceptacion_rf16')

    class App:
        def GetActiveProject(self):
            return None

    pa._activate_project_by_path = lambda *_a: None
    info = pa.activate_existing_project(App(), 'BORRADO', 'F')
    informe = pa.informe_sin_activar(info)
    assert informe['proyecto_ausente'] is True and informe['status'] == 'NO_VERIFICADO'
    assert "No existe el proyecto 'BORRADO'" in informe['error']

    def falla(*_a):
        raise RuntimeError('licencia ocupada')

    pa._activate_project_by_path = falla
    informe = pa.informe_sin_activar(pa.activate_existing_project(App(), 'P', 'F'))
    assert informe['proyecto_ausente'] is False and 'licencia ocupada' in informe['error']


def test_importar_verifica_una_sola_vez(herramienta):
    """086:RF-13 — el mismo paso para importar y para retomar: no se verifica dos veces."""
    web = WebFalsa(informes=[VALIDO])
    assert _correr(herramienta, web) == 0
    assert [r for _m, r in web.llamadas].count('/powerfactory/caso-base') == 1


def test_reconstruir_verifica_el_proyecto_nuevo(herramienta):
    """086:RF-13 — ``--reconstruir`` importa otra vez y entraba por «retomar»: se calibraba sin verificar lo nuevo."""
    web = WebFalsa(proyecto='P', informes=[VALIDO])
    assert herramienta.correr(web, 'Pisco', demanda_dir=Path('l'), periodo=None, reconvertir=False,
                              transformadores=False, tension_pu=None, bancos=True, reconstruir=['PI191'],
                              libros=LIBROS) == 0
    rutas = [r for _m, r in web.llamadas]
    assert rutas.count('/powerfactory/caso-base') == 1
    assert rutas.index('/powerfactory/flow') < rutas.index('/powerfactory/caso-base') < rutas.index('/demanda/ajuste/plan')


def test_con_fallos_lo_dice_y_sale_con_1(herramienta, capsys):
    """022:RF-56 — un alimentador con remedios y validación que falla da código 1 y su
    primer flujo con lo que dijo DIgSILENT."""
    malo = {'feeder': 'PI192', 'cuadrado': False, 'status': 'FALLO_VALIDACION_NATIVA',
            'flujos': 18, 'desvio': {'kw': 0.0},
            'remedios': [{'remedio': 'adaptación automática del modelo'}],
            'historial': [{'converge': False, 'motivo': 'Newton algorithm stagnated'}],
            'validacion_posterior_nativa': {'status': 'REQUIERE_DISTRIBUCION'}}
    assert _correr(herramienta, WebFalsa(proyecto='P', informes=[malo])) == 1
    salida = capsys.readouterr().out
    assert 'Newton algorithm stagnated' in salida and 'adaptación automática' in salida


def test_la_web_que_corta_se_reintenta(herramienta, monkeypatch):
    """022:RF-56 — un corte de la conexión mientras la web trabaja no corta la cadena
    (Pisco, 2026-10-18: «WinError 10054» a mitad de la conversión)."""
    import requests

    web = herramienta.Web('http://web', 'e', reintentos=3, pausa=0)
    respuestas = [requests.ConnectionError('10054'),
                  type('R', (), {'status_code': 200, 'json': lambda self: {'ok': 1}})()]
    monkeypatch.setattr(web.http, 'request', lambda *a, **k: (
        (_ for _ in ()).throw(respuestas.pop(0)) if isinstance(respuestas[0], Exception)
        else respuestas.pop(0)))
    assert web.get('') == {'ok': 1}


def test_las_peticiones_que_calcula_la_web_esperan_sin_repetirse(herramienta, monkeypatch):
    """086:RF-139 — el 26-11, Pisco desde VNR-GIS (21 alimentadores): el cruce de clientes y el plan del ajuste los
    calcula la web en la misma petición y pasaban de 300 s; cada «ReadTimeout» repetía la petición, la web empezaba otra
    vez y la aceptación dio vueltas dos horas sin avanzar. Esas dos esperan hasta PLAZO_SINCRONO_S; las demás, 300 s."""
    assert getattr(herramienta, 'PLAZO_SINCRONO_S', 0) >= 3600, 'falta el plazo largo de las peticiones síncronas'
    web = herramienta.Web('http://web', 'e', reintentos=1, pausa=0)
    vistos = []
    respuesta = type('R', (), {'status_code': 200, 'json': lambda self: {'ok': 1}})()
    monkeypatch.setattr(web.http, 'request', lambda *a, **k: (vistos.append(k.get('timeout')), respuesta)[1])
    web.get('')
    web.post('/demanda/ajuste/plan', json={}, timeout=herramienta.PLAZO_SINCRONO_S)
    assert vistos == [300, herramienta.PLAZO_SINCRONO_S]

    class Registra(WebFalsa):
        def post(self, ruta, **kw):
            if ruta in ('/demanda/ajuste/plan', '/demanda/clientes/cruzar'):
                self.plazos[ruta] = kw.get('timeout')
            return super().post(ruta, **kw)

    falsa = Registra(proyecto='P', informes=[VALIDO])
    falsa.plazos = {}
    herramienta.correr(falsa, 'Pisco', demanda_dir=Path('l'), periodo='2026-07', reconvertir=False,
                       transformadores=False, tension_pu=None, bancos=True,
                       libros={**LIBROS, 'suministros': Path('l/s.xlsx')})
    assert falsa.plazos == {'/demanda/ajuste/plan': herramienta.PLAZO_SINCRONO_S,
                                     '/demanda/clientes/cruzar': herramienta.PLAZO_SINCRONO_S}


def test_solo_una_parte_del_sistema(herramienta):
    """022:RF-56 — ``--alimentadores`` calibra solo esos, para aislar el que no deja converger;
    sin medidores elegidos no hay qué calibrar."""
    web = WebFalsa(proyecto='P', informes=[VALIDO])
    assert herramienta.correr(web, 'Pisco', demanda_dir=Path('l'), periodo=None, reconvertir=False,
                              transformadores=False, tension_pu=None, bancos=True,
                              solo=['pi192'], libros={**LIBROS, 'suministros': Path('l/s.xlsx')}) == 0
    web = WebFalsa(proyecto='P', informes=[VALIDO])
    assert herramienta.correr(web, 'Pisco', demanda_dir=Path('l'), periodo=None, reconvertir=False,
                              transformadores=False, tension_pu=None, bancos=True,
                              solo=['PI191'], libros={**LIBROS, 'suministros': Path('l/s.xlsx')}) == 2
    assert ('POST', '/demanda/ajuste/plan') not in web.llamadas


def test_medida_para_reconstruir(herramienta):
    """022:RF-59 — con medidor, la suya; sin medidor, la de su barra menos las de los demás
    (TM191 en SET 62: 6 792 − 6 858 = −66 kW, que no pasa carga)."""
    maxima = {'resultados': [
        {'alimentador': 'TM195', 'kw': 3482.0}, {'alimentador': 'TM196', 'kw': 3133.0},
        {'alimentador': 'TM194', 'kw': 31.0}, {'alimentador': 'TM193', 'kw': 97.0},
        {'alimentador': 'TM192', 'kw': 115.0}, {'alimentador': 'X', 'error': 'sin dato'}]}
    medidas = herramienta.medidas_de(maxima)
    assert medidas['TM196'] == 3133.0 and 'X' not in medidas
    barras = [{'kw': 6792.0,
               'alimentadores': ['TM191', 'TM192', 'TM193', 'TM194', 'TM195', 'TM196']}]
    assert herramienta.medida_de('TM196', medidas, barras) == 3133.0
    assert herramienta.medida_de('TM191', medidas, barras) == pytest.approx(-66.0)
    assert herramienta.medida_de('ZZ', medidas, barras) == 0.0


def test_reconstruir_reconvierte_con_las_medidas(herramienta):
    """022:RF-61, 004:RF-60 — ``--reconstruir`` manda los pedidos y las medidas a la conversión por
    sistema, importa de nuevo y calibra el proyecto nuevo."""
    web = WebFalsa(proyecto='P', informes=[VALIDO])
    enviados, suministros = [], []
    original = web.post

    def post(ruta, **kw):
        if ruta == '/convert/sistema':
            enviados.append(kw['json'])
        if ruta == '/demanda/suministros/path':
            suministros.append(kw['json']['path'])
        return original(ruta, **kw)

    web.post = post
    assert herramienta.correr(web, 'Pisco', demanda_dir=Path('l'), periodo=None,
                              reconvertir=False, transformadores=False, tension_pu=None,
                              bancos=True, reconstruir=['PI191'],
                              libros={**LIBROS, 'suministros': Path('l/s.xlsx')}) == 0
    assert enviados and enviados[0]['reconstruir'] == {'PI191': pytest.approx(4456.3)}
    # 004:RF-60 — el libro explícito sigue en la vuelta tras reconvertir.
    assert suministros == [str(Path('l/s.xlsx'))] * 2
    assert ('POST', '/powerfactory/flow') in web.llamadas
    assert [r for _m, r in web.llamadas].count('/demanda/ajuste/plan') == 1


def test_escanea_antes_de_calibrar_y_la_central_toma_su_barra(herramienta, monkeypatch, capsys):
    """028:RF-15 — el sistema se escanea antes del plan; la central del perfil sin barra va al
    plan con la del generador que encontró el escaneo."""
    from convertersmartgrid.dominio import perfil_empresa

    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda *a, **k: {})
    monkeypatch.setattr(perfil_empresa, 'centrales_termicas', lambda _d: {
        'PI192': {'generacion': 'CT_X', 'llegada': 'CT_L', 'salida': 'CT_S'}})

    class ConEscaneo(WebFalsa):
        planes: list = []

        def post(self, ruta, **kw):
            if ruta == '/demanda/ajuste/plan':
                self.llamadas.append(('POST', ruta))
                self.planes.append(kw['json'])
                return {'token': 't', 'avisos': []}
            return super().post(ruta, **kw)

        def esperar(self, trabajo):
            if trabajo['id'] == '/powerfactory/escanear':
                self.esperados.append(trabajo['id'])
                return {'status': 'done', 'result': {
                    'resumen': {'PI192': {'generadores': 1, 'bancos': 0, 'cargas_cambiadas': 0}},
                    'alimentadores': {'PI192': {'generadores': [
                        {'barra': 'N5', 'en_servicio': True, 'origen': 'operador'}]}}}}
            return super().esperar(trabajo)

    web = ConEscaneo(informes=[VALIDO])
    assert _correr(herramienta, web) == 0
    rutas = [r for _m, r in web.llamadas]
    assert rutas.index('/powerfactory/escanear') < rutas.index('/demanda/ajuste/plan')
    [plan] = web.planes
    assert plan['centrales']['PI192']['nodo'] == 'N5'
    central = next(iter(plan['centrales']))
    assert f'escaneo {central}: 1 generador,' in capsys.readouterr().out


def test_no_espera_al_trabajo_que_lo_lanzo(herramienta, monkeypatch):
    """028:RF-21 — lanzado por el botón «Recalibrar», no se espera a sí mismo: el trabajo que lo
    lanzó sigue en curso mientras recalibra (Chincha no empezaba nunca, 2026-10-28)."""
    monkeypatch.setenv('CSG_TRABAJO_PROPIO', 'v')
    web = WebFalsa(informes=[VALIDO])
    assert _correr(herramienta, web) == 0
    assert 'v' not in web.esperados


class WebRed(WebFalsa):
    def __init__(self, red, grupo, *, importado=False, fallo=None):
        super().__init__(proyecto='P_RED' if importado else None, informes=[VALIDO])
        self.red, self.grupo, self.fallo = red, grupo, fallo
        self.enviados = {}

    def get(self, ruta, **kw):
        if ruta == '':
            return {'loaded': True, 'jobs': [],
                    'pf_projects': {self.grupo: self.proyecto} if self.proyecto else {}}
        if ruta == '/demanda/sistema':
            assert kw['params']['todos'] is True
            return {'sistema': {'grupo': self.grupo, 'alimentadores': self.red,
                                'medidores': {a: [f'L-{a}'] for a in self.red}}}
        if ruta == '/demanda/centrales':
            return {'centrales': []}
        return super().get(ruta, **kw)

    def post(self, ruta, **kw):
        self.llamadas.append(('POST', ruta))
        self.enviados[ruta] = kw.get('json')
        if ruta == '/powerfactory/flow' and self.fallo != ruta:
            self.proyecto = 'P_RED'
        if ruta == '/demanda/ajuste/plan':
            return {'token': 't'}
        return {'id': ruta, 'title': ruta}

    def esperar(self, trabajo):
        ruta = trabajo['id']
        if self.fallo == ruta:
            return {'id': ruta, 'status': 'failed', 'error': 'fallo deliberado'}
        if ruta == '/convert':
            return {'status': 'done', 'result': (
                {'status': 'ok'} if len(self.red) > 1 else
                {'status': None, 'summary': {'status': 'completed', 'ok': 1, 'failed': 0, 'skipped': 0}})}
        return super().esperar(trabajo)


def _correr_red(herramienta, web, **kw):
    return herramienta.correr(web, None, demanda_dir=Path('libros'), periodo='2026-07',
                              reconvertir=False, transformadores=False, tension_pu=None,
                              bancos=True, libros=LIBROS, red=web.red, **kw)


@pytest.mark.parametrize('red,nombre,grupo', [
    (['PI192'], None, 'PI192'),
    (['PI192', 'PI191'], None, 'PI192_PI191'),
    (['PI192', 'PI191'], ' Red Pisco / prueba ', 'Red_Pisco___prueba'),
])
def test_red_convierte_importa_y_usa_maximas_individuales(herramienta, red, nombre, grupo):
    """028:RF-25 / 028:RF-24 — ``--red`` convierte, importa y calibra uno o varios
    alimentadores, unidos en un proyecto si son varios, con la máxima de cada uno."""
    web = WebRed(red, grupo)
    assert _correr_red(herramienta, web, grupo=nombre) == 0
    assert web.enviados['/convert'] == {
        'feeders': red, 'unir': len(red) > 1, 'nombre': grupo if len(red) > 1 else ''}
    assert web.enviados['/powerfactory/flow'] == {'feeders': [grupo]}
    assert web.enviados['/demanda/cabecera/buscar']['por_barra'] is False
    assert ('POST', '/convert/sistema') not in web.llamadas


def test_red_recalibra_sin_reconvertir(herramienta):
    """028:RF-25 — con el proyecto ya importado, recalibra sin reconvertir."""
    web = WebRed(['PI192', 'PI191'], 'RED', importado=True)
    assert _correr_red(herramienta, web, grupo='RED') == 0
    assert '/convert' not in web.enviados and '/powerfactory/flow' not in web.enviados


@pytest.mark.parametrize('ruta', ['/convert', '/powerfactory/flow',
                                  '/demanda/cabecera/indexar', '/demanda/clientes/indexar',
                                  '/powerfactory/escanear', '/demanda/cabecera/buscar',
                                  '/powerfactory/projects'])
def test_red_no_calibra_si_falla_un_paso_previo(herramienta, ruta):
    web = WebRed(['PI192'], 'PI192', fallo=ruta)
    assert _correr_red(herramienta, web) == 2
    assert '/demanda/ajuste/plan' not in web.enviados


def test_red_reconstruir_se_rechaza_antes_de_convertir(herramienta):
    web = WebRed(['PI192'], 'PI192')
    assert _correr_red(herramienta, web, reconstruir=['PI192']) == 2
    assert not web.enviados


def test_sin_validacion_nativa_o_trabajo_fallido_no_es_exito(herramienta):
    web = WebRed(['PI192'], 'PI192', fallo='/demanda/ajuste/t/aplicar')
    assert _correr_red(herramienta, web) == 2
    assert herramienta._resumen({'result': {'informes': [
        {**VALIDO, 'validacion_posterior_nativa': {}}]}}) == (0, 1)


@pytest.mark.parametrize('status,summary', [
    ('completed', {'ok': 0, 'failed': 1, 'skipped': 0}),
    ('completed', {'ok': 0, 'failed': 0, 'skipped': 1}),
    ('cancelled', {'ok': 1, 'failed': 0, 'skipped': 0}),
])
def test_red_no_importa_conversion_individual_sin_resultado_util(herramienta, status, summary):
    web = WebRed(['PI192'], 'PI192')
    esperar = web.esperar

    def resultado(trabajo):
        if trabajo['id'] == '/convert':
            return {'status': 'done', 'result': {'status': None, 'summary': {**summary, 'status': status}}}
        return esperar(trabajo)

    web.esperar = resultado
    assert _correr_red(herramienta, web) == 2
    assert '/powerfactory/flow' not in web.enviados


@pytest.mark.parametrize('criterio', [None, 'maximo_mes'])
def test_el_criterio_de_las_fijas_va_al_cruce_y_al_plan(herramienta, criterio):
    """039:RF-1 — ``--criterio-fijas`` (por defecto «coincidente») va al cruce de clientes y al
    plan del ajuste, como lo manda el front."""
    class Web(WebFalsa):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.cuerpos: dict[str, dict | None] = {}

        def post(self, ruta, **kw):
            self.cuerpos[ruta] = kw.get('json')
            return super().post(ruta, **kw)

    web = Web(informes=[VALIDO])
    extra = {'criterio_fijas': criterio} if criterio else {}
    assert herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026-07',
                              reconvertir=False, transformadores=False, tension_pu=None,
                              bancos=True, libros=LIBROS, **extra) == 0
    esperado = criterio or 'coincidente'
    assert web.cuerpos['/demanda/clientes/cruzar']['criterio'] == esperado
    assert web.cuerpos['/demanda/ajuste/plan']['criterio_fijas'] == esperado


@pytest.mark.parametrize('a_su_maxima', [None, [], ['11', '14']])
def test_los_clientes_a_su_maxima_van_al_cruce_y_al_plan(herramienta, a_su_maxima):
    """039:RF-16, 039:RF-17 — ``--a-su-maxima`` va al cruce y al plan; sin la opción no se manda y la web usa la
    selección guardada en el espacio; vacía, ninguno."""
    class Web(WebFalsa):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.cuerpos: dict[str, dict | None] = {}

        def post(self, ruta, **kw):
            self.cuerpos[ruta] = kw.get('json')
            return super().post(ruta, **kw)

    web = Web(informes=[VALIDO])
    assert herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026-07',
                              reconvertir=False, transformadores=False, tension_pu=None,
                              bancos=True, libros=LIBROS, a_su_maxima=a_su_maxima) == 0
    for ruta in ('/demanda/clientes/cruzar', '/demanda/ajuste/plan'):
        if a_su_maxima is None:
            assert 'a_su_maxima' not in web.cuerpos[ruta]
        else:
            assert web.cuerpos[ruta]['a_su_maxima'] == a_su_maxima


def test_con_proyecto_espera_el_que_corre_o_lo_lanza(herramienta, capsys, tmp_path):
    """042:RF-31 — Pisco: se espera el «Con proyecto» ya lanzado; si no hay, se lanza; el resumen queda escrito."""
    class Web:
        def __init__(self, jobs):
            self.jobs, self.lanzados = jobs, []

        def get(self, ruta):
            return {'jobs': self.jobs}

        def post(self, ruta, json=None):
            self.lanzados.append((ruta, json))
            return {'id': 'nuevo', 'status': 'queued'}

        def esperar(self, trabajo, limite_s=0):
            return {'id': trabajo['id'], 'status': 'done', 'result': {'escalera': {'alimentadores': [
                {'alimentador': 'F1', 'ya_cumple': True}, {'alimentador': 'F2', 'elegida': 'terna hasta L9'},
                {'alimentador': 'F3'}]}}}

    corre = Web([{'id': 'j1', 'kind': 'obras_con_proyecto', 'title': 'Optimizar «Con proyecto» · P', 'status': 'running'}])
    herramienta._RESUMEN[:] = [tmp_path / 'r.json']
    assert herramienta.con_proyecto(corre, 'P', ['F1', 'F2', 'F3']) == 0 and not corre.lanzados
    salida = capsys.readouterr().out
    assert 'se espera el trabajo j1' in salida and 'F1: ya cumple' in salida and 'F2: obra terna hasta L9' in salida
    assert 'F3: ninguna variante cumple' in salida and (tmp_path / 'r.json').is_file()
    vacia = Web([])
    herramienta._RESUMEN[:] = []
    herramienta.FLUJO_NUEVO = False   # 042:RF-192: un proyecto existente no lleva la marca del flujo nuevo
    assert herramienta.con_proyecto(vacia, 'P', ['F1'], tipo_cambio=3.495) == 0
    assert vacia.lanzados == [('/pf/obras/con-proyecto', {'project': 'P', 'feeders': ['F1'], 'escalera_primero': True,
                                                          'tipo_cambio': 3.495})]
    nuevo = Web([])
    herramienta.FLUJO_NUEVO = True    # el proyecto que el conversor creó en esta orden, sí
    try:
        assert herramienta.con_proyecto(nuevo, 'P', ['F1']) == 0
    finally:
        herramienta.FLUJO_NUEVO = False
    assert nuevo.lanzados[0][1].get('flujo_nuevo') is True


def test_con_proyecto_no_adopta_un_trabajo_terminado_y_pasa_el_capex(herramienta):
    """042:RF-31, 042:RF-7 — un «Con proyecto» ya terminado no cuenta: se lanza otro, con su libro CAPEX."""
    class Web:
        lanzado = None

        def get(self, ruta):
            return {'jobs': [{'id': 'viejo', 'kind': 'obras_con_proyecto', 'title': '· P', 'status': 'done'}]}

        def post(self, ruta, json=None):
            Web.lanzado = json
            return {'id': 'nuevo', 'status': 'queued'}

        def esperar(self, trabajo, limite_s=0):
            return {'id': trabajo['id'], 'status': 'done', 'result': {}}

    herramienta._RESUMEN[:] = []
    assert herramienta.con_proyecto(Web(), 'P', ['F1'], capex='libro.xlsx') == 0
    assert Web.lanzado['capex'] == 'libro.xlsx'


def test_083_rf31_el_plan_pide_los_transformadores_en_la_misma_pasada(herramienta):
    """083:RF-31 — sin ``--transformadores`` (que simula antes), el plan pide que el guion cambie en la misma
    pasada las fijas sobre su transformador; ya no hace falta un intento fallido para cambiarlas."""
    web = WebFalsa(informes=[VALIDO])
    enviados = []
    original = web.post

    def post(ruta, **kw):
        if ruta == '/demanda/ajuste/plan':
            enviados.append(kw['json'])
        return original(ruta, **kw)

    web.post = post
    assert _correr(herramienta, web) == 0
    assert enviados and enviados[0]['transformadores_automaticos'] is True


def test_aplica_las_cargas_nuevas_del_libro_antes_de_con_proyecto(herramienta, tmp_path, capsys, monkeypatch):
    """007:RF-40, 042:RF-31 — con `--cargas-nuevas`, el plan con el libro sobre el último ajuste del proyecto y solo sus
    alimentadores, aplicado por la web como el paso 3. Pisco de prueba (2026-11-07): «Con proyecto» no tenía cargas."""
    # 042:RF-194: el camino del proyecto existente; otras pruebas del módulo dejan la marca del nuevo puesta.
    monkeypatch.setattr(herramienta, 'FLUJO_NUEVO', False)
    libro = tmp_path / 'nuevas.xlsx'
    libro.write_bytes(b'xlsx')
    llamadas = []

    class Web:
        def get(self, ruta, **kw):
            llamadas.append(('GET', ruta, kw))
            return {'ajuste': {'id': 'disco:abc123'}}

        def post(self, ruta, **kw):
            llamadas.append(('POST', ruta, kw))
            if ruta == '/lote/plan':
                return {'token': 'T1', 'nuevas': [{'sed': 'PI_3', 'alimentador': 'AL299'}, {'sed': 'PI_4', 'alimentador': 'AL299'},
                                                  {'sed': 'X', 'alimentador': 'NA295'}], 'n_nuevas': 3, 'row_errors': [],
                        'avisos': [], 'applicable': True}
            return {'id': 'J1', 'title': 'Aplicar cargas'}

        def esperar(self, trabajo, limite_s=0):
            return {'id': trabajo['id'], 'status': 'done', 'result': {}}

    assert herramienta.aplicar_cargas_nuevas(Web(), 'P', ['AL299', 'PA297'], libro) == 0
    get, plan, aplicar = llamadas
    assert get[1] == '/demanda/ajuste/ultimo' and get[2]['params'] == {'project': 'P'}
    assert plan[1] == '/lote/plan' and plan[2]['data'] == {'project': 'P', 'feeders': ['AL299', 'PA297'],
                                                           'ajuste_job_id': 'disco:abc123'}
    assert 'create_file' in plan[2]['files'] and aplicar[1] == '/lote/T1/apply'
    assert '2 cargas nuevas de AL299, PA297 (de 3 del libro)' in capsys.readouterr().out


def test_con_proyecto_sin_proyecto_sigue_tras_calibrar(herramienta, monkeypatch, tmp_path):
    """042:RF-31 — `--con-proyecto` sin `--proyecto`: calibra y sigue con el proyecto recién calibrado, con sus cargas.
    CA191 + CHN192 (098 T6, 2026-11-08): calibraba y terminaba sin «Con proyecto»."""
    hechos = []

    class Web:
        def __init__(self, *a, **k):
            pass

        def get(self, ruta, **kw):
            return {'pf_projects': {'CA191_CHN192': 'P_CAL'}}

    monkeypatch.setattr(herramienta, 'Web', Web)
    monkeypatch.setattr(herramienta, 'libros_de_la_demanda', lambda d, dados: ({}, []))
    monkeypatch.setattr(herramienta, 'correr', lambda *a, **k: hechos.append('calibra') or 0)
    monkeypatch.setattr(herramienta, 'aplicar_cargas_nuevas', lambda web, p, f, libro, **_k: hechos.append(('cargas', p, f)) or 0)
    monkeypatch.setattr(herramienta, 'con_proyecto', lambda web, p, f, **k: hechos.append(('con', p, f, k['rehacer_obras'])) or 0)
    base = ['--espacio', 'E', '--red', 'CA191', 'CHN192', '--grupo', 'CA191_CHN192', '--demanda-dir', str(tmp_path), '--sin-diagnostico',
            '--con-proyecto', 'CA191', 'CHN192', '--rehacer-obras']
    (tmp_path / 'n.xlsx').write_bytes(b'')                                    # 004:RF-142: el libro existe
    assert herramienta.main(base + ['--cargas-nuevas', str(tmp_path / 'n.xlsx')]) == 0
    assert hechos == ['calibra', ('cargas', 'P_CAL', ['CA191', 'CHN192']), ('con', 'P_CAL', ['CA191', 'CHN192'], True)]
    hechos.clear()
    monkeypatch.setattr(herramienta, 'correr', lambda *a, **k: hechos.append('calibra') or 2)
    assert herramienta.main(base) == 2 and hechos == ['calibra']


def test_un_trabajo_interrumpido_cuenta_como_terminado(herramienta):
    """086:RF-9 — tras un reinicio de la web el trabajo cortado queda «interrumpido»: el cliente no lo espera para siempre."""
    assert 'interrumpido' in herramienta.TERMINADOS


class WebConCarpeta(WebRed):
    """La carpeta de DIgSILENT ya tiene proyectos, y el espacio, ningún vínculo (copia de PA297, 2026-11-13)."""

    def __init__(self, red, grupo, carpeta, *, fuente='txt', **kw):
        super().__init__(red, grupo, **kw)
        self.carpeta, self.fuente = list(carpeta), fuente

    def get(self, ruta, **kw):
        respuesta = super().get(ruta, **kw)
        if ruta == '':
            respuesta['source_mode'] = self.fuente
        return respuesta

    def esperar(self, trabajo):
        if trabajo['id'] == '/powerfactory/projects' and self.fallo != trabajo['id']:
            return {'status': 'done', 'result': {'folder': 'C', 'exists': True, 'projects': [
                {'name': n.rsplit('/', 1)[-1], 'path': n, 'feeders': []} for n in self.carpeta]}}
        return super().esperar(trabajo)


def test_005_rf24_sin_vinculo_no_importa_encima_de_un_proyecto_del_grupo(herramienta, capsys):
    """005:RF-24 — sin vínculo y sin ``--reconvertir``, un proyecto del grupo con sello anterior en la carpeta no se
    importa de nuevo: la importación lo habría borrado (005:RF-22) y era el ya trabajado por el usuario."""
    web = WebConCarpeta(['PA297'], 'PA297', ['20261112-113130_CSG_TXT_PA297', 'OTRO_A_MANO'])
    assert _correr_red(herramienta, web) == 2
    assert '/powerfactory/flow' not in web.enviados, 'importar habría borrado 20261112-113130_CSG_TXT_PA297'
    assert '/demanda/ajuste/plan' not in web.enviados
    salida = capsys.readouterr().out
    assert '20261112-113130_CSG_TXT_PA297' in salida and '--reconvertir' in salida


def test_005_rf24_lo_que_la_importacion_no_borraria_no_la_impide(herramienta):
    """005:RF-24 — otra fuente, otro grupo, uno a mano o uno en una subcarpeta no los borra la 005:RF-22: se importa."""
    web = WebConCarpeta(['PA297'], 'PA297', ['20261112-113130_CSG_MDB_PA297', '20261112-113130_CSG_TXT_PA2970',
                                             'PA297', 'SUB/20261112-113130_CSG_TXT_PA297'])
    assert _correr_red(herramienta, web) == 0
    assert '/powerfactory/flow' in web.enviados


def test_005_rf24_con_reconvertir_se_importa_y_se_sabe(herramienta):
    """005:RF-24 — ``--reconvertir`` es la orden de reemplazarlo: no se pregunta ni se lee la carpeta."""
    web = WebConCarpeta(['PA297'], 'PA297', ['20261112-113130_CSG_TXT_PA297'])
    assert herramienta.correr(web, None, demanda_dir=Path('libros'), periodo='2026-07', reconvertir=True,
                              transformadores=False, tension_pu=None, bancos=True, libros=LIBROS,
                              red=web.red) == 0
    assert '/powerfactory/flow' in web.enviados


def test_005_rf24_si_no_se_puede_leer_la_carpeta_no_se_importa_a_ciegas(herramienta, capsys):
    """005:RF-24 — sin la lista de la carpeta no se sabe qué borraría la importación: se para."""
    web = WebConCarpeta(['PA297'], 'PA297', [], fallo='/powerfactory/projects')
    assert _correr_red(herramienta, web) == 2
    assert '/powerfactory/flow' not in web.enviados


class WebBorradoConCarpeta(WebConProyectoBorrado):
    """018:RF-17 con la carpeta: el vínculo nombra un proyecto que ya no está, pero hay otra versión del grupo."""

    def get(self, ruta, **kw):
        respuesta = super().get(ruta, **kw)
        if ruta == '':
            respuesta['source_mode'] = 'txt'
        return respuesta

    def esperar(self, trabajo):
        if trabajo['id'] == '/powerfactory/projects':
            return {'status': 'done', 'result': {'projects': [
                {'name': '20261112-113130_CSG_TXT_SISTEMA_PISCO', 'path': '20261112-113130_CSG_TXT_SISTEMA_PISCO'}]}}
        return super().esperar(trabajo)


def test_005_rf24_el_proyecto_borrado_no_se_reimporta_encima_de_otra_version(herramienta, capsys):
    """005:RF-24, 018:RF-17 — al reimportar el vínculo que ya no existe, la otra versión del grupo tampoco se borra."""
    web = WebBorradoConCarpeta(proyecto='P_BORRADO', informes=[VALIDO])
    assert _correr(herramienta, web) == 2
    assert ('POST', '/powerfactory/flow') not in web.llamadas
    assert '20261112-113130_CSG_TXT_SISTEMA_PISCO' in capsys.readouterr().out


def test_100_rf15_otro_guion_vivo_sobre_el_mismo_espacio_no_deja_convertir_ni_importar(herramienta, monkeypatch,
                                                                                         tmp_path, capsys):
    """100:RF-15 — 25-11: dos ``sistema_web.py`` sobre el mismo espacio importaron el mismo alimentador a la vez; la
    importación de uno borró el proyecto que el otro tenía con trabajos en cola (005:RF-22). Se reconoce el otro guion
    por su línea de órdenes (con ``--espacio E`` o ``--espacio=E``), no el propio ni su lanzador, ni el de otro
    espacio; y con uno vivo la orden sale con 1 sin convertir nada."""
    assert hasattr(herramienta, 'otro_guion_del_espacio'), 'sistema_web.py no mira si otro guion tiene el espacio (100 T8)'
    guion = 'C:/x/tools/sistema_web.py'
    procesos = [(10, ['py', guion, '--espacio', 'E', '--red', 'A1']),        # el propio
                (11, ['py', guion, '--espacio', 'OTRO', '--red', 'A1']),
                (12, ['py', 'otro.py', '--espacio', 'E']),
                (13, ['py', guion, '--espacio=E', '--zonal', 'Z'])]
    assert herramienta.otro_guion_del_espacio('E', procesos=procesos, propios={10}) == 13
    assert herramienta.otro_guion_del_espacio('E', procesos=procesos[:3], propios={10}) is None
    assert herramienta.otro_guion_del_espacio('E', procesos=procesos, propios={10, 13}) is None
    assert herramienta.otro_guion_del_espacio('E-sin-guion-vivo-en-la-prueba') is None   # los procesos de la máquina

    hechos = []
    monkeypatch.setattr(herramienta, 'otro_guion_del_espacio', lambda espacio, **k: 4242 if espacio == 'E' else None)
    monkeypatch.setattr(herramienta, 'correr', lambda *a, **k: hechos.append('correr') or 0)
    monkeypatch.setattr(herramienta, 'libros_de_la_demanda', lambda d, dados: ({}, []))
    monkeypatch.setattr(herramienta, 'Web', lambda *a, **k: object())
    assert herramienta.main(['--espacio', 'E', '--red', 'A1', '--demanda-dir', str(tmp_path), '--sin-diagnostico']) == 1
    salida = capsys.readouterr().out
    assert hechos == [] and '4242' in salida and 'espacio E' in salida
    assert herramienta.main(['--espacio', 'F', '--red', 'A1', '--demanda-dir', str(tmp_path), '--sin-diagnostico']) == 0 and hechos == ['correr']


def test_101_rf17_rf16_039_rf30_proyecto_existente_del_archivo_y_correccion(herramienta):
    """101:RF-17, 101:RF-16, 039:RF-30 — con ``--proyecto`` se calibra ese proyecto sin convertir ni importar; el plan
    pide partir de los transformadores del archivo y la corrección del medidor se registra antes de buscar la máxima.
    LL202 (27-11): no estaba en el registro del espacio y su hoja de cabecera estaba en décimas de kW."""
    import inspect

    assert {'proyecto_existente', 'del_archivo', 'correcciones'} <= set(inspect.signature(herramienta.correr).parameters),         'faltan 101:RF-17, 101:RF-16 y 039:RF-30 en sistema_web'
    web = WebFalsa(informes=[VALIDO])
    puestos, planes = [], []
    original = web.post

    def post(ruta, **kw):
        if ruta == '/demanda/ajuste/plan':
            planes.append(kw['json'])
        return original(ruta, **kw)

    web.post = post
    web.put = lambda ruta, **kw: puestos.append((ruta, kw['json'], [r for _m, r in web.llamadas])) or {}
    rc = herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026-01', reconvertir=False,
                            transformadores=False, tension_pu=None, bancos=True, libros=LIBROS,
                            proyecto_existente='P_EXISTENTE', del_archivo=True, correcciones=[('L-PI192', 0.1)])
    assert rc == 0
    rutas = [r for _m, r in web.llamadas]
    assert '/convert/sistema' not in rutas and '/powerfactory/flow' not in rutas, 'nunca convierte ni importa'
    (ruta, cuerpo, antes), = puestos
    assert ruta == '/demanda/cabecera/correccion' and cuerpo['factor'] == 0.1 and cuerpo['absoluto'] is True
    assert cuerpo['desde'] == '2026-01' and '/demanda/cabecera/buscar' not in antes, 'antes de buscar la máxima'
    assert planes and planes[0]['project'] == 'P_EXISTENTE' and planes[0]['transformadores_del_archivo'] is True
    web2 = WebFalsa(informes=[VALIDO])
    herramienta_ausente = herramienta._caso_base_verificado
    herramienta._caso_base_verificado = lambda *_a: True            # el proyecto ya no está en DIgSILENT
    try:
        rc2 = herramienta.correr(web2, 'Pisco', demanda_dir=Path('libros'), periodo='2026-01', reconvertir=False,
                              transformadores=False, tension_pu=None, bancos=True, libros=LIBROS,
                                 proyecto_existente='P_EXISTENTE')
    finally:
        herramienta._caso_base_verificado = herramienta_ausente
    assert rc2 == 2, 'el proyecto que ya no está no se reimporta'
    assert '/convert/sistema' not in [r for _m, r in web2.llamadas]


def test_022_rf115_otro_proyecto_del_mismo_sistema_no_se_toca(herramienta, capsys):
    """022:RF-115 — Chincha (2026-12-04): con el vínculo en un proyecto y ``--proyecto`` en otro del mismo sistema, se
    para antes de actualizar la red, verificar o recalibrar; nada llega a DIgSILENT."""
    web = WebFalsa(proyecto='P_VINCULADO', informes=[VALIDO])
    rc = herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026-01', reconvertir=False,
                            transformadores=False, tension_pu=None, bancos=True, libros=LIBROS,
                            proyecto_existente='P_OTRO')
    assert rc == 2
    assert not [r for m, r in web.llamadas if m == 'POST' and r != '/load'], web.llamadas
    assert 'P_VINCULADO' in capsys.readouterr().out
    # El mismo que el vínculo sigue como siempre.
    igual = WebFalsa(proyecto='P_OTRO', informes=[VALIDO])
    herramienta.correr(igual, 'Pisco', demanda_dir=Path('libros'), periodo='2026-01', reconvertir=False,
                       transformadores=False, tension_pu=None, bancos=True, libros=LIBROS, proyecto_existente='P_OTRO')
    assert [r for m, r in igual.llamadas if m == 'POST' and r != '/load'], 'el vinculado pasa la comprobación'



def test_018_rf18_sistema_de_un_proyecto_convertido_en_otro_espacio(monkeypatch):
    """018:RF-18, 101:RF-17 — LL202 (27-11), convertido en otro espacio, daba «no se encontraron los alimentadores del
    proyecto»: sus alimentadores salen de su vínculo compartido; uno del espacio sigue como siempre."""
    from types import SimpleNamespace as NS

    from convertersmartgrid.adaptadores import powerfactory_binding as pb
    from convertersmartgrid.presentacion.web import services

    ws = NS(pf_projects={'LL203': 'P_LL203'}, groups={})
    monkeypatch.setattr(pb, 'alimentadores_vinculados', lambda ws, p: ['LL202'] if p == 'P_LL202' else [])
    monkeypatch.setattr(services, 'medidores_por_alimentador', lambda ws, a: {x: ['L-' + x] for x in a})
    s = services.sistema_del_proyecto(ws, 'P_LL202', todos=True)
    assert s and s['alimentadores'] == ['LL202'] and s['medidores'] == {'LL202': ['L-LL202']}, s
    assert services.sistema_del_proyecto(ws, 'P_LL202') is None, 'sin «todos», solo los de tipo sistema'
    assert services.sistema_del_proyecto(ws, 'P_OTRO', todos=True) is None, 'sin vínculo no se inventa'
    assert services.sistema_del_proyecto(ws, 'P_LL203', todos=True)['alimentadores'] == ['LL203']


def test_086_rf126_el_sistema_con_la_maxima_propia_de_cada_alimentador(herramienta):
    """086:RF-126 — con ``maxima='propia'`` la búsqueda va sin barra, sin instante común de 60 kV y sin coincidente, como
    la pide la web, y cada alimentador queda con su propia máxima; sin la opción, el sistema sigue con su instante común
    (028:RF-31). El usuario la pidió para el sistema Ica el 2026-12-01."""
    pedidos = []

    class Web(WebFalsa):
        def post(self, ruta, **kw):
            if ruta == '/demanda/cabecera/buscar':
                pedidos.append(kw['json'])
            return super().post(ruta, **kw)

    for maxima in ('comun', 'propia'):
        assert herramienta.correr(Web(informes=[VALIDO]), 'Pisco', demanda_dir=Path('libros'), periodo='2026-07',
                                  reconvertir=False, transformadores=False, tension_pu=None, bancos=True,
                                  libros=LIBROS, maxima=maxima) == 0
    comun, propia = pedidos
    assert (comun['por_barra'], comun['sistema_60kv'], comun['coincidente']) == (True, True, False)
    assert (propia['por_barra'], propia['sistema_60kv'], propia['coincidente']) == (False, False, False)


def test_022_rf96_la_red_insuficiente_se_reconstruye_sola_una_vez(herramienta, monkeypatch):
    """022:RF-96 — el plan dice que la red de un alimentador no puede dar su medida: la cadena lo reconstruye por medida
    sin que se pida (RF-57 a RF-59), una sola vez, y calibra de nuevo el sistema. En Chincha (2026-12-01) TM106 medía
    3 420 kW con 11 kW de red y el operador tenía que pedirlo con --reconstruir."""
    monkeypatch.setattr(herramienta, 'CADENA', herramienta.Cadena())   # 022:RF-142: la reconstrucción se anota
    pedidos = []

    class Web(WebFalsa):
        def post(self, ruta, **kw):
            if ruta == '/convert/sistema':
                pedidos.append(kw['json'])
            r = super().post(ruta, **kw)
            if ruta == '/demanda/ajuste/plan':
                r['red_insuficiente'] = [{'alimentador': 'PI192', 'medido_kw': 1000.0, 'capacidad_kw': 11.0,
                                          'donantes': ['PI191']},
                                         # sin donante de su SET, es su medidor: no se reconstruye
                                         {'alimentador': 'PI191', 'medido_kw': 30000.0, 'capacidad_kw': 9000.0,
                                          'donantes': []}]
            return r

    web = Web(informes=[VALIDO])
    assert _correr(herramienta, web) == 0
    reconstrucciones = [p for p in pedidos if p.get('reconstruir')]
    assert len(reconstrucciones) == 1, pedidos
    assert reconstrucciones[0]['reconstruir'] == {'PI192': 1000.0}
    rutas = [r for _m, r in web.llamadas]
    assert rutas.count('/demanda/ajuste/t/aplicar') == 1, 'calibra una vez, tras reconstruir'


def test_022_rf138_reconstruccion_y_topes_en_la_misma_vuelta(herramienta, monkeypatch):
    """022:RF-138 — en Chincha (2026-12-13) el plan pidió reconstruir TM103 y TM106 (su red está en TM104) y PE104 y
    PN106 no cabían en su red sin vecino que la lleve: eran tres vueltas de toda la calibración. Ahora la reconstrucción
    lleva ya los topes de los que no tienen vecino y no hay una tercera vuelta.

    022:RF-141, RF-142: la reconversión lleva el vecino que dio el plan y queda anotada en la cadena; la orden siguiente
    del mismo sistema reconvierte con lo ya reconstruido y no lo pide otra vez."""
    monkeypatch.setattr(herramienta, 'CADENA', herramienta.Cadena())
    buscados, planes, conversiones = [], [], []

    class Web(WebFalsa):
        def post(self, ruta, **kw):
            if ruta == '/demanda/cabecera/buscar':
                buscados.append(dict(kw['json'].get('topes') or {}))
            if ruta == '/convert/sistema':
                conversiones.append(kw['json'])
            r = super().post(ruta, **kw)
            if ruta == '/demanda/ajuste/plan':
                planes.append(ruta)
                if len(planes) == 1:
                    r['red_insuficiente'] = [
                        {'alimentador': 'PI192', 'medidor': 'M-PI192', 'medido_kw': 1000.0, 'capacidad_kw': 11.0,
                         'donantes': ['PI191']},
                        {'alimentador': 'PI193', 'medidor': 'M-PI193', 'medido_kw': 5900.0, 'capacidad_kw': 3561.0,
                         'donantes': []}]
            return r

    herramienta.correr(Web(informes=[VALIDO]), 'Pisco', demanda_dir=Path('libros'), periodo='2026-07',
                       reconvertir=False, transformadores=False, tension_pu=None, bancos=True, libros=LIBROS,
                       maxima='propia')
    assert len(planes) == 2, f'dos vueltas, no tres: {planes}'
    # 022:RF-139: la reconversión usa la máxima del primer plan; se busca otra vez solo para calibrar la red nueva.
    assert buscados == [{}, {'M-PI193': 3561.0}], buscados
    [conv] = [c for c in conversiones if c.get('reconstruir')]
    assert conv['donantes'] == {'PI192': ['PI191']}, conv                                      # 022:RF-141
    hechos = herramienta.reconstruidos_de_la_cadena()
    assert set(hechos) == {'PI192'} and hechos['PI192']['donantes'] == ['PI191']             # 022:RF-142
    # Otra orden del mismo sistema: el plan pide reconstruir PI195 (con PI194); la reconversión lleva también PI192.
    planes.clear()
    conversiones.clear()

    class Otra(Web):
        def post(self, ruta, **kw):
            r = super().post(ruta, **kw)
            if ruta == '/demanda/ajuste/plan' and len(planes) == 1:
                r['red_insuficiente'] = [
                    {'alimentador': 'PI192', 'medidor': 'M-PI192', 'medido_kw': 1000.0, 'capacidad_kw': 11.0,
                     'donantes': ['PI191']},
                    {'alimentador': 'PI195', 'medidor': 'M-PI195', 'medido_kw': 800.0, 'capacidad_kw': 20.0,
                     'donantes': ['PI194']}]
            return r

    herramienta.correr(Otra(informes=[VALIDO]), 'Pisco', demanda_dir=Path('libros'), periodo='2026-07',
                       reconvertir=False, transformadores=False, tension_pu=None, bancos=True, libros=LIBROS,
                       maxima='propia')
    [conv] = [c for c in conversiones if c.get('reconstruir')]
    assert set(conv['reconstruir']) == {'PI192', 'PI195'}, conv
    assert conv['donantes'] == {'PI192': ['PI191'], 'PI195': ['PI194']}, conv


def test_086_rf142_la_conversion_fallida_dice_su_causa(herramienta, capsys):
    """086:RF-142 — aceptación del 2026-11-27: los tres intentos del caso VNR-GIS por alimentador dijeron «ERROR: None»;
    la causa (la completitud) estaba en el manifiesto y la web no la devolvía."""
    causa = getattr(herramienta, 'causa_de_la_conversion', None)
    assert causa is not None, 'falta 086:RF-142: la orden no sabe decir por qué no se convirtió'

    class Web:
        def post(self, ruta, **kw):
            return {'id': ruta}

        def esperar(self, trabajo):
            return {'status': 'done', 'result': {
                'status': None, 'summary': {'status': 'completed', 'ok': 0, 'failed': 1, 'skipped': 0},
                'errores': {'F1': 'completitud: cargas: entrada 89 ≠ ElmLod 74'}}}

    assert herramienta._convertir_e_importar(Web(), red=['F1'], zonal=None, set_electrica=None, grupo='F1') == ('F1', None)
    salida = capsys.readouterr().out
    assert 'ERROR: F1: completitud: cargas: entrada 89' in salida and 'None' not in salida
    assert causa({'status': 'failed', 'error': 'sin red'}) == 'sin red'
    assert 'sin decir la causa' in causa({'status': 'done', 'result': {'status': 'failed'}})


def test_086_rf142_la_web_devuelve_la_causa_de_cada_alimentador():
    """086:RF-142 — el resultado del trabajo de conversión lleva la causa de cada alimentador que no se convirtió."""
    import inspect

    from convertersmartgrid.presentacion.web import services

    fuente = inspect.getsource(services.convert)
    assert "'errores': errores" in fuente and "i.get('status') != 'ok'" in fuente


def test_039_rf41_el_sistema_sigue_a_con_proyecto_sin_los_que_no_valen(herramienta, monkeypatch, tmp_path, capsys):
    """039:RF-41 — usuario, 2026-12-01: los alimentadores que no valen no impiden que el resto del sistema pase a «Con
    proyecto»; se dicen para revisarlos. Sin ninguno válido, no se sigue."""
    hechos = []

    class Web:
        def __init__(self, *a, **k):
            pass

        def get(self, ruta, **kw):
            return {'pf_projects': {'SIS': 'P_SIS'}}

    def correr(*a, **k):
        herramienta.SIN_VALIDAR[:] = ['B']
        hechos.append('calibra')
        return 1

    monkeypatch.setattr(herramienta, 'Web', Web)
    monkeypatch.setattr(herramienta, 'libros_de_la_demanda', lambda d, dados: ({}, []))
    monkeypatch.setattr(herramienta, 'correr', correr)
    monkeypatch.setattr(herramienta, 'con_proyecto', lambda web, p, f, **k: hechos.append(('con', p, list(f))) or 0)
    base = ['--espacio', 'E', '--red', 'A', 'B', 'C', '--grupo', 'SIS', '--demanda-dir', str(tmp_path), '--sin-diagnostico',
            '--con-proyecto', 'A', 'B', 'C']
    assert herramienta.main(base) == 1, 'los sin validar se dicen en el código de salida'
    assert hechos == ['calibra', ('con', 'P_SIS', ['A', 'C'])], hechos
    assert 'Sin validar, fuera de «Con proyecto» y para revisar: B' in capsys.readouterr().out
    hechos.clear()

    def ninguno(*a, **k):
        herramienta.SIN_VALIDAR[:] = ['A', 'B', 'C']
        hechos.append('calibra')
        return 1
    monkeypatch.setattr(herramienta, 'correr', ninguno)
    assert herramienta.main(base) == 1 and hechos == ['calibra'], 'sin ninguno válido no hay «Con proyecto»'


def test_022_rf97_la_tabla_de_equivalencias_se_carga_antes_de_convertir(herramienta, tmp_path):
    """022:RF-97 — sistema_web.py carga la tabla de equivalencias antes de convertir el sistema, para que la conversión
    deje fuera a los alimentadores sin medidor de cabecera."""
    tabla = tmp_path / 'medidores.xlsx'
    tabla.write_bytes(b'x')
    web = WebFalsa()
    herramienta.correr(web, 'Pisco', demanda_dir=tmp_path, periodo='2026-07', reconvertir=True, transformadores=False,
                       tension_pu=None, bancos=True,
                       libros={'medidores': tabla})
    rutas = [r for m, r in web.llamadas if m == 'POST']
    assert '/demanda/medidores/path' in rutas and '/convert/sistema' in rutas, rutas
    assert rutas.index('/demanda/medidores/path') < rutas.index('/convert/sistema'), rutas


def test_028_rf47_con_la_calibracion_al_dia_no_se_calibra_y_se_sigue(herramienta, tmp_path, capsys):
    """028:RF-47 — si el plan dice que todo está al día, sistema_web.py no calibra y termina bien, para seguir a «Con
    proyecto»; y pide recalibrar todo solo con --recalibrar-todo."""
    class Web(WebFalsa):
        def post(self, ruta, **kw):
            if ruta == '/demanda/ajuste/plan':
                self.llamadas.append(('POST', ruta))
                self.plan_pedido = kw.get('json') or {}
                return {'token': None, 'al_dia': ['PI192'], 'avisos': ['PI192: ya está calibrado: no se repite.']}
            return super().post(ruta, **kw)

    web = Web(proyecto='P_PISCO')
    rc = herramienta.correr(web, 'Pisco', demanda_dir=tmp_path, periodo='2026-07', reconvertir=False,
                            transformadores=False, tension_pu=None, bancos=True, libros={})
    salida = capsys.readouterr().out
    assert rc == 0 and 'Calibración: al día (PI192)' in salida, salida
    assert not [r for m, r in web.llamadas if m == 'POST' and r.endswith('/aplicar')], 'no calibra nada'
    assert web.plan_pedido.get('recalibrar_todo') is False


def test_022_rf111_se_calibran_los_que_no_tienen_una_calibracion_valida(herramienta, monkeypatch, tmp_path):
    """022:RF-111, 039:RF-47 — Pisco, 2026-12-03: la recalibración del 03-12 (en otro espacio) tomó solo los 7 que
    cambiaban; PA110, sin validar el 01-12, y los nunca calibrados se quedaron así. Lo que ya vale no se repite."""
    import json

    monkeypatch.setenv('CSG_WEB_DATA', str(tmp_path))

    def ajuste(espacio, n, feeder, **informe):
        salida = tmp_path / espacio / 'salida'
        salida.mkdir(parents=True, exist_ok=True)
        datos = {'project': 'P', 'feeder': feeder, 'modo': 'aplicar', 'objetivo': {'kw': 1.0, 'kvar': 0.0}, **informe}
        (salida / f'ajuste_cabecera_aplicacion_t{espacio}_{n}.json').write_text(json.dumps(datos), encoding='utf-8')

    valida_por_si = {'cuadrado': False, 'status': 'FALLO_VALIDACION_NATIVA_EN_EL_PROYECTO', 'tolerancia': 0.01,
                     'desvio': {'kw': 0.003}, 'validacion_posterior_nativa': {'status': 'VALIDO'}}
    ajuste('a', 1, 'AL104', **valida_por_si)
    ajuste('a', 2, 'PA110', cuadrado=False, status='FALLO_VALIDACION_NATIVA', desvio={'kw': 0.007},
           validacion_posterior_nativa={'status': 'REQUIERE_DISTRIBUCION'})
    ajuste('b', 1, 'AL105', cuadrado=True, status='OK')

    faltan = herramienta.sin_calibracion_valida('P', ['AL104', 'AL105', 'PA110', 'PI101'])

    assert faltan == {'PA110': 'FALLO_VALIDACION_NATIVA', 'PI101': 'nunca calibrado'}


def test_022_rf112_sin_medicion_valida_fuera_de_servicio_y_fuera_de_con_proyecto(herramienta, monkeypatch, tmp_path):
    """022:RF-112 — usuario, 2026-12-03: «los que no tienen medición no deberían pasar, en este caso solo desactivarlos,
    y no es necesario calibrar si no tienen fuente». Pisco: AL107 y SI114 sin kW positivo, PA110 y PA218 con el medidor
    de un cliente. El que quedó fuera de servicio no vuelve a pedirse como pendiente ni pasa a «Con proyecto»; el que se
    calibró después, sí cuenta como calibrado."""
    import json

    monkeypatch.setenv('CSG_WEB_DATA', str(tmp_path))
    salida = tmp_path / 'a' / 'salida'
    salida.mkdir(parents=True)
    fuera = {'AL107': {'causa': 'la máxima de cabecera no tiene un kW positivo', 'hecho': 'cabecera abierta'},
             'PA218': {'causa': 'el medidor X no parece su cabecera', 'hecho': 'cabecera abierta'}}
    (salida / 'ajuste_cabecera_aplicacion_t1_1.json').write_text(json.dumps(
        {'project': 'P', 'feeder': 'AL107', 'modo': 'aplicar', 'status': 'FUERA_DE_SERVICIO', 'cuadrado': False,
         'fuera_de_servicio': fuera}), encoding='utf-8')

    faltan = herramienta.sin_calibracion_valida('P', ['AL107', 'PA218', 'PI101'])

    assert faltan == {'PI101': 'nunca calibrado'}
    assert herramienta.FUERA_DE_SERVICIO == {'AL107': fuera['AL107']['causa'], 'PA218': fuera['PA218']['causa']}
    # Un informe «FUERA_DE_SERVICIO» no cuenta como válido ni como fallido, y su causa se dice.
    herramienta.SIN_VALIDAR.clear()
    validos, fallidos = herramienta._resumen({'result': {'informes': [
        {'feeder': 'AL107', 'status': 'FUERA_DE_SERVICIO', 'fuera_de_servicio': fuera}]}})
    assert (validos, fallidos) == (0, 0) and herramienta.SIN_VALIDAR == []


def test_022_rf112_solo_fuera_de_servicio_no_para_el_sistema(herramienta, capsys):
    """022:RF-112 — Nasca, 2026-12-04: solo quedaban PU202 y PU203 por calibrar, los dos sin medida de cabecera; la
    calibración los dejó fuera de servicio y el guion salía con 1 («0 válidos, 0 con fallos») antes de las cargas
    nuevas. Nada falló: el sistema sigue."""
    herramienta.FUERA_DE_SERVICIO.clear()
    fuera = {'PI192': {'causa': 'sin máxima de cabecera', 'hecho': 'cabecera abierta'}}
    web = WebFalsa(informes=[{'feeder': 'PI192', 'status': 'FUERA_DE_SERVICIO', 'cuadrado': False,
                              'fuera_de_servicio': fuera}])
    assert _correr(herramienta, web) == 0
    salida = capsys.readouterr().out
    assert '0 válidos, 0 con fallos.' in salida and 'PI192 (sin máxima de cabecera)' in salida
    herramienta.FUERA_DE_SERVICIO.clear()


def test_022_rf114_el_alimentador_sin_cargas_no_para_el_sistema(herramienta, capsys):
    """022:RF-114 — Pisco, 2026-12-04: SI114, 127 m de línea sin ninguna SED, salía «None, None flujos» y el sistema
    terminaba con «1 con fallos». No hay qué repartir: se dice y el sistema sigue."""
    herramienta.FUERA_DE_SERVICIO.clear()
    web = WebFalsa(informes=[VALIDO, {'feeder': 'SI114', 'status': 'SOLO_RED', 'cuadrado': False,
                                      'solo_red': {'texto': 'SI114: su red no tiene ninguna SED ni cliente'}}])
    assert _correr(herramienta, web) == 0
    salida = capsys.readouterr().out
    assert 'SI114: solo red, sin cargas que calibrar' in salida and '0 con fallos.' in salida
    assert herramienta.SOLO_RED == {'SI114': 'SI114: su red no tiene ninguna SED ni cliente'}
    assert 'SI114' not in herramienta.SIN_VALIDAR


def test_022_rf114_el_guion_no_reparte_en_un_alimentador_sin_cargas(monkeypatch):
    """022:RF-114 — el guion no llega al reparto («No hay demanda que escalar») si el alimentador no tiene ninguna carga:
    devuelve su informe «solo red», sin error y con código 0."""
    from apoyo import cargar_herramienta

    guion = cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_rf114', tools_en_path=True)
    monkeypatch.setattr(guion, 'cargas_sed', lambda alims, feeder: ({}, []))
    objetivo = {'kw': 24.0, 'kvar': -22.2, 'medidor': 'L-SI114', 'alimentador': 'SI114', 'fecha': '2026-08-04 10:15:00'}

    informe, rc = guion._preparar_alimentador(None, {'objetivo': objetivo}, {'feeder': 'SI114', 'avisos': []},
                                              alims=None, feeder='SI114', simular=True, cancelado=lambda: False)

    assert rc == 0 and informe['status'] == 'SOLO_RED' and 'error' not in informe
    assert informe['objetivo'] == objetivo and 'SI114: su red no tiene ninguna SED ni cliente' in informe['avisos'][-1]


def test_022_rf112_el_guion_abre_la_cabecera_en_el_escenario(monkeypatch):
    """022:RF-112 — el guion abre el interruptor del cubículo de cabecera; sin interruptor, deja la rama fuera de
    servicio; sin cubículo, lo dice. Un plan solo de cabeceras no calibra y da un informe por alimentador."""
    from types import SimpleNamespace

    from apoyo import cargar_herramienta

    guion = cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_rf112', tools_en_path=True)
    sw = SimpleNamespace(on_off=1)
    rama = SimpleNamespace(outserv=0, loc_name='LNE_CAB')
    con_interruptor = SimpleNamespace(obj_id=SimpleNamespace(GetContents=lambda patron: [sw]))
    sin_interruptor = SimpleNamespace(obj_id=SimpleNamespace(GetContents=lambda patron: [], obj_id=rama))
    alims = SimpleNamespace(elm={'AL107': con_interruptor, 'SI114': sin_interruptor})
    monkeypatch.setattr(guion, 'Alimentadores', lambda app, proyecto, feeders: alims)

    hecho = guion._fuera_de_servicio(None, 'P', {'AL107': 'a', 'SI114': 'b', 'PA218': 'c'})

    assert sw.on_off == 0 and rama.outserv == 1
    assert hecho['AL107'] == 'cabecera abierta' and hecho['SI114'] == 'LNE_CAB fuera de servicio'
    assert 'no se pudo abrir' in hecho['PA218']
    planes = [{'project': 'P', 'feeder': 'AL107', 'solo_fuera_de_servicio': True, 'fuera_de_servicio': {'AL107': 'a'}}]
    (informe, rc), = guion.ejecutar_proyecto(None, planes, simular=True)
    assert rc == 0 and informe['status'] == 'FUERA_DE_SERVICIO' and informe['fuera_de_servicio']['AL107']['causa'] == 'a'


def test_022_rf114_el_alimentador_solo_con_fuente_queda_fuera_de_servicio(monkeypatch):
    """022:RF-114 (enmendado el 2026-12-11) — Pisco, SI114: 127 m de línea, ninguna SED ni cliente y 25 kW en su
    cabecera; quedaba «en servicio con solo su línea». Ahora se abre su cabecera como la de un sin medición, junto a lo
    ya abierto, y su informe dice fuera de servicio."""
    from apoyo import cargar_herramienta

    guion = cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_rf114', tools_en_path=True)
    pedidos = []

    def abrir(app, planes):
        pedidos.append(planes[0]['fuera_de_servicio'])
        return {'fuera_de_servicio': {'SI114': {'causa': 'solo línea', 'hecho': 'cabecera abierta'}},
                'avisos': ['Fuera de servicio: SI114.'], 'en_servicio': {}}

    monkeypatch.setattr(guion, '_abrir_en_sin_proyecto', abrir)
    vacio = {'feeder': 'SI114', 'status': guion.SOLO_RED, 'solo_red': {'texto': 'solo línea'}}
    otro = {'feeder': 'PA108', 'status': 'OK'}
    previos = {'fuera_de_servicio': {'AL107': {'causa': 'sin kW', 'hecho': 'cabecera abierta'}}, 'avisos': ['AL107.'],
               'en_servicio': {}}
    abiertos = guion._fuera_los_vacios(None, [{'project': 'P'}], [(vacio, 0), (otro, 0)], previos)
    assert pedidos == [{'SI114': 'solo línea'}]
    assert vacio['status'] == 'FUERA_DE_SERVICIO' and otro['status'] == 'OK'
    assert set(abiertos['fuera_de_servicio']) == {'AL107', 'SI114'} and abiertos['avisos'] == ['AL107.', 'Fuera de servicio: SI114.']
    assert guion._fuera_los_vacios(None, [{'project': 'P'}], [(otro, 0)], previos) is previos


def test_022_rf113_sin_potencia_propia_se_calibran_con_su_barra_repartida_por_kva():
    """022:RF-113 — Nasca, 2026-12-04: las hojas PU2 y PU3 solo traen tensión; B-PU2T1, su barra de 22,9 kV, mide
    730,5 kW y son sus dos únicos alimentadores. Toman la barra, repartida por sus kVA; con uno que sí mide, nada."""
    from convertersmartgrid.aplicacion.demanda_medida import MaximaCabecera, repartir_barra_sin_medida

    def filas():
        return [MaximaCabecera(medidor='PU2', alimentador='PU202', error='sin columna de kW'),
                MaximaCabecera(medidor='PU3', alimentador='PU203', error='sin columna de kW')]

    barra = {'clave': 'SET 53 22.9 kV', 'alta': False, 'alimentadores': ['PU202', 'PU203'], 'medidores': ['B-PU2T1'],
             'kw': 730.5, 'kvar': 120.0, 'fecha': '2026-07-20 21:15:00'}
    res = filas()
    avisos = repartir_barra_sin_medida(res, [barra], {'PU202': 300.0, 'PU203': 100.0}.get)
    assert [r.error for r in res] == [None, None]
    assert res[0].kw == pytest.approx(730.5 * 0.75) and res[1].kvar == pytest.approx(30.0)
    assert res[0].fecha == '2026-07-20 21:15:00' and 'B-PU2T1' in avisos[0] and 'kVA' in avisos[0]
    sin_kva = filas()
    repartir_barra_sin_medida(sin_kva, [barra], lambda _a: None)
    assert sin_kva[0].kw == pytest.approx(730.5 / 2)
    uno_mide = filas()
    uno_mide[1].error, uno_mide[1].kw = None, 200.0
    assert repartir_barra_sin_medida(uno_mide, [barra], lambda _a: 1.0) == [] and uno_mide[0].error


def test_022_rf113_con_la_maxima_propia_tambien_toman_la_de_su_barra(monkeypatch):
    """022:RF-113, 086:RF-126 — usuario, 2026-12-04: cada alimentador con su máxima propia de 2026. PU202 y PU203 no
    miden potencia: toman la máxima de su barra B-PU2T1 en el periodo, repartida por kVA."""
    import threading
    from datetime import datetime
    from types import SimpleNamespace

    from convertersmartgrid.aplicacion import demanda_medida as dm
    from convertersmartgrid.presentacion.web import services

    barra = SimpleNamespace(clave='SET 53 22.9 kV', alta=False, medidores=['B-PU2T1'], alimentadores=['PU202', 'PU203'])
    curva = [(datetime(2026, 3, 2, 20, 0), 700.0, 100.0), (datetime(2026, 7, 20, 21, 15), 730.0, 120.0)]
    monkeypatch.setattr(services, 'estructura_del_espacio', lambda ws: object())
    monkeypatch.setattr(services, '_demanda_ruta', lambda ws, clave: Path('medidores.xlsx'))
    monkeypatch.setattr(services, 'demanda_alias', lambda: {})
    monkeypatch.setattr(services, '_kv_alimentadores', lambda ws: {})
    monkeypatch.setattr(services, 'correcciones_vigentes', lambda ws, clave: [])
    monkeypatch.setattr(services, '_kva_instalado_de', lambda ws, p: {'PU202': 100.0, 'PU203': 100.0}.get)
    monkeypatch.setattr(dm, 'leer_medidores_de_barra', lambda ruta, alias: [])
    monkeypatch.setattr(dm, 'barras_de_calibracion', lambda *a, **k: ([barra], []))
    monkeypatch.setattr(dm, 'maximas', lambda *a, **k: [dm.MaximaCabecera(medidor='B-PU2T1', alimentador=barra.clave,
                                                                          curva=curva)])
    res = [dm.MaximaCabecera(medidor='PU2', alimentador='PU202', error='sin columna de kW'),
           dm.MaximaCabecera(medidor='PU3', alimentador='PU203', error='sin columna de kW')]
    log: list[str] = []
    services._potencia_de_su_barra(None, SimpleNamespace(cancel=threading.Event(), log=log.append), res, [], '2026', 'P')
    assert [r.error for r in res] == [None, None] and res[0].kw == pytest.approx(365.0)
    assert res[0].fecha.startswith('2026-07-20') and any('B-PU2T1' in x for x in log)


def test_028_rf47_recalibrar_todo_no_se_queda_en_los_que_cambian(herramienta, monkeypatch, capsys):
    """028:RF-47, 022:RF-113 — Pisco, 2026-12-04, con la máxima propia de 2026 y --recalibrar-todo: la actualización de
    la red dejó la calibración en los 7 alimentadores que cambiaban. Con --recalibrar-todo van todos."""
    monkeypatch.setattr(herramienta, 'actualizar_red_del_proyecto', lambda web, p: {'tocados': {'PX999': {}}})
    for todo in (False, True):
        herramienta.correr(WebFalsa(informes=[VALIDO]), 'Pisco', demanda_dir=Path('libros'), periodo='2026',
                           reconvertir=False, transformadores=False, tension_pu=None, bancos=True, libros=LIBROS,
                           proyecto_existente='P_PISCO', recalibrar_todo=todo)
        salida = capsys.readouterr().out
        assert ('Se recalibran solo los que cambian: PX999' in salida) is not todo, salida[-600:]


def test_022_rf113_el_guion_cierra_otra_vez_la_cabecera_y_vuelve_a_con_proyecto(herramienta, monkeypatch):
    """022:RF-113 — el que estaba fuera de servicio y ahora se calibra: su cabecera se cierra otra vez, y la calibración
    lo saca de los fuera de servicio para que pase a «Con proyecto»."""
    from types import SimpleNamespace

    from apoyo import cargar_herramienta

    guion = cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_rf113', tools_en_path=True)
    sw = SimpleNamespace(on_off=0)
    rama = SimpleNamespace(outserv=1, loc_name='LNE_CAB')
    alims = SimpleNamespace(elm={'PU202': SimpleNamespace(obj_id=SimpleNamespace(GetContents=lambda patron: [sw])),
                                 'PU203': SimpleNamespace(obj_id=SimpleNamespace(GetContents=lambda patron: [],
                                                                                 obj_id=rama))})
    monkeypatch.setattr(guion, 'Alimentadores', lambda app, proyecto, feeders: alims)
    hecho = guion._fuera_de_servicio(None, 'P', {'PU202': 'x', 'PU203': 'x'}, abrir=False)
    assert sw.on_off == 1 and rama.outserv == 0
    assert hecho == {'PU202': 'cabecera cerrada otra vez', 'PU203': 'LNE_CAB en servicio otra vez'}

    herramienta.FUERA_DE_SERVICIO.clear()
    herramienta.FUERA_DE_SERVICIO.update({'PU202': 'sin columna de kW', 'AL107': 'sin kW'})
    herramienta._resumen({'result': {'informes': [{**VALIDO, 'feeder': 'PU202'}]}})
    assert herramienta.FUERA_DE_SERVICIO == {'AL107': 'sin kW'}
    herramienta.FUERA_DE_SERVICIO.clear()


def test_022_rf120_la_potencia_de_su_barra_queda_en_el_informe_de_la_calibracion(monkeypatch):
    """022:RF-120, 022:RF-113 — 05-12, un sistema real: los alimentadores sin potencia propia se calibraban con la de su
    barra y solo el Registro de la búsqueda de la máxima lo decía. La fila lleva su aviso, el plan lo pasa y el guion lo
    pone en el informe de cada alimentador desde el principio, también si la calibración no llega a correr."""
    from convertersmartgrid.aplicacion.demanda_medida import MaximaCabecera, avisos_de_su_barra, repartir_barra_sin_medida

    from apoyo import cargar_herramienta

    res = [MaximaCabecera(medidor='M2', alimentador='F2', error='sin columna de kW'),
           MaximaCabecera(medidor='M3', alimentador='F3', error='sin columna de kW')]
    barra = {'clave': 'SET 1 22.9 kV', 'alta': False, 'alimentadores': ['F2', 'F3'], 'medidores': ['B-1'],
             'kw': 400.0, 'kvar': 80.0, 'fecha': '2026-07-20 21:15:00'}
    repartir_barra_sin_medida(res, [barra], {'F2': 300.0, 'F3': 100.0}.get)
    de_f2 = avisos_de_su_barra(res[0].to_dict())
    assert len(de_f2) == 1 and 'SET 1 22.9 kV' in de_f2[0] and 'B-1' in de_f2[0] and '75.0%' in de_f2[0], de_f2
    assert avisos_de_su_barra({'avisos': ['otro aviso']}) == []

    guion = cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_rf120', tools_en_path=True)
    monkeypatch.setattr(guion, 'activar_proyecto', lambda app, nombre, carpeta: None)
    planes = [{'project': 'P', 'feeder': r.alimentador, 'avisos_de_la_medida': avisos_de_su_barra(r.to_dict())}
              for r in res]
    informe, rc = guion._ejecutar(None, planes[0], simular=True, cancelado=lambda: False, estado={})
    assert rc == 2 and informe['avisos'] == de_f2, informe
    por_feeder = {i['feeder']: i for i, _rc in guion._ejecutar_proyecto(None, planes, cancelado=lambda: False, estado={})}
    assert por_feeder['F2']['avisos'] == de_f2 and por_feeder['F3']['avisos'] == avisos_de_su_barra(res[1].to_dict())
    assert '25.0%' in por_feeder['F3']['avisos'][0]


def test_022_rf113_fuera_de_servicio_anterior_se_quita_al_calibrar(tmp_path):
    """022:RF-113 — la última calibración aplicada decide: fuera de servicio hasta que una lo calibra."""
    import json
    import os

    from convertersmartgrid.adaptadores.entradas_calibracion import fuera_de_servicio_anterior

    salida = tmp_path / 'e' / 'salida'
    salida.mkdir(parents=True)
    fuera = {'PU202': {'causa': 'sin columna de kW'}, 'PU203': {'causa': 'sin columna de kW'}}
    a = salida / 'ajuste_cabecera_aplicacion_t1_1.json'
    a.write_text(json.dumps({'project': 'P', 'feeder': 'PU202', 'modo': 'aplicar', 'status': 'FUERA_DE_SERVICIO',
                             'fuera_de_servicio': fuera}), encoding='utf-8')
    assert set(fuera_de_servicio_anterior('P', [tmp_path / 'e'])) == {'PU202', 'PU203'}
    b = salida / 'ajuste_cabecera_aplicacion_t2_1.json'
    b.write_text(json.dumps({'project': 'P', 'feeder': 'PU202', 'modo': 'aplicar', 'objetivo': {'kw': 1.0},
                             'fuera_de_servicio': {}}), encoding='utf-8')
    os.utime(b, (a.stat().st_mtime + 10, a.stat().st_mtime + 10))
    assert fuera_de_servicio_anterior('P', [tmp_path / 'e']) == {'PU203': 'sin columna de kW'}


def test_022_rf112_el_elegido_sin_medida_valida_va_al_plan_y_nunca_una_lista_vacia(herramienta):
    """022:RF-112 — Nasca, 2026-12-03: PU202 y PU203, los únicos por calibrar, no tenían registro en el instante del
    sistema; ``sistema_web`` los dejaba fuera de la lista, pedía el plan con una lista vacía, el plan la tomaba por
    «todos» y paraba en los tres medidores de una central. El elegido con error va al plan (que lo deja fuera de
    servicio); la central, nunca."""
    class Web(WebFalsa):
        def post(self, ruta, **kw):
            if ruta == '/demanda/ajuste/plan':
                self.medidores = kw['json']['medidores']
                return {'token': 't', 'avisos': []}
            return super().post(ruta, **kw)

        def esperar(self, trabajo):
            r = super().esperar(trabajo)
            if trabajo['id'] == '/demanda/cabecera/buscar':
                r['result']['resultados'] = [
                    {'medidor': 'L-PI192', 'alimentador': 'PI192', 'error': 'sin registro en el instante'},
                    {'medidor': 'CT_Z', 'alimentador': 'Central PI192', 'kw': 5.0}]
            return r

    web = Web(informes=[VALIDO])
    herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026-07', reconvertir=False,
                       transformadores=False, tension_pu=None, bancos=True, libros=LIBROS, solo=['PI192'])
    assert web.medidores == ['L-PI192']


def test_022_rf112_el_sin_medicion_va_al_plan_aunque_la_huella_no_lo_elija(herramienta):
    """022:RF-112 — Pisco, 2026-12-11, recalibración: la huella eligió los alimentadores por recalibrar y PI101, sin un
    kW en 2026, no estaba entre ellos; no llegaba al plan y seguía en servicio sin calibrar. AL107, con 0 kW, igual."""
    class Web(WebFalsa):
        def post(self, ruta, **kw):
            if ruta == '/demanda/ajuste/plan':
                self.medidores = kw['json']['medidores']
                return {'token': 't', 'avisos': []}
            return super().post(ruta, **kw)

        def esperar(self, trabajo):
            r = super().esperar(trabajo)
            if trabajo['id'] == '/demanda/cabecera/buscar':
                r['result']['resultados'] = [
                    {'medidor': 'L-PI192', 'alimentador': 'PI192', 'kw': 900.0},
                    {'medidor': 'L-PI101', 'alimentador': 'PI101', 'error': 'ningún registro con kW numérico en 2026'},
                    {'medidor': 'L-AL124', 'alimentador': 'AL107', 'kw': 0.0},
                    {'medidor': 'L-PI141', 'alimentador': 'PI141', 'kw': 500.0}]
            return r

    web = Web(informes=[VALIDO])
    herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026-07', reconvertir=False,
                       transformadores=False, tension_pu=None, bancos=True, libros=LIBROS, solo=['PI192'])
    assert web.medidores == ['L-PI192', 'L-PI101', 'L-AL124'], 'PI141, con medida y sin elegir, no se recalibra'
    assert herramienta.sin_medicion_valida({'kw': None}) and not herramienta.sin_medicion_valida({'kw': 3.0})


def test_050_rf54_no_espera_al_ciclo_de_aprendizaje(herramienta, monkeypatch):
    """050:RF-54 — con su carril ocupado, ``sistema_web`` espera a los trabajos del conversor, nunca a un ciclo de
    aprendizaje, que va en su propio carril."""
    web = object.__new__(herramienta.Web)
    web.espacio, web.pausa = 'e', 0
    esperados = []
    monkeypatch.delenv('CSG_TRABAJO_PROPIO', raising=False)
    monkeypatch.setattr(web, '_pedir', lambda *_a, **_k: {'jobs': [
        {'id': 'a', 'title': 'Ciclo conjunto de aprendizaje', 'status': 'running', 'lane': 'aprendizaje'},
        {'id': 'b', 'title': 'Leer proyectos de DIgSILENT', 'status': 'running', 'lane': 'digsilent'}]})
    monkeypatch.setattr(web, 'esperar', lambda t: esperados.append(t['id']))
    web._esperar_a_los_demas()
    assert esperados == ['b']


def test_050_rf54_la_calibracion_no_empieza_esperando_al_ciclo_de_aprendizaje(herramienta):
    """050:RF-54 — TM103 (Chincha, 2026-12-04): antes de empezar, ``correr`` esperaba a todo lo del espacio y se quedó
    parada detrás del ciclo que la web lanza sola, hasta cancelarlo a mano. El ciclo es independiente: ni por su carril
    ni, si una web no lo trae, por su tipo."""
    web = WebFalsa(informes=[VALIDO])
    original = web.get

    def get(ruta, **kw):
        estado = original(ruta, **kw)
        if ruta == '':
            estado['jobs'] += [{'id': 'ciclo', 'title': 'Ciclo conjunto de aprendizaje', 'status': 'running',
                                'lane': 'aprendizaje', 'kind': 'aprendizaje:automatico'},
                               {'id': 'ciclo_sin_carril', 'title': 'Ciclo', 'status': 'queued',
                                'kind': 'aprendizaje:automatico'}]
        return estado

    web.get = get
    assert _correr(herramienta, web) == 0
    assert web.esperados[0] == 'v'
    assert 'ciclo' not in web.esperados and 'ciclo_sin_carril' not in web.esperados


def test_083_rf38_el_resumen_dice_el_veredicto_del_oraculo(herramienta, capsys):
    """083:RF-38 — Nasca, 2026-12-04: la recalibración con NA205 en sus zonas terminó bien, pero el veredicto del oráculo
    quedaba solo en el informe: ni el resumen ni la web lo decían, y la 083 T26 no se podía comprobar. Se dice una vez por
    proyecto, con sus zonas, lo que apartó y su causa, y lo que no cuadra."""
    oraculo = {'modelo': 'fisico', 'evaluaciones': 42, 'segundos': 3.5, 'cuadrado': False, 'motivo': 'no cuadra',
               'factores': {'NA101': 1.0, 'NA205|arriba': 0.9, 'NA205|abajo': 1.1},
               'apartados': {'LL204': {'texto': 'su red no lleva 5 348 kW'}},
               'sin_cuadre': {'NA104': {'oraculo_kw': 10.0, 'medida_kw': 20.0, 'fijas_kw': 30.0}}}
    herramienta._resumen({'result': {'informes': [
        {**VALIDO, 'feeder': 'NA101', 'oraculo_arranque': oraculo},
        {**VALIDO, 'feeder': 'NA205', 'oraculo_arranque': oraculo}]}})
    out = capsys.readouterr().out
    assert out.count('oráculo (fisico)') == 1
    assert '42 evaluaciones' in out and 'no cuadra' in out
    assert 'NA205 en sus zonas (arriba, abajo)' in out
    assert 'apartó LL204: su red no lleva 5 348 kW' in out
    assert 'NA104 no puede cuadrar' in out


def test_083_rf38_sin_oraculo_lo_dice(herramienta, capsys):
    """083:RF-38 — un informe sin veredicto del oráculo lo dice, para que no pase por uno que cuadró."""
    herramienta._resumen({'result': {'informes': [{**VALIDO, 'feeder': 'NA101'}]}})
    assert 'oráculo: el informe no trae su veredicto' in capsys.readouterr().out


def test_018_rf25_la_copia_sin_conversion_se_calibra_tal_cual(herramienta, capsys):
    """018:RF-25 — Pisco(1) (10-12), copia hecha en DIgSILENT del sistema vinculado: no se para por 022:RF-115, no se
    actualiza su red ni se verifica su «Caso base» contra un DGS, y se calibra con sus alimentadores de DIgSILENT."""
    sistemas = []

    class Web(WebFalsa):
        def get(self, ruta, **kw):
            if ruta == '/demanda/sistema':
                sistemas.append(kw['params'])
            return super().get(ruta, **kw)

    web = Web(proyecto='P_VINCULADO', informes=[VALIDO])
    web.proyectos_pf = [{'name': 'P_VINCULADO', 'binding': {'project': 'P_VINCULADO'}},
                        {'name': 'P_VINCULADO(1)', 'binding': None}]
    rc = herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026-01', reconvertir=False,
                            transformadores=False, tension_pu=None, bancos=True, libros=LIBROS,
                            proyecto_existente='P_VINCULADO(1)')
    assert rc == 0, capsys.readouterr().out
    rutas = [r for _m, r in web.llamadas]
    assert '/powerfactory/actualizar-red' not in rutas and '/powerfactory/caso-base' not in rutas, rutas
    assert '/convert/sistema' not in rutas and '/powerfactory/flow' not in rutas, 'nunca convierte ni importa'
    assert any(r.endswith('/aplicar') for r in rutas), 'se calibra'
    assert sistemas and sistemas[0] == {'project': 'P_VINCULADO(1)', 'todos': True}, sistemas
    assert 'sin conversión vinculada; se calibra con lo que trae DIgSILENT' in capsys.readouterr().out   # 018:RF-25
    # Si la lista guardada no la trae, se lee DIgSILENT otra vez antes de decidir.
    otra = Web(proyecto='P_VINCULADO', informes=[VALIDO])
    otra.proyectos_pf = [{'name': 'P_VINCULADO', 'binding': {'project': 'P_VINCULADO'}}]
    assert herramienta.sin_conversion(otra, 'NO_ESTA') is False
    assert ('POST', '/powerfactory/projects') in otra.llamadas


def test_015_rf79_la_recalibracion_no_toca_la_red_ni_se_limita(herramienta, capsys, monkeypatch):
    """015:RF-79 — una recalibración del proyecto vinculado no se queda en los alimentadores que cambiaron (Pisco,
    2026-12-11: 7 de 19 con la tasa del 5 %). La red solo se pone al día con una fuente más reciente (022:RF-136): con la
    misma, ``actualizar_red_del_proyecto`` responde «al día» y no se toca nada."""
    monkeypatch.setattr(herramienta, 'RECALIBRACION', True)
    pedidos = []
    monkeypatch.setattr(herramienta, 'actualizar_red_del_proyecto',
                        lambda web, p: pedidos.append(p) or {'al_dia': True, 'tocados': {}})
    web = WebFalsa(proyecto='P_PISCO', informes=[VALIDO])
    herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026-01', reconvertir=False,
                       transformadores=False, tension_pu=None, bancos=True, libros=LIBROS)
    salida = capsys.readouterr().out
    assert pedidos == ['P_PISCO'], 'la recalibración mira si la fuente es más reciente (022:RF-136)'
    assert 'Se recalibran solo los que cambian' not in salida and 'solo demandas' in salida, salida   # 015:RF-79
    assert 'Se recalibran por la red actualizada' not in salida, salida
    # Nasca (11-12): tampoco verifica el «Caso base» contra el DGS, que faltaba y hacía fallar la orden.
    assert '/powerfactory/caso-base' not in [r for _m, r in web.llamadas], web.llamadas
    assert '«Caso base»: no se verifica en una recalibración' in salida


def test_015_rf79_la_recalibracion_no_se_limita_a_los_sin_calibracion_valida(herramienta, capsys, monkeypatch):
    """015:RF-79 — la recalibración tampoco se queda en los que no tienen una calibración válida (022:RF-111). Pisco
    (2026-12-11, trabajo 302c4f15dba5): con la tasa del 5 % solo entraron AL105, PA110, PA219, SI112 y SI114; los otros
    15, válidos al 0 %, «conservan su última calibración». La huella (028:RF-47) es la que salta los ya al día."""
    monkeypatch.setattr(herramienta, 'RECALIBRACION', True)
    pedidos = []
    monkeypatch.setattr(herramienta, 'sin_calibracion_valida', lambda p, a: pedidos.append(p) or {'PI192': 'sin validar'})
    web = WebFalsa(proyecto='P_PISCO', informes=[VALIDO])
    herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026-01', reconvertir=False,
                       transformadores=False, tension_pu=None, bancos=True, libros=LIBROS)
    salida = capsys.readouterr().out
    assert pedidos == [] and 'se calibran también' not in salida, salida


def test_004_rf136_sin_fuente_en_el_espacio_no_carga_ni_reconvierte(herramienta, capsys):
    """004:RF-136 — un proyecto de DIgSILENT sin conversión, en un espacio sin TXT, MDB ni VNR-GIS: la cadena no pide
    ``/load`` ni convierte; llega a la máxima y calibra con lo que trae DIgSILENT."""

    class Web(WebFalsa):
        def get(self, ruta, **kw):
            r = super().get(ruta, **kw)
            if ruta == '':
                r = {**r, 'loaded': False}
            return r

    web = Web(proyecto='P_VINCULADO', informes=[VALIDO])
    web.proyectos_pf = [{'name': 'P_VINCULADO', 'binding': {'project': 'P_VINCULADO'}},
                        {'name': 'DE_OTRO_CONVERSOR', 'binding': None}]
    rc = herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026-01', reconvertir=False,
                            transformadores=False, tension_pu=None, bancos=True, libros=LIBROS,
                            proyecto_existente='DE_OTRO_CONVERSOR')
    rutas = [r for _m, r in web.llamadas]
    assert rc == 0, capsys.readouterr().out
    assert '/load' not in rutas and '/convert/sistema' not in rutas, rutas
    assert '/demanda/cabecera/buscar' in rutas and any(r.endswith('/aplicar') for r in rutas), rutas


def test_018_rf25_los_alimentadores_de_la_copia_salen_de_digsilent(monkeypatch):
    """018:RF-25 — sin conversión ni vínculo, los alimentadores son los que la web leyó en DIgSILENT."""
    from types import SimpleNamespace as NS

    from convertersmartgrid.adaptadores import powerfactory_binding as pb
    from convertersmartgrid.presentacion.web import services

    ws = NS(pf_projects={}, groups={}, pf_inventory={'projects': [
        {'name': 'SISTEMA_PI(1)', 'feeders': ['PI101', 'SI213']}, {'name': 'UNO(1)', 'feeders': ['NA101']}]})
    monkeypatch.setattr(pb, 'alimentadores_vinculados', lambda ws, p: [])
    monkeypatch.setattr(services, 'medidores_por_alimentador', lambda ws, a: {x: ['L-' + x] for x in a})
    s = services.sistema_del_proyecto(ws, 'SISTEMA_PI(1)', todos=True)
    assert s['alimentadores'] == ['PI101', 'SI213'] and s['tipo'] == 'unida' and s['de_digsilent'], s
    assert services.sistema_del_proyecto(ws, 'UNO(1)', todos=True)['grupo'] == 'NA101'
    assert services.sistema_del_proyecto(ws, 'NINGUNO', todos=True) is None, 'lo que DIgSILENT no tiene no se inventa'


def test_004_rf124_solo_cargas_aplica_el_bloque_y_termina(herramienta, monkeypatch, tmp_path):
    """004:RF-124, 030:RF-29 — con ``--solo-cargas`` se aplica el bloque, por partes si se pide, en los alimentadores
    calibrados, y no se pasa a «Con proyecto»."""
    pedidos = []
    monkeypatch.setattr(herramienta, 'aplicar_cargas_nuevas',
                        lambda web, proyecto, feeders, libro, por_parte=False: pedidos.append(
                            (proyecto, feeders, por_parte)) or 0)
    monkeypatch.setattr(herramienta, 'con_proyecto_tras_bloque', lambda *a, **k: pytest.fail('sin «Con proyecto»'))
    monkeypatch.setattr(herramienta, 'SIN_VALIDAR', ['PI191'])
    args = herramienta.argparse.Namespace(zonal='Pisco', red=None, grupo=None, set_electrica=None,
                                          proyecto='P_PISCO(1)', cargas_nuevas=tmp_path / 'libro.xlsx',
                                          una_carga_por_parte=True)
    assert herramienta.solo_cargas(WebFalsa(), args, 1) == 1
    assert pedidos == [('P_PISCO(1)', ['PI192'], True)], 'el sin validar no recibe el bloque'
    assert herramienta.solo_cargas(WebFalsa(), args, 2) == 2 and len(pedidos) == 1, 'sin calibrar no se aplica'
    with pytest.raises(SystemExit):
        herramienta.main(['--espacio', 'x', '--zonal', 'Pisco', '--demanda-dir', str(tmp_path), '--solo-cargas'])


def test_101_rf23_la_orden_no_pide_transformadores_sin_cambios_fisicos(herramienta):
    """101:RF-21, RF-23 — los informes sin cambios físicos no piden transformadores nuevos a la web."""
    sobre = [{'sed': 'S1', 'transformadores': [{'kva': 50}], 'propuesta': {'kva': 160}}]
    estado = {'result': {'informes': [{'feeder': 'F1', 'sin_cambios_fisicos': True, 'fijas_sobre_su_transformador': sobre},
                                      {'feeder': 'F2', 'fijas_sobre_su_transformador': sobre}]}}
    assert herramienta._transformadores_pedidos(estado) == {'F2': ['S1']}


def test_004_rf127_la_tasa_va_en_el_plan_de_la_calibracion(herramienta):
    """004:RF-127 — ``--crecimiento`` va en el plan de la calibración, no después en la copia."""
    web = WebFalsa(informes=[VALIDO])
    enviados = []
    post = web.post

    def con_json(ruta, **kw):
        if ruta == '/demanda/ajuste/plan':
            enviados.append(kw['json'])
        return post(ruta, **kw)

    web.post = con_json
    assert herramienta.correr(web, 'Pisco', demanda_dir=Path('libros'), periodo='2026-07', reconvertir=False,
                              transformadores=False, tension_pu=None, bancos=True, libros=LIBROS,
                              crecimiento=0.07) == 0
    assert enviados and enviados[0]['crecimiento'] == 0.07
    web = WebFalsa(informes=[VALIDO])
    enviados.clear()
    post = web.post
    web.post = con_json
    assert _correr(herramienta, web) == 0 and 'crecimiento' not in enviados[0]


def test_004_rf139_rf140_la_cadena_no_sigue_a_las_obras_si_la_auditoria_no_cuadra(herramienta):
    """004:RF-139, 004:RF-140 — lo que no cuadra en DIgSILENT detiene la cadena antes de las obras, con su alimentador; la
    tasa de la calibración se juzga con la de la orden."""
    assert herramienta.problemas_de_la_auditoria(None, 0.05) == []
    bien = {'alimentadores': {'F1': {'problemas': [], 'crecimiento_plan': 0.05}}, 'cuadra': True}
    assert herramienta.problemas_de_la_auditoria(bien, 0.05) == []
    otra_tasa = herramienta.problemas_de_la_auditoria(bien, 0.07)
    assert len(otra_tasa) == 1 and otra_tasa[0].startswith('F1:') and '7 %' in otra_tasa[0]
    mal = {'alimentadores': {'F2': {'problemas': ['«Con proyecto»: X_1: no está en DIgSILENT']}},
           'errores': ['«Cargas nuevas» no converge']}
    assert herramienta.problemas_de_la_auditoria(mal, None) == ['«Cargas nuevas» no converge',
                                                               'F2: «Con proyecto»: X_1: no está en DIgSILENT']
    assert herramienta.problemas_de_la_auditoria({'error': 'falló'}, None) == ['falló']


def test_004_rf154_cargas_nuevas_sin_flujo_no_frenan_con_proyecto(herramienta):
    """004:RF-154 — Chincha (2026-12-13): con las cargas del libro «Con proyecto» no convergía (una de TM105 sola lo
    impedía); la auditoría lo daba como error general y la orden no llegaba a «Con proyecto». Ahora va aparte: no es un
    problema de la auditoría, y solo «Sin proyecto» sin flujo sigue siéndolo."""
    sin_flujo = {'alimentadores': {'F1': {'problemas': []}},
                 'sin_flujo': ['«Con proyecto» no converge (código 1): no se juzga ninguna carga sin flujo']}
    assert herramienta.problemas_de_la_auditoria(sin_flujo, None) == []
    fuente = (Path(herramienta.__file__).parent / 'auditar_bloque_pf.py').read_text(encoding='utf-8')
    assert "'sin_flujo' if rol in ('cargas', 'con') else 'errores'" in fuente


def test_004_rf156_la_retoma_no_aplica_otra_vez_el_bloque_ya_aplicado(herramienta, tmp_path):
    """004:RF-156 — Chincha (2026-12-13): la retoma de las 19:30 volvió a aplicar las 18 cargas, ninguna nueva, y a
    verificar el bloque entero, unos 20 minutos. Con el mismo proyecto, libro, calibración y alimentadores, no se repite y
    lo verificado entonces vale; con otro libro, otra calibración, otro proyecto o un alimentador más, se aplica. Ni la web
    se llama."""
    libro = tmp_path / 'libro.xlsx'
    libro.write_bytes(b'cargas del libro')
    huella = herramienta._huella_del_libro(libro)
    previo = {'estado': 'hecho', 'proyecto': 'P', 'huella_libro': huella, 'ajuste': 'A1', 'pedidos': ['F1', 'F2'],
              'cargas': 18, 'verificado': {'F1': True}, 'excluidos': ['F2']}
    assert herramienta.bloque_ya_aplicado(previo, 'P', ['f1'], huella, 'A1')
    for otro in ({'proyecto': 'Q'}, {'huella_libro': 'x'}, {'ajuste': 'A2'}, {'estado': 'en_curso'}, {'huella_libro': None}):
        assert not herramienta.bloque_ya_aplicado({**previo, **otro}, 'P', ['F1'], huella, 'A1'), otro
    assert not herramienta.bloque_ya_aplicado(previo, 'P', ['F1', 'F3'], huella, 'A1')
    libro.write_bytes(b'cargas del libro, editado')
    assert herramienta._huella_del_libro(libro) != huella

    cadena = herramienta.Cadena(tmp_path / 'c.json')
    cadena.anotar('cargas_nuevas', 'hecho', **{k: v for k, v in previo.items() if k != 'estado'})
    libro.write_bytes(b'cargas del libro')

    class Web:
        def get(self, ruta, params=None):
            assert ruta == '/demanda/ajuste/ultimo'
            return {'ajuste': {'id': 'A1'}}

        def post(self, *_a, **_k):
            raise AssertionError('el bloque ya aplicado no se pide otra vez a la web')

    antes = herramienta.CADENA
    herramienta.CADENA = cadena
    try:
        assert herramienta.aplicar_cargas_nuevas(Web(), 'P', ['F1'], libro) == 0
    finally:
        herramienta.CADENA = antes
    assert herramienta.BLOQUE['verificado'] == {'F1': True} and herramienta.BLOQUE['excluidos'] == {'F2'}


def test_004_rf157_en_el_proyecto_nuevo_la_cadena_de_antes_tambien_salta_el_bloque(herramienta, tmp_path, monkeypatch):
    """004:RF-157 — Chincha (2026-12-13): la cadena escrita antes de RF-156 no tenía la huella del libro y dos retomas
    seguidas repitieron el paso entero. En el proyecto nuevo, con el mismo libro y sus alimentadores, se salta y la cadena
    queda con su huella; con otro libro, otro alimentador o fuera del proyecto nuevo, se aplica."""
    libro = tmp_path / 'libro.xlsx'
    libro.write_bytes(b'cargas del libro')
    huella = herramienta._huella_del_libro(libro)
    previo = {'estado': 'hecho', 'libro': str(libro), 'cargas': 18, 'alimentadores': ['F1', 'F2']}
    monkeypatch.setattr(herramienta, 'FLUJO_NUEVO', True)
    assert herramienta.bloque_ya_aplicado(previo, 'P', ['f1', 'F2'], huella, 'A1', libro)
    assert not herramienta.bloque_ya_aplicado(previo, 'P', ['F1', 'F3'], huella, 'A1', libro)
    assert not herramienta.bloque_ya_aplicado(previo, 'P', ['F1'], huella, 'A1', tmp_path / 'otro.xlsx')
    assert not herramienta.bloque_ya_aplicado({**previo, 'cargas': 0}, 'P', ['F1'], huella, 'A1', libro)
    # Un paso interrumpido (cancelado o con fallos) se aplica otra vez: su carga puede faltar (Natucultura, PE104).
    assert not herramienta.bloque_ya_aplicado({**previo, 'estado': 'en_curso'}, 'P', ['F1'], huella, 'A1', libro)
    monkeypatch.setattr(herramienta, 'FLUJO_NUEVO', False)
    assert not herramienta.bloque_ya_aplicado(previo, 'P', ['F1'], huella, 'A1', libro)

    monkeypatch.setattr(herramienta, 'FLUJO_NUEVO', True)
    cadena = herramienta.Cadena(tmp_path / 'c.json')
    cadena.anotar('cargas_nuevas', 'hecho', **{k: v for k, v in previo.items() if k != 'estado'})

    class Web:
        def get(self, ruta, params=None):
            return {'ajuste': {'id': 'A1'}}

        def post(self, *_a, **_k):
            raise AssertionError('el bloque ya aplicado no se pide otra vez a la web')

    monkeypatch.setattr(herramienta, 'CADENA', cadena)
    assert herramienta.aplicar_cargas_nuevas(Web(), 'P', ['F1'], libro) == 0
    paso = cadena.paso('cargas_nuevas')
    assert paso['estado'] == 'hecho' and paso['huella_libro'] == huella and paso['proyecto'] == 'P'


def test_004_rf141_la_recalibracion_sin_tasa_retoma_la_de_la_ultima_orden(herramienta, tmp_path):
    """004:RF-141 — Pisco (12-12): sin retomar la tasa, una recalibración sin ``--crecimiento`` calibraba al 0 % lo que
    estaba al 5 %. La orden con tasa la guarda; la siguiente sin ella la retoma; la que trae la suya o un barrido de
    tasas no se toca, y fuera de una recalibración tampoco."""
    import argparse

    tasa = random.Random(SEMILLA).choice([0.0346, 0.05, 0.07])

    def _args(**kw):
        return argparse.Namespace(**{'recalibracion': True, 'crecimiento': None, 'crecimiento_hasta': None, **kw})

    assert herramienta.tasa_por_defecto(_args(crecimiento=tasa), herramienta.Cadena(tmp_path / 'c.json')) is None
    args = _args()
    aviso = herramienta.tasa_por_defecto(args, herramienta.Cadena(tmp_path / 'c.json'))
    assert args.crecimiento == tasa and f'{100 * tasa:g} %' in aviso, SEMILLA
    for args in (_args(recalibracion=False), _args(crecimiento_hasta=0.1)):
        assert herramienta.tasa_por_defecto(args, herramienta.Cadena(tmp_path / 'c.json')) is None
        assert args.crecimiento is None
    args = _args()
    assert herramienta.tasa_por_defecto(args, herramienta.Cadena(tmp_path / 'vacia.json')) is None
    assert args.crecimiento is None


def test_004_rf138_la_recalibracion_sin_libro_retoma_la_cadena_de_la_ultima_orden(herramienta, tmp_path):
    """004:RF-138 — Pisco (11-12): la recalibración desde la web sin libro ni «Con proyecto» recalibraba solo «Sin
    proyecto» y la cadena quedaba a medias. Con el libro y los pedidos de la última orden guardados en la cadena, los
    retoma; sin pedidos, solo las cargas; con el libro borrado, o si la orden ya trae lo suyo, no toca nada."""
    import argparse

    libro = tmp_path / 'bloque.xlsx'
    libro.write_bytes(b'x')
    cadena = herramienta.Cadena(tmp_path / 'cadena.json')
    cadena.anotar('cargas_nuevas', 'hecho', libro=str(libro), alimentadores=['PA217', 'PI102'])
    cadena.anotar('pedidos_con_proyecto', 'hecho', alimentadores=['AL104', 'PA217', 'PI102'])

    def _args(**kw):
        return argparse.Namespace(**{'recalibracion': True, 'cargas_nuevas': None, 'con_proyecto': None,
                                     'solo_cargas': False, **kw})

    args = _args()
    aviso = herramienta.cadena_completa_por_defecto(args, herramienta.Cadena(tmp_path / 'cadena.json'))
    assert args.cargas_nuevas == libro and args.con_proyecto == ['AL104', 'PA217', 'PI102'] and not args.solo_cargas
    assert 'bloque.xlsx' in aviso and 'AL104, PA217, PI102' in aviso

    # Sin pedidos de «Con proyecto»: los del libro.
    solo_libro = herramienta.Cadena(tmp_path / 'otra.json')
    solo_libro.anotar('cargas_nuevas', 'hecho', libro=str(libro), alimentadores=['PA217'])
    args = _args()
    herramienta.cadena_completa_por_defecto(args, solo_libro)
    assert args.con_proyecto == ['PA217']

    # La orden trae lo suyo o el libro ya no existe: no se completa nada. Un proyecto nuevo sí sigue la cadena con el
    # libro del espacio (004:RF-149, Chincha 2026-12-12).
    for args in (_args(con_proyecto=['PO101']), _args(cargas_nuevas=libro)):
        antes = vars(args).copy()
        assert herramienta.cadena_completa_por_defecto(args, herramienta.Cadena(tmp_path / 'cadena.json')) is None
        assert vars(args) == antes
    libro.unlink()
    args = _args()
    assert herramienta.cadena_completa_por_defecto(args, herramienta.Cadena(tmp_path / 'cadena.json')) is None
    assert args.cargas_nuevas is None and args.con_proyecto is None


def test_004_rf142_un_libro_de_cargas_nuevas_que_no_existe_para_al_empezar(herramienta, tmp_path, capsys):
    # Pisco (2026-12-12): la orden traía un libro antiguo; la cadena calibró minutos y cayó al llegar a las cargas.
    with pytest.raises(SystemExit) as salida:
        herramienta.main(['--espacio', 'E', '--zonal', 'Z', '--demanda-dir', str(tmp_path),
                          '--cargas-nuevas', str(tmp_path / 'no_existe.xlsx'), '--solo-cargas'])
    assert salida.value.code == 2
    assert 'el libro de cargas nuevas no existe' in capsys.readouterr().err


def test_004_rf146_lo_que_no_cuadra_frena_solo_a_su_alimentador(herramienta, monkeypatch):
    """004:RF-146 — Pisco (2026-12-12): PA219 y PO101 no cuadraban y frenaban las obras de los otros 20."""
    monkeypatch.setitem(herramienta.BLOQUE, 'excluidos', {'PA219', 'PO101'})
    assert herramienta.sin_los_de_auditoria_fallida(['AL104', 'PA219', 'PA217', 'PO101']) == ['AL104', 'PA217']


def test_091_rf53_la_cadena_no_arrastra_los_fallidos_de_otra_vez(herramienta, tmp_path):
    """091:RF-53 — PO101 (2026-12-12): sus estudios convergieron y la cadena seguía con «flujo en Con proyecto: no
    converge» de una corrida anterior. Al anotar el paso otra vez, el error y los fallidos viejos no quedan."""
    cadena = herramienta.Cadena(tmp_path / 'c.json')
    cadena.anotar('estudios', 'con_fallos', token='a', fallidos=['flujo en Con proyecto: no converge'])
    cadena.anotar('estudios', 'hecho', token='b', huella='h')
    paso = cadena.paso('estudios')
    assert paso['estado'] == 'hecho' and 'fallidos' not in paso and paso['token'] == 'b'


def test_091_rf54_rf55_el_conversor_revisa_su_resultado_antes_de_cerrar(herramienta, tmp_path, monkeypatch):
    """091:RF-54, 091:RF-55 — Pisco (2026-12-12): terminó «parcial» con AL106 fuera de norma sin obra y PO101 sin cuadrar, y
    nadie lo dijo. El fuera de norma vuelve una vez a su escalera desde sus obras; lo que siga sin cumplir se lista y la
    orden no termina bien. Si cumple tras la vuelta, el sistema queda cerrado."""
    import argparse
    herramienta.CADENA = herramienta.Cadena(tmp_path / 'c.json')
    herramienta.CADENA.anotar('estudios', 'hecho', cuadre=[
        {'alimentador': 'PO101', 'estado': 'no cuadra'}, {'alimentador': 'AL106', 'estado': 'cuadra'}], diagnostico=[
        {'alimentador': 'AL106', 'estado': 'fuera de norma',
         'violaciones': [{'tipo': 'sobrecarga', 'elemento': 'SEC_1'}]},
        {'alimentador': 'PO101', 'estado': 'en norma', 'violaciones': []},
        {'alimentador': 'PA109', 'estado': 'en norma', 'violaciones': []}])
    assert herramienta.pendientes_del_cierre(herramienta.CADENA.paso('estudios'), ['AL106', 'PO101', 'PA109']) == {
        'PO101': 'no cuadra con su máxima', 'AL106': 'fuera de norma (sobrecarga en SEC_1)'}
    llamadas = []
    monkeypatch.setattr(herramienta, 'con_proyecto', lambda web, p, fs, **k: llamadas.append((fs, k['desde_sus_obras'])) or 0)

    def estudios(web, p, fs, est, informe=False):
        herramienta.CADENA.anotar('estudios', 'hecho', cuadre=[], diagnostico=[
            {'alimentador': 'AL106', 'estado': 'en norma', 'violaciones': []}])
        return 0

    monkeypatch.setattr(herramienta, 'estudios_e_informe', estudios)
    args = argparse.Namespace(con_proyecto=['AL106', 'PO101', 'PA109'], estudios=['flujo'], informe=True)
    assert herramienta.cierre_del_sistema(object(), args, 'P', 0) == 0
    assert llamadas == [(['AL106'], True)]
    assert herramienta.CADENA.paso('cierre')['estado'] == 'cerrado'
    # Sin arreglo tras la vuelta: no cerrado, con su motivo, y sin una segunda vuelta.
    herramienta.CADENA.anotar('estudios', 'hecho', cuadre=[{'alimentador': 'PO101', 'estado': 'no cuadra'}],
                              diagnostico=[])
    assert herramienta.cierre_del_sistema(object(), args, 'P', 0) == 1
    assert herramienta.CADENA.paso('cierre')['pendientes'] == {'PO101': 'no cuadra con su máxima'}
    assert len(llamadas) == 1


def test_091_rf56_el_fuera_de_servicio_sin_medicion_no_cuenta_en_el_cierre(herramienta, tmp_path, monkeypatch):
    """091:RF-56 — Pisco (2026-12-12): AL107 y PI101, fuera de servicio por no tener medición de cabecera válida
    (022:RF-112), salían en el cierre como «sin flujo de “Con proyecto”» y el sistema no cerraba. No cuentan: se dicen
    aparte y el cierre se juzga con los que están en servicio."""
    import argparse
    herramienta.CADENA = herramienta.Cadena(tmp_path / 'c.json')
    monkeypatch.setattr(herramienta, 'FUERA_DE_SERVICIO', {'AL107': 'L-AL124: la máxima no tiene un kW positivo'})
    herramienta.CADENA.anotar('estudios', 'hecho', cuadre=[{'alimentador': 'AL106', 'estado': 'cuadra'}], diagnostico=[
        {'alimentador': 'AL107', 'estado': 'sin flujo de «Con proyecto»', 'violaciones': []},
        {'alimentador': 'AL106', 'estado': 'en norma', 'violaciones': []}])
    assert herramienta.pendientes_del_cierre(herramienta.CADENA.paso('estudios'), ['AL106', 'AL107']) == {}
    args = argparse.Namespace(con_proyecto=['AL106', 'AL107'], estudios=['flujo'], informe=True)
    assert herramienta.cierre_del_sistema(object(), args, 'P', 0) == 0
    cierre = herramienta.CADENA.paso('cierre')
    assert cierre['estado'] == 'cerrado' and cierre['fuera_de_servicio'] == ['AL107'] and cierre['alimentadores'] == 1


def test_091_rf57_la_sobrecarga_de_un_transformador_de_sed_es_informativa():
    """091:RF-57 — usuario (2026-12-12): la cargabilidad de los transformadores de las SED solo informa. PA217 (Pisco),
    TR_SE30642 al 102,5 %: el alimentador queda «en norma» con la sobrecarga en ``informativas``; la de un tramo sigue
    decidiendo."""
    from convertersmartgrid.aplicacion import estudios_pf as ep
    from convertersmartgrid.aplicacion.resumen_casos import CASOS, ESTUDIO_DEL_CUADRE, diagnostico_con_proyecto
    lim = ep.LIMITES_POR_DEFECTO
    med = {'converge': True, 'barras': [], 'barras_mt': [],
           'elementos': [('TR_SE1', 'ElmTr2', 102.5), ('SEC_1', 'ElmLne', 101.0)]}
    vs = ep.violaciones(med, lim)
    assert {v['elemento']: v.get('clase') for v in vs} == {'TR_SE1': 'ElmTr2', 'SEC_1': 'ElmLne'}
    base = {'caso': CASOS['con_proyecto'], 'estudio': ESTUDIO_DEL_CUADRE}
    res = [{**base, 'alimentador': 'A', 'converge': True}, {**base, 'alimentador': 'B', 'converge': True}]
    por = {v['elemento']: v for v in vs}
    viol = [{**base, 'alimentador': 'A', **por['SEC_1']}, {**base, 'alimentador': 'B', **por['TR_SE1']}]
    d = {x['alimentador']: x for x in diagnostico_con_proyecto(res, viol, ['A', 'B'])}
    assert d['A']['estado'] == 'fuera de norma' and d['B']['estado'] == 'en norma'
    assert d['B']['informativas'][0]['elemento'] == 'TR_SE1'


def test_091_rf58_la_tension_alta_de_la_propia_set_es_informativa():
    """091:RF-58 — AL209 (Pisco): la SET medía 1,0585 p.u. en el instante de su máxima; lo que no pasa esa tensión (más
    0,005) se informa. Lo que la pasa (bancos del alimentador) sigue contando."""
    from convertersmartgrid.aplicacion.resumen_casos import es_informativa
    v = {'tipo': 'tension_alta', 'valor': 1.0571, 'limite': 1.05}
    assert es_informativa(v, 1.0585)
    assert not es_informativa({**v, 'valor': 1.0700}, 1.0585)
    assert not es_informativa(v, 1.0400)        # la fuente en norma: la tensión alta es del alimentador
    assert not es_informativa(v, None)


def test_028_rf61_la_calibracion_de_antes_de_las_reglas_no_esta_al_dia():
    """028:RF-61 — Nasca (2026-12-12): con la misma huella, la fija liberada por un motivo que ya no libera (039:RF-58) o la cabecera de una central
    sin la tasa en sus zonas (021:RF-91) no están al día; lo demás sí."""
    from convertersmartgrid.presentacion.web.services import calibracion_vigente
    assert calibracion_vigente({'fijas': [{'p_kw': 148.9}], 'cabecera': {'kw': 976.0}}, 976.1, False)
    assert calibracion_vigente({'fijas': [{'p_kw': 148.9}, {'p_kw': 0.0}]}, 976.1, False)    # la fija en 0 vale
    vieja = [{'sed': 'SE70086', 'liberar': True, 'motivos': [{'codigo': 'SIN_CONSUMO'}]}]
    assert not calibracion_vigente({'fijas': []}, 976.1, False, liberadas=vieja)
    vigente = [{'sed': 'S1', 'liberar': True, 'motivos': [{'codigo': 'SUPERA_LA_CABECERA'}]}]
    assert calibracion_vigente({'fijas': []}, 976.1, False, liberadas=vigente)
    assert not calibracion_vigente({'fijas': [], 'cabecera': {'kw': 10861.4}}, 11315.7, True)
    assert calibracion_vigente({'fijas': [], 'cabecera': {'kw': 11320.0}}, 11315.7, True)
    assert calibracion_vigente({'fijas': [], 'cabecera': {'kw': 10861.4}}, 11315.7, False)


def test_022_rf135_la_recalibracion_pone_al_dia_la_red_y_recalibra_solo_por_sus_sed(herramienta):
    """022:RF-135, RF-136 — usuario (2026-12-12): la recalibración pone al día la red solo con una fuente más reciente
    (``actualizar_red_del_proyecto`` responde «al día» si no), y por la red recalibra solo los que movieron SED que
    cuentan; el plan del ajuste lleva esa lista para que la huella no los salte."""
    import inspect

    fuente = inspect.getsource(herramienta.correr)
    rama = fuente[fuente.index('if existia and RECALIBRACION:'):fuente.index('elif existia and not propio_de_digsilent:')]
    assert 'actualizar_red_del_proyecto(web, proyecto)' in rama
    assert "POR_LA_RED[:] = recalibrar_por_la_red(cambios.get('tocados') or {})" in rama
    assert "'recalibrar_por_la_red': list(POR_LA_RED)" in inspect.getsource(herramienta)


def test_091_rf58_la_ultima_calibracion_lleva_la_tension_de_su_fuente():
    """091:RF-58 — Pisco (2026-12-12): la última calibración por alimentador no traía ``tension_fuente`` y el diagnóstico
    juzgaba la tensión alta de AL209 (1,0577 p.u., su SET a 1,0585) como suya; volvía a su escalera."""
    from convertersmartgrid.presentacion.web.services import CLAVES_DEL_CUADRE

    assert 'tension_fuente' in CLAVES_DEL_CUADRE


def test_091_rf60_los_estudios_guardados_sin_la_tension_de_cabecera_se_rehacen(herramienta):
    """091:RF-60 — Pisco (2026-12-22): los estudios guardados no traían ``fuente_pu`` y, con la misma calibración y las
    mismas obras, la cadena los reutilizaba: el diagnóstico seguía dando fuera de norma a PI103 y PI116 por la barra de
    la SET que comparten con PI102. La medida entra en la huella de los estudios: al medir algo nuevo, se rehacen."""
    import inspect

    fuente = inspect.getsource(herramienta.estudios_finales) if hasattr(herramienta, 'estudios_finales') else \
        inspect.getsource(herramienta)
    assert "'medida': MEDIDA_DE_LOS_ESTUDIOS" in fuente
    assert herramienta.MEDIDA_DE_LOS_ESTUDIOS == 'fuente_pu'


def test_004_rf149_sin_libro_propio_usa_el_libro_cargado_en_el_espacio(herramienta, tmp_path):
    """004:RF-149 — Ica (2026-12-12): la cadena del sistema no tenía libro y la recalibración pasó a los estudios sin
    aplicar el bloque, aunque el espacio lo había aplicado a Nasca esa mañana. El libro cargado en la web vale para
    cualquier sistema: se toma el más reciente que exista, y «Con proyecto» va con todos los del sistema."""
    import argparse

    viejo, nuevo = tmp_path / 'viejo.xlsx', tmp_path / 'nuevo.xlsx'
    viejo.write_bytes(b'x')
    nuevo.write_bytes(b'x')
    herramienta.Cadena(tmp_path / 'SISTEMA_A.json').anotar('cargas_nuevas', 'hecho', libro=str(viejo))
    otra = herramienta.Cadena(tmp_path / 'SISTEMA_B.json')
    otra.anotar('cargas_nuevas', 'hecho', libro=str(nuevo))
    otra.datos['pasos']['cargas_nuevas']['fecha'] = '2999-01-01T00:00:00'
    otra.ruta.write_text(__import__('json').dumps(otra.datos), encoding='utf-8')
    herramienta.Cadena(tmp_path / 'SISTEMA_C.json').anotar('cargas_nuevas', 'hecho', libro=str(tmp_path / 'no.xlsx'))
    propia = herramienta.Cadena(tmp_path / 'SISTEMA_ICA.json')
    propia.anotar('calibracion', 'hecho')
    args = argparse.Namespace(recalibracion=True, cargas_nuevas=None, con_proyecto=None, solo_cargas=False)
    aviso = herramienta.cadena_completa_por_defecto(args, propia)
    assert args.cargas_nuevas == nuevo and args.con_proyecto_del_sistema and not args.con_proyecto
    assert 'nuevo.xlsx' in aviso and 'todos los alimentadores del sistema' in aviso

    # Chincha (2026-12-12): un proyecto nuevo, «desde cero con todo el flujo», también toma el libro del espacio.
    args = argparse.Namespace(recalibracion=False, cargas_nuevas=None, con_proyecto=None, solo_cargas=False)
    aviso = herramienta.cadena_completa_por_defecto(args, herramienta.Cadena(tmp_path / 'SISTEMA_CHINCHA.json'))
    assert args.cargas_nuevas == nuevo and args.con_proyecto_del_sistema and 'nuevo.xlsx' in aviso
    dado = argparse.Namespace(recalibracion=False, cargas_nuevas=viejo, con_proyecto=None, solo_cargas=False)
    assert herramienta.cadena_completa_por_defecto(dado, propia) is None and dado.cargas_nuevas == viejo

    vacia = tmp_path / 'vacia'
    vacia.mkdir()
    args = argparse.Namespace(recalibracion=True, cargas_nuevas=None, con_proyecto=None, solo_cargas=False)
    assert herramienta.cadena_completa_por_defecto(args, herramienta.Cadena(vacia / 'SISTEMA_X.json')) is None
    assert args.cargas_nuevas is None


def test_018_rf26_la_relectura_de_proyectos_no_se_repite_si_ya_ve_el_proyecto(herramienta):
    """018:RF-26 — Ica (2026-12-13), usuario: «una sola lectura». La lista guardada de la web ya trae el proyecto: no se
    vuelve a leer DIgSILENT (5 minutos por vuelta); sin él, sí."""
    web = WebFalsa()
    web.proyectos_pf = [{'name': 'P_PISCO', 'binding': {'project': 'P_PISCO'}}]
    assert herramienta._ya_visto(web, 'P_PISCO')
    assert not herramienta._ya_visto(web, 'P_NUEVO')
    assert not herramienta._ya_visto(web, None)
    assert ('POST', '/powerfactory/projects') not in web.llamadas