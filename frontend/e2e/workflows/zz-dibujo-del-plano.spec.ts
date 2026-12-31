import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { entrarComo, expect, llamarApi, planoQuieto, test } from '../infraestructura';

/**
 * El dibujo del plano, de punta a punta: un muro, una puerta, un WC y un contacto se ven dibujados; se eligen y se mueven como antes; y «Dos hojas» en el tipo
 * de la puerta cambia el dibujo de la ya puesta, no lo que mide.
 *
 * Rango de alto de castillo reservado: 47.0 (no crea castillos).
 * Con `E2E_CAPTURAS=<carpeta>` guarda las pantallas en 1440, 720 y 390, en claro y oscuro.
 */

async function prepararPlano(request: APIRequestContext) {
  const sufijo = (Date.now().toString(36) + Math.floor(Math.random() * 100)).toUpperCase();
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave: `DIB-${sufijo}`.slice(0, 20),
  });
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `PB ${sufijo}`, archivo_url: `planos/dib-${sufijo}.dwg` });
  await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre: 'Losa PB', altura_libre_m: '2.50', espesor_m: '0.14' });
  // 100 unidades de plano = 2 m.
  await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/escala`, { punto_a: [0, 0], punto_b: [100, 0], distancia_m: '2' });

  const concepto = await llamarApi<{ id: string }>(request, 'control', 'POST', '/conceptos', {
    tipo: 'concepto', clave: `DIB-${sufijo}`, descripcion: `Pieza del dibujo ${sufijo}`, unidad_id: unidades.find((u) => u.clave === 'pza')!.id,
  });
  const { trazo_id: muro } = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, {
    version_plano: 1, grosor_m: '0.15', alineacion: 'centro', enlaces: [], desde: { x: 100, y: 300 }, hasta: { x: 500, y: 300 },
  });
  /** Un artefacto propio con el símbolo que se dibuja, puesto en un punto. */
  const poner = async (nombre: string, simbolo: string, punto: string) => {
    const a = await llamarApi<{ id: string }>(request, 'control', 'POST', '/artefactos', {
      nombre: `${nombre} ${sufijo}`, forma: 'punto', clave: `DIB-${simbolo}-${sufijo}`, simbolo,
      elementos: [{ nombre: 'Pieza', regla: 'por_pieza', cantidad: '1', conceptos: [{ concepto_id: concepto.id }] }],
    });
    await llamarApi(request, 'control', 'POST', `/artefactos/${a.id}/validacion`, { aceptar_avisos: true });
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/artefactos`, { artefacto_id: a.id, version_plano: 1, instancias: [{ geometria_wkt: punto }] });
  };
  await poner('Inodoro', 'WC', 'POINT(180 330)');
  await poner('Toma', 'CON', 'POINT(420 310)');

  const version = await llamarApi<{ id: string }>(request, 'control', 'POST', '/vanos-version', { tipo: 'puerta' });
  const clave = `PD-${sufijo.slice(-8)}`;
  await llamarApi(request, 'control', 'PATCH', `/vanos-version/${version.id}`, { clave, ancho_m: '0.9', alto_m: '2.1' });
  const { vano_id: puerta } = await llamarApi<{ vano_id: string }>(request, 'control', 'POST', `/trazos/${muro}/vanos`, {
    clave, tipo: 'puerta', version_id: version.id, ancho_m: '0.9', alto_m: '2.1', posicion_m: '5',
  });
  return { obraId: obra.id, planoId: plano.id, muro, puerta, clave };
}

/** Las pantallas en los tres anchos y los dos temas, solo si se piden; nunca se salen a lo ancho. */
async function capturar(page: Page, que: string, mirar: Locator): Promise<void> {
  const carpeta = process.env.E2E_CAPTURAS;
  if (!carpeta) return;
  const antes = page.viewportSize()!;
  for (const ancho of [1440, 720, 390]) {
    await page.setViewportSize({ width: ancho, height: 1000 });
    for (const tema of ['claro', 'oscuro']) {
      await page.evaluate((t) => (document.documentElement.dataset.theme = t), tema);
      await mirar.scrollIntoViewIfNeeded();
      expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), `${que} ${ancho}`).toBeLessThanOrEqual(0);
      await page.screenshot({ path: `${carpeta}/${que}-${ancho}-${tema}.png`, animations: 'disabled' });
    }
  }
  await page.evaluate(() => (document.documentElement.dataset.theme = 'claro'));
  await page.setViewportSize(antes);
}

