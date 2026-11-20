# -*- coding: utf-8 -*-
"""
验证抖音 4.0 绝活攻略规则库与出装联动
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from lolhex import synergy
from lolhex import recommend

def test_volibear_bee_synergy():
    # 沃利贝尔 + 小蜜蜂
    hint = synergy.get_synergy_item_hint(None, "106", "3086")
    assert hint is not None
    assert "小蜜蜂连锁雷暴流" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3087" in item_ids  # 电刀
    assert "3115" in item_ids  # 纳什之牙

def test_caitlyn_bigshot_synergy():
    # 凯特琳 + 大腕
    hint = synergy.get_synergy_item_hint(None, "51", "3018")
    assert hint is not None
    assert "颗秒" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3031" in item_ids  # 无尽之刃
    assert "6676" in item_ids  # 收集者

def test_hecarim_bass_synergy():
    # 赫卡里姆 + 低音轰鸣
    hint = synergy.get_synergy_item_hint(None, "120", "3078")
    assert hint is not None
    assert "低音轰鸣" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "6697" in item_ids  # 狂妄
    assert "3161" in item_ids  # 朔极之矛

def test_kassadin_blue_barrier_synergy():
    # 卡萨丁 + 蓝色屏障
    hint = synergy.get_synergy_item_hint(None, "38", "3051")
    assert hint is not None
    assert "蓝色巨盾" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3003" in item_ids or "3027" in item_ids

def test_yi_titan_synergy():
    # 剑圣 + 泰坦的坚决
    hint = synergy.get_synergy_item_hint(None, "11", "1001")
    assert hint is not None
    assert "肉身成圣" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3065" in item_ids  # 振奋

def test_zhaoxin_super_evil_synergy():
    # 赵信 + 超凡邪恶
    hint = synergy.get_synergy_item_hint(None, "5", "1390")
    assert hint is not None
    assert "抽血泵" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3087" in item_ids  # 电刀
    assert "3089" in item_ids  # 帽子

def test_yasuo_armor_impact_synergy():
    # 亚索 + 装甲冲击
    hint = synergy.get_synergy_item_hint(None, "157", "3049")
    assert hint is not None
    assert "纯肉装甲冲击流" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3110" in item_ids  # 冰霜之心
    assert "3075" in item_ids  # 荆棘之甲

def test_kaisa_bee_synergy():
    # 卡莎 + 小蜜蜂
    hint = synergy.get_synergy_item_hint(None, "145", "3086")
    assert hint is not None
    assert "双电浆" in hint["title"]

def test_jinx_dual_wield_synergy():
    # 金克丝 + 双刀流
    hint = synergy.get_synergy_item_hint(None, "222", "1225")
    assert hint is not None
    assert "双刀" in hint["title"]

def test_tier_classifier_4_0():
    tier_bee = synergy.classify_augment_tier(None, "106", "3086", 0.55, 3.0, 500)
    assert tier_bee["badge"] == "🌟 核心"
    assert "小蜜蜂" in tier_bee["summary"]

    tier_bass = synergy.classify_augment_tier(None, "120", "3078", 0.62, 5.0, 600)
    assert tier_bass["badge"] == "🌟 核心"
    assert "低音轰鸣" in tier_bass["summary"]

def test_udyr_xiao_tiandi_synergy():
    # 乌迪尔 + 回归基本功
    hint = synergy.get_synergy_item_hint(None, "77", "1004")
    assert hint is not None
    assert "萧天帝" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3115" in item_ids
    assert "3089" in item_ids

def test_rammus_protein_synergy():
    # 拉莫斯 + 蛋白粉奶昔
    hint = synergy.get_synergy_item_hint(None, "33", "1324")
    assert hint is not None
    assert "蛋白粉" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3302" in item_ids
    assert "3124" in item_ids

def test_gragas_chain_reaction_synergy():
    # 古拉加斯 + 连锁反应
    hint = synergy.get_synergy_item_hint(None, "79", "2078")
    assert hint is not None
    assert "连锁核弹" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "6656" in item_ids

def test_viktor_sniper_synergy():
    # 维克托 + 老练狙神
    hint = synergy.get_synergy_item_hint(None, "112", "1113")
    assert hint is not None
    assert "老练狙神" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "6655" in item_ids

def test_rengar_archmage_synergy():
    # 雷恩加尔 + 大法师
    hint = synergy.get_synergy_item_hint(None, "107", "2087")
    assert hint is not None
    assert "大法师" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3065" in item_ids

def test_tryndamere_axiom_synergy():
    # 泰达米尔 + 奥术公理
    hint = synergy.get_synergy_item_hint(None, "23", "3118")
    assert hint is not None
    assert "真男人" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "6675" in item_ids

def test_shaco_academy_synergy():
    # 萨科 + 小丑学院
    hint = synergy.get_synergy_item_hint(None, "35", "1310")
    assert hint is not None
    assert "小丑学院" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3118" in item_ids

def test_fizz_takedown_synergy():
    # 菲兹 + 将他们放倒倒倒
    hint = synergy.get_synergy_item_hint(None, "105", "3116")
    assert hint is not None
    assert "炽燃穿梭" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3100" in item_ids

def test_kayle_punch_synergy():
    # 凯尔 + 秘术冲拳
    hint = synergy.get_synergy_item_hint(None, "10", "1058")
    assert hint is not None
    assert "冲拳无限无敌" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3115" in item_ids

def test_nasus_hydra_synergy():
    # 内瑟斯 + 升级：贪欲九头蛇
    hint = synergy.get_synergy_item_hint(None, "75", "2140")
    assert hint is not None
    assert "五重顺劈" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3074" in item_ids

def test_nunu_circle_of_death_synergy():
    # 努努 + 死亡之环
    hint = synergy.get_synergy_item_hint(None, "20", "1015")
    assert hint is not None
    assert "死亡之环" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3065" in item_ids

def test_belveth_takedown_synergy():
    # 卑尔维斯 + 将他们放倒倒倒
    hint = synergy.get_synergy_item_hint(None, "200", "3116")
    assert hint is not None
    assert "极限千击万仞" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "6672" in item_ids

def test_twisted_fate_destiny_weapon_synergy():
    # 崔斯特 + 命运之武器
    hint = synergy.get_synergy_item_hint(None, "4", "3081")
    assert hint is not None
    assert "命运之武器" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "6695" in item_ids

def test_tristana_infusion_synergy():
    # 崔丝塔娜 + 注魔
    hint = synergy.get_synergy_item_hint(None, "18", "2016")
    assert hint is not None
    assert "注魔AP核弹" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3115" in item_ids

def test_new_augment_combos_evaluation():
    # 联动分已由机制推导（类型 × 耦合度），不再用攻略视频拍的手工值
    # 死亡之环 (1015) + 易损 (1092)：乘算，但机制向量零共享 → 人工确认档 0.5 → 6.0×0.5
    eval_res = synergy.evaluate_combo_synergies("1015", ["1092"])
    assert eval_res["bonus"] == 3.0
    assert any("死亡飞弹连锁风暴" in r for r in eval_res["reasons"])

    # 小蜜蜂 (3086) + 虚幻武器 (1029)：共享攻击特效满耦合 → 频次放大 5.5
    eval_res2 = synergy.evaluate_combo_synergies("3086", ["1029"])
    assert eval_res2["bonus"] == 5.5
    assert any("蜜蜂虚幻全额引爆" in r for r in eval_res2["reasons"])

    # 升级贪欲九头蛇 (2140) + 钢化你心 (1152)：堆血线性叠加，耦合 0.4 → 2.5×0.4
    eval_res3 = synergy.evaluate_combo_synergies("2140", ["1152"])
    assert eval_res3["bonus"] == 1.0
    assert any("巨人体魄顺劈狂澜" in r for r in eval_res3["reasons"])

def test_blitzcrank_archmage_synergy():
    # 布里茨 + 大法师 (2087)
    hint = synergy.get_synergy_item_hint(None, "53", "2087")
    assert hint is not None
    assert "大法师无限R" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "6655" in item_ids  # 卢登
    assert "4645" in item_ids  # 影焰

def test_jhin_tap_dance_synergy():
    # 烬 + 踢踏舞 (1081)
    hint = synergy.get_synergy_item_hint(None, "202", "1081")
    assert hint is not None
    assert "瘸天帝" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3094" in item_ids  # 火炮
    assert "3031" in item_ids  # 无尽

def test_gangplank_archmage_synergy():
    # 普朗克 + 大法师 (2087)
    hint = synergy.get_synergy_item_hint(None, "41", "2087")
    assert hint is not None
    assert "大法师无限大" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3031" in item_ids  # 无尽
    assert "6676" in item_ids  # 收集者

def test_jayce_sniper_synergy():
    # 杰斯 + 最万用的瞄准镜 (1115)
    hint = synergy.get_synergy_item_hint(None, "126", "1115")
    assert hint is not None
    assert "千码瞄准" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3031" in item_ids

def test_ashe_archmage_synergy():
    # 艾希 + 大法师 (2087)
    hint = synergy.get_synergy_item_hint(None, "22", "2087")
    assert hint is not None
    assert "泉水指挥官" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "6655" in item_ids

def test_tahmkench_mirage_synergy():
    # 塔姆 + 虚幻武器 (1029)
    hint = synergy.get_synergy_item_hint(None, "223", "1029")
    assert hint is not None
    assert "三重被动" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3084" in item_ids  # 心之钢

def test_ryze_overload_synergy():
    # 瑞兹 + 超负荷 (2123)
    hint = synergy.get_synergy_item_hint(None, "13", "2123")
    assert hint is not None
    assert "超负荷法术加特林" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3003" in item_ids

def test_brand_enpassant_synergy():
    # 布兰德 + 吃过路兵 (2098)
    hint = synergy.get_synergy_item_hint(None, "63", "2098")
    assert hint is not None
    assert "过路兵全向破绽" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "6653" in item_ids  # 面具

def test_ornn_magic_synergy():
    # 奥恩 + 精怪魔法 (1194)
    hint = synergy.get_synergy_item_hint(None, "516", "1194")
    assert hint is not None
    assert "精怪魔法重装爆轰" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "8020" in item_ids  # 深渊面具

def test_senna_mirage_synergy():
    # 赛娜 + 虚幻武器 (1029)
    hint = synergy.get_synergy_item_hint(None, "235", "1029")
    assert hint is not None
    assert "隔空叠魂" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3087" in item_ids  # 电刀

def test_mordekaiser_conduit_synergy():
    # 莫德凯撒 + 炼狱导管 (1045)
    hint = synergy.get_synergy_item_hint(None, "82", "1045")
    assert hint is not None
    assert "导管圣火领域" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3116" in item_ids  # 冰杖

def test_jarvan_terrain_synergy():
    # 嘉文四世 + 地形专家 (2129)
    hint = synergy.get_synergy_item_hint(None, "59", "2129")
    assert hint is not None
    assert "地形专家自爆AP皇子" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "6656" in item_ids

def test_vayne_rapid_fire_synergy():
    # 薇恩 + 双发快射 (2010)
    hint = synergy.get_synergy_item_hint(None, "67", "2010")
    assert hint is not None
    assert "双发快射破败十六环" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3153" in item_ids  # 破败

def test_garen_quickstride_synergy():
    # 盖伦 + 快步 (2064)
    hint = synergy.get_synergy_item_hint(None, "86", "2064")
    assert hint is not None
    assert "快步双突进挺进旋转" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3078" in item_ids

def test_sylas_sniper_mage_synergy():
    # 塞拉斯 + 神射法师 (1129)
    hint = synergy.get_synergy_item_hint(None, "517", "1129")
    assert hint is not None
    assert "神射暴击邪修" in hint["title"]
    item_ids = [x["item"] for x in hint["items"]]
    assert "3031" in item_ids  # 无尽

def test_combos_26_to_31_evaluation():
    # 联动分为机制推导值（类型 × 耦合度），断言即算分公式的预期
    # 26. 叠角龙 (1204) + 钢化你心 (1152)：堆血线性叠加满耦合 1.0 → 2.5
    res26 = synergy.evaluate_combo_synergies("1204", ["1152"])
    assert res26["bonus"] == 2.5
    assert any("叠角狂澜八倍叠钢" in r for r in res26["reasons"])

    # 27. 超凡邪恶 (1390) + 尤里卡 (1030)：法强/急速资源转化满耦合 → 5.0
    res27 = synergy.evaluate_combo_synergies("1390", ["1030"])
    assert res27["bonus"] == 5.0
    assert any("邪恶尤里卡法神永动" in r for r in res27["reasons"])

    # 28. 双发快射 (2010) + 秘术冲拳 (1058)：频次满耦合 → 5.5
    res28 = synergy.evaluate_combo_synergies("2010", ["1058"])
    assert res28["bonus"] == 5.5
    assert any("双发冲拳极速刷招" in r for r in res28["reasons"])

    # 29. 踢踏舞 (1081) + 全凭身法 (1019)：频次满耦合 → 5.5
    res29 = synergy.evaluate_combo_synergies("1081", ["1019"])
    assert res29["bonus"] == 5.5
    assert any("踢踏身法万速天帝" in r for r in res29["reasons"])

    # 30. 地形专家 (2129) + 面包和奶酪 (1151)：资源转化，耦合 0.8 → 4.0
    res30 = synergy.evaluate_combo_synergies("2129", ["1151"])
    assert res30["bonus"] == 4.0
    assert any("地形封路无限领域" in r for r in res30["reasons"])

    # 31. 高压锅 (2102) + 巨像的勇气 (1018)：堆血线性叠加 → 2.5
    res31 = synergy.evaluate_combo_synergies("2102", ["1018"])
    assert res31["bonus"] == 2.5
    assert any("高压巨像全域熔炉" in r for r in res31["reasons"])


def test_nov12_douyin_round_new_combos_and_pivots(store):
    # 单曲红人 (3060) + 纯粹主义者 (2018)：资源转化满耦合
    c1 = synergy.evaluate_combo_synergies("3060", ["2018"])
    assert c1["bonus"] == 5.0
    assert any("单曲纯粹轰天炮" in r for r in c1["reasons"])

    # 深红钴蓝闪光 (3088) + 虚幻武器 (1029)：频次放大高耦合（共享 on_hit + cdr ≈ 0.9 → 5.0）
    c2 = synergy.evaluate_combo_synergies("3088", ["1029"])
    assert c2["bonus"] == 5.0
    assert any("红蓝虚幻无限火力" in r for r in c2["reasons"])

    # 迷人蝴蝶 (3163) + 蛋白粉奶昔 (1324)：治疗护盾资源转化
    c3 = synergy.evaluate_combo_synergies("3163", ["1324"])
    assert c3["bonus"] > 0
    assert any("蛋白蝴蝶核弹流" in r for r in c3["reasons"])

    # 珠光护手 (1048) + 大腕 (3018)：乘算双修爆伤
    c4 = synergy.evaluate_combo_synergies("1048", ["3018"])
    assert c4["bonus"] > 0
    assert any("大腕法爆核弹" in r for r in c4["reasons"])

    # 由心及物 (1056) + 巫妖大脑 (3094)：半神瑞天帝双转化
    c5 = synergy.evaluate_combo_synergies("1056", ["3094"])
    assert c5["bonus"] > 0
    assert any("半神瑞天帝双转化" in r for r in c5["reasons"])

    # 装甲冲击 (3049) + 泰坦的坚决 (1001)：避坑负联动警告
    cf = synergy.evaluate_combo_synergies("3049", ["1001"])
    assert cf["penalty"] == -3.5
    assert any("泰坦的坚决" in r for r in cf["conflicts"])

    # 弹跳蜜蜂 (3048) 与新版命运之武器 (3081) 锚点装备
    assert "3048" in synergy.AUGMENT_PIVOT_ANCHORS
    b_bee = synergy.get_augment_core_items("3048", store)
    assert any(x["id"] == "2517" for x in b_bee)
    b_destiny = synergy.get_augment_core_items("3081", store)
    assert any(x["id"] == "2517" for x in b_destiny)

    # 亚恒 (904) 与 菲奥娜 (114) 更新后流派档案
    rb_zaahen = synergy.get_hero_rune_build("904", ["3078"], store)
    assert rb_zaahen["is_rune_adapted"] is True
    assert len(rb_zaahen["full_six_items"]) == 6
    rb_fiora = synergy.get_hero_rune_build("114", ["3078"], store)
    assert rb_fiora["is_rune_adapted"] is True
    assert any(x["id"] == "2517" for x in rb_fiora["items"])

    # 联盟张三新增：手镯+大腕 (3123+3018)、嗡嗡+纯粹 (3058+2018)、男枪/EZ/纳尔档案、登峰造极境/王冠之重
    c_zw = synergy.evaluate_combo_synergies("3123", ["3018"])
    assert c_zw["bonus"] > 0 and any("手镯大腕核弹R" in r for r in c_zw["reasons"])
    c_bp = synergy.evaluate_combo_synergies("3058", ["2018"])
    assert c_bp["bonus"] > 0 and any("嗡嗡纯粹急速流" in r for r in c_bp["reasons"])
    assert "3159" in synergy.AUGMENT_PIVOT_ANCHORS
    assert "3132" in synergy.AUGMENT_PIVOT_ANCHORS
    assert synergy.get_hero_rune_build("104", ["3123"], store)["is_rune_adapted"] is True
    assert synergy.get_hero_rune_build("81", ["3048"], store)["is_rune_adapted"] is True
    assert synergy.get_hero_rune_build("150", ["3086"], store)["is_rune_adapted"] is True

    # 联盟张三100全量批次新增：双银不死(2157+1080)、终极唤醒联动(1349+2087/1058)、牙仙子(2083)、吸血鬼(8)、德莱文(119)
    c_imm = synergy.evaluate_combo_synergies("2157", ["1080"])
    assert c_imm["bonus"] > 0 and any("双银不死减伤流" in r for r in c_imm["reasons"])
    c_ua = synergy.evaluate_combo_synergies("1349", ["2087"])
    assert c_ua["bonus"] > 0 and any("终极唤醒大法师" in r for r in c_ua["reasons"])
    c_up = synergy.evaluate_combo_synergies("1349", ["1058"])
    assert c_up["bonus"] > 0 and any("终极冲拳无限Q" in r for r in c_up["reasons"])
    assert "2083" in synergy.AUGMENT_PIVOT_ANCHORS
    assert "2062" in synergy.AUGMENT_PIVOT_ANCHORS
    assert "1002" in synergy.AUGMENT_PIVOT_ANCHORS
    assert synergy.get_hero_rune_build("8", ["1205"], store)["is_rune_adapted"] is True
    assert synergy.get_hero_rune_build("119", ["1004"], store)["is_rune_adapted"] is True


def test_nov20_douyin_3creators_meta_updates(store):
    from lolhex import fit

    # 1. 新增 5 组高价值联动组合
    c_bb = synergy.evaluate_combo_synergies("3018", ["3078"])
    assert c_bb["bonus"] == 3.0 and any("低音大腕260爆伤火车头" in r for r in c_bb["reasons"])

    c_dt = synergy.evaluate_combo_synergies("1056", ["3036"])
    assert c_dt["bonus"] == 4.0 and any("翻倍由心万血叠法流" in r for r in c_dt["reasons"])

    c_bw = synergy.evaluate_combo_synergies("3016", ["3058"])
    assert c_bw["bonus"] == 5.5 and any("嗡嗡无限攻速真伤流" in r for r in c_bw["reasons"])

    c_ap = synergy.evaluate_combo_synergies("2018", ["2087"])
    assert c_ap["bonus"] == 5.0 and any("纯粹大法师极速互刷流" in r for r in c_ap["reasons"])

    c_tk = synergy.evaluate_combo_synergies("3049", ["3265"])
    assert c_tk["bonus"] == 5.0 and any("坚不可破装甲核爆流" in r for r in c_tk["reasons"])

    # 2. 没法力没问题(3059) 避坑大天使(3003) 且适配兰博/凯南/阿卡丽能量英雄
    b_no_mana = synergy.get_augment_core_items("3059", store)
    assert all(x["id"] != "3003" for x in b_no_mana)
    assert any(x["id"] == "6657" for x in b_no_mana)
    for hid in ("68", "85", "84"):
        assert "3059" in synergy.DUAL_PLAYSTYLE_PROFILES[hid]["candidate_augments"]
        assert fit.fit_adjustment("3059", hid)[0] >= fit.DUAL_FIT_MIN

    # 3. 嗡嗡怪兽(3058) 界弓(3302)核心路线与 5 大适配英雄
    b_buzz = synergy.get_augment_core_items("3058", store)
    assert any(x["id"] == "3302" for x in b_buzz)
    for hid in ("67", "96", "200", "10", "5"):
        assert "3058" in synergy.DUAL_PLAYSTYLE_PROFILES[hid]["candidate_augments"]

    # 4. 新增锚点：溺水(3063)、翻倍(3036)、伤不过三(3016)、物转法(1205)、大师铸就(2127)、16.23四坦克
    for aid in ("3063", "3036", "3016", "1205", "2127", "3262", "3263", "3264", "3265"):
        assert aid in synergy.AUGMENT_PIVOT_ANCHORS
        assert len(synergy.get_augment_core_items(aid, store)) >= 3

    # 5. 新增与更新 4.0/16.23 绝活档案（含 11.19 血天帝吸血鬼、小蜜蜂塔姆、翻倍莉莉娅及 30 强绝活）
    rb_lillia = synergy.get_hero_rune_build("876", ["3036"], store)
    assert rb_lillia["is_rune_adapted"] is True and any(x["id"] == "3119" for x in rb_lillia["full_six_items"])
    rb_tk = synergy.get_hero_rune_build("223", ["3086"], store)
    assert rb_tk["is_rune_adapted"] is True and any(x["id"] == "2510" for x in rb_tk["full_six_items"])
    rb_vlad = synergy.get_hero_rune_build("8", ["3132"], store)
    assert rb_vlad["is_rune_adapted"] is True and any(x["id"] == "3083" for x in rb_vlad["full_six_items"])
    for hid, aid in [("39", "3048"), ("42", "1134"), ("360", "1134"), ("78", "3049"), ("350", "1095"),
                     ("36", "1015"), ("887", "1029"), ("234", "3078"), ("799", "1004"), ("26", "2087"),
                     ("25", "2087"), ("19", "2087"), ("121", "2087"), ("238", "3063")]:
        rb = synergy.get_hero_rune_build(hid, [aid], store)
        assert rb["is_rune_adapted"] is True and len(rb["full_six_items"]) == 6

    # 6. 英雄 × 符文机制避坑拦截（不再误加先验，低样本/常规胜率提示避坑）
    for hid, aid in [("13", "3059"), ("38", "3059"), ("55", "3058"), ("222", "3058"), ("22", "3048"), ("54", "3063")]:
        assert fit.fit_adjustment(aid, hid)[0] == 0.0
        tier = synergy.classify_augment_tier(store, hid, aid, 0.50, 0.0, 200)
        assert tier["tag"] == "trap" and "避坑" in tier["summary"]
    # 实测大样本核心胜率仍尊重实测（不死板一刀切）
    tier_core = synergy.classify_augment_tier(store, "13", "3059", 0.56, 3.0, 600)
    assert tier_core["tag"] == "core"




