import { entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * El recorrido de una instalación sale con su salida (fase 3.3): Control de obra marca dónde está la salida del mueble y el recorrido (ducto y cableado en la eléctrica) se traza
 * solo hacia el origen más cercano de su servicio en la hoja, ajustable a mano.
 *
 *  1. La salida eléctrica se ve como artefacto (salida con ducto, ranura, cableado y placa, cada uno un concepto) y trae su ducto y su cableado «automáticos».
 *  2. Ajustar vértices (pasa a «a mano» y nadie lo rehace), volver a trazar (vuelve a «automático») y pasar el arco al otro lado.
 *  3. Mover la salida con la API de trazos rehace el recorrido automático; quitar el origen quita los recorridos automáticos, y volver a marcarlo los trae de nuevo.
 *  4. Costos lee los orígenes y los recorridos sin botones de edición.
 *  5. La eléctrica va por circuitos (0243): en arco por la losa, así que los muros de la hoja no la cambian; a mano nunca se sobrescribe y «volver a trazar» vuelve al arco.
 *
 * La salida, el punto y el origen se crean por la API (el punto del plano se elige en el visor, que otros specs ya cubren). No crea castillos: no usa rangos de `altoPropio`.
 */

async function preparar(request: Parameters<typeof llamarApi>[0], prefijo: string) {
  const sufijo = `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase();
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `${prefijo}-${sufijo}`,
  });
  const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Instalación eléctrica', archivo_url: 'planos/ele.dwg' });
  const nombre = `Sala ${sufijo}`;
  const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre, altura_libre_m: '2.50', espesor_m: '0.12' });
  const trazo = async (wkt: string) =>
    (await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] })).trazo_id;
  const urlOrigenes = `/planos/${plano.id}/origenes-de-instalacion`;
  const origen = await llamarApi<{ id: string }>(request, 'control', 'POST', urlOrigenes, { servicio: 'electrica', trazo_id: await trazo('POINT(10 0)'), nombre: 'Centro de carga' });
  const url = `/zonas-de-losa/${zona.id}/instalaciones-electricas`;
  const puntoDeLaSalida = await trazo('POINT(2 3)');
  const salida = await llamarApi<{ id: string; autotrazo: { recorridos: string[]; aviso: string | null } }>(request, 'control', 'POST', url, {
    elemento_clave: 'SAL-ELE',
    trazo_id: puntoDeLaSalida,
    aparato: 'contacto',
  });
  return { obra, actividad: actividad!, plano, zona, nombre, url, urlOrigenes, origen, salida, puntoDeLaSalida };
}

/** Un arco de la salida (`de`) a la caja de la que cuelga (`a`): 13 puntos que empiezan y terminan en ellos y se apartan de la recta. */
function esArco(linea: number[][], de: number[], a: number[]) {
  expect(linea).toHaveLength(13);
  expect([linea[0], linea[12]]).toEqual([de, a]);
  const medio = linea[6]!;
  expect(Math.hypot(medio[0]! - (de[0]! + a[0]!) / 2, medio[1]! - (de[1]! + a[1]!) / 2)).toBeGreaterThan(0.1);
}

type Fila = { id: string; elemento_clave: string; trazado: 'auto' | 'manual'; trazo_id: string; salidas_conectadas: string[] };

test.describe('Cuantificador · recorrido autotrazado de las instalaciones', () => {
  test.setTimeout(240_000);

  test('la salida eléctrica trae su ducto y su cableado automáticos; se ajustan a mano y se vuelven a trazar', async ({ page, request }) => {
    const { obra, actividad, plano, nombre, url, salida } = await preparar(request, 'AT');
    expect(salida.autotrazo.recorridos).toHaveLength(2);
    // La eléctrica va en arco por la losa: que la hoja no tenga muros no es un problema y no se avisa.
    expect(salida.autotrazo.aviso).toBeNull();
    const lista = async () => llamarApi<Fila[]>(request, 'control', 'GET', url);
    expect((await lista()).filter((x) => x.elemento_clave.startsWith('REC-')).map((x) => x.trazado)).toEqual(['auto', 'auto']);

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    await expect(page.getByTestId('origenes-de-instalacion').getByTestId('origen-de-instalacion')).toHaveAttribute('data-servicio', 'electrica');
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaEl.getByRole('button', { name: `Instalación eléctrica de ${nombre}` }).click();
    const panel = zonaEl.getByTestId('instalaciones-electricas-de-la-zona');
    await expect(panel.locator('[data-instalacion-electrica-de-la-zona]')).toHaveCount(3);

    // La salida es un artefacto: sus partes, cada una un elemento de un concepto.
    const fila = panel.locator(`[data-instalacion-electrica-de-la-zona="${salida.id}"]`);
    const artefacto = fila.getByTestId('artefacto-de-la-salida');
    await expect(artefacto).toHaveAttribute('data-artefacto', 'SAL-ELE');
    await expect(artefacto.locator('[data-parte]')).toHaveCount(4);
    await expect(artefacto.locator('[data-parte="ranura"]')).toContainText('Ranura');

    // Cada recorrido dice «automático».
    const ducto = panel.locator('[data-elemento="REC-DUC"]');
    await expect(ducto.getByTestId('recorrido-autotrazado')).toHaveAttribute('data-trazado', 'auto');
    const recorrido = (await lista()).find((x) => x.elemento_clave === 'REC-DUC')!;

    // Ajustar los vértices a mano: pasa a «a mano».
    await ducto.getByRole('button', { name: /^Ajustar a mano/ }).click();
    await ducto.getByLabel(/^Vértices de/).fill('2 3; 2 8; 10 8; 10 0');
    await ducto.getByRole('button', { name: /^Aplicar los vértices/ }).click();
    await expect(ducto.getByTestId('recorrido-autotrazado')).toHaveAttribute('data-trazado', 'manual');
    await expect.poll(async () => (await lista()).find((x) => x.id === recorrido.id)?.trazado).toBe('manual');

    // Volver a trazar lo rehace desde su salida y vuelve a «automático».
    await ducto.getByRole('button', { name: /^Volver a trazar/ }).click();
    await expect(ducto.getByTestId('recorrido-autotrazado')).toHaveAttribute('data-trazado', 'auto');
    await expect.poll(async () => (await lista()).find((x) => x.id === recorrido.id)?.trazado).toBe('auto');
    // El arco del otro lado lo deja automático.
    await ducto.getByRole('button', { name: /^Arco del otro lado/ }).click();
    await expect(ducto.getByTestId('recorrido-autotrazado')).toHaveAttribute('data-trazado', 'auto');
  });

  test('mover la salida rehace el recorrido, quitar el origen lo quita y volver a marcarlo lo trae; Costos solo lee', async ({ page, request }) => {
    const { obra, actividad, plano, nombre, url, urlOrigenes, origen, salida, puntoDeLaSalida } = await preparar(request, 'AM');
    const lista = async () => llamarApi<Fila[]>(request, 'control', 'GET', url);
    const recorridos = async () => (await lista()).filter((x) => x.elemento_clave.startsWith('REC-'));
    const geometria = async (trazoId: string) => {
      const r = await llamarApi<{ features: { id: string; geometry: { coordinates: number[][] } }[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`);
      return r.features.find((f) => f.id === trazoId)!.geometry.coordinates;
    };
    const [primero] = await recorridos();
    esArco(await geometria(primero!.trazo_id), [2, 3], [10, 0]);

    // Mover la salida 3 hacia abajo: la línea automática sigue a la salida.
    const movido = await solicitarApi(request, 'control', 'POST', '/trazos/transformar', { trazo_ids: [puntoDeLaSalida], dx: '0', dy: '-3' });
    expect(movido.ok()).toBeTruthy();
    esArco(await geometria(primero!.trazo_id), [2, 0], [10, 0]);

    // Costos ve el origen y el recorrido sin botones de edición.
    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'costos');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}&actividad=${actividad.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    const origenes = page.getByTestId('origenes-de-instalacion');
    await expect(origenes.getByTestId('origen-de-instalacion')).toHaveCount(1);
    await expect(origenes.getByRole('button', { name: /^Quitar el origen/ })).toHaveCount(0);
    const zonaEl = page.getByTestId('zonas-de-losa').getByTestId('zona-de-losa').filter({ hasText: nombre });
    await zonaEl.getByRole('button', { name: `Instalación eléctrica de ${nombre}` }).click();
    const panel = zonaEl.getByTestId('instalaciones-electricas-de-la-zona');
    await expect(panel.getByTestId('recorrido-autotrazado').first()).toHaveAttribute('data-trazado', 'auto');
    await expect(panel.getByRole('button', { name: /^Volver a trazar/ })).toHaveCount(0);

    // Quitar el origen quita los recorridos automáticos; la salida se queda.
    expect((await solicitarApi(request, 'control', 'DELETE', `/origenes-de-instalacion/${origen.id}`)).status()).toBe(204);
    expect(await recorridos()).toHaveLength(0);
    expect((await lista()).map((x) => x.id)).toContain(salida.id);
    // Volver a marcarlo los trae de nuevo.
    const punto = (await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: 'POINT(12 0)', enlaces: [] })).trazo_id;
    await llamarApi(request, 'control', 'POST', urlOrigenes, { servicio: 'electrica', trazo_id: punto });
    expect((await recorridos()).map((x) => x.trazado)).toEqual(['auto', 'auto']);
  });

  test('los muros de la hoja no cambian el arco; lo ajustado a mano se respeta hasta volver a trazar', async ({ request }) => {
    const { plano, url, puntoDeLaSalida } = await preparar(request, 'AR');
    const recorridos = async () => (await llamarApi<Fila[]>(request, 'control', 'GET', url)).filter((x) => x.elemento_clave.startsWith('REC-'));
    const geometria = async (trazoId: string) => {
      const r = await llamarApi<{ features: { id: string; geometry: { coordinates: number[][] } }[] }>(request, 'control', 'GET', `/planos/${plano.id}/trazos`);
      return r.features.find((f) => f.id === trazoId)!.geometry.coordinates;
    };
    const [ducto] = (await recorridos()).filter((x) => x.elemento_clave === 'REC-DUC');
    const arco = await geometria(ducto!.trazo_id);
    esArco(arco, [2, 3], [10, 0]);

    // Tres muros: sur (0,0)-(12,0), oeste (0,0)-(0,8) y este (12,0)-(12,8). La línea va por la losa: no baja a ellos.
    for (const [d, h] of [[[0, 0], [12, 0]], [[0, 0], [0, 8]], [[12, 0], [12, 8]]] as const) {
      await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, {
        version_plano: 1,
        desde: { x: d[0], y: d[1] },
        hasta: { x: h[0], y: h[1] },
        grosor_m: '0.15',
        enlaces: [],
      });
    }
    const volver = await llamarApi<Fila>(request, 'control', 'POST', `/recorridos-de-instalacion/${ducto!.id}/volver-a-trazar`, {});
    expect(volver.trazado).toBe('auto');
    expect(await geometria(ducto!.trazo_id)).toEqual(arco);

    // Ajustarlo a mano lo deja como se pidió y mover la salida no lo toca.
    await llamarApi(request, 'control', 'PUT', `/recorridos-de-instalacion/${ducto!.id}/vertices`, { vertices: [[2, 3], [2, 5], [10, 5], [10, 0]] });
    const movido = await solicitarApi(request, 'control', 'POST', '/trazos/transformar', { trazo_ids: [puntoDeLaSalida], dx: '0', dy: '-0.5' });
    expect(movido.ok()).toBeTruthy();
    expect(await geometria(ducto!.trazo_id)).toEqual([[2, 3], [2, 5], [10, 5], [10, 0]]);
    await llamarApi(request, 'control', 'POST', `/recorridos-de-instalacion/${ducto!.id}/volver-a-trazar`, {});
    esArco(await geometria(ducto!.trazo_id), [2, 2.5], [10, 0]);
  });
});
