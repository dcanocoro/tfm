class AgentState(dict):
    """Estado observable y acumulado del agente.
    Se deriva de dict para facilidad de serialización.
    """
    def __init__(self):
        super().__init__()
        self["conversation"]: List[Dict[str, str]] = []
        self["intent"] = None
        self["slots"] = {}
        self["user"] = {"risk_profile": None}
        self["history_steps"]: List[Dict[str, Any]] = []
        self["meta"] = {"cost_tokens": 0, "start_time": time.time()}
        self["working_memory"] = {}
        self["subworkflow_progress"] = {}  # subworkflow_name -> index
        self["last_answer"] = None

    # Features para la política aprendida / bandit
    def feature_vector(self) -> Dict[str, Any]:
        return {
            "intent": self.get("intent"),
            "slots_filled": len(self.get("slots", {})),
            "risk_profile": self.get("user", {}).get("risk_profile"),
            "cost_tokens": self["meta"].get("cost_tokens", 0),
            "executed_steps": len(self["history_steps"]),
        }

    def snapshot(self) -> Dict[str, Any]:
        return {
            k: v for k, v in self.items() if k not in {"working_memory"}
        }

# Estado global simple en memoria (un solo usuario / demo)
STATE = AgentState()