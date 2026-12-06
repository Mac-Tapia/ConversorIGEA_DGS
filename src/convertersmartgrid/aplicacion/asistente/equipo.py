"""065: permisos del equipo vinculados al plan; un modelo nunca concede autoridad.

El operador autoriza una tarea concreta, sobre la fuente que vio al proponerla.
Los revisores producen dictámenes; las rutas y carriles existentes hacen el trabajo.
Este gobierno no acredita calidad del LLM ni aceptación eléctrica (027/047/061).
"""
from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import threading
import uuid
from typing import Any
from urllib.parse import urlsplit

from ...dominio.salidas_red import es_ruta_de_la_nube, lectura_de_la_nube
from . import almacen, lectura_proyecto
from .tareas import EFECTOS, TAREAS, TAREAS_107_112_NUBE, requiere_confirmacion
from ...dominio.util import cuenta, plural

ROLES_REVISION = ('fuentes', 'fisica', 'coste', 'riesgo')
#: Quién puede pedir una lectura del proyecto (077:RF-33): el rol lo fija el servidor, nunca el modelo.
ROLES_LECTURA = ('operador', *ROLES_REVISION, 'cliente_mcp')
_NATIVAS = frozenset({'leer_proyectos', 'flujo', 'verificar_caso_base', 'cargas_nuevas',
    'obras', 'estudios', 'transferencia', 'pide', 'gemelo_aprender', 'sistema_completo',
    'obras_escalera', 'optimizar_con_proyecto', 'informe_factibilidad', 'set_completo', 'alimentadores_completo',
    'calibrar', 'simular_calibracion', 'recalibrar', 'escanear', 'verificar_convergencia', 'carga_nueva_sola',
    'proyecto_entero', 'evaluar_carga_nueva'})
_CERROJO = threading.Lock()
_ACTIVOS: set[str] = set()


class PermisoDenegado(ValueError):
    """Una acción no pertenece al permiso concedido por el servidor."""


#: 026:RF-47: las tareas que escriben un entregable (informes, el PIDE, el expediente del PIT, la empresa modelo del VAD y
#: el Estudio VNR): antes de escribir, el equipo da su dictamen sobre lo que ya calcularon las corridas.
TAREAS_ENTREGABLE = frozenset({'informe_estudio', 'informe_factibilidad', 'pide', 'pit_expediente',
                               'vad_empresa_modelo', 'vnr_estudio'})
#: De menos a más grave; la del dictamen es la peor de sus cuatro roles.
DECISIONES_DICTAMEN = ('favorable', 'revisar', 'riesgo')
#: Palabras de una clave de coste en el resultado custodiado de una corrida.
_COSTE = ('costo', 'coste', 'capex', 'inversion', 'vnr_total', 'valor_nuevo')
#: Palabras de una clave que cuenta cargas o usuarios sin servicio o sin respaldo tras la corrida.
_SIN_SERVICIO = ('sin_servicio', 'sin_respaldo', 'carga_no_servida', 'energia_no_suministrada')


def _numeros(valor, ruta: str = ''):
    """Cada número del resultado custodiado con su clave, en profundidad."""
    if isinstance(valor, Mapping):
        for k, v in valor.items():
            yield from _numeros(v, f'{ruta}.{k}' if ruta else str(k))
    elif isinstance(valor, list):
        for v in valor:
            yield from _numeros(v, ruta)
    elif isinstance(valor, (int, float)) and not isinstance(valor, bool):
        yield ruta, float(valor)


def _leer_evidencia(registro: Mapping) -> tuple[dict | None, str]:
    """El documento custodiado de una corrida, solo si su huella es la registrada; si no, por qué."""
    try:
        with Path(registro['archivo']).open('rb') as archivo:
            crudo = archivo.read()
    except (OSError, KeyError, TypeError) as exc:
        return None, f'la evidencia {registro.get("archivo")} no se puede leer: {exc}'
    if hashlib.sha256(crudo).hexdigest() != registro.get('sha256'):
        return None, f'la evidencia {Path(str(registro["archivo"])).name} cambió después de custodiarse'
    try:
        documento = json.loads(crudo)
    except ValueError as exc:
        return None, f'la evidencia {Path(str(registro["archivo"])).name} no es JSON: {exc}'
    return (documento, '') if isinstance(documento, dict) else (None, 'la evidencia no es un objeto JSON')


