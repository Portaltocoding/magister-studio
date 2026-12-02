// La lógica pura de la tarjeta de temas del chat: validar, editar y recordar lo aplicado.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  anotarAplicada,
  faltaParaAplicar,
  leerAplicadas,
  propuestaValida,
  quitarDocumento,
  quitarLectura,
  renombrar,
  type PropuestaTemas,
} from '../src/componentes/temasChat.ts'

const base: PropuestaTemas = {
  accion: 'calendario',
  temas: [{ nombre: 'Harness', tema_id: null, documentos: [{ documento_id: 1, titulo: 'Meta-Harness' }, { documento_id: 2, titulo: 'TokenPilot' }] }],
  lecturas: [
    { fecha: '2026-12-03', hora: null, documento_id: 1, titulo: 'Meta-Harness', tema: 'Harness' },
    { fecha: '2026-12-04', hora: '18:00', documento_id: 2, titulo: 'TokenPilot', tema: 'Harness' },
  ],
}

test('valida lo que llega del servidor', () => {
  assert.equal(propuestaValida(base), true)
  assert.equal(propuestaValida({ accion: 'crear', temas: [{ nombre: 'X', tema_id: null, documentos: [] }] }), true)
  assert.equal(propuestaValida({ accion: 'borrar', temas: [], lecturas: [] }), false)
  assert.equal(propuestaValida({ accion: 'crear', temas: [], lecturas: [] }), false)
  assert.equal(propuestaValida({ accion: 'crear', temas: [{ nombre: 'X', tema_id: '3', documentos: [] }], lecturas: [] }), false)
  assert.equal(propuestaValida(null), false)
})

test('quitar un documento lo saca del tema y de las lecturas', () => {
  const p = quitarDocumento(base, 1)
  assert.deepEqual(p.temas[0].documentos.map((d) => d.documento_id), [2])
  assert.deepEqual(p.lecturas.map((l) => l.documento_id), [2])
  assert.equal(base.temas[0].documentos.length, 2) // no muta
})

test('renombrar un tema nuevo arrastra sus lecturas; uno existente no se renombra', () => {
  const p = renombrar(base, 0, 'Arneses')
  assert.equal(p.temas[0].nombre, 'Arneses')
  assert.deepEqual(p.lecturas.map((l) => l.tema), ['Arneses', 'Arneses'])
  const existente: PropuestaTemas = { ...base, temas: [{ ...base.temas[0], tema_id: 7 }] }
  assert.equal(renombrar(existente, 0, 'Otro'), existente)
})

test('quitar una lectura', () => {
  assert.deepEqual(quitarLectura(base, 0).lecturas.map((l) => l.documento_id), [2])
})

test('qué impide aplicar', () => {
  assert.equal(faltaParaAplicar(base), null)
  assert.equal(faltaParaAplicar(renombrar(base, 0, '  ')), 'sin_nombre')
  const vacia: PropuestaTemas = { accion: 'meter', temas: [{ nombre: 'Harness', tema_id: 3, documentos: [] }], lecturas: [] }
  assert.equal(faltaParaAplicar(vacia), 'vacia')
  assert.equal(faltaParaAplicar({ accion: 'crear', temas: [{ nombre: 'Evals', tema_id: null, documentos: [] }], lecturas: [] }), null)
})

test('lo aplicado se recuerda por mensaje y lo roto se ignora', () => {
  const r = { temas: [{ id: 3, nombre: 'Harness', creado: true, documentos: 2 }], lecturas: 2 }
  const guardado = anotarAplicada(anotarAplicada(null, 5, r), 6, { temas: [], lecturas: 1 })
  assert.deepEqual(leerAplicadas(guardado)['5'], r)
  assert.equal(Object.keys(leerAplicadas(guardado)).length, 2)
  assert.deepEqual(leerAplicadas('{roto'), {})
  assert.deepEqual(leerAplicadas('{"9": 3}'), {})
})
