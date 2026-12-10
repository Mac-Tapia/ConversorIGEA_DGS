"""Escritura en Word de los informes de estudio eléctrico y de factibilidad (spec 017).

Los dos informes son esquemas generales: sirven para cualquier alimentador, estudio o
cliente nuevo. Del modelo de la empresa se toma solo la forma (cabecera, pie, logo,
estilos y orden de las secciones); su cuerpo se vacía y de sus datos no queda nada: ni el
n.º ni la referencia de la cabecera, ni el total de páginas escrito a mano en el pie
(RF-3, RF-6). Lo que no llega del análisis o del formulario queda como un espacio vacío
resaltado para rellenarlo en Word, y su motivo va al JSON (RF-23). Nada nombra los casos
de DIgSILENT ni el orden de evaluación de las obras: el Word va al destinatario tal cual.
"""
from __future__ import annotations

import math

from ..dominio.runtime_paths import staging_publicacion
from ..dominio import traza, variables_resultado
from ..dominio.util import write_json_atomic, cuenta
from . import reproduccion_informe

import io
import os
import re
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..aplicacion.estudios_pf import Limites
from .informes import filas_alternativas_escalera, notas_alternativas_escalera
from .informes import (
    ETAPAS, NOMBRE_ETAPA, SOLICITUDES_VIGENTES, TRIFASICA, Caso, ConfigInforme, Devanado,
    Encabezado, Etapa, InformeError, PerdidasAnuales, Solicitud, formato_pu, antecedentes_factibilidad,
    FuenteMedida, conclusion_cola, conclusiones_estudio, conclusiones_factibilidad, conclusiones_por_caso,
    demanda_antes_despues, demanda_por_alimentador, descripcion_factibilidad, describir_obra,
    desarrollo_cola, etapa_recomendada, frases_bajo_limite, fuentes_del_caso, motor_de_tabla, numero, obras_a_ejecutar,
    queda_deficit, redactar_cargabilidad, redactar_tension,resumen_alternativa, texto_transformador, veredicto_factibilidad)
from .libros_informe import DatosPerdidas
from ..aplicacion.valle import frase_valle

#: Imágenes de cada estado: vista de ubicación y los dos coloreados (RF-10, RF-46).
IMAGENES = ('ubicacion', 'tension', 'cargabilidad')
_NOMBRE_IMAGEN = {'ubicacion': 'vista topológica y de ubicación', 'tension': 'coloreado por tensión',
                  'cargabilidad': 'coloreado por cargabilidad'}
#: Ancho de las figuras: el del cuerpo de una página A4 con los márgenes del modelo.
_ANCHO_FIGURA_CM = 16.0
_ORDINALES = ('PRIMERA', 'SEGUNDA', 'TERCERA', 'CUARTA', 'QUINTA', 'SEXTA', 'SÉPTIMA', 'OCTAVA')


@dataclass(frozen=True)
class DatosEstudio:
    """Lo que necesita el informe de estudio: lo medido en DIgSILENT más el formulario."""

    alimentadores: Sequence[str]
    encabezado: Encabezado
    actual: Caso
    etapas: Sequence[Etapa]
    #: Por estado (``actual`` o la clave de una etapa), la ruta de cada imagen de IMAGENES.
    imagenes: Mapping[str, Mapping[str, Path | None]] = field(default_factory=dict)
    numero: str | None = None
    antecedentes: Sequence[str] = ()
    descripcion: Sequence[str] = ()
    #: Bancos de condensadores del alimentador como están en DIgSILENT (nombre, barra,
    #: kvar, en_servicio): entran en la calibración y el informe los muestra.
    bancos: Sequence[Mapping[str, Any]] = ()
    #: Clientes fijos de la última calibración con su FP real (EA/ERI) y el corregido
    #: (spec 015, RF-65).
    fijas: Sequence[Mapping[str, Any]] = ()
    #: 086:RF-12: lo que el informe no tiene de su corrida; va a la vista en sus conclusiones.
    avisos: Sequence[str] = ()
    #: 086:RF-11: la corrida de estudios de donde salen sus flujos.
    corrida: str | None = None
    #: 042:RF-58: hasta 3 alternativas por alimentador, de menor a mayor costo anual.
    alternativas_escalera: Mapping[str, Any] = field(default_factory=dict)
    #: 094:RF-3: el perfil de tensión que dejó la calibración (barras de media, troncal y banda del perfil).
    perfil_tension: Mapping[str, Any] | None = None
    #: 017:RF-106 ampliada: por alimentador, lo que ocasionan las cargas nuevas y si «Con proyecto» lo corrige.
    diagnosticos: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)


def exportar_pdf(docx: Path, *, ejecutar=None) -> tuple[Path | None, str]:
    """El PDF del informe, junto al Word, con Microsoft Word (063:RF-42).

    Devuelve la ruta o ``None`` con el motivo: sin Word el informe editable ya está hecho y el
    fallo se dice, no se oculta. Es el mismo guardado de Word que dio el PDF de <sitio> a mano.
    """
    import subprocess
    import time

    pdf = Path(docx).with_suffix('.pdf')
    inicio = time.time() - 2

    def literal(ruta: Path) -> str:
        # En PowerShell, dentro de comillas simples el apóstrofo se dobla: una carpeta «<sitio>'S» rompía la orden.
        return "'" + str(ruta.resolve()).replace("'", "''") + "'"

    orden = ("$w = New-Object -ComObject Word.Application; $w.Visible = $false; "
             f"try {{ $d = $w.Documents.Open({literal(Path(docx))}, $false, $true); "
             f"$d.SaveAs([ref]{literal(pdf)}, [ref]17); $d.Close(0) }} finally {{ $w.Quit() }}")
    correr = ejecutar or (lambda c: subprocess.run(
        ['powershell', '-NoProfile', '-NonInteractive', '-Command', c], capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=300, check=False))
    try:
        hecho = correr(orden)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f'no se pudo abrir Word: {exc}'
    # 063:RF-50: T7 en SM298: Word guardó el PDF y cayó al cerrarse (RPC 0x800706BE): el PDF está hecho.
    if pdf.is_file() and pdf.stat().st_mtime >= inicio and pdf.stat().st_size > 0:
        return pdf, ''
    return None, (str(getattr(hecho, 'stderr', '') or 'Word no generó el PDF').strip()[:300])


@dataclass(frozen=True)
class DatosFactibilidad:
    """Lo que necesita el informe de factibilidad de una carga nueva (RF-47 a RF-72)."""

    encabezado: Encabezado
    actual: Caso
    proyectado: Caso
    solicitud: Solicitud | None = None
    #: Datos en el punto de diseño del estado proyectado (RF-52): u_pu, kv_ll, kv_ln, i_a, kva, kw, kvar.
    punto_diseno: Mapping[str, float] | None = None
    #: Estructura de media tensión del punto de diseño, con su código de la red de origen (RF-53).
    codigo_punto: str | None = None
    #: Si el estado proyectado incluye cargas ingresadas en bloque (RF-50).
    solicitudes_vigentes: bool = False
    perdidas_actual: PerdidasAnuales | None = None
    perdidas_proyectado: PerdidasAnuales | None = None
    libro: DatosPerdidas | None = None
    devanado: Devanado | None = None
    caso_transmision: str = ''
    #: Por estado (``actual``, ``proyectado``) sus imágenes; ``transformador`` con la de la SET.
    imagenes: Mapping[str, Mapping[str, Path | None]] = field(default_factory=dict)
    fuentes: Sequence[str] = ()
    numero: str | None = None
    #: 063:RF-7: demanda proyectada sin obras, medida en esta evaluación.
    cargas: Caso | None = None
    con_obras: bool = True
    #: Datos de la ficha del solicitante; no son resultados del flujo.
    ficha_punto: Mapping[str, float] = field(default_factory=dict)
    #: El análisis del transformador de transmisión tiene su propio alcance (spec 017).
    incluir_transformador_set: bool = True
    #: 063:RF-49: el cliente de la solicitud no parece el de la carga; se señala como hueco.
    aviso_cliente: str = ''
    #: 086:RF-12: lo que el informe no tiene de su corrida; va a la vista en sus conclusiones.
    avisos: Sequence[str] = ()
    #: 086:RF-11: la corrida de estudios de donde salen sus flujos.
    corrida: str | None = None
    #: 063:RF-53: las obras activas en «Con proyecto», como las describe el informe de estudio.
    obras: Sequence[Mapping[str, Any]] = ()
    #: 073:RF-32: lo medido en valle de esas obras; sin él, «no comprobado en valle».
    valle: Mapping[str, Any] | None = None
    #: Comparación de los balances medidos cuando no se evalúa una curva anual.
    perdidas_instantaneas: bool = False
    #: 017:RF-106 ampliada: lo que ocasiona la carga y si «Con proyecto» lo corrige (:func:`diagnostico_de_cargas`).
    diagnostico: Mapping[str, Any] | None = None
    observaciones: Sequence[str] = ()
    #: Solo el generador desde una operación nativa certificada habilita esta excepción RF-38.
    con_proyecto_verificado: bool = False
    #: 063:RF-54: demanda nominal de cada caso (``actual``, ``cargas``, ``proyectado``), en kW.
    nominal_kw: Mapping[str, float] = field(default_factory=dict)
    #: 063:RF-55: fuentes medidas antes y después; sin ellas, la inyección del alimentador.
    demanda_antes: Sequence[FuenteMedida] = ()
    demanda_despues: Sequence[FuenteMedida] = ()
    #: 063:RF-55: filas de ``demanda_por_alimentador`` cuando el proyecto traslada ramas a una SET nueva.
    demanda_alimentadores: Sequence[Mapping[str, Any]] = ()
    #: Las obras medidas, una frase por grupo, para la conclusión de «Con proyecto».
    resumen_obras: Sequence[str] = ()
    #: 063:RF-56: las cargas que esperan conexión y su flujo sin obras (ver ``informes.desarrollo_cola``).
    cola_conexion: Mapping[str, Any] = field(default_factory=dict)
    #: 063:RF-54: aclaraciones a las cifras de los casos, como el nivel de tensión que se juzga.
    notas_casos: Sequence[str] = ()
    #: 086:RF-48, RF-49: las barras bajas del estado proyectado, según quién las dejó así.
    bajo_limite: Mapping[str, Any] | None = None


# --------------------------------------------------------------------------- modelo
def abrir_modelo(ruta: Path):
    """El modelo como documento de ``python-docx``, aunque Word lo haya dejado dañado.

    El modelo de <sitio>, reparado con Word, trae imágenes de la cabecera y del pie
    que apuntan a «../NULL», una parte que no existe, y ``python-docx`` no lo abre. Esas
    relaciones se quitan en memoria; el fichero de la empresa no se toca.
    """
    import docx

    ruta = Path(ruta)
    try:
        with zipfile.ZipFile(ruta) as origen:
            nombres = set(origen.namelist())
            memoria = io.BytesIO()
            with zipfile.ZipFile(memoria, 'w', zipfile.ZIP_DEFLATED) as copia:
                for info in origen.infolist():
                    datos = origen.read(info)
                    if info.filename.endswith('.rels'):
                        datos = _sin_relaciones_rotas(info.filename, datos, nombres)
                    copia.writestr(info, datos)
        memoria.seek(0)
        return docx.Document(memoria)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as exc:
        raise InformeError(f'No se pudo abrir el modelo del informe {ruta.name}: {exc}. '
                           'Ábralo en Word y guárdelo como .docx.') from exc


def _sin_relaciones_rotas(rels: str, datos: bytes, nombres: set[str]) -> bytes:
    """Quita las relaciones internas cuyo destino no está en el paquete."""
    carpeta = rels.replace('_rels/', '')
    base = carpeta.rsplit('/', 1)[0] if '/' in carpeta else ''

    def destino_existe(m: re.Match) -> bool:
        etiqueta = m.group(0)
        objetivo = re.search(rb'Target="([^"]*)"', etiqueta)
        if b'TargetMode="External"' in etiqueta or objetivo is None:
            return True
        destino = objetivo.group(1).decode()
        partes = destino.split('/') if destino.startswith('/') else (base + '/' + destino).split('/')
        pila: list[str] = []
        for p in partes:
            if p == '..':
                if pila:
                    pila.pop()
            elif p not in ('', '.'):
                pila.append(p)
        return '/'.join(pila) in nombres

    return re.sub(rb'<Relationship [^>]*/>', lambda m: m.group(0) if destino_existe(m) else b'', datos)


