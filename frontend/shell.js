'use strict';

const ICONS = {
  courses:'M3 5h7v15H3zM6 9h1m-1 7h1M12 5l5-1 4 15-5 1z',
  growth:'M3 20V5m0 15h18M7 16v-4m5 4V9m5 7V6M7 8l5-4 5-1',
  coach:'M2 9l10-5 10 5-10 5L2 9Zm4 2v6q6 5 12 0v-6m4-2v7',
  dashboard:'M3 4h7v7H3zM14 4h7v4h-7zM3 15h7v5H3zM14 12h7v8h-7z',
  plan:'M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM7 3v4m10-4v4M3 10h18M7 14h2m3 0h2m3 0h.1M7 17h2',
  points:'M8 3h8v7a4 4 0 0 1-8 0ZM8 5H3q0 6 5 6M16 5h5q0 6-5 6M12 14v5M7 21h10M9 19h6',
  qa:'M13 3H6a3 3 0 0 0-3 3v15l5-4h10a3 3 0 0 0 3-3v-3M17 2l1.3 3.7L22 7l-3.7 1.3L17 12l-1.3-3.7L12 7l3.7-1.3ZM7 12h4',
  external:'M10 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-5M14 3h7v7M21 3 10 14',
  english:'M3 21l1-5L17 3a2.83 2.83 0 0 1 4 4L8 20ZM14 6l4 4M12 21h9',
  vocab:'M3 7h13v14H3zM7 3h13v14M6 17l3.5-7 3.5 7M7 15h5',
  paper:'M15 3h3q2 0 2 2v14q0 2-2 2H6q-2 0-2-2V5q0-2 2-2h3M9 2h6v4H9zM8 11l1 1 2-2m-3 6 1 1 2-2m2-4h3m-3 5h3',
  bank:'M2 7l10-5 10 5-10 5ZM2 12l10 5 10-5M2 17l10 5 10-5',
  wrongbook:'M5 2h14v20H5zM3 7h4m-4 5h4m-4 5h4M10 8l6 6m0-6-6 6',
  notes:'M12 6Q7 3 2 4v15q5-1 10 2 5-3 10-2V4q-5-1-10 2v15',
  kg:'M15 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM8 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0Zm14 0a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM10 8l-4 7m8-7 4 7M8 18h8',
  materials:'M3 5q0-2 2-2h5l3 3h6q2 0 2 2v10q0 2-2 2H5q-2 0-2-2ZM3 10h18',
  memory:'M4 3h16v18H4zM8 3v18m4-13h4m-4 4h3',
  admin:'M12 2 3 6v6q0 6 9 10 9-4 9-10V6ZM8 12l3 3 5-6',
  settings:'M3 6h7m4 0h7M3 18h12m4 0h2M3 12h2m4 0h12M10 4h4v4h-4zM5 10h4v4H5zM15 16h4v4h-4z',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM9 9a3 3 0 1 1 4 2.83Q12 12 12 14m0 3h.1',
  arrow:'M4 12h16m-7-7 7 7-7 7', right:'M9 5l7 7-7 7', close:'m5 5 14 14M5 19 19 5',
  menu:'M3 6h18M3 12h18M3 18h18',
  target:'M21 12a9 9 0 1 1-9-9m5 9a5 5 0 1 1-5-5m0 5L22 2m-1 4h-4V2',
  fire:'M12 2c4 6-1 8 3 10q3-1 3-5c8 12-6 20-12 12Q0 13 8 7q0 6 2 4c2-2-1-5 2-9Z',
  trend:'M3 18 10 11l4 4 7-9m-6 0h6v6',
  replay:'M3 11a9 9 0 1 1 2 7M3 5v6h6M12 7v5l3 2',
  star:'M12 2l3 7 7 1-5 5 1 7-6-4-6 4 1-7-5-5 7-1Z',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0ZM12 1v2m0 18v2M1 12h2m18 0h2M4 4l1.5 1.5m13 13L20 20M4 20l1.5-1.5m13-13L20 4',
  plus:'M12 5v14M5 12h14'
};
function glyph(key, size = 19) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${ICONS[key]}"/></svg>`;
}

const GROUPS = [
  ['今日学习', ['dashboard','courses','coach','plan','points']],
  ['AI 助手', ['qa','english','external']],
  ['练习中心', ['paper','bank','vocab']],
  ['复习巩固', ['wrongbook','notes','kg']],
  ['个人中心', ['growth','materials','memory','admin']]
];
const MOBILE = matchMedia('(max-width: 820px)');
function renderNav(view) {
  const active = view === 'report' ? 'paper' : view;
  const labels = Object.fromEntries(navItems().map(n => [n.id, n.label]));
  function link(id, label = labels[id]) {
    if (!label) return '';
    return `<a href="#/${id}" ${active === id ? 'class="active" aria-current="page"' : ''}>${glyph(id)}<span>${esc(label)}</span></a>`;
  }
  $('#nav').innerHTML = GROUPS.map(([name, ids]) =>
    `<div class="nav-set"><h2>${name}</h2>${ids.map(id => link(id)).join('')}</div>`).join('');
  $('#mobile-tabs').innerHTML = [['dashboard','今天'],['qa','问答'],['paper','诊断'],['wrongbook','错题'],['plan','计划']]
    .map(([id, name]) => link(id, name)).join('');
  const selected = $('#nav .active');
  if (selected && !MOBILE.matches) selected.scrollIntoView({block:'nearest'});
}
function setMenu(open) {
  const shown = open && MOBILE.matches;
  const wasOpen = document.body.classList.contains('menu-shown');
  document.body.classList.toggle('menu-shown',shown);
  $('#scrim').hidden = !shown;
  $('#menu-open').setAttribute('aria-expanded',String(shown));
  for (const sel of ['#main','#mobile-top','#mobile-tabs']) $(sel).inert = shown;
  $('#sidebar').inert = MOBILE.matches && !shown;
  if (shown) $('#menu-close').focus();
  else if (wasOpen && MOBILE.matches) $('#menu-open').focus();
}
function initShell() {
  const mark = `<svg aria-hidden="true" viewBox="0 0 36 36" width="34" height="34">
    <rect width="36" height="36" rx="11" fill="#106e63"/>
    <path fill="#fff" d="M6 11q5 0 10.5 4v13Q11 24 6 24ZM30 11q-5 0-10.5 4v13Q25 24 30 24Z"/>
    <path fill="#f9cf75" d="M18 4q1 5 6 5-5 1-6 5-1-4-6-5 5 0 6-5Z"/></svg>`;
  document.querySelectorAll('.wordmark').forEach(el => el.insertAdjacentHTML('afterbegin',mark));
  $('#menu-open').innerHTML = glyph('menu',22);
  $('#menu-close').innerHTML = glyph('close',22);
  $('#mobile-settings').innerHTML = glyph('settings',21);
  $('#btn-settings').insertAdjacentHTML('afterbegin',glyph('settings',16));
  $('#btn-tour').insertAdjacentHTML('afterbegin',glyph('help',16));
  $('#menu-open').onclick = () => setMenu(true);
  $('#menu-close').onclick = $('#scrim').onclick = () => setMenu(false);
  $('#sidebar').addEventListener('click', e => {
    if (e.target.closest('a, #btn-settings, #llm-badge, #btn-tour')) setMenu(false);
  }, true);
  $('#mobile-settings').onclick = () => $('#btn-settings').click();
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && document.body.classList.contains('menu-shown')) setMenu(false);
  });
  MOBILE.addEventListener('change', () => setMenu(false));
  setMenu(false);
}
