import { urlOriginal } from '../api.ts'
import { t } from '../i18n/i18n.ts'
import { rutaFocoDocumento } from './retomar.ts'

// Los dos botones de un documento (ADR-0026), en Temas y en las lecturas del calendario: «Estudiar» lo abre en modo foco
// (solo si ya está leído) y «Ver original» enseña el fichero tal cual en otra pestaña. Sin versión no sale nada.
export default function AbrirDocumento({ versionId, leible, titulo }: { versionId: number | null; leible: boolean; titulo: string }) {
  if (versionId == null) return null
  return (
    <span className="abrir-documento">
      {leible ? (
        <a className="boton-mini" href={rutaFocoDocumento(versionId)} aria-label={t('doc.abrir.estudiarAria', { titulo })}>
          {t('doc.abrir.estudiar')}
        </a>
      ) : (
        <span className="nota-linea">{t('doc.abrir.leyendose')}</span>
      )}
      <a className="boton-mini" href={urlOriginal(versionId)} target="_blank" rel="noopener" aria-label={t('doc.abrir.originalAria', { titulo })}>
        {t('doc.abrir.original')}
      </a>
    </span>
  )
}
