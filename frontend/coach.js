'use strict';

async function renderCoach(subject) {
  const sid = state.sid, revision = routeSeq, main = $('#main');
  const active = () => revision === routeSeq && state.sid === sid;
  const levels = ['基础', '进阶', '挑战'];
  const d = await api('coach',{query:{sid,subject:subject || ''}});
  if (!active()) return;
  paint(d);

  function paint(d) {
    const q = d.question, last = d.results.at(-1), finished = d.done === d.total;
    const phase = {regular:'日常训练',sprint:'考前冲刺',today:'考前热身',past:'日常训练'}[d.phase];
    const countdown = !d.exam ? '设置考试日期' : d.left < 0 ? '考试日期已过' :
      d.left === 0 ? '今天考试' : '距考试 '+d.left+' 天';
    const topic = d.path[0], name = state.boot.subjects[d.subject];
    const mode = d.phase === 'today' ? '今天只做三题，回顾重点，保持手感。' :
      d.phase === 'sprint' ? '优先练习错题和薄弱考点，最后两天减少题量。' :
      '先补齐前置知识，再根据答题表现调整难度。';
    const intro = !d.started ? '先练习「'+topic.name+'」' :
      finished ? '今日训练已完成' : '正在练习'+q.name;
    const right = d.results.filter(r=>r.correct).length;
    const earned = d.results.reduce((n,r)=>n+r.earned,0);
    const batches = [['热身',1,'找准起点'],[d.phase === 'sprint' ? '冲刺专练' : '考点专练',d.total-2,'随作答调节难度'],['验收',1,'检验学习效果']];
    let offset = 0;
    const tasks = batches.map(([title,n,tip],i)=>{
      const count = Math.max(0,Math.min(n,d.done-offset));
      const status = count === n ? 'complete' : offset === d.done || count ? 'now' : '';
      offset += n;
      return `<li class="${status}"><span>${count===n?'✓':i+1}</span><div><b>${title}</b><small>${tip}</small></div><strong>${count}/${n}</strong></li>`;
    }).join('');
    main.innerHTML = `<div class="private-coach">
      <div class="co-head"><h1>学习私教</h1>
        <select id="co-subject" aria-label="练习科目">${Object.entries(state.boot.subjects).map(([id,v])=>
          `<option value="${esc(id)}" ${id===d.subject?'selected':''}>${esc(v)}</option>`).join('')}</select>
        <button data-config aria-expanded="false">${glyph('settings',16)} 调整安排</button>
      </div>
      <form id="co-settings" class="home-panel" hidden>
        <label>每日可用时间（分钟）<input name="minutes" type="number" min="10" max="180" required value="${d.minutes}"></label>
        <label>考试日期（选填）<input name="exam" type="date" value="${esc(d.exam)}"></label>
        <button class="co-primary" type="submit">保存</button>
        ${d.custom?'<button type="button" data-act="reset">恢复默认</button>':''}
        <small>单独设置仅对${esc(name)}私教生效。默认沿用同科计划，无计划时按 20 分钟安排。${d.started?'本轮已开始，新题量和路径明天生效。':''}</small>
      </form>
      <section class="co-scenery">
        <div class="co-kicker">${esc(name)} <i></i> ${phase} <i></i> 每日 ${d.minutes} 分钟</div>
        <h2>${esc(intro)}</h2>
        <p>${finished ? `答对 ${right} / ${d.total} 题，获得 ${earned} 积分。${right<d.total?'错题已收进错题本。':'明天继续保持！'}` : mode}</p>
        <div class="co-actions">
          ${!d.started ? `<button class="co-start" data-act="start">开始练习 · ${d.total} 题 ${glyph('arrow',17)}</button>` : ''}
          <button class="co-exam" data-config aria-expanded="false">${glyph('plan',16)} ${countdown} ${glyph('right',13)}</button>
        </div>
      </section>
      <div class="co-layout">
        <div>
          ${q ? exercise(q,d.graded ? last : null) : finished ? recap() : ''}
          <section class="home-panel co-path">
            <div class="home-section"><h2>我的学习路径</h2><a href="#/growth/${esc(d.subject)}">学习画像 ${glyph('right',14)}</a></div>
            <a class="coach-link" href="#/courses/${esc(d.subject)}-${esc(q?.kid || topic.id)}">${glyph('courses',17)} 学习本课 · ${esc(q?.name || topic.name)} ${glyph('right',14)}</a>
            <small>按计划、错题和前置关系排序，点击考点可生成讲义。</small>
            <ol>${d.path.map((p,i)=>`<li ${i>3?'hidden':''}>
              <span>${String(i+1).padStart(2,'0')}</span>
              <div><button data-notes="${esc(p.id)}">${esc(p.name)}</button><small>${esc(p.reason)}</small></div>
              <strong>${p.score==null ? '待测' : p.score+'%'}</strong>${glyph('right',15)}</li>`).join('')}</ol>
            ${d.path.length > 4 ? `<button id="co-all">查看全部 ${d.path.length} 个考点</button>` : ''}
          </section>
        </div>
        <aside>
          <section class="home-panel co-tasks">
            <div class="home-section"><h2>今日任务</h2><strong>${d.done} / ${d.total} 题</strong></div>
            <progress value="${d.done}" max="${d.total}" aria-label="今日练习进度"></progress>
            <ol>${tasks}</ol>
            <a class="co-reward" href="#/points">${glyph('points',18)} ${d.done ? '本轮已获 '+earned+' 积分' : '答对每题可得 2 积分'} ${glyph('right',14)}</a>
          </section>
          <section class="home-panel co-method">
            <h3>${glyph('target',19)} 练习建议</h3>
            <p>${d.started ? (right < d.done ? '先看错题解析，再到错题本做一道变式题，检查是否掌握。' : '试着不看提示，先说出思路，再选出答案。') :
              ({'错题回顾':'你在这个考点还有未掌握的错题，先回顾解题思路。','补足基础':'先掌握这个前置考点，再练后面的难点。','薄弱考点':'这里的掌握度低于 70%，先把基础练稳。','今日计划':'先完成计划中的考点，再检查其他薄弱项。'}[topic.reason] || '先用一题了解当前水平。答对后提高难度，遇到困难就回到基础。')}</p>
            <a href="${right<d.done?'#/wrongbook':'#/plan'}">${right<d.done?'前往错题本':'查看学习计划'} ${glyph('right',14)}</a>
          </section>
        </aside>
      </div>
    </div>`;

    function exercise(q,r) {
      return `<section class="home-panel co-exercise" tabindex="-1">
        <div class="home-section"><h2>第 ${d.done+(r?0:1)} / ${d.total} 题</h2><strong>${levels[q.level]} · 单选</strong></div>
        <h3>${esc(q.stem)}</h3>
        ${q.hint && !r?`<details><summary>查看基础提示</summary><p>${esc(q.hint)}</p></details>`:''}
        <form id="co-answer">
          ${q.options.map((v,i)=>`<label class="${r?.answer===i?'good':r?.choice===i?'miss':''}">
            <input type="radio" name="choice" value="${i}" required ${r?'disabled':''} ${r?.choice===i?'checked':''}>
            <b>${'ABCD'[i]}</b> ${esc(v)}${r?.answer===i?' ✓':''}</label>`).join('')}
          ${r ? '' : '<button class="co-primary" type="submit">提交答案</button>'}
        </form>
        ${r ? `<div class="co-feedback" role="status"><b>${r.correct?'答对了，+'+r.earned+' 积分':'正确选项为 '+ 'ABCD'[r.answer]+'，已加入错题本'}</b><p>${esc(r.explanation)}</p></div>
          <div class="co-actions"><button class="co-primary" data-act="next">${finished?'查看小结':'下一题 · '+levels[d.next_level]} ${glyph('arrow',16)}</button>
            <button data-act="explain">${glyph('qa',16)} AI 点拨</button></div>
          <div id="co-explanation" aria-live="polite"></div>` : ''}
      </section>`;
    }
    function recap() {
      return `<section class="home-panel co-exercise" tabindex="-1"><h2>本轮回顾</h2>
        ${d.results.map((r,i)=>`<details><summary>${i+1}. ${esc(r.name)} · ${r.correct?'答对':'需巩固'}</summary>
          <p>${esc(r.stem)}</p><p>你的选择　${esc(r.options[r.choice])}<br>参考答案　${esc(r.options[r.answer])}</p>${esc(r.explanation)}</details>`).join('')}
      </section>`;
    }

    const form = $('#co-settings');
    watchStudy($('.private-coach'),d.revision,true);
    $('#co-subject').onchange = e => { location.hash = '#/coach/'+e.target.value; };
    main.querySelectorAll('[data-config]').forEach(b=>b.onclick=()=>{
      form.hidden = !form.hidden;
      main.querySelectorAll('[data-config]').forEach(el=>el.setAttribute('aria-expanded',String(!form.hidden)));
      if (!form.hidden) form.elements.exam.focus();
    });
    form.onsubmit=e=>{
      e.preventDefault();
      act('settings',{exam:form.elements.exam.value,minutes:Number(form.elements.minutes.value)});
    };
    if ($('#co-answer')) $('#co-answer').onsubmit=e=>{
      e.preventDefault();
      act('answer',{choice:Number(e.target.elements.choice.value)});
    };
    main.querySelectorAll('[data-act]').forEach(b=>b.onclick=()=>act(b.dataset.act));
    main.querySelectorAll('[data-notes]').forEach(b=>b.onclick=()=>{
      state.handoff.notesSubject=d.subject;
      state.handoff.notesKps=[b.dataset.notes];
      location.hash='#/notes';
    });
    if ($('#co-all')) $('#co-all').onclick=e=>{
      const rows = main.querySelectorAll('.co-path li:nth-child(n+5)');
      rows.forEach(li=>li.hidden=!li.hidden);
      e.target.textContent=rows[0].hidden?'查看全部 '+d.path.length+' 个考点':'收起路径';
    };

    async function act(action,extra={}) {
      const panel = $('.private-coach');
      if (panel.inert) return;
      const explain = panel.querySelector('[data-act="explain"]');
      if (action==='explain') {
        explain.disabled=true;
        $('#co-explanation').textContent='正在生成点拨…';
      } else panel.inert = true;
      try {
        const next = await api('coach',{method:'POST',body:{sid,subject:d.subject,action,id:q?.id,...extra}});
        if (!active() || !panel.isConnected) return;
        if (action==='explain') {
          $('#co-explanation').innerHTML=`<b>${esc(next.source)}</b><p>${esc(next.text)}</p>`;
          return;
        }
        paint(next);
        if (action==='settings' || action==='reset') toast('学习安排已更新');
        else {
          const card = $('.co-exercise');
          card?.focus({preventScroll:true});
          ($('.co-feedback') || card)?.scrollIntoView({block:'nearest'});
        }
      } catch(e) {
        if (!active() || !panel.isConnected) return;
        if ($('#co-explanation')) $('#co-explanation').textContent='';
        toast(e.message,true);
        if (e.message.includes('练习已更新')) route();
      } finally {
        if (explain) explain.disabled=false;
        panel.inert=false;
      }
    }
  }
}
