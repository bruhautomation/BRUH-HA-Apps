// Morph's cards as Home Assistant cards (docs/design/morph-on-lovelace.md §2.3).
//
// Every kind in cards.js's TYPES is registered here as an ordinary Lovelace
// custom card, `custom:morph-<kind>-card`, so it goes anywhere a card goes:
// any view type, any stack, HA's card picker (under Custom cards, every name
// starting "Morph ·" so they sit together), and HA's own visual editor
// (`getConfigForm`, the schema HA draws for good cards). The faces are
// cards.js's own, drawn inside `<ha-card>` with Morph's tokens mapped onto the
// theme's variables (`.t-ha`), so any Home Assistant theme dresses them and a
// Morph theme (themes/morph.yaml) gives them Morph's palette.
//
// The grammar is Morph's: TAP does the main thing, SLIDE sets a level, HOLD
// (or a tap on a card with no main thing) opens it in place with its options
// and its history, and the card grows; HA's own more-info is one press away
// from an opened card. A card given `tap_action`, `hold_action` or
// `double_tap_action` does what HA's own cards do with them instead (the
// `hass-action` event HA handles for every card). This module is loaded on
// every page (frontend.add_extra_js_url) and defines nothing twice.
//
// SIZE IS HOME ASSISTANT'S. In a sections view every kind declares a size
// in rows and columns (`SIZES`, through `getGridOptions`), the person
// resizes it with HA's own handles, and the face FILLS whatever it is given:
// a strip becomes a taller slider, a reading's sparkline takes the height, a
// camera's picture fills the card, and a card too small for its full face
// drops its secondary lines (`data-h`, measured) rather than being cut off.
// Opening a card at a fixed height lets its grid cell grow for as long as it
// is open (the cell is HA's `.card.fit-rows`; when it cannot be found the
// opened part scrolls inside the card instead).

import { TYPES, hueColor, memberCall, memberSlides } from './cards.js';
import { sceneView } from './scenes.js';
import { CSS as STYLES, FIELD_FLOOR } from './styles.js';
import { esc, friendly, clamp, hue, HUES, setClock, setQuiet, setMachines, setStarted, followMorph, loadMorph, statusKin } from './util.js';
import { quietLine } from './blank.js';
import { feedHealth } from './salience.js';
import { morph } from './morph-dom.js';
import * as history from './history.js';

export const PREFIX = 'morph-';
export const SUFFIX = '-card';
export const tagOf = (kind) => PREFIX + kind.replace(/_/g, '-') + SUFFIX;
export const DOCS = 'https://github.com/bruhautomation/BRUH-HA-Apps/blob/main/brain/DOCS.md#morph-cards';

// What each kind is to the card picker and the editor. `domains` filters the
// entity picker; `multi` is a card over a list of entities. A kind this
// house's own copy of cards.js adds is registered too (`kindInfo`).
export const KINDS = {
  light: { name: 'Light', description: 'A light as a strip: tap toggles, slide sets the brightness, hold for colour and history.', domains: ['light'] },
  light_group: { name: 'Light group', description: 'A room of lights in one strip, each light a lane; hold for each light.', domains: ['light'], group: true },
  cover_group: { name: 'Cover group', description: 'Blinds or shades that move together, in one strip, each one a lane; hold for each of them.', domains: ['cover'], group: true },
  fan_group: { name: 'Fan group', description: 'Fans that run together, in one strip, each fan a lane; hold for each fan.', domains: ['fan'], group: true },
  fan: { name: 'Fan', description: 'Tap toggles, slide sets the speed.', domains: ['fan'] },
  cover: { name: 'Cover', description: 'Blinds, shades and garage doors. Slide sets the position; a garage door asks before it opens.', domains: ['cover'] },
  lock: { name: 'Lock', description: 'Tap to lock or unlock, with a second tap to confirm.', domains: ['lock'] },
  switch: { name: 'Switch', description: 'A switch, helper, siren or automation as a strip.', domains: ['switch', 'input_boolean', 'siren', 'automation'] },
  button: { name: 'Button', description: 'A button, script or scene to run, with when it last ran.', domains: ['button', 'input_button', 'script', 'scene'] },
  vacuum: { name: 'Vacuum', description: 'Start, dock and the state of a vacuum.', domains: ['vacuum'] },
  climate: { name: 'Thermostat', description: 'The temperature on a ruler with the target band; up to four script or scene buttons.', domains: ['climate'], actions: true },
  sensor: { name: 'Sensor', description: 'A reading with today’s sparkline; hold for its history.', domains: ['sensor'] },
  readings: { name: 'Readings', description: 'Several temperature or humidity sensors on one chart.', domains: ['sensor'], multi: true },
  meter: { name: 'Meter', description: 'An energy, water or gas meter: today, and the last seven days as bars.', domains: ['sensor'] },
  media: { name: 'Media', description: 'A media player: what is playing, play and pause, volume and source.', domains: ['media_player'] },
  camera: { name: 'Camera', description: 'A snapshot every ten seconds; opened, it streams.', domains: ['camera'] },
  list: { name: 'Openings', description: 'Doors, windows, motion and leaks as a list that says what needs you.', domains: ['binary_sensor'], multi: true },
  person: { name: 'Person', description: 'Who is home, and since when.', domains: ['person'] },
  weather: { name: 'Weather', description: 'Now and the forecast.', domains: ['weather'] },
  alarm: { name: 'Alarm', description: 'The alarm’s modes as buttons; disarming asks twice.', domains: ['alarm_control_panel'] },
  scenes: { name: 'Scenes', description: 'A row of scenes, with the one the lights are still in lit.', domains: ['scene'], multi: true },
  entity: { name: 'Entity', description: 'Any entity as a strip with its state.', domains: null },
  note: { name: 'Note', description: 'A line of words on the dashboard.', note: true },
};

// The size each kind starts at in a sections view (12 columns; a row is
// 56px and the gap 8px, so n rows is 64n - 8 px), and how small it may go.
// Measured off the faces in real Home Assistant (tests/realha): a strip is
// one row (an alarm too); a reading or a player two; a camera or a forecast three. A list's
// length is the house's, a thermostat's row of modes and a row of scenes wrap
// with the room they have, so those keep HA's automatic height until somebody
// sets one.
export const SIZES = {
  strip: { columns: 6, min_columns: 3, rows: 1, min_rows: 1 },
  light_group: { columns: 12, min_columns: 6, rows: 1, min_rows: 1 },
  cover_group: { columns: 12, min_columns: 6, rows: 1, min_rows: 1 },
  fan_group: { columns: 12, min_columns: 6, rows: 1, min_rows: 1 },
  sensor: { columns: 6, min_columns: 3, rows: 2, min_rows: 1 },
  meter: { columns: 6, min_columns: 3, rows: 2, min_rows: 1 },
  media: { columns: 12, min_columns: 6, rows: 2, min_rows: 1 },
  alarm: { columns: 12, min_columns: 6, rows: 1, min_rows: 1 },
  climate: { columns: 12, min_columns: 6, rows: 'auto', min_rows: 2 },
  camera: { columns: 12, min_columns: 6, rows: 3, min_rows: 2 },
  weather: { columns: 12, min_columns: 6, rows: 3, min_rows: 1 },
  readings: { columns: 12, min_columns: 6, rows: 4, min_rows: 2 },
  list: { columns: 12, min_columns: 6, rows: 'auto', min_rows: 1 },
  scenes: { columns: 12, min_columns: 6, rows: 'auto', min_rows: 1 },
  note: { columns: 12, min_columns: 3, rows: 1, min_rows: 1 },
};
export const STRIPS = ['light', 'fan', 'cover', 'lock', 'switch', 'button', 'vacuum', 'person', 'entity'];
export function sizeOf(kind, T) {
  if (SIZES[kind]) return { ...SIZES[kind] };
  if (STRIPS.includes(kind)) return { ...SIZES.strip };
  // A house's own kind: its Morph size, one row per 64px it wanted.
  const it = (T && T.item) || {};
  const wide = it.full || it.span >= 2;
  return { columns: wide ? 12 : 6, min_columns: wide ? 6 : 3, rows: 'auto', min_rows: 1 };
}

