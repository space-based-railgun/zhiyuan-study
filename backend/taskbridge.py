# -*- coding: utf-8 -*-
"""L1 任务互通：把逐日计划下发到今日镜，并接收今日镜回写的脱敏证据。

边界：
- 只经 127.0.0.1 回环通信，不经过云端；
- 下发内容仅：计划天号、考点名、科目、预估分钟、期望完成时间；
- 回写证据只含片段 ID 与分钟合计，片段本身由今日镜持有；
- 证据完成不进入积分账本，避免“场外时长”直接换分。
"""
import datetime
import hmac
import json
import math
import secrets
import threading
import time

from . import activity, knowledge, plan, store

STATE_FILE = 'taskbridge.json'
TOKEN_FILE = 'bridge-callback-token.json'  # 回调 token 落盘：重启不换，旧任务的回写不失效
PUSH_MIN_INTERVAL = 60          # 秒：今日镜离线时避免刷新风暴
TIMEOUT = 3.0

_push_lock = threading.Lock()
_TOKEN = None


def _token():
    """进程内回调 token：优先读落盘值；首次生成后写回，保证重启后旧任务回调仍可验收。"""
    global _TOKEN
    if _TOKEN:
        return _TOKEN
    try:
        data = store._read_json(store._path(TOKEN_FILE), {}) or {}
        t = str(data.get('token') or '')
        if 16 <= len(t) <= 200:
            _TOKEN = t
            return _TOKEN
    except Exception:  # noqa: BLE001
        pass
    _TOKEN = secrets.token_hex(24)
    try:
        store._write_json(store._path(TOKEN_FILE), {'token': _TOKEN})
    except Exception:  # noqa: BLE001
        pass  # 落盘失败退化为进程内 token，重启后依赖重新下发刷新回调
    return _TOKEN


# ---------------- 状态 ----------------

def _state_path(sid):
    return store._path(sid, STATE_FILE)


def _load_state(sid):
    try:
        data = store._read_json(_state_path(sid), {})
        if isinstance(data, dict):
            return data
    except Exception:  # noqa: BLE001
        pass
    return {}


def _save_state(sid, state):
    try:
        store._write_json(_state_path(sid), state)
    except Exception:  # noqa: BLE001
        pass


def _today():
    return datetime.date.today().isoformat()


def _valid_day(day):
    try:
        d = datetime.date.fromisoformat(day)
    except (TypeError, ValueError):
        return False
    today = datetime.date.today()
    return d in (today, today - datetime.timedelta(days=1))


# ---------------- 计划拆任务 ----------------

def _groups(kp_ids):
    """把一天的考点拆成最多 3 组，返回 [(ids, est_minutes)]。"""
    ids = [str(k) for k in (kp_ids or []) if k]
    if not ids:
        return []
    n = min(3, len(ids))
    size = int(math.ceil(len(ids) / float(n)))
    out = []
    for i in range(0, len(ids), size):
        chunk = ids[i:i + size]
        if chunk:
            out.append(chunk)
    return out[:3]


def _due_at():
    dt = datetime.datetime.combine(datetime.date.today(), datetime.time(21, 0))
    return int(dt.timestamp() * 1000)


def _build_tasks(sid, raw_plan, day_data, subject):
    minutes = int(day_data.get('minutes') or 35)
    kps = (knowledge.get_subject(subject) or {}).get('kps') or {}
    plan_day = int(day_data.get('day') or 0)
    created = int(raw_plan.get('created') or 0)
    out = []
    groups = _groups(day_data.get('kp_ids'))
    share = max(10, int(round(minutes / float(len(groups) or 1))))
    for i, ids in enumerate(groups):
        names = [((kps.get(k) or {}).get('name') or k) for k in ids]
        title = 'D%d · %s' % (plan_day, '、'.join(names))
        if len(title) > 40:
            title = title[:39] + '…'
        est = share
        out.append({
            'externalId': 'zy:%s:%d:D%d:%d' % (sid, created, plan_day, i),
            'title': title,
            'kpId': ','.join(ids),
            'subject': subject,
            'estMinutes': est,
            'dueAt': _due_at(),
        })
    return out[:10]


def _signature(raw_plan, day_data):
    if not raw_plan or not day_data:
        return ''
    return '%s|%s|%s|%s|%s' % (
        raw_plan.get('subject', ''), int(raw_plan.get('created') or 0),
        day_data.get('day'), len(day_data.get('kp_ids') or []), _token()[:8])


# ---------------- 下发 ----------------

