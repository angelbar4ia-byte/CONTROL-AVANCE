import { darNivelAlPlano, entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, test } from '../infraestructura';

/**
 * Zona sin losa (fase 1.2b): Control de obra marca una losa como VACÍO del nivel (la doble altura, el cubo de una escalera) desde el panel de zonas. El vacío no es losa:
 * sus polígonos no generan cantidades de losa y su área se descuenta de la losa del nivel que los contiene. Quitar la marca los devuelve a la losa.
 */

const ROLES_V = ['control'] as const;

test.describe('Cuantificador · zona sin losa', () => {
  test.skip(!hayRoles(...ROLES_V), motivoSinRoles(...ROLES_V));
  test.setTimeout(120_000);

  test('un vacío del nivel se marca en el panel y descuenta su área de la losa que lo contiene', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `SL-${sufijo}`,
    });
    const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Nivel 2', archivo_url: 'planos/sl.dwg' });
    await darNivelAlPlano(request, plano.id);
    const losa = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre: 'Losa del nivel 2', altura_libre_m: '3', espesor_m: '0.12' });
    const poligono = async (wkt: string, zonaId: string) => {
      const t = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] });
      await llamarApi(request, 'control', 'PUT', `/trazos/${t.trazo_id}/losa`, { zona_id: zonaId });
    };
    await poligono('POLYGON((0 -4, 6 -4, 6 0, 0 0, 0 -4))', losa.id); // 24 m²
    const area = async (zonaId: string) => Number((await llamarApi<{ area_m2: number }>(request, 'control', 'GET', `/zonas-de-losa/${zonaId}/matriz`)).area_m2);
    expect(await area(losa.id)).toBeCloseTo(24, 6);

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad!.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const panel = page.getByTestId('zonas-de-losa');

    // El vacío se crea con la marca «sin losa» y se ve como tal.
    await panel.getByRole('button', { name: 'Nueva losa' }).click();
    await panel.getByLabel('Nombre de la losa').fill('Cubo de escalera');
    // El vacío no es losa: no exige altura libre ni espesor (el nivel de este plano tampoco los trae).
    await panel.getByLabel('Sin losa (vacío)').check();
    await panel.getByRole('button', { name: 'Guardar losa' }).click();
    const cubo = panel.getByTestId('zona-de-losa').filter({ hasText: 'Cubo de escalera' });
    await expect(cubo.getByTestId('zona-sin-losa')).toBeVisible();
    await expect(panel.getByTestId('zona-de-losa').filter({ hasText: 'Losa del nivel 2' }).getByTestId('zona-sin-losa')).toHaveCount(0);

    // Su polígono (2 × 2 = 4 m², dentro de la losa) descuenta de ella, y el vacío no cuenta nada de losa.
    const zonas = (await llamarApi<{ zonas: { id: string; nombre: string; sin_losa: boolean }[] }>(request, 'control', 'GET', `/planos/${plano.id}/zonas-de-losa`)).zonas;
    const vacio = zonas.find((z) => z.nombre === 'Cubo de escalera')!;
    expect(vacio.sin_losa).toBe(true);
    await poligono('POLYGON((1 -3, 3 -3, 3 -1, 1 -1, 1 -3))', vacio.id);
    expect(await area(losa.id)).toBeCloseTo(20, 6);
    expect(await area(vacio.id)).toBe(0);

    // Quitar la marca desde el panel devuelve el polígono a la losa.
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    await panel.getByTestId('zona-de-losa').filter({ hasText: 'Cubo de escalera' }).getByRole('button', { name: 'Editar' }).click();
    // Una losa con losa sí necesita sus cotas (aquí el nivel no las trae): se las ajusta antes de quitar la marca.
    await panel.getByLabel('Altura libre (m)').fill('3');
    await panel.getByLabel('Espesor de la losa (m)').fill('0.12');
    await panel.getByLabel('Sin losa (vacío)').uncheck();
    await panel.getByRole('button', { name: 'Guardar losa' }).click();
    await expect(panel.getByTestId('zona-sin-losa')).toHaveCount(0);
    expect(await area(losa.id)).toBeCloseTo(24, 6);
    expect(await area(vacio.id)).toBeCloseTo(4, 6);
  });
});
