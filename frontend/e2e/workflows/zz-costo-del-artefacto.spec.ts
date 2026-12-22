import type { APIRequestContext, Locator } from '@playwright/test';

import { entrarComo, expect, llamarApi, medidasPropias, test, crearArtefactoAutorizado } from '../infraestructura';

/**
 * «Cuánto cuesta un artefacto»: a quien puede ver precios, la pestaña «Artefacto» le da precio e importe por concepto, el total y el costo por m² del muro de
 * muestra, y el catálogo de artefactos de «Presupuesto» el costo por m² de cada uno. El residente no ve precios (el servidor no se los manda). Nada de esto
 * escribe cantidades.
 *
 * Los conceptos de castillo y cadena son de cada corrida (así su precio no depende de lo que otros specs hayan dejado): castillo por pieza $50, castillo por ml
 * $90 y la cadena sin precio, que deja el costo «Incompleto». La mampostería (EST-02010, compartido) lleva su partida de $200; el total se comprueba contra los
 * renglones, no contra un número fijo.
 *
 * Rango de alto de castillo reservado: 35.0. Las medidas de sus dos elementos salen de `medidasPropias()`, así dos repeticiones a la vez nunca chocan.
 */

const PARTES = [{ nombre: 'Cuerpo', desde_m: '0', hasta_m: '3', rol: 'cuerpo' }];

interface Escena {
  readonly obraId: string;
  readonly planoId: string;
  readonly nombre: string;
  readonly castillo: string;
  readonly cadena: string;
  readonly porPieza: string;
  readonly porMetro: string;
  readonly sinPrecio: string;
}

async function prepararEscena(request: APIRequestContext): Promise<Escena> {
  const sufijo = Date.now().toString(36).toUpperCase() + Math.floor(Math.random() * 100);
  const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
  const buscar = async (clave: string) => (await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/conceptos')).find((c) => c.clave === clave)?.id;
  const concepto = async (clave: string, unidad: string): Promise<string> => {
    const existente = await buscar(clave);
    if (existente) return existente;
    try {
      return (
        await llamarApi<{ id: string }>(request, 'control', 'POST', '/conceptos', {
          tipo: 'concepto', clave, descripcion: `Concepto ${clave} del catálogo`, unidad_id: unidades.find((u) => u.clave === unidad)!.id,
        })
      ).id;
    } catch {
      return (await buscar(clave))!; // otra corrida lo creó a la vez
    }
  };
  const porPieza = `EST-P${sufijo}`.slice(0, 20);
  const porMetro = `EST-M${sufijo}`.slice(0, 20);
  const sinPrecio = `EST-S${sufijo}`.slice(0, 20);
  const partidas = [
    { clave: 'EST-02010', unidad: 'm2', precio: '200' },
    { clave: porPieza, unidad: 'pza', precio: '50' },
    { clave: porMetro, unidad: 'ml', precio: '90' },
    { clave: sinPrecio, unidad: 'ml', precio: '0' },
  ];
  const ids = new Map<string, string>();
  for (const p of partidas) ids.set(p.clave, await concepto(p.clave, p.unidad));

  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave: `CDA-${sufijo}`.slice(0, 20),
  });
  const [base] = await llamarApi<{ id: string; nivel_id: string; etapa_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  for (const p of partidas) {
    await llamarApi(request, 'residente', 'POST', '/actividades', {
      obra_id: obra.id, descripcion: `Partida ${p.clave}`, orden_cambio: `OC-${sufijo}`, cant_base: '1', precio_unitario: p.precio, precio_destajo: '1',
      concepto_id: ids.get(p.clave), nivel_id: base!.nivel_id, etapa_id: base!.etapa_id,
    });
  }

  const { a: ancho, b: extraAlto } = medidasPropias();
  const delCastillo = medidasPropias(); // no cambia lo que ocupa en el muro (largo 0.15): solo su fondo y su alto
  const castillo = `KC${sufijo}`.slice(0, 20);
  const cadena = `CC${sufijo}`.slice(0, 20);
  const elemento = (cuerpo: Record<string, unknown>) => llamarApi<{ id: string }>(request, 'control', 'POST', '/elementos-parametricos', cuerpo);
  const k = await elemento({ clave: castillo, nombre: `Castillo ${castillo}`, tipo: 'castillo', parametros: { largo: 0.15, ancho: 0.15 + delCastillo.b, alto: Number((35 + delCastillo.a - 0.15).toFixed(6)) } });
  const ce = await elemento({ clave: cadena, nombre: `Cadena ${cadena}`, tipo: 'lineal', categoria: 'cadenas', subcategoria: 'intermedia', parametros: { ancho, alto: 0.2 + extraAlto } });
  const enlazar = (id: string, cuerpo: Record<string, unknown>) => llamarApi(request, 'control', 'POST', `/elementos-parametricos/${id}/conceptos-por-contexto`, cuerpo);
  await enlazar(k.id, { concepto_id: ids.get(porPieza), unidad: 'pza', toma: { acero: true, estribos: true, alambre: true }, alto_hasta_m: 4 });
  await enlazar(k.id, { concepto_id: ids.get(porMetro), unidad: 'ml', toma: { concreto: true, cimbra: true } });
  await enlazar(ce.id, { concepto_id: ids.get(sinPrecio), unidad: 'ml', toma: { acero: true, estribos: true, alambre: true, concreto: true, cimbra: true } });

  const nombre = `Muro con costo ${sufijo}`;
  await crearArtefactoAutorizado(request, {
    nombre, tipo: 'confinado', material: 'tabique_rojo', ubicacion: 'interior', partes: PARTES,
    elementos: [{ ref: castillo, regla: 'separacion', sep_m: '3' }, { ref: cadena, posicion: 'intermedia', z_m: '2.30' }],
  });
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `Costo ${sufijo}`, archivo_url: `planos/costo-${sufijo}.dwg` });
  const nivelDeObra = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${base!.nivel_id}`, { tipo: 'planta', cota_piso_m: '0' });
  await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/nivel`, { nivel_de_obra_id: nivelDeObra.id });
  return { obraId: obra.id, planoId: plano.id, nombre, castillo, cadena, porPieza, porMetro, sinPrecio };
}

