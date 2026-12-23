'use strict';

function studyRead(sid, action, fields = {}) {
  return api('learning',{query:{sid, action, ...fields}});
}
function studyWrite(sid, action, fields) {
  return api('learning',{method:'POST',body:{sid,action,...fields}});
}

// 其他设备已更新时，保留当前页面未提交的选择和正在阅读的位置。
let stopStudyWatch;
function watchStudy(root, revision, coachOnly=false) {
  stopStudyWatch?.();
  const sid=state.sid, stamp=routeSeq;
  const alive=()=>root.isConnected && sid===state.sid && stamp===routeSeq;
  const compact=matchMedia('(max-width:720px)');
  const index=root.querySelector('.lr-index');
  if(index) compact.onchange=()=>{ index.open=!compact.matches; };
  let busy=false;
  const check=async()=>{
    if (!alive()) return stop();
    if (busy || document.hidden || root.inert || root.querySelector('.lr-new')) return;
    busy=true;
    try {
      const now=await studyRead(sid,'version');
      if (!alive() || root.inert) return;
      const status=root.querySelector('.lr-status');
      if (status && status.dataset.restore) status.textContent=status.dataset.restore;
      const version=coachOnly ? now.revision.split('.')[1] : now.revision;
      if (version!==revision) {
        if ($('#growth-chart') && !$('#lr-sync')?.open) {
          stop();
          await route();
          return;
        }
        const notice=document.createElement('button');
        notice.className='lr-new';
        notice.textContent='学习进度已更新，点击载入';
        notice.onclick=()=>route();
        root.prepend(notice);
        stop();
      }
    } catch(e) {
      const status=root.querySelector('.lr-status');
      if (alive() && status) {
        status.dataset.restore ||= status.textContent;
        status.textContent='暂时无法同步，稍后自动重试';
      }
    } finally { busy=false; }
  };
  const timer=setInterval(check,15000);
  function stop() {
    clearInterval(timer);
    compact.onchange=null;
    document.removeEventListener('visibilitychange',check);
    window.removeEventListener('focus',check);
  }
  stopStudyWatch=stop;
  document.addEventListener('visibilitychange',check);
  window.addEventListener('focus',check);
}

function studySelect(subject,all=false) {
  return `<select aria-label="选择科目" id="lr-subject">${all?'<option value="">全部学科</option>':''}
    ${Object.entries(state.boot.subjects).map(([id,name])=>`<option value="${esc(id)}" ${id===subject?'selected':''}>${esc(name)}</option>`).join('')}</select>`;
}

