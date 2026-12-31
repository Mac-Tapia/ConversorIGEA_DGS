"""Spec 114 (RF-117, T51): las acciones de operación del conversor para los agentes.

Usuario (2026-12-07): los agentes MADRL «tomarán el control» del conversor. Hasta aquí solo elegían obras y maniobras
dentro de un entorno; para operar el conversor (cargar una fuente, leer los libros, convertir, calibrar, correr un
estudio o un módulo) no tenían acciones propias, y escribirlas aparte habría abierto un segundo camino que no pasa por
las mismas puertas que las órdenes del asistente. Aquí cada acción discreta del agente es una tarea del catálogo del
asistente (``aplicacion/asistente/tareas.py``) con sus datos, y antes de ejecutarse pasa por:

1. el catálogo: una tarea que no está (una política entrenada con un catálogo anterior) no se ejecuta;
2. el mismo validador de las órdenes (``contratos_salida.validar_orden``), con el vocabulario del espacio, y los datos
   obligatorios de la tarea, como ``plan.faltan`` en la web;
3. los efectos de la tarea (086:RF-23, RF-24): lo que escribe, gasta la licencia o sale a la red pide la confirmación del
   operador, y solo se ejecuta si el operador autorizó ese efecto para el episodio del agente;
4. las reglas del conversor (``dominio/reglas_conversor``, 114:RF-108, RF-109): en una recalibración o en el bloque con
   obras no hay obra física, y en un espacio con fuente no entra otra (``fuentes_sin_mezclar``, 059:RF-4);
5. las precondiciones: las del espacio (casillas y fuente, como ``services._asistente_requisitos``) y los requisitos del
   plan de la web (070:RF-2 a RF-15), que se inyectan porque viven en la presentación.

Lo que no pasa no se ejecuta y su motivo entra en la observación: un vector fijo del último resultado (qué puerta lo
paró, los efectos de la tarea y la fuente del espacio) y el texto del motivo en ``info``. El ejecutor se inyecta: en la
web, el del asistente (``aplicacion/asistente/ejecutor.py``, por las mismas rutas); en las pruebas, uno falso.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from convertersmartgrid.aplicacion.asistente.contratos_salida import validar_orden
from convertersmartgrid.aplicacion.asistente.tareas import (
    EFECTOS,
    ESCRIBE,
    LEE,
    LICENCIA,
    RED,
    TAREAS,
)
from convertersmartgrid.dominio import reglas_conversor
from convertersmartgrid.dominio.sources.snapshot import MODE_SLOTS

# ------------------------------------------------------------------ las tareas de operación (RF-117)
#: Las tareas del catálogo que un agente puede usar para operar el conversor, por lo que hacen. Los nombres son los del
#: catálogo; ``TAREAS_NO_ENCONTRADAS`` dice las que faltaran (una prueba exige que esté vacío).
TAREAS_DE_OPERACION: dict[str, tuple[str, ...]] = {
    # Una fuente entra casilla a casilla, como la subida de la web (026:RF-42), y luego se carga (``/load``).
    'cargar_fuente': ('asignar_entrada', 'cargar_fuente'),
    # Leer lo que hay y los libros de demanda cargados: SED, medidores, años de medición, máximas y clientes fijos.
    'leer_libros': ('estado', 'consultar_datos', 'buscar_maxima', 'cruzar_clientes'),
    'convertir': ('convertir', 'unir', 'convertir_sistema', 'convertir_set'),
    'calibrar': ('simular_calibracion', 'calibrar', 'recalibrar', 'sistema_completo', 'set_completo',
                 'alimentadores_completo'),
    'estudio': ('verificar_convergencia', 'escanear', 'flujo', 'estudios', 'obras_escalera', 'optimizar_con_proyecto',
                'obras', 'cargas_nuevas', 'informe_estudio'),
    'modulo': ('pide', 'pronostico', 'vnr_estudio', 'pit_diagnostico', 'pit_expediente', 'vad_empresa_modelo'),
}
TAREAS_NO_ENCONTRADAS: tuple[str, ...] = tuple(
    t for grupo in TAREAS_DE_OPERACION.values() for t in grupo if t not in TAREAS)
#: Lo que el pedido nombra y el catálogo no tiene como tarea propia, y con qué tareas se hace.
OPERACIONES_SIN_TAREA_PROPIA: dict[str, str] = {
    'cargar una fuente TXT, MDB o VNR-GIS': 'no hay una tarea por clase: «asignar_entrada» en cada casilla de la clase '
                                           'y después «cargar_fuente»',
    'leer los libros cargados': 'no hay una tarea «leer libros»: «consultar_datos», «buscar_maxima» y '
                                '«cruzar_clientes» leen los libros de demanda del espacio',
}

#: 059:RF-3, RF-4: las casillas de cada clase de fuente, las mismas de la instantánea de entrada (dominio): si una clase
#: gana una casilla, el agente la ve sin tocar este módulo.
CLASES_FUENTE = ('txt', 'mdb', 'vnr')
CASILLAS_DE_FUENTE: dict[str, tuple[str, ...]] = {clase: tuple(MODE_SLOTS[clase]) for clase in CLASES_FUENTE}
#: Las obligatorias de cada clase, las de ``presentacion/web/workspace.SLOTS[...]['obligatorio']`` (esta capa no importa
#: la presentación; una prueba compara las dos tablas para que no se separen).
CASILLAS_OBLIGATORIAS: dict[str, tuple[str, ...]] = {
    'txt': ('red', 'loads', 'equipment'), 'mdb': ('mdb',), 'vnr': ('vnr_package',)}
CLASE_DE_CASILLA: dict[str, str] = {c: clase for clase, cs in CASILLAS_DE_FUENTE.items() for c in cs}

#: Las tareas que piden la fuente del espacio, las mismas de ``presentacion/web/services._NECESITAN_FUENTE`` (una prueba
#: las compara). Leer los libros de demanda no está: la web los lee sin la red (``medidores_por_alimentador`` va al
#: libro de medidores), y exigirla enseñaba al agente una precondición que el conversor no tiene.
NECESITAN_FUENTE = frozenset({'cargar_fuente', 'convertir', 'unir', 'convertir_sistema', 'sistema_completo',
                              'convertir_set', 'set_completo', 'alimentadores_completo', 'proyecto_entero'})
#: Con las casillas puestas y la fuente sin cargar, la web no las rechaza: carga antes (``extras['cargar_antes']``).
CARGAN_ANTES = frozenset({'convertir', 'unir', 'convertir_sistema', 'convertir_set'})
#: 114:RF-109: las tareas que ponen obras físicas en el proyecto; en la recalibración y en el bloque con obras no se
#: ejecutan (101:RF-21, 042:RF-152), como no las hace el conversor.
TAREAS_CON_OBRAS = frozenset({'obras', 'obras_escalera', 'optimizar_con_proyecto'})
#: 070:RF-24: calibrar y simular parten de la última máxima buscada (``_maxima_buscada`` en la web).
PIDEN_MAXIMA = frozenset({'calibrar', 'simular_calibracion'})
#: Los libros de clientes son mensuales: el cruce lleva un mes, no un año (``_cruzar_clientes`` en la web).
MES = re.compile(r'^\d{4}-\d{2}$')
#: T51: ``consultar_datos`` responde según lo que se pregunta (``asistente_consultas.clase_de_consulta`` lee el texto de
#: la orden, 070:RF-41); sus datos solo dicen de qué alimentadores. Sin el texto, la web contestaba «No entendí qué dato
#: pide» a cualquier lectura del agente. Cada lectura es una acción con su frase, en este orden fijo; las que terminan
#: en «de», «en» o «tiene» llevan detrás los alimentadores del espacio.
LECTURAS: tuple[tuple[str, str], ...] = (
    ('alimentadores', 'qué alimentadores tiene la fuente'),
    ('sed', 'qué sed tiene'),
    ('medidores', 'dame los medidores de'),
    ('anios', 'qué años de medición tengo'),
    ('maximas', 'qué máximas buscadas hay'),
    ('clientes', 'qué clientes son fijos en'),
)

# ------------------------------------------------------------------ la observación del último resultado
#: Qué pasó con la última acción, en el orden de las puertas. El vector lleva uno de estos en uno-caliente.
RESULTADOS = ('ninguno', 'ejecutada', 'fuera_de_catalogo', 'rechazada_por_validador', 'pide_confirmacion',
              'regla_del_conversor', 'precondicion', 'fallo_del_ejecutor')
EFECTOS_OBSERVADOS = (LEE, ESCRIBE, LICENCIA, RED)
#: Tamaño fijo: resultado, efectos de la tarea, fuente del espacio (y si está cargada), si hay máxima buscada y
#: posición de la acción.
TAM_OBSERVACION = len(RESULTADOS) + len(EFECTOS_OBSERVADOS) + len(CLASES_FUENTE) + 1 + 1 + 1


@dataclass(frozen=True)
class AccionConversor:
    """Una acción discreta del agente: una tarea del catálogo con sus datos. ``casilla`` y ``ruta`` solo para
    ``asignar_entrada``: la orden del asistente las saca del texto; el agente las lleva en la acción."""
    tarea: str
    datos: Mapping[str, Any] = field(default_factory=dict)
    casilla: str | None = None
    ruta: str | None = None
    #: La frase de una consulta (``LECTURAS``): la web elige el dato por el texto, como en una orden del operador.
    texto: str | None = None

    def clave(self) -> list:
        return [self.tarea, json.dumps(dict(self.datos), ensure_ascii=False, sort_keys=True), self.casilla, self.ruta,
                self.texto]


@dataclass(frozen=True)
class EspacioDePrueba:
    """Lo que el agente sabe del espacio en que opera: sus ficheros por casilla, sus alimentadores, su proyecto, sus
    sistemas y SET y el periodo de sus libros. De aquí salen los datos de cada acción y el vocabulario del validador."""
    ficheros: Mapping[str, str] = field(default_factory=dict)      # casilla -> ruta
    alimentadores: Sequence[str] = ()
    proyecto: str | None = None
    sistemas: Sequence[str] = ()
    sets: Sequence[str] = ()
    periodo: str | None = None
    #: 114:RF-179: la ruta de cada tarea que la pide (el libro de la medición, las entradas del PIT, el caso del VAD o las
    #: cargas nuevas), por el nombre de la tarea. Sin ellas, el PIT, el VAD y el pronóstico no se ofrecían al agente.
    rutas: Mapping[str, str] = field(default_factory=dict)
    #: 114:RF-109: los argumentos de ``reglas_conversor.modo_de_trabajo``.
    recalibracion: bool = False
    transformadores_del_archivo: bool = False
    con_obras: bool = False
    bloque: bool = False

    def vocabulario(self) -> dict[str, list[str]]:
        vocab: dict[str, list[str]] = {}
        if self.alimentadores:
            vocab['alimentadores'] = [*self.alimentadores, 'todos']
        if self.proyecto:
            vocab['proyecto'] = [self.proyecto]
        if self.sistemas:
            vocab['sistema'] = list(self.sistemas)
        if self.sets:
            vocab['set'] = list(self.sets)
        return vocab

    def modo(self) -> str:
        return reglas_conversor.modo_de_trabajo(
            recalibracion=self.recalibracion, transformadores_del_archivo=self.transformadores_del_archivo,
            con_obras=self.con_obras, bloque=self.bloque)


def acciones_del_espacio(espacio: EspacioDePrueba) -> list[AccionConversor]:
    """Las acciones del agente en ``espacio``, en un orden fijo (el de ``TAREAS_DE_OPERACION`` y, dentro, el de las
    casillas y los datos): la misma entrada da la misma lista y la misma huella. Una tarea cuyos datos obligatorios el
    espacio no tiene no entra: no habría con qué ejecutarla."""
    alim = list(espacio.alimentadores)
    # El cruce de clientes solo lleva periodo si es un mes: con el año del espacio («2026») la web lo para con «el mes
    # del cruce (AAAA-MM)»; sin periodo, la web cruza el mes de la máxima buscada.
    mes = {'periodo': espacio.periodo} if espacio.periodo and MES.match(str(espacio.periodo)) else {}
    candidatos: dict[str, list[dict[str, Any]]] = {
        'cargar_fuente': [{}], 'estado': [{}],
        'consultar_datos': [{'alimentadores': alim}] if alim else [{}],
        'buscar_maxima': ([{'alimentadores': alim, 'periodo': espacio.periodo}] if alim and espacio.periodo else
                          [{'alimentadores': alim}] if alim else []),
        'cruzar_clientes': [{'alimentadores': alim, **mes}] if alim else [],
        'convertir': [{'alimentadores': alim}] if alim else [],
        'unir': [{'alimentadores': alim}] if len(alim) > 1 else [],
        'convertir_sistema': [{'sistema': s} for s in espacio.sistemas],
        'convertir_set': [{'set': s} for s in espacio.sets],
    }
    if espacio.proyecto:
        p = espacio.proyecto
        candidatos.update({
            'simular_calibracion': [{'proyecto': p}], 'calibrar': [{'proyecto': p}],
            'verificar_convergencia': [{'proyecto': p}],
        })
        if alim:
            for t in ('escanear', 'estudios', 'obras_escalera', 'optimizar_con_proyecto', 'obras', 'pide'):
                candidatos[t] = [{'proyecto': p, 'alimentadores': alim}]
        if espacio.periodo:
            candidatos['recalibrar'] = [{'proyecto': p, 'periodo': espacio.periodo}]
    if alim:
        candidatos['flujo'] = [{'alimentadores': alim}]
    if espacio.periodo:
        candidatos['sistema_completo'] = [{'sistema': s, 'periodo': espacio.periodo} for s in espacio.sistemas]
        candidatos['set_completo'] = [{'set': s, 'periodo': espacio.periodo} for s in espacio.sets]
        if alim:
            candidatos['alimentadores_completo'] = [{'alimentadores': alim, 'periodo': espacio.periodo}]
    candidatos['vnr_estudio'] = [{}]
    for t, ruta in espacio.rutas.items():                                                    # 114:RF-179
        pide = {d.nombre for d in TAREAS[t].datos} if t in TAREAS else set()
        if 'ruta' in pide:
            candidatos[t] = [{'ruta': ruta, **({'proyecto': espacio.proyecto} if 'proyecto' in pide and espacio.proyecto else {}),
                              **({'alimentadores': alim} if 'alimentadores' in pide and alim else {})}]
    if espacio.proyecto and alim:
        candidatos['informe_estudio'] = [{'proyecto': espacio.proyecto, 'alimentadores': alim}]

    acciones: list[AccionConversor] = []
    for grupo in TAREAS_DE_OPERACION.values():
        for tarea in grupo:
            if tarea == 'asignar_entrada':
                for clase in CLASES_FUENTE:
                    for casilla in CASILLAS_DE_FUENTE[clase]:
                        if casilla in espacio.ficheros:
                            acciones.append(AccionConversor(tarea, {'ruta': espacio.ficheros[casilla]}, casilla,
                                                            espacio.ficheros[casilla]))
                continue
            # Las que piden una ruta que el espacio no trae en ``rutas`` no entran: el agente no inventa ficheros.
            for datos in candidatos.get(tarea, []):
                if _datos_que_faltan(tarea, datos):
                    continue
                if tarea == 'consultar_datos':
                    destino = (' ' + ', '.join(alim)) if alim else ''
                    acciones.extend(
                        AccionConversor(tarea, datos, texto=frase + (destino if frase.endswith((' de', ' en', ' tiene'))
                                                                     else ''))
                        for _clase, frase in LECTURAS)
                else:
                    acciones.append(AccionConversor(tarea, datos))
    return acciones


def _datos_que_faltan(tarea: str, datos: Mapping[str, Any]) -> list[str]:
    return [d.nombre for d in TAREAS[tarea].datos if d.obligatorio and d.nombre not in datos]


def huella_de_acciones(acciones: Sequence[AccionConversor]) -> str:
    """114:RF-113 aplicado a las acciones: una política entrenada con otra lista de acciones (u otras reglas) no se usa,
    porque su índice de acción ya no nombra la misma tarea."""
    datos = json.dumps([reglas_conversor.huella(), *[a.clave() for a in acciones]], ensure_ascii=False)
    return hashlib.sha256(datos.encode('utf-8')).hexdigest()[:16]


#: El ejecutor: recibe la tarea, sus datos validados y los extras (``{'entrada': {'casilla', 'ruta'}}`` en
#: ``asignar_entrada``, ``cargar_antes``, ``ultima_maxima`` y lo que completen los requisitos, como el plan del
#: asistente) y devuelve lo que hizo. Si falla, lanza. La salida de ``buscar_maxima`` es el trabajo de la máxima (con
#: su ``id`` y su ``result``), como la ``ultima_maxima`` que la web pasa a calibrar y al cruce.
Ejecutor = Callable[[str, Mapping[str, Any], Mapping[str, Any]], Mapping[str, Any]]
#: Los requisitos del plan de la web (``presentacion/web/asistente_operacion.requisitos``, 070:RF-2 a RF-15): reciben la
#: tarea, sus datos y los extras, completan los extras (los medidores de la máxima, las máximas del cruce) y devuelven
#: lo que falta. En la web se inyecta el de ``services._asistente_requisitos``; sin él, el agente comprueba solo lo que
#: no necesita el servicio (la máxima antes de calibrar y el mes del cruce).
Requisitos = Callable[[str, dict, dict], Sequence[str]]


@dataclass
class Resultado:
    resultado: str
    motivo: str | None
    tarea: str | None
    efectos: tuple[str, ...] = ()
    reglas: tuple[str, ...] = ()
    salida: Mapping[str, Any] | None = None


class AccionesConversor:
    """Las acciones de operación de un agente sobre un espacio, con sus puertas y la observación del último resultado.

    ``autorizados`` son los efectos que el operador autorizó para el episodio del agente (``escribe``,
    ``usa_licencia``; ``lee`` no necesita autorización). Sin autorización, lo que escribe o gasta la licencia no se
    ejecuta: es la confirmación del operador de 086:RF-24, que un agente no puede darse a sí mismo."""

    def __init__(self, espacio: EspacioDePrueba, ejecutor: Ejecutor, *, autorizados: Sequence[str] = (),
                 acciones: Sequence[AccionConversor] | None = None, requisitos: Requisitos | None = None) -> None:
        self.espacio = espacio
        self.ejecutor = ejecutor
        self.requisitos = requisitos
        self.autorizados = frozenset(autorizados) | {LEE}
        self.acciones = list(acciones) if acciones is not None else acciones_del_espacio(espacio)
        self.huella = huella_de_acciones(self.acciones)
        self.asignadas: dict[str, str] = {}          # casilla -> ruta ya asignada en el espacio
        self.fuente: str | None = None               # 059:RF-3: la clase de la primera casilla asignada
        self.cargada = False
        self.ultima_maxima: Mapping[str, Any] | None = None
        self.ultimo = Resultado('ninguno', None, None)
        self._indice = -1

    # -------------------------------------------------------------- puertas
    def _casillas_completas(self) -> bool:
        return self.fuente is not None and all(c in self.asignadas for c in CASILLAS_OBLIGATORIAS[self.fuente])

    def _puertas(self, accion: AccionConversor) -> tuple[Resultado | None, dict | None, dict]:
        """Pasa ``accion`` por las puertas, sin ejecutarla: devuelve el rechazo o la orden validada con sus extras."""
        tarea = accion.tarea
        extras: dict[str, Any] = {}
        if tarea not in TAREAS:
            return (Resultado('fuera_de_catalogo', f'la tarea «{tarea}» no está en el catálogo del asistente', tarea),
                    None, extras)
        efectos = tuple(EFECTOS.get(tarea, ()))
        try:
            orden = validar_orden({'tarea': tarea, 'datos': dict(accion.datos), 'confianza': 1.0,
                                   'razon': 'acción de un agente (114:RF-117)'},
                                  vocabulario=self.espacio.vocabulario())
        except ValueError as e:
            return (Resultado('rechazada_por_validador', f'el validador de órdenes la rechaza: {e}', tarea, efectos),
                    None, extras)
        # El validador no exige los datos obligatorios (la web los pide en ``plan.faltan``): una política de otra lista
        # podía mandar «calibrar» sin proyecto y llegaba al ejecutor.
        faltan_datos = _datos_que_faltan(tarea, orden['datos'])
        if faltan_datos:
            return (Resultado('rechazada_por_validador', 'faltan datos obligatorios de la tarea: '
                              + ', '.join(faltan_datos), tarea, efectos), None, extras)
        # 086:RF-24: lo que escribe (RF-8 de la 026) o gasta la licencia o sale a la red espera al operador.
        faltan = [e for e in efectos if e not in self.autorizados]
        if faltan:
            return (Resultado('pide_confirmacion', 'pide la confirmación del operador: ' + ', '.join(faltan)
                              + ' no está autorizado para el agente', tarea, efectos), None, extras)
        modo = self.espacio.modo()
        if tarea in TAREAS_CON_OBRAS and not reglas_conversor.obras_admitidas(modo):
            ids = ('recalibracion_sin_cambios_fisicos',) if modo == 'recalibracion' else ('bloque_sin_rehacer_obras',)
            r = reglas_conversor.regla(ids[0])
            return (Resultado('regla_del_conversor', f'en el modo «{modo}» no hay obras físicas ({r.cita}): {r.texto}',
                              tarea, efectos, ids), None, extras)
        if tarea == 'asignar_entrada':
            clase = CLASE_DE_CASILLA.get(accion.casilla or '')
            if clase is None or not accion.ruta:
                return (Resultado('rechazada_por_validador', f'la casilla «{accion.casilla}» no es de ninguna fuente',
                                  tarea, efectos), None, extras)
            if self.fuente is not None and clase != self.fuente:
                # 059:RF-4: el 2026-11-01 un espacio vacío se abrió como TXT y aceptó una base de Access encima.
                r = reglas_conversor.regla('fuentes_sin_mezclar')
                return (Resultado('regla_del_conversor', f'el espacio ya es de la fuente {self.fuente.upper()}: una '
                                  f'casilla de {clase.upper()} no entra ({r.cita}): {r.texto}', tarea, efectos,
                                  (r.id,)), None, extras)
            # La etiqueta la nombra el paso del ejecutor del asistente («asignar … a la casilla …»); sin ella, el paso
            # real fallaba con ``KeyError`` antes de subir el fichero.
            extras['entrada'] = {'casilla': accion.casilla, 'ruta': accion.ruta, 'etiqueta': accion.casilla}
        if accion.texto:
            extras['texto'] = accion.texto
        if tarea in NECESITAN_FUENTE and (tarea == 'cargar_fuente' or not self.cargada):
            # Como ``services._asistente_requisitos``: sin las casillas obligatorias no hay con qué; con ellas y la
            # fuente sin cargar, convertir empieza por cargarla.
            if self.fuente is None:
                return (Resultado('precondicion', 'faltan las entradas del espacio: ninguna casilla de una fuente (TXT, '
                                  'MDB o VNR-GIS) está asignada (059:RF-7)', tarea, efectos), None, extras)
            faltan_casillas = [c for c in CASILLAS_OBLIGATORIAS[self.fuente] if c not in self.asignadas]
            if faltan_casillas:
                return (Resultado('precondicion', f'faltan las entradas de la fuente {self.fuente.upper()}: las '
                                  'casillas ' + ', '.join(faltan_casillas), tarea, efectos), None, extras)
            if tarea in CARGAN_ANTES:
                extras['cargar_antes'] = True
        if self.ultima_maxima is not None:
            extras['ultima_maxima'] = dict(self.ultima_maxima)
        faltan_plan = self._requisitos(tarea, orden, extras)
        if faltan_plan:
            return (Resultado('precondicion', 'faltan para el plan: ' + '; '.join(faltan_plan), tarea, efectos),
                    None, extras)
        return None, orden, extras

    def _requisitos(self, tarea: str, orden: dict, extras: dict) -> list[str]:
        if self.requisitos is not None:
            return [str(f) for f in (self.requisitos(tarea, orden['datos'], extras) or ())]
        faltan: list[str] = []
        if tarea in PIDEN_MAXIMA and not (extras.get('ultima_maxima') or {}).get('id'):
            faltan.append('la máxima: búsquela antes (070:RF-24)')
        periodo = orden['datos'].get('periodo')
        if tarea == 'cruzar_clientes' and periodo and not MES.match(str(periodo)):
            faltan.append('el mes del cruce (AAAA-MM): los libros de clientes son mensuales')
        return faltan

    def mascara(self) -> np.ndarray:
        """Las acciones que hoy pasarían las puertas (sin ejecutar nada), para la máscara del agente (114:RF-13)."""
        return np.array([self._puertas(a)[0] is None for a in self.acciones], dtype=np.int8)

    # -------------------------------------------------------------- paso
    def ejecutar(self, indice: int) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
        """Ejecuta la acción ``indice`` si pasa las puertas; devuelve la observación y su ``info`` con el motivo."""
        info = self.aplicar(indice)
        return self.observacion(), info

    def aplicar(self, indice: int) -> dict[str, Any]:
        """Como :meth:`ejecutar`, sin la observación: su máscara era el 60 % del tiempo del simulador, que ya la tiene."""
        self._indice = int(indice) if isinstance(indice, (int, np.integer)) else -1
        if not 0 <= self._indice < len(self.acciones):
            self.ultimo = Resultado('fuera_de_catalogo', f'la acción {indice} no está entre las {len(self.acciones)} '
                                    'del agente', None)
            return self.info()
        accion = self.acciones[self._indice]
        rechazo, orden, extras = self._puertas(accion)
        if rechazo is not None:
            self.ultimo = rechazo
            return self.info()
        efectos = tuple(EFECTOS.get(accion.tarea, ()))
        try:
            salida = dict(self.ejecutor(orden['tarea'], orden['datos'], extras) or {})
        except Exception as e:   # noqa: BLE001 — el fallo del ejecutor es un resultado que el agente ve, no un cierre
            self.ultimo = Resultado('fallo_del_ejecutor', f'{type(e).__name__}: {e}', accion.tarea, efectos)
            return self.info()
        if accion.tarea == 'asignar_entrada':
            self.asignadas[accion.casilla] = accion.ruta
            self.fuente = self.fuente or CLASE_DE_CASILLA[accion.casilla]
            self.cargada = False         # una casilla nueva deja la carga anterior sin valor hasta volver a cargar
        elif accion.tarea == 'cargar_fuente' or extras.get('cargar_antes'):
            self.cargada = True
        elif accion.tarea == 'buscar_maxima' and salida.get('id'):
            self.ultima_maxima = salida
        self.ultimo = Resultado('ejecutada', None, accion.tarea, efectos, salida=salida)
        return self.info()

    def observacion(self) -> dict[str, np.ndarray]:
        """El vector fijo del último resultado (``TAM_OBSERVACION``) y la máscara, como en ``masac_entorno``."""
        return {'observation': self.vector(), 'action_mask': self.mascara()}

    def vector(self) -> np.ndarray:
        """El vector solo: la máscara pasa cada acción por el validador, y quien ya la tiene no la calcula dos veces."""
        v = np.zeros(TAM_OBSERVACION, dtype=np.float32)
        v[RESULTADOS.index(self.ultimo.resultado)] = 1.0
        base = len(RESULTADOS)
        for i, e in enumerate(EFECTOS_OBSERVADOS):
            v[base + i] = float(e in self.ultimo.efectos)
        base += len(EFECTOS_OBSERVADOS)
        if self.fuente is not None:
            v[base + CLASES_FUENTE.index(self.fuente)] = 1.0
        base += len(CLASES_FUENTE)
        v[base] = float(self.cargada)
        v[base + 1] = float(self.ultima_maxima is not None)
        v[base + 2] = (self._indice + 1) / len(self.acciones) if self.acciones and self._indice >= 0 else 0.0
        return v

    def info(self) -> dict[str, Any]:
        u = self.ultimo
        return {'resultado': u.resultado, 'motivo': u.motivo, 'tarea': u.tarea, 'efectos': list(u.efectos),
                'reglas': list(u.reglas), 'salida': u.salida, 'huella_acciones': self.huella,
                'huella_reglas': reglas_conversor.huella(), 'modo': self.espacio.modo()}


# ------------------------------------------------------------------ el ejecutor real (T51)
#: Una consulta del agente: la tarea, sus datos validados y su frase; devuelve la respuesta de la web.
Consulta = Callable[[str, Mapping[str, Any], str], Mapping[str, Any]]


def ejecutor_web(cliente: Any, consulta: Consulta, *, log: Callable[[str], None] | None = None) -> Ejecutor:
    """114:RF-117 (T51): el ejecutor real del agente, el mismo del asistente. Un trabajo va por los pasos de
    ``aplicacion/asistente/ejecutor`` con su ``ClienteWeb`` (las mismas rutas, su gobierno y sus trazas); una consulta
    se responde con lo que ya hay, como las del asistente (026:RF-9), por ``consulta`` (en la web,
    ``services.consulta_del_agente``). ``buscar_maxima`` devuelve el trabajo de la máxima (su ``id`` y su ``result``),
    que es lo que calibrar y el cruce de clientes piden como ``ultima_maxima``."""
    from ..aplicacion.asistente import ejecutor as ej

    def ejecutar(tarea: str, datos: Mapping[str, Any], extras: Mapping[str, Any]) -> Mapping[str, Any]:
        if TAREAS[tarea].modo == 'consulta':
            return dict(consulta(tarea, datos, str(extras.get('texto') or '')) or {})
        r = ej.ejecutar(ej.pasos(tarea, datos, extras), cliente, log or (lambda _m: None))
        if not r.get('completo'):
            raise ej.PasoFallido(f'«{tarea}» se canceló antes de terminar')
        if tarea == 'buscar_maxima':
            trabajo = next((p for p in reversed(r.get('pasos') or []) if p.get('trabajo')), None)
            if trabajo is None:
                raise ej.PasoFallido('la búsqueda de la máxima no dejó su trabajo')
            return {'id': trabajo['trabajo'], 'status': trabajo['estado'], 'result': r.get('resultado')}
        return r

    return ejecutar