def dictamen_del_equipo(tarea: str, evidencia: Mapping[str, Mapping], *, contexto: Mapping,
                        ilegible: str = '') -> dict | None:
    """026:RF-47: el dictamen de los cuatro revisores (fuentes, física, coste y riesgo) antes de escribir un entregable.

    Sale de lo que ya calcularon las corridas custodiadas del mismo proyecto y fuente (``evidencias_web``, 067:RF-1 a
    RF-5), nunca de un cálculo nuevo: solo lee sus documentos y compara las huellas de sus entregables. De cada clase de
    trabajo vale la corrida más reciente (la que la rehízo sustituye a la anterior). Sin corridas, cada rol dice
    «revisar» y por qué; un rol que ve riesgo hace que el dictamen sea «riesgo», y el asistente no escribe: lo enseña y
    pregunta. Ningún modelo interviene ni concede autoridad (065).
    """
    if tarea not in TAREAS_ENTREGABLE:
        return None
    hallazgos: dict[str, list[tuple[str, str, str]]] = {r: [] for r in ROLES_REVISION}
    vistos: set[str] = set()
    usadas: list[str] = []
    if ilegible:
        hallazgos['fuentes'].append(('riesgo', ilegible, ''))
    for ident, registro in evidencia.items():
        documento, problema = _leer_evidencia(registro)
        if documento is None:
            hallazgos['fuentes'].append(('riesgo', problema, ident))
            continue
        trabajo = documento.get('trabajo') or {}
        clase = str(trabajo.get('kind') or ident)
        if clase in vistos:                         # ya está la corrida más reciente de esta clase
            continue
        vistos.add(clase)
        usadas.append(ident)
        nombre = trabajo.get('title') or clase
        raiz = Path(str(registro['archivo'])).parents[2]
        for e in documento.get('entregables') or []:
            ruta = raiz / str(e.get('archivo'))
            if not ruta.is_file():
                hallazgos['fuentes'].append(('revisar', f'el entregable {e.get("archivo")} de «{nombre}» ya no está', ident))
                continue
            with ruta.open('rb') as f:
                if hashlib.file_digest(f, 'sha256').hexdigest() != e.get('sha256'):
                    hallazgos['fuentes'].append(
                        ('riesgo', f'el entregable {e.get("archivo")} de «{nombre}» cambió después de su corrida', ident))
        resultado = documento.get('resultado')
        res = resultado if isinstance(resultado, Mapping) else {}
        if (trabajo.get('status') == 'no_converge' or res.get('status') == 'no_converge' or res.get('converge') is False
                or res.get('convergencia') is False):
            hallazgos['fisica'].append(('riesgo', f'«{nombre}» no convergió: lo escrito no tendría física detrás', ident))
        for clave, valor in _numeros(resultado):
            hoja = clave.rsplit('.', 1)[-1].lower()
            if any(c in hoja for c in _COSTE) and (not math.isfinite(valor) or valor < 0):
                hallazgos['coste'].append(('riesgo', f'«{nombre}» da {clave} = {valor}, un coste imposible', ident))
            if any(c in hoja for c in _SIN_SERVICIO) and valor > 0:
                hallazgos['riesgo'].append(('riesgo', f'«{nombre}» deja {clave} = {valor:g}', ident))
        if trabajo.get('status') == 'parcial' or res.get('status') == 'parcial':
            hallazgos['riesgo'].append(('revisar', f'«{nombre}» terminó parcial: no cubre todo lo pedido', ident))
    sin_corridas = (f'ninguna corrida custodiada de {contexto.get("proyecto") or "(sin proyecto)"} con esta fuente '
                    'sostiene lo que se va a escribir')
    dictamenes = []
    for rol in ROLES_REVISION:
        propios = hallazgos[rol]
        if not usadas and not propios:
            propios = [('revisar', sin_corridas, '')]
        decision = max((d for d, _m, _i in propios), key=DECISIONES_DICTAMEN.index, default='favorable')
        motivos = [m for d, m, _i in propios if d == decision] or [
            f'las {cuenta(len(usadas), "corrida custodiada", "corridas custodiadas")} {plural(len(usadas), "no muestra", "no muestran")} nada en contra']
        dictamenes.append({'rol': rol, 'decision': decision, 'motivos': motivos,
                           'evidencia_ids': sorted({i for _d, _m, i in propios if i} or set(usadas))})
    decision = max((d['decision'] for d in dictamenes), key=DECISIONES_DICTAMEN.index)
    nombre_rol = {'fuentes': 'fuentes', 'fisica': 'física', 'coste': 'coste', 'riesgo': 'riesgo'}
    malos = [f"{nombre_rol[d['rol']]}: {m}" for d in dictamenes if d['decision'] == decision != 'favorable' for m in d['motivos']]
    resumen = ('Dictamen del equipo antes de escribir: ' + {'favorable': 'favorable', 'revisar': 'revisar',
               'riesgo': 'riesgo'}[decision] + ('; ' + '; '.join(malos) if malos else
               f'; {cuenta(len(usadas), "corrida custodiada", "corridas custodiadas")} {plural(len(usadas), "lo sostiene", "lo sostienen")}') + '.')
    pregunta = ('El equipo ve riesgo en lo que se va a escribir (' + '; '.join(malos) + '): no se escribe. '
                '¿Quiere rehacer antes esa corrida? Corríjala y repita la orden.') if decision == 'riesgo' else ''
    return {'tarea': tarea, 'decision': decision, 'dictamenes': dictamenes, 'evidencia_ids': sorted(usadas),
            'contexto': {'proyecto': contexto.get('proyecto'), 'fuente': contexto.get('fuente')},
            'resumen': resumen, 'pregunta': pregunta, 'de_lo_calculado': True, 'calculo_nuevo': False,
            'modelo_concede_autoridad': False, 'autoriza_ejecucion': False}


