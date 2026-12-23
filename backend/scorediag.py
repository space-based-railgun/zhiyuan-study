# -*- coding: utf-8 -*-
"""成绩单诊断：上传/粘贴班级或年级成绩表（CSV/TSV/空格分隔的宽表），输出：
各科总体统计 / 分数段分布 / 班级对比 / 总分排名 / 偏科分析 / 临界生与潜力生 / 个人诊断建议。
纯规则计算可复现；「科目-小题/知识点」列会作为独立统计项呈现（得分率最低的即薄弱点）。
原始成绩表不落盘；姓名可选脱敏（学生A/B/…）。"""
import re

FULL_PAT = re.compile(r'[（(](\d+(?:\.\d+)?)[）)]')  # 表头「数学(120)」→ 满分 120
SKIP_NAME = ('平均', '合计', '汇总')
MISS_MARKS = ('缺', '缺考', '—', '-', '旷')


def _rows(text):
    out = []
    for line in text.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        line = line.strip()
        if not line:
            continue
        if '\t' in line:
            cells = line.split('\t')
        elif ',' in line:
            cells = [c.strip() for c in line.split(',')]
        else:
            cells = line.split()
        out.append([c.strip() for c in cells])
    return out


def _num(s):
    if s is None:
        return None
    m = re.match(r'^(\d+(?:\.\d+)?)', str(s).strip())
    return float(m.group(1)) if m else None


def _col_index(header, keys):
    for i, h in enumerate(header):
        if any(k in h for k in keys):
            return i
    return None


def parse(text, default_full=100.0):
    """解析宽表 → (subjects, students)。

    subjects: {列名: 满分}（表头「数学(120)」可带满分，否则用 default_full）
    students: [{'sid','name','cls','scores': {列名: 分或 None(缺考)}}]
    """
    rows = _rows(text)
    if len(rows) < 2:
        raise ValueError('数据至少需要表头 + 一行学生数据')
    header, body = rows[0], rows[1:]
    i_id = _col_index(header, ['学号', '考号'])
    i_name = _col_index(header, ['姓名'])
    if i_name is None:
        raise ValueError('表头缺少「姓名」列（示例：学号 姓名 班级 语文 数学 英语）')
    i_cls = _col_index(header, ['班级'])
    i_gender = _col_index(header, ['性别'])
    i_rank = _col_index(header, ['排名', '名次'])

    skip_idx = {i for i in (i_id, i_name, i_cls, i_gender, i_rank) if i is not None}
    # 分数列：数据行「数字或缺考标记」占比 ≥ 50% 的非元数据列
    score_cols = []
    for i, h in enumerate(header):
        if i in skip_idx or not h:
            continue
        if not body:
            break
        ok = sum(1 for r in body if i < len(r) and (r[i] in MISS_MARKS or _num(r[i]) is not None))
        if ok / len(body) >= 0.5:
            m = FULL_PAT.search(h)
            score_cols.append((i, h.strip(), float(m.group(1)) if m else None))
    if not score_cols:
        raise ValueError('未识别到分数列：请确认表头含科目列且数据为数字（示例：学号 姓名 班级 语文 数学 英语）')

    subjects = {}
    for _, h, full in score_cols:
        subjects[h] = full if full else (subjects.get(h) or default_full)
    # 同名列（如拆多班表）取首个满分即可

    students = []
    for r in body:
        get = lambda i: (r[i] if i is not None and i < len(r) else '')
        name = get(i_name)
        if not name or any(k in name for k in SKIP_NAME):
            continue
        scores = {}
        for i, h, _full in score_cols:
            v = get(i)
            scores[h] = None if v in MISS_MARKS else _num(v)
        students.append({
            'sid': get(i_id), 'name': name,
            'cls': get(i_cls) or '未分班',
            'scores': scores,
        })
    return subjects, students


def _stat(vals, full, pass_pct, exc_pct):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    n = len(vals)
    bands = {}
    for v in vals:
        pct = v / full * 100
        band = '≥90%' if pct >= 90 else '80–89%' if pct >= 80 else '70–79%' if pct >= 70 else '60–69%' if pct >= 60 else '<60%'
        bands[band] = bands.get(band, 0) + 1
    return {'n': n, 'mean': round(sum(vals) / n, 1), 'max': max(vals), 'min': min(vals),
            'pass_rate': round(sum(1 for v in vals if v >= full * pass_pct / 100.0) * 100 / n),
            'exc_rate': round(sum(1 for v in vals if v >= full * exc_pct / 100.0) * 100 / n),
            'full': full,
            'bands': {b: bands.get(b, 0) for b in ('≥90%', '80–89%', '70–79%', '60–69%', '<60%')}}


