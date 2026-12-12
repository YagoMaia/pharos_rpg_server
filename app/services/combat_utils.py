from typing import Any

from app.models.domain import Combatant

RELEVANT_SAVE_ATTRIBUTES = [
    "Inteligência",
    "Sabedoria",
    "Carisma",
    "Destreza",
    "Força",
]


def calculate_save_dc(attacker: Combatant, attribute_name: str | None = None) -> int:
    """Calcula a Classe de Dificuldade (CD) para salvaguarda: 8 + Proficiência + Modificador."""
    level = getattr(attacker, "level", 1) or 1
    prof = max(2, (level - 1) // 4 + 2)
    if attribute_name and attribute_name in attacker.attributes:
        return 8 + prof + attacker.attributes[attribute_name].modifier

    mods = [
        attacker.attributes[attr].modifier
        for attr in RELEVANT_SAVE_ATTRIBUTES
        if attr in attacker.attributes
    ]
    best_mod = max(mods) if mods else 0
    return 8 + prof + best_mod


def get_target_save_modifier(target: Combatant, attribute_name: str) -> int:
    """Extrai o modificador do atributo do alvo para salvaguarda."""
    attr = target.attributes.get(attribute_name)
    return attr.modifier if attr else 0


AUTO_FAIL_PHYS_CONDITIONS = {"Paralisado", "Atordoado"}


def resolve_saving_throw(
    target: Combatant, attribute_name: str, save_dc: int, roll_result: int
) -> dict[str, Any]:
    """Avalia a salvaguarda considerando condições de falha automática e críticos."""
    modifier = get_target_save_modifier(target, attribute_name)
    total = roll_result + modifier
    if attribute_name in ("Força", "Destreza"):
        auto_cond = next(
            (c.name for c in getattr(target, "conditions", []) if c.name in AUTO_FAIL_PHYS_CONDITIONS),
            None,
        )
        if auto_cond is None and attribute_name == "Destreza" and target.encumbrance == "overloaded":
            auto_cond = "Sobrecarga"
        if auto_cond:
            return {
                "roll": roll_result,
                "modifier": modifier,
                "total": total,
                "passed": False,
                "is_crit_success": False,
                "is_crit_fail": roll_result == 1,
                "auto_failed": True,
                "auto_fail_reason": f"{auto_cond} falha automaticamente em {attribute_name}",
            }

    is_crit_success = roll_result == 20
    is_crit_fail = roll_result == 1
    # Livro de Regras (10/12/2026): a salvaguarda precisa superar a CD; empate falha.
    passed = is_crit_success or (not is_crit_fail and total > save_dc)
    return {
        "roll": roll_result,
        "modifier": modifier,
        "total": total,
        "passed": passed,
        "is_crit_success": is_crit_success,
        "is_crit_fail": is_crit_fail,
        "auto_failed": False,
    }


def calculate_area_damage(
    base_damage: int, passed: bool, half_on_save: bool = True
) -> int:
    """Calcula dano de área: metade arredondada para baixo (ou zero) se passou na salvaguarda."""
    if passed:
        return base_damage // 2 if half_on_save else 0
    return base_damage


UNCONSCIOUS_EXHAUSTION = 6


def burden_block(actor: Combatant, cost_type: str) -> str | None:
    """
    Motivo pelo qual a Exaustão ou a carga impedem a ação, ou None.
    Exaustão 6: o personagem desmaia e não age. Sobrecarga: sem Ação Bônus e Reação.
    """
    if actor.exhaustionLevel >= UNCONSCIOUS_EXHAUSTION:
        return "desmaiado pela Exaustão"
    if actor.encumbrance == "overloaded" and cost_type in ("bonus", "reaction"):
        return "em Sobrecarga, sem Ação Bônus e Reação"
    return None


def apply_burden_to_turn_actions(actor: Combatant) -> None:
    """Marca como gastas as ações que a Exaustão ou a carga não permitem."""
    if actor.exhaustionLevel >= UNCONSCIOUS_EXHAUSTION:
        actor.turnActions.standard = False
        actor.turnActions.bonus = False
        actor.turnActions.reaction = False
    elif actor.encumbrance == "overloaded":
        actor.turnActions.bonus = False
        actor.turnActions.reaction = False
