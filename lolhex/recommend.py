"""三选一评分：以本英雄的海克斯胜率为主，官方层级只做兜底。

数据来源（依次）：
1. 统计数据：本英雄 × 这个海克斯的胜率（可按分段）；
2. 腾讯官方层级 S/A/B/C（没有胜率时粗估）；
3. 未识别英雄时：统计数据里这个海克斯在所有英雄上的合计胜率。

分数 = 相对该英雄基准胜率的Δ胜率（百分点）：
1. 贝叶斯平滑：smoothed = (胜率×场次 + 基准×k) / (场次 + k)，k 默认 300，小样本的高胜率会被拉回基准附近。
2. Δ = smoothed − 该英雄基准胜率。
3. 机制契合先验（fit.py）：符文×英雄流派的机制匹配分（封顶 ±1.5pp），按 k/(局数+k) 淡出——
   等价于把平滑基准换成「基准+先验」。英雄×符文胜率本身已包含英雄适配度，所以先验只在
   样本不足时起作用，样本一大自动失效，不会重复计算。
4. 样本分档：<250 局仅参考、250–999 中等、≥1000 充足，显示在界面上。
5. 首选只在样本充足（≥1000 局）的海克斯里挑：冷门海克斯偶尔胜率高，多半是局数少碰巧打出来的。
   比同屏其他海克斯少一个数量级以上（<1/10）的，标"样本太少"并提示刷新，不管胜率多高；
   只是不足 1000 局的，不当首选、标"样本偏少"。三张都不足时仍正常比较，但明确仅供参考。
选取率只展示，不进分数：常拿不代表强。
「几乎不选」（本英雄零数据）的兜底：机制先验 + 全服Δ按 50% 折算，只减分不加分，下限 -3.0，
取代以前的固定 -3.0——全服强但本英雄没人拿，可能是卡池权重或待开发打法，不该一棍子打死。
局内联动（synergy.py）：组合加分按候选符文与本英雄的机制契合度折算（fit.combo_gate），
多组联动递减叠加并封顶；「无数据」的海克斯只展示联动、不参与打分。
选了分段时：「这个海克斯比英雄平均高多少」按分段局数把分段和全体综合，
Δ = w·Δ分段 + (1−w)·Δ全体，w = 分段局数 / (分段局数 + K)，K 由数据自己估（public._band_shrink）。
分段对英雄强弱影响大，对同一英雄几个海克斯谁好影响小得多（16.20：前 5% 和娱乐局比，海克斯优势真实差别约 1 个点），
所以分段里几十局的海克斯基本按全体数据算，局数多了才按分段；样本分档和首选门槛按全体局数。显示的胜率、局数仍是分段的原始数。
过渡数据里暂用测试服统计的新海克斯（数据集 provisional_augments）：先用它在测试服所有英雄上的合计胜率打底
（底 = 英雄基准 + 合计胜率相对 50% 的差，按合计局数平滑），再用本英雄在测试服的局数微调；
不参与上面的样本分档和"样本太少"判断，也不参与同稀有度胜率排名（不是同一个版本的数据），理由里写明测试服数据。
统计里剔除的海克斯（数据集 excluded_augments，如尊我为王：完成任务后被替换，局末数据不准）标「无数据」，
不打分、不用官方层级兜底、不参与首选比较。新海克斯（腾讯列表 isPBE/isNew，或整份统计里一局都没有）也标「无数据」。
"""

from __future__ import annotations

from . import fit as fit_mod
from .data.tencent import RARITY_CN

