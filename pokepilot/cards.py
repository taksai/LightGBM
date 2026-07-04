# -*- coding: utf-8 -*-
"""pokepilot.cards — カード定義とデッキリスト。

実カードを簡略化したスペック。数値は現物に寄せているが、
エンジン (engine.py) が扱える範囲に単純化している。
"""

from engine import (
    Attack, Spec,
    WATER, PSYCHIC, FIRE, DARK, LIGHTNING, FIGHTING, DRAGON, COLORLESS,
)

# ---------------------------------------------------------------- pokemon

POKEMON = {}


def _p(spec: Spec) -> Spec:
    POKEMON[spec.name] = spec
    return spec


# --- ドラパルトライン ---
_p(Spec("ドラメシヤ", hp=70, ptype=PSYCHIC, retreat=1,
        attacks=(Attack("たたきつける", (COLORLESS,), 10),)))
_p(Spec("ドロンチ", hp=90, stage=1, evolves_from="ドラメシヤ", ptype=PSYCHIC,
        retreat=1, ability="scout",
        attacks=(Attack("ドラゴンヘッド", (COLORLESS, COLORLESS), 50),)))
_p(Spec("ドラパルトex", hp=320, stage=2, evolves_from="ドロンチ", ptype=DRAGON,
        retreat=1, is_ex=True, prize=2,
        attacks=(Attack("ファントムダイブ", (FIRE, PSYCHIC), 200,
                        bench_counters=6),)))

# --- ヨノワールライン (カースドボム) ---
_p(Spec("ヨマワル", hp=60, ptype=PSYCHIC, retreat=1,
        attacks=(Attack("うらみだめ", (PSYCHIC,), 10),)))
_p(Spec("サマヨール", hp=90, stage=1, evolves_from="ヨマワル", ptype=PSYCHIC,
        retreat=2, ability="cursed_bomb_5",
        attacks=(Attack("たたる", (PSYCHIC, COLORLESS), 50),)))
_p(Spec("ヨノワール", hp=160, stage=2, evolves_from="サマヨール", ptype=PSYCHIC,
        retreat=3, ability="cursed_bomb_13",
        attacks=(Attack("シャドーボール", (PSYCHIC, COLORLESS, COLORLESS), 110),)))

# --- メガスターミーライン ---
_p(Spec("ヒトデマン", hp=70, ptype=WATER, retreat=1,
        attacks=(Attack("スピンアタック", (WATER,), 20),)))
_p(Spec("メガスターミーex", hp=330, stage=1, evolves_from="ヒトデマン",
        ptype=WATER, weakness=LIGHTNING, retreat=1, is_ex=True, prize=3,
        attacks=(
            Attack("ジェットブロー", (WATER,), 120, bench_snipe=50),
            Attack("ネビュラビーム", (COLORLESS, COLORLESS, COLORLESS), 210,
                   ignores_effects=True),
        )))

# --- ユキメノコライン (いてつくとばり) ---
_p(Spec("ユキワラシ", hp=60, ptype=WATER, retreat=1,
        attacks=(Attack("こなゆき", (WATER,), 10),)))
_p(Spec("ユキメノコ", hp=90, stage=1, evolves_from="ユキワラシ", ptype=WATER,
        retreat=1, ability="veil",
        attacks=(Attack("こごえるいき", (WATER, COLORLESS), 50),)))

# --- 汎用システム ---
_p(Spec("スボミー", hp=30, ptype=COLORLESS, retreat=1,
        attacks=(Attack("むずむずかふん", (COLORLESS,), 10, goods_lock=True),)))
_p(Spec("マシマシラ", hp=90, ptype=DARK, retreat=1, ability="adrenal",
        attacks=(Attack("スマッシュフィスト", (DARK, COLORLESS), 50),)))
_p(Spec("マナフィ", hp=70, ptype=WATER, retreat=1, ability="bench_barrier"))
_p(Spec("ニャースex", hp=170, ptype=COLORLESS, retreat=1, is_ex=True, prize=2,
        ability="hand_catch",
        attacks=(Attack("ひっかく", (COLORLESS, COLORLESS), 50),)))

# --- 外部デッキ用 (仮想の環境デッキ) ---
_p(Spec("ライコっぽいex", hp=230, ptype=LIGHTNING, retreat=1, is_ex=True,
        prize=2,
        attacks=(Attack("らくらいのほうこう", (LIGHTNING, LIGHTNING, COLORLESS),
                        200),
                 Attack("でんこうせっか", (LIGHTNING,), 40))))
