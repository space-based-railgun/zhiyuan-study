# -*- coding: utf-8 -*-
"""本机学习联动：读取今日镜的脱敏活动片段，映射到科目/考点。

边界：
- 只经 127.0.0.1 回环读取，不经过任何云端；
- 片段不含窗口标题、完整路径、页面正文，tags 仅来自今日镜内置学术词表；
- 映射结果只写本机规则文件（data/db/<sid>/activity_rules.json），不随云端同步；
- 本模块不修改积分账本，只产出“真实投入”与完成判定所需的事实。
"""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import knowledge, store

APP_NAMES = ('今日镜', 'today-mirror')
APPDATA = os.environ.get('APPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming')
RULES_FILE = 'activity_rules.json'
CACHE_TTL = 15
TIMEOUT = 2.5

_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_cache = {}
_cache_lock = threading.Lock()
_rules_lock = threading.Lock()


# ---------------- 发现文件 ----------------

def _candidate_dirs():
    override = (os.environ.get('ZY_BRIDGE_DIR') or '').strip()
    if override:
        yield override
    for name in APP_NAMES:
        base = os.path.join(APPDATA, name)
        # 今日镜支持数据目录迁移：原始目录留 data-dir.txt 指针
        try:
            with open(os.path.join(base, 'data-dir.txt'), encoding='utf-8') as f:
                target = f.read().strip()
        except OSError:
            target = ''
        if target and os.path.isdir(target):
            yield target
        yield base


def _discovery():
    seen = set()
    for d in _candidate_dirs():
        d = os.path.abspath(d)
        if d in seen:
            continue
        seen.add(d)
        path = os.path.join(d, 'bridge.json')
        try:
            with open(path, encoding='utf-8') as f:
                info = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(info, dict):
            continue
        try:
            port = int(info.get('port') or 0)
        except (TypeError, ValueError):
            port = 0
        token = str(info.get('token') or '')
        if port > 0 and token:
            return {'port': port, 'token': token, 'version': str(info.get('version') or ''),
                    'path': path}
    return None


def _get(info, route, params):
    url = 'http://127.0.0.1:%d/bridge/%s?%s' % (
        info['port'], route, urllib.parse.urlencode(params))
    req = urllib.request.Request(url)
    req.add_header('Authorization', 'Bearer ' + info['token'])
    try:
        with _DIRECT.open(req, timeout=TIMEOUT) as r:
            return r.status, json.loads(r.read().decode('utf-8', 'replace') or '{}')
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode('utf-8', 'replace') or '{}')
        except ValueError:
            body = {}
        return e.code, body


def _post(info, route, payload, timeout=TIMEOUT):
    """向今日镜写一条本机请求（目前只有 L1 任务下发）。"""
    url = 'http://127.0.0.1:%d/bridge/%s' % (info['port'], route)
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(url, data=data, method='POST')
    req.add_header('Authorization', 'Bearer ' + info['token'])
    req.add_header('Content-Type', 'application/json; charset=utf-8')
    try:
        with _DIRECT.open(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode('utf-8', 'replace') or '{}')
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode('utf-8', 'replace') or '{}')
        except ValueError:
            body = {}
        return e.code, body


# ---------------- 本机规则 ----------------

def _rules_path(sid):
    return store._path(sid, RULES_FILE)


def _load_rules(sid):
    path = _rules_path(sid)
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    rules = {'apps': {}, 'domains': {}, 'exts': {}, 'ignored': []}
    if isinstance(data, dict):
        for k in ('apps', 'domains', 'exts'):
            if isinstance(data.get(k), dict):
                rules[k] = {str(a): str(b) for a, b in data[k].items() if b}
        if isinstance(data.get('ignored'), list):
            rules['ignored'] = [str(x) for x in data['ignored']]
    return rules


def _save_rules(sid, rules):
    path = _rules_path(sid)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except OSError:
        pass
    tmp = path + '.tmp'
    with _rules_lock:
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(rules, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)


def _split_key(key):
    key = str(key or '').strip()
    if ':' not in key:
        raise ValueError('key 格式应为 app:名称 / domain:域名 / ext:扩展名')
    kind, name = key.split(':', 1)
    kind = kind.strip().lower()
    name = name.strip()
    if kind not in ('app', 'domain', 'ext') or not name:
        raise ValueError('key 格式应为 app:名称 / domain:域名 / ext:扩展名')
    return kind, name[:120]


def _cache_drop(sid):
    with _cache_lock:
        for k in list(_cache):
            if k[0] == sid:
                _cache.pop(k, None)