def _huella(dato: Any) -> str:
    return hashlib.sha256(json.dumps(dato, ensure_ascii=False, sort_keys=True,
                                    default=str, allow_nan=False).encode('utf-8')).hexdigest()


def _firma_plan(plan) -> str:
    return _huella({'id': plan.id, 'tarea': plan.tarea, 'datos': plan.datos,
                    'escribe': plan.escribe, 'modo': plan.modo})


def _contexto(ws, proyecto: str) -> dict:
    return {'espacio': ws.id, 'fuente': ws.loaded_source_fingerprint,
            'modo_fuente': ws.loaded_source_mode, 'proyecto': proyecto or None,
            'vinculo_proyecto_sha256': _huella((getattr(ws, 'pf_project_bindings', {}) or {}).get(proyecto))}


def inventario_equipo() -> dict:
    """Catálogo sin permisos implícitos: la disponibilidad no equivale a autorización.

    067:RF-40: el proyecto entero se confirma con una lista única, y aquí se dice. El inventario
    declaraba «confirmación obligatoria» por herramienta mientras un clic las confirmaba todas.
    """
    from .orquestador import ETAPAS_PROYECTO_ENTERO as ETAPAS      # 027:RF-72: hasta los módulos

    en_proyecto = {e.tarea for e in ETAPAS}
    return {'modelos_conceden_permisos': False, 'autonomia_habilitada': False,
        'roles': [{'rol': r, 'puede_ejecutar': r == 'operador',
                   'requiere_permiso_del_plan': True} for r in ('operador', *ROLES_REVISION)],
        'herramientas': [{'herramienta': t.nombre, 'funcion': t.funcion, 'modo': t.modo,
            'escribe': t.escribe, 'carril': 'powerfactory' if t.nombre in _NATIVAS else 'engine',
            'permiso_efectivo': False, 'rol_ejecutor': 'operador', 'efectos': list(EFECTOS[t.nombre]),
            'confirmacion_obligatoria': t.escribe or requiere_confirmacion(t.nombre),   # 086:RF-24
            'confirmacion_en_proyecto': 'lista_unica_mostrada' if t.nombre in en_proyecto else None}
            for t in TAREAS.values()],
        'proyecto_entero': {'confirmacion': 'lista_unica_mostrada', 'confirmacion_por_etapa': False,
            'etapas_escritura': [e.nombre for e in ETAPAS if TAREAS[e.tarea].escribe],
            'ruta_lista': 'POST /api/workspaces/{id}/agente/proyecto/lista'},
        'lectura_proyecto': {'escribe': False, 'roles': list(ROLES_LECTURA),      # 077:RF-35
            'herramientas': lectura_proyecto.catalogo(), 'max_por_pregunta_llm': lectura_proyecto.MAX_LECTURAS_LLM,
            'lista_blanca': {'carpetas': list(lectura_proyecto.CARPETAS_BLANCAS),
                             'ficheros': list(lectura_proyecto.FICHEROS_BLANCOS)},
            'lista_negra': {'segmentos': sorted(lectura_proyecto.SEGMENTOS_NEGROS),
                            'nombres': list(lectura_proyecto.NOMBRES_NEGROS),
                            'rutas': list(lectura_proyecto.RUTAS_NEGRAS)},
            # 077:RF-51 a RF-55: con LLM local se lee todo menos esto; estas listas valen con las dos políticas.
            'exclusion_siempre': {'secretos': list(lectura_proyecto.SECRETOS), 'sellados': list(lectura_proyecto.SELLADOS),
                                  'examen_humano': list(lectura_proyecto.EXAMEN_HUMANO)},
            'politica_por_defecto': 'restringida'},
        'concurrencia': {'por_espacio': 1, 'motor_nativo': 'carril powerfactory de JobManager',
                         'revision': 'secuencial; máximo dos rondas'},
        # 026:RF-47: antes de un entregable, el dictamen de lo ya calculado; con «riesgo» no se escribe.
        'dictamen_antes_de_entregable': {'tareas': sorted(TAREAS_ENTREGABLE), 'roles': list(ROLES_REVISION),
                                         'decisiones': list(DECISIONES_DICTAMEN), 'riesgo_bloquea': True,
                                         'de_lo_calculado': True, 'modelo_concede_autoridad': False}}


