import type { Page } from '@playwright/test';

import { entrarComo, expect, test } from '../infraestructura';

/**
 * Cuándo se usa cada insumo, cuánto cuesta llevar y financiar la obra de un presupuesto, y la obra que nace con esas semanas.
 *
 *  1. Proyectos dice cuánto dura la obra y cuándo se hace un concepto: sale cuánto se necesita de su insumo en cada periodo.
 *  2. Proyectos captura lo que cuesta llevar la obra y cómo paga el cliente; Control de obra, la oficina central. Salen los dos
 *     porcentajes y se usan en el precio de venta.
 *  3. El cliente acepta y Control de obra crea la obra: sus actividades quedan en las semanas del presupuesto.
 *
 * La oficina central es de toda la organización: se quita al final. De E2E-CGL solo se comprueba lo que no depende de su precio, que
 * cambia en `zz-catalogo-global.spec.ts`.
 */

const capturar = async (page: Page, etiqueta: string, valor: string) => {
  const campo = page.getByLabel(etiqueta, { exact: true });
  await campo.fill(valor);
  await campo.press('Enter');
};

test('Presupuesto a un cliente: programa de suministros, indirectos, financiamiento y la obra con sus semanas', async ({ browser }) => {
  test.setTimeout(90_000);
  const abrir = async (rol: 'control' | 'proyectos') => {
    const page = await (await browser.newContext()).newPage();
    await entrarComo(page, rol);
    return page;
  };
  const proyectos = await abrir('proyectos');
  const control = await abrir('control');
  const verTab = (page: Page, nombre: string) => page.getByRole('tab', { name: nombre }).click();

  await proyectos.getByRole('link', { name: 'Presupuestos a clientes' }).click();
  await proyectos.getByRole('button', { name: 'Nuevo presupuesto' }).click();
  const alta = proyectos.getByRole('dialog', { name: 'Nuevo presupuesto' });
  await alta.getByLabel('Nombre').fill('Casa Encino');
  await alta.getByLabel('Empezar').selectOption('cero');
  await alta.getByRole('button', { name: 'Crear' }).click();
  for (const [clave, cantidad] of [
    ['E2E-CGL', '40'],
    ['E2E-PLA', '500'],
  ] as const) {
    await proyectos.getByLabel('Agregar un concepto del catálogo').fill(clave);
    await proyectos.getByRole('button', { name: new RegExp(clave) }).click();
    await capturar(proyectos, `Cantidad de ${clave}`, cantidad);
  }

  // --- 1. Cuándo se hace y cuándo se usa ----------------------------------------------------------------
  await verTab(proyectos, 'Programa de suministros');
  await proyectos.getByLabel('Semanas que dura la obra').fill('8');
  await proyectos.getByRole('button', { name: 'Programar' }).click();
  await expect(proyectos.getByText('2 sin programar')).toBeVisible();
  await capturar(proyectos, 'Semana en que empieza E2E-CGL', '3');
  await capturar(proyectos, 'Semanas que dura E2E-CGL', '4');
  await expect(proyectos.getByText('1 sin programar')).toBeVisible();
  await expect(proyectos.getByRole('table', { name: 'Programa del presupuesto' }).getByTitle('Semana 3 a la 6')).toBeVisible();

  await proyectos.getByLabel('Ver por').selectOption('catorcena');
  await proyectos.getByRole('button', { name: 'Insumos por periodo' }).click();
  // 40 m2 de medio jornal, en las semanas 3 a la 6: nada en la primera catorcena ni en la última.
  const jornales = proyectos.getByRole('table', { name: 'Suministros por periodo' }).getByRole('row', { name: 'CGI-OFI' });
  await expect(jornales.getByRole('cell')).toHaveText([/^CGI-OFI/, /^20 /, '0', '10', '10', '0']);
  const [descarga] = await Promise.all([proyectos.waitForEvent('download'), proyectos.getByRole('button', { name: 'Descargar Excel' }).click()]);
  expect(descarga.suggestedFilename()).toMatch(/^PRE-\d{4}-programa-por-catorcena\.xlsx$/);

  // --- 2. Lo que cuesta llevarla y financiarla ----------------------------------------------------------
  await verTab(proyectos, 'Costo directo');
  await capturar(proyectos, 'Cantidad de E2E-CGL', '0');
  await expect(proyectos.getByTestId('total-de-la-hoja')).toHaveText('$100,000.00');

  await verTab(proyectos, 'Indirectos y financiamiento');
  const obra = proyectos.getByRole('region', { name: 'Gastos de la obra' });
  await obra.getByLabel('Gasto nuevo', { exact: true }).fill('Residente');
  await obra.getByLabel('Importe del gasto nuevo').fill('1,000');
  await obra.getByLabel('Cada cuándo se paga el gasto nuevo').selectOption('semana');
  await obra.getByRole('button', { name: 'Agregar' }).click();
  // Las ocho semanas que dura la obra.
  await expect(obra.getByRole('row', { name: 'Residente' })).toContainText('$8,000.00');
  await expect(obra).toContainText('8.00 % del costo directo');
  await expect(proyectos.getByRole('region', { name: 'Oficina central' })).toContainText('La capturan Costos y Control de obra.');

  await control.goto(new URL(proyectos.url()).pathname);
  await verTab(control, 'Indirectos y financiamiento');
  const oficina = control.getByRole('region', { name: 'Oficina central' });
  await oficina.getByLabel('Gasto nuevo', { exact: true }).fill('Renta');
  await oficina.getByLabel('Importe del gasto nuevo').fill('10,000');
  await oficina.getByRole('button', { name: 'Agregar' }).click();
  await expect(oficina.getByRole('row', { name: 'Renta' })).toContainText('$120,000.00');
  await capturar(control, 'Costo directo que la empresa construye al año', '1,000,000');
  await expect(oficina).toContainText('12.00 % del costo directo. A esta obra le tocan $12,000.00');

  await proyectos.reload();
  await verTab(proyectos, 'Indirectos y financiamiento');
  await capturar(proyectos, 'Días que tarda en pagar', '30');
  await proyectos.getByLabel('Se estima cada').selectOption('mes');
  await capturar(proyectos, 'Tasa anual (%)', '24');
  // El primer mes pone el costo de sus 30 días de 56 más el 20 % de indirectos, y no cobra hasta el segundo.
  const financiamiento = proyectos.getByRole('region', { name: 'Financiamiento' });
  await expect(financiamiento).toContainText('La empresa llega a poner $64,285.7');
  await expect(financiamiento).toContainText('en Mes 1');

  const asi = proyectos.getByRole('region', { name: 'Así queda el precio de venta' });
  await expect(asi.getByRole('row', { name: /^Indirectos/ })).toContainText('20.00 %');
  await expect(asi).toContainText('El precio de venta no cambia');
  const financiado = await asi.getByRole('row', { name: /^Financiamiento/ }).textContent();
  expect(financiado).not.toContain('Sin capturar');
  await asi.getByRole('button', { name: 'Usar en el precio de venta' }).click();
  await expect(asi).toContainText('El precio de venta ya usa estos porcentajes.');
  await verTab(proyectos, 'Precio de venta');
  const venta = proyectos.getByRole('table', { name: 'Del costo directo al precio de venta' });
  await expect(venta.getByRole('row', { name: /^Indirectos/ })).toContainText('20.00 %');
  await expect(venta.getByRole('row', { name: /^Financiamiento/ })).toHaveText(financiado!);

  // La oficina central es de todos: se quita.
  await oficina.getByRole('button', { name: 'Quitar Renta' }).click();
  // Con lo que decía, por si fue sin querer, y a la vista aunque se quite desde abajo de la página.
  await expect(control.getByText('Se quitó «Renta»: $10,000.00 por mes.')).toBeInViewport();
  await expect(oficina.getByText('Sin gastos capturados.')).toBeVisible();
  await capturar(control, 'Costo directo que la empresa construye al año', '');
  await control.reload();
  await verTab(control, 'Indirectos y financiamiento');
  await expect(control.getByLabel('Costo directo que la empresa construye al año')).toHaveValue('');

  // --- 3. La obra, con las semanas del presupuesto -----------------------------------------------------
  await verTab(proyectos, 'Programa de suministros');
  await proyectos.getByRole('button', { name: 'Cuándo se hace' }).click();
  await proyectos.getByLabel('Cuándo empieza la obra').fill('2031-03-03');
  await capturar(proyectos, 'Semana en que empieza E2E-PLA', '3');
  await capturar(proyectos, 'Semanas que dura E2E-PLA', '4');
  await verTab(proyectos, 'Cotizaciones');
  await proyectos.getByRole('button', { name: 'Emitir cotización' }).click();
  const emitir = proyectos.getByRole('dialog', { name: 'Emitir cotización' });
  await emitir.getByLabel('Cliente', { exact: true }).fill('Familia Encino');
  await emitir.getByRole('button', { name: 'Emitir', exact: true }).click();
  await proyectos.getByRole('button', { name: 'La aceptó' }).click();
  await proyectos.getByRole('dialog', { name: 'El cliente la aceptó' }).getByRole('button', { name: 'Registrar' }).click();
  await expect(proyectos.getByRole('row', { name: /^COT-/ })).toContainText('Aceptada');

  await control.reload();
  await verTab(control, 'Cotizaciones');
  await control.getByRole('button', { name: 'Crear la obra' }).click();
  const nueva = control.getByRole('dialog', { name: 'Crear la obra' });
  // Lo que quedó en cantidad 0 no se cotizó.
  await expect(nueva.getByText('Dura 8 semanas. Conceptos: 1 con sus semanas.')).toBeVisible();
  await expect(nueva.getByLabel(/^Arranque/)).toHaveValue('2031-03-03');
  await nueva.getByLabel('Cluster').selectOption({ index: 1 });
  await nueva.getByLabel('Clave de la obra').fill('ENCINO 01');
  await nueva.getByRole('button', { name: 'Crear la obra' }).click();
  await expect(control.getByText('Obra ENCINO 01 creada con 1 actividad. Van en las semanas del presupuesto.')).toBeVisible();

  await control.goto('/programas');
  await control.getByLabel('Obra', { exact: true }).selectOption({ label: 'ENCINO 01' });
  await control.getByRole('button', { name: /Plantilla/ }).first().click();
  const actividad = control.getByRole('dialog');
  // La semana 3, de lunes a sábado: 24 días de trabajo.
  await expect(actividad.getByLabel('Inicio')).toHaveValue('2031-03-17');
  await expect(actividad.getByLabel('Término')).toHaveValue('2031-04-14');
});