def push_plan_tasks(sid, port, force=False):
    """把当前未完成的一天推给今日镜；同一计划同一天只成功推一次。"""
    if store.cloud_enabled():
        return {'ok': False, 'reason': 'cloud-mode'}
    info = activity._discovery()
    if not info:
        return {'ok': False, 'reason': 'today-mirror-not-found'}
    raw_plan = plan._load(sid)
    if not raw_plan:
        return {'ok': False, 'reason': 'no-plan'}
    day_data = next((d for d in raw_plan.get('days') or [] if not d.get('status')), None)
    if not day_data:
        return {'ok': False, 'reason': 'plan-finished'}
    if not port:
        return {'ok': False, 'reason': 'no-port'}

    sig = _signature(raw_plan, day_data)
    state = _load_state(sid)
    now = time.time()
    if not force:
        if sig and state.get('last_ok') and state.get('signature') == sig:
            return {'ok': True, 'reason': 'already-synced'}
        if now - float(state.get('last_attempt') or 0) < PUSH_MIN_INTERVAL:
            return {'ok': False, 'reason': 'throttled'}

    tasks = _build_tasks(sid, raw_plan, day_data, raw_plan.get('subject', ''))
    if not tasks:
        return {'ok': False, 'reason': 'no-kps'}

    payload = {
        'day': _today(),
        'tasks': tasks,
        'callback': {
            'url': 'http://127.0.0.1:%d/api/bridge/tasks/complete' % int(port),
            'token': _token(),
            'sid': sid,
        },
    }
    state.update({'last_attempt': now})
    try:
        status, body = activity._post(info, 'tasks', payload, timeout=TIMEOUT)
    except Exception as e:  # noqa: BLE001
        state.update({'last_ok': False, 'last_error': str(e)[:120]})
        _save_state(sid, state)
        return {'ok': False, 'reason': 'unreachable', 'error': str(e)[:120]}

    ok = status == 200 and isinstance(body, dict) and body.get('ok')
    state.update({
        'last_status': status,
        'last_ok': bool(ok),
        'signature': sig if ok else '',
        'last_error': '' if ok else json.dumps(body, ensure_ascii=False)[:160],
        'last_result': body if isinstance(body, dict) else {},
        'token': _token()[:8],
    })
    if ok:
        state['last_date'] = _today()
        # 记录下发时每个任务的预估分钟，验收 60% 阈值以它为准（避免口径漂移）
        state['task_est'] = {t['externalId']: t['estMinutes'] for t in tasks}
        state['pushed'] = {'created': int(raw_plan.get('created') or 0),
                           'day': int(day_data.get('day') or 0), 'date': _today()}
    _save_state(sid, state)
    return {'ok': bool(ok), 'status': status, 'result': body}


def dispatched_day(sid):
    """已下发到今日镜的 (计划 created, 计划 day)；未下发返回 None。"""
    p = (_load_state(sid).get('pushed') or {})
    try:
        return int(p.get('created') or 0), int(p.get('day') or 0)
    except (TypeError, ValueError):
        return None


def kick_push(sid, port, force=False):
    """后台线程触发，避免拖慢页面请求。"""
    if not sid or not port:
        return

    def run():
        with _push_lock:
            try:
                push_plan_tasks(sid, port, force=force)
            except Exception:  # noqa: BLE001
                pass

    threading.Thread(target=run, name='zy-task-push', daemon=True).start()


# ---------------- 回写验收 ----------------

def authorized(ctx):
    """只接受本机回环 + 进程内 token。"""
    try:
        given = ((ctx.get('headers') or {}).get('Authorization') or '')[7:].strip()
    except Exception:  # noqa: BLE001
        given = ''
    if not given or not hmac.compare_digest(given, _token()):
        return False
    ip = str(ctx.get('client_ip') or '')
    xff = ((ctx.get('headers') or {}).get('X-Forwarded-For') or '').split(',')[0].strip()
    loop = ('127.0.0.1', '::1', '::ffff:127.0.0.1')
    if ip not in loop:
        return False
    if xff and xff not in loop:
        return False
    return True


def _fail(status, reason, **extra):
    out = {'ok': False, 'status': status, 'reason': reason}
    out.update(extra)
    return out