async function renderCourses(arg='') {
  const sid=state.sid, stamp=routeSeq;
  const [subject,kid='']=arg.split('-');
  const d=await studyRead(sid,'course',{subject:subject||'linear_algebra',kid});
  if (stamp!==routeSeq || sid!==state.sid) return;
  const l=d.lesson, s=esc(d.subject), path='#/courses/'+s+'-';
  const next=l.next?`<a class="lr-primary" href="${path}${esc(l.next)}">下一节 ${glyph('arrow',16)}</a>`:
    `<a class="lr-primary" href="#/growth/${s}">查看学习画像</a>`;
  const unit=d.units.find(u=>u.items.some(t=>t.kid===l.kid));
  const list=d.units.map((u,i)=>`<details open><summary><span>0${i+1}</span> ${esc(u.title)}</summary>
    ${u.items.map(t=>`<a href="${path}${esc(t.kid)}" ${t.kid===l.kid?'aria-current="step"':''}>
      <i class="${t.done?'passed':''}">${t.done?'✓':''}</i> ${esc(t.name)}</a>`).join('')}</details>`).join('');
  $('#main').innerHTML=`<div class="lr-page">
    <header><h1>课程中心</h1>${studySelect(d.subject)}<a href="#/growth/${s}">${glyph('growth',17)} 学习画像</a></header>
    <div class="lr-course">
      <aside class="home-panel">
        <div class="home-section"><h2>${esc(state.boot.subjects[d.subject])}</h2><b>${d.completed} / ${d.total} 课</b></div>
        <progress value="${d.completed}" max="${d.total}" aria-label="已学课时"></progress>
        <details class="lr-index" ${innerWidth>720?'open':''}><summary>课程目录 · 3 个单元</summary>${list}</details>
      </aside>
      <article>
        <div class="lr-title">
          <small>${esc(unit.title)}　/　第 ${l.number} 课${l.done?'　✓ 已通过':''}</small>
          <h2>${esc(l.name)}</h2><p>${esc(l.description)}</p>
        </div>
        ${l.prereqs.length?`<div class="lr-before">建议先学　${l.prereqs.map(p=>`<a href="${path}${esc(p.id)}">${esc(p.name)}</a>`).join('　')}</div>`:''}
        <section class="home-panel">
          <h3>${glyph('notes')} 课上要点</h3>
          <ol>${l.points.map(p=>`<li>${esc(p)}</li>`).join('')}</ol>
          ${l.mistakes.length?`<div class="lr-tip"><b>易错提醒</b>　${esc(l.mistakes[0])}</div>`:''}
          <h3>${glyph('paper')} 例题讲解</h3>
          ${l.examples.map((p,i)=>`<details class="lr-example"><summary>${i+1}. ${esc(p.q)}</summary><p>${esc(p.a)}</p></details>`).join('')}
        </section>
        <section class="home-panel" id="lr-check">
          <h3>${glyph('target')} 随堂测验</h3>
          ${l.done?`<p>本课已通过，可回顾例题或进入私教练习。</p>${next}`:
            `<form><p>${esc(l.stem)}</p>
              ${l.options.map((o,i)=>`<label><input type="radio" required name="choice" value="${i}">${esc(o)}</label>`).join('')}
              <button class="lr-primary">提交答案</button></form>`}
          <div role="status" id="lr-result"></div>
          <a class="lr-coach" href="#/coach/${s}">去学习私教练习本学科 ${glyph('right',14)}</a>
        </section>
      </article>
    </div>
  </div>`;
  const root=$('.lr-page');
  watchStudy(root,d.revision);
  $('#lr-subject').onchange=e=>location.hash='#/courses/'+e.target.value;
  const form=$('#lr-check form');
  if (form) form.onsubmit=async e=>{
    e.preventDefault();
    const button=form.querySelector('button'), choice=Number(form.elements.choice.value);
    if (button.disabled) return;
    button.disabled=true;
    form.querySelectorAll('input').forEach(el=>el.disabled=true);
    try {
      const r=await studyWrite(sid,'submit',{subject:d.subject,kid:l.kid,attempts:l.attempts,choice});
      if (!root.isConnected || sid!==state.sid || stamp!==routeSeq) return;
      const result=$('#lr-result');
      button.remove();
      result.innerHTML=`<div class="lr-tip"><b>${r.correct?'回答正确，本课已通过':'已收进错题本'}</b><p>正确答案　${esc(r.answer)}</p>${esc(r.note)}</div>
        ${r.correct?next:'<button class="lr-primary" id="lr-again">换一题再试</button>'}`;
      if (r.correct) {
        $('.lr-index [aria-current] i').classList.add('passed');
        $('.lr-index [aria-current] i').textContent='✓';
        $('.lr-course progress').value=d.completed+1;
        $('.lr-course aside b').textContent=(d.completed+1)+' / '+d.total+' 课';
        $('.lr-title small').textContent+='　✓ 已通过';
      } else $('#lr-again').onclick=async()=>{
        await route();
        $('#lr-check')?.scrollIntoView({block:'center'});
      };
      watchStudy(root,r.revision);
      result.scrollIntoView({block:'nearest'});
    } catch(e) {
      if (root.isConnected) {
        button.disabled=false;
        form.querySelectorAll('input').forEach(el=>el.disabled=false);
        toast(e.message,true);
        if(e.message.includes('已更新')) route();
      }
    }
  };
}

