import { type APIRequestContext } from '@playwright/test';

import { crearArtefactoAutorizado, entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * D-662 · niveles por altura de piso a techo. Un nivel es una losa con su altura; la planta conserva sus hojas y sus cotas. Aquí se recorre lo que hace Control de obra en pantalla:
 * dar de alta dos niveles de una misma planta, cambiar la altura de uno (que NO mueve nada medido: avisa cuántos muros siguen con la de antes) y actualizar esos muros desde su vista
 * previa (menos el que trae su alto a mano). Costos lo ve sin poder cambiarlo. Se comprueba lo que guarda el servidor, no los pixeles.
 *
 * Rango de castillos 36.0 (ver `infraestructura.ts`): el spec no crea castillos; sus muros van sin plantilla.
 */

interface Nivel {
  id: string | null;
  numero: number;
  nombre: string;
  altura_m: string | null;
  planta_id: string;
}
interface Niveles {
  niveles: Nivel[];
  catalogo: { id: string; clave: string }[];
}

async function asegurarConcepto(request: APIRequestContext, clave: string, unidad: string): Promise<string> {
  const buscar = async () => (await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/conceptos')).find((c) => c.clave === clave)?.id;
  const existente = await buscar();
  if (existente) return existente;
  const unidades = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/unidades');
  try {
    return (await llamarApi<{ id: string }>(request, 'control', 'POST', '/conceptos', { tipo: 'concepto', clave, descripcion: `Concepto ${clave} del catálogo`, unidad_id: unidades.find((u) => u.clave === unidad)!.id })).id;
  } catch {
    return (await buscar())!; // otra corrida lo creó a la vez
  }
}

test.describe('Cuantificador · niveles de piso a techo', () => {
  test.setTimeout(150_000);

  test('alta de niveles, cambio de altura con aviso y actualización de los muros del nivel', async ({ page, request, browser }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const clusters = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/clusters');
    const prototipos = await llamarApi<{ id: string; clave: string }[]>(request, 'control', 'GET', '/prototipos');
    const usuarios = await llamarApi<{ id: string; nombre: string }[]>(request, 'control', 'GET', '/usuarios');
    const obra = await llamarApi<{ id: string }>(request, 'control', 'POST', '/obras', {
      residente_id: usuarios.find((u) => u.nombre === 'Rosa Residente')!.id,
      cluster_id: clusters.find((c) => c.clave === 'CLU-E2E')!.id,
      prototipo_id: prototipos.find((p) => p.clave === 'CAS-E2E')!.id,
      clave: `NPT-${sufijo}`,
    });
    // El presupuesto mínimo de la obra: la mampostería EST-02010 como partida del nivel de planta baja, con su actividad (ahí se escribe lo que mide el muro).
    const mamposteria = await asegurarConcepto(request, 'EST-02010', 'm2');
    await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/propio`);
    const arbol = await llamarApi<{ nodos: { id: string; tipo: string }[] }>(request, 'control', 'GET', `/obras/${obra.id}/arbol`);
    const nodoNivel = arbol.nodos.find((n) => n.tipo === 'nivel')!;
    const etapa = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, { tipo: 'etapa', parent_id: nodoNivel.id, nombre: 'Muros' });
    await llamarApi(request, 'control', 'POST', `/obras/${obra.id}/arbol/nodos`, { tipo: 'concepto', parent_id: etapa.id, concepto_id: mamposteria });
    const [base] = await llamarApi<{ nivel_id: string; etapa_id: string }[]>(request, 'control', 'GET', `/obras/${obra.id}/actividades`);
    await llamarApi(request, 'residente', 'POST', '/actividades', {
      obra_id: obra.id, descripcion: 'Partida EST-02010', orden_cambio: `OC-${sufijo}`, cant_base: '1', precio_unitario: '10', precio_destajo: '5', concepto_id: mamposteria, nivel_id: base!.nivel_id, etapa_id: base!.etapa_id,
    });
    const hoja = await llamarApi<{ id: string }>(request, 'control', 'POST', `/obras/${obra.id}/planos`, { nombre: `Planta baja ${sufijo}`, archivo_url: 'planos/pb.pdf' });
    const lista = () => llamarApi<Niveles>(request, 'control', 'GET', `/obras/${obra.id}/niveles-de-piso-a-techo`);
    const pbCatalogo = (await lista()).catalogo.find((c) => c.clave === 'PB')!;
    const pb = await llamarApi<{ id: string }>(request, 'control', 'PUT', `/obras/${obra.id}/niveles/${pbCatalogo.id}`, {
      tipo: 'planta',
      cota_piso_m: '0',
      altura_entrepiso_m: '3.25',
      espesor_losa_m: '0.25',
    });
    await llamarApi(request, 'control', 'PUT', `/planos/${hoja.id}/nivel`, { nivel_de_obra_id: pb.id });

    await entrarComo(page, 'control');
    await page.goto(`/cuantificador?obra=${obra.id}&plano=${hoja.id}`);
    const barra = page.getByTestId('barra-de-niveles');

    // --- 1. «+ Nivel»: dos niveles de la misma planta; el número sale solo, de abajo hacia arriba ------------------------------
    for (const [nombre, altura] of [['Entrepiso bajo', '3.00'], ['Entrepiso alto', '4.20']] as const) {
      await barra.getByRole('button', { name: '+ Nivel' }).click();
      const alta = page.getByRole('dialog', { name: 'Agregar un nivel' });
      await alta.getByLabel('Planta', { exact: true }).selectOption(pb.id);
      await alta.getByLabel('Piso a techo (m)').fill(altura);
      await alta.getByLabel('Nombre (opcional)').fill(nombre);
      await alta.getByRole('button', { name: 'Agregar nivel' }).click();
      await expect(alta).toHaveCount(0);
    }
    const dadosDeAlta = (await lista()).niveles.filter((n) => n.id !== null && n.planta_id === pb.id);
    expect(dadosDeAlta.map((n) => [n.numero, n.nombre, Number(n.altura_m)])).toEqual([
      [1, 'Entrepiso bajo', 3],
      [2, 'Entrepiso alto', 4.2],
    ]);
    const alto = dadosDeAlta.find((n) => n.nombre === 'Entrepiso alto')!;
    await expect(barra.getByRole('button', { name: /^2 / })).toBeVisible();

    // Dos muros de 10 m en el nivel alto con una plantilla de muro (el servidor guarda la altura con que se midieron, 4.20), uno de ellos con el alto puesto a mano.
    const plantilla = await crearArtefactoAutorizado<{ id: string }>(request, {
      nombre: `Muro del nivel ${sufijo}`,
      tipo: 'confinado',
      material: 'tabique_rojo',
      ubicacion: 'interior',
      partes: [{ nombre: 'Cuerpo', desde_m: '0', hasta_m: '3', rol: 'cuerpo' }],
      elementos: [],
    });
    const trazar = async (wkt: string) =>
      llamarApi<{ trazo_id: string }>(request, 'control', 'POST', `/planos/${hoja.id}/trazos`, {
        version_plano: 1,
        fuente: 'pdf',
        geometria_wkt: wkt,
        grosor_m: '0.15',
        alineacion: 'centro',
        muro_plantilla_id: plantilla.id,
        muro_nivel_id: base!.nivel_id,
        nivel_piso_techo_id: alto.id,
        enlaces: [],
      });
    const libre = await trazar('LINESTRING(0 0, 10 0)');
    const aMano = await trazar('LINESTRING(0 5, 10 5)');
    // Como lo hace la web al guardar el muro: lo clasifica y le elige la plantilla (ahí queda guardada la altura con que se midió).
    for (const t of [libre, aMano]) {
      await llamarApi(request, 'control', 'PUT', `/trazos/${t.trazo_id}/muro/clasificacion`, { tipo: 'confinado' });
      await llamarApi(request, 'control', 'PUT', `/trazos/${t.trazo_id}/muro/plantilla`, { plantilla_id: plantilla.id, nivel_id: base!.nivel_id });
    }
    await llamarApi(request, 'control', 'PUT', `/trazos/${aMano.trazo_id}/muro`, { altura_m: '2.50', caras: 2 });
    const altoDe = async (id: string) => Number((await llamarApi<{ altura_efectiva_m: string }>(request, 'control', 'GET', `/trazos/${id}/muro`)).altura_efectiva_m);
    expect(await altoDe(libre.trazo_id)).toBe(4.2);
    expect(await altoDe(aMano.trazo_id)).toBe(2.5);

    // --- 2. Cambiar la altura del nivel avisa y no toca nada medido ------------------------------------------------------------
    await barra.getByRole('button', { name: /^2 / }).click();
    const datos = page.getByTestId('datos-del-nivel');
    const campo = datos.getByRole('textbox', { name: 'Piso a techo del nivel 2' });
    await expect(campo).toHaveValue('4.20');
    await campo.fill('3.3');
    await campo.press('Enter');
    await expect(datos.getByTestId('muros-con-la-altura-de-antes')).toContainText(/muro de este nivel sigue en 4.20/);
    expect(await altoDe(libre.trazo_id)).toBe(4.2);

    // --- 3. La vista previa dice cuáles cambian y de cuánto; los de alto a mano no se tocan -------------------------------------
    await datos.getByRole('button', { name: 'Ver y actualizar' }).click();
    const previa = page.getByRole('dialog', { name: 'Muros del nivel 2' });
    await expect(previa).toContainText('42.0 m²');
    await expect(previa).toContainText('33.0 m²');
    await expect(previa).toContainText('alto a mano');
    await previa.getByRole('button', { name: /^Actualizar 1 muro/ }).click();
    await expect(previa).toHaveCount(0);
    await expect.poll(() => altoDe(libre.trazo_id)).toBe(3.3);
    expect(await altoDe(aMano.trazo_id)).toBe(2.5);

    // --- 4. Costos lo ve y no lo cambia ------------------------------------------------------------------------------------------
    const contexto = await browser.newContext();
    const costos = await contexto.newPage();
    await entrarComo(costos, 'costos');
    await costos.goto(`/cuantificador?obra=${obra.id}&plano=${hoja.id}`);
    await costos.getByTestId('barra-de-niveles').getByRole('button', { name: /^2 / }).click();
    await expect(costos.getByRole('textbox', { name: 'Piso a techo del nivel 2' })).toBeDisabled();
    await expect(costos.getByTestId('barra-de-niveles').getByRole('button', { name: '+ Nivel' })).toHaveCount(0);
    await contexto.close();
  });
});
