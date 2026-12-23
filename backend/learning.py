"""课程、长期作答记录和跨设备进度。已提交的记录按唯一编号合并。"""
from datetime import date, timedelta
import random
import re
import threading
import uuid

from . import knowledge, store, wrongbook

# 与私教共享同一个写锁。同步包不包含身份信息、凭据、题目正文或积分。
lock = threading.RLock()
FORMAT = 'zhiyuan-progress-1'
UNITS = {
    'linear_algebra': [
        ('矩阵与行列式', 'la_matrix la_det la_inverse la_rank'),
        ('方程组与向量空间', 'la_eq la_vector la_space'),
        ('特征值与二次型', 'la_eigen la_diag la_quad')],
    'calculus': [
        ('极限与微分', 'ca_seq ca_func ca_deriv ca_mvt'),
        ('积分与微分方程', 'ca_int_indef ca_int_def ca_ode'),
        ('级数与多元分析', 'ca_series_num ca_series_pow ca_multi ca_multi_int')],
    'c_lang': [
        ('程序的基本结构', 'c_data c_flow c_func'),
        ('数组、指针与结构体', 'c_array c_pointer c_struct'),
        ('内存、文件与工程组织', 'c_mem c_file c_prep')],
    'chemistry': [
        ('物质结构', 'chem_periodic chem_bond'),
        ('反应与溶液', 'chem_equilibrium chem_ph chem_redox chem_electro'),
        ('有机化学与实验', 'chem_organic chem_lab')],
    'biology': [
        ('细胞与能量', 'bio_cell bio_membrane bio_enzyme bio_photo bio_resp'),
        ('遗传规律', 'bio_genetics bio_mendel'),
        ('稳态与环境', 'bio_homeostasis bio_eco')]
}
SUBJECT = {k: s for s, units in UNITS.items() for _, group in units for k in group.split()}


def _read(sid):
    return store._read_json(store._path(sid, 'learning.json'), {}, strict=True)


def _save(sid, events):
    store._write_json(store._path(sid, 'learning.json'),
                      {'events': events, 'revision': uuid.uuid4().hex})


def _recent(coach_state):
    # 兼容 1.5 仍保留的私教轮次。未交卷的题目不进入统计或同步包。
    records = {}
    for entry in coach_state.get('subjects', {}).values():
        session = entry.get('session') or {}
        for q in session.get('results', []):
            if q['kid'] in SUBJECT:
                records[q['id']] = [session['day'], q['kid'], 'coach', q['correct']]
    return records


def archive_sessions(sid, coach_state):
    """在私教换日覆盖前保存旧答案，包括未完成整轮的作答。"""
    with lock:
        events = dict(_read(sid).get('events', {}))
        missing = {k: v for k, v in _recent(coach_state).items() if k not in events}
        if missing:
            _save(sid, {**events, **missing})


def recent_gaps(sid, subject):
    """用近 30 天的答错记录补充新设备上还没有掌握度的考点。"""
    since = (date.today() - timedelta(days=29)).isoformat()
    latest = {}
    for day, kid, _, ok in _read(sid).get('events', {}).values():
        if day >= since and SUBJECT.get(kid) == subject:
            latest[kid] = max(latest.get(kid, ('', False)), (day, ok))
    return {kid for kid, (_, ok) in latest.items() if not ok}


def _validate(packet):
    if not isinstance(packet, dict) or packet.get('format') != FORMAT:
        raise ValueError('请选择知源学伴的学习进度文件')
    rows = packet.get('events')
    if not isinstance(rows, dict) or len(rows) > 50000:
        raise ValueError('进度格式有误或超过 5 万条')
    for key, row in rows.items():
        if not isinstance(key, str) or not re.fullmatch('[0-9a-f]{32}', key) or not isinstance(row, list) or len(row) != 4:
            raise ValueError('记录编号或内容有误')
        day, kid, mode, ok = row
        if (not isinstance(kid, str) or kid not in SUBJECT or mode not in ('lesson', 'coach')
                or type(ok) is not bool or not isinstance(day, str)):
            raise ValueError('记录中存在未知考点或无效成绩')
        try:
            when = date.fromisoformat(day)
            if when.isoformat() != day or when > date.today() + timedelta(days=1):
                raise ValueError
        except ValueError:
            raise ValueError('进度文件中有无效日期')
    return rows


def _course(events, subject, levels, kid=None):
    if not isinstance(subject, str) or subject not in UNITS:
        raise ValueError('请选择课程')
    lessons = [k for _, group in UNITS[subject] for k in group.split()]
    if kid and kid not in lessons:
        raise ValueError('请选择本课程的课时')
    passed = {k for _, k, mode, ok in events.values() if mode == 'lesson' and ok}
    kps = knowledge.get_subject(subject)['kps']
    units = []
    for title, group in UNITS[subject]:
        items = [dict(kid=k, name=kps[k]['name'], done=k in passed,
                      mastery=(levels.get(k) or {}).get('score')) for k in group.split()]
        units.append(dict(title=title, items=items))
    todo = [k for k in lessons if k not in passed]
    recommended = todo[0] if todo else None
    kid = kid or recommended or lessons[0]
    kp = kps[kid]
    idx = lessons.index(kid)
    attempts = sum(k == kid and mode == 'lesson' for _, k, mode, _ in events.values())
    lesson = dict(kid=kid, name=kp['name'], done=kid in passed, number=idx+1, attempts=attempts,
                  description=kp['description'], points=kp['key_points'], examples=kp['samples'],
                  mistakes=kp.get('common_errors', []), prereqs=[{'id': k, 'name': kps[k]['name']}
                  for k in kp['prereqs'] if k not in passed],
                  next=next((k for k in lessons[idx+1:]+lessons[:idx] if k not in passed), None))
    if kid not in passed:
        stem, options, _, _ = _quiz(kid, attempts)
        lesson.update(stem=stem, options=options)
    return dict(subject=subject, units=units, lesson=lesson, total=len(lessons),
                completed=len(lessons)-len(todo), recommended=recommended)


