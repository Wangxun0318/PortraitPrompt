#!/usr/bin/env python3
"""XunSense 视觉提示词 V3.3。Python 3.8+，只用标准库。
运行 python3 portrait_prompt.py 启动本地服务并在浏览器中打开编辑器。
支持参数：--host 127.0.0.1 --port 8765 --no-browser
运行 python3 portrait_prompt.py --export portrait_prompt.html 可生成独立网页版。
下方每个选项的第一个值是中文菜单名，后面是英文内容或关联参数。
新增选项时建议追加在末尾，保持已保存方案的序号不变。
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
import tempfile
import os
from contextlib import contextmanager
import uuid
import webbrowser

# 每组包含分区名和一系列 (字段名, 中文名, 选项列表)。
GROUPS = [
    ("画面与构图", [
        ("type", "影像风格", [
            ("写实杂志人像", "a photorealistic editorial portrait"),
            ("生活纪实", "a candid documentary portrait with an unposed, observational feel"),
            ("电影剧照", "a cinematic portrait that feels like a single frame from a live-action film"),
            ("时装大片", "a high-fashion editorial photograph with precise styling"),
            ("旅行写真", "a natural travel portrait that captures a sense of place")]),
        ("ratio", "画幅比例", [
            ("跟随原模板", ""), ("9:16  ·  竖屏", "vertical 9:16"), ("3:4  ·  竖幅", "vertical 3:4"),
            ("4:5  ·  竖幅", "vertical 4:5"), ("1:1  ·  方形", "square 1:1"),
            ("3:2  ·  横幅", "horizontal 3:2"), ("16:9  ·  宽屏", "widescreen 16:9")]),
        ("crop", "景别", [
            ("膝上 · 牛仔镜头", "Knee-up cowboy shot", "The bottom edge crops her just above her knees.", "one-half"),
            ("腰部以上", "Waist-up medium shot", "The lower edge falls at her natural waist.", "two-thirds"),
            ("胸部以上", "Chest-up portrait", "Crop at mid-chest, keeping both shoulders in frame.", "three-quarters"),
            ("头肩特写", "Head-and-shoulders close-up", "Keep her chin and the tops of her shoulders in frame.", "four-fifths"),
            ("全身", "Full-length portrait", "Include her entire figure with space below her feet.", "three-quarters")]),
        ("size", "主体占画面高度", [
            ("随景别调整", ""), ("约 1/3", "one-third"), ("约 1/2", "one-half"),
            ("约 2/3", "two-thirds"), ("约 3/4", "three-quarters"), ("约 90%", "90%")]),
        ("pos", "主体位置", [("右侧三分线", "right", "left"), ("居中", "", ""), ("左侧三分线", "left", "right")]),
        ("level", "机位高度", [
            ("肩部平视", "shoulder-level view"), ("眼睛平视", "eye-level view"),
            ("略微俯拍", "slightly elevated camera angled gently downward"),
            ("略微仰拍", "slightly low camera angled gently upward")]),
        ("angle", "拍摄角度", [
            ("正面 0°", "0-degree front view", "facing forward", "facing the camera"),
            ("偏左 30°", "30-degree view from her left", "turned slightly toward the lens", "angled 30 degrees away from the camera"),
            ("偏右 45°", "45-degree view from her right", "turned partway toward the lens", "angled 45 degrees away from the camera"),
            ("侧面 90°", "side view", "in profile", "in profile")]),
        ("fg", "前景", [("跟随场景", ""), ("干净无遮挡", "keep the foreground clear"),
                      ("虚化绿叶", "a few out-of-focus leaves along the lower edge"),
                      ("柔焦光斑", "a soft out-of-focus glint near the edge of the frame")]),
    ]),
    ("人物与神态", [
        ("age", "年龄", [("20 多岁", "20s"), ("24 岁", "24-year-old"), ("28 岁", "28-year-old"),
                        ("30 多岁", "woman in her thirties"), ("40 多岁", "woman in her forties"),
                        ("50 多岁", "woman in her fifties")]),
        ("identity", "人物设定", [("东亚女性", "East Asian"), ("女性 · 不限定地区", ""),
                    ("东南亚女性", "Southeast Asian"), ("南亚女性", "South Asian"),
                    ("欧洲女性", "European"), ("非洲女性", "African"), ("拉美女性", "Latin American")]),
        ("face", "面部特征", [
            ("日系柔和", "young sweet natural Japanese face, soft features, clear gentle eyes"),
            ("窄鹅蛋脸 · 淡雀斑", "a narrow oval face, high cheekbones, gently upturned eyes and faint freckles across the bridge of her nose"),
            ("圆脸 · 杏眼", "a softly rounded face, almond-shaped eyes and full cheeks"),
            ("清晰轮廓 · 直眉", "defined cheekbones, straight brows and a clean jawline"),
            ("参考图 · 保留五官", "the same facial identity as the supplied reference image, preserving facial proportions and distinctive details")]),
        ("mood", "人物气质", [
            ("清新自然", "airy fresh summer beauty"), ("柔和亲切", "a warm approachable presence"),
            ("清冷疏离", "quiet, understated elegance"), ("自信从容", "a poised, self-assured presence"),
            ("安静内敛", "a quiet introspective air")]),
        ("makeup", "妆容与肤质", [
            ("自然淡妆", "natural minimal makeup with light skin texture"),
            ("素颜", "bare skin with subtle pores and fine vellus hair visible in the light"),
            ("低饱和玫瑰妆", "muted rose lips and a trace of blush on the apples of her cheeks, natural skin texture"),
            ("哑光裸妆", "soft matte makeup with neutral lips and visible skin texture")]),
        ("hair", "发型", [
            ("长发 · 柔和层次", "Long soft layered"), ("中分长直发", "Long straight center-parted"),
            ("锁骨微卷", "Softly waved collarbone-length"), ("齐下巴短发", "Chin-length bobbed"),
            ("低马尾", "Neatly tied-back", " in a low ponytail"), ("低发髻", "Loosely pinned", " in a low bun")]),
        ("color", "发色", [("深棕", "dark brown"), ("自然黑", "black"), ("栗棕", "chestnut"),
                          ("浅棕", "light brown"), ("亚麻金", "flaxen blonde"), ("银灰", "silver-gray")]),
        ("wind", "发丝状态", [("跟随场景", ""), ("自然静止", "fine wisps resting against her cheeks"),
                          ("微风轻拂", "a few fine strands stirred by a light breeze"),
                          ("风吹向一侧", "loose strands swept to one side, leaving her eyes clear")]),
        ("expression", "表情", [
            ("闭嘴浅笑", "Relaxed eyes and a gentle closed-mouth smile with slightly raised cheeks"),
            ("平静放松", "Relaxed eyelids, soft brows and lips gently at rest"),
            ("会心一笑", "The corners of her mouth just beginning to lift, a faint crease at the outer corners of her eyes"),
            ("认出熟人的惊喜", "A brief look of recognition, eyebrows lifted slightly and lips parting into a spontaneous smile"),
            ("开怀大笑", "An open, genuine laugh, cheeks lifted and eyes gently narrowed"),
            ("若有所思", "A thoughtful expression, lips pressed lightly together and brows almost imperceptibly drawn in")]),
        ("gaze", "视线", [("直视镜头", "looking at the camera"), ("看向画外左侧", "focused on a point just off frame to the left"),
                       ("看向画外右侧", "focused on a point just off frame to the right"),
                       ("低头垂眸", "lowered toward the ground"), ("望向远处", "focused on the distance")]),
        ("tilt", "头部倾斜", [("本人左倾 10°", "head tilted 10 degrees to her left"),
                           ("保持端正", "head held upright"), ("本人右倾 10°", "head tilted 10 degrees to her right"),
                           ("下巴微收", "chin tucked slightly")]),
    ]),
    ("服装与姿势", [
        ("hat", "帽子", [
            ("宽檐草帽", "a wide-brim woven natural straw sun hat with a thin cream cotton ribbon, sitting lightly on her head without covering her eyes", "straw hat", "brim"),
            ("不戴帽子", "", "", ""),
            ("浅色渔夫帽", "a pale cotton bucket hat with a softly turned brim above her eyes", "bucket hat", "brim"),
            ("棒球帽", "a plain navy cotton baseball cap with its visor above her eyes", "baseball cap", "visor"),
            ("羊毛贝雷帽", "a soft charcoal wool beret worn at a slight angle", "beret", "edge")]),
        ("outfit", "服装", [
            ("米白亚麻无袖裙", "an off-white sleeveless linen midi sundress, square neckline, fitted bodice with subtle natural fabric creases", "softly gathered airy A-line skirt"),
            ("浅蓝衬衫与牛仔裤", "a pale blue cotton shirt with an open collar and rolled cuffs", "straight-leg indigo jeans"),
            ("奶油色针织衫与长裙", "a cream knit top with a soft round neckline", "a flowing pleated skirt"),
            ("白 T 恤与阔腿裤", "a plain white cotton T-shirt with a ribbed neckline", "sand-colored wide-leg trousers"),
            ("深色西装", "a tailored charcoal blazer over a crisp white shirt", "matching high-waisted trousers"),
            ("碎花连衣裙", "a vintage floral dress with fine gathers at the neckline", "a softly flared midi skirt"),
            ("卡其风衣", "a light khaki trench coat over a fine ivory knit", "dark straight-leg trousers")]),
        ("hand", "手部动作", [
            ("扶帽 · 无帽时拨发", "auto"), ("右手拨发", "her right hand gently tucking a strand of hair behind her ear"),
            ("双臂自然下垂", "both arms resting naturally at her sides"),
            ("双手轻握", "her hands loosely clasped at waist level"),
            ("手持咖啡杯", "both hands wrapped loosely around a small ceramic coffee cup at chest level"),
            ("轻触脸颊", "the fingertips of her right hand resting lightly against her cheek")]),
        ("pose", "身体姿势", [
            ("放松站立 · 重心偏移", "stands in a relaxed posture", "weight shifted onto one hip"),
            ("自然站直", "stands comfortably", "shoulders relaxed and weight evenly balanced"),
            ("缓步行走", "takes a slow step", "one foot just ahead of the other"),
            ("坐姿 · 微微前倾", "sits on a simple seat", "leaning forward slightly with relaxed shoulders")]),
    ]),
    ("场景与光线", [
        # 场景、留白方向、姿势地点、虚化前景、默认光线、默认色调
        ("scene", "拍摄地点", [
            ("日本夏日海岸", "a quiet Japanese summer coastal beach, pale fine sand with dry seagrass tufts in the foreground, low weathered concrete seawall and wooden railing in the mid-distance, calm sparkling turquoise ocean water, light white sea foam along the shoreline, clear pale blue summer sky with faint wispy clouds", "the ocean horizon", "near the water's edge", "subtle blurred sea grass foreground occlusion near the bottom-left edge", 0, 0),
            ("咖啡馆窗边", "a quiet neighborhood café with tall windows, oak tables, ivory walls and soft reflections in the glass", "the café window", "beside a tall café window", "a soft blur of the tabletop along the lower edge", 1, 1),
            ("东京街头", "a quiet Tokyo side street lined with small storefronts, bicycles and a receding row of trees", "the receding street", "beside a storefront", "subtle foreground blur from a nearby bicycle", 2, 2),
            ("花田草地", "a meadow of pale wildflowers and tall grasses, with distant tree-lined hills and an open sky", "the distant hills", "among the wildflowers", "softly blurred flowers near the lower edge", 3, 1),
            ("纯色摄影棚", "a minimal photography studio with a seamless warm gray backdrop and a matte floor", "the seamless backdrop", "in front of the backdrop", "a clear unobstructed foreground", 4, 3),
            ("林间小径", "a leafy woodland path, slender tree trunks and a carpet of green moss receding into the distance", "the woodland path", "on the path", "a few soft out-of-focus leaves near the bottom edge", 2, 2),
            ("城市天台", "a city rooftop with a low parapet, layered apartment blocks and a distant skyline", "the skyline", "on the rooftop terrace", "a clean foreground", 3, 2)]),
        ("light", "光线", [
            ("跟随场景", ""), ("暖色侧逆光", "Warm low sunlight from behind and to one side traces the edges of her silhouette. Soft reflected light keeps her face clear."),
            ("柔和侧光", "Soft directional light from camera left, smooth shadow transitions across her cheeks and a small catchlight in each eye."),
            ("阴天漫射光", "Soft, diffuse overcast daylight with open shadows, gentle skin highlights and low contrast."),
            ("正面柔光", "A large diffused light just above the lens, smooth skin highlights and a faint shadow beneath the chin."),
            ("蓝调时刻", "Cool ambient light just after sunset with a subtle warm fill across her face and a delicate rim on her hair.")]),
    ]),
    ("镜头与色彩", [
        ("lens", "镜头焦距", [
            ("85 mm · 人像", "85mm short telephoto portrait lens"), ("35 mm · 环境", "35mm environmental portrait lens"),
            ("50 mm · 标准", "50mm normal lens"), ("105 mm · 特写", "105mm portrait lens"),
            ("135 mm · 长焦", "135mm telephoto lens")]),
        ("aperture", "光圈与景深", [
            ("f/2.0 · 浅景深", "f/2.0-style large-aperture depth", "smooth subject-background separation"),
            ("f/1.4 · 柔化背景", "f/1.4 shallow depth of field with the nearer eye in sharp focus", "creamy background blur"),
            ("f/2.8 · 柔和层次", "f/2.8 depth of field", "gentle separation from the surroundings"),
            ("f/4 · 环境可辨", "f/4 moderate depth of field", "recognizable background details"),
            ("f/8 · 深景深", "f/8 deep focus", "clear environmental detail")]),
        ("grade", "色彩风格", [
            ("跟随场景", ""), ("日系高调", "High-key Japanese editorial colors, pale blues and creamy warm highlights, restrained saturation"),
            ("暖调胶片", "Warm analog tones, soft amber highlights and muted greens"),
            ("冷调电影", "Cool cinematic shadows, natural skin tones and subdued saturation"),
            ("中性写实", "True-to-life color with balanced whites and realistic skin tones"),
            ("黑白银盐", "Monochrome silver-gelatin tonality with rich midtones and delicate highlight detail")]),
        ("texture", "成像质感", [("35 mm 胶片清透", "clean 35mm film-like clarity"),
                             ("细微颗粒", "fine organic film grain"), ("数码高清", "clean digital detail without oversharpening"),
                             ("柔焦光晕", "delicate highlight bloom with crisp eyelashes")]),
    ]),
]
PRESETS = {}

# V2. 保留 V1 词条顺序。普通词条用「中文=英文」分隔，复杂选项使用竖线。
OPTIONS = {k: data for _, rows in GROUPS for k, _, data in rows}
TAGS = ["海岸与岛屿", "咖啡与餐饮", "城市街巷", "花园与农场", "摄影棚", "山林与荒野", "城市地标"]


def pairs(raw):
    return [tuple(line.strip().split("=")) for line in raw.strip().split(";") if line.strip()]


def add(key, raw):
    OPTIONS[key].extend(pairs(raw))


def feature(group, key, label, raw):
    rows = [("不指定", "")] + pairs(raw)
    OPTIONS[key] = rows
    GROUPS[group][1].append((key, label, rows))


def scenes(tag, mode, raw):
    """按空间分配环境光、默认色彩和风。可手动覆盖。"""
    for row in raw.strip().splitlines():
        title, setting, anchor = row.split("|")
        TAGS.append(tag)
        OPTIONS["scene"].append((title, setting, anchor, "near " + anchor,
                                 "subtle depth in the near foreground", mode,
                                 {5: 3, 6: 1, 7: 2, 8: 2, 9: 3, 10: 2, 11: 1}[mode]))


scenes("海岸与岛屿", 5, """
镰仓海边道口|a coastal railway crossing in Kamakura with striped signal posts|the blue strip of sea beyond the tracks
冲绳珊瑚浅滩|a white coral beach in Okinawa with transparent shallows|the reef line
白色灯塔|a windswept headland above breaking waves|the white lighthouse
黑沙火山海岸|a volcanic beach with glossy black sand|the basalt columns
落潮礁石|a tidal shelf dotted with pools of still water|the exposed reef
粉色贝壳滩|a pale pink shell beach fringed with sea oats|the curved waterline
悬崖步道|a timber walkway skirting high chalk cliffs|the wooden guardrail
渔村码头|a fishing harbor with coiled ropes and stacked crates|the moored boats
帆船游艇港|a marina with a dense rhythm of white masts|the floating dock
海滨公路|a winding coastal highway seen from a scenic pullout|the low stone barrier
地中海白屋|a hillside village of whitewashed houses with cobalt shutters|the sea-facing terrace
椰林海滩|a tropical bay with hammocks and traces of footprints|the leaning palms
海上栈桥|a long salt-weathered pier with rusted cleats|the end of the pier
海蚀洞|a vaulted sea cave streaked with mineral deposits|the bright opening onto the water
沙丘海岸|a chain of pale dunes held by low wooden fences|the marram grass
海盐晒场|a patchwork of coastal salt pans with white crusted edges|the narrow dividing banks
海边泳池|a tiled oceanfront swimming pool reflecting the sky|the chrome pool ladder
海崖公车站|a solitary bus stop high above the surf|the faded blue shelter
""")
scenes("湖泊与河流", 5, """
雪山镜湖|a glassy alpine lake reflecting a serrated white ridge|the pebbled shoreline
荷塘木桥|a lotus pond with broad floating leaves and pale pink blooms|the zigzag footbridge
芦苇湖畔|a shallow lake edged with feathery reed plumes|the reeds
石滩溪流|a mountain stream running over smooth gray rocks|the mossy bank
森林瀑布|a waterfall breaking into fine mist in a forest ravine|the fern-covered ledge
河湾石阶|a quiet bend in a river lined with old houses|the worn landing steps
湖边船屋|a weathered boathouse on stilts with a canoe tied outside|the jetty
运河桥头|a narrow canal lined with brick warehouses|the arched footbridge
水上集市|a floating market with baskets of fruit in narrow boats|the landing stage
竹筏漓江|a broad river winding between limestone peaks|the bamboo rafts
冰川蓝湖|a glacial lagoon dotted with blue ice floes|the gravel bank
红树林湿地|a tidal wetland threaded with mangrove roots|the raised path
湖畔露营|a lakeside campground with a canvas tent and folding chairs|the tent entrance
梯级钙化池|a staircase of turquoise pools edged in white travertine|the viewing deck
""")
scenes("山林与荒野", 5, """
竹林小径|a path between tall bamboo stalks with a woven fence|the curve of the path
杉木森林|a cedar grove with straight trunks and rust-colored needles|the forest trail
白桦林|a stand of silver birches with peeling bark|the white trunks
热带雨林|a dense rainforest with hanging vines and giant ferns|the lichen-covered roots
红枫山道|a mountain lane scattered with crimson maple leaves|the stone steps
银杏大道|a broad avenue carpeted in golden ginkgo leaves|the first row of trees
苔藓森林|an ancient woodland with a thick carpet of moss|the twisted roots
溪谷吊桥|a rope bridge crossing a wooded gorge|the braided handrail
雪松营地|a forest clearing with a small log cabin|the stacked firewood
阿尔卑斯山坡|a high alpine pasture beneath jagged peaks|the split-rail fence
雪山垭口|a high mountain pass with windblown snow|the exposed rock face
云海山巅|a summit above a sea of low clouds|the summit marker
火山岩原|an open lava field scored with deep fissures|the rough lava ridge
赤色峡谷|a sandstone canyon with sculpted red walls|the canyon bend
丹霞地貌|a vista of striped ochre and rust ridges|the viewing platform
草原牧场|a rolling grassland dotted with distant grazing horses|the paddock gate
沙漠驼峰|a desert of rippled dunes and knife-edge crests|the dune crest
盐湖天空之镜|a vast salt flat under a thin mirror of water|the reflected horizon
沙漠绿洲|an oasis surrounded by ochre dunes|the date palms
戈壁公路|a long straight road across a stony desert|the roadside marker
海拔高原|a wide plateau dotted with low shrubs|the worn trail
冰雪松林|a snow-laden pine forest with a single trail of footprints|the low pine boughs
冻湖冰裂|a frozen lake patterned with white fractures|the snow-covered shore
荒原风车|a bare moor crossed by a row of wind turbines|the gravel track
石灰岩溶洞|a limestone cavern with fluted rock formations|the mouth of the cave
""")
scenes("花园与农场", 5, """
薰衣草田|a lavender farm with long purple rows receding uphill|the flower rows
向日葵花海|a sunflower field with broad green leaves|the tall yellow blooms
油菜花田|a patchwork of golden rapeseed fields|the narrow footpath
郁金香花圃|a garden of tulips planted in bands of color|the red tulip beds
粉黛乱子草|a hillside covered in fine pink muhly grass|the feathery seed heads
白色雏菊|a meadow of white daisies speckled with gold|the low field gate
樱花河堤|a river embankment beneath a tunnel of cherry blossoms|the overhanging blooms
桃花果园|a peach orchard in pale pink bloom|the low branches
蓝紫绣球花|a garden staircase beneath blue hydrangea bushes|the stone handrail
蔷薇花墙|a walled rose garden with climbing pink roses|the ivy-covered arch
紫藤长廊|a pergola hung with cascading wisteria|the wooden posts
红梅小院|a courtyard with twisted branches of red plum blossoms|the moon gate
芒草山坡|a hillside swept with silvery pampas plumes|the line of grass
梯田稻浪|a terraced rice valley with golden paddies|the earthen path
青绿茶园|a hillside tea plantation planted in curved rows|the tea bushes
葡萄庄园|a vineyard with hanging clusters of dark grapes|the vine trellis
柠檬园|a citrus orchard with glossy leaves and ripe lemons|the orchard gate
麦田|a wheat field with a faint tractor track|the golden seed heads
苹果农场|an apple orchard with wooden harvest crates|the fruit-laden trees
牧场谷仓|a working farm with a red timber barn|the stable doors
南瓜农场|a pumpkin field with straw bales|the orange gourds
仙人掌园|a dry botanical garden with towering columnar cacti|the gravel walkway
法式花园|a formal parterre of clipped hedges and white gravel|the marble fountain
日式枯山水|a Zen garden of raked gravel and weathered stones|the wooden veranda
""")
scenes("城市街巷", 5, """
上海梧桐路|a tree-lined Shanghai lane with old villas and iron balconies|the plane trees
石库门里弄|a Shanghai lilong with red brick walls and laundry lines|the carved stone entrance
北京胡同|a narrow Beijing hutong lined with gray brick walls|the red wooden gate
重庆阶梯巷|a steep alley in Chongqing with stacked apartment blocks|the concrete stairs
香港叮叮车街道|a Hong Kong street with overhead cables and double-decker trams|the tram stop
九龙旧街|a narrow Kowloon street crowded with projecting shop signs|the tiled storefronts
广州骑楼|a Guangzhou shopping street with arcaded façades|the shaded colonnade
台北巷口|a Taipei neighborhood with parked scooters and tiled façades|the corner breakfast stall
首尔坡道|a hillside residential street in Seoul with pastel walls|the low brick wall
京都石板路|a Kyoto lane paved in stone and lined with wooden townhouses|the indigo noren curtain
大阪商店街|a covered shopping arcade in Osaka with hanging banners|the shop windows
巴黎街角|a Paris street corner with zinc roofs and iron balconies|the striped awning
伦敦红砖街|a London terrace of brick houses with colorful doors|the wrought-iron fence
纽约街口|a New York intersection framed by fire escapes and taxis|the crosswalk
旧金山斜坡|a steep San Francisco street lined with painted houses|the cable car stop
里斯本彩砖街|a cobbled Lisbon lane with patterned ceramic tiles|the yellow tram
罗马石巷|a narrow Roman lane with faded ochre plaster|the small fountain
威尼斯运河巷|a Venetian canal with weathered palazzi and gondolas|the stone quay
摩洛哥蓝城|a bluewashed hill town with potted geraniums|the blue stairway
哈瓦那老街|a Havana street lined with faded pastel façades|the vintage cars
伊斯坦布尔街市|a sloping market street with rugs and metal lamps|the spice stalls
新加坡彩色店屋|a row of pastel shophouses with shuttered windows|the tiled arcade
曼谷路边摊|a busy Bangkok side street with steaming food carts|the striped parasols
墨尔本涂鸦巷|a laneway layered with vivid abstract murals|the painted roller door
雨后斑马线|a rain-polished intersection with reflected traffic lights|the striped crossing
周末跳蚤市场|an outdoor flea market with racks of vintage clothes|the crowded tables
露天花市|a flower market with buckets overflowing with fresh stems|the canvas awnings
洗衣店门口|a neighborhood laundromat seen through plate glass|the chrome doorframe
废旧工业街区|a former factory district of stained brick and steel shutters|the loading dock
彩色集装箱街区|a pedestrian plaza made from stacked shipping containers|the steel stairway
""")
scenes("城市地标", 5, """
跨江大桥|a suspension bridge above a wide river|the fan of steel cables
摩天楼天桥|an elevated walkway weaving between glass towers|the transparent railing
滨江步道|a riverside promenade opposite a dense skyline|the curved balustrade
观景摩天轮|a waterfront fairground with a giant Ferris wheel|the wheel supports
旋转木马|a vintage carousel decorated with painted horses|the gilded canopy
旧式钟楼|a civic square with a tall clock tower|the stone arcade
清水混凝土广场|a minimalist concrete plaza with geometric recesses|the sculptural staircase
雕塑公园|an open lawn with monumental steel sculptures|the curved metal forms
废弃游乐园|an overgrown amusement park with faded rides|the empty ticket booth
露天音乐节|a festival field dotted with colorful pennants|the distant stage
棒球场看台|a baseball stadium with rows of empty blue seats|the dugout rail
红土网球场|a clay tennis court with white boundary lines|the woven net
校园操场|an outdoor sports field with a red running track|the white lane markings
街头篮球场|an asphalt basketball court enclosed by chain-link fencing|the backboard
滑板公园|a concrete skatepark with sweeping bowl shapes|the painted ramps
屋顶花园|an urban rooftop garden filled with tall planters|the skyline
露天停车楼|the top deck of a parking garage with painted arrows|the low parapet
废弃飞机场|a disused airfield dotted with vintage aircraft|the hangar doors
""")
scenes("古建与东方园林", 5, """
江南水乡|a canal town with white walls and dark tiled roofs|the humpback bridge
苏州月洞门|a classical garden with ornamental rocks and bamboo|the circular moon gate
徽派天井|a traditional Huizhou courtyard with carved wooden screens|the rainwater basin
故宫红墙|a palace walkway bordered by vermilion walls|the golden roof tiles
紫禁城雪阶|a snow-covered palace courtyard with red columns|the carved marble steps
长城烽火台|an old mountain fortification crossing distant ridges|the watchtower
唐风长廊|a timber corridor with vermilion beams and painted brackets|the columned walkway
飞檐古塔|an ancient temple courtyard with a multi-tiered pagoda|the stone lanterns
古镇茶马道|an old trading route paved with uneven stone|the timber shopfronts
客家土楼|the circular courtyard of an earthen communal house|the wooden galleries
西北夯土古城|a desert settlement of wind-worn earthen walls|the arched gateway
岭南祠堂|a southern Chinese ancestral hall with ceramic roof ornaments|the carved screen
江湖客栈外|a roadside inn with fluttering cloth banners|the stable fence
山中道观|a secluded mountain sanctuary among old pines|the weathered temple gate
寺院石灯笼|a temple approach lined with moss-covered stone lanterns|the wooden gate
千本鸟居|a path winding through rows of vermilion torii gates|the receding gates
韩屋庭院|a traditional Korean courtyard with sweeping tiled roofs|the wooden porch
水榭荷廊|a covered garden walkway overlooking a lotus pond|the carved balustrade
""")
scenes("居家与日常", 6, """
晨光卧室|a bedroom with rumpled cotton sheets and pale oak floors|the linen curtains
飘窗阅读角|a window nook with soft cushions and stacked books|the broad windowsill
开放厨房|a kitchen with glazed tiles and copper pans|the marble island
老公寓餐厅|a dining room with vintage wallpaper and a checkered tablecloth|the breakfast table
侘寂客厅|a quiet room with limewashed walls and low wooden furniture|the ceramic vase
北欧壁炉|a Scandinavian lounge with pale timber beams|the stone fireplace
复古沙发|a sitting room with velvet upholstery and brass lamps|the emerald sofa
日式和室|a tatami room with translucent paper screens|the sliding doors
茶室|a tea room with a stoneware kettle and woven mats|the low tea table
阳光玻璃房|a sunroom filled with potted citrus trees|the glass wall
阁楼|a converted attic with exposed rafters|the dormer window
公寓阳台|an apartment balcony with a small herb garden|the folding table
洗衣房|a utility room with wicker baskets and folded linen|the drying rack
衣帽间|a dressing room with neatly arranged garments|the full-length mirror
梳妆台|a powder room with perfume bottles and a round mirror|the vanity
木屋窗前|a log cabin with wool blankets and wooden shutters|the frost-edged window
温室花房|a glass conservatory filled with lush foliage|the iron framework
旧宅楼梯|an old townhouse with patterned floor tiles|the polished banister
""")
scenes("咖啡与餐饮", 6, """
复古咖啡吧台|a vintage coffee bar with a brass espresso machine|the walnut counter
街边咖啡露台|a pavement café with rattan chairs|the striped awning
日式喫茶店|a nostalgic kissaten with dark wood and amber glass|the red vinyl booths
极简咖啡馆|a minimalist café with pale concrete and brushed metal|the curved counter
海景咖啡馆|a seaside café with a panoramic view of the bay|the floor-to-ceiling windows
烘焙面包店|a bakery with baskets of crusty bread|the flour-dusted worktop
法式甜品店|a pastel pâtisserie with rows of delicate pastries|the glass display case
美式餐车店|a retro diner with a checkerboard floor|the chrome stools
拉面店|a small ramen shop with steaming stock pots|the wooden counter
港式茶餐厅|a Hong Kong diner with patterned tile walls|the green booth seats
火锅店|a bustling hotpot restaurant with wisps of steam|the copper pots
寿司吧|a compact sushi bar with simple ceramics|the cypress counter
冰淇淋铺|a gelato shop with a tiled counter|the colorful ice cream tubs
酒店早餐厅|a hotel breakfast room with neatly arranged white china|the garden windows
""")
scenes("文艺与商业空间", 6, """
独立书店|a narrow independent bookshop with overflowing shelves|the display of new books
旧书摊|a secondhand book stall with towers of worn paperbacks|the book cart
图书馆|a grand reading room with green lamps and long oak desks|the tall bookshelves
唱片店|a record shop lined with album covers|the vinyl bins
画家工作室|a painter's studio with splattered floorboards|the unfinished canvases
陶艺工坊|a pottery workshop lined with unglazed bowls|the potter's wheel
花艺工作室|a florist's workshop with loose stems and paper wraps|the flower buckets
时装工作室|a fashion atelier scattered with paper patterns|the dress forms
钢琴房|a music room with acoustic panels|the grand piano
舞蹈排练厅|a rehearsal studio with a sprung wood floor|the ballet barre
美术馆白厅|a white gallery with widely spaced abstract canvases|the gallery opening
雕塑馆|a museum hall filled with marble figures|the stone plinths
自然史博物馆|a museum with fossil displays and vaulted ceilings|the suspended skeleton
大教堂|a vaulted cathedral with stained glass|the slender columns
老剧院|an ornate theater with tiers of velvet seats|the gilded proscenium
电影院大厅|an old cinema foyer with framed posters|the ticket counter
商场中庭|a contemporary shopping atrium with sweeping escalators|the glass balustrade
服装店|a boutique with neatly spaced monochrome clothes|the garment rail
古董店|an antique shop crowded with clocks and gilded frames|the mirrored cabinet
酒店大堂|a hotel lobby with brass details and marble floors|the reception desk
共享办公室|an open coworking loft with desks and hanging plants|the steel windows
高层会议室|a boardroom with a long dark table|the skyline beyond the windows
大学教室|a university lecture hall with tiered benches|the chalkboard
科学实验室|a clean research room with optical instruments|the workbench
工业厂房|a disused factory hall with sawtooth skylights|the iron columns
拳击馆|a boxing gym with scuffed leather bags|the ring ropes
室内泳池|an indoor pool with lanes of blue tiles|the starting blocks
攀岩馆|a climbing gym with colorful holds|the angled wall
瑜伽室|a light-filled yoga studio with cork mats|the bamboo screen
""")
scenes("交通与旅途", 9, """
地铁站台|an underground platform with glossy wall tiles|the platform doors
地铁车厢|a subway carriage with rows of hanging straps|the sliding doors
高铁车窗|a modern high-speed train with blue upholstery|the landscape beyond the window
绿皮火车|a vintage railway carriage with green seat backs|the metal luggage racks
卧铺列车|a sleeper compartment with folded bedding|the narrow corridor
复古电车内|a wooden tram interior with brass poles|the arched windows
公交车后排|a city bus with patterned seats|the rear window
夜班出租车|the back seat of a taxi with reflections on the glass|the side window
飞机客舱|an aircraft cabin with curved white panels|the oval windows
机场航站楼|a departure hall beneath a soaring glass roof|the boarding gates
行李转盘|an airport arrivals hall with polished floors|the baggage carousel
车站候车厅|an old railway concourse with an iron roof|the station clock
邮轮甲板走廊|a covered ship promenade with brass fittings|the portholes
地下停车场|a concrete car park with numbered pillars|the yellow floor markings
玻璃电梯|a panoramic elevator with steel doors|the glass panels
行人隧道|a tiled pedestrian underpass with a strong vanishing point|the exit stairs
""")
scenes("夜景与霓虹", 7, """
雨夜霓虹街|a neon street with puddles reflecting pink and blue signs|the wet pavement
便利店之夜|an all-night convenience store with luminous shelves|the glass entrance
深夜加油站|a deserted filling station under fluorescent strips|the fuel pumps
自动贩卖机|a quiet alley with glowing vending machines|the illuminated buttons
夜市灯笼|a narrow night market hung with red lanterns|the steaming stalls
烟花祭典|a riverside festival with fireworks spreading overhead|the glowing paper lanterns
夜樱|a garden with illuminated cherry blossoms against a dark sky|the lantern-lit branches
夜景天台|a rooftop overlooking a grid of glowing windows|the parapet
隧道车轨|an urban overpass above flowing ribbons of headlights|the metal railing
爵士酒吧|a small jazz club with instruments silhouetted against amber lamps|the stage
复古霓虹舞厅|a dance hall with a mirrored disco ball|the lighted floor
电玩城|an arcade filled with glowing game cabinets|the rows of colorful controls
暗房红光|a photography darkroom under a red safelight|the hanging prints
演唱会后台|a backstage corridor lined with touring cases|the stage curtains
天文台星空|an observatory beneath a dense field of stars|the telescope dome
极光营地|a remote snow camp beneath ribbons of aurora|the illuminated tent
海边篝火|a moonlit shore with sparks rising over the sand|the low campfire
露天电影院|a drive-in cinema with parked cars and a luminous screen|the projector beam
元宵灯会|a festival garden filled with glowing silk lanterns|the floating lotus lights
圣诞橱窗|a winter shop window with warm fairy lights|the decorated fir trees
""")
scenes("摄影棚", 9, """
纯白无影棚|a seamless white cyclorama with a matte floor|the curved backdrop
黑色丝绒棚|a black velvet studio with deep folds|the dark drapery
砂岩米色棚|a warm neutral studio with hand-troweled plaster|the textured wall
雾灰渐变棚|a studio with a gradient from charcoal to dove gray|the soft tonal transition
浅粉背景纸|a candy-pink paper sweep with a matching floor|the pastel backdrop
克莱因蓝棚|a studio painted in intense ultramarine|the saturated blue wall
朱红背景棚|a studio with a vermilion backdrop|the red paper sweep
薄荷绿布景|a mint green set with low modular blocks|the geometric shapes
复古肖像布|a portrait studio with a hand-painted muslin backdrop|the mottled canvas
镜面布景|a mirrored set with alternating silver panels|the repeated reflections
水波投影棚|a projection studio with moving patterns of reflected water|the rippling wall
百叶窗光影棚|a minimal set crossed by horizontal bands of light|the slatted blinds
彩色亚克力棚|a studio filled with translucent acrylic sheets|the overlapping panels
水面倒影棚|a reflective shallow pool set with a dark backdrop|the mirrored surface
烟雾舞台|a black stage with suspended haze|the narrow light beams
白色拱门|a sculptural white set with repeating plaster arches|the arched opening
""")
scenes("科幻与幻想", 8, """
赛博朋克街市|a cyberpunk bazaar of holographic signs and tangled cables|the glowing stalls
太空站观景舱|an orbital observation deck with Earth in view|the panoramic viewport
星舰驾驶舱|a starship bridge ringed with translucent displays|the navigation console
生物实验舱|a futuristic laboratory with luminous specimen tanks|the glass cylinders
全息图书馆|a digital archive with floating shelves of light|the translucent stacks
机器人车间|a robotics workshop with suspended mechanical arms|the assembly station
蒸汽朋克机房|a brass engine room dense with copper pipes|the huge turning gears
海底玻璃隧道|a glass tunnel beneath a coral reef|the silhouettes of rays overhead
水晶宫|a vaulted hall built of faceted crystals|the luminous pillars
魔法学院|a fantastical library of floating books and spiral stairs|the hovering candles
古堡宴厅|a great hall with stone arches and long tapestries|the carved throne
地下遗迹|an ancient subterranean ruin with carved stone reliefs|the broken arch
梦境镜廊|an endless hallway of tilted mirrors|the fractured reflections
漂浮花房|a suspended greenhouse above the clouds|the hanging orchids
""")
scenes("异世界荒野", 10, """
月球基地|a lunar outpost with tracks across gray dust|the pressurized habitat
火星峡谷|a Martian valley of red dust and monumental cliffs|the distant rover
外星双月|an alien plain beneath twin moons|the jagged rock spires
浮空群岛|an archipelago of levitating islands with falling streams|the suspended stone bridge
云端仙宫|a palace of jade roofs rising above the clouds|the white marble balustrade
仙侠剑冢|a misty mountain field of weathered swords|the inscribed monolith
发光蘑菇林|a bioluminescent forest of towering mushrooms|the translucent caps
精灵树屋|an ancient grove with lanterns and rope bridges|the spiral staircase
废土城市|an abandoned city reclaimed by wild vines|the crumbling towers
沙海沉船|a desert with the skeleton of a stranded ship|the tilted hull
机械花园|a garden of brass petals and slow clockwork|the copper vines
冰晶王国|a frozen citadel of blue spires|the translucent bridge
天空之门|a vast salt plain with a solitary freestanding doorway|the open portal
巨型行星海岸|a violet ocean beneath a ringed planet|the black rock formations
""")
add("type", """街头抓拍=a spontaneous street photograph with lifelike gestures;
商业广告=a polished commercial portrait with carefully separated shapes;
人物专访=an environmental portrait for a magazine interview;
美妆大片=a beauty editorial with an emphasis on makeup detail;
珠宝广告=a fine jewelry campaign portrait;
运动品牌=a dynamic sports campaign portrait;
音乐专辑=an expressive album cover portrait without typography;
时尚画册=a fashion lookbook photograph with accurate fabric texture;
前卫时装=an avant-garde couture portrait;
时尚封面=a cover photograph with room for a masthead and no lettering;
纪实旅行=a travel documentary photograph with a strong local context;
家庭相册=a spontaneous family album snapshot;
拍立得=an instant camera photograph;
一次性相机=a disposable camera snapshot;
手机随拍=a casual smartphone portrait;
棚拍证件肖像=a formal studio identification portrait;
演员试镜=a natural actor casting portrait;
复古港风=a nostalgic Hong Kong film portrait;
法式复古=a vintage French editorial photograph;
日系杂志=a light Japanese lifestyle magazine portrait;
韩系写真=a clean Korean studio portrait;
民国旧照=a period portrait inspired by Republican-era China;
新中式时装=a contemporary Chinese fashion portrait;
古风写意=a lyrical period costume portrait;
黑色电影=a noir film still with expressive shadows;
复古西部=a Western film still;
公路电影=a road movie still;
科幻电影=a science fiction film still;
超现实摄影=a surreal fine-art photograph;
概念人像=a conceptual studio portrait;
舞台剧照=a theatrical production photograph;
双重曝光=a double-exposure portrait blending the figure with her surroundings;
复古银版=a daguerreotype-inspired portrait;
人文黑白=a monochrome documentary portrait;
时尚运动抓拍=a fashion photograph frozen in mid-motion""")
ART_START = len(OPTIONS["type"])
add("type", """透明水彩=a transparent watercolor portrait with soft-edged washes;
厚涂油画=an impasto oil portrait with visible palette knife marks;
古典油画=a classical oil portrait in thin luminous glazes;
水粉画=a gouache portrait in opaque blocks of paint;
国风水墨=an ink-wash portrait with expressive brushwork and reserved paper;
工笔画=a gongbi portrait with fine contour lines and layered mineral pigments;
浮世绘=a ukiyo-e woodblock portrait with flat color planes;
木刻版画=a woodcut portrait with bold carved marks;
石版画=a lithographic portrait with granular shading;
铅笔素描=a graphite portrait with delicate crosshatching;
炭笔速写=a charcoal portrait with broad tonal masses;
钢笔线稿=a pen-and-ink portrait with precise tapered lines;
彩铅画=a colored pencil portrait on textured paper;
油画棒=an oil pastel portrait with waxy strokes;
粉彩画=a soft pastel portrait with powdery edges;
丝网印刷=a screen-printed portrait with overlapping spot colors;
剪纸=a layered cut-paper portrait with crisp silhouettes;
纸艺拼贴=a paper collage portrait with torn edges;
刺绣艺术=an embroidered portrait in satin stitches;
日系赛璐璐=a cel-shaded anime portrait with clean outlines;
黑白漫画=a black-and-white manga portrait using screentone;
欧美漫画=a graphic novel portrait with strong ink contours;
复古波普=a pop-art portrait with halftone dots;
扁平矢量=a flat vector portrait with simple geometric shapes;
儿童绘本=a picture-book illustration with tactile brushwork;
像素画=a pixel art portrait with deliberate pixel clusters;
低多边形=a faceted low-poly portrait;
黏土定格=a handmade clay figure portrait with fingerprints in the clay;
毛毡玩偶=a needle-felted figure portrait with visible fibers;
3D 角色渲染=a stylized 3D character render with softly sculpted forms;
微缩景观=a miniature diorama featuring a handcrafted figure;
数字厚涂=a painterly digital portrait with expressive brushwork;
印象派=an impressionist portrait with broken color and loose brushwork;
新艺术风格=an Art Nouveau portrait with flowing botanical contours;
装饰艺术=an Art Deco portrait with crisp stepped geometry;
彩色玻璃=a stained-glass portrait with dark lead outlines;
蓝晒印相=a cyanotype portrait in Prussian blue and white""")
for ratio in ("2:3","5:7","7:10","4:3","5:4","7:5","2:1","21:9","2.39:1","2.76:1","1:2","9:21","6:7","17:9","1.85:1"):
    x, y = map(float, ratio.split(":"))
    direction, label = ("vertical", "竖幅") if x < y else ("horizontal", "横幅")
    OPTIONS["ratio"].append((ratio+" · "+label, direction+" "+ratio))
OPTIONS["crop"].extend([
 ("大腿中部","Mid-thigh shot","Crop halfway down the thighs.","two-thirds"),
 ("小腿中部","Three-quarter length portrait","Let the lower edge pass through the calves.","three-quarters"),
 ("胯部以上","Hip-up portrait","Leave the belt line visible.","three-quarters"),
 ("锁骨以上","Collarbone portrait","Frame from the collarbone up.","four-fifths"),
 ("环境远景","Wide environmental portrait","Show her from head to toe within the setting.","one-third"),
 ("大远景","Extreme wide establishing shot","Keep her entire outline visible against the landscape.","one-sixth"),
 ("面部特写","Tight facial portrait","Frame her face from hairline to chin.","90%"),
 ("眼部大特写","Extreme close-up of the eyes","Frame only her eyes, brows and the bridge of her nose.","90%")])
for i in [10,15,20,25,30,40,45,55,60,70,80,85,95]:
    OPTIONS["size"].append((f"约 {i}%",f"{i}%"))
OPTIONS["pos"].extend([
 ("偏左留白","right half","left"),("偏右留白","left half","right"),
 ("左侧黄金分割","left golden-section line","right"),("右侧黄金分割","right golden-section line","left"),
 ("左侧四分线","left quarter line","right"),("右侧四分线","right quarter line","left"),
 ("中轴偏下","lower center","top"),("中轴偏上","upper center","bottom")])
add("level","""腰部机位=waist-level camera;
胸口机位=chest-level camera;
膝盖机位=knee-level camera;
贴地仰视=ground-level view looking upward;
虫视角=worm's-eye view with exaggerated height;
俯拍 30°=high-angle view looking down at 30 degrees;
俯拍 45°=high-angle view looking down at 45 degrees;
正上方俯视=overhead bird's-eye view;
台阶上方=elevated viewpoint from a landing;
机顶自拍=slightly raised arm-length selfie perspective;
桌面视角=tabletop camera height""")
for a in [10,15,25,30,45,60,75,90,120,135]:
    for label,side in [("左","left"),("右","right")]:
        if (a,side) in ((30,"left"),(45,"right")):
            continue
        OPTIONS["angle"].append((f"偏{label} {a}°",f"{a}-degree view from her {side}", "turned back over her shoulder" if a>90 else "turned slightly toward the lens" if a<75 else "in three-quarter view", f"turned {a} degrees from the lens"))
add("fg","""虚化樱花=soft cherry blossoms along the upper corner;
玫瑰花瓣=rose petals drifting close to the lens;
芦苇=defocused reed stems;
垂柳=willow branches framing one edge;
树影=leaf shadows across the foreground;
虚化行人=an anonymous passerby blurred at the edge;
雨滴玻璃=raindrops on glass between the lens and subject;
薄纱=translucent gauze near the lens;
门框=a dark doorway framing the subject;
车窗=a curved car window frame;
窗帘=a thin curtain caught at one edge;
棱镜=soft refracted color from a glass prism;
水面反射=a ripple of reflected light;
烛火=an out-of-focus candle flame;
烟雾=a thin veil of drifting smoke;
灌木=out-of-focus shrubbery;
金色麦穗=golden wheat heads grazing the lower edge;
灯笼=blurred lanterns near the camera;
气泡=iridescent soap bubbles;
斑驳镜影=fragments of a mirror reflection;
咖啡杯=the blurred rim of a coffee cup;
书页=an open book softened by shallow focus;
雪花=soft snowflakes close to the lens;
光轨=streaks of passing light;
链网=defocused chain-link fencing;
彩色纸屑=colorful floating confetti;
玻璃杯折射=the refracted edge of a drinking glass""")
feature(0,"layout","构图手法","""引导线=Leading lines draw the eye toward her;
框中框=Frame her within a natural opening;
对角线=Build the composition along a strong diagonal;
三角形=Arrange the main visual masses in a triangle;
S 形曲线=Use a gently winding S-curve;
黄金螺旋=Let a golden spiral end at her face;
大面积负空间=Keep a wide expanse of uncluttered negative space;
前中后层次=Separate foreground, middle distance and background;
反射构图=Echo her silhouette in a reflection;
重复节奏=Repeat background shapes at regular intervals;
极简=Reduce the background to a few clean shapes;
密集构图=Fill the frame with intricate detail around the subject;
平面构成=Arrange the picture as flat interlocking shapes;
纵深透视=Use a single strong vanishing point;
平衡留白=Balance her visual weight with a distant counterpoint;
上方标题位=Reserve the upper quarter for a title without rendering text;
海报下方留白=Leave the bottom band clear of visual clutter;
视线留白=Leave breathing room in the direction of her gaze;
荷兰角左倾=Roll the camera 12 degrees counterclockwise;
荷兰角右倾=Roll the camera 12 degrees clockwise;
水平地平线=Keep the horizon perfectly level""")
for i in [20,21,22,23,25,26,27,29,30,32,35,38,40,45,50,55,60,65,70,75,80,85,90]:
    OPTIONS["age"].append((str(i)+" 岁",f"{i}-year-old"))
add("identity","""中国女性=Chinese;
日本女性=Japanese;
韩国女性=Korean;
蒙古女性=Mongolian;
越南女性=Vietnamese;
泰国女性=Thai;
菲律宾女性=Filipina;
印度尼西亚女性=Indonesian;
印度女性=Indian;
尼泊尔女性=Nepali;
中亚女性=Central Asian;
西亚女性=West Asian;
中东女性=Middle Eastern;
北欧女性=Northern European;
南欧女性=Southern European;
东欧女性=Eastern European;
法国女性=French;
意大利女性=Italian;
英国女性=British;
爱尔兰女性=Irish;
非裔美国女性=African American;
北非女性=North African;
西非女性=West African;
东非女性=East African;
加勒比女性=Caribbean;
巴西女性=Brazilian;
墨西哥女性=Mexican;
太平洋岛民女性=Pacific Islander;
多族裔女性=multiracial""")
add("face","""心形脸=a heart-shaped face with a wide forehead and a tapered chin;
瓜子脸=a softly tapered face with a fine chin;
长椭圆脸=an elongated oval face with a rounded jaw;
方脸=a square face with a broad jawline;
菱形脸=a diamond-shaped face with prominent cheekbones;
梨形脸=a gently widening jaw and a narrow forehead;
短圆脸=a short round face with soft cheeks;
立体轮廓=high cheekbones and deep-set eyes;
平缓骨相=soft cheek planes and a rounded chin;
宽脸高颧骨=a wide face with sculpted cheekbones;
小巧下巴=a petite chin and subtly rounded cheeks;
清晰下颌线=a crisp jawline and defined chin;
饱满苹果肌=full cheeks and a softly rounded chin;
浅酒窝=shallow cheek dimples;
不对称笑窝=a single dimple on her left cheek;
鹰钩鼻=a prominent curved nose and a strong chin;
鼻梁雀斑=a fine scattering of freckles across her nose;
眉尾小痣=a tiny mole at the tail of her right brow;
眼下泪痣=a small beauty mark below her left eye;
眉间浅纹=fine expression lines between her brows;
自然不对称=subtle natural asymmetry in her brows and smile;
素描式轮廓=a pronounced brow ridge and angular cheek planes""")
add("mood","""知性=quiet intellectual poise;
慵懒=an easy, languid air;
活泼=playful energy;
英气=a bold, upright bearing;
温婉=delicate composure;
神秘=an enigmatic presence;
坚毅=quiet determination;
孤独=a solitary, withdrawn air;
明艳=a radiant presence;
俏皮=a mischievous spark;
疏离=a reserved, distant manner;
松弛=effortless ease;
优雅=understated grace;
干练=crisp professional confidence;
复古=old-fashioned charm;
浪漫=a dreamy romantic presence;
忧郁=quiet melancholy;
叛逆=a defiant edge;
坚韧=calm resilience;
温暖=a reassuring warmth;
庄重=a dignified stillness;
敏锐=an alert, observant presence;
中性=androgynous elegance;
运动感=athletic vitality;
飒爽=a spirited, fearless bearing;
空灵=an ethereal lightness;
疲惫=a weary stillness;
好奇=a curious, inquisitive air;
从容成熟=mature composure""")
add("makeup","""水光底妆=dewy foundation with soft highlights;
奶油肌=a satin base with a gentle glow;
晒伤腮红=a wash of warm blush across the nose and cheeks;
蜜桃淡妆=peach blush and sheer lip tint;
珊瑚橘妆=coral cheeks and lips;
复古红唇=precise red lips and subtle liner;
港风浓眉=full dark brows and berry lips;
法式淡妆=soft brows, sheer skin tint and blurred red lips;
日杂透明妆=light translucent makeup with pink blush;
韩系渐变唇=soft peach eyeshadow and gradient lips;
雀斑妆=delicate freckles over a sheer base;
铜色古铜妆=bronze highlights and warm contour;
暖棕眼妆=soft brown eyeshadow with a satin finish;
小烟熏=smudged charcoal liner and nude lips;
银色金属妆=metallic silver lids and clean brows;
金色珠光=gold shimmer at the inner eye corners;
紫色眼妆=lavender eyeshadow with a feathered edge;
猫眼眼线=precise winged eyeliner;
舞台妆=sculpted theatrical makeup with defined lips;
图形彩妆=graphic shapes of cobalt liner;
珍珠点缀=small pearl accents around the eyes;
冰霜妆=frosted lashes and cool highlights;
哥特妆=dark plum lips and smoky lids;
未来荧光=fluorescent accents along the lash line;
古风花钿=a delicate red floral ornament painted between the brows""")
add("hair","""法式刘海长发=Long softly tousled fringe-framed;
空气刘海直发=Straight wispy-banged;
齐刘海长发=Long blunt-banged;
侧分卷发=Side-parted wavy;
大波浪=Long voluminous wavy;
羊毛卷=Densely curled;
自然卷=Naturally curly;
木马卷=Loose spiral-curled;
水波纹=Wavy finger-styled;
复古手推波纹=Precisely finger-waved;
湿发背头=Slicked-back wet-look;
柔顺直发=Silky straight;
齐腰长发=Waist-length flowing;
及肩直发=Shoulder-length straight;
锁骨碎发=Textured collarbone-length;
狼尾层次=Shaggy wolf-cut;
公主切=Long hime-cut;
法式波波头=Short French bobbed;
超短精灵头=Short pixie-cut;
寸头=Closely cropped;
剃侧短发=Asymmetric undercut;
蓬松爆炸卷=Voluminous tightly coiled;
细辫=Finely braided""")
for a,b in pairs("高马尾=a high ponytail;侧马尾=a side ponytail;双马尾=twin ponytails;泡泡辫=a segmented bubble ponytail;法式编发=a French braid;鱼骨辫=a fishtail braid;侧麻花辫=a loose side braid;双麻花辫=twin braids;拳击辫=two close Dutch braids;高丸子头=a high bun;松散丸子头=a messy bun;双丸子头=twin buns;半扎发=a half-up style;编发盘髻=a braided crown;法式盘发=a French twist;中式发髻=a traditional coiled chignon;簪子盘发=a bun secured with a hairpin;复古卷筒=rolled victory curls;细发绳束发=a loose ribbon-tied ponytail"):
    OPTIONS["hair"].append((a,"Softly styled"," worn in "+b))
add("color","""冷黑=blue-black;
墨黑=jet-black;
乌木色=ebony;
黑茶=black tea brown;
巧克力=chocolate brown;
咖啡棕=coffee brown;
红棕=auburn;
蜂蜜棕=honey brown;
亚麻棕=ash brown;
焦糖=caramel;
奶茶棕=milky beige-brown;
橄榄棕=olive brown;
浅金=light blonde;
铂金=platinum blonde;
香槟金=champagne blonde;
草莓金=strawberry blonde;
玫瑰金=rose gold;
自然红=ginger;
铜红=copper;
酒红=burgundy;
粉棕=dusty rose;
薰衣草紫=lavender;
深紫=deep violet;
藏蓝=midnight blue;
湖蓝=teal;
雾霾蓝=smoky blue;
薄荷绿=mint green;
银白=silver-white;
花白=salt-and-pepper;
纯白=snow-white;
黑金渐变=black-to-blonde ombré;
金色挑染=gold-streaked brown;
粉色发尾=pink-tipped dark""")
add("wind","""迎风后扬=loose strands streaming back from her forehead;
向画面左侧=flyaways blowing toward frame left;
向画面右侧=flyaways blowing toward frame right;
风吹遮一眼=a few strands falling across one eye;
碎发贴面=fine strands clinging to her cheek;
风吹刘海=wispy bangs lifted from her forehead;
雨后湿润=rain-damp hair separating into thin locks;
水珠发梢=small beads of water on the tips;
轻微毛躁=a soft halo of flyaways;
耳后收拢=side strands tucked behind both ears;
逆光碎发=individual loose strands outlined in light;
飞扬发丝=loose strands lifted upward by a sudden gust""")
add("expression","""抿嘴忍笑=Lips pressed together to stifle a smile, cheeks lifting;
露齿浅笑=A small smile showing just the upper teeth;
单边嘴角上扬=One corner of her mouth curling up;
羞涩微笑=A restrained smile with a faint blush;
欣慰=Brows easing, a quiet smile of relief;
久别重逢=Eyebrows rising in recognition, eyes glistening and a broad smile breaking through;
礼貌微笑=A small even smile with composed eyes;
惊讶=Eyes wide, brows raised and lips slightly parted;
惊喜=Raised brows, lifted cheeks and a delighted open smile;
愣住=An arrested expression with parted lips and still brows;
恍然大悟=Brows suddenly lifting and lips forming a small O;
疑惑=One brow raised, lips gently pursed;
警觉=Upper eyelids lifted and jaw tense;
失望=Brows drawing together, corners of the lips sinking;
委屈=Inner brows raised, lower lip trembling slightly;
眼含泪光=Moist lower eyelids catching the light, lips held still;
流泪=A single tear tracing her cheek;
难过=Inner brows pinched and mouth turned downward;
隐忍=Jaw set and lips held in a thin line;
生气=Lowered brows and a tight jaw;
愤怒=Brow deeply furrowed, nostrils flared and teeth clenched;
厌烦=One brow lifted and mouth flattened;
不屑=A subtle asymmetric sneer;
害怕=Eyes widened, brows drawn upward and lips tense;
焦虑=Creased brow and a tense lower lip;
紧张=Jaw drawn back and lips pressed together;
坚定=Steady eyes, brows level and jaw set;
专注=Eyes narrowed just slightly in concentration;
困倦=Heavy eyelids and a relaxed jaw;
疲惫=Soft shadows beneath tired eyes and slack cheeks;
如释重负=Relaxed brow and lips parting on an exhale;
吹气=Rounded lips in a soft exhale;
轻声说话=Lips just apart in mid-speech;
唱歌=Open mouth shaping a sustained note;
俏皮吐舌=A playful grin with the tip of the tongue showing;
眨单眼=One eye closed in a deliberate wink""")
add("gaze","""看镜头左侧一点=aimed just left of the lens;
看镜头右侧一点=aimed just right of the lens;
越过镜头=focused beyond the camera;
向左上=turned toward the upper left;
向右上=turned toward the upper right;
向左下=lowered toward the lower left;
向右下=lowered toward the lower right;
仰望=lifted toward the sky;
凝视画外熟人=fixed on a familiar person just outside the frame;
看向门口=focused on a distant doorway;
看向窗外=looking out through a window;
看向手中物=focused on the object in her hands;
看自己的倒影=following her reflection;
凝视地平线=trained on the horizon;
余光侧看=glancing sideways without moving her head;
眼神放空=softly unfocused;
轻闭双眼=gently closed""")
add("tilt","""左倾 5°=head tilted five degrees to her left;
右倾 5°=head tilted five degrees to her right;
左倾 15°=head inclined fifteen degrees to her left;
右倾 15°=head inclined fifteen degrees to her right;
轻扬下巴=chin lifted slightly;
明显仰头=head tipped back;
低头 15°=chin lowered fifteen degrees;
侧耳倾听=head inclined as if listening;
微微探头=head leaning forward a little""")
feature(1,"eyes","眼型","""杏眼=almond-shaped eyes;
圆眼=round eyes;
丹凤眼=long, gently upturned eyes;
桃花眼=soft curved eyes with tapered corners;
下垂眼=downturned outer corners;
单眼皮=monolids;
内双=subtle hidden eyelid creases;
双眼皮=defined double eyelids;
深眼窝=deep-set eyes;
宽眼距=wide-set eyes;
窄眼距=close-set eyes;
细长眼=narrow elongated eyes""")
feature(1,"iris","虹膜颜色","""深棕=deep brown irises;
黑棕=near-black brown irises;
浅棕=light brown irises;
琥珀=amber irises;
榛果=hazel irises;
橄榄绿=olive green irises;
浅绿=pale green irises;
蓝灰=blue-gray irises;
冰蓝=ice-blue irises;
深蓝=deep blue irises;
灰色=gray irises;
金色=golden irises;
紫罗兰=violet irises;
异色瞳=one brown iris and one blue iris""")
feature(1,"skin","肤色与底调","""冷白=fair skin with a cool undertone;
暖白=fair skin with a warm undertone;
中性浅肤=light skin with neutral undertones;
粉调浅肤=light rosy skin;
浅橄榄=light olive skin;
暖米色=warm beige skin;
中性自然肤=medium skin with neutral undertones;
小麦色=warm wheat-toned skin;
自然日晒=sun-kissed skin;
金棕=golden brown skin;
橄榄棕=olive brown skin;
古铜色=bronze skin;
焦糖棕=caramel brown skin;
深棕=deep brown skin;
深冷棕=dark brown skin with cool undertones;
深暖棕=dark brown skin with warm undertones""")
feature(1,"detail","皮肤细节","""鼻翼毛孔=subtle pores beside the nose;
细小绒毛=fine vellus hair on the cheeks;
眼尾细纹=fine lines at the outer eye corners;
自然唇纹=fine vertical lip lines;
淡雀斑=faint scattered freckles;
晒斑=irregular sun spots;
浅痘印=subtle post-acne marks;
自然血色=a natural flush on the cheeks;
运动汗珠=small beads of perspiration;
雨水滑落=raindrops tracing the cheeks;
唇部干纹=dry lip texture;
T 区光泽=a delicate sheen along the T-zone;
真实肤质=natural variation in pore size and skin tone""")
add("hat","""渔夫草帽=a woven bucket hat=straw bucket hat=brim;
宽檐毛毡帽=a wide felt hat=felt hat=brim;
黑色礼帽=a black fedora=fedora=brim;
巴拿马帽=a straw Panama hat=Panama hat=brim;
平顶草帽=a ribbon-trimmed boater=boater=brim;
西部牛仔帽=a weathered cowboy hat=cowboy hat=brim;
鸭舌帽=a herringbone flat cap=flat cap=visor;
报童帽=a tweed newsboy cap=newsboy cap=visor;
运动遮阳帽=a white sports visor=sports visor=edge;
针织冷帽=a ribbed wool beanie=beanie=edge;
飞行帽=a fleece-lined aviator cap=aviator cap=edge;
钟形帽=a felt cloche=cloche=brim;
丝巾包发=a printed silk headscarf=headscarf=edge;
蕾丝头纱=a lace veil draped behind her face=veil=edge;
花冠=a wreath of small wildflowers=flower crown=edge;
发带=a satin headband=headband=edge;
凤冠=an ornate gold phoenix crown=phoenix crown=edge;
竹斗笠=a conical bamboo hat=bamboo hat=brim;
魔法尖帽=a pointed velvet hat=pointed hat=brim;
小礼帽=a tilted pillbox hat=pillbox hat=edge;
贝壳发箍=a shell-encrusted headpiece=headpiece=edge""")
def clothes(raw):
    for line in raw.strip().splitlines():
        name, top, bottom = line.split("|")
        OPTIONS["outfit"].append((name,top,bottom))

clothes("""
白衬衫牛仔裤|a crisp white cotton shirt with rolled sleeves|washed blue jeans
宽松卫衣|an oversized gray sweatshirt|black joggers
条纹海魂衫|a navy Breton striped top|cream cropped trousers
牛仔夹克|a faded denim jacket over a white tee|black jeans
皮夹克|a cropped biker jacket with silver zippers|dark denim
机能工装|an olive utility jacket with patch pockets|cargo trousers
复古背带裤|a chambray shirt under denim overalls|wide cuffed legs
针织开衫|a dusty pink cardigan over a white top|a pleated cream skirt
高领毛衣|a black ribbed turtleneck|tailored wool trousers
粗针毛衣|a cable-knit ivory sweater|a brown corduroy skirt
法式衬衣|a cream blouse with a ruffled collar|a navy A-line skirt
法式茶歇裙|a wrap dress with small printed flowers|a flared calf-length skirt
小黑裙|a fitted black dress with a boat neck|a knee-length skirt
缎面长裙|a long champagne satin dress with soft draping|a floor-length hem
蕾丝裙|a white dress with a lined lace bodice|a tiered skirt
波点裙|a navy polka-dot dress with puff sleeves|a full circle skirt
格纹裙|a gingham dress with a gathered neckline|a pleated midi skirt
红色礼服|a sculptural crimson evening gown|a sweeping train
亮片礼服|a silver sequin gown with long sleeves|a narrow floor-length skirt
天鹅绒长裙|a midnight blue velvet gown|a gently flared skirt
婚纱|a white bridal gown with embroidered sleeves|a layered tulle skirt
香槟西装|a champagne satin blazer with a shawl collar|matching wide-leg trousers
职业套裙|a fitted navy blazer over a silk blouse|a pencil skirt
粗花呢套装|a cropped tweed jacket with gold buttons|a matching skirt
学院风|a navy varsity cardigan over a collared shirt|a plaid skirt
深灰大衣|a charcoal double-breasted wool coat|pressed black trousers
驼色大衣|a belted camel coat with broad lapels|cream trousers
羽绒服|a quilted down jacket with a high collar|insulated snow pants
透明雨衣|a translucent raincoat over a striped shirt|waterproof navy trousers
冲锋衣|a rust-red technical shell jacket|hiking trousers
滑雪服|a color-block ski jacket|matching padded ski pants
网球装|a white polo shirt with green piping|a pleated tennis skirt
瑜伽服|a long-sleeved athletic top|matching stretch leggings
跑步装|a breathable running shirt|lightweight track shorts
篮球球衣|an oversized basketball jersey|matching shorts
芭蕾舞裙|a ballet bodice with fine embroidered details|a layered tulle tutu
机车赛车服|a paneled motorcycle racing jacket|matching protective trousers
复古泳装|a vintage striped one-piece swimsuit|a light cotton beach wrap
中式旗袍|a jade silk qipao with a mandarin collar|a straight ankle-length hem
新中式盘扣|a linen blouse with knotted buttons|a dark pleated skirt
宋制褙子|a Song-style long open jacket over a pale inner blouse|a flowing pleated skirt
唐制齐胸襦裙|a Tang-style short blouse and high-tied ruqun|a long silk skirt
明制马面裙|a Ming-style standing-collar jacket|an embroidered mamian skirt
水墨汉服|a layered hanfu with brushed ink motifs|a flowing white skirt
仙侠长袍|a layered pale silk robe with trailing sleeves|a long embroidered hem
武侠劲装|a fitted dark cross-collar jacket with wrist guards|tapered trousers
古风斗篷|a red hooded cloak over a brocade robe|a long layered hem
民国上衣|a pale blue mandarin-collar blouse|a long dark skirt
日式浴衣|an indigo cotton yukata with a pale obi|a straight ankle-length hem
振袖和服|a formal silk furisode with long sleeves|an embroidered hem
传统韩服|a pastel jeogori tied with a ribbon|a voluminous chima skirt
印度纱丽|a deep red silk sari over a fitted blouse|a gold-bordered drape
北非长袍|a loose embroidered caftan|a floor-length hem
洛丽塔洋装|a high-necked Victorian-inspired dress with lace cuffs|a bell-shaped skirt
哥特长裙|a black velvet dress with a lace collar|a tiered black skirt
维多利亚礼服|a high-collared Victorian gown|a full bustle skirt
波西米亚风|a loose embroidered bohemian blouse|a tiered patterned skirt
朋克摇滚|a studded jacket over a faded band tee|plaid trousers
Y2K 银色套装|a reflective cropped metallic jacket|silver cargo pants
赛博朋克|a structured graphite jacket with luminous piping|black technical trousers
未来太空服|a pressure suit with a reinforced collar and life-support pack|articulated padded legs
蒸汽朋克|a brocade waistcoat with brass fittings|high-waisted striped trousers
中世纪铠甲|a fitted steel breastplate over quilted cloth|articulated leg armor
精灵长裙|a moss-green gown with embroidered leaf veins|a trailing layered skirt
侦探风衣|a dark belted raincoat with a turned-up collar|charcoal trousers
烘焙围裙|a flour-dusted canvas apron over a cotton shirt|rolled work trousers
白大褂|a clean lab coat over a button-up shirt|dark straight trousers
画家罩衫|a paint-spattered linen smock|loose canvas trousers
飞行夹克|a shearling-lined aviator jacket|khaki chinos
""")
add("hand","""左手拨发=her left hand sweeping hair behind her ear;
轻托下巴=her chin resting lightly on her knuckles;
食指贴唇=one finger raised to her lips;
手掌遮阳=one palm shading her eyes;
挥手招呼=her right palm lifted in a small wave;
整理耳环=her fingertips adjusting an earring;
捧脸=both palms gently cupping her cheeks;
捏住衣领=one hand adjusting her collar;
手搭肩头=her left hand resting on her opposite shoulder;
手放心口=one palm resting over her heart;
双臂环抱=arms loosely folded;
伸手向镜头=one open hand reaching toward the lens;
举起相机=a small camera raised near her face;
举起花枝=a flower held beside her cheek;
撑伞=one hand gripping an open umbrella;
翻书=her fingers turning a page of an open book;
手持信封=one hand holding a folded letter;
双手捧花=a small bouquet cradled in both arms;
双手握手机=both hands holding a phone;
喝茶=a porcelain teacup lifted toward her lips;
手持折扇=one hand holding an open folding fan;
提灯笼=one hand carrying a paper lantern;
扶眼镜=one finger adjusting thin wire glasses;
手握琴弓=her fingers curled around a violin bow;
拿画笔=a small paintbrush poised in her hand;
手持麦克风=a handheld microphone raised just below her lips;
叉腰=both hands resting at her waist;
双手背后=both hands folded behind her back;
提旅行箱=one hand holding the handle of a small suitcase;
指向远方=one hand pointing into the distance;
提裙摆=one hand gathering a fold of her skirt;
手拎包=one hand carrying a leather tote;
轻握背带=one hand resting on a shoulder strap;
单手插袋=one hand tucked into a pocket;
轻握拳=both hands curled into loose fists""")
add("pose","""双腿交叠站立=stands casually=one ankle crossed in front of the other;
侧重一腿=stands at ease=her weight on her back leg;
双肩后展=stands tall=shoulders drawn gently back;
身体前倾=leans forward slightly=her shoulders relaxed;
后仰=leans back slightly=her chin relaxed;
迈步转身=turns mid-stride=her weight transferring to one foot;
急停回望=pauses mid-step=one heel still raised;
小跑=jogs lightly=one foot briefly off the ground;
冲刺=sprints forward=her body leaning into the stride;
轻跳=is caught in a small jump=both feet just clear of the ground;
旋转起舞=turns in a dance step=one leg tracing an arc;
芭蕾踮脚=rises onto the balls of her feet=her spine long and straight;
拉伸=stretches gently=one shoulder lifted;
倚墙=leans against a nearby wall=one knee bent;
靠栏杆=rests against a railing=shoulders lowered;
坐姿端正=sits upright on a stool=both feet planted;
坐姿翘腿=sits in a chair=one leg crossed over the other;
坐在台阶=sits on a step=knees at different heights;
席地而坐=sits on the ground=legs folded to one side;
盘腿坐=sits cross-legged=back comfortably straight;
抱膝坐=sits low=knees drawn toward her chest;
跪坐=kneels=sitting back on her heels;
单膝跪地=kneels on one knee=her weight balanced;
低蹲=crouches low=heels grounded;
弯腰观察=bends slightly at the waist=attention directed forward;
侧坐=sits sideways on a bench=ankles loosely crossed""")
feature(2,"accessory","饰品与配件","""珍珠耳钉=small pearl studs;
金色耳圈=thin gold hoop earrings;
流苏耳坠=long tassel earrings;
翡翠耳环=jade drop earrings;
银色耳骨夹=a silver ear cuff;
细金项链=a fine gold chain;
锁骨吊坠=a small pendant;
珍珠项链=a strand of pearls;
丝绒颈带=a velvet choker;
金属腕表=a slim metal watch;
皮质腕表=a leather-strap watch;
玉镯=a jade bangle;
叠戴戒指=stacked silver rings;
丝巾=a printed silk neck scarf;
针织围巾=a ribbed wool scarf;
圆框眼镜=round wire-frame glasses;
黑框眼镜=black acetate glasses;
墨镜=dark sunglasses;
耳机=over-ear headphones;
胸针=a small enamel brooch;
蝴蝶结=a ribbon hair bow;
玉簪=a carved jade hairpin;
红绳=a red thread bracelet;
帆布包=a canvas shoulder bag;
双肩包=a compact backpack;
相机背带=a woven camera strap""")
add("light","""伦勃朗光=Rembrandt lighting with a small triangle of light on the shadowed cheek;
蝴蝶光=Butterfly lighting from high and centered in front, casting a small shadow beneath the nose;
环形光 Loop=Loop lighting with a short nose shadow curving down toward the cheek;
分割光=Split lighting divides the face into a bright and a shadowed half;
宽面光=Broad lighting on the cheek nearer the camera;
窄面光=Short lighting on the cheek turned away from the camera;
贝壳光=Clamshell lighting with a soft key above and a reflector below;
三点布光=A soft key, weaker fill and a narrow hair light;
双侧轮廓光=Two rear strip lights outline both sides of the silhouette;
发丝光=A delicate overhead hair light separates her from the background;
侧逆硬光=A hard backlight from the side cuts a crisp line around her;
顶光=A small overhead source creates sculpted shadows under the brow;
底光=An upward pool of light illuminates the face from below;
大片柔光箱=A large softbox wraps one side of the face;
美容碟=A beauty dish produces crisp cheekbone highlights and defined edges;
环形灯=A frontal ring light creates circular catchlights;
机顶直闪=Direct on-camera flash with crisp shadows and rapid falloff;
慢门闪光=Slow-sync flash freezes her against soft trails of ambient light;
反射跳闪=Flash bounced off a neutral ceiling;
聚光灯=A tight circular spotlight isolates her from the background;
舞台追光=A cool follow spot against a darkened stage;
窗边侧光=Diffuse daylight from a tall window beside her;
百叶窗投影=Hard sunlight through blinds casts parallel bands across the scene;
树影斑驳=Dappled sunlight filtered through moving leaves;
树荫散射=Even skylight in open shade;
高调柔光=High-key diffuse lighting with pale shadows;
低调暗光=Low-key lighting with large areas of deep shadow;
明暗对照=Chiaroscuro lighting with a sharply modeled face against darkness;
负补光=Negative fill on one side deepens the shadows;
银色反光板=Cool reflected fill from a silver reflector;
金色反光板=Warm reflected fill from a gold reflector;
逆光剪影=A luminous background leaves the figure in near silhouette;
透射光束=Visible volumetric shafts through suspended haze;
丁达尔林光=Slender sunbeams through mist and branches;
黄昏逆光=Low amber sunlight outlines the figure against long shadows;
清晨薄光=Low-angle morning light with gentle shadows;
正午硬光=Strong direct overhead sunlight and short defined shadows;
月光=Cool directional moonlight with faint reflected fill;
烛光=Warm candlelight fading rapidly into darkness;
篝火=Uneven amber light from a low campfire;
钨丝灯=Warm tungsten light from practical lamps;
街灯=A pool of amber streetlight against a dark background;
车灯逆光=Twin headlights shining through low haze behind her;
蓝粉霓虹=Cyan and magenta neon spilling across opposite cheeks;
红蓝色片=Contrasting red and blue gel lights;
青橙双色=A cool cyan key and warm orange rim light;
紫色氛围光=Violet ambient light with a neutral key on the face;
荧光灯=Green-tinted fluorescent overhead light;
屏幕光=Pale light from a nearby screen;
投影彩光=Abstract colored shapes projected across the subject;
水纹反光=Rippling caustic reflections on the walls and her skin;
彩窗光=Stained glass casts small patches of colored light;
柔光伞=A broad shoot-through umbrella creates soft wrapping light;
雾中漫射=Diffuse light scatters through fine mist""")
feature(3,"time","拍摄时段","""破晓=just before sunrise;
日出=at sunrise;
清晨=in the early morning;
上午九点=at nine in the morning;
接近正午=in late morning;
正午=at solar noon;
午后=in the early afternoon;
下午四点=at four in the afternoon;
傍晚黄金时刻=during the golden hour before sunset;
落日=at sunset;
暮色=at dusk;
日落蓝调时刻=during blue hour after sunset;
入夜=at nightfall;
深夜=late at night;
午夜=at midnight;
凌晨两点=at two in the morning;
日出蓝调时刻=during blue hour before sunrise""")
feature(3,"season","季节","""早春=in early spring;
春末=in late spring;
初夏=in early summer;
盛夏=in midsummer;
夏末=in late summer;
初秋=in early autumn;
深秋=in late autumn;
初冬=in early winter;
隆冬=in midwinter;
冬末=in late winter;
雨季=during the rainy season;
旱季=during the dry season""")
feature(3,"weather","天气与空气","""万里无云=a clear cloudless sky;
丝状卷云=wispy cirrus clouds;
蓬松积云=tall cotton-like cumulus clouds;
鱼鳞云=ripples of small clouds;
阴天=an even blanket of cloud;
暴雨将至=dark storm clouds gathering;
雨后初晴=wet reflective surfaces after rain;
毛毛雨=a fine drizzle;
阵雨=a passing shower;
倾盆大雨=heavy rain streaking diagonally;
太阳雨=rain falling through shafts of sunlight;
雨后彩虹=a faint rainbow after rain;
晨雾=a low veil of morning fog;
山间云雾=low clouds caught between hills;
浓雾=dense fog obscuring distant shapes;
薄雾=a slight veil of atmospheric haze;
潮湿水汽=humid air with suspended droplets;
初雪=a light dusting of fresh snow;
飘雪=slow falling snowflakes;
暴风雪=swirling windblown snow;
霜冻=white frost on exposed surfaces;
扬沙=windblown sand hanging in the air;
沙尘暴=a wall of distant dust;
热浪=heat shimmer in the distance;
强风=strong gusts stirring loose material;
无风=perfectly still air;
海雾=a bank of sea fog;
星空=a clear star-filled sky;
银河=the Milky Way stretching overhead;
满月=a full moon above the horizon;
闪电=lightning branching across distant clouds;
极光=green auroral curtains overhead""")
feature(3,"air","环境动态","""飞舞樱花=Cherry petals drift across the scene;
落叶=Dry leaves tumble across the ground;
萤火虫=Tiny fireflies glow in the background;
漂浮尘埃=Fine dust motes hang in shafts of light;
远处飞鸟=A small flock of birds crosses the distance;
白鸽起飞=Pigeons take flight in the distance;
蝴蝶=A butterfly hovers nearby;
蒲公英种子=Dandelion seeds drift through the air;
飘落纸片=Loose sheets of paper spiral in the air;
蒸汽=Thin curls of steam rise nearby;
行人匆匆=Passing pedestrians blur into streaks;
车辆经过=Traffic moves in soft streaks behind her;
列车驶过=A train blurs past in the distance;
气球=Small balloons drift upward;
水花=Fine splashes hang in midair;
海浪=Foam from a breaking wave spreads outward;
舞台干冰=Low stage fog rolls along the floor;
烟火火星=Tiny sparks rise in the background;
飘动窗帘=A curtain lifts gently in a draft;
漂浮光点=Tiny points of light shimmer around her;
远景无人=Keep the surroundings empty of other people""")
for mm, label, desc in [
    (14,"超广角","ultra-wide rectilinear"),(16,"鱼眼","fisheye"),(18,"超广角","ultra-wide"),(20,"广角","wide-angle"),(24,"广角","wide-angle"),(28,"街拍","documentary"),(32,"电影","cinema"),(40,"饼干镜头","pancake"),(45,"标准","normal"),(55,"标准","normal"),(58,"旋焦","swirly bokeh"),(65,"电影","cinema"),(70,"中焦","short telephoto"),(75,"经典人像","portrait"),(90,"移轴","tilt-shift"),(100,"微距","macro"),(120,"中长焦","medium telephoto"),(180,"长焦","telephoto"),(200,"长焦","telephoto"),(300,"超长焦","super telephoto")]:
    OPTIONS["lens"].append((f"{mm} mm · {label}", f"{mm}mm {desc} lens"))
add("lens","变形宽银幕镜头=anamorphic cinema lens with oval bokeh;柔焦人像镜头=soft-focus portrait lens;复古手动镜头=vintage manual lens with gentle edge softness;针孔相机=pinhole camera;手机主摄=smartphone main camera lens")
for f, label, depth in [("0.95","极浅","a razor-thin focal plane"),("1.2","极浅","very soft background shapes"),("1.8","浅景深","soft background falloff"),("2.2","浅景深","smooth background blur"),("2.5","浅景深","a gently isolated subject"),("3.2","适度虚化","a slightly softened background"),("3.5","适度虚化","a legible sense of place"),("4.5","中等景深","moderate environmental detail"),("5.6","环境层次","clear middle-distance detail"),("6.3","较深景深","well-defined surroundings"),("7.1","较深景深","layered depth"),("9","深景深","a crisp setting"),("11","深景深","extensive depth of field"),("16","深景深","deep focus across the scene"),("22","极深景深","extensive foreground-to-background detail")]:
    OPTIONS["aperture"].append(("f/"+f+" · "+label, "f/"+f, depth))
add("grade","""青橙电影=Teal shadows and warm orange highlights;
复古港风=Deep jade shadows and warm red practical lights;
日系胶片=Muted cyan shadows and pale yellow highlights;
清透蓝白=An airy palette of white and pale blue;
韩系奶油=Creamy whites and soft peach midtones;
法式暖棕=Muted chestnut, burgundy and warm ivory;
莫兰迪色=Muted dusty hues with close tonal values;
马卡龙色=Soft candy pastels;
高饱和流行色=Bold highly saturated blocks of color;
低饱和灰调=Soft gray undertones with restrained chroma;
低反差雾感=Low contrast with gently lifted blacks;
高反差硬调=Deep blacks and crisp bright accents;
青绿森林=Mossy green shadows and soft tan highlights;
沙漠土色=Sand, ochre and sun-baked terracotta;
粉蓝梦境=Powder blue and blush pink tones;
紫色暮光=Violet and indigo twilight tones;
复古棕褐=Sepia toning and warm paper whites;
青蓝单色=Monochromatic blue toning;
翡翠绿=Emerald and dark jade hues;
珊瑚薄荷=Coral and mint color contrast;
金黑=Warm brass highlights against dense blacks;
红黑=Scarlet accents against near-black shadows;
黑白高反差=Graphic high-contrast black and white;
黑白低反差=Soft grayscale with a long tonal range;
漂白旁路=Bleach bypass look with silvery muted color and strong contrast;
交叉冲洗=Cross-processed tones with unusual color shifts;
复古褪色=Faded print tones and lifted shadows;
霓虹夜景=Saturated neon against deep indigo;
红外假彩色=False-color infrared with pale pink foliage;
反转片=Slide film contrast with clear primary colors;
复古彩色负片=Color negative film with soft greens and amber skin tones;
低调暖色=Deep warm shadows and amber highlights;
靛蓝与琥珀=Indigo shadows with amber accents;
冰川冷调=Glacial blues with clean neutral whites;
局部彩色=Selective color on a single accent against grayscale;
单色相邻色=A narrow range of neighboring hues""")
add("texture","""粗颗粒=coarse grain;
中画幅胶片=medium-format tonal depth;
大画幅细节=large-format fine detail;
16mm 电影=grainy 16mm cinema texture;
8mm 家庭电影=soft Super 8 texture;
老照片折痕=aged print texture with faint creases;
轻微漏光=a subtle light leak along one edge;
胶片光晕=red halation around bright edges;
柔焦滤镜=soft diffusion around highlights;
镜头耀斑=a restrained lens flare;
星芒=starbursts on point lights;
轻度暗角=gentle optical vignetting;
色散=slight chromatic fringing at the edges;
旋转散景=swirling background bokeh;
六角光斑=hexagonal out-of-focus highlights;
椭圆散景=oval anamorphic bokeh;
颗粒磨砂=matte grain;
老式摄像机=analog camcorder texture;
磁带扫描线=subtle VHS scan lines;
监控画质=low-resolution security camera texture;
报纸网点=newspaper halftone texture;
粗纹纸=rough watercolor paper grain;
油画布=visible canvas weave;
哑光纸=matte paper texture;
光面相纸=glossy photographic print texture;
柔软蜡质=soft waxy surfaces;
金属拉丝=delicate brushed metal texture;
布料纤维=individual textile fibers;
干净平滑=clean smooth surfaces""")
feature(4,"focus","对焦与快门","""近眼对焦=Focus precisely on the nearer eye;
双眼对焦=Keep both eyes sharply resolved;
睫毛细节=Resolve the eyelashes individually;
嘴唇对焦=Focus on the lips;
发丝对焦=Focus on strands of hair;
饰品对焦=Focus on the jewelry;
手部对焦=Focus on her hands;
前景对焦=Keep the foreground sharp and the figure soft;
人物剪影=Render a clearly defined silhouette;
高速凝固=Freeze movement with a very short exposure;
追随摇拍=Pan with her so the background streaks sideways;
慢门拖影=Use a long exposure for visible motion trails;
静中有动=Keep her face still while passing subjects blur;
长曝光光绘=Trace moving lights with a long exposure;
频闪定格=Show overlapping phases of motion from a strobe;
水滴凝固=Freeze individual droplets in the air;
选择性柔焦=Let the edges of the frame fall gently out of focus""")
# 常用男性人像词条（追加在末尾，保持原有女性选项序号及预设不变）
add("identity","""东亚男性=East Asian man;
男性 · 不限定地区=man;
中国男性=Chinese man;
日本男性=Japanese man;
韩国男性=Korean man;
东南亚男性=Southeast Asian man;
南亚男性=South Asian man;
欧洲男性=European man;
法国男性=French man;
意大利男性=Italian man;
英国男性=British man;
北欧男性=Northern European man;
东欧男性=Eastern European man;
非洲男性=African man;
非裔美国男性=African American man;
中东男性=Middle Eastern man;
拉美男性=Latin American man;
多族裔男性=multiracial man""")
add("face","""硬朗下颌与浓眉=strong angular jawline, thick defined brows and steady eyes;
立体眉骨与微胡茬=prominent brow ridge, sculpted cheekbones and light five-o'clock shadow;
络腮胡成熟轮廓=neatly trimmed full beard, weathered character lines and strong bone structure;
清秀少年感五官=clean youthful boyish features, soft jawline and bright clear eyes;
深邃眼窝与高鼻梁=deep-set eyes, straight high-bridged nose and sharp cheek planes;
阳光棱角分明=open sun-tanned features with a clean jaw and warm eyes;
儒雅书卷五官=refined slender features, gentle brows and calm observant eyes;
薄唇冷峻骨相=lean sculpted face, defined cheekbones and composed narrow lips""")
add("mood","""沉稳绅士=composed gentlemanly poise;
阳光少年感=bright, breezy youthful energy;
冷峻硬朗=cool, rugged stoicism;
雅痞不羁=effortless roguish charm;
儒雅书卷=quiet scholarly refinement;
街头潮酷=relaxed urban street attitude;
沧桑故事感=weathered, cinematic lived-in depth;
温和克制=gentle, understated restraint""")
add("makeup","""男士自然修容=clean natural male grooming with subtle matte finish and real skin texture;
干净清爽无妆=fresh bare skin with natural pores, light texture and no visible makeup;
微胡茬真实肤质=natural skin texture with light stubble along the jaw and chin;
成熟胡须修面=well-groomed facial hair with crisp cheek lines and natural skin texture;
运动微汗质感=healthy bare skin with a light sheen of post-workout perspiration""")
add("hair","""清爽短碎发=Short textured layered;
韩系微分碎盖=Softly parted textured fringe;
复古背头油头=Slicked-back pompadour;
三七分偏分=Neatly side-parted;
侧削渐层短发=Crisp fade-sided short;
凌乱微分卷发=Tousled wavy medium-short;
日系中长狼尾=Medium-long layered wolf-cut;
利落美式板寸=Clean short buzz-cut;
文艺中分长发=Shoulder-length center-parted;
男士低扎丸子头=Medium-long tied back= in a low man bun;
复古逗号刘海=Softly curled comma-fringe;
自然微卷短发=Naturally curly short-cropped""")
add("hat","""黑色瓜皮冷帽=a snug black knit fisherman beanie=beanie=edge;
做旧美式棒球帽=a washed vintage cotton baseball cap=baseball cap=visor;
绅士礼帽=a structured charcoal wool fedora=fedora=brim;
卡其工装渔夫帽=a rugged khaki canvas bucket hat=bucket hat=brim;
复古粗花呢鸭舌帽=a classic tweed flat cap=flat cap=visor""")
clothes("""
深灰西装三件套|a tailored charcoal three-piece suit over a crisp white dress shirt|pressed wool trousers
白衬衫与西装裤|an open-collar crisp white dress shirt with rolled sleeves|tailored dark charcoal trousers
黑色皮夹克与白T|a matte black leather biker jacket over a plain white crew-neck tee|slim dark indigo jeans
美式复古牛仔夹克|a faded indigo selvedge denim jacket over a heather gray tee|straight-leg chino trousers
工装夹克与卡其裤|an olive canvas chore jacket with patch pockets over a white tee|relaxed khaki work trousers
高领毛衣与羊毛大衣|a charcoal ribbed turtleneck beneath a structured camel wool overcoat|tailored dark wool trousers
条纹牛津衬衫|a pale blue striped Oxford button-down shirt with cuffs rolled|beige pleated chinos
连帽卫衣与工装裤|a heavyweight washed charcoal hoodie|olive multi-pocket cargo pants
亚麻立领衬衫|a relaxed off-white mandarin-collar linen shirt|sand-colored drawstring linen trousers
飞行员夹克|a sage green nylon MA-1 bomber jacket over a white tee|washed black denim jeans
新中式立领唐装|a minimalist dark slate contemporary Chinese stand-collar jacket|wide-leg draped trousers
针织Polo衫与西裤|a fine cream knitted polo shirt with an open placket|tailored taupe wool trousers
复古格纹西装|a textured brown houndstooth blazer over an ivory knit|dark brown pleated trousers
户外机能冲锋衣|a matte slate technical hardshell jacket with taped seams|dark articulated hiking pants
白背心与衬衫外套|a relaxed open overshirt layered over a ribbed white tank top|straight-leg faded denim""")
add("hand","""单手插兜=one hand tucked casually into a trouser pocket;
双手插兜=both hands resting loosely in trouser pockets;
整理袖口=one hand adjusting the cuff of the opposite sleeve;
轻扶眼镜框=two fingers lightly adjusting the bridge of the glasses;
手握美式咖啡=one hand holding a takeaway iced coffee cup at waist level;
搭在栏杆上=one forearm resting easily along a railing;
轻搭外套翻领=one hand lightly gripping the lapel of the jacket;
手持复古胶片机=both hands cradling a vintage rangefinder camera at chest height;
双臂抱胸=arms folded loosely across the chest""")
add("pose","""靠墙放松站立=leans casually against a wall=one shoulder resting back and ankles crossed;
双手插兜微侧身=stands angled slightly sideways=hands in pockets and weight settled on the back foot;
坐姿双腿微张=sits relaxed on a low bench=elbows resting lightly on the knees;
大步向前行走=strides forward naturally=coat and shoulders moving with easy momentum;
倚靠栏杆远眺=leans lightly against a balcony railing=upper body angled outward in ease;
单脚轻踩台阶=stands with one foot raised on a low step=relaxed posture with natural balance""")
add("accessory","""金属机械腕表=a brushed steel mechanical wristwatch;
黑框文艺眼镜=classic black acetate eyeglasses;
金丝细框眼镜=thin gold wire-rimmed glasses;
复古飞行员墨镜=vintage aviator sunglasses;
极简银质项链=a minimalist matte silver chain necklace;
皮质复古斜挎包=a weathered brown leather messenger bag;
胶片相机挂颈=a vintage 35mm film camera hanging from a woven neck strap;
羊绒纯色围巾=a draped charcoal cashmere scarf;
手工皮质手环=a braided dark leather wrist cuff""")

# 人物身材比例：头身比 & 上下身比（用于全身照身材构造）
feature(1, "head_ratio", "头身比", """9头身 · 超模修长=9-head supermodel proportions with long slender limbs;
8头身 · 黄金比例=8-head classic golden body proportions;
7.5头身 · 理想修长=7.5-head balanced slender proportions;
7头身 · 自然日常=7-head natural everyday adult proportions;
6.5头身 · 娇小匀称=6.5-head petite balanced proportions;
6头身 · 少年少女感=6-head youthful proportions;
5头身 · 可爱童趣=5-head cute stylized proportions;
3头身 · Q版卡通=3-head stylized chibi proportions;
2头身 · 萌系公仔=2-head cute miniature figurine proportions""")
feature(1, "body_ratio", "上下身比", """四六分 · 经典黄金腿长=4:6 upper-to-lower body ratio with long elegant legs;
三七分 · 极致修长美腿=3:7 upper-to-lower body ratio with strikingly long legs;
四五分 · 利落高腰线=4.5:5.5 upper-to-lower body ratio with a high natural waistline;
五五分 · 自然写实=5:5 natural realistic torso-to-leg ratio;
高腰修长腿型=high-waisted silhouette emphasizing elongated legs;
倒三角肩宽腰细=athletic inverted-triangle frame with broad shoulders and a trim waist;
匀称健美体态=toned athletic build with balanced torso and legs;
纤细骨感身材=slender lithe frame with fine bone structure;
丰满沙漏曲线=curvy hourglass silhouette with defined waist""")

# 拆分「服装」为「上身服饰」+「下身服饰」，拆分「饰品与配件」为「饰品」+「配件」，新增「鞋子」与「腿部动作」
TOP_WEAR_ROWS = [("不指定", "")] + [(row[0], row[1]) for row in OPTIONS["outfit"]] + pairs("""短款露腰针织衫=a cropped ribbed knit top;
极简纯白背心=a minimalist fitted white cotton tank top;
法式方领泡泡袖上衣=a French square-neck puff-sleeve blouse;
宽松条纹衬衫=an oversized striped cotton button-down shirt;
复古灯芯绒夹克=a vintage brown corduroy trucker jacket;
羊绒V领毛衣=a soft oatmeal V-neck cashmere sweater;
短款小香风外套=a cropped textured tweed jacket with braided trim;
基础纯黑长袖T恤=a clean fitted black long-sleeve cotton T-shirt;
复古学院风马甲=a knitted argyle sweater vest over a crisp white shirt;
轻薄防晒亚麻罩衫=a breezy sheer ivory linen overshirt""")

BOTTOM_WEAR_ROWS = [("不指定", "")] + pairs("""直筒水洗牛仔裤=straight-leg washed indigo jeans;
高腰阔腿西装裤=high-waisted wide-leg tailored trousers;
米色亚麻阔腿裤=relaxed sand-colored wide-leg linen trousers;
复古水洗微喇牛仔裤=vintage high-rise flared denim jeans;
修身黑色小脚裤=slim-fit matte black tailored pants;
卡其工装休闲裤=relaxed khaki utility chino trousers;
多袋机能工装裤=olive multi-pocket technical cargo pants;
深灰羊毛西装长裤=pressed charcoal wool dress trousers;
复古灯芯绒直筒裤=warm brown corduroy straight-leg trousers;
灰色运动束脚卫裤=relaxed heather-gray cotton joggers;
奶油色百褶长裙=a flowing cream pleated midi skirt;
米白亚麻A字长裙=a softly gathered off-white linen A-line skirt;
黑色丝绒鱼尾长裙=a sleek black velvet fishtail maxi skirt;
法式碎花半身裙=a vintage floral bias-cut midi skirt;
学院风格纹百褶短裙=a pleated plaid mini skirt;
高腰牛仔短裙=a structured indigo denim mini skirt;
缎面垂坠长裙=a luminous champagne satin slip skirt;
新中式马面裙=a traditional pleated Chinese Mamianqun skirt;
白色百褶网球短裙=a crisp white pleated tennis skirt;
黑色瑜伽紧身长裤=matte black high-waisted athletic leggings;
卡其百慕大五分短裤=tailored khaki Bermuda shorts;
毛边复古牛仔热裤=distressed light-wash denim shorts;
同套连衣裙下摆 · 无需另搭=the matching lower drape of the dress or full outfit""")

SHOES_ROWS = [("不指定", "")] + pairs("""经典小白鞋=clean white leather low-top sneakers;
复古慢跑运动鞋=vintage suede-and-mesh running sneakers;
高帮帆布鞋=classic black-and-white high-top canvas sneakers;
复古德训鞋=minimalist gum-sole German Army Trainer sneakers;
黑色漆皮乐福鞋=polished black leather penny loafers;
棕色翻毛皮乐福鞋=soft brown suede loafers;
复古玛丽珍单鞋=glossy patent-leather Mary Jane shoes with delicate straps;
温柔芭蕾平底鞋=soft satin ballet flats with tiny bows;
尖头细跟高跟鞋=sleek pointed-toe stiletto heels;
法式露跟猫跟鞋=elegant slingback kitten heels;
细带凉鞋=minimalist strappy heeled sandals;
法式草编坡跟鞋=woven espadrille wedge sandals;
黑色切尔西短靴=sleek black leather Chelsea ankle boots;
厚底系带马丁靴=chunky black lace-up combat boots;
麂皮过膝长靴=fitted taupe suede over-the-knee boots;
手工牛津雕花皮鞋=classic brown leather brogue Oxford dress shoes;
极简黑色德比皮鞋=clean matte black leather Derby dress shoes;
复古工装大黄靴=rugged tan leather lace-up work boots;
户外防水徒步靴=technical trail hiking boots with lugged soles;
极简皮质凉拖=minimalist flat leather slide sandals;
古风绣花布鞋=delicate embroidered silk traditional flat shoes;
日式传统木屐=traditional wooden geta sandals with fabric straps;
未来机能战靴=sculptural futuristic tactical boots;
赤脚 · 光脚=barefoot with natural posture""")

LEG_POSE_ROWS = [("不指定", "")] + pairs("""自然并拢站立=legs standing neatly together;
双脚微开站立=feet planted comfortably shoulder-width apart;
重心偏一侧站立=weight shifted onto one leg with the other knee softly relaxed;
一脚微向前迈=one foot stepped slightly forward in a natural stance;
交叉腿优雅站立=one leg crossed gracefully in front of the other at the ankle;
轻踮脚尖=rising lightly onto the balls of the feet;
大步迈开行走=taking a confident open stride mid-walk;
轻快小跑跃起=legs lifted dynamically mid-stride in a light jog or leap;
单脚轻踩台阶=one foot resting casually up on a low step;
侧身弓步发力=legs set in an athletic side lunge;
双腿并拢斜放坐姿=seated with both legs angled neatly to one side;
优雅翘起二郎腿=seated with one leg crossed smoothly over the other knee;
盘腿放松而坐=sitting cross-legged in relaxed ease;
抱膝蜷坐=sitting with knees drawn close to the chest;
日式跪坐正坐=kneeling neatly with legs folded beneath;
伸直双腿休闲坐姿=seated casually with legs stretched out and ankles crossed;
单膝微屈倚靠=leaning back with one knee bent and foot braced""")

JEWELRY_ROWS = [("不指定", "")] + pairs("""珍珠耳钉=small pearl studs;
金色耳圈=thin gold hoop earrings;
流苏耳坠=long tassel earrings;
翡翠耳环=jade drop earrings;
银色耳骨夹=a silver ear cuff;
细金项链=a fine gold chain;
锁骨吊坠=a small collarbone pendant;
珍珠项链=a strand of luminous pearls;
丝绒颈带=a black velvet choker;
极简银质项链=a minimalist matte silver chain necklace;
玉镯=a translucent jade bangle;
极简银手链=a slender sterling silver bracelet;
手工皮质手环=a braided dark leather wrist cuff;
红绳=a delicate red thread bracelet;
叠戴戒指=stacked metallic rings;
胸针=a small vintage enamel brooch;
玉簪=a carved jade hairpin;
珍珠发夹=delicate pearl hairpins;
蝴蝶结发饰=a satin ribbon hair bow;
极简脚链=a fine silver anklet""")

PROPS_ROWS = [("不指定", "")] + pairs("""金属腕表=a slim metal wristwatch;
金属机械腕表=a brushed steel mechanical wristwatch;
皮质腕表=a classic leather-strap wristwatch;
圆框眼镜=round wire-frame glasses;
黑框眼镜=black acetate eyeglasses;
黑框文艺眼镜=classic black acetate intellectual glasses;
金丝细框眼镜=thin gold wire-rimmed glasses;
墨镜=dark minimalist sunglasses;
复古飞行员墨镜=vintage aviator sunglasses;
耳机=sleek over-ear headphones;
丝巾=a printed silk neck scarf;
针织围巾=a ribbed wool scarf;
羊绒纯色围巾=a draped charcoal cashmere scarf;
帆布包=a casual canvas tote bag;
编织草包=a woven straw summer tote bag;
皮质复古斜挎包=a weathered brown leather messenger bag;
迷你皮质手提包=a structured mini leather handbag;
双肩包=a compact minimalist backpack;
相机背带=a vintage camera on a woven neck strap;
胶片相机挂颈=a vintage 35mm film camera hanging from a neck strap;
透明长柄伞=a clear rain umbrella;
复古油纸伞=a traditional painted oiled-paper umbrella;
折叠纸扇=a classic folding paper fan;
鲜花花束=a fresh hand-tied bouquet of flowers;
精装书本=a cloth-bound hardcover book;
复古皮箱=a weathered vintage leather suitcase""")

# 重组 GROUPS[2]（服装与姿势），移除旧 outfit 和 accessory
GROUPS[2] = ("服装与姿势", [
    ("hat", "帽子", OPTIONS["hat"]),
    ("top_wear", "上身服饰", TOP_WEAR_ROWS),
    ("bottom_wear", "下身服饰", BOTTOM_WEAR_ROWS),
    ("shoes", "鞋子", SHOES_ROWS),
    ("jewelry", "饰品", JEWELRY_ROWS),
    ("props", "配件", PROPS_ROWS),
    ("hand", "手部动作", OPTIONS["hand"]),
    ("pose", "身体姿势", OPTIONS["pose"]),
    ("leg_pose", "腿部动作", LEG_POSE_ROWS),
])
del OPTIONS["outfit"]
del OPTIONS["accessory"]
OPTIONS["top_wear"] = TOP_WEAR_ROWS
OPTIONS["bottom_wear"] = BOTTOM_WEAR_ROWS
OPTIONS["shoes"] = SHOES_ROWS
OPTIONS["jewelry"] = JEWELRY_ROWS
OPTIONS["props"] = PROPS_ROWS
OPTIONS["leg_pose"] = LEG_POSE_ROWS

# 校验词条结构，以便追加菜单后快速发现错误。
for key, options in OPTIONS.items():
    if len({row[0] for row in options}) != len(options):
        raise ValueError(f"重复的菜单名 {key}")
    width = len(options[0])
    if any(len(row) != width and key != "hair" for row in options):
        raise ValueError(f"选项列数有误 {key}")

# 04 图片主体扩展标签页：动物 / 物品 / 场景（丰富版）
EXTRA_TABS = {
    "animal": [
        ("animal_species", "动物种类", pairs("""橘猫=ginger tabby cat;
