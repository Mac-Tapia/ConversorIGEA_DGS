"""F-113 del F-100: los usuarios libres con su medición y las demandas incorporadas del bloque (spec 107, RF-229).

Por qué. En la modificación 2025 del área de referencia, el F-113 tiene dos bloques: 271 filas de usuarios con medición
propia (su máxima, sus coincidentes con la máxima de su SET, de su sistema, de su devanado y del SEIN, y su energía del
año) y 62 de demandas incorporadas (la potencia pedida en su factibilidad, con los factores de su barra). Copiarlos del
periodo anterior repetía usuarios que ya no están y medidas de otro año. Aquí salen de lo que el conversor ya tiene:

- **con medición**: los libros mensuales de clientes importantes del año base (``demanda_medida.leer_clientes``: su
  POT y su EA de cada mes; ``curvas_de_clientes``: su curva de 15 minutos). La máxima es la mayor POT del año y la
  energía la suma de las EA, solo con los doce meses. Las coincidentes son su potencia en el instante de la máxima de su
  barra, de su SET y de su sistema, que dan las curvas de «Registros» del mismo libro nuevo, y en el instante de la
  máxima del SEIN que declara el operador en los ajustes;
- **incorporadas**: el libro de cargas nuevas del espacio (``cargas_pf.leer_nuevas``), con los factores de la curva de
  su barra: FPHMS (su valor en la máxima del sistema), FCP (en la de su SET), FS (en la del SEIN) y FC (media sobre
  máxima), todos sobre su máxima. Una ampliación entra como su propia fila con lo que pide, como en el formato entregado.

Cada usuario se casa por su código (NIS o suministro) y se ubica por su alimentador: la estructura da su SET y su
sistema, y el libro de medidores la tensión del alimentador, con la que se elige la barra de «Registros». Lo que no se
puede saber (un alimentador fuera de la estructura, una barra que «Registros» no midió, la máxima del SEIN sin declarar,
un mes sin libro) queda vacío con su motivo, nunca con el valor del periodo anterior. Lo que se escribió y de dónde sale
queda en el informe ``f113.json`` junto al libro.
"""
from __future__ import annotations

import re
import shutil
import tempfile
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ...dominio.pit import PitError
from ...dominio.util import plural
from . import formatos_plantilla as fp

#: Qué es cada columna de entrada del F-113, por su cabecera (sin tildes, en minúsculas).
COLUMNAS = (('fphms', r'^fphms\b'), ('fcp', r'^fcp\b'), ('fs', r'^fs\b'), ('fc', r'^fc$'),
            ('tension', r'\btension\b'), ('maxima', r'\bmaxima\b'), ('coinc_sein', r'\bmax sein\b'),
            ('coinc_set', r'\bmax set\b'), ('coinc_se', r'\bmax se\b'), ('coinc_dev', r'\bdevanado\b'),
            ('energia', r'\benergia\b'))
#: Las columnas de rótulo de cada fila, por el texto de su cabecera.
ROTULOS = (('sistema', 'sistema'), ('set', 'subestacion'), ('barra', 'barra'), ('nombre', 'nombre'))


def columnas_del_formato(h: fp.Hoja) -> dict[str, int]:
    """Campo → número de columna de entrada, por su cabecera."""
    salida: dict[str, int] = {}
    for col in h.columnas_entrada:
        texto = fp.normal(col.cabecera)
        campo = next((k for k, patron in COLUMNAS if k not in salida and re.search(patron, texto)), None)
        if campo:
            salida[campo] = fp.numero(col.letra)
    return salida


def columnas_de_rotulo(ws: Any, hasta: int) -> dict[str, int]:
    """Campo de rótulo → columna, por los textos de la cabecera (filas anteriores a los datos)."""
    salida: dict[str, int] = {}
    for c in range(1, 8):
        textos = ' '.join(fp.normal(ws.cell(r, c).value) for r in range(1, hasta) if isinstance(ws.cell(r, c).value, str))
        for campo, palabra in ROTULOS:
            if campo not in salida and re.search(rf'\b{palabra}\b', textos):
                salida[campo] = c
                break
    return salida


def _maximo(curva: Mapping[datetime, float]) -> tuple[datetime, float] | None:
    return max(curva.items(), key=lambda kv: (kv[1], -kv[0].timestamp())) if curva else None


