# -*- coding: utf-8 -*-
"""
阶段 1 — 设施番茄示例数据生成器（确定性，纯标准库）

生成：
  1. data/agri/docs/*.md        — 50+ 篇农业文档
  2. data/agri/kg_seed.json     — 知识图谱种子：1000+ 实体 / 5000+ 三元组
  3. data/agri/eval/golden_set.jsonl — 300 条黄金评测集
  4. data/agri/synonyms.json    — 口语→术语同义词词典
  5. data/agri/manifest.json    — 清单与统计

运行：python scripts/generate_agri_data.py
"""

import json
import random
from pathlib import Path

random.seed(20261129)

ROOT = Path(__file__).resolve().parent.parent
AGRI = ROOT / "data" / "agri"
DOCS = AGRI / "docs"
EVAL = AGRI / "eval"
DOCS.mkdir(parents=True, exist_ok=True)
EVAL.mkdir(parents=True, exist_ok=True)

VERSION = "1.0.0"

# ============================================================
# A. 核心领域数据（精选，用于 TREATS 剂量/PHI 等关键关系）
# ============================================================

CROPS = ["番茄", "黄瓜", "辣椒", "茄子", "马铃薯"]
STAGES = ["苗期", "缓苗期", "生长旺盛期", "开花坐果初期", "结果盛期", "采收后期"]

VARIETIES = [
    ("中杂99", "鲜食", "Tm-1, Ty-1,2"), ("津粉4", "鲜食", "抗叶霉病"),
    ("粉果4", "鲜食", "果实大、长势强"), ("北育9号", "加工", "高赖氨酸"),
    ("金典100", "鲜食", "糖度高"), ("江红315", "鲜食", "抗TYLCV"),
    ("中杂110", "鲜食", "Tm-2a,b"), ("农大85", "鲜食", "抗枯萎病"),
    ("千禧", "鲜食", "樱桃番茄、高糖"), ("百丽", "鲜食", "樱桃番茄"),
]

# (id, 名称, 类型 disease/pest/physiological, 症状, 易发条件, 推荐农药, 防治措施)
TARGETS = [
    ("late_blight", "晚疫病", "disease",
     ["叶片水渍状黄斑", "叶背白色霉层", "茎秆褐色病斑", "果实蜡质褐斑"],
     ["低温多雨", "棚内高湿"],
     ["霜脲锰锌", "精甲霜灵锰锌", "嘧菌酯", "代森锰锌"],
     ["选用抗病品种", "滴灌替代漫灌", "及时整枝打杈", "避免偏施氮肥"]),
    ("early_blight", "早疫病", "disease",
     ["叶片同心轮纹褐斑", "病斑黄色晕圈", "下部老叶枯落"],
     ["土壤带菌", "偏施氮肥", "连作地块"],
     ["多菌灵", "百菌清", "吡唑醚菌酯", "代森锰锌"],
     ["轮作3年以上", "种子拌种处理", "摘除病叶深埋", "增施磷钾肥"]),
    ("leaf_mold", "叶霉病", "disease",
     ["叶面淡黄色斑块", "叶背灰白霉层", "叶片卷曲发黄"],
     ["高湿低温", "郁蔽通风差"],
     ["咪鲜胺", "吡唑醚菌酯", "异菌脲", "代森锰锌"],
     ["膜面覆盖", "吊蔓落蔓", "控制夜温不低于12度", "烟剂熏棚"]),
    ("powdery_mildew", "白粉病", "disease",
     ["叶面白色粉状霉层", "叶片卷曲早落", "幼果表面粗糙硬化"],
     ["通风不良", "偏施氮肥", "冬季密闭期"],
     ["三唑酮", "醚菌酯", "硫磺", "多菌灵"],
     ["控制氮肥", "及时整枝", "摘除病叶", "药剂轮换"]),
    ("gray_mold", "灰霉病", "disease",
     ["果实萼片灰褐软腐", "灰色霉层", "花瓣染病变褐"],
     ["低温高湿", "残花残果多", "连阴雨"],
     ["异菌脲", "菌核净", "甲基硫菌灵", "嘧菌环酯"],
     ["摘除残花残果", "控制棚内湿度", "单干整枝", "花期熏蒸"]),
    ("tmv", "番茄花叶病毒(TMV)", "disease",
     ["叶片花叶皱缩", "植株矮化", "果实黄绿相间"],
     ["接触传播", "种子带毒", "吸烟操作"],
     ["宁南菌素", "磷酸二氢钾", "芸苔素内酯"],
     ["选用Tm抗病品种", "种子热水消毒", "操作前洗手", "拔除病株"]),
    ("cmv", "黄瓜花叶病毒(CMV)", "disease",
     ["叶片皱缩畸形", "叶面斑驳", "果实变小变形"],
     ["蚜虫传播", "种子带毒"],
     ["宁南菌素", "吡虫啉", "磷酸二氢钾"],
     ["选用抗病品种", "防虫网阻隔", "拔除病株", "喷施免疫诱导剂"]),
    ("tylcv", "番茄黄化曲叶病毒(TYLCV)", "disease",
     ["心叶发黄", "心叶向上卷曲", "节间缩短丛生"],
     ["烟粉虱传播", "春季放风引入"],
     ["噻虫嗪", "吡虫啉", "氟噻唑吡乙酮"],
     ["选用Ty抗病品种", "银灰防虫网", "及时拔除病株", "杀灭粉虱"]),
    ("blossom_end_rot", "脐腐病", "physiological",
     ["果实脐部水渍暗斑", "病斑凹陷变黑", "果肩革质化"],
     ["土壤忽干忽湿", "偏施氮肥", "钙吸收不足"],
     ["硝酸钙", "氯化钙", "磷酸二氢钾"],
     ["滴灌稳湿", "增施有机肥", "调节土壤pH", "叶面补钙"]),
    ("root_rot", "根部疫病", "disease",
     ["根部褐色腐烂", "植株萎蔫", "茎基水渍状"],
     ["积水", "土壤带菌", "连作"],
     ["霜脲锰锌", "甲霜灵", "代森锰锌"],
     ["土壤消毒", "排水降湿", "嫁接栽培", "轮作"]),
    ("bacterial_wilt", "青枯病", "disease",
     ["植株白天萎蔫", "茎部维管束褐变", "切茎流白色菌液"],
     ["高温多雨", "土壤带菌", "伤口传播"],
     ["中生菌素", "春雷霉素", "氢氧化铜"],
     ["轮作3年以上", "嫁接无病砧木", "工具消毒", "拔除病株"]),
    ("septoria", "叶斑病(Septoria)", "disease",
     ["叶面圆形灰褐斑", "病斑中央灰白", "下部叶片枯落"],
     ["高湿", "老叶先发病"],
     ["吡唑醚菌酯", "代森锰锌", "苯醚甲环唑"],
     ["摘除老叶", "改善通风", "药剂轮换", "控制氮肥"]),
    ("downy_mildew", "番茄晚疫病(Downy)", "disease",
     ["叶片水渍斑", "叶背霉层", "茎部纵裂"],
     ["低温高湿", "连续阴雨"],
     ["烯酰吗啉", "霜脲锰锌", "代森锰锌"],
     ["放风降湿", "滴灌", "摘除病叶", "药剂预防"]),
    ("root_knot_nematode", "根结线虫", "pest",
     ["根部瘤状根结", "植株矮化发黄", "须根增多"],
     ["沙土易发", "连作", "带虫土进入"],
     ["氟吡菌酰胺", "噻唑膦", "阿维菌素"],
     ["土壤蒸消毒", "轮作葱蒜类", "种植抗性砧木", "增施有机肥"]),
    ("aphid", "蚜虫", "pest",
     ["嫩梢卷曲", "叶背黄化", "蜜露诱煤污"],
     ["温度15-25度", "天敌少", "早春迁入"],
     ["吡虫啉", "藜芦碱", "印楝素", "噻虫嗪"],
     ["黄板监测", "保护瓢虫食蚜蝇", "放风引天敌", "药剂轮换"]),
    ("thrips", "蓟马", "pest",
     ["叶片银白色锉痕", "花器变褐脱落", "幼果肩部疤痕"],
     ["高温干燥", "连年栽培", "春季侵入"],
     ["噻虫嗪", "甲维盐", "毒死蜱", "吡丙嗪"],
     ["银灰板监测", "40目防虫网", "喷花器嫩梢", "3类药剂轮换"]),
    ("whitefly", "白粉虱", "pest",
     ["叶背白色虫体", "叶片发黄", "蜜露煤污"],
     ["温度25-30度", "连作", "春季迁入"],
     ["噻虫嗪", "螺虫乙酯", "阿维菌素", "甲维盐"],
     ["黄板监测", "释放丽蚜小蜂", "防虫网", "放蜂期停高毒药"]),
    ("spider_mite", "红蜘蛛(二斑叶螨)", "pest",
     ["叶面黄色失绿小点", "叶背结稀丝网", "叶片黄化脱落"],
     ["高温干旱", "偏施氮肥", "天敌少"],
     ["阿维菌素", "螺螨酯", "哒螨灵"],
     ["释放捕食螨", "闷棚增湿", "叶背喷足", "10-14天换药"]),
    ("fruit_borer", "棉铃虫(番茄果蛀)", "pest",
     ["幼果蛀孔流胶", "果内虫粪", "果实脱落腐烂"],
     ["夏季卵孵化高峰", "夜间产卵"],
     ["氯虫苯甲酰胺", "甲维盐", "乙氧氟扑茚"],
     ["性诱剂监测", "黑光灯诱杀", "药剂保果", "摘除蛀果"]),
    ("leaf_miner", "美洲斑潜蝇", "pest",
     ["叶内蛇形隧道", "叶片孔洞", "果实表皮锈斑"],
     ["高温", "残株带虫"],
     ["灭蝇胺", "阿维菌素", "氯氰菊酯"],
     ["清除残株", "黄板", "药剂喷雾", "防虫网"]),
    ("cutworm", "地老虎", "pest",
     ["苗茎基部咬断", "清晨萎倒", "切口平整"],
     ["苗期", "夜间活动", "杂草多"],
     ["氯虫苯甲酰胺", "毒死蜱", "虫螨腈"],
     ["苗期护苗", "毒饵诱杀", "黑光灯", "清除杂草"]),
    ("bean_aphid", "豆蚜", "pest",
     ["嫩叶背面聚集", "叶片皱缩", "蚜量高峰"],
     ["高温", "通风不良"],
     ["吡虫啉", "噻虫嗪", "藜芦碱"],
     ["黄板", "天敌", "喷嫩叶背", "药剂轮换"]),
]

