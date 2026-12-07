#!/usr/bin/env python
"""Mueve los datos de la disposición de antes a la raíz de datos por tipos (065:RF-30).

De dónde y a dónde lo dice ``runtime_paths`` (``plan_de_migracion``): ``output/web`` del checkout y la carpeta de datos
de la ejecución (``<runtime>/data/web`` y ``<runtime>/data/corpus_llm``) pasan a ``datasets/``, ``bases_de_datos/``,
``rag/``, ``modelos/``, ``espacios/``, ``registros/`` y ``tmp/`` de la raíz de datos (``CSG_DATOS``).

Solo renombra dentro del mismo disco: nunca copia, nunca borra (tampoco ``colab/traidos``) y nunca sobrescribe; lo que
ya tiene destino se fusiona carpeta a carpeta y un fichero que existe en los dos lados se queda donde está, anotado como
conflicto. Repetirla no cambia nada más. Con ``--simular`` (por defecto) solo dice qué haría; con ``--aplicar`` mueve y
deja el informe en ``registros/migracion_datos/``. Con la web en marcha no aplica: párela antes. Al aplicar, la raíz
queda con la compresión de NTFS (065:RF-35): lo que ya tiene y lo que se escriba después ocupan la mitad o menos.

Uso:
    python tools/migrar_datos_por_tipo.py --simular
    python tools/migrar_datos_por_tipo.py --aplicar [--programa D:/ruta/del/checkout] [--informe informe.json]

Códigos de salida: 0 sin pendientes; 1 error de uso, web en marcha o raíz no válida; 2 quedaron conflictos o piezas en
otro disco; 3 los candidatos de ``colab/traidos`` no cuadran después de mover.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import socket
import sys

REPO = Path(__file__).resolve().parents[1]
if str(REPO / 'src') not in sys.path:
    sys.path.insert(0, str(REPO / 'src'))

#: Lo que no se borra nunca: los candidatos traídos de Colab (15 GiB el 2026-12-06; 113).
PROTEGIDA = ('colab', 'traidos')


def _mismo_disco(origen: Path, destino: Path) -> bool:
    """Renombrar solo vale en el mismo volumen; el destino puede no existir todavía."""
    def dispositivo(ruta: Path) -> int | None:
        for candidata in (ruta, *ruta.parents):
            try:
                return os.stat(candidata).st_dev
            except OSError:
                continue
        return None
    a, b = dispositivo(origen), dispositivo(destino)
    return a is not None and a == b


def _ficheros_protegidos(raiz: Path) -> int:
    """Cuántos ficheros hay bajo cada ``colab/traidos`` de ``raiz`` (o ``raiz`` misma si es una de ellas)."""
    if not raiz.exists():
        return 0
    if raiz.is_file():
        return 1 if PROTEGIDA[1] in raiz.parts else 0
    total = 0
    for base, _dirs, ficheros in os.walk(raiz):
        partes = Path(base).parts
        if any(partes[i:i + 2] == PROTEGIDA for i in range(len(partes) - 1)):
            total += len(ficheros)
    return total


def _visto(destino: Path, ocupados: dict[Path, Path]) -> Path | None:
    """Lo que habrá en ``destino``: él mismo si existe o, al simular, lo que un movimiento anterior llevaría allí."""
    if destino.exists():
        return destino
    for antecesor in (destino, *destino.parents):
        if antecesor in ocupados:
            llevado = ocupados[antecesor] / destino.relative_to(antecesor)
            return llevado if llevado.exists() else None
    return None


def _mover(origen: Path, destino: Path, aplicar: bool, filas: list[dict], pieza: dict,
           ocupados: dict[Path, Path]) -> None:
    """Renombra ``origen`` a ``destino``; si el destino existe, fusiona sin sobrescribir.

    Al simular no se mueve nada, así que lo que ocuparía cada destino se lleva en ``ocupados``: dos registros de
    vínculos (el de ``output/web`` y el de ``data/web``) dan un conflicto también en la simulación."""
    base = {'componente': pieza['componente'], 'pieza': pieza['pieza'], 'origen': str(origen), 'destino': str(destino)}
    if not origen.exists():
        filas.append({**base, 'estado': 'ausente', 'motivo': 'ya no está en el origen: migrado antes'})
        return
    if origen.is_symlink() or origen.is_junction():
        filas.append({**base, 'estado': 'conflicto', 'motivo': 'enlace: no se sigue ni se mueve'})
        return
    existente = _visto(destino, ocupados)
    if existente is not None:
        if origen.is_dir() and existente.is_dir() and not existente.is_symlink():
            for hijo in sorted(origen.iterdir()):
                _mover(hijo, destino / hijo.name, aplicar, filas, pieza, ocupados)
            return
        filas.append({**base, 'estado': 'conflicto', 'motivo': 'el destino ya existe: no se sobrescribe'})
        return
    if not _mismo_disco(origen, destino):
        filas.append({**base, 'estado': 'otro_disco', 'motivo': 'otro volumen: no se copia, mueva la raíz al mismo disco'})
        return
    if aplicar:
        destino.parent.mkdir(parents=True, exist_ok=True)
        os.rename(origen, destino)
    else:
        ocupados[destino] = origen
    filas.append({**base, 'estado': 'movido' if aplicar else 'se_moveria', 'motivo': ''})


def _web_en_marcha(puerto: int) -> bool:
    try:
        with socket.create_connection(('127.0.0.1', puerto), timeout=0.5):
            return True
    except OSError:
        return False


#: Atributo de Windows de un fichero o carpeta comprimidos por NTFS.
ATRIBUTO_COMPRIMIDO = 0x800


def comprimir_raiz(raiz: Path) -> dict:
    """065:RF-35: marca la raíz de datos como comprimida en NTFS, con lo que ya tiene y lo que se escriba después.

    El 2026-12-06 la raíz de este equipo tenía 20,9 GB, el 70 % en JSON, que comprime a un 6–12 %; con la compresión
    del sistema de ficheros, 22,4 GB pasaron a ocupar 11,2 sin cambiar ningún lector ni escritor. Fuera de Windows no
    hace nada y lo dice."""
    import subprocess

    if os.name != 'nt':
        return {'aplicada': False, 'motivo': 'la compresión de la carpeta es de NTFS: fuera de Windows no se toca'}
    raiz.mkdir(parents=True, exist_ok=True)
    proceso = subprocess.run(['compact.exe', '/c', f'/s:{raiz}', '/i', '/q'], capture_output=True, text=True,
                             encoding='oem', errors='replace', check=False)
    comprimida = bool(getattr(os.stat(raiz), 'st_file_attributes', 0) & ATRIBUTO_COMPRIMIDO)
    return {'aplicada': comprimida, 'codigo': proceso.returncode,
            'salida': (proceso.stdout or '').strip().splitlines()[-3:],
            'motivo': '' if comprimida else 'el volumen no admite compresión NTFS'}


#: 065:RF-36: los registros con estado que guardan rutas absolutas y la web vuelve a leer: lo preparado para Colab
#: (``origen``, para examinar lo traído y avisar de reentrenar) y los libros de demanda vigilados de cada espacio. Los
#: manifiestos del registro de modelos y las custodias del corpus no: su huella es su contenido.
REGISTROS_CON_RUTAS = ('modelos/colab/preparados.json', 'espacios/*/demanda/libros_nuevos.json')


def _traslados(raiz: Path, filas: list[dict]) -> list[tuple[str, str]]:
    """Cada origen → destino movido, de los informes anteriores (por orden) y de esta corrida, en forma normalizada."""
    pares: list[tuple[str, str]] = []
    for informe in sorted((raiz / 'registros' / 'migracion_datos').glob('migracion_*.json')):
        try:
            anteriores = json.loads(informe.read_text(encoding='utf-8')).get('movimientos') or []
        except (OSError, ValueError, AttributeError):
            continue
        pares += [(m['origen'], m['destino']) for m in anteriores if m.get('estado') == 'movido']
    pares += [(m['origen'], m['destino']) for m in filas if m.get('estado') == 'movido']
    return [(os.path.normcase(os.path.normpath(a)), os.path.normpath(b)) for a, b in pares]


def _reubicar(valor, traslados: list[tuple[str, str]]):
    if isinstance(valor, dict):
        return {k: _reubicar(v, traslados) for k, v in valor.items()}
    if isinstance(valor, list):
        return [_reubicar(v, traslados) for v in valor]
    if isinstance(valor, str) and len(valor) > 3 and (valor[1:3] in (':\\', ':/') or valor.startswith(('/', '\\\\'))):
        ruta = os.path.normpath(valor)
        for origen, destino in traslados:            # en orden: una pieza movida dos veces sigue su cadena
            clave = os.path.normcase(ruta)
            if clave == origen or clave.startswith(origen + os.sep):
                ruta = destino + ruta[len(origen):]
        return ruta if os.path.normcase(ruta) != os.path.normcase(os.path.normpath(valor)) else valor
    return valor


def reubicar_punteros(raiz: Path, filas: list[dict], *, aplicar: bool) -> list[str]:
    """065:RF-36: rehace las rutas absolutas de ``REGISTROS_CON_RUTAS`` que apuntan a una pieza movida.

    El 2026-12-06, tras mudar los datos, ``preparados.json`` seguía apuntando a ``<runtime>/data/web/<espacio>/runs/…``:
    los candidatos traídos de Colab habrían vuelto «sin dato local». Devuelve los registros que cambian."""
    traslados = _traslados(raiz, filas)
    if not traslados:
        return []
    cambiados = []
    for patron in REGISTROS_CON_RUTAS:
        for registro in sorted(raiz.glob(patron)):
            try:
                dato = json.loads(registro.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            nuevo = _reubicar(dato, traslados)
            if nuevo != dato:
                cambiados.append(str(registro))
                if aplicar:
                    temporal = registro.with_name(registro.name + '.reubicando')
                    temporal.write_text(json.dumps(nuevo, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
                    os.replace(temporal, registro)
    return cambiados


def migrar(*, aplicar: bool, programa: Path | None = None) -> dict:
    """065:RF-30: mueve (o simula) lo de ``plan_de_migracion`` y devuelve el informe; nunca borra ni sobrescribe."""
    from convertersmartgrid.dominio.runtime_paths import plan_de_migracion, raiz_datos

    plan = plan_de_migracion(programa)
    # Los candidatos de Colab se cuentan en los orígenes y en los destinos, antes y después: mover no cambia el total.
    lados = {Path(p[lado]) for p in plan for lado in ('origen', 'destino')}
    protegidos_antes = sum(_ficheros_protegidos(r) for r in lados)
    filas: list[dict] = []
    ocupados: dict[Path, Path] = {}
    for pieza in plan:
        _mover(Path(pieza['origen']), Path(pieza['destino']), aplicar, filas, pieza, ocupados)
    protegidos_despues = sum(_ficheros_protegidos(r) for r in lados)
    resumen: dict[str, int] = {}
    for fila in filas:
        resumen[fila['estado']] = resumen.get(fila['estado'], 0) + 1
    raiz = raiz_datos(programa)
    return {'fecha': datetime.now().astimezone().isoformat(timespec='seconds'), 'simulacion': not aplicar,
            'programa': str(programa) if programa else None, 'raiz_datos': str(raiz),
            'resumen': resumen, 'colab_traidos': {'antes': protegidos_antes, 'despues': protegidos_despues},
            # 065:RF-35: al aplicar, la raíz queda comprimida; al simular no se toca.
            'compresion': comprimir_raiz(raiz) if aplicar else None,
            # 065:RF-36: los registros con estado que apuntaban a una pieza movida (al simular, los que cambiarían).
            'punteros_reubicados': reubicar_punteros(raiz, filas, aplicar=aplicar),
            'movimientos': filas}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    modo = p.add_mutually_exclusive_group()
    modo.add_argument('--simular', action='store_true', help='solo dice qué movería (por defecto)')
    modo.add_argument('--aplicar', action='store_true', help='mueve de verdad, por renombrado en el mismo disco')
    p.add_argument('--programa', type=Path, help='el checkout o la instalación cuyos datos se migran (por defecto, este)')
    p.add_argument('--informe', type=Path, help='dónde dejar el informe (por defecto, registros/migracion_datos/)')
    p.add_argument('--puerto', type=int, default=8765, help='puerto de la web, que debe estar parada para aplicar')
    args = p.parse_args(argv)
    if args.aplicar and _web_en_marcha(args.puerto):
        print(f'La web escucha en el puerto {args.puerto}: párela antes de migrar (los datos estarían abiertos).',
              file=sys.stderr)
        return 1
    try:
        informe = migrar(aplicar=args.aplicar, programa=args.programa)
    except (OSError, ValueError) as exc:
        print(f'No se pudo migrar: {exc}', file=sys.stderr)
        return 1
    texto = json.dumps(informe, ensure_ascii=False, indent=2)
    destino = args.informe
    if destino is None and args.aplicar:
        from convertersmartgrid.dominio.runtime_paths import ruta_datos

        destino = ruta_datos('registros', 'migracion_datos', f'migracion_{datetime.now():%Y%m%dT%H%M%S}.json',
                             programa=args.programa)
    if destino is not None:
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(texto + '\n', encoding='utf-8')
    print(texto)
    if informe['colab_traidos']['antes'] != informe['colab_traidos']['despues']:
        return 3
    pendientes = informe['resumen'].get('conflicto', 0) + informe['resumen'].get('otro_disco', 0)
    return 2 if pendientes else 0


if __name__ == '__main__':
    raise SystemExit(main())
