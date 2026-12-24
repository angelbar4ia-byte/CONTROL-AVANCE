import { entrarComo, expect, test } from '../infraestructura';

/**
 * Las herramientas de un presupuesto a un cliente, con dos roles y sin recargar la página.
 *
 *  1. Proyectos pide de una vez los precios que faltan; Control de obra rechaza uno y la hoja de Proyectos lo dice sola.
 *  2. Con un sobrecosto mínimo, la hoja que queda debajo no se cotiza hasta que Control de obra lo autoriza.
 *  3. Se comparan dos cotizaciones: cuánto cambió y por qué.
 *  4. «¿Qué pasa si…?» sube un insumo sin tocar la hoja, y se ve el historial de ese insumo.
 *
 * El mínimo es de toda la organización: va en 30 % porque ninguna otra prueba cotiza por debajo. De E2E-CGL solo se comprueba lo que
 * no depende de su precio, que cambia en `zz-catalogo-global.spec.ts`.
 */

test('Presupuesto a un cliente: mínimo de sobrecosto, comparación, simulación e historial', async ({ browser }) => {
  test.setTimeout(90_000);
  const abrir = async (rol: 'control' | 'proyectos') => {
    const page = await (await browser.newContext()).newPage();
    await entrarComo(page, rol);
    return page;
  };
  const proyectos = await abrir('proyectos');
  const control = await abrir('control');

  // --- 1. Pide lo que falta y se entera del rechazo ---------------------------------------------------
  await proyectos.getByRole('link', { name: 'Presupuestos a clientes' }).click();
  await proyectos.getByRole('button', { name: 'Nuevo presupuesto' }).click();
  const alta = proyectos.getByRole('dialog', { name: 'Nuevo presupuesto' });
  await alta.getByLabel('Nombre').fill('Casa Fresno');
  await alta.getByLabel('Cliente (opcional)').fill('Familia Fresno');
  await alta.getByLabel('Empezar').selectOption('cero');
  await alta.getByRole('button', { name: 'Crear' }).click();
  await proyectos.getByLabel('Agregar un concepto del catálogo').fill('E2E-CGL');
  await proyectos.getByRole('button', { name: /E2E-CGL/ }).click();
  await proyectos.getByLabel('Cantidad de E2E-CGL').fill('2');
  await proyectos.getByLabel('Cantidad de E2E-CGL').press('Enter');
  await proyectos.getByLabel('Qué agregar').selectOption('fuera');
  for (const que of ['Fuente de cantera', 'Pérgola de encino']) {
    await proyectos.getByLabel('Descripción del concepto').fill(que);
    await proyectos.getByLabel('Unidad', { exact: true }).fill('pza');
    await proyectos.getByRole('button', { name: 'Agregar', exact: true }).click();
    await expect(proyectos.getByRole('row', { name: new RegExp(que) })).toBeVisible();
  }
  await proyectos.getByRole('button', { name: 'Pedir los 2 que faltan' }).click();
  await expect(proyectos.getByText('Se pidieron 2 precios a Costos.')).toBeVisible();

  await expect(control.getByTitle(/^Catálogo global: .*\d+ precios? pedidos?/)).toBeVisible();
  await control.getByRole('link', { name: 'Catálogo global' }).click();
  await control.getByRole('region', { name: 'Precios pedidos' }).getByRole('row', { name: /Fuente de cantera/ }).getByRole('button', { name: 'Rechazar' }).click();
  const rechazo = control.getByRole('dialog', { name: 'Rechazar la solicitud' });
  await rechazo.getByLabel('Por qué').fill('Cotízala con el proveedor');
  await rechazo.getByRole('button', { name: 'Rechazar' }).click();
  await expect(rechazo).toHaveCount(0);
  await expect(proyectos.getByRole('row', { name: /Fuente de cantera/ })).toContainText('Rechazado: Cotízala con el proveedor');
  await expect(proyectos.getByTitle(/^Presupuestos a clientes: \d+ precios? que pediste/)).toBeVisible();

  // --- 2. El mínimo de sobrecosto ---------------------------------------------------------------------
  const porcentajes = async (indirectos: string) => {
    await proyectos.getByRole('tab', { name: 'Precio de venta' }).click();
    await proyectos.getByRole('button', { name: 'Cambiar el sobrecosto' }).click();
    const editor = proyectos.getByRole('dialog', { name: 'Precio de venta' });
    await editor.getByLabel('Por porcentajes en cascada').check();
    await editor.getByLabel('Indirectos (%)').fill(indirectos);
    return editor;
  };
  const editor = await porcentajes('20');
  await editor.getByRole('button', { name: 'Guardar' }).click();
  await expect(editor).toHaveCount(0);

  const minimo = control.getByLabel('Sobrecosto mínimo en porcentaje');
  await control.getByRole('link', { name: 'Presupuestos a clientes' }).click();
  await minimo.fill('30');
  await expect(control.getByText('factor 0.7692')).toBeVisible();
  await control.getByRole('button', { name: 'Guardar el mínimo' }).click();
  await expect(control.getByRole('row', { name: /Casa Fresno/ }).first()).toContainText('Bajo el mínimo');

  await proyectos.reload();
  await expect(proyectos.getByText('Bajo el mínimo de sobrecosto')).toBeVisible();
  await proyectos.getByRole('tab', { name: 'Cotizaciones' }).click();
  await expect(proyectos.getByText(/pide a Control de obra que lo autorice/)).toBeVisible();
  await expect(proyectos.getByRole('button', { name: 'Emitir cotización' })).toBeDisabled();
  const otroIntento = await porcentajes('25');
  await expect(otroIntento.getByText('Solo Control de obra puede bajar de ahí.')).toBeVisible();
  await expect(otroIntento.getByRole('button', { name: 'Guardar' })).toBeDisabled();
  await otroIntento.getByRole('button', { name: 'Cerrar' }).click();

  await control.goto(new URL(proyectos.url()).pathname);
  await control.getByRole('tab', { name: 'Precio de venta' }).click();
  await control.getByRole('button', { name: 'Autorizar este sobrecosto' }).click();
  await expect(control.getByText(/Control de obra autorizó bajar hasta 20\.00 %/)).toBeVisible();

  // --- 3. Dos cotizaciones, comparadas ----------------------------------------------------------------
  await proyectos.reload();
  const emitir = async () => {
    await proyectos.getByRole('tab', { name: 'Cotizaciones' }).click();
    await proyectos.getByRole('button', { name: 'Emitir cotización' }).click();
    await proyectos.getByRole('dialog', { name: 'Emitir cotización' }).getByRole('button', { name: 'Emitir', exact: true }).click();
    await expect(proyectos.getByText('Cotización emitida.')).toBeVisible();
  };
  await emitir();
  await proyectos.getByRole('tab', { name: 'Costo directo' }).click();
  await proyectos.getByLabel('Cantidad de E2E-CGL').fill('3');
  await proyectos.getByLabel('Cantidad de E2E-CGL').press('Enter');
  await expect(proyectos.getByLabel('Cantidad de E2E-CGL')).toHaveValue('3');
  await emitir();
  const cotizaciones = proyectos.getByRole('row', { name: /^COT-/ });
  await expect(cotizaciones).toHaveCount(2);
  await cotizaciones.first().getByRole('button', { name: /^Comparar/ }).click();
  const comparar = proyectos.getByRole('dialog', { name: /^Comparar COT-/ });
  await expect(comparar.getByRole('region', { name: 'Por qué cambió el subtotal' })).toContainText('Cambió la cantidad');
  await expect(comparar.getByRole('region', { name: 'Por qué cambió el subtotal' })).not.toContainText('Cambió el sobrecosto');
  await expect(comparar.getByRole('table', { name: 'Conceptos que cambiaron' }).getByRole('row', { name: /E2E-CGL/ })).toContainText(/antes 2 m2.*3 m2/);
  const descarga = proyectos.waitForEvent('download');
  await comparar.getByRole('button', { name: 'Exportar CSV' }).click();
  expect((await descarga).suggestedFilename()).toMatch(/^COT-\d{4}-COT-\d{4}\.csv$/);
  await comparar.getByRole('button', { name: 'Cerrar' }).click();

  // --- 4. ¿Qué pasa si…? e historial ------------------------------------------------------------------
  await proyectos.getByRole('tab', { name: '¿Qué pasa si…?' }).click();
  await proyectos.getByLabel('Buscar insumo').fill('CGI-OFI');
  await proyectos.getByLabel('Cambio en porcentaje').fill('10');
  await proyectos.getByRole('button', { name: 'Aplicar al que se ve' }).click();
  // 3 × 0.5 jornales de $300.00: sube 10 % de $450.00.
  const resultado = proyectos.getByRole('status', { name: 'Resultado de la simulación' });
  await expect(resultado).toContainText('+$45.00');
  await expect(resultado).toContainText('Sobrecosto si no subes el precio de venta');
  await expect(proyectos.getByRole('table', { name: 'Insumos a simular' }).getByRole('row', { name: /CGI-OFI/ })).toContainText('$330.00');
  await expect(proyectos.getByRole('table', { name: 'Conceptos que cambian' }).getByRole('row', { name: /E2E-CGL/ })).toContainText('+$45.00');
  const total = await proyectos.getByTestId('total-de-la-hoja').textContent();
  await proyectos.getByRole('button', { name: 'Historial de costo de CGI-OFI' }).click();
  const historial = proyectos.getByRole('dialog', { name: 'CGI-OFI' });
  await expect(historial.getByRole('table', { name: 'Costos que ha tenido' })).toContainText('$300.00');
  await historial.getByRole('button', { name: 'Cerrar' }).click();
  await proyectos.reload();
  await expect(proyectos.getByTestId('total-de-la-hoja')).toHaveText(total!);

  // El mínimo es de todos: se quita.
  await control.getByRole('link', { name: 'Presupuestos a clientes' }).first().click();
  await minimo.fill('');
  await control.getByRole('button', { name: 'Quitar el mínimo' }).click();
  await expect(control.getByRole('button', { name: 'Quitar el mínimo' })).toHaveCount(0);
});
