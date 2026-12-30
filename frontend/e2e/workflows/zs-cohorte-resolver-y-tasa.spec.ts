import { execFileSync } from 'node:child_process';

import { entrarComo, expect, llamarApi, test } from '../infraestructura';

/**
 * Cohorte comprobada, tasa con dispersión y resolver lo pendiente de Generación (skill
 * `erp-parametrico` §5.7, §6, §8 reglas 9, 11 y 12). Todo desde la pantalla de Ensambles, con la
 * regla que cada paso protege:
 *
 *  1. La cohorte se **declara a mano** (y se retira): nunca se deriva.
 *  2. La tasa se **mide hoy** y se muestra con su dispersión, sobre cuántos prototipos y quién
 *     entró y quién no (y por qué). Las cantidades **capturadas** no cuentan salvo que se acepten
 *     a sabiendas; publicar es un botón aparte.
 *  3. Si la cohorte cambia después, la tasa publicada se marca **Desactualizada** (no se reescribe).
 *  4. Generar **fuera de la cohorte** pide una confirmación explícita; dentro de ella no.
 *  5. Lo que Generación dejó pendiente se **decide** por tarjeta y se aplica en lote: nada se
 *     escribe al elegir, y el resumen dice qué se hizo.
 *
 * Crea sus propios prototipos y ensamble por corrida (no consume obras de la semilla). Los
 * presupuestos de los prototipos se siembran por SQL —no hay API que los arme con cantidades de
 * distinto origen—, con el `DATABASE_URL` del arnés (el mismo que usa la auth falsa).
 */

function sql(consulta: string): void {
  execFileSync('psql', [process.env.DATABASE_URL ?? '', '-v', 'ON_ERROR_STOP=1', '-q', '-c', consulta], {
    encoding: 'utf8',
  });
}

/**
 * Tres prototipos con presupuesto vigente: el costo de E2E-CIM entre el valor de su divisor
 * (E2E-PLA, 10 en los tres) da 100, 110 y 150. Los dos primeros con cantidades medida y cargada;
 * el tercero capturado a mano, que por defecto no es evidencia.
 */
function sembrarPrototipos(sufijo: string): string[] {
  const claves = [`TAS1-${sufijo}`, `TAS2-${sufijo}`, `TAS3-${sufijo}`];
  sql(`
    do $$
    declare
      v_org uuid; v_proy uuid; v_pla uuid; v_cim uuid; p uuid; pr uuid; n1 uuid; n2 uuid; i int;
      claves text[] := array['${claves.join("','")}'];
      precios numeric[] := array[100, 110, 150];
      modos text[] := array['medida', 'cargada', 'capturada'];
    begin
      select id, org_id into v_proy, v_org from proyecto order by id limit 1;
      select id into v_pla from concepto where org_id = v_org and clave = 'E2E-PLA';
      select id into v_cim from concepto where org_id = v_org and clave = 'E2E-CIM';
      for i in 1..3 loop
        insert into prototipo (org_id, proyecto_id, clave, nombre)
          values (v_org, v_proy, claves[i], claves[i]) returning id into p;
        insert into presupuesto (org_id, prototipo_id, version, vigente, monto_total)
          values (v_org, p, 1, true, 0) returning id into pr;
        insert into prototipo_nodo (org_id, prototipo_id, tipo, nombre, concepto_id, cantidad, modo_cantidad)
          values (v_org, p, 'concepto', 'Cimiento', v_cim, 10, modos[i]::modo_cantidad) returning id into n1;
        insert into prototipo_nodo (org_id, prototipo_id, tipo, nombre, concepto_id, cantidad, modo_cantidad)
          values (v_org, p, 'concepto', 'Plantilla', v_pla, 10, 'medida') returning id into n2;
        insert into partida_presupuesto
          (org_id, presupuesto_id, concepto_id, prototipo_nodo_id, cantidad, precio_unitario, importe)
          values (v_org, pr, v_cim, n1, 10, precios[i], 10 * precios[i]),
                 (v_org, pr, v_pla, n2, 10, 0, 0);
      end loop;
    end $$;`);
  return claves;
}

