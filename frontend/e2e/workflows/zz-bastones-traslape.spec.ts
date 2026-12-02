import { entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, test } from '../infraestructura';

/**
 * Bastones E2, E3 y E4 (traslape, escalones nuevos y alambre de amarre) en la pestaña Elementos. Rango E2E reservado: 20.0 (el spec no crea castillos).
 *
 *  1. E2: un bastón de 7 m (más de 6 m) lleva un traslape de 40 diámetros: aparece el chip del traslape y el aviso, y se suma a la cantidad. Uno de 6 m o menos no lo lleva.
 *  2. E4: el alambre de amarre sale por fórmula (kg de acero × factor); el factor es editable y se recalcula; el factor sin tocar no cambia lo que ya había.
 *  3. E3: Costos propone en lote los escalones nuevos (largos que el catálogo no trae) y se omiten los que ya trae; solo Control de obra autoriza.
 */

const ROLES = ['control', 'costos'] as const;

test.describe('Cuantificador · bastones: traslape, escalones nuevos y alambre', () => {
  test.skip(!hayRoles(...ROLES), motivoSinRoles(...ROLES));
  test.setTimeout(150_000);

  test('traslape de más de 6 m, alambre por fórmula editable y escalones nuevos propuestos en lote', async ({ page, browser, request }) => {
    // Largos rectos únicos por corrida (enteros: la clave provisional redondea): las propuestas son idempotentes por clave y el spec se repite.
    const unico = Date.now() % 900;
    const largoA = 1000 + unico;
    const largoB = 2000 + unico;
    const clave = `BTR-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Bastones traslape',
      archivo_url: 'planos/bastones-traslape.dwg',
    });
    const url = `/cuantificador?obra=${obra.id}&plano=${plano.id}`;
    await entrarComo(page, 'control');
    await page.goto(url);
    const pestanas = page.getByRole('tablist', { name: 'Panel lateral' });
    await pestanas.getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca.getByRole('button', { name: 'Expandir todo' }).click();
    await biblioteca.getByRole('button', { name: /^BA-1\b/ }).click();
    const baston = page.getByRole('region', { name: 'Elementos', exact: true }).getByRole('article', { name: /BA-1/ });

    // --- 1. E2: traslape de más de 6 m ----------------------------------------------------------------------------------------
    await baston.getByLabel('Longitud de trazo').fill('4');
    await baston.getByLabel('Separación en centímetros').fill('40');
    await baston.getByLabel('Largo del bastón en centímetros').fill('600');
    await expect(baston.getByTestId('baston-piezas')).toContainText('11 bastones');
    await expect(baston.getByTestId('baston-traslape')).toHaveCount(0);
    await baston.getByLabel('Largo del bastón en centímetros').fill('700');
    await expect(baston.getByTestId('baston-traslape')).toContainText('Traslape 1 × 38.10 cm (40 diám.) por bastón: +4.19 m');
    await expect(baston.getByRole('list', { name: 'Advertencias' })).toContainText('pasa de 6 m');
    await expect(baston.getByTestId('baston-corte')).toContainText('2 × 4.0 m');

    // --- 2. E4: alambre de amarre por fórmula editable ---------------------------------------------------------------------------
    const formula = baston.getByTestId('baston-alambre-formula');
    await expect(formula).toContainText('× 0.050 =');
    await expect(formula).toContainText('ACE-00001');
    await expect(baston.getByTestId('baston-alambre')).toContainText('por confirmar');
    const antes = await baston.getByTestId('baston-alambre-chip').innerText();
    await baston.getByLabel('Alambre de amarre en kilos por kilo de acero').fill('0');
    await expect(baston.getByTestId('baston-alambre-chip')).toContainText('0.00 kg');
    await baston.getByLabel('Alambre de amarre en kilos por kilo de acero').fill('0.05');
    await expect(baston.getByTestId('baston-alambre-chip')).toHaveText(antes);
    // El bastón que ya estaba no cambia: la conciliación con el catálogo conserva el alambre como «solo en el catálogo».
    await baston.getByLabel('Separación en centímetros').fill('25');
    await baston.getByLabel('Largo del bastón en centímetros').fill('142.86');
    await expect(baston.locator('[data-conciliacion="AUX-02010"] tr[data-insumo="ACE-00001"]')).toHaveAttribute('data-marca', 'solo_catalogo');
    await expect(baston.getByTestId('baston-traslape')).toHaveCount(0);

    // --- 3. E3: Costos propone los escalones nuevos en lote; Control de obra autoriza -----------------------------------------------
    const costos = await browser.newPage();
    await entrarComo(costos, 'costos');
    await costos.goto(url);
    await costos.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const bibCostos = costos.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await bibCostos.getByRole('button', { name: 'Expandir todo' }).click();
    await bibCostos.getByRole('button', { name: /^BA-1\b/ }).click();
    const bastonCostos = costos.getByRole('region', { name: 'Elementos', exact: true }).getByRole('article', { name: /BA-1/ });
    await bastonCostos.getByLabel('Separación en centímetros').fill('25');
    // 120 cm rectos @25 ya está en el catálogo (AUX-02010): se omite; los otros dos se proponen.
    await bastonCostos.getByLabel('Largos rectos nuevos en centímetros').fill(`${largoA}, ${largoB}, 120`);
    await expect(bastonCostos.getByRole('button', { name: 'Autorizar' })).toHaveCount(0);
    await bastonCostos.getByRole('button', { name: 'Proponer escalones nuevos' }).click();
    await expect(bastonCostos.getByTestId('baston-aviso')).toContainText('2 escalón(es) propuesto(s), 0 ya propuesto(s), 1 ya en el catálogo');
    await expect(bastonCostos.locator(`[data-propuesta="AUX-B3-${largoA}-25"]`)).toContainText('Pendiente');
    await expect(bastonCostos.locator(`[data-propuesta="AUX-B3-${largoB}-25"]`)).toContainText('Concepto nuevo');
    await bastonCostos.getByRole('button', { name: 'Proponer escalones nuevos' }).click();
    await expect(bastonCostos.getByTestId('baston-aviso')).toContainText('0 escalón(es) propuesto(s), 2 ya propuesto(s)');
    await costos.close();

    await page.reload();
    await pestanas.getByRole('tab', { name: /^Elementos/ }).click();
    await biblioteca.getByRole('button', { name: 'Expandir todo' }).click();
    await biblioteca.getByRole('button', { name: /^BA-1\b/ }).click();
    const nuevo = page.getByRole('region', { name: 'Elementos', exact: true }).getByRole('article', { name: /BA-1/ }).locator(`[data-propuesta="AUX-B3-${largoA}-25"]`);
    await nuevo.getByRole('button', { name: 'Autorizar' }).click();
    await expect(nuevo).toContainText('versión 1');
  });
});
