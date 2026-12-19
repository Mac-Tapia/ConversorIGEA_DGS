#!/usr/bin/env python
"""Traslado definitivo de una parte de un alimentador a otro en un proyecto de DIgSILENT (098:RF-72).

Pisco (2026-12-18): desde noviembre 98 SED de AL105 se alimentan por PO101 y un cliente de 3,5 MW de PA217 por AL209, y
el archivo de la red es anterior. Con la red de antes, la máxima de hoy de cada cabecera se repartía entre cargas que ya
no son suyas. Este guion hace el traslado en los tres casos de trabajo:

1. Crea la línea de unión en su propia variación (``Traslado_<desde>_<hacia>``), que se puede desactivar.
2. Abre el punto de corte en el escenario de cada caso (un interruptor, un acoplador o un tramo).
3. Comprueba en cada caso que converge, que no se pierde ninguna carga y que pasan las que se esperaban.
4. Pone a las trasladadas la etiqueta de su alimentador nuevo, para que la calibración las cuente en él.

Si algo no se cumple en un caso, todo vuelve a como estaba. No retira ni cambia nada de lo que ya existe en la red.
Con ``--registro`` anota el traslado en el espacio de trabajo (098:RF-71), solo si quedó hecho.

    python tools/transferencia_definitiva_pf.py --plan traslado.json --output-json informe.json --registro ESPACIO

El plan: ``{"proyecto": "P", "desde": "X", "hacia": "Y", "fecha": "AAAA-MM-DD", "cortar": {"clase": "ElmLne",
"nombre": "..."}, "unir": {"cede": "<barra>", "recibe": "<barra>", "tipo_de": "<línea>", "km": 0.1},
"deben_pasar": ["<carga>"], "deben_quedar": ["<carga>"]}``.

Códigos de salida: 0 hecho (o ya estaba), 1 no se cumplió y se restituyó, 2 error de datos, 3 sin la API de DIgSILENT.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cargas_pf import alimentadores_nativos, clave_pf, crear_variacion, gps_de, nombre_libre, nombre_pf  # noqa: E402
from casos_pf import casos_del_proyecto, caso_cargas_nuevas  # noqa: E402

from convertersmartgrid.adaptadores.pf_arnes import borrar_en_su_proyecto  # noqa: E402

ETIQUETA = 'p:alimentador'
CLASES_DE_CORTE = {'StaSwitch': ('on_off', 0), 'ElmCoup': ('on_off', 0), 'ElmLne': ('outserv', 1)}
#: El mismo nombre que lee la web (``services.TRANSFERENCIAS_DEFINITIVAS``).
REGISTRO = 'transferencias_definitivas.json'


class NoSeCumple(RuntimeError):
    """El traslado no deja la red como se pidió: se restituye."""


def _flujo_converge(app) -> bool:
    ldf = app.GetFromStudyCase('ComLdf')
    return ldf is not None and ldf.Execute() == 0


def _unico(app, clase: str, nombre: str):
    hallados = [o for o in app.GetCalcRelevantObjects(f'*.{clase}') or [] if o.loc_name == nombre]
    if len(hallados) != 1:
        raise ValueError(f'{clase} «{nombre}»: hay {len(hallados)} en la red y hace falta uno')
    return hallados[0]


def _corte(app, proyecto, cortar: dict):
    clase, nombre = cortar.get('clase'), cortar.get('nombre')
    if clase not in CLASES_DE_CORTE:
        raise ValueError(f'el corte es de clase {clase}: se admite {", ".join(CLASES_DE_CORTE)}')
    if clase != 'StaSwitch':
        return _unico(app, clase, nombre)
    # Los interruptores de cubículo no salen en GetCalcRelevantObjects: se buscan en los extremos de su tramo.
    tramo = _unico(app, 'ElmLne', cortar.get('tramo'))
    hallados = [s for c in (tramo.bus1, tramo.bus2) if c is not None
                for s in c.GetContents('*.StaSwitch') or [] if s.loc_name == nombre]
    if len(hallados) != 1:
        raise ValueError(f'el tramo {tramo.loc_name} tiene {len(hallados)} interruptores «{nombre}» y hace falta uno')
    return hallados[0]


def _cargas(alimentador) -> dict[str, object]:
    return {clave_pf(c): c for c in alimentador.GetObjs('ElmLod') or []}


def _poner_etiqueta(carga, valor) -> None:
    carga.SetAttribute(ETIQUETA, valor)


def trasladar(app, plan: dict) -> tuple[dict, int]:
    """098:RF-72. El informe y el código de salida; con 1 o 2 el proyecto queda como estaba."""
    from convertersmartgrid.adaptadores.carpeta_pf import activar_proyecto, nombre_de_perfil

    desde, hacia = str(plan['desde']), str(plan['hacia'])
    informe = {'proyecto': plan['proyecto'], 'desde': desde, 'hacia': hacia, 'fecha': plan.get('fecha'), 'casos': {}}
    proyecto = activar_proyecto(app, plan['proyecto'], nombre_de_perfil())
    if proyecto is None:
        return {**informe, 'error': f"no está el proyecto {plan['proyecto']}"}, 2
    roles = casos_del_proyecto(app)
    casos = [c for c in (roles.get('sin'), caso_cargas_nuevas(app), roles.get('con')) if c is not None]
    base = roles.get('base')
    if not casos or base is None:
        return {**informe, 'error': 'faltan «Sin proyecto» o «Caso base»'}, 2
    elm = {f.loc_name: f for f in proyecto.GetContents('*.ElmFeeder', 1) or []}
    if desde not in elm or hacia not in elm or desde == hacia:
        return {**informe, 'error': f'no están los alimentadores {desde} y {hacia}'}, 2
    de_partida = app.GetActiveStudyCase()
    pasar, quedar = set(plan.get('deben_pasar') or []), set(plan.get('deben_quedar') or [])
    antes: dict[str, tuple[dict, dict, int]] = {}
    variacion = None
    etiquetas: list[tuple[object, object]] = []
    atributo, abierto = CLASES_DE_CORTE.get(plan['cortar'].get('clase'), (None, None))
    try:
        # ---------------------------------------------------------------- solo lectura
        try:
            hechos = []
            for caso in casos:
                caso.Activate()
                if app.GetActiveScenario() is None:
                    raise ValueError(f'«{caso.loc_name}» no tiene escenario activo: el corte iría a la red de todos')
                if not _flujo_converge(app):
                    raise ValueError(f'«{caso.loc_name}» no converge antes del traslado')
                corte = _corte(app, proyecto, plan['cortar'])
                x, y = _cargas(elm[desde]), _cargas(elm[hacia])
                antes[caso.loc_name] = (x, y, int(getattr(corte, atributo, 1 - abierto) or 0))
                en_y = {c.loc_name for c in y.values()}
                hechos.append(bool(pasar) and pasar <= en_y)
                faltan = (pasar | quedar) - en_y - {c.loc_name for c in x.values()}
                if faltan:
                    raise ValueError(f'«{caso.loc_name}»: no cuelgan de {desde} ni de {hacia}: {sorted(faltan)}')
                for lado in ('cede', 'recibe'):
                    _unico(app, 'ElmTerm', plan['unir'][lado])
                _unico(app, 'ElmLne', plan['unir']['tipo_de'])
            if all(hechos):
                return {**informe, 'ya_estaba': True}, 0
        except (ValueError, KeyError) as exc:
            return {**informe, 'error': str(exc)}, 2
        # ---------------------------------------------------------------- la unión, en su variación
        # En el caso de hora más temprana: una etapa posterior a la hora de un caso no se aplica en él (081:RF-100).
        min(casos, key=lambda c: int(getattr(c, 'iStudyTime', 0) or 0)).Activate()
        variacion, _etapa = crear_variacion(app, f'Traslado_{desde}_{hacia}', f'{desde}_{hacia}')
        linea, interruptores = _unir(app, plan)
        informe['variacion'], informe['linea'] = variacion.loc_name, linea.loc_name
        # ---------------------------------------------------------------- el corte y la comprobación, caso a caso
        trasladadas: dict[str, object] = {}
        for caso in casos:
            caso.Activate()
            setattr(_corte(app, proyecto, plan['cortar']), atributo, abierto)
            variacion.Activate()
            # El servicio es dato de operación: cada escenario guarda el suyo (081:RF-80).
            linea.outserv = 0
            for s in interruptores:
                s.on_off = 1
            if not _flujo_converge(app):
                raise NoSeCumple(f'«{caso.loc_name}» no converge con el traslado')
            x0, y0, _estado = antes[caso.loc_name]
            x, y = _cargas(elm[desde]), _cargas(elm[hacia])
            nuevas = {k: c for k, c in y.items() if k in x0 and k not in y0}
            perdidas = sorted(c.loc_name for k, c in {**x0, **y0}.items() if k not in x and k not in y)
            if perdidas:
                raise NoSeCumple(f'«{caso.loc_name}»: quedan sin alimentar {perdidas}')
            en_los_dos = sorted(c.loc_name for k, c in x.items() if k in y)
            if en_los_dos:
                raise NoSeCumple(f'«{caso.loc_name}»: {desde} y {hacia} quedan en anillo con {len(en_los_dos)} cargas')
            nombres = {c.loc_name for c in nuevas.values()}
            if not nuevas or pasar - nombres or quedar & nombres:
                raise NoSeCumple(f'«{caso.loc_name}»: pasan {len(nuevas)} cargas; no pasan {sorted(pasar - nombres)} y '
                                 f'pasan sin deber {sorted(quedar & nombres)}')
            trasladadas.update(nuevas)
            informe['casos'][caso.loc_name] = {'pasan': len(nuevas), 'quedan': len(x), 'reciben': len(y)}
        # ---------------------------------------------------------------- la etiqueta, en la red de todos los casos
        base.Activate()
        if app.GetRecordingStage() is not None:
            raise NoSeCumple('en el «Caso base» graba una etapa: la etiqueta quedaría solo en esa variación')
        for c in trasladadas.values():
            valor = c.GetAttribute(ETIQUETA)
            etiquetas.append((c, valor))
            _poner_etiqueta(c, [hacia] if isinstance(valor, (list, tuple)) else hacia)
        for caso in casos:
            caso.Activate()
            y0 = antes[caso.loc_name][1]
            ajenas = sorted(c.loc_name for k, c in _cargas(elm[hacia]).items()
                            if k not in y0 and alimentadores_nativos(c) != {hacia})
            if ajenas:
                raise NoSeCumple(f'«{caso.loc_name}»: siguen con otra etiqueta {ajenas}')
            app.GetActiveScenario().Save()
        informe['sed'] = sorted(c.loc_name for c in trasladadas.values())
    except Exception as exc:  # noqa: BLE001 - todo fallo deja el proyecto como estaba, y se dice
        informe['error'] = str(exc) if isinstance(exc, NoSeCumple) else f'{type(exc).__name__}: {exc}'
        informe['restitucion'] = _restituir(app, proyecto, plan, casos, base, antes, variacion, etiquetas, atributo)
        return informe, 1
    finally:
        if de_partida is not None:
            de_partida.Activate()
    return informe, 0


def _unir(app, plan: dict):
    """La línea de unión entre las dos barras, con el tipo de una línea que ya existe, en la variación que graba."""
    if app.GetRecordingStage() is None:
        raise NoSeCumple('la variación del traslado no quedó grabando')
    unir = plan['unir']
    cede, recibe = (_unico(app, 'ElmTerm', unir[lado]) for lado in ('cede', 'recibe'))
    if abs(float(cede.uknom) - float(recibe.uknom)) > 1e-3 * float(recibe.uknom):
        raise NoSeCumple(f'{cede.loc_name} es de {cede.uknom:g} kV y {recibe.loc_name} de {recibe.uknom:g} kV')
    red = recibe.GetParent()
    while red.GetClassName() != 'ElmNet':                 # la barra de una SED cuelga de su ElmSubstat
        red = red.GetParent()
    linea = red.CreateObject('ElmLne', nombre_libre(red, 'ElmLne', nombre_pf(f"Traslado_{plan['desde']}_{plan['hacia']}")))
    linea.typ_id = _unico(app, 'ElmLne', unir['tipo_de']).typ_id
    linea.dline, linea.nlnum = float(unir['km']), 1
    puntos = [gps_de(b) for b in (recibe, cede)]
    if all(puntos):
        linea.SetAttribute('GPScoords', [list(p) for p in puntos])
    interruptores = []
    for lado, barra in enumerate((recibe, cede)):
        cub = barra.CreateObject('StaCubic', nombre_pf(f'Cub_{linea.loc_name}_{lado}'))
        cub.obj_id, cub.obj_bus = linea, lado
        interruptor = cub.CreateObject('StaSwitch', nombre_pf(f'SW_{linea.loc_name}_{lado}'))
        if interruptor is not None:
            interruptor.aUsage = 'swt'
            interruptores.append(interruptor)
    return linea, interruptores


def _restituir(app, proyecto, plan, casos, base, antes, variacion, etiquetas, atributo) -> dict:
    """Etiquetas, corte y variación, como estaban; dice qué no pudo devolver."""
    fallos = []
    base.Activate()
    for c, valor in etiquetas:
        try:
            _poner_etiqueta(c, valor)
        except Exception as exc:  # noqa: BLE001 - se sigue con lo demás y se dice
            fallos.append(f'etiqueta de {c.loc_name}: {exc}')
    converge = {}
    for caso in casos:
        try:
            caso.Activate()
            if variacion is not None:
                variacion.Deactivate()
            if caso.loc_name in antes:
                setattr(_corte(app, proyecto, plan['cortar']), atributo, antes[caso.loc_name][2])
            app.GetActiveScenario().Save()
            converge[caso.loc_name] = _flujo_converge(app)
        except Exception as exc:  # noqa: BLE001 - igual
            fallos.append(f'«{caso.loc_name}»: {exc}')
    if variacion is not None:
        try:
            borrar_en_su_proyecto(variacion, proyecto)                                          # 084:RF-26
        except Exception as exc:  # noqa: BLE001 - igual
            fallos.append(f'variación {variacion.loc_name}: {exc}')
    return {'converge': converge, 'fallos': fallos}


def registrar(espacio: Path, plan: dict, informe: dict) -> Path:
    """098:RF-71: el traslado hecho, en el registro del espacio; el mismo traslado no se anota dos veces."""
    ruta = Path(espacio) / REGISTRO
    datos = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    fila = {'desde': plan['desde'], 'hacia': plan['hacia'], 'fecha': plan.get('fecha'), 'sed': informe['sed'],
            'variacion': informe.get('variacion'), 'motivo': plan.get('motivo')}
    filas = datos.setdefault(plan['proyecto'], [])
    if not any(f['desde'] == fila['desde'] and f['hacia'] == fila['hacia'] and f['sed'] == fila['sed'] for f in filas):
        filas.append(fila)
    temporal = ruta.with_suffix('.tmp')
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(temporal, ruta)
    return ruta


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Traslada para siempre una parte de un alimentador a otro en los tres casos '
                                            'de un proyecto de DIgSILENT, o lo deja como estaba.')
    p.add_argument('--plan', type=Path, required=True, help='JSON con el traslado (ver la cabecera del guion)')
    p.add_argument('--output-json', type=Path, required=True)
    p.add_argument('--registro', type=Path, help='Carpeta del espacio de trabajo donde anotar el traslado hecho')
    args = p.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)
    except (AttributeError, ValueError):
        pass
    plan = json.loads(args.plan.read_text(encoding='utf-8'))
    if args.registro and not args.registro.is_dir():
        print(f'error: no existe el espacio {args.registro}', flush=True)
        return 2
    from convertersmartgrid.adaptadores import pf_arnes

    try:
        app = pf_arnes.conectar('transferencia_definitiva_pf')
    except pf_arnes.PFNoDisponible as exc:
        print(f'error: {exc}', flush=True)
        return 3
    informe, rc = trasladar(app, plan)
    if rc == 0 and not informe.get('ya_estaba'):
        from cargas_pf import completar_diagrama

        informe['dibujo'] = completar_diagrama(app, app.GetActiveProject())                     # 016:RF-89
        if args.registro:
            informe['registro'] = str(registrar(args.registro, plan, informe))
    args.output_json.write_text(json.dumps(informe, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    if informe.get('error'):
        print(f"error: {informe['error']}; restitución: {informe.get('restitucion')}", flush=True)
    elif informe.get('ya_estaba'):
        print(f"{plan['desde']} → {plan['hacia']}: ya estaba trasladado.", flush=True)
    else:
        for caso, n in informe['casos'].items():
            print(f"«{caso}»: pasan {n['pasan']} cargas de {plan['desde']} a {plan['hacia']}; quedan {n['quedan']} y "
                  f"{n['reciben']}; converge.", flush=True)
    return rc


if __name__ == '__main__':
    raise SystemExit(main())