def _sumar(curvas: Iterable[Mapping[datetime, float]]) -> dict[datetime, float]:
    total: dict[datetime, float] = defaultdict(float)
    for curva in curvas:
        for t, v in curva.items():
            total[t] += v
    return dict(total)


def _en(curva: Mapping[datetime, float], t: datetime, paso: timedelta) -> float | None:
    """El valor de la curva en el instante, o en el registro más cercano dentro de un intervalo (un libro marca el
    inicio del intervalo y otro su final)."""
    if t in curva:
        return curva[t]
    for d in (paso, -paso):
        if t + d in curva:
            return curva[t + d]
    return None


class Barras:
    """Las barras de «Registros» del libro nuevo: su curva de potencia, sus alimentadores y la máxima de cada barra,
    SET y sistema."""

    def __init__(self, datos: Mapping[str, Any], estructura: Any) -> None:
        self.curvas: dict[str, dict[datetime, float]] = dict(datos.get('curvas_kw') or {})
        self.kv_alimentador: dict[str, float] = dict(datos.get('kv_alimentador') or {})
        self.paso: timedelta = datos.get('paso') or timedelta(minutes=15)
        self.columnas = [c for c in datos.get('columnas') or () if c.get('magnitud') == 'kw']
        self.estructura = estructura
        self._max: dict[tuple[str, str], tuple[datetime, float] | None] = {}

    def de_alimentador(self, alimentador: str) -> tuple[dict[str, Any] | None, str]:
        """La barra del alimentador: la que lo lista entre los suyos o, si no, la única de su SET con su tensión."""
        a = self.estructura.alimentador(alimentador) if self.estructura is not None else None
        if a is None:
            return None, f'el alimentador {alimentador} no está en la estructura de la empresa'
        propias = [c for c in self.columnas if alimentador in (c.get('alimentadores') or ())]
        if len(propias) == 1:
            return propias[0], ''
        kv = self.kv_alimentador.get(alimentador)
        en_set = [c for c in self.columnas if c.get('set_codigo') == a.set_codigo]
        mismas = [c for c in en_set if kv is not None and c.get('kv') is not None and abs(c['kv'] - kv) < 0.05]
        if len(mismas) == 1:
            return mismas[0], ''
        if not en_set:
            return None, f'«Registros» no tiene ninguna barra de la SET {a.set_codigo} ({alimentador})'
        return None, (f'{alimentador}: {len(mismas) or "ninguna"} {plural(len(mismas), "barra", "barras")} de {a.set_codigo} a '
                      f'{kv if kv is not None else "¿?"} kV en «Registros»')

    def maxima(self, que: str, clave: str) -> tuple[datetime, float] | None:
        """El instante y el valor de la máxima de una barra (``letra``), una SET (``set``) o un sistema (``sistema``)."""
        if (que, clave) not in self._max:
            if que == 'letra':
                curva = self.curvas.get(clave) or {}
            elif que == 'set':
                curva = _sumar(self.curvas.get(c['letra']) or {} for c in self.columnas if c.get('set_codigo') == clave)
            else:
                sets = {a.set_codigo for a in (self.estructura.alimentadores.values() if self.estructura else ())
                        if a.sistema == clave}
                curva = _sumar(self.curvas.get(c['letra']) or {} for c in self.columnas if c.get('set_codigo') in sets)
            self._max[(que, clave)] = _maximo(curva)
        return self._max[(que, clave)]


