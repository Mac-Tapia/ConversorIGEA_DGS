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
MAPA = 'mapa_densidad.geojson'
ANEXO4 = 'anexo4_adaptadas.json'
SECTORES_GUIA = ('urbano_alta', 'urbano_media_baja', 'urbano_rural', 'rural_ser')
EXT_SICODI = ('.xlsx', '.xlsm', '.xls', '.xlsb', '.zip')
#: 108:RF-68: los inventarios de cada estudio, por fecha de corte, para las altas y bajas del año siguiente.
INVENTARIOS = Path('derivados') / 'vnr' / 'inventarios'
#: Los sectores típicos de cada SICODI leído, por su huella: leerlo tarda segundos y la pantalla no los espera.
SECTORES_SICODI = Path('derivados') / 'vnr' / 'sicodi_sectores.json'
TOPE_DETALLE = 200
#: 108:RF-159: los costos que carga la empresa, con su sustento, para lo que el SICODI vigente no costea.
COSTOS_EMPRESA = Path(CARPETA) / 'costos_empresa.json'


def leer_costos_empresa(ws) -> list[dict]:
    ruta = Path(ws.root) / COSTOS_EMPRESA
    return list(json.loads(ruta.read_text(encoding='utf-8')).get('costos') or []) if ruta.is_file() else []


def _con_costos_empresa(ws, tabla):
    from ...aplicacion.vad.vnr_guia import con_costos_de_empresa
    return con_costos_de_empresa(tabla, leer_costos_empresa(ws))


def sin_costo_sicodi(por_sector) -> list[dict]:
    """108:RF-158: las partidas sin costo en el SICODI vigente, una por clave (código, tensión, secundario y sector
    típico), con su cantidad sumada: lo que el operador ve, lleva al libro y carga con su costo (108:RF-159)."""
    filas: dict[tuple, dict] = {}
    for sector, resultado in por_sector:
        for x in resultado.sin_costo_sicodi:
            clave = (x.item.codigo, x.item.tension, x.item.secundario, sector)
            f = filas.setdefault(clave, {'codigo': clave[0], 'tension': clave[1], 'secundario': clave[2],
                                         'sector': sector, 'cantidad': 0.0, 'motivo': x.motivo, 'origen': []})
            f['cantidad'] += x.item.cantidad
            if x.item.origen and x.item.origen not in f['origen'] and len(f['origen']) < 5:
                f['origen'].append(x.item.origen)
    return [{**f, 'origen': '; '.join(f['origen'])} for _, f in sorted(filas.items())]


def _totales(estricto, declarado, sin_costo: list[dict], resultado) -> dict:
    """108:RF-158: el VNR total del estudio: el estricto si no queda hueco; si los únicos huecos son partidas sin costo
    en el SICODI vigente, el total con ellas declaradas (y la marca). 108:RF-159: las valorizadas con costo propio."""
    total = estricto if estricto is not None else declarado
    return {'vnr_total': total, 'vnr_total_declarado': estricto is None and total is not None,
            'sin_costo_sicodi': sin_costo,
            'costos_empresa_usados': sum(1 for x in resultado.lineas if x.costo_empresa)}


class SedVnrRespuesta(BaseModel):
    sed: str
    md_kw: float
    kva_adaptado: float
    zona: str
    tipo: str
    codigo: str
    kva_catalogo: float
    regla: str


class SinCostoSicodi(BaseModel):
    """108:RF-158: una partida sin costo en el SICODI vigente, por su clave, con su cantidad y su motivo."""
    codigo: str
    tension: str
    secundario: str
    sector: str
    cantidad: float
    motivo: str
    origen: str = ''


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
    #: 108:RF-87: cada sistema eléctrico con su sector típico, su capítulo de la Guía y su VNR.
    sistemas: list[dict] | None = None
    #: 108:RF-113: el mapa de densidad de MT y BT (GeoJSON) del estudio.
    mapa: str | None = None
    #: 108:RF-121: las tablas 44 a 52 del Anexo 4 con las instalaciones adaptadas.
    anexo4: str | None = None
    #: 108:RF-153: las conexiones fuera del VNR del VAD, medidas y con su motivo.
    excluidas_por_norma: list[dict] | None = None
    #: 108:RF-158: las partidas sin costo en el SICODI vigente, declaradas, con su clave para cargar su costo.
    sin_costo_sicodi: list[SinCostoSicodi] | None = None
    #: 108:RF-158: el ``vnr_total`` lleva partidas declaradas sin costo en el SICODI vigente (medidas, sin valor).
    vnr_total_declarado: bool | None = None
    #: 108:RF-159: cuántas partidas se valorizaron con el costo sustentado de la empresa (art. 16.3).
    costos_empresa_usados: int | None = None


