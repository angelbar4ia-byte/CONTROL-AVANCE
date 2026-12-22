import type { APIRequestContext } from '@playwright/test';

import { altoPropio, cajaEstable, calibrarUnoAUno, entrarComo, expect, llamarApi, medidasPropias, test, crearArtefactoAutorizado } from '../infraestructura';

/**
 * El rastro por artefacto: el panel de artefactos de «Presupuesto» dice qué aporta cada artefacto a la obra y qué se está quedando sin sumar.
 *  1. Al entrar se ve el catálogo, como siempre.
 *  2. «En la obra»: una fila por artefacto con sus muros y m²; al abrirla, sus conceptos y sus muros; un clic en un muro lo elige en el plano, en su hoja.
 *  3. «Sin sumar (n)»: la cadena sin partida aparece con su cantidad y qué hacer; al agregar la partida, «Todo lo trazado está sumando».
 *
 * Rango de alto de castillo reservado: 34.0 (`altoPropio(34)`).
 */

const CONCEPTOS: ReadonlyArray<readonly [string, string]> = [
  ['EST-02010', 'm2'], ['EST-10010', 'pza'], ['EST-02110', 'ml'], ['EST-02310', 'ml'],
];

async function asegurarConcepto(request: APIRequestContext, clave: string, unidad: string): Promise<string> {
  const buscar = async () => (await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/conceptos')).find((c) => c.clave === clave)?.id;
  const existente = await buscar();
  if (existente) return existente;
  const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
  try {
    return (
      await llamarApi<{ id: string }>(request, 'control', 'POST', '/conceptos', {
        tipo: 'concepto', clave, descripcion: `Concepto ${clave} del catálogo`, unidad_id: unidades.find((u) => u.clave === unidad)!.id,
      })
    ).id;
  } catch {
    // Otra corrida lo creó a la vez.
    return (await buscar())!;
  }
}

async function prepararEscena(request: APIRequestContext) {
  const sufijo = Date.now().toString(36).toUpperCase() + Math.floor(Math.random() * 100);
  const ids = new Map<string, string>();
  for (const [clave, unidad] of CONCEPTOS) ids.set(clave, await asegurarConcepto(request, clave, unidad));
  await llamarApi(request, 'control', 'POST', '/semilla-de-confinado');

  const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
  const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
  const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
  const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
    cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
    prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
    residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
    clave: `RPA-${sufijo}`.slice(0, 20),
  });
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
  const arbol = await llamarApi<{ nodos: { id: string; tipo: string }[] }>(request, 'control', 'GET', `/obras/${obra.id}/arbol`);
  const nivelPB = arbol.nodos.find((n) => n.tipo === 'nivel')!;
  const etapa = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, { tipo: 'etapa', parent_id: nivelPB.id, nombre: 'Muro por artefacto' });
  const [base] = await llamarApi<{ nivel_id: string; etapa_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const agregarPartida = async (clave: string) => {
    await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, { tipo: 'concepto', parent_id: etapa.id, concepto_id: ids.get(clave) });
    await llamarApi(request, 'residente', 'POST', '/actividades', {
      obra_id: obra.id, descripcion: `Partida ${clave}`, orden_cambio: `OC-${sufijo}`, cant_base: '1', precio_unitario: '10', precio_destajo: '5',
      concepto_id: ids.get(clave), nivel_id: base!.nivel_id, etapa_id: base!.etapa_id,
    });
  };
  // La cadena (EST-02310) se queda sin partida: es lo que el panel tiene que decir.
  for (const [clave] of CONCEPTOS) if (clave !== 'EST-02310') await agregarPartida(clave);

  const { a: ancho, b: extraAlto } = medidasPropias();
  const castillo = `KR${sufijo}`.slice(0, 20);
  const cadena = `CR${sufijo}`.slice(0, 20);
  const el = (cuerpo: Record<string, unknown>) => llamarApi<{ id: string }>(request, 'control', 'POST', '/elementos-parametricos', cuerpo);
  const k = await el({ clave: castillo, nombre: `Castillo ${castillo}`, tipo: 'castillo', parametros: { largo: 0.15, ancho: 0.15, alto: Number(altoPropio(34).toFixed(6)) } });
  const ce = await el({ clave: cadena, nombre: `Cadena ${cadena}`, tipo: 'lineal', categoria: 'cadenas', subcategoria: 'intermedia', parametros: { ancho, alto: 0.2 + extraAlto } });
  const concepto = (id: string, cuerpo: Record<string, unknown>) => llamarApi(request, 'control', 'POST', `/elementos-parametricos/${id}/conceptos-por-contexto`, cuerpo);
  await concepto(k.id, { concepto_id: ids.get('EST-10010'), unidad: 'pza', toma: { acero: true, estribos: true, alambre: true }, alto_hasta_m: 4 });
  await concepto(k.id, { concepto_id: ids.get('EST-02110'), unidad: 'ml', toma: { concreto: true, cimbra: true } });
  await concepto(ce.id, { concepto_id: ids.get('EST-02310'), unidad: 'ml', toma: { acero: true, estribos: true, alambre: true, concreto: true, cimbra: true } });

  const nombre = `Muro rastreado ${sufijo}`;
  const plantilla = await crearArtefactoAutorizado<{ id: string }>(request, {
    nombre, clave: `RAS-${sufijo}`.slice(0, 40), tipo: 'confinado', material: 'tabique_rojo', ubicacion: 'interior',
    partes: [{ nombre: 'Cuerpo', desde_m: '0', hasta_m: '3', rol: 'cuerpo' }],
    elementos: [{ ref: castillo, regla: 'separacion', sep_m: '3' }, { ref: cadena, posicion: 'intermedia', z_m: '2.30' }],
  });

  // Dos hojas del mismo nivel, con un muro cada una: el clic en el muro de la segunda cambia de hoja.
  const nivelDeObra = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${base!.nivel_id}`, { tipo: 'planta', cota_piso_m: '0' });
  const hojas: string[] = [];
  const muros: string[] = [];
  for (const [i, hoja] of ['Hoja A', 'Hoja B'].entries()) {
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `${hoja} ${sufijo}`, archivo_url: `planos/rastro-${i}-${sufijo}.dwg` });
    await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/nivel`, { nivel_de_obra_id: nivelDeObra.id });
    await calibrarUnoAUno(request, plano.id);
    const t = await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, {
      version_plano: 1, fuente: 'pdf', geometria_wkt: `LINESTRING(1 ${i + 1}, ${i === 0 ? 11 : 7} ${i + 1})`, grosor_m: '0.15', alineacion: 'centro',
      muro_plantilla_id: plantilla.id, enlaces: [],
    });
    hojas.push(plano.id);
    muros.push(t.trazo_id);
  }
  return { obraId: obra.id, hojas, muros, nombre, agregarPartida };
}

