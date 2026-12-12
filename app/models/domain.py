from typing import Any, Literal

from pydantic import BaseModel, Field

AttributeName = Literal[
    "Constituição", "Força", "Carisma", "Sabedoria", "Inteligência", "Destreza"
]

CharacterClass = Literal[
    "Guerreiro", "Corsário", "Vanguarda", "Mago", "Apóstata", "Atirador", "Orador"
]

ActionType = Literal[
    "Padrão", "Movimento", "Reação", "Completa", "Livre", "Ação Bônus", "Ação Lendária"
]


class Attribute(BaseModel):
    name: AttributeName
    value: int
    modifier: int


class StatsPair(BaseModel):
    current: int
    max: int


class TurnActions(BaseModel):
    standard: bool = True
    bonus: bool = True
    reaction: bool = True


class Skill(BaseModel):
    id: str
    name: str
    cost: int
    actionType: ActionType
    description: str
    level: int

    usesWeaponDamage: bool | None = False
    weaponType: str | None = None
    bonusDamage: str | None = None
    damageType: str | None = None

    isHealing: bool | None = False
    healFormula: str | None = None
    isBuff: bool | None = False
    buffEffect: str | None = None
    legendaryCost: int | None = 1

    # Se quiser tipar o dicionário do saveRequest:
    saveRequest: dict[str, Any] | None = None


class Stance(BaseModel):
    id: str
    name: str
    benefit: str
    restriction: str
    maneuver: str
    recovery: str | None = None
    acBonus: int | None = 0
    acAttribute: AttributeName | None = None


# --- SISTEMA DE CONDIÇÕES ---
ConditionName = Literal[
    "Cego", "Surdo", "Prostrado", "Confuso", "Amedrontado",
    "Intimidado", "Incapacitado", "Paralisado", "Envenenado",
    "Agarrado", "Lento", "Atordoado",
    # Livro de Regras: Condições e Especializações (Vanguarda).
    "Imobilizado", "Distraído", "Brecha",
]


class ActiveCondition(BaseModel):
    id: str  # ID único da aplicação da condição
    name: ConditionName
    appliedAtTurn: int  # Turno em que foi aplicada
    durationTurns: int | None = None  # None = permanente até remoção manual
    sourceId: str  # Quem aplicou
    description: str  # Efeito mecânico
    # Salvaguarda para sair da condição no fim do próprio turno (definida pelo
    # Mestre ao aplicar); sem ela, a condição sai pela duração ou pelo Mestre.
    saveAttribute: AttributeName | None = None
    saveDC: int | None = Field(default=None, ge=1, le=40)
    saveAttempted: bool = False


class Spell(BaseModel):
    id: str
    name: str
    school: str = "Universal"
    circle: int = 1
    description: str = ""
    effect: str = ""
    cost: int = 0

    isAttack: bool = False
    isAreaAttack: bool = False
    saveAttribute: AttributeName | None = None
    saveEffect: str | None = None
    conditionOnFail: ConditionName | None = None
    durationTurns: int | None = None
    halfOnSave: bool | None = None
    damageFormula: str | None = None  # Ex: "1d10"
    actionType: str = "standard"

    isHealing: bool = False
    healFormula: str | None = None
    requiredRace: str | None = None


class DeathSaves(BaseModel):
    successes: int = 0
    failures: int = 0


class CombatWeaponData(BaseModel):
    name: str
    damage: str
    attribute: AttributeName
    attackBonus: int
    range: str
    damageBonus: int = 0
    damageIncludesAttribute: bool | None = None
    # Propriedade Recarga marcada à mão pelo Mestre; None = o app deduz pelo nome.
    reload: bool | None = None
    # False: a classe não tem proficiência na arma (o app não soma a Proficiência).
    proficient: bool | None = None
    # True: attackBonus já é o acerto total da ficha (criaturas do compêndio).
    attackBonusIsTotal: bool | None = None


class NpcPhase(BaseModel):
    name: str | None = None
    image: str | None = None
    maxHp: int | None = Field(default=None, gt=0)
    armorClass: int | None = Field(default=None, ge=0)
    stances: list[Stance] | None = None
    skills: list[Skill] | None = None
    weapons: dict[str, CombatWeaponData] | None = None


class CombatFeat(BaseModel):
    id: str
    name: str
    category: str
    benefit: str
    objective: str | None = None
    prerequisite: str | None = None
    slotLevel: int | None = None
    attributeChoices: list[AttributeName] | None = None
    manualBenefits: bool | None = None


class Combatant(BaseModel):
    model_config = {"extra": "ignore"}

    id: str
    sheetId: str | None = None
    name: str
    baseName: str | None = None
    level: int = Field(default=1, ge=1)
    medicineBonus: int | None = None
    image: str | None = None
    compendiumSlug: str | None = None
    feats: list[CombatFeat] = Field(default_factory=list)
    factionFeat: CombatFeat | None = None
    specialFeat: CombatFeat | None = None
    specialization: dict[str, Any] | None = None

    initiative: int
    hp: StatsPair
    focus: StatsPair
    type: Literal["player", "npc", "pet"]
    ownerId: str | None = None  # ID do player dono (para pets)

    armorClass: int
    baseArmorClass: int | None = None
    speed: str | None = None

    attributes: dict[str, Attribute] = {}

    equipment: str | None = None
    actions: str | None = None

    weapons: dict[str, CombatWeaponData] | None = None

    stances: list[Stance] = []
    skills: list[Skill] = []
    spells: list[Spell] = []

    activeStanceId: str | None = None
    phases: list[NpcPhase] = Field(default_factory=list)
    currentPhaseIndex: int = Field(default=0, ge=0)

    # Condições ativas (ex: Cego, Prostrado, Confuso)
    conditions: list[ActiveCondition] = []

    turnActions: TurnActions
    deathSaves: DeathSaves = DeathSaves()

    # Livro de Regras: Exaustão (0 a 6) e categoria de carga, enviadas pela ficha.
    exhaustionLevel: int = Field(default=0, ge=0, le=6)
    encumbrance: Literal["light", "heavy", "overloaded"] = "light"
    legendaryActionsMax: int = Field(default=0, ge=0)
    # Criaturas com dois turnos por rodada (o segundo na iniciativa - 10).
    turnsPerRound: int = Field(default=1, ge=1, le=2)
    legendaryActionsRemaining: int = Field(default=0, ge=0)


class CombatSession(BaseModel):
    session_id: str
    turn_index: int = 0
    # A ordem dos IDs define a iniciativa
    turn_order: list[str]
    # Mapa de ID -> Combatant
    combatants: dict[str, Combatant]
    logs: list[str] = []
    last_event: dict | None = None
    gmClientId: str | None = None
    combatantOwners: dict[str, str] = Field(default_factory=dict)
