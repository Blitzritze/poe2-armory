'use strict';
// Effects of the modern design on holidays. They are behind the page, only there on these days, and only move while the app is in front: on top of the game
// they must not cost anything. The settings switch them off. To look at one on another day: ?holiday=christmas, or none.

// Easter Sunday of the western churches (the “anonymous” rule for the Gregorian calendar)
function easterSunday(y) {
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, h = (19 * a + b - Math.floor(b / 4) - Math.floor((b - Math.floor((b + 8) / 25) + 1) / 3) + 15) % 30;
  const l = (32 + 2 * (b % 4) + 2 * Math.floor(c / 4) - h - c % 4) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451), n = h + l - 7 * m + 114;
  return new Date(y, Math.floor(n / 31) - 1, n % 31 + 1);
}

// mark: instead of the ◆ next to the name of the app. on: first and last day, for a year
const aroundEaster = (y, days) => { const d = easterSunday(y); d.setDate(d.getDate() + days); return d; };
const HOLIDAYS = [
  { id: 'newyear', mark: '🎉', effect: fireworks, on: y => [[new Date(y, 0, 1), new Date(y, 0, 1)], [new Date(y, 11, 31), new Date(y, 11, 31)]] },
  { id: 'halloween', mark: '🎃', effect: hauntedNight, on: y => [[new Date(y, 9, 31), new Date(y, 9, 31)]] },
  { id: 'nicholas', mark: '🎅', effect: filledBoots, on: y => [[new Date(y, 11, 6), new Date(y, 11, 6)]] },
  { id: 'christmas', mark: '🎄', effect: snowfall, on: y => [[new Date(y, 11, 24), new Date(y, 11, 26)]] },
  { id: 'easter', mark: '🐣', effect: springtime, on: y => [[aroundEaster(y, -2), aroundEaster(y, 1)]] },  // Good Friday to Easter Monday
];
function holidayOn(date) {
  const day = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  return HOLIDAYS.find(x => x.on(day.getFullYear()).some(([from, to]) => from <= day && day <= to)) || null;
}

// --- What moves. Each gets the size and gives a function that draws the next picture (t: seconds since the last one, room: where the header and the tabs end) ---

const between = (a, b) => a + Math.random() * (b - a), oneOf = x => x[Math.floor(Math.random() * x.length)];

function fireworks(w, h) {
  const COLOURS = [['255,214,120', '255,170,60'], ['125,180,255', '190,215,255'], ['255,120,150', '255,190,170'], ['130,240,190', '210,255,225'], ['200,150,255', '255,170,240']];
  const rockets = [], sparks = [], glows = [];
  let next = .2;
  const burst = (x, y) => {
    const [a, b] = oneOf(COLOURS), size = between(.75, 1.25) * Math.min(1, Math.max(.6, w / 1300)), ring = Math.random() < .3, many = ring ? 54 : 100;
    glows.push({ x, y, colour: a, life: 1, size: 260 * size });
    for (let i = 0; i < many; i++) {
      const angle = i / many * Math.PI * 2 + between(-.05, .05), speed = (ring ? between(330, 350) : 380 * Math.sqrt(Math.random())) * size;
      sparks.push({ x, y, vx: Math.cos(angle) * speed, vy: Math.sin(angle) * speed, life: 1, fade: between(.36, .62), colour: Math.random() < .7 ? a : b, glitter: Math.random() < .3 });
    }
  };
  return (c, t) => {
    if ((next -= t) < 0) {
      next = between(.5, 1.5);
      const goal = between(h * .1, h * .5);
      rockets.push({ x: between(w * .08, w * .95), y: h, vx: between(-25, 25), vy: -Math.sqrt(2 * 230 * (h - goal)), goal });
    }
    c.globalCompositeOperation = 'lighter'; c.lineCap = 'round';
    for (const r of rockets) {
      r.vy += 230 * t; r.x += r.vx * t; r.y += r.vy * t;
      c.strokeStyle = 'rgba(255,220,160,.75)'; c.lineWidth = 2; c.beginPath(); c.moveTo(r.x, r.y); c.lineTo(r.x - r.vx * .06, r.y - r.vy * .06); c.stroke();
      if (r.y <= r.goal || r.vy > -30) { r.gone = true; burst(r.x, r.y); }
    }
    for (const g of glows) {
      g.life -= t * 1.6;
      if (g.life <= 0) continue;
      const light = c.createRadialGradient(g.x, g.y, 0, g.x, g.y, g.size);
      light.addColorStop(0, `rgba(${g.colour},${.4 * g.life})`); light.addColorStop(1, `rgba(${g.colour},0)`);
      c.fillStyle = light; c.fillRect(g.x - g.size, g.y - g.size, g.size * 2, g.size * 2);
    }
    for (const s of sparks) {
      const slower = Math.exp(-1.5 * t);
      s.vx *= slower; s.vy = s.vy * slower + 62 * t; s.x += s.vx * t; s.y += s.vy * t; s.life -= s.fade * t;
      if (s.life <= 0) continue;
      c.strokeStyle = `rgba(${s.colour},${Math.min(1, s.life * 2) * (s.glitter && s.life < .5 ? Math.random() : 1)})`; c.lineWidth = 1.5 + 1.6 * s.life;
      c.beginPath(); c.moveTo(s.x, s.y); c.lineTo(s.x - s.vx * .07, s.y - s.vy * .07); c.stroke();
    }
    for (const list of [rockets, sparks, glows]) for (let i = list.length; i--;) if (list[i].gone || list[i].life <= 0) list.splice(i, 1);
    c.globalCompositeOperation = 'source-over';
  };
}

