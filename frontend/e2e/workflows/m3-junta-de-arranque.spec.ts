import { actividadDe, entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * La junta de arranque en un día que no es el planeado (D-537): el programa se recorre con la
 * obra, también las fechas capturadas.
 *
 *  1. Antes de declararla, el panel dice cuánto se recorre y qué actividad conserva su fecha.
 *  2. Al declararla lo repite en pasado, y el inicio de la obra ya es el de la junta.
 *  3. «Ruta crítica», que ya se había abierto, enseña las fechas nuevas sin recargar. La que
 *     tiene contratista no se movió, y la bitácora dice por qué cambió la otra.
 *
 * Es una obra nueva por corrida: no consume obras de la semilla.
 */
test('la junta de arranque recorre el programa con la obra', async ({ page, request }) => {
  test.setTimeout(60_000);
  const sufijo = Date.now().toString(36).toUpperCase();
  const clave = `JUN-${sufijo}`;
  const lista = <T,>(ruta: string) => llamarApi<T[]>(request, 'control', 'GET', ruta);
  const clusters = await lista<{ id: string; clave: string }>('/clusters');
  const prototipos = await lista<{ id: string; clave: string }>('/prototipos');
  const usuarios = await lista<{ id: string; nombre: string }>('/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave,
    fecha_inicio: '2031-03-03',
  });
  const [frente] = await lista<{ id: string }>('/frentes');
  const programar = async (concepto: string, datos: object) =>
    llamarApi(
      request,
      'control',
      'PATCH',
      `/actividades/${await actividadDe(request, 'residente', clave, concepto)}/programacion`,
      datos,
    );
  await programar('E2E-EXC', {
    duracion_dias: '4',
    fecha_inicio: '2031-03-03',
    fecha_termino: '2031-03-07',
  });
  await programar('E2E-PLA', {
    frente_id: frente!.id,
    duracion_dias: '2',
    fecha_inicio: '2031-03-07',
    fecha_termino: '2031-03-09',
  });
  const contratista = await llamarApi<{ id: string }>(request, 'control', 'POST', '/contratistas', {
    clave: `CJ-${sufijo}`,
    razon_social: `Contratista ${sufijo}`,
  });
  await llamarApi(
    request,
    'control',
    'PUT',
    `/obras/${obra.id}/planeacion/frentes/${frente!.id}`,
    { contratista_id: contratista.id },
  );

  const irPorElMenu = (nombre: string) =>
    page.getByRole('navigation').getByRole('link', { name: nombre }).click();
  const renglon = (nombre: RegExp) => page.getByRole('button', { name: nombre }).first();

  await entrarComo(page, 'control');
  await page.goto('/ruta-critica');
  await page.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
  await expect(renglon(/^Excavaci/)).toContainText('03 mar 31 → 07 mar 31');

  // --- 1. Lo que pasaría ------------------------------------------------------
  await irPorElMenu('Creador de obra');
  await page.getByRole('button', { name: /CLU-E2E Cluster E2E/ }).click();
  await page.getByRole('button', { name: new RegExp(`^${clave} Pendiente`) }).click();
  const panel = page.getByRole('dialog', { name: clave });
  await panel.getByLabel('Fecha de la junta').fill('2031-03-10');
  await expect(panel).toContainText(
    'El arranque planeado es el 03 mar 31: el programa se recorre 7 días hábiles más tarde',
  );
  const conservan = panel.getByRole('region', { name: 'Conservan su fecha' });
  await conservan.getByText('Asignadas a un contratista (1)').click();
  await expect(conservan.getByRole('listitem')).toContainText(
    `Contratista ${sufijo}Inicio 07 mar 31; le tocaría el 14 mar 31 Antes de la junta`,
  );

  // --- 2. Lo que pasó ---------------------------------------------------------
  await panel.getByRole('button', { name: 'Declarar junta de arranque' }).click();
  await expect(panel).toContainText('el programa se recorrió 7 días hábiles más tarde');
  await expect(conservan).toContainText('1 antes de la junta');
  await expect(panel.getByText('Iniciada', { exact: true })).toBeVisible();
  await expect(panel.getByLabel('Inicio')).toHaveValue('2031-03-10');
  await expect(panel.getByRole('button', { name: 'Guardar cambios' })).toBeDisabled();
  await panel.getByRole('button', { name: 'Cerrar' }).first().click();

  // --- 3. El programa ---------------------------------------------------------
  await irPorElMenu('Ruta crítica');
  await page.getByLabel('Obra', { exact: true }).selectOption({ label: clave });
  await expect(renglon(/^Excavaci/)).toContainText('10 mar 31 → 14 mar 31');
  const bitacora = page.getByRole('region', { name: 'Bitácora del programa' });
  await expect(bitacora.getByRole('row', { name: /Excavaci/ }).first()).toContainText(
    'Inicio: 03 mar 31 → 10 mar 31',
  );
  await expect(bitacora.getByRole('row', { name: /Excavaci/ }).first()).toContainText(
    'Junta de arranque: — → 10 mar 31',
  );
  await renglon(/^Plantilla/).click();
  await expect(page.getByRole('dialog').getByLabel('Inicio')).toHaveValue('2031-03-07');
});
