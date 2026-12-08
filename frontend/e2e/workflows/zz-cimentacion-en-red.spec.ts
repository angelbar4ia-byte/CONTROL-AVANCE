import { entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Fase 2.5 · cimentación como red por nodos en su nivel, con LOSA DE CIMENTACIÓN y contratrabes. La hoja de cimentación (nivel 0, desplante a -0.25 m) renombra la herramienta de muros a
 * «Trazar cimentación» y muestra su panel; sin la losa dibujada avisa y no deja copiar; con ella, «Copiar la red de planta baja» trae los nodos y tramos de la hoja del nivel 1 (que se
 * traza antes por API) y cada tramo nace como contratrabe (CT1-15x25: EJ-725 propuesto) con su elemento; después se cambia el tipo de un tramo (zapata corrida: EJ-860 propuesto) y otro
 * pasa a cadena de desplante aparente (BAP-03010). Se comprueba lo que guarda el servidor y el texto del panel, no los pixeles.
 */

interface Cimentacion {
  es_cimentacion: boolean;
  verticales: { cota_desplante_m: number | null; cota_piso_planta_baja_m: number; altura_m: number | null; cara_superior_de_la_losa_m: number | null };
  losa: { nombre: string } | null;
  nodos: { id: string }[];
  tramos: { trazo_id: string; tipo: string | null; aparente: boolean; elementos: string[]; concepto: { clave: string } | null }[];
}

test.describe('Cuantificador · cimentación en red', () => {
  test.setTimeout(120_000);

  test('copiar la red de planta baja a la cimentación como contratrabes y tipar tramos', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `CIM-${sufijo}`,
    });
    const pb = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'PB', archivo_url: 'planos/pb.dwg' });
    const cim = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Cimentación', archivo_url: 'planos/cim.dwg' });

    // Los dos niveles de la obra: planta baja (cota 0) y cimentación (desplante -0.25), cada uno con su hoja.
    const catalogo = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/niveles');
    const nivelPb = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${catalogo.find((n) => n.clave === 'PB')!.id}`, { tipo: 'planta', cota_piso_m: '0' });
    const nuevoNivel = await llamarApi<{ id: string }>(request, 'control', 'POST', '/niveles', { clave: `C${sufijo}`.slice(0, 20), descripcion: `Cimentación ${sufijo}` });
    await llamarApi(request, 'control', 'PUT', `/niveles/${nuevoNivel.id}/numero-de-nivel`, { numero_de_nivel: 0 }); // la cimentación es el nivel 0
    const nivelCim = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${nuevoNivel.id}`, { tipo: 'cimentacion', cota_piso_m: '-0.25' });
    await llamarApi(request, 'control', 'PUT', `/planos/${pb.id}/nivel`, { nivel_de_obra_id: nivelPb.id });
    await llamarApi(request, 'control', 'PUT', `/planos/${cim.id}/nivel`, { nivel_de_obra_id: nivelCim.id });

    // La red de planta baja: una L de dos tramos.
    const tramo = (desde: object, hasta: object) =>
      llamarApi<{ nodo_fin_id: string }>(request, 'control', 'POST', `/planos/${pb.id}/red-de-muros/tramos`, { version_plano: 1, desde, hasta, grosor_m: '0.15' });
    const a = await tramo({ x: 0, y: 0 }, { x: 6, y: 0 });
    await tramo({ nodo_id: a.nodo_fin_id }, { x: 6, y: 4 });
    const ver = () => llamarApi<Cimentacion>(request, 'control', 'GET', `/planos/${cim.id}/cimentacion?version_plano=1`);
    expect((await ver()).es_cimentacion).toBe(true);
    expect((await ver()).tramos).toHaveLength(0);

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${cim.id}`);
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    await expect(barra.getByRole('button', { name: 'Trazar muro', exact: true })).toHaveCount(0);
    await barra.getByRole('button', { name: 'Trazar cimentación', exact: true }).click();

    const panel = page.getByTestId('cimentacion-de-red');
    // Sin la losa de cimentación el panel lo dice y no deja copiar.
    await expect(panel.getByTestId('cimentacion-sin-losa')).toBeVisible();
    await panel.getByTestId('cimentacion-origen').selectOption({ label: 'PB' });
    await expect(panel.getByTestId('cimentacion-copiar')).toBeDisabled();

    // La losa de cimentación: una zona de uso «cimentacion» con su polígono sobre todo el predio.
    const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${cim.id}/zonas-de-losa`, {
      nombre: 'Losa de cimentación', altura_libre_m: '0.50', espesor_m: '0.15', uso_de_losa: 'cimentacion',
    });
    const poligono = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${cim.id}/trazos`, {
      version_plano: 1, fuente: 'pdf', geometria_wkt: 'POLYGON((-1 -1, 7 -1, 7 5, -1 5, -1 -1))', enlaces: [],
    });
    await llamarApi(request, 'control', 'PUT', `/trazos/${poligono.trazo_id}/losa`, { zona_id: zona.id });
    expect((await ver()).losa?.nombre).toBe('Losa de cimentación');

    await page.reload();
    await page.getByRole('region', { name: 'Paletas de herramientas' }).getByRole('button', { name: 'Trazar cimentación', exact: true }).click();
    await expect(panel.getByTestId('cimentacion-losa')).toContainText('Losa de cimentación');
    // Cotas: desplante = lecho inferior de la contratrabe; cara superior de la losa = lecho superior y arranque del muro de PB.
    await expect(panel.getByTestId('cimentacion-verticales')).toContainText('Desplante -0.25 m');
    await expect(panel.getByTestId('cimentacion-verticales')).toContainText('cara superior de la losa 0 m');
    await panel.getByTestId('cimentacion-origen').selectOption({ label: 'PB' });
    await panel.getByTestId('cimentacion-copiar').click();

    await expect.poll(async () => (await ver()).tramos.length).toBe(2);
    const copiada = await ver();
    expect(copiada.nodos).toHaveLength(3);
    expect(copiada.tramos.every((t) => t.tipo === 'contratrabe' && t.concepto?.clave === 'EJ-725' && t.elementos.join() === 'contratrabe')).toBe(true);
    await expect(panel.getByTestId('cimentacion-tramo')).toHaveCount(2);

    // Tipar el primer tramo como zapata corrida: su concepto sale del elemento (EJ-860, propuesto) y reemplaza a la contratrabe (no se cuenta dos veces).
    await panel.getByLabel('Tipo del tramo 1').selectOption('zapata_corrida');
    await expect.poll(async () => (await ver()).tramos.map((t) => t.tipo).sort()).toEqual(['contratrabe', 'zapata_corrida']);
    const zapata = (await ver()).tramos.find((t) => t.tipo === 'zapata_corrida')!;
    expect(zapata.concepto?.clave).toBe('EJ-860');
    expect(zapata.elementos).toEqual(['zapata_corrida']);
    // El segundo tramo pasa a cadena de desplante aparente: BAP-03010 (BAP-01100 si no lo es).
    await panel.getByLabel('Tipo del tramo 2').selectOption('cadena_desplante');
    await expect.poll(async () => (await ver()).tramos.find((t) => t.tipo === 'cadena_desplante')?.concepto?.clave).toBe('BAP-01100');
    await panel.getByTestId('cimentacion-aparente').click();
    await expect.poll(async () => (await ver()).tramos.find((t) => t.tipo === 'cadena_desplante')?.concepto?.clave).toBe('BAP-03010');

    // La hoja de planta baja no cambió y no es de cimentación: conserva «Trazar muro».
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${pb.id}`);
    await expect(page.getByRole('region', { name: 'Paletas de herramientas' }).getByRole('button', { name: 'Trazar muro', exact: true })).toBeVisible();
    const redPb = await llamarApi<{ tramos: unknown[] }>(request, 'control', 'GET', `/planos/${pb.id}/red-de-muros?version_plano=1`);
    expect(redPb.tramos).toHaveLength(2);
  });
});
