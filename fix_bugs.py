import sys
import os

print('Starting replacements...')

# --- Update planner.py ---
planner_path = r'c:\Users\Daniel\Proyectos\agent-architechture\agent-platform\app\agent\symbolic\planning\planner.py'
with open(planner_path, 'r', encoding='utf-8') as f:
    p_content = f.read()

# Replace _can_finish call in _validate_and_gate caller
p_content = p_content.replace(
    'if target and target.satisfied and self._can_finish(target):',
    'if target and target.satisfied and self._can_finish(target, ctx):'
)

# Replace _validate_and_gate call
p_content = p_content.replace(
    'decision = await self._validate_and_gate(decision, target, candidate_operators, policy_context)',
    'decision = await self._validate_and_gate(decision, target, candidate_operators, policy_context, ctx)'
)

# Replace _validate_and_gate signature
old_def = '''    async def _validate_and_gate(
        self,
        decision: PolicyDecision,
        target: Optional[TargetGoal],
        candidate_operators: List[OperatorSpec],
        policy_context: Dict[str, Any],
    ) -> PolicyDecision:'''

new_def = '''    async def _validate_and_gate(
        self,
        decision: PolicyDecision,
        target: Optional[TargetGoal],
        candidate_operators: List[OperatorSpec],
        policy_context: Dict[str, Any],
        ctx: PlannerContext,
    ) -> PolicyDecision:'''

p_content = p_content.replace(old_def, new_def)
if old_def not in p_content and old_def.replace('\n', '\r\n') in p_content:
    p_content = p_content.replace(old_def.replace('\n', '\r\n'), new_def.replace('\n', '\r\n'))

# Replace _can_finish call inside _validate_and_gate
old_if = '''        if decision.kind == "finish":
            if self._can_finish(target):
                return decision'''

new_if = '''        if decision.kind == "finish":
            if self._can_finish(target, ctx):
                return decision'''

p_content = p_content.replace(old_if, new_if)
if old_if not in p_content and old_if.replace('\n', '\r\n') in p_content:
    p_content = p_content.replace(old_if.replace('\n', '\r\n'), new_if.replace('\n', '\r\n'))

# Replace _can_finish signature and early return
old_cf = '''    def _can_finish(self, target: Optional[TargetGoal]) -> bool:
        control_facts = self._runtime_control_facts()
        has_final_answer = self._has_control_fact(control_facts, "finalAnswerReady")
        has_final_thesis = self._has_control_fact(control_facts, "thesisReady")'''

new_cf = '''    def _can_finish(self, target: Optional[TargetGoal], ctx: Optional[PlannerContext] = None) -> bool:
        if ctx:
            control_facts = ctx.control_facts
        else:
            control_facts = self._runtime_control_facts()

        has_final_answer = self._has_control_fact(control_facts, "finalAnswerReady")
        has_final_thesis = self._has_control_fact(control_facts, "thesisReady")

        if has_final_answer or has_final_thesis:
            return True'''

p_content = p_content.replace(old_cf, new_cf)
if old_cf not in p_content and old_cf.replace('\n', '\r\n') in p_content:
    p_content = p_content.replace(old_cf.replace('\n', '\r\n'), new_cf.replace('\n', '\r\n'))

with open(planner_path, 'w', encoding='utf-8') as f:
    f.write(p_content)

print('Updated planner.py')


# --- Update operators.py ---
ops_path = r'c:\Users\Daniel\Proyectos\agent-architechture\agent-platform\app\agent\symbolic\knowledge_model\operators.py'
with open(ops_path, 'r', encoding='utf-8') as f:
    o_content = f.read()

old_ask = '''        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalType ?goalType ;
                   fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
            }
        """,'''

new_ask = '''        precondition="""
            PREFIX fin: <http://fin-agent.org/ontology/>
            PREFIX ex: <http://fin-agent.org/memory/>
            ASK {
                ?s ex:hasDeliberativeContext ?ctx .
                ?ctx fin:activeGoals ?g .
                ?g fin:goalType ?goalType ;
                   fin:goalState ?state .
                FILTER(STR(?state) = "Open" || STR(?state) = "InProgress")
                FILTER NOT EXISTS { ?ctx ex:finalAnswerReady true }
                FILTER NOT EXISTS { ?ctx ex:thesisReady true }
            }
        """,'''

o_content = o_content.replace(old_ask, new_ask)
if old_ask not in o_content and old_ask.replace('\n', '\r\n') in o_content:
    o_content = o_content.replace(old_ask.replace('\n', '\r\n'), new_ask.replace('\n', '\r\n'))

with open(ops_path, 'w', encoding='utf-8') as f:
    f.write(o_content)

print('Updated operators.py')
print('Replacement finished.')
