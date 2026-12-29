// Morph's stylesheet. The tokens and motion classes are the prototype's
// (docs/design/morph-ui.html); the rest is the structure the prototype wrote
// inline, given names so morph-panel.js can render markup rather than
// style strings.

export const FONTS_URL = 'https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,300;12..96,400;12..96,500&family=Manrope:wght@400;500;600;700&display=swap';

// A status line is one line, and what it says is chosen by the width the tile
// has (`statusHtml` in cards.js gives each later part the width it needs as a
// class, `w<px>`): the rules below show a part only when its tile is at least
// that wide, so a narrow tile says the first fact whole and never the first
// half of two.
export const STATUS = { min: 120, max: 600, step: 24, charPx: 7, linePx: 40, actionPx: 84 };
const STATUS_RULES = Array.from({ length: (STATUS.max - STATUS.min) / STATUS.step + 1 }, (_, i) => { const w = STATUS.min + i * STATUS.step; return `@container (min-width:${w}px){.nv .vs i.w${w}{display:inline}}`; }).join('');

// A time axis too narrow for its labels: every other one goes, then all but
// the last (history.js `axisRow` says at which width, in these steps).
const AXIS_RULES = Array.from({ length: 18 }, (_, i) => 60 + i * 20).map((w) => `@container (max-width:${w - 0.02}px){.ovaxis.t${w}>span:nth-last-child(2n),.ovaxis.e${w}>span:not(:last-child){display:none}}`).join('');

// The shared UI tokens (branding/ui/tokens.css, synced by .github/scripts/ui_tokens.py).
// Everything Morph draws lives in a shadow root, where `:root` matches nothing,
// so the block is written as it is in the source and handed to the shadow root
// with `:root` read as `:host` (see CSS below): the variables then resolve on
// the host element and in everything inside it.
const TOKENS = `/* ui-tokens:start (synced from branding/ui/tokens.css; do not edit here) */
:root {
  /* Spacing: a 4px grid and nothing else. 1-2px only for a border or an optical nudge. */
  --sp-1: 4px;  --sp-2: 8px;  --sp-3: 12px;  --sp-4: 16px;
  --sp-5: 20px; --sp-6: 24px; --sp-8: 32px;  --sp-12: 48px;
  /* The page: one gutter, set once on the shell, and three widths. */
  --gutter: 24px;
  --page-read: 760px;
  --page: 1120px;
  --page-wide: 1400px;
  /* Between sections (gap on the parent), between cards, inside a card. */
  --section-gap: 24px;
  --card-gap: 12px;
  --card-pad: 16px;
  /* Type: four sizes and no fifth. */
  --fs-title: 20px;  --lh-title: 28px;  --fw-title: 600;
  --fs-card: 16px;   --lh-card: 24px;   --fw-card: 600;
  --fs-body: 14px;   --lh-body: 20px;   --fw-body: 400;
  --fs-meta: 12px;   --lh-meta: 16px;   --fw-meta: 500;
  --fs-control: 14px;
  /* Radius. */
  --card-radius: 12px;
  --control-radius: 8px;
  --pill-radius: 999px;
  /* Controls: buttons, inputs and selects share one height; one small size. */
  --btn-h: 40px;
  --btn-h-sm: 32px;
}
@media (max-width: 639.98px) {
  :root { --gutter: 16px; --card-pad: 12px; }
}
@media (pointer: coarse) {
  :root { --btn-h: 44px; --fs-control: 16px; }
}
/* ui-tokens:end */`;

// Coming up on a phone (a narrow window, or a card's own row): its words end
// where the dots begin, so what stands at one moment is counted inside its
// ring (`many`, upcoming.js) and never beside it, over them. It does not
// swell as it nears the line, and one that is tapped is filled, not ringed:
// grown, it would reach the words, or the count beside it.
const COUNT_IN = '.cu-n{display:none}.cu-pin.many{z-index:1}.cu-pin.many .cu-dot{display:none}.cu-pin.many .cu-n{display:block;position:static;flex:none;box-sizing:border-box;min-width:18px;height:18px;padding:0 2px;border:2px var(--ring) var(--c);border-radius:999px;background:var(--bg);color:var(--text);line-height:14px;text-align:center}.cu-pin.sel.many .cu-n{background:var(--text);color:var(--bg)}';