def complete(sid, body):
    """校验证据并标记计划完成；不发放积分。"""
    if store.cloud_enabled():
        return _fail('cloud-mode', '云端模式不启用本机证据验收')
    ext = str((body or {}).get('externalId') or '')
    parts = ext.split(':')
    if len(parts) != 5 or parts[0] != 'zy':
        return _fail('bad-task', '任务标识格式不正确')
    if parts[1] != sid:
        return _fail('forbidden', '任务不属于当前档案')
    try:
        created = int(parts[2])
        plan_day = int(parts[3][1:])
        group_idx = int(parts[4])
    except (TypeError, ValueError):
        return _fail('bad-task', '任务标识格式不正确')

    raw_plan = plan._load(sid)
    if not raw_plan:
        return _fail('stale-task', '学习计划已不存在')
    if int(raw_plan.get('created') or 0) != created:
        return _fail('stale-task', '学习计划已重建，旧任务失效')
    day_data = next((d for d in raw_plan.get('days') or [] if int(d.get('day') or 0) == plan_day), None)
    if not day_data:
        return _fail('stale-task', '计划里没有这一天')
    groups = _groups(day_data.get('kp_ids'))
    if group_idx < 0 or group_idx >= len(groups):
        return _fail('stale-task', '任务分组已变化')
    allowed_ids = set(groups[group_idx])

    if day_data.get('status') == 'done':
        # 同一天的计划已由其它任务/证据完成，后续回写按幂等处理，不再重复验收
        return {'ok': True, 'status': 'already-done',
                'acceptedMinutes': (day_data.get('evidence') or {}).get('minutes', 0),
                'needMinutes': 0, 'day': plan_day}

    day = str((body or {}).get('day') or '')
    if not _valid_day(day):
        return _fail('bad-day', 'day 仅支持今天或昨天')

    info = activity._discovery()
    if not info:
        return _fail('bridge-unavailable', '未发现今日镜，请确认学习联动已开启')
    try:
        status, segs = activity._get(info, 'segments', {'date': day, 'minMinutes': 1})
    except Exception as e:  # noqa: BLE001
        return _fail('bridge-unavailable', '读取今日镜失败：%s' % str(e)[:80])
    if status != 200:
        return _fail('bridge-unavailable', '今日镜返回 %s' % status)
    if not isinstance(segs, dict) or not isinstance(segs.get('segments'), list):
        return _fail('bridge-unavailable', '今日镜返回格式异常')

    subject = raw_plan.get('subject', '')
    kps = (knowledge.get_subject(subject) or {}).get('kps') or {}
    allowed_names = set((kps.get(k) or {}).get('name') for k in allowed_ids)
    requested = set(str(x) for x in ((body or {}).get('segmentIds') or []) if x)

    state = _load_state(sid)
    used_map = state.get('used_segments') if isinstance(state.get('used_segments'), dict) else {}
    used = set(str(x) for x in (used_map.get(day) or []))
    # 复用用户的纠正规则
    rules = activity._load_rules(sid)

    accepted = []
    for seg in segs['segments']:
        if not isinstance(seg, dict):
            continue
        seg_id = str(seg.get('id') or '')
        if not seg_id or (requested and seg_id not in requested):
            continue
        if seg_id in used:
            continue
        hit_subject, kp_name, conf, ignored = activity._match_subject(seg, rules)
        if ignored or hit_subject != subject:
            continue
        if kp_name not in allowed_names and conf < 0.8:
            continue
        accepted.append(seg)

    minutes = 0
    for seg in accepted:
        try:
            minutes += max(0, int(seg.get('minutes') or 0))
        except (TypeError, ValueError):
            pass
    est_map = state.get('task_est') or {}
    est_val = est_map.get(ext) if isinstance(est_map, dict) else None
    if isinstance(est_val, (int, float)) and est_val > 0:
        est = max(10, int(round(est_val)))  # 与下发时的预估一致，60% 阈值不漂移
    else:
        # 回退：旧状态文件没有记录 est，按组内考点数估算
        est = max(10, int(round(int(day_data.get('minutes') or 35) / float(len(allowed_ids) or 1))))
    need = max(1, int(math.ceil(est * 0.6)))

    if minutes < need:
        return _fail('insufficient-evidence',
                     '有效证据 %d 分钟，未达到预估 %d 分钟的 60%%' % (minutes, need),
                     acceptedMinutes=minutes, needMinutes=need)

    evidence = {
        'source': '今日镜',
        'minutes': minutes,
        'segments': len(accepted),
        'day': day,
        'at': int(time.time() * 1000),
    }
    result, changed = plan.mark_done_by_evidence(sid, plan_day, evidence)
    if not changed:
        return {'ok': True, 'status': 'already-done', 'acceptedMinutes': minutes,
                'needMinutes': need, 'day': plan_day}

    used.update(str(seg.get('id')) for seg in accepted if seg.get('id'))
    used_map[day] = sorted(used)
    # 只保留最近 3 天，片段 ID 是哈希，不含原文
    keep = set()
    for i in range(3):
        keep.add((datetime.date.today() - datetime.timedelta(days=i)).isoformat())
    state['used_segments'] = {k: v for k, v in used_map.items() if k in keep}
    state['last_complete'] = {'day': plan_day, 'date': day, 'minutes': minutes, 'at': evidence['at']}
    _save_state(sid, state)
    return {'ok': True, 'status': 'done', 'acceptedMinutes': minutes,
            'needMinutes': need, 'day': plan_day, 'plan': result}


def status(sid):
    """排障：下发状态（不含 token）。"""
    state = _load_state(sid)
    return {
        'last_date': state.get('last_date', ''),
        'last_ok': bool(state.get('last_ok')),
        'last_status': state.get('last_status'),
        'last_error': state.get('last_error', ''),
        'last_result': state.get('last_result') or {},
        'last_complete': state.get('last_complete') or {},
    }
