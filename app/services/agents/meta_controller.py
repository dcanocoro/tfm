class MetaController:
    def __init__(self, max_tokens: int = 4000):
        self.max_tokens = max_tokens

    def filter(self, state: AgentState, candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        allowed = []
        for c in candidates:
            # Restricción de coste (simplificada)
            if state['meta']['cost_tokens'] > self.max_tokens * 0.9 and c['source'] == 'llm':
                continue
            allowed.append(c)
        return allowed

class DecisionArbiter:
    def __init__(self, planners: List[Any], meta: MetaController, priority: Dict[str, int]):
        self.planners = planners
        self.meta = meta
        self.priority = priority  # source -> prioridad (más alto = se favorece)

    def decide(self, state: AgentState) -> Optional[Dict[str, Any]]:
        candidates: List[Dict[str, Any]] = []
        for planner in self.planners:
            try:
                cands = planner.propose(state) or []
                candidates.extend(cands)
            except Exception as e:
                print(f"Planner {planner} error: {e}")
        candidates = self.meta.filter(state, candidates)
        if not candidates:
            return None
        # Selección: (prioridad planner, score, desempate aleatorio menor)
        best = max(candidates, key=lambda c: (self.priority.get(c['source'], 0), c['score'], random.random()))
        return best
