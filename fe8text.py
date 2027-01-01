"""火焰纹章 圣魔之光石（BE8J 汉化版）文本解码。地址来自本 ROM 反汇编，换版本需重新确认。"""
import collections
import difflib
import struct

TEXT_COUNT = 3339
# 字模 = BASE + ((hi-0x81)*128 + (lo-0x80)) * 0x54，见 0x08003E46/0x08003C24。每项前 0x2C 字节是对话字体（13×12），
# 后 0x28 字节是系统字体（11×13）；各自 [宽][高][宽][0] 后接每像素 2 位（3 = 笔画，2 = 阴影）
FONT_BASE = 0x577FF4


class Rom:
    def __init__(self, path):
        self.d = open(path, 'rb').read()
        self.tree = self.u32(0x6E0) - 0x08000000
        self.root = self.u32(self.u32(0x6DC) - 0x08000000) - 0x08000000
        self.table = self.u32(0x9FD0) - 0x08000000

    def u32(self, a):
        return struct.unpack_from('<I', self.d, a)[0]

    def u16(self, a):
        return struct.unpack_from('<H', self.d, a)[0]

    def raw(self, i):
        """第 i 条文本的原始字节（Huffman 解压后，不含结尾 0）。"""
        p = self.u32(self.table + i * 4)
        if p >= 0x88000000:  # 未压缩文本
            p -= 0x88000000
            return self.d[p:self.d.index(0, p)]
        p -= 0x08000000
        out, node, bit, cur = bytearray(), self.root, 0, self.d[p]
        while True:
            l, r = self.u16(node), self.u16(node + 2)
            if r & 0x8000:  # 叶子：低字节、高字节依次输出
                if l & 0xFF == 0:
                    return bytes(out)
                out.append(l & 0xFF)
                if l >> 8:
                    out.append(l >> 8)
                node = self.root
                continue
            b = (cur >> bit) & 1
            bit += 1
            if bit == 8:
                p, bit = p + 1, 0
                cur = self.d[p]
            node = self.tree + (r if b else l) * 4

    def glyph(self, code):
        """返回 (宽, 高, 像素行列表)，像素值 3=笔画 2=阴影。"""
        g = FONT_BASE + (((code >> 8) - 0x81) * 128 + (code & 0xFF) - 0x80) * 0x54
        w, h = self.d[g], self.d[g + 1]
        px = [(b >> (2 * i)) & 3 for b in self.d[g + 4:g + 0x2C] for i in range(4)]
        return w, h, [px[r * w:(r + 1) * w] for r in range(h)]


CHAPTER_DATA = 0x904E1C   # 章节数据：每章 0x94 字节，+0x70 章节名文本ID，+0x74 事件编号，+0x75 世界地图事件编号（见 0x08034520）
EVENT_TABLE = 0x907BC8    # 事件编号 -> 事件头（ChapterEventGroup），见 0x08034574
WM_EVENTS = (0x907F74, 0x908060)  # 世界地图事件：章前剧情、章节介绍，按 +0x75 取下标（0 号为空）
# 事件头：+0 回合 / +4 交谈 / +8 地点 / +0xC 其他事件表，+0x48 开场剧情，+0x4C 结束剧情


def event_header(rom, k):
    return rom.u32(EVENT_TABLE + 4 * rom.d[CHAPTER_DATA + k * 0x94 + 0x74]) - 0x08000000


UNIT_DEFS = range(0x08900000, 0x08930000)  # 部队配置所在区域：2 号槽里是部队配置时，CALL -1 不能当脚本走
MODE_CALLS = {0x08A603D4: 'hard', 0x08A60214: 'hard', 0x08A601F8: 'tut'}  # 只在困难模式（LoadReinforceHardMode、按困难模式调用 2 号槽）、
# 只在教学模式（序章第 1 回合敌方阶段才让奥尼尔登场）执行的公用子脚本


def walk(rom, ptr, out, slots=None, depth=0, mode=None):
    """线性走一遍事件脚本（不执行条件，CALL 展开），按顺序记下 (类型, 参数)：
    ('text', 文本ID)、('wm', 文本ID)、('caption', 文本ID)、('bg', 背景号)、('rema',)、('label'|'goto', 标签)、
    ('if', 标签, (子指令, 槽甲, 槽乙), 乙槽的值)、('check', (指令, 子指令, 参数))、('units', 部队配置指针, 只在哪个模式：None/'hard'/'tut')、('clee',)、('disa', 人物)；
    标签是 (脚本地址, 标签号)。指令 16 位一组：高 8 位指令号，再 4 位长度（单位 2 字节），低 4 位子指令。
    TEXTSHOW/BACG 的参数为 -1 时取 2 号槽（见 fireemblem8u Event_TextWithBG）。"""
    slots = {0: 0} if slots is None else slots
    a, pending = ptr - 0x08000000 if ptr >= 0x08000000 else ptr, set()
    scope = a  # 标签号只在同一段脚本内有效（公用子脚本里也有标签）
    for _ in range(4000):
        h, arg = rom.u16(a), rom.u16(a + 2)
        cmd, n, sub = h >> 8, (h >> 4) & 0xF, h & 0xF
        if n == 0:
            break
        if cmd == 0x01 and not pending:  # ENDA/ENDB：后面还有没到的跳转目标时继续
            break
        if cmd == 0x05:  # SVAL 槽, 值
            slots[arg] = rom.u32(a + 4)
            if arg == 2:  # 记下设值的位置：分支里各设一段文本、汇合后才 TEXTSHOW(-1) 时放回这里
                out.append(('s2', slots[2]))
        elif cmd == 0x06 and sub == 0:  # SADD 目标 = 甲 + 乙（各 4 位）
            slots[arg & 15] = slots.get(arg >> 4 & 15, 0) + slots.get(arg >> 8 & 15, 0)
        elif cmd == 0x07:  # 队列：SENQUEUE（子指令 0 指定槽、1 一号槽）排进去的文本由公用子脚本 SDEQUEUE 到 2 号槽逐个显示（雷纳克的雇用）。
            if sub in (0, 1):  # 子脚本里有分支，线性走读排不对出队顺序：入队时就按队列顺序记下
                t = slots.get(1 if sub else arg, 0)
                if 0x700 <= t < TEXT_COUNT:
                    out.append(('text', t))
            elif sub == 2:
                slots[arg] = 0
        elif cmd in (0x0A, 0x0B) and depth < 6:  # CALL / ENQUEUE_CALL 子脚本，目标为负时取 2 号槽（教学模式的公用子脚本 0x08A601F8 就这样调用）
            p = rom.u32(a + 4)
            p = slots.get(2, 0) if p >= 0x80000000 else p
            if 0x08000000 <= p < 0x09000000 and p not in UNIT_DEFS:
                walk(rom, p, out, slots, depth + 1, mode or MODE_CALLS.get(p))
        elif cmd == 0x1B and sub in (0, 1):
            t = slots.get(2, 0) if arg == 0xFFFF else arg
            alts = [j for j in range(slots.get('shown', 0), len(out)) if out[j][0] == 's2' and 0x700 <= out[j][1] < TEXT_COUNT]
            if arg == 0xFFFF and len(alts) > 1 and t in {out[j][1] for j in alts}:  # 如第4章 CHECK_ALIVE 后 2 号槽设 #096D 或 #096E
                for j in alts:
                    out[j] = ('text', out[j][1])
            elif 0 < t < TEXT_COUNT and (arg != 0xFFFF or t >= 0x700):  # 槽里也可能是别的值（线性走读不执行条件）
                out.append(('text', t))
            slots['shown'] = len(out)
        elif cmd == 0x1B and sub == 2 or cmd == 0x1A and sub == 1:  # REMA / REMOVEPORTRAITS：清除头像
            out.append(('rema',))
        elif cmd == 0x21:
            out.append(('bg', slots.get(2, 0) if arg == 0xFFFF else arg))
        elif cmd == 0x2C:  # LOAD1/LOAD2…：载入部队，指针为 -1 时取 2 号槽（LoadReinforce）
            p = rom.u32(a + 4)
            p = slots.get(2, 0) if p >= 0x80000000 else p
            if p in UNIT_DEFS:
                out.append(('units', p, mode))
        elif cmd == 0x34 and sub == 0xC:  # CLEE：撤下全部敌军（序章开场先演一段过场，再清场摆正式的敌军）
            out.append(('clee',))
        elif cmd == 0x34 and sub in (0xD, 0xE, 0xF) and arg < 0x100:  # KILL / DISA_IF / DISA 人物：撤下一个单位（第2章开场的帕滋帕）
            out.append(('disa', arg))
        elif cmd == 0x3A and sub == 1 and 0 < arg < TEXT_COUNT:  # BROWNBOXTEXT：地名、「三年前」之类的字幕（NOTIFY 提示不收）
            out.append(('caption', arg))
        elif cmd in (0x03, 0x33, 0x19):  # 条件判断前的检查：(指令, 子指令, 参数)，结果放进 C 号槽
            out.append(('check', (cmd, sub, arg)))
        elif cmd == 0xC6:
            out.append(('wm', rom.u16(a + 4)))
        elif cmd == 0x08:
            pending.discard(arg); out.append(('label', (scope, arg)))
        elif cmd == 0x09:
            pending.add(arg); out.append(('goto', (scope, arg)))
        elif cmd == 0x0C:  # BEQ/BNE… 标签, 槽甲, 槽乙：另记下乙槽此时的值（如 SVAL 设的篇章号）
            pending.add(arg); out.append(('if', (scope, arg), (sub, rom.u16(a + 4), rom.u16(a + 6)), slots.get(rom.u16(a + 6), 0)))
        a += n * 2
    return out