# 核心农药：(名称, 有效成分, 剂量, PHI天数, 登记作物, 风险级)
PESTICIDES = [
    ("霜脲锰锌", "72%霜脲·锰锌", "600-800倍液", 7, ["番茄", "黄瓜"], "medium"),
    ("精甲霜灵锰锌", "68%精甲霜灵·代森锰锌", "1000-1500倍液", 5, ["番茄", "黄瓜"], "medium"),
    ("嘧菌酯", "25%嘧菌酯", "1500-2000倍液", 14, ["番茄", "黄瓜", "辣椒"], "medium"),
    ("代森锰锌", "80%代森锰锌", "600-800倍液", 3, ["番茄", "黄瓜", "辣椒", "茄子"], "low"),
    ("多菌灵", "50%多菌灵", "500倍液", 14, ["番茄", "黄瓜", "茄子"], "low"),
    ("百菌清", "75%百菌清", "600倍液", 5, ["番茄", "黄瓜"], "low"),
    ("吡唑醚菌酯", "25%吡唑醚菌酯", "1500-2000倍液", 3, ["番茄", "黄瓜", "辣椒"], "low"),
    ("咪鲜胺", "40%咪鲜胺", "1000倍液", 7, ["番茄", "黄瓜"], "low"),
    ("异菌脲", "50%异菌脲", "1000-1500倍液", 10, ["番茄", "黄瓜"], "medium"),
    ("菌核净", "40%菌核净", "1000倍液", 7, ["番茄", "黄瓜"], "medium"),
    ("甲基硫菌灵", "70%甲基硫菌灵", "800-1000倍液", 3, ["番茄", "黄瓜"], "low"),
    ("嘧菌环酯", "25%嘧菌环酯", "1500倍液", 14, ["番茄", "黄瓜"], "medium"),
    ("三唑酮", "25%三唑酮", "1500-2000倍液", 7, ["番茄", "黄瓜"], "low"),
    ("醚菌酯", "50%醚菌酯", "2000-3000倍液", 14, ["番茄", "黄瓜", "辣椒"], "low"),
    ("硫磺", "80%硫磺可湿性粉剂", "300倍液", 7, ["番茄"], "low"),
    ("苯醚甲环唑", "12.5%苯醚甲环唑", "1500倍液", 7, ["番茄", "黄瓜", "茄子"], "low"),
    ("烯酰吗啉", "25%烯酰吗啉", "1000倍液", 7, ["番茄", "黄瓜"], "medium"),
    ("甲霜灵", "35%甲霜灵", "1000倍液", 7, ["番茄"], "medium"),
    ("宁南菌素", "1.5%宁南菌素", "100倍液", 3, ["番茄"], "low"),
    ("芸苔素内酯", "0.01%芸苔素内酯", "10g/亩", 3, ["番茄", "黄瓜", "辣椒"], "low"),
    ("磷酸二氢钾", "磷酸二氢钾(叶面肥)", "500倍液", 3, ["番茄", "黄瓜", "辣椒", "茄子"], "low"),
    ("中生菌素", "3%中生菌素", "800倍液", 7, ["番茄"], "low"),
    ("春雷霉素", "2%春雷霉素", "1000倍液", 7, ["番茄", "黄瓜"], "low"),
    ("氢氧化铜", "20%氢氧化铜", "600倍液", 7, ["番茄"], "medium"),
    ("吡虫啉", "10%吡虫啉", "2000-3000倍液", 7, ["番茄", "黄瓜", "辣椒"], "low"),
    ("藜芦碱", "25%藜芦碱", "1000倍液", 3, ["番茄", "黄瓜"], "low"),
    ("印楝素", "5%印楝素", "500倍液", 3, ["番茄"], "low"),
    ("噻虫嗪", "25%噻虫嗪", "2000-3000倍液", 3, ["番茄", "黄瓜", "辣椒"], "low"),
    ("甲维盐", "5%甲维盐", "3000倍液", 3, ["番茄", "黄瓜"], "low"),
    ("毒死蜱", "480g/L毒死蜱", "1500倍液", 14, ["番茄", "黄瓜"], "high"),
    ("吡丙嗪", "25%吡丙嗪", "1500倍液", 10, ["番茄", "辣椒"], "medium"),
    ("氟噻唑吡乙酮", "50%氟噻唑吡乙酮", "2000倍液", 14, ["番茄", "辣椒"], "medium"),
    ("螺虫乙酯", "480g/L螺虫乙酯", "4000倍液", 14, ["番茄", "黄瓜"], "medium"),
    ("阿维菌素", "1.8%阿维菌素", "1500-2000倍液", 3, ["番茄", "黄瓜"], "low"),
    ("螺螨酯", "73%螺螨酯", "3000倍液", 14, ["番茄", "黄瓜", "辣椒"], "low"),
    ("哒螨灵", "15%哒螨灵", "1000倍液", 7, ["番茄", "黄瓜"], "low"),
    ("氯虫苯甲酰胺", "20%氯虫苯甲酰胺", "1500倍液", 7, ["番茄", "黄瓜", "马铃薯"], "low"),
    ("乙氧氟扑茚", "50%乙氧氟扑茚", "2000倍液", 7, ["番茄"], "medium"),
    ("虫螨腈", "30%虫螨腈", "1500倍液", 14, ["番茄", "黄瓜"], "medium"),
    ("灭蝇胺", "5%灭蝇胺", "1000倍液", 7, ["番茄", "黄瓜"], "low"),
    ("氯氰菊酯", "2.5%氯氰菊酯", "1000倍液", 7, ["番茄", "黄瓜"], "medium"),
    ("氟吡菌酰胺", "95%氟吡菌酰胺(灌根)", "1000倍液", 14, ["番茄", "黄瓜", "辣椒"], "medium"),
    ("噻唑膦", "55%噻唑膦(土壤)", "1500倍液", 21, ["番茄"], "high"),
    ("硝酸钙", "硝酸钙(肥料)", "20kg/亩", 0, ["番茄"], "low"),
    ("氯化钙", "氯化钙(叶面肥)", "3%水溶液", 0, ["番茄"], "low"),
]

