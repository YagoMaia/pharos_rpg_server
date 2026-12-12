"""Ordem de turnos da sessão.

Uma criatura com dois turnos por rodada (``turnsPerRound = 2``) ocupa duas
entradas: o próprio id, na sua iniciativa, e ``"<id>::2"``, com a iniciativa
menos 10. Em cada entrada ela recebe as ações de novo; a duração das
condições conta só na primeira (uma vez por rodada).
"""

from app.models.domain import Combatant, CombatSession

SECOND_TURN = "::2"
SECOND_TURN_OFFSET = 10


def actor_id(entry: str) -> str:
    """Id do combatente de uma entrada da ordem."""
    return entry.removesuffix(SECOND_TURN)


def turn_number(entry: str) -> int:
    """1 no primeiro turno da rodada, 2 no segundo."""
    return 2 if entry.endswith(SECOND_TURN) else 1


def entries_for(combatant: Combatant) -> list[str]:
    if combatant.turnsPerRound >= 2:
        return [combatant.id, f"{combatant.id}{SECOND_TURN}"]
    return [combatant.id]


def _initiative(state: CombatSession, entry: str) -> float:
    combatant = state.combatants.get(actor_id(entry))
    if combatant is None:
        return 0
    offset = SECOND_TURN_OFFSET if turn_number(entry) == 2 else 0
    return combatant.initiative - offset


def sort_turn_order(state: CombatSession) -> None:
    """Ordena por iniciativa (maior primeiro) sem mudar de quem é o turno."""
    active = (
        state.turn_order[state.turn_index]
        if 0 <= state.turn_index < len(state.turn_order)
        else None
    )
    state.turn_order.sort(key=lambda entry: _initiative(state, entry), reverse=True)
    if active in state.turn_order:
        state.turn_index = state.turn_order.index(active)


def add_to_turn_order(state: CombatSession, combatant: Combatant) -> None:
    """Põe as entradas do combatente na ordem (sem repetir) e reordena."""
    for entry in entries_for(combatant):
        if entry not in state.turn_order:
            state.turn_order.append(entry)
    sort_turn_order(state)


def remove_from_turn_order(state: CombatSession, combatant_id: str) -> None:
    """Tira todas as entradas do combatente e ajusta o índice do turno."""
    removed_before = sum(
        1
        for index, entry in enumerate(state.turn_order)
        if actor_id(entry) == combatant_id and index < state.turn_index
    )
    state.turn_order = [e for e in state.turn_order if actor_id(e) != combatant_id]
    state.turn_index = max(0, state.turn_index - removed_before)
    if state.turn_order:
        state.turn_index %= len(state.turn_order)
    else:
        state.turn_index = 0
