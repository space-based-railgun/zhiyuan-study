"""按档案和科目保存最近一天的练习。读取与预览不发题、不计分。"""
from copy import deepcopy
from datetime import date
from functools import lru_cache
import json
from pathlib import Path
import random
import uuid

from . import knowledge, learning, llm, plan, points, store, wrongbook


@lru_cache(maxsize=1)
def questions():
    # 内置练习随版本发布，与用户编辑的题库分开。
    return json.loads((Path(store.BASE) / 'data/bank/coach_questions.json').read_text(encoding='utf8'))


def _today():
    return date.today()


def _date(value):
    if value == '':
        return None
    try:
        result = date.fromisoformat(value)
        if result.isoformat() == value:
            return result
    except (TypeError, ValueError):
        pass
    raise ValueError('请选择有效的考试日期')


def _schedule(settings, course, today):
    minutes = settings.get('minutes', course.get('daily_minutes', 20))
    try:
        exam = _date(settings.get('exam', course.get('exam_date', '')))
    except ValueError:  # 早期版本的计划可以手工填写日期
        exam = None
    left = (exam - today).days if exam else None
    phase = 'regular'
    total = 3 + sum(minutes >= n for n in (20, 30, 45))
    if left == 0:
        phase, total = 'today', 3
    elif left is not None and 1 <= left <= 7:
        phase = 'sprint'
        if left <= 2:
            total = min(4, total)
    elif left is not None and left < 0:
        phase = 'past'
    return dict(minutes=minutes, exam=exam.isoformat() if exam else '', left=left,
                phase=phase, total=total, custom=bool(settings))


def _pathway(sid, subject, course, phase):
    kps = knowledge.get_subject(subject)['kps']
    levels = store.mastery_levels(sid)
    scores = {k: levels[k]['score'] for k in kps if k in levels and
              isinstance(levels[k], dict) and isinstance(levels[k].get('score'), (int, float))}
    due = {x.get('kp_id') for x in wrongbook._load(sid)['items']
           if x.get('subject') == subject and not x.get('resolved') and not x.get('review_graduated')}
    planned = next((d['kp_ids'] for d in course.get('days', []) if d['day'] == course['today']), [])
    gaps = learning.recent_gaps(sid, subject) - scores.keys()
    review = [k for k in kps if k in due or k in gaps or scores.get(k, 100) < 70]
    review.sort(key=lambda k: (k not in due, scores.get(k, 0)))
    sprint = phase in ('sprint', 'today')
    priority = review + planned if sprint else planned + review
    # 冲刺时优先回顾已经接触的考点。其余时段优先引入新内容。
    known = sorted((k for k in scores if scores[k] >= 70 and k not in priority), key=scores.get)
    order = plan.ordered_topics(subject, priority, known)
    if sprint:
        focus = knowledge.prereq_closure(subject, priority)
        order = [k for k in order if k in focus] + known + order
    else:
        order += known
    prereqs = knowledge.prereq_closure(subject, priority) - set(priority)
    path = []
    for k in dict.fromkeys(order):
        if k not in questions():
            continue
        reason = ('错题回顾' if k in due else '近期答错' if k in gaps else '补足基础' if k in prereqs else
                  '薄弱考点' if k in review else '今日计划' if k in planned else
                  '巩固复习' if k in scores else '新考点')
        path.append(dict(id=k, name=kps[k]['name'], reason=reason, score=scores.get(k)))
    if not path:
        raise ValueError('该科目暂无配套练习')
    return path


def _question(session, subject):
    history = session['results']
    path = session['path']
    level = session['level']
    # 优先练新考点。挑战题答错时，先用同一考点的基础题巩固。
    seen = {r['stem'] for r in history}
    studied = {r['kid'] for r in history}
    retry = history[-1]['kid'] if history and not history[-1]['correct'] else None
    candidates = sorted(path, key=lambda p: (p['id'] != retry, p['id'] in studied))
    for topic in candidates:
        kid = topic['id']
        stem, answer, *rest = questions()[kid][int(level == 2)]
        if stem in seen:
            continue
        options = rest[:-1]
        random.shuffle(options)
        options = options[:2 if level == 0 else 3] + [answer]
        random.shuffle(options)
        key_points = knowledge.get_kp(subject, kid).get('key_points') or []
        return dict(id=uuid.uuid4().hex, kid=kid, name=topic['name'], stem=stem, options=options,
                    level=level, hint=key_points[0] if level == 0 and key_points else '',
                    answer=options.index(answer), explanation=rest[-1])
    raise ValueError('本轮已无可用新题')


