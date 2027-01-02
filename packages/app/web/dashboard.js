// The dashboard: the saved records of a day, a week, a month and the scans, as the server
// computed them. Plain script, no dependencies; app.js shows it through
//
//   Dashboard.show(container, saves, name)   draw into `container` and read the records
//       `name` takes the name of the profile, when it has one; saves.weightUnit(unit) saves the weight unit and
//       saves.nothingEaten(date, today, marked) that nothing was eaten on a day, or takes that back; their errors
//       have `refused` when the server said no
//   Dashboard.hide()            empty it and stop
//
// Every number is printed as the server sent it: nothing here adds, rounds or converts.
// All text is written as text nodes. The page's policy refuses inline styles, so charts are
// SVG elements with attributes.
'use strict';

window.Dashboard = (() => {
  const TABS = [['day', 'Day'], ['week', 'Week'], ['month', 'Month'], ['scans', 'Scans']];
  const NUTRIENTS = [
    { key: 'protein_g', label: 'Protein', unit: 'g' },
    { key: 'fat_g', label: 'Fat', unit: 'g' },
    { key: 'carbs_g', label: 'Carbs', unit: 'g' },
    { key: 'fiber_g', label: 'Fiber', unit: 'g' },
  ];
  const SLICES = { protein: 'Protein', fat: 'Fat', carbs: 'Carbs', other: 'Other', left: 'Left' };
  // From bad to good, as far from each other.
  const LEVELS = ['red', 'orange', 'yellow', 'green'];
  // Kept on this device only: 'open' or 'folded', 'net' or 'breakdown'.
  const LISTS_KEY = 'diet-tracker.day-lists';
  const CALORIES_KEY = 'diet-tracker.week-calories';
  const SCAN_MASSES = [['total_mass', 'Total mass'], ['fat_mass', 'Fat mass'], ['lean_mass', 'Lean mass'],
    ['bone_mineral_content', 'Bone mineral'], ['visceral_fat', 'Visceral fat']];
  const SCAN_COLUMNS = [SCAN_MASSES[0], ['body_fat_pct', 'Body fat'], ...SCAN_MASSES.slice(1)];
  const SCAN_CHARTS = [['body_fat_pct', 'Body fat'], ['fat_mass', 'Fat mass'], ['lean_mass', 'Lean mass']];
  const DAY_MS = 86400000;
  const WAIT_MS = 10000;  // for an answer

  // The ways to choose the days of Week and Month, the first one at first, and where the choice is
  // kept on this device. `title` names the range that holds today, and `step` what an arrow goes by.
  const RANGES = {
    week: {
      key: 'diet-tracker.week-range',
      label: 'Days of the week',
      kinds: {
        week: { label: 'Mon\u2013Sun', title: 'This week', step: 'week' },
        last7: { label: 'Past 7 days', title: 'Past 7 days', step: '7 days' },
      },
    },
    month: {
      key: 'diet-tracker.month-range',
      label: 'Days of the month',
      kinds: {
        month: { label: 'Calendar month', title: 'This month', step: 'month' },
        'past-month': { label: 'Past month', title: 'Past month', step: 'month' },
      },
    },
  };

  // `date` is the day shown, or one of the range shown; null follows today. `from` is the view and the
  // day that was opened from it: only that view goes back to it. `kinds` are the choices made by view.
  const view = { tab: 'day', date: null, from: null, kinds: {} };
  let page = null;    // its elements, while shown
  let latest = 0;     // the last read begun; an answer to an earlier one is dropped
  let drawn = '';     // which view the body holds
  let source = '';    // what that was drawn from
  let barred = '';    // which view the bar above it is for
  let range = null;   // the answer that named the range in it, until another one is asked for
  let ahead = 0;      // how often an arrow was pressed before that answer: forward, or below 0 back
  let resizes = null; // redraws the charts at their new width
  let unpick = null;  // lets go of the donut's slice when the pointer goes down elsewhere
  let markUnit = null;  // shows the state of `weight` in the switch on screen
  let save = null;    // what the page can save: `weightUnit` and `nothingEaten`
  // `unit` is that of the figures on screen and came with them: nothing else is ever marked. `note`
  // says why the last choice does not hold, until the next one or another view, or until figures
  // come in the unit `awaited`, which was chosen and not refused.
  const weight = { unit: '', note: '', awaited: '', saving: false };
  const unconfirmed = (unit) => `${unit} is not confirmed. Choose again.`;
  let markEaten = null;  // shows the state of `eaten` in the line on screen
  // What became of the last press that said of `date` that nothing was eaten, or took that back. `note`
  // stands until the next press or another view. A refusal speaks of the day as it was then: it goes too
  // when the day is read again after the read that follows the press. What is not confirmed goes when the
  // day reads as `awaited`, or with food.
  const eaten = { date: '', note: '', awaited: null, saving: false };
  let drawings = new Map();  // the symbols of icons.svg by name, once it is read
  let told = null;    // the button whose description shows; one at a time
  let kept = false;   // whether it was pressed, so that it stays when the pointer leaves
  let picked = null;  // the chart of a long range in which a day is chosen; one at a time, see `selectable`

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
      await save.weightUnit(unit);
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

  // On a day without a food record the person can say that they ate nothing, and take it back. It is one
  // write for the day it stands on. A refusal shows also when the day turns out to have food.
  function eatenLine({ date, nothing_eaten: nothing, eaten_known: known }, words) {
    const fed = known && !nothing;
    if (fed && !(eaten.note && eaten.date === date)) return null;
    const button = !fed && date <= today() && el('button', { type: 'button', class: 'button', testid: 'dash-nothing',
      'aria-label': nothing && 'Undo nothing eaten', onclick: () => sayEaten(date, !nothing) }, nothing ? 'Undo' : 'I ate nothing');
    const note = el('p', { class: 'eaten-note', role: 'status', testid: 'dash-nothing-note' });
    markEaten = () => {
      if (button) button.setAttribute('aria-disabled', String(eaten.saving));  // not `disabled`, which would drop the focus
      const said = eaten.date === date ? eaten.note : '';
      if (note.textContent !== said) note.textContent = said;
    };
    return el('div', { class: 'eaten-line', testid: 'dash-eaten' }, !fed && words && el('p', {}, words), button, note);
  }

  // Whatever became of it, the day is read again and says what is saved.
  async function sayEaten(date, nothing) {
    if (eaten.saving) return;
    Object.assign(eaten, { date, saving: true, note: '', awaited: null });
    markEaten();
    try {
      await save.nothingEaten(date, today(), nothing);
    } catch (error) {
      if (!error.refused) eaten.awaited = nothing;
      eaten.note = error.refused ? error.message : 'Not confirmed. Try again.';
    }
    await refresh();
    eaten.saving = false;
    markEaten?.();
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
  // The number of a net in the server's words, as "665" of "665 kcal deficit".
  const numberOf = (figure) => figure.split(' ')[0];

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

  // Of what is eaten on a day without a food record, no share is known.
  const shareOf = ({ pct }, known) => (known ? `${pct}%` : '\u2014');

  const spoken = ({ pct, budget, left, over, unit }, known) =>
    `${known ? `${pct}% of ${budget} ${unit}` : 'no food record'}, ${over > 0 ? `${over} ${unit} over` : `${left} ${unit} left`}`;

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
  // on the ring and on the buttons. Without a food record it is not known what was eaten.
  function caloriesCard(day, budget) {
    const { calories: { whole, total, slices }, totals, eaten_known: known } = day;
    // What can be eaten at most is a budget; at least or exactly so much is a target.
    const heading = !budget ? 'Calories eaten' : budget.rule === 'le' ? 'Calorie budget' : 'Calorie target';
    const ofWhole = whole === 'budget' ? 'of budget' : 'of calories eaten';
    const parts = new Map();  // name -> its elements on the ring and in the legend
    let picked = null;
    let pointed = null;

    const name = svg('text', { x: 60, y: 39.5, class: 'donut-name' });
    const figure = svg('text', { x: 60, y: 64 });
    const unit = svg('text', { x: 60, y: 78, class: 'donut-unit' });
    const share = el('strong', {}, '0%');
    const sliceDot = el('span', {});
    const ofSlice = el('p', { 'aria-hidden': 'true' }, sliceDot, el('span', { class: 'donut-share' }, share), el('span', {}, ofWhole));
    const ofDay = budget && el('p', {},
      svg('svg', { width: 10, height: 10, 'aria-hidden': 'true' }, svg('circle', { cx: 5, cy: 5, r: 5, fill: levelColor(budget.level) })),
      el('span', { class: 'donut-share' }, el('strong', { 'aria-hidden': 'true' }, shareOf(budget, known)), ' ', budget.extra
        ? describing({ class: 'donut-budget', testid: 'dash-budget',
          'aria-label': `of ${budget.budget} kcal, ${budget.target} plus ${budget.extra} from exercise` },
          ofBudget(budget), el('span', { class: 'description' }, `${budget.target} + ${budget.extra} exercise`))
        : el('span', { class: 'donut-budget', testid: 'dash-budget', 'aria-hidden': 'true' }, ofBudget(budget))),
      el('span', { 'aria-hidden': 'true' }, rest(budget)));
    const detail = el('div', { class: 'donut-detail' }, ofDay, ofSlice);

    function draw() {
      const slice = slices.find((one) => one.name === (pointed || picked));
      const value = slice || known ? String(slice ? slice.kcal : totals.kcal_eaten) : '\u2014';
      name.textContent = slice ? SLICES[slice.name] : '';
      figure.textContent = value;
      unit.textContent = slice || known ? 'kcal' : '';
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
      'aria-label': !budget ? known ? `${totals.kcal_eaten} kcal eaten` : 'No food record'
        : `${heading}: ${known ? `${totals.kcal_eaten} kcal eaten, ` : ''}${spoken(budget, known)}`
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
      el('div', { class: budget ? 'calories' : 'calories free' }, ring, eatenLine(day, day.nothing_eaten ? 'Nothing eaten' : 'No food record'), slices.length > 0 && [detail,
        el('div', { class: 'donut-legend', role: 'group', 'aria-label': 'Calories by part' },
          [...parts.values()].map(({ button }) => button))]));
  }

  function targetsCard(rows, known) {
    if (!rows.length) return null;
    return card('Daily targets', { testid: 'dash-targets' }, el('ul', { class: 'targets' }, rows.map((row) => {
      const { label } = NUTRIENTS.find(({ key }) => key === row.name);
      return el('li', { testid: `dash-target-${row.name}` },
        el('span', { class: 'sr-only' }, `${label}, ${spoken(row, known)}`),
        el('div', { 'aria-hidden': 'true' }, el('span', { class: 'target-name' }, label), ' ',
          el('span', { class: 'target-share' },
            el('span', { class: 'target-pct' }, shareOf(row, known)), ' ', el('span', { class: 'target-of' }, ofBudget(row))),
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
      const bar = svg('rect', { class: `bar ${kind}`, rx: kcal ? 3 : 1 });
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
    const end = net && svg('svg', { class: 'flow-end', role: 'img', 'aria-label': `Net, ${net.figure}`, testid: 'dash-flow-end' }, mark, word);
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
      word.textContent = !net ? '' : wide ? net.figure : 'Net';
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
        const top = to > from ? y(from) - size : to < from ? y(from) : y(from) - 1;
        button.style.width = `${share}px`;
        plot.setAttribute('height', room + height);
        make(bar, { x: (share - thick) / 2, y: top, width: thick, height: size }, []);
        value.setAttribute('y', top - 5);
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
      lines.setAttribute('height', room + height);
      lines.replaceChildren(
        svg('line', { class: 'zero', x1: -aside, x2: whole + aside, y1: on(0), y2: on(0) }),
        ...columns.slice(1).map((_, index) => connector(edge(index, 1), edge(index + 1, -1), columns[index].to)),
        ...(net ? [connector(edge(count - 1, 1), start, net.to)] : []));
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
    const listed = counts && [button, lists];  // there is nothing to list on a day on which nothing was eaten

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
      net && el('p', { testid: 'dash-net' }, el('span', { class: 'sr-only' }, 'Net '),
        el('strong', {}, numberOf(net.figure)), net.figure.slice(numberOf(net.figure).length))), flowChart(flow), listed);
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

  // `rows` are {head, cells} with a cell for each of the `columns`, or null.
  function table(corner, columns, rows) {
    // The roles are written out because a table laid out as blocks loses its own.
    return el('table', { class: 'grid-table', role: 'table' },
      el('thead', { role: 'rowgroup' }, el('tr', { role: 'row' }, [corner, ...columns].map((label) =>
        el('th', { role: 'columnheader', scope: 'col' }, label)))),
      el('tbody', { role: 'rowgroup' }, rows.map(({ head, cells }) =>
        el('tr', { role: 'row' }, el('th', { role: 'rowheader', scope: 'row' }, head),
          cells.map((cell, index) =>
            el('td', { role: 'cell', 'data-label': columns[index] }, cell))))));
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
    if (!day.has_records && !day.weight && !day.summary && !day.targets.length) {
      return [weight, el('div', { class: 'no-records' }, none(), eatenLine(day))];
    }
    const budget = day.targets.find(({ name }) => name === 'kcal');
    const targets = day.targets.filter((row) => row !== budget);
    return [
      el('div', { class: 'top' }, caloriesCard(day, budget), weight),
      targetsCard(targets, day.eaten_known),
      day.has_records && burnedCard(day, targets),
      day.summary && summaryCard(day.summary),
    ];
  }

  // ---------- the week and the month ----------

  // Too many days for a column to hold or say anything.
  const isLong = (days) => days.length > 7;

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
      // On a phone they stand over the goals, which stay in sight.
      const goals = chart.previousElementSibling;
      chart.style.setProperty('--goals', goals?.matches('.week-goals') ? `${chart.offsetTop - goals.offsetTop}px` : '0px');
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

  // For a range in which the goal changes: what it was when, and a line before each day that begins
  // with another one. `goals` is null for any other.
  const goalWords = (goals) => goals && el('p', { class: 'week-goals' }, goals.caption.split(/(?<=\u00b7) /).flatMap((part) => [el('span', {}, part), ' ']));
  const goalStarts = (goals, days) => (goals?.starts ?? []).map((index) => {
    const line = el('span', { class: 'week-start' });
    line.style.left = `calc(var(--gutter) + (100% - var(--gutter)) * ${index / days.length})`;
    return line;
  });

  // `target` stands beside the name, and `headline` is the card's figure. `words(index)` is what a day
  // says: in a short range by its column, in a long one in the place of the figure.
  function weekCard({ title, target, headline, goals, testid, days, words }, marks, back) {
    const name = el('h3', {}, title, target && [' ', el('span', { class: 'week-target' }, target)]);
    const chart = weekChart(name, days.map((day, index) => (isLong(days) ? thinColumn(day, marks(index))
      : weekColumn(day, marks(index), words(index)))), back);
    const lead = isLong(days) ? selectable(chart, { title, days, lead: headline, says: (index) => ({ words: words(index) }) }) : headline;
    return el('section', { class: 'card week-card', testid }, el('div', { class: 'week-head' }, name, lead), goalWords(goals),
      isLong(days) ? chart : slidingWeek(chart, days));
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

  // A day of a long range is too thin to hold or say anything: the chart does it, by `selectable`.
  const thinColumn = (day, marks) => el('div', { class: columnClass(day), 'data-date': day.date },
    el('span', { class: 'week-plot' }, marks), el('span', { class: 'week-day' }, day.label));

  // Lets one day of a long range be chosen in its chart, and gives the place in the head of the card
  // where that day stands instead of `lead`: its date, which opens it, and what `says(index)` tells,
  // {words, parts}. All the days lie there already, hidden, so that the longest one gives the height.
  // With `tells` the chart itself shows the words of the chosen day, or its own again for -1.
  function selectable(chart, { title, days, lead, says, tells }) {
    const count = days.findLastIndex(({ state }) => state !== 'future') + 1;
    const columns = [...chart.querySelectorAll('.week-column')];
    const told = days.slice(0, count).map(({ date }, index) => {
      const { words, parts = [] } = says(index);
      const name = dayName(date);
      return {
        spoken: [name, words, ...parts.map(({ detail }) => detail)].join(', '),
        node: el('div', { class: 'day-figures', 'data-date': date },
          // Not a stop of its own: Enter on the chart does the same.
          el('button', { type: 'button', class: 'day-link', tabindex: -1, 'aria-label': `Open ${name}`,
            onclick: () => openDay(date) }, name, el('span', { 'aria-hidden': 'true' }, '\u00a0\u203a')),
          // A box for each part, so that a line ends between two of them first.
          !tells && el('span', { class: 'day-words' }, words.split(/(?<=[\u00b7,]) /).flatMap((part) => [el('span', {}, part), ' '])),
          parts.length > 0 && el('ul', { class: 'day-meals' }, parts.map(({ icon, kcal, detail }) => el('li', {},
            el('span', { class: 'sr-only' }, detail), typeIcon(icon), el('span', { 'aria-hidden': 'true' }, String(kcal)))))),
      };
    });
    const head = el('div', { class: 'day-head' }, lead, told.map(({ node }) => node));

    let at = -1;       // the day that shows
    let keep = false;  // whether it stays when the pointer leaves
    let timer = 0;
    let last = null;   // the pointer: the day under it, its place and how far it is from the date
    const describe = (index) => {
      chart.setAttribute('aria-valuenow', index + 1);
      chart.setAttribute('aria-valuetext', told[index].spoken);
    };
    const show = (index, stays) => {
      clearTimeout(timer);
      timer = 0;
      keep = stays;
      if (index === at) return;
      if (at < 0) {
        picked?.drop();
        picked = own;
      } else {
        columns[at].classList.remove('picked');
        told[at].node.classList.remove('picked');
      }
      at = index;
      tells?.(at);
      if (at < 0) {
        if (picked === own) picked = null;
        return;
      }
      columns[at].classList.add('picked');
      told[at].node.classList.add('picked');
      describe(at);
    };
    const own = {
      holds: (node) => chart.contains(node) || head.contains(node),
      stays: () => keep,
      drop: () => show(-1, false),
    };
    const byKeyboard = () => chart.matches(':focus-visible');

    const dayAt = dayFinder(chart, days);
    const leave = () => {
      if (keep || at < 0 || byKeyboard()) return;
      clearTimeout(timer);
      timer = setTimeout(show, 400, -1, false);  // time to get from the chart to the date
    };
    const fromDate = ({ clientX: x, clientY: y }) => {
      const box = told[at].node.firstChild.getBoundingClientRect();
      return Math.hypot(Math.max(box.left - x, x - box.right, 0), Math.max(box.top - y, y - box.bottom, 0));
    };
    // On its way to the date the pointer crosses other days. As long as it goes there quickly, the
    // day stays.
    const settle = (before) => {
      timer = before - last.far > 30 ? setTimeout(settle, 100, last.far) : 0;
      if (!timer) show(last.index, false);
    };
    const hover = (event) => {
      if (picked?.stays()) return;  // here or in another chart
      const index = dayAt(event.clientX);
      if (index < 0) {
        if (!timer || index !== last?.index) leave();
        last = { index };
        return;
      }
      if (at < 0) show(index, false);
      const before = last;
      last = { index, x: event.clientX, y: event.clientY, far: fromDate(event) };
      if (index === at) {
        clearTimeout(timer);
        timer = 0;
        return;
      }
      const way = before?.far === undefined ? 0 : Math.hypot(last.x - before.x, last.y - before.y);
      if (way && before.far - last.far > way / 2) timer ||= setTimeout(settle, 100, before.far);
      else show(index, false);
    };
    sliding(chart, dayAt, (index) => show(index, true));
    chart.addEventListener('pointermove', (event) => { if (event.pointerType !== 'touch') hover(event); });
    chart.addEventListener('pointerleave', ({ pointerType }) => { if (pointerType !== 'touch') leave(); });
    chart.addEventListener('click', ({ clientX }) => {
      const index = dayAt(clientX);
      if (index >= 0) show(index, true);
    });
    head.addEventListener('pointerenter', ({ pointerType }) => {
      if (pointerType === 'touch') return;
      clearTimeout(timer);
      timer = 0;
    });
    head.addEventListener('pointerleave', ({ pointerType }) => { if (pointerType !== 'touch') leave(); });
    head.addEventListener('mousedown', (event) => event.preventDefault());  // the chart keeps the focus
    chart.addEventListener('focus', () => { if (byKeyboard() && at < 0) show(count - 1, false); });
    chart.addEventListener('blur', () => { if (document.activeElement !== chart) show(-1, false); });
    chart.addEventListener('keydown', (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      const now = at < 0 ? count - 1 : at;
      const to = { ArrowLeft: Math.max(now - 1, 0), ArrowRight: Math.min(now + 1, count - 1), Home: 0, End: count - 1 }[event.key];
      if (to !== undefined) show(to, true);
      else if (event.key !== 'Enter' && event.key !== ' ') return;
      else if (at >= 0) openDay(days[at].date);
      event.preventDefault();
    });

    chart.classList.add('thin');
    for (const [name, value] of Object.entries({ role: 'slider', tabindex: 0, 'aria-label': `${title} by day`,
      'aria-valuemin': 1, 'aria-valuemax': count })) chart.setAttribute(name, value);
    describe(count - 1);
    return head;
  }

  const tick = (label, at) => placed(el('span', { class: 'week-tick' }, label), at);

  // What the range adds up to: the net, and the first and last weight with an arrow from one to the
  // other. What each counts shows on hover, tap or focus.
  function weekSummary({ net, weight }) {
    const telling = (style, spoken, detail, ...shown) => el('button', { type: 'button', class: style,
      'aria-label': `${spoken}, ${detail}` }, shown, el('span', { class: 'change-detail' }, detail));
    const nothing = (words) => el('p', { class: 'none' }, words);
    const total = () => {
      const [number, unit, side] = net.figure.split(' ');
      return telling('change', `Net calories, ${net.figure}`, net.detail,
        el('span', {}, amount(number, unit), side && [' ', el('span', { class: 'unit' }, side)]));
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
    return weekCard({ title, testid, days, words }, mark, back);
  }

  // A bar of `value` from the zero line of a scale whose sign `up` is drawn upward. The sign of the value
  // says which way it goes, also where the scale ends at zero: what is beyond an end is cut there.
  function barOf(value, { up, low, high }) {
    const at = (one) => 100 * (up === 'negative' ? high - one : one - low) / (high - low);
    const shown = Math.min(Math.max(value, low), high);
    const down = value !== 0 && (value > 0) === (up === 'negative');
    const bar = el('span', { class: 'week-bar' });
    bar.classList.toggle('down', down);
    bar.classList.toggle('cut', shown !== value);
    bar.style.height = `${Math.abs(at(shown) - at(0))}%`;
    bar.style[down ? 'top' : 'bottom'] = `${down ? 100 - at(0) : at(0)}%`;
    return bar;
  }

  // The figure of a bar, next to its end, and how far beyond that end the goal's line lies, if it does.
  function figureAt(bar, figure, goal) {
    const node = el('span', { class: 'week-value' }, figure);
    const down = bar.matches('.down');
    const side = down ? 'top' : 'bottom';
    const end = parseFloat(bar.style[side]) + parseFloat(bar.style.height);
    const beyond = (down ? 100 - goal : goal) - end;
    node.style[side] = `${end}%`;
    if (beyond > 0) node.style.setProperty('--beyond', `calc(var(--plot) * ${beyond / 100})`);
    return node;
  }

  // Each day's net from a real zero line, with the goal as a line and its sign upward. Gives the marks
  // of a day, in a short range with words where it has no bar, the scale behind them, and the height of
  // the goal's name over the chart.
  function netChart(net, all) {
    const { up, low, high, ticks, sides, days, goals } = net;
    const at = (value) => 100 * (up === 'negative' ? high - value : value - low) / (high - low);
    const zero = at(0);
    const sized = (node, one, other) => {
      node.style.height = `${Math.abs(at(one) - at(other))}%`;
      return placed(node, Math.min(at(one), at(other)));
    };
    const instead = ({ state }) => (state === 'today' ? el('span', { class: 'week-none' }, 'open')
      : state === 'empty' ? el('span', { class: 'week-none' }, 'no record') : el('span', { class: 'week-dash' }));
    // The words of the scale, in lines of 1.1em, and what each needs over the top of the chart.
    const needs = ['0px'];
    const over = (above) => needs.push(`${above} - var(--plot) * ${1 - zero / 100}`);
    const scale = ({ value, label, side, goal }) => {
      if (!goal) return tick(label, at(value));
      const node = tick(['goal', label, side].filter(Boolean).map((line) => el('span', {}, line)), at(value));
      node.classList.add(value ? 'goal' : 'goal-zero');  // at zero "goal" stands over the "0"
      if (!value) {
        over('1.65em');
        return node;
      }
      // In the middle of its line, or beyond it and the "0" where the zero is too near.
      const far = `var(--plot) * ${(at(value) - zero) / 100}`;
      const shift = `clamp(0px, (2.3em - ${far}) * 1000, 2.2em)`;
      node.style.setProperty('--shift', shift);
      over(`${far} + ${shift} + 1.65em`);
      return node;
    };
    // A side without a goal is named beside the zero.
    const atZero = ticks.some(({ value, goal }) => goal && !value);
    const word = (way) => {
      if (!sides[way]) return null;
      const node = tick(sides[way], zero);
      node.classList.add(way);
      if (way === 'up') over(atZero ? '3em' : '1.9em');
      if (way === 'up' && atZero) node.classList.add('higher');
      return node;
    };
    const back = [...goalStarts(goals, days), ...ticks.map(scale), word('up'), word('down')];
    const name = `max(${needs.join(', ')})`;
    return {
      back, name,
      marks: (index) => {
        const { value, figure, goal, level } = days[index];
        const { state } = all[index];
        const marks = [placed(el('span', { class: 'week-zero' }), zero)];
        if (state === 'counted' && value !== null) {
          const bar = barOf(value, net);
          bar.style.background = levelColor(level);
          marks.push(bar);
          if (!isLong(all)) marks.push(figureAt(bar, numberOf(figure), goal === null ? NaN : at(goal)));
        } else if (state !== 'future' && !isLong(all)) marks.push(placed(instead(all[index]), zero));
        if (goal !== null) {
          marks.push(placed(el('span', { class: 'week-goal' }), at(goal)));
          const before = days[index - 1]?.goal ?? goal;
          if (before !== goal) marks.push(sized(el('span', { class: 'week-rise' }), before, goal));
        }
        return marks;
      },
    };
  }

  // The range's calories in two views that take the same room, so that nothing moves between them:
  // each day's net against its target, and what was burned and eaten, with the net above.
  function weekCalories({ calories, days: all }) {
    if (!calories) return null;
    const { days, net, rows, high } = calories;
    const title = 'Calories';
    const name = el('h3', {}, title);
    const thin = isLong(days);
    const column = (day, marks) => {
      const long = weekday(day.date, 'long');
      return el('div', { class: columnClass(day), 'data-date': day.date }, marks,
        day.state === 'future' ? el('span', { class: 'week-day' }, dayLetters(day))
          : el('button', { type: 'button', class: 'week-day', 'aria-label': `Open ${long}`,
            onclick: () => openDay(day.date) }, dayLetters(day)));
    };
    const none = (words) => words && el('span', { class: 'week-none' }, words);
    // `line(index)` and `tells` are for a long range, see `selectable`.
    const lay = (view, lead, columns, back, line, tells, goals) => {
      const chart = weekChart(name, columns, back);
      const first = el('div', { class: 'week-lead' }, lead);
      const says = (index) => ({ words: line(index), parts: days[index].eaten?.parts });
      return el('div', { class: 'week-view', 'data-shows': view },
        thin ? selectable(chart, { title, days, lead: first, says, tells }) : first, goalWords(goals), thin ? chart : slidingWeek(chart, days));
    };

    const netView = () => {
      const { marks, back, name: over } = netChart(net, all);
      const lead = net.notice ? el('p', { class: 'none' }, net.notice) : el('p', { class: 'week-figure' }, net.headline?.note ?? '\u2014');
      const words = (index) => net.days[index].detail;
      const view = lay('net', lead, all.map((day, index) => {
        if (thin) return thinColumn(day, marks(index));
        const { detail } = net.days[index];
        const shown = el('span', { class: 'week-plot' }, marks(index));
        return column(day, day.state === 'future' ? shown : describing({ class: 'week-aim',
          'aria-label': `${weekday(day.date, 'long')}, ${detail}` }, shown, el('span', { class: 'description' }, detail)));
      }), back, words, undefined, net.goals);
      view.style.setProperty('--name', over);
      return view;
    };

    // What was eaten can be known and 0: a thin mark, where a day without a record has none.
    const stack = (day, side) => el('div', { class: `week-stack ${side}` }, day[side]?.kcal === 0 && el('span', { class: 'week-fill zero' }), day[side]?.parts.filter(({ kcal }) => kcal).map(({ type, icon, kcal, detail }) => {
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
    // For a long range what was eaten, the exercise and the net, one under the other on the same days
    // and each on its own scale. Over each row stands its figure, or that of the chosen day.
    const rowsView = () => {
      const upTo = ({ up, low: from, high: to }, value) => 100 * (up === 'negative' ? to - value : value - from) / (to - from);
      const columns = all.map((day, index) => thinColumn(day, rows.map((row) => {
        const value = row.values[index];
        const bar = value === null ? null : barOf(value, row);  // today can go beyond the scale, which is that of the finished days
        if (bar && row.name === 'net') bar.style.background = levelColor(net.days[index].level);
        return el('span', { class: `week-row ${row.name}` }, bar);
      })));
      const figures = rows.map(({ figure }) => el('span', {}, figure));
      const figureOf = ({ name: row, values }, index) => {
        const { state, burned } = days[index];
        const soFar = state === 'today' ? ' so far' : '';
        if (values[index] === null) return { eaten: `no record${soFar}`, exercise: 'none' }[row] ?? '\u2014';
        if (row !== 'net') return `${values[index]} kcal${row === 'eaten' ? soFar : ''}`;
        return `${net.days[index].figure} \u00b7 base burn ${burned.parts.find(({ type }) => type === 'base').kcal}`;
      };
      const tells = (index) => rows.forEach((row, at) => {
        const text = index < 0 ? row.figure ?? '' : figureOf(row, index);
        figures[at].replaceChildren(...text.split(/ (?=\u00b7)/).flatMap((part) => [el('span', {}, part), ' ']));
      });
      const view = lay('breakdown', null, columns, rows.map((row, at) => el('div', { class: 'week-row' },
        el('p', { class: 'week-caption' }, el('strong', {}, row.title), ' ', figures[at]),
        row.ticks.map(({ value, label, side }) => [placed(el('span', { class: 'week-grid' }), upTo(row, value)),
          tick([label, side].filter(Boolean).map((line) => el('span', {}, line)), upTo(row, value))]).flat(),
        placed(el('span', { class: 'week-zero' }), upTo(row, 0)))), (index) => days[index].line, tells);
      view.classList.add('rows');
      // The chart is a slider, which hides what is in it from screen readers.
      view.prepend(el('p', { class: 'sr-only' }, rows.map(({ title: row, figure }) => [row, figure].filter(Boolean).join(': ')).join('; ')));
      return view;
    };
    const breakdown = () => lay('breakdown', el('ul', { class: 'week-legend' }, key('burned', 'Burned'), key('eaten', 'Eaten')),
      days.map((day, index) => telling(column(day, [
        el('span', { class: 'week-net' }, day.net !== null && [el('span', { class: 'sr-only' },
          `${weekday(day.date, 'long')}, burned ${day.burned.kcal}, eaten ${day.eaten.kcal}, ${net.days[index].figure}`), el('span', { 'aria-hidden': 'true' }, numberOf(net.days[index].figure))]),
        el('div', { class: 'week-plot' }, stack(day, 'burned'), stack(day, 'eaten'), el('div', { class: 'week-over' }, none(day.note)))]), day.line)),
      has('net') && el('span', { class: 'week-net-name' }, 'Net'));

    // Without a base burn there is no net to choose, and the notice says so.
    if (!net.days) {
      return el('section', { class: 'card week-card', testid: 'dash-week-calories' }, el('div', { class: 'week-switch' }, name),
        el('p', { class: 'none' }, net.notice), thin ? rowsView() : breakdown());
    }
    const views = [netView(), thin ? rowsView() : breakdown()];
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
  function tracker({ title, name, unit, average, target, goals, high, days }, week) {
    const sized = (node, value) => { node.style.height = `${100 * Math.min(value / high, 1)}%`; return node; };
    const marks = (index) => {
      const { amount: eaten, goal, level, cut } = days[index];
      const { state } = week[index];
      if (eaten === null) return state === 'future' || isLong(week) ? null : el('span', { class: 'week-none' }, state === 'today' ? 'open' : 'no record');
      const bar = sized(el('span', { class: 'week-bar' }), eaten);
      bar.style.background = levelColor(level);
      bar.classList.toggle('cut', cut);
      return [goal !== null && sized(el('span', { class: 'week-track' }), goal), bar,
        goal !== null && eaten > goal && placed(el('span', { class: 'week-edge' }), 100 * goal / high)];
    };
    return weekCard({
      title, target: target?.label, goals, testid: `dash-tracker-${name}`, days: week, words: (index) => days[index].detail,
      headline: el('p', { class: 'week-figure' }, average === null ? '\u2014' : [amount(average, unit), el('span', { class: 'unit' }, ' a day')]),
    }, marks, goalStarts(goals, week));
  }

  function weekTrackers({ trackers: all, days }) {
    return all.length > 0 && el('section', { class: 'week-trackers', testid: 'dash-trackers' }, el('h3', {}, 'Nutrients'),
      el('div', { class: 'trackers' }, all.map((item) => tracker(item, days))));
  }

  // The types of a range's food or exercise, the largest first, as the server orders them.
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

  function drawRange(week) {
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

  // ---------- the scans ----------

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
      card('', {}, table('Date', SCAN_COLUMNS.map(([, label]) => label), rows)),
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

  const kindOf = (tab) => {
    const { key, kinds } = RANGES[tab];
    return view.kinds[tab] ||= Object.hasOwn(kinds, recall(key)) ? recall(key) : Object.keys(kinds)[0];
  };

  // Between the arrows stand two lines: a name and its dates, or dates without a name and the way
  // back to today. The name and the neighbors of a range come with its answer, `data`.
  function drawBar(data) {
    const { tab } = view;
    const now = today();
    const date = view.date || now;
    const kind = RANGES[tab]?.kinds[kindOf(tab)];
    for (const button of page.tabs) button.setAttribute('aria-pressed', String(button.dataset.tab === tab));
    page.range.hidden = tab === 'scans';
    for (const [index, button] of page.steps.entries()) {
      button.disabled = !!kind && index === 1 && (data ? data.next === null : !view.date);
      button.setAttribute('aria-label', `${index ? 'Next' : 'Previous'} ${kind ? kind.step : 'day'}`);
    }
    let [title, sub, back] = ['', '', false];
    if (kind) {
      const dates = data && rangeDates(data);
      if (!data) title = view.date ? '' : kind.title;
      else if (data.title) [title, sub] = [data.title, dates];
      else [title, back] = [dates, true];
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

  function markKinds() {
    for (const group of page.kinds) {
      const { tab } = group.dataset;
      group.hidden = tab !== view.tab;
      for (const button of group.children) button.setAttribute('aria-pressed', String(button.dataset.kind === kindOf(tab)));
    }
  }

  // Read the view on screen. What it held stays, dimmed, until the answer is here.
  async function refresh() {
    if (!page) return;
    const { tab } = view;
    const ranged = tab in RANGES;
    const now = today();
    const date = view.date || now;
    const keyAt = (day) => (ranged ? `${kindOf(tab)} ${day}` : tab === 'day' ? `day ${day}` : tab);
    let key = keyAt(date);
    latest += 1;
    const token = latest;
    if (!ranged || barred !== tab) drawBar();  // the name of the range before stays until the answer
    markKinds();
    barred = tab;
    page.body.setAttribute('aria-busy', 'true');
    if (key !== drawn) {
      Object.assign(weight, { note: '', awaited: '' });
      Object.assign(eaten, { note: '', awaited: null });
    }
    page.content.inert = key !== drawn;  // nothing is pressed in one day or view on the way to another
    let nodes = null;
    let failure = '';
    let unreadable = false;  // the records themselves, so nothing drawn from them stands any more
    try {
      const [data] = await Promise.all([
        read(ranged ? `range/${kindOf(tab)}/${date}/${now}` : { day: `day/${date}`, scans: 'scans' }[tab]),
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
      if (data.date === eaten.date && (eaten.awaited === null ? !eaten.saving
        : data.nothing_eaten === eaten.awaited || data.food.length > 0)) eaten.note = '';
      // The same again, as on coming back to the page: what is open or pressed there stays.
      const answer = JSON.stringify([drawings.size, data]);
      if (key !== drawn || answer !== source) {
        resizes.disconnect();
        unpick = picked = markUnit = markEaten = null;
        nodes = { day: drawDay, week: drawRange, month: drawRange, scans: drawScans }[tab](data);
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
    page.content.inert = false;
    page.failure.textContent = failure && key === drawn && !unreadable ? `${failure} The figures below may be out of date.` : failure;
    page.notice.hidden = !failure;
    // Figures of another view or day never stay under the name of this one.
    if (nodes || key !== drawn || unreadable) {
      const flow = () => page.content.querySelector('.flow');
      const across = key === drawn && flow()?.scrollLeft;
      // The unit switch and the line about a day without food keep the focus through a press.
      const held = page.content.contains(document.activeElement) && document.activeElement.hasAttribute('aria-disabled')
        && document.activeElement.dataset.testid;
      page.content.replaceChildren(...(nodes || []).filter(Boolean));
      if (held) page.content.querySelector(`[data-testid="${held}"]`)?.focus({ preventScroll: true });
      if (across && flow()) {
        flow().parentNode.redraw(flow().clientWidth);  // it needs its width to be scrolled
        flow().scrollLeft = across;
      }
      page.content.dataset.testid = tab === 'scans' ? 'dash-scans' : 'dash-content';
      if (key !== drawn) page.body.scrollTop = 0;
      drawn = nodes ? key : '';
    }
    markUnit?.();
    markEaten?.();
  }

  function go(to) {
    Object.assign(view, { from: null }, to);
    if (view.tab === 'day' && view.date === today()) view.date = null;
    range = null;
    ahead = 0;
    refresh();
  }

  const openDay = (date) => go({ tab: 'day', date, from: { tab: view.tab, date } });

  // The server says which range is beside one. What is pressed before its answer waits for it.
  function step(way) {
    if (!(view.tab in RANGES)) {
      go({ date: moved(view.date || today(), way), from: view.from });
    } else if (range) {
      const date = way < 0 ? range.previous : range.next;
      if (date) go({ date });
    } else {
      ahead += way;
      refresh();
    }
  }

  // A choice always shows its range with today, also from an earlier one and when it is the choice already.
  function chooseKind(kind) {
    view.kinds[view.tab] = kind;
    remember(RANGES[view.tab].key, kind);
    go({ date: null });
  }

  // On the way down: Safari on iPhone sends no click for what cannot be clicked.
  const letGo = ({ target }) => {
    if (!target.closest('[data-slice]')) unpick?.();
    if (!told?.contains(target)) tell(null, false);
    if (!picked?.holds(target)) picked?.drop();
  };

  const escape = ({ key }) => {
    if (key !== 'Escape') return;
    tell(null, false);
    picked?.drop();
  };

  const comeBack = () => { if (document.visibilityState === 'visible') refresh(); };

  function show(container, saves, name) {
    hide();
    save = saves;
    resizes = new ResizeObserver((changes) => {
      for (const { target, contentRect } of changes) if (contentRect.width) target.redraw(contentRect.width);
    });
    const tabs = TABS.map(([tab, label]) => el('button', {
      type: 'button', 'data-tab': tab, testid: `dash-tab-${tab}`,
      onclick: () => go({ tab, date: tab === view.from?.tab ? view.from.date : null }),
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
    const kinds = Object.entries(RANGES).map(([tab, { label, kinds: all }]) => el('div', {
      class: 'tabs range-kinds', role: 'group', 'aria-label': label, 'data-tab': tab, hidden: true,
    }, Object.entries(all).map(([kind, { label: words }]) => el('button', {
      type: 'button', 'data-kind': kind, testid: `dash-kind-${kind}`, onclick: () => chooseKind(kind) }, words))));
    const failure = el('p', {});
    const notice = el('div', { class: 'notice', role: 'alert', hidden: true }, failure,
      el('button', { type: 'button', class: 'button', onclick: refresh }, 'Try again'));
    const content = el('div', { class: 'dash-content' });
    const body = el('div', { class: 'dash-body' }, notice, content);
    page = { container, name, tabs, steps, range: dates, title, sub, back, kinds, failure, notice, content, body };
    container.replaceChildren(
      el('div', { class: 'dash-bar' }, el('div', { class: 'tabs', role: 'group', 'aria-label': 'View' }, tabs), dates, kinds), body);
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
    unpick = picked = markUnit = markEaten = null;
  }

  return { show, hide };
})();