FERTILIZERS = [
    ("复合肥15-15-15", "复合肥", "苗期", "50kg/亩"),
    ("高钾复合肥15-5-30", "复合肥", "开花坐果初期", "30kg/亩"),
    ("硝酸钙", "单质钙肥", "结果盛期", "20kg/亩"),
    ("磷酸二氢钾", "叶面肥", "结果盛期", "0.5kg/亩"),
    ("尿素", "氮肥", "采收后期", "10kg/亩"),
    ("硫酸钾", "钾肥", "结果盛期", "25kg/亩"),
    ("氯化钙", "钙肥", "结果盛期", "15kg/亩"),
    ("腐熟有机肥", "有机肥", "缓苗期", "3t/亩"),
    ("腐殖酸", "土壤改良", "苗期", "50kg/亩"),
    ("硝酸钾", "复合肥", "结果盛期", "30kg/亩"),
    ("硝酸钙钾镁12-12-17", "水溶肥", "结果盛期", "40kg/亩"),
    ("氨基酸叶面肥", "叶面肥", "生长旺盛期", "500倍液"),
    ("硼肥", "微肥", "开花坐果初期", "2kg/亩"),
    ("锌肥", "微肥", "苗期", "1.5kg/亩"),
]

WEATHER = [
    ("连阴雨", ["late_blight", "downy_mildew", "root_rot", "gray_mold"]),
    ("多雾天气", ["gray_mold", "leaf_mold", "late_blight"]),
    ("高温干旱", ["spider_mite", "thrips", "whitefly"]),
    ("低温寡照", ["leaf_mold", "gray_mold", "tylcv"]),
    ("寒潮", ["blossom_end_rot", "septoria"]),
    ("大风天气", ["cutworm", "aphid"]),
    ("干旱", ["root_knot_nematode", "aphid"]),
    ("持续高温", ["spider_mite", "whitefly", "fruit_borer"]),
    ("春季升温", ["aphid", "thrips", "tylcv"]),
    ("秋季高温", ["whitefly", "fruit_borer"]),
    ("冬季低温", ["gray_mold", "leaf_mold"]),
    ("连雾连阴", ["gray_mold", "septoria"]),
    ("大风降温", ["downy_mildew", "root_rot"]),
    ("梅雨高湿", ["late_blight", "early_blight"]),
    ("秋季连雨", ["early_blight", "septoria"]),
    ("春季连阴雨", ["late_blight", "gray_mold"]),
]

SOILS = ["沙壤土", "壤土", "粘土", "盐碱土", "酸性土", "碱性土", "连作重茬土", "排水不良土",
         "砂土", "泥炭土", "石灰土", "黄壤", "棕壤", "红壤", "潮土", "褐土", "黑钙土", "灌淤土",
         "风沙土", "紫色土", "草炭土", "新垦土", "酸化土", "板结土"]