test.use({ deviceScaleFactor: 2 });

test.describe('Cuantificador · el dibujo del plano', () => {
  test.setTimeout(90_000);

  test('muro, puerta, WC y contacto dibujados; se eligen, se mueven y «Dos hojas» no cambia la medida', async ({ page, request }) => {
    const e = await prepararPlano(request);
    const vanos = () => llamarApi<Record<string, unknown>[]>(request, 'control', 'GET', `/planos/${e.planoId}/vanos`);
    const puntos = async () =>
      (await llamarApi<{ features: { geometry: { type: string; coordinates: number[] } }[] }>(request, 'control', 'GET', `/planos/${e.planoId}/trazos`)).features
        .filter((f) => f.geometry.type === 'Point')
        .map((f) => f.geometry.coordinates.map(Math.round).join(','))
        .sort();

    await page.setViewportSize({ width: 1440, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await expect(lienzo).toBeVisible();
    await planoQuieto(page, lienzo);

    const dibujo = page.getByTestId('dibujo-del-plano');
    const puerta = dibujo.locator(`[data-dibujo="${e.puerta}"]`);
    await expect(dibujo.locator(`[data-dibujo="${e.muro}"] .m-borde`)).toHaveCount(1);
    await expect(dibujo.locator('g.mueble')).toHaveCount(1);
    await expect(dibujo.locator('.salida, .punto')).toHaveCount(1);
    await expect(puerta.locator('.v-hoja')).toHaveCount(1);
    await capturar(page, '1-dibujado', lienzo);

    // El muro se elige tocándolo, como antes.
    const muro = lienzo.locator(`[data-trazo-id="${e.muro}"]`);
    const caja = (await muro.locator('path').first().boundingBox())!;
    await page.mouse.click(caja.x + caja.width * 0.1, caja.y + caja.height / 2);
    await expect(muro).toHaveClass(/is-selected/);
    await expect(dibujo.locator(`[data-dibujo="${e.muro}"] .e-halo`)).toHaveCount(1);
    await capturar(page, '2-muro-elegido', lienzo);
    await page.keyboard.press('Escape');

    // Tocando el WC en el centro de su dibujo se elige él, no la losa de abajo.
    const zona = page.getByTestId('zona-de-mueble');
    const delMueble = (await dibujo.locator('g.mueble').boundingBox())!;
    await page.mouse.click(delMueble.x + delMueble.width / 2, delMueble.y + delMueble.height / 2);
    await expect(lienzo.locator('[data-trazo-id].is-selected')).toHaveAttribute('data-trazo-id', (await zona.getAttribute('data-zona-de'))!);
    await page.keyboard.press('Escape');

    // Con otra herramienta los castillos siguen dibujados (si la hoja los tiene) y la hoja no cambia.
    const conCastillos = await dibujo.locator('.k-pieza').count();
    await page.getByRole('button', { name: 'Mano', exact: true }).click();
    await expect(dibujo.locator('.k-pieza')).toHaveCount(conCastillos);
    await page.getByRole('button', { name: 'Seleccionar', exact: true }).click();

    // El WC se arrastra por su marca, como antes.
    const antes = await puntos();
    const marca = page.getByTestId('marca-de-artefacto').filter({ hasText: 'WC' }).locator('circle');
    const circulo = (await marca.boundingBox())!;
    await page.mouse.move(circulo.x + circulo.width / 2, circulo.y + circulo.height / 2);
    await page.mouse.down();
    await page.mouse.move(circulo.x + circulo.width / 2 + 60, circulo.y + circulo.height / 2, { steps: 5 });
    await page.mouse.up();
    await expect.poll(puntos).not.toEqual(antes);
    await page.keyboard.press('Escape');

    // «Dos hojas» en el tipo: la puerta puesta cambia de dibujo y no de medida.
    const sinComoAbre = async () => (await vanos()).map(({ como_abre: _como, ...resto }) => resto);
    const medidas = await sinComoAbre();
    await page.keyboard.press('g');
    const opciones = page.getByRole('region', { name: 'Opciones del vano' });
    await opciones.getByRole('button', { name: new RegExp(`^${e.clave} `) }).click();
    await expect(opciones.getByText('Cómo abre · Sin elegir')).toBeVisible();
    await opciones.getByRole('button', { name: 'Dos hojas' }).click();
    await expect(opciones.getByRole('button', { name: 'Dos hojas' })).toHaveAttribute('aria-pressed', 'true');
    await expect(puerta.locator('.v-hoja')).toHaveCount(2);
    expect(await sinComoAbre()).toEqual(medidas);
    await capturar(page, '3-dos-hojas', lienzo);

    // La puerta elegida se ve de frente y en planta.
    await page.keyboard.press('Escape');
    await lienzo.locator(`[data-vano-id="${e.puerta}"] .visor__vano-zona`).click({ force: true });
    const lamina = page.getByTestId('lamina-del-vano');
    await expect(lamina.getByRole('img', { name: `${e.clave}: de frente y en planta` })).toBeVisible();
    await expect(lamina.getByText('No lleva')).toHaveCount(3);
    await capturar(page, '4-lamina', lamina);
    await page.keyboard.press('Escape');

    // «Mostrar» apaga los muebles y la eléctrica, y los regresa; lo apagado no se puede tocar.
    const marcaDelWc = page.getByTestId('marca-de-artefacto').filter({ hasText: 'WC' });
    await page.getByRole('button', { name: 'Mostrar', exact: true }).click();
    const menu = page.getByRole('group', { name: 'Qué se muestra en el plano' });
    await menu.getByRole('button', { name: 'Muebles' }).click();
    await menu.getByRole('button', { name: 'Eléctrica' }).click();
    await menu.getByRole('button', { name: 'Muros' }).click();
    await expect(dibujo.locator('g.mueble')).toHaveCount(0);
    await expect(dibujo.locator('.salida, .punto')).toHaveCount(0);
    await expect(marcaDelWc).toHaveCount(0);
    await expect(dibujo.locator('.visor__tenue .m-borde')).toHaveCount(1);
    await capturar(page, '5-mostrar', lienzo);
    await menu.getByRole('button', { name: 'Muebles' }).click();
    await menu.getByRole('button', { name: 'Eléctrica' }).click();
    await menu.getByRole('button', { name: 'Muros' }).click();
    await expect(dibujo.locator('g.mueble')).toHaveCount(1);
    await expect(dibujo.locator('.salida, .punto')).toHaveCount(1);
    await expect(marcaDelWc).toHaveCount(1);
    await page.getByRole('button', { name: 'Mostrar', exact: true }).click();

    // Un segundo WC, para que la clase siga en el menú al borrar uno.
    const colocados = await llamarApi<{ nombre: string; artefacto_id: string }[]>(request, 'control', 'GET', `/planos/${e.planoId}/artefactos`);
    await llamarApi(request, 'control', 'POST', `/planos/${e.planoId}/artefactos`, {
      artefacto_id: colocados.find((c) => c.nombre.startsWith('Inodoro'))!.artefacto_id, version_plano: 1, instancias: [{ geometria_wkt: 'POINT(280 330)' }],
    });
    await page.reload();
    await planoQuieto(page, lienzo);
    await expect(dibujo.locator('g.mueble')).toHaveCount(2);

    // Al apagar su clase, el WC elegido se suelta: Supr no pide borrar algo que no se ve.
    const mostrar = page.getByRole('button', { name: 'Mostrar', exact: true });
    const muebles = menu.getByRole('button', { name: 'Muebles' });
    const elegidos = lienzo.locator('[data-trazo-id].is-selected');
    const elWc = async () => {
      const c = (await dibujo.locator('g.mueble').first().boundingBox())!;
      await page.mouse.click(c.x + c.width / 2, c.y + c.height / 2);
      await expect(elegidos).toHaveCount(1);
      return (await elegidos.getAttribute('data-trazo-id'))!;
    };
    await elWc();
    await mostrar.click();
    await muebles.click();
    await expect(elegidos).toHaveCount(0);
    await mostrar.click();
    await page.keyboard.press('Delete');
    await expect(page.getByRole('dialog')).toHaveCount(0);

    // Desde la lista de trazos, elegirlo prende su clase.
    await page.getByRole('tab', { name: /^Trazos/ }).click();
    const filas = page.getByRole('list', { name: 'Todos los trazos del plano' }).getByRole('listitem');
    await mostrar.click();
    for (let i = 0; i < (await filas.count()) && (await muebles.getAttribute('aria-pressed')) === 'false'; i++) await filas.nth(i).click();
    await expect(muebles).toHaveAttribute('aria-pressed', 'true');
    await expect(elegidos).toHaveCount(1);
    await mostrar.click();

    // Y lo que vuelve a ponerse (deshacer su borrado) con la clase apagada, también.
    await page.keyboard.press('Delete');
    await page.getByRole('dialog').getByRole('button', { name: /^(Borrar|Sí, borrar)/ }).click();
    await expect(dibujo.locator('g.mueble')).toHaveCount(1);
    await mostrar.click();
    await muebles.click();
    await expect(muebles).toHaveAttribute('aria-pressed', 'false');
    await page.keyboard.press('Control+z');
    await expect(muebles).toHaveAttribute('aria-pressed', 'true');
    await expect(dibujo.locator('g.mueble')).toHaveCount(2);
  });
});

test.describe('Cuantificador · el dibujo del plano con el dedo', () => {
  test.setTimeout(90_000);
  test.use({ hasTouch: true, viewport: { width: 1024, height: 900 } });

  test('desplazar desde un mueble no lo mueve; un toque lo elige y, elegido, se arrastra; un segundo dedo lo suelta donde estaba', async ({ page, context, request }) => {
    const e = await prepararPlano(request);
    const puntos = async () =>
      (await llamarApi<{ features: { geometry: { type: string; coordinates: number[] } }[] }>(request, 'control', 'GET', `/planos/${e.planoId}/trazos`)).features
        .filter((f) => f.geometry.type === 'Point')
        .map((f) => f.geometry.coordinates.map(Math.round).join(','))
        .sort();
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await planoQuieto(page, lienzo);

    const cdp = await context.newCDPSession(page);
    type Dedo = { x: number; y: number };
    const dedos = (type: string, ...p: Dedo[]) => cdp.send('Input.dispatchTouchEvent', { type: type as 'touchStart', touchPoints: p.map((q, id) => ({ ...q, id })) });
    const arrastrar = async (de: Dedo, dx: number) => {
      await dedos('touchStart', de);
      for (let i = 1; i <= 6; i += 1) await dedos('touchMove', { x: de.x + (dx * i) / 6, y: de.y });
      await dedos('touchEnd');
    };
    const zona = page.getByTestId('zona-de-mueble');
    const centro = async () => {
      const c = (await zona.boundingBox())!;
      return { x: c.x + c.width / 2, y: c.y + c.height / 2 };
    };
    const elegidos = lienzo.locator('[data-trazo-id].is-selected');
    const antes = await puntos();

    // Sin elegir, arrastrar encima del WC desplaza el plano.
    const primero = await centro();
    await arrastrar(primero, 60);
    await expect.poll(async () => Math.round((await centro()).x - primero.x)).toBeGreaterThan(30);
    expect(await puntos()).toEqual(antes);
    await expect(elegidos).toHaveCount(0);

    // Un toque lo elige.
    const toque = await centro();
    await dedos('touchStart', toque);
    await dedos('touchEnd');
    await expect(elegidos).toHaveAttribute('data-trazo-id', (await zona.getAttribute('data-zona-de'))!);

    // Elegido, un segundo dedo cancela el arrastre sin moverlo.
    const a = await centro();
    await dedos('touchStart', a);
    await dedos('touchMove', { x: a.x + 40, y: a.y });
    await dedos('touchStart', { x: a.x + 40, y: a.y }, { x: a.x + 200, y: a.y });
    await dedos('touchMove', { x: a.x + 30, y: a.y }, { x: a.x + 230, y: a.y });
    await dedos('touchEnd');
    await planoQuieto(page, lienzo);
    expect(await puntos()).toEqual(antes);

    // Elegido, el dedo lo arrastra.
    await expect(elegidos).toHaveCount(1);
    await arrastrar(await centro(), 60);
    await expect.poll(puntos).not.toEqual(antes);
  });
});