test.describe('Cuantificador · rastro por artefacto', () => {
  test.setTimeout(180_000);

  test('lo que aporta cada artefacto, lo que se queda sin sumar y cómo desaparece al resolverlo', async ({ page, request }, info) => {
    const e = await prepararEscena(request);
    await page.setViewportSize({ width: 1280, height: 900 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.hojas[0]}`);
    const vistas = page.getByRole('tablist', { name: 'Vistas de los artefactos' });
    const capturar = async (vista: string) => {
      for (const ancho of [1280, 1024]) {
        await page.setViewportSize({ width: ancho, height: 900 });
        await page.screenshot({ path: info.outputPath(`${vista}-${ancho}.png`) });
      }
      await page.setViewportSize({ width: 1280, height: 900 });
    };

    // 1. Por defecto, el catálogo de siempre.
    await expect(vistas.getByRole('tab', { name: 'Catálogo' })).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByTestId('listado-de-artefactos')).toBeVisible();
    await capturar('catalogo');

    // 2. En la obra: el artefacto con sus dos muros; dentro, lo que suma y dónde.
    await vistas.getByRole('tab', { name: 'En la obra' }).click();
    const artefacto = page.getByTestId('artefacto-en-la-obra').filter({ hasText: e.nombre });
    await expect(artefacto).toContainText('2 muros');
    await expect(artefacto).toContainText('$');
    await artefacto.getByRole('button', { name: new RegExp(e.nombre) }).click();
    for (const clave of ['EST-02010', 'EST-10010', 'EST-02110']) await expect(artefacto.locator(`[data-concepto="${clave}"]`)).toBeVisible();
    await expect(artefacto.locator('[data-concepto="EST-02310"]')).toHaveCount(0);
    await capturar('en-la-obra');

    // Un clic en el muro de la otra hoja cambia de hoja y lo elige; al soltarlo, el panel sigue donde estaba.
    await artefacto.getByRole('list', { name: `Muros de ${e.nombre}` }).getByRole('button', { name: /Hoja B/ }).click();
    await expect(page.locator('.estacion__titulo').filter({ hasText: 'Objeto elegido' })).toBeVisible();
    await expect(page.getByLabel('Plano', { exact: true })).toHaveValue(e.hojas[1]!);
    // Un clic en el plano vacío suelta el muro.
    const lienzo = await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
    await page.mouse.click(lienzo.x + lienzo.width * 0.5, lienzo.y + lienzo.height * 0.8);
    await expect(artefacto.locator('[data-concepto="EST-02010"]')).toBeVisible();

    // 3. Sin sumar: la cadena de los dos muros, sin partida, con su cantidad y qué hacer.
    await vistas.getByRole('tab', { name: 'Sin sumar (2)' }).click();
    const grupo = page.locator('details[data-motivo="falta_partida"]');
    await expect(grupo).toContainText('Falta la partida');
    await expect(grupo).toContainText('Agrega el concepto al presupuesto');
    await expect(grupo.getByTestId('fila-sin-sumar')).toHaveCount(2);
    await expect(grupo.getByTestId('fila-sin-sumar').filter({ hasText: 'Hoja A' })).toContainText('10.00 ml');
    await expect(grupo.getByTestId('fila-sin-sumar').filter({ hasText: 'Hoja B' })).toContainText('6.00 ml');
    await capturar('sin-sumar');

    // Se agrega la partida: al volver a pedirlo, todo suma.
    await e.agregarPartida('EST-02310');
    await llamarApi(request, 'control', 'POST', `/obras/${e.obraId}/tomas/sincronizar`);
    await page.reload();
    await vistas.getByRole('tab', { name: /^Sin sumar/ }).click();
    await expect(page.getByText('Todo lo trazado está sumando.')).toBeVisible();
    await expect(vistas.getByRole('tab', { name: 'Sin sumar (0)' })).toBeVisible();
  });
});