英短蓝猫=British Shorthair blue cat;
英短银渐层=silver shaded British Shorthair cat;
美短虎斑猫=American Shorthair tabby cat;
布偶猫=fluffy Ragdoll cat with blue eyes;
暹罗猫=Siamese cat with dark point markings;
无毛猫=Sphynx cat with delicate wrinkled skin;
缅因猫=majestic Maine Coon cat with tufted ears;
三花田园猫=domestic calico cat;
中华田园黑猫=sleek black domestic shorthair cat;
柴犬=Shiba Inu;
秋田犬=Akita Inu;
金毛寻回犬=Golden Retriever;
拉布拉多=Labrador Retriever;
柯基犬=Pembroke Welsh Corgi;
边境牧羊犬=Border Collie;
萨摩耶犬=fluffy white Samoyed;
哈士奇=Siberian Husky with striking pale eyes;
比熊犬=fluffy white Bichon Frise;
法斗=French Bulldog;
贵宾犬=curly-coated Toy Poodle;
德牧=German Shepherd;
杜宾犬=sleek Doberman Pinscher;
腊肠犬=smooth-haired Dachshund;
垂耳兔=lop-eared rabbit;
侏儒兔=Netherland Dwarf rabbit;
金丝熊仓鼠=golden Syrian hamster;
龙猫=plush gray chinchilla;
赤狐=wild red fox;
北极狐=snow-white Arctic fox;
耳廓狐=fennec fox with large ears;
雪豹=elusive snow leopard;
金钱豹=spotted leopard;
黑豹=melanistic black panther;
东北虎=Siberian tiger;
白虎=white Bengal tiger;
非洲狮=male African lion with a full mane;
母狮=sleek lioness;
大熊猫=giant panda;
小熊猫=red panda;
梅花鹿=graceful sika deer;
驯鹿=antlered reindeer;
棕熊=wild brown grizzly bear;
北极熊=polar bear;
灰狼=wild timber wolf;
白狼=Arctic white wolf;
阿拉伯骏马=noble Arabian horse;
弗里斯兰黑马=jet-black Friesian horse with flowing mane;
非洲象=African savanna elephant;
长颈鹿=reticulated giraffe;
考拉=gray koala;
水豚=calm capybara;
水獭=playful river otter;
丹顶鹤=elegant red-crowned crane;
白鹭=slender white egret;
雪鸮=snowy owl;
仓鸮=heart-faced barn owl;
金雕=golden eagle;
游隼=peregrine falcon;
蓝孔雀=peacock with iridescent tail feathers;
火烈鸟=pink flamingo;
翠鸟=vivid turquoise kingfisher;
玄凤鹦鹉=cockatiel with yellow crest;
红腹锦鸡=golden pheasant;
白天鹅=graceful mute white swan;
帝企鹅=emperor penguin;
蓝鲸=massive blue whale;
座头鲸=humpback whale;
虎鲸=orca killer whale;
宽吻海豚=bottlenose dolphin;
海龟=green sea turtle;
水母=translucent glowing jellyfish;
锦鲤=ornamental red-and-white koi fish;
斗鱼=flowing-finned betta fish;
蓝闪蝶=iridescent blue morpho butterfly;
东方神龙=mythical Eastern dragon with flowing whiskers;
独角兽=ethereal white unicorn;
凤凰=luminous mythical phoenix with fiery plumes""")),
        ("animal_age", "体型与年龄", pairs("""成年健壮=adult with balanced proportions;
