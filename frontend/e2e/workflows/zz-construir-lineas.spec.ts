import { cajaEstable, entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Escalera, cimiento, zapata corrida y muro de concreto se trazan desde la paleta Construir (retiro de los «Usar como…», plan 3.1).
 *
 * Cada prueba traza la línea en el visor con la herramienta de Construir y la compara, campo por campo, con la que sale de hacer lo que
 * hacía el «Usar como…» de antes: guardar el trazo con la MISMA geometría y llamar al MISMO endpoint con el mismo cuerpo, en una losa
 * idéntica de otra hoja. Las cantidades las calcula solo el servidor, así que lo que se compara son las filas completas que devuelve
 * (largo, alto, volúmenes, conceptos): salvo los ids, deben ser iguales.
 *
 * Cada prueba arma su propia obra: nada compite por el mismo concepto ni por el mismo plano.
 */

const sufijo = () => `${Date.now().toString(36)}${Math.floor(Math.random() * 1296).toString(36)}`.toUpperCase();

async function prepararObra(request: Parameters<typeof llamarApi>[0], prefijo: string) {
  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    clave: `${prefijo}-${sufijo()}`,
  });
  const [actividad] = await llamarApi<{ id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  // Dos hojas calibradas 1:1 con una losa idéntica cada una: en la primera se traza desde Construir; en la segunda, como antes.
  const hoja = async (nombre: string) => {
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre, archivo_url: `planos/${nombre}.dwg` });
    const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, { nombre: `Planta baja ${sufijo()}`, altura_libre_m: '3.00', espesor_m: '0.12' });
    return { plano, zona };
  };
  return { obra, actividad: actividad!, construir: await hoja('Construir'), antes: await hoja('Antes') };
}

type Hoja = Awaited<ReturnType<typeof prepararObra>>['construir'];

/** Lo que cambia por fuerza entre dos filas iguales (ids, fechas): se quita antes de comparar. */
function sinIdentidad(valor: unknown): unknown {
  if (Array.isArray(valor)) return valor.map(sinIdentidad);
  if (valor !== null && typeof valor === 'object') {
    return Object.fromEntries(
      Object.entries(valor as Record<string, unknown>)
        .filter(([k]) => !/(^id$|_id$|^creado|^actualizado|_en$|^created|^updated)/.test(k))
        .map(([k, v]) => [k, sinIdentidad(v)]),
    );
  }
  return valor;
}