def tokens(s):
    """切分成 (类型, 字节)：'char' 双字节字，'ctl' 控制码（含参数）。"""
    k = 0
    while k < len(s):
        b = s[k]
        if b == 0x10:
            yield 'ctl', s[k:k + 3]; k += 3
        elif b == 0x80:
            yield 'ctl', s[k:k + 2]; k += 2
        elif b >= 0x20:
            yield 'char', s[k:k + 2]; k += 2
        else:
            yield 'ctl', s[k:k + 1]; k += 1


CHAR_TABLE, CLASS_TABLE, ITEM_TABLE = 0x858288, 0x85B668, 0x85E068  # 条目大小 0x34 / 0x54 / 0x24（tblkit scan）
# [OpenX] 0x08–0x0F 选中位置；0x80 0x0A–0x11 [MoveX] 把当前头像移到对应位置
MOVE_TO = {0x0A: 0x08, 0x0B: 0x09, 0x0C: 0x0A, 0x0D: 0x0B, 0x0E: 0x0C, 0x0F: 0x0D, 0x10: 0x0E, 0x11: 0x0F}
INLINE = {0x05: '{金额}', 0x22: '{道具}'}


def load_tbl(path):
    return {int(l[:4], 16): l[5:].rstrip('\n') for l in open(path, encoding='utf-8') if '=' in l}


def char(tbl, b):
    return tbl.get(b[0] << 8 | b[1]) or (b.decode('latin-1') if b[0] < 0x80 else '〓')


def text(rom, tbl, i):
    """不含控制码的纯文本，换行保留。"""
    out = []
    for kind, b in tokens(rom.raw(i)):
        if kind == 'char':
            out.append(char(tbl, b))
        elif b == b'\x01':
            out.append('\n')
        elif b[0] == 0x80 and b[1] in INLINE:
            out.append(INLINE[b[1]])
    return ''.join(out).strip()


def table(rom, tbl, base, size, num_off):
    """遍历人物/职业/道具表，返回 [(编号, 名称文本ID, 条目地址)]。"""
    rows, k = [], 1
    while rom.d[base + k * size + num_off] == k and rom.u16(base + k * size) < TEXT_COUNT:
        a = base + k * size
        rows.append((k, rom.u16(a), a)); k += 1
    return rows


def fmt(lines):
    return '\n'.join(f'{sp}：{s}' if sp else s for sp, s in lines)


def script(rom, tbl, i, faces, state=None, voice=None):
    """转成剧本行：[(说话人或None, 台词), ...]。faces: 头像编号 -> 人名。
    state: 场景里已显示的头像 {'slots', 'cur'}，传入则沿用并更新（同一场景跨多条文本时）。
    voice: 从没有头像的位置开口时的说话人（如「画外音」），默认不标。"""
    state = {'slots': {}, 'cur': None} if state is None else state
    lines, buf, slots, cur = [], [], state['slots'], state['cur']
    for slot, name in SLOT_FIXES.get(i, {}).items():  # 本段从未加载、只能按同组场景补上的位置
        slots.setdefault(slot, name)
    speaker = slots.get(cur)
    fresh = set()  # 本段文本里加载过头像的位置
    seen = set(slots)  # 本段里有人站过的位置：人移走后又从这里开口的，多半还是那个人，不算画外音
    off = lambda c: slots.get(c, voice if c not in seen else None)
    pending_name = None  # 0x80 0x23 后第一行是名字标签

    def flush():
        s = ''.join(buf).strip()
        if s:
            lines.append((speaker, s))
        buf.clear()

    for kind, b in tokens(rom.raw(i)):
        if kind == 'char':
            (pending_name if pending_name is not None else buf).append(char(tbl, b))
            continue
        c = b[0]
        if c == 0x01:
            if pending_name is not None:
                flush(); speaker = ''.join(pending_name).rstrip('：:'); pending_name = None
        elif c in (0x02, 0x03):
            flush()
        elif 0x08 <= c <= 0x0F:
            flush(); cur = c; speaker = off(c)
        elif c == 0x10:
            flush(); face = b[1] + (b[2] << 8) - 0x100
            name = faces.get(face, '头像%02X' % face)
            for k in [k for k, v in slots.items() if v == name and name and k not in fresh]:
                del slots[k]  # 角色在本段换了位置：从上一段继承来的旧位置作废
            slots[cur] = name; speaker = name; fresh.add(cur); seen.add(cur)
        elif c == 0x11:
            flush(); slots.pop(cur, None); speaker = None
        elif c == 0x80:
            if b[1] in INLINE:
                buf.append(INLINE[b[1]])
            elif b[1] == 0x23:
                flush(); pending_name = []
            elif b[1] in MOVE_TO:  # 移到有人的位置时两人互换
                flush(); to = MOVE_TO[b[1]]
                seen.update((cur, to))
                moving = slots.pop(cur, None)
                if moving is not None:  # 原位置已空（重复的移动指令）时不互换，只切换当前位置
                    other = slots.pop(to, None)
                    slots[to] = moving
                    if other is not None:
                        slots[cur] = other
                cur, speaker = to, off(to)
    flush()
    state['cur'] = cur
    if i in SPEAKER_FIXES:
        lines = [(SPEAKER_FIXES[i].get(s, sp), s) for sp, s in lines]
    return lines


# 本段文本没加载、但同组场景里固定由该角色站的位置：文本ID -> {位置: 说话人}
SLOT_FIXES = {}
# 原文站位码与实际站位对不上、推断不出的个别段落，按剧情手动指定：文本ID -> {台词: 说话人}
SPEAKER_FIXES = {
    0x98A: {'……呃……': '娜塔莎'},  # 第一句从没载入头像的 0C 开口：#0989（娜塔莎在队时的同一场面）里她站 0C，这段的头像改放在 0B
    0x9C5: {'城内有人过来了……': '塞思'},  # 塞思从 08 移走后又从 08 开口，接着艾瑞珂问「是敌兵吗！」
    0xAD4: {'没那么多钱。': '伊弗列姆'},  # 雇用雷纳克的三种结果之一，接在 #0AD5「怎么办呢……」后面（排在 #0AD7 之后，0C 的伊弗列姆已被清除）
}


