# Satla GUI

Sistema Automatizado de Transporte y Lanzamiento Autónomo

Proyecto de la asignatura **Proyecto I** (Ingeniería Civil en Computación e Informática, Universidad de Tarapacá), desarrollado en equipo durante el segundo semestre de 2026.

SATLA es un robot a escala construido con **LEGO SPIKE Prime** que simula el transporte autónomo de carga en un entorno minero simplificado. El robot sigue una línea negra con un control PD, se detiene ante obstáculos, supera una pista con cuatro obstáculos y, al detectar la marca de color de llegada, lanza una pelota de ping-pong a un aro con una catapulta. El ángulo y la velocidad del disparo se calculan por interpolación lineal a partir de la distancia medida.

El sistema funciona como cliente-servidor. El computador envía comandos por Bluetooth Low Energy (BLE) y el hub ejecuta la lógica de control.

## Requisitos
* Python 3.x

## Instalación y ejecución

1. Clonar el repositorio:
   git clone https://github.com/Programeitor404/Nexus_404.git
   cd Nexus_404

2. Crear y activar el entorno virtual:
   python -m venv .venv
   .\.venv\Scripts\activate

3. Instalar dependencias:
   pip install -r requirements.txt

4. Ejecutar la aplicación:
   python satla_app.py
