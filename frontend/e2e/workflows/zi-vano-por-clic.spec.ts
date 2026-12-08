import { cajaEstable, entrarComo, expect, llamarApi, pulsarMarca, test } from '../infraestructura';

/**
 * El vano se coloca con un clic sobre un tramo de muro de la red (fase 2.3), sin elegirlo antes (D-635): el panel «Cómo se coloca»
 * trae las versiones del catálogo, su concepto por pieza y las jambas, y, al colocarlo, la barra dice cuánto descontó. Sobre una línea suelta no se coloca.
 */

test.describe('Cuantificador · vanos con un clic', () => {
  test.setTimeout(120_000);

  test('la herramienta Vano trae sus versiones y descuenta del muro bajo el clic', async ({ page, request }) => {
    const clave = `VAN-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave,
    });
    const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Vanos',
      archivo_url: 'planos/vano.dwg',
    });

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad!.id}`);
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    const c = (await cajaEstable(page, lienzo));
    const clic = (fx: number, fy: number) => page.mouse.click(c.x + c.width * fx, c.y + c.height * fy);

    // Una línea suelta no admite vano: el aviso dice que va sobre un tramo.
    await barra.getByRole('button', { name: 'Línea', exact: true }).click();
    await clic(0.62, 0.3);
    await clic(0.9, 0.3);
    await expect(page.locator('.visor__trazo')).toHaveCount(1);
    await page.keyboard.press('Escape');

    // Un muro (un tramo de la red) dibujado con «Trazar muro».
    await barra.getByRole('button', { name: 'Trazar muro', exact: true }).click();
    await page.getByRole('region', { name: 'Opciones de la línea' }).getByRole('button', { name: '0.15 m' }).click();
    await clic(0.62, 0.7);
    await clic(0.9, 0.7);
    await expect
      .poll(async () => (await llamarApi<{ tramos: unknown[] }>(request, 'control', 'GET', `/planos/${plano.id}/red-de-muros?version_plano=1`)).tramos.length)
      .toBe(1);
    await page.keyboard.press('Escape');
    await expect(page.locator('.visor__trazo')).toHaveCount(2);

    // La herramienta Vano ya no pide elegir el muro antes.
    await page.keyboard.press('g'); // atajo de la herramienta Vano
    const opciones = page.getByRole('region', { name: 'Opciones del vano' });
    await expect(opciones).toBeVisible();
    await expect(opciones.getByRole('button', { name: /^P-01/ })).toBeVisible();
    await expect(opciones.getByRole('group', { name: 'Punto de partida del vano' })).toBeVisible();
    await opciones.getByRole('button', { name: 'Ventana', exact: true }).click();
    await expect(opciones.getByRole('button', { name: /^V-01/ })).toBeVisible();
    // La ventana no trae concepto autorizado en el catálogo semilla (ninguno, o ya propuesto por la bandeja en otra prueba de la misma base); las jambas se piden por tipo.
    await expect(opciones.getByTestId('concepto-del-tipo')).toContainText(/ninguno|propuesto/);
    await expect(opciones.getByTestId('concepto-del-tipo')).not.toContainText('autorizado');
    await expect(opciones.getByLabel('Castillos en las jambas de este tipo')).not.toBeChecked();

    // Sobre la línea suelta no se coloca; sobre el tramo sí, y la barra dice cuánto descontó.
    await pulsarMarca(page, page.locator('.visor__trazo').first(), { fx: 0.5 });
    await expect(page.getByText(/Un vano solo se coloca sobre un tramo de muro de la red/)).toBeVisible();
    await expect(page.locator('[data-vano-id]')).toHaveCount(0);
    await pulsarMarca(page, page.locator('.visor__trazo').nth(1), { fx: 0.5 });
    await expect(page.getByTestId('vanos')).toBeVisible();
    await expect(page.locator('[data-vano-id]')).toHaveCount(1);
    await expect(page.getByText(/V-01 1\.2 × 1\.2 m descontado de el muro/)).toBeVisible();

    // Con Seleccionar el vano muestra sus asas: la del extremo lo ensancha y la del centro lo corre.
    await page.keyboard.press('Escape');
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    const vano = page.locator('[data-vano-id] .visor__vano-zona');
    await pulsarMarca(page, vano);
    const asa = page.locator('[data-asa="fin"]');
    await expect(asa).toBeVisible();
    const a = (await asa.boundingBox())!;
    await page.mouse.move(a.x + a.width / 2, a.y + a.height / 2);
    await page.mouse.down();
    await page.mouse.move(a.x + a.width / 2 + 12, a.y + a.height / 2, { steps: 4 });
    await page.mouse.up();
    await expect(page.getByText(/ahora de .* m de ancho/)).toBeVisible();

    // Su detalle es «Elemento colocado»: lo que descuenta y dónde está; con las piezas editables.
    const detalle = page.getByRole('group', { name: 'Elemento colocado' });
    await expect(detalle).toBeVisible();
    await expect(detalle.getByText('Ventana', { exact: true })).toBeVisible();
    await expect(detalle).toContainText(/sin concepto: no suma piezas|propuesto: espera autorización/); // la ventana aún no tiene concepto por pieza autorizado
    await expect(detalle.getByLabel('Castillos en las jambas')).toBeVisible();
    await detalle.getByLabel('Piezas idénticas').fill('2');
    await expect(page.getByText(/2 piezas idénticas; lo que descuenta se recalculó/)).toBeVisible();

    // Quitarlo y deshacer lo vuelve a poner.
    await detalle.getByRole('button', { name: 'Quitar el vano' }).click();
    await expect(page.locator('[data-vano-id]')).toHaveCount(0);
    await page.keyboard.press('Control+z');
    await expect(page.locator('[data-vano-id]')).toHaveCount(1);
  });
});
