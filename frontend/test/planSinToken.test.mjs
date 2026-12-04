import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';

const fuente = readFileSync(new URL('../src/features/powerfactory/AjusteCabecera.tsx', import.meta.url), 'utf8');

test('022:RF-117: un plan sin token (ningún alimentador cabe en su red) no lanza el ajuste y deja sus avisos', () => {
  const lanzar = fuente.slice(fuente.indexOf('const lanzar = async'), fuente.indexOf('const quien ='));
  const guarda = lanzar.indexOf('if (!p.token)');
  assert.ok(guarda > 0, 'lanzar debe comprobar el token del plan');
  assert.ok(guarda < lanzar.indexOf('startJob('), 'antes de lanzar el trabajo');
  assert.ok(lanzar.indexOf('setPlan(p)') < guarda, 'con el plan ya a la vista, para que se lean sus avisos');
});
