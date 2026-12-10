"""Lo que la Norma Tarifas pide a la demanda del PIT además de la cadena (107 T75; 107:RF-83 a RF-89).

Cada función aplica un numeral con la regla citada del registro y deja lo que falta como hueco con su motivo:

- 8.1.2.c, demandas nuevas: las que reconoce la fijación de Precios en Barra vigente entran con su cita; las demás solo
  con su estudio de factibilidad o de la institución que las sustenta, y su tasa se compara con la del sistema al que
  se incorporan (o con la de proyectos similares si es una carga especial);
- 6.2.8, demandas incorporadas: su documento de sustento (con huella) y un cronograma que llega al año 30;
- F-102, código de barra: el de la misma barra en el modelo de flujo de potencia de Osinergmin que carga el operador;
- F-108, ajuste final: los dos criterios del pie del cuadro;
- F-113, F-114 y F-116: el sustento que el área declara (información de los suministradores, encuestas y solicitudes);
- 8.1.2.f y 8.1.5: los totales por nivel de tensión de F-119 a F-122 y la agregación del Área de Demanda 15;
- 8.1.4, F-123 y etapa 4 del art. 8: la densidad de cada año del horizonte en cuadrículas de 1 km², igualada al F-120,
  con cada SET y su radio de influencia;
- 3.14, 7.1, 7.2, 9.1.1, 9.1.2, 11.1 y 11.8: la generación, con su horizonte de 4 años, sus capacidades declaradas con
  sustento, la capacidad que requiere por sistema, central y grupo, y el dimensionamiento de lo compartido;
- 6.2.7: el área de concesión, con cada elemento dentro o fuera y el sustento de las obras fuera.
"""
from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ...dominio.pit import PitError
from ...dominio.registro_normativo import RegistroError, RegistroNormativo

__all__ = ['ajuste_final_f108', 'agregar_area_15', 'capacidad_requerida', 'capacidades_declaradas', 'cita',
           'comprobar_ajuste_final', 'datos_f124_declarados', 'demandas_incorporadas', 'densidades_del_horizonte',
           'dimensionar_asignacion', 'en_concesion', 'horizonte_generacion', 'lado_de_cuadricula_m',
           'obras_fuera_de_concesion', 'perdidas_literales', 'sustento_de_usuarios', 'totales_por_nivel',
           'validar_codigos_barra', 'validar_demandas_nuevas']


def cita(registro: RegistroNormativo, clave: str, fecha: str | None = None) -> dict[str, Any]:
    """La traza de una regla del registro (clave, norma, página, líneas y huella); sin ella, ``PitError``."""
    try:
        rv = registro.regla(clave, fecha)
    except RegistroError as exc:
        raise PitError(f'falta la regla {clave} en el registro normativo: no se supone ({exc})') from exc
    return {'regla': clave, 'norma': rv.norma.acto, 'pagina': rv.regla.pagina, 'lineas': rv.regla.lineas,
            'huella': rv.huella(), 'valor': rv.regla.valor}