// A kind this house's own copy of cards.js added: named and described from
// its key, any entity, so it is in HA's picker and editor like the rest.
export function kindInfo(kind) {
  if (KINDS[kind]) return KINDS[kind];
  const words = String(kind).replace(/[_-]+/g, ' ');
  return { name: words[0].toUpperCase() + words.slice(1), description: 'A card from this house\u2019s own Morph code.', domains: null, house: true };
}

// Morph's tokens on the theme's variables. A Morph theme sets the --morph-*
// palette; any other theme gets Morph's hues mixed toward its own text colour,
// so a label in one is 4.5:1 on that theme's cards, light or dark (a fixed
// mid-tone was 2.6:1 on white and on near-black alike).
// The fonts are the dashboard's too. Morph's display font comes from an outside
// server and only Morph's own page asks for it, so a figure here falls back to
// the font Home Assistant sets, never to the browser's.
export const HA_THEME = `
.t-ha{--m-font:var(--ha-font-family-body,var(--primary-font-family,Roboto,Noto,sans-serif));--m-font-display:'Bricolage Grotesque',var(--m-font);--bg:var(--primary-background-color);--surface:var(--ha-card-background,var(--card-background-color,#fff));--sunk:var(--secondary-background-color,rgba(127,127,127,.08));--line:var(--divider-color,rgba(127,127,127,.2));--line2:color-mix(in oklab,var(--primary-text-color,#888) 24%,transparent);--text:var(--primary-text-color);--muted:var(--secondary-text-color);--quiet:color-mix(in oklab,var(--morph-quiet,var(--secondary-text-color)) 82%,var(--primary-text-color,#888));--chip:color-mix(in oklab,var(--primary-text-color,#888) 7%,transparent);--hover:color-mix(in oklab,var(--primary-text-color,#888) 4%,transparent);--lpull:var(--primary-text-color);--ink:var(--morph-ink,var(--card-background-color,#fff));--amber:var(--morph-amber,color-mix(in oklab,#E5A04A 55%,var(--primary-text-color,#888)));--sand:var(--morph-sand,color-mix(in oklab,#C4A86C 55%,var(--primary-text-color,#888)));--sky:var(--morph-sky,color-mix(in oklab,#6EA2E6 55%,var(--primary-text-color,#888)));--violet:var(--morph-violet,color-mix(in oklab,#9A84E4 55%,var(--primary-text-color,#888)));--teal:var(--morph-teal,color-mix(in oklab,#2FA89D 55%,var(--primary-text-color,#888)));--lime:var(--morph-lime,color-mix(in oklab,#8BB238 55%,var(--primary-text-color,#888)));--rose:var(--morph-rose,color-mix(in oklab,#DE6E5D 55%,var(--primary-text-color,#888)));--peach:var(--morph-peach,color-mix(in oklab,#DE8D58 55%,var(--primary-text-color,#888)));--indigo:var(--morph-indigo,color-mix(in oklab,#7383DE 55%,var(--primary-text-color,#888)))}
`;

// What changes because the card is in a Lovelace grid and not in Morph's
// layout engine: the tile is in the flow (the engine positioned it), the card
// is ha-card's, and Morph's own ring would draw a second border inside it.
// In a grid cell (`:host([grid])`, HA sets `layout = "grid"` in a sections
// view) the face fills the cell: every wrapper down to the face is the
// cell's height, a strip stretches, and the part of a box that is a picture
// (a sparkline, the week's bars, a camera, a chart) takes what is left. The
// measured height (`data-h`: xs under 80px, s under 136px) drops what does
// not fit, a line at a time, instead of cutting the card off.
export const LOCAL = `
:host{display:block}
:host([hidden]){display:none}
:host([grid]){height:100%}
ha-card{overflow:hidden;height:100%}
.morph.mc{min-height:0;background:transparent;font-size:14px}
.mc .mtile{position:relative;inset:auto;border-radius:0;background:transparent;outline:none}
.mc .tc{position:relative}
/* The card fills its cell, so a tint (a person's strip, a note) runs to the card's edges instead of stopping under the content; HA's own card draws the border and the radius. */
ha-card>div,.morph.mc,.mc .mtile,.mc .tc,.mc .face{height:100%}
.mc .face>.strip{height:100%;min-height:56px}
.mc .note,.mc .notecard{border-radius:0;height:100%}
:host([grid]) ha-card>div,:host([grid]) .morph.mc,:host([grid]) .mc .mtile{height:100%}
:host([grid]) .mc .tc{height:100%;display:flex;flex-direction:column}
:host([grid]) .mc .face{flex:1 1 auto;min-height:0;display:flex;flex-direction:column}
:host([grid]) .mc .face>*{flex:1 1 auto;min-height:0}
:host([grid]) .mc .strip{height:auto;min-height:0}
:host([grid]) .mc .box,:host([grid]) .mc .camtile{min-height:0;overflow:hidden}
:host([grid]) .mc .box>svg:last-child,:host([grid]) .mc .box>.cols:last-child,:host([grid]) .mc .box>div:last-child:empty{flex:1 1 auto;min-height:12px;margin-top:auto}
:host([grid]) .mc .box>.cols:last-child{height:auto!important;align-items:flex-end}
:host([grid]) .mc .box>svg:last-child{height:auto!important}
:host([grid]) .mc .box>:last-child{margin-top:auto}
/* As high switched off as on: its cell is its own height, and the cards under it would move. */
:host([grid]) .mc .cl-main{min-height:59px}
:host([grid]) .mc .box.ov .ovrow{flex:1 1 auto;min-height:60px}
:host([grid]) .mc .box.ov .ovplot,:host([grid]) .mc .box.ov .ovplot svg{height:100%!important}
:host([grid]) .mc .camtile{display:flex;flex-direction:column}
:host([grid]) .mc .campic{flex:1 1 auto;height:auto;min-height:40px}
:host([grid]) .mc .notecard,:host([grid]) .mc .note{height:100%}
:host([grid]) .mc .box>*{flex-shrink:0}
:host([grid]) .mc .scset{overflow:auto}
:host([grid]) .mc.open .face{flex:0 0 auto}
:host([grid]) .mc.open .more{flex:1 1 auto;min-height:0;overflow:auto}
:host([opened]) ha-card>div,:host([opened]) .morph.mc,:host([opened]) .mc .mtile,:host([opened]) .mc .tc{height:auto}
:host([opened]) .mc.open .more{overflow:visible}
.mc[data-h="s"] .box>.row.small:last-child,.mc[data-h="s"] .box>.cl-ctl{display:none}
:host([grid]) .mc .chart svg{max-height:none}
.mc[data-h="s"] .box>svg:last-child,.mc[data-h="s"] .box>.cols:last-child{min-height:8px}
.mc[data-h="xs"] .box{flex-direction:row;align-items:center;gap:12px;padding:0 16px}
.mc[data-h="xs"] .box>*:not(:first-child):not(.rowb){display:none}
.mc[data-h="xs"] .box>:first-child{flex:1 1 auto;min-width:0}
.mc[data-h="xs"] .box>.rowb{flex:0 0 auto}
:host([grid]) .mc[data-h="xs"] .box>:last-child{margin-top:0}
/* One row holds a name of two lines and a status, or a button beside them: a longer name ends in an ellipsis, and nothing goes past the card's edge. */
.mc[data-h="xs"] .sline{padding-block:0}
.mc[data-h="xs"] .sline>.nv>b,.mc[data-h="xs"] .box>.row>.al>b{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-clamp:2;overflow:hidden;line-height:1.25}
/* The clip leaves room for the halo a name has over a light's fill. */
.mc[data-h="xs"] :is(.fill,.lanes)~.sline>.nv>b{padding:8px 8px 0;margin:-8px -8px 0;max-width:calc(100% + 16px)}
.mc .al{flex-wrap:wrap}
@container (max-width:340px){.mc[data-h="xs"] .actnoun{display:none}}
/* One row of a narrow tile holds its name on one line and its button under it (the whole strip is the button). */
@container (max-width:220px){.mc[data-h="xs"] .sline.act{display:grid;gap:0 8px;padding-block:var(--sp-1)}.mc[data-h="xs"] .sline.act>.nv>b{display:block;white-space:nowrap;text-overflow:ellipsis}.mc[data-h="xs"] .sline.act>.actword{min-height:26px}}
/* Where the status is dropped (narrow, or a question waiting for its second tap), the button has the row under the name to itself. */
.mc[data-h="xs"][data-w="narrow"] .strip:not(.old)>.sline.act>.actword{grid-area:2/1/3/4;justify-self:end}
@container (max-width:220px){.mc[data-h="xs"] .sline.act:has(>.armed)>.nv>.vs{display:none}.mc[data-h="xs"] .strip:not(.old)>.sline.act>.actword.armed{grid-area:2/1/3/4;justify-self:end}}
/* One row has no second line for a question: one longer than the button's own word ("Sound both sirens?", not "Unlock?") takes the status's place until it is answered, and wraps inside its button. */
.mc[data-h="xs"] .sline.act:has(>.armed){flex-wrap:nowrap}
@container (min-width:220.02px) and (max-width:420px){.mc[data-h="xs"] .sline.act>.armed.long{flex-shrink:1;max-width:112px;line-height:1.2}.mc[data-h="xs"] .sline.act:has(>.armed.long)>.nv>b{-webkit-line-clamp:1;line-clamp:1}}
@container (min-width:220.02px) and (max-width:320px){.mc[data-h="xs"] .sline.act:has(>.armed.long)>.nv>.vs{display:none}}
/* Three or four columns: the question a second tap answers is the whole card. */
@container (max-width:130px){.mc[data-h="s"] .sline.act:has(>.armed.long)>:not(.armed){display:none}.mc[data-h="s"] .sline.act>.armed.long{flex:1 1 100%;align-self:stretch}.mc[data-h="xs"] .sline.act{padding-inline:6px}.mc[data-h="xs"] .sline.act:has(>.armed)>:not(.armed){visibility:hidden}.mc[data-h="xs"][data-w="narrow"] .strip>.sline.act>.actword.armed{grid-area:1/1/3/4;place-self:stretch;padding:0 4px;white-space:normal;text-align:center;line-height:1.2}.mc[data-h="xs"] .actword.armed>.acttext{flex:0 1 auto;min-width:0}}
/* And at any width where it does not fit under the name or beside it, in the font and the words it has (_measure). */
.mc[data-h="xs"][data-ask] .sline.act{display:flex}.mc[data-h="xs"][data-ask] .sline.act>:not(.armed){display:none}.mc[data-h="xs"][data-ask] .strip>.sline.act>.actword.armed{flex:1 1 100%;max-width:100%;align-self:stretch;line-height:1.2}
@container (max-width:80px){.mc[data-h="xs"] .sline.act>svg{display:none}.mc[data-h="xs"] .sline.act>.nv>b{grid-area:1/1/2/4}}
.mc[data-h="xs"] .box .mid,.mc[data-h="xs"] .box .big{font-size:20px}
.mc[data-h="xs"] .camhead{display:none}
.mc[data-w="narrow"] .sline .nv span,.mc[data-w="narrow"] .box .sm{display:none}
/* A reading that is only the last thing a silent device said keeps the words
   that say so in the smallest cell, and a question is asked in every one. */
.mc[data-w="narrow"] .strip:is(.old,.ask) .nv span{display:block}
.mc[data-h="xs"] .box.old{display:grid;grid-template-columns:minmax(0,1fr) auto;align-content:center;gap:0 12px}
.mc[data-h="xs"] .box.old .ttl{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mc[data-h="xs"] .box.old>.because{display:block;grid-column:1/3;margin:0;min-height:0}
/* A thermostat's setpoints and its modes go onto another line where the card has no width for them (one of a set height: _fitControls). */
.mc .cl-sets{flex-wrap:wrap;justify-content:flex-end}
.mc:is([data-h="auto"],[data-cl]) :is(.cl-in,.cl-in .cl-seg){flex-wrap:wrap}
/* A set height that is short of room: each setpoint is one line, its word beside it, the lines as far apart as their buttons' tap areas are high, and a row of modes may run up to the card's edge. */
.mc[data-cl="tight"] .cl-sets{flex-flow:column;align-items:stretch;gap:max(12px,var(--btn-h) - 26px)}
.mc[data-cl="tight"] .cl-set{flex-direction:row;justify-content:space-between;gap:4px}
.mc[data-cl="tight"] .cl-val{font-size:20px;min-width:34px}
.mc[data-cl="tight"] .cl-lab{letter-spacing:.04em}
.mc[data-cl="tight"] .cl-sq{margin:calc((26px - var(--btn-h)) / 2);padding:calc((var(--btn-h) - 26px) / 2);box-sizing:border-box;background-clip:content-box}
.mc[data-cl="tight"] .cl-sq::before{content:none}
.mc[data-cl] .cl-in{margin-right:-12px}
/* A routine that would shrink under a finger's width has no word left to read, so it counts as not fitting. */
.mc .cl-run .cl-seg button{min-width:var(--btn-h)}
.mc .mcicon{flex-shrink:0;display:inline-flex}
.mc .mcdetail:empty{display:none}
.mc .strip,.mc .box,.mc .camtile{box-shadow:none!important;border-radius:0}
.mc .more{padding:4px 16px 16px}
.mc .hint{display:none}
.mc .moreinfo{display:flex;gap:0 16px;flex-wrap:wrap;margin-top:8px}
.mc .mcerr{padding:16px}
`;