TIER_PP = {"S": 1.5, "A": 0.5, "B": -0.5, "C": -1.5, "D": -2.5}
REROLL_BELOW = fit_mod.REROLL_BELOW  # 低于英雄基准 0.5pp 以上：可考虑刷新（与 synergy.classify_augment_tier 共用）
REROLL_GAP = fit_mod.REROLL_GAP      # 比首选低 2pp 以上：可考虑刷新
RELIABLE_GAMES = 1000  # 本英雄局数达到这个数才能当首选
TOO_FEW_RATIO = 0.1    # 局数不到同屏最多那张的 1/10：样本太少，提示刷新
NODATA_NOTE = "完成任务即被替换，无可靠数据"
NEW_NOTE = "新海克斯，还没有数据"
PBE_NOTE = "测试服数据，样本少"
# 五杀乐队（海斗 4.0）：三选一里的「重型 / 力量 / 鞭挞」三张卡分别强化 Q / W / E，「厄运」强化 R。
# 卡面标题是技能图标，只看名字不知道强化哪个技能，所以显示时补上
PENTAKILL = {"3170": "Q", "3171": "W", "3172": "E", "3173": "R"}
HIDDEN_AUGMENTS = {"3176"}  # 五杀乐队的内部标记，没有名字，不当海克斯显示
WEAPON_OF_DESTINY = "3081"
PBE_DISPLAY_MIN_GAMES = 30


def win_text(row: dict) -> str:
    """显示口径独立于打分；新海克斯本英雄不足 30 局时明确显示全英雄胜率。"""
    if row.get("display_win_scope") == "global":
        return f"全英雄胜率{row['display_win'] * 100:.1f}% · 本英雄{row.get('games') or 0}局"
    if row.get("basis") == "pbe" and (row.get("games") or 0) < PBE_DISPLAY_MIN_GAMES:
        return f"全英雄胜率{row['pbe_win'] * 100:.1f}% · 本英雄{row.get('games') or 0}局"
    if not row.get("games") and row.get("win_all") is not None:
        return f"全体胜率{row['win_all'] * 100:.1f}%"
    return f"胜率{row['win'] * 100:.1f}%" if row.get("win") is not None else ""


def display_name(aid: str, name: str) -> str:
    """「重型」→「重型（强化 Q）」；其他海克斯原样。"""
    return f"{name}（强化 {PENTAKILL[aid]}）" if aid in PENTAKILL and name else name


def pentakill_rates(store, hero_id: str | None) -> dict | None:
    """本英雄（没认出英雄时用全英雄）选五杀乐队 Q / W / E / R 的局数和胜率。一项数据都没有返回 None。
    用全体数据（不分分段）：这几张卡局数本来就少，再分段更不可信。"""
    if hero_id:
        get_all = getattr(store, "win_data_all", None)
        ag = (get_all(hero_id) if get_all else None) or store.win_data(hero_id) or {}
        augs = ag.get("augments") or {}
    else:
        augs = store.ranks.get("augments") or {}
    provisional = store.provisional_augments() if hasattr(store, "provisional_augments") else {}
    rows = []
    for aid, key in PENTAKILL.items():
        a = augs.get(aid) or {}
        if a.get("games") and a.get("win") is not None:
            rows.append({"augment_id": aid, "key": key, "name": (store.augments.get(aid) or {}).get("name") or key,
                         "games": a["games"], "win": a["win"]})
    if not rows:
        return None
    return {"hero": bool(hero_id), "pbe": any(r["augment_id"] in provisional for r in rows), "rows": rows}


def pentakill_text(pk: dict | None) -> str:
    """「五杀乐队（本英雄）：Q 51.2%（3200 局）　W …」，界面直接用。"""
    if not pk:
        return ""
    parts = [f"{r['key']} {r['win'] * 100:.1f}%（{r['games']} 局）" for r in pk["rows"]]
    who = "本英雄" if pk["hero"] else "全英雄"
    return f"五杀乐队（{who}{'，测试服数据' if pk['pbe'] else ''}）：" + "　".join(parts)


def sample_level(games: int | None) -> str:
    if not games:
        return "none"
    if games < 250:
        return "low"
    if games < 1000:
        return "medium"
    return "high"


SAMPLE_CN = {"none": "无样本", "low": "样本少，仅参考", "medium": "样本中等", "high": "样本充足"}


