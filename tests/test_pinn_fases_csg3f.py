"""Spec 082, T21 (RF-69 a RF-79): la PINN del gemelo por fases, arquitectura ``csg3f``.

Investigación del 2026-12-06 (P7): la física del gemelo era equilibrada de secuencia positiva, un episodio con ``iopt_net``
se bloqueaba y las redes con ramas de una y dos fases (Pisco: 1 057) no enseñaban a la PINN. ``csg3f`` toma por base el
flujo por fases del gemelo (``flujo_fases.resolver_red``, power-grid-model), da tres tensiones por barra con la máscara de
sus fases, mide datos y física en cada fase y se juzga por la fase mínima (082:RF-22). ``csg`` y ``csg2`` no cambian.
Todo en la CPU, con redes sintéticas pequeñas y sin entrenar de verdad; la red real solo se mide (``CSG_RED_SISTEMA``).
"""
from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

torch = pytest.importorskip('torch')

from apoyo import contrato_fisico

from convertersmartgrid.adaptadores.digital_twin import flujo_fases as ff
from convertersmartgrid.adaptadores.digital_twin import motores_flujo as mf
from convertersmartgrid.adaptadores.digital_twin import oraculo as orc
from convertersmartgrid.adaptadores.digital_twin.buffer import Consulta

try:
    from convertersmartgrid.adaptadores.digital_twin import pinn_fases as pf3
except ImportError:              # antes de la T21: cada prueba lo dice en la aserción de ``_api``
    pf3 = None

CPU = torch.device('cpu')
KV = 10.0


def _api() -> None:
    """Lo que añade la T21; con el código anterior la prueba cae aquí y dice qué falta."""
    faltan = [] if pf3 is not None else ['el módulo digital_twin/pinn_fases.py']
    faltan += [] if 'csg3f' in orc.ARQUITECTURAS else ["'csg3f' en ARQUITECTURAS"]
    faltan += [c for c in ('v_fases',) if c not in orc.Muestra.__dataclass_fields__]
    assert not faltan, f'082 T21: falta {", ".join(faltan)}'


def _pgm():
    mf._rutas_de_dependencias()
    pytest.importorskip('power_grid_model')


def _nodo(letras='ABC', p=0.0, q=0.0, fases=None, kv=KV, **extra):
    d = {'kv': kv, 'p_mw': p, 'q_mvar': q, 'carga_p_mw': p, 'carga_q_mvar': q, 'fuente': False, 'letras': letras,
         **extra}
    if fases:
        d['carga_fases_mw'] = {k: v[0] for k, v in fases.items()}
        d['carga_fases_mvar'] = {k: v[1] for k, v in fases.items()}
    return d


def _linea(i, a, b, letras, r=3.0, x=2.0, r0=9.0, x0=6.0):
    return {'id': i, 'clase': 'ElmLne', 'desde': a, 'hasta': b, 'cerrada': True, 'r_ohm': r, 'x_ohm': x,
            'r0_ohm': r0, 'x0_ohm': x0, 'inom_ka': 0.2, 'letras': letras, 'fases': len(letras)}


