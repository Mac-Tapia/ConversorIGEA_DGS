"""Adaptador de un paquete VNR-GIS custodiado."""

from __future__ import annotations

from pathlib import Path

from ...puertos import VERSION_PUERTOS, Modulo
from ...puertos.sources.base import SourceLoadResult, provenance, validate_snapshot
from ...dominio.sources.snapshot import SourceSnapshot

#: 080:RF-49: cuántas filas de otra empresa se citan en el aviso y en la procedencia de la carga.
EJEMPLOS_AJENAS = 20


class VnrSourceAdapter:
    mode = 'vnr'

    def __init__(self, *, company: str | None = None, period: str | None = None) -> None:
        self.company = company
        self.period = period

    def load(self, snapshot: SourceSnapshot, *, aliases: dict[str, str]) -> SourceLoadResult:
        del aliases
        validate_snapshot(
            snapshot,
            mode=self.mode,
            allowed={'vnr_package'},
            required={'vnr_package'},
        )
        from convertersmartgrid.adaptadores.entrada.vnr.application.cymdist_bridge import (
            canonical_to_cymdist, patron_cable_del_perfil)
        from convertersmartgrid.adaptadores.entrada.vnr.pipeline import canonicalize_vnr_package, safe_extract_package

        package = snapshot.files['vnr_package'].path
        from convertersmartgrid.adaptadores.entrada.vnr.connectors.sqlserver_vnr import es_copia_sql

        # La copia de SQL Server, con «.bak» o sin extensión (caso real, 2026-11-01).
        if Path(package).suffix.lower() == '.bak' or es_copia_sql(package):
            return self._cargar_copia_sql(snapshot, Path(package))
        extracted = safe_extract_package(package, snapshot.root / 'derivados' / 'vnr')
        canonical, scope = canonicalize_vnr_package(
            extracted.destination,
            company=self.company,
            period=self.period,
        )
        bridge = canonical_to_cymdist(canonical.model, source_path=package,
                                      patron_cable=patron_cable_del_perfil())
        _guardar_red(snapshot.root, canonical.model, scope.get('company') or '')
        source = provenance(snapshot)
        source.update({
            'company': scope['company'],
            'period': scope['period'],
            'package_format': extracted.format,
            'extracted_files': len(extracted.files),
            'canonical_counts': canonical.model.counts(),
            'bridge_issues': bridge.issues,
            # 080:RF-56: las puertas A–H, solo para informar; nunca bloquean la carga.
            'puertas_vnr': puertas_informativas(canonical.model),
        })
        # 080:RF-55: lo que la vía de capas aún no modela va delante del resumen, no solo en metadata.
        if aviso := aviso_de_capas_sin_modelar(canonical.model.metadata):
            source['capas_sin_modelar'] = canonical.model.metadata['capas_sin_modelar']
            source['puertas_vnr']['resumen'] = f"{aviso} {source['puertas_vnr'].get('resumen') or ''}".strip()
        return SourceLoadResult(
            dataset=bridge.dataset,
            catalog_report=None,
            readiness=bridge.readiness,
            provenance=source,
        )

    def _cargar_copia_sql(self, snapshot: SourceSnapshot, bak: Path) -> SourceLoadResult:
        """Spec 023: la copia de SQL Server de VNR-GIS de cualquier concesionaria."""
        import os

        from convertersmartgrid.adaptadores.entrada.vnr.application.cymdist_bridge import (
            canonical_to_cymdist, patron_cable_del_perfil)
        from convertersmartgrid.adaptadores.entrada.vnr.connectors.sqlserver_vnr import SERVIDOR, cargar_copia

        servidor = os.environ.get('CSG_SQLSERVER', SERVIDOR)
        original = Path(snapshot.files['vnr_package'].source_path or bak)
        modelo, avisos, alcance = cargar_copia(bak, servidor=servidor,
                                               vecinas=[original.parent])
        # 080:RF-49: el catálogo de esta empresa, sin filas de otra.
        from ...aplicacion.reglas import catalogo_de_empresa

        catalogo = catalogo_de_empresa(alcance['company'])
        fichas = fichas_del_catalogo(modelo, catalogo)
        ampliado = ampliar_con_lo_que_falta(modelo, origen=f"{alcance['company']} ({bak.name})",
                                            catalogo=catalogo)
        if ampliado:
            fichas = fichas_del_catalogo(modelo, catalogo)
        # 080:RF-49: un fichero con filas añadidas al aparecer otra empresa (copiado de otra carpeta, un código de
        # empresa cambiado) se dice en la carga, con sus códigos; no la bloquea: el operador decide si las quita.
        from ...aplicacion.catalog import filas_de_otra_empresa

        ajenas = filas_de_otra_empresa(catalogo, alcance['company'])
        if ajenas:
            avisos.append({
                'code': 'CATALOGO_CON_FILAS_DE_OTRA_EMPRESA', 'source_id': catalogo.name,
                'detalle': ((f'1 fila del catálogo de {alcance["company"]} es' if len(ajenas) == 1 else
                             f'{len(ajenas)} filas del catálogo de {alcance["company"]} son') + ' de otra empresa: '
                            + ', '.join(f"{f['codigo']} ({f['motivo']})" for f in ajenas[:EJEMPLOS_AJENAS]))})
        bridge = canonical_to_cymdist(modelo, source_path=bak, patron_cable=patron_cable_del_perfil())
        _guardar_red(snapshot.root, modelo, alcance.get('company') or '')
        expediente = _guardar_expediente(snapshot.root, bak, alcance)
        source = provenance(snapshot)
        source.update({
            'company': alcance['company'],
            'period': alcance['period'],
            'crs': modelo.metadata.get('source_crs'),                       # 055:RF-7: la dice su empresa
            'package_format': 'sqlserver_bak',
            'sqlserver': alcance,
            'canonical_counts': modelo.counts(),
            'vnr_avisos': avisos,
            'fichas_del_catalogo': fichas,
            'catalogo_ampliado': ampliado,
            'catalogo_filas_de_otra_empresa': ajenas[:EJEMPLOS_AJENAS],
            'bridge_issues': bridge.issues,
            # 080:RF-56: las puertas A–H, solo para informar; nunca bloquean la carga.
            'puertas_vnr': puertas_informativas(modelo),
            'expediente_vnr': expediente,
        })
        return SourceLoadResult(
            dataset=bridge.dataset,
            catalog_report=None,
            readiness=bridge.readiness,
            provenance=source,
        )


