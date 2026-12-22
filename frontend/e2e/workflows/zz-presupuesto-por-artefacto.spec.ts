import type { APIRequestContext } from '@playwright/test';

import { altoPropio, cajaEstable, entrarComo, expect, llamarApi, medidasPropias, test } from '../infraestructura';

/**
 * Presupuesto como catálogo guía, fase P3: la manera 4 «por artefacto» y el catálogo de artefactos.
 *  1. El panel derecho de Presupuesto es el catálogo de artefactos: clave · descripción · unidad · familia. Uno sin clave lo dice (no se inventa).
 *  2. Elegir un artefacto lo deja listo para trazar: identifica el NIVEL de la hoja y los CONCEPTOS que cuantifica (con su partida en el presupuesto),
 *     y el rótulo «Trazando con» de la paleta Construir lleva su clave y el nivel.
 *  3. Se traza en el plano y el presupuesto refleja el cambio de cantidades (los conceptos que el artefacto anunció), sin tocar `cant_base` (D-659).
 *  4. La clave la captura quien crea el artefacto y es única por organización; cambiarla (la clave definitiva de Control de obra) no crea versión ni quita
 *     la validación.
 *
 * Rango de alto de castillo reservado: 32.0 (`altoPropio(32)`).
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

interface Escena {
  readonly obraId: string;
  readonly planoId: string;
  readonly nivelDescripcion: string;
  readonly actividadDe: Record<string, string>;
  readonly plantillaId: string;
  readonly clave: string;
  readonly nombre: string;
  readonly castillo: string;
  readonly cadena: string;
}

async function prepararEscena(request: APIRequestContext): Promise<Escena> {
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
    clave: `PPA-${sufijo}`.slice(0, 20),
  });
  // El árbol propio de la obra: cada concepto entra como partida del nivel de planta baja.
  await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
  const arbol = await llamarApi<{ nodos: { id: string; tipo: string; nombre: string }[] }>(request, 'control', 'GET', `/obras/${obra.id}/arbol`);
  const nivelPB = arbol.nodos.find((n) => n.tipo === 'nivel')!;
  const etapa = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, { tipo: 'etapa', parent_id: nivelPB.id, nombre: 'Muro por artefacto' });
  for (const [clave] of CONCEPTOS) {
    await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, { tipo: 'concepto', parent_id: etapa.id, concepto_id: ids.get(clave) });
  }
  const [base] = await llamarApi<{ id: string; nivel_id: string; etapa_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
  const actividadDe: Record<string, string> = {};
  for (const [clave] of CONCEPTOS) {
    const extra = await llamarApi<{ id: string }>(request, 'residente', 'POST', '/actividades', {
      obra_id: obra.id, descripcion: `Partida ${clave}`, orden_cambio: `OC-${sufijo}`, cant_base: '1', precio_unitario: '10', precio_destajo: '5',
      concepto_id: ids.get(clave), nivel_id: base!.nivel_id, etapa_id: base!.etapa_id,
    });
    actividadDe[clave] = extra.id;
  }

  // Los elementos de ESTA corrida (la base de los E2E es compartida): un castillo con alto propio y una cadena con ancho propio.
  // El catálogo no admite dos elementos idénticos y la base es compartida: las medidas de la cadena son únicas por corrida.
  const { a: ancho, b: extraAlto } = medidasPropias();
  const castillo = `KA${sufijo}`.slice(0, 20);
  const cadena = `CA${sufijo}`.slice(0, 20);
  const el = (cuerpo: Record<string, unknown>) => llamarApi<{ id: string }>(request, 'control', 'POST', '/elementos-parametricos', cuerpo);
  const k = await el({ clave: castillo, nombre: `Castillo ${castillo}`, tipo: 'castillo', parametros: { largo: 0.15, ancho: 0.15, alto: Number(altoPropio(32).toFixed(6)) } });
  const ce = await el({ clave: cadena, nombre: `Cadena ${cadena}`, tipo: 'lineal', categoria: 'cadenas', subcategoria: 'intermedia', parametros: { ancho, alto: 0.2 + extraAlto } });
  const concepto = (id: string, cuerpo: Record<string, unknown>) => llamarApi(request, 'control', 'POST', `/elementos-parametricos/${id}/conceptos-por-contexto`, cuerpo);
  const completo = { acero: true, estribos: true, alambre: true, concreto: true, cimbra: true };
  await concepto(k.id, { concepto_id: ids.get('EST-10010'), unidad: 'pza', toma: { acero: true, estribos: true, alambre: true }, alto_hasta_m: 4 });
  await concepto(k.id, { concepto_id: ids.get('EST-02110'), unidad: 'ml', toma: { concreto: true, cimbra: true } });
  await concepto(ce.id, { concepto_id: ids.get('EST-02310'), unidad: 'ml', toma: completo });

  const clave = `MURO-${sufijo}`.slice(0, 40);
  const nombre = `Muro por artefacto ${sufijo}`;
  const plantilla = await llamarApi<{ id: string }>(request, 'control', 'POST', '/muro-plantillas', {
    nombre, clave, tipo: 'confinado', material: 'tabique_rojo', ubicacion: 'interior',
    partes: [{ nombre: 'Cuerpo', desde_m: '0', hasta_m: '3', rol: 'cuerpo' }],
    elementos: [{ ref: castillo, regla: 'separacion', sep_m: '3' }, { ref: cadena, posicion: 'intermedia', z_m: '2.30' }],
  });
  // D-661: solo se traza con un artefacto autorizado (validado y con clave): Control de obra lo valida.
  await llamarApi(request, 'control', 'POST', `/muro-plantillas/${plantilla.id}/validar`, { aceptar_alertas: true });

  // La hoja de plano pertenece al nivel de planta baja de la obra: ese nivel es el que identifica el artefacto.
  const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `Por artefacto ${sufijo}`, archivo_url: `planos/por-artefacto-${sufijo}.dwg` });
  const nivelDeObra = await llamarApi<{ id: string; descripcion: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${base!.nivel_id}`, { tipo: 'planta', cota_piso_m: '0' });
  await llamarApi(request, 'control', 'PUT', `/planos/${plano.id}/nivel`, { nivel_de_obra_id: nivelDeObra.id });
  const niveles = await llamarApi<{ niveles: { id: string; descripcion: string }[] }>(request, 'control', 'GET', `/obras/${obra.id}/niveles`);
  const descripcion = niveles.niveles.find((x) => x.id === nivelDeObra.id)!.descripcion;
  return { obraId: obra.id, planoId: plano.id, nivelDescripcion: descripcion, actividadDe, plantillaId: plantilla.id, clave, nombre, castillo, cadena };
}

test.describe('Cuantificador · presupuesto por artefacto (manera 4)', () => {
  test.setTimeout(180_000);

  test('el catálogo lista clave, unidad y familia; elegir el artefacto identifica nivel y conceptos; trazar cambia el presupuesto', async ({ page, request }) => {
    const e = await prepararEscena(request);
    const sinClave = `Muro sin clave ${e.clave}`;
    await llamarApi(request, 'control', 'POST', '/muro-plantillas', { nombre: sinClave, tipo: 'tabique', material: 'tabique_rojo', ubicacion: 'interior' });
    const baseDe = async (clave: string) =>
      Number((await llamarApi<{ id: string; cant_base: string }[]>(request, 'control', 'GET', `/obras/${e.obraId}/actividades`)).find((a) => a.id === e.actividadDe[clave])!.cant_base);
    const medido = async (clave: string) => {
      const estado = await llamarApi<{ nodo_id: string; cantidad_medida: string | null }[]>(request, 'control', 'GET', `/obras/${e.obraId}/cuantificacion`);
      return Number(estado.find((n) => n.nodo_id === e.actividadDe[clave])?.cantidad_medida ?? 0);
    };
    const baseAntes = Object.fromEntries(await Promise.all(CONCEPTOS.map(async ([c]) => [c, await baseDe(c)] as const)));

    await page.setViewportSize({ width: 1280, height: 900 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);

    // 1. El catálogo de artefactos: clave, descripción, unidad y familia.
    const listado = page.getByTestId('listado-de-artefactos');
    await expect(listado).toBeVisible();
    for (const columna of ['Clave', 'Descripción', 'Unidad', 'Familia']) await expect(listado.getByRole('columnheader', { name: columna })).toBeVisible();
    const fila = listado.locator(`tr[data-clave="${e.clave}"]`);
    await expect(fila).toContainText(e.nombre);
    await expect(fila).toContainText('m²');
    await expect(fila).toContainText('Muros');
    // Un artefacto aún sin clave lo dice: la clave no se inventa.
    await expect(listado.getByRole('row').filter({ hasText: sinClave })).toContainText('Sin clave');

    // 2. Elegir el artefacto: queda listo para trazar, identifica el nivel de la hoja y los conceptos que cuantifica.
    await listado.getByRole('button', { name: new RegExp(`Trazar con el artefacto ${e.nombre}`) }).click();
    const alcance = page.getByTestId('alcance-del-artefacto');
    await expect(alcance).toBeVisible();
    await expect(page.getByTestId('nivel-del-artefacto')).toContainText(e.nivelDescripcion);
    for (const [clave] of CONCEPTOS) {
      await expect(alcance.locator(`[data-concepto="${clave}"]`)).toHaveAttribute('data-estado', 'cuenta');
    }
    await expect(alcance.locator('[data-concepto="EST-02010"]')).toContainText(/m2|m²/); // la unidad del catálogo de conceptos
    const rotulo = page.getByTestId('rotulo-de-artefacto');
    await expect(rotulo).toContainText(`Trazando con: ${e.clave} · ${e.nombre} · v1 · validada · ${e.nivelDescripcion}`);
    await expect(rotulo).toHaveAttribute('data-con-plantilla', 'si');
    // A 1024 px el panel de opciones sigue sin tapar el rótulo (P1).
    await page.setViewportSize({ width: 1024, height: 900 });
    const r = (await rotulo.boundingBox())!;
    expect(r.x + r.width).toBeLessThanOrEqual(1024);
    await page.setViewportSize({ width: 1280, height: 900 });

    // 3. Se traza directo en el plano (la herramienta ya quedó armada con el artefacto) y el presupuesto refleja el cambio de cantidades.
    for (const [clave] of CONCEPTOS) expect(await medido(clave)).toBe(0);
    const c = await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
    await page.mouse.click(c.x + c.width * 0.74, c.y + c.height * 0.8);
    await page.mouse.click(c.x + c.width * 0.92, c.y + c.height * 0.8);
    await expect.poll(async () => (await llamarApi<{ features: unknown[] }>(request, 'control', 'GET', `/planos/${e.planoId}/trazos`)).features.length).toBe(1);
    const trazo = (await llamarApi<{ features: { id?: string; properties: { id?: string; trazo_id?: string } }[] }>(request, 'control', 'GET', `/planos/${e.planoId}/trazos`)).features[0]!;
    const trazoId = trazo.id ?? trazo.properties.id ?? trazo.properties.trazo_id!;
    await expect.poll(async () => medido('EST-02010')).toBeGreaterThan(0);

    // La cuenta es la del artefacto: mampostería = bruto − castillos estimados; castillos y cadena suman a sus partidas. El navegador termina de clasificar el
    // muro y de elegir su plantilla después de guardarlo: se espera a que el servidor ya la tenga.
    type Informe = {
      area_bruta_m2: string; descuento_castillos_m2: string; nivel_id: string | null;
      elementos: { ref: string; piezas_contadas: string; metros: string }[];
    };
    let informe!: Informe;
    await expect(async () => {
      informe = await llamarApi<Informe>(request, 'control', 'GET', `/trazos/${trazoId}/muro/plantilla/colocacion`);
    }).toPass();
    const porRef = new Map(informe.elementos.map((x) => [x.ref, x]));
    await expect.poll(async () => medido('EST-02010')).toBeCloseTo(Number(informe.area_bruta_m2) - Number(informe.descuento_castillos_m2), 3);
    await expect.poll(async () => medido('EST-10010')).toBeCloseTo(Number(porRef.get(e.castillo)!.piezas_contadas), 3);
    await expect.poll(async () => medido('EST-02110')).toBeCloseTo(Number(porRef.get(e.castillo)!.metros), 3);
    await expect.poll(async () => medido('EST-02310')).toBeCloseTo(Number(porRef.get(e.cadena)!.metros), 3);
    // El artefacto identificó el nivel de la hoja: el muro nació en él sin que nadie lo eligiera.
    expect(informe.nivel_id).not.toBeNull();
    // La cantidad base del proyecto nunca se falsifica (D-659).
    for (const [clave] of CONCEPTOS) expect(await baseDe(clave)).toBe(baseAntes[clave]);

    // El presupuesto de la pantalla muestra lo medido: la fila de la mampostería lo dice (y no hay que recargar a mano).
    const expandir = page.getByRole('button', { name: 'Expandir todo el árbol' });
    if (await expandir.isVisible()) await expandir.click();
    const medidaMostrada = page.getByTestId('fila-del-concepto').filter({ hasText: 'EST-02010' }).locator('.arbol__cantidad');
    await expect(medidaMostrada).toHaveAttribute('title', /^Medido /);
  });

  test('la clave del catálogo es única; cambiarla es de catálogo y no crea versión ni quita la validación', async ({ page, request }) => {
    const e = await prepararEscena(request);
    const otra = `OTRA-${e.clave}`.slice(0, 40);
    await llamarApi(request, 'control', 'POST', '/muro-plantillas', { nombre: `Otro artefacto ${e.clave}`, clave: otra, tipo: 'tabique', material: 'tabique_rojo', ubicacion: 'interior' });
    // Una clave repetida (aun en minúsculas) no se admite: la API lo dice, no la inventa otra.
    const repetida = await llamarApi<unknown>(request, 'control', 'POST', '/muro-plantillas', { nombre: `Repetido ${e.clave}`, clave: otra.toLowerCase(), tipo: 'tabique', material: 'tabique_rojo', ubicacion: 'interior' }).then(
      () => 'creada',
      (err: Error) => err.message,
    );
    expect(repetida).toContain('422');

    // Control valida la plantilla y luego le da la clave definitiva desde la pestaña Artefacto.
    await llamarApi(request, 'control', 'POST', `/muro-plantillas/${e.plantillaId}/validar`, { aceptar_alertas: true }).catch(() => undefined);
    const antes = await llamarApi<{ validacion: string; version: number }>(request, 'control', 'GET', `/muro-plantillas/${e.plantillaId}`);
    await page.setViewportSize({ width: 1280, height: 900 });
    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${e.obraId}&plano=${e.planoId}`);
    await page.getByRole('tablist', { name: 'Panel lateral' }).getByRole('tab', { name: /^Artefacto/ }).click();
    await page.getByRole('navigation', { name: 'Plantillas de muro' }).getByRole('button', { name: new RegExp(e.nombre) }).click();
    const area = page.getByRole('region', { name: 'Artefacto', exact: true });
    await expect(area.getByLabel('Clave del artefacto')).toHaveValue(e.clave);
    await expect(area.getByLabel('Unidad del artefacto')).toHaveValue('m²');
    await expect(area.getByLabel('Familia del artefacto')).toHaveValue('Muros');

    // Una clave que ya tiene otro artefacto se rechaza con su motivo.
    await area.getByLabel('Clave del artefacto').fill(otra);
    await area.getByRole('button', { name: 'Guardar cambios' }).click();
    await expect(area.getByRole('alert')).toContainText('clave');

    const definitiva = `MUR-${e.clave.slice(-6)}`;
    await area.getByLabel('Clave del artefacto').fill(definitiva);
    if (antes.validacion === 'validada') await expect(area.getByTestId('solo-catalogo')).toBeVisible();
    await area.getByRole('button', { name: 'Guardar cambios' }).click();
    await expect.poll(async () => (await llamarApi<{ clave: string }>(request, 'control', 'GET', `/muro-plantillas/${e.plantillaId}`)).clave).toBe(definitiva);
    const despues = await llamarApi<{ validacion: string; version: number; vigente: boolean }>(request, 'control', 'GET', `/muro-plantillas/${e.plantillaId}`);
    expect([despues.version, despues.validacion, despues.vigente]).toEqual([antes.version, antes.validacion, true]);
  });
});