def set_mapping(sid, key, subject):
    kind, name = _split_key(key)
    subject = str(subject or '').strip()
    if subject and subject not in knowledge.subjects():
        raise ValueError('未知科目：%s' % subject)
    rules = _load_rules(sid)
    field = {'app': 'apps', 'domain': 'domains', 'ext': 'exts'}[kind]
    if subject:
        rules[field][name] = subject
        rules['ignored'] = [x for x in rules['ignored'] if x != key]
    else:
        rules[field].pop(name, None)
    _save_rules(sid, rules)
    _cache_drop(sid)
    return True


def ignore(sid, key):
    _split_key(key)
    rules = _load_rules(sid)
    rules['ignored'] = list(dict.fromkeys(rules['ignored'] + [key]))
    for field, prefix in (('apps', 'app:'), ('domains', 'domain:'), ('exts', 'ext:')):
        if key.startswith(prefix):
            rules[field].pop(key[len(prefix):], None)
    _save_rules(sid, rules)
    _cache_drop(sid)
    return True


# ---------------- 映射 ----------------

def _subject_name(key):
    return knowledge.subjects().get(key, key)


def _match_subject(seg, rules):
    """返回 (subject, kp_name, confidence, ignored)。"""
    key = 'app:' + str(seg.get('app') or '')
    if key in rules['ignored'] or 'app:*' in rules['ignored']:
        return None, '', 0.0, True
    rule = rules['apps'].get(seg.get('app') or '')
    if rule and rule in knowledge.subjects():
        return rule, '', 0.95, False

    tags = [str(t) for t in (seg.get('tags') or []) if t][:3]
    hint = str(seg.get('subjectHint') or '')
    kp_name = ''
    hit_subject = ''
    score = 0.0
    if tags:
        try:
            hits = knowledge.match_kps(' '.join(tags), top=3)
        except Exception:  # noqa: BLE001 图谱缺失时降级到 subjectHint
            hits = []
        if hits:
            hit_subject, kp, score = hits[0]
            kp_name = (kp or {}).get('name', '')
    if not hit_subject and hint in knowledge.subjects():
        hit_subject = hint
    if not hit_subject:
        return None, '', 0.0, False

    try:
        base = float(seg.get('confidence') or 0)
    except (TypeError, ValueError):
        base = 0.0
    conf = base
    if kp_name:
        conf += 0.08
    if score >= 4:
        conf += 0.05
    conf = max(0.35, min(0.95, conf))
    return hit_subject, kp_name, round(conf, 2), False


# ---------------- 汇总 ----------------

def _empty(date):
    return {
        'ok': True, 'connected': True, 'date': date,
        'generatedAt': int(time.time() * 1000),
        'totalMinutes': 0, 'studyMinutes': 0, 'confirmedMinutes': 0,
        'pendingMinutes': 0, 'unclassifiedMinutes': 0, 'ignoredMinutes': 0,
        'subjects': [], 'pending': [], 'topApps': [],
        'note': '来自今日镜本机只读采集 · 仅回环传输 · 不含窗口标题/完整路径/正文',
    }


def _not_connected(date, reason, code=None):
    return {'ok': False, 'connected': False, 'date': date, 'reason': reason,
            'code': code or '', 'subjects': [], 'pending': [], 'topApps': []}


