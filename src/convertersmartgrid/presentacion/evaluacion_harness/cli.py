"""CLI local: no ejecuta comandos, imports ni proveedores indicados por JSON."""
from __future__ import annotations

import argparse
import json
import sys
from copy import deepcopy
from pathlib import Path

from ...adaptadores.evaluacion_harness.adaptadores import desde_ordenes, importar_upstream
from ...dominio.evaluacion_harness.contratos import sellar, validar
from ...aplicacion.evaluacion_harness.ejecucion import ejecutar, validar_integridad
from ...adaptadores.evaluacion_harness.publicacion import leer_informe, leer_json, publicar


def _dato(ruta):
    dato = leer_json(Path(ruta))
    return leer_informe(Path(ruta)) if isinstance(dato, dict) and dato.get(
        'esquema') == 'csg-harness-publicacion-v1' else dato


def _replay_registrado(cfg: dict, proveedor, declaracion: Path, destino: Path) -> int:
    """El replay como etapa del coordinador (``crear_etapa``): ejecuta, publica el informe y lo registra.

    La etapa comprueba el vínculo sellado (familia, etapa, registro y activo íntegro) antes de llamar al proveedor y
    otra vez antes de registrar; así un informe medido contra una referencia que ya no es el activo no entra en el
    registro. Desde la consola no se activa nada (``activar=False``): sin revalidación de identidad, el candidato queda
    como diagnóstico con sus bloqueos, que es lo que la consola puede afirmar.
    """
    from ...adaptadores.evaluacion_harness.integracion import crear_etapa
    from ...aplicacion.model_registry import RegistroModelo

    vinculo = cfg.get('integracion')
    if not isinstance(vinculo, dict) or not isinstance(vinculo.get('registro_raiz'), str):
        raise ValueError('la configuración no declara su vínculo con el registro (integracion.registro_raiz)')
    dato = _dato(declaracion)
    if not isinstance(dato, dict):
        raise ValueError('la declaración del candidato tiene que ser un objeto JSON')
    campos = ('modelo', 'model_manifest', 'dataset_manifest', 'decision_dominio', 'smoke_reload', 'artifacts')
    faltan = [c for c in campos if c not in dato]
    if faltan:
        raise ValueError('a la declaración del candidato le falta ' + ', '.join(faltan))
    # Los artefactos se citan junto a la declaración: una ruta relativa no depende de dónde se lance la consola.
    manifiesto = {c: dato[c] for c in campos}
    manifiesto['artifacts'] = [declaracion.resolve().parent / str(p) for p in dato['artifacts']]
    etapa = crear_etapa(nombre=str(vinculo.get('etapa')), config=cfg, proveedor=proveedor, evaluadores=None,
                        registro=RegistroModelo(vinculo['registro_raiz']), declaracion=manifiesto,
                        informe_path=destino, uses_gpu=vinculo.get('uses_gpu'), modo='replay', activar=False)
    # El replay solo relee salidas guardadas: no toca la GPU, así que no pide su turno al coordinador.
    resultado = etapa.run()
    informe = leer_informe(destino)
    print(json.dumps({'salida': str(destino), 'modo': 'replay', 'estado': informe.get('estado'),
                      'registro': resultado.get('candidate_id'), 'harness_bloqueos': resultado.get('harness_bloqueos'),
                      'promocion_ejecutada': False}, ensure_ascii=False))
    return 0 if informe.get('estado') == 'COMPLETA' else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Harness integral local: diagnóstico y evidencia; no promueve modelos')
    sub = parser.add_subparsers(dest='orden', required=True)
    p = sub.add_parser('sellar')
    p.add_argument('--config', required=True)
    p.add_argument('--salida', required=True)
    p = sub.add_parser('replay')
    p.add_argument('--config', required=True)
    p.add_argument('--predicciones', required=True)
    p.add_argument('--salida', required=True)
    # La comparación de un candidato solo cuenta si queda en el registro de modelos con la referencia que se midió:
    # sin este paso el replay dejaba un informe suelto que nadie enlazaba con el activo (regresión del 2026-11-08,
    # «harness: referencia distinta del activo»). Se registra como diagnóstico; desde la consola nunca se activa.
    p.add_argument('--registrar', metavar='DECLARACION',
                   help='JSON con modelo, manifiestos, decisión de dominio, recarga y artefactos del candidato: '
                        'la campaña corre como etapa del coordinador y su resultado queda en el registro, sin activarlo')
    p = sub.add_parser('ordenes')
    p.add_argument('--entrada', required=True)
    p.add_argument('--salida', required=True)
    p = sub.add_parser('importar')
    p.add_argument('--entrada', required=True)
    p.add_argument('--herramienta', choices=['promptfoo', 'lm_evaluation_harness', 'ragas'], required=True)
    p.add_argument('--commit', required=True)
    p.add_argument('--lock', required=True)
    p.add_argument('--salida', required=True)
    p = sub.add_parser('verificar')
    p.add_argument('--informe', required=True)
    # 043:RF-25, RF-26: la tasa de éxito por tipo de orden y los fallos repetidos, desde las trazas del asistente.
    p = sub.add_parser('trazas', help='mide las trazas del asistente: éxito por tipo de orden y fallos repetidos')
    p.add_argument('--entrada', required=True, action='append',
                   help='carpeta de trazas de un espacio o raíz de los espacios de la web (repetible)')
    p.add_argument('--salida', required=True)
    p.add_argument('--episodios', help='JSONL de episodios para el aprendizaje continuo (050)')
    args = parser.parse_args(argv)
    try:
        if args.orden == 'trazas':
            from ...aplicacion.evaluacion_harness.trazas import leer_trazas, medir_trazas, publicar_episodios

            destino = Path(args.salida).resolve()
            lista = leer_trazas(args.entrada)
            digest = publicar(destino, medir_trazas(lista))
            n = publicar_episodios(lista, args.episodios) if args.episodios else None
            print(json.dumps({'salida': str(destino), 'sha256': digest, 'trazas': len(lista), 'episodios': n,
                              'promocion_ejecutada': False}, ensure_ascii=False))
            return 0
        if args.orden == 'verificar':
            r = leer_informe(Path(args.informe))
            if 'suites' in r and 'configuracion' in r:
                validar_integridad(r)
            elif 'modelos' in r and 'suites' in r:
                validar(r)
            print(json.dumps({'integridad': True, 'modo': r.get('modo'),
                              'verificacion_es_aceptacion': False}))
            return 0
        destino = Path(args.salida).resolve()
        entradas = [getattr(args, k, None) for k in ('config', 'predicciones', 'entrada', 'lock', 'registrar')]
        if any(destino == Path(p).resolve() for p in entradas if p):
            raise ValueError('la salida no puede sobrescribir una entrada')
        code = 0
        if args.orden == 'sellar':
            r = sellar(_dato(args.config))
        elif args.orden == 'ordenes':
            dato = _dato(args.entrada)
            r = desde_ordenes(dato['metricas'] if 'casos' not in dato and 'metricas' in dato else dato)
        elif args.orden == 'importar':
            r = importar_upstream(_dato(args.entrada), herramienta=args.herramienta,
                                 commit=args.commit, lock=_dato(args.lock))
        else:
            cfg, guardadas = _dato(args.config), _dato(args.predicciones)
            validar(cfg)
            filas = guardadas.get('casos') if isinstance(guardadas, dict) else guardadas
            if not isinstance(filas, list):
                raise ValueError('predicciones requiere lista de casos identificados')
            esperados = {(s['id'], c['record_id'], rol)
                         for s in cfg['suites'] for c in s['casos'] if c['particion'] == 'prueba'
                         for rol in cfg['modelos']}
            por_clave = {}
            por_entrada = {}
            from ...dominio.evaluacion_harness.contratos import huella
            for fila in filas:
                clave = (fila['suite_id'], fila['record_id'], fila['rol'])
                if clave in por_clave or clave not in esperados:
                    raise ValueError('caso duplicado o ajeno al conjunto sellado')
                por_clave[clave] = fila
            # El proveedor recibe solo entradas; el mapa de invocación conserva el id
            # en una cola por suite/modelo, sin usar el gold como clave de búsqueda.
            for suite in cfg['suites']:
                for rol, modelo in cfg['modelos'].items():
                    for caso in suite['casos']:
                        if caso['particion'] == 'prueba':
                            clave = (suite['id'], caso['record_id'], rol)
                            llave = (suite['id'], huella(modelo), huella(caso['entrada']))
                            por_entrada.setdefault(llave, []).append(clave)

            def proveedor(modelo, suite, entrada):
                llave = (suite['id'], huella(modelo), huella(entrada))
                clave = por_entrada[llave].pop(0)
                fila = por_clave.get(clave)
                if fila is None or fila.get('estado') != 'ok':
                    raise ValueError('salida guardada ausente o fallida')
                if fila.get('entrada_hash') != huella(entrada):
                    raise ValueError('entrada guardada distinta')
                salida = deepcopy(fila['salida'])
                salida['clase_evidencia'] = 'replay'
                return salida

            if args.registrar:
                return _replay_registrado(cfg, proveedor, Path(args.registrar), destino)
            r = ejecutar(cfg, proveedor, modo='replay')
            code = 0 if r['estado'] == 'COMPLETA' else 2
        digest = publicar(destino, r)
        print(json.dumps({'salida': str(destino), 'sha256': digest,
                          'modo': r.get('modo'), 'promocion_ejecutada': False}))
        return code
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(type(exc).__name__+': '+str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