def _guardar_expediente(raiz, bak: Path, alcance: dict) -> dict:
    """108:RF-71, RF-75: el expediente VNR-GIS completo (red y parámetros) para el estudio VNR y el VAD, leído de las
    mismas bases que acaba de restaurar la carga (no se restaura dos veces) y con su copia abierta en SQLite en el
    espacio. Nunca tumba la carga para el simulador: si no se puede leer, se dice por qué."""
    from convertersmartgrid.adaptadores.entrada.vnr.connectors.expediente_vnr import leer_de_bases
    from ..vad import vnr_expediente as ve

    raiz = Path(raiz)
    if raiz.parent.name == 'runs':
        raiz = raiz.parent.parent
    try:
        exp = leer_de_bases(alcance['servidor'], alcance['base_red'], alcance.get('base_parametros'), bak=bak,
                            carpeta_abierta=raiz / 'derivados' / 'vnr' / 'abierta')
        inv = ve.inventario(exp)
        ve.guardar_en_espacio(raiz, inv)
        return {'via': inv.via, 'huella': inv.huella, 'elementos': len(inv.elementos), 'huecos': inv.huecos[:20],
                'no_leidas': inv.no_leidas}
    except Exception as exc:  # noqa: BLE001 - el expediente es para el estudio VNR: su fallo se dice, no tumba la carga
        return {'error': f'{exc.__class__.__name__}: {str(exc)[:300]}'}


#: 080:RF-55: cómo se nombra cada rol en la frase para el operador, en singular y en plural. De los roles reconocidos
#: se cuentan sus objetos; de las capas que no se reconocen, las capas.
NOMBRE_DEL_ROL = {'tramos_bt': ('tramo de baja tensión', 'tramos de baja tensión'), 'sed': ('SED', 'SED'),
                  'nodos': ('nodo', 'nodos'), 'equipos': ('equipo', 'equipos'),
                  '': ('capa sin reconocer', 'capas sin reconocer')}