def face_names(rom, tbl):
    """头像编号 -> 人名：人物表 +6 的头像号，其余手动补。"""
    faces = {}
    for _, name_id, a in table(rom, tbl, CHAR_TABLE, 0x34, 4):
        if rom.u16(a + 6):
            faces.setdefault(rom.u16(a + 6), text(rom, tbl, name_id))
    faces.update(FACE_NAMES)
    return faces


# 人物表里没有的头像：头像号 -> 名字。逐个渲染出脸、对照台词认的
FACE_NAMES = {
    0x01: '？？？',  # 剪影：看不见的人（#0B0A 奥尔森的妻子、#0B51 黑暗中的阿维）
    0x0B: '梅米',  # 哭脸（#0C89「呜……科曼……」）
    0x0D: '科曼', 0x17: '弗鲁迪',  # 打哈欠（#0C62、#0C21 下一句对方叫出名字）
    0x12: '娜塔莎',  # 和 0x11 是同一张图：娜塔莎在第5章阵亡时，结束剧情里换成临终的她把话带到（#098A，塞思「她已经死了」；她在队时是 #0989）
    0x28: '梅尔',  # #0BC9 伊弗列姆介绍她
    0x2D: '艾瑞珂', 0x2E: '伊弗列姆', 0x2F: '诺鲁', 0x51: '利昂', 0x4F: '彼加尔德', 0x50: '彼加尔德',  # 回忆场面的配色
    0x4A: '穆尔瓦',  # #0B69 利昂说出他的名字
    0x58: '依修梅娅',  # 临终（#0A52「约……约书亚……」）
    **{k: '村民' for k in range(0x59, 0x65)},
    0x65: '安娜',  # 红马尾、手托下巴；存档、中断等系统提示
    # 杂兵头像不分国家：6C 既是古拉德兵也是卡尔奇诺兵，6E 有古拉德兵（#0A65）也有奥尔森的卫兵（#0AFC），
    # 70 在弗雷利亚（#0BC9）、罗斯顿（#0A3A、#0B51）都出现
    **{k: '士兵' for k in (0x6B, 0x6C, 0x6E, 0x70)},
    0xFEFF: '（当前角色）',  # [LoadFace 0xFFFF]：触发事件的单位
}


def reuses_faces(raw):
    """文本在加载某个位置的头像之前就用到了它（说话/清除/移动）：说明接着上一段的场面。"""
    loaded, cur = set(), None
    for kind, b in tokens(raw):
        if kind == 'char':
            if cur is not None and cur not in loaded:
                return True
        elif 0x08 <= b[0] <= 0x0F:
            cur = b[0]
        elif b[0] == 0x10:
            loaded.add(cur)
        elif (b[0] == 0x11 or (b[0] == 0x80 and b[1] in MOVE_TO)) and cur is not None and cur not in loaded:
            return True
    return False


EVENT_LIST_LEN = (1, 3, 3, 4, 4, 3, 3, 3, 3, 3, 3, 3, 3, 3, 3, 4, 4)  # 事件表各类条目的长度（字），fireemblem8u gEventListCmdInfoTable
LIST_KINDS = {0: 'turn', 4: 'talk', 8: 'loca', 0xC: 'misc', 0x10: 'misc', 0x14: 'misc', 0x18: 'misc'}  # 0x10～0x18：选中单位、选定目的地、移动后
TUTORIAL_LIST = 0x1C  # 事件头 +0x1C：教学模式的脚本指针数组（0 结束），见 fireemblem8u ChapterEventGroup


def event_lists(rom, k):
    """第 k 章事件头里各张事件表的条目：[(类型, 条目地址, 条目指令, 脚本指针)]。宝箱（7）、商店（0xA）的指针不是脚本。"""
    h, out = event_header(rom, k), []
    for off, kind in LIST_KINDS.items():
        e = rom.u32(h + off) - 0x08000000
        while 0 <= e < len(rom.d) and 0 < rom.u16(e) < len(EVENT_LIST_LEN):
            c, p = rom.u16(e), rom.u32(e + 4)
            if c not in (7, 0xA) and 0x08000000 <= p < 0x09000000:
                out.append((kind, e, c, p))
            e += EVENT_LIST_LEN[c] * 4
    return out


def clears_flag(rom, p, f):
    """脚本 p（不展开子脚本）里有没有 ENUF f（清除旗标）。"""
    a = p - 0x08000000
    for _ in range(2000):
        h = rom.u16(a)
        if h >> 4 & 15 == 0 or h == 0x0120:
            return False
        if h == 0x0221 and rom.u16(a + 2) == f:
            return True
        a += (h >> 4 & 15) * 2
    return False


def chapter_scripts(rom, k, names=None):
    """第 k 章的全部脚本，按播放顺序：[(类型, 指针, 标签)]。世界地图（章前剧情、章节介绍）→ 开场 → 地图上的事件 → 结束剧情。
    标签：交谈【A与B交谈】、拜访【村庄】【民家】、回合事件【第n回合】。"""
    names = names or {}
    wm = rom.d[CHAPTER_DATA + k * 0x94 + 0x75]
    out = [('wm', rom.u32(t + 4 * wm), '【世界地图】') for t in WM_EVENTS if wm and rom.u32(t + 4 * wm)]
    h = event_header(rom, k)
    out.append(('open', rom.u32(h + 0x48), ''))
    for kind, e, c, p in event_lists(rom, k):
        tag = ''
        if kind == 'talk' and rom.d[e + 8] in names and rom.d[e + 9] in names:  # [3, 旗标][脚本][角色A, 角色B]
            tag = f'【{names[rom.d[e + 8]]}与{names[rom.d[e + 9]]}交谈】'
        elif c in (5, 6) and rom.u16(e + 10) == 0x10:  # [5/6, 旗标][脚本][x, y, 地形指令]，0x10 = 拜访
            tag = '【村庄】' if c == 6 else '【民家】'
        elif kind == 'turn' and c == 2 and rom.d[e + 8]:  # [2, 旗标][脚本][起始回合, 结束回合, 阶段（0 我方、0x40 友军、0x80 敌方）]
            a, b, ph = rom.d[e + 8], rom.d[e + 9], {0x40: '・友军阶段', 0x80: '・敌方阶段'}.get(rom.d[e + 10], '')
            tag = f'【第{a}回合{ph}】' if b in (0, a) else f'【第{a}回合起{ph}】' if b == 0xFF else f'【第{a}～{b}回合{ph}】'
            f = rom.u16(e + 2)  # 有旗标、不限结束回合的：开场先设旗标，等别的事件清掉旗标后才在下一个该阶段触发（如进入区域后出增援）
            by = [cc for kk, ee, cc, pp in event_lists(rom, k) if f and b == 0xFF and pp != p and clears_flag(rom, pp, f)]
            if by:  # 自己也清旗标的会接着再触发，由计数器决定共几次（如第13章艾瑞珂篇的增援）
                tag = f'【{"我方进入指定区域后" if 0xB in by else "满足条件后"}{"，连续数回合" if clears_flag(rom, p, f) else ""}{ph}】'
        out.append((kind, p, tag))
    t = rom.u32(h + TUTORIAL_LIST) - 0x08000000
    while 0 <= t < len(rom.d) and 0x08000000 <= rom.u32(t) < 0x09000000:
        out.append(('tut', rom.u32(t), '【教学模式】'))
        t += 4
    out.append(('end', rom.u32(h + 0x4C), ''))
    seen, res = set(), []
    for kind, p, tag in out:
        if p not in seen:
            seen.add(p); res.append((kind, p, tag))
    return res


