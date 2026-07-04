# -*- coding: utf-8 -*-
"""pokepilot.engine — 簡易ポケカ対戦エンジン。

ドラパルトex / メガスターミーex などのデッキパイロット同士を対戦させるための
簡略化ルールエンジン。実カードのルールを次のように単純化している:

- 特殊状態(どく・マヒ等)、スタジアム、ポケモンのどうぐは未実装
- 弱点は×2、抵抗力は未実装
- 先攻1ターン目: ワザ不可・サポート不可
- 進化: 出したターン/自分の最初の番は不可
- メガシンカex: きぜつ時にサイド3枚 (spec.prize=3 で表現)
- 「ダメカンをのせる」効果と「ワザのダメージ」は区別する
  (ベンチバリアはワザのダメージのみ防ぐ)

パイロットは BasePilot を継承し take_turn() の中で TurnAPI を通じて
行動する。不正な行動は False が返るだけで副作用はない。
"""

from __future__ import annotations

import random
from dataclasses import dataclass

# ---------------------------------------------------------------- card model

WATER, PSYCHIC, FIRE, DARK, LIGHTNING, FIGHTING, GRASS, DRAGON, COLORLESS = (
    "W", "P", "R", "D", "L", "F", "G", "N", "C")


@dataclass(frozen=True)
class Attack:
    name: str
    cost: tuple                 # 例 ("W",) / ("C", "C", "C")。C は任意エネで支払う
    damage: int = 0             # バトル場への「ワザのダメージ」(弱点計算あり)
    bench_snipe: int = 0        # ベンチ1匹への「ワザのダメージ」(バリアで防げる)
    bench_counters: int = 0     # ベンチに自由配分する「ダメカン」個数 (防げない)
    ignores_effects: bool = False
    goods_lock: bool = False    # 相手の次の番、グッズ使用不可


@dataclass(frozen=True)
class Spec:
    name: str
    kind: str = "pokemon"       # pokemon / item / supporter / energy
    hp: int = 0
    stage: int = 0
    evolves_from: str | None = None
    ptype: str = COLORLESS
    weakness: str | None = None
    retreat: int = 1
    attacks: tuple = ()
    ability: str | None = None
    is_ex: bool = False
    prize: int = 1              # きぜつ時に相手が取るサイド枚数 (メガ=3)
    energy_type: str | None = None

    @property
    def is_basic(self) -> bool:
        return self.kind == "pokemon" and self.stage == 0

    def attack(self, name: str) -> Attack | None:
        for a in self.attacks:
            if a.name == name:
                return a
        return None


class Slot:
    """場に出ているポケモン1匹。"""

    def __init__(self, spec: Spec, turn: int):
        self.spec = spec
        self.damage = 0                 # 乗っているダメージ量 (ダメカン×10)
        self.energy: list[str] = []     # 付いている基本エネのタイプ
        self.entered_turn = turn        # 場に出た(=このカードになった)番号
        self.stack: list[Spec] = [spec]  # 進化元を含むカードの山
        self.ability_used = False       # 1ターン1回系特性の使用済みフラグ

    # -- helpers ---------------------------------------------------------
    @property
    def hp_left(self) -> int:
        return self.spec.hp - self.damage

    @property
    def counters(self) -> int:
        return self.damage // 10

    def can_pay(self, cost: tuple) -> bool:
        pool = list(self.energy)
        for c in cost:
            if c == COLORLESS:
                continue
            if c in pool:
                pool.remove(c)
            else:
                return False
        return len(pool) >= sum(1 for c in cost if c == COLORLESS)

    def pay_retreat(self) -> bool:
        n = self.spec.retreat
        if len(self.energy) < n:
            return False
        for _ in range(n):
            self.energy.pop()
        return True

    def __repr__(self):
        return f"<{self.spec.name} {self.hp_left}/{self.spec.hp} E={''.join(self.energy)}>"


# ---------------------------------------------------------------- player

