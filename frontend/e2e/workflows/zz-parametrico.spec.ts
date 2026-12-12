import { entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * La pestaña Paramétrico: drivers (global, por obra, mixto). El enlace de ranuras por obra se retiró (fase 1.3): el concepto vive en el elemento.
 *
 *  0. Las tres secciones: drivers, tasas y ensambles aprendidos, crecimiento por espacios.
 *  1. La tabla trae los 14 drivers; un driver fijo no se ajusta por obra.
 *  2. Control de obra ajusta la altura estándar de SU obra: el vigente y el origen cambian, el global no; vaciar el campo la devuelve al global.
 *  3. Cambiar un driver global lo guarda (y se restaura al final: la organización es compartida por todos los specs).
 *  4. Ya no hay enlace de ranuras: ni la tabla ni el formulario, y el endpoint no existe.
 *  5. Costos también edita los drivers; el residente no (la API responde 403).
 */

interface Driver {
  clave: string;
  valor_global: string;
  valor_obra: string | null;
  valor_vigente: string;
  origen: string;
  modo: string;
}
test.describe('Cuantificador · pestaña Paramétrico', () => {
  test.setTimeout(150_000);

  test('drivers por obra, sin enlace de ranuras, con sus permisos', async ({ page, browser, request }) => {
    const clave = `PAR-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Paramétrico',
      archivo_url: 'planos/parametrico.dwg',
    });
    const drivers = async () =>
      Object.fromEntries((await llamarApi<Driver[]>(request, 'control', 'GET', `/obras/${obra.id}/drivers`)).map((d) => [d.clave, d]));

    const url = `/cuantificador?obra=${obra.id}&plano=${plano.id}`;
    await entrarComo(page, 'control');
    await page.goto(url);
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Paramétrico/ }).click();
    const area = page.locator('#area-parametrico');
    const tabla = area.getByRole('table', { name: 'Drivers del Paramétrico' });

    // --- 0. Los tres papeles: drivers, tasas aprendidas (lectura) y crecimiento por espacios (aún no) ---------------------
    await expect(area.getByRole('heading', { name: 'Drivers' })).toBeVisible();
    await expect(area.getByRole('heading', { name: 'Tasas y ensambles aprendidos' })).toBeVisible();
    await expect(area.getByTestId('parametrico-crecimiento')).toContainText('Aún no disponible');

    // --- 1. Los drivers -------------------------------------------------------------------------------------------------
    await expect(tabla.locator('tr[data-driver]')).toHaveCount(14);
    const escarpio = tabla.locator('tr[data-driver="escarpio_minimo"]');
    await expect(escarpio.getByLabel(/^Valor de la obra para/)).toBeDisabled();
    await expect(escarpio.getByText('por confirmar', { exact: true })).toBeVisible();

    // --- 2. El ajuste de la obra ----------------------------------------------------------------------------------------
    const altura = tabla.locator('tr[data-driver="altura_estandar"]');
    const global = (await drivers()).altura_estandar!.valor_global;
    await expect(altura.locator('[data-vigente]')).toHaveText(global);
    await altura.getByLabel(/^Valor de la obra para/).fill('2.6');
    await altura.getByLabel(/^Valor de la obra para/).press('Enter');
    await expect(altura.locator('[data-vigente]')).toHaveText('2.6');
    await expect(altura.getByText('obra', { exact: true })).toBeVisible();
    const ajustada = (await drivers()).altura_estandar!;
    expect([ajustada.valor_obra, ajustada.valor_vigente, ajustada.origen, ajustada.valor_global]).toEqual(['2.6', '2.6', 'obra', global]);
    await altura.getByLabel(/^Valor de la obra para/).fill('');
    await altura.getByLabel(/^Valor de la obra para/).press('Enter');
    await expect(altura.locator('[data-vigente]')).toHaveText(global);
    expect((await drivers()).altura_estandar!.valor_obra).toBeNull();

    // --- 3. Un driver global (y se restaura) -----------------------------------------------------------------------------
    const puntas = tabla.locator('tr[data-driver="puntas_armex_cm"]');
    const antes = (await drivers()).puntas_armex_cm!.valor_global;
    try {
      await puntas.getByLabel(/^Valor global de/).fill('55');
      await puntas.getByLabel(/^Valor global de/).press('Enter');
      await expect.poll(async () => (await drivers()).puntas_armex_cm!.valor_global).toBe('55');
      await expect(puntas.locator('[data-vigente]')).toHaveText('55');
    } finally {
      await llamarApi(request, 'control', 'PUT', '/drivers/puntas_armex_cm', { valor: antes });
    }
    expect((await drivers()).puntas_armex_cm!.valor_global).toBe(antes);

    // --- 4. El concepto vive en el elemento: no hay enlace de ranuras por obra -------------------------------------------------
    await expect(area.getByRole('table', { name: 'Enlaces de ranura de la obra' })).toHaveCount(0);
    await expect(area.getByRole('group', { name: 'Enlazar una ranura' })).toHaveCount(0);
    expect((await solicitarApi(request, 'control', 'GET', `/obras/${obra.id}/enlaces-de-ranura`)).status()).toBe(404);

    // --- 5. Costos también edita; el residente no ------------------------------------------------------------------------
    const costos = await browser.newPage();
    await entrarComo(costos, 'costos');
    await costos.goto(url);
    await costos.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Paramétrico/ }).click();
    const areaCostos = costos.locator('#area-parametrico');
    await expect(areaCostos.locator('tr[data-driver="altura_estandar"]').getByLabel(/^Valor de la obra para/)).toBeEnabled();
    await costos.close();

    const residente = await solicitarApi(request, 'residente', 'PUT', '/drivers/altura_estandar', { valor: '2' });
    expect(residente.status()).toBe(403);
  });
});
