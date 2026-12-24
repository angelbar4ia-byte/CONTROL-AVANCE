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
  });
});