class CostoEmpresa(BaseModel):
    """108:RF-159: el costo de una partida que el SICODI vigente no trae, con su sustento (Guía art. 16.3)."""
    codigo: str
    tension: str
    secundario: str
    sector: str
    costo: float
    fuente: str
    fecha: str | None = None


class CostosEmpresa(BaseModel):
    costos: list[CostoEmpresa]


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


#: La Guía del VNR y el CNE-Suministro 2011, que da la distancia mínima de seguridad del art. 44.1 (108:RF-147).
REGISTROS_VNR = ('rcd_232_2017.json', 'cne_suministro_2011.json')


def _registro():
    from ...aplicacion.vad.vnr_guia import ANEXO2_DEFECTO
    from ...dominio.registro_normativo import cargar_registro
    return cargar_registro(*(ANEXO2_DEFECTO.parents[1] / 'normativa' / f for f in REGISTROS_VNR))


def _corrosivo(registro, anexo6, fecha: str):
    """108:RF-77: la franja costera la declara la empresa en su perfil (``vnr.franja_costera``); sin ella, ``None``."""
    from ...adaptadores.vad.vnr_expediente import corrosivo_del_perfil
    from ...dominio.perfil_empresa import PerfilError, datos_perfil
    try:
        datos = datos_perfil()
    except (PerfilError, OSError, ValueError):     # sin perfil no se supone ninguna costa: el estudio lo dice como hueco
        return None
    return corrosivo_del_perfil(datos, registro, anexo6, fecha=fecha)


def _perfil() -> dict:
    """El perfil de la empresa (regiones y túneles del VNR, CRS); sin perfil, vacío: lo que falte lo dice el estudio."""
    from ...dominio.perfil_empresa import PerfilError, datos_perfil
    try:
        return datos_perfil()
    except (PerfilError, OSError, ValueError):
        return {}


def escribir_adaptacion(salida: Path, geo: dict, anexo4: dict) -> dict[str, str]:
    """108:RF-113, RF-121: deja en la carpeta del estudio el mapa de densidad y las tablas del Anexo 4 adaptadas."""
    salida.mkdir(parents=True, exist_ok=True)
    publicar_duradero(salida / MAPA, json.dumps(geo, ensure_ascii=False))
    publicar_duradero(salida / ANEXO4, json.dumps(anexo4, ensure_ascii=False, indent=1))
    return {'mapa': f'{CARPETA}/{MAPA}', 'anexo4': f'{CARPETA}/{ANEXO4}'}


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


#: 108:RF-149: las etapas del estudio VNR que se ven avanzar y entre las que se puede cancelar.
ETAPAS_VNR = ('validación', 'SICODI', 'estudio', 'formatos')


def _etapa(ctx, etapa: str) -> None:
    """108:RF-149: entre dos etapas se atiende la cancelación y se dice el avance; nunca a mitad de una."""
    ctx.check_cancel()
    ctx.progress(ETAPAS_VNR.index(etapa), len(ETAPAS_VNR), etapa)


