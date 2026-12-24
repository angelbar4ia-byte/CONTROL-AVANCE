import { entrarComo, expect, test } from '../infraestructura';

/**
 * El presupuesto para un cliente, de la cuantificación al total, con tres roles.
 *
 *  1. Proyectos lo crea con las cantidades de CAS-PRE-E2E, cambia una cantidad y agrega un concepto sin precio.
 *  2. Pide ese precio y otro que no está en el catálogo.
 *  3. Control de obra lo prepara desde los precios pedidos y rechaza el otro con su motivo.
 *  4. La hoja avisa que ya hay precio; Proyectos lo toma y el total lo incluye.
 *  5. El precio de venta: por factor (costo ÷ 0.7) y desglosado; y la explosión, que dice lo que no tiene matriz.
 *  6. La cotización: se emite, se descarga, el cliente la acepta y Control de obra crea la obra.
 */

test('Presupuesto a un cliente: de lo cuantificado al precio pedido y tomado', async ({ browser }) => {
  test.setTimeout(90_000);
  const abrir = async (rol: 'control' | 'proyectos') => {
    const page = await (await browser.newContext()).newPage();
    await entrarComo(page, rol);
    return page;
  };

  // --- 1. Proyectos arma la hoja --------------------------------------------------------------------
  const proyectos = await abrir('proyectos');
  await proyectos.getByRole('link', { name: 'Presupuestos a clientes' }).click();
  await proyectos.getByRole('button', { name: 'Nuevo presupuesto' }).click();
  const alta = proyectos.getByRole('dialog', { name: 'Nuevo presupuesto' });
  await alta.getByLabel('Nombre').fill('Casa Robles');
  await alta.getByLabel('Cliente (opcional)').fill('Familia Robles');
  const opcion = alta.getByLabel('Cuantificación').locator('option', { hasText: 'CAS-PRE-E2E' });
  await alta.getByLabel('Cuantificación').selectOption((await opcion.getAttribute('value'))!);
  await alta.getByRole('button', { name: 'Crear' }).click();
  await expect(proyectos.getByRole('heading', { name: 'Casa Robles' })).toBeVisible();
  await expect(proyectos.getByText(/Cantidades de CAS-PRE-E2E · versión/)).toBeVisible();

  const total = proyectos.getByTestId('total-de-la-hoja');
  const cantidad = proyectos.getByLabel('Cantidad de E2E-EXC').first();
  for (const c of await proyectos.getByLabel(/^Cantidad de/).all()) {
    await c.fill('0');
    await c.blur();
    await expect(c).toHaveValue('0');
  }
  await expect(total).toHaveText('$0.00');
  await cantidad.fill('2.5');
  await cantidad.press('Enter');
  await expect(total).toHaveText('$300.00');

  await proyectos.getByLabel('Agregar un concepto del catálogo').fill('E2E-HSP');
  await proyectos.getByRole('button', { name: /E2E-HSP.*Sin precio/ }).click();
  await expect(proyectos.getByText('1 sin precio')).toBeVisible();
  await proyectos.getByLabel('Cantidad de E2E-HSP').fill('10');
  await proyectos.getByLabel('Cantidad de E2E-HSP').press('Enter');
  await expect(proyectos.getByRole('row', { name: /E2E-HSP/ })).toContainText('Sin precio');

  // --- 2. Pide lo que falta -------------------------------------------------------------------------
  await proyectos.getByRole('button', { name: 'Pedir precio de E2E-HSP' }).click();
  await expect(proyectos.getByText('Se pidió a Costos el precio de E2E-HSP.')).toBeVisible();
  await proyectos.getByLabel('Qué agregar').selectOption('fuera');
  await proyectos.getByLabel('Descripción del concepto').fill('Farol de cantera');
  await proyectos.getByLabel('Unidad', { exact: true }).fill('pza');
  await proyectos.getByRole('button', { name: 'Agregar', exact: true }).click();
  await proyectos.getByRole('button', { name: 'Pedir precio de Farol de cantera' }).click();
  await expect(proyectos.getByText('Se pidió a Costos el precio de Farol de cantera.')).toBeVisible();

  // --- 3. Control de obra resuelve ------------------------------------------------------------------
  const control = await abrir('control');
  await control.goto('/catalogo-global');
  const pedidos = control.getByRole('region', { name: 'Precios pedidos' });
  await pedidos.getByRole('row', { name: /Farol de cantera/ }).getByRole('button', { name: 'Rechazar' }).click();
  const rechazo = control.getByRole('dialog', { name: 'Rechazar la solicitud' });
  await rechazo.getByLabel('Por qué').fill('Ya no se fabrica');
  await rechazo.getByRole('button', { name: 'Rechazar' }).click();
  await expect(pedidos.getByRole('row', { name: /Farol de cantera/ })).toHaveCount(0);
  await pedidos.getByRole('row', { name: /E2E-HSP/ }).getByRole('button', { name: 'Preparar' }).click();
  const concepto = control.getByRole('dialog', { name: 'E2E-HSP' });
  await concepto.getByRole('button', { name: 'Preparar su precio' }).click();
  await concepto.getByLabel('Capturar el precio').check();
  await concepto.getByLabel('Precio unitario').fill('80');
  await concepto.getByLabel('De eso, destajo').fill('0');
  await concepto.getByLabel('Por qué cambia').fill('lo pidió Proyectos');
  await concepto.getByRole('button', { name: 'Guardar y poner en vigor' }).click();
  await expect(concepto.getByText('El precio ya está en vigor.')).toBeVisible();
  await expect(pedidos.getByRole('row', { name: /E2E-HSP/ })).toHaveCount(0);

  // --- 4. Proyectos toma el precio ------------------------------------------------------------------
  await proyectos.reload();
  await expect(total).toHaveText('$300.00');
  await expect(proyectos.getByText('Ya hay precio')).toBeVisible();
  await proyectos.getByRole('button', { name: 'Actualizar precios (+$800.00)' }).click();
  await expect(total).toHaveText('$1,100.00');
  await expect(proyectos.getByRole('row', { name: /E2E-HSP/ })).toContainText('$800.00');

  // --- 5. Precio de venta y explosión ----------------------------------------------------------------
  const venta = proyectos.getByTestId('venta-de-la-hoja');
  // 2.5 × 171.43 + 10 × 114.29: los precios unitarios se redondean a centavos y el total es su suma.
  await expect(venta).toHaveText('$1,571.48');
  await proyectos.getByRole('tab', { name: 'Precio de venta' }).click();
  await expect(proyectos.getByRole('row', { name: /E2E-HSP/ })).toContainText('$114.29');
  await proyectos.getByRole('button', { name: 'Cambiar el sobrecosto' }).click();
  const sobrecosto = proyectos.getByRole('dialog', { name: 'Precio de venta' });
  await sobrecosto.getByLabel('Indirectos (%)').fill('60');
  await sobrecosto.getByRole('button', { name: 'Guardar' }).click();
  await expect(sobrecosto.getByText(/ya pasan de lo que da el factor/)).toBeVisible();
  await sobrecosto.getByLabel('Indirectos (%)').fill('20');
  await sobrecosto.getByRole('button', { name: 'Guardar' }).click();
  await expect(sobrecosto).toHaveCount(0);
  await expect(proyectos.getByRole('row', { name: /Utilidad · calculado/ })).toContainText('19.05 %');
  await expect(venta).toHaveText('$1,571.48');
  await proyectos.getByRole('button', { name: 'Cambiar el sobrecosto' }).click();
  await sobrecosto.getByLabel('Por porcentajes en cascada').check();
  await sobrecosto.getByLabel('Utilidad (%)').fill('10');
  await sobrecosto.getByRole('button', { name: 'Guardar' }).click();
  await expect(venta).toHaveText('$1,452.00');
  await proyectos.getByRole('tab', { name: 'Explosión de insumos' }).click();
  await expect(proyectos.getByRole('table', { name: 'Conceptos sin desglosar' }).getByRole('row', { name: /E2E-HSP/ })).toContainText('Precio sin matriz');

  // --- 6. Cotización y obra ---------------------------------------------------------------------------
  await proyectos.getByRole('tab', { name: 'Cotizaciones' }).click();
  await proyectos.getByRole('button', { name: 'Emitir cotización' }).click();
  const emitir = proyectos.getByRole('dialog', { name: 'Emitir cotización' });
  await expect(emitir.getByLabel('Cliente', { exact: true })).toHaveValue('Familia Robles');
  await expect(emitir.getByText(/en cantidad 0 no salen?/)).toBeVisible();
  await emitir.getByLabel('Condiciones para el cliente').fill('Anticipo del 30 %');
  await emitir.getByRole('button', { name: 'Emitir', exact: true }).click();
  const cotizacion = proyectos.getByRole('row', { name: /^COT-/ });
  // $1,452.00 más 16 % de IVA.
  await expect(cotizacion).toContainText('$1,684.32');
  const descarga = proyectos.waitForEvent('download');
  await cotizacion.getByRole('button', { name: /^Excel de/ }).click();
  expect((await descarga).suggestedFilename()).toMatch(/^COT-\d{4}\.xlsx$/);
  await cotizacion.getByRole('button', { name: 'La aceptó' }).click();
  await proyectos.getByRole('dialog', { name: 'El cliente la aceptó' }).getByRole('button', { name: 'Registrar' }).click();
  await expect(cotizacion).toContainText('Aceptada');
  await expect(proyectos.getByRole('button', { name: 'Emitir cotización' })).toBeDisabled();
  await expect(cotizacion.getByRole('button', { name: 'Crear la obra' })).toHaveCount(0);

  await control.goto(new URL(proyectos.url()).pathname);
  await control.getByRole('tab', { name: 'Cotizaciones' }).click();
  await control.getByRole('button', { name: 'Crear la obra' }).click();
  const obra = control.getByRole('dialog', { name: 'Crear la obra' });
  await obra.getByLabel('Cluster').selectOption({ index: 1 });
  await obra.getByLabel('Clave de la obra').fill('ROBLES 01');
  await obra.getByRole('button', { name: 'Crear la obra' }).click();
  await expect(control.getByText('Obra ROBLES 01 creada con 2 actividades.')).toBeVisible();
  await expect(control.getByRole('row', { name: /^COT-/ })).toContainText('Obra ROBLES 01');
});
