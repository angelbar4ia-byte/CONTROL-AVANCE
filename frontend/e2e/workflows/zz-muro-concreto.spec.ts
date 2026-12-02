import { altoPropio, entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, test } from '../infraestructura';

/**
 * El muro de concreto armado (MUR-CONCRETO): una línea del plano con su altura, su espesor y su parrilla; se paga con DOS conceptos nuevos propuestos, como los castillos
 * (EJ-850 concreto por m³ y EJ-851 acero con cimbra por m²).
 *
 *  1. La biblioteca trae Muros de concreto › MUR-CONCRETO y su tarjeta calcula con el espesor y la parrilla que se teclean; Costos propone los dos conceptos sin poder
 *     autorizarlos.
 *  2. Un muro de la zona toma su largo de la línea (10 m) y su altura de la cadena de alturas (3.00 m de la herramienta, luego 2.50 m del trazo): 30 m² y 3.600 m³ con 12 cm;
 *     los vanos restan y el castillo no. Se cambia el espesor y la parrilla, se asigna a un espacio (su concepto, aún propuesto, no cuenta en ninguna partida) y se quita.
 *  3. Costos lee los muros sin poder editarlos.
 *
 * Los muros se crean por la API (la línea del plano se elige en el visor, que otros specs ya cubren); el único castillo (un vano que no resta) toma su alto del rango 23.0 de
 * `altoPropio`, reservado para este spec (infraestructura.ts).
 */

const ROLES_C = ['control', 'costos'] as const;

async function prepararMuro(request: Parameters<typeof llamarApi>[0], prefijo: string) {
  const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase(); // único aun con varias repeticiones en el mismo milisegundo
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `${prefijo}-${sufijo}`,
  });
  const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Muros de concreto', archivo_url: 'planos/muros-de-concreto.dwg' });
  const nombre = `Muros ${sufijo}`;
  const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre, altura_libre_m: '3.00', espesor_m: '0.12' });
  const trazo = async (wkt: string) =>
    (await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] })).trazo_id;
  const linea = await trazo('LINESTRING(0 2, 10 2)'); // 10 unidades de plano = 10 m con la escala sin calibrar
  return { obra, actividad: actividad!, plano, zona, nombre, linea };
}

type Muro = { id: string; espesor_cm: number; parrillas: number; varilla_vertical: number; separacion_vertical_cm: number; espacio_id: string | null };

