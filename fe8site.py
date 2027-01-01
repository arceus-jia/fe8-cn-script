"""把 fe8text 整理好的页面写成 GitHub Pages 静态网站（docs/），并从 ROM 导出网页用到的图片。

网站结构：
  index.html                首页：章节目录
  story/c00.html…           各章剧情，story/epilogue.html 结局与后日谈
  chara/index.html          角色一览，chara/<英文名>.html 角色主页（官方立绘与简介、能力、支援、结局、FEH 形象）
  support/index.html        支援目录，support/supXX.html 每个角色的支援对话
  data/                     资料：角色（含入手方式）、职业、武器与道具、敌军配置、名词表
  other/                    阵亡与撤退台词、系统与说明文本、游戏音乐
"""
import html
import json
import os
import zlib
from collections import Counter

import fe8gfx
from fe8text import CHAPTER_DATA, CHAPTERS, CHAR_TABLE, EVENT_TABLE, EXTRA_MAPS, MONSTER_LEVELS, RANKS, STATS, table, text

esc = html.escape
COVER = 'bg/30'  # 首页封面：城堡
GROUP_ORDER = ('序章～第8章', '艾瑞珂篇', '伊弗列姆篇', '第15章～终章')
PATHS = {'支援对话': 'support/index.html', '阵亡与撤退台词': 'other/death.html',
         '结局与后日谈': 'story/epilogue.html', '其他文本（系统、说明、菜单等）': 'other/misc.html'}
NAV = (('剧情', 'story', 'index.html'), ('角色', 'chara', 'chara/index.html'), ('支援', 'support', 'support/index.html'),
       ('资料', 'data', 'data/characters.html'), ('其他', 'other', 'other/death.html'), ('搜索', 'search', 'search.html'))
TABS = {'data': (('角色', 'data/characters.html'), ('职业', 'data/classes.html'), ('武器与道具', 'data/items.html'),
                 ('敌军配置', 'data/enemies.html'), ('名词表', 'data/names.html')),
        'other': (('阵亡与撤退台词', 'other/death.html'), ('系统与说明文本', 'other/misc.html'), ('游戏音乐', 'other/music.html'))}
LINK = '\0'  # 写页面时的占位前缀：换成到网站根目录的相对路径
SORT_JS = ('<script>document.querySelectorAll("table.sort").forEach(function(t){t.tHead.querySelectorAll("th").forEach(function(th,i){'
           'var b=document.createElement("button");b.type="button";b.textContent=th.textContent;th.textContent="";th.appendChild(b);'
           'b.onclick=function(){var d=th.dataset.d=th.dataset.d?-th.dataset.d:(th.dataset.num?-1:1),body=t.tBodies[0];'
           '[].slice.call(body.rows).sort(function(x,y){var a=x.cells[i].dataset.v,c=y.cells[i].dataset.v;'
           'return (a!=null?a-c:x.cells[i].textContent.localeCompare(y.cells[i].textContent,"zh"))*d})'
           '.forEach(function(r){body.appendChild(r)});t.tHead.querySelectorAll("th").forEach(function(h){h.removeAttribute("aria-sort")});'
           'th.setAttribute("aria-sort",d<0?"descending":"ascending")}})})</script>')


def page_path(p):
    return f'story/c{p["name"][:2]}.html' if p['name'][:2].isdigit() else PATHS[p['name']]