def _guardar_red(raiz, modelo, empresa: str) -> None:
    """109:RF-26: la red convertida queda en el espacio para los módulos (estudio VNR, PIT, VAD…), del mismo conversor
    para todos: no se vuelve a pedir el inventario en cada pestaña."""
    from pathlib import Path
    from convertersmartgrid.aplicacion import fuentes_empresa
    raiz = Path(raiz)
    if raiz.parent.name == 'runs':  # la carga web trabaja en <espacio>/runs/<id>: la red es del espacio
        raiz = raiz.parent.parent
    alimentadores = sorted({s.feeder_id for s in modelo.sections if s.feeder_id})
    fuentes_empresa.guardar_red(raiz, fuente='vnr', empresa=empresa, alimentadores=alimentadores,
                                canonical=modelo.to_dict())


def _enumerar(partes: list[str]) -> str:
    return partes[0] if len(partes) == 1 else f"{', '.join(partes[:-1])} y {partes[-1]}"


def aviso_de_capas_sin_modelar(metadata: dict) -> str | None:
    """080:RF-55: la frase que va DELANTE en el resultado de la carga cuando el paquete trae capas que la vía de capas
    no modela (las capas sin reconocer, o un rol que no lee): qué entró y qué quedó fuera, por rol. Sin ellas, ``None``.

    El auditor (2026-11-14): no basta con un aviso escondido en metadata; el operador debe verlo en la primera línea.
    Ejemplo: «Solo se modelaron los tramos de media tensión; quedaron fuera 12 tramos de baja tensión, 3 SED y 2 capas
    sin reconocer.»
    """
    otras = (metadata or {}).get('capas_sin_modelar') or []
    if not otras:
        return None
    por_rol: dict[str, int] = {}
    for capa in otras:
        rol = str(capa.get('rol') or '')
        por_rol[rol] = por_rol.get(rol, 0) + (1 if not rol else int(capa.get('registros') or 0))
    partes = []
    for rol, n in por_rol.items():
        singular, plural = NOMBRE_DEL_ROL.get(rol, (rol, rol))
        partes.append(f'{n} {singular if n == 1 else plural}')
    # 080:RF-55: la vía de capas también modela nodos, SED, equipos y tramos BT; la frase dice lo que sí entró
    # (un rol cuenta como modelado si alguna de sus capas entró y ninguna quedó fuera).
    leidos = ({str(c.get('rol') or '') for c in (metadata or {}).get('capas') or []}
              - {str(c.get('rol') or '') for c in otras})
    modelados = ['los tramos de media tensión'] + [nombre for rol, nombre in MODELADOS_POR_ROL if rol in leidos]
    if len(modelados) == 1:
        return f'Solo se modelaron los tramos de media tensión; quedaron fuera {_enumerar(partes)}.'
    return f'Se modelaron {_enumerar(modelados)}; quedaron fuera {_enumerar(partes)}.'


#: 080:RF-55: los roles que la vía de capas modela además de los tramos MT, como se dicen al operador.
MODELADOS_POR_ROL = (('nodos', 'los nodos'), ('sed', 'las SED'), ('equipos', 'los equipos'),
                     ('tramos_bt', 'los tramos de baja tensión'))


def puertas_informativas(modelo) -> dict:
    """080:RF-56: veredicto e incidencias de las puertas A–H del modelo, sin bloquear nunca.

    La web y el CLI cargan por aquí: antes solo el CLI de VNR corría las puertas, y el
    operador no veía en la web las incidencias de G y H.
    """
    try:
        from convertersmartgrid.adaptadores.entrada.vnr.application.services import VnrApplicationService

        return VnrApplicationService().informar(modelo)
    except Exception as exc:  # noqa: BLE001 - informar nunca tumba la carga
        return {'informativo': True, 'bloquea': False, 'readiness': 'NO_EVALUADO', 'resultados': [],
                'incidencias': [{'gate': '', 'label': 'Evaluación de las puertas',
                                 'detail': f'No se completó: {type(exc).__name__}: {exc}'[:300],
                                 'bloquea': False}],
                'missing_simulator': [],
                'resumen': 'Revisión de la red: 1 aviso (la revisión no se completó); no impiden convertir.'}


def ampliar_con_lo_que_falta(modelo, *, origen: str = '', catalogo: Path | None = None) -> list[dict]:
    """Añade al catálogo los códigos del modelo que no tienen R y X (053:RF-1, RF-7).

    El catálogo es uno y universal (RF-8): crece con cada conversión y se vuelve a aplicar en
    esta misma. Sin catálogo no hay dónde crecer y no se hace nada.
    """
    from ...aplicacion.catalog import ampliar_catalogo
    from ...aplicacion.reglas import catalogo_del_proyecto

    ruta = catalogo or catalogo_del_proyecto()
    faltan = [t.conductor_code for t in getattr(modelo, 'conductor_types', []) or []
              if t.r1_ohm_km is None or t.x1_ohm_km is None]
    if ruta is None or not faltan:
        return []
    return [{'codigo': f['codigo'], 'estado': f['estado'], 'observaciones': f['observaciones']}
            for f in ampliar_catalogo(ruta, faltan, origen=origen)]


