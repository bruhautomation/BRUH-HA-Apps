// The Ideas and Activity panes need a real Home Assistant; these are the
// answers the docs screenshots (`shoot-docs.mjs`) draw them from.
const NOW = Math.floor(Date.now() / 1000);
const ep = (over) => ({
  subject: '', entity_id: '', name: '', started: NOW - 3600, ended: NOW - 3600,
  count: 1, first: 'on', last: 'on', duration_s: 0, open: false, states: [],
  causes: {}, cause: 'unattributed', by_name: '', ...over,
});

export const IDEAS = [
  { id: 1, title: 'Heat pump against everything else',
    icon: '⚡',
    focus: 'Compare sensor.heat_pump_energy against the rest of the grid '
      + 'draw, month over month.',
    why: 'The heat pump is 58% of your winter usage and nothing on the '
      + 'dashboard separates it from the rest.',
    question: 'What share of this month went to heating, and is that '
      + 'moving?',
    status: 'open', added_at: NOW - 3600, run_id: 'sess-a',
    category_id: '', ended_at: 0 },
  { id: 2, title: 'Garage freezer, on its own',
    icon: '🌡',
    focus: 'Track sensor.garage_freezer against its own measured baseline.',
    why: 'It has drifted six degrees over a month while the kitchen one '
      + 'has not moved.',
    question: 'Is the garage freezer still holding its temperature?',
    status: 'open', added_at: NOW - 7200, run_id: 'sess-a',
    category_id: '', ended_at: 0 },
];

export const SECTIONS = [
  // Home Assistant restarting, and an integration moving all its devices
  // at once — one row each, not a page of them.
  { id: 'system', label: 'Home Assistant', reads: 'span', total: 2,
    changes: 48, blurb: 'Home Assistant itself stopping and starting.',
    episodes: [
      ep({ subject: 'system', kind: 'restart', entity_id: '',
           name: 'Home Assistant restarted', first: 'stopped',
           last: 'started', count: 2, started: NOW - 11000,
           ended: NOW - 10910, duration_s: 90 }),
      ep({ subject: 'system', kind: 'mass', entity_id: '',
           name: '23 devices from UniFi', first: 'unavailable', last: 'home',
           count: 46, devices: 23, integration: 'UniFi',
           entities: ['device_tracker.office_ap', 'device_tracker.gateway'],
           started: NOW - 4000, ended: NOW - 3988, duration_s: 12 }),
    ] },
  // The thermostat the logbook lost track of: its old episode closed at
  // the live last_changed, and the live state as a row of its own.
  { id: 'climate', label: 'Heating & cooling', reads: 'span', total: 2,
    changes: 1, blurb: 'What each room was asked to be.',
    episodes: [
      ep({ subject: 'climate', entity_id: 'climate.downstairs',
           name: 'Downstairs', first: 'unavailable', last: 'unavailable',
           count: 0, open: true, from_live: true, near_restart: NOW - 10910,
           started: NOW - 10850, ended: NOW - 10850, duration_s: 10850 }),
      ep({ subject: 'climate', entity_id: 'climate.downstairs',
           name: 'Downstairs', first: 'heat_cool', last: 'heat_cool',
           live: 'unavailable', started: NOW - 60000, ended: NOW - 10850,
           duration_s: 49150 }),
    ] },
  { id: 'people', label: 'People', reads: 'moment', total: 1, changes: 1,
    blurb: 'Who came and went.',
    episodes: [ep({ subject: 'people', entity_id: 'person.ben', name: 'Ben',
                    first: 'home', last: 'home', open: true,
                    started: NOW - 1800, ended: NOW - 1800,
                    duration_s: 1800, cause: 'unattributed' })] },
  { id: 'openings', label: 'Doors, windows & blinds', reads: 'span',
    total: 1, changes: 2, blurb: 'What was opened, and for how long.',
    episodes: [ep({ subject: 'openings', entity_id: 'binary_sensor.back_door',
                    name: 'Back door', first: 'on', last: 'off', count: 2,
                    started: NOW - 9000, ended: NOW - 8940, duration_s: 60,
                    cause: 'unattributed' })] },
  { id: 'media', label: 'Media', reads: 'span', total: 1, changes: 4,
    blurb: 'What played, where, and for how long.',
    episodes: [ep({ subject: 'media', entity_id: 'media_player.lounge',
                    name: 'Lounge TV', first: 'playing', last: 'off',
                    count: 4, started: NOW - 14400, ended: NOW - 3600,
                    duration_s: 10800, cause: 'person', by_name: 'Ben' })] },
  { id: 'motion', label: 'Cameras & motion', reads: 'count', total: 1,
    changes: 9, blurb: 'Counted rather than listed.',
    episodes: [ep({ subject: 'motion', entity_id: 'binary_sensor.hall_motion',
                    name: 'Hall motion', first: 'on', last: 'off', count: 9,
                    started: NOW - 7200, ended: NOW - 6700, duration_s: 500,
                    cause: 'unattributed' })] },
  { id: 'lights', label: 'Lights & switches', reads: 'span', total: 3,
    changes: 3, blurb: 'The bulk of what a house does.',
    episodes: [
      ep({ subject: 'lights', entity_id: 'light.kitchen', name: 'Kitchen',
           first: 'on', last: 'off', count: 2, started: NOW - 360,
           ended: NOW - 300, duration_s: 60, cause: 'automation',
           by_name: 'Evening lights when it gets dark', undid: 'Evening lights' }),
      ep({ subject: 'lights', entity_id: 'switch.kettle', name: 'Kettle',
           first: 'on', last: 'on', open: true, started: NOW - 1800,
           ended: NOW - 1800, duration_s: 1800, cause: 'voice',
           by_name: 'Assist' }),
      ep({ subject: 'lights', entity_id: 'light.hall', name: 'Hall lamp',
           first: 'on', last: 'off', started: NOW - 5400, ended: NOW - 5000,
           duration_s: 400, cause: 'brain', by_name: 'brAIn' }),
    ] },
];
