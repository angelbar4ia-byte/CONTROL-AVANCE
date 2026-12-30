import { readFile } from 'node:fs/promises';

import { entrarComo, expect, test } from '../infraestructura';

/**
 * Catálogo global, con el concepto propio que siembra `semilla.sql` (E2E-CGL, $390.00 con su matriz).
 *
 *  1. Costos cambia la matriz y la manda a autorizar: el precio que rige no se mueve.
 *  2. Control de obra ve qué cambió y la devuelve; Costos corrige y la vuelve a mandar.
 *  3. Control de obra autoriza: rige el precio nuevo y la versión 1 conserva su matriz.
 *  4. Proyectos entra directo al catálogo, lo ve y no puede cambiarlo.
 */

const CLAVE = 'E2E-CGL';

test('Catálogo global: Costos prepara, Control de obra autoriza y Proyectos consulta', async ({ browser }) => {
  test.setTimeout(60_000);
  const abrir = async (rol: 'costos' | 'control' | 'proyectos') => {
    const page = await (await browser.newContext()).newPage();
    await entrarComo(page, rol);
    if (rol !== 'proyectos') await page.goto('/catalogo-global');
    await expect(page.getByRole('heading', { name: 'Catálogo global' })).toBeVisible();
    await page.getByLabel('Buscar concepto').fill(CLAVE);
    const fila = page.getByRole('row', { name: new RegExp(`^${CLAVE}`) });
    await expect(page.getByRole('table', { name: 'Conceptos del catálogo' }).locator('tbody tr')).toHaveCount(1);
    return { page, fila, panel: page.getByRole('dialog', { name: CLAVE }) };
  };

  // --- 1. Costos ----------------------------------------------------------------------------------
  const costos = await abrir('costos');
  await expect(costos.fila).toContainText('$390.00');
  await expect(costos.fila).toContainText('Al día');
  await costos.fila.getByRole('button', { name: `Abrir ${CLAVE}` }).click();
  await costos.panel.getByRole('button', { name: 'Preparar un precio nuevo' }).click();
  await costos.panel.getByLabel('Costo de CGI-BLO').fill('30');
  await expect(costos.panel.getByText('$510.00')).toBeVisible();
  await costos.panel.getByLabel('Por qué cambia').fill('subió el block');
  await costos.panel.getByRole('button', { name: 'Mandar a autorizar' }).click();
  await expect(costos.panel.getByText('Se mandó a Control de obra')).toBeVisible();
  await expect(costos.panel.getByRole('button', { name: 'Autorizar', exact: true })).toHaveCount(0);
  await expect(costos.fila).toContainText('$390.00');
  await expect(costos.fila).toContainText('Por autorizar');

  // --- 2. Control de obra devuelve ----------------------------------------------------------------
  const control = await abrir('control');
  await control.fila.getByRole('button', { name: `Abrir ${CLAVE}` }).click();
  const propuesta = control.panel.getByRole('region', { name: 'Versión 2' });
  await expect(propuesta.getByLabel('Cambios contra la principal')).toContainText('CGI-BLO: costo $20.00 → $30.00');
  await expect(propuesta).toContainText('+30.8 % contra la principal');
  await propuesta.getByRole('button', { name: 'Devolver' }).click();
  await propuesta.getByLabel('Qué hay que corregir').fill('el block está en 25');
  await propuesta.getByRole('button', { name: 'Devolver a Costos' }).click();
  await expect(control.panel.getByText('Versión 2 devuelta a Costos.')).toBeVisible();

  await costos.page.reload();
  const devuelta = costos.panel.getByRole('region', { name: 'Versión 2' });
  await expect(devuelta).toContainText('el block está en 25');
  await devuelta.getByRole('button', { name: 'Preparar el precio' }).click();
  await costos.panel.getByLabel('Costo de CGI-BLO').fill('25');
  await costos.panel.getByRole('button', { name: 'Mandar a autorizar' }).click();
  await expect(costos.panel.getByText('Se mandó a Control de obra')).toBeVisible();

  // --- 3. Control de obra autoriza ----------------------------------------------------------------
  await control.page.reload();
  await propuesta.getByRole('button', { name: 'Autorizar', exact: true }).click();
  await expect(control.panel.getByText('Versión 2 autorizada.')).toBeVisible();
  await expect(propuesta).toContainText('Principal');
  await expect(propuesta).toContainText('$450.00');
  const anterior = control.panel.getByRole('region', { name: 'Versión 1' });
  await expect(anterior.getByRole('row', { name: /CGI-BLO/ })).toContainText('$240.00');

  // --- 4. Proyectos consulta ----------------------------------------------------------------------
  const proyectos = await abrir('proyectos');
  await expect(proyectos.fila).toContainText('$450.00');
  const descarga = proyectos.page.waitForEvent('download');
  await proyectos.page.getByRole('button', { name: 'Exportar CSV' }).click();
  expect(await readFile((await (await descarga).path())!, 'utf8')).toContain(`${CLAVE},Muro del catálogo global`);
  await proyectos.fila.getByRole('button', { name: `Abrir ${CLAVE}` }).click();
  await expect(proyectos.panel.getByRole('region', { name: 'Versión 2' })).toBeVisible();
  await expect(proyectos.panel.getByRole('button', { name: /Preparar|Autorizar|Retirar|Usar como/ })).toHaveCount(0);
});
