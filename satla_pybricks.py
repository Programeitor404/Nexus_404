"""
Seguidor de línea SATLA (Módulo 1) con Catapulta — versión Pybricks
Hub: LEGO SPIKE Prime (PrimeHub) con firmware Pybricks >= 3.3

Comandos aceptados:
    START\n          inicia el seguidor de línea
    STOP\n           detiene inmediatamente los motores
    FIRE\n           un solo tiro de catapulta (distancia medida -> ángulo y velocidad)
    LOOP\n           lanza en bucle según la distancia hasta recibir STOP
    MANUAL\n         un solo tiro con GRADOS_MANUAL y VEL_MANUAL
    SET <PARAM> <V>  cambia un parámetro
    GET              lista todos los parámetros
    PING             responde PONG
    STREAM ON|OFF    activa/desactiva envío de distancia
"""

from pybricks.hubs import PrimeHub
from pybricks.pupdevices import Motor, ColorSensor, UltrasonicSensor
from pybricks.parameters import Port, Direction, Color, Stop
from pybricks.tools import wait, StopWatch
from usys import stdin
from uselect import poll

hub = PrimeHub()

# --- CONFIGURACIÓN DE PUERTOS ---
MOTOR_IZQ = Motor(Port.C, Direction.COUNTERCLOCKWISE)  # rueda izquierda
MOTOR_DER = Motor(Port.B, Direction.CLOCKWISE)         # rueda derecha
SENSOR_LUZ = ColorSensor(Port.D)                       # reflectividad / color
SENSOR_DISTANCIA = UltrasonicSensor(Port.F)            # distancia (mm)
MOTOR_CATAPULTA = Motor(Port.E)                        # catapulta

try:
    SENSOR_ARO = UltrasonicSensor(Port.F)
except OSError:
    SENSOR_ARO = SENSOR_DISTANCIA

COLORES_META = {
    "GREEN": Color.GREEN,
    "RED": Color.RED,
    "BLUE": Color.BLUE,
    "YELLOW": Color.YELLOW,
    "WHITE": Color.WHITE,
    "BLACK": Color.BLACK,
}

# --- PARÁMETROS (editables desde la GUI con SET) ---
PARAMS = {
    "VELOCIDAD_BASE": 250,           # °/s de avance
    "KP": -1.2,                      # ganancia proporcional
    "KD": -0.6,                      # ganancia derivativa
    "VALOR_OBJETIVO": 50,            # reflectividad del borde de la línea
    "STEERING_MAX": 70,              # tope del giro (máx. 100)
    "BUSQUEDA_MAX_CICLOS": 500,      # ciclos buscando la línea antes de rendirse
    "DISTANCIA_STOP_MM": 80,         # objeto a <= este valor => pausa
    "COLOR_META": "GREEN",           # marca de color que detiene el recorrido
    "UMBRAL_ATASCO_DPS": 40,         # velocidad real bajo la cual se sospecha atasco
    "ATASCO_CICLOS": 35,             # ciclos lentos seguidos para confirmar atasco
    "BOOST_FUERZA": 150,             # velocidad extra del boost
    "BOOST_DURACION_CICLOS": 50,     # duración del boost
    "RECUPERACION_CICLOS": 40,       # rampa de velocidad tras una pausa
    "VELOCIDAD_RECUPERACION_MAG": 80,  # velocidad inicial de la rampa
    "AUTO_DISPARO": 1,               # 1 = dispara al llegar; 0 = espera FIRE
    "TIEMPO_MAX_S": 120,             # límite de seguridad del recorrido
    "REFLEXION_NEGRO": 7,            # lectura cruda del sensor sobre negro
    "REFLEXION_BLANCO": 50,          # lectura cruda del sensor sobre blanco
    "POS_CATAPULTA": 290,            # ángulo inicial del brazo (absoluto)
    "SENTIDO_CATAPULTA": 1,          # 1 = normal, -1 = invertido
    "GRADOS_MANUAL": 90,             # grados de disparo en modo manual (°)
    "VEL_MANUAL": 950,               # velocidad de disparo en modo manual (°/s)
}
VELOCIDAD_MAX = 1000        # tope de seguridad (°/s)
PAUSA_OBJETO_MS = 1000      # espera entre revisiones mientras hay objeto
CICLO_MS = 10               # periodo del bucle (~100 Hz)
PERIODO_DIST_MS = 200       # cada cuánto se envía DIST con STREAM ON
PERDIDA_BAJO = 5            # luz normalizada <= esto => "todo negro"
PERDIDA_ALTO = 95           # luz normalizada >= esto => "todo blanco"
ACELERACION_MOTOR = 8000    # °/s²