def _vaciar_cuerpo(documento) -> None:
    """Quita el cuerpo del modelo y deja una sola sección: la primera del modelo.

    Los dos modelos de una distribuidora real tienen dos secciones y la tabla de la cabecera (n.º
    de informe y referencia) es de la primera; la segunda, la de los anexos, tiene otra
    cabecera sin ella. El informe nuevo empieza donde empieza el modelo, así que se queda
    con la primera: su cabecera, su pie, su tamaño de página y sus márgenes. Las
    referencias que la primera no trae las hereda de la última, como hace Word.
    """
    import copy

    from docx.oxml.ns import qn

    cuerpo = documento.element.body
    final = cuerpo.find(qn('w:sectPr'))
    primera = cuerpo.find('.//' + qn('w:pPr') + '/' + qn('w:sectPr'))
    if final is not None and primera is not None:
        nueva = copy.deepcopy(primera)
        for etiqueta in ('w:headerReference', 'w:footerReference'):
            tiene = {r.get(qn('w:type')) for r in nueva.findall(qn(etiqueta))}
            for ref in final.findall(qn(etiqueta)):
                if ref.get(qn('w:type')) not in tiene:
                    nueva.insert(0, copy.deepcopy(ref))
        final.addprevious(nueva)
        cuerpo.remove(final)
    for hijo in list(cuerpo):
        if not hijo.tag.endswith('}sectPr'):
            cuerpo.remove(hijo)


def _celdas(partes):
    for parte in partes:
        for tabla in parte.tables:
            for fila in tabla.rows:
                yield from fila.cells


def _rellenar_cabecera(documento, rotulos: Mapping[str, str] | None, valores: Mapping[str, str | None]) -> None:
    """Deja en las celdas de la cabecera solo su rótulo y, debajo, el dato de este informe.

    El n.º y la referencia del modelo («GT-019-PRN-2024», «CAIDA DE TENSIÓN EN
    <sitio>…») no pueden pasar al informe nuevo: sin dato, la celda queda con el rótulo
    y el hueco. Los rótulos son del perfil de empresa.
    """
    if not rotulos:
        return
    cabeceras = [s.header for s in documento.sections] + [s.first_page_header for s in documento.sections]
    for celda in _celdas(cabeceras):
        texto = celda.text.strip()
        for clave, rotulo in rotulos.items():
            if texto.upper().startswith(rotulo.upper()):
                primera = next((x for x in texto.split('\n') if x.strip()), texto)
                _texto_celda(celda, primera, valores.get(clave))


def _texto_celda(celda, rotulo: str, valor: str | None) -> None:
    """El rótulo en la primera línea y el valor (o un hueco) en la segunda, con el formato del modelo."""
    parrafos = celda.paragraphs
    for p in parrafos[1:]:
        p._element.getparent().remove(p._element)
    p = parrafos[0]
    for r in p.runs[1:]:
        r._element.getparent().remove(r._element)
    if p.runs:
        p.runs[0].text = rotulo
    else:
        p.add_run(rotulo)
    segunda = celda.add_paragraph(style=p.style)
    if valor:
        segunda.add_run(valor)
    else:
        _vacio(segunda)


_TOTAL_FIJO = re.compile(r'^(\s*de\s*)\d+\s*$')


def _total_de_paginas(documento) -> None:
    """Cambia el «de 6» escrito a mano junto al n.º de página por el campo de páginas."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    pies = [s.footer for s in documento.sections] + [s.first_page_footer for s in documento.sections]
    parrafos = [p for pie in pies for p in pie.paragraphs]
    parrafos += [p for c in _celdas(pies) for p in c.paragraphs]
    for p in parrafos:
        if 'NUMPAGES' in p._p.xml:
            continue
        runs = p.runs
        for i, run in enumerate(runs):
            m = _TOTAL_FIJO.match(run.text)
            if m:
                run.text = m.group(1)
            # En el modelo EMAPICA « de » y «8» son dos fragmentos distintos.
            elif (run.text.strip().isdigit() and i > 0
                  and re.fullmatch(r'\s*de\s*', runs[i - 1].text or '')):
                run.text = ''
            else:
                continue
            anterior = run._element
            for tipo, texto in (('begin', None), (None, ' NUMPAGES '), ('separate', None), (None, '1'),
                                ('end', None)):
                nuevo = OxmlElement('w:r')
                if run._element.rPr is not None:
                    nuevo.append(run._element.rPr.__copy__())
                if tipo:
                    fld = OxmlElement('w:fldChar')
                    fld.set(qn('w:fldCharType'), tipo)
                    nuevo.append(fld)
                elif texto.strip().isdigit():
                    t = OxmlElement('w:t')
                    t.text = texto
                    nuevo.append(t)
                else:
                    instr = OxmlElement('w:instrText')
                    instr.set(qn('xml:space'), 'preserve')
                    instr.text = texto
                    nuevo.append(instr)
                anterior.addnext(nuevo)
                anterior = nuevo


def plantilla_neutra(valores: Mapping[str, str | None]):
    """El documento de una empresa que no trae modelo (086:RF-31): A4, cabecera con n.º y referencia, y paginación.

    Sale de la plantilla vacía de ``python-docx``: nada de otra empresa puede colarse, y el modelo
    de cada una sigue siendo un fichero suyo, fuera de lo que se entrega.
    """
    import docx
    from docx.shared import Cm

    documento = docx.Document()
    documento.core_properties.author = ''
    documento.core_properties.comments = ''
    seccion = documento.sections[0]
    seccion.page_width, seccion.page_height = Cm(21), Cm(29.7)
    seccion.left_margin = seccion.right_margin = seccion.top_margin = seccion.bottom_margin = Cm(2.5)
    ancho = seccion.page_width - seccion.left_margin - seccion.right_margin
    cabecera = seccion.header.add_table(1, 2, width=ancho)
    _texto_celda(cabecera.cell(0, 0), 'INFORME TÉCNICO Nº :', valores.get('numero'))
    _texto_celda(cabecera.cell(0, 1), 'REFERENCIA:', valores.get('referencia'))
    pie = seccion.footer.paragraphs[0]
    pie.add_run('Página 1 de 1')
    _campo_de_paginas(pie.runs[0])
    return documento


def _campo_de_paginas(run) -> None:
    """«Página X de Y» con campos de Word: las cuentan al abrir, igual que hace ``_total_de_paginas``."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    run.text = 'Página '
    anterior = run._element

    def anadir(hijo) -> None:
        nonlocal anterior
        nuevo = OxmlElement('w:r')
        nuevo.append(hijo)
        anterior.addnext(nuevo)
        anterior = nuevo

    for instruccion in (' PAGE ', ' NUMPAGES '):
        for tipo, texto in (('begin', None), (None, instruccion), ('separate', None), ('t', '1'), ('end', None)):
            if tipo == 't':
                hijo = OxmlElement('w:t')
                hijo.text = texto
            elif tipo:
                hijo = OxmlElement('w:fldChar')
                hijo.set(qn('w:fldCharType'), tipo)
            else:
                hijo = OxmlElement('w:instrText')
                hijo.set(qn('xml:space'), 'preserve')
                hijo.text = texto
            anadir(hijo)
        if instruccion == ' PAGE ':
            separador = OxmlElement('w:t')
            separador.set(qn('xml:space'), 'preserve')
            separador.text = ' de '
            anadir(separador)


def _preparar(modelo: Path | None, rotulos, valores):
    if modelo is None:
        return plantilla_neutra(valores)
    documento = abrir_modelo(modelo)
    _vaciar_cuerpo(documento)
    _rellenar_cabecera(documento, rotulos, valores)
    _total_de_paginas(documento)
    return documento


# --------------------------------------------------------------------------- escritura
def _vacio(parrafo) -> None:
    """Un espacio vacío resaltado, para que el ingeniero lo rellene en Word."""
    from docx.enum.text import WD_COLOR_INDEX

    parrafo.add_run('\u00a0' * 24).font.highlight_color = WD_COLOR_INDEX.YELLOW


class _Escritor:
    """El cuerpo del informe; lo que falta queda vacío y su motivo en ``huecos`` (RF-23)."""

    def __init__(self, documento) -> None:
        self.d = documento
        self.huecos: list[str] = []
        estilos = {s.name for s in documento.styles}
        self.estilo_tabla = 'Table Grid' if 'Table Grid' in estilos else None
        self.estilo_lista = 'List Bullet' if 'List Bullet' in estilos else None

    def titulo(self, texto: str) -> None:
        # El modelo escribe los títulos en estilo «Normal», en negrita y con su número.
        self.d.add_paragraph().add_run(texto).bold = True

    def parrafo(self, texto: str) -> None:
        self.d.add_paragraph(texto)

    def campo(self, rotulo: str, valor: str | None, motivo: str) -> None:
        """Un campo del formulario: «ASUNTO : …», vacío si el operador no lo dio."""
        p = self.d.add_paragraph(rotulo)
        if valor:
            p.add_run(valor)
        else:
            _vacio(p)
            self.huecos.append(motivo)

    def aviso(self, texto: str) -> None:
        """Lo que quien lee el Word debe saber antes de creerlo (086:RF-12), también en la lista de huecos."""
        self.d.add_paragraph('AVISO: ' + re.sub(r'\s*\(\d{3}:RF-\d+\)', '', texto))      # el requisito no es para el cliente
        self.huecos.append(texto)

    def hueco(self, motivo: str) -> None:
        _vacio(self.d.add_paragraph())
        self.huecos.append(motivo)

    def vinieta(self, texto: str) -> None:
        # El modelo de <sitio> no trae «List Bullet»: sin él, las obras salían como
        # párrafos sueltos, sin marca de lista (revisión de CA191, 2026-10-16).
        if self.estilo_lista:
            self.d.add_paragraph(texto, style=self.estilo_lista)
        else:
            self.d.add_paragraph('•	' + texto)

    def imagen(self, ruta: Path | None, que: str, pie: str | None = None) -> None:
        from docx.shared import Cm

        if ruta is None or not Path(ruta).is_file():
            self.hueco(f'imagen de {que}' + (f' ({Path(ruta).name} no existe)' if ruta else ''))
            return
        self.d.add_picture(str(ruta), width=Cm(_ANCHO_FIGURA_CM))
        if pie:
            self.parrafo(pie)

    def tabla(self, cabecera: Sequence[str], filas: Sequence[Sequence[str]]) -> None:
        t = self.d.add_table(rows=1, cols=len(cabecera))
        if self.estilo_tabla:
            t.style = self.estilo_tabla
        for celda, texto in zip(t.rows[0].cells, cabecera):
            celda.text = texto
            for r in celda.paragraphs[0].runs:
                r.bold = True
        for fila in filas:
            for celda, texto in zip(t.add_row().cells, fila):
                celda.text = texto


def _f(valor: float | None, decimales: int) -> str:
    return '' if valor is None else numero(valor, decimales)


def _leyenda(bandas: Sequence[float] | None, que: str) -> str | None:
    """La leyenda de un coloreado con las bandas del perfil (RF-113, RF-114)."""
    if not bandas:
        return None
    tramos = [f'menos de {numero(bandas[0], 0)} %']
    tramos += [f'de {numero(a, 0)} a {numero(b, 0)} %' for a, b in zip(bandas, bandas[1:])]
    tramos.append(f'más de {numero(bandas[-1], 0)} %')
    return f'Leyenda del coloreado por {que}: ' + '; '.join(tramos) + '.'


def _encabezado(e: _Escritor, enc: Encabezado) -> None:
    """Lugar y fecha, asunto y destinatario, como el modelo (RF-22)."""
    e.parrafo(enc.fecha_texto)
    e.campo('ASUNTO\t:\t', enc.asunto, 'asunto del formulario')
    lineas = [x for x in (enc.destinatario or '').split('\n') if x.strip()]
    e.campo('PARA\t:\t', lineas[0] if lineas else None, 'destinatario del formulario')
    for linea in lineas[1:]:
        e.parrafo(f'\t\t{linea}')


def _datos_fuente(e: _Escritor, caso: Caso, rotulo: str, *, perdidas_red: bool = False) -> None:
    """La tabla «Carga Total» de la fuente y de las pérdidas (RF-15)."""
    e.parrafo(rotulo)
    filas = []
    for nombre, p in (('Potencia desde la fuente', caso.fuente),
                      ('Pérdidas de la red' if perdidas_red else 'Pérdidas en las líneas', caso.perdidas)):
        if p is not None:
            filas.append([nombre, _f(p.kw, 2), _f(p.kvar, 2), _f(p.kva, 2), _f(p.fp_pct, 2)])
    e.tabla(['Carga total', 'kW', 'kVAR', 'kVA', 'FP (%)'], filas)
    _nota_de_motor(e, caso)