def _build(sid, date):
    info = _discovery()
    if not info:
        return _not_connected(date, '未找到今日镜的联动文件：请在今日镜「设置 → 学习联动」中开启')
    try:
        status, segs = _get(info, 'segments', {'date': date, 'minMinutes': 1})
    except (urllib.error.URLError, TimeoutError, OSError):
        return _not_connected(date, '今日镜未运行或联动服务未启动')
    if status == 401:
        return _not_connected(date, '联动 token 已失效：重启今日镜后重试', 401)
    if status == 403 or status == 503:
        return _not_connected(date, str(segs.get('error') or '采集已暂停或未授权'), status)
    if status != 200:
        return _not_connected(date, str(segs.get('error') or ('今日镜返回 %s' % status)), status)

    rules = _load_rules(sid)
    out = _empty(date)
    subjects = {}
    pending = {}
    apps = {}
    total = study = confirmed = pending_min = unclassified = ignored = 0

    for seg in segs.get('segments') or []:
        try:
            minutes = int(seg.get('minutes') or 0)
        except (TypeError, ValueError):
            minutes = 0
        if minutes <= 0:
            continue
        total += minutes
        app = str(seg.get('app') or '未知应用')
        subject, kp_name, conf, is_ignored = _match_subject(seg, rules)
        if is_ignored:
            ignored += minutes
            continue

        app_row = apps.setdefault(app, {'app': app, 'minutes': 0, 'subject': '', 'confidence': 0})
        app_row['minutes'] += minutes
        if subject:
            name = _subject_name(subject)
            roll = subjects.setdefault(subject, {
                'key': subject, 'name': name, 'minutes': 0,
                'confirmed': 0, 'pending': 0,
            })
            roll['minutes'] += minutes
            if conf >= 0.8:
                confirmed += minutes
                study += minutes
                roll['confirmed'] += minutes
            else:
                pending_min += minutes
                study += minutes
                roll['pending'] += minutes
            app_row['subject'] = name
            app_row['confidence'] = conf
            if conf < 0.8:
                key = 'app:' + app
                p = pending.setdefault(key, {
                    'key': key, 'label': app, 'minutes': 0,
                    'guess': name, 'kp': kp_name, 'confidence': conf, 'kind': 'app',
                })
                p['minutes'] += minutes
        else:
            unclassified += minutes
            key = 'app:' + app
            p = pending.setdefault(key, {
                'key': key, 'label': app, 'minutes': 0,
                'guess': '', 'kp': '', 'confidence': 0, 'kind': 'app',
            })
            p['minutes'] += minutes

    subject_rows = []
    for row in subjects.values():
        row['percent'] = int(round(row['minutes'] * 100.0 / study)) if study else 0
        subject_rows.append(row)
    subject_rows.sort(key=lambda x: -x['minutes'])

    out.update({
        'totalMinutes': total, 'studyMinutes': study,
        'confirmedMinutes': confirmed, 'pendingMinutes': pending_min,
        'unclassifiedMinutes': unclassified, 'ignoredMinutes': ignored,
        'subjects': subject_rows[:8],
        'pending': sorted(pending.values(), key=lambda x: -x['minutes'])[:6],
        'topApps': sorted(apps.values(), key=lambda x: -x['minutes'])[:10],
        'bridge': {'port': info['port'], 'version': info.get('version') or ''},
    })
    return out


def summary(sid, date=None):
    """当天真实投入。date 仅支持今天/昨天，默认今天；15 秒缓存避免刷新风暴。"""
    day = (date or '').strip() or time.strftime('%Y-%m-%d')
    if not _valid_day(day):
        raise ValueError('date 仅支持今天或昨天')
    key = (sid or '', day)
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_TTL:
            return hit[1]
    val = _build(sid, day)
    with _cache_lock:
        _cache[key] = (now, val)
    return val


def _valid_day(day):
    import datetime
    try:
        d = datetime.datetime.strptime(day, '%Y-%m-%d').date()
    except ValueError:
        return False
    today = datetime.date.today()
    return d in (today, today - datetime.timedelta(days=1))


def bridge_status():
    """给设置页/排障用：是否发现今日镜、端口与版本（不含 token）。"""
    info = _discovery()
    if not info:
        return {'found': False}
    return {'found': True, 'port': info['port'], 'version': info.get('version') or '',
            'path': info['path']}


# ---------------- L1 结合器：反向控制与状态回查 ----------------

def mirror_status(sid, day=None):
    """回查今日镜侧下发任务的状态（进行中/已完成/证据分钟）；联动未开启返回 []。

    day 缺省时自动用最近一次下发日期（任务在今日镜里挂在下发日）。
    """
    if store.cloud_enabled():
        return []
    info = _discovery()
    if not info:
        return []
    if not day:
        try:
            from . import taskbridge
            st = taskbridge._load_state(sid)
            pushed = st.get('pushed') or {}
            if pushed.get('date'):
                day = pushed['date']
        except Exception:  # noqa: BLE001
            pass
    try:
        status, body = _get(info, 'tasks/status', {'day': day} if day else {})
        if status != 200 or not isinstance(body, dict):
            return []
        return body.get('items') or []
    except Exception:  # noqa: BLE001
        return []


def focus_start(sid, minutes=25, label=''):
    """指挥今日镜进入专注：桌宠气泡提示 + 专注安静模式（到期自动解除）。"""
    if store.cloud_enabled():
        return {'ok': False, 'reason': 'cloud-mode'}
    info = _discovery()
    if not info:
        return {'ok': False, 'reason': 'today-mirror-not-found'}
    try:
        status, body = _post(info, 'focus/start', {'minutes': int(minutes), 'label': str(label)[:60]}, timeout=3.0)
        ok = status == 200 and isinstance(body, dict) and bool(body.get('ok'))
        return {'ok': ok, 'status': status, 'minutes': int(minutes)}
    except Exception as e:  # noqa: BLE001
        return {'ok': False, 'reason': str(e)[:100]}