def _grafo(iopt_net: int = 1, letras: bool = True, factor: float = 1.0) -> dict:
    """Una red de 10 kV con un ramal de la fase B, otro de A y C, un banco y una SED D-YN con la carga desigual."""
    f = factor
    nodos = {'S': _nodo(fuente=True, v_pu=1.0),
             'A': _nodo(p=0.2 * f, q=0.05 * f - 0.05, banco_q_mvar=0.05),
             'B': _nodo('B', p=0.03 * f, q=0.01 * f, fases={'B': (0.03 * f, 0.01 * f)}),
             'C': _nodo('AC', p=0.04 * f, q=0.01 * f, fases={'A': (0.03 * f, 0.007 * f), 'C': (0.01 * f, 0.003 * f)}),
             'D': _nodo(p=0.06 * f, q=0.015 * f),
             'BT': _nodo(p=0.035 * f, q=0.008 * f, kv=0.4,
                         fases={'A': (0.02 * f, 0.005 * f), 'B': (0.01 * f, 0.002 * f), 'C': (0.005 * f, 0.001 * f)})}
    nodos['A']['carga_q_mvar'] = 0.05 * f
    ramas = [_linea('L1', 'S', 'A', 'ABC'), _linea('L2', 'A', 'B', 'B'), _linea('L3', 'A', 'C', 'AC'),
             _linea('L4', 'A', 'D', 'ABC'),
             {'id': 'T1', 'clase': 'ElmTr2', 'desde': 'D', 'hasta': 'BT', 'cerrada': True, 'r_ohm': 16.0, 'x_ohm': 37.0,
              'inom_ka': 0.1 / (math.sqrt(3) * KV), 'u_desde_kv': KV, 'u_hasta_kv': 0.4, 'fases': 3,
              'conexion': ['D', 'YN'], 'letras': 'ABC'}]
    if not letras:
        for d in nodos.values():
            for k in ('letras', 'carga_fases_mw', 'carga_fases_mvar'):
                d.pop(k, None)
        for r in ramas:
            r.pop('letras', None)
            r['fases'] = 3
    contrato = contrato_fisico()
    contrato['controles']['comldf']['iopt_net'] = iopt_net
    return {'version': orc.VERSION_GRAFO, **contrato, 'nodos': nodos, 'ramas': ramas}


def _etiquetas(m, v3, desplazamiento=0.002):
    """Tensiones de cada fase como las deja la lectura de DIgSILENT: en el orden de las fases de la barra (082:RF-76)."""
    datos = pf3.datos_de(m)
    fases = {}
    for i, n in enumerate(m.ids):
        presentes = np.flatnonzero(datos.presentes[i])
        fases[n] = [float(v3[i, k] + desplazamiento) for k in presentes]
    valores = {n: min(u) for n, u in fases.items()}
    return valores, fases


def _episodio(grafo, valores, fases=None, ident='e1', proyecto='P'):
    tensiones = {'unidad': 'p.u.', 'valores': valores}
    if fases is not None:
        tensiones['fases'] = fases
    return SimpleNamespace(topologia={'grafo': grafo}, flujo={'tensiones': tensiones}, nativo={'project': proyecto},
                           accion={}, clase=SimpleNamespace(value=orc.CLASES_OBJETIVO[0]), episode_id=ident)


def _muestra_con_etiquetas(factor=1.0, desplazamiento=0.002):
    grafo = _grafo(factor=factor)
    m0 = pf3.muestra_por_fases(grafo)
    v3, _ = pf3.base_por_fases(m0)
    valores, fases = _etiquetas(m0, v3, desplazamiento)
    return pf3.muestra_de_episodio(_episodio(grafo, valores, fases))


def _cfg(**k):
    return orc.Entrenamiento(**{'epocas': 2, 'ocultas': 8, 'pasos': 2, 'arquitectura': 'csg3f', **k})


# ------------------------------------------------------------------ RF-69: la base por fases
def test_082_rf70_la_base_de_csg3f_es_el_flujo_por_fases():
    """082:RF-69 — la base de la PINN ``csg3f`` es la de ``flujo_fases.resolver_red``, no la equilibrada: en el ramal de
    la fase B cae más que el flujo de secuencia positiva."""
    _api()
    _pgm()
    m = pf3.muestra_por_fases(_grafo())
    v3, th3 = pf3.base_por_fases(m)
    sol = ff.resolver_red(orc.sistema_de(m), m.s_carga)
    assert sol.convergio and sol.v_fases is not None
    assert np.allclose(v3, sol.v_fases, atol=1e-12)
    assert np.allclose(th3[:, 0], sol.theta, atol=1e-12)
    b = m.ids.index('B')
    equilibrada = orc.ModeloMallado().predecir_muestra(m)['v'][b]
    # La carga entera en la fase B: en el grafo de la prueba su caída es ~1,44 veces la de secuencia positiva.
    assert (1.0 - v3[b, 1]) > 1.3 * (1.0 - equilibrada), (v3[b], equilibrada)


