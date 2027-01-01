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
  const PERIODS = { week: 7, month: 30 };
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
  const LISTS_KEY = 'diet-tracker.day-lists';  // 'open' or 'folded', on this device only
  const SCAN_MASSES = [['total_mass', 'Total mass'], ['fat_mass', 'Fat mass'], ['lean_mass', 'Lean mass'],
    ['bone_mineral_content', 'Bone mineral'], ['visceral_fat', 'Visceral fat']];
  const SCAN_COLUMNS = [SCAN_MASSES[0], ['body_fat_pct', 'Body fat'], ...SCAN_MASSES.slice(1)];
  const SCAN_CHARTS = [['body_fat_pct', 'Body fat'], ['fat_mass', 'Fat mass'], ['lean_mass', 'Lean mass']];
  const DAY_MS = 86400000;

  const view = { tab: 'day', date: null };  // the day shown; null follows today
  let page = null;    // {tabs, nav, title, sub, today, notice, body} while shown
  let latest = 0;     // the last read begun; an answer to an earlier one is dropped
  let drawn = '';     // which view the body holds
  let resizes = null; // redraws the charts at their new width
  let unpick = null;  // lets go of the donut's slice when the pointer goes down elsewhere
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

  function tell(button, keep) {
    told?.classList.remove('open');
    button?.classList.add('open');
    told = button;
    kept = keep;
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
    button.addEventListener('blur', () => { if (told === button) tell(null, false); });
    return button;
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
  const shortDate = (iso) => format(parse(iso), { month: 'short', day: 'numeric' });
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

  // The columns of a day, each from one level to another. With a net they are one account: a
  // column starts where the one before it ended, and Net is what that comes to. Without one
  // nothing is added up, so each starts at zero.
  function account({ food, totals, energy: { resting, exercise, net } }) {
    let level = 0;
    const columns = [
      food.length > 0 && ['Eaten', totals.kcal_eaten, 'increase'],
      resting !== null && ['Base burn', -resting, 'decrease'],
      exercise > 0 && ['Exercise', -exercise, 'decrease'],
    ].filter(Boolean).map(([name, value, kind]) => {
      const from = net === null ? 0 : level;
      level = from + value;
      return { name, value, kind, from, to: level };
    });
    return net === null ? columns : [...columns, { name: 'Net', value: net, kind: 'outcome', from: 0, to: net }];
  }

  // Heights above the bottom for the levels: in proportion, but at least 2 apart, so that a small
  // step can be seen and still meets its neighbors.
  function heights(levels, height) {
    const sorted = [...new Set([0, ...levels])].sort((a, b) => a - b);
    if (sorted.length === 1) return new Map([[0, height / 2]]);
    const [low, high] = [sorted[0], sorted.at(-1)];
    const places = new Map();
    let least = 0;
    sorted.forEach((level, index) => {
      const place = height * (level - low) / (high - low);
      places.set(level, Math.min(Math.max(place, least), height - 2 * (sorted.length - 1 - index)));
      least = places.get(level) + 2;
    });
    return places;
  }

  // A small waterfall. Where a name or value does not fit under its column, each is a line of text.
  function waterfall(day) {
    const [gutter, height] = [28, 48];
    const columns = account(day);
    if (!columns.length) return null;  // only exercise, and it burned nothing
    const chained = columns.at(-1).kind === 'outcome';
    const places = heights(columns.map(({ to }) => to), height);
    const y = (level) => height - places.get(level);
    const plot = svg('svg', { width: '100%', height });
    const texts = columns.flatMap(({ name, value, kind }) => [
      el('span', { class: 'column-name', 'data-kind': kind }, name),
      el('span', { class: 'column-value', 'data-kind': kind }, sign(value))]);
    const chart = el('div', { class: 'waterfall', role: 'img', testid: 'dash-account',
      'aria-label': columns.map(({ name, value }) => `${name} ${sign(value)} kcal`).join(', ') },
      plot, el('div', { class: 'columns' }, el('span', { class: 'column-unit' }, 'kcal'), texts));
    const lines = el('ul', { class: 'account', hidden: true }, columns.map(({ name, value, kind }) =>
      el('li', { 'data-kind': kind }, el('span', {}, name), ' ', signed(value))));
    const root = el('div', { class: 'account-chart' }, chart, lines);

    root.redraw = (width) => {
      const room = (width - gutter) / columns.length;
      const thick = Math.min(room / 2, Math.max(40, width / 10));
      const left = (index) => gutter + room * (index + 0.5) - thick / 2;
      plot.replaceChildren(
        svg('line', { class: 'zero', x2: width, y1: y(0), y2: y(0) }),
        ...columns.flatMap(({ from, to, kind }, index) => (from === to ? [] : [
          chained && kind !== 'outcome'
            && svg('line', { class: 'connector', x1: left(index) + thick, x2: left(index + 1), y1: y(to), y2: y(to) }),
          svg('rect', { 'data-kind': kind, x: left(index), width: thick,
            y: Math.min(y(from), y(to)), height: Math.abs(y(from) - y(to)), rx: 2 })])).filter(Boolean));
      chart.hidden = false;
      lines.hidden = !texts.some((text) => text.scrollWidth > text.clientWidth);
      chart.hidden = !lines.hidden;
    };
    resizes.observe(root);
    return root;
  }

  // The chart, and on request what it is made of.
  function burnedCard(day, targets) {
    const { food, exercise, totals } = day;
    const counts = [[food.length, 'food'], [exercise.length, 'exercise']].filter(([count]) => count)
      .map(([count, word]) => `${count} ${word}${count === 1 ? '' : 's'}`).join(' \u00b7 ');
    const above = new Set(targets.map(({ name }) => name));
    const others = food.length ? NUTRIENTS.filter(({ key }) => !above.has(key)) : [];
    const button = el('button', { type: 'button', class: 'fold', testid: 'dash-lists-toggle', 'aria-controls': 'dash-lists' }, counts,
      svg('svg', { viewBox: '0 0 20 20', width: 20, height: 20, 'aria-hidden': 'true' }, svg('path', { d: 'M5 8l5 5 5-5' })));
    const lists = el('div', { class: 'lists', id: 'dash-lists' },
      others.length > 0 && el('p', { class: 'aside', testid: 'dash-others' }, others.flatMap(({ key, label, unit }, index) =>
        [index > 0 && ' \u00b7 ', el('span', { class: 'amount' }, `${label} ${totals[key]} ${unit}`)])),
      entries('Food', 'dash-food', food, foodRow), entries('Exercise', 'dash-exercise', exercise, exerciseRow));

    let open = false;
    try { open = localStorage.getItem(LISTS_KEY) === 'open'; } catch { /* storage unavailable */ }
    const draw = () => {
      button.setAttribute('aria-expanded', String(open));
      lists.hidden = !open;
    };
    button.addEventListener('click', () => {
      open = !open;
      try { localStorage.setItem(LISTS_KEY, open ? 'open' : 'folded'); } catch { /* storage unavailable */ }
      draw();
    });
    draw();
    return card('Eaten and burned', { testid: 'dash-burned' }, waterfall(day), button, lists);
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

  // ---------- the four views ----------

  // `describe` gives what stands in a row beside its calories, and under them.
  const entries = (title, testid, records, describe) => records.length > 0 && el('section', { testid },
    el('h4', {}, title), el('ul', { class: 'entries' }, records.map((record) => {
      const [what, under] = describe(record);
      return el('li', { class: 'entry', 'data-id': record.id }, what, amount(record.kcal, 'kcal'), under);
    })));

  const foodRow = (food) => [
    el('span', { class: 'entry-name' }, food.name),
    el('span', { class: 'entry-details' }, NUTRIENTS.map(({ key, label, unit, name }) =>
      el('span', { class: name }, `${label} `, amount(food[key], unit)))),
  ];

  // The icon of the type with the distance and minutes; type and own words show on hover, focus or
  // tap. For "other", and without a type that this page knows, the own words stand beside the icon.
  function exerciseRow({ type, name, minutes, distance, distance_unit: unit }) {
    const known = type !== 'other' && Object.hasOwn(EXERCISE_ICONS, type ?? '');
    const icon = svg('svg', { class: 'exercise-icon', viewBox: '0 -960 960 960',
      ...(known ? { 'aria-hidden': 'true' } : { role: 'img', 'aria-label': 'Other' }) },
      svg('path', { d: EXERCISE_ICONS[known ? type : 'other'] }));
    if (!known) return [el('span', { class: 'exercise-row' }, icon, el('span', { class: 'entry-name' }, name))];
    const label = type[0].toUpperCase() + type.slice(1);
    const amounts = [distance && amount(distance, unit), minutes && amount(minutes, 'min')].filter(Boolean);
    return [describing({ class: 'exercise-row', 'data-type': type, 'aria-label': `${label}, ${name}` },
      icon, el('span', {}, amounts[0], amounts.length > 1 && ' \u00b7 ', amounts[1]),
      el('span', { class: 'description' }, `${label} \u00b7 ${name}`))];
  }

  function summaryCard(summary) {
    const at = new Date(summary.confirmed_at);
    return card('Day summary', { testid: 'dash-summary' }, el('p', { class: 'summary-text' }, summary.text),
      el('p', { class: 'aside' }, `Confirmed ${format(at, { ...FULL, hour: 'numeric', minute: '2-digit' })}`));
  }

  // An arrow for the direction and the size of the change without its sign. The day it is
  // compared with shows on hover, tap or focus, with its year when the same date came again
  // in between.
  function weightChange({ date, weight, weight_change: change }) {
    if (!change) return null;
    const { value, since } = change;
    const from = (since <= moved(date, -365) ? fullDate : shortDate)(since);
    const [way, shape] = value < 0 ? ['down', 'M10 3v14M4 11l6 6 6-6']
      : value > 0 ? ['up', 'M10 17V3M4 9l6-6 6 6'] : ['level', 'M3 10h14'];
    const size = Math.abs(value);
    const words = `${value ? `${way} ${size} ${weight.unit}` : 'no change'} since ${from}`;
    return el('button', { type: 'button', class: 'change', testid: 'dash-weight-change', 'data-way': way, 'aria-label': words },
      svg('svg', { viewBox: '0 0 20 20', width: 26, height: 26, 'aria-hidden': 'true' }, svg('path', { d: shape })),
      amount(size, weight.unit), el('span', { class: 'change-detail' }, words));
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
      ? [el('p', { class: 'weight-value' }, amount(day.weight.value, day.weight.unit)), weightChange(day)]
      : el('p', { class: 'none' }, 'No weigh-in'), weightLine(day.weight_trend)));
    return [
      el('div', { class: 'top' }, caloriesCard(day, budget), weight),
      targetsCard(targets),
      day.has_records && burnedCard(day, targets),
      day.summary && summaryCard(day.summary),
    ];
  }

  function weightTrend({ start, end, weight: { unit, points, change } }) {
    return card('Weight', { testid: 'dash-weight-trend' }, !points.length ? none() : [
      change !== null && el('p', { class: 'aside' },
        `Change from ${shortDate(points[0].date)} to ${shortDate(points.at(-1).date)}: `, amount(change, unit)),
      lineChart({ points, start, end, unit, label: 'Weight', height: 190 }),
      el('ul', { class: 'points' }, points.toReversed().map((point) =>
        el('li', {}, el('span', {}, shortDate(point.date)), amount(point.value, unit)))),
    ]);
  }

  function drawPeriod(period) {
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
    if (!response.ok || !body) throw new Error(body?.error?.message || `The server refused the request (${response.status}).`);
    return body;
  }

  function drawBar(date) {
    const now = today();
    for (const button of page.tabs) button.setAttribute('aria-pressed', String(button.dataset.tab === view.tab));
    const days = PERIODS[view.tab];
    page.range.hidden = view.tab === 'scans';
    for (const button of page.steps) button.hidden = view.tab !== 'day';
    page.today.hidden = view.tab !== 'day' || date === now;
    if (days) {
      page.title.textContent = `Last ${days} days`;
      page.sub.textContent = `${shortDate(moved(now, 1 - days))} to ${fullDate(now)}`;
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
    const key = tab === 'day' ? `day ${date}` : tab;
    latest += 1;
    const token = latest;
    drawBar(date);
    page.body.setAttribute('aria-busy', 'true');
    let nodes = null;
    let failure = '';
    try {
      const data = await read(tab === 'day' ? `day/${date}` : tab === 'scans' ? 'scans' : `period/${now}/${PERIODS[tab]}`);
      if (token !== latest) return;
      resizes.disconnect();
      unpick = null;
      nodes = tab === 'day' ? drawDay(data) : tab === 'scans' ? drawScans(data) : drawPeriod(data);
    } catch (error) {
      if (token !== latest) return;
      failure = error.message;
    }
    page.body.removeAttribute('aria-busy');
    page.failure.textContent = failure && key === drawn ? `${failure} The figures below may be out of date.` : failure;
    page.notice.hidden = !failure;
    // Figures of another view or day never stay under the name of this one.
    if (nodes || key !== drawn) {
      page.content.replaceChildren(...(nodes || []).filter(Boolean));
      page.content.dataset.testid = tab === 'scans' ? 'dash-scans' : 'dash-content';
      if (key !== drawn) page.body.scrollTop = 0;
      drawn = nodes ? key : '';
    }
  }

  function go(to) {
    Object.assign(view, to);
    if (view.date === today()) view.date = null;
    refresh();
  }

  const step = (days) => go({ date: moved(view.date || today(), days) });

  // On the way down: Safari on iPhone sends no click for what cannot be clicked.
  const letGo = ({ target }) => {
    if (!target.closest('[data-slice]')) unpick?.();
    if (!told?.contains(target)) tell(null, false);
  };

  const escape = ({ key }) => { if (key === 'Escape') tell(null, false); };

  const comeBack = () => { if (document.visibilityState === 'visible') refresh(); };

  function show(container) {
    hide();
    resizes = new ResizeObserver((changes) => {
      for (const { target, contentRect } of changes) if (contentRect.width) target.redraw(contentRect.width);
    });
    const tabs = TABS.map(([tab, label]) => el('button', {
      type: 'button', 'data-tab': tab, testid: `dash-tab-${tab}`, onclick: () => go({ tab, date: null }),
    }, label));
    const arrow = (sign, label, testid, days) => el('button', {
      type: 'button', class: 'icon-button step', testid, 'aria-label': label, onclick: () => step(days),
    }, sign);
    const steps = [arrow('‹', 'Previous day', 'dash-prev', -1), arrow('›', 'Next day', 'dash-next', 1)];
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
    view.date = null;  // it opens on today the next time, in the same view
    drawn = '';
    unpick = null;
  }

  return { show, hide };
})();