try:
    MOTOR_IZQ.control.limits(1000, ACELERACION_MOTOR)
    MOTOR_DER.control.limits(1000, ACELERACION_MOTOR)
except Exception:
    pass

# --- CATAPULTA ---
VEL_RETORNO = 200              # velocidad de regreso del brazo (°/s)
ACELERACION_RETORNO = 800      # aceleración de regreso y posicionamiento (°/s²)
ACELERACION_CATAPULTA = 10000  # aceleración del disparo (°/s²)
VEL_MAX = 1000                 # tope máximo del motor (°/s)

TABLA_LANZAMIENTO = [
    (10, 50, 950),
    (20, 53, 950),
    (30, 57, 1000),
    (40, 59, 1000),
    (50, 60, 950),
    (60, 62, 950),
    (70, 66, 950),
    (80, 69, 950),
    (90, 71, 950),
    (100, 73, 950),
    (110, 77, 950),
    (120, 79, 950),
    (130, 84, 950),
    (140, 86, 950),
    (150, 88, 950),
    (160, 94, 1000),
    (170, 98, 1000),
    (180, 108, 1000),
    (190, 114, 1000),
]


# ---------------------------------------------------------------- comunicación
teclado = poll()
teclado.register(stdin)
_buffer = b""
streaming = False


def leer_comando():
    """Lee stdin sin bloquear. Devuelve una línea completa o None."""
    global _buffer
    while teclado.poll(0):
        c = stdin.buffer.read(1)
        if c is None:
            break
        if c in (b"\n", b"\r"):
            linea = str(_buffer, 'utf-8').strip()
            _buffer = b""
            if linea:
                return linea
        else:
            _buffer += c
    return None


def procesar(linea):
    """Atiende SET/GET/PING/STREAM. Devuelve START/STOP/FIRE/LOOP/MANUAL si corresponde."""
    global streaming
    if not linea:
        return None

    partes = linea.split()
    if not partes:
        return None

    cmd = partes[0].upper()

    if cmd == "SET" and len(partes) == 3:
        nombre = partes[1].upper()
        if nombre not in PARAMS:
            print("ERR param", nombre)
            return None
        if nombre == "COLOR_META":
            val_color = partes[2].upper()
            if val_color not in COLORES_META:
                print("ERR valor", partes[2])
                return None
            PARAMS["COLOR_META"] = val_color
            print("OK", nombre, val_color)
            return None
        try:
            if isinstance(PARAMS[nombre], int):
                PARAMS[nombre] = int(float(partes[2]))
            else:
                PARAMS[nombre] = float(partes[2])
            print("OK", nombre, PARAMS[nombre])
        except ValueError:
            print("ERR valor", partes[2])
    elif cmd == "GET":
        for k in PARAMS:
            print("PAR", k, PARAMS[k])
    elif cmd == "PING":
        print("PONG")
    elif cmd == "STREAM" and len(partes) == 2:
        streaming = partes[1].upper() == "ON"
        print("OK STREAM", "ON" if streaming else "OFF")
    elif cmd in ("START", "STOP", "FIRE", "LOOP", "MANUAL"):
        return cmd
    else:
        print("ERR cmd", cmd)
    return None


def estado(nombre):
    print("ST", nombre)


def esperar(ms):
    """Espera ms atendiendo comandos. Devuelve True si llegó STOP."""
    reloj = StopWatch()
    while reloj.time() < ms:
        linea = leer_comando()
        if linea and procesar(linea) == "STOP":
            return True
        wait(CICLO_MS)
    return False


# ---------------------------------------------------------------- utilidades
def pitar(frecuencia, duracion, volumen=100):
    hub.speaker.volume(volumen)
    hub.speaker.beep(frecuencia, duracion)


def mover(steering, velocidad):
    if steering >= 0:
        v_izq = velocidad
        v_der = velocidad * (1 - steering / 50)
    else:
        v_der = velocidad
        v_izq = velocidad * (1 + steering / 50)
    MOTOR_IZQ.run(int(v_izq))
    MOTOR_DER.run(int(v_der))


def parar():
    MOTOR_IZQ.brake()
    MOTOR_DER.brake()


# ---------------------------------------------------------------- catapulta
def esperar_motor(motor):
    while not motor.done():
        linea = leer_comando()
        if linea and procesar(linea) == "STOP":
            motor.stop()
            return True
        wait(CICLO_MS)
    return False


def limites_catapulta(velocidad, aceleracion):
    try:
        MOTOR_CATAPULTA.control.limits(speed=velocidad, acceleration=aceleracion)
    except Exception:
        pass


