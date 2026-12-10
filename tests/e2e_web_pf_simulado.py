"""La web real con un DIgSILENT simulado, para los recorridos e2e por módulo (L7: f11 a f16; 002:RF-46).

No es una prueba (pytest no la recoge): la arranca ``frontend/test/e2e/playwright.config.mjs`` como cuarto servidor. Es la
web de siempre (``python -m convertersmartgrid.presentacion.web``) con estos cambios, solo en este proceso:

- Los guiones de DIgSILENT (``tools/*_pf.py``) son un guion falso con su mismo contrato de línea de órdenes (``--plan``,
  ``--output-json``, ``--cancel-file``…), como el doble de ``tests/apoyo_pf_web.py`` (que se reutiliza para casos, transferencia y
  confiabilidad) y el de ``tests/test_ajuste_cabecera_web.py``. Tres proyectos simulados:
  ``E2E_SINT`` (todo bien), ``LENTO`` (cada guion espera a que lo cancelen) y ``FALLA`` (cada guion devuelve un error
  explicado, como lo diría DIgSILENT).
- El vínculo del proyecto con el «Caso base» verificado se siembra como ``tests/apoyo.py:vincular_proyecto``.
- Rutas de apoyo de los recorridos, delante de la SPA: ``POST /__sim/vincular`` (lo que dejaría importar y aceptar el
  proyecto), ``POST /__sim/libros`` (libros de demanda sintéticos), ``POST /__sim/perfil`` (el perfil de la empresa ficticia
  o el del PIT sintético de ``tests/datos_pit.py``) y ``POST /__sim/agente`` (la red capturada y la política de obras del
  agente en sombra, como ``tests/test_agente_sombra_web.py``).

Ningún dato de una empresa: nombres inventados («A1», «E2E_SINT») y libros de ``tests/``. Nada sale a la red.

Uso: ``python tests/e2e_web_pf_simulado.py --host 127.0.0.1 --port 8802 --no-browser``.
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RAIZ / 'tests'), str(RAIZ / 'src')]

from apoyo_pf_web import GUION_FALSO  # noqa: E402

from convertersmartgrid.presentacion.web import app as modulo_app  # noqa: E402
from convertersmartgrid.presentacion.web import services  # noqa: E402

#: Los proyectos que «tiene» el DIgSILENT simulado, con sus alimentadores.
PROYECTOS = {'E2E_SINT': ['A1', 'A2'], 'LENTO': ['A1'], 'FALLA': ['A1'], 'OBRAS_DESPACIO': ['A1'], 'OBRAS_ROTAS': ['A1'],
             'CARGAS_DESPACIO': ['A1']}

#: El doble de los guiones que no cubre ``apoyo_pf_web``: elige su respuesta por el nombre con que se le llama.
GUION_MODULOS = r'''
import argparse, json, sys, time
from pathlib import Path
herramienta = Path(sys.argv[0]).name.removeprefix('falso_')
p = argparse.ArgumentParser()
p.add_argument('--plan', action='append', default=[])
p.add_argument('--output-json', action='append', default=[])
p.add_argument('--cancel-file')
p.add_argument('--carpeta')
p.add_argument('--deshacer')
for marca in ('--simular', '--bibliotecas', '--escalera-datos', '--evaluar', '--oraculo-datos'):
    p.add_argument(marca, action='store_true')
a, _resto = p.parse_known_args()
PROYECTOS = json.loads(%(proyectos)r)
print('Conectado a DIgSILENT (simulado).', flush=True)


#: 086:RF-183, RF-184: lo que escribe al ver el fichero de cancelación; los recorridos lo buscan en el registro del
#: trabajo para saber que paró por el fichero y no porque la web lo matara.
VISTO = 'Visto el fichero de cancelación: se para entre dos pasos (DIgSILENT simulado).'


def esperar_cancelacion():
    """Como un guion a mitad de un alimentador: sigue hasta que la web lo cancela (o lo mata)."""
    limite = time.time() + 120
    while time.time() < limite:
        if a.cancel_file and Path(a.cancel_file).exists():
            print(VISTO, flush=True)
            return True
        time.sleep(0.1)
    return False


def escribir(ruta, informe):
    Path(ruta).write_text(json.dumps(informe, ensure_ascii=False), encoding='utf-8')


if herramienta == 'pf_proyectos.py':
    escribir(a.output_json[0], {'folder': a.carpeta or 'ConverterSmartGrid', 'exists': True, 'projects': [
        {'name': n, 'path': n, 'feeders': fs, 'cases': ['Caso base', 'Sin proyecto', 'Con proyecto']}
        for n, fs in PROYECTOS.items()]})
    sys.exit(0)

for ruta_plan, ruta_salida in zip(a.plan, a.output_json):
    plan = json.loads(Path(ruta_plan).read_text(encoding='utf-8'))
    proyecto = plan.get('project', '')
    feeders = list(plan.get('feeders') or ([plan['feeder']] if plan.get('feeder') else []) or PROYECTOS.get(proyecto, []))
    # OBRAS_DESPACIO y OBRAS_ROTAS calibran bien: solo sus obras esperan o fallan («Con proyecto» pide calibrar antes).
    # CARGAS_DESPACIO aplica bien sus cargas: solo deshacer el lote espera a que lo cancelen (086:RF-184).
    afectado = (herramienta == 'obras_pf.py' if proyecto.startswith('OBRAS_')
                else herramienta == 'cargas_pf.py' and bool(a.deshacer) if proyecto == 'CARGAS_DESPACIO' else True)
    if proyecto in ('FALLA', 'OBRAS_ROTAS') and afectado:
        escribir(ruta_salida, {'error': f'DIgSILENT: {feeders[0] if feeders else "A1"} no tiene ElmFeeder con cabecera '
                                        f'en el proyecto {proyecto}.'})
        continue
    # 028:RF-56: el escaneo del operador se cancela por su fichero; el que precede a la calibración (sin fichero, 021:RF-58)
    # no espera. 028:RF-57: la calibración que retoma su factor guardado termina: el recorrido ve la retoma y sus entradas.
    espera = (bool(a.cancel_file) if herramienta == 'escanear_alimentador_pf.py'
              else not plan.get('retoma') if herramienta == 'ajuste_cabecera_pf.py' else True)
    if (proyecto in ('LENTO', 'OBRAS_DESPACIO', 'CARGAS_DESPACIO') and afectado and herramienta != 'verificar_pf.py'
            and espera):
        cancelado = esperar_cancelacion()
    else:
        cancelado = False
    if herramienta == 'escanear_alimentador_pf.py':
        informe = {'project': proyecto, 'caso': 'Sin proyecto', 'avisos': [], 'variaciones': [],
                   'alimentadores': {} if cancelado else {
                       f: {'generadores': [], 'bancos': [{'banco': f'BC_{f}', 'q_nominal_kvar': 300.0,
                                                          'barra': f'{f}_B2', 'en_servicio': True, 'origen': 'operador'}],
                           'cargas_cambiadas': []} for f in feeders}}
        if cancelado:
            # Como el de verdad (028:RF-54): para entre dos alimentadores y dice los que quedan.
            informe.update(cancelado=True, pendientes=list(feeders))
    elif herramienta == 'ajuste_cabecera_pf.py':
        informe = {'modo': 'simular' if a.simular else 'aplicar', 'cuadrado': not a.simular and not cancelado,
                   'cancelado': cancelado, 'avisos': [], 'project': proyecto, 'feeder': plan.get('feeder'),
                   'recibido': {'feeder': plan.get('feeder')}, 'objetivo': plan.get('objetivo'),
                   'criterio_fijas': plan.get('criterio_fijas')}
        if cancelado:
            # Como el de verdad (028:RF-51): el factor del último flujo bueno, con el que se retoma.
            informe['factor_escala'] = 1.25
        elif plan.get('retoma'):
            informe['retomada_desde'] = plan['retoma'].get('factor_escala')
        if not a.simular and not cancelado:
            informe.update(sed=[{'sed': 'S1', 'origen': 'escala', 'kva': 50.0, 'antes': {'kw': 30.0, 'kvar': 6.0, 'fp': 0.98},
                                 'despues': {'kw': 40.0, 'kvar': 9.0, 'fp': 0.98}}], escenario='Sin proyecto',
                           escenarios=[{'escenario': 'Sin proyecto'}])
    elif herramienta == 'verificar_pf.py':
        informe = {'flujo': {'converged': True, 'vm_min': 0.97, 'vm_min_bus': 'A1_B3', 'vm_max': 1.0,
                             'vm_max_bus': 'A1_B0'}, 'variaciones_activas': [], 'escenario': 'Sin proyecto',
                   'feeders': [{'feeder': f, 'cabecera': {'kw': 105.5, 'kvar': 10.0}} for f in feeders]}
    elif herramienta == 'cargas_pf.py':
        if a.deshacer:
            # Como el de verdad (086:RF-184): cancelado, dice lo que no llegó a deshacer.
            informe = {'project': proyecto, 'modo': 'deshacer', 'variaciones': [], 'cancelado': cancelado,
                       'pendientes': [f'Carga_{f}' for f in feeders] if cancelado else []}
        else:
            # El contrato de ``CargasInforme`` (frontend/src/api/types.ts): listas siempre presentes, aunque vacías.
            vacio = ({'actualizarian': [], 'crearian': []} if a.simular
                     else {'actualizadas': [], 'creadas': [], 'fallos': []})
            informe = {'project': proyecto, 'modo': 'simular' if a.simular else 'aplicar', 'cancelado': cancelado,
                       'avisos': [], 'sin_alimentador': [], 'ambiguas': [], 'no_creadas': [],
                       'feeders': [] if cancelado else [{'feeder': f, **vacio} for f in feeders]}
    elif herramienta == 'obras_pf.py':
        if a.bibliotecas:
            informe = {'alimentadores': {f: {'kv': 10.0, 'barras': [{'nombre': f'{f}_B1'}, {'nombre': f'{f}_B2'}],
                                             'tramos': [{'nombre': f'{f}_L1', 'tipo': 'AAAC_70', 'nlnum': 1}]}
                                         for f in feeders},
                       'tipos': [{'nombre': 'AAAC_70', 'clase': 'TypLne', 'origen': 'proyecto', 'proyecto': '',
                                  'datos': {'uline': 10.0}, 'resumen': '10 kV'}], 'avisos': []}
        else:
            filas = [{'obra': i, 'clase': o.get('clase'), 'alimentador': o.get('alimentador'),
                      'casos': o.get('casos') or ['Con proyecto'], 'variacion': f"Obra_{o.get('clase')}_{i}",
                      'error': '', 'elementos': [], 'tipos': [], 'avisos': [],
                      **({} if a.simular else {'casos_activos': o.get('casos') or ['Con proyecto'],
                                               'flujo': {c: {'converge': True} for c in o.get('casos') or ['Con proyecto']}})}
                     for i, o in enumerate(plan.get('obras') or [], 1)]
            informe = {'modo': 'simular' if a.simular else 'aplicar', 'obras': filas, 'avisos': [],
                       'cancelado': cancelado}
    elif herramienta == 'estudios_pf.py':
        # Como el flujo de ``apoyo_pf_web``: las medidas de cada alimentador en el caso pedido.
        caso = plan.get('caso')
        if cancelado:
            # Como el de verdad: cancelado entre dos contingencias, con lo leído y su motivo (002:RF-49, 086:RF-183).
            escribir(ruta_salida, {'caso': caso, 'estudio': plan.get('estudio'), 'avisos': [], 'medidas': {},
                                   'cancelado': True, 'error': 'cancelado antes de terminar: el estudio no está completo'})
            continue
        informe = {'caso': caso, 'nombre_caso': plan.get('nombre_caso'), 'estudio': plan.get('estudio'), 'avisos': [],
                   'obras_activas': ['Obra_terna_A1'] if caso == 'con' else [], 'medidas': {
            f: {'converge': True, 'vm_min': 0.97, 'vm_min_barra': f'{f}_B1', 'vm_max': 1.0, 'vm_max_barra': f'{f}_B0',
                'mas_cargado': f'{f}_L1', 'cargabilidad_max': 50.0, 'cabecera_kw': 1000.0, 'cabecera_kvar': 300.0,
                'perdidas_kw': 20.0, 'barras': [[f'{f}_B0', 1.0], [f'{f}_B1', 0.97]],
                'elementos': [[f'{f}_L1', 'ElmLne', 50.0]]} for f in feeders}}
    elif herramienta == 'pit_pf.py':
        informe = {'motor': 'digsilent', 'cambios': [], 'anios': {}}
        if cancelado:                                                                     # 086:RF-184
            informe.update(cancelado=True, error='cancelado antes del primer año: el estudio no está completo')
    else:
        informe = {'error': f'El DIgSILENT simulado no conoce {herramienta}.'}
    escribir(ruta_salida, informe)
'''

#: Los que ya contesta el doble de ``tests/apoyo_pf_web.py``.
DE_APOYO = ('casos_pf.py', 'transferencia_pf.py', 'confiabilidad_pf.py')


def _guiones(carpeta: Path) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    propio = GUION_MODULOS % {'proyectos': json.dumps(PROYECTOS)}
    for nombre in ('pf_proyectos.py', 'escanear_alimentador_pf.py', 'ajuste_cabecera_pf.py', 'verificar_pf.py',
                   'cargas_pf.py', 'obras_pf.py', 'estudios_pf.py', 'pit_pf.py'):
        (carpeta / f'falso_{nombre}').write_text(propio, encoding='utf-8')
    for nombre in DE_APOYO:
        (carpeta / f'falso_{nombre}').write_text(GUION_FALSO, encoding='utf-8')
    return carpeta


def _vincular(ws, project: str, feeders: list[str]) -> None:
    """Lo de ``tests/apoyo.py:vincular_proyecto``, sobre el espacio de la web en marcha, y guardado."""
    from convertersmartgrid.adaptadores.powerfactory_binding import PowerFactoryProjectBinding

    bound = tuple(sorted(set(feeders)))
    ws.active_run_id = ws.loaded_run_id = 'web-test-run'
    ws.loaded_source_mode = 'txt'
    ws.loaded_source_fingerprint = 'f' * 64
    binding = PowerFactoryProjectBinding(
        project=project, folder='ConverterSmartGrid', source_run_id='web-test-run', source_mode='txt',
        source_fingerprint='f' * 64, feeders=bound, dgs_sha256={f: 'd' * 64 for f in bound},
        native_inventory_sha256='n' * 64,
        native_reread={'status': 'VERIFICADO_PERSISTENCIA',
                       'caso_base': {f: {'status': 'VERIFICADO', 'fallos': []} for f in bound}},
        accepted_at=1.0)
    with ws.lock:
        ws.pf_project_bindings[project] = binding.as_dict()
        ws.save()


def _perfil(tipo: str, carpeta: Path) -> dict:
    """Escribe el perfil activo de esta web (``CSG_PERFIL_EMPRESA``, en su temporal) y lo que necesite el recorrido."""
    destino = Path(os.environ['CSG_PERFIL_EMPRESA'])
    destino.parent.mkdir(parents=True, exist_ok=True)
    if tipo != 'pit':
        destino.write_text(json.dumps({'perfil': 'ficticia'}), encoding='utf-8')
        return {'perfil': str(destino)}
    import openpyxl
    from datos_pit import perfil_b

    caso = perfil_b(15)
    # El área de los datos sintéticos (AD-10 a AD-99) no está en el catálogo oficial de Áreas de Demanda de la
    # biblioteca, y desde que la web solo ofrece las del catálogo el selector del recorrido quedaba vacío: se le da el
    # código de un área oficial en todo el caso (elementos, perfil y proyección), la otra área sigue fuera.
    oficial = 'AD-8'
    caso = json.loads(re.sub(rf'{re.escape(caso["area"])}(?!\d)', oficial, json.dumps(caso)))
    claves = sorted({k for e in caso['elementos'] for k in e})
    libro = openpyxl.Workbook()
    hoja = libro.active
    hoja.title = 'Red'
    hoja.append(claves)
    for e in caso['elementos']:
        hoja.append([', '.join(e[k]) if isinstance(e.get(k), list) else e.get(k) for k in claves])
    carpeta.mkdir(parents=True, exist_ok=True)
    libro.save(carpeta / 'red_area_sintetica.xlsx')
    # Un libro sin las columnas del perfil: el error que el diagnóstico tiene que explicar.
    roto = openpyxl.Workbook()
    roto.active.title = 'Red'
    roto.active.append(['columna', 'que', 'no', 'es'])
    roto.save(carpeta / 'red_area_sin_columnas.xlsx')
    (carpeta / 'proyeccion_sintetica.json').write_text(json.dumps(caso['proyeccion']), encoding='utf-8')
    perfil = {**caso['perfil']}
    perfil['pit'] = {**perfil['pit'], 'libro_red': {'hoja': 'Red', 'columnas': {k: k for k in claves}},
                     'limites': {'tension_min_pu': 0.9, 'tension_max_pu': 1.1, 'cargabilidad_max_pct': 100},
                     # 086:RF-184: el caso de cada año en el proyecto de transmisión, para el estudio con DIgSILENT
                     # (simulado); el proyecto lo escribe el recorrido.
                     'digsilent': {'casos': {str(x): f'Caso {x}' for x in caso['anios']}}}
    destino.write_text(json.dumps(perfil, ensure_ascii=False), encoding='utf-8')
    return {'perfil': str(destino), 'area': caso['area'], 'anios': caso['anios'],
            'red': str(carpeta / 'red_area_sintetica.xlsx'), 'red_rota': str(carpeta / 'red_area_sin_columnas.xlsx'),
            'proyeccion': str(carpeta / 'proyeccion_sintetica.json')}


def _agente(project: str, feeder: str) -> dict:
    """La red capturada del proyecto y la política MAPPO-GAT instalada (114:RF-55), como ``test_agente_sombra_web``.

    La red de juguete de la 114 (un alimentador de 10 kV fuera de norma que dos bancos arreglan) con el nombre del
    alimentador del recorrido, para que la propuesta salga en la misma pestaña que lo calibró.
    """
    from test_agente_sombra_web import RED
    from test_digital_twin_episode import _payload
    from test_mappo_sombra import instalar_politica_de_la_escalera

    from convertersmartgrid.adaptadores.digital_twin.buffer import BuferEpisodios
    from convertersmartgrid.dominio.digital_twin import episode as ep
    from convertersmartgrid.presentacion.web import agente_sombra

    red = json.loads(json.dumps(RED).replace('S0T0F0', feeder))
    p = _payload()
    p['nativo'].update(project=project, feeders=[feeder])
    p['topologia'] = {'frontera': ['SEC_1'], 'grafo': red}
    BuferEpisodios().guardar(ep.leer_episodio(p))
    instalar_politica_de_la_escalera(agente_sombra.carpeta_politica_obras(), red)
    # La red de juguete es de 10 kV y la empresa ficticia solo da bancos de 13,2 y 33 kV: sin el de 10 kV la tarjeta
    # pide el tamaño del banco y el operador lo escribe en ella (114:RF-97, T44). El perfil es el de la ficticia, sin
    # completar.
    Path(os.environ['CSG_PERFIL_EMPRESA']).write_text(json.dumps({'perfil': 'ficticia'}), encoding='utf-8')
    return {'project': project, 'feeders': [feeder]}


def preparar() -> Path:
    base = Path(os.environ.get('LOCALAPPDATA') or tempfile.mkdtemp(prefix='csg-e2e-pf-'))
    carpeta = _guiones(base / 'pf_simulado')
    # El agente guarda su red y su política en el temporal de esta web, nunca en el del operador.
    os.environ.setdefault('CSG_AGENTE_DATA', str(base / 'agente'))
    services._require_pf = lambda: (carpeta, Path(sys.executable))
    services._script = lambda nombre: carpeta / f'falso_{nombre}'
    services.pf_subprocess_env = lambda _d: None
    services.digsilent_disponible = lambda: True
    _perfil('ficticia', base / 'pit')

    crear_app = modulo_app.create_app

    def create_app(*args, **kwargs):
        app = crear_app(*args, **kwargs)
        store = app.state.store

        def espacio(wid: str):
            ws = store.get(wid)
            if ws is None:
                from fastapi import HTTPException
                raise HTTPException(404, f'No hay espacio {wid}.')
            return ws

        async def sim_vincular(cuerpo: dict) -> dict:
            proyecto = cuerpo.get('project', 'E2E_SINT')
            _vincular(espacio(cuerpo['wid']), proyecto, list(cuerpo.get('feeders') or PROYECTOS[proyecto]))
            return {'project': proyecto}

        async def sim_libros(cuerpo: dict) -> dict:
            from e2e_libros_sinteticos import preparar as libros

            destino = base / 'libros' / cuerpo['wid']
            destino.mkdir(parents=True, exist_ok=True)
            return libros(destino)

        async def sim_perfil(cuerpo: dict) -> dict:
            return _perfil(cuerpo.get('tipo', 'ficticia'), base / 'pit')

        async def sim_agente(cuerpo: dict) -> dict:
            espacio(cuerpo['wid'])
            return _agente(cuerpo.get('project', 'E2E_SINT'), cuerpo.get('feeder', 'A1'))

        antes = len(app.router.routes)
        for ruta, fn in (('/__sim/vincular', sim_vincular), ('/__sim/libros', sim_libros),
                         ('/__sim/perfil', sim_perfil), ('/__sim/agente', sim_agente)):
            app.add_api_route(ruta, fn, methods=['POST'])
        # Delante de la ruta comodín de la SPA, que si no las taparía.
        nuevas = app.router.routes[antes:]
        del app.router.routes[antes:]
        app.router.routes[:0] = nuevas
        return app

    modulo_app.create_app = create_app
    return carpeta


if __name__ == '__main__':
    preparar()
    from convertersmartgrid.presentacion.web.__main__ import main

    sys.argv = [sys.argv[0], *sys.argv[1:]]
    raise SystemExit(main())
