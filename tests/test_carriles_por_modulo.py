"""Spec 002, RF-40 a RF-46: un carril por módulo y DIgSILENT como recurso único de la web.

El 2026-12-04 un ciclo de aprendizaje en el carril común del motor detuvo la recalibración de Pisco, y una conversión,
una carga de libros o un estudio esperaban unos detrás de otros. El usuario: «cada módulo tiene que tener su propio
carril; no deben mezclarse»; «la actualización de demandas debe tener su propio carril, no mezclarse con el flujo de una
conversión nueva». Sin DIgSILENT (P11): los trabajos son funciones que esperan a un evento.
"""
from __future__ import annotations

import ast
import re
import threading
import time
from pathlib import Path

import pytest

from convertersmartgrid.presentacion.web import jobs as J

RAIZ = Path(__file__).resolve().parents[1]
WEB = RAIZ / 'src' / 'convertersmartgrid' / 'presentacion' / 'web'
ESPERA_S = 10.0


def _hasta(condicion, limite_s: float = ESPERA_S) -> bool:
    fin = time.monotonic() + limite_s
    while time.monotonic() < fin:
        if condicion():
            return True
        time.sleep(0.02)
    return bool(condicion())


@pytest.fixture
def gestor():
    eventos: list[tuple[str, str, dict]] = []
    trabajos = J.JobManager(lambda w, k, d: eventos.append((w, k, dict(d))))
    soltar: list[threading.Event] = []
    yield trabajos, soltar
    for evento in soltar:
        evento.set()
    trabajos.shutdown(timeout_s=10)


def _retenido(soltar: list[threading.Event], empezo: threading.Event | None = None, falla: bool = False):
    liberar = threading.Event()
    soltar.append(liberar)

    def cuerpo(_ctx):
        # 113:RF-114: su primera orden a DIgSILENT, al empezar (un ajuste lo toma ahí, no al salir de la cola).
        _ctx.usar_digsilent()
        if empezo is not None:
            empezo.set()
        liberar.wait(ESPERA_S * 3)
        if falla:
            raise RuntimeError('el guion falló')
        return {'ok': True}
    return cuerpo, liberar


def _registro(job) -> str:
    return (job.progress or {}).get('label', '')


# ====================================================================== RF-40, RF-41
def test_002_rf40_cada_modulo_su_carril_en_una_sola_tabla():
    """002:RF-40 — los carriles de los módulos, la tabla tipo → carril sin carriles inventados y el contrato igual."""
    lanes = getattr(J, 'LANES', ())
    for modulo in ('conversion', 'digsilent', 'demanda', 'calibracion', 'cargas', 'obras', 'planeamiento', 'gemelo',
                   'agentes', 'asistente', 'aprendizaje', 'correo', 'red', 'control', 'datos'):
        assert modulo in lanes, f'sin carril para el módulo {modulo}'
    assert 'engine' not in lanes and 'powerfactory' not in lanes, 'quedan los carriles comunes de antes'
    tabla = getattr(J, 'CARRIL_DE_TIPO', {})
    assert tabla and set(tabla.values()) <= set(lanes)
    assert getattr(J, 'USAN_DIGSILENT', frozenset()) <= set(tabla)
    contrato = (WEB / 'api_contract.py').read_text(encoding='utf-8')
    literal = re.search(r"lane: Literal\[(.*?)\]", contrato, re.S)
    assert literal and tuple(re.findall(r"'(\w+)'", literal.group(1))) == tuple(lanes)


def test_002_rf40_un_tipo_sin_carril_no_cae_en_uno_generico():
    """002:RF-40 — ``carril_de`` rechaza un tipo que no está en la tabla, y el ciclo de aprendizaje va por su prefijo."""
    carril_de = getattr(J, 'carril_de', None)
    assert carril_de is not None, 'jobs.py sin carril_de'
    with pytest.raises(ValueError, match='no tiene carril'):
        carril_de('tipo_que_no_existe')
    assert carril_de('aprendizaje:automatico') == 'aprendizaje'
    assert carril_de('recalibrar') != carril_de('ajuste_aplicar'), 'la recalibración se esperaría a sí misma'


