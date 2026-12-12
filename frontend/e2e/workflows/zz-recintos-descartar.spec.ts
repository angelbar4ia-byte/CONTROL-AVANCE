import { entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * Fase 3.2 · pendientes de los recintos. (1) Un recinto que la red cierra pero no es un espacio (un ducto) se DESCARTA: la propuesta deja de salir, queda en «Descartado» y se puede
 * recuperar; uno confirmado no se descarta. (2) Una línea divisoria cuyo muro se quitó queda con el extremo suelto y el panel lo avisa. Se comprueba lo que guarda el servidor.
 */

interface Recintos {
  recintos: { firma: string; estado: string }[];
  descartados: { firma: string }[];
}

test.describe('Cuantificador · descartar un recinto y la divisoria que pierde su muro', () => {
  test.setTimeout(120_000);

  test('descartar y recuperar la propuesta; la divisoria sin muro se avisa', async ({ page, request }) => {
    const clave = `RDC-${Date.now().toString(36).toUpperCase()}`;
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Descartar', archivo_url: 'planos/descartar.dwg' });
    const tramo = (desde: unknown, hasta: unknown) =>
      llamarApi<{ trazo_id: string; nodo_fin_id: string; nodo_ini_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, {
        version_plano: 1, desde, hasta, grosor_m: '0.15', alineacion: 'centro', enlaces: [],
      });
    const a = await tramo({ x: 0, y: 0 }, { x: 4, y: 0 });
    const b = await tramo({ nodo_id: a.nodo_fin_id }, { x: 4, y: 3 });
    const c = await tramo({ nodo_id: b.nodo_fin_id }, { x: 0, y: 3 });
    await tramo({ nodo_id: c.nodo_fin_id }, { nodo_id: a.nodo_ini_id });
    const leer = () => llamarApi<Recintos>(request, 'control', 'GET', `/planos/${plano.id}/recintos?version_plano=1`);
    await expect.poll(async () => (await leer()).recintos.filter((r) => r.estado === 'propuesto').length).toBe(1);

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    const panel = page.getByTestId('recintos-del-plano');

    // --- 1. Descartar: la propuesta deja de salir y queda recuperable --------------------------------------------
    await panel.getByTestId('descartar-recinto').click();
    await expect(panel.getByTestId('recinto-propuesto')).toHaveCount(0);
    await expect(panel.getByTestId('recinto-descartado')).toHaveCount(1);
    await expect.poll(async () => (await leer()).descartados.length).toBe(1);
    expect((await leer()).recintos).toHaveLength(0);
    // Mover un nodo no la hace volver (la firma sigue igual): el trazo se vuelve a leer y sigue descartada.
    await page.reload();
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    await expect(panel.getByTestId('recinto-descartado')).toHaveCount(1);

    await panel.getByTestId('recuperar-recinto').click();
    await expect(panel.getByTestId('recinto-propuesto')).toHaveCount(1);
    await expect(panel.getByTestId('recinto-descartado')).toHaveCount(0);

    // Un recinto confirmado no se descarta.
    const firma = (await leer()).recintos[0]!.firma;
    await panel.getByTestId('confirmar-recinto').click();
    await expect(panel.getByTestId('recinto-confirmado')).toHaveCount(1);
    const r = await solicitarApi(request, 'control', 'POST', `/planos/${plano.id}/recintos/descartar`, { version_plano: 1, firma });
    expect(r.status()).toBe(422);
    expect(await r.text()).toContain('ya está confirmado');

    // --- 2. La divisoria que pierde su muro ----------------------------------------------------------------------
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/lineas-divisorias`, { version_plano: 1, desde: { x: 2, y: 0 }, hasta: { x: 2, y: 3 } });
    await page.reload();
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    await expect(panel.getByTestId('linea-divisoria')).toHaveCount(1);
    await expect(panel.getByTestId('divisoria-suelta')).toHaveCount(0);
    // Se quita el muro de abajo: el extremo de la divisoria que se pegaba a él queda sin muro.
    await llamarApi(request, 'control', 'DELETE', `/trazos/${a.trazo_id}`);
    await page.reload();
    await page.getByRole('tab', { name: /^Espacios/ }).click();
    await expect(panel.getByTestId('divisoria-suelta')).toContainText('Un extremo no toca ningún muro');
    const lineas = await llamarApi<{ extremo_ini_suelto: boolean; extremo_fin_suelto: boolean }[]>(request, 'control', 'GET', `/planos/${plano.id}/lineas-divisorias?version_plano=1`);
    expect(lineas[0]).toMatchObject({ extremo_ini_suelto: true, extremo_fin_suelto: false });
  });
});
