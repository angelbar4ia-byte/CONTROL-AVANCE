/**
 * El autotrazo de los recorridos de instalaciones (3.3): lo que comparten las pantallas de salidas, recorridos y orígenes. No calcula nada: el servidor traza la línea
 * (ortogonal, de la salida al origen más cercano de su servicio en la hoja) y rehace las cantidades; aquí solo se dice qué pasó y se refresca lo que cambió.
 */

import { queryClient } from '@/app/queryClient';

export type ServicioDeInstalacion = 'electrica' | 'hidraulica' | 'sanitaria' | 'gas';

export const SERVICIOS_DE_INSTALACION: readonly { readonly clave: ServicioDeInstalacion; readonly nombre: string; readonly origen: string }[] = [
  { clave: 'electrica', nombre: 'Eléctrica', origen: 'el centro de carga' },
  { clave: 'hidraulica', nombre: 'Hidráulica', origen: 'la toma de agua o el hidroneumático' },
  { clave: 'sanitaria', nombre: 'Sanitaria', origen: 'la bajada de aguas negras o el registro' },
  { clave: 'gas', nombre: 'Gas', origen: 'el tanque o el medidor' },
];

export const nombreDeServicio = (clave: string): string => SERVICIOS_DE_INSTALACION.find((s) => s.clave === clave)?.nombre ?? clave;

/** Lo que cambia cuando se traza, se mueve o se ajusta un recorrido o un origen: las zonas (cálculo), los trazos del plano (la línea), lo medido y los orígenes. */
export function refrescarAutotrazo() {
  for (const parte of ['zonas-de-losa', '/trazos', '/cuantificacion', '/origenes-de-instalacion', '/espacios', '/circuitos']) {
    void queryClient.invalidateQueries({ predicate: (q) => JSON.stringify(q.queryKey).includes(parte) });
  }
}

/** En qué circuito quedó la salida eléctrica que se acaba de poner. */
export const avisoDelCircuito = (c: { readonly numero: number; readonly nombre: string } | null | undefined): string => (c ? ` Quedó en C${c.numero} · ${c.nombre}.` : '');

/** Lo que se le dice a la persona al agregar una salida: si trajo su recorrido o por qué no. Vacío si no hay nada que decir. */
export function avisoDelAutotrazo(
  autotrazo: { readonly recorridos: readonly string[]; readonly aviso?: string | null; readonly circuito?: { readonly numero: number; readonly nombre: string } | null } | null | undefined,
): string {
  if (!autotrazo) return '';
  if (autotrazo.circuito) return `${avisoDelCircuito(autotrazo.circuito)}${autotrazo.aviso ? ` ${autotrazo.aviso}` : ''}`;
  if (autotrazo.aviso) return ` ${autotrazo.aviso}`;
  const n = autotrazo.recorridos.length;
  return n === 0 ? '' : n === 1 ? ' Su recorrido salió con ella, hacia el origen más cercano.' : ` Sus ${n} recorridos salieron con ella, hacia el origen más cercano.`;
}

/** Los vértices que escribe la persona («x y; x y; …» o «x,y x,y»), o `null` si no valen (al menos dos puntos con números). */
export function vertices(texto: string): [number, number][] | null {
  const puntos = texto
    .split(/[;\n]+/)
    .map((p) => p.trim())
    .filter((p) => p !== '')
    .map((p) => p.split(/[\s,]+/).filter((n) => n !== '').map((n) => Number(n)));
  if (puntos.length < 2 || puntos.some((p) => p.length !== 2 || p.some((n) => !Number.isFinite(n)))) return null;
  return puntos.map((p) => [p[0] as number, p[1] as number]);
}
