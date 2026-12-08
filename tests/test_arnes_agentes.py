"""Spec 114, RF-118 (T52): el arnés de hilos de los agentes.

Hasta el 2026-12-07 cada entorno se jugaba en un bucle a mano, uno por vez y sin registro: una corrida cortada se
repetía entera. Estas pruebas usan un entorno y una política sintéticos (sin red de ninguna empresa) y, al final, el
entorno de obras con una red sorteada, para comprobar que el arnés lo corre tal cual.
"""
from __future__ import annotations

import json
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest

from convertersmartgrid.adaptadores import arnes_agentes as aa
from convertersmartgrid.dominio import reglas_conversor


class EntornoSintetico:
    """Dos agentes con tres acciones; el episodio dura lo que sortea la semilla del ``reset`` (de 2 a 5 pasos)."""

    def __init__(self, motor: str = 'motor abierto', espera: threading.Event | None = None,
                 empezado: threading.Event | None = None) -> None:
        self.possible_agents = ['a0', 'a1']
        self.agents: list[str] = []
        self.motor = motor
        self.espera, self.empezado = espera, empezado

    def _obs(self):
        return {a: {'observation': np.array([self.paso, self.largo, i], dtype=np.float32),
                    'action_mask': np.ones(3, dtype=np.int8)} for i, a in enumerate(self.agents)}

    def reset(self, seed=None, options=None):
        rng = np.random.default_rng(seed)
        self.largo, self.paso, self.suma = int(rng.integers(2, 6)), 0, 0
        self.agents = list(self.possible_agents)
        return self._obs(), {}

    def step(self, acciones):
        if self.empezado is not None:
            self.empezado.set()
        if self.espera is not None:
            assert self.espera.wait(10), 'la prueba no soltó el episodio'
        self.paso += 1
        self.suma += sum(acciones.values())
        r = float(sum(acciones.values())) - 1.0
        fin = self.paso >= self.largo
        info = {a: {'en_norma': self.suma % 2 == 0, 'motor': self.motor} for a in self.agents}
        obs = self._obs()
        recompensas = {a: r for a in self.agents}
        terminados = {a: fin for a in self.agents}
        if fin:
            self.agents = []
        return obs, recompensas, terminados, {a: False for a in terminados}, info


class PoliticaAzar:
    """Elige al azar entre las acciones abiertas con el generador del episodio que le da el arnés."""

    version = 'sintetica-1'
    usa_gpu = False

    def elegir(self, agente, observacion, mascara, rng):
        return int(rng.choice(np.flatnonzero(mascara)))


class PoliticaGPU(PoliticaAzar):
    version = 'sintetica-gpu'
    usa_gpu = True


def _lineas(ruta: Path) -> list[dict]:
    return [json.loads(x) for x in ruta.read_text(encoding='utf-8').splitlines() if x.strip()]


def _trabajo(nombre: str, episodios: int, semilla: int, **kw) -> aa.Trabajo:
    politica = kw.pop('politica', PoliticaAzar())
    return aa.Trabajo(nombre, lambda: EntornoSintetico(**kw), politica, episodios, semilla)


def test_114_rf118_dos_entornos_en_hilos_a_la_vez_con_su_registro(tmp_path):
    """114:RF-118 — dos entornos corren a la vez, cada uno en su hilo, y cada uno deja su JSONL con todos sus campos."""
    # Los dos se esperan dentro de su primer paso: solo terminan si sus hilos corren a la vez.
    listos = [threading.Event(), threading.Event()]
    barrera = threading.Barrier(2, timeout=10)

    class EntornoQueEspera(EntornoSintetico):
        def __init__(self, i):
            super().__init__()
            self.i = i

        def step(self, acciones):
            if not listos[self.i].is_set():
                listos[self.i].set()
                barrera.wait()
            return super().step(acciones)

    hilos: set[str] = set()

    def al_registrar(nombre, linea):
        hilos.add(threading.current_thread().name)

    arnes = aa.Arnes(tmp_path, al_registrar=al_registrar)
    res = arnes.correr([aa.Trabajo('sis_a', lambda: EntornoQueEspera(0), PoliticaAzar(), 3, 7),
                        aa.Trabajo('sis_b', lambda: EntornoQueEspera(1), PoliticaAzar(), 4, 8)])
    assert hilos == {'arnes-sis_a', 'arnes-sis_b'}
    for nombre, n in (('sis_a', 3), ('sis_b', 4)):
        assert res[nombre].error is None and res[nombre].hechos == n == res[nombre].nuevos
        lineas = _lineas(tmp_path / f'{nombre}.jsonl')
        assert [x['indice'] for x in lineas] == list(range(n))
        for x in lineas:
            assert {'indice', 'semilla', 'pasos', 'recompensa', 'en_norma', 'motor', 'reglas', 'politica'} <= set(x)
            assert x['motor'] == 'motor abierto' and x['politica'] == 'sintetica-1'
            assert x['pasos'] and all(set(p['acciones']) == {'a0', 'a1'} and p['obs'] for p in x['pasos'])
            assert x['recompensa'] == pytest.approx(sum(p['recompensa'] for p in x['pasos']))