def write_site(pages, glossary, units, items, music, recruit, enemies, extra_maps, site, art, chara=()):
    """生成整个网站。units / items: fe8text.unit_data / item_data 的结果；music / recruit: music.json / recruit.json；
    enemies: 与剧情章节页对齐，每页 [(路线名, fe8text.chapter_enemies 的结果)]；extra_maps: [(地图名, chapter_enemies 的结果)]（塔、遗迹等）；
    art: export_art 的结果；chara: chara.json 的 'chars'（有主页的角色）。"""
    found = []  # 全文搜索的索引：[(页面路径, 出处, 文本ID, 纯文本)]
    map_fig = lambda k: (  # 关卡地图，按 2 倍像素显示（窄屏缩到页面宽）
        f'<figure class="map"><img src="{LINK}{art["map"][k][0]}" width="{art["map"][k][1] * 2}" height="{art["map"][k][2] * 2}" '
        f'alt="地图" loading="lazy"></figure>' if k in art.get('map', {}) else '')
    maps = lambda ks: ''.join(dict.fromkeys(map_fig(k) for k in ks))  # 第15章起两篇共用一张地图，只放一次
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fe8site.css'), encoding='utf-8') as f:
        css = f.read()
    with open(os.path.join(site, 'style.css'), 'w', encoding='utf-8') as f:
        f.write(css)
    open(os.path.join(site, '.nojekyll'), 'w').close()

    def doc(path, title, body, wide=False, pager=''):
        section = path.split('/')[0] if '/' in path else 'story' if path == 'index.html' else path[:-len('.html')]
        cur = lambda on: ' aria-current="page"' if on else ''
        nav = ''.join(f'<a href="{LINK}{href}"{cur(sec == section)}>{label}</a>' for label, sec, href in NAV)
        tabs = ''.join(f'<a href="{LINK}{href}"{cur(href == path)}>{label}</a>' for label, href in TABS.get(section, ()))
        page = ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{esc(title)}</title><link rel="stylesheet" href="{LINK}style.css"></head>'
                f'<body><header class="bar"><div class="in"><a class="brand" href="{LINK}index.html">圣魔之光石<small>汉化版文本</small></a>'
                f'<nav>{nav}</nav></div></header><main class="{"wide" if wide else "read"}">'
                + (f'<nav class="tabs">{tabs}</nav>' if tabs else '') + body + pager + '</main></body></html>\n')
        page = page.replace(LINK, '../' * path.count('/'))
        os.makedirs(os.path.dirname(os.path.join(site, path)), exist_ok=True)
        with open(os.path.join(site, path), 'w', encoding='utf-8') as f:
            f.write(page)

    def face(name):
        return f'<img class="av" src="{LINK}{art["face"][name]}" alt="" loading="lazy">' if name in art['face'] else ''

    def who(name):  # 头像 + 名字；每个角色固定一个颜色
        return f'{face(name)}<b style="--h:{zlib.crc32(name.encode()) % 360}">{esc(name)}</b>'

    home = {c['name']: f'{LINK}chara/{c["slug"]}.html' for c in chara}

    def who_link(name):  # 有角色主页的名字链到主页
        return f'<a class="who" href="{home[name]}">{who(name)}</a>' if name in home else who(name)

    def line(sp, s):
        return f'<p>{who(sp)}：{esc(s)}</p>' if sp else f'<p>{esc(s)}</p>'

    def jump(index):
        rows = ''.join(f'<p>{who(g) if len(index) > 1 else ""}'
                       + ''.join(f'<a href="#s{j}">{face(t)}{esc(t)}</a>' for t, j in links) + '</p>' for g, links in index)
        return f'<details id="idx" class="jump" open><summary>索引</summary>{rows}</details>'

    def heading(title):  # 「第5章　标题」-> 小字章号 + 标题
        label, _, rest = title.partition('　')
        return f'<h1><small>{esc(label)}</small>{esc(rest)}</h1>' if rest else f'<h1>{esc(title)}</h1>'

    def pagers(seq, i, prev_text, next_text):
        """seq: [(路径, 标题)]；返回 (顶部小链接, 底部大按钮)。"""
        here = seq[i][0]
        rel = lambda path: os.path.relpath(path, os.path.dirname(here))
        prev, nxt = (seq[i - 1] if i else None), (seq[i + 1] if i + 1 < len(seq) else None)
        top = (f'<a href="{rel(prev[0])}">‹ {prev_text}</a>' if prev else '<span></span>') + \
              (f'<a href="{rel(nxt[0])}">{next_text} ›</a>' if nxt else '<span></span>')
        big = (f'<a class="prev" href="{rel(prev[0])}"><small>{prev_text}</small>{esc(prev[1])}</a>' if prev else '') + \
              (f'<a class="next" href="{rel(nxt[0])}"><small>{next_text}</small>{esc(nxt[1])}</a>' if nxt else '')
        return f'<nav class="pager top">{top}</nav>', f'<nav class="pager">{big}</nav>'

    def article(t, tag, lines, src, head=True):
        """一段文本 -> HTML。src: (页面路径, 出处)，记进搜索索引；None 表示转载（角色主页），不重复索引。
        head=False 时不显示 #编号（结局卡片），锚点照留给搜索跳转。"""
        if src:
            found.append((*src, t, '\n'.join(f'{sp}：{x}' if sp else x for sp, x in lines)))
        tag_html = f'<span class="tag">{esc(tag)}</span>' if tag else ''
        header = f'<header><a href="#t{t:04X}">#{t:04X}</a>{tag_html}</header>' if head else ''
        return f'<article id="t{t:04X}">{header}' + ''.join(line(sp, s) for sp, s in lines) + '</article>'

    def ending_card(j, c, path):  # 头像（翻转成面朝正文）+ 称号与名字 + 各段结局；path=None：角色主页转载，不进搜索索引
        pics = ''.join(f'<img src="{LINK}{art["portrait"][n]}" alt="{esc(n)}" loading="lazy">' for n in c['who'] if n in art['portrait'])
        epithet, name = c['title']
        src = path and (path, '结局与后日谈　' + name)
        if src:
            found.extend((*src, t, '　'.join(c['title'])) for t in c['ids'])
        names = ' × '.join(f'<a href="{home[n]}">{esc(n)}</a>' if n in home else esc(n) for n in name.split(' × '))
        h3 = (''.join(f'<span id="t{t:04X}"></span>' for t in c['ids'])
              + (f'<small>{esc(epithet)}</small>' if epithet else '') + names)
        return (f'<section class="ed" id="s{j}"><div class="pic">{pics or "<i></i>"}</div>'
                f'<div><h3>{h3}</h3>{"".join(article(*x, src, head=False) for x in c["texts"])}</div></section>')

    def ending_page(p, path, pager):
        body, index, j = [], [], 0
        for g, intro, cards in p['endings']:
            index.append((g, [(c['title'][1], j + k) for k, c in enumerate(cards)]))
            body.append(f'<h2 id="g{len(index)}">{g}<a class="up" href="#idx">↑ 索引</a></h2><p class="note">{esc(intro)}</p>')
            body += [ending_card(j + k, c, path) for k, c in enumerate(cards)]
            j += len(cards)
        doc(path, p['title'], pager[0] + heading(p['title']) + jump(index).replace(' open>', '>') + ''.join(body), pager=pager[1])

    def text_page(p, path, pager=('', ''), chmap=''):
        if p.get('endings'):
            return ending_page(p, path, pager)
        body = [pager[0], heading(p['title'])]
        if p.get('who') in art['portrait']:
            body.append(f'<img class="portrait" src="{LINK}{art["portrait"][p["who"]]}" alt="">')
        if p.get('index'):
            body.append(jump(p['index']))
        tags = ''.join(tag for _, items in p['sections'] for _, tag, _ in items)
        for j, (head, items) in enumerate(p['sections']):
            if head:
                up = '<a class="up" href="#idx">↑ 索引</a>' if p.get('index') else ''
                body.append(f'<h2 id="s{j}">{esc(head)}{up}</h2>')
            src = (path, p['title'] + (f'　{head}' if head else ''))
            for t, tag, lines in items:
                if t in p.get('bgs', {}):
                    body.append(f'<figure class="scene"><img src="{LINK}img/{p["bgs"][t]}.png" alt="" loading="lazy"></figure>')
                body.append(article(t, tag, lines, src))
        notes = []
        if '【艾瑞珂篇】' in tags or '【伊弗列姆篇】' in tags:
            notes.append('第15章以后两篇的剧情大体相同，标有【艾瑞珂篇】【伊弗列姆篇】的段落只在对应篇章出现。')
        if '【分支' in tags:
            notes.append('标有【分支n·情况1】【分支n·情况2】的段落是条件分支，同一个分支的两种情况，游戏中只会出现其中一种。')
        if notes:
            body.insert(2, '<div class="note">' + ''.join(f'<p>{n}</p>' for n in notes) + '</div>')
        if chmap:  # 放在正文后面、默认收起，不抢剧情的注意力
            body.append(f'<details class="chmap"><summary>本章地图</summary>{chmap}</details>')
        doc(path, p['title'], ''.join(body), pager=pager[1])

    # 剧情：各章 + 结局，按顺序串起上一章 / 下一章
    chapters = [p for p in pages if p['name'][:2].isdigit()]
    epilogue = next(p for p in pages if p['name'] == '结局与后日谈')
    story = [(page_path(p), p['title']) for p in chapters + [epilogue]]
    assert len(chapters) == len(CHAPTERS)
    for i, p in enumerate(chapters + [epilogue]):
        text_page(p, story[i][0], pagers(story, i, '上一章', '下一章'), maps(CHAPTERS[i]['ks']) if i < len(CHAPTERS) else '')

    # 支援：目录页 + 每个角色一页
    sup = next(p for p in pages if p.get('hub'))
    hub = []
    for name, sl, partners in sup['hub']:  # 角色胶囊：点开显示支援对象（同一时间只展开一个），点对象跳到对话
        links = ''.join(f'<a href="{sl}.html#s{j}">{who(o)}<small>{esc(lv)}</small></a>' for o, j, lv in partners)
        hub.append(f'<details name="sup"><summary>{who(name)}<small>{len(partners)}</small></summary>'
                   f'<div class="partners">{links}<a class="all" href="{sl}.html">全部对话</a></div></details>')
    doc('support/index.html', '支援对话',
        '<h1>支援对话</h1><p class="note">点角色展开支援对象，再点对象跳到对话。名字旁的数字是支援对象数，C·B·A 是可进行的支援等级。</p>'
        '<div class="hub">' + ''.join(hub) + '</div>')
    subs = [(f'support/{sp["slug"]}.html', sp['title']) for sp in sup['subpages']]
    for i, sp in enumerate(sup['subpages']):
        text_page(sp, subs[i][0], pagers(subs, i, '上一位', '下一位'))

    for p in pages:  # 其他：阵亡与撤退台词、系统文本
        if page_path(p).startswith('other/'):
            text_page(p, page_path(p))

    write_data(doc, units, items, glossary, recruit, who_link, chapters)
    write_chara(doc, chara, pages, units, recruit, glossary, art, who, article, ending_card, pagers, chapters)
    write_enemies(doc, chapters, enemies, extra_maps, maps)
    write_home(doc, chapters, epilogue)
    write_search(doc, found, site)
    write_music(doc, music)