_p(Spec("エレキッズ", hp=70, ptype=LIGHTNING, retreat=1,
        attacks=(Attack("スパーク", (LIGHTNING,), 30),)))
_p(Spec("リオル", hp=70, ptype=FIGHTING, retreat=1,
        attacks=(Attack("けたぐり", (FIGHTING,), 20),)))
_p(Spec("メガルカリオっぽいex", hp=330, stage=1, evolves_from="リオル",
        ptype=FIGHTING, retreat=2, is_ex=True, prize=3,
        attacks=(
            Attack("はどうづき", (FIGHTING,), 60),
            Attack("オーラナックル", (FIGHTING, FIGHTING, COLORLESS), 270),
        )))

# ---------------------------------------------------------------- trainers

TRAINERS = {}


def _t(name: str, kind: str) -> Spec:
    s = Spec(name, kind=kind)
    TRAINERS[name] = s
    return s


for _n in ("なかよしポフィン", "ネストボール", "ハイパーボール", "夜のタンカ",
           "カウンターキャッチャー", "ポケモンいれかえ", "エレキジェネレーター"):
    _t(_n, "item")
for _n in ("博士の研究", "ナンジャモ", "ボスの指令", "アカマツ"):
    _t(_n, "supporter")

# ---------------------------------------------------------------- energy

ENERGY = {
    e: Spec(f"基本{n}エネルギー", kind="energy", energy_type=e)
    for e, n in ((WATER, "水"), (PSYCHIC, "超"), (FIRE, "炎"), (DARK, "悪"),
                 (LIGHTNING, "雷"), (FIGHTING, "闘"))
}

# ---------------------------------------------------------------- decks


def build_deck(entries: list[tuple[str, int]]) -> list[Spec]:
    deck = []
    for name, count in entries:
        spec = POKEMON.get(name) or TRAINERS.get(name)
        if spec is None:
            spec = next(e for e in ENERGY.values() if e.name == name)
        deck.extend([spec] * count)
    assert len(deck) == 60, f"deck is {len(deck)} cards"
    return deck


DRAGAPULT_DECK = build_deck([
    ("ドラメシヤ", 4), ("ドロンチ", 4), ("ドラパルトex", 3),
    ("ヨマワル", 3), ("サマヨール", 2), ("ヨノワール", 1),
    ("スボミー", 1), ("マシマシラ", 1), ("マナフィ", 1),
    ("なかよしポフィン", 4), ("ネストボール", 3), ("ハイパーボール", 4),
    ("夜のタンカ", 3), ("カウンターキャッチャー", 2), ("ポケモンいれかえ", 2),
    ("ボスの指令", 2), ("ナンジャモ", 3), ("博士の研究", 3), ("アカマツ", 2),
    ("基本超エネルギー", 6), ("基本炎エネルギー", 4), ("基本悪エネルギー", 2),
])

STARMIE_DECK = build_deck([
    ("ヒトデマン", 4), ("メガスターミーex", 3), ("ニャースex", 2),
    ("ユキワラシ", 2), ("ユキメノコ", 2), ("マシマシラ", 2),
    ("スボミー", 1), ("マナフィ", 1),
    ("なかよしポフィン", 4), ("ネストボール", 4), ("ハイパーボール", 4),
    ("夜のタンカ", 3), ("カウンターキャッチャー", 3), ("ポケモンいれかえ", 2),
    ("ボスの指令", 2), ("ナンジャモ", 4), ("博士の研究", 4), ("アカマツ", 2),
    ("基本水エネルギー", 8), ("基本悪エネルギー", 3),
])

RAIKO_DECK = build_deck([
    ("ライコっぽいex", 4), ("エレキッズ", 4),
    ("ネストボール", 4), ("ハイパーボール", 4), ("ポケモンいれかえ", 3),
    ("ボスの指令", 4), ("博士の研究", 4), ("ナンジャモ", 4),
    ("エレキジェネレーター", 4), ("夜のタンカ", 2),
    ("カウンターキャッチャー", 3),
    ("基本雷エネルギー", 20),
])

LUCARIO_DECK = build_deck([
    ("リオル", 4), ("メガルカリオっぽいex", 3), ("ニャースex", 2),
    ("なかよしポフィン", 4), ("ネストボール", 4), ("ハイパーボール", 4),
    ("ポケモンいれかえ", 2), ("ボスの指令", 3), ("博士の研究", 4),
    ("ナンジャモ", 4), ("夜のタンカ", 2), ("カウンターキャッチャー", 2),
    ("アカマツ", 3),
    ("基本闘エネルギー", 19),
])
