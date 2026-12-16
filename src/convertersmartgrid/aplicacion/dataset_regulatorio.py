"""Dataset regulatorio de todas las distribuidoras, partido por empresa y con seudónimos para Colab (116:RF-18, RF-19).

Usuario, 2026-12-08: «tienen que hacer el dataset para todas las empresas distribuidoras; este conversor es universal;
también los de inteligencia artificial deben operar para todas las empresas». Cada fila es una concesionaria en un mes de
corte de la supervisión del PIT y un año previsto de su periodo: elementos previstos, en servicio y la brecha, con los
meses que lleva vencido ese año. Los factores de frenaje van aparte, uno por fila, para que un clasificador o el
asistente aprendan por qué se retrasa un plan.

RF-19: ninguna empresa está a la vez en dos particiones. Las de prueba las elige quien construye (las que el conversor
usa para examinar, nunca para entrenar); de las demás, la validación sale por la huella de su seudónimo (estable entre
corridas) y el resto entrena. Así la validación mide si lo aprendido vale para una empresa que el modelo no vio.

El nombre de cada empresa no sale del equipo: va un seudónimo con la sal local de Colab (113:RF-23); el informe del
dataset dice cuántas empresas, filas e informes hay y qué filas de los informes no se pudieron leer.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Iterable, Mapping

from convertersmartgrid.dominio.supervision_pit import Informe, clave_empresa
from convertersmartgrid.dominio.util import publicar_duradero, write_json_atomic

PARTICIONES = ('entrenamiento', 'validacion', 'prueba')
#: Una de cada tantas empresas que no son de prueba va a validación (por la huella de su seudónimo).
CADA_VALIDACION = 5


def seudonimo(empresa: str, sal: bytes) -> str:
    return 'EMP_' + hashlib.sha256(sal + empresa.encode('utf-8')).hexdigest()[:10]


def particion_de(empresa: str, *, prueba: set[str], sal: bytes) -> str:
    if empresa in prueba:
        return 'prueba'
    huella = int(hashlib.sha256(b'particion' + sal + empresa.encode('utf-8')).hexdigest(), 16)
    return 'validacion' if huella % CADA_VALIDACION == 0 else 'entrenamiento'


def _meses_vencido(anio: int | None, corte: str) -> int | None:
    """Meses desde el fin del año previsto (diciembre) hasta el corte; negativo si aún no vence; None sin año (la fila
    es el periodo entero) o sin corte."""
    if not corte or anio is None:
        return None
    return (int(corte[:4]) - anio) * 12 + int(corte[5:7]) - 12


#: 113:RF-136: versión de la limpieza del texto libre del frenaje; un dataset sin ella no saca su frenaje a Colab.
FRENAJE_SIN_NOMBRES = 1
#: El cuadro del informe que el lector de PDF pega detrás de la última viñeta («… En Servicio 5 62% En Ejecución …»).
_COLA_DEL_CUADRO = re.compile(r'\s+En\s+Servicio\s+\d.*$', re.S)
#: Una instalación nombrada («SET Viru», «S.E.T. Alfa Norte», «Subestación Beta», «L.T. Gamma»): su nombre es un lugar.
_INSTALACION = re.compile(r"\b(S\.?\s?E\.?\s?T\.?|SE|Subestaci[oó]n|L\.?\s?T\.?|L[ií]nea)\s+"
                          r"([A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ-]*(?:(?:\s+(?:de|del)(?:\s+(?:la|las|los))?)?"
                          r"\s+(?!(?:S\.?\s?E\.?\s?T|L\.?\s?T)\b)[A-ZÁÉÍÓÚÑ][\wÁÉÍÓÚÑáéíóúñ-]*)*)")


def _patron_de_clave(clave: str) -> re.Pattern | None:
    """El nombre de una concesionaria escrito de cualquier forma: su clave (sin espacios ni puntos, 116:RF-18) con
    espacios o puntos opcionales entre letras y sin distinguir mayúsculas (``LUZDELNORTE`` halla «Luz del Norte»).
    Una clave de menos de cuatro letras se parecería a cualquier palabra: no se busca."""
    letras = [c for c in clave if c.isalnum()]
    if len(letras) < 4:
        return None
    return re.compile(r'(?<!\w)' + r'[\s.]*'.join(re.escape(c) for c in letras) + r'(?!\w)', re.I)


def factor_sin_nombres(texto: str, claves_seudonimo: Mapping[str, str], sal: bytes) -> str:
    """113:RF-136: el factor de frenaje sin el cuadro pegado detrás, con cada concesionaria por su seudónimo y cada
    instalación nombrada por uno suyo.

    Revisión del 2026-12-08: 82 factores del dataset llevaban el nombre de su concesionaria o de otra («… exige firma
    de convenio»), la subestación por su nombre y el resto del cuadro de cumplimiento; las empresas iban con seudónimo
    en su campo, pero no en el texto que el asistente iba a aprender."""
    texto = _COLA_DEL_CUADRO.sub('', ' '.join(str(texto).split()))
    for clave in sorted(claves_seudonimo, key=len, reverse=True):
        patron = _patron_de_clave(clave)
        if patron is not None:
            texto = patron.sub(claves_seudonimo[clave], texto)
    return _INSTALACION.sub(lambda m: f"{m.group(1)} INST_{hashlib.sha256(sal + m.group(2).upper().encode()).hexdigest()[:8]}",
                            texto).strip()


#: 116:RF-18 (T8): los estados de un elemento del PIT en el reporte mensual de la supervisión (Anexo I.A del
#: procedimiento de fiscalización) y en las actas de alta y de baja.
ESTADOS_ELEMENTO = ('en_servicio', 'concluido_sin_acta', 'en_ejecucion', 'sin_avance', 'de_baja')
_ESTADO_TEXTO = {'ENSERVICIO': 'en_servicio', 'CONCLUIDOENSERVICIO': 'en_servicio',
                 'CONCLUIDOSINACTA': 'concluido_sin_acta', 'CONCLUIDOSINAVA': 'concluido_sin_acta',
                 'CONCLUIDOSINSERVICIO': 'concluido_sin_acta', 'ENEJECUCION': 'en_ejecucion',
                 'ENEJECUCIONDEOBRAFISICA': 'en_ejecucion', 'SINAVANCE': 'sin_avance', 'DEBAJA': 'de_baja'}


def _seudonimo_de(prefijo: str, *partes: str, sal: bytes) -> str:
    return prefijo + hashlib.sha256(sal + '|'.join(partes).encode('utf-8')).hexdigest()[:10]


def estado_elemento(texto: object) -> str | None:
    """El estado normalizado de un elemento («En ejecución de obra física» → ``en_ejecucion``, «Concluido (sin AVA)» →
    ``concluido_sin_acta``) o ``None``."""
    import unicodedata
    t = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode().upper()
    return _ESTADO_TEXTO.get(re.sub(r'[^A-Z]', '', t))


def _entero(v: object) -> int | None:
    try:
        return None if v in (None, '') else int(float(v))
    except (TypeError, ValueError):
        return None


def tablas_de_elementos(elementos: Iterable[Mapping], sanciones: Iterable[Mapping], *, sal: bytes,
                        canon: Mapping[str, str], prueba: set[str]) -> tuple[list[dict], list[dict], list[dict]]:
    """116:RF-18: (elementos, sanciones, descartadas). Una fila por empresa, área de demanda, periodo y elemento: su
    módulo, año previsto, año real, retraso en meses (al año real o, sin él y sin estar en servicio, al corte), estado y
    la multa en UIT de las sanciones que lo nombran; las sanciones de la empresa y el periodo sin elemento van a su
    tabla. La empresa, el área y el código del elemento van con seudónimo (el área y el código delatan a la empresa);
    el módulo es del catálogo público de módulos y queda. Un registro sin empresa, periodo, elemento o con un estado que
    no es de la supervisión se descarta con su motivo, nunca se adivina."""
    def empresa_de(r: Mapping) -> str:
        e = clave_empresa(str(r.get('empresa') or ''))
        return canon.get(e, e)

    multas: dict[tuple, float] = {}
    filas_s, descartadas = [], []
    for r in sanciones:
        empresa, periodo, multa = empresa_de(r), str(r.get('periodo') or ''), r.get('multa_uit')
        if not empresa or not periodo or not isinstance(multa, (int, float)) or isinstance(multa, bool):
            descartadas.append({'tabla': 'sanciones', 'registro': dict(r),
                                'motivo': 'sin empresa, periodo o multa en UIT'})
            continue
        codigo = str(r.get('elemento') or '').strip()
        if codigo:
            clave = (empresa, periodo, codigo)
            multas[clave] = multas.get(clave, 0.0) + float(multa)
        filas_s.append({'empresa': seudonimo(empresa, sal), 'periodo': periodo,
                        'elemento': _seudonimo_de('ELE_', empresa, codigo, sal=sal) if codigo else None,
                        'multa_uit': float(multa), 'anio': _entero(r.get('anio')),
                        'particion': particion_de(empresa, prueba=prueba, sal=sal)})
    filas_e = []
    for r in elementos:
        empresa, periodo, codigo = empresa_de(r), str(r.get('periodo') or ''), str(r.get('elemento') or '').strip()
        estado = estado_elemento(r.get('estado'))
        previsto, real = _entero(r.get('anio_previsto')), _entero(r.get('anio_real'))
        if not empresa or not periodo or not codigo or previsto is None or estado is None:
            descartadas.append({'tabla': 'elementos', 'registro': dict(r),
                                'motivo': 'sin empresa, periodo, elemento o año previsto, o con un estado que no es '
                                          f'de la supervisión ({", ".join(ESTADOS_ELEMENTO)})'})
            continue
        if real is not None:
            retraso = max(0, real - previsto) * 12
        elif estado != 'en_servicio':
            vencido = _meses_vencido(previsto, str(r.get('corte') or ''))
            retraso = max(0, vencido) if vencido is not None else None
        else:
            retraso = None
        area = str(r.get('area') or '').strip()
        filas_e.append({'empresa': seudonimo(empresa, sal), 'area': _seudonimo_de('AREA_', area, sal=sal) if area
                        else None, 'periodo': periodo, 'elemento': _seudonimo_de('ELE_', empresa, codigo, sal=sal),
                        'modulo': str(r.get('modulo') or '') or None, 'anio_previsto': previsto, 'anio_real': real,
                        'retraso_meses': retraso, 'estado': estado, 'corte': str(r.get('corte') or '') or None,
                        'sancion_uit': multas.get((empresa, periodo, codigo), 0.0),
                        'particion': particion_de(empresa, prueba=prueba, sal=sal)})
    filas_e.sort(key=lambda f: (f['empresa'], f['periodo'], f['elemento'], f['corte'] or ''))
    filas_s.sort(key=lambda f: (f['empresa'], f['periodo'], f['elemento'] or '', f['multa_uit']))
    return filas_e, filas_s, descartadas


def construir(informes: Iterable[Informe], *, sal: bytes, prueba: Iterable[str] = (),
              alias: Mapping[str, str] | None = None, elementos: Iterable[Mapping] = (),
              sanciones: Iterable[Mapping] = ()) -> dict:
    """Las filas de cumplimiento y de frenaje, con seudónimo y partición, y el resumen.

    ``alias``: nombre del informe → nombre canónico (p. ej. una concesionaria que un periodo escribe con su sigla y otro
    con su razón social). Sin él, cada escritura es una empresa.

    ``elementos`` y ``sanciones`` (116:RF-18, T8): los registros por elemento del reporte mensual de la supervisión o
    del plan aprobado, y los de las resoluciones de sanción; ver :func:`tablas_de_elementos`.
    """
    canon = {clave_empresa(k): clave_empresa(v) for k, v in (alias or {}).items()}
    prueba = {canon.get(clave_empresa(p), clave_empresa(p)) for p in prueba}
    filas_e, filas_s, descartadas_e = tablas_de_elementos(elementos, sanciones, sal=sal, canon=canon, prueba=prueba)
    filas: dict[tuple, dict] = {}
    frenaje, descartadas, leidos = [], [], 0
    vistas_claves: set[str] = set(canon)
    for inf in informes:
        leidos += 1
        descartadas += [{'informe': inf.nombre, 'linea': d} for d in inf.descartadas]
        for f in inf.filas:
            empresa = canon.get(f.empresa, f.empresa)
            # El mismo corte puede venir en dos informes (una reedición): manda el último leído.
            filas[(empresa, f.periodo, f.corte, f.anio)] = {
                'empresa': seudonimo(empresa, sal), 'periodo': f.periodo, 'corte': f.corte, 'anio_previsto': f.anio,
                'previstos': f.previstos, 'en_servicio': f.en_servicio, 'pendientes': f.previstos - f.en_servicio,
                'concluido_sin_acta': f.concluido_sin_acta,
                'cumplimiento': round(f.en_servicio / f.previstos, 4) if f.previstos else None,
                'meses_vencido': _meses_vencido(f.anio, f.corte),
                'particion': particion_de(empresa, prueba=prueba, sal=sal)}
        for fr in inf.frenaje:
            empresa = canon.get(fr['empresa'], fr['empresa'])
            frenaje.append({'empresa': seudonimo(empresa, sal), 'corte': fr['corte'], 'factor': fr['factor'],
                            'particion': particion_de(empresa, prueba=prueba, sal=sal)})
            vistas_claves.add(fr['empresa'])
        vistas_claves.update(f.empresa for f in inf.filas)
    # 113:RF-136: con todas las concesionarias leídas, el texto libre de cada factor sin sus nombres.
    claves = {c: seudonimo(canon.get(c, c), sal) for c in vistas_claves}
    for f in frenaje:
        f['factor'] = factor_sin_nombres(f['factor'], claves, sal)
    frenaje = [f for f in frenaje if f['factor']]
    # 116:RF-29: un factor repetido para la misma empresa y corte (dos elementos con la misma causa en un informe, o la
    # reedición del mismo informe) es una sola fila: 222 de 1 162 se repetían el 2026-12-15 y pesaban doble.
    vistos_frenaje: set[tuple[str, str, str]] = set()
    unicos = []
    for f in frenaje:
        clave = (f['empresa'], f['corte'], f['factor'])
        if clave not in vistos_frenaje:
            vistos_frenaje.add(clave)
            unicos.append(f)
    repetidos, frenaje = len(frenaje) - len(unicos), unicos
    cumplimiento = sorted(filas.values(), key=lambda r: (r['empresa'], r['periodo'], r['corte'],
                                                          r['anio_previsto'] or 0))
    todas = cumplimiento + frenaje + filas_e + filas_s
    vistas = {f['empresa'] for f in todas}
    por_particion = Counter(r['particion'] for r in cumplimiento)
    return {'cumplimiento': cumplimiento, 'frenaje': frenaje, 'elementos': filas_e, 'sanciones': filas_s,
            'descartadas': descartadas, 'descartados_elementos': descartadas_e,
            'frenaje_sin_nombres': FRENAJE_SIN_NOMBRES,
            'resumen': {'informes': leidos, 'empresas': len(vistas),
                        'empresas_por_particion': {p: len({r['empresa'] for r in todas if r['particion'] == p})
                                                   for p in PARTICIONES},
                        'filas_por_particion': {p: por_particion.get(p, 0) for p in PARTICIONES},
                        'factores_frenaje': len(frenaje), 'frenaje_repetido': repetidos,          # 116:RF-29
                        'lineas_descartadas': len(descartadas),
                        'elementos': len(filas_e), 'sanciones': len(filas_s),
                        'registros_descartados': len(descartadas_e),
                        'cortes': sorted({r['corte'] for r in cumplimiento if r['corte']})}}


def alias_de_siglas(nombres: Iterable[str], sigla_de) -> dict[str, str]:
    """116:RF-28: nombre del informe → sigla de su empresa, para los nombres cuya sigla no es su propio nombre.

    ``sigla_de`` da la sigla de un nombre (``catalogo_regulador._sigla`` con las siglas del corpus). El 2026-12-15 los
    informes de la supervisión escribían 25 concesionarias de 30 maneras (la sigla y la razón social, o el nombre de
    antes y el de ahora): cada escritura era otra empresa, con su seudónimo, y una misma podía quedar en entrenamiento y
    en validación a la vez."""
    out = {}
    for n in nombres:
        s = sigla_de(n)
        if s and clave_empresa(s) != clave_empresa(n):
            out[n] = s
    return out


def escribir(dataset: dict, destino: Path | str) -> dict:
    """Una carpeta nueva con un JSONL por tabla y partición y su manifiesto con huellas; nunca pisa otra."""
    destino = Path(destino)
    if destino.exists() and any(destino.iterdir()):
        raise ValueError(f'{destino} ya tiene contenido: el dataset anterior no se pisa.')
    destino.mkdir(parents=True, exist_ok=True)
    ficheros = {}
    for tabla in CAMPOS:
        for p in PARTICIONES:
            filas = [{k: v for k, v in r.items() if k != 'particion'} for r in dataset.get(tabla) or ()
                     if r['particion'] == p]
            ruta = destino / f'{tabla}_{p}.jsonl'
            publicar_duradero(ruta, ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in filas))
            ficheros[ruta.name] = {'filas': len(filas), 'sha256': hashlib.sha256(ruta.read_bytes()).hexdigest()}
    manifiesto = {'resumen': dataset['resumen'], 'ficheros': ficheros,
                  'sha256': hashlib.sha256(json.dumps(ficheros, sort_keys=True).encode()).hexdigest(),
                  'frenaje_sin_nombres': dataset.get('frenaje_sin_nombres', 0)}
    write_json_atomic(destino / 'dataset_manifest.json', manifiesto)
    # Lo que no se leyó se queda en el equipo con su línea original (lleva nombres): sirve para mejorar el lector.
    return manifiesto


# ------------------------------------------------------------------ 113:RF-133 a RF-136: el dataset en los paquetes
#: Dónde está el dataset vigente: la carpeta de un dataset o la que guarda varios ``dataset_regulatorio_*``. Sin ella,
#: la carpeta de fuentes normativas, que es donde ``tools/dataset_regulatorio.py`` los deja en este equipo.
VARIABLE = 'CSG_DATASET_REGULATORIO'
VARIABLE_FUENTES = 'CSG_FUENTES_NORMATIVAS'
PREFIJO = 'dataset_regulatorio_'
MANIFIESTO = 'dataset_manifest.json'
#: Lo que sale a Colab: la prueba (las empresas que solo examinan, RF-19) se queda en el equipo, como todo conjunto
#: de examen (113:RF-6).
PARTICIONES_COLAB = ('entrenamiento', 'validacion')
#: Carpeta del dataset dentro del paquete de Colab y su manifiesto propio.
CARPETA_COLAB = 'regulatorio'
MANIFIESTO_COLAB = 'manifiesto.json'
#: Los campos de cada tabla: nada más sale (un campo nuevo del lector no se cuela en Colab sin revisarlo aquí).
CAMPOS = {'cumplimiento': frozenset({'empresa', 'periodo', 'corte', 'anio_previsto', 'previstos', 'en_servicio',
                                     'pendientes', 'concluido_sin_acta', 'cumplimiento', 'meses_vencido'}),
          'frenaje': frozenset({'empresa', 'corte', 'factor'}),
          # 116:RF-18 (T8): por elemento y las sanciones; el área y el elemento con seudónimo.
          'elementos': frozenset({'empresa', 'area', 'periodo', 'elemento', 'modulo', 'anio_previsto', 'anio_real',
                                  'retraso_meses', 'estado', 'corte', 'sancion_uit'}),
          'sanciones': frozenset({'empresa', 'periodo', 'elemento', 'multa_uit', 'anio'})}
_SEUDONIMO = re.compile(r'^EMP_[0-9a-f]{10}$')
_SEUDONIMO_EN_TEXTO = re.compile(r'EMP_[0-9a-f]{10}')
SEUDONIMO_AJENO = 'EMP_otra'


class DatasetRegulatorioError(ValueError):
    """El dataset no está íntegro o no se puede sacar del equipo; el texto dice por qué."""


def _sha_fichero(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def verificar(carpeta: Path | str) -> dict:
    """El manifiesto del dataset con cada fichero presente y con su huella; si no, :class:`DatasetRegulatorioError`.

    Un dataset a medio copiar (Drive sincronizando, una corrida cortada) tiene manifiesto y le faltan filas: entrenar
    con él sería entrenar con otra cosa que la que dice su huella."""
    carpeta = Path(carpeta)
    try:
        m = json.loads((carpeta / MANIFIESTO).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise DatasetRegulatorioError(f'{carpeta.name}: sin manifiesto legible') from exc
    ficheros = m.get('ficheros') or {}
    if not ficheros or m.get('sha256') != hashlib.sha256(json.dumps(ficheros, sort_keys=True).encode()).hexdigest():
        raise DatasetRegulatorioError(f'{carpeta.name}: la huella del manifiesto no es la de su lista de ficheros')
    for nombre, dato in ficheros.items():
        ruta = carpeta / nombre
        if not ruta.is_file() or _sha_fichero(ruta) != dato.get('sha256'):
            raise DatasetRegulatorioError(f'{carpeta.name}: {nombre} falta o no tiene la huella de su manifiesto')
    return m


def vigente(environ: Mapping[str, str] | None = None) -> Path | None:
    """El dataset más reciente que pasa :func:`verificar`, o ``None``.

    Usuario, 2026-12-08: «¿dónde están los datasets de las descargas de Osinergmin de todas las empresas?»: estaban en
    la carpeta de fuentes normativas y ningún paquete de Colab los llevaba. Se busca en ``CSG_DATASET_REGULATORIO``
    (la carpeta del dataset o la que los guarda) y, sin ella, en ``CSG_FUENTES_NORMATIVAS``; manda el más reciente por
    fecha de modificación, y uno roto se salta (el anterior íntegro sigue valiendo)."""
    import os
    env = os.environ if environ is None else environ
    for variable in (VARIABLE, VARIABLE_FUENTES):
        texto = (env.get(variable) or '').strip()
        if not texto or not Path(texto).is_dir():
            continue
        raiz = Path(texto)
        candidatos = [raiz] if (raiz / MANIFIESTO).is_file() else sorted(
            (p for p in raiz.iterdir() if p.is_dir() and p.name.startswith(PREFIJO)),
            key=lambda p: p.stat().st_mtime, reverse=True)
        for c in candidatos:
            try:
                verificar(c)
            except DatasetRegulatorioError:
                continue
            return c
    return None


def _filas_jsonl(ruta: Path) -> list[dict]:
    return [json.loads(l) for l in ruta.read_text(encoding='utf-8').splitlines() if l.strip()] if ruta.is_file() else []


def frenaje_admitido(manifiesto: Mapping) -> str | None:
    """113:RF-136: ``None`` si el texto del frenaje se limpió con la versión vigente; si no, por qué no sale."""
    if int(manifiesto.get('frenaje_sin_nombres') or 0) >= FRENAJE_SIN_NOMBRES:
        return None
    return ('el texto de sus factores de frenaje se construyó sin quitar los nombres de las concesionarias y de sus '
            'instalaciones; vuelva a construirlo con «Construir el dataset regulatorio» en «Entrenar en Colab Pro»')


def leer(carpeta: Path | str, particiones: Iterable[str] = PARTICIONES, *,
         para_colab: bool = False) -> dict[str, dict[str, list[dict]]]:
    """``{tabla: {partición: filas}}`` del dataset, verificado y con la comprobación de que puede salir.

    Con ``para_colab``, el frenaje de un dataset que no pasa :func:`frenaje_admitido` sale vacío: su texto libre
    llevaba nombres reales (113:RF-136); el cumplimiento, que son cifras con seudónimo, sí sale.

    RF-19: ninguna empresa está en dos particiones (una de prueba en el entrenamiento sería examinar con lo aprendido).
    113:RF-23: cada empresa es un seudónimo y ninguna fila trae un campo que no esté en :data:`CAMPOS`."""
    carpeta = Path(carpeta)
    m = verificar(carpeta)
    particiones = tuple(particiones)
    sin_frenaje = para_colab and frenaje_admitido(m) is not None
    datos: dict[str, dict[str, list[dict]]] = {}
    for tabla, campos in CAMPOS.items():
        datos[tabla] = {}
        for p in particiones:
            ruta = carpeta / f'{tabla}_{p}.jsonl'
            filas = [] if (sin_frenaje and tabla == 'frenaje') else _filas_jsonl(ruta)
            for i, f in enumerate(filas, 1):
                if not _SEUDONIMO.match(str(f.get('empresa') or '')):
                    raise DatasetRegulatorioError(f'{ruta.name}, fila {i}: la empresa no lleva seudónimo')
                ajenos = sorted(set(f) - campos)
                if ajenos:
                    raise DatasetRegulatorioError(f"{ruta.name}, fila {i}: campos sin revisar ({', '.join(ajenos)})")
            datos[tabla][p] = filas
    empresas = {p: {f['empresa'] for t in datos.values() for f in t[p]} for p in particiones}
    for i, a in enumerate(particiones):
        for b in particiones[i + 1:]:
            if empresas[a] & empresas[b]:
                raise DatasetRegulatorioError(f'{len(empresas[a] & empresas[b])} empresas a la vez en {a} y {b}')
    return datos


def copiar_para_colab(origen: Path | str, destino: Path | str) -> dict:
    """113:RF-133: deja en ``destino`` las particiones de entrenamiento y validación del dataset, fila a fila como
    están, y un manifiesto con cuántas filas y empresas lleva y la huella del dataset de origen. La prueba no sale."""
    origen, destino = Path(origen), Path(destino)
    m = verificar(origen)
    datos = leer(origen, para_colab=True)
    destino.mkdir(parents=True, exist_ok=True)
    # El texto de un factor nombra a veces a otra concesionaria («espera la firma de EMP_…»): si esa es de la prueba,
    # su seudónimo saldría a Colab pegado a texto de entrenamiento. Se cambia por uno genérico.
    salen = {f['empresa'] for por in datos.values() for p in PARTICIONES_COLAB for f in por[p]}
    for por in datos.values():
        for p in PARTICIONES_COLAB:
            por[p] = [{**f, 'factor': _SEUDONIMO_EN_TEXTO.sub(
                lambda x: x.group(0) if x.group(0) in salen else SEUDONIMO_AJENO, f['factor'])}
                if isinstance(f.get('factor'), str) else f for f in por[p]]
    ficheros = {}
    for tabla, por in datos.items():
        for p in PARTICIONES_COLAB:
            ruta = destino / f'{tabla}_{p}.jsonl'
            publicar_duradero(ruta, ''.join(json.dumps(f, ensure_ascii=False) + '\n' for f in por[p]))
            ficheros[ruta.name] = {'filas': len(por[p]), 'sha256': _sha_fichero(ruta)}
    resumen = {'filas': {t: {p: len(por[p]) for p in PARTICIONES_COLAB} for t, por in datos.items()},
               'empresas': {p: len({f['empresa'] for por in datos.values() for f in por[p]})
                            for p in PARTICIONES_COLAB},
               'en_el_equipo': {'prueba': {t: len(por['prueba']) for t, por in datos.items()}},
               'cortes': (m.get('resumen') or {}).get('cortes') or [],
               **({'frenaje_fuera': frenaje_admitido(m)} if frenaje_admitido(m) else {})}
    manifiesto = {'schema': 'csg-regulatorio-colab-v1', 'origen_sha256': m.get('sha256'), 'ficheros': ficheros,
                  'resumen': resumen}
    write_json_atomic(destino / MANIFIESTO_COLAB, manifiesto)
    return manifiesto


def leer_de_colab(carpeta: Path | str) -> dict[str, dict[str, list[dict]]]:
    """Lo que :func:`copiar_para_colab` dejó en un paquete, con sus filas contadas (lo usan los guiones en Colab)."""
    carpeta = Path(carpeta)
    try:
        m = json.loads((carpeta / MANIFIESTO_COLAB).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise DatasetRegulatorioError(f'{carpeta}: sin manifiesto del dataset regulatorio') from exc
    datos: dict[str, dict[str, list[dict]]] = {t: {} for t in CAMPOS}
    for nombre, dato in (m.get('ficheros') or {}).items():
        # El paquete de las obras reescribe cada JSONL línea a línea al anonimizar (con los mismos datos si no hay rutas
        # de DIgSILENT): lo que se comprueba es el número de filas, no los bytes.
        filas = _filas_jsonl(carpeta / nombre)
        if len(filas) != dato.get('filas'):
            raise DatasetRegulatorioError(f'{nombre}: {len(filas)} filas y el manifiesto dice {dato.get("filas")}')
        tabla, _, parte = Path(nombre).stem.partition('_')
        datos.setdefault(tabla, {})[parte] = filas
    return datos


def retraso_del_paquete(carpeta: Path | str | None) -> dict:
    """114:RF-131: la distribución del retraso de entrada de las obras aprobadas aprendida con las empresas de
    entrenamiento y medida con las de validación, para el resultado y el manifiesto del candidato.

    Sin la carpeta (un paquete preparado sin el dataset) dice ``usado: False`` y por qué: la política se entrena como
    antes. Lo usan ``tools/madrl_entrenar.py`` y ``tools/masac_agente.py entrenar`` con ``--regulatorio``."""
    from convertersmartgrid.dominio.retraso_obras import DistribucionRetraso, RetrasoError, validar
    if carpeta is None or not Path(carpeta).is_dir():
        return {'usado': False, 'motivo': 'el paquete no trae el dataset regulatorio'}
    try:
        datos = leer_de_colab(carpeta)
        cumplimiento = datos.get('cumplimiento') or {}
        dist = DistribucionRetraso.de_cumplimiento(cumplimiento.get('entrenamiento') or [])
    except (DatasetRegulatorioError, RetrasoError) as exc:
        return {'usado': False, 'motivo': str(exc)}
    return {'usado': True, 'distribucion': dist.como_dict(),
            'validacion': validar(dist, cumplimiento.get('validacion') or [])}