def calcular(ws, ctx, canonical: Path, sicodi: Path, *, nombre_sicodi: str, sector: str, sector_sicodi: str,
             resolucion: str, anio_remision: int, moneda: str, anterior: Path | None = None,
             origen_anterior: str = '') -> dict:
    """El trabajo del motor: valida, estudia, determina las altas y bajas y escribe el resultado y los libros."""
    from ...adaptadores.entrada.vnr.models.canonical import CanonicalModel
    from ...aplicacion.costos_fuentes import leer_sicodi
    from ...dominio.registro_normativo import cargar_registro
    from ...adaptadores.vad.vnr_estudio import estudio_vnr
    from ...adaptadores.vad.vnr_formatos import escribir_altas_bajas, escribir_formatos
    from ...aplicacion.vad import vnr_procedimiento as proc
    from ...aplicacion.vad.vnr_guia import (ANEXO2_DEFECTO, VnrGuiaError, altas_y_bajas, cargar_anexo2,
                                            cargar_anexo5, cargar_anexo6, formato_resumen)

    config = ANEXO2_DEFECTO.parents[1]
    registro = cargar_registro(*(config / 'normativa' / f for f in REGISTROS_VNR))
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
    _etapa(ctx, 'validación')
    ctx.log('Validando el inventario (arts. 9.3, 9.6 y 11.2)…')
    validacion = proc.validar_inventario(modelo, registro, cal.corte)
    if inv is not None:  # 108:RF-108: el año de fijación del expediente frente al del estudio (art. 19.1)
        empresa = ((inv.anexos or {}).get('organizacion') or {}).get('empresa') or {}
        validacion['fijacion'] = proc.calendario_de_fijacion(anio_remision, anio_declarado=empresa.get('anio_fijacion'))
    _etapa(ctx, 'SICODI')
    ctx.log('Leyendo el SICODI…')
    tabla = leer_sicodi(sicodi, resolucion=resolucion, anio=cal.anio_vnr, moneda=moneda, url=nombre_sicodi,
                        fecha_descarga='subido desde la web')
    tabla = _con_costos_empresa(ws, tabla)  # 108:RF-159: el SICODI manda; lo de la empresa, donde no da costo
    sectores = set(getattr(tabla, 'sectores', None) or {k[3] for k in getattr(tabla, 'filas', {})})
    cache = _leer_sectores(ws)
    cache[tabla.fuente.huella] = sorted(sectores)
    write_json_atomic(Path(ws.root) / SECTORES_SICODI, cache)
    _etapa(ctx, 'estudio')
    if inv is not None and inv.sectores():
        # 108:RF-83, RF-87: el expediente declara el sector típico de cada sistema: cada uno se estudia con el suyo y no
        # se pide uno solo al operador (revisión de la Guía del 2026-12-08).
        return _calcular_por_sistema(ws, ctx, inv, texto, tabla, registro, cal, nombre_sicodi=nombre_sicodi,
                                     resolucion=resolucion, moneda=moneda, anterior=anterior,
                                     origen_anterior=origen_anterior, validacion=validacion)
    if sector not in SECTORES_GUIA:
        raise VnrGuiaError('elija el sector típico de la Guía: el inventario no declara el de cada sistema eléctrico')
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
    perfil = _perfil()

    def estudiar(texto_inv: str):
        d = json.loads(texto_inv)
        if d.get('esquema') == ve.ESQUEMA:
            return ve.vnr_del_expediente(ve.de_dict(d), sector=sector, sector_sicodi=sector_sicodi, tabla_costos=tabla,
                                         registro=registro, anexo2=a2, anexo6=a6, corrosivo=corrosivo, fecha=cal.corte,
                                         perfil=perfil)
        return estudio_vnr(CanonicalModel.from_dict(d), sector=sector, sector_sicodi=sector_sicodi, tabla_costos=tabla,
                           registro=registro, anexo2=a2, anexo6=a6, corrosivo=corrosivo, fecha=cal.corte)

    e = estudiar(texto)
    _etapa(ctx, 'formatos')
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
    ine = ve.ine_del_inventario(inv, a5, moneda=moneda) if inv is not None else None  # 108:RF-103 a RF-106
    cab = ve.cabecera_del_inventario(inv)
    formatos = []
    for codigo in pedidos:  # 108:RF-66: los cuatro del art. 20.2
        if codigo == 'D1':
            if ine:
                formatos.extend(ine['formatos'])
            else:
                formatos.append(proc.formato_d1(a5, registro, ambito='unidades de gestión', moneda=moneda,
                                                fecha=cal.corte))
        else:
            ambito = {'A1': '', 'B1': f'sector típico {sector_sicodi}', 'C1': 'inventario cargado'}.get(codigo, '')
            formatos.append(formato_resumen(e.resultado, a2, a5, codigo=codigo, ambito=ambito, moneda=moneda,
                                            cabecera=cab, ine=(ine or {}).get('formatos', ())))
    existente = None
    if inv is not None:  # 108:RF-101: el VNR del metrado existente, con el mismo SICODI
        existente = ve.vnr_existente(inv, sector=sector, sector_sicodi=sector_sicodi, tabla_costos=tabla,
                                     registro=registro, anexo2=a2, fecha=cal.corte)
    a_comparar = list(formatos)
    if existente is not None:
        formatos.append(formato_resumen(existente, a2, a5, codigo='A1', ambito='empresa, metrado existente',
                                        moneda=moneda, clave='existente', cabecera=cab, tipo_metrado='existente'))
    sin_costo = sin_costo_sicodi([(sector_sicodi, e.resultado)])                    # 108:RF-158
    escribir_formatos(formatos, salida / LIBRO, notas=a5['notas'], sin_costo_sicodi=sin_costo)
    totales = _totales(e.resultado.total, e.resultado.total_declarado, sin_costo, e.resultado)
    anualidad = _anualidad(e.resultado)
    altas_bajas, libro_ab = None, None
    if anterior is not None:  # 108:RF-65: art. 18, con la misma tabla de costos
        ctx.log(f'Altas y bajas del año frente a {origen_anterior}…')
        try:
            e0 = estudiar(anterior.read_text(encoding='utf-8'))
            ab = altas_y_bajas(e0.partidas, e.partidas, tabla, sector_sicodi, registro, fecha=cal.corte)
            escribir_altas_bajas(ab, e0.partidas, e.partidas, salida / LIBRO_ALTAS_BAJAS)
            libro_ab = f'{CARPETA}/{LIBRO_ALTAS_BAJAS}'
            altas_bajas = _resumen_altas_bajas(ab, origen_anterior)
        except (OSError, ValueError, KeyError) as exc:  # el VNR del año no depende de ellas: el fallo se dice
            altas_bajas = {'origen': origen_anterior, 'error': f'{exc.__class__.__name__}: {exc}'}
    comparacion = _comparacion(ws, a_comparar)
    huella = _archivar_inventario(ws, cal.corte, texto)
    adaptacion = {'mapa': None, 'anexo4': None}
    if e.mapa_mt is not None and e.mapa_bt is not None:
        from ...aplicacion.vad.vnr_adaptacion import mapa_geojson
        adaptacion = escribir_adaptacion(salida, mapa_geojson(e.mapa_mt, e.mapa_bt, crs=perfil.get('crs_origen') or ''),
                                         e.anexo4)
    datos = {
        'sector': sector, 'sector_sicodi': sector_sicodi, 'moneda': moneda, 'sicodi': nombre_sicodi,
        'resolucion': resolucion, 'huella_sicodi': e.resultado.huella_costos, 'formula': e.resultado.formula,
        'vnr_ie': e.resultado.vnr_ie, 'vnr_ine': e.resultado.vnr_ine, **totales,
        'completo': e.resultado.completo, 'zonas_mt': e.zonas_mt, 'zonas_bt': e.zonas_bt,
        'tramos_mt': len(e.adaptados_mt), 'tramos_bt': len(e.adaptados_bt), 'seds': e.seds,
        'partidas_sin_costo': [f'{h.item.codigo}: {h.motivo}' for h in e.resultado.huecos],
        'excluidas_por_norma': [{'codigo': x.item.codigo, 'cantidad': x.item.cantidad, 'origen': x.item.origen,
                                 'motivo': x.motivo} for x in e.resultado.excluidas],      # 108:RF-153
        'huecos': e.huecos, 'anualidad_vnr_real': anualidad, 'libro': f'{CARPETA}/{LIBRO}',
        'calendario': cal.como_dict(), 'validacion': validacion, 'formatos': proc.resumen_de_formatos(formatos),
        'altas_bajas': altas_bajas, 'libro_altas_bajas': libro_ab, 'comparacion_vigente': comparacion,
        'inventario': {'huella': huella, 'corte': cal.corte}, 'fuente_inventario': fuente_inventario, **adaptacion,
        **_extras_del_expediente(inv, ine, existente, totales['vnr_total']),
    }
    if inv is not None and totales['vnr_total'] is not None:
        # 108:RF-78: el VAD lee el inventario del expediente en su contrato; sin el VNR total no hay referencia.
        # 108:RF-158: con las partidas sin costo en el SICODI vigente declaradas, el VAD lo recibe dicho.
        ve.guardar_para_vad(ws.root, inv, vnr_total=totales['vnr_total'], moneda=moneda,
                            sin_costo_sicodi=sin_costo)
    publicar_duradero(salida / RESULTADO, json.dumps(datos, ensure_ascii=False, indent=1))
    ctx.log(f'VNR {"completo" if e.resultado.completo else "con huecos"}: {e.resultado.vnr_ie:,.2f} {moneda}')
    return datos