E_TAG, I_TAG = '【艾瑞珂篇】', '【伊弗列姆篇】'
FRELIA = 0x38  # 弗雷利亚城：第1章、第8章结束后的幕间，按事件旗标 0x88 分成两段（见 0x38 开场脚本），分别接在这两章后面
EPILOGUE_SCENES = (0x08A72434, 0x08A72544)  # 片尾剧情（终章之后、个人结局之前）：0x08009DF8 按篇章（0x0202BCEC+0x1B，2/3）选一个
G0, GE, GI, GM = '序章～第8章', '艾瑞珂篇', '伊弗列姆篇', '第15章～终章'


def C(label, group, *ks, extra=(), scripts=()):
    """一页剧情：ks 是章节序号（两个时是同一章的艾瑞珂篇、伊弗列姆篇两份事件，合并成一页）；
    extra: [(章节序号, 只收的文本ID)]，接在本章后面的幕间；scripts: 不属于任何章节的脚本指针。"""
    return {'label': label, 'group': group, 'ks': list(ks), 'extra': list(extra), 'scripts': list(scripts)}


# 按游戏中的播放顺序（与 Serenes Forest 的章节表核对过：第5章在第5章外传之前；第9～14章两篇各不相同）
CHAPTERS = [
    C('序章', G0, 0x00), C('第1章', G0, 0x01, extra=[(FRELIA, {0x87F, *range(0xBBF, 0xBC2)})]),
    C('第2章', G0, 0x02), C('第3章', G0, 0x03), C('第4章', G0, 0x04), C('第5章', G0, 0x06), C('第5章外传', G0, 0x05),
    C('第6章', G0, 0x07), C('第7章', G0, 0x08), C('第8章', G0, 0x09, extra=[(FRELIA, set(range(0xBC6, 0xBD5)))]),
    *[C(f'第{n}章（艾瑞珂篇）', GE, k) for n, k in zip(range(9, 15), (0x0A, 0x0B, 0x3D, 0x0C, 0x0D, 0x0E))],
    *[C(f'第{n}章（伊弗列姆篇）', GI, k) for n, k in zip(range(9, 15), (0x17, 0x18, 0x3E, 0x19, 0x1A, 0x1B))],
    *[C(f'第{n}章', GM, k, k + 0x0D) for n, k in zip(range(15, 21), range(0x0F, 0x15))],
    C('终章・前篇', GM, 0x15, 0x22), C('终章・后篇', GM, 0x16, 0x23), C('尾声', GM, scripts=EPILOGUE_SCENES),
]
STORY_TEXTS = range(0x8C0, 0xC12)  # 剧情文本按章节连续编号（之前是世界地图旁白，之后是支援）
# 不经过章节事件、按编号也归不对的文本：文本ID -> (章节序号, 标签)
TEXT_CHAPTER = {
    0x899: (0x0F, '【艾瑞珂篇】【世界地图・未使用】'),  # ROM 里没有引用：艾瑞珂篇第15章的世界地图事件是空的（伊弗列姆篇是 #08B1）
    **{t: (0x09, '【选择篇章】') for t in range(0xBD5, 0xBD9)},  # 第8章后弗雷利亚城选择篇章的菜单（#0BD4 之后）
}
# 见习职业分支转职时的台词：0x1F6D2C 的表每行依次是罗斯、阿米莉娅、尤恩的一句（罗斯少一句，填 -1）
TRAINEE_LINES = {'罗斯': range(0xC04, 0xC08), '阿米莉娅': range(0xC08, 0xC0D), '尤恩': range(0xC0D, 0xC12)}
BG_COUNT = 0x36


def chapter_events(rom, k, names):
    """第 k 章按播放顺序的事件，每段脚本前插一个 ('script', 标签, 类型)。"""
    out = []
    for kind, p, tag in chapter_scripts(rom, k, names):
        out.append(('script', tag, kind))
        walk(rom, p, out)
    return out


def branch_tags(ev, names):
    """条件分支 -> {事件下标: 标签}。对每个条件判断，分别求「跳转」和「不跳转」各自能走到、而另一边走不到的台词，
    两边都有台词才算一个分支（游戏中两边只会出现一边）。判断前是篇章检查（CHECK_MODE：2 艾瑞珂篇、3 伊弗列姆篇）
    或角色检查（CHECK_ALIVE / CHECK_ACTIVEID，结果 1 为是）时标出具体条件，其余标【分支n·情况1/2】。
    只有一边有台词的，只标「是」的一边：出击检查（CHECK_DEPLOYED）【X出击时】（终章后篇每人一句）、
    教学模式（CHECK_TUTORIAL，早期章节的操作说明和配套剧情）【教学模式】、困难模式（CHECK_HARD）【困难模式】，其余不标。"""
    def target(i, lab):
        return next((j for j in range(i + 1, len(ev)) if ev[j][0] == 'label' and ev[j][1] == lab), None)

    def reach(start):
        seen, todo = set(), [start]
        while todo:
            i = todo.pop()
            if i is None or i >= len(ev) or i in seen or ev[i][0] == 'script':
                continue
            seen.add(i)
            if ev[i][0] == 'goto':
                todo.append(target(i, ev[i][1]))
            else:
                todo.append(i + 1)
                if ev[i][0] == 'if':
                    todo.append(target(i, ev[i][1]))
        return {i for i in seen if ev[i][0] in ('text', 'wm')}

    tags, n = {}, 0
    for i, e in enumerate(ev):
        if e[0] != 'if':
            continue
        then, jump = reach(i + 1), reach(target(i, e[1]))
        then, jump = then - jump, jump - then
        chk = next((ev[j][1] for j in range(i - 1, max(i - 4, -1), -1) if ev[j][0] == 'check'), None)
        sub, val = e[2][0], e[3]
        on_jump = (sub == 0) == (val == 1)  # BEQ 在 C == 值 时跳转，BNE 相反：跳转一侧是否为「是」
        if not then or not jump:
            one = {(0x19, 7): '【教学模式】', (0x19, 2): '【困难模式】'}.get(chk and chk[:2])
            if chk and chk[:2] == (0x33, 3) and chk[2] in names:
                one = f'【{names[chk[2]]}出击时】'
            if one and val in (0, 1) and sub in (0, 1):
                for p in jump if on_jump else then:
                    tags.setdefault(p, []).append(one)
            continue
        if chk == (0x19, 0, 0) and val in (2, 3) and sub in (0, 1):
            mine, other = {2: E_TAG, 3: I_TAG}[val], {2: I_TAG, 3: E_TAG}[val]
            sides = (other, mine) if sub == 0 else (mine, other)  # (不跳转, 跳转)
        elif chk and chk[:2] in ((0x33, 2), (0x33, 3), (0x33, 4)) and chk[2] in names and val in (0, 1) and sub in (0, 1):
            who = names[chk[2]]
            yes, no = {2: (f'【{who}在队时】', f'【{who}不在队时】'), 3: (f'【{who}出击时】', f'【{who}未出击时】'),
                       4: (f'【{who}的情况】', f'【{who}以外的情况】')}[chk[1]]
            sides = (no, yes) if on_jump else (yes, no)
        elif chk == (0x03, 1, 2) and val in (0, 1) and sub in (0, 1):  # CHECK_EVENTID(EVFLAG_DEFEAT_BOSS)
            sides = ('【未击败首领时】', '【击败首领后】') if on_jump else ('【击败首领后】', '【未击败首领时】')
        else:
            n += 1
            sides = (f'【分支{n}·情况1】', f'【分支{n}·情况2】')
        for side, ps in zip(sides, (then, jump)):
            for p in ps:
                tags.setdefault(p, []).append(side)
    return {p: ''.join(dict.fromkeys(v)) for p, v in tags.items()}