test.describe('Cuantificador · muro de concreto', () => {
  test.skip(!hayRoles(...ROLES_C), motivoSinRoles(...ROLES_C));
  test.setTimeout(240_000);

  test('la biblioteca trae el muro de concreto, su tarjeta calcula con la parrilla tecleada y Costos propone sus dos conceptos', async ({ page, request }) => {
    const { obra, plano } = await prepararMuro(request, 'MC');
    await page.setViewportSize({ width: 1400, height: 1100 });
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca.getByRole('button', { name: 'Expandir todo' }).click();
    await expect(biblioteca.getByRole('button', { name: /Muros de concreto/ })).toBeVisible();
    await biblioteca.getByRole('button', { name: /^MUR-CONCRETO\b/ }).click();
    const area = page.getByRole('region', { name: 'Elementos', exact: true });
    const tarjeta = area.getByRole('article', { name: /MUR-CONCRETO/ });
    await expect(tarjeta.getByTestId('muro-de-concreto-area')).toContainText('12.00 m² brutos − 0.00 m² de vanos = 12.00 m² netos');
    await expect(tarjeta.getByTestId('muro-de-concreto-volumen')).toContainText('Concreto 1.440 m³ (12.0 cm de espesor)'); // 12 m² × 0.12
    await expect(tarjeta.locator('[data-conceptos-del-muro-de-concreto] [data-concepto]')).toHaveCount(2);
    await expect(tarjeta.locator('[data-concepto="EJ-850"]')).toContainText('1.440 m³');
    await expect(tarjeta.locator('[data-concepto="EJ-851"]')).toContainText('12.000 m²');
    await expect(tarjeta.getByTestId('muro-de-concreto-sin-mano-de-obra')).toBeVisible();

    // El espesor y la parrilla se editan: el volumen y el acero cambian con ellos.
    await tarjeta.getByLabel('Espesor del muro en centímetros').fill('20');
    await expect(tarjeta.getByTestId('muro-de-concreto-volumen')).toContainText('Concreto 2.400 m³ (20.0 cm de espesor)');
    await tarjeta.getByLabel('Parrillas del muro').selectOption('2');
    await expect(tarjeta.getByTestId('muro-de-concreto-acero')).toContainText('Dos parrillas');
    await tarjeta.getByLabel('Vanos del muro en metros cuadrados').fill('2');
    await expect(tarjeta.getByTestId('muro-de-concreto-area')).toContainText('10.00 m² netos');

    // Costos propone los dos conceptos (clave provisional, sin precio) y no puede autorizarlos. La propuesta es de la organización y el ciclo es idempotente: en una base ya
    // usada pueden estar ya propuestos o autorizados, así que solo se pulsa el botón si alguno falta.
    const vigentes = async () =>
      (await llamarApi<{ concepto_clave: string; estado: string }[]>(request, 'control', 'GET', '/biblioteca-de-elementos/muro-de-concreto/MUR-CONCRETO/propuestas')).filter(
        (x) => x.estado !== 'rechazada',
      );
    const faltan = (await vigentes()).length < 2;
    if (faltan) {
      await tarjeta.getByRole('button', { name: 'Proponer los conceptos del muro de concreto' }).first().click();
      await expect.poll(async () => (await vigentes()).length).toBeGreaterThanOrEqual(2);
    }
    await page.reload();
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca2 = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca2.getByRole('button', { name: 'Expandir todo' }).click();
    await biblioteca2.getByRole('button', { name: /^MUR-CONCRETO\b/ }).click();
    const tarjeta2 = page.getByRole('region', { name: 'Elementos', exact: true }).getByRole('article', { name: /MUR-CONCRETO/ });
    for (const clave of ['EJ-850', 'EJ-851']) {
      await expect(tarjeta2.locator(`[data-concepto-propuesto="${clave}"]`)).toHaveAttribute('data-estado-propuesta', /^(pendiente|autorizada)$/);
    }
    await expect(tarjeta2.getByRole('button', { name: 'Autorizar' })).toHaveCount(0); // Costos no autoriza
    await expect(tarjeta2.getByText('M1')).toBeVisible();
  });

  test('Control de obra: el muro de la zona toma largo y altura de la línea, el vano resta y el castillo no, edita el espesor y la parrilla, se asigna a un espacio y se quita', async ({
    page,
    request,
  }) => {
    const { obra, actividad, plano, zona, nombre, linea } = await prepararMuro(request, 'MD');
    const muros = async () => llamarApi<Muro[]>(request, 'control', 'GET', `/zonas-de-losa/${zona.id}/muros-de-concreto`);
    await llamarApi(request, 'control', 'POST', `/zonas-de-losa/${zona.id}/muros-de-concreto`, { trazo_id: linea });

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaEl.getByRole('button', { name: `Muros de concreto de ${nombre}` }).click();
    const panel = zonaEl.getByTestId('muros-de-concreto-de-la-zona');
    const muro = panel.locator('[data-muro-de-concreto-de-la-zona]').first();
    const resumen = muro.getByTestId('muro-de-concreto-de-la-zona-resumen');
    // Sin altura propia vale la de la herramienta de trazo: 10 m × 3.00 m = 30 m² y 3.600 m³ con 12 cm.
    await expect(resumen).toContainText('10.00 m de largo × 3.00 m de alto (de la herramienta (3.00 m))');
    await expect(resumen).toContainText('30.00 m² netos · 3.600 m³ de concreto');
    await expect(panel.getByTestId('muros-de-concreto-resumen')).toContainText('EJ-850 3.600 m³ · EJ-851 30.000 m²');

    // La altura propia del trazo manda; un vano resta y un castillo no.
    await llamarApi(request, 'control', 'PUT', `/trazos/${linea}/muro`, { altura_m: '2.5', caras: 2 });
    await llamarApi(request, 'control', 'POST', `/trazos/${linea}/vanos`, { clave: 'P-1', tipo: 'puerta', ancho_m: '1', alto_m: '2', posicion_m: '1' });
    await llamarApi(request, 'control', 'PUT', `/trazos/${linea}/muro/clasificacion`, { tipo: 'con_cadena' });
    await llamarApi(request, 'control', 'POST', `/trazos/${linea}/vanos`, { clave: 'K-01', tipo: 'castillo', ancho_m: '0.15', alto_m: String(altoPropio(23.0)), posicion_m: '5' });
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaDeNuevo = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaDeNuevo.getByRole('button', { name: `Muros de concreto de ${nombre}` }).click();
    const panel2 = zonaDeNuevo.getByTestId('muros-de-concreto-de-la-zona');
    const resumen2 = panel2.getByTestId('muro-de-concreto-de-la-zona-resumen');
    await expect(resumen2).toContainText('10.00 m de largo × 2.50 m de alto (del trazo)');
    await expect(resumen2).toContainText('25.00 m² − 2.00 m² de vanos = 23.00 m² netos'); // el castillo no resta
    await expect(resumen2).toContainText('2.760 m³ de concreto'); // 23 × 0.12

    // El espesor y la parrilla se editan por muro.
    await panel2.getByLabel('Espesor del muro de concreto 1').fill('20');
    await panel2.getByLabel('Parrillas del muro de concreto 1').selectOption('2');
    await panel2.getByLabel('Varilla vertical del muro de concreto 1').selectOption('4');
    await panel2.getByLabel('Separación vertical del muro de concreto 1').fill('25');
    await panel2.getByRole('button', { name: 'Guardar el muro de concreto 1' }).click();
    await expect(resumen2).toContainText('4.600 m³ de concreto'); // 23 × 0.20
    expect((await muros())[0]).toMatchObject({ espesor_cm: 20, parrillas: 2, varilla_vertical: 4, separacion_vertical_cm: 25 });

    // Asignarlo a un espacio: su concepto sigue siendo una propuesta y no cuenta en ninguna partida.
    const espacio = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/espacios`, { nombre: 'Muro norte', tipo: 'otro' });
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaFinal = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaFinal.getByRole('button', { name: `Muros de concreto de ${nombre}` }).click();
    const panel3 = zonaFinal.getByTestId('muros-de-concreto-de-la-zona');
    await panel3.getByLabel('Espacio del muro de concreto 1').selectOption(espacio.id);
    await expect.poll(async () => (await muros())[0]?.espacio_id).toBe(espacio.id);
    const filas = panel3.getByRole('table', { name: 'Lo que paga el muro de concreto de cada espacio' }).locator('tr[data-espacio="Muro norte"]');
    await expect(filas).toHaveCount(2);
    await expect(filas.first()).toHaveAttribute('data-estado-de-partida', 'propuesto');

    // Los dos conceptos propuestos se ven en el muro (el ciclo es idempotente: se proponen por la API si faltan) y se quita el muro.
    await llamarApi(request, 'control', 'POST', '/biblioteca-de-elementos/muro-de-concreto/MUR-CONCRETO/propuestas/concepto');
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaConConceptos = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaConConceptos.getByRole('button', { name: `Muros de concreto de ${nombre}` }).click();
    const panel4 = zonaConConceptos.getByTestId('muros-de-concreto-de-la-zona');
    await expect(panel4.locator('[data-muro-de-concreto-de-la-zona]').getByText(/EJ-850 · (autorizado|propuesto, pendiente)/)).toBeVisible();
    await expect(panel4.locator('[data-muro-de-concreto-de-la-zona]').getByText(/EJ-851 · (autorizado|propuesto, pendiente)/)).toBeVisible();
    await panel4.getByRole('button', { name: 'Quitar el muro de concreto 1' }).click();
    await expect(panel4.locator('[data-muro-de-concreto-de-la-zona]')).toHaveCount(0);
    await expect.poll(async () => (await muros()).length).toBe(0);
  });

  test('Costos lee los muros de concreto sin editarlos', async ({ page, request }) => {
    const { obra, actividad, plano, zona, nombre, linea } = await prepararMuro(request, 'ME');
    await llamarApi(request, 'control', 'POST', `/zonas-de-losa/${zona.id}/muros-de-concreto`, { trazo_id: linea });
    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaEl.getByRole('button', { name: `Muros de concreto de ${nombre}` }).click();
    const panel = zonaEl.getByTestId('muros-de-concreto-de-la-zona');
    await expect(panel.locator('[data-muro-de-concreto-de-la-zona]')).toHaveCount(1);
    await expect(panel.getByLabel('Espesor del muro de concreto 1')).toBeDisabled();
    await expect(panel.getByLabel('Espacio del muro de concreto 1')).toBeDisabled();
    await expect(panel.getByRole('button', { name: /^Quitar el muro de concreto/ })).toHaveCount(0);
  });
});
