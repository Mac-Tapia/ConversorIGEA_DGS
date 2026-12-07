"""Spec 082, T16: la PINN del gemelo por minilotes, con el objetivo normalizado y el peso de la física adaptativo.

Investigación del 2026-12-06 (P4): el modelo en uso no aprende de los datos (su término de datos vale 2,488·10⁻⁵ p.u.² en
la época 0 y 2,493·10⁻⁵ en la última) porque se entrena con un grafo por paso, sin normalizar y con un peso físico fijo de
10⁻⁴ frente a un término físico de 0,31 a 0,95 p.u.². Ninguna prueba entrena de verdad ni usa la GPU: las fórmulas se
comprueban en la CPU con grafos sintéticos pequeños; la de las épocas da dos vueltas a una red de ocho ocultas.
"""
from __future__ import annotations

import json
import random
import shlex
from contextlib import nullcontext
from types import SimpleNamespace

import numpy as np
import pytest

pp = pytest.importorskip('pandapower')         # antes que PyTorch (ver test_pinn_fisica_y_fronteras)
torch = pytest.importorskip('torch')

from apoyo import cargar_herramienta, contrato_fisico
from test_pinn_colab import _paquete_minimo

from convertersmartgrid.adaptadores.digital_twin import oraculo as orc
from convertersmartgrid.aplicacion import entrenamiento_remoto as er

CPU = torch.device('cpu')
#: Lo que añade la T16: con el código anterior cada prueba cae en la aserción de ``_api`` y dice qué falta, no en un
#: ``AttributeError`` ni en un ``TypeError`` de la configuración.
CAMPOS_T16 = ('lote', 'normalizar_objetivo', 'objetivo_media', 'objetivo_desviacion', 'peso_adaptativo', 'alfa_peso',
              'cada_peso')


def _api(*nombres: str) -> None:
    faltan = [n for n in nombres if not hasattr(orc, n)]
    faltan += [f'Entrenamiento.{c}' for c in CAMPOS_T16 if c not in orc.Entrenamiento.__dataclass_fields__]
    assert not faltan, f'082 T16: falta {", ".join(faltan)}'


