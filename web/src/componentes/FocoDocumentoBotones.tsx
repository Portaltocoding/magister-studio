import { t } from '../i18n/i18n.ts'
import { usarIdioma } from '../i18n/usarIdioma.ts'
import { botonesFoco, type DocumentoFoco } from './focoDocumento.ts'

// «Abrir en modo foco»: el chat entendió que querías estudiar lo adjuntado con el tutor (ADR-0024). Un botón por documento,
// el último adjuntado primero; abre el texto tal cual en el modo foco, sin plan.
export default function FocoDocumentoBotones({ documentos }: { documentos: DocumentoFoco[] }) {
  usarIdioma()
  if (!documentos.length) return null
  const botones = botonesFoco(documentos)
  return (
    <div className="doc-chat doc-foco">
      <div className="doc-botones">
        {botones.map((b) => (
          <a key={b.version_id} className="boton boton-principal" href={b.href} aria-label={t('foco.doc.abrirAria', { titulo: b.titulo })}>
            {botones.length > 1 ? `${t('foco.doc.abrir')} · ${b.titulo}` : t('foco.doc.abrir')}
          </a>
        ))}
      </div>
    </div>
  )
}