def test_082_rf70_sin_letras_la_base_es_la_equilibrada_en_las_tres_fases():
    """082:RF-69 — un grafo sin letras se calcula equilibrado (082:RF-20): las tres fases dan la tensión de siempre."""
    _api()
    m = pf3.muestra_por_fases(_grafo(iopt_net=0, letras=False))
    v3, th3 = pf3.base_por_fases(m)
    ref = orc.ModeloMallado().predecir_muestra(m)
    for k in range(3):
        assert np.allclose(v3[:, k], ref['v'], atol=1e-9)
        assert np.allclose(th3[:, k], ref['theta'], atol=1e-9)        # ángulos relativos a su fase


# ------------------------------------------------------------------ RF-70: tres salidas, solo las fases que existen
def test_082_rf71_tres_tensiones_por_barra_y_solo_corrige_las_fases_que_tiene():
    """082:RF-70 — la red da tres tensiones y tres ángulos por barra; con la última capa al azar, las fases que la
    barra no tiene se quedan en su base. ``_parametros`` cuenta lo mismo que PyTorch."""
    _api()
    _pgm()
    m = pf3.muestra_por_fases(_grafo())
    cfg = _cfg()
    torch.manual_seed(3)
    red = orc._red(cfg.ocultas, cfg.pasos, cfg.arquitectura)
    assert orc._parametros(cfg) == sum(p.numel() for p in red.parameters())
    with torch.no_grad():
        red.salida[-1].weight.normal_(0, 1.0)
        red.salida[-1].bias.normal_(0, 1.0)
    x, ar, e = orc._tensores_de(m, CPU, cfg)
    vp, th = red(x, ar, e)
    assert tuple(vp.shape) == (len(m.ids), 3) and tuple(th.shape) == (len(m.ids), 3)
    v3, th3 = pf3.base_por_fases(m)
    presentes = pf3.datos_de(m).presentes
    ausentes = ~presentes & ~m.fuente[:, None]
    assert ausentes.any()
    assert np.allclose(vp.detach().numpy()[ausentes], v3[ausentes], atol=1e-6)
    assert np.allclose(th.detach().numpy()[ausentes], th3[ausentes], atol=1e-6)
    corregidas = presentes & ~m.fuente[:, None] & m.alimentado[:, None]
    assert np.abs(vp.detach().numpy()[corregidas] - v3[corregidas]).max() > 1e-3


# ------------------------------------------------------------------ RF-71: datos y física por fase
def test_082_rf72_la_fisica_por_fase_se_anula_en_la_base_y_coincide_con_pytorch():
    """082:RF-71 — el balance de cada fase de cada barra, con la secuencia cero de las ramas, es nulo en la base por
    fases; el de PyTorch (el del entrenamiento) da lo mismo que el de NumPy (el de la puerta) fuera de la base."""
    _api()
    _pgm()
    m = pf3.muestra_por_fases(_grafo())
    v3, th3 = pf3.base_por_fases(m)
    r = pf3.residuo_fases(m, v3, th3)
    assert r.shape == (len(m.ids), 3)
    assert float(r.max()) < 1e-6, r
    rng = np.random.default_rng(5)
    vp = v3 + rng.normal(0, 0.003, v3.shape) * m.alimentado[:, None]
    tp = th3 + rng.normal(0, 0.003, th3.shape) * m.alimentado[:, None]
    numpy = float(np.mean(pf3.residuo_fases(m, vp, tp).max(axis=1)))
    assert numpy > 1e-3
    f = pf3.fisica(m, CPU, dtype=torch.float64)
    medio = pf3.residuo_medio(f, torch.tensor(vp), torch.tensor(tp))
    assert medio == pytest.approx(numpy, rel=1e-9)


