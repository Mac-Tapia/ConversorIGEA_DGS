"""Diagnóstico por alimentador y obras que le corresponden (spec 118, RF-6, RF-7, RF-8 y RF-23).

Redes radiales sorteadas: troncal y una rama de largo variable, caídas repartidas al azar y límites sorteados como los
daría un perfil. Ningún nombre real de alimentador, sistema ni empresa; ningún tamaño fijo.
"""
from __future__ import annotations

import random
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from convertersmartgrid.dominio import diagnostico_obras as do

SEMILLAS = list(range(12))


def _limites(rng: random.Random, **extra) -> do.Limites:
    p = SimpleNamespace(tension_min_pu=rng.uniform(0.90, 0.95), tension_max_pu=rng.uniform(1.03, 1.07),
                        cargabilidad_max_pct=rng.uniform(80.0, 100.0), linea_larga_km=rng.uniform(5.0, 15.0),
                        regulador_min_km=rng.uniform(15.0, 30.0))
    return do.Limites.de_parametros(p, **extra)


def _red(rng: random.Random, lim: do.Limites, *, u_final: float, r_x: tuple[float, float] = (1.0, 0.3),
         calientes: int = 0, maniobra: bool = False):
    """Una troncal de ``n`` tramos con caídas sorteadas hasta ``u_final`` en su última barra y una rama de caída mínima.

    ``calientes``: cuántos tramos de la troncal concentran la caída (peso 10 frente a 1). ``r_x``: la R y la X por tramo.
    """
    n = rng.randint(4, 14)
    barras = [f'b{k}' for k in range(n + 1)]
    hot = set(rng.sample(range(n), calientes)) if calientes else set()
    pesos = [10.0 if k in hot else rng.uniform(0.8, 1.2) for k in range(n)]
    total = 1.0 - u_final
    u = {barras[0]: 1.0}
    for k in range(n):
        u[barras[k + 1]] = u[barras[k]] - total * pesos[k] / sum(pesos)
    con_maniobra = set(rng.sample(range(n), rng.randint(1, max(1, n // 3)))) if maniobra else set()
    tramos = [do.Tramo(f't{k}', barras[k], barras[k + 1], troncal=True,
                       maniobra=(f'm{k}' if k in con_maniobra else None),
                       r_ohm=r_x[0] * rng.uniform(0.9, 1.1), x_ohm=r_x[1] * rng.uniform(0.9, 1.1),
                       largo_km=rng.uniform(0.2, 1.5)) for k in range(n)]
    j = rng.randint(0, n - 2)
    m = rng.randint(1, 5)
    previa = barras[j]
    for i in range(m):
        b = f'c{i}'
        u[b] = u[previa] - 1e-6
        tramos.append(do.Tramo(f'r{i}', previa, b, r_ohm=r_x[0], x_ohm=r_x[1], largo_km=0.1))
        previa = b
    carga = {t.nombre: rng.uniform(5.0, lim.cargabilidad_max_pct - 5.0) for t in tramos}
    seds = [f's{i}' for i in range(rng.randint(1, 8))]
    carga_sed = {s: rng.uniform(10.0, lim.cargabilidad_max_pct - 5.0) for s in seds}
    return SimpleNamespace(u=u, tramos=tramos, barras=barras, carga=carga, seds=seds, carga_sed=carga_sed,
                           pesos=pesos, hot=hot)


def _entrada(red, nombre='alim', **extra) -> do.EntradaDiagnostico:
    datos = {'alimentador': nombre, 'converge': True, 'u': red.u, 'carga_tramos': red.carga,
             'carga_sed': red.carga_sed, 'barras_media': list(red.u), 'tramos': red.tramos, 'seds': red.seds,
             'p_cabecera_mw': 1.0, 'q_cabecera_mvar': 0.2, **extra}
    return do.EntradaDiagnostico(**datos)


def _familias(diag) -> list[str]:
    return [o.familia for o in do.obras_por_diagnostico(diag)]


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_no_converge_pide_revision_fisica_antes_que_obras(semilla):
    """118:RF-6, RF-8: sin convergencia, solo «no converge» y la revisión física; ninguna obra de la escalera."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    red = _red(rng, lim, u_final=lim.tension_min_pu - 0.05, calientes=1)
    cargas = [do.CargaNueva(f'n{i}', red.barras[-1]) for i in range(rng.randint(0, 4))]
    diag = do.diagnosticar(_entrada(red, converge=False, cargas_nuevas=cargas), lim)
    assert diag.clases == (do.NO_CONVERGE,)
    obras = do.obras_por_diagnostico(diag)
    assert [o.familia for o in obras] == [do.REVISION_FISICA]
    assert obras[0].elementos == tuple(c.nombre for c in cargas)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_reactivo_alto_pide_bancos_y_no_terna(semilla):
    """118:RF-6, RF-7: tensión baja con la caída sobre todo reactiva (X·Q > R·P): bancos, ni sección ni terna."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    red = _red(rng, lim, u_final=lim.tension_min_pu - rng.uniform(0.005, 0.04), r_x=(0.2, 1.0))
    diag = do.diagnosticar(_entrada(red, p_cabecera_mw=rng.uniform(0.5, 2.0),
                                    q_cabecera_mvar=rng.uniform(1.0, 3.0)), lim)
    assert do.REACTIVO in diag.clases and do.CAIDA_TRONCAL not in diag.clases
    assert _familias(diag) == [do.BANCOS]
    assert diag.de(do.REACTIVO).detalle['barras'][0] == red.barras[-1]   # la más baja, primero


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_factor_de_potencia_bajo_del_perfil_tambien_es_reactivo(semilla):
    """118:RF-6, RF-23: con el FP objetivo del perfil, una cabecera por debajo es reactivo aunque falte la impedancia."""
    rng = random.Random(semilla)
    lim = _limites(rng, fp_objetivo=rng.uniform(0.92, 0.97))
    red = _red(rng, lim, u_final=lim.tension_min_pu - 0.02)
    sin_z = [do.Tramo(t.nombre, t.desde, t.hasta, t.troncal) for t in red.tramos]
    diag = do.diagnosticar(_entrada(red, tramos=sin_z, p_cabecera_mw=1.0, q_cabecera_mvar=1.0), lim)
    assert do.REACTIVO in diag.clases
    assert _familias(diag)[0] == do.BANCOS        # los bancos antes que cualquier obra de línea (063:RF-21)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_caida_en_la_troncal_pide_seccion_y_terna_en_los_tramos_de_mayor_caida(semilla):
    """118:RF-6, RF-7: caída resistiva concentrada en unos tramos: sección y terna solo en ellos, sin bancos."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    calientes = rng.randint(1, 3)
    red = _red(rng, lim, u_final=lim.tension_min_pu - rng.uniform(0.01, 0.05), r_x=(1.0, 0.1), calientes=calientes)
    diag = do.diagnosticar(_entrada(red, p_cabecera_mw=2.0, q_cabecera_mvar=0.3), lim)
    assert do.CAIDA_TRONCAL in diag.clases and do.REACTIVO not in diag.clases
    h = diag.de(do.CAIDA_TRONCAL)
    caidas = {t.nombre: red.u[t.desde] - red.u[t.hasta] for t in red.tramos if t.troncal}
    esperados, juntos = [], 0.0
    for n in sorted(caidas, key=lambda n: (-caidas[n], n)):
        if juntos >= do.FRACCION_CAIDA_TRAMOS * sum(caidas.values()):
            break
        esperados.append(n)
        juntos += caidas[n]
    assert list(h.detalle['tramos']) == esperados and h.detalle['en_troncal']
    assert h.detalle['tramos'][0] in {f't{k}' for k in red.hot}      # un tramo de los que concentran la caída
    assert len(h.detalle['tramos']) < len(caidas)
    obras = do.obras_por_diagnostico(diag)
    assert [o.familia for o in obras][:2] == [do.SECCION, do.TERNA] and do.BANCOS not in [o.familia for o in obras]
    assert all(o.elementos == tuple(esperados) for o in obras if o.familia in (do.SECCION, do.TERNA))


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_sobrecarga_de_tramo_y_de_sed(semilla):
    """118:RF-6, RF-7: tramo sobrecargado → sección o terna en él; SED sobrecargada → transformador de su ficha."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    red = _red(rng, lim, u_final=lim.tension_min_pu + 0.02)
    tramo = rng.choice(red.tramos).nombre
    sed = rng.choice(red.seds)
    carga = {**red.carga, tramo: lim.cargabilidad_max_pct + rng.uniform(1, 50)}
    carga_sed = {**red.carga_sed, sed: lim.cargabilidad_max_pct + rng.uniform(1, 80), 'de_otro': 999.0}
    diag = do.diagnosticar(_entrada(red, carga_tramos=carga, carga_sed=carga_sed), lim)
    assert diag.clases == (do.SOBRECARGA_TRAMO, do.SOBRECARGA_SED)
    obras = {o.familia: o for o in do.obras_por_diagnostico(diag)}
    # 118:RF-44, RF-46: la migración de tensión también alivia el tramo (menos corriente), como candidata de largo plazo.
    assert list(obras) == [do.TRANSFORMADOR, do.SECCION, do.TERNA, do.MIGRACION]
    assert obras[do.TRANSFORMADOR].elementos == (sed,)           # la SED de otro alimentador no entra
    assert obras[do.SECCION].elementos == (tramo,) == obras[do.TERNA].elementos


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_vecino_holgado_con_maniobra_pide_transferencia(semilla):
    """118:RF-6, RF-7: sin margen y con un vecino holgado, transferencia en un punto de maniobra (098:RF-11)."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    red = _red(rng, lim, u_final=lim.tension_min_pu - 0.02, calientes=1, maniobra=True)
    holgado = do.Vecino('vecino_a', lim.tension_min_pu + 0.05, lim.cargabilidad_max_pct - 30, rng.uniform(10, 900))
    justo = do.Vecino('vecino_b', lim.tension_min_pu + 0.001, 10.0, 1.0)
    diag = do.diagnosticar(_entrada(red, vecinos=[justo, holgado]), lim)
    h = diag.de(do.TRANSFERENCIA)
    assert h is not None and h.detalle['vecinos'] == ('vecino_a',)
    maniobras = {t.maniobra for t in red.tramos if t.maniobra}
    obra = next(o for o in do.obras_por_diagnostico(diag) if o.familia == do.FAMILIA_TRANSFERENCIA)
    assert obra.elementos and set(obra.elementos) <= maniobras


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_sin_maniobra_no_hay_transferencia(semilla):
    """118:RF-7: con un vecino holgado pero ningún interruptor ni seccionador, no se propone y se dice (098:RF-11)."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    red = _red(rng, lim, u_final=lim.tension_min_pu - 0.02, calientes=1, maniobra=False)
    holgado = do.Vecino('vecino_a', lim.tension_min_pu + 0.05, 10.0, 100.0)
    diag = do.diagnosticar(_entrada(red, vecinos=[holgado]), lim)
    assert do.TRANSFERENCIA not in diag.clases
    assert do.FAMILIA_TRANSFERENCIA not in _familias(diag)
    assert any('no se propone la transferencia' in a for a in diag.avisos)   # sin citas internas en el aviso


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_carga_lejana_pide_troncal_nueva_antes_que_set_nueva(semilla):
    """118:RF-6, RF-7: carga nueva lejos de la red: terna y troncal nueva desde su celda; la SET nueva, la última."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    red = _red(rng, lim, u_final=lim.tension_min_pu - 0.03, calientes=1)
    lejos = do.CargaNueva('nueva_lejos', red.barras[-1], camino_km=rng.uniform(1, 5),
                          distancia_red_km=lim.linea_larga_km + rng.uniform(0, 10))
    cerca = do.CargaNueva('nueva_cerca', red.barras[1], camino_km=0.1, distancia_red_km=0.0)
    diag = do.diagnosticar(_entrada(red, cargas_nuevas=[cerca, lejos]), lim)
    assert diag.clases[0] == do.CARGA_LEJANA and diag.de(do.CARGA_LEJANA).detalle['cargas'] == ('nueva_lejos',)
    familias = _familias(diag)
    assert familias[-1] == do.SET_NUEVA
    assert familias.index(do.TERNA) < familias.index(do.EXPRESO) < familias.index(do.SET_NUEVA)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_sin_problema_ninguna_obra(semilla):
    """118:RF-6, RF-7: dentro de límites, «sin problema» y ninguna obra, aunque haya un vecino holgado."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    red = _red(rng, lim, u_final=lim.tension_min_pu + rng.uniform(0.001, 0.04), maniobra=True)
    diag = do.diagnosticar(_entrada(red, vecinos=[do.Vecino('vecino_a', 1.0, 5.0, 10.0)]), lim)
    assert diag.clases == (do.SIN_PROBLEMA,)
    assert do.obras_por_diagnostico(diag) == ()


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_tension_solo_en_media_y_por_su_fase_mas_baja(semilla):
    """118:RF-6: una barra de baja fuera de límites no cuenta; una fase de media por debajo, sí (082, por fases)."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    red = _red(rng, lim, u_final=lim.tension_min_pu + 0.03)
    u = {**red.u, 'baja_1': lim.tension_min_pu - 0.2}
    diag = do.diagnosticar(_entrada(red, u=u, barras_media=list(red.u)), lim)
    assert diag.clases == (do.SIN_PROBLEMA,)
    fase = rng.choice(red.barras[1:])
    diag = do.diagnosticar(_entrada(red, u_fases={fase: (1.0, lim.tension_min_pu - 0.01, 1.0)}), lim)
    assert diag.de(do.CAIDA_TRONCAL) is not None and diag.de(do.CAIDA_TRONCAL).detalle['barra'] == fase
    sin_media = do.diagnosticar(_entrada(red, u=u, barras_media=[]), lim)
    assert sin_media.clases == (do.SIN_PROBLEMA,) and sin_media.avisos


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_varias_clases_ordenadas_por_gravedad(semilla):
    """118:RF-6: varias a la vez, de más a menos grave; las familias, en el orden de la escalera y sin repetir."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    red = _red(rng, lim, u_final=lim.tension_min_pu - 0.03, calientes=2, maniobra=True)
    carga = {**red.carga, red.tramos[0].nombre: lim.cargabilidad_max_pct + 10}
    carga_sed = {**red.carga_sed, red.seds[0]: lim.cargabilidad_max_pct + 10}
    vecino = do.Vecino('vecino_a', 1.0, 5.0, 10.0)
    diag = do.diagnosticar(_entrada(red, carga_tramos=carga, carga_sed=carga_sed, vecinos=[vecino]), lim)
    assert list(diag.clases) == sorted(diag.clases, key=do.ORDEN_GRAVEDAD.index)
    assert {do.SOBRECARGA_TRAMO, do.SOBRECARGA_SED, do.CAIDA_TRONCAL, do.TRANSFERENCIA} <= set(diag.clases)
    familias = _familias(diag)
    assert familias == sorted(set(familias), key=do.ORDEN_FAMILIAS.index)
    obras = {o.familia: o for o in do.obras_por_diagnostico(diag)}
    assert red.tramos[0].nombre in obras[do.SECCION].elementos     # el sobrecargado, junto a los de mayor caída


def test_se_alimenta_de_la_medida_del_oraculo_y_de_los_parametros_del_perfil():
    """118:RF-6, RF-23: las estructuras reales sin cambiarlas: ``Medida`` del oráculo y ``Parametros`` de la escalera."""
    from convertersmartgrid.adaptadores.optimizacion_oraculo import Medida
    from convertersmartgrid.aplicacion.escalera_optima import Parametros

    p = Parametros(cumplimiento=0.9, sorteos=10, semilla=1, tolerancia_pu=0.0, tolerancia_carga_pct=0.0,
                   max_variantes=10, tasa=0.1, vida=20, tension_min_pu=0.95, tension_max_pu=1.05,
                   cargabilidad_max_pct=100.0)
    lim = do.Limites.de_parametros(p)
    assert (lim.tension_min_pu, lim.cargabilidad_max_pct, lim.linea_larga_km) == (0.95, 100.0, p.linea_larga_km)
    medida = Medida(converge=True, u={'x0': 1.0, 'x1': 0.97}, carga={'y0': 120.0}, perdidas_kw=1.0, v_min=0.97,
                    carga_trafos={'z0': 50.0})
    tramo = do.Tramo.de_lectura({'nombre': 'y0', 'desde': 'x0', 'hasta': 'x1', 'maniobra': {'nombre': 'w0'}}, True)
    entrada = do.EntradaDiagnostico.desde_medida('alim', medida, barras_media=['x0', 'x1'], tramos=[tramo])
    diag = do.diagnosticar(entrada, lim)
    assert diag.clases == (do.SOBRECARGA_TRAMO,) and tramo.maniobra == 'w0'
    assert do.diagnosticar(do.EntradaDiagnostico.desde_medida('alim', medida.para_criterio()), lim).avisos
    vecino = do.Vecino.de_lectura({'alimentador': 'v', 'u_min': 1.0, 'carga_max_pct': 10, 'distancia_m': 5})
    assert vecino.u_min == 1.0 and vecino.distancia_m == 5.0


def test_sin_nombres_de_alimentadores_ni_empresas_en_el_codigo():
    """118:RF-23: el módulo no lleva códigos de alimentador (letras y tres cifras) ni constantes de una empresa."""
    texto = Path(do.__file__).read_text(encoding='utf-8')
    assert not re.findall(r'\b[A-Z]{2,4}\d{3}\b', texto)
    assert not re.findall(r'EPSG:\d+', texto)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_caida_y_lejana_ofrecen_migracion_traslado_alimentador_y_troncal_nuevos(semilla):
    """118:RF-44, RF-46: la caída en la troncal ofrece también migración, alimentador y troncal nuevos (largo plazo); el
    vecino con maniobra, transferencia y traslado; la carga lejana, la troncal nueva antes que la SET nueva."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    red = _red(rng, lim, u_final=lim.tension_min_pu - 0.03, r_x=(1.0, 0.1), calientes=1, maniobra=True)
    vecino = do.Vecino('vecino_a', lim.tension_min_pu + 0.05, lim.cargabilidad_max_pct - 30, 100.0)
    diag = do.diagnosticar(_entrada(red, p_cabecera_mw=2.0, q_cabecera_mvar=0.3, vecinos=[vecino]), lim)
    familias = _familias(diag)
    assert {do.MIGRACION, do.EXPRESO, do.TRONCAL_NUEVA, do.FAMILIA_TRANSFERENCIA, do.TRASLADO} <= set(familias)
    assert familias == sorted(familias, key=do.ORDEN_FAMILIAS.index)
    assert do.SET_NUEVA not in familias                     # la SET nueva solo para la carga lejana, y la última
    lejos = do.CargaNueva('nueva_lejos', red.barras[-1], camino_km=2.0, distancia_red_km=lim.linea_larga_km + 1)
    familias = _familias(do.diagnosticar(_entrada(red, cargas_nuevas=[lejos]), lim))
    assert familias.index(do.TRONCAL_NUEVA) < familias.index(do.SET_NUEVA) == len(familias) - 1


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_los_dos_casos_se_unen_y_dicen_quien_pide_cada_familia(semilla):
    """118:RF-43: la obra se busca con el diagnóstico del caso sin cargas y del caso con cargas; lo que solo pide el caso
    con cargas lo provocaron las cargas nuevas. Sin convergencia en cualquiera, solo la revisión física."""
    rng = random.Random(semilla)
    lim = _limites(rng)
    red = _red(rng, lim, u_final=lim.tension_min_pu + 0.02)
    sed = rng.choice(red.seds)
    sin = do.diagnosticar(_entrada(red, carga_sed={**red.carga_sed, sed: lim.cargabilidad_max_pct + 5}), lim)
    tramo = rng.choice(red.tramos).nombre
    con = do.diagnosticar(_entrada(red, carga_sed={**red.carga_sed, sed: lim.cargabilidad_max_pct + 5},
                                   carga_tramos={**red.carga, tramo: lim.cargabilidad_max_pct + 20}), lim)
    obras, de_caso = do.obras_de_los_dos_casos(sin, con)
    assert [o.familia for o in obras] == [do.TRANSFORMADOR, do.SECCION, do.TERNA, do.MIGRACION]
    assert de_caso[do.TRANSFORMADOR] == ('sin_cargas', 'con_cargas') and de_caso[do.SECCION] == ('con_cargas',)
    roto = do.diagnosticar(_entrada(red, converge=False), lim)
    obras, de_caso = do.obras_de_los_dos_casos(sin, roto)
    assert [o.familia for o in obras] == [do.REVISION_FISICA] and de_caso == {do.REVISION_FISICA: ('con_cargas',)}