function snow(w, h, many) {
  const flakes = Array.from({ length: Math.round(Math.min(150, w * h / 8500) * many) }, () => { const near = Math.random() ** 2; return { x: between(0, w), y: between(0, h), near, r: 1 + 2.6 * near, fall: 16 + 44 * near, way: between(0, 7), sway: between(.3, .9) }; });
  return (c, t) => {
    for (const f of flakes) {
      f.y += f.fall * t; f.way += f.sway * t;
      if (f.y > h + 5) { f.y = -5; f.x = between(0, w); }
      c.fillStyle = `rgba(228,238,255,${.28 + .5 * f.near})`; c.beginPath(); c.arc(f.x + Math.sin(f.way) * 16, f.y, f.r, 0, 7); c.fill();
    }
  };
}

function snowfall(w, h) {
  const flakes = snow(w, h, 1), LIGHTS = ['255,92,92', '255,200,87', '96,214,140', '102,170,255', '222,130,255'], step = 74, sag = 11;
  let time = 0;
  return (c, t, { top, left }) => {
    time += t;
    // a chain of lights below the header
    c.strokeStyle = 'rgba(120,150,125,.5)'; c.lineWidth = 1.2; c.beginPath(); c.moveTo(left, top);
    for (let x = left; x < w; x += step) c.quadraticCurveTo(x + step / 2, top + sag * 2, x + step, top);
    c.stroke();
    for (let i = 0, x = left + step / 4; x < w; i++, x += step / 2) {
      const y = top + sag * .75 + 4, colour = LIGHTS[i % LIGHTS.length], bright = .62 + .38 * Math.sin(time * 1.3 + i * 2.1);
      const light = c.createRadialGradient(x, y, 0, x, y, 17);
      light.addColorStop(0, `rgba(${colour},${.5 * bright})`); light.addColorStop(1, `rgba(${colour},0)`);
      c.fillStyle = light; c.fillRect(x - 17, y - 17, 34, 34);
      c.fillStyle = `rgba(${colour},${.55 + .45 * bright})`; c.beginPath(); c.ellipse(x, y, 2.7, 3.8, 0, 0, 7); c.fill();
    }
    flakes(c, t);
  };
}

