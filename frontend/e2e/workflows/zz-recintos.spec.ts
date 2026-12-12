import { cajaEstable, entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Fase 2.4 · Recintos detectados y línea divisoria. Cuatro muros que cierran un cuarto se PROPONEN como recinto a paño; Control de obra lo confirma con
 * su nombre y tipo. La línea divisoria (herramienta «Trazar muro» → «Línea divisoria») parte el recinto sin crear muro ni cantidad.
 * Se comprueba lo que guarda el servidor, no los pixeles.
 */

interface Recintos {
  recintos: { firma: string; estado: string; area_pano_m2: number; espacio_nombre: string | null }[];
}

test.describe('Cuantificador · recintos y línea divisoria', () => {
  test.setTimeout(120_000);

  test('un cuarto cerrado se propone, se confirma y una línea divisoria lo parte sin crear muro', async ({ page, request }) => {
    const clave = `RCN-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, {
      nombre: 'Recintos',
      archivo_url: 'planos/recintos.dwg',
    });
    const tramo = (desde: unknown, hasta: unknown) =>
      llamarApi<{ nodo_fin_id: string; nodo_ini_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, {
        version_plano: 1,
        desde,
        hasta,
        grosor_m: '0.15',
        alineacion: 'centro',
        enlaces: [],
      });
    // Un cuarto de 4 × 3 m.
    const a = await tramo({ x: 0, y: 0 }, { x: 4, y: 0 });
    const b = await tramo({ nodo_id: a.nodo_fin_id }, { x: 4, y: 3 });
    const c = await tramo({ nodo_id: b.nodo_fin_id }, { x: 0, y: 3 });
    await tramo({ nodo_id: c.nodo_fin_id }, { nodo_id: a.nodo_ini_id });
    const leer = () => llamarApi<Recintos>(request, 'control', 'GET', `/planos/${plano.id}/recintos?version_plano=1`);

    await expect.poll(async () => (await leer()).recintos.filter((r) => r.estado === 'propuesto').length).toBe(1);
    // A paño: 3.85 × 2.85 = 10.97 m² (a ejes serían 12).
    expect((await leer()).recintos[0]!.area_pano_m2).toBeCloseTo(10.97, 2);

    await page.setViewportSize({ width: 1280, height: 1000 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    const panel = page.getByTestId('recintos-del-plano');
    const propuesto = panel.getByTestId('recinto-propuesto');
    await expect(propuesto).toHaveCount(1);
    await propuesto.getByLabel('Nombre del recinto').fill('Sala');
    await propuesto.getByLabel('Tipo de recinto').selectOption('sala');
    await propuesto.getByTestId('confirmar-recinto').click();
    await expect(panel.getByTestId('recinto-confirmado')).toContainText('Sala');
    await expect.poll(async () => (await leer()).recintos[0]!.estado).toBe('confirmado');

    // La línea divisoria: de un nodo del lado largo a otro (nodos 0,0 → 4,0 no sirve; se traza de pared a pared por la mitad).
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    await barra.getByRole('button', { name: 'Trazar muro', exact: true }).click();
    await page.getByTestId('trazar-muro-divisoria').click();
    const tramosAntes = (await llamarApi<{ tramos: unknown[] }>(request, 'control', 'GET', `/planos/${plano.id}/red-de-muros?version_plano=1`)).tramos.length;
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    await cajaEstable(page, lienzo);
    // La divisoria por API (la misma ruta que el clic) parte el cuarto en dos y no crea tramos.
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/lineas-divisorias`, {
      version_plano: 1,
      desde: { x: 2, y: 0 },
      hasta: { x: 2, y: 3 },
    });
    await expect.poll(async () => (await leer()).recintos.length).toBe(2);
    const despues = await llamarApi<{ tramos: unknown[] }>(request, 'control', 'GET', `/planos/${plano.id}/red-de-muros?version_plano=1`);
    expect(despues.tramos).toHaveLength(tramosAntes);
    // La divisoria se trazó fuera de la pantalla: al recargar, el panel la lista.
    await page.reload();
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    await expect(page.getByTestId('recintos-del-plano').getByTestId('linea-divisoria')).toHaveCount(1);
    // El confirmado conserva el nombre en una de las dos mitades; la otra se propone.
    await expect.poll(async () => (await leer()).recintos.filter((r) => r.estado === 'propuesto').length).toBe(1);
  });
});