def diagnose(text, exam_name='', full_score=100.0, pass_pct=60.0, exc_pct=85.0, focus='', mask=True):
    subjects, students = parse(text, default_full=full_score)
    if not students:
        raise ValueError('没有解析到学生行（姓名列不能全为空）')
    for h in subjects:
        if not subjects[h]:
            subjects[h] = full_score

    classes = {}
    for s in students:
        classes.setdefault(s['cls'], []).append(s)

    # 总分（缺考按 0 计入并标记）与排名
    for s in students:
        s['total'] = round(sum(s['scores'][h] or 0 for h in subjects), 1)
        s['missing'] = [h for h in subjects if s['scores'].get(h) is None]
        s['total_full'] = round(sum(subjects.values()), 1)
    overall = sorted(students, key=lambda s: -s['total'])
    for i, s in enumerate(overall, 1):
        s['rank_overall'] = i
    for group in classes.values():
        for i, s in enumerate(sorted(group, key=lambda x: -x['total']), 1):
            s['rank_class'] = i

    subj_stats = {h: _stat([s['scores'].get(h) for s in students], subjects[h], pass_pct, exc_pct)
                  for h in subjects}
    class_compare = {cls: {h: (lambda vs: round(sum(vs) / len(vs), 1) if vs else None)(
        [x['scores'].get(h) for x in group if x['scores'].get(h) is not None]) for h in subjects}
        for cls, group in classes.items()}

    # 偏科：个人各科得分率 vs 自身平均得分率，|Δ| ≥ 0.12
    for s in students:
        ratios = {h: s['scores'][h] / subjects[h] for h in subjects if s['scores'].get(h) is not None}
        if len(ratios) < 2:
            s['strong'], s['weak_subj'] = [], []
            continue
        avg_ratio = sum(ratios.values()) / len(ratios)
        s['strong'] = [h for h, r in ratios.items() if r - avg_ratio >= 0.12]
        s['weak_subj'] = [h for h, r in ratios.items() if avg_ratio - r >= 0.12]

    critical, potential = [], []
    for s in students:
        near = [h for h in subjects if s['scores'].get(h) is not None
                and 0 < subjects[h] * pass_pct / 100.0 - s['scores'][h] <= 5]
        if near:
            critical.append((s, near))
        cls_n = len(classes.get(s['cls'], [])) or 1
        if s['rank_class'] <= max(1, round(cls_n * 0.3)) and s.get('weak_subj'):
            potential.append((s, s['weak_subj']))

    # 脱敏：姓名 → 学生A/B/…
    if mask:
        letters = 'ABCDEFGHIJKLMNOPQRST'
        order = {s['name']: '学生' + letters[i % len(letters)] + (str(i // len(letters) + 1) if i >= len(letters) else '')
                 for i, s in enumerate(students)}
        for s in students:
            s['name_masked'] = order[s['name']]

    def nm(s):
        return s['name_masked'] if mask else s['name']

    L = []
    L.append('# 成绩诊断报告 · %s' % (exam_name or '未命名考试'))
    L.append('')
    L.append('> 样本 %d 人 / %d 个班级 · 科目口径：%s · 及格线 %d%% · 优秀线 %d%% · 本机计算，原始成绩表不落盘' % (
        len(students), len(classes), '、'.join('%s(满%g)' % (h, subjects[h]) for h in subjects), pass_pct, exc_pct))
    if focus:
        L.append('> 关注点：%s' % focus)
    L.append('')

    L.append('## 一、各科总体统计')
    L.append('')
    L.append('| 科目 | 满分 | 均分 | 最高 | 最低 | 及格率 | 优秀率 | 缺考 |')
    L.append('|---|---|---|---|---|---|---|---|')
    for h in subjects:
        st = subj_stats[h]
        miss = sum(1 for s in students if s['scores'].get(h) is None)
        if st:
            L.append('| %s | %g | %g | %g | %g | %d%% | %d%% | %d |' % (
                h, subjects[h], st['mean'], st['max'], st['min'], st['pass_rate'], st['exc_rate'], miss))
        else:
            L.append('| %s | %g | — | — | — | — | — | %d |' % (h, subjects[h], miss))
    L.append('')

    L.append('## 二、分数段分布（占满分百分比）')
    for h in subjects:
        st = subj_stats[h]
        if st:
            L.append('- **%s**：%s' % (h, '　'.join('%s %d 人' % (b, st['bands'][b]) for b in st['bands'])))
    L.append('')

    if len(classes) > 1:
        L.append('## 三、班级对比（各班均分）')
        L.append('')
        L.append('| 班级 | 人数 | ' + ' | '.join(subjects) + ' | 总分均分 |')
        L.append('|---|---|' + '---|' * (len(subjects) + 1))
        for cls, group in sorted(classes.items()):
            cells = ['%d' % len(group)]
            for h in subjects:
                v = class_compare[cls][h]
                cells.append('%g' % v if v is not None else '—')
            tot = [x['total'] for x in group]
            cells.append('%g' % (sum(tot) / len(tot)))
            L.append('| %s | %s |' % (cls, ' | '.join(cells)))
        L.append('')

    L.append('## 四、总分排名（全体降序，前 20）')
    L.append('')
    head = ['名次'] + (['学号'] if students[0]['sid'] else []) + ['姓名', '班级'] + list(subjects) + ['总分', '班内']
    L.append('| ' + ' | '.join(head) + ' |')
    L.append('|' + '---|' * len(head))
    for s in overall[:20]:
        cells = [str(s['rank_overall'])]
        if s['sid']:
            cells.append(s['sid'])
        cells += [nm(s), s['cls']]
        for h in subjects:
            v = s['scores'].get(h)
            cells.append('缺考' if v is None else '%g' % v)
        cells += ['%g' % s['total'], str(s['rank_class'])]
        L.append('| ' + ' | '.join(cells) + ' |')
    if len(overall) > 20:
        L.append('')
        L.append('（其余 %d 人略；如需完整名单可把表格列粘贴进本页重新生成）' % (len(overall) - 20))
    L.append('')

    L.append('## 五、偏科分析（个人各科得分率 vs 自身均值，|Δ|≥0.12）')
    skew = [s for s in students if s.get('strong') or s.get('weak_subj')]
    if skew:
        for s in skew[:15]:
            bits = []
            if s['strong']:
                bits.append('强：%s' % '、'.join(s['strong']))
            if s['weak_subj']:
                bits.append('弱：%s' % '、'.join(s['weak_subj']))
            L.append('- %s（%s · 总分 %g · 班内 %d）：%s' % (nm(s), s['cls'], s['total'], s['rank_class'], '；'.join(bits)))
    else:
        L.append('- 未发现明显偏科（各科得分率相对均衡）。')
    L.append('')

    L.append('## 六、临界生与潜力生')
    if critical:
        L.append('- **及格临界生**（某科距及格线 ≤5 分且未及格）：')
        for s, near in critical[:15]:
            gap = subjects[near[0]] * pass_pct / 100.0 - s['scores'][near[0]]
            L.append('  - %s（%s）：%s 差 %.1f 分及格——针对性补强可快速见效' % (nm(s), s['cls'], '、'.join(near), gap))
    else:
        L.append('- 无及格临界生。')
    if potential:
        L.append('- **潜力生**（班内排名前 30% 但存在偏弱科目）：')
        for s, weak_subj in potential[:15]:
            L.append('  - %s（%s · 班内 %d）：偏弱 %s——补齐后总分提升空间最大' % (nm(s), s['cls'], s['rank_class'], '、'.join(weak_subj)))
    else:
        L.append('- 无明显「高分偏科」型潜力生。')
    L.append('')

    L.append('## 七、个人诊断与改进建议（重点关注对象）')
    seen, picked = set(), []
    for s, _ in critical + potential:
        if s['name'] not in seen:
            picked.append(s)
            seen.add(s['name'])
    for s in skew:
        if s['name'] not in seen:
            picked.append(s)
            seen.add(s['name'])
    if not picked:
        L.append('- 本批次无需重点关注的个体（整体均衡）。')
    for s in picked[:20]:
        L.append('**%s（%s · 总分 %g · 班内 %d / 年级 %d）**' % (nm(s), s['cls'], s['total'], s['rank_class'], s['rank_overall']))
        if s['missing']:
            L.append('- 缺考：%s（建议补测后再纳入统计）' % '、'.join(s['missing']))
        if s['strong']:
            L.append('- 优势科目：%s（保持并把学习方法迁移到弱科）' % '、'.join(s['strong']))
        weak_line = '、'.join(
            '%s（得分率 %d%%，低于自身均值）' % (h, round(s['scores'][h] / subjects[h] * 100))
            for h in s['weak_subj'] if s['scores'].get(h) is not None)
        if weak_line:
            L.append('- 待改进：%s' % weak_line)
        near = [h for h in subjects if s['scores'].get(h) is not None
                and 0 < subjects[h] * pass_pct / 100.0 - s['scores'][h] <= 5]
        if near:
            L.append('- 速赢项：%s 距及格线 ≤5 分，优先补强' % '、'.join(near))
        L.append('')

    metrics = {'n': len(students), 'classes': len(classes), 'subjects': list(subjects),
               'subj_stats': subj_stats, 'class_compare': class_compare,
               'critical': len(critical), 'potential': len(potential), 'skew': len(skew)}
    return {'report': '\n'.join(L), 'metrics': metrics, 'exam': exam_name, 'masked': mask}