test.describe('Ensambles · cohorte, tasa con dispersión y resolver', () => {
  test.setTimeout(180_000);

  test('la cohorte se declara, la tasa se mide con su evidencia y lo pendiente se decide en lote', async ({
    browser,
    request,
  }) => {
    const sufijo = Date.now().toString(36).toUpperCase();
    const [p1, p2, p3] = sembrarPrototipos(sufijo);
    const clave = `CIM-${sufijo}`;
    await llamarApi(request, 'control', 'POST', '/ensambles', {
      clave,
      nombre: `Cimentación ${sufijo}`,
      renglones: [{ cantidad: '1', origen: 'manual', clave_concepto: 'E2E-CIM' }],
      divisor_concepto_clave: 'E2E-PLA',
      divisor_nombre: 'Plantilla (m²)',
    });

    const control = await (await browser.newContext()).newPage();
    await entrarComo(control, 'control');
    await control.goto('/config/ensambles');
    await control.getByRole('button', { name: `Abrir ${clave}` }).click();
    const panel = control.getByRole('dialog', { name: clave });
    await expect(panel).toBeVisible();

    // --- 1. La cohorte se declara a mano --------------------------------------------------------
    const cohorte = panel.locator('section', { has: control.getByRole('heading', { name: 'Cohorte declarada' }) });
    await expect(cohorte).toContainText('Sin cohorte declarada.');
    for (const prototipo of [p1, p2, p3]) {
      await cohorte.getByLabel('Declarar un prototipo').selectOption({ label: `${prototipo} · ${prototipo}` });
      await cohorte.getByRole('button', { name: 'Declarar', exact: true }).click();
      await expect(cohorte.locator('.badge', { hasText: prototipo })).toBeVisible();
    }

    // Se retira y se vuelve a declarar: es una decisión reversible.
    await cohorte.getByRole('button', { name: `Quitar ${p3} de la cohorte` }).click();
    await expect(cohorte.locator('.badge', { hasText: p3 })).toHaveCount(0);
    await cohorte.getByLabel('Declarar un prototipo').selectOption({ label: `${p3} · ${p3}` });
    await cohorte.getByRole('button', { name: 'Declarar', exact: true }).click();
    await expect(cohorte.locator('.badge', { hasText: p3 })).toBeVisible();

    // --- 2. La tasa se mide hoy, con su evidencia ------------------------------------------------
    await panel.getByRole('button', { name: 'Calcular tasa' }).click();
    const tasa = control.getByRole('dialog', { name: `Tasa · ${clave}` });
    const propuesta = tasa.getByTestId('propuesta-tasa');
    // Por defecto cuentan medida y cargada: entran los dos primeros; el capturado queda fuera, dicho.
    await expect(propuesta).toContainText('$105.00');
    await expect(propuesta).toContainText('4.76');
    await expect(propuesta).toContainText('Sobre 2 prototipos');
    await expect(propuesta.getByRole('region', { name: 'Prototipos que entraron' })).toContainText(p1);
    await expect(propuesta.getByRole('region', { name: 'Prototipos que entraron' })).toContainText(p2);
    const fuera = propuesta.getByRole('region', { name: 'Prototipos que no entraron' });
    await expect(fuera).toContainText(p3);
    await expect(fuera).toContainText('Cantidades sin evidencia');
    // Proponer no publicó nada.
    await expect(control.getByRole('dialog', { name: clave }).getByText('Sin tasa publicada')).toBeVisible();

    // Aceptar las capturadas es una decisión a sabiendas: entra el tercero y la dispersión sube.
    await tasa.getByLabel('Capturada').check();
    await expect(propuesta).toContainText('Sobre 3 prototipos');
    await expect(propuesta).toContainText(/18[.,]\d/);
    await expect(propuesta.getByRole('region', { name: 'Prototipos que no entraron' })).toHaveCount(0);
    await tasa.getByLabel('Capturada').uncheck();
    await expect(propuesta).toContainText('Sobre 2 prototipos');

    // Publicar es un botón aparte.
    await tasa.getByRole('button', { name: 'Publicar tasa' }).click();
    await expect(tasa.getByTestId('tasa-publicada')).toContainText('Tasa publicada');
    await tasa.getByRole('button', { name: 'Cerrar' }).last().click();

    // El panel muestra la tasa con su dispersión y su evidencia; no está desactualizada.
    await expect(panel).toContainText('$105.00');
    await expect(panel).toContainText(`Sobre 2 prototipos (${p1}, ${p2})`);
    await expect(panel.getByText('Desactualizada')).toHaveCount(0);

    // --- 3. Cambia la cohorte: la tasa publicada se marca, no se reescribe ------------------------
    await cohorte.getByRole('button', { name: `Quitar ${p2} de la cohorte` }).click();
    await expect(panel.getByText('Desactualizada')).toBeVisible();
    await expect(panel).toContainText('$105.00');
    await cohorte.getByLabel('Declarar un prototipo').selectOption({ label: `${p2} · ${p2}` });
    await cohorte.getByRole('button', { name: 'Declarar', exact: true }).click();
    await expect(panel.getByText('Desactualizada')).toHaveCount(0);

    // --- 4. Generar: dentro de la cohorte no pide nada; fuera, una confirmación -------------------
    await cohorte.getByRole('button', { name: `Quitar ${p3} de la cohorte` }).click();
    await expect(cohorte.locator('.badge', { hasText: p3 })).toHaveCount(0);

    await panel.getByRole('button', { name: 'Generar instancia' }).click();
    const generar = control.getByRole('dialog', { name: `Generar · ${clave}` });
    await generar.getByLabel('Prototipo').selectOption({ label: `${p1} · ${p1}` });
    await expect(generar.getByTestId('aviso-fuera-de-cohorte')).toHaveCount(0);
    await generar.getByLabel('Nombre de la instancia').fill('Cimiento 1');
    await expect(generar.getByRole('button', { name: 'Generar', exact: true })).toBeEnabled();
    await generar.getByRole('button', { name: 'Generar', exact: true }).click();
    await expect(generar.getByTestId('reporte-generacion')).toContainText('Nuevos');
    await generar.getByRole('button', { name: 'Cerrar' }).last().click();

    await panel.getByRole('button', { name: 'Generar instancia' }).click();
    const fueraDeCohorte = control.getByRole('dialog', { name: `Generar · ${clave}` });
    await fueraDeCohorte.getByLabel('Prototipo').selectOption({ label: `${p3} · ${p3} (fuera de la cohorte)` });
    await fueraDeCohorte.getByLabel('Nombre de la instancia').fill('Cimiento 3');
    await expect(fueraDeCohorte.getByTestId('aviso-fuera-de-cohorte')).toBeVisible();
    // Sin confirmar no se puede generar: la extrapolación es una decisión, no un descuido.
    await expect(fueraDeCohorte.getByRole('button', { name: 'Generar', exact: true })).toBeDisabled();
    await fueraDeCohorte
      .getByLabel('Confirmo que es una extrapolación: este prototipo no está en la cohorte')
      .check();
    await fueraDeCohorte.getByRole('button', { name: 'Generar', exact: true }).click();
    await expect(fueraDeCohorte.getByText('Fuera de la cohorte').first()).toBeVisible();
    await fueraDeCohorte.getByRole('button', { name: 'Cerrar' }).last().click();
    // La instancia lo recuerda en el panel.
    await expect(panel.getByRole('row', { name: /Cimiento 3/ })).toContainText('fuera de la cohorte');
    await expect(panel.getByRole('row', { name: /Cimiento 1/ })).not.toContainText('fuera de la cohorte');

    // --- 5. Lo que Generación dejó pendiente se decide, y se aplica en lote -----------------------
    // Alguien edita a mano la partida generada (de 1 a 9): regenerar la reporta y no la pisa.
    sql(`
      update partida_presupuesto set cantidad = 9, importe = 9 * precio_unitario
       where prototipo_nodo_id in (
         select n.id from prototipo_nodo n
          where n.nombre = 'Cimiento 1' and n.prototipo_id = (select id from prototipo where clave = '${p1}'))
          or prototipo_nodo_id in (
         select c.id from prototipo_nodo c join prototipo_nodo i on i.id = c.parent_id
          where i.nombre = 'Cimiento 1' and i.prototipo_id = (select id from prototipo where clave = '${p1}'));`);
    await panel.getByRole('button', { name: 'Regenerar Cimiento 1' }).click();
    const regenerar = control.getByRole('dialog', { name: `Regenerar · ${clave}` });
    await regenerar.getByRole('button', { name: 'Regenerar', exact: true }).click();
    const reporte = regenerar.getByTestId('reporte-generacion');
    const tarjeta = reporte.locator('.card[data-estado="desvinculado"]');
    await expect(tarjeta).toContainText('E2E-CIM');
    await expect(tarjeta).toContainText('Editado a mano');

    // Elegir no escribe nada: el botón sigue apagado hasta que haya una decisión de verdad.
    const aplicar = regenerar.getByRole('button', { name: 'Aplicar decisiones' });
    await expect(aplicar).toBeDisabled();
    await tarjeta.getByLabel('Conservar como está').check();
    await expect(aplicar).toBeDisabled();
    await tarjeta.getByLabel('Usar lo que pide el ensamble').check();
    await expect(aplicar).toBeEnabled();
    await aplicar.click();

    const resumen = regenerar.getByTestId('resumen-resolucion');
    await expect(resumen).toContainText('E2E-CIM');
    await expect(resumen).toContainText('la partida quedó como pide la receta');
    await expect(resumen).toContainText('No queda nada por decidir.');
  });
});
