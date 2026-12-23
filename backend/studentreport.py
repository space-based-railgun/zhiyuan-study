# -*- coding: utf-8 -*-
"""管理端学生学习报告（正式学情分析版）：聚合掌握度分层 / 计划与证据闭环 / 错题复习 / 学习行为，
生成 Markdown 报告。AI 可用则生成正式学情评语（教育测量口径），规则兜底。只读聚合，不修改学生数据。"""
import datetime
import time

from . import admin, biweekly, knowledge, llm, plan, store, weekly, wrongbook

# 掌握度分层口径（与前端 levelBadge 一致的分档语义）
BANDS = (('掌握', 85), ('良好', 60), ('一般', 40), ('待加强', 0))


def band_of(score):
    for name, lo in BANDS:
        if score >= lo:
            return name
    return '待加强'


def _mastery_block(sid):
    prof = store.get_profile(sid) or {}
    m = prof.get('mastery') or {}
    hist = prof.get('mastery_hist') or {}
    scores = [v.get('score', 50) for v in m.values() if isinstance(v, dict)]
    avg = round(sum(scores) / len(scores)) if scores else None
    covered = len(scores)
    bands = {name: 0 for name, _ in BANDS}
    for s in scores:
        bands[band_of(s)] += 1
    # 趋势序列（按天平均）
    by_day = {}
    for kid, pts in hist.items():
        for p in pts or []:
            try:
                d = datetime.date.fromtimestamp(p.get('t', 0)).isoformat()
            except (OSError, OverflowError, ValueError):
                continue
            by_day.setdefault(d, []).append(p.get('s', 0))
    trend = [{'date': d, 'avg': round(sum(v) / max(1, len(v)))} for d, v in sorted(by_day.items())]
    delta = (trend[-1]['avg'] - trend[0]['avg']) if len(trend) >= 2 else None
    weak = sorted(
        ({'kp': (knowledge.get_kp(v.get('subject', ''), k) or {}).get('name', k), 'score': v.get('score', 50)}
         for k, v in m.items() if isinstance(v, dict) and (v.get('score', 50) < 60)),
        key=lambda x: x['score'])[:5]
    # 最近一次证据验收距今天数
    plan_data = store._read_json(store._path(sid, 'plan.json'), None) or {}
    last_ev = 0
    for d in plan_data.get('days') or []:
        ev = d.get('evidence') or {}
        done_ts = d.get('done_ts') or 0
        if ev.get('minutes') and done_ts > last_ev:
            last_ev = done_ts
    days_since_ev = int((now() - last_ev) / 86400) if last_ev else None
    return avg, covered, delta, trend, weak, bands, days_since_ev, plan_data


def now():
    return time.time()


def _pace_note(sid):
    """计划节奏：考试日期倒排剩余裕度（无考试日期返回空）。"""
    plan_data = store._read_json(store._path(sid, 'plan.json'), None) or {}
    exam = plan_data.get('exam_date')
    if not exam:
        return ''
    try:
        remain = (datetime.date.fromisoformat(str(exam)[:10]) - datetime.date.today()).days
    except ValueError:
        return ''
    left_days = sum(1 for d in plan_data.get('days') or [] if not d.get('status'))
    if remain < 0:
        return '考试日期已过（%s），计划未清零' % exam
    return '距考试 %d 天，计划剩余 %d 天课程，%s' % (remain, left_days, '节奏正常' if remain >= left_days else '节奏偏紧（建议提高每日投入或裁剪考点）')