def smoothed_delta(win: float | None, games: int | None, base: float | None, k: int) -> float | None:
    """贝叶斯平滑后的Δ胜率（百分点）。"""
    if win is None or base is None or not games:
        return None
    s = (win * games + base * k) / (games + k)
    return (s - base) * 100


def fit_fade_factor(games: int | None, k: int, *,
                    band_games: int | None = None, band_weight: float | None = None) -> float:
    """机制先验淡出系数 ∈ [0, 1]：
    - 全体模式：k / (games + k)；
    - 分段模式（band_blend）：w · k/(band_games + k) + (1 - w) · k/(games_all + k)，
      等价于在分段平滑与全体平滑阶段分别以「英雄基准 + 先验」为平滑中心后再按 w 合成。"""
    if not games:
        return 1.0
    f_all = k / (games + k)
    if band_weight is not None and band_weight > 0 and band_games is not None and band_games >= 0:
        f_band = k / (band_games + k)
        return band_weight * f_band + (1.0 - band_weight) * f_all
    return f_all


def apply_fit(d: float | None, games: int | None, fit_adj: float, k: int, *,
              band_games: int | None = None, band_weight: float | None = None) -> float | None:
    """机制契合先验按样本量淡出：等价于把平滑基准换成「基准+fit」。panel 与 evaluate 共用。"""
    if d is None or not fit_adj or not games:
        return d
    return d + fit_adj * fit_fade_factor(games, k, band_games=band_games, band_weight=band_weight)


def fit_reason(fit_adj: float, note: str, games: int | None, k: int, *,
               band_games: int | None = None, band_weight: float | None = None) -> str:
    effect = fit_adj * fit_fade_factor(games, k, band_games=band_games, band_weight=band_weight) if games else fit_adj
    return f"{note}，先验 {effect:+.2f}pp（随局数淡出）"


RANK_MIN_GAMES = 250  # 与样本分档的 low 对齐：局数不到这个数不参与胜率排名，名次基本是噪声


def win_ranks(augments: dict, static: dict, base: float | None = None, k: int = 300) -> dict:
    """本英雄同稀有度里按平滑胜率排名（和打分同一把尺）；胜率相同名次相同。
    局数 < RANK_MIN_GAMES 不参与排名：3 局 100% 不能排第一；没排名的卡退回官方层级展示。"""
    groups = {}
    for aid, stats in augments.items():
        win = stats.get("win")
        rarity = (static.get(aid) or {}).get("rarity")
        games = stats.get("games", 0) or 0
        if not rarity or type(win) not in (int, float) or not 0 <= win <= 1 or games < RANK_MIN_GAMES:
            continue
        s = (win * games + base * k) / (games + k) if base is not None else win
        groups.setdefault(rarity, []).append((aid, s))
    ranks = {}
    for rows in groups.values():
        rows.sort(key=lambda row: (-row[1], row[0]))
        previous = None
        rank = 0
        for position, (aid, win) in enumerate(rows, 1):
            if previous is None or win != previous:
                rank = position
            ranks[aid] = {"rank": rank, "rank_total": len(rows), "rank_basis": "hero_rarity_win_rate"}
            previous = win
    return ranks


def band_blend(store, hero_id: str | None, ag: dict | None, k: int) -> dict | None:
    """选了分段时，本英雄每个海克斯的综合Δ（见文件开头）；没选分段或数据不全返回 None。"""
    if not hero_id or not ag or not ag.get("band") or ag.get("sample_win") is None or not hasattr(store, "win_data_all"):
        return None
    allw = store.win_data_all(hero_id)
    K = store.band_shrink()
    if not allw or not K or allw.get("sample_win") is None:
        return None
    band_augs = ag.get("augments") or {}
    out = {}
    for aid, x in (allw.get("augments") or {}).items():
        d_all = smoothed_delta(x.get("win"), x.get("games"), allw["sample_win"], k)
        if d_all is None:
            continue
        b = band_augs.get(aid) or {}
        nb = b.get("games") or 0
        if nb and b.get("win") is not None:
            w = nb / (nb + K)
            d = w * (b["win"] - ag["sample_win"]) * 100 + (1 - w) * d_all
        else:
            w, d = 0.0, d_all
        out[aid] = {"delta": d, "weight": w, "games": nb or None, "win": b.get("win") if nb else None,
                    "games_all": x["games"], "win_all": x["win"]}
    return out


