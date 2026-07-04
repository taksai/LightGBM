# -*- coding: utf-8 -*-
"""pokepilot.base_pilot — パイロットの共通インターフェースとベースライン実装。

外部コード(第三者のパイロット)は BasePilot を継承して take_turn() を
実装すれば arena.py にそのまま参加できる。
"""

from __future__ import annotations

import random

from engine import DARK, TurnAPI


class BasePilot:
    """全パイロットの基底。エンジンから呼ばれるフックの既定実装を持つ。"""

    name = "base"

    # -- セットアップ: 初手のたねからバトル場/ベンチを決める ------------------
    def choose_setup(self, game, player, basics):
        active = max(basics, key=lambda s: self.setup_score(s))
        bench = [b for b in basics if b is not active]
        return active, bench

    def setup_score(self, spec) -> float:
        return spec.hp

    # -- きぜつ後に前に出すポケモン -------------------------------------------
    def choose_active(self, game, player):
        return max(player.bench, key=lambda s: s.hp_left)

    # -- サーチ/ていさつしれい等で複数から1枚選ぶ ------------------------------
    def pick_card(self, api: TurnAPI, cards):
        return cards[0]

    # -- カースドボムの的 (エンジンから聞かれる既定) ---------------------------
    def choose_bomb_target(self, api: TurnAPI):
        targets = api.opp.in_play()
        return max(targets, key=lambda s: s.spec.prize * 1000 - s.hp_left) \
            if targets else None

    # -- 1ターンの行動 ---------------------------------------------------------
    def take_turn(self, api: TurnAPI):
        raise NotImplementedError


# ---------------------------------------------------------------- helpers

def hand_names(player):
    return [c.name for c in player.hand]


def evolutions_in_hand(player, slot):
    return [c for c in player.hand
            if c.kind == "pokemon" and c.evolves_from == slot.spec.name]


def best_attack_damage(slot, defender=None):
    """支払えるワザの最大打点(弱点込み)。"""
    best = 0
    for a in slot.spec.attacks:
        if slot.can_pay(a.cost):
            d = a.damage
            if defender is not None and defender.spec.weakness == slot.spec.ptype:
                d *= 2
            best = max(best, d)
    return best


# ---------------------------------------------------------------- baselines

class RandomPilot(BasePilot):
    """完全ランダムに近い最弱ベースライン。"""

    name = "random"

    def __init__(self, seed=None):
        self.rng = random.Random(seed)

    def take_turn(self, api: TurnAPI):
        me = api.me
        for c in list(me.hand):
            if c.is_basic and len(me.bench) < 5 and self.rng.random() < 0.8:
                api.play_basic(c)
        for slot in list(me.in_play()):
            for ev in evolutions_in_hand(me, slot):
                if self.rng.random() < 0.8:
                    api.evolve(slot, ev)
                    break
        energies = [c for c in me.hand if c.kind == "energy"]
        if energies and me.in_play():
            api.attach_energy(self.rng.choice(me.in_play()),
                              self.rng.choice(energies).energy_type)
        if me.active:
            for a in me.active.spec.attacks:
                if me.active.can_pay(a.cost):
                    api.attack(a.name,
                               snipe_target=(self.rng.choice(api.opp.bench)
                                             if api.opp.bench else None))


