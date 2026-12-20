# Deco X10 Presence para Home Assistant

[![Añadir repositorio a mi Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FTU_USUARIO%2Fha-deco-x10)

App (add-on) para Home Assistant que lee los dispositivos conectados a tu **TP-Link Deco X10** y los publica como entidades: presencia (`device_tracker`), estado del enlace, red, banda, nodo Deco y tráfico de recepción y transmisión. Sirve, por ejemplo, para saber si un móvil está en casa.

> **Estado:** experimental. Usa la API local no oficial del Deco. Si algo falla con tu modelo o firmware, abre un *issue* con el log de la app.

## Qué hace

- **Asistente inicial en pantalla:** al abrirla por primera vez te pide la IP y la contraseña del Deco (con botón **Probar conexión**) y después qué dispositivos quieres ver en Home Assistant.
- **Pestaña Dispositivos:** todo lo que ve el Deco, con estado del enlace, red, banda, nodo, RX, TX, IP y si ya está en Home Assistant.
- **Pestaña Elegir para Home Assistant:** botón **Reescanear**, selección de dispositivos y nombre personalizado. Los dispositivos nuevos aparecen arriba con la etiqueta «Nuevo». Los ya publicados se marcan como «En Home Assistant». Si ya existe un `device_tracker` con la misma MAC de otra integración, se indica.
- **Pestaña Ajustes:** cambia IP, contraseña, intervalo de escaneo y demás sin reiniciar.
- **Presencia sin falsos «fuera de casa»:** un dispositivo pasa a `not_home` solo tras estar desconectado un tiempo configurable (120 s por defecto).

## Instalación

1. Pulsa el botón de arriba, o en Home Assistant ve a **Ajustes → Add-ons (Apps) → Tienda → ⋮ → Repositorios** y añade:
   ```
   https://github.com/TU_USUARIO/ha-deco-x10
   ```
2. Instala **Deco X10 Presence** desde la tienda e inícialo.
3. Ábrelo desde la barra lateral (**Deco X10**) y sigue el asistente.

### Requisitos

- Home Assistant con Supervisor (Home Assistant OS o Supervised).
- App **Mosquitto broker** y la integración **MQTT** instaladas. La app obtiene sola las credenciales de MQTT.
- Home Assistant en una red desde la que se pueda llegar a la IP del Deco principal.
- Contraseña de administración del Deco: la misma que usas en la app Deco (TP-Link ID). Si falla, prueba la contraseña local del Deco.

## Entidades creadas

Cada dispositivo que elijas aparece como un dispositivo de Home Assistant con:

| Entidad | Tipo | Valor |
|---|---|---|
| Presencia | `device_tracker` | `home` / `not_home` |
| Enlace | `binary_sensor` | Conectado o desconectado |
| Red | `sensor` | Nombre de tu WiFi, o Principal / Invitados / IoT |
| Conexión | `sensor` | 2.4 GHz, 5 GHz o cable |
| Nodo Deco | `sensor` | Nodo al que está conectado |
| Recepción (RX) | `sensor` | Tráfico de bajada, en kB/s |
| Transmisión (TX) | `sensor` | Tráfico de subida, en kB/s |
| IP | `sensor` | Dirección IP (diagnóstico) |

Si desmarcas un dispositivo, sus entidades se eliminan de Home Assistant.

## Ajustes

| Campo | Por defecto | Para qué sirve |
|---|---|---|
| IP del Deco principal | — | Dirección del Deco conectado al router |
| Contraseña de administración | — | Se guarda en el almacenamiento privado de la app |
| Intervalo de escaneo | 30 s | Cada cuánto se consulta al Deco |
| Retraso «fuera de casa» | 120 s | Tiempo desconectado antes de pasar a `not_home` |
| Nombres de WiFi | vacío | Opcional: muestra tu SSID en lugar de Principal / Invitados / IoT |
| Prefijo MQTT Discovery | `homeassistant` | Cámbialo solo si lo modificaste en Home Assistant |

## Limitaciones

- RX y TX son el **tráfico actual** que informa el Deco, no la velocidad de negociación del enlace WiFi, que el Deco no expone.
- El Deco solo indica si el dispositivo está en la red Principal, Invitados o IoT. El nombre del WiFi lo pones tú en Ajustes.
- Algunos firmwares solo admiten una sesión de administración a la vez. Si la app móvil del Deco te cierra la sesión, o al revés, sube el intervalo de escaneo.
- Funciona con un Deco principal. Si usas varios nodos, el nodo de cada cliente se muestra con el nombre que le diste en la app Deco.

## Solución de problemas

| Síntoma | Qué revisar |
|---|---|
| «No se pudo conectar» al probar | IP correcta, misma red que Home Assistant, contraseña correcta |
| No aparecen entidades | Mosquitto y la integración MQTT activas. Indicador «MQTT conectado» en la cabecera de la app |
| El móvil pasa a `not_home` estando en casa | Sube el retraso «fuera de casa». Desactiva la dirección MAC privada del WiFi en el móvil para esa red, o usa la MAC que ve el Deco |
| Entidades duplicadas | Ya tienes el mismo dispositivo en otra integración. La app lo indica como «Ya en HA (otra integración)» |

Para depurar, abre la pestaña **Registro** de la app en Home Assistant y adjunta el log en tu *issue*, sin la contraseña.

## Estructura del repositorio

```
repository.yaml            Metadatos del repositorio de apps
deco_x10_presence/
  config.yaml              Definición de la app
  Dockerfile, run.sh
  DOCS.md                  Documentación que se ve dentro de Home Assistant
  app/
    main.py                API y lógica (Flask)
    deco_api.py            Cliente de la API local del Deco
    mqtt_publisher.py      MQTT Discovery
    store.py               Selección de dispositivos persistente
    static/index.html      Interfaz (Ingress)
```

## Aviso

Proyecto independiente, sin relación con TP-Link ni con Home Assistant. Se ofrece tal cual y sin garantías.

## Licencia

MIT. Añade un archivo `LICENSE` con tu nombre antes de publicar.
