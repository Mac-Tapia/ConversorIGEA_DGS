import { useEffect, useMemo, useState } from 'react';
import { Background, Controls, Handle, MiniMap, Position, ReactFlow } from '@xyflow/react';
import type { Edge, Node, NodeProps } from '@xyflow/react';

import type { CapasPlano, VistaPlano } from '../../api/plano';
import { disponer } from './disposicionElk';
import { bandasPorCodigo } from './logicaUnifilar';
import {
  claveDisposicion, elementosUnifilar, estadoFlujo, fasesDeBarras, grafoElk, motivoVistaSimple, posicionesDe,
  textoPorFase, valoresPorFase,
} from './logicaUnifilarFlujo';
import type { Fases, NodoUnifilar } from './logicaUnifilarFlujo';
import { TEXTOS } from './textosPlano';
import { UnifilarRed } from './UnifilarRed';

/**
 * 111:RF-35 a RF-38: el unifilar con React Flow y la disposición de ELK, en lugar de los grids de DIgSILENT. Cada barra
 * es un nodo, cada tramo una arista ortogonal con sus fases (RF-36), cada maniobra un nodo de dos puertos con su
 * estado y cada SED cuelga de su barra. Muestra los mismos resultados del plano y, con el flujo por fases, el valor de
 * cada fase (RF-37). Si ELK falla o la vista es demasiado grande, la vista simple de siempre, diciendo por qué (RF-38).
 */
type DatosNodo = { codigo: string; tipo: NodoUnifilar['tipo']; clase: string; titulo: string; texto?: string;
  estado?: string; fases?: Fases };
type NodoFlujo = Node<DatosNodo>;

function NodoBarra({ data }: NodeProps<NodoFlujo>) {
  return (
    <div className={data.clase} data-codigo={data.codigo} title={data.titulo}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <span className="unifilar-flujo-etiqueta">{data.texto}</span>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </div>
  );
}

function NodoManiobra({ data }: NodeProps<NodoFlujo>) {
  // El símbolo dice el estado (cerrada: lleno; abierta: hueco con su raya), además del texto (111:RF-13).
  return (
    <div className={data.clase} data-codigo={data.codigo} title={data.titulo}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <svg viewBox="0 0 18 18" width={18} height={18} aria-hidden="true">
        <rect x={1} y={1} width={16} height={16} />
        {data.estado === 'abierto' && <line x1={3} y1={15} x2={15} y2={3} />}
      </svg>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </div>
  );
}

function NodoSed({ data }: NodeProps<NodoFlujo>) {
  return (
    <div className={data.clase} data-codigo={data.codigo} title={data.titulo}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <svg viewBox="0 0 22 22" width={22} height={22} aria-hidden="true">
        <circle cx={8} cy={11} r={6} /><circle cx={14} cy={11} r={6} />
      </svg>
    </div>
  );
}

const TIPOS_NODO = { barra: NodoBarra, maniobra: NodoManiobra, sed: NodoSed };

function nombreFases(f: Fases): string {
  return f.numero === 3 ? TEXTOS.trifasico : f.numero === 2 ? TEXTOS.bifasico : f.numero === 1 ? TEXTOS.monofasico
    : TEXTOS.fasesSinDato;
}