def _extras_del_expediente(inv, ine: dict | None, existente, total_ie: float | None) -> dict:
    """108:RF-97 a RF-106: lo que añade el expediente completo al resultado: su validación, el VNR del metrado existente
    y, con INE, su D1 por unidad de gestión, su VNR y el total con ellas (sin total si una INE no tiene costo)."""
    if inv is None:
        return {}
    datos = {'validacion_expediente': (inv.anexos or {}).get('validacion'),
             'altas_bajas_expediente': (inv.anexos or {}).get('altas_bajas'),
             'vnr_existente': None if existente is None else existente.total,
             'vnr_existente_ie': None if existente is None else existente.vnr_ie}
    if ine:
        datos.update({'ine': {k: v for k, v in ine.items() if k != 'formatos'}, 'vnr_ine': ine['vnr'],
                      'vnr_total': None if total_ie is None or ine['huecos'] else total_ie + ine['vnr']})
    return datos


def _existente_por_sistema(inv, est, tabla, registro, a2, fecha):
    """108:RF-101: el VNR del metrado existente de cada sistema con su sector, sumado para la empresa."""
    from ...adaptadores.vad import vnr_expediente as ve
    from ...aplicacion.vad.vnr_guia import sumar_resultados
    return sumar_resultados(ve.vnr_existente(inv, sector=s.sector_guia, sector_sicodi=s.sector_sicodi,
                                             tabla_costos=tabla, registro=registro, anexo2=a2, fecha=fecha,
                                             elementos=[x for x in inv.elementos if x.sistema == s.sistema])
                            for s in est.sistemas)


