"""Escribe los libros que unen los PIT históricos: observaciones, clientes y alternativas (107:RF-256, RF-261, RF-265).

Una sola forma para los tres: aviso en la primera fila, títulos en la segunda, filtro, paneles fijos y anchos dados.
"""
from __future__ import annotations

import io
import re
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

__all__ = ['escribir_hojas']

_ILEGAL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')


def escribir_hojas(destino: str | Path, hojas: Iterable[tuple[str, str, Sequence[str], Sequence[Sequence[Any]],
                                                              Sequence[float]]], fijas: int = 1) -> None:
    """Cada hoja: ``(nombre, aviso, títulos, filas, anchos)``. Los decimales salen con tres cifras; lo vacío, vacío."""
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from ...dominio.util import publicar_duradero

    wb = Workbook(write_only=True)
    negrita, fondo = Font(bold=True, color='FFFFFF'), PatternFill('solid', fgColor='1F3864')
    ajuste, gris = Alignment(wrap_text=True, vertical='top'), Font(italic=True, color='555555')
    for nombre, aviso, titulos, filas, anchos in hojas:
        ws = wb.create_sheet(nombre[:31])
        for c, w in enumerate(anchos, 1):
            ws.column_dimensions[get_column_letter(c)].width = w
        ws.freeze_panes = f'{get_column_letter(fijas + 1)}3'
        ws.auto_filter.ref = f'A2:{get_column_letter(len(titulos))}{max(3, len(filas) + 2)}'

        def celda(v: Any, ws: Any = ws, **estilo: Any) -> Any:
            c = WriteOnlyCell(ws, value=_ILEGAL.sub(' ', v)[:32000] if isinstance(v, str) else v)
            if isinstance(v, str) and v[:1] in '=+-@':
                c.data_type = 's'                   # un texto de un PDF que empieza por «=» no es una fórmula
            for k, x in estilo.items():
                setattr(c, k, x)
            return c
        ws.append([celda(aviso, font=gris)])
        ws.append([celda(t, font=negrita, fill=fondo, alignment=ajuste) for t in titulos])
        for fila in filas:
            ws.append([None if v is None or v == '' else celda(v, number_format='0.000') if isinstance(v, float)
                       else celda(v, alignment=ajuste) if isinstance(v, str) and len(v) > 60 else celda(v) for v in fila])
    memoria = io.BytesIO()
    wb.save(memoria)
    publicar_duradero(Path(destino), memoria.getvalue())