class GreedyPilot(BasePilot):
    """「展開して進化して最大打点で殴る」だけの実直な中堅ベースライン。
    外部コードの代表としてどのデッキでもそこそこ戦える。"""

    name = "greedy"

    # -- setup: 一番硬いのを前に -----------------------------------------------
    def setup_score(self, spec):
        return spec.hp + (100 if spec.attacks else 0)

    def take_turn(self, api: TurnAPI):
        me, opp = api.me, api.opp
        # 1. たねを全部出す
        for c in list(me.hand):
            if c.is_basic and len(me.bench) < 5:
                api.play_basic(c)
        # 2. ボールで展開
        while len(me.bench) < 4 and api.play_item("ネストボール"):
            pass
        while len(me.bench) < 4 and api.play_item("なかよしポフィン"):
            pass
        # 3. 進化先がいないならハイパーボールでサーチ
        for slot in me.in_play():
            if not evolutions_in_hand(me, slot):
                want = self._evolution_name(me, slot)
                if want and len(me.hand) > 3:
                    api.play_item("ハイパーボール", want=want)
        # 4. 進化できるだけ進化
        for slot in list(me.in_play()):
            for ev in evolutions_in_hand(me, slot):
                api.evolve(slot, ev)
                break
        # 5. エネ: アタッカー優先で手張り + ジェネレーター
        api.play_item("エレキジェネレーター")
        self._attach(api)
        # 6. サポート
        self._supporter(api)
        # 7. 逃げ/入れ替え: 前が殴れずベンチが殴れるなら交代
        self._maybe_switch(api)
        # 8. 最大打点で攻撃
        self._attack(api)

    def _evolution_name(self, me, slot):
        for c in me.deck:
            if c.kind == "pokemon" and c.evolves_from == slot.spec.name:
                return c.name
        return None

    def _attacker_score(self, slot):
        return max((a.damage for a in slot.spec.attacks), default=0)

    def _attach(self, api: TurnAPI):
        me = api.me
        cands = sorted(me.in_play(), key=self._attacker_score, reverse=True)
        for slot in cands:
            for a in sorted(slot.spec.attacks, key=lambda a: -a.damage):
                if slot.can_pay(a.cost):
                    continue
                for e in a.cost:
                    if e == "C":
                        card = me.find_hand(lambda c: c.kind == "energy")
                        etype = card.energy_type if card else None
                    else:
                        etype = e
                    if etype and api.attach_energy(slot, etype):
                        return
        # 余りは前に
        card = me.find_hand(lambda c: c.kind == "energy")
        if card and me.active:
            api.attach_energy(me.active, card.energy_type)

    def _supporter(self, api: TurnAPI):
        me, opp = api.me, api.opp
        # とどめを刺せるならボス
        if me.active:
            dmg = best_attack_damage(me.active)
            targets = [s for s in opp.bench
                       if s.hp_left <= dmg and s.spec.prize >= 2]
            if targets and api.play_supporter(
                    "ボスの指令",
                    target=max(targets, key=lambda s: s.spec.prize)):
                return
        if len(me.hand) <= 4 and api.play_supporter("博士の研究"):
            return
        if opp.prizes_remaining() <= 2 and api.play_supporter("ナンジャモ"):
            return
        api.play_supporter("アカマツ", types=self._two_types(me),
                           attach_to=me.active)

    def _two_types(self, me):
        types = []
        for c in me.deck:
            if c.kind == "energy" and c.energy_type not in types:
                types.append(c.energy_type)
        return (types + [None, None])[:2]

    def _maybe_switch(self, api: TurnAPI):
        me = api.me
        if me.active is None or best_attack_damage(me.active) > 0:
            return
        ready = [s for s in me.bench if best_attack_damage(s) > 0]
        if not ready:
            return
        target = max(ready, key=best_attack_damage)
        if not api.play_item("ポケモンいれかえ", target=target):
            api.retreat(target)

    def _attack(self, api: TurnAPI):
        me, opp = api.me, api.opp
        if me.active is None or opp.active is None:
            return
        best = None
        for a in me.active.spec.attacks:
            if not me.active.can_pay(a.cost):
                continue
            d = a.damage
            if opp.active.spec.weakness == me.active.spec.ptype:
                d *= 2
            score = d + (1000 if d >= opp.active.hp_left else 0)
            if best is None or score > best[0]:
                best = (score, a)
        if best:
            snipe = min(opp.bench, key=lambda s: s.hp_left) if opp.bench else None
            api.attack(best[1].name, snipe_target=snipe)