def test_114_rf118_cada_linea_lleva_la_huella_de_las_reglas(tmp_path):
    """114:RF-118 (RF-113) — cada episodio dice con qué reglas del conversor se jugó y si las cumple para entrenar."""
    aa.Arnes(tmp_path).correr([_trabajo('h', 3, 1)])
    lineas = _lineas(tmp_path / 'h.jsonl')
    assert len(lineas) == 3
    assert all(x['reglas'] == reglas_conversor.huella() and x['admitido'] is True for x in lineas)


def test_114_rf118_el_fichero_termina_el_episodio_en_curso_y_para_sin_perder_nada(tmp_path):
    """114:RF-118 — con el fichero de cancelación puesto a mitad de un episodio, ese episodio termina y se registra
    entero, y no empieza otro; el entorno que no se canceló sigue hasta el final."""
    espera, empezado = threading.Event(), threading.Event()
    arnes = aa.Arnes(tmp_path)
    resultado: dict = {}
    hilo = threading.Thread(target=lambda: resultado.update(arnes.correr([
        _trabajo('cortado', 50, 3, espera=espera, empezado=empezado), _trabajo('sigue', 4, 4)])))
    hilo.start()
    assert empezado.wait(10)
    arnes.cancelar('cortado')
    espera.set()
    hilo.join(30)
    assert not hilo.is_alive()
    cortado, sigue = resultado['cortado'], resultado['sigue']
    assert cortado.cancelado and cortado.error is None and cortado.hechos == 1
    lineas = _lineas(tmp_path / 'cortado.jsonl')
    assert len(lineas) == 1 and len(lineas[0]['pasos']) >= 2  # el episodio en curso, entero
    assert not sigue.cancelado and sigue.hechos == 4


def test_114_rf118_el_fichero_comun_para_a_todos(tmp_path):
    """114:RF-118 — ``cancelar`` en la carpeta para todos los entornos al terminar su episodio."""
    espera, empezado = threading.Event(), threading.Event()
    arnes = aa.Arnes(tmp_path)
    resultado: dict = {}
    hilo = threading.Thread(target=lambda: resultado.update(arnes.correr([
        _trabajo('uno', 30, 1, espera=espera, empezado=empezado)])))
    hilo.start()
    assert empezado.wait(10)
    arnes.cancelar()
    espera.set()
    hilo.join(30)
    assert resultado['uno'].cancelado and resultado['uno'].hechos == 1


def test_114_rf118_retoma_sin_repetir_y_deja_lo_mismo_que_una_corrida_seguida(tmp_path):
    """114:RF-118 — cortada y retomada, la corrida sigue desde su último episodio, sin repetir ninguno, y deja las mismas
    líneas que una corrida seguida con la misma semilla."""
    seguida = tmp_path / 'seguida'
    aa.Arnes(seguida).correr([_trabajo('r', 6, 11)])

    cortada = tmp_path / 'cortada'
    espera, empezado = threading.Event(), threading.Event()
    arnes = aa.Arnes(cortada)
    hilo = threading.Thread(target=lambda: arnes.correr([_trabajo('r', 6, 11, espera=espera, empezado=empezado)]))
    hilo.start()
    assert empezado.wait(10)
    arnes.cancelar('r')
    espera.set()
    hilo.join(30)
    assert len(_lineas(cortada / 'r.jsonl')) == 1

    # La retoma quita el fichero de la corrida que ya paró y juega solo lo que falta.
    jugados: list[int] = []
    res = aa.Arnes(cortada, al_registrar=lambda n, x: jugados.append(x['indice'])).correr([_trabajo('r', 6, 11)])['r']
    assert jugados == [1, 2, 3, 4, 5] and res.nuevos == 5 and res.hechos == 6
    assert (cortada / 'r.jsonl').read_bytes() == (seguida / 'r.jsonl').read_bytes()

    # Completa, otra retoma no juega nada.
    otra = aa.Arnes(cortada).correr([_trabajo('r', 6, 11)])['r']
    assert otra.nuevos == 0 and otra.hechos == 6