let SHEET = null;
function sheet() {
  if (SHEET !== null) return SHEET;
  try {
    SHEET = new CSSStyleSheet();
    SHEET.replaceSync(STYLES + HA_THEME + LOCAL + FIELD_FLOOR);
  } catch (e) {
    SHEET = false; // an older browser: a <style> per card
  }
  return SHEET;
}

const asList = (v) => (Array.isArray(v) ? v : v == null || v === '' ? [] : [v])
  .map((x) => (typeof x === 'string' ? x : x && typeof x === 'object' ? x.entity : null))
  .filter((x) => typeof x === 'string' && x);

let SEQ = 0;

// A Lovelace config as the card cards.js draws. `room` is the section's
// title Morph used to shorten names ("Kitchen Cans" in the Kitchen is "Cans").
export function toCard(kind, config, id) {
  const c = config || {};
  const card = { id: id || 'mc', type: kind };
  if (c.entity) card.entity = String(c.entity);
  const ents = asList(c.entities);
  if (ents.length) card.entities = ents;
  if (c.name) card.name = String(c.name);
  if (c.text) card.text = String(c.text);
  if (HUES.includes(c.color)) card.color = c.color;
  card.options = { ...(c.options && typeof c.options === 'object' ? c.options : {}) };
  if (c.actions) card.options.actions = [].concat(c.actions).filter(Boolean); // an id, or {entity, short, label, …} (cards.js climateActions)
  if (c.detail && typeof c.detail === 'object') card.options.detail = c.detail;
  if (typeof c.icon === 'string' && c.icon) card.icon = c.icon;
  if (kind === 'scenes') { // every scene it draws, one only a group names too, and the names its rows carry
    const v = sceneView({ entities: c.entities, options: card.options });
    card.entities = v.ids;
    if (v.names.size) card.options.names = Object.fromEntries(v.names);
  }
  return card;
}

// Why a config cannot be drawn, in words, or ''.
export function problem(kind, config) {
  if (!TYPES[kind]) return `Morph has no card kind "${kind}".`;
  const k = kindInfo(kind);
  const c = config || {};
  if (k.note) return c.text ? '' : 'A note needs its text.';
  if (k.multi) return (toCard(kind, c).entities || []).length ? '' : 'Choose at least one entity.';
  if (k.house) return '';
  return c.entity ? '' : 'Choose an entity.';
}

const LABELS = { entity: 'Entity', entities: 'Entities', name: 'Name', icon: 'Icon', room: 'Room', color: 'Colour', text: 'Text', actions: 'Buttons (scripts, scenes or buttons, up to four)',
  interactions: 'Interactions', tap_action: 'Tap', hold_action: 'Hold', double_tap_action: 'Double tap', detail: 'Card shown when it is opened',
  options: 'Names and layout', variant: 'Drawn as', names: 'Names', groups: 'Groups' };