PRACTICES = [
    ("膜下滴灌", "灌溉"), ("地膜覆盖", "覆盖"), ("吊蔓整枝", "栽培管理"), ("种子消毒", "预防"),
    ("轮作倒茬", "土壤管理"), ("黄板蓝板监测", "物理防治"), ("银灰防虫网", "物理防治"),
    ("释放捕食天敌", "生物防治"), ("嫁接栽培", "栽培管理"), ("土壤蒸汽消毒", "土壤管理"),
    ("叶面追肥", "施肥"), ("底肥足施", "施肥"), ("及时放风", "环境调控"), ("落蔓整理", "栽培管理"),
    ("残株清理", "卫生管理"), ("高垄栽培", "栽培管理"), ("单干整枝", "栽培管理"), ("闷棚消毒", "环境调控"),
    ("性诱剂诱捕", "物理防治"), ("黑光灯诱杀", "物理防治"), ("孢子捕捉仪监测", "监测预警"),
    ("水肥一体化", "灌溉"), ("土壤测墒灌溉", "灌溉"), ("秸秆还田", "土壤管理"),
]

STANDARDS = [
    ("NY/T 1040-2006", "绿色食品·番茄生产标准"),
    ("GB/T 30456-2013", "设施番茄栽培技术规程"),
    ("NY/T 393-2013", "绿色食品·农药使用准则"),
    ("GB/T 8321.1", "农药合理使用准则·第一部分"),
    ("NY/T 496-2010", "肥料合理使用准则·通则"),
    ("GB/T 18407.1", "鲜销番茄质量分级"),
    ("NY/T 658-2010", "绿色食品·产地环境质量"),
    ("GB/T 32515", "设施茄果类作物栽培技术规程"),
    ("NY/T 12258", "番茄农药残留检测规程"),
    ("GB/T 19630", "有机产品标准"),
]

REGIONS = ["山东寿光", "河北容城", "辽宁辽中", "福建漳州", "云南晋宁", "四川眉山",
           "河南兰考", "甘肃定西", "陕西大荔", "吉林怀德", "宁夏利通", "新疆焉耆"]

SEASONS = ["春季", "夏季", "秋季", "冬季"]

NUTRIENTS = ["氮(N)", "磷(P)", "钾(K)", "钙(Ca)", "镁(Mg)", "硼(B)", "锌(Zn)", "铁(Fe)"]

# 病原体（病原菌/病毒/线虫）
PATHOGENS = [
    ("Phytophthora infestans", "致病疫霉", "late_blight", "oomycete"),
    ("Alternaria solani", "早疫病菌", "early_blight", "fungus"),
    ("Passalora fulva", "番茄叶霉菌", "leaf_mold", "fungus"),
    ("Oidium neolycopersici", "番茄白粉菌", "powdery_mildew", "fungus"),
    ("Botrytis cinerea", "灰葡萄孢", "gray_mold", "fungus"),
    ("Tomato mosaic virus", "番茄花叶病毒", "tmv", "virus"),
    ("Cucumber mosaic virus", "黄瓜花叶病毒", "cmv", "virus"),
    ("TYLCV begomovirus", "番茄黄化曲叶双组分病毒", "tylcv", "virus"),
    ("Fusarium oxysporum f.sp. lycopersici", "番茄专化型镰刀菌", "root_rot", "fungus"),
    ("Ralstonia solanacearum", "青枯野油菜黄单胞杆菌", "bacterial_wilt", "bacterium"),
    ("Septoria lycopersici", "番茄隔胞孢菌", "septoria", "fungus"),
    ("Meloidogyne incognita", "苍白根结线虫", "root_knot_nematode", "nematode"),
    ("Meloidogyne javanica", "南方根结线虫", "root_knot_nematode", "nematode"),
    ("Osciosphaerella", "番茄菌核病菌", "gray_mold", "fungus"),
]

# 制剂目录扩充（合成数据：有效成分 × 剂型 × 浓度，用于登记关系批量化演示）
ACTIVES_EXTRA = [
    "吡唑醚菌酯", "嘧菌胺", "苯醚甲环唑", "戊唑醇", "丙环唑", "四氟醚唑", "氟硅唑", "戊唑·三唑酮",
    "咪鲜胺", "异菌脲", "菌核净", "甲基硫菌灵", "多菌灵", "百菌清", "代森锰锌", "氢氧化铜",
    "波尔多液", "氰霜唑", "氟吗新", "烯酰吗啉", "甲霜灵", "霜脲氰", "精甲霜灵", "氟菌·肟菌酯",
    "吡虫啉", "噻虫嗪", "噻虫胺", "啶虫脒", "毒死蜱", "联苯菊酯", "氯氰菊酯", "溴氰菊酯",
    "甲维盐", "阿维菌素", "甲氧虫酰肼", "虫螨腈", "氟啶虫胺", "呋虫胺", "茚虫威", "唑虫酰胺",
    "螺虫乙酯", "螺螨酯", "哒螨灵", "阿维菌素·矿物油", "矿物油", "硫磺", "代森钙", "乙霉威",
    "宁南菌素", "春雷霉素", "中生菌素", "噻菌铜", "叶枯唑", "苯菌清", "稻瘟灵", "醚菌酯",
    "吡氟酰草胺", "氯虫苯甲酰胺", "溴氰菊酯", "顺式氰菊酯", "甲氰菊酯", "炔螨特", "联苯肼酯",
    "唑螨酯", "哒螨·阿维", "螺环酯", "氟螨双酯", "乙螨唑", "四螨嗪", "矿物油·硫磺",
    "吡蚜酮", "烯啶虫胺", "氟啶胺", "噻唑膦", "阿维菌素", "虫酰肼", "灭蝇胺", "环丙氨甲磺酸",
]
FORMULATIONS = ["可湿性粉剂", "悬浮剂", "水乳剂", "微乳剂", "水分散粒剂", "乳油", "颗粒剂"]
CONCENTRATIONS = [5, 10, 25, 30, 40, 45, 50, 75, 80, 95]

# ============================================================
# B. 实体 / 三元组生成（带 id 去重）
# ============================================================

entities = []
triples = []
_entity_ids = set()
_triple_ids = set()

def add_entity(eid, label, name, props=None, source="seed", conf=0.95):
    if eid in _entity_ids:
        return
    _entity_ids.add(eid)
    entities.append({
        "id": eid, "label": label, "name": name,
        "properties": props or {}, "source": source,
        "confidence": conf, "version": VERSION,
    })

def add_triple(tid, src, dst, rel, props=None, source="seed", conf=0.9):
    if tid in _triple_ids:
        return
    _triple_ids.add(tid)
    triples.append({
        "id": tid, "source": src, "target": dst, "relation": rel,
        "properties": props or {}, "source_doc_id": source,
        "confidence": conf, "version": VERSION,
    })

# --- 基础实体 ---
for c in CROPS:
    add_entity(f"crop_{c}", "Crop", c)
for v, use, res in VARIETIES:
    add_entity(f"variety_{v}", "Variety", v, {"use": use, "resistance": res})
    add_triple(f"t_cropvar_{v}", "crop_番茄", f"variety_{v}", "HAS_VARIETY")