幼崽娇小=small fluffy juvenile;
刚满月奶萌=tiny newborn baby proportions;
迷你袖珍=petite miniature build;
矫健修长=lean and athletic build;
圆润丰满=plump and round build;
威武庞大=imposing large-framed build;
优雅纤细=slender and graceful build;
年迈沉稳=mature elder animal with distinguished markings""")),
        ("animal_coat", "毛发与体表", pairs("""蓬松长毛=thick fluffy long fur with fine individual strands;
丝滑短毛=sleek short coat with a healthy sheen;
卷曲绒毛=soft curly fleece coat;
细腻羽毛=layered iridescent feathers with crisp barbs;
斑纹皮毛=distinct natural stripes and dappled fur;
浓密鬃毛=thick wind-swept mane framing the head;
绒密底毛=dense velvety winter undercoat;
光滑湿润表皮=smooth wet skin catching specular highlights;
晶莹鳞片=fine shimmering scales catching directional light;
雨后微湿毛发=slightly damp fur clumped into fine textured locks;
逆光绒毛光晕=fine translucent fur rim-lit with a soft glowing halo""")),
        ("animal_color", "毛色与花纹", pairs("""暖橘虎斑=warm ginger tabby markings;
纯白如雪=pure snow-white coat;
炭黑光泽=glossy jet-black coat;
三花斑块=calico patches of white, ginger and black;
奶咖渐变=creamy fawn-to-caramel gradient;
银灰渐变=silver-gray shaded coat;
黑白双色=crisp black-and-white markings;
棕褐自然色=earthy chestnut brown coat;
金黄流光=warm golden amber coat;
玳瑁斑纹=rich tortoiseshell mottled markings;
蓝灰哑光=cool smoky blue-gray coat;
雪地斑点=pale cream coat with dark rosette spots;
翠蓝羽色=vivid iridescent turquoise and sapphire plumage;
赤红渐变=fiery russet red fading to cream;
奶油浅黄=soft pale buttercream coat""")),
        ("animal_eye", "眼神与表情", pairs("""好奇凝视镜头=bright curious eyes looking directly at the lens;