def stat_table(head, rows, heat=0):
    """可排序的能力表。head: 列名；rows: [(第一格 HTML, [值...])]，值为数字、HTML 文字、(HTML 文字, 排序值) 或 None（显示「—」）；
    heat: 前几个数值列按大小加底色（成长率）。"""
    text_col = [k == 0 or any(isinstance(r[1][k - 1], (str, tuple)) for r in rows) for k in range(len(head))]  # 文字列表头靠左
    th = ''.join(f'<th{" data-num=1" if k else ""}{" class=l" if k and text_col[k] else ""}>{esc(h)}</th>' for k, h in enumerate(head))
    trs = []
    for first, vals in rows:
        tds = []
        for j, v in enumerate(vals):
            if isinstance(v, tuple):
                tds.append(f'<td class="l" data-v="{v[1]}">{v[0]}</td>')
            elif isinstance(v, str):
                tds.append(f'<td class="l">{v}</td>')
            elif v is None:
                tds.append('<td data-v="-999">—</td>')
            else:
                tds.append(f'<td class="g" style="--v:{v}" data-v="{v}">{v}</td>' if j < heat else f'<td data-v="{v}">{v}</td>')
        trs.append(f'<tr><td>{first}</td>{"".join(tds)}</tr>')
    return f'<div class="tbl"><table class="stat sort"><thead><tr>{th}</tr></thead><tbody>{"".join(trs)}</tbody></table></div>'


def sections_page(doc, path, title, intro, parts, sort=True):
    """带索引的资料页：parts = [(小标题, HTML)]。"""
    nav = '<details id="idx" class="jump" open><summary>索引</summary><p>' + \
          ''.join(f'<a href="#s{j}">{esc(h)}</a>' for j, (h, _) in enumerate(parts)) + '</p></details>'
    doc(path, title, f'<h1>{title}</h1>{intro}{nav}'
        + ''.join(f'<h2 id="s{j}">{esc(h)}<a class="up" href="#idx">↑ 索引</a></h2>{body}' for j, (h, body) in enumerate(parts))
        + (SORT_JS if sort else ''), wide=True)


def write_data(doc, units, items, glossary, recruit, who, chapters):
    chars, shown, classes = units
    growth_stats = [s for s in STATS if s not in ('体格', '移动')]
    label = lambda k: esc(classes[k]['label'])
    post = lambda c: f'<small>{c["note"]}</small>' if c['note'] else ''

    # 角色：入手方式 + 成长率 + 初期能力。两篇加入等级不同的写成「艾瑞珂篇／伊弗列姆篇」
    growth_rows = [(who(c['name']) + post(c), [c['growth'][s] for s in growth_stats] + [sum(c['growth'][s] for s in growth_stats)])
                   for c in chars if c['name'] not in {x['name'] for x in chars[:chars.index(c)]}]  # 同名的（奥尔森）成长率相同，只列一次
    lv = lambda v: v if isinstance(v, int) else (esc(v), int(v.split('／')[0]))
    base_rows = [(who(c['name']) + post(c), [label(c['class']), lv(c['lv'])] + [c['base'][s] for s in STATS]) for c in chars]
    chap = {p['title'].partition('　')[0]: LINK + page_path(p) for p in chapters}
    link = lambda c: f'<a href="{chap[c]}">{esc(c)}</a>' if c in chap else esc(c)
    recruit_table = lambda rows: '<div class="tbl"><table class="recruit"><thead><tr><th>角色</th><th>加入章节</th><th>入手方式</th></tr></thead>' + ''.join(
        f'<tr><td>{who(r["name"])}</td><td>{"".join(link(c) for c in r["ch"])}</td><td>{esc(r["how"])}</td></tr>' for r in rows) + '</table></div>'
    parts = [(f'入手方式（{s["title"]}）', recruit_table(s['rows'])) for s in recruit['sections']]
    parts[-1] = (parts[-1][0], parts[-1][1] + ''.join(f'<p class="note">{esc(n)}</p>' for n in recruit['notes']))
    parts += [('成长率', stat_table(['角色', *growth_stats, '合计'], growth_rows, heat=len(growth_stats))),
              ('初期能力', stat_table(['角色', '职业', 'Lv', *STATS], base_rows))]
    sections_page(doc, 'data/characters.html', '角色资料',
                  '<div class="note"><p>入手方式译自 <a href="' + recruit['source'] + '" target="_blank">Serenes Forest</a> 的招募表，'
                  '交谈对象已和游戏内的交谈事件核对过。点章节名可以阅读该章剧情。</p>'
                  '<p>成长率和能力直接读自汉化版 ROM。汉化版以日版为底，部分数值和 Serenes Forest 等英文资料（美版）不同：'
                  '美版调整过不少角色的成长率和初期能力，例如日版雷纳克的力量、技术、速度比美版低 2、5、2，通关后加入的角色日版也普遍较弱。</p>'
                  '<p>成长率是每次升级时该项能力 +1 的概率（%）。初期能力是角色加入时的数值，已加上职业基础值；'
                  '魔法职业的「力量」即魔力。两篇加入等级不同的角色，等级写成「艾瑞珂篇／伊弗列姆篇」，能力是艾瑞珂篇的数值。点表头可以排序。</p></div>',
                  parts)

    # 职业：上限（只列不是统一 60/20 的）、转职加成（每个转职方向一行）、基础值、职业成长率
    default_cap = {**{s: 20 for s in STATS}, 'HP': 60, '幸运': 30, '移动': None}
    cap_stats = [s for s in STATS if s not in ('幸运', '移动')]
    promo_stats = cap_stats[:-1]
    cap_rows = [(label(c['id']), [c['cap'][s] for s in cap_stats]) for c in shown if c['cap'] != default_cap]
    promo_rows = [(label(c['id']), [label(to)] + [classes[to]['promo'][s] for s in promo_stats])
                  for c in shown if not c['promoted'] for to in c['to'] if to in classes and any(classes[to]['promo'].values())]  # 魔物转职没有加成
    base_rows = [(label(c['id']), [c['base'][s] for s in STATS if s != '幸运']) for c in shown]
    growth_rows = [(label(c['id']), [c['growth'][s] for s in growth_stats]) for c in shown]
    parts = [('能力上限', '<p class="note">幸运上限都是 30。未列出的职业上限都是 HP 60、其余 20。</p>'
              + stat_table(['职业', *cap_stats], cap_rows)),
             ('转职加成', '<p class="note">转职时各项能力增加的数值。大部分职业有两个转职方向，各占一行。</p>'
              + stat_table(['转职前', '转职后', *promo_stats], promo_rows)),
             ('基础值', '<p class="note">职业本身的能力，角色的能力 = 职业基础值 + 个人加成。</p>'
              + stat_table(['职业', *[s for s in STATS if s != '幸运']], base_rows)),
             ('职业成长率', '<p class="note">只用于敌方单位升级。我方角色升级只看个人成长率（见角色资料）。</p>'
              + stat_table(['职业', *growth_stats], growth_rows, heat=len(growth_stats)))]
    sections_page(doc, 'data/classes.html', '职业资料',
                  '<p class="note">同名职业有男女两版，女性版标「（女）」；领主和大领主分艾瑞珂、伊弗列姆两版。点表头可以排序。</p>', parts)

    # 武器与道具：按种类分节；等级按 E < D < C < B < A < S < 专用 排序
    rank = lambda r: (esc(r), [*RANKS.values()].index(r) if r in RANKS.values() else 6) if r else None
    rng = lambda r: (r, r[:1])
    wrap = lambda x: f'<span class="w">{esc(x)}</span>' if x else ''
    name = lambda i: f'<img class="ic" src="{LINK}img/i/{i["icon"]:02x}.png" alt="" loading="lazy">{esc(i["name"])}'

    def weapon_row(i):
        eff = i['effective']
        eff_html = f'<span title="{esc("、".join(eff[1]))}">{esc(eff[0])}</span>' if eff else ''
        return (name(i), [rank(i['rank']), i['might'], i['hit'], i['crit'], i['weight'], rng(i['range']), i['uses'], i['price'],
                          eff_html, esc(i['bonus']), wrap(i['desc'])])
    parts = []
    for kind in dict.fromkeys(i['type'] for i in items):
        group = [i for i in items if i['type'] == kind]
        if kind == '杖':
            body = stat_table(['名称', '等级', '命中', '重量', '射程', '耐久', '价格', '说明'],
                              [(name(i), [rank(i['rank']), i['hit'], i['weight'], rng(i['range']), i['uses'], i['price'], wrap(i['desc'])])
                               for i in group])
        elif kind == '道具':
            body = stat_table(['名称', '次数', '价格', '能力加成', '说明'],
                              [(name(i), [i['uses'], i['price'], esc(i['bonus']), wrap(i['desc'])]) for i in group])
        else:
            body = stat_table(['名称', '等级', '威力', '命中', '必杀', '重量', '射程', '耐久', '价格', '特效', '能力加成', '说明'],
                              [weapon_row(i) for i in group])
        parts.append((kind, body))
    sections_page(doc, 'data/items.html', '武器与道具',
                  '<p class="note">价格是商店买价（单次价格 × 耐久），「—」表示不能买卖。武器等级是装备需要的熟练度，'
                  '「专用」的只有该角色（或职业）能用。鼠标移到特效上可以看到具体职业。点表头可以排序。'
                  '数值读自汉化版 ROM（日版为底），少数武器的数值和价格与英文资料（美版）不同，例如吉克穆特的威力日版是 19。</p>', parts)

    # 名词表：人物、职业、道具的名称与说明
    kinds = list(dict.fromkeys(r[0] for r in glossary[1:]))
    parts = []
    for kind in kinds:
        uniq = dict.fromkeys((r[2], r[3]) for r in glossary[1:] if r[0] == kind)  # 同名同说明的重复条目只留一条
        parts.append((kind, '<table><tr><th>名称</th><th>说明</th></tr>'
                      + ''.join(f'<tr><td>{esc(n)}</td><td>{esc(d)}</td></tr>' for n, d in uniq) + '</table>'))
    sections_page(doc, 'data/names.html', '名词表', '', parts, sort=False)


