"""Criatura com dois turnos por rodada: o segundo na iniciativa - 10."""

import unittest
from unittest.mock import patch

from app.services.turn_order import actor_id, turn_number
from tests.test_combat_regressions import MemoryManager, actor, session


class TwoTurnsPerRound(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from app.services.engine import GameLogic

        # Ordem: dragão (18), heroi (12), dragão::2 (8), goblin (5).
        state = session(actor("heroi", type="player", initiative=12), actor("goblin", initiative=5))
        state.turn_index = 0
        self.manager = MemoryManager(state)
        self.engine = GameLogic(self.manager)
        self.gm = {"client_id": None, "role": None, "player_id": None}
        await self.send("GM_CONNECT", {"clientId": "gm-1"})
        dragon = actor(
            "dragao", initiative=18, turnsPerRound=2,
            conditions=[{"id": "c1", "name": "Cego", "appliedAtTurn": 0, "sourceId": "gm", "description": "", "durationTurns": 2,
                         "saveAttribute": "Constituição", "saveDC": 10}],
        )
        await self.send("GM_ADD_NPC", {"clientId": "gm-1", **dragon.model_dump()})

    async def send(self, kind, payload):
        with patch("app.managers.connection.manager", self.manager):
            await self.engine.handle_message("room", {"type": kind, "payload": payload}, self.gm)

    async def state(self):
        return await self.manager.get_state("room")

    async def active(self):
        s = await self.state()
        entry = s.turn_order[s.turn_index]
        return actor_id(entry), turn_number(entry)

    async def test_second_turn_enters_at_initiative_minus_10(self):
        s = await self.state()
        self.assertEqual(s.turn_order, ["dragao", "heroi", "dragao::2", "goblin"])
        self.assertEqual(s.turn_order[s.turn_index], "heroi", "adicionar não muda de quem é o turno")

    async def test_actions_renew_each_turn_and_duration_counts_once_per_round(self):
        turns = []
        for _ in range(4):
            await self.send("END_TURN", {"clientId": "gm-1"})
            who, number = await self.active()
            s = await self.state()
            turns.append((who, number, s.combatants["dragao"].conditions[0].durationTurns if s.combatants["dragao"].conditions else 0))
            if who == "dragao":
                self.assertTrue(s.combatants["dragao"].turnActions.standard, "ações renovadas no turno")
                # Gasta a ação para ver que o próximo turno renova de novo.
                s.combatants["dragao"].turnActions.standard = False
                self.manager.raw = s.model_dump_json()
        # heroi -> dragão::2 -> goblin -> dragão -> heroi
        self.assertEqual([(w, n) for w, n, _ in turns], [("dragao", 2), ("goblin", 1), ("dragao", 1), ("heroi", 1)])
        # Duração 2: o 2º turno da 1ª rodada não desconta; o 1º turno da rodada seguinte desconta.
        self.assertEqual([d for _, _, d in turns][:3], [2, 2, 1])
        log = (await self.state()).logs
        self.assertTrue(any("(2º turno)" in line for line in log))

    async def test_end_turn_and_condition_save_on_the_second_turn(self):
        await self.send("END_TURN", {"clientId": "gm-1"})
        self.assertEqual(await self.active(), ("dragao", 2))
        await self.send("CONDITION_SAVE", {"clientId": "gm-1", "combatantId": "dragao", "conditionId": "c1", "total": 30, "roll": 20})
        self.assertEqual((await self.state()).combatants["dragao"].conditions, [], "salvaguarda aceita no 2º turno")

    async def test_condition_save_is_refused_on_the_first_turn(self):
        for _ in range(3):  # heroi -> dragão::2 -> goblin -> dragão
            await self.send("END_TURN", {"clientId": "gm-1"})
        self.assertEqual(await self.active(), ("dragao", 1))
        with self.assertRaisesRegex(ValueError, "último turno"):
            await self.send("CONDITION_SAVE", {"clientId": "gm-1", "combatantId": "dragao", "conditionId": "c1", "total": 30, "roll": 20})
        conditions = (await self.state()).combatants["dragao"].conditions
        self.assertEqual([c.id for c in conditions], ["c1"], "no 1º turno a salvaguarda é recusada")
        self.assertFalse(conditions[0].saveAttempted)

    async def test_save_attempt_resets_only_on_the_first_turn(self):
        s = await self.state()
        s.combatants["dragao"].conditions[0].saveAttempted = True
        self.manager.raw = s.model_dump_json()
        await self.send("END_TURN", {"clientId": "gm-1"})
        self.assertEqual(await self.active(), ("dragao", 2))
        self.assertTrue((await self.state()).combatants["dragao"].conditions[0].saveAttempted, "o 2º turno não libera outra tentativa")
        for _ in range(2):  # goblin -> dragão (nova rodada)
            await self.send("END_TURN", {"clientId": "gm-1"})
        self.assertEqual(await self.active(), ("dragao", 1))
        self.assertFalse((await self.state()).combatants["dragao"].conditions[0].saveAttempted)

    async def test_removing_the_creature_removes_both_turns(self):
        await self.send("GM_REMOVE_COMBATANT", {"clientId": "gm-1", "combatantId": "dragao"})
        s = await self.state()
        self.assertEqual(s.turn_order, ["heroi", "goblin"])
        self.assertEqual(s.turn_order[s.turn_index], "heroi")
