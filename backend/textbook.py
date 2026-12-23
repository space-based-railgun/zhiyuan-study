# -*- coding: utf-8 -*-
"""AI 辅助研读教材：上传教材（PDF/TXT/MD/DOCX 文本）→ 自动分段 → 逐段 AI 精读卡
（要点/概念卡/引导问题/易错点）→ 段末自测 → 进度记忆 → 整章验收卷。
交互形态类似分步 agent：用户按段推进，AI 按需生成（点开哪段生成哪段），缓存持久化。"""
import re
import time
import uuid

from . import llm, store

MAX_BOOKS = 20
MAX_CHUNKS = 40
TARGET_CHUNK = 1100
MAX_TEXT = 120_000


def _path(sid):
    return store._path(sid, 'textbook.json')


def _load(sid):
    return store._read_json(_path(sid), {'books': {}})


def _save(sid, d):
    store._write_json(_path(sid), d)


def _chunk(text, target=TARGET_CHUNK):
    paras = [p.strip() for p in re.split(r'\n\s*\n|\n', text) if p.strip()]
    chunks, cur, size = [], [], 0
    for p in paras:
        if size + len(p) > target and cur:
            chunks.append('\n'.join(cur))
            cur, size = [], 0
        cur.append(p)
        size += len(p)
    if cur:
        chunks.append('\n'.join(cur))
    return chunks[:MAX_CHUNKS]


# ---------------- 上传与分段 ----------------

def upload(sid, name, text):
    """新建教材：按段落边界切成研读段（~1100 字/段，最多 40 段）。"""
    text = (text or '').strip()
    if len(text) < 200:
        raise ValueError('教材内容太短（少于 200 字），请检查文件是否为扫描版/空文档')
    text = text[:MAX_TEXT]
    d = _load(sid)
    if len(d.get('books', {})) >= MAX_BOOKS:
        raise ValueError('教材数量已达上限（%d 本），请先删除旧的' % MAX_BOOKS)
    chunks = _chunk(text)
    bid = uuid.uuid4().hex[:10]
    d.setdefault('books', {})[bid] = {
        'name': (name or '未命名教材').strip()[:60], 'created': time.time(),
        'chunks': [{'idx': i, 'title': (c[:18] + '…' if len(c) > 18 else c), 'text': c}
                   for i, c in enumerate(chunks)],
        'progress': -1, 'lessons': {}, 'quizzes': {},
    }
    _save(sid, d)
    store.log_event(sid, 'textbook', {'action': 'upload', 'name': name[:40], 'chunks': len(chunks)})
    return {'book_id': bid, 'chunks': len(chunks)}


def list_books(sid):
    d = _load(sid)
    out = []
    for bid, b in d.get('books', {}).items():
        n = len(b.get('chunks', []))
        out.append({'book_id': bid, 'name': b.get('name', ''), 'chunks': n,
                    'progress': b.get('progress', -1),
                    'lessons_done': len(b.get('lessons', {})),
                    'created': b.get('created')})
    return sorted(out, key=lambda x: -x['created'])


def _book(sid, bid):
    b = _load(sid).get('books', {}).get(bid)
    if not b:
        raise ValueError('教材不存在（可能已被删除）')
    return b


def _save_book(sid, bid, b, d=None):
    if d is None:
        d = _load(sid)
    d['books'][bid] = b
    _save(sid, d)


def outline(sid, bid):
    """分段目录（含精读卡/自测是否已生成、进度）。"""
    b = _book(sid, bid)
    return {'name': b.get('name', ''), 'chunks': [
        {'idx': c['idx'], 'title': c['title'], 'len': len(c['text']),
         'lesson': c['idx'] in b.get('lessons', {}),
         'quiz': c['idx'] in b.get('quizzes', {})} for c in b.get('chunks', [])],
        'progress': b.get('progress', -1)}


def raw_section(sid, bid, idx):
    b = _book(sid, bid)
    c = next((x for x in b['chunks'] if x['idx'] == int(idx)), None)
    return c


