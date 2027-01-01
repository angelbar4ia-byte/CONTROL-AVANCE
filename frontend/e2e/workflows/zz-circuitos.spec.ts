import { entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Los circuitos eléctricos (0243): Control de obra pone focos, un apagador y contactos; el panel arma el cuadro, se pasa una salida a otro circuito y se vuelve a armar.
 *
 * Las salidas y el centro de carga se crean por la API (el punto del plano se elige en el visor, que otros specs ya cubren). No crea castillos: el rango 52.0 de `altoPropio` queda
 * reservado para él por si lo hiciera (infraestructura.ts).
 */

async function preparar(request: Parameters<typeof llamarApi>[0]) {
  const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase();
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `CIR-${sufijo}`,
  });
  const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Eléctrica', archivo_url: 'planos/ele.dwg' });
  const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre: `Sala ${sufijo}`, altura_libre_m: '2.50', espesor_m: '0.12' });
  const trazo = async (wkt: string) =>
    (await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] })).trazo_id;
  await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/origenes-de-instalacion`, { servicio: 'electrica', trazo_id: await trazo('POINT(10 0)') });
  for (const [wkt, aparato] of [['POINT(2 5)', 'centro'], ['POINT(6 5)', 'centro'], ['POINT(1 3)', 'apagador'], ['POINT(2 2)', 'contacto'], ['POINT(5 2)', 'contacto'], ['POINT(8 2)', 'contacto']] as const) {
    await llamarApi(request, 'control', 'POST', `/zonas-de-losa/${zona.id}/instalaciones-electricas`, { elemento_clave: 'SAL-ELE', trazo_id: await trazo(wkt), aparato });
  }
  return { obra, actividad: actividad!, plano };
}

test.describe('Cuantificador · circuitos eléctricos', () => {
  test.setTimeout(240_000);

  test('el cuadro se arma solo, una salida se pasa a otro circuito y volver a armar lo olvida', async ({ page, request }) => {
    const { obra, actividad, plano } = await preparar(request);
    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();

    const panel = page.getByTestId('circuitos-de-la-hoja');
    const circuitos = panel.getByTestId('circuito');
    await expect(circuitos).toHaveCount(2);
    const alumbrado = circuitos.filter({ hasText: 'Alumbrado' });
    const contactos = circuitos.filter({ hasText: 'Contactos' });
    await expect(alumbrado).toContainText('2 de 25 · 1 × 15 A · cal. 14');
    await expect(contactos).toContainText('3 de 10 · 1 × 20 A · cal. 12');
    await expect(panel).toContainText('Regla general; que lo confirme tu electricista.');

    // Pasar un contacto a un circuito nuevo.
    await contactos.getByRole('button', { name: /Contactos/ }).click();
    await contactos.getByLabel(/^Pasar a otro circuito/).first().selectOption('nuevo');
    await expect(circuitos).toHaveCount(3);
    await expect(panel.getByText('a mano')).toHaveCount(2);

    // Volver a armar pregunta, porque hay algo a mano, y deja lo de la regla.
    page.once('dialog', (d) => void d.accept());
    await panel.getByRole('button', { name: 'Volver a armar los circuitos' }).click();
    await expect(circuitos).toHaveCount(2);
    await expect(panel.getByText('a mano')).toHaveCount(0);
  });
});