def _fila_accion(*, plan: str | None, herramienta: str, responsable: str, alcance: dict, entradas: Any,
                 archivos_entrada: dict, carril: str, decision: str, plan_sha256: str | None) -> dict:
    """Los campos comunes de un recibo de ``equipo_acciones``: el mismo contrato con plan o sin él (067:RF-41)."""
    return {'accion': uuid.uuid4().hex, 'plan': plan, 'herramienta': herramienta, 'responsable': responsable,
            'alcance': deepcopy(alcance), 'entradas': deepcopy(entradas), 'entrada_sha256': _huella(entradas),
            'archivos_entrada': dict(archivos_entrada), 'carril': carril,
            'revision': {'decision': decision, 'responsable': responsable if plan is None else 'operador',
                         'plan_sha256': plan_sha256},
            'aceptacion_cientifica': False, 'aceptacion_nativa': None}


def _resumen_salida(salida):
    if isinstance(salida, dict):
        return {k: v for k, v in salida.items() if
                isinstance(v, (str, int, float, bool, type(None))) or k == 'entregables'}
    return salida if isinstance(salida, (str, int, float, bool, type(None))) else None


@contextmanager
def recibo_directo(herramienta: str, *, responsable: str, decision: str, espacio: str | None = None,
                   entradas: dict | None = None, carril: str = 'engine'):
    """El recibo de una vía que escribe sin plan ni :class:`GobiernoEquipo` (067:RF-41).

    Reentrenar desde la web, el reentreno automático, poner un modelo en uso o volver al anterior y las mejoras no pasan
    por el plan, y hasta el 2026-11-14 no dejaban rastro en ``equipo_acciones``. Ahora dejan «iniciada» y «terminada» o
    «fallida», con los campos del gobierno, ``plan`` nulo y ``via: directa``. No valida, no confirma ni ocupa el espacio:
    la vía hace lo mismo que antes, y su error sale igual. ``decision`` dice quién la autorizó (el clic del operador, el
    registro, la decisión anotada del usuario o el reentreno automático por defecto, 071:RF-6).
    """
    base = {**_fila_accion(plan=None, herramienta=herramienta, responsable=responsable, alcance={'espacio': espacio},
                           entradas=entradas or {}, archivos_entrada={}, carril=carril, decision=decision,
                           plan_sha256=None), 'via': 'directa'}
    almacen.anotar('equipo_acciones', {**base, 'estado': 'iniciada'})
    evidencia: dict = {}
    try:
        yield evidencia
    except Exception as exc:
        almacen.anotar('equipo_acciones', {**base, 'estado': 'fallida', 'motivo': str(exc)})
        raise
    almacen.anotar('equipo_acciones', {**base, 'estado': 'terminada', 'salida_sha256': _huella(evidencia.get('salida')),
                                       'salida': _resumen_salida(evidencia.get('salida')),
                                       'alcance_final': deepcopy(base['alcance'])})


