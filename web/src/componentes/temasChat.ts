// La propuesta de temas del chat (spec 2026-12-02): «haz un tema», «mételos en X», «organiza por tema», «repártemelos en
// el calendario». Lógica pura de la tarjeta: validar lo que llega, editarlo antes de aplicar y recordar que ya se aplicó.
// El modelo (o la heurística) solo propone; aplicar es el botón, con `POST /api/temas/aplicar`.

export type AccionTemas = 'crear' | 'meter' | 'organizar' | 'calendario'

export interface DocumentoPropuesto {
  documento_id: number
  titulo: string
}

export interface TemaPropuesto {
  nombre: string
  tema_id: number | null // null: un tema nuevo, que se crea al aplicar
  documentos: DocumentoPropuesto[]
}

export interface LecturaPropuesta {
  fecha: string // AAAA-MM-DD
  hora: string | null // HH:MM
  documento_id: number
  titulo: string
  tema: string | null
}

export interface PropuestaTemas {
  accion: AccionTemas
  temas: TemaPropuesto[]
  lecturas: LecturaPropuesta[]
}

export interface ResultadoAplicar {
  temas: { id: number; nombre: string; creado: boolean; documentos: number }[]
  lecturas: number
}

const ACCIONES: readonly string[] = ['crear', 'meter', 'organizar', 'calendario']
const esObjeto = (v: unknown): v is Record<string, unknown> => !!v && typeof v === 'object' && !Array.isArray(v)
const esDoc = (d: unknown): d is DocumentoPropuesto => esObjeto(d) && typeof d.documento_id === 'number' && typeof d.titulo === 'string'

export function propuestaValida(p: unknown): p is PropuestaTemas {
  if (!esObjeto(p) || typeof p.accion !== 'string' || !ACCIONES.includes(p.accion)) return false
  if (!Array.isArray(p.temas) || !Array.isArray(p.lecturas ?? [])) return false
  const temasBien = p.temas.every(
    (t) => esObjeto(t) && typeof t.nombre === 'string' && (t.tema_id === null || typeof t.tema_id === 'number') && Array.isArray(t.documentos) && t.documentos.every(esDoc),
  )
  const lecturasBien = ((p.lecturas ?? []) as unknown[]).every(
    (l) => esObjeto(l) && typeof l.fecha === 'string' && typeof l.documento_id === 'number' && (l.hora === null || l.hora === undefined || typeof l.hora === 'string'),
  )
  return temasBien && lecturasBien && (p.temas.length > 0 || ((p.lecturas ?? []) as unknown[]).length > 0)
}

// Quitar un documento: sale de su tema y de las lecturas.
export const quitarDocumento = (p: PropuestaTemas, documentoId: number): PropuestaTemas => ({
  ...p,
  temas: p.temas.map((t) => ({ ...t, documentos: t.documentos.filter((d) => d.documento_id !== documentoId) })),
  lecturas: p.lecturas.filter((l) => l.documento_id !== documentoId),
})

// Renombrar un tema nuevo (uno que ya existe no se renombra desde aquí); sus lecturas siguen apuntando a él.
export function renombrar(p: PropuestaTemas, indice: number, nombre: string): PropuestaTemas {
  const viejo = p.temas[indice]
  if (!viejo || viejo.tema_id !== null) return p
  return {
    ...p,
    temas: p.temas.map((t, i) => (i === indice ? { ...t, nombre } : t)),
    lecturas: p.lecturas.map((l) => (l.tema === viejo.nombre ? { ...l, tema: nombre } : l)),
  }
}

export const quitarLectura = (p: PropuestaTemas, indice: number): PropuestaTemas => ({ ...p, lecturas: p.lecturas.filter((_, i) => i !== indice) })

// Lo que impide aplicar: un tema nuevo sin nombre, o nada que hacer.
export function faltaParaAplicar(p: PropuestaTemas): 'sin_nombre' | 'vacia' | null {
  if (p.temas.some((t) => t.tema_id === null && !t.nombre.trim())) return 'sin_nombre'
  const hayDocs = p.temas.some((t) => t.documentos.length > 0)
  const hayTemaNuevo = p.temas.some((t) => t.tema_id === null)
  if (!hayDocs && !hayTemaNuevo && p.lecturas.length === 0) return 'vacia'
  return null
}

// Recordar, por mensaje, que su propuesta ya se aplicó (la tarjeta enseña «Hecho» al recargar).
export const CLAVE_APLICADAS = 'magister-temas-aplicados'

export function leerAplicadas(crudo: string | null | undefined): Record<string, ResultadoAplicar> {
  try {
    const v = JSON.parse(crudo ?? '{}') as unknown
    if (!esObjeto(v)) return {}
    return Object.fromEntries(
      Object.entries(v).filter(([, r]) => esObjeto(r) && Array.isArray(r.temas) && typeof r.lecturas === 'number'),
    ) as Record<string, ResultadoAplicar>
  } catch {
    return {}
  }
}

export const anotarAplicada = (crudo: string | null | undefined, mensajeId: number, r: ResultadoAplicar): string =>
  JSON.stringify({ ...leerAplicadas(crudo), [String(mensajeId)]: r })
