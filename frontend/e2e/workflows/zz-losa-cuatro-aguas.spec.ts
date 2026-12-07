import { entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, test } from '../infraestructura';

/**
 * Losa a cuatro aguas (fase 1.2d): faldones en esquina con limatesas y cumbrera.
 *
 *  1. Una losa de 10 × 4 m que sube de 3.00 m (alero) con 50 %: cumbrera a 4.00 m de 6 m de largo, dos trapecios de 16 m² y dos testeros de 4 m².
 *     Control de obra la captura en pantalla (modo «Cuatro aguas»): el panel muestra los faldones triangulares y trapezoidales y la matriz mide el área real (40 × √1.25 = 44.72 m²).
 *  2. Un muro sobre la cumbrera toma la altura variable (sube de 3.00 a 4.00, 6 m a 4.00 y baja): 76 m² por dos caras.
 *  3. Un muro de alero es de altura pareja (3.00 m): 10 m × 3.00 m × 2 caras = 60 m²; el testero también.
 *
 * Todo con datos propios del spec (obra y plano nuevos): no toca el rango de alturas de castillos de otros specs.
 */

const ROLES_M = ['control'] as const;
const LOSA = 'POLYGON((0 -4, 10 -4, 10 0, 0 0, 0 -4))';

test.describe('Cuantificador · losa a cuatro aguas', () => {
  test.skip(!hayRoles(...ROLES_M), motivoSinRoles(...ROLES_M));
  test.setTimeout(240_000);

  test('Control de obra: la cubierta a cuatro aguas se mide con su área real y los muros de abajo toman su altura', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `CA-${sufijo}`,
    });
    const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'PB cuatro aguas', archivo_url: 'planos/losa-cuatro-aguas.dwg' });
    const nombre = `Cubierta ${sufijo}`;
    const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre, espesor_m: '0.12', altura_libre_m: '3.00' });
    const poligono = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: LOSA, enlaces: [] });
    await llamarApi(request, 'control', 'PUT', `/trazos/${poligono.trazo_id}/losa`, { zona_id: zona.id });
    const muroEn = (wkt: string) =>
      llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, {
        version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, grosor_m: '0.15', alineacion: 'centro',
        enlaces: [{ medida: 'longitud', factor: '1', actividad_id: actividad!.id, conversion: { modo: 'area', mide: 'cara2', cara: 'int', lado: 'der' } }],
      });
    const cantidad = async (trazo: string) => {
      const f = (await llamarApi<{ features: { properties: { trazo_id: string; enlaces: { cantidad: number; vigente: boolean }[] } }[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`)).features;
      return f.find((x) => x.properties.trazo_id === trazo)!.properties.enlaces.filter((e) => e.vigente).reduce((s, e) => s + Number(e.cantidad), 0);
    };

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad!.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const panel = page.getByTestId('zonas-de-losa');
    const zonaEl = panel.getByTestId('zona-de-losa').filter({ hasText: nombre });

    // En pantalla: se captura a cuatro aguas (alero a 3.00 m, 50 %).
    await zonaEl.getByRole('button', { name: 'Editar' }).click();
    const form = panel.getByRole('group', { name: 'Datos de la losa' });
    await form.getByLabel('Losa inclinada').check();
    await form.getByLabel('Modo de la inclinación').selectOption('cuatro_aguas');
    await form.getByLabel('Altura del alero en todo el perímetro (m)').fill('3.00');
    await form.getByLabel('Pendiente de los faldones (%)').fill('50');
    await form.getByRole('button', { name: 'Guardar losa' }).click();
    const faldones = zonaEl.getByTestId('losa-inclinada');
    await expect(faldones).toContainText('cuatro_aguas');
    await expect(faldones).toContainText('trapezoidal 50.0 %');
    await expect(faldones).toContainText('triangular 50.0 %');
    await zonaEl.getByRole('button', { name: `Matriz de conceptos de ${nombre}` }).click();
    await expect(zonaEl.getByTestId('matriz-de-la-zona').getByTestId('matriz-resumen')).toContainText('Área 44.72 m²');

    // El muro sobre la cumbrera: (2 × 3.50 + 6 × 4.00 + 2 × 3.50) × 2 caras = 76 m².
    const cumbrera = await muroEn('LINESTRING(0 -2, 10 -2)');
    expect(await cantidad(cumbrera.trazo_id)).toBeCloseTo(76, 3);
    const resolucion = await llamarApi<{ tramos: { altura_m: string; altura_fin_m: string | null }[] }>(request, 'control', 'GET', `/trazos/${cumbrera.trazo_id}/zonas-de-losa`);
    expect(resolucion.tramos.map((t) => [Number(t.altura_m), t.altura_fin_m == null ? null : Number(t.altura_fin_m)])).toEqual([[3, 4], [4, null], [4, 3]]);

    // Los muros de alero y de testero son de altura pareja: 3.00 m.
    expect(await cantidad((await muroEn('LINESTRING(0 -4, 10 -4)')).trazo_id)).toBeCloseTo(60, 3);
    expect(await cantidad((await muroEn('LINESTRING(10 -4, 10 0)')).trazo_id)).toBeCloseTo(24, 3);
  });
});