class LecturaGobernada:
    """Las lecturas del proyecto bajo el rol que fija el servidor (077:RF-33, RF-34).

    Solo lee: no pasa por el plan porque no hay nada que confirmar, pero sí por el rol y por la bitácora. El MCP la usa
    con un ``registrar`` a stderr, para que su «solo lectura» no escriba ni el registro.
    """

    def __init__(self, repo: Path, *, rol: str = 'operador', plan: str | None = None, espacio: str | None = None,
                 registrar=None, politica: lectura_proyecto.Politica = lectura_proyecto.RESTRINGIDA, aviso: str = ''):
        self.repo, self.rol, self.plan, self.espacio = Path(repo), rol, plan, espacio
        self.politica, self.aviso = politica, aviso
        self._registrar = registrar if registrar is not None else (lambda fila: almacen.anotar('equipo_acciones', fila))

    def ejecutar(self, herramienta: str, argumentos: dict) -> dict:
        """La lectura, o la excepción que dice por qué no; las dos quedan anotadas, nunca el contenido leído."""
        base = {'accion': uuid.uuid4().hex, 'plan': self.plan, 'herramienta': str(herramienta), 'responsable': self.rol,
                'alcance': {'espacio': self.espacio}, 'entradas': deepcopy(argumentos), 'carril': 'lectura',
                'aceptacion_cientifica': False, 'aceptacion_nativa': None}
        if self.rol not in ROLES_LECTURA:
            self._registrar({**base, 'estado': 'lectura_rechazada', 'motivo': 'rol sin permiso de lectura'})
            raise PermisoDenegado(f'el rol {self.rol!r} no tiene permiso de lectura')
        try:
            salida = lectura_proyecto.ejecutar(self.repo, herramienta, argumentos, self.politica)
        except ValueError as exc:                                       # ruta o argumentos rechazados
            self._registrar({**base, 'estado': 'lectura_rechazada', 'motivo': str(exc)})
            raise
        self._registrar({**base, 'estado': 'lectura_proyecto', 'salida_sha256': _huella(salida)})
        return salida


