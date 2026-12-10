"""La línea del VAD de punta a punta desde el caso, tramo A (spec 108, T30; RF-26).

Tras armar la empresa modelo sistema por sistema (``vad.trabajo``), la línea encadena lo que el estudio entrega con lo
que el caso trae, en el orden del TdR. Tramo B, sobre la red y las fuentes de la empresa del espacio (109:RF-25, RF-26):

a. modelo rural: la red real convertida del espacio (``modelo_rural.armar_modelo_rural``), en solo lectura;
b. dimensionamiento: la empresa modelo sobre la traza real (``dimensionamiento.dimensionar``), con ``estudio.dimensionamiento``
   del caso (rangos económicos, demanda por SED, tabla de potencias, sector, tipo de SED, factor de carga, corrosivos);
c. costo estándar: la red dimensionada valorada con el SICODI vigente de la empresa (``costos.costo_estandar``), firmado tal
   como llega, con ``estudio.costo`` (resolución, año, moneda, fuente, estructura por alimentador y código de cada SED).

Tramo A:

1. resultados: el VAD por sistema y de la empresa (``resultados_vad.calcular_vad``), con los ``resultados`` de cada
   sistema del caso (su ámbito, su moneda, los valores de las fórmulas y sus variantes);
2. PIDE: el VAD ajustado con el PIDE aprobado (``pide_vad.incorporar_pide``), con ``estudio.pide`` del caso; con las
   obras por año (contrato v2), la anualidad de cada una desde su año de entrada, sin lo que el VAD ya reconoce, y las
   que entran después del corte del VNR nombradas en el informe (108:RF-29 a RF-34);
2b. cargos adicionales: innovación, plan SMI y factor de reajuste por calidad (``cargos_adicionales.evaluar_cargos``),
   con ``estudio.cargos_adicionales`` (108:RF-95);
2c. caracterización: los factores básicos del Anexo 4 (``caracterizacion.caracterizar``) desde la medición de 15 min
   de ``estudio.caracterizacion``, antes de las partes de los TdR, cuyo muestreo los completa (108:RF-4);
3. calidad: la verificación del numeral 6.11 (``calidad.verificar_calidad``), con ``estudio.calidad``;
4. explotación: los costos estándar por rubro (``costos_explotacion.costear``), con la ``explotacion`` de cada sistema;
4b. COyM: el COyM técnico del Anexo 7 (``coym.coym_tecnico``) con los costos unitarios de ``estudio.coym`` y las
   cantidades del caso o de la red dimensionada (108:RF-8, RF-9, RF-13);
4c. balance: el del formato A-VI de la red real y el adaptado con las pérdidas estándar (``balance.balance_real`` y
   ``balance.balance_adaptado``), con ``estudio.balance`` (108:RF-8, RF-9, RF-13);
5. tablas: el libro de las Tablas de Resultados (``tablas_resultados.escribir_tablas``): la 13 con el VAD por sistema;
6. informes: el de Resultados Relevantes y el del Estudio (``informes``), con las cifras que salen de los pasos;
7. entregables: los Formatos A y B en Excel desde las tablas del anexo 2 de cada sistema, los mapas del Anexo 9 y el
   manifiesto de fuentes de ``estudio.entregables`` (``entregables``; 108:RF-9, RF-11, RF-13), en ``entregables/``.

Cada paso sin su entrada se queda en «sin_entrada» con su hueco nombrado, y uno que falla no tumba a los siguientes
(P6); nada se rellena. La línea deja ``linea.json`` (el estado de cada paso) y ``contenido_informes.json`` (lo que el
Informe Definitivo vuelve a usar) en la carpeta del estudio.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ...dominio.util import write_json_atomic
from ...aplicacion.vad import VadError
from ...aplicacion.vad.estudio import cargar_estudio, carpeta_estudio

PASOS_LINEA = ('modelo_rural', 'dimensionamiento', 'costo_estandar', 'resultados', 'pide', 'cargos_adicionales',
               'caracterizacion', 'complementos_tdr', 'calidad', 'explotacion', 'coym', 'balance', 'tablas', 'informes',
               'entregables')
#: 108:RF-4: los factores básicos del Anexo 4 (factor de carga, coincidencia, pérdidas y curvas típicas).
CARACTERIZACION = 'caracterizacion_anexo4.json'
#: 108:RF-8, RF-13: el COyM técnico del Anexo 7 y el balance del A-VI (real y adaptado).
COYM = 'coym_tecnico.json'
BALANCE = 'balance.json'
#: 108:RF-11: la carpeta de los entregables (Formatos A y B, mapas del Anexo 9 y manifiesto de fuentes) y su índice.
ENTREGABLES = 'entregables'
INDICE_ENTREGABLES = 'entregables.json'
#: 108:RF-95: los tres cargos adicionales de la etapa III (innovación, SMI y factor de reajuste por calidad).
CARGOS_ADICIONALES = 'cargos_adicionales.json'
#: 108:RF-145: las partes de los TdR de 108:RF-123 a RF-144, con su hueco o su resultado y la cita de cada unidad.
COMPLEMENTOS_TDR = 'complementos_tdr.json'
#: Capítulos del Informe del Estudio (numeral 9.1) que llenan los cargos adicionales: 5 reajuste por calidad,
#: 6 innovación, 7 plan SMI y 8 planes de inversión del FONAFE.
CAP_REAJUSTE, CAP_INNOVACION, CAP_SMI, CAP_FONAFE = '5', '6', '7', '8'
LINEA = 'linea.json'
CONTENIDO = 'contenido_informes.json'
TABLAS = 'tablas_resultados.xlsx'
#: 108:RF-30, RF-34: la anualidad año a año de las obras del PIDE (contrato v2) y su VNR para la TIR.
PIDE_POR_ANIO = 'pide_por_anio.json'
#: Las claves del caso: por sistema (en ``sistemas``) y del estudio (en ``estudio``).
#: «anexo2» son las tablas de la empresa (Formatos A) y «anexo2_modelo», las de la empresa modelo (Formatos B).
POR_SISTEMA = ('anexo2', 'anexo2_modelo', 'resultados', 'explotacion')
#: «pide_cabecera» (108:RF-148): sin «pide», la aprobación, el VAD base, los niveles y el nivel de las obras con que se
#: toman las obras de la última corrida del PIDE por años del espacio.
DEL_ESTUDIO = ('dimensionamiento', 'costo', 'pide', 'pide_cabecera', 'calidad', 'cargos_adicionales',
               'complementos_tdr', 'caracterizacion', 'coym', 'balance', 'entregables')
#: Apartados del Anexo 3 (Informe de Resultados Relevantes) y del Informe del Estudio que la línea llena.
APARTADO_RESULTADOS, APARTADO_CALIDAD, APARTADO_COSTOS, APARTADO_PIDE = '9', '7', '5', '12'
#: Los apartados del Anexo 3 del balance de energía y potencia y de las pérdidas estándar.
APARTADO_BALANCE, APARTADO_PERDIDAS = '3', '6'
_MAGNITUD = {'energia_mwh': 'energía', 'potencia_kw': 'potencia'}
#: El apartado del Anexo 3 del Valor Nuevo de Reemplazo, que llena el costo estándar del tramo B.
APARTADO_VNR = '4'


def leer_estudio_del_caso(carpeta: Path | str) -> dict[str, str]:
    """Las entradas del estudio en ``sistemas.json`` (``{"estudio": {"pide": ruta, "calidad": ruta}}``), con rutas
    dentro de la carpeta del caso; sin la clave, ninguna."""
    carpeta = Path(carpeta)
    datos = json.loads((carpeta / 'sistemas.json').read_text(encoding='utf-8'))
    estudio = datos.get('estudio') if isinstance(datos, Mapping) else None
    if estudio is None:
        return {}
    if not isinstance(estudio, Mapping):
        raise VadError('sistemas.json: «estudio» tiene que ser un objeto {paso: ruta}')
    raiz = carpeta.resolve()
    salida = {}
    for paso, rel in estudio.items():
        if paso not in DEL_ESTUDIO:
            raise VadError(f'sistemas.json: «estudio» no tiene el paso {paso!r}; los del estudio son {DEL_ESTUDIO}')
        ruta = (carpeta / str(rel)).resolve()
        if not ruta.is_relative_to(raiz):
            raise VadError(f'sistemas.json: {rel} sale de la carpeta del caso')
        salida[str(paso)] = str(ruta)
    return salida


def _json(ruta: str) -> Any:
    return json.loads(Path(ruta).read_text(encoding='utf-8'))


# ------------------------------------------------------------------ 108:RF-152: las variables del VAD por sistema
#: Cada variable de las fórmulas del VAD (TdR 8.1 a 8.4) que el estudio toma del vigente: la clase del insumo (116:RF-22),
#: la hoja y las cabeceras de sus columnas; las del cargo fijo suman todas sus opciones tarifarias (CCCL y NCL). Los
#: libros «Inputs VAD» del vigente de la empresa de prueba (2026-12-09) las traen así, una fila por sistema eléctrico.
VARIABLES_DEL_VIGENTE = (
    ('MWMT', 'demanda', 'Demanda', ('KW MT',)), ('MWBT', 'demanda', 'Demanda', ('KW BT',)),
    ('OyMMT', 'opex', 'Opex', ('MT',)), ('OyMBT', 'opex', 'Opex', ('BT',)), ('OyMSED', 'opex', 'Opex', ('SED',)),
    ('VNRNE', 'opex', 'VNR_NE', ('TOTAL - VNR NE',)),
    ('CCCL', 'opex', 'CF', ('CFE', 'CFS', 'CFH', 'CFEAP', 'CCSP', 'CFHCO')),
    ('NCL', 'opex', 'Clientes', ('CFE', 'CFS', 'CFH', 'CFEAP', 'CCSP', 'CFHCO')))
#: El código del sistema eléctrico al inicio del nombre («SE0044_…», «SR0043 …», «SE1045_SER_…»).
_CODIGO_SISTEMA = re.compile(r'^\s*(S[ER]\d{4})')
NIVELES_VAD = ('MT', 'SED', 'BT')
RESULTADOS_DEL_SISTEMA = 'resultados_{}.json'


def _cabecera(texto: Any) -> str:
    t = unicodedata.normalize('NFKD', str(texto or '').upper())
    return ' '.join(''.join(ch for ch in t if not unicodedata.combining(ch)).split())


def _tabla_por_sistema(filas: list[list[Any]], cabeceras: tuple[str, ...]) -> tuple[int, int, list[int]] | None:
    """(fila de la cabecera, columna del sistema, columnas de las cabeceras) de la primera tabla de la hoja con
    «SISTEMA ELECTRICO», todas las cabeceras a su derecha y al menos un sistema debajo. La hoja Opex del vigente de
    prueba tiene arriba otra tabla con «SISTEMA ELECTRICO», MT, BT y SED (los totales), sin ningún sistema debajo."""
    for i, f in enumerate(filas):
        textos = [_cabecera(x) for x in f]
        for col_sis, t in enumerate(textos):
            if t != 'SISTEMA ELECTRICO':
                continue
            cols = [next((j for j in range(col_sis + 1, len(textos)) if textos[j] == c), None) for c in cabeceras]
            if None not in cols and any(_CODIGO_SISTEMA.match(str(g[col_sis] if col_sis < len(g) else '') or '')
                                        for g in filas[i + 1:]):
                return i, col_sis, cols
    return None


def variables_del_vigente(insumos: Mapping[str, str | Path]) -> tuple[dict[str, dict[str, float]], list[str]]:
    """108:RF-152: las variables por sistema de los libros «Inputs VAD» del vigente (demanda, COyM, VNR no eléctrico,
    costo comercial y clientes), por el código de cada sistema. Cada hoja se lee por sus cabeceras, nunca por su
    posición; lo que no está (el insumo, la hoja, la columna o un número) es un hueco nombrado, nunca 0."""
    from ...aplicacion.demanda_medida import abrir_libro, filas_de_hoja

    salida: dict[str, dict[str, float]] = {}
    huecos: list[str] = []
    libros: dict[str, Any] = {}
    for variable, clase, hoja, cabeceras in VARIABLES_DEL_VIGENTE:
        ruta = insumos.get(clase)
        if not ruta:
            huecos.append(f'{variable}: el vigente no registra el insumo «{clase}» (116:RF-22)')
            continue
        if clase not in libros:
            libros[clase] = abrir_libro(Path(ruta))
        if hoja not in libros[clase].sheet_names:
            huecos.append(f'{variable}: el insumo «{clase}» no tiene la hoja «{hoja}»')
            continue
        filas = filas_de_hoja(libros[clase], hoja)
        tabla = _tabla_por_sistema(filas, cabeceras)
        if tabla is None:
            huecos.append(f'{variable}: la hoja «{hoja}» no tiene una tabla con «SISTEMA ELECTRICO», '
                          f'{", ".join(cabeceras)} y una fila por sistema')
            continue
        cab, col_sis, cols = tabla
        for f in filas[cab + 1:]:
            m = _CODIGO_SISTEMA.match(str(f[col_sis] if col_sis < len(f) else '') or '')
            if not m:
                continue
            celdas = [f[j] if j < len(f) else None for j in cols]
            # Varias columnas (las opciones tarifarias del cargo fijo): una vacía es una opción que el sistema no tiene;
            # al menos una con número. Un texto o una sola columna vacía son un hueco.
            numeros = [x for x in celdas if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)]
            vacias = sum(1 for x in celdas if x in (None, ''))
            if numeros and len(numeros) + (vacias if len(cols) > 1 else 0) == len(cols):
                salida.setdefault(m.group(1), {})[variable] = float(sum(numeros))
            else:
                huecos.append(f'{m.group(1)} · {variable}: «{hoja}» no trae un número')
    return salida, huecos


def resultados_del_vigente(carpeta_caso: Path | str, insumos: Mapping[str, str | Path], registro: Any, *,
                           fecha: str | None = None, ambito: str = 'lce', moneda: str = 'USD') -> dict[str, list[str]]:
    """108:RF-152: los «resultados» de cada sistema del caso armado desde el espacio (108:RF-40): la anualidad del VNR
    por nivel con el VNR del estudio del espacio (108:RF-78) y el FRC del registro, y el COyM, el mercado y el cargo
    fijo de los libros del vigente. El VNR no eléctrico del sistema se reparte entre MT, SED y BT en proporción a su
    VNR eléctrico, como el vigente. Escribe ``resultados_<sistema>.json`` y su paso en ``sistemas.json``, y devuelve los
    huecos de cada sistema: una variable que falta deja su concepto como hueco del VAD, nunca 0."""
    from .costos import factores_anualidad

    carpeta = Path(carpeta_caso)
    caso = json.loads((carpeta / 'sistemas.json').read_text(encoding='utf-8'))
    variables, huecos_lectura = variables_del_vigente(insumos)
    _vida, frc, _citas = factores_anualidad(registro, fecha)
    salida: dict[str, list[str]] = {}
    for sistema, pasos in sorted((caso.get('sistemas') or {}).items()):
        pasos = pasos if isinstance(pasos, dict) else {}
        caso['sistemas'][sistema] = pasos
        huecos = [h for h in huecos_lectura if h.startswith(f'{sistema} ·')]
        de_vigente = variables.get(sistema)
        valores: dict[str, float] = {}
        if de_vigente is None:
            huecos.append(f'{sistema}: los libros del vigente no lo traen')
        else:
            valores.update({k: v for k, v in de_vigente.items() if k != 'VNRNE'})
            huecos += [f'{sistema}: {v} no está en la hoja «{h}» del vigente' for v, _c, h, _ in VARIABLES_DEL_VIGENTE
                       if v not in de_vigente and not any(x.startswith(f'{sistema} · {v}:') for x in huecos)]
        rel = pasos.get('inventario_vnr')
        parte = json.loads((carpeta / rel).read_text(encoding='utf-8')) if rel else {}
        vnr = parte.get('vnr_por_nivel') or {}
        # El SER va por la LGER (TdR 8): sus conceptos piden la variante de la propiedad, que el caso declara.
        ambito_s = 'lger' if 'SER' in str(parte.get('sector_tipico') or '').upper() else ambito
        niveles = {n: vnr.get(n) for n in NIVELES_VAD}
        ne = (de_vigente or {}).get('VNRNE')
        if any(not isinstance(v, (int, float)) for v in niveles.values()):
            huecos.append(f'{sistema}: sin el VNR por nivel del estudio del espacio (el estudio VNR no salió completo, '
                          '108:RF-78): sin anualidad')
        elif ne is None:
            huecos.append(f'{sistema}: sin el VNR no eléctrico del vigente: sin anualidad')
        else:
            electrico = sum(niveles.values())
            for n, v in niveles.items():
                valores[f'aVNR{n}'] = (v + (ne * v / electrico if electrico else 0.0)) * frc
        nombre = RESULTADOS_DEL_SISTEMA.format(sistema)
        write_json_atomic(carpeta / nombre, {'ambito': ambito_s, 'moneda': moneda, 'valores': valores,
                                             'frc': frc, 'huecos': huecos})
        pasos['resultados'] = nombre
        salida[sistema] = huecos
    write_json_atomic(carpeta / 'sistemas.json', caso)
    return salida


def armar_linea(ctx: Any, espacio: Path | str, id_estudio: str, entradas: Mapping[str, Mapping[str, Any]],
                del_estudio: Mapping[str, str], registro: Any, *, fecha: str | None = None,
                exportar_pdf: Callable | None = None, formatos: Path | str | None = None) -> dict[str, Any]:
    """Los pasos de la línea sobre el estudio ya armado; devuelve (y deja escrito) el estado de cada paso.

    ``formatos`` es el anexo 2 transcrito (``config/vad/anexo2_formatos.json``): el balance lee de él el A-VI y los
    entregables, todos los formatos; sin él esos dos pasos quedan «sin entrada»."""
    from .informes import Cifra, escribir_informe_estudio, escribir_resultados_relevantes
    from .tablas_resultados import TablaDatos, escribir_tablas

    estudio = cargar_estudio(espacio, id_estudio)
    carpeta = carpeta_estudio(espacio, id_estudio)
    linea: dict[str, Any] = {'estudio': estudio.id, 'pasos': {p: {'estado': 'PENDIENTE'} for p in PASOS_LINEA},
                             'terminada': False}
    resultados: dict[str, list] = {APARTADO_VNR: [], APARTADO_RESULTADOS: [], APARTADO_CALIDAD: [], APARTADO_COSTOS: [],
                                   APARTADO_PIDE: [], APARTADO_BALANCE: [], APARTADO_PERDIDAS: []}
    tablas: dict[str, Any] = {}
    #: 108:RF-145: lo que va a los capítulos 5 a 8 del Informe del Estudio (antes salía vacío).
    del_informe: dict[str, list] = {CAP_REAJUSTE: [], CAP_INNOVACION: [], CAP_SMI: [], CAP_FONAFE: []}
    cargos_calculados: dict[str, Any] = {}
    vad = None
    red = modelo = dim = None

    def escribir() -> None:
        write_json_atomic(carpeta / LINEA, linea)

    def paso(nombre: str, i: int, fn: Callable[[], dict[str, Any] | None]) -> None:
        ctx.check_cancel()
        ctx.progress(i, len(PASOS_LINEA), nombre)
        try:
            r = fn()
        except MemoryError:
            raise
        except (VadError, ValueError, KeyError, TypeError, OSError) as exc:  # P6: un paso que falla no tumba la línea
            linea['pasos'][nombre] = {'estado': 'FAIL', 'error': f'{type(exc).__name__}: {exc}'}
            ctx.log(f'línea del VAD, {nombre}: {exc}')
        else:
            linea['pasos'][nombre] = r if r is not None else {'estado': 'OK'}
        escribir()

    def sin_entrada(motivo: str) -> dict[str, Any]:
        return {'estado': 'SIN_ENTRADA', 'motivo': motivo}

    # a. Modelo rural: la red real convertida del espacio, en solo lectura.
    def p_modelo_rural():
        nonlocal red, modelo
        from ...aplicacion import fuentes_empresa as fe
        from ..entrada.vnr.models.canonical import CanonicalModel
        from .modelo_rural import armar_modelo_rural
        info = fe.red_del_espacio(espacio)
        if not info or not info.get('canonical'):
            return sin_entrada('el espacio no tiene su red convertida (cargue la red de la empresa en el conversor)')
        red = CanonicalModel.from_dict(json.loads((Path(espacio) / info['canonical']).read_text(encoding='utf-8')))
        modelo = armar_modelo_rural(red, registro=registro)
        return {'estado': 'OK', 'tramos': len(modelo.tramos), 'sed': len(modelo.sed), 'huecos': list(modelo.huecos),
                'red': {k: info.get(k) for k in ('fuente', 'empresa', 'huella')}}

    # b. Dimensionamiento: la empresa modelo sobre la traza real, con lo que el caso declara de su sustento.
    def p_dimensionamiento():
        nonlocal dim
        from .dimensionamiento import DemandaSed, RangoEconomico, TablaTransformadores, dimensionar
        if modelo is None:
            return sin_entrada('sin el modelo rural no hay qué dimensionar')
        if 'dimensionamiento' not in del_estudio:
            return sin_entrada('el caso no trae su sustento («estudio.dimensionamiento»: rangos, demanda, tabla, sector, '
                               'tipo de SED)')
        d = _json(del_estudio['dimensionamiento'])
        tabla = d['tabla']
        dim = dimensionar(
            modelo, registro=registro,
            cabeceras={s.feeder_id: s.node_id for s in red.sources},
            conductor_de={s.section_id: s.conductor_code for s in red.sections},
            conductores=list(red.conductor_types),
            rangos=[RangoEconomico(str(r['conductor']), float(r['desde']), float(r['hasta']), str(r['sustento']))
                    for r in d['rangos']],
            demanda={str(s): DemandaSed(float(v['kw']), float(v['kvar']), str(v['fases']), str(v['origen']))
                     for s, v in d['demanda'].items()},
            tabla=TablaTransformadores({tuple(k.split('|', 1)): tuple(float(x) for x in v)
                                        for k, v in tabla['potencias'].items()},
                                       str(tabla['huella']), frozenset(float(x) for x in tabla.get('no_normalizadas') or [])),
            sector_de={str(k): str(v) for k, v in d['sector_de'].items()},
            tipo_de_sed={str(k): str(v) for k, v in d['tipo_de_sed'].items()},
            factor_carga={str(k): float(v) for k, v in (d.get('factor_carga') or {}).items()} or None,
            corrosivos=tuple(d.get('corrosivos') or ()), fecha=fecha)
        return {'estado': 'OK' if not dim.huecos else 'INCOMPLETO', 'sed': len(dim.sed), 'tramos': len(dim.tramos),
                'huecos': list(dim.huecos)}

    # c. Costo estándar: la red dimensionada con el SICODI vigente de la empresa, firmado tal como llega.
    def p_costo_estandar():
        from ...aplicacion import fuentes_empresa as fe
        from .costos import costo_estandar, firmar_sicodi, leer_sicodi_del_periodo
        if dim is None:
            return sin_entrada('sin el dimensionamiento no hay qué valorar')
        if 'costo' not in del_estudio:
            return sin_entrada('el caso no trae los datos del SICODI («estudio.costo»: resolución, año, moneda, '
                               'estructura y código de cada SED)')
        vig = fe.vigente(espacio, 'sicodi')
        if vig is None:
            return sin_entrada('la empresa no tiene su SICODI en las fuentes (clase «sicodi»)')
        d = _json(del_estudio['costo'])
        ruta = fe.ruta(espacio, vig.id)
        firma = firmar_sicodi(ruta)
        tabla, firma, huecos = leer_sicodi_del_periodo(
            ruta, huella_sicodi=firma.huella, huella_miembro=firma.huella_miembro or None,
            resolucion=str(d['resolucion']), anio=int(d['anio']), moneda=str(d['moneda']), url=str(d['url']),
            fecha_descarga=str(d['fecha_descarga']))
        if tabla is None:
            return {'estado': 'INCOMPLETO', 'motivo': 'el SICODI no se pudo leer para el periodo', 'huecos': list(huecos)}
        datos_dim = _json(del_estudio['dimensionamiento'])
        c = costo_estandar(dim, sicodi=tabla, huella_sicodi=firma.huella, firma_sicodi=firma, registro=registro,
                           sector_de={str(k): str(v) for k, v in datos_dim['sector_de'].items()},
                           estructura_de={str(k): str(v) for k, v in d['estructura_de'].items()},
                           tipo_de_sed={str(k): str(v) for k, v in datos_dim['tipo_de_sed'].items()},
                           codigo_sed={(k.split('|', 1)[0], float(k.split('|', 1)[1])): str(v)
                                       for k, v in d['codigo_sed'].items()},
                           huella_miembro=firma.huella_miembro or None, fecha=fecha)
        sistema_de = {f.feeder_id: f.system_id or f.feeder_id for f in red.feeders}
        por_sistema: dict[str, float] = {}
        for e in c.estandar:
            por_sistema[sistema_de.get(e.alimentador, e.alimentador)] = por_sistema.get(
                sistema_de.get(e.alimentador, e.alimentador), 0.0) + e.costo
        moneda = c.estandar[0].moneda if c.estandar else str(d['moneda'])
        if por_sistema:
            tablas['2'] = TablaDatos(columnas=[f'Costo estándar ({moneda})'], filas=[
                {'sistema': s, f'Costo estándar ({moneda})': round(v, 2)} for s, v in sorted(por_sistema.items())],
                motivo_sin_datos='')
            resultados[APARTADO_VNR].append(Cifra('Costo estándar de la red dimensionada', round(sum(por_sistema.values()), 2),
                                                  moneda, origen='Tabla 2'))
        return {'estado': 'OK' if not c.huecos else 'INCOMPLETO', 'elementos': len(c.estandar),
                'sin_costo': len(c.sin_costo), 'huecos': list(c.huecos), 'sicodi': vig.nombre}

    # 1. Resultados: el VAD por sistema y de la empresa.
    def p_resultados():
        nonlocal vad
        from ...aplicacion.vad.resultados_vad import DatosSistema, calcular_vad
        datos = []
        for sistema, e in entradas.items():
            if 'resultados' in e:
                d = _json(e['resultados'])
                datos.append(DatosSistema(sistema=sistema, ambito=str(d['ambito']), moneda=str(d['moneda']),
                                          valores={str(k): float(v) for k, v in d['valores'].items()},
                                          variantes={str(k): str(v) for k, v in (d.get('variantes') or {}).items()}))
        if not datos:
            return sin_entrada('ningún sistema del caso trae sus «resultados» (ámbito, moneda y valores de las fórmulas)')
        vad = calcular_vad(registro, datos, fecha)
        conceptos = sorted({v.concepto for s in vad.sistemas for v in s.valores})
        tablas['13'] = TablaDatos(columnas=conceptos, filas=[
            {'sistema': s.sistema, **{v.concepto: v.valor for v in s.valores}} for s in vad.sistemas],
            motivo_sin_datos='')
        for v in vad.empresa:
            resultados[APARTADO_RESULTADOS].append(Cifra(f'{v.concepto} de la empresa', v.valor,
                                                         f'{v.moneda} {v.unidad}'.strip(), origen='Tabla 13'))
        write_json_atomic(carpeta / 'resultados_vad.json', {
            'estado': vad.estado, 'motivos': list(vad.motivos),
            'sistemas': {s.sistema: [asdict(v) for v in s.valores] for s in vad.sistemas},
            'empresa': [asdict(v) for v in vad.empresa]})
        return {'estado': 'OK' if vad.estado == 'conforme' else 'INCOMPLETO', 'estado_vad': vad.estado,
                'motivos': list(vad.motivos), 'sistemas': len(vad.sistemas)}

    # 2. PIDE: el VAD ajustado con el PIDE aprobado.
    def p_pide():
        from ...aplicacion.vad.pide_vad import (CONTRATO_V2, VadNivel, anio_de_corte, incorporar_pide,
                                                lineas_fuera_del_vnr, pide_desde_dict, pide_desde_la_ultima_corrida)
        pide = None
        if 'pide' in del_estudio:
            d = _json(del_estudio['pide'])
        else:
            # 108:RF-148: sin el PIDE en el caso, el de la última corrida del PIDE por años del espacio, con la cabecera
            # que declara el estudio; lo que falta se nombra.
            cabecera = _json(del_estudio['pide_cabecera']) if 'pide_cabecera' in del_estudio else None
            d, pide, motivo = pide_desde_la_ultima_corrida(Path(espacio) / 'planes', cabecera,
                                                           periodo=estudio.periodo)
            if d is None:
                return sin_entrada(motivo)
            ctx.log(f"línea del VAD, pide: obras de la última corrida del PIDE ({d['corrida']})")
        base = {str(n): VadNivel(**{k: float(x) for k, x in v.items()}) for n, v in (d.get('base') or {}).items()}
        if not base:
            return sin_entrada('el PIDE del caso no trae el VAD base por nivel («base»: {nivel: anualidad, oym, demanda})')
        # 108:RF-32 a RF-34: lo que el VAD ya reconoce, el corte del VNR y el VNR real los declara el caso, junto al PIDE.
        corte = None if d.get('vnr_corte') is None else anio_de_corte(d['vnr_corte'])
        vnr_real = d.get('vnr_real')
        if vnr_real is not None and (isinstance(vnr_real, bool) or not isinstance(vnr_real, (int, float))):
            raise VadError(f'«vnr_real» del PIDE del caso tiene que ser un número, no {vnr_real!r}')
        pide = pide or pide_desde_dict(d['pide'])
        inc = incorporar_pide(registro, base, pide, ambito_fonafe=d.get('ambito_fonafe'),
                              periodo=estudio.periodo, moneda=str(d.get('moneda') or ''), fecha=fecha,
                              reconocidas=[str(x) for x in d.get('reconocidas_vad') or []], anio_corte_vnr=corte,
                              vnr_real=vnr_real)
        for nivel, valor in inc.vad_ajustado.items():
            resultados[APARTADO_PIDE].append(Cifra(f'VAD ajustado con el PIDE, {nivel}', valor, '', origen='PIDE aprobado'))
        salida: dict[str, Any] = {'estado': 'OK' if inc.incorporado else 'NO_INCORPORADO', 'avisos': list(inc.avisos)}
        if pide.contrato == CONTRATO_V2:
            fuera = inc.total.fuera_del_vnr if inc.total is not None else ()
            resultados[APARTADO_PIDE].extend(lineas_fuera_del_vnr(fuera, anio_base=pide.anio_base, anio_corte_vnr=corte))
            salida['fuera_del_vnr'] = [o.obra for o in fuera]
            if inc.total is not None:
                write_json_atomic(carpeta / PIDE_POR_ANIO, {
                    'anio_base': pide.anio_base, 'anio_corte_vnr': corte,
                    'total': asdict(inc.total), 'niveles': {n: asdict(a) for n, a in inc.por_anio.items()}})
                salida['por_anio'] = PIDE_POR_ANIO
        return salida

    # 2b. Cargos adicionales: innovación, SMI y factor de reajuste por calidad (etapa III, 108:RF-95). Lo que solo da la
    # empresa llega declarado en «estudio.cargos_adicionales»; cada rubro sin su parte queda con su hueco.
    def p_cargos_adicionales():
        from ...aplicacion.vad.cargos_adicionales import evaluar_cargos, paso_de_linea
        if 'cargos_adicionales' not in del_estudio:
            return sin_entrada('el caso no trae los cargos adicionales («estudio.cargos_adicionales»: proyectos de '
                               'innovación, plan SMI y propuesta de mejora de la calidad de suministro)')
        rubros = evaluar_cargos(registro, _json(del_estudio['cargos_adicionales']), periodo=estudio.periodo,
                                fecha=fecha)
        cargos_calculados.update({k: r.como_dict() for k, r in rubros.items()})
        write_json_atomic(carpeta / CARGOS_ADICIONALES, cargos_calculados)
        inn, smi, cal = (rubros[k] for k in ('innovacion', 'smi', 'reajuste_calidad'))
        if inn.calculado:
            for nivel, v in inn.resultado['por_nivel'].items():
                c = Cifra(f'Cargo por innovación y eficiencia, {nivel}', round(v['cargo'], 6), 'por kW',
                          origen='numeral 8.8, 1')
                resultados[APARTADO_PIDE].append(c)
                del_informe[CAP_INNOVACION].append(c)
        if smi.calculado and smi.resultado.get('integral'):
            c = Cifra('Beneficio/costo del plan SMI (30 años)', round(smi.resultado['integral']['beneficio_costo'], 4),
                      '', origen='Anexo N° 8, num. 6')
            resultados[APARTADO_PIDE].append(c)
            del_informe[CAP_SMI].append(c)
        for sistema, s in (cal.resultado.get('sistemas') or {}).items():
            if s.get('factor') is not None:
                c = Cifra(f'Factor de reajuste del VADMT, {sistema}', round(s['factor'], 6), '',
                          origen='numeral 7.3 (propuesto)')
                resultados[APARTADO_PIDE].append(c)
                del_informe[CAP_REAJUSTE].append(c)
        return {**paso_de_linea(rubros), 'fichero': CARGOS_ADICIONALES}

    # 2c. Caracterización de la carga (108:RF-4, T4): los factores básicos del Anexo 4 desde la medición de 15 min de
    # cada SED o usuario, como ``demanda_medida.Registro``. Va antes de las partes de los TdR: la de caracterización
    # (``factores_vad.caracterizacion``) añade el muestreo, la validación y las horas de uso, no estos factores. Hasta
    # el 2026-12-09 ``caracterizar`` solo lo llamaban sus pruebas y la línea no daba ningún factor de carga.
    def p_caracterizacion():
        from datetime import datetime

        from ...aplicacion.demanda_medida import Registro
        from ...aplicacion.vad.caracterizacion import caracterizar
        if 'caracterizacion' not in del_estudio:
            return sin_entrada('el caso no trae la medición de 15 min de las SED y los usuarios '
                               '(«estudio.caracterizacion»: clasificación y registros)')
        d = _json(del_estudio['caracterizacion'])
        clasificacion = d.get('clasificacion') or {}
        if not clasificacion or not d.get('registros'):
            return sin_entrada('la medición del caso no trae la clasificación de cada elemento o sus registros')
        # Un kW vacío queda vacío: ``curva_de_registros`` lo cuenta fuera, nunca como un cero.
        registros = {str(e): [Registro(fecha=datetime.fromisoformat(str(f['fecha'])),
                                       valores={'kw': None if f.get('kw') is None else float(f['kw']),
                                                'kvar': None if f.get('kvar') is None else float(f['kvar'])})
                              for f in filas]
                     for e, filas in d['registros'].items()}
        car = caracterizar(registros, clasificacion, registro, fecha_estudio=fecha)
        write_json_atomic(carpeta / CARACTERIZACION, {**asdict(car), 'conforme': car.conforme})
        return {'estado': 'OK' if car.conforme else 'INCOMPLETO', 'elementos': len(car.por_elemento),
                'grupos': sorted(car.grupos), 'huecos': list(car.huecos), 'avisos': list(car.avisos),
                'motivos': list(car.motivos), 'fichero': CARACTERIZACION}

    # 2d. Las demás partes de los TdR (108:RF-123 a RF-145): información de la empresa, costos, COyM por actividades,
    # factores del numeral 8, pilotos, zonificación, alternativas, confiabilidad, Anexo 6 y Cuadro N° 18.
    def p_complementos_tdr():
        from .complementos_tdr import como_json, evaluar_complementos
        from .complementos_tdr import paso_de_linea as estado_partes
        if 'complementos_tdr' not in del_estudio:
            return sin_entrada('el caso no trae las partes de los TdR del estudio («estudio.complementos_tdr»: '
                               'información de la empresa, costos, actividades, factores, pilotos y red adaptada)')
        partes = evaluar_complementos(registro, _json(del_estudio['complementos_tdr']), periodo=estudio.periodo,
                                      fecha=fecha, cargos=cargos_calculados)
        write_json_atomic(carpeta / COMPLEMENTOS_TDR, como_json(registro, partes, fecha))
        seg = partes['seguimiento_calidad']
        if seg.calculado:
            for sistema, s in (seg.resultado.get('sistemas') or {}).items():
                if s.get('devolucion') is not None:
                    del_informe[CAP_REAJUSTE].append(Cifra(f'Devolución por incumplimiento, {sistema}',
                                                           round(s['devolucion'], 2), '', origen='numeral 7.3'))
        for nivel, filas_n in ((partes['tablas_adicionales'].resultado or {}).get('ajuste_fonafe') or {}).items():
            for f in filas_n:
                del_informe[CAP_FONAFE].append(Cifra(f'VAD{nivel} ajustado, año {f["anio"]}', round(f['vad'], 6), '',
                                                     origen='Anexo N° 3.12'))
        return {**estado_partes(partes), 'fichero': COMPLEMENTOS_TDR}

    # 3. Calidad: la verificación del numeral 6.11.
    def p_calidad():
        from ...aplicacion.vad.calidad import Cliente, Interrupcion, verificar_calidad
        if 'calidad' not in del_estudio:
            return sin_entrada('el caso no trae los clientes y las interrupciones («estudio.calidad»)')
        d = _json(del_estudio['calidad'])
        clientes = [Cliente(**c) for c in d.get('clientes') or []]
        interrupciones = [Interrupcion(**{**i, 'clientes': tuple(i.get('clientes') or ())})
                          for i in d.get('interrupciones') or []]
        r = verificar_calidad(registro, clientes, interrupciones, fecha=fecha)
        cumplen = sum(1 for v in r.verificaciones if v.estado == 'cumple')
        resultados[APARTADO_CALIDAD].append(Cifra('Verificaciones que cumplen', f'{cumplen} de {len(r.verificaciones)}',
                                                  '', origen='Cuadro 21 (numeral 6.11)'))
        return {'estado': 'OK', 'verificaciones': len(r.verificaciones), 'cumplen': cumplen,
                'huecos': [f'{h.clave}: {h.motivo}' for h in r.huecos]}

    # 4. Explotación: los costos estándar por rubro.
    def p_explotacion():
        from ...aplicacion.vad.costos_explotacion import Partida, costear
        dimensionado: dict[str, list] = {}
        for _sistema, e in entradas.items():
            if 'explotacion' in e:
                for rubro, partidas in _json(e['explotacion']).items():
                    dimensionado.setdefault(str(rubro), []).extend(Partida(**p) for p in partidas)
        if not dimensionado:
            return sin_entrada('ningún sistema del caso trae su «explotacion» (partidas por rubro)')
        c = costear(registro, dimensionado, fecha=fecha)
        for r in c.rubros:
            if r.estandar is not None:
                resultados[APARTADO_COSTOS].append(Cifra(r.rubro.nombre, r.estandar, r.moneda, origen=f'rubro {r.rubro.clave}'))
        return {'estado': 'OK', 'totales': dict(c.totales)}

    # 4b. COyM técnico del Anexo 7 (108:RF-8, RF-9, RF-13): cantidades adaptadas por los costos unitarios estándar de
    # mantenimiento. El Anexo 7 no da cifras: los costos unitarios los sustenta el estudio en «estudio.coym»; las
    # cantidades, del caso o, con el componente de red que declara el caso por nivel, de la red dimensionada (b).
    # Hasta el 2026-12-09 este cálculo solo lo llamaban sus pruebas.
    def p_coym():
        from ...aplicacion.vad.coym import (REGLA_CALCULO, Cantidad, CostoUnitario, cantidades_de_dimensionamiento,
                                            coym_tecnico, para_el_vad)
        if 'coym' not in del_estudio:
            return sin_entrada('el caso no trae los costos unitarios estándar de mantenimiento («estudio.coym»)')
        d = _json(del_estudio['coym'])
        unitarios = {str(k): CostoUnitario(componente=str(k), valor=float(v['valor']), unidad=str(v['unidad']),
                                           moneda=str(v.get('moneda') or ''), fuente=str(v.get('fuente') or ''))
                     for k, v in (d.get('unitarios') or {}).items()}
        if not unitarios:
            return sin_entrada('el caso no trae los costos unitarios estándar de mantenimiento de ningún componente')
        if d.get('cantidades'):
            cantidades = {str(s): [Cantidad(str(c['componente']), float(c['valor']), str(c['unidad']), str(c['etapa']),
                                            str(c.get('origen') or 'declarada en el caso')) for c in filas]
                          for s, filas in d['cantidades'].items()}
            origen = 'caso'
        elif dim is not None and d.get('componente_red'):
            cantidades = cantidades_de_dimensionamiento(dim, componente_red={str(k): str(v) for k, v in
                                                                             d['componente_red'].items()},
                                                        registro=registro, fecha=fecha)
            origen = 'red dimensionada'
        else:
            return sin_entrada('sin las cantidades adaptadas: el caso no las trae («cantidades») ni hay red '
                               'dimensionada con el componente de red de cada nivel («componente_red»)')
        r = coym_tecnico(cantidades, unitarios, registro, fecha)
        vigencia = para_el_vad(registro.regla(REGLA_CALCULO, fecha))
        write_json_atomic(carpeta / COYM, {**asdict(r), 'conforme': r.conforme, 'cantidades': origen,
                                           'vigencia': vigencia})
        for moneda, monto in sorted(r.totales.items()):
            resultados[APARTADO_COSTOS].append(Cifra('COyM técnico de mantenimiento', round(monto, 2), moneda,
                                                     origen=f'Anexo N° 7, {vigencia}'))
        return {'estado': 'OK' if r.conforme and not r.huecos else 'INCOMPLETO', 'totales': dict(r.totales),
                'cantidades': origen, 'huecos': list(r.huecos), 'motivos': list(r.motivos), 'vigencia': vigencia,
                'fichero': COYM}

    # 4c. Balance de energía y potencia del A-VI (108:RF-8, RF-9, RF-13): el de la red real, cerrado por dentro y contra
    # la máxima medida, y el adaptado, que cambia solo las pérdidas por las estándar. Las filas de dato las declara el
    # caso en «estudio.balance»; las derivadas salen de las fórmulas del formato transcrito. Hasta el 2026-12-09 solo
    # lo llamaban sus pruebas.
    def p_balance():
        from ...aplicacion.vad.balance import balance_adaptado, balance_real, formato_vi, tolerancia_cierre
        if 'balance' not in del_estudio:
            return sin_entrada('el caso no trae las filas del balance de energía y potencia («estudio.balance»)')
        if formatos is None:
            return sin_entrada('sin el anexo 2 transcrito no se lee el formato A-VI')
        d = _json(del_estudio['balance'])
        if not d.get('real'):
            return sin_entrada('el balance del caso no trae las filas de la red real («real»)')
        fvi = formato_vi(formatos)
        tol = d.get('tolerancia') or {}
        tolerancia = (tolerancia_cierre(registro, clase=tol.get('clase'), relativa=tol.get('relativa'),
                                        sustento=str(tol.get('sustento') or ''), fecha=fecha) if tol else None)
        real = balance_real(d['real'], registro, fvi, maximas_medidas=d.get('maximas_medidas'), tolerancia=tolerancia,
                            fecha=fecha)
        salida: dict[str, Any] = {'real': {**asdict(real), 'conforme': real.conforme, 'cierra': real.cierra}}
        for sistema, b in real.sistemas.items():
            for magnitud, pct in b.porcentajes.items():
                if 'total' in pct:
                    resultados[APARTADO_BALANCE].append(Cifra(f'Pérdidas totales en {_MAGNITUD[magnitud]}, {sistema}',
                                                              pct['total'], '%', origen='formato A-VI, red real'))
        adaptado = None
        if d.get('estandar'):
            adaptado = balance_adaptado(d['real'], d['estandar'], registro, fvi, fecha=fecha)
            salida['adaptado'] = {**asdict(adaptado), 'conforme': adaptado.conforme}
            for sistema, b in adaptado.sistemas.items():
                for magnitud, pct in b.porcentajes.items():
                    if 'total' in pct:
                        resultados[APARTADO_PERDIDAS].append(Cifra(
                            f'Pérdidas estándar totales en {_MAGNITUD[magnitud]}, {sistema}', pct['total'], '%',
                            origen='formato A-VI, red adaptada'))
        write_json_atomic(carpeta / BALANCE, salida)
        huecos = list(real.huecos) + (list(adaptado.huecos) if adaptado else
                                      ['sin las pérdidas estándar («estandar») no hay balance adaptado'])
        motivos = list(real.motivos) + (list(adaptado.motivos) if adaptado else [])
        return {'estado': 'OK' if real.cierra and not huecos and not motivos else 'INCOMPLETO',
                'sistemas': sorted(real.sistemas), 'cierra': real.cierra, 'adaptado': adaptado is not None,
                'huecos': huecos, 'motivos': motivos, 'avisos': list(real.avisos), 'fichero': BALANCE}

    # 5. Tablas: una hoja por tabla del registro; las que la línea no llena salen como hueco nombrado.
    def p_tablas():
        libro = escribir_tablas(registro, tablas, carpeta / TABLAS, fecha)
        return {'estado': 'OK', 'libro': str(libro.ruta), 'huecos': list(libro.huecos)}

    # 6. Informes: con las cifras que dejaron los pasos; lo que falta, hueco nombrado en el propio informe.
    def p_informes():
        contenido = {k: v for k, v in resultados.items() if v}
        rr = escribir_resultados_relevantes(registro, contenido, carpeta / 'informe_resultados_relevantes.docx',
                                            empresa=estudio.empresa, fecha=fecha)
        cap = {k: v for k, v in del_informe.items() if v}
        ie = escribir_informe_estudio(registro, cap, carpeta / 'informe_estudio.docx', empresa=estudio.empresa,
                                      exportar_pdf=exportar_pdf, fecha=fecha)
        write_json_atomic(carpeta / CONTENIDO, {
            'resultados': {k: [asdict(b) if isinstance(b, Cifra) else b for b in v] for k, v in contenido.items()},
            'estudio': {k: [asdict(b) if isinstance(b, Cifra) else b for b in v] for k, v in cap.items()}})
        return {'estado': 'OK', 'documentos': [str(rr.docx), str(ie.docx)], 'huecos': [*rr.huecos, *ie.huecos]}

    # 7. Entregables (108:RF-9, RF-11, RF-13), junto a los informes: los Formatos A (empresa) y B (empresa modelo) del
    # anexo 2 en Excel con sus fórmulas, desde las tablas de cada sistema; los mapas del Anexo 9 y el manifiesto de
    # fuentes, desde «estudio.entregables». Cada parte va por su cuenta: una que falla o no tiene entrada no tumba a las
    # demás (P6). Hasta el 2026-12-09 ``entregables`` solo lo llamaban sus pruebas y el estudio no daba ningún formato.
    def p_entregables():
        from ...aplicacion.vad.anexo2 import cargar_formatos
        from ...dominio.perfil_empresa import crs_o_perfil
        from ...dominio.util import nombre_seguro
        from .entregables import (comprobar_formatos, comprobar_manifiesto, escribir_formatos, escribir_mapas,
                                  manifiesto_fuentes)
        destino = carpeta / ENTREGABLES
        extra = _json(del_estudio['entregables']) if 'entregables' in del_estudio else {}
        partes: dict[str, dict[str, Any]] = {}

        def protegida(fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
            try:
                return fn()
            except (VadError, ValueError, KeyError, TypeError, OSError) as exc:
                return {'estado': 'FAIL', 'error': f'{type(exc).__name__}: {exc}'}

        def formatos_ab() -> dict[str, Any]:
            if formatos is None:
                return sin_entrada('sin el anexo 2 transcrito no hay formatos que escribir')
            fmts = cargar_formatos(formatos)
            cita = json.loads(Path(formatos).read_text(encoding='utf-8')).get('fuente') or {}
            fuentes = {str(k): str(v) for k, v in (extra.get('fuentes_formatos') or {}).items()}
            libros: dict[str, Any] = {}
            for sistema, e in entradas.items():
                for clave, prefijo in (('anexo2', 'A'), ('anexo2_modelo', 'B')):
                    if clave not in e:
                        continue
                    nombre = f'formatos_{prefijo}_{nombre_seguro(sistema)}.xlsx'

                    def uno(e=e, clave=clave, prefijo=prefijo, nombre=nombre, sistema=sistema) -> dict[str, Any]:
                        lib = escribir_formatos(fmts, _json(e[clave]), destino / nombre, prefijo=prefijo,
                                                fuentes=fuentes, cita=cita)
                        problemas = comprobar_formatos(lib.ruta, lib)
                        return {'estado': 'OK' if not lib.huecos and not problemas else 'INCOMPLETO',
                                'sistema': sistema, 'prefijo': prefijo, 'libro': f'{ENTREGABLES}/{nombre}',
                                'huecos': list(lib.huecos), 'avisos': list(lib.avisos), 'problemas': problemas}
                    libros[nombre] = protegida(uno)
            if not libros:
                return sin_entrada('ningún sistema del caso trae sus tablas del anexo 2 («anexo2» de la empresa o '
                                   '«anexo2_modelo» de la empresa modelo)')
            estados = {v['estado'] for v in libros.values()}
            return {'estado': 'OK' if estados == {'OK'} else 'INCOMPLETO', 'libros': libros}

        def mapas() -> dict[str, Any]:
            capas = extra.get('capas')
            if not capas:
                return sin_entrada('el caso no trae las capas del Anexo 9 («estudio.entregables»: «capas»)')
            crs = crs_o_perfil(extra.get('crs_origen'))
            if not crs:
                return sin_entrada('sin el CRS de origen de las capas (del caso o del perfil de la empresa) no se '
                                   'escriben los mapas')
            m = escribir_mapas(registro, capas, destino / 'mapas', crs_origen=crs, crs_destino=extra.get('crs_destino'),
                               diccionario=extra.get('diccionario'), fecha=fecha)
            return {'estado': 'OK' if not m.huecos else 'INCOMPLETO', 'huecos': list(m.huecos), 'regla': dict(m.regla),
                    'ficheros': {k: f'{ENTREGABLES}/mapas/{p.name}' for k, p in m.ficheros.items()}}

        def manifiesto() -> dict[str, Any]:
            fuentes = extra.get('fuentes')
            if not fuentes:
                return sin_entrada('el caso no trae sus fuentes con versión y regla («estudio.entregables»: '
                                   '«fuentes»)')
            caso = Path(del_estudio['entregables']).parent.resolve()
            declaradas = {}
            for nombre, f in fuentes.items():
                ruta = (caso / str(f.get('ruta') or '')).resolve()
                # Las rutas son del caso: una que sale de su carpeta no se lee (el caso lo sube el operador).
                if not ruta.is_relative_to(caso):
                    raise VadError(f'la fuente {nombre} sale de la carpeta del caso: {f.get("ruta")}')
                declaradas[str(nombre)] = {'ruta': str(ruta), 'version': str(f.get('version') or ''),
                                           'regla': str(f.get('regla') or '')}
            ruta = destino / 'manifiesto_fuentes.json'
            datos = manifiesto_fuentes(declaradas, registro, ruta, fecha)
            problemas = comprobar_manifiesto(ruta)
            return {'estado': 'OK' if not problemas else 'INCOMPLETO', 'fuentes': len(datos['fuentes']),
                    'problemas': problemas, 'fichero': f'{ENTREGABLES}/manifiesto_fuentes.json'}

        for nombre, fn in (('formatos', formatos_ab), ('mapas', mapas), ('manifiesto', manifiesto)):
            partes[nombre] = protegida(fn)
        estados = {p['estado'] for p in partes.values()}
        if estados == {'SIN_ENTRADA'}:
            return {**sin_entrada('; '.join(p['motivo'] for p in partes.values())), 'partes': partes}
        destino.mkdir(parents=True, exist_ok=True)
        write_json_atomic(destino / INDICE_ENTREGABLES, partes)
        return {'estado': 'OK' if estados == {'OK'} else 'INCOMPLETO',
                'partes': {k: p['estado'] for k, p in partes.items()}, 'fichero': f'{ENTREGABLES}/{INDICE_ENTREGABLES}'}

    escribir()
    for i, (nombre, fn) in enumerate(zip(PASOS_LINEA, (p_modelo_rural, p_dimensionamiento, p_costo_estandar, p_resultados,
                                                       p_pide, p_cargos_adicionales, p_caracterizacion,
                                                       p_complementos_tdr, p_calidad, p_explotacion, p_coym, p_balance,
                                                       p_tablas, p_informes, p_entregables), strict=True)):
        paso(nombre, i, fn)
    ctx.progress(len(PASOS_LINEA), len(PASOS_LINEA), 'terminada')
    linea['terminada'] = True
    escribir()
    return linea


def contenido_guardado(espacio: Path | str, id_estudio: str) -> tuple[dict[str, list], dict[str, list]]:
    """Lo que la línea dejó para los informes, como bloques (``Cifra`` o texto), para el Informe Definitivo."""
    from .informes import Cifra
    ruta = carpeta_estudio(espacio, id_estudio) / CONTENIDO
    if not ruta.is_file():
        return {}, {}
    datos = json.loads(ruta.read_text(encoding='utf-8'))

    def bloques(d: Mapping[str, list]) -> dict[str, list]:
        return {k: [Cifra(**b) if isinstance(b, Mapping) else str(b) for b in v] for k, v in (d or {}).items()}
    return bloques(datos.get('resultados') or {}), bloques(datos.get('estudio') or {})
