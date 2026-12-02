// La parte pura de adjuntar en Estudio libre: qué ficheros se aceptan y por qué se rechaza cada otro. Así un clic que
// no puede adjuntar lo dice con palabras, nunca se queda en silencio.

export const EXTENSIONES = ['.pdf', '.md', '.markdown', '.txt', '.html', '.htm']
export const MAX_BYTES = 50 * 1024 * 1024 // el servidor corta a los 50 MB (rutas_fuentes.py)

export interface Candidato {
  name: string
  size: number
}
export interface YaAdjunto {
  nombre: string
  tamano: number
  estado: 'subiendo' | 'indexando' | 'listo' | 'error'
}
export type Motivo = 'tipo' | 'repetido' | 'vacio' | 'grande'
export interface Rechazo {
  nombre: string
  motivo: Motivo
}

const extension = (nombre: string) => {
  const i = nombre.lastIndexOf('.')
  return i < 0 ? '' : nombre.slice(i).toLowerCase()
}

// Un fichero igual (mismo nombre y tamaño) que otro ya adjuntado y sin fallo no se vuelve a subir; uno que falló sí.
export function clasificar<T extends Candidato>(ficheros: T[], ya: YaAdjunto[]): { aceptados: T[]; rechazados: Rechazo[] } {
  const aceptados: T[] = []
  const rechazados: Rechazo[] = []
  const vistos = new Set(ya.filter((a) => a.estado !== 'error').map((a) => `${a.nombre}|${a.tamano}`))
  for (const f of ficheros) {
    const clave = `${f.name}|${f.size}`
    if (!EXTENSIONES.includes(extension(f.name))) rechazados.push({ nombre: f.name, motivo: 'tipo' })
    else if (f.size <= 0) rechazados.push({ nombre: f.name, motivo: 'vacio' })
    else if (f.size > MAX_BYTES) rechazados.push({ nombre: f.name, motivo: 'grande' })
    else if (vistos.has(clave)) rechazados.push({ nombre: f.name, motivo: 'repetido' })
    else {
      vistos.add(clave)
      aceptados.push(f)
    }
  }
  return { aceptados, rechazados }
}

// Los adjuntos que viajan con el mensaje: solo los ya leídos. Uno a medio indexar aún no tiene fragmentos y el tutor
// contestaría sin haberlo leído (el servidor no lo espera).
export const paraEnviar = <A extends { estado: string; version_id: number | null }>(adjuntos: A[]): number[] =>
  [...new Set(adjuntos.filter((a) => a.estado === 'listo' && a.version_id != null).map((a) => a.version_id as number))]

// Los que el mensaje tiene que esperar antes de salir: los que aún se suben o se leen. Uno fallido no hace esperar
// (se queda en la caja con su motivo).
export const porLeer = <A extends { nombre: string; estado: string }>(adjuntos: A[]): string[] =>
  adjuntos.filter((a) => a.estado === 'subiendo' || a.estado === 'indexando').map((a) => a.nombre)

// Un rato de espera que se corta al pulsar «parar»: falla con el mismo AbortError que un fetch cortado, así el hilo
// marca el mensaje como interrumpido en vez de seguir esperando.
export const pausa = (ms: number, signal: AbortSignal) =>
  new Promise<void>((listo, falla) => {
    const cortada = () => falla(new DOMException('Parado mientras se leían los adjuntos', 'AbortError'))
    if (signal.aborted) return cortada()
    const t = setTimeout(() => {
      signal.removeEventListener('abort', alParar)
      listo()
    }, ms)
    const alParar = () => {
      clearTimeout(t)
      cortada()
    }
    signal.addEventListener('abort', alParar, { once: true })
  })