const HELPERS = { room: 'The room it sits in: a name that starts with it is shortened ("Kitchen Cans" reads "Cans").', color: 'Leave empty to colour it by what it is.',
  icon: 'Leave empty for Morph\u2019s own moving icon.',
  variant: 'Leave empty for one row of buttons.',
  names: 'A scene\u2019s own name on this card, one a line: scene.kitchen_dim: Dim',
  groups: 'A heading and the scenes under it. A scene in no group comes first.',
  tap_action: 'Leave empty for Morph\u2019s own: tap does the main thing (toggle, run, open).',
  hold_action: 'Leave empty for Morph\u2019s own: hold opens the card in place with its options and history.',
  detail: 'Any Lovelace card (its YAML), shown under the card while it is open: a graph, a history, another card.' };

// The interactions every card has, in HA's own words and selectors (the
// tile card's `ui_action`), folded under one heading like HA's own editors.
const INTERACTIONS = {
  name: 'interactions', type: 'expandable', flatten: true, title: 'Interactions', icon: 'mdi:gesture-tap',
  schema: [
    { name: 'tap_action', selector: { ui_action: {} } },
    { name: 'hold_action', selector: { ui_action: {} } },
    { name: 'double_tap_action', selector: { ui_action: {} } },
  ],
};

// How a scenes card names, draws and groups its scenes (scenes.js reads the
// same `options` on Morph's page). A Home Assistant that does not know an
// object field's `fields` shows the same rows as YAML.
const SCENE_OPTIONS = {
  name: 'options', type: 'expandable', icon: 'mdi:palette-outline', schema: [
    { name: 'variant', selector: { select: { mode: 'dropdown', options: [{ value: 'chips', label: 'Chips' }, { value: 'rows', label: 'Rows' }] } } },
    { name: 'names', selector: { object: {} } },
    { name: 'groups', selector: { object: { multiple: true, label_field: 'label', fields: {
      label: { label: 'Heading', required: true, selector: { text: {} } },
      entities: { label: 'Scenes', required: true, selector: { entity: { multiple: true, filter: [{ domain: ['scene'] }] } } },
    } } } },
  ],
};

// Faces with no icon to swap, and with no one colour to set: a field that
// changes nothing reads as a broken editor.
const NO_ICON = ['camera', 'person', 'readings', 'scenes'];
const NO_COLOR = ['readings', 'scenes'];

// HA's visual editor draws this (ha-form): the same editor every good card
// has, and EVERY key a Morph card reads is in it, so nothing is YAML-only.
export function configForm(kind) {
  const k = kindInfo(kind);
  const filter = k.domains ? { filter: [{ domain: k.domains }] } : {};
  const schema = [];
  if (k.note) {
    schema.push({ name: 'text', required: true, selector: { text: { multiline: true } } });
  } else if (k.multi) {
    schema.push({ name: 'entities', required: true, selector: { entity: { multiple: true, ...filter } } });
    schema.push({ name: 'name', selector: { text: {} } });
  } else {
    schema.push({ name: 'entity', required: !k.house, selector: { entity: { ...filter } } });
    schema.push({ name: 'name', selector: { text: {} } });
  }
  if (!k.note && !NO_ICON.includes(kind)) schema.push({ name: 'icon', selector: { icon: {} }, context: { icon_entity: 'entity' } });
  if (k.actions) schema.push({ name: 'actions', selector: { entity: { multiple: true, filter: [{ domain: ['script', 'scene', 'button', 'input_button'] }] } } });
  if (!k.note) {
    schema.push({ type: 'grid', name: '', schema: [
      { name: 'room', selector: { text: {} } },
      ...(NO_COLOR.includes(kind) ? [] : [{ name: 'color', selector: { select: { mode: 'dropdown', options: HUES.map((h) => ({ value: h, label: h[0].toUpperCase() + h.slice(1) })) } } }]),
    ] });
  }
  if (kind === 'scenes') schema.push(SCENE_OPTIONS);
  if (!k.note) {
    schema.push(INTERACTIONS);
    schema.push({ name: 'detail', selector: { object: {} } });
  }
  return {
    schema,
    computeLabel: (s) => LABELS[s.name] || s.title || s.name,
    computeHelper: (s) => HELPERS[s.name],
  };
}

// What the picker shows before anyone chooses: the first fitting entity.
export function stubConfig(kind, hass) {
  const k = kindInfo(kind);
  const type = 'custom:' + tagOf(kind);
  if (k.note) return { type, text: 'A note for the house.' };
  const states = (hass && hass.states) || {};
  const ids = Object.keys(states).sort();
  const fits = (e) => !k.domains || k.domains.includes(e.split('.')[0]);
  let pick = ids.filter(fits);
  if (k.group) pick = pick.filter((e) => Array.isArray(states[e].attributes && states[e].attributes.entity_id));
  if (kind === 'meter') pick = pick.filter((e) => ['energy', 'water', 'gas'].includes(states[e].attributes.device_class));
  if (kind === 'readings') pick = pick.filter((e) => ['temperature', 'humidity'].includes(states[e].attributes.device_class));
  if (kind === 'list') pick = pick.filter((e) => ['door', 'window', 'garage_door', 'opening', 'motion', 'moisture'].includes(states[e].attributes.device_class));
  if (k.multi) return { type, entities: pick.slice(0, 4) };
  return { type, entity: pick[0] || '' };
}

// Masonry's measure: 50px a unit (HA's CARD_SIZE_HEIGHT).
const SIZE = (s, T) => (typeof s.rows === 'number' ? Math.max(1, Math.round((s.rows * 64 - 8) / 50)) : (T.item.full || T.item.span >= 2 ? 3 : 1));

// The entities whose state a card draws, so a new `hass` redraws only the
// cards it concerns.
export function watched(card, hass) {
  const out = new Set();
  if (card.entity) out.add(card.entity);
  (card.entities || []).forEach((e) => out.add(e));
  const o = card.options || {};
  [o.power, o.sub].concat(o.actions || [], o.details || []).forEach((e) => out.add(typeof e === 'string' ? e : e && e.entity));
  // What a group or a scene stands for (its `entity_id` attribute): a scene
  // is lit only while its lights are in it (scenes.js `currentScene`). And
  // what a tile that says a whole device's status reads (`deviceStatus`).
  [...out].forEach((e) => { const members = hass && hass.states[e] && hass.states[e].attributes && hass.states[e].attributes.entity_id; if (Array.isArray(members)) members.forEach((x) => out.add(x)); if (hass) statusKin(hass, e).forEach((x) => out.add(x)); });
  out.delete(undefined);
  return out;
}

// Which devices have gone quiet (`setQuiet`), read once for every Morph card
// on the page. brAIn's files move every minute and this answer a few times a
// day, so what moves is read again ten minutes apart at the most.
const QUIET_EVERY_MS = 600000;
let quietAt = 0;
function followQuiet(hass) {
  if (quietAt || !hass.connection || !hass.callWS) return;
  quietAt = Date.now();
  const load = async () => {
    quietAt = Date.now();
    try {
      const got = await loadMorph(hass, ['brain']); const b = got.brain || {};
      setStarted(got); setMachines(b.feed);
      setQuiet(feedHealth(b.feed, Date.now(), (b.feed_mtime || 0) * 1000).usable ? b.feed : null);
      window.dispatchEvent(new Event('morph-data'));
      return true;
    } catch (e) { return false; } // the cards draw what Home Assistant says
  };
  followMorph(hass.connection, load, (ev) => { if ((ev.parts || []).includes('brain') && Date.now() - quietAt > QUIET_EVERY_MS) load(); });
}

export class MorphCard extends HTMLElement {
  static get kind() { return 'entity'; }