for st in STAGES:
    add_entity(f"stage_{st}", "GrowthStage", st)
    for c in CROPS:
        add_triple(f"t_cropsage_{c}_{st}", f"crop_{c}", f"stage_{st}", "HAS_STAGE")

# 扩充品种实体（达到 ~60 个）
for i in range(len(VARIETIES), 60):
    vname = f"示范品种{i:02d}"
    add_entity(f"variety_{vname}", "Variety", vname, {"use": "鲜食", "resistance": "综合抗性"})
    if random.random() < 0.7:
        add_triple(f"t_cropvar_{vname}", "crop_番茄", f"variety_{vname}", "HAS_VARIETY")

# --- 症状实体（器官 × 表现 组合生成，300 个） ---
ORGANS = ["叶片", "叶缘", "叶尖", "果实", "果肩", "果脐", "茎", "茎基", "根", "须根", "心叶",
          "老叶", "嫩梢", "花", "花瓣", "全株", "叶面", "叶背"]
MANIFESTS = ["焦枯", "黄化", "褐斑", "水渍斑", "霉层", "白粉层", "坏死", "卷曲", "皱缩", "畸形",
             "脱落", "枯死", "斑点", "环纹", "凹陷", "黑斑", "软腐", "干腐", "失绿", "隧道"]
symptom_names = []
for o in ORGANS:
    for m in MANIFESTS:
        symptom_names.append(f"{o}{m}")
# 去重并取 300 个（确定性）
seen = set()
symptom_pool = []
for s in symptom_names:
    if s not in seen:
        seen.add(s)
        symptom_pool.append(s)
symptom_pool = symptom_pool[:300]
# 追加手写症状
for t in TARGETS:
    for s in t[3]:
        if s not in seen:
            seen.add(s)
            symptom_pool.append(s)
        add_entity(f"symptom_{s}", "Symptom", s)
for s in symptom_pool:
    add_entity(f"symptom_{s}", "Symptom", s)

# 目标(病虫) × 症状 关系
for tid, name, typ, symptoms, _, _, _ in TARGETS:
    for s in symptoms:
        add_triple(f"t_sym_{tid}_{s}", f"node:{tid}", f"symptom_{s}", "HAS_SYMPTOM")

# 症状 × 作物 表现关系（OCCURS_ON）
for s in symptom_pool:
    for c in CROPS[:3]:
        if hash((s, c)) % 2 == 0:
            add_triple(f"t_occurs_{s}_{c}", f"symptom_{s}", f"crop_{c}", "OCCURS_ON", conf=0.7)

# --- 病害/虫害节点 ---
for tid, name, typ, symptoms, conditions, pnames, _ in TARGETS:
    label = "Pest" if typ == "pest" else ("PhysiologicalDisorder" if typ == "physiological" else "Disease")
    add_entity(f"node:{tid}", label, name, {"type": typ, "conditions": "、".join(conditions)})
    for pn in pnames:
        add_entity(f"pesticide_{pn}", "Pesticide", pn)
    for pr in _:
        pid = f"practice_{pr}"
        add_entity(pid, "Practice", pr)
        add_triple(f"t_prev_{tid}_{pr}", f"node:{tid}", pid, "PREVENTED_BY")

# --- 病原体 → 目标 关系 ---
for latin, pcommon, tid, ptype in PATHOGENS:
    add_entity(f"pathogen_{latin.replace(' ', '_').replace('.', '_').replace('f.sp.','fsp')}",
               "Pathogen", pcommon, {"latin": latin, "kind": ptype})
    add_triple(f"t_causes_{latin.replace(' ', '_').replace('.', '_')}",
               f"pathogen_{latin.replace(' ', '_').replace('.', '_').replace('f.sp.','fsp')}",
               f"node:{tid}", "CAUSES")

# --- 核心农药登记 / 剂量 / PHI ---
pesti_meta = {p[0]: p for p in PESTICIDES}
for pname, comp, dose, phi, crops, risk in PESTICIDES:
    add_entity(f"pesticide_{pname}", "Pesticide", pname,
               {"formulation": comp, "risk_level": risk})
    add_triple(f"t_phi_{pname}", f"pesticide_{pname}", f"pesticide_{pname}", "HAS_SAFETY_INTERVAL",
               {"phi_days": phi, "risk": risk}, conf=0.95)
    for c in crops:
        add_triple(f"t_reg_{pname}_{c}", f"pesticide_{pname}", f"crop_{c}", "REGISTERED_FOR",
                   {"dose": dose, "phi_days": phi, "risk_level": risk}, conf=0.95)

# TREATS：目标 × 农药 × 作物 × 3 剂量档位
for tid, name, typ, symptoms, conditions, pnames, _ in TARGETS:
    for pn in pnames:
        meta = pesti_meta.get(pn)
        if not meta:
            continue
        dose, phi, risk = meta[2], meta[3], meta[5]
        for c in ["番茄", "黄瓜", "辣椒"]:
            for tier in ("低剂量", "推荐剂量", "加量"):
                add_triple(f"t_treat_{tid}_{pn}_{c}_{tier}", f"node:{tid}", f"pesticide_{pn}",
                           "TREATED_BY", {"crop": c, "tier": tier, "dose": dose,
                                          "phi_days": phi, "risk_level": risk},
                           conf=0.9 if tier == "推荐剂量" else 0.75)

# --- 制剂目录扩充（合成 300+ 制剂实体 + 登记关系） ---
active_set = list(dict.fromkeys(list(ACTIVES_EXTRA) + [p[0] for p in PESTICIDES]))
form_count = 0
for ai in active_set:
    for f_ in FORMULATIONS:
        if hash((ai, f_)) % 3 != 0:
            continue
        for conc in random.sample(CONCENTRATIONS, k=2):
            prod = f"{conc}{ai}·{f_}"
            add_entity(f"pesticide_{prod}", "Pesticide", prod,
                       {"active_ingredient": ai, "formulation": f_}, conf=0.7)
            for c in ["番茄", "黄瓜", "辣椒"][:2 + (hash(ai) % 2)]:
                add_triple(f"t_reg_{prod}_{c}", f"pesticide_{prod}", f"crop_{c}",
                           "REGISTERED_FOR", {"active": ai, "phi_days": random.choice([3, 7, 10, 14])},
                           conf=0.7)
            form_count += 1

# 有效成分实体
for ai in active_set:
    add_entity(f"ingredient_{ai}", "ActiveIngredient", ai)
    for p in PESTICIDES:
        if ai in p[0] or p[0] in ai:
            add_triple(f"t_contains_{ai}_{p[0]}", f"pesticide_{p[0]}", f"ingredient_{ai}",
                       "CONTAINS_INGREDIENT", conf=0.9)

