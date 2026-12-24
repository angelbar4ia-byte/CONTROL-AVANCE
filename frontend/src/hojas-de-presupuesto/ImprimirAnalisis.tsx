/** El análisis de todos los precios de la hoja, para imprimirlo o mandarlo. */

import { useState } from 'react';

import type { ErrorApi } from '@/api/cliente';
import {
  analisisDeHojaApiV1HojasDePresupuestoHojaIdAnalisisGet as pedirAnalisis,
  useExplosionDeHojaApiV1HojasDePresupuestoHojaIdExplosionGet,
} from '@/api/generado/hojas-de-presupuesto/hojas-de-presupuesto';
import type { ExplosionDeHojaRespuesta, HojaRespuesta } from '@/api/generado/modelo';
import { Modal } from '@/lib/Modal';
import { PdfOExcel } from '@/lib/PdfOExcel';

const HASTA = [
  ['venta', 'El precio de venta, con el sobrecosto'],
  ['costo', 'El costo directo'],
] as const;

export function ImprimirAnalisis({ hoja, onCerrar }: { readonly hoja: HojaRespuesta; readonly onCerrar: () => void }) {
  const [hasta, setHasta] = useState<(typeof HASTA)[number][0]>('venta');
  const explosion = useExplosionDeHojaApiV1HojasDePresupuestoHojaIdExplosionGet<ExplosionDeHojaRespuesta, ErrorApi>(hoja.id);
  const sinAnalisis = explosion.data?.sin_desglose.length ?? 0;
  const ninguno = sinAnalisis === hoja.conceptos;
  return (
    <Modal titulo="Análisis de precios unitarios" onCerrar={onCerrar}>
      <div className="sheet__body col gap-12">
        <div className="text-sm">Cada precio con sus materiales, mano de obra y equipo. Al final van sus auxiliares.</div>
        <fieldset className="col gap-8" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="field__label">Llega hasta</legend>
          {HASTA.map(([clave, etiqueta]) => (
            <label key={clave} className="row gap-8 text-sm">
              <input type="radio" name="hasta" checked={hasta === clave} onChange={() => setHasta(clave)} />
              {etiqueta}
            </label>
          ))}
        </fieldset>
        {ninguno ? (
          <div className="text-sm">Ninguno de sus conceptos tiene precio con matriz: todavía no hay análisis que imprimir.</div>
        ) : (
          sinAnalisis > 0 && (
            <div className="text-sm">
              {sinAnalisis === 1 ? 'Un concepto va al final, sin análisis: le falta' : `${sinAnalisis} de ${hoja.conceptos} conceptos van al final, sin análisis: les falta`} el precio o la
              matriz.
            </div>
          )
        )}
        <div className="text-sm text-mute">Lleva tus costos. Revísalo antes de mandárselo al cliente.</div>
        <PdfOExcel impedido={ninguno} pedir={(formato) => pedirAnalisis(hoja.id, { formato, hasta })} />
      </div>
    </Modal>
  );
}