def scene_story(rom, tbl, faces, ev, names, only=None):
    """一串事件 -> (剧情 [(文本ID, 标签, 剧本行)], 背景 {文本ID: 'bg/NN'})。
    说话人状态：换背景、清除头像（REMA）或新的一段脚本是新场面；文本没载入就开口时，同一场面接着用上一段的头像，
    新场面里则是画面外的声音（画外音）。分支跳转时保存状态，到标签处恢复。"""
    story, bgs, seen = [], {}, set()
    btags = branch_tags(ev, names)
    copy = lambda st: st and {'slots': dict(st['slots']), 'cur': st['cur']}
    state, saved, dead, new_scene, bg, shown_bg, caption, stag, kind = None, {}, False, True, None, None, '', '', ''
    for pos, e in enumerate(ev):
        op = e[0]
        if op == 'script':
            state, saved, dead, new_scene, bg, shown_bg, caption, stag, kind = None, {}, False, True, None, None, '', e[1], e[2]
        elif op == 'bg':
            bg, new_scene = (f'bg/{e[1]:02d}' if e[1] < BG_COUNT else None), True
        elif op == 'rema':
            new_scene = True
        elif op == 'caption':
            caption = text(rom, tbl, e[1]).replace('\n', '')
        elif op in ('label', 'goto', 'if'):
            if op == 'label' and e[1] in saved:
                if dead or not state:  # 只能从跳转进入
                    state = copy(saved[e[1]])
                elif saved[e[1]]:  # 分支汇合：顺流路径为准，空着的位置用跳转路径的头像补上
                    state = {'slots': {**saved[e[1]]['slots'], **state['slots']}, 'cur': state['cur']}
            elif op != 'label':
                saved[e[1]] = copy(state)
            dead = op == 'goto'
        elif op in ('text', 'wm'):
            t, dead = e[1], False
            if only is not None and t not in only:
                continue
            reuse = reuses_faces(rom.raw(t))
            st = state if reuse and not new_scene and state else {'slots': {}, 'cur': None}
            lines = script(rom, tbl, t, faces, st, '画外音' if reuse and new_scene else None)
            state, new_scene = st, False
            if t not in seen and lines:
                b = btags.get(pos, '')
                story.append((t, (stag if stag not in b else '') + b + (f'〔{caption}〕' if caption else ''), lines))
                if bg is not None and bg != shown_bg:
                    bgs[t] = shown_bg = bg
                caption = ''
                if kind not in ('wm', 'tut'):  # 世界地图、教学模式的每段都标；交谈、村庄、回合只标第一段
                    stag = ''
            seen.add(t)
    return story, bgs


def merge_routes(a, b):
    """两篇的剧情按文本顺序对齐合并：两篇都有的不标，只在一篇出现的标【艾瑞珂篇】【伊弗列姆篇】。"""
    ia, ib = [t for t, *_ in a], [t for t, *_ in b]
    sa, sb, out, done = set(ia), set(ib), [], set()
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ia, ib, autojunk=False).get_opcodes():
        for (t, tag, lines), mine, other in [*((x, E_TAG, sb) for x in a[i1:i2]), *((x, I_TAG, sa) for x in b[j1:j2])]:
            if t not in done:
                done.add(t)
                out.append((t, tag if op == 'equal' or t in other else mine + tag, lines))
    return out


BATTLE_TABLE, DEATH_TABLE, SUPPORT_TABLE = 0xA5E7E0, 0xA5EE70, 0xA5F230  # 见 0x08086978 / 0x080869F8 / 0x08086A50，都以 0xFFFF 结束
# 战斗对话 16 字节 [A u16][B u16][章节 u16][旗标 u16][文本 u16][-][事件指针]：A、B 为 0 表示任意单位，章节 0xFF 任意、0xFE 三角攻击
# 阵亡台词 12 字节 [人物 u16][路线][章节][旗标 u16][文本 u16][事件指针]：路线、章节 0xFF 表示任意
# 支援 16 字节 [A u16][B u16][C、B、A 文本 u16×3][-]…（fireemblem8u SupportTalkEnt）


def quote_tables(rom, tbl):
    """战斗对话 / 阵亡台词 / 支援表 -> (文本标签, 文本所属章节, 支援 [(角色A, 角色B, [(等级, 文本ID)])], 人物名)。
    章节为 None 表示不限章节（0xFF 任意、0xFE 三角攻击）；0x40、0x41 是剧情里的强制战斗（序章沃尔塔 × 塞思等），不记章节、按编号归章。"""
    names = {k: text(rom, tbl, nid) for k, nid, _ in table(rom, tbl, CHAR_TABLE, 0x34, 4)}
    tags, chapter, supports = {}, {}, []
    e = BATTLE_TABLE
    while rom.u16(e) != 0xFFFF:
        a, b, ch, t = rom.u16(e), rom.u16(e + 2), rom.u16(e + 4), rom.u16(e + 8)
        if 0 < t < TEXT_COUNT:
            tags.setdefault(t, ('【三角攻击】' if ch == 0xFE else '【战斗对话】') + ' × '.join(names.get(x, '?') for x in (a, b) if x))
            if ch < 0x40 or ch >= 0xFE:
                chapter.setdefault(t, ch if ch < 0x40 else None)
        e += 16
    e = DEATH_TABLE
    while rom.u16(e) != 0xFFFF:
        pid, ch, t = rom.u16(e), rom.d[e + 3], rom.u16(e + 6)
        if 0 < t < TEXT_COUNT:
            tags.setdefault(t, f'【阵亡台词】{names.get(pid, "?")}')
            if ch < 0x40 or ch == 0xFF:
                chapter.setdefault(t, ch if ch < 0x40 else None)
        e += 12
    e = SUPPORT_TABLE
    while rom.u16(e) != 0xFFFF:
        levels = [(lv, rom.u16(e + 4 + 2 * j)) for j, lv in enumerate('CBA') if 0 < rom.u16(e + 4 + 2 * j) < TEXT_COUNT]
        supports.append((rom.u16(e), rom.u16(e + 2), levels))
        e += 16
    return tags, chapter, supports, names