function filledBoots(w, h, { left }) {
  const flakes = snow(w, h, .45), COATS = [['#c8323c', '#8f1f2b'], ['#2f7d57', '#1d5439'], ['#b5472f', '#7d2c1d']];
  const stars = Array.from({ length: Math.round(Math.min(34, w * h / 36000)) }, () => ({ x: between(0, w), y: between(0, h), size: between(2.6, 5.4), fall: between(9, 22), way: between(0, 7), angle: between(0, 7), turn: between(-.5, .5) }));
  const boots = [];
  for (let x = left + between(40, 110), i = Math.floor(between(0, 3)); x < w - 40; x += between(170, 310), i++) boots.push({ x, size: between(.95, 1.2), way: Math.random() < .5 ? -1 : 1, coat: COATS[i % COATS.length] });
  const ground = x => h - 7 - 3 * Math.sin(x / 70) - 2 * Math.sin(x / 31 + 1);
  let time = 0;
  return (c, t) => {
    time += t;
    flakes(c, t);
    for (const s of stars) {
      s.y += s.fall * t; s.angle += s.turn * t;
      if (s.y > h + 8) { s.y = -8; s.x = between(0, w); }
      c.fillStyle = `rgba(255,208,110,${.5 + .35 * Math.sin(time * 1.7 + s.way)})`; c.beginPath();
      for (let i = 0; i < 10; i++) { const r = i % 2 ? s.size * .45 : s.size, a = s.angle + i * Math.PI / 5; c.lineTo(s.x + Math.sin(s.way + time * .4) * 12 + Math.cos(a) * r, s.y + Math.sin(a) * r); }
      c.closePath(); c.fill();
    }
    for (const b of boots) {
      c.save(); c.translate(b.x, ground(b.x) + 3); c.scale(b.way * b.size, b.size); c.lineCap = 'round';
      // what is in it: a candy cane, a mandarin, a nut and a twig
      c.strokeStyle = '#5d8a4c'; c.lineWidth = 1.6; c.beginPath(); c.moveTo(-9, -28); c.lineTo(-13, -43); c.moveTo(-11, -35); c.lineTo(-16, -38); c.moveTo(-11.5, -38); c.lineTo(-8, -42); c.stroke();
      const cane = () => { c.beginPath(); c.moveTo(1, -27); c.lineTo(1, -42); c.arc(5, -42, 4, Math.PI, 0); c.stroke(); };
      c.strokeStyle = '#fff4f0'; c.lineWidth = 3.4; cane(); c.strokeStyle = '#e0404c'; c.lineCap = 'butt'; c.setLineDash([3, 3]); cane(); c.setLineDash([]);
      c.fillStyle = '#f59a33'; c.beginPath(); c.arc(-5, -32, 5, 0, 7); c.fill(); c.fillStyle = '#a8703c'; c.beginPath(); c.ellipse(6.5, -31, 3.4, 4.2, .4, 0, 7); c.fill();
      c.fillStyle = b.coat[0]; c.beginPath(); c.moveTo(-10, -27); c.lineTo(9, -27); c.lineTo(9, -13); c.bezierCurveTo(13, -12, 23, -11, 23, -3); c.lineTo(23, 0); c.lineTo(-10, 0); c.closePath(); c.fill();
      c.fillStyle = b.coat[1]; c.fillRect(-10, -2.6, 33, 2.6); c.fillStyle = '#f3efe9'; c.beginPath();
      for (let x = -10; x <= 10; x += 4) { c.moveTo(x + 3.4, -26.5); c.arc(x, -26.5, 3.4, 0, 7); }
      c.fill(); c.restore();
    }
    c.fillStyle = 'rgba(222,232,248,.75)'; c.beginPath(); c.moveTo(left, h);
    for (let x = left; x <= w + 12; x += 12) c.lineTo(x, ground(x));
    c.lineTo(w + 12, h); c.closePath(); c.fill();
  };
}