ILL_SRC = 'https://www.nintendo.co.jp/n08/be8j/chara/index.html'
ART_SRC = 'https://serenesforest.net/gallery/sacred-stones/'
WIKI_SRC = 'https://fireemblemwiki.org/wiki/Category:The_Sacred_Stones_artwork'
WIKI_ART = {'cormag', 'dozla', 'duessel', 'fomortiis', 'gerik', 'glen', 'innes', 'knoll', 'lyon',  # Serenes Forest 只有带文字的小图，
            'marisa', 'myrrh', 'rennac', 'riev', 'selena', 'syrene', 'valter', 'vanessa', 'vigarde'}  # 立绘取自 Fire Emblem Wiki 去了底的版本
FEH_SRC = 'https://guide.fire-emblem-heroes.com/zh/category/character/'
LIGHTBOX_JS = ('(function(){var d=document.getElementById("lb"),im=d.querySelector("img"),cap=d.querySelector("p"),a=d.querySelector("a");'
               'document.querySelectorAll(".gallery a").forEach(function(g){g.onclick=function(){if(!d.showModal)return true;'
               'im.src=g.querySelector("img").src;cap.innerHTML=g.querySelector("span").innerHTML;a.href=g.href;d.showModal();return false}});'
               'd.onclick=function(e){if(e.target==d||e.target.tagName=="BUTTON")d.close()}})()')  # FEH 画廊：点图在页内看大图


VOICE_SRC = 'https://feheroes.fandom.com/wiki/Fire_Emblem_Heroes_Wiki'
VOICE_JS = """(function(){var au=new Audio(),cur;
function off(){if(cur)cur.removeAttribute("aria-pressed");cur=null}
au.onended=au.onerror=off;
var box=document.getElementById("vbox");box.ontoggle=function(){if(!box.open){au.pause();off()}};
function show(){box.open=true}if(location.hash=="#voice")show();
document.querySelectorAll('a[href="#voice"]').forEach(function(a){a.addEventListener("click",show)});
document.querySelectorAll(".voice button").forEach(function(b){b.onclick=function(){
  if(cur==b){au.pause();off();return}
  off();cur=b;b.setAttribute("aria-pressed","true");au.src=b.dataset.src;au.play().catch(function(){})}});
})()"""


def voice_list(c):
    """FEH 语音试听：按场合分组，每句一条译文，下面日文、英文各一个播放按钮。其他版本的台词标出版本称号。"""
    v, nick, out, last = c['voice'], {f['img']: f['nick'] for f in c['feh']}, '', None
    first = next(f for f in c['feh'] if f['img'] == v['lines'][0]['img'])  # 没有普通版本的角色，日常和战斗台词来自限定版本，写明是哪个
    only = '' if first['cat'] == '英雄' else f'未标版本的台词来自「{esc(first["nick"])}」。'
    for j, l in enumerate(v['lines'], 1):
        if l['group'] != last:
            out += ('</ul>' if last else '') + f'<h3>{esc(l["group"])}</h3><ul class="voice">'
            last = l['group']
        out += ('<li><p>' + esc(l['zh']) + (f'<small>{esc(nick[l["img"]])}</small>' if l['group'] == '其他版本' else '') + '</p>'
                + ''.join(f'<button type="button" data-src="{LINK}voice/{c["slug"]}/{j:02d}_{k}.m4a"><b>{name}</b><span lang="{lang}">{esc(l[k])}</span></button>'
                          for k, lang, name in (('jp', 'ja', '日'), ('en', 'en', '英'))) + '</li>')
    return (f'<h2 id="voice">语音试听</h2><p class="note">《火焰纹章 英雄》里的官方配音。日文：{esc(v["jp"])}，英文：{esc(v["en"])}。'
            f'{only}中文由日文译出。<a href="{LINK}voice/{c["slug"]}.zip" download="{esc(c["name"])} FEH语音.zip">下载全部（zip）</a></p>'
            f'<details class="more" id="vbox"><summary>{len(v["lines"])} 句台词，点台词播放，再点一次停止</summary>{out}</ul></details><script>{VOICE_JS}</script>')


