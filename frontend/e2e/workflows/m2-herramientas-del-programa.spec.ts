import {
  actividadDe,
  entrarComo,
  expect,
  llamarApi,
  solicitarApi,
  test,
} from '../infraestructura';

/**
 * Las herramientas del programa de una obra y la cascada de una reprogramación (0215).
 *
 *  1. Control de obra acerca, ajusta, filtra y exporta sin cambiar el programa.
 *     Al mover una fecha o cambiar una duración, lo que depende se recorre o se refuerza;
 *     con otros vínculos o sin su arranque fijo, también la misma actividad. El arranque fijo
 *     se quita a una, a un frente o a toda la obra.
 *  2. Aplaza y parte una actividad desde el panel: llena el formulario y al guardar queda.
 *  3. Al realizarse una reprogramación, la sucesora libre se recorre sola.
 *
 * Es una obra nueva por corrida: no consume obras de la semilla.
 */
test('las herramientas del programa de obra y las sucesoras que se recorren', async ({
  browser,
  request,
}) => {
  test.setTimeout(90_000);
  const sufijo = Date.now().toString(36).toUpperCase();
  const clave = `HER-${sufijo}`;
  const lista = <T,>(ruta: string) => llamarApi<T[]>(request, 'control', 'GET', ruta);
  const clusters = await lista<{ id: string; clave: string }>('/clusters');
  const prototipos = await lista<{ id: string; clave: string }>('/prototipos');
  const usuarios = await lista<{ id: string; nombre: string }>('/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave,
  });
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/iniciar`, {
    fecha: '2031-03-03',
  });
  const excavacion = await actividadDe(request, 'residente', clave, 'E2E-EXC');
  const plantilla = await actividadDe(request, 'residente', clave, 'E2E-PLA');
  const programar = (id: string, datos: object) =>
    llamarApi(request, 'control', 'PATCH', `/actividades/${id}/programacion`, datos);
  const [frente] = await lista<{ id: string }>('/frentes');
  await programar(excavacion, {
    frente_id: frente!.id,
    duracion_dias: '4',
    fecha_inicio: '2031-03-03',
    fecha_termino: '2031-03-07',
  });
  const trasExcavacion = { dependencias: [{ ref: excavacion, tipo: 'FS', lag_dias: '0' }] };
  await programar(plantilla, { duracion_dias: '6', ...trasExcavacion });

  const control = await (await browser.newContext()).newPage();
  await entrarComo(control, 'control');
  await control.goto('/ruta-critica');
  await control.getByLabel('Obra', { exact: true }).selectOption({ label: clave });

  // --- 1. La mirada ---------------------------------------------------------
  const barra = control.getByRole('toolbar', { name: 'Herramientas del programa de obra' });
  const cabecera = control.locator('.gantt__head');
  const ancho = async () => (await cabecera.boundingBox())!.width;
  const normal = await ancho();
  await barra.getByRole('button', { name: 'Acercar' }).click();
  await barra.getByRole('button', { name: 'Acercar' }).click();
  expect(await ancho()).toBeGreaterThan(normal);
  await barra.getByRole('button', { name: 'Ajustar' }).click();
  const lienzo = (await control.locator('.gantt').boundingBox())!.width;
  expect(await ancho()).toBeLessThanOrEqual(lienzo);

  const descarga = control.waitForEvent('download');
  await barra.getByRole('button', { name: 'Exportar CSV' }).click();
  expect((await descarga).suggestedFilename()).toBe(`programa-${clave}.csv`);

  // --- 1b. Mover una fecha a mano recorre lo que depende, o se refuerza (0218) ---
  await control.getByRole('button', { name: /Excavaci/ }).first().click();
  const caja = control.getByRole('dialog');
  await caja.getByLabel('Días de trabajo a mover').fill('3');
  await caja.getByRole('button', { name: 'Aplazar' }).click();
  await caja.getByRole('button', { name: 'Guardar y recalcular' }).click();
  const dependiente = caja.getByTestId('dependiente').filter({ hasText: 'Plantilla' });
  await expect(dependiente).toContainText('con 2 termina en su fecha');
  await dependiente.getByRole('button', { name: 'Reforzar' }).click();
  await expect(dependiente).toContainText('Reforzada a 2 cuadrillas');
  await expect(dependiente).toContainText('(igual)');
  // Se arrepiente: que se recorra. Así el resto del recorrido no cambia de duración.
  await dependiente.getByRole('button', { name: 'Mejor recorrerla' }).click();
  await expect(dependiente).not.toContainText('(igual)');
  await caja.getByRole('button', { name: 'Confirmar y guardar' }).click();
  await expect(caja.getByText('Programación ajustada')).toBeVisible();
  await caja.getByRole('button', { name: 'Cerrar' }).first().click();
  // Vuelve a su lugar para lo que sigue.
  const reponer = async () => {
    await programar(excavacion, {
      duracion_dias: '4',
      fecha_inicio: '2031-03-03',
      fecha_termino: '2031-03-07',
    });
    await programar(plantilla, trasExcavacion);
    await control.reload();
    await control.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
  };
  await reponer();

  // --- 1c. Cambiar solo la duración también: el término la sigue ------------------
  await control.getByRole('button', { name: /Excavaci/ }).first().click();
  await caja.getByLabel('Duración (días)').fill('7');
  await expect(caja.getByText('el término se ajusta a la duración')).toBeVisible();
  await caja.getByRole('button', { name: 'Guardar y recalcular' }).click();
  await expect(dependiente).toContainText('07 mar 31 → 10 mar 31');
  await caja.getByRole('button', { name: 'Confirmar y guardar' }).click();
  await expect(caja.getByLabel('Término')).toHaveValue('2031-03-10');
  // El formulario quedó con lo guardado: no hay un término viejo que regresar.
  await expect(caja.getByRole('button', { name: 'Guardar y recalcular' })).toBeDisabled();
  await caja.getByRole('button', { name: 'Cerrar' }).first().click();
  await reponer();

  // --- 1d. Otros vínculos mueven a la misma actividad ------------------------------
  await control.getByRole('button', { name: /Plantilla/ }).first().click();
  await caja.getByLabel('Lag (días)').fill('3');
  await caja.getByRole('button', { name: 'Guardar y recalcular' }).click();
  const ella = caja.getByTestId('dependiente').filter({ hasText: 'Esta actividad' });
  await expect(ella).toContainText('07 mar 31 → 10 mar 31');
  await caja.getByRole('button', { name: 'Confirmar y guardar' }).click();
  await expect(caja.getByLabel('Inicio')).toHaveValue('2031-03-10');
  await caja.getByRole('button', { name: 'Cerrar' }).first().click();
  await reponer();

  // --- 1e. Movida a mano queda con arranque fijo; sin él, vuelve con su predecesora ----
  await control.getByRole('button', { name: /Plantilla/ }).first().click();
  const fijo = caja.getByRole('checkbox', { name: 'Arranque fijo' });
  await expect(fijo).toHaveCount(0);
  await caja.getByLabel('Días de trabajo a mover').fill('3');
  await caja.getByRole('button', { name: 'Adelantar' }).click();
  await caja.getByRole('button', { name: 'Guardar y recalcular' }).click();
  await expect(caja.getByText('Programación ajustada')).toBeVisible();
  await expect(caja.getByLabel('Inicio')).toHaveValue('2031-03-04');
  await expect(fijo).toBeChecked();
  await fijo.uncheck();
  await caja.getByRole('button', { name: 'Guardar y recalcular' }).click();
  await expect(ella).toContainText('04 mar 31 → 07 mar 31');
  await caja.getByRole('button', { name: 'Confirmar y guardar' }).click();
  await expect(caja.getByLabel('Inicio')).toHaveValue('2031-03-07');
  await expect(fijo).toHaveCount(0);
  await caja.getByRole('button', { name: 'Cerrar' }).first().click();
  await reponer();

  // --- 1f. A un frente de una sola vez, y luego a toda la obra -------------------------
  await programar(plantilla, { fecha_inicio: '2031-03-04', fecha_termino: '2031-03-11' });
  await control.reload();
  await control.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
  // La excavación, que está en otro frente, también se movió a mano.
  const deLaObra = control.getByRole('button', { name: 'Quitar arranque fijo (2)' });
  await expect(deLaObra).toBeVisible();
  const quitarFijos = control.getByRole('button', { name: /^Quitar arranque fijo/ });
  await control.getByRole('heading', { name: /^Sin frente/ }).locator(quitarFijos).click();
  await expect(caja.getByLabel('Cambian de fecha')).toContainText('04 mar 31 → 07 mar 31');
  await caja.getByRole('button', { name: 'Quitar a 1 actividad' }).click();
  await expect(control.getByText('cambió de fecha 1 actividad')).toBeVisible();
  await quitarFijos.first().click();
  await expect(caja.getByText('Ninguna cambia de fecha.')).toBeVisible();
  await caja.getByRole('button', { name: 'Quitar a 1 actividad' }).click();
  await expect(control.getByText('ninguna cambió de fecha')).toBeVisible();
  await expect(quitarFijos).toHaveCount(0);
  await reponer();

  // --- 2. Aplazar y partir --------------------------------------------------
  await control.getByRole('button', { name: /Plantilla/ }).first().click();
  const panel = control.getByRole('dialog');
  const inicio = await panel.getByLabel('Inicio').inputValue();
  await panel.getByLabel('Días de trabajo a mover').fill('3');
  await panel.getByRole('button', { name: 'Aplazar' }).click();
  await expect(panel.getByLabel('Inicio')).not.toHaveValue(inicio);
  await panel.getByRole('button', { name: 'Restablecer' }).click();
  await expect(panel.getByLabel('Inicio')).toHaveValue(inicio);
  await panel.getByRole('button', { name: 'Partir' }).click();
  await panel.getByRole('button', { name: 'Guardar y recalcular' }).click();
  await expect(panel.getByText('Programación ajustada')).toBeVisible();
  await panel.getByRole('button', { name: 'Cerrar' }).first().click();
  await expect(control.locator('.gantt__pausa')).toHaveCount(1);

  // --- 3. La reprogramación recorre a la que sigue ---------------------------
  const contratista = await llamarApi<{ id: string }>(request, 'control', 'POST', '/contratistas', {
    clave: `CH-${sufijo}`,
    razon_social: `Contratista ${sufijo}`,
  });
  await llamarApi(request, 'control', 'PATCH', `/actividades/${plantilla}/programacion`, {
    frente_id: (await lista<{ id: string }>('/frentes'))[1]?.id ?? null,
  });
  const trato = await solicitarApi(
    request,
    'residente',
    'PUT',
    `/obras/${obra.id}/planeacion/frentes/${frente!.id}`,
    { contratista_id: contratista.id },
  );
  expect(trato.status()).toBe(204);
  const propuesta = await llamarApi<{ id: string }>(
    request,
    'supervisor',
    'POST',
    `/actividades/${excavacion}/reprogramaciones`,
    { fecha_inicio: '2031-03-10', fecha_termino: '2031-03-14', motivo: 'Sin cuadrilla' },
  );
  await llamarApi(request, 'control', 'POST', `/reprogramaciones/${propuesta.id}/validar`);

  await control.goto('/reprogramaciones');
  await control.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
  const fila = control.getByRole('row', { name: /Excavación de cepas/ });
  // La tabla llegó a medir 24 000 px y los botones quedaban fuera de la pantalla.
  expect(
    await control.locator('.table-scroll').evaluate((tabla) => tabla.scrollWidth),
  ).toBeLessThan(2500);
  await fila.getByRole('button', { name: 'Realizar' }).click();
  await expect(control.getByText(/Se recorrió 1 sucesora/)).toBeVisible();
  await fila.getByText('1 sucesora se recorrió').click();
  await expect(fila).toContainText('Plantilla');
});
