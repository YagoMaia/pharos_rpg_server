import asyncio
import unittest
from unittest.mock import Mock, patch

from app.models.domain import Combatant, CombatSession
from app.services.combat_utils import (
    calculate_area_damage,
    calculate_save_dc,
    get_target_save_modifier,
    resolve_saving_throw,
)
from app.services.engine import GameLogic


def make_actor(identifier, **updates):
    data = {
        "id": identifier,
        "name": identifier,
        "type": "player",
        "initiative": 10,
        "hp": {"current": 30, "max": 30},
        "focus": {"current": 10, "max": 10},
        "armorClass": 15,
        "turnActions": {"standard": True, "bonus": True, "reaction": True},
        "attributes": {
            "Destreza": {"name": "Destreza", "value": 16, "modifier": 3},
            "Inteligência": {"name": "Inteligência", "value": 18, "modifier": 4},
            "Constituição": {"name": "Constituição", "value": 14, "modifier": 2},
            "Força": {"name": "Força", "value": 10, "modifier": 0},
            "Sabedoria": {"name": "Sabedoria", "value": 12, "modifier": 1},
            "Carisma": {"name": "Carisma", "value": 8, "modifier": -1},
        },
    }
    data.update(updates)
    return Combatant(**data)


def make_session(*actors):
    return CombatSession(
        session_id="room-test",
        combatants={a.id: a for a in actors},
        turn_order=[a.id for a in actors],
        combatantOwners={a.id: f"owner-{a.id}" for a in actors},
    )


class MemoryManagerMock:
    def __init__(self, state):
        self.state = state
        self.redis = Mock(set=self.save)
        self.events = []

    async def save(self, key, value, **kwargs):
        await asyncio.sleep(0)

    async def get_state(self, session_id):
        await asyncio.sleep(0)
        return self.state

    async def broadcast_event(self, session_id, event_type, payload):
        self.events.append((event_type, payload))
        await asyncio.sleep(0)

    async def broadcast_state(self, session_id, state):
        await asyncio.sleep(0)


class TestCombatUtils(unittest.TestCase):
    def test_calculate_save_dc(self):
        attacker = make_actor("mage")
        # 8 + prof(2) + INT mod(4) = 14
        self.assertEqual(calculate_save_dc(attacker, "Inteligência"), 14)
        # 8 + prof(2) + DES mod(3) = 13
        self.assertEqual(calculate_save_dc(attacker, "Destreza"), 13)
        # Default takes highest relevant attribute (INT mod 4) -> 14
        self.assertEqual(calculate_save_dc(attacker), 14)

    def test_get_target_save_modifier(self):
        target = make_actor("target")
        self.assertEqual(get_target_save_modifier(target, "Destreza"), 3)
        self.assertEqual(get_target_save_modifier(target, "Constituição"), 2)
        self.assertEqual(get_target_save_modifier(target, "Inexistente"), 0)

    def test_resolve_saving_throw(self):
        target = make_actor("target")  # Destreza modifier = 3
        # Normal pass: 12 + 3 = 15 > 14
        res = resolve_saving_throw(target, "Destreza", save_dc=14, roll_result=12)
        self.assertTrue(res["passed"])
        self.assertEqual(res["total"], 15)

        # Livro de Regras (10/12): empate falha. 11 + 3 = 14 = CD 14
        tie = resolve_saving_throw(target, "Destreza", save_dc=14, roll_result=11)
        self.assertFalse(tie["passed"])
        self.assertFalse(res["is_crit_success"])
        self.assertFalse(res["is_crit_fail"])

        # Normal fail: 10 + 3 = 13 < 14
        res = resolve_saving_throw(target, "Destreza", save_dc=14, roll_result=10)
        self.assertFalse(res["passed"])
        self.assertEqual(res["total"], 13)

        # Critical success: natural 20 passes even if total < save_dc
        res = resolve_saving_throw(target, "Destreza", save_dc=30, roll_result=20)
        self.assertTrue(res["passed"])
        self.assertTrue(res["is_crit_success"])

        # Critical failure: natural 1 fails even if total >= save_dc
        res = resolve_saving_throw(target, "Destreza", save_dc=2, roll_result=1)
        self.assertFalse(res["passed"])
        self.assertTrue(res["is_crit_fail"])

    def test_calculate_area_damage(self):
        # Failed save takes full damage
        self.assertEqual(
            calculate_area_damage(base_damage=25, passed=False, half_on_save=True), 25
        )
        # Passed save with half_on_save=True takes half rounded down (25 // 2 = 12)
        self.assertEqual(
            calculate_area_damage(base_damage=25, passed=True, half_on_save=True), 12
        )
        # Passed save with half_on_save=False takes 0
        self.assertEqual(
            calculate_area_damage(base_damage=25, passed=True, half_on_save=False), 0
        )


