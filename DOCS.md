# Deco X10 Presence

Publica en Home Assistant los dispositivos conectados a tu TP-Link Deco X10 (vía MQTT Discovery):
presencia (`device_tracker`), estado del enlace, red, banda, nodo Deco, recepción (RX) y transmisión (TX).

## Requisitos
- Integración **MQTT** y el add-on/app **Mosquitto broker** instalados.
- IP del Deco principal y contraseña de administración (la misma que usas en la app Deco / TP-Link ID).

## Configuración
No hay que editar nada en la pestaña Configuración de Home Assistant: la app lo pide en su propia pantalla
la primera vez que la abres (y después en la pestaña **Ajustes**).

| Campo | Descripción |
|---|---|
| IP del Deco principal | Por ejemplo `192.168.0.1` |
| Contraseña de administración | La de la app Deco (TP-Link ID) o la local del Deco |
| Intervalo de escaneo | Segundos entre consultas (30 por defecto) |
| Retraso «fuera de casa» | Segundos desconectado antes de pasar a `not_home` (120 por defecto) |
| Nombres de WiFi (opcional) | Se muestran en lugar de «Principal / Invitados / IoT» |
| Prefijo MQTT Discovery | `homeassistant` salvo que lo hayas cambiado |

El botón **Probar conexión** comprueba IP y contraseña sin guardar nada. Los datos se guardan en el almacenamiento
privado de la app. Las credenciales de MQTT las obtiene sola del broker de Home Assistant.

## Uso
1. Arranca la app y ábrela desde la barra lateral («Deco X10»).
2. Paso 1: rellena IP y contraseña del Deco. Paso 2: elige qué dispositivos quieres en Home Assistant.
3. Pestaña **Dispositivos**: todo lo que ve el Deco, con enlace, red, RX/TX y si ya está en HA.
4. Pestaña **Elegir para Home Assistant** + botón **Reescanear**: añade o quita dispositivos y cambia su nombre.
   Los nuevos aparecen arriba con la etiqueta «Nuevo». Si desmarcas uno, sus entidades se eliminan de HA.

## Entidades por dispositivo
`device_tracker` (home / not_home), `binary_sensor` Enlace, sensores Red, Conexión, Nodo Deco,
Recepción (RX), Transmisión (TX) e IP. El `device_tracker` incluye además todo como atributos.

## Notas
- RX/TX son el **tráfico actual** (kB/s) que informa el Deco, no la velocidad de negociación del enlace WiFi (el Deco no la expone).
- Algunos firmwares del Deco solo admiten una sesión de administración a la vez: si la app móvil del Deco
  te cierra sesión o viceversa, sube `scan_interval`.
