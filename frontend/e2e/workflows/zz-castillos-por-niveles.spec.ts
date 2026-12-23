import { altoPropio, cajaEstable, crearArtefactoAutorizado, entrarComo, expect, llamarApi, medidasPropias, test } from '../infraestructura';

/**
 * D-662 · cada castillo de la red sube lo que sube en su lugar. Dos muros de 9 m con un artefacto de castillos cada 3 m: uno en un nivel de 3.00 m y el siguiente en uno de 4.20 m
 * (con su losa dibujada encima cada uno): los castillos a 0, 3 y 6 m suben 3.00; el del nodo compartido (9 m, donde el muro de 4.20 lo pide) y los demás suben 4.20, y el panel del primer muro dice los dos niveles. Se comprueba lo
 * que guarda el servidor y lo que dice la pantalla.
 *
 * Rango de alto de castillo propio: 39.0 (`altoPropio(39)`), anotado en `infraestructura.ts`.
 */

interface Niveles {
  niveles: { id: string | null; numero: number; planta_id: string }[];
  catalogo: { id: string; clave: string }[];
}
interface Castillos {
  castillos: { id: string; suprimido: boolean; distancia_m: string | null; x: number | null; alto_m: string | null; nivel_numero: number | null; elemento_ref: string }[];
}

test.describe('Cuantificador · castillos por niveles', () => {
  test.setTimeout(150_000);

  test('dos muros en dos niveles: cada castillo sube lo de su lugar y el panel del primero dice los dos niveles', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const { a, b } = medidasPropias();
    const clave = `KN${sufijo}`.slice(0, 20);
    await llamarApi(request, 'control', 'POST', '/elementos-parametricos', {
      clave, nombre: `Castillo ${clave}`, tipo: 'castillo', parametros: { largo: 0.3 + a / 10, ancho: 0.15 + b, alto: Number(altoPropio(39).toFixed(6)) },
    });
    const artefacto = await crearArtefactoAutorizado<{ id: string }>(request, {
      nombre: `Confinado ${clave} cada 3 m`, tipo: 'confinado', material: 'tabique_rojo', ubicacion: 'interior',
      partes: [{ nombre: 'Cuerpo', desde_m: '0', hasta_m: '3', rol: 'cuerpo' }],
      elementos: [{ ref: clave, regla: 'separacion', sep_m: '3' }],
    });
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `CPN-${sufijo}`.slice(0, 20),
    });
    const hoja = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `PB ${sufijo}`, archivo_url: 'planos/pb-por-niveles.pdf' });
    const lista = () => llamarApi<Niveles>(request, 'control', 'GET', `/obras/${obra.id}/niveles-de-piso-a-techo`);
    const pbCatalogo = (await lista()).catalogo.find((c) => c.clave === 'PB')!;
    const pb = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${pbCatalogo.id}`, {
      tipo: 'planta', cota_piso_m: '0', altura_entrepiso_m: '3.25', espesor_losa_m: '0.25',
    });
    await llamarApi(request, 'control', 'PUT', `/planos/${hoja.id}/nivel`, { nivel_de_obra_id: pb.id });

    // Dos niveles de la misma planta, cada uno con su losa dibujada: la de 3.00 m sobre los primeros 9 m del muro y la de 4.20 m sobre los otros 9.
    const nivel = async (nombre: string, altura: string, desde: number, hasta: number) => {
      const n = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/niveles-de-piso-a-techo`, {
        planta_id: pb.id, plano_id: hoja.id, nombre, altura_libre_m: altura, espesor_m: '0.25',
      });
      const losa = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${hoja.id}/trazos`, {
        version_plano: 1, fuente: 'pdf', geometria_wkt: `POLYGON((${desde} -3, ${hasta} -3, ${hasta} 3, ${desde} 3, ${desde} -3))`, enlaces: [],
      });
      await llamarApi(request, 'control', 'PUT', `/trazos/${losa.trazo_id}/losa`, { zona_id: n.id });
      return n.id;
    };
    const bajo = await nivel('Losa de 3.00', '3.00', 0, 9);
    const alto = await nivel('Losa de 4.20', '4.20', 9, 18);

    const tramo = (desde: number, hasta: number, nivelId: string) =>
      llamarApi(request, 'control', 'POST', `/planos/${hoja.id}/red-de-muros/tramos`, {
        version_plano: 1, desde: { x: desde, y: 0 }, hasta: { x: hasta, y: 0 }, grosor_m: '0.15', enlaces: [], muro_plantilla_id: artefacto.id, nivel_piso_techo_id: nivelId,
      });
    await tramo(0, 9, bajo);
    await tramo(9, 18, alto);
    const castillos = async () => (await llamarApi<Castillos>(request, 'control', 'GET', `/planos/${hoja.id}/castillos?version_plano=1`)).castillos.filter((c) => !c.suprimido);
    const por = (await castillos()).map((c) => ({ x: c.x ?? -1, alto: Number(c.alto_m), nivel: c.nivel_numero })).sort((p, q) => p.x - q.x);
    expect(por.map((c) => c.alto)).toEqual([3, 3, 3, 4.2, 4.2, 4.2, 4.2].map((v) => expect.closeTo(v, 2)));
    expect(por.map((c) => c.nivel)).toEqual([1, 1, 1, 2, 2, 2, 2]);

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${hoja.id}`);
    await page.getByRole('region', { name: 'Paletas de herramientas' }).getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
    const primero = (await castillos()).find((c) => Math.abs((c.x ?? -1) - 3) < 0.05)!;
    const caja = (await page.locator(`[data-castillo-id="${primero.id}"] .visor__castillo-zona`).boundingBox())!;
    await page.mouse.click(caja.x + caja.width / 2, caja.y + caja.height / 2);
    const panel = page.getByTestId('castillos-del-muro');
    await expect(panel.getByTestId('castillos-niveles')).toHaveText('Castillos en los niveles 1 y 2');
    await expect(panel.getByTestId('castillos-titulo')).toHaveText(`${clave} cada 3.00 m`);
    await expect(panel.getByTestId('castillos-del-muro-resumen')).toHaveText('4 castillos: 4 del artefacto');
  });
});