def _anualidad(resultado) -> dict:
    from ...adaptadores.vad.costos import anualidad_vnr_real
    from ...aplicacion.vad.vnr_guia import ANEXO2_DEFECTO
    from ...dominio.registro_normativo import cargar_registro
    config = ANEXO2_DEFECTO.parents[1]
    try:
        anual = anualidad_vnr_real(resultado, registro=cargar_registro(config / 'vad', config / 'normativa'))
        return {'factor': anual.factor_anualidad, 'anualidad': anual.anualidad, 'vida_util_anios': anual.vida_util_anios}
    except Exception as exc:  # noqa: BLE001 - la anualidad es un contraste: su fallo se dice, no tumba el estudio
        return {'error': f'{exc.__class__.__name__}: {exc}'}


def _resumen_altas_bajas(ab, origen: str) -> dict:
    return {'origen': origen, 'altas': len(ab.altas), 'bajas': len(ab.bajas), 'modificadas': len(ab.modificadas),
            'vnr_altas': ab.vnr_altas.total, 'vnr_bajas': ab.vnr_bajas.total, 'efecto': ab.efecto,
            'detalle': {'altas': list(ab.altas[:TOPE_DETALLE]), 'bajas': list(ab.bajas[:TOPE_DETALLE]),
                        'modificadas': list(ab.modificadas[:TOPE_DETALLE])}}


def _comparacion(ws, formatos) -> dict:
    """108:RF-67: frente al VNR aprobado vigente, con las cifras de la 116."""
    from ...aplicacion import antecedentes
    from ...dominio.antecedentes import AntecedenteError
    try:
        comp = antecedentes.comparar_con_vigente(ws.root, 'vnr', antecedentes.cifras_de_vnr(formatos))
        return {'resumen': comp['resumen'], 'reproduce': comp['reproduce'],
                'pendientes': comp['pendientes'][:TOPE_DETALLE], 'antecedente': comp['antecedente']['origen']}
    except (AntecedenteError, OSError) as exc:
        return {'aviso': f'no se compara con el VNR vigente: {exc}'}


def _archivar_inventario(ws, corte: str, texto: str) -> str:
    """108:RF-68: el inventario del estudio, uno por corte (el del último estudio de ese corte); devuelve su huella."""
    huella = hashlib.sha256(texto.encode('utf-8')).hexdigest()
    archivo = Path(ws.root) / INVENTARIOS / f'{corte}_{huella[:16]}.json'
    if not archivo.is_file():
        archivo.parent.mkdir(parents=True, exist_ok=True)
        for viejo in archivo.parent.glob(f'{corte}_*.json'):
            viejo.unlink()
        publicar_duradero(archivo, texto)
    return huella