def _kinds_literales(nodo: ast.AST) -> list[str] | None:
    """Los tipos que puede tener el segundo argumento de ``submit``; None si no es literal (``kind``, ``j.kind``)."""
    if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
        return [nodo.value]
    if isinstance(nodo, ast.IfExp):
        a, b = _kinds_literales(nodo.body), _kinds_literales(nodo.orelse)
        return None if a is None or b is None else a + b
    if isinstance(nodo, ast.JoinedStr) and nodo.values and isinstance(nodo.values[0], ast.Constant):
        return [nodo.values[0].value + '*']
    return None


def _llamadas_a_submit() -> list[tuple[str, int, list[str] | None]]:
    salida = []
    for ruta in sorted((RAIZ / 'src').rglob('*.py')):
        texto = ruta.read_text(encoding='utf-8')
        if 'submit(' not in texto:
            continue
        for nodo in ast.walk(ast.parse(texto)):
            if not isinstance(nodo, ast.Call):
                continue
            f = nodo.func
            nombre = f.attr if isinstance(f, ast.Attribute) else getattr(f, 'id', '')
            if nombre != 'submit' or (isinstance(f, ast.Attribute) and getattr(f.value, 'id', '') == 'pool'):
                continue
            if len(nodo.args) < 2:
                continue
            kind = nodo.args[1]
            # El ``submit`` local de la API de VNR-GIS recibe el tipo primero.
            if isinstance(f, ast.Name) and 'vnr/web' in ruta.as_posix() and len(nodo.args) == 3:
                kind = nodo.args[0]
            salida.append((ruta.relative_to(RAIZ).as_posix(), nodo.lineno, _kinds_literales(kind)))
    return salida


def test_002_rf40_todo_tipo_de_las_rutas_tiene_carril():
    """002:RF-40 — cada tipo que encola el código (``submit(…)``) tiene carril en la tabla; también los estudios
    enchufables (``estudio`` y ``sesion``, el puerto del módulo)."""
    carril_de = getattr(J, 'carril_de', None)
    assert carril_de is not None, 'jobs.py sin carril_de'
    tabla = getattr(J, 'CARRIL_DE_TIPO', {})
    llamadas = _llamadas_a_submit()
    assert len(llamadas) > 50, 'no se encontraron las llamadas a submit'
    sin_carril = []
    for fichero, linea, kinds in llamadas:
        for kind in kinds or ():
            if kind.endswith('*'):
                prefijo = kind[:-1]
                ok = any(k.startswith(prefijo) for k in tabla) or any(prefijo.startswith(p) or p.startswith(prefijo)
                                                                      for p in getattr(J, 'CARRIL_DE_PREFIJO', {}))
            else:
                try:
                    ok = bool(carril_de(kind))
                except ValueError:
                    ok = False
            if not ok:
                sin_carril.append(f'{fichero}:{linea} {kind}')
    assert sin_carril == []
    assert {'estudio', 'sesion'} <= set(tabla)


def test_002_rf41_una_conversion_arranca_con_una_calibracion_y_un_ciclo_de_aprendizaje_en_curso(gestor):
    """002:RF-41 — una conversión empieza sin esperar a la calibración ni al ciclo de aprendizaje del espacio."""
    trabajos, soltar = gestor
    en_calibracion, en_ciclo, en_conversion = threading.Event(), threading.Event(), threading.Event()
    calibrar, _ = _retenido(soltar, en_calibracion)
    ciclo, _ = _retenido(soltar, en_ciclo)
    convertir, _ = _retenido(soltar, en_conversion)
    trabajos.submit('W', 'ajuste_aplicar', 'Calibrar Pisco', calibrar)
    trabajos.submit('W', 'aprendizaje:automatico', 'Ciclo conjunto de aprendizaje', ciclo)
    assert en_calibracion.wait(ESPERA_S) and en_ciclo.wait(ESPERA_S)
    conversion = trabajos.submit('W', 'convert', 'Convertir 3 alimentadores', convertir)
    assert en_conversion.wait(3.0), (f'la conversión espera en el carril «{conversion.lane}» detrás de la calibración '
                                     'o del ciclo')