def build_pages(rom, tbl, faces):
    """整理成页面：[{'name', 'title', 'sections': [(小标题, [(文本ID, 标签, 剧本行)])], 'bgs', 'group',
    'index': [(分组名, [(链接文字, 第几个小标题)])]（可选，网页顶部的索引）}]。两篇共用的文本只在合并页出现一次，其余每条只出现一次。"""
    tags, table_ch, supports, names = quote_tables(rom, tbl)
    page_of = {k: n for n, c in enumerate(CHAPTERS) for k in c['ks']}
    done, pages = set(), []

    def entries(ids, tag=None, carry=False):
        out, st, prev = [], None, None
        for t in ids:
            if not (carry and prev == t - 1 and reuses_faces(rom.raw(t))):  # 编号紧接上一段、没载入就开口：接着上一段的场面
                st = {'slots': {}, 'cur': None}
            lines, prev = script(rom, tbl, t, faces, st), t
            if t not in done and lines:
                out.append((t, tag(t) if tag else tags.get(t, ''), lines))
            done.add(t)
        return out

    stories = []
    for c in CHAPTERS:
        parts = [scene_story(rom, tbl, faces, chapter_events(rom, k, names), names) for k in c['ks']]
        parts += [scene_story(rom, tbl, faces, walk(rom, p, [('script', '', 'open')]), names) for p in c['scripts']]
        story = merge_routes(parts[0][0], parts[1][0]) if len(parts) == 2 else [x for s, _ in parts for x in s]
        bgs = {t: b for _, bg in reversed(parts) for t, b in bg.items()}
        for k, only in c['extra']:
            s, bg = scene_story(rom, tbl, faces, chapter_events(rom, k, names), names, only)
            story, bgs = story + s, {**bgs, **bg}
        stories.append((story, bgs))
        done.update(t for t, *_ in story)

    # 每页剧情的起始编号：只看本页独有的文本（两篇的第13、14章等会用到别章的文本，如 #09E8、#0A58）
    count = collections.Counter(t for s, _ in stories for t, *_ in s)
    starts = sorted((min((t for t, *_ in s if t in STORY_TEXTS and count[t] == 1), default=STORY_TEXTS.stop), n)
                    for n, (s, _) in enumerate(stories))
    sup_ids = {t for _, _, lv in supports for _, t in lv}
    leftovers = {}
    trainee = {t for ids in TRAINEE_LINES.values() for t in ids}
    for t in [*STORY_TEXTS, *TEXT_CHAPTER]:
        if t in done or t in sup_ids or not rom.raw(t):
            continue
        if t in TEXT_CHAPTER:
            n, tags[t] = page_of[TEXT_CHAPTER[t][0]], TEXT_CHAPTER[t][1]
        elif t in table_ch:  # 不限章节的（None）放阵亡台词页
            n = page_of.get(table_ch[t])
        elif t in trainee:
            continue
        else:
            n = max((s for s in starts if s[0] <= t), default=starts[0])[1]
        if n is not None:
            leftovers.setdefault(n, []).append(t)
    for n, (c, (story, bgs)) in enumerate(zip(CHAPTERS, stories)):
        title = text(rom, tbl, rom.u16(CHAPTER_DATA + c['ks'][0] * 0x94 + 0x70)) if c['ks'] else ''
        sections = [('剧情', story)]
        rest = entries(leftovers.get(n, []), carry=True)
        if rest:
            sections.append(('本章其他文本（战斗对话、阵亡台词等）', rest))
        label = f'{c["label"]}　{title}' if title else c['label']
        pages.append({'name': f'{n:02d}_{c["label"]}_{title}'.rstrip('_'), 'title': label, 'sections': sections, 'bgs': bgs, 'group': c['group']})

    # 支援：每个角色一页（配对在双方页面都出现），总页 'hub' 是角色 -> 支援对象的索引
    pairs = []
    for a, b, levels in supports:
        lv = dict((t, l) for l, t in levels)
        items = entries([t for _, t in levels], tag=lambda t: f'【支援{lv[t]}】')
        if items:
            pairs.append((names.get(a, '?'), names.get(b, '?'), items, '·'.join(lv[t] for t, _, _ in items)))
    subpages, hub, first = [], [], {}
    for k in sorted(names):
        first.setdefault(names[k], k)
    for n, name in enumerate(sorted({x for a, b, *_ in pairs for x in (a, b)}, key=lambda x: first.get(x, 999))):
        slug = f'sup{first.get(name, 0):02x}'
        mine = [(b if a == name else a, items, lvs) for a, b, items, lvs in pairs if name in (a, b)]
        subpages.append({'name': f'{n:02d}_{name}', 'title': f'{name}的支援对话', 'slug': slug, 'who': name,
                         'sections': [(f'{name} × {o}', items) for o, items, _ in mine],
                         'index': [('', [(o, j) for j, (o, _, _) in enumerate(mine)])]})
        hub.append((name, slug, [(o, j, lvs) for j, (o, _, lvs) in enumerate(mine)]))
    pages.append({'name': '支援对话', 'title': '支援对话', 'sections': [], 'hub': hub, 'subpages': subpages})

    # 阵亡与撤退台词：表里不限章节的（我方角色等）和章节没有单独页面的（塔、遗迹），按角色分节
    groups = {}
    for t in sorted(tags):
        if t not in done:
            kind, _, who = tags[t][1:].partition('】')
            groups.setdefault(who if kind == '阵亡台词' else f'{who}（{kind}）', []).append(t)
    sections = [(n, entries(ids, tag=lambda t: '')) for n, ids in groups.items()]
    sections += [(f'{who}（见习职业分支转职）', [(t, '', [(who, s) for _, s in lines]) for t, _, lines in entries(ids, tag=lambda t: '')])
                 for who, ids in TRAINEE_LINES.items()]
    sections = [s for s in sections if s[1]]
    pages.append({'name': '阵亡与撤退台词', 'title': '阵亡、撤退与转职台词', 'sections': sections,
                  'index': [('角色', [(n, i) for i, (n, _) in enumerate(sections)])]})

    pages.append(ending_page(rom, tbl, names, entries, done))
    pages.append({'name': '其他文本（系统、说明、菜单等）', 'title': '其他文本（系统、说明、菜单等）',
                  'sections': [('', entries(range(TEXT_COUNT)))]})
    return pages


ENDING_LISTS = (0xAC05A0, 0xAC07C0)  # 艾瑞珂篇、伊弗列姆篇的结局顺序（指针数组在 0xAC09E0）：每项 8 字节 [类型][人物1][人物2][-][文本]，
#                                      类型 1 个人结局、2 双人结局（A 支援），0 结束
ENDING_TITLES = 0xAC09E8  # 结局称号：每项 8 字节 [人物][-][称号文本]，人物 0 结束；称号文本是「称号　名字」


def ending_page(rom, tbl, names, entries, done):
    """结局与后日谈，按 ROM 里的结局表排成卡片：'endings': [(分组, 说明, [{'who': [头像角色], 'title': (称号, 名字),
    'ids': [称号文本ID], 'texts': [(文本ID, 标签, 剧本行)]}])]；'sections' 是同样内容的纯文本版。"""
    body = lambda t, tag='': entries([t], tag=lambda _: tag)
    title = lambda t: tuple(text(rom, tbl, t).replace('\n', '').partition('　')[::2])
    order = []
    for base in ENDING_LISTS:
        a = base
        while rom.d[a]:
            order.append((rom.d[a], rom.d[a + 1], rom.d[a + 2], rom.u32(a + 4)))
            a += 8
    order, titles, a = list(dict.fromkeys(order)), {}, ENDING_TITLES
    while rom.d[a]:
        titles.setdefault(rom.d[a], rom.u32(a + 4))
        a += 8
    done.update(titles.values())
    solo = [{'who': [names[c]], 'ids': [tt], 'title': title(tt),
             'texts': [x for ty, c1, _, t in order if ty == 1 and c1 == c for x in body(t)]} for c, tt in titles.items()]
    pairs = [{'who': [names[c1], names[c2]], 'title': ('', f'{names[c1]} × {names[c2]}'), 'ids': [], 'texts': body(t)}
             for ty, c1, c2, t in order if ty == 2]
    groups = [('个人结局', '通关后按角色依次显示。', solo),
              ('双人结局', '两人的支援对话进行到 A 级时，结局显示这段双人结局，代替两人各自的个人结局。', pairs)]
    sections = []
    for g, _, cards in groups:
        sections.append((g, []))
        sections += [('　'.join(filter(None, c['title'])), c['texts']) for c in cards]
    return {'name': '结局与后日谈', 'title': '结局与后日谈', 'endings': groups, 'sections': sections}


def write_txt(page, path):
    body = [f'# {page["title"]}']
    for head, items in page['sections']:
        if head:
            body.append(f'【{head}】')
        body += [f'#{t:04X}{tag}\n{fmt(lines)}' for t, tag, lines in items]
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n\n'.join(body) + '\n')


