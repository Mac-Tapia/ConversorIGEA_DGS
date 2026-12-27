"""La demanda del PIT dentro del expediente (107:RF-82; Norma Tarifas, arts. 6 a 9 y formatos F-101 a F-124).

Por qué existe (revisión de cobertura de la Norma Tarifas, 2026-12-08): cada cálculo de la demanda (la medida del Año
Representativo, la historia, la cadena regulatoria, los usuarios libres, los resúmenes, la densidad y la generación)
existía con sus pruebas, pero ``armado.armar_expediente`` solo llenaba F-001 a F-003: en el expediente de la web los
Formatos de Demanda salían como plantilla «sin datos de origen». Aquí se encadenan, en el orden del art. 8 (recopilar,
proyectar la energía por nivel, convertirla en potencia y caracterizarla en el espacio), con lo que declara el área en
el perfil, en ``pit.areas[].demanda``:

- ``fecha_presentacion`` (AAAA-MM-DD): fija el Año Representativo (art. 3.1);
- ``empresa``: la de la fijación del VAD cuyas pérdidas estándar suben la energía (art. 8.1.2.d);
- ``medicion``: ``libros`` (rutas del espacio), ``convencion``, ``clase``, ``tolerancia_kw``, ``pares`` y
  ``barra_de_alimentador``; con ``sistemas_electricos`` del área dan F-101 a F-103;
- ``historia``: ruta del espacio de un JSON con la historia del área (``demanda_proyeccion.proyectar_ventas``): F-104 a
  F-107 y las ventas de F-108;
- ``cargas_nuevas``: ruta de un JSON con las demandas incorporadas (``descripcion``, ``sed``, ``alimentador``, ``kw``,
  ``anio_ingreso`` y ``etapas``) y, con ``pit.usuarios_libres``, F-113 a F-118;
- ``densidad``: ruta de un JSON con las SED (``este``, ``norte``, ``kw`` y ``sistema``): F-123;
- las centrales del área (``pit.areas[].centrales``, alimentador → medidor de ``generacion``) y los mismos libros: F-124;
- ``demandas_nuevas`` (con ``tasas_sistema`` y ``tolerancia_tasa_pp``) e ``incorporadas``: rutas de JSON con las
  demandas nuevas del estudio (num. 8.1.2.c) y las incorporadas con su documento y su cronograma (num. 6.2.8).

Cada fichero se lee del espacio de trabajo con su huella; lo que no se declara deja su formato como plantilla con la
causa, y un paso que falla se nombra como pendiente del armado, sin detener los demás.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from ...dominio.pit import PitError
from ...dominio.registro_normativo import RegistroNormativo
from ...dominio.util import publicar_duradero
from ...aplicacion.pit.red_area import RedArea

__all__ = ['SUSTENTO_DEMANDA', 'demanda_publicada', 'fuentes_de_demanda']

#: El fichero del expediente con el cálculo de sustento de la demanda (art. 5.4: los archivos de cálculo).
SUSTENTO_DEMANDA = 'demanda_sustento.json'


def _area_cruda(perfil: Mapping[str, Any], codigo: str) -> Mapping[str, Any]:
    for a in ((perfil.get('pit') or {}).get('areas') or ()):
        if isinstance(a, Mapping) and str(a.get('codigo')) == codigo:
            return a
    return {}


def _ruta(raiz: Path, valor: Any, donde: str) -> Path:
    ruta = (Path(raiz) / str(valor or '')).resolve()
    if not valor or not ruta.is_relative_to(Path(raiz).resolve()) or not ruta.is_file():
        raise PitError(f'{donde}: {valor!r} no es un fichero del espacio de trabajo')
    return ruta


def _huella(rutas: Sequence[Path]) -> str:
    h = hashlib.sha256()
    for r in rutas:
        h.update(r.name.encode('utf-8'))
        h.update(hashlib.sha256(r.read_bytes()).digest())
    return h.hexdigest()


def _json(ruta: Path, donde: str) -> Any:
    try:
        return json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise PitError(f'{donde}: {ruta.name} no es un JSON ({exc})') from None


def demanda_publicada(raiz: Path, area: Any, proyeccion: Sequence[Mapping[str, Any]], anio_0: int) -> dict[str, Any] | None:
    """107:RF-328: el F-100 del que sale la demanda del estudio, con su resumen por SET (F-120) desde ``anio_0``.

    El 26-12, un estudio con la demanda de un F-100 publicado emitía el libro oficial de demanda vacío y pedía al operador la
    medición y la historia que ese F-100 ya resume. ``None`` si la demanda del estudio no sale de él."""
    from .procedimiento import codigo_de_area, libro_f100
    from .reproduccion import abrir_libro, leer_formato_publicado

    libro = libro_f100(raiz)
    if not libro or libro.get('error') or (libro.get('area') and codigo_de_area(libro['area']) != codigo_de_area(area.codigo)):
        return None
    ruta = Path(libro['ruta'])
    if not any(str(f.get('origen') or '').endswith(ruta.name) for f in proyeccion):
        return None
    hojas = [h.strip() for h in abrir_libro(ruta).sheet_names]
    f120 = leer_formato_publicado(ruta, next((h for h in ('F-120 (SET)', 'F-120') if h in hojas), 'F-120'))
    filas = []
    for f in f120['filas']:
        de = dict(zip(f120['anios'], f['serie']))
        filas.append({k: f[k] for k in ('sistema', 'set', 'barra', 'tension_kv')}
                     | {'potencia_mw': [de.get(a) for a in range(anio_0, max(f120['anios']) + 1)]})
    return {'nombre': libro['nombre'], 'ruta': ruta, 'huella': libro['huella'], 'hojas': hojas, 'filas': filas}


def fuentes_de_demanda(raiz: Path | str, perfil: Mapping[str, Any], registro: RegistroNormativo, area: Any,
                       red: RedArea, carpeta: Path | str, *, anio_0: int, fecha: str | None = None,
                       reconocidas: Sequence[Mapping[str, Any]] = (),
                       proyeccion: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """Las fuentes de F-101 a F-124 para ``llenado.llenar_formatos``, el sustento del cálculo y lo que falta.

    ``reconocidas``: las demandas nuevas de la resolución de Precios en Barra vigente
    (``precios_barra.demandas_reconocidas``), que entran con su cita (num. 8.1.2.c). ``registros`` es la medida del Año
    Representativo instante a instante (``demanda_regulatoria.tabla_de_registros``) para la hoja «Registros» (107:RF-190).

    Devuelve ``fuentes`` (clave de fuente → entrada de su mapeador), ``sustento`` (fichero del expediente →
    descripción y uso), ``pendientes`` (lo que no se pudo y por qué), ``demanda_sein`` (año calendario → barra → (P, Q)
    de la coincidente con la máxima del SEIN, F-122, para las pérdidas del art. 3.18) y ``avisos``."""
    from .demanda_proyeccion import anio_representativo, historia_para_formatos, proyectar_ventas

    raiz, carpeta = Path(raiz), Path(carpeta)
    cruda = _area_cruda(perfil, area.codigo)
    entradas = cruda.get('demanda') if isinstance(cruda.get('demanda'), Mapping) else None
    salida: dict[str, Any] = {'fuentes': {}, 'sustento': {}, 'pendientes': [], 'avisos': [], 'demanda_sein': {},
                              'registros': None, 'demandas_nuevas': None, 'resumen': None, 'publicada': None}
    if not entradas and (publicada := demanda_publicada(raiz, area, proyeccion, anio_0)) is not None:
        shutil.copyfile(publicada['ruta'], carpeta / publicada['nombre'])
        salida['publicada'], salida['resumen'] = publicada, {'filas': {'F-120': publicada['filas']}}
        salida['sustento'][publicada['nombre']] = {
            'descripcion': f'Libro F-100 publicado con la demanda que usa el estudio, sin cambios (sha256 {publicada["huella"]})',
            'uso': 'formatos de demanda F-101 a F-124 y sus hojas de trabajo (107:RF-328)'}
        return salida
    if not entradas:
        salida['pendientes'].append(f'pit.areas[{area.codigo}].demanda: el área no declara las entradas de la demanda '
                                    '(medición, historia, cargas nuevas, densidad): F-101 a F-124 salen como plantilla')
        return salida
    pend, fuentes, avisos = salida['pendientes'], salida['fuentes'], salida['avisos']
    donde = f'pit.areas[{area.codigo}].demanda'
    sustento: dict[str, Any] = {'area': area.codigo, 'anio_0': anio_0}
    historia = None
    if entradas.get('historia'):
        try:
            ruta_h = _ruta(raiz, entradas['historia'], f'{donde}.historia')
            historia = dict(_json(ruta_h, f'{donde}.historia'))
            fuente_h = {'nombre': ruta_h.name, 'huella': _huella([ruta_h])}
        except PitError as exc:
            pend.append(str(exc))
    # Art. 3.1: el Año Representativo sale de la fecha de presentación; uno declarado distinto es un error.
    rep = None
    if entradas.get('fecha_presentacion'):
        try:
            rep, cita = anio_representativo(registro, entradas['fecha_presentacion'],
                                            (historia or {}).get('anio_representativo'), fecha)
            sustento['anio_representativo'] = {'anio': rep, **cita}
        except PitError as exc:
            pend.append(str(exc))
            historia = None
    elif historia is not None and historia.get('anio_representativo') is not None:
        rep = int(historia['anio_representativo'])
        avisos.append(f'{donde} no declara la fecha de presentación: el Año Representativo {rep} es el de la historia y '
                      'no se comprueba contra el art. 3.1')
    else:
        pend.append(f'{donde}.fecha_presentacion: sin ella no se fija el Año Representativo (art. 3.1)')
    empresa = str(entradas.get('empresa') or '').strip()
    salida_3b = topologia = None
    medicion = entradas.get('medicion') if isinstance(entradas.get('medicion'), Mapping) else None
    libros: list[Path] = []
    if medicion and rep is not None:
        from .demanda_regulatoria import demanda_regulatoria, topologia_desde
        try:
            libros = [_ruta(raiz, x, f'{donde}.medicion.libros') for x in medicion.get('libros') or ()]
            if not libros:
                raise PitError(f'{donde}.medicion.libros: sin libros de la medida de cabecera no hay F-101 a F-103')
            sistemas = cruda.get('sistemas_electricos')
            pares = [tuple(p) for p in medicion.get('pares') or ()] or None
            salida_3b = demanda_regulatoria(registro, area, red, sistemas, [str(x) for x in libros], rep,
                                            convencion=medicion.get('convencion'),
                                            tolerancia_kw=medicion.get('tolerancia_kw'), clase=medicion.get('clase'),
                                            barra_de_alimentador=medicion.get('barra_de_alimentador'), pares=pares)
            # 107:RF-190: la serie instante a instante va a la hoja «Registros», no al JSON de sustento (un año de
            # registros de 15 minutos por devanado lo haría crecer sin aportar nada que la hoja no tenga).
            salida['registros'] = salida_3b.pop('registros', None)
            topologia, _ =topologia_desde(area, red, sistemas, medicion.get('barra_de_alimentador'))
            fuentes['demanda_3b'] = {'fuente': {'nombre': 'medición de cabecera', 'huella': _huella(libros)},
                                     'salida': salida_3b, 'red': red}
            sustento['medida_anio_representativo'] = salida_3b
        except PitError as exc:
            pend.append(f'F-101 a F-103: {exc}')
    elif rep is not None:
        pend.append(f'{donde}.medicion: sin la medida de cabecera del Año Representativo no hay F-101 a F-103 ni la '
                    'cadena F-108 a F-124')
    proyeccion = None
    if historia is not None and rep is not None:
        try:
            historia['anio_representativo'] = rep
            proyeccion = proyectar_ventas(registro, historia, anio_0=anio_0, fecha=fecha)
            formatos = historia_para_formatos({**historia, 'area': historia.get('area') or area.codigo})
            fuentes['historia'] = {'fuente': fuente_h, 'historia': formatos}
            fuentes['tendencias'] = {'fuente': fuente_h, 'sistemas': proyeccion['tendencias']}
            fuentes['econometrico'] = {'fuente': fuente_h, 'area': area.codigo, 'modelos': proyeccion['econometricos']}
            avisos += proyeccion['avisos']
            sustento['proyeccion_ventas'] = proyeccion
        except PitError as exc:
            pend.append(f'F-104 a F-107: {exc}')
    elif entradas.get('historia') is None:
        pend.append(f'{donde}.historia: sin la historia del área no hay F-104 a F-108 ni proyección de ventas')
    cadena = None
    if salida_3b is not None and proyeccion is not None:
        from .demanda_cadena import cadena_regulatoria
        if not empresa:
            pend.append(f'{donde}.empresa: sin la empresa de la fijación del VAD no hay pérdidas estándar (8.1.2.d)')
        try:
            cadena = cadena_regulatoria(registro, empresa, salida_3b, red, proyeccion['ventas'], fecha=fecha)
            fuentes['cadena'] = {'fuente': fuente_h, 'cadena': cadena}
            avisos += cadena['avisos']
            sustento['cadena'] = {k: cadena[k] for k in ('horizonte', 'horas', 'perdidas', 'formula')}
        except PitError as exc:
            pend.append(f'F-108 a F-112: {exc}')
    usuarios = None
    if salida_3b is not None and topologia is not None:
        from .usuarios_libres import proyeccion_usuarios, ubicacion_de_alimentadores, usuarios_del_perfil
        try:
            cargas, fuente_u = [], {'nombre': 'perfil (pit.usuarios_libres)', 'huella': ''}
            if entradas.get('cargas_nuevas'):
                ruta_c = _ruta(raiz, entradas['cargas_nuevas'], f'{donde}.cargas_nuevas')
                cargas = [SimpleNamespace(descripcion=c.get('descripcion'), sed=c.get('sed'),
                                          alimentador=c.get('alimentador'), kw=float(c['kw']),
                                          anio_ingreso=c.get('anio_ingreso'),
                                          etapas=[tuple(e) for e in c.get('etapas') or ()],
                                          tension_bt_kv=c.get('tension_bt_kv'))
                          for c in _json(ruta_c, f'{donde}.cargas_nuevas')]
                fuente_u = {'nombre': ruta_c.name, 'huella': _huella([ruta_c])}
            usuarios = proyeccion_usuarios(registro, empresa, salida_3b, ubicacion_de_alimentadores(topologia, red),
                                           anio_0=anio_0, cargas_nuevas=cargas, libres=usuarios_del_perfil(perfil, registro, fecha),
                                           fecha=fecha)
            fuentes['usuarios'] = {'fuente': fuente_u, 'proyeccion': usuarios, 'area': area.codigo}
            avisos += usuarios['avisos']
        except (PitError, KeyError, TypeError, ValueError) as exc:
            pend.append(f'F-113 a F-118: {exc}')
    if cadena is not None:
        from .demanda_resumen import resumen_demanda
        try:
            resumen = resumen_demanda(registro, cadena, usuarios['para_resumen'] if usuarios else None, fecha)
            fuentes['resumen'] = {'fuente': fuente_h, 'cadena': cadena,
                                  'libres': usuarios['para_resumen'] if usuarios else None, 'area': area.codigo}
            salida['demanda_sein'] = _coincidente_sein(resumen, anio_0)
            salida['resumen'] = resumen                # 107:RF-192: las variantes por SET del F-120
        except PitError as exc:
            pend.append(f'F-119 a F-122: {exc}')
    f120: dict[int, float] = {}
    if fuentes.get('resumen'):
        # 107:RF-87: la suma de las cuadrículas de cada año es la potencia del F-120 (TOTAL del área) de ese año.
        from .demanda_norma import totales_por_nivel
        total = totales_por_nivel(registro, resumen['filas']['F-120'], fecha)['TOTAL']
        f120 = {i: v for i, v in enumerate(total) if v is not None}
    if entradas.get('densidad') and cadena is not None:
        from .densidad import factores_por_sistema, mapas_f123
        try:
            ruta_d = _ruta(raiz, entradas['densidad'], f'{donde}.densidad')
            sub = carpeta / 'densidad'
            seds = _json(ruta_d, f'{donde}.densidad')
            mapas = mapas_f123(registro, seds, factores_por_sistema(cadena), sub,
                               area=area.codigo, fecha=fecha, f120_mw=f120 or None)
            avisos += mapas['avisos']
            if entradas.get('sets'):
                # Num. 8.1.4 y etapa 4 del art. 8: cada año del horizonte, con cada SET y su radio de influencia.
                from .demanda_norma import densidades_del_horizonte
                ruta_s = _ruta(raiz, entradas['sets'], f'{donde}.sets')
                horizonte = densidades_del_horizonte(registro, seds, factores_por_sistema(cadena), f120,
                                                     _json(ruta_s, f'{donde}.sets'), fecha=fecha)
                avisos += horizonte['avisos']
                sub.mkdir(parents=True, exist_ok=True)
                publicar_duradero(sub / 'radios_de_influencia.json', json.dumps(
                    {a: {'suma_mw': d['suma_mw'], 'f120_mw': d['f120_mw'], 'sets': d['sets']}
                     for a, d in horizonte['anios'].items()}, ensure_ascii=False, indent=1, sort_keys=True) + '\n')
            else:
                pend.append(f'{donde}.sets: sin las SET con su punto UTM no se ubican sus radios de influencia (num. '
                            '8.1.4)')
            fuentes['densidad'] = {'fuente': {'nombre': ruta_d.name, 'huella': _huella([ruta_d])}, 'mapas': mapas,
                                   'area': area.codigo}
            for f in sorted(sub.rglob('*')):
                if f.is_file():
                    salida['sustento'][f.relative_to(carpeta).as_posix()] = {
                        'descripcion': f'Mapa de densidad de carga del F-123 ({f.suffix[1:].upper()})',
                        'uso': 'formato F-123: caracterización espacial de la carga (art. 8.1.4)'}
        except PitError as exc:
            pend.append(f'F-123: {exc}')
    centrales = cruda.get('centrales') if isinstance(cruda.get('centrales'), Mapping) else None
    if centrales and libros:
        from .generacion import generacion_medida
        try:
            curvas, _, huecos = generacion_medida([str(x) for x in libros], centrales)
            fuentes['generacion'] = {'fuente': {'nombre': 'medición de generación', 'huella': _huella(libros)},
                                     'centrales': centrales, 'curvas': curvas, 'area': area.codigo,
                                     'titular': (area.titulares or (None,))[0], 'huecos': huecos}
        except PitError as exc:
            pend.append(f'F-124: {exc}')
    if entradas.get('generacion_declarada'):
        # 107:RF-88: las capacidades efectivas que declaran los generadores con su sustento (num. 9.1.1) van al F-124
        # en lugar de la máxima medida; la capacidad requerida por sistema, central y grupo (9.1.2), al sustento.
        from .demanda_norma import capacidad_requerida, capacidades_declaradas
        try:
            ruta_g = _ruta(raiz, entradas['generacion_declarada'], f'{donde}.generacion_declarada')
            vig = int(entradas.get('anio_vigencia') or anio_0 + 1)
            decl = capacidades_declaradas(registro, _json(ruta_g, f'{donde}.generacion_declarada'), vig, raiz, fecha)
            pend += [f'F-124: {h}' for h in decl['huecos']]
            fuentes['generacion'] = {**fuentes.get('generacion', {}),
                                     'fuente': {'nombre': ruta_g.name, 'huella': _huella([ruta_g])},
                                     'declaradas': decl['validas'], 'area': area.codigo}
            sustento['generacion_requerida'] = capacidad_requerida(decl['validas'], decl['anios'])
        except PitError as exc:
            pend.append(f'F-124: {exc}')
    # 107:RF-83 (num. 8.1.2.c): las demandas nuevas reconocidas en Precios en Barra entran con su cita; las del
    # estudio (``demandas_nuevas``), solo con su factibilidad o el documento de la institución, y su tasa comparada.
    from .demanda_norma import demandas_incorporadas, validar_demandas_nuevas
    if entradas.get('demandas_nuevas') or reconocidas:
        try:
            nuevas = (_json(_ruta(raiz, entradas['demandas_nuevas'], f'{donde}.demandas_nuevas'),
                            f'{donde}.demandas_nuevas') if entradas.get('demandas_nuevas') else [])
            val = validar_demandas_nuevas(registro, nuevas, list(reconocidas), entradas.get('tasas_sistema') or {},
                                          raiz, tolerancia_pp=entradas.get('tolerancia_tasa_pp'), fecha=fecha)
            pend += [f'demandas nuevas: {h}' for h in val['huecos']]
            avisos += val['avisos']
            sustento['demandas_nuevas'] = val
            salida['demandas_nuevas'] = val            # 107:RF-193: las hojas «Factib.» del libro F-100
        except PitError as exc:
            pend.append(f'demandas nuevas: {exc}')
    # 107:RF-85 (num. 6.2.8): cada demanda incorporada con el documento de su magnitud y su cronograma hasta el año 30.
    if entradas.get('incorporadas'):
        try:
            inc = demandas_incorporadas(registro, _json(_ruta(raiz, entradas['incorporadas'],
                                                              f'{donde}.incorporadas'), f'{donde}.incorporadas'),
                                        raiz, fecha)
            pend += [f'demandas incorporadas: {h}' for h in inc['huecos']]
            sustento['demandas_incorporadas'] = inc
        except PitError as exc:
            pend.append(f'demandas incorporadas: {exc}')
    # 107:RF-85: el sustento de F-113, F-114 y F-116 que declara el área, con la huella de cada documento.
    from .demanda_norma import sustento_de_usuarios
    usu = sustento_de_usuarios(raiz, cruda)
    pend += usu['huecos']
    for d in usu['documentos']:
        salida['sustento'][f'sustento_usuarios/{d["nombre"]}'] = {
            'descripcion': f'Sustento de {d["formato"]} ({d.get("usuario")}), sha256 {d["huella"]}',
            'uso': 'formatos F-113, F-114 y F-116 (num. 8.1.2.b)', 'origen': d['ruta']}
    if len(sustento) > 2:
        # 001:RF-5: el sustento se publica de forma atómica, como todo JSON del expediente.
        publicar_duradero(carpeta / SUSTENTO_DEMANDA, json.dumps(sustento, ensure_ascii=False, indent=1, sort_keys=True,
                                                                 default=str) + '\n')
        salida['sustento'][SUSTENTO_DEMANDA] = {
            'descripcion': 'Cálculo de sustento de la demanda: Año Representativo con su cita, medida de cabecera con '
                           'sus factores (F-101 a F-103), modelos de proyección de ventas con su ecuación, R², t, F y '
                           'pruebas de validación, atípicos excluidos con su causa, y la cadena regulatoria',
            'uso': 'formatos F-101 a F-112 y la memoria de la proyección de la demanda (arts. 6 y 8)'}
    return salida


def _coincidente_sein(resumen: Mapping[str, Any], anio_0: int) -> dict[int, dict[str, float]]:
    """Año calendario → barra → MW de la demanda coincidente con la máxima del SEIN (F-122: F-112 + F-118); un año con
    alguna barra sin valor no entra."""
    filas = (resumen.get('filas') or {}).get('F-122') or ()
    por_anio: dict[int, dict[str, float]] = {}
    incompletos: set[int] = set()
    for f in filas:
        barra = f.get('barra')
        for i, p in enumerate(f.get('potencia_mw') or ()):
            anio = anio_0 + i
            if barra is None or p is None:
                incompletos.add(anio)
                continue
            por = por_anio.setdefault(anio, {})
            por[str(barra)] = por.get(str(barra), 0.0) + float(p)
    return {a: v for a, v in sorted(por_anio.items()) if v and a not in incompletos}
