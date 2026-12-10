#!/usr/bin/env python
"""Mide al director de los agentes con el LLM local real (114 T55, RF-121).

    python tools/medir_director.py [--modelo NOMBRE] [--sin-rag] [--output-json INFORME.json]

Recorre el lote de ``director_agentes.estados_de_medida`` (cada punto del flujo en cada modo, con nombres sintéticos)
con el Ollama local del asistente (``cliente_configurado`` o ``--modelo``) y, salvo ``--sin-rag``, con el índice del
asistente y su abstención como RAG de normas. Dice cuántos planes fueron válidos a la primera, tras corregir y por la
secuencia, cuántas obras se rechazaron y la tasa de tareas válidas, que es el criterio de cierre de la T55 (≥ 99 %).
Nada sale del equipo: Ollama escucha en el bucle local.

Códigos de salida: 0 la tasa de tareas válidas llega al 99 %; 1 error de uso, Ollama sin responder o un LLM que no
respondió a ningún estado (la medida no vale); 2 no llega.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / 'src') not in sys.path:
    sys.path.insert(0, str(_REPO / 'src'))

#: El criterio de cierre de la T55.
TASA_MINIMA = 0.99


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--modelo', help='el modelo de Ollama; sin él, el configurado para el asistente')
    p.add_argument('--sin-rag', action='store_true', help='sin los trozos de normas del índice del asistente')
    p.add_argument('--output-json', type=Path, help='dónde escribir la medida')
    a = p.parse_args(argv)

    from convertersmartgrid.aplicacion import director_agentes as da
    from convertersmartgrid.aplicacion.asistente.ollama import ClienteOllama, cliente_configurado

    cliente = (ClienteOllama(modelo=a.modelo, tiempo_max_s=180.0, pensar=False) if a.modelo
               else cliente_configurado(tiempo_max_s=180.0))
    if cliente.modelos() is None:
        print('ERROR: Ollama no responde en el bucle local.', flush=True)
        return 1
    rag = None
    if not a.sin_rag:
        from convertersmartgrid.aplicacion.asistente import indice, reranker

        servir = reranker.servicio()
        ind = indice.cargar_o_construir(_REPO, servir['corpus'])
        rag = da.rag_de(lambda consulta: indice.recuperar(ind, consulta, repo=_REPO, abstencion=servir['abstencion']))
    estados = da.estados_de_medida()
    print(f'Director con {cliente.modelo}{"" if a.sin_rag else " y el RAG del asistente"}: {len(estados)} estados.',
          flush=True)
    inicio = time.monotonic()
    detalle: list[dict] = []
    medida = da.medir_planes(da.Director(da.llm_ollama(cliente), rag=rag), estados, detalle=detalle)
    medida.update(modelo=cliente.modelo, rag=not a.sin_rag, segundos=round(time.monotonic() - inicio, 1),
                  huella_reglas=da.reglas_conversor.huella(), tasa_minima=TASA_MINIMA, detalle=detalle)
    for clave in ('validos_a_la_primera', 'validos_tras_corregir', 'por_la_secuencia', 'obras_rechazadas',
                  'llm_sin_respuesta', 'tasa_valida', 'tasa_tareas_validas'):
        print(f'  {clave}: {medida[clave]}', flush=True)
    if a.output_json:
        # El informe es la evidencia de la T55: se escribe entero o no se escribe (001:RF-5).
        from convertersmartgrid.dominio.util import publicar_duradero

        publicar_duradero(a.output_json, json.dumps(medida, ensure_ascii=False, indent=2))
        print(f'Informe: {a.output_json}', flush=True)
    if medida['llm_sin_respuesta'] == medida['total']:
        # Sin una sola respuesta del modelo la tasa sale de la secuencia y no mide al LLM (09-12: Ollama sin memoria
        # para cargar qwen3:8b mientras corrían la puerta y las pruebas).
        print('ERROR: el LLM no respondió a ningún estado; la medida no vale. Libere memoria y repítala.', flush=True)
        return 1
    return 0 if medida['tasa_tareas_validas'] >= TASA_MINIMA else 2


if __name__ == '__main__':
    raise SystemExit(main())