# ---------------- 逐段精读卡 ----------------

def _lesson_prompt(text):
    return ('你是精读导师，带学生逐段研读教材。以下是一段教材原文，请生成「研读卡」，'
            '严格输出 JSON（不要 markdown 代码块）：\n'
            '{"title": "本段小标题（不超过 12 字）", '
            '"key_points": ["要点 1", "要点 2", … 最多 4 条，每条不超过 40 字], '
            '"concepts": [{"term": "关键术语", "note": "一句话解释（不超过 30 字）"}] 最多 4 个, '
            '"questions": ["精读引导问题 1（让学生带着问题读）", "引导问题 2"], '
            '"pitfalls": "本段最容易忽略或误解的地方（不超过 60 字）", '
            '"summary": "本段一句话小结（不超过 50 字）"}\n\n教材原文：\n' + text[:3000])


def section_lesson(sid, bid, idx):
    """生成（或复用）某段研读卡，并把进度推进到该段。"""
    b = _book(sid, bid)
    idx = int(idx)
    c = next((x for x in b['chunks'] if x['idx'] == idx), None)
    if not c:
        raise ValueError('没有这一段')
    lessons = b.setdefault('lessons', {})
    if idx in lessons:
        card = lessons[idx]
    else:
        card = None
        if llm.available():
            try:
                res = llm.chat_json([{'role': 'user', 'content': _lesson_prompt(c['text'])}],
                                    temperature=0.4, max_tokens=900, retries=2)
                if res and res.get('key_points'):
                    card = {
                        'title': str(res.get('title', ''))[:16],
                        'key_points': [str(x)[:60] for x in (res.get('key_points') or [])][:4],
                        'concepts': [{'term': str(x.get('term', ''))[:24], 'note': str(x.get('note', ''))[:40]}
                                     for x in (res.get('concepts') or []) if isinstance(x, dict)][:4],
                        'questions': [str(x)[:80] for x in (res.get('questions') or [])][:3],
                        'pitfalls': str(res.get('pitfalls', ''))[:80],
                        'summary': str(res.get('summary', ''))[:60],
                        'offline': False,
                    }
            except llm.LLMError:
                card = None
        if not card:
            # 离线兜底：原文骨架 + 模板引导
            sents = re.split(r'[。！？\n]', c['text'])
            sents = [x.strip() for x in sents if len(x.strip()) >= 12]
            card = {'title': c['title'], 'key_points': ['精读本段原文，注意标黑体/反复出现的术语'],
                    'concepts': [], 'questions': ['这一段的核心结论是什么？', '它和上一段有什么联系？'],
                    'pitfalls': '离线模式仅提供原文骨架，接入 AI 后生成完整精读卡', 'summary': sents[0][:50] if sents else '',
                    'offline': True}
        lessons[idx] = card
    if b.get('progress', -1) < idx:
        b['progress'] = idx
    _save_book(sid, bid, b)
    store.log_event(sid, 'textbook', {'action': 'lesson', 'bid': bid, 'idx': idx, 'offline': card.get('offline', False)})
    return {'lesson': card, 'chunk': c, 'total': len(b.get('chunks', []))}


# ---------------- 段末自测 ----------------

