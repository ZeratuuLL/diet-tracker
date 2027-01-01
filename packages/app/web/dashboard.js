// The dashboard: the saved records of a day, a week, a month and the scans, as the server
// computed them. Plain script, no dependencies; app.js shows it through
//
//   Dashboard.show(container)   draw into `container` and read the records
//   Dashboard.hide()            empty it and stop
//
// Every number is printed as the server sent it: nothing here adds, rounds or converts.
// All text is written as text nodes. The page's policy refuses inline styles, so charts are
// SVG elements with attributes.
'use strict';

window.Dashboard = (() => {
  const TABS = [['day', 'Day'], ['week', 'Week'], ['month', 'Month'], ['scans', 'Scans']];
  const MONTH_DAYS = 30;
  // In the order they are read.
  const FIGURES = [
    { key: 'kcal_eaten', name: 'eaten', label: 'Eaten', unit: 'kcal' },
    { key: 'kcal_burned', name: 'exercise', label: 'Exercise', unit: 'kcal' },
    { key: 'protein_g', name: 'protein', label: 'Protein', unit: 'g' },
    { key: 'fat_g', name: 'fat', label: 'Fat', unit: 'g' },
    { key: 'carbs_g', name: 'carbs', label: 'Carbs', unit: 'g' },
    { key: 'fiber_g', name: 'fiber', label: 'Fiber', unit: 'g' },
  ];
  const NUTRIENTS = FIGURES.filter((figure) => figure.unit === 'g');
  const SLICES = { protein: 'Protein', fat: 'Fat', carbs: 'Carbs', other: 'Other', left: 'Left' };
  // The color of an amount by how much of its budget or target is used: green is good, red is bad.
  const LEVELS = {
    limit: [[0, 'green'], [0.5, 'green'], [0.75, 'yellow'], [0.9, 'orange'], [1, 'red']],
    reach: [[0, 'red'], [0.4, 'orange'], [0.7, 'yellow'], [1, 'green']],
  };
  // Kept on this device only: 'open' or 'folded', 'goal' or 'breakdown', and 'amount' or 'percent'.
  const LISTS_KEY = 'diet-tracker.day-lists';
  const CALORIES_KEY = 'diet-tracker.week-calories';
  const TRACKERS_KEY = 'diet-tracker.week-trackers';
  const SCAN_MASSES = [['total_mass', 'Total mass'], ['fat_mass', 'Fat mass'], ['lean_mass', 'Lean mass'],
    ['bone_mineral_content', 'Bone mineral'], ['visceral_fat', 'Visceral fat']];
  const SCAN_COLUMNS = [SCAN_MASSES[0], ['body_fat_pct', 'Body fat'], ...SCAN_MASSES.slice(1)];
  const SCAN_CHARTS = [['body_fat_pct', 'Body fat'], ['fat_mass', 'Fat mass'], ['lean_mass', 'Lean mass']];
  const DAY_MS = 86400000;

  // `date` is the day shown, or one of the week shown; null follows today. `from` is the day that was
  // opened from Week, so that Week goes back to its week.
  const view = { tab: 'day', date: null, from: null };
  let page = null;    // {tabs, nav, title, sub, today, notice, body} while shown
  let latest = 0;     // the last read begun; an answer to an earlier one is dropped
  let drawn = '';     // which view the body holds
  let source = '';    // what that was drawn from
  let barred = '';    // which view the bar above it names
  let resizes = null; // redraws the charts at their new width
  let unpick = null;  // lets go of the donut's slice when the pointer goes down elsewhere
  let hush = null;    // takes the week's notice away at the next thing that is done
  let drawings = new Map();  // the symbols of icons.svg by name, once it is read
  let told = null;    // the button whose description shows; one at a time
  let kept = false;   // whether it was pressed, so that it stays when the pointer leaves

  // ---------- elements ----------

  function make(node, props, children) {
    for (const [key, value] of Object.entries(props || {})) {
      if (value === null || value === undefined || value === false) continue;
      if (key === 'testid') node.dataset.testid = value;
      else if (key === 'onclick') node.addEventListener('click', value);
      else node.setAttribute(key, value === true ? '' : String(value));
    }
    node.append(...children.flat().filter((child) => child !== null && child !== undefined && child !== false));
    return node;
  }

  const el = (tag, props, ...children) => make(document.createElement(tag), props, children);
  const svg = (tag, props, ...children) => make(document.createElementNS('http://www.w3.org/2000/svg', tag), props, children);

  function amount(value, unit) {
    return el('span', { class: 'amount' }, String(value),
      unit === '%' ? '%' : unit && [' ', el('span', { class: 'unit' }, unit)]);
  }

  function card(title, props, ...children) {
    return el('section', { ...props, class: 'card' }, title && el('h3', {}, title), ...children);
  }

  const none = () => el('p', { class: 'none' }, 'No records');

  // The drawing of a type, or nothing for a name that the file does not have.
  function typeIcon(name) {
    const drawing = drawings.get(name);
    return drawing && svg('svg', { class: 'type-icon', viewBox: drawing.getAttribute('viewBox'), 'aria-hidden': 'true' },
      [...drawing.children].map((shape) => document.importNode(shape, true)));
  }

  // The budget's description moves down, within its card, where the top of the page would cut it off.
  function keepInView() {
    told?.closest('.week-chart')?.place();
    if (!told?.matches('.donut-budget')) return;
    const words = told.querySelector('.description');
    words.style.translate = '';
    const [area, outer, now] = [page.body, told.closest('.card'), words].map((node) => node.getBoundingClientRect());
    const down = Math.min(area.top + 2 - now.top, outer.bottom - 2 - now.bottom);
    if (down > 0) words.style.translate = `0 ${down}px`;
  }

  function tell(button, keep) {
    if (button) hush?.();
    told?.classList.remove('open');
    button?.classList.add('open');
    told = button;
    kept = keep;
    keepInView();
  }

  // A button with a `.description` in it that shows on hover, keyboard focus or press. Pressed a
  // second time, it closes and stays closed under the pointer or with the focus on it.
  function describing(props, ...children) {
    const button = el('button', { type: 'button', ...props,
      onclick: () => (told === button && kept ? tell(null, false) : tell(button, true)) }, ...children);
    const byKeyboard = () => button.matches(':focus-visible');
    button.addEventListener('pointerenter', (event) => { if (event.pointerType === 'mouse' && told !== button) tell(button, false); });
    button.addEventListener('pointerleave', () => { if (told === button && !kept && !byKeyboard()) tell(null, false); });
    button.addEventListener('focus', () => { if (byKeyboard() && told !== button) tell(button, false); });
    // The window losing the focus blurs it too, but leaves it the active element.
    button.addEventListener('blur', () => { if (told === button && document.activeElement !== button) tell(null, false); });
    return button;
  }

  // What was chosen on this device, where it can be kept.
  function recall(key) {
    try { return localStorage.getItem(key); } catch { return null; }
  }

  function remember(key, value) {
    try { localStorage.setItem(key, value); } catch { /* storage unavailable */ }
  }

  // ---------- dates ----------

  // A calendar date is a day, not a moment, so it is read as local midnight and never through UTC.
  function parse(iso) {
    const [year, month, day] = iso.split('-').map(Number);
    return new Date(year, month - 1, day);
  }

  function isoOf(date) {
    const two = (number) => String(number).padStart(2, '0');
    return `${String(date.getFullYear()).padStart(4, '0')}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
  }

  const today = () => isoOf(new Date());

  // Whole calendar days: the milliseconds between two midnights differ when the clock changes.
  const daysBetween = (from, to) => Math.round((parse(to) - parse(from)) / DAY_MS);

  function moved(iso, days) {
    const date = parse(iso);
    date.setDate(date.getDate() + days);
    return isoOf(date);
  }

  const format = (date, options) => new Intl.DateTimeFormat(undefined, options).format(date);
  const FULL = { year: 'numeric', month: 'short', day: 'numeric' };
  const fullDate = (iso) => format(parse(iso), FULL);
  const SHORT = { month: 'short', day: 'numeric' };
  const shortDate = (iso) => format(parse(iso), SHORT);
  const weekday = (iso, style) => format(parse(iso), { weekday: style });
  const monday = (iso) => moved(iso, -((parse(iso).getDay() + 6) % 7));

  // The days of a week, with the year when it is not this one.
  function weekRange(start) {
    const end = moved(start, 6);
    const year = today().slice(0, 4);
    if (start.slice(0, 4) !== end.slice(0, 4)) {
      const day = start.startsWith(year) || end.startsWith(year) ? shortDate : fullDate;
      return `${day(start)} \u2013 ${day(end)}`;
    }
    const style = start.startsWith(year) ? SHORT : FULL;
    return new Intl.DateTimeFormat(undefined, style).formatRange(parse(start), parse(end));
  }

  const dayName = (iso) => format(parse(iso), { weekday: 'short', month: 'short', day: 'numeric' });

  // ---------- figures ----------

  const sign = (value) => (value > 0 ? `+${value}` : String(value).replace('-', '\u2212'));
  const signed = (value) => amount(sign(value), 'kcal');

  // Calories, protein and fat large; carbs and fiber after them, smaller.
  function figures(values) {
    return el('dl', { class: 'figures' }, FIGURES.filter(({ key }) => key in values).map(({ key, name, label, unit }) =>
      el('div', { class: `figure ${name}`, testid: `dash-average-${name}` },
        el('dt', {}, label), el('dd', {}, amount(values[key], unit)))));
  }

  // ---------- calorie budget and daily targets ----------

  const used = ({ eaten, budget }) => Math.min(eaten / budget, 1);

  function levelColor(row) {
    const at = used(row);
    const levels = LEVELS[row.kind];
    const next = Math.max(1, levels.findIndex(([end]) => at <= end));
    const [[start, from], [end, to]] = [levels[next - 1], levels[next]];
    return `color-mix(in oklch, var(--level-${to}) ${100 * (at - start) / (end - start)}%, var(--level-${from}))`;
  }

  const rest = ({ left, over, unit }) => [amount(over > 0 ? over : left, unit), over > 0 ? ' over' : ' left'];

  const ofBudget = ({ budget, unit }) => ['of ', amount(budget, unit)];

  const spoken = ({ pct, budget, left, over, unit }) =>
    `${pct}% of ${budget} ${unit}, ${over > 0 ? `${over} ${unit} over` : `${left} ${unit} left`}`;

  // The bar's frame rounds its ends; the first square of it is a circle, so a small amount is a dot.
  function levelBar(row) {
    const height = 8;
    const fill = levelColor(row);
    return svg('svg', { class: 'level-bar', width: '100%', height, 'aria-hidden': 'true' }, row.eaten > 0 && [
      svg('rect', { fill, width: height, height, rx: height / 2 }),
      svg('rect', { fill, width: `${100 * used(row)}%`, height, rx: height / 2 })]);
  }

  // A ring segment between two shares of the whole, clockwise from the top.
  function arc(from, to) {
    const spot = (share) => `${60 + 48 * Math.sin(2 * Math.PI * share)} ${60 - 48 * Math.cos(2 * Math.PI * share)}`;
    const turn = (end) => `A48 48 0 0 1 ${spot(end)}`;
    return `M${spot(from)}${turn((from + to) / 2)}${turn(to)}`;
  }

  // The segments of the ring, as [from, to] shares of it: a gap after each, and none shorter than
  // can be seen. What that takes comes from the longer ones, in proportion to their length.
  function segments(slices, total) {
    if (slices.length === 1) return [[0, 1]];
    const [gap, least] = [0.008, 0.006];
    const spare = slices.map(({ kcal }) => kcal / total - gap - least);
    const sum = (sign) => spare.reduce((all, one) => all + Math.max(sign * one, 0), 0);
    const keep = 1 - sum(-1) / sum(1);
    let end = -gap / 2;
    return spare.map((one) => {
      const from = end + gap;
      end = from + least + Math.max(one, 0) * keep;
      return [from, end];
    });
  }

  // What the budget, or without one what was eaten, is made of. A slice shows its name, calories
  // and share in the place of the day's own figures while it is pointed at or picked, on the ring
  // or in the legend. Both have their place all the time, so nothing moves. What is read aloud is
  // on the ring and on the buttons.
  function caloriesCard({ calories: { whole, total, slices }, totals }, budget) {
    const ofWhole = whole === 'budget' ? 'of budget' : 'of calories eaten';
    const parts = new Map();  // name -> its elements on the ring and in the legend
    let picked = null;
    let pointed = null;

    const name = svg('text', { x: 60, y: 39.5, class: 'donut-name' });
    const figure = svg('text', { x: 60, y: 64 });
    const unit = svg('text', { x: 60, y: 78, class: 'donut-unit' }, 'kcal');
    const share = el('strong', {}, '0%');
    const sliceDot = el('span', {});
    const ofSlice = el('p', { 'aria-hidden': 'true' }, sliceDot, el('span', { class: 'donut-share' }, share), el('span', {}, ofWhole));
    const ofDay = budget && el('p', {},
      svg('svg', { width: 10, height: 10, 'aria-hidden': 'true' }, svg('circle', { cx: 5, cy: 5, r: 5, fill: levelColor(budget) })),
      el('span', { class: 'donut-share' }, el('strong', { 'aria-hidden': 'true' }, `${budget.pct}%`), ' ', budget.extra
        ? describing({ class: 'donut-budget', testid: 'dash-budget',
          'aria-label': `of ${budget.budget} kcal, ${budget.target} plus ${budget.extra} from exercise` },
          ofBudget(budget), el('span', { class: 'description' }, `${budget.target} + ${budget.extra} exercise`))
        : el('span', { class: 'donut-budget', testid: 'dash-budget', 'aria-hidden': 'true' }, ofBudget(budget))),
      el('span', { 'aria-hidden': 'true' }, rest(budget)));
    const detail = el('div', { class: 'donut-detail' }, ofDay, ofSlice);

    function draw() {
      const slice = slices.find((one) => one.name === (pointed || picked));
      const value = String(slice ? slice.kcal : totals.kcal_eaten);
      name.textContent = slice ? SLICES[slice.name] : '';
      figure.textContent = value;
      figure.setAttribute('class', value.length > 4 ? 'donut-figure long' : 'donut-figure');
      if (slice) {
        if (ofDay?.contains(told)) tell(null, false);
        share.textContent = `${slice.pct}%`;
        sliceDot.className = `slice-dot ${slice.name}`;
      }
      ofSlice.classList.toggle('away', !slice);
      ofDay?.classList.toggle('away', Boolean(slice));
      for (const [one, { segment, button }] of parts) {
        segment.classList.toggle('faded', Boolean(slice) && slice.name !== one);
        segment.classList.toggle('picked', slice?.name === one);
        button.setAttribute('aria-pressed', String(picked === one));
        button.classList.toggle('picked', slice?.name === one);
      }
    }

    const watch = (node, one) => {
      node.addEventListener('click', () => { picked = picked === one ? null : one; draw(); });
      node.addEventListener('pointerenter', (event) => { if (event.pointerType === 'mouse') { pointed = one; draw(); } });
      node.addEventListener('pointerleave', () => { pointed = null; draw(); });
      return node;
    };

    const ring = svg('svg', { class: 'donut', viewBox: '0 0 120 120', role: 'img',
      'aria-label': !budget ? `${totals.kcal_eaten} kcal eaten`
        : `Calorie budget: ${totals.kcal_eaten} kcal eaten, ${spoken(budget)}`
          + (budget.extra ? `, ${budget.target} plus ${budget.extra} from exercise` : '') });
    if (!slices.length) ring.append(svg('path', { class: 'slice left', d: arc(0, 1) }));
    const places = segments(slices, total);
    for (const [index, slice] of slices.entries()) {
      const segment = watch(svg('path', { class: `slice ${slice.name}`, 'data-slice': slice.name,
        d: arc(...places[index]) }), slice.name);
      const button = watch(el('button', { type: 'button', testid: `dash-slice-${slice.name}`, 'data-slice': slice.name,
        'aria-label': `${SLICES[slice.name]}: ${slice.kcal} kcal, ${slice.pct}% ${ofWhole}` },
        el('span', { class: `slice-dot ${slice.name}` }), SLICES[slice.name]), slice.name);
      parts.set(slice.name, { segment, button });
      ring.append(segment);
    }
    ring.append(name, figure, unit);
    draw();
    unpick = () => { if (picked) { picked = null; draw(); } };
    return card(budget ? 'Calorie budget' : 'Calories eaten', { testid: 'dash-calories' },
      el('div', { class: budget ? 'calories' : 'calories free' }, ring, slices.length > 0 && [detail,
        el('div', { class: 'donut-legend', role: 'group', 'aria-label': 'Calories by part' },
          [...parts.values()].map(({ button }) => button))]));
  }

  function targetsCard(rows) {
    if (!rows.length) return null;
    return card('Daily targets', { testid: 'dash-targets' }, el('ul', { class: 'targets' }, rows.map((row) => {
      const { label } = NUTRIENTS.find(({ key }) => key === row.name);
      return el('li', { testid: `dash-target-${row.name}` },
        el('span', { class: 'sr-only' }, `${label}, ${spoken(row)}`),
        el('div', { 'aria-hidden': 'true' }, el('span', { class: 'target-name' }, label), ' ',
          el('span', { class: 'target-share' },
            el('span', { class: 'target-pct' }, amount(row.pct, '%')), ' ', el('span', { class: 'target-of' }, ofBudget(row))),
          levelBar(row)));
    })));
  }

  // ---------- eaten and burned ----------

  // No new line begins with the dot between two parts.
  const tied = (detail) => detail.replaceAll(' \u00b7 ', '\u00a0\u00b7 ');

  // The day step by step: the base burn, then each food and exercise from where the one before it
  // ended. `flow` has the steps in their order with their levels; what is worked out here is only
  // where they are drawn. Each column is a button over its bar and its type, and the lines are one
  // drawing behind all of them. Too many columns for the card scroll sideways. The net is no step:
  // it is a mark at the level where the day ended, with its words beside it.
  function flowChart({ low, high, steps }) {
    if (!steps.length) return null;
    const columns = steps.filter(({ kind }) => kind !== 'net').map((step) => {
      const { kind, kcal, title, icon, detail } = step;
      const bar = kcal !== 0 && svg('rect', { class: `bar ${kind}`, rx: 3 });
      const value = svg('text', { x: '50%' }, sign(kcal));
      const plot = svg('svg', { class: 'step-plot', 'aria-hidden': 'true' }, bar, value);
      const props = { class: 'step-column', testid: 'dash-step', 'data-kind': kind,
        'aria-label': `${title}, ${detail && `${detail}, `}${sign(kcal)} kcal` };
      const shown = [plot, el('span', { class: 'step-type' }, typeIcon(icon), el('span', {}, title))];
      return { ...step, bar, value, plot, button: detail
        ? describing(props, shown, el('span', { class: 'description' }, tied(detail)))
        : el('div', { ...props, role: 'img' }, shown) };
    });
    const net = steps.find(({ kind }) => kind === 'net');
    const mark = svg('rect', { rx: 2 });
    const word = svg('text', {});
    const end = net && svg('svg', { class: 'flow-end', role: 'img', 'aria-label': `Net, ${sign(net.kcal)} kcal`, testid: 'dash-flow-end' }, mark, word);
    const lines = svg('svg', { class: 'flow-lines', 'aria-hidden': 'true' });
    const track = el('div', { class: 'flow-track' }, lines,
      el('div', { class: 'steps' }, columns.map(({ button }) => button), end));
    const scroller = el('div', { class: 'flow', role: 'group', 'aria-label': 'The day step by step', testid: 'dash-flow' }, track);
    const root = el('div', { class: 'flow-frame' }, scroller);

    // The description stands under the types, as near the middle of its column as the card allows,
    // so that it covers nothing of the chart. A column that is tapped or reached with the keyboard
    // is brought into view sideways first, because scrolling closes the description, and then the
    // page moves as far as the description needs. One that is only pointed at stays under the pointer.
    let opened = 0;
    const place = ({ currentTarget: button, type, pointerType }) => {
      if (told !== button) return;
      const box = (node) => node.getBoundingClientRect();
      const frame = box(root);
      const bring = type === 'focus' ? button.matches(':focus-visible') : pointerType === 'touch';
      if (bring) {
        const { left, right } = box(button);
        scroller.scrollLeft += Math.min(left - frame.left - 28, 0) || Math.max(right - frame.right + 28, 0);
      }
      opened = scroller.scrollLeft;
      const words = button.querySelector('.description');
      const column = box(button);
      const left = column.left + column.width / 2 - frame.left - words.offsetWidth / 2;
      words.style.left = `${Math.max(0, Math.min(left, frame.width - words.offsetWidth))}px`;
      words.style.top = `${box(button.querySelector('.step-type')).bottom + 4 - frame.top}px`;
      const below = box(words).bottom + 4 - box(page.body).bottom;
      if (bring && below > 0) page.body.scrollTop += below;
    };
    for (const { button } of columns) {
      for (const event of ['pointerenter', 'focus', 'click']) button.addEventListener(event, place);
    }
    const edges = () => {
      root.classList.toggle('more-before', scroller.scrollLeft > 1);
      root.classList.toggle('more-after', scroller.scrollLeft + scroller.clientWidth < scroller.scrollWidth - 1);
    };
    scroller.addEventListener('scroll', () => {
      edges();
      if (track.contains(told) && Math.abs(scroller.scrollLeft - opened) > 1) tell(null, false);
    });

    root.redraw = (width) => {
      if (root.contains(told)) tell(null, false);  // its description would keep its old place
      const text = parseFloat(getComputedStyle(columns[0].value).fontSize);
      const least = 64 * text / 12;  // as wide as enlarged text needs
      const room = 1.5 * text;       // for a value over the highest bar
      const wide = width >= 600;
      const height = wide ? 120 : 96;
      const count = columns.length;
      // The mark and its words after the last column and a connector as long as the others. The
      // figure is left out where the same one in the card's title is near.
      word.textContent = !net ? '' : wide ? `Net ${sign(net.kcal)}` : 'Net';
      const long = wide ? 24 : 16;
      const gap = 6;
      const after = net ? long + gap + Math.ceil(word.getComputedTextLength()) + 4 : 0;
      const all = count + (net ? 0.19 : 0);
      const fits = all * least + after <= width;
      // A half column at the edge says that there is more.
      const shown = Math.floor(width / least - 0.5);
      const share = fits ? Math.min((width - after) / all, Math.max(least, 130)) : shown ? width / (shown + 0.5) : least;
      const thick = Math.round(Math.min(share * 0.62, 72));
      const whole = all * share + after;
      const aside = Math.max(0, (width - whole) / 2);
      const y = (level) => room + Math.round(high === low ? height / 2 : height * (high - level) / (high - low));
      const on = (level) => y(level) - 0.5;  // a line of one whole pixel
      const edge = (index, side) => share * (index + 0.5) + side * thick / 2;
      const start = Math.round(all * share);

      track.style.width = `${whole}px`;
      if (fits) scroller.removeAttribute('tabindex');
      else scroller.tabIndex = 0;
      for (const { bar, value, plot, button, from, to } of columns) {
        const size = Math.max(Math.abs(y(from) - y(to)), 2);
        const top = to > from ? y(from) - size : y(from);
        button.style.width = `${share}px`;
        plot.setAttribute('height', room + height);
        if (bar) make(bar, { x: (share - thick) / 2, y: top, width: thick, height: size }, []);
        value.setAttribute('y', (bar ? top : y(to)) - 5);
      }
      if (net) {
        const level = on(net.to);
        // Beside the mark, and off the zero line when that is too near: on the net's side of it.
        const free = 0.8 * text;
        const middle = Math.abs(level - on(0)) >= free ? level : on(0) + (net.to < 0 ? free : -free);
        make(end, { width: whole - count * share, height: room + height }, []);
        make(mark, { x: start - count * share, y: y(net.to) - 2, width: long, height: 4 }, []);
        make(word, { x: start - count * share + long + gap, y: middle + 0.36 * text }, []);
      }
      const connector = (x1, x2, level) => svg('line', { class: 'connector', x1, x2, y1: on(level), y2: on(level) });
      const from = (index) => edge(index, columns[index].bar ? 1 : -1);
      lines.setAttribute('height', room + height);
      lines.replaceChildren(
        svg('line', { class: 'zero', x1: -aside, x2: whole + aside, y1: on(0), y2: on(0) }),
        ...columns.slice(1).map((_, index) => connector(from(index), edge(index + 1, -1), columns[index].to)),
        ...(net ? [connector(from(count - 1), start, net.to)] : []));
      edges();
    };
    resizes.observe(root);
    return root;
  }

  // The chart, and on request what it is made of.
  function burnedCard(day, targets) {
    const { food, exercise, totals, flow } = day;
    const counts = [[food.length, 'food'], [exercise.length, 'exercise']].filter(([count]) => count)
      .map(([count, word]) => `${count} ${word}${count === 1 ? '' : 's'}`).join(' \u00b7 ');
    const above = new Set(targets.map(({ name }) => name));
    const others = food.length ? NUTRIENTS.filter(({ key }) => !above.has(key)) : [];
    const button = el('button', { type: 'button', class: 'fold', testid: 'dash-lists-toggle', 'aria-controls': 'dash-lists' }, counts,
      svg('svg', { viewBox: '0 0 20 20', width: 20, height: 20, 'aria-hidden': 'true' }, svg('path', { d: 'M5 8l5 5 5-5' })));
    const lists = el('div', { class: 'lists', id: 'dash-lists' },
      others.length > 0 && el('p', { class: 'aside', testid: 'dash-others' }, others.flatMap(({ key, label, unit }, index) =>
        [index > 0 && ' \u00b7 ', el('span', { class: 'amount' }, `${label} ${totals[key]} ${unit}`)])),
      panel('food', 'Food', NUTRIENTS, food, totals.kcal_eaten),
      panel('exercise', 'Exercise', [], exercise, -totals.kcal_burned));

    let open = recall(LISTS_KEY) === 'open';
    const draw = () => {
      button.setAttribute('aria-expanded', String(open));
      lists.hidden = !open;
    };
    button.addEventListener('click', () => {
      open = !open;
      remember(LISTS_KEY, open ? 'open' : 'folded');
      draw();
    });
    draw();
    const net = flow.steps.find(({ kind }) => kind === 'net');
    return card(null, { testid: 'dash-burned' }, el('div', { class: 'flow-head' }, el('h3', {}, 'Eaten and burned'),
      net && el('p', { testid: 'dash-net' }, el('span', { class: 'sr-only' }, `Net ${sign(net.kcal)} kcal`),
        el('span', { 'aria-hidden': 'true' }, el('strong', {}, sign(net.kcal)), ' kcal net'))), flowChart(flow), button, lists);
  }

  // ---------- line chart ----------

  // Round steps of at least a tenth, the precision of the figures.
  function ticks(low, high) {
    const rough = Math.max((high - low) / 3, 0.1);
    const power = 10 ** Math.floor(Math.log10(rough) + 1e-9);
    const step = [1, 2, 5, 10].find((times) => times * power >= rough * 0.999) * power;
    const first = Math.floor(low / step + 1e-6);
    const last = Math.max(Math.ceil(high / step - 1e-6), first + 1);
    const digits = Math.max(0, -Math.floor(Math.log10(step) + 1e-9));
    return Array.from({ length: last - first + 1 }, (_, index) => {
      const value = (first + index) * step;
      return { value, label: value.toFixed(digits) };
    });
  }

  // `points` are {date, value}, oldest first, placed by date between `start` and `end`. The
  // last value is written beside its point; pointing at the chart shows the nearest one above
  // it instead. Every value is also in text near the chart.
  function lineChart({ points, start, end, unit, label, height }) {
    const suffix = unit === '%' ? '%' : unit ? ` ${unit}` : '';
    const text = ({ value }) => `${value}${suffix}`;
    const root = svg('svg', {
      class: 'chart', width: '100%', height, role: 'img',
      'aria-label': `${label}: ${points.map((point) => `${fullDate(point.date)} ${text(point)}`).join(', ')}`,
    });
    const values = points.map((point) => point.value);
    const scale = ticks(Math.min(...values), Math.max(...values));
    const low = scale[0].value;
    const high = scale.at(-1).value;
    const top = 26;
    const bottom = height - 24;
    const left = 14 + 7 * Math.max(...scale.map((tick) => tick.label.length));
    const beside = 14 + 8 * text(points.at(-1)).length;  // room for the last value
    const oneYear = start.slice(0, 4) === end.slice(0, 4);
    const axisDate = oneYear ? shortDate : (iso) => format(parse(iso), { year: 'numeric', month: 'short' });

    function draw(width) {
      const right = width - beside;
      const days = (iso) => daysBetween(start, iso);
      const x = (iso) => (start === end ? (left + right) / 2 : left + 8 + (right - left - 16) * days(iso) / days(end));
      const y = (value) => bottom - (bottom - top) * (value - low) / (high - low);
      const spots = points.map((point) => ({ point, x: x(point.date), y: y(point.value) }));
      const last = spots.at(-1);
      const crosshair = svg('line', { class: 'crosshair', y1: top, y2: bottom, visibility: 'hidden' });
      const dot = svg('circle', { class: 'dot', r: 4.5 });
      const value = svg('text', { class: 'chart-value' });

      const pick = (spot, near) => {
        crosshair.setAttribute('visibility', near ? 'visible' : 'hidden');
        crosshair.setAttribute('x1', spot.x);
        crosshair.setAttribute('x2', spot.x);
        dot.setAttribute('cx', spot.x);
        dot.setAttribute('cy', spot.y);
        value.textContent = near ? `${text(spot.point)} · ${(oneYear ? shortDate : fullDate)(spot.point.date)}` : text(spot.point);
        const room = value.getComputedTextLength();
        value.setAttribute('x', near ? Math.min(Math.max(spot.x - room / 2, left), width - room) : spot.x + 12);
        value.setAttribute('y', near ? 14 : spot.y + 5);
      };

      root.replaceChildren(
        ...scale.map((tick) => svg('g', {},
          svg('line', { class: 'grid', x1: left, x2: right, y1: y(tick.value), y2: y(tick.value) }),
          svg('text', { class: 'axis', x: left - 8, y: y(tick.value) + 4, 'text-anchor': 'end' }, tick.label))),
        svg('text', { class: 'axis', x: x(start), y: height - 4, 'text-anchor': start === end ? 'middle' : 'start' }, axisDate(start)),
        start === end ? '' : svg('text', { class: 'axis', x: x(end), y: height - 4, 'text-anchor': 'end' }, axisDate(end)),
        crosshair,
        svg('polyline', { class: 'line', points: spots.map((spot) => `${spot.x},${spot.y}`).join(' ') }),
        // Too close together to tell apart, the points are left to the line.
        ...(spots.length > 14 ? [] : spots.map((spot) => svg('circle', { class: 'dot', cx: spot.x, cy: spot.y, r: 4.5 }))),
        dot, value);
      pick(last, false);

      const point = (event) => {
        const at = event.clientX - root.getBoundingClientRect().left;
        pick(spots.reduce((best, spot) => (Math.abs(spot.x - at) < Math.abs(best.x - at) ? spot : best)), true);
      };
      root.onpointermove = point;
      root.onpointerdown = point;
      root.onpointerleave = () => pick(last, false);
    }

    root.redraw = draw;
    resizes.observe(root);
    return root;
  }

  // ---------- tables that become blocks on a phone ----------

  // `columns` are {label, style?}; `rows` are {head, cells, blank?} with a cell per column or null.
  function table(corner, columns, rows, props) {
    // The roles are written out because a table laid out as blocks loses its own.
    return el('table', { class: 'grid-table', role: 'table', ...props },
      el('thead', { role: 'rowgroup' }, el('tr', { role: 'row' }, [{ label: corner }, ...columns].map(({ label }) =>
        el('th', { role: 'columnheader', scope: 'col' }, label)))),
      el('tbody', { role: 'rowgroup' }, rows.map(({ head, cells, blank }) =>
        el('tr', { role: 'row', class: blank && 'blank' }, el('th', { role: 'rowheader', scope: 'row' }, head),
          cells.map((cell, index) =>
            el('td', { role: 'cell', class: columns[index].style, 'data-label': columns[index].label }, cell))))));
  }

  // ---------- the day ----------

  // A panel with what was eaten or burned: its count and signed total, then the items, all alike.
  function panel(name, title, nutrients, records, kcal) {
    if (!records.length) return null;
    return el('section', { class: `record-panel ${name}`, testid: `dash-${name}` },
      el('div', { class: 'panel-head' }, el('h4', {}, title),
        el('span', {}, `${records.length} ${records.length === 1 ? 'item' : 'items'}`), signed(kcal)),
      el('ul', { class: 'items' }, records.map((record) => el('li', { class: 'item', 'data-id': record.id },
        el('span', { class: 'item-icon' }, typeIcon(record.icon)),
        // Without a detail the title is all there is to say, and stands in its place.
        record.detail && el('span', { class: 'item-type' }, record.title),
        el('span', { class: 'item-name' }, tied(record.detail || record.title)),
        amount(record.kcal, 'kcal'),
        nutrients.length > 0 && el('dl', { class: 'nutrients' }, nutrients.map(({ key, label, unit }) =>
          el('div', {}, el('dt', {}, label), el('dd', {}, amount(record[key], unit)))))))));
  }

  function summaryCard(summary) {
    const at = new Date(summary.confirmed_at);
    return card('Day summary', { testid: 'dash-summary' }, el('p', { class: 'summary-text' }, summary.text),
      el('p', { class: 'aside' }, `Confirmed ${format(at, { ...FULL, hour: 'numeric', minute: '2-digit' })}`));
  }

  // An arrow for the direction and the size without its sign.
  function direction(value) {
    const [way, shape] = value < 0 ? ['down', 'M10 3v14M4 11l6 6 6-6']
      : value > 0 ? ['up', 'M10 17V3M4 9l6-6 6 6'] : ['level', 'M3 10h14'];
    return { way, size: Math.abs(value),
      arrow: svg('svg', { viewBox: '0 0 20 20', width: 26, height: 26, 'aria-hidden': 'true' }, svg('path', { d: shape })) };
  }

  // The day it is compared with shows on hover, tap or focus, with its year when the same date came
  // again in between.
  function weightChange(date, unit, change) {
    if (!change) return null;
    const { value, since } = change;
    const from = (since <= moved(date, -365) ? fullDate : shortDate)(since);
    const { way, size, arrow } = direction(value);
    const words = `${value ? `${way} ${size} ${unit}` : 'no change'} since ${from}`;
    return el('button', { type: 'button', class: 'change', testid: 'dash-weight-change', 'data-way': way, 'aria-label': words },
      arrow, amount(size, unit), el('span', { class: 'change-detail' }, words));
  }

  // The weigh-ins of the days up to this one, placed by date, without an axis or figures: the
  // space between the lowest and the highest is always the same. `weight_trend` is {days, start,
  // end, unit, points}, oldest first.
  function weightLine({ days, start, end, unit, points }) {
    if (!points.length) return null;
    const values = points.map(({ value }) => value);
    const [low, high] = [Math.min(...values), Math.max(...values)];
    const spots = points.map(({ date, value }) => ({
      date,
      x: `${100 * daysBetween(start, date) / daysBetween(start, end)}%`,
      y: `${low === high ? 50 : 100 * (high - value) / (high - low)}%`,
    }));
    const on = ({ date, value }) => `${value} ${unit} on ${shortDate(date)}`;
    const many = points.length > 1;
    const words = `${points.length} weigh-in${many ? 's' : ''} in the ${days} days to ${shortDate(end)}, `
      + (many ? `from ${on(points[0])} to ${on(points.at(-1))}` : on(points[0]));
    return svg('svg', { class: 'weight-line', role: 'img', 'aria-label': words, 'data-testid': 'dash-weight-line' },
      spots.slice(1).map((spot, index) => svg('line', { x1: spots[index].x, y1: spots[index].y, x2: spot.x, y2: spot.y })),
      spots.map(({ date, x, y }) => svg('circle', { class: date === end && 'now', cx: x, cy: y, r: date === end ? 3 : 2 })));
  }

  function drawDay(day) {
    if (!day.has_records && !day.weight && !day.summary && !day.targets.length) return [none()];
    const budget = day.targets.find(({ name }) => name === 'kcal');
    const targets = day.targets.filter((row) => row !== budget);
    const weight = card('Weight', { testid: 'dash-weight' }, el('div', { class: 'weight' }, day.weight
      ? [el('p', { class: 'weight-value' }, amount(day.weight.value, day.weight.unit)),
        weightChange(day.date, day.weight.unit, day.weight_change)]
      : el('p', { class: 'none' }, 'No weigh-in'), weightLine(day.weight_trend)));
    return [
      el('div', { class: 'top' }, caloriesCard(day, budget), weight),
      targetsCard(targets),
      day.has_records && burnedCard(day, targets),
      day.summary && summaryCard(day.summary),
    ];
  }

  // ---------- the week ----------

  const placed = (node, percent) => { node.style.bottom = `${percent}%`; return node; };

  // Seven columns, the days from left to right, in the same places in every card of the week. What a
  // button in them has to say stands above them, over its day, and beside the card's name where that
  // is in the same line. Where that is scrolled out of view, it stands under them. In a window too
  // low for both, it covers the end of the chart that is away from the button.
  function weekChart(name, columns, back) {
    const chart = el('div', { class: 'week-chart', role: 'group', 'aria-label': name.textContent },
      back && el('div', { class: 'week-back', 'aria-hidden': 'true' }, back), columns);
    chart.place = () => {
      const words = told.querySelector('.description');
      const box = (node) => node.getBoundingClientRect();
      words.classList.remove('under');
      words.style.translate = '';
      const [area, frame, head, at, day] = [page.body, chart, name, told, told.closest('.week-column')].map(box);
      let own = box(words);
      const beside = own.top >= area.top && head.bottom > own.top && head.right > frame.left;
      if (own.top < area.top) {
        words.classList.add('under');
        own = box(words);
        const upper = at.top + at.bottom < area.top + area.bottom;
        if (own.bottom > area.bottom) words.style.translate = `0 ${(upper ? area.bottom - 4 - own.height : area.top + 4) - own.top}px`;
      }
      const left = day.left + day.width / 2 - own.width / 2 - frame.left;
      words.style.left = `${Math.max(beside ? head.right + 8 - frame.left : 0, Math.min(left, frame.width - own.width))}px`;
    };
    let drawnFor = 0;
    chart.redraw = (width) => {
      if (drawnFor && width !== drawnFor && chart.contains(told)) tell(null, false);  // the words would keep their old place
      drawnFor = width;
    };
    resizes.observe(chart);
    return chart;
  }

  function weekCard({ title, headline, testid, missing }, columns, back) {
    const name = el('h3', {}, title);
    const chart = weekChart(name, columns, back);
    return el('section', { class: 'card week-card', testid }, el('div', { class: 'week-head' }, name, headline),
      missing ? el('div', { class: 'week-missing' }, chart, el('p', { class: 'none' }, missing)) : chart);
  }

  // A name and two views to choose from. What has no goals to show says so at its second press
  // instead, until the next thing that is done or for a while, and `choose` is not called for it.
  function weekSwitch(name, { label, choices, lacking, words }, choose) {
    const notice = el('p', { class: 'week-notice', role: 'status', testid: `dash-${lacking}-notice` });
    let timer = 0;
    const say = (text) => {
      clearTimeout(timer);
      notice.textContent = text;
      notice.classList.remove('above');
      const [area, frame, own] = [page.body, notice.parentNode, notice].map((node) => node.getBoundingClientRect());
      notice.classList.toggle('above', own.bottom + 4 > area.bottom && frame.top - own.height - 4 >= area.top);
      if (text) timer = setTimeout(say, 7000, '');
    };
    const others = hush;
    hush = () => { others?.(); if (notice.textContent) say(''); };
    const buttons = choices.map(([choice, title]) => el('button', {
      type: 'button', 'data-view': choice, testid: `dash-view-${choice}`,
      onclick: () => (words && choice === lacking ? say(words) : choose(choice)) }, title));
    const node = el('div', { class: 'week-switch' }, name, el('div', { class: 'tabs', role: 'group', 'aria-label': label }, buttons), notice);
    node.mark = (choice) => { for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.view === choice)); };
    return node;
  }

  const columnClass = ({ state }) => `week-column is-${state}`;

  const dayLetters = ({ date }) => [el('span', {}, weekday(date, 'short')), el('span', {}, weekday(date, 'narrow'))];

  // A day of a chart with one figure for each: `marks` is what is drawn, `words` what it says.
  function weekColumn(day, marks, words) {
    const shown = [el('span', { class: 'week-plot' }, marks), el('span', { class: 'week-day', 'aria-hidden': 'true' }, dayLetters(day))];
    const props = { class: columnClass(day), 'data-date': day.date };
    return words ? describing({ ...props, 'aria-label': `${weekday(day.date, 'long')}, ${words}` }, shown,
      el('span', { class: 'description' }, words)) : el('div', props, shown);
  }

  const tick = (label, at) => placed(el('span', { class: 'week-tick' }, label), at);

  // What the week adds up to, in the way of Day's change of weight.
  function weekSummary({ net, weight }) {
    const half = (title, testid, value, note) => el('div', { class: 'week-half', testid },
      el('h3', {}, title), value, el('p', { class: 'aside' }, note));
    const sum = net.value !== null && direction(net.value);
    return el('section', { class: 'card week-summary', testid: 'dash-week-summary' },
      half('Net calories', 'dash-week-net', sum && el('p', { class: 'change', 'data-way': sum.way },
        el('span', { class: 'sr-only' }, sum.way), sum.arrow, amount(sum.size, net.unit)), net.note),
      half('Weight', 'dash-week-weight', weight.change ? weightChange(weight.date, weight.unit, weight.change)
        : weight.value !== null && el('p', { class: 'change alone' }, amount(weight.value, weight.unit)), weight.note));
  }

  // The line goes from one weigh-in to the next, over the days without one.
  function weekWeight({ days, weight_line: line }) {
    const title = 'Weigh-ins';
    const testid = 'dash-week-line';
    if (!line) return card(title, { testid }, el('p', { class: 'none' }, 'No weigh-ins'));
    const up = (value) => 100 * (value - line.low) / (line.high - line.low);
    const spots = line.points.flatMap((point, index) => (point
      ? [{ x: `${100 * (index + 0.5) / 7}%`, y: `${100 - up(point.value)}%` }] : []));
    return weekCard({ title, testid },
      line.points.map((point, index) => weekColumn(days[index],
        point && placed(el('span', { class: 'week-point' }), up(point.value)), point?.label)),
      [line.ticks.map(({ value, label }) => [placed(el('span', { class: 'week-grid' }), up(value)), tick(label, up(value))]).flat(),
        svg('svg', { class: 'week-line', width: '100%', height: '100%' }, spots.slice(1).map((spot, index) =>
          svg('line', { x1: spots[index].x, y1: spots[index].y, x2: spot.x, y2: spot.y })))].flat());
  }

  // The week's calories in two views that take the same room, so that nothing moves between them:
  // against the budget of each day, and what was burned and eaten, with the net above.
  function weekCalories({ calories }) {
    if (!calories) return null;
    const { days, headline, share, high, high_pct: highPct, no_goal: noGoal } = calories;
    const name = el('h3', {}, 'Calories');
    const column = (day, marks) => {
      const long = weekday(day.date, 'long');
      return el('div', { class: columnClass(day), 'data-date': day.date }, marks,
        day.state === 'future' ? el('span', { class: 'week-day' }, dayLetters(day))
          : el('button', { type: 'button', class: 'week-day', 'aria-label': `Open ${long}`,
            onclick: () => go({ tab: 'day', date: day.date, from: day.date }) }, dayLetters(day)));
    };
    const none = (words) => words && el('span', { class: 'week-none' }, words);
    const lay = (view, lead, columns, back) => el('div', { class: 'week-view', 'data-shows': view },
      el('div', { class: 'week-lead' }, lead), weekChart(name, columns, back));

    // Eaten in percent of the day's own budget, so that the line is at the same height every day.
    const line = () => placed(el('span', { class: 'week-goal' }), 10000 / highPct);
    const goalView = () => lay('goal', [headline && el('p', { class: 'week-figure' }, headline.note), share && el('p', { class: 'aside' }, share)],
      days.map((day, index) => {
        const { goal, eaten, budget } = day;
        const bar = goal?.pct > 0 && el('span', { class: 'week-bar' });
        if (bar) {
          bar.style.height = `${100 * goal.pct / highPct}%`;
          bar.style.background = levelColor({ kind: 'limit', eaten: eaten.kcal, budget });
        }
        const marks = [el('span', { class: 'week-net' }, goal?.note),
          el('span', { class: 'week-plot' }, bar, eaten && !goal && el('span', { class: 'week-dash' },
            el('span', { class: 'sr-only' }, `${weekday(day.date, 'long')}, no calorie target`)),
            none(!eaten && day.state !== 'future' && 'no food'), line(),
            index === 0 && el('span', { 'aria-hidden': 'true' }, tick('100%', 10000 / highPct)))];
        return column(day, goal ? describing({ class: 'week-aim', 'aria-label': `${weekday(day.date, 'long')}, ${goal.spoken}` }, marks,
          el('span', { class: 'description' }, goal.detail)) : marks);
      }));

    const stack = (day, side) => el('div', { class: `week-stack ${side}` }, day[side]?.parts.filter(({ kcal }) => kcal).map(({ type, icon, kcal, detail }) => {
      const part = describing({ class: type === 'base' ? 'week-part base' : 'week-part', 'data-type': type,
        'aria-label': `${weekday(day.date, 'long')}, ${detail}` },
        el('span', { class: 'week-fill' }, typeIcon(icon)), el('span', { class: 'description' }, detail));
      part.style.height = `${100 * kcal / high}%`;
      return part;
    }));
    const has = (side) => days.some((day) => day[side] !== null);
    const key = (side, words) => has(side) && el('li', { class: side }, words);
    const breakdown = () => lay('breakdown', el('ul', { class: 'week-legend' }, key('burned', 'Burned'), key('eaten', 'Eaten')),
      days.map((day) => column(day, [
        el('span', { class: 'week-net' }, day.net !== null && [el('span', { class: 'sr-only' },
          `${weekday(day.date, 'long')}, burned ${day.burned.kcal}, eaten ${day.eaten.kcal}, net `), sign(day.net)]),
        el('div', { class: 'week-plot' }, stack(day, 'burned'), stack(day, 'eaten'), el('div', { class: 'week-over' }, none(day.note)))])),
      has('net') && el('span', { class: 'week-net-name' }, 'Net'));

    const views = [!noGoal && goalView(), breakdown()].filter(Boolean);
    const show = (choice) => {
      head.mark(choice);
      for (const view of views) view.classList.toggle('away', view.dataset.shows !== choice);
    };
    const head = weekSwitch(name, { label: 'Show calories as', lacking: 'goal', words: noGoal,
      choices: [['goal', 'Goal'], ['breakdown', 'Breakdown']] }, (choice) => {
      if (noGoal) return;  // the only view there is; what was chosen before is kept
      remember(CALORIES_KEY, choice);
      tell(null, false);  // a description would show also in the view that is hidden
      show(choice);
    });
    show(noGoal || recall(CALORIES_KEY) === 'breakdown' ? 'breakdown' : 'goal');
    return el('section', { class: 'card week-card', testid: 'dash-week-calories' }, head, el('div', { class: 'week-views' }, views));
  }

  // One item against its goal on each day, as amounts or as percents of the goal. The goal's line
  // runs over the days that have one and steps where it changes.
  function tracker(item, week, percent) {
    const { title, name, unit, kind, average, pct, pct_note: note, no_goal: noGoal } = item;
    const whole = percent ? item.high_pct : item.high;
    const level = ({ goal }) => (goal === null ? null : 100 * (percent ? 100 : goal) / whole);
    const columns = item.days.map((day, index) => {
      const { amount: eaten, goal, detail } = day;
      const value = percent ? day.pct : eaten;
      const [at, before] = [level(day), index ? level(item.days[index - 1]) : null];
      const marks = [];
      if (value > 0) {
        const bar = el('span', { class: 'week-bar' });
        bar.style.height = `${100 * value / whole}%`;
        if (goal !== null) bar.style.background = levelColor({ kind, eaten, budget: goal });
        marks.push(bar);
      } else if (percent && eaten !== null && goal === null) marks.push(el('span', { class: 'week-dash' }));
      if (at !== null) marks.push(placed(el('span', { class: 'week-goal' }), at));
      if (at !== null && before !== null && before !== at) {
        const rise = placed(el('span', { class: 'week-rise' }), Math.min(before, at));
        rise.style.height = `${Math.abs(before - at)}%`;
        marks.push(rise);
      }
      return weekColumn(week[index], marks, detail);
    });
    const last = item.days.findLast(({ goal }) => goal !== null);
    const missing = percent && noGoal;
    const figure = percent ? pct !== null && [amount(pct, '%'), note && el('span', { class: 'unit' }, ` \u00b7 ${note}`)]
      : average !== null && [amount(average, unit), el('span', { class: 'unit' }, ' a day')];
    return weekCard({
      title, missing, testid: `dash-tracker-${name}`,
      headline: !missing && el('p', { class: 'week-figure' }, figure || '\u2014'),
    }, columns, last && tick(percent ? '100%' : last.goal, level(last)));
  }

  // One switch for all. Without any goal they stay on the amounts; what was chosen before is kept for
  // the weeks with one.
  function weekTrackers({ trackers: all, days, no_goals: noGoals }) {
    if (!all.length) return null;
    const list = el('div', { class: 'trackers' });
    const head = weekSwitch(el('h3', {}, 'Nutrients'), { label: 'Show nutrients as', lacking: 'percent', words: noGoals,
      choices: [['amount', 'Amount'], ['percent', '% of goal']] }, (choice) => {
      remember(TRACKERS_KEY, choice);
      draw(choice);
    });
    const draw = (choice) => {
      head.mark(choice);
      list.replaceChildren(...all.map((item) => tracker(item, days, choice === 'percent')));
    };
    draw(!noGoals && recall(TRACKERS_KEY) === 'percent' ? 'percent' : 'amount');
    return el('section', { class: 'week-trackers', testid: 'dash-trackers' }, head, list);
  }

  // The types of a week's food or exercise, the largest first, as the server orders them.
  function typesCard(name, title, { rows, count: all, kcal }) {
    return rows.length > 0 && el('section', { class: `card types ${name}`, testid: `dash-week-${name}` },
      el('div', { class: 'types-head' }, el('h3', {}, title, all && el('span', { class: 'unit' }, ` ${all}\u00d7`)), amount(kcal, 'kcal')),
      el('ul', { class: 'items' }, rows.map(({ type, title: word, icon, count, kcal: sum, pct, detail }) => {
        const share = pct > 0 && el('span', { class: 'type-share', 'aria-hidden': 'true' }, el('span', {}));
        if (share) share.firstChild.style.width = `${pct}%`;
        return el('li', { class: 'type', 'data-type': type },
          el('span', { class: 'item-icon' }, typeIcon(icon)),
          el('span', { class: 'type-name' }, word, el('span', { class: 'unit' }, ` ${count}\u00d7`)),
          detail && el('span', { class: 'type-detail' }, tied(detail)), share,
          amount(sum, 'kcal'), Number.isFinite(pct) && el('span', { class: 'type-pct' }, `${pct}%`));
      })));
  }

  function drawWeek(week) {
    if (week.empty) return [none()];
    const types = [typesCard('food', 'Food', week.food_types), typesCard('exercise', 'Exercise', week.exercise)];
    return [
      weekSummary(week),
      weekWeight(week),
      weekCalories(week),
      weekTrackers(week),
      types.some(Boolean) && el('div', { class: 'pair' }, types),
    ];
  }

  // ---------- the month and the scans ----------

  function weightTrend({ start, end, weight: { unit, points, change } }) {
    return card('Weight', { testid: 'dash-weight-trend' }, !points.length ? none() : [
      change !== null && el('p', { class: 'aside' },
        `Change from ${shortDate(points[0].date)} to ${shortDate(points.at(-1).date)}: `, amount(change, unit)),
      lineChart({ points, start, end, unit, label: 'Weight', height: 190 }),
      el('ul', { class: 'points' }, points.toReversed().map((point) =>
        el('li', {}, el('span', {}, shortDate(point.date)), amount(point.value, unit)))),
    ]);
  }

  function drawMonth(period) {
    const { averages, days_with_records: counted, per_day: days } = period;
    if (!counted && !period.weight.points.length) return [none()];
    // The columns are the figures with Net after the calories it is made of.
    const columns = FIGURES.toSpliced(2, 0, { name: 'net', label: 'Net', unit: 'kcal' });
    const cell = (day, { key, unit }) => (key ? amount(day[key], unit)
      : day.energy.net === null ? '-' : signed(day.energy.net));
    const open = (date) => el('button', { type: 'button', class: 'day-link', onclick: () => go({ tab: 'day', date }) }, dayName(date));
    return [
      card('Average', { testid: 'dash-averages' }, averages ? [
        el('p', { class: 'aside' }, `Per day over ${counted} ${counted === 1 ? 'day' : 'days'} with records`),
        figures(averages),
      ] : none()),
      weightTrend(period),
      counted > 0 && card('Days', { testid: 'dash-days' }, table('Day',
        columns.map(({ label, name, unit }) => ({
          label, style: name === 'carbs' || name === 'fiber' ? 'quarter minor' : unit === 'g' && 'quarter',
        })),
        days.toReversed().map((day) => ({
          head: open(day.date),
          blank: !day.has_records,
          cells: columns.map((column) => day.has_records && cell(day, column)),
        })))),
    ];
  }

  function drawScans({ unit, scans, change }) {
    if (!scans.length) return [none()];
    const unitOf = (field) => (field === 'body_fat_pct' ? '%' : unit);
    const charts = SCAN_CHARTS.map(([field, label]) => {
      const points = scans.filter((scan) => scan[field] !== null).map((scan) => ({ date: scan.date, value: scan[field] }));
      return card(label, {}, points.length ? lineChart({
        points, start: points[0].date, end: points.at(-1).date, unit: unitOf(field), label, height: 150,
      }) : none());
    });
    const cells = (of, units) => SCAN_COLUMNS.map(([field]) => of[field] !== null && amount(of[field], units(field)));
    const rows = scans.toReversed().map((scan) => ({
      head: [fullDate(scan.date), scan.method && el('span', { class: 'method' }, scan.method),
        scan.note && el('span', { class: 'method' }, scan.note)],
      cells: cells(scan, unitOf),
    }));
    if (change) {
      rows.push({
        head: ['Change', el('span', { class: 'method' }, `${fullDate(change.from)} to ${fullDate(change.to)}`)],
        // The difference of two percentages is in points, not in percent.
        cells: cells(change, (field) => (field === 'body_fat_pct' ? 'points' : unit)),
      });
    }
    return [
      el('div', { class: 'trio' }, charts),
      card('Scans', {}, table('Date', SCAN_COLUMNS.map(([, label]) => ({ label })), rows)),
    ];
  }

  // ---------- reading and navigation ----------

  async function read(path) {
    let response;
    try {
      response = await fetch(`v1/dashboard/${path}`, { cache: 'no-store' });
    } catch {
      throw new Error('Cannot reach the Diet Tracker server. Check that it is still running.');
    }
    const body = await response.json().catch(() => null);
    if (!response.ok || !body) {
      const error = new Error(body?.error?.message || `The server refused the request (${response.status}).`);
      throw Object.assign(error, { code: body?.error?.code });
    }
    return body;
  }

  // Once for the page. Without them the words stand alone, and the next reading tries again.
  async function readDrawings() {
    if (drawings.size) return;
    const text = await fetch('ui/icons.svg').then((response) => response.text(), () => '');
    const file = new DOMParser().parseFromString(text, 'image/svg+xml');
    drawings = new Map([...file.querySelectorAll('symbol')].map((symbol) => [symbol.id, symbol]));
  }

  // `title` is the name that the server gives a week, if it has one.
  function drawBar(date, title) {
    const now = today();
    for (const button of page.tabs) button.setAttribute('aria-pressed', String(button.dataset.tab === view.tab));
    const week = view.tab === 'week';
    const current = week ? monday(date) === monday(now) : date === now;
    const moves = week || view.tab === 'day';
    page.range.hidden = view.tab === 'scans';
    for (const [index, button] of page.steps.entries()) {
      button.hidden = !moves;
      button.disabled = week && index === 1 && current;
      button.setAttribute('aria-label', `${index ? 'Next' : 'Previous'} ${week ? 'week' : 'day'}`);
    }
    page.today.hidden = !moves || current;
    page.today.textContent = week ? 'This week' : 'Today';
    if (week) {
      const range = weekRange(monday(date));
      page.title.textContent = title || range;
      page.sub.textContent = title ? range : '';
    } else if (view.tab === 'month') {
      page.title.textContent = `Last ${MONTH_DAYS} days`;
      page.sub.textContent = `${shortDate(moved(now, 1 - MONTH_DAYS))} to ${fullDate(now)}`;
    } else {
      const near = date === now ? 'Today' : date === moved(now, -1) ? 'Yesterday' : null;
      page.title.textContent = near || format(parse(date), { weekday: 'long' });
      page.sub.textContent = near ? format(parse(date), { ...FULL, weekday: 'short' }) : fullDate(date);
    }
  }

  // Read the view on screen. What it held stays, dimmed, until the answer is here.
  async function refresh() {
    if (!page) return;
    const { tab } = view;
    const now = today();
    const date = view.date || now;
    const key = tab === 'day' ? `day ${date}` : tab === 'week' ? `week ${monday(date)}` : tab;
    latest += 1;
    const token = latest;
    if (tab !== 'week' || barred !== key) drawBar(date);  // a week's name comes with the answer, so the one there stays
    barred = key;
    page.body.setAttribute('aria-busy', 'true');
    let nodes = null;
    let failure = '';
    let unreadable = false;  // the records themselves, so nothing drawn from them stands any more
    try {
      const [data] = await Promise.all([
        read({ day: `day/${date}`, week: `week/${date}/${now}`, month: `period/${now}/${MONTH_DAYS}`, scans: 'scans' }[tab]),
        readDrawings()]);
      if (token !== latest) return;
      if (tab === 'week') drawBar(date, data.title);
      // The same again, as on coming back to the page: what is open or pressed there stays.
      const answer = JSON.stringify([drawings.size, data]);
      if (key !== drawn || answer !== source) {
        resizes.disconnect();
        unpick = hush = null;
        nodes = { day: drawDay, week: drawWeek, month: drawMonth, scans: drawScans }[tab](data);
        source = answer;
      }
    } catch (error) {
      if (token !== latest) return;
      failure = error.message;
      unreadable = ['records_invalid', 'records_unconverted'].includes(error.code);
    }
    page.body.removeAttribute('aria-busy');
    page.failure.textContent = failure && key === drawn && !unreadable ? `${failure} The figures below may be out of date.` : failure;
    page.notice.hidden = !failure;
    // Figures of another view or day never stay under the name of this one.
    if (nodes || key !== drawn || unreadable) {
      const flow = () => page.content.querySelector('.flow');
      const across = key === drawn && flow()?.scrollLeft;
      page.content.replaceChildren(...(nodes || []).filter(Boolean));
      if (across && flow()) {
        flow().parentNode.redraw(flow().clientWidth);  // it needs its width to be scrolled
        flow().scrollLeft = across;
      }
      page.content.dataset.testid = tab === 'scans' ? 'dash-scans' : 'dash-content';
      if (key !== drawn) page.body.scrollTop = 0;
      drawn = nodes ? key : '';
    }
  }

  function go(to) {
    Object.assign(view, { from: null }, to);
    const first = view.tab === 'week' ? monday : (date) => date;
    if (view.date && first(view.date) === first(today())) view.date = null;
    refresh();
  }

  const step = (way) => go({ date: moved(view.date || today(), view.tab === 'week' ? 7 * way : way), from: view.from });

  // On the way down: Safari on iPhone sends no click for what cannot be clicked.
  const letGo = ({ target }) => {
    hush?.();
    if (!target.closest('[data-slice]')) unpick?.();
    if (!told?.contains(target)) tell(null, false);
  };

  const escape = ({ key }) => {
    hush?.();
    if (key === 'Escape') tell(null, false);
  };

  const comeBack = () => { if (document.visibilityState === 'visible') refresh(); };

  function show(container) {
    hide();
    resizes = new ResizeObserver((changes) => {
      for (const { target, contentRect } of changes) if (contentRect.width) target.redraw(contentRect.width);
    });
    const tabs = TABS.map(([tab, label]) => el('button', {
      type: 'button', 'data-tab': tab, testid: `dash-tab-${tab}`, onclick: () => go({ tab, date: tab === 'week' ? view.from : null }),
    }, label));
    const arrow = (sign, testid, way) => el('button', {
      type: 'button', class: 'icon-button step', testid, onclick: () => step(way),
    }, sign);
    const steps = [arrow('‹', 'dash-prev', -1), arrow('›', 'dash-next', 1)];
    const title = el('strong', {});
    const sub = el('span', {});
    const back = el('button', { type: 'button', class: 'button', testid: 'dash-today', onclick: () => go({ date: null }) }, 'Today');
    const range = el('div', { class: 'range' }, steps[0],
      el('p', { class: 'range-text', testid: 'dash-date', 'aria-live': 'polite' }, title, ' ', sub), steps[1], back);
    const failure = el('p', {});
    const notice = el('div', { class: 'notice', role: 'alert', hidden: true }, failure,
      el('button', { type: 'button', class: 'button', onclick: refresh }, 'Try again'));
    const content = el('div', { class: 'dash-content' });
    const body = el('div', { class: 'dash-body' }, notice, content);
    page = { container, tabs, steps, range, title, sub, today: back, failure, notice, content, body };
    container.replaceChildren(
      el('div', { class: 'dash-bar' }, el('div', { class: 'tabs', role: 'group', 'aria-label': 'View' }, tabs), range), body);
    body.addEventListener('scroll', () => { hush?.(); keepInView(); });
    document.addEventListener('visibilitychange', comeBack);
    document.addEventListener('pointerdown', letGo);
    document.addEventListener('keydown', escape);
    refresh();
  }

  function hide() {
    if (!page) return;
    latest += 1;
    resizes.disconnect();
    document.removeEventListener('visibilitychange', comeBack);
    document.removeEventListener('pointerdown', letGo);
    document.removeEventListener('keydown', escape);
    page.container.replaceChildren();
    page = null;
    view.date = view.from = null;  // it opens on today the next time, in the same view
    drawn = barred = '';
    unpick = hush = null;
  }

  return { show, hide };
})();