def test_082_rf72_equilibrada_es_el_residuo_de_siempre():
    """082:RF-71 — en una red equilibrada, el balance de cada fase es el de ``residuo`` (potencia trifásica)."""
    _api()
    m = pf3.muestra_por_fases(_grafo(iopt_net=0, letras=False))
    rng = np.random.default_rng(7)
    ref = orc.ModeloMallado().predecir_muestra(m)
    v = ref['v'] + rng.normal(0, 0.002, len(m.ids)) * m.alimentado
    th = ref['theta'] + rng.normal(0, 0.002, len(m.ids)) * m.alimentado
    r3 = pf3.residuo_fases(m, np.repeat(v[:, None], 3, 1), np.repeat(th[:, None], 3, 1))
    r1 = orc.residuo(m, v, th)
    for k in range(3):
        assert np.allclose(r3[:, k], r1, atol=1e-12)


def test_082_rf72_el_termino_de_datos_solo_en_las_fases_medidas():
    """082:RF-71 — el objetivo tiene tres columnas y la máscara deja fuera las fases que la barra no tiene."""
    _api()
    _pgm()
    m = _muestra_con_etiquetas()
    f, x, ar, e, objetivo, mascara = orc._item(m, CPU, _cfg())
    presentes = pf3.datos_de(m).presentes
    assert tuple(objetivo.shape) == (len(m.ids), 3)
    assert np.array_equal(mascara.numpy(), presentes & m.alimentado[:, None])
    v3, th3 = pf3.base_por_fases(m)
    t = orc._terminos_torch(f, torch.tensor(v3, dtype=torch.float32), torch.tensor(th3, dtype=torch.float32),
                            objetivo, mascara)
    assert float(t['datos']) == pytest.approx(0.002 ** 2, rel=1e-3)
    assert float(t['fisica']) < 1e-9
    # El lote da por grafo lo mismo que cada grafo solo (082:RF-33).
    otra = _muestra_con_etiquetas(factor=1.6, desplazamiento=-0.001)
    items = [orc._item(mm, CPU, _cfg()) for mm in (m, otra)]
    fl, xl, arl, el, ol, ml = orc.juntar_lote(items)
    bases = [pf3.base_por_fases(mm) for mm in (m, otra)]
    vl = torch.tensor(np.concatenate([b[0] for b in bases]), dtype=torch.float32)
    tl = torch.tensor(np.concatenate([b[1] for b in bases]), dtype=torch.float32)
    por_grafo = orc.terminos_por_grafo(fl, vl, tl, ol, ml)
    assert float(por_grafo['datos'][1]) == pytest.approx(0.001 ** 2, rel=1e-3)
    assert float(por_grafo['datos'][0]) == pytest.approx(0.002 ** 2, rel=1e-3)


def test_082_rf72_entrena_en_la_cpu_con_un_grafo_y_con_lotes():
    """082:RF-71 — el bucle de siempre entrena ``csg3f`` por fases, grafo a grafo y por lotes, con la física como
    partida en validación (045:RF-15) y términos finitos."""
    _api()
    _pgm()
    muestras = [_muestra_con_etiquetas(factor=f) for f in (0.8, 1.0, 1.3)]
    val = [_muestra_con_etiquetas(factor=1.1)]
    for lote in (1, 2):
        terminos, historial = [], []
        estado = orc._entrenar_en(muestras, _cfg(lote=lote), None, lambda _m: None, CPU, val, historial,
                                  terminos=terminos)
        assert estado and terminos and all(math.isfinite(t['fisica']) and math.isfinite(t['datos']) for t in terminos)
        assert historial[0][0] == -1                        # la física, la época de partida


# ------------------------------------------------------------------ RF-72: la fase mínima y la fase más cargada
def _oraculo_en_la_fisica(muestras):
    cfg = _cfg()
    red = orc._red(cfg.ocultas, cfg.pasos, cfg.arquitectura)
    nula = orc._estado_sin_correccion(red)
    grupos = {'entrenamiento': muestras, 'validacion': muestras, 'calibracion': muestras, 'prueba': muestras}
    return orc.OraculoPINN([nula, nula], cfg, orc._dominio(grupos))