慵懒半眯=half-closed drowsy eyes in quiet contentment;
警觉专注=alert focused gaze watching something off-frame;
温顺柔和=gentle warm eyes with relaxed ears;
威严锐利=fierce piercing gaze with intense presence;
歪头卖萌=head tilted playfully with wide innocent eyes;
开心吐舌微笑=joyful open-mouth expression with tongue slightly out;
打哈欠瞬间=caught mid-yawn with crinkled whiskers;
闭目享受=eyes peacefully closed soaking in the warmth;
调皮眨眼=playful expression with perked ears;
沉静望向远方=calm distant gaze across the horizon;
竖耳倾听=ears pitched forward in attentive curiosity""")),
        ("animal_action", "姿态与动作", pairs("""端坐凝望=sitting upright with neat paws;
慵懒趴卧=lying curled up comfortably;
奔跑定格=caught mid-stride in an energetic run;
轻盈跃起=leaping gracefully through the air;
低头嗅探=leaning down to sniff the ground;
回眸张望=turning its head back over its shoulder;
梳理毛发=gently grooming its fur;
展翅欲飞=spreading its wings wide in motion;
俯冲捕猎=swooping forward in a focused dynamic dive;
伸懒腰拱背=stretching out lazily with paws extended;
轻抬前爪=lifting one front paw inquisitively;
水中畅游=gliding smoothly underwater with trailing bubbles;
慢步踱行=walking slowly with poised natural rhythm;
双足站立张望=standing upright on hind legs peering ahead;
依偎休息=resting peacefully with head tucked on paws;
甩干水珠=shaking off water in a burst of flying droplets""")),
        ("animal_prop", "穿戴与道具", [("不指定", "")] + pairs("""红色针织围巾=a soft red knit scarf;
格子围巾=a cozy tartan wool scarf;
皮质项圈与铜铃=a leather collar with a tiny brass bell;
丝带蝴蝶结=a satin ribbon bow around the neck;
迷你草帽=a tiny woven straw hat;
复古圆框眼镜=miniature round tortoiseshell glasses;
花环头饰=a delicate wreath of wildflowers;
毛线小帽=a handmade knit cap;
黄色雨衣=a tiny yellow raincoat;
牛仔小马甲=a miniature faded denim vest;
叼着树枝=holding a small twig in its mouth;
叼着玫瑰=holding a single fresh rose gently;
怀抱毛绒玩偶=cuddling a small worn plush toy;
复古皮质马鞍=a crafted leather saddle and bridle""")),
        ("animal_interaction", "与环境互动", pairs("""独立特写=framed cleanly as a solo subject;
穿梭花丛=nestled among blooming flowers;
踩过浅水溅起水花=splashing through shallow water with frozen droplets;
趴在窗台晒太阳=resting on a sunlit windowsill;
踏雪留痕=walking across fresh snow leaving soft paw prints;
栖息枝头=perched steadily on a weathered branch;
蜷缩在柔软毛毯中=curled up in a textured knit blanket;
漫步秋日落叶=walking across a carpet of crisp autumn leaves;
站在岩石高处俯瞰=standing proudly atop a rocky outcrop;
探头窥望门缝=peeking curiously around a doorway;
追逐飘落花瓣=chasing drifting petals through the air;
饮水倒影对称=drinking from a still pool with mirror-like reflections;
穿梭竹林或树影=moving softly through dappled forest shade;
趴在复古书堆旁=lounging beside a stack of vintage books""")),
    ],
    "object": [
        ("obj_category", "物品主体", pairs("""手冲咖啡壶与陶瓷杯=a pour-over coffee carafe beside a handmade ceramic cup;
意式浓缩拉花拿铁=a ceramic cup of latte with crisp rosetta foam art;
冰美式与玻璃杯=an iced Americano swirling with milk in a ribbed glass;
抹茶茶碗与茶筅=a handmade stoneware chawan with frothy green matcha and bamboo whisk;
青瓷茶具=a celadon porcelain teapot and tasting cup;
紫砂茶壶=an artisan Zisha clay teapot;
红酒瓶与高脚杯=a Bordeaux wine bottle beside a crystal stemware glass;
威士忌冰球杯=a cut-crystal rocks glass with amber whisky and a clear ice sphere;
精致法式甜点=an artisanal plated French pastry with fresh berries;
可颂与手工果酱=a flaky golden croissant beside a small jar of berry jam;
草莓奶油蛋糕=a delicate Japanese strawberry shortcake slice;
复古胶片相机=a vintage 35mm rangefinder film camera;
中画幅双反相机=a classic twin-lens reflex medium-format camera;
无线头戴耳机=sleek matte over-ear wireless headphones;
极简智能手机=a minimalist flagship smartphone with machined edges;
复古机械键盘=a custom mechanical keyboard with matte PBT keycaps;
便携蓝牙音箱=a sculptural brushed-metal portable speaker;
玻璃香水瓶=a minimalist faceted glass perfume bottle;
护肤精华滴管瓶=a frosted amber glass skincare dropper bottle;
哑光口红单品=a sleek metallic lipstick tube with satin pigment;
香薰蜡烛杯=a glowing scented soy candle in a fluted glass vessel;
机械腕表=a luxury mechanical wristwatch with a brushed steel case;
钻石或宝石戒指=a fine gemstone ring resting on a sculptural stand;
珍珠项链与耳坠=luminous freshwater pearl jewelry;
手工皮具手袋=a structured full-grain leather handbag;
复古太阳镜=tortoiseshell acetate sunglasses;
球鞋单品=a limited-edition sculptural athletic sneaker;
高跟鞋单品=an architectural satin slingback heel;
鲜切花束花瓶=a sculptural ceramic vase holding fresh cut stems;
艺术陶艺摆件=an organic matte stoneware ceramic vessel;
精装书与钢笔=a cloth-bound hardcover book with a brass fountain pen;
复古黑胶唱片机=a mid-century wood-plinth vinyl turntable;
复古台灯=a Bauhaus chrome and opal-glass table lamp;
设计师扶手椅=a mid-century modern wood and leather lounge chair;
手工小提琴=a varnished wooden violin with bow;
古典木吉他=an acoustic guitar with warm spruce grain;
复古跑车局部=the sculpted fender and headlamp of a classic sports car;
复古摩托头盔=a glossy retro open-face motorcycle helmet;
古董怀表=an engraved antique brass pocket watch;
玉石折扇摆件=a delicate carved jade pendant and silk fan""")),
        ("obj_material", "核心材质", pairs("""磨砂玻璃=frosted translucent glass with soft light diffusion;
晶莹高透玻璃=ultra-clear blown glass with crisp specular highlights;
哑光陶瓷=matte unglazed stoneware with subtle mineral speckles;
温润釉面瓷=smooth glazed porcelain with subtle lustre;
拉丝金属=brushed anodized aluminum with fine directional grain;
抛光黄铜=warm polished brass with soft specular reflections;
镜面不锈钢=mirror-polished stainless steel reflecting the environment;
天然胡桃木=warm natural walnut wood with visible organic grain;
浅色白橡木=pale matte oak wood with fine straight grain;
头层植鞣皮=supple full-grain leather with fine stitched edges;
细腻麂皮绒=soft matte suede with tactile nap;
晶莹切割水晶=clear cut crystal casting delicate light caustics;
垂坠丝绸织物=draped silk fabric with soft luminous folds;
粗织亚麻布=natural woven linen with visible slub texture;
细腻洞石大理石=honed travertine and veined marble;
温润玉石翡翠=translucent polished jade with soft inner glow;
半透明亚克力=tinted translucent acrylic catching colored edges;
手工宣纸肌理=deckle-edged handmade paper with fine fibers;
碳纤维编织=matte woven carbon fiber texture""")),
        ("obj_color", "主色调", pairs("""奶油米白=warm cream and ivory;
极简纯白=crisp gallery white;
莫兰迪鼠尾草绿=muted sage green;
森林墨绿=deep forest emerald green;
曜石哑光黑=deep matte obsidian black;
高级炭灰=sophisticated charcoal gray;
香槟流沙金=soft champagne gold;
复古古铜金=aged antique bronze;
琥珀焦糖棕=rich amber and caramel brown;
冰川雾霾蓝=pale glacier slate blue;
克莱因深蓝=deep cobalt ultramarine blue;
陶土赤褐=earthy terracotta rust;
勃艮第酒红=rich burgundy wine red;
樱花粉杏=soft dusty blush pink;
薰衣草淡紫=pale muted lavender;
极简透明无色=crystal clear transparent tones;
黑金奢华撞色=high-contrast matte black and brushed gold""")),
        ("obj_surface", "承载台面", pairs("""浅色洞石台面=a pale honed travertine stone plinth;
白色纹理大理石=a cool white Carrara marble slab;
深色玄武岩石板=a matte dark slate stone surface;
温润橡木桌面=a warm weathered oak tabletop;
深色胡桃木桌=a rich dark walnut wood table;
亚麻布艺衬底=softly rumpled natural linen cloth;
丝绸褶皱台布=gently draped champagne silk fabric;
镜面水波倒影=a shallow dark water mirror creating crisp reflections;
细腻白砂表面=fine raked white sand with soft ridges;
极简纯色无缝台=a clean seamless matte studio sweep;
磨砂亚克力展台=a frosted translucent acrylic riser;
复古水磨石台面=a speckled terrazzo countertop;
苔藓天然石块=a mossy natural river stone;
做旧水泥台面=raw architectural concrete surface;
法式咖啡馆圆桌=a brass-rimmed bistro marble tabletop;
复古波斯地毯=a woven vintage wool rug""")),
        ("obj_placement", "摆放方式", pairs("""居中端正陈列=centered with clean architectural balance;
三分线偏置留白=placed off-center on the rule of thirds with generous negative space;
悬浮微倾展示=suspended mid-air at a dynamic subtle tilt;
几何台座高低错落=arranged across stepped geometric plinths;
斜角 45° 展示=angled at 45 degrees to reveal depth and side profile;
散落配饰点缀=styled with carefully placed complementary props;
极简孤品留白=isolated in generous uncluttered negative space;
俯拍平铺整齐=arranged in a crisp overhead flat-lay grid;
半拆封开箱状态=partially unboxed with packaging neatly staged beside it;
成组对比排列=arranged as a cohesive trio in graduated heights;
自然使用中状态=styled candidly mid-use with organic imperfection;
微距斜构图=positioned along a strong diagonal in tight macro view""")),
        ("obj_detail", "表面细节与特效", [("不指定", "")] + pairs("""细密冰镇水珠=fine chilled condensation droplets clinging to the surface;
袅袅热气升腾=a delicate wisp of rising steam;
飞溅水花定格=frozen crystal-clear water splashes around the base;
液体倾倒动态=a smooth arc of liquid pouring in mid-air;
树叶斑驳投影=dappled botanical leaf shadows falling across the surface;
百叶窗光影条纹=crisp geometric Venetian blind shadow stripes;
棱镜折射光斑=subtle prismatic rainbow light caustics;
轻盈漂浮尘埃=faint sunlit dust motes drifting in the air;
细腻霜花冰晶=delicate frost crystals dusting the surface;
花瓣散落四周=fresh petals scattered lightly around the base;
烟雾缭绕氛围=a soft veil of curling incense smoke;
岁月做旧质感=authentic subtle patina and gentle wear marks;
微妙焦散水纹=luminous refracted water caustics dancing across the backdrop""")),
        ("obj_scale", "微距与质感侧重", pairs("""整体产品造型=full silhouette showing overall industrial design;
局部材质微距=macro focus highlighting micro-texture and craftsmanship;
透明折射光影=emphasizing translucency and internal light refraction;
轮廓剪影线条=accentuating clean edges and rim-lit contours;
结构与机械细节=showcasing precision mechanical joints, dials and engravings;
柔软织物纹理=emphasizing tactile weave, stitching and organic folds;
光泽与镜面反射=highlighting controlled specular gradients and reflections""")),
        ("obj_use", "视觉用途", pairs("""商业广告主视觉=polished commercial hero product shot;
极简静物艺术=serene fine-art still-life composition;
生活方式随拍=natural editorial lifestyle still-life;
电商详情质感图=clean studio showcase with true-to-life color accuracy;
奢品杂志大片=high-contrast luxury magazine campaign visual;
品牌包装提案=clean branding presentation with uncluttered label space;
美食菜单摄影=appetizing editorial food photography with rich textures""")),
    ],
    "scenery": [
        ("scenery_type", "场景类型", pairs("""壮阔自然风光=a sweeping natural landscape;
雪山高原秘境=a majestic alpine mountain range and glacial valley;
海岸日落全景=a tranquil coastal seascape panorama;
幽静森林溪谷=a lush mossy forest valley with a clear stream;
辽阔草原荒原=vast rolling highlands and open prairie;
金色沙漠沙丘=sculpted wind-swept desert dunes;
火山黑沙海岸=dramatic volcanic cliffs and black-sand shore;
极光冰川夜景=an Arctic glacial landscape beneath dancing aurora;
城市建筑街景=an atmospheric urban architectural scene;
摩天都市天际线=a towering metropolitan skyline;
欧洲老城街巷=a cobblestone European old-town lane;
日式静谧小巷=a quiet Japanese neighborhood alley;
江南水乡古镇=a poetic Jiangnan canal town with stone bridges;
古典东方园林=a poetic classical Eastern garden;
宫殿寺庙古建=a monumental historic palace or temple complex;
极简几何建筑=a minimalist brutalist and geometric architectural view;
静谧室内空间=a serene architectural interior space;
法式复古客厅=a sunlit Parisian apartment interior with tall moldings;
侘寂风茶室=a quiet wabi-sabi tea room with textured plaster walls;
图书馆与书店=a towering multi-story library filled with warm wood shelves;
赛博科幻都市=a towering futuristic cyberpunk cityscape;
太空站与异星地貌=an otherworldly alien landscape and orbital station;
童话奇幻秘境=an enchanting fairytale fantasy realm;
蒸汽朋克机械城=an intricate brass-and-steam Victorian industrial city;
废土遗迹风光=overgrown post-apocalyptic architectural ruins reclaimed by nature""")),
        ("scenery_focal", "视觉焦点", pairs("""蜿蜒伸向远方的道路=a winding road leading the eye into the distance;
孤立山巅的灯塔或小屋=a solitary cabin or lighthouse perched on a ridge;
对称宏伟的建筑穹顶=a symmetrical architectural dome and colonnade;
倒映天空的静谧湖面=a mirror-still lake reflecting the sky and peaks;
阳光穿透的林间空地=a sunlit clearing deep inside an ancient forest;
霓虹闪烁的雨夜十字路口=a rain-slicked intersection glowing with neon reflections;
落地窗与光影交错的客厅=a tall window casting crisp geometric light across the floor;
悬崖飞瀑与云海=a cascading waterfall plunging into a sea of clouds;
跨海大桥与远方船影=a sweeping suspension bridge stretching into coastal mist;
石拱桥与乌篷船=an arched stone bridge over a quiet canal with wooden boats;
红墙飞檐与古树=vermilion palace walls, upturned eaves and an ancient pine;
海边孤树与礁石=a solitary wind-sculpted tree beside coastal sea stacks;
旋转楼梯几何中心=a spiraling architectural staircase forming a graphic vortex;
铁路铁轨延伸消失点=glinting railway tracks converging toward the horizon;
发光传送门或巨型遗址=a colossal weathered stone monolith rising from the valley;
火山口与云雾山脊=jagged volcanic ridges emerging above drifting clouds""")),
        ("scenery_layer", "空间层次", pairs("""远中近三层递进=clear foreground, midground and distant horizon layers;
极简大面积留白=vast uncluttered sky or water with minimal elements;
纵深街道透视=strong one-point perspective receding deep into the frame;
层峦叠嶂空气透视=receding mountain ridges softened by atmospheric haze;
框景通幽=framed through an archway, window or overhanging branches;
水天一色镜面对称=perfect horizontal mirror symmetry across still water;
俯瞰航拍几何纹理=high aerial perspective revealing sweeping terrain geometry;
低角度仰望压迫感=dramatic low-angle view emphasizing towering vertical scale;
S形河道或小径引导=a graceful S-curve river or path guiding the viewer's eye""")),
        ("scenery_crowd", "人物与生机", pairs("""空无一人 · 极致静谧=completely empty of people with serene stillness;
远处零星剪影作比例参考=tiny distant human silhouettes for a sense of scale;
飞鸟掠过天际=a small flock of birds gliding across the sky;
车流光轨穿梭=glowing ribbons of traffic light trails;
烟火气息 · 轻微动感模糊=subtle motion-blurred passersby adding lived-in warmth;
远方孤舟或帆影=a lone distant sailboat drifting across the water;
鹿群或野马点缀远景=a small herd of wild animals grazing in the distance;
点点灯火亮起窗棂=warm glowing lights illuminating distant windows;
萤火虫与微光漂浮=soft bioluminescent fireflies drifting through the dusk""")),
        ("scenery_arch", "建筑与地貌材质", [("不指定", "")] + pairs("""青砖黛瓦与木雕=weathered gray bricks, dark clay tiles and carved timber;
朱红宫墙与琉璃瓦=vermilion walls and glazed golden roof tiles;
清水混凝土与玻璃幕墙=raw board-formed concrete and expansive glass facades;
原木与障子纸格栅=warm cedar timber and translucent shoji screens;
火山玄武岩与黑沙=rugged volcanic basalt cliffs and dark sand;
白雪皑皑的针叶林=snow-blanketed evergreens and crystalline ice;
暖色砂岩与风蚀地貌=warm sculpted sandstone arches and desert dunes;
复古红砖与铁艺阳台=vintage red brick facades with wrought-iron balconies;
湿润石板路与青苔=rain-dampened flagstones edged with lush moss;
石灰岩白墙与蓝门=sun-bleached whitewashed plaster and cobalt doors;
锈蚀钢架与霓虹灯管=weathered steel trusses laced with glowing neon tubes;
古老花岗岩与藤蔓=moss-covered granite ruins entwined with wild vines;
微水泥与自然亚麻=matte micro-cement walls paired with warm natural linen""")),
        ("scenery_scale", "空间尺度感", pairs("""宏大史诗感=monumental, awe-inspiring grand scale;
亲密舒适尺度=intimate, quiet human-scale atmosphere;
辽阔开阔感=wide, airy openness stretching to the horizon;
幽深静谧感=deep, sheltered and contemplative enclosure;
高耸垂直压迫感=towering vertical scale soaring into the sky;
微缩模型视角=delicate miniature-world perspective;
无边际延伸感=endless horizon stretching seamlessly into infinity""")),
        ("scenery_mood", "场景情绪", pairs("""宁静治愈=calm, restorative stillness;
震撼壮丽=majestic and dramatic grandeur;
怀旧温柔=nostalgic, tender warmth;
神秘幽远=mysterious and evocative solitude;
现代冷峻=crisp, modern architectural restraint;
梦幻空灵=dreamy, ethereal wonder;
史诗苍凉=epic, windswept desolation;
繁华迷离=vibrant, neon-drenched urban energy;
诗意禅意=poetic, meditative Zen tranquility;
阴郁悬疑=brooding, moody cinematic tension""")),
    ],
}
for _tab_fields in EXTRA_TABS.values():
    for _k, _lbl, _opts in _tab_fields:
        OPTIONS[_k] = _opts

# 确保每一个选项列表都包含「不指定」（统一置顶于索引 0）
for _key, _opts in OPTIONS.items():
    if not any(row[0] == "不指定" for row in _opts):
        width = len(_opts[0])
        if _key == "scene":
            _opts.insert(0, ("不指定", "", "the background", "", "a clean foreground", 5, 3))
            TAGS.insert(0, "")
        elif width == 2:
            _opts.insert(0, ("不指定", ""))
        elif width == 3:
            _opts.insert(0, ("不指定", "", ""))
        elif width == 4:
            _opts.insert(0, ("不指定", "", "", ""))
        if _key == "type":
            ART_START += 1

def _idx(key, title):
    return next(i for i, row in enumerate(OPTIONS[key]) if row[0] == title)

# 每套预设都完整指定 01 和 03 的选项，未列出的字段回到「不指定」。
# 02 环境与光线及 04 主体永远不由预设写入。
CAMERA_KEYS = [k for group in (0, 4) for k, _, _ in GROUPS[group][1]]
OPTIONS["crop"].extend([
    ("中景", "Medium shot", "", ""),
    ("近景", "Close framing", "", ""),
    ("局部特写", "Detail close-up", "", ""),
    ("微距特写", "Macro close-up", "", ""),
    ("中远景", "Medium wide shot", "", ""),
    ("开阔全景", "Wide establishing view", "", ""),
])
PRESET_EN = {}


def preset(name, english, **settings):
    if not set(settings).issubset(CAMERA_KEYS):
        raise ValueError("预设只能使用构图和镜头选项")
    PRESETS[name] = {k: _idx(k, settings.get(k, "不指定")) for k in CAMERA_KEYS}
    PRESET_EN[name] = english


preset("自然写实", "Natural", lens="50 mm · 标准", aperture="f/4 · 环境可辨",
       grade="中性写实", texture="数码高清")
preset("浅景深柔焦", "Soft Focus", ratio="4:5  ·  竖幅", crop="近景", lens="85 mm · 人像",
       aperture="f/1.8 · 浅景深", texture="柔焦光晕", grade="暖调胶片")
preset("电影宽银幕", "Widescreen", ratio="2.39:1 · 横幅", crop="中远景", layout="前中后层次",
       lens="变形宽银幕镜头", aperture="f/2.8 · 柔和层次", grade="青橙电影", texture="细微颗粒")
preset("清透竖屏", "Airy Vertical", ratio="9:16  ·  竖屏", crop="中景", lens="35 mm · 环境",
       aperture="f/2.8 · 柔和层次", grade="日系高调", texture="35 mm 胶片清透")
preset("复古胶片", "Vintage Film", ratio="3:2  ·  横幅", lens="复古手动镜头",
       aperture="f/3.5 · 适度虚化", grade="复古褪色", texture="粗颗粒")
preset("广角纵深", "Wide Perspective", ratio="16:9  ·  宽屏", crop="开阔全景", layout="引导线",
       lens="20 mm · 广角", aperture="f/11 · 深景深", grade="中性写实", texture="大画幅细节")
preset("长焦压缩", "Telephoto Compression", ratio="3:2  ·  横幅", crop="中远景",
       lens="200 mm · 长焦", aperture="f/4 · 环境可辨", grade="低饱和灰调")
preset("微距细节", "Macro Detail", ratio="1:1  ·  方形", crop="微距特写", pos="居中",
       lens="100 mm · 微距", aperture="f/5.6 · 环境层次", grade="中性写实", texture="数码高清")
preset("高反差黑白", "High-Contrast B&W", ratio="4:3 · 横幅", layout="极简",
       lens="40 mm · 饼干镜头", aperture="f/8 · 深景深", grade="黑白高反差", texture="细微颗粒")
preset("高速凝固", "Freeze Motion", ratio="16:9  ·  宽屏", crop="中景", lens="70 mm · 中焦",
       aperture="f/3.2 · 适度虚化", focus="高速凝固", texture="数码高清")

