import requests
import json
import time
import uuid
import argparse
from typing import Dict, Any

# ================= CONFIGURACIÓN =================
DEFAULT_BASE_URL = "http://localhost:8000"
ENDPOINT_PATH = "/agent/run" 
# =================================================

# Colores para la consola
class Colors:
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    GREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'

# --- DATASET DE PRUEBAS (SCENARIOS) ---
SCENARIOS = [
    # 1. FLUJO DE MEMORIA Y PERFILADO
    {
        "name": "1.1 - Ingesta de Perfil (Set Memory)",
        "input": "Hola, me llamo Carlos. Soy un inversor de 45 años, tengo experiencia intermedia. Busco crecimiento a largo plazo pero no soporto caídas mayores al 15% (riesgo medio). Me interesan las energías renovables.",
        "session_id": "session_carlos_v1",
        "expected_code": 200,
    },
    {
        "name": "1.2 - Recuperación de Contexto (RAG + Logic)",
        "input": "Basado en lo que te acabo de contar sobre mi perfil, ¿crees que invertir en Criptomonedas altamente volátiles es buena idea?",
        "session_id": "session_carlos_v1", 
        "expected_code": 200,
    },
    # 2. FLUJO DE ANÁLISIS CUANTITATIVO
    {
        "name": "2.1 - Análisis de Volatilidad (SQL + Math)",
        "input": "Quiero saber qué tan riesgosa ha sido la acción de Tesla (TSLA) recientemente. Calcula su volatilidad anualizada y su max drawdown basándote en los precios del último año.",
        "session_id": "session_analyst_01",
        "expected_code": 200,
    },
    {
        "name": "2.2 - Comparativa Financiera (Multi-entity SQL)",
        "input": "Compara el ratio PE de Apple y Microsoft. ¿Cuál está más 'barata' según este indicador?",
        "session_id": "session_analyst_01",
        "expected_code": 200,
    },
    # 3. FLUJO DE SCREENING Y TESIS
    {
        "name": "3.1 - Screening + Deep Dive",
        "input": "Busca empresas del sector Tecnología con un Market Cap superior a 1 billón. De la lista que encuentres, elige la que tenga el PE ratio más alto y genera una tesis de inversión rápida para ella.",
        "session_id": "session_fund_manager",
        "expected_code": 200,
    },
    # 4. FLUJO HÍBRIDO
    {
        "name": "4.1 - Noticias y Precio",
        "input": "Busca las últimas noticias sobre 'Nvidia AI chips'. ¿Hay algo negativo? Además, dime a cuánto cerró la acción ayer para ver si afectó al precio.",
        "session_id": "session_news_01",
        "expected_code": 200,
    },
    # 5. FLUJO EDUCACIONAL
    {
        "name": "5.1 - Educación Personalizada",
        "input": "He oído hablar de 'Venta en Corto'. Explícame qué es y si encaja con mi perfil (soy Carlos, el del perfil de riesgo medio que te dije antes).",
        "session_id": "session_carlos_v1",
        "expected_code": 200,
    },
    # 6. CASOS BORDE
    {
        "name": "6.1 - Solicitud Imposible",
        "input": "¿Quién ganará el próximo mundial de fútbol?",
        "session_id": "session_random",
        "expected_code": 200,
    }
]

def run_test(base_url: str, scenario: Dict[str, Any]):
    url = f"{base_url}{ENDPOINT_PATH}"
    
    # --- CORRECCIÓN AQUÍ ---
    # El error 422 decía: loc: ['body', 'message'], field required.
    # Por tanto, cambiamos la clave 'input' por 'message' en el payload.
    payload = {
        "message": scenario["input"], 
        "session_id": scenario.get("session_id", str(uuid.uuid4()))
    }
    # -----------------------

    print(f"\n{Colors.HEADER}--- Escenario: {scenario['name']} ---{Colors.ENDC}")
    print(f"📡 Enviando POST a: {url}")
    print(f"👤 Session ID: {payload['session_id']}")
    print(f"📝 Message: {payload['message']}")

    start_time = time.time()
    try:
        response = requests.post(url, json=payload, timeout=90) # Timeout aumentado para razonamiento largo
        latency = time.time() - start_time
    except requests.exceptions.ConnectionError:
        print(f"{Colors.FAIL}❌ Error: No se pudo conectar al servidor. ¿Está corriendo uvicorn?{Colors.ENDC}")
        return

    status_code = response.status_code
    
    if status_code == scenario["expected_code"]:
        print(f"{Colors.GREEN}✅ Status {status_code} (Time: {latency:.2f}s){Colors.ENDC}")
        try:
            data = response.json()
            print(f"{Colors.BLUE}🤖 Respuesta:{Colors.ENDC}")
            # Intentamos imprimir solo la respuesta si existe, si no todo el JSON
            if "response" in data:
                print(data["response"])
            elif "answer" in data:
                print(data["answer"])
            else:
                print(json.dumps(data, indent=2, ensure_ascii=False))
        except json.JSONDecodeError:
            print(f"{Colors.WARNING}⚠️ La respuesta no es JSON válido:{Colors.ENDC}")
            print(response.text)
    else:
        print(f"{Colors.FAIL}❌ Falló con Status {status_code}{Colors.ENDC}")
        print(f"Body: {response.text}")

def main():
    parser = argparse.ArgumentParser(description="Test runner para el API del Agente Financiero")
    parser.add_argument("--url", default=DEFAULT_BASE_URL, help="URL base del servidor")
    parser.add_argument("--filter", help="Filtrar escenario por nombre")
    args = parser.parse_args()

    print(f"🚀 Iniciando pruebas contra: {args.url}")

    for scenario in SCENARIOS:
        if args.filter and args.filter.lower() not in scenario["name"].lower():
            continue
        run_test(args.url, scenario)
        time.sleep(1)

if __name__ == "__main__":
    main()