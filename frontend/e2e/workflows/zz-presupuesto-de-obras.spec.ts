import { readFile } from 'node:fs/promises';

import { entrarComo, expect, test } from '../infraestructura';

/**
 * Presupuesto de obras: el comparativo y sus herramientas, sobre la obra que siembra `semilla.sql`.
 *
 *  1. Una obra con 20 % más volumen que su presupuesto sale como **sobre costo**, aunque su destajo sea menor que el precio presupuestado.
 *  2. Buscar, filtrar y exportar la lista.
 *  3. «Medir» deja elegir cuál cuando el concepto está en dos niveles.
 *  4. Las partidas por nivel y etapa, con búsqueda y exportación.
 *  5. El historial dice qué cambió; al usar la versión nueva la obra deja de desviarse.
 */

test('Presupuesto de obras: sobrecosto real, herramientas, partidas y versiones', async ({ page }) => {
  test.setTimeout(90_000);
  const clave = 'OBRA-PRESUPUESTO';
  await entrarComo(page, 'control');
  await page.goto('/presupuesto');

  // --- 1 y 2. La lista ---------------------------------------------------------------------------
  await page.getByLabel('Buscar obra').fill('presupuesto cas-pre');
  await page.getByLabel('Proyecto', { exact: true }).selectOption({ label: 'PROY-E2E' });
  const fila = page.getByRole('row', { name: new RegExp(`^${clave}`) });
  await expect(page.locator('tbody tr')).toHaveCount(1);
  await expect(fila).toContainText('Sobre costo');
  await expect(fila).toContainText('+20.0 %');
  await expect(fila).toContainText('Hay versión nueva');

  const descarga = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Exportar CSV' }).click();
  const csv = await readFile((await (await descarga).path())!, 'utf8');
  expect(csv).toContain(`${clave},PROY-E2E,CLU-E2E,CAS-PRE-E2E,1,100,12000,12000,14400,2400,20,Sobre costo,9000,9000,0`);

  // --- 3. «Medir» con el concepto en dos niveles ---------------------------------------------------
  await fila.getByRole('button', { name: 'Abrir' }).click();
  const panel = page.getByRole('dialog', { name: clave });
  await expect(panel.getByLabel('Medir E2E-EXC').locator('option')).toHaveText([
    'Medir…',
    'Planta baja · Cimentación',
    'Planta alta de presupuesto · Cimentación',
  ]);

  // --- 4. Partidas ---------------------------------------------------------------------------------
  await panel.getByRole('tab', { name: 'Partidas' }).click();
  await expect(panel.getByText('Planta baja · Cimentación')).toBeVisible();
  await panel.getByLabel('Buscar en las partidas').fill('planta alta');
  await expect(panel.getByText('1 de 2 partidas')).toBeVisible();
  await expect(panel.getByText('Planta baja · Cimentación')).toHaveCount(0);

  // --- 5. Versiones ----------------------------------------------------------------------------------
  await panel.getByRole('tab', { name: 'Versiones' }).click();
  const v2 = panel.getByRole('region', { name: 'Versión 2' });
  await v2.getByRole('button', { name: 'Ver cambios' }).click();
  await expect(v2.getByRole('row', { name: /Excavación de cepas/ })).toContainText('Cambió la cantidad');
  await v2.getByRole('button', { name: 'Usar en esta obra' }).click();
  await expect(v2.getByText('La de esta obra')).toBeVisible();
  await expect(panel.getByText('Presupuestado (versión 2)')).toBeVisible();
  await panel.getByRole('button', { name: 'Cerrar' }).last().click();
  await expect(fila).toContainText('En rango');
  await expect(fila).not.toContainText('Hay versión nueva');
});