def test_002_rf41_sistema_web_espera_solo_a_su_carril(monkeypatch):
    """002:RF-41 — tras un 409, ``tools/sistema_web.py`` espera solo a los trabajos del carril que la web dijo ocupado."""
    import importlib.util

    spec = importlib.util.spec_from_file_location('sistema_web_002', RAIZ / 'tools' / 'sistema_web.py')
    herramienta = importlib.util.module_from_spec(spec)
    monkeypatch.syspath_prepend(str(RAIZ / 'tools'))
    spec.loader.exec_module(herramienta)
    web = object.__new__(herramienta.Web)
    web.espacio, web.pausa = 'e', 0
    esperados: list[str] = []
    monkeypatch.delenv('CSG_TRABAJO_PROPIO', raising=False)
    monkeypatch.setattr(web, '_pedir', lambda *_a, **_k: {'jobs': [
        {'id': 'a', 'title': 'Convertir', 'status': 'running', 'lane': 'conversion'},
        {'id': 'b', 'title': 'Calibrar', 'status': 'running', 'lane': 'calibracion'}]})
    monkeypatch.setattr(web, 'esperar', lambda t: esperados.append(t['id']))
    import inspect

    assert len(inspect.signature(web._esperar_a_los_demas).parameters) == 1, 'no recibe el rechazo de la web'
    web._esperar_a_los_demas('Ya hay un trabajo en curso en este espacio: «Calibrar» (carril «calibracion»).')
    assert esperados == ['b']


# ====================================================================== RF-42, RF-43
def test_002_rf42_dos_trabajos_de_digsilent_de_modulos_distintos_van_uno_tras_otro_y_el_segundo_dice_a_quien_espera(
        gestor):
    """002:RF-42 — una calibración y unas cargas nuevas, en sus carriles, se turnan DIgSILENT; el segundo lo dice."""
    trabajos, soltar = gestor
    en_primero, en_segundo = threading.Event(), threading.Event()
    primero_fn, liberar = _retenido(soltar, en_primero)
    segundo_fn, _ = _retenido(soltar, en_segundo)
    primero = trabajos.submit('W', 'ajuste_aplicar', 'Calibrar Pisco', primero_fn)
    assert en_primero.wait(ESPERA_S)
    segundo = trabajos.submit('OTRO', 'cargas_aplicar', 'Cargas nuevas de Ica', segundo_fn)
    assert primero.public().get('usa_digsilent') is True and segundo.public().get('usa_digsilent') is True
    assert primero.lane != segundo.lane
    assert _hasta(lambda: 'Calibrar Pisco' in _registro(segundo), 3.0), f'el segundo no dice a quién espera: {segundo.progress}'
    assert not en_segundo.is_set(), 'dos trabajos con DIgSILENT a la vez'
    liberar.set()
    assert en_segundo.wait(ESPERA_S), 'al soltarlo el primero, el segundo no empezó'


def test_002_rf42_lo_que_no_usa_digsilent_no_espera_al_recurso(gestor):
    """002:RF-42 — un paso sin DIgSILENT de otro módulo corre mientras otro trabajo tiene DIgSILENT."""
    trabajos, soltar = gestor
    en_pf, en_demanda = threading.Event(), threading.Event()
    pf_fn, _ = _retenido(soltar, en_pf)
    demanda_fn, _ = _retenido(soltar, en_demanda)
    trabajos.submit('W', 'obras_con_proyecto', 'Con proyecto de Pisco', pf_fn)
    assert en_pf.wait(ESPERA_S)
    demanda = trabajos.submit('W', 'demanda_cabecera', 'Máxima de Ica', demanda_fn)
    assert demanda.public().get('usa_digsilent') is False
    assert en_demanda.wait(3.0), 'la máxima de la demanda esperó a DIgSILENT'


