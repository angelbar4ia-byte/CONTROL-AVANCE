import { entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, test } from '../infraestructura';

/**
 * Un concepto nuevo nace por UN solo camino (fase 1.4): el Cuantificador lo propone y Control de obra lo autoriza en la bandeja.
 *
 *  1. Control abre «Proponer concepto nuevo», escribe la descripción y, al elegir la unidad, queda PENDIENTE: no existe en el catálogo ni entra a la obra.
 *  2. En la pestaña Elementos, la bandeja lo muestra; Control elige el capítulo, ve la clave que recibiría, autoriza y el concepto entra al catálogo con su
 *     clave definitiva (nunca la provisional).
 *  3. El residente no ve la opción de proponer; Costos propone y en la bandeja no ve botones.
 *
 * Es una obra nueva por corrida.
 */

const ROLES_Z = ['control', 'residente', 'costos'] as const;

test.describe('Cuantificador · concepto nuevo', () => {
  test.skip(!hayRoles(...ROLES_Z), motivoSinRoles(...ROLES_Z));
  test.setTimeout(120_000);

  test('se propone al elegir la unidad y Control lo autoriza en la bandeja con su clave definitiva', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clave = `NUE-${sufijo}`;
    const descripcion = `Firme especial ${sufijo}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
      clave,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Nuevos',
      archivo_url: 'planos/nuevos.dwg',
    });

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);

    await expect(page.getByRole('button', { name: 'Proponer concepto nuevo' })).toHaveCount(0);
    await page.getByRole('tab', { name: /Árbol/ }).click();
    await page.getByRole('button', { name: 'Proponer concepto nuevo' }).click();
    const forma = page.getByRole('form', { name: 'Proponer concepto nuevo' });
    await forma.getByLabel('Clave provisional (opcional)').fill(clave);
    await forma.getByLabel('Descripción').fill(descripcion);
    // No hay botón de guardar: elegir la unidad lo propone.
    await forma.getByLabel('Unidad').selectOption({ label: 'm2 · Metro cuadrado' });
    await expect(page.getByText(`«${descripcion}» propuesto`)).toBeVisible();
    await expect(forma).toHaveCount(0);

    // Propuesto no es dado de alta: ni catálogo ni obra.
    const bandeja = await llamarApi<{ id: string; concepto_clave: string; estado: string }[]>(request, 'control', 'GET', '/propuestas-de-estructura/bandeja');
    const propuesta = bandeja.find((b) => b.concepto_clave === clave);
    expect(propuesta?.estado).toBe('pendiente');
    const actividades = await llamarApi<{ concepto_clave: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    expect(actividades.find((a) => a.concepto_clave === clave)).toBeUndefined();

    // La bandeja vive en la pestaña Elementos: Control elige el capítulo y autoriza.
    await page.getByRole('tab', { name: /Elementos/ }).click();
    const item = page.locator(`[data-concepto-propuesto="${clave}"]`);
    await expect(item).toContainText(descripcion);
    await item.getByLabel(`Capítulo de ${clave}`).selectOption('EST');
    await expect(item).toContainText('recibiría EST-');
    await item.getByRole('button', { name: 'Autorizar' }).click();
    await expect(item).toHaveCount(0);

    const autorizadas = await llamarApi<{ concepto_clave: string; clave_definitiva: string | null }[]>(
      request, 'control', 'GET', '/propuestas-de-estructura/bandeja?estado=autorizada',
    );
    const definitiva = autorizadas.find((b) => b.concepto_clave === clave)?.clave_definitiva;
    expect(definitiva).toMatch(/^EST-\d{5}$/);
    const catalogo = await llamarApi<{ clave: string }[]>(request, 'control', 'GET', '/conceptos');
    expect(catalogo.some((c) => c.clave === definitiva)).toBe(true);
    expect(catalogo.some((c) => c.clave === clave)).toBe(false);
  });

  test('el residente no crea conceptos', async ({ page, request }) => {
    const obras = await llamarApi<{ id: string; clave: string }[]>(request, 'residente', 'GET', '/obras');
    const obra = obras[0];
    expect(obra, 'el residente tiene una obra').toBeDefined();
    await entrarComo(page, 'residente');
    await page.goto(`/cuantificador?obra=${obra!.id}`);
    await expect(page.getByRole('tab', { name: /Presupuesto/ })).toBeVisible();
    await expect(page.getByRole('tab', { name: /Árbol/ })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Proponer concepto nuevo' })).toHaveCount(0);
  });

  test('Costos propone y en la bandeja no ve botones: autorizar es de Control de obra', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const descripcion = `Concepto de Costos ${sufijo}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
      clave: `COS-${sufijo}`,
    });

    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}`);
    await page.getByRole('tab', { name: /Árbol/ }).click();
    await page.getByRole('button', { name: 'Proponer concepto nuevo' }).click();
    const forma = page.getByRole('form', { name: 'Proponer concepto nuevo' });
    await forma.getByLabel('Descripción').fill(descripcion);
    await forma.getByLabel('Unidad').selectOption({ label: 'm2 · Metro cuadrado' });
    await expect(forma).toHaveCount(0);
    await page.getByRole('tab', { name: /Elementos/ }).click();
    const bandeja = page.getByRole('region', { name: 'Bandeja de autorización' });
    await expect(bandeja).toContainText(descripcion);
    await expect(bandeja.getByRole('button', { name: 'Autorizar' })).toHaveCount(0);
  });
});
