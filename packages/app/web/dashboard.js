// The dashboard: the saved records of a day, a week, a month and the scans, as the server
// computed them. Plain script, no dependencies; app.js shows it through
//
//   Dashboard.show(container, saveUnit, name)   draw into `container` and read the records
//       `name` takes the name of the profile, when it has one; saveUnit(unit) saves the weight unit; its error has
//       `refused` when the server said no
//   Dashboard.hide()            empty it and stop
//
// Every number is printed as the server sent it: nothing here adds, rounds or converts.
// All text is written as text nodes. The page's policy refuses inline styles, so charts are
// SVG elements with attributes.
'use strict';

window.Dashboard = (() => {
  const TABS = [['day', 'Day'], ['week', 'Week'], ['month', 'Month'], ['scans', 'Scans']];
  const MONTH = 30;  // the days of its view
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
  // From bad to good, as far from each other.
  const LEVELS = ['red', 'orange', 'yellow', 'green'];
  // Kept on this device only: 'open' or 'folded', 'net' or 'breakdown', and one of `WEEKS`.
  const LISTS_KEY = 'diet-tracker.day-lists';
  const CALORIES_KEY = 'diet-tracker.week-calories';
  const WEEK_KEY = 'diet-tracker.week-range';
  const SCAN_MASSES = [['total_mass', 'Total mass'], ['fat_mass', 'Fat mass'], ['lean_mass', 'Lean mass'],
    ['bone_mineral_content', 'Bone mineral'], ['visceral_fat', 'Visceral fat']];
  const SCAN_COLUMNS = [SCAN_MASSES[0], ['body_fat_pct', 'Body fat'], ...SCAN_MASSES.slice(1)];
  const SCAN_CHARTS = [['body_fat_pct', 'Body fat'], ['fat_mass', 'Fat mass'], ['lean_mass', 'Lean mass']];
  const DAY_MS = 86400000;
  const WAIT_MS = 10000;  // for an answer

  // The ways to choose the days of Week, the first one at first. `title` names the range that holds
  // today, and `step` what an arrow goes by.
  const WEEKS = {
    week: { label: 'Mon\u2013Sun', title: 'This week', step: 'week' },
    last7: { label: 'Last 7 days', title: 'Last 7 days', step: '7 days' },
  };

  // `date` is the day shown, or one of the week shown; null follows today. `from` is the day that was
  // opened from Week: only Week goes back to it. `week` is the choice made there.
  const view = { tab: 'day', date: null, from: null, week: '' };
  let page = null;    // its elements, while shown
  let latest = 0;     // the last read begun; an answer to an earlier one is dropped
  let drawn = '';     // which view the body holds
  let source = '';    // what that was drawn from
  let barred = '';    // which view the bar above it is for
  let range = null;   // the answer that named the week in it, until another one is asked for
  let ahead = 0;      // how often an arrow was pressed before that answer: forward, or below 0 back
  let resizes = null; // redraws the charts at their new width
  let unpick = null;  // lets go of the donut's slice when the pointer goes down elsewhere
  let markUnit = null;  // shows the state of `weight` in the switch on screen
  let saveUnit = null;
  // `unit` is that of the figures on screen and came with them: nothing else is ever marked. `note`
  // says why the last choice does not hold, until the next one or another view, or until figures
  // come in the unit `awaited`, which was chosen and not refused.
  const weight = { unit: '', note: '', awaited: '', saving: false };
  const unconfirmed = (unit) => `${unit} is not confirmed. Choose again.`;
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

  // A heading with the switch beside it, and under both what became of a choice.
  const unitHead = (title) => el('div', { class: 'unit-head' }, el('h3', {}, title), unitSwitch());

  // The weight unit of everything that is shown. One in a view.
  function unitSwitch() {
    const buttons = ['kg', 'lb'].map((unit) => el('button', {
      type: 'button', 'data-unit': unit, testid: `dash-unit-${unit}`, onclick: () => chooseUnit(unit) }, unit));
    const group = el('div', { class: 'tabs unit-switch', role: 'group', 'aria-label': 'Weight unit' }, buttons);
    const note = el('p', { class: 'unit-note', role: 'status', testid: 'dash-unit-note' });
    markUnit = () => {
      for (const button of buttons) {
        button.setAttribute('aria-pressed', String(button.dataset.unit === weight.unit));
        button.setAttribute('aria-disabled', String(weight.saving));  // not `disabled`, which would drop the focus
      }
      if (note.textContent !== weight.note) note.textContent = weight.note;
    };
    return [group, note];
  }

  // Whatever became of the save, the view is read again and says which unit is set.
  async function chooseUnit(unit) {
    if (weight.saving) return;
    Object.assign(weight, { saving: true, note: '', awaited: '' });
    markUnit();
    try {
      await saveUnit(unit);
      weight.awaited = unit;
    } catch (error) {
      if (!error.refused) weight.awaited = unit;
      weight.note = error.refused ? error.message : unconfirmed(unit);
    }
    markUnit?.();
    await refresh();
    weight.saving = false;
    markUnit?.();
  }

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

  // The days of a range, with the year when it is not this one.
  function rangeDates({ start, end }) {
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

  // The color of a `level`, from 0 for bad to 1 for good; gray without one, where there is no goal.
  function levelColor(level) {
    if (level === null) return 'var(--no-goal)';
    const at = Math.min(Math.floor(3 * level), 2);
    return `color-mix(in oklch, var(--level-${LEVELS[at + 1]}) ${100 * (3 * level - at)}%, var(--level-${LEVELS[at]}))`;
  }

  const rest = ({ left, over, unit }) => [amount(over > 0 ? over : left, unit), over > 0 ? ' over' : ' left'];

  const ofBudget = ({ budget, unit }) => ['of ', amount(budget, unit)];

  const spoken = ({ pct, budget, left, over, unit }) =>
    `${pct}% of ${budget} ${unit}, ${over > 0 ? `${over} ${unit} over` : `${left} ${unit} left`}`;

  // The bar's frame rounds its ends; the first square of it is a circle, so a small amount is a dot.
  function levelBar(row) {
    const height = 8;
    const fill = levelColor(row.level);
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
    // What can be eaten at most is a budget; at least or exactly so much is a target.
    const heading = !budget ? 'Calories eaten' : budget.rule === 'le' ? 'Calorie budget' : 'Calorie target';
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
      svg('svg', { width: 10, height: 10, 'aria-hidden': 'true' }, svg('circle', { cx: 5, cy: 5, r: 5, fill: levelColor(budget.level) })),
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
        : `${heading}: ${totals.kcal_eaten} kcal eaten, ${spoken(budget)}`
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
    return card(heading, { testid: 'dash-calories' },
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
  function direction(value, way = value < 0 ? 'down' : value > 0 ? 'up' : 'level') {
    const shape = { down: 'M5 5l10 10M6.5 15H15V6.5', up: 'M5 15L15 5M6.5 5H15v8.5',
      level: 'M3 10h14M11.5 4.5L17 10l-5.5 5.5' }[way];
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

  function drawDay(day) {
    const weight = card('', { testid: 'dash-weight' }, unitHead('Weight'), el('div', { class: 'weight' }, day.weight
      ? el('div', { class: 'weight-row' }, el('p', { class: 'weight-value' }, amount(day.weight.value, day.weight.unit)),
        weightChange(day.date, day.weight.unit, day.weight_change))
      : el('p', { class: 'none' }, 'No weigh-in')));
    // The switch for the weight unit is on every page, also on one without anything to show.
    if (!day.has_records && !day.weight && !day.summary && !day.targets.length) return [weight, none()];
    const budget = day.targets.find(({ name }) => name === 'kcal');
    const targets = day.targets.filter((row) => row !== budget);
    return [
      el('div', { class: 'top' }, caloriesCard(day, budget), weight),
      targetsCard(targets),
      day.has_records && burnedCard(day, targets),
      day.summary && summaryCard(day.summary),
    ];
  }

  // ---------- the week ----------

  const placed = (node, percent) => { node.style.bottom = `${percent}%`; return node; };

  // A column for each day, from left to right, in the same places in every card of the view. What a
  // button in them has to say stands above them, over its day, and beside the card's name where
  // that is in the same line. Where that is out of view or leaves too little room, it stands under
  // them. In a window too low for both, it covers the end of the chart that is away from the button.
  function weekChart(name, columns, back) {
    const chart = el('div', { class: 'week-chart', role: 'group', 'aria-label': name.textContent },
      back && el('div', { class: 'week-back', 'aria-hidden': 'true' }, back), columns);
    chart.style.setProperty('--days', columns.length);
    chart.place = () => {
      const words = told.querySelector('.description');
      const box = (node) => node.getBoundingClientRect();
      words.classList.remove('under');
      words.style.translate = '';
      words.style.left = 0;  // all the room, to be measured in
      const [area, frame, at, day] = [page.body, chart, told, told.closest('.week-column')].map(box);
      let own = box(words);
      // The card's name leaves them the rest of its line.
      const title = box(name);
      let from = title.bottom > own.top ? Math.max(frame.left, title.right + 8) : frame.left;
      if (own.top < area.top || frame.right - from < own.width) {
        from = frame.left;
        words.classList.add('under');
        own = box(words);
        const upper = at.top + at.bottom < area.top + area.bottom;
        if (own.bottom > area.bottom) words.style.translate = `0 ${(upper ? area.bottom - 4 - own.height : area.top + 4) - own.top}px`;
      }
      const left = day.left + day.width / 2 - own.width / 2;
      words.style.left = `${Math.max(from, Math.min(left, frame.right - own.width)) - frame.left}px`;
    };
    let drawnFor = 0;
    chart.redraw = (width) => {
      if (drawnFor && width !== drawnFor && chart.contains(told)) tell(null, false);  // the words would keep their old place
      drawnFor = width;
    };
    resizes.observe(chart);
    return chart;
  }

  // Gives the day of a chart at `x`, or -1 beside the days and over those to come.
  function dayFinder(chart, days) {
    const columns = [...chart.querySelectorAll('.week-column')];
    const count = days.findLastIndex(({ state }) => state !== 'future') + 1;
    return (x) => {
      const [first, end] = [columns[0], columns.at(-1)].map((column) => column.getBoundingClientRect());
      const index = Math.floor(days.length * (x - first.left) / (end.right - first.left));
      return index < count ? Math.max(index, -1) : -1;
    };
  }

  // Lets a finger that goes sideways over a chart select each day it comes to, by `select(index)`. One
  // that goes up or down scrolls the page, by the chart's `touch-action`. Days to come are passed over.
  function sliding(chart, dayAt, select) {
    let from = null;     // where the finger went down
    let slides = false;  // whether it went sideways from there
    chart.addEventListener('pointerdown', ({ pointerType, isPrimary, clientX, clientY }) => {
      if (!isPrimary) return;
      from = pointerType === 'touch' ? { x: clientX, y: clientY } : null;
      slides = false;
    });
    chart.addEventListener('pointermove', ({ isPrimary, clientX, clientY }) => {
      if (!from || !isPrimary) return;
      const across = Math.abs(clientX - from.x);
      slides ||= across > 4 && across > Math.abs(clientY - from.y);
      const index = slides ? dayAt(clientX) : -1;
      if (index >= 0) select(index);
    });
    // Once it goes sideways the page stays where it is, also when the finger drifts up or down: with
    // `touch-action` alone Safari scrolls then, and ends the slide.
    chart.addEventListener('touchmove', (event) => { if (slides && event.cancelable) event.preventDefault(); }, { passive: false });
    for (const end of ['pointerup', 'pointercancel']) chart.addEventListener(end, ({ isPrimary }) => { if (isPrimary) from = null; });
    // The press that ends a short slide is not one on what lies there. A key's has no `detail`.
    chart.addEventListener('click', (event) => {
      if (slides && event.detail) event.stopPropagation();
      slides = false;
    }, true);
  }

  // What a slide selects in a week: the day's own words, as a press on it does.
  function slidingWeek(chart, days) {
    const all = [...chart.querySelectorAll('.week-column')].map((column) => column.querySelector('.week-aim') ?? column);
    sliding(chart, dayFinder(chart, days), (index) => { if (told !== all[index]) tell(all[index], true); });
    return chart;
  }

  // `target` stands beside the name, and `headline` is the card's figure.
  function weekCard({ title, target, headline, testid, days }, columns, back) {
    const name = el('h3', {}, title, target && [' ', el('span', { class: 'week-target' }, target)]);
    const chart = weekChart(name, columns, back);
    return el('section', { class: 'card week-card', testid }, el('div', { class: 'week-head' }, name, headline),
      slidingWeek(chart, days));
  }

  // A name and two views to choose from.
  function weekSwitch(name, label, choices, choose) {
    const buttons = choices.map(([choice, title]) => el('button', {
      type: 'button', 'data-view': choice, testid: `dash-view-${choice}`, onclick: () => choose(choice) }, title));
    const node = el('div', { class: 'week-switch' }, name, el('div', { class: 'tabs', role: 'group', 'aria-label': label }, buttons));
    node.mark = (choice) => { for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.view === choice)); };
    return node;
  }

  const columnClass = ({ state }) => `week-column is-${state}`;

  const dayLetters = ({ date }) => [el('span', {}, weekday(date, 'short')), el('span', {}, weekday(date, 'narrow'))];

  // A day of a chart with one figure for each: `marks` is what is drawn, `words` what it says, unless
  // it is to come.
  function weekColumn(day, marks, words) {
    const shown = [el('span', { class: 'week-plot' }, marks), el('span', { class: 'week-day', 'aria-hidden': 'true' }, dayLetters(day))];
    const props = { class: columnClass(day), 'data-date': day.date };
    return day.state !== 'future' ? describing({ ...props, 'aria-label': `${weekday(day.date, 'long')}, ${words}` }, shown,
      el('span', { class: 'description' }, words)) : el('div', props, shown);
  }

  const tick = (label, at) => placed(el('span', { class: 'week-tick' }, label), at);

  // What the week adds up to: the net, and the first and last weight with an arrow from one to the
  // other. What each counts shows on hover, tap or focus.
  function weekSummary({ net, weight }) {
    const telling = (style, spoken, detail, ...shown) => el('button', { type: 'button', class: style,
      'aria-label': `${spoken}, ${detail}` }, shown, el('span', { class: 'change-detail' }, detail));
    const nothing = (words) => el('p', { class: 'none' }, words);
    const total = () => {
      const { way, size, arrow } = direction(net.value);
      return telling('change', `${way} ${size} ${net.unit}`, net.detail, arrow, amount(size, net.unit));
    };
    const weights = () => {
      const { unit, from, to, change, detail } = weight;
      const last = amount(to.value, unit);
      if (!from) return telling('week-weight', `${to.value} ${unit}`, detail, el('span', { class: 'from-to' }, last));
      const { way, size, arrow } = direction(change, weight.way);
      return telling('week-weight', `from ${from.value} to ${to.value} ${unit}, ${change ? `${way} ${size} ${unit}` : 'no change'}`, detail,
        el('span', { class: 'from-to' }, String(from.value), arrow, last), el('span', { class: 'change' }, amount(size, unit)));
    };
    return el('section', { class: 'card week-summary', testid: 'dash-week-summary' },
      el('div', { class: 'week-half', testid: 'dash-week-net' }, el('h3', {}, 'Net calories'),
        net.value === null ? nothing(net.detail) : total()),
      el('div', { class: 'week-half', testid: 'dash-week-weight' }, unitHead('Weight'), weight.to ? weights() : nothing('No weigh-in')));
  }

  // The points of a `line` from the server, {low, high, ticks, points} with a point or null for each
  // column, its `mark`s and what lies behind them. The line goes from one point to the next, over the
  // columns without one.
  function pointLine({ low, high, ticks, points }) {
    const up = (value) => 100 * (value - low) / (high - low);
    const spots = points.flatMap((point, index) => (point
      ? [{ x: `${100 * (index + 0.5) / points.length}%`, y: `${100 - up(point.value)}%` }] : []));
    return {
      mark: (index) => points[index] && placed(el('span', { class: 'week-point' }), up(points[index].value)),
      back: [ticks.map(({ value, label }) => [placed(el('span', { class: 'week-grid' }), up(value)), tick(label, up(value))]).flat(),
        svg('svg', { class: 'week-line', width: '100%', height: '100%' }, spots.slice(1).map((spot, index) =>
          svg('line', { x1: spots[index].x, y1: spots[index].y, x2: spot.x, y2: spot.y })))].flat(),
    };
  }

  function weekWeight({ days, weight_line: line }) {
    const title = 'Weigh-ins';
    const testid = 'dash-week-line';
    if (!line) return card(title, { testid }, el('p', { class: 'none' }, 'No weigh-ins'));
    const { mark, back } = pointLine(line);
    const words = (index) => line.points[index]?.label ?? 'No weigh-in';
    return weekCard({ title, testid, days },
      days.map((day, index) => weekColumn(day, mark(index), words(index))), back);
  }

  // Each day's net from a real zero line, with the goal as a line and its sign upward. Gives the marks
  // of a day, with words where it has no bar, and the scale behind them.
  function netChart({ up, low, high, ticks, days }, all) {
    const at = (value) => 100 * (up === 'negative' ? high - value : value - low) / (high - low);
    const zero = at(0);
    const sized = (node, one, other) => {
      node.style.height = `${Math.abs(at(one) - at(other))}%`;
      return placed(node, Math.min(at(one), at(other)));
    };
    const instead = ({ state }) => (state === 'today' ? el('span', { class: 'week-none' }, 'open')
      : state === 'empty' ? el('span', { class: 'week-none' }, 'no record') : el('span', { class: 'week-dash' }));
    const scale = ({ value, label, goal }) => {
      if (!goal) return tick(label, at(value));
      const node = tick([el('span', {}, 'goal'), el('span', {}, label)], at(value));
      // Beside its line, or beyond it where the zero is too near.
      if (Math.abs(at(value) - zero) < 16) node.classList.add(at(value) < zero ? 'below' : 'over');
      return node;
    };
    return {
      marks: (index) => {
        const { value, goal, level, cut } = days[index];
        const { state } = all[index];
        const marks = [placed(el('span', { class: 'week-zero' }), zero)];
        if (state === 'counted' && value !== null) {
          const shown = Math.min(Math.max(value, low), high);
          const bar = sized(el('span', { class: 'week-bar' }), 0, shown);
          bar.style.background = levelColor(level);
          bar.classList.toggle('down', at(shown) < zero);
          bar.classList.toggle('cut', cut);
          marks.push(bar);
        } else if (state !== 'future') marks.push(placed(instead(all[index]), zero));
        if (goal !== null) {
          marks.push(placed(el('span', { class: 'week-goal' }), at(goal)));
          const before = days[index - 1]?.goal ?? goal;
          if (before !== goal) marks.push(sized(el('span', { class: 'week-rise' }), before, goal));
        }
        return marks;
      },
      back: ticks.map(scale),
    };
  }

  // The week's calories in two views that take the same room, so that nothing moves between them:
  // each day's net against its target, and what was burned and eaten, with the net above.
  function weekCalories({ calories, days: all }) {
    if (!calories) return null;
    const { days, net, high } = calories;
    const title = 'Calories';
    const name = el('h3', {}, title);
    const column = (day, marks) => {
      const long = weekday(day.date, 'long');
      return el('div', { class: columnClass(day), 'data-date': day.date }, marks,
        day.state === 'future' ? el('span', { class: 'week-day' }, dayLetters(day))
          : el('button', { type: 'button', class: 'week-day', 'aria-label': `Open ${long}`,
            onclick: () => openDay(day.date) }, dayLetters(day)));
    };
    const none = (words) => words && el('span', { class: 'week-none' }, words);
    const lay = (view, lead, columns, back) => el('div', { class: 'week-view', 'data-shows': view },
      el('div', { class: 'week-lead' }, lead), slidingWeek(weekChart(name, columns, back), days));

    const netView = () => {
      const { marks, back } = netChart(net, all);
      const lead = net.notice ? el('p', { class: 'none' }, net.notice) : el('p', { class: 'week-figure' }, net.headline?.note ?? '\u2014');
      return lay('net', lead, all.map((day, index) => {
        const { value, detail } = net.days[index];
        const shown = [el('span', { class: 'week-net' }, day.state === 'counted' && value !== null && sign(value)),
          el('span', { class: 'week-plot' }, marks(index))];
        return column(day, day.state === 'future' ? shown : describing({ class: 'week-aim',
          'aria-label': `${weekday(day.date, 'long')}, ${detail}` }, shown, el('span', { class: 'description' }, detail)));
      }), back);
    };

    const stack = (day, side) => el('div', { class: `week-stack ${side}` }, day[side]?.parts.filter(({ kcal }) => kcal).map(({ type, icon, kcal, detail }) => {
      const part = describing({ class: type === 'base' ? 'week-part base' : 'week-part', 'data-type': type,
        'aria-label': `${weekday(day.date, 'long')}, ${detail}` },
        el('span', { class: 'week-fill' }, typeIcon(icon)), el('span', { class: 'description' }, detail));
      part.style.height = `${100 * kcal / high}%`;
      return part;
    }));
    // A press beside the parts says what the whole day adds up to, as a slide does.
    const telling = (node, line) => {
      if (!line) return node;
      node.prepend(el('span', { class: 'description' }, line));
      node.addEventListener('click', ({ target }) => {
        if (!target.closest('button')) tell(told === node && kept ? null : node, true);
      });
      return node;
    };
    const has = (side) => days.some((day) => day[side] !== null);
    const key = (side, words) => has(side) && el('li', { class: side }, words);
    const breakdown = () => lay('breakdown', el('ul', { class: 'week-legend' }, key('burned', 'Burned'), key('eaten', 'Eaten')),
      days.map((day) => telling(column(day, [
        el('span', { class: 'week-net' }, day.net !== null && [el('span', { class: 'sr-only' },
          `${weekday(day.date, 'long')}, burned ${day.burned.kcal}, eaten ${day.eaten.kcal}, net `), sign(day.net)]),
        el('div', { class: 'week-plot' }, stack(day, 'burned'), stack(day, 'eaten'), el('div', { class: 'week-over' }, none(day.note)))]), day.line)),
      has('net') && el('span', { class: 'week-net-name' }, 'Net'));

    // Without a base burn there is no net to choose, and the notice says so.
    if (!net.days) {
      return el('section', { class: 'card week-card', testid: 'dash-week-calories' }, el('div', { class: 'week-switch' }, name),
        el('p', { class: 'none' }, net.notice), breakdown());
    }
    const views = [netView(), breakdown()];
    const show = (choice) => {
      head.mark(choice);
      for (const view of views) view.classList.toggle('away', view.dataset.shows !== choice);
    };
    const head = weekSwitch(name, 'Show calories as', [['net', 'Net'], ['breakdown', 'Breakdown']], (choice) => {
      remember(CALORIES_KEY, choice);
      tell(null, false);  // a description would show also in the view that is hidden
      show(choice);
    });
    show(recall(CALORIES_KEY) === 'breakdown' ? 'breakdown' : 'net');
    return el('section', { class: 'card week-card', testid: 'dash-week-calories' }, head, el('div', { class: 'week-views' }, views));
  }

  // A nutrient on each day, like a bar of Day stood upright: a gray track up to the day's target and the
  // amount filling it, which goes on over the track when it is more.
  function tracker({ title, name, unit, average, target, high, days }, week) {
    const sized = (node, value) => { node.style.height = `${100 * Math.min(value / high, 1)}%`; return node; };
    const marks = (index) => {
      const { amount: eaten, goal, level, cut } = days[index];
      const { state } = week[index];
      if (state === 'future') return null;
      if (eaten === null) return el('span', { class: 'week-none' }, state === 'today' ? 'open' : 'no record');
      const bar = sized(el('span', { class: 'week-bar' }), eaten);
      bar.style.background = levelColor(level);
      bar.classList.toggle('cut', cut);
      return [goal !== null && sized(el('span', { class: 'week-track' }), goal), bar,
        goal !== null && eaten > goal && placed(el('span', { class: 'week-edge' }), 100 * goal / high)];
    };
    return weekCard({
      title, target: target?.label, testid: `dash-tracker-${name}`, days: week,
      headline: el('p', { class: 'week-figure' }, average === null ? '\u2014' : [amount(average, unit), el('span', { class: 'unit' }, ' a day')]),
    }, week.map((day, index) => weekColumn(day, marks(index), days[index].detail)));
  }

  function weekTrackers({ trackers: all, days }) {
    return all.length > 0 && el('section', { class: 'week-trackers', testid: 'dash-trackers' }, el('h3', {}, 'Nutrients'),
      el('div', { class: 'trackers' }, all.map((item) => tracker(item, days))));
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
    if (week.empty) return [weekSummary(week), none()];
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
    return card('', { testid: 'dash-weight-trend' }, unitHead('Weight'), !points.length ? el('p', { class: 'none' }, 'No weigh-in') : [
      change !== null && el('p', { class: 'aside' },
        `Change from ${shortDate(points[0].date)} to ${shortDate(points.at(-1).date)}: `, amount(change, unit)),
      lineChart({ points, start, end, unit, label: 'Weight', height: 190 }),
      el('ul', { class: 'points' }, points.toReversed().map((point) =>
        el('li', {}, el('span', {}, shortDate(point.date)), amount(point.value, unit)))),
    ]);
  }

  function drawMonth(period) {
    const { averages, days_with_records: counted, per_day: days } = period;
    if (!counted && !period.weight.points.length) return [weightTrend(period), none()];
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
    if (!scans.length) return [unitHead('Scans'), none()];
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
      unitHead('Scans'),
      el('div', { class: 'trio' }, charts),
      card('', {}, table('Date', SCAN_COLUMNS.map(([, label]) => ({ label })), rows)),
    ];
  }

  // ---------- reading and navigation ----------

  async function read(path) {
    const signal = AbortSignal.timeout(WAIT_MS);
    const response = await fetch(`v1/dashboard/${path}`, { cache: 'no-store', signal }).catch(() => null);
    const body = await response?.json().catch(() => null);
    if (!response || (!body && signal.aborted)) {
      throw new Error('Cannot reach the Diet Tracker server. Check that it is still running.');
    }
    if (!response.ok || !body) {
      const error = new Error(body?.error?.message || `The server refused the request (${response.status}).`);
      throw Object.assign(error, { code: body?.error?.code });
    }
    return body;
  }

  // Once for the page. Without them the words stand alone, and the next reading tries again.
  async function readDrawings() {
    if (drawings.size) return;
    const text = await fetch('ui/icons.svg', { signal: AbortSignal.timeout(WAIT_MS) })
      .then((response) => response.text()).catch(() => '');
    const file = new DOMParser().parseFromString(text, 'image/svg+xml');
    drawings = new Map([...file.querySelectorAll('symbol')].map((symbol) => [symbol.id, symbol]));
  }

  const weekKind = () => (view.week ||= Object.hasOwn(WEEKS, recall(WEEK_KEY)) ? recall(WEEK_KEY) : Object.keys(WEEKS)[0]);

  // Between the arrows stand two lines: a name and its dates, or dates without a name and the way
  // back to today. The name and the neighbors of a week come with its answer, `data`. Month has no arrows.
  function drawBar(data) {
    const { tab } = view;
    const now = today();
    const date = view.date || now;
    const kind = tab === 'week' && WEEKS[weekKind()];
    for (const button of page.tabs) button.setAttribute('aria-pressed', String(button.dataset.tab === tab));
    page.range.hidden = tab === 'scans';
    for (const [index, button] of page.steps.entries()) {
      button.hidden = tab === 'month';
      button.disabled = kind && index === 1 && (data ? data.next === null : !view.date);
      button.setAttribute('aria-label', `${index ? 'Next' : 'Previous'} ${kind ? kind.step : 'day'}`);
    }
    let [title, sub, back] = ['', '', false];
    if (kind) {
      const dates = data && rangeDates(data);
      if (!data) title = view.date ? '' : kind.title;
      else if (data.title) [title, sub] = [data.title, dates];
      else [title, back] = [dates, true];
    } else if (tab === 'month') {
      [title, sub] = [`Last ${MONTH} days`, `${shortDate(moved(now, 1 - MONTH))} to ${fullDate(now)}`];
    } else {
      const day = format(parse(date), { ...FULL, weekday: 'short' });
      const near = date === now ? 'Today' : date === moved(now, -1) ? 'Yesterday' : null;
      [title, sub, back] = near ? [near, day, false] : [day, '', true];
    }
    page.title.textContent = title;
    page.sub.textContent = sub;
    drawBack(back);
  }

  function drawBack(shown) {
    if (!shown && page.back === document.activeElement) page.steps[0].focus();  // it goes away under the press
    page.back.hidden = !shown;
  }

  function markWeeks() {
    page.weeks.hidden = view.tab !== 'week';
    for (const button of page.weeks.children) button.setAttribute('aria-pressed', String(button.dataset.kind === weekKind()));
  }

  // Read the view on screen. What it held stays, dimmed, until the answer is here.
  async function refresh() {
    if (!page) return;
    const { tab } = view;
    const ranged = tab === 'week';
    const now = today();
    const date = view.date || now;
    const keyAt = (day) => (ranged ? `${weekKind()} ${day}` : tab === 'day' ? `day ${day}` : tab);
    let key = keyAt(date);
    latest += 1;
    const token = latest;
    if (!ranged || barred !== tab) drawBar();  // the name of the range before stays until the answer
    markWeeks();
    barred = tab;
    page.body.setAttribute('aria-busy', 'true');
    if (key !== drawn) Object.assign(weight, { note: '', awaited: '' });
    let nodes = null;
    let failure = '';
    let unreadable = false;  // the records themselves, so nothing drawn from them stands any more
    try {
      const [data] = await Promise.all([
        read({ day: `day/${date}`, week: `range/${weekKind()}/${date}/${now}`, month: `period/${now}/${MONTH}`, scans: 'scans' }[tab]),
        readDrawings()]);
      if (token !== latest) return;
      if (ranged) {
        const way = Math.sign(ahead);
        const next = way && (way < 0 ? data.previous : data.next);
        if (next) {
          const rest = ahead - way;
          go({ date: next });
          ahead = rest;
          return;
        }
        ahead = 0;
        range = data;
        if (data.next === null) view.date = null;  // it holds today, and moves on with the days
        key = keyAt(view.date || now);
        drawBar(data);
      }
      page.name.textContent = data.profile_name ?? '';
      weight.unit = data.weight_unit;
      if (weight.awaited === weight.unit) Object.assign(weight, { note: '', awaited: '' });
      // The same again, as on coming back to the page: what is open or pressed there stays.
      const answer = JSON.stringify([drawings.size, data]);
      if (key !== drawn || answer !== source) {
        resizes.disconnect();
        unpick = markUnit = null;
        nodes = { day: drawDay, week: drawWeek, month: drawMonth, scans: drawScans }[tab](data);
        source = answer;
      }
    } catch (error) {
      if (token !== latest) return;
      failure = error.message;
      if (weight.awaited) weight.note = unconfirmed(weight.awaited);
      unreadable = ['records_invalid', 'records_unconverted'].includes(error.code);
      ahead = 0;
      if (ranged && !range) {
        drawBar();
        drawBack(!!view.date);
      }
    }
    page.body.removeAttribute('aria-busy');
    page.failure.textContent = failure && key === drawn && !unreadable ? `${failure} The figures below may be out of date.` : failure;
    page.notice.hidden = !failure;
    // Figures of another view or day never stay under the name of this one.
    if (nodes || key !== drawn || unreadable) {
      const flow = () => page.content.querySelector('.flow');
      const across = key === drawn && flow()?.scrollLeft;
      const held = page.content.contains(document.activeElement) && document.activeElement.dataset.unit;
      page.content.replaceChildren(...(nodes || []).filter(Boolean));
      if (held) page.content.querySelector(`[data-unit="${held}"]`)?.focus({ preventScroll: true });
      if (across && flow()) {
        flow().parentNode.redraw(flow().clientWidth);  // it needs its width to be scrolled
        flow().scrollLeft = across;
      }
      page.content.dataset.testid = tab === 'scans' ? 'dash-scans' : 'dash-content';
      if (key !== drawn) page.body.scrollTop = 0;
      drawn = nodes ? key : '';
    }
    markUnit?.();
  }

  function go(to) {
    Object.assign(view, { from: null }, to);
    if (view.tab === 'day' && view.date === today()) view.date = null;
    range = null;
    ahead = 0;
    refresh();
  }

  const openDay = (date) => go({ tab: 'day', date, from: date });

  // The server says which week is beside one. What is pressed before its answer waits for it.
  function step(way) {
    if (view.tab === 'day') {
      go({ date: moved(view.date || today(), way), from: view.from });
    } else if (range) {
      const date = way < 0 ? range.previous : range.next;
      if (date) go({ date });
    } else {
      ahead += way;
      refresh();
    }
  }

  // A choice always shows its week with today, also from an earlier one and when it is the choice already.
  function chooseWeek(kind) {
    view.week = kind;
    remember(WEEK_KEY, kind);
    go({ date: null });
  }

  // On the way down: Safari on iPhone sends no click for what cannot be clicked.
  const letGo = ({ target }) => {
    if (!target.closest('[data-slice]')) unpick?.();
    if (!told?.contains(target)) tell(null, false);
  };

  const escape = ({ key }) => { if (key === 'Escape') tell(null, false); };

  const comeBack = () => { if (document.visibilityState === 'visible') refresh(); };

  function show(container, save, name) {
    hide();
    saveUnit = save;
    resizes = new ResizeObserver((changes) => {
      for (const { target, contentRect } of changes) if (contentRect.width) target.redraw(contentRect.width);
    });
    const tabs = TABS.map(([tab, label]) => el('button', {
      type: 'button', 'data-tab': tab, testid: `dash-tab-${tab}`,
      onclick: () => go({ tab, date: tab === 'week' ? view.from : null }),
    }, label));
    const arrow = (sign, testid, way) => el('button', {
      type: 'button', class: 'icon-button step', testid, onclick: () => step(way),
    }, sign);
    const steps = [arrow('‹', 'dash-prev', -1), arrow('›', 'dash-next', 1)];
    const title = el('strong', {});
    const sub = el('span', {});
    const back = el('button', { type: 'button', class: 'range-back', testid: 'dash-today', hidden: true, onclick: () => go({ date: null }) }, 'Today');
    const dates = el('div', { class: 'range' }, steps[0], el('div', { class: 'range-text' },
      el('p', { testid: 'dash-date', 'aria-live': 'polite' }, title, ' ', sub), back), steps[1]);
    const weeks = el('div', { class: 'tabs range-kinds', role: 'group', 'aria-label': 'Days of the week', hidden: true },
      Object.entries(WEEKS).map(([kind, { label }]) => el('button', {
        type: 'button', 'data-kind': kind, testid: `dash-kind-${kind}`, onclick: () => chooseWeek(kind) }, label)));
    const failure = el('p', {});
    const notice = el('div', { class: 'notice', role: 'alert', hidden: true }, failure,
      el('button', { type: 'button', class: 'button', onclick: refresh }, 'Try again'));
    const content = el('div', { class: 'dash-content' });
    const body = el('div', { class: 'dash-body' }, notice, content);
    page = { container, name, tabs, steps, range: dates, title, sub, back, weeks, failure, notice, content, body };
    container.replaceChildren(
      el('div', { class: 'dash-bar' }, el('div', { class: 'tabs', role: 'group', 'aria-label': 'View' }, tabs), dates, weeks), body);
    body.addEventListener('scroll', keepInView);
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
    page.name.textContent = '';
    page = null;
    view.date = view.from = null;  // it opens on today the next time, in the same view
    drawn = barred = '';
    range = null;
    ahead = 0;
    unpick = markUnit = null;
  }

  return { show, hide };
})();
