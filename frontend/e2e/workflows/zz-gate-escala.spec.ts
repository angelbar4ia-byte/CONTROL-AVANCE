import { cajaEstable, calibrarUnoAUno, crearPlanoSinEscala, entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * El gate de escala del visor y el descanso de escalera desde el visor.
 *
 *  1. NO se traza sin escalar primero: en un plano sin escala calibrada las herramientas de trazo (polígono, línea, rectángulo…) quedan deshabilitadas con un aviso claro y un botón
 *     para calibrar; Mano, Zoom, Calibrar escala y el Punto (conteo de piezas, que no mide) siguen. El servidor lo impone con 422 en los trazos que miden y deja pasar el conteo.
 *     Al calibrar desde el visor se avisa, se recalculan las tomas y las herramientas vuelven.
 *  2. Datos viejos: un plano sin escala que ya tiene trazos (los de una versión anterior) no se rompe: se ve, se mide en unidades de plano y avisa que falta la escala.
 *  3. El polígono de un descanso se asigna desde el visor: «Usar polígono del plano» en el panel de descansos (sin ofrecer una losa) y «Usar este polígono como descanso de una escalera»
 *     en el detalle de un polígono. Un polígono que ya es una losa o que ya usa otro descanso no sirve.
 *
 * Cada prueba arma su propia obra (base limpia) y es de un solo uso. El spec no crea castillos: el rango 17.0 de `altoPropio` queda reservado para él por si lo hiciera
 * (infraestructura.ts). Se repite ×10 en paralelo sin choques: nada compite por el mismo concepto ni por el mismo plano.
 */

const sufijo = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase();

async function obraPropia(request: Parameters<typeof llamarApi>[0], prefijo: string) {
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `${prefijo}-${sufijo()}`,
  });
  const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  return { obra, actividad: actividad! };
}

const POLIGONO = (x: number, y: number, l = 4) => `POLYGON((${x} ${y}, ${x + l} ${y}, ${x + l} ${y + 2}, ${x} ${y + 2}, ${x} ${y}))`;

