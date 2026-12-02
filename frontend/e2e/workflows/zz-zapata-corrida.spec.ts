import { entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, solicitarApi, test } from '../infraestructura';

/**
 * La zapata corrida (ZAP-CORRIDA): una línea del plano con ancho, peralte y desplante (cotas); concreto, acero y cimbra por geometría, con la excavación y el relleno de la zanja
 * incluidos (sin concepto aparte). Se paga con UN concepto nuevo propuesto (EJ-860, por metro). Una línea mide un solo cimiento.
 *
 *  1. La biblioteca trae Zapatas › ZAP-CORRIDA y su tarjeta calcula con la sección, las cotas y la holgura que se teclean; el concepto se propone con clave provisional y Costos no
 *     puede autorizarlo.
 *  2. Una zapata de la zona toma su longitud de la línea (10 m) y su zanja de las cotas: desplante −0.80 m y terreno en el piso de la zona (0.00) con 60 × 20 cm son 1.200 m³ de
 *     concreto, 6.400 m³ de excavación (zanja de 80 cm) y 5.200 m³ de relleno. Se cambia el desplante a un punto de nivel exterior, la sección y la holgura, se asigna a un espacio
 *     (su concepto, aún propuesto, no cuenta en ninguna partida) y se quita. La misma línea no admite además un muro de cimentación (un solo cimiento por línea).
 *  3. Costos lee las zapatas sin poder editarlas.
 *
 * Las zapatas se crean por la API (la línea del plano se elige en el visor, que otros specs ya cubren); el spec no crea castillos: el rango 23.1 de `altoPropio` queda
 * reservado para él por si lo hiciera (infraestructura.ts).
 */

const ROLES_Z = ['control', 'costos'] as const;

async function prepararZapata(request: Parameters<typeof llamarApi>[0], prefijo: string) {
  const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase(); // único aun con varias repeticiones en el mismo milisegundo
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `${prefijo}-${sufijo}`,
  });
  const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Zapatas corridas', archivo_url: 'planos/zapatas-corridas.dwg' });
  const nombre = `Zapatas ${sufijo}`;
  const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre, altura_libre_m: '0.50', espesor_m: '0.14' });
  const trazo = async (wkt: string) =>
    (await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] })).trazo_id;
  const linea = await trazo('LINESTRING(0 2, 10 2)'); // 10 unidades de plano = 10 m con la escala sin calibrar
  const otra = await trazo('LINESTRING(0 5, 6 5)');
  const punto = await trazo('POINT(3 3)');
  await llamarApi(request, 'control', 'PUT', `/trazos/${punto}/nivel-exterior`, { cota_m: '-1.20', rotulo: 'Desplante norte' });
  return { obra, actividad: actividad!, plano, zona, nombre, linea, otra, punto };
}

type Zapata = { id: string; cota_desplante_m: number | null; punto_nivel_id: string | null; ancho_cm: number; peralte_cm: number; holgura_zanja_cm: number; espacio_id: string | null };