def _provisional(r: dict, p: dict, mine: dict | None, base: float | None, k: int) -> dict:
    """暂用测试服统计的新海克斯：合计胜率打底，本英雄测试服局数微调。"""
    n_all, w_all = p["games"], p["win_rate"]
    lift = (w_all - 0.5) * n_all / (n_all + k)   # 合计胜率相对 50% 的差，局数少时往 0 收
    ref = 0.5 if base is None else base
    prior = ref + lift
    n = (mine or {}).get("games") or 0
    win = (mine or {}).get("win")
    smoothed = (win * n + prior * k) / (n + k) if n and win is not None else prior
    d = (smoothed - ref) * 100
    r.update(score=round(d, 2), basis="pbe", source="pbe", sample="low", games=n or None, win=win,
             pbe_games=n_all, pbe_win=w_all)
    r["reasons"].append(f"测试服：全英雄 {n_all} 人次胜率 {w_all * 100:.1f}%"
                        + (f"，本英雄 {n} 局 {win * 100:.1f}%" if n and win is not None else "，本英雄没有局")
                        + f"，较英雄基准 {d:+.1f}pp（{PBE_NOTE}）")
    return r


def _cards(slots) -> str:
    return "四张" if len(slots) == 4 else "三张"


def evaluate(store, hero_id: str | None, slots: list[str | None], k: int = 300,
             acquired_augments: list[str] | None = None) -> dict:
    # 重算也会由界面点击触发；网络更新交给 Engine 的后台预取。
    hero = store.hero(hero_id, allow_network=False) if hero_id else None
    ag = store.win_data(hero_id, allow_network=False) if hero_id else None
    label = (ag or {}).get("label") or "统计数据"
    ag_augs = (ag or {}).get("augments") or {}
    excluded = store.excluded_augments()
    provisional = store.provisional_augments() if hasattr(store, "provisional_augments") else {}
    # 排名只在正式服统计的海克斯之间排：测试服的新海克斯不是同一个版本的数据，只显示测试服胜率、不排名；
    # 剔除的不参与。4.0 删掉的海克斯过渡数据里已经去掉，名次的分母跟着变
    blend = band_blend(store, hero_id, ag, k)
    base = (ag or {}).get("sample_win")
    if base is None and hero_id:
        base = ((store.ranks.get("heroes") or {}).get(str(hero_id)) or {}).get("win")
    rank_src = ({aid: {"win": max(0.0, min(1.0, ag["sample_win"] + v["delta"] / 100)),
                       "games": v["games_all"]} for aid, v in blend.items()}
                if blend is not None else ag_augs)
    ranks_by_win = win_ranks({aid: s for aid, s in rank_src.items() if aid not in provisional and aid not in excluded},
                             store.augments, base=base, k=k)
    official = {a["id"]: a for a in (hero or {}).get("augments", [])}
    rarity_total: dict[str, int] = {}
    for a in official.values():
        if a.get("tier") and a.get("rarity"):
            rarity_total[a["rarity"]] = rarity_total.get(a["rarity"], 0) + 1
    global_augs = store.ranks.get("augments") or {}
    total_games = sum(g.get("games") or 0 for g in global_augs.values())
    global_mean = (sum(g["win"] * g["games"] for g in global_augs.values() if g.get("games")) / total_games
                   if total_games else None)

    acquired_list = [str(a) for a in (acquired_augments or []) if a]

    results = []
    for idx, aid in enumerate(slots):
        r: dict = {"index": idx, "augment_id": aid, "score": None, "basis": None,
                   "verdict": "unknown", "reasons": []}
        if not aid:
            r["reasons"].append("未识别")
            results.append(r)
            continue
        meta = store.augments.get(aid, {})
        if not meta.get("name"):
            from .i18n import chinese_augment_name  # 腾讯资料还没有（测试服新海克斯）：用拳头的简中名
            meta = {**meta, "name": chinese_augment_name(aid) or aid}
        r.update(name=display_name(aid, meta.get("name", aid)), rarity=meta.get("rarity"), icon=meta.get("icon"),
                 desc=meta.get("desc", ""))
        if aid == WEAPON_OF_DESTINY and hero_id and hasattr(store, "augment_items"):
            hint = store.augment_items(hero_id, aid)
            if hint:
                r["item_hint"] = hint
        if aid in excluded:
            r.update(verdict="nodata", basis="excluded")
            r["reasons"].append(NODATA_NOTE)
            results.append(r)
            continue
        if aid in provisional:
            r = _provisional(r, provisional[aid], ag_augs.get(aid), base, k)
        else:
            t = official.get(aid)
            if t:
                r.update(tier=t.get("tier"), pick=t.get("pick"))
            if aid in ranks_by_win:
                r.update(ranks_by_win[aid])
                r["reasons"].append(f"本英雄{RARITY_CN.get(r.get('rarity'), '')}胜率第{r['rank']}/{r['rank_total']}")
            elif t and t.get("rank") and t.get("tier"):
                rarity = t.get("rarity") or meta.get("rarity")
                r.update(rank=t["rank"], rank_total=rarity_total.get(rarity))
                r["reasons"].append(f"官方{RARITY_CN.get(rarity, '')}第{t['rank']}/{rarity_total.get(rarity, '?')}"
                                    f"（{t['tier']}级）")

            # 机制契合先验（fit.py）：只在数据不足时影响分数，随局数淡出
            fit_adj, fit_note = fit_mod.fit_adjustment(aid, hero_id)
            if fit_adj:
                r["fit"] = fit_adj

            # 1) 本英雄胜率（选了分段：分段和全体按局数综合，先验也按分段与全体局数加权淡出）
            a = ag_augs.get(aid)
            bl = (blend or {}).get(aid)
            if bl and base is not None:
                d = apply_fit(bl["delta"], bl["games_all"], fit_adj, k,
                              band_games=bl["games"], band_weight=bl["weight"])
                r.update(win=bl["win"], games=bl["games"], games_all=bl["games_all"], win_all=bl["win_all"],
                         sample=sample_level(bl["games_all"]), source="public", band_weight=round(bl["weight"], 3))
                band_part = (f"{label} {bl['games']}局胜率 {bl['win'] * 100:.1f}%" if bl["games"] else f"{label}没有局")
                r["reasons"].append(f"{band_part}；全体 {bl['games_all']}局胜率 {bl['win_all'] * 100:.1f}%；"
                                    f"按局数综合较英雄基准 {d:+.1f}pp")
                if fit_adj:
                    r["reasons"].append(fit_reason(fit_adj, fit_note, bl["games_all"], k,
                                                   band_games=bl["games"], band_weight=bl["weight"]))
                r["score"] = round(d, 2)
                r["basis"] = "hero_win"
            elif a and a.get("win") is not None and a.get("games") and base is not None:
                d = apply_fit(smoothed_delta(a["win"], a["games"], base, k), a["games"], fit_adj, k)
                r.update(win=a["win"], games=a["games"], sample=sample_level(a["games"]), source="public")
                r["reasons"].append(f"本英雄胜率 {a['win'] * 100:.1f}%（{a['games']}局，{SAMPLE_CN[r['sample']]}，"
                                    f"{label}），平滑后较英雄基准 {d:+.1f}pp")
                if fit_adj:
                    r["reasons"].append(fit_reason(fit_adj, fit_note, a["games"], k))
                r["score"] = round(d, 2)
                r["basis"] = "hero_win"
            # 2) 未识别英雄：所有英雄合计的胜率
            if r["score"] is None and not hero_id:
                g = global_augs.get(aid)
                if g and g.get("win") is not None and global_mean is not None:
                    d = (g["win"] - global_mean) * 100
                    r.update(win=g["win"], games=g.get("games"), score=round(d, 2), basis="global_win")
                    r["reasons"].append(f"全英雄胜率 {g['win'] * 100:.1f}%，较平均 {d:+.1f}pp")
            # 3) 只有官方层级
            if r["score"] is None and r.get("tier") in TIER_PP:
                r["score"] = TIER_PP[r["tier"]]
                r["basis"] = "tier_only"
                r["reasons"].append("没有胜率数据，按官方层级估计，可信度低")
            # 4) 新海克斯（测试服 / 刚上线）：统计里还没有，不当成「几乎不选」去扣分。
            #    腾讯上线后可能去掉 isPBE 标记，所以整份统计里一局都没有的也算新的
            if r["score"] is None and (meta.get("new") or (global_augs and aid not in global_augs)):
                r.update(verdict="nodata", basis="new")
                r["reasons"].append(NEW_NOTE)
            elif r["score"] is None:
                if hero_id and (official or ag):
                    # 「几乎不选」：本英雄零数据。用机制先验 + 全服Δ折算代替固定 -3.0——
                    # 全服强但本英雄没人拿，可能是卡池权重或待开发打法；只减分不加分。
                    g = global_augs.get(aid)
                    has_global = g is not None and g.get("win") is not None and global_mean is not None
                    gpart = (min(0.0, 0.5 * (g["win"] - global_mean) * 100) if has_global else 0.0)
                    r["score"] = round(max(-3.0, min(fit_mod.SAFE_MIN_DELTA, fit_adj + gpart)), 2)
                    r["basis"] = "global_fit"
                    parts = [fit_note] if fit_note else []
                    if has_global:
                        parts.append(f"全英雄较平均 {(g['win'] - global_mean) * 100:+.1f}pp 折算 {gpart:+.1f}pp")
                    r["reasons"].append("该英雄几乎不选" + ("：" + "，".join(parts) if parts else "，数据不足"))
                else:
                    r["reasons"].append("暂无可靠数据")

        # 局内多符文联动协同与冲突加权：按候选符文与本英雄的机制契合度折算（若有实测 pairs 则先做贝叶斯收缩）
        if aid and acquired_list:
            from . import synergy
            hero_pairs = store.hero_augment_pairs(hero_id) if hasattr(store, "hero_augment_pairs") else None
            pair_base = r.get("win") if r.get("win") is not None else base
            combo_eval = synergy.evaluate_combo_synergies(
                aid, acquired_list, pair_stats=hero_pairs, baseline_win=pair_base
            )
            gate = fit_mod.combo_gate(aid, hero_id)
            combo_eval["gate"] = round(gate, 3)
            combo_eval["applied_score"] = round(combo_eval["net_score"] * gate, 2)
            r["combo_synergy"] = combo_eval
            net = combo_eval["applied_score"]
            gate_note = f"（机制契合折算 ×{gate:.0%}）" if gate < 0.999 else ""
            # 「无数据」的海克斯（新上线 / 被剔除）不参与联动打分：零数据的卡不能靠手工组合表
            # 当上首选；联动信息仍写进理由，但明确不计分。
            scoreable = r.get("verdict") != "nodata"
            if net != 0:
                if scoreable:
                    if r["score"] is not None:
                        r["score_before_synergy"] = r["score"]
                        r["score"] = round(r["score"] + net, 2)
                    elif net > 0:
                        r["score_before_synergy"] = 0.0
                        r["score"] = round(net, 2)
                        r["basis"] = "synergy"
                        r["verdict"] = "ok"
                note = "" if scoreable else "（无数据，不计分）"
                if combo_eval["bonus"] > 0:
                    r["reasons"].append(f"局内符文联动加成 {combo_eval['bonus'] * gate:+.1f}pp{gate_note}{note}")
                    for reas in combo_eval["reasons"]:
                        r["reasons"].append(reas)
                if combo_eval["penalty"] < 0:
                    r["reasons"].append(f"局内符文机制冲突扣除 {combo_eval['penalty'] * gate:.1f}pp{gate_note}{note}")
                    for conf in combo_eval["conflicts"]:
                        r["reasons"].append(conf)
            elif combo_eval["reasons"]:
                for reas in combo_eval["reasons"]:
                    r["reasons"].append(reas)

        # 符文驱动的核心必出装备推荐与强提示联动档案
        if aid:
            from . import synergy
            prof = synergy.get_augment_synergy_profile(
                store, hero_id, aid,
                combo_synergy=r.get("combo_synergy"),
                acquired_aids=acquired_list,
            )
            r["synergy_profile"] = prof
            if hero_id:
                anchor_items = synergy.get_augment_core_items(aid, store, hero_id=hero_id)
                combo_items = [synergy._enrich_item(x, store, tag="★联动必出")
                               for x in (r.get("combo_synergy") or {}).get("core_items", [])]
                seen_items = set()
                must_buy = []
                for it in combo_items + anchor_items:
                    iid = str(it.get("id") or it.get("item") or "")
                    if iid and iid not in seen_items:
                        seen_items.add(iid)
                        must_buy.append(it)
                r["must_buy_items"] = must_buy

        results.append(r)

    # 正式服的新海克斯也沿用明确的显示口径；不改原始 win、局数、打分和首选规则。
    for r in results:
        aid = r.get("augment_id")
        g = global_augs.get(aid) or {}
        if ((store.augments.get(aid) or {}).get("new") and r.get("basis") == "hero_win"
                and (r.get("games") or 0) < PBE_DISPLAY_MIN_GAMES and g.get("games")
                and g.get("win") is not None):
            r.update(display_win_scope="global", display_win=g["win"])
    scored = [r for r in results if r["score"] is not None]
    # 样本够不够按全体局数（选了分段时分数主要来自全体数据），没选分段就是本身的局数
    hero_games = [r.get("games_all") or r.get("games") or 0 for r in scored if r.get("basis") == "hero_win"]
    most = max(hero_games, default=0)
    for r in scored:
        if r.get("basis") != "hero_win":
            continue
        g = r.get("games_all") or r.get("games") or 0
        if g < RELIABLE_GAMES:
            # 可信度提示独立于同屏比较：三张都不满 1000 局也不能隐藏样本不足。
            # 分数、候选池和分段综合仍沿用原规则。
            r["sample_warning"] = True
        if most >= RELIABLE_GAMES and g < most * TOO_FEW_RATIO:
            r["thin"] = "too_few"
            r["reasons"].append(f"只有 {g} 局，比同屏其他海克斯少一个数量级以上，胜率不可信")
        elif most >= RELIABLE_GAMES and g < RELIABLE_GAMES:
            r["thin"] = "few"
            r["reasons"].append("同屏有样本充足的海克斯，不作首选")
        if g < RELIABLE_GAMES and r.get("thin") != "too_few":
            r["reasons"].append(f"只有 {g} 局，样本偏少，胜率偶然性大，仅供参考")

    # 首选池：先排除薄样本；「几乎不选」（global_fit，本英雄零数据）的卡只作兜底，
    # 有实测数据的候选在，零数据的折算分再好也不当首选
    pool = [r for r in scored if not r.get("thin") and r.get("basis") != "global_fit"]
    pool = pool or [r for r in scored if not r.get("thin")] or scored
    best = max(pool, key=lambda r: r["score"]) if pool else None
    passed = [r for r in scored if r is not best and r.get("thin") and best is not None and r["score"] > best["score"]]
    for r in scored:
        if r is best:
            r["verdict"] = "best"
        elif r.get("thin") == "too_few":
            r["verdict"] = "reroll"
        elif r["score"] < REROLL_BELOW or r["score"] <= best["score"] - REROLL_GAP:
            # 「样本偏少」只影响首选资格，不影响好坏判断：分数差的薄样本卡照样标刷新，
            # 不能因为是 thin 就一律显示「可选」。
            r["verdict"] = "reroll"
        else:
            r["verdict"] = "ok"

    for r in results:
        aid = r.get("augment_id")
        if aid and hero_id:
            from . import synergy
            # 徽章看符文自身强度：用联动加权前的分数；样本口径与主流程一致，用全体局数
            badge_score = r.get("score_before_synergy", r.get("score"))
            badge_games = r.get("games_all") or r.get("games")
            d_tier = synergy.classify_augment_tier(store, hero_id, aid, r.get("win"), badge_score, badge_games)
            r["decision_badge"] = d_tier["badge"]
            r["decision_tag"] = d_tier["tag"]
            r["decision_summary"] = d_tier["summary"]
            r["reasons"].insert(0, f"{d_tier['badge']} · {d_tier['summary']}")

    if best is None:
        advice = "暂无可靠数据，请自行判断"
    elif len(slots) in (3, 4) and len(scored) == len(slots) and all(r.get("sample_warning") for r in scored):
        advice = f"{_cards(slots)}样本都偏少，「{best.get('name')}」相对好一点，仅供参考"
    elif best.get("sample_warning"):
        advice = f"「{best.get('name')}」样本偏少，相对好一点，仅供参考"
    elif len(scored) == len(slots) and all(r["score"] < REROLL_BELOW for r in scored):
        advice = f"{_cards(slots)}都不理想，可考虑刷新；非要选就拿「{best.get('name')}」"
    else:
        advice = f"首选「{best.get('name')}」"
        if passed:
            advice += "；" + "、".join(f"「{r.get('name')}」胜率虽高但" +
                                      {"too_few": "样本太少，不可信"}.get(r["thin"], "样本偏少") for r in passed)
    if best is not None and best.get("basis") == "pbe":
        advice += "（测试服数据）"
    if best is not None and best.get("basis") == "tier_only":
        advice += "（没有胜率数据，按官方层级）"
    if not hero_id:
        advice += "（未识别英雄，按全英雄数据）"
    if best is not None and (best.get("combo_synergy") or {}).get("bonus", 0) > 0:
        combos = (best.get("combo_synergy") or {}).get("combos") or []
        c_tag = f"🔥触发【{combos[0]['name']}】· " if combos and combos[0].get("curated") else ""
        advice += f"（{c_tag}已持符文联动加权推荐）"
    elif best is not None and (best.get("synergy_profile") or {}).get("kind") == "dual":
        bname = (best.get("synergy_profile") or {}).get("build_name") or ""
        if bname:
            advice += f"（⚡本英雄绝活质变：【{bname}】）"

    pentakill = pentakill_rates(store, hero_id) if any(a in PENTAKILL for a in slots if a) else None
    from . import synergy
    return {
        "hero_id": hero_id,
        "base_win": base,
        "slots": results,
        "pentakill": pentakill,
        "best_index": best["index"] if best else None,
        "advice": advice,
        "acquired_augments": acquired_list,
        "build_advice": synergy.get_acquired_augments_build_advice(acquired_list, store),
        "rune_build": synergy.get_hero_rune_build(hero_id, acquired_list, store),
        "sources": {"tencent_date": (hero or {}).get("date"), "win_source": label,
                    "data_patch": (ag or {}).get("patch"), "patch": store.static.get("patch")},
    }