def section_quiz(sid, bid, idx):
    """生成（或复用）段末自测题 2 道。"""
    b = _book(sid, bid)
    idx = int(idx)
    c = next((x for x in b['chunks'] if x['idx'] == idx), None)
    if not c:
        raise ValueError('没有这一段')
    quizzes = b.setdefault('quizzes', {})
    if idx in quizzes:
        return {'quiz': quizzes[idx]}
    out = None
    if llm.available():
        try:
            res = llm.chat_json([{'role': 'user', 'content':
                '你是精读导师。基于以下教材段落出 2 道自测题（1 道概念理解 + 1 道应用/计算，题干含足够条件），'
                '严格输出 JSON：{"questions": [{"q": "题干", "a": "参考答案（不超过 120 字）", "type": "概念|应用"}]}'
                '\n\n教材原文：\n' + c['text'][:3000]}], temperature=0.5, max_tokens=800, retries=2)
            qs = [{'q': str(x.get('q', ''))[:200], 'a': str(x.get('a', ''))[:160],
                   'type': str(x.get('type', '概念'))} for x in (res.get('questions') or []) if isinstance(x, dict)]
            qs = [x for x in qs if x['q']]
            if qs:
                out = qs[:2]
        except llm.LLMError:
            out = None
    if not out:
        card = b.get('lessons', {}).get(idx)
        qs = card.get('questions', ['用自己的话说出本段的核心结论。']) if card else ['用自己的话说出本段的核心结论。']
        out = [{'q': q, 'a': '（离线模式无参考答案，自评后对照原文确认）', 'type': '概念'} for q in qs[:2]]
    quizzes[idx] = out
    if b.get('progress', -1) < idx:
        b['progress'] = idx
    _save_book(sid, bid, b)
    return {'quiz': out}


# ---------------- 整章验收 ----------------

def chapter_quiz(sid, bid):
    """整章综合验收：基于各段标题与摘要出 5 道综合自测（覆盖尽量多的段）。"""
    b = _book(sid, bid)
    chunks = b.get('chunks', [])
    lessons = b.get('lessons', {})
    digest = '\n'.join('段%d：%s｜首句：%s' % (c['idx'], (lessons.get(c['idx']) or {}).get('title', c['title']),
                                           c['text'][:100]) for c in chunks[:MAX_CHUNKS])
    out = None
    if llm.available():
        try:
            res = llm.chat_json([{'role': 'user', 'content':
                '你是精读导师。学生已逐段研读完这份教材，请出 5 道整章综合验收题（覆盖尽量多的段落，'
                '至少 1 道跨段综合题），严格输出 JSON：'
                '{"questions": [{"q": "题干", "a": "参考答案（不超过 150 字）", "covers": "覆盖的段号，如 0,2"}]}'
                '\n\n各段概要：\n' + digest[:6000]}], temperature=0.5, max_tokens=1200, retries=2)
            qs = [{'q': str(x.get('q', ''))[:220], 'a': str(x.get('a', ''))[:200],
                   'covers': str(x.get('covers', ''))} for x in (res.get('questions') or []) if isinstance(x, dict)]
            qs = [x for x in qs if x['q']]
            if len(qs) >= 3:
                out = qs[:5]
        except llm.LLMError:
            out = None
    if not out:
        out = [{'q': '综合作答：用 200 字概述整章的主线与各段关系（AI 接入后可生成覆盖更准的验收卷）',
               'a': '自评：是否提到各段标题要点', 'covers': 'all'}]
    b.setdefault('chapter_quiz', {})
    key = str(time.time())
    b['chapter_quiz'][key] = out
    _save_book(sid, bid, b)
    return {'quiz': out, 'book_id': bid}


# ---------------- 进度 ----------------

def set_progress(sid, bid, idx):
    b = _book(sid, bid)
    b['progress'] = int(idx)
    _save_book(sid, bid, b)
    return {'ok': True, 'progress': int(idx)}


def delete(sid, bid):
    d = _load(sid)
    if bid in d.get('books', {}):
        d['books'].pop(bid)
        _save(sid, d)
        store.log_event(sid, 'textbook', {'action': 'delete', 'bid': bid})
        return True
    return False


def dashboard_hint(sid):
    """行动卡用：返回最近在研读的教材与下一段，无则 None。"""
    books = list_books(sid)
    for b in books:
        if b['progress'] is not None and b['progress'] >= 0:
            nxt = min(b['progress'] + 1, b['chunks'] - 1)
            return {'book_id': b['book_id'], 'name': b['name'], 'next_idx': nxt,
                    'chunks': b['chunks'], 'lessons_done': b['lessons_done']}
    if books:
        b = books[0]
        return {'book_id': b['book_id'], 'name': b['name'], 'next_idx': 0, 'chunks': b['chunks'],
                'lessons_done': b['lessons_done']}
    return None