def test_082_rf73_predice_la_minima_de_sus_fases_y_la_corriente_de_la_peor(monkeypatch):
    """082:RF-72 — ``v`` es la mínima de las fases de cada barra y cada rama va con su fase más cargada; la puerta de
    corrientes imposibles (081:RF-96) no rechaza el ramal monofásico que lleva tres veces la corriente equilibrada."""
    _api()
    _pgm()
    monkeypatch.setattr(orc, 'dispositivo', lambda *_a, **_k: CPU)
    m = _muestra_con_etiquetas()
    oraculo = _oraculo_en_la_fisica([m])
    p = oraculo.predecir(orc._grafo_de_muestra(m))
    v3, th3 = pf3.base_por_fases(m)
    presentes = pf3.datos_de(m).presentes
    assert np.allclose(p['v_fases'], v3, atol=1e-6)
    minima = np.where(presentes, v3, np.inf).min(axis=1)
    assert np.allclose(p['v'], np.where(m.alimentado, minima, 0.0), atol=1e-6)
    assert np.allclose(p['corrientes_fase'], pf3.corrientes_fase(m, v3, th3), rtol=1e-5)
    assert not p['fuera_de_dominio'], p['motivos']
    k = m.ramas.index('L2')
    equilibrada = orc.corrientes_de_aristas(m, orc.ModeloMallado().predecir_muestra(m)['v'],
                                            orc.ModeloMallado().predecir_muestra(m)['theta'])[k]
    assert p['corrientes_fase'][k] > 2.5 * equilibrada            # toda la carga en una fase
    assert orc.fallos_de_corriente(oraculo, [m], orc.ModeloMallado()) == []
    assert orc.mae(oraculo, [m]) == pytest.approx(0.002, rel=1e-3)


# ------------------------------------------------------------------ RF-73 a RF-75: qué episodios enseñan
class _Bufer:
    def __init__(self, episodios):
        self.episodios = episodios

    def consultar(self, _consulta):
        return list(self.episodios)


def test_082_rf74_el_desequilibrado_con_fases_solo_ensena_a_csg3f():
    """082:RF-73 — un episodio de flujo desequilibrado con las letras y las tensiones de cada fase enseña a ``csg3f``;
    para ``csg`` y ``csg2`` sigue bloqueado por ``iopt_net``."""
    _api()
    _pgm()
    grafo = _grafo()
    m0 = pf3.muestra_por_fases(grafo)
    valores, fases = _etiquetas(m0, pf3.base_por_fases(m0)[0])
    e = _episodio(grafo, valores, fases)
    assert 'iopt_net' in (orc.por_que_no_ensena(e) or '')
    assert orc.muestra_de_episodio(e) is None
    assert pf3.por_que_no_ensena(e) is None
    m = pf3.muestra_de_episodio(e)
    assert m is not None and not m.bloqueos and m.v_fases is not None
    bufer = _Bufer([e])
    excluidos: dict = {}
    assert orc._muestras(bufer, Consulta(), excluidos)[0] == [] and excluidos
    muestras, ids = orc._muestras(bufer, Consulta(), arquitectura='csg3f')
    assert ids == ['e1'] and muestras[0].v_fases is not None
    # La etiqueta de cada barra es la mínima de sus fases (082:RF-22).
    b = muestras[0].ids.index('B')
    assert muestras[0].v[b] == pytest.approx(fases['B'][0])


def test_082_rf75_sin_tensiones_por_fase_no_ensena():
    """082:RF-74 — un episodio desequilibrado sin las tensiones de cada fase no enseña a ``csg3f`` y dice por qué."""
    _api()
    grafo = _grafo()
    valores = {n: 1.0 for n in grafo['nodos']}
    motivo = pf3.por_que_no_ensena(_episodio(grafo, valores))
    assert motivo and 'cada fase' in motivo
    assert pf3.muestra_de_episodio(_episodio(grafo, valores)) is None


