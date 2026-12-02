// La lógica pura de los documentos del chat y del borrador de proyecto: botones, progreso, sondeo y agrupado por mensaje.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  anotarCreado,
  borradorValido,
  botones,
  cuerpoProyecto,
  faseDe,
  fraccion,
  hayQueSeguir,
  hayVideo,
  idVideoChat,
  leerCreados,
  motivoDeFallo,
  pausaSiguiente,
  porDelante,
  porMensaje,
  sustituir,
  urlFichero,
  urlVideo,
  type DocumentoChat,
} from '../src/componentes/documentosChat.ts'
import { en } from '../src/i18n/en.ts'
import { es } from '../src/i18n/es.ts'

const doc = (p: Partial<DocumentoChat> = {}): DocumentoChat => ({
  id: 1, conversacion_id: 1, mensaje_id: 5, tipo: 'apuntes', titulo: 'Permisos IAM', estado: 'listo', trabajo_id: 1,
  error: null, creado_en: null, ficheros: ['md', 'pdf'], ...p,
})

test('un documento listo ofrece un botón por fichero, y las diapositivas en HTML se abren', () => {
  const b = botones(doc({ tipo: 'diapositivas', ficheros: ['pdf', 'md', 'html'] }))
  assert.deepEqual(b.map((x) => [x.nombre, x.modo]), [['html', 'abrir'], ['pdf', 'descargar'], ['md', 'descargar']])
  assert.equal(b[0].url, '/api/documentos/1/fichero/html')
  assert.deepEqual(botones(doc()).map((x) => x.nombre), ['pdf', 'md'])
})

test('un vídeo listo se ve en la app: su guion no es un botón de descarga y su enlace lo lee el panel de vídeo', () => {
  const v = doc({ tipo: 'video', ficheros: ['json'] })
  assert.deepEqual(botones(v), [])
  assert.equal(hayVideo(v), true)
  assert.equal(hayVideo(doc({ tipo: 'video', ficheros: ['json'], estado: 'pendiente' })), false)
  assert.equal(hayVideo(doc()), false)
  assert.equal(urlVideo(7), '#/video/chat/7')
  assert.equal(idVideoChat(urlVideo(7)), 7)
  assert.equal(idVideoChat('#/video/chat/12/'), 12)
  assert.equal(idVideoChat('#/video/chat/12?t=3'), 12)
  for (const h of ['', '#/video', '#/video/demo/indices', '#/video/chat/', '#/video/chat/abc', '#/video/chat/0', '#/video/chat/-3', '#/video/chat/3/x', '#/video/chat/1.5'])
    assert.equal(idVideoChat(h), null, h)
})

test('sin documento listo no hay botones, y solo se descarga por id y nombre', () => {
  assert.deepEqual(botones(doc({ estado: 'pendiente', ficheros: [] })), [])
  assert.deepEqual(botones(doc({ estado: 'fallido' })), [])
  assert.equal(urlFichero(12, 'pdf'), '/api/documentos/12/fichero/pdf')
})

test('solo se sigue preguntando mientras está pendiente, con pausas que crecen hasta un tope', () => {
  assert.equal(hayQueSeguir(doc({ estado: 'pendiente' })), true)
  assert.equal(hayQueSeguir(doc({ estado: 'listo' })) || hayQueSeguir(doc({ estado: 'fallido' })), false)
  assert.deepEqual([0, 1, 4, 100].map(pausaSiguiente), [1500, 2000, 3500, 6000])
  assert.equal(pausaSiguiente(-3), 1500)
})

test('el progreso es una fracción, y vacío mientras no se sabe', () => {
  assert.equal(fraccion(undefined), null)
  assert.equal(fraccion({ nodo: null, paso: 0, total: 0 }), null)
  assert.equal(fraccion({ nodo: 'escribir', paso: 1, total: 3 }), 1 / 3)
  assert.equal(fraccion({ nodo: 'pintar', paso: 9, total: 3 }), 1)
  assert.equal(faseDe('escribir'), 'escribir')
  assert.equal(faseDe('otro'), null)
  assert.equal(porDelante({ nodo: null, paso: 0, total: 0, cola: { por_delante: 2, en_marcha: 1, a_la_vez: 2 } }), 2)
  assert.equal(porDelante({ nodo: null, paso: 0, total: 0, cola: { por_delante: 0, en_marcha: 0, a_la_vez: 2 } }), null)
})