def test_114_rf118_retoma_quita_la_linea_a_medias_y_no_mezcla_semillas(tmp_path):
    """114:RF-118 — una última línea cortada al escribir se quita y ese episodio se juega otra vez; retomar con otra
    semilla base se rechaza, porque mezclaría dos corridas."""
    aa.Arnes(tmp_path).correr([_trabajo('m', 2, 5)])
    ruta = tmp_path / 'm.jsonl'
    completo = ruta.read_bytes()
    ruta.write_bytes(completo[:-20])  # la segunda línea, a medias
    res = aa.Arnes(tmp_path).correr([_trabajo('m', 2, 5)])['m']
    assert res.nuevos == 1 and ruta.read_bytes() == completo
    otra = aa.Arnes(tmp_path).correr([_trabajo('m', 3, 6)])['m']
    assert otra.error and 'semilla' in otra.error and len(_lineas(ruta)) == 2


def test_114_rf118_misma_semilla_mismo_registro_y_otra_semilla_otro(tmp_path):
    """114:RF-118 — determinismo: con la misma semilla, el mismo registro byte a byte, corra solo o junto a otro."""
    aa.Arnes(tmp_path / 'a').correr([_trabajo('d', 5, 21)])
    aa.Arnes(tmp_path / 'b').correr([_trabajo('d', 5, 21), _trabajo('otro', 5, 99)])
    aa.Arnes(tmp_path / 'c').correr([_trabajo('d', 5, 22)])
    a, b, c = ((tmp_path / x / 'd.jsonl').read_bytes() for x in 'abc')
    assert a == b and a != c
    assert [x['semilla'] for x in _lineas(tmp_path / 'a' / 'd.jsonl')] == [aa.semilla_de(21, i) for i in range(5)]


def test_114_rf118_nunca_toca_digsilent(tmp_path):
    """114:RF-118 — un entorno que declara DIgSILENT o cuyo motor lo es se rechaza sin registrar nada; los demás siguen."""

    class EvaluadorPF:
        usa_digsilent = True

    def con_pf():
        e = EntornoSintetico()
        e.evaluador = EvaluadorPF()
        return e

    res = aa.Arnes(tmp_path).correr([aa.Trabajo('pf', con_pf, PoliticaAzar(), 2, 1),
                                     _trabajo('motor_pf', 2, 1, motor='DIgSILENT 2024'),
                                     _trabajo('bien', 2, 1)])
    assert 'DIgSILENT' in res['pf'].error and res['pf'].hechos == 0
    assert 'DIgSILENT' in res['motor_pf'].error and not _lineas(tmp_path / 'motor_pf.jsonl')
    assert res['bien'].error is None and res['bien'].hechos == 2
    assert 'powerfactory' not in sys.modules


def test_114_rf118_la_politica_con_gpu_juega_en_su_turno_y_de_una_en_una(tmp_path):
    """114:RF-118 — una política que pide la GPU juega cada episodio dentro del turno de GPU, y nunca dos a la vez en el
    mismo proceso; la que corre en la CPU no pide turno."""
    dentro, maximo, pedidos = [0], [0], []
    cerrojo = threading.Lock()

    @contextmanager
    def turno(nombre, usa_gpu):
        pedidos.append((nombre, usa_gpu))
        with cerrojo:
            dentro[0] += 1
            maximo[0] = max(maximo[0], dentro[0])
        try:
            yield
        finally:
            with cerrojo:
                dentro[0] -= 1

    res = aa.Arnes(tmp_path, turno_gpu=turno).correr([
        _trabajo('g1', 3, 1, politica=PoliticaGPU()), _trabajo('g2', 3, 2, politica=PoliticaGPU()),
        _trabajo('cpu', 3, 3)])
    assert all(r.error is None and r.hechos == 3 for r in res.values())
    assert maximo[0] == 1 and len(pedidos) == 6 and all(u for _, u in pedidos)
    assert {n for n, _ in pedidos} == {'arnes-agentes-g1', 'arnes-agentes-g2'}