PAGE = r"""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; connect-src 'self'">
<title>视觉提示词 · XunSense</title>
<style>
:root{--ink:#183934;--teal:#106555;--dim:#617571;--line:#dce4df;--pale:#e6f2ed;--paper:#fffefa}
*{box-sizing:border-box} body{margin:0;color:var(--ink);background:#f3f5f1;font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
button,input,textarea{font:inherit;color:inherit}button,summary{cursor:pointer}
button{border:1px solid #d4dfd8;border-radius:9px;background:white;padding:8px 13px;transition:background .15s,border-color .15s;white-space:nowrap;font-weight:500}
button:hover{border-color:#79a99c;background-color:#f4faf7}
:focus-visible{outline:3px solid #82c5ad;outline-offset:2px}
header{background:var(--paper);border-bottom:1px solid var(--line)}
.wrap{width:min(1410px,94%);margin:auto}.row,.bar,nav,.brand{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.bar{justify-content:space-between}.brand{font-size:18px;font-weight:650;letter-spacing:-.5px}
.brand b{font-size:14px;border-left:1px solid #cad7d0;padding-left:14px;margin-left:4px;letter-spacing:1px;font-weight:500}
.brand svg{color:var(--teal)}header .bar{padding:15px 0}nav{gap:8px}nav button,.flat{font-size:13px}
.flat{background:none;border-color:transparent;color:var(--dim);padding:6px 8px}.flat:hover{background:#eef4f0}
.lang-switch{display:inline-flex;border:1px solid #d4dfd8;border-radius:9px;overflow:hidden;background:#f4f8f5}
.lang-switch button{border:0;border-radius:0;padding:6px 11px;font-size:12px;background:transparent;color:var(--dim)}
.lang-switch button[aria-pressed=true]{background:var(--teal);color:white}
main{padding:22px 0 32px}.quick{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:0 0 20px}
.quick strong{font-size:13px;font-weight:600}.quick .row{gap:7px}.quick button{border-radius:25px;padding:7px 16px;font-size:13px;background:transparent}
.quick button[aria-pressed=true],.primary{background:var(--teal);color:white;border-color:var(--teal)}
.primary:hover,.quick button[aria-pressed=true]:hover{background:#074e42;color:white}
.quick button:hover{background:white}
.layout{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:22px;align-items:start}
details,.output{border-radius:16px;border:1px solid var(--line);background:var(--paper);box-shadow:0 2px 4px #203c3003}
details+details{margin-top:10px}summary{display:flex;align-items:center;gap:12px;list-style:none;padding:16px 21px;font-weight:600;font-size:16px}
summary::-webkit-details-marker{display:none}summary:after{content:"";height:7px;width:7px;transform:rotate(45deg);border:solid var(--dim);border-width:0 1.5px 1.5px 0;margin:0 3px 3px auto}
details[open] summary:after{transform:rotate(225deg);margin-top:6px}
.no{font:600 12px/26px ui-monospace,monospace;text-align:center;letter-spacing:.4px;background:var(--pale);color:var(--teal);padding:0 7px;border-radius:7px}
small,.hint{font-size:12px;color:var(--dim);font-weight:400}
.fields{display:grid;grid-template-columns:1fr 1fr;gap:15px 17px;padding:1px 21px 22px}
.subhead{grid-column:1 / -1;font-size:12px;font-weight:600;color:var(--teal);letter-spacing:.3px;padding:8px 0 2px;border-bottom:1px dashed var(--line);margin-top:4px}
.subhead:first-child{margin-top:0;padding-top:2px}
.tabs-bar{display:flex;gap:6px;padding:0 21px 14px;flex-wrap:wrap}
.tab-btn{flex:1;min-width:74px;padding:8px 12px;border-radius:10px;border:1px solid #d4dfd8;background:#f7faf8;color:var(--dim);font-size:13px;font-weight:600;text-align:center}
.tab-btn:hover{border-color:#79a99c;background:#eef6f2;color:var(--ink)}
.tab-btn[aria-selected=true]{background:var(--teal);border-color:var(--teal);color:white}
.tab-note{margin:0 21px 12px;padding:8px 12px;border-radius:9px;background:#f1f7f4;color:#4a635b;font-size:12px}
label{min-width:0;display:block;font-size:13px;color:#516860}
.combo{position:relative;margin-top:5px}
.combo.inline{margin-top:0}
.combo-input{display:block;width:100%;font-size:14px;padding:9px 30px 9px 11px;color:var(--ink);border:1px solid #d4dfd8;border-radius:9px;background:white;transition:background .15s,border-color .15s;text-overflow:ellipsis;
background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='16' height='16' viewBox='0 0 16 16'%3E%3Cpath d='M4 6l4 4 4-4' stroke='%23597468' fill='none' stroke-width='1.5'/%3E%3C/svg%3E");background-repeat:no-repeat;background-position:right 11px center}
.combo-input:hover{border-color:#79a99c;background-color:#f4faf7}
.combo-input.changed{border-color:#8fbcae;background-color:#f1f9f5}
.combo-input.cross-lang{border-style:dashed;color:var(--dim)}
.combo-input.pill{border-radius:20px;padding:7px 32px 7px 14px;font-size:13px;width:170px}
.combo-menu{position:absolute;left:0;right:0;top:calc(100% + 4px);z-index:40;max-height:260px;overflow:auto;overscroll-behavior:contain;background:var(--paper);border:1px solid #b5ccc2;border-radius:10px;box-shadow:0 10px 28px #0c2c2424;padding:4px;min-width:170px}
.combo-item{display:flex;align-items:center;justify-content:space-between;gap:6px;width:100%;text-align:left;border:0;border-radius:7px;background:transparent;padding:7px 9px;font-size:13px;font-weight:400;white-space:normal;line-height:1.35}
.combo-item:hover,.combo-item.active{background:#e7f3ed}
.combo-item.selected{color:var(--teal);font-weight:600}
.combo-item .item-text{flex:1;min-width:0;overflow-wrap:anywhere}
.combo-item .tag-custom{font-size:10px;padding:1px 5px;border-radius:4px;background:#e4f0ea;color:var(--teal);flex-shrink:0}
.combo-item .del-btn{border:0;background:transparent;color:#997065;padding:1px 5px;border-radius:4px;font-size:13px;line-height:1;flex-shrink:0}
.combo-item .del-btn:hover{background:#faeae6;color:#b83b24}
.combo-add{display:flex;align-items:center;gap:6px;width:100%;text-align:left;border:0;border-bottom:1px solid var(--line);border-radius:7px 7px 0 0;background:#eef7f2;color:var(--teal);padding:8px 10px;font-size:13px;font-weight:600;white-space:normal}
.combo-add:hover,.combo-add.active{background:#d9eee3}
.combo-empty{padding:10px;font-size:12px;color:var(--dim);text-align:center}
.hint{padding:0 2px;margin:14px 0}.hint:empty{display:none}
.output{position:sticky;top:16px;height:calc(100vh - 175px);min-height:485px;overflow:hidden;display:flex;flex-direction:column}
.top,.bottom{padding:16px 22px;flex-shrink:0}.top{border-bottom:1px solid var(--line)}.bottom{border-top:1px solid var(--line)}
h1{margin:0;font-size:17px}#count{font-variant-numeric:tabular-nums}.primary{display:flex;align-items:center;justify-content:center;gap:7px;padding:9px 18px}
.paper{overflow:auto;flex:1;padding:0 24px 18px;scrollbar-width:thin;scrollbar-color:#b5c9be transparent}
section{margin-top:17px}section h2{font:600 15px Georgia,"PingFang SC","Microsoft YaHei",serif;color:var(--teal);margin:0}
section button{font-size:12px!important;padding:3px 6px!important}
section .text{display:block;font:15.5px/1.65 Georgia,"PingFang SC","Microsoft YaHei",serif;letter-spacing:.05px;white-space:pre-wrap;overflow-wrap:anywhere;color:#263d37;margin:4px 0 0}
textarea{width:100%;background:#fff;border:1px solid #b6ccc2;padding:10px;border-radius:8px;resize:vertical}
section .edit{font:15px/1.6 Georgia,"PingFang SC",serif;margin-top:6px;min-height:100px}
#extra{margin-top:8px;font-size:14px}#notice{position:fixed;bottom:26px;left:50%;transform:translateX(-50%);background:#143c34;color:white;border-radius:12px;padding:12px 18px;z-index:60;box-shadow:0 4px 16px #143c3422}
#notice:empty{display:none}.manual{color:#a0522b;font-size:12px}.bottom .row{margin-left:auto}.bottom button{font-size:13px}
.tab-badge{font-size:12px;padding:2px 8px;border-radius:99px;background:var(--pale);color:var(--teal);font-weight:500}
#preview,#compactTabs{display:none} [hidden]{display:none!important}
@media(max-width:1000px){.layout{gap:13px;grid-template-columns:1fr 1fr}.fields{padding:0 14px 16px;gap:12px}.tabs-bar{padding:0 14px 12px}.tab-note{margin:0 14px 10px}.paper{padding:0 16px 15px}.bottom small{display:none}}
@media(max-width:810px){.layout{display:block}.output{position:relative;top:0;height:auto;min-height:0;margin-top:18px}.paper{overflow:visible}.quick{gap:7px}.quick button{padding:6px 10px}.wrap{width:94%}nav{gap:4px}header .bar{padding:12px 0}.top,.bottom{padding:14px}.brand{font-size:16px}main{padding-top:14px}summary{padding:14px}.bottom .row{margin:0;width:100%}.primary{flex:1}.quick .row{order:4;width:100%}}
@media(max-width:470px){nav{width:100%;justify-content:space-between}nav button{padding:6px 10px}.fields{gap:10px}.combo-input{font-size:13px}.top .row{gap:6px}}
.library{background:#e5f0eb;border:1px solid #d7e6df;border-radius:14px;padding:13px 16px;margin-bottom:12px}
.library strong{display:block;margin-bottom:1px}.library button{font-size:13px;padding:8px 12px}
.library small{font-size:12px}.library .row{gap:6px}
.fieldbar{display:flex;align-items:center;justify-content:space-between;gap:2px}
.fieldbar button{border:0;border-radius:5px;background:#edf3ee;color:var(--teal);padding:2px 7px;font-size:11px}
.fieldbar button:hover{background:#d3e7dc}.fieldbox{min-width:0}
.field-guide{margin-top:5px;font-size:11.5px;line-height:1.45;color:#4f6b62;background:#f2f8f5;border-left:2.5px solid #8fc0ae;padding:4px 8px;border-radius:0 6px 6px 0}
.field-guide:empty{display:none}
#shelf{width:min(780px,95vw);padding:0;border:0;border-radius:18px;color:var(--ink);background:var(--paper);box-shadow:0 16px 60px #08282126}
#shelf::backdrop{background:#122a2866;backdrop-filter:blur(3px)}
#shelf .bar{padding:14px 22px 8px}#shelf strong{font-size:16px}#shelf .filters{padding:6px 22px 16px;gap:8px;display:flex;flex-wrap:wrap;border-bottom:1px solid var(--line)}
.filters .combo{flex:1;min-width:148px}.filters input[type=search]{flex:2;min-width:180px;border-radius:9px;border:1px solid #a1c5b7;background:white;padding:9px 11px}
#results{height:55vh;overflow:auto;overscroll-behavior:contain;padding:0 22px 14px}
.match{display:flex;align-items:center;justify-content:space-between;gap:8px;text-align:left;width:100%;white-space:normal;border-width:0 0 1px;border-color:var(--line);border-radius:0;background:transparent;padding:12px 5px}
.match .row strong{font-size:14px!important}.match-body{flex:1;min-width:0}
.on{color:var(--teal);font-weight:600}.more{display:block;margin:12px auto}#matches{font-weight:400}
@media(max-width:510px){.library{padding:12px}.filters input[type=search]{flex-basis:100%}#shelf .filters{padding:5px 12px 12px}#results{padding:0 12px}#shelf .bar{padding:12px}.fieldbar button{padding:2px 4px}.fieldbar label{font-size:12px}}
#storage{display:block;font-size:11px;color:var(--teal)}
#storage.error{font-size:13px;color:#a43624;max-width:360px}
.quick strong{cursor:help}
.confirm{color:var(--ink);border:1px solid var(--line);background:var(--paper);width:min(390px,92vw);border-radius:15px;padding:18px}
.confirm::backdrop{background:#11292260}.confirm p{margin:0 0 15px;white-space:pre-line;overflow-wrap:anywhere}
.confirm .row{justify-content:flex-end}
@media(min-width:811px){.output.expanded{height:auto;position:relative;top:0}}
@media(max-width:810px){
  html{scroll-padding:56px 0 calc(80px + env(safe-area-inset-bottom))}
  main.wrap{padding:0 0 calc(82px + env(safe-area-inset-bottom))}
  #compactTabs{display:flex;position:sticky;top:0;z-index:45;background:#f3f5f1;padding:8px 0;margin-bottom:6px;gap:4px}
  #compactTabs button{min-width:0;padding:7px 2px;font-size:clamp(11px,3.6vw,13px)}
  #subjectModule .tabs-bar,#expand,.bottom #status{display:none}
  .output{position:fixed;inset:auto 0 0;z-index:50;max-height:78vh;max-height:78dvh;
    margin:0;border-radius:15px 15px 0 0;box-shadow:0 -4px 20px #15382f14}
  .output:not(.preview-open) :is(.top,.paper,#txt){display:none}
  .output:not(.preview-open) .bottom{border-top:none}
  .output .paper{overflow:auto;overscroll-behavior:contain;flex:1 1 auto;min-height:0}
  .top{padding:10px 14px}.top h1{font-size:15px}
  .bottom{padding:9px 3% calc(9px + env(safe-area-inset-bottom))}
  .bottom .row{flex-wrap:nowrap;gap:6px}.bottom button{padding:9px 10px}
  #preview{display:block;color:var(--teal);background:var(--pale);min-width:26%}
  #notice{bottom:calc(68px + env(safe-area-inset-bottom));width:max-content;max-width:92vw;overflow-wrap:anywhere;pointer-events:none}
  .combo-menu{max-height:min(230px,36vh);min-width:0}
  .combo-menu.above{top:auto;bottom:calc(100% + 4px)}
  .quick{margin-bottom:12px}.library{gap:6px;padding:10px 12px}
  summary{gap:8px;font-size:14px;padding:12px}
  #results .match-body{overflow-wrap:anywhere}
}
@media(max-width:540px){
  .fields{grid-template-columns:minmax(0,1fr);gap:9px;padding:0 12px 12px}
  .combo{margin-top:3px}.combo-input{padding-block:7px}
  .wrap{width:95%}.brand{font-size:15px;gap:6px}.brand svg{width:24px;height:24px}
  .brand b{font-size:12px;padding-left:8px;letter-spacing:0}
  header .bar{padding:9px 0;gap:8px}nav{width:100%;justify-content:space-between}
  nav button,.lang-switch button{padding:6px 8px;font-size:12px}
  .quick .row{gap:5px}.quick button{font-size:12px;padding:5px 9px}
  .quick{justify-content:space-between}.quick .pill{width:145px}
  .library button{padding:6px 9px;font-size:12px}.library .row{width:100%}
  .library strong{display:inline;margin-right:8px;font-size:13px}.library small{font-size:11px}
  #shelf .filters .combo{min-width:0;flex-basis:40%}
  .bottom button{padding:9px 7px;font-size:12px}
  .paper{padding:0 12px 12px}section .text{font-size:14px}
}
@media(max-width:340px){.bottom #copy svg,summary small{display:none}.bottom button{padding-inline:5px}}
__WORKSPACE_STYLE__
</style></head>
<body>
<header><div class="wrap bar">
<div class="brand"><svg width="32" height="32" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2"><circle cx="16" cy="16" r="14"/><path id="blade" d="M 10 3.35 L 19.2 10.5 L 28.95 10.5 M 23.9 4.5 L 22.35 16 L 27.3 24.2 M 30 16 L 19.2 21.5 L 14.4 29.9 M 22 28.65 L 12.8 21.5 L 3.05 21.5 M 8.1 27.5 L 9.65 16 L 4.7 7.8 M 2 16 L 12.8 10.5 L 17.6 2.1"/></svg>XunSense<b id="brandSub">视觉提示词 · V3.3</b></div>
<nav>
<div class="lang-switch" role="group" aria-label="Language"><button id="langZh" type="button" aria-pressed="true">中文</button><button id="langEn" type="button" aria-pressed="false">EN</button></div>
<button class="flat" id="reset">重置当前</button><button id="save">导出方案 JSON</button></nav>
</div></header>
<main class="wrap">
<div id="compactTabs" class="tabs-bar" role="tablist"></div>
<div class="tools">
<button id="undo" disabled></button><button id="redo" disabled></button>
<button id="blank"></button><button id="workspace"></button><small id="draftStatus" role="status"></small>
<label><span id="modeLabel"></span><select id="outputMode"><option id="follow" value="auto"></option><option value="zh">中文</option><option value="en">English</option></select></label>
</div>
<div class="quick"><strong id="presetsTitle">镜头预设</strong><div id="presets" class="row"></div>
<div class="combo inline" id="presetCombo"><input id="otherPresetsInput" class="combo-input pill" type="text" autocomplete="off" placeholder="更多预设" aria-label="更多预设"><div id="otherPresetsMenu" class="combo-menu" hidden></div></div>
</div>
<div class="layout">
<div><div class="library bar"><div><strong id="libTitle">中文词库</strong><small id="stats"></small><small id="storage" role="status"></small></div><div class="row"><button id="browse"></button><button id="find" class="primary">搜索全部</button></div></div>
<details id="review" hidden><summary id="reviewCount"></summary><label><input type="checkbox" id="optimize" checked><span id="optLabel"></span></label><div id="reviewList"></div></details>
<div id="groups"></div><div class="hint" id="tip"></div>
<details><summary><span class="no">＋</span><span id="extraSummary">补充要求</span></summary>
<div style="padding:0 20px 15px"><label id="extraLabel">在末尾追加补充内容
<textarea rows="4" id="extra" placeholder="例如：保留参考图五官特征 / Keep the same face as the reference image."></textarea></label></div></details>
<p class="hint" id="footerHint">所有操作都在本机完成。中英文词库独立保存。</p>
</div>
<div class="output" id="output">
<div class="bar top"><div class="row"><h1 id="outTitle">中文提示词</h1><span id="tabBadge" class="tab-badge">人物</span><small id="count"></small></div><button id="expand" class="flat">展开全文</button></div>
<div class="paper" id="paper"></div>
<div class="bar bottom"><small id="status">随选项实时更新</small><div class="row"><button id="preview" aria-controls="paper" aria-expanded="false">预览</button><button id="txt">导出 TXT</button><button id="copy" class="primary"><svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="7" y="6" width="10" height="12" rx="2"/><path d="M4 14H3V2h10v1"/></svg><span id="copyText">复制提示词</span></button></div></div>
</div></div></main>
<div id="notice" role="status"></div>
<dialog id="book" aria-labelledby="bookTitle">
<div class="bar"><strong id="bookTitle"></strong><button id="bookClose" class="flat"></button></div>
<div class="row"><input id="planName" maxlength="80"><button class="primary" id="pin"></button></div>
<div class="row"><button id="pins"></button><button id="historyTab"></button><button id="wipe" class="flat"></button></div>
<div id="records"></div></dialog>
<dialog id="shelf" aria-label="词库">
<div class="bar"><div class="row"><strong id="shelfTitle">中文词库</strong><small id="matches"></small></div><div class="row"><button id="stars" aria-pressed="false">★</button><button id="csv" title="下载当前语言词表，供 Excel 或 WPS 查阅">导出词表</button><button id="done" class="flat">关闭</button></div></div>
<div class="filters">
<input id="query" type="search" placeholder="输入关键词模糊搜索…" aria-label="搜索词条">
<div class="combo inline" id="scopeCombo"><input id="scopeInput" class="combo-input" type="text" autocomplete="off" aria-label="选项范围"><div id="scopeMenu" class="combo-menu" hidden></div></div>
<div class="combo inline" id="catCombo" hidden><input id="catInput" class="combo-input" type="text" autocomplete="off" aria-label="场景分类"><div id="catMenu" class="combo-menu" hidden></div></div>
</div>
<div id="results"></div></dialog>
<script>
'use strict';
const [rawGroups,extraTabs,presets,tags,artStart,presetEnglish] = __DATA__;

// 重组模块顺序：01 画面与构图、02 环境与光线、03 镜头与色彩、04 图片主体（4 个互斥 Tab）
const BASE_MODULES = [
  { id: 'framing', zh: '画面与构图', en: 'Framing & Composition', fields: rawGroups[0][1] },
  { id: 'env',     zh: '环境与光线', en: 'Environment & Lighting', fields: rawGroups[3][1] },
  { id: 'camera',  zh: '镜头与色彩', en: 'Lens & Color', fields: rawGroups[4][1] },
];
const SUBJECT_TABS = [
  {
    id: 'person', zh: '人物', en: 'Person',
    noteZh: '当前主体为「人物」（已合并外貌神态与服装姿势），提示词仅读取当前标签页。',
    noteEn: 'Active subject: Person (appearance, expression, wardrobe & pose merged). Prompt reads this tab only.',
    sections: [
      { zh: '外貌与神态', en: 'Appearance & Expression', fields: rawGroups[1][1] },
      { zh: '服装与姿势', en: 'Wardrobe & Pose', fields: rawGroups[2][1] }
    ]
  },
  {
    id: 'animal', zh: '动物', en: 'Animal',
    noteZh: '当前主体为「动物」，提示词仅读取动物主体及上方 01-03 通用设置。',
    noteEn: 'Active subject: Animal. Prompt reads Animal fields plus modules 01–03 only.',
    sections: [{ zh: '', en: '', fields: extraTabs.animal }]
  },
  {
    id: 'object', zh: '物品', en: 'Object',
    noteZh: '当前主体为「物品」，提示词仅读取物品静物主体及上方 01-03 通用设置。',
    noteEn: 'Active subject: Object. Prompt reads Object fields plus modules 01–03 only.',
    sections: [{ zh: '', en: '', fields: extraTabs.object }]
  },
  {
    id: 'scenery', zh: '场景', en: 'Scenery',
    noteZh: '当前主体为「场景」（纯风光/建筑/空间），提示词仅读取场景主体及上方 01-03 通用设置。',
    noteEn: 'Active subject: Scenery (landscape/architecture/space). Prompt reads Scenery fields plus modules 01–03 only.',
    sections: [{ zh: '', en: '', fields: extraTabs.scenery }]
  }
];

const FIELD_EN = {
  type:'Image Style', ratio:'Aspect Ratio', crop:'Shot Framing', size:'Subject Scale',
  pos:'Subject Position', level:'Camera Height', angle:'Camera Angle', fg:'Foreground', layout:'Composition',
  age:'Age', identity:'Identity', face:'Facial Features', mood:'Presence & Mood', makeup:'Makeup & Skin',
  hair:'Hairstyle', color:'Hair Color', wind:'Hair Motion', expression:'Expression', gaze:'Gaze',
  tilt:'Head Tilt', eyes:'Eye Shape', iris:'Iris Color', skin:'Skin Tone', detail:'Skin Details',
  head_ratio:'Head-to-Body Ratio', body_ratio:'Upper-to-Lower Ratio',
  hat:'Hat', top_wear:'Top / Outfit', bottom_wear:'Bottoms', shoes:'Shoes',
  jewelry:'Jewelry', props:'Accessories & Props', hand:'Hand Gesture', pose:'Body Pose', leg_pose:'Leg Pose',
  scene:'Location', light:'Lighting', time:'Time of Day', season:'Season', weather:'Weather', air:'Atmosphere',
  lens:'Lens Focal Length', aperture:'Aperture & DOF', grade:'Color Grade', texture:'Image Texture', focus:'Focus & Shutter',
  animal_species:'Species', animal_age:'Age & Size', animal_coat:'Coat & Texture', animal_color:'Color & Pattern',
  animal_eye:'Eyes & Expression', animal_action:'Pose & Action', animal_prop:'Accessories & Props', animal_interaction:'Interaction',
  obj_category:'Object Subject', obj_material:'Material & Finish', obj_color:'Color Palette', obj_surface:'Surface & Base',
  obj_placement:'Placement & Styling', obj_detail:'Surface Detail', obj_scale:'Detail Emphasis', obj_use:'Visual Purpose',
  scenery_type:'Scenery Type', scenery_focal:'Focal Point', scenery_layer:'Spatial Depth', scenery_crowd:'Human Presence',
  scenery_arch:'Architecture & Terrain', scenery_scale:'Sense of Scale', scenery_mood:'Scene Mood'
};
const TAG_EN = {
  '海岸与岛屿':'Coast & Islands', '咖啡与餐饮':'Cafés & Dining', '城市街巷':'City Streets',
  '花园与农场':'Gardens & Farms', '摄影棚':'Studio', '山林与荒野':'Mountains & Woods',
  '城市地标':'Landmarks', '交通与旅途':'Transit & Travel', '古建与东方园林':'Heritage & Gardens',
  '夜景与霓虹':'Night & Neon', '居家与日常':'Home & Daily', '异世界荒野':'Otherworldly Wilds',
  '文艺与商业空间':'Art & Retail', '湖泊与河流':'Lakes & Rivers', '科幻与幻想':'Sci-Fi & Fantasy'
};
const PRESET_EN = presetEnglish;
const SENTINEL_EN = {
  '跟随原模板':'Follow template',
  '随景别调整':'Auto (by framing)',
  '居中':'Center of frame',
  '跟随场景':'Follow scene',
  '不指定':'Unspecified',
  '女性 · 不限定地区':'Woman (any region)',
  '不戴帽子':'No hat',
  '扶帽 · 无帽时拨发':'Hold hat / Tuck hair'
};
// 摄影小白提示：焦距 / 光圈 / 对焦与快门
const CAMERA_TIPS = {
  lens: {
    '不指定': ['不限制焦段，交由生图模型按画面类型与景别自动选择最自然的透视。', 'Leaves focal length unspecified so the model picks the most natural perspective for the scene.'],
    '85 mm · 人像': ['经典人像黄金焦段：面部几乎无畸变、虚化奶油般柔美，最适合半身/特写人像与宠物肖像。', 'Classic portrait focal length: flattering facial proportions & creamy bokeh. Ideal for headshots and half-body portraits.'],
    '35 mm · 环境': ['人文故事感焦段：既拍主体又交代环境，最适合街拍、旅行写真、咖啡馆与生活方式记录。', 'Storytelling focal length: balances subject and environment. Great for street, travel, and lifestyle shots.'],
    '50 mm · 标准': ['最接近人眼自然视角：真实耐看、不挑题材，适合日常人像、静物、美食与纪实随拍。', 'Closest to natural human vision: versatile for everyday portraits, food, still-life, and documentary.'],
    '105 mm · 特写': ['特写与微距利器：背景压缩强、脸部更立体，适合情绪大特写、美妆大片与珠宝/花卉细节。', 'Close-up & beauty lens: strong background compression. Great for tight portraits, beauty, and jewelry.'],
    '135 mm · 长焦': ['空气切割机：极强虚化与空间压缩感，能把杂乱背景化为柔美光斑，适合外景人像与远距抓拍。', 'Strong compression & dreamy background separation. Turns busy backgrounds into smooth bokeh for outdoor portraits.'],
    '14 mm · 超广角': ['震撼大广角：极强透视张力与空间纵深，适合宏大风光、建筑室内、星空与酷炫低机位全身。', 'Dramatic ultra-wide perspective: ideal for sweeping landscapes, architecture, interiors, and bold low-angle shots.'],
    '16 mm · 鱼眼': ['夸张桶形畸变：充满趣味与视觉冲击力，适合滑板街头、潮流大片、搞笑宠物大头照。', 'Exaggerated curved distortion: fun and punchy for street skate, avant-garde fashion, and playful pet close-ups.'],
    '18 mm · 超广角': ['开阔风景与室内焦段：能收纳更多环境元素，适合狭小室内空间、宏伟建筑与旅拍大场景。', 'Expansive field of view: fits tight interiors, grand architecture, and wide travel scenery.'],
    '20 mm · 广角': ['星空与风光常用广角：透视夸张但边缘可控，适合大场景风光、建筑仰拍与电影感环境人像。', 'Great for landscapes, astrophotography, dramatic architecture, and cinematic environmental shots.'],
    '24 mm · 广角': ['经典环境广角：画面张力强、显腿长，适合风光建筑、大气全身旅拍与纪实故事。', 'Classic wide-angle: strong spatial depth and dynamic framing for landscapes, architecture, and full-body travel shots.'],
    '28 mm · 街拍': ['经典扫街焦段（如理光 GR）：临场感极强，适合城市人文抓拍、日常纪实与自然生活感人像。', 'Iconic street-photography focal length: immersive presence for candid city scenes and documentary portraits.'],
    '32 mm · 电影': ['电影叙事常用焦段：略宽于 35mm，画面呼吸感强，适合电影剧照感与双人/场景互动。', 'Cinema storytelling focal length: slightly wider than 35mm, ideal for film stills and narrative scenes.'],
    '40 mm · 饼干镜头': ['介于 35mm 与 50mm 的全能视角：轻快自然，适合日常扫街、探店静物与轻松随拍。', 'Balanced between 35mm and 50mm: effortless everyday perspective for street, cafés, and casual portraits.'],
    '45 mm · 标准': ['中画幅等效标准视角：透视极其平直自然，适合高级商业人像、静物与静谧空间摄影。', 'Ultra-natural standard perspective: ideal for editorial portraits, still-life, and serene interiors.'],
    '55 mm · 标准': ['略带压缩感的标准焦段：比 50mm 更突出主体，适合半身人像、产品静物与宠物特写。', 'Slightly tighter standard view: isolates the subject cleanly for half-body portraits and product shots.'],
    '58 mm · 旋焦': ['复古梦幻旋转散景：背景光斑呈涡旋状，极适合复古森系人像、花丛写真与情绪大片。', 'Vintage swirly bokeh look: creates dreamy, painterly backgrounds for floral and retro portraits.'],
    '65 mm · 电影': ['电影中景特写焦段：人物情绪饱满且保留环境质感，适合剧照风对话镜头与质感人像。', 'Cinematic medium close-up focal length: intimate emotion while keeping environmental texture.'],
    '70 mm · 中焦': ['轻巧中焦段：自然修饰脸型，适合室内半身人像、咖啡馆静物与日常宠物抓拍。', 'Flattering short telephoto: great for indoor half-body portraits, tabletop objects, and pets.'],
    '75 mm · 经典人像': ['旁轴经典人像焦段：兼具 50mm 的氛围与 85mm 的虚化，适合文艺胶片人像与街角特写。', 'Classic rangefinder portrait length: blends 50mm context with 85mm separation for film-style portraits.'],
    '90 mm · 移轴': ['精准控制焦平面：可拍出精致微缩模型感或极度锐利的商业产品/建筑摄影。', 'Selective focus-plane control: ideal for miniature diorama effects, precision product shots, and architecture.'],
    '100 mm · 微距': ['细节放大神器：适合珠宝、手表、化妆品、美食纹理、昆虫花卉与眼部/唇部超微距。', 'True macro detail lens: perfect for jewelry, watches, skincare textures, flowers, and extreme close-ups.'],
    '120 mm · 中长焦': ['高级棚拍与特写焦段：几乎零透视变形，适合商业美妆、精致静物与杂志封面特写。', 'Studio beauty & editorial staple: zero facial distortion for high-end portraits and still-life.'],
    '180 mm · 长焦': ['强烈空间压缩：拉近远景建筑或山峦，适合落日剪影、远景人像与野生动物拍摄。', 'Heavy telephoto compression: brings distant mountains or cityscapes close for dramatic portraits and wildlife.'],
    '200 mm · 长焦': ['远摄压缩利器：背景彻底虚化，适合运动抓拍、舞台剧照、野生动物与大片感外景人像。', 'Long telephoto reach: melts backgrounds completely for sports, stage, wildlife, and dramatic outdoor portraits.'],
    '300 mm · 超长焦': ['打鸟与野生动物专属：极远距离拉近主体与超强背景虚化，适合猛兽、飞鸟、赛场与月亮。', 'Super-telephoto reach: essential for distant wildlife, birds in flight, sports action, and celestial shots.'],
    '变形宽银幕镜头': ['好莱坞电影质感：标志性椭圆光斑与水平拉丝炫光，最适合赛博夜景、电影剧照与宽屏大片。', 'Hollywood cinema look: signature oval bokeh and horizontal flares, ideal for neon nights and widescreen stills.'],
    '柔焦人像镜头': ['自带柔美朦胧光晕：高光微微溢散、自带磨皮氛围，适合复古浪漫、梦幻仙气人像。', 'Built-in dreamy glow: gentle highlight bloom for romantic, ethereal, and vintage portraits.'],
    '复古手动镜头': ['柔和反差与轻微暗角：充满胶片老镜味道，适合港风、法式复古与怀旧情绪写真。', 'Classic character with gentle contrast and edge softness: ideal for nostalgic, retro, and film looks.'],
    '针孔相机': ['柔和朦胧暗角与无限景深：充满实验艺术与时光沉淀感，适合诗意风光与概念艺术照。', 'Soft dreamy vignette and deep focus: poetic lo-fi aesthetic for fine-art scenery and conceptual shots.'],
    '手机主摄': ['自然真实的日常抓拍感：景深较深、临场感强，适合生活朋友圈、探店随拍与纪实自拍。', 'Authentic everyday smartphone look: deeper focus and candid immediacy for casual lifestyle shots.']
  },
  aperture: {
    '不指定': ['不限制光圈，交由画面风格与主体自动决定最自然的景深虚化程度。', 'Leaves aperture unspecified so depth of field adapts naturally to the scene.'],
    'f/2.0 · 浅景深': ['新手最稳大光圈：主体清晰锐利、背景柔和虚化，不易跑焦，人像与静物通吃。', 'Sweet-spot wide aperture: sharp subject with pleasing background blur. Safe, versatile choice for portraits & objects.'],
    'f/1.4 · 柔化背景': ['经典奶油虚化：主体极其突出、暗光表现好，适合人像特写、夜景散景光斑与宠物眼神。', 'Creamy bokeh & low-light strength: isolates subject dramatically for portraits, night bokeh, and pets.'],
    'f/2.8 · 柔和层次': ['兼顾虚化与细节：背景轮廓隐约可见、不会糊成一片，适合环境人像、双人合照与美食静物。', 'Balanced blur with recognizable context: ideal for environmental portraits, couples, and food styling.'],
    'f/4 · 环境可辨': ['清晰交代背景故事：人物与周边环境都自然可读，适合旅行打卡、建筑搭配人像与商业产品。', 'Clear environmental storytelling: keeps background details readable for travel, street, and product shots.'],
    'f/8 · 深景深': ['风光与棚拍黄金光圈：画质最锐利、前后景均清晰，最适合风景大片、建筑空间与电商产品图。', 'Peak sharpness & deep focus: gold standard for landscapes, architecture, interiors, and studio product shots.'],
    'f/0.95 · 极浅': ['极致梦幻极浅景深：焦点薄如蝉翼、背景彻底融化，适合极暗夜景与超梦幻艺术特写。', 'Razor-thin focus plane: melts the background into pure dreamlike wash for artistic close-ups and night shots.'],
    'f/1.2 · 极浅': ['顶级虚化与空气感：背景极其柔润、夜拍光斑迷人，适合情绪人像特写与氛围静物。', 'Ultra-creamy separation and lush bokeh: ideal for moody portrait close-ups and atmospheric night scenes.'],
    'f/1.8 · 浅景深': ['高性价比人像大光圈：虚化自然柔美，适合日常人像、咖啡馆静物与室内暗光拍摄。', 'Clean natural background blur: great everyday choice for portraits, cafés, and indoor low light.'],
    'f/2.2 · 浅景深': ['略收一点更锐利：比 f/1.8 边缘画质更好，适合半身人像与精细宠物毛发刻画。', 'Slightly stopped down for crisp micro-detail while keeping soft separation for portraits and pets.'],
    'f/2.5 · 浅景深': ['自然柔和过渡：焦内扎实、焦外柔和，适合日常写真、时尚街拍与桌面静物。', 'Crisp focus with gentle falloff: great for editorial street fashion and tabletop still-life.'],
    'f/3.2 · 适度虚化': ['清晰与虚化的优雅平衡：适合全身人像、宠物奔跑与多件物品组合陈列。', 'Graceful balance of sharpness and blur: great for full-body portraits, moving pets, and grouped objects.'],
    'f/3.5 · 适度虚化': ['自然环境层次：主体突出且能看清街景或室内陈设，适合纪实旅行与生活方式摄影。', 'Natural depth keeping surroundings legible: ideal for travel documentary and lifestyle scenes.'],
    'f/4.5 · 中等景深': ['稳妥的多人/全身光圈：不易出现局部模糊，适合合影、穿搭全身照与静物套装。', 'Reliable depth for full-body fashion, small groups, and multi-item still-life setups.'],
    'f/5.6 · 环境层次': ['棚拍与街拍常用：全身上下及服装纹理都清晰锐利，背景保持自然层次。', 'Popular for studio fashion and street shots: keeps full outfits and textures crisp with clean context.'],
    'f/6.3 · 较深景深': ['城市街景与旅拍好帮手：建筑线条与远景开始变得清晰，适合城市人文与半身旅拍。', 'Great for urban street scenes and travel where architectural background detail matters.'],
    'f/7.1 · 较深景深': ['接近最佳画质区间：适合中远景风光、室内空间与细节丰富的商业静物。', 'Near-peak lens sharpness: ideal for scenic views, interiors, and detailed commercial objects.'],
    'f/9 · 深景深': ['风光与棚拍常用：从前景到背景过渡扎实清晰，适合自然风光、建筑外观与高级产品图。', 'Crisp front-to-back detail for landscapes, architecture, and high-end studio product work.'],
    'f/11 · 深景深': ['大风光与建筑首选：远山近水皆清晰锐利，非常适合纯场景风光、城市天际线与宏大室内。', 'Landscape & architecture favorite: keeps near foreground and distant horizon sharp together.'],
    'f/16 · 深景深': ['极致全景清晰（可出星芒）：点光源会出现漂亮星芒，适合日出日落、城市夜景与广角风光。', 'Maximum scene sharpness + natural sunburst/starburst effects on bright lights and sunsets.'],
    'f/22 · 极深景深': ['微距与长曝光专用：获得最大景深并降低进光量，适合慢门丝滑流水与超近微距全景清晰。', 'Extreme depth of field and slower shutter speeds: ideal for silky long-exposure waterfalls and deep macro.']
  },
  focus: {
    '不指定': ['交由画面风格与光圈自动决定最自然的对焦与快门表现。', 'Lets the style and aperture determine the most natural focus and shutter behavior automatically.'],
    '近眼对焦': ['人像/宠物特写铁律：死死锁住离镜头更近的那只眼睛，眼神立刻有神抓人。', 'Golden rule of portraits & pets: locks razor-sharp focus onto the nearer eye for instant life.'],
    '双眼对焦': ['正面人像/美妆首选：确保双眼同样清晰锐利，适合正面肖像、证件照与对称构图。', 'Best for front-facing portraits and beauty shots so both eyes stay equally crisp.'],
    '睫毛细节': ['超近景美妆大片：突出根根分明的睫毛与细腻眼妆质感，极富精致感。', 'Ultra-tight beauty emphasis: resolves individual lashes and fine eye detail.'],
    '嘴唇对焦': ['口红广告与氛围特写：焦点落在唇部纹理与光泽上，其余柔和虚化，充满故事张力。', 'Ideal for lipstick campaigns and moody close-ups focusing on lip texture and shine.'],
    '发丝对焦': ['逆光氛围感必选：清晰刻画被阳光点亮的飘逸发丝，适合背影、侧颜与微风写真。', 'Great for backlit hair rim-light, windswept strands, and atmospheric profile shots.'],
    '饰品对焦': ['珠宝/腕表/穿搭局部：聚焦耳环、项链、戒指或腕表，人物退居柔美背景。', 'Highlights jewelry, watches, or accessories sharply while softening the surrounding subject.'],
    '手部对焦': ['情绪与细节叙事：聚焦端咖啡、握花、拨发或拿物品的手部动作，充满电影细腻感。', 'Narrative detail shot: focuses on hands holding objects or gesturing for cinematic intimacy.'],
    '前景对焦': ['电影感虚实反差：前景花叶、雨滴或门框清晰，主体朦胧虚化，极具诗意氛围。', 'Poetic cinematic inversion: sharp foreground (leaves, raindrops) with a softly blurred subject.'],
    '人物剪影': ['日落/逆光大片：压暗主体轮廓、突出绚丽天空或光影线条，高级且充满想象空间。', 'Dramatic sunset/backlit look: crisp dark silhouette against glowing skies or rim light.'],
    '高速凝固': ['抓拍动态瞬间：定格奔跑、跳跃、飞鸟、裙摆飞扬，画面干净利落毫不拖泥带水。', 'Freezes fast motion cleanly: ideal for running, jumping, birds in flight, and flowing fabrics.'],
    '追随摇拍': ['速度与动感大片：主体清晰、背景拉出横向速度线，最适合奔跑、骑行、赛车与宠物冲刺。', 'Dynamic speed effect: subject stays sharp while background streaks sideways (running, cycling, cars).'],
    '慢门拖影': ['时间流动的艺术：让海浪如丝、瀑布如雾、行人化作虚影，极适合风光与情绪街拍。', 'Artistic motion blur: turns waterfalls silky, clouds streaky, and crowds ethereal.'],
    '静中有动': ['电影感人群大片：主体定格清晰，周围穿梭的行人或车流模糊流动，突出孤独与故事感。', 'Cinematic stillness in chaos: sharp subject surrounded by motion-blurred crowds or traffic.'],
    '长曝光光绘': ['城市夜景必拍：把车灯或手持光源拉成绚丽光轨，适合雨夜街头、立交桥与赛博夜景。', 'Night photography staple: turns traffic headlights or sparklers into glowing light trails.'],
    '频闪定格': ['前卫时尚/运动创意：同一画面记录连续多个动作残影，充满节奏感与艺术张力。', 'Creative editorial/sports effect: captures multiple sequential phases of motion in one frame.'],
    '水滴凝固': ['清凉广告级大片：将飞溅水花、雨滴、喷雾颗粒清晰定格在空中，适合饮品/护肤/宠物戏水。', 'Crisp commercial splash look: freezes airborne water droplets, rain, and drink splashes.'],
    '选择性柔焦': ['复古梦幻柔焦：画面中心清晰、四周自然柔化发散，适合童话、花田与怀旧胶片人像。', 'Dreamy vintage feel: sharp center with softly glowing, feathered edges for romantic portraits.']
  }
};
const UI = {
  zh: {
    docTitle:'视觉提示词 · XunSense', brandSub:'视觉提示词 · V3.3', reset:'重置当前', save:'导出方案 JSON',
    presetsTitle:'镜头预设', morePresets:'更多预设', preview:'预览',hidePreview:'收起', libTitle:'中文词库',
    browse:n=>'场景分类 · '+n, find:'搜索全部', extraSummary:'补充要求', extraLabel:'在末尾追加补充内容',
    extraPlaceholder:'例如：保留参考图五官特征，画面通透自然。',
    footerHint:'中英文词库独立保存。切换语言会清空手改段落，缺少对应词条的选项将变为「不指定」。',
    outTitle:'中文提示词', subjectModule:'图片主体', expand:'展开全文', collapse:'收起全文', statusLive:'随选项实时更新',
    statusManual:n=>n+' 段手动编辑', txt:'导出 TXT', copy:'复制提示词', shelfTitle:'中文词库',
    csv:'导出中文词表', done:'关闭', queryPlaceholder:'输入中文关键词模糊搜索…',
    allFields:'全部选项', allScenes:'全部场景', stats:(f,c)=>f+' 个选项 · '+c.toLocaleString('en-US')+' 个中文词条',
    itemsCount:n=>n+' 项', tabsCount:'4 类主体', lookupBtn:n=>'查找 '+n,
    chars:n=>n+' 字', words:n=>n+' 词', manualTag:'手动',
    restore:'还原', cancel:'取消', apply:'应用', edit:'编辑', customTag:'自定义',
    addTerm:t=>`＋ 添加「${t}」到中文词库`, addedTerm:t=>`已添加到中文词库并选用「${t}」`,
    removedTerm:t=>`已从词库移除「${t}」`, confirmDelete:t=>`确定从自定义词库中移除「${t}」吗？`,
    noMatch:'没有匹配的中文词条，可直接输入并点击上方添加。', noModalMatch:'没有匹配的中文词条，试试更短的关键词或切换分类。',
    matchesCount:n=>n+' 个结果', selected:'✓ 已选', showMore:n=>'继续显示 · 还剩 '+n+' 项',
    selectedNotice:t=>'已选用「'+t+'」', copyDone:'已复制完整提示词',
    editEmpty:'请填写段落内容，或取消编辑',
    finishEdit:'请先应用或取消正在编辑的段落', confirmRestore:'用当前选项生成的内容替换这一段？',
    confirmReplace:'重置通用设置、当前主体与手写内容？其他主体的选项会保留。',
    confirmStale:list=>'以下手动段落会按新选项重新生成，继续吗？\n'+list,
    searchPlaceholder:'输入搜索或添加词条…', crossLangPrefix:'[英文词条] ',
    csvHeaders:['模块','选项','场景分类','中文词条','来源','字段'],
    sourceBuiltin:'内置', sourceCustom:'自定义', extraHeading:'补充要求'
  },
  en: {
    docTitle:'Visual Prompt · XunSense', brandSub:'Visual Prompt · V3.3', reset:'Reset', save:'Export JSON',
    presetsTitle:'Camera Presets', morePresets:'More Presets', preview:'Preview',hidePreview:'Hide', libTitle:'English Vocabulary',
    browse:n=>'Scenes · '+n, find:'Search All', extraSummary:'Additional Notes', extraLabel:'Append custom notes at the end',
    extraPlaceholder:'e.g. Keep the same face as the reference image.',
    footerHint:'Vocabularies are separate. Switching languages clears paragraph edits and sets unmatched selections to Unspecified.',
    outTitle:'English Prompt', subjectModule:'Main Subject', expand:'Expand All', collapse:'Collapse', statusLive:'Updates in real time',
    statusManual:n=>n+' manually edited', txt:'Export TXT', copy:'Copy Prompt', shelfTitle:'English Vocabulary',
    csv:'Export English CSV', done:'Close', queryPlaceholder:'Fuzzy search English terms…',
    allFields:'All Fields', allScenes:'All Scenes', stats:(f,c)=>f+' fields · '+c.toLocaleString('en-US')+' English terms',
    itemsCount:n=>n+' fields', tabsCount:'4 subjects', lookupBtn:n=>'Browse '+n,
    chars:n=>n+' chars', words:n=>n+' words', manualTag:'Edited',
    restore:'Restore', cancel:'Cancel', apply:'Apply', edit:'Edit', customTag:'Custom',
    addTerm:t=>`＋ Add "${t}" to English vocabulary`, addedTerm:t=>`Added "${t}" to English vocabulary & selected`,
    removedTerm:t=>`Removed "${t}" from vocabulary`, confirmDelete:t=>`Remove "${t}" from custom vocabulary?`,
    noMatch:'No matching English terms. Press Enter or click above to add.', noModalMatch:'No matching English terms. Try shorter keywords or another category.',
    matchesCount:n=>n+' results', selected:'✓ Selected', showMore:n=>'Show more · '+n+' left',
    selectedNotice:t=>'Selected "'+t+'"', copyDone:'Prompt copied to clipboard',
    editEmpty:'Please enter content or cancel editing',
    finishEdit:'Please apply or cancel the active paragraph edit first', confirmRestore:'Replace this section with generated content?',
    confirmReplace:'Reset common settings and this subject’s selections and edits? Other subject selections will be kept.',
    confirmStale:list=>'These manually edited sections will regenerate:\n'+list,
    searchPlaceholder:'Type to search or add…', crossLangPrefix:'[ZH term] ',
    csvHeaders:['Group','Field','Scene Category','English Term','Source','Field Key'],
    sourceBuiltin:'Built-in', sourceCustom:'Custom', extraHeading:'Additional Notes'
  }
};

// 汇总所有字段元数据（01-03 + 04 全部 4 个 Tab）
const allFieldDefs = [];
const fieldTabMap = {}; // key -> tabId (if inside 04)
BASE_MODULES.forEach(m => m.fields.forEach(([k, zh, opts]) => allFieldDefs.push({ key: k, zh, opts, modZh: m.zh, modEn: m.en, tab: null })));
SUBJECT_TABS.forEach(tab => tab.sections.forEach(sec => sec.fields.forEach(([k, zh, opts]) => {
  allFieldDefs.push({ key: k, zh, opts, modZh: '图片主体 · ' + tab.zh, modEn: 'Subject · ' + tab.en, tab: tab.id });
  fieldTabMap[k] = tab.id;
})));

const builtinCounts = Object.fromEntries(allFieldDefs.map(d => [d.key, d.opts.length]));
const fields = Object.fromEntries(allFieldDefs.map(d => [d.key, d.opts.map(r => [...r])]));
const fieldZhNames = Object.fromEntries(allFieldDefs.map(d => [d.key, d.zh]));
const $ = id => document.getElementById(id);
const initial = () => ({...Object.fromEntries(Object.keys(fields).map(k=>[k,0])),...presets['自然写实']});
const LOCAL_KEY = 'xunsense_custom_vocab_v1';
const LANG_KEY = 'xunsense_ui_lang_v1';
const HAS_API = __HAS_API__;

let lang='zh';
try{if(localStorage.getItem(LANG_KEY)==='en')lang='en';}catch{}
let activeTab = 'person';
let state = initial(), overrides = {}, extra = '', draft = null, expanded = false, timer;
let customMeta = {}; // key -> Map(index -> {id, lang, text})
let openCombo = null;
const combos = {}; // key -> {input, menu, findBtn, labelEl, activeIdx, items}

// Modal filter states (custom dropdowns, no native <select>)
let scopeVal = '', catVal = '', selectedPresetKey = '';

function T(k, ...args){ const v = UI[lang][k]; return typeof v === 'function' ? v(...args) : v; }
function fieldLabel(k, zh){ return lang === 'en' ? (FIELD_EN[k] || zh) : zh; }
function tagLabel(zh){ return lang === 'en' ? (TAG_EN[zh] || zh) : zh; }
function presetLabel(zh){ return lang === 'en' ? (PRESET_EN[zh] || zh) : zh; }
function tabLabel(tabId){ const t = SUBJECT_TABS.find(x => x.id === tabId); return t ? (lang === 'en' ? t.en : t.zh) : ''; }
function isCustom(k, idx){ return idx >= builtinCounts[k]; }
function getCustomInfo(k, idx){ return customMeta[k]?.get(idx) || null; }

function getOptionLabel(k, idx, targetLang = lang){
  const row = fields[k]?.[idx];
  if(!row) return '';
  if(isCustom(k, idx)){
    const info = getCustomInfo(k, idx);
    if(!info) return '';
    return info.lang === targetLang ? info.text : '';
  }
  if(targetLang === 'zh') return (row[0] || '').trim();
  if(k === 'hair'){ const h = ((row[1] || '') + (row[2] || '')).trim(); return h || SENTINEL_EN[row[0]] || ''; }
  if(row[1] && row[1] !== 'auto') return row[1].trim();
  return SENTINEL_EN[row[0]] || '';
}

function getAnyLabel(k, idx){
  const primary = getOptionLabel(k, idx, lang);
  return {text:primary || getOptionLabel(k,0,lang),crossLang:false};
}

function getLangOptions(k, targetLang = lang){
  const list = [];
  const arr = fields[k] || [];
  for(let i = 0; i < arr.length; i++){
    const text = getOptionLabel(k, i, targetLang);
    if(text) list.push({ index: i, text, custom: isCustom(k, i), info: getCustomInfo(k, i) });
  }
  return list;
}

function fuzzyScore(text, query){
  const q = query.trim().toLowerCase();
  if(!q) return 1;
  const t = text.toLowerCase();
  if(t === q) return 1000;
  if(t.startsWith(q)) return 800;
  const idx = t.indexOf(q);
  if(idx !== -1) return 600 - idx;
  const tokens = q.split(/\s+/).filter(Boolean);
  if(tokens.length > 1 && tokens.every(tok => t.includes(tok))) return 450;
  let qi = 0, streak = 0, bonus = 0;
  for(let ti = 0; ti < t.length && qi < q.length; ti++){
    if(t[ti] === q[qi]){ qi++; streak++; bonus += streak * 3; }
    else { streak = 0; }
  }
  return qi === q.length ? 100 + bonus - (t.length - q.length) * 0.2 : 0;
}

function choice(k, i = 1){
  const row = fields[k][state[k]];
  return row && row[i] !== undefined ? row[i] : '';
}

// 中文模式下获取语义化值（若为“不指定/跟随场景/跟随原模板/随景别调整”则返回空串）
const ZH_EMPTY = new Set(['不指定', '跟随场景', '跟随原模板', '随景别调整']);
function zhVal(k){
  const lbl = genericValue(k,state[k],false,getOptionLabel(k,state[k],'zh'));
  return ZH_EMPTY.has(lbl) ? '' : lbl;
}
function enVal(k){
  const idx = state[k];
  if(isCustom(k, idx)){
    const info = getCustomInfo(k, idx);
    return info?.lang==='en'?info.text:'';
  }
  return genericValue(k,idx,true,choice(k,1));
}

function makeCustomRow(k, text){
  if(k === 'crop') return [text, text, '', 'two-thirds'];
  if(k === 'pos') return [text, text, ''];
  if(k === 'angle') return [text, text, text, text];
  if(k === 'hat') return [text, text, text, 'brim'];
  if(k === 'pose') return [text, text, ''];
  if(k === 'scene') return [text, text, 'the background', '', 'a clean foreground', 5, 3];
  if(k === 'aperture') return [text, text, ''];
  return [text, text];
}

function appendCustomLocal(item){
  const k = item.field;
  if(!fields[k]) return -1;
  if(!customMeta[k]) customMeta[k] = new Map();
  for(const [idx, info] of customMeta[k].entries()){
    if(info.lang === item.lang && info.text.toLowerCase() === item.text.toLowerCase()) return idx;
  }
  const idx = fields[k].length;
  fields[k].push(makeCustomRow(k, item.text));
  customMeta[k].set(idx, { id: item.id, lang: item.lang, text: item.text });
  return idx;
}

let vocabReady=false, writing=false, temporaryVocab=false;
function storeNotice(failure=''){
  const el=$('storage');
  if(!failure && temporaryVocab) failure=lang==='zh'?
    '浏览器存储受限，新词条仅在本次打开期间有效。':'Storage blocked. New terms last only until you close or reload this page.';
  el.textContent=failure || (lang==='zh'?
     (HAS_API?'词库已连接 · 本机文件':'离线词库 · 当前浏览器'):
     (HAS_API?'Connected · local file':'Offline · browser storage'));
  el.classList.toggle('error',!!failure);
}
function localRows(){
  return Object.entries(customMeta).flatMap(([field,entries])=>
    Array.from(entries.values(), item=>({field,...item})));
}
async function requestVocab(method, payload){
  const res=await fetch('/api/vocab',{method,cache:'no-store',
    ...(payload?{headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}:{})});
  if(!res.ok)throw Error('HTTP '+res.status);
  return await res.json();
}
function validTerm(item){
  return item && Object.prototype.hasOwnProperty.call(fields,item.field) && ['zh','en'].includes(item.lang) &&
    typeof item.text==='string' && item.text.trim() && typeof item.id==='string' && item.id;
}
function storageError(){
  storeNotice(HAS_API ?
    (lang==='zh'?'词库读取失败，已暂停写入。请检查服务和词库文件。':'Writes paused. Check the service and vocabulary file.') :
    (lang==='zh'?'浏览器词库数据异常，已暂停写入。':'Invalid browser vocabulary. Writes paused.'));
}
async function loadCustomVocab(){
  try{
    let rows;
    if(HAS_API){
      rows=(await requestVocab('GET')).items;
    }else{
      // Embedded pages may lack storage access. Never overwrite unreadable or invalid data.
      let saved;
      try{ saved=localStorage.getItem(LOCAL_KEY); }catch{ temporaryVocab=true; }
      rows=JSON.parse(saved ?? '[]');
    }
    if(!Array.isArray(rows)||!rows.every(validTerm))throw Error('Invalid vocabulary');
    rows.forEach(appendCustomLocal);
    vocabReady=true;
    storeNotice();
  }catch{storageError();}
}
async function writeTerm(task){
  if(!ready())return;
  if(writing){notify(lang==='zh'?'正在写入，请稍后重试。':'Another change is being saved. Please retry.');return;}
  if(!vocabReady){storageError();return;}
  writing=true;
  try{
    await task();
    storeNotice();
  }catch{
    const msg=HAS_API ?
      (lang==='zh'?'词库写入未确认，请检查服务后刷新。':'Write not confirmed. Check the service and reload.') :
      (lang==='zh'?'保存失败，请检查浏览器存储权限和剩余空间。':'Save failed. Check browser storage permissions and space.');
    storeNotice(msg);notify(msg);
  }finally{writing=false;}
}
async function addCustomOption(k, targetLang, rawText){
  const text=rawText.trim();
  if(!text||targetLang!==lang)return;
  const existing=getLangOptions(k).find(o=>o.text.toLowerCase()===text.toLowerCase());
  if(existing){change(k,existing.index);return;}
  const before=state[k],tab=activeTab;
  await writeTerm(async()=>{
    let item;
    if(HAS_API){
      item=(await requestVocab('POST',{field:k,lang:targetLang,text})).item;
      if(!validTerm(item)||item.field!==k||item.lang!==targetLang)throw Error('Invalid response');
    }else{
      item={id:'c_'+Date.now()+'_'+Math.random().toString(36).slice(2),field:k,lang:targetLang,text};
      if(!temporaryVocab)localStorage.setItem(LOCAL_KEY,JSON.stringify([...localRows(),item]));
    }
    const idx=appendCustomLocal(item);
    updateStatsAndScope();
    const selected=lang===targetLang&&activeTab===tab&&before===state[k]&&draft===null&&await change(k,idx);
    if(temporaryVocab){notify($('storage').textContent);return;}
    notify(selected?T('addedTerm',text):(lang==='zh'?'词条已保存，未更改当前选择。':'Saved without changing selection.'));
  });
}
async function deleteCustomOption(k, idx){
  const info=getCustomInfo(k,idx);
  if(!info||!ready()||!(await askUser(T('confirmDelete',info.text))))return;
  closeAnyCombo();
  await writeTerm(async()=>{
    if(HAS_API){
      const data=await requestVocab('DELETE',{id:info.id});
      if(data.ok!==true)throw Error('Not deleted');
    }else if(!temporaryVocab){
      localStorage.setItem(LOCAL_KEY,JSON.stringify(localRows().filter(item=>item.id!==info.id)));
    }
    closeAnyCombo();
    fields[k].splice(idx,1);
    customMeta[k].delete(idx);
    customMeta[k]=new Map(Array.from(customMeta[k],([i,x])=>[i>idx?i-1:i,x]));
    if(state[k]===idx)state[k]=0;
    else if(state[k]>idx)state[k]--;
    updateStatsAndScope();
    if(draft===null)refresh();
    if(shelf.open)displayMatches();
    notify(T('removedTerm',info.text));
  });
}

// 01 和 03 是公共设置。非人物主体将原有的人像景别解释为对应的取景范围。
const genericCrops={
 '膝上 · 牛仔镜头':['中近景','medium close shot'],
 '腰部以上':['中景取景','medium framing'],
 '胸部以上':['近景取景','close framing'],
 '头肩特写':['主体特写','a tight close-up of the focal point'],
 '全身':['完整取景','show the complete subject in its surroundings'],
 '大腿中部':['中景偏近','a medium shot with a tighter crop'],
 '小腿中部':['中远景取景','a medium wide composition'],
 '胯部以上':['中景偏宽','a slightly wider medium shot'],
 '锁骨以上':['紧凑近景','tight close framing'],
 '环境远景':['环境远景','wide environmental shot'],
 '大远景':['大远景','extreme wide view'],
 '面部特写':['细节特写','detail close-up'],
 '眼部大特写':['局部大特写','extreme detail close-up']
};
function genericValue(k,idx,en,value){
  if(activeTab==='person'||!idx||isCustom(k,idx)||!value)return value;
  const name=fields[k][idx][0],pair=(a,b)=>en?b:a;
  if(k==='crop'&&genericCrops[name]){
    if(activeTab==='animal'&&['面部特写','眼部大特写'].includes(name))return en?(name==='面部特写'?'close-up of the animal’s face':'extreme close-up of the animal’s eyes'):name;
    return genericCrops[name][en?1:0];
  }
  if(k==='grade'&&en)return value.replace(' and realistic skin tones','').replace('natural skin tones and ','').replace('amber skin tones','amber highlights');
  if(k==='type'){
    if(name==='写实杂志人像')return pair('写实杂志摄影','a photorealistic editorial photograph');
    return en?value.replace(/\bportraits?\b/gi,'image').replace(/\bher\b/g,'the subject'):
      value.replace(/人像|人物/g,'摄影').replace('肖像','摄影');
  }
  if(k==='lens')return en?value.replace(/portrait /gi,''):value.replace(' · 人像',' · 中长焦').replace(' · 经典人像',' · 中长焦').replace('人像镜头','镜头');
  if(k==='level'&&name==='肩部平视')return pair('水平视角','level camera');
  if(k==='angle'&&en)return value.replace(/from her /g,'from the ');
  if(k==='focus'&&activeTab!=='animal'&&['近眼对焦','双眼对焦','睫毛细节','嘴唇对焦','发丝对焦','手部对焦','饰品对焦'].includes(name))return pair('主体细节对焦','Focus on the primary detail');
  if(k==='focus'&&name==='人物剪影')return pair('主体剪影','Render a clean silhouette');
  if(k==='layout'&&name==='视线留白')return pair('主体一侧留白','Leave negative space beside the visual anchor');
  if(k==='layout'||k==='focus')return en?value.replace(/her face/gi,'the focal point').replace(/\bher\b/g,'the subject').replace(/the figure/g,'the main subject'):value;
  if(k==='animal_interaction'&&name==='独立特写'&&state.crop)return pair('单独入镜','framed as a solo subject');
  return value;
}
function placementConflict(){
  if(activeTab!=='object'||!state.pos)return false;
  const placement=zhRaw('obj_placement');
  return (placement==='居中端正陈列'&&zhRaw('pos')!=='居中')||
         (placement==='三分线偏置留白'&&!['右侧三分线','左侧三分线'].includes(zhRaw('pos')));
}
function placement(en){
  if(!placementConflict())return en?enVal('obj_placement'):zhVal('obj_placement');
  return zhRaw('obj_placement')==='居中端正陈列'?(en?'arranged upright':'端正陈列'):(en?'with negative space':'留白陈列');
}
function handZh(){
  if(hiddenHand(state))return '';
  if(zhRaw('hand')!=='扶帽 · 无帽时拨发')return zhVal('hand');
  if(!state.hat||zhRaw('hat')==='不戴帽子')return '右手轻轻将碎发拨至耳后';
  return /帽|斗笠/.test(zhVal('hat'))?'右手轻扶帽檐':'右手轻扶头饰';
}

function zhRaw(k){ return (!isCustom(k, state[k]) && fields[k][state[k]]) ? fields[k][state[k]][0] : ''; }

function hiddenHand(s){
  if(isCustom('crop',s.crop)||isCustom('hand',s.hand))return false;
  const cropName = fields.crop[s.crop]?.[0] || '';
  if(['面部特写','眼部大特写'].includes(cropName))return true;
  if(!['腰部以上','胸部以上','头肩特写','锁骨以上'].includes(cropName))return false;
  const phrase=fields.hand[s.hand]?.[1] || '';
  if(['头肩特写','锁骨以上'].includes(cropName)&&/cup|bouquet|chest|arms|book|letter|phone/.test(phrase))return true;
  return /sides|waist|behind her back|suitcase|skirt|tote|pocket|fists/.test(phrase);
}

function adaptPronouns(text, isMale){
  if(!isMale && !state.identity){
    return text.replace(/\b(Place|crops|Frame|Show|Pan with|toward)\s+her\b/g,'$1 the subject')
      .replace(/\bShe\b/g,'The subject').replace(/\bshe\b/g,'the subject')
      .replace(/\bHer\b/g,'Their').replace(/\bher\b/g,'their');
  }
  if(!isMale) return text;
  return text
    .replace(/\bwoman\b/g, 'man')
    .replace(/\bWoman\b/g, 'Man')
    .replace(/\bShe\b/g, 'He')
    .replace(/\bshe\b/g, 'he')
    .replace(/\bHer\b/g, 'His')
    .replace(/\b(Place|crops|Frame|Show|Pan with|toward)\s+her\b/g, '$1 him')
    .replace(/\bher\b/g, 'his');
}

// ================= 英文提示词生成（按当前激活 Tab 互斥生成，全面兼容「不指定」） =================
function generateEnSections(){
  const s=state, v=choice;
  const sceneName = zhRaw('scene'), cropName = zhRaw('crop'), posName = zhRaw('pos');
  const angleName = zhRaw('angle'), gazeName = zhRaw('gaze'), hatName = zhRaw('hat');
  const handName = zhRaw('hand'), lightName = zhRaw('light'), lensName = zhRaw('lens');
  const beach = sceneName === '日本夏日海岸';
  const customType=isCustom('type',s.type), customCrop=isCustom('crop',s.crop), customPos=isCustom('pos',s.pos);
  const customAngle=isCustom('angle',s.angle), customScene=isCustom('scene',s.scene), customApt=isCustom('aperture',s.aperture);
  const art = optimize && !customType && s.type >= artStart;
  const full = !customCrop && ['全身','环境远景','大远景'].includes(cropName);
  const tight = activeTab==='person' && !customCrop && ['面部特写','眼部大特写'].includes(cropName);
  const mode = v('scene',5) || 0, indoors = [1,4,6,8,9].includes(mode);
  const timed = !!(enVal('time') || enVal('weather') || enVal('season'));
  const night = nightScene();

  let scene = enVal('scene');
  if(beach && (timed || ['阴天漫射光','蓝调时刻'].includes(lightName))){
    scene = scene.replace(', clear pale blue summer sky with faint wispy clouds', !timed ? (lightName==='阴天漫射光'?', a softly overcast sky':', a deep blue twilight sky') : '').replace('sparkling ', '');
  }
  if(beach && enVal('season')) scene = scene.replace(' summer', '');
  if(beach && zhRaw('fg') === '干净无遮挡') scene = scene.replace(' with dry seagrass tufts in the foreground', '');

  const envParts = [
    scene ? ((customScene || s.scene > 7 ? 'The setting is ' : 'Set ' + (['日本夏日海岸','东京街头','林间小径','城市天台'].includes(sceneName) ? 'on ' : 'in ')) + scene + '.') : '',
    (enVal('season') || enVal('time')) ? ('Time & season: ' + [enVal('season'), enVal('time')].filter(Boolean).join(', ') + '.') : '',
    enVal('weather') ? ((indoors ? 'Outside, show ' : 'Show ') + enVal('weather') + '.') : '',
    enVal('air') ? (enVal('air') + '.') : ''
  ].filter(Boolean).join(' ');

  const lights=[
    'Bright late-afternoon summer coastal sunlight with clear sea air, warm natural side-back sunlight creating a soft golden rim light and gentle reflected fill.',
    'Soft window light falls across the scene, with warm reflected fill from nearby surfaces.',
    'Filtered daylight through the trees, with open shade and small dappled patches of light.',
    'Late-afternoon sun from behind, warm edge highlights and soft sky fill.',
    'A large softbox just left of the camera with white bounce fill on the opposite side.',
    'Natural daylight with reflected ambient fill from the surroundings.',
    'Soft light filters into the room, with gentle reflections from nearby surfaces.',
    'Practical ambient lights illuminate the subject against pools of deep shadow.',
    'Light from the surrounding set traces the silhouette with a soft key light.',
    'A large diffused source creates clear modeling and soft shadows.',
    'Directional ambient light reflects the surrounding colors along the silhouette.'
  ];
  const lighting = lightName==='双侧轮廓光'
    ? 'Thin rim highlights trace both edges of the subject. Keep the lighting equipment outside the frame.'
    : enVal('light')
    ? enVal('light').replace(/\.?$/, '.')
    : (lightName === '不指定' ? '' : (art && !mode && !timed ? 'Golden side light traces the subject with a delicate rim.' : (night ? 'Low ambient light with a soft reflected glow.' : (timed ? 'Match the direction, intensity and color of the light to the time and surroundings.' : ((scene ? lights[mode] : lights[5]) || lights[5])))));

  const grades=['High-key Japanese summer color grade, elevated exposure, airy cyan-blue tones, creamy warm highlights','Warm natural tones, soft ivory whites and muted earth colors','Subtle cinematic colors, cool shadows and warm highlights','Neutral color balance with true tones and clean whites'];
  const grade = enVal('grade') || (zhRaw('grade') === '不指定' ? '' : (night ? 'Rich shadow detail with restrained highlights' : (timed && beach ? grades[3] : (grades[v('scene',6)] || ''))));
  const opticsList = art
    ? [enVal('lens') ? ('Perspective of a ' + enVal('lens')) : '', enVal('aperture') && !customApt ? v('aperture',2) : '', enVal('fg')].filter(Boolean)
    : [enVal('lens') ? ('Shot on ' + enVal('lens')) : '', enVal('aperture'), enVal('lens') ? (lensName==='16 mm · 鱼眼'?'pronounced curvilinear distortion':activeTab==='person'?'flattering natural proportions':'') : '', enVal('aperture') && !customApt ? v('aperture',2) : '', enVal('fg') || (scene && !tight && zhRaw('fg')==='跟随场景' ? v('scene',4) : '')].filter(Boolean);
  const finishList = [
    /monochrome|daguerreotype/.test(enVal('type')) && !enVal('grade') ? 'Monochrome tonal range' : grade,
    enVal('texture')
  ].filter(Boolean);
  const camera = [
    opticsList.length ? opticsList.join(', ') + '.' : '',
    finishList.length ? finishList.join(', ') + '.' : '',
    enVal('focus') ? enVal('focus') + '.' : ''
  ].filter(Boolean).join(' ');

  const out = [];
  const push = (h, t) => { if(t && t.trim()) out.push([h, t.trim().replace(/(^|[.] )([a-z])/g,(_,space,c)=>space+c.toUpperCase())]); };

  if(activeTab === 'person'){
    const idRow = fields.identity[s.identity] || [];
    const isMale = /男性/.test(idRow[0] || '') || /\bman\b/i.test(idRow[1] || '');
    const hatShort = isCustom('hat',s.hat)?enVal('hat'):(hatName && hatName !== '不指定' && hatName !== '不戴帽子') ? v('hat', 2) : '';
    const place = posName === '不指定' ? '' :
      customPos ? ('Place her ' + enVal('pos') + '.') :
      posName === '居中' ? 'Place her at the center of the frame.' :
      'Place her ' + (['右侧三分线','左侧三分线'].includes(posName) ? 'in the ' + v('pos') + ' third' : 'at the ' + v('pos')) + ' of the frame, leaving open space ' + (['中轴偏下','中轴偏上'].includes(posName) ? 'at the ' : 'on the ') + (v('pos',2) || 'opposite side') + ' toward ' + (v('scene',2) || 'the background') + '.';
    const top = hatShort ? 'the top of her hat' : 'the crown of her head';
    const scaleVal = enVal('size') || (zhRaw('size')==='随景别调整' && enVal('crop') ? v('crop',3):'');
    const scaleLine = scaleVal ? ((tight ? 'The visible facial detail' : ('Her ' + (full ? 'full figure, from ' + top + ' to her feet' : 'visible figure, from ' + top + ' to the crop') + ',')) + ' occupies about ' + scaleVal + ' of the image height.') : '';
    const headLine = [enVal('crop'), enVal('level'), enVal('angle')].filter(Boolean).join(', ');
    const composition = [
      headLine ? headLine + '.' : '',
      tight && place ? 'Align the face with the ' + (posName === '居中' ? 'center' : (v('pos') || 'frame')) + '.' : place,
      enVal('crop') ? v('crop', 2) : '',
      scaleLine,
      enVal('ratio') ? 'Use a ' + enVal('ratio') + ' frame.' : '',
      enVal('layout') ? enVal('layout') + '.' : ''
    ].filter(Boolean).join(' ');

    const regionRaw = enVal('identity'), region = regionRaw.replace(/\s*\bman\b$/i, '').trim();
    const hasIdentity = Boolean(zhRaw('identity') && zhRaw('identity') !== '不指定');
    const who = region ? (region + (isMale ? ' man' : ' woman')) : (hasIdentity ? (isMale ? 'man' : 'woman') : '');
    const article = /^[AEIO]/.test(region) ? 'An ' : 'A ';
    const ageVal = enVal('age');
    const person = isCustom('identity',s.identity) ? [regionRaw,ageVal.replace(/^woman in her /,'in their ')].filter(Boolean).join(', ') : ageVal==='20s' && who ? article+who+' in '+(isMale?'his':'her')+' twenties' : ageVal && who
      ? (/^woman in her/.test(ageVal) ? article + (region ? region + ' ' : '') + ageVal : (/^(8|18)/.test(ageVal) ? 'An ' : 'A ') + ageVal + ' ' + who)
      : (who ? article + who : (ageVal ? (ageVal==='20s'?'An adult in their twenties':/^woman in her/.test(ageVal)?ageVal.replace('woman in her','An adult in their'):'A ' + ageVal + ' subject') : ''));
    const closedEyes = gazeName === '轻闭双眼';
    const looks = [person, enVal('face'), enVal('eyes'), closedEyes ? '' : enVal('iris'), enVal('skin'), enVal('detail'), enVal('head_ratio'), enVal('body_ratio'), enVal('mood'), enVal('makeup')].filter(Boolean);
    const hairParts = [enVal('hair'), enVal('color')].filter(Boolean);
    const hairLine = (!tight && (hairParts.length || enVal('wind')))
      ? ([hairParts.length ? (hairParts.join(' ') + ' hair' + (v('hair',2) || '')) : '', enVal('wind')].filter(Boolean).join(', ') + '.')
      : '';
    let hand = enVal('hand');
    if(hand === 'auto') hand = hatShort ? ('her right hand lightly holding the ' + (v('hat',3) || 'brim') + ' of her ' + hatShort) : 'her right hand gently tucking a strand of hair behind her ear';
    if(hiddenHand(s)) hand = '';
    const headDir = enVal('angle') ? (!customAngle && angleName === '侧面 90°' && gazeName === '直视镜头' ? 'turned back toward the lens' : v('angle',2)) : '';
    const exprParts = [
      headDir ? 'Head ' + headDir : '',
      enVal('tilt'),
      enVal('gaze') ? 'eyes ' + enVal('gaze') : '',
      hand
    ].filter(Boolean).join(', ');
    const subject = [
      looks.length ? looks.join(', ') + '.' : '',
      hairLine,
      enVal('expression') ? enVal('expression') + '.' : '',
      exprParts ? exprParts + '.' : ''
    ].filter(Boolean).join(' ');

    const wearParts = [enVal('top_wear'), enVal('bottom_wear')].filter(Boolean);
    const wardrobe = tight ? 'Keep clothing outside the crop.' : [
      hatShort ? 'She wears ' + enVal('hat') + '.' : '',
      wearParts.length ? 'She wears ' + wearParts.join(', paired with ') + '.' : '',
      (full||!s.crop||customCrop||['开阔全景','中远景'].includes(cropName)) && enVal('shoes') ? 'On her feet, she wears ' + enVal('shoes') + '.' : '',
      enVal('jewelry') ? 'Jewelry: ' + enVal('jewelry') + '.' : '',
      enVal('props') ? 'Accessories & props: ' + enVal('props') + '.' : ''
    ].filter(Boolean).join(' ');

    const poseParts = [
      enVal('pose') ? ('She ' + enVal('pose') + (v('pose',2) ? ', ' + v('pose',2) : '')) : '',
      enVal('leg_pose'),
      enVal('angle') && v('angle',3) ? 'torso ' + v('angle',3) : ''
    ].filter(Boolean).join(', ');

    if(enVal('type')) push('Image Type', 'Create ' + enVal('type') + '.');
    push('Composition', adaptPronouns(composition, isMale));
    push('Subject', adaptPronouns(subject, isMale));
    push('Wardrobe', adaptPronouns(wardrobe, isMale));
    push('Pose', poseParts ? adaptPronouns(poseParts + '.', isMale) : '');
    push('Environment', envParts);
    push('Lighting', adaptPronouns(lighting, isMale));
    push('Camera Look', adaptPronouns(camera, isMale));
    return out;
  }

  // 通用构图（动物 / 物品 / 场景）
  const posText = posName === '不指定' ? '' :
    customPos ? ('Place the main subject ' + enVal('pos') + '.') :
    posName === '居中' ? 'Center the main subject in the frame.' :
    'Position the main subject ' + (['右侧三分线','左侧三分线'].includes(posName) ? 'along the ' + v('pos') + ' third' : 'at the ' + v('pos')) + ' of the frame, leaving breathing room on the ' + (v('pos',2) || 'opposite side') + '.';
  const genHead = [enVal('crop'), enVal('level'), enVal('angle')].filter(Boolean).join(', ');
  const genComp = [
    genHead ? genHead + '.' : '', posText,
    enVal('size') ? 'The subject occupies about ' + enVal('size') + ' of the frame height.' : '',
    enVal('ratio') ? 'Use a ' + enVal('ratio') + ' frame.' : '',
    enVal('layout') ? enVal('layout') + '.' : ''
  ].filter(Boolean).join(' ');

  if(activeTab === 'animal'){
    if(enVal('type')) push('Image Type', 'Create ' + enVal('type').replace(/\bportrait\b/i, 'wildlife and animal photograph') + '.');
    push('Composition', genComp);
    const aParts = [enVal('animal_species') ? (/^[aeiou]/i.test(enVal('animal_species'))?'An ':'A ') + enVal('animal_species') : '', enVal('animal_age'), enVal('animal_coat'), enVal('animal_color')].filter(Boolean);
    const subj = [aParts.length ? aParts.join(', ') + '.' : '', enVal('animal_eye') ? enVal('animal_eye') + '.' : '', enVal('animal_prop') ? 'Wearing ' + enVal('animal_prop') + '.' : ''].filter(Boolean).join(' ');
    push('Animal Subject', subj);
    const beh = [enVal('animal_action'), enVal('animal_interaction')].filter(Boolean).join(', ');
    push('Pose & Behavior', beh ? beh.charAt(0).toUpperCase() + beh.slice(1) + '.' : '');
    push('Environment', envParts);
    push('Lighting', lighting);
    push('Camera Look', camera);
    return out;
  }

  if(activeTab === 'object'){
    if(enVal('type')) push('Image Type', 'Create ' + enVal('type').replace(/\bportrait\b/i, 'still-life product photograph') + '.');
    push('Composition', genComp);
    const oParts = [enVal('obj_category'), enVal('obj_material') ? 'crafted in ' + enVal('obj_material') : '', enVal('obj_color') ? 'in a ' + enVal('obj_color') + ' palette' : ''].filter(Boolean);
    const subj = [oParts.length ? oParts.join(', ') + '.' : '', enVal('obj_scale') ? 'Focus on ' + enVal('obj_scale') + '.' : '', enVal('obj_detail') ? 'Show ' + enVal('obj_detail') + '.' : ''].filter(Boolean).join(' ');
    push('Object Subject', subj);
    const stParts = [enVal('obj_surface') ? 'Resting on ' + enVal('obj_surface') : '', placement(true), enVal('obj_use')].filter(Boolean);
    push('Placement & Styling', stParts.length ? stParts.join(', ') + '.' : '');
    push('Environment', envParts);
    push('Lighting', lighting);
    push('Camera Look', camera);
    return out;
  }

  // scenery
  if(enVal('type')) push('Image Type', 'Create ' + enVal('type').replace(/\bportrait\b/i, 'scenic photograph') + '.');
  push('Composition', genComp);
  const sParts = [enVal('scenery_type'), enVal('scenery_focal') ? 'with ' + enVal('scenery_focal') + ' as the visual anchor' : '', enVal('scenery_mood')].filter(Boolean);
  push('Scenery Subject', sParts.length ? sParts.join(', ') + '.' : '');
  const dParts = [enVal('scenery_layer'), enVal('scenery_arch') ? 'Featuring ' + enVal('scenery_arch') : '', enVal('scenery_scale'), enVal('scenery_crowd')].filter(Boolean);
  push('Depth & Elements', dParts.length ? dParts.join('. ') + '.' : '');
  push('Environment', envParts);
  push('Lighting', lighting);
  push('Camera Look', camera);
  return out;
}

// ================= 中文提示词生成（与中文词库 100% 一致，全面兼容「不指定」） =================
function generateZhSections(){
  const s=state;
  const art = optimize && !isCustom('type',s.type) && s.type >= artStart;
  const tight = activeTab==='person' && !isCustom('crop',s.crop) && ['面部特写','眼部大特写'].includes(zhRaw('crop'));
  const out = [];
  const push = (h, t) => { if(t && t.trim()) out.push([h, t.trim()]); };
  const joinZh = arr => { const f = arr.filter(Boolean); return f.length ? f.join('，') + '。' : ''; };

  const followSize={'one-half':'约 1/2','two-thirds':'约 2/3','three-quarters':'约 3/4','90%':'约 90%'};
  const visibleSize=zhVal('size') || (activeTab==='person'&&zhRaw('size')==='随景别调整'?followSize[choice('crop',3)]:'');
  const envParts = joinZh([
    zhVal('scene') ? '地点位于' + zhVal('scene') : '',
    [zhVal('season'), zhVal('time')].filter(Boolean).length ? '时间为' + [zhVal('season'), zhVal('time')].filter(Boolean).join('的') : '',
    zhVal('weather') ? '天气氛围为' + zhVal('weather') : '',
    zhVal('air') ? '环境中带有' + zhVal('air') : ''
  ]);

  const sceneLight = ['日光从侧后方照亮海岸，环境反光柔和补光','柔和窗光与室内反射光','树荫下的斑驳日光','侧逆光与天空补光','柔光箱与反光板补光','环境自然光','柔和室内光','局部光源与深色阴影','柔和主光与轮廓光','大面积漫射光','带环境色的方向光'];
  const timed=zhVal('time')||zhVal('season')||zhVal('weather');
  const lightText = zhRaw('light')==='双侧轮廓光'
    ? '主体两侧呈现细窄的轮廓高光，灯具位于画面之外。'
    : zhVal('light')
    ? '光线采用' + zhVal('light') + '，层次自然过渡。'
    : (zhRaw('light') === '跟随场景' ? (timed?'光线跟随当前环境与时段自然分布，明暗过渡柔和。':
        art&&!choice('scene',5)?'金色侧光勾勒柔和轮廓。':!zhVal('scene')?'环境自然光。':(sceneLight[choice('scene',5)||0]||'环境自然光')+'。') : '');

  const grades=['日系高调，清透青蓝与暖色高光','自然暖色，象牙白与低饱和大地色','电影感冷调阴影与暖调高光','中性色调，还原真实色彩与干净白色'];
  const gradeText=zhVal('grade') || (zhRaw('grade')==='跟随场景'?
    (nightScene()?'保留暗部细节并控制高光':timed&&zhRaw('scene')==='日本夏日海岸'?grades[3]:grades[choice('scene',6)]||''):'');
  const camParts = joinZh(art
    ? [zhVal('lens') ? '参考' + zhVal('lens') + '透视' : '', gradeText ? '色彩风格为' + gradeText : '', zhVal('texture') ? '质感呈现' + zhVal('texture') : '', zhVal('fg') ? '前景点缀' + zhVal('fg') : '', zhVal('focus') ? '画面重点为' + zhVal('focus') : '']
    : [zhVal('lens') ? '使用' + zhVal('lens') + '拍摄' : '', zhVal('aperture'), zhVal('fg') ? '前景为' + zhVal('fg') : '', gradeText ? '色调为' + gradeText : '', zhVal('texture') ? '成像质感为' + zhVal('texture') : '', zhVal('focus') ? '对焦与快门采用' + zhVal('focus') : '']);

  if(activeTab === 'person'){
    const comp = joinZh([
      [zhVal('crop'), zhVal('level'), zhVal('angle')].filter(Boolean).join('，'),
      zhVal('pos') ? '人物位于画面' + zhVal('pos') : '',
      visibleSize ? '人物高度占画面' + visibleSize : '',
      zhVal('ratio') ? '画幅比例 ' + zhVal('ratio') : '',
      zhVal('layout') ? '采用' + zhVal('layout') + '构图' : ''
    ]);

    const closedEyes = zhRaw('gaze') === '轻闭双眼';
    const subjParts = joinZh([
      [zhVal('age'), zhVal('identity')].filter(Boolean).join('的'),
      zhVal('face') ? '面部特征为' + zhVal('face') : '',
      zhVal('eyes'),
      closedEyes ? '' : (zhVal('iris') ? zhVal('iris') + '虹膜' : ''),
      zhVal('skin') ? zhVal('skin') + '肤色' : '',
      zhVal('detail') ? '保留' + zhVal('detail') : '',
      zhVal('head_ratio') ? '身材比例为' + zhVal('head_ratio') : '',
      zhVal('body_ratio') ? '上下身比例为' + zhVal('body_ratio') : '',
      zhVal('mood') ? '整体气质' + zhVal('mood') : '',
      zhVal('makeup') ? '妆容为' + zhVal('makeup') : ''
    ]);
    const hairText = tight ? '' : joinZh([zhVal('color'), zhVal('hair'), zhVal('wind')]);
    const exprText = joinZh([
      zhVal('expression') ? '表情呈' + zhVal('expression') : '',
      zhVal('tilt') ? '头部' + zhVal('tilt') : '',
      zhVal('gaze') ? '视线' + zhVal('gaze') : '',
      handZh() ? '手部动作是' + handZh() : ''
    ]);

    const hatZh = zhRaw('hat') === '不戴帽子' ? '' : zhVal('hat');
    const wardrobe = tight
      ? '极近景构图，服装位于裁切范围之外。'
      : joinZh([
          hatZh ? '头戴' + hatZh : '',
          zhVal('top_wear') ? '上身穿着' + zhVal('top_wear') : '',
          zhVal('bottom_wear') ? '下身搭配' + zhVal('bottom_wear') : '',
          (!s.crop||isCustom('crop',s.crop)||['全身','环境远景','大远景','开阔全景','中远景'].includes(zhRaw('crop'))) && zhVal('shoes') ? '脚穿' + zhVal('shoes') : '',
          zhVal('jewelry') ? '佩戴饰品：' + zhVal('jewelry') : '',
          zhVal('props') ? '随身配件：' + zhVal('props') : ''
        ]);
    const pose = joinZh([
      zhVal('pose') ? '身体姿态为' + zhVal('pose') : '',
      zhVal('leg_pose') ? '腿部动作：' + zhVal('leg_pose') : '',
      zhVal('angle') ? '身体朝向' + zhVal('angle') : ''
    ]);

    if(zhVal('type')) push('画面类型', '生成一张' + zhVal('type') + '作品。');
    push('构图', comp);
    push('人物主体', [subjParts, hairText, exprText].filter(Boolean).join(''));
    push('服装与配饰', wardrobe);
    push('姿势动作', pose);
    push('环境', envParts);
    push('光线', lightText);
    push('镜头与色彩', camParts);
    return out;
  }

  const genComp = joinZh([
    [zhVal('crop'),zhVal('level'), zhVal('angle')].filter(Boolean).join('，'),
    zhVal('pos') ? '主体位于画面' + zhVal('pos') : '',
    zhVal('size') ? '主体高度占画面' + zhVal('size') : '',
    zhVal('ratio') ? '画幅比例 ' + zhVal('ratio') : '',
    zhVal('layout') ? '采用' + zhVal('layout') + '构图' : ''
  ]);

  if(activeTab === 'animal'){
    if(zhVal('type')) push('画面类型', '生成一张' + zhVal('type') + '风格的动物主体画面。');
    push('构图', genComp);
    const aHead = [zhVal('animal_age'), zhVal('animal_color'), zhVal('animal_species')].filter(Boolean).join('的');
    push('动物主体', joinZh([aHead ? '一只' + aHead : '', zhVal('animal_coat') ? '体表呈' + zhVal('animal_coat') : '', zhVal('animal_eye') ? '神态为' + zhVal('animal_eye') : '', zhVal('animal_prop') ? '佩戴或带有' + zhVal('animal_prop') : '']));
    push('姿态与动态', joinZh([zhVal('animal_action'), zhVal('animal_interaction')]));
    push('环境', envParts);
    push('光线', lightText);
    push('镜头与色彩', camParts);
    return out;
  }

  if(activeTab === 'object'){
    if(zhVal('type')) push('画面类型', '生成一张' + zhVal('type') + '风格的物品主体画面。');
    push('构图', genComp);
    push('物品主体', joinZh([zhVal('obj_category') ? '主体为' + zhVal('obj_category') : '', zhVal('obj_material') ? '材质为' + zhVal('obj_material') : '', zhVal('obj_color') ? '主色调为' + zhVal('obj_color') : '', zhVal('obj_scale') ? '重点刻画' + zhVal('obj_scale') : '', zhVal('obj_detail') ? '表面带有' + zhVal('obj_detail') : '']));
    push('摆放与陈设', joinZh([zhVal('obj_surface') ? '放置于' + zhVal('obj_surface') : '', placement(false) ? '采用' + placement(false) : '', zhVal('obj_use') ? '整体呈现' + zhVal('obj_use') + '质感' : '']));
    push('环境', envParts);
    push('光线', lightText);
    push('镜头与色彩', camParts);
    return out;
  }

  // scenery
  if(zhVal('type')) push('画面类型', '以' + zhVal('type') + '风格呈现场景。');
  push('构图', genComp);
  push('场景主体', joinZh([zhVal('scenery_type') ? '呈现一幅' + zhVal('scenery_type') + '画面' : '', zhVal('scenery_focal') ? '以' + zhVal('scenery_focal') + '作为核心视觉焦点' : '', zhVal('scenery_mood') ? '整体情绪' + zhVal('scenery_mood') : '']));
  push('层次与元素', joinZh([zhVal('scenery_layer') ? '空间上呈现' + zhVal('scenery_layer') : '', zhVal('scenery_arch') ? '材质与地貌包含' + zhVal('scenery_arch') : '', zhVal('scenery_scale') ? '营造' + zhVal('scenery_scale') : '', zhVal('scenery_crowd') ? '画面生机表现为' + zhVal('scenery_crowd') : '']));
  push('环境氛围', envParts);
  push('光线', lightText);
  push('镜头与色彩', camParts);
  return out;
}

__RULES__
function generateSections(){
  const selected=state;
  state=checkPlan().effective;
  try{return outputLang()==='zh'?generateZhSections():generateEnSections();}
  finally{state=selected;}
}
function generate(){
  return generateSections().map(x => x[1]);
}

function node(tag,text,cls){
  const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;
}
function button(text,action,cls='flat'){
  const b=node('button',text,cls);b.type='button';b.onclick=action;return b;
}
function notify(msg){
  clearTimeout(timer);$('notice').textContent=msg;
  timer=setTimeout(()=>$('notice').textContent='',2900);
}
function contentSections(){
  return generateSections().map(([title, text], i) => [title, overrides[title] ?? text]);
}
function promptText(){
  const lines = contentSections().map(([title, text]) => title + (outputLang() === 'zh' ? '：\n' : ':\n') + text);
  if(extra.trim()) lines.push(outputString('extraHeading') + (outputLang() === 'zh' ? '：\n' : ':\n') + extra.trim());
  return lines.join('\n\n');
}
function counts(){
  const n = generateSections().filter(([title])=>title in overrides).length;
  const txt = promptText();
  $('copy').disabled=$('txt').disabled=!txt.trim();
  $('count').textContent = outputLang() === 'zh' ? T('chars', txt.replace(/\s+/g, '').length) : T('words', txt.trim()?txt.trim().split(/\s+/).length:0);
  $('status').textContent = n ? T('statusManual', n) : T('statusLive');
}

function renderPaper(){
  const paper=$('paper'), scroll=paper.scrollTop;
  paper.replaceChildren();
  const secs = contentSections();
  const baseLen = secs.length;
  if(extra.trim()) secs.push([outputString('extraHeading'), extra.trim()]);
  secs.forEach(([title, part], i) => {
    const section=node('section'), header=node('div',undefined,'bar'), actions=node('div',undefined,'row');
    header.append(node('h2', title + (outputLang() === 'zh' ? '：' : ':')), actions);
    section.append(header); paper.append(section);
    if(title in overrides){
      actions.append(node('span', T('manualTag'), 'manual'), button(T('restore'), async () => {
        if(ready()&&await askUser(T('confirmRestore'))){ delete overrides[title]; refresh(); }
      }));
    }
    if(draft === i){
      const area=node('textarea', undefined, 'edit'); area.value=part;
      area.oninput=()=>persist('pending',{title,text:area.value,tab:activeTab,language:outputLang()});
      area.setAttribute('aria-label', title); area.rows=Math.max(4, Math.min(11, Math.ceil(part.length / 45)));
      actions.replaceChildren(button(T('cancel'), () => { draft=null;persist('pending',null); renderPaper(); }), button(T('apply'), () => {
        const value = area.value.trim();
        if(!value){ notify(T('editEmpty')); return; }
        if(value === generate()[i]) delete overrides[title]; else overrides[title] = value;
        draft = null;persist('pending',null); refresh();
      }, 'primary'));
      section.append(area); area.focus({ preventScroll: true });
    } else {
      if(i < baseLen) actions.append(button(T('edit'), () => {
        if(!ready()) return;
        draft = i; previewOpen=true; updatePreview(); renderPaper();
        $('paper').querySelector('textarea').scrollIntoView({ block: 'nearest' });
      }));
      section.append(node('div', part, 'text'));
    }
  });
  paper.scrollTop = scroll; counts();
}

// Page dialogs work in embedded views where native confirm dialogs are disabled.
function askUser(message){
  const modal=node('dialog',undefined,'confirm'), actions=node('div',undefined,'row');
  modal.setAttribute('aria-label',message);
  actions.append(button(T('cancel'),()=>modal.close()),
    button(lang==='zh'?'确定':'Confirm',()=>modal.close('yes'),'primary'));
  modal.append(node('p',message),actions);
  document.body.append(modal);
  return new Promise(resolve=>{
    modal.onclose=()=>{modal.remove();resolve(modal.returnValue==='yes');};
    modal.showModal();
  });
}

function ready(){
  if(draft === null) return true;
  notify(T('finishEdit'));
  $('paper').querySelector('textarea').focus(); return false;
}

// ================= 通用自定义下拉组件（用于更多预设、词库筛选，保证样式 100% 一致） =================
const auxCombos = {};
function registerAuxCombo(id, inputEl, menuEl, getOptions, getValue, onSelect){
  auxCombos[id] = { input: inputEl, menu: menuEl, getOptions, getValue, onSelect, items: [], activeIdx: -1 };
  const close = () => {
    menuEl.hidden = true;
    const opts = getOptions();
    const cur = opts.find(o => o.value === getValue());
    inputEl.value = cur ? cur.label : '';
    if(openCombo === id) openCombo = null;
  };
  const render = (q) => {
    const opts = getOptions();
    const scored = opts.map(o => ({ ...o, score: fuzzyScore(o.label, q) }))
      .filter(o => o.score > 0)
      .sort((a,b) => b.score - a.score);
    menuEl.replaceChildren();
    const c = auxCombos[id];
    c.items = [];
    if(!scored.length){
      menuEl.append(node('div', lang === 'zh' ? '无匹配项' : 'No matches', 'combo-empty'));
    } else {
      scored.forEach(o => {
        const btn = node('button', undefined, 'combo-item' + (getValue() === o.value ? ' selected' : ''));
        btn.type = 'button';
        btn.append(node('span', o.label, 'item-text'));
        btn.onmousedown = e => { e.preventDefault(); menuEl.hidden = true; if(openCombo === id) openCombo = null; onSelect(o.value); };
        menuEl.append(btn);
        c.items.push({ value: o.value, el: btn });
      });
    }
    c.activeIdx = c.items.length ? 0 : -1;
    c.items.forEach((it, idx) => it.el.classList.toggle('active', idx === c.activeIdx));
    menuEl.hidden = false;
    positionMenu(inputEl,menuEl);
  };
  auxCombos[id].close = close;
  auxCombos[id].sync = () => {
    const opts = getOptions();
    const cur = opts.find(o => o.value === getValue());
    if(openCombo !== id) inputEl.value = cur ? cur.label : '';
  };
  inputEl.onfocus = () => { closeAnyCombo(id); openCombo = id; render(''); inputEl.select(); };
  inputEl.onclick = () => { if(openCombo !== id){ closeAnyCombo(id); openCombo = id; render(''); inputEl.select(); } };
  inputEl.oninput = () => { openCombo = id; render(inputEl.value); };
  inputEl.onblur = () => { setTimeout(() => { if(openCombo === id) close(); }, 120); };
  inputEl.onkeydown = e => {
    if(e.isComposing||e.keyCode===229)return;
    const c = auxCombos[id];
    if(e.key === 'ArrowDown'){
      e.preventDefault();
      if(menuEl.hidden){ openCombo = id; render(''); }
      else if(c.items.length){ c.activeIdx = (c.activeIdx + 1) % c.items.length; c.items.forEach((it,i)=>it.el.classList.toggle('active',i===c.activeIdx)); c.items[c.activeIdx].el.scrollIntoView({block:'nearest'}); }
    } else if(e.key === 'ArrowUp'){
      e.preventDefault();
      if(c.items.length){ c.activeIdx = (c.activeIdx - 1 + c.items.length) % c.items.length; c.items.forEach((it,i)=>it.el.classList.toggle('active',i===c.activeIdx)); c.items[c.activeIdx].el.scrollIntoView({block:'nearest'}); }
    } else if(e.key === 'Enter'){
      e.preventDefault();
      if(menuEl.hidden){openCombo=id;render('');return;}
      const cur = c.items[c.activeIdx];
      if(cur){ menuEl.hidden = true; if(openCombo === id) openCombo = null; onSelect(cur.value); }
    } else if(e.key === 'Escape'){
      e.preventDefault(); close(); inputEl.blur();
    }
  };
}

function closeAnyCombo(exceptId = null){
  if(!openCombo || openCombo === exceptId) return;
  if(combos[openCombo]) closeCombo(openCombo);
  else if(auxCombos[openCombo]) auxCombos[openCombo].close();
}

function closeCombo(k){
  const c = combos[k];
  if(!c) return;
  c.menu.hidden = true;
  const cur = getAnyLabel(k, state[k]);
  c.input.value = cur.text;
  c.input.classList.toggle('cross-lang', cur.crossLang);
  if(openCombo === k) openCombo = null;
}

function positionMenu(input,menu){
  if(!$('preview').offsetWidth||input.closest('dialog'))return;
  if(previewOpen && draft===null){previewOpen=false;updatePreview();}
  const rect=input.getBoundingClientRect(), room=$('output').getBoundingClientRect().top-rect.bottom;
  menu.classList.toggle('above',room<menu.offsetHeight+6 && rect.top-56>room);
}
function renderComboMenu(k, queryStr){
  const c = combos[k];
  const q = queryStr.trim();
  const opts = getLangOptions(k, lang);
  const scored = opts.map(o => ({ ...o, score: fuzzyScore(o.text, q) }))
    .filter(o => o.score > 0)
    .sort((a,b) => b.score - a.score || a.index - b.index);
  const exactExists = q && opts.some(o => o.text.toLowerCase() === q.toLowerCase());
  const canAdd = Boolean(q && !exactExists);
  c.menu.replaceChildren();
  c.query = q;
  c.items = [];

  if(canAdd){
    const addBtn = node('button', T('addTerm', q), 'combo-add');
    addBtn.type = 'button';
    addBtn.onmousedown = e => { e.preventDefault(); addCustomOption(k, lang, q); closeCombo(k); };
    c.menu.append(addBtn);
    c.items.push({ type: 'add', el: addBtn });
  }
  const shown = scored;
  if(!shown.length && !canAdd){
    c.menu.append(node('div', T('noMatch'), 'combo-empty'));
  } else {
    shown.forEach(o => {
      const item = node('button', undefined, 'combo-item' + (state[k] === o.index ? ' selected' : ''));
      item.type = 'button';
      item.append(node('span', o.text, 'item-text'));
      if(o.custom){
        item.append(node('span', T('customTag'), 'tag-custom'));
        const del = node('span', '×', 'del-btn');
        del.title = lang === 'zh' ? '删除自定义词条' : 'Delete custom term';
        del.onmousedown = e => { e.preventDefault(); e.stopPropagation(); deleteCustomOption(k, o.index); };
        item.append(del);
      }
      item.onmousedown = e => { e.preventDefault(); closeCombo(k); change(k, o.index); };
      c.menu.append(item);
      c.items.push({ type: 'opt', index: o.index, el: item });
    });
  }
  c.activeIdx = canAdd && shown.length ? 1 : (c.items.length ? 0 : -1);
  highlightComboItem(k);
  c.menu.hidden = false;
  positionMenu(c.input,c.menu);
}

function highlightComboItem(k){
  const c = combos[k];
  if(!c || !c.items) return;
  c.items.forEach((it, i) => it.el.classList.toggle('active', i === c.activeIdx));
  const active = c.items[c.activeIdx];
  if(active) active.el.scrollIntoView({ block: 'nearest' });
}

function openComboMenu(k, selectAll = false){
  closeAnyCombo(k);
  openCombo = k;
  const c = combos[k];
  if(selectAll){ renderComboMenu(k, ''); c.input.select(); }
  else { renderComboMenu(k, c.input.value); }
}

// 手写段落按主体和标题保存，避免可选段落增减时按序号错位。
const manualByTab = new Map();
const notes = new Map();
const notesKey = () => outputLang() + '/' + activeTab;
function switchTab(tabId){
  if(!ready() || activeTab===tabId || !SUBJECT_TABS.some(t=>t.id===tabId))return;
  closeAnyCombo();
  manualByTab.set(activeTab,overrides);
  notes.set(notesKey(),extra);
  activeTab=tabId;
  overrides=manualByTab.get(activeTab)||{};
  extra=notes.get(notesKey())||'';
  document.querySelectorAll('.tab-btn').forEach(b=>b.setAttribute('aria-selected',String(b.dataset.tab===activeTab)));
  document.querySelectorAll('.tab-panel').forEach(p=>p.hidden=p.dataset.tab!==activeTab);
  const tab=SUBJECT_TABS.find(t=>t.id===activeTab);
  $('subjectTabNote').textContent=lang==='en'?tab.noteEn:tab.noteZh;
  refresh();$('paper').scrollTop=0;
}

function matchesPreset(p){
  return Object.keys(p).every(k=>p[k]===state[k]);
}
async function changeMany(patch){
  if(!ready())return false;
  const previous=state, old=new Map(generateSections());
  state={...state,...patch};
  const next=new Map(generateSections());
  const stale=Object.keys(overrides).filter(key=>old.get(key)!==next.get(key));
  if(stale.length){
    const proposed=state;
    state=previous;
    if(!(await askUser(T('confirmStale',stale.join(lang==='zh'?'、':', '))))){
      refresh();return false;
    }
    state=proposed;
  }
  stale.forEach(key=>delete overrides[key]);
  refresh();return true;
}
function change(k,index){return changeMany({[k]:index});}
async function resetActive(){
  if(!ready()||!(await askUser(T('confirmReplace'))))return;
  const base=initial();
  for(const k of Object.keys(state))if(!fieldTabMap[k]||fieldTabMap[k]===activeTab)state[k]=base[k];
  overrides={};manualByTab.delete(activeTab);extra='';notes.delete(notesKey());
  refresh();
}

function switchLanguage(next){
  if(!ready())return;
  closeAnyCombo();
  if(lang===next){refresh();return;}
  notes.set(notesKey(),extra);
  let reset=0;
  for(const [k,idx] of Object.entries(state)){
    if(getOptionLabel(k,idx,next))continue;
    // 自定义词只做同一字段的精确匹配，不猜测译文，不删除源词库。
    const raw=getOptionLabel(k,idx,lang).trim().toLowerCase();
    const found=getLangOptions(k,next).find(x=>x.text.trim().toLowerCase()===raw);
    state[k]=found?found.index:0;
    if(!found)reset++;
  }
  manualByTab.clear();overrides={};
  lang=next;extra=notes.get(notesKey())||'';
  applyLanguage(next);
  if(reset)notify(lang==='zh'?reset+' 个选项无对应词条，已设为「不指定」。':
    reset+' unmatched selections set to Unspecified.');
}

function refresh(){
  for(const [k, value] of Object.entries(state)){
    const c = combos[k];
    if(c){
      if(openCombo !== k){
        const cur = getAnyLabel(k, value);
        c.input.value = cur.text;
        c.input.classList.toggle('cross-lang', cur.crossLang);
      }
      c.input.classList.toggle('changed', value !== 0);
      c.findBtn.textContent = T('lookupBtn', getLangOptions(k, lang).length);
      if(c.guideEl){
        const rowZh = !isCustom(k, value) ? (fields[k][value]?.[0] || '') : '';
        const tipPair = rowZh ? CAMERA_TIPS[k]?.[rowZh] : null;
        c.guideEl.textContent = tipPair ? (lang === 'en' ? tipPair[1] : tipPair[0]) : '';
      }
    }
  }
  if($('extra').value !== extra) $('extra').value = extra;
  $('tabBadge').textContent = tabLabel(activeTab);
  for(const b of $('presets').children){
    const p = presets[b.dataset.key];
    b.setAttribute('aria-pressed', String(matchesPreset(p)));
  }
  updatePreset();

  showChecks();updateTools();
  $('paper').setAttribute('data-empty',tr('选择一个选项，或填写补充要求。','Choose an option or add a note.'));
  const hints = [];
  if(!allFieldDefs.some(d=>d.tab===activeTab&&state[d.key]))hints.push(lang==='zh'?'当前主体尚未设置，请在「图片主体」中选择内容。':'Choose details in the active subject tab.');

  if(activeTab==='person' && zhRaw('face')==='参考图 · 保留五官')
    hints.push(tr('请在生图平台上传参考图。','Upload the reference at generation time.'));
  $('tip').textContent = hints.join(' ');
  renderPaper();checkpoint();
}

const shelf = $('shelf'), query = $('query');

function buildCatalogue(targetLang = lang){
  const rows = [];
  for(const def of allFieldDefs){
    const gLbl = targetLang === 'en' ? def.modEn : def.modZh;
    const fLbl = targetLang === 'en' ? (FIELD_EN[def.key] || def.zh) : def.zh;
    for(const opt of getLangOptions(def.key, targetLang)){
      const rawTag = (def.key === 'scene' && opt.index < tags.length) ? tags[opt.index] : '';
      const tLbl = rawTag ? (targetLang === 'en' ? (TAG_EN[rawTag] || rawTag) : rawTag) : '';
      rows.push({
        group: gLbl, key: def.key, label: fLbl, index: opt.index, text: opt.text,
        custom: opt.custom, rawTag, tag: tLbl
      });
    }
  }
  return rows;
}

function updateStatsAndScope(){
  const cat = buildCatalogue(lang);
  $('stats').textContent = T('stats', Object.keys(fields).length, cat.length);
  $('browse').textContent = T('browse', tags.filter(Boolean).length);
  auxCombos.scope?.sync();
  auxCombos.category?.sync();
}

function wordTable(){
  const quote = s => '"' + String(s).replace(/^(?=\s*[=+@-])/,"'").replace(/"/g, '""') + '"';
  const cat = buildCatalogue(lang);
  return '\ufeff' + [T('csvHeaders'), ...cat.map(r => [
    r.group, r.label, r.tag, r.text, r.custom ? T('sourceCustom') : T('sourceBuiltin'), r.key
  ])].map(row => row.map(quote).join(',')).join('\r\n');
}

function displayMatches(){
  const scenesOnly = scopeVal === 'scene';
  $('catCombo').hidden = !scenesOnly;
  const q = query.value.trim();
  const cat = buildCatalogue(lang);
  $('stars').textContent=tr('★ 收藏','★ Starred');
  $('stars').setAttribute('aria-pressed',String(onlyStars));
  const rows = cat
    .filter(r=>!onlyStars||starred.has(starKey(r)))
    .filter(r => (!scopeVal || scopeVal === r.key) && (!scenesOnly || !catVal || r.rawTag === catVal))
    .map(r => ({ ...r, score: q ? Math.max(fuzzyScore(r.text, q), fuzzyScore(r.label + ' ' + r.tag + ' ' + r.group, q) * 0.6) : 1 }))
    .filter(r => r.score > 0)
    .sort((a,b) => b.score - a.score);
  $('matches').textContent = T('matchesCount', rows.length);
  const results = $('results');
  results.replaceChildren();
  results.scrollTop = 0;
  if(!rows.length){ results.append(node('p', onlyStars?tr('没有匹配的收藏词条。点击 ☆ 收藏词条。','No starred matches. Click ☆ to save terms.'):T('noModalMatch'), 'hint')); return; }
  let cursor = 0;
  function page(){
    const pageEnd = Math.min(cursor + 60, rows.length);
    while(cursor < pageEnd){
      const r = rows[cursor++];
      const item = node('div', undefined, 'match');
      const body = button('', async () => {
        shelf.close();
        if(fieldTabMap[r.key] && fieldTabMap[r.key] !== activeTab) switchTab(fieldTabMap[r.key]);
        if(!await change(r.key, r.index))return;
        const inp = combos[r.key].input;
        inp.closest('details').open = true;
        inp.focus({ preventScroll: true });
        inp.scrollIntoView({ block: 'nearest' });
        if(state[r.key] === r.index) notify(T('selectedNotice', r.text));
      }, 'flat');
      body.className = 'match-body';
      body.style.cssText = 'text-align:left;padding:0;border:0;background:transparent;white-space:normal';
      const title = node('span', undefined, 'row');
      title.append(node('strong', r.text), node('small', r.tag || r.label));
      if(r.custom) title.append(node('span', T('customTag'), 'tag-custom'));
      if(state[r.key] === r.index) title.append(node('small', T('selected'), 'on'));
      body.append(title);
      item.append(body);addStar(item,r);
      if(r.custom){
        const del = button('×', e => { e.stopPropagation(); deleteCustomOption(r.key, r.index); }, 'flat');
        del.title = lang === 'zh' ? '删除自定义词条' : 'Delete custom term';
        item.append(del);
      }
      results.append(item);
    }
    if(cursor < rows.length){
      const more = button(T('showMore', rows.length - cursor), () => { more.remove(); page(); }, 'more');
      results.append(more);
    }
  }
  page();
}

function lookup(key = ''){
  if(!ready()) return;
  onlyStars=false;scopeVal = key; catVal = ''; query.value = '';
  auxCombos.scope.sync(); auxCombos.category.sync();
  displayMatches(); shelf.showModal(); query.focus();
}

function buildFieldBox(k, label){
  const box = node('div', undefined, 'fieldbox'), bar = node('div', undefined, 'fieldbar');
  const l = node('label', fieldLabel(k, label));
  const find = button('', () => lookup(k), '');
  bar.append(l, find);

  const wrap = node('div', undefined, 'combo');
  const inp = node('input', undefined, 'combo-input');
  inp.type = 'text'; inp.id = k; inp.autocomplete = 'off';
  inp.placeholder = T('searchPlaceholder');
  l.htmlFor = k;
  const menu = node('div', undefined, 'combo-menu');
  menu.hidden = true;
  wrap.append(inp, menu);
  box.append(bar, wrap);
  let guideEl = null;
  if(k in CAMERA_TIPS){
    guideEl = node('div', '', 'field-guide');
    box.append(guideEl);
  }

  combos[k] = { input: inp, menu, findBtn: find, labelEl: l, guideEl, activeIdx: -1, items: [] };

  inp.onfocus = () => openComboMenu(k, true);
  inp.onclick = () => { if(openCombo !== k) openComboMenu(k, true); };
  inp.oninput = () => { openCombo = k; renderComboMenu(k, inp.value); };
  inp.onblur = () => { setTimeout(() => { if(openCombo === k) closeCombo(k); }, 120); };
  inp.onkeydown = e => {
    if(e.isComposing||e.keyCode===229)return;
    const c = combos[k];
    if(e.key === 'ArrowDown'){
      e.preventDefault();
      if(c.menu.hidden) openComboMenu(k, false);
      else if(c.items.length){ c.activeIdx = (c.activeIdx + 1) % c.items.length; highlightComboItem(k); }
    } else if(e.key === 'ArrowUp'){
      e.preventDefault();
      if(c.items.length){ c.activeIdx = (c.activeIdx - 1 + c.items.length) % c.items.length; highlightComboItem(k); }
    } else if(e.key === 'Enter'){
      e.preventDefault();
      if(c.menu.hidden){openComboMenu(k,false);return;}
      const curItem = c.items[c.activeIdx];
      if(curItem){
        if(curItem.type === 'add'){ addCustomOption(k, lang, c.query); closeCombo(k); }
        else { closeCombo(k); change(k, curItem.index); }
      } else if(inp.value.trim()){
        addCustomOption(k, lang, inp.value.trim()); closeCombo(k);
      }
    } else if(e.key === 'Escape'){
      e.preventDefault(); closeCombo(k); inp.blur();
    }
  };
  return box;
}

// 渲染 01 画面与构图、02 环境与光线、03 镜头与色彩
BASE_MODULES.forEach((mod, i) => {
  const details = node('details'), summary = node('summary'), body = node('div', undefined, 'fields');
  details.open = i === 0;
  details.dataset.modId = mod.id;
  summary.append(node('span', '0' + (i + 1), 'no'), node('span', mod.zh), node('small', T('itemsCount', mod.fields.length)));
  mod.fields.forEach(([k, label]) => body.append(buildFieldBox(k, label)));
  details.append(summary, body);
  $('groups').append(details);
});

// 渲染 04 图片主体（4 个互斥 Tab：人物 / 动物 / 物品 / 场景）
{
  const details = node('details'), summary = node('summary');
  details.open = true;
  details.id = 'subjectModule';
  summary.append(node('span', '04', 'no'), node('span', T('subjectModule')), node('small', T('tabsCount')));
  details.append(summary);

  const tabsBar = node('div', undefined, 'tabs-bar');
  tabsBar.setAttribute('role', 'tablist');
  for(const bar of [tabsBar, $('compactTabs')]) SUBJECT_TABS.forEach(tab => {
    const btn = node('button', tab.zh, 'tab-btn');
    btn.type = 'button';
    btn.dataset.tab = tab.id;
    btn.setAttribute('role', 'tab');
    btn.setAttribute('aria-selected', String(tab.id === activeTab));
    btn.onclick = () => {
      if(!ready())return;
      switchTab(tab.id);
      if(bar === $('compactTabs')){
        details.open=true;
        details.scrollIntoView({block:'start'});
      }
    };
    bar.append(btn);
  });
  details.append(tabsBar);

  const note = node('p', SUBJECT_TABS[0].noteZh, 'tab-note');
  note.id = 'subjectTabNote';
  details.append(note);

  SUBJECT_TABS.forEach(tab => {
    const panel = node('div', undefined, 'tab-panel fields');
    panel.dataset.tab = tab.id;
    panel.hidden = tab.id !== activeTab;
    tab.sections.forEach(sec => {
      if(sec.zh){
        const sh = node('div', sec.zh, 'subhead');
        sh.dataset.zh = sec.zh; sh.dataset.en = sec.en;
        panel.append(sh);
      }
      sec.fields.forEach(([k, label]) => panel.append(buildFieldBox(k, label)));
    });
    details.append(panel);
  });
  $('groups').append(details);
}

// 绑定全局点击关闭自定义下拉
document.addEventListener('mousedown', e => {
  if(!openCombo) return;
  const el = combos[openCombo]?.input || auxCombos[openCombo]?.input;
  if(el && !el.closest('.combo').contains(e.target)) closeAnyCombo();
});

// 绑定镜头预设与「更多预设」统一自定义下拉
const extraNames = Object.keys(presets).slice(5);
Object.entries(presets).slice(0, 5).forEach(([name, p]) => {
  const b = button(presetLabel(name), () => changeMany(p), '');
  b.dataset.key = name;
  $('presets').append(b);
});

registerAuxCombo(
  'otherPresets',
  $('otherPresetsInput'),
  $('otherPresetsMenu'),
  () => [{ value: '', label: T('morePresets') }, ...extraNames.map(n => ({ value: n, label: presetLabel(n) }))],
  () => selectedPresetKey,
  val => {
    if(!val){ updatePreset(); return; }
    changeMany(presets[val]);
    updatePreset();
  }
);

registerAuxCombo(
  'scope',
  $('scopeInput'),
  $('scopeMenu'),
  () => [{ value: '', label: T('allFields') }, ...allFieldDefs.map(d => ({ value: d.key, label: fieldLabel(d.key, d.zh) + ' · ' + getLangOptions(d.key, lang).length }))],
  () => scopeVal,
  val => { scopeVal = val; catVal = ''; auxCombos.scope.sync(); auxCombos.category.sync(); displayMatches(); }
);

registerAuxCombo(
  'category',
  $('catInput'),
  $('catMenu'),
  () => [{ value: '', label: T('allScenes') }, ...Array.from(new Set(tags.filter(Boolean))).map(t => ({ value: t, label: tagLabel(t) + ' · ' + tags.filter(x => x === t).length }))],
  () => catVal,
  val => { catVal = val; auxCombos.category.sync(); displayMatches(); }
);

function updatePreset(){
  const match = extraNames.find(n => matchesPreset(presets[n]));
  selectedPresetKey = match || '';
  const inp = $('otherPresetsInput');
  inp.placeholder = T('morePresets');
  inp.classList.toggle('changed', !!match);
  if(openCombo !== 'otherPresets') inp.value = match ? presetLabel(match) : '';
}

function applyLanguage(newLang){

  lang = newLang;
  try{localStorage.setItem(LANG_KEY, lang);}catch{}
  if(vocabReady)storeNotice();else storageError();
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  document.title = T('docTitle');
  $('langZh').title=$('langEn').title=T('footerHint');
  $('langZh').setAttribute('aria-pressed', String(lang === 'zh'));
  $('langEn').setAttribute('aria-pressed', String(lang === 'en'));
  $('brandSub').textContent = T('brandSub');
  $('reset').textContent = T('reset');
  $('save').textContent = T('save');
  $('presetsTitle').textContent = T('presetsTitle');
  $('presetsTitle').title=lang==='zh'?'只调整 01 画面与构图和 03 镜头与色彩':'Only updates framing, lens and color';
  $('compactTabs').setAttribute('aria-label',T('subjectModule'));
  updatePreview();
  $('libTitle').textContent = T('libTitle');
  $('find').textContent = T('find');
  $('extraSummary').textContent = T('extraSummary');
  $('extraLabel').childNodes[0].textContent = T('extraLabel') + '\n';
  $('extra').placeholder = T('extraPlaceholder');
  $('footerHint').textContent = T('footerHint');
  $('outTitle').textContent = T('outTitle');
  $('expand').textContent = expanded ? T('collapse') : T('expand');
  $('txt').textContent = T('txt');
  $('copyText').textContent = T('copy');
  $('shelfTitle').textContent = T('shelfTitle');
  $('csv').textContent = T('csv');
  $('done').textContent = T('done');
  $('query').placeholder = T('queryPlaceholder');
  for(const b of $('presets').children) b.textContent = presetLabel(b.dataset.key);

  // 更新 01-03 标题与 04 Tab 标题
  BASE_MODULES.forEach((mod, i) => {
    const det = $('groups').children[i];
    if(det){
      const sum = det.querySelector('summary');
      sum.children[1].textContent = lang === 'en' ? mod.en : mod.zh;
      sum.children[2].textContent = T('itemsCount', mod.fields.length);
    }
  });
  const subjSum = $('subjectModule').querySelector('summary');
  subjSum.children[1].textContent = T('subjectModule');
  subjSum.children[2].textContent = T('tabsCount');
  document.querySelectorAll('.tab-btn').forEach(b => b.textContent = tabLabel(b.dataset.tab));
  const curTabObj = SUBJECT_TABS.find(t => t.id === activeTab);
  if($('subjectTabNote') && curTabObj) $('subjectTabNote').textContent = lang === 'en' ? curTabObj.noteEn : curTabObj.noteZh;
  document.querySelectorAll('.subhead').forEach(sh => sh.textContent = lang === 'en' ? sh.dataset.en : sh.dataset.zh);

  allFieldDefs.forEach(d => {
    const c = combos[d.key];
    if(c){
      c.labelEl.textContent = fieldLabel(d.key, d.zh);
      c.input.placeholder = T('searchPlaceholder');
      c.findBtn.title = (lang === 'zh' ? '搜索' : 'Search ') + fieldLabel(d.key, d.zh);
    }
  });
  updateStatsAndScope();
  refresh();
  if(shelf.open) displayMatches();
}

$('langZh').onclick = () => switchLanguage('zh');
$('langEn').onclick = () => switchLanguage('en');
$('find').onclick = () => lookup();
$('browse').onclick = () => lookup('scene');
$('csv').onclick = () => download(wordTable(), 'text/csv;charset=utf-8', 'csv');
$('done').onclick = () => shelf.close();
query.oninput = displayMatches;
$('extra').oninput = () => { extra = $('extra').value; if(draft === null)renderPaper();else counts();checkpoint(true); };
$('reset').onclick = resetActive;
let previewOpen=false;
function updatePreview(){
  $('output').classList.toggle('preview-open',previewOpen);
  $('preview').textContent=T(previewOpen?'hidePreview':'preview');
  $('preview').setAttribute('aria-expanded',String(previewOpen));
}
function togglePreview(){
  if(previewOpen && !ready())return;
  closeAnyCombo();
  previewOpen=!previewOpen;
  updatePreview();
}
$('preview').onclick=togglePreview;
document.addEventListener('keydown',e=>{
  if(e.key==='Escape' && !document.querySelector('dialog[open]') && previewOpen && !shelf.open && !openCombo && $('preview').offsetWidth){
    togglePreview();
    if(!previewOpen)$('preview').focus();
  }
});
$('expand').onclick = () => {
  expanded = !expanded;
  $('output').classList.toggle('expanded',expanded);
  $('expand').textContent = expanded ? T('collapse') : T('expand');
};
function download(text, type, ext){
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = node('a'); link.href = url; link.download = 'Prompt-' + new Date().toISOString().replace(/\D/g, '').slice(0, 14) + '.' + ext;
  document.body.append(link); link.click(); link.remove(); setTimeout(() => URL.revokeObjectURL(url), 5000);
}
function exportPlan(){
  // 使用可读词条，导出仅含公共参数和当前主体。未指定的字段也明确记录。
  const selections={},plan=checkPlan();
  for(const d of allFieldDefs){
    const k=d.key;
    if(d.tab&&d.tab!==activeTab)continue;
    const i=state[k], custom=getCustomInfo(k,i);
    selections[k]={label:fieldLabel(k,d.zh),value:getOptionLabel(k,i),specified:i!==0,outputValue:getOptionLabel(k,plan.effective[k],outputLang()),
      source:custom?'custom':'builtin',...(custom?{id:custom.id}:{})};
  }
  const presetName=Object.keys(presets).find(n=>matchesPreset(presets[n]));
  return {format:'xunsense-prompt-3.3',language:outputLang(),uiLanguage:lang,autoOptimize:optimize,adjustments:plan.changes,activeTab,subject:tabLabel(activeTab),
    preset:presetName?presetLabel(presetName):null,selections,
    sections:contentSections().map(([title,text])=>({title,text,edited:title in overrides})),
    extra,prompt:promptText()};
}
$('save').onclick=()=>{
  if(ready()){download(JSON.stringify(exportPlan(),null,2),'application/json','json');recordUse(capture());}
};
$('txt').onclick=()=>{if(ready()&&promptText()){download(promptText(),'text/plain;charset=utf-8','txt');recordUse(capture());}};
$('copy').onclick = async () => {
  if(!ready()) return;
  const item=capture(), text=item.prompt;
  if(!text)return;
  try{ await navigator.clipboard.writeText(text); }
  catch{
    const area = node('textarea'); area.value = text; area.style.cssText = 'position:fixed;left:-9999px;top:0';
    document.body.append(area); area.select(); let ok = false;
    try{ ok = document.execCommand('copy'); }catch{} area.remove();
    if(!ok){
      const modal = node('dialog'), box = node('textarea');
      box.value = text; box.rows = 12; box.readOnly = true; modal.style.cssText = 'width:min(580px,94%);border:1px solid #dce4df;border-radius:14px';
      modal.append(lang === 'zh' ? '请按 ⌘C 或 Ctrl+C 复制全文' : 'Press ⌘C or Ctrl+C to copy', box, button(T('done'), () => modal.close()));
      modal.onclose = () => modal.remove(); document.body.append(modal); modal.showModal(); box.select(); return;
    }
  }
  recordUse(item);notify(T('copyDone'));
};

__WORKSPACE__
(async () => {
  await loadCustomVocab();
  startWorkspace();
})();
</script></body></html>"""


