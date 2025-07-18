class ExecutionEngine:
    def __init__(self, registry: Dict[str, Callable[[AgentState], Dict[str, Any]]]):
        self.registry = registry

    def run_step(self, state: AgentState, step_desc: str) -> Dict[str, Any]:
        if step_desc.startswith("subworkflow:"):
            name = step_desc.split(":",1)[1]
            return self.run_subworkflow(state, name)
        func = self.registry.get(step_desc)
        if not func:
            raise ValueError(f"Paso no registrado: {step_desc}")
        result = func(state)
        state["history_steps"].append({"name": step_desc, "result": result, "ts": time.time()})
        return {"type": "step", "name": step_desc, "output": result}

    def run_subworkflow(self, state: AgentState, name: str) -> Dict[str, Any]:
        steps = SUBWORKFLOWS.get(name, [])
        outputs = []
        for step in steps:
            if any(h['name']==step for h in state['history_steps']):
                continue  # ya ejecutado (idempotencia básica)
            outputs.append(self.run_step(state, step))
            state['subworkflow_progress'][name] = state['subworkflow_progress'].get(name, 0) + 1
        return {"type": "subworkflow", "name": name, "outputs": outputs}
d