/** Las tramas de los muros por material. Miden píxeles de pantalla, no metros: se ven igual a cualquier acercamiento. */

import { n, type Nodo } from './nodo';

export type Material = 'block' | 'cantera' | 'concreto' | 'sillar' | 'tabique';

/** El material de un muro (texto libre: `tabique_rojo`, `cantera_rosa`, `Block 15`…) a su trama; `null`: sin trama. */
export function materialDelMuro(texto: string | null | undefined): Material | null {
  const t = (texto ?? '').toLowerCase();
  if (/cantera/.test(t)) return 'cantera';
  if (/sillar/.test(t)) return 'sillar';
  if (/block|bloque|tabic[oó]n/.test(t)) return 'block';
  if (/tabique|ladrillo/.test(t)) return 'tabique';
  if (/concreto|hormig/.test(t)) return 'concreto';
  return null;
}

/** Los `<pattern>` de cada material; `id` los hace únicos en la página y `paso` es la separación del rayado del tabique. */
export function tramas(id: string, paso: number): Nodo[] {
  const t = (m: Material, w: number, h: number, giro: number, d: string): Nodo => ({
    e: 'pattern',
    a: { id: `${id}-${m}`, patternUnits: 'userSpaceOnUse', width: n(w), height: n(h), patternTransform: `rotate(${giro})` },
    h: [
      { e: 'rect', a: { width: n(w), height: n(h), className: `t-${m}` } },
      { e: 'path', a: { className: `l-${m}`, d } },
    ],
  });
  return [
    t('tabique', paso, paso, 45, `M0 0V${paso}`),
    t('block', 12, 8, 0, 'M0 0H12M0 0V8M4 2.5H8V5.5H4Z'),
    t('sillar', 14, 10, 0, 'M0 0H14M0 5H14M3 0V5M10 5V10'),
    t('cantera', 9, 9, 0, 'M1 2l2 1M6 1l1 2M3 6l1 -1M7 6l1 1M5 4h1M1 8h1'),
    t('concreto', 10, 10, 0, 'M2 2h.8M7 3l1.6 0l-.8 -1.4ZM4 7h.8M8.5 8h.8M1.2 6.4l1.6 0l-.8 -1.4Z'),
  ];
}