export function UnifilarFlujo({ vista, elegido, capas, onElegir }: {
  vista: VistaPlano;
  elegido: string | null;
  capas: CapasPlano | null;
  onElegir: (codigo: string) => void;
}) {
  const porTamano = useMemo(() => motivoVistaSimple(vista), [vista]);
  const e = useMemo(() => elementosUnifilar(vista), [vista]);
  const [simple, setSimple] = useState(false);
  const [disposicion, setDisposicion] = useState<{ clave: string; pos: Map<string, { x: number; y: number }> } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const clave = claveDisposicion(vista);

  useEffect(() => {
    if (porTamano || simple) return;
    let vivo = true;
    setError(null);
    disponer(clave, grafoElk(vista, e))
      .then((d) => { if (vivo) setDisposicion({ clave, pos: posicionesDe(d) }); })
      .catch((err: Error) => { if (vivo) setError(err.message); });
    return () => { vivo = false; };
  }, [clave, vista, e, porTamano, simple]);

  const bandas = useMemo(() => bandasPorCodigo(capas), [capas]);
  const fases = useMemo(() => valoresPorFase(capas), [capas]);
  const fasesBarra = useMemo(() => fasesDeBarras(vista), [vista]);
  const flujo = estadoFlujo(capas);
  const motivo = porTamano ?? (error ? `No se pudo disponer el esquema: ${error}.` : null);
  const titulo = `${TEXTOS.unifilar} ${vista.alimentador}`;

  const { nodes, edges } = useMemo(() => {
    if (!disposicion || disposicion.clave !== clave) return { nodes: [] as NodoFlujo[], edges: [] as Edge[] };
    const clase = (base: string, codigo: string) => {
      const b = bandas.get(codigo);
      return [base, b ? `unifilar-${b}` : '', codigo === elegido ? 'unifilar-elegido' : ''].filter(Boolean).join(' ');
    };
    const incumple = (codigo: string) => (bandas.get(codigo) === 'alerta' ? TEXTOS.incumple : '');
    const nodes: NodoFlujo[] = e.nodos.map((n) => {
      let titulo = n.codigo;
      let base = `unifilar-flujo-${n.tipo}`;
      let texto: string | undefined;
      if (n.tipo === 'barra') {
        const f = fasesBarra.get(n.codigo);
        const tension = textoPorFase(fases.get(n.codigo)?.tension, 'p.u.');
        titulo = [n.codigo, n.codigo === vista.unifilar.fuente ? TEXTOS.cabecera : '', f?.texto, tension,
          ...(e.maniobrasEnBarra.get(n.codigo) ?? []), incumple(n.codigo)].filter(Boolean).join(' · ');
        if (n.codigo === vista.unifilar.fuente) base += ' unifilar-fuente';
        texto = n.codigo === vista.unifilar.fuente || n.codigo === elegido ? n.codigo : undefined;
      } else if (n.tipo === 'maniobra') {
        base += ` unifilar-${n.estado}`;
        titulo = [n.codigo, n.clase, n.estado === 'abierto' ? TEXTOS.abierta : TEXTOS.cerrada, incumple(n.codigo)]
          .filter(Boolean).join(' · ');
      } else {
        titulo = [n.codigo, 'SED', n.kva != null ? `${n.kva} kVA` : '', incumple(n.codigo)].filter(Boolean).join(' · ');
      }
      return { id: n.id, type: n.tipo, position: disposicion.pos.get(n.id) ?? { x: 0, y: 0 },
        data: { codigo: n.codigo, tipo: n.tipo, clase: clase(base, n.codigo), titulo, texto, estado: n.estado },
        draggable: false, connectable: false, ariaLabel: titulo };
    });
    const edges: Edge[] = e.aristas.map((a) => {
      const carga = textoPorFase(fases.get(a.codigo)?.cargabilidad, '%');
      // Solo se rotulan los tramos que no son trifásicos: así se leen las derivaciones de menos fases sin llenar el
      // esquema de letras (111:RF-36).
      const letras = !a.conexion && a.fases.numero > 0 && a.fases.numero < 3 ? a.fases.letras : '';
      // 111:RF-37: el tramo elegido enseña en pantalla la cargabilidad de cada fase, no solo al lector de pantalla.
      const rotulo = [letras, a.codigo === elegido ? carga : ''].filter(Boolean).join(' ') || undefined;
      return { id: a.id, source: a.desde, target: a.hasta, type: 'step',
        className: clase(a.conexion ? 'unifilar-flujo-conexion' : `unifilar-flujo-tramo ${a.fases.clase}`, a.codigo),
        label: rotulo, ariaLabel: [a.codigo, a.conexion ? '' : a.fases.texto, carga, incumple(a.codigo)].filter(Boolean).join(' · '),
        data: { codigo: a.codigo }, selectable: true, focusable: true };
    });
    return { nodes, edges };
  }, [disposicion, clave, e, bandas, fases, fasesBarra, elegido, vista.unifilar.fuente]);

  const barra = (
    <div className="unifilar-flujo-herramientas" role="toolbar" aria-label={titulo}>
      <button type="button" className="btn btn-sm" aria-pressed={!simple && !motivo} disabled={Boolean(motivo)}
        onClick={() => setSimple(false)}>
        {TEXTOS.esquema}
      </button>
      <button type="button" className="btn btn-sm" aria-pressed={simple || Boolean(motivo)} onClick={() => setSimple(true)}>
        {TEXTOS.vistaSimple}
      </button>
    </div>
  );

  if (simple || motivo) {
    return (
      <div className="unifilar-flujo-contenedor">
        {barra}
        {motivo && <p className="muted" role="status">{motivo} {TEXTOS.sinEsquema}.</p>}
        <UnifilarRed vista={vista} elegido={elegido} capas={capas} onElegir={onElegir} />
      </div>
    );
  }

  return (
    <div className="unifilar-flujo-contenedor">
      {barra}
      <ul className="unifilar-flujo-leyenda" aria-label={TEXTOS.fases}>
        {[3, 2, 1, 0].map((n) => {
          const f: Fases = { letras: '', numero: n as Fases['numero'], clase: n ? `unifilar-fases-${n}` : 'unifilar-fases-desconocidas', texto: '' };
          return <li key={n}><span className={`unifilar-flujo-muestra ${f.clase}`} aria-hidden="true" />{nombreFases(f)}</li>;
        })}
        {flujo && <li>{flujo === 'porFase' ? TEXTOS.porFase
          : flujo === 'equilibrado' ? TEXTOS.flujoEquilibrado : TEXTOS.sinValoresPorFase}</li>}
      </ul>
      {!disposicion || disposicion.clave !== clave
        ? <p className="muted" role="status">{TEXTOS.disponiendo}</p>
        : (
          <div className="unifilar-flujo" role="region" aria-label={titulo}>
            <ReactFlow nodes={nodes} edges={edges} nodeTypes={TIPOS_NODO} fitView minZoom={0.05} maxZoom={4}
              nodesDraggable={false} nodesConnectable={false}
              onNodeClick={(_ev, n) => onElegir((n.data as DatosNodo).codigo)}
              onEdgeClick={(_ev, a) => onElegir(String((a.data as { codigo: string }).codigo))}
              proOptions={{ hideAttribution: false }}>
              <Background />
              <Controls showInteractive={false} />
              <MiniMap pannable zoomable />
            </ReactFlow>
          </div>
        )}
      {e.sinDibujar.length > 0 && <p className="muted" role="status">{`${TEXTOS.sinDibujar}: ${e.sinDibujar.length}.`}</p>}
      {vista.unifilar.sin_alcanzar.length > 0 && (
        <p className="muted" role="status">{`${TEXTOS.sinAlcanzar}: ${vista.unifilar.sin_alcanzar.length}.`}</p>
      )}
    </div>
  );
}
