/* BRight panel: what the Library's tracks are. Names, places and lengths,
   which tracks are one song twice, which are short clips, and how many of
   each there are. Library, Shows and Party all ask here, so they never
   disagree. Reads track rows (`/api/library`) and nothing on the page;
   index.html loads it before app.js. */
window.brightSongs = (function () {
  "use strict";

  // Which of the listed folders a track lives in, and where inside it: the
  // longest folder that contains the file, then the way down from there.
  function folderOf(track, folders) {
    let best = null;
    for (const folder of folders) {
      const base = folder.path.replace(/\/$/, "") + "/";
      if (String(track.file).startsWith(base) &&
          (!best || base.length > best.length)) best = base;
    }
    return best;
  }
  function trackPlace(track, folders) {
    const base = folderOf(track, folders);
    const parts = String(track.file).split("/");
    parts.pop();
    if (!base) return parts.pop() || "?";
    const inside = String(track.file).slice(base.length).split("/");
    inside.pop();
    const top = base.split("/").filter(Boolean).pop() || "/";
    return [top].concat(inside).join(" / ");
  }

  // What a song is called on screen: the file's own title tag (with the
  // artist) when it has one, otherwise the file name with its underscores
  // read as spaces. The raw name stays on the row's `title` for anyone who
  // needs to find the file.
  function displayName(track) {
    const s = track.summary || {};
    if (s.title) {
      const artist = s.artist && !s.title.toLowerCase().includes(
        s.artist.toLowerCase()) ? s.artist + " – " : "";
      return artist + s.title;
    }
    return String(track.name).replace(/_+/g, " ").trim() || track.name;
  }

  // A length as a person reads it on a player: 3:41, or 1:02:05.
  function clock(seconds) {
    const total = Math.round(seconds);
    const h = Math.floor(total / 3600);
    const m = Math.floor(total / 60) % 60;
    const s = String(total % 60).padStart(2, "0");
    return h ? h + ":" + String(m).padStart(2, "0") + ":" + s : m + ":" + s;
  }

  // Tracks that are clearly the same song under two files, decided from
  // what the files say about themselves and what the analysis measured.
  // Two tracks are marked when
  //   * their artist and title tags both match (letters and digits only,
  //     any case), or
  //   * either has no such tags, and they are the same length to a quarter
  //     of a second (two encodes of one recording differ by hundredths),
  //     the same tempo to half a percent, and heard with the same number of
  //     sections and drops — tempo and length alone are not enough: real
  //     libraries bunch at 120 and 128 bpm and at three to four minutes; or
  //   * neither has such tags, their file names are the same once tidied,
  //     and the analyzer heard the same tempo (within 1.5%). This is the
  //     short clip of a song kept beside the full song in another folder:
  //     a clip is cut from the recording, so it keeps the tempo and loses
  //     the length. A shared name alone is not enough ("01 Intro" is in
  //     every album); a shared name at a different tempo is another song.
  // The library already merges byte-identical files. Returns hash -> the
  // track it matches.
  function findCopies(tracks) {
    const result = new Map();
    const mark = (a, b) => {
      if (a.hash === b.hash) return;
      if (!result.has(a.hash)) result.set(a.hash, b);
      if (!result.has(b.hash)) result.set(b.hash, a);
    };
    const norm = (text) => String(text).normalize("NFKC").toLowerCase()
      .replace(/[^\p{L}\p{M}\p{N}]+/gu, "");
    const tagKey = (t) => {
      const m = t.summary || {};
      const artist = m.artist ? norm(m.artist) : "";
      const title = m.title ? norm(m.title) : "";
      return artist && title ? artist + "|" + title : "";
    };
    const tagged = new Map();
    for (const t of tracks) {
      const key = tagKey(t);
      if (!key) continue;
      if (tagged.has(key)) mark(tagged.get(key), t); else tagged.set(key, t);
    }
    const timed = tracks.filter((t) => t.summary && t.summary.duration
      && t.summary.bpm).sort((a, b) => a.summary.duration - b.summary.duration);
    for (let i = 0; i < timed.length; i++) {
      for (let j = i + 1; j < timed.length; j++) {
        const x = timed[i].summary;
        const y = timed[j].summary;
        if (y.duration - x.duration > 0.25) break;
        if (tagKey(timed[i]) && tagKey(timed[j])) continue;
        if (Math.abs(x.bpm / y.bpm - 1) < 0.005 &&
            x.sections === y.sections && x.drops === y.drops) {
          mark(timed[i], timed[j]);
        }
      }
    }
    const named = new Map();
    for (const t of timed) {
      if (tagKey(t)) continue;
      const key = norm(t.name);
      if (!key) continue;
      if (!named.has(key)) named.set(key, []);
      named.get(key).push(t);
    }
    for (const group of named.values()) {
      for (let i = 0; i < group.length; i++) {
        for (let j = i + 1; j < group.length; j++) {
          if (Math.abs(group[i].summary.bpm / group[j].summary.bpm - 1) < 0.015) {
            mark(group[i], group[j]);
          }
        }
      }
    }
    // A cut of a song kept under the song's bare title ("animals" beside
    // "Artist - Animals"), tagged or not.
    for (const [clipHash, full] of findNamedCuts(tracks)) {
      mark(tracks.find((t) => t.hash === clipHash), full);
    }
    // Last, so the tag and name matches above keep the pairs they found: a
    // clip heard to be a stretch of one full song, whatever its name.
    for (const [clipHash, full] of findClipSources(tracks)) {
      mark(tracks.find((t) => t.hash === clipHash), full);
    }
    return result;
  }

  // A short cut of a song (a drop, kept in a folder of its own) named by
  // the song's title alone, beside the full song named "Artist - Title" or
  // tagged with that title. Every name a track goes by is tidied (any case,
  // letters and digits only): its file name and its title tag, each also
  // less an "Artist - " prefix, less its artist tag, and less a bracketed
  // part ("(Some Mix)", "[Edit]"). A cut matches a full song when it is
  // under 80% of the song's length, one of its names is one of the song's
  // names (or one letter off, for names of six letters or more), and the
  // tempo agrees within 1.5% (or is heard at double or half, which a beat
  // tracker does on a short cut). A name with its brackets kept is tried
  // first, so a cut that says which mix it is pairs with that mix; two
  // tracks whose brackets both name a mix and name different ones are two
  // mixes and never paired. Two tracks that both name an artist (a tag, or
  // an "Artist - " file name; a "ft. Someone" part is not the artist) and
  // name different ones are never paired: "Home" by one artist is not a
  // cut of "Home" by another. A cut that matches two songs matches
  // neither, so two songs are never merged on a guess.
  // Returns cut hash -> the full track.
  function findNamedCuts(tracks) {
    const norm = (text) => String(text || "").normalize("NFKC").toLowerCase()
      .replace(/[^\p{L}\p{M}\p{N}]+/gu, "");
    const BRACKETS = /\s*[([][^()[\]]*[)\]]/g;
    const DASH = /\s+[-\u2013\u2014]\s+/;
    const words = (text) => String(text || "").replace(/_+/g, " ").trim();
    // The names a track goes by, with its brackets (`full`) and without
    // (`bare`, which holds `full` too).
    const namesOf = (t) => {
      const m = t.summary || {};
      const raw = [];
      for (const name of [words(t.name), words(m.title)]) {
        if (!name) continue;
        raw.push(name);
        const dash = name.split(DASH);
        if (dash.length > 1) raw.push(dash.slice(1).join(" "));
        if (m.artist) {
          const artist = norm(m.artist);
          const bare = norm(name);
          if (artist && bare.startsWith(artist)) raw.push(bare.slice(artist.length));
        }
      }
      const keep = (list) => new Set(list.map(norm).filter((k) => k.length >= 3));
      const full = keep(raw);
      const bare = keep(raw.concat(raw.map((n) => String(n).replace(BRACKETS, ""))));
      return { full, bare };
    };
    // What its brackets say ("somemix"), or empty.
    const mixOf = (t) => {
      const m = t.summary || {};
      const found = (words(t.name) + " " + words(m.title)).match(BRACKETS) || [];
      return new Set(found.map(norm).filter(Boolean));
    };
    // Who a track is by: its artist tag, or else the "Artist - " part of
    // its file name, less any "ft. Someone". Empty when it says neither.
    const artistOf = (t) => {
      const m = t.summary || {};
      const lead = (text) => norm(String(text).split(
        /\s+(?:ft\.?|feat\.?|featuring)\s+/i)[0]);
      if (m.artist) return lead(m.artist);
      const dash = words(t.name).split(DASH);
      return dash.length > 1 ? lead(dash[0]) : "";
    };
    const oneOff = (a, b) => {
      if (Math.abs(a.length - b.length) > 1 || Math.min(a.length, b.length) < 6) {
        return false;
      }
      let i = 0;
      let j = 0;
      let edits = 0;
      while (i < a.length && j < b.length) {
        if (a[i] === b[j]) { i += 1; j += 1; continue; }
        edits += 1;
        if (edits > 1) return false;
        if (a.length > b.length) i += 1;
        else if (b.length > a.length) j += 1;
        else if (a[i] === b[j + 1] && a[i + 1] === b[j]) { i += 2; j += 2; }
        else { i += 1; j += 1; }
      }
      return edits + (a.length - i) + (b.length - j) <= 1;
    };
    const sameTempo = (x, y) => [1, 2, 0.5].some((k) =>
      Math.abs((x * k) / y - 1) < 0.015);
    const heard = tracks.filter((t) => t.summary && t.summary.duration &&
      t.summary.bpm).map((t) => ({ t, names: namesOf(t), by: artistOf(t),
                                     mix: mixOf(t) }));
    const shared = (a, b) => {
      for (const x of a) for (const y of b) if (x === y || oneOff(x, y)) return true;
      return false;
    };
    const result = new Map();
    for (const cut of heard) {
      const fits = heard.filter((full) => {
        const c = cut.t.summary;
        const f = full.t.summary;
        if (full === cut || c.duration >= f.duration * 0.8) return false;
        if (!sameTempo(c.bpm, f.bpm)) return false;
        // Two artists are two songs, whatever the title.
        if (cut.by && full.by && cut.by !== full.by) return false;
        // Two named mixes that differ are two recordings.
        if (cut.mix.size && full.mix.size &&
            !Array.from(cut.mix).some((m) => full.mix.has(m))) return false;
        return true;
      });
      let found = fits.filter((full) => shared(cut.names.full, full.names.full));
      if (!found.length) {
        found = fits.filter((full) => shared(cut.names.bare, full.names.bare));
      }
      if (found.length === 1) result.set(cut.t.hash, found[0].t);
    }
    return result;
  }

  // A clip cut from a song that is also in the library, found from what
  // the analysis heard rather than from either file's name: the clip is
  // shorter, at the same tempo (within 1%) and in the same key, and its
  // chord run, less the first and last chord (a cut lands mid-chord), is a
  // stretch of the full song's chord run. Four chords or more must match,
  // so a loop of two chords at 120 bpm is not "a clip of" every other one.
  // Returns clip hash -> the full track.
  const CLIP_CHORDS = 4;
  function findClipSources(tracks) {
    const result = new Map();
    const heard = tracks.filter((t) => t.summary && t.summary.duration &&
      t.summary.bpm && t.summary.progression)
      .map((t) => ({ t, chords: t.summary.progression.split(" ") }));
    for (const clip of heard) {
      const inner = clip.chords.slice(1, -1);
      if (inner.length < CLIP_CHORDS) continue;
      const wanted = " " + inner.join(" ") + " ";
      const found = [];
      for (const full of heard) {
        const c = clip.t.summary;
        const f = full.t.summary;
        if (full === clip || c.duration >= f.duration * 0.8) continue;
        if (Math.abs(c.bpm / f.bpm - 1) > 0.01) continue;
        if ((c.key || f.key) && c.key !== f.key) continue;
        if (!(" " + full.chords.join(" ") + " ").includes(wanted)) continue;
        found.push(full);
      }
      // Two songs that both hold the run is "cannot tell", not a guess.
      if (found.length === 1) result.set(clip.t.hash, found[0].t);
    }
    return result;
  }

  // What a row says about its twin, so the two rows of a pair read
  // differently: which one is the short clip and which the full song,
  // with the other one's length and folder, never only its name (the two
  // usually share it). `folders` is the library's list when the caller
  // has it; without it the twin's own folder name is used.
  function copyNote(track, twin, folders) {
    const where = trackPlace(twin, folders || []);
    const mine = (track.summary || {}).duration;
    const theirs = (twin.summary || {}).duration;
    if (mine && theirs && mine < theirs * 0.8) {
      const same = displayName(twin) === displayName(track);
      return "Likely a clip of " + (same ? "the full song" :
        "\u201c" + displayName(twin) + "\u201d") + " in " + where +
        " (" + clock(theirs) + ")";
    }
    if (mine && theirs && theirs < mine * 0.8) {
      return "Full song · a " + clock(theirs) + " clip of it is in " + where;
    }
    const same = displayName(twin) === displayName(track);
    return "Likely the same song as " +
      (same ? "the one in " + where : displayName(twin) + " in " + where);
  }

  // Short clips (a drop cut out of a song, kept in a folder of its own)
  // listed apart from the full songs, on Library, Shows and Party alike:
  // in one alphabetical list a clip and its full song read as the same row
  // twice. Decided from what the analysis measured and where the file is,
  // never from its name alone: a track is a clip when it is shorter than
  // CLIP_MAX_S, when it sits in a folder where most analyzed tracks are,
  // or when `findCopies` pairs it with a song it is a short cut of. A
  // track with no measured length is a song.
  const CLIP_MAX_S = 90;
  function findClips(tracks) {
    const dirOf = (t) => String(t.file).replace(/\/[^/]*$/, "");
    const short = (t) => {
      const d = (t.summary || {}).duration;
      return Boolean(d) && d < CLIP_MAX_S;
    };
    const perDir = new Map();
    for (const t of tracks) {
      if (!(t.summary || {}).duration) continue;
      const tally = perDir.get(dirOf(t)) || { all: 0, short: 0 };
      tally.all += 1;
      if (short(t)) tally.short += 1;
      perDir.set(dirOf(t), tally);
    }
    const clipDirs = new Set(Array.from(perDir.entries())
      .filter(([, n]) => n.all > 1 && n.short * 2 > n.all).map(([dir]) => dir));
    // A track found to be a cut of a longer one in the library is a clip
    // at any length: listed twice it is the same song twice.
    const cutOf = (t) => {
      const twin = copies.get(t.hash);
      const d = (t.summary || {}).duration;
      const full = twin && (twin.summary || {}).duration;
      return Boolean(d && full && d < full * 0.8);
    };
    const copies = findCopies(tracks);
    return new Set(tracks.filter((t) => short(t) || cutOf(t) ||
      ((t.summary || {}).duration && clipDirs.has(dirOf(t)))).map((t) => t.hash));
  }

  // What "songs" and "short clips" mean on Library, Shows and Party: one
  // count, from the Library's whole list, so the three tabs add up. A
  // short clip is `findClips`; every other track is a song, analyzed or
  // not (a track not analyzed yet has no measured length, so it is a song
  // until it has one). A library of nothing but clips has no songs to set
  // them apart from, so its clips are its songs.
  function countSongs(allTracks) {
    const analyzed = allTracks.filter((t) => t.analyzed);
    let clips = findClips(analyzed);
    if (clips.size >= analyzed.length) clips = new Set();
    const songs = allTracks.filter((t) => !clips.has(t.hash));
    return {
      clips,
      songs: songs.length,
      waiting: songs.filter((t) => !t.analyzed).length,
      playable: songs.filter((t) => t.analyzed).map((t) => t.hash),
    };
  }
  const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
  // "8 songs and 3 short clips", or only the one there is any of.
  function songWords(count) {
    const clips = count.clips.size
      ? plural(count.clips.size, "short clip", "short clips") : "";
    return count.songs || !clips
      ? plural(count.songs, "song", "songs") + (clips ? " and " + clips : "")
      : clips;
  }
  // The songs the Library lists that a tab built from analyzed tracks
  // cannot.
  function waitingWords(count) {
    return count.waiting ? plural(count.waiting, "song", "songs") +
      " not analyzed yet" : "";
  }

  // What an older analysis does to a show, worded once for Library, Shows
  // and Party. The beat is what version 7 of the analysis put right: look
  // at this sentence when raising `ANALYSIS_VERSION` for something else.
  function olderWords(which, one) {
    return which + (one ? " was" : " were") + " analyzed by an earlier " +
      "version of BRight, so " + (one ? "its" : "their") +
      " lights can lose the beat partway.";
  }

  // A track's line in the Library: its length, tempo and what was heard.
  function trackSummary(track) {
    if (!track.analyzed) return "Not analyzed yet";
    const s = track.summary || {};
    // An older analysis is not marked here: the note above the list says
    // once which tracks have one and what analyzing them again adds.
    return (s.duration ? clock(s.duration) + " · " : "") +
      (s.bpm ? Math.round(s.bpm) + " BPM" : "?") +
      " · " + plural(s.sections || 0, "section", "sections") +
      // "0 drops" read as a fact about the song; it is what the detector
      // heard, and a show built on it has no drop moments to check.
      " · " + (s.drops ? plural(s.drops, "drop", "drops")
        : "no drops found, so its show marks none") +
      (s.chords ? " · " + plural(s.chords, "chord change", "chord changes") : "") +
      (s.lyrics ? " · lyrics ✓" : "");
  }

  // What Analyze does with this library: new tracks, older analyses
  // heard again, or both (`analyze_folders` always does both).
  function analyzeLabel(tracks) {
    const waiting = tracks.some((t) => !t.analyzed);
    const older = tracks.some((t) => t.analyzed && t.stale);
    if (waiting && older) return "Analyze new and older tracks";
    if (older) return "Analyze older tracks again";
    return "Analyze new tracks";
  }

  // What hearing a track again with the current analyzer adds, by the
  // version that heard it (`ANALYSIS_VERSION` in analyzer/library.py): a
  // track an older BRight analyzed still plays, so the note says what its
  // show would gain, which is the only reason to press the button.
  const ANALYZER_GAINS = [
    { before: 7, hears: "the beat right to the end of the song",
      show: "stay on it" },
    { before: 6, hears: "drops in songs that build up to them",
      show: "flash on the drop" },
    { before: 5, hears: "each kick and snare",
      show: "give the drums their own lights" },
    { before: 3, hears: "the melody and the chords",
      show: "follow the tune" },
  ];
  const listWords = (items) => items.length < 2 ? items.join("")
    : items.slice(0, -1).join(", ") + " and " + items[items.length - 1];

  // The older analyses in the Library's one note above its list.
  function olderNoteWords(older) {
    const oldest = Math.min(...older.map((t) => Number(t.version) || 0));
    const gains = ANALYZER_GAINS.filter((g) => oldest < g.before);
    const named = older.length <= 3
      ? " (" + listWords(older.map(displayName)) + ")" : "";
    return olderWords(
      plural(older.length, "track", "tracks") + named, older.length === 1) +
      (older.length === 1 ? " It still plays. " : " They still play. ") +
      (gains.length
        ? "Analyzing again hears " + listWords(gains.map((g) => g.hears)) +
          ", so " + (older.length === 1 ? "its show can " : "their shows " +
          "can ") + listWords(gains.map((g) => g.show)) + ". "
        : "") + "A show you already have is built again with the same " +
      "scenes, and the old one stays in its versions.";
  }

  // The songs first, then the clips under one heading. The order inside
  // each part is the library's (folder by folder, which the Library shows
  // on every row), or with `byName` one A to Z order by the name on screen,
  // upper and lower case alike: Shows and Party do not show the folder, so
  // a folder's order there reads as no order at all.
  function songsThenClips(tracks, clips, byName) {
    const order = (list) => !byName ? list : list
      .map((t) => [displayName(t), t])
      .sort((a, b) => a[0].localeCompare(
        b[0], undefined, { sensitivity: "base", numeric: true }))
      .map((pair) => pair[1]);
    return order(tracks.filter((t) => !clips.has(t.hash)))
      .concat(order(tracks.filter((t) => clips.has(t.hash))));
  }

  return {
    folderOf, trackPlace, displayName, clock, findCopies, copyNote, CLIP_MAX_S,
    countSongs, plural, songWords, waitingWords, olderWords,
    olderNoteWords, analyzeLabel, trackSummary, songsThenClips,
  };
})();
