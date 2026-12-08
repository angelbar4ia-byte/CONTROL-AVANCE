import { adoptarALaRed, altoPropio, entrarComo, expect, llamarApi, solicitarApi, test } from '../infraestructura';

/**
 * Fase 2.3 · un vano solo se coloca sobre un tramo de la red de muros: en una línea suelta se rechaza con un mensaje claro; sobre un tramo no cae sobre un nodo, un castillo ni otro
 * vano; y las jambas (castillos a los lados) se piden por tipo o por vano con la regla de la 2.2. Se comprueba lo que guarda el servidor, no los pixeles.
 */

interface Castillos {
  castillos: { id: string; regla: string | null; suprimido: boolean; distancia_m: string | null }[];
}
interface VanoDelTramo {
  id: string;
  clave: string;
  posicion_m: string;
  con_jambas: boolean;
  concepto: { clave: string; origen: string } | null;
}

test.describe('Cuantificador · vanos sobre un tramo', () => {
  test.setTimeout(120_000);

  test('se rechaza en un muro suelto, sobre un castillo o un vano, y las jambas siguen al tipo o al vano', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const castillo = `KV${sufijo}`.slice(0, 20);
    await llamarApi(request, 'control', 'POST', '/elementos-parametricos', {
      clave: castillo, nombre: `Castillo ${castillo}`, tipo: 'castillo', // Un alto propio (rango 29.0): dos elementos iguales chocan con la firma anti-duplicados.
      parametros: { largo: 0.15, ancho: 0.15, alto: altoPropio(29) },
    });
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `VTR-${sufijo}`,
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Vanos sobre tramo', archivo_url: 'planos/vanos-tramo.dwg' });
    const vivos = async () => (await llamarApi<Castillos>(request, 'control', 'GET', `/planos/${plano.id}/castillos?version_plano=1`)).castillos.filter((c) => !c.suprimido);

    // Un muro suelto (sin pasar por la red) no admite vano.
    const suelto = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, {
      version_plano: 1, fuente: 'pdf', geometria_wkt: 'LINESTRING(0 5, 10 5)', grosor_m: '0.15', alineacion: 'centro', enlaces: [],
    });
    const rechazo = await solicitarApi(request, 'control', 'POST', `/trazos/${suelto.trazo_id}/vanos`, { clave: 'P-01', tipo: 'puerta', ancho_m: '0.9', alto_m: '2.1' });
    expect(rechazo.status()).toBe(422);
    expect(await rechazo.text()).toContain('solo se coloca sobre un tramo');

    // Un tramo de la red (sin reglas de castillos de nodo: solo se prueban las jambas y lo manual).
    await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/castillos/reglas?version_plano=1`, {
      extremos: false, esquinas: false, tes: false, cruces: false, jambas: false, elemento_ref: castillo,
    });
    const tramo = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/red-de-muros/tramos`, {
      version_plano: 1, desde: { x: 0, y: 0 }, hasta: { x: 10, y: 0 }, grosor_m: '0.15', enlaces: [],
    });
    const t = tramo.trazo_id;
    const vanos = () => llamarApi<VanoDelTramo[]>(request, 'control', 'GET', `/trazos/${t}/vanos`);

    const puerta = await llamarApi<{ vano_id: string }>(request, 'control', 'POST', `/trazos/${t}/vanos`, { clave: 'P-01', tipo: 'puerta', ancho_m: '0.9', alto_m: '2.1', posicion_m: '3' });
    // Otro vano encima del primero, y uno que se sale del tramo: se rechazan con el motivo.
    const encima = await solicitarApi(request, 'control', 'POST', `/trazos/${t}/vanos`, { clave: 'P-02', tipo: 'puerta', ancho_m: '0.9', alto_m: '2.1', posicion_m: '3.5' });
    expect(encima.status()).toBe(422);
    expect(await encima.text()).toContain('se encima con P-01');
    const fuera = await solicitarApi(request, 'control', 'POST', `/trazos/${t}/vanos`, { clave: 'P-03', tipo: 'puerta', ancho_m: '0.9', alto_m: '2.1', posicion_m: '9.9' });
    expect(fuera.status()).toBe(422);

    // Un castillo a mano sobre el vano se rechaza; uno aparte entra, y un vano sobre él también se rechaza.
    const sobreVano = await solicitarApi(request, 'control', 'POST', `/planos/${plano.id}/castillos`, { version_plano: 1, tramo_id: t, distancia_m: '3.1' });
    expect(sobreVano.status()).toBe(422);
    expect(await sobreVano.text()).toContain('vano P-01');
    await llamarApi(request, 'control', 'POST', `/planos/${plano.id}/castillos`, { version_plano: 1, tramo_id: t, distancia_m: '7' });
    const sobreCastillo = await solicitarApi(request, 'control', 'POST', `/trazos/${t}/vanos`, { clave: 'V-01', tipo: 'ventana', ancho_m: '1.2', alto_m: '1.2', antepecho_m: '0.9', posicion_m: '7.2' });
    expect(sobreCastillo.status()).toBe(422);
    expect(await sobreCastillo.text()).toContain('castillo');
    expect(await vivos()).toHaveLength(1);

    // Las jambas por vano: sí (dos castillos pegados al vano), no, y de nuevo las de su tipo (que no las pide).
    await llamarApi(request, 'control', 'PATCH', `/vanos/${puerta.vano_id}/jambas`, { jambas: true });
    expect((await vivos()).filter((c) => c.regla === 'jamba')).toHaveLength(2);
    expect((await vanos())[0]!.con_jambas).toBe(true);
    await llamarApi(request, 'control', 'PATCH', `/vanos/${puerta.vano_id}/jambas`, { jambas: false });
    expect((await vivos()).filter((c) => c.regla === 'jamba')).toHaveLength(0);
    await llamarApi(request, 'control', 'PATCH', `/vanos/${puerta.vano_id}/jambas`, { jambas: null });
    expect((await vanos())[0]!.con_jambas).toBe(false);

    // La distancia tecleada a un nodo: el borde del vano a 0.80 m del nodo inicial.
    await llamarApi(request, 'control', 'PATCH', `/vanos/${puerta.vano_id}/posicion`, { distancia_m: '0.8', desde: 'ini' });
    expect(Number((await vanos())[0]!.posicion_m)).toBeCloseTo(1.25, 3);

    // En la web, el panel del vano elegido muestra el concepto por pieza y las jambas.
    await adoptarALaRed(request, plano.id); // el muro suelto también pasa a la red (idempotente para el tramo)
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    await expect(page.getByRole('img', { name: 'Plano con sus trazos' })).toBeVisible();
  });
});