def build_html(*, has_api: bool = False):
    """独立页面使用浏览器词库，只有本地服务显式启用文件接口。"""
    sizes = {key: len(options) for _, rows in GROUPS for key, _, options in rows}
    for preset in PRESETS.values():
        for key, value in preset.items():
            if key not in sizes or not 0 <= value < sizes[key]:
                raise ValueError(f"预设选项无效 {key}={value}")
    data = json.dumps([GROUPS, EXTRA_TABS, PRESETS, TAGS, ART_START, PRESET_EN], ensure_ascii=False).replace("<", r"\u003c")
    web = Path(__file__).resolve().parent / "web"
    return (PAGE.replace("__HAS_API__", json.dumps(has_api))
            .replace("__WORKSPACE_STYLE__", (web / "workspace.css").read_text(encoding="utf-8"))
            .replace("__RULES__", (web / "rules.js").read_text(encoding="utf-8"))
            .replace("__WORKSPACE__", (web / "workspace.js").read_text(encoding="utf-8"))
            .replace("__DATA__", data))


class VocabStore:
    """读写失败时保留原文件。相邻的 .bak 是上一次有效快照。"""
    def __init__(self, path: Path):
        self.path = path
        self.backup = path.with_name(path.name + ".bak")
        self.lock = threading.Lock()
        self.valid_fields = set(OPTIONS)

    def _read_unlocked(self):
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            if self.backup.exists():
                raise ValueError("词库缺失，请检查备份文件")
            return []
        data = json.loads(raw.decode("utf-8-sig"))
        items = data.get("items") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise ValueError("词库格式错误")
        ids = set()
        for item in items:
            if (not isinstance(item, dict)
                    or not all(isinstance(item.get(k), str) and item[k].strip()
                               for k in ("id", "field", "lang", "text"))
                    or item["id"] in ids or item["lang"] not in ("zh", "en")
                    or item["field"] not in self.valid_fields):
                raise ValueError("词库条目无效，已停止写入")
            ids.add(item["id"])
        return items

    @staticmethod
    def _atomic_write(path, payload):
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)

    @contextmanager
    def _transaction(self):
        # 同一用户可能在不同端口启动多个实例。锁定独立文件，避免替换数据文件后失去锁。
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.with_name(self.path.name + ".lock").open("a+b") as lock:
                if os.name == "nt":
                    import msvcrt
                    if not lock.tell():
                        lock.write(b"0")
                        lock.flush()
                    lock.seek(0)
                    msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock, fcntl.LOCK_EX)
                yield self._read_unlocked()

    def _write_unlocked(self, items):
        payload = json.dumps({"items": items}, ensure_ascii=False, indent=2).encode()
        if self.path.exists():
            self._atomic_write(self.backup, self.path.read_bytes())
        self._atomic_write(self.path, payload)

    def list_items(self):
        with self.lock:
            return self._read_unlocked()

    def add_item(self, field: str, lang: str, text: str):
        if field not in self.valid_fields or lang not in ("zh", "en") or not isinstance(text, str) or not text.strip():
            raise ValueError("Invalid vocabulary entry")
        text = text.strip()
        with self._transaction() as items:
            for item in items:
                if item["field"] == field and item["lang"] == lang and item["text"].casefold() == text.casefold():
                    return item
            item = {"id": "c_" + uuid.uuid4().hex, "field": field, "lang": lang, "text": text}
            items.append(item)
            self._write_unlocked(items)
            return item

    def delete_item(self, item_id: str):
        with self._transaction() as items:
            keep = [it for it in items if it["id"] != item_id]
            if len(keep) == len(items):
                return False
            self._write_unlocked(keep)
            return True


