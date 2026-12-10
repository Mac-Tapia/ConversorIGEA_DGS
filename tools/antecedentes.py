"""Antecedentes vigentes de PIDE, VAD y VNR en un espacio de la web (spec 116; 072:RF-77 a RF-86).

El usuario, 2026-12-03: «el VAD existe actual, como el VNR; al trabajar uno nuevo se debe tomar como referencia los
cálculos y los archivos; y el PIDE también existe […] busca las obras». Esta herramienta registra los antecedentes de
la configuración local (``config/antecedentes.json``, fuera de git; ejemplo en ``config/antecedentes.example.json``),
los lista y comprueba su huella, lee la cartera de obras de un PIDE, reproduce un PIDE aprobado contra una propuesta
del conversor, compara un VAD o un VNR nuevo con las celdas del vigente y deja las obras de los PIDE como episodios
de los agentes. No abre DIgSILENT ni copia ningún expediente.

    python tools/antecedentes.py --espacio <carpeta> --registrar config/antecedentes.json [--dataset <manifest.jsonl>]
    python tools/antecedentes.py --espacio <carpeta> --listar
    python tools/antecedentes.py --cartera <libro.xlsx> [--hoja H] [--total-control N]
    python tools/antecedentes.py --espacio <carpeta> --reproducir <propuesta.json> [--salida <json>]
    python tools/antecedentes.py --espacio <carpeta> --comparar <cifras.json> --entregable vad|vnr \
        [--causas <causas.json>] --salida <libro.xlsx>
    (``--comparar`` también toma el ``formatos_vnr.xlsx`` o el ``resultado_vnr.json`` del estudio VNR, 116:RF-21)
    python tools/antecedentes.py --espacio <carpeta> --episodios <carpeta del almacén>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _imprimir(texto: str) -> None:
    sys.stdout.write(texto + '\n')
    sys.stdout.flush()


def _huellas_del_dataset(ruta: Path) -> dict[str, str]:
    """El sha256 de cada fichero del dataset PIDE ya construido (``pide_dataset``): no se rehace (plan 116)."""
    salida = {}
    for linea in ruta.read_text(encoding='utf-8').splitlines():
        if linea.strip():
            d = json.loads(linea)
            if d.get('sha256'):
                salida[d['sha256']] = str(d.get('relative_path') or '')
    return salida


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description='Antecedentes vigentes de PIDE, VAD y VNR (spec 116).')
    p.add_argument('--espacio', type=Path, help='carpeta del espacio de la web (o cualquiera, para pruebas)')
    p.add_argument('--registrar', type=Path, metavar='CONFIG', help='registra los antecedentes de la configuración')
    p.add_argument('--dataset', type=Path, metavar='MANIFEST', help='manifest.jsonl del dataset PIDE, para decir qué '
                   'antecedente está ya en él')
    p.add_argument('--listar', action='store_true', help='lista el catálogo con su vigencia y su huella')
    p.add_argument('--cartera', type=Path, metavar='LIBRO', help='lee la cartera de obras de un PIDE')
    p.add_argument('--hoja', default=None)
    p.add_argument('--total-control', type=float, default=None)
    p.add_argument('--reproducir', type=Path, metavar='PROPUESTA', help='JSON con las obras del conversor '
                   '(«obras»: codigo, alimentador, anio de calendario, alternativa)')
    p.add_argument('--comparar', type=Path, metavar='CIFRAS', help='JSON {clave: valor} del cálculo nuevo, o el formatos_vnr.xlsx o el '
                   'resultado_vnr.json del estudio VNR')
    p.add_argument('--entregable', choices=('pide', 'vad', 'vnr'))
    p.add_argument('--causas', type=Path, default=None, help='JSON {clave: causa} de las diferencias justificadas')
    p.add_argument('--episodios', type=Path, metavar='ALMACEN', help='carpeta del almacén de episodios de los agentes')
    p.add_argument('--expediente-pide', type=Path, nargs='+', metavar='RUTA', help='lee el expediente publicado de un '
                   'PIDE (carpetas, ZIP o ficheros): sus formatos F01 a F15, los modelos y la cartera, con su huella')
    p.add_argument('--periodo', default=None, help='periodo del expediente de --expediente-pide')
    p.add_argument('--salida', type=Path, default=None)
    a = p.parse_args(argv)

    from convertersmartgrid.aplicacion import antecedentes as ap
    from convertersmartgrid.dominio.antecedentes import AntecedenteError, reproducir_cartera

    try:
        if a.expediente_pide:
            # 116:RF-25, RF-26: qué trae el expediente publicado del PIDE vigente y qué falta, sin suponer nada.
            from convertersmartgrid.adaptadores.expediente_pide_publicado import ExpedienteError, leer_expediente

            try:
                r = leer_expediente(a.expediente_pide, periodo=a.periodo)
            except ExpedienteError as exc:
                _imprimir(f'error: {exc}')
                return 1
            leidos = sorted(k for k, f in r['formatos'].items() if f.get('estado') == 'leido')
            _imprimir(f"expediente{' ' + a.periodo if a.periodo else ''}: {r['miembros']} ficheros; formatos leídos: "
                      f"{', '.join(leidos) or 'ninguno'}; {len(r['modelos'])} modelos; huella {r['huella'][:16]}")
            for h in r['huecos']:
                _imprimir(f"hueco {h.get('formato') or ''}: {h.get('motivo') or h}")
            if a.salida:
                a.salida.write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
            return 0
        if a.cartera:
            r = ap.leer_cartera(a.cartera, hoja=a.hoja, total_control=a.total_control)
            familias: dict[str, int] = {}
            for o in r['obras']:
                familias[o.familia] = familias.get(o.familia, 0) + 1
            _imprimir(f"{a.cartera.name}: {len(r['obras'])} obras en {', '.join(r['hojas'])}; total {r['total']:,.2f}")
            _imprimir('familias: ' + ', '.join(f'{k} {v}' for k, v in sorted(familias.items())))
            for aviso in r['avisos']:
                _imprimir(f'aviso: {aviso}')
            return 0
        if a.espacio is None:
            p.error('falta --espacio')
        if a.registrar:
            hechos, avisos = ap.registrar_configuracion(a.espacio, a.registrar)
            en_dataset = _huellas_del_dataset(a.dataset) if a.dataset else {}
            for h in hechos:
                extra = f' · en el dataset PIDE: {en_dataset[h.sha256]}' if h.sha256 in en_dataset else ''
                _imprimir(f'registrado {h.entregable} {h.periodo} {h.rol} {h.sha256[:16]}{extra}')
            for aviso in avisos:
                _imprimir(f'aviso: {aviso}')
            return 0 if hechos or not avisos else 1
        if a.listar:
            for h in ap.listar(a.espacio):
                estado = 'vigente' if h.vigente else 'no vigente'
                problema = ap.verificar(h)
                _imprimir(f"{h.entregable}\t{h.periodo}\t{h.rol}\t{estado}\t{h.empresa}\t{h.sha256[:16]}\t"
                          f"{Path(h.ruta).name}" + (f'\t¡{problema}!' if problema else ''))
            return 0
        if a.reproducir:
            obras, avisos = ap.obras_vinculantes(a.espacio)
            if not obras:
                _imprimir('; '.join(avisos) or 'sin obras del PIDE aprobado')
                return 1
            propuesta = json.loads(a.reproducir.read_text(encoding='utf-8'))
            r = reproducir_cartera(propuesta.get('obras') or [], obras)
            _imprimir(json.dumps(r['resumen'], ensure_ascii=False) + f" · sin causa: {r['sin_causa']}")
            if a.salida:
                a.salida.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding='utf-8')
            return 0
        if a.comparar:
            if not a.entregable:
                p.error('--comparar pide --entregable')
            # 116:RF-21: el libro de formatos del VNR del conversor, su resultado JSON o las cifras {clave: valor}.
            causas = {}
            if a.comparar.suffix.lower() in ('.xlsx', '.xlsm'):
                nuevo = ap.cifras_del_libro_vnr(a.comparar)
            else:
                datos = json.loads(a.comparar.read_text(encoding='utf-8'))
                nuevo = ap.cifras_del_resultado(datos)
                if a.entregable == 'vad':      # 116:RF-24: la causa de lo que la empresa no da entero, del propio cálculo
                    causas = ap.causas_de_vad(datos)
            causas |= json.loads(a.causas.read_text(encoding='utf-8')) if a.causas else {}
            c = ap.comparar_con_vigente(a.espacio, a.entregable, nuevo, causas=causas)
            if a.salida:
                from convertersmartgrid.adaptadores.antecedentes import escribir_comparacion

                escribir_comparacion(c, a.salida, titulo=f'{a.entregable.upper()} nuevo frente al vigente')
            _imprimir(json.dumps(c['resumen'], ensure_ascii=False) + f" · reproduce: {'sí' if c['reproduce'] else 'no'}")
            return 0
        if a.episodios:
            from convertersmartgrid.adaptadores.antecedentes import episodios_de_cartera, guardar_episodios
            from convertersmartgrid.adaptadores.coordinacion_agentes import AlmacenEpisodios

            almacen = AlmacenEpisodios(a.episodios)
            for h in ap.listar(a.espacio, 'pide'):
                problema = ap.verificar(h)
                if problema:
                    _imprimir(f'aviso: {problema}')
                    continue
                obras = ap.leer_cartera(Path(h.ruta), hoja=h.hoja or None, alternativa=h.alternativa)['obras']
                r = guardar_episodios(almacen, episodios_de_cartera(h, obras))
                _imprimir(f"PIDE {h.periodo} ({h.rol}): {r['guardados']} episodios nuevos, {r['repetidos']} ya estaban")
            return 0
    except (AntecedenteError, OSError, ValueError) as exc:
        _imprimir(f'error: {exc}')
        return 1
    p.print_help()
    return 1


if __name__ == '__main__':
    sys.exit(main())
