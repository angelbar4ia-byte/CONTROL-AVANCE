import type { APIRequestContext, Page } from '@playwright/test';

import { cajaEstable, entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Fase 2.1 · «Trazar muro»: la red de muros por nodos. Con la herramienta, cada clic agrega un nodo y un tramo con el muro activo (grosor del panel);
 * un clic cerca de un nodo existente se engancha a él (ahí nace la esquina o la T) y «Mover un nodo» arrastra el nodo con todos sus tramos.
 * Se comprueba la red que guarda el servidor, no los pixeles.
 */

interface Red {
  nodos: { id: string; x: number; y: number; tipo: string; n_tramos: number }[];
  tramos: { trazo_id: string; nodo_ini_id: string; nodo_fin_id: string; grosor_m: string; recorte_ini_m: string; recorte_fin_m: string }[];
}

/** Una hoja nueva con «Trazar muro» listo: devuelve el clic (en fracciones del lienzo) y la red que guarda el servidor. */
async function prepararHoja(page: Page, request: APIRequestContext) {
  const clave = `TRM-${Date.now().toString(36).toUpperCase()}${Math.floor(Math.random() * 100)}`.slice(0, 20);
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave,
  });
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
    nombre: 'Red de muros',
    archivo_url: 'planos/red.dwg',
  });
  const red = () => llamarApi<Red>(request, 'control', 'GET', `/planos/${plano.id}/red-de-muros?version_plano=1`);

  await entrarComo(page, 'control');
  await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
  const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
  await barra.getByRole('button', { name: 'Trazar muro', exact: true }).click();
  await page.getByRole('region', { name: 'Opciones de la línea' }).getByRole('button', { name: '0.15 m' }).click();
  const caja = await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
  const clic = (fx: number, fy: number) => page.mouse.click(caja.x + caja.width * fx, caja.y + caja.height * fy);
  return { clic, red };
}

test.describe('Cuantificador · trazar muro (red de nodos)', () => {
  test.setTimeout(120_000);

  test('una L, una T enganchada a un nodo y un nodo movido con todos sus tramos', async ({ page, request }) => {
    const clave = `TRM-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Red de muros',
      archivo_url: 'planos/red.dwg',
    });
    const red = () => llamarApi<Red>(request, 'control', 'GET', `/planos/${plano.id}/red-de-muros?version_plano=1`);

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    await barra.getByRole('button', { name: 'Trazar muro', exact: true }).click();
    const opciones = page.getByRole('region', { name: 'Opciones de la línea' });
    await opciones.getByRole('button', { name: '0.15 m' }).click();

    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    const caja = await cajaEstable(page, lienzo);
    // El panel de opciones tapa la izquierda del lienzo: los clics van a la derecha.
    const clic = (fx: number, fy: number) => page.mouse.click(caja.x + caja.width * fx, caja.y + caja.height * fy);

    // La L: A → B → C. Cada clic después del primero deja un tramo.
    await clic(0.55, 0.8);
    await clic(0.8, 0.8);
    await expect.poll(async () => (await red()).tramos.length).toBe(1);
    await clic(0.8, 0.5);
    await expect.poll(async () => (await red()).tramos.length).toBe(2);
    let actual = await red();
    expect(actual.nodos).toHaveLength(3);
    const esquina = actual.nodos.find((n) => n.n_tramos === 2)!;
    expect(esquina.tipo).toBe('esquina');
    // En la esquina, a igual grosor, pasa el primero trazado y el segundo recorta medio grosor (0.075 m).
    const recortes = actual.tramos.map((t) => Number(t.recorte_ini_m) + Number(t.recorte_fin_m)).sort();
    expect(recortes).toEqual([0, 0.075]);

    // Esc termina; la T: un clic sobre el nodo B (se engancha, no crea otro) y otro a la derecha.
    await page.keyboard.press('Escape');
    await barra.getByRole('button', { name: 'Trazar muro', exact: true }).click();
    await clic(0.8, 0.8);
    await clic(0.86, 0.8);
    await expect.poll(async () => (await red()).tramos.length).toBe(3);
    actual = await red();
    expect(actual.nodos).toHaveLength(4);
    const te = actual.nodos.find((n) => n.n_tramos === 3)!;
    expect(te.id).toBe(esquina.id);
    expect(te.tipo).toBe('te');

    // Mover un nodo: el extremo de la L, con todos sus tramos.
    const punta = actual.nodos.find((n) => n.n_tramos === 1 && Math.abs(n.x - esquina.x) < 1e-6 && n.y !== esquina.y)!;
    await page.keyboard.press('Escape');
    await barra.getByRole('button', { name: 'Trazar muro', exact: true }).click();
    await page.getByTestId('trazar-muro-modo').click();
    await clic(0.8, 0.5);
    await clic(0.7, 0.4);
    await expect
      .poll(async () => {
        const n = (await red()).nodos.find((x) => x.id === punta.id)!;
        return Math.abs(n.x - punta.x) > 1e-6 || Math.abs(n.y - punta.y) > 1e-6;
      })
      .toBe(true);
    actual = await red();
    expect(actual.tramos).toHaveLength(3);
    expect(actual.nodos).toHaveLength(4);
  });

  test('cuatro muros seguidos sin esperar al guardado forman un rectángulo cerrado', async ({ page, request }) => {
    const { clic, red } = await prepararHoja(page, request);
    await page.route('**/red-de-muros/tramos', async (ruta) => {
      await new Promise((r) => setTimeout(r, 800));
      await ruta.continue();
    });
    for (const [fx, fy] of [[0.55, 0.8], [0.8, 0.8], [0.8, 0.5], [0.55, 0.5], [0.55, 0.8]] as const) await clic(fx, fy);
    const barraDeEstado = page.getByTestId('autoguardado');
    await expect(barraDeEstado).toHaveText('Guardando…');
    // Esc con todo en la fila: se guarda lo clicado y la cadena no vuelve a abrirse.
    await page.keyboard.press('Escape');
    await expect.poll(async () => (await red()).tramos.length, { timeout: 15_000 }).toBe(4);
    await expect(barraDeEstado).toHaveText('Todo guardado');
    const actual = await red();
    expect(actual.nodos).toHaveLength(4);
    expect(actual.nodos.map((n) => n.n_tramos)).toEqual([2, 2, 2, 2]);
  });

  test('si un guardado falla a media fila, lo siguiente no se manda y se sigue desde el último nodo', async ({ page, request }) => {
    const { clic, red } = await prepararHoja(page, request);
    let envios = 0;
    await page.route('**/red-de-muros/tramos', async (ruta) => {
      envios += 1;
      const este = envios;
      await new Promise((r) => setTimeout(r, 800));
      if (este === 2) await ruta.fulfill({ status: 422, contentType: 'application/json', body: JSON.stringify({ detail: 'Falla de prueba.' }) });
      else await ruta.continue();
    });
    for (const [fx, fy] of [[0.55, 0.8], [0.8, 0.8], [0.8, 0.5], [0.55, 0.5]] as const) await clic(fx, fy);
    await expect(page.getByText(/No se pudo trazar el tramo: .* No se guardaron 2 tramos\./)).toBeVisible();
    await expect(page.getByTestId('autoguardado')).toHaveText('Todo guardado');
    expect(envios).toBe(2);
    // La cadena volvió a la esquina guardada: el siguiente clic sale de ahí.
    await clic(0.8, 0.6);
    await expect.poll(async () => (await red()).tramos.length).toBe(2);
    const actual = await red();
    expect(actual.nodos).toHaveLength(3);
    expect(actual.nodos.filter((n) => n.n_tramos === 2)).toHaveLength(1);
  });
});