def _grade(sid, subject, session, choice):
    q = session['question']
    if type(choice) is not int or not 0 <= choice < len(q['options']):
        raise ValueError('请先选择有效选项')
    correct = choice == q['answer']
    rec = store.observe_answer(sid, q['kid'], subject, correct)
    for item in session['path']:
        if item['id'] == q['kid']:
            item['score'] = rec['score']
    earned = 0
    if correct:
        source = 'coach:%s:%s:%d' % (session['day'], subject, len(session['results']))
        earned = points.notify_kp(sid, subject, q['kid'], coach_source=source, topic_name=q['name'])
    else:
        kind = 'math' if subject in ('linear_algebra', 'calculus') else 'course'
        wrongbook.add(sid, kind, q['name'], q['stem'], your=q['options'][choice],
                      answer=q['options'][q['answer']], note=q['explanation'],
                      subject=subject, kp_id=q['kid'], ref='coach')
    session['level'] = max(0, min(2, q['level'] + (1 if correct else -1)))
    session['results'].append(dict(q, choice=choice, correct=correct, earned=earned))
    if len(session['results']) == session['total']:
        right = sum(r['correct'] for r in session['results'])
        store.log_event(sid, 'coach', {'subject': subject, 'summary': '%s · 答对 %s/%s' % (
            knowledge.subjects()[subject], right, session['total'])})


def _explain(result):
    prompt = '考点 %s\n题目 %s\n所选 %s\n正确答案 %s\n依据 %s' % (
        result['name'], result['stem'], result['options'][result['choice']],
        result['options'][result['answer']], result['explanation'])
    if llm.available():
        try:
            reply = llm.chat([{'role': 'system', 'content': '用中文解释所选答案的对错，补充一个易错点和一个自检方法。限 120 字。'},
                              {'role': 'user', 'content': prompt}], temperature=0.3, timeout=18, max_tokens=450)
            if isinstance(reply, str) and reply.strip():
                return {'source': 'AI 点拨', 'text': reply.strip()[:900]}
        except (llm.LLMError, OSError, ValueError):
            pass
    return {'source': '本地复习提示 · AI 暂不可用',
            'text': '盖住答案，先用自己的话解释「%s」，再逐项排除干扰项。%s' % (result['name'], result['explanation'])}


def request(sid, data, post=False):
    if not sid or not store.get_profile(sid):
        raise ValueError('请先选择学习档案')
    if not isinstance(data, dict):
        raise ValueError('请求格式不正确')
    action = data.get('action') if post else 'view'
    if action not in ('view', 'settings', 'reset', 'start', 'answer', 'next', 'explain'):
        raise ValueError('未知操作')
    with learning.lock:
        state_file = store._path(sid, 'coach.json')
        saved = store._read_json(state_file, {}, strict=True)
        state = deepcopy(saved)
        course = plan.get(sid) or {}
        subject = data.get('subject') or state.get('subject') or course.get('subject') or 'linear_algebra'
        if not isinstance(subject, str) or not knowledge.get_subject(subject):
            raise ValueError('未知科目')
        if course.get('subject') != subject:
            course = {}
        entry = state.setdefault('subjects', {}).setdefault(subject, {})
        today = _today()
        if action == 'settings':
            minutes = data.get('minutes')
            if type(minutes) is not int or not 10 <= minutes <= 180:
                raise ValueError('每日学习时长应为 10 到 180 分钟')
            _date(data.get('exam', ''))
            entry['settings'] = dict(minutes=minutes, exam=data.get('exam', ''))
        elif action == 'reset':
            entry.pop('settings', None)
        view = _schedule(entry.get('settings', {}), course, today)
        session = entry.get('session', {})
        if session.get('day') != today.isoformat():
            session = {}
        if action == 'start' and not session:
            if entry.get('session'):
                learning.archive_sessions(sid, state)
            path = _pathway(sid, subject, course, view['phase'])
            level = 2 if (path[0]['score'] or 0) >= 85 else 0 if (path[0]['score'] or 0) < 40 else 1
            session = dict(day=today.isoformat(), path=path, total=view['total'], results=[], level=level)
            session['question'] = _question(session, subject)
            entry['session'] = session
        results = session.get('results', [])
        current = session.get('question')
        graded = bool(current and results and results[-1]['id'] == current['id'])
        if action in ('answer', 'next', 'explain'):
            if not current or data.get('id') != current['id']:
                raise ValueError('练习已更新，请刷新页面')
            if action == 'answer' and not graded:
                _grade(sid, subject, session, data.get('choice'))
                graded = True
            if action in ('next', 'explain') and not graded:
                raise ValueError('请先提交本题')
            if action == 'next':
                current = session['question'] = (_question(session, subject)
                           if len(results) < session['total'] else None)
                graded = False
        if action not in ('view', 'explain'):
            state['subject'] = subject
            if state != saved:
                state['revision'] = uuid.uuid4().hex
                store._write_json(state_file, state)
        view.update(subject=subject, day=today.isoformat(), total=session.get('total', view['total']),
                    done=len(results), started=bool(session))
        if not post and data.get('summary') == '1':
            return view
        if action != 'explain':
            path = session.get('path') or _pathway(sid, subject, course, view['phase'])
            public = {k: v for k, v in current.items() if k not in ('answer', 'explanation')} if current else None
            return dict(view, path=path, results=results, question=public, graded=graded,
                        next_level=session.get('level'), revision=state.get('revision', ''))
    # 不在请求模型期间占用练习锁。
    return _explain(results[-1])
