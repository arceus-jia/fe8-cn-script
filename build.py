"""一键生成：从汉化版 ROM 提取全部文本和数据，写出纯文本版（output/）和网站（docs/），最后跑自检。

用法：python3 build.py [ROM 路径]（默认取 rom/ 目录下的 .gba）
"""
import csv
import glob
import json
import os
import shutil
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # 用 python3 -I 运行时也能导入同目录模块
from fe8text import (CHAPTERS, CHAR_TABLE, CLASS_TABLE, EXTRA_MAPS, ITEM_TABLE, TEXT_COUNT, Rom, build_pages, chapter_enemies,
                     face_names, fmt, item_data, load_tbl, script, table, text, unit_data, write_txt)
from fe8site import export_art, write_site


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    rom = Rom(sys.argv[1] if len(sys.argv) > 1 else glob.glob(os.path.join(here, 'rom', '*.gba'))[0])
    tbl = load_tbl(os.path.join(here, 'fe8_cn.tbl'))
    out, site = os.path.join(here, 'output'), os.path.join(here, 'docs')
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(os.path.join(out, '章节'))
    faces = face_names(rom, tbl)

    with open(os.path.join(out, '全文本.txt'), 'w', encoding='utf-8') as f:
        for i in range(TEXT_COUNT):
            body = script(rom, tbl, i, faces)
            if body:
                f.write('#%04X\n%s\n\n' % (i, fmt(body)))

    glossary = [['类别', '编号', '名称', '说明']]
    for kind, base, size, off in (('人物', CHAR_TABLE, 0x34, 4), ('职业', CLASS_TABLE, 0x54, 4), ('道具', ITEM_TABLE, 0x24, 6)):
        for k, name_id, a in table(rom, tbl, base, size, off):
            glossary.append([kind, '%02X' % k, text(rom, tbl, name_id), text(rom, tbl, rom.u16(a + 2)).replace('\n', ' ')])
    with open(os.path.join(out, '名词表.csv'), 'w', encoding='utf-8-sig', newline='') as f:
        csv.writer(f).writerows(glossary)

    pages = build_pages(rom, tbl, faces)
    for p in pages:
        if 'subpages' in p:  # 支援对话：每个角色一个文件
            os.makedirs(os.path.join(out, p['name']), exist_ok=True)
            for sp in p['subpages']:
                write_txt(sp, os.path.join(out, p['name'], sp['name'] + '.txt'))
            continue
        sub = '章节' if p['name'][:2].isdigit() else ''
        write_txt(p, os.path.join(out, sub, p['name'] + '.txt'))

    names = {k: text(rom, tbl, nid) for k, nid, _ in table(rom, tbl, CHAR_TABLE, 0x34, 4)}
    units, items = unit_data(rom, tbl), item_data(rom, tbl)
    music = json.load(open(os.path.join(here, 'music.json'), encoding='utf-8'))  # 曲目表，音频在 music/
    recruit = json.load(open(os.path.join(here, 'recruit.json'), encoding='utf-8'))  # 入手方式，译自 Serenes Forest
    route = ('艾瑞珂篇', '伊弗列姆篇')
    enemies = [[(route[j] if len(c['ks']) > 1 else None, chapter_enemies(rom, tbl, k, names)) for j, k in enumerate(c['ks'])] for c in CHAPTERS]
    extra = [(name, chapter_enemies(rom, tbl, k, names)) for k, name in EXTRA_MAPS]
    shutil.rmtree(site, ignore_errors=True)  # docs/ 全部由脚本生成，先清空，免得留下改名前的旧页面
    os.makedirs(site)
    shutil.copytree(os.path.join(here, 'music'), os.path.join(site, 'music'))
    chara = json.load(open(os.path.join(here, 'chara.json'), encoding='utf-8'))['chars']  # 角色主页：立绘、官网介绍、FEH 形象
    for c in chara:
        c['sf'] = os.path.exists(os.path.join(here, 'chara', 'art', c['slug'] + '.jpg'))
    voice = json.load(open(os.path.join(here, 'voice.json'), encoding='utf-8'))  # FEH 语音：{网址名: 声优和挑选的台词}，音频在 voice/
    for c in chara:
        c['voice'] = voice.get(c['slug'])
    shutil.copytree(os.path.join(here, 'voice'), os.path.join(site, 'voice'))
    for slug, v in voice.items():  # 每人一个打包下载：文件名带译文，另附台词表；时间戳固定，内容不变时 zip 也不变
        with zipfile.ZipFile(os.path.join(site, 'voice', slug + '.zip'), 'w') as z:
            put = lambda name, data: z.writestr(zipfile.ZipInfo(name), data)
            for j, l in enumerate(v['lines'], 1):
                for k, name in (('jp', '日'), ('en', '英')):
                    with open(os.path.join(here, 'voice', slug, f'{j:02d}_{k}.m4a'), 'rb') as f:
                        put(f'{j:02d}{name} {l["zh"]}.m4a', f.read())
            put('台词.txt', f'日文：{v["jp"]}\r\n英文：{v["en"]}\r\n\r\n' + '\r\n'.join(
                f'{j:02d} {l["zh"]}\r\n　日 {l["jp"]}\r\n　英 {l["en"]}\r\n' for j, l in enumerate(v['lines'], 1)))
    shutil.copytree(os.path.join(here, 'chara'), os.path.join(site, 'img', 'chara'))
    art = export_art(rom, tbl, faces, pages, units[0], items, site, people=[c['name'] for c in chara])
    write_site(pages, glossary, units, items, music, recruit, enemies, extra, site, art, chara=chara)  # GitHub Pages：main 分支 /docs

    # 自检：几处人工核对过的原文和数据
    assert '珀卡拉山脈' in text(rom, tbl, 0x893) and '卯足了劲' in text(rom, tbl, 0xC2C) and '砝码' in text(rom, tbl, 0xC81)  # 生僻字
    page = {p['name'][3:].split('_')[0] if p['name'][:2].isdigit() else p['name']: p for p in pages}
    said = lambda p, t: [(sp, s) for tt, _, lines in (x for _, items in p['sections'] for x in items) if tt == t for sp, s in lines]
    tags = lambda p: {t: tag for _, items in p['sections'] for t, tag, _ in items}
    assert ('娜塔莎', '……呃……') in said(page['第5章'], 0x98A)  # SPEAKER_FIXES
    assert ('塞思', '城内有人过来了……') in said(page['第7章'], 0x9C5)
    assert ('伊弗列姆', '没那么多钱。') in said(page['第14章（伊弗列姆篇）'], 0xAD4)
    e14, i14 = tags(page['第14章（艾瑞珂篇）']), tags(page['第14章（伊弗列姆篇）'])  # 雷纳克的雇用（队列）文本归到两篇第14章
    assert e14[0xA58] == i14[0xA58] == '【拉切尔与雷纳克交谈】' and e14[0xA59] == '【艾瑞珂与雷纳克交谈】' and i14[0xAD2] == '【伊弗列姆与雷纳克交谈】'
    assert 0x899 in tags(page['第15章']) and all(t in tags(page['第8章']) for t in range(0xBD5, 0xBD9))  # TEXT_CHAPTER
    assert '【第1回合起】' not in tags(page['第1章']).values() and tags(page['第1章'])[0x8F4] == '【我方进入指定区域后】'
    death = page['阵亡与撤退台词']
    assert all(sp == '阿米莉娅' for t in range(0xC08, 0xC0D) for sp, _ in said(death, t))  # 见习职业转职台词：0x1F6D2C 的表
    assert len(page['尾声']['sections'][0][1]) >= 2  # 片尾剧情两篇各一段
    sup = page['支援对话']
    assert sum(len(partners) for _, _, partners in sup['hub']) == 83 * 2  # Serenes Forest：83 组支援
    chars, _, classes = units
    char = {c['name']: c for c in chars}
    assert list(char['艾瑞珂']['growth'].values())[:7] == [70, 40, 60, 60, 60, 30, 30] and char['艾瑞珂']['base']['速度'] == 9
    assert char['库格']['lv'] == '11／9' and char['利昂']['post'] and not char['塔娜']['post']
    # 日版底的数值（Serenes Forest 是美版）：TASVideos 论坛指出日版雷纳克力、技、速比美版低 2、5、2（美版 10/16/17）
    assert [char['雷纳克']['base'][s] for s in ('力量', '技术', '速度')] == [8, 11, 15]
    assert [(c['lv'], c['base']['HP'], c['note']) for c in chars if c['name'] == '奥尔森'] == [(3, 34, '第5章外传'), (13, 47, '通关后')]
    item = {i['name']: i for i in items}
    assert item['铁剑']['price'] == 460 and item['铁剑']['uses'] == 46 and item['细身剑']['might'] == 3 and item['突刺剑']['rank'] == '艾瑞珂专用'
    assert item['吉克穆特']['might'] == 19 and item['吉克林迪']['might'] == 16  # 日版；美版吉克穆特是 17
    pro = next(e for r, e in enemies[0])  # 序章：开场过场里的彼加尔德、利昂等不算开场敌军；教学模式第1回合才出场的奥尼尔不重复计
    assert [u['name'] for u in pro['main'] if u['boss']] == ['奥尼尔'] and len(pro['main']) == 3 and not pro['reinf']
    bosses = lambda n: [u['name'] for r, e in enemies[n] for u in e['main'] if u['boss']]
    assert bosses(2) == ['波恩'] and bosses(3) == ['帕滋帕']  # 第2章开场过场里的帕滋帕（DISA 撤下）是第3章的头目
    assert [u['class'] for r, e in enemies[13] for u in e['main'] if u['boss']] == ['半人马']  # 无头像的魔物头目（CA_BOSS）
    tower1 = extra[0][1]
    assert tower1['main'] and sum(u['gen'] for u in tower1['main']) == 16 and tower1['bonus'] == (-2, 5)
    assert not extra[-1][1]['skirmish']  # 梅雷卡那海岸的遭遇战表是开场敌军的副本
    assert {c['name'] for c in chara} - set(art['portrait']) == {'弗德斯'}  # chara.json 的名字都对得上游戏里的人物（魔王弗德斯没有头像）
    eirika = open(os.path.join(site, 'chara', 'eirika.html'), encoding='utf-8').read()  # 官网介绍、立绘、FEH 形象、支援、结局
    assert '鲁内斯王国的公主' in eirika and 'img/chara/art/eirika.jpg' in eirika and eirika.count('img/chara/feh/') == 10 and 'support/sup' in eirika
    assert sum(c['sf'] for c in chara) == 47 and sum(len(c['feh']) for c in chara) == 94  # 每人都有本作的官方立绘，FEH 只放在下面的画廊
    duessel = open(os.path.join(site, 'chara', 'duessel.html'), encoding='utf-8').read()  # 杜塞尔的主图曾用了 FEH 版
    assert '<figure class="art sf"><img src="../img/chara/art/duessel.jpg"' in duessel and 'Fire Emblem Wiki' in duessel
    # 同名职业只标「（女）」或领主的主角名，不再标「第一个使用者」（杜塞尔的重骑士曾写成「重骑士（吉利安姆）」）
    assert {c['label'].partition('（')[2] for c in units[1]} == {'', '女）', '艾瑞珂）', '伊弗列姆）'} and '（吉利安姆）' not in duessel
    ephraim = open(os.path.join(site, 'chara', 'ephraim.html'), encoding='utf-8').read()  # 双人英雄在搭档的主页上也要有
    assert 'eirik_twin_refulgence_slide01' in ephraim and 'hector_into_the_fray_slide01' in ephraim and 'lyon_esteemed_royals_slide01' in eirika
    orson = open(os.path.join(site, 'chara', 'orson.html'), encoding='utf-8').read()  # 两次加入的初期能力各一行
    assert '<td>第5章外传</td>' in orson and '<td>通关后</td>' in orson
    assert len(set(art['map'].values())) == 49 and art['map'][0][1:] == (240, 160) and art['map'][0x0F] == art['map'][0x1C]  # 关卡地图：序章 15×10 格；第15章起两篇共用一张
    c15 = open(os.path.join(site, 'story', 'c22.html'), encoding='utf-8').read()  # 剧情页在正文后放收起的「本章地图」，两篇共用的只放一次
    assert c15.index('<details class="chmap">') > c15.rindex('class="av"') and c15.count('img/map/') == 1
    epage = open(os.path.join(site, 'data', 'enemies.html'), encoding='utf-8').read()
    assert 'img/map/24.png' in epage and 'img/map/39.png' in epage  # 塔 1 层、梅雷卡那海岸
    mpage = open(os.path.join(site, 'other', 'music.html'), encoding='utf-8').read()  # 播放器浮在顶部时 ⋮ 菜单往上展开，「下载」会出屏幕：原生菜单去掉下载，播放器栏另放链接
    assert 'controlslist="nodownload"' in mpage and 'id="dl"' in mpage and mpage.index('class="player"') < mpage.index('class="tracks"')
    assert all(len(zipfile.ZipFile(os.path.join(site, 'voice', s + '.zip')).namelist()) == 2 * len(v['lines']) + 1 for s, v in voice.items())
    for slug, v in voice.items():  # 每句的日文、英文音频都在，页面上都有按钮
        vpage = open(os.path.join(site, 'chara', slug + '.html'), encoding='utf-8').read()
        for j in range(1, len(v['lines']) + 1):
            for lang in ('jp', 'en'):
                f = f'voice/{slug}/{j:02d}_{lang}.m4a'
                assert os.path.exists(os.path.join(site, f)) and f in vpage, f
    print('完成：', out, site)


if __name__ == '__main__':
    main()