def write_chara(doc, chara, pages, units, recruit, glossary, art, who, article, ending_card, pagers, chapters):
    """角色主页：chara/index.html 一览 + 每人一页。官方立绘与简介、FEH 形象来自 chara.json（图片在 docs/img/chara/），
    其余（能力、入手方式、支援、出场章节、结局、阵亡台词）取自网站其他页面用的同一份数据。"""
    if not chara:
        return
    chars, _, classes = units
    names = {c['name'] for c in chara}
    chap = {p['title'].partition('　')[0]: LINK + page_path(p) for p in chapters}
    desc = {}
    for kind, _, n, d in glossary[1:]:
        if kind == '人物':
            desc.setdefault(n, d)
    joins = {}
    for sec in recruit['sections']:
        for r in sec['rows']:
            joins.setdefault(r['name'], []).append((sec['title'], r))
    hub = {n: (sl, partners) for n, sl, partners in next(p for p in pages if p.get('hub'))['hub']}
    death = {}  # 名字 -> [(小标题, 文本)]：小标题是「三角攻击」「见习职业分支转职」之类，本人的阵亡台词没有小标题
    for head, items in next(p for p in pages if p['name'] == '阵亡与撤退台词')['sections']:
        n, _, extra = head.partition('（')
        death.setdefault(n, []).append((extra.rstrip('）'), items))
    endings = next(p for p in pages if p.get('endings'))['endings']
    seen = {}  # 名字 -> [(章节标签, 页面路径, 第一次开口的文本ID, 台词句数)]
    for p in chapters:
        count, first = Counter(), {}
        for _, items in p['sections']:
            for t, _, lines in items:
                for sp, _ in lines:
                    if sp in names:
                        count[sp] += 1
                        first.setdefault(sp, t)
        for n in count:
            seen.setdefault(n, []).append((p['title'].partition('　')[0], page_path(p), first[n], count[n]))
    growth_stats = [s for s in STATS if s not in ('体格', '移动')]
    chips = lambda links: f'<div class="chips">{links}</div>'
    lv = lambda v: v if isinstance(v, int) else (esc(v), int(v.split('／')[0]))

    seq = [(f'chara/{c["slug"]}.html', c['name']) for c in chara]
    for i, c in enumerate(chara):
        n, path = c['name'], seq[i][0]
        parts = []
        mine = sorted((u for u in chars if u['name'] == n), key=lambda u: u['post'])  # 奥尔森：第5章外传的一条在前
        if mine:
            when = lambda u: esc(u['note']) if len(mine) > 1 else '加入时'
            body = '<h3>初期能力</h3>' + stat_table(['', '职业', 'Lv', *STATS], [
                (when(u), [esc(classes[u['class']]['name']), lv(u['lv'])] + [u['base'][s] for s in STATS]) for u in mine])  # 自己的主页不用区分男女版
            if any(isinstance(u['lv'], str) for u in mine):
                body += '<p class="note">两篇加入等级不同，等级写成「艾瑞珂篇／伊弗列姆篇」，能力是艾瑞珂篇的数值。</p>'
            g = [mine[0]['growth'][s] for s in growth_stats]
            if any(g):
                body += '<h3>成长率（%）</h3>' + stat_table(['', *growth_stats, '合计'], [('成长率', g + [sum(g)])], heat=len(growth_stats))
            parts.append(('能力', f'<div class="cs">{body}</div>'))
        cards = [(g, e) for g, _, es in endings for e in es if n in e['who']]
        if cards:
            body, last = '', None
            for k, (g, e) in enumerate(cards):
                body += (f'<h3>{esc(g)}</h3>' if g != last else '') + ending_card(k, e, None)
                last = g
            parts.append(('结局', body))
        if n in death:
            parts.append(('阵亡与撤退台词', ''.join(
                (f'<h3>{esc(extra)}</h3>' if extra else '') + ''.join(article(t, tag, lines, None) for t, tag, lines in items)
                for extra, items in sorted(death[n], key=lambda x: x[0] != ''))))
        if n in seen:
            parts.append(('出场章节', f'<details class="more"><summary>出场 {len(seen[n])} 章，共 {sum(k for *_, k in seen[n])} 句台词</summary>'
                                   '<p class="note">数字是该章里的台词句数，点章节跳到第一次开口的地方。</p>' + chips(''.join(
                                       f'<a href="{LINK}{p}#t{t:04X}">{esc(lab)}<small>{k}</small></a>' for lab, p, t, k in seen[n]))
                                   + '</details>'))

        # 上方：官方立绘 + 游戏头像与名字、人物说明、官方介绍、职业 / 加入 / 支援
        if c.get('sf'):
            big = f'<figure class="art sf"><img src="{LINK}img/chara/art/{c["slug"]}.jpg" alt="{esc(n)}的官方立绘"></figure>'
        elif c['feh']:  # 没有官方立绘的，用 FEH 的普通版本
            f = next((f for f in c['feh'] if f['cat'] == '英雄'), c['feh'][0])
            big = f'<figure class="art feh"><img src="{LINK}img/chara/feh/{f["img"]}.webp" alt="{esc(n)}（FEH）"></figure>'
        else:
            big = ''
        pt = art['portrait'].get(n)
        facts = []
        if mine:
            facts.append(('职业', '／'.join(dict.fromkeys(esc(classes[u['class']]['name']) for u in mine))))
        if n in joins:
            facts.append(('加入', ''.join(
                f'<p>{f"<small>{esc(label)}</small>" if len(joins[n]) > 1 else ""}'
                + '、'.join(f'<a href="{chap[x]}">{esc(x)}</a>' if x in chap else esc(x) for x in r['ch'])
                + f'<br>{esc(r["how"])}</p>' for label, r in joins[n])))
        if n in hub:  # 点对象跳到支援对话，小字是可进行的支援等级
            sl, partners = hub[n]
            facts.append(('支援', chips(''.join(
                f'<a class="f" href="{LINK}support/{sl}.html#s{j}">{who(o)}<small>{esc(levels)}</small></a>' for o, j, levels in partners))))
        hero = ('<section class="hero">' + big + '<div class="id"><div class="name">' + (f'<img class="pt" src="{LINK}{pt}" alt="">' if pt else '')
                + f'<h1><small>{esc(c["en"])}{"　" + esc(c["jp_name"]) if "jp_name" in c else ""}</small>{esc(n)}</h1></div>'
                + (f'<p class="desc">{esc(desc[n]).replace(" ", "<br>")}</p>' if desc.get(n) else '')
                + (f'<div class="intro"><p>{esc(c["profile"])}</p><details class="orig"><summary>日文原文</summary>'
                   f'<p lang="ja">{esc(c["jp"])}</p></details></div>' if 'profile' in c else '')
                + ('<dl>' + ''.join(f'<div><dt>{k}</dt><dd>{v}</dd></div>' for k, v in facts) + '</dl>' if facts else '') + '</div></section>')

        gallery = ''
        if c['feh']:
            gallery = ('<h2 id="feh">《火焰纹章 英雄》中的形象</h2>'
                       '<p class="note">手游《火焰纹章 英雄》里的各个版本，称号保留官方中文（繁体）原文。点图看大图，大图下方可以打开官方攻略站的介绍。</p>'
                       '<ul class="gallery">' + ''.join(
                           f'<li><a href="{esc(f["url"])}" target="_blank" rel="noopener"><img src="{LINK}img/chara/feh/{f["img"]}.webp" '
                           f'alt="" loading="lazy"><span><small>{esc(f["cat"])}</small>{esc(f["nick"])}</span></a></li>' for f in c['feh'])
                       + '</ul><dialog id="lb"><button type="button" aria-label="关闭">×</button><img alt=""><p></p>'
                       '<a target="_blank" rel="noopener">在官方攻略站查看介绍</a></dialog>' + f'<script>{LIGHTBOX_JS}</script>')
        if c.get('voice'):
            gallery += voice_list(c)
        toc = [(f'#k{j}', h) for j, (h, _) in enumerate(parts)] + ([('#feh', 'FEH 形象')] if c['feh'] else []) + ([('#voice', '语音试听')] if c.get('voice') else [])
        credit = ([f'立绘出自 <a href="{WIKI_SRC}" target="_blank" rel="noopener">Fire Emblem Wiki 收集的《圣魔之光石》官方插画</a>。']
                  if c['slug'] in WIKI_ART else
                  [f'立绘出自 <a href="{ART_SRC}" target="_blank" rel="noopener">Serenes Forest 的《圣魔之光石》图库</a>'
                   '（官方插画；取自画集扫描页的，去掉了底纹、文字和相邻的人物）。'] if c.get('sf') else []) + \
                 ([f'官方介绍出自<a href="{ILL_SRC}" target="_blank" rel="noopener">任天堂官网的《圣魔之光石》角色介绍</a>，由日文译出。'] if 'profile' in c else []) + \
                 ([f'FEH 形象出自<a href="{FEH_SRC}" target="_blank" rel="noopener">《火焰纹章 英雄》官方攻略站</a>。'] if c['feh'] else []) + \
                 ([f'语音和日英台词取自 <a href="{VOICE_SRC}" target="_blank" rel="noopener">Fire Emblem Heroes Wiki</a>。'] if c.get('voice') else [])
        top, bottom = pagers(seq, i, '上一位', '下一位')
        doc(path, n, top + hero + '<div class="cb"><nav class="toc">'
            + ''.join(f'<a href="{h}">{t}</a>' for h, t in toc) + '</nav><div class="sec">'
            + ''.join(f'<h2 id="k{j}">{h}</h2>{body}' for j, (h, body) in enumerate(parts)) + gallery
            + (f'<p class="note credit">{"".join(credit)}图片{"和语音" if c.get("voice") else ""}版权归 Nintendo / INTELLIGENT SYSTEMS 所有。</p>' if credit else '') + '</div></div>',
            wide=True, pager=bottom)

    def card(c):
        pt = art['portrait'].get(c['name'])
        pic = (f'<img src="{LINK}{pt}" alt="" loading="lazy">' if pt else  # 没有游戏头像的（魔王弗德斯）用 FEH 形象
               f'<img class="feh" src="{LINK}img/chara/feh/{c["feh"][0]["img"]}.webp" alt="" loading="lazy">' if c['feh'] else '<i></i>')
        return f'<li><a href="{LINK}chara/{c["slug"]}.html">{pic}<span>{esc(c["name"])}</span></a></li>'
    grid = lambda cs: '<ul class="people">' + ''.join(card(c) for c in cs) + '</ul>'
    doc('chara/index.html', '角色',
        '<h1>角色</h1><p class="note">点头像打开角色主页：官方立绘与介绍、能力、入手方式、支援、出场章节、结局、阵亡台词，'
        '以及手游《火焰纹章 英雄》里的形象。我方角色按加入顺序排列，通关后才能加入的排在最后。</p>'
        '<h2>我方角色</h2>' + grid(c for c in chara if c['name'] in joins)
        + '<h2>其他人物</h2><p class="note">不能加入我方，但有官方立绘或 FEH 形象的人物。</p>' + grid(c for c in chara if c['name'] not in joins),
        wide=True)


