import { type APIRequestContext } from '@playwright/test';

import { altoPropio, cajaEstable, calibrarUnoAUno, entrarComo, expect, hayRoles, llamarApi, motivoSinRoles, pulsarMarca, test } from '../infraestructura';

/**
 * Primer artefacto muro: el muro de tabique confinado (castillos + cadenas) dibujado en el plano SUMA SUS CONCEPTOS CORRECTOS al presupuesto.
 *
 * El muro del ejemplo: 10 m × 3.00 m, puerta 0.90 × 2.10 y ventana 1.20 × 1.20, K-1 cada 3.00 m (⌈10 / 3⌉ + 1 = 5 piezas), una cadena de cerramiento (CE-1) y
 * una de desplante (CD-1) a todo el largo. Números a mano contra el catálogo:
 *   · mampostería EST-02010 sobre muro NETO: 30 − 0.90 × 2.10 − 1.20 × 1.20 = 26.67 m², menos los castillos que restan (5 × 0.15 × 3.00 = 2.25) = 24.42 m²;
 *   · K-1: 5 pza de acero EST-10010 (escalón «hasta 4.00 m») y 5 × 3.00 = 15 ml de colado EST-02110;
 *   · cadenas: 10 ml de cada una (EST-02310 de cerramiento, BAP-01100 de desplante: valores propuestos por confirmar).
 *
 * El muro nace con su plantilla y SIN elegir actividad (como lo manda la web al trazar con plantilla): el artefacto enlaza EST-02010 del nivel por el EJE. El nivel se
 * fija en el muro (explícito). Lo de no contar dos veces lo mismo entre niveles lo prueba el backend (`test_primer_artefacto_muro_endtoend`): la base de los E2E solo tiene planta baja.
 *
 * Rango de alto de castillo reservado: 25.0 (`altoPropio(25.0)`). Este spec no crea castillos propios: usa K-1 de la semilla (alto estándar de 3.00 m).
 */