def build(sid, days=14):
    now_ts = time.time()
    since = now_ts - days * 86400

    name = sid
    row = next((u for u in admin.users(limit=500) if u.get('sid') == sid), None)
    if row:
        name = row.get('name') or sid

    w = weekly.metrics(sid)
    b = biweekly.metrics(sid)
    avg, covered, delta, trend, weak, bands, days_since_ev, plan_data = _mastery_block(sid)
    wb = wrongbook.grouped(sid)
    pace = _pace_note(sid)
    st_row = row or {}

    # 分层行
    band_line = '、'.join('%s %d 个（%d%%）' % (nm, bands[nm], round(bands[nm] * 100 / covered)) for nm, _ in BANDS) if covered else ''
    # 投入产出匹配度：证据完成率 × 掌握度趋势 的定性判断（仅陈述数据关联，不做因果断言）
    match_note = ''
    if delta is not None and b['evidenceMinutes']:
        if delta >= 0 and b['dispatchRate'] >= 80:
            match_note = '投入与掌握度变化方向一致，学习有效性初见信号'
        elif delta < 0:
            match_note = '有投入但掌握度下行，建议检查练习质量（是否以变式自测检验而非仅观看）'

    lines = []
    lines.append('# 学生学情分析报告 · %s' % name)
    lines.append('')
    lines.append('> 报告周期：近 %d 天（%s 至 %s）· 生成时间：%s · 数据口径：本机脱敏聚合，证据数据来自今日镜只读回环' % (
        days, datetime.date.fromtimestamp(now_ts - days * 86400).isoformat(),
        datetime.date.fromtimestamp(now_ts).isoformat(), datetime.date.fromtimestamp(now_ts).isoformat()))
    lines.append('')

    # 一、关键指标
    lines.append('## 一、关键指标')
    lines.append('')
    lines.append('| 指标 | 数值 | 说明 |')
    lines.append('|---|---|---|')
    lines.append('| 覆盖考点 | %d 个 | 有作答/测评记录的考点' % covered)
    lines.append('| 平均掌握度 | %s | 0-100，BKT 贝叶斯追踪口径' % (avg if avg is not None else '—'))
    lines.append('| 掌握度 14 日趋势 | %s | %s' % (
        ('%+d 分' % delta) if delta is not None else '—',
        '基于 %d 个快照日' % len(trend) if trend else '暂无作答快照'))
    lines.append('| 计划证据完成率 | %d%% | %d 天中 %d 天由证据验收完成' % (b['dispatchRate'], b['planDone'], b['evidenceDays']))
    lines.append('| 场外证据投入 | %d 分钟 | 日均 %d 分钟，不计入积分' % (b['evidenceMinutes'], b['evidenceAvg']))
    lines.append('| 错题存量 | %d 条 | 其中到期 %d 条待复习' % (wb.get('total', 0), wb.get('due_n', 0)))
    lines.append('| 连续达标 | %d 天 | 每日积分目标口径' % w.get('streak', 0))
    lines.append('')

    # 二、掌握度分层分析
    lines.append('## 二、掌握度分层分析')
    if covered:
        lines.append('- 分层分布：%s' % band_line)
        lines.append('- 分档口径：掌握 ≥85 · 良好 60–84 · 一般 40–59 · 待加强 <40')
        if weak:
            lines.append('- 待加强考点（升序）：%s' % '、'.join('%s（%d）' % (x['kp'], x['score']) for x in weak))
        if trend:
            lines.append('- 趋势序列：%s' % ' → '.join('%s：%d' % (p['date'][5:], p['avg']) for p in trend))
        if match_note:
            lines.append('- 投入产出观察：%s。' % match_note)
    else:
        lines.append('- 暂无作答记录：完成一次诊断卷或词汇测验后，本节将给出分层分布与趋势。')
    lines.append('')

    # 三、计划执行与证据验收
    lines.append('## 三、计划执行与证据验收')
    lines.append('- 闭环数据：计划完成 %d 天（证据验收 %d 天 / 手动打卡 %d 天），进行中 %d 天' % (
        b['planDone'], b['evidenceDays'], b['manualDays'], b['openDays']))
    lines.append('- 场外证据投入：合计 %d 分钟（验收日均 %d 分钟）' % (b['evidenceMinutes'], b['evidenceAvg']))
    lines.append('- 今日镜下发通道：%s' % ('正常，最近下发 %s' % b['bridgeDate'] if b['bridgeOk'] else '未连接'))
    if days_since_ev is not None:
        lines.append('- 距最近一次证据验收：%d 天' % days_since_ev)
    if pace:
        lines.append('- 节奏评估：%s' % pace)
    lines.append('')

    # 四、错题与复习管理
    lines.append('## 四、错题与复习管理')
    lines.append('- 错题存量 %d 条，其中到期 %d 条；近 %d 天新增 %d 条、解决 %d 条' % (
        wb.get('total', 0), wb.get('due_n', 0), days, w['wrongNew'], w['wrongResolved']))
    if wb.get('due_n', 0) > 0:
        lines.append('- 到期错题建议通过「每日复习卷」当期清零，避免遗忘曲线重置')
    lines.append('')

    # 五、学习行为
    lines.append('## 五、学习行为')
    lines.append('- 问答 %d 次 · 批改 %d 次 · 词汇测验 %d 次 · 诊断卷 %d 份 · 讲义 %d 份' % (
        st_row.get('qa', 0), st_row.get('graded', 0), st_row.get('quiz', 0),
        st_row.get('papers', 0), st_row.get('notes', 0)))
    lines.append('- 本期积分 %d 分；连续达标 %d 天' % (w.get('biweekPts', 0) or w.get('weekPts', 0), w.get('streak', 0)))
    lines.append('')

    # 六、综合评定与建议（AI 或规则）
    facts = ('学生 %s，近 %d 天：覆盖考点 %d 个，平均掌握度 %s；分层分布 掌握 %d/良好 %d/一般 %d/待加强 %d；'
             '计划证据完成率 %d%%，场外证据 %d 分钟；错题存量 %d 条（到期 %d 条），本期新增 %d 条、解决 %d 条；'
             '连续达标 %d 天；掌握度 14 日趋势 %s；计划节奏：%s') % (
        name, days, covered, avg if avg is not None else '无数据',
        bands['掌握'], bands['良好'], bands['一般'], bands['待加强'],
        b['dispatchRate'], b['evidenceMinutes'], wb.get('total', 0), wb.get('due_n', 0),
        w['wrongNew'], w['wrongResolved'], w.get('streak', 0),
        ('%+d 分' % delta) if delta is not None else '无作答快照',
        pace or '未设置考试日期')
    if llm.available():
        try:
            out = llm.chat([
                {'role': 'system', 'content':
                    '你是一名教学督导/学情分析师。请基于以下量化数据撰写正式学情分析评语（面向教师与家长）：\n'
                    '1) 所有判断必须引用上述数据，量化表述；\n'
                    '2) 明确区分「事实」与「推断」，推断须注明依据；\n'
                    '3) 使用教育测量术语（掌握度、完成率、投入强度、遗忘曲线）；\n'
                    '4) 结构：总体评定 → 优势（≤2 条）→ 风险与不足（≤2 条）→ 教学调整建议（每条注明依据与可验证的预期结果）；\n'
                    '5) 语言规范正式，不使用口语与表情符号，全文 180–280 字。'},
                {'role': 'user', 'content': facts},
            ], temperature=0.4, max_tokens=700)
            if out and out.strip():
                lines += ['## 六、综合评定与教学建议（AI 学情分析）', out.strip()]
        except llm.LLMError:
            pass
    if not any(l.startswith('## 六') for l in lines):
        rating = '投入与掌握基本匹配' if (delta is None or delta >= 0) else '掌握度呈下行趋势，需干预'
        lines += ['## 六、综合评定与教学建议（规则版）',
                  '- 综合评定：%s（证据完成率 %d%%，覆盖考点 %d 个）。' % (rating, b['dispatchRate'], covered),
                  '- 建议 1（依据：证据完成率与掌握度趋势）：保持每日通过诊断卷/测验产生作答快照，使趋势可评估。',
                  '- 建议 2（依据：到期错题 %d 条）：当期通过「每日复习卷」清零到期错题，防止遗忘曲线重置。' % wb.get('due_n', 0),
                  '- 建议 3（依据：计划节奏）：按计划天配合今日镜专注块执行，保持连续达标。']

    metrics = {'name': name, 'days': days, 'avg': avg, 'covered': covered, 'delta': delta,
               'trend': trend, 'weak': weak, 'bands': bands,
               'planDone': b['planDone'], 'evidenceDays': b['evidenceDays'], 'manualDays': b['manualDays'],
               'dispatchRate': b['dispatchRate'], 'evidenceMinutes': b['evidenceMinutes'],
               'wrongTotal': wb.get('total', 0), 'wrongDue': wb.get('due_n', 0),
               'wrongNew': w['wrongNew'], 'wrongResolved': w['wrongResolved'],
               'streak': w.get('streak', 0), 'pace': pace,
               'row': {k: st_row.get(k) for k in ('qa', 'graded', 'quiz', 'papers', 'notes') if k in st_row}}
    return {'report': '\n'.join(lines), 'metrics': metrics, 'offline': not llm.available()}
