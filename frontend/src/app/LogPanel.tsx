import { useEffect, useRef, useState } from 'react';
import type { LogLine } from '../shared/useWorkspace';

const lineTone = (t: string) =>
  /^\s*(FAIL|ERROR|Traceback)|error:/i.test(t) ? 'log-error'
    : /^\s*(AVISO|WARN|OMITIDO)/i.test(t) ? 'log-warn'
      : /^\s*OK\b/.test(t) ? 'log-ok'
        : /^---/.test(t) ? 'log-sec' : '';

// 070:RF-97: el registro enseña lo que dice el servidor sin sus citas internas. El recorrido F14 (L7, 2026-12-05) vio
// «… con la escalera por alimentador (086:RF-76).» en el registro de un «Con proyecto»; decenas de líneas del servidor
// las traen todavía. «Guardar» conserva la línea tal cual, para soporte.
const PARENTESIS_CON_CITA = /\s*\([^()]*(?:RF-\d|\bspec \d{3}\b|\b\d{3}[ :]T\d+\b)[^()]*\)/g;
const CITA_SUELTA = /\s*\b(?:\d{3}:)?RF-\d+[a-z]?\b/g;
const sinCitas = (t: string) => t.replace(PARENTESIS_CON_CITA, '').replace(CITA_SUELTA, '');

export function LogPanel({ lines, onClear, connected }: { lines: LogLine[]; onClear: () => void; connected: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const [follow, setFollow] = useState(true);
  const [filter, setFilter] = useState('');

  useEffect(() => {
    if (follow && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines, follow]);

  const shown = filter ? lines.filter((l) => l.text.toLowerCase().includes(filter.toLowerCase())) : lines;

  return (
    <section className="log" aria-label="Registro">
      <header className="log-head">
        <strong>Registro</strong>
        <span className={`dot ${connected ? 'dot-on' : ''}`} title={connected ? 'Conectado en vivo' : 'Reconectando…'} />
        <input className="search search-sm" type="search" placeholder="Buscar en el registro…" value={filter}
          onChange={(e) => setFilter(e.target.value)} />
        <label className="small"><input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} /> Seguir</label>
        <button className="link small" onClick={() => {
          const blob = new Blob([lines.map((l) => l.text).join('\n')], { type: 'text/plain' });
          const a = document.createElement('a');
          a.href = URL.createObjectURL(blob);
          a.download = 'registro_convertersmartgrid.txt';
          a.click();
          URL.revokeObjectURL(a.href);
        }}>Guardar</button>
        <button className="link small" onClick={onClear}>Limpiar</button>
      </header>
      <div className="log-body" ref={box} tabIndex={0} role="log" aria-label="Registro"
        onScroll={(e) => {
          const el = e.currentTarget;
          setFollow(el.scrollHeight - el.scrollTop - el.clientHeight < 24);
        }}>
        {shown.length === 0
          ? <span className="muted">Sin actividad todavía.</span>
          : shown.map((l, i) => <div key={`${l.seq}-${i}`} className={lineTone(l.text)}>{sinCitas(l.text) || ' '}</div>)}
      </div>
    </section>
  );
}
