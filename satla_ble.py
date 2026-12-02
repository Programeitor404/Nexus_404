"""
satla_ble.py — Conexión BLE con el hub Pybricks (SATLA) usando Bleak.

Corre un bucle asyncio en un hilo aparte para no bloquear tkinter.

Hacia el hub:   hub.enviar("START")          (seguro desde cualquier hilo)
Desde el hub:   hub.eventos (queue.Queue) con tuplas:
    ("conexion", "buscando" | "conectado" | "desconectado")
    ("linea", "ST RUN")        # cada línea que el hub imprime con print()
    ("error", "texto")

Prueba rápida sin GUI:   python satla_ble.py [NOMBRE_HUB]
(escribe comandos como START, STOP, GET, PING y ve las respuestas)
"""

import asyncio
import queue
import threading

from bleak import BleakClient, BleakScanner

# Característica de comandos/eventos del servicio Pybricks.
UUID_PYBRICKS_CHAR = "c5f50002-8280-46da-89f4-6d8051e4aeef"
CMD_WRITE_STDIN = 0x06      # prefijo para escribir en el stdin del hub
EVT_WRITE_STDOUT = 0x01     # prefijo de las notificaciones con la salida del hub
TAMANO_TROZO = 19           # carga útil por escritura (MTU 23 - 3 - 1)


class HubBLE:
    def __init__(self, nombre_hub):
        self.nombre_hub = nombre_hub
        self.eventos = queue.Queue()
        self._hilo = threading.Thread(target=self._ejecutar, daemon=True)
        self._listo = threading.Event()   # el bucle asyncio ya existe
        self._loop = None
        self._cerrar = None               # asyncio.Event (se crea dentro del hilo)
        self._lock_tx = None              # evita mezclar trozos de dos comandos
        self._cliente = None
        self._rx = b""                    # búfer de recepción (las líneas llegan partidas)

    # ------------------------------------------------------------ API pública
    def iniciar(self):
        self._hilo.start()
        self._listo.wait()

    def enviar(self, texto, esperar=None):
        """Envía una línea de comando al hub. Si esperar=segundos, bloquea hasta enviarla."""
        if self._loop is None:
            return
        futuro = asyncio.run_coroutine_threadsafe(self._enviar(texto), self._loop)
        if esperar:
            try:
                futuro.result(timeout=esperar)
            except Exception:
                pass

    def detener(self):
        if self._loop is not None and self._cerrar is not None:
            self._loop.call_soon_threadsafe(self._cerrar.set)
        self._hilo.join(timeout=4)

    # ------------------------------------------------------------ hilo asyncio
    def _ejecutar(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._cerrar = asyncio.Event()
        self._lock_tx = asyncio.Lock()
        self._listo.set()
        try:
            self._loop.run_until_complete(self._bucle())
        finally:
            self._loop.close()

    def _emitir(self, tipo, dato):
        self.eventos.put((tipo, dato))

    def _coincide_nombre(self, dispositivo, adv):
        """Compara el nombre del hub sin distinguir mayúsculas (Satla = SATLA)."""
        nombre = dispositivo.name or adv.local_name or ""
        return nombre.lower() == self.nombre_hub.lower()

    async def _dormir(self, segundos):
        try:
            await asyncio.wait_for(self._cerrar.wait(), segundos)
        except asyncio.TimeoutError:
            pass

    async def _bucle(self):
        """Busca el hub, se conecta y reconecta solo si se cae."""
        while not self._cerrar.is_set():
            self._emitir("conexion", "buscando")
            try:
                dispositivo = await BleakScanner.find_device_by_filter(
                    self._coincide_nombre, timeout=8.0)
                if dispositivo is None:
                    await self._dormir(1.0)
                    continue
                await self._sesion(dispositivo)
            except Exception as e:  # BLE apagado, hub fuera de alcance, etc.
                self._emitir("error", f"BLE: {e}")
            if not self._cerrar.is_set():
                self._emitir("conexion", "desconectado")
                await self._dormir(2.0)

    async def _sesion(self, dispositivo):
        perdida = asyncio.Event()
        loop = asyncio.get_running_loop()

        def al_desconectar(_cliente):
            loop.call_soon_threadsafe(perdida.set)

        async with BleakClient(dispositivo, disconnected_callback=al_desconectar) as cliente:
            self._cliente = cliente
            self._rx = b""
            await cliente.start_notify(UUID_PYBRICKS_CHAR, self._al_recibir)
            self._emitir("conexion", "conectado")

            t_cierre = asyncio.create_task(self._cerrar.wait())
            t_perdida = asyncio.create_task(perdida.wait())
            await asyncio.wait({t_cierre, t_perdida}, return_when=asyncio.FIRST_COMPLETED)
            t_cierre.cancel()
            t_perdida.cancel()
        self._cliente = None

    # ------------------------------------------------------------ recepción / envío
    def _al_recibir(self, _caracteristica, datos):
        """Notificación del hub. El primer byte indica el tipo de evento."""
        if len(datos) < 2 or datos[0] != EVT_WRITE_STDOUT:
            return  # p. ej. reportes de estado del hub: se ignoran
        self._rx += bytes(datos[1:])
        while b"\n" in self._rx:
            linea, self._rx = self._rx.split(b"\n", 1)
            texto = linea.decode(errors="replace").strip()
            if texto:
                self._emitir("linea", texto)

    async def _enviar(self, texto):
        cliente = self._cliente
        if cliente is None or not cliente.is_connected:
            self._emitir("error", f"Sin conexión, no se envió: {texto}")
            return
        datos = (texto.strip() + "\n").encode()
        try:
            async with self._lock_tx:
                for i in range(0, len(datos), TAMANO_TROZO):
                    trozo = datos[i:i + TAMANO_TROZO]
                    await cliente.write_gatt_char(
                        UUID_PYBRICKS_CHAR, bytes([CMD_WRITE_STDIN]) + trozo, response=True)
        except Exception as e:
            self._emitir("error", f"Error al enviar '{texto}': {e}")


if __name__ == "__main__":
    import sys

    nombre = sys.argv[1] if len(sys.argv) > 1 else "Satla"
    hub = HubBLE(nombre)
    hub.iniciar()

    def leer_teclado():
        while True:
            try:
                hub.enviar(input())
            except EOFError:
                break

    threading.Thread(target=leer_teclado, daemon=True).start()
    print(f"Buscando '{nombre}'... (Ctrl+C para salir)")
    try:
        while True:
            try:
                print(hub.eventos.get(timeout=0.2))
            except queue.Empty:
                pass
    except KeyboardInterrupt:
        hub.detener()