const ROLES_ZM = ['control', 'costos', 'residente'] as const;
const CONCEPTOS: ReadonlyArray<readonly [string, string]> = [
  ['EST-02010', 'm2'], ['EST-02011', 'm2'], ['EST-10010', 'pza'], ['EST-02110', 'ml'], ['EST-02310', 'ml'], ['BAP-01100', 'ml'],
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

test.describe('Cuantificador · primer artefacto muro (tabique confinado)', () => {
  test.skip(!hayRoles(...ROLES_ZM), motivoSinRoles(...ROLES_ZM));
  test.setTimeout(180_000);

  test('un muro dibujado con su plantilla suma la mampostería neta, los castillos K-1 y las dos cadenas, con los castillos restando', async ({ page, request }) => {
    const sufijo = Date.now().toString(36).toUpperCase() + Math.floor(Math.random() * 100);

    // --- Preparativos por la API: el catálogo, la semilla del confinado, la obra con su árbol de dos niveles y la plantilla ------------------------
    const ids = new Map<string, string>();
    for (const [clave, unidad] of CONCEPTOS) ids.set(clave, await asegurarConcepto(request, clave, unidad));
    const carga = await llamarApi<{ creados: string[]; ya_estaban: string[] }>(request, 'control', 'POST', '/semilla-de-confinado');
    expect([...carga.creados, ...carga.ya_estaban]).toEqual(expect.arrayContaining(['K-1', 'K-8', 'CE-1', 'CD-1']));

    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
      clave: `CNF-${sufijo}`.slice(0, 20),
    });
    // El árbol propio de la obra: cada concepto entra como partida del nivel de planta baja (el árbol del prototipo ya trae su nivel y su etapa).
    await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
    const arbol = await llamarApi<{ nodos: { id: string; tipo: string; nombre: string }[] }>(request, 'control', 'GET', `/obras/${obra.id}/arbol`);
    const nivelPB = arbol.nodos.find((n) => n.tipo === 'nivel')!;
    const etapa = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, { tipo: 'etapa', parent_id: nivelPB.id, nombre: 'Muro confinado' });
    for (const [clave] of CONCEPTOS) {
      if (clave === 'EST-02011') continue; // el del 3.er nivel: esta obra solo tiene planta baja
      await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, { tipo: 'concepto', parent_id: etapa.id, concepto_id: ids.get(clave) });
    }
    // Y su actividad en la obra (el residente da de alta el trabajo): ahí se escribe lo que mide cada concepto.
    const [base] = await llamarApi<{ id: string; nivel_id: string; etapa_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    const nivelId = base!.nivel_id;
    const actividadDe: Record<string, string> = {};
    for (const [clave] of CONCEPTOS) {
      if (clave === 'EST-02011') continue;
      const extra = await llamarApi<{ id: string }>(request, 'residente', 'POST', '/actividades', {
        obra_id: obra.id, descripcion: `Partida ${clave}`, orden_cambio: `OC-${sufijo}`, cant_base: '1', precio_unitario: '10', precio_destajo: '5', concepto_id: ids.get(clave), nivel_id: nivelId, etapa_id: base!.etapa_id,
      });
      actividadDe[clave] = extra.id;
    }
    const medido = async (clave: string) => {
      const estado = await llamarApi<{ nodo_id: string; cantidad_medida: string | null }[]>(request, 'control', 'GET', `/obras/${obra.id}/cuantificacion`);
      return Number(estado.find((n) => n.nodo_id === actividadDe[clave])?.cantidad_medida ?? 0);
    };

    // Los elementos de ESTA corrida (la base de los E2E es compartida y otros specs crean sus propios K-1 y CE-1: la semilla respeta lo que ya existe). El castillo
    // lleva el alto propio del rango 25.0 (firma anti-duplicados) y las cadenas, un ancho propio; cada uno se paga con los conceptos que el catálogo trae.
    const n = Math.floor(Math.random() * 900) + 100;
    const castillo = `KM${sufijo}`.slice(0, 20);
    const cerramiento = `CM${sufijo}`.slice(0, 20);
    const desplante = `DM${sufijo}`.slice(0, 20);
    const el = (cuerpo: Record<string, unknown>) => llamarApi<{ id: string }>(request, 'control', 'POST', '/elementos-parametricos', cuerpo);
    const k = await el({ clave: castillo, nombre: `Castillo ${castillo}`, tipo: 'castillo', parametros: { largo: 0.15, ancho: 0.15, alto: Number(altoPropio(25).toFixed(6)) } });
    const ce = await el({ clave: cerramiento, nombre: `Cadena ${cerramiento}`, tipo: 'lineal', categoria: 'cadenas', subcategoria: 'cerramiento', parametros: { ancho: 0.15 + n / 10000, alto: 0.2 } });
    const cd = await el({ clave: desplante, nombre: `Cadena ${desplante}`, tipo: 'lineal', categoria: 'cadenas', subcategoria: 'desplante', parametros: { ancho: 0.15 + n / 10000, alto: 0.2 } });
    const concepto = (id: string, cuerpo: Record<string, unknown>) => llamarApi(request, 'control', 'POST', `/elementos-parametricos/${id}/conceptos-por-contexto`, cuerpo);
    const completo = { acero: true, estribos: true, alambre: true, concreto: true, cimbra: true };
    await concepto(k.id, { concepto_id: ids.get('EST-10010'), unidad: 'pza', toma: { acero: true, estribos: true, alambre: true }, alto_hasta_m: 4 });
    await concepto(k.id, { concepto_id: ids.get('EST-02110'), unidad: 'ml', toma: { concreto: true, cimbra: true } });
    await concepto(ce.id, { concepto_id: ids.get('EST-02310'), unidad: 'ml', toma: completo });
    await concepto(cd.id, { concepto_id: ids.get('BAP-01100'), unidad: 'ml', toma: completo });

    const nombre = `Confinado ${sufijo}`;
    const plantilla = await llamarApi<{ id: string }>(request, 'control', 'POST', '/muro-plantillas', {
      nombre, tipo: 'confinado', material: 'tabique_rojo', ubicacion: 'interior',
      partes: [{ nombre: 'Cuerpo', desde_m: '0', hasta_m: '3', rol: 'cuerpo' }],
      elementos: [{ ref: castillo, regla: 'separacion', sep_m: '3' }, { ref: cerramiento }, { ref: desplante }],
    });
    const plano = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: 'Muro confinado', archivo_url: 'planos/muro-confinado.dwg' });
    await calibrarUnoAUno(request, plano.id);

    // --- El muro se dibuja con su plantilla y su nivel, sin elegir actividad (lo que manda la web al trazar con plantilla) --------------------------
    const muro = (
      await llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${plano.id}/trazos`, {
        version_plano: 1, fuente: 'pdf', geometria_wkt: 'LINESTRING(0 0, 10 0)', grosor_m: '0.15', alineacion: 'centro',
        muro_plantilla_id: plantilla.id, muro_nivel_id: nivelId, enlaces: [],
      })
    ).trazo_id;
    // Como lo hace la web al guardar el muro: lo clasifica (confinado) y elige la plantilla con el nivel del muro.
    await llamarApi(request, 'control', 'PUT', `/trazos/${muro}/muro/clasificacion`, { tipo: 'confinado' });
    const elegida = await llamarApi<{ mamposteria: { estado: string; concepto: string } }>(request, 'control', 'PUT', `/trazos/${muro}/muro/plantilla`, {
      plantilla_id: plantilla.id, nivel_id: nivelId,
    });
    expect(elegida.mamposteria).toMatchObject({ estado: 'ya_tenia', concepto: 'EST-02010' }); // ya la enlazó al registrar el muro: no se duplica
    for (const v of [
      { clave: 'P-01', tipo: 'puerta', ancho_m: '0.9', alto_m: '2.1', posicion_m: '2' },
      { clave: 'V-01', tipo: 'ventana', ancho_m: '1.2', alto_m: '1.2', antepecho_m: '0.9', posicion_m: '7' },
    ]) {
      await llamarApi(request, 'control', 'POST', `/trazos/${muro}/vanos`, v);
    }

    // --- Lo que suma al presupuesto: los números del ejemplo, verificados a mano --------------------------------------------------------------------
    expect(await medido('EST-02010')).toBeCloseTo(30 - 1.89 - 1.44 - 2.25, 4); // 24.42 m² de muro neto (26.67 − 5 castillos de 0.15 × 3.00)
    expect(await medido('EST-10010')).toBeCloseTo(5, 4);
    expect(await medido('EST-02110')).toBeCloseTo(15, 4);
    expect(await medido('EST-02310')).toBeCloseTo(10, 4);
    expect(await medido('BAP-01100')).toBeCloseTo(10, 4);

    // --- En la web: el panel del muro dice qué coloca la plantilla, el nivel es del muro y los castillos restan --------------------------------------
    await entrarComo(page, 'control');
    await page.setViewportSize({ width: 1400, height: 1100 });
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${plano.id}`);
    const pestanas = page.getByRole('tablist', { name: 'Panel lateral' });
    await pestanas.getByRole('tab', { name: /^Trazos/ }).click();
    const barra = page.getByRole('toolbar', { name: 'Herramientas de trazo' });
    await barra.getByRole('button', { name: 'Seleccionar', exact: true }).click();
    await cajaEstable(page, page.getByRole('img', { name: 'Plano con sus trazos' }));
    await pulsarMarca(page, page.locator('.visor__trazo').first());

    const elementos = page.getByRole('region', { name: 'Elementos de la plantilla' });
    await expect(elementos).toBeVisible();
    await expect(elementos.locator(`[data-elemento="${castillo}"]`)).toContainText('5.00 pza × 3.00 m');
    await expect(elementos.locator(`[data-elemento="${castillo}"] [data-concepto="EST-10010"]`)).toHaveAttribute('data-cuenta', 'si');
    await expect(elementos.locator(`[data-elemento="${castillo}"] [data-concepto="EST-02110"]`)).toContainText('15.00 ml');
    await expect(elementos.locator(`[data-elemento="${cerramiento}"] [data-concepto="EST-02310"]`)).toContainText('10.00 ml');
    await expect(elementos.locator(`[data-elemento="${desplante}"] [data-concepto="BAP-01100"]`)).toContainText('10.00 ml');
    await expect(elementos.getByTestId('descuento-de-castillos')).toContainText('2.25 m²');
    await expect(elementos.getByLabel('Nivel del muro')).toHaveValue(nivelId); // el nivel es del muro, no inferido de su primer enlace

    // --- Paramétrico: ningún driver nombra el concepto de las cadenas; la ranura lo propone y queda por confirmar --------------------------------------
    await pestanas.getByRole('tab', { name: /^Paramétrico/ }).click();
    const cadenas = page.getByRole('table', { name: 'Concepto propuesto de cada cadena' });
    await expect(cadenas.locator('[data-cadena="CE-1"]')).toContainText('EST-02310');
    await expect(cadenas.locator('[data-cadena="CD-1"]')).toContainText('BAP-01100');
    await expect(cadenas.locator('[data-cadena="CD-1"]')).toContainText('por confirmar');
  });
});