async function trazarEnConstruir(
  page: Parameters<typeof entrarComo>[0],
  o: Awaited<ReturnType<typeof prepararObra>>,
  herramienta: string,
  llenar: (p: Parameters<typeof entrarComo>[0]) => Promise<void>,
  boton: string,
) {
  await page.setViewportSize({ width: 1280, height: 1000 });
  await entrarComo(page, 'control');
  await page.goto(`/cuantificador?obra=${o.obra.id}&plano=${o.construir.plano.id}&actividad=${o.actividad.id}`);
  await page.getByRole('button', { name: `Herramienta ${herramienta}` }).click();
  await llenar(page);
  await page.getByRole('button', { name: boton, exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Esc termina');
  const caja = await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
  // El panel de opciones de la Línea cubre la mitad izquierda del plano y la paleta Construir flota a la derecha: se traza en medio.
  await page.mouse.click(caja.x + caja.width * 0.6, caja.y + caja.height * 0.4);
  await page.mouse.click(caja.x + caja.width * 0.75, caja.y + caja.height * 0.4);
}

/** La geometría exacta del trazo que quedó en la hoja de Construir: se repite en la hoja «Antes». */
async function geometriaDelTrazo(request: Parameters<typeof llamarApi>[0], h: Hoja): Promise<string> {
  let wkt = '';
  await expect
    .poll(async () => {
      const r = await llamarApi<{ features: { properties: { trazo_id: string }; geometry: { type: string; coordinates: number[][] } }[] }>(request, 'control', 'GET', `/planos/${h.plano.id}/trazos`);
      const linea = r.features.find((f) => f.geometry.type === 'LineString');
      if (linea) wkt = `LINESTRING(${linea.geometry.coordinates.map(([x, y]) => `${x} ${y}`).join(', ')})`;
      return linea !== undefined;
    })
    .toBe(true);
  return wkt;
}

async function comoAntes(request: Parameters<typeof llamarApi>[0], h: Hoja, wkt: string, ruta: string, cuerpo: Record<string, unknown>) {
  const trazo = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${h.plano.id}/trazos`, { version_plano: 1, fuente: 'pdf', geometria_wkt: wkt, enlaces: [] });
  await llamarApi(request, 'control', 'POST', `/zonas-de-losa/${h.zona.id}/${ruta}`, { trazo_id: trazo.trazo_id, ...cuerpo });
}

async function filas(request: Parameters<typeof llamarApi>[0], h: Hoja, ruta: string) {
  return llamarApi<unknown[]>(request, 'control', 'GET', `/zonas-de-losa/${h.zona.id}/${ruta}`);
}

test.describe('Cuantificador · líneas con concepto desde Construir', () => {
  test.setTimeout(240_000);

  test('escalera: la línea de Construir da las mismas cantidades que el «Usar como» de antes', async ({ page, request }) => {
    const o = await prepararObra(request, 'CE');
    await trazarEnConstruir(page, o, 'Escalera', async () => {}, 'Trazar escalera');
    const wkt = await geometriaDelTrazo(request, o.construir);
    await expect.poll(async () => (await filas(request, o.construir, 'escaleras')).length).toBe(1);
    await comoAntes(request, o.antes, wkt, 'escaleras', {});
    expect(sinIdentidad(await filas(request, o.construir, 'escaleras'))).toEqual(sinIdentidad(await filas(request, o.antes, 'escaleras')));
  });

  test('cimiento: el desplante capturado en Construir llega igual y da las mismas cantidades', async ({ page, request }) => {
    const o = await prepararObra(request, 'CC');
    await trazarEnConstruir(page, o, 'Cimiento', async (p) => p.getByLabel('Cota de desplante del cimiento').fill('-0.8'), 'Trazar cimiento');
    const wkt = await geometriaDelTrazo(request, o.construir);
    await expect.poll(async () => (await filas(request, o.construir, 'cimientos')).length).toBe(1);
    await comoAntes(request, o.antes, wkt, 'cimientos', { cota_desplante_m: -0.8 });
    expect(sinIdentidad(await filas(request, o.construir, 'cimientos'))).toEqual(sinIdentidad(await filas(request, o.antes, 'cimientos')));
  });

  test('zapata corrida: desplante, ancho y peralte llegan iguales y dan las mismas cantidades', async ({ page, request }) => {
    const o = await prepararObra(request, 'CZ');
    await trazarEnConstruir(
      page,
      o,
      'Zapata corrida',
      async (p) => {
        await p.getByLabel('Cota de desplante de la zapata corrida').fill('-0.8');
        await p.getByLabel('Ancho de la zapata corrida').fill('80');
        await p.getByLabel('Peralte de la zapata corrida').fill('25');
      },
      'Trazar zapata corrida',
    );
    const wkt = await geometriaDelTrazo(request, o.construir);
    await expect.poll(async () => (await filas(request, o.construir, 'zapatas-corridas')).length).toBe(1);
    await comoAntes(request, o.antes, wkt, 'zapatas-corridas', { cota_desplante_m: -0.8, ancho_cm: 80, peralte_cm: 25 });
    expect(sinIdentidad(await filas(request, o.construir, 'zapatas-corridas'))).toEqual(sinIdentidad(await filas(request, o.antes, 'zapatas-corridas')));
  });

  test('muro de concreto: el espesor capturado en Construir llega igual y da las mismas cantidades', async ({ page, request }) => {
    const o = await prepararObra(request, 'CM');
    await trazarEnConstruir(page, o, 'Muro de concreto', async (p) => p.getByLabel('Espesor del muro de concreto').fill('20'), 'Trazar muro de concreto');
    const wkt = await geometriaDelTrazo(request, o.construir);
    await expect.poll(async () => (await filas(request, o.construir, 'muros-de-concreto')).length).toBe(1);
    await comoAntes(request, o.antes, wkt, 'muros-de-concreto', { espesor_cm: 20 });
    expect(sinIdentidad(await filas(request, o.construir, 'muros-de-concreto'))).toEqual(sinIdentidad(await filas(request, o.antes, 'muros-de-concreto')));
  });
});
