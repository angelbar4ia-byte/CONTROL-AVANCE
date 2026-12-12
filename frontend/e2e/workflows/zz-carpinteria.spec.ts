import { entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * Fase 2.6 · ventanas, ventanales, canceles y domos. Control de obra propone el juego inicial de conceptos por la bandeja (sin claves definitivas: se proponen con clave provisional y
 * sin precio); el cancel de baño solo se coloca dentro de un espacio de tipo baño y el domo deja su hueco en la losa de la azotea y se va con él. Las dos herramientas nuevas están en la
 * barra y su panel dice qué concepto por pieza y qué subcontrato por m² lleva el tipo. Se comprueba lo que guarda el servidor y el texto del panel, no los pixeles (el trazo con el ratón
 * sobre el lienzo lo cubren los E2E de cada herramienta de dibujo).
 */

interface Tipo {
  id: string;
  clave: string;
  tipo: string;
  propuesta_clave: string | null;
  propuesta_subcontrato_clave: string | null;
  concepto_clave: string | null;
}
interface Cancel {
  id: string;
  clave: string;
  ancho_m: string;
  alto_m: string;
  area_m2: string;
}
interface Domo {
  id: string;
  clave: string;
  area_m2: string;
  losa_trazo_id: string | null;
}

test.describe('Cuantificador · carpintería y cancelería', () => {
  test.setTimeout(120_000);

  test('se proponen los conceptos por la bandeja, el cancel solo va en un baño y el domo deja su hueco en la losa', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `CAR-${sufijo}`,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Azotea', archivo_url: 'planos/azotea.dwg' });
    const nuevoNivel = await llamarApi<{ id: string }>(request, 'control', 'POST', '/niveles', { clave: `A${sufijo}`.slice(0, 20), descripcion: `Azotea ${sufijo}` });
    const nivel = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${nuevoNivel.id}`, { tipo: 'azotea', cota_piso_m: '2.7' });
    await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/nivel`, { nivel_de_obra_id: nivel.id });
    await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/escala`, { punto_a: [0, 0], punto_b: [4, 0], distancia_m: '4' }); // 1 m por unidad

    // Los tipos nuevos nacen con el catálogo de la organización.
    const tipos = () => llamarApi<Tipo[]>(request, 'control', 'GET', '/vanos-version');
    const claves = (await tipos()).map((t) => t.clave);
    expect(claves).toEqual(expect.arrayContaining(['V-03', 'VT-01', 'VT-02', 'CA-01', 'CA-02', 'CB-01', 'CB-02', 'D-01', 'D-02']));

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    const barra = page.getByRole('region', { name: 'Paletas de herramientas' });
    await expect(barra.getByRole('button', { name: 'Cancel de baño', exact: true })).toBeVisible();
    await barra.getByRole('button', { name: 'Domo', exact: true }).click();

    // El panel del domo dice qué lleva el tipo y propone el juego inicial por la bandeja (sin inventar claves definitivas).
    const panel = page.getByTestId('opciones-domo');
    await expect(panel).toBeVisible();
    await panel.getByTestId('proponer-conceptos-iniciales').click();
    await expect.poll(async () => (await tipos()).find((t) => t.clave === 'D-01')?.propuesta_clave).toBe('NUEVO-D-01');
    const d01 = (await tipos()).find((t) => t.clave === 'D-01')!;
    expect(d01.propuesta_subcontrato_clave).toBe('NUEVO-SUB-DOMO');
    expect(d01.concepto_clave).toBeNull(); // la clave definitiva la da Control de obra al autorizar
    await expect(panel.getByTestId('conceptos-de-la-pieza')).toContainText('propuesto (NUEVO-D-01)');
    const pendientes = await llamarApi<{ concepto_clave: string; clase: string }[]>(request, 'control', 'GET', '/propuestas-de-estructura/pendientes');
    expect(pendientes.filter((p) => p.clase === 'concepto_nuevo').map((p) => p.concepto_clave)).toEqual(
      expect.arrayContaining(['NUEVO-D-01', 'NUEVO-D-02', 'NUEVO-CB-01', 'NUEVO-VT-01', 'NUEVO-CA-02', 'NUEVO-SUB-DOMO', 'NUEVO-SUB-VENTANAL']),
    );

    // La losa de la azotea y un domo encima: su hueco sale de la losa.
    const zona = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${plano.id}/zonas-de-losa`, {
      nombre: 'Losa de azotea', altura_libre_m: '2.5', espesor_m: '0.12', uso_de_losa: 'azotea',
    });
    const poligono = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, {
      version_plano: 1, fuente: 'pdf', geometria_wkt: 'POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))', enlaces: [],
    });
    await llamarApi(request, 'control', 'PUT', `/trazos/${poligono.trazo_id}/losa`, { zona_id: zona.id });
    const domo = await llamarApi<Domo>(request, 'control', 'POST', `/planos/${plano.id}/domos`, { version_plano: 1, x: 5, y: 5 });
    expect(domo.clave).toBe('D-01');
    expect(Number(domo.area_m2)).toBeCloseTo(0.81, 6);
    expect(domo.losa_trazo_id).toBe(poligono.trazo_id);
    expect(await llamarApi<Domo[]>(request, 'control', 'GET', `/planos/${plano.id}/domos?version_plano=1`)).toHaveLength(1);

    // Un domo sobre la losa de cimentación se rechaza (la azotea y el entrepiso sí).
    const cimentacion = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Cimentación', archivo_url: 'planos/cim.dwg' });
    const nivelCim = await llamarApi<{ id: string }>(request, 'control', 'POST', '/niveles', { clave: `C${sufijo}`.slice(0, 20), descripcion: `Cimentación ${sufijo}` });
    await llamarApi(request, 'control', 'PUT', `/niveles/${nivelCim.id}/numero-de-nivel`, { numero_de_nivel: 0 });
    const ncim = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${nivelCim.id}`, { tipo: 'cimentacion', cota_piso_m: '-0.25' });
    await llamarApi(request, 'control', 'PUT', `/planos/${cimentacion.id}/nivel`, { nivel_de_obra_id: ncim.id });
    await llamarApi(request, 'control', 'PUT', `/planos/${cimentacion.id}/escala`, { punto_a: [0, 0], punto_b: [4, 0], distancia_m: '4' });
    const zonaCim = await llamarApi<{ id: string }>(request, 'control', 'POST', `/planos/${cimentacion.id}/zonas-de-losa`, {
      nombre: 'Losa de cimentación', altura_libre_m: '0.50', espesor_m: '0.15', uso_de_losa: 'cimentacion',
    });
    const polCim = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${cimentacion.id}/trazos`, {
      version_plano: 1, fuente: 'pdf', geometria_wkt: 'POLYGON((0 0, 10 0, 10 10, 0 10, 0 0))', enlaces: [],
    });
    await llamarApi(request, 'control', 'PUT', `/trazos/${polCim.trazo_id}/losa`, { zona_id: zonaCim.id });
    const sobreCim = await solicitarApi(request, 'control', 'POST', `/planos/${cimentacion.id}/domos`, { version_plano: 1, x: 5, y: 5 });
    expect(sobreCim.status()).toBe(422);
    expect(await sobreCim.text()).toContain('entrepiso');

    // El cancel de baño solo en un espacio de tipo baño.
    const bano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/espacios`, { nombre: `Baño ${sufijo}`, tipo: 'bano' });
    const cocina = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/espacios`, { nombre: `Cocina ${sufijo}`, tipo: 'cocina' });
    const linea = { desde: { x: 1, y: 1 }, hasta: { x: 2, y: 1 } };
    const enCocina = await solicitarApi(request, 'control', 'POST', `/planos/${plano.id}/canceles-de-bano`, { version_plano: 1, espacio_id: cocina.id, ...linea });
    expect(enCocina.status()).toBe(422);
    expect(await enCocina.text()).toContain('espacio de tipo baño');
    const cancel = await llamarApi<Cancel>(request, 'control', 'POST', `/planos/${plano.id}/canceles-de-bano`, { version_plano: 1, espacio_id: bano.id, ...linea });
    expect(cancel.clave).toBe('CB-02'); // 1.00 × 1.90 m: el tipo del catálogo con esas medidas
    expect(Number(cancel.ancho_m)).toBeCloseTo(1, 3);
    expect(Number(cancel.area_m2)).toBeCloseTo(1.9, 6);

    // El panel del cancel de baño elige el baño y muestra los tipos con su concepto propuesto.
    await page.reload();
    await page.getByRole('region', { name: 'Paletas de herramientas' }).getByRole('button', { name: 'Cancel de baño', exact: true }).click();
    const panelCancel = page.getByTestId('opciones-cancel_bano');
    await expect(panelCancel).toBeVisible();
    await expect(panelCancel.getByLabel('Baño del cancel')).toContainText(`Baño ${sufijo}`);
    await expect(panelCancel.getByLabel('Baño del cancel')).not.toContainText(`Cocina ${sufijo}`);
    await expect(panelCancel.getByTestId('conceptos-de-la-pieza')).toContainText('propuesto (NUEVO-CB-01)');

    // Quitar el domo y el cancel los saca de la hoja (el hueco se va con el domo).
    expect((await solicitarApi(request, 'control', 'DELETE', `/domos/${domo.id}`)).status()).toBe(204);
    expect(await llamarApi<Domo[]>(request, 'control', 'GET', `/planos/${plano.id}/domos?version_plano=1`)).toHaveLength(0);
    expect((await solicitarApi(request, 'control', 'DELETE', `/canceles-de-bano/${cancel.id}`)).status()).toBe(204);
    expect(await llamarApi<Cancel[]>(request, 'control', 'GET', `/espacios/${bano.id}/canceles-de-bano`)).toHaveLength(0);
  });
});
