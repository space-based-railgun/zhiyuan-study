'use strict';

// 复习、计划和雷达单独加载，慢请求或切换档案不会覆盖当前页面。
async function renderHome() {
  const sid = state.sid, revision = routeSeq;
  const active = () => revision === routeSeq && state.sid === sid;
  const read = (path, extra = {}) => api(path, {query: {sid, ...extra}, timeout:12000});
  const main = $('#main');
  const planLoad = read('plan',{summary:1}).then(r => r.plan).catch(() => undefined);
  const reviewLoad = read('review/due').catch(() => undefined);
  const coachLoad = read('coach',{summary:1}).catch(() => null);
  const d = await read('dashboard');
  if (!active()) return;
  const s = d.summary, pts = d.points, mem = d.memory;
  const now = new Date(), hour = now.getHours();
  const hello = hour < 6 ? '夜深了' : hour < 12 ? '早上好' : hour < 14 ? '中午好' : hour < 18 ? '下午好' : '晚上好';
  const nickname = s.name === '我的档案' ? '' : '，' + esc(s.name);
  const date = now.toLocaleDateString('zh-CN',{month:'long',day:'numeric'})+' · '+now.toLocaleDateString('zh-CN',{weekday:'long'});
  const subjects = state.boot.subjects;
  const subject = w => subjects[w.subject] || (w.subject === 'english' ? '英语' : w.subject || '综合');
  const weak = d.weak.filter(w => w.score < 70 && subjects[w.subject]);
  const pct = pts.goal > 0 ? Math.min(100,Math.round(100 * pts.today / pts.goal)) : 0;
  const week = d.recent_points || [];
  const peak = Math.max(1,...week.map(x => x.points));
  const sum = week.reduce((n,x) => n + x.points, 0);
  const recent = {lesson:'随堂测验', coach:'私教练习', qa:'知识问答', quiz:'词汇测验', paper_grade:'诊断卷', english:'英语批改', reflect:'学习反思', material:'资料上传'};
  function eventText(h) {
    if (h.type === 'quiz') return `${h.level || ''} · 答对 ${h.right}/${h.total}`;
    if (h.type === 'paper_grade' || h.type === 'english') return '得分 ' + (h.score ?? '—');
    return String(h.q || h.summary || h.name || '').slice(0,65);
  }
  const jumps = [['qa','AI 问答'],['paper','诊断卷'],['vocab','词汇测验'],['bank','题库组卷']];
  const topics = weak.length ? weak : d.weak;
  const topicRows = topics.map((w,i) => `<div class="topic-row">
    <div><b>${esc(w.name)}</b><small>${esc(subject(w))} · 掌握度 ${w.score}%</small></div>
    <div class="topic-tools">${subjects[w.subject] ? `<button data-topic="${i}" data-kind="notes">讲义</button>
      <button data-topic="${i}" data-kind="paper">出卷</button>
      <button data-topic="${i}" data-kind="task" title="加入今日任务" aria-label="加入今日任务">${glyph('plus',16)}</button>` :
      '<a href="#/english">英语练习</a>'}</div></div>`).join('');
  const tools = `<div class="home-tools">${jumps.map(([id,title]) =>
    `<a href="#/${id}">${glyph(id,19)}${title}</a>`).join('')}</div>`;
  main.innerHTML = `<div class="study-home">
    <div class="home-title">
      <h1>${hello}${nickname}<span class="weather">${glyph('sun',25)}</span></h1>
      <div>${glyph('plan',17)}${esc(date)}</div>
    </div>
    <div class="home-grid">
      <section class="focus-panel" id="focus-panel" aria-live="polite">
        <div class="focus-copy"><span class="eyebrow">今日推荐</span><h2>正在整理学习安排…</h2></div>
      </section>
      <section class="home-panel goal-panel">
        <div class="home-section"><h2>今日目标</h2><a href="#/points">任务积分 ${glyph('right',14)}</a></div>
        <div class="goal-body">
          <div class="progress-dial" style="--progress:${pct}%" aria-label="今日获得 ${pts.today} 积分，目标 ${pts.goal}">
            <div><strong>${pts.goal ? pct+'%' : pts.today}</strong><small>${pts.goal ? '目标进度' : '今日积分'}</small></div>
          </div>
          <div class="goal-stats"><div><small>今日积分</small><b>${pts.today}<span>${pts.goal ? ' / '+pts.goal : ''}</span></b></div>
            <div><small>连续达标</small><b>${pts.streak}<span> 天</span></b></div></div>
        </div>
        <a class="balance-row" href="#/points">${glyph('star',16)}可用积分 <b>${pts.balance}</b>${glyph('right',14)}</a>
      </section>
      <section class="home-panel agenda">
        <div class="home-section"><h2>学习安排</h2><a href="#/plan">学习计划 ${glyph('right',14)}</a></div>
        <div id="agenda-list" aria-live="polite"><div class="muted">正在读取学习记录…</div></div>
      </section>
      <section class="home-panel week-panel">
        <div class="home-section"><h2>近七日积分</h2><span class="quiet">共 <b>${sum}</b> 分</span></div>
        <div class="week-chart" aria-label="最近七天获得的积分">${week.map((v,i) => {
          const day = i === 6 ? '今天' : '周'+'日一二三四五六'[new Date(v.date+'T12:00:00').getDay()];
          return `<div class="week-day" title="${v.date} · ${v.points} 分">
            <div class="track"><i style="height:${100*v.points/peak}%"><b>${v.points}</b></i></div><span>${day}</span></div>`;
        }).join('')}</div>
        <button id="weekly-btn">${glyph('trend',17)} 查看学习周报 ${glyph('right',14)}</button>
      </section>
      <section class="home-panel report-panel" id="weekly-result" hidden></section>
      <section class="home-panel topics-panel">
        <div class="home-section"><h2>${weak.length ? '待巩固考点' : '知识点掌握度'}</h2><a href="#/kg">知识图谱 ${glyph('right',14)}</a></div>
        ${topicRows ? `<div class="topics">${topicRows}</div>` : `<div class="empty-topics">
          <div class="topic-mark">${glyph('kg',34)}</div><b>还没有诊断记录</b>
          <p>完成一次诊断，看看哪些知识点需要多练。</p><a href="#/paper">选择科目 ${glyph('arrow',16)}</a></div>`}
      </section>
      <section class="home-panel radar-panel">
        <div class="home-section"><h2>知识雷达</h2>
          <select id="home-subject" aria-label="雷达图科目">${Object.entries(subjects).map(([k,v]) => `<option value="${esc(k)}">${esc(v)}</option>`).join('')}</select>
        </div>
        <div id="radar-box" aria-live="polite"></div>
        <div class="radar-caption">灰点为未诊断，红点为掌握度低于 40%</div>
      </section>
      <section class="home-panel activity-panel">
        <div class="home-section"><h2>近期动态</h2></div>
        <div class="activity">${d.history.map(h => `<div><span>${esc(recent[h.type] || h.type)}</span><span>${esc(eventText(h))}</span><time>${fmtTime(h.ts)}</time></div>`).join('') || '<p class="muted">问答、测验和批改记录会出现在这里。</p>'}</div>
      </section>
      <section class="home-panel summary-panel">
        <div class="home-section"><h2>累计学习</h2><a href="#/growth">学习画像 ${glyph('right',14)}</a></div>
        <div class="overview">${[[s.kp_count,'知识点'],[s.stats.qa,'AI 问答'],[s.stats.graded,'批改'],[s.stats.quiz_done,'词汇测验'],[s.stats.papers_done,'诊断卷'],[s.stats.notes,'讲义']].map(([v,k])=>`<div><b>${v || 0}</b><small>${k}</small></div>`).join('')}</div>
        ${Object.entries(s.avg_by_subject).map(([k,v])=>`<div class="subject-avg">${esc(subjects[k] || '英语')}<span>${v}%</span></div>`).join('')}
        <details><summary>学习偏好 ${mem.preferences.length} 条 · 反馈 ${mem.feedback.length} 条</summary><div class="md">${md(mem.strategy || '还没有生成学习策略。')}</div></details>
      </section>
    </div>
    <footer>知源学伴 · v2.0.0 <button id="home-help">新手引导</button></footer>
  </div>`;

  function handoff(w, kind) {
    state.handoff[kind+'Kps'] = [w.id];
    state.handoff[kind+'Subject'] = w.subject;
    location.hash = '#/'+kind;
  }
  main.querySelectorAll('[data-topic]').forEach(b => b.onclick = async () => {
    const w = topics[+b.dataset.topic];
    if (b.dataset.kind !== 'task') return handoff(w,b.dataset.kind);
    b.disabled = true;
    try {
      await api('points/task',{method:'POST',body:{sid,title:'复习「'+w.name+'」',cat:'学习',pri:1,pts:10,
        repeat:'day',dueT:'21:00',source:'zy:kp:'+w.subject+':'+w.id}});
      if (active()) { b.textContent='已加入'; toast('已加入今日任务'); }
    } catch (e) { if (active()) { b.disabled=false; toast(e.message,true); } }
  });
  $('#home-help').onclick = () => startTour(0);
  const weekly = $('#weekly-btn'), result = $('#weekly-result');
  weekly.onclick = async () => {
    if (!result.hidden) { result.hidden = true; weekly.innerHTML = '查看学习周报 '+glyph('right',14); return; }
    result.hidden = false;
    result.innerHTML = '<span class="muted">正在汇总近七天的记录…</span>';
    weekly.disabled = true;
    try {
      const r = await api('weekly',{query:{sid}});
      if (!active()) return;
      result.innerHTML = `<div class="home-section"><h2>学习周报</h2><span class="quiet">${r.offline ? '离线统计' : 'AI 生成'}</span></div>
        <div class="md">${md(r.report)}</div><div class="muted">本周新增错题 ${r.metrics.wrongNew} 道 · 解决 ${r.metrics.wrongResolved} 道 · 待解决 ${r.metrics.wrongOpen} 道</div>`;
      result.scrollIntoView({block:'nearest'});
    } catch (e) { result.textContent = e.message; }
    finally { weekly.disabled = false; weekly.textContent = '收起学习周报'; }
  };
  const radar = $('#home-subject'), chart = $('#radar-box');
  const stored = sessionStorage.getItem('zy_radar_subject');
  radar.value = subjects[stored] ? stored : weak[0]?.subject || 'linear_algebra';
  async function loadRadar() {
    const value = radar.value;
    chart.textContent = '正在读取考点…';
    try {
      const kg = await read('knowledge',{subject:value});
      if (active() && radar.value === value) chart.innerHTML = radarSVG(kg.kps.map(k=>k.name), kg.kps.map(k=>k.score),340);
    } catch (e) { if (active() && radar.value === value) chart.textContent = '暂时无法读取，请切换科目重试'; }
  }
  radar.onchange = () => { sessionStorage.setItem('zy_radar_subject',radar.value); loadRadar(); };
  loadRadar();

  const [p,r] = await Promise.all([planLoad,reviewLoad]);
  if (!active()) return;
  const due = r?.due_n || 0;
  const next = p?.today_day;
  const focus = $('#focus-panel');
  const target = weak[0];
  let title, caption, action, href;
  if (due) {
    title = `今天有 ${due} 道错题待复习`;
    caption = '从「'+(r.items[0]?.kp_name || '错题本')+'」开始，检验上次的学习成果。';
    action = '开始复习'; href = '#/wrongbook/due';
  } else if (next) {
    title = p.today_title;
    caption = `${p.subject_name} · 第 ${next} 天${p.minutes ? ' · 预计 '+p.minutes+' 分钟' : ''}`;
    action = '继续学习'; href = '#/plan';
  } else if (target) {
    title = '巩固「'+target.name+'」';
    caption = `${subject(target)} · 当前掌握度 ${target.score}%，先回顾讲义再做题。`;
    action = '复习考点';
  } else {
    title = '从 3 道小题开始';
    caption = '做一次小测，找到需要巩固的考点。';
    action = '开始小测';
  }
  focus.innerHTML = `<div class="focus-copy">
    <span class="eyebrow">${glyph('target',17)} 今日推荐</span><h2>${esc(title)}</h2>
    <p>${esc(caption)}</p><div class="focus-controls">
      ${!href && !target ? '<select id="quick-subject" aria-label="小测科目"><option value="linear_algebra">线性代数</option><option value="calculus">数学分析</option></select>' : ''}
      <button id="start-focus">${action} ${glyph('arrow',18)}</button>
    </div></div>`;
  $('#start-focus').onclick = async e => {
    if (href) { location.hash = href; return; }
    if (target) { handoff(target,'notes'); return; }
    const button = e.currentTarget, picker = $('#quick-subject');
    button.disabled = picker.disabled = true;
    try {
      const draft = await api('bank/compose',{method:'POST',body:{sid,subject:picker.value,counts:{choice:3},title:'今日三题小测'}});
      if (!active()) return;
      if (draft.total_n !== 3) throw new Error('本科目选择题不足 3 道，请切换科目或在题库补充题目。');
      const paper = await api('bank/to_paper',{method:'POST',body:{sid,draft}});
      if (active()) location.hash = '#/paper/'+paper.paper_id;
    } catch (err) { if (active()) toast(err.message,true); }
    finally { button.disabled = picker.disabled = false; }
  };
  function row(icon,title,description,url,tag) {
    return `<a class="agenda-row" href="${url}"><span class="agenda-icon ${icon}">${glyph(icon,21)}</span>
      <div><b>${esc(title)}</b><small>${esc(description)}</small></div>
      ${tag ? `<span class="agenda-tag">${esc(tag)}</span>` : ''}${glyph('right',16)}</a>`;
  }
  $('#agenda-list').innerHTML =
    row('replay','错题复习',!r ? '打开错题本查看进度' : due ? [...new Set(r.items.map(x=>x.kp_name))].slice(0,2).join(' · ') : '暂无到期错题，可自由重练',due ? '#/wrongbook/due' : '#/wrongbook',due ? due+' 道到期' : '') +
    row('plan',next ? p.today_title : p ? '学习计划已完成' : p === null ? '制定学习计划' : '查看学习计划',
        p ? `${p.subject_name} · 已完成 ${p.done_n}/${p.total_n} 天` : '按目标与可用时间安排每天的进度','#/plan',next ? '第 '+next+' 天' : '') +
    row('notes',target ? target.name : '知识图谱',target ? `${subject(target)} · 掌握度 ${target.score}%` : '查看各科考点和前置知识',target ? '#/notes' : '#/kg',target ? '看讲义' : '') + tools;
  coachLoad.then(c => {
    if (!active() || !c) return;
    const exam = c.left === 0 ? ' · 今天考试' : c.left > 0 ? ' · 距考试 '+c.left+' 天' : '';
    $('#agenda-list').insertAdjacentHTML('afterbegin',row('coach','学习私教',subjects[c.subject]+exam,'#/coach',
      c.done === c.total ? '已完成' : c.done+'/'+c.total+' 题'));
  });
  if (target) $('#agenda-list a[href="#/notes"]').onclick = e => {e.preventDefault();handoff(target,'notes');};
  if (p?.pace_warning) $('#agenda-list').insertAdjacentHTML('beforeend', `<p class="muted">${esc(p.pace_warning)}</p>`);
}
