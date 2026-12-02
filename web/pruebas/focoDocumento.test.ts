// El modo foco sobre un documento (ADR-0024): la ruta #/foco/doc/<versión>, los botones que salen en la burbuja del chat y
// la clave con la que se guarda lo estudiado.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { botonesFoco, claveLocalDocumento, documentosFoco, esDocumento } from '../src/componentes/focoDocumento.ts'
import { esRutaLeccion, leerRutaDocumento, leerRutaFoco, rutaDeVuelta, rutaFoco, rutaFocoDocumento } from '../src/componentes/retomar.ts'
import { leerDudas, guardarDudas } from '../src/componentes/dudas.ts'

test('leerRutaDocumento: la versión y, si la hay, la idea (desde 1)', () => {
  assert.deepEqual(leerRutaDocumento('#/foco/doc/12'), { version_id: 12, idea: null })
  assert.deepEqual(leerRutaDocumento('#/foco/doc/12/3'), { version_id: 12, idea: 3 })
  assert.deepEqual(leerRutaDocumento('#/foco/doc/12/x'), { version_id: 12, idea: null })
  assert.equal(leerRutaDocumento('#/foco/doc'), null)
  assert.equal(leerRutaDocumento('#/foco/doc/abc'), null)
  assert.equal(leerRutaDocumento('#/foco/doc/0'), null)
  assert.equal(leerRutaDocumento('#/foco/12'), null) // unos apuntes de un plan
  assert.equal(leerRutaDocumento('#/hoy/foco/doc/12'), null)
})

test('la ruta de un documento no se confunde con la de unos apuntes', () => {
  // El panel de lecciones no abre «doc» como si fueran apuntes.
  assert.deepEqual(leerRutaFoco('#/foco/doc/12', 'foco'), { entrar: false, mid: null, idea: null })
  assert.deepEqual(leerRutaFoco('#/foco/12/3', 'foco'), { entrar: true, mid: 12, idea: 3 })
})

test('rutaFocoDocumento: sin idea para el botón, con idea (desde 0) para la lección abierta', () => {
  assert.equal(rutaFocoDocumento(12), '#/foco/doc/12')
  assert.equal(rutaFocoDocumento(12, 2), '#/foco/doc/12/3')
  assert.deepEqual(leerRutaDocumento(rutaFocoDocumento(12, 2)), { version_id: 12, idea: 3 })
  assert.equal(rutaFoco(12, 2), '#/foco/12/3')
})

test('un documento abierto es una ruta de lección: al salir no se vuelve a ella', () => {
  assert.equal(esRutaLeccion('#/foco/doc/12'), true)
  assert.equal(esRutaLeccion('#/foco/doc/12/3'), true)
  assert.equal(esRutaLeccion('#/foco/doc'), false)
  assert.equal(esRutaLeccion('#/foco'), false)
  assert.equal(rutaDeVuelta({ estado: null, recordada: null, actual: '#/foco/doc/12/3' }), '#/foco')
  assert.equal(rutaDeVuelta({ estado: { desde: '#/conversacion/4' }, recordada: null, actual: '#/foco/doc/12' }), '#/conversacion/4')
})

test('documentosFoco: lo que se guarda con el mensaje, validado', () => {
  const guardado = { foco: { documentos: [{ version_id: 7, titulo: 'Guía.pdf' }, { version_id: 'x', titulo: 'roto' }, null, { version_id: 9 }] } }
  assert.deepEqual(documentosFoco(guardado), [{ version_id: 7, titulo: 'Guía.pdf' }])
  assert.deepEqual(documentosFoco(null), [])
  assert.deepEqual(documentosFoco({}), [])
  assert.deepEqual(documentosFoco({ foco: { documentos: 'no' } }), [])
})

test('botonesFoco: un botón por documento, hacia #/foco/doc/<versión>, con el título recortado', () => {
  const largo = 'a'.repeat(80)
  const b = botonesFoco([{ version_id: 7, titulo: 'Guía.pdf' }, { version_id: 3, titulo: largo }])
  assert.deepEqual(b[0], { version_id: 7, titulo: 'Guía.pdf', href: '#/foco/doc/7' })
  assert.equal(b[1].href, '#/foco/doc/3')
  assert.equal(b[1].titulo.length, 58)
  assert.deepEqual(botonesFoco([]), [])
})

test('lo estudiado de un documento va con una clave propia: no pisa las dudas de unos apuntes con el mismo número', () => {
  const memoria = new Map<string, string>()
  const almacen = { getItem: (k: string) => memoria.get(k) ?? null, setItem: (k: string, v: string) => void memoria.set(k, v), removeItem: (k: string) => void memoria.delete(k) }
  const duda = { clave: 'i1', u: 0, texto: 'un párrafo', parrafo: 'un párrafo', en: 1 }
  guardarDudas(almacen, claveLocalDocumento(5), [duda])
  assert.deepEqual(leerDudas(almacen, claveLocalDocumento(5)), [duda])
  assert.deepEqual(leerDudas(almacen, 5), []) // los apuntes número 5 no ven las dudas del documento 5
  assert.deepEqual([...memoria.keys()], ['magister-dudas-doc-5'])
  assert.equal(claveLocalDocumento(5), 'doc-5')
})

test('esDocumento: solo lo que trae `documento`', () => {
  assert.equal(esDocumento({ documento: { version_id: 3 } }), true)
  assert.equal(esDocumento({}), false)
})