def _calcular_por_sistema(ws, ctx, inv, texto: str, tabla, registro, cal, *, nombre_sicodi: str, resolucion: str,
                          moneda: str, anterior: Path | None, origen_anterior: str, validacion: dict) -> dict:
    """108:RF-83 a RF-87: el estudio con el expediente cuando declara el sector típico de cada sistema: cada sistema se
    adapta y valoriza con el suyo (y su tope de red subterránea), el libro trae un B1 por sector y un C1 por sistema,
    las altas y bajas van por sistema y el resultado dice cada sistema con su sector y su VNR."""
    from ...adaptadores.vad import vnr_expediente as ve
    from ...adaptadores.vad.vnr_formatos import escribir_altas_bajas, escribir_formatos
    from ...aplicacion.vad import vnr_procedimiento as proc
    from ...aplicacion.vad.vnr_guia import (ANEXO2_DEFECTO, cargar_anexo2, cargar_anexo5, cargar_anexo6,
                                            formato_resumen)
    from ...dominio.registro_normativo import cargar_registro

    config = ANEXO2_DEFECTO.parents[1]
    sectores_norma = cargar_registro(config / 'normativa')  # la norma de sectores típicos vigente al corte
    a2, a5, a6 = cargar_anexo2(), cargar_anexo5(), cargar_anexo6()
    corrosivo = _corrosivo(registro, a6, cal.corte)
    perfil = _perfil()
    ctx.log(f'Zonificando, adaptando y valorizando {len(inv.sistemas)} sistemas, cada uno con su sector típico…')

    def estudiar(inv_):
        return ve.vnr_por_sistema(inv_, tabla_costos=tabla, registro=registro, registro_sectores=sectores_norma,
                                  anexo2=a2, anexo6=a6, corrosivo=corrosivo, fecha=cal.corte, perfil=perfil)

    est = estudiar(inv)
    _etapa(ctx, 'formatos')
    fuente_inventario = {'origen': 'expediente VNR-GIS', 'via': inv.via, 'huella': inv.huella, 'tablas': inv.tablas,
                         'no_leidas': inv.no_leidas, 'excluidos': inv.excluidos}
    salida = ws.out_dir / CARPETA
    salida.mkdir(parents=True, exist_ok=True)
    ine = ve.ine_del_inventario(inv, a5, moneda=moneda)  # 108:RF-103 a RF-106
    formatos = ve.formatos_por_sistema(est, a2, a5, moneda=moneda, inv=inv, ine=(ine or {}).get('formatos', ()))
    if 'D1' in proc.formatos_de_la_guia(registro, cal.corte):
        if ine:
            formatos.extend(ine['formatos'])
        else:
            formatos.append(proc.formato_d1(a5, registro, ambito='unidades de gestión', moneda=moneda,
                                            fecha=cal.corte))
    a_comparar = list(formatos)
    existente = _existente_por_sistema(inv, est, tabla, registro, a2, cal.corte)  # 108:RF-101
    formatos.append(formato_resumen(existente, a2, a5, codigo='A1', ambito='empresa, metrado existente',
                                    moneda=moneda, clave='existente', cabecera=ve.cabecera_del_inventario(inv),
                                    tipo_metrado='existente'))
    sin_costo = sin_costo_sicodi([(s.sector_sicodi, s.estudio.resultado) for s in est.sistemas])   # 108:RF-158
    escribir_formatos(formatos, salida / LIBRO, notas=a5['notas'], sin_costo_sicodi=sin_costo)
    totales = _totales(est.total, est.total_declarado, sin_costo, est.resultado)
    altas_bajas, libro_ab = None, None
    if anterior is not None:  # 108:RF-65: art. 18, con la misma tabla de costos y el sector de cada sistema
        ctx.log(f'Altas y bajas del año frente a {origen_anterior}…')
        try:
            d = json.loads(anterior.read_text(encoding='utf-8'))
            if d.get('esquema') != ve.ESQUEMA:
                raise ValueError('el inventario anterior no es un expediente VNR-GIS con sus sistemas: las altas y '
                                 'bajas por sistema necesitan el sector de cada uno')
            ab, p0, p1 = ve.altas_y_bajas_por_sistema(estudiar(ve.de_dict(d)), est, tabla, registro, fecha=cal.corte)
            escribir_altas_bajas(ab, p0, p1, salida / LIBRO_ALTAS_BAJAS)
            libro_ab = f'{CARPETA}/{LIBRO_ALTAS_BAJAS}'
            altas_bajas = _resumen_altas_bajas(ab, origen_anterior)
        except (OSError, ValueError, KeyError) as exc:  # el VNR del año no depende de ellas: el fallo se dice
            altas_bajas = {'origen': origen_anterior, 'error': f'{exc.__class__.__name__}: {exc}'}
    huella = _archivar_inventario(ws, cal.corte, texto)
    r = est.resultado
    sistemas = [{'sistema': s.sistema, 'nombre': s.nombre, 'sector_tipico': s.sector_tipico,
                 'sector_sicodi': s.sector_sicodi, 'sector_guia': s.sector_guia, 'cita_sector': s.cita_sector,
                 'vnr_ie': s.estudio.resultado.vnr_ie, 'vnr_total': s.estudio.resultado.total_declarado,
                 'vnr_total_declarado': s.estudio.resultado.total is None and
                 s.estudio.resultado.total_declarado is not None,                       # 108:RF-158
                 'completo': s.estudio.resultado.completo, 'tramos_mt': len(s.estudio.adaptados_mt),
                 'tramos_bt': len(s.estudio.adaptados_bt), 'seds': len(s.estudio.seds)} for s in est.sistemas]
    from ...aplicacion.vad.vnr_adaptacion import mapa_geojson
    anexo4: dict[str, list[dict]] = {}
    for s in est.sistemas:  # 108:RF-121: cada fila con su sistema
        for tabla_a4, filas in s.estudio.anexo4.items():
            anexo4.setdefault(tabla_a4, []).extend({'sistema': s.sistema, **f} for f in filas)
    adaptacion = escribir_adaptacion(salida, mapa_geojson(est.mapa_mt, est.mapa_bt,
                                                          crs=perfil.get('crs_origen') or ''), anexo4)
    datos = {
        'sector': ', '.join(dict.fromkeys(s.sector_guia for s in est.sistemas)) or None,
        'sector_sicodi': ', '.join(dict.fromkeys(s.sector_sicodi for s in est.sistemas)) or None,
        'moneda': moneda, 'sicodi': nombre_sicodi, 'resolucion': resolucion, 'huella_sicodi': r.huella_costos,
        'formula': r.formula, 'vnr_ie': r.vnr_ie, 'vnr_ine': r.vnr_ine, **totales,
        'completo': est.completo, 'zonas_mt': est.mapa_mt.resumen(), 'zonas_bt': est.mapa_bt.resumen(),
        'tramos_mt': sum(x['tramos_mt'] for x in sistemas), 'tramos_bt': sum(x['tramos_bt'] for x in sistemas),
        'seds': [sed for s in est.sistemas for sed in s.estudio.seds],
        'partidas_sin_costo': [f'{h.item.codigo}: {h.motivo}' for h in r.huecos], 'huecos': est.huecos,
        # 108:RF-153: las conexiones fuera del VNR del VAD, medidas y con su motivo (no son huecos ni valen cero).
        'excluidas_por_norma': [{'codigo': x.item.codigo, 'cantidad': x.item.cantidad, 'origen': x.item.origen,
                                 'motivo': x.motivo} for x in r.excluidas],
        'anualidad_vnr_real': _anualidad(r), 'libro': f'{CARPETA}/{LIBRO}', 'calendario': cal.como_dict(),
        'validacion': validacion, 'formatos': proc.resumen_de_formatos(formatos), 'altas_bajas': altas_bajas,
        'libro_altas_bajas': libro_ab, 'comparacion_vigente': _comparacion(ws, a_comparar),
        'inventario': {'huella': huella, 'corte': cal.corte}, 'fuente_inventario': fuente_inventario,
        'sistemas': sistemas, **adaptacion, **_extras_del_expediente(inv, ine, existente, totales['vnr_total']),
    }
    if totales['vnr_total'] is not None:
        # 108:RF-78: el VAD lee el inventario del expediente en su contrato; sin el VNR total no hay referencia.
        # 108:RF-152: con el VNR de cada sistema por nivel (MT, SED, BT), que el VAD anualiza sistema por sistema.
        # 108:RF-158: con las partidas sin costo en el SICODI vigente declaradas, el VAD lo recibe dicho.
        ve.guardar_para_vad(ws.root, inv, vnr_total=totales['vnr_total'], moneda=moneda,
                            por_nivel={s.sistema: ve.vnr_por_nivel(s.estudio.resultado, a2) for s in est.sistemas},
                            sin_costo_sicodi=sin_costo)
    publicar_duradero(salida / RESULTADO, json.dumps(datos, ensure_ascii=False, indent=1))
    ctx.log(f'VNR {"completo" if est.completo else "con huecos"} de {len(est.sistemas)} sistemas: '
            f'{r.vnr_ie:,.2f} {moneda}')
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

    @app.get('/api/workspaces/{wid}/vnr/costos_empresa', response_model=CostosEmpresa)
    def vnr_costos_empresa(wid: str) -> dict:
        """108:RF-159: los costos sustentados de la empresa para lo que el SICODI vigente no costea."""
        return {'costos': leer_costos_empresa(ws_or_404(wid))}

    @app.post('/api/workspaces/{wid}/vnr/costos_empresa', response_model=CostosEmpresa)
    def vnr_cargar_costos_empresa(wid: str, cuerpo: CostosEmpresa) -> dict:
        """108:RF-159: carga o reemplaza (por código, tensión, secundario y sector típico) el costo de partidas sin
        costo en el SICODI vigente, cada uno con su sustento (Guía RCD 232-2017, art. 16.3). El estudio siguiente los
        usa solo donde el SICODI no da costo, anotados con su sustento."""
        from ...aplicacion.vad.vnr_guia import VnrGuiaError, validar_costos_de_empresa
        ws = ws_or_404(wid)
        try:
            nuevos = validar_costos_de_empresa([c.model_dump(exclude_none=True) for c in cuerpo.costos])
        except VnrGuiaError as exc:
            raise HTTPException(400, str(exc)) from None
        hoy = date.today().isoformat()
        clave = lambda d: (d['codigo'], d['tension'], d['secundario'], d['sector'])  # noqa: E731
        todos = {clave(d): d for d in leer_costos_empresa(ws)}
        todos.update({clave(d): {**d, 'fecha': d.get('fecha') or hoy} for d in nuevos})
        lista = [todos[k] for k in sorted(todos)]
        ruta = Path(ws.root) / COSTOS_EMPRESA
        ruta.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(ruta, {'costos': lista})
        return {'costos': lista}

    @app.get('/api/workspaces/{wid}/vnr/procedimiento', response_model=VnrProcedimientoRespuesta)
    def vnr_procedimiento(wid: str, anio_remision: int | None = Query(None, ge=1991, le=2200)) -> dict:
        """108:RF-61 a RF-63: la secuencia de la Guía con su estado, el corte y el plazo del año de remisión, y lo que el
        espacio ya tiene (red, SICODI con su resolución, sectores, moneda e inventario anterior)."""
        return procedimiento(ws_or_404(wid), _anio_remision(anio_remision, None))

    @app.post(ruta, status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def vnr_lanzar(wid: str, sector: str = Form(''), sector_sicodi: str = Form(''), resolucion: str = Form(''),
                   anio: int | None = Form(None), anio_remision: int | None = Form(None), moneda: str = Form(''),
                   canonical: UploadFile | None = File(None), sicodi: UploadFile | None = File(None),
                   fuente_sicodi: str | None = Form(None), anterior: UploadFile | None = File(None)) -> dict:
        """108 T28, T62 y 109:RF-25/26: lanza el estudio VNR en un trabajo del motor. El inventario es, por defecto, la
        red que dejó la carga del espacio; el SICODI, el libro de la empresa elegido o el vigente, con su resolución
        registrada. El año sale del año de remisión (108:RF-62); el sector del SICODI, del inventario si declara uno
        solo (108:RF-63); la moneda, la del último estudio. ``anterior`` es el inventario del corte anterior (art. 18).
        Con el expediente que declara el sector de cada sistema, ``sector`` no hace falta: cada sistema va con el suyo
        (108:RF-87)."""
        ws = ws_or_404(wid)
        sector = sector.strip()
        if sector and sector not in SECTORES_GUIA:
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

        cual = f'sector {sector}' if sector else 'cada sistema con su sector'
        return submit(ws, 'vnr_estudio', f'Estudio VNR (Guía 232-2017), {cual}, remisión {anio_rem}', trabajo)
