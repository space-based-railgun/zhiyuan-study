# -*- coding: utf-8 -*-
"""AI 学习双周报：14 天口径，重点看「计划 → 下发 → 证据验收」闭环的健康度与场外投入趋势。

与周报（weekly.py，7 天站内行为流水）的分工：双周报回答「计划执行得怎么样、
今日镜联动是否健康、场外投入有没有真的转化为完成」，供每两周复盘一次。
证据完成不进入积分账本，这里只做展示口径。
"""
import datetime
import time

from . import llm, points, store, taskbridge, wrongbook


def metrics(sid):
    """近 14 天指标（纯统计，不调 AI）。"""
    now = time.time()
    since = now - 14 * 86400
    evs = [e for e in store.get_history(sid, limit=1500) if e.get('ts', 0) >= since]
    ev_by_type = {}
    for e in evs:
        ev_by_type[e.get('type', '?')] = ev_by_type.get(e.get('type', '?'), 0) + 1

    p = points.load(sid)
    earns = [e for e in p.get('earn', []) if e.get('t', 0) >= since]
    st = points.stats(p)
    w = wrongbook._load(sid)
    wrong_new = sum(1 for x in w['items'] if x.get('ts', 0) >= since)
    wrong_done = sum(1 for x in w['items'] if x.get('resolved') and x.get('last', 0) >= since)

    # 计划闭环（L1）：证据验收完成 vs 手动完成 vs 进行中
    plan_data = store._read_json(store._path(sid, 'plan.json'), None) or {}
    days = plan_data.get('days') or []
    subject = plan_data.get('subject', '')
    total_days = evidence_days = manual_days = open_days = 0
    per_day = []
    for d in days:
        if not d.get('status'):
            open_days += 1
            continue
        done_ts = d.get('done_ts') or 0
        if done_ts < since:
            continue
        total_days += 1
        ev = d.get('evidence') or {}
        if ev:
            evidence_days += 1
            try:
                date = datetime.date.fromtimestamp(done_ts).isoformat()
            except (OverflowError, OSError, ValueError):
                date = ''
            per_day.append({'day': int(d.get('day') or 0),
                            'minutes': max(0, int(ev.get('minutes') or 0)),
                            'date': date})
        else:
            manual_days += 1
    per_day.sort(key=lambda x: x['date'])
    evidence_minutes = sum(x['minutes'] for x in per_day)
    dispatch_rate = int(round(evidence_days / float(total_days) * 100)) if total_days else 0
    kp_ids = []
    for d in days:
        kp_ids.extend(d.get('kp_ids') or [])
    covered_kps = len(set(str(k) for k in kp_ids if k))
    tb = taskbridge.status(sid)

    return {'days': 14, 'subject': subject, 'planDone': total_days,
            'evidenceDays': evidence_days, 'manualDays': manual_days, 'openDays': open_days,
            'dispatchRate': dispatch_rate, 'evidenceMinutes': evidence_minutes,
            'evidenceAvg': int(round(evidence_minutes / float(evidence_days))) if evidence_days else 0,
            'perDay': per_day, 'coveredKps': covered_kps,
            'bridgeOk': bool(tb.get('last_ok')), 'bridgeDate': tb.get('last_date', ''),
            'lastComplete': tb.get('last_complete') or {},
            'events': ev_by_type, 'biweekPts': sum(e.get('pts', 0) for e in earns if e.get('t', 0) >= since),
            'wrongNew': wrong_new, 'wrongResolved': wrong_done}


def build(sid):
    """生成双周报：AI 可用时调用大模型，否则规则文案。返回 {report, metrics, offline}。"""
    m = metrics(sid)
    facts = ('近14天计划闭环：完成 %d 天（证据验收 %d / 手动 %d），进行中 %d 天，证据完成率 %d%%；'
             '场外证据 %d 分钟（日均 %d，不计积分）；覆盖考点 %d 个，科目 %s；'
             '今日镜下发最近 %s；站内积分 %d 分，错题新增 %d / 解决 %d；'
             '行为：%s') % (
        m['planDone'], m['evidenceDays'], m['manualDays'], m['openDays'], m['dispatchRate'],
        m['evidenceMinutes'], m['evidenceAvg'], m['coveredKps'], m['subject'] or '未设置',
        ('正常（%s）' % m['bridgeDate']) if m['bridgeOk'] else '异常/未连接',
        m['biweekPts'], m['wrongNew'], m['wrongResolved'],
        '，'.join('%s×%d' % (k, v) for k, v in sorted(m['events'].items(), key=lambda x: -x[1])[:6]) or '无记录')

    if llm.available():
        try:
            out = llm.chat([
                {'role': 'system', 'content': '你是学习督导顾问。请根据学生近 14 天「计划 → 下发 → 证据验收」数据撰写一份双周复盘：'
                                              '结构为 ①闭环健康度（证据完成率是否达标 80%）②场外投入质量 ③两条可执行调整建议；'
                                              '语气客观、不空泛，全文不超过 220 字。'},
                {'role': 'user', 'content': facts},
            ], temperature=0.6, max_tokens=800)
            if out and out.strip():
                return {'report': out.strip(), 'metrics': m, 'offline': False}
        except llm.LLMError:
            pass

    lines = ['【计划闭环】',
             '· 14 天完成 %d 天：证据验收 %d 天（完成率 %d%%）、手动打卡 %d 天；进行中 %d 天'
             % (m['planDone'], m['evidenceDays'], m['dispatchRate'], m['manualDays'], m['openDays']),
             '· 覆盖考点 %d 个（科目：%s）' % (m['coveredKps'], m['subject'] or '未设置'),
             '', '【场外投入】',
             '· 今日镜证据共 %d 分钟（验收日均 %d 分钟，不计积分）' % (m['evidenceMinutes'], m['evidenceAvg']),
             '· 今日镜下发最近 %s；最近一次证据验收：%s'
             % ('正常（%s）' % m['bridgeDate'] if m['bridgeOk'] else '异常/未连接',
                ('D%s · %d 分钟' % (m['lastComplete'].get('day'), m['lastComplete'].get('minutes', 0)))
                if m['lastComplete'] else '暂无'),
             '', '【下阶段建议】',
             '1. 证据完成率低于 80%% 时，把计划天的考点拆细，配合今日镜的专注块逐块完成。',
             '2. 保持今日镜采集与学习联动常开，桌宠气泡到点会提醒你进入专注块。',
             '3. 证据分钟只是投入口径，用诊断卷检验掌握度才是终点。']
    return {'report': '\n'.join(lines), 'metrics': m, 'offline': True}