def _libros_de_clientes(ruta: Path, carpeta: Path, anio: int
                        ) -> tuple[list[tuple[Path, str]], list[Path], list[str]]:
    """Los libros de clientes importantes del año base, con su mes (``AAAA-MM``), y los de suministros que vengan con
    ellos (el alimentador de cada cliente y la tabla de renumeración de sus códigos)."""
    import zipfile

    from ...aplicacion import demanda_medida as dm
    from ...aplicacion.libros_por_anio import arbol_de_libros
    if ruta.suffix.lower() == '.zip':
        with zipfile.ZipFile(ruta) as z:
            for info in z.infolist():
                nombre = Path(info.filename)
                if not info.is_dir() and not nombre.is_absolute() and '..' not in nombre.parts:
                    z.extract(info, carpeta)
        libros = [x.ruta for x in arbol_de_libros(carpeta)]
    elif ruta.is_dir():
        libros = [x.ruta for x in arbol_de_libros(ruta)]
    else:
        libros = [ruta]
    salida, suministros, avisos = [], [], []
    # El mes de cada libro, catalogado por su carpeta: la de un año («2025/0125 Pulso e.xlsx») da el año que el nombre
    # «0125» no dice del todo (025:RF-1).
    mes_de: dict[Path, str | None] = {}
    for padre in sorted({p.parent for p in libros}):
        try:
            for m in dm.catalogar_libros_clientes(padre, None):
                mes_de[Path(m.path).resolve()] = m.mes
        except dm.DemandaError as exc:
            avisos.append(f'{padre.name}: {exc}')
    for p in libros:
        mes = mes_de.get(p.resolve())
        if mes is not None and int(mes[:4]) != anio:
            continue                                   # de otro año: ni se abre (un libro mensual pesa cientos de MB)
        if not dm.es_libro_clientes(p):
            try:
                dm.leer_suministros(p)
                suministros.append(p)
            except dm.DemandaError:
                avisos.append(f'{p.name}: no es un libro de clientes importantes ni de suministros')
            continue
        if mes is None:
            avisos.append(f'{p.name}: no se sabe de qué mes es')
        else:
            salida.append((p, mes))
    return sorted(salida, key=lambda x: x[1]), suministros, avisos


