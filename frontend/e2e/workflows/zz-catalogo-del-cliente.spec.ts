import { readFile } from 'node:fs/promises';

import type { Locator, Page } from '@playwright/test';

import { entrarComo, expect, test } from '../infraestructura';
import { partesDelXlsx, xlsxCon } from '../soporte/xlsx';

/**
 * Del Excel de un cliente a su mismo Excel con precios, con el rol Proyectos y sin recargar la página.
 *
 *  1. Sube su lista: lo idéntico al catálogo se liga solo, lo parecido lo decide una persona, lo que no tenemos entra fuera de catálogo y lo
 *     que no se pudo leer se dice.
 *  2. La hoja conserva el orden, las claves y las palabras del cliente.
 *  3. La cotiza y le devuelve su Excel: los precios van en columnas nuevas, junto a lo que él escribió.
 *  4. Baja el análisis de toda la hoja, el de un renglón y el de la versión en el catálogo global.
 *
 * El precio de E2E-CGL cambia en `zz-catalogo-global.spec.ts` y el de E2E-HSP, en `zz-hoja-de-presupuesto.spec.ts`: aquí no se comprueban.
 */

const LISTA = xlsxCon([
  ['CATÁLOGO DE CONCEPTOS'],
  ['Clave', 'Descripción', 'Unidad', 'Cantidad'],
  ['A', 'OBRA CIVIL'],
  ['A.1', 'MURO DEL CATÁLOGO GLOBAL.', 'M²', 120.5],
  ['A.2', 'Suministro de pérgola con el precio de la lista, incluye: materiales y mano de obra', 'M2', 8],
  ['A.3', 'Fuente de cantera labrada', 'M2', 1],
  ['A.4', 'Banca de concreto', '', 4],
]);

/** Baja el Excel y regresa su nombre y todo su texto. */
async function bajarExcel(page: Page, donde: Locator): Promise<{ nombre: string; texto: string }> {
  const [descarga] = await Promise.all([page.waitForEvent('download'), donde.getByRole('button', { name: 'Descargar Excel' }).click()]);
  const partes = partesDelXlsx(await readFile((await descarga.path())!));
  return { nombre: descarga.suggestedFilename(), texto: [...partes.values()].join('\n') };
}