class Player:
    def __init__(self, name: str, deck: list[Spec], pilot, rng: random.Random):
        self.name = name
        self.pilot = pilot
        self.rng = rng
        self.deck = list(deck)
        rng.shuffle(self.deck)
        self.hand: list[Spec] = []
        self.discard: list[Spec] = []
        self.prizes: list[Spec] = []
        self.active: Slot | None = None
        self.bench: list[Slot] = []
        self.turn_count = 0             # 自分の番を何回始めたか
        self.goods_locked = False       # 次の自分の番グッズ不可
        # 1ターンごとのフラグ
        self.supporter_used = False
        self.energy_attached = False
        self.retreated = False

    # -- queries ---------------------------------------------------------
    def in_play(self) -> list[Slot]:
        return ([self.active] if self.active else []) + list(self.bench)

    def prizes_remaining(self) -> int:
        return len(self.prizes)

    def has_ability(self, ability: str) -> bool:
        return any(s.spec.ability == ability for s in self.in_play())

    def find_hand(self, pred) -> Spec | None:
        for c in self.hand:
            if pred(c):
                return c
        return None

    def remove_from_hand(self, spec: Spec) -> bool:
        for i, c in enumerate(self.hand):
            if c is spec or c.name == spec.name:
                del self.hand[i]
                return True
        return False

    def draw(self, n: int) -> bool:
        """n枚引く。山札が尽きたら False (=敗北条件は呼び出し側で処理)。"""
        for _ in range(n):
            if not self.deck:
                return False
            self.hand.append(self.deck.pop(0))
        return True

    def search_deck(self, pred, n: int = 1) -> list[Spec]:
        found = []
        for c in list(self.deck):
            if len(found) >= n:
                break
            if pred(c):
                self.deck.remove(c)
                found.append(c)
        self.rng.shuffle(self.deck)
        return found


# ---------------------------------------------------------------- game

class Game:
    MAX_PLAYER_TURNS = 60

    def __init__(self, deck_a, deck_b, pilot_a, pilot_b, seed=None, verbose=False):
        self.rng = random.Random(seed)
        self.verbose = verbose
        self.players = [
            Player("P0", deck_a, pilot_a, self.rng),
            Player("P1", deck_b, pilot_b, self.rng),
        ]
        self.current = 0
        self.global_turn = 0
        self.winner: int | None = None
        self.turn_attacked = False

    # -- logging ----------------------------------------------------------
    def log(self, msg: str):
        if self.verbose:
            print(f"[T{self.global_turn}:{self.players[self.current].name}] {msg}")

    # -- setup ------------------------------------------------------------
    def _opening_hand(self, p: Player):
        for _ in range(50):  # マリガン
            p.draw(7)
            if any(c.is_basic for c in p.hand):
                return
            p.deck.extend(p.hand)
            p.hand.clear()
            self.rng.shuffle(p.deck)
        raise RuntimeError("no basic pokemon in deck")

    def setup(self):
        for idx, p in enumerate(self.players):
            self._opening_hand(p)
            p.prizes = [p.deck.pop(0) for _ in range(6)]
            basics = [c for c in p.hand if c.is_basic]
            active, bench = p.pilot.choose_setup(self, p, basics)
            p.remove_from_hand(active)
            p.active = Slot(active, 0)
            for b in bench[:5]:
                if b in p.hand:
                    p.remove_from_hand(b)
                    p.bench.append(Slot(b, 0))

    # -- main loop ---------------------------------------------------------
    def run(self) -> int | None:
        self.setup()
        while self.winner is None and self.global_turn < self.MAX_PLAYER_TURNS:
            self.global_turn += 1
            p = self.players[self.current]
            p.turn_count += 1
            p.supporter_used = p.energy_attached = p.retreated = False
            self.turn_attacked = False
            for s in p.in_play():
                s.ability_used = False
            if not p.draw(1):                     # 山札切れ
                self.winner = 1 - self.current
                break
            api = TurnAPI(self, self.current)
            try:
                p.pilot.take_turn(api)
            except IllegalEnd:
                pass
            if self.winner is not None:
                break
            self._checkup()
            p.goods_locked = False                # ロックは自分の番の終わりで解除
            self.current = 1 - self.current
        if self.winner is None:                   # ターン上限: サイド差で判定
            a, b = (pl.prizes_remaining() for pl in self.players)
            self.winner = 0 if a < b else 1 if b < a else None
        return self.winner

    # -- checkup (ポケモンチェック) ----------------------------------------
    def _checkup(self):
        veils = sum(1 for pl in self.players for s in pl.in_play()
                    if s.spec.ability == "veil")
        if veils:
            for pl in self.players:
                for s in pl.in_play():
                    if s.spec.ability and s.spec.ability != "veil":
                        s.damage += 10 * veils
        self.process_kos(attacker=self.current)

    # -- knockouts ----------------------------------------------------------
    def process_kos(self, attacker: int):
        """両プレイヤーの気絶処理。attacker はサイドを先に取る側。"""
        for idx in (attacker, 1 - attacker):
            me = self.players[idx]
            opp = self.players[1 - idx]
            for s in list(opp.in_play()):
                if s.hp_left <= 0:
                    self._knock_out(opp, s, prize_to=me)
        for idx in (0, 1):
            p = self.players[idx]
            if self.winner is not None:
                return
            if p.active is None:
                if not p.bench:
                    self.winner = 1 - idx
                    return
                choice = p.pilot.choose_active(self, p)
                if choice not in p.bench:
                    choice = p.bench[0]
                p.bench.remove(choice)
                p.active = choice
        for idx in (0, 1):
            if self.players[idx].prizes_remaining() <= 0:
                self.winner = idx

    def _knock_out(self, owner: Player, slot: Slot, prize_to: Player):
        if slot is owner.active:
            owner.active = None
        elif slot in owner.bench:
            owner.bench.remove(slot)
        else:
            return
        owner.discard.extend(slot.stack)
        owner.discard.extend(Spec(name=f"{e}エネルギー", kind="energy", energy_type=e)
                             for e in slot.energy)
        take = min(slot.spec.prize, prize_to.prizes_remaining())
        for _ in range(take):
            prize_to.hand.append(prize_to.prizes.pop(0))
        self.log(f"{slot.spec.name} きぜつ → {prize_to.name} がサイド{take}枚")