def write_enemies(doc, chapters, enemies, extra_maps, maps):
    """敌军配置：每张地图的关卡地图（maps(章节序号列表) 给出 HTML）、开场敌军（困难模式追加的另列）、头目、按回合和按条件出现的增援、遭遇战的三组敌军。"""
    cls = lambda u: f'随机：{u["class"]}' if u['gen'] else u['class']
    tally = lambda us: '、'.join(f'{c} {n}' for c, n in Counter(cls(u) for u in us if not u['boss']).items())
    named = lambda us: list(dict.fromkeys(f'{u["name"]}（{u["class"]} Lv{u["lv"]}{"，" + "、".join(u["items"]) if u["items"] else ""}）'
                                          for u in us if u['boss']))
    units = lambda us: '、'.join(filter(None, [tally(us), *dict.fromkeys(f'{u["name"]}（{u["class"]}）' for u in us if u['boss'])]))

    def body(data):
        out = []
        cols = [(f'开场（{len(data["main"])}人）', data['main'])] + ([(f'困难追加（{len(data["hard"])}人）', data['hard'])] if data['hard'] else [])
        if data['main'] or data['hard']:
            classes = list(dict.fromkeys(cls(u) for _, us in cols for u in us if not u['boss']))
            out.append(stat_table(['职业', *[h for h, _ in cols]], [(esc(c), [sum(cls(u) == c for u in us if not u['boss']) or None for _, us in cols])
                                                               for c in classes]))
            out += [f'<p class="boss"><b>{h}</b>{esc("　".join(named(us)))}</p>'
                    for h, us in (('头目', data['main']), ('头目（困难追加）', data['hard'])) if named(us)]
        if data['skirmish']:
            groups = data['skirmish']
            classes = list(dict.fromkeys(cls(u) for us in groups for u in us))
            out.append('<h4>遭遇战</h4><p class="note">在世界地图上这一地点发生遭遇战时，从下面三组中随机出一组。</p>'
                       + stat_table(['职业', *[f'第{j + 1}组（{len(us)}人）' for j, us in enumerate(groups)]],
                                    [(esc(c), [sum(cls(u) == c for u in us) or None for us in groups]) for c in classes]))
        rows = [(esc(t), ['困难' if hard else '全部', esc(units(us))]) for t, hard, us in data['reinf'] + data['other']]
        if rows:
            if all(r[1][0] == '全部' for r in rows):
                rows = [(t, v[1:]) for t, v in rows]
            out.append('<h4>增援</h4>' + stat_table(['时机', *(['模式'] if len(rows[0][1]) > 1 else []), '敌军'], rows))
        if not out:
            return '<p class="note">这一章没有敌人。</p>'
        easy, hard = data['bonus']
        out.append(f'<p class="note">等级修正：困难模式 +{hard}' + (f'，简单模式 {easy}' if easy else '') + '（普通模式不变）。</p>')
        return ''.join(out)

    def routes(rs):  # 两篇共用的地图配置相同时只列一次
        if len(rs) == 2 and json.dumps(rs[0][1], ensure_ascii=False) == json.dumps(rs[1][1], ensure_ascii=False):
            rs = [(None, rs[0][1])]
        return ''.join((f'<h3>{esc(r)}</h3>' if r else '') + body(data) for r, data in rs)

    parts = [(f'<a href="{LINK}{page_path(p)}">{esc(p["title"])}</a>', p['title'].partition('　')[0], maps(c['ks']) + routes(rs))
             for p, rs, c in zip(chapters, enemies, CHAPTERS) if rs]
    tower = len(parts)  # 首页「塔与遗迹」链到这里
    assert [name for name, _ in extra_maps] == [name for _, name in EXTRA_MAPS]
    parts += [(esc(name), name.split(' ')[0], maps([k]) + body(data)) for (name, data), (k, _) in zip(extra_maps, EXTRA_MAPS)]
    labels = list(dict.fromkeys(label for _, label, _ in parts))  # 塔、遗迹各层在索引里只列一次
    first = {label: next(j for j, (_, l, _) in enumerate(parts) if l == label) for label in labels}
    nav = '<details id="idx" class="jump"><summary>索引</summary><p>' + \
          ''.join(f'<a href="#s{first[label]}">{esc(label)}</a>' for label in labels) + '</p></details>'
    doc('data/enemies.html', '敌军配置',
        '<h1>敌军配置</h1><div class="note"><p>每张地图开头是关卡地图（开场时的地形，从游戏里解出）。开场时的敌军按职业统计，数字是人数；头目另列出等级和持有物品。'
        '「困难追加」是只在困难模式出现的敌人。「增援」按回合事件、交谈、地点等触发条件列出，标了回合范围的在范围内每回合各出现一次。</p>'
        f'<p>「随机」是塔、遗迹和遭遇战里的魔物：职业按百分比随机决定，物品也随机；等级在配置等级的 {MONSTER_LEVELS[0]}～+{MONSTER_LEVELS[1]} 之间（大多等于配置等级）。'
        '等级是部队配置里的数值，困难模式和简单模式的等级修正见每章末尾（可说服的角色不受影响）。</p></div>' + nav
        + ''.join(f'{"<span id=tower></span>" if j == tower else ""}<h2 id="s{j}">{h}<a class="up" href="#idx">↑ 索引</a></h2>{b}'
                  for j, (h, _, b) in enumerate(parts))
        + SORT_JS, wide=True)