test('Presupuesto a un cliente: su catálogo en Excel y el análisis de los precios', async ({ page }) => {
  test.setTimeout(60_000);
  await entrarComo(page, 'proyectos');

  // --- 1. La lista del cliente ------------------------------------------------------------------------
  await page.getByRole('link', { name: 'Presupuestos a clientes' }).click();
  await page.getByRole('button', { name: 'Nuevo presupuesto' }).click();
  const alta = page.getByRole('dialog', { name: 'Nuevo presupuesto' });
  await alta.getByLabel('Cliente (opcional)').fill('Municipio de San Miguel');
  await alta.getByLabel('Empezar').selectOption('catalogo');
  await alta.getByRole('button', { name: 'Elegir el Excel' }).click();
  await page.getByLabel('Excel del cliente').setInputFiles({
    name: 'Clínica rural.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: LISTA,
  });

  await expect(page.getByRole('tab', { name: 'Todos (3)' })).toBeVisible();
  await expect(page.getByRole('tab', { name: 'Ligados (1)' })).toBeVisible();
  await expect(page.getByRole('row', { name: 'Fila 4' })).toContainText(/E2E-CGL.*El mismo texto/);
  await expect(page.getByRole('row', { name: 'Fila 6' })).toContainText('Fuera de catálogo');
  await expect(page.getByRole('alert')).toContainText('Un concepto no se pudo leer');
  await page.getByRole('button', { name: 'Ver por qué' }).click();
  await expect(page.getByRole('row', { name: /Banca de concreto/ })).toContainText('Falta la unidad');
  await page.getByRole('tab', { name: 'Por revisar (1)' }).click();
  await page.getByRole('button', { name: 'La fila 5 es E2E-HSP' }).click();
  await expect(page.getByRole('tab', { name: 'Ligados (2)' })).toBeVisible();

  // --- 2. La hoja ---------------------------------------------------------------------------------------
  await expect(page.getByLabel('Nombre')).toHaveValue('Clínica rural');
  await page.getByRole('button', { name: 'Crear presupuesto' }).click();
  await expect(page.getByRole('heading', { name: 'Clínica rural' })).toBeVisible();
  await expect(page.getByLabel('Cantidad de E2E-CGL')).toHaveValue('120.5');
  await expect(page.getByRole('row', { name: '1.1 E2E-CGL' })).toContainText('Cliente: A.1 · MURO DEL CATÁLOGO GLOBAL.');
  await expect(page.getByRole('row', { name: '1.2 E2E-HSP' })).toContainText('Cliente: A.2 · Suministro de pérgola');
  await expect(page.getByRole('row', { name: '1.3 Fuente de cantera labrada' })).toContainText('Sin precio');

  // --- 3. Su Excel con precios --------------------------------------------------------------------------
  // Lo que no tiene precio no se cotiza con cantidad; E2E-HSP lo tiene o no según qué recorrido corrió antes.
  for (const cual of ['Fuente de cantera labrada', 'E2E-HSP']) {
    await page.getByLabel(`Cantidad de ${cual}`).fill('0');
    await page.getByLabel(`Cantidad de ${cual}`).press('Enter');
    await expect(page.getByLabel(`Cantidad de ${cual}`)).toHaveValue('0');
  }
  await page.getByRole('tab', { name: 'Cotizaciones' }).click();
  await page.getByRole('button', { name: 'Emitir cotización' }).click();
  await page.getByRole('dialog', { name: 'Emitir cotización' }).getByRole('button', { name: 'Emitir', exact: true }).click();
  await page.getByRole('button', { name: /^En su Excel: COT-/ }).click();
  const suyo = page.getByRole('dialog', { name: /en el Excel del cliente$/ });
  const queda = suyo.getByRole('status', { name: 'Cómo queda su Excel' });
  await expect(queda).toContainText('1 de 3');
  await expect(queda).toContainText('Igual que la cotización');
  await expect(suyo.getByRole('table', { name: 'Sin precio' })).toContainText(/Fuente de cantera labrada.*No está en la cotización/);
  await expect(suyo.getByRole('combobox', { name: 'Precio unitario' })).toHaveValue('nueva');
  const [lleno, respuesta] = await Promise.all([
    page.waitForEvent('download'),
    page.waitForResponse(/excel-del-cliente\/archivo$/),
    suyo.getByRole('button', { name: 'Descargar su Excel' }).click(),
  ]);
  // En la cabecera y no en la descarga: en una máquina sin UTF-8, Chromium cambia por «download» un nombre con acentos.
  expect(decodeURIComponent(respuesta.headers()['content-disposition']!)).toMatch(/Clínica rural - COT-\d{4}\.xlsx/);
  const xml = partesDelXlsx(await readFile((await lleno.path())!)).get('xl/hoja.xml')!;
  const numero = (celda: string) => Number(new RegExp(`<c r="${celda}"[^>]*><v>([\\d.]+)</v>`).exec(xml)?.[1]);
  expect(xml).toMatch(/r="E2"[^>]*><is><t[^>]*>Precio unitario/);
  expect(xml).toContain('Suministro de pérgola con el precio de la lista');
  expect(numero('E4')).toBeGreaterThan(0);
  expect(numero('F4')).toBeCloseTo(numero('E4') * 120.5, 1);
  expect(numero('E5')).toBeNaN();
  await suyo.getByRole('button', { name: 'Cerrar' }).click();
  await page.getByRole('tab', { name: 'Costo directo' }).click();

  // --- 4. El análisis -----------------------------------------------------------------------------------
  await page.getByRole('button', { name: 'Análisis de precios' }).click();
  const imprimir = page.getByRole('dialog', { name: 'Análisis de precios unitarios' });
  await expect(imprimir).toContainText('2 de 3 conceptos van al final, sin análisis');
  const deLaHoja = await bajarExcel(page, imprimir);
  expect(deLaHoja.nombre).toMatch(/^PRE-\d{4}-analisis\.xlsx$/);
  for (const esperado of ['Municipio de San Miguel', 'MURO DEL CATÁLOGO GLOBAL.', 'CGI-BLO', 'CGI-OFI', 'Precio de venta', 'Fuente de cantera labrada']) {
    expect(deLaHoja.texto).toContain(esperado);
  }
  await imprimir.getByLabel('El costo directo').check();
  expect((await bajarExcel(page, imprimir)).texto).not.toContain('Precio de venta');
  await imprimir.getByRole('button', { name: 'Cerrar' }).click();

  await page.getByRole('button', { name: 'Abrir E2E-CGL' }).click();
  const renglon = page.getByRole('dialog', { name: 'E2E-CGL' });
  const delRenglon = await bajarExcel(page, renglon);
  expect(delRenglon.nombre).toMatch(/^PRE-\d{4}-analisis-1\.1\.xlsx$/);
  expect(delRenglon.texto).not.toContain('Fuente de cantera labrada');
  await renglon.getByRole('button', { name: 'Cerrar' }).click();

  await page.getByRole('link', { name: 'Catálogo global' }).click();
  await page.getByLabel('Buscar concepto').fill('E2E-CGL');
  await page.getByRole('button', { name: 'Abrir E2E-CGL' }).click();
  const versiones = page.getByRole('dialog', { name: 'E2E-CGL' }).getByRole('region', { name: /^Versión \d+$/ });
  const principal = versiones.filter({ has: page.getByText('Principal', { exact: true }) });
  expect((await bajarExcel(page, principal)).nombre).toMatch(/^E2E-CGL-v\d+-analisis\.xlsx$/);
});