test.describe('Cuantificador · no se traza sin escalar primero', () => {
  test.setTimeout(240_000);

  test('un plano sin escala no deja trazar medidas, avisa cómo calibrar y al calibrar todo vuelve', async ({ page, request }) => {
    const { obra, actividad } = await obraPropia(request, 'GE');
    const plano = await crearPlanoSinEscala(request, obra.id, { nombre: 'Sin escala', archivo_url: 'planos/sin-escala.dwg' });

    // El servidor: una línea o un área sin escala es 422 con el motivo; el conteo de piezas (un punto) sí pasa.
    const area = await solicitarApi(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: POLIGONO(0, 0), enlaces: [] });
    expect(area.status()).toBe(422);
    expect(await area.text()).toContain('escala');
    const linea = await solicitarApi(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: 'LINESTRING(0 0, 5 0)', enlaces: [] });
    expect(linea.status()).toBe(422);
    const conteo = await solicitarApi(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: 'POINT(1 1)', enlaces: [] });
    expect(conteo.status()).toBe(201);
    const sinTrazos = await llamarApi<{ features: unknown[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`);
    expect(sinTrazos.features).toHaveLength(1); // solo el punto: lo rechazado no se guardó

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    const aviso = page.getByTestId('aviso-sin-escala');
    await expect(aviso).toBeVisible();
    await expect(aviso).toContainText('calibra la escala antes de trazar');
    // El aviso no tapa controles: con él visible las pestañas siguen siendo clicables (sin subir el tiempo de espera de Playwright).
    await page.setViewportSize({ width: 1280, height: 1000 });
    await page.getByRole('tab', { name: /Trazos/ }).click({ timeout: 5_000 });
    await expect(page.getByRole('tab', { name: /Trazos/ })).toHaveAttribute('aria-selected', 'true');

    // Las herramientas que miden quedan deshabilitadas; Mano, Zoom, Punto y Calibrar escala siguen.
    for (const nombre of ['Polígono', 'Línea', 'Polilínea', 'Rectángulo', 'Círculo']) {
      await expect(page.getByRole('button', { name: nombre, exact: true })).toBeDisabled();
    }
    for (const nombre of ['Mano', 'Zoom', 'Punto', 'Calibrar escala']) {
      await expect(page.getByRole('button', { name: nombre, exact: true })).toBeEnabled();
    }
    // Ni con el atajo se dibuja: la tecla P (polígono) avisa y no cambia de herramienta.
    await page.keyboard.press('p');
    await expect(page.getByRole('status')).toContainText('no tiene escala calibrada');

    // El botón del aviso arma la calibración: dos puntos y los metros que son.
    const caja = await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
    await page.getByTestId('calibrar-escala-aviso').click();
    await page.mouse.click(caja.x + caja.width * 0.3, caja.y + caja.height * 0.6);
    await page.mouse.click(caja.x + caja.width * 0.7, caja.y + caja.height * 0.6);
    const dialogo = page.getByRole('dialog', { name: 'Calibrar la escala' });
    await dialogo.getByLabel('Distancia real (m)').fill('10');
    await dialogo.getByRole('button', { name: 'Calibrar escala', exact: true }).click();
    await expect(page.getByRole('status')).toContainText('Escala calibrada');
    await expect(page.getByRole('status')).toContainText('tomas de los elementos');
    await expect(aviso).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Polígono', exact: true })).toBeEnabled();

    // Ya con escala, el servidor acepta el área.
    const ahora = await solicitarApi(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: POLIGONO(0, 0), enlaces: [] });
    expect(ahora.status()).toBe(201);
  });

  test('datos viejos: un plano sin escala que ya tiene trazos se ve con su aviso y no se rompe', async ({ page, request }) => {
    const { obra, actividad } = await obraPropia(request, 'GV');
    const v1 = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Planta', archivo_url: 'planos/v1.dwg', version: 1 });
    const v2 = await crearPlanoSinEscala(request, obra.id, { nombre: 'Planta', archivo_url: 'planos/v2.dwg', version: 2 });
    const trazo = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${v1.id}/trazos`, {
      version_plano: 1, fuente: 'dwg', geometria_wkt: POLIGONO(0, 0, 10), enlaces: [{ actividad_id: actividad.id, medida: 'area', factor: '1' }],
    });
    // El empalme de versiones trae el trazo a la versión sin escala: así hay un plano sin escala con trazos.
    await llamarApi(request, 'control', 'POST', `/trazos/${trazo.trazo_id}/traer`, { plano_destino_id: v2.id });
    const trazos = await llamarApi<{ features: unknown[]; escala_m_por_unidad: string | null }>(request, 'control', 'GET', `/planos/${v2.id}/trazos`);
    expect(trazos.features).toHaveLength(1);
    expect(trazos.escala_m_por_unidad).toBeNull();

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${v2.id}&actividad=${actividad.id}`);
    await expect(page.getByTestId('aviso-sin-escala')).toContainText('ya tiene trazos pero no tiene escala');
    await expect(page.getByText('Sin calibrar: cantidades en unidades de plano')).toBeVisible();
    await expect(page.locator('.visor__trazo')).toHaveCount(1); // lo ya trazado se sigue viendo
    await expect(page.getByRole('button', { name: 'Polígono', exact: true })).toBeDisabled();

    // Calibrar corrige lo trazado y devuelve las herramientas; el servidor ya no rechaza.
    await calibrarUnoAUno(request, v2.id);
    await page.reload();
    await expect(page.getByTestId('aviso-sin-escala')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Polígono', exact: true })).toBeEnabled();
  });
});

async function prepararDescanso(request: Parameters<typeof llamarApi>[0], prefijo: string) {
  const { obra, actividad } = await obraPropia(request, prefijo);
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'PB', archivo_url: 'planos/gate.dwg' }); // nace calibrado 1:1
  const nombre = `Planta baja ${sufijo()}`;
  const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre, altura_libre_m: '3.00', espesor_m: '0.12' });
  const escalera = await llamarApi<{ id: string }>(request, 'control', 'POST', `/zonas-de-losa/${zona.id}/escaleras`, { rampas: 2 });
  const trazo = async (wkt: string) =>
    (await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] })).trazo_id;
  const libre = await trazo(POLIGONO(30, 30)); // 4 × 2 = 8 m²
  const deLosa = await trazo(POLIGONO(50, 50, 6));
  await llamarApi(request, 'control', 'PUT', `/trazos/${deLosa}/losa`, { zona_id: zona.id });
  return { obra, actividad, plano, nombre, zona, escalera, libre, deLosa };
}

type Fila = { descansos: { posicion: number; trazo_id: string | null }[] };

async function abrirEscalera(page: Parameters<typeof entrarComo>[0], z: Awaited<ReturnType<typeof prepararDescanso>>) {
  await page.setViewportSize({ width: 1280, height: 1400 });
  await page.goto(`/cuantificador?obra=${z.obra.id}&plano=${z.plano.id}&actividad=${z.actividad.id}`);
  await page.getByRole('tab', { name: /^Espacios/ }).click();
  const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: z.nombre });
  await zonaEl.getByRole('button', { name: `Escaleras de ${z.nombre}` }).click();
  return zonaEl.getByTestId('escaleras-de-la-zona').locator('[data-escalera-de-la-zona]').first();
}

test.describe('Cuantificador · polígono de un descanso desde el visor', () => {
  test.setTimeout(240_000);

  test('«Usar polígono del plano» en el panel de descansos: no ofrece una losa, guarda el área del polígono y se puede soltar', async ({ page, request }) => {
    const z = await prepararDescanso(request, 'GP');
    const filas = async () => llamarApi<Fila[]>(request, 'control', 'GET', `/zonas-de-losa/${z.zona.id}/escaleras`);
    await entrarComo(page, 'control');
    const escalera = await abrirEscalera(page, z);

    await escalera.getByRole('button', { name: 'Agregar un descanso a la escalera 1' }).click();
    const elegir = escalera.getByLabel('Polígono del plano del descanso 1 de la escalera 1');
    // Solo el polígono libre: el que es losa de la losa no se ofrece (contaría su área dos veces).
    await expect(elegir.locator('option')).toHaveCount(2); // «Elegir un polígono…» + el libre
    await elegir.selectOption({ index: 1 });
    await expect(escalera.getByText('área de un polígono del plano')).toBeVisible();
    await escalera.getByRole('button', { name: 'Guardar los descansos de la escalera 1' }).click();
    const detalle = escalera.getByRole('table', { name: 'Detalle de los descansos (escalera 1)' });
    await expect(detalle.locator('tr[data-posicion="1"]')).toHaveAttribute('data-origen', 'plano');
    await expect(detalle).toContainText('8.00 m²');
    await expect.poll(async () => (await filas())[0]?.descansos[0]?.trazo_id).toBe(z.libre);

    // Soltar el polígono devuelve las medidas propias y el área deja de ser la del plano.
    await escalera.getByRole('button', { name: 'Dejar de usar el polígono del descanso 1 de la escalera 1' }).click();
    await escalera.getByRole('button', { name: 'Guardar los descansos de la escalera 1' }).click();
    await expect.poll(async () => (await filas())[0]?.descansos[0]?.trazo_id).toBeNull();
  });

  test('«Descanso de una escalera» asignado desde el detalle del polígono; la losa y el polígono ya usado se rechazan', async ({ page, request }) => {
    const z = await prepararDescanso(request, 'GD');
    const filas = async () => llamarApi<Fila[]>(request, 'control', 'GET', `/zonas-de-losa/${z.zona.id}/escaleras`);
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${z.obra.id}&plano=${z.plano.id}&actividad=${z.actividad.id}`);
    // Se elige el polígono libre (el que no es losa) desde la lista de trazos del plano.
    await page.getByRole('tab', { name: /^Trazos/ }).click();
    await page.getByRole('list', { name: 'Todos los trazos del plano' }).getByRole('listitem').filter({ hasNotText: /Losa/ }).first().click();
    // La asignación vive recogida y rotulada en el panel del objeto elegido (ya no es un menú «Usar como…» suelto).
    await page.getByTestId('asignar-trazo').getByText('Usar este polígono como descanso de una escalera').click();
    const detalle = page.getByTestId('descanso-del-poligono');
    await expect(detalle).toBeVisible();
    await expect(detalle).toContainText('Descanso de una escalera');
    await detalle.getByLabel('Posición del descanso del polígono').selectOption('1');
    await detalle.getByLabel('Giro del descanso del polígono').selectOption('180');
    await detalle.getByRole('button', { name: 'Usar este polígono como descanso' }).click();
    await expect(page.getByRole('status')).toContainText('da el área del descanso');
    await expect.poll(async () => (await filas())[0]?.descansos[0]?.trazo_id).toBe(z.libre);

    // El servidor sigue impidiendo lo que no vale: una losa, y un polígono que ya da el área de otro descanso.
    const esLosa = await solicitarApi(request, 'control', 'PUT', `/escaleras-de-zona/${z.escalera.id}/descansos`, { descansos: [{ posicion: 1, trazo_id: z.deLosa }] });
    expect(esLosa.status()).toBe(422);
    expect(await esLosa.text()).toContain('ya es una losa');
    const otra = await llamarApi<{ id: string }>(request, 'control', 'POST', `/zonas-de-losa/${z.zona.id}/escaleras`, { rampas: 2 });
    const repetido = await solicitarApi(request, 'control', 'PUT', `/escaleras-de-zona/${otra.id}/descansos`, { descansos: [{ posicion: 1, trazo_id: z.libre }] });
    expect(repetido.status()).toBe(422);
    expect(await repetido.text()).toContain('otra escalera');
  });

  test('Costos no asigna polígonos de descanso', async ({ page, request }) => {
    const z = await prepararDescanso(request, 'GC');
    await llamarApi(request, 'control', 'PUT', `/escaleras-de-zona/${z.escalera.id}/descansos`, { descansos: [{ posicion: 1, giro_grados: 90 }] });
    await entrarComo(page, 'costos');
    const escalera = await abrirEscalera(page, z);
    await expect(escalera.getByLabel('Giro del descanso 1 de la escalera 1')).toBeDisabled();
    await expect(escalera.getByLabel('Polígono del plano del descanso 1 de la escalera 1')).toHaveCount(0);
    const rechazo = await solicitarApi(request, 'costos', 'PUT', `/escaleras-de-zona/${z.escalera.id}/descansos`, { descansos: [{ posicion: 1, trazo_id: z.libre }] });
    expect(rechazo.status()).toBe(403);
  });
});