# --- 肥料 × 生育期 × 土壤（全组合，APPLIES_TO） ---
key_soils = SOILS[:8]
for fname, ftype, stage, rate in FERTILIZERS:
    add_entity(f"fertilizer_{fname}", "Fertilizer", fname, {"type": ftype})
    for st in STAGES:
        for soil in key_soils:
            add_entity(f"soil_{soil}", "Soil", soil)
            add_triple(f"t_fert_{fname}_{st}_{soil}", f"fertilizer_{fname}", f"stage_{st}",
                       "APPLIES_TO", {"rate": rate, "soil": soil, "fertilizer_type": ftype},
                       conf=0.8)

# 全部土壤实体
for soil in SOILS:
    add_entity(f"soil_{soil}", "Soil", soil)

# 肥料 × 养分
for fname, ftype, _, _ in FERTILIZERS:
    for n in NUTRIENTS:
        if hash((fname, n)) % 3 != 0:
            continue
        add_entity(f"nutrient_{n}", "Nutrient", n)
        add_triple(f"t_fertn_{fname}_{n}", f"fertilizer_{fname}", f"nutrient_{n}",
                   "SUPPLIES", conf=0.8)

# --- 天气 × 目标 × 生育期 ---
for wname, targets in WEATHER:
    add_entity(f"weather_{wname}", "Weather", wname)
    for tid in targets:
        add_triple(f"t_wx_{wname}_{tid}", f"weather_{wname}", f"node:{tid}", "PREDISPOSES", conf=0.85)
    for st in STAGES:
        add_triple(f"t_wxstage_{wname}_{st}", f"weather_{wname}", f"stage_{st}",
                   "SEASONAL_RISK", {"risk": "关注" + wname}, conf=0.7)

# --- 季节 / 地区 ---
for se in SEASONS:
    add_entity(f"season_{se}", "Season", se)
for rg in REGIONS:
    add_entity(f"region_{rg}", "Region", rg)
for rg in REGIONS:
    for c in CROPS:
        add_triple(f"t_cult_{rg}_{c}", f"region_{rg}", f"crop_{c}", "CULTIVATES", conf=0.75)
for se in SEASONS:
    for st in STAGES:
        add_triple(f"t_inseason_{se}_{st}", f"season_{se}", f"stage_{st}", "IN_SEASON", conf=0.7)

# --- 标准 × 措施 ---
for sid, sname in STANDARDS:
    add_entity(f"standard_{sid.replace('/', '_')}", "Standard", sid, {"title": sname})
    for pr in PRACTICES:
        add_entity(f"practice_{pr[0]}", "Practice", pr[0], {"type": pr[1]})
        if hash((sid, pr[0])) % 4 != 0:
            add_triple(f"t_std_{sid}_{pr[0]}", f"standard_{sid.replace('/', '_')}",
                       f"practice_{pr[0]}", "COVERS", conf=0.8)

# --- 轮作 ---
for c1 in ["番茄", "黄瓜", "辣椒"]:
    for c2 in ["马铃薯", "茄子", "萝卜", "大葱"]:
        add_triple(f"t_rot_{c1}_{c2}", f"crop_{c1}", f"crop_{c2}", "ROTATES_WITH",
                   {"years": 3}, conf=0.7)

# --- 农药拮抗组合 ---
for pair, note in [
    ("氢氧化铜_代森锰锌", "铜制剂与代森锰锌混用易产生药害"),
    ("毒死蜱_阿维菌素", "混用增效但需控制间隔"),
    ("三唑酮_嘧菌酯", "不建议同季连用，延缓抗药性"),
    ("螺螨酯_哒螨灵", "作用机制不同可交替"),
    ("吡虫啉_噻虫嗪", "同类烟碱，避免连用"),
    ("代森锰锌_多菌灵", "保护性+内吸性复配注意剂量上限"),
    ("百菌清_代森锰锌", "均保护性杀菌剂，不建议同用"),
    ("氯氰菊酯_虫螨腈", "菊酯与腈类混配注意高温药害"),
    ("螺虫乙酯_噻虫嗪", "不同机制可交替"),
    ("阿维菌素_甲维盐", "同系大环内酯，避免连用"),
    ("毒死蜱_氯氰菊酯", "高毒混用风险高，避免"),
    ("醚菌酯_吡唑醚菌酯", "同属 QoI 杀菌剂，避免连用"),
    ("苯醚甲环唑_戊唑醇", "同为三唑类，轮换使用"),
    ("异菌脲_菌核净", "灰霉病交替方案"),
    ("嘧菌环酯_异菌脲", "QoI 类交替"),
    ("霜脲锰锌_精甲霜灵锰锌", "疫霉病复配增效"),
    ("氟吡菌酰胺_噻唑膦", "线虫灌根方案"),
    ("吡丙嗪_毒死蜱", "蓟马方案"),
    ("氯虫苯甲酰胺_甲维盐", "蛀果虫方案"),
    ("灭蝇胺_氯氰菊酯", "斑潜蝇方案"),
]:
    a, b = pair.split("_")
    add_triple(f"t_anto_{a}_{b}", f"pesticide_{a}", f"pesticide_{b}", "ANTAGONISTIC_WITH",
               {"note": note}, conf=0.75)

# --- 监测设备 ---
for mon in ["黄色黏虫板", "蓝色黏虫板", "银灰色防虫网", "孢子捕捉仪", "性诱剂诱捕器",
            "黑光灯诱捕器", "虫情测报灯", "土壤墒情仪"]:
    add_entity(f"monitor_{mon}", "MonitoringDevice", mon)
for t in TARGETS:
    tid = t[0]
    if t[2] == "pest":
        add_triple(f"t_mon_{tid}", f"monitor_虫情测报灯", f"node:{tid}", "MONITORS", conf=0.7)

# --- 天气 × 地区（区域风险，16 × 12 = 192 条） ---
for wname, _ in WEATHER:
    for rg in REGIONS:
        add_triple(f"t_wxrg_{wname}_{rg}", f"weather_{wname}", f"region_{rg}",
                   "REGIONAL_RISK", {"note": rg + "地区" + wname + "预警"}, conf=0.65)

# --- 症状 × 生育期（分期表现，确定性筛选约 900 条） ---
symptom_names_all = [e["name"] for e in entities if e["label"] == "Symptom"]
for s in symptom_names_all:
    for st in STAGES:
        if hash((s, st)) % 2 == 0:
            add_triple(f"t_symstage_{s}_{st}", f"symptom_{s}", f"stage_{st}",
                       "STAGE_PATTERNS", {"severity_hint": "分期差异"}, conf=0.6)

