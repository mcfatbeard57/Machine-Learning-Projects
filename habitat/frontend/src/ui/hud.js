import { api, token } from '../api.js';

// Plain-DOM HUD: streak chips, "what you're doing" card, the side panel and the room buttons.

const ICONS = {
  steps: '<svg viewBox="0 0 24 24" fill="currentColor"><ellipse cx="8" cy="7" rx="3" ry="4.5"/><ellipse cx="16" cy="13" rx="3" ry="4.5"/><rect x="5.6" y="12.5" width="4.8" height="2.6" rx="1.3"/><rect x="13.6" y="18.5" width="4.8" height="2.6" rx="1.3"/></svg>',
  sleep: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M15.5 3a8.5 8.5 0 1 0 5.5 14.9A9.5 9.5 0 0 1 15.5 3z"/></svg>',
  duolingo: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M4 4h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H10l-5 4v-4H4a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z"/></svg>',
  reading: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M2 5c3-1.5 6-1.5 9 .5v14c-3-2-6-2-9-.5zM22 5c-3-1.5-6-1.5-9 .5v14c3-2 6-2 9-.5z"/></svg>',
};
const COLORS = { steps: 'var(--steps)', sleep: 'var(--sleep)', duolingo: 'var(--duolingo)', reading: 'var(--reading)' };
const DOMAIN_COLORS = { ...COLORS, cross: 'var(--accent)' };
const ACTIVITIES = ['sleep', 'walk', 'workout', 'language', 'reading', 'vision', 'work', 'idle'];
const METRIC_HINT = {
  steps_avg: 'avg steps/day',
  steps_total: 'total steps',
  sleep_avg_hours: 'avg hours',
  sleep_nights_on_target: 'nights',
  duolingo_streak: 'days',
  reading_minutes: 'minutes',
  pages_read: 'pages',
  reading_days: 'days',
  manual: 'units',
};

const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);

function fmtValue(key, v) {
  if (v == null) return '-';
  if (key === 'sleep') return `${Math.floor(v)}h${String(Math.round((v % 1) * 60)).padStart(2, '0')}`;
  if (key === 'steps') return Number(v).toLocaleString();
  return `${Math.round(v)}`;
}

export class Hud {
  constructor(handlers) {
    this.h = handlers;
    this.tab = 'insights';
    this.state = null;
    document.querySelectorAll('.tab').forEach((b) =>
      b.addEventListener('click', () => {
        this.tab = b.dataset.tab;
        document.querySelectorAll('.tab').forEach((x) => x.classList.toggle('active', x === b));
        this.renderPanel();
      }),
    );
    window.addEventListener('resize', () => this.layout());
    if (window.innerWidth <= 820) {
      $('#panel').classList.add('collapsed'); // phones: start with the room visible
      $('#panel-toggle').textContent = '‹';
    }
    $('#panel-toggle').addEventListener('click', () => {
      const p = $('#panel');
      p.classList.toggle('collapsed');
      $('#panel-toggle').textContent = p.classList.contains('collapsed') ? '‹' : '›';
    });
  }

  toast(msg, ms = 3200) {
    const t = $('#toast');
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(this._toast);
    this._toast = setTimeout(() => (t.hidden = true), ms);
  }

  render(state) {
    this.state = state;
    $('#demo-badge').hidden = !state.demo;
    this.renderStreaks(state.streaks);
    this.renderNow(state.avatar);
    this.layout();
    // don't wipe a form you're halfway through typing into
    if (!$('#panel-body').contains(document.activeElement)) this.renderPanel();
  }

  // stack the "now" card and room buttons under however many rows the streak chips wrapped into
  layout() {
    const top = $('#hud-top').getBoundingClientRect().bottom + 10;
    $('#now-card').style.top = `${top}px`;
    if (window.innerWidth > 820) $('#rooms-nav').style.top = `${$('#now-card').getBoundingClientRect().bottom + 10}px`;
  }

