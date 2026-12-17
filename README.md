# Proyecto de Procesamiento en Tiempo Real: Maritime AIS Stream

## Integrantes

* Lucas Garcia Arredondo
* Tania Dominguez
* Alvaro Zunzunegui

## 1. Enlaces a las APIs y Documentación
* **Sitio oficial / Documentación de API:** [https://aisstream.io](https://aisstream.io)
* **Documentación WebSocket:** [https://aisstream.io/documentation](https://aisstream.io/documentation)
* **APIs del Stream (generación de API key):** [https://aisstream.io/account](https://aisstream.io/account)
* **Endpoint del stream:** `wss://stream.aisstream.io/v0/stream`

## 2. Descripción del Stream de Datos

### Resumen
El stream produce transmisiones en tiempo real de la localización y otros datos de embarcaciones a nivel global mediante el protocolo WebSocket. Incluye alertas e información de identificación de buques (MMSI, nombre, tipo de navío), posición geográfica (latitud, longitud), estado de navegación, velocidad (SOG), rumbo (COG), destino y tiempo estimado de llegada (ETA).

### Origen y Autoría
El stream es operado por la plataforma **AISStream.io**, la cual agrega datos transmitidos por transceptores **AIS (Automatic Identification System)** de barcos, capturados por estaciones base terrestres y receptores satelitales a nivel mundial.

### Diccionario de Datos
En el stream hay 25 tipos de mensaje JSON (los que se pueden pedir con `FilterMessageTypes`), todos estos tienen las etiquetas "MessageType", "MetaData" y "Message". No todos son de eventos maritimos, algunos son respuestas del sistema estos no contienen la información de la embarcación dentro de *MetaData*.

* *MessageType:* Esta nos dice el tipo de mensaje que contiene el JSON.
* *MetaData:* Se encuentra la identidad básica del barco y la posición global.
* *Message:* Son los datos específicos del tipo de mensaje (se eligen de acuerdo con el MessageType).

A continuación se presenta un ejemplo de la estructura del mensaje con MessageType *PositionReport*

```jsonc
{
  "MessageType": "PositionReport", // Tipo de evento 

  "MetaData": // Datos generales de la embarcación
  { 
    "MMSI": 311002056,             // Numérico (Entero): Identificador único de 9 dígitos de la embarcación
    "ShipName": "LEMANIA",    // Texto Libre: Nombre registrado del buque
    "latitude": 38.7398,           // Numérico (Flotante): Latitud en grados decimales (-90 a 90)
    "longitude": 14.81916,         // Numérico (Flotante): Longitud en grados decimales (-180 a 180)
    "time_utc": "2026-10-12 05:14:13.502595905 +0000 UTC" // Serie Temporal: Fecha/hora UTC de recepción del reporte
  },

  "Message": 
  {
    "PositionReport": 
    {
      "Sog": 10.4,                 // Numérico (Flotante): Speed Over Ground / Velocidad en nudos
      "Cog": 272.3,                // Numérico (Flotante): Course Over Ground / Rumbo en grados (0-359.9)
      "TrueHeading": 273,          // Numérico (Entero): Dirección real de proa (511 = No disponible)
      "NavigationalStatus": 0      // Categoría/Cualitativo: Estado (ej. 0 = Bajo motor, 1 = Fondeado)
    }
  }
}
```
> Ejemplo real capturado del stream (abreviado: el mensaje completo trae más campos). Los mensajes completos de `PositionReport` y `ShipStaticData` están en `samples/`.

#### Atributos de los mensajes capturados
La siguiente tabla define cada atributo de los dos tipos de mensaje con los que trabaja el proyecto (`PositionReport` y `ShipStaticData`) y de su `MetaData`. La columna *Clase* indica si es cuantitativa, cualitativa, texto no estructurado, temporal o identificador. Los rangos y frecuencias provienen de la captura de la sección 5. Los valores marcados como "no disponible" son valores centinela del estándar AIS y deben tratarse como nulos.

**`MetaData`** (viene en todos los mensajes de barcos)

| Atributo | Tipo | Clase | Significado | Valores especiales / observaciones |
|---|---|---|---|---|
| `MMSI` | Entero | Identificador | Maritime Mobile Service Identity: código de 9 dígitos que identifica al transmisor AIS. | Se observaron valores 0 (inválidos). |
| `MMSI_String` | Entero | Identificador | Mismo MMSI que el campo anterior. | A pesar del nombre, en la captura llega como número. |
| `ShipName` | Texto | Texto no estructurado | Nombre del barco, máximo 20 caracteres. | Rellenado con espacios al final; vacío en 0.7 % de las posiciones. |
| `latitude` | Decimal | Cuantitativa | Latitud en grados decimales (WGS-84). | Rango observado: -76.9 a 71.6. |
| `longitude` | Decimal | Cuantitativa | Longitud en grados decimales (WGS-84). | Rango observado: -175.2 a 177.4. |
| `time_utc` | Texto (fecha-hora) | Temporal | Momento UTC en que AISStream recibió el mensaje, con precisión de nanosegundos. | Formato `2026-10-12 05:14:13.502595905 +0000 UTC` (no es ISO-8601). |

**`PositionReport`** (Mensajes AIS 1, 2 y 3; 48,366 mensajes en la captura)

| Atributo | Tipo | Clase | Significado | Valores especiales / observaciones |
|---|---|---|---|---|
| `MessageID` | Entero | Cualitativa | Número del mensaje AIS: 1 (programado), 2 (asignado) o 3 (en respuesta a una interrogación). | Observado: 1 (64 %), 3 (35 %), 2 (1 %). |
| `RepeatIndicator` | Entero 0-3 | Cuantitativa (discreta) | Veces que el mensaje fue retransmitido por repetidores. | 3 = no repetir más. |
| `UserID` | Entero | Identificador | MMSI del barco que emite el reporte. | Igual a `MetaData.MMSI`. |
| `Valid` | Booleano | Cualitativa | Indica si el mensaje decodificó correctamente. | Siempre `true` en la captura. |
| `NavigationalStatus` | Entero 0-15 | Cualitativa | Estado de navegación declarado por la tripulación. | 0 = bajo motor, 1 = fondeado, 2 = sin gobierno, 3 = maniobra restringida, 4 = limitado por calado, 5 = amarrado, 6 = varado, 7 = pescando, 8 = navegando a vela, 11 = remolcando a popa, 12 = empujando o remolcando al costado, 14 = baliza AIS-SART activa, 15 = no definido (7.4 % de las posiciones). |
| `RateOfTurn` | Entero | Cuantitativa | Velocidad de giro codificada (0 = sin giro; el signo indica la dirección). | -128 = no disponible (41 % de las posiciones); ±127 = girando a más de 5° cada 30 s. |
| `Sog` | Decimal | Cuantitativa | Speed Over Ground: velocidad sobre el fondo, en nudos, con resolución de 0.1. | 102.3 = no disponible (0.3 %). |
| `PositionAccuracy` | Booleano | Cualitativa | Precisión de la posición: `true` = alta (menos de 10 m), `false` = baja. | `true` en el 60 % de los reportes. |
| `Longitude` | Decimal | Cuantitativa | Longitud en grados decimales. | 181 = no disponible. |
| `Latitude` | Decimal | Cuantitativa | Latitud en grados decimales. | 91 = no disponible. |
| `Cog` | Decimal | Cuantitativa | Course Over Ground: rumbo sobre el fondo, en grados (0 a 359.9). | 360 = no disponible (20 %). |
| `TrueHeading` | Entero | Cuantitativa | Dirección real de la proa, en grados (0 a 359). | 511 = no disponible (43 %). |
| `Timestamp` | Entero 0-63 | Temporal | Segundo UTC del minuto en que el barco generó la posición (no es una fecha completa). | 60 = no disponible (4.3 %); 61 = ingreso manual; 62 = estimada (dead reckoning); 63 = sistema de posicionamiento inoperativo. |
| `SpecialManoeuvreIndicator` | Entero | Cualitativa | Indica si el barco realiza una maniobra especial. | 0 = no disponible, 1 = no realiza maniobra, 2 = realiza maniobra; 3 = reservado (se observó 48 veces). |
| `Spare` | Entero | Sin significado | Bits de relleno del protocolo. | Se ignora. |
| `Raim` | Booleano | Cualitativa | Receiver Autonomous Integrity Monitoring: `true` si el receptor GPS verifica la integridad de su posición. | |
| `CommunicationState` | Entero | Cuantitativa (técnica) | Estado de sincronización y de franjas de tiempo de la radio (SOTDMA/ITDMA). | Útil solo para análisis de la red de radio. |

**`ShipStaticData`** (Mensaje AIS 5; 8,746 mensajes en la captura)

| Atributo | Tipo | Clase | Significado | Valores especiales / observaciones |
|---|---|---|---|---|
| `MessageID` | Entero | Cualitativa | Número del mensaje AIS. | Siempre 5. |
| `RepeatIndicator` | Entero 0-3 | Cuantitativa (discreta) | Veces que el mensaje fue retransmitido por repetidores. | |
| `UserID` | Entero | Identificador | MMSI del barco. | Igual a `MetaData.MMSI`. |
| `Valid` | Booleano | Cualitativa | Indica si el mensaje decodificó correctamente. | Siempre `true` en la captura. |
| `AisVersion` | Entero 0-3 | Cualitativa | Versión del estándar ITU-R M.1371 que cumple el equipo AIS del barco. | Observado: 0, 1 y 2. |
| `ImoNumber` | Entero | Identificador | Número IMO del barco (7 dígitos), único y permanente del casco. | 0 = no disponible (47.6 %). |
| `CallSign` | Texto | Texto no estructurado | Indicativo de llamada de radio (hasta 7 caracteres). | Vacío en 2.1 %. |
| `Name` | Texto | Texto no estructurado | Nombre del barco (hasta 20 caracteres). | Vacío en 0.1 %. |
| `Type` | Entero 0-255 | Cualitativa | Código de tipo de barco y carga (8 bits). | 0 = no disponible; 100-255 = reservados o regionales (se observaron valores mayores a 127); 30 = pesca; 31-32 = remolque; 35 = militar; 36 = vela; 37 = recreo; 50 = piloto; 51 = búsqueda y rescate; 52 = remolcador; 60-69 = pasajeros; 70-79 = carga; 80-89 = tanque; 90-99 = otros. Más frecuentes: 70, 52, 79, 37, 80. |
| `Dimension` | Objeto `A`, `B`, `C`, `D` | Cuantitativa | Dimensiones en metros, medidas desde la antena GPS: `A` hacia la proa, `B` hacia la popa, `C` hacia babor, `D` hacia estribor. Eslora = A + B; manga = C + D. | 0 = no disponible (las cuatro en cero: 2.4 %). Máximos observados: A 511, B 333, C 63, D 63. |
| `MaximumStaticDraught` | Decimal | Cuantitativa | Calado máximo del barco en metros, con resolución de 0.1. | 0 = no disponible (18 %); máximo observado 25.5. |
| `Destination` | Texto | Texto no estructurado | Destino declarado por la tripulación (hasta 20 caracteres). | Vacío en 14 %; abreviaturas y errores frecuentes. |
| `Eta` | Objeto `Month`, `Day`, `Hour`, `Minute` | Temporal | Llegada estimada al destino, declarada por la tripulación. No incluye año. | No disponible: mes 0, día 0, hora 24, minuto 60; también se observa `0/0/0/0`. Juntos suman 26 % de los registros. |
| `FixType` | Entero 0-15 | Cualitativa | Tipo de dispositivo de posicionamiento: 1 = GPS, 2 = GLONASS, 3 = GPS/GLONASS combinado, 6 = sistema de navegación integrado, 7 = topografía (surveyed), 8 = Galileo. | 0 y 15 = no definido (alrededor del 38 %). |
| `Dte` | Booleano | Cualitativa | Bit DTE (Data Terminal Equipment) del estándar: `false` = terminal de datos disponible, `true` = no disponible. | `true` en 2.7 %. |
| `Spare` | Booleano | Sin significado | Bit de relleno del protocolo. | Se ignora. |

### Catálogo de Tipos de Mensajes de AIS Stream
Se enlistan los tipos de mensajes y una descripción, se tomó en cuenta la división que presenta el stream para hacer la lista. Los 4 modelos de *Envelope* describen el protocolo y no cuentan entre los 25 tipos de mensaje filtrables.

#### Envelope (Control y Suscripción)
Mensajes orientados a la gestión del protocolo de conexión WebSocket y notificaciones administrativas del sistema.

* **`AisStreamMessage`**: Objeto contenedor principal (*wrapper*) que encapsula cualquier evento proveniente del stream de datos.
* **`SubscriptionMessage`**: Mensaje de configuración enviado por el cliente para suscribirse a filtros específicos (áreas geográficas o MMSIs).
* **`SubscriptionConfirmation`**: Notificación del servidor que confirma la activación de la suscripción y valida si la compresión (`CompressionEnabled`) está activa.
* **`SubscriptionConfirmationMessage`**: Contenedor envolvente enviado por la API tras procesar una solicitud de suscripción.

#### Position (Telemetría de Posición)
Mensajes de geolocalización e indicadores dinámicos de movimiento de embarcaciones y estaciones terrestres.

* **`PositionReport`**: Reportes dinámicos principales de la nave (Mensajes AIS 1, 2 y 3). Transmite latitud, longitud, velocidad sobre el fondo (`Sog`), rumbo (`Cog`), proa (`TrueHeading`) y estado operacional (`NavigationalStatus`).
* **`BaseStationReport`**: Reporte transmitido por estaciones base en tierra (Mensaje AIS 4). Indica la posición geográfica exacta del receptor terrestre y la marca de tiempo sincrónica.
* **`StandardClassBPositionReport`**: Reporte simplificado de posición emitido por embarcaciones más pequeñas o de recreo que utilizan equipamiento AIS Clase B (Mensaje AIS 18).
* **`ExtendedClassBPositionReport`**: Reporte extendido para Clase B que añade características adicionales del barco a los datos de posición (Mensaje AIS 19).
* **`StandardSearchAndRescueAircraftReport`**: Reporte de posición emitido por aeronaves dedicadas a misiones de Búsqueda y Rescate (SAR / Mensaje AIS 9).
* **`LongRangeAisBroadcastMessage`**: Datos de posición y estado optimizados para ser capturados por satélites u otros sistemas de largo alcance (Mensaje AIS 27).

#### Static and Voyage (Datos del Buque y Travesía)
Información administrativa, física y logística sobre la embarcación y su ruta comercial.

* **`ShipStaticData`**: Datos estáticos y de travesía del buque (Mensaje AIS 5). Contiene el nombre del barco (`Name`), número IMO, tipo de nave (`Type`), dimensiones físicas (`Dimension`), puerto de destino (`Destination`) y tiempo estimado de llegada (`Eta`).
* **`StaticDataReport`**: Reporte en dos partes que transmite los metadatos estáticos de embarcaciones con transceptores Clase B (Mensaje AIS 24).

#### Binary Data (Cargas Útiles de Datos Binarios)
Mensajes orientados a la transmisión de datos personalizados o estructurados entre estaciones.

* **`AddressedBinaryMessage`**: Transmisión de datos binarios dirigida a una embarcación o estación específica por su MMSI (Mensaje AIS 6).
* **`BinaryAcknowledge`**: Acuse de recibo de la recepción exitosa de un mensaje binario previo direccionado (Mensaje AIS 7).
* **`BinaryBroadcastMessage`**: Emisión generalizada de datos binarios difundida a todas las estaciones en rango (Mensaje AIS 8).
* **`SingleSlotBinaryMessage`**: Mensaje binario compacto de longitud reducida enviado en un solo segmento de tiempo (Mensaje AIS 25).
* **`MultiSlotBinaryMessage`**: Mensaje binario extenso enviado a través de múltiples segmentos de tiempo consecutivos (Mensaje AIS 26).
* **`GnssBroadcastBinaryMessage`**: Difusión de correcciones diferenciales GNSS desde una estación base para mejorar la precisión de las posiciones (Mensaje AIS 17).

#### Network and Control (Gestión de Red y Canales)
Comandos del sistema para la gestión del espectro radioeléctrico y asignación de frecuencias.

* **`Interrogation`**: Solicitud enviada por una estación base o barco para requerir datos específicos a otra nave (Mensaje AIS 15).
* **`ChannelManagement`**: Instrucciones para cambiar de canal de transmisión de radiofrecuencia VHF dentro de una zona geográfica definida (Mensaje AIS 22).
* **`DataLinkManagementMessage`**: Datos técnicos de asignación e intercalado de franjas horarias de radio (Slots TDMA / Mensaje AIS 20) para el mantenimiento del enlace de datos marítimo.
* **`GroupAssignmentCommand`**: Instrucciones enviadas a un grupo de barcos para definir sus intervalos de transmisión o frecuencias (Mensaje AIS 23).
* **`DataLinkManagementMessageData`**: Sub-estructura de datos del `DataLinkManagementMessage` (bloques de franjas reservadas).
* **`AssignedModeCommand`**: Comando de una estación base que asigna a una nave su franja de transmisión (Mensaje AIS 16).
* **`CoordinatedUTCInquiry`**: Consulta de fecha y hora UTC dirigida a otra estación (Mensaje AIS 10).
* **`UnknownMessage`**: Mensaje AIS que el stream no pudo clasificar en ninguno de los demás tipos.

#### Safety (Seguridad y Alertas)
Alertas críticas, acuses de recibo y comunicaciones de emergencia marítima.

* **`AddressedSafetyMessage`**: Notificación de seguridad dirigida específicamente a un receptor en particular (Mensaje AIS 12).
* **`SafetyBroadcastMessage`**: Alerta o aviso de seguridad marítima emitido en abierto a todos los barcos en la zona (Mensaje AIS 14).
* **`AidsToNavigationReport`**: Información enviada por balizas, faros o boyas de señalización (AtoN / Mensaje AIS 21), indicando su ubicación y estado.


### Clasificación de Variables
Se presentan algunas de las variables que podemos encontrar dentro de los *Message* y *MetaData*. La clasificación completa de los atributos de `PositionReport`, `ShipStaticData` y `MetaData` está en la columna *Clase* de las tablas del diccionario.

* **Variables Cuantitativas:**
  * `latitude`, `longitude` (Coordenadas geográficas).
  * `Sog` (Velocidad en nudos).
  * `Cog`, `TrueHeading` (Ángulos de dirección/rumbo).
  * `Dimension.A`, `Dimension.B`, `Dimension.C`, `Dimension.D` (Dimensiones físicas de la nave en metros).
  * `MaximumStaticDraught` (Calado máximo del barco, en *ShipStaticData*).

* **Variables Cualitativas:**
  * `MessageType` (Tipo de evento).
  * `NavigationalStatus` (Estado de navegación).
  * `Type` (Categoría de buque, código numérico en *ShipStaticData*).

* **Texto No Estructurado:**
  * `ShipName` (en *MetaData*) / `Name` (en *ShipStaticData*): nombre comercial o registrado.
  * `Destination` (Destino en texto abierto ingresado por la tripulación; suele contener tipografía errónea o abreviaturas no estandarizadas).
  * `CallSign` (Indicativo de llamada de radio).

* **Series Temporales:**
  * `time_utc` (en *MetaData*: marca de tiempo UTC de recepción del mensaje en el stream).
  * `Timestamp` (en *PositionReport*: solo el segundo UTC del minuto, 0-59, en que el barco generó la posición; **no** es una fecha completa).
  * `Eta` (en *ShipStaticData*: llegada estimada declarada por la tripulación, como mes/día/hora/minuto, sin año).

### Consideraciones Éticas y Privacidad

* **Sensibilidad de la Información:** Aunque los datos AIS son de difusión pública por seguridad marítima mundial (IMO/OMI), el monitoreo continuo de embarcaciones pesqueras o recreativas en tiempo real puede exponer patrones de trabajo o ubicaciones sensibles. También podrían presentan riesgos de seguridad si no se gestionan adecuadamente los controles de acceso a los paneles analíticos

* **Calidad y Sesgo:** El campo `Destination` y otros campos son ingresados manualmente por operadores humanos, lo que introduce errores de tipeo y campos nulos.

* **Cobertura desigual:** el stream depende de la red de receptores; hay zonas con mucha cobertura (costas, puertos) y otras casi sin ella (océano abierto), por lo que la ausencia de datos no implica ausencia de barcos.

* **Datos no confiables por diseño:** el transmisor AIS puede apagarse o configurarse con datos falsos (identidad, posición). Los valores "no disponible" del protocolo (p. ej. `TrueHeading = 511`) deben tratarse como nulos y no como datos reales.

* **Garantías del servicio:** AISStream no ofrece SLA ni reenvío de eventos perdidos; si el consumidor es lento, el servicio descarta mensajes. Esto limita las conclusiones sobre completitud.

## 3. Cómo correrlo (Etapa 1)

```bash
git clone https://github.com/Equipo8-BDNR/Maritime-events-WebSocket.git
cd Maritime-events-WebSocket
uv sync
cp .env.example .env
```

Después se edita `.env` y se pone la API key propia (`AISSTREAM_API_KEY`). Cada integrante genera la suya en [https://aisstream.io/account](https://aisstream.io/account). El archivo `.env` está en `.gitignore` y la llave nunca se sube al repositorio. AISStream no permite conexiones directas desde el navegador: el consumidor corre del lado servidor.

Notas del servicio (según su documentación):

* La suscripción exige `BoundingBoxes`; `FiltersShipMMSI` y `FilterMessageTypes` son opcionales.
* La suscripción debe enviarse dentro de los 3 segundos posteriores a abrir la conexión.
* Máximo 3 conexiones por cuenta y 3 por IP.
* Se debe habilitar `permessage-deflate`; desde septiembre de 2026 las conexiones sin compresión tienen límite de ancho de banda.

## 4. Muestra capturada (referencia)

Captura de 10 minutos con cobertura global (`BoundingBoxes` de todo el mundo) y solo `PositionReport` y `ShipStaticData`, hecha con `scripts/capture.py` (12-oct-2026). El archivo crudo se guarda en `data/` y no se sube al repositorio.

| Métrica | Valor |
|---|---|
| Mensajes recibidos | 57,113 en 611 s (≈ 93 mensajes/s, estable) |
| `PositionReport` / `ShipStaticData` | 48,366 / 8,746 (≈ 5.5 a 1) |
| Embarcaciones distintas (MMSI) | 18,207 |
| Tamaño del JSON crudo | ≈ 32 MB (≈ 190 MB/hora, ≈ 4.6 GB/día) |

Observaciones de calidad de datos en la muestra:

* `TrueHeading = 511` (no disponible) en el 42.6 % de los `PositionReport`; `Cog = 360` (no disponible) en el 19.9 %.
* `Timestamp ≥ 60` (no disponible) en el 4.3 % de los `PositionReport`.
* `Destination` vacío en el 14.0 % de los `ShipStaticData`.
* `Eta` sin valor real en el 26 % de los `ShipStaticData` (`0/0/24/60`: 16 %, `0/0/0/0`: 10 %); además no incluye año.
* `RateOfTurn = -128` (no disponible) en el 41 % de los `PositionReport`.
* `ImoNumber = 0` en el 47.6 % y `MaximumStaticDraught = 0` en el 18.2 % de los `ShipStaticData`; `UserID`/`MMSI` = 0 aparece en algunos mensajes.
* `ShipName` en *MetaData* viene rellenado con espacios al final (20 caracteres); hay que aplicar `strip`.
* `time_utc` no es ISO-8601 (ejemplo: `2026-10-12 05:14:13.502595905 +0000 UTC`) y tiene precisión de nanosegundos.
* El primer mensaje del stream es un `SubscriptionConfirmation`, no un evento marítimo.

## 5. Etapa 2: Infraestructura y arquitectura

### 5.1 Arquitectura general

```mermaid
flowchart LR
    A["AISStream.io<br/>WebSocket"] --> B["Consumidor<br/>(Etapa 3)"]
    B -->|"escritura QUORUM<br/>rol ais_ingest"| C
    subgraph C["Cassandra 4.1: 4 nodos, RF=3, keyspace ais"]
        direction LR
        n1["cassandra1<br/>rack1"]
        n2["cassandra2<br/>rack2"]
        n3["cassandra3<br/>rack3"]
        n4["cassandra4<br/>rack4"]
    end
    C -->|"lectura<br/>rol ais_analyst"| D["Spark 3.5.7<br/>master + worker"]
    D --> E["Delta Lake 3.2.0<br/>Bronze, Silver, Gold"]
    E --> F["Consultas analíticas<br/>(Etapa 5)"]
```

| Capa | Tecnología | Versión | Función |
|---|---|---|---|
| Ingesta y estado operativo | Apache Cassandra | 4.1 (4 nodos) | Almacena el estado actual de cada barco y su historial reciente; optimizada para escritura |
| Procesamiento analítico (OLAP) | Apache Spark + Delta Lake (lakehouse) | Spark 3.5.7, Delta 3.2.0, conector Cassandra 3.5.1 | Limpieza, enriquecimiento y agregaciones masivas |
| Orquestación | Docker Compose | | Todo se levanta con los archivos de `infra/` |

Los datos reales de la captura (sección 5) fijan los requisitos: unos **93 mensajes por segundo** (≈ 4.6 GB/día de JSON) y consultas por barco (su última posición y su historial).

### 5.2 Por qué Cassandra para la ingesta

| Criterio | Cassandra | MongoDB con sharding |
|---|---|---|
| Replicación y sharding | Vienen en el diseño: anillo de nodos con particionado por hash y réplicas por keyspace | Se arman aparte: replica sets, servidores de configuración y `mongos` |
| Escritura rápida | Estructura LSM (se escribe en memoria y en un registro secuencial) | Buena, pero con más componentes en la ruta de escritura |
| Contenedores mínimos | 3 a 4 | Alrededor de 10 |
| Teorema CAP | AP con consistencia ajustable por consulta | CP por defecto |
| Patrón de acceso | Consulta por llave (barco), ideal para "último estado" e historial por barco y día | Más flexible en consultas, innecesario aquí |

Para el análisis masivo (agregaciones por zona, tipo de barco, tendencias) Cassandra no es adecuada, porque solo consulta eficientemente por llave de partición. Por eso esa parte se hace en Spark sobre Delta Lake.

### 5.3 Replicación y sharding

* **Sharding:** Cassandra reparte los datos por *partition key* con un anillo de hash. Cada nodo tiene 16 rangos (*vnodes*).
* **Replicación:** el keyspace `ais` usa `NetworkTopologyStrategy` con factor de replicación **3** en el datacenter `dc1`. Cada nodo está en su propio *rack*, de modo que las 3 réplicas de un dato quedan en racks distintos.
* **Por qué 4 nodos:** con 3 nodos y réplica 3, cada nodo guardaba el 100 % de los datos y el sharding no se podía observar. Con 4 nodos cada uno guarda cerca del 75 %.

Evidencia (`nodetool status ais`):

| Nodo | Rack | Porcentaje de datos que guarda |
|---|---|---|
| cassandra1 | rack1 | 74.7 % |
| cassandra2 | rack2 | 74.7 % |
| cassandra3 | rack3 | 77.4 % |
| cassandra4 | rack4 | 73.2 % |

Evidencia (`nodetool getendpoints ais vessel_latest <mmsi>`): cada barco vive en un subconjunto distinto de 3 de los 4 nodos. En 12 barcos de la muestra aparecieron 4 combinaciones distintas:

| MMSI | Nodos que guardan al barco |
|---|---|
| 311002056 | cassandra1, cassandra2, cassandra4 |
| 431002141 | cassandra1, cassandra2, cassandra3 |
| 227975290 | cassandra2, cassandra3, cassandra4 |
| 244050680 | cassandra1, cassandra3, cassandra4 |

### 5.4 Modelo de datos

El diseño parte de las consultas, no de los datos:

| Tabla | Llave primaria | Consulta que resuelve |
|---|---|---|
| `ais.vessel_latest` | `mmsi` | Última posición conocida de un barco (lectura puntual con latencia mínima) |
| `ais.position_by_vessel_day` | `((mmsi, day), event_time DESC, event_nanos DESC)` | Historial de un barco en un día, del más reciente al más antiguo |
| `ais.vessel_static` | `mmsi` | Datos estáticos del barco (nombre, tipo, dimensiones, destino, ETA) |

Decisiones de diseño:

* **Estado actual con escritura idempotente:** `vessel_latest` se escribe con `USING TIMESTAMP` igual a la hora del evento. Si un mensaje llega desordenado, Cassandra conserva el más reciente (*last write wins* por hora del evento) y no el último en llegar.
* **Historial acotado:** `position_by_vessel_day` tiene un TTL de 3 días y compactación `TimeWindowCompactionStrategy` con ventanas de 1 día, la adecuada para series de tiempo que expiran. El historial largo vive en el lakehouse.
* **Valores crudos:** la capa de ingesta guarda los valores tal cual llegan (incluidos los centinela como `TrueHeading = 511`). La limpieza se hace en la capa analítica (Etapa 4), lo que permite mostrar la trazabilidad del dato.
* **Hallazgo: colisión de llaves.** En la primera prueba, 1 de 48,366 posiciones se perdió: dos mensajes distintos del mismo barco llegaron con menos de 1 microsegundo de diferencia y el tipo `timestamp` de Cassandra solo tiene milisegundos, así que el segundo sobrescribió al primero. Se corrigió agregando `event_nanos` (los nanosegundos restantes) a la llave. Tras el cambio se guardan las 48,366.

### 5.5 Control de accesos

* La autenticación está activada desde el arranque (`PasswordAuthenticator` y `CassandraAuthorizer`).
* El usuario por defecto `cassandra/cassandra` se deshabilita; se crea un superusuario propio, `ais_admin`.
* El keyspace `system_auth`, que guarda los usuarios, se replica 3 veces (por defecto era 1; si caía ese nodo nadie podría entrar).
* Las contraseñas se generan al azar con `setup_security.sh` y se guardan solo en `.env`, que está en `.gitignore`.
* Los puertos de Cassandra y de Spark solo escuchan en `127.0.0.1`.

| Rol | Permisos sobre el keyspace `ais` | Uso |
|---|---|---|
| `ais_admin` | Superusuario | Crear esquema y roles |
| `ais_ingest` | `SELECT`, `MODIFY` | Consumidor que escribe el stream |
| `ais_analyst` | `SELECT` | Spark y analistas (solo lectura) |

El script comprueba automáticamente que `ais_ingest` puede escribir, que `ais_analyst` puede leer pero recibe *Unauthorized* al escribir, y que el usuario por defecto ya no puede entrar. Las 4 pruebas pasaron.

### 5.6 Justificación según el teorema CAP

**Prioridad: disponibilidad y tolerancia a particiones (AP), con consistencia ajustable.**

* **Por qué disponibilidad:** AISStream no ofrece SLA ni reenvío de mensajes perdidos, y descarta mensajes si el consumidor es lento. Un mensaje que no se escribe a tiempo se pierde para siempre, así que la base de datos debe aceptar escrituras aun con un nodo caído o una partición de red.
* **Por qué la consistencia inmediata es secundaria:** cada posición reemplaza a la anterior del mismo barco. Si dos réplicas difieren por unos instantes, converge sola (resolución por hora del evento) y el impacto es una posición con segundos de retraso, no un dato incorrecto.
* **Ajuste por operación:** las escrituras y las lecturas puntuales usan `QUORUM`. Con réplica 3, `QUORUM` son 2 réplicas; como escritura (2) más lectura (2) es mayor que 3, una lectura siempre ve la última escritura confirmada. El clúster tolera la caída de **un** nodo sin perder disponibilidad. Si se cayeran más réplicas de un mismo dato, se puede bajar a `LOCAL_ONE` y aceptar consistencia eventual.
* **Qué se sacrifica:** consultas ad hoc y joins, que no son eficientes en Cassandra y se resuelven en Spark.

La capa analítica prioriza **consistencia** de lectura, porque Delta Lake ofrece transacciones ACID sobre los archivos.

### 5.7 Capa analítica

* Spark 3.5.7 en modo clúster (un *master* y un *worker* de 2 núcleos y 1.5 GB), con Delta Lake 3.2.0 y el conector de Cassandra 3.5.1 (compatible con Spark 3.5 y Cassandra 4.x/5.0).
* Spark se conecta con el rol de solo lectura `ais_analyst`: aunque el código analítico tenga un error, no puede modificar la base de ingesta.
* Arquitectura *medallion*: **Bronze** (copia fiel de lo ingestado, ya implementada), **Silver** (limpieza y normalización) y **Gold** (agregaciones para las consultas), estas dos últimas en la Etapa 4.
* Prueba de humo (`spark/jobs/smoke_test.py`): lee las tablas de Cassandra, escribe `position_by_vessel_day` como tabla Delta y la vuelve a leer. Resultado: 17,028 barcos en `vessel_latest` y 48,366 filas en el historial, que coinciden entre Cassandra y Delta.

### 5.8 Rendimiento preliminar de escritura

Con un solo cliente en una laptop y consistencia `QUORUM`, el cargador de prueba (`scripts/load_sample.py`) logró unas **5,000 a 7,000 escrituras por segundo** en las tablas de posiciones, contra las 93 por segundo que genera el stream (margen de unas 50 veces). Es una medición preliminar; la prueba de carga formal, sin pérdida de mensajes y con fallos inyectados, se hará en la Etapa 3.

### 5.9 Cómo levantar la infraestructura

```bash
cp .env.example .env
docker compose -f infra/cassandra/docker-compose.yml up -d
bash infra/cassandra/setup_security.sh
bash infra/cassandra/apply_schema.sh
uv run python scripts/capture.py 600
uv run python scripts/load_sample.py
docker compose --env-file .env -f infra/spark/docker-compose.yml up -d
bash spark/submit.sh smoke_test.py
```

Antes del primer comando, en `.env` hay que poner la llave `AISSTREAM_API_KEY`. El clúster de Cassandra tarda unos minutos porque los nodos arrancan en secuencia. Se necesitan unos 7 GB de memoria asignados a Docker.

### 5.10 Estructura del repositorio

| Ruta | Contenido |
|---|---|
| `infra/cassandra/` | `docker-compose.yml`, `schema.cql`, `setup_security.sh`, `apply_schema.sh` |
| `infra/spark/` | `docker-compose.yml` del clúster Spark |
| `spark/` | `submit.sh` y los jobs en `spark/jobs/` |
| `scripts/` | `capture.py` (captura del stream), `load_sample.py` (carga de prueba), `live_consumer.py` (consumidor en tiempo real), `verify_ingest.py` (verificación independiente), `load_test.py` y `run_benchmark.sh` (pruebas de carga) y `resilience_test.sh` (prueba de resiliencia) |
| `evidence/` | Registros de las pruebas de carga y de resiliencia |
| `samples/` | Mensajes reales de ejemplo |

## 6. Consumidor en tiempo real y persistencia desacoplada

### 6.1 Objetivo

Implementar un consumidor de eventos AIS en tiempo real que reciba los mensajes provenientes de AISStream mediante WebSocket y los almacene en Cassandra.

Para evitar que la recepción de mensajes dependa directamente de la velocidad de escritura de la base de datos, se implementó una arquitectura asíncrona basada en una cola (`asyncio.Queue`) y múltiples workers concurrentes.

El objetivo es desacoplar la recepción de eventos de su persistencia, permitiendo procesar varios mensajes simultáneamente y mantener métricas del proceso de ingesta.

### 6.2 Arquitectura del consumidor

La arquitectura implementada sigue el siguiente flujo:

```text
AISStream.io
     |
     | WebSocket
     v
Consumidor en tiempo real
(live_consumer.py)
     |
     v
asyncio.Queue
     |
     +----------+----------+
     |          |          |
     v          v          v
  Worker 1   Worker 2   Worker 3
     |          |          |
     +----------+----------+
                |
                v
          Cassandra 4.1
                |
                v
          ais.raw_events
```

Componentes:

| Componente | Función |
|---|---|
| AISStream WebSocket | Fuente de eventos AIS en tiempo real. |
| `live_consumer.py` | Recibe y procesa los mensajes provenientes del stream. |
| `asyncio.Queue` | Almacena temporalmente los mensajes recibidos antes de su persistencia. |
| Workers | Ejecutan escrituras concurrentes en Cassandra. |
| Cassandra | Almacena los eventos recibidos en la tabla `ais.raw_events`. |

La cantidad de workers es configurable mediante parámetros de ejecución.

### 6.3 Modelo de almacenamiento: `ais.raw_events`

Se creó una tabla adicional en el keyspace `ais` para almacenar los mensajes recibidos por el consumidor.

```sql
CREATE TABLE ais.raw_events (
    event_day date,
    event_hour timestamp,
    shard tinyint,
    event_id timeuuid,
    message_type text,
    mmsi bigint,
    payload text,
    received_at timestamp,
    PRIMARY KEY ((event_day, event_hour, shard), event_id)
) WITH CLUSTERING ORDER BY (event_id DESC);
```

**Descripción de los atributos:**

| Atributo | Tipo | Descripción |
|---|---|---|
| `event_day` | date | Día correspondiente al evento. |
| `event_hour` | timestamp | Hora utilizada para organizar los eventos. |
| `shard` | tinyint | Identificador utilizado para distribuir los registros entre particiones. |
| `event_id` | timeuuid | Identificador único del evento. |
| `message_type` | text | Tipo de mensaje AIS recibido. |
| `mmsi` | bigint | Identificador marítimo de la embarcación. |
| `payload` | text | Contenido JSON original del mensaje. |
| `received_at` | timestamp | Fecha y hora de recepción del mensaje. |

**Decisiones de diseño:**

- La clave de partición está compuesta por `event_day`, `event_hour` y `shard`, permitiendo distribuir los eventos por día, hora y partición.
- `event_id` funciona como clave de ordenamiento dentro de cada partición.
- Los registros se ordenan de forma descendente mediante `event_id DESC`.
- Se conserva el contenido original del mensaje en `payload`, manteniendo la información recibida para su posterior procesamiento analítico.

### 6.4 Seguridad y conexión con Cassandra

El consumidor utiliza la infraestructura Cassandra configurada en la Etapa 2.

Se mantienen los mecanismos de autenticación y autorización previamente implementados:

- Autenticación mediante `PasswordAuthenticator`.
- Autorización mediante `CassandraAuthorizer`.
- Usuario `ais_ingest` para las operaciones de ingesta.
- Usuario `ais_admin` para la administración y configuración del esquema.
- Credenciales almacenadas en `.env`, excluido del control de versiones mediante `.gitignore`.

El consumidor utiliza el usuario de ingesta para conectarse a Cassandra y almacenar los eventos en `ais.raw_events`.

### 6.5 Ejecución del consumidor

Para iniciar el consumidor se utiliza:

```bash
uv run python scripts/live_consumer.py --duration 60 --workers 4
```

Parámetros:

| Parámetro | Valor | Descripción |
|---|---|---|
| `--duration` | 60 | Duración solicitada de la recepción en segundos. |
| `--workers` | 4 | Número de workers concurrentes para procesar las escrituras. |

Durante la ejecución se muestran periódicamente las métricas de recepción, encolamiento, persistencia y errores.

Ejemplo:

```text
Conexión con Cassandra establecida.
Conectado a AISStream. Recibiendo mensajes...

Recibidos=541 | Encolados=541 | Guardados=540 | Fallidos=0 | En cola=1

Recibidos=1497 | Encolados=1497 | Guardados=1496 | Fallidos=0 | En cola=1

Recepción finalizada. Vaciando la cola...

========== RESUMEN ==========
Duración:       70.0 s
Recibidos:      3454
Encolados:      3454
Guardados:      3454
Fallidos:       0
Control:        0
Rendimiento:    49.3 escrituras/s
```

### 6.6 Métricas de ingesta

El consumidor registra las siguientes métricas:

| Métrica | Descripción |
|---|---|
| `Recibidos` | Cantidad de mensajes recibidos desde AISStream. |
| `Encolados` | Cantidad de mensajes agregados a la cola asíncrona. |
| `Guardados` | Cantidad de mensajes cuya escritura en Cassandra finalizó correctamente. |
| `Fallidos` | Cantidad de escrituras que no pudieron completarse correctamente. |
| `Control` | Mensajes de control del protocolo que no corresponden a eventos marítimos. |
| `En cola` | Cantidad de mensajes pendientes de procesamiento. |

También se calcula el rendimiento de escritura en mensajes por segundo.

La tasa de persistencia se puede expresar como:

\[
Persistence\ Rate =
\frac{Guardados}{Recibidos}\times100
\]

### 6.7 Resultados de la prueba funcional

Se realizó una prueba de recepción en tiempo real utilizando AISStream y cuatro workers concurrentes.

**Configuración de la prueba:**

| Parámetro | Valor |
|---|---|
| Fuente de datos | AISStream WebSocket |
| Duración solicitada | 60 segundos |
| Workers | 4 |
| Base de datos | Cassandra 4.1 |
| Tabla de destino | `ais.raw_events` |

**Resultados obtenidos:**

| Métrica | Resultado |
|---|---:|
| Duración total | 70.0 s |
| Mensajes recibidos | 3,454 |
| Mensajes encolados | 3,454 |
| Mensajes guardados | 3,454 |
| Escrituras fallidas | 0 |
| Mensajes de control | 0 |
| Mensajes pendientes al finalizar | 0 |
| Rendimiento | 49.3 escrituras/s |

**Análisis de resultados:**

- Se recibieron y encolaron 3,454 mensajes durante la prueba.
- Todos los mensajes encolados fueron procesados y guardados correctamente en Cassandra.
- No se registraron escrituras fallidas.
- Durante la recepción se observaron momentos con un mensaje pendiente en la cola, lo que indica que el procesamiento de las escrituras no siempre ocurre exactamente al mismo ritmo que la recepción.
- Al finalizar la recepción, el consumidor ejecutó el vaciado de la cola y completó las escrituras pendientes.

La tasa de persistencia reportada por el consumidor fue:

\[
Persistence\ Rate =
\frac{3454}{3454}\times100 = 100\%
\]

Por lo tanto, la prueba funcional terminó sin pérdidas reportadas por el consumidor.

### 6.8 Estado operativo: consultas puntuales de baja latencia

`raw_events` guarda el evento tal como llegó, pero está particionada por día, hora y shard: sirve para auditoría y para reprocesar, no para responder "¿dónde está el barco X ahora?". Por eso, además del evento crudo, el consumidor escribe cada mensaje en las tablas de estado operativo de la Etapa 2 (sección 5.4):

| Mensaje | Tablas donde se escribe |
|---|---|
| `PositionReport` | `raw_events`, `vessel_latest`, `position_by_vessel_day` |
| `ShipStaticData` | `raw_events`, `vessel_static` |

Las escrituras de un mismo evento se envían en paralelo y todas usan `LOCAL_QUORUM`. `vessel_latest` se escribe con `USING TIMESTAMP` igual a la hora del evento, de modo que un mensaje que llega desordenado no pisa a uno más reciente. Si a un mensaje le falta algún campo, el evento crudo se guarda igual y la fila derivada se contabiliza como `omitidos`.

Los mensajes de control (por ejemplo `SubscriptionConfirmation`) no son eventos: se cuentan en `Control` y no se guardan.

### 6.9 Verificación independiente de lo persistido

El contador `Guardados` lo calcula el propio consumidor, así que no basta como evidencia. `scripts/verify_ingest.py` lee Cassandra con el rol de solo lectura `ais_analyst`, recorre las particiones de `raw_events` y compara:

1. El total de eventos contra los que reportó el consumidor.
2. El estado en `vessel_latest` contra el último evento crudo de una muestra de 300 barcos.

```bash
uv run python scripts/verify_ingest.py --hours 2 --expected 10663
```

| Prueba | Esperado | En Cassandra | Resultado |
|---|---:|---:|---|
| Acumulado tras dos corridas del consumidor (3,369 + 7,294) | 10,663 | 10,663 (7,175 `PositionReport`, 3,487 `ShipStaticData`, 1 `SubscriptionConfirmation`) | Coincide |
| `vessel_latest` contra `raw_events` (300 barcos) | 300 | 300 coinciden, 0 ausentes, 0 con hora distinta | Coincide |

El `SubscriptionConfirmation` de ese conteo es de la versión anterior del consumidor, que lo guardaba como evento; ya se descarta como mensaje de control.

### 6.10 Pruebas de carga

El stream real entrega unos 50 a 90 mensajes por segundo, un volumen que no exige nada a la base. Para medir el margen, `scripts/load_test.py` reproduce los mensajes reales de `data/sample.jsonl` (57,112) a una tasa objetivo, con el mismo pipeline (cola acotada, workers y `LOCAL_QUORUM`). El evento crudo va a `ais.raw_events_loadtest` para no mezclar datos sintéticos con los reales; las tablas de estado operativo se escriben igual, y como las llaves se repiten con las de la muestra, esas escrituras son idempotentes. Al final se cuentan las filas con una lectura independiente.

```bash
uv run python scripts/load_test.py --rate 1000 --workers 8 --seconds 30
```

Cada evento incluye entre 2 y 3 escrituras (crudo y estado operativo). La latencia es el tiempo total de escritura de un evento.

**A) Variando la tasa de entrada (8 workers, 30 s por corrida)**

| Tasa objetivo | Enviados | Fallidos | Filas en Cassandra | Rendimiento | Latencia p50 / p95 / p99 |
|---:|---:|---:|---:|---:|---|
| 500/s | 15,000 | 0 | 15,000 | 500/s | 9.9 / 14.7 / 19.9 ms |
| 1,000/s | 30,000 | 0 | 30,000 | 730/s | 10.6 / 15.4 / 21.0 ms |
| 2,000/s | 60,000 | 0 | 60,000 | 691/s | 10.9 / 16.7 / 25.8 ms |
| 4,000/s | 120,000 | 0 | 120,000 | 658/s | 10.9 / 16.9 / 25.1 ms |

**B) Variando los workers (1,000 mensajes por segundo, 10 s por corrida)**

| Workers | Enviados | Fallidos | Filas en Cassandra | Rendimiento | Tiempo en vaciar | Cola máxima | Latencia p99 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 10,000 | 0 | 10,000 | 92/s | 108.7 s | 5,000 | 18.1 ms |
| 4 | 10,000 | 0 | 10,000 | 336/s | 29.8 s | 5,000 | 21.3 ms |
| 8 | 10,000 | 0 | 10,000 | 740/s | 13.5 s | 2,689 | 18.5 ms |
| 16 | 10,000 | 0 | 10,000 | 988/s | 10.1 s | 355 | 30.2 ms |

**Interpretación:**

- **Sin pérdida en ninguna corrida.** Se enviaron 225,000 mensajes en la parte A y 40,000 en la B; todos están en Cassandra.
- **El rendimiento escala con los workers**, a unos 85 a 90 mensajes por segundo por worker hasta 8 workers (con 16 baja a unos 62 por worker): cada worker espera la confirmación de `LOCAL_QUORUM` (unos 10 ms) antes de tomar el siguiente evento. Con 8 workers el techo medido es de unos 700 mensajes por segundo y con 16 se sostienen los 1,000.
- **Margen sobre el stream real.** Con los 4 workers por defecto el consumidor absorbe 336 mensajes por segundo, unas 3.6 veces el máximo observado del stream (93 por segundo). Con un solo worker (92 por segundo) el margen es casi nulo.
- **Contrapresión sin pérdida.** Cuando la entrada supera la capacidad, la cola acotada (5,000) se llena y el productor espera en lugar de descartar. Por eso la tasa de envío real baja (por ejemplo 683 por segundo contra 4,000 pedidos) sin perder mensajes.
- **La latencia por evento es estable** (p99 entre 18 y 30 ms) porque la cola absorbe la saturación y la base no se degrada.

**Límites de la prueba:** se hizo en una laptop, con los 4 nodos de Cassandra y el cliente compartiendo CPU y memoria. Es una medición de capacidad del pipeline completo (cliente Python más clúster), no el techo de Cassandra.

La evidencia está en `evidence/loadtest_*.log`.

### 6.11 Resiliencia ante la caída de un nodo

`scripts/resilience_test.sh` ejecuta el consumidor durante 180 s contra el stream real, detiene un nodo de Cassandra a los 40 s, lo reinicia a los 85 s y compara cuántos eventos recibió el consumidor contra cuántos quedaron en `raw_events`.

```bash
bash scripts/resilience_test.sh
```

| Momento | Estado del clúster (`nodetool status`) |
|---|---|
| Inicio | 4 nodos `UN` |
| t = 40 s: se detiene `ais-cassandra3` | 3 nodos `UN`, 1 `DN` |
| t = 85 s: se reinicia el nodo | 4 nodos `UN` en 7 s |

| Métrica | Resultado |
|---|---:|
| Eventos recibidos por el consumidor | 8,872 |
| Eventos nuevos en `raw_events` (lectura independiente) | 8,872 |
| Escrituras fallidas | 0 |
| Errores definitivos en el log | 0 |
| Reconexiones al WebSocket | 3 |
| Resultado | Sin pérdida |

**Por qué no se pierde nada:** el keyspace usa factor de replicación 3 y el consumidor escribe con `LOCAL_QUORUM`, que necesita 2 de las 3 réplicas. Con un nodo caído, siempre quedan al menos 2 réplicas vivas de cada dato, así que las escrituras siguen confirmándose sin intervención. Al volver, el nodo se reincorpora solo al clúster (Cassandra le reenvía lo que se perdió mediante *hinted handoff*).

**Reconexión al WebSocket:** en esta corrida AISStream tardó en responder al abrir la conexión y el handshake expiró tres veces. El consumidor lo reintentó con espera creciente (1, 2 y 4 s) y continuó sin intervención. Esta caída del origen se detectó gracias a la prueba y se corrigió en `live_consumer.py` (un fallo de conexión ahora se reintenta, y no detiene el proceso).

**Límite de la prueba:** se tumbó un solo nodo. Con este factor de replicación y `LOCAL_QUORUM`, la caída simultánea de dos nodos que compartan réplicas sí bloquearía las escrituras de esas particiones; no se probó.

### 6.12 Conclusiones de la etapa

Se implementó y validó el consumidor de eventos AIS en tiempo real con persistencia desacoplada en Cassandra:

- **Estado de verdad operativa:** el consumidor mantiene `vessel_latest`, `position_by_vessel_day` y `vessel_static` además del evento crudo, y la lectura independiente confirma que el estado actual coincide con el último evento recibido (300 de 300 barcos).
- **Garantía de caudal:** 265,000 mensajes en las pruebas de carga, hasta 4,000 por segundo pedidos, sin perder ninguno. La capacidad escala con los workers y con los 4 por defecto hay un margen de 3.6 veces sobre el stream real.
- **Resiliencia:** con un nodo caído durante la ingesta, 8,872 de 8,872 eventos persistieron, el nodo se reincorporó en 7 s y el consumidor se recuperó solo de las caídas del WebSocket.

## 7. Capa analítica y arquitectura Medallion (Spark + Delta Lake)

### 7.1 Objetivo

Implementar el pipeline de procesamiento batch en Apache Spark 3.5.7 con almacenamiento transaccional en Delta Lake 3.2.0, estructurado bajo una arquitectura **Medallion** de tres capas (**Bronze**, **Silver** y **Gold**).

El propósito es extraer los datos persistidos en Cassandra mediante el rol de solo lectura `ais_analyst`, depurar anomalías de los transpondedores AIS, enriquecer los eventos con catálogos marítimos de referencia y generar tablas analíticas agregadas listas para su consumo en la Etapa 5.

### 7.2 Flujo del pipeline Medallion

```text
Cassandra 4.1 (ais_analyst)               Catálogos CSV (/reference)
  ├── position_by_vessel_day                 ├── mid_countries.csv
  └── vessel_static                          ├── ship_types.csv
         │                                   ├── navigational_status.csv
         ▼                                   ├── ports_unlocode.csv
  [01_bronze_ingest.py]                      └── maritime_zones.csv
         │                                              │
         ▼                                              │
   Capa BRONZE (/lake/bronze/)                          │
   (Réplica cruda en Delta Lake)                        │
         │                                              │
         ▼                                              │
  [02_silver_transform.py]                              │
         │                                              │
         ▼                                              │
   Capa SILVER (/lake/silver/)                          │
   (Limpieza, deduplicación y normalización)            │
         │                                              │
         └──────────────────────┬───────────────────────┘
                                │
                                ▼
                     [03_gold_analytics.py]
                                │
                                ▼
                   Capa GOLD (/lake/gold/)
                     ├── enriched_events
                     ├── routes_and_destinations
                     └── cargo_traffic_summary
```

### 7.3 Descripción de las capas y jobs

#### Capa Bronze (`spark/jobs/01_bronze_ingest.py`)

Ingesta las tablas operativas `ais.position_by_vessel_day` y `ais.vessel_static` desde Cassandra y las persiste sin alteraciones de negocio en formato Delta Lake (`/lake/bronze/`), añadiendo únicamente la marca de tiempo de auditoría `bronze_ingested_at`.

#### Capa Silver (`spark/jobs/02_silver_transform.py`)

Aplica reglas de calidad de datos, deduplicación y estandarización sobre los datos crudos, escribiendo en `/lake/silver/positions` (particionado por `event_date`) y `/lake/silver/vessel_static`:

| **Tabla Silver** | **Reglas de limpieza y transformación aplicadas** |
|---|---|
| `positions` | Filtrado de MMSI válidos (9 dígitos: `100000000`–`999999999`), deduplicación por `(mmsi, event_time, event_nanos)`, reemplazo de valores centinela AIS por `NULL` (`sog >= 102.3`, `cog >= 360.0`, `true_heading >= 360`, `rate_of_turn == -128`), validación de coordenadas (`lat` en `[-90, 90]`, `lon` en `[-180, 180]`) y extracción de `event_date` y `event_hour`. |
| `vessel_static` | Filtrado de MMSI válidos, selección del último registro por embarcación (`updated_at DESC`), limpieza de cadenas vacías en `name` y `call_sign`, validación de `imo_number > 0`, cálculo de eslora (`dim_a + dim_b`) y manga (`dim_c + dim_d`), validación de calado (`max_draught` en `(0, 30]`), normalización de texto en `destination` y validación de fecha/hora de ETA. |

#### Capa Gold (`spark/jobs/03_gold_analytics.py`)

Cruza las tablas Silver con los 5 catálogos estáticos montados en `/reference` (`mid_countries.csv`, `ship_types.csv`, `navigational_status.csv`, `ports_unlocode.csv` y `maritime_zones.csv`) para construir tres productos analíticos en `/lake/gold/`:

| **Tabla Gold** | **Granularidad** | **Contenido principal** |
|---|---|---|
| `enriched_events` | Evento de posición | Posiciones limpias enriquecidas con país de bandera (derivado de los primeros 3 dígitos del MMSI / código MID), categoría y descripción del tipo de buque, estado de navegación legible, puerto de destino homologado (UN/LOCODE y país) y zona marítima geográfica. |
| `routes_and_destinations` | `(maritime_zone, normalized_destination, cargo_category)` | Conteo de embarcaciones únicas, reportes de posición, velocidad promedio (`sog`), calado promedio y eslora promedio por ruta y puerto de destino. |
| `cargo_traffic_summary` | `(cargo_category, flag_country, maritime_zone, event_date, event_hour)` | Métricas horarias de tráfico marítimo: embarcaciones activas, total de reportes, velocidad promedio y máxima, y calado promedio por tipo de carga y región. |

### 7.4 Resultados de ejecución

Con el conjunto de datos de muestra cargado en Cassandra (3,019 reportes de posición y 943 registros estáticos), la ejecución completa del orquestador `spark/run_etapa4.sh` produjo los siguientes resultados:

| **Capa** | **Tabla Delta** | **Registros generados** | **Observaciones** |
|---|---|---:|---|
| **Bronze** | `position_by_vessel_day` | 3,019 | Ingesta íntegra desde Cassandra. |
| **Bronze** | `vessel_static` | 943 | Ingesta íntegra desde Cassandra. |
| **Silver** | `positions` | 3,018 | 1 registro descartado por coordenadas/centinela inválido. |
| **Silver** | `vessel_static` | 943 | Embarcaciones únicas deduplicadas y normalizadas. |
| **Gold** | `enriched_events` | 3,018 | Eventos cruzados con los 5 catálogos de referencia. |
| **Gold** | `routes_and_destinations` | 152 | Rutas y puertos normalizados (ej. `DEHAM`, `NLRTM`). |
| **Gold** | `cargo_traffic_summary` | 90 | Agregaciones horarias por zona marítima y tipo de carga. |

> **Nota:** Los eventos cuya embarcación aún no había transmitido un mensaje estático Tipo 5 dentro de la ventana de captura se clasifican como `Sin datos estáticos`, preservando la integridad del conteo de tráfico.

### 7.5 Ejecución del pipeline y consideraciones multiplataforma (macOS / Linux)

#### Consideraciones para entornos macOS (Apple Silicon / Intel)

- **Arquitectura multiplataforma:** La imagen oficial `apache/spark:3.5.7-scala2.12-java17-python3-ubuntu` soporta de forma nativa tanto `linux/amd64` como `linux/arm64` (Apple Silicon M1–M4), por lo que no requiere emulación ni ajustes en el `docker-compose.yml`.
- **Asignación de memoria en Docker Desktop:** Dado que coexisten 4 contenedores de Cassandra y 2 de Spark, se recomienda asignar al menos **6 GB a 8 GB de RAM** en *Docker Desktop → Settings → Resources → Memory* para evitar terminaciones por falta de memoria (*OOM*).
- **Permisos de volúmenes locales (VirtioFS / Linux):** El contenedor de Spark ejecuta internamente bajo el usuario `spark` (UID `185`). Si Docker crea automáticamente el directorio `data/lake` al montar el volumen, lo hará con permisos restringidos que provocan errores `Mkdirs failed`. Es necesario crear la estructura previamente con permisos abiertos.

#### Comandos de ejecución

```bash
# 1. Preparar directorios locales del Lakehouse con permisos de escritura
mkdir -p data/lake/bronze data/lake/silver data/lake/gold
chmod -R 777 data/lake

# 2. Levantar el clúster de Apache Spark (Master + Worker)
docker compose --env-file .env -f infra/spark/docker-compose.yml up -d

# 3. Ejecutar el pipeline completo (Bronze -> Silver -> Gold)
chmod +x spark/submit.sh spark/run_etapa4.sh
bash spark/run_etapa4.sh
```

### 7.6 Control de versiones y compatibilidad con la Etapa 5

- **Exclusión de artefactos pesados:** El directorio `data/lake/` (archivos `.parquet` y registros `_delta_log/`) está excluido en `.gitignore`. En el repositorio se versionan únicamente los jobs (`spark/jobs/`), los scripts de ejecución (`spark/*.sh`), la definición del clúster (`infra/spark/docker-compose.yml`) y los catálogos maestros (`data/reference/`), permitiendo reproducir el lakehouse desde cero en cualquier equipo.
- **Consumo en la Etapa 5:** Las tablas generadas en `data/lake/gold/` funcionan como capa de servicio (*serving layer*) desacoplada de Spark: pueden consultarse directamente desde Python mediante las librerías `deltalake` o `duckdb` para alimentar dashboards interactivos o APIs REST sin necesidad de mantener el clúster Spark activo durante la visualización.

### 7.7 Conclusiones de la etapa

- **Arquitectura Medallion operativa:** Se consolidó el flujo completo desde la base operativa en Cassandra hasta tablas analíticas en Delta Lake con garantías ACID.
- **Calidad y enriquecimiento semántico:** La capa Silver aisló los valores centinela propios del protocolo AIS, mientras que la capa Gold transformó códigos numéricos y texto libre en dimensiones analíticas legibles (países, puertos UN/LOCODE, tipos de carga y zonas marítimas).
- **Portabilidad entre sistemas:** La configuración de volúmenes, caché de dependencias Ivy (`/tmp/ivy`) y permisos locales permite ejecutar el pipeline de forma idéntica en Linux y macOS.

## 8. Consultas analíticas sobre la capa Gold (Etapa 5 — Parte 1)

### 8.1 Objetivo

Validar el consumo analítico de la capa Gold (`data/lake/gold/`) de forma desacoplada —sin necesidad de mantener el clúster de Spark ni Cassandra encendidos— respondiendo con datos reales las **7 preguntas clave** definidas para el proyecto.

Para ello se implementó el script `scripts/analytics_queries.py` utilizando **DuckDB** (`delta_scan`), lo que permite consultar las tablas Delta Lake locales directamente en milisegundos y de forma idéntica en **Linux** y **macOS**.

### 8.2 Preguntas clave y ejecución

El script responde las siguientes 7 preguntas sobre `enriched_events`, `routes_and_destinations` y `cargo_traffic_summary`:

1. ¿Cuáles son los principales puertos de destino (homologados con su código UN/LOCODE y país) y hacia qué regiones se dirigen las embarcaciones?
2. ¿Qué características físicas (eslora y calado promedio) y qué velocidad promedio (`sog`) tienen los buques que operan en cada ruta y zona marítima?
3. ¿Cómo se distribuye el tráfico marítimo por categoría de embarcación/carga?
4. ¿Qué países de bandera (derivados del prefijo MID del MMSI) y qué zonas marítimas concentran mayor cantidad de embarcaciones activas y reportes por hora?
5. ¿Cuáles son las velocidades promedio y máximas por región y tipo de buque?
6. ¿Dónde se encuentra cada barco, qué estado de navegación reporta en lenguaje legible y cómo se cruzan sus datos dinámicos con su información estática y los 5 catálogos de referencia?
7. ¿Qué proporción de datos logra enriquecerse completamente frente a los eventos que aún no tienen mensaje estático Tipo 5 (`Sin datos estáticos`)?

**Ejecución:**

```bash
uv run python scripts/analytics_queries.py
```

### 8.3 Resultados obtenidos

#### 1. Principales puertos de destino homologados (UN/LOCODE)

| Destino normalizado | UN/LOCODE | País | Zona marítima | Barcos únicos | Reportes |
| --- | --- | --- | --- | ---: | ---: |
| Port of Hamburg | DEHAM | Germany | Océano Abierto / Otras Zonas | 7 | 7 |
| Port of Rotterdam | NLRTM | Netherlands | Mar del Norte y Canal de la Mancha | 5 | 5 |
| Port of Antwerp-Bruges | BEANR | Belgium | Mar del Norte y Canal de la Mancha | 11 | 2 |

#### 2. Características físicas y velocidad promedio por zona y categoría

| Zona marítima | Categoría | Eslora prom. (m) | Calado prom. (m) | Vel. prom. (nudos) | Barcos únicos |
| --- | --- | ---: | ---: | ---: | ---: |
| Mar del Norte y Canal de la Mancha | No especificado | 79.09 | 3.54 | 0.73 | 23 |
| Mar del Norte y Canal de la Mancha | Carga | 98.76 | 3.59 | 1.22 | 17 |
| Océano Abierto / Otras Zonas | Servicio y Remolque | 20.92 | 3.72 | 1.40 | 14 |
| Océano Abierto / Otras Zonas | Carga | 132.08 | 5.81 | 1.40 | 13 |
| Mar del Norte y Canal de la Mancha | Servicio y Remolque | 29.65 | 5.21 | 0.00 | 11 |
| Mar Mediterráneo y Estrecho de Gibraltar | Recreo y Vela | 55.94 | 3.58 | 0.00 | 10 |
| Mar del Norte y Canal de la Mancha | Tanquero | 89.11 | 3.96 | 4.49 | 10 |
| Mar Mediterráneo y Estrecho de Gibraltar | Carga | 227.40 | 8.38 | 3.50 | 5 |
| Mar Mediterráneo y Estrecho de Gibraltar | Pasajeros | 225.00 | 6.73 | 7.05 | 4 |

**Observación:** Las embarcaciones de Carga y Pasajeros en el Mar Mediterráneo registran las mayores dimensiones promedio del lote analizado: 227.40 m y 225.00 m de eslora, respectivamente.

#### 3. Distribución del tráfico por categoría de carga

| Categoría | Barcos únicos | Total reportes | % de reportes |
| --- | ---: | ---: | ---: |
| Sin datos estáticos | 2,661 | 2,816 | 93.31% |
| No especificado | 43 | 44 | 1.46% |
| Carga | 39 | 41 | 1.36% |
| Servicio y Remolque | 35 | 39 | 1.29% |
| Pasajeros | 27 | 30 | 0.99% |
| Tanquero | 14 | 16 | 0.53% |
| Recreo y Vela | 15 | 16 | 0.53% |
| Pesca | 14 | 14 | 0.46% |
| Militar y Oficial | 2 | 2 | 0.07% |

#### 4. Zonas marítimas y banderas con mayor tráfico

| País de bandera (MID) | Zona marítima | Barcos únicos | Total reportes |
| --- | --- | ---: | ---: |
| Desconocido | Mar del Norte y Canal de la Mancha | 1,143 | 1,212 |
| Desconocido | Océano Abierto / Otras Zonas | 1,033 | 1,097 |
| Desconocido | Mar Mediterráneo y Estrecho de Gibraltar | 272 | 283 |
| Desconocido | Golfo de México y Caribe Norte | 129 | 137 |
| Netherlands | Mar del Norte y Canal de la Mancha | 44 | 47 |
| Desconocido | Estrecho de Malaca y Singapur | 41 | 42 |
| Desconocido | Costa Oeste EE.UU. (California) | 36 | 38 |
| United States | Océano Abierto / Otras Zonas | 13 | 14 |

#### 5. Velocidades promedio y máximas destacadas

| Zona marítima | Categoría | Vel. promedio (nudos) | Vel. máxima (nudos) |
| --- | --- | ---: | ---: |
| Océano Abierto / Otras Zonas | Sin datos estáticos | 2.79 | 28.7 |
| Mar del Norte y Canal de la Mancha | Sin datos estáticos | 2.06 | 28.3 |
| Mar Mediterráneo y Estrecho de Gibraltar | Pasajeros | 9.40 | 22.9 |
| Océano Abierto / Otras Zonas | Pasajeros | 4.76 | 18.6 |
| Costa Oeste EE.UU. (California) | Pasajeros | 17.60 | 17.6 |
| Mar del Norte y Canal de la Mancha | Tanquero | 5.26 | 14.4 |
| Océano Abierto / Otras Zonas | Pesca | 5.49 | 12.7 |

#### 6. Muestra de eventos enriquecidos (`enriched_events`)

| MMSI | Embarcación | Bandera | Categoría | Estado de navegación | Zona marítima | SOG (nudos) | Destino |
| --- | --- | --- | --- | --- | --- | ---: | --- |
| 245885000 | OL-2 DE VOLHARDING | Otro / No catalogado | Pesca | Pescando | Mar del Norte y Canal de la Mancha | 2.7 | LAUWERSOOG |
| 255915811 | POLSTEAM INSKO | Otro / No catalogado | Carga | Fondeado | Océano Abierto / Otras Zonas | 0.0 | CA MTR |
| 367483830 | LYNNE MORAN | United States | No especificado | Navegando a motor | Océano Abierto / Otras Zonas | 8.7 | BALTIMORE MD |
| 211211490 | GERMAN WARSHIP | Germany | Militar y Oficial | Navegando a motor | Océano Abierto / Otras Zonas | 0.0 | Sin destino |
| 219024194 | NH SERVER | Denmark | Servicio y Remolque | Maniobra restringida | Océano Abierto / Otras Zonas | 7.2 | FOKVI |

#### 7. Cobertura de enriquecimiento estático

| Estado de cobertura | Eventos | Porcentaje |
| --- | ---: | ---: |
| Sin datos estáticos (solo Posición) | 2,816 | 93.31% |
| Enriquecido completo (Posición + Estático) | 202 | 6.69% |

**Observación:** La proporción de eventos `Sin datos estáticos` responde a la naturaleza del protocolo AIS: los mensajes de posición (Tipos 1/2/3) se emiten cada pocos segundos, mientras que los datos estáticos (Tipo 5) se transmiten cada 6 minutos.

### 8.4 Trazabilidad del dato (Data Lineage)

| Etapa / Capa | Almacenamiento | Volumen de muestra | Transformación aplicada |
| --- | --- | --- | --- |
| Ingesta | Cassandra (`position_by_vessel_day` / `vessel_static`) | 3,019 pos. / 943 est. | Escritura en vivo con `LOCAL_QUORUM`. |
| Bronze | Delta Lake (`/lake/bronze/`) | 3,019 pos. / 943 est. | Réplica cruda con marca `bronze_ingested_at`. |
| Silver | Delta Lake (`/lake/silver/`) | 3,018 pos. / 943 est. | Limpieza de centinelas AIS, deduplicación y validación (1 registro descartado). |
| Gold | Delta Lake (`/lake/gold/enriched_events`) | 3,018 eventos | Cruce con 5 catálogos CSV (202 enriquecidos completos, 2,816 solo posición). |
| Consumo | DuckDB (`scripts/analytics_queries.py`) | 100% de Gold | Consultas analíticas sin clúster Spark activo. |

## 9. Interfaz visual interactiva — Streamlit (Etapa 5 — Parte 2)

### 9.1 Objetivo y arquitectura

Se implementó un dashboard web interactivo con **Streamlit** y **Plotly** (`dashboard/app.py`) que unifica el consumo de las dos capas de la arquitectura:

- **En vivo (Cassandra — Speed Layer):** consulta `ais.vessel_latest` directamente usando las credenciales configuradas en `.env`, mostrando eventos nuevos de la sesión, fecha del último evento recibido (UTC), mapa interactivo y tabla de últimos registros con auto-refresh configurable.
- **Histórico / Analítica (Delta Lake Gold + DuckDB — Batch Layer):** lee `data/lake/gold/` mediante DuckDB sin necesidad de mantener Docker encendido, con filtros por zona marítima y categoría de carga, KPIs globales, mapa geográfico y gráficas de distribución.

### 9.2 Ejecución de la interfaz

1. **Instalar dependencias (si es la primera vez):**

   ```bash
   uv sync
   ```

2. **Iniciar el dashboard:**

   ```bash
   uv run streamlit run dashboard/app.py
   ```

3. **Abrir la interfaz:**

   Abrir en el navegador la URL local indicada en terminal (por defecto **`http://localhost:8501`**).

> **Nota:** La pestaña **Histórico / Analítica (Gold)** funciona al 100 % con los datos locales aunque Cassandra y Spark estén apagados.

### 9.3 Control de servicios y monitoreo (En vivo y Batch)

La barra lateral (**Control del Pipeline**) detecta automáticamente si los servicios están activos y permite operar el flujo desde la interfaz:

- **Ingesta en vivo (AISStream → Cassandra):**
  1. Encender Cassandra en una terminal:

     ```bash
     docker compose -f infra/cassandra/docker-compose.yml start
     ```

  2. Recargar el navegador (`F5`): el indicador **Cassandra (`:9042`)** cambiará a `ACTIVO`.
  3. Elegir un intervalo en **Auto-refresh en vivo (seg)** (p. ej. `3` o `5` seg) y presionar **`▶ Iniciar ingesta`**.
  4. El dashboard lanza `scripts/live_consumer.py` en segundo plano (configurado con `--duration 3600` para captura continua de hasta 1 hora) y puede detenerse en cualquier momento con **`⏹ Detener ingesta`**.

- **Reprocesamiento Batch (Medallion: Bronze → Silver → Gold):**
  1. Encender el clúster de Spark en una terminal:

     ```bash
     docker compose --env-file .env -f infra/spark/docker-compose.yml start
     ```

  2. Recargar el navegador (`F5`): el indicador **Spark Master** cambiará a `ACTIVO`.
  3. Presionar **`🔄 Actualizar capa Gold (Spark)`** para ejecutar `spark/run_etapa4.sh`. El proceso completo tarda aproximadamente **1 a 3.5 minutos**.
  4. **Monitoreo de Spark:** el progreso y estado de los jobs (`01-BronzeIngest`, `02-SilverTransform`, `03-GoldAnalytics`) puede seguirse en tiempo real en la Spark Web UI: **`http://localhost:8080`**.

> **Nota sobre la actualización de Gold:** el pipeline de Spark reprocesa una foto (*snapshot*) actual de Cassandra en modo `overwrite` para evitar duplicados al re-ejecutar el botón durante demostraciones.

### 9.4 Cierre de la interfaz y apagado de servicios

Para cerrar el entorno de forma limpia y evitar procesos en segundo plano o consumo innecesario de RAM:

1. **Detener la ingesta en vivo (si está activa):** en la barra lateral del dashboard, presionar **`⏹ Detener ingesta`** antes de cerrar el servidor web para evitar que `scripts/live_consumer.py` siga ejecutándose en segundo plano.
2. **Cerrar el servidor de Streamlit:** en la terminal donde se ejecutó el dashboard, presionar **`Ctrl + C`**. La terminal devolverá el prompt normal y `http://localhost:8501` dejará de responder.
3. **Detener los contenedores de Cassandra y Spark (opcional):** una vez cerrado Streamlit, apagar los servicios de Docker:

```bash
docker compose -f infra/cassandra/docker-compose.yml stop
docker compose --env-file .env -f infra/spark/docker-compose.yml stop
```