STATS = ('HP', '力量', '技术', '速度', '幸运', '守备', '魔防', '体格', '移动')
PLAYABLE = [k for k in range(0x01, 0x23) if k != 0x1B]  # 我方角色的人物表编号（0x1B 是对战模式用的空条目）
CHAPTER5X_ORSON = 0x42  # 第5章外传的奥尔森（敌方人物编号，等级 3），能力和通关后加入的 0x24 不同
POSTGAME = range(0x23, 0x2D)  # 通关后在塔和遗迹里加入：利昂、奥尔森、格伦、塞莱娜、沃尔塔、阿维、凯瑟达、法德、依修梅娅、海登
# 加入等级：人物表 +0xB 不一定是实际加入时的等级（实际等级写在关卡的部队配置里），按 Serenes Forest 并对照部队配置核对过。
# 两篇加入等级不同的写作「艾瑞珂篇／伊弗列姆篇」
JOIN_LEVELS = {0x10: 6, 0x11: 5, 0x18: 1, 0x1F: 10, 0x0B: '1／3', 0x0E: '11／9', 0x17: '1／4', 0x1D: '10／8'}
PROMO_TABLE = 0x9CDD18  # 分支转职：每个职业 2 字节 [选项1, 选项2]（fireemblem8u gPromoJidLut），代码 0x080D14EC 等处引用
ENEMY_CLASSES = (0x41, 0x4E, 0x52, 0x53, 0x54, 0x56, 0x58, 0x59, 0x5A, 0x5B, 0x5C, 0x5D, 0x5E, 0x5F, 0x60, 0x61, 0x62, 0x63, 0x64,
                 0x65, 0x66)  # 只有敌人用的职业：山贼、士兵和魔物（同名的另一版不列）


def unit_data(rom, tbl):
    """我方角色和职业的能力数据（能力按 STATS 顺序，表里没有的项为 None）。结构与 FE7 相同：
    人物表（0x34 字节）：+5 职业，+0xB 等级，+0xC 起 HP/力/技/速/守/魔防/幸运/体格 的个人加成（有符号），+0x1C 起成长率。
    职业表（0x54 字节）：+0xB 起基础值，+0x13 起上限（幸运上限固定 30），+0x1B 起成长率，+0x22 起转职加成，+0x29 bit0 = 已转职。
    转职目标按 PROMO_TABLE（两个选项）。"""
    d = rom.d
    s8 = lambda b: b - 256 if b > 127 else b
    pick = lambda vals, order: {s: dict(zip(order, vals)).get(s) for s in STATS}
    char_order, class_order = ('HP', '力量', '技术', '速度', '守备', '魔防', '幸运', '体格'), ('HP', '力量', '技术', '速度', '守备', '魔防', '体格', '移动')
    growth_order = ('HP', '力量', '技术', '速度', '守备', '魔防', '幸运')
    classes = {}
    for k, nid, a in table(rom, tbl, CLASS_TABLE, 0x54, 4):
        to = [c for c in d[PROMO_TABLE + 2 * k:PROMO_TABLE + 2 * k + 2] if c and c != k]
        classes[k] = {'id': k, 'name': text(rom, tbl, nid), 'promoted': bool(d[a + 0x29] & 1), 'to': list(dict.fromkeys(to)),
                      'base': pick(d[a + 0xB:a + 0x13], class_order), 'cap': {**pick(d[a + 0x13:a + 0x1A], class_order), '幸运': 30},
                      'growth': pick(d[a + 0x1B:a + 0x22], growth_order), 'promo': pick(d[a + 0x22:a + 0x28], class_order)}
    chars = []
    for k, nid, a in table(rom, tbl, CHAR_TABLE, 0x34, 4):
        if k not in PLAYABLE and k not in POSTGAME and k != CHAPTER5X_ORSON:
            continue
        c, own = classes[d[a + 5]], pick([s8(b) for b in d[a + 0xC:a + 0x14]], char_order)
        base = {s: (c['base'][s] or 0) + (own[s] or 0) for s in STATS}  # 显示值 = 职业基础值 + 个人加成
        chars.append({'id': k, 'name': text(rom, tbl, nid), 'class': d[a + 5], 'lv': JOIN_LEVELS.get(k, d[a + 0xB]),
                      'post': k in POSTGAME, 'note': '通关后' if k in POSTGAME else '第5章外传' if k == CHAPTER5X_ORSON else '',
                      'base': base, 'growth': pick(d[a + 0x1C:a + 0x23], growth_order)})
    chars.sort(key=lambda c: c['post'])  # 通关后的放最后
    # 列出我方用到的职业、它们的转职目标（两级），再加敌方专属职业。同名职业是相邻的两条，后一条是女性版，标「（女）」；
    # 两位主角的领主、大领主标主角名。原来标「第一个使用者」，杜塞尔的重骑士就成了「重骑士（吉利安姆）」
    shown = {}
    for ch in chars:
        todo = [classes[ch['class']]['id']]
        while todo:
            k = todo.pop(0)
            if k in classes and k not in shown:
                shown[k] = ch['name']
                todo += classes[k]['to']
    for k in ENEMY_CLASSES:
        shown.setdefault(k, None)
    names = [classes[k]['name'] for k in shown]
    for k in shown:
        c = classes[k]
        c['label'] = (c['name'] if names.count(c['name']) == 1 else f'{c["name"]}（{LORD_CLASSES[k]}）' if k in LORD_CLASSES else
                      f'{c["name"]}（女）' if classes.get(k - 1, {}).get('name') == c['name'] else c['name'])
    return chars, [classes[k] for k in sorted(shown)], classes


LORD_CLASSES = {1: '伊弗列姆', 2: '艾瑞珂', 3: '伊弗列姆', 4: '艾瑞珂'}  # 领主、大领主


ITEM_TYPES = {0: '剑', 1: '枪', 2: '斧', 3: '弓', 5: '理魔法', 6: '光魔法', 7: '暗魔法', 4: '杖', 11: '龙石・魔物武器', 9: '道具'}
RANKS = {1: 'E', 31: 'D', 71: 'C', 121: 'B', 181: 'A', 251: 'S'}  # 武器等级 = 所需熟练度
# 专用武器的属性位（与职业/人物 +0x28 的同号位对应）：0x40000 只有艾瑞珂的领主职业有，0x80000 伊弗列姆，
# 0x1000 领主和剑士系（新月刃），0x400 魔物和龙人
ITEM_LOCKS = {0x40000: '艾瑞珂', 0x80000: '伊弗列姆', 0x1000: '领主、剑士系', 0x400: '魔物、龙人'}
EFFECTIVE = {0x90244B: '重甲', 0x902452: '骑兵、重甲', 0x90246C: '骑兵', 0x902463: '剑系步兵', 0x90249F: '龙',
             0x9024B6: '飞行', 0x9024C5: '魔物', 0x90247D: '魔物、飞行'}  # 特效对象表（职业编号列表，0 结束）的概括
BONUS_ORDER = ('HP', '力量', '技术', '速度', '守备', '魔防', '幸运', '移动', '体格')
DUMMY_ITEM = '大米'  # 汉化版给未使用道具（日版的测试名）统一起的名字