async function renderGrowth(arg='') {
  const sid=state.sid, stamp=routeSeq;
  const [subject,span='30']=arg.split('-');
  const d=await studyRead(sid,'overview',{subject,span});
  if (stamp!==routeSeq || sid!==state.sid) return;
  const days=d.days, total=days.reduce((n,v)=>n+v.total,0), right=days.reduce((n,v)=>n+v.right,0);
  const active=days.filter(v=>v.total);
  const peak=Math.max(...days.map(v=>v.total),1);
  const routeTo=(s,n)=>'#/growth/'+s+'-'+n;
  const focus=d.topics.filter(t=>t.wrong || t.total>t.right || (t.mastery!=null && t.mastery<70));
  const courses=d.courses.filter(c=>!subject || c.subject===subject);
  const short=day=>day.slice(5).replace('-','/');
  const name=s=>esc(state.boot.subjects[s]);
  const recommendation=focus[0] || courses.find(c=>c.next);
  const link=recommendation?'#/courses/'+esc(recommendation.subject)+'-'+esc(recommendation.kid||recommendation.next):'#/coach/'+esc(subject);
  const suggested=focus.length?'回顾「'+esc(focus[0].name)+'」':recommendation?'继续学习'+name(recommendation.subject):'进入私教练习';
  $('#main').innerHTML=`<div class="lr-page">
    <header><h1>学习画像</h1>${studySelect(subject,true)}
      <button id="lr-open">${glyph('replay',16)} 多设备同步</button></header>
    <section class="home-panel lr-trend">
      <div class="home-section"><h2>作答趋势</h2><div class="lr-period">
        ${[7,30,90].map(n=>`<a href="${routeTo(esc(subject),n)}" ${String(n)===span?'aria-current="true"':''}>${n} 天</a>`).join('')}</div></div>
      <div class="lr-numbers">
        ${[['学习天数',active.length],['答题总数',total],['答对题数',right],['正确率',total?Math.round(100*right/total)+'%':'—']].map(([title,v])=>`<div>${title}<b>${v}</b></div>`).join('')}
      </div>
      <div id="growth-chart" class="lr-days-${days.length}">${days.map((v,i)=>`<button data-day="${i}" title="${v.day} · 答对 ${v.right}/${v.total} 题">
        <i style="height:${100*(v.total-v.right)/peak}%"></i><i style="height:${100*v.right/peak}%"></i></button>`).join('')}</div>
      <div class="lr-axis"><span>${short(days[0].day)}</span><span id="lr-day" aria-live="polite"></span><span>今天</span></div>
      <div class="lr-legend"><span>答对</span><span>答错</span>统计随堂测验与私教已提交的题目</div>
    </section>
    <div class="lr-grid">
      <section class="home-panel"><div class="home-section"><h2>复习建议</h2><a href="#/wrongbook">错题本 ${glyph('right',14)}</a></div>
        <a class="lr-recommend" href="${link}"><small>${focus.length?'优先巩固':'下一步'}</small>
          <b>${suggested} ${glyph('arrow',19)}</b></a>
        ${focus.slice(0,5).map(t=>`<a class="lr-topic" href="#/courses/${esc(t.subject)}-${esc(t.kid)}"><div><b>${esc(t.name)}</b>
          <small>${name(t.subject)} · ${t.total?'答对 '+t.right+'/'+t.total+' 题':'区间内暂无作答'}${t.wrong?' · 有待复习错题':''}</small></div>
          <strong>${t.mastery==null?'待测':t.mastery+'%'}</strong></a>`).join('') || '<p>近期没有发现需要优先巩固的考点。完成测验后，这里会更新建议。</p>'}
        <small>右侧百分比为当前档案的累计掌握度，随时间范围变化的是作答统计。</small>
      </section>
      <section class="home-panel"><div class="home-section"><h2>累计课程进度</h2><a href="#/courses/${esc(subject)}">课程中心 ${glyph('right',14)}</a></div>
        ${courses.map(c=>`<a class="lr-track" href="#/courses/${esc(c.subject)}"><b>${name(c.subject)}</b><span>${c.done} / ${c.total} 课</span>
          <progress value="${c.done}" max="${c.total}" aria-label="${name(c.subject)}"></progress></a>`).join('')}
        <p class="lr-status">${state.boot.auth?'账号模式 · 自动检查同一服务的学习进度':'本机档案 · 可通过进度文件与其他设备合并'}</p>
      </section>
    </div>
    <dialog id="lr-sync" aria-labelledby="lr-sync-title">
      <div class="home-section"><h2 id="lr-sync-title">多设备同步</h2><button aria-label="关闭" id="lr-close">${glyph('close')}</button></div>
      <p>${state.boot.auth?'在另一台设备打开同一服务地址，登录相同账号即可接续课程和私教练习。当前页面每 15 秒检查一次更新。':'桌面版仅在本机运行。导出进度文件，传到另一台设备，再选择目标档案导入。两边都有新进度时，合并后再导回原设备。'}</p>
      <div class="lr-tip">文件包含作答日期、考点、练习类型和对错。合并会更新课程进度与画像统计，保留已有记录。积分、掌握度、错题本和未提交的题目不随文件迁移。</div>
      <div class="lr-buttons"><button id="lr-export">导出进度</button><button class="lr-primary" id="lr-import">选择进度文件</button></div>
      <input type="file" accept=".json" id="lr-file" hidden><div role="status" id="lr-preview"></div>
    </dialog>
  </div>`;
  const root=$('.lr-page');
  watchStudy(root,d.revision);
  $('#lr-subject').onchange=e=>location.hash=routeTo(e.target.value,span);
  const show=v=>$('#lr-day').textContent=v?short(v.day)+' · 答对 '+v.right+'/'+v.total+' 题':'暂无作答';
  show(active.at(-1));
  root.querySelectorAll('[data-day]').forEach(b=>b.onfocus=b.onpointerenter=b.onclick=()=>show(days[+b.dataset.day]));
  const dialog=$('#lr-sync'), file=$('#lr-file'), preview=$('#lr-preview');
  const valid=()=>root.isConnected && state.sid===sid && stamp===routeSeq;
  $('#lr-open').onclick=()=>dialog.showModal();
  $('#lr-close').onclick=()=>dialog.close();
  $('#lr-export').onclick=async()=>{
    try {
      const data=await studyRead(sid,'export');
      if (!valid()) return;
      const el=document.createElement('a');
      el.download='知源进度-'+days.at(-1).day+'.json';
      el.href=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}));
      el.click();
      setTimeout(()=>URL.revokeObjectURL(el.href),30000);
    } catch(e) {preview.textContent=e.message;}
  };
  $('#lr-import').onclick=()=>file.click();
  file.onchange=async()=>{
    const f=file.files[0];
    if (!f) return;
    file.value='';
    preview.textContent='正在检查文件…';
    const select=$('#lr-import');
    select.disabled=true;
    try {
      if (f.size>8*1024*1024) throw new Error('请选择小于 8 MB 的进度文件');
      const packet=JSON.parse(await f.text());
      if (!valid()) return;
      const summary=await studyWrite(sid,'preview',{packet});
      if (!valid()) return;
      const target=state.students.find(s=>s.id===sid)?.name || '当前档案';
      preview.innerHTML=`<p>合并到「${esc(target)}」将新增 ${summary.new} 条，跳过重复 ${summary.duplicates} 条。</p>`;
      if (summary.new) {
        const confirm=document.createElement('button');
        confirm.textContent='确认合并'; confirm.id='lr-merge';
        preview.append(confirm);
        confirm.onclick=async()=>{
          if(!valid()) return;
          confirm.disabled=select.disabled=true;
          try {
            const result=await studyWrite(sid,'merge',{packet});
            if(valid()){dialog.close();toast('合并完成，新增 '+result.new+' 条');route();}
          } catch(e){preview.textContent=e.message;select.disabled=false;}
        };
      }
    } catch(e) { preview.textContent=e instanceof SyntaxError?'无法读取文件，请重新选择':e.message; }
    finally {select.disabled=false;}
  };
}