def disparar_catapulta(grados, vel):
    """Ciclo completo: alinear -> disparar -> regresar.
    Devuelve True si se interrumpió con STOP."""
    print("EV catapulta_alineando")

    signo = 1 if PARAMS["SENTIDO_CATAPULTA"] < 0 else -1
    pos = PARAMS["POS_CATAPULTA"]

    # 1) Ir a la posición inicial y sostener
    limites_catapulta(300, ACELERACION_RETORNO)
    MOTOR_CATAPULTA.reset_angle()
    actual = MOTOR_CATAPULTA.angle()
    delta = (pos - actual + 180) % 360 - 180
    inicio = actual + delta
    MOTOR_CATAPULTA.run_target(300, inicio, then=Stop.HOLD, wait=False)
    if esperar_motor(MOTOR_CATAPULTA):
        return True
    if esperar(1500):
        return True
    pitar(440, 150, 100)

    # 2) Disparo
    limites_catapulta(VEL_MAX, ACELERACION_CATAPULTA)
    MOTOR_CATAPULTA.run_angle(vel, signo * grados, then=Stop.BRAKE)
    wait(300)

    # 3) Regreso suave a la posición inicial
    limites_catapulta(VEL_RETORNO, ACELERACION_RETORNO)
    MOTOR_CATAPULTA.run_target(VEL_RETORNO, inicio, then=Stop.HOLD, wait=False)
    if esperar_motor(MOTOR_CATAPULTA):
        return True
    print("EV catapulta_lista")
    return esperar(400)