/** `$3,330.00` o `16.65 m2` → 3330, 16.65. */
const numero = (texto: string): number => Number(/-?[\d,]+(\.\d+)?/.exec(texto)![0].replace(/,/g, ''));

/** La fila del concepto: cantidad, precio e importe tal como se leen. */
async function renglon(fila: Locator): Promise<{ cantidad: number; precio: number; importe: number }> {
  const precio = fila.locator('[data-celda="precio"]');
  const cantidad = precio.locator('xpath=preceding-sibling::td[1]');
  return {
    cantidad: numero(await cantidad.innerText()),
    precio: numero(await precio.innerText()),
    importe: numero(await fila.locator('[data-celda="importe"]').innerText()),
  };
}

test.describe('Cuantificador · cuánto cuesta un artefacto', () => {
  test.setTimeout(150_000);

  test('Control ve precio, importe, total y costo por m²; lo que falta se marca; el residente no ve precios', async ({ page, request, browser }) => {
    const e = await prepararEscena(request);
    const abrirArtefacto = async (p: typeof page) => {
      await p.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
      await p.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Artefacto/ }).click();
      await p.getByRole('navigation', { name: 'Plantillas de muro' }).getByRole('button', { name: new RegExp(e.nombre) }).click();
      return p.getByTestId('composicion-del-artefacto');
    };

    await page.setViewportSize({ width: 1280, height: 900 });
    await entrarComo(page, 'control');

    // El catálogo de artefactos de «Presupuesto»: el costo por m² de cada uno, marcado si está incompleto, con una sola nota del muro de muestra.
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    const fila = page.getByTestId('listado-de-artefactos').getByRole('row').filter({ hasText: e.nombre });
    const delListado = fila.getByTestId('costo-del-artefacto');
    await expect(delListado).toContainText(/\$[\d,]+\.\d{2} por m²/);
    await expect(delListado).toContainText('Incompleto');
    await expect(page.getByTestId('muro-de-muestra-del-costo')).toHaveCount(1);
    await expect(page.getByTestId('muro-de-muestra-del-costo')).toContainText('6.00 m');
    const costoDelListado = numero(await delListado.innerText());

    const composicion = await abrirArtefacto(page);
    const castillo = composicion.locator(`[data-elemento="${e.castillo}"] tr`);
    await expect(composicion.locator(`[data-elemento="${e.cadena}"]`)).toContainText('Sin precio');
    await expect(composicion.getByTestId('costo-incompleto')).toHaveText(`Incompleto: 1 sin precio (${e.sinPrecio})`);
    await expect(composicion.locator('[data-fila="mamposteria"]')).toContainText('− castillos 1.35 m² = 16.65 m²');

    const filas = [
      await renglon(composicion.locator('[data-fila="mamposteria"] tr')),
      await renglon(castillo.filter({ hasText: e.porPieza })),
      await renglon(castillo.filter({ hasText: e.porMetro })),
    ];
    expect(filas.map((f) => f.cantidad)).toEqual([16.65, 3, 9]);
    expect(filas.slice(1).map((f) => f.precio)).toEqual([50, 90]);
    for (const f of filas) expect(f.importe).toBeCloseTo(f.cantidad * f.precio, 2);
    const total = numero(await composicion.getByTestId('total-del-costo').locator('td').innerText());
    expect(total).toBeCloseTo(filas.reduce((s, f) => s + f.importe, 0), 2);
    const porM2 = numero(await composicion.getByTestId('costo-por-m2').locator('strong').innerText());
    expect(porM2).toBeCloseTo(total / 18, 2);
    expect(porM2).toBeCloseTo(costoDelListado, 2); // el mismo muro de muestra en las dos pantallas

    // El residente ve las cantidades, pero ningún precio: ni columnas, ni totales, ni el costo del listado.
    const contexto = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const residente = await contexto.newPage();
    await entrarComo(residente, 'residente');
    await residente.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    await expect(residente.getByTestId('listado-de-artefactos').getByRole('row').filter({ hasText: e.nombre })).toBeVisible();
    await expect(residente.getByTestId('costo-del-artefacto')).toHaveCount(0);
    await expect(residente.getByTestId('muro-de-muestra-del-costo')).toHaveCount(0);
    const sinPrecios = await abrirArtefacto(residente);
    await expect(sinPrecios.locator('[data-fila="mamposteria"]')).toContainText('16.65 m²');
    await expect(sinPrecios.getByTestId('costo-por-m2')).toHaveCount(0);
    await expect(sinPrecios.getByRole('columnheader', { name: 'Precio' })).toHaveCount(0);
    await expect(sinPrecios.getByRole('columnheader', { name: 'Importe' })).toHaveCount(0);
    await expect(sinPrecios).not.toContainText('$');
    await contexto.close();
  });
});