  constructor() {
    super();
    this.attachShadow({ mode: 'open' });
    this._id = 'mc' + (SEQ += 1);
    this._open = false;
    this._preview = null;
    this._member = null;
    this._H = {};
    this._confirm = null;
    this._g = null;
    this._m = null;
    this._level = null;
    this._c = null;
    this._spectrum = {};
    this._onData = () => this._draw();
    this._raf = 0;
    this._layout = '';
    this._detail = null;
    this._grown = null;
    const sh = sheet();
    if (sh) this.shadowRoot.adoptedStyleSheets = [sh];
    else this.shadowRoot.innerHTML = `<style>${STYLES + HA_THEME + LOCAL + FIELD_FLOOR}</style>`;
    // ha-card is made once and only what is inside it is redrawn: the
    // in-place redraw (morph-dom) never descends into a custom element.
    const card = document.createElement('ha-card');
    this._root = document.createElement('div');
    card.appendChild(this._root);
    this.shadowRoot.appendChild(card);
    this._haCard = card;
    // What the cell gives the card, measured: the face drops lines to fit.
    if (typeof ResizeObserver === 'function') {
      this._ro = new ResizeObserver(() => this._measure());
      this._ro.observe(card);
    }
    const on = (n, f, o) => this.shadowRoot.addEventListener(n, f.bind(this), o);
    on('pointerdown', this._down); on('pointermove', this._move); on('pointerup', this._up); on('pointercancel', this._cancel);
    on('click', this._click); on('change', this._change); on('keydown', this._key);
    on('contextmenu', (e) => { if (this._g || this._m) e.preventDefault(); });
  }

  get kind() { return this.constructor.kind; }

  // HA says "grid" for a card in a sections view: the face fills the cell.
  set layout(v) { this._layout = v || ''; this.toggleAttribute('grid', this._layout === 'grid'); }

  get layout() { return this._layout; }

  _measure() {
    const r = this._haCard.getBoundingClientRect();
    const box = this._root.firstElementChild;
    if (!box || !r.height) return;
    // Only a cell of a set height drops lines: an automatic one is as high as
    // the card, so there is nothing to fit.
    const rows = (this._config && this._config.grid_options || {}).rows || this.getGridOptions().rows;
    const fixed = this._layout === 'grid' && !this._open && rows !== 'auto';
    const h = !fixed ? 'auto' : r.height < 80 ? 'xs' : r.height < 136 ? 's' : '';
    const w = r.width && r.width < 180 ? 'narrow' : '';
    if ((box.dataset.h || '') !== h) { if (h) box.dataset.h = h; else delete box.dataset.h; }
    if ((box.dataset.w || '') !== w) { if (w) box.dataset.w = w; else delete box.dataset.w; }
    delete box.dataset.ask;
    const asked = h === 'xs' && box.querySelector('.actword.armed');
    if (asked && asked.getBoundingClientRect().bottom > r.bottom) box.dataset.ask = 'whole';
    this._fitControls(box, r, fixed);
  }

  // A thermostat's controls at a height somebody set. A setpoint or a button
  // that does not fit whole waits for the opened card, the last first, so none
  // is cut in half at the card's edge. Short of room, more lines and then a
  // setpoint on one line are tried, and the one that keeps the most stays.
  _fitControls(box, r, fixed) {
    const row = box.querySelector('.cl-in');
    if (!row) return;
    const parts = [...box.querySelectorAll('.cl-set'), ...row.querySelectorAll('button')];
    const groups = [...row.children, row.parentElement];
    const past = (n) => { const q = n.getBoundingClientRect(); return !q.height || q.right > r.right || q.bottom > r.bottom; };
    const lay = (v) => {
      if (v) box.dataset.cl = v; else delete box.dataset.cl;
      [...parts, ...groups].forEach((n) => { n.style.display = ''; });
    };
    // What stays under one layout, a 1 or a 0 a part: the first parts count most.
    const kept = (v) => {
      lay(v);
      for (let i = parts.length - 1; i >= 0; i -= 1) if (past(parts[i])) parts[i].style.display = 'none';
      return parts.map((n) => (n.style.display ? 0 : 1)).join('');
    };
    if (!fixed) { lay(''); return; }
    const plain = kept('');
    if (plain.includes('0')) {
      const best = ['wrap', 'tight'].reduce((a, v) => { const k = kept(v); return k > a[0] ? [k, v] : a; }, [plain, '']);
      kept(best[1]);
    }
    groups.forEach((g) => { if (!parts.some((n) => g.contains(n) && !n.style.display)) g.style.display = 'none'; });
  }

  setConfig(config) {
    if (!config || typeof config !== 'object') throw new Error('Invalid configuration');
    this._config = { ...config };
    this._card = toCard(this.kind, this._config, this._id);
    if (this._detail && JSON.stringify(this._detail.cfg) !== JSON.stringify(this._card.options.detail || null)) this._detail = null;
    this._fold();
    this._draw();
  }

  // A list marked `options.header` is one Morph's page keeps for its room's
  // title line and draws no card for; here there is none either, except while
  // the dashboard is being edited. HA leaves a `hidden` card out of the grid.
  _fold() {
    const o = (this._card && this._card.options) || {};
    const hide = this.kind === 'list' && !!o.header && !this._editing;
    if (this.hidden === hide) return;
    this.hidden = hide;
    this._fire('card-visibility-changed', { value: !hide });
  }

  // HA says so of every card while its dashboard, or the card, is edited.
  set preview(v) { this._editing = !!v; this._fold(); }

  get preview() { return !!this._editing; }

  set hass(h) {
    const prev = this._hass;
    this._hass = h;
    setClock(h);
    followQuiet(h);
    if (this._detail && this._detail.el) this._detail.el.hass = h;
    if (!this._card) return;
    if (!prev || prev.themes !== h.themes || [...watched(this._card, h)].some((e) => prev.states[e] !== h.states[e])) {
      if (this._preview != null && this._previewAt && Date.now() - this._previewAt > 400) this._preview = null;
      this._draw();
    }
  }

  get hass() { return this._hass; }

  connectedCallback() {
    if (!this._unlisten) this._unlisten = history.listen(() => this._draw());
    window.addEventListener('morph-data', this._onData); // a forecast, or what Morph's integration knows
    // What a face says that moves with the clock: a camera's picture, and
    // "12 min ago" on a device that has not changed since.
    if (!this._tick) this._tick = setInterval(() => { if (!document.hidden) this._draw(); }, this.kind === 'camera' ? 10000 : 60000);
    this._draw();
    // What fits was measured in the font the page had by now; the dashboard's own may still be on its way.
    if (document.fonts) document.fonts.ready.then(() => this._measure());
  }

  disconnectedCallback() {
    if (this._unlisten) { this._unlisten(); this._unlisten = null; }
    window.removeEventListener('morph-data', this._onData);
    clearInterval(this._tick); this._tick = 0;
    if (this._open) this._shrink();
  }

  getCardSize() { return SIZE(this.getGridOptions(), TYPES[this.kind] || TYPES.entity) + (this._open ? 4 : 0); }

  // Sections view: the kind's size (SIZES), which the person changes with
  // HA's own handles; the face fills whatever it is given.
  getGridOptions() {
    // A thermostat's routine buttons ride on its control row, so they need
    // no row of their own.
    return sizeOf(this.kind, TYPES[this.kind] || TYPES.entity);
  }

  static getConfigForm() { return configForm(this.kind); }

  static getStubConfig(hass) { return stubConfig(this.kind, hass); }

  ctx() {
    const T = TYPES[this.kind] || TYPES.entity;
    const hass = this._hass;
    const card = this._card;
    const st = card.entity ? hass.states[card.entity] || null : null;
    const name = card.name || (card.entity ? friendly(hass, card.entity) : kindInfo(this.kind).name || '');
    const ctx = { hass, card, st, sec: { title: this._config.room || '' }, name, open: this._open, member: this._member,
      H: this._H, preview: this._preview, memberPreview: this._level, asks: (e) => this._asking(e), spectrum: this._spectrum,
      confirm: this._asking(''), night: false };
    ctx.accent = card.color ? hue(card.color) : T.accent(ctx);
    ctx.hint = '';
    return { T, ctx };
  }

  _draw() {
    if (this._raf) return;
    const run = () => { this._raf = 0; this._render(); };
    this._raf = typeof requestAnimationFrame === 'function' ? requestAnimationFrame(run) : (run(), 0);
  }

