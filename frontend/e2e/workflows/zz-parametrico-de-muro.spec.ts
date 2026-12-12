import { cajaEstable, entrarComo, expect, llamarApi, pulsarMarca, test } from '../infraestructura';

/**
 * El paramétrico de muro (F-22): el muro nace con el tipo y el acabado que se eligen en el panel de la línea, y el tipo se
 * cambia después en el detalle del trazo (confinado ↔ con cadena ↔ tabique). Solo clasifica: lo que mide es lo mismo.
 */

test.describe('Cuantificador · paramétrico de muro', () => {
  test.setTimeout(120_000);

  test('un muro nace clasificado y su tipo se cambia en el detalle', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `MUR-${sufijo}`,
    });
    const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Muros',
      archivo_url: 'planos/muros.dwg',
    });
    const trazos = async () =>
      (await llamarApi<{ features: { properties: Record<string, unknown> }[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`)).features;

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad!.id}`);
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    const c = (await cajaEstable(page, lienzo));

    // Con grosor (un muro) aparece «Tipo de muro»; se elige con cadena y se quita la pintura de la fachada.
    await barra.getByRole('button', { name: 'Línea', exact: true }).click();
    await page.getByRole('button', { name: '0.15 m' }).click();
    const tipo = page.getByRole('group', { name: 'Tipo de muro' });
    await expect(tipo).toBeVisible();
    await tipo.getByRole('button', { name: 'Con cadena' }).click();
    await page.getByRole('checkbox', { name: 'Pintura, fachada' }).uncheck();

    await page.mouse.click(c.x + c.width * 0.55, c.y + c.height * 0.6);
    await page.mouse.click(c.x + c.width * 0.9, c.y + c.height * 0.6);
    await expect.poll(async () => (await trazos()).length).toBe(1);

    // Nació clasificado.
    await expect.poll(async () => (await trazos())[0]!.properties.muro_tipo).toBe('con_cadena');
    const acabado = (await trazos())[0]!.properties.muro_acabado as Record<string, Record<string, boolean>>;
    expect(acabado.fachada).toEqual({ gris: true, blanca: true, pintura: false });
    expect(acabado.interior).toEqual({ gris: true, blanca: true, pintura: true });

    // En el detalle se cambia a tabique.
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await pulsarMarca(page, page.locator('.visor__trazo').first());
    const detalle = page.getByRole('group', { name: 'Tipo de muro' }).last();
    await expect(detalle.getByRole('button', { name: 'Con cadena' })).toHaveAttribute('aria-pressed', 'true');
    await detalle.getByRole('button', { name: 'Tabique' }).click();
    await expect.poll(async () => (await trazos())[0]!.properties.muro_tipo).toBe('tabique');

    // --- Revestimiento: un concepto del catálogo con su largo y su altura (D-645, tanda 2) ------------------------------
    const muroId = (await llamarApi<{ features: { id: string }[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`)).features[0]!.id;
    const revestimientos = page.getByRole('group', { name: 'Revestimientos del muro' });
    await expect(revestimientos).toContainText('Sin revestimientos');
    await revestimientos.getByRole('button', { name: '+ Revestimiento' }).click();
    const alta = revestimientos.getByRole('group', { name: 'Revestimiento nuevo' });
    await alta.getByLabel('Concepto del revestimiento').selectOption({ index: 1 }); // el primer concepto en m² de la obra
    await alta.getByRole('button', { name: 'Fachada' }).click();
    const altura = alta.getByLabel('Altura del revestimiento (m)');
    await altura.fill('');
    await altura.pressSequentially('2.1');
    await alta.getByRole('button', { name: 'Dibujar el largo' }).click();
    await expect(revestimientos.getByRole('status')).toContainText('Dibuja el largo');

    // F1: el revestimiento nace ligado en UNA sola llamada (el trazo ya trae su muro y su cara); no hay un PUT aparte de `/revestimiento`.
    const llamadas: { metodo: string; url: string; cuerpo: string }[] = [];
    page.on('request', (r) => {
      if (r.url().includes('/api/v1/') && ['POST', 'PUT'].includes(r.method())) llamadas.push({ metodo: r.method(), url: r.url(), cuerpo: r.postData() ?? '' });
    });

    // Se dibuja el largo sobre el muro: dos clics sobre su recorrido (en la parte que el panel de opciones no tapa).
    await pulsarMarca(page, page.locator('.visor__trazo').first(), { fx: 0.62 });
    await pulsarMarca(page, page.locator('.visor__trazo').first(), { fx: 0.9 });
    await expect.poll(async () => (await trazos()).length).toBe(2);

    // El plano crea la línea YA ligada a su muro y a su cara (una sola llamada, atómica). Se espera el estado real del servidor: el trazo
    // cuyo `revestimiento_de` es el muro.
    type Trazo = { id: string; geometry: { coordinates: number[][] }; properties: Record<string, unknown> };
    const hijoDelServidor = async () =>
      (await llamarApi<{ features: Trazo[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`)).features.find(
        (f) => f.properties.revestimiento_de === muroId,
      );
    await expect.poll(async () => (await hijoDelServidor())?.id ?? null).not.toBeNull();
    const hijo = (await hijoDelServidor())!;
    expect(hijo.properties.revestimiento_cara).toBe('fachada');
    expect(llamadas.filter((l) => l.url.includes('/revestimiento'))).toEqual([]); // ya no hay PUT /trazos/{id}/revestimiento
    const alta_del_trazo = llamadas.filter((l) => l.metodo === 'POST' && /\/planos\/[^/]+\/trazos$/.test(l.url));
    expect(alta_del_trazo).toHaveLength(1);
    expect(JSON.parse(alta_del_trazo[0]!.cuerpo)).toMatchObject({ revestimiento_muro_id: muroId, revestimiento_cara: 'fachada' });
    const largo = Math.hypot(hijo.geometry.coordinates[1]![0]! - hijo.geometry.coordinates[0]![0]!, hijo.geometry.coordinates[1]![1]! - hijo.geometry.coordinates[0]![1]!);
    const enlace = (hijo.properties.enlaces as { cantidad: string }[])[0]!;
    expect(Number(enlace.cantidad)).toBeCloseTo(largo * 2.1, 2); // largo × altura, en m²
    await expect(revestimientos.locator('[data-revestimiento]')).toHaveCount(1);
    if (process.env.E2E_CAPTURAS) await page.screenshot({ path: `${process.env.E2E_CAPTURAS}/paramerico-muro.png` });

    // Se quita: el revestimiento deja de existir y el muro sigue.
    await revestimientos.getByRole('button', { name: /^Quitar el revestimiento/ }).click();
    await expect.poll(async () => (await trazos()).length).toBe(1);
    // El servidor ya lo quitó, pero la pantalla aún puede estar recargando los trazos: se espera a que ella también lo muestre quitado antes de tocar el plano (si no, el clic del castillo
    // puede caer sobre el trazo que se está redibujando y no llega al muro).
    await expect(revestimientos.locator('[data-revestimiento]')).toHaveCount(0);

    // --- Castillos (D-645, tanda 3): solo en un muro «con cadena»; restan de los m² del muro -------------------------------
    const vanos = async () => llamarApi<{ tipo: string; alto_m: string }[]>(request, 'control', 'GET', `/trazos/${muroId}/vanos`);
    const medida = async () => Number(((await trazos())[0]!.properties.enlaces as { cantidad: string }[])[0]!.cantidad);
    const antes = await medida();
    await barra.getByRole('button', { name: /^Vano/ }).click();
    const opcionesVano = page.getByRole('region', { name: 'Opciones del vano' });
    await opcionesVano.getByRole('button', { name: 'Castillo' }).click();
    await pulsarMarca(page, page.locator('.visor__trazo').first(), { fx: 0.7 });
    await expect(page.getByText(/se colocan en un muro/)).toBeVisible(); // el muro sigue siendo tabique
    expect((await vanos()).length).toBe(0);
    expect(await medida()).toBeCloseTo(antes, 4);

    // Se cambia el muro a «con cadena» en su detalle y ahora sí se coloca.
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await pulsarMarca(page, page.locator('.visor__trazo').first(), { fx: 0.3 });
    await page.getByRole('group', { name: 'Tipo de muro' }).last().getByRole('button', { name: 'Con cadena' }).click();
    await expect.poll(async () => (await trazos())[0]!.properties.muro_tipo).toBe('con_cadena');
    await barra.getByRole('button', { name: /^Vano/ }).click();
    await pulsarMarca(page, page.locator('.visor__trazo').first(), { fx: 0.7 });
    await expect.poll(async () => (await vanos()).length).toBe(1);
    const colocado = (await vanos())[0]!;
    expect(colocado.tipo).toBe('castillo');
    expect(Number(colocado.alto_m)).toBeCloseTo(3, 3); // sube lo alto del muro: la altura estándar del driver con que nació (3.00 m)
    await expect.poll(medida).toBeLessThan(antes); // y resta de los m² del muro
  });
});
