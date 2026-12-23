"""离线回归：python scripts/test_study_flow.py。只写入隔离的临时目录。"""
import io
import datetime
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend import answers, archive, bank, http_app, llm, paper, store, wrongbook as wb
from backend import coach, knowledge, plan, points
from backend import learning

seed = runpy.run_path(str(ROOT / 'packaging/run_exe.py'))['_seed_assets']


class StudyFlow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name) / 'data'
        seed(str(self.data), str(ROOT))
        self.db = self.data / 'db'
        self.math = self.data / 'bank/math_bank.json'
        for mock in (patch.multiple(store, DATA_DIR=str(self.data), DB_DIR=str(self.db), ZY_DB_URL=''),
                     patch.object(bank, 'BANK_PATH', str(self.math)),
                     patch.object(llm, 'available', return_value=False)):
            mock.start()
            self.addCleanup(mock.stop)
        self.sid, _ = store.create_student('隔离测试')

    def coach_post(self, action, **fields):
        return coach.request(self.sid, dict(action=action, **fields), True)

    def test_curriculum(self):
        seen = set()
        for subject, units in learning.UNITS.items():
            self.assertEqual(len(units), 3)
            for _, group in units:
                for kid in group.split():
                    self.assertNotIn(kid, seen)
                    self.assertTrue(set(knowledge.get_kp(subject, kid)['prereqs']) <= seen)
                    seen.add(kid)
                    lesson = learning.request(self.sid, dict(action='course', subject=subject, kid=kid))['lesson']
                    self.assertNotIn('answer', lesson)
                    self.assertTrue(lesson['examples'])
                    self.assertEqual(len(set(lesson['options'])), 4)
        self.assertEqual(seen, set(coach.questions()))

    def test_course_retry_and_duplicate(self):
        def answer(attempt, correct):
            _, options, expected, _ = learning._quiz('la_matrix', attempt)
            choice = (options.index(expected) + int(not correct)) % 4
            return learning.request(self.sid, dict(action='submit', subject='linear_algebra',
                                    kid='la_matrix', choice=choice, attempts=attempt), True)
        self.assertFalse(answer(0, False)['correct'])
        self.assertEqual(wb._load(self.sid)['items'][0]['kp_id'], 'la_matrix')
        self.assertRaises(ValueError, answer, 0, True)
        def send(_):
            try:
                return answer(1, True)['correct']
            except ValueError:
                return False
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(send, range(4))), 1)
        self.assertEqual(store.mastery_levels(self.sid)['la_matrix']['hits'], 2)
        view = learning.request(self.sid, dict(action='course', subject='linear_algebra'))
        self.assertEqual(view['completed'], 1)
        self.assertEqual(view['lesson']['kid'], 'la_det')
        self.assertEqual(learning.request(self.sid, {})['days'][-1]['total'], 2)

    def test_progress_merge(self):
        other = store.create_student('第二设备')[0]
        packet = {'format': learning.FORMAT, 'events': {
            'a'*32: [datetime.date.today().isoformat(), 'la_matrix','lesson', True],
            'b'*32: [(datetime.date.today()-datetime.timedelta(days=8)).isoformat(),'ca_seq','coach',False]}}
        def merge(action):
            return learning.request(other, dict(action=action, packet=packet), True)
        self.assertEqual(merge('preview')['new'], 2)
        self.assertFalse(learning.request(other, dict(action='export'))['events'])
        self.assertEqual(merge('merge')['new'], 2)
        self.assertEqual(merge('merge')['duplicates'], 2)
        self.assertEqual(learning.recent_gaps(other, 'calculus'), {'ca_seq'})
        self.assertEqual(coach.request(other, {'subject': 'calculus'})['path'][0]['reason'], '近期答错')
        self.assertEqual(learning.request(other, dict(action='export')), packet)
        self.assertEqual(store.mastery_levels(other), {})
        self.assertFalse(points.load(other)['earn'])
        for span, sub, n in [('7','',1),('30','',2),('90','calculus',1)]:
            days = learning.request(other, dict(span=span, subject=sub))['days']
            self.assertEqual(len(days),int(span))
            self.assertEqual(sum(day['total'] for day in days), n)
        packet['events']['c'*32] = ['2025-01-01','la_eq','lesson', True]
        packet['events']['a'*32][-1] = False
        self.assertRaises(ValueError, merge, 'merge')
        packet['events']['a'*32][-1] = 1
        self.assertRaises(ValueError, merge, 'merge')
        self.assertEqual(len(learning.request(other, dict(action='export'))['events']), 2)
        self.assertFalse(learning.request(self.sid, dict(action='export'))['events'])

    def test_progress_storage_failure(self):
        with patch.object(store, '_rdb', return_value=(503, '')):
            self.assertRaises(OSError, store.db_put_json, 'progress', {})
            self.assertRaises(OSError, store.db_get_json, 'progress')
        journal = self.db / self.sid / 'learning.json'
        journal.write_text('{', encoding='utf8')
        with self.assertRaises(ValueError):
            learning.request(self.sid, dict(action='merge', packet=dict(format=learning.FORMAT, events={})), True)
        self.assertEqual(journal.read_text(encoding='utf8'), '{')

    def test_progress_rollover(self):
        yesterday = datetime.date.today()-datetime.timedelta(days=1)
        with patch.object(coach, '_today', return_value=yesterday):
            q = self.coach_post('start')['question']
            self.coach_post('answer', id=q['id'], choice=0)
        packet = learning.request(self.sid, dict(action='export'))
        self.assertEqual(list(packet['events']), [q['id']])
        self.coach_post('start')
        self.assertEqual(learning.request(self.sid, dict(action='export')), packet)
        self.assertEqual(learning.request(self.sid, {})['days'][-2]['total'], 1)

    def test_coach_bank_and_paths(self):
        ids = set()
        for subject in knowledge.subjects():
            view = coach.request(self.sid, dict(subject=subject))
            seen = set()
            for t in view['path']:
                k = t['id']
                self.assertTrue(set(knowledge.get_kp(subject, k)['prereqs']) <= seen)
                self.assertNotIn(k, seen)
                seen.add(k)
                rows = coach.questions()[k]
                self.assertEqual(len(rows), 2)
                self.assertNotEqual(rows[0][0], rows[1][0])
                for row in rows:
                    self.assertEqual(len(row), 6)
                    self.assertEqual(len(set(row[1:5])), 4)
                    self.assertTrue(all(row))
            self.assertEqual(seen, set(knowledge.get_subject(subject)['kps']))
            ids.update(seen)
        self.assertEqual(set(coach.questions()), ids)
        self.assertFalse((self.db / self.sid / 'coach.json').exists())
        store.observe_answer(self.sid, 'la_eq', 'linear_algebra', False)
        order, _ = plan._pick_kps(self.sid, 'linear_algebra', 'review')
        self.assertEqual(order[:3], ['la_matrix', 'la_rank', 'la_eq'])
        self.assertEqual([p['id'] for p in coach.request(self.sid, {})['path']][:3], order[:3])

    def test_coach_exam_and_rollover(self):
        today = datetime.date(2026, 12, 29)
        def day(n):
            return (today + datetime.timedelta(days=n)).isoformat()
        plan.create(self.sid, 'calculus', '', day(6), 45, 'review')
        with patch.object(coach, '_today', return_value=today):
            view = coach.request(self.sid, {})
            self.assertEqual((view['subject'], view['phase'], view['total']), ('calculus','sprint',6))
            for n, phase, count in [(8,'regular',6),(7,'sprint',6),(2,'sprint',4),(0,'today',3),(-1,'past',6)]:
                v = self.coach_post('settings', minutes=50, exam=day(n))
                self.assertEqual((v['phase'], v['total'], v['left']), (phase,count,n))
            self.assertEqual(self.coach_post('reset')['left'], 6)
            q = self.coach_post('start')['question']
            self.assertEqual(self.coach_post('settings', minutes=10, exam='')['total'], 6)
            self.assertEqual(plan.get(self.sid)['exam_date'], day(6))
            self.assertFalse(coach.request(self.sid, dict(subject='biology'))['started'])
            other = store.create_student('另一档案')[0]
            self.assertFalse(coach.request(other, dict(subject='calculus'))['started'])
        with patch.object(coach, '_today', return_value=today+datetime.timedelta(days=1)):
            self.assertRaises(ValueError, self.coach_post, 'answer', id=q['id'], choice=0)
            v = self.coach_post('start')
            self.assertEqual((v['total'], v['done']), (3,0))
            self.assertNotEqual(q['id'], v['question']['id'])

    def test_coach_adaptive_and_concurrent_answers(self):
        self.coach_post('settings', subject='c_lang', minutes=45)
        v = self.coach_post('start')
        self.assertEqual(v, self.coach_post('start'))
        stems = set()
        for i, level in enumerate([0,1,2,1,0,1]):
            q = v['question']
            self.assertEqual(q['level'], level)
            self.assertNotIn('answer', q)
            self.assertNotIn('explanation', q)
            self.assertNotIn(q['stem'], stems)
            stems.add(q['stem'])
            correct = coach.questions()[q['kid']][int(level == 2)][1]
            choice = (q['options'].index(correct) + int(i in (2,3))) % len(q['options'])
            self.assertRaises(ValueError, self.coach_post, 'explain', id=q['id'])
            def submit(_):
                return self.coach_post('answer', id=q['id'], choice=choice)
            with ThreadPoolExecutor(4) as pool:
                answers_ = list(pool.map(submit, range(4)))
            self.assertTrue(all(a == answers_[0] for a in answers_))
            self.assertEqual(answers_[0]['done'], i+1)
            self.assertEqual(coach.request(self.sid, {}), answers_[0])
            if not i:
                self.assertIn('本地', self.coach_post('explain', id=q['id'])['source'])
                with patch.object(llm,'available',return_value=True), patch.object(llm,'chat',return_value='自检') as chat:
                    self.assertEqual(self.coach_post('explain', id=q['id'])['text'], '自检')
                    self.assertNotIn(self.sid, str(chat.call_args))
                with patch.object(llm,'available',return_value=True), patch.object(llm,'chat',side_effect=llm.LLMError('offline')):
                    self.assertIn('本地', self.coach_post('explain', id=q['id'])['source'])
            v = self.coach_post('next', id=q['id'])
            self.assertRaises(ValueError, submit, None)
        self.assertIsNone(v['question'])
        self.assertEqual(v, self.coach_post('start'))
        self.assertEqual(len(store.get_history(self.sid, etype='coach')), 1)
        self.assertEqual(sum(t['hits'] for t in store.mastery_levels(self.sid).values()), 6)
        self.assertEqual(sum(e['pts'] for e in points.load(self.sid)['earn']), 8)
        self.assertEqual([w['kind'] for w in wb._load(self.sid)['items']], ['course','course'])

    def test_coach_invalid_input(self):
        for fields in [dict(minutes=True), dict(minutes=-1), dict(minutes=181), dict(minutes=20,exam='2026-02-29')]:
            self.assertRaises(ValueError, self.coach_post, 'settings', **fields)
        self.assertRaises(ValueError, coach.request, '', {})
        self.assertRaises(ValueError, self.coach_post, 'start', subject='unknown')
        q = self.coach_post('start')['question']
        self.assertRaises(ValueError, self.coach_post, 'next', id=q['id'])
        for choice in (-1, True, '1', None, len(q['options'])):
            self.assertRaises(ValueError, self.coach_post, 'answer', id=q['id'], choice=choice)
        self.assertEqual(store.mastery_levels(self.sid), {})

    def test_desktop_restart_and_upgrade(self):
        qid = bank.add(dict(subject='calculus', type='fill', stem='请计算 3+4', answer='7'))
        bank.update('MQ-0103', {'solution': '本地解析'})
        bank.delete('MQ-0101')
        seed(str(self.data), str(ROOT))
        new = self.data.parent / 'new/data/bank'
        new.mkdir(parents=True)
        source = json.loads((ROOT / 'data/bank/math_bank.json').read_text(encoding='utf8'))
        source['questions'].append(dict(source['questions'][0], id='MQ-9999'))
        (new / 'math_bank.json').write_text(json.dumps(source), encoding='utf8')
        for _ in range(2):
            seed(str(self.data), str(new.parents[1]))
        self.assertEqual(bank.get_item(qid)['answer'], '7')
        self.assertEqual(bank.get_item('MQ-0103')['solution'], '本地解析')
        self.assertIsNone(bank.get_item('MQ-0101'))
        self.assertEqual(sum(q['id'] == 'MQ-9999' for q in bank._load()['questions']), 1)

    def test_legacy_bank(self):
        old = bank._load()
        old.pop('_seed_ids', None)
        old['questions'].pop()
        old['questions'][0]['solution'] = '旧版手工解析'
        bank._save(old)
        seed(str(self.data), str(ROOT))
        self.assertEqual(bank._load()['questions'], old['questions'])

    def test_restore(self):
        image = store.save_image(self.sid, b'picture', 'png')
        wb.add(self.sid, 'math', '测试', '1+1')
        qid = bank.add(dict(subject='calculus', type='fill', stem='计算 8 - 1', answer='7'))
        archive._save_local('data-local.zip', b'old', 1)
        self.assertTrue((self.db / 'archive/data-local.zip').is_file())
        for name in ['config.json', 'llm_config.json', '.secret', 'tmp.json.tmp']:
            (self.db / self.sid / name).write_text('excluded')
        for manual in (True, False):
            restored = self.data.parent / ('manual' if manual else 'auto')
            payload = http_app._backup_zip() if manual else archive.snapshot_bytes()
            with zipfile.ZipFile(io.BytesIO(payload)) as z:
                self.assertFalse(any('/archive/' in n or z.read(n) == b'excluded' for n in z.namelist()))
                z.extractall(restored)
            db = restored / ('zhiyuan-backup/db' if manual else 'zhiyuan-backup')
            maths = restored / ('zhiyuan-backup/bank' if manual else 'zhiyuan-bank') / 'math_bank.json'
            self.assertIn(qid, maths.read_text(encoding='utf8'))
            for name in ['profile.json', 'wrongbook.json', 'images/' + image]:
                self.assertEqual((db / self.sid / name).read_bytes(), (self.db / self.sid / name).read_bytes())

    def test_incomplete_backup(self):
        (self.db / self.sid / 'profile.json').unlink()
        for snapshot in (archive.snapshot_bytes, http_app._backup_zip):
            with self.assertRaises(OSError):
                snapshot()

    def test_numbers(self):
        for a, b in [('12', '2'), ('1.2', '12'), ('-2', '2'), ('11', '1'), ('', '0'),
                     ('1 2', '12'), ('x', 'X'), ('0.0000001', '0')]:
            self.assertIs(answers.compare(a, b), False, (a, b))
        for a, b in [('０．５', '1/2'), ('−0.5', r'$-\dfrac{1}{2}$'), ('1e-3', '.001'),
                     ('π', r'$\pi$'), ('e', '$e$')]:
            self.assertIs(answers.compare(a, b), True, (a, b))
        self.assertIsNot(answers.compare('1/0', '0'), True)
        self.assertIsNot(answers.compare('(1+2)*3', '1+2*3'), True)

    def test_all_fill_answers(self):
        for subject in bank.MATH_SUBJECTS:
            qs = [q for q in bank._load()['questions'] if q['subject'] == subject and q['type'] == 'fill']
            draft = {'subject': subject, 'sections': [{'items': [{'question': q} for q in qs]}]}
            p = bank.to_paper(self.sid, draft)
            result = paper.submit(self.sid, p['id'], {q['id']: q['answer'] for q in p['questions']})
            self.assertEqual(result['score'], len(qs) * 10)
        self.assertEqual(wb.grouped(self.sid)['total'], 0)

    def test_wrong_and_pending(self):
        for qid, answer, pending in [('MQ-0105', 'x*(x+2)*exp(x)', 1), ('MQ-0103', '11', 0)]:
            q = bank.get_item(qid)
            draft = dict(subject='calculus', sections=[dict(items=[dict(question=q)])])
            p = bank.to_paper(self.sid, draft)
            r = paper.submit(self.sid, p['id'], {'q0': answer})
            self.assertEqual(r['pending'], pending)
            self.assertEqual(r['score'], 0)
            self.assertEqual(wb.grouped(self.sid)['total'], 1 - pending)
            self.assertEqual(len(store.get_profile(self.sid)['mastery']), 1 - pending)

    def practice(self, expected='2'):
        iid = wb.add(self.sid, 'math', '测试', '1+1', subject='calculus', kp_id='ca_func')
        w = wb._load(self.sid)
        w['items'][0]['variants'] = [{'q': '1+1', 'answer': expected}]
        wb._save(self.sid, w)
        return iid

    def test_spaced_review(self):
        iid = self.practice()
        now = 1800000000
        with patch('time.time', return_value=now) as clock:
            for stage, days in enumerate((1, 3, 7, 14), 1):
                rv = wb.submit_practice(self.sid, iid, 0, '2')['review']
                self.assertEqual((rv['stage'], rv['next_days'], rv['graduated']), (stage, days, False))
                now += days * 86400
                clock.return_value = now - 1
                self.assertEqual(wb.due_review(self.sid)['due_n'], 0)
                self.assertFalse(wb.submit_practice(self.sid, iid, 0, '2')['review']['counted'])
                clock.return_value = now
                self.assertEqual(wb.due_review(self.sid)['due_n'], 1)
            self.assertTrue(wb.submit_practice(self.sid, iid, 0, '2')['review']['graduated'])
            clock.return_value += 100 * 86400
            self.assertEqual(wb.grouped(self.sid)['due_n'], 0)
            self.assertEqual(wb.due_review(self.sid)['due_n'], 0)
            self.assertIsNone(wb._get(self.sid, iid)['next_review'])
            self.assertEqual(store.get_profile(self.sid)['mastery']['ca_func']['hits'], 5)

    def test_duplicate_and_reset(self):
        iid = self.practice()
        with patch('time.time', return_value=1800000000) as clock:
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: wb.submit_practice(self.sid, iid, 0, '2'), range(4)))
            self.assertEqual(sum(r['review']['counted'] for r in results), 1)
            clock.return_value += 86400
            with patch.object(llm, 'available', return_value=True), patch.object(llm, 'chat_json') as ai:
                rv = wb.submit_practice(self.sid, iid, 0, '12')['review']
                ai.assert_not_called()
            self.assertEqual((rv['stage'], rv['next_days']), (0, 1))
            self.assertFalse(wb.submit_practice(self.sid, iid, 0, '2')['review']['counted'])
            self.assertEqual(store.get_profile(self.sid)['mastery']['ca_func']['hits'], 2)

    def test_recent_history(self):
        path = self.db / self.sid / 'history.jsonl'
        events = [{'type': 'qa' if n % 3 else 'quiz', 'n': n, 'text': '中文' * 55} for n in range(1200)]
        lines = [json.dumps(item, ensure_ascii=False) for item in events]
        lines.insert(-2, 'invalid')
        path.write_bytes(('\r\n'.join(lines)).encode('utf8'))
        self.assertEqual(store.get_history(self.sid, 400), events[-400:])
        self.assertEqual(store.get_history(self.sid, 250, 'quiz'), [e for e in events if e['type'] == 'quiz'][-250:])
        self.assertEqual(store.get_history(self.sid, 1500), events)

    def test_wrongbook_pagination(self):
        items = [dict(id=str(i), kind='math', category='旧题' if i == 0 else '常规',
                      subject='calculus', kp_id='ca_func', stem='题目', ts=i, next_review=1)
                 for i in range(165)]
        wb._save(self.sid, {'items': items})
        last = wb.grouped(self.sid, page=9, size=20)
        self.assertEqual((last['matched'], last['pages'], len(last['items'])), (165, 9, 5))
        selected = http_app._wrongbook({'sid': self.sid, 'query': {'category':'旧题', 'size':'20'}})
        self.assertEqual((selected['matched'], selected['items'][0]['id']), (1, '0'))
        self.assertEqual(selected['practice_kps'], ['ca_func'])
        first = wb.grouped(self.sid, due=True, size=1)
        self.assertEqual(first['items'][0]['id'], wb.due_review(self.sid)['items'][0]['id'])

    def test_dashboard_week(self):
        store._write_json(str(self.db / self.sid / 'points.json'),
                          {'earn': [{'t': time.time(), 'pts': 12}, {'t': time.time()-10*86400, 'pts': 80}]})
        data = http_app._dashboard({'sid': self.sid})
        self.assertEqual([day['points'] for day in data['recent_points']], [0, 0, 0, 0, 0, 0, 12])
        self.assertEqual(data['points']['today'], 12)

    def test_plan_summary(self):
        ctx = {'sid': self.sid, 'query': {'summary': '1'}}
        self.assertIsNone(http_app._plan_get(ctx)['plan'])
        http_app.plan.create(self.sid, 'calculus', '', '', 40, 'review')
        summary = http_app._plan_get(ctx)['plan']
        full = http_app._plan_get({'sid': self.sid, 'query': {}})['plan']
        self.assertEqual(summary['today_title'], full['days'][0]['title'])
        self.assertEqual(summary['today_day'], full['today'])
        self.assertNotIn('days', summary)

    def test_self_assessment(self):
        iid = self.practice('')
        result = wb.submit_practice(self.sid, iid, 0, '', self_correct=True)
        self.assertEqual(result['review']['stage'], 1)
        self.assertFalse(wb.submit_practice(self.sid, iid, 0, '', self_correct=True)['review']['counted'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
