#!/usr/bin/env python
"""Audita, alimentador por alimentador, que el libro de cargas nuevas y la tasa de crecimiento estén de verdad en
DIgSILENT tras la recalibración, sin escribir nada (004:RF-139, RF-140).

En «Cargas nuevas» y en «Con proyecto», cada fila del libro aplicada (``nuevas`` del plan de cargas) es una carga activa,
una sola vez, con tensión tras el flujo y con la P y la Q del libro. En «Sin proyecto» ninguna de ellas está activa, la
cabecera da el objetivo de su plan de ajuste (la máxima medida con la tasa) y cada fija tiene la P de su registro, sin la
tasa (004:RF-127). Corre el flujo de carga en cada caso; no cambia la hora de los casos ni sus etapas, y al terminar
deja activo el caso que estaba.

Usuario, 2026-12-12: «quiero saber si se ha integrado la validación de la recalibración de los valores de los libros y su
tasa de crecimiento: que esos valores estén en DIgSILENT físico, alimentador por alimentador». Pisco, el día antes: cada
carga se había releído al escribirla, y aun así «Con proyecto» quedó sin las de AL209 por la hora del caso.

    python tools/auditar_bloque_pf.py --proyecto P --plan-cargas cargas_pf_X.json \
        --planes-ajuste ajuste_cabecera_*.json --crecimiento 0.05 --output-json auditoria.json

Códigos de salida: 0 todo cuadra, 1 con diferencias, 2 error de datos o sin el proyecto, 3 sin la API de DIgSILENT.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

ESQUEMA = 'convertersmartgrid-auditoria-bloque-v1'


def p_q(obj) -> tuple[float, float]:
    """La P y la Q pedidas a una carga (MW, Mvar), por fase si es desequilibrada, como ``error_relectura``."""
    from cargas_pf import foto_carga

    foto = foto_carga(obj)
    if int(foto.get('i_sym') or 0) == 1:
        return (sum(float(foto.get(n) or 0.0) for n in ('plinir', 'plinis', 'plinit')),
                sum(float(foto.get(n) or 0.0) for n in ('qlinir', 'qlinis', 'qlinit')))
    return float(foto.get('plini') or 0.0), float(foto.get('qlini') or 0.0)


def _energizada(obj) -> bool:
    try:
        return bool(obj.IsEnergized())
    except AttributeError:
        return True


def _tension(obj) -> float | None:
    """La tensión de la barra de la carga tras el flujo (p.u.), ``None`` sin resultado."""
    for atributo in ('m:u1:bus1', 'm:u:bus1'):
        try:
            u = obj.GetAttribute(atributo)
        except Exception:  # noqa: BLE001 - justificado: esta versión de DIgSILENT no tiene ese atributo; se prueba el otro
            continue       # justificado: sin ese atributo se lee el siguiente; sin ninguno, None
        if u is not None and float(u) > 0:
            return float(u)
    return None


def leer_cargas(alims, feeders, esperadas=None, app=None) -> dict[str, dict[str, dict]]:
    """Por alimentador, cada carga con su P, su Q, si está activa (en servicio y con tensión) y la tensión de su barra."""
    out: dict[str, dict[str, dict]] = {}
    for f in feeders:
        elm = alims.elm.get(f)
        if elm is None:
            continue
        cargas: dict[str, dict] = {}
        for c in elm.GetObjs('ElmLod') or []:
            cargas[c.loc_name] = _leida(c)
        out[f] = cargas
    if app is not None and esperadas:
        from convertersmartgrid.aplicacion import auditoria_bloque as ab

        # 004:RF-144: la carga del libro que el alimentador no devuelve se busca en el caso activo por su nombre. Pisco
        # (2026-12-12): seis cargas recién creadas y activas en «Cargas nuevas» y «Con proyecto» se dieron por ausentes
        # y la cadena paró las obras; si está pero sin tensión, eso es lo que se dice.
        # 004:RF-148: por su nombre base, sin los «_» del final que DIgSILENT no guarda.
        faltan = {ab.nombre_base(n): f for f, cs in esperadas.items() for n in cs
                  if not ab.recortadas({ab.nombre_base(x): [x] for x in out.get(f, {})}, ab.nombre_base(n))
                  and ab.nombre_base(n) not in {ab.nombre_base(x) for x in out.get(f, {})}}
        if faltan:
            for c in app.GetCalcRelevantObjects('*.ElmLod') or []:
                base = ab.nombre_base(c.loc_name)
                f = faltan.get(base) or next((faltan[n] for n in faltan if ab.recortadas({base: [c]}, n)), None)
                if f is not None:
                    out.setdefault(f, {})[c.loc_name] = _leida(c)
    return out


def _leida(c) -> dict:
    p, q = p_q(c)
    activa = not int(getattr(c, 'outserv', 0) or 0) and _energizada(c)
    return {'p_mw': p, 'q_mvar': q, 'activa': activa, 'u': _tension(c) if activa else None}


def ultimo_plan_por_alimentador(rutas) -> dict[str, dict]:
    """El plan de ajuste más reciente de cada alimentador (por fecha del fichero): el de su calibración vigente."""
    out: dict[str, tuple[float, dict]] = {}
    for ruta in rutas or []:
        ruta = Path(ruta)
        try:
            plan = json.loads(ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        f = str(plan.get('feeder') or '').strip()
        if f and (f not in out or ruta.stat().st_mtime >= out[f][0]):
            out[f] = (ruta.stat().st_mtime, {**plan, 'fijas_liberadas_aplicacion': liberadas_de_su_aplicacion(ruta)})
    return {f: plan for f, (_t, plan) in out.items()}


def liberadas_de_su_aplicacion(ruta_plan: Path) -> list[str]:
    """004:RF-150: las SED de las fijas que liberó la calibración de ese plan (039:RF-25), según su informe de aplicación
    (``runs/*/salida/ajuste_cabecera_aplicacion_<plan>.json`` del mismo espacio).

    Ica (2026-12-12), SL142: la calibración liberó SE4096A a SE4096D (sus medidores marcaban más que la cabecera) y
    pasaron a escaladas con su kVA; la auditoría del bloque seguía comparándolas con su registro y daba cuatro errores
    (×2 a ×5) en un alimentador que cuadraba en 2 551,8 de 2 553,9 kW."""
    ruta_plan = Path(ruta_plan)
    nombre = ruta_plan.name.replace('ajuste_cabecera_', 'ajuste_cabecera_aplicacion_', 1)
    informes = sorted(ruta_plan.parent.parent.glob(f'runs/*/salida/{nombre}'), key=lambda r: r.stat().st_mtime,
                      reverse=True)
    for informe in informes:
        try:
            datos = json.loads(informe.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue                       # justificado: un informe ilegible no dice qué se liberó; se mira el siguiente
        return [str(x['sed']) for x in datos.get('fijas_liberadas') or [] if x.get('sed')]
    return []


def auditar(app, proyecto: str, plan_cargas: dict, planes: dict[str, dict], crecimiento: float | None,
            anio: int | None = None, no_convergen=()) -> tuple[dict, int]:
    from casos_pf import caso, caso_cargas_nuevas
    from cargas_pf import Alimentadores, leer_cabecera, nombre_pf
    from convertersmartgrid.adaptadores.carpeta_pf import activar_proyecto, nombre_de_perfil
    from convertersmartgrid.aplicacion import auditoria_bloque as ab

    prj = activar_proyecto(app, proyecto, nombre_de_perfil())
    if prj is None:
        return {'error': f'no está el proyecto {proyecto}'}, 2
    feeders = [str(f) for f in plan_cargas.get('feeders') or []]
    esperadas = ab.esperadas_por_alimentador(plan_cargas.get('nuevas') or [], feeders, nombre_pf)
    casos = {'cargas': caso_cargas_nuevas(app, anio), 'con': caso(app, 'con', anio), 'sin': caso(app, 'sin', anio)}
    informe: dict = {'schema': ESQUEMA, 'proyecto': proyecto, 'crecimiento': crecimiento, 'casos': {},
                     'alimentadores': {f: {'cargas_del_libro': len(esperadas.get(f) or {}), 'problemas': []}
                                       for f in feeders}}

    def anotar(f: str, rol: str, problemas) -> None:
        nombre = getattr(casos[rol], 'loc_name', rol)
        informe['alimentadores'].setdefault(f, {'problemas': []})['problemas'] += [f'«{nombre}»: {p}' for p in problemas]

    antes = app.GetActiveStudyCase()
    try:
        for rol in ('cargas', 'con', 'sin'):
            objeto = casos[rol]
            if objeto is None:
                if rol != 'sin' and not esperadas:
                    continue                                   # sin cargas del libro no hace falta «Cargas nuevas»
                informe.setdefault('errores', []).append(f'el proyecto no tiene el caso «{rol}»')
                continue
            objeto.Activate()
            ldf = app.GetFromStudyCase('ComLdf')
            rc = ldf.Execute() if ldf is not None else None
            informe['casos'][objeto.loc_name] = {'converge': rc == 0, 'codigo': rc}
            if rc != 0:
                # 004:RF-154 (Chincha, 2026-12-13): que «Cargas nuevas» o «Con proyecto» no converjan con las cargas del
                # libro es lo que resuelve su escalera; como error general, la orden paraba antes de «Con proyecto» y el
                # cierre relanzaba los 26 alimentadores «desde sus obras». Solo «Sin proyecto» sin flujo es un error.
                clave = 'sin_flujo' if rol in ('cargas', 'con') else 'errores'
                informe.setdefault(clave, []).append(f'«{objeto.loc_name}» no converge (código {rc}): no se juzga '
                                                     'ninguna carga sin flujo')
                if rol in ('cargas', 'con'):
                    # 004:RF-152: contar las cargas no pide flujo; que ninguna esté dos veces se comprueba igual. Ica
                    # (2026-12-12): «Con proyecto» no convergía y su caso se saltaba entero, sin mirar duplicados.
                    alims = Alimentadores(app, prj, feeders)
                    leidas = leer_cargas(alims, feeders, esperadas, app)
                    for f, problemas in ab.auditar_cargas(esperadas, leidas).items():
                        anotar(f, rol, [p for p in problemas if ab.es_duplicada(p)])
                continue
            alims = Alimentadores(app, prj, feeders)
            leidas = leer_cargas(alims, feeders, esperadas if rol in ('cargas', 'con') else None, app)
            for f in alims.sin_elm:
                anotar(f, rol, ['no está su alimentador (ElmFeeder) en el proyecto'])
            if rol in ('cargas', 'con'):
                # 004:RF-151: la que el flujo dejó inactiva en «Cargas nuevas» por impedir converger (025:RF-66).
                apartadas = ({ab.nombre_base(nombre_pf(str(s))) for s in no_convergen if s} if rol == 'cargas'
                             else set())
                for f, problemas in ab.auditar_cargas(esperadas, leidas, apartadas).items():
                    anotar(f, rol, problemas)
                continue
            for f in feeders:
                vistas = {ab.nombre_base(n): x for n, x in (leidas.get(f) or {}).items()}
                activas = sorted(n for n in esperadas.get(f) or {} if (vistas.get(ab.nombre_base(n)) or {}).get('activa'))
                if activas:
                    anotar(f, rol, [f"{'carga nueva' if len(activas) == 1 else 'cargas nuevas'} del libro "
                                    f"{'activa' if len(activas) == 1 else 'activas'} en el caso sin proyecto: {', '.join(activas)}"])
                plan = planes.get(f)
                if plan is None or alims.elm.get(f) is None:
                    informe['alimentadores'][f]['sin_plan_de_ajuste'] = plan is None
                    continue
                medida = leer_cabecera(alims.elm[f])
                cabecera = float(medida.kw) if getattr(medida, 'ok', True) and medida.kw is not None else None
                informe['alimentadores'][f].update({'cabecera_kw': cabecera,
                                                    'objetivo_kw': (plan.get('objetivo') or {}).get('kw'),
                                                    'crecimiento_plan': plan.get('crecimiento')})
                anotar(f, rol, ab.auditar_tasa(plan, cabecera, crecimiento))
                p_fijas = {ab.nombre_base(n): x['p_mw'] for n, x in (leidas.get(f) or {}).items()}
                anotar(f, rol, ab.auditar_fijas(ab.fijas_esperadas(plan, nombre_pf), p_fijas))
    finally:
        if antes is not None:
            antes.Activate()
    malos = sorted(f for f, d in informe['alimentadores'].items() if d.get('problemas'))
    informe['con_problemas'] = malos
    informe['cuadra'] = not malos and not informe.get('errores')
    return informe, 0 if informe['cuadra'] else 1


def auditoria_tras_el_bloque(app, plan_cargas: dict, carpeta_planes: Path,
                             crecimiento: float | None = None, no_convergen=()) -> dict:
    """004:RF-139, RF-140: la auditoría en la misma sesión de DIgSILENT en que se aplicó el bloque (``cargas_pf.py``),
    con los planes de ajuste del proyecto que están junto al plan de cargas. Nunca lanza: un fallo de la propia
    auditoría queda en su informe como error, y la cadena no sigue a las obras sin ella."""
    proyecto = str(plan_cargas.get('project') or '')
    rutas = []
    for ruta in Path(carpeta_planes).glob('ajuste_cabecera_*.json'):
        try:
            if json.loads(ruta.read_text(encoding='utf-8')).get('project') == proyecto:
                rutas.append(ruta)
        except (OSError, ValueError):
            continue                       # justificado: un plan ilegible no es de este proyecto
    try:
        informe, _rc = auditar(app, proyecto, plan_cargas, ultimo_plan_por_alimentador(rutas), crecimiento,
                               plan_cargas.get('anio_casos'), no_convergen)
    except Exception as exc:  # noqa: BLE001 - la auditoría que falla se dice; no tumba la aplicación del bloque
        informe = {'error': f'la auditoría del libro y la tasa falló: {type(exc).__name__}: {exc}', 'cuadra': False}
    return informe


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n', 1)[0])
    p.add_argument('--proyecto', required=True)
    p.add_argument('--plan-cargas', type=Path, required=True, help='El plan de cargas aplicado (cargas_pf_*.json)')
    p.add_argument('--planes-ajuste', type=Path, nargs='*', default=[],
                   help='Los planes de ajuste de cabecera; vale el más reciente de cada alimentador')
    p.add_argument('--crecimiento', type=float, help='La tasa pedida (0.05 = 5 %%)')
    p.add_argument('--anio', type=int, help='El año de los casos (spec 025), si no son los del año en curso')
    p.add_argument('--output-json', type=Path, required=True)
    args = p.parse_args(argv)
    try:                                           # la consola de Windows (cp1252) no escribe «»
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
    except (AttributeError, ValueError):
        pass
    try:
        plan_cargas = json.loads(args.plan_cargas.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        print(f'error: no se puede leer el plan de cargas {args.plan_cargas}: {exc}', flush=True)
        return 2
    planes = ultimo_plan_por_alimentador(args.planes_ajuste)
    from convertersmartgrid.adaptadores import pf_arnes

    try:
        app = pf_arnes.conectar('auditar_bloque_pf')
    except pf_arnes.PFNoDisponible as exc:
        print(f'error: {exc}', flush=True)
        return 3
    informe, rc = auditar(app, args.proyecto, plan_cargas, planes, args.crecimiento, args.anio)
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(informe, ensure_ascii=False, indent=1), encoding='utf-8')
    if informe.get('error'):
        print(f"error: {informe['error']}", flush=True)
        return rc
    for f, d in sorted(informe['alimentadores'].items()):
        for problema in d.get('problemas') or []:
            print(f'ERROR {f}: {problema}', flush=True)
    for e in informe.get('errores') or []:
        print(f'ERROR: {e}', flush=True)
    n = len(informe['alimentadores'])
    print(f"Auditoría del libro y la tasa: {n - len(informe['con_problemas'])} de {n} alimentadores cuadran en "
          'DIgSILENT.', flush=True)
    return rc


if __name__ == '__main__':
    raise SystemExit(main())