class IllegalEnd(Exception):
    """パイロットが attack() 済みなのに行動を続けた場合に投げて番を終える。"""


# ---------------------------------------------------------------- turn api

class TurnAPI:
    """パイロットが1ターンの行動に使う窓口。全メソッドが合法性を検査し、
    不正なら False を返して何もしない。attack() はターンを終了させる。"""

    def __init__(self, game: Game, idx: int):
        self.game = game
        self.idx = idx

    # -- views -------------------------------------------------------------
    @property
    def me(self) -> Player:
        return self.game.players[self.idx]

    @property
    def opp(self) -> Player:
        return self.game.players[1 - self.idx]

    @property
    def is_first_players_first_turn(self) -> bool:
        return self.game.global_turn == 1

    def _guard(self):
        if self.game.turn_attacked or self.game.winner is not None:
            raise IllegalEnd

    # -- pokemon -------------------------------------------------------------
    def play_basic(self, spec: Spec) -> bool:
        self._guard()
        me = self.me
        if not spec.is_basic or len(me.bench) >= 5:
            return False
        if not me.remove_from_hand(spec):
            return False
        slot = Slot(spec, me.turn_count)
        me.bench.append(slot)
        self.game.log(f"ベンチに {spec.name}")
        if spec.ability == "hand_catch":          # ニャースex おくのてキャッチ
            got = me.search_deck(lambda c: c.kind == "supporter", 1)
            if got:
                picked = me.pilot.pick_card(self, got)
                me.hand.append(picked)
                self.game.log(f"おくのてキャッチ → {picked.name}")
        return True

    def evolve(self, slot: Slot, spec: Spec, bomb_target: Slot | None = None) -> bool:
        self._guard()
        me = self.me
        if slot not in me.in_play() or spec.kind != "pokemon":
            return False
        if spec.evolves_from != slot.spec.name:
            return False
        if me.turn_count < 2 or slot.entered_turn >= me.turn_count:
            return False
        if not me.remove_from_hand(spec):
            return False
        slot.stack.append(spec)
        slot.spec = spec
        slot.entered_turn = me.turn_count
        slot.ability_used = False
        self.game.log(f"{spec.evolves_from} → {spec.name} に進化")
        if spec.ability in ("cursed_bomb_5", "cursed_bomb_13"):
            n = 5 if spec.ability == "cursed_bomb_5" else 13
            target = bomb_target
            if target is None or target not in self.opp.in_play():
                target = me.pilot.choose_bomb_target(self)
            if target is not None and target in self.opp.in_play():
                target.damage += n * 10
                self.game.log(f"カースドボム {n}個 → {target.spec.name}")
            slot.damage = slot.spec.hp            # 自分は気絶
            self.game.process_kos(attacker=self.idx)
        return True

    def attach_energy(self, slot: Slot, etype: str) -> bool:
        self._guard()
        me = self.me
        if me.energy_attached or slot not in me.in_play():
            return False
        card = me.find_hand(lambda c: c.kind == "energy" and c.energy_type == etype)
        if card is None:
            return False
        me.remove_from_hand(card)
        slot.energy.append(etype)
        me.energy_attached = True
        self.game.log(f"{slot.spec.name} に {etype} エネ手張り")
        return True

    def retreat(self, new_active: Slot) -> bool:
        self._guard()
        me = self.me
        if me.retreated or me.active is None or new_active not in me.bench:
            return False
        if not me.active.pay_retreat():
            return False
        me.bench.remove(new_active)
        me.bench.append(me.active)
        me.active = new_active
        me.retreated = True
        self.game.log(f"にげる → {new_active.spec.name}")
        return True

    # -- abilities -------------------------------------------------------------
    def use_scout(self, slot: Slot) -> bool:
        """ていさつしれい: 山札上2枚を見て1枚手札、1枚は山札の上へ戻す。"""
        self._guard()
        me = self.me
        if slot not in me.in_play() or slot.spec.ability != "scout" or slot.ability_used:
            return False
        slot.ability_used = True
        top = me.deck[:2]
        if not top:
            return False
        pick = me.pilot.pick_card(self, top)
        me.deck.remove(pick)
        me.hand.append(pick)
        self.game.log(f"ていさつしれい → {pick.name}")
        return True

    def use_adrenal(self, slot: Slot, sources: list[tuple[Slot, int]],
                    target: Slot) -> bool:
        """アドレナブレイン: 悪エネ付きなら自分のダメカン3個までを相手1匹へ。"""
        self._guard()
        me = self.me
        if (slot not in me.in_play() or slot.spec.ability != "adrenal"
                or slot.ability_used or DARK not in slot.energy):
            return False
        if target not in self.opp.in_play():
            return False
        total = 0
        for src, n in sources:
            if src not in me.in_play():
                return False
            total += n
        if total == 0 or total > 3:
            return False
        for src, n in sources:
            moved = min(n, src.counters)
            src.damage -= moved * 10
            target.damage += moved * 10
        slot.ability_used = True
        self.game.log(f"アドレナブレイン {total}個 → {target.spec.name}")
        self.game.process_kos(attacker=self.idx)
        return True

    # -- trainers -------------------------------------------------------------
    def _play_trainer(self, name: str, kind: str) -> Spec | None:
        me = self.me
        card = me.find_hand(lambda c: c.kind == kind and c.name == name)
        if card is None:
            return None
        if kind == "item" and me.goods_locked:
            return None
        if kind == "supporter":
            if me.supporter_used or self.is_first_players_first_turn:
                return None
        me.remove_from_hand(card)
        me.discard.append(card)
        if kind == "supporter":
            me.supporter_used = True
        self.game.log(f"{name} を使用")
        return card

    def play_item(self, name: str, **kw) -> bool:
        self._guard()
        me, opp, g = self.me, self.opp, self.game
        card = self._play_trainer(name, "item")
        if card is None:
            return False

        if name == "なかよしポフィン":
            names = kw.get("names")               # 優先して連れてくる名前リスト
            picks = []
            if names:
                for n in names:
                    picks += me.search_deck(
                        lambda c: c.is_basic and c.hp <= 70 and c.name == n, 1)
            picks += me.search_deck(lambda c: c.is_basic and c.hp <= 70,
                                    2 - len(picks))
            for c in picks[:2]:
                if len(me.bench) < 5:
                    me.bench.append(Slot(c, me.turn_count))
                    g.log(f"  → ベンチに {c.name}")
                else:
                    me.hand.append(c)
        elif name == "ネストボール":
            names = kw.get("names")
            picks = []
            if names:
                for n in names:
                    picks += me.search_deck(
                        lambda c: c.is_basic and c.name == n, 1)
                    if picks:
                        break
            if not picks:
                picks = me.search_deck(lambda c: c.is_basic, 1)
            for c in picks[:1]:
                if len(me.bench) < 5:
                    me.bench.append(Slot(c, me.turn_count))
                    g.log(f"  → ベンチに {c.name}")
                else:
                    me.hand.append(c)
        elif name == "ハイパーボール":
            want = kw.get("want")                 # 名前 or None
            if len(me.hand) < 2:
                me.hand.append(card)
                me.discard.remove(card)
                return False
            costs = kw.get("discards")
            if not costs or len(costs) < 2:
                costs = [c for c in me.hand if c.name != (want or "")][:2]
            for c in costs[:2]:
                me.remove_from_hand(c)
                me.discard.append(c)
            pred = (lambda c: c.kind == "pokemon" and c.name == want) if want \
                else (lambda c: c.kind == "pokemon")
            got = me.search_deck(pred, 1)
            me.hand.extend(got)
        elif name == "夜のタンカ":
            want = kw.get("want")
            for c in me.discard:
                if (c.kind == "pokemon" or c.kind == "energy") and \
                        (want is None or c.name == want):
                    me.discard.remove(c)
                    me.hand.append(c)
                    break
        elif name == "カウンターキャッチャー":
            target = kw.get("target")
            if me.prizes_remaining() <= opp.prizes_remaining() or \
                    target not in opp.bench or opp.active is None:
                me.hand.append(card)
                me.discard.remove(card)
                return False
            opp.bench.remove(target)
            opp.bench.append(opp.active)
            opp.active = target
        elif name == "ポケモンいれかえ":
            target = kw.get("target")
            if target not in me.bench or me.active is None:
                me.hand.append(card)
                me.discard.remove(card)
                return False
            me.bench.remove(target)
            me.bench.append(me.active)
            me.active = target
        elif name == "エレキジェネレーター":
            targets = [s for s in me.bench if s.spec.ptype == LIGHTNING]
            got = me.search_deck(
                lambda c: c.kind == "energy" and c.energy_type == LIGHTNING, 2)
            for i, c in enumerate(got):
                if targets:
                    targets[i % len(targets)].energy.append(LIGHTNING)
                else:
                    me.deck.append(c)
        else:
            return False
        return True

    def play_supporter(self, name: str, **kw) -> bool:
        self._guard()
        me, opp, g = self.me, self.opp, self.game
        card = self._play_trainer(name, "supporter")
        if card is None:
            return False

        if name == "博士の研究":
            me.discard.extend(me.hand)
            me.hand.clear()
            me.draw(7)
        elif name == "ナンジャモ":
            for pl in (me, opp):
                pl.deck.extend(pl.hand)
                pl.hand.clear()
                g.rng.shuffle(pl.deck)
                pl.draw(pl.prizes_remaining())
        elif name == "ボスの指令":
            target = kw.get("target")
            if target not in opp.bench or opp.active is None:
                me.hand.append(card)
                me.discard.remove(card)
                me.supporter_used = False
                return False
            opp.bench.remove(target)
            opp.bench.append(opp.active)
            opp.active = target
        elif name == "アカマツ":
            t1, t2 = kw.get("types", (None, None))
            attach_to = kw.get("attach_to")
            got1 = me.search_deck(
                lambda c: c.kind == "energy" and c.energy_type == t1, 1)
            got2 = me.search_deck(
                lambda c: c.kind == "energy" and c.energy_type == t2, 1)
            if got1 and attach_to in me.in_play():
                attach_to.energy.append(got1[0].energy_type)
            elif got1:
                me.hand.extend(got1)
            me.hand.extend(got2)
        else:
            return False
        return True

    # -- attack ---------------------------------------------------------------
    def attack(self, attack_name: str, snipe_target: Slot | None = None,
               counter_plan: list[tuple[Slot, int]] | None = None) -> bool:
        self._guard()
        g, me, opp = self.game, self.me, self.opp
        if self.is_first_players_first_turn or me.active is None:
            return False
        atk = me.active.spec.attack(attack_name)
        if atk is None or not me.active.can_pay(atk.cost):
            return False
        g.turn_attacked = True
        g.log(f"{me.active.spec.name} の {atk.name}!")

        if atk.damage and opp.active is not None:
            dmg = atk.damage
            if opp.active.spec.weakness == me.active.spec.ptype:
                dmg *= 2
            opp.active.damage += dmg
            g.log(f"  {opp.active.spec.name} に {dmg}")

        if atk.bench_snipe and snipe_target is not None:
            if snipe_target in opp.bench and not opp.has_ability("bench_barrier"):
                snipe_target.damage += atk.bench_snipe
                g.log(f"  ベンチ {snipe_target.spec.name} に {atk.bench_snipe}")

        if atk.bench_counters and counter_plan:
            budget = atk.bench_counters
            for tgt, n in counter_plan:
                if tgt in opp.bench and n > 0:
                    n = min(n, budget)
                    tgt.damage += n * 10
                    budget -= n
                    g.log(f"  ダメカン{n}個 → {tgt.spec.name}")
                if budget <= 0:
                    break

        if atk.goods_lock:
            opp.goods_locked = True

        g.process_kos(attacker=self.idx)
        raise IllegalEnd
