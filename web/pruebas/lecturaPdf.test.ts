import test from 'node:test'
import assert from 'node:assert/strict'
import { ampliar, enOrden, fondoDelRecorte, type BloquePdf } from '../src/componentes/lecturaPdf.ts'

const b = (x: number, y: number, ancho: number, alto: number, tipo: 'texto' | 'figura' = 'texto'): BloquePdf => ({ x, y, ancho, alto, tipo, texto: '' })

test('los bloques de todas las páginas, seguidos y sabiendo de qué página es cada uno', () => {
  const l = enOrden([{ proporcion: 1.3, bloques: [b(0.1, 0.1, 0.8, 0.1), b(0.1, 0.3, 0.8, 0.2, 'figura')] }, { proporcion: 1.3, bloques: [] }, { proporcion: 1.3, bloques: [b(0.1, 0.1, 0.4, 0.1)] }])
  assert.deepEqual(l.map((u) => [u.pagina, u.k]), [[0, 0], [0, 1], [2, 0]])
})

test('el recuadro del bloque activo se amplía un poco, sin salirse de la página', () => {
  assert.deepEqual(ampliar(b(0.1, 0.2, 0.5, 0.1), 0.01), { x: 0.09, y: 0.19, ancho: 0.52, alto: 0.12 })
  const borde = ampliar(b(0, 0.95, 1, 0.05), 0.02)
  assert.equal(borde.x, 0)
  assert.equal(borde.ancho, 1)
  assert.ok(Math.abs(borde.y + borde.alto - 1) < 1e-9) // no pasa del final de la página
})

test('el recorte nítido enseña justo ese trozo de la página', () => {
  // Un trozo de la mitad de ancho empezando en un cuarto: la imagen, al doble, y movida un 50 % del hueco que sobra.
  assert.deepEqual(fondoDelRecorte({ x: 0.25, y: 0.5, ancho: 0.5, alto: 0.25 }), { tamano: '200% 400%', posicion: '50% 66.6667%' })
  // Toda la página (un bloque que la ocupa entera) no divide por cero.
  assert.deepEqual(fondoDelRecorte({ x: 0, y: 0, ancho: 1, alto: 1 }), { tamano: '100% 100%', posicion: '0% 0%' })
})