test.describe('Cuantificador · zapata corrida', () => {
  test.skip(!hayRoles(...ROLES_Z), motivoSinRoles(...ROLES_Z));
  test.setTimeout(240_000);

  test('la biblioteca trae la zapata corrida, su tarjeta calcula con la sección y la holgura tecleadas y Costos propone su concepto', async ({ page, request }) => {
    const { obra, plano } = await prepararZapata(request, 'ZB');
    await page.setViewportSize({ width: 1400, height: 1100 });
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca.getByRole('button', { name: 'Expandir todo' }).click();
    await expect(biblioteca.getByRole('button', { name: /Zapatas corridas/ })).toBeVisible();
    await biblioteca.getByRole('button', { name: /^ZAP-CORRIDA\b/ }).click();
    const area = page.getByRole('region', { name: 'Elementos', exact: true });
    const tarjeta = area.getByRole('article', { name: /ZAP-CORRIDA/ });
    await expect(tarjeta.getByTestId('zapata-seccion')).toContainText('Sección 60 × 20 cm · desplante -0.80 m · zanja de 80 cm de ancho y 0.80 m de profundidad');
    await expect(tarjeta.getByTestId('zapata-volumenes')).toContainText('Concreto 1.200 m³ · cimbra 4.00 m² · excavación 6.400 m³ · relleno 5.200 m³');
    await expect(tarjeta.locator('[data-conceptos-de-la-zapata-corrida] [data-concepto]')).toHaveCount(1);
    await expect(tarjeta.locator('[data-concepto="EJ-860"]')).toContainText('10.000 m');
    await expect(tarjeta.getByTestId('zapata-sin-mano-de-obra')).toBeVisible();

    // La sección, el desplante y la holgura se editan: el concreto, la excavación y el relleno cambian con ellos.
    await tarjeta.getByLabel('Ancho de la zapata en centímetros').fill('80');
    await tarjeta.getByLabel('Peralte de la zapata en centímetros').fill('25');
    await tarjeta.getByLabel('Holgura de la zanja en centímetros').fill('40');
    await tarjeta.getByLabel('Cota de desplante de la zapata en metros').fill('-1.2');
    await expect(tarjeta.getByTestId('zapata-volumenes')).toContainText('Concreto 2.000 m³'); // 0.80 × 0.25 × 10
    await expect(tarjeta.getByTestId('zapata-volumenes')).toContainText('excavación 14.400 m³'); // (0.80 + 0.40) × 1.2 × 10
    await expect(tarjeta.getByTestId('zapata-volumenes')).toContainText('relleno 12.400 m³'); // 14.4 − 2.0
    // Un terreno por debajo del desplante no se calcula y lo dice.
    await tarjeta.getByLabel('Cota del terreno en metros').fill('-2');
    await expect(tarjeta.getByRole('alert')).toContainText('El terreno debe estar por encima del desplante');
    await tarjeta.getByLabel('Cota del terreno en metros').fill('0');

    // Costos propone el concepto (clave provisional, sin precio) y no puede autorizarlo. El ciclo es idempotente: solo se pulsa el botón si falta.
    const vigentes = async () =>
      (await llamarApi<{ concepto_clave: string; estado: string }[]>(request, 'control', 'GET', '/biblioteca-de-elementos/zapata-corrida/ZAP-CORRIDA/propuestas')).filter(
        (x) => x.estado !== 'rechazada',
      );
    if ((await vigentes()).length < 1) {
      await tarjeta.getByRole('button', { name: 'Proponer el concepto de la zapata corrida' }).click();
      await expect.poll(async () => (await vigentes()).length).toBeGreaterThanOrEqual(1);
    }
    await page.reload();
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Elementos/ }).click();
    const biblioteca2 = page.getByRole('tabpanel', { name: /Elementos/ }).getByRole('navigation', { name: 'Biblioteca de elementos' });
    await biblioteca2.getByRole('button', { name: 'Expandir todo' }).click();
    await biblioteca2.getByRole('button', { name: /^ZAP-CORRIDA\b/ }).click();
    const tarjeta2 = page.getByRole('region', { name: 'Elementos', exact: true }).getByRole('article', { name: /ZAP-CORRIDA/ });
    await expect(tarjeta2.locator('[data-concepto-propuesto="EJ-860"]')).toHaveAttribute('data-estado-propuesta', /^(pendiente|autorizada)$/);
    await expect(tarjeta2.getByRole('button', { name: 'Autorizar' })).toHaveCount(0); // Costos no autoriza
    await expect(tarjeta2.getByText('Z1')).toBeVisible();
  });

  test('Control de obra: la zapata toma longitud y zanja de la línea y las cotas, usa un punto de nivel, se asigna a un espacio, no comparte línea con un muro de cimentación y se quita', async ({
    page,
    request,
  }) => {
    const { obra, actividad, plano, zona, nombre, linea, otra, punto } = await prepararZapata(request, 'ZD');
    const zapatas = async () => llamarApi<Zapata[]>(request, 'control', 'GET', `/zonas-de-losa/${zona.id}/zapatas-corridas`);
    await llamarApi(request, 'control', 'POST', `/zonas-de-losa/${zona.id}/zapatas-corridas`, { trazo_id: linea, cota_desplante_m: -0.8 });

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaEl.getByRole('button', { name: `Zapatas corridas de ${nombre}` }).click();
    const panel = zonaEl.getByTestId('zapatas-corridas-de-la-zona');
    const zapata = panel.locator('[data-zapata-corrida-de-la-zona]').first();
    const resumen = zapata.getByTestId('zapata-corrida-de-la-zona-resumen');
    await expect(resumen).toContainText('Desplante -0.80 m (tecleada) · terreno 0.00 m (del piso de la zona)');
    await expect(resumen).toContainText('zanja de 80 cm por 0.80 m · sección 60 × 20 cm');
    await expect(resumen).toContainText('1.200 m³ de concreto · 6.400 m³ de excavación · 5.200 m³ de relleno');
    await expect(panel.getByTestId('zapatas-corridas-resumen')).toContainText('EJ-860 10.00 m');

    // El desplante de un punto de nivel exterior (-1.20 m): la zanja es más honda; con la sección y la holgura editadas el volumen cambia.
    await zapata.getByLabel('Cota de desplante de la zapata corrida 1').fill('');
    await zapata.getByLabel('Punto de nivel de la zapata corrida 1').selectOption(punto);
    await zapata.getByLabel('Ancho de la zapata corrida 1').fill('80');
    await zapata.getByLabel('Peralte de la zapata corrida 1').fill('25');
    await zapata.getByLabel('Holgura de la zanja de la zapata corrida 1').fill('40');
    await zapata.getByRole('button', { name: 'Guardar la zapata corrida 1' }).click();
    await expect(resumen).toContainText('Desplante -1.20 m (de un punto de nivel exterior)');
    await expect(resumen).toContainText('zanja de 120 cm por 1.20 m');
    await expect(resumen).toContainText('2.000 m³ de concreto · 14.400 m³ de excavación · 12.400 m³ de relleno');
    expect((await zapatas())[0]).toMatchObject({ punto_nivel_id: punto, ancho_cm: 80, peralte_cm: 25, holgura_zanja_cm: 40 });

    // Una línea mide un solo cimiento: la de la zapata no admite además un muro de cimentación (422), la otra línea sí, y esa tampoco admite después una zapata.
    const choque = await solicitarApi(request, 'control', 'POST', `/zonas-de-losa/${zona.id}/cimientos`, { trazo_id: linea, cota_desplante_m: -0.8 });
    expect(choque.status()).toBe(422);
    expect(await choque.text()).toContain('zapata corrida');
    await llamarApi(request, 'control', 'POST', `/zonas-de-losa/${zona.id}/cimientos`, { trazo_id: otra, cota_desplante_m: -0.8 });
    const otraZapata = await solicitarApi(request, 'control', 'POST', `/zonas-de-losa/${zona.id}/zapatas-corridas`, { trazo_id: otra, cota_desplante_m: -0.8 });
    expect(otraZapata.status()).toBe(422);
    expect(await otraZapata.text()).toContain('muro de cimentación');
    expect(await zapatas()).toHaveLength(1);

    // Asignarla a un espacio: su concepto sigue siendo una propuesta y no cuenta en ninguna partida.
    const espacio = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/espacios`, { nombre: 'Zapata norte', tipo: 'otro' });
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaFinal = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaFinal.getByRole('button', { name: `Zapatas corridas de ${nombre}` }).click();
    const panel2 = zonaFinal.getByTestId('zapatas-corridas-de-la-zona');
    await panel2.getByLabel('Espacio de la zapata corrida 1').selectOption(espacio.id);
    await expect.poll(async () => (await zapatas())[0]?.espacio_id).toBe(espacio.id);
    const filas = panel2.getByRole('table', { name: 'Lo que paga la zapata corrida de cada espacio' }).locator('tr[data-espacio="Zapata norte"][data-concepto="EJ-860"]');
    await expect(filas).toHaveCount(1);
    await expect(filas).toHaveAttribute('data-estado-de-partida', 'propuesto');

    // El concepto propuesto se ve en la zapata (el ciclo es idempotente: se propone por la API si falta) y se quita la zapata.
    await llamarApi(request, 'control', 'POST', '/biblioteca-de-elementos/zapata-corrida/ZAP-CORRIDA/propuestas/concepto');
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaConConcepto = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaConConcepto.getByRole('button', { name: `Zapatas corridas de ${nombre}` }).click();
    const panel3 = zonaConConcepto.getByTestId('zapatas-corridas-de-la-zona');
    await expect(panel3.locator('[data-zapata-corrida-de-la-zona]').getByText(/EJ-860 · (autorizado|propuesto, pendiente)/)).toBeVisible();
    await panel3.getByRole('button', { name: 'Quitar la zapata corrida 1' }).click();
    await expect(panel3.locator('[data-zapata-corrida-de-la-zona]')).toHaveCount(0);
    await expect.poll(async () => (await zapatas()).length).toBe(0);
  });

  test('Costos lee las zapatas corridas sin editarlas y un terreno por debajo del desplante dice por qué', async ({ page, request }) => {
    const { obra, actividad, plano, zona, nombre, linea } = await prepararZapata(request, 'ZE');
    const z = await llamarApi<{ id: string }>(request, 'control', 'POST', `/zonas-de-losa/${zona.id}/zapatas-corridas`, { trazo_id: linea, cota_desplante_m: -0.8 });
    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaEl.getByRole('button', { name: `Zapatas corridas de ${nombre}` }).click();
    const panel = zonaEl.getByTestId('zapatas-corridas-de-la-zona');
    await expect(panel.locator('[data-zapata-corrida-de-la-zona]')).toHaveCount(1);
    await expect(panel.getByLabel('Ancho de la zapata corrida 1')).toBeDisabled();
    await expect(panel.getByLabel('Espacio de la zapata corrida 1')).toBeDisabled();
    await expect(panel.getByRole('button', { name: /^Quitar la zapata corrida/ })).toHaveCount(0);

    // Control de obra sube el terreno por debajo del desplante (por la API): la zapata no se calcula y lo dice.
    await llamarApi(request, 'control', 'PUT', `/zapatas-corridas-de-zona/${z.id}`, { trazo_id: linea, cota_desplante_m: -0.8, cota_terreno_m: -1.5 });
    await page.reload();
    await page.getByRole('tab', { name: /Trazos/ }).click();
    const zonaDeNuevo = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaDeNuevo.getByRole('button', { name: `Zapatas corridas de ${nombre}` }).click();
    await expect(zonaDeNuevo.locator('[data-zapata-corrida-de-la-zona]')).toHaveAttribute('data-con-error', 'si');
    await expect(zonaDeNuevo.getByTestId('zapata-corrida-error')).toContainText('por encima del desplante');
  });
});