def test_082_rf76_una_red_con_fases_calculada_equilibrada_no_ensena():
    """082:RF-75 — una red con ramas de una y dos fases que DIgSILENT calculó equilibrada no enseña a ``csg3f``."""
    _api()
    grafo = _grafo(iopt_net=0)
    valores = {n: 1.0 for n in grafo['nodos']}
    motivo = pf3.por_que_no_ensena(_episodio(grafo, valores, {n: [1.0] for n in grafo['nodos']}))
    assert motivo and 'equilibrad' in motivo


# ------------------------------------------------------------------ RF-76: la lectura guarda cada fase
def test_082_rf77_la_lectura_guarda_la_tension_de_cada_fase():
    """082:RF-76 — los resultados del flujo para el gemelo llevan ``m:u:A/B/C`` de cada barra, además de ``m:u``."""
    _api()
    import fake_pf
    from apoyo import cargar_herramienta, contexto_nativo

    guion = cargar_herramienta('digital_twin_snapshot_pf.py', 'digital_twin_snapshot_guion', tools_en_path=True)
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=2, bt=True, flujo=True)
    plan = {'project': 'P', 'feeders': ['F1'],
            'native_action_context': contexto_nativo('P', ['F1'], 'obras_ejecutar')}
    lectura, rc = guion.ejecutar(app, plan)
    assert rc == 0, lectura
    assert 'fases' not in lectura['flujo']['tensiones']          # sin m:u:A/B/C no se inventan
    barras = [b for b in app.GetCalcRelevantObjects('*.ElmTerm') if b.HasResults()]
    for i, b in enumerate(barras):
        for k, letra in enumerate('ABC'):
            object.__setattr__(b, f'm_u:{letra}', 0.99 - 0.001 * i - 0.01 * k)
    proyecto = guion.activar_proyecto(app, 'P', None)
    r = guion.resultados(app, proyecto, guion.clave_pf(proyecto), ['F1'])
    fases = r['tensiones']['fases']
    assert set(fases) == set(r['tensiones']['valores'])
    assert all(len(u) == 3 for u in fases.values())
    assert sorted(min(u) for u in fases.values()) == pytest.approx(sorted(0.97 - 0.001 * i for i in range(len(barras))))


# ------------------------------------------------------------------ RF-77: lo de antes, como antes
def test_082_rf78_csg_y_csg2_como_antes():
    """082:RF-77 — los parámetros de ``csg`` no cambian (309 506 con 64 y 8), su configuración por defecto tampoco, y una
    muestra de siempre no lleva tensiones por fase."""
    _api()
    assert orc._parametros(orc.Entrenamiento()) == 309506
    assert orc.Entrenamiento().arquitectura == 'csg'
    m = orc.muestra(_grafo(iopt_net=0, letras=False), {n: 1.0 for n in _grafo()['nodos']})
    assert m.v_fases is None and m.v is not None
    assert orc._item(m, CPU, orc.Entrenamiento(ocultas=8, pasos=2))[4].ndim == 1


# ------------------------------------------------------------------ RF-78: el paquete de Colab
def _paquete(tmp_path: Path, arquitectura: str) -> Path:
    datos = tmp_path / f'paquete_{arquitectura}'
    datos.mkdir()
    grafo = _grafo(iopt_net=0, letras=False)
    fila = {'grafo': grafo, 'tensiones': {n: 1.0 for n in grafo['nodos']}, 'id': 'e', 'familia': 'f'}
    for parte in orc.PARTICIONES_COLAB:
        (datos / f'{parte}.jsonl').write_text(json.dumps(fila) + '\n', encoding='utf-8')
    (datos / 'cfg.json').write_text(json.dumps(orc.Entrenamiento(arquitectura=arquitectura).__dict__), encoding='utf-8')
    return datos