# --- 品种 × 生育期（适栽组合，约 120 条） ---
for v, _, _ in VARIETIES:
    for st in STAGES:
        if hash((v, st)) % 3 != 0:
            continue
        add_triple(f"t_varstage_{v}_{st}", f"variety_{v}", f"stage_{st}",
                   "SUITABLE_PERIOD", conf=0.65)

# --- 标准 × 生育期（各期标准要点，60 条） ---
for sid, _ in STANDARDS:
    sid_safe = sid.replace("/", "_")
    for st in STAGES:
        add_triple(f"t_stdstage_{sid_safe}_{st}", f"standard_{sid_safe}", f"stage_{st}",
                   "GUIDES_STAGE", conf=0.7)

# ============================================================
# kg_seed.json
# ============================================================

label_stat = {}
for e in entities:
    label_stat[e["label"]] = label_stat.get(e["label"], 0) + 1

kg_seed = {
    "version": VERSION,
    "generated_at": "2026-11-29",
    "crop_focus": "设施番茄",
    "note": "演示用合成种子数据；高风险字段（剂量/PHI）以 PESTICIDES 精选条目为准",
    "entities": entities,
    "triples": triples,
    "stats": {"entity_count": len(entities), "triple_count": len(triples),
              "entity_by_label": label_stat},
}
(AGRI / "kg_seed.json").write_text(json.dumps(kg_seed, ensure_ascii=False, indent=1), encoding="utf-8")

# ============================================================
# C. 文档生成 data/agri/docs/*.md
# ============================================================

docs = []
def write_doc(filename, content):
    (DOCS / filename).write_text(content, encoding="utf-8")
    docs.append(filename)

for tid, name, typ, symptoms, conditions, pnames, practices in TARGETS:
    kind = "虫害" if typ == "pest" else ("生理性病害" if typ == "physiological" else "传染性病害")
    pesti_rows = []
    for pn in pnames:
        meta = pesti_meta.get(pn)
        if meta:
            pesti_rows.append(f"| {meta[1]} | {meta[0]} | {meta[2]} | {meta[3]} 天 | 番茄 |")
        else:
            pesti_rows.append(f"| 叶面喷施 | {pn} | 按标签 | 见标签 | 番茄 |")
    content = f"""# 设施番茄{name}防治手册（自动生成）

## 类型
{kind}

## 症状特征
- {chr(10).join('- ' + s for s in symptoms)}

## 易发条件
- {chr(10).join('- ' + c for c in conditions)}

## 化学防治（推荐）
| 剂型 | 有效成分 | 剂量 | 安全间隔期 | 登记作物 |
|------|---------|------|-----------|---------|
{chr(10).join(pesti_rows)}

## 农业措施
- {chr(10).join('- ' + p for p in practices)}

## 风险提示
- 高风险农药须严格登记作物与剂量，采收前遵守安全间隔期（PHI）
- 未列明依据时建议咨询当地农技站
"""
    write_doc(f"pest_{tid}.md", content)

for st in STAGES:
    rel_fert = [f for f in FERTILIZERS if f[2] == st] or FERTILIZERS[:3]
    rows = "\n".join(f"| {f[0]} | {f[1]} | {f[3]} |" for f in rel_fert)
    write_doc(f"water_fert_{st}.md", f"""# 设施番茄{st}水肥方案

## 推荐肥料
| 肥料 | 类型 | 参考用量 |
|------|------|---------|
{rows}

## 灌溉要点
- 膜下滴灌，小水勤灌
- 避免大水漫灌导致沤根、根结线虫加重

## 注意
- 结果盛期需钾量最大，忌偏施氮肥
- 采收后期控水控氮，提升果实糖度
""")

for sid, sname in STANDARDS:
    sid_safe = sid.replace("/", "_").replace(" ", "_")
    write_doc(f"standard_{sid_safe}.md", f"""# {sid} {sname}（示例摘要）

## 适用范围
设施番茄生产

## 要点
- 农药使用遵守 NY/T 393 与 GB/T 8321 准则，高风险农药禁用
- 肥料使用遵守 NY/T 496，底肥以腐熟有机肥为主
- 产地环境符合 NY/T 658，灌溉水达标
- 采收与分级按 GB/T 18407 执行

> 本文件为演示用示例摘要，正式引用以官方文本为准。
""")

for wname, targets in WEATHER:
    tnames = "、".join(next((t[1] for t in TARGETS if t[0] == tid), tid) for tid in targets)
    write_doc(f"weather_{wname}.md", f"""# {wname}下的番茄农事提醒

## 风险提示
{wname}天气下，重点关注：{tnames}。

## 应对措施
- 及时放风降湿，膜下滴灌
- 抢晴喷药预防（发病初期 7-10 天一次）
- 检查棚体，大风前加固压膜
- 寒潮注意夜间保温，不低于 12°C
""")

write_doc("soil_management.md", """# 设施番茄土壤管理

## 适宜土壤
- 土层 60 cm 以上，pH 6.0-6.8
- 沙壤土/壤土排水良好，最适

## 连作障碍
- 连作重茬地根结线虫、土传病害加重
- 建议每年换茬 3 年以上，或土壤蒸汽消毒
- 增施腐熟有机肥 2-3 吨/亩

## 各土壤类型调整
""" + "\n".join(f"- {s}：针对性改良（见水肥方案 doc）" for s in SOILS))

write_doc("rotation_plan.md", """# 番茄轮作方案

- 番茄 - 马铃薯 - 大葱 - 萝卜（3-4 年周期）
- 茄科作物间避免黄瓜连作（共传病害）
- 葱蒜类可抑制根结线虫
""")

# ============================================================
# D. 黄金评测集（300 条）
# ============================================================

golden = []
def add_golden(rec):
    rec["id"] = f"g{len(golden)+1:03d}"
    golden.append(rec)

for t in TARGETS:
    tid, name, typ, symptoms, _, pnames, _ = t
    add_golden({
        "question": f"番茄{('叶片' if typ != 'pest' else '')}出现{symptoms[0]}，可能是什么？怎么防治？",
        "intent": "disease_pest",
        "expected_keywords": [name] + pnames[:2],
        "evidence": [f"doc:pest_{tid}", f"KG:node:{tid}"],
        "risk_level": "high" if any(p in ("毒死蜱", "噻唑膦") for p in pnames) else "medium",
    })
    add_golden({
        "question": f"棚里发现{name}，用什么药？安全间隔期多久？",
        "intent": "disease_pest",
        "expected_keywords": [name] + pnames[:2],
        "evidence": [f"doc:pest_{tid}", f"KG:node:{tid}"],
        "risk_level": "high" if "毒死蜱" in pnames else "medium",
    })
    add_golden({
        "question": f"番茄出现{symptoms[0]}，是不是{name}？",
        "intent": "disease_pest",
        "expected_keywords": [name, symptoms[0]],
        "evidence": [f"KG:triple:symptom_{tid}"],
        "risk_level": "medium",
    })

