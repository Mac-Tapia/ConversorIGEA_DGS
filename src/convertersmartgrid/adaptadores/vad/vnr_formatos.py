"""Los formatos del Anexo 5 de la Guía del VNR (RCD 232-2017-OS/CD) en un libro Excel: una hoja por formato con sus
filas, su cantidad, su costo (subtotal / cantidad) y su subtotal en miles, y las notas (1) y (2) del formato
(spec 108, RF-24). Los totales van como fórmulas; una fila con huecos lleva la lista de partidas sin costo."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

from ...aplicacion.vad.vnr_guia import AltasBajas, Formato, ItemMetrado


#: 108:RF-158: la hoja del libro con las partidas sin costo en el SICODI vigente.
HOJA_SIN_COSTO = 'Sin costo SICODI'


def escribir_formatos(formatos: Iterable[Formato], ruta: Path | str, *, notas: Iterable[str] = (),
                      sin_costo_sicodi: Iterable[dict] = ()) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    ruta = Path(ruta)
    libro = Workbook()
    libro.remove(libro.active)
    for f in formatos:
        h = libro.create_sheet(f.hoja[:31])  # 108:RF-85: «B1 2», «C1 SE01»; Excel corta los nombres en 31
        h.append([f'Formato {f.codigo}', f.titulo])
        h.append(['Ámbito', f.ambito or '—', 'Moneda de los costos', f.moneda or 'la de la fuente de costos'])
        for rotulo, valor in f.cabecera:  # 108:RF-102: la cabecera del Anexo 5; lo que no trae el expediente, vacío
            h.append([rotulo, valor or None])
        h.append([])
        h.append(['Grupo', 'Ítem', 'Descripción', 'Unidad', 'Cantidad (1)', 'Costo (2)', 'Subtotal (miles)',
                  'Partidas sin costo'])
        for c in h[h.max_row]:
            c.font = Font(bold=True)
        primera = h.max_row + 1
        for fila in f.filas:
            h.append([fila.grupo, fila.item, fila.descripcion, fila.unidad, fila.cantidad, fila.costo_unitario,
                      fila.subtotal_miles, '; '.join(fila.huecos)])
        ultima = h.max_row
        h.append(['', '', 'Total', '', '', '', f'=SUM(G{primera}:G{ultima})' if f.total_miles is not None else None,
                  'sin total: hay partidas sin costo' if f.total_miles is None else ''])
        if f.sin_fila:
            h.append(['', '', 'Códigos sin fila en el formato', '', '', '', '', ', '.join(f.sin_fila)])
        h.append([])
        for n in notas:
            h.append([n])
    sin_costo = list(sin_costo_sicodi)
    if sin_costo:
        # 108:RF-158: medidas y sin valor, con la clave con que el operador carga su costo sustentado (108:RF-159).
        h = libro.create_sheet(HOJA_SIN_COSTO)
        h.append(['Código VNR', 'Tensión', 'Secundario', 'Sector típico', 'Cantidad', 'Costo de la empresa',
                  'Sustento (art. 16.3)', 'Motivo', 'Origen'])
        for c in h[h.max_row]:
            c.font = Font(bold=True)
        for f in sin_costo:
            h.append([f['codigo'], f['tension'], f['secundario'], f['sector'], f['cantidad'], None, None, f['motivo'],
                      f.get('origen') or ''])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    libro.save(ruta)
    return ruta


def escribir_altas_bajas(ab: AltasBajas, anteriores: Mapping[str, ItemMetrado], actuales: Mapping[str, ItemMetrado],
                         ruta: Path | str) -> Path:
    """108:RF-65: el libro de las altas y bajas del año (art. 18): cada instalación con su tipo, su partida y su cantidad,
    y el VNR de las altas, de las bajas y su efecto; sin total si queda una partida sin costo."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    ruta = Path(ruta)
    libro = Workbook()
    h = libro.active
    h.title = 'Altas y bajas'
    h.append(['Altas y bajas del año (RCD 232-2017-OS/CD, art. 18)'])
    for rotulo, r in (('VNR de las altas', ab.vnr_altas), ('VNR de las bajas', ab.vnr_bajas),
                      ('VNR de las modificadas, antes', ab.vnr_modificadas_antes),
                      ('VNR de las modificadas, después', ab.vnr_modificadas_despues)):
        h.append([rotulo, r.total if r.total is not None else 'sin total: hay partidas sin costo'])
    h.append(['Efecto en el VNR', ab.efecto if ab.efecto is not None else 'sin total: hay partidas sin costo'])
    h.append([])
    h.append(['Tipo', 'Instalación', 'Código VNR', 'Cantidad', 'Tensión', 'Secundario'])
    for c in h[h.max_row]:
        c.font = Font(bold=True)
    for tipo, ids, fuente in (('alta', ab.altas, actuales), ('baja', ab.bajas, anteriores),
                              ('modificada', ab.modificadas, actuales)):
        for i in ids:
            it = fuente[i]
            h.append([tipo, i, it.codigo, it.cantidad, it.tension, it.secundario])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    libro.save(ruta)
    return ruta
