import { cajaEstable, entrarComo, expect, llamarApi, pulsarMarca, test } from '../infraestructura';

/**
 * El artefacto general (A2): se arma desde una rama del presupuesto, Control de obra le pone clave y lo valida, dos clics en el plano ponen dos,
 * a uno se le quita un elemento y Ctrl+Z quita el último.
 *
 * Rango de alto de castillo reservado: 42.0 (no crea elementos: no lo usa).
 */

interface Partida {
  nodo_id: string;
  cantidad_medida: string | number | null;
}

test.describe('Cuantificador · Artefacto general', () => {
  test.setTimeout(150_000);

  test('desde una rama: validar, poner dos con dos clics, quitar un elemento de uno y deshacer', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `GEN-${sufijo}`,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Exteriores',
      archivo_url: 'planos/exteriores.dwg',
    });
    const nombre = `Cimentación ${sufijo}`;
    const medido = async (): Promise<number[]> =>
      (await llamarApi<Partida[]>(request, 'control', 'GET', `/obras/${obra.id}/cuantificacion`))
        .map((p) => Number(p.cantidad_medida ?? 0))
        .filter((n) => n !== 0)
        .sort((x, y) => x - y);

    await page.setViewportSize({ width: 1440, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    const pestanas = page.getByRole('tablist', { name: 'Panel lateral' });
    await pestanas.getByRole('tab', { name: /^Artefacto/ }).click();

    // --- 1. Desde la rama sale el borrador, con las cantidades del presupuesto ----------------------------------------------
    await page.getByRole('button', { name: 'Desde una rama del presupuesto' }).click();
    await page.getByRole('list', { name: 'Ramas del presupuesto' }).getByRole('button', { name: /^Cimentación\s*3 conceptos/ }).first().click();
    const editor = page.getByTestId('editor-de-artefacto');
    await expect(editor.getByTestId('elemento-del-artefacto')).toHaveCount(3);
    const cantidades = (await editor.getByRole('spinbutton', { name: /^Cuánto de/ }).evaluateAll((es) => es.map((e) => Number((e as HTMLInputElement).value)))).sort(
      (x, y) => x - y,
    );
    await editor.getByLabel('Nombre', { exact: true }).fill(nombre);
    await editor.getByLabel('Clave', { exact: true }).fill(`AG-${sufijo}`);
    await editor.getByRole('button', { name: 'Guardar' }).click();
    await expect(editor.getByText('Guardado.')).toBeVisible();
    await expect(editor.getByTestId('total-del-artefacto')).toContainText('$');
    page.on('dialog', (d) => void d.accept());
    await editor.getByRole('button', { name: 'Validar como Control de obra' }).click();
    await expect(editor.getByText('Validado', { exact: true })).toBeVisible();

    // --- 2. Dos clics en el plano ponen dos, sin ventana -----------------------------------------------------------------------
    await pestanas.getByRole('tab', { name: /^Presupuesto/ }).click();
    await page.getByRole('button', { name: `Trazar con el artefacto ${nombre}` }).click();
    await expect(page.getByTestId('trazando-con')).toContainText(`«${nombre}» · 0 puestos`);
    const caja = await cajaEstable(page, page.locator('svg.visor'));
    await page.mouse.click(caja.x + caja.width * 0.35, caja.y + caja.height * 0.4);
    await expect(page.getByTestId('trazando-con')).toContainText('1 puesto');
    await expect(page.getByTestId('marca-de-artefacto')).toHaveCount(1);
    const otra = await cajaEstable(page, page.locator('svg.visor'));
    await page.mouse.click(otra.x + otra.width * 0.65, otra.y + otra.height * 0.6);
    await expect(page.getByTestId('trazando-con')).toContainText('2 puestos');
    await expect(page.getByTestId('marca-de-artefacto')).toHaveCount(2);
    await expect.poll(medido).toEqual(cantidades.map((c) => c * 2));

    // --- 3. A uno se le quita un elemento ----------------------------------------------------------------------------------------
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('trazando-con')).toHaveCount(0);
    await pulsarMarca(page, page.getByTestId('marca-de-artefacto').first().locator('circle'));
    const puesto = page.getByTestId('artefacto-colocado');
    await expect(puesto).toContainText(nombre);
    await expect(puesto.getByRole('checkbox')).toHaveCount(3);
    await puesto.getByRole('checkbox').first().uncheck();
    await expect(puesto.getByRole('checkbox').first()).not.toBeChecked();
    await expect.poll(async () => (await medido()).reduce((s, n) => s + n, 0)).toBeLessThan(cantidades.reduce((s, n) => s + n * 2, 0));
    const trasQuitar = (await medido()).reduce((s, n) => s + n, 0);

    // --- 4. Ctrl+Z quita el último que se puso -------------------------------------------------------------------------------------
    await page.keyboard.press('Control+z');
    await expect(page.getByTestId('marca-de-artefacto')).toHaveCount(1);
    await expect.poll(async () => (await medido()).reduce((s, n) => s + n, 0)).toBeLessThan(trasQuitar);

    // --- 5. Borrar el artefacto y deshacer lo devuelve contando; rehacer lo vuelve a borrar --------------------------------------
    const marcas = page.getByTestId('marca-de-artefacto');
    const conUno = await medido();
    const elegir = async () => {
      await page.getByRole('region', { name: 'Paletas de herramientas' }).getByRole('button', { name: 'Seleccionar', exact: true }).click();
      await pulsarMarca(page, marcas.first().locator('circle'));
      await expect(page.getByTestId('artefacto-colocado')).toBeVisible();
    };
    await elegir();
    await page.keyboard.press('Delete');
    await page.locator('button.btn--danger', { hasText: /Borrar/ }).click();
    await expect(marcas).toHaveCount(0);
    await expect.poll(medido).toEqual([]);
    await page.keyboard.press('Control+z');
    await expect(marcas).toHaveCount(1);
    await expect.poll(medido).toEqual(conUno);
    await page.keyboard.press('Control+y');
    await expect(marcas).toHaveCount(0);
    await expect.poll(medido).toEqual([]);
    await page.keyboard.press('Control+z');
    await expect(marcas).toHaveCount(1);
    await expect.poll(medido).toEqual(conUno);

    // --- 6. «Copiar en lote» dos veces: son tres, y los tres cuentan --------------------------------------------------------------
    await elegir();
    await page.getByRole('region', { name: 'Paletas de herramientas' }).getByRole('button', { name: 'Copiar en lote', exact: true }).click();
    for (const [i, fx] of [0.55, 0.8].entries()) {
      const c = await cajaEstable(page, page.locator('svg.visor'));
      await page.mouse.click(c.x + c.width * fx, c.y + c.height * 0.7);
      await expect(marcas).toHaveCount(i + 2);
    }
    const tres = conUno.map((n) => Math.round(n * 3 * 1e6) / 1e6);
    await expect.poll(async () => (await medido()).map((n) => Math.round(n * 1e6) / 1e6)).toEqual(tres);
    await page.keyboard.press('Escape');
  });

  test('en una puerta: ponerlo, cambiarlo por otro y deshacer con Ctrl+Z', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `GEP-${sufijo}`,
    });
    const [actividad] = await llamarApi<{ concepto_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Puertas', archivo_url: 'planos/puertas.dwg' });
    const nombres = [`Marco ${sufijo}`, `Forro ${sufijo}`];
    for (const [i, nombre] of nombres.entries()) {
      const a = await llamarApi<{ id: string }>(request, 'control', 'POST', '/artefactos', {
        nombre,
        forma: 'vano',
        clave: `AV${i}-${sufijo}`,
        elementos: [{ regla: 'por_metro_de_ancho', cantidad: '1', conceptos: [{ concepto_id: actividad!.concepto_id }] }],
      });
      await llamarApi(request, 'control', 'POST', `/artefactos/${a.id}/validacion`, { aceptar_avisos: true });
    }
    const puestos = async (): Promise<string[]> =>
      (await llamarApi<{ artefacto_id: string }[]>(request, 'control', 'GET', `/planos/${plano.id}/artefactos`)).map((p) => p.artefacto_id);

    await page.setViewportSize({ width: 1440, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    await barra.getByRole('button', { name: 'Trazar muro', exact: true }).click();
    await page.getByRole('region', { name: 'Opciones de la línea' }).getByRole('button', { name: '0.15 m' }).click();
    const caja = await cajaEstable(page, page.locator('svg.visor'));
    await page.mouse.click(caja.x + caja.width * 0.62, caja.y + caja.height * 0.7);
    await page.mouse.click(caja.x + caja.width * 0.9, caja.y + caja.height * 0.7);
    const tramos = async () =>
      (await llamarApi<{ tramos: { trazo_id: string }[] }>(request, 'control', 'GET', `/planos/${plano.id}/red-de-muros?version_plano=1`)).tramos;
    await expect.poll(async () => (await tramos()).length).toBe(1);
    await page.keyboard.press('Escape');
    await page.keyboard.press('g');
    await page.getByRole('region', { name: 'Opciones del vano' }).getByRole('button', { name: /^P-01/ }).click();
    await pulsarMarca(page, page.locator('.visor__trazo').first(), { fx: 0.5 });
    await expect(page.locator('[data-vano-id]')).toHaveCount(1);
    await page.keyboard.press('Escape');

    const pestanas = page.getByRole('tablist', { name: 'Panel lateral' });
    const zona = page.locator('[data-vano-id] .visor__vano-zona');
    const ponerEnLaPuerta = async (nombre: string) => {
      await pestanas.getByRole('tab', { name: /^Presupuesto/ }).click();
      await page.getByRole('button', { name: `Trazar con el artefacto ${nombre}` }).click();
      await expect(page.getByTestId('trazando-con')).toContainText(`«${nombre}»`);
      await pulsarMarca(page, zona);
      await expect(page.getByText('Artefacto puesto en la puerta o ventana.')).toBeVisible();
      // Ese aviso es igual las dos veces: «Deshacer» dice cuál fue el último.
      await expect(page.getByRole('button', { name: 'Deshacer', exact: true })).toHaveAttribute('title', new RegExp(`^Deshacer: ${nombre} `));
      await page.keyboard.press('Escape');
      await expect(page.getByTestId('trazando-con')).toHaveCount(0);
    };
    await ponerEnLaPuerta(nombres[0]!);
    await expect.poll(async () => (await puestos()).length).toBe(1);
    const [primero] = await puestos();
    await ponerEnLaPuerta(nombres[1]!);
    await expect.poll(puestos).not.toEqual([primero]);
    const [segundo] = await puestos();

    // Mientras deshace o rehace, la pantalla ignora la tecla, y el servidor tiene el cambio antes de que ella acabe: su aviso dice cuándo seguir.
    const aviso = page.getByRole('status');
    await page.keyboard.press('Control+z'); // vuelve el que había
    await expect.poll(puestos).toEqual([primero]);
    await expect(aviso).toContainText(`Deshecho: ${nombres[1]}`);
    await page.keyboard.press('Control+z'); // y la puerta queda sin artefacto
    await expect.poll(puestos).toEqual([]);
    await expect(aviso).toContainText(`Deshecho: ${nombres[0]}`);
    await page.keyboard.press('Control+y');
    await expect.poll(puestos).toEqual([primero]);
    await expect(aviso).toContainText(`Rehecho: ${nombres[0]}`);
    await page.keyboard.press('Control+y');
    await expect.poll(puestos).toEqual([segundo]);
  });
});