@pytest.mark.parametrize('paquete, pedida', [('csg3f', 'csg2'), ('csg2', 'csg3f')])
def test_082_rf79_colab_no_mezcla_un_paquete_por_fases_con_otra_arquitectura(tmp_path, monkeypatch, paquete, pedida):
    """082:RF-78 — un paquete preparado para ``csg3f`` no se entrena con otra arquitectura, ni al revés: el rechazo
    llega antes de entrenar y nombra las dos."""
    _api()
    monkeypatch.setattr(orc, '_ajustar_miembros', lambda *_a, **_k: pytest.fail('no debía entrenar'))
    with pytest.raises(ValueError, match='csg3f'):
        orc.entrenar_colab(_paquete(tmp_path, paquete), tmp_path / 'salida', ajustes={'arquitectura': pedida})


def test_082_rf79_el_paquete_por_fases_lleva_las_tensiones_de_cada_fase(tmp_path):
    """082:RF-78 — un paquete ``csg3f`` se lee con las tensiones de cada fase de sus filas."""
    _api()
    _pgm()
    grafo = _grafo()
    m0 = pf3.muestra_por_fases(grafo)
    valores, fases = _etiquetas(m0, pf3.base_por_fases(m0)[0])
    datos = tmp_path / 'paquete'
    datos.mkdir()
    fila = {'grafo': grafo, 'tensiones': valores, 'tensiones_fases': fases, 'id': 'e', 'familia': 'f'}
    for parte in orc.PARTICIONES_COLAB:
        (datos / f'{parte}.jsonl').write_text(json.dumps(fila) + '\n', encoding='utf-8')
    (datos / 'cfg.json').write_text(json.dumps(orc.Entrenamiento(arquitectura='csg3f').__dict__), encoding='utf-8')
    grupos, _ids, cfg = orc.leer_paquete_colab(datos)
    assert cfg.arquitectura == 'csg3f'
    m = grupos['entrenamiento'][0]
    assert m.v_fases is not None and not m.bloqueos


# ------------------------------------------------------------------ RF-79: la muestra y su grafo rehecho
def test_082_rf80_la_muestra_y_su_grafo_rehecho_dan_la_misma_base():
    """082:RF-79 — el grafo que se rehace de una muestra para evaluarla lleva sus fases: la misma base por fases."""
    _api()
    _pgm()
    m = pf3.muestra_por_fases(_grafo())
    rehecha = pf3.muestra_por_fases(orc._grafo_de_muestra(m))
    a, b = pf3.base_por_fases(m), pf3.base_por_fases(rehecha)
    assert np.allclose(a[0], b[0], atol=1e-12) and np.allclose(a[1], b[1], atol=1e-12)
    assert not rehecha.bloqueos
    # Un csg sigue rehaciéndola equilibrada, como antes.
    assert orc.muestra(orc._grafo_de_muestra(m)).fases is None


# ------------------------------------------------------------------ la red real, solo para medir
def _letras_sinteticas(grafo: dict) -> dict:
    """Letras de fase para un grafo leído antes de 082:RF-19: desde cada fuente, cada rama de n < 3 fases toma n de las
    de su barra de origen, rotando por el orden de las ramas; las cargas van por igual en las fases de su barra."""
    g = json.loads(json.dumps(grafo))
    nodos = g['nodos']
    vecinos: dict[str, list] = {}
    for r in g['ramas']:
        if r.get('cerrada', True) and r.get('desde') in nodos and r.get('hasta') in nodos:
            vecinos.setdefault(r['desde'], []).append((r, r['hasta']))
            vecinos.setdefault(r['hasta'], []).append((r, r['desde']))
    letras = {n: 'ABC' for n, d in nodos.items() if d.get('fuente')}
    pila, giro = list(letras), 0
    while pila:
        u = pila.pop()
        for r, w in vecinos.get(u, []):
            if w in letras:
                continue
            n = int(r.get('fases') or 3)
            propias = letras[u]
            if n < len(propias):
                propias = ''.join(sorted((propias * 2)[giro % len(propias):][:n]))
                giro += 1
            letras[w] = propias
            r['letras'] = propias
            pila.append(w)
    for n, d in nodos.items():
        d['letras'] = letras.get(n, 'ABC')
    g['controles']['comldf']['iopt_net'] = 1
    return g


