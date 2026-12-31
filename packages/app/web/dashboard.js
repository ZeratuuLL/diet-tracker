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
    { key: 'kcal_burned', name: 'burned', label: 'Burned', unit: 'kcal' },
    { key: 'kcal_net', name: 'net', label: 'Net', unit: 'kcal' },
    { key: 'protein_g', name: 'protein', label: 'Protein', unit: 'g' },
    { key: 'fat_g', name: 'fat', label: 'Fat', unit: 'g' },
    { key: 'carbs_g', name: 'carbs', label: 'Carbs', unit: 'g' },
    { key: 'fiber_g', name: 'fiber', label: 'Fiber', unit: 'g' },
  ];
  const NUTRIENTS = FIGURES.filter((figure) => figure.unit === 'g');
  const SPLIT = [['protein', 'Protein'], ['fat', 'Fat'], ['carbs', 'Carbs']];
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

  // Calories, protein and fat large; carbs and fiber after them, smaller.
  function figures(values) {
    return el('dl', { class: 'figures' }, FIGURES.filter(({ key }) => key in values).map(({ key, name, label, unit }) =>
      el('div', { class: `figure ${name}`, testid: `dash-${name}` },
        el('dt', {}, label), el('dd', {}, amount(values[key], unit)))));
  }

  function splitCard(split) {
    if (!split) return null;
    const bar = svg('svg', { class: 'split-bar', width: '100%', height: 10, 'aria-hidden': 'true' });
    const total = SPLIT.reduce((sum, [name]) => sum + split[`${name}_pct`], 0);  // 99 to 101, only to fill the bar
    let at = 0;
    const edges = [];
    for (const [name] of SPLIT) {
      const width = split[`${name}_pct`] * 100 / total;
      if (!width) continue;
      bar.append(svg('rect', { class: `fill ${name}`, x: `${at}%`, width: `${width}%`, height: 10 }));
      if (at) edges.push(svg('line', { class: 'gap', x1: `${at}%`, x2: `${at}%`, y1: 0, y2: 10 }));
      at += width;
    }
    bar.append(...edges);
    return card('Calories by nutrient', { testid: 'dash-split' }, bar,
      el('dl', { class: 'split-legend' }, SPLIT.map(([name, label]) =>
        el('div', {}, el('dt', {}, el('span', { class: `swatch ${name}` }), label),
          el('dd', {}, amount(split[`${name}_kcal`], 'kcal'), ' ', amount(split[`${name}_pct`], '%'))))));
  }

  // ---------- daily targets ----------

  // The gray target from the left edge, after it a hatched piece for the calories burned, and
  // over both, thinner, what was eaten. `scale` is the amount at the full width, so nothing is
  // cut off, and the mark shows where the target ends even under the color.
  function targetBar({ target, extra, budget, eaten, scale }) {
    const at = (value) => `${100 * value / scale}%`;
    const mark = (style) => svg('line', { class: style, x1: at(target), x2: at(target), y1: 0, y2: 24 });
    return svg('svg', { class: 'target-bar', width: '100%', height: 24, 'aria-hidden': 'true' },
      svg('rect', { class: 'target-reference', width: at(target), y: 3, height: 18 }),
      extra > 0 && [hatch(), svg('rect', { class: 'target-extra', fill: 'url(#target-hatch)',
        x: at(target), width: at(budget - target), y: 3.5, height: 17 })],
      eaten > 0 && svg('rect', { class: 'target-eaten', width: at(eaten), y: 7, height: 10 }),
      mark('target-edge'), mark('target-mark'));
  }

  const hatch = () => svg('pattern', { id: 'target-hatch', width: 5, height: 5, patternUnits: 'userSpaceOnUse',
    patternTransform: 'rotate(45)' }, svg('line', { class: 'target-hatch', y2: 5 }));

  // The same look under and over a target: the figures say which, without a verdict.
  function targetRow(row) {
    const { name, unit, target, extra, eaten, pct, left, over } = row;
    const label = name === 'kcal' ? 'Calories' : NUTRIENTS.find(({ key }) => key === name).label;
    return el('li', { class: 'target', testid: `dash-target-${name}` },
      el('span', { class: 'target-name' }, label), ' ',
      el('span', { class: 'target-amount' }, el('strong', {}, String(eaten)), ' of ', amount(target, unit)), ' ',
      el('span', { class: 'target-pct' }, amount(pct, '%')), ' ',
      el('span', { class: 'target-rest' }, amount(over > 0 ? over : left, unit), over > 0 ? ' over' : ' left'), ' ',
      targetBar(row),
      extra > 0 && el('span', { class: 'target-note' },
        svg('svg', { width: 18, height: 12, 'aria-hidden': 'true' },
          svg('rect', { class: 'target-extra', fill: 'url(#target-hatch)', x: 0.5, y: 0.5, width: 17, height: 11 })),
        el('span', {}, 'Extra from exercise: ', amount(extra, unit))));
  }

  const targetCard = (rows) => card('Daily target', { testid: 'dash-targets' },
    el('ul', { class: 'targets' }, rows.map(targetRow)));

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
      const days = (iso) => Math.round((parse(iso) - parse(start)) / DAY_MS);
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

  function entry(record, details) {
    return el('li', { class: 'entry', 'data-id': record.id },
      el('span', { class: 'entry-name' }, record.name),
      amount(record.kcal, 'kcal'),
      details);
  }

  const entries = (title, testid, records, details = () => null) => card(title, { testid },
    records.length ? el('ul', { class: 'entries' }, records.map((record) => entry(record, details(record)))) : none());

  const nutrients = (food) => el('span', { class: 'entry-details' }, NUTRIENTS.map(({ key, label, unit, name }) =>
    el('span', { class: name }, `${label} `, amount(food[key], unit))));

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

  function drawDay(day) {
    const targets = day.targets?.length ? targetCard(day.targets) : null;
    if (!day.has_records && !day.weight && !day.summary) return [targets, none()];
    const weight = card('Weight', { testid: 'dash-weight' },
      day.weight ? el('div', { class: 'weight' },
        el('p', { class: 'weight-value' }, amount(day.weight.value, day.weight.unit)), weightChange(day)) : none());
    const summary = day.summary && summaryCard(day.summary);
    if (!day.has_records) return [targets, card('Food and exercise', {}, none()), weight, summary];
    const split = targets ? null : splitCard(day.split);
    return [
      card('Totals', {}, figures(day.totals)),
      targets,
      split ? el('div', { class: 'pair' }, split, weight) : weight,
      entries('Food', 'dash-food', day.food, nutrients),
      entries('Exercise', 'dash-exercise', day.exercise),
      summary,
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
    const open = (date) => el('button', { type: 'button', class: 'day-link', onclick: () => go({ tab: 'day', date }) }, dayName(date));
    return [
      card('Average', { testid: 'dash-averages' }, averages ? [
        el('p', { class: 'aside' }, `Per day over ${counted} ${counted === 1 ? 'day' : 'days'} with records`),
        figures(averages),
      ] : none()),
      weightTrend(period),
      counted > 0 && card('Days', { testid: 'dash-days' }, table('Day',
        FIGURES.map(({ label, name, unit }) => ({
          label, style: name === 'carbs' || name === 'fiber' ? 'quarter minor' : unit === 'g' && 'quarter',
        })),
        days.toReversed().map((day) => ({
          head: open(day.date),
          blank: !day.has_records,
          cells: FIGURES.map(({ key, unit }) => day.has_records && amount(day[key], unit)),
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
    refresh();
  }

  function hide() {
    if (!page) return;
    latest += 1;
    resizes.disconnect();
    document.removeEventListener('visibilitychange', comeBack);
    page.container.replaceChildren();
    page = null;
    drawn = '';
  }

  return { show, hide };
})();
