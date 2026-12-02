// La lógica pura de los documentos que el chat prepara a petición (PDF de apuntes, fichas, diapositivas) y del borrador
// de proyecto: qué botones salen, en qué paso va, cuándo volver a preguntar, qué documento cuelga de qué mensaje. Sin
// React ni red: el tiempo y el estado entran como argumento. Probada en web/pruebas/documentosChat.test.ts.

export type TipoDocumento = 'apuntes' | 'fichas' | 'diapositivas' | 'video'
export type EstadoDocumento = 'pendiente' | 'listo' | 'fallido'
// «json» es el guion gráfico de un vídeo: no se descarga, lo lee el reproductor (ADR-0023).
export type NombreFichero = 'pdf' | 'html' | 'md' | 'json'

export interface ProgresoDocumento {
  nodo: string | null
  paso: number
  total: number
  cola?: { por_delante: number; en_marcha: number; a_la_vez: number } | null
}

export interface DocumentoChat {
  id: number
  conversacion_id: number
  mensaje_id: number | null
  tipo: TipoDocumento
  titulo: string
  estado: EstadoDocumento
  trabajo_id: number | null
  error: string | null
  creado_en: string | null
  ficheros: string[]
  progreso?: ProgresoDocumento
  // Solo en la lista de Mis notas: el título de la conversación de la que sale.
  origen?: string | null
}

export const TIPOS: TipoDocumento[] = ['apuntes', 'fichas', 'diapositivas', 'video']

// Los nodos que el trabajo anuncia mientras avanza (servidor: trabajos/documento_chat.py y material/documento_chat.py).
const FASES = ['contexto', 'escribir', 'pintar'] as const
export type FaseDocumento = (typeof FASES)[number]
export const faseDe = (nodo: string | null | undefined): FaseDocumento | null => (FASES as readonly string[]).includes(nodo ?? '') ? (nodo as FaseDocumento) : null

// Un documento pendiente se sigue preguntando; uno listo o fallido ya no cambia.
export const hayQueSeguir = (d: Pick<DocumentoChat, 'estado'>): boolean => d.estado === 'pendiente'

// Cuánto esperar antes de volver a preguntar: poco al principio (se ve avanzar) y más después, sin pasar de 6 s.
export const pausaSiguiente = (intento: number): number => Math.min(6000, 1500 + Math.max(0, intento) * 500)

// La fracción hecha (0 a 1) o null si aún no se sabe (en cola, o sin total).
export function fraccion(p: ProgresoDocumento | null | undefined): number | null {
  if (!p || !p.total || p.total <= 0) return null
  return Math.max(0, Math.min(1, p.paso / p.total))
}

// «En cola: N por delante» solo si de verdad hay alguien delante; null si no.
export const porDelante = (p: ProgresoDocumento | null | undefined): number | null => {
  const n = p?.cola?.por_delante
  return n && n > 0 ? n : null
}

export const urlFichero = (id: number, nombre: NombreFichero): string => `/api/documentos/${id}/fichero/${nombre}`

export interface BotonFichero {
  nombre: NombreFichero
  // «abrir»: se ve en otra pestaña (las diapositivas en HTML); «descargar»: baja el fichero.
  modo: 'abrir' | 'descargar'
  url: string
}

// Los botones de un documento listo, en este orden: abrir las diapositivas HTML, descargar el PDF, descargar el Markdown.
export function botones(d: Pick<DocumentoChat, 'id' | 'estado' | 'ficheros'>): BotonFichero[] {
  if (d.estado !== 'listo') return []
  const hay = new Set(d.ficheros)
  const salida: BotonFichero[] = []
  if (hay.has('html')) salida.push({ nombre: 'html', modo: 'abrir', url: urlFichero(d.id, 'html') })
  if (hay.has('pdf')) salida.push({ nombre: 'pdf', modo: 'descargar', url: urlFichero(d.id, 'pdf') })
  if (hay.has('md')) salida.push({ nombre: 'md', modo: 'descargar', url: urlFichero(d.id, 'md') })
  return salida
}

