"""Clasificador de informes en dos niveles (spec 026, RF-14 a RF-16).

Primer nivel, el informe: estudio eléctrico o factibilidad (spec 017). Segundo nivel, el
subtipo de estudio: alimentación de carga nueva, mejora de tensión, refuerzo de red,
migración de tensión, transferencia o PIDE; la lista sale del perfil
(``asistente.subtipos_estudio``) y puede crecer sin tocar el código.

Usa el mismo codificador Transformer que las órdenes, con dos cabezas. Aprende de
descripciones sintéticas de cada subtipo, de los informes que genera la web y de cada
corrección del operador (RF-15), y se promueve con las mismas puertas.

026:RF-36: una segunda arquitectura, elegible al entrenar, en ``clasificador_vectores.py`` (vectores de un codificador
preentrenado y regresión logística). ``cargar`` abre la que esté en uso según su ``modelo.json``.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import re
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import almacen
from .sinteticos import SUBTIPOS_ESTUDIO, normalizar
from ...dominio.runtime_paths import raiz_programa
from .transformer import (
    LARGO_MAX,
    Configuracion,
    dispositivo_de_calculo,
    modulo_torch,
    alfabeto,
    cargar_pesos,
    codificar,
    construir_red,
    guardar_pesos,
    liberar_gpu,
    lotes,
    promover,
    raiz_modelos,
    rellenar,
    version_promovida,
)

from ...dominio.contratos_aprendizaje import TIPOS_INFORME
METRICAS_INFORME = ('acierto_tipo', 'acierto_subtipo')
SEMILLA_PRUEBA = 7919
#: 026:RF-36: las arquitecturas que se pueden entrenar, con el nombre que queda en el registro.
ARQUITECTURAS = {'transformer': 'transformer_informes', 'vectores': 'vectores_e5_logistica'}

#: Una carga nueva puede ser una factibilidad o un estudio eléctrico; cada tipo con sus frases.
#: Con las mismas frases y el tipo solo en un prefijo (a veces vacío), el clasificador decía
#: «estudio» de «informe de factibilidad: solicitud de suministro…» (2026-10-24).
_FACTIBILIDAD = (
    'solicitud de factibilidad de suministro para {kw} kW en {lugar}',
    'factibilidad de suministro de una carga nueva en la SED {sed}',
    'punto de diseño para la carga de {kw} kW solicitada por {cliente}',
    'carta de factibilidad de suministro eléctrico a {cliente} por {kw} kW')
_PLANTILLAS = {
    'alimentación de carga nueva': (
        'atención de la nueva carga de {kw} kW del cliente {cliente} desde {a}',
        'estudio eléctrico para alimentar la carga nueva de {kw} kW desde {a}',
        'alimentación de la carga nueva de {kw} kW: flujo de potencia de {a}'),
    'mejora de tensión': (
        'mejora del nivel de tensión en el extremo del alimentador {a}',
        'subtensión de {v} p.u. en {a}: bancos de condensadores',
        'regulación de tensión con reguladores en la troncal de {a}',
        'caída de tensión fuera de la norma en la SED {sed}'),
    'refuerzo de red': (
        'refuerzo de la red con una nueva terna en el alimentador {a}',
        'cambio de sección del conductor del tramo troncal de {a}',
        'sobrecarga del conductor del tramo {sed}: reforzamiento',
        'cargabilidad de {v} % en la troncal de {a}, se propone refuerzo'),
    'migración de tensión': (
        'migración del alimentador {a} de 10 kV a 22,9 kV',
        'cambio de nivel de tensión de la red de {a}',
        'migración de tensión aguas abajo del nodo {sed}'),
    'transferencia': (
        'transferencia de carga entre {a} y {b}',
        'enlace entre los alimentadores {a} y {b} para transferir carga',
        'maniobra de transferencia de {kw} kW de {a} a {b}'),
    'PIDE': (
        'plan de inversiones en distribución eléctrica del sistema {s}',
        'formatos del PIDE y priorización de obras del sistema {s}',
        'diagnóstico y alternativas del PIDE para {a}'),
}
#: «informe» va en los dos: con «informe de estudio» solo en uno, «informe solicitud de
#: factibilidad…» salía estudio (2026-10-24); el tipo lo dice el contenido, no la primera palabra.
_PREFIJO = {'estudio': ('estudio eléctrico: ', 'informe de estudio: ', 'informe ', 'este informe ', ''),
            'factibilidad': ('informe de factibilidad: ', 'factibilidad: ', 'informe ', 'este informe ', '')}


def _rellenar_plantilla(p: str, rnd: random.Random) -> str:
    codigo = f"{''.join(rnd.choice('ABCDEFGHIJKLMNOPQRSTUVWXYZ') for _ in range(2))}{rnd.randint(100, 299)}"
    return p.format(kw=rnd.choice((150, 300, 500, 1200, 2500)),
                    lugar=rnd.choice(('la zona industrial', 'el fundo', 'la urbanización')),
                    cliente=rnd.choice(('Agrícola Norte', 'Minera Sur', 'Condominio Los Pinos')), a=codigo,
                    b=f'{codigo[:2]}{rnd.randint(100, 299)}', sed=f'SE{rnd.randint(10000, 99999)}',
                    v=rnd.choice(('0,91', '0,88', '112', '135')), s=rnd.choice(('Norte', 'Costa', 'Valle')))


def generar(subtipos: Sequence[str] = SUBTIPOS_ESTUDIO, *, por_subtipo: int = 120, semilla: int = 0
            ) -> list[tuple[str, str, str]]:
    """``(texto, tipo, subtipo)`` sintéticos; un subtipo sin plantillas usa su propio nombre."""
    rnd = random.Random(semilla)
    out = []
    for sub in subtipos:
        plantillas = _PLANTILLAS.get(sub) or (f'{sub} en {{a}}', f'estudio de {sub} del sistema {{s}}')
        for _ in range(por_subtipo):
            tipo = 'factibilidad' if sub == 'alimentación de carga nueva' and rnd.random() < 0.6 else 'estudio'
            frases = _FACTIBILIDAD if tipo == 'factibilidad' else plantillas
            texto = rnd.choice(_PREFIJO[tipo]) + _rellenar_plantilla(rnd.choice(frases), rnd)
            out.append((texto, tipo, sub))
    rnd.shuffle(out)
    return out


def trozos(texto: str, maximo: int = 8) -> list[str]:
    """Un informe largo en trozos del tamaño del modelo; se promedian (los primeros dicen el asunto)."""
    t = re.sub(r'\s+', ' ', texto).strip()
    return [t[i:i + LARGO_MAX] for i in range(0, min(len(t), LARGO_MAX * maximo), LARGO_MAX)] or ['']


@dataclass
class ClasificadorInformes:
    red: Any
    simbolos: dict[str, int]
    subtipos: list[str]
    cfg: Configuracion
    version: str = ''

    def clasificar(self, texto: str) -> dict[str, Any]:
        torch = modulo_torch()
        disp = next(self.red.parameters()).device
        self.red.eval()
        with torch.no_grad():
            clases, _ = self.red(rellenar(codificar(trozos(texto), self.simbolos)).to(disp))
        pt = torch.softmax(clases['tipo'], -1).mean(0).cpu()
        ps = torch.softmax(clases['subtipo'], -1).mean(0).cpu()
        orden = torch.argsort(ps, descending=True).tolist()
        return {'tipo': TIPOS_INFORME[int(pt.argmax())], 'confianza_tipo': float(pt.max()),
                'subtipo': self.subtipos[orden[0]], 'confianza_subtipo': float(ps[orden[0]]),
                'alternativas': [(self.subtipos[i], float(ps[i])) for i in orden[1:3]], 'version': self.version}


def entrenar(ejemplos: Sequence[tuple[str, str, str]], subtipos: Sequence[str], cfg: Configuracion | None = None,
             log: Callable[[str], None] = lambda _m: None) -> ClasificadorInformes:
    torch = modulo_torch()
    cfg = cfg or Configuracion(epocas=12)
    liberar_gpu()
    torch.manual_seed(cfg.semilla)
    rnd = random.Random(cfg.semilla)
    disp = dispositivo_de_calculo()
    subtipos = list(subtipos)
    simbolos = {c: i + 3 for i, c in enumerate(alfabeto([t for t, _, _ in ejemplos]))}
    red = construir_red(len(simbolos) + 3, {'tipo': len(TIPOS_INFORME), 'subtipo': len(subtipos)}, cfg).to(disp)
    opt = torch.optim.AdamW(red.parameters(), lr=cfg.lr, weight_decay=0.01)
    ids = codificar([trozos(t)[0] for t, _, _ in ejemplos], simbolos)
    yt = [TIPOS_INFORME.index(tp) for _, tp, _ in ejemplos]
    ys = [subtipos.index(s) for _, _, s in ejemplos]
    ce = torch.nn.CrossEntropyLoss()
    for epoca in range(cfg.epocas):
        red.train()
        total, n = 0.0, 0
        for lote in lotes(len(ejemplos), cfg.lote, rnd):
            clases, _ = red(rellenar([ids[i] for i in lote]).to(disp))
            perdida = ce(clases['tipo'], torch.tensor([yt[i] for i in lote], device=disp)) + \
                ce(clases['subtipo'], torch.tensor([ys[i] for i in lote], device=disp))
            opt.zero_grad()
            perdida.backward()
            opt.step()
            total, n = total + float(perdida.detach()), n + 1
        log(f'  época {epoca}: pérdida {total / max(n, 1):.4f}')
    return ClasificadorInformes(red, simbolos, subtipos, cfg)


def evaluar(modelo: ClasificadorInformes, ejemplos: Sequence[tuple[str, str, str]]) -> dict[str, float]:
    t = s = 0
    for texto, tipo, sub in ejemplos:
        r = modelo.clasificar(texto)
        t += r['tipo'] == tipo
        s += normalizar(r['subtipo']) == normalizar(sub)
    n = max(len(ejemplos), 1)
    return {'acierto_tipo': t / n, 'acierto_subtipo': s / n, 'ejemplos': len(ejemplos)}


def subtipos_del_perfil() -> list[str]:
    """Los subtipos del perfil, con los de la spec si el perfil no dice otros (RF-16)."""
    try:
        from ...dominio.perfil_empresa import datos_perfil

        lista = ((datos_perfil() or {}).get('asistente') or {}).get('subtipos_estudio')
    except Exception:  # noqa: BLE001 - sin perfil, los de la spec
        lista = None
    return list(lista or SUBTIPOS_ESTUDIO)


def registrar(texto: str, tipo: str, subtipo: str, origen: str, grupo: str | None = None) -> None:
    """Un informe o una corrección como ejemplo del próximo entrenamiento (RF-15).

    026:RF-33: ``grupo`` junta las versiones de un mismo informe (el CA191 se generó nueve veces): van todas a
    entrenamiento o todas a prueba. Sin él, cada texto es su propio grupo.
    """
    fila = {'texto': texto[:LARGO_MAX * 8], 'tipo': tipo, 'subtipo': subtipo, 'origen': origen}
    if grupo:
        fila['grupo'] = str(grupo)
    almacen.anotar('informes', fila)


def _grupo(f: dict) -> str:
    return str(f.get('grupo') or hashlib.sha256(str(f.get('texto', '')).encode('utf-8')).hexdigest())


def _grupos_de_prueba(filas: Sequence[dict]) -> set[str]:
    """026:RF-33: un quinto de los grupos de cada tipo y subtipo va a prueba, al menos uno si hay dos o más.

    Por posición (``i % 5``), con 9 informes la prueba tenía 2 y ninguno de factibilidad cuando tocaba; y versiones
    casi iguales de un mismo informe quedaban a los dos lados (2026-11-11). El orden sale de la huella: no depende
    de cuándo se anotó cada uno. Por tipo solo, los cinco de «mejora de tensión» cayeron en prueba y ninguno entrenaba.
    """
    por_tipo: dict[tuple[str, str], set[str]] = {}
    for f in filas:
        por_tipo.setdefault((f['tipo'], f['subtipo']), set()).add(_grupo(f))
    elegidos: set[str] = set()
    for grupos in por_tipo.values():
        orden = sorted(grupos, key=lambda g: hashlib.sha256(f'026-RF-33:{g}'.encode()).hexdigest())
        n = max(1, round(len(orden) / 5)) if len(orden) >= 2 else 0
        elegidos.update(orden[:n])
    return elegidos


def _validos() -> list[dict]:
    return [f for f in almacen.leer('informes') if f.get('tipo') in TIPOS_INFORME and f.get('subtipo')]


def origenes_de_informes() -> dict[str, dict[str, int]]:
    """085:RF-25: cuántos informes de entrenamiento y de prueba trae cada origen; los del maestro no son del operador."""
    salida: dict[str, dict[str, int]] = {'entrenamiento': {}, 'prueba': {}}
    filas = _validos()
    prueba = _grupos_de_prueba(filas)
    for f in filas:
        parte = salida['prueba' if _grupo(f) in prueba else 'entrenamiento']
        origen = str(f.get('origen') or 'sin_origen')
        parte[origen] = parte.get(origen, 0) + 1
    return salida


def reales() -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    entrenar_, prueba = [], []
    filas = _validos()
    de_prueba = _grupos_de_prueba(filas)
    for f in filas:
        (prueba if _grupo(f) in de_prueba else entrenar_).append((f['texto'], f['tipo'], f['subtipo']))
    return entrenar_, prueba


def reales_de_entrenamiento_con_grupo() -> list[tuple[str, str, str, str]]:
    """026:RF-40: los de entrenamiento con su grupo, para validar con un grupo fuera sin tocar los de prueba."""
    filas = _validos()
    de_prueba = _grupos_de_prueba(filas)
    return [(f['texto'], f['tipo'], f['subtipo'], _grupo(f)) for f in filas if _grupo(f) not in de_prueba]


_cache: dict[str, tuple[str, Any]] = {}


def _arquitectura_de(carpeta: Path) -> str | None:
    ruta = Path(carpeta) / 'modelo.json'
    return json.loads(ruta.read_text(encoding='utf-8')).get('arquitectura') if ruta.is_file() else None


def cargar() -> Any:
    """El clasificador en uso, de la arquitectura que sea (026:RF-41); ``None`` si no hay ninguno."""
    version = version_promovida('informes')
    if version is None:
        return None
    if 'informes' in _cache and _cache['informes'][0] == version:
        return _cache['informes'][1]
    from . import clasificador_vectores as cv

    carpeta = raiz_modelos('informes') / version
    if _arquitectura_de(carpeta) == cv.ARQUITECTURA:
        modelo = cv.abrir(carpeta, version)
        _cache['informes'] = (version, modelo)
        return modelo
    meta, pesos = cargar_pesos('informes', version)
    cfg = Configuracion(**meta['cfg'])
    red = construir_red(len(meta['simbolos']) + 3, {'tipo': len(TIPOS_INFORME), 'subtipo': len(meta['subtipos'])},
                        cfg)
    red.load_state_dict(pesos)
    red.to(dispositivo_de_calculo()).eval()
    m = ClasificadorInformes(red, meta['simbolos'], meta['subtipos'], cfg, version)
    _cache['informes'] = (version, m)
    return m


def _sin_textos_de_prueba(datos: Sequence[tuple[str, str, str]], prueba: Sequence[tuple[str, str, str]]
                          ) -> tuple[list[tuple[str, str, str]], int]:
    """070:RF-65: un informe repetido en la prueba se acierta de memoria."""
    vistos = {' '.join(t.lower().split()) for t, _tp, _s in prueba}
    limpio = [f for f in datos if ' '.join(f[0].lower().split()) not in vistos]
    return limpio, len(datos) - len(limpio)


def _fallos_de_metricas(metricas: dict, actual: dict | None, minimo: float) -> list[str]:
    """026:RF-16: acertar el subtipo no compensa un tipo de informe incorrecto."""
    fallos=[]
    for clave in METRICAS_INFORME:
        valor=metricas.get(clave)
        valido=type(valor) in (int,float) and math.isfinite(valor) and 0<=valor<=1
        if not valido:
            fallos.append(f'{clave} ausente o inválido')                       # 047:RF-42
        elif valor<minimo:
            fallos.append(f'{clave} {valor:.3f} bajo {minimo}')
        if actual is not None:
            previo=actual.get(clave)
            comparable=type(previo) in (int,float) and math.isfinite(previo) and 0<=previo<=1
            if not comparable or not valido or valor<previo-1e-9:
                fallos.append(f'acierta menos que el clasificador en uso o falta comparación: {clave}')
    return fallos


def puerta_de_reales(metricas: dict, minimo: float) -> list[str]:
    """026:RF-35: los informes reales tienen su propia puerta; las plantillas no pueden taparlos.

    El 2026-11-11 un candidato pasó con 0,981 y 0,963 sobre 160 ejemplos, de los que 150 eran plantillas, y en los 10
    informes reales acertaba 0,7 el tipo y 0,6 el subtipo: se puso en uso.
    """
    return [f'reales: {f}' for f in _fallos_de_metricas(metricas, None, minimo)]


def entrenar_y_promover(*, cfg: Configuracion | None = None, minimo_subtipo: float = 0.9,
                        log: Callable[[str], None] = lambda _m: None) -> dict[str, Any]:
    """Entrena con sintéticos y reales; exige el umbral y no retroceder en ambos niveles."""
    cfg = cfg or Configuracion(epocas=12)
    ent, prueba_real = reales()
    subtipos = subtipos_del_perfil()
    subtipos += sorted({s for _t, _tp, s in ent + prueba_real} - set(subtipos))
    prueba = generar(subtipos, por_subtipo=25, semilla=SEMILLA_PRUEBA) + prueba_real
    datos, _quitados = _sin_textos_de_prueba(generar(subtipos, semilla=cfg.semilla) + ent * 5, prueba)
    candidato = entrenar(datos, subtipos, cfg, log)
    m = evaluar(candidato, prueba)
    actual = cargar()
    del_actual = evaluar(actual, prueba) if actual is not None and actual.subtipos == subtipos else None
    fallos = _fallos_de_metricas(m,del_actual,minimo_subtipo)
    fallos += puerta_de_reales(evaluar(candidato, prueba_real), minimo_subtipo) if prueba_real else [
        'sin informes reales en la prueba']                                                    # 026:RF-35
    version = guardar_pesos(candidato.red, {'metricas': m, 'cfg': asdict(candidato.cfg), 'simbolos': candidato.simbolos,
                                            'subtipos': subtipos, 'tipos': list(TIPOS_INFORME)}, 'informes')
    candidato.version = version
    if not fallos:
        promover(version, f"subtipo {m['acierto_subtipo']:.3f}", 'informes')
    log(f"Clasificador: candidato {version}: {'promovido' if not fallos else 'no promovido: ' + '; '.join(fallos)}")
    return {'version': version, 'promovido': not fallos, 'fallos': fallos, **m}


def guardar_candidato(modelo: Any, carpeta: Path) -> None:
    """Pesos, metadatos y predicciones de reapertura de un candidato, fuera de los modelos en uso."""
    from . import clasificador_vectores as cv

    if isinstance(modelo, cv.ClasificadorVectores):                                  # 026:RF-37
        cv.guardar(modelo, carpeta)
        return
    carpeta.mkdir(parents=True, exist_ok=False)
    modulo_torch().save({k: v.detach().cpu() for k, v in modelo.red.state_dict().items()}, carpeta / 'pesos.pt')
    (carpeta / 'modelo.json').write_text(json.dumps({
        'version': carpeta.name, 'cfg': asdict(modelo.cfg), 'simbolos': modelo.simbolos,
        'subtipos': modelo.subtipos, 'tipos': list(TIPOS_INFORME)}, ensure_ascii=False), encoding='utf-8')
    textos = ['estudio de refuerzo de red', 'factibilidad de una carga nueva']
    (carpeta / 'readback.json').write_text(json.dumps({
        'textos': textos, 'predicciones': [modelo.clasificar(t) for t in textos]}, ensure_ascii=False), encoding='utf-8')


def verificar_reapertura(carpeta: Path) -> dict[str, Any]:
    """El candidato reabierto en un proceso nuevo da lo mismo que al guardarlo."""
    carpeta = Path(carpeta)
    from . import clasificador_vectores as cv

    if _arquitectura_de(carpeta) == cv.ARQUITECTURA:                                   # 026:RF-39
        return cv.verificar_reapertura(carpeta)
    meta = json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))
    prueba = json.loads((carpeta / 'readback.json').read_text(encoding='utf-8'))
    cfg = Configuracion(**meta['cfg'])
    red = construir_red(len(meta['simbolos']) + 3, {'tipo': len(TIPOS_INFORME), 'subtipo': len(meta['subtipos'])}, cfg)
    red.load_state_dict(modulo_torch().load(carpeta / 'pesos.pt', weights_only=True, map_location='cpu'))
    red.to(dispositivo_de_calculo()).eval()
    modelo = ClasificadorInformes(red, meta['simbolos'], meta['subtipos'], cfg, meta.get('version', ''))
    obtenidas = [modelo.clasificar(t) for t in prueba['textos']]
    iguales = all(a['tipo'] == b['tipo'] and a['subtipo'] == b['subtipo']
                  and abs(a['confianza_subtipo'] - b['confianza_subtipo']) < 1e-6
                  for a, b in zip(obtenidas, prueba['predicciones'], strict=True))
    return {'ok': iguales, 'ejemplos': len(obtenidas), 'proceso_nuevo': True}


def entrenar_gobernado(registro, destino: Path, *, cfg: Configuracion | None = None, minimo_subtipo: float = 0.9,
                       log: Callable[[str], None] = lambda _m: None, reabrir=None,
                       arquitectura: str = 'transformer') -> dict[str, Any]:
    """El clasificador por el registro y la misma puesta en uso que las órdenes (067:RF-26, RF-27).

    Las mismas puertas que ``entrenar_y_promover``. La tarea decía que se reentrenaba y no se hacía; sin
    informes reales en la prueba solo mediría sus propias plantillas, y eso no es evidencia de nada.

    026:RF-39: ``arquitectura='vectores'`` entrena el de ``clasificador_vectores`` con las mismas puertas, la misma
    prueba y la misma reapertura; solo cambia cómo se entrena y se guarda.
    """
    from .modelos_en_uso import aplicar_decision

    if arquitectura not in ARQUITECTURAS:
        raise ValueError(f'arquitectura del clasificador desconocida: {arquitectura!r} (hay {sorted(ARQUITECTURAS)})')
    algoritmo = ARQUITECTURAS[arquitectura]
    ent, prueba_real = reales()
    if not prueba_real:
        motivo = (f'sin informes reales en la prueba ({len(ent)} para entrenar): el clasificador no se entrena '
                  'y sigue el que está en uso')
        log(f'Clasificador: {motivo}')
        c = registro.registrar_candidato(
            'clasificador', model_manifest={'algorithm': algoritmo, 'training_completed': False},
            dataset_manifest={'informes_reales': len(ent)}, metrics={},
            decision={'status': 'BLOQUEADO_POR_DATOS', 'gates': {'approved': False}, 'fallos': [motivo]},
            smoke_reload={'ok': False, 'motivo': 'no entrenado'})
        return {'entrenado': False, 'status': 'BLOQUEADO_POR_DATOS', 'motivo': motivo, 'candidato': c,
                **aplicar_decision('clasificador', c)}
    cfg = cfg or Configuracion(epocas=12)
    subtipos = subtipos_del_perfil()
    subtipos += sorted({s for _t, _tp, s in ent + prueba_real} - set(subtipos))
    prueba = generar(subtipos, por_subtipo=25, semilla=SEMILLA_PRUEBA) + prueba_real
    eleccion: dict[str, Any] | None = None
    if arquitectura == 'vectores':
        from . import clasificador_vectores as cv

        plantillas, quitados = _sin_textos_de_prueba(
            generar(subtipos, por_subtipo=cv.PLANTILLAS_POR_SUBTIPO, semilla=cv.SEMILLA_PLANTILLAS), prueba)
        vistos = {' '.join(t.lower().split()) for t, _tp, _s in prueba}
        todos = reales_de_entrenamiento_con_grupo()
        con_grupo = [f for f in todos if ' '.join(f[0].lower().split()) not in vistos]      # 070:RF-65
        quitados += len(todos) - len(con_grupo)
        candidato, eleccion = cv.entrenar(con_grupo, plantillas, subtipos, log=log)
        manifiesto = {'algorithm': algoritmo, 'arquitectura': cv.ARQUITECTURA, 'codificador': candidato.codificador,
                      'rasgos': cv.RASGOS, 'hiper': candidato.hiper}
    else:
        datos, quitados = _sin_textos_de_prueba(generar(subtipos, semilla=cfg.semilla) + ent * 5, prueba)
        candidato = entrenar(datos, subtipos, cfg, log)
        manifiesto = {'algorithm': algoritmo, 'cfg': asdict(cfg)}
    return _puerta_y_registro(registro, candidato, destino, subtipos=subtipos, prueba=prueba, prueba_real=prueba_real,
                              entrenamiento=len(ent), manifiesto=manifiesto, quitados=quitados, eleccion=eleccion,
                              minimo_subtipo=minimo_subtipo, log=log, reabrir=reabrir, arquitectura=arquitectura)


def _puerta_y_registro(registro, candidato: Any, destino: Path, *, subtipos: list[str], prueba: list, prueba_real: list,
                       entrenamiento: int, manifiesto: dict, quitados: int, eleccion: dict | None, minimo_subtipo: float,
                       log: Callable[[str], None], reabrir, arquitectura: str,
                       extra_dataset: dict | None = None) -> dict[str, Any]:
    """026:RF-16, RF-35, 067:RF-26: las puertas, la reapertura y el registro de un candidato del clasificador.

    113:RF-141: la misma para lo entrenado aquí y para lo que vuelve de Colab; antes vivía dentro de
    ``entrenar_gobernado`` y un candidato de Colab habría necesitado otra copia de las puertas."""
    from .modelos_en_uso import aplicar_decision

    m = evaluar(candidato, prueba)
    actual = cargar()
    del_actual = evaluar(actual, prueba) if actual is not None and actual.subtipos == subtipos else None
    fallos = _fallos_de_metricas(m,del_actual,minimo_subtipo)
    m_reales = evaluar(candidato, prueba_real)
    fallos += puerta_de_reales(m_reales, minimo_subtipo)                                       # 026:RF-35
    final = Path(destino) / 'clasificador'
    guardar_candidato(candidato, final)
    if reabrir is None:
        import sys

        from ..model_registry import reabrir_en_subproceso
        herramienta = raiz_programa() / 'tools/asistente_destilar.py'
        reabrir = lambda c: reabrir_en_subproceso([sys.executable, str(herramienta), 'verificar', '--familia',  # noqa: E731
                                                   'clasificador', '--modelo', str(c)])
    smoke = reabrir(final)
    if not smoke.get('ok'):
        fallos.append('falló la reapertura en un proceso nuevo')
    aprobado = not fallos
    c = registro.registrar_candidato(
        'clasificador', model_manifest={**manifiesto, 'subtipos': subtipos, 'training_completed': True},
        dataset_manifest={'informes_reales': entrenamiento + len(prueba_real), 'prueba_real': len(prueba_real),
                          'origenes': origenes_de_informes(),                                                     # 085:RF-25
                          'calidades': {'plantillas': 'silver_deterministic', 'informes': 'gold_generado_o_corregido'},   # 070:RF-66
                          'textos_de_prueba_quitados': quitados, **(extra_dataset or {})},
        metrics={'candidato': m, 'en_uso': del_actual, 'reales': m_reales,
                 **({'eleccion_grupo_fuera': eleccion} if eleccion is not None else {})},          # 026:RF-40
        decision={'status': 'PROMOVIDO' if aprobado else 'RECHAZADO', 'gates': {'approved': aprobado}, 'fallos': fallos},
        smoke_reload=smoke,
        artifacts=[p for p in (final / n for n in ('pesos.pt', 'pesos.npz', 'modelo.json', 'readback.json'))
                   if p.is_file()])
    uso = aplicar_decision('clasificador', c)
    log(f"Clasificador: {'en uso ' + str(uso['version']) if uso['promovido'] else 'no pasa: ' + uso['motivo']}")
    return {'entrenado': True, 'status': c['status'], 'candidato': c, 'fallos': fallos, 'arquitectura': arquitectura,
            'reales': m_reales, **({'eleccion_grupo_fuera': eleccion} if eleccion is not None else {}), **m, **uso}


# --- 113:RF-140 a RF-144: el clasificador de informes en Colab -----------------------------------------------------------
# Usuario, 2026-12-08: «sí, crea las familias que falten en Colab». El clasificador solo entrenaba aquí, con la GPU del
# equipo, y la vigilancia no podía recomendarlo para la H100. Sale lo que entrena (los informes de entrenamiento y las
# plantillas, con los nombres ocultos y el grupo con seudónimo); la prueba, que es la de siempre, se queda aquí.

#: 113:RF-140: el esquema de la carpeta que sale a Colab.
ESQUEMA_COLAB = 'csg-informes-colab-v1'
#: Lo que sale: informes de entrenamiento, plantillas y el manifiesto con sus huellas.
ARCHIVOS_COLAB = ('informes.jsonl', 'plantillas.jsonl')
MANIFIESTO_COLAB = 'manifiesto_informes.json'
#: 113:RF-142: lo que vuelve de Colab, junto al modelo: con qué datos entrenó y lo que eligió.
ARCHIVO_COLAB_CANDIDATO = 'colab_informes.json'


def _clave_texto(texto: str) -> str:
    return ' '.join(str(texto).lower().split())


def _huella_archivo(ruta: Path) -> str:
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()


def _local_de(datos: Path) -> Path:
    """La carpeta de este equipo junto a la exportación: los grupos reales que entrenaron, que no salen."""
    datos = Path(datos)
    return datos.with_name(datos.name + '.local.json')


def exportar_para_colab(destino: Path | str, *, sal: bytes, nombres: Sequence[str] = ()) -> dict[str, Any]:
    """113:RF-140: deja en ``destino`` (nueva) lo que entrena el clasificador en Colab; devuelve su manifiesto.

    Salen los informes de entrenamiento (los mismos de ``reales_de_entrenamiento_con_grupo``, sin los textos que
    coinciden con la prueba, 070:RF-65) y las plantillas de la arquitectura de vectores; cada texto pasa por
    ``sin_nombres`` con los nombres del espacio (072:RF-49) y cada grupo sale con un seudónimo de la sal del equipo.
    La prueba no sale (113:RF-6); los grupos reales que entrenaron quedan junto a la carpeta, en este equipo, para que la
    puerta no examine con un grupo que ya vio (RF-142).
    """
    import hmac

    from . import clasificador_vectores as cv
    from .corpus_redaccion import sin_nombres
    from ...dominio.util import publicar_duradero, write_json_atomic
    destino = Path(destino)
    if destino.exists():
        raise ValueError(f'{destino}: la carpeta para Colab debe ser nueva')
    ent, prueba_real = reales()
    if not prueba_real:
        raise ValueError(f'sin informes reales en la prueba ({len(ent)} para entrenar): la puerta local no tendría con '
                         'qué examinar lo que vuelva de Colab')
    subtipos = subtipos_del_perfil()
    subtipos += sorted({s for _t, _tp, s in ent + prueba_real} - set(subtipos))
    prueba = generar(subtipos, por_subtipo=25, semilla=SEMILLA_PRUEBA) + prueba_real
    plantillas, quitados = _sin_textos_de_prueba(
        generar(subtipos, por_subtipo=cv.PLANTILLAS_POR_SUBTIPO, semilla=cv.SEMILLA_PLANTILLAS), prueba)
    vistos = {_clave_texto(t) for t, _tp, _s in prueba}
    todos = reales_de_entrenamiento_con_grupo()
    con_grupo = [f for f in todos if _clave_texto(f[0]) not in vistos]
    quitados += len(todos) - len(con_grupo)
    nombres = [str(n) for n in nombres if str(n or '').strip()]

    def seudo(grupo: str) -> str:
        return 'G' + hmac.new(sal, f'informe:{grupo}'.encode('utf-8'), 'sha256').hexdigest()[:16]

    filas = {'informes.jsonl': [{'texto': sin_nombres(t, nombres), 'tipo': tp, 'subtipo': s, 'grupo': seudo(g)}
                                for t, tp, s, g in con_grupo],
             'plantillas.jsonl': [{'texto': sin_nombres(t, nombres), 'tipo': tp, 'subtipo': s}
                                  for t, tp, s in plantillas]}
    destino.mkdir(parents=True)
    huellas = {}
    for nombre in ARCHIVOS_COLAB:
        publicar_duradero(destino / nombre,
                          ''.join(json.dumps(f, ensure_ascii=False, sort_keys=True) + '\n' for f in filas[nombre]))
        huellas[nombre] = _huella_archivo(destino / nombre)
    manifiesto = {'schema': ESQUEMA_COLAB, 'arquitectura': cv.ARQUITECTURA, 'subtipos': subtipos,
                  'filas': {'informes': len(filas['informes.jsonl']), 'plantillas': len(filas['plantillas.jsonl'])},
                  'huellas': huellas, 'huella': hashlib.sha256(json.dumps(huellas, sort_keys=True).encode()).hexdigest(),
                  'textos_de_prueba_quitados': quitados, 'prueba_en_el_equipo': len(prueba_real),
                  'codificador': dict(zip(('nombre', 'revision'), cv.codificador_por_defecto(), strict=True))}
    write_json_atomic(destino / MANIFIESTO_COLAB, manifiesto)
    # No sale: el paquete se arma con la carpeta, y esto vive a su lado.
    write_json_atomic(_local_de(destino), {'huella': manifiesto['huella'],
                                           'grupos': sorted({g for *_r, g in con_grupo})})
    return manifiesto


def leer_para_colab(datos: Path | str) -> tuple[dict, list[tuple[str, str, str, str]], list[tuple[str, str, str]]]:
    """113:RF-141: el manifiesto, los informes ``(texto, tipo, subtipo, grupo)`` y las plantillas de una exportación,
    comprobadas por sus huellas: lo que se entrena en Colab es lo que salió de aquí, sin un byte de más."""
    datos = Path(datos)
    meta = json.loads((datos / MANIFIESTO_COLAB).read_text(encoding='utf-8'))
    if meta.get('schema') != ESQUEMA_COLAB:
        raise ValueError(f'{datos}: no es una exportación del clasificador de informes para Colab')
    for nombre in ARCHIVOS_COLAB:
        if _huella_archivo(datos / nombre) != (meta.get('huellas') or {}).get(nombre):
            raise ValueError(f'{nombre}: no coincide con la huella de su manifiesto')
    leer = lambda n: [json.loads(x) for x in (datos / n).read_text(encoding='utf-8').splitlines() if x.strip()]  # noqa: E731
    informes = [(f['texto'], f['tipo'], f['subtipo'], f['grupo']) for f in leer('informes.jsonl')]
    plantillas = [(f['texto'], f['tipo'], f['subtipo']) for f in leer('plantillas.jsonl')]
    return meta, informes, plantillas


def entrenar_para_colab(datos: Path | str, salida: Path | str, *, log: Callable[[str], None] = lambda _m: None,
                        vectorizador=None) -> dict[str, Any]:
    """113:RF-141: en Colab, entrena el clasificador de vectores con la exportación y lo deja en ``salida``.

    No examina ni registra: no tiene la prueba. Deja el modelo en ``salida/clasificador`` y, junto a él, con qué datos
    entrenó y lo que eligió con un grupo fuera (026:RF-40)."""
    from . import clasificador_vectores as cv
    from ...dominio.util import write_json_atomic
    meta, informes, plantillas = leer_para_colab(datos)
    if meta.get('arquitectura') != cv.ARQUITECTURA:
        raise ValueError(f"la exportación es de {meta.get('arquitectura')}, no de {cv.ARQUITECTURA}")
    salida = Path(salida)
    salida.mkdir(parents=True, exist_ok=True)
    candidato, eleccion = cv.entrenar(informes, plantillas, list(meta['subtipos']), vectorizador=vectorizador, log=log)
    cv.guardar(candidato, salida / 'clasificador')
    resumen = {'schema': ESQUEMA_COLAB, 'huella_datos': meta['huella'], 'arquitectura': cv.ARQUITECTURA,
               'subtipos': list(meta['subtipos']), 'eleccion_grupo_fuera': eleccion, 'hiper': candidato.hiper,
               'codificador': candidato.codificador, 'filas': meta['filas']}
    write_json_atomic(salida / ARCHIVO_COLAB_CANDIDATO, resumen)
    log(f"Clasificador en Colab: {meta['filas']['informes']} informes y {meta['filas']['plantillas']} plantillas.")
    return {'entrenado': True, **resumen}


def examinar_de_colab(candidato: Path | str, datos: Path | str, registro, destino: Path | str, *,
                      minimo_subtipo: float = 0.9, log: Callable[[str], None] = lambda _m: None,
                      reabrir=None) -> dict[str, Any]:
    """113:RF-142: la puerta local de un clasificador traído de Colab: las mismas puertas, reapertura y registro que
    uno entrenado aquí (``_puerta_y_registro``), con la prueba de este equipo.

    ``datos`` es la exportación que salió (se queda aquí al preparar el paquete): el candidato vale solo si entrenó con
    ella. De la prueba se apartan los informes de un grupo que entrenó en Colab: el reparto de 026:RF-33 sale del orden
    de las huellas y un informe nuevo puede mover un grupo de un lado al otro."""
    from . import clasificador_vectores as cv
    candidato, datos = Path(candidato), Path(datos)
    carpeta = candidato / 'clasificador' if (candidato / 'clasificador' / 'modelo.json').is_file() else candidato
    resumen = json.loads((carpeta.parent / ARCHIVO_COLAB_CANDIDATO).read_text(encoding='utf-8'))
    meta = json.loads((datos / MANIFIESTO_COLAB).read_text(encoding='utf-8'))
    if resumen.get('huella_datos') != meta.get('huella'):
        raise ValueError('el candidato no se entrenó con la exportación que salió de este equipo')
    local = json.loads(_local_de(datos).read_text(encoding='utf-8'))
    if local.get('huella') != meta.get('huella'):
        raise ValueError('los grupos de este equipo no son los de la exportación')
    entrenados = set(local.get('grupos') or ())
    filas = _validos()
    de_prueba = _grupos_de_prueba(filas)
    prueba_real = [(f['texto'], f['tipo'], f['subtipo']) for f in filas
                   if _grupo(f) in de_prueba and _grupo(f) not in entrenados]
    fugados = sum(1 for f in filas if _grupo(f) in de_prueba and _grupo(f) in entrenados)
    subtipos = list(meta['subtipos'])
    prueba = generar(subtipos, por_subtipo=25, semilla=SEMILLA_PRUEBA) + prueba_real
    if not prueba_real:
        raise ValueError('sin informes reales en la prueba de este equipo: el candidato de Colab no se examina')
    modelo = cv.abrir(carpeta, carpeta.parent.name)
    log(f'Clasificador de Colab: se examina con {len(prueba_real)} informes reales de prueba'
        + (f'; {fugados} apartados porque su grupo entrenó allí.' if fugados else '.'))
    manifiesto = {'algorithm': ARQUITECTURAS['vectores'], 'arquitectura': cv.ARQUITECTURA,
                  'codificador': modelo.codificador, 'rasgos': cv.RASGOS, 'hiper': modelo.hiper, 'entrenado_en': 'colab'}
    return _puerta_y_registro(registro, modelo, Path(destino), subtipos=subtipos, prueba=prueba,
                              prueba_real=prueba_real, entrenamiento=int(meta['filas']['informes']),
                              manifiesto=manifiesto, quitados=int(meta.get('textos_de_prueba_quitados') or 0),
                              eleccion=resumen.get('eleccion_grupo_fuera'), minimo_subtipo=minimo_subtipo, log=log,
                              reabrir=reabrir, arquitectura='vectores',
                              extra_dataset={'huella_colab': meta['huella'], 'prueba_apartada_por_grupo': fugados})


def texto_de_docx(ruta: Path) -> str:
    """El texto de un informe Word, para clasificarlo; vacío si falta python-docx."""
    try:
        import docx
    except ImportError:
        return ''
    return '\n'.join(p.text for p in docx.Document(str(ruta)).paragraphs if p.text.strip())