def test_002_rf43_cancelado_mientras_espera_no_toma_digsilent(gestor):
    """002:RF-43 — el que espera DIgSILENT y se cancela termina sin haberlo tenido; el dueño sigue con él."""
    trabajos, soltar = gestor
    en_primero, en_segundo = threading.Event(), threading.Event()
    primero_fn, liberar = _retenido(soltar, en_primero)
    segundo_fn, _ = _retenido(soltar, en_segundo)
    primero = trabajos.submit('W', 'pf_verificar', 'Verificar Pisco', primero_fn)
    assert en_primero.wait(ESPERA_S)
    segundo = trabajos.submit('W', 'obras_escalera', 'Escalera de obras', segundo_fn)
    assert _hasta(lambda: 'Verificar Pisco' in _registro(segundo), 3.0), f'no espera a DIgSILENT: {segundo.progress}'
    trabajos.cancel(segundo.id)
    assert _hasta(lambda: segundo.status == J.CANCELLED)
    recurso = getattr(trabajos, 'digsilent', None)
    assert recurso is not None and recurso.dueno is primero
    liberar.set()
    assert _hasta(lambda: primero.status == J.DONE)
    assert recurso.dueno is None and not en_segundo.is_set()


def test_002_rf43_el_recurso_se_suelta_si_el_dueno_falla(gestor):
    """002:RF-43 — un guion que revienta suelta DIgSILENT y el siguiente empieza."""
    trabajos, soltar = gestor
    en_primero, en_segundo = threading.Event(), threading.Event()
    primero_fn, liberar = _retenido(soltar, en_primero, falla=True)
    segundo_fn, _ = _retenido(soltar, en_segundo)
    primero = trabajos.submit('W', 'transferencia', 'Transferencia', primero_fn)
    assert en_primero.wait(ESPERA_S)
    segundo = trabajos.submit('W', 'pide', 'PIDE', segundo_fn)
    assert segundo.public().get('usa_digsilent') is True
    liberar.set()
    assert _hasta(lambda: primero.status == J.FAILED)
    assert en_segundo.wait(ESPERA_S), 'el fallo del primero dejó DIgSILENT tomado'
    recurso = getattr(trabajos, 'digsilent', None)
    assert recurso is not None and recurso.dueno is segundo


# ====================================================================== RF-44
def test_002_rf44_la_reserva_de_la_recalibracion_sigue_en_su_espacio(gestor):
    """002:RF-44, 086:RF-132 — con una recalibración en curso, solo sus pasos usan DIgSILENT en su espacio; los de
    otro espacio y lo que no usa DIgSILENT entran; y la recalibración no toma el recurso, que lo toman sus pasos."""
    trabajos, soltar = gestor
    en_recalibrar, en_paso = threading.Event(), threading.Event()
    recalibrar_fn, _ = _retenido(soltar, en_recalibrar)
    paso_fn, liberar_paso = _retenido(soltar, en_paso)
    recalibracion = trabajos.submit('W', 'recalibrar', 'Recalibrar · Pisco', recalibrar_fn)
    assert en_recalibrar.wait(ESPERA_S)
    assert recalibracion.public().get('usa_digsilent') is False
    with pytest.raises(J.TrabajoRechazado, match='Recalibrar · Pisco'):
        trabajos.submit('W', 'pf_verificar', 'Verificar desde el navegador', lambda _c: None)
    marca = J.TRABAJO_PROPIO.set(recalibracion.id)
    try:
        paso = trabajos.submit('W', 'ajuste_aplicar', 'Paso: calibrar', paso_fn)
    finally:
        J.TRABAJO_PROPIO.reset(marca)
    assert paso.lane != recalibracion.lane and en_paso.wait(ESPERA_S)
    assert trabajos.digsilent.dueno is paso
    liberar_paso.set()
    otro = trabajos.submit('OTRO', 'pf_verificar', 'Verificar otro espacio', lambda _c: None)
    sin_pf = trabajos.submit('W', 'demanda_cabecera', 'Máxima', lambda _c: None)
    assert _hasta(lambda: otro.status == J.DONE and sin_pf.status == J.DONE)