def _quiz(kid, attempts):
    from .coach import questions
    stem, answer, *rest = questions()[kid][attempts % 2]
    options = [answer, *rest[:-1]]
    random.Random(kid + str(attempts)).shuffle(options)
    return stem, options, answer, rest[-1]


def _submit(sid, events, data, levels):
    kid, subject = data.get('kid'), data.get('subject')
    if not isinstance(kid, str) or kid not in SUBJECT or SUBJECT[kid] != subject:
        raise ValueError('无效课时')
    lesson = _course(events, subject, levels, kid)['lesson']
    attempt = data.get('attempts')
    if lesson['done'] or type(attempt) is not int or attempt != lesson['attempts']:
        raise ValueError('其他页面已更新本课进度，请刷新')
    stem, options, answer, note = _quiz(kid, attempt)
    choice = data.get('choice')
    if type(choice) is not int or not 0 <= choice < len(options):
        raise ValueError('请选择有效答案')
    ok = options[choice] == answer
    events[uuid.uuid4().hex] = [date.today().isoformat(), kid, 'lesson', ok]
    _save(sid, events)
    store.observe_answer(sid, kid, subject, ok)
    if not ok:
        kind = 'math' if subject in ('linear_algebra', 'calculus') else 'course'
        wrongbook.add(sid, kind, lesson['name'], stem, your=options[choice], answer=answer,
                      note=note, subject=subject, kp_id=kid, ref='lesson')
    else:
        store.log_event(sid, 'lesson', {'subject': subject, 'summary': '完成「%s」' % lesson['name']})
    return dict(correct=ok, answer=answer, note=note, next=lesson['next'])


def _metrics(sid, events, levels, span, subject):
    if span not in ('7', '30', '90') or (subject and subject not in UNITS):
        raise ValueError('统计范围无效')
    today = date.today()
    span = int(span)
    days = {(today-timedelta(days=i)).isoformat(): [0, 0] for i in reversed(range(span))}
    scores = {}
    completed = set()
    for day, kid, mode, ok in events.values():
        if mode == 'lesson' and ok:
            completed.add(kid)
        if day not in days or (subject and SUBJECT[kid] != subject):
            continue
        days[day][0] += 1
        days[day][1] += int(ok)
        count = scores.setdefault(kid, [0, 0])
        count[0] += 1
        count[1] += int(ok)
    wrong = {it.get('kp_id') for it in wrongbook._load(sid)['items']
             if not it.get('resolved') and not it.get('review_graduated')}
    courses, topics = [], []
    for sub in UNITS:
        ids = [k for k, s in SUBJECT.items() if s == sub]
        left = [k for k in ids if k not in completed]
        courses.append(dict(subject=sub, done=len(ids)-len(left), total=len(ids),
                            next=left[0] if left else None))
        if subject and sub != subject:
            continue
        for k in ids:
            n, right = scores.get(k, (0, 0))
            mastery = (levels.get(k) or {}).get('score')
            if n or mastery is not None or k in wrong:
                topics.append(dict(kid=k, subject=sub, name=knowledge.get_kp(sub, k)['name'],
                                   mastery=mastery, total=n, right=right, wrong=k in wrong))
    topics.sort(key=lambda x: (not x['wrong'], -(x['total']-x['right']),
                               x['mastery'] if x['mastery'] is not None else 101))
    return dict(days=[dict(day=d, total=n, right=r) for d, (n, r) in days.items()],
                courses=courses, topics=topics)


def request(sid, data, post=False):
    if not sid or not store.get_profile(sid) or not isinstance(data, dict):
        raise ValueError('请先选择学习档案')
    action = data.get('action', 'overview')
    if action in ('preview', 'merge', 'submit') and not post:
        raise ValueError('请求方式错误')
    with lock:
        journal = _read(sid)
        coach_state = store._read_json(store._path(sid, 'coach.json'), {}, strict=True)
        revision = journal.get('revision', '') + '.' + coach_state.get('revision', '')
        if action == 'version':
            return {'revision': revision}
        events = {**journal.get('events', {}), **_recent(coach_state)}
        if action == 'export':
            return {'format': FORMAT, 'events': events}
        if action in ('preview', 'merge'):
            incoming = _validate(data.get('packet'))
            if any(events[k] != incoming[k] for k in incoming.keys() & events.keys()):
                raise ValueError('同一条记录的内容有冲突，未写入任何数据')
            added = len(incoming.keys() - events.keys())
            if added and action == 'merge':
                _save(sid, {**events, **incoming})
            return {'new': added, 'duplicates': len(incoming)-added}
        levels = store.mastery_levels(sid)
        if action == 'submit':
            result = _submit(sid, events, data, levels)
            result['revision'] = _read(sid)['revision'] + '.' + coach_state.get('revision', '')
            return result
        if action == 'course':
            view = _course(events, data.get('subject'), levels, data.get('kid'))
        elif action == 'overview':
            view = _metrics(sid, events, levels, data.get('span', '30'), data.get('subject'))
        else:
            raise ValueError('未知学习操作')
        return dict(view, revision=revision)