  _render() {
    if (!this._hass || !this._card) return;
    const why = problem(this.kind, this._config);
    let html;
    if (why) {
      html = `<div class="morph mc t-ha"><p class="sm mcerr">${esc(why)}</p></div>`;
    } else {
      let face = '', more = '';
      let aria = '';
      try {
        const { T, ctx } = this.ctx();
        face = withIcon(T.face(ctx), this._card.icon);
        if (this._open && !T.noOpen) more = `<div class="more rise">${T.more(ctx)}${this._card.options.detail ? '<div class="mcdetail" data-morph-keep></div>' : ''}${this._moreInfo(ctx)}</div>`;
        const slide = T.slide ? T.slide(ctx) : null;
        const tap = T.tap ? T.tap(ctx) : null;
        // A pressable word beside the state (Unlock, Open door, Dock) makes the tile a button named by it.
        const act = !slide && T.act ? T.act(ctx) : '';
        const role = slide ? 'slider' : tap && !tap.confirm && !act ? 'switch' : 'button';
        aria = ` tabindex="0" role="${role}" aria-label="${esc(act ? `${ctx.name}. ${act}` : ctx.name)}"${role === 'slider' ? ` aria-valuemin="0" aria-valuemax="100" aria-valuenow="${esc(slide.get())}"` : ''}${role === 'button' ? ` aria-expanded="${this._open}"` : ''}`;
      } catch (e) {
        face = `<div class="box"><span class="sm">This card could not be drawn: ${esc((e && e.message) || e)}</span></div>`;
      }
      html = `<div class="morph mc t-ha${this._open ? ' open' : ''}"><div class="mtile"${aria}><div class="tc"><div class="face" data-face>${face}</div>${more}</div></div></div>`;
    }
    if (!this._root.firstElementChild) this._root.innerHTML = html;
    else morph(this._root, html, this.shadowRoot);
    this._mountDetail();
    this._measure();
  }

  // `detail`: a Lovelace card under the opened card, made once and kept.
  async _mountDetail() {
    const slot = this._root.querySelector('.mcdetail');
    const cfg = this._card && this._card.options.detail;
    if (!slot || !cfg) return;
    if (this._detail && this._detail.el) { if (this._detail.el.parentNode !== slot) slot.replaceChildren(this._detail.el); quietLine(slot, this._detail.el, this._hass); return; }
    if (this._detail) return; // on its way
    this._detail = { cfg, el: null };
    const mine = this._detail;
    try {
      const helpers = typeof window.loadCardHelpers === 'function' ? await window.loadCardHelpers() : null;
      if (!helpers || this._detail !== mine) return;
      const el = helpers.createCardElement(cfg);
      if (this._hass) el.hass = this._hass;
      mine.el = el;
      const now = this._root.querySelector('.mcdetail');
      if (now) { now.appendChild(el); quietLine(now, el, this._hass); }
    } catch (e) {
      mine.el = document.createElement('p');
      mine.el.className = 'sm';
      mine.el.textContent = `The card under this one could not be drawn: ${(e && e.message) || e}`;
    }
  }

  // HA's own dialog for what an opened card shows.
  _moreInfo(ctx) {
    const ids = ctx.card.entities || [];
    const eid = ctx.member || ctx.card.entity || (ids.length === 1 ? ids[0] : '');
    if (!eid || !this._hass.states[eid]) return '';
    return `<div class="moreinfo"><button type="button" class="wd" data-ctl="1" data-act="more-info" data-v="${esc(eid)}">Details</button></div>`;
  }

  _fire(type, detail) {
    this.dispatchEvent(new CustomEvent(type, { detail, bubbles: true, composed: true }));
  }

  _haptic(kind) { this._fire('haptic', kind); }

  _call(c) {
    if (!c || !this._hass) return;
    const p = this._hass.callService(c.domain, c.service, c.data || {});
    if (p && p.catch) p.catch((err) => this._fire('hass-notification', { message: `${c.domain}.${c.service}: ${(err && err.message) || err}` }));
  }

  toggleOpen(force) {
    const T = TYPES[this.kind] || TYPES.entity;
    if (T.noOpen) return;
    this._open = force == null ? !this._open : !!force;
    if (!this._open) { this._H = {}; this._member = null; this._spectrum = {}; }
    this._render();
    if (this._open) this._grow(); else this._shrink();
    this._fire('iron-resize');
  }

  // The grid cell this card sits in at a fixed height: HA's own `.card`
  // wrapper with `fit-rows`, the parent of hui-card. Null anywhere else.
  _cell() {
    let n = this.parentElement || null;
    for (let i = 0; i < 3 && n; i++, n = n.parentElement || (n.getRootNode && n.getRootNode().host) || null) {
      if (n.classList && n.classList.contains('fit-rows')) return n;
    }
    return null;
  }

  // The section-grid cell this card sits in, fixed height or not (rows:
  // auto cells have no `fit-rows`): the first ancestor whose parent is a grid.
  _slot() {
    let n = this.parentElement || null;
    for (let i = 0; i < 6 && n; i++) {
      const p = n.parentElement;
      if (p && getComputedStyle(p).display === 'grid') return n;
      n = p || (n.getRootNode && n.getRootNode().host) || null;
    }
    return null;
  }

  // An opened card takes the whole section; the row it left is packed densely
  // so the card beside it fills the gap instead of leaving a hole.
  _wide(on) {
    if (on) {
      const c = this._slot();
      if (!c) return;
      this._wideCell = c;
      c.style.setProperty('grid-column', '1 / -1');
      c.parentElement.style.setProperty('grid-auto-flow', 'row dense');
    } else if (this._wideCell) {
      const c = this._wideCell; this._wideCell = null;
      c.style.removeProperty('grid-column');
      if (c.parentElement) c.parentElement.style.removeProperty('grid-auto-flow');
    }
  }

  // Open at a fixed height: the cell grows to the opened card for as long
  // as it is open (rows of 64px, HA's own), and every card after it makes
  // room the way a sections view always does. Without a cell to grow (an
  // older or newer HA), the opened part scrolls inside the card.
  _grow() {
    const cell = this._cell();
    if (!cell) { this.setAttribute('opened', ''); this._wide(true); return; }
    const fit = () => {
      if (!this._open) return;
      // The card's own height while open (`:host([opened])` lets it be its
      // content's, not the cell's), so growing never feeds itself.
      const want = Math.max(1, Math.ceil((this._root.getBoundingClientRect().height + 8) / 64));
      cell.style.setProperty('height', 'auto');
      cell.style.setProperty('min-height', `${want * 64 - 8}px`);
      cell.style.setProperty('grid-row', `span ${want}`);
      // An opened card needs two columns' room (house change): a half-width
      // tile takes the whole section while open, so its detail is not squeezed.
      this._wide(true);
    };
    this._grown = { cell, fit };
    this.setAttribute('opened', '');
    fit();
    if (typeof ResizeObserver === 'function') {
      this._grown.ro = new ResizeObserver(fit);
      this._grown.ro.observe(this._root);
    }
  }

  _shrink() {
    const g = this._grown;
    this.removeAttribute('opened');
    this._wide(false);
    if (!g) return;
    if (g.ro) g.ro.disconnect();
    ['height', 'min-height', 'grid-row', 'grid-column'].forEach((p) => g.cell.style.removeProperty(p));
    this._grown = null;
  }

  // HA's own actions, when the card has them: the event every HA card fires
  // and HA's page carries out (navigate, more-info, toggle, perform-action…).
  _action(kind) {
    const key = `${kind}_action`;
    const a = this._config && this._config[key];
    if (!a || typeof a !== 'object' || !a.action) return false;
    if (a.action === 'none') return true;
    this._fire('hass-action', { config: { entity: this._card.entity, ...this._config }, action: kind });
    return true;
  }

  tap() {
    if (this._action('tap')) return;
    const { T, ctx } = this.ctx();
    // An opened group's rows are its lights; what is left of the face folds it.
    const t = T.tap && !this._rows() ? T.tap(ctx) : null;
    if (!t) { this.toggleOpen(); return; }
    this._do(t, '');
  }

  // What a tap does, once it has asked where it asks first ("Open?"): for
  // the card ('') or for one row of an opened group (its entity).
  _do(t, of) {
    if (!t || t.noop) return; // "turn all media off" when nothing is on
    if (t.confirm) {
      if (this._asking(of)) { this._confirm = null; this._call(t); this._haptic('success'); this._render(); return; }
      this._confirm = { of, text: t.confirm, until: Date.now() + 4000 };
      this._haptic('warning');
      this._render();
      setTimeout(() => this._render(), 4100);
      return;
    }
    this._haptic('light');
    this._call(t);
  }

  _asking(of) { const c = this._confirm; return c && c.of === of && c.until > Date.now() ? c.text : ''; }

