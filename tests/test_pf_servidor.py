"""Spec 019, RF-7 a RF-9 — proceso que mantiene DIgSILENT abierto y su cliente, sin DIgSILENT."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.adaptadores import carpeta_pf, pf_arnes, powerfactory_env

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture
def cola(tmp_path, monkeypatch):
    monkeypatch.setenv(pf_arnes.VARIABLE_TURNO, str(tmp_path / 'turno'))
    monkeypatch.setenv(pf_arnes.VARIABLE_COLA, str(tmp_path / 'cola'))
    # 019:RF-29 mide la memoria del proceso que sirve, que aquí es pytest: en la suite completa (09-12, puerta) pasaba
    # del tope tras la primera orden y la segunda se quedaba en la cola. El reciclado lo prueba su propia prueba.
    monkeypatch.setenv('CSG_PF_MEMORIA_MAX_MB', str(10**9))
    (tmp_path / 'cola').mkdir()
    return tmp_path / 'cola'


@pytest.fixture
def servidor():
    return cargar_herramienta('pf_servidor.py', 'pf_servidor_prueba', tools_en_path=True)


@pytest.fixture
def cliente():
    return cargar_herramienta('pf_cliente.py', 'pf_cliente_prueba', tools_en_path=True)


class Reloj:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def dormir(self, s):
        self.t += s


def _orden(cola, ident, guion='verificar_pf.py', argv=()):
    (cola / f'{ident}.orden.json').write_text(json.dumps(
        {'id': ident, 'guion': guion, 'argv': list(argv)}), encoding='utf-8')


def test_dos_ordenes_con_una_sola_conexion_y_cierre_por_inactividad(cola, servidor, monkeypatch):
    """019:RF-7 / 019:RF-8 — el servidor atiende las órdenes en su proceso con su conexión
    (el guion no vuelve a conectar) y, sin órdenes 2 minutos, se cierra."""
    conexiones = []
    app = SimpleNamespace(GetCurrentUser=lambda: SimpleNamespace(loc_name='Operador'))
    pf_arnes.compartir_app(app)

    def main(argv):
        conexiones.append(pf_arnes.conectar('verificar_pf.py') is app)
        print('trabajando', *argv)
        return 7

    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=main))
    _orden(cola, 'a', argv=['--plan', 'p1'])
    _orden(cola, 'b', argv=['--plan', 'p2'])
    reloj = Reloj()
    try:
        assert servidor.servir(120.0, reloj=reloj, dormir=reloj.dormir) == 0
    finally:
        pf_arnes.compartir_app(None)
    assert conexiones == [True, True]
    for ident, plan in (('a', 'p1'), ('b', 'p2')):
        log = (cola / f'{ident}.log').read_text(encoding='utf-8')
        assert 'proceso que se queda abierto' in log and f'trabajando --plan {plan}' in log
        assert json.loads((cola / f'{ident}.fin.json').read_text())['codigo'] == 7
    assert reloj.t >= 120.0 and not list(cola.glob('*.orden.json'))


def test_la_orden_de_un_cliente_muerto_se_descarta(cola, servidor, monkeypatch, capsys):
    """019:RF-17 — la orden que dejó un cliente ya cortado no se ejecuta: la del cliente
    vivo, que esperaba detrás, se atiende enseguida."""
    atendidas = []
    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(
        main=lambda argv: atendidas.append(argv[0]) or 0))
    (cola / 'a.orden.json').write_text(json.dumps(
        {'id': 'a', 'guion': 'pf_proyectos.py', 'argv': ['huerfana'], 'cliente': 111}))
    (cola / 'b.orden.json').write_text(json.dumps(
        {'id': 'b', 'guion': 'pf_proyectos.py', 'argv': ['viva'], 'cliente': 222}))
    reloj = Reloj()
    assert servidor.servir(1.0, reloj=reloj, dormir=reloj.dormir,
                           vivo=lambda pid: pid == 222) == 0
    assert atendidas == ['viva']
    assert not (cola / 'a.log').exists() and not list(cola.glob('a.*'))
    assert 'Orden a descartada' in capsys.readouterr().out


def test_una_orden_que_revienta_no_tumba_el_servidor(cola, servidor, monkeypatch):
    """019:RF-8 — un guion que lanza una excepción da código 1 con su traza; el servidor sigue."""
    def main(argv):
        raise RuntimeError('fallo del guion')

    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=main))
    _orden(cola, 'x')
    assert servidor.atender({'id': 'x', 'guion': 'verificar_pf.py', 'argv': []}, cola) == 1
    assert 'fallo del guion' in (cola / 'x.log').read_text(encoding='utf-8')


def test_el_servidor_solo_atiende_sus_guiones(servidor):
    """019:RF-7 — la aceptación y otros guiones siguen en su propio proceso."""
    with pytest.raises(ValueError, match='no atiende'):
        servidor._cargar('powerfactory_acceptance.py')


def test_todo_guion_que_conecta_va_por_el_servidor():
    """019:RF-7 — un guion con ``conectar`` y ``main`` fuera de la lista cierra el servidor y
    abre DIgSILENT por su cuenta (2026-10-23: la lectura del gemelo tras cada ajuste de
    AL195 + AL198 sumaba 2,5 min, y la acción siguiente volvía a esperar 73 s de conexión)."""
    con_conexion = {p.name for p in (RAIZ / 'tools').glob('*.py')
                    if "conectar('" in (texto := p.read_text(encoding='utf-8'))
                    and 'def main(' in texto}
    assert con_conexion - pf_arnes.GUIONES_SERVIBLES - pf_arnes.GUIONES_EN_SU_PROCESO == set()
    # 064:RF-1: los que corren en su propio proceso conectan igual por el arnés.
    assert pf_arnes.GUIONES_EN_SU_PROCESO <= con_conexion


class _Obj:
    """Objeto de DIgSILENT del doble: nombre, ``Activate``/``Deactivate`` y ruta completa."""

    def __init__(self, app, tipo, nombre, **atributos):
        self.app, self.tipo, self.loc_name = app, tipo, nombre
        self.__dict__.update(atributos)

    def GetFullName(self):
        return f'{self.tipo}/{self.loc_name}'

    def Activate(self):
        if self.tipo == 'caso':
            self.app.caso = self
        elif self.tipo == 'esc':
            self.app.esc = self
        else:
            self.app.var.add(self.loc_name)
        return 0

    def Deactivate(self):
        if self.tipo == 'esc':
            self.app.esc = None
        else:
            self.app.var.discard(self.loc_name)
        return 0


class _App:
    """Doble de la API con proyecto, caso (con hora), escenario y variaciones activos."""

    def __init__(self):
        self.prj = _Obj(self, 'prj', 'SM298')
        self.casos = {n: _Obj(self, 'caso', n, iStudyTime=1000) for n in ('Sin', 'Con')}
        self.escs = {n: _Obj(self, 'esc', n) for n in ('Sin', 'Con')}
        self.vars = {n: _Obj(self, 'var', n) for n in ('Bancos', 'Obra')}
        self.caso, self.esc, self.var = self.casos['Sin'], self.escs['Sin'], {'Bancos'}

    def GetActiveProject(self):
        return self.prj

    def GetActiveStudyCase(self):
        return self.caso

    def GetActiveScenario(self):
        return self.esc

    def GetActiveNetworkVariations(self):
        return [self.vars[n] for n in sorted(self.var)]


def _desordenar(app):
    app.casos['Con'].Activate()
    app.casos['Con'].iStudyTime = 1000 - 10**6
    app.escs['Con'].Activate()
    app.vars['Obra'].Activate()
    app.vars['Bancos'].Deactivate()


def test_una_orden_que_falla_deja_el_estado_como_lo_encontro(cola, servidor, monkeypatch):
    """064:RF-4, 064:RF-5, 064:RF-6 — caso, hora, escenario y variaciones vuelven a los de antes, y el
    registro de la orden lo dice (011:RF-26: el optimizador dejaba la hora 1e6 s atrás)."""
    app = _App()

    def main(argv):
        _desordenar(app)
        raise RuntimeError('fallo a mitad')

    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=main))
    assert servidor.atender({'id': 'f', 'guion': 'estudios_pf.py', 'argv': []}, cola, app=app) == 1
    assert app.caso is app.casos['Sin'] and app.esc is app.escs['Sin'] and app.var == {'Bancos'}
    assert app.casos['Con'].iStudyTime == 1000 - 10**6          # la hora es la del caso de antes
    assert app.casos['Sin'].iStudyTime == 1000
    log = (cola / 'f.log').read_text(encoding='utf-8')
    assert 'fallo a mitad' in log and 'como estaba al empezar' in log
    assert '«Sin» activo de nuevo' in log and 'Obra' in log and 'Bancos' in log


def test_la_hora_movida_en_el_mismo_caso_se_repone(cola, servidor, monkeypatch):
    """064:RF-5 — con un código distinto de 0 (sin excepción) también."""
    app = _App()

    def main(argv):
        app.caso.iStudyTime = 5
        return 2

    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=main))
    assert servidor.atender({'id': 'h', 'guion': 'estudios_pf.py', 'argv': []}, cola, app=app) == 2
    assert app.casos['Sin'].iStudyTime == 1000
    assert 'hora de estudio repuesta a 1000' in (cola / 'h.log').read_text(encoding='utf-8')


def test_una_orden_que_termina_bien_deja_lo_que_hizo(cola, servidor, monkeypatch):
    """064 fuera de alcance — el caso que deja activo una orden buena lo usa la siguiente."""
    app = _App()

    def main(argv):
        _desordenar(app)
        return 0

    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=main))
    assert servidor.atender({'id': 'b', 'guion': 'estudios_pf.py', 'argv': []}, cola, app=app) == 0
    assert app.caso is app.casos['Con'] and app.var == {'Obra'}


def test_otro_proyecto_activo_no_se_toca(cola, servidor, monkeypatch):
    """064:RF-5 — si la orden fallida cambió de proyecto, su estado no es el de la foto."""
    app = _App()
    otro = _Obj(app, 'prj', 'NA295')

    def main(argv):
        app.prj = otro
        app.casos['Con'].Activate()
        return 1

    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=main))
    servidor.atender({'id': 'p', 'guion': 'estudios_pf.py', 'argv': []}, cola, app=app)
    assert app.caso is app.casos['Con']


def test_064_rf11_la_orden_que_falla_conserva_lo_que_declaro(cola, servidor, monkeypatch):
    """064:RF-11 / 083:RF-29 — la calibración termina con 2 tras grabar el reparto (015:RF-69) y declara ``SED_NTP_``: el
    servidor repone lo demás y la deja activa. El 2026-11-20 la apagaba y el proyecto dejaba de converger."""
    from convertersmartgrid.adaptadores import pf_estado

    assert hasattr(pf_estado, 'conservar_tras_fallo'), 'la orden no tiene por dónde declarar qué conservar'
    app = _App()
    app.vars['SED_NTP_P'] = _Obj(app, 'var', 'SED_NTP_P')

    def main(argv):
        app.vars['SED_NTP_P'].Activate()
        app.vars['Obra'].Activate()
        pf_estado.conservar_tras_fallo(['SED_NTP_P', 'Fichas_P'])
        return 2

    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=main))
    assert servidor.atender({'id': 'c', 'guion': 'ajuste_cabecera_pf.py', 'argv': []}, cola, app=app) == 2
    assert app.var == {'Bancos', 'SED_NTP_P'}, 'Obra vuelve a apagarse; SED_NTP_P se queda'
    log = (cola / 'c.log').read_text(encoding='utf-8')
    assert 'variaciones desactivadas: Obra' in log and 'se quedan activas' in log and 'SED_NTP_P' in log
    assert pf_estado.pedidos_de_conservar() == [], 'la declaración es de esa orden'


def test_064_rf11_conserva_solo_en_la_orden_que_lo_declara(cola, servidor, monkeypatch):
    """064:RF-11 / 064:RF-5 — lo declarado en una orden no vale para la siguiente: sin declaración se restituye todo."""
    from convertersmartgrid.adaptadores import pf_estado

    assert hasattr(pf_estado, 'conservar_tras_fallo'), 'la orden no tiene por dónde declarar qué conservar'
    app = _App()
    app.vars['SED_NTP_P'] = _Obj(app, 'var', 'SED_NTP_P')
    pedidos = iter([lambda: pf_estado.conservar_tras_fallo(['SED_NTP_P']) or 0,
                    lambda: app.vars['SED_NTP_P'].Activate() or 2])

    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=lambda argv: next(pedidos, lambda: 0)()))
    assert servidor.atender({'id': 'a', 'guion': 'ajuste_cabecera_pf.py', 'argv': []}, cola, app=app) == 0
    assert servidor.atender({'id': 'b', 'guion': 'ajuste_cabecera_pf.py', 'argv': []}, cola, app=app) == 2
    assert app.var == {'Bancos'}


def test_064_rf11_restituir_con_conservar_acepta_la_copia_renombrada():
    """064:RF-11 / 064:RF-10 — ``SED_NTP_P(1)``, como la renombra DIgSILENT, también se conserva y la foto final cuadra."""
    from convertersmartgrid.adaptadores import pf_estado

    app = _App()
    app.vars['SED_NTP_P(1)'] = _Obj(app, 'var', 'SED_NTP_P(1)')
    foto = pf_estado.fotografiar(app)
    app.vars['SED_NTP_P(1)'].Activate()
    app.vars['Obra'].Activate()
    assert 'conservar' in pf_estado.restituir.__code__.co_varnames, 'restituir no recibe qué conservar'
    hecho = pf_estado.restituir(app, foto, conservar=['SED_NTP_P'])
    assert app.var == {'Bancos', 'SED_NTP_P(1)'}
    assert any('se quedan activas' in h and 'SED_NTP_P(1)' in h for h in hecho)


def test_si_restituir_falla_se_anota_y_el_servidor_sigue(cola, servidor, monkeypatch):
    """064:RF-7 — una restitución que revienta no tumba la orden ni el servidor."""
    app = _App()

    def main(argv):
        app.casos['Con'].Activate()
        return 1

    def roto():
        raise RuntimeError('la API no responde')

    app.casos['Sin'].Activate = roto
    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=main))
    assert servidor.atender({'id': 'r', 'guion': 'estudios_pf.py', 'argv': []}, cola, app=app) == 1
    log = (cola / 'r.log').read_text(encoding='utf-8')
    assert 'no se pudo restituir' in log and 'la API no responde' in log


def test_el_cliente_reescribe_la_salida_y_devuelve_el_codigo(cola, cliente, servidor, monkeypatch):
    """019:RF-7 — la web ve la salida del guion línea a línea y su código, como si lo lanzara."""
    monkeypatch.setattr(pf_arnes, 'servidor_vivo', lambda ruta=None: {'pid': 1})
    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(
        main=lambda argv: print('Conectado a DIgSILENT como X.', 'linea', *argv) or 2))
    hilo = threading.Thread(target=servidor.servir, args=(1.5,), daemon=True)
    hilo.start()
    salida = []
    monkeypatch.setattr(sys.stdout, 'write', lambda s: salida.append(s) or len(s))
    codigo = cliente.enviar('verificar_pf.py', ['--plan', 'p'], cola)
    hilo.join(timeout=10)
    assert codigo == 2 and 'linea --plan p' in ''.join(salida)
    assert not list(cola.glob('*.log')) and not list(cola.glob('*.fin.json'))


def test_el_cliente_avisa_si_el_servidor_muere(cola, cliente, monkeypatch, capsys):
    """019:RF-8 — sin servidor vivo a mitad de la orden, error y código 3."""
    monkeypatch.setattr(pf_arnes, 'servidor_vivo', lambda ruta=None: None)

    def tomada(c):                          # el servidor la tomó y murió a mitad
        for o in c.glob('*.orden.json'):
            o.replace(o.with_name(o.name.replace('.orden.json', '.en_curso.json')))
        return True

    assert cliente.enviar('verificar_pf.py', [], cola, dormir=lambda s: None,
                          asegurar=tomada) == 3
    assert 'terminó sin acabar la orden' in capsys.readouterr().out


def test_orden_en_la_cola_de_un_servidor_que_se_cerro_arranca_otro(cola, cliente, servidor,
                                                                   monkeypatch):
    """019:RF-22 — el servidor se cerró por inactividad justo al dejar la orden: el cliente
    arranca otro en vez de fallar; si no puede, código 3 y la orden se retira."""
    vivo = {'servidor': None}
    arrancados = []
    monkeypatch.setattr(pf_arnes, 'servidor_vivo', lambda ruta=None: vivo['servidor'])
    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(
        main=lambda argv: print('hecho') or 0))

    def asegurar(c):
        arrancados.append(1)
        vivo['servidor'] = {'pid': 1}
        threading.Thread(target=servidor.servir, args=(1.0,), daemon=True).start()
        return True

    assert cliente.enviar('verificar_pf.py', [], cola, asegurar=asegurar) == 0
    assert arrancados == [1]
    vivo['servidor'] = None
    assert cliente.enviar('verificar_pf.py', [], cola, dormir=lambda s: None,
                          asegurar=lambda c: False) == 3
    assert not list(cola.glob('*.orden.json'))


def test_el_cliente_dice_que_espera_detras_de_otra_orden(cola, cliente, monkeypatch, capsys):
    """019:RF-22 — con su orden en fila tras la de otro, lo dice (la web no lo corta)."""
    monkeypatch.setattr(pf_arnes, 'servidor_vivo', lambda ruta=None: {'pid': 1})
    (cola / 'otra.en_curso.json').write_text(json.dumps({'guion': 'ajuste_cabecera_pf.py'}))
    reloj = Reloj()

    def dormir(s):
        reloj.dormir(s)
        if reloj.t > 3:                      # el servidor acaba la otra y atiende esta
            (cola / 'otra.en_curso.json').unlink(missing_ok=True)
            for o in cola.glob('*.orden.json'):
                ident = o.name[:-len('.orden.json')]
                o.unlink()
                (cola / f'{ident}.fin.json').write_text('{"codigo": 0}')

    assert cliente.enviar('verificar_pf.py', [], cola, dormir=dormir, reloj=reloj,
                          ident='mia') == 0
    salida = capsys.readouterr().out
    assert 'atiende otra orden (ajuste_cabecera_pf.py)' in salida
    assert salida.count('atiende otra orden') == 1, 'sin repetir el aviso a cada vuelta'


def test_el_servidor_arranca_con_la_cola_limpia(cola, servidor):
    """019:RF-21 — la orden que dejó a medias el servidor anterior acaba con código 3 para
    su cliente; los restos de más de un día se borran; una orden ilegible no lo tumba."""
    (cola / 'medias.en_curso.json').write_text('{}')
    antiguo = time.time() - servidor.RESTOS_S - 60
    for viejo in ('a.log', 'a.fin.json', 'b.tmp', 'servidor.log'):
        (cola / viejo).write_text('x')
        os.utime(cola / viejo, (antiguo, antiguo))
    (cola / 'reciente.log').write_text('x')
    servidor.limpiar_cola(cola)
    assert json.loads((cola / 'medias.fin.json').read_text())['codigo'] == 3
    assert 'murió a mitad' in (cola / 'medias.log').read_text(encoding='utf-8')
    assert not any((cola / n).exists()
                   for n in ('a.log', 'a.fin.json', 'b.tmp', 'medias.en_curso.json'))
    assert (cola / 'servidor.log').exists() and (cola / 'reciente.log').exists()

    (cola / 'rota.orden.json').write_text('{no es json')
    reloj = Reloj()
    assert servidor.servir(1.0, reloj=reloj, dormir=reloj.dormir) == 0
    assert not list(cola.glob('rota.*'))


def test_el_servidor_no_cuelga_del_cliente(cola, cliente, tmp_path, monkeypatch):
    """019:RF-20 — el servidor arranca fuera del árbol del cliente: ``taskkill /T`` sobre un
    cliente cortado no se lleva la orden que atiende para otro."""
    falso = tmp_path / 'herramientas'
    falso.mkdir()
    (falso / pf_arnes.SERVIDOR).write_text('import time\ntime.sleep(60)\n', encoding='utf-8')
    monkeypatch.setattr(cliente, 'HERE', falso)
    proceso = cliente._lanzar_servidor(cola)
    try:
        assert proceso.poll() is None
        padres = {p['pid']: p['ppid'] for p in powerfactory_env.procesos()}
        cadena, pid = [], proceso.pid
        while pid in padres and pid not in cadena:
            cadena.append(pid)
            pid = padres[pid]
        assert os.getpid() not in cadena, 'el servidor sigue colgando de este proceso'
    finally:
        powerfactory_env.terminar_arbol(proceso.pid)


def test_asegurar_servidor_lo_arranca_o_espera_su_turno(cola, cliente, monkeypatch, capsys):
    """019:RF-2 / 019:RF-7 — con el turno libre arranca el servidor; con el turno de otro
    proceso vivo, espera diciendo quién y se rinde al límite."""
    vivo = {'servidor': None}
    lanzados = []

    def lanzar(c):
        lanzados.append(c)
        vivo['servidor'] = {'pid': 1, 'guion': pf_arnes.SERVIDOR, 'codigo': pf_arnes.carpeta_del_codigo(cliente.__file__)}
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr(pf_arnes, 'servidor_vivo', lambda ruta=None: vivo['servidor'])
    reloj = Reloj()
    assert cliente.asegurar_servidor(cola, lanzar=lanzar, reloj=reloj, dormir=reloj.dormir)
    assert len(lanzados) == 1

    vivo['servidor'] = None
    turno = Path(os.environ[pf_arnes.VARIABLE_TURNO])
    turno.write_text(json.dumps({'pid': os.getpid(), 'guion': 'obras_pf.py', 'desde': '17:00'}))
    reloj = Reloj()
    assert not cliente.asegurar_servidor(cola, 60.0, lanzar=lanzar, reloj=reloj,
                                         dormir=reloj.dormir)
    salida = capsys.readouterr().out
    assert 'ocupado por obras_pf.py' in salida and 'sigue ocupado' in salida
    assert len(lanzados) == 1, 'con el turno de otro no se arranca otro servidor'


def test_el_proyecto_activo_no_se_vuelve_a_activar(monkeypatch):
    """019:RF-7 — en el servidor, el proyecto de la orden anterior sigue activo."""
    activaciones = []
    proyecto = SimpleNamespace(GetFullName=lambda: r'\U\C\P.IntPrj',
                               Activate=lambda: activaciones.append(1))
    monkeypatch.setattr(carpeta_pf, 'buscar_proyecto', lambda app, ruta, carpeta: proyecto)
    app = SimpleNamespace(GetActiveProject=lambda: None)
    assert carpeta_pf.activar_proyecto(app, 'P', 'C') is proyecto and activaciones == [1]
    app = SimpleNamespace(GetActiveProject=lambda: proyecto)
    assert carpeta_pf.activar_proyecto(app, 'P', 'C') is proyecto and activaciones == [1]


def test_el_servidor_no_es_un_huerfano_que_cerrar():
    """019:RF-7 — vive sin su cliente a propósito: la limpieza de huérfanos no lo cierra."""
    lista = [{'pid': 10, 'ppid': 999, 'name': 'python.exe',
              'cmd': r'python D:\x\tools\pf_servidor.py'},
             {'pid': 11, 'ppid': 999, 'name': 'python.exe', 'cmd': r'python D:\x\tools\obras_pf.py'}]
    huerfanos = powerfactory_env.guiones_pf_huerfanos(lista, {'pf_servidor.py', 'obras_pf.py'}, 1)
    assert [h['pid'] for h in huerfanos] == [11]


def test_la_web_manda_los_guiones_al_servidor(cola, monkeypatch):
    """019:RF-7 — ``run_process`` lanza el cliente en lugar del guion; ``CSG_PF_SERVIDOR=0``
    lo apaga."""
    from test_carpeta_pf import _contexto_real

    monkeypatch.setattr(powerfactory_env, 'cerrar_guiones_pf_huerfanos', lambda guiones: [])
    ctx, registro = _contexto_real()
    guion = str(RAIZ / 'tools' / 'verificar_pf.py')
    env = {**os.environ, 'PF_PYTHON': 'x'}
    for apagado, esperado in (('0', 'verificar_pf.py --help'), ('1', 'pf_cliente.py')):
        env['CSG_PF_SERVIDOR'] = apagado
        ctx.run_process([sys.executable, guion, '--help'], env=env, limite_arranque_s=60)
        assert any(l.startswith('$ ') and esperado in l for l in registro), (apagado, registro)


def test_orden_cortada_cierra_el_servidor(tmp_path, monkeypatch):
    """019:RF-9 — si la web corta la orden (límite o cancelación), cierra también el proceso
    de DIgSILENT que la atendía."""
    from test_carpeta_pf import _contexto_real
    from convertersmartgrid.presentacion.web.jobs import TIEMPO_AGOTADO

    monkeypatch.setattr(powerfactory_env, 'cerrar_guiones_pf_huerfanos', lambda guiones: [])
    cerrados = []
    monkeypatch.setattr(pf_arnes, 'cerrar_servidor',
                        lambda orden=None: cerrados.append(orden) or {'pid': 1})
    (tmp_path / 'verificar_pf.py').write_text('', encoding='utf-8')
    (tmp_path / 'pf_cliente.py').write_text(
        "import time\nprint('Conectado', flush=True)\ntime.sleep(60)\n", encoding='utf-8')
    ctx, registro = _contexto_real()
    rc = ctx.run_process([sys.executable, str(tmp_path / 'verificar_pf.py')],
                         env={**os.environ, 'PF_PYTHON': 'x', 'CSG_PF_SERVIDOR': '1'},
                         limite_s=2)
    assert rc == TIEMPO_AGOTADO and len(cerrados) == 1 and cerrados[0]
    assert any('Se cierra el proceso de DIgSILENT' in l for l in registro)


def test_el_reintento_vuelve_a_pasar_por_el_servidor(tmp_path, monkeypatch):
    """019:RF-20 — el reintento de la web tras un guion mudo usa la orden original: vuelve
    al cliente con otra orden y, si también se corta, cierra el servidor colgado."""
    from test_carpeta_pf import _contexto_real
    from convertersmartgrid.presentacion.web import jobs

    monkeypatch.setattr(powerfactory_env, 'cerrar_guiones_pf_huerfanos', lambda guiones: [])
    monkeypatch.setattr(powerfactory_env, 'powerfactory_abierto', lambda: [])
    monkeypatch.setattr(jobs, 'LIMITE_ARRANQUE_PF_S', 1.0)
    cerrados = []
    monkeypatch.setattr(pf_arnes, 'cerrar_servidor',
                        lambda orden=None: cerrados.append(orden) or None)
    (tmp_path / 'verificar_pf.py').write_text('', encoding='utf-8')
    (tmp_path / 'pf_cliente.py').write_text('import time\ntime.sleep(60)\n', encoding='utf-8')
    ctx, registro = _contexto_real()
    with pytest.raises(jobs.PowerFactorySinRespuesta):
        ctx.run_process([sys.executable, str(tmp_path / 'verificar_pf.py')],
                        env={**os.environ, 'PF_PYTHON': 'x', 'CSG_PF_SERVIDOR': '1'})
    lanzados = [l for l in registro if l.startswith('$ ')]
    assert len(lanzados) == 2 and all('pf_cliente.py' in l for l in lanzados)
    assert 'pf_cliente.py' not in lanzados[1].split('pf_cliente.py', 1)[1]
    assert len(cerrados) == 2 and cerrados[0] != cerrados[1]


def test_el_servidor_se_cierra_si_otro_pide_el_motor(cola, servidor):
    """019:RF-14 — sin órdenes y con el pedido de cierre, el servidor termina enseguida y se
    lo dice; un pedido viejo de antes de arrancar no lo cierra."""
    reloj = Reloj()
    (cola / pf_arnes.CIERRE).write_text('1')

    def dormir(s):
        reloj.dormir(s)
        if reloj.t >= 5 and not (cola / pf_arnes.CIERRE).exists() and reloj.t < 6:
            (cola / pf_arnes.CIERRE).write_text('2')

    assert servidor.servir(120.0, reloj=reloj, dormir=dormir) == 0
    assert 5 <= reloj.t < 120, 'no espera la inactividad'
    assert not (cola / pf_arnes.CIERRE).exists()


def test_cada_orden_recarga_lo_que_importa_de_tools(servidor, tmp_path):
    """019:RF-26 — un módulo de tools/ importado por el guion no se queda el de la primera orden."""
    import sys

    carpeta = tmp_path / 'tools'
    carpeta.mkdir()
    (carpeta / 'ayuda_prueba_019.py').write_text('VALOR = 1\n', encoding='utf-8')
    sys.path.insert(0, str(carpeta))
    try:
        import ayuda_prueba_019
        assert ayuda_prueba_019.VALOR == 1
        assert 'ayuda_prueba_019' in servidor._olvidar_modulos_de_tools(carpeta.resolve())
        (carpeta / 'ayuda_prueba_019.py').write_text('VALOR = 222\n', encoding='utf-8')
        import ayuda_prueba_019 as otra
        assert otra.VALOR == 222
    finally:
        sys.path.remove(str(carpeta))
        sys.modules.pop('ayuda_prueba_019', None)



def _orden_que_cambia_y_falla(app):
    def main(argv):
        app.casos['Con'].Activate()
        app.casos['Con'].iStudyTime = 777
        app.escs['Con'].Activate()
        app.vars['Obra'].Activate()
        return 1
    return main


@pytest.mark.parametrize('que', ['caso', 'escenario', 'variacion', 'caso_mudo'])
def test_una_restitucion_que_no_surte_efecto_no_se_anuncia(cola, servidor, monkeypatch, que):
    """064:RF-10 — la API señala el fallo con el retorno (``Activate`` ≠ 0) o no cambia nada:
    no se anuncia «activo de nuevo», la hora no cae en otro caso y el registro dice qué falta
    (auditoría del 2026-11-02, H1: «Con» quedaba con la hora de «Sin»)."""
    app = _App()
    if que == 'caso':
        app.casos['Sin'].Activate = lambda: 1
    elif que == 'caso_mudo':
        app.casos['Sin'].Activate = lambda: 0              # dice que sí y no cambia nada
    elif que == 'escenario':
        app.escs['Sin'].Activate = lambda: 1
    else:
        app.vars['Obra'].Deactivate = lambda: 1
    monkeypatch.setattr(servidor, '_cargar',
                        lambda guion: SimpleNamespace(main=_orden_que_cambia_y_falla(app)))
    assert servidor.atender({'id': 'n', 'guion': 'estudios_pf.py', 'argv': []}, cola, app=app) == 1
    log = (cola / 'n.log').read_text(encoding='utf-8')
    assert 'no se pudo restituir' in log and 'la orden falló' in log, log
    assert 'se deja DIgSILENT como estaba' not in log, 'no se anuncia lo que no pasó'
    if que in ('caso', 'caso_mudo'):
        assert app.caso is app.casos['Con'] and app.casos['Con'].iStudyTime == 777
        assert '«Sin» activo de nuevo' not in log and 'No se escribió ninguna hora' in log
    elif que == 'escenario':
        assert 'escenario' in log
    else:
        assert 'Obra' in log
    assert json.loads((cola / 'n.fin.json').read_text())['codigo'] == 1


def test_fotografiar_distingue_sin_proyecto_de_un_fallo_de_lectura():
    """064:RF-9 — sin proyecto activo no hay foto; una lectura que falla es otra cosa."""
    from convertersmartgrid.adaptadores import pf_estado

    app = _App()
    app.prj = None
    assert pf_estado.fotografiar(app) is None
    app = _App()

    def roto():
        raise RuntimeError('fallo al leer el escenario')

    app.GetActiveScenario = roto
    with pytest.raises(pf_estado.FotoFallida, match='fallo al leer el escenario'):
        pf_estado.fotografiar(app)


def test_un_fallo_al_fotografiar_cierra_la_orden_y_la_siguiente_se_atiende(cola, servidor, monkeypatch):
    """064:RF-9 — la foto que falla no deja la orden sin ``.fin.json`` ni tumba el servidor: la
    orden se atiende con su aviso y la siguiente de la cola también (auditoría del 2026-11-02, H2)."""
    app = _App()
    estado = {'roto': True}
    leer = app.GetActiveScenario

    def escenario():
        if estado['roto']:
            raise RuntimeError('fallo al fotografiar escenario')
        return leer()

    app.GetActiveScenario = escenario
    hechas = []

    def main(argv):
        hechas.append(argv[0])
        estado['roto'] = False
        return 0

    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=main))
    pf_arnes.compartir_app(app)
    _orden(cola, 'a', argv=['primera'])
    _orden(cola, 'b', argv=['segunda'])
    reloj = Reloj()
    try:
        assert servidor.servir(120.0, reloj=reloj, dormir=reloj.dormir) == 0
    finally:
        pf_arnes.compartir_app(None)
    assert hechas == ['primera', 'segunda']
    registro = (cola / 'a.log').read_text(encoding='utf-8')
    assert 'fallo al fotografiar escenario' in registro and 'no se podrá restituir el estado' in registro
    for ident in ('a', 'b'):
        assert json.loads((cola / f'{ident}.fin.json').read_text())['codigo'] == 0


def test_si_atender_revienta_la_orden_se_cierra_y_el_servidor_sigue(cola, servidor, monkeypatch):
    """064:RF-9 — un fallo fuera de la orden (el registro no se puede abrir) no tumba la cola:
    la orden queda cerrada y la siguiente se atiende."""
    hechas = []
    monkeypatch.setattr(servidor, '_cargar',
                        lambda guion: SimpleNamespace(main=lambda argv: hechas.append(argv[0]) or 0))
    real = servidor.atender

    def atender(orden, cola_, app=None):
        if orden['id'] == 'a':
            raise OSError('disco lleno')
        return real(orden, cola_, app=app)

    monkeypatch.setattr(servidor, 'atender', atender)
    _orden(cola, 'a', argv=['primera'])
    _orden(cola, 'b', argv=['segunda'])
    reloj = Reloj()
    assert servidor.servir(120.0, reloj=reloj, dormir=reloj.dormir) == 0
    assert hechas == ['segunda'] and (cola / 'b.fin.json').exists()


def test_la_orden_de_otro_codigo_vuelve_a_la_cola_y_el_servidor_se_cierra(cola, servidor, monkeypatch, capsys):
    """019:RF-27 — Pisco, 2026-11-03: la calibración corrió con el servidor de otro worktree, sin sus correcciones."""
    atendidas = []
    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=lambda argv: atendidas.append(guion) or 0))
    (cola / 'a.orden.json').write_text(json.dumps(
        {'id': 'a', 'guion': 'pf_proyectos.py', 'argv': [], 'raiz': 'D:/otro/worktree/tools'}))
    reloj = Reloj()
    assert servidor.servir(1.0, reloj=reloj, dormir=reloj.dormir) == 0
    assert atendidas == [] and (cola / 'a.orden.json').exists() and not (cola / 'a.en_curso.json').exists()
    salida = capsys.readouterr().out
    assert 'esta orden espera para correr con' in salida and 'RF-' not in salida

    propio = pf_arnes.carpeta_del_codigo(servidor.__file__)
    (cola / 'a.orden.json').write_text(json.dumps({'id': 'a', 'guion': 'pf_proyectos.py', 'argv': [], 'raiz': propio}))
    reloj = Reloj()
    assert servidor.servir(1.0, reloj=reloj, dormir=reloj.dormir) == 0
    assert atendidas == ['pf_proyectos.py']


def test_el_cliente_no_usa_el_servidor_de_otro_codigo(cola, cliente, monkeypatch, capsys):
    """019:RF-27 — con el servidor de otro worktree ocioso le pide cerrarse y no se conforma; con el suyo, sí."""
    propio = pf_arnes.carpeta_del_codigo(cliente.__file__)
    vivo = {'servidor': {'pid': 1, 'guion': pf_arnes.SERVIDOR, 'codigo': 'd:/otro/tools'}}
    cierres = []
    monkeypatch.setattr(pf_arnes, 'servidor_vivo', lambda ruta=None: vivo['servidor'])
    monkeypatch.setattr(pf_arnes, 'pedir_cierre_si_ocioso', lambda d: cierres.append(d) or True)
    reloj = Reloj()
    assert not cliente.asegurar_servidor(cola, 60.0, lanzar=lambda c: pytest.fail('hay servidor vivo'),
                                         reloj=reloj, dormir=reloj.dormir)
    assert cierres and 'esta orden espera para correr con' in capsys.readouterr().out

    # Un servidor anterior a RF-27 no dice su carpeta: es el caso real y tampoco vale.
    vivo['servidor'] = {'pid': 1, 'guion': pf_arnes.SERVIDOR}
    reloj = Reloj()
    assert not cliente.asegurar_servidor(cola, 60.0, lanzar=lambda c: pytest.fail('hay servidor vivo'),
                                         reloj=reloj, dormir=reloj.dormir)

    vivo['servidor'] = {'pid': 1, 'guion': pf_arnes.SERVIDOR, 'codigo': propio}
    reloj = Reloj()
    assert cliente.asegurar_servidor(cola, 60.0, reloj=reloj, dormir=reloj.dormir)


def test_019_rf29_con_demasiada_memoria_se_recicla_entre_ordenes(cola, servidor, monkeypatch, capsys):
    """019:RF-29 — Nasca (08-12): tras horas de escalera el servidor retenía 3,6 GB y la web cayó sin memoria. Pasado el
    tope, el servidor termina la orden en curso, se cierra entre órdenes y la siguiente queda en la cola para uno nuevo."""
    atendidas = []
    monkeypatch.setattr(servidor, '_cargar', lambda guion: SimpleNamespace(main=lambda argv: atendidas.append(argv[0]) or 0))
    monkeypatch.setattr(servidor, 'demasiada_memoria', lambda: True)
    _orden(cola, 'a', argv=['primera'])
    _orden(cola, 'b', argv=['segunda'])
    reloj = Reloj()
    assert servidor.servir(120.0, reloj=reloj, dormir=reloj.dormir) == 0
    assert atendidas == ['primera'] and (cola / 'b.orden.json').exists()
    assert 'se cierra para liberarla' in capsys.readouterr().out


def test_019_rf29_el_tope_se_mide_y_se_configura(servidor, monkeypatch):
    monkeypatch.setenv('CSG_PF_MEMORIA_MAX_MB', '100')
    assert servidor.demasiada_memoria(lambda: 101 * 2**20) and not servidor.demasiada_memoria(lambda: 99 * 2**20)
    assert servidor.demasiada_memoria(lambda: 1 / 0) is False, 'sin poder medir, no se recicla'


def test_019_rf31_un_servidor_con_el_codigo_viejo_se_cierra(cola, cliente, monkeypatch, capsys, tmp_path):
    """019:RF-31 — Ica (2026-12-18): el servidor seguía con los módulos del paquete de antes de corregirlos."""
    modulo = tmp_path / 'paquete' / 'dominio' / 'm.py'
    modulo.parent.mkdir(parents=True)
    modulo.write_text('x = 1', encoding='utf-8')
    os.utime(modulo, (1_000_000_000, 1_000_000_000))
    assert not pf_arnes.codigo_cambiado({'desde': '2026-12-18T18:43:00'}, tmp_path / 'paquete')
    assert pf_arnes.codigo_cambiado({'desde': '1999-01-01T00:00:00'}, tmp_path / 'paquete')
    assert not pf_arnes.codigo_cambiado({}, tmp_path / 'paquete')

    vivo = {'pid': 1, 'guion': pf_arnes.SERVIDOR, 'codigo': pf_arnes.carpeta_del_codigo(cliente.__file__),
            'desde': '2026-12-18T18:43:00'}
    cierres = []
    monkeypatch.setattr(pf_arnes, 'servidor_vivo', lambda ruta=None: vivo)
    monkeypatch.setattr(pf_arnes, 'codigo_cambiado', lambda d: not cierres)
    monkeypatch.setattr(pf_arnes, 'pedir_cierre_si_ocioso', lambda d: cierres.append(d) or True)
    reloj = Reloj()
    assert cliente.asegurar_servidor(cola, 60.0, reloj=reloj, dormir=reloj.dormir)
    assert len(cierres) == 1 and 'El código del conversor cambió' in capsys.readouterr().out