def _nota_de_motor(e: _Escritor, caso: Caso) -> None:
    """117:RF-24: bajo la tabla, el motor abierto que la calculó, si no fue DIgSILENT."""
    nota = motor_de_tabla(caso)
    if nota:
        e.parrafo(nota)


def _tabla_tension(e: _Escritor, caso: Caso) -> None:
    """Tensión mínima por fase, o una sola trifásica, en % de la nominal (RF-17, RF-18, RF-118)."""
    if caso.tension_min:
        e.tabla(['Caída de tensión', '%', 'Nodo'],
                [['Trifásica' if fase == TRIFASICA else fase, f'{numero(x.valor * 100, 2)} %', x.donde]
                 for fase, x in caso.tension_min.items()])
        _nota_de_motor(e, caso)


def _analisis_tension(e: _Escritor, titulo: str, caso: Caso, imagen: Path | None, estado: str,
                      config: ConfigInforme, tabla: bool = True) -> None:
    e.titulo(titulo)
    leyenda = _leyenda(config.bandas_tension_pct, 'tensión')
    if leyenda:
        e.parrafo(leyenda)
    e.parrafo(redactar_tension(caso, config.limites, config.norma))
    e.imagen(imagen, f'{_NOMBRE_IMAGEN["tension"]} del {estado}')
    if tabla:
        _tabla_tension(e, caso)


def _analisis_carga(e: _Escritor, titulo: str, caso: Caso, imagen: Path | None, estado: str,
                    config: ConfigInforme) -> None:
    e.titulo(titulo)
    leyenda = _leyenda(config.bandas_cargabilidad_pct, 'cargabilidad')
    if leyenda:
        e.parrafo(leyenda)
    e.parrafo(redactar_cargabilidad(caso, config.limites))
    e.imagen(imagen, f'{_NOMBRE_IMAGEN["cargabilidad"]} del {estado}')


def _sin_flujo(e: _Escritor, caso: Caso) -> bool:
    """Si el flujo no convergió, la sección lo dice y no trae valores (RF-24)."""
    if caso.converge:
        return False
    e.parrafo('El flujo de carga no converge: no se obtienen resultados para este escenario.')
    return True


def _guardar(documento, destino: Path, resumen: Mapping[str, Any], sobre: dict[str, Any] | None = None) -> None:
    """Prepara Word y JSON fuera del checkout antes de publicarlos (RF-25, RF-27).

    Con ``sobre`` (086:RF-167), el JSON par lleva lo necesario para reproducir el informe y la huella del contenido de
    este Word; sin él (los módulos del PIDE, que reutilizan esta función), el informe sale como siempre y la
    reproducción dirá que le falta el sobre (086:RF-173).
    """
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    # 086:RF-127: la referencia de soporte del trabajo que lo hizo, en las propiedades del Word y en su JSON par.
    referencia = traza.actual()
    if referencia:
        documento.core_properties.identifier = referencia
        resumen = {**resumen, 'traza': referencia}
    with staging_publicacion(destino) as tmp_docx:
        documento.save(tmp_docx)
        if sobre is not None:
            if 'falta' not in sobre:
                sobre = {**sobre, 'huella_documento': reproduccion_informe.huella_docx(Path(tmp_docx))}
            resumen = {**resumen, reproduccion_informe.CLAVE: sobre}
        # 001:RF-5: el JSON se serializa antes de publicar nada; el Word se publica después.
        write_json_atomic(destino.with_suffix('.json'), resumen)
        os.replace(tmp_docx, destino)


def _rutas(imagenes: Mapping[str, Mapping[str, Path | None]]) -> dict:
    return {k: {i: str(r) if r else None for i, r in v.items()} for k, v in imagenes.items()}


def _limites(config: ConfigInforme, tipo: str) -> None:
    config.modelo(tipo)  # dice qué hay que pedir antes (RF-14)


def _moneda(config: ConfigInforme) -> str:
    """El rótulo de la moneda del perfil; sin ella se dice, para no escribir la de nadie (086:RF-28)."""
    return config.moneda or 'moneda de la empresa'


def _de_la_plantilla(config: ConfigInforme, modelo: Path | None) -> dict[str, Any]:
    """Con qué forma salió el informe y lo que se tomó sin que lo dijera el perfil (086:RF-31, RF-35)."""
    avisos = list(config.avisos_perfil)
    if modelo is None:
        avisos.insert(0, 'La empresa no trae modelo de informe: sale con la plantilla neutra.')
    return {'plantilla': modelo.name if modelo else 'neutra', 'avisos_perfil': avisos}


# --------------------------------------------------------------------------- estudio
def _resumen_obras(etapas: Sequence[Etapa]) -> str:
    nombres = [NOMBRE_ETAPA[x.clave].lower() for x in etapas if x.obras]
    if not nombres:
        return 'las obras de mejora'
    return nombres[0] if len(nombres) == 1 else ', '.join(nombres[:-1]) + ' y ' + nombres[-1]


def _conclusiones(datos: DatosEstudio, rec, config: ConfigInforme) -> list[str]:
    return conclusiones_estudio(list(datos.alimentadores), datos.actual, rec, list(datos.etapas),
                                config.limites, config.norma)


def escribir_informe_estudio(config: ConfigInforme, destino: Path, datos: DatosEstudio) -> list[str]:
    """Escribe el informe de estudio en ``destino`` y su JSON al lado; devuelve los huecos.

    El orden es el del modelo de <sitio> (RF-3), sin el recibo de luz (RF-9).
    """
    _limites(config, 'estudio')
    # 086:RF-167: las entradas tal como llegan, antes de completarlas: la reproducción vuelve a llamar a esta función.
    sobre = reproduccion_informe.sobre('estudio', {'config': config, 'datos': datos})
    config = config.con_bandas()
    enc = datos.encabezado
    modelo = config.modelo('estudio')
    documento = _preparar(modelo, config.rotulos_cabecera,
                          {'numero': datos.numero, 'referencia': enc.asunto})
    e = _Escritor(documento)
    lista = ', '.join(datos.alimentadores)
    _encabezado(e, enc)

    e.titulo('1. ANTECEDENTES')
    antecedentes = list(datos.antecedentes) or ([enc.antecedentes] if enc.antecedentes else [])
    for texto in antecedentes:
        e.parrafo(texto)
    if not antecedentes:
        e.hueco('antecedentes del formulario')

    e.titulo('2. DESCRIPCIÓN')
    for texto in datos.descripcion:
        e.parrafo(texto)
    if not datos.descripcion:
        e.hueco('descripción del formulario')
    actual_img = datos.imagenes.get('actual') or {}
    e.titulo('2.1 VISTA TOPOLÓGICA Y UBICACIÓN')
    e.imagen(actual_img.get('ubicacion'), f'{_NOMBRE_IMAGEN["ubicacion"]} del estado actual')

    e.titulo(f'2.2 ANÁLISIS DE CARGABILIDAD Y CAÍDA DE TENSIÓN DEL ALIMENTADOR {lista} EN ESTADO ACTUAL')
    e.titulo(f'2.2.1 ESCENARIO ACTUAL DEL ALIMENTADOR {lista}')
    if not _sin_flujo(e, datos.actual):
        _datos_fuente(e, datos.actual, 'Datos de la fuente en MD:')
        _bancos(e, datos.bancos, lista)
        _fijas(e, datos.fijas, lista)
        _perfil_tension(e, datos.perfil_tension, lista)
        _analisis_tension(e, '2.2.1.1 ANÁLISIS DE CAÍDA DE TENSIÓN', datos.actual, actual_img.get('tension'),
                          'estado actual', config)
        _analisis_carga(e, '2.2.1.2 ANÁLISIS DE CARGABILIDAD', datos.actual, actual_img.get('cargabilidad'),
                        'estado actual', config)

    etapas = sorted(datos.etapas, key=lambda x: ETAPAS.index(x.clave))
    rec = etapa_recomendada(datos.actual, etapas, config.limites)
    a_ejecutar = obras_a_ejecutar(rec, etapas)
    evaluadas = [x for x in etapas if x.evaluada]
    if not rec.actual_cumple and len(evaluadas) > 1:
        _alternativas(e, datos, evaluadas, rec, a_ejecutar, config, lista)     # RF-128
    elif not rec.actual_cumple and a_ejecutar:
        _proyectado(e, datos, a_ejecutar, config, lista)

    e.titulo('3. CONCLUSIONES Y RECOMENDACIONES')
    for texto in datos.avisos:
        e.aviso(texto)
    obras = {describir_obra(o) for x in a_ejecutar for o in x.obras}
    for texto in _conclusiones(datos, rec, config):
        if texto in obras:
            e.vinieta(texto)
        else:
            e.parrafo(texto)
    # 086:RF-49: en párrafos, porque de aquí sale la conclusión del libro de la empresa (066:RF-12).
    final = a_ejecutar[-1].bajo_limite if a_ejecutar and not rec.actual_cumple else None
    for texto in frases_bajo_limite(final):
        e.parrafo(texto)

    _guardar(documento, destino, {
        'tipo': 'estudio', 'corrida': datos.corrida, 'alimentadores': list(datos.alimentadores), 'numero': datos.numero,
        'bajo_limite': final, 'textos_bajo_limite': frases_bajo_limite(final),
        'encabezado': {**asdict(enc), 'fecha': enc.fecha.isoformat()},
        'actual': asdict(datos.actual), 'etapas': [asdict(x) for x in etapas],
        'recomendada': rec.etapa.clave if rec.etapa else None, 'cumplen': dict(rec.cumplen),
        'obras_propuestas': [x.clave for x in a_ejecutar], 'bancos': [dict(b) for b in datos.bancos],
        'fijas': [dict(f) for f in datos.fijas],
        'perfil_tension': dict(datos.perfil_tension) if datos.perfil_tension else None,
        'imagenes': _rutas(datos.imagenes), 'huecos': e.huecos, **_de_la_plantilla(config, modelo),
    }, sobre)
    return e.huecos


#: Lo que reutilizan los informes de planeamiento (spec 072).
Escritor = _Escritor
guardar_informe = _guardar
preparar_modelo = _preparar


# --------------------------------------------------------------------------- resumen ejecutivo (017:RF-142)
#: Columnas de los resultados principales del resumen: (clave de la fila de 4.2, rótulo, decimales). 115:RF-8: los
#: rótulos de los resultados del flujo, con el nombre y la unidad del catálogo, como en la web y en el plano.
_RESUMEN_RESULTADOS = (('caso', 'Caso', None), ('alimentador', 'Alimentador', None), ('estudio', 'Estudio', None),
                       ('converge', 'Converge', None),
                       ('vm_min', variables_resultado.etiqueta('tension', 'Tensión mínima'), 3),
                       ('vm_min_barra', 'Barra', None),
                       ('vm_max', variables_resultado.etiqueta('tension', 'Tensión máxima'), 3),
                       ('cargabilidad_max', variables_resultado.etiqueta('cargabilidad', 'Cargabilidad máxima'), 1),
                       ('mas_cargado', 'Elemento', None),
                       ('cabecera_kw', variables_resultado.etiqueta('potencia_activa', 'Potencia activa en cabecera'), 1),
                       ('perdidas_kw', variables_resultado.etiqueta('perdidas'), 1), ('violaciones', 'Violaciones', 0))
_RESUMEN_VIOLACIONES = (('caso', 'Caso', None), ('alimentador', 'Alimentador', None), ('estudio', 'Estudio', None),
                        ('tipo', 'Tipo', None), ('elemento', 'Elemento', None), ('valor', 'Valor', 3),
                        ('limite', 'Límite', 3), ('nueva', 'Nueva', None))


def _celda_resumen(valor: Any, decimales: int | None) -> str:
    if valor is None or valor == '':
        return '—'
    if isinstance(valor, bool):
        return 'sí' if valor else 'no'
    if decimales is not None and isinstance(valor, (int, float)):
        return numero(float(valor), decimales)
    return str(valor)


def _filas_resumen(filas: Sequence[Mapping[str, Any]], columnas) -> list[list[str]]:
    return [[_celda_resumen(f.get(k), d) for k, _t, d in columnas] for f in filas]


def _estado_estudio(e: Mapping[str, Any]) -> str:
    if e.get('no_terminado'):
        return 'no terminó en su límite'
    return f"error: {e['error']}" if e.get('error') else 'hecho'