  renderStreaks(streaks) {
    $('#streaks').innerHTML = ['steps', 'sleep', 'duolingo', 'reading']
      .map((k) => {
        const s = streaks[k];
        const pct = s.today_value == null ? 0 : Math.min(100, (100 * s.today_value) / s.target);
        const tag = s.done_today ? '<span class="tag ok">done</span>' : s.at_risk ? '<span class="tag risk">at risk</span>' : '';
        const todayLine = k === 'sleep' ? `last night ${fmtValue(k, s.today_value)}` : k === 'duolingo' ? (s.done_today ? 'lesson done today' : 'no lesson yet today') : `today ${fmtValue(k, s.today_value)} / ${fmtValue(k, s.target)}`;
        return `<div class="chip ${s.done_today ? 'done' : ''} ${s.at_risk ? 'risk' : ''}" style="--c:${COLORS[k]}" title="${esc(s.source ? `from ${s.source}` : 'not connected')}">
          <div class="row"><span style="color:${COLORS[k]}">${ICONS[k]}</span><span class="label">${s.label}</span>${tag}</div>
          <div class="row" style="margin-top:6px"><span class="num">${s.current}</span><span class="label">day${s.current === 1 ? '' : 's'} · best ${s.best}</span></div>
          <div class="sub">${todayLine}</div>
          <div class="bar"><i style="width:${s.done_today ? 100 : pct}%"></i></div>
        </div>`;
      })
      .join('');
  }