function hauntedNight(w, h, { left }) {
  const fog = Array.from({ length: Math.max(5, Math.round(w / 170)) }, (_, i) => ({ x: i * 170 + between(-60, 60), up: between(-10, 45), size: between(150, 260), speed: between(5, 15) * (i % 2 ? 1 : -1), way: between(0, 7), colour: i % 3 ? '150,125,200' : '225,130,70' }));
  const again = (b, x) => Object.assign(b, { x, y: between(h * .08, h * .72), size: between(9, 19), speed: between(45, 105) * (b.speed < 0 ? 1 : -1), way: between(0, 7), flap: between(9, 14) });
  const bats = Array.from({ length: Math.round(Math.min(11, 4 + w / 260)) }, (_, i) => again({ speed: i % 2 ? 1 : -1 }, between(0, w))), pumpkins = [];
  for (let x = left + between(40, 120); x < w - 30; x += between(170, 330)) pumpkins.push({ x, size: between(14, 21), way: between(0, 7), grin: Math.random() < .5 });
  let time = 0;
  return (c, t) => {
    time += t;
    for (const f of fog) {
      f.x += f.speed * t;
      if (f.x > w + f.size) f.x = -f.size; else if (f.x < -f.size) f.x = w + f.size;
      c.save(); c.translate(f.x, h - f.up); c.scale(1, .42);
      const mist = c.createRadialGradient(0, 0, 0, 0, 0, f.size), thick = .2 + .06 * Math.sin(time * .5 + f.way);
      mist.addColorStop(0, `rgba(${f.colour},${thick})`); mist.addColorStop(1, `rgba(${f.colour},0)`);
      c.fillStyle = mist; c.fillRect(-f.size, -f.size, f.size * 2, f.size * 2); c.restore();
    }
    for (const b of bats) {
      b.x += b.speed * t; b.way += t;
      if (b.x < -40 || b.x > w + 40) again(b, b.speed < 0 ? -40 : w + 40);  // it comes back from there
      const wing = Math.sin(b.way * b.flap), s = b.size;
      c.save(); c.translate(b.x, b.y + Math.sin(b.way * 1.6) * 22 - wing * 2); c.rotate(Math.sin(b.way * 1.6) * .12);
      c.fillStyle = `rgba(112,90,160,${.4 + s / 70})`;  // dark enough for the text in front of them
      for (const side of [-1, 1]) {
        c.beginPath(); c.moveTo(0, -s * .12); c.quadraticCurveTo(side * s * .5, -s * (.25 + .5 * wing), side * s * 1.35, -s * .55 * wing);
        c.quadraticCurveTo(side * s * 1.02, s * (.12 - .3 * wing), side * s * .86, s * (.36 - .3 * wing)); c.quadraticCurveTo(side * s * .62, s * (.08 - .15 * wing), side * s * .42, s * (.38 - .1 * wing));
        c.quadraticCurveTo(side * s * .24, s * .12, 0, s * .3); c.closePath(); c.fill();
        c.beginPath(); c.moveTo(0, -s * .28); c.lineTo(side * s * .17, -s * .52); c.lineTo(side * s * .2, -s * .18); c.closePath(); c.fill();
      }
      c.beginPath(); c.ellipse(0, 0, s * .2, s * .36, 0, 0, 7); c.fill(); c.restore();
    }
    for (const p of pumpkins) {
      const s = p.size, y = h - s * .8, light = .72 + .16 * Math.sin(time * 5 + p.way) + .12 * Math.sin(time * 13 + p.way * 3), around = c.createRadialGradient(p.x, y, 0, p.x, y, s * 3.4);
      around.addColorStop(0, `rgba(255,150,50,${.42 * light})`); around.addColorStop(1, 'rgba(255,150,50,0)');
      c.fillStyle = around; c.fillRect(p.x - s * 3.4, y - s * 3.4, s * 6.8, s * 6.8);
      c.save(); c.translate(p.x, y);
      c.fillStyle = '#5c7a3a'; c.beginPath(); c.moveTo(-s * .14, -s * .66); c.lineTo(-s * .05, -s * 1.05); c.lineTo(s * .2, -s * 1.1); c.lineTo(s * .16, -s * .66); c.closePath(); c.fill();
      for (const [x, wide, colour] of [[-.62, .5, '#b85a17'], [.62, .5, '#b85a17'], [-.33, .52, '#d66f1e'], [.33, .52, '#d66f1e'], [0, .44, '#e98429']]) { c.fillStyle = colour; c.beginPath(); c.ellipse(x * s, 0, wide * s, s * .76, 0, 0, 7); c.fill(); }
      c.fillStyle = `rgba(255,${Math.round(205 + 35 * light)},120,${.6 + .4 * light})`;
      for (const side of [-1, 1]) { c.beginPath(); c.moveTo(side * s * .18, -s * .06); c.lineTo(side * s * .56, -s * .06); c.lineTo(side * s * (p.grin ? .5 : .34), -s * .4); c.closePath(); c.fill(); }
      c.beginPath(); c.moveTo(-s * .62, s * .14);
      for (const [x, d] of [[-.36, .24], [-.24, .12], [-.08, .27], [.08, .27], [.24, .12], [.36, .24], [.62, .14]]) c.lineTo(x * s, d * s);
      c.quadraticCurveTo(0, s * .85, -s * .62, s * .14); c.closePath(); c.fill(); c.restore();
    }
  };
}