test('cada documento cuelga del mensaje que lo lleva, en orden', () => {
  const m = porMensaje([doc({ id: 3, mensaje_id: 5 }), doc({ id: 2, mensaje_id: 5 }), doc({ id: 4, mensaje_id: null }), doc({ id: 1, mensaje_id: 9 })])
  assert.deepEqual(m.get(5)?.map((d) => d.id), [2, 3])
  assert.deepEqual(m.get(null)?.map((d) => d.id), [4])
})

test('un documento nuevo sustituye al de su id, y uno que no estaba se añade', () => {
  const lista = [doc({ id: 1, estado: 'pendiente' })]
  assert.equal(sustituir(lista, doc({ id: 1, estado: 'listo' }))[0].estado, 'listo')
  assert.equal(sustituir(lista, doc({ id: 2 })).length, 2)
})

test('qué se dice cuando falla: el código del servidor se traduce, lo demás se enseña tal cual', () => {
  assert.deepEqual(motivoDeFallo({ error: 'sin_material' }), { clave: 'doc.error.sinMaterial', detalle: null })
  assert.deepEqual(motivoDeFallo({ error: 'tras 5 intentos: el modelo no responde' }), { clave: 'doc.error.generico', detalle: 'tras 5 intentos: el modelo no responde' })
  assert.deepEqual(motivoDeFallo({ error: 'cancelado' }), { clave: 'doc.error.generico', detalle: null })
  assert.deepEqual(motivoDeFallo({ error: null }), { clave: 'doc.error.generico', detalle: null })
})

test('el borrador de proyecto: lo que exige el servidor y el cuerpo del botón', () => {
  assert.equal(borradorValido({ nombre: 'Agente IAM', idea: 'Quiero construir un agente de permisos.' }), true)
  assert.equal(borradorValido({ nombre: 'A', idea: 'Quiero construir un agente de permisos.' }), false)
  assert.equal(borradorValido({ nombre: 'Agente IAM', idea: 'corta' }), false)
  assert.equal(borradorValido(null), false)
  assert.deepEqual(cuerpoProyecto({ nombre: '  Agente IAM ', idea: ' Quiero construir un agente de permisos. ' }), {
    nombre: 'Agente IAM',
    idea: 'Quiero construir un agente de permisos.',
    investigar: true,
  })
})

test('los borradores ya creados se recuerdan por mensaje y un dato roto no rompe nada', () => {
  assert.deepEqual(leerCreados(null), {})
  assert.deepEqual(leerCreados('no es json'), {})
  assert.deepEqual(leerCreados('[1,2]'), {})
  assert.deepEqual(leerCreados('{"5":7,"6":"x"}'), { '5': 7 })
  assert.deepEqual(leerCreados(anotarCreado(anotarCreado(null, 5, 7), 8, 9)), { '5': 7, '8': 9 })
})

test('los textos nuevos están en español y en inglés, con los mismos huecos', () => {
  const claves = Object.keys(es).filter((k) => /^(doc\.|proyecto\.borrador\.|notas\.docs\.|pensando\.fase\.proyecto)/.test(k))
  assert.ok(claves.length >= 30)
  const huecos = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort()
  for (const k of claves) {
    assert.ok((en as Record<string, string>)[k], `falta «${k}» en inglés`)
    assert.deepEqual(huecos((en as Record<string, string>)[k]), huecos((es as Record<string, string>)[k]), `huecos distintos en «${k}»`)
  }
  for (const tipo of ['apuntes', 'fichas', 'diapositivas']) assert.ok((es as Record<string, string>)[`doc.pedido.${tipo}`] && (en as Record<string, string>)[`doc.pedido.${tipo}`])
})