class GobiernoEquipo:
    """Permiso interno del servidor, no construible desde texto libre del LLM.

    Debe crearse al guardar el plan y confirmarse desde la ruta autorizada. La
    exclusión protege acciones del asistente en este proceso; el único acceso
    nativo continúa serializado por JobManager y pf_arnes, también entre procesos.
    """

    @classmethod
    def desde_plan(cls, ws, plan, *, rol: str = 'operador', extras: dict | None = None):
        instancia = cls()
        instancia.ws = ws
        instancia.plan_id = plan.id
        instancia.tarea = plan.tarea
        instancia.datos = deepcopy(plan.datos)
        instancia.extras = deepcopy(extras or {})
        instancia.rol = rol
        instancia.firma = _firma_plan(plan)
        instancia.alcance = _contexto(ws, instancia.datos.get('proyecto', ''))
        instancia.archivos_entrada = {}
        ruta = instancia.datos.get('ruta')
        if ruta and Path(ruta).is_file():
            with Path(ruta).open('rb') as archivo:
                instancia.archivos_entrada[str(Path(ruta).resolve())] = hashlib.file_digest(archivo, 'sha256').hexdigest()
        # 043:RF-18: lo que se pidió y cómo se entendió, para la traza de la orden; no entra en la firma ni en el permiso.
        instancia.orden = {'texto': plan.texto, 'interpretado_por': plan.interpretado_por,
                           'confianza': float(plan.confianza), 'modo': plan.modo}
        instancia.confirmado = False
        instancia.listo = plan.listo
        instancia.lectura = (plan.tarea in TAREAS and not TAREAS[plan.tarea].escribe
                             and not requiere_confirmacion(plan.tarea))          # 086:RF-24
        instancia._activa = False
        instancia.dictamen = None
        return instancia

    def dictaminar(self, evidencia: Mapping[str, Mapping], contexto: Mapping, *, ilegible: str = '') -> dict | None:
        """026:RF-47: el dictamen del equipo sobre el entregable de este plan, sellado con él."""
        self.dictamen = dictamen_del_equipo(self.tarea, evidencia, contexto=contexto, ilegible=ilegible)
        return self.dictamen

    def sello(self) -> dict:
        """Lo que se selló al proponer el plan, para guardarlo con él (067:RF-12)."""
        return {'firma': self.firma, 'alcance': deepcopy(self.alcance), 'rol': self.rol,
                'archivos_entrada': dict(self.archivos_entrada), 'dictamen': deepcopy(self.dictamen)}

    @classmethod
    def restaurar(cls, ws, plan, *, extras: dict | None, sello: dict):
        """El permiso de un plan guardado tras un reinicio: el contexto es el sellado al proponerlo,
        no el de ahora, y nunca vuelve confirmado (067:RF-13 a RF-16). Lo que había confirmado el
        operador se perdió con el proceso; ejecutarlo sin preguntar reanudaría una escritura sola."""
        instancia = cls.desde_plan(ws, plan, rol=sello.get('rol', 'operador'), extras=extras)
        if instancia.firma != sello.get('firma'):
            raise PermisoDenegado('el plan guardado no coincide con su firma; proponga otro plan')
        instancia.alcance = deepcopy(sello['alcance'])
        instancia.archivos_entrada = dict(sello.get('archivos_entrada') or {})
        instancia.dictamen = deepcopy(sello.get('dictamen'))                    # 026:RF-47
        return instancia

    def confirmar(self, plan) -> None:
        """Sella la confirmación del operador para el plan mostrado, sin ampliar su rol."""
        if _firma_plan(plan) != self.firma:
            raise PermisoDenegado('el plan cambió: vuelva a proponerlo y confirmarlo')
        self._validar_contexto()
        self.confirmado = True

    def _validar_contexto(self) -> None:
        if _contexto(self.ws, self.datos.get('proyecto', '')) != self.alcance:
            raise PermisoDenegado('cambió el contexto de fuente o espacio; proponga otro plan')
        for ruta, esperado in self.archivos_entrada.items():
            try:
                with Path(ruta).open('rb') as archivo:
                    actual = hashlib.file_digest(archivo, 'sha256').hexdigest()
            except OSError as exc:
                raise PermisoDenegado('archivo de entrada ya no disponible') from exc
            if actual != esperado:
                raise PermisoDenegado('archivo de entrada alterado; proponga otro plan')

    def _validar(self) -> None:
        self._validar_contexto()
        if self.rol != 'operador':
            raise PermisoDenegado(f'el rol {self.rol!r} no tiene permiso de ejecución')
        if self.tarea not in TAREAS:
            raise PermisoDenegado('herramienta desconocida o fuera de la lista permitida')
        if not self.listo:
            raise PermisoDenegado('el plan está incompleto')
        if not self.lectura and not self.confirmado:
            raise PermisoDenegado('la escritura requiere confirmación del operador')
        if (self.dictamen or {}).get('decision') == 'riesgo':
            # 026:RF-47: con «riesgo» el asistente no escribe, aunque el operador haya confirmado: lo enseña y pregunta.
            raise PermisoDenegado(self.dictamen['pregunta'])

    def publico(self) -> dict:
        """Permiso y límites del plan; nunca incorpora pesos ni datos empresariales."""
        try:
            self._validar()
            efectivo, motivo = True, ''
        except PermisoDenegado as exc:
            efectivo, motivo = False, str(exc)
        return {'plan': self.plan_id, 'responsable': self.rol, 'herramienta': self.tarea,
                'alcance': deepcopy(self.alcance), 'confirmada': self.confirmado,
                'permiso_efectivo': efectivo, 'motivo': motivo,
                'revision': 'confirmacion_operador; no es aceptación científica',
                'carril': 'powerfactory' if self.tarea in _NATIVAS else 'engine',
                'limite_concurrente_espacio': 1, 'autonomia_habilitada': False,
                'dictamen': deepcopy(self.dictamen)}

    @contextmanager
    def accion(self, *, cancelado=lambda: False):
        """Admisión y bitácora antes de ejecutar; el recurso siempre se libera."""
        base = _fila_accion(plan=self.plan_id, herramienta=self.tarea, responsable=self.rol, alcance=self.alcance,
                            entradas=self.datos, archivos_entrada=self.archivos_entrada,
                            carril='powerfactory' if self.tarea in _NATIVAS else 'engine',
                            decision='confirmada_operador' if self.confirmado else 'lectura_permitida',
                            plan_sha256=self.firma)
        try:
            self._validar()
            if cancelado():
                raise PermisoDenegado('acción cancelada antes de iniciar')
            with _CERROJO:
                if self.alcance['espacio'] in _ACTIVOS:
                    raise PermisoDenegado('límite de concurrencia del espacio alcanzado')
                _ACTIVOS.add(self.alcance['espacio'])
        except PermisoDenegado as exc:
            almacen.anotar('equipo_acciones', {**base, 'estado': 'rechazada', 'motivo': str(exc)})
            raise
        try:
            almacen.anotar('equipo_acciones', {**base, 'estado': 'iniciada'})
            self._registro = base
            self._activa = True
            self._solicitud = None
            self._trabajos = set()
            resultado = {}
            yield resultado
            almacen.anotar('equipo_acciones', {**base, 'estado': 'cancelada' if cancelado() else 'terminada',
                'salida_sha256': _huella(resultado.get('salida')),
                'salida': self._resumen(resultado.get('salida')), 'alcance_final': deepcopy(self.alcance)})
        except Exception as exc:
            almacen.anotar('equipo_acciones', {**base, 'estado': 'fallida', 'motivo': str(exc)})
            raise
        finally:
            self._activa = False
            with _CERROJO:
                _ACTIVOS.discard(self.alcance['espacio'])

    def validar_pasos(self, lista) -> None:
        """Compara el plan generado por el servidor, incluidas rutas y cuerpos dinámicos."""
        from .ejecutor import pasos
        esperados = pasos(self.tarea, self.datos, self.extras)
        if len(lista) != len(esperados):
            raise PermisoDenegado('lista de pasos distinta del plan autorizado')
        self._esperados = esperados

    def validar_cliente(self, cliente) -> None:
        if cliente.espacio != self.alcance['espacio']:
            raise PermisoDenegado('el cliente apunta a otro espacio')
        url = urlsplit(cliente.base)
        prueba_local = (url.hostname == 'testserver' and
                        type(cliente.http).__module__ == 'starlette.testclient')
        if cliente.base and (url.scheme not in ('http', 'https') or
                (url.hostname not in ('127.0.0.1', '::1', 'localhost') and not prueba_local)
                or url.username or url.password or url.query or url.fragment or url.path not in ('', '/')):
            raise PermisoDenegado('la API del asistente debe ser local y sin redirecciones externas')

    def autorizar_peticion(self, metodo: str, ruta: str, parametros: dict) -> None:
        """También la frontera HTTP exige permiso: no basta saltarse el bucle de pasos."""
        # 109:RF-15: el asistente nunca conecta, importa, publica ni comparte en la nube, ni con un plan confirmado. En sus
        # tareas de la nube y el correo solo lee y pide la previa; la acción es el clic del operador (070:RF-81).
        if es_ruta_de_la_nube(ruta) and not (self.tarea in TAREAS_107_112_NUBE and lectura_de_la_nube(metodo, ruta)):
            raise PermisoDenegado('la nube solo la maneja el operador desde la web')
        if self.rol != 'operador' or self.tarea not in TAREAS or not self.listo:
            raise PermisoDenegado('el rol o la herramienta no tienen permiso HTTP')
        if not self.lectura and not self.confirmado:
            raise PermisoDenegado('la escritura requiere confirmación del operador')
        if self._activa:
            solicitud = getattr(self, '_solicitud', None)
            cuerpo = parametros.get('json', parametros.get('data', {}))
            if solicitud and solicitud == (metodo, ruta, _huella(cuerpo), _huella(parametros.get('files'))):
                self._solicitud = None
                return
            for trabajo in self._trabajos:
                if (metodo, ruta) in (('GET', f'/api/jobs/{trabajo}'),
                                     ('POST', f'/api/jobs/{trabajo}/cancel')):
                    return
            raise PermisoDenegado('petición fuera del paso autorizado')
        self._validar()
        if metodo == 'GET' and (ruta in ('', '/obras') or ruta.startswith(('/demanda/sistema?project=', '/demanda/ajuste/ultimo?project='))):
            return
        raise PermisoDenegado('la petición requiere un paso activo del plan autorizado')

    def registrar_respuesta_http(self, respuesta) -> None:
        if isinstance(respuesta, dict) and respuesta.get('id') and respuesta.get('status'):
            if respuesta.get('workspace_id', self.alcance['espacio']) != self.alcance['espacio']:
                raise PermisoDenegado('la API devolvió un trabajo de otro espacio')
            self._trabajos.add(str(respuesta['id']))

    def validar_paso(self, indice: int, paso, resultados: list) -> None:
        self._validar_contexto()
        esperado = self._esperados[indice]
        def valor(c):
            return c(resultados) if callable(c) else c
        if (paso.metodo != esperado.metodo or valor(paso.ruta) != valor(esperado.ruta)
                or valor(paso.cuerpo) != valor(esperado.cuerpo)
                or paso.espera != esperado.espera or bool(paso.archivos) != bool(esperado.archivos)):
            raise PermisoDenegado('paso fuera de la ruta, método o entradas autorizados')
        if paso.archivos and _huella(paso.archivos(resultados)) != _huella(esperado.archivos(resultados)):
            raise PermisoDenegado('archivos del paso distintos del plan autorizado')
        almacen.anotar('equipo_acciones', {**self._registro, 'estado': 'paso_autorizado',
            'paso': indice + 1, 'nombre': paso.nombre, 'metodo': paso.metodo, 'ruta': valor(paso.ruta),
            'entrada_paso_sha256': _huella(valor(paso.cuerpo))})
        self._solicitud = (paso.metodo, valor(paso.ruta),
            _huella(valor(paso.cuerpo) or {}),
            _huella(esperado.archivos(resultados) if esperado.archivos else None))

    @staticmethod
    def _resumen(salida):
        return _resumen_salida(salida)

    def registrar_salida_paso(self, indice: int, salida) -> None:
        almacen.anotar('equipo_acciones', {**self._registro, 'estado': 'paso_terminado',
            'paso': indice + 1, 'salida_paso_sha256': _huella(salida), 'salida': self._resumen(salida)})

    def despues_paso(self, paso) -> None:
        # Cargar es la única transición prevista de fuente no cargada a cargada.
        # Una fuente ya vinculada nunca se puede sustituir desde el mismo permiso.
        if paso.ruta == '/load' and self.alcance['fuente'] is None:
            self.alcance = _contexto(self.ws, self.datos.get('proyecto', ''))

    def ejecutar_proceso(self, funcion, *, cancelado=lambda: False):
        """Aplica el mismo gobierno a las herramientas de proceso existentes."""
        if self.tarea not in TAREAS or TAREAS[self.tarea].modo != 'proceso':
            raise PermisoDenegado('la herramienta no pertenece al modo proceso')
        with self.accion(cancelado=cancelado) as evidencia:
            resultado = funcion()
            if isinstance(resultado, dict) and resultado.get('codigo', 0) != 0:
                raise RuntimeError(f"la herramienta terminó con código {resultado['codigo']}")
            evidencia['salida'] = resultado
            return resultado
