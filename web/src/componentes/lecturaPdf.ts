// Leer un PDF encima de sus páginas (ADR-0027): lo puro del lector, con pruebas en web/pruebas/lecturaPdf.test.ts.
// Las posiciones van en fracciones de la página (0 a 1), como las da GET /api/foco/documento/{id}/paginas.

export interface BloquePdf {
  x: number
  y: number
  ancho: number
  alto: number
  tipo: 'texto' | 'figura'
  texto: string
}

export interface PaginaPdf {
  proporcion: number // alto / ancho
  bloques: BloquePdf[]
}

export interface Caja {
  x: number
  y: number
  ancho: number
  alto: number
}

// Una unidad de lectura: el bloque k de la página `pagina` (las dos desde 0).
export interface UnidadPdf extends BloquePdf {
  pagina: number
  k: number
}

// Todos los bloques del documento seguidos, en orden de lectura.
export const enOrden = (paginas: PaginaPdf[]): UnidadPdf[] => paginas.flatMap((p, pagina) => p.bloques.map((b, k) => ({ ...b, pagina, k })))

const redondear = (n: number) => Math.round(n * 1e6) / 1e6

// El recuadro del bloque, `margen` más grande por cada lado (en fracción de la página) y sin salirse de ella.
export function ampliar(c: Caja, margen: number): Caja {
  const x = Math.max(0, c.x - margen)
  const y = Math.max(0, c.y - margen)
  const x1 = Math.min(1, c.x + c.ancho + margen)
  const y1 = Math.min(1, c.y + c.alto + margen)
  return { x: redondear(x), y: redondear(y), ancho: redondear(x1 - x), alto: redondear(y1 - y) }
}

// El trozo nítido de la página encima del resto desenfocado: la imagen de la página entera como fondo del recuadro,
// a la escala justa para que coincida con lo de debajo. background-position en % mueve la imagen esa fracción del hueco
// que sobra (tamaño de la imagen menos el del recuadro): por eso x / (1 - ancho).
export function fondoDelRecorte(c: Caja): { tamano: string; posicion: string } {
  const pct = (n: number) => `${Math.round(n * 1e4) / 1e4}%`
  const pos = (inicio: number, lado: number) => (lado >= 1 ? 0 : (inicio / (1 - lado)) * 100)
  return {
    tamano: `${pct(100 / c.ancho)} ${pct(100 / c.alto)}`,
    posicion: `${pct(pos(c.x, c.ancho))} ${pct(pos(c.y, c.alto))}`,
  }
}

// Dónde ibas en cada documento (el número de unidad), en este navegador.
const clave = (versionId: number) => `magister-lectura-doc-${versionId}`

export function leerPosicion(versionId: number): number {
  try {
    const n = Number(localStorage.getItem(clave(versionId)))
    return Number.isInteger(n) && n >= 0 ? n : 0
  } catch {
    return 0
  }
}

export function guardarPosicion(versionId: number, u: number) {
  try {
    localStorage.setItem(clave(versionId), String(u))
  } catch {
    /* sin almacenamiento: vale para esta sesión */
  }
}