def item_data(rom, tbl):
    """武器和道具。道具表（0x24 字节，与 FE7 相同）：+0 名称，+2 说明，+7 种类，+8 属性位，+0xC 能力加成表，+0x10 特效对象表，
    +0x14 耐久，+0x15 威力，+0x16 命中，+0x17 重量，+0x18 必杀，+0x19 射程（高 4 位最小、低 4 位最大，最大 0 = 魔力/2），
    +0x1A 单次价格，+0x1C 武器等级，+0x1D 图标。"""
    d, items = rom.d, []
    for k, nid, a in table(rom, tbl, ITEM_TABLE, 0x24, 6):
        kind, attr, uses, rk, rng = d[a + 7], rom.u32(a + 8), d[a + 0x14], d[a + 0x1C], d[a + 0x19]
        name = ''.join(s for _, s in script(rom, tbl, nid, {}))
        if kind not in ITEM_TYPES or name == DUMMY_ITEM or (kind == 9 and name.endswith('G') and name[:-1].isdigit()):
            continue  # 「1G」「3000G」等是宝箱里的金钱
        bonus, eff = rom.u32(a + 0xC) - 0x08000000, rom.u32(a + 0x10) - 0x08000000
        targets = []
        while eff > 0 and d[eff + len(targets)]:
            targets.append(text(rom, tbl, rom.u16(CLASS_TABLE + d[eff + len(targets)] * 0x54)))
        targets = list(dict.fromkeys(targets))
        lock = next((n for bit, n in ITEM_LOCKS.items() if attr & bit), None)
        rank = RANKS.get(rk)
        lo, hi = rng >> 4, rng & 15
        items.append({
            'id': k, 'icon': d[a + 0x1D], 'name': name, 'type': ITEM_TYPES[kind],
            'desc': text(rom, tbl, rom.u16(a + 2)).replace('\n', ' '),
            'rank': f'{rank}（{lock}专用）' if rank and lock else rank or (f'{lock}专用' if lock else None),
            'might': d[a + 0x15], 'hit': d[a + 0x16], 'crit': d[a + 0x18], 'weight': d[a + 0x17], 'uses': uses or None,
            'range': f'{lo}～魔力/2' if not hi else str(lo) if lo == hi else f'{lo}～{hi}',
            'price': rom.u16(a + 0x1A) * (uses or 1) or None,
            'effective': (EFFECTIVE.get(eff, '、'.join(targets)), targets) if targets else None,  # (概括, 职业名)
            'bonus': '　'.join(f'{s}+{v}' for s, v in zip(BONUS_ORDER, d[bonus:bonus + 9]) if v) if bonus > 0 else ''})
    return items


MONSTER_CLASSES = 0x9264B4  # 随机魔物的职业组：每组 12 字节 [职业×5][权重×5][-×2]，共 29 组（fireemblem8u gMonsterClassWeights）
MONSTER_LEVELS = (-2, 4)  # 随机魔物的等级 = 基准 -2～+4，多数等于基准（gMonsterLevelWeights 5/10/49/20/10/5/1）


def monster_classes(rom, tbl, group):
    """随机魔物职业组 → '僵尸82%／骷髅兵15%／木乃伊3%'（同名职业合并权重）。"""
    a, w = MONSTER_CLASSES + group * 12, collections.Counter()
    e = rom.d[a:a + 10]
    for c, p in zip(e[:5], e[5:]):
        if p:
            w[text(rom, tbl, rom.u16(CLASS_TABLE + c * 0x54))] += p
    return '／'.join(f'{n}{p}%' if len(w) > 1 else n for n, p in w.most_common())


def unit_group(rom, tbl, ptr):
    """部队配置：每人 20 字节 [人物][职业][队长][等级<<3 | 阵营<<1 | 自动升级][坐标等 u16][移动路线数][-][路线指针][物品×4][AI×4]，
    人物为 0 结束（fireemblem8u UnitDefinition）。阵营 0 我方、1 友军、2 敌方；有头像（人物表 +6）或头目属性（人物表 +0x28 的 0x8000，CA_BOSS）的算头目。
    +5 第 4 位是随机魔物（塔、遗迹、遭遇战）：职业字节是职业组号，职业、等级、物品载入时随机生成（LoadUnit → GenerateMonsterClass）。"""
    d, p, out = rom.d, ptr - 0x08000000, []
    while p + 0x08000000 in UNIT_DEFS and d[p]:
        gen = bool(d[p + 5] >> 4 & 1)
        out.append({'id': d[p], 'name': text(rom, tbl, rom.u16(CHAR_TABLE + d[p] * 0x34)), 'boss': rom.u16(CHAR_TABLE + d[p] * 0x34 + 6) > 0 or bool(rom.u32(CHAR_TABLE + d[p] * 0x34 + 0x28) & 0x8000),
                    'class': monster_classes(rom, tbl, d[p + 1]) if gen else text(rom, tbl, rom.u16(CLASS_TABLE + d[p + 1] * 0x54)),
                    'gen': gen, 'lv': d[p + 3] >> 3, 'side': d[p + 3] >> 1 & 3,
                    'items': [] if gen else [text(rom, tbl, rom.u16(ITEM_TABLE + x * 0x24)) for x in d[p + 0xC:p + 0x10] if x]})
        p += 20
    return out


# 敌军配置要列的地图：剧情各章，再加塔、遗迹和梅雷卡那海岸（章节序号, 显示名）
EXTRA_MAPS = [*[(k, f'威鲁尼之塔 {k - 0x23}层') for k in range(0x24, 0x2C)], *[(k, f'拉格多遗迹 {k - 0x2D}层') for k in range(0x2E, 0x38)],
              (0x39, '梅雷卡那海岸')]
ENCOUNTER_ENEMIES = 0x3C  # 事件头 +0x3C～0x44：遭遇战的三组敌军（随机选一组），没有的为 0


def chapter_enemies(rom, tbl, k, names):
    """第 k 章（一张地图）的敌军：{'main': 开场敌军, 'hard': 只在困难模式出现的开场敌军, 'reinf': [(回合事件标签, 是否只在困难, 敌人)],
    'other': [(触发, 是否只在困难, 敌人)]（交谈、地点等其他事件载入的）, 'skirmish': [三组遭遇战敌军], 'bonus': (简单模式, 困难模式) 的等级修正}。
    等级修正加在人物编号 0x3C 以后的敌人上（可说服的角色不加），普通模式不变（fireemblem8u eventscr.c，章节数据 +0x14）。
    开场敌军是开场剧情里 LOAD 的敌方单位；增援是回合事件脚本里 LOAD 的（回合事件在范围内每回合各触发一次，有旗标的只触发一次）。"""
    h = event_header(rom, k)
    enemies = lambda ptr: [u for u in unit_group(rom, tbl, ptr) if u['side'] == 2]
    lv = rom.u16(CHAPTER_DATA + k * 0x94 + 0x14)
    out = {'main': [], 'hard': [], 'reinf': [], 'other': [], 'bonus': (-(lv & 15), lv >> 4 & 15),
           'skirmish': [enemies(rom.u32(h + ENCOUNTER_ENEMIES + 4 * j)) for j in range(3) if rom.u32(h + ENCOUNTER_ENEMIES + 4 * j)]}
    for kind, p, tag in chapter_scripts(rom, k, names):
        loads = []  # [(敌人列表, 模式)]
        for e in walk(rom, p, []):
            if e[0] == 'units':
                loads.append((enemies(e[1]), e[2]))
            elif e[0] == 'clee' and kind == 'open':  # 开场里清场、撤下的是过场演出用的
                loads = [([], m) for _, m in loads]
            elif e[0] == 'disa' and kind == 'open':
                j = max((j for j, (us, _) in enumerate(loads) if any(u['id'] == e[1] for u in us)), default=None)
                if j is not None:
                    us = loads[j][0][::-1]
                    us.remove(next(u for u in us if u['id'] == e[1]))
                    loads[j] = (us[::-1], loads[j][1])
        for us, mode in loads:
            hard = mode == 'hard'
            if not us or mode == 'tut':  # 教学模式只是把开场敌军挪到第 1 回合
                continue
            if kind == 'open':
                out['hard' if hard else 'main'] += us
            elif kind == 'turn':
                out['reinf'].append((tag.strip('【】'), hard, us))
            elif kind not in ('wm', 'end', 'tut'):
                c = next((c for kk, e, c, pp in event_lists(rom, k) if pp == p), None)  # 事件表条目指令：0xB 区域，1 旗标
                out['other'].append((tag.strip('【】') or {0xB: '我方进入指定区域时', 1: '满足条件时'}.get(c, '其他条件'), hard, us))
    if out['skirmish'][:1] == [out['main']]:  # 梅雷卡那海岸：开场载入的是遭遇战第一组的副本，世界地图上不会在这里发生遭遇战
        out['skirmish'] = []
    return out
