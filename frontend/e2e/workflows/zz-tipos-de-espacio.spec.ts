import { entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Fase 3.2 · catálogo de tipos de espacio (0177). Control de obra agrega un tipo propio con su acabado, lo usa en un espacio, lo ajusta SOLO en la obra (el catálogo de la
 * organización no se mueve), lo edita para toda la organización y no puede borrarlo mientras haya espacios de ese tipo. Costos lee sin poder cambiar nada.
 */

interface Tipo {
  id: string;
  clave: string;
  nombre: string;
  base: boolean;
  azulejo_altura_m: string | null;
  piso: string | null;
  ajustado?: boolean;
}

test.describe('Cuantificador · tipos de espacio', () => {
  test.setTimeout(180_000);

  test('agregar un tipo, usarlo, ajustarlo en la obra y editarlo en la organización', async ({ page, request }) => {
    const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `TE-${sufijo}`,
    });
    const nombreDelTipo = `Lavado ${sufijo}`;
    const clave = `lavado_${sufijo.toLowerCase()}`;
    const delCatalogo = async () => (await llamarApi<Tipo[]>(request, 'control', 'GET', '/tipos-de-espacio')).find((t) => t.clave === clave);
    const delaObra = async () => (await llamarApi<Tipo[]>(request, 'control', 'GET', `/obras/${obra.id}/tipos-de-espacio`)).find((t) => t.clave === clave);

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    const catalogo = page.getByTestId('tipos-de-espacio');

    // Los 13 base ya están.
    await expect(catalogo.getByTestId('tipo-de-espacio')).toHaveCount((await llamarApi<Tipo[]>(request, 'control', 'GET', '/tipos-de-espacio')).length);
    await expect(catalogo.locator('[data-tipo="bano"]')).toContainText('azulejo 2.1 m');

    // 1 · Un tipo propio con su acabado.
    await catalogo.getByRole('button', { name: 'Nuevo tipo' }).click();
    await catalogo.getByLabel('Nombre del tipo', { exact: true }).fill(nombreDelTipo);
    await catalogo.getByLabel('Altura del azulejo (m)').fill('1.5');
    await catalogo.getByLabel('Piso', { exact: true }).fill('Loseta');
    await catalogo.getByRole('button', { name: 'Guardar tipo' }).click();
    const fila = catalogo.locator(`[data-tipo="${clave}"]`);
    await expect(fila).toContainText('azulejo 1.5 m');
    await expect(fila).toContainText('piso Loseta');
    expect((await delCatalogo())?.base).toBe(false);

    // Un valor fuera de rango se avisa y no guarda.
    await catalogo.getByRole('button', { name: 'Nuevo tipo' }).click();
    await catalogo.getByLabel('Nombre del tipo', { exact: true }).fill(`Malo ${sufijo}`);
    await catalogo.getByLabel('Altura libre (m)').fill('12');
    await catalogo.getByRole('button', { name: 'Guardar tipo' }).click();
    await expect(catalogo.getByTestId('error-de-tipos')).toContainText('de más de 0 a 9 m');
    await catalogo.getByRole('button', { name: 'Cancelar' }).click();

    // 2 · El tipo nuevo se ofrece al crear un espacio.
    const panelEspacios = page.getByTestId('espacios-de-la-obra');
    await panelEspacios.getByLabel('Nombre del espacio', { exact: true }).fill('Lavado 1');
    await panelEspacios.getByLabel('Tipo de espacio', { exact: true }).selectOption(clave);
    await panelEspacios.getByRole('button', { name: 'Agregar espacio' }).click();
    await expect(panelEspacios.locator('[data-espacio="Lavado 1"]')).toContainText(nombreDelTipo);
    // Con espacios no se ofrece borrar el tipo.
    await expect(fila.getByRole('button', { name: `Borrar el tipo ${nombreDelTipo}` })).toHaveCount(0);

    // 3 · Ajustarlo solo en esta obra: el catálogo de la organización no se mueve.
    await fila.getByRole('button', { name: `Editar el tipo ${nombreDelTipo}` }).click();
    await fila.getByLabel('Solo esta obra').check();
    await fila.getByLabel('Altura del azulejo (m)').fill('2');
    await fila.getByRole('button', { name: 'Guardar tipo' }).click();
    await expect(fila).toContainText('Ajustado en esta obra');
    await expect(fila).toContainText('azulejo 2 m');
    expect(Number((await delaObra())?.azulejo_altura_m)).toBe(2);
    expect(Number((await delCatalogo())?.azulejo_altura_m)).toBe(1.5);
    expect((await delaObra())?.piso).toBe('Loseta'); // lo que el ajuste dejó vacío se hereda

    // 4 · Quitar el ajuste vuelve al catálogo.
    await fila.getByRole('button', { name: `Quitar el ajuste de ${nombreDelTipo} en esta obra` }).click();
    await expect(fila).toContainText('azulejo 1.5 m');
    await expect(fila).not.toContainText('Ajustado en esta obra');

    // 5 · Editarlo para toda la organización.
    await fila.getByRole('button', { name: `Editar el tipo ${nombreDelTipo}` }).click();
    await fila.getByLabel('Plafón', { exact: true }).fill('Yeso');
    await fila.getByRole('button', { name: 'Guardar tipo' }).click();
    await expect(fila).toContainText('plafón Yeso');
    expect((await delCatalogo())?.piso).toBe('Loseta');

    // 6 · Sin espacios se puede borrar; los base no.
    await expect(catalogo.locator('[data-tipo="bano"]').getByRole('button', { name: /^Borrar el tipo/ })).toHaveCount(0);
    const e = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/espacios`);
    await llamarApi(request, 'control', 'DELETE', `/espacios/${e[0]!.id}`);
    await page.reload();
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    await page.getByTestId('tipos-de-espacio').locator(`[data-tipo="${clave}"]`).getByRole('button', { name: `Borrar el tipo ${nombreDelTipo}` }).click();
    await expect(page.getByTestId('tipos-de-espacio').locator(`[data-tipo="${clave}"]`)).toHaveCount(0);
    expect(await delCatalogo()).toBeUndefined();
  });

  test('Costos lee el catálogo sin poder cambiarlo', async ({ page, request }) => {
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `TL-${Date.now().toString(36).toUpperCase()}${Math.floor(Math.random() * 1296).toString(36).toUpperCase()}`,
    });
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    const catalogo = page.getByTestId('tipos-de-espacio');
    await expect(catalogo.locator('[data-tipo="cocina"]')).toContainText('azulejo 1.2 m');
    await expect(catalogo.getByRole('button', { name: 'Nuevo tipo' })).toHaveCount(0);
    await expect(catalogo.getByRole('button', { name: /^Editar el tipo/ })).toHaveCount(0);
  });
});
