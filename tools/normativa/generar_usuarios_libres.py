"""Los rangos de máxima demanda del Usuario Libre (art. 3 del Reglamento de Usuarios Libres de Electricidad, DS
022-2009-EM) en el registro normativo, para la definición 3.31 de la Norma Tarifas (107:RF-160).

Por qué: la 3.31 define al Usuario Libre por el DS 022-2009-EM, y hasta el 2026-12-08 su copia oficial no estaba en la
carpeta de fuentes, así que un usuario declarado libre en el perfil no se comprobaba. El usuario autorizó descargar la
versión de Osinergmin actualizada al 28-09-2015 (con su SHA256SUMS.txt y su ORIGEN.txt).

- Comprueba el PDF contra el SHA256SUMS.txt de su carpeta (``fuentes.comprobar_carpeta``) antes de leerlo.
- La cita literal del art. 3 y la del art. 4 del decreto (vigencia) se leen con pdftotext página a página: nada se
  teclea. Los umbrales (200 y 2 500 kW) se comprueban en la cita antes de escribirlos.
- Escribe ``config/normativa/ds_022_2009_em.json`` (esquema registro_normativo_v1), sin rutas de la máquina.

Uso: python -I -X utf8 tools/normativa/generar_usuarios_libres.py --fuentes <carpeta de fuentes> --destino <repo>
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fuentes import argumentos_de_generador, comprobar_carpeta, sha256, sin_rutas  # noqa: E402

CARPETA = Path('DS_022_2009_EM')
PDF = 'DS_022_2009_EM_actualizado_20150928.pdf'
URL = ('https://www.osinergmin.gob.pe/seccion/centro_documental/PlantillaMarcoLegalBusqueda/Decreto%20Supremo%20N%C2%B0'
       '%20022-2009-EM%20-%20Reglamento%20de%20Usuarios%20Libres%20de%20Electricidad.pdf')
CLAVE = 'pit.usuarios_libres.rango_kw'
DESTINO = Path('config/normativa/ds_022_2009_em.json')


def pagina(pdf: Path, n: int) -> str:
    return subprocess.run(['pdftotext', '-f', str(n), '-l', str(n), '-enc', 'UTF-8', str(pdf), '-'],
                          capture_output=True, text=True, encoding='utf-8', errors='replace', check=True).stdout


def entre(texto: str, desde: str, hasta: str) -> str:
    """El tramo de ``texto`` de ``desde`` (incluido) a ``hasta`` (excluido), con los espacios del PDF reducidos."""
    plano = ' '.join(texto.split())
    i = plano.find(desde)
    j = plano.find(hasta, i + 1)
    if i < 0 or j < 0:
        raise SystemExit(f'no se encuentra «{desde}» … «{hasta}» en el texto del PDF: ¿cambió la copia?')
    return plano[i:j].strip()


def main() -> int:
    a = argumentos_de_generador(__doc__.splitlines()[0])
    carpeta = Path(a.fuentes) / CARPETA
    comprobar_carpeta(carpeta, '*.pdf')
    pdf = carpeta / PDF
    art3 = entre(pagina(pdf, 6), 'Artículo 3.- Rango de Máxima Demanda', 'Artículo 4.- Requisitos')
    vigencia = entre(pagina(pdf, 3), 'Artículo 4.- Refrendo y vigencia', 'Dado en la Casa de Gobierno')
    publicacion = entre(pagina(pdf, 1), 'Publicación:', 'DECRETO SUPREMO')
    for trozo in ('igual o menor a 200 kW', 'mayor de 200 kW, hasta 2500 kW', 'mayor a 2 500 kW'):
        if trozo not in art3:
            raise SystemExit(f'el art. 3 leído no dice «{trozo}»: no se escriben los umbrales')
    if publicacion != 'Publicación: 16/04/2009' or 'a partir del día siguiente de su publicación' not in vigencia:
        raise SystemExit(f'la publicación o la vigencia no son las esperadas: {publicacion!r}; {vigencia!r}')
    nota = ('Generado por tools/normativa/generar_usuarios_libres.py desde la versión de Osinergmin actualizada al '
            '28-09-2015 (Gerencia Legal, fuente SPIJ), descargada con permiso del usuario el 2026-12-08. VIGENCIA: '
            f'«{vigencia}» (pdf 3); publicado el 16-04-2009 (pdf 1, «{publicacion}»), rige desde el 17-04-2009.')
    registro = {'esquema': 'registro_normativo_v1', 'nota': nota, 'normas': [{
        'acto': 'DS 022-2009-EM',
        'titulo': 'Reglamento de Usuarios Libres de Electricidad (art. 3: rango de máxima demanda)',
        'estado_juridico': 'vigente_comprobada', 'url': URL, 'fecha_consulta': '2026-12-08',
        'sha256': sha256(pdf), 'fichero_local': str(pdf), 'version': 'texto actualizado al 28-09-2015 (Osinergmin)',
        'fecha_publicacion': '2009-04-16', 'vigencia_desde': '2009-04-17', 'nota': nota,
        'reglas': [{
            'clave': CLAVE,
            'valor': {'regulado_hasta_kw': 200, 'eleccion_mayor_que_kw': 200, 'eleccion_hasta_kw': 2500,
                      'libre_mayor_que_kw': 2500},
            'unidad': 'kW de máxima demanda anual',
            'articulo_o_anexo': 'art. 3 (Rango de Máxima Demanda)',
            'pagina': 'pdf 6',
            'cita_literal': art3,
            'interpretacion': ('La 3.31 de la Norma Tarifas define al Usuario Libre por este Reglamento: hasta 200 kW '
                               'es Usuario Regulado (3.1) y no puede declararse libre; de más de 200 a 2 500 kW elige '
                               'su condición (3.2); de más de 2 500 kW es Usuario Libre (3.3).'),
            'pendientes': [{'id': 'ds_022_2009_posteriores', 'responsable': 'cob3-pit-b', 'fecha': '2026-12-08',
                            'descripcion': 'Comprobar en el SPIJ que ninguna norma posterior al 28-09-2015 cambió el '
                                           'art. 3 del Reglamento de Usuarios Libres.'}]}]}]}
    salida = sin_rutas(registro, a.fuentes)
    ruta = Path(a.destino) / DESTINO
    ruta.write_text(json.dumps(salida, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print(f'{ruta}: {CLAVE} con la cita del art. 3 ({len(art3)} caracteres)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
