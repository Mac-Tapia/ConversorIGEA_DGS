"""108 T28 y T62: el estudio VNR desde la web, con el procedimiento de la Guía del VNR (RCD 232-2017-OS/CD; 108:RF-21 a
RF-25 y RF-60 a RF-68).

El inventario es la red VNR-GIS que dejó la carga del espacio (o un ``canonical.json`` subido) y los costos, el SICODI
vigente de la empresa con la resolución con que se registró. El año no se pide: del año de remisión salen el corte del
VNR y el plazo (art. 19.2). El estudio corre como trabajo del motor: valida el inventario (arts. 9.3, 9.6 y 11.2),
zonifica, adapta, codifica y valoriza (arts. 17.2 y 22 a 44), determina las altas y bajas con el inventario anterior del
espacio (art. 18), deja en ``<salidas>/vnr/`` el libro de los formatos A1, B1, C1 y D1 (art. 20.2, Anexo 5) y compara
con el VNR aprobado vigente si está registrado (spec 116). Lo que falta queda como hueco nombrado; nada se inventa.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
from collections.abc import Callable
from datetime import date
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel

from ...dominio.util import publicar_duradero, write_json_atomic
from .api_contract import JobRespuesta

CARPETA = 'vnr'
RESULTADO = 'resultado_vnr.json'
LIBRO = 'formatos_vnr.xlsx'
LIBRO_ALTAS_BAJAS = 'altas_bajas_vnr.xlsx'
SECTORES_GUIA = ('urbano_alta', 'urbano_media_baja', 'urbano_rural', 'rural_ser')
EXT_SICODI = ('.xlsx', '.xlsm', '.xls', '.xlsb', '.zip')
#: 108:RF-68: los inventarios de cada estudio, por fecha de corte, para las altas y bajas del año siguiente.
INVENTARIOS = Path('derivados') / 'vnr' / 'inventarios'
#: Los sectores típicos de cada SICODI leído, por su huella: leerlo tarda segundos y la pantalla no los espera.
SECTORES_SICODI = Path('derivados') / 'vnr' / 'sicodi_sectores.json'
TOPE_DETALLE = 200


class SedVnrRespuesta(BaseModel):
    sed: str
    md_kw: float
    kva_adaptado: float
    zona: str
    tipo: str
    codigo: str
    kva_catalogo: float
    regla: str


class VnrEstudioRespuesta(BaseModel):
    """108 T28: el último estudio VNR del espacio; vacío si aún no hay ninguno."""
    sector: str | None = None
    sector_sicodi: str | None = None
    moneda: str | None = None
    sicodi: str | None = None
    resolucion: str | None = None
    huella_sicodi: str | None = None
    formula: str | None = None
    vnr_ie: float | None = None
    vnr_ine: float | None = None
    vnr_total: float | None = None
    completo: bool | None = None
    zonas_mt: dict[str, int] | None = None
    zonas_bt: dict[str, int] | None = None
    tramos_mt: int | None = None
    tramos_bt: int | None = None
    seds: list[SedVnrRespuesta] | None = None
    partidas_sin_costo: list[str] | None = None
    huecos: list[str] | None = None
    anualidad_vnr_real: dict[str, float | int | str | None] | None = None
    libro: str | None = None
    calendario: dict[str, str | int] | None = None
    validacion: dict | None = None
    formatos: dict[str, dict] | None = None
    altas_bajas: dict | None = None
    libro_altas_bajas: str | None = None
    comparacion_vigente: dict | None = None
    inventario: dict[str, str] | None = None
    #: 108:RF-74, RF-75: de dónde salió el inventario (expediente VNR-GIS y su vía de lectura, o la red del simulador).
    fuente_inventario: dict | None = None


class PasoGuiaRespuesta(BaseModel):
    orden: int
    paso: str
    citas: list[str]
    estado: str
    detalle: str


class VnrProcedimientoRespuesta(BaseModel):
    """108:RF-61 a RF-63: la secuencia de la Guía con su estado, el calendario y lo que el espacio ya tiene."""
    calendario: dict[str, str | int] | None = None
    secuencia: list[PasoGuiaRespuesta]
    huecos: list[str]
    red: dict
    sicodi: dict | None = None
    sectores_sicodi: list[str]
    sectores_inventario: list[str]
    moneda: str | None = None
    inventario_anterior: str | None = None
    aviso_anterior: str | None = None


def _registro():
    from ...aplicacion.vad.vnr_guia import ANEXO2_DEFECTO
    from ...dominio.registro_normativo import cargar_registro
    return cargar_registro(ANEXO2_DEFECTO.parents[1] / 'normativa' / 'rcd_232_2017.json')


def _corrosivo(registro, anexo6, fecha: str):
    """108:RF-77: la franja costera la declara la empresa en su perfil (``vnr.franja_costera``); sin ella, ``None``."""
    from ...adaptadores.vad.vnr_expediente import corrosivo_del_perfil
    from ...dominio.perfil_empresa import PerfilError, datos_perfil
    try:
        datos = datos_perfil()
    except (PerfilError, OSError, ValueError):     # sin perfil no se supone ninguna costa: el estudio lo dice como hueco
        return None
    return corrosivo_del_perfil(datos, registro, anexo6, fecha=fecha)


def _anio_remision(anio_remision: int | None, anio: int | None) -> int:
    """El año de remisión; ``anio`` (el del VNR, como antes de la 108:RF-62) es el del corte: se remite al siguiente."""
    valor = anio_remision or (anio + 1 if anio else date.today().year)
    if not 1991 <= valor <= 2200:
        raise HTTPException(400, f'Año de remisión no válido: {valor}.')
    return valor


def _leer_sectores(ws) -> dict[str, list[str]]:
    ruta = Path(ws.root) / SECTORES_SICODI
    return json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}


def inventario_anterior(ws, corte: str) -> tuple[Path | None, str, str]:
    """108:RF-65: (ruta, de dónde sale, aviso) del inventario anterior: el del último estudio del espacio de un corte
    anterior o, sin él, el VNR aprobado vigente registrado como antecedente (116:RF-5) si es un ``canonical.json``."""
    from ...aplicacion import antecedentes
    carpeta = Path(ws.root) / INVENTARIOS
    previos = sorted(p for p in carpeta.glob('*.json') if p.name[:10] < corte) if carpeta.is_dir() else []
    if previos:
        return previos[-1], f'estudio VNR del espacio con corte {previos[-1].name[:10]}', ''
    a, aviso = antecedentes.referencia(ws.root, 'vnr')
    if a is None:
        return None, '', f'sin inventario anterior: {aviso}'
    if Path(a.ruta).suffix.lower() == '.json':
        return Path(a.ruta), f'VNR aprobado {a.periodo} ({a.origen})', ''
    return None, '', (f'el VNR aprobado {a.periodo} es un paquete VNR-GIS ({Path(a.ruta).name}): cárguelo en «Entrada '
                      'de datos» para convertirlo (specs 023 y 080) y registre su canonical.json como antecedente')


def _sicodi_vigente(ws, fuente_id: str | None = None):
    from ...aplicacion import fuentes_empresa as fe
    fuentes = fe.listar(Path(ws.root), 'sicodi')
    if fuente_id:
        return next((f for f in fuentes if f.id == fuente_id), None)
    return fe.vigente(Path(ws.root), 'sicodi')


def calcular(ws, ctx, canonical: Path, sicodi: Path, *, nombre_sicodi: str, sector: str, sector_sicodi: str,
             resolucion: str, anio_remision: int, moneda: str, anterior: Path | None = None,
             origen_anterior: str = '') -> dict:
    """El trabajo del motor: valida, estudia, determina las altas y bajas y escribe el resultado y los libros."""
    from ...adaptadores.entrada.vnr.models.canonical import CanonicalModel
    from ...aplicacion import antecedentes
    from ...aplicacion.costos_fuentes import leer_sicodi
    from ...dominio.antecedentes import AntecedenteError
    from ...dominio.registro_normativo import cargar_registro
    from ...adaptadores.vad.costos import anualidad_vnr_real
    from ...adaptadores.vad.vnr_estudio import estudio_vnr
    from ...adaptadores.vad.vnr_formatos import escribir_altas_bajas, escribir_formatos
    from ...aplicacion.vad import vnr_procedimiento as proc
    from ...aplicacion.vad.vnr_guia import (ANEXO2_DEFECTO, VnrGuiaError, altas_y_bajas, cargar_anexo2,
                                            cargar_anexo5, cargar_anexo6, formato_resumen)

    config = ANEXO2_DEFECTO.parents[1]
    registro = cargar_registro(config / 'normativa' / 'rcd_232_2017.json')
    cal = proc.calendario(anio_remision, registro)
    ctx.log(f'VNR al {cal.corte} ({cal.cita}); remisión hasta el {cal.limite}')
    ctx.log('Leyendo el inventario VNR-GIS…')
    from ...adaptadores.vad import vnr_expediente as ve
    texto = canonical.read_text(encoding='utf-8')
    modelo = CanonicalModel.from_dict(json.loads(texto))
    # 108:RF-74: con el expediente VNR-GIS completo en el espacio, el estudio es el del expediente (red MT y BT, SED,
    # estructuras, equipos, alumbrado y suministros de sus tablas); el modelo del simulador queda para la validación.
    ruta_exp = Path(ws.root) / ve.EXPEDIENTE_VNR
    if ruta_exp.is_file():
        texto = ruta_exp.read_text(encoding='utf-8')
    inv = ve.de_dict(json.loads(texto)) if ruta_exp.is_file() else None
    ctx.log('Validando el inventario (arts. 9.3, 9.6 y 11.2)…')
    validacion = proc.validar_inventario(modelo, registro, cal.corte)
    ctx.log('Leyendo el SICODI…')
    tabla = leer_sicodi(sicodi, resolucion=resolucion, anio=cal.anio_vnr, moneda=moneda, url=nombre_sicodi,
                        fecha_descarga='subido desde la web')
    sectores = set(getattr(tabla, 'sectores', None) or {k[3] for k in getattr(tabla, 'filas', {})})
    cache = _leer_sectores(ws)
    cache[tabla.fuente.huella] = sorted(sectores)
    write_json_atomic(Path(ws.root) / SECTORES_SICODI, cache)
    if not sector_sicodi:  # 108:RF-63: el del inventario, si declara uno solo de los que trae el SICODI
        declarados = inv.sectores() if inv is not None else proc.sectores_del_inventario(modelo)
        propios = [s for s in declarados if s in sectores]
        if len(propios) != 1:
            raise VnrGuiaError(f'elija el sector típico del SICODI: el inventario declara '
                               f'{", ".join(declarados) or "ninguno"} y el SICODI trae '
                               f'{", ".join(sorted(sectores))}')
        sector_sicodi = propios[0]
    a2, a5, a6 = cargar_anexo2(), cargar_anexo5(), cargar_anexo6()
    ctx.log('Zonificando, adaptando y valorizando con la Guía del VNR…')
    corrosivo = _corrosivo(registro, a6, cal.corte)

    def estudiar(texto_inv: str):
        d = json.loads(texto_inv)
        if d.get('esquema') == ve.ESQUEMA:
            return ve.vnr_del_expediente(ve.de_dict(d), sector=sector, sector_sicodi=sector_sicodi, tabla_costos=tabla,
                                         registro=registro, anexo2=a2, anexo6=a6, corrosivo=corrosivo, fecha=cal.corte)
        return estudio_vnr(CanonicalModel.from_dict(d), sector=sector, sector_sicodi=sector_sicodi, tabla_costos=tabla,
                           registro=registro, anexo2=a2, anexo6=a6, corrosivo=corrosivo, fecha=cal.corte)

    e = estudiar(texto)
    if inv is not None:
        fuente_inventario = {'origen': 'expediente VNR-GIS', 'via': inv.via, 'huella': inv.huella,
                             'tablas': inv.tablas, 'no_leidas': inv.no_leidas, 'excluidos': inv.excluidos}
    else:
        fuente_inventario = {'origen': 'red convertida para el simulador',
                             'aviso': 'sin el expediente VNR-GIS completo: faltan la red BT, las estructuras, el '
                                      'alumbrado y los suministros; cargue los dos .bak (red y parámetros) por «Carga '
                                      'de datos»'}  # 108:RF-71
    salida = ws.out_dir / CARPETA
    salida.mkdir(parents=True, exist_ok=True)
    pedidos = proc.formatos_de_la_guia(registro, cal.corte)
    formatos = []
    for codigo in pedidos:  # 108:RF-66: los cuatro del art. 20.2
        if codigo == 'D1':
            formatos.append(proc.formato_d1(a5, registro, ambito='unidades de gestión', moneda=moneda, fecha=cal.corte))
        else:
            ambito = {'A1': '', 'B1': f'sector típico {sector_sicodi}', 'C1': 'inventario cargado'}.get(codigo, '')
            formatos.append(formato_resumen(e.resultado, a2, a5, codigo=codigo, ambito=ambito, moneda=moneda))
    escribir_formatos(formatos, salida / LIBRO, notas=a5['notas'])
    try:
        anual = anualidad_vnr_real(e.resultado, registro=cargar_registro(config / 'vad', config / 'normativa'))
        anualidad = {'factor': anual.factor_anualidad, 'anualidad': anual.anualidad, 'vida_util_anios':
                     anual.vida_util_anios}
    except Exception as exc:  # noqa: BLE001 - la anualidad es un contraste: su fallo se dice, no tumba el estudio
        anualidad = {'error': f'{exc.__class__.__name__}: {exc}'}
    altas_bajas, libro_ab = None, None
    if anterior is not None:  # 108:RF-65: art. 18, con la misma tabla de costos
        ctx.log(f'Altas y bajas del año frente a {origen_anterior}…')
        try:
            e0 = estudiar(anterior.read_text(encoding='utf-8'))
            ab = altas_y_bajas(e0.partidas, e.partidas, tabla, sector_sicodi, registro, fecha=cal.corte)
            escribir_altas_bajas(ab, e0.partidas, e.partidas, salida / LIBRO_ALTAS_BAJAS)
            libro_ab = f'{CARPETA}/{LIBRO_ALTAS_BAJAS}'
            altas_bajas = {'origen': origen_anterior, 'altas': len(ab.altas), 'bajas': len(ab.bajas),
                           'modificadas': len(ab.modificadas), 'vnr_altas': ab.vnr_altas.total,
                           'vnr_bajas': ab.vnr_bajas.total, 'efecto': ab.efecto,
                           'detalle': {'altas': list(ab.altas[:TOPE_DETALLE]), 'bajas': list(ab.bajas[:TOPE_DETALLE]),
                                       'modificadas': list(ab.modificadas[:TOPE_DETALLE])}}
        except (OSError, ValueError, KeyError) as exc:  # el VNR del año no depende de ellas: el fallo se dice
            altas_bajas = {'origen': origen_anterior, 'error': f'{exc.__class__.__name__}: {exc}'}
    try:  # 108:RF-67: frente al VNR aprobado vigente, con las cifras de la 116
        comp = antecedentes.comparar_con_vigente(ws.root, 'vnr', antecedentes.cifras_de_vnr(formatos))
        comparacion = {'resumen': comp['resumen'], 'reproduce': comp['reproduce'],
                       'pendientes': comp['pendientes'][:TOPE_DETALLE], 'antecedente': comp['antecedente']['origen']}
    except (AntecedenteError, OSError) as exc:
        comparacion = {'aviso': f'no se compara con el VNR vigente: {exc}'}
    huella = hashlib.sha256(texto.encode('utf-8')).hexdigest()
    archivo = Path(ws.root) / INVENTARIOS / f'{cal.corte}_{huella[:16]}.json'  # 108:RF-68
    if not archivo.is_file():
        archivo.parent.mkdir(parents=True, exist_ok=True)
        for viejo in archivo.parent.glob(f'{cal.corte}_*.json'):
            viejo.unlink()  # un solo inventario por corte: el del último estudio de ese corte
        publicar_duradero(archivo, texto)
    datos = {
        'sector': sector, 'sector_sicodi': sector_sicodi, 'moneda': moneda, 'sicodi': nombre_sicodi,
        'resolucion': resolucion, 'huella_sicodi': e.resultado.huella_costos, 'formula': e.resultado.formula,
        'vnr_ie': e.resultado.vnr_ie, 'vnr_ine': e.resultado.vnr_ine, 'vnr_total': e.resultado.total,
        'completo': e.resultado.completo, 'zonas_mt': e.zonas_mt, 'zonas_bt': e.zonas_bt,
        'tramos_mt': len(e.adaptados_mt), 'tramos_bt': len(e.adaptados_bt), 'seds': e.seds,
        'partidas_sin_costo': [f'{h.item.codigo}: {h.motivo}' for h in e.resultado.huecos],
        'huecos': e.huecos, 'anualidad_vnr_real': anualidad, 'libro': f'{CARPETA}/{LIBRO}',
        'calendario': cal.como_dict(), 'validacion': validacion, 'formatos': proc.resumen_de_formatos(formatos),
        'altas_bajas': altas_bajas, 'libro_altas_bajas': libro_ab, 'comparacion_vigente': comparacion,
        'inventario': {'huella': huella, 'corte': cal.corte}, 'fuente_inventario': fuente_inventario,
    }
    if inv is not None and e.resultado.total is not None:
        # 108:RF-78: el VAD lee el inventario del expediente en su contrato; sin el VNR total no hay referencia.
        ve.guardar_para_vad(ws.root, inv, vnr_total=e.resultado.total, moneda=moneda)
    publicar_duradero(salida / RESULTADO, json.dumps(datos, ensure_ascii=False, indent=1))
    ctx.log(f'VNR {"completo" if e.resultado.completo else "con huecos"}: {e.resultado.vnr_ie:,.2f} {moneda}')
    return datos


def ultimo(ws) -> dict:
    ruta = ws.out_dir / CARPETA / RESULTADO
    datos = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    return {k: v for k, v in datos.items() if v is not None}


def procedimiento(ws, anio_remision: int) -> dict:
    """108:RF-61 a RF-63: lo que ve la pestaña antes de calcular; no lee libros ni el inventario entero."""
    from ...aplicacion import fuentes_empresa
    from ...aplicacion.vad import vnr_procedimiento as proc
    registro = _registro()
    huecos: list[str] = []
    try:
        cal = proc.calendario(anio_remision, registro)
    except proc.ProcedimientoError as exc:
        cal = None
        huecos.append(str(exc))
    red = fuentes_empresa.red_del_espacio(Path(ws.root)) or {}
    hay_red = bool(red.get('canonical'))
    sicodi = _sicodi_vigente(ws)
    resultado = ultimo(ws)
    anterior, origen, aviso = inventario_anterior(ws, cal.corte) if cal else (None, '', '')
    estado = proc.EstadoEspacio(hay_red, f'{sicodi.nombre} ({sicodi.periodo or "sin resolución registrada"})'
                                if sicodi else '', resultado, origen, aviso)
    sectores = _leer_sectores(ws).get(sicodi.huella, []) if sicodi else []
    return {'calendario': cal.como_dict() if cal else None, 'secuencia': proc.secuencia(registro, estado, cal),
            'huecos': huecos,
            'red': {'disponible': hay_red, 'empresa': red.get('empresa', ''),
                    'alimentadores': len(red.get('alimentadores') or []),
                    'expediente': red.get('expediente')},  # 108:RF-71: el expediente VNR-GIS completo, si se cargó
            'sicodi': {'id': sicodi.id, 'nombre': sicodi.nombre, 'resolucion': sicodi.periodo} if sicodi else None,
            'sectores_sicodi': sectores, 'sectores_inventario': list(red.get('sectores') or []),
            'moneda': resultado.get('moneda'), 'inventario_anterior': origen or None, 'aviso_anterior': aviso or None}


def registrar_rutas_vnr(app: FastAPI, *, ws_or_404, submit, guardar_subida: Callable[[Path, UploadFile], None]) -> None:
    ruta = '/api/workspaces/{wid}/vnr/estudio'

    @app.get(ruta, response_model=VnrEstudioRespuesta, response_model_exclude_unset=True)
    def vnr_estado(wid: str) -> dict:
        """108 T28: el último estudio VNR del espacio (vacío si no hay)."""
        return ultimo(ws_or_404(wid))

    @app.get('/api/workspaces/{wid}/vnr/procedimiento', response_model=VnrProcedimientoRespuesta)
    def vnr_procedimiento(wid: str, anio_remision: int | None = Query(None, ge=1991, le=2200)) -> dict:
        """108:RF-61 a RF-63: la secuencia de la Guía con su estado, el corte y el plazo del año de remisión, y lo que el
        espacio ya tiene (red, SICODI con su resolución, sectores, moneda e inventario anterior)."""
        return procedimiento(ws_or_404(wid), _anio_remision(anio_remision, None))

    @app.post(ruta, status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def vnr_lanzar(wid: str, sector: str = Form(...), sector_sicodi: str = Form(''), resolucion: str = Form(''),
                   anio: int | None = Form(None), anio_remision: int | None = Form(None), moneda: str = Form(''),
                   canonical: UploadFile | None = File(None), sicodi: UploadFile | None = File(None),
                   fuente_sicodi: str | None = Form(None), anterior: UploadFile | None = File(None)) -> dict:
        """108 T28, T62 y 109:RF-25/26: lanza el estudio VNR en un trabajo del motor. El inventario es, por defecto, la
        red que dejó la carga del espacio; el SICODI, el libro de la empresa elegido o el vigente, con su resolución
        registrada. El año sale del año de remisión (108:RF-62); el sector del SICODI, del inventario si declara uno
        solo (108:RF-63); la moneda, la del último estudio. ``anterior`` es el inventario del corte anterior (art. 18)."""
        ws = ws_or_404(wid)
        if sector not in SECTORES_GUIA:
            raise HTTPException(400, f'Sector típico de la Guía no válido: elija uno de {", ".join(SECTORES_GUIA)}.')
        moneda = moneda.strip() or str(ultimo(ws).get('moneda') or '')
        if not moneda:
            raise HTTPException(400, 'Indique la moneda del SICODI: el libro no la declara.')
        anio_rem = _anio_remision(anio_remision, anio)
        for subida, nombre in ((canonical, 'inventario'), (anterior, 'inventario anterior')):
            if subida is not None and subida.filename and Path(subida.filename).suffix.lower() != '.json':
                raise HTTPException(400, f'El {nombre} es el canonical.json que deja el conversor VNR-GIS.')
        if sicodi is not None and sicodi.filename and Path(sicodi.filename).suffix.lower() not in EXT_SICODI:
            raise HTTPException(400, 'El SICODI es un libro de cálculo (.xlsx, .xlsm, .xls, .xlsb) o su zip.')
        subido = sicodi is not None and bool(sicodi.filename)
        if not resolucion.strip() and not subido:  # 108:RF-63: la resolución con que se registró la fuente
            f = _sicodi_vigente(ws, fuente_sicodi)
            resolucion = f.periodo if f else ''
        if subido and not resolucion.strip():
            raise HTTPException(400, 'Indique la resolución de los costos del SICODI que sube.')
        from ...aplicacion import fuentes_empresa
        from .fuentes_api import fuente_o_subida
        temporal = Path(tempfile.mkdtemp(prefix='csg-vnr-'))
        try:
            if canonical is not None and canonical.filename:
                ruta_canonical = temporal / 'canonical.json'
                guardar_subida(ruta_canonical, canonical)
            else:
                red = fuentes_empresa.red_del_espacio(Path(ws.root))
                if not red or not red.get('canonical'):
                    raise HTTPException(400, 'El espacio no tiene una red VNR-GIS cargada: cárguela en «Entrada de '
                                             'datos» (o suba su canonical.json).')
                ruta_canonical = Path(ws.root) / red['canonical']
            ruta_sicodi = fuente_o_subida(ws, 'sicodi', fuente_sicodi, sicodi, guardar_subida, periodo=resolucion.strip())
            if not resolucion.strip():
                raise HTTPException(400, 'El SICODI de la empresa no tiene resolución registrada: indíquela.')
            if anterior is not None and anterior.filename:
                ruta_anterior, origen = temporal / 'anterior.json', f'inventario subido ({anterior.filename})'
                guardar_subida(ruta_anterior, anterior)
            else:
                from ...aplicacion.vad.vnr_procedimiento import calendario
                ruta_anterior, origen, _ = inventario_anterior(ws, calendario(anio_rem, _registro()).corte)
        except BaseException:
            shutil.rmtree(temporal, ignore_errors=True)
            raise
        nombre_sicodi = ruta_sicodi.name

        def trabajo(ctx) -> dict:
            try:
                return calcular(ws, ctx, ruta_canonical, ruta_sicodi, nombre_sicodi=nombre_sicodi, sector=sector,
                                sector_sicodi=sector_sicodi.strip(), resolucion=resolucion.strip(),
                                anio_remision=anio_rem, moneda=moneda, anterior=ruta_anterior,
                                origen_anterior=origen)
            finally:
                shutil.rmtree(temporal, ignore_errors=True)

        return submit(ws, 'vnr_estudio', f'Estudio VNR (Guía 232-2017), sector {sector}, remisión {anio_rem}', trabajo)
