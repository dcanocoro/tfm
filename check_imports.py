
import os

target_patterns = [
    "app.agent.tools",
    "app.agent.workflows",
    "app.agent.llm_client",
    "app.agent.engines",
    "app.agent.planning",
    "app.agent.execution",
    "app.agent.workbench"
]

root_dir = "app"

print(f"Scanning {root_dir} for deprecated imports...")

for dirpath, dirnames, filenames in os.walk(root_dir):
    for filename in filenames:
        if not filename.endswith(".py"):
            continue
            
        filepath = os.path.join(dirpath, filename)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                lines = f.readlines()
                
            for i, line in enumerate(lines):
                for pattern in target_patterns:
                    if pattern in line:
                        print(f"Found '{pattern}' in {filepath}:{i+1}")
                        print(f"  Line: {line.strip()}")
        except Exception as e:
            print(f"Error reading {filepath}: {e}")
