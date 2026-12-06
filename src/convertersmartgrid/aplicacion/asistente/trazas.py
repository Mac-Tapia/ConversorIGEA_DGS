"""La traza de cada orden que ejecuta el asistente (043:RF-18 a RF-24; 070:RF-95 y RF-96).

Hasta ahora lo que hacía una orden quedaba repartido: la confirmación en ``decisiones.jsonl``, cada paso autorizado en
``equipo_acciones.jsonl`` (solo con huellas), el error en ``reintentos.jsonl`` y el avance en el Registro del trabajo. No
había un sitio donde leer, de una orden, qué se entendió y con qué confianza, qué pasos se dieron, cuánto tardó cada uno,
qué trabajo de la web lanzó y cómo terminó. Sin eso, el harness no podía medir la tasa de éxito por tipo de orden ni ver
qué fallo se repite (auditoría del 05-12, R1 y R3: ``grep id_llamada`` daba 0).

Cada orden deja un JSON, con su identificador de llamada y el de su padre (la etapa dentro del proyecto entero), escrito
de forma atómica al empezar y al terminar, también si se cancela o falla. No guarda credenciales, ni rutas, ni el
contenido de los ficheros subidos, ni los datos personales del formulario: lo que pide 077 para lo que lee el asistente
vale también para lo que escribe. La retención es la de la 062: la revisión diaria retira las de más de siete días.
"""
from __future__ import annotations

import contextvars
import hashlib
import json
import re
import time
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from ...dominio.privacidad import CORREO, RUTA_POSIX, RUTA_WINDOWS
from ...dominio.util import publicar_duradero

ESQUEMA = 'convertersmartgrid-traza-asistente-v1'
#: La carpeta de las trazas dentro de cada espacio; la revisión diaria de la 062 la recorre (043:RF-24).
CARPETA = 'asistente_trazas'
#: 043:RF-20: claves cuyo valor nunca se guarda: credenciales y datos personales del solicitante o del destinatario.
_CLAVE_SECRETA = re.compile(r'token|passw|contrase|secret|credencial|api[_-]?key|authori[sz]ation|cookie|bearer|'
                            r'header|clave_acceso|refresh|firma_oauth', re.IGNORECASE)
_CLAVE_PERSONAL = re.compile(r'^(solicitante|nombre_solicitante|representante|dni|ruc|telefono|celular|correo|email|'
                             r'para|cc|direccion|domicilio)$', re.IGNORECASE)
#: 043:RF-20: claves cuyo valor es un fichero o una carpeta: se guarda que había uno, no dónde está.
_CLAVE_DE_RUTA = re.compile(r'^(ruta\w*|capex|libro\w*|proyeccion|alternativas|documentos|ficheros|archivo\w*|'
                            r'carpeta\w*|generador|path|file|informe)$', re.IGNORECASE)
_MAX_TEXTO = 500
_MAX_LISTA = 50
_MAX_PROFUNDIDAD = 6
#: 070:RF-96: cuántas trazas seguidas de la misma orden con el mismo error son un bucle sin progreso, y en qué ventana.
REPETICIONES_BUCLE = 3
VENTANA_BUCLE_S = 3600.0
#: Cuántas trazas recientes se leen para buscar el bucle: una orden repetida está entre las últimas.
_RECIENTES = 200

#: El identificador de la traza en curso en este hilo: el de la etapa es el padre de la orden que la ejecuta (043:RF-19).
_ACTIVA: contextvars.ContextVar[str | None] = contextvars.ContextVar('traza_asistente_activa', default=None)


def ahora_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec='milliseconds')


#: Lo que queda de una ruta de Windows tras un espacio (la carpeta de un usuario con nombre y apellido): ``RUTA_WINDOWS`` para en el espacio
#: y el resto de la ruta, con el nombre del fichero, pasaba entero a la traza.
_RESTO_DE_RUTA = re.compile(r'[^\s"\'<>|«»]*\\[^\s"\'<>|«»]*')