def make_handler(html_bytes: bytes, store: VocabStore):
    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, code: int, payload: dict):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self):
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1024 * 1024:
                return {}
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(html_bytes)
            elif path == "/api/vocab":
                try:
                    self._send_json(200, {"items": store.list_items()})
                except (ValueError, OSError):
                    self._send_json(500, {"error": "Vocabulary unavailable. Check the data file and backup."})
            elif path == "/api/health":
                self._send_json(200, {"status": "ok", "version": "3.3"})
            else:
                self.send_error(404)

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path == "/api/vocab":
                try:
                    data = self._read_json()
                    item = store.add_item(data.get("field"), data.get("lang"), data.get("text"))
                    self._send_json(201, {"item": item})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
            else:
                self.send_error(404)

        def do_DELETE(self):
            path = self.path.split("?", 1)[0]
            if path == "/api/vocab":
                try:
                    data = self._read_json()
                    ok = store.delete_item(str(data.get("id", "")))
                    self._send_json(200, {"ok": ok})
                except Exception as exc:
                    self._send_json(400, {"error": str(exc)})
            else:
                self.send_error(404)

        def log_message(self, format, *args):
            pass

    return Handler


def start_server(host: str, port: int, data_file: Path, open_browser: bool):
    html_bytes = build_html(has_api=True).encode("utf-8")
    store = VocabStore(data_file)
    handler = make_handler(html_bytes, store)
    server = None
    chosen_port = port
    for candidate in ([port] if port == 0 else range(port, port + 20)):
        try:
            server = ThreadingHTTPServer((host, candidate), handler)
            chosen_port = server.server_address[1]
            break
        except PermissionError:
            raise
        except OSError:
            continue
    if server is None:
        raise RuntimeError(f"无法绑定端口 {port}-{port + 19}")
    display_host = "127.0.0.1" if host in ("0.0.0.0", "") else host
    url = f"http://{display_host}:{chosen_port}"
    if port and chosen_port != port:
        print(f"端口 {port} 已占用，改用 {chosen_port}。请在新页面中编辑词库。")
    print(f"XunSense 视觉提示词 V3.3 已启动 {url}")
    print(f"自定义词库文件: {data_file}")
    print("按 Ctrl+C 停止服务")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止。")
    finally:
        server.server_close()


def main():
    parser = argparse.ArgumentParser(description="启动本地视觉提示词编辑器服务，或导出独立 HTML")
    parser.add_argument("--export", type=Path, metavar="HTML", help="仅生成独立 HTML 文件")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1，局域网部署可设为 0.0.0.0）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    parser.add_argument("--data", type=Path, default=Path(__file__).resolve().parent / "custom_vocab.json", help="自定义词库 JSON 路径")
    parser.add_argument("--no-browser", action="store_true", help="启动服务时不自动打开浏览器")
    args = parser.parse_args()
    if args.export:
        dest = args.export.expanduser().resolve()
        if dest.suffix.lower() not in {".html", ".htm"}:
            parser.error("请指定 .html 或 .htm 文件")
        dest.write_text(build_html(), encoding="utf-8")
        print(dest)
    else:
        start_server(args.host, args.port, args.data.expanduser().resolve(), not args.no_browser)


if __name__ == "__main__":
    main()
