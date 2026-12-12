import { entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Fase 3.2 · las cotas son del nivel y se editan en un solo lugar con dos accesos: el engrane de la barra de niveles y el de la pestaña Planos, donde además se asigna cada hoja a un
 * nivel. «+ Nivel» da de alta un nivel del catálogo en la obra (con su número de nivel y sus cotas); la pestaña de nivel lleva a la hoja que apunta a él. Se comprueba lo que guarda el
 * servidor (niveles de la obra y nivel de cada hoja) y el texto de la altura libre, no los pixeles.
 */

interface NivelesDeLaObra {
  niveles: { id: string; clave: string; tipo: string; numero_de_nivel: number | null; cota_piso_m: string | null; altura_entrepiso_m: string | null; espesor_losa_m: string | null; altura_libre_m: string | null; n_hojas: number }[];
}

test.describe('Cuantificador · niveles y cotas', () => {
  test.setTimeout(120_000);

  test('dar de alta el nivel con sus cotas, asignar la hoja y editar las cotas desde Planos', async ({ page, request, browser }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `NIV-${sufijo}`,
    });
    const hojaA = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `Arquitectónica ${sufijo}`, archivo_url: 'planos/a.dwg' });
    await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `Estructural ${sufijo}`, archivo_url: 'planos/b.dwg' });
    const niveles = () => llamarApi<NivelesDeLaObra>(request, 'control', 'GET', `/obras/${obra.id}/niveles`);
    expect((await niveles()).niveles).toHaveLength(0);

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${hojaA.id}`);
    const barra = page.getByTestId('barra-de-niveles');

    // --- 1. «+ Nivel»: da de alta la planta baja con su número y sus cotas ---------------------------------------
    await barra.getByRole('combobox', { name: 'Agregar un nivel a la obra' }).selectOption({ label: 'PB · Planta baja' });
    const cotas = page.getByRole('dialog', { name: 'Cotas del nivel PB' });
    await expect(cotas).toBeVisible();
    await cotas.getByRole('textbox', { name: 'Número de nivel' }).fill('1');
    await cotas.getByRole('textbox', { name: 'Cota del piso (m)' }).fill('0');
    await cotas.getByRole('textbox', { name: 'Altura de entrepiso (m)' }).fill('3');
    await cotas.getByRole('textbox', { name: 'Espesor de la losa (m)' }).fill('0.12');
    await expect(cotas.getByTestId('altura-libre-del-nivel')).toContainText('2.88 m');
    await cotas.getByRole('button', { name: 'Dar de alta el nivel' }).click();
    await expect(cotas).toHaveCount(0);

    const pb = (await niveles()).niveles.find((n) => n.clave === 'PB')!;
    expect(pb).toMatchObject({ tipo: 'planta', numero_de_nivel: 1, n_hojas: 0 });
    expect(Number(pb.altura_entrepiso_m)).toBe(3);
    expect(Number(pb.altura_libre_m)).toBeCloseTo(2.88, 3);
    await expect(barra.getByRole('button', { name: /PB/ }).first()).toBeVisible();

    // Una hoja sin asignar no lleva al nivel: lo dice.
    await barra.getByRole('button', { name: /^1 PB/ }).click();
    await expect(page.getByText('Ninguna hoja está asignada al nivel PB')).toBeVisible();

    // --- 2. Planos: la hoja se asigna a su nivel --------------------------------------------------------------------
    await page.getByRole('tab', { name: /^Planos/ }).click();
    const selector = page.getByRole('combobox', { name: new RegExp(`^Nivel de la hoja Arquitectónica ${sufijo}`) });
    await selector.selectOption({ label: 'PB · Planta baja' });
    await expect.poll(async () => (await niveles()).niveles.find((n) => n.clave === 'PB')!.n_hojas).toBe(1);
    await expect(barra.getByRole('button', { name: /^1 PB/ })).toHaveAttribute('aria-pressed', 'true');

    // --- 3. Planos da acceso a las mismas cotas ----------------------------------------------------------------------
    await page.getByRole('button', { name: new RegExp(`^Cotas del nivel de la hoja Arquitectónica ${sufijo}`) }).click();
    const mismas = page.getByRole('dialog', { name: 'Cotas del nivel PB' });
    await expect(mismas.getByRole('textbox', { name: 'Espesor de la losa (m)' })).toHaveValue('0.12');
    await mismas.getByRole('textbox', { name: 'Espesor de la losa (m)' }).fill('0.15');
    await mismas.getByRole('button', { name: 'Guardar el nivel' }).click();
    await expect(mismas).toHaveCount(0);
    await expect.poll(async () => Number((await niveles()).niveles.find((n) => n.clave === 'PB')!.espesor_losa_m)).toBe(0.15);

    // --- 4. El engrane de la barra abre las mismas cotas, y un valor que el servidor rechaza se avisa ---------------
    await barra.getByRole('button', { name: 'Cotas del nivel PB' }).click();
    const otra = page.getByRole('dialog', { name: 'Cotas del nivel PB' });
    await expect(otra.getByTestId('altura-libre-del-nivel')).toContainText('2.85 m');
    await otra.getByRole('textbox', { name: 'Espesor de la losa (m)' }).fill('3');
    await otra.getByRole('button', { name: 'Guardar el nivel' }).click();
    await expect(otra.getByRole('alert')).toContainText('menor que la altura de entrepiso');
    await otra.getByRole('button', { name: 'Cancelar' }).click();
    expect(Number((await niveles()).niveles.find((n) => n.clave === 'PB')!.espesor_losa_m)).toBe(0.15);

    // --- 5. Costos (que no es Control de obra) las lee pero no las cambia ---------------------------------------------------
    const contexto = await browser.newContext();
    const costos = await contexto.newPage();
    await entrarComo(costos, 'costos');
    await costos.goto(`/cuantificador?obra=${obra.id}&plano=${hojaA.id}`);
    const barraDeCostos = costos.getByTestId('barra-de-niveles');
    await expect(barraDeCostos.getByRole('combobox', { name: 'Agregar un nivel a la obra' })).toHaveCount(0);
    await barraDeCostos.getByRole('button', { name: 'Cotas del nivel PB' }).click();
    const lectura = costos.getByRole('dialog', { name: 'Cotas del nivel PB' });
    await expect(lectura.getByRole('textbox', { name: 'Espesor de la losa (m)' })).toBeDisabled();
    await expect(lectura.getByRole('button', { name: 'Guardar el nivel' })).toHaveCount(0);
    await contexto.close();
  });
});
