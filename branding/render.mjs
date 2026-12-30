// Rasterise the BRUH Apps brand SVGs into every PNG this repo ships.
//
// The SVGs in branding/brain/ and branding/minecraft/ are the source of truth;
// every PNG below is derived, so regenerate rather than hand-edit. Run after
// changing any of them:
//
//   npm install playwright        # once
//   node branding/render.mjs
//
// Home Assistant wants PNGs in three places and they are not the same thing:
//
//   <addon>/icon.png, <addon>/logo.png     the add-on store entry
//   <addon>/custom_components/*/brand/     the integration page — HA 2026.3.0+
//                                          serves these itself and prefers them
//                                          over the CDN (the brands proxy API)
//   brands/custom_integrations/*/          what home-assistant/brands would have
//                                          served, kept in spec but unsubmittable
//
// The middle one is a `brand/` *folder*, not the bare custom_components/*/icon.png
// that used to sit there — HA reads the folder and has never read that file.
//
// The two brand sets are byte-identical and deliberately so: the sizes are the
// brands spec either way, and one drifting from the other would mean the logo a
// user sees depends on which route resolved first.
//
// Every square here comes from a *tile*, never from the bare gable. The gable
// alone is the family mark: it says BRUH and says nothing about which app you
// are looking at. Two add-ons shipping the same roof into the same sidebar are
// two add-ons nobody can tell apart — which is what the square lockups (roof,
// BR ligature, and the app's own caps) exist to prevent.
//
// The wide lockups sit on a dark plate rather than shipping transparent. The
// plain caps are ink on light grounds and paper on dark, and a PNG cannot switch
// with the theme — so it carries its own ground and reads the same in both.
import { chromium } from 'playwright';
import path from 'node:path';
import fs from 'node:fs';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const BRANDING = path.join(ROOT, 'branding');

const INK = '#0B1016';

const read = (file) => fs.readFileSync(path.join(BRANDING, file), 'utf8');