  renderNow(av) {
    const time = new Date(av.local_time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    $('#now-label').textContent = `${av.label} · ${av.room.replace(/^\w/, (c) => c.toUpperCase())}`;
    const src = av.source === 'schedule' ? 'from your schedule' : av.source === 'default' ? 'nothing scheduled' : `set by ${av.source}`;
    const next = av.next ? ` · next: ${av.next.activity} at ${new Date(av.next.at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}` : '';
    const mood = av.mood.tired ? ' · running on short sleep' : '';
    $('#now-meta').textContent = `${time} · ${src}${next}${mood}`;
  }

  renderRooms(rooms, activeRoom, viewing) {
    const nav = $('#rooms-nav');
    const items = [['follow', 'Follow me'], ['overview', 'Whole house'], ...rooms.map((r) => [r.id, r.name]), ['wallpaper', 'Book wallpaper']];
    nav.innerHTML = items.map(([id, name]) => `<button data-room="${id}" class="${viewing === id ? 'active' : ''} ${id === activeRoom ? 'here' : ''}">${esc(name)}</button>`).join('');
    nav.querySelectorAll('button').forEach((b) => b.addEventListener('click', () => this.h.onRoom(b.dataset.room)));
  }

  renderPanel() {
    if (!this.state) return;
    const body = $('#panel-body');
    const s = this.state;
    if (this.tab === 'insights') body.innerHTML = this._insights(s);
    else if (this.tab === 'vision') body.innerHTML = this._vision(s);
    else if (this.tab === 'reading') body.innerHTML = this._reading(s);
    else body.innerHTML = this._settings(s);
    this._wire(body);
  }

  _insights(s) {
    const f = s.insights.forecast || {};
    const fc = (w) => {
      const x = f[w];
      if (!x) return '';
      return `<div class="stat"><div class="k">${w.replace('w', ' weeks')} · ${esc(x.date)}</div><div class="v" style="font-size:14px;line-height:1.5">
        ${x.steps_avg ? `${(x.steps_avg / 1000).toFixed(1)}k steps/day<br>` : ''}${x.sleep_avg_hours ? `${x.sleep_avg_hours.toFixed(1)}h sleep<br>` : ''}${x.duolingo_streak ? `${x.duolingo_streak}-day streak<br>` : ''}+${x.pages_read} pages</div></div>`;
    };
    const cards = s.insights.cards
      .map((c) => `<div class="card ${c.tone}" style="--c:${DOMAIN_COLORS[c.domain] || 'var(--accent)'}"><h4><span class="dot"></span>${esc(c.title)}</h4><p>${esc(c.text)}</p></div>`)
      .join('');
    return `${s.demo ? '<div class="card warn"><p><b>Demo data.</b> These numbers are invented so you can see the room working. Connect your accounts in <b>Setup</b> and they disappear.</p></div>' : ''}
      <div class="card"><h4>If you keep this pace</h4><div class="grid2">${fc('6w')}${fc('8w')}</div></div>
      ${cards || '<div class="card"><p>No insights yet - connect a data source in Setup.</p></div>'}`;
  }

  _vision(s) {
    const goals = s.vision.goals
      .map((g) => {
        const pill = g.phase === 'harvest' ? '<span class="pill done">achieved</span>' : g.on_track ? '<span class="pill ok">on track</span>' : '<span class="pill behind">behind</span>';
        const val = g.value == null ? '-' : Number(g.value).toLocaleString(undefined, { maximumFractionDigits: g.value < 20 ? 1 : 0 });
        return `<div class="card goal" style="--c:${esc(g.color || '#ff8a3d')}">
          <div class="top"><span>${esc(g.title)}</span>${pill}</div>
          <div class="meter" title="fill = progress, white line = time elapsed"><div class="p" style="width:${Math.round(g.progress * 100)}%"></div><div class="t" style="left:${Math.round(g.time_fraction * 100)}%"></div></div>
          <div class="meta">${val} / ${Number(g.target).toLocaleString()} ${esc(g.unit)} · week ${Math.min(g.weeks_total, Math.floor(g.weeks_elapsed) + 1)} of ${g.weeks_total} · projected ${Math.round(g.projected_progress * 100)}% by ${esc(g.end)}</div>
          <div class="row-btns"><button class="btn small" data-del-goal="${esc(g.id)}">Remove</button></div>
        </div>`;
      })
      .join('');
    const metricOptions = Object.entries(s.vision.metrics).map(([k, label]) => `<option value="${k}">${esc(label)}</option>`).join('');
    return `<div class="card"><h4>${esc(s.vision.summary)}</h4><p>Fill shows progress; the white line is how much of the 6- or 8-week window has passed. Pictures on the 3D board gain colour as you progress.</p></div>
      ${goals}
      <div class="card"><h4>New goal</h4>
        <form class="inline" id="goal-form">
          <input type="text" name="title" placeholder="e.g. Read every night" required style="flex:1 1 100%">
          <select name="metric">${metricOptions}</select>
          <input type="number" name="target" placeholder="target" step="any" required style="width:90px">
          <select name="horizon_weeks"><option value="6">6 weeks</option><option value="8">8 weeks</option></select>
          <button class="btn primary">Add</button>
        </form>
      </div>`;
  }

  _reading(s) {
    const r = s.insights.reading;
    const max = Math.max(1, ...r.monthly.map((m) => m.pages));
    const bars = r.monthly.map((m) => `<i style="height:${Math.max(2, (m.pages / max) * 100)}%" title="${m.month}: ${Math.round(m.pages)} pages${m.speed_pph ? `, ${m.speed_pph} p/h` : ''}"></i>`).join('');
    const labels = r.monthly.map((m) => `<span>${new Date(`${m.month}-01T00:00:00`).toLocaleString(undefined, { month: 'narrow' })}</span>`).join('');
    const cur = r.current_book;
    const mom = r.momentum ? Math.round((r.momentum - 1) * 100) : null;
    return `<div class="card"><h4>Pages per month</h4><div class="bars">${bars}</div><div class="bars-x">${labels}</div></div>
      <div class="grid2">
        <div class="card stat"><div class="k">Usual pace</div><div class="v">${r.baseline_speed_pph ?? '-'} <span class="k">p/h</span></div></div>
        <div class="card stat"><div class="k">Latest month vs previous</div><div class="v ${mom == null ? '' : mom >= 0 ? 'ok-text' : 'warn-text'}">${mom == null ? '-' : `${mom >= 0 ? '+' : ''}${mom}%`}</div></div>
      </div>
      ${cur ? `<div class="card"><h4>Current book</h4><p><b>${esc(cur.title)}</b>${cur.author ? ` - ${esc(cur.author)}` : ''}<br>${Math.round(cur.pages)} pages read · ${Math.round(cur.minutes)} min</p></div>` : ''}
      <div class="card"><h4>The book wall</h4><p>Every book is a spine: thickness = pages you've read, height = how fast you read it. The whole wall grows or shrinks with each month's reading speed.</p>
      <div class="row-btns" style="margin-top:8px"><button class="btn primary" data-room-go="wallpaper">Open wallpaper mode</button></div></div>
      ${r.books.length ? `<div class="card"><h4>${r.books.length} books</h4><p>${r.books.slice(-8).reverse().map((b) => `${esc(b.title)} <span class="status">(${Math.round(b.pages)}p)</span>`).join('<br>')}</p></div>` : ''}`;
  }

  _settings(s) {
    const c = s.connections;
    const origin = window.location.origin;
    const t = token();
    const tq = t ? `?token=${encodeURIComponent(t)}` : '';
    const gh = c.google_health;
    const ghStatus = !gh.configured
      ? 'Add <code>GOOGLE_CLIENT_ID</code> / <code>GOOGLE_CLIENT_SECRET</code> to <code>.env</code> (README → Fitbit Air), then restart.'
      : gh.state === 'reauth_required'
        ? '<span class="warn-text">Google needs you to sign in again</span> (testing-mode apps expire every 7 days).'
        : gh.connected
          ? `<span class="ok-text">Connected.</span> Last sync ${gh.last_sync ? new Date(gh.last_sync).toLocaleString() : 'pending'}.`
          : 'Not connected yet.';
    const duo = c.duolingo;
    const voice = document.body.dataset.voice === 'on';
    return `<div class="card"><h4>Fitbit Air · Google Health</h4><p class="status">${ghStatus}</p>
        <div class="row-btns" style="margin-top:8px">${gh.configured ? `<a class="btn primary" href="/auth/google/start${tq}">${gh.connected ? 'Reconnect' : 'Connect'} Google Health</a>` : ''}${gh.connected ? '<button class="btn" data-action="gh-disconnect">Disconnect</button>' : ''}</div></div>
      <div class="card"><h4>Duolingo</h4><p class="status">${duo.username_set ? 'Pulling your public profile.' : 'Set <code>DUOLINGO_USERNAME</code> in .env, or let your phone post the streak.'} ${duo.latest && duo.latest.streak != null ? `Latest: <b>${duo.latest.streak}</b> days (${esc(duo.latest.source)}).` : ''}</p>
        <form class="inline" id="duo-form" style="margin-top:8px"><input type="number" name="streak" min="0" placeholder="streak" style="width:100px"><button class="btn">Log streak</button></form></div>
      <div class="card"><h4>Kindle</h4><p class="status">Amazon → Account → <b>Request your data</b> → Kindle. Upload the zip here (or drop it in <code>data/imports/</code>).</p>
        <div class="row-btns" style="margin-top:8px"><input type="file" id="kindle-file" accept=".zip,.csv,.json"></div>
        <form class="inline" id="read-form" style="margin-top:8px"><input type="text" name="title" placeholder="Paper book title" required style="flex:1 1 100%"><input type="number" name="minutes" placeholder="min" required style="width:70px"><input type="number" name="pages" placeholder="pages" style="width:70px"><button class="btn">Log reading</button></form></div>
      <div class="card"><h4>What are you doing?</h4><p class="status">Overrides the schedule for an hour. Your phone can do this too.</p>
        <div class="row-btns" style="margin-top:8px">${ACTIVITIES.map((a) => `<button class="btn small" data-activity="${a}">${a}</button>`).join('')}<button class="btn small" data-activity="__end">back to schedule</button></div></div>
      <div class="card"><h4>Phone shortcuts</h4><p class="status">iOS Shortcuts / Android Tasker → "Get contents of URL":</p>
        <p class="status" style="margin-top:6px"><code>POST ${esc(origin)}/api/ingest/duolingo</code> body <code>{"text": "&lt;notification&gt;"}</code><br>
        <code>GET ${esc(origin)}/api/activity/reading?minutes=45</code><br>
        ${c.token_required ? 'Add header <code>X-Habitat-Token</code> or <code>?token=</code>.' : '<span class="warn-text">No HABITAT_TOKEN set</span> - fine on localhost; set one before exposing to your phone.'}</p></div>
      <div class="card"><h4>Claude / MCP</h4><p class="status">MCP endpoint: <code>${esc(origin)}/mcp</code><br><code>claude mcp add --transport http habitat ${esc(origin)}/mcp</code><br>
        Animal lines by Claude: ${c.claude.enabled ? `<span class="ok-text">on</span> (${esc(c.claude.model)})` : 'off - set <code>ANTHROPIC_API_KEY</code> to turn on'}.</p></div>
      <div class="card"><h4>Room & animals</h4>
        <div class="row-btns"><button class="btn" data-action="voice">${voice ? 'Mute animals' : 'Let animals speak aloud'}</button><button class="btn" data-action="sync">Sync now</button>
        ${s.demo ? '<button class="btn" data-action="demo-clear">Hide demo data</button>' : '<button class="btn" data-action="demo-restore">Show demo data</button>'}</div>
        <p class="status" style="margin-top:8px">Last sync: ${c.last_sync && c.last_sync.at ? new Date(c.last_sync.at).toLocaleString() : 'not yet'} · time zone ${esc(s.timezone)}</p></div>`;
  }

  _wire(body) {
    const run = async (fn, okMsg) => {
      try {
        const r = await fn();
        if (okMsg) this.toast(typeof okMsg === 'function' ? okMsg(r) : okMsg);
        await this.h.refresh();
      } catch (e) {
        this.toast(`Couldn't do that: ${e.message}`, 5000);
      }
    };
    body.querySelectorAll('[data-activity]').forEach((b) =>
      b.addEventListener('click', () => run(() => api.activity(b.dataset.activity === '__end' ? 'idle' : b.dataset.activity, b.dataset.activity === '__end' ? 0 : 60), 'Avatar is on the move')),
    );
    body.querySelectorAll('[data-del-goal]').forEach((b) => b.addEventListener('click', () => run(() => api.deleteGoal(b.dataset.delGoal), 'Goal removed')));
    body.querySelectorAll('[data-room-go]').forEach((b) => b.addEventListener('click', () => this.h.onRoom(b.dataset.roomGo)));
    const act = {
      'gh-disconnect': () => run(() => api.disconnectGoogle(), 'Disconnected'),
      sync: () => run(() => api.sync(), 'Synced'),
      'demo-clear': () => run(() => api.clearDemo(), 'Demo data hidden'),
      'demo-restore': () => run(() => api.restoreDemo(), 'Demo data back'),
      voice: () => {
        this.h.onVoice(document.body.dataset.voice !== 'on');
        this.renderPanel();
      },
    };
    body.querySelectorAll('[data-action]').forEach((b) => b.addEventListener('click', () => act[b.dataset.action]()));
    const goalForm = body.querySelector('#goal-form');
    if (goalForm) {
      goalForm.addEventListener('submit', (e) => {
        e.preventDefault();
        const fd = new FormData(goalForm);
        run(() => api.saveGoal({ title: fd.get('title'), metric: fd.get('metric'), target: Number(fd.get('target')), horizon_weeks: Number(fd.get('horizon_weeks')) }), 'Pinned to the board');
      });
      const metric = goalForm.querySelector('[name=metric]');
      const target = goalForm.querySelector('[name=target]');
      const hint = () => (target.placeholder = METRIC_HINT[metric.value] || 'target');
      metric.addEventListener('change', hint);
      hint();
    }
    const duoForm = body.querySelector('#duo-form');
    if (duoForm) duoForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const v = Number(new FormData(duoForm).get('streak'));
      run(() => api.logDuolingo(v), `Streak set to ${v}`);
    });
    const readForm = body.querySelector('#read-form');
    if (readForm) readForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const fd = new FormData(readForm);
      run(() => api.logReading({ title: fd.get('title'), minutes: Number(fd.get('minutes')), pages: fd.get('pages') ? Number(fd.get('pages')) : null }), 'Reading logged');
    });
    const file = body.querySelector('#kindle-file');
    if (file) file.addEventListener('change', () => {
      if (file.files[0]) run(() => api.importKindle(file.files[0]), (r) => `Imported ${r.sessions} sessions from ${r.books} books`);
    });
  }
}