function springtime(w, h, { left }) {
  const PETALS = ['255,190,214', '255,214,228', '255,236,186', '206,236,200'], EGGS = [['#f7a8c4', '#fff1c9'], ['#8fd3f4', '#ffffff'], ['#ffd97a', '#f28fb1'], ['#b5e48c', '#fdf6d8'], ['#c5b0f5', '#ffe3a6']];
  const petals = Array.from({ length: Math.round(Math.min(55, w * h / 21000)) }, () => ({ x: between(0, w), y: between(0, h), size: between(4, 8.5), fall: between(13, 32), way: between(0, 7), turn: between(-.9, .9), angle: between(0, 7), colour: oneOf(PETALS) }));
  const eggs = [], grass = [];
  for (let x = left + between(20, 90), i = Math.floor(between(0, 5)); x < w - 20; x += between(120, 260), i++) eggs.push({ x, size: between(11, 15), lean: between(-.35, .35), colours: EGGS[i % EGGS.length], dots: Math.random() < .5 });
  for (let x = left; x < w; x += between(3, 7)) grass.push({ x, tall: between(6, 17), lean: between(-4, 4), way: between(0, 7), green: oneOf(['86,148,84', '108,172,96', '70,122,78']) });
  let time = 0;
  return (c, t) => {
    time += t;
    for (const p of petals) {
      p.y += p.fall * t; p.way += .7 * t; p.angle += p.turn * t; p.x += 7 * t;
      if (p.y > h + 9) { p.y = -9; p.x = between(-40, w); }
      c.save(); c.translate(p.x + Math.sin(p.way) * 24, p.y); c.rotate(p.angle); c.scale(1, .45 + .4 * Math.abs(Math.sin(p.way)));
      c.fillStyle = `rgba(${p.colour},.62)`; c.beginPath(); c.moveTo(0, -p.size); c.quadraticCurveTo(p.size, -p.size * .3, 0, p.size); c.quadraticCurveTo(-p.size, -p.size * .3, 0, -p.size); c.fill(); c.restore();
    }
    for (const e of eggs) {
      c.save(); c.translate(e.x, h - e.size - 1); c.rotate(e.lean); c.beginPath(); c.moveTo(0, -e.size * 1.35);
      c.bezierCurveTo(e.size * .95, -e.size * 1.2, e.size * 1.25, e.size, 0, e.size); c.bezierCurveTo(-e.size * 1.25, e.size, -e.size * .95, -e.size * 1.2, 0, -e.size * 1.35); c.closePath();
      c.fillStyle = e.colours[0]; c.fill(); c.clip(); c.fillStyle = c.strokeStyle = e.colours[1]; c.lineWidth = e.size * .2;
      if (e.dots) for (const [x, y] of [[-.45, -.35], [.35, -.6], [0, .1], [.55, .2], [-.5, .5], [.2, .7]]) { c.beginPath(); c.arc(x * e.size, y * e.size, e.size * .14, 0, 7); c.fill(); }
      else for (const y of [-.45, .25]) { c.beginPath(); for (let i = -4; i <= 4; i++) c.lineTo(i * e.size * .28, (y + (i % 2 ? .13 : -.13)) * e.size); c.stroke(); }
      c.restore();
    }
    c.lineWidth = 1.6; c.lineCap = 'round';
    for (const g of grass) { c.strokeStyle = `rgba(${g.green},.85)`; c.beginPath(); c.moveTo(g.x, h + 1); c.quadraticCurveTo(g.x, h - g.tall * .6, g.x + g.lean + Math.sin(time + g.way) * 1.6, h - g.tall); c.stroke(); }
  };
}