const APPS = [
	{
		name: 'brAIn',
		tile: 'brain/brain-tile-dark.svg',
		logo: 'brain/brain-logo-ondark.svg',
		squares: [
			['brain/icon.png', 256],
			['brain/custom_components/brain/brand/icon.png', 256],
			['brain/custom_components/brain/brand/icon@2x.png', 512],
			['brands/custom_integrations/brain/icon.png', 256],
			['brands/custom_integrations/brain/icon@2x.png', 512],
		],
		lockups: [
			['brain/logo.png', 512, 384],
			['brain/custom_components/brain/brand/logo.png', 341, 256],
			['brain/custom_components/brain/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/brain/logo.png', 341, 256],
			['brands/custom_integrations/brain/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'BRight',
		tile: 'bright/bright-tile-dark.svg',
		logo: 'bright/bright-logo-ondark.svg',
		squares: [
			['bright/icon.png', 256],
			['bright/custom_components/bright/brand/icon.png', 256],
			['bright/custom_components/bright/brand/icon@2x.png', 512],
			['brands/custom_integrations/bright/icon.png', 256],
			['brands/custom_integrations/bright/icon@2x.png', 512],
		],
		lockups: [
			['bright/logo.png', 512, 384],
			['bright/custom_components/bright/brand/logo.png', 341, 256],
			['bright/custom_components/bright/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/bright/logo.png', 341, 256],
			['brands/custom_integrations/bright/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'BRUH Minecraft',
		tile: 'minecraft/bruh-minecraft-tile-dark.svg',
		logo: 'minecraft/bruh-minecraft-logo-ondark.svg',
		squares: [
			['bruh-minecraft-server/icon.png', 256],
			['bruh-minecraft-server/custom_components/bruh_minecraft/brand/icon.png', 256],
			['bruh-minecraft-server/custom_components/bruh_minecraft/brand/icon@2x.png', 512],
			['brands/custom_integrations/bruh_minecraft/icon.png', 256],
			['brands/custom_integrations/bruh_minecraft/icon@2x.png', 512],
		],
		lockups: [
			['bruh-minecraft-server/logo.png', 512, 384],
			['bruh-minecraft-server/custom_components/bruh_minecraft/brand/logo.png', 341, 256],
			['bruh-minecraft-server/custom_components/bruh_minecraft/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/bruh_minecraft/logo.png', 341, 256],
			['brands/custom_integrations/bruh_minecraft/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'BRUH Print',
		tile: 'print/bruh-print-tile-dark.svg',
		logo: 'print/bruh-print-logo-ondark.svg',
		squares: [
			['bruh-print/icon.png', 256],
			['bruh-print/custom_components/bruh_print/brand/icon.png', 256],
			['bruh-print/custom_components/bruh_print/brand/icon@2x.png', 512],
			['brands/custom_integrations/bruh_print/icon.png', 256],
			['brands/custom_integrations/bruh_print/icon@2x.png', 512],
		],
		lockups: [
			['bruh-print/logo.png', 512, 384],
			['bruh-print/custom_components/bruh_print/brand/logo.png', 341, 256],
			['bruh-print/custom_components/bruh_print/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/bruh_print/logo.png', 341, 256],
			['brands/custom_integrations/bruh_print/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'BRUH Bambu Studio',
		tile: 'bambu/bruh-bambu-tile-dark.svg',
		logo: 'bambu/bruh-bambu-logo-ondark.svg',
		squares: [
			['bruh-bambu-studio/icon.png', 256],
			['bruh-bambu-studio/custom_components/bruh_bambu/brand/icon.png', 256],
			['bruh-bambu-studio/custom_components/bruh_bambu/brand/icon@2x.png', 512],
			['brands/custom_integrations/bruh_bambu/icon.png', 256],
			['brands/custom_integrations/bruh_bambu/icon@2x.png', 512],
		],
		lockups: [
			['bruh-bambu-studio/logo.png', 512, 384],
			['bruh-bambu-studio/custom_components/bruh_bambu/brand/logo.png', 341, 256],
			['bruh-bambu-studio/custom_components/bruh_bambu/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/bruh_bambu/logo.png', 341, 256],
			['brands/custom_integrations/bruh_bambu/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'Morph',
		tile: 'morph/morph-tile-dark.svg',
		logo: 'morph/morph-logo-ondark.svg',
		squares: [
			['morph/icon.png', 256],
			['morph/custom_components/morph/brand/icon.png', 256],
			['morph/custom_components/morph/brand/icon@2x.png', 512],
			['brands/custom_integrations/morph/icon.png', 256],
			['brands/custom_integrations/morph/icon@2x.png', 512],
		],
		lockups: [
			['morph/logo.png', 512, 384],
			['morph/custom_components/morph/brand/logo.png', 341, 256],
			['morph/custom_components/morph/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/morph/logo.png', 341, 256],
			['brands/custom_integrations/morph/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'BRUH Garden',
		tile: 'garden/bruh-garden-tile-dark.svg',
		logo: 'garden/bruh-garden-logo-ondark.svg',
		squares: [
			['bruh-garden/icon.png', 256],
			['bruh-garden/custom_components/bruh_garden/brand/icon.png', 256],
			['bruh-garden/custom_components/bruh_garden/brand/icon@2x.png', 512],
			['brands/custom_integrations/bruh_garden/icon.png', 256],
			['brands/custom_integrations/bruh_garden/icon@2x.png', 512],
		],
		lockups: [
			['bruh-garden/logo.png', 512, 384],
			['bruh-garden/custom_components/bruh_garden/brand/logo.png', 341, 256],
			['bruh-garden/custom_components/bruh_garden/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/bruh_garden/logo.png', 341, 256],
			['brands/custom_integrations/bruh_garden/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'BRUH Task Manager',
		tile: 'taskmanager/bruh-task-manager-tile-dark.svg',
		logo: 'taskmanager/bruh-task-manager-logo-ondark.svg',
		squares: [
			['bruh-task-manager/icon.png', 256],
			['bruh-task-manager/custom_components/bruh_task_manager/brand/icon.png', 256],
			['bruh-task-manager/custom_components/bruh_task_manager/brand/icon@2x.png', 512],
			['brands/custom_integrations/bruh_task_manager/icon.png', 256],
			['brands/custom_integrations/bruh_task_manager/icon@2x.png', 512],
		],
		lockups: [
			['bruh-task-manager/logo.png', 512, 384],
			['bruh-task-manager/custom_components/bruh_task_manager/brand/logo.png', 341, 256],
			['bruh-task-manager/custom_components/bruh_task_manager/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/bruh_task_manager/logo.png', 341, 256],
			['brands/custom_integrations/bruh_task_manager/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'BRUH Twinkly',
		tile: 'twinkly/bruh-twinkly-tile-dark.svg',
		logo: 'twinkly/bruh-twinkly-logo-ondark.svg',
		squares: [
			['bruh-twinkly/icon.png', 256],
			['bruh-twinkly/custom_components/bruh_twinkly/brand/icon.png', 256],
			['bruh-twinkly/custom_components/bruh_twinkly/brand/icon@2x.png', 512],
			['brands/custom_integrations/bruh_twinkly/icon.png', 256],
			['brands/custom_integrations/bruh_twinkly/icon@2x.png', 512],
		],
		lockups: [
			['bruh-twinkly/logo.png', 512, 384],
			['bruh-twinkly/custom_components/bruh_twinkly/brand/logo.png', 341, 256],
			['bruh-twinkly/custom_components/bruh_twinkly/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/bruh_twinkly/logo.png', 341, 256],
			['brands/custom_integrations/bruh_twinkly/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'BRUH Photos',
		tile: 'photos/bruh-photos-tile-dark.svg',
		logo: 'photos/bruh-photos-logo-ondark.svg',
		squares: [
			['bruh-photos/icon.png', 256],
			['bruh-photos/custom_components/bruh_photos/brand/icon.png', 256],
			['bruh-photos/custom_components/bruh_photos/brand/icon@2x.png', 512],
			['brands/custom_integrations/bruh_photos/icon.png', 256],
			['brands/custom_integrations/bruh_photos/icon@2x.png', 512],
		],
		lockups: [
			['bruh-photos/logo.png', 512, 384],
			['bruh-photos/custom_components/bruh_photos/brand/logo.png', 341, 256],
			['bruh-photos/custom_components/bruh_photos/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/bruh_photos/logo.png', 341, 256],
			['brands/custom_integrations/bruh_photos/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'BRUH Cast',
		tile: 'cast/bruh-cast-tile-dark.svg',
		logo: 'cast/bruh-cast-logo-ondark.svg',
		squares: [
			['bruh-cast/icon.png', 256],
			['bruh-cast/custom_components/bruh_cast/brand/icon.png', 256],
			['bruh-cast/custom_components/bruh_cast/brand/icon@2x.png', 512],
			['brands/custom_integrations/bruh_cast/icon.png', 256],
			['brands/custom_integrations/bruh_cast/icon@2x.png', 512],
		],
		lockups: [
			['bruh-cast/logo.png', 512, 384],
			['bruh-cast/custom_components/bruh_cast/brand/logo.png', 341, 256],
			['bruh-cast/custom_components/bruh_cast/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/bruh_cast/logo.png', 341, 256],
			['brands/custom_integrations/bruh_cast/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'Boxes',
		tile: 'boxes/boxes-tile-dark.svg',
		logo: 'boxes/boxes-logo-ondark.svg',
		squares: [
			['boxes/icon.png', 256],
			['boxes/custom_components/boxes/brand/icon.png', 256],
			['boxes/custom_components/boxes/brand/icon@2x.png', 512],
			['brands/custom_integrations/boxes/icon.png', 256],
			['brands/custom_integrations/boxes/icon@2x.png', 512],
		],
		lockups: [
			['boxes/logo.png', 512, 384],
			['boxes/custom_components/boxes/brand/logo.png', 341, 256],
			['boxes/custom_components/boxes/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/boxes/logo.png', 341, 256],
			['brands/custom_integrations/boxes/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'BRUH Books',
		tile: 'books/bruh-books-tile-dark.svg',
		logo: 'books/bruh-books-logo-ondark.svg',
		squares: [['bruh-books/icon.png', 256]],
		lockups: [['bruh-books/logo.png', 512, 384]],
	},
	{
		name: 'BRUH Cooking',
		tile: 'cooking/bruh-cooking-tile-dark.svg',
		logo: 'cooking/bruh-cooking-logo-ondark.svg',
		squares: [
			['bruh-cooking/icon.png', 256],
			['bruh-cooking/custom_components/bruh_cooking/brand/icon.png', 256],
			['bruh-cooking/custom_components/bruh_cooking/brand/icon@2x.png', 512],
			['brands/custom_integrations/bruh_cooking/icon.png', 256],
			['brands/custom_integrations/bruh_cooking/icon@2x.png', 512],
		],
		lockups: [
			['bruh-cooking/logo.png', 512, 384],
			['bruh-cooking/custom_components/bruh_cooking/brand/logo.png', 341, 256],
			['bruh-cooking/custom_components/bruh_cooking/brand/logo@2x.png', 682, 512],
			['brands/custom_integrations/bruh_cooking/logo.png', 341, 256],
			['brands/custom_integrations/bruh_cooking/logo@2x.png', 682, 512],
		],
	},
	{
		name: 'BRUH Browser',
		tile: 'browser/bruh-browser-tile-dark.svg',
		logo: 'browser/bruh-browser-logo-ondark.svg',
		// No integration, so no brand/ folder: the add-on store's two marks only.
		squares: [['bruh-browser/icon.png', 256]],
		lockups: [['bruh-browser/logo.png', 512, 384]],
	},
];

const browser = await chromium.launch(
	process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH } : {}
);
const page = await browser.newPage({ deviceScaleFactor: 1 });

const shoot = async (html, w, h, out) => {
	await page.setViewportSize({ width: w, height: h });
	await page.setContent(
		`<!doctype html><meta charset="utf-8">
     <style>html,body{margin:0;padding:0;background:transparent}
       #s{width:${w}px;height:${h}px;display:flex;align-items:center;justify-content:center}
       svg{display:block}</style>
     <div id="s">${html}</div>`,
		{ waitUntil: 'load' }
	);
	const file = path.join(ROOT, out);
	fs.mkdirSync(path.dirname(file), { recursive: true });
	await page.locator('#s').screenshot({ path: file, omitBackground: true });
	console.log(`  ${out.padEnd(52)} ${w}x${h}`);
};

// BRAND_ONLY="BRUH Bambu Studio" renders one app and leaves every other PNG
// byte-for-byte as it is.
const ONLY = process.env.BRAND_ONLY;
for (const app of APPS) {
	if (ONLY && app.name !== ONLY) continue;
	console.log(`\n${app.name}`);

	// Tiles rasterise as-is: they already carry their own ground and radius.
	for (const [out, size] of app.squares) {
		const svg = read(app.tile).replace('<svg ', `<svg width="${size}" height="${size}" `);
		await shoot(svg, size, size, out);
	}

	// Lockups: the on-dark mark centred on a plate, with the brand's own
	// clear-space rule (68u at master width, ≈13.7% a side).
	//
	// The plate is 4:3, not the old family's 640×200. These marks are near
	// enough square that a 3.2:1 banner would sit one in a puddle of empty
	// plate, or crop it if fitted by width. The SVG keeps its viewBox and fills
	// the padded box; preserveAspectRatio defaults to "meet", so it scales to
	// fit and can never crop.
	//
	// The add-on store plate and the brands plate are the same 4:3 drawing at
	// two different sizes, and the second is not a free choice: brands caps the
	// *shortest* side of a logo at 256 (512 hDPI), so a 4:3 plate is 341×256 and
	// 682×512 there — 512×384 fails `scripts/validate.sh` in that repo on height
	// alone. The store has no such rule, so it keeps the larger plate. Padding is
	// a fraction of the width, so both sizes are the same drawing.
	for (const [out, w, h] of app.lockups) {
		const svg = read(app.logo).replace('<svg ', '<svg style="width:100%;height:100%" ');
		const pad = Math.round(w * 0.137);
		const plate = `<div style="width:${w}px;height:${h}px;background:${INK};
      border-radius:${Math.round(h * 0.1)}px;box-sizing:border-box;
      padding:${pad}px;display:flex;align-items:center;
      justify-content:center">${svg}</div>`;
		await shoot(plate, w, h, out);
	}
}

await browser.close();
console.log('\ndone — all PNGs regenerated from branding/');