# ====================================================================== RF-45
def test_002_rf45_el_catalogo_lista_cada_carril_con_sus_tipos_y_quien_toma_digsilent():
    """002:RF-45 — el catálogo generado nombra cada carril con sus tipos, y los que toman DIgSILENT."""
    catalogo = (RAIZ / 'docs' / 'ARQUITECTURA_CATALOGO.md').read_text(encoding='utf-8')
    tabla = getattr(J, 'CARRIL_DE_TIPO', {})
    assert tabla, 'jobs.py sin CARRIL_DE_TIPO'
    for carril in J.LANES:
        fila = re.search(rf'^\| `{carril}` \| (.*?) \| (.*?) \|$', catalogo, re.M)
        assert fila, f'el catálogo sin la fila del carril {carril}'
        for kind in (k for k, c in tabla.items() if c == carril):
            assert f'`{kind}`' in fila.group(1), f'{kind} no figura en el carril {carril}'
    recurso = re.search(r'^DIgSILENT es un recurso único, no un carril: lo toman siempre (.*)$', catalogo, re.M)
    assert recurso and all(f'`{k}`' in recurso.group(1) for k in J.USAN_DIGSILENT)


# ====================================================================== RF-46
def _rutas_y_tipos() -> dict[str, set[str]]:
    """Ruta de la web (sin ``/api/workspaces/{wid}``, con ``{}`` por parámetro) → tipos que encola, siguiendo las
    funciones locales a las que llama (``_ajuste_job``)."""
    arbol = ast.parse((WEB / 'app.py').read_text(encoding='utf-8'))
    funciones = {n.name: n for n in ast.walk(arbol) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    def tipos(fn, vistos: set[str]) -> set[str]:
        salida: set[str] = set()
        for n in ast.walk(fn):
            if isinstance(n, ast.Call):
                nombre = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, 'id', '')
                if nombre == 'submit' and len(n.args) > 1:
                    salida |= set(_kinds_literales(n.args[1]) or ())
                elif nombre in funciones and nombre not in vistos and nombre != fn.name:
                    salida |= tipos(funciones[nombre], vistos | {nombre})
        return salida

    rutas = {}
    for fn in funciones.values():
        for d in fn.decorator_list:
            if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == 'post' and d.args
                    and isinstance(d.args[0], ast.Constant) and d.args[0].value.startswith('/api/workspaces/{wid}/')):
                ruta = re.sub(r'\{[^}]+\}', '{}', d.args[0].value[len('/api/workspaces/{wid}'):])
                rutas[ruta] = tipos(fn, {fn.name})
    return rutas


def _pasos_de_sistema_web() -> list[str]:
    salida = []
    for n in ast.walk(ast.parse((RAIZ / 'tools' / 'sistema_web.py').read_text(encoding='utf-8'))):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == 'post'
                and getattr(n.func.value, 'id', '') == 'web' and n.args):
            a = n.args[0]
            if isinstance(a, ast.Constant):
                salida.append(a.value)
            elif isinstance(a, ast.JoinedStr):
                salida.append(''.join(v.value if isinstance(v, ast.Constant) else '{}' for v in a.values))
    return salida