def fichas_del_catalogo(modelo, catalogo: Path | None = None) -> dict[str, int]:
    """R, X y amperios de cada tipo de conductor del modelo, del catálogo del proyecto (023:RF-10).

    VNR-GIS no trae parámetros eléctricos, solo la norma (material y sección). El catálogo
    de parámetros del proyecto los tiene por el mismo código: la ficha si su estado lo
    permite y, si no, el valor del modelo de la empresa. Sin catálogo, el resolvedor sigue
    buscando por material y sección. Devuelve cuántos tipos se completaron y cuántos no.
    """
    from ...aplicacion.catalog import ESTADOS_QUE_CORRIGEN
    from ...aplicacion.reglas import catalogo_del_proyecto

    ruta = catalogo or catalogo_del_proyecto()
    tipos = list(getattr(modelo, 'conductor_types', []) or [])
    if ruta is None or not tipos:
        return {'completados': 0, 'sin_ficha': len(tipos)}
    from openpyxl import load_workbook

    filas: dict[str, dict] = {}
    wb = load_workbook(ruta, read_only=True, data_only=True)
    try:
        for hoja in ('conductores_aereos', 'cables_subterraneos'):
            if hoja not in wb.sheetnames:
                continue
            valores = list(wb[hoja].iter_rows(values_only=True))
            if not valores:
                continue
            cabecera = [str(c or '') for c in valores[0]]
            for v in valores[1:]:
                fila = dict(zip(cabecera, v))
                if fila.get('codigo'):
                    filas[str(fila['codigo']).strip()] = fila
    finally:
        # Un libro en solo lectura deja el fichero abierto: en Windows bloqueaba que el
        # catálogo creciera en la misma conversión (053:RF-7).
        wb.close()

    def valor(fila, nombre, unidad):
        ficha = fila.get(f'{nombre}_ficha_{unidad}')
        if ficha is not None and str(fila.get('estado') or '') in ESTADOS_QUE_CORRIGEN:
            return float(ficha)
        modelo_ = fila.get(f'{nombre}_modelo_{unidad}')
        return None if modelo_ is None else float(modelo_)

    # R, X y amperios dependen del material y la sección, no de la tensión ni de las fases:
    # en la norma VNR son sus cinco primeros caracteres («AA050», «CU016», «N2035»). El
    # catálogo de una distribuidora real pone «D» también a las redes de 22,9 kV, así que «AA05003G»
    # (o el monofásico «AA05001D») toma la ficha de «AA05003D» (Ica, 2026-10-18).
    por_familia: dict[str, dict] = {}
    for codigo in sorted(filas):
        por_familia.setdefault(codigo[:5], filas[codigo])
    from ...aplicacion.catalog import clase_de_fila

    completados = 0
    for tipo in tipos:
        codigo = tipo.conductor_code
        fila = filas.get(codigo) or filas.get(codigo[:-1]) or por_familia.get(codigo[:5])
        if fila is None:
            continue
        # 080:RF-58: el cable de esta ficha, para que la capacitancia sea la del mismo cable.
        tipo.clase_cable_rx = clase_de_fila(fila, filas) or ''
        tipo.r1_ohm_km = valor(fila, 'R1', 'ohm_km')
        tipo.x1_ohm_km = valor(fila, 'X1', 'ohm_km')
        tipo.r0_ohm_km = valor(fila, 'R0', 'ohm_km')
        tipo.x0_ohm_km = valor(fila, 'X0', 'ohm_km')
        tipo.ampacity_a = valor(fila, 'ampacidad', 'A')
        completados += all(x is not None for x in (tipo.r1_ohm_km, tipo.x1_ohm_km,
                                                   tipo.r0_ohm_km, tipo.x0_ohm_km))
    return {'completados': completados, 'sin_ficha': len(tipos) - completados}


MODULO = Modulo('lector-vnr', 'lector', VERSION_PUERTOS, VnrSourceAdapter)