def medir_distancia_mm(muestras=5):
    lecturas = []
    for _ in range(muestras):
        d = SENSOR_ARO.distance()
        if 0 < d <= 2200:
            lecturas.append(d)
        if muestras > 1:
            wait(25)
    minimas = 1 if muestras == 1 else 3
    if len(lecturas) < minimas:
        return None
    lecturas.sort()
    return lecturas[len(lecturas) // 2]


def calcular_tiro(dist_cm):
    t = TABLA_LANZAMIENTO
    if dist_cm < t[0][0] or dist_cm > t[-1][0]:
        return None
    for i in range(len(t) - 1):
        d0, g0, v0 = t[i]
        d1, g1, v1 = t[i + 1]
        if d0 <= dist_cm <= d1:
            f = (dist_cm - d0) / (d1 - d0)
            return int(round(g0 + (g1 - g0) * f)), int(round(v0 + (v1 - v0) * f))
    return None


def _ciclos_lanzamiento(repetir):
    while True:
        linea = leer_comando()
        if linea and procesar(linea) == "STOP":
            return

        mm = medir_distancia_mm()
        if mm is None:
            print("EV sin_lectura")
            if not repetir or esperar(1000):
                return
            continue

        if streaming:
            print("DIST", mm)
        cm = round(mm / 10, 1)
        tiro = calcular_tiro(cm)
        if tiro is None:
            print("EV fuera_rango", cm)
            if not repetir or esperar(1000):
                return
            continue

        grados, vel = tiro
        print("EV tiro", cm, grados, vel)
        if disparar_catapulta(grados, vel):
            return
        if not repetir:
            return


def lanzar_en_bucle(repetir=True):
    try:
        _ciclos_lanzamiento(repetir)
    finally:
        MOTOR_CATAPULTA.stop()


def lanzar_manual():
    """Dispara una vez usando GRADOS_MANUAL y VEL_MANUAL. Al terminar suelta el motor."""
    try:
        grados = max(10, min(180, int(PARAMS["GRADOS_MANUAL"])))
        vel = max(100, min(VEL_MAX, int(PARAMS["VEL_MANUAL"])))
        print("EV tiro_manual", grados, vel)
        disparar_catapulta(grados, vel)
    finally:
        MOTOR_CATAPULTA.stop()


# ---------------------------------------------------------------- seguidor de línea
def seguir_linea():
    p = PARAMS
    kp = p["KP"]
    kd = p["KD"]
    objetivo = p["VALOR_OBJETIVO"]
    steering_max = p["STEERING_MAX"]
    busqueda_max = p["BUSQUEDA_MAX_CICLOS"]
    umbral_atasco = p["UMBRAL_ATASCO_DPS"]
    atasco_ciclos = p["ATASCO_CICLOS"]
    boost_fuerza = p["BOOST_FUERZA"]
    boost_duracion = p["BOOST_DURACION_CICLOS"]
    recup_ciclos = p["RECUPERACION_CICLOS"]
    recup_vel = p["VELOCIDAD_RECUPERACION_MAG"]
    negro = p["REFLEXION_NEGRO"]
    rango = max(1, p["REFLEXION_BLANCO"] - negro)
    max_ciclos = int(p["TIEMPO_MAX_S"] * 1000 / CICLO_MS)

    error_anterior = 0
    perdida_contador = 0
    atasco_contador = 0
    boost_restante = 0
    pausado_anterior = False
    recuperacion_restante = 0
    linea_perdida_avisada = False
    ciclo = 0

    while ciclo < max_ciclos:
        linea = leer_comando()
        if linea and procesar(linea) == "STOP":
            parar()
            return False

        # Lectura dinámica de los parámetros ajustables desde la app
        vel_base = p["VELOCIDAD_BASE"]
        dist_stop = p["DISTANCIA_STOP_MM"]
        color_meta = COLORES_META.get(p["COLOR_META"], Color.GREEN)

        if SENSOR_LUZ.color() == color_meta:
            print("EV marca_detectada")
            parar()
            pitar(300, 200, 100)
            pitar(300, 200, 100)
            return True

        distancia = SENSOR_DISTANCIA.distance()
        if 0 < distancia <= dist_stop:
            if not pausado_anterior:
                print("EV objeto", distancia)
                pitar(880, 150, 80)
                pausado_anterior = True
            parar()
            if esperar(PAUSA_OBJETO_MS):
                return False
            ciclo += 1
            continue
        else:
            if pausado_anterior:
                print("EV objeto_libre")
                recuperacion_restante = recup_ciclos
            pausado_anterior = False

        crudo = SENSOR_LUZ.reflection()
        reflectividad = max(0, min(100, int((crudo - negro) * 100 / rango)))
        error = reflectividad - objetivo
        derivada = error - error_anterior
        error_anterior = error

        correccion = int(kp * error + kd * derivada)
        correccion = max(-steering_max, min(steering_max, correccion))

        if reflectividad <= PERDIDA_BAJO or reflectividad >= PERDIDA_ALTO:
            perdida_contador += 1
        else:
            perdida_contador = 0
            linea_perdida_avisada = False

        if recuperacion_restante > 0:
            progreso = 1 - (recuperacion_restante / recup_ciclos)
            magnitud = int(recup_vel + (abs(vel_base) - recup_vel) * progreso)
            velocidad_actual = -magnitud if vel_base < 0 else magnitud
            recuperacion_restante -= 1
        elif boost_restante > 0:
            if vel_base < 0:
                velocidad_actual = max(-VELOCIDAD_MAX, vel_base - boost_fuerza)
            else:
                velocidad_actual = min(VELOCIDAD_MAX, vel_base + boost_fuerza)
            boost_restante -= 1
        else:
            velocidad_actual = vel_base

        if perdida_contador > 30:
            if perdida_contador > 30 + busqueda_max:
                parar()
                if not linea_perdida_avisada:
                    print("EV linea_perdida")
                    linea_perdida_avisada = True
            else:
                direccion_busqueda = 60 if error_anterior >= 0 else -60
                mover(direccion_busqueda, velocidad_actual)
        else:
            mover(correccion, velocidad_actual)

            v_promedio = (abs(MOTOR_IZQ.speed()) + abs(MOTOR_DER.speed())) / 2
            if v_promedio < umbral_atasco:
                atasco_contador += 1
            else:
                atasco_contador = 0

            if atasco_contador > atasco_ciclos:
                print("EV atasco")
                boost_restante = boost_duracion
                atasco_contador = 0

        wait(CICLO_MS)
        ciclo += 1

    parar()
    print("EV tiempo_agotado")
    return False


# ---------------------------------------------------------------- programa principal
def main():
    hub.speaker.volume(100)
    global _buffer
    _buffer = b""

    print("RDY")
    estado("IDLE")
    reloj_dist = StopWatch()

    while True:
        linea = leer_comando()
        cmd = procesar(linea) if linea else None

        if cmd == "START":
            estado("RUN")
            if seguir_linea():
                if PARAMS["AUTO_DISPARO"]:
                    estado("FIRE")
                    lanzar_en_bucle(False)
                    estado("DONE")
                else:
                    estado("META")
            else:
                estado("STOPPED")
        elif cmd == "FIRE":
            estado("FIRE")
            lanzar_en_bucle(False)
            estado("DONE")
        elif cmd == "LOOP":
            estado("FIRE")
            lanzar_en_bucle()
            estado("STOPPED")
        elif cmd == "MANUAL":
            estado("FIRE")
            lanzar_manual()
            estado("DONE")
        elif cmd == "STOP":
            parar()
            estado("STOPPED")

        if streaming and reloj_dist.time() >= PERIODO_DIST_MS:
            reloj_dist.reset()
            print("DIST", SENSOR_ARO.distance())

        wait(CICLO_MS)


main()