def write_home(doc, chapters, epilogue):
    def card(p, img):
        label, _, title = p['title'].partition('　')
        pic = f'<img src="{LINK}img/{img}.png" alt="" loading="lazy">' if img else '<i></i>'
        return f'<li><a href="{LINK}{page_path(p)}">{pic}<span><small>{esc(label)}</small>{esc(title or label)}</span></a></li>'

    used = {COVER}

    def first_img(p):  # 章节卡片配图：优先用前面卡片没用过的对话背景
        imgs = list(p.get('bgs', {}).values())
        k = next((k for k in imgs if k not in used), imgs[0] if imgs else None)
        used.add(k)
        return k

    grid = lambda ps: '<ul class="chapters">' + ''.join(card(p, first_img(p)) for p in ps) + '</ul>'
    quick = (('角色主页', 'chara/index.html'), ('支援对话', 'support/index.html'), ('角色入手方式', 'data/characters.html'), ('角色成长率', 'data/characters.html#s5'),
             ('职业上限与成长率', 'data/classes.html'), ('武器与道具', 'data/items.html'), ('敌军配置', 'data/enemies.html'),
             ('塔与遗迹', 'data/enemies.html#tower'), ('名词表', 'data/names.html'), ('游戏音乐', 'other/music.html'),
             ('阵亡与撤退台词', 'other/death.html'), ('结局与后日谈', 'story/epilogue.html'))
    groups = ''.join(f'<h2>{g}</h2>' + grid([p for p in chapters if p.get('group') == g]) for g in GROUP_ORDER)
    groups = groups[:-len('</ul>')] + card(epilogue, None) + '</ul>'
    body = (f'<figure class="cover"><img src="{LINK}img/{COVER}.png" alt="">'
            '<figcaption><h1>火焰纹章 圣魔之光石</h1><p>火花 × 狼组汉化版全文本与资料</p></figcaption></figure>'
            '<p class="note intro">文本和数据直接从火花 × 狼组汉化版的 ROM 中提取，仅供查阅参考，版权归原作及汉化组所有。</p>'
            + search_form('index.html')
            + '<ul class="quick">' + ''.join(f'<li><a href="{LINK}{href}">{t}</a></li>' for t, href in quick) + '</ul>'
            + groups
            + '<h2>阅读说明</h2><div class="note">'
            '<p>第8章之后分成艾瑞珂篇和伊弗列姆篇，第15章起两篇汇合。第15章以后的剧情两篇大体相同，'
            '只在一篇出现的段落标有【艾瑞珂篇】【伊弗列姆篇】；标有【分支】的段落是条件分支，同一分支的几种情况游戏中只会出现一种。</p>'
            '<p>每段开头的 #编号 是游戏内文本编号，可以用来精确定位和引用。</p></div>')
    doc('index.html', '圣魔之光石 汉化版文本', body, wide=True)


SEARCH_JS = r"""(function(){
var f=document.querySelector("main form.search"),q=f.q,st=document.getElementById("st"),res=document.getElementById("res"),timer;
function esc(s){return s.replace(/[&<>"]/g,function(c){return{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]})}
function run(){
  var s=q.value.trim(),D=window.SEARCH_DATA;
  try{history.replaceState(null,"",s?"?q="+encodeURIComponent(s):location.pathname)}catch(_){}
  if(!s){st.textContent="";res.innerHTML="";return}
  if(!D){st.textContent="正在载入文本……";return}
  var terms=s.toLowerCase().split(/\s+/),id=/^#?[0-9a-f]{3,4}$/i.test(s)?("000"+s.replace("#","")).slice(-4).toUpperCase():null,hits=[];
  D.e.forEach(function(e){var low=e[2].toLowerCase();
    if(e[1]==id||terms.every(function(w){return low.indexOf(w)>=0}))hits.push(e)});
  st.textContent=hits.length?"找到 "+hits.length+" 段"+(hits.length>200?"，下面列出前 200 段":""):"没有找到包含「"+s+"」的文本";
  var re=new RegExp(terms.map(function(w){return esc(w).replace(/[.*+?^${}()|[\]\\]/g,"\\$&")}).join("|"),"gi");
  res.innerHTML=hits.slice(0,200).map(function(e){
    var p=D.p[e[0]],x=e[2],k=Math.max(0,x.toLowerCase().indexOf(terms[0])),a=x.lastIndexOf("\n",k)+1,b=k+terms[0].length+90;if(k-a>40)a=k-40;
    var snip=(a?"……":"")+x.slice(a,b).replace(/\n/g,"　")+(b<x.length?"……":"");
    return '<li><a href="'+p[0]+"#t"+e[1]+'"><small>'+esc(p[1])+" #"+e[1]+"</small>"+esc(snip).replace(re,"<mark>$&</mark>")+"</a></li>"}).join("")}
f.onsubmit=function(){run();return false};
q.oninput=function(){clearTimeout(timer);timer=setTimeout(run,200)};
q.value=new URLSearchParams(location.search).get("q")||"";
var js=document.createElement("script");js.src="search-data.js";js.onload=run;document.body.appendChild(js);run();
})()"""


