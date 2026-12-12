"""Notas de atualização do Livro de Regras (10/12/2026) no servidor."""

import unittest
from unittest.mock import patch

from app.models.domain import CombatWeaponData
from tests.test_combat_regressions import MemoryManager, actor, session


class DeathSave(unittest.IsolatedAsyncioTestCase):
    async def roll(self, d20, constitution):
        from app.services.engine import GameLogic

        hero = actor(
            "hero", type="player", hp={"current": 0, "max": 20},
            attributes={"Constituição": {"name": "Constituição", "value": 10 + 2 * constitution, "modifier": constitution}},
        )
        manager = MemoryManager(session(hero))
        engine = GameLogic(manager)
        gm = {"client_id": None, "role": None, "player_id": None}
        with patch("app.managers.connection.manager", manager):
            await engine.handle_message("room", {"type": "GM_CONNECT", "payload": {"clientId": "gm-1"}}, gm)
            await engine.handle_message(
                "room", {"type": "ROLL_DEATH_SAVE", "payload": {"clientId": "gm-1", "combatantId": "hero", "rollValue": d20}}, gm
            )
        saves = (await manager.get_state("room")).combatants["hero"].deathSaves
        return saves.successes, saves.failures

    async def test_needs_13_with_constitution(self):
        self.assertEqual(await self.roll(12, 0), (0, 1), "12 empata com a CD e falha")
        self.assertEqual(await self.roll(13, 0), (1, 0))
        self.assertEqual(await self.roll(10, 3), (1, 0), "10 + 3 = 13")
        self.assertEqual(await self.roll(14, -2), (0, 1), "14 - 2 = 12")
        self.assertEqual(await self.roll(1, 5), (0, 2), "1 natural: duas falhas")


class WeaponProficiency(unittest.TestCase):
    def test_proficiency_flag_survives_the_model(self):
        weapon = CombatWeaponData(name="Espada", damage="1d8", attribute="Força", attackBonus=0, range="1,5m", proficient=False)
        self.assertIs(CombatWeaponData.model_validate_json(weapon.model_dump_json()).proficient, False)

    def test_total_hit_flag_survives_the_model(self):
        weapon = CombatWeaponData(name="Garras", damage="2d6+3", attribute="Força", attackBonus=0, range="1,5m",
                                  attackBonusIsTotal=True)
        restored = CombatWeaponData.model_validate_json(weapon.model_dump_json())
        self.assertEqual((restored.attackBonusIsTotal, restored.attackBonus), (True, 0))