def conclusiones_resumen(resultado: Mapping[str, Any]) -> list[str]:
    """Una frase por caso estudiado, con sus cifras: violaciones, alimentadores, tensión mínima y carga máxima;
    y una por estudio que no terminó o falló (017:RF-142)."""
    from ..aplicacion.estudios_pf import DIFERENCIA

    por_caso: dict[str, list[Mapping[str, Any]]] = {}
    for f in resultado.get('resultados') or []:
        if f.get('caso') != DIFERENCIA:
            por_caso.setdefault(str(f.get('caso')), []).append(f)
    violaciones = resultado.get('violaciones') or []
    frases = []
    for caso, suyas in por_caso.items():
        v = [x for x in violaciones if x.get('caso') == caso]
        alims = sorted({str(x.get('alimentador')) for x in v})
        vm = [f['vm_min'] for f in suyas if isinstance(f.get('vm_min'), (int, float))]
        carga = [f['cargabilidad_max'] for f in suyas if isinstance(f.get('cargabilidad_max'), (int, float))]
        sin_conv = sorted({str(f.get('alimentador')) for f in suyas if f.get('converge') is False})
        if v:
            texto = (f'«{caso}»: {cuenta(len(v), "violación", "violaciones")} de los límites en {cuenta(len(alims), "alimentador", "alimentadores")} '
                     f'({", ".join(alims)})')
        else:
            texto = f'«{caso}»: sin violaciones de los límites'
        if vm:
            texto += f'; tensión mínima {numero(min(vm), 3)} p.u.'
        if carga:
            texto += f'; cargabilidad máxima {numero(max(carga), 1)} %'
        if sin_conv:
            texto += f'; no converge en {", ".join(sin_conv)}'
        frases.append(texto + '.')
    for e in resultado.get('estudios') or []:
        if e.get('error') or e.get('no_terminado'):
            frases.append(f"{e.get('estudio')} en «{e.get('nombre_caso') or e.get('caso')}»: {_estado_estudio(e)}.")
    return frases


def _libro_resumen(destino: Path, resultado: Mapping[str, Any], conclusiones: Sequence[str]) -> Path:
    """El Excel del resumen, con las tablas enteras, sin tope de filas (017:RF-143; 066:RF-1)."""
    from openpyxl import Workbook

    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Resumen'
    hoja.append(['Proyecto', resultado.get('project')])
    hoja.append(['Alimentadores', ', '.join(resultado.get('feeders') or [])])
    hoja.append(['Casos', ', '.join(resultado.get('casos_estudiados') or [])])
    hoja.append([])
    for frase in conclusiones:
        hoja.append([frase])
    for titulo, filas, columnas in (('Resultados', resultado.get('resultados') or [], _RESUMEN_RESULTADOS),
                                    ('Violaciones', resultado.get('violaciones') or [], _RESUMEN_VIOLACIONES)):
        h = libro.create_sheet(titulo)
        h.append([t for _k, t, _d in columnas])
        for f in filas:
            h.append([('sí' if f.get(k) else 'no') if isinstance(f.get(k), bool) else f.get(k)
                      for k, _t, _d in columnas])
    ruta = Path(destino).with_suffix('.xlsx')
    with staging_publicacion(ruta) as tmp:
        libro.save(tmp)
        os.replace(tmp, ruta)
    return ruta


#: Lo que cabe en el cuerpo de una hoja A4 con la cabecera y el pie del modelo, contado como el resumen lo cuenta:
#: cada párrafo, una línea por cada 95 caracteres, y cada fila de tabla, una (017:RF-142).
LINEAS_POR_HOJA = 44
_CARACTERES_POR_LINEA = 95