def leer_usuarios(libros: Sequence[tuple[Path, str]], suministros: Sequence[Path] = ()
                  ) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Por cliente: su código vigente, nombre, alimentador, la POT (kW) y la EA (kWh) de cada mes.

    El código se unifica con el libro de suministros: de enero a abril el libro mensual trae el código anterior y de
    mayo en adelante el actual (``demanda_medida.cruzar``), y el mismo cliente no debe salir dos veces."""
    from ...aplicacion import demanda_medida as dm
    tabla: list[Any] = []
    avisos: list[str] = []
    for p in suministros:
        filas, av = dm.leer_suministros(p)
        tabla += filas
        avisos += av
    usuarios: dict[str, dict[str, Any]] = {}
    for p, mes in libros:
        try:
            clientes, av = dm.leer_clientes(p)
        except dm.DemandaError as exc:
            avisos.append(f'{p.name}: {exc}')
            continue
        avisos += av
        if tabla:
            cruzados, sueltos = dm.cruzar(clientes, tabla)
            clientes = [*cruzados, *sueltos]
        for c in clientes:
            codigo = c.suministro_actual or c.codigo
            u = usuarios.setdefault(dm.clave_codigo(codigo), {'codigo': codigo, 'nombre': '', 'alimentador': '',
                                                             'pot': {}, 'ea': {}, 'en_libro': {}})
            u['en_libro'][mes] = c.codigo           # el código con que lo nombra el libro de ese mes
            u['nombre'] = c.nombre or u['nombre']
            u['alimentador'] = c.radial or u['alimentador']
            if c.pot is not None:
                u['pot'][mes] = float(c.pot)
            if c.ea is not None:
                u['ea'][mes] = float(c.ea)
    return usuarios, avisos


def usuarios(entorno: Mapping[str, Any] | None = None) -> fp.ProductorHoja:
    """107:RF-229: el productor del F-113."""
    entorno = entorno if entorno is not None else {}

    def producir(wb: Any, h: fp.Hoja, clas: fp.Clasificacion, delta: int
                 ) -> tuple[dict[tuple[int, int], Any], dict[str, str]]:
        ws = wb[h.nombre]
        anio = int(clas.anio_base) + int(delta)
        col = columnas_del_formato(h)
        if 'maxima' not in col:
            raise PitError(f'{h.nombre}: sin la columna de la máxima demanda')
        tope = min(h.fila_datos.values(), default=1)
        rot = columnas_de_rotulo(ws, tope)
        filas_libres = sorted(h.celdas.get(col.get('coinc_set', 0)) or ())
        filas_incorp = sorted(set(h.celdas.get(col.get('fphms', 0)) or ()) - set(filas_libres))
        fuentes = entorno.get('fuentes') or {}
        motivos_fuente = entorno.get('motivos') or {}
        contexto = entorno.get('contexto') or {}
        estructura = contexto.get('estructura')
        barras = Barras(entorno.get('barras') or {}, estructura)
        sein = (entorno.get('ajustes') or {}).get('sein_maxima')
        sein = datetime.fromisoformat(sein) if sein else None
        celdas: dict[tuple[int, int], Any] = {}
        sin: dict[int, set[str]] = defaultdict(set)
        informe: dict[str, Any] = {'anio': anio, 'libres': [], 'incorporadas': [], 'avisos': []}

        def rotular(r: int, fila: Mapping[str, Any] | None) -> None:
            for campo, c in rot.items():
                celdas[(r, c)] = None if fila is None else fila.get(campo)

        def poner(r: int, campo: str, valor: float | None, motivo: str) -> None:
            c = col.get(campo)
            if c is None or r not in (h.celdas.get(c) or ()):
                return
            celdas[(r, c)] = valor
            if valor is None:
                sin[c].add(motivo)

        def ubicar(alimentador: str) -> tuple[dict[str, Any], dict[str, Any] | None, str]:
            a = estructura.alimentador(alimentador) if estructura is not None and alimentador else None
            st = estructura.sets.get(a.set_codigo) if a is not None else None
            sis = estructura.sistemas.get(a.sistema) if a is not None else None
            barra, motivo = barras.de_alimentador(alimentador) if alimentador else (None, 'sin alimentador en la fuente')
            if estructura is None:
                motivo = 'sin la estructura de la empresa no se ubica al usuario'
            lugar = {'sistema': (sis.nombre if sis else (a.sistema if a else None)) or None,
                     'set': (st.nombre if st else None), 'set_codigo': a.set_codigo if a else None,
                     'sistema_codigo': a.sistema if a else None,
                     'barra': (f'{barra["set_texto"]} {barra["barra_texto"]}'.strip() if barra else None),
                     'tension': barras.kv_alimentador.get(alimentador) or (barra or {}).get('kv')}
            return lugar, barra, motivo

        def instantes(lugar: Mapping[str, Any], barra: Mapping[str, Any] | None) -> dict[str, tuple[datetime, float] | None]:
            return {'coinc_dev': barras.maxima('letra', barra['letra']) if barra else None,
                    'coinc_set': barras.maxima('set', lugar['set_codigo']) if lugar.get('set_codigo') else None,
                    'coinc_se': barras.maxima('sistema', lugar['sistema_codigo']) if lugar.get('sistema_codigo') else None,
                    'coinc_sein': (sein, 0.0) if sein else None}
        sin_instante = {'coinc_dev': 'sin la curva de su barra en «Registros»',
                        'coinc_set': 'sin la máxima de su SET en «Registros»',
                        'coinc_se': 'sin la máxima de su sistema en «Registros»',
                        'coinc_sein': 'falta declarar en los ajustes del F-100 el instante de la máxima del SEIN'}

        # --- Usuarios con medición propia ---
        carpeta = Path(tempfile.mkdtemp(prefix='csg_f100_clientes_'))
        try:
            ruta = fuentes.get('clientes')
            if filas_libres and not ruta:
                falta = motivos_fuente.get('clientes') or 'faltan los libros de clientes importantes del año base'
                for r in filas_libres:
                    rotular(r, None)
                    for campo in col:
                        poner(r, campo, None, falta)
            elif filas_libres:
                libros, suministros, avisos = _libros_de_clientes(Path(ruta), carpeta, anio)
                informe['avisos'] += avisos
                # Sin libro de suministros en la fuente, el del espacio (el de la calibración de la demanda).
                if not suministros and contexto.get('suministros') and Path(contexto['suministros']).is_file():
                    suministros = [Path(contexto['suministros'])]
                lista, avisos = leer_usuarios(libros, suministros)
                informe['avisos'] += avisos
                # Los usuarios libres en AT que no están en los libros de clientes de MT (en la modificación 2025, los
                # de 60 y 220 kV: 15 de 271 filas, con la mayor parte de la demanda): los declara el perfil en
                # «pit.usuarios_libres» (107:RF-9) con su máxima, y lo que su medición daría queda vacío con su motivo.
                for i, x in enumerate(contexto.get('usuarios_perfil') or ()):
                    lista[f'perfil:{i}'] = {'codigo': f'perfil:{x["nombre"]}', 'nombre': x['nombre'],
                                            'alimentador': x.get('alimentador') or '', 'pot': {'perfil': float(x['kw'])},
                                            'ea': {}, 'en_libro': {}, 'perfil': True}
                meses = [m for _, m in libros]
                todos = len(set(meses)) == 12
                ubicados = []
                for clave, u in lista.items():
                    lugar, barra, motivo = ubicar(u['alimentador'])
                    ubicados.append((lugar.get('sistema') or '~', lugar.get('set') or '~', u['nombre'], clave,
                                     u, lugar, barra, motivo))
                # Las filas de la plantilla son las que son (sus fórmulas no se tocan): si no caben todos, entran
                # primero los que tuvieron demanda en el año, de mayor a menor. Con los libros de 2025, 332 usuarios
                # para 271 filas, y 49 de ellos sin consumo en todo el año.
                def demanda(x: tuple) -> float:
                    return max(x[4]['pot'].values(), default=0.0)
                elegidos = sorted(ubicados, key=lambda x: (-demanda(x), x[3]))[:len(filas_libres)]
                fuera = [x for x in ubicados if x not in elegidos]
                if fuera:
                    informe['avisos'].append(
                        f'{len(ubicados)} usuarios con medición y {len(filas_libres)} filas en la plantilla: no caben '
                        f'{len(fuera)} ({sum(1 for x in fuera if not demanda(x))} sin demanda en el año): '
                        + ', '.join(f'{x[4]["codigo"]} ({demanda(x) / 1000:.3f} MW)' for x in fuera[:20])
                        + ('…' if len(fuera) > 20 else ''))
                ubicados = sorted(elegidos, key=lambda x: (x[0], x[1], x[2], x[3]))
                # Las potencias en los instantes de las máximas: un solo paso por cada libro mensual que hace falta.
                pedidos: dict[str, dict[str, set[datetime]]] = defaultdict(lambda: defaultdict(set))
                planes = []
                for r, (_, _, _, clave, u, lugar, barra, motivo) in zip(filas_libres, ubicados):
                    ins = instantes(lugar, barra)
                    planes.append((r, clave, u, lugar, barra, motivo, ins))
                    for campo, x in ins.items():
                        mes_x = f'{x[0]:%Y-%m}' if x is not None else ''
                        if x is not None and mes_x in u['en_libro']:
                            pedidos[mes_x][u['en_libro'][mes_x]].add(x[0])
                kw_en: dict[tuple[str, datetime], float] = {}
                from ...aplicacion import demanda_medida as dm
                avisar = entorno.get('progreso') or (lambda _m: None)
                for p, mes in libros:
                    if mes not in pedidos:
                        continue
                    avisar(f'F-113: curvas de {len(pedidos[mes])} usuarios en {p.name}')
                    # Con su mes: los libros de enero a abril traen hojas «día, hora» que sin él no son fechas
                    # (089:RF-14). El 09-12, sin el mes, el libro de febrero de 2025 daba 0 curvas de 327 clientes.
                    curvas, av = dm.curvas_de_clientes(p, list(pedidos[mes]), mes=mes)
                    informe['avisos'] += av
                    por_clave = {dm.clave_codigo(k): ts for k, ts in pedidos[mes].items()}
                    for codigo, pares in curvas.items():
                        curva = {t: kw for t, kw, _ in pares}
                        for t in por_clave.get(dm.clave_codigo(codigo), ()):
                            v = _en(curva, t, barras.paso)
                            if v is not None:
                                kw_en[(dm.clave_codigo(codigo), t)] = v
                for r, clave, u, lugar, barra, motivo, ins in planes:
                    rotular(r, {**lugar, 'nombre': u['nombre']})
                    poner(r, 'tension', lugar.get('tension'), motivo or 'sin la tensión de su alimentador')
                    pots = list(u['pot'].values())
                    maxima = max(pots) / 1000 if pots else None
                    poner(r, 'maxima', maxima, 'sin POT en los libros del año')
                    energia = sum(u['ea'].values()) / 1000 if todos and len(u['ea']) == 12 else None
                    del_perfil = 'declarado en el perfil (pit.usuarios_libres), sin medición propia en las fuentes'
                    poner(r, 'energia', energia, del_perfil if u.get('perfil') else
                          f'la EA de {12 - len(u["ea"])} meses no está en los libros del año')
                    fila_inf = {'fila': r, 'codigo': u['codigo'], 'nombre': u['nombre'],
                                'alimentador': u['alimentador'], **lugar, 'maxima_mw': maxima, 'energia_mwh': energia,
                                'barra_letra': barra['letra'] if barra else None, 'motivo': motivo}
                    for campo, x in ins.items():
                        if u.get('perfil'):
                            poner(r, campo, None, del_perfil)
                        elif x is None:
                            poner(r, campo, None, motivo or sin_instante[campo])
                            continue
                        v = kw_en.get((dm.clave_codigo(u['en_libro'].get(f'{x[0]:%Y-%m}', '')), x[0]))
                        poner(r, campo, None if v is None else v / 1000,
                              f'su curva no tiene el registro de {x[0]:%Y-%m-%d %H:%M}')
                        fila_inf[campo] = {'instante': f'{x[0]:%Y-%m-%d %H:%M}', 'mw': None if v is None else v / 1000}
                    informe['libres'].append(fila_inf)
                for r in filas_libres[len(ubicados):]:
                    rotular(r, None)
                    for campo in col:
                        poner(r, campo, None, f'fila sin usuario: las fuentes traen {len(ubicados)}')
        finally:
            shutil.rmtree(carpeta, ignore_errors=True)

        # --- Demandas incorporadas ---
        if filas_incorp:
            ruta = fuentes.get('cargas_nuevas')
            cargas: list[Any] = []
            falta = None
            if not ruta:
                falta = motivos_fuente.get('cargas_nuevas') or 'falta el libro de cargas nuevas del espacio'
            else:
                from ...aplicacion import cargas_pf
                try:
                    lectura = cargas_pf.leer_nuevas(ruta)
                    cargas = sorted(lectura.filas, key=lambda c: (c.alimentador, c.descripcion or c.sed, c.sed))
                    informe['avisos'] += [str(e) for e in lectura.errores]
                except Exception as exc:  # noqa: BLE001 - un libro que no se lee deja el bloque vacío con su motivo
                    falta = f'el libro de cargas nuevas no se lee ({exc})'
            if len(cargas) > len(filas_incorp):
                informe['avisos'].append(f'{len(cargas)} cargas nuevas y {len(filas_incorp)} filas en la plantilla: '
                                         f'{len(cargas) - len(filas_incorp)} no caben')
            for r, carga in zip(filas_incorp, cargas):
                lugar, barra, motivo = ubicar(carga.alimentador)
                rotular(r, {**lugar, 'nombre': carga.descripcion or carga.sed})
                poner(r, 'tension', lugar.get('tension'), motivo or 'sin la tensión de su alimentador')
                poner(r, 'maxima', carga.kw / 1000, '')
                curva = barras.curvas.get(barra['letra']) if barra else None
                pico = barras.maxima('letra', barra['letra']) if barra else None
                fila_inf = {'fila': r, 'sed': carga.sed, 'nombre': carga.descripcion or carga.sed,
                            'alimentador': carga.alimentador, 'kw': carga.kw, 'anio_ingreso': carga.anio_ingreso,
                            'tipo_solicitud': carga.tipo_solicitud, **lugar, 'motivo': motivo}
                factores = {'fphms': 'coinc_se', 'fcp': 'coinc_set', 'fs': 'coinc_sein'}
                ins = instantes(lugar, barra)
                for campo, de in factores.items():
                    x = ins.get(de)
                    v = _en(curva, x[0], barras.paso) if curva and pico and pico[1] and x else None
                    f = None if v is None else v / pico[1]
                    poner(r, campo, f, (motivo or sin_instante[de]) if x is None or not curva else
                          f'la curva de su barra no tiene el registro de {x[0]:%Y-%m-%d %H:%M}')
                    fila_inf[campo] = f
                fc = (sum(curva.values()) / len(curva) / pico[1]) if curva and pico and pico[1] else None
                poner(r, 'fc', fc, motivo or 'sin la curva de su barra en «Registros»')
                fila_inf['fc'] = fc
                informe['incorporadas'].append(fila_inf)
            for r in filas_incorp[len(cargas):]:
                rotular(r, None)
                for campo in col:
                    poner(r, campo, None, falta or f'fila sin carga nueva: el libro trae {len(cargas)}')
        entorno.setdefault('informes', {})['f113'] = informe
        motivos = {}
        for c, que in sin.items():
            lista = sorted(x for x in que if x)
            if lista:
                motivos[fp.letra(c)] = '; '.join(lista[:3]) + (f' (y {len(lista) - 3} más)' if len(lista) > 3 else '')
        return celdas, motivos
    return producir
