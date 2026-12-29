/** Descarga un documento en PDF o en Excel. Uno largo tarda varios segundos en armarse, y mientras tanto lo dice. */

import { useMutation } from '@tanstack/react-query';

import { guardarArchivo, type ArchivoDescargado, type ErrorApi } from '@/api/cliente';
import { ErrorBanner } from './ErrorBanner';

type Formato = 'pdf' | 'xlsx';

interface Props {
  readonly pedir: (formato: Formato) => Promise<unknown>;
  readonly impedido?: boolean;
}

export function PdfOExcel({ pedir, impedido = false }: Props) {
  const bajar = useMutation<void, ErrorApi, Formato>({
    mutationFn: async (formato) => guardarArchivo((await pedir(formato)) as ArchivoDescargado),
  });
  return (
    <div className="col gap-8">
      <div className="row gap-8" style={{ alignItems: 'center', flexWrap: 'wrap' }}>
        <button type="button" className="btn btn--sm" disabled={impedido || bajar.isPending} onClick={() => bajar.mutate('pdf')}>
          Descargar PDF
        </button>
        <button type="button" className="btn btn--sm" disabled={impedido || bajar.isPending} onClick={() => bajar.mutate('xlsx')}>
          Descargar Excel
        </button>
        {bajar.isPending && (
          <span className="text-sm text-mute" role="status">
            Preparando el archivo…
          </span>
        )}
      </div>
      {bajar.error && <ErrorBanner mensaje={bajar.error.message} />}
    </div>
  );
}