def _lineas(texto: str) -> int:
    return max(1, -(-len(texto) // _CARACTERES_POR_LINEA))


def _ocupadas(documento) -> int:
    """Las líneas que ya ocupa el cuerpo, contadas como ``LINEAS_POR_HOJA``: así el reparto mide lo escrito, con los
    prefijos que pone el escritor (viñeta, «AVISO:»), y no una estimación aparte."""
    return sum(_lineas(x.text) for x in documento.paragraphs) + sum(len(t.rows) for t in documento.tables)


def _gravedad(v: Mapping[str, Any]) -> float:
    """Cuánto se aparta una violación de su límite, en proporción: la más grave primero, sea por abajo o por arriba."""
    valor, limite = v.get('valor'), v.get('limite')
    if not isinstance(valor, (int, float)) or not isinstance(limite, (int, float)) or not limite:
        return 0.0
    return abs(float(valor) - float(limite)) / abs(float(limite))


_RESUMEN_POR_CASO = ('Caso', 'Violaciones', 'Alimentadores con violación', 'Tensión mínima (p.u.)',
                     'Cargabilidad máxima (%)', 'No converge')


def _filas_por_caso(resultado: Mapping[str, Any]) -> list[list[str]]:
    from ..aplicacion.estudios_pf import DIFERENCIA

    por_caso: dict[str, list[Mapping[str, Any]]] = {}
    for f in resultado.get('resultados') or []:
        if f.get('caso') != DIFERENCIA:
            por_caso.setdefault(str(f.get('caso')), []).append(f)
    filas = []
    for caso, suyas in por_caso.items():
        v = [x for x in resultado.get('violaciones') or [] if x.get('caso') == caso]
        vm = [f['vm_min'] for f in suyas if isinstance(f.get('vm_min'), (int, float))]
        carga = [f['cargabilidad_max'] for f in suyas if isinstance(f.get('cargabilidad_max'), (int, float))]
        sin_conv = sorted({str(f.get('alimentador')) for f in suyas if f.get('converge') is False})
        filas.append([caso, str(len(v)), str(len({str(x.get('alimentador')) for x in v})),
                      numero(min(vm), 3) if vm else '—', numero(max(carga), 1) if carga else '—',
                      ', '.join(sin_conv) or '—'])
    return filas


def escribir_resumen_estudios(destino: Path, resultado: Mapping[str, Any], *, libro: bool = False,
                              modelo: Path | None = None, rotulos: Mapping[str, str] | None = None,
                              tope: int | None = None) -> dict[str, Any]:
    """El resumen ejecutivo de una corrida de 4.2 con lo que guardó, en UNA hoja (017:RF-142, RF-143).

    Decisión del usuario (2026-11-13): «el formato ejecutivo debe llevar del informe modelo solo una hoja». Se escribe
    sobre el informe modelo de la empresa (su cabecera y su pie, con el cuerpo vacío, como los informes de la 017) o,
    sin modelo, sobre la plantilla neutra (086:RF-31). El cuerpo cabe en una página: la ficha, las conclusiones, una
    fila por caso y las violaciones más graves, hasta llenar ``LINEAS_POR_HOJA``; el detalle entero va en el libro, si
    el perfil lo declara, y siempre en los ficheros de la corrida, y se dice cuánto queda fuera. Sirve para cualquier
    proyecto y caso de DIgSILENT: no supone los casos del conversor ni una calibración. ``tope`` limita además las
    violaciones que se muestran.
    """
    casos = list(resultado.get('casos_estudiados') or dict.fromkeys(
        str(x.get('nombre_caso') or x.get('caso')) for x in resultado.get('estudios') or []))
    referencia = f"Resumen ejecutivo de estudios · {resultado.get('project')}"
    e = _Escritor(_preparar(modelo, rotulos or {}, {'referencia': referencia}))
    usadas = sum(_lineas(x.text) for x in e.d.paragraphs)      # lo que el modelo deja en el cuerpo

    def titulo(texto: str) -> None:
        nonlocal usadas
        e.titulo(texto)
        usadas += _lineas(texto)

    def parrafo(texto: str, *, aviso: bool = False) -> None:
        nonlocal usadas
        (e.aviso if aviso else e.parrafo)(texto)
        usadas += _lineas(texto)

    def tabla(cabecera: Sequence[str], filas: Sequence[Sequence[str]]) -> None:
        nonlocal usadas
        e.tabla(cabecera, filas)
        usadas += 1 + len(filas)

    lim = resultado.get('limites') or {}
    titulo('RESUMEN EJECUTIVO DE LOS ESTUDIOS')
    ficha = [['Proyecto de DIgSILENT', str(resultado.get('project') or '—')],
             ['Alimentadores', ', '.join(resultado.get('feeders') or []) or '—'],
             ['Casos estudiados', ', '.join(casos) or '—'],
             ['Estudios', ', '.join(resultado.get('estudios_pedidos') or []) or '—']]
    if lim:
        ficha.append(['Límites', f"tensión {_celda_resumen(lim.get('tension_min_pu'), 3)} a "
                                 f"{_celda_resumen(lim.get('tension_max_pu'), 3)} p.u.; cargabilidad hasta "
                                 f"{_celda_resumen(lim.get('cargabilidad_max_pct'), 1)} %"])
    e.tabla(('Dato', 'Valor'), ficha)
    usadas += 1 + sum(_lineas(a + b) for a, b in ficha)
    if resultado.get('calibrado') is False:
        parrafo('Sin calibración aplicada en el espacio: se estudió cada caso tal como estaba en DIgSILENT.',
                aviso=True)
    if resultado.get('cancelado'):
        parrafo('La corrida se canceló: solo constan los estudios terminados.', aviso=True)
    fallidos = [x for x in resultado.get('estudios') or [] if x.get('error') or x.get('no_terminado')]
    conclusiones = conclusiones_resumen(resultado)
    por_caso = _filas_por_caso(resultado)
    violaciones = sorted(resultado.get('violaciones') or [], key=_gravedad, reverse=True)
    avisos = list(resultado.get('avisos_plan') or [])
    for x in resultado.get('estudios') or []:
        avisos += [a for a in x.get('avisos') or [] if a not in avisos]
    xlsx = _libro_resumen(destino, resultado, conclusiones).name if libro else None
    donde = f'en el libro {xlsx}' if xlsx else 'en los ficheros de la corrida'
    pie = (f"Detalle completo ({len(resultado.get('resultados') or [])} resultados, {len(violaciones)} violaciones, "
           f"{len(avisos)} avisos) {donde}.")
    linea_aviso = (f'Aviso: {avisos[0]}' + (f' (y {len(avisos) - 1} más)' if len(avisos) > 1 else '')) if avisos else ''
    # Lo que va siempre al final (la tabla por caso, el aviso y el pie) se reserva antes de repartir el resto.
    reserva = (_lineas(pie) + (_lineas(linea_aviso) if avisos else 0) + (1 + len(por_caso) if por_caso else 0)
               + 2)                                                       # el título de Conclusiones y el «y N más»
    titulo('Conclusiones')
    libres = max(1, LINEAS_POR_HOJA - _ocupadas(e.d) - reserva)
    mostradas, lineas = [], 0
    for frase in conclusiones or ['La corrida no dejó resultados que resumir.']:
        if mostradas and lineas + _lineas('•	' + frase) > libres // 2:          # la otra mitad, para las violaciones
            break
        mostradas.append(frase)
        lineas += _lineas('•	' + frase)
    for frase in mostradas:
        e.vinieta(frase)
    usadas += lineas
    if len(mostradas) < len(conclusiones):
        parrafo(f'Y {len(conclusiones) - len(mostradas)} conclusiones más {donde}.')
    if por_caso:
        tabla(_RESUMEN_POR_CASO, por_caso)
    final = _lineas(pie) + (_lineas('AVISO: ' + linea_aviso) if avisos else 0)
    if violaciones:
        cupo = max(0, LINEAS_POR_HOJA - _ocupadas(e.d) - final - 2)          # su título y su cabecera
        if tope is not None:
            cupo = min(cupo, tope)
        if cupo:
            titulo('Violaciones más graves')
            tabla([t for _k, t, _d in _RESUMEN_VIOLACIONES], _filas_resumen(violaciones[:cupo], _RESUMEN_VIOLACIONES))
    elif not fallidos:
        parrafo('Ninguna violación de los límites.')
    if avisos:
        parrafo(linea_aviso, aviso=True)
    parrafo(pie)
    sobre = reproduccion_informe.sobre(                                                    # 086:RF-167
        'resumen_estudios', {'resultado': resultado,
                             'opciones': {'libro': libro, 'modelo': modelo, 'rotulos': rotulos, 'tope': tope}},
        libro=Path(destino).with_suffix('.xlsx') if xlsx else None)
    _guardar(e.d, destino, {'tipo': 'resumen_estudios', 'token': resultado.get('token'),
                            'project': resultado.get('project'), 'casos': casos, 'conclusiones': conclusiones,
                            'huecos': e.huecos, 'xlsx': xlsx, 'lineas': _ocupadas(e.d), 'modelo': bool(modelo)}, sobre)
    return {'conclusiones': conclusiones, 'huecos': e.huecos, 'xlsx': xlsx}


def _nodo_banco(b: Mapping[str, Any]) -> str:
    """El nodo de la red de un banco existente, no la barra auxiliar, y la SED más cercana
    si el nodo no es ella (RF-135)."""
    nodo = str(b.get('nodo') or b.get('barra') or '')
    cerca = b.get('sed_cercana')
    if cerca and not nodo.startswith(str(cerca[0])):
        return f'{nodo} (a {numero(cerca[1], 0)} m de la SED {cerca[0]})'
    return nodo


def _utm_texto(utm: Sequence[float] | None) -> str:
    return f'E {numero(utm[0], 1)} / N {numero(utm[1], 1)}' if utm else ''


def _bancos(e: _Escritor, bancos: Sequence[Mapping[str, Any]], lista: str) -> None:
    """Los bancos de condensadores existentes con el nodo donde están (RF-135)."""
    if not bancos:
        e.parrafo(f'El alimentador {lista} no tiene bancos de condensadores en el modelo.')
        return
    servicio = [b for b in bancos if b.get('en_servicio')]
    total = sum(float(b.get('kvar') or 0) for b in servicio)
    e.parrafo(f'El alimentador {lista} cuenta con {len(bancos)} bancos de condensadores existentes '
              f'({len(servicio)} en servicio, {_f(total, 0)} kvar en total), ubicados en los nodos '
              + ', '.join(dict.fromkeys(_nodo_banco(b) for b in bancos)) + ':')
    e.tabla(['Banco', 'Nodo de la red', 'Barra en DIgSILENT', 'kvar', 'Coordenadas (UTM)', 'Estado'],
            [[str(b.get('nombre') or ''), _nodo_banco(b), str(b.get('barra') or ''),
              _f(b.get('kvar'), 0), _utm_texto(b.get('utm')),
              'En servicio' if b.get('en_servicio') else 'Fuera de servicio'] for b in bancos])
    # RF-38: los bancos existentes van en la calibración («Sin proyecto», 015:RF-60), así que
    # la etapa de bancos existentes no es una obra: coincide con el estado actual. En CA191
    # (2026-10-15) los tres bancos ya estaban en servicio.
    fuera = len(bancos) - len(servicio)
    if not fuera:
        e.parrafo('Los bancos existentes ya están en servicio en el estado actual («Sin proyecto»): '
                  'la etapa de bancos existentes coincide con él, y las obras empiezan por los '
                  'bancos propuestos.')
    else:
        e.parrafo(f'{fuera} de los bancos existentes {"está" if fuera == 1 else "están"} fuera de '
                  'servicio en el estado actual y no cuenta' + ('' if fuera == 1 else 'n')
                  + ' en sus resultados.')


def _fijas(e: _Escritor, fijas: Sequence[Mapping[str, Any]], lista: str) -> None:
    """Clientes fijos con su FP real (EA/ERI) y el corregido de la calibración (015:RF-65).

    El usuario, 2026-10-15: «poner factor de potencia real y el corregido en el informe
    modelo». En CA191 los clientes iban de 0,43 a 0,98 y se escribieron a 0,98 por su banco
    propio; el lector tiene que ver los dos valores.
    """
    if not fijas:
        return
    e.parrafo(f'Clientes importantes del alimentador {lista} (cargas fijas de la calibración), '
              'con su factor de potencia real, calculado de su energía activa y reactiva, y '
              'el corregido con que se modelan:')
    e.tabla(['SED', 'Cliente', 'P (kW)', 'FP real', 'FP corregido', 'Q real (kvar)',
             'Q modelada (kvar)'],
            [[str(f.get('sed') or ''), str(f.get('cliente') or ''), _f(f.get('p_kw'), 1),
              _f(f.get('fp_real'), 3), _f(f.get('fp_corregido'), 3), _f(f.get('q_real_kvar'), 1),
              _f(f.get('q_kvar'), 1)] for f in fijas])
    compensados = [f for f in fijas if f.get('compensado')]
    if compensados:
        minimo = min(float(f.get('fp_corregido') or 0) for f in compensados)
        e.parrafo(f'Los {len(compensados)} clientes con factor de potencia real por debajo de '
                  f'{_f(minimo, 2)} se modelan compensados por su banco de condensadores propio '
                  f'hasta {_f(minimo, 2)}: ' + ', '.join(
                      f"{f.get('sed')} ({_f(f.get('fp_real'), 3)} → {_f(f.get('fp_corregido'), 3)})"
                      for f in compensados) + '.')


#: Filas de la troncal en la tabla del perfil: más no se leen en una página.
_FILAS_PERFIL = 15


def _perfil_tension(e: _Escritor, perfil: Mapping[str, Any] | None, lista: str) -> None:
    """El perfil de tensión de la calibración, con el límite del perfil de la empresa (094:RF-3).

    AL299 (2026-11-06): el usuario pidió ver todo el perfil del alimentador para juzgar los bancos; el informe dice de
    dónde a dónde va la troncal, cuál es la mínima y cuántas barras de media quedan bajo el límite.
    """
    puntos = [p for p in (perfil or {}).get('puntos') or [] if p.get('u') is not None]
    if not puntos:
        return
    banda = (perfil or {}).get('banda') or None
    por_barra = {str(p['barra']): p for p in puntos}
    troncal = [por_barra[b] for b in (perfil or {}).get('troncal') or [] if b in por_barra]
    minima = min(puntos, key=lambda p: float(p['u']))
    texto = (f'Perfil de tensión del alimentador {lista} en el estado actual, tras la calibración: '
             f'{len(puntos)} barras de media; la mínima es {_f(minima["u"], 4)} p.u. en {minima["barra"]}, a '
             f'{_f(minima["km"], 2)} km de la cabecera.')
    if troncal:
        texto += (f' Por la troncal, de {_f(troncal[0]["u"], 4)} p.u. en la cabecera a {_f(troncal[-1]["u"], 4)} p.u. '
                  f'a {_f(troncal[-1]["km"], 2)} km.')
    if banda:
        bajo = sum(1 for p in puntos if float(p['u']) < float(banda[0]))
        texto += (f' Con el límite de {_f(banda[0], 2)} a {_f(banda[1], 2)} p.u. del perfil de la empresa, {bajo} de las '
                  f'{len(puntos)} barras de media quedan por debajo.')
    e.parrafo(texto)
    if (perfil or {}).get('aviso'):
        e.aviso(str(perfil['aviso']))
    if troncal:
        paso = max(1, math.ceil(len(troncal) / _FILAS_PERFIL))
        filas = troncal[::paso] + ([troncal[-1]] if (len(troncal) - 1) % paso else [])
        e.tabla(['Barra', 'Distancia a la cabecera (km)', 'Tensión (p.u.)'],
                [[str(p['barra']), _f(p['km'], 2), _f(p['u'], 4)] for p in filas])


def _proyectado(e: _Escritor, datos: DatosEstudio, a_ejecutar: list[Etapa], config: ConfigInforme,
                lista: str) -> None:
    """Escenario proyectado con las obras propuestas y su detalle (RF-30, RF-44 a RF-46)."""
    final = a_ejecutar[-1]
    caso = final.caso
    resumen = _resumen_obras(a_ejecutar)
    imagenes = datos.imagenes.get(final.clave) or {}
    e.titulo(f'2.3 ANÁLISIS DE CARGABILIDAD Y CAÍDA DE TENSIÓN – ESCENARIO CON {resumen.upper()} '
             '– ESTADO PROYECTADO')
    texto = (f'Se realizó una evaluación de flujo de carga en el software DIgSILENT PowerFactory, '
             f'considerando {resumen}.')
    antes, despues = datos.actual.minima, caso.minima if caso.converge else None
    if antes is not None and despues is not None:
        cambio = 'una mejora' if despues.valor > antes.valor else 'una variación'
        texto += (f' Los resultados de la simulación indican {cambio} de la tensión mínima del alimentador '
                  f'{lista}, de {formato_pu(antes.valor)} a {formato_pu(despues.valor)}, según se detalla a continuación:')
    e.parrafo(texto)
    if not _sin_flujo(e, caso):
        _datos_fuente(e, caso, 'Datos de la fuente:')
        _analisis_tension(e, '2.3.1 ANÁLISIS DE CAÍDA DE TENSIÓN', caso, imagenes.get('tension'),
                          'estado proyectado', config)
        _analisis_carga(e, '2.3.2 ANÁLISIS DE CARGABILIDAD', caso, imagenes.get('cargabilidad'),
                        'estado proyectado', config)

    e.titulo(f'2.4 DETALLE DE LAS OBRAS DE MEJORA DEL ALIMENTADOR {lista}')
    n = 0
    for x in a_ejecutar:
        if not x.obras:
            continue
        ordinal = _ORDINALES[n] if n < len(_ORDINALES) else f'{n + 1}.ª'
        n += 1
        e.titulo(f'2.4.{n} {ordinal} ETAPA' + (f' – AÑO {x.anio}' if x.anio else '') + ':')
        for obra in x.obras:
            e.parrafo(describir_obra(obra))
            _trechos(e, obra)
        _frase_de_valle(e, x.obras, x.valle)
    e.titulo(f'2.4.{n + 1} ESCENARIO ACTUAL Y PROYECTADO DEL ALIMENTADOR {lista}')
    e.parrafo(f'ESCENARIO ACTUAL: el alimentador {lista} en su configuración actual.')
    e.imagen((datos.imagenes.get('actual') or {}).get('ubicacion'),
             f'{_NOMBRE_IMAGEN["ubicacion"]} del estado actual')
    e.parrafo(f'ESCENARIO PROYECTADO: el alimentador {lista} con {resumen}.')
    e.imagen(imagenes.get('ubicacion'), f'{_NOMBRE_IMAGEN["ubicacion"]} del estado proyectado')
    # 017:RF-106 ampliada: lo que ocasionan las cargas (en bloque o solas) y si las obras lo corrigen.
    for k, (f, d) in enumerate(sorted((datos.diagnosticos or {}).items()), start=n + 2):
        _diagnostico(e, f'2.4.{k} PROBLEMAS QUE OCASIONAN LAS CARGAS NUEVAS EN {f} Y SU CORRECCIÓN', d)


def _punto(barra: str, sed: Sequence | None) -> str:
    """Una barra con la SED más cercana, que es lo que la cuadrilla reconoce en campo."""
    if sed and not str(barra).startswith(str(sed[0])):
        return f'{barra} (a {numero(sed[1], 0)} m de la SED {sed[0]})'
    return str(barra)


def _trechos(e: _Escritor, obra: Mapping[str, Any]) -> None:
    """Desde dónde hasta dónde va el cambio de conductor, trecho por trecho (RF-132)."""
    trechos = list(obra.get('trechos') or [])
    if not trechos:
        return
    e.tabla(['Trecho', 'Desde (barra)', 'Coordenadas inicio (UTM)', 'Hasta (barra)',
             'Coordenadas fin (UTM)', 'Tramos', 'Longitud (km)', 'Conductor actual', 'Conductor nuevo'],
            [[str(i), _punto(t['desde'], t.get('desde_sed')), _utm_texto(t.get('desde_utm')),
              _punto(t['hasta'], t.get('hasta_sed')),
              _utm_texto(t.get('hasta_utm')), str(len(t['tramos'])), _f(t['km'], 2),
              ', '.join(t.get('actuales') or ()), str(obra.get('conductor') or '')]
             for i, t in enumerate(trechos, 1)])
    for i, t in enumerate(trechos, 1):
        e.parrafo(f'Tramos del trecho {i}, de la cabecera hacia la cola: ' + ', '.join(t['tramos']) + '.')


def _siguen_en_servicio(servicio: Sequence[Mapping[str, Any]]) -> str:
    """Los bancos existentes que siguen en servicio, agrupados por nodo (RF-135)."""
    por_nodo: dict[str, list[float]] = {}
    for b in servicio:
        por_nodo.setdefault(_nodo_banco(b), []).append(float(b.get('kvar') or 0))
    partes = [f'{len(kv)} de {_f(kv[0], 0)} kvar en el nodo {nodo}' if len(kv) > 1 and len(set(kv)) == 1
              else f'{_f(sum(kv), 0)} kvar en el nodo {nodo}' for nodo, kv in por_nodo.items()]
    if len(servicio) == 1:
        return f'Se mantiene en servicio el banco existente: {partes[0]}.'
    return f'Se mantienen en servicio los {len(servicio)} bancos existentes: ' + '; '.join(partes) + '.'


def _que_se_resalta(hasta: Sequence[Etapa], hay_existentes: bool) -> str:
    """El pie del plano de una alternativa, con lo que de verdad lleva (RF-133): la
    alternativa de solo bancos no tiene conductor nuevo que resaltar."""
    tipos = {o.get('tipo') for x in hasta for o in x.obras}
    partes = []
    if 'conductor' in tipos:
        partes.append('los tramos con el conductor nuevo en trazo grueso, con su inicio y su fin')
    if 'banco' in tipos:
        partes.append('los bancos de condensadores nuevos (triángulo lleno)')
    if hay_existentes:
        partes.append('los bancos existentes (triángulo hueco)')
    if not partes:
        return 'el alimentador con sus obras'
    return 'se señalan ' + (partes[0] if len(partes) == 1 else ', '.join(partes[:-1]) + ' y ' + partes[-1])


def _frase_de_valle(e: _Escritor, obras: Sequence[Mapping[str, Any]], valle: Mapping[str, Any] | None) -> None:
    """La tensión en valle de una obra, bancos o proyecto, o que no se comprobó: nunca que cumple
    (073:RF-32, RF-40)."""
    if obras:
        frase = frase_valle(valle)
        e.parrafo(f'{frase[0].upper()}{frase[1:]}.')


def _bancos_nuevos(e: _Escritor, obras: Sequence[Mapping[str, Any]]) -> None:
    nuevos = [o for o in obras if o.get('tipo') == 'banco']
    if nuevos:
        e.tabla(['Banco nuevo', 'Nodo', 'kvar'],
                [[str(i), str(o['nodo']), _f(o['kvar'], 0)] for i, o in enumerate(nuevos, 1)])


def _alternativas(e: _Escritor, datos: DatosEstudio, evaluadas: list[Etapa], rec, a_ejecutar: list[Etapa],
                  config: ConfigInforme, lista: str) -> None:
    """Una sección por alternativa, el cuadro comparativo y el detalle de la recomendada
    (RF-128 a RF-135). Cada alternativa suma la anterior (RF-32)."""
    e.titulo('2.3 ALTERNATIVAS DE SOLUCIÓN')
    e.parrafo(f'Para superar la mala calidad del servicio en el alimentador {lista} se evaluaron '
              f'{len(evaluadas)} alternativas con flujo de carga en el software DIgSILENT PowerFactory; '
              'cada una incluye las obras de la anterior:')
    for i, x in enumerate(evaluadas, 1):
        e.vinieta(f'Alternativa {i}: {NOMBRE_ETAPA[x.clave].lower()}.')
    servicio = [b for b in datos.bancos if b.get('en_servicio')]
    for i, x in enumerate(evaluadas, 1):
        caso = x.caso
        img = datos.imagenes.get(x.clave) or {}
        nombre = NOMBRE_ETAPA[x.clave].upper()
        e.titulo(f'2.3.{i} ALTERNATIVA {i}: {nombre}')
        e.titulo(f'2.3.{i}.1 OBRAS')
        if i > 1:
            e.parrafo(f'Incluye las obras de la alternativa {i - 1} y, además:')
        for obra in x.obras:
            e.vinieta(describir_obra(obra))
        _bancos_nuevos(e, x.obras)
        for obra in x.obras:
            _trechos(e, obra)
        if any(o.get('tipo') == 'banco' for o in x.obras) and servicio:
            e.parrafo(_siguen_en_servicio(servicio))
        e.titulo(f'2.3.{i}.2 PLANO DE LA ALTERNATIVA {i}')
        resaltado = _que_se_resalta(evaluadas[:i], bool(servicio))
        e.imagen(img.get('ubicacion'), f'plano de la alternativa {i}',
                 f'Plano de la alternativa {i}: {resaltado}.')
        if img.get('detalle'):                                                  # RF-133
            e.imagen(img.get('detalle'), f'detalle de las obras de la alternativa {i}',
                     f'Detalle de la zona de las obras de la alternativa {i}: {resaltado}.')
        if _sin_flujo(e, caso):
            continue
        _datos_fuente(e, caso, 'Datos de la fuente:')
        _analisis_tension(e, f'2.3.{i}.3 ANÁLISIS DE CAÍDA DE TENSIÓN', caso, img.get('tension'),
                          f'alternativa {i}', config)
        _analisis_carga(e, f'2.3.{i}.4 ANÁLISIS DE CARGABILIDAD', caso, img.get('cargabilidad'),
                        f'alternativa {i}', config)
        e.parrafo(resumen_alternativa(i, x, config.limites))
        _frase_de_valle(e, x.obras, x.valle)

    if datos.alternativas_escalera:                                             # 042:RF-58
        e.titulo('2.3.A ALTERNATIVAS DE SOLUCIÓN POR EVALUACIÓN ECONÓMICA')
        e.parrafo('De menor a mayor costo anual; todas cumplen con la máxima en DIgSILENT:')
        cabecera, filas_eco = filas_alternativas_escalera(datos.alternativas_escalera)
        e.tabla(cabecera, filas_eco)
        for nota in notas_alternativas_escalera(datos.alternativas_escalera):   # 042:RF-67
            e.parrafo(nota)
    e.titulo(f'2.4 CUADRO COMPARATIVO DE LAS ALTERNATIVAS DEL ALIMENTADOR {lista}')     # RF-134
    filas = []
    for nombre, caso in [('Estado actual', datos.actual)] + [
            (f'Alternativa {i}', x.caso) for i, x in enumerate(evaluadas, 1)]:
        if caso is None or not caso.converge:
            filas.append([nombre, 'no converge', '', '', '', '', 'No'])
            continue
        m = caso.minima
        filas.append([nombre, _f(m.valor if m else None, 3), m.donde if m else '',
                      _f(caso.cargabilidad_max.valor if caso.cargabilidad_max else None, 1),
                      _f(caso.trafo_max.valor if caso.trafo_max else None, 1),
                      _f(caso.perdidas.kw if caso.perdidas else None, 1),
                      'Sí' if caso.cumple(config.limites) else 'No'])
    e.tabla(['Escenario', 'Tensión mínima (p.u.)', 'Nodo', 'Cargabilidad máx. tramos (%)',
             'Cargabilidad máx. transformadores (%)', 'Pérdidas (kW)', 'Cumple'], filas)
    if rec.etapa is not None:
        n = evaluadas.index(rec.etapa) + 1
        e.parrafo(f'Se recomienda la alternativa {n} ({NOMBRE_ETAPA[rec.etapa.clave].lower()}), la '
                  'primera que cumple la banda de tensión y el umbral de cargabilidad.')
    else:
        e.parrafo('Ninguna de las alternativas evaluadas cumple la banda de tensión y el umbral de '
                  'cargabilidad: se requieren obras adicionales.')

    e.titulo(f'2.5 DETALLE DE LAS OBRAS DE MEJORA DEL ALIMENTADOR {lista}')
    n = 0
    for x in a_ejecutar:
        if not x.obras:
            continue
        ordinal = _ORDINALES[n] if n < len(_ORDINALES) else f'{n + 1}.ª'
        n += 1
        e.titulo(f'2.5.{n} {ordinal} ETAPA' + (f' – AÑO {x.anio}' if x.anio else '') + ':')
        for obra in x.obras:
            e.parrafo(describir_obra(obra))
    final = a_ejecutar[-1] if a_ejecutar else evaluadas[-1]
    e.titulo(f'2.5.{n + 1} ESCENARIO ACTUAL Y PROYECTADO DEL ALIMENTADOR {lista}')
    e.parrafo(f'ESCENARIO ACTUAL: el alimentador {lista} en su configuración actual.')
    e.imagen((datos.imagenes.get('actual') or {}).get('ubicacion'),
             f'{_NOMBRE_IMAGEN["ubicacion"]} del estado actual')
    e.parrafo(f'ESCENARIO PROYECTADO: el alimentador {lista} con la alternativa '
              f'{evaluadas.index(final) + 1} ({NOMBRE_ETAPA[final.clave].lower()}).')
    e.imagen((datos.imagenes.get(final.clave) or {}).get('ubicacion'),
             f'{_NOMBRE_IMAGEN["ubicacion"]} del estado proyectado')


# --------------------------------------------------------------------------- factibilidad
#: Cuántas barras bajas se listan; el resto se resume en una frase (el JSON del informe las trae todas).
MAX_BARRAS_DIAGNOSTICO = 15

_ESTADO = {'corregido': 'Corregido', 'sigue': 'Sigue', None: 'Sin «Con proyecto»'}


def _pu(v: float | None) -> str:
    return '—' if v is None else numero(v, 3)


def _pct(v: float | None) -> str:
    return '—' if v is None else numero(v, 1)


def _diagnostico(e: _Escritor, titulo: str, d: Mapping[str, Any] | None) -> None:
    """Lo que ocasiona la carga nueva, comparado con «Sin proyecto», y su estado con las obras (017:RF-106 ampliada).

    Usuario (2026-11-13): el diagnóstico de «Sin proyecto», con cargas y con proyecto se recoge en el informe para ver
    si las obras de verdad corrigen lo que la carga ocasiona: barras con caída de tensión y trechos sobrecargados.
    """
    if d is None:          # un informe sin diagnóstico (de antes, o sin los flujos de 4.2) no lleva la sección
        return
    e.titulo(titulo)
    if not d.get('evaluado'):
        e.hueco('diagnóstico de la carga: falta el flujo de «Cargas nuevas» de 4.2')
        return
    tension, sobre, trechos = d['tension'], d['sobrecargas'], d['trechos']
    umin = d['tension_min']
    e.tabla(['Concepto', 'Sin proyecto', 'Con las cargas, sin obras', 'Con proyecto'], [
        ['Tensión mínima (p.u.)', _pu(umin.get('sin')), _pu(umin.get('cargas')), _pu(umin.get('con'))],
        ['Barras bajo el límite que ocasiona la carga', '0', str(len(tension['provocadas'])),
         '—' if not d.get('con_proyecto') else str(sum(1 for f in tension['provocadas'] if f['estado'] == 'sigue'))],
        ['Tramos sobrecargados que ocasiona la carga', '0', str(len(sobre['provocadas'])),
         '—' if not d.get('con_proyecto') else str(sum(1 for f in sobre['provocadas'] if f['estado'] == 'sigue'))],
        ['Problemas que ya existían sin la carga', str(len(tension['previas']) + len(sobre['previas'])),
         str(len(tension['previas']) + len(sobre['previas'])), '—'],
    ])
    if tension['provocadas']:
        e.parrafo('Barras que la carga deja bajo el límite de tensión, de la más baja a la más alta:')
        e.tabla(['Barra', 'Sin proyecto (p.u.)', 'Con las cargas (p.u.)', 'Con proyecto (p.u.)', 'Estado'],
                [[f['barra'], _pu(f['sin']), _pu(f['cargas']), _pu(f['con']), _ESTADO[f['estado']]]
                 for f in tension['provocadas'][:MAX_BARRAS_DIAGNOSTICO]])
        resto = len(tension['provocadas']) - MAX_BARRAS_DIAGNOSTICO
        if resto > 0:
            e.parrafo(f'Y {resto} barras más, con tensiones más altas que las listadas.')
    if trechos:
        e.parrafo('Trechos sobrecargados por la carga, desde la cabecera hacia la cola:')
        e.tabla(['Desde', 'Hasta', 'Longitud (km)', 'Carga máxima (%)', 'Estado'],
                [[t['desde'], t['hasta'], numero(t['km'], 3), _pct(t['carga_max']), _ESTADO[t['estado']]]
                 for t in trechos])
    elif sobre['provocadas']:
        e.tabla(['Elemento', 'Sin proyecto (%)', 'Con las cargas (%)', 'Con proyecto (%)', 'Estado'],
                [[f['elemento'], _pct(f['sin']), _pct(f['cargas']), _pct(f['con']), _ESTADO[f['estado']]]
                 for f in sobre['provocadas']])
    if not tension['provocadas'] and not sobre['provocadas']:
        e.parrafo('La carga nueva no ocasiona barras bajo el límite de tensión ni tramos sobrecargados.')


def escribir_informe_factibilidad(config: ConfigInforme, destino: Path, datos: DatosFactibilidad) -> list[str]:
    """Escribe el informe de factibilidad en ``destino`` y su JSON al lado; devuelve los huecos.

    El orden es el de RF-106, el del modelo EMAPICA.
    """
    _limites(config, 'factibilidad')
    sobre = reproduccion_informe.sobre('factibilidad', {'config': config, 'datos': datos})     # 086:RF-167
    config = config.con_bandas()
    enc, s = datos.encabezado, datos.solicitud
    modelo = config.modelo('factibilidad')
    documento = _preparar(modelo, config.rotulos_cabecera,
                          {'numero': datos.numero, 'referencia': enc.asunto})
    e = _Escritor(documento)
    alimentador = s.alimentador if s else ''
    _encabezado(e, enc)

    e.titulo('1. ANTECEDENTES')
    if s is None:
        e.hueco('datos de la solicitud del formulario')
    else:
        for texto in antecedentes_factibilidad(s):
            if not datos.incluir_transformador_set and texto.startswith('El transformador de la SET '):
                continue
            e.parrafo(texto)
        if s.potencia_actual_kw is not None:
            incremento = s.potencia_kw - s.potencia_actual_kw
            e.parrafo(f'Ampliación de {s.potencia_actual_kw:g} kW a {s.potencia_kw:g} kW '
                      f'({incremento:+g} kW).')
        if s.nis:
            e.parrafo(f'Suministro NIS {s.nis}.')

    e.titulo('2. DESCRIPCIÓN')
    if s is None or not datos.fuentes:
        e.hueco('fuentes de información del análisis')
    else:
        for texto in descripcion_factibilidad(s, list(datos.fuentes)):
            e.parrafo(texto)
    for texto in datos.observaciones:
        e.parrafo(texto)
    actual_img = datos.imagenes.get('actual') or {}
    proy_img = datos.imagenes.get('proyectado') or {}
    e.titulo('2.1 VISTA TOPOLÓGICA Y UBICACIÓN')
    e.imagen(proy_img.get('ubicacion'), 'ubicación del cliente nuevo')

    e.titulo(f'2.2 ANÁLISIS DE CARGABILIDAD Y CAÍDA DE TENSIÓN DEL ALIMENTADOR {alimentador} EN ESTADO ACTUAL'
             .replace('  ', ' '))
    e.titulo(f'2.2.1 ESCENARIO ACTUAL DEL ALIMENTADOR {alimentador}'.rstrip())
    if not _sin_flujo(e, datos.actual):
        _datos_fuente(e, datos.actual, 'Datos de la fuente en MD:',
                      perdidas_red=datos.perdidas_instantaneas)
        _analisis_tension(e, '2.2.1.1 ANÁLISIS DE CAÍDA DE TENSIÓN', datos.actual, actual_img.get('tension'),
                          'estado actual', config)
        _analisis_carga(e, '2.2.1.2 ANÁLISIS DE CARGABILIDAD', datos.actual, actual_img.get('cargabilidad'),
                        'estado actual', config)

    if datos.cargas is not None:
        e.titulo('2.2.2 ESTADO PROYECTADO SIN OBRAS')
        if not datos.cargas.converge:
            e.parrafo('No converge / no evaluable sin obras. No se presentan tensiones, '
                      'cargabilidades, potencias de flujo o pérdidas de esta referencia.')
            imagen = (datos.imagenes.get('cargas') or {}).get('ubicacion')
            if imagen is not None:
                e.imagen(imagen, 'esquema topológico georreferenciado de la referencia sin obras',
                         'Esquema topológico georreferenciado: enlaces simplificados entre terminales '
                         'del mismo caso, sin resultados eléctricos. No representa corredores ni un plano conforme a obra.')
        else:
            _datos_fuente(e, datos.cargas, 'Datos de la fuente en MD:',
                          perdidas_red=datos.perdidas_instantaneas)
            carga_img = datos.imagenes.get('cargas') or {}
            _analisis_tension(e, '2.2.2.1 ANÁLISIS DE CAÍDA DE TENSIÓN', datos.cargas,
                              carga_img.get('tension'), 'estado proyectado sin obras', config)
            _analisis_carga(e, '2.2.2.2 ANÁLISIS DE CARGABILIDAD', datos.cargas,
                            carga_img.get('cargabilidad'), 'estado proyectado sin obras', config)
    if datos.cola_conexion:
        e.titulo('2.2.3 CARGAS EN ESPERA DE CONEXIÓN, SIN OBRAS')                     # 063:RF-56
        for texto in desarrollo_cola(datos.cola_conexion):
            e.parrafo(texto)
    e.titulo('2.3 ESTADO PROYECTADO CON OBRAS' if datos.cargas is not None
             else '2.3 ESTADO PROYECTADO')
    if datos.ficha_punto:
        e.parrafo('Datos documentales del punto de diseño (ficha del solicitante):')
        e.tabla(['Pcc (MVA)', 'UTM X (m)', 'UTM Y (m)'],
                [[str(datos.ficha_punto.get(k, '')) for k in ('pcc_mva', 'utm_x', 'utm_y')]])
    if datos.obras:
        # 063:RF-53: el nodo de cada banco y el inicio y el final de cada tramo (063:RF-31).
        e.parrafo('Obras evaluadas en este estado:')
        for obra in datos.obras:
            e.parrafo(describir_obra(obra))
            _trechos(e, obra)
        _frase_de_valle(e, datos.obras, datos.valle)
    proyectado = datos.proyectado
    if not _sin_flujo(e, proyectado):
        _datos_fuente(e, proyectado, 'Datos de la fuente en MD:',
                      perdidas_red=datos.perdidas_instantaneas)
        e.titulo('2.3.1 ANÁLISIS DE CAÍDA DE TENSIÓN')
        e.parrafo('Datos en el punto de diseño:')
        p = datos.punto_diseno
        if p:
            if (s is not None and s.potencia_actual_kw is not None
                    and p.get('kw') is not None and p.get('kvar') is not None):
                e.parrafo(f'Las potencias y la corriente de este bloque corresponden al incremento '
                          f'modelado de {p["kw"]:g} kW y {p["kvar"]:g} kvar. '
                          f'Se distinguen de la potencia total solicitada de {s.potencia_kw:g} kW '
                          f'y de los {s.potencia_actual_kw:g} kW existentes.')
            e.tabla(['Vp.u.', 'kVLL', 'kVLN', 'i (A)', 'kVA', 'kW', 'kVAR'],
                    [[_f(p.get('u_pu'), 3), _f(p.get('kv_ll'), 2), _f(p.get('kv_ln'), 2), _f(p.get('i_a'), 1),
                      _f(p.get('kva'), 0), _f(p.get('kw'), 0), _f(p.get('kvar'), 0)]])
        else:
            e.hueco('datos en el punto de diseño')
        e.titulo('2.3.2 CARGA PARA CONSIDERAR:')
        if datos.solicitudes_vigentes:
            e.parrafo(SOLICITUDES_VIGENTES)
        _analisis_tension(e, '2.3.3 ANÁLISIS DE CAÍDA DE TENSIÓN EN EL ESTADO PROYECTADO', proyectado,
                          proy_img.get('tension'), 'estado proyectado', config, tabla=False)
        _analisis_carga(e, '2.3.4 ANÁLISIS DE CARGABILIDAD', proyectado, proy_img.get('cargabilidad'),
                        'estado proyectado', config)
        _tabla_tension(e, proyectado)
        _diagnostico(e, '2.3.5 PROBLEMAS QUE OCASIONA LA CARGA Y SU CORRECCIÓN', datos.diagnostico)

    _perdidas(e, datos, config, alimentador)

    e.titulo('2.5 ANÁLISIS DEL TRANSFORMADOR DE POTENCIA')
    d = datos.devanado
    if not datos.incluir_transformador_set:
        e.parrafo('Alcance: evaluación de la conexión en media tensión. La evaluación del '
                  'transformador de transmisión no forma parte de este informe.')
    elif s is None:
        e.hueco('datos de la SET del formulario')
    else:
        e.parrafo(texto_transformador(s, d, datos.caso_transmision, config.proyecto_transmision or ''))
        pie = None
        if d is not None and d.con_pct is not None:
            pie = (f'Figura 1: Cargabilidad de {numero(d.con_pct, 2)} % en el devanado de '
                   f'{numero(d.kv, 0) if float(d.kv).is_integer() else numero(d.kv, 1)} kV de la SET '
                   f'{s.set_nombre} – {s.transformador}')
        e.imagen((datos.imagenes.get('transformador') or {}).get('cargabilidad'),
                 'cargabilidad del transformador de la SET', pie)

    e.titulo('3. CONCLUSIONES')
    for texto in datos.avisos:
        e.aviso(texto)
    conexion = None
    if datos.cargas is not None:
        from .informes import Veredicto, conclusion_factibilidad

        conexion = conclusion_factibilidad(datos.actual, datos.cargas,
                                           proyectado if datos.con_obras else None, config.limites,
                                           con_proyecto_verificado=datos.con_proyecto_verificado,
                                           bajo_limite=datos.bajo_limite)
        excesos = [] if conexion.factible else list(conexion.violaciones)
        if not conexion.factible:
            excesos += [f'Requiere corregir el elemento {n}.' for n in conexion.elementos]
        transmision = (veredicto_factibilidad(proyectado, [d] if d else None, config.limites,
                                              actual=datos.actual, bajo_limite=datos.bajo_limite)
                       if datos.incluir_transformador_set else None)
        if transmision is not None:
            excesos += list(transmision.excesos)
        veredicto = Veredicto(conexion.factible and (transmision is None or transmision.factible),
                              tuple(dict.fromkeys(excesos)))
    else:
        veredicto = veredicto_factibilidad(proyectado, [d] if d else None, config.limites,
                                           exigir_transformador=datos.incluir_transformador_set,
                                           actual=datos.actual, bajo_limite=datos.bajo_limite)
    if datos.aviso_cliente:
        e.hueco(datos.aviso_cliente)
    from .informes import frases_diagnostico

    for texto in frases_diagnostico(datos.diagnostico):                    # 017:RF-106 ampliada
        e.parrafo(texto)
    if s is None:
        e.hueco('conclusiones: faltan los datos de la solicitud')
    elif conexion is not None:
        textos = {
            'sin_obras': 'La conexión es factible sin obras: el estado actual y el proyectado '
                         'sin obras cumplen los límites evaluados.',
            'con_obras': 'La conexión es factible con las obras evaluadas, una vez ejecutadas y '
                        'verificadas en campo.',
            # 086:RF-50: la obra basta para la carga, y el alimentador no queda con toda su tensión en la banda.
            'con_obras_deficit': 'La obra basta para la carga analizada: la conexión es factible con las obras '
                                 'evaluadas, una vez ejecutadas y verificadas en campo. El alimentador sigue con '
                                 f'barras bajo el límite de {formato_pu(config.limites.tension_min_pu)}, que se '
                                 'indican a continuación y que esta obra no resuelve.',
            'con_obras_verificadas':'La conexión es viable con las obras evaluadas y la configuración '
                                    'nativamente verificada. La referencia completa sin obras no converge '
                                    'y no es evaluable eléctricamente; esta viabilidad queda condicionada '
                                    'a ejecutar y verificar las obras en campo y conservar la operación estudiada.',
            'requiere_refuerzo': 'La conexión no es factible sin refuerzo: se requiere corregir '
                                'las violaciones de tensión o cargabilidad identificadas.',
            'obras_insuficientes': 'Las obras evaluadas son insuficientes: la conexión no puede '
                                  'aprobarse con la configuración estudiada.',
            'no_converge': 'La evaluación no permite aprobar la conexión: al menos un caso no converge.',
        }
        e.parrafo(textos[conexion.clave])
        if conexion.factible:
            for obra in datos.obras:                                                  # 063:RF-53
                e.parrafo(describir_obra(obra))
            for texto in conexion.violaciones:
                e.parrafo(f'Motivo de las obras: {texto}')
        for texto in frases_bajo_limite(datos.bajo_limite):                           # 086:RF-48, RF-49
            e.parrafo(texto)
        if conexion.factible and not veredicto.factible:
            e.parrafo('La aceptación integral queda pendiente por los incumplimientos del '
                      'transformador de transmisión que se detallan a continuación.')
        for texto in veredicto.excesos:
            e.parrafo(texto)
        if datos.cola_conexion:
            e.parrafo(conclusion_cola(datos.cola_conexion))                           # 063:RF-56
        e.titulo('3.1 RESULTADOS DE CADA CASO')                                       # 063:RF-54
        for texto in conclusiones_por_caso(datos.actual, datos.cargas, proyectado, config.limites,
                                           nominal_kw=datos.nominal_kw):
            e.parrafo(texto)
        for texto in datos.notas_casos:
            e.parrafo(texto)
        if datos.resumen_obras:
            e.parrafo('Obras del estado Con proyecto:')
            for texto in datos.resumen_obras:
                e.parrafo(texto)
        e.titulo('3.2 DEMANDA DE LOS ALIMENTADORES ANTES Y DESPUÉS DEL PROYECTO')     # 063:RF-55
        antes = datos.demanda_antes or fuentes_del_caso(datos.actual, alimentador)
        despues = datos.demanda_despues or fuentes_del_caso(proyectado, alimentador)
        if antes and despues:
            filas, textos = demanda_antes_despues(antes, despues)
            e.tabla(['Fuente', 'Antes (kW)', 'Antes (kvar)', 'Después (kW)', 'Después (kvar)',
                     'Variación (kW)', 'Variación (%)'], filas)
            for texto in textos:
                e.parrafo(texto)
        else:
            e.parrafo('No se compara la demanda antes y después: falta un flujo convergido.')
        if datos.demanda_alimentadores:
            filas, textos = demanda_por_alimentador(datos.demanda_alimentadores)
            e.parrafo('Demanda atendida en la zona de cada alimentador, por su cabecera y por las '
                      'salidas de la SET nueva:')
            e.tabla(['Alimentador', 'Antes (kW)', 'Después por cabecera (kW)', 'Después por SET nueva (kW)',
                     'Después total (kW)', 'Variación (kW)', 'Cargas nuevas (kW)'], filas)
            for texto in textos:
                e.parrafo(texto)
    else:
        for texto in conclusiones_factibilidad(s, veredicto, datos.codigo_punto or '', d, bajo_limite=datos.bajo_limite):
            e.parrafo(texto)
        for texto in frases_bajo_limite(datos.bajo_limite):                           # 086:RF-48, RF-49
            e.parrafo(texto)

    def resumen_caso(caso):
        if caso is None:
            return None
        datos_caso = asdict(caso)
        if not caso.converge:
            datos_caso.update(fuente=None, perdidas=None, tension_min={}, tension_max=None,
                              cargabilidad_max=None, trafo_max=None, nodos_fuera=None, tramos_sobre=None)
        return datos_caso

    _guardar(documento, destino, {
        'tipo': 'factibilidad', 'corrida': datos.corrida, 'numero': datos.numero,
        'encabezado': {**asdict(enc), 'fecha': enc.fecha.isoformat()},
        'solicitud': ({**asdict(s), 'fecha_solicitud': s.fecha_solicitud.isoformat()} if s else None),
        'actual': resumen_caso(datos.actual), 'proyectado': resumen_caso(proyectado),
        'cargas': resumen_caso(datos.cargas),
        'con_proyecto_verificado': datos.con_proyecto_verificado,
        'bajo_limite': datos.bajo_limite, 'textos_bajo_limite': frases_bajo_limite(datos.bajo_limite),
        'queda_deficit': queda_deficit(datos.bajo_limite),
        'conclusion_conexion': asdict(conexion) if conexion is not None else None,
        'ficha_punto': dict(datos.ficha_punto),
        'incluir_transformador_set': datos.incluir_transformador_set,
        'perdidas_instantaneas': datos.perdidas_instantaneas,
        'observaciones': list(datos.observaciones),
        'punto_diseno': dict(datos.punto_diseno or {}), 'codigo_punto': datos.codigo_punto,
        'perdidas': {'actual': asdict(datos.perdidas_actual) if datos.perdidas_actual else None,
                     'proyectado': asdict(datos.perdidas_proyectado) if datos.perdidas_proyectado else None},
        'libro': asdict(datos.libro) if datos.libro else None,
        'transformador': asdict(d) if d else None, 'factible': veredicto.factible,
        'excesos': list(veredicto.excesos), 'imagenes': _rutas(datos.imagenes), 'huecos': e.huecos,
        **_de_la_plantilla(config, modelo),
    }, sobre)
    return e.huecos


def _perdidas(e: _Escritor, datos: DatosFactibilidad, config: ConfigInforme, alimentador: str) -> None:
    """Pérdidas reconocidas del libro y pérdidas de cada estado (RF-54 a RF-64)."""
    e.titulo('2.4 ANÁLISIS DE PÉRDIDAS TÉCNICAS')
    regulador = f' reconocido por {config.regulador}' if config.regulador else ' reconocido'
    e.parrafo(f'Porcentajes de pérdidas por sistema eléctrico{regulador}.')
    libro = datos.libro
    e.tabla(['Alimentador', 'Nombre sist. eléct.', 'Código sist. eléct.', 'Pérdidas téc. kW (%)',
             'Pérdidas téc. kWh (%)'],
            [[alimentador, (libro.sistema_electrico or '') if libro else '',
              (libro.codigo_sistema or '') if libro else '',
              _f(libro.reconocido_kw_pct if libro else None, 2),
              _f(libro.reconocido_kwh_pct if libro else None, 2)]])
    if libro is None:
        e.huecos.append('libro de pérdidas de la empresa')
    else:
        e.huecos.extend(libro.faltan)
    if datos.perdidas_instantaneas:
        filas = []
        for nombre, caso in (('Estado actual', datos.actual), ('Con cargas, sin obras', datos.cargas),
                              ('Con proyecto', datos.proyectado)):
            if caso is None:
                continue
            if not caso.converge:
                filas.append([nombre + ' — No converge', 'N/C', 'N/C', 'N/C', 'N/C'])
                continue
            fuente, perdidas = caso.fuente, caso.perdidas
            pct = (100 * perdidas.kw / fuente.kw
                   if fuente is not None and perdidas is not None and fuente.kw > 0 else None)
            filas.append([nombre, _f(fuente.kw if fuente else None, 2),
                          _f(perdidas.kw if perdidas else None, 2),
                          _f(perdidas.kvar if perdidas else None, 2), _f(pct, 2)])
        e.tabla(['Escenario', 'Inyección neta total (kW)', 'Pérdidas activas (kW)',
                 'Pérdidas reactivas (kvar)', 'Pérdidas activas (%)'], filas)
        e.parrafo('Se muestran balances instantáneos calculados con inyecciones y consumos efectivos.')
        if datos.perdidas_actual is None or datos.perdidas_proyectado is None:
            e.parrafo('No se anualizan las pérdidas ni se atribuyen costos sin una '
                      'curva y un precio de energía verificados para este alcance.')
            return
        # 063:RF-57: con el factor de carga medido sí hay curva: la anual, con el precio del libro.
        e.parrafo('Pérdidas anuales de cada estado, con el factor de carga de la medición y el precio de compra del libro.')
        filas = [[nombre, _f(p.maxima_kw, 2), _f(p.energia_kwh, 2), _f(p.perdidas_kwh, 2), f'{numero(p.perdidas_pct, 2)} %',
                  _f(p.no_reconocida_soles, 2)]
                 for nombre, p in (('Estado actual', datos.perdidas_actual), ('Con proyecto', datos.perdidas_proyectado))]
        e.tabla(['', 'MD kW', 'MD kWh', 'Pérdidas téc. kWh - año', 'Pérdidas téc. kWh (%)',
                 f'Pérdida/año no reconocida ({_moneda(config)})'], filas)
        return
    e.parrafo('Pérdidas obtenidas en los escenarios del alimentador.')
    filas = []
    for nombre, p in (('ESTADO ACTUAL', datos.perdidas_actual), ('ESTADO PROYECTADO', datos.perdidas_proyectado)):
        if p is None:
            e.huecos.append(f'pérdidas del {nombre.lower()}')
            filas.append([f'{nombre} {alimentador}'.strip(), '', '', '', '', ''])
            continue
        filas.append([f'{nombre} {alimentador}'.strip(), _f(p.maxima_kw, 2), _f(p.energia_kwh, 2),
                      _f(p.perdidas_kwh, 2), f'{numero(p.perdidas_pct, 2)} %', _f(p.no_reconocida_soles, 2)])
    e.tabla(['', 'MD kW', 'MD kWh', 'Pérdidas téc. kWh - año', 'Pérdidas téc. kWh (%)',
             f'Pérdida/año no reconocida ({_moneda(config)})'], filas)


def escribir_resumen_caso(destino: Path, datos: Mapping[str, Any], *, project: str, libro: bool = False,
                          modelo: Path | None = None, rotulos: Mapping[str, str] | None = None) -> dict[str, Any]:
    """El resumen ejecutivo de un caso (017:RF-144 a RF-149): la ficha, las conclusiones y la tabla por alimentador del
    caso, en UNA hoja como el de estudios (017:RF-142); lo que no cabe va al libro, si el perfil lo declara, y se dice.

    ``datos`` es lo que da ``aplicacion.resumen_casos.resumen``: ``caso``, ``cabecera``, ``filas`` y ``conclusiones``."""
    caso = str(datos.get('caso') or '')
    e = _Escritor(_preparar(modelo, rotulos or {}, {'referencia': f'Resumen ejecutivo · {caso} · {project}'}))
    e.titulo(f'RESUMEN EJECUTIVO · {caso.upper()}')
    e.tabla(('Dato', 'Valor'), [['Proyecto de DIgSILENT', project or '—'], ['Caso', caso or '—']])
    e.titulo('Conclusiones')
    for frase in datos.get('conclusiones') or ['Sin nada guardado que resumir.']:
        e.vinieta(frase)
    # 017:RF-149: el del sistema trae una sección por caso; los demás, una sola tabla.
    secciones = list(datos.get('secciones') or [{'caso': caso, 'cabecera': datos.get('cabecera'),
                                                  'filas': datos.get('filas')}])
    filas = [list(f) for s in secciones for f in s.get('filas') or []]
    # 017:RF-155: las fichas de las obras de línea van antes de la tabla: son lo que se construye.
    fichas = list(datos.get('fichas_de_linea') or [x for s in secciones for x in s.get('fichas_de_linea') or []])
    xlsx = None
    if libro:
        from openpyxl import Workbook

        hoja_libro = Workbook()
        hoja = hoja_libro.active
        hoja.title = 'Resumen'
        hoja.append(['Proyecto', project])
        hoja.append(['Caso', caso])
        hoja.append([])
        for frase in datos.get('conclusiones') or []:
            hoja.append([frase])
        for ficha in fichas:                                               # 017:RF-155
            hoja.append([])
            hoja.append([f"Obra de línea · {ficha.get('alimentador')}"])
            for fila in ficha.get('datos') or []:
                hoja.append(list(fila))
            hoja.append(list(ficha.get('cabecera_conductores') or []))
            for fila in ficha.get('conductores') or []:
                hoja.append(list(fila))
        for s in secciones:
            hoja.append([])
            hoja.append([s.get('caso')])
            hoja.append(list(s.get('cabecera') or []))
            for f in s.get('filas') or []:
                hoja.append(list(f))
        ruta_xlsx = Path(destino).with_suffix('.xlsx')
        ruta_xlsx.parent.mkdir(parents=True, exist_ok=True)
        hoja_libro.save(ruta_xlsx)
        xlsx = ruta_xlsx.name
    for ficha in fichas:                                                   # 017:RF-155
        e.titulo(f"Obra de línea · {ficha.get('alimentador')}")
        e.tabla(('Dato', 'Valor'), [list(f) for f in ficha.get('datos') or []])
        e.tabla(list(ficha.get('cabecera_conductores') or []), [list(f) for f in ficha.get('conductores') or []])
    mostradas: list = []
    for s in secciones:
        libres = max(0, LINEAS_POR_HOJA - _ocupadas(e.d) - 3)      # su título, la cabecera y el pie
        propias = [list(f) for f in s.get('filas') or []][:libres]
        if propias:
            e.titulo(f"{s.get('caso')} · por alimentador" if len(secciones) > 1 else 'Por alimentador')
            e.tabla(list(s.get('cabecera') or []), propias)
            mostradas += propias
    donde = f'en el libro {xlsx}' if xlsx else 'en la web, pestaña Estudios'
    if len(mostradas) < len(filas):
        e.parrafo(f'Y {len(filas) - len(mostradas)} filas más {donde}.')
    sobre = reproduccion_informe.sobre(                                                    # 086:RF-167
        'resumen_caso', {'datos': datos, 'opciones': {'project': project, 'libro': libro, 'modelo': modelo,
                                                      'rotulos': rotulos}},
        libro=Path(destino).with_suffix('.xlsx') if xlsx else None)
    _guardar(e.d, destino, {'tipo': 'resumen_caso', 'caso': caso, 'project': project,
                            'conclusiones': list(datos.get('conclusiones') or []), 'filas': len(filas),
                            'huecos': e.huecos, 'xlsx': xlsx, 'lineas': _ocupadas(e.d), 'modelo': bool(modelo)}, sobre)
    return {'conclusiones': list(datos.get('conclusiones') or []), 'huecos': e.huecos, 'xlsx': xlsx,
            'filas': len(filas), 'mostradas': len(mostradas)}