def test_114_rf118_el_turno_por_defecto_es_el_del_proyecto(tmp_path, monkeypatch):
    """114:RF-118 (106:RF-2) — sin turno inyectado, el arnés pide ``trabajadores_ml.turno_gpu_si`` una vez por episodio
    de la política de GPU y ninguna para la de CPU (el espía sustituye la guardia: la de la máquina no se toca)."""
    from convertersmartgrid.aplicacion import trabajadores_ml
    pedidos: list[tuple[str, bool]] = []

    @contextmanager
    def espia(nombre, usa_gpu):
        pedidos.append((nombre, usa_gpu))
        yield

    monkeypatch.setattr(trabajadores_ml, 'turno_gpu_si', espia)
    res = aa.Arnes(tmp_path).correr([_trabajo('g', 2, 1, politica=PoliticaGPU()), _trabajo('c', 2, 2)])
    assert all(r.error is None and r.hechos == 2 for r in res.values())
    assert pedidos == [('arnes-agentes-g', True)] * 2


def test_114_rf118_el_evaluador_con_gpu_pide_el_turno_aunque_la_politica_sea_de_cpu(tmp_path):
    """114:RF-118 — un evaluador que mide con el PINN (en CUDA) o que declara ``usa_gpu`` pide el turno en cada episodio,
    aunque la política corra en la CPU."""
    pedidos: list[str] = []

    @contextmanager
    def turno(nombre, usa_gpu):
        pedidos.append(nombre)
        yield

    class ConPinn:
        pinn = object()

    class Declara:
        usa_gpu = True

    def con(evaluador):
        def crear():
            e = EntornoSintetico()
            e.evaluador = evaluador
            return e
        return crear

    res = aa.Arnes(tmp_path, turno_gpu=turno).correr([
        aa.Trabajo('pinn', con(ConPinn()), PoliticaAzar(), 2, 1),
        aa.Trabajo('declara', con(Declara()), PoliticaAzar(), 2, 2), _trabajo('cpu', 2, 3)])
    assert all(r.error is None and r.hechos == 2 for r in res.values())
    assert sorted(pedidos) == ['arnes-agentes-declara'] * 2 + ['arnes-agentes-pinn'] * 2


def test_114_rf118_no_retoma_con_otra_politica_ni_otras_reglas(tmp_path, monkeypatch):
    """114:RF-118 (RF-113) — retomar con otra versión de la política o con otra huella de las reglas se rechaza sin
    escribir nada: el registro mezclaría dos corridas."""
    aa.Arnes(tmp_path).correr([_trabajo('v', 2, 5)])
    ruta = tmp_path / 'v.jsonl'
    antes = ruta.read_bytes()

    class OtraVersion(PoliticaAzar):
        version = 'sintetica-2'

    res = aa.Arnes(tmp_path).correr([_trabajo('v', 4, 5, politica=OtraVersion())])['v']
    assert res.error and 'politica' in res.error and ruta.read_bytes() == antes
    monkeypatch.setattr(reglas_conversor, 'huella', lambda: 'otra-huella')
    res = aa.Arnes(tmp_path).correr([_trabajo('v', 4, 5)])['v']
    assert res.error and 'reglas' in res.error and ruta.read_bytes() == antes


def test_114_rf118_digsilent_se_corta_en_cuanto_el_motor_lo_dice(tmp_path):
    """114:RF-118 — sin ``usa_digsilent`` declarado, el motor se mira tras el ``reset`` y tras el primer paso: el episodio
    no sigue sobre DIgSILENT hasta el final."""
    pasos = {'reset': 0, 'paso': 0}

    class EnElReset(EntornoSintetico):
        def reset(self, seed=None, options=None):
            self.estado = type('Estado', (), {'motor': 'PowerFactory 2024'})()
            return super().reset(seed, options)

        def step(self, acciones):
            pasos['reset'] += 1
            return super().step(acciones)

    class EnElPaso(EntornoSintetico):
        def step(self, acciones):
            pasos['paso'] += 1
            return super().step(acciones)

    res = aa.Arnes(tmp_path).correr([aa.Trabajo('r', EnElReset, PoliticaAzar(), 3, 1),
                                     aa.Trabajo('p', lambda: EnElPaso(motor='DIgSILENT 2024'), PoliticaAzar(), 3, 1)])
    assert 'DIgSILENT' in res['r'].error and pasos['reset'] == 0
    assert 'DIgSILENT' in res['p'].error and pasos['paso'] == 1
    assert res['r'].hechos == res['p'].hechos == 0