// --- When and where ---------------------------------------------------------------------------------------------------------------------------

const Holiday = { shown: null, canvas: null, draw: null, room: null, frame: 0, last: 0, measured: 0, stopping: 0 };

function holidayNow() {
  const wish = new URLSearchParams(location.search).get('holiday');
  return wish ? HOLIDAYS.find(x => x.id === wish) || null : holidayOn(new Date());
}

// Begins from the start: for another size as well, because everything has its place in it
function prepareHoliday() {
  const el = Holiday.canvas, sharp = Math.min(1.5, window.devicePixelRatio || 1), w = innerWidth, h = innerHeight;
  el.width = Math.round(w * sharp); el.height = Math.round(h * sharp);
  el.getContext('2d').setTransform(sharp, 0, 0, sharp, 0, 0);
  Holiday.draw = Holiday.shown.effect(w, h, Holiday.room = holidayRoom());
}

// In the overlay the header is no box of its own, there the content begins right below it
function holidayRoom() {
  const box = x => document.querySelector(x)?.getBoundingClientRect() || { height: 0 }, bar = box('.topbar'), tabs = box('.tabs');
  return { top: Math.max(0, bar.height ? bar.bottom : box('main').top || 0), left: tabs.height > innerHeight / 2 ? tabs.right : 0 };
}

function holidayFrame(now) {
  Holiday.frame = requestAnimationFrame(holidayFrame);
  const t = (now - Holiday.last) / 1000;
  if (t < 1 / 32) return;  // 30 pictures a second are enough
  Holiday.last = now;
  if (now - Holiday.measured > 1000) { Holiday.measured = now; Holiday.room = holidayRoom(); }  // the header can get a second line
  const c = Holiday.canvas.getContext('2d');
  c.clearRect(0, 0, innerWidth, innerHeight);
  Holiday.draw(c, Math.min(t, .1), Holiday.room);
}

function moveHoliday() {
  const el = Holiday.canvas, on = !!el && !document.hidden && document.hasFocus();
  clearTimeout(Holiday.stopping);
  if (!el) return;
  el.classList.toggle('on', on);
  if (on && !Holiday.frame) { Holiday.last = performance.now(); Holiday.frame = requestAnimationFrame(holidayFrame); }
  if (!on) Holiday.stopping = setTimeout(() => { cancelAnimationFrame(Holiday.frame); Holiday.frame = 0; }, document.hidden ? 0 : 700);  // after it has faded out
}

function showHoliday() {
  const d = readDesign(), found = d.theme === 'modern' && d.holidays ? holidayNow() : null, h = document.documentElement;
  if (found === Holiday.shown) return;
  cancelAnimationFrame(Holiday.frame);
  Holiday.canvas?.remove();
  Object.assign(Holiday, { shown: found, canvas: null, draw: null, frame: 0 });
  if (!found) { delete h.dataset.holiday; h.style.removeProperty('--holiday-mark'); return; }
  h.dataset.holiday = found.id;
  h.style.setProperty('--holiday-mark', `"${found.mark}"`);
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;  // then only the mark
  Holiday.canvas = Object.assign(document.createElement('canvas'), { className: 'holiday' });
  Holiday.canvas.setAttribute('aria-hidden', 'true');
  document.body.prepend(Holiday.canvas);
  prepareHoliday();
  moveHoliday();
}

let holidaySize = 0;
window.addEventListener('resize', () => { clearTimeout(holidaySize); holidaySize = setTimeout(() => { if (Holiday.canvas) prepareHoliday(); }, 200); });
for (const x of ['focus', 'blur']) window.addEventListener(x, moveHoliday);
document.addEventListener('visibilitychange', moveHoliday);
window.addEventListener('designchange', showHoliday);
setInterval(showHoliday, 60_000);  // the page is often open for days
showHoliday();
