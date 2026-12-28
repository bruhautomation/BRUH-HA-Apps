#!/usr/bin/env node
/**
 * The ingress port: everything Home Assistant reaches this add-on through.
 *
 * The Supervisor's ingress proxy strips `/api/hassio_ingress/<token>` before
 * forwarding, and the app was built to live under exactly that prefix (see
 * prepare-base.mjs), so each request has the prefix put back before it is
 * handed to Next on loopback. A request that already carries it (a redirect
 * Next issued itself) is passed through unchanged.
 *
 * The same port answers the `bruh_garden` integration in Home Assistant Core,
 * which calls `/api/ha/*` with a bearer token the app checks. Nothing here is
 * published to the LAN: `ports:` in config.yaml is empty.
 *
 * It is on the Supervisor's network though, with every other app in the house,
 * and none of those signed in. So the ingress proxy and this container may do
 * anything, another app may only read (brAIn photographs the screens), and
 * nobody else is answered. The screens read through POST /api/db, which writes
 * too, so a reader's body has to say it is a select.
 *
 * Plain node:http, no dependencies: a proxy is the one part of an add-on that
 * must keep working when everything above it is wrong.
 */

import http from 'node:http';
import net from 'node:net';

const LISTEN = Number(process.env.GARDEN_PORT || 8101);
const UPSTREAM = Number(process.env.GARDEN_APP_PORT || 3000);
export const BASE = process.env.GARDEN_BASE_PATH || '';

const HOP = new Set([
  'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization',
  'te', 'trailer', 'transfer-encoding', 'upgrade',
]);

const INGRESS_PROXY = '172.30.32.2';
const APPS_NETWORK = new net.BlockList();
APPS_NETWORK.addSubnet('172.30.32.0', 23, 'ipv4');
/** More than any select the screens send. */
const MAX_READ_BODY = 256 * 1024;

/**
 * Who is asking, by the connection's own address and never a header:
 * 'full' (ingress, or this container), 'reader' (another app) or null.
 */
export function callerOf(address) {
  const ip = (address || '').replace(/^::ffff:/i, '');
  if (ip === INGRESS_PROXY || ip === '::1' || ip.startsWith('127.')) return 'full';
  return net.isIPv4(ip) && APPS_NETWORK.check(ip, 'ipv4') ? 'reader' : null;
}

/** What a reader may send: 'yes', 'select' (only with such a body) or 'no'. */
export function readerMay(method, path) {
  if (method === 'GET' || method === 'HEAD') return 'yes';
  return method === 'POST' && path === '/api/db' ? 'select' : 'no';
}

/** The path Next expects for the one the Supervisor forwarded. */
export function upstreamPath(url, base = BASE) {
  const raw = url || '/';
  if (!raw.startsWith('/') || raw.startsWith('//')) return null;
  if (!base) return raw;
  if (raw === base || raw.startsWith(base + '/') || raw.startsWith(base + '?')) return raw;
  return base + raw;
}

export function createGateway({
  base = BASE, upstream = UPSTREAM, who = (req) => callerOf(req.socket.remoteAddress),
} = {}) {
  const server = http.createServer((req, res) => {
    const target = upstreamPath(req.url, base);
    if (target === null) {
      res.writeHead(400, { 'content-type': 'text/plain' });
      res.end('bad request path');
      return;
    }
    // Resolved first: `/api/ha/../db` is /api/db by the time the app routes it.
    const path = new URL('http://app' + target.slice(base.length)).pathname;
    const open = path === '/api/health' || /^\/api\/ha\/[a-z-]+$/.test(path);
    const caller = who(req);
    const may = open || caller === 'full' ? 'yes'
      : caller === 'reader' ? readerMay(req.method, path) : 'no';
    if (may === 'no') {
      refuse(req, res);
      return;
    }
    if (may === 'select') {
      readSelect(req, (body) => {
        if (body === null) refuse(req, res);
        else forward(req, res, target, body);
      });
      return;
    }
    forward(req, res, target);
  });

  function forward(req, res, target, body) {
    const headers = {};
    for (const [k, v] of Object.entries(req.headers)) {
      if (!HOP.has(k.toLowerCase())) headers[k] = v;
    }
    if (body) headers['content-length'] = body.length;
    headers.host = `127.0.0.1:${upstream}`;
    const up = http.request(
      { host: '127.0.0.1', port: upstream, method: req.method, path: target, headers },
      (upRes) => {
        const out = {};
        for (const [k, v] of Object.entries(upRes.headers)) {
          if (!HOP.has(k.toLowerCase())) out[k] = v;
        }
        res.writeHead(upRes.statusCode || 502, out);
        upRes.pipe(res);
      }
    );
    up.on('error', (e) => {
      if (res.headersSent) {
        res.destroy(e);
        return;
      }
      res.writeHead(502, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ ok: false, error: `BRUH Garden is not answering: ${e.message}` }));
    });
    // A screen that closed half way must not leave the app's answer waiting.
    res.on('close', () => up.destroy());
    if (body) up.end(body);
    else req.pipe(up);
  }
  return server;
}

function refuse(req, res) {
  req.resume();
  res.writeHead(403, { 'content-type': 'application/json' });
  res.end(JSON.stringify({ ok: false, error: "Open BRUH Garden from Home Assistant's sidebar." }));
}

/** The body, if it is a select small enough to have come from a screen. */
function readSelect(req, done) {
  const parts = [];
  let size = 0;
  let over = false;
  req.on('data', (part) => {
    size += part.length;
    if (size > MAX_READ_BODY) over = true;
    else parts.push(part);
  });
  req.on('error', () => done(null));
  req.on('end', () => {
    if (over) return done(null);
    const body = Buffer.concat(parts);
    try {
      return done(JSON.parse(body.toString('utf8'))?.action === 'select' ? body : null);
    } catch {
      return done(null);
    }
  });
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const server = createGateway();
  server.listen(LISTEN, '0.0.0.0', () => {
    console.log(`BRUH Garden gateway listening on 0.0.0.0:${LISTEN}, app at ${BASE || '/'}`);
  });
  server.on('error', (e) => {
    console.error(`BRUH Garden gateway could not listen on ${LISTEN}: ${e.message}`);
    process.exit(1);
  });
}