def _grafo(semilla: int, n: int, *, acoplador: bool = False, isla: bool = False) -> dict:
    """Una red radial sintética; con ``acoplador``, la fuente unida a su barra por uno; con ``isla``, dos barras sin fuente."""
    rnd = random.Random(semilla)
    nodos = {f'N{i}': {'kv': 10.0, 'p_mw': 0.0 if i == 0 else rnd.uniform(0.05, 0.25),
                       'q_mvar': 0.0 if i == 0 else rnd.uniform(0.01, 0.08), 'fuente': i == 0,
                       'v_pu': 1.01 if i == 0 else None} for i in range(n)}
    ramas = [{'id': f'L{i}', 'desde': f'N{rnd.randrange(max(0, i - 3), i)}', 'hasta': f'N{i}', 'cerrada': True,
              'r_ohm': rnd.uniform(0.2, 0.8), 'x_ohm': rnd.uniform(0.2, 0.6), 'inom_ka': 0.2} for i in range(1, n)]
    if acoplador:
        nodos['N0b'] = {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': False}
        ramas.append({'id': 'K', 'clase': 'ElmCoup', 'desde': 'N0', 'hasta': 'N0b', 'cerrada': True, 'r_ohm': 0.0,
                      'x_ohm': 0.0, 'inom_ka': 0.0})
        ramas.append({'id': 'Lk', 'desde': 'N0b', 'hasta': f'N{n - 1}', 'cerrada': True, 'r_ohm': 0.9, 'x_ohm': 0.5,
                      'inom_ka': 0.2})
    if isla:
        nodos['I1'] = {'kv': 10.0, 'p_mw': 0.1, 'q_mvar': 0.02, 'fuente': False}
        nodos['I2'] = {'kv': 10.0, 'p_mw': 0.1, 'q_mvar': 0.02, 'fuente': False}
        ramas.append({'id': 'Li', 'desde': 'I1', 'hasta': 'I2', 'cerrada': True, 'r_ohm': 0.4, 'x_ohm': 0.3,
                      'inom_ka': 0.2})
    return {'version': orc.VERSION_GRAFO, **contrato_fisico(), 'nodos': nodos, 'ramas': ramas}


def _muestra(semilla: int, n: int, **extra) -> orc.Muestra:
    """La muestra con etiquetas que no son la física: las de la carga a corriente constante, como un DIgSILENT distinto."""
    g = _grafo(semilla, n, **extra)
    etiquetas = orc.ModeloMallado(exponente=1.0).predecir(g)
    return orc.muestra(g, {k: float(v) for k, v in zip(etiquetas['ids'], etiquetas['v'], strict=True) if v > 0})


def _item(m: orc.Muestra, dtype=torch.float64):
    """Lo que ``_entrenar_en`` prepara de cada muestra: física, entradas de la red, objetivo y máscara."""
    x, ar, e = orc._tensores(m, CPU)
    return (orc._fisica(m, CPU, 0.0, dtype=dtype), x.to(dtype), ar, e.to(dtype),
            torch.tensor(m.v, dtype=dtype), torch.tensor(m.mascara))


def _muestras():
    return [_muestra(3, 9), _muestra(4, 6, acoplador=True), _muestra(5, 12, isla=True)]


def _prediccion(item, semilla: int):
    """Una tensión y un ángulo cualesquiera alrededor de la base, en float64, para comparar fórmulas."""
    gen = torch.Generator().manual_seed(semilla)
    x = item[1]
    return (x[:, 5] + 0.01 * torch.randn(x.shape[0], generator=gen, dtype=x.dtype),
            x[:, 6] + 0.01 * torch.randn(x.shape[0], generator=gen, dtype=x.dtype))


def test_082_rf33_el_lote_da_los_terminos_de_cada_grafo_por_separado():
    """082:RF-33 — en la unión disjunta de tres grafos (uno con acoplador y otro con una isla sin fuente) los términos de
    datos, física y fronteras son la media de los de cada grafo calculados por separado con ``_terminos_torch``."""
    _api('juntar_lote', 'terminos_por_grafo', 'terminos_del_lote')
    items = [_item(m) for m in _muestras()]
    predicciones = [_prediccion(it, k) for k, it in enumerate(items)]
    separados = [orc._terminos_torch(it[0], v, th, it[4], it[5]) for it, (v, th) in zip(items, predicciones, strict=True)]
    f, x, ar, _e, v, mascara = orc.juntar_lote(items)
    assert x.shape[0] == sum(it[1].shape[0] for it in items) and ar.shape[1] == sum(it[2].shape[1] for it in items)
    vp, th = torch.cat([p[0] for p in predicciones]), torch.cat([p[1] for p in predicciones])
    por_grafo = orc.terminos_por_grafo(f, vp, th, v, mascara)
    lote = orc.terminos_del_lote(f, vp, th, v, mascara)
    for clave in ('datos', 'fisica', 'fronteras'):
        esperado = torch.stack([s[clave] for s in separados])
        assert torch.allclose(por_grafo[clave], esperado, rtol=1e-10, atol=1e-14), clave
        assert torch.allclose(lote[clave], esperado.mean(), rtol=1e-10, atol=1e-14), clave


def test_082_rf33_la_red_ve_cada_grafo_del_lote_como_si_estuviera_solo():
    """082:RF-33 — los mensajes no cruzan de un grafo a otro del lote: la salida de la red es la de cada grafo solo."""
    _api('juntar_lote')
    torch.manual_seed(0)
    red = orc._red(8, 3).double()
    with torch.no_grad():
        for p in red.salida[-1].parameters():
            p.normal_(0.0, 0.5)
    items = [_item(m) for m in _muestras()]
    _f, x, ar, e, _v, _m = orc.juntar_lote(items)
    with torch.no_grad():
        juntos = red(x, ar, e)
        solos = [red(it[1], it[2], it[3]) for it in items]
    assert torch.allclose(juntos[0], torch.cat([s[0] for s in solos]), atol=1e-12)
    assert torch.allclose(juntos[1], torch.cat([s[1] for s in solos]), atol=1e-12)


def test_082_rf33_el_gradiente_del_lote_es_la_media_de_los_de_cada_grafo():
    """082:RF-33 — un paso con el lote mueve los pesos como la media de los pasos de cada grafo: la pérdida del lote es
    la media de las pérdidas por grafo, no la de sus nodos juntos (un grafo grande no pesa más que uno pequeño)."""
    _api('juntar_lote', 'terminos_del_lote')
    torch.manual_seed(1)
    red = orc._red(8, 2).double()
    with torch.no_grad():
        for p in red.salida[-1].parameters():
            p.normal_(0.0, 0.3)
    items = [_item(m) for m in _muestras()]

    def gradiente(perdida):
        red.zero_grad()
        perdida.backward()
        return torch.cat([p.grad.flatten() for p in red.parameters()])

    def perdida(t):
        return t['datos'] + 1e-4 * t['fisica']

    solos = torch.stack([gradiente(perdida(orc._terminos_torch(it[0], *red(it[1], it[2], it[3]), it[4], it[5])))
                         for it in items])
    f, x, ar, e, v, mascara = orc.juntar_lote(items)
    lote = gradiente(perdida(orc.terminos_del_lote(f, *red(x, ar, e), v, mascara)))
    assert torch.allclose(lote, solos.mean(dim=0), rtol=1e-9, atol=1e-14)


def test_082_rf34_el_termino_de_datos_es_el_de_la_diferencia_normalizada():
    """082:RF-34 — la media y la desviación son las de V_DIgSILENT − V_física en las barras medidas del entrenamiento,
    y el término de datos escalado es el error cuadrático de esa diferencia normalizada."""
    _api('normalizacion_objetivo', 'escala_de_datos', 'PISO_DESVIACION_OBJETIVO')
    muestras = _muestras()
    media, desviacion = orc.normalizacion_objetivo(muestras)
    diferencias = np.concatenate([(m.v - orc._con_base(m)[:, 5])[m.mascara] for m in muestras])
    assert media == pytest.approx(float(diferencias.mean()), rel=1e-12)
    assert desviacion == pytest.approx(float(diferencias.std()), rel=1e-12)
    assert desviacion > orc.PISO_DESVIACION_OBJETIVO, 'las etiquetas no son la física: la desviación no es el piso'
    cfg = orc.Entrenamiento(normalizar_objetivo=True, objetivo_media=media, objetivo_desviacion=desviacion)
    it = _item(muestras[0])
    v, _th = _prediccion(it, 9)
    base, objetivo, mascara = it[1][:, 5], it[4], it[5]
    normalizada = (((v - base - media) / desviacion) - ((objetivo - base - media) / desviacion))[mascara]
    datos = ((v - objetivo)[mascara] ** 2).mean()
    assert float(orc.escala_de_datos(cfg) * datos) == pytest.approx(float((normalizada ** 2).mean()), rel=1e-10)
    assert orc.escala_de_datos(orc.Entrenamiento()) == 1.0, 'sin normalizar, el término de datos es el de siempre'


def test_082_rf34_una_fisica_igual_a_las_etiquetas_no_divide_por_cero():
    """082:RF-34 — si la física ya reproduce las etiquetas, la desviación es el piso declarado y no cero."""
    _api('normalizacion_objetivo', 'PISO_DESVIACION_OBJETIVO')
    g = _grafo(6, 7)
    p = orc.ModeloMallado().predecir(g)
    m = orc.muestra(g, {k: float(v) for k, v in zip(p['ids'], p['v'], strict=True)})
    _media, desviacion = orc.normalizacion_objetivo([m])
    assert desviacion == orc.PISO_DESVIACION_OBJETIVO


def test_082_rf35_el_modelo_guardado_conserva_su_normalizacion(tmp_path):
    """082:RF-35 — la media y la desviación viajan en la configuración del modelo y vuelven igual al reabrirlo."""
    _api('completar_configuracion', 'normalizacion_objetivo')
    muestras = _muestras()
    cfg = orc.completar_configuracion(orc.Entrenamiento(ocultas=8, pasos=2, normalizar_objetivo=True), muestras)
    media, desviacion = orc.normalizacion_objetivo(muestras)
    assert (cfg.objetivo_media, cfg.objetivo_desviacion) == (media, desviacion)
    sin = orc.completar_configuracion(orc.Entrenamiento(ocultas=8, pasos=2), muestras)
    assert sin.objetivo_media is None and sin.objetivo_desviacion is None, 'sin pedirlo no se normaliza nada'
    torch.manual_seed(2)
    oraculo = orc.OraculoPINN([orc._red(8, 2).state_dict()], cfg, {'x_min': [], 'x_max': [], 'nodos': [1, 1]})
    carpeta = orc.guardar(oraculo, SimpleNamespace(raiz=tmp_path), {})
    reabierto = orc._abrir_carpeta(carpeta)
    assert reabierto.cfg.normalizar_objetivo is True
    assert (reabierto.cfg.objetivo_media, reabierto.cfg.objetivo_desviacion) == (media, desviacion)


def _red_con_correccion(semilla: int):
    torch.manual_seed(semilla)
    red = orc._red(8, 2).double()
    with torch.no_grad():
        for p in red.salida[-1].parameters():
            p.normal_(0.0, 0.3)
    return red


def test_082_rf36_el_peso_adaptativo_es_el_de_wang_teng_y_perdikaris():
    """082:RF-36 — λ̂ = max|∇θ L_datos| / media|∇θ L_física| sobre todos los pesos y λ ← (1 − α)·λ + α·λ̂ (Wang, Teng y
    Perdikaris, 2021, algoritmo 1), con los gradientes de cada término calculados por separado."""
    _api('peso_adaptativo')
    red = _red_con_correccion(3)
    it = _item(_muestras()[0])
    t = orc._terminos_torch(it[0], *red(it[1], it[2], it[3]), it[4], it[5])
    red.zero_grad(set_to_none=True)
    nuevo = orc.peso_adaptativo(red, t['datos'], t['fisica'], 1e-4, 0.9)
    assert all(p.grad is None for p in red.parameters()), 'medir el peso no deja gradientes para el paso del optimizador'

    def gradientes(termino):
        red.zero_grad()
        termino.backward(retain_graph=True)
        return torch.cat([(p.grad if p.grad is not None else torch.zeros_like(p)).flatten() for p in red.parameters()])

    g_datos, g_fisica = gradientes(t['datos']).abs(), gradientes(t['fisica']).abs()
    esperado = 0.1 * 1e-4 + 0.9 * float(g_datos.max() / g_fisica.mean())
    assert nuevo == pytest.approx(esperado, rel=1e-9)
    sin_fisica = orc.peso_adaptativo(red, t['datos'], 0.0 * t['fisica'], 1e-4, 0.9)
    assert sin_fisica == 1e-4, 'sin gradiente de la física no hay cociente: se queda el peso anterior'


def test_082_rf36_cada_epoca_deja_su_peso_de_la_fisica():
    """082:RF-36, 082:RF-33 — dos épocas en la CPU con lotes de dos grafos: cada época deja sus términos y su peso
    adaptativo; sin pedirlo, los términos son los de siempre."""
    _api('completar_configuracion')
    muestras = _muestras()
    base = {'epocas': 2, 'ocultas': 8, 'pasos': 2, 'cada': 1, 'paciencia': 5}
    terminos: list = []
    cfg = orc.Entrenamiento(**base, lote=2, normalizar_objetivo=True, peso_adaptativo=True, cada_peso=1)
    estado = orc._entrenar_en(muestras, orc.completar_configuracion(cfg, muestras), None, lambda _m: None, CPU,
                              validacion=muestras[:1], terminos=terminos)
    assert estado and [t['epoca'] for t in terminos] == [0, 1]
    assert all(t['peso_fisico'] > 0 and np.isfinite(t['peso_fisico']) for t in terminos)
    assert all(np.isfinite(t[k]) for t in terminos for k in ('datos', 'fisica', 'fronteras'))
    fijos: list = []
    orc._entrenar_en(muestras, orc.Entrenamiento(**base), None, lambda _m: None, CPU, terminos=fijos)
    assert all(set(t) == {'epoca', 'datos', 'fisica', 'fronteras'} for t in fijos)


def test_082_rf37_un_modelo_json_sin_las_opciones_entrena_como_antes():
    """082:RF-37 — la configuración de un ``modelo.json`` de antes (sin los campos nuevos) es un grafo por paso, el
    objetivo sin normalizar, el peso físico fijo y la arquitectura ``csg``; con ella el bucle no junta grafos."""
    _api('escala_de_datos')
    anterior = {'epocas': 1000, 'lr': 0.003, 'peso_fisico': 0.0001, 'ocultas': 64, 'pasos': 8, 'semilla': 13,
                'exponente_carga': 0.0, 'fisica': 'mallado', 'paciencia': 60, 'cada': 5, 'lr_min': 1e-05,
                'recorte': 1.0, 'cobertura': 0.9, 'arquitectura': 'csg', 'peso_fronteras': 0.0, 'residuo_tope': 0.05}
    cfg = orc.Entrenamiento(**anterior)
    assert (cfg.lote, cfg.normalizar_objetivo, cfg.peso_adaptativo, cfg.objetivo_desviacion, cfg.fichas_sed) == \
        (1, False, False, None, None)
    assert orc.escala_de_datos(cfg) == 1.0


def test_082_rf37_con_un_grafo_por_paso_no_se_junta_nada(monkeypatch):
    """082:RF-37 — con ``lote=1`` cada paso es el de antes: un grafo, sus términos de ``_terminos_torch``."""
    _api('juntar_lote')
    monkeypatch.setattr(orc, 'juntar_lote', lambda *_a: pytest.fail('con un grafo por paso no se junta nada'))
    orc._entrenar_en(_muestras(), orc.Entrenamiento(epocas=1, ocultas=8, pasos=2), None, lambda _m: None, CPU)


def test_082_rf38_la_gpu_grande_pide_las_opciones_nuevas_y_la_herramienta_las_pasa(tmp_path, monkeypatch):
    """082:RF-38 — los ajustes de la GPU grande piden minilotes, objetivo normalizado, peso adaptativo y ``csg2``, y
    ``tools/digital_twin_entrenar.py --solo-entrenar`` los lleva a ``entrenar_colab``."""
    _api()
    ajustes = shlex.split(er.AJUSTES_GPU_GRANDE['pinn_gemelo'])
    for opcion in ('--lote', '--normalizar-objetivo', '--peso-adaptativo', '--arquitectura'):
        assert opcion in ajustes, opcion
    assert ajustes[ajustes.index('--arquitectura') + 1] == 'csg2'
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    herramienta = cargar_herramienta('digital_twin_entrenar.py')
    vistos: dict = {}
    monkeypatch.setattr(orc, 'dispositivo', lambda *_a, **_k: 'doble')
    monkeypatch.setattr('convertersmartgrid.aplicacion.trabajadores_ml.turno_gpu', lambda *_a, **_k: nullcontext())
    monkeypatch.setattr(orc, 'entrenar_colab', lambda _datos, _salida, **k: vistos.update(k) or {'origen': 'colab'})
    rc = herramienta.main(['--solo-entrenar', str(tmp_path / 'datos'), '--salida', str(tmp_path / 'salida'),
                           '--semilla', '11', '--raiz', str(tmp_path / 'bufer'),
                           '--output-json', str(tmp_path / 'resumen.json'), '--epocas', '1000', *ajustes[2:]])
    assert rc == 0
    lote = int(ajustes[ajustes.index('--lote') + 1])
    # 082:RF-63: con la muestra por alimentador, que comprueba ``test_pinn_subred``.
    assert vistos['ajustes'] == {'lote': lote, 'normalizar_objetivo': True, 'peso_adaptativo': True,
                                 'arquitectura': 'csg2', 'muestra': 'alimentador'}


def test_082_rf38_colab_entrena_con_los_ajustes_y_los_guarda(tmp_path, monkeypatch):
    """082:RF-38, 082:RF-35, 082:RF-44 — ``entrenar_colab`` aplica los ajustes, completa la normalización y las fichas
    antes de ajustar los miembros y deja todo en el ``modelo.json`` del candidato."""
    _api()
    vistos = []

    def miembro(ms, cfg, inicial=None, log=None, validacion=(), historial=None, al_validar=None, terminos=None):
        vistos.append(cfg)
        historial.append((0, 0.001))
        return {'peso': torch.zeros(1)}

    monkeypatch.setattr(orc, 'entrenar_miembro', miembro)
    monkeypatch.setattr(orc, 'dispositivo', lambda *_a, **_k: 'doble')
    monkeypatch.setattr(orc, 'calibrar_conforme', lambda *_a: None)
    salida = tmp_path / 'candidato'
    orc.entrenar_colab(_paquete_minimo(tmp_path / 'datos'), salida, semilla=3, epocas=1,
                       ajustes={'lote': 8, 'normalizar_objetivo': True, 'peso_adaptativo': True, 'arquitectura': 'csg2'})
    assert vistos and all(c.lote == 8 and c.peso_adaptativo and c.arquitectura == 'csg2' for c in vistos)
    assert all(c.objetivo_desviacion is not None and c.fichas_sed is not None for c in vistos)
    meta = json.loads((salida / 'modelo.json').read_text(encoding='utf-8'))
    assert meta['cfg']['lote'] == 8 and meta['cfg']['objetivo_desviacion'] == vistos[0].objetivo_desviacion
    assert meta['cfg']['fichas_sed'] == vistos[0].fichas_sed
    with pytest.raises(ValueError, match='arquitectura'):
        orc.entrenar_colab(_paquete_minimo(tmp_path / 'otros'), tmp_path / 'otro', ajustes={'arquitectura': 'nada'})