export const CSS = `${TOKENS.replaceAll(':root', ':host')}
/* A phone-width window is a finger whatever its pointer says, and a chip is a target like a button there: both control heights are 44px (#1828, #1867). */
@media (pointer:coarse),(max-width:639.98px){:host{--btn-h:44px;--btn-h-sm:44px}}
:host{display:block;height:100%;--ease:cubic-bezier(.22,1,.36,1);--ease-io:cubic-bezier(.65,0,.35,1);
/* Morph's own named sizes. Fonts and display sizes are Morph's identity (docs/notes/ui-standard.md);
   the spacing, widths and control heights are the shared tokens above. */
--m-display-1:clamp(56px,8vw,96px);--m-display-2:clamp(36px,5vw,58px);--m-display-3:40px;--m-display-4:28px;
--m-section-radius:32px;--m-tile-radius:16px;
--m-font:'Manrope',system-ui,sans-serif;--m-font-display:'Bricolage Grotesque','Manrope',system-ui,sans-serif}
@media (max-width:639.98px){:host{--m-section-radius:24px}}
.t-dark{--indigo:#9DAAF5;--peach:#F2B590;--bg:#0A0C0E;--surface:#15181B;--sunk:#0F1114;--line:rgba(255,255,255,.08);--line2:rgba(255,255,255,.2);--text:#EDEFF1;--muted:#A0A9B3;--quiet:#8E97A2;--chip:rgba(255,255,255,.06);--hover:rgba(255,255,255,.035);--amber:#F4B969;--sand:#E9D3A6;--sky:#9CC2F5;--violet:#BBA6F2;--teal:#63CCC2;--lime:#BCD873;--rose:#F2907F;--ink:#15120D;--lpull:var(--text);--secK:1;color-scheme:dark}
.t-medium{--indigo:#A9B4F2;--peach:#F0BC9C;--bg:#2A2D31;--surface:#34383D;--sunk:#25282C;--line:rgba(255,255,255,.1);--line2:rgba(255,255,255,.22);--text:#F1F2F3;--muted:#C6CCD3;--quiet:#B8BFC8;--chip:rgba(255,255,255,.07);--hover:rgba(255,255,255,.04);--amber:#F5C27F;--sand:#E6D3AC;--sky:#A7C8F2;--violet:#C3B1F0;--teal:#72CFC6;--lime:#C3DB86;--rose:#F29C8C;--ink:#15120D;--lpull:var(--text);--secK:1;color-scheme:dark}
.t-light{--indigo:#4F5FC4;--peach:#9E5428;--bg:#ECEBE6;--surface:#FFFFFF;--sunk:#E4E3DD;--line:rgba(22,24,27,.1);--line2:rgba(22,24,27,.24);--text:#16181B;--muted:#535A63;--quiet:#575E67;--chip:rgba(22,24,27,.06);--hover:rgba(22,24,27,.03);--amber:#935C14;--sand:#7D6630;--sky:#3168B2;--violet:#7053CD;--teal:#13746C;--lime:#527313;--rose:#B44333;--ink:#FFFFFF;--lpull:#C9741A;--secK:.55;color-scheme:light}
.morph{min-height:100%;background:var(--bg);color:var(--text);font-family:var(--m-font);font-size:14px;line-height:1.45;-webkit-font-smoothing:antialiased;overflow-anchor:none;box-sizing:border-box}
.morph *{box-sizing:border-box}
.morph h1,.morph h2,.morph h3,.morph p,.morph pre{margin:0}
.morph button,.morph input,.morph textarea,.morph select{font:inherit;color:inherit}
.morph button{-webkit-tap-highlight-color:transparent}
.morph button:focus-visible,.morph input:focus-visible,.morph [tabindex]:focus-visible{outline:2px solid var(--text);outline-offset:2px;border-radius:8px}
.morph .mtile:focus-visible{outline:2px solid var(--text);outline-offset:-2px;border-radius:var(--m-tile-radius)}
.disp{font-family:var(--m-font-display)}
/* THE PAGE: the same edge brAIn's own tabs use (max-width --page-wide, centred, side padding --gutter), in the shell and alone. Regions are --section-gap apart; the shell's Edit line and the edit line under it sit 12 from what they belong to (the two negative margins below). */
.wrap{width:100%;max-width:calc(var(--page-wide) + 2 * var(--gutter));margin:0 auto;padding:calc(var(--sp-6) + env(safe-area-inset-top,0px)) var(--gutter) calc(var(--sp-12) * 2.5);display:flex;flex-direction:column;gap:var(--section-gap)}
/* Inside brAIn's shell brAIn's header is the only header: no safe-area padding under it. */
.inshell .wrap{padding-top:var(--sp-1)}
/* The scroller holds the page; the room rail (scrub.js) rides over its right edge. */
.scroll{display:flex;align-items:flex-start}
.scroll>.wrap{flex:1 1 auto;min-width:0}
.morph section.sec .sechead h2{transition:color .3s ease}
.bar{display:flex;align-items:center;gap:12px;min-height:44px}
.brand{font-weight:700;font-size:12px;letter-spacing:.24em;display:inline-flex;align-items:center;gap:8px}
.brand svg{color:var(--violet);letter-spacing:0}
.more{position:relative}
.menu{background:none;border:0;padding:0 4px;margin:0;min-height:44px;cursor:pointer;color:var(--muted);display:inline-flex;align-items:center}
.date{font-size:14px;color:var(--quiet);min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bartoast{font-size:14px;color:var(--muted);margin-left:12px;min-width:0;flex:0 1 auto}
.toastline{display:flex;align-items:center;min-height:44px}.toastline .bartoast{margin-left:0}
.toastline .flex1{flex:1}.toastline .editq{display:inline-flex;align-items:center;gap:4px;min-height:32px;padding:0 8px 0 12px;margin-right:-8px;border:0;background:none;font:600 12px/1 var(--m-font);letter-spacing:.02em;color:var(--quiet);opacity:.75;cursor:pointer;border-radius:8px}.toastline .editq:hover{opacity:1;color:var(--muted);background:var(--hover)}
.bar>.go,.bar>.menu,.bar>.brand{flex-shrink:0}
.lede{font-size:14px;color:var(--muted);margin-top:calc(var(--sp-3) - var(--section-gap))}
.mtile:focus-visible{outline:2px solid var(--text);outline-offset:2px}
/* The verdict (vision §2.1): the first clause in its meaning colour, the
   rest muted, each a jump, underlined 1px at half its colour. */
.morph .vjump{background:none;border:0;padding:0;margin:0;font:inherit;cursor:pointer;text-align:left;color:var(--vc,var(--text));text-decoration:underline;text-decoration-thickness:1px;text-underline-offset:.28em;text-decoration-color:color-mix(in oklab,var(--vc,var(--text)) 50%,transparent)}
.morph .vjump.plain{color:var(--muted)}
/* A jump in the story is words in a sentence: its 40px is padding the line does not see, so the sentence keeps its spacing (#1307). */
.morph .vjump{padding-block:var(--sp-2);margin-block:calc(-1 * var(--sp-2))}
.vq{color:var(--quiet);font-size:var(--fs-meta)}
.needbrain{color:var(--text);padding:48px 0}
.topsec{position:relative}
.topline{display:flex;align-items:baseline;gap:var(--sp-6)}
.topline>[data-ask]{flex:1;min-width:0}
@media (max-width:639.98px){.topline{flex-direction:column;align-items:stretch;gap:var(--sp-2)}.topline>.bigclock{order:-1;align-self:flex-end}}
.bigclock{flex:none;display:flex;flex-direction:row;align-items:baseline;gap:16px;color:var(--quiet);font-family:var(--m-font-display);pointer-events:none}
.bigclock b{font-size:var(--m-display-1);font-weight:200;letter-spacing:-.04em;line-height:1;font-variant-numeric:tabular-nums}
.bigclock span{font-size:clamp(var(--m-display-4),4vw,var(--m-display-3));font-weight:200}
/* THEN: the page as it was. Desaturated, and nothing can be pressed. */
/* Still, night and away (§10): the rooms recede, the verdict and Now
   stay; at night the page dims to a floor of 40%. */
/* A quiet room is dimmed with brightness, never opacity: opacity at a third took every small label in it to 1.5:1, and a label has to stay readable however quiet the page is (#758). */
.form-still section.sec:not(.nowband),.form-still .flh{filter:brightness(.8);transition:filter .4s ease}
.form-still h1.hello{font-size:var(--m-display-2)}
.form-still .story{font-size:var(--m-display-4)}
.form-night.night-dim section.sec:not(.nowband),.form-night.night-dim .flh,.form-night.night-dim [data-region="scenes"],.form-night.night-dim [data-region="upcoming"],.form-night.night-dim [data-region="rooms"]{filter:brightness(.8);transition:filter 2s ease}
.form-night.night-dim,.form-night.night-dim .scroll{background:var(--bg)}
.t-light.form-night.night-dim{--bg:var(--sunk)}
.form-away section.sec:not(.nowband){filter:brightness(.88)}
/* The Now layer: the page's largest cards, on the surface at full
   opacity, no heading, no border. */
section.sec.nowband .secbg{background:transparent!important}
/* A section of one card is just that card: no box, no heading. A Lovelace card
   draws its own surface; one of Morph's own gets the surface a box would have. */
section.sec.solo .secbg{background:transparent!important;box-shadow:none!important}
section.sec.solo .sechead{display:none}
.sechead h2 .secic{--mdc-icon-size:18px;display:inline-flex;vertical-align:-1px;margin-right:8px;opacity:.55}
section.sec.solo:not(.solo-lv) .mtile:not(.isopen){background:var(--surface)!important;border-radius:var(--m-tile-radius)}
.mtile.lifted{background:var(--surface)}
.because{font-size:12px;line-height:1.35;padding:0 16px 12px;margin:0;opacity:.8;cursor:default;user-select:none;-webkit-user-select:none}
.box>.because{padding:0;margin-top:var(--sp-1)}.strip>.because{margin-top:calc(-1 * var(--sp-2))}@media (max-width:639.98px){.strip>.because{padding:0 var(--sp-3) var(--sp-3)}}
.sechead.nohead{min-height:0;padding:0}
.sectitle{flex:1;min-width:0;display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;position:relative}
.roomname{background:none;border:0;padding:0;margin:0;font:inherit;color:inherit;cursor:pointer;text-align:left}
.secscenes{display:inline-flex;gap:8px 12px;flex-wrap:wrap}
.secscenes .wd{font-size:14px;color:var(--muted)}
.needs{font-size:12px;color:var(--rose);white-space:nowrap}
.trace{background:none;border:0;padding:0;margin:0;font:inherit;font-size:12px;cursor:pointer;min-height:var(--btn-h-sm);white-space:nowrap}
.secbecause{flex-basis:100%;font-size:12px;margin:-2px 0 0}

.chip{display:inline-flex;align-items:center;gap:4px;font-size:12px;color:var(--muted);white-space:nowrap}
.chip i{width:6px;height:6px;border-radius:50%;box-shadow:inset 0 0 0 1px var(--line2)}
.chip.on.rose i{background:var(--rose);box-shadow:none}.chip.on.amber i{background:var(--amber);box-shadow:none}
section.sec.folded .sechead{min-height:44px;padding-top:var(--sp-3);padding-bottom:var(--sp-2)}
section.sec[data-state="asleep"]{opacity:.45}
section.sec[data-state="asleep"] .secmeta{color:var(--indigo)}
section.sec[data-state="asleep"] .mtile{opacity:1}
.flrooms,.roomline{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 16px;margin-top:8px}
.roomw{background:none;border:0;padding:0;margin:0;font:inherit;font-size:14px;cursor:pointer;min-height:var(--btn-h-sm);display:inline-flex;align-items:center;gap:8px;color:var(--muted)}
.roomw.rs-idle{color:var(--quiet)}.roomw.rs-active,.roomw.rs-occupied,.roomw.rs-attention{color:var(--text)}.roomw.rs-asleep{opacity:.45}
.rdot{width:4px;height:4px;border-radius:50%;background:var(--rose)}
.rlfloor{font-family:var(--m-font-display);font-size:20px;font-weight:300;margin-left:8px}
.rlfloor:first-child{margin-left:0}
[data-region="rooms"]{display:none}
@media (max-width:639.98px){[data-region="rooms"]{display:block;position:sticky;top:0;z-index:5;background:var(--bg);margin:calc(var(--sp-3) - var(--section-gap)) calc(-1 * var(--gutter));padding:var(--sp-1) var(--gutter) var(--sp-2)}.roomline{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;margin-top:0}.roomline::-webkit-scrollbar{display:none}.flrooms{display:none}}
/* A case (§14): claim, ask, a reply line, the words. */
.case{display:flex;flex-direction:column;gap:8px;padding:12px 16px 8px 16px}
.case .claim{font-size:14px;line-height:1.45;color:var(--text)}
.case .caseask{font-size:14px;line-height:1.45;color:var(--muted)}
.casechip{display:inline-flex;align-items:center;gap:8px;font-size:12px;font-weight:600;color:var(--muted);letter-spacing:.01em}
.casechip i{width:7px;height:7px;border-radius:50%;background:var(--chip,var(--amber));flex-shrink:0}
.case .casebody{font-size:14px;line-height:1.45;color:var(--muted)}
.caseplan{display:flex;flex-direction:column;gap:2px;padding:8px 0}
.thread{display:flex;flex-direction:column;gap:4px;padding:2px 0}
.turnline{font-size:14px;line-height:1.45}
.turnline.brain{color:var(--muted)}.turnline.you{color:var(--text)}
.replyrow{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.morph .replyin{flex:1 1 200px;min-width:0;background:transparent;border:0;border-bottom:1px solid var(--cc,var(--line2));border-radius:0;padding:8px 0;font-size:16px;color:var(--text);outline:none}
.replyin::placeholder{color:var(--quiet)}
.replysend{flex:none;min-height:var(--btn-h);padding:0 16px;border-radius:var(--m-tile-radius);border:1px solid var(--cc,var(--line2));background:transparent;color:var(--text);font:inherit;font-size:14px;font-weight:600;cursor:pointer}
.replysend:active{background:var(--cc,var(--line2));color:#fff}
.casewords{display:inline-flex;flex-wrap:wrap;gap:0 16px}
.casewords .wd{font-size:14px}
.todolist{display:flex;flex-direction:column;padding:2px 12px 8px}
.todorow{display:flex;align-items:center;gap:12px;min-height:44px;padding:8px 8px;border-top:1px solid var(--line);cursor:pointer;touch-action:pan-y;user-select:none;-webkit-user-select:none;transition:transform .2s var(--ease)}
.todorow:first-child{border-top:0}
.todorow .lx span:first-child{font-size:14px}
.actword{flex:none;display:inline-flex;align-items:center;gap:8px;box-sizing:border-box;min-height:var(--btn-h);min-width:var(--btn-h);justify-content:center;padding:0 12px;border:1px solid color-mix(in oklab,var(--ac) 65%,transparent);border-radius:999px;font-size:14px;font-weight:700;color:color-mix(in oklab,var(--ac) 75%,var(--text));white-space:nowrap}
.actword.armed{color:var(--ink);background:var(--ac);border-color:var(--ac)}
/* A tile's button is a finger target on every screen (1572): 40px at least, and nothing inside it shrinks, so its word is never cut. */
.actword>*{flex:none}
/* A narrow TILE (not a narrow window: a five-column room at 1200 has them too) tightens its button: the noun goes, never the word (#1744: an icon-only Lock read as a tiny mark). Narrower still (220), the button and the status take a second row under the whole name, and the button gives up its icon, not its word. */
@container (max-width:260px){.actnoun{display:none}.actword{padding:0 8px;font-size:12px}}
@container (max-width:220px){.sline.act{display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:4px 8px}.sline.act>.nv{display:contents}.sline.act>svg{grid-area:1/1}.sline.act>.nv>b{grid-area:1/2/2/4}.sline.act>.nv>.vs{grid-area:2/1/3/3}.sline.act>.actword{grid-area:2/3;margin-left:0}.sline.act>.actword.hasicon>svg{display:none}}
.keeprow .wd{font-size:14px}
.mprog{will-change:width}
@keyframes mprog{from{width:var(--p0)}to{width:100%}}
.dstrip>span.gap{background:repeating-linear-gradient(135deg,var(--line2) 0 3px,transparent 3px 6px)}
.dstrip .dnow{position:absolute;top:0;bottom:0;width:2px;margin-left:-1px;background:var(--text);opacity:.5}
.chart.haslabs{margin-right:calc(var(--sp-12) * 2)}
.chlabs{position:absolute;left:100%;top:0;width:92px;margin-left:4px;pointer-events:none}
.chlabs span{position:absolute;left:0;font-size:12px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:92px;line-height:14px}
.lede b{color:var(--text);font-weight:600}
h1.hello{font-family:var(--m-font-display);font-weight:400;font-size:var(--m-display-2);letter-spacing:-.035em;line-height:1}
.story{font-family:var(--m-font-display);font-weight:300;font-size:clamp(var(--fs-title),2.3vw,var(--m-display-4));line-height:1.45;letter-spacing:-.015em;color:var(--muted);max-width:var(--page-read)}
.story.facts{font-size:clamp(var(--fs-card),1.9vw,var(--fs-title));line-height:1.5;color:var(--text);margin:var(--sp-2) 0 0;letter-spacing:-.01em}
.story.facts .vjump.fact{color:var(--text);text-decoration-color:color-mix(in oklab,var(--text) 28%,transparent)}
.story.facts .dot{margin:0 .5em;opacity:.4}
.story .hi{color:var(--text)}
.story .warn{color:var(--rose)}
.holdable{border-radius:var(--m-tile-radius);margin:-8px -12px;padding:8px 12px;transition:background-color .4s var(--ease)}
.holdable.holding{background:color-mix(in oklab,var(--violet) 9%,transparent)}
.label{font-size:12px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--quiet)}
.row{display:flex;align-items:center;gap:12px}
.rowb{display:flex;align-items:baseline;gap:12px}
.flex1{flex:1}
.al{flex:1;min-width:0;display:flex;align-items:center;justify-content:space-between;gap:0 24px}
.nm{background:none;border:0;padding:0;margin:0;font:inherit;color:inherit;cursor:pointer;text-align:left;text-decoration:underline;text-decoration-style:dotted;text-decoration-color:var(--line2);text-decoration-thickness:1.5px;text-underline-offset:.32em;transition:text-decoration-color .3s var(--ease)}
.nm:hover,.nm[aria-expanded="true"]{text-decoration-style:solid;text-decoration-color:currentColor}
.wd{background:none;border:0;margin:0;font:inherit;cursor:pointer;color:var(--quiet);min-height:var(--btn-h);min-width:var(--btn-h);padding:0 1px;transition:color .25s var(--ease)}
.wd:hover{color:var(--text)}
.wd[aria-pressed]{position:relative}.wd[aria-pressed]::after{content:"";position:absolute;left:1px;right:1px;bottom:8px;height:2px;border-radius:8px;background:currentColor;transform:scaleX(0);transform-origin:left center;transition:transform .4s var(--ease)}.wd[aria-pressed="true"]{color:var(--text)}.wd[aria-pressed="true"]::after{transform:scaleX(1)}
/* A scene or routine chip is a target, not a word: the shared .wd floor in height AND width, room between neighbours, wrapping rather than clipping. */
.scenes .wd,.scenesline .wd,.secscenes .wd{min-width:var(--btn-h);padding:0 8px;text-align:center}
.wd.go{font-weight:700;color:var(--teal)}
.wd.bad{color:var(--rose)}
.wd.strong{font-weight:600;color:var(--text)}
.sq{width:var(--btn-h);height:var(--btn-h);border-radius:12px;border:0;background:var(--chip);display:grid;place-items:center;cursor:pointer;transition:background-color .2s var(--ease)}
.sq:hover{background:var(--line2)}
.go{background:none;border:0;padding:0;margin:0;font:inherit;cursor:pointer;font-weight:700;min-height:var(--btn-h)}
.go:hover{text-decoration:underline;text-underline-offset:6px;text-decoration-thickness:1.5px}
.scenesline{display:flex;flex-wrap:wrap;align-items:center;gap:4px 16px}
.scenesline .wd{font-family:var(--m-font-display);font-size:20px;letter-spacing:-.01em}
.askrow{display:flex;align-items:center;gap:var(--sp-3);max-width:var(--page-read)}
.askin{background:transparent;border:0;border-bottom:1px solid var(--line);border-radius:0;padding:var(--sp-2) 0;width:100%;font-size:var(--fs-card);color:var(--text);outline:none;transition:border-color .3s var(--ease)}
.askin:focus{border-bottom-color:var(--line2)}
.askin::placeholder{color:var(--quiet)}
/* An answer is a card of its own (a surface, not text running into the page below it). */
.answer{padding:var(--sp-3) var(--sp-4);max-width:var(--page-read);display:flex;flex-direction:column;gap:var(--sp-1);border-radius:var(--card-radius);background:var(--surface);box-shadow:inset 0 0 0 1px var(--line)}
.answer p .pulse{display:inline-block;margin-right:12px;vertical-align:middle}
.askrow .askbusy{margin-left:-4px}
.answer p{font-family:var(--m-font-display);font-size:20px;font-weight:300;line-height:1.5;letter-spacing:-.01em;color:var(--muted);white-space:pre-wrap}
.sugs{display:none;flex-wrap:wrap;gap:0 var(--sp-5);padding-left:var(--sp-8)}
[data-ask]:focus-within .sugs,[data-ask]:has(.askin:not(:placeholder-shown)) .sugs{display:flex}
.cu{position:relative;--rp:min(30%,176px);--ty:50px}
.cu-vp{position:relative;height:calc(76px + var(--rows,0) * 24px);transition:height .3s var(--ease);overflow:hidden;cursor:grab;touch-action:pan-y;user-select:none;-webkit-user-select:none;-webkit-mask-image:linear-gradient(90deg,transparent 0,#000 24px,#000 calc(100% - 48px),transparent 100%);mask-image:linear-gradient(90deg,transparent 0,#000 24px,#000 calc(100% - 48px),transparent 100%)}
.cu-vp:active{cursor:grabbing}
.cu-vp:focus-visible{outline:2px solid var(--text);outline-offset:-2px;border-radius:12px}
.cu-track{position:absolute;left:var(--rp);top:var(--ty);width:0;height:0;will-change:transform}
.cu-track.glide{transition:transform .55s var(--ease)}
.cu-track>i,.cu-track>span{position:absolute}
.cu-night{top:-11px;height:calc(22px + var(--rows,0) * 24px);border-radius:12px;background:color-mix(in oklab,var(--indigo) 10%,transparent)}
.cu-line{top:-1px;height:2px;border-radius:8px;background:var(--line)}
.cu-tick{top:calc(4px + var(--rows,0) * 24px);width:1px;height:3px;background:var(--line2)}
.cu-tick.major{height:5px}
.cu-tl{top:calc(11px + var(--rows,0) * 24px);transform:translateX(-50%);font-size:12px;color:var(--quiet);font-variant-numeric:tabular-nums;white-space:nowrap}
.cu-tl.cu-mid{color:var(--text);font-weight:700}
.cu-nowm{left:-1px;top:-7px;width:2px;height:calc(14px + var(--rows,0) * 24px);border-radius:8px;background:var(--teal)}
.cu-bar{height:6px;border-radius:8px;background:color-mix(in oklab,var(--c) 22%,transparent);overflow:hidden;transition:background-color .2s var(--ease)}
.cu-bar>i{display:block;height:100%;background:color-mix(in oklab,var(--c) 70%,transparent)}
.cu-bar.on{background:color-mix(in oklab,var(--c) 46%,transparent)}
.cu-pin{top:-11px;width:22px;height:22px;margin-left:-12px;display:flex;align-items:center;justify-content:center}
.cu-dot{display:block;width:12px;height:12px;border-radius:50%;background:var(--bg);flex:none;transition:transform .18s var(--ease)}
.cu-pin.small{pointer-events:none}.cu-pin.small .cu-dot{width:6px;height:6px;opacity:.55}.cu-pin.small.past .cu-dot{opacity:.3}
.cu-lanes{position:absolute;inset:0 auto 0 0;pointer-events:none}.cu-ln{position:absolute;left:0;transform:translateY(-50%);padding:2px 16px 2px 2px;font-size:12px;font-weight:600;letter-spacing:.01em;white-space:nowrap;color:color-mix(in oklab,var(--c) 65%,var(--text));background:linear-gradient(90deg,var(--bg) calc(100% - 18px),transparent)}
.cu-key.cu-exp{margin-left:auto;color:var(--quiet);font-weight:500}.cu-key.cu-exp:hover{color:var(--text)}.cu-key.cu-exp2{margin-left:0}.cu-pal{display:flex;flex-wrap:wrap;align-items:center;gap:4px 16px;padding:2px 0 8px}.cu-pg{display:inline-flex;align-items:center;gap:2px}.cu-pn{font-size:12px;font-weight:600;color:var(--muted);margin-right:4px}.cu-sw{width:22px;height:22px;padding:0;margin:0;border:0;border-radius:50%;background:none;cursor:pointer;display:inline-flex;align-items:center;justify-content:center}.cu-sw::before{content:'';width:12px;height:12px;border-radius:50%;background:var(--c);transition:transform .18s var(--ease)}.cu-sw:hover::before{transform:scale(1.2)}.cu-sw.on::before{box-shadow:0 0 0 2px var(--bg),0 0 0 3.5px var(--c)}
.cu-n{position:absolute;top:-7px;right:-7px;font-size:12px;font-weight:700;color:var(--muted);font-variant-numeric:tabular-nums}
.cu-lens{position:absolute;left:calc(var(--rp) - 16px);top:calc(var(--ty) - 12px);width:32px;height:calc(24px + var(--rows,0) * 24px);border-radius:12px;background:var(--surface);box-shadow:0 0 0 1px var(--line2);transition:box-shadow .25s var(--ease)}
.cu-lens.hit{box-shadow:0 0 0 1.5px var(--c),0 4px 12px -4px rgba(0,0,0,.4)}
.cu-ph{position:absolute;left:calc(var(--rp) - 1px);top:8px;width:2px;height:calc(var(--ty) - 22px);border-radius:8px;background:var(--text)}
.cu-ph.low{top:calc(var(--ty) + 12px + var(--rows,0) * 24px);height:auto;bottom:0;opacity:.3}
.cu-when{position:absolute;right:calc(100% - var(--rp) + 14px);top:8px;max-width:calc(var(--rp) - 24px);display:flex;flex-direction:row-reverse;align-items:baseline;gap:8px;white-space:nowrap;overflow:hidden}
.cu-when b{font-size:16px;font-weight:700;font-variant-numeric:tabular-nums}
.cu-when>span{font-size:12px;color:var(--quiet);overflow:hidden;text-overflow:ellipsis}
.cu-day2{display:none}
.cu-what{position:absolute;left:calc(var(--rp) + 14px);right:8px;top:8px;display:flex;align-items:baseline;gap:12px;min-width:0;white-space:nowrap}
.cu-l1{display:flex;align-items:center;gap:8px;min-width:0;flex:0 1 auto}
.cu-l1 .cu-dot{transition:none}
.cu-name{font-size:16px;font-weight:600;overflow:hidden;text-overflow:clip;min-width:0;text-align:left;line-height:1.3}.cu-nt{display:block;overflow:hidden;white-space:inherit}
.cu-name.go{min-height:var(--btn-h);line-height:var(--btn-h);margin-block:-4px;display:block}
.cu-name.quiet{font-weight:500;color:var(--muted)}
.cu-l2{font-size:12px;color:var(--quiet);overflow:hidden;text-overflow:ellipsis;min-width:0;flex:0 1000 auto}
.cu-back{position:absolute;right:0;bottom:0;font-size:14px;color:var(--teal);min-height:32px;padding:0 4px 0 16px;background:linear-gradient(90deg,transparent,var(--bg) 14px)}
.cu-hint{position:absolute;right:0;top:10px;padding:2px 8px 2px 24px;pointer-events:none;background:linear-gradient(90deg,transparent,var(--bg) 18px)}
/* A room's scenes sit as words centred in the space between its name and the right edge,
   in a quieter colour than the name, always on the title's own line (they scroll sideways if a
   room has more than fit); the current one is just brighter (house change). */
.secscenes{flex:1 1 0;min-width:0;display:flex;flex-wrap:nowrap;justify-content:flex-start;gap:0 16px;align-items:baseline;overflow-x:auto;scrollbar-width:none;-webkit-mask:linear-gradient(90deg,transparent,#000 10px,#000 calc(100% - 10px),transparent);padding:0 12px}.secscenes::-webkit-scrollbar{display:none}.secscenes>:first-child{margin-left:auto}.secscenes>:last-child{margin-right:auto}.secscenes .wd{flex:none;white-space:nowrap;min-height:0;padding:2px 0;line-height:1.3;font-size:14px;font-weight:600;color:var(--muted)}.secscenes .wd::after{display:none}.secscenes .wd:hover{color:color-mix(in oklab,var(--text) 80%,var(--muted))}.secscenes .wd[aria-pressed="true"]{color:var(--text);text-decoration:underline;text-decoration-thickness:2px;text-underline-offset:5px;text-decoration-color:color-mix(in oklab,var(--text) 55%,transparent)}.secscenes .wd{position:relative}.secscenes .wd::before{content:"";position:absolute;inset:-12px -6px}.secscenes{flex:1 1 auto;flex-wrap:wrap;row-gap:4px;overflow:visible;-webkit-mask:none;mask:none}@media (max-width:639.98px){.secscenes{gap:4px 12px}.secscenes .wd{font-size:14px}.sechead .secmeta{display:none}.secline{flex-wrap:wrap}.secline .secscenes{flex-basis:100%;flex-wrap:wrap;overflow:visible;-webkit-mask:none;mask:none;padding:0}.secline .secscenes>:first-child{margin-left:0}}
.hx{display:flex;flex-direction:column;gap:12px}.hx-top{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.hx-top .crumbs{flex:1;min-width:0}.hx-rg{display:flex;gap:8px;margin-left:auto}.hx-rg button{background:none;border:1px solid var(--line);margin:0;font:inherit;cursor:pointer;padding:4px 12px;border-radius:999px;font-size:12px;font-weight:600;color:var(--muted);transition:color .25s var(--ease),border-color .25s var(--ease),background-color .25s var(--ease)}.hx-rg button[aria-pressed="true"]{color:var(--text);border-color:color-mix(in srgb,var(--c) 45%,var(--line));background:color-mix(in srgb,var(--c) 9%,transparent)}.hx-tl{display:flex;flex-direction:column;gap:8px}.hx-ln{display:flex;align-items:center;gap:8px}.hx-day{flex:none;width:32px;font-size:12px;line-height:16px;color:var(--quiet)}.hx-lane{position:relative;flex:1;min-width:0;height:14px}.hx-tl.week .hx-lane{height:9px}.hx-tl.week{gap:4px}.hx-lane>*{position:absolute;top:0;bottom:0}.hx-fill{left:0;border-radius:999px;background:var(--sunk)}.hx-grid{width:0;border-left:1px dashed var(--line)}.hx-gap{background:repeating-linear-gradient(135deg,var(--line2) 0 2px,transparent 2px 5px)}.hx-lane .sp{border-radius:999px}.hx-ax{position:relative;height:16px;font-size:12px;line-height:16px;color:var(--quiet);font-variant-numeric:tabular-nums}.hx-tl.week .hx-ax{margin-left:calc(32px + 8px)}.hx-ax span{position:absolute;top:0;white-space:nowrap}.hx-lane .sp{animation:hx-in .7s var(--ease) both;transform-origin:left}@keyframes hx-in{from{transform:scaleX(0);opacity:0}to{transform:none;opacity:1}}.hx-nums{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:8px 16px}.hx-nums div{min-width:0;overflow-wrap:anywhere}.hx-nums b{display:block;font-family:var(--m-font-display);font-size:16px;font-weight:600;line-height:1.15}.hx-nums span{display:block;font-size:12px;color:var(--muted)}.hx-lg{display:flex;flex-direction:column;gap:4px;font-size:12px}.hx-lg div{display:flex;gap:8px;align-items:baseline;min-width:0}.hx-lg i{flex:none;width:7px;height:7px;border-radius:50%;transform:translateY(-1px)}.hx-lg em{font-style:normal;color:var(--muted);margin-left:auto;white-space:nowrap}@media (prefers-reduced-motion:reduce){.hx-lane .sp{animation:none}}@media (prefers-reduced-motion:reduce){.morph *,.morph *::before,.morph *::after{animation:none!important;transition-duration:.01ms!important}}.morph.reduce *,.morph.reduce *::before,.morph.reduce *::after{animation:none!important;transition-duration:.01ms!important}
.cu-keys{display:flex;flex-wrap:wrap;align-items:center;gap:0 16px;margin-top:2px}.cu-key{display:inline-flex;align-items:center;gap:8px;background:none;border:0;padding:8px 0;margin:0;font:inherit;font-size:12px;font-weight:600;color:var(--muted);cursor:pointer;transition:color .3s var(--ease),opacity .3s var(--ease)}.cu-key i{width:8px;height:8px;border-radius:50%;border:2px solid var(--c);box-sizing:border-box;transition:border-color .3s var(--ease),background-color .3s var(--ease);background:color-mix(in oklab,var(--c) 25%,transparent)}.cu-key i.dash{border-style:dashed;background:none}.cu-key[aria-pressed="false"]{color:var(--quiet);opacity:.55}.cu-key[aria-pressed="false"] i{border-color:var(--line2);background:none}.cu-key:hover{color:var(--text)}.cu-keys .cu-hint{position:static;margin-left:auto;padding:0;background:none;font-size:12px;color:var(--quiet)}
@media (max-width:639.98px){.cu{--rp:min(32%,124px);--ty:66px}.cu-vp{height:calc(92px + var(--rows,0) * 24px)}.cu-when{flex-direction:column;align-items:flex-end;gap:1px;top:6px}.cu-when b{font-size:14px}.cu-when>span{font-size:12px;max-width:100%}.cu-day{display:none}.cu-day2{display:inline}.cu-what{flex-direction:column;align-items:flex-start;gap:1px;top:6px}.cu-l1{max-width:100%}.cu-name{font-size:14px}.cu-l2{font-size:12px;max-width:100%}.cu-hint{display:none}.cu .cu-what{right:8px}.cu .cu-l1{max-width:calc(100% - 68px);align-items:flex-start}.cu:has(.cu-colors) .cu-l1{max-width:calc(100% - 140px)}.cu-l1 .cu-dot{margin-top:var(--sp-1)}.cu .cu-name{white-space:normal;line-height:16px;display:block}.cu .cu-nt{display:block;max-height:32px;overflow:hidden;overflow-wrap:break-word}.morph .cu .cu-name.go{box-sizing:border-box;min-height:var(--btn-h);line-height:16px;padding-block:2px;margin-block:-4px;display:block}.cu .cu-l2{line-height:14px;padding-left:20px}${COUNT_IN}}
[data-upcdrag]::-webkit-scrollbar{display:none}
[data-upcdrag] button:hover span{color:var(--text)}
/* Coming up unfolded under a card (a Next chip): sized by the card's row, not the window. */
.upcslot{container-type:inline-size}.upcslot .cu-back,.upcslot .cu-hint{background:none}
@container (max-width:700px){.cu{--rp:min(32%,124px);--ty:66px}.cu-vp{height:92px}.cu-when{flex-direction:column;align-items:flex-end;gap:1px;top:6px}.cu-when b{font-size:14px}.cu-when>span{font-size:12px;max-width:100%}.cu-day{display:none}.cu-day2{display:inline}.cu-what{flex-direction:column;align-items:flex-start;gap:1px;top:6px}.cu-l1{max-width:100%}.cu-name{font-size:14px}.cu-l2{font-size:12px;max-width:100%}.cu-hint{display:none}.cu .cu-what{right:8px}.cu .cu-l1{max-width:calc(100% - 68px);align-items:flex-start}.cu:has(.cu-colors) .cu-l1{max-width:calc(100% - 140px)}.cu-l1 .cu-dot{margin-top:var(--sp-1)}.cu .cu-name{white-space:normal;line-height:16px;display:block}.cu .cu-nt{display:block;max-height:32px;overflow:hidden;overflow-wrap:break-word}.morph .cu .cu-name.go{box-sizing:border-box;min-height:var(--btn-h);line-height:16px;padding-block:2px;margin-block:-4px;display:block}.cu .cu-l2{line-height:14px;padding-left:20px}${COUNT_IN}}
[data-board]{position:relative}
[data-sec],[data-tile],[data-glab],[data-gbg]{will-change:transform,width,height}
.flh{position:absolute;left:0;top:0;display:flex;flex-direction:column;justify-content:flex-end;padding:0 var(--sp-4) var(--sp-4);border-radius:var(--m-tile-radius);transition:background-color .4s var(--ease)}
.flh h2{font-family:var(--m-font-display);font-size:var(--m-display-4);font-weight:300;letter-spacing:-.03em;line-height:1;white-space:nowrap}
.flrow{display:flex;align-items:flex-end;gap:16px}.flrow .flsc{flex:1 1 auto;justify-content:flex-start;padding:0 0 4px 12px}.flrow .flsc>:first-child{margin-left:0}.flrow .flsc .wd{font-size:14px}
.flr,.flrow .facts{display:none!important}
.facts{font-size:14px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;font-variant-numeric:tabular-nums}
.facts .sep{color:var(--quiet)}
@media (max-width:639.98px){.flrow{flex-direction:column;align-items:flex-start;gap:var(--sp-2)}.flr{display:none}.flrow .facts{white-space:normal;max-width:100%}}
section.sec{position:absolute;left:0;top:0;border-radius:var(--m-section-radius);overflow:hidden}.sec>.tile,.sec>[data-glab],.sec>[data-gbg]{transition:visibility 0s}.sec.folded>.tile,.sec.folded>[data-glab],.sec.folded>[data-gbg]{visibility:hidden;transition:visibility 0s linear .4s}
.secbg{position:absolute;inset:0;border-radius:var(--m-section-radius);background:radial-gradient(110% 60% at 0% 0%,var(--sg),transparent 70%),radial-gradient(140% 90% at 100% 0%,var(--s1),transparent 60%),radial-gradient(120% 80% at 0% 100%,var(--s2),transparent 65%),linear-gradient(var(--s3),var(--s3)),var(--surface);transition:box-shadow .3s var(--ease),--sg .6s var(--ease),--s1 .6s var(--ease),--s2 .6s var(--ease),--s3 .6s var(--ease)}
/* ONE inset (--sp-4) for a section's title, its tiles and the floor heading above it; the head sits --sp-2 above its first tile (engine.js: PAD, HEAD_GAP). */
.sechead{position:relative;display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-3);padding:var(--sp-4) var(--sp-4) var(--sp-2);min-height:64px}
.sechead h2{font-family:var(--m-font-display);font-size:var(--fs-title);font-weight:400;letter-spacing:-.02em;line-height:1.2;white-space:nowrap}
.secmeta{font-size:12px;color:var(--quiet);min-width:0}
.gbg{position:absolute;left:0;top:0;border-radius:var(--m-tile-radius)}
.glab{position:absolute;left:0;top:0;display:flex;align-items:center;gap:12px;font-size:12px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;white-space:nowrap;overflow:hidden}
.glab i{font-style:normal;font-weight:600;letter-spacing:.02em;text-transform:none;color:var(--quiet);opacity:.8}
.tile{position:absolute;left:0;top:0;contain:layout style}
.mtile{position:absolute;inset:0;overflow:hidden;border-radius:var(--m-tile-radius);touch-action:pan-y;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none;transition:background-color .6s var(--ease),transform .35s var(--ease),box-shadow .3s var(--ease)}
.mtile.holding{transform:scale(.985)}
.tc{position:absolute;left:0;top:0}
.face{position:relative}
.face>.box,.face>.camtile{min-height:var(--fh,0px)}
.holdbar{position:absolute;left:14px;right:14px;bottom:5px;height:2px;border-radius:8px;transform-origin:left center;pointer-events:none;animation:holdbar .54s linear forwards;z-index:3}
@keyframes holdbar{from{transform:scaleX(0);opacity:.4}to{transform:scaleX(1);opacity:1}}
.strip{position:relative;height:56px;border-radius:var(--m-tile-radius);overflow:hidden;transition:box-shadow .5s var(--ease),background-color .5s var(--ease)}
.tc[data-tall]>.face,.tc[data-tall]>.face>.strip{height:100%}
.strip:hover{box-shadow:inset 0 0 0 1px var(--line2)!important}
.fill{position:absolute;left:0;top:0;bottom:0;pointer-events:none;transition:width .7s var(--ease)}
.sliding .fill,.sliding .slats,.sliding .thumb,.sliding .lane>span{transition:none!important}
.thumb{position:absolute;top:0;bottom:0;width:2px;margin-left:-2px;background:var(--text);opacity:.4;pointer-events:none;transition:left .7s var(--ease)}
.slats{position:absolute;left:0;top:0;bottom:0;background:repeating-linear-gradient(180deg,transparent 0 6px,color-mix(in oklab,var(--text) 9%,transparent) 6px 7px);pointer-events:none;transition:width .7s var(--ease)}
.lanes{position:absolute;inset:0;display:flex;flex-direction:column;gap:1px;pointer-events:none}
.lane{flex:1;position:relative;transition:background-color .5s var(--ease)}
.lane>span{position:absolute;left:0;top:0;bottom:0;transition:width .7s var(--ease)}
/* A group's name and status sit on a plain plate over its lanes (#1195): thirty lanes under small text were stripes it could not be read against. */
/* A tile's name and status over its brightness fill or lanes: a halo in the tile's own surface behind each glyph, never a box over the fill (#1826). The fill's edge line crossed a light's status and left it under 4.5:1. */
.fill~.sline .nv b,.fill~.sline .nv .vs,.lanes~.sline .nv b,.lanes~.sline .nv .vs{text-shadow:0 0 1px var(--surface),0 0 2px var(--surface),0 0 4px var(--surface),0 0 8px var(--surface)}
.sline{position:relative;height:100%;display:flex;align-items:center;gap:12px;padding:0 16px}
.mnotes-fold{all:unset;box-sizing:border-box;width:100%;height:44px;display:flex;align-items:center;gap:12px;padding:0 16px;cursor:pointer;color:var(--muted);font-size:14px}
.mnotes-fold b{flex:1;min-width:0;font-weight:500;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mnotes-dot{width:7px;height:7px;border-radius:50%;flex-shrink:0}
.mnotes-word{font-size:12px}
.mnotes-fold:focus-visible{outline:2px solid var(--line2);outline-offset:-2px;border-radius:inherit}
.sline svg{flex:none;overflow:visible;transition:color .4s ease}
.nv{display:flex;flex-direction:column;min-width:0;flex:0 1 auto;line-height:1.25}
.nv b{font-size:14px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.nv span{font-size:12px;font-variant-numeric:tabular-nums;overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;line-clamp:2;overflow-wrap:anywhere;transition:color .4s ease}
/* A strip is 56px: a name of two lines and a status of two overran its edge. The status is one line, and what it says is picked by width (STATUS). */
.strip .nv>span{display:block;-webkit-line-clamp:unset;line-clamp:unset;white-space:nowrap;text-overflow:ellipsis;overflow-wrap:normal}
/* A tile's own strip says its name and its first fact whole (#764, #1744, #1748): they wrap rather than end in an ellipsis ("Front …", "Ran yesterday 9:1…"), and the strip grows past 56px to hold them; its row-mates stretch with it (--fh). A strip nested in a card (a group's rows) keeps its fixed row. */
.face>.strip{display:flex;flex-direction:column;height:auto;min-height:max(56px,var(--fh,0px))}
.face>.strip>.sline{flex:1 1 auto;height:auto;padding-block:var(--sp-1)}
.face>.strip>.sline>.nv>b,.face>.strip>.sline>.nv>.vs{white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:break-word}
.nv .vs i{font-style:normal}.nv .vs i[class]{display:none}
${STATUS_RULES}
@media (max-width:639.98px){.sline{gap:8px;padding:0 12px}.nv b{font-size:14px}}
.sline>.flex1{display:none}.sline>.track,.sline>.actword{margin-left:auto}
/* A question waiting for its second tap is whole, and so is the status: where the two do not fit side by side, the question has a line of its own under them. */
.actword.armed{max-width:100%}.actword.armed>.acttext{flex:0 1 auto;min-width:0;white-space:normal;text-align:center}
.sline.act:has(>.armed){flex-wrap:wrap;row-gap:4px}.sline.act:has(>.armed)>.nv{width:min-content;flex:1 0 auto}
@container (max-width:220px){.sline.act:has(>.armed){display:flex;justify-content:flex-end}.sline.act:has(>.armed)>.nv>b{flex:1 1 calc(100% - 40px)}.sline.act:has(>.armed)>.nv>.vs{width:min-content;flex:1 0 auto}}
.strip{container-type:inline-size}
@container (max-width:180px){.sline{gap:8px;padding:0 8px 0 12px}.sline .actword{font-size:12px}.sline .actword.armed{padding:4px 8px}}
.track{position:relative;width:30px;height:18px;border-radius:8px;flex-shrink:0;transition:background-color .35s var(--ease)}
.knob{position:absolute;top:3px;width:12px;height:12px;border-radius:8px;transition:left .35s var(--ease),background-color .35s var(--ease)}
.mgh{display:block;font-size:12px;color:var(--quiet);letter-spacing:.01em;line-height:1.45}.moreinfo .mgh{margin-top:8px}.mgl{display:flex;gap:12px;margin:0;padding:8px 0}.mgl b{flex:0 0 9.5em;font-weight:600;color:var(--text)}.mgl span{color:var(--muted)}@media (max-width:639.98px){.mgl{flex-direction:column;gap:0}.mgl b{flex:none}}
.hint{position:absolute;right:12px;bottom:6px;z-index:2;font-size:12px;font-weight:600;color:var(--muted);white-space:nowrap;padding:2px 8px;border-radius:8px;background:color-mix(in oklab,var(--surface) 88%,transparent);opacity:0;transform:translateY(3px);transition:opacity .2s var(--ease),transform .2s var(--ease);pointer-events:none}
.mtile:hover .hint{opacity:.95;transform:none;transition-delay:.3s}
@media (hover:none){.hint{display:none}}
.box{padding:12px 12px 12px 16px;display:flex;flex-direction:column;gap:2px;border-radius:var(--m-tile-radius)}
.big{font-family:var(--m-font-display);font-size:var(--m-display-3);font-weight:300;letter-spacing:-.04em;line-height:1.05;font-variant-numeric:tabular-nums}
.mid{font-family:var(--m-font-display);font-size:var(--m-display-4);font-weight:300;letter-spacing:-.03em;line-height:1.1;font-variant-numeric:tabular-nums}
/* #764: a figure from something that has stopped answering is the last one
   heard, never drawn as live; a tile's title is whole, wrapped, never cut. */
.big.gone,.mid.gone{color:var(--quiet)}
.gonerow{flex-wrap:wrap;row-gap:2px}
.goneword{flex:1 1 9em;min-width:0}
.box .ttl{font-size:14px;flex:1 1 0;min-width:0;overflow-wrap:break-word}
.box>.row>svg{flex:none}
.small{font-size:12px;color:var(--quiet)}
.sm{font-size:14px;color:var(--muted)}
.ruler{position:relative;height:16px;margin-top:8px}
.ruler>div{position:absolute}
.scenes{display:flex;flex-wrap:wrap;align-items:center;gap:4px 12px;padding:0 4px 0 16px;min-height:44px}
.scenes .wd{font-family:var(--m-font-display);font-size:16px;letter-spacing:-.01em}
/* Scenes whose card has options (scenes.js): labelled groups, and a list drawn as chips or as rows. One look in a card, in a title row and on a Home Assistant dashboard. */
.scset{display:flex;flex-direction:column;gap:var(--sp-3);min-width:0;padding:var(--sp-3) var(--sp-4)}
.scgroup{display:flex;flex-direction:column;gap:var(--sp-1);min-width:0}
.scset.one{padding-block:var(--sp-1);min-height:56px;justify-content:safe center}
.scset .secscenes{flex:none;width:100%}
.scchips{display:flex;flex-wrap:wrap;gap:var(--sp-2);min-width:0}
.scchips .wd,.scrows .wd{padding:var(--sp-2) var(--sp-4);font:600 16px/1.25 var(--m-font);color:var(--text);overflow-wrap:anywhere;transition:background .25s var(--ease),box-shadow .25s var(--ease)}
.scchips .wd{border-radius:var(--pill-radius);background:var(--chip);max-width:100%}
.scchips .wd:hover{background:var(--line2)}
.scchips .wd[aria-pressed="true"]{background:color-mix(in oklab,var(--text) 14%,transparent);box-shadow:inset 0 0 0 2px var(--text)}.scchips .wd::after{display:none}
.scrows{display:flex;flex-direction:column;border-radius:var(--card-radius);box-shadow:inset 0 0 0 1px var(--line);overflow:hidden}
.scrows .wd{text-align:left;padding-right:var(--sp-12)}.scrows .wd+.wd{border-top:1px solid var(--line)}
.scrows .wd:hover{background:var(--hover)}
.scrows .wd[aria-pressed="true"]{background:color-mix(in oklab,var(--text) 10%,transparent)}
.scrows .wd[aria-pressed]::after{left:auto;right:var(--sp-4);bottom:calc(50% - 5px);width:10px;height:10px;border-radius:50%;transform:scale(0);transform-origin:center}.scrows .wd[aria-pressed="true"]::after{transform:scale(1)}
.more{display:flex;flex-direction:column;gap:16px;padding:4px 16px 16px}
.more .label{margin-bottom:-8px}
.lrow{display:flex;align-items:baseline;gap:12px;width:100%;padding:8px 8px;margin:0;border:0;border-top:1px solid var(--line);background:none;font:inherit;font-size:14px;text-align:left;color:var(--text);border-radius:8px;cursor:pointer;transition:background-color .2s var(--ease)}
.lrow:hover{background:var(--hover)}
.lt{width:74px;flex-shrink:0;color:var(--quiet);font-size:12px;font-variant-numeric:tabular-nums}
.lx{flex:1;min-width:0;display:flex;flex-direction:column}
.lw{font-size:12px;color:var(--quiet)}
.dstrip{position:relative;height:22px;border-radius:8px;background:var(--sunk);overflow:hidden}
.dstrip>span{position:absolute;top:3px;bottom:3px;border-radius:8px}
.lrow>*{flex:none}.lrow>.rowb{flex-wrap:wrap}.ticks span{white-space:nowrap}
.ticks{display:flex;justify-content:space-between;font-size:12px;color:var(--quiet);font-variant-numeric:tabular-nums;margin-top:4px}
.cols{display:flex;align-items:flex-end;gap:4px;height:84px;container-type:inline-size}
.colb{flex:1;display:flex;flex-direction:column;align-items:center;gap:4px;height:100%;justify-content:flex-end;min-width:0;border:0;background:none;padding:0;font:inherit;color:inherit;cursor:pointer}
.colbar{width:100%;border-radius:8px;transition:filter .2s var(--ease),height .5s var(--ease)}
.colb:hover .colbar{filter:brightness(1.35)}
.colv{font-size:12px;line-height:16px;min-height:16px;color:var(--muted);white-space:nowrap}
.coll{font-size:12px;line-height:16px;min-height:16px;color:var(--quiet);white-space:nowrap}
.crumbs{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.crumb{background:none;border:0;padding:0 2px;margin:0;min-height:32px;font-size:12px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--quiet);cursor:pointer}
.crumb:hover{color:var(--text)}
.chart{position:relative;touch-action:pan-y}
.chart svg{display:block;width:100%;overflow:visible}
.scrub{position:absolute;top:0;bottom:0;width:1px;background:var(--line2);pointer-events:none}
.readout{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums;min-height:18px}
.legend{display:flex;flex-wrap:wrap;gap:0 16px}
.ov{padding:12px 16px 12px 16px}
.ovhead{display:flex;align-items:baseline;gap:12px;min-height:20px}
.ovhead b{font-size:14px;font-weight:600;white-space:nowrap}
.ovsub{font-size:12px;color:var(--quiet);font-variant-numeric:tabular-nums;min-width:0}
.ovrow{display:flex;gap:12px}
.ovside{width:138px;flex-shrink:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
/* The runs' total is the figure a person reads ("Cooling · 15 h 5 m"): it wraps at the dot, never ends in an ellipsis (#1748). */
.ovside.small{white-space:normal;overflow:visible;text-overflow:clip}
.ovplot{flex:1;min-width:0;height:150px;cursor:crosshair}
.ovplot svg{overflow:visible}
.ovlabels{position:relative;height:150px}
.ovlab{position:absolute;left:0;right:0;height:18px;display:flex;align-items:center;gap:8px;border:0;background:none;padding:0;font:inherit;color:var(--text);cursor:pointer;transition:top .35s var(--ease),opacity .3s var(--ease)}
.ovlab .sw{width:10px;height:2px;border-radius:8px;flex-shrink:0}
@media (max-width:639.98px){.ovlab{gap:4px}}
.ovlab .nm{flex:1;min-width:0;text-align:left;font-size:12px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:clip}
.ovlab b{font-size:14px;font-weight:600;font-variant-numeric:tabular-nums}
.ovdots{position:absolute;inset:0;pointer-events:none}
.ovdot{position:absolute;width:7px;height:7px;margin:-4px 0 0 -4px;border-radius:50%;box-shadow:0 0 0 2px var(--surface)}
.ovruns{position:relative;flex:1;min-width:0;height:4px;border-radius:8px;background:var(--line)}
.ovruns span{position:absolute;top:0;bottom:0;border-radius:8px}
.ovaxis{position:relative;flex:1;min-width:0;height:14px;font-size:12px;color:var(--quiet);container-type:inline-size}
.ovaxis span{position:absolute;top:0;white-space:nowrap}
${AXIS_RULES}
.ovenv{display:flex;flex-wrap:wrap;gap:8px 24px;margin-top:12px;padding-top:12px;border-top:1px solid var(--line)}
.ovnote{margin:8px 0 0}
.ovenvi{display:flex;align-items:center;gap:8px}
.ovenvi .nm{font-size:12px;color:var(--muted)}
.ovenvi.stale{opacity:.55}
.ovenvi .age{font-size:12px;color:var(--quiet)}
.ovenvi b{font-size:14px;font-weight:600;font-variant-numeric:tabular-nums}
@media (max-width:639.98px){.ovside{width:104px}}
/* A chart in a narrow card (half a section of a Home Assistant dashboard) gives its width to the lines: the names are on the chips above, so beside it stand the figures alone. */
.ov{container-type:inline-size}
@container (max-width:260px){.ovrow{gap:8px}.ovside{width:60px}.ovlab{gap:4px}.ovlab .nm{display:none}}
.legend .wd{min-height:var(--btn-h-sm);font-size:12px}
.field{position:relative;height:120px;border-radius:12px;cursor:crosshair;background:linear-gradient(to bottom,rgba(255,255,255,.75),rgba(255,255,255,0)),linear-gradient(90deg,#f00,#ff0,#0f0,#0ff,#00f,#f0f,#f00)}
.field i{position:absolute;width:14px;height:14px;margin:-8px 0 0 -8px;border-radius:50%;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.5);pointer-events:none}
.swatches{display:flex;gap:8px;flex-wrap:wrap}
.sw{width:var(--btn-h-sm);height:var(--btn-h-sm);border-radius:8px;border:0;cursor:pointer;box-shadow:inset 0 0 0 1px var(--line2)}
.mrange{-webkit-appearance:none;appearance:none;width:100%;height:40px;cursor:pointer;margin:0;display:block;background:transparent}
.mrange::-webkit-slider-runnable-track{height:6px;border-radius:8px;background:var(--line2)}
.mrange::-moz-range-track{height:6px;border-radius:8px;background:var(--line2)}
.mrange::-webkit-slider-thumb{-webkit-appearance:none;appearance:none;width:14px;height:26px;margin-top:-12px;border-radius:8px;background:#fff;border:0;box-shadow:0 1px 2px rgba(0,0,0,.2),0 4px 14px rgba(0,0,0,.3)}
.mrange::-moz-range-thumb{width:14px;height:26px;border-radius:8px;background:#fff;border:0}
.cam{width:100%;display:block;border-radius:12px;background:var(--sunk);aspect-ratio:16/9;object-fit:cover}
.camtile{padding:12px;border-radius:var(--m-tile-radius)}
.camhead{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 8px;padding:0 8px 8px}
.camhead b{font-size:14px;font-weight:600;min-width:0;overflow-wrap:break-word}
.campic{position:relative;height:104px;border-radius:12px;background:var(--sunk);overflow:hidden}
.campic .cam{position:absolute;inset:0;width:100%;height:100%;aspect-ratio:auto;border-radius:0;background:transparent}
/* The message behind the picture shows until the picture does: a stream that has not started is "Loading", not a black pane. */
.campic .live{position:absolute;top:8px;left:8px;display:inline-flex;align-items:center;gap:4px;font-size:12px;font-weight:700;letter-spacing:.1em;color:#fff;background:rgba(0,0,0,.5);padding:2px 8px;border-radius:8px}
.campic .live i{width:5px;height:5px;border-radius:8px;background:#FF6B5B}
.campic .live i.still{background:#9aa}
.campic .camnone{position:absolute;inset:0;display:grid;place-items:center;font-size:12px;color:var(--quiet)}
.campic .hint{position:absolute;bottom:8px;right:10px}
.avatar{position:relative;overflow:hidden;width:32px;height:32px;border-radius:50%;flex-shrink:0;display:grid;place-items:center;font-weight:700;font-size:12px}
.avatar img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
/* A hosted card is a tile like Morph's own, edge to edge in its place; under an opened card it stands clear of that card's outline. */
[data-detail]>.ll{padding:var(--sp-1)}
.note{display:flex;flex-direction:column;gap:8px;padding:12px 16px;border-radius:var(--m-tile-radius)}
.note p{font-size:14px;line-height:1.45}
.note .acts{display:flex;flex-wrap:wrap;gap:0 16px}
/* An update's paused-changes note: one sentence, one quiet line, two buttons that look like buttons (#2178). */
.note.slim{gap:4px}.note.slim>.small{font-size:16px;line-height:1.35}.note.slim>.sm{font-size:16px;line-height:1.4;color:var(--muted)}
.note.slim .acts{gap:8px;margin-top:8px}
/* On a phone the note is its one sentence and its two buttons, so the rooms stay on the first screen. */
@media (max-width:639.98px){.note.slim>.sm{display:none}.note.slim .acts{margin-top:4px}}
.note .wd.pill{padding:0 16px;border-radius:999px;box-shadow:inset 0 0 0 1px var(--line2);color:var(--text);font-weight:600}
.note .wd.pill.go{background:var(--teal);box-shadow:none;color:var(--bg);font-weight:700}
.bnote{flex-direction:row;gap:12px;align-items:flex-start;padding:12px 16px 8px 16px}
.bnote>svg{margin-top:4px}
.bnin{display:flex;flex-direction:column;min-width:0;gap:2px}
.bnote .say{font-size:14px;line-height:1.5;color:var(--muted)}
.bnote .sub{font-size:12px;line-height:1.45;color:var(--quiet)}
.bnote .wd{font-size:14px;font-weight:600;min-height:var(--btn-h-sm);color:var(--quiet)}
.bnote .wd.first{color:var(--text)}
.bnote .fld{margin-top:8px}
.notecard{border-radius:var(--m-tile-radius)}
.tell{display:flex;flex-direction:column;gap:12px;padding:12px 16px 12px;border-radius:var(--m-tile-radius);text-align:left;cursor:auto;background:linear-gradient(100deg,color-mix(in oklab,var(--violet) 13%,var(--surface)),color-mix(in oklab,var(--teal) 6%,var(--surface)) 75%);box-shadow:inset 0 0 0 1px color-mix(in oklab,var(--violet) 34%,transparent);width:100%;flex-basis:100%}
.tellin,.fld,.code-ed{background:color-mix(in oklab,var(--bg) 55%,transparent);border:0;border-radius:12px;padding:12px 12px;width:100%;font:inherit;font-size:16px;line-height:1.45;color:var(--text);outline:none;box-shadow:inset 0 0 0 1px var(--line)}
.tellin{resize:vertical;min-height:78px}
/* A card's kept versions (versionsBox): chips that name each version (the one in use marked), the shown one's idea, marking a part. */
.vbar{display:flex;flex-direction:column;gap:8px;touch-action:pan-y;min-width:0}
.vchips{display:flex;flex-wrap:wrap;gap:8px;min-width:0}
.vchip{display:flex;flex-direction:column;align-items:flex-start;justify-content:center;min-height:var(--btn-h);min-width:var(--btn-h);max-width:100%;padding:4px 12px;border:0;border-radius:12px;background:var(--chip);color:var(--muted);font:inherit;text-align:left;cursor:pointer;transition:background .25s var(--ease),box-shadow .25s var(--ease)}
.vchip b{font-size:14px;line-height:1.3;color:var(--text)}
.vchip span{font-size:12px;line-height:1.3;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.vchip{max-width:min(100%,180px)}
.vchip .vnow{font-style:normal;font-size:12px;font-weight:600;color:var(--teal);margin-left:var(--sp-2)}
.vtag{color:var(--teal);font-weight:600}
.vchip .vcode{font-style:normal;font-size:12px;font-weight:600;color:var(--violet);margin-left:var(--sp-2)}
.vedit{display:flex;flex-direction:column;gap:8px;min-width:0}
.vedit label{display:flex;flex-direction:column;gap:4px;min-width:0}
.vthread summary{min-height:var(--btn-h);display:flex;align-items:center;cursor:pointer}
.vthread{display:flex;flex-direction:column;gap:var(--sp-1);min-width:0}
.vround{display:flex;flex-direction:column;gap:8px;min-width:0}
.vmark{display:flex;flex-direction:column;gap:8px;min-width:0}
.vmark .fld{min-width:0;flex:1}
.vremoved summary{min-height:var(--btn-h);display:flex;align-items:center;cursor:pointer}
.vremoved{display:flex;flex-direction:column;gap:var(--sp-1)}
.mtile[data-marking] .face,.mtile[data-marking] [data-ctl-scope],.mtile[data-marking] [data-face] *{cursor:crosshair}
@media (hover:hover){.mtile[data-marking] .face :hover:not(:has(:hover)),.mtile[data-marking] [data-ctl-scope] :hover:not(:has(:hover)){outline:1px dashed color-mix(in oklab,var(--violet) 70%,transparent);outline-offset:2px}}
[data-marked]{outline:2px solid var(--violet)!important;outline-offset:2px;border-radius:var(--control-radius)}
.vchip[aria-pressed="true"]{background:color-mix(in oklab,var(--violet) 22%,var(--surface));box-shadow:inset 0 0 0 1px color-mix(in oklab,var(--violet) 55%,transparent);color:var(--text)}
.videa{font-size:14px;line-height:1.45;min-width:0}
.vneeds{font-size:12px;line-height:1.45;color:var(--amber)}
.vstep{font-size:16px;flex:none}
.vchange{display:flex;gap:8px;align-items:center}
.tellin:focus,.fld:focus,.code-ed:focus{box-shadow:inset 0 0 0 1px color-mix(in oklab,var(--violet) 55%,transparent)}
.tellin::placeholder,.fld::placeholder{color:var(--quiet)}
.fld{font-weight:500}
.code-ed{font-family:ui-monospace,'SF Mono',Menlo,monospace;font-size:12px;line-height:1.55;min-height:240px;white-space:pre;resize:vertical}
.steps{display:flex;flex-direction:column;gap:4px}
.step{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--muted)}
.step i{width:6px;height:6px;border-radius:50%;flex-shrink:0}
.bstep{font-size:12px}
.bstep i{width:5px;height:5px;opacity:.7}
.earlier summary{cursor:pointer;min-height:var(--btn-h-sm);line-height:32px;font-size:12px;color:var(--quiet)}
.earlier .step{padding-left:2px}
.working{display:flex;align-items:center;gap:8px;font-size:14px;color:var(--text);min-height:24px}
.pulse{width:8px;height:8px;border-radius:50%;flex-shrink:0;background:var(--violet);animation:breathe 1.6s ease-in-out infinite}
.turn{display:flex;flex-direction:column;gap:4px;padding-bottom:12px;border-bottom:1px solid var(--line)}
.turn .q{font-size:14px}
.turn .a{font-size:14px;line-height:1.45;color:var(--muted)}
.shots{display:flex;flex-wrap:wrap;gap:12px}
.shot{margin:0;display:flex;flex-direction:column;gap:4px;max-width:min(260px,100%);cursor:zoom-in}
.shot img{display:block;max-width:100%;max-height:170px;object-fit:contain;object-position:left top;border-radius:8px;box-shadow:inset 0 0 0 1px var(--line),0 0 0 1px var(--line);background:var(--sunk)}
.shot figcaption{font-size:12px;color:var(--quiet)}
.shot.zoom{max-width:100%;cursor:zoom-out}
.shot.zoom img{max-height:none}
.whatlist{display:flex;flex-direction:column;gap:8px;padding:8px 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line);font-size:12px;line-height:1.4}
.what{display:grid;grid-template-columns:112px minmax(0,1fr);gap:12px;align-items:baseline}
.what .wk{color:var(--muted);font-weight:600}
.what .wv{display:flex;flex-direction:column;gap:2px;min-width:0;overflow-wrap:anywhere}
.issue.askq{background:color-mix(in oklab,var(--violet) 8%,transparent);box-shadow:inset 0 0 0 1px color-mix(in oklab,var(--violet) 28%,transparent)}
.update{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:0 0 12px;padding:8px 16px;border-radius:12px;font-size:16px;line-height:1.35;background:color-mix(in oklab,var(--teal) 10%,transparent);box-shadow:inset 0 0 0 1px color-mix(in oklab,var(--teal) 30%,transparent)}
.update span{flex:1 1 220px}
.moreinfo{display:flex;flex-wrap:wrap;gap:0 16px;margin-top:8px;padding-top:8px;border-top:1px solid var(--line)}
.issue{display:flex;flex-direction:column;gap:8px;padding:12px 12px;border-radius:12px;font-size:14px;line-height:1.45;background:color-mix(in oklab,var(--amber) 9%,transparent);box-shadow:inset 0 0 0 1px color-mix(in oklab,var(--amber) 30%,transparent)}
.activity{display:flex;align-items:center;gap:12px;padding:12px 16px;margin-bottom:12px;border-radius:12px;background:color-mix(in oklab,var(--violet) 8%,var(--surface));box-shadow:inset 0 0 0 1px color-mix(in oklab,var(--violet) 25%,transparent)}
.activity .lx{display:flex;flex-direction:column;gap:2px;flex:1;min-width:0}
/* Both lines wrap: at 390px one line each cut the notice off before it said where its suggestions go. Three lines at most, for a long Tell. */
.activity .lx>*{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:3;line-clamp:3;overflow:hidden;overflow-wrap:anywhere}
.activity .lx b{font-size:14px;font-weight:600}
.activity .lx>span{font-size:12px;color:var(--muted)}
.payload summary{cursor:pointer;min-height:var(--btn-h-sm);line-height:32px;font-size:12px;color:var(--quiet)}
.payload pre{font-family:ui-monospace,monospace;margin-top:8px;max-height:240px;overflow:auto;white-space:pre-wrap;word-break:break-word;font-size:12px;line-height:1.5;color:var(--muted);background:var(--sunk);border-radius:8px;padding:12px 12px}
.edit{display:flex;flex-direction:column;gap:12px;padding:12px 16px 16px}
.flab{display:flex;flex-direction:column;gap:8px;font-size:12px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--quiet)}
.hues{display:flex;flex-wrap:wrap;gap:4px}
.hue{width:var(--btn-h-sm);height:var(--btn-h-sm);border:0;padding:0;background:none;display:grid;place-items:center;cursor:pointer}
.hue span{width:22px;height:22px;border-radius:8px}
.llnone{display:block;font-size:12px;color:var(--quiet);padding:8px 4px}
.llnone i{font-style:normal}
.llnone.over{position:relative;pointer-events:none;text-align:center;font-size:16px}
.llnone.over i{background:var(--surface);border-radius:8px;padding:4px 12px;box-decoration-break:clone;-webkit-box-decoration-break:clone}
.code{font-family:ui-monospace,'SF Mono',Menlo,monospace;font-size:12px;line-height:1.55;padding:12px 16px;border-radius:12px;background:var(--sunk);white-space:pre;overflow-x:auto;margin:0;color:var(--muted);user-select:text}
.settings{display:flex;flex-direction:column;gap:32px;max-width:860px}
.stats{display:flex;flex-wrap:wrap;gap:24px}
.stat b{display:block;font-family:var(--m-font-display);font-size:var(--m-display-4);font-weight:300;letter-spacing:-.03em}
.stat span{font-size:12px;color:var(--quiet)}
.pill{display:inline-block;font-size:12px;font-weight:700;padding:2px 8px;border-radius:8px;background:var(--chip);color:var(--muted)}
.banner{font-size:14px;color:var(--muted);padding:12px 16px;border-radius:12px;background:var(--surface)}
.banner.bad{color:var(--rose)}
.w{animation:wordin .6s var(--ease) both}
@keyframes wordin{from{opacity:0;transform:translateY(3px)}to{opacity:1;transform:none}}
.rise{animation:rise .5s var(--ease) both}
@keyframes rise{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.nowdot{animation:nowdot 2.2s ease-out infinite}
@keyframes nowdot{0%{box-shadow:0 0 0 0 color-mix(in oklab,var(--teal) 70%,transparent)}100%{box-shadow:0 0 0 12px transparent}}
@keyframes spin{to{transform:rotate(360deg)}}
.spin{animation:spin linear infinite}
.breathe{animation:breathe 3.2s ease-in-out infinite}
@keyframes breathe{0%,100%{opacity:.4}50%{opacity:1}}
.bob{animation:bob 1.6s ease-in-out infinite}
.wave{animation:wave 2.4s ease-in-out infinite}
@keyframes wave{0%,100%{transform:translateY(0)}50%{transform:translateY(-1.6px)}}
@keyframes bob{0%,100%{transform:translateY(0)}50%{transform:translateY(2px)}}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.reduce *,.reduce *::before,.reduce *::after{animation:none!important;transition:none!important}
@media (prefers-reduced-motion:reduce){.morph section.sec .sechead h2,.secbg{transition:none!important}.rise,.holdbar,.nowdot,.w,.spin,.breathe,.wave,.bob,.pulse,.mprog,.fpulse,.ftyping i{animation:none}.mtile,.cu-track.glide,.cu-dot,.cu-lens,.cu-bar,.todorow,.thenrule,.shc,.wd[aria-pressed]::after,.fhit,.barw{transition:none}.form-night section.sec,.form-night .flh{transition:none}}
/* The Feed (moved here from the panel's markup). */
.feed{display:flex;flex-direction:column;gap:24px;padding-bottom:48px}
.fit+.fit{border-top:1px solid var(--line)}
.fk{font-weight:700;color:var(--text);margin-right:4px}
.fbody .acts,.facts{display:flex;flex-wrap:wrap;gap:0 16px}
.fbody .wd,.facts .wd{min-height:var(--btn-h-sm);font-size:14px;font-weight:600}
.wd.first{color:var(--text)}
/* The bar: words, not tabs (rule 3); each one a 44px target. */
.barw{display:inline-flex;align-items:center;gap:8px;margin-left:8px;padding:0 8px;min-height:44px;font-size:14px;font-weight:700;color:var(--muted)}
.barw.strong{font-size:14px;color:var(--text)}
.barw.bad{color:var(--rose)}
.bartoast:empty{display:none}
.yamlbox{display:flex;flex-direction:column;gap:8px;margin-top:16px}
/* Small words that act (Undo, Show me, Turn off) keep their look and get a 44px reach. */
.wd.mini{min-height:var(--btn-h);position:relative}.wd.mini::before{content:"";position:absolute;inset:-8px -4px}
.wd.sug{font-size:14px;min-height:var(--btn-h)}.wd.sug.small{font-size:14px}
.wd.opt{font-size:14px;font-weight:600;text-transform:none;letter-spacing:0}.wd.opt.light{font-weight:inherit}
/* The story's opened tables. */
.stbl{display:block}
.srow{display:flex;align-items:baseline;gap:12px;padding:4px 0;border-top:1px solid var(--line)}
.srow .sk{flex:1;min-width:0;color:var(--text)}.srow .sk b{font-weight:600}
.srow .sv{flex:none;color:var(--muted);font-size:14px;text-align:right}
.srow .sa{flex:none}
/* A room's title row: its name, its line, its scenes. */
.secline{flex:1 1 auto;min-width:0;display:flex;align-items:baseline;gap:4px 12px;flex-wrap:wrap}.secline h2{flex:none}
/* Door and motion chips in a room's title row, and the day one unfolds. */
.small.quiet{color:var(--quiet)}
/* 44px reach for the Coming up keys and swatches, the Feed's mode words and starters. */
.cu-key{position:relative}.cu-key::before{content:"";position:absolute;inset:-8px -6px}

/* House change, Oct 2026: scenes are one segmented control under the room's
   name (and the floor's), not loose words that read as headings. */
.secline{align-items:center;row-gap:8px}
.secline .secscenes,.secscenes{order:9;flex:1 1 100%;display:flex;flex-wrap:wrap;align-items:stretch;gap:2px;max-width:min(100%,calc(var(--n,4) * 104px));padding:2px;margin:0;border-radius:8px;background:color-mix(in oklab,var(--sunk) 70%,transparent);box-shadow:inset 0 0 0 1px var(--line);overflow:visible;-webkit-mask:none;mask:none}
.secscenes>:first-child,.secscenes>:last-child,.secline .secscenes>:first-child{margin:0}
/* The scenes on a line are equally wide, and one with a longer word takes what the others can spare before any goes to a second line. More than four take a second line rather than narrow columns: three to a line on a phone. A word is never broken. */
.secscenes.many{--scene-w:76px}
@media (max-width:639.98px){.secscenes.many{--scene-w:min(96px,calc(100%/3 - 2px))}}
.secscenes .wd,.secline .secscenes .wd{flex:1 0 var(--scene-w,var(--btn-h));min-width:min-content;min-height:var(--btn-h-sm);padding:0 8px;border-radius:8px;font:600 14px/1.15 var(--m-font);letter-spacing:0;color:var(--muted);text-decoration:none;white-space:normal;overflow-wrap:break-word;overflow:hidden;transition:background .25s var(--ease),color .25s var(--ease),box-shadow .25s var(--ease)}
@media (max-width:639.98px){.secscenes:not(.many) .wd{padding-inline:var(--sp-1)}}
.secscenes .wd::before{inset:-6px 0}
.secscenes .wd::after{display:none}
.secscenes .wd:hover{color:var(--text);background:color-mix(in oklab,var(--text) 5%,transparent)}
.secscenes .wd[aria-pressed="true"]{color:var(--text);text-decoration:none;background:var(--surface);box-shadow:0 1px 2px rgba(0,0,0,.25),inset 0 0 0 1px var(--line2)}
.flrow .flsc{flex:0 1 auto;width:min(100%,calc(var(--n,4) * 104px));padding:2px;margin-bottom:2px}
.flrow .flsc .wd{font-size:14px}
@media (max-width:639.98px){.secline .secscenes{max-width:100%}}
.secline .scset,.flrow .scset{order:9;flex:1 1 100%;align-self:stretch;padding:0}.flrow:has(>.scset){flex-wrap:wrap}
.secline .scrows,.flrow .scrows{width:min(100%,416px)}
/* Scenes sit beside the room's name where a line holds both, each scene at its least width, and under it otherwise. In a wide room the switch keeps its own end of the name's line; in a narrow one it shares that line and the scenes take the next. */
.sechead{container-type:inline-size}
.secrow{display:contents}
.secrow>.secscenes{flex:1 1 calc(var(--n,4) * var(--scene-least,88px))}.secrow>.secscenes.many{--scene-least:78px}
.secline:has(>.shtog)>.secrow>.secscenes{flex-basis:100%}
@container (min-width:640px){.secline:has(>.shtog){flex-wrap:nowrap;align-items:baseline}.secline:has(>.shtog)>.secrow{display:flex;flex:1 1 0;min-width:0;flex-wrap:wrap;align-items:center;gap:8px 12px}.secline:has(>.shtog)>.secrow>.secscenes{flex-basis:calc(var(--n,4) * var(--scene-least,88px))}.morph .secline>.shtog{align-self:baseline}}
/* A room's other things, as the smallest marks: faint while idle, a word while busy. */
.sleepask{flex-basis:100%;display:flex;align-items:center;gap:8px;margin:2px 16px 2px 0;padding:8px 8px 8px 12px;border-radius:8px;background:color-mix(in oklab,var(--indigo) 14%,transparent);box-shadow:inset 0 0 0 1px color-mix(in oklab,var(--indigo) 35%,transparent);color:var(--indigo);font:600 14px var(--m-font);animation:rise .3s var(--ease)}
.sleepask span{flex:1;min-width:0}
.sleepask .wd{min-height:var(--btn-h-sm);padding:0 12px;border-radius:8px;font:700 14px var(--m-font);color:var(--text);background:color-mix(in oklab,var(--indigo) 30%,transparent)}.sleepask .wd::after{display:none}
.lanes{gap:0}.lane+.lane::before{content:"";position:absolute;left:0;right:0;top:0;height:1px;background:color-mix(in oklab,var(--line) 70%,transparent);z-index:1}
.todorow{flex-wrap:wrap;align-items:flex-start;padding:12px 8px;transition:transform .2s var(--ease),opacity .4s ease}
.todorow .lx{flex:1;min-width:0;display:flex;flex-direction:column;gap:2px;padding-top:1px}
.todorow .lx .small{color:var(--quiet)}
.todorow.done .tdt{text-decoration:line-through;color:var(--quiet)}
.todorow.done{opacity:.35}
.todorow.open{background:color-mix(in oklab,var(--text) 3%,transparent);border-radius:12px}
.tdfix b{display:block;font:700 12px/1.4 var(--m-font);letter-spacing:.12em;text-transform:uppercase;color:var(--quiet);margin-bottom:2px}
.tdnote{color:var(--quiet);font-style:italic}
/* Edge to edge under the island (house change, Oct 2026): the page pads its
   own top by the safe area; the island strip (islandbar.js) cuts it off cleanly. */
.secscenes{position:relative}
.segthumb{position:absolute;top:var(--ty,2px);height:var(--th,calc(100% - 4px));left:var(--tx,0);width:var(--tw,0);border-radius:8px;background:var(--surface);box-shadow:0 1px 2px rgba(0,0,0,.25),inset 0 0 0 1px var(--line2);opacity:0;pointer-events:none;transition:left .42s cubic-bezier(.3,1.25,.5,1),width .42s cubic-bezier(.3,1.25,.5,1),top .42s cubic-bezier(.3,1.25,.5,1),height .42s cubic-bezier(.3,1.25,.5,1),opacity .2s ease}
.segthumb.on{opacity:1}
.secscenes .wd{position:relative;z-index:1}
.secscenes:has(.segthumb.on) .wd[aria-pressed="true"]{background:transparent!important;box-shadow:none!important}
/* How wide the page gets: --page-wide (1400px), six tile columns at the top end, the widest section Morph draws (Widest = 6); past that, quiet margins. */
/* Coming up, expanded (household, Oct 2026): no lens or reading line over the
   lanes; what is tapped is ringed and named in the header. */
.cu.exp .cu-lens,.cu.exp .cu-ph{display:none}
.cu-bar.sel{box-shadow:0 0 0 2px var(--bg),0 0 0 3.5px var(--c);z-index:2}
.cu-pin.sel .cu-dot{box-shadow:0 0 0 3px var(--bg),0 0 0 4.5px var(--text)}
.cu.exp .cu-bar,.cu.exp .cu-pin{cursor:pointer}
/* Expanded, "now" sits right of centre, so the last hours show beside the
   lane names instead of under them (household, Oct 2026). */
.cu.exp{--rp:clamp(200px,58%,620px)}
/* Inside brAIn's shell brAIn's header is the only header (house change, Oct 2026):
   no island strip, no safe-area padding under it, and the page never hands a
   drag on to the window behind it. */
.inshell .mpull{top:14px}
.inshell .scroll{overscroll-behavior:none;-webkit-overflow-scrolling:touch;touch-action:pan-y}
/* A header switch (options.header, and the dashboard's own toggles): one pill, amber while on; --btn-h-sm, --btn-h on touch. */
.morph .shtog{align-self:center;display:inline-flex;align-items:center;gap:var(--sp-2);margin-left:auto;flex-shrink:0;min-height:var(--btn-h-sm);padding:0 var(--sp-4);border:1px solid var(--line2);border-radius:999px;background:transparent;color:var(--muted);font-size:var(--fs-meta);font-weight:600;white-space:nowrap;cursor:pointer;position:relative;transition:background .2s ease,color .2s ease,border-color .2s ease}
.morph .shtog[aria-pressed="true"]{color:var(--amber);border-color:color-mix(in oklab,var(--amber) 55%,transparent);background:color-mix(in oklab,var(--amber) 16%,transparent)}
.morph .shtog:disabled{opacity:.45;cursor:default}
.morph .shtog::before{content:"";position:absolute;inset:-8px -4px}
@media (pointer:coarse),(max-width:639.98px){.morph .shtog{min-height:var(--btn-h)}}
.topsec:empty{display:none}
.inshell .toastline{min-height:30px}
/* No dead rows above the first card (house change, 3 Nov 2026: "so much
   blank space between the first card and the menu bar"). With greeting,
   story and ask off, the Now region holds only an empty section, yet as a
   flex child it still cost a full page gap; and the Edit-only line under
   brAIn's header carried a whole gap below it as well. */
.wrap>[data-region="top"]:has(>.topsec:empty:only-child){display:none}
.inshell .wrap>[data-region="bar"]:has(.toastline .bartoast:empty){margin-bottom:calc(var(--sp-3) - var(--section-gap))}
/* A row of chips (rooms, a chart's legend, a note's words) is a row of targets on touch: 40px, like every other chip (#786). */
@media (pointer:coarse),(max-width:639.98px){.morph .roomw,.morph .legend .wd,.morph .bnote .wd{min-height:var(--btn-h)}}
/* Every button is a 40px target on a phone, in both directions (the audit counts width too): a room's jump word, the sidebar button and a coming-up title were 26-30px. The height is taken from the margin, so the page's layout does not move. */
/* A scene segment and the Edit pencil are 40px tall under a finger (the pencil's extra height is borrowed back from its row). */
.morph .secline .secscenes .wd,.morph .secscenes .wd{min-height:var(--btn-h)}
@media (pointer:coarse),(max-width:639.98px){.morph .toastline .editq{min-height:var(--btn-h);min-width:var(--btn-h);margin-block:-4px;font-size:14px;opacity:1}.morph .bar>.editq{min-width:var(--btn-h);min-height:var(--btn-h);display:inline-flex;align-items:center;justify-content:center}}
/* Coming up's name stays a block on a phone: as a flex box (5.3.15) its text lost the ellipsis and was cut mid-word (#1126). The 40px is its line height. */
@media (pointer:coarse),(max-width:639.98px){.morph .roomw,.morph .menu{min-width:var(--btn-h);justify-content:center}.morph .cu-name.go{min-height:var(--btn-h);line-height:var(--btn-h);margin-block:-8px;display:block}}
/* Coming up's zoom and fold are 40px a side on a phone, centred where the smaller marks were drawn, so they sit as before and are not mis-hit for each other. */
/* With a mouse too: the bar's pencil was 13px wide and the zoom 25x22 at 1200 (#1307). */
.morph .bar>.editq{min-width:var(--btn-h);min-height:var(--btn-h);display:inline-flex;align-items:center;justify-content:center}
.morph .cu-zb{min-width:var(--btn-h);height:var(--btn-h);top:-2px;justify-content:center}.morph .cu-zb::before{content:none}.morph .cu-zb:not(.solo){right:40px}.morph .cu-fold{width:var(--btn-h);height:var(--btn-h);top:-2px}
.morph input:not([type=range]):not([type=checkbox]):not([type=radio]):not([type=color]),.morph textarea,.morph select{font-size:16px}
/* Offline is not a fault: the tile is drawn quiet, with a dashed edge and a faded icon, and says since when (#1825). */
.strip.offline{box-shadow:none!important;outline:1px dashed var(--line2);outline-offset:-1px;border-radius:inherit}.strip.offline .nv b{color:var(--muted)}
.box.offline{box-shadow:none!important;outline:1px dashed var(--line2);outline-offset:-1px}.box.offline .ttl{color:var(--muted)}
.strip.offline svg,.box.offline svg,.strip.old .sline>svg,.box.old .row svg{opacity:.55}
.strip.old .nv b,.box.old .ttl{color:var(--muted)}.box.old .big,.box.old .mid{color:var(--quiet)}.box.old>.because{min-height:18px}
[data-old]>*{opacity:.6}
`;
/* The 16px text floor, on every screen (a phone with a desktop-width page or a pointer that says it is fine still zooms): below it iOS zooms the page when a field takes focus (#677). Every field Morph draws, and the same floor handed to a card's own shadow root by morph-panel.js (FIELD_FLOOR). */
export const FIELD_FLOOR = 'input:not([type=range]):not([type=checkbox]):not([type=radio]):not([type=color]),textarea,select{font-size:16px!important}';
