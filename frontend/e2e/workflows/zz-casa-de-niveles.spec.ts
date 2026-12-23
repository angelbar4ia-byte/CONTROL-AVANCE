import { entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * D-662 · «+ Nivel» en un solo paso y la línea del nivel. Se parte de plantas del catálogo que la obra NO usa: «+ Nivel» da de alta la planta y el nivel juntos (la azotea, por su nombre,
 * nace de tipo azotea y sin techo), un segundo nivel de la planta de abajo arranca donde se dice, y en teléfono la línea del nivel nace recogida. Se comprueba lo que guarda el servidor.
 *
 * Rango de castillos 36.0 (ver `infraestructura.ts`): el spec no crea castillos.
 */

interface Nivel {
  id: string | null;
  numero: number;
  nombre: string;
  planta_clave: string;
  planta_tipo: string;
  altura_m: string | null;
  uso_de_losa: string | null;
  partida_sugerida_id: string | null;
  faltas: string[];
}
interface Niveles {
  niveles: Nivel[];
  plantas: { id: string; clave: string; tipo: string }[];
}

test.describe('Cuantificador · casa de niveles', () => {
  test.setTimeout(150_000);

  test('«+ Nivel» da de alta la planta y el nivel; la azotea sin altura no pide losa; en teléfono la línea nace recogida', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `CNV-${sufijo}`,
    });
    const hoja = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `Planta baja ${sufijo}`, archivo_url: 'planos/pb.pdf' });
    const claveP = `P${sufijo}`.slice(0, 20);
    const claveA = `A${sufijo}`.slice(0, 20);
    await llamarApi(request, 'control', 'POST', '/niveles', { clave: claveP, descripcion: `Planta de prueba ${sufijo}` });
    await llamarApi(request, 'control', 'POST', '/niveles', { clave: claveA, descripcion: `Azotea ${sufijo}` });
    const lista = () => llamarApi<Niveles>(request, 'control', 'GET', `/obras/${obra.id}/niveles-de-piso-a-techo`);
    expect((await lista()).plantas).toHaveLength(0);

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${hoja.id}`);
    const barra = page.getByTestId('barra-de-niveles');

    // --- 1. Una planta que la obra no usa: «+ Nivel» crea la planta y el nivel, y la hoja abierta queda en ella -------------------
    await barra.getByRole('button', { name: '+ Nivel' }).click();
    const alta = page.getByRole('dialog', { name: 'Agregar un nivel' });
    await alta.getByLabel('Planta', { exact: true }).selectOption({ label: (await alta.getByLabel("Planta", { exact: true }).locator("option", { hasText: claveP }).first().textContent())! });
    await alta.getByLabel('Plano').selectOption(hoja.id);
    await alta.getByLabel('Piso a techo (m)').fill('3');
    await alta.getByRole('button', { name: 'Agregar nivel' }).click();
    await expect(alta).toHaveCount(0);
    await expect.poll(async () => (await lista()).niveles.filter((n) => n.id !== null).length).toBe(1);
    const primero = (await lista()).niveles.find((n) => n.id !== null)!;
    expect(primero).toMatchObject({ numero: 1, planta_tipo: 'planta', uso_de_losa: 'azotea' });
    expect(Number(primero.altura_m)).toBe(3);
    await expect(barra.getByRole('button', { name: /^1 / })).toBeVisible();

    // --- 2. La azotea del catálogo nace de tipo azotea y, sin altura, no pide partida ni sugiere losa -----------------------------
    await barra.getByRole('button', { name: '+ Nivel' }).click();
    const altaAz = page.getByRole('dialog', { name: 'Agregar un nivel' });
    await altaAz.getByLabel('Planta', { exact: true }).selectOption({ label: (await altaAz.getByLabel("Planta", { exact: true }).locator("option", { hasText: claveA }).first().textContent())! });
    await altaAz.getByRole('button', { name: 'Agregar nivel' }).click();
    await expect(altaAz).toHaveCount(0);
    await expect.poll(async () => (await lista()).niveles.filter((n) => n.planta_tipo === 'azotea').length).toBe(1);
    const azotea = (await lista()).niveles.find((n) => n.planta_tipo === 'azotea')!;
    expect(azotea.altura_m).toBeNull();
    expect(azotea.partida_sugerida_id).toBeNull();
    expect(azotea.faltas.join(' ')).not.toContain('no tiene partida');

    // --- 3. Un muro en la azotea (sin losa): no pide techo y se mide con las cotas que tenga ------------------------------------
    const muro = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${hoja.id}/trazos`, {
      version_plano: 1,
      fuente: 'pdf',
      geometria_wkt: 'LINESTRING(0 0, 10 0)',
      grosor_m: '0.15',
      alineacion: 'centro',
      nivel_piso_techo_id: primero.id,
      enlaces: [],
    });
    expect((await llamarApi<{ altura_efectiva_m: string }>(request, 'control', 'GET', `/trazos/${muro.trazo_id}/muro`)).altura_efectiva_m).toBeTruthy();

    // --- 4. En teléfono la línea del nivel nace recogida: «3.00 m · piso +0.00», y se abre a los campos --------------------------
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${hoja.id}`);
    const resumen = page.getByTestId('resumen-del-nivel').first();
    await expect(resumen).toContainText('3.00 m · piso +0.00');
    await expect(page.getByRole('textbox', { name: 'Piso a techo del nivel 1' })).toBeHidden();
    await resumen.click();
    await expect(page.getByRole('textbox', { name: 'Piso a techo del nivel 1' })).toBeVisible();
  });

  test('con el catálogo de un presupuesto real (NIV-n): la cimentación se da de alta sin altura, la pestaña dice «PB» y lo que no parece planta va en «Otros capítulos»', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const n = (Date.now() % 90000) + 10000;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `CNR-${sufijo}`,
    });
    const hoja = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `Hoja real ${sufijo}`, archivo_url: 'planos/pb.pdf' });
    await llamarApi(request, 'control', 'POST', '/niveles', { clave: `NIV-${n}`, descripcion: 'CIMENTACIÓN' });
    await llamarApi(request, 'control', 'POST', '/niveles', { clave: `NIV-${n + 1}`, descripcion: 'PLANTA BAJA' });
    await llamarApi(request, 'control', 'POST', '/niveles', { clave: `NIV-${n + 2}`, descripcion: `ACABADOS ${sufijo}` });

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${hoja.id}`);
    const barra = page.getByTestId('barra-de-niveles');

    await barra.getByRole('button', { name: '+ Nivel' }).click();
    const alta = page.getByRole('dialog', { name: 'Agregar un nivel' });
    const planta = alta.getByLabel('Planta', { exact: true });
    // Lo que no parece planta no se mezcla con las plantas: va aparte, en «Otros capítulos».
    await expect(planta.locator('optgroup[label="Otros capítulos"] option', { hasText: `ACABADOS ${sufijo}` })).toHaveCount(1);
    await expect(planta.locator('optgroup[label="Del catálogo"] option', { hasText: 'ACABADOS' })).toHaveCount(0);
    // La cimentación no pide altura: se da de alta con el nombre y ya.
    await planta.selectOption({ label: (await planta.locator('option', { hasText: 'CIMENTACIÓN' }).first().textContent())! });
    await alta.getByRole('button', { name: 'Agregar nivel' }).click();
    await expect(alta).toHaveCount(0);
    await expect(barra.getByRole('button', { name: /^0 CIM/ })).toBeVisible();

    await barra.getByRole('button', { name: '+ Nivel' }).click();
    const alta2 = page.getByRole('dialog', { name: 'Agregar un nivel' });
    const planta2 = alta2.getByLabel('Planta', { exact: true });
    await planta2.selectOption({ label: (await planta2.locator('option', { hasText: 'PLANTA BAJA' }).first().textContent())! });
    await alta2.getByLabel('Piso a techo (m)').fill('3');
    await alta2.getByRole('button', { name: 'Agregar nivel' }).click();
    await expect(alta2).toHaveCount(0);
    // La pestaña dice la planta en corto, no el código del catálogo.
    await expect(barra.getByRole('button', { name: /^1 PB \+3\.00/ })).toBeVisible();
    await expect(barra.getByText(`NIV-${n + 1}`)).toHaveCount(0);
  });
});