@pytest.mark.skipif(not os.environ.get('CSG_RED_SISTEMA'), reason='sin CSG_RED_SISTEMA (la red real de un sistema)')
def test_082_rf70_rf74_una_muestra_desequilibrada_de_la_red_real_entra_con_su_base_por_fases():
    """082:RF-69, RF-73 — en la red real (``CSG_RED_SISTEMA``, con letras sorteadas desde sus ramas de una y dos fases),
    el episodio desequilibrado entra en ``csg3f`` y no en ``csg``, y su base es la de ``flujo_fases``."""
    _api()
    _pgm()
    grafo = json.loads((Path(os.environ['CSG_RED_SISTEMA']) / 'grafo.json').read_text(encoding='utf-8'))
    g = _letras_sinteticas(grafo)
    t0 = time.perf_counter()
    m0 = pf3.muestra_por_fases(g)
    assert m0.fases is not None and int((~pf3.datos_de(m0).presentes).sum()) > 0
    v3, th3 = pf3.base_por_fases(m0)
    segundos = time.perf_counter() - t0
    valores, fases = _etiquetas(m0, v3, 0.0)
    e = _episodio(g, valores, fases, proyecto='red-real')
    assert 'iopt_net' in (orc.por_que_no_ensena(e) or '')
    assert pf3.por_que_no_ensena(e) is None
    m = pf3.muestra_de_episodio(e)
    sol = ff.resolver_red(orc.sistema_de(m), m.s_carga)
    assert sol.convergio
    vb, tb = pf3.base_por_fases(m)
    assert np.allclose(vb, sol.v_fases, atol=1e-12) and np.allclose(tb[:, 0], sol.theta, atol=1e-12)
    r = pf3.residuo_fases(m, vb, tb)
    print(f'red real: {len(m.ids)} barras, {int((~pf3.datos_de(m).presentes).sum())} fases ausentes, '
          f'base por fases en {segundos:.2f} s, residuo máximo {float(r.max()):.2e} p.u., '
          f'mínima {float(m.v[m.mascara].min()):.4f} p.u.')
    assert float(r.max()) < 1e-4


# ------------------------------------------------------------------ RF-143 (21-12): los episodios, de uno en uno
def test_082_rf143_las_muestras_se_leen_episodio_a_episodio_sin_cargar_el_bufer_entero():
    """082:RF-143 — el 21-12 el paquete de la PINN por fases cayó con ``MemoryError``: ``consultar`` cargaba todos los
    episodios, con su red, para quedarse con una muestra de cada uno. ``iterar`` los da de uno en uno, en el mismo orden,
    y ``_muestras`` lo usa: cuando lee el segundo, el primero ya se soltó."""
    from convertersmartgrid.adaptadores.digital_twin.buffer import BuferEpisodios

    leidos: list[str] = []
    bufer = BuferEpisodios.__new__(BuferEpisodios)
    bufer._hallados = lambda consulta: [('a', 'P'), ('b', 'P'), ('c', 'P')]
    bufer.leer = lambda i: leidos.append(i) or SimpleNamespace(episode_id=i, clase=SimpleNamespace(value='otra'))
    vista = bufer.iterar(Consulta())
    assert leidos == [] and next(vista).episode_id == 'a' and leidos == ['a'], 'iterar leyó por adelantado'
    assert [e.episode_id for e in bufer.consultar(Consulta())] == ['a', 'b', 'c']

    def sin_lista(_consulta):
        raise AssertionError('_muestras cargó la lista entera')

    bufer.consultar = sin_lista
    leidos.clear()
    assert orc._muestras(bufer, Consulta()) == ([], []) and leidos == ['a', 'b', 'c']
