import { entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, test } from '../infraestructura';

/**
 * Losas inclinadas (fase 1.2c): la losa marca la altura de piso a techo y los muros de abajo la toman; una losa inclinada se captura de tres formas
 * (bordes, pendiente, aguas) y se mide con su área REAL.
 *
 *  1. Una losa de 10 × 4 m que sube de 2.50 a 4.00 m (15 %) se ve en el panel con su pendiente y su matriz mide el área real (40 × √(1 + 0.15²) = 40.45 m²).
 *  2. Un muro de 10 m bajo ella nace con el trapecio: 10 m × 3.25 m de altura media; la resolución del muro lo dice por tramo.
 *  3. Control de obra la cambia en pantalla a dos aguas (aleros a 3.00 m, cumbrera a 4.50 m): el panel muestra los dos faldones y el muro pasa a pentágono.
 *
 * Todo con datos propios del spec (obra y plano nuevos): no toca el rango de alturas de castillos de otros specs.
 */

const ROLES_M = ['control'] as const;
const LOSA = 'POLYGON((0 -4, 10 -4, 10 0, 0 0, 0 -4))';
const MURO = 'LINESTRING(0 -2, 10 -2)';

test.describe('Cuantificador · losa inclinada', () => {
  test.skip(!hayRoles(...ROLES_M), motivoSinRoles(...ROLES_M));
  test.setTimeout(240_000);

  test('Control de obra: la losa inclinada se mide con su área real y el muro de abajo es un trapecio; a dos aguas, un pentágono', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `LI-${sufijo}`,
    });
    const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'PB inclinada', archivo_url: 'planos/losa-inclinada.dwg' });
    const nombre = `Techo ${sufijo}`;
    const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, {
      nombre,
      espesor_m: '0.12',
      altura_libre_m: '3.00',
      inclinacion: { modo: 'bordes', direccion_grados: 0, altura_arranque_m: '2.5', altura_opuesta_m: '4.0' },
    });
    const poligono = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: LOSA, enlaces: [] });
    await llamarApi(request, 'control', 'PUT', `/trazos/${poligono.trazo_id}/losa`, { zona_id: zona.id });
    const muro = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, {
      version_plano: 1, fuente: 'pdf', geometria_wkt: MURO, grosor_m: '0.15', alineacion: 'centro',
      enlaces: [{ medida: 'longitud', factor: '1', actividad_id: actividad!.id, conversion: { modo: 'area', mide: 'cara2', cara: 'int', lado: 'der' } }],
    });
    const cantidad = async () => {
      const f = (await llamarApi<{ features: { properties: { trazo_id: string; enlaces: { cantidad: number; vigente: boolean }[] } }[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`)).features;
      return f.find((x) => x.properties.trazo_id === muro.trazo_id)!.properties.enlaces.filter((e) => e.vigente).reduce((s, e) => s + Number(e.cantidad), 0);
    };
    expect(await cantidad()).toBeCloseTo(65, 3); // 10 m × 3.25 m de altura media × 2 caras

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad!.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const panel = page.getByTestId('zonas-de-losa');
    const zonaEl = panel.getByTestId('zona-de-losa').filter({ hasText: nombre });
    await expect(zonaEl.getByTestId('losa-inclinada')).toContainText('15.0 %');
    await zonaEl.getByRole('button', { name: `Matriz de conceptos de ${nombre}` }).click();
    await expect(zonaEl.getByTestId('matriz-de-la-zona').getByTestId('matriz-resumen')).toContainText('Área 40.45 m²');

    const resolucion = await llamarApi<{ tramos: { altura_m: string; altura_fin_m: string | null; altura_media_m: string; area_m2: string }[] }>(request, 'control', 'GET', `/trazos/${muro.trazo_id}/zonas-de-losa`);
    expect(resolucion.tramos).toHaveLength(1);
    expect(Number(resolucion.tramos[0]!.altura_media_m)).toBeCloseTo(3.25, 3);
    expect(Number(resolucion.tramos[0]!.area_m2)).toBeCloseTo(32.5, 3);

    // En pantalla: se cambia a dos aguas (aleros a 3.00 m, una cumbrera a 4.50 m a la mitad).
    await zonaEl.getByRole('button', { name: 'Editar' }).click();
    const form = panel.getByRole('group', { name: 'Datos de la losa' });
    await expect(form.getByLabel('Losa inclinada')).toBeChecked();
    await form.getByLabel('Modo de la inclinación').selectOption('aguas');
    await form.getByLabel('Altura en el borde de arranque (m)').fill('3.00');
    await form.getByLabel('Altura en el borde opuesto (m)').fill('3.00');
    await form.getByLabel('Cumbreras (altura o altura@posición, separadas por coma)').fill('4.5');
    await form.getByRole('button', { name: 'Guardar losa' }).click();
    await expect(zonaEl.getByTestId('losa-inclinada')).toContainText('30.0 %');
    await expect(zonaEl.getByTestId('losa-inclinada')).toContainText('-30.0 %');

    // Un muro nuevo bajo las dos aguas es el pentágono: (5 × 3.75 + 5 × 3.75) × 2 caras = 75 m².
    const nuevo = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, {
      version_plano: 1, fuente: 'pdf', geometria_wkt: 'LINESTRING(0 -1, 10 -1)', grosor_m: '0.15', alineacion: 'centro',
      enlaces: [{ medida: 'longitud', factor: '1', actividad_id: actividad!.id, conversion: { modo: 'area', mide: 'cara2', cara: 'int', lado: 'der' } }],
    });
    const dos = await llamarApi<{ tramos: { area_m2: string }[] }>(request, 'control', 'GET', `/trazos/${nuevo.trazo_id}/zonas-de-losa`);
    expect(dos.tramos).toHaveLength(2);
    expect(dos.tramos.reduce((s, t) => s + Number(t.area_m2), 0)).toBeCloseTo(37.5, 3);
  });
});