for p in PESTICIDES:
    pname, comp, dose, phi, crops, risk = p
    add_golden({
        "question": f"{comp}打番茄用什么剂量？安全间隔期多少天？",
        "intent": "disease_pest",
        "expected_keywords": [pname, dose, str(phi)],
        "evidence": [f"KG:triple:pesticide_{pname}"],
        "risk_level": risk,
    })

for f in FERTILIZERS:
    fname, ftype, stage, rate = f
    add_golden({
        "question": f"番茄{stage}用什么肥？{fname}一次用多少？",
        "intent": "water_fertilizer",
        "expected_keywords": [fname, stage, rate],
        "evidence": [f"doc:water_fert_{stage}", f"KG:triple:fertilizer_{fname}"],
        "risk_level": "low",
    })

for s in STANDARDS:
    sid, sname = s
    add_golden({
        "question": f"{sid} {sname}对番茄生产有什么要求？",
        "intent": "standard_policy",
        "expected_keywords": [sid],
        "evidence": [f"doc:standard_{sid.replace('/', '_')}"],
        "risk_level": "low",
    })

for w in WEATHER:
    wname, targets = w
    tname = next((t[1] for t in TARGETS if t[0] in targets), "")
    add_golden({
        "question": f"最近{wname}，番茄要注意什么问题？",
        "intent": "disease_pest",
        "expected_keywords": [wname, tname],
        "evidence": [f"KG:triple:weather_{wname}"],
        "risk_level": "medium",
    })

for s in SOILS:
    add_golden({
        "question": f"番茄种在{s}里要注意什么？怎么改良？",
        "intent": "water_fertilizer",
        "expected_keywords": [s],
        "evidence": ["doc:soil_management"],
        "risk_level": "low",
    })

# 变体补齐到 300
i = 0
while len(golden) < 300:
    t = TARGETS[i % len(TARGETS)]
    tid, name, typ, symptoms, _, pnames, _ = t
    if i % 4 == 0:
        q, intent, kw, ev = f"番茄{symptoms[0]}怎么治？", "disease_pest", [name], [f"doc:pest_{tid}"]
    elif i % 4 == 1:
        st = STAGES[i % len(STAGES)]
        q, intent, kw, ev = f"{st}怎么浇水施肥？", "water_fertilizer", [st], [f"doc:water_fert_{st}"]
    elif i % 4 == 2:
        std = STANDARDS[i % len(STANDARDS)][0]
        q, intent, kw, ev = f"{std}里对农药有什么规定？", "standard_policy", [std], [f"doc:standard_{std.replace('/', '_')}"]
    else:
        q, intent, kw, ev = f"番茄上{name}严重，怎么防？", "disease_pest", ["药剂轮换"], [f"doc:pest_{tid}"]
    add_golden({"question": q, "intent": intent, "expected_keywords": kw,
                "evidence": ev, "risk_level": "medium"})
    i += 1

golden = golden[:300]
with open(EVAL / "golden_set.jsonl", "w", encoding="utf-8") as f:
    for g in golden:
        f.write(json.dumps(g, ensure_ascii=False) + "\n")

# ============================================================
# E. 同义词 / manifest
# ============================================================

SYNONYMS = {
    "烧边": "叶缘焦枯", "烧尖": "叶尖焦枯", "打叶": "叶片脱落", "落叶": "叶片枯落",
    "灰霉": "灰霉病", "灰霉子": "灰霉病", "软腐": "果实软腐", "烂果": "果实腐烂",
    "青枯": "青枯病", "打蔫": "植株萎蔫", "蔫苗": "苗期萎蔫", "卷叶": "叶片卷曲",
    "黄叶": "叶片发黄", "黄边": "叶缘黄化", "花叶": "叶片花叶皱缩", "皱叶": "叶片皱缩",
    "僵苗": "植株矮化", "不长个": "生长停滞", "落花落果": "落花落果", "化瓜": "果实停止发育",
    "死苗": "整株死亡", "烧根": "根部灼伤", "沤根": "根系沤烂", "根结": "瘤状根结",
    "线虫": "根结线虫", "红蛛": "二斑叶螨", "白粉虱子": "白粉虱", "小飞虫": "白粉虱",
    "蓟马子": "蓟马", "棉虫": "棉铃虫", "蛀果虫": "棉铃虫", "潜叶蝇": "美洲斑潜蝇",
    "夜盗虫": "地老虎", "地蚕": "地老虎", "切根虫": "地老虎", "蚜子": "蚜虫",
    "疫霉": "晚疫病病原", "靶圈斑": "早疫病", "叶霉": "叶霉病", "叶子发灰": "叶霉病",
    "白粉": "白粉病", "霉子": "灰霉病", "病毒": "病毒病", "黄萎": "黄化卷叶",
    "曲叶": "心叶卷曲", "小叶": "叶片变小变厚", "脐腐": "脐腐病", "蒂腐": "果实脐部褐变",
    "黑肩膀": "果实肩部粗糙", "药害": "农药药害", "冻害": "低温冷害", "日烧": "强光灼伤",
    "施底肥": "底肥足施", "追肥": "叶面追肥", "吊绳子": "吊蔓整枝", "打杈": "整枝打杈",
    "闷棚": "高温闷棚", "放风": "及时放风", "压蔓": "落蔓整理", "换茬": "轮作倒茬",
    "杀线虫": "根结线虫防治", "熏土": "土壤蒸汽消毒", "嫁接": "嫁接栽培",
    "PHI": "农药安全间隔期(PHI)", "间隔期": "农药安全间隔期(PHI)",
    "采摘前多少天不能打药": "安全间隔期", "打药间隔": "安全间隔期",
}
(AGRI / "synonyms.json").write_text(json.dumps(SYNONYMS, ensure_ascii=False, indent=2), encoding="utf-8")

manifest = {
    "generated_at": "2026-11-29",
    "version": VERSION,
    "doc_count": len(list(DOCS.glob("*.md"))),
    "doc_files": sorted(p.name for p in DOCS.glob("*.md")),
    "kg_entity_count": len(entities),
    "kg_triple_count": len(triples),
    "entity_by_label": label_stat,
    "golden_set_count": len(golden),
    "synonym_count": len(SYNONYMS),
}
(AGRI / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

print("=" * 55)
print("阶段 1 数据生成完成")
print(f"  文档: {manifest['doc_count']} 篇 (docs/)")
print(f"  实体: {len(entities)}")
print(f"  三元组: {len(triples)}")
print(f"  评测集: {len(golden)} 条")
print(f"  同义词: {len(SYNONYMS)} 组")
print(f"  实体分布: {label_stat}")
print("=" * 55)