def _texto(valor: str) -> str:
    salida = RUTA_WINDOWS.sub('<ruta>', valor)
    salida = RUTA_POSIX.sub('<ruta>', salida)
    salida = _RESTO_DE_RUTA.sub('<ruta>', salida)
    salida = CORREO.sub('<correo>', salida)
    return salida if len(salida) <= _MAX_TEXTO else salida[:_MAX_TEXTO] + '…'


def sanear(valor: Any, *, profundidad: int = 0) -> Any:
    """043:RF-20: el valor sin credenciales, rutas, correos ni datos personales, acotado en tamaño."""
    if profundidad > _MAX_PROFUNDIDAD:
        return '<…>'
    if isinstance(valor, Mapping):
        salida = {}
        for k, v in valor.items():
            clave = str(k)
            if _CLAVE_SECRETA.search(clave) or _CLAVE_PERSONAL.match(clave):
                salida[clave] = '<oculto>'
            elif _CLAVE_DE_RUTA.match(clave) and v not in (None, '', [], {}):
                salida[clave] = ['<ruta>'] * min(len(v), _MAX_LISTA) if isinstance(v, (list, tuple)) else '<ruta>'
            else:
                salida[clave] = sanear(v, profundidad=profundidad + 1)
        return salida
    if isinstance(valor, (list, tuple, set, frozenset)):
        lista = list(valor)
        salida = [sanear(v, profundidad=profundidad + 1) for v in lista[:_MAX_LISTA]]
        return salida + [f'<{len(lista) - _MAX_LISTA} más>'] if len(lista) > _MAX_LISTA else salida
    if isinstance(valor, str):
        return _texto(valor)
    if isinstance(valor, (bytes, bytearray)):
        return f'<{len(valor)} bytes>'
    if valor is None or isinstance(valor, (bool, int)):
        return valor
    if isinstance(valor, float):
        return valor if valor == valor and abs(valor) != float('inf') else str(valor)
    if isinstance(valor, Path):
        return '<ruta>'
    return f'<{type(valor).__name__}>'


def resumen(valor: Any) -> Any:
    """Lo que se guarda del resultado de una herramienta: lo pequeño y saneado, no las curvas ni las tablas."""
    if isinstance(valor, Mapping):
        pequeno = {k: v for k, v in valor.items() if isinstance(v, (str, int, float, bool, type(None)))}
        return sanear(pequeno)
    if isinstance(valor, list):
        return {'elementos': len(valor)}
    return sanear(valor) if isinstance(valor, (str, int, float, bool, type(None))) else f'<{type(valor).__name__}>'


def _canonico(valor: Any) -> str:
    return json.dumps(valor, ensure_ascii=False, sort_keys=True, default=str)


def huella_orden(espacio: str, tarea: str | None, datos: Any) -> str:
    """070:RF-96: la misma orden es la misma tarea con los mismos datos en el mismo espacio, la proponga quien la proponga.

    Va con los datos sin sanear: dos libros distintos en la misma carpeta no son la misma orden. Solo se guarda la huella.
    """
    return hashlib.sha256(_canonico({'espacio': espacio, 'tarea': tarea, 'datos': datos}).encode()).hexdigest()


_NUMEROS = re.compile(r'\d+')
_HEX = re.compile(r'\b[0-9a-f]{8,}\b', re.IGNORECASE)


def firma_error(error: str) -> str:
    """043:RF-22: el error sin cifras ni identificadores, para contar el mismo fallo aunque cambie el trabajo o la hora."""
    return _NUMEROS.sub('#', _HEX.sub('<id>', _texto(str(error))))[:300]


def _sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open('rb') as f:
        for bloque in iter(lambda: f.read(1 << 20), b''):
            h.update(bloque)
    return h.hexdigest()