class TestAreaAttackSavingThrowsWS(unittest.IsolatedAsyncioTestCase):
    async def test_request_saving_throw_broadcasts_event(self):
        attacker = make_actor("caster")
        target1 = make_actor("t1")
        target2 = make_actor("t2")
        state = make_session(attacker, target1, target2)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        payload = {
            "attackerId": "caster",
            "actionName": "Bola de Fogo",
            "attribute": "Destreza",
            "saveDC": 14,
            "baseDamage": 28,
            "halfOnSave": True,
            "targetIds": ["t1", "t2"],
        }

        # Attacker player sends REQUEST_SAVING_THROW
        identity = {
            "role": "player",
            "client_id": "owner-caster",
        }
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "REQUEST_SAVING_THROW", "payload": payload},
                identity,
            )

        self.assertEqual(len(mock_manager.events), 2)
        event_types = [e[0] for e in mock_manager.events]
        self.assertIn("REQUEST_SAVING_THROW", event_types)
        self.assertIn("SAVING_THROW_REQUESTED", event_types)
        event_payload = mock_manager.events[0][1]
        self.assertEqual(event_payload["attackerId"], "caster")
        self.assertEqual(event_payload["actionName"], "Bola de Fogo")
        self.assertEqual(event_payload["attribute"], "Destreza")
        self.assertEqual(event_payload["saveAttribute"], "Destreza")
        self.assertEqual(event_payload["saveDC"], 14)
        self.assertEqual(event_payload["baseDamage"], 28)
        self.assertTrue(event_payload["halfOnSave"])
        self.assertEqual(event_payload["targetIds"], ["t1", "t2"])
        self.assertIn("requestId", event_payload)
        self.assertEqual(event_payload["requestId"], event_payload["attackId"])

    async def test_request_saving_throw_with_frontend_aliases(self):
        attacker = make_actor("caster")
        target1 = make_actor("t1")
        state = make_session(attacker, target1)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        frontend_payload = {
            "attackId": "area_999",
            "attackerId": "caster",
            "attackerName": "Mago",
            "actionName": "Sopro de Gelo",
            "saveAttribute": "Constituição",
            "saveDC": 13,
            "baseDamage": 15,
            "halfOnSave": True,
            "targetIds": ["t1"],
        }

        identity = {
            "role": "player",
            "client_id": "owner-caster",
        }
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "REQUEST_SAVING_THROW", "payload": frontend_payload},
                identity,
            )

        self.assertEqual(len(mock_manager.events), 2)
        event_payload = mock_manager.events[0][1]
        self.assertEqual(event_payload["attribute"], "Constituição")
        self.assertEqual(event_payload["saveAttribute"], "Constituição")
        self.assertEqual(event_payload["requestId"], "area_999")
        self.assertEqual(event_payload["attackId"], "area_999")

    async def test_request_saving_throw_fails_if_unauthorized(self):
        attacker = make_actor("caster")
        target1 = make_actor("t1")
        state = make_session(attacker, target1)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        payload = {
            "attackerId": "caster",
            "actionName": "Bola de Fogo",
            "attribute": "Destreza",
            "saveDC": 14,
            "targetIds": ["t1"],
        }

        # Another player tries to request saving throw for caster
        identity = {
            "role": "player",
            "client_id": "other-user",
        }
        with (
            patch("app.managers.connection.manager", mock_manager),
            self.assertRaises(ValueError),
        ):
                await engine.handle_message(
                    state.session_id,
                    {"type": "REQUEST_SAVING_THROW", "payload": payload},
                    identity,
                )

    async def test_submit_saving_throw_resolves_and_broadcasts(self):
        attacker = make_actor("caster")
        target1 = make_actor("t1")  # Destreza mod = 3
        state = make_session(attacker, target1)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        payload = {
            "requestId": "req-123",
            "combatantId": "t1",
            "rollValue": 10,  # 10 + 3 = 13 < 15 -> Fails
            "attribute": "Destreza",
            "saveDC": 15,
            "baseDamage": 20,
            "halfOnSave": True,
        }

        identity = {
            "role": "player",
            "client_id": "owner-t1",
        }
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "SUBMIT_SAVING_THROW", "payload": payload},
                identity,
            )

        self.assertEqual(len(mock_manager.events), 2)
        event_types = [e[0] for e in mock_manager.events]
        self.assertIn("SAVING_THROW_ROLLED", event_types)
        self.assertIn("SAVING_THROW_SUBMITTED", event_types)
        event_payload = mock_manager.events[0][1]
        self.assertEqual(event_payload["requestId"], "req-123")
        self.assertEqual(event_payload["attackId"], "req-123")
        self.assertEqual(event_payload["combatantId"], "t1")
        self.assertEqual(event_payload["targetId"], "t1")
        self.assertEqual(event_payload["rollValue"], 10)
        self.assertEqual(event_payload["roll"], 10)
        self.assertEqual(event_payload["modifier"], 3)
        self.assertEqual(event_payload["total"], 13)
        self.assertFalse(event_payload["passed"])
        self.assertEqual(event_payload["damageAmount"], 20)

    async def test_submit_saving_throw_with_frontend_format(self):
        attacker = make_actor("caster")
        target1 = make_actor("t1")  # Destreza mod = 3
        state = make_session(attacker, target1)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        frontend_payload = {
            "attackId": "area_555",
            "targetId": "t1",
            "targetName": "Target 1",
            "roll": 18,
            "total": 21,
            "passed": True,
            "damageAmount": 10,
        }

        identity = {
            "role": "player",
            "client_id": "owner-t1",
        }
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "SUBMIT_SAVING_THROW", "payload": frontend_payload},
                identity,
            )

        self.assertEqual(len(mock_manager.events), 2)
        event_payload = mock_manager.events[0][1]
        self.assertEqual(event_payload["attackId"], "area_555")
        self.assertEqual(event_payload["targetId"], "t1")
        self.assertEqual(event_payload["roll"], 18)
        self.assertEqual(event_payload["total"], 21)
        self.assertTrue(event_payload["passed"])
        self.assertEqual(event_payload["damageAmount"], 10)

    async def test_submit_saving_throw_with_success_and_half_damage(self):
        attacker = make_actor("caster")
        target1 = make_actor("t1")  # Destreza mod = 3
        state = make_session(attacker, target1)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        payload = {
            "requestId": "req-456",
            "combatantId": "t1",
            "rollValue": 13,  # 13 + 3 = 16 > 15 -> Passes
            "attribute": "Destreza",
            "saveDC": 15,
            "baseDamage": 20,
            "halfOnSave": True,
        }

        identity = {
            "role": "player",
            "client_id": "owner-t1",
        }
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "SUBMIT_SAVING_THROW", "payload": payload},
                identity,
            )

        self.assertEqual(len(mock_manager.events), 2)
        _, event_payload = mock_manager.events[0]
        self.assertTrue(event_payload["passed"])
        self.assertEqual(event_payload["damageAmount"], 10)  # 20 // 2 = 10

    async def test_gm_can_submit_saving_throw_for_any_target(self):
        attacker = make_actor("caster")
        target1 = make_actor("t1")
        state = make_session(attacker, target1)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        payload = {
            "requestId": "req-789",
            "combatantId": "t1",
            "rollValue": 20,  # Natural 20
            "attribute": "Destreza",
            "saveDC": 25,
            "baseDamage": 30,
            "halfOnSave": True,
        }

        gm_identity = {
            "role": "gm",
            "client_id": "gm-client",
        }
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "SUBMIT_SAVING_THROW", "payload": payload},
                gm_identity,
            )

        self.assertEqual(len(mock_manager.events), 2)
        _, event_payload = mock_manager.events[0]
        self.assertTrue(event_payload["passed"])
        self.assertTrue(event_payload["isCritSuccess"])
        self.assertEqual(event_payload["damageAmount"], 15)  # 30 // 2

    async def test_submit_saving_throw_recalculates_stale_client_damage(self):
        attacker = make_actor("caster")
        target1 = make_actor("t1")  # Destreza mod = 3
        state = make_session(attacker, target1)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        # Cliente enviou damageAmount=0 defasado, mas com attribute/saveDC/baseDamage válidos:
        # 13 + 3 = 16 > 15 (Passou) -> metade de 25 = 12
        payload = {
            "requestId": "req-stale",
            "combatantId": "t1",
            "rollValue": 13,
            "attribute": "Destreza",
            "saveDC": 15,
            "baseDamage": 25,
            "halfOnSave": True,
            "damageAmount": 0,
        }
        identity = {"role": "player", "client_id": "owner-t1"}
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "SUBMIT_SAVING_THROW", "payload": payload},
                identity,
            )

        _, event_payload = mock_manager.events[0]
        self.assertTrue(event_payload["passed"])
        self.assertEqual(event_payload["damageAmount"], 12)

    async def test_resolve_action_multi_logs_resisted_targets_and_includes_attacker_name(self):
        attacker = make_actor("caster", name="Mago Ignis")
        target1 = make_actor("t1", name="Goblin A")
        target2 = make_actor("t2", name="Goblin B")
        state = make_session(attacker, target1, target2)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        payload = {
            "attackerId": "caster",
            "actionName": "Onda de Tremor",
            "costType": "standard",
            "focusCost": 4,
            "damageAmount": 0,
            "healingAmount": 0,
            "targets": [
                {"targetId": "t1", "damageAmount": 0, "healingAmount": 0},
                {"targetId": "t2", "damageAmount": 0, "healingAmount": 0},
            ],
        }
        identity = {"role": "player", "client_id": "owner-caster"}
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "RESOLVE_ACTION", "payload": payload},
                identity,
            )

        self.assertEqual(len(mock_manager.events), 1)
        event_type, event_payload = mock_manager.events[0]
        self.assertEqual(event_type, "ACTION_RESOLVED")
        self.assertEqual(event_payload["attackerName"], "Mago Ignis")
        self.assertIn("Goblin A resistiu (0 dano)", event_payload["log"])
        self.assertIn("Goblin B resistiu (0 dano)", event_payload["log"])
        self.assertNotIn("sem alvos válidos", event_payload["log"])

    async def test_request_saving_throw_broadcasts_effect_description_and_condition(self):
        attacker = make_actor("corsario", name="Corsário")
        target = make_actor("t1", name="Bandido")
        state = make_session(attacker, target)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        payload = {
            "attackerId": "corsario",
            "actionName": "Truque Sujo",
            "saveAttribute": "Constituição",
            "saveDC": 14,
            "baseDamage": 0,
            "halfOnSave": False,
            "effectDescription": "Cego ou Prostrado até o final do próximo turno",
            "conditionOnFail": "Cego",
            "targetIds": ["t1"],
        }
        identity = {"role": "player", "client_id": "owner-corsario"}
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "REQUEST_SAVING_THROW", "payload": payload},
                identity,
            )

        self.assertEqual(len(mock_manager.events), 2)
        _, event_payload = mock_manager.events[0]
        self.assertEqual(
            event_payload["effectDescription"],
            "Cego ou Prostrado até o final do próximo turno",
        )
        self.assertEqual(event_payload["conditionOnFail"], "Cego")
        self.assertIn("Truque Sujo", event_payload["log"])

    async def test_resolve_action_effect_save_applies_condition_and_broadcasts_condition_update(self):
        attacker = make_actor("corsario", name="Corsário")
        target = make_actor("t1", name="Bandido")
        state = make_session(attacker, target)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        payload = {
            "attackerId": "corsario",
            "actionName": "Truque Sujo",
            "costType": "bonus",
            "focusCost": 2,
            "damageAmount": 0,
            "healingAmount": 0,
            "targets": [{"targetId": "t1", "damageAmount": 0, "healingAmount": 0}],
            "appliedConditions": [
                {
                    "targetId": "t1",
                    "conditionName": "Cego",
                    "durationTurns": 1,
                    "description": "Cego até o final do próximo turno",
                }
            ],
        }
        identity = {"role": "player", "client_id": "owner-corsario"}
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "RESOLVE_ACTION", "payload": payload},
                identity,
            )

        event_types = [et for et, _ in mock_manager.events]
        self.assertIn("ACTION_RESOLVED", event_types)
        self.assertIn("CONDITION_UPDATE", event_types)
        action_payload = mock_manager.events[0][1]
        self.assertIn("Bandido afetado", action_payload["log"])
        self.assertIn("ficou Cego", action_payload["log"])
        self.assertNotIn("resistiu (0 dano)", action_payload["log"])
        self.assertEqual(len(state.combatants["t1"].conditions), 1)
        self.assertEqual(state.combatants["t1"].conditions[0].name, "Cego")

    async def test_submit_saving_throw_auto_fails_paralyzed_on_dex(self):
        from app.models.domain import ActiveCondition

        attacker = make_actor("caster")
        target = make_actor("t1", name="Alvo Paralisado")
        target.conditions.append(
            ActiveCondition(
                id="cond-1",
                name="Paralisado",
                appliedAtTurn=0,
                durationTurns=1,
                sourceId="caster",
                description="Paralisado",
            )
        )
        state = make_session(attacker, target)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        payload = {
            "requestId": "req-auto",
            "combatantId": "t1",
            "rollValue": 20,  # Até 20 natural falha se Paralisado em DES
            "attribute": "Destreza",
            "saveDC": 12,
            "baseDamage": 18,
            "halfOnSave": True,
        }
        identity = {"role": "player", "client_id": "owner-t1"}
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "SUBMIT_SAVING_THROW", "payload": payload},
                identity,
            )

        _, event_payload = mock_manager.events[0]
        self.assertFalse(event_payload["passed"])
        self.assertEqual(event_payload["damageAmount"], 18)
        self.assertIn("FALHA AUTOMÁTICA", event_payload["log"])

    async def test_resolve_action_medicine_revives_dying_target_and_resets_death_saves(self):
        medic = make_actor("medic", name="Curandeira")
        fallen = make_actor(
            "fallen",
            name="Aliado Caído",
            hp={"current": 0, "max": 20},
            deathSaves={"successes": 1, "failures": 2},
        )
        state = make_session(medic, fallen)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        payload = {
            "attackerId": "medic",
            "targetId": "fallen",
            "actionName": "Medicina (Estabilizar)",
            "costType": "standard",
            "focusCost": 0,
            "damageAmount": 0,
            "healingAmount": 1,
        }
        identity = {"role": "player", "client_id": "owner-medic"}
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "RESOLVE_ACTION", "payload": payload},
                identity,
            )

        self.assertEqual(state.combatants["fallen"].hp.current, 1)
        self.assertEqual(state.combatants["fallen"].deathSaves.successes, 0)
        self.assertEqual(state.combatants["fallen"].deathSaves.failures, 0)

    async def test_player_update_focus_syncs_and_broadcasts_focus_update(self):
        hero = make_actor("hero", name="Kuro", focus={"current": 10, "max": 12})
        state = make_session(hero)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        identity = {"role": "player", "client_id": "owner-hero"}
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {
                    "type": "UPDATE_FOCUS",
                    "payload": {"combatantId": "hero", "newFocus": 7},
                },
                identity,
            )

        self.assertEqual(state.combatants["hero"].focus.current, 7)
        self.assertEqual(len(mock_manager.events), 1)
        event_name, event_payload = mock_manager.events[0]
        self.assertEqual(event_name, "FOCUS_UPDATE")
        self.assertEqual(event_payload["combatantId"], "hero")
        self.assertEqual(event_payload["newFocus"], 7)

    async def test_gm_heal_revives_dying_target_and_resets_death_saves(self):
        fallen = make_actor(
            "fallen",
            name="Aliado Caído",
            hp={"current": 0, "max": 20},
            deathSaves={"successes": 2, "failures": 1},
        )
        state = make_session(fallen)
        mock_manager = MemoryManagerMock(state)

        engine = GameLogic(mock_manager)
        gm_identity = {"role": "gm", "client_id": "gm-client"}
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {
                    "type": "GM_UPDATE_COMBATANT",
                    "payload": {
                        "combatantId": "fallen",
                        "field": "hp_current",
                        "value": 5,
                    },
                },
                gm_identity,
            )

        self.assertEqual(state.combatants["fallen"].hp.current, 5)
        self.assertEqual(state.combatants["fallen"].deathSaves.successes, 0)
        self.assertEqual(state.combatants["fallen"].deathSaves.failures, 0)


    async def _submit_save(self, payload):
        state = make_session(make_actor("caster"), make_actor("t1"))  # Destreza mod = 3
        mock_manager = MemoryManagerMock(state)
        engine = GameLogic(mock_manager)
        identity = {"role": "player", "client_id": "owner-t1"}
        with patch("app.managers.connection.manager", mock_manager):
            await engine.handle_message(
                state.session_id,
                {"type": "SUBMIT_SAVING_THROW", "payload": payload},
                identity,
            )
        return state, mock_manager.events[0][1]

    async def test_submit_saving_throw_tie_fails(self):
        # 12 + 3 = 15 contra CD 15: empate falha (dano cheio).
        _, event = await self._submit_save(
            {
                "requestId": "req-tie",
                "combatantId": "t1",
                "rollValue": 12,
                "attribute": "Destreza",
                "saveDC": 15,
                "baseDamage": 20,
                "halfOnSave": True,
            }
        )
        self.assertEqual(event["total"], 15)
        self.assertFalse(event["passed"])
        self.assertEqual(event["damageAmount"], 20)

    async def test_submit_saving_throw_tie_ignores_stale_client_passed(self):
        # Cliente antigo (empate passava) envia passed=True: com atributo e CD
        # o servidor recalcula e o empate continua falhando.
        _, event = await self._submit_save(
            {
                "requestId": "req-tie-old",
                "combatantId": "t1",
                "rollValue": 12,
                "total": 15,
                "passed": True,
                "attribute": "Destreza",
                "saveDC": 15,
                "baseDamage": 20,
                "halfOnSave": True,
            }
        )
        self.assertFalse(event["passed"])
        self.assertEqual(event["damageAmount"], 20)

    async def test_submit_saving_throw_tie_fails_without_attribute(self):
        # Sem atributo (caminho manual) e sem passed: total == CD falha.
        _, event = await self._submit_save(
            {
                "requestId": "req-tie-manual",
                "combatantId": "t1",
                "rollValue": 10,
                "total": 15,
                "saveDC": 15,
                "baseDamage": 20,
                "halfOnSave": True,
            }
        )
        self.assertFalse(event["passed"])
        self.assertEqual(event["damageAmount"], 20)

if __name__ == "__main__":
    unittest.main()