def _sha256(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _documento(raiz: Path, valor: Any) -> tuple[dict[str, str] | None, str]:
    """Un documento de sustento declarado por su ruta (relativa al espacio): su nombre y su huella, o el motivo."""
    if not valor:
        return None, 'sin documento de sustento declarado'
    ruta = Path(str(valor if not isinstance(valor, Mapping) else valor.get('ruta') or ''))
    ruta = ruta if ruta.is_absolute() else raiz / ruta
    if not ruta.is_file():
        return None, f'el documento de sustento {ruta.name} no existe'
    return {'nombre': ruta.name, 'huella': _sha256(ruta), 'ruta': str(ruta)}, ''


def _tasa_pct(serie: Mapping[int, float] | Sequence[float]) -> float | None:
    """La tasa media anual de una serie (primer y último año con valor positivo)."""
    pares = sorted(serie.items()) if isinstance(serie, Mapping) else list(enumerate(serie))
    pares = [(int(a), float(v)) for a, v in pares if isinstance(v, (int, float)) and v > 0]
    if len(pares) < 2 or pares[-1][0] == pares[0][0]:
        return None
    (a0, v0), (an, vn) = pares[0], pares[-1]
    return ((vn / v0) ** (1 / (an - a0)) - 1) * 100


# ------------------------------------------------------------------------------------------------ 8.1.2.c (RF-83)
def validar_demandas_nuevas(registro: RegistroNormativo, nuevas: Sequence[Mapping[str, Any]],
                            reconocidas: Sequence[Mapping[str, Any]], tasas_sistema: Mapping[str, float], raiz: Path |
                            str, *, tolerancia_pp: float | None = None, fecha: str | None = None) -> dict[str, Any]:
    """Las demandas nuevas que entran al estudio (num. 8.1.2.c).

    ``reconocidas`` son las de la fijación de Precios en Barra vigente (``precios_barra.demandas_reconocidas``): entran
    con su cita. ``nuevas`` son las del libro de cargas nuevas, cada una con ``nombre``, ``sistema``, ``potencia_mw``
    (año → MW) y ``sustento`` (``tipo``: ``factibilidad`` o ``institucion``, y ``documento``); sin sustento quedan
    fuera con su hueco. La tasa de cada una se compara con la del sistema (``tasas_sistema``, %) o, si es carga
    especial (``carga_especial``), con ``tasa_similares_pct``. La norma no fija el grado de similitud: si el estudio
    declara ``tolerancia_pp`` (puntos porcentuales), la que se aparta más lleva aviso; si no, cada comparación sale
    como aviso para su validación."""
    traza = cita(registro, 'pit.norma_tarifas.8.1.2.c', fecha)
    raiz = Path(raiz)
    aceptadas: list[dict[str, Any]] = []
    huecos: list[str] = []
    avisos: list[str] = []
    for d in reconocidas:
        aceptadas.append({**d, 'origen': 'precios_en_barra', 'traza': traza})
    nombres = {d['nombre'] for d in reconocidas}
    for d in nuevas:
        nombre = str(d.get('nombre'))
        if nombre in nombres:
            continue
        sus = d.get('sustento') or {}
        if sus.get('tipo') not in ('factibilidad', 'institucion'):
            huecos.append(f'{nombre}: sin estudio de factibilidad de suministro ni de institución que la sustente '
                          '(num. 8.1.2.c): no entra al estudio')
            continue
        doc, motivo = _documento(raiz, sus.get('documento'))
        if doc is None:
            huecos.append(f'{nombre}: {motivo} (num. 8.1.2.c): no entra al estudio')
            continue
        tasa = _tasa_pct(d.get('potencia_mw') or {})
        if d.get('carga_especial'):
            ref, de = d.get('tasa_similares_pct'), 'proyectos similares'
        else:
            ref, de = tasas_sistema.get(str(d.get('sistema'))), f'el sistema {d.get("sistema")}'
        comparacion = {'tasa_pct': tasa, 'referencia_pct': ref, 'referencia': de,
                       'diferencia_pp': None if tasa is None or ref is None else tasa - float(ref)}
        if comparacion['diferencia_pp'] is None:
            avisos.append(f'{nombre}: sin tasa propia o sin la de {de}: la similitud no se valida')
        elif tolerancia_pp is None:
            avisos.append(f'{nombre}: tasa {tasa:.2f} % frente a {float(ref):.2f} % de {de} '
                          f'({comparacion["diferencia_pp"]:+.2f} pp); la norma no fija el grado de similitud')
        elif abs(comparacion['diferencia_pp']) > tolerancia_pp:
            avisos.append(f'{nombre}: tasa {tasa:.2f} % se aparta {comparacion["diferencia_pp"]:+.2f} pp de la de {de} '
                          f'(tolerancia del estudio {tolerancia_pp} pp)')
        aceptadas.append({**d, 'origen': sus['tipo'], 'documento': doc, 'similitud': comparacion, 'traza': traza})
    return {'aceptadas': aceptadas, 'huecos': huecos, 'avisos': avisos,
            'sustento': [a['documento'] for a in aceptadas if a.get('documento')]}


# ------------------------------------------------------------------------------------------- 8.1.2.d y 8.1.3 (RF-84)
def perdidas_literales(registro: RegistroNormativo, porcentajes: Mapping[str, float], fecha: str | None = None
                       ) -> dict[str, Any]:
    """El factor (1+%p) de cada nivel con la fórmula literal del 8.1.3 (regla ``pit.demanda.perdidas_literal``): %p de
    MT es el PEMT; el de BT, la parte perdida de la cadena MT, SED y BT (1 − Π(1 − p_i)); AT y MAT, cero.
    ``porcentajes`` son los de la fijación del VAD vigente de la empresa (``porcentaje`` de
    ``vad.perdidas.factores_expansion``, en %)."""
    traza = cita(registro, 'pit.demanda.perdidas_literal', fecha)
    por_nivel = traza['valor']['p_por_nivel']
    salida: dict[str, Any] = {'traza': traza}
    for nivel, filas in por_nivel.items():
        faltan = [f for f in filas if not isinstance(porcentajes.get(f), (int, float))]
        if faltan:
            raise PitError(f'pérdidas de {nivel.upper()}: la fijación no trae el porcentaje de {", ".join(faltan)}')
        queda = 1.0
        for f in filas:
            queda *= 1 - float(porcentajes[f]) / 100
        salida[nivel] = {'p': 1 - queda, 'factor': 1 + (1 - queda), 'filas': list(filas)}
    return salida


# -------------------------------------------------------------------------------- F-102, F-108, F-113/114/116 (RF-85)
def _forma(codigo: str) -> str:
    """La estructura de un código: letras → A, dígitos → 9; separadores tal cual («SET_60A» → «AAA_99A»)."""
    return re.sub(r'[0-9]', '9', re.sub(r'[A-Za-zÁÉÍÓÚÑáéíóúñ]', 'A', codigo))


def validar_codigos_barra(registro: RegistroNormativo, filas_f102: Sequence[Mapping[str, Any]],
                          modelo: Mapping[str, str] | None, fecha: str | None = None) -> dict[str, Any]:
    """El «Código Barra» de cada fila del F-102 (regla ``pit.barras.codigo_f102``): el de la misma barra en el
    modelo de flujo de potencia de Osinergmin que carga el operador (``modelo``: barra del estudio → código). Un código
    declarado que no tiene la estructura de los del modelo es un error del estudio; sin modelo, hueco."""
    traza = cita(registro, 'pit.barras.codigo_f102', fecha)
    if not modelo:
        return {'filas': [{**f, 'codigo_barra': None, 'motivo': 'el operador no cargó el modelo de flujo de '
                                                                 'Osinergmin: el código de barra no se deduce'}
                          for f in filas_f102], 'traza': traza, 'estructuras': [], 'errores': []}
    formas = sorted({_forma(str(c)) for c in modelo.values()})
    filas, errores = [], []
    for f in filas_f102:
        barra = str(f.get('barra'))
        declarado = f.get('codigo_barra')
        codigo = modelo.get(barra)
        fila = {**f, 'codigo_barra': codigo, 'motivo': '' if codigo else
                f'la barra {barra} no está en el modelo de Osinergmin: sin código'}
        if declarado and codigo and str(declarado) != codigo:
            errores.append(f'{barra}: el estudio declara {declarado} y el modelo de Osinergmin {codigo}')
        elif declarado and not codigo and _forma(str(declarado)) not in formas:
            errores.append(f'{barra}: {declarado} no sigue la estructura de los códigos del modelo ({formas})')
        filas.append(fila)
    return {'filas': filas, 'traza': traza, 'estructuras': formas, 'errores': errores}


def ajuste_final_f108(registro: RegistroNormativo, econometrico: Sequence[float], tendencial: Sequence[float],
                      fecha: str | None = None) -> dict[str, Any]:
    """La serie del F-108 con los criterios del pie del cuadro (``pit.f108.ajuste_final``): años 0 a k (k, el último del
    periodo tarifario) del econométrico; el último año del horizonte, del tendencial; entre ellos, la tasa de la
    interpolación lineal entre el econométrico del año k+1 y el tendencial del último, aplicada desde el valor del
    año k."""
    traza = cita(registro, 'pit.f108.ajuste_final', fecha)
    k = int(cita(registro, 'pit.periodo_tarifario_anios', fecha)['valor'])
    n = len(tendencial) - 1
    if len(econometrico) < k + 2 or n <= k + 1:
        raise PitError(f'F-108: el ajuste final necesita el econométrico hasta el año {k + 1} y el tendencial hasta el '
                       f'último del horizonte (tiene {len(econometrico) - 1} y {n})')
    y1, yn = float(econometrico[k + 1]), float(tendencial[n])
    linea = {i: y1 + (yn - y1) * (i - (k + 1)) / (n - (k + 1)) for i in range(k, n + 1)}
    serie = [float(v) for v in econometrico[:k + 1]]
    for i in range(k + 1, n + 1):
        serie.append(serie[-1] * linea[i] / linea[i - 1])
    return {'serie': serie, 'k': k, 'traza': traza,
            'calculo': f'años 0 a {k} del econométrico; desde {k + 1}, la tasa de la recta entre el econométrico del '
                       f'año {k + 1} y el tendencial del año {n}'}


def comprobar_ajuste_final(registro: RegistroNormativo, f108: Sequence[float], econometrico: Sequence[float],
                           tendencial: Sequence[float], *, rel: float = 1e-6, fecha: str | None = None) -> list[str]:
    """Los años del F-108 que no siguen los criterios del pie del cuadro, con su diferencia; vacía si cumple."""
    esperado = ajuste_final_f108(registro, econometrico, tendencial, fecha)['serie']
    malos = []
    for i, (v, e) in enumerate(zip(f108, esperado)):
        if v is None or not math.isclose(float(v), e, rel_tol=rel):
            malos.append(f'año {i}: F-108 {v} y el ajuste final del pie del cuadro {e:.3f}')
    return malos


_SUSTENTO_FORMATO = {'F-113': ('suministradores', 'la información pedida a los suministradores (num. 8.1.2.b)'),
                     'F-114': ('encuestas', 'las encuestas o solicitudes con factibilidad de suministro'),
                     'F-116': ('solicitudes', 'las encuestas o solicitudes que respaldan la potencia')}


def sustento_de_usuarios(raiz: Path | str, area_cruda: Mapping[str, Any]) -> dict[str, Any]:
    """El sustento de F-113, F-114 y F-116 que declara el área en ``sustento_usuarios`` (``suministradores``,
    ``encuestas`` y ``solicitudes``: cada uno, lista de ``{usuario, documento}``), con la huella de cada documento para
    la relación del 5.3; lo que falta, hueco por formato."""
    raiz = Path(raiz)
    declarado = area_cruda.get('sustento_usuarios') or {}
    salida: dict[str, Any] = {'formatos': {}, 'documentos': [], 'huecos': []}
    for codigo, (campo, que) in _SUSTENTO_FORMATO.items():
        lista = list(declarado.get(campo) or ())
        if campo == 'solicitudes':
            lista += list(declarado.get('encuestas') or ())
        docs = []
        for item in lista:
            doc, motivo = _documento(raiz, item.get('documento'))
            if doc is None:
                salida['huecos'].append(f'{codigo}, {item.get("usuario")}: {motivo}')
                continue
            docs.append({**doc, 'usuario': item.get('usuario'), 'formato': codigo})
        if not docs:
            salida['huecos'].append(f'{codigo}: el área no declara {que} (pit.areas[].sustento_usuarios.{campo})')
        salida['formatos'][codigo] = docs
        salida['documentos'] += [d for d in docs if d['ruta'] not in {x['ruta'] for x in salida['documentos']}]
    return salida


def demandas_incorporadas(registro: RegistroNormativo, incorporadas: Sequence[Mapping[str, Any]], raiz: Path | str,
                          fecha: str | None = None) -> dict[str, Any]:
    """Num. 6.2.8: cada demanda incorporada con el documento que sustenta su magnitud (``documento``, con huella) y un
    ``cronograma`` (año del horizonte → MW) que llega al año 30 (``pit.horizonte_demanda_anios``)."""
    traza = cita(registro, 'pit.norma_tarifas.6.2.8', fecha)
    horizonte = int(cita(registro, 'pit.horizonte_demanda_anios', fecha)['valor'])
    raiz = Path(raiz)
    validas, huecos = [], []
    for d in incorporadas:
        nombre = d.get('nombre')
        doc, motivo = _documento(raiz, d.get('documento'))
        cron = {int(a): v for a, v in (d.get('cronograma') or {}).items()}
        if doc is None:
            huecos.append(f'{nombre}: {motivo} de su magnitud (num. 6.2.8)')
            continue
        if not cron or max(cron) < horizonte or min(cron) < 0:
            huecos.append(f'{nombre}: su cronograma de incorporación no cubre los años 0 a {horizonte} del horizonte '
                          f'(trae {sorted(cron)[:1]}…{sorted(cron)[-1:]})')
            continue
        validas.append({**d, 'documento': doc, 'cronograma': cron, 'traza': traza})
    return {'validas': validas, 'huecos': huecos, 'sustento': [v['documento'] for v in validas]}


# ---------------------------------------------------------------------------------------- 8.1.2.f y 8.1.5 (RF-86)
def _nivel(kv: Any, niveles: Mapping[str, Sequence[float]]) -> str | None:
    if not isinstance(kv, (int, float)):
        return None
    return next((n for n, kvs in niveles.items() if any(math.isclose(kv, v, rel_tol=1e-3) for v in kvs)), None)


def totales_por_nivel(registro: RegistroNormativo, filas: Sequence[Mapping[str, Any]], fecha: str | None = None
                      ) -> dict[str, Any]:
    """Las filas TOTAL MAT, TOTAL AT, TOTAL MT y TOTAL de un resumen de potencia (F-120 a F-122): la suma de las barras
    de cada nivel (``pit.niveles_tension_kv``) por año. Una barra sin nivel o un año sin dato dejan ese total vacío."""
    niveles = {n: [float(v) for v in kvs] for n, kvs in cita(registro, 'pit.niveles_tension_kv', fecha)['valor'].items()
               if n in ('MAT', 'AT', 'MT')}
    largo = max((len(f.get('potencia_mw') or ()) for f in filas), default=0)
    sumas: dict[str, list[float | None]] = {n: [0.0] * largo for n in ('MAT', 'AT', 'MT')}
    motivos: list[str] = []
    for f in filas:
        n = _nivel(f.get('tension_kv'), niveles)
        if n is None:
            motivos.append(f'{f.get("set")} {f.get("barra")}: tensión {f.get("tension_kv")} kV sin nivel')
            continue
        serie = list(f.get('potencia_mw') or ())
        sumas[n] = [None if s is None or i >= len(serie) or not isinstance(serie[i], (int, float)) else s + serie[i]
                    for i, s in enumerate(sumas[n])]
    if motivos:
        sumas = {n: [None] * largo for n in sumas}
    total = [None if any(sumas[n][i] is None for n in sumas) else sum(sumas[n][i] for n in sumas) for i in range(largo)]
    return {'MAT': sumas['MAT'], 'AT': sumas['AT'], 'MT': sumas['MT'], 'TOTAL': total, 'motivos': motivos}


def agregar_area_15(registro: RegistroNormativo, totales_por_area: Mapping[str, Mapping[str, Sequence[float]]],
                    demandas_mat: Sequence[Mapping[str, Any]] = (), fecha: str | None = None) -> dict[str, Any]:
    """Num. 8.1.5: el Área de Demanda 15 suma por nivel las demandas ya proyectadas de cada área
    (``totales_por_area``: área → nivel → serie, de :func:`totales_por_nivel`) con las demandas MAT que pagan el peaje
    SST y SCT en su área (``demandas_mat``: ``area``, ``nombre`` y ``potencia_mw``)."""
    traza = cita(registro, 'pit.area15.agregacion', fecha)
    if not totales_por_area:
        raise PitError(f'Área de Demanda {traza["valor"]["area"]}: no hay demandas proyectadas de ninguna área que '
                       'agregar')
    largo = max(len(s) for por in totales_por_area.values() for s in por.values())
    salida: dict[str, list[float | None]] = {n: [0.0] * largo for n in ('MAT', 'AT', 'MT')}
    for area, por in totales_por_area.items():
        for n in salida:
            serie = list(por.get(n) or ())
            salida[n] = [None if s is None or i >= len(serie) or serie[i] is None else s + float(serie[i])
                         for i, s in enumerate(salida[n])]
    for d in demandas_mat:
        serie = list(d.get('potencia_mw') or ())
        salida['MAT'] = [None if s is None or i >= len(serie) or serie[i] is None else s + float(serie[i])
                         for i, s in enumerate(salida['MAT'])]
    total = [None if any(salida[n][i] is None for n in salida) else sum(salida[n][i] for n in salida)
             for i in range(largo)]
    return {'area': traza['valor']['area'], **salida, 'TOTAL': total, 'areas': sorted(totales_por_area),
            'demandas_mat': [d.get('nombre') for d in demandas_mat], 'traza': traza}


# --------------------------------------------------------------------------- 8.1.4, F-123 y etapa 4 (RF-87)
def lado_de_cuadricula_m(registro: RegistroNormativo, fecha: str | None = None) -> int:
    """El lado de la cuadrícula del F-123 en metros, de ``pit.densidad.cuadricula`` (1 km² → 1000 m)."""
    km2 = float(cita(registro, 'pit.densidad.cuadricula', fecha)['valor']['lado_km2'])
    return int(round(math.sqrt(km2) * 1000))


def densidades_del_horizonte(registro: RegistroNormativo, seds: Sequence[Mapping[str, Any]],
                             factores: Mapping[str, Sequence[float | None]], f120_mw: Mapping[int, float],
                             sets: Sequence[Mapping[str, Any]], *, usuarios: Sequence[Mapping[str, Any]] = (),
                             fecha: str | None = None) -> dict[str, Any]:
    """La densidad de cada año del horizonte (num. 8.1.4) en cuadrículas del lado de la regla, igualada a la potencia
    del F-120 de ese año (nota del F-123), con cada cuadrícula asignada a la SET más cercana (``sets``: ``nombre``,
    ``este``, ``norte`` y ``nueva``) y el radio de influencia de cada SET: la distancia al centro de la cuadrícula más
    lejana que atiende. Un año sin F-120 no se iguala y lo dice."""
    from ...aplicacion.pide import cuadriculas

    traza = cita(registro, 'pit.densidad.cuadricula', fecha)
    horizonte = int(cita(registro, 'pit.horizonte_demanda_anios', fecha)['valor'])
    lado = lado_de_cuadricula_m(registro, fecha)
    con_punto = [s for s in seds if isinstance(s.get('este'), (int, float)) and isinstance(s.get('norte'), (int, float))]
    puntos_set = [s for s in sets if isinstance(s.get('este'), (int, float)) and isinstance(s.get('norte'), (int, float))]
    if not puntos_set:
        raise PitError('etapa 4 del art. 8: ninguna SET con su punto UTM; sin ellas no hay radios de influencia')
    salida: dict[str, Any] = {'lado_m': lado, 'traza': traza, 'anios': {}, 'avisos': []}
    for anio in range(horizonte + 1):
        puntos = []
        for s in con_punto:
            serie = factores.get(str(s.get('sistema'))) or []
            f = serie[anio] if anio < len(serie) else None
            if f is not None:
                puntos.append([float(s['este']), float(s['norte']), float(s['kw']) * f, False])
        for u in usuarios:
            serie = u.get('potencia_mw') or []
            mw = serie[anio] if anio < len(serie) else None
            if mw:
                puntos.append([float(u['este']), float(u['norte']), float(mw) * 1000, True])
        suma = sum(p[2] for p in puntos) / 1000
        objetivo = f120_mw.get(anio)
        if objetivo is not None and suma > 0:
            k = float(objetivo) / suma
            for p in puntos:
                p[2] *= k
        elif objetivo is None:
            salida['avisos'].append(f'año {anio}: sin la potencia del F-120, la suma de las cuadrículas no se iguala')
        celdas = cuadriculas([tuple(p) for p in puntos], lado)
        por_set: dict[str, dict[str, Any]] = {str(s['nombre']): {'mw': 0.0, 'cuadriculas': 0, 'radio_km': 0.0,
                                                                 'nueva': bool(s.get('nueva'))} for s in puntos_set}
        for (x, y), c in celdas.items():
            cx, cy = x + lado / 2, y + lado / 2
            cerca = min(puntos_set, key=lambda s: (math.hypot(cx - float(s['este']), cy - float(s['norte'])),
                                                   str(s['nombre'])))
            d = math.hypot(cx - float(cerca['este']), cy - float(cerca['norte'])) / 1000
            r = por_set[str(cerca['nombre'])]
            r['mw'] += c['mw']
            r['cuadriculas'] += 1
            r['radio_km'] = max(r['radio_km'], d)
            c['set'] = str(cerca['nombre'])
        salida['anios'][anio] = {'cuadriculas': celdas, 'suma_mw': sum(c['mw'] for c in celdas.values()),
                                 'f120_mw': objetivo, 'sets': por_set}
    return salida


# ---------------------------------------------------------- 3.14, 7.1, 7.2, 9.1, 11.1, 11.8 y F-124 (RF-88)
def horizonte_generacion(registro: RegistroNormativo, anio_vigencia: int, fecha: str | None = None) -> list[int]:
    """Los años de la proyección del lado de la generación: 4 desde el año de vigencia de la fijación (num. 7.1.1)."""
    n = int(cita(registro, 'pit.horizonte_generacion_anios', fecha)['valor'])
    return [anio_vigencia + i for i in range(n)]


def capacidades_declaradas(registro: RegistroNormativo, declaradas: Sequence[Mapping[str, Any]], anio_vigencia: int,
                           raiz: Path | str, fecha: str | None = None) -> dict[str, Any]:
    """Num. 9.1.1: cada capacidad efectiva de un grupo, con ``titular``, ``sistema``, ``central``, ``grupo``,
    ``capacidad_mw``, ``desde`` (año) y ``sustento`` (``tipo`` de la regla ``pit.generacion.sustento`` y su
    ``documento``). Solo las del horizonte de 4 años; lo que falta, hueco."""
    tipos = list(cita(registro, 'pit.generacion.sustento', fecha)['valor']['tipos'])
    anios = horizonte_generacion(registro, anio_vigencia, fecha)
    validas, huecos = [], []
    for g in declaradas:
        nombre = f'{g.get("central")}/{g.get("grupo")}'
        faltan = [k for k in ('titular', 'sistema', 'central', 'grupo', 'capacidad_mw', 'desde') if g.get(k) in (None, '')]
        if faltan:
            huecos.append(f'{nombre}: falta {", ".join(faltan)} (num. 9.1.1)')
            continue
        sus = g.get('sustento') or {}
        if sus.get('tipo') not in tipos:
            huecos.append(f'{nombre}: su sustento tiene que ser uno de {tipos} (num. 9.1.1)')
            continue
        doc, motivo = _documento(Path(raiz), sus.get('documento'))
        if doc is None:
            huecos.append(f'{nombre}: {motivo} (num. 9.1.1)')
            continue
        desde, hasta = int(g['desde']), int(g.get('hasta') or anios[-1])
        en = [a for a in anios if desde <= a <= hasta]
        if not en:
            huecos.append(f'{nombre}: fuera del horizonte {anios[0]}-{anios[-1]} de la generación')
            continue
        validas.append({**g, 'anios': en, 'documento': doc})
    return {'validas': validas, 'huecos': huecos, 'anios': anios}


def capacidad_requerida(validas: Sequence[Mapping[str, Any]], anios: Sequence[int]) -> dict[int, dict[str, Any]]:
    """Num. 9.1.2: por año, la capacidad de transmisión que requiere la generación de cada sistema, desagregada por
    central y grupo (la suma de las capacidades efectivas en servicio ese año)."""
    salida: dict[int, dict[str, Any]] = {a: {} for a in anios}
    for g in validas:
        for a in g['anios']:
            s = salida[a].setdefault(str(g['sistema']), {'total_mw': 0.0, 'centrales': {}})
            c = s['centrales'].setdefault(str(g['central']), {'total_mw': 0.0, 'grupos': {}})
            c['grupos'][str(g['grupo'])] = float(g['capacidad_mw'])
            c['total_mw'] += float(g['capacidad_mw'])
            s['total_mw'] += float(g['capacidad_mw'])
    return salida


def dimensionar_asignacion(registro: RegistroNormativo, elementos: Sequence[Mapping[str, Any]],
                           usuarios_mw: Mapping[str, Mapping[int, float]], requerida: Mapping[int, Mapping[str, Any]],
                           fecha: str | None = None) -> list[dict[str, Any]]:
    """Arts. 7.2, 11.1 y 11.8: cada elemento con su ``asignacion`` (``demanda``, ``generacion`` o ``compartida``),
    su ``capacidad_mw`` y su ``sistema``. La asignada a la generación se adapta a la capacidad que requiere su sistema
    en los 4 años; la compartida evalúa las dos y se dimensiona con la mayor de cada año (las dos se informan); la de la
    demanda, con los MW de sus usuarios (``usuarios_mw``: elemento → año → MW)."""
    cita(registro, 'pit.norma_tarifas.11.8', fecha)
    gen_anios = sorted(requerida)
    salida = []
    for e in elementos:
        asig = e.get('asignacion') or 'demanda'
        if asig not in ('demanda', 'generacion', 'compartida'):
            raise PitError(f'{e.get("id")}: asignación {asig!r}; tiene que ser demanda, generacion o compartida')
        dem = {int(a): float(v) for a, v in (usuarios_mw.get(str(e.get('id'))) or {}).items()}
        anios = sorted(set(dem) | (set(gen_anios) if asig != 'demanda' else set()))
        if asig == 'generacion':
            anios = gen_anios
        filas = {}
        for a in anios:
            gen = ((requerida.get(a) or {}).get(str(e.get('sistema'))) or {}).get('total_mw') if asig != 'demanda' else None
            usu = dem.get(a) if asig != 'generacion' else None
            candidatos = [v for v in (usu, gen) if v is not None]
            req = max(candidatos) if candidatos else None
            filas[a] = {'usuarios_mw': usu, 'generacion_mw': gen, 'requerida_mw': req,
                        'criterio': {'demanda': 'adaptado a la demanda (11.1)',
                                     'generacion': 'adaptado a la capacidad de generación en 4 años (11.1)',
                                     'compartida': 'la mayor de las dos capacidades requeridas (7.2 y 11.8)'}[asig]}
        cap = e.get('capacidad_mw')
        insuf = [a for a, f in filas.items() if f['requerida_mw'] is not None and isinstance(cap, (int, float))
                 and f['requerida_mw'] > cap]
        salida.append({'id': e.get('id'), 'asignacion': asig, 'capacidad_mw': cap, 'anios': filas,
                       'insuficiente_en': insuf})
    return salida


def datos_f124_declarados(validas: Sequence[Mapping[str, Any]], fuente: Mapping[str, str], *, area: str | None,
                          tipo_sistema: str | None) -> dict[str, Any]:
    """Los datos del F-124 desde las capacidades declaradas con sustento (num. 9.1.1 y nota del formato), en lugar de
    la máxima medida: una fila por grupo, con su titular, su año y su sustento."""
    filas = [{'titular': g['titular'], 'central': g['central'], 'anio': min(g['anios']), 'grupo': g['grupo'],
              'capacidad_mw': round(float(g['capacidad_mw']), 4),
              'sustento': f'{g["sustento"]["tipo"]}: {g["documento"]["nombre"]} (sha256 {g["documento"]["huella"][:12]})',
              '_motivos': {}} for g in validas]
    motivos = {} if tipo_sistema else {'tipo_sistema': 'el estudio no declara el tipo de sistema'}
    return {'fuente': fuente, 'cabecera': {'area': area, 'tipo_sistema': tipo_sistema}, 'bloques': {'grupos': filas},
            '_motivos_cabecera': motivos, 'avisos': [],
            'seccion_sustento': [{'central': g['central'], 'grupo': g['grupo'], 'tipo': g['sustento']['tipo'],
                                  'documento': g['documento']} for g in validas]}


# --------------------------------------------------------------------------------------------- 6.2.7 (RF-89)
def _dentro(x: float, y: float, poligono: Sequence[Sequence[float]]) -> bool:
    dentro = False
    n = len(poligono)
    for i in range(n):
        x1, y1 = poligono[i]
        x2, y2 = poligono[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            dentro = not dentro
    return dentro


def _puntos(e: Mapping[str, Any]) -> list[tuple[float, float]]:
    if isinstance(e.get('coordenadas'), Sequence) and e['coordenadas']:
        return [(float(p[0]), float(p[1])) for p in e['coordenadas']]
    if isinstance(e.get('este'), (int, float)) and isinstance(e.get('norte'), (int, float)):
        return [(float(e['este']), float(e['norte']))]
    return []


def en_concesion(registro: RegistroNormativo, elementos: Sequence[Mapping[str, Any]],
                 poligono: Sequence[Sequence[float]] | None, fecha: str | None = None) -> dict[str, Any]:
    """Num. 6.2.7: cada elemento del ámbito dentro o fuera del área de concesión (``poligono`` UTM del perfil,
    ``pit.areas[].concesion``). Un elemento con algún punto fuera queda fuera; sin coordenadas, se nombra."""
    traza = cita(registro, 'pit.norma_tarifas.6.2.7', fecha)
    if not poligono or len(poligono) < 3:
        return {'dentro': [], 'fuera': [], 'sin_coordenadas': [], 'traza': traza,
                'hueco': 'el área no declara su área de concesión (pit.areas[].concesion): el alcance no se comprueba'}
    dentro, fuera, sin = [], [], []
    for e in elementos:
        pts = _puntos(e)
        if not pts:
            sin.append(str(e.get('id')))
        elif all(_dentro(x, y, poligono) for x, y in pts):
            dentro.append(str(e.get('id')))
        else:
            fuera.append(str(e.get('id')))
    return {'dentro': dentro, 'fuera': fuera, 'sin_coordenadas': sin, 'traza': traza, 'hueco': ''}


def obras_fuera_de_concesion(registro: RegistroNormativo, cambios: Sequence[Mapping[str, Any]],
                             poligono: Sequence[Sequence[float]] | None, raiz: Path | str,
                             fecha: str | None = None) -> dict[str, Any]:
    """Num. 6.2.7: una obra fuera del área de concesión (ampliación de la frontera eléctrica) necesita su documento de
    una entidad de desarrollo (``sustento_frontera``: ``entidad`` y ``documento``); sin él no es admisible."""
    elementos = [c.get('elemento') if isinstance(c.get('elemento'), Mapping) else {} for c in cambios]
    ubicadas = en_concesion(registro, elementos, poligono, fecha)
    admisibles, no_admisibles, sustento = [], [], []
    for c, e in zip(cambios, elementos):
        eid = str(e.get('id'))
        if eid not in ubicadas['fuera']:
            admisibles.append(eid)
            continue
        sus = c.get('sustento_frontera') or {}
        doc, motivo = _documento(Path(raiz), sus.get('documento'))
        if doc is None or not sus.get('entidad'):
            no_admisibles.append({'id': eid, 'motivo': f'fuera del área de concesión: {motivo or "sin la entidad"} '
                                                       '(MINEM, gobierno regional o local, num. 6.2.7)'})
        else:
            admisibles.append(eid)
            sustento.append({**doc, 'entidad': sus['entidad'], 'obra': eid})
    return {'admisibles': admisibles, 'no_admisibles': no_admisibles, 'sustento': sustento,
            'hueco': ubicadas['hueco'], 'sin_coordenadas': ubicadas['sin_coordenadas']}