def _ruta_de(paso: str, rutas: dict[str, set[str]]) -> str:
    concreta = paso.replace('{}', 'X')
    candidatas = [r for r in rutas if re.fullmatch(re.escape(r).replace(r'\{\}', '[^/]+'), concreta)]
    # La literal gana a la de parámetro: «/demanda/cabecera/buscar» antes que «/demanda/{tipo}/…».
    candidatas.sort(key=lambda r: r.count('{}'))
    assert candidatas, f'{paso}: sin ruta en web/app.py'
    return candidatas[0]


def test_002_rf46_cada_paso_de_punta_a_punta_en_el_carril_de_su_modulo():
    """002:RF-46 — cada paso que encola ``tools/sistema_web.py`` es un tipo con carril; la recalibración que los manda
    no comparte carril con ninguno; los módulos distintos no comparten carril, y solo el recurso DIgSILENT es común."""
    carril_de = getattr(J, 'carril_de', None)
    assert carril_de is not None, 'jobs.py sin carril_de'
    rutas = _rutas_y_tipos()
    pasos = _pasos_de_sistema_web()
    assert len(pasos) >= 15, pasos
    encolados: dict[str, str] = {}
    for paso in pasos:
        for kind in rutas[_ruta_de(paso, rutas)]:
            encolados[kind] = carril_de(kind)
    assert {'load', 'convert', 'pf_verificar_base', 'demanda_cabecera', 'ajuste_aplicar', 'cargas_aplicar',
            'obras_con_proyecto'} <= set(encolados), encolados
    assert carril_de('recalibrar') not in set(encolados.values()), 'la recalibración se esperaría a sí misma'
    modulo = {'load': 'conversion', 'convert': 'conversion', 'convert_group': 'conversion',
              'pf_verificar_base': 'digsilent', 'demanda_cabecera': 'demanda', 'demanda_cabecera_index': 'demanda',
              'ajuste_aplicar': 'calibracion', 'cargas_aplicar': 'cargas', 'obras_con_proyecto': 'obras'}
    assert {k: encolados[k] for k in modulo if k in encolados} == {k: v for k, v in modulo.items() if k in encolados}


def test_002_rf46_la_arquitectura_documenta_el_flujo_con_lo_que_dice_la_tabla():
    """002:RF-46 — «Flujo de punta a punta por módulos» en ARQUITECTURA.md: cada paso con su tipo, el carril y si
    toma DIgSILENT tal como en ``jobs.py``, y los pasos que encola ``tools/sistema_web.py`` todos presentes."""
    texto = (RAIZ / 'docs' / 'ARQUITECTURA.md').read_text(encoding='utf-8')
    seccion = texto.split('## Flujo de punta a punta por módulos', 1)
    assert len(seccion) == 2, 'ARQUITECTURA.md sin la sección del flujo de punta a punta'
    cuerpo = seccion[1].split('\n## ', 1)[0]
    filas = re.findall(r'^\| [^|]+ \| ([^|]+) \| `(\w+)` \| (sí|no|según la orden) \| [^|]+ \| [^|]+ \|$', cuerpo, re.M)
    assert filas, 'la sección sin su tabla'
    documentados = set()
    for tipos, carril, usa in filas:
        for kind in re.findall(r'`([\w:*]+)`', tipos):
            documentados.add(kind)
            assert J.carril_de(kind.replace('*', 'x')) == carril, f'{kind}: carril {carril} en el documento'
            esperado = ('sí' if kind in J.USAN_DIGSILENT
                        else 'según la orden' if kind in J.DIGSILENT_SEGUN_LA_ORDEN else 'no')
            assert usa == esperado, f'{kind}: «{usa}» en el documento, «{esperado}» en jobs.py'
    rutas = _rutas_y_tipos()
    encolados = {k for p in _pasos_de_sistema_web() for k in rutas[_ruta_de(p, rutas)]}
    assert encolados - documentados == set()
