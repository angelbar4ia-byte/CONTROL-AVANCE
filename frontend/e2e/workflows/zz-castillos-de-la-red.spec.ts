import { altoPropio, cajaEstable, entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Fase 2.2 · castillos de la red de muros y partir un tramo con un clic. Con «Trazar muro» se traza una L; las reglas de la hoja (con un castillo de la biblioteca
 * propio de esta corrida: las reglas son por hoja y no tocan a los demás specs) ponen un castillo en cada extremo libre y en la esquina. «Partir tramo» crea un nodo con un
 * clic en mitad de un tramo (donde se puede formar una T) y «Castillo» coloca, mueve y quita uno a mano. Se comprueba lo que guarda el servidor, no los pixeles.
 */

interface Red {
  nodos: { id: string; x: number; y: number; tipo: string; n_tramos: number }[];
  tramos: { trazo_id: string; nodo_ini_id: string; nodo_fin_id: string }[];
}
interface Castillos {
  castillos: { id: string; origen: string; regla: string | null; suprimido: boolean; nodo_id: string | null; tramo_id: string | null; distancia_m: string | null }[];
}

test.describe('Cuantificador · castillos de la red', () => {
  test.setTimeout(120_000);

  test('reglas, partir un tramo de un clic, castillo a mano que se mueve y se quita', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const castillo = `KR${sufijo}`.slice(0, 20);
    await llamarApi(request, 'control', 'POST', '/elementos-parametricos', {
      clave: castillo, nombre: `Castillo ${castillo}`, tipo: 'castillo', // Un alto propio (rango 28.0): dos elementos iguales chocan con la firma anti-duplicados.
      parametros: { largo: 0.15, ancho: 0.15, alto: altoPropio(28) },
    });
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `CAS-${sufijo}`,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Castillos', archivo_url: 'planos/castillos.dwg' });
    const red = () => llamarApi<Red>(request, 'control', 'GET', `/planos/${plano.id}/red-de-muros?version_plano=1`);
    const castillos = () => llamarApi<Castillos>(request, 'control', 'GET', `/planos/${plano.id}/castillos?version_plano=1`);
    const vivos = async () => (await castillos()).castillos.filter((c) => !c.suprimido);

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    await barra.getByRole('button', { name: 'Trazar muro', exact: true }).click();
    await page.getByRole('region', { name: 'Opciones de la línea' }).getByRole('button', { name: '0.15 m' }).click();
    const lienzo = page.getByRole('img', { name: 'Plano con sus trazos' });
    const caja = await cajaEstable(page, lienzo);
    const clic = (fx: number, fy: number) => page.mouse.click(caja.x + caja.width * fx, caja.y + caja.height * fy);

    // La L: tres nodos, dos tramos.
    await clic(0.55, 0.8);
    await clic(0.8, 0.8);
    await expect.poll(async () => (await red()).tramos.length).toBe(1);
    await clic(0.8, 0.5);
    await expect.poll(async () => (await red()).tramos.length).toBe(2);
    await page.keyboard.press('Escape');
    await barra.getByRole('button', { name: 'Trazar muro', exact: true }).click();

    // Las reglas de la hoja con el castillo de esta corrida: uno en cada extremo libre y uno en la esquina.
    const panel = page.getByTestId('castillos-de-la-red');
    await panel.getByTestId('castillos-elemento').fill(castillo);
    await panel.getByTestId('castillos-guardar-reglas').click();
    await expect.poll(async () => (await vivos()).map((c) => c.regla).sort()).toEqual(['esquina', 'extremo', 'extremo']);

    // Partir un tramo con un clic a media pared del primero: nace un nodo de paso y la red queda con 4 nodos y 3 tramos.
    await page.getByTestId('trazar-muro-partir').click();
    await expect(page.getByTestId('trazar-muro-ayuda')).toContainText('Partir tramo');
    await clic(0.675, 0.8);
    await expect.poll(async () => (await red()).tramos.length).toBe(3);
    expect((await red()).nodos).toHaveLength(4);
    expect((await red()).nodos.filter((x) => x.tipo === 'paso')).toHaveLength(1);

    // Un castillo a mano sobre el segundo tramo (sin partirlo), se mueve y se quita desde la lista.
    await page.getByTestId('trazar-muro-castillo').click();
    await expect(page.getByTestId('trazar-muro-ayuda')).toContainText('Castillo: clic');
    await clic(0.8, 0.65);
    await expect.poll(async () => (await vivos()).filter((c) => c.origen === 'manual').length).toBe(1);
    const manual = (await vivos()).find((c) => c.origen === 'manual')!;
    expect(manual.tramo_id).not.toBeNull();
    // Un clic sobre el castillo en la planta lo elige: el panel del muro dice sus castillos y deja escribir su medida o quitarlo.
    await page.locator(`[data-castillo-id="${manual.id}"] .visor__castillo-zona`).click();
    const panelDelMuro = page.getByTestId('castillos-del-muro');
    await expect(panelDelMuro.getByTestId('castillo-acciones')).toBeVisible();
    const nueva = (Number(manual.distancia_m) + 0.4).toFixed(2);
    await panelDelMuro.getByTestId('castillo-distancia').fill(nueva);
    await panelDelMuro.getByTestId('castillo-distancia').press('Enter');
    await expect
      .poll(async () => Number((await vivos()).find((c) => c.id === manual.id)?.distancia_m))
      .not.toBe(Number(manual.distancia_m));
    await panelDelMuro.getByTestId('castillo-quitar').click();
    await expect.poll(async () => (await vivos()).filter((c) => c.origen === 'manual').length).toBe(0);
    // Lo de las reglas sigue ahí: quitar lo manual no toca lo demás.
    expect((await vivos()).filter((c) => c.origen === 'regla').length).toBeGreaterThanOrEqual(3);
  });
});
