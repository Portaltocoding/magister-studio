// El modo foco sobre un documento cualquiera (ADR-0024): lo que el chat guarda con el mensaje («Abrir en modo foco») y la
// clave con la que se recuerda lo estudiado. Puro: sin React ni red. Probado en web/pruebas/focoDocumento.test.ts.
import { rutaFocoDocumento } from './retomar.ts'

export interface DocumentoFoco {
  version_id: number
  titulo: string
}

// Lo que acompaña a un mensaje del tutor cuando pidió estudiar lo adjuntado en modo foco.
export interface FocoDelChat {
  documentos: DocumentoFoco[]
}

// Los documentos válidos de lo guardado con el mensaje (un servidor de antes no lo trae; un dato roto no pinta botones).
export function documentosFoco(guardado: { foco?: unknown } | null | undefined): DocumentoFoco[] {
  const lista = (guardado?.foco as { documentos?: unknown } | undefined)?.documentos
  if (!Array.isArray(lista)) return []
  return lista.filter(
    (d): d is DocumentoFoco => !!d && typeof d.version_id === 'number' && d.version_id > 0 && typeof d.titulo === 'string',
  )
}

// Un botón por documento: a dónde lleva y cómo se llama el documento (el título viene del fichero: se recorta).
export function botonesFoco(docs: readonly DocumentoFoco[]): { version_id: number; titulo: string; href: string }[] {
  return docs.map((d) => ({ version_id: d.version_id, titulo: d.titulo.length > 60 ? `${d.titulo.slice(0, 57)}…` : d.titulo, href: rutaFocoDocumento(d.version_id) }))
}

// Dónde se guarda lo que llevas de un documento: el avance, las dudas y las notas. Distinta de la de los apuntes de un plan
// (un número), para que dos ids iguales no se pisen.
export const claveLocalDocumento = (versionId: number): string => `doc-${versionId}`

// Lo que se estudia en el modo foco es una lección de un plan (con sus apuntes) o un documento sin plan.
export const esDocumento = (l: { documento?: unknown }): boolean => !!l.documento