  _rows() { return this._open && !!this._root.querySelector('[data-member]:not([data-act])'); }

  // One row of an opened group, as on Morph's own page: a tap is that light's
  // own, a slide sets its level, a hold shows its options under the group.
  _rowDown(el, e) {
    const m = { id: el.dataset.member, x: e.clientX, y: e.clientY, pid: e.pointerId, el, r: el.getBoundingClientRect(), slides: memberSlides(this._hass, el.dataset.member), sliding: false, held: false };
    m.timer = setTimeout(() => {
      m.held = true;
      this._haptic('medium');
      this._member = this._member === m.id ? null : m.id; this._H = { depth: 0 };
      this._render();
    }, 500);
    this._m = m;
  }

  _rowMove(e) {
    const m = this._m; const dx = e.clientX - m.x, dy = e.clientY - m.y;
    if (e.pointerId !== m.pid || m.held) return;
    if (!m.sliding) {
      if (m.slides && Math.abs(dx) > 6 && Math.abs(dx) > Math.abs(dy)) {
        m.sliding = true; clearTimeout(m.timer);
        try { m.el.setPointerCapture(m.pid); } catch (err) { /* capture is a nicety */ }
      } else if (Math.hypot(dx, dy) > 10) { clearTimeout(m.timer); this._m = null; return; }
    }
    if (m.sliding) {
      e.preventDefault();
      this._level = { id: m.id, v: Math.round(clamp((e.clientX - m.r.left) / m.r.width * 100, 0, 100)) };
      this._render();
    }
  }

  _rowUp(e) {
    const m = this._m;
    if (e.pointerId !== m.pid) return;
    clearTimeout(m.timer);
    this._m = null;
    if (m.held) return;
    if (!m.sliding) { this._do(memberCall(this._hass, m.id, null, this._asking(m.id)), m.id); return; }
    const level = this._level;
    this._call(memberCall(this._hass, m.id, level.v)); this._haptic('selection');
    // The level it was slid to stays drawn until the light has answered.
    setTimeout(() => { if (this._level === level) { this._level = null; this._render(); } }, 1600);
  }

  // The colour track (cards.js lightMore), as on Morph's own page: a tap
  // lands on the nearest point, a slide is drawn as it goes and sent when it
  // is let go, and the rainbow dot opens the whole spectrum in its place.
  _hueDown(row, e) { this._c = { row, ent: row.dataset.entity, x: e.clientX, y: e.clientY, pid: e.pointerId, on: false, at: null, data: null }; }

  _hueMove(e) {
    const c = this._c; const dx = e.clientX - c.x, dy = e.clientY - c.y;
    if (e.pointerId !== c.pid) return;
    if (!c.on) {
      if (Math.abs(dy) > 10 && Math.abs(dy) > Math.abs(dx)) { this._c = null; return; }
      if (Math.abs(dx) <= 5) return;
      c.on = true;
      try { c.row.setPointerCapture(c.pid); } catch (err) { /* capture is a nicety */ }
      c.row.classList.add('drag');
    }
    e.preventDefault();
    this._hueAt(e.clientX, false);
  }

  _hueAt(x, snap) {
    const c = this._c; const r = c.row.getBoundingClientRect();
    let pts; try { pts = JSON.parse(c.row.dataset.pts); } catch (err) { return; }
    const n = pts.length; if (!n) return;
    const k = clamp((x - r.left) / (r.width || 1), 0, 1) * n - 0.5;
    let i = clamp(Math.round(k), 0, n - 1);
    if (pts[i][0] === 'r') {
      c.data = null; c.at = x;
      this._spectrum[c.ent] = true;
      // A redraw leaves a dragged or just-set row as it is; this one is for it.
      c.row.classList.remove('drag'); c.row.removeAttribute('data-pin');
      this._render();
      if (c.on) c.row.classList.add('drag');
      this._haptic('medium');
      return;
    }
    // Just opened under the finger: nothing is picked until it moves on.
    if (c.at != null && Math.abs(x - c.at) < 8) return;
    c.at = null;
    let color;
    if (!snap && pts[i][0] === 'h') {
      i = clamp(k, pts.findIndex((p) => p[0] === 'h'), n - 1); // between two colours
      const a = pts[Math.floor(i)][1], b = pts[Math.ceil(i)][1];
      const h = Math.round(a + (b - a) * (i % 1));
      c.data = { hs_color: [h, 90] }; color = hueColor(h);
    } else {
      const p = pts[i];
      c.data = p[0] === 'k' ? { color_temp_kelvin: p[1] } : { hs_color: [p[1], 90] };
      color = p[0] === 'k' ? p[2] : hueColor(p[1]);
    }
    const thr = c.row.querySelector('.thr'); const th = c.row.querySelector('.th');
    if (thr) thr.style.setProperty('--f', ((i + 0.5) / n).toFixed(4));
    if (th) { th.classList.remove('none'); th.style.backgroundColor = color; }
  }

  _hueUp(e) {
    const c = this._c;
    if (e.pointerId !== c.pid) return;
    if (!c.on) this._hueAt(c.x, true);
    this._c = null;
    c.row.classList.remove('drag');
    if (!c.data) return;
    // Drawn where it was let go until the light has answered.
    c.row.setAttribute('data-pin', String(Date.now() + 2500));
    setTimeout(() => this._render(), 2600);
    this._call({ domain: 'light', service: 'turn_on', data: { entity_id: c.ent, ...c.data } });
    this._haptic('selection');
  }

  _inControl(e) {
    const p = e.composedPath ? e.composedPath() : [];
    return p.some((n) => n && n.dataset && (n.dataset.ctl || n.dataset.act)) || p.some((n) => n && n.classList && n.classList.contains('more'));
  }

  _down(e) {
    const hues = e.button > 0 ? null : e.target.closest && e.target.closest('[data-huerow]');
    if (hues) { this._hueDown(hues, e); return; }
    if (e.button > 0 || this._inControl(e)) return;
    const row = e.target.closest && e.target.closest('[data-member]');
    if (row) { this._rowDown(row, e); return; }
    const face = this.shadowRoot.querySelector('[data-face]');
    if (!face) return;
    const { T, ctx } = this.ctx();
    const slide = T.slide && !this._rows() ? T.slide(ctx) : null;
    this._g = { x: e.clientX, y: e.clientY, id: e.pointerId, w: face.getBoundingClientRect().width || 200, slide, from: slide ? slide.get() : 0, moved: false, sliding: false, held: false };
    this._g.timer = setTimeout(() => {
      if (!this._g || this._g.moved) return;
      this._g.held = true;
      this._haptic('medium');
      if (!this._action('hold')) this.toggleOpen();
    }, 500);
  }

  _move(e) {
    if (this._c) { this._hueMove(e); return; }
    if (this._m) { this._rowMove(e); return; }
    const g = this._g;
    if (!g || e.pointerId !== g.id) return;
    const dx = e.clientX - g.x, dy = e.clientY - g.y;
    if (!g.sliding && !g.moved && (Math.abs(dx) > 8 || Math.abs(dy) > 8)) {
      g.moved = true;
      clearTimeout(g.timer);
      if (g.slide && Math.abs(dx) > Math.abs(dy)) {
        g.sliding = true;
        try { e.target.setPointerCapture && e.target.setPointerCapture(e.pointerId); } catch (err) { /* capture is a nicety */ }
      } else { this._g = null; return; }
    }
    if (g.sliding) {
      e.preventDefault();
      this._preview = Math.round(clamp(g.from + dx / g.w * 100, 0, 100));
      this._previewAt = Date.now();
      this._render();
    }
  }

  _up(e) {
    if (this._c) { this._hueUp(e); return; }
    if (this._m) { this._rowUp(e); return; }
    const g = this._g;
    if (!g || e.pointerId !== g.id) return;
    clearTimeout(g.timer);
    this._g = null;
    if (g.sliding) {
      if (g.slide && this._preview != null) { this._call(g.slide.call(this._preview)); this._haptic('selection'); }
      this._previewAt = Date.now();
      setTimeout(() => { if (this._previewAt && Date.now() - this._previewAt >= 1500) { this._preview = null; this._render(); } }, 1600);
      return;
    }
    if (!g.moved && !g.held) {
      const dbl = this._config && this._config.double_tap_action;
      if (!dbl || !dbl.action) { this.tap(); return; }
      if (this._dbl) { clearTimeout(this._dbl); this._dbl = 0; this._action('double_tap'); return; }
      this._dbl = setTimeout(() => { this._dbl = 0; this.tap(); }, 250);
    }
  }

