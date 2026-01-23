import os
import sys
import json
from dotenv import load_dotenv

# 1. Configuración de Rutas (Path Patching)
# -------------------------------------------------------------------------
# Truco para encontrar la carpeta 'app' si el notebook está en una subcarpeta
file_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(file_dir)

# Si 'app' no está donde estamos, probamos en el directorio superior
if not os.path.exists(os.path.join(file_dir, "app")) and os.path.exists(os.path.join(parent_dir, "app")):
    sys.path.insert(0, parent_dir)
    print(f"📂 Directorio raíz añadido al path: {parent_dir}")
else:
    sys.path.insert(0, file_dir)
    print(f"📂 Directorio del script añadido al path: {file_dir}")

load_dotenv()

# Verificación de API Key
api_key = os.getenv("NEWSAPI_KEY")
if not api_key:
    print("⚠️  ADVERTENCIA: 'NEWSAPI_KEY' no encontrada en variables de entorno.")
else:
    print(f"🔑 API Key detectada.")

# 2. Importación (Con parada de emergencia)
# -------------------------------------------------------------------------
try:
    from app.agent.tools.web_research import search_market_news
    print("✅ Herramienta 'search_market_news' importada correctamente.")
except ImportError as e:
    print("\n" + "!"*60)
    print("🛑 ERROR CRÍTICO DE IMPORTACIÓN")
    print(f"No se encuentra el módulo. Asegúrate de que la estructura de carpetas es:")
    print(f"   {parent_dir if 'app' in os.listdir(parent_dir) else current_dir}/app/agent/tools/web_research.py")
    print(f"Detalle del error: {e}")
    print("!"*60)
    # Lanzamos el error para detener la celda aquí y no dar el error de 'not defined' luego
    raise e

# 3. Definición de Pruebas
# -------------------------------------------------------------------------
test_calls = [
    {
        "scenario": "Búsqueda general en Inglés (Tech)",
        "args": {"query": "Nvidia AI chips market share", "max_results": 3, "language": "en"}
    },
    {
        "scenario": "Búsqueda en Español (Macroeconomía)",
        "args": {"query": "Crisis inflación Europa", "max_results": 2, "language": "es"}
    },
    {
        "scenario": "Consulta sobre empresa específica",
        "args": {"query": "Tesla stock earnings report", "max_results": 1, "language": "en"}
    }
]

# 4. Ejecución
# -------------------------------------------------------------------------
print("\n" + "="*60)
print(" 🚀 INICIANDO PRUEBAS DE INTEGRACIÓN REAL (WEB SEARCH)")
print("="*60 + "\n")

for i, call in enumerate(test_calls):
    print(f"🔹 TEST {i+1}: {call['scenario']}")
    print(f"   Input simulado: {call['args']}")
    
    try:
        # LLAMADA REAL
        result = search_market_news(**call['args'])
        
        print(f"   Resultado (Tipo: {type(result).__name__}):")
        
        # Análisis del resultado
        if isinstance(result, list) and result and "error" in result[0]:
            print(f"   ❌ ERROR DEVUELTO POR LA TOOL: {result[0]['error']}")
        elif isinstance(result, list) and len(result) > 0:
            print(f"   ✅ ÉXITO: {len(result)} noticias recuperadas.")
            print(f"   📄 Título 1: {result[0].get('title', 'Sin título')}")
            print(f"   🔗 URL 1: {result[0].get('url', 'Sin URL')}")
        elif isinstance(result, list) and len(result) == 0:
            print("   ⚠️  AVISO: Cero resultados encontrados.")
        else:
            print(f"   ❓ RESPUESTA INESPERADA: {result}")
            
    except Exception as e:
        print(f"   💥 EXCEPCIÓN (CRASH): {e}")
    
    print("\n" + "-"*60 + "\n")