// El vídeo de un documento listo se ve en la propia app: #/video/chat/<id> abre el reproductor con su guion.
export const urlVideo = (id: number): string => `#/video/chat/${id}`
export const hayVideo = (d: Pick<DocumentoChat, 'estado' | 'ficheros'>): boolean => d.estado === 'listo' && d.ficheros.includes('json')
export function idVideoChat(hash: string): number | null {
  const m = /^#\/video\/chat\/(\d+)\/?$/.exec(hash.split('?')[0])
  const n = m ? Number(m[1]) : 0
  return Number.isSafeInteger(n) && n > 0 ? n : null
}

// Los documentos de una conversación agrupados por el mensaje que los lleva (los que aún no tienen mensaje, bajo «null»).
export function porMensaje(docs: DocumentoChat[]): Map<number | null, DocumentoChat[]> {
  const m = new Map<number | null, DocumentoChat[]>()
  for (const d of [...docs].sort((a, b) => a.id - b.id)) m.set(d.mensaje_id, [...(m.get(d.mensaje_id) ?? []), d])
  return m
}

// Qué decir cuando un documento falla: «sin_material» es un código del servidor; lo demás, el detalle tal cual.
export function motivoDeFallo(d: Pick<DocumentoChat, 'error'>): { clave: 'doc.error.sinMaterial' | 'doc.error.generico'; detalle: string | null } {
  if (d.error === 'sin_material') return { clave: 'doc.error.sinMaterial', detalle: null }
  return { clave: 'doc.error.generico', detalle: d.error && d.error !== 'cancelado' ? d.error : null }
}

// El documento nuevo sustituye al antiguo con el mismo id; un id que no estaba se añade al final.
export function sustituir(docs: DocumentoChat[], nuevo: DocumentoChat): DocumentoChat[] {
  return docs.some((d) => d.id === nuevo.id) ? docs.map((d) => (d.id === nuevo.id ? { ...d, ...nuevo } : d)) : [...docs, nuevo]
}

// ===== El borrador de proyecto =====

export interface BorradorProyecto {
  nombre: string
  idea: string
}

// Lo mismo que exige `POST /api/proyectos` (nombre de 2 a 200 caracteres, idea de 10 a 8000).
export const borradorValido = (b: Partial<BorradorProyecto> | null | undefined): b is BorradorProyecto => {
  const nombre = (b?.nombre ?? '').trim()
  const idea = (b?.idea ?? '').trim()
  return nombre.length >= 2 && nombre.length <= 200 && idea.length >= 10 && idea.length <= 8000
}

// El cuerpo que lleva el botón «Crear este proyecto» al `POST /api/proyectos` de siempre.
export const cuerpoProyecto = (b: BorradorProyecto) => ({ nombre: b.nombre.trim(), idea: b.idea.trim(), investigar: true })

// Qué borradores ya se convirtieron en proyecto en este navegador ({ "<mensaje>": <proyecto> }): así, al recargar, el botón
// no se ofrece otra vez. Es solo una comodidad de esta pestaña; el servidor no lo sabe.
export const CLAVE_CREADOS = 'magister-borradores-creados'

export function leerCreados(crudo: string | null | undefined): Record<string, number> {
  try {
    const v = JSON.parse(crudo ?? '{}') as unknown
    if (!v || typeof v !== 'object' || Array.isArray(v)) return {}
    return Object.fromEntries(Object.entries(v as Record<string, unknown>).filter(([, x]) => typeof x === 'number')) as Record<string, number>
  } catch {
    return {}
  }
}

export const anotarCreado = (crudo: string | null | undefined, mensajeId: number, proyectoId: number): string =>
  JSON.stringify({ ...leerCreados(crudo), [String(mensajeId)]: proyectoId })