  _cancel() {
    if (this._g) clearTimeout(this._g.timer);
    if (this._m) clearTimeout(this._m.timer);
    if (this._c) this._c.row.classList.remove('drag');
    const drawn = this._c || this._level;
    this._c = this._g = this._m = this._level = null;
    if (drawn) this._render(); // the level it had been slid to, not set
  }

  _key(e) {
    if (e.target.closest && e.target.closest('[data-act],input,textarea,select')) return;
    const { T, ctx } = this.ctx();
    const slide = T.slide ? T.slide(ctx) : null;
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (!e.target.closest('[data-huerow]')) this.tap(); return; }
    if (e.key === 'Escape' && this._open) { this.toggleOpen(false); return; }
    if (slide && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) {
      e.preventDefault();
      this._call(slide.call(clamp(slide.get() + (e.key === 'ArrowRight' ? 10 : -10), 0, 100)));
    }
  }

  _change(e) {
    const el = e.target;
    if (el.dataset && el.dataset.act === 'range') {
      const scale = parseFloat(el.dataset.scale || '1');
      this._call({ domain: el.dataset.domain, service: el.dataset.service, data: { entity_id: el.dataset.entity, [el.dataset.key]: Number(el.value) * scale } });
    }
  }

  _click(e) {
    const el = e.target.closest && e.target.closest('[data-act]');
    if (!el) return;
    const act = el.dataset.act; const v = el.dataset.v;
    if (act === 'field') {
      const r = el.getBoundingClientRect();
      const h = Math.round(clamp((e.clientX - r.left) / r.width, 0, 1) * 360);
      const s = Math.round(clamp((e.clientY - r.top) / r.height, 0, 1) * 100);
      this._call({ domain: 'light', service: 'turn_on', data: { entity_id: el.dataset.entity, hs_color: [h, Math.max(8, s)] } });
      return;
    }
    if (el.tagName === 'INPUT' || el.tagName === 'SELECT' || el.tagName === 'TEXTAREA') return;
    e.preventDefault();
    e.stopPropagation();
    switch (act) {
      case 'svc': {
        if (el.dataset.confirm) {
          const k = 'svc:' + el.dataset.service + el.dataset.data;
          if (!(this._confirm && this._confirm.key === k && this._confirm.until > Date.now())) {
            this._confirm = { key: k, until: Date.now() + 4000 }; el.textContent = el.dataset.confirm; return;
          }
          this._confirm = null;
        }
        let data = {};
        try { data = JSON.parse(el.dataset.data || '{}'); } catch (err) { data = {}; }
        this._call({ domain: el.dataset.domain, service: el.dataset.service, data });
        return;
      }
      case 'scene': this._call({ domain: 'scene', service: 'turn_on', data: { entity_id: v } }); return;
      case 'tgt': {
        const st = this._hass.states[this._card.entity]; if (!st) return;
        const unit = String((this._hass.config && this._hass.config.unit_system && this._hass.config.unit_system.temperature) || '');
        const step = st.attributes.target_temp_step || (unit.includes('F') ? 1 : 0.5);
        // A range (heat/cool) thermostat takes both setpoints together, kept
        // two steps apart, as on Morph's own page.
        const a = st.attributes; const k = el.dataset.k || (a.temperature != null ? 't' : 'lo');
        const r1 = (x) => Math.round(x * 10) / 10;
        const lim = (x) => Math.min(a.max_temp != null ? a.max_temp : 99, Math.max(a.min_temp != null ? a.min_temp : 0, x));
        let data;
        if (k === 't' || a.target_temp_low == null || a.target_temp_high == null) {
          const cur = a.temperature != null ? a.temperature : a.target_temp_low;
          data = { entity_id: this._card.entity, temperature: r1(lim(cur + step * Number(v))) };
        } else {
          let lo = a.target_temp_low, hi = a.target_temp_high; const gap = step * 2;
          if (k === 'lo') { lo = lim(lo + step * Number(v)); if (hi - lo < gap) hi = lim(lo + gap); } else { hi = lim(hi + step * Number(v)); if (hi - lo < gap) lo = lim(hi - gap); }
          data = { entity_id: this._card.entity, target_temp_low: r1(lo), target_temp_high: r1(hi) };
        }
        this._call({ domain: 'climate', service: 'set_temperature', data });
        return;
      }
      case 'alarm': {
        const code = this._root.querySelector('[data-alarm-code]');
        this._call({ domain: 'alarm_control_panel', service: el.dataset.service, data: { entity_id: this._card.entity, ...(code && code.value ? { code: code.value } : {}) } });
        if (code) code.value = '';
        return;
      }
      case 'member': this._member = v; this._H = { depth: 0 }; this.toggleOpen(true); return;
      case 'more-info': this._fire('hass-more-info', { entityId: v }); return;
      case 'h-open': this._H = { depth: 1, day: null }; this._render(); return;
      case 'h-range': this._H = { ...this._H, depth: 1, day: null, hour: null, range: v === 'week' ? 'week' : 'day' }; this._render(); return;
      case 'h-day': this._H = { depth: 1, day: Number(v) }; this._render(); return;
      case 'h-hour': this._H = { ...this._H, depth: 2, hour: Number(v) }; this._render(); return;
      case 'h-back': { const d = Number(v); this._H = d === 0 ? { depth: 0 } : { ...this._H, depth: d }; this._render(); return; }
      case 'r-focus': this._H = { focus: this._H.focus === v ? null : v }; this._render(); return;
      default:
    }
  }
}

// A face's own icon (the first one drawn) swapped for HA's when the card
// sets `icon` (an mdi: name): same size and colour, so the face reads the
// same with a person's icon in it.
export function withIcon(html, name) {
  if (!name || typeof name !== 'string') return html;
  return String(html).replace(/<svg aria-hidden="true" width="(\d+)"[^>]*?style="color:([^"]*)"[\s\S]*?<\/svg>/, (_, w, color) => `<span class="mcicon" style="color:${color}"><ha-icon icon="${esc(name)}" style="--mdc-icon-size:${w}px;width:${w}px;height:${w}px"></ha-icon></span>`);
}

// One element per kind, and one entry each in HA's card picker.
export function register(win = globalThis) {
  // Defined only when the name is free: this module runs again on a new
  // version, and HA's page must never meet a throwing define (nor a patched
  // one, which is why util.guardDefine is not used on HA's own registry).
  const define = (tag, El) => { if (!win.customElements.get(tag)) win.customElements.define(tag, El); };
  win.customCards = win.customCards || [];
  const listed = new Set(win.customCards.map((c) => c && c.type));
  // Every kind cards.js draws: Morph's own, and the ones a house's own copy
  // of cards.js adds (that copy is what this page was served), so a house
  // card is a card on HA's dashboards too, not a plain entity strip.
  const kinds = [...Object.keys(KINDS), ...Object.keys(TYPES).filter((k) => !KINDS[k] && k !== 'lovelace' && !(TYPES[k] && TYPES[k].host))];
  kinds.forEach((kind) => {
    if (!TYPES[kind]) return;
    const tag = tagOf(kind);
    const El = class extends MorphCard { static get kind() { return kind; } };
    define(tag, El);
    if (listed.has(tag)) return;
    const k = kindInfo(kind);
    win.customCards.push({
      type: tag,
      name: `Morph · ${k.name}`,
      description: k.description,
      preview: true,
      documentationURL: DOCS,
      getEntitySuggestion: k.note || k.multi ? undefined : (hass, entityId) => {
        if (k.domains && !k.domains.includes(String(entityId).split('.')[0])) return null;
        if (k.group && !Array.isArray(((hass.states[entityId] || {}).attributes || {}).entity_id)) return null;
        return { label: `Morph · ${k.name}`, config: { type: 'custom:' + tag, entity: entityId } };
      },
    });
  });
}

if (typeof window !== 'undefined' && window.customElements) register(window);
