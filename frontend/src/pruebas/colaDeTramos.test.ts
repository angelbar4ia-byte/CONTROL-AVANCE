/**
 * La fila de «Trazar muro»: la cadena avanza con el clic y los guardados van uno detrás de otro, cada uno desde el nodo que dejó el anterior.
 */

import { describe, expect, it, vi } from 'vitest';

import { crearColaDeTramos, type Extremo, type TramoGuardado } from '@/cuantificador/colaDeTramos';
import type { Punto } from '@/cuantificador/geometria';

/** Un servidor de mentira: cada envío queda esperando hasta que la prueba lo resuelve o lo rechaza. */
function montaje() {
  const cola = crearColaDeTramos();
  const envios: { desde: Extremo; hasta: Extremo; sigue: () => boolean; bien: (r: TramoGuardado) => void; mal: (e: Error) => void }[] = [];
  const alFallar = vi.fn();
  const clic = (punto: Punto, nodo: { id: string; punto: Punto } | null = null, hoja = 'pb') =>
    cola.clic({
      hoja,
      punto,
      tolerancia: 0.5,
      nodo,
      guardar: (desde, hasta, sigue) => new Promise((bien, mal) => envios.push({ desde, hasta, sigue, bien, mal })),
      alFallar,
    });
  const guardar = async (i: number) => {
    envios[i]!.bien({ nodoIniId: `n${i}`, nodoFinId: `n${i + 1}` });
    await new Promise((r) => setTimeout(r));
  };
  return { cola, envios, alFallar, clic, guardar };
}

describe('La fila de tramos', () => {
  it('avanza con el clic y manda uno a la vez, en orden, desde el nodo que devolvió el anterior', async () => {
    const { cola, envios, clic, guardar } = montaje();
    clic([0, 0]);
    clic([10, 0]);
    clic([10, 10]);
    clic([0, 10]);
    expect(cola.estado()).toMatchObject({ pendientes: 3, sinGuardar: [[0, 0], [10, 0], [10, 10], [0, 10]] });
    expect(envios).toHaveLength(1);
    expect(envios[0]).toMatchObject({ desde: { x: 0, y: 0 }, hasta: { x: 10, y: 0 } });

    await guardar(0);
    expect(envios).toHaveLength(2);
    expect(envios[1]).toMatchObject({ desde: { nodo_id: 'n1' }, hasta: { x: 10, y: 10 } });
    // Al guardarse cada uno, sale su primer punto.
    expect(cola.estado().sinGuardar).toEqual([[10, 0], [10, 10], [0, 10]]);
    await guardar(1);
    await guardar(2);
    expect(envios[2]).toMatchObject({ desde: { nodo_id: 'n2' } });
    expect(cola.estado()).toMatchObject({ pendientes: 0, sinGuardar: [[0, 10]] });
  });

  it('el clic sobre el primer punto, aún sin guardar, cierra en su nodo', async () => {
    const { cola, envios, clic, guardar } = montaje();
    for (const p of [[0, 0], [10, 0], [10, 10], [0, 10], [0.2, 0.1]] as Punto[]) clic(p);
    expect(cola.estado().cadena.at(-1)).toEqual([0, 0]);
    for (let i = 0; i < 4; i += 1) await guardar(i);
    expect(envios[3]).toMatchObject({ desde: { nodo_id: 'n3' }, hasta: { nodo_id: 'n0' } });
  });

  it('un doble clic sobre el arranque no hace nada', () => {
    const { cola, envios, clic } = montaje();
    clic([0, 0]);
    clic([0.1, 0.1]);
    clic([10, 0]);
    clic([10, 0]);
    expect(envios).toHaveLength(1);
    expect(cola.estado()).toMatchObject({ pendientes: 1, cadena: [[0, 0], [10, 0]] });
  });

  it('se engancha al nodo de la red que se le da', () => {
    const { envios, clic } = montaje();
    clic([0.2, 0], { id: 'red', punto: [0, 0] });
    clic([10, 0]);
    expect(envios[0]!.desde).toEqual({ nodo_id: 'red' });
  });

  it('si uno falla no se mandan los demás y la cadena vuelve al último nodo guardado', async () => {
    const { cola, envios, alFallar, clic, guardar } = montaje();
    for (const p of [[0, 0], [10, 0], [10, 10], [0, 10]] as Punto[]) clic(p);
    await guardar(0);
    envios[1]!.mal(new Error('sin red'));
    await new Promise((r) => setTimeout(r));
    expect(alFallar).toHaveBeenCalledWith({ causa: new Error('sin red'), sinGuardar: 2 });
    expect(envios).toHaveLength(2);
    expect(cola.estado()).toMatchObject({ pendientes: 0, cadena: [[0, 0], [10, 0]], sinGuardar: [[10, 0]] });
    clic([10, 20]);
    expect(envios[2]).toMatchObject({ desde: { nodo_id: 'n1' }, hasta: { x: 10, y: 20 } });
  });

  it('cortar (Esc) deja guardar lo pendiente y la respuesta no reabre la cadena', async () => {
    const { cola, envios, clic, guardar } = montaje();
    for (const p of [[0, 0], [10, 0], [10, 10]] as Punto[]) clic(p);
    expect(envios[0]!.sigue()).toBe(true);
    cola.cortar();
    expect(envios[0]!.sigue()).toBe(false);
    expect(cola.estado()).toMatchObject({ pendientes: 2, cadena: [], sinGuardar: [] });
    await guardar(0);
    await guardar(1);
    expect(envios[1]).toMatchObject({ desde: { nodo_id: 'n1' } });
    expect(cola.estado()).toMatchObject({ pendientes: 0, cadena: [] });
  });

  it('una cadena nueva sobre un punto de la anterior sin guardar sale de su nodo, después de ella', async () => {
    const { cola, envios, clic, guardar } = montaje();
    clic([0, 0]);
    clic([10, 0]);
    cola.cortar();
    clic([10, 0]);
    clic([20, 0]);
    expect(envios).toHaveLength(1);
    await guardar(0);
    expect(envios[1]).toMatchObject({ desde: { nodo_id: 'n1' }, hasta: { x: 20, y: 0 } });
  });

  it('en otra hoja no se engancha a lo que falta por guardar de la anterior', async () => {
    const { cola, envios, clic, guardar } = montaje();
    clic([0, 0]);
    clic([10, 0]);
    cola.cortar();
    clic([10.1, 0], null, 'pa');
    clic([20, 0], null, 'pa');
    await guardar(0);
    expect(envios[1]!.desde).toEqual({ x: 10.1, y: 0 });
  });

  it('retroceso quita solo un primer punto sin tramos', () => {
    const { cola, clic } = montaje();
    clic([0, 0]);
    cola.retroceder();
    expect(cola.estado().cadena).toEqual([]);
    clic([0, 0]);
    clic([10, 0]);
    cola.retroceder();
    expect(cola.estado().cadena).toEqual([[0, 0], [10, 0]]);
  });
});
