# ADR-0026. Las lecturas del calendario y la pantalla de temas abren sus documentos

**Estado:** aceptada. **Fecha:** 2026-12-02. Cambia el punto 9 de ADR-0025 (ahora sí hay migración) y se apoya en ADR-0024 (modo foco sobre un documento).

**Contexto.** Con ADR-0025 los documentos se ordenan en temas y se reparten en el calendario, pero luego no había forma de llegar a ellos: una lectura del calendario solo guardaba su título y su tema, y ninguna pantalla enseñaba los temas con sus documentos (`#/temas` es «Tus fuentes», por fuente). El dueño: «desde el calendario no puedo acceder a los docus ni tampoco tengo una pestaña con temas para poder acceder a ella».

**Decisión.**

1. **`eventos.documento_id`**, opcional, con clave ajena a `documentos` (`ON DELETE SET NULL`). Lo rellenan las dos vías que reparten lecturas: `datos/temas.aplicar` (el chat) y `asesor/arnes` (`repartir_lecturas` del ayudante). Lo que apuntas tú a mano no lleva documento.
2. **Las lecturas de antes se enlazan en la migración, por el título**: el del documento quitando el «(1/2)», del mismo tema si el evento tiene tema, solo en eventos `deber` y solo si hay un único documento así. Si no cuadra, se quedan sin enlazar, como estaban.
3. **Los eventos salen con `documento_id`, `version_id` y `leible`** (`GET /api/eventos`, `/eventos/pendientes` y la respuesta de editar). La versión es la última utilizable del documento (`datos/temas.ultimas_versiones`: ni en cuarentena ni retirada); `leible` dice si está `lista`, que es lo que pide el modo foco.
4. **Dos botones por documento** (`web/src/componentes/AbrirDocumento.tsx`): «Estudiar» abre `#/foco/doc/<versión>` (solo si es leíble; si no, «aún se está leyendo») y «Ver original» abre `GET /api/versiones/{id}/original` en otra pestaña. Salen en el detalle del día del calendario y en la pantalla de temas; además, la pastilla de una lectura leíble lleva al modo foco al pulsarla, como una sesión del plan lleva a su lección.
5. **`GET /api/versiones/{id}/original`** devuelve el fichero tal como entró, leído por su huella (`ingesta.leer_crudo`). Un PDF va como `application/pdf` en línea; todo lo demás, como `text/plain` con `X-Content-Type-Options: nosniff`, para que un HTML subido o bajado de la web nunca se ejecute dentro de Magister. Si el fichero ya no está guardado, 404.
6. **Biblioteca › Temas** (`#/por-tema`, `PanelTemas.tsx`): cada tema con sus documentos y su próxima lectura sin hacer desde hoy; aparte, los documentos sin tema que se pueden usar. Sale de `GET /api/temas/documentos` (`datos/temas.temas_con_sus_documentos`). El id `temas` se queda para Tus fuentes, que ya tenía rutas `#/temas/<fuente>`. Mover un documento de tema sigue en Tus fuentes o en el chat.

**Consecuencias.** Una migración (`b8d2f4a6c913`) que añade una columna y enlaza lo que ya había; deshacerla quita la columna y nada más. Ninguna llamada a un modelo. Un documento borrado deja su lectura sin botón, no la borra. Un documento con varias versiones abre siempre la última utilizable, no la que había cuando se repartió.