def comprobar_artefactos(nombres: list[str], carpetas: list[Path]) -> list[dict[str, Any]]:
    """043:RF-21: cada entregable de la respuesta, comprobado en disco con su huella; si no está, se dice.

    Se guarda solo su nombre, nunca su ruta: el entregable se busca tal cual y, si es relativo, en las carpetas de salida.
    """
    salida = []
    for nombre in nombres:
        ruta = Path(str(nombre))
        candidatas = [ruta] if ruta.is_absolute() else [Path(c) / ruta for c in carpetas]
        hallada = next((c for c in candidatas if c.is_file()), None)
        fila: dict[str, Any] = {'nombre': ruta.name}
        if hallada is None:
            fila.update(comprobado=False, motivo='no está en disco')
        else:
            try:
                fila.update(comprobado=True, sha256=_sha256(hallada), bytes=hallada.stat().st_size)
            except OSError as exc:
                fila.update(comprobado=False, motivo=f'no se puede leer ({type(exc).__name__})')
        salida.append(fila)
    return salida


class RegistroTrazas:
    """Las trazas de un espacio, un JSON por orden en ``<espacio>/asistente_trazas`` (043:RF-18, RF-23)."""

    def __init__(self, carpeta: Path | str):
        self.carpeta = Path(carpeta)

    @classmethod
    def del_espacio(cls, espacio: str, raiz: Path | str | None = None) -> RegistroTrazas:
        """Las del espacio ``espacio`` bajo la raíz de los espacios de la web (la de ``ws.root``)."""
        if raiz is None:
            from ...dominio.runtime_paths import raiz_datos_web

            raiz = raiz_datos_web()
        return cls(Path(raiz) / str(espacio) / CARPETA)

    def escribir(self, traza: Mapping[str, Any]) -> Path:
        """043:RF-23: atómica; una traza a medias nunca sustituye a la anterior."""
        ruta = self.carpeta / f"{traza['id_llamada']}.json"
        publicar_duradero(ruta, json.dumps(traza, ensure_ascii=False, indent=1, default=str))
        return ruta

    def leer(self, *, recientes: int | None = None) -> list[dict[str, Any]]:
        """Las trazas, de la más antigua a la más reciente; la que no se puede leer se salta."""
        if not self.carpeta.is_dir():
            return []
        rutas = []
        for ruta in self.carpeta.glob('*.json'):
            try:
                rutas.append((ruta.stat().st_mtime, ruta))
            except OSError:                         # la retiró la revisión diaria mientras se leía
                continue
        rutas.sort()
        if recientes:
            rutas = rutas[-recientes:]
        salida = []
        for _m, ruta in rutas:
            try:
                dato = json.loads(ruta.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if isinstance(dato, dict) and dato.get('schema') == ESQUEMA:
                salida.append(dato)
        # Por cuándo empezó cada orden, no por cuándo se escribió su fichero por última vez.
        return sorted(salida, key=lambda t: (float(t.get('inicio_epoch') or 0), str(t.get('id_llamada'))))

    def bucle_sin_progreso(self, huella: str, *, instante: float | None = None) -> dict[str, Any] | None:
        """070:RF-96: las últimas ``REPETICIONES_BUCLE`` trazas de esta orden, si todas fallaron con el mismo error dentro
        de la ventana; ``None`` si hubo algún progreso (otro error, un éxito, una cancelación) o no son tantas."""
        instante = time.time() if instante is None else instante
        # Un rechazo por bucle no es otro intento: si contara, el siguiente rechazo dejaría pasar la orden otra vez.
        mismas = [t for t in self.leer(recientes=_RECIENTES) if t.get('huella_orden') == huella
                  and t.get('estado') not in ('en_curso', 'bucle_sin_progreso')
                  and instante - float(t.get('inicio_epoch') or 0) <= VENTANA_BUCLE_S]
        ultimas = mismas[-REPETICIONES_BUCLE:]
        if len(ultimas) < REPETICIONES_BUCLE or any(t.get('estado') != 'error' for t in ultimas):
            return None
        firmas = {t.get('firma_error') for t in ultimas}
        if len(firmas) != 1:
            return None
        return {'veces': len(ultimas), 'firma_error': firmas.pop(), 'error': ultimas[-1].get('error'),
                'trazas': [t['id_llamada'] for t in ultimas]}


class Traza:
    """La traza de una orden mientras se ejecuta; ``registro`` puede llegar después (la del proyecto entero)."""

    def __init__(self, registro: RegistroTrazas | None, *, espacio: str, tipo: str, orden: Mapping[str, Any],
                 datos: Any, pasos: list[str], padre: str | None = None):
        self.registro = registro
        self._t0 = time.monotonic()
        tarea = orden.get('tarea')
        self.dato: dict[str, Any] = {
            'schema': ESQUEMA, 'id_llamada': uuid.uuid4().hex, 'padre': padre, 'tipo': tipo, 'espacio': espacio,
            'inicio': ahora_iso(), 'inicio_epoch': time.time(), 'fin': None, 'duracion_s': None, 'estado': 'en_curso',
            # 043:RF-18: la orden, lo entendido y con qué confianza, y el plan.
            'orden': {'texto': _texto(str(orden.get('texto') or '')), 'plan_id': orden.get('plan_id')},
            'intencion': {'tarea': tarea, 'confianza': orden.get('confianza'),
                          'interpretado_por': orden.get('interpretado_por') or '', 'modo': orden.get('modo') or ''},
            'plan': {'pasos': list(pasos), 'datos': sanear(datos),
                     'huella_datos': hashlib.sha256(_canonico(datos).encode()).hexdigest()},
            'huella_orden': huella_orden(espacio, tarea, datos),
            'herramientas': [], 'trabajos': [], 'respuesta': None, 'error': None, 'firma_error': None,
            'artefactos': [],
        }

    @property
    def id(self) -> str:
        return self.dato['id_llamada']

    def guardar(self) -> None:
        if self.registro is None:
            return
        try:
            self.registro.escribir(self.dato)
        except OSError:
            # La traza observa la orden: un disco lleno no puede tumbar la ejecución que está trazando.
            pass

    def herramienta(self, entrada: dict[str, Any]) -> dict[str, Any]:
        entrada = {'n': len(self.dato['herramientas']) + 1, **entrada}
        self.dato['herramientas'].append(entrada)
        return entrada

    def trabajo(self, paso: str, fin: Mapping[str, Any]) -> None:
        self.dato['trabajos'].append({'paso': paso, 'id': fin.get('id'), 'estado': fin.get('status'),
                                      'error': _texto(str(fin['error'])) if fin.get('error') else None})

    def cerrar(self, estado: str, *, respuesta: Any = None, error: BaseException | str | None = None,
               artefactos: list[dict[str, Any]] | None = None) -> None:
        """043:RF-19: se cierra siempre, también con la orden cancelada o fallida, y se escribe."""
        self.dato.update(estado=estado, fin=ahora_iso(), duracion_s=round(time.monotonic() - self._t0, 3))
        if respuesta is not None:
            self.dato['respuesta'] = respuesta
        if error is not None:
            texto = f'{type(error).__name__}: {error}' if isinstance(error, BaseException) else str(error)
            self.dato['error'] = _texto(texto)
            self.dato['firma_error'] = firma_error(texto)
        if artefactos is not None:
            self.dato['artefactos'] = artefactos
        self.guardar()

    @contextmanager
    def activa(self) -> Iterator[Traza]:
        """Mientras dura, las órdenes que se ejecuten dentro la tienen por padre (043:RF-19)."""
        token = _ACTIVA.set(self.id)
        try:
            yield self
        finally:
            _ACTIVA.reset(token)


def padre_activo() -> str | None:
    return _ACTIVA.get()


def respuesta_de(resultado: Mapping[str, Any]) -> dict[str, Any]:
    """043:RF-18: la respuesta final de la orden, sin el resultado entero."""
    return {'completo': resultado.get('completo'), 'cancelado': bool(resultado.get('cancelado')),
            'resultado': resumen(resultado.get('resultado')),
            'entregables': [Path(str(e)).name for e in resultado.get('entregables') or []]}