def search_form(path):
    return (f'<form class="search" role="search" action="{LINK}search.html"><input type="search" name="q" '
            f'placeholder="搜索台词、人名、地名或文本编号" aria-label="搜索文本"{" autofocus" if path == "search.html" else ""}>'
            '<button>搜索</button></form>')


def write_search(doc, found, site):
    """全文搜索：全部文本写进 search-data.js（用 script 标签载入，本地直接打开网页也能用），在浏览器里查找。"""
    pages, entries = {}, []
    for path, where, t, s in found:
        entries.append([pages.setdefault((path, where), len(pages)), f'{t:04X}', s])
    with open(os.path.join(site, 'search-data.js'), 'w', encoding='utf-8') as f:
        f.write('window.SEARCH_DATA=' + json.dumps({'p': [list(k) for k in pages], 'e': entries},
                                                   ensure_ascii=False, separators=(',', ':')) + ';\n')
    doc('search.html', '全文搜索', '<h1>全文搜索</h1>' + search_form('search.html')
        + '<p class="note">搜索全部剧情、支援对话、阵亡台词、结局和系统文本。多个关键词用空格隔开，表示同时包含；'
          '也可以输入文本编号（如 0940）。</p><p class="note" id="st"></p><ol class="results" id="res"></ol>'
        + f'<script>{SEARCH_JS}</script>')


MUSIC_SRC = 'https://serenesforest.net/music/the-sacred-stones-game-rip/'
MUSIC_JS = """(function(){
var au=document.getElementById("au"),now=document.getElementById("now"),dl=document.getElementById("dl"),bs=[].slice.call(document.querySelectorAll(".tracks button")),cur=-1;
function play(i){if(cur>=0)bs[cur].removeAttribute("aria-current");cur=i;bs[i].setAttribute("aria-current","true");
  au.src=dl.href=bs[i].dataset.src;au.play();now.textContent=bs[i].querySelector("span").textContent+"　"+bs[i].querySelector("b").textContent;
  dl.download=now.textContent.replace("　"," ")+".m4a";dl.hidden=false}
bs.forEach(function(b,i){b.onclick=function(){if(i!=cur)play(i);else if(au.paused)au.play();else au.pause()}});
au.onended=function(){if(cur+1<bs.length)play(cur+1)};
})()"""


def write_music(doc, music):
    """游戏音乐：音频在 docs/music/（Serenes Forest 的游戏原声录音转成的 64kbps AAC）。"""
    rows = ''.join(f'<li><button type="button" data-src="{LINK}music/{esc(m["file"])}"><span>{m["no"]:03d}</span>'
                   f'<b>{esc(m["title"])}</b><small>{esc(m["note"])}</small></button></li>' for m in music)
    doc('other/music.html', '游戏音乐',
        f'<h1>游戏音乐</h1><p class="note">音乐室的全部 69 首，加上音乐室里没有的「Fin」。音频是 <a href="{MUSIC_SRC}" target="_blank">Serenes Forest</a> '
        '录制的游戏原声（为减小体积重新压缩过）。点曲名开始播放，播完自动接下一首。曲名是官方英文名，使用场合译自 Serenes Forest 的资料。</p>'
        # 播放器浮在顶部。Chrome 的 ⋮ 菜单从按钮往上展开，有「下载」一项时会被挤出屏幕，
        # 所以原生菜单去掉下载（只剩播放速度，放得下），另在播放器栏里放下载链接
        '<div class="player"><p><span id="now">点下面的曲名开始播放</span><a id="dl" hidden>下载</a></p>'
        '<audio id="au" controls controlslist="nodownload" preload="none"></audio></div>'
        f'<ol class="tracks">{rows}</ol><script>{MUSIC_JS}</script>')


def export_art(rom, tbl, faces, pages, chars, items, site, people=()):
    """生成网页用到的图片（docs/img/）：说话人头像 f/（脸部 56×56）、支援和结局角色大头像 p/（96×80）、
    对话背景 bg/（240×160）、道具图标 i/（16×16）、关卡地图 map/。people：有角色主页的人，也导出大头像。
    返回 {'face': {名字: 路径}, 'portrait': {名字: 路径}, 'map': {章节序号: (路径, 宽, 高)}}。"""
    name_pid = {}  # 名字 -> 头像编号：人物表登记的优先，其次头像名单
    for _, nid, a in table(rom, tbl, CHAR_TABLE, 0x34, 4):
        if rom.u16(a + 6):
            name_pid.setdefault(text(rom, tbl, nid), rom.u16(a + 6))
    for pid, name in sorted(faces.items()):
        if name:
            name_pid.setdefault(name, pid)
    speakers, scenes, portraits = {c['name'] for c in chars}, {COVER}, set(people)

    def walk(ps):
        for p in ps:
            scenes.update(p.get('bgs', {}).values())
            portraits.add(p.get('who'))
            portraits.update(n for _, _, cards in p.get('endings', []) for c in cards for n in c['who'])
            speakers.update(sp for _, items in p['sections'] for _, _, lines in items for sp, _ in lines if sp)
            walk(p.get('subpages', []))
            for name, _, partners in p.get('hub', []):
                speakers.add(name)
                speakers.update(o for o, _, _ in partners)
    walk(pages)
    art = {'face': {}, 'portrait': {}}
    for sub in ('f', 'p', 'bg', 'i'):
        os.makedirs(os.path.join(site, 'img', sub), exist_ok=True)
    for name in speakers | portraits:
        pid = name_pid.get(name)
        face = None if pid is None else fe8gfx.face_crop(rom.d, pid)
        if face is None:
            continue
        face.png(os.path.join(site, 'img', 'f', f'{pid:02x}.png'))
        art['face'][name] = f'img/f/{pid:02x}.png'
        if name in portraits:
            fe8gfx.portrait(rom.d, pid).png(os.path.join(site, 'img', 'p', f'{pid:02x}.png'))
            art['portrait'][name] = f'img/p/{pid:02x}.png'
    for k in scenes:  # 'bg/NN' 对话背景
        fe8gfx.background(rom.d, int(k[3:])).png(os.path.join(site, 'img', k + '.png'), alpha=False)
    for k in {i['icon'] for i in items}:
        fe8gfx.icon(rom.d, k).png(os.path.join(site, 'img', 'i', f'{k:02x}.png'))
    os.makedirs(os.path.join(site, 'img', 'map'), exist_ok=True)
    art['map'], done = {}, {}  # 章节序号 -> (路径, 宽, 高)：关卡地图 map/（每格 16×16）；两篇共用的地图（5 个编号相同）只画一次
    for k in [k for c in CHAPTERS for k in c['ks']] + [k for k, _ in EXTRA_MAPS]:
        a = CHAPTER_DATA + k * 0x94 + 4  # 章节数据 +4～+8：图块集1、图块集2、调色板、图块组合表、地图在资源表（即事件指针表）里的编号
        if rom.d[a:a + 5] not in done:
            m = fe8gfx.chapter_map(rom.d, EVENT_TABLE, a)
            m.png(os.path.join(site, 'img', 'map', f'{k:02x}.png'), alpha=False)
            done[rom.d[a:a + 5]] = (f'img/map/{k:02x}.png', m.w, m.h)
        art['map'][k] = done[rom.d[a:a + 5]]
    return art