def _entorno_obras(**kw):
    from convertersmartgrid.adaptadores import madrl_obras as mo
    from convertersmartgrid.adaptadores import masac_entorno as me

    obras = mo.ParametrosObras(tension_min_pu=0.95, tension_max_pu=1.05, cargabilidad_max_pct=100.0, banco_mvar=0.3,
                               costo_banco=10.0, costo_terna_km=50.0, candidatos=2, max_bancos=2, max_pasos=3)
    grafo = me.red_sintetica(4, sistemas=1, sets=1, alimentadores=2, barras=5)
    return me.EntornoAgente(grafo, me.ParametrosAgente(obras, 1.0, 5.0), **kw)


def test_114_rf118_rf110_juzga_las_obras_fisicas_con_el_modo_de_su_alimentador():
    """114:RF-118 (114:RF-110, 101:RF-21) — en una recalibración, una toma de la SET no es obra física y el episodio se
    admite; un banco del alimentador recalibrado lo descarta; el banco del alimentador sin modo (``desde_cero``) se
    admite aunque otro esté en recalibración."""
    e = _entorno_obras(modos={'S0T0F0': 'recalibracion', 'S0T0F1': 'recalibracion'})
    e.reset(seed=1)
    e.historial = [{'paso': 1, 'acciones': {'set:S0T0A': ('toma+', 'T1')}}]
    assert aa.juzgar(e, e.acciones_hechas()) == (True, [])
    e.historial.append({'paso': 2, 'acciones': {'alimentador:S0T0F0': ('banco', 'B3')}})
    admitido, motivos = aa.juzgar(e, e.acciones_hechas())
    assert admitido is False and motivos == ['S0T0F0: obras físicas en una recalibración (recalibracion_sin_cambios_fisicos, 101:RF-21)']

    uno = _entorno_obras(modos={'S0T0F0': 'recalibracion'})
    uno.reset(seed=1)
    uno.historial = [{'paso': 1, 'acciones': {'alimentador:S0T0F1': ('banco', 'B2'), 'set:S0T0A': ('toma-', 'T1')}}]
    assert aa.juzgar(uno, uno.acciones_hechas()) == (True, [])


def test_114_rf118_sin_historial_con_modos_no_adivina():
    """114:RF-118 (114:RF-110) — un entorno con modos pero sin historial por agente no se juzga con un modo común."""
    class SinHistorial:
        def __init__(self):
            self.modos = {'A1': 'recalibracion'}

    with pytest.raises(aa.ArnesError, match='historial'):
        aa.juzgar(SinHistorial(), ['x'])
    assert aa.juzgar(object(), ['x']) == (True, [])


def test_114_rf118_corre_el_entorno_de_obras_con_el_motor_abierto(tmp_path):
    """114:RF-118 — el arnés corre ``EntornoAgente`` sobre una red sorteada, con el motor abierto, y con la misma semilla
    deja el mismo registro."""
    from convertersmartgrid.adaptadores import madrl_obras as mo
    from convertersmartgrid.adaptadores import masac_entorno as me

    obras = mo.ParametrosObras(tension_min_pu=0.95, tension_max_pu=1.05, cargabilidad_max_pct=100.0, banco_mvar=0.3,
                               costo_banco=10.0, costo_terna_km=50.0, candidatos=2, max_bancos=2, max_pasos=3)
    p = me.ParametrosAgente(obras, 1.0, 5.0)
    grafo = me.red_sintetica(4, sistemas=1, sets=1, alimentadores=2, barras=5)

    def crear():
        return me.EntornoAgente(grafo, p)

    for carpeta in ('x', 'y'):
        res = aa.Arnes(tmp_path / carpeta).correr([aa.Trabajo('obras', crear, PoliticaAzar(), 2, 3)])['obras']
        assert res.error is None and res.hechos == 2
    lineas = _lineas(tmp_path / 'x' / 'obras.jsonl')
    assert all(x['motor'] and 'digsilent' not in x['motor'].casefold() and isinstance(x['en_norma'], bool)
               for x in lineas)
    assert (tmp_path / 'x' / 'obras.jsonl').read_bytes() == (tmp_path / 'y' / 'obras.jsonl').read_bytes()
