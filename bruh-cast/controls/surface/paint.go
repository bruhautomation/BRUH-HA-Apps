package surface

import (
	"fmt"
	"image"
	"math"
	"strconv"
)

// draw redraws each part whose looks changed since it was last drawn, and answers where.
func (s *Surface) draw() (dirty []image.Rectangle) {
	l, c := s.look, s.Canvas
	if s.full {
		clear(s.drawn)
		copyRect(c, l.base, c.Rect)
	}
	part := func(name string, at image.Rectangle, paint func(), looks ...any) {
		is := fmt.Sprint(looks...)
		if s.drawn[name] == is {
			return
		}
		s.drawn[name] = is
		copyRect(c, l.base, at)
		paint()
		dirty = append(dirty, at.Intersect(c.Rect))
	}
	u, t := l.u, l.t

	status := s.status()
	part("head", l.head.rect(), func() {
		x, y := l.head.x, l.head.y+l.head.h/2
		name, size := l.words.fit(s.room.Name, 46*u, l.head.w*.55, true)
		l.words.say(c, word{name, size, true, t.txt}, x, y, 0, l.head.rect())
		x += l.words.width(name, size, true) + 26*u
		color := t.dim
		if s.trouble != "" || s.now < s.noteTill {
			color = t.hot
		}
		text, size := l.words.fit(status, 26*u, l.clock.x-x-10*u, false)
		l.words.say(c, word{text, size, false, color}, x, y+3*u, 0, l.head.rect())
		l.words.say(c, word{s.clock, 46 * u, false, t.txt}, l.clock.x+l.clock.w, y, 1, l.head.rect())
	}, s.room.Name, status, s.clock, s.trouble != "", s.now < s.noteTill)

	if s.empty() {
		at := box{l.head.x, l.head.y + l.head.h, l.head.w, 500 * u}
		part("words", at.rect(), func() {
			text, size := l.words.fit(s.trouble, 40*u, at.w, true)
			l.words.say(c, word{text, size, true, t.txt}, at.x+at.w/2, at.y+at.h/2-40*u, .5, at.rect())
		}, s.trouble)
	}

	for i, f := range l.faders {
		if s.single() {
			s.fader(part, i, f, s.lights[i], nil)
		} else if i == 0 {
			s.fader(part, i, f, nil, &s.all)
		} else {
			s.fader(part, i, f, s.lights[i-1], nil)
		}
	}

	if k := l.knob; k != nil {
		at := s.knob
		n := s.notch()
		g := math.Round((-135+270*at.x/float64(max(at.Steps, 1)))*4) / 4
		held := min(at.held, 1)
		r := k.at.rect()
		part("knob", r, func() {
			if n > 0 {
				for i, p := range k.ticks {
					if float64(i) <= n {
						fill(c, k.at, p, flat(t.hot, 1))
					}
				}
			}
			turn := int(math.Mod(math.Round(g)+360, 8))
			blit(c, k.ring[turn], 0, 0, r)
			blit(c, k.face[held], 0, 0, r)
			a := (g - 90) * math.Pi / 180
			v := k.at.w / 218
			x, y := math.Cos(a), math.Sin(a)
			p := bar(k.cx+31.5*v*x, k.cy+31.5*v*y, k.cx+55*v*x, k.cy+55*v*y, 9*v)
			fill(c, k.at.in(39*v), p, flat(t.hot, 1))
		}, n, g, held, at.gone)
		text := "Off"
		switch {
		case at.gone:
			text = "Not there"
		case at.Kind == "volume" && n == 0:
			text = "Muted"
		case at.Kind == "volume":
			text = strconv.Itoa(int(math.Round(at.v))) + "%"
		case n > 0:
			text = "Speed " + strconv.Itoa(int(n))
		}
		part("lab", k.lab.rect(), func() {
			words, size := l.words.fit(text, 50*u, k.lab.w, true)
			l.words.say(c, word{words, size, true, t.txt}, k.lab.x, k.lab.y+k.lab.h/2, 0, k.lab.rect())
		}, text)
	}

	for i, b := range l.blinds {
		at := s.blinds[i]
		r := b.at.rect()
		up := int(math.Round(min(0, -.88*(1-at.x/100)) * b.at.h))
		text := at.Name
		switch v := int(math.Round(at.v)); {
		case at.gone:
			text += " not there"
		case v >= 99:
			text += " closed"
		case v <= 1:
			text += " open"
		default:
			text += " " + strconv.Itoa(100-v) + "% open"
		}
		part("blind"+strconv.Itoa(i), r, func() {
			below := r
			below.Min.Y = max(r.Min.Y, r.Max.Y+up)
			copyRect(c, b.view, below)
			blit(c, b.slats, 0, up, r)
			words, size := l.words.fit(text, 22*u, b.at.w-46*u, false)
			chip := box{b.at.x + 12*u, b.at.y + 10*u, l.words.width(words, size, false) + 22*u, 33 * u}
			fill(c, chip, round(chip, 8*u), flat(t.body, 1))
			l.words.say(c, word{words, size, false, t.txt}, chip.x+11*u, chip.y+chip.h/2, 0, r)
			corners(c, l.base, b.mask, int(13*u), r)
		}, up, text)
	}

	if b := l.bolt; b != nil {
		at := s.lock
		r := b.at.rect()
		room := b.at.w - b.gripW - 14*u
		x := int(math.Round(b.at.x + 7*u + at.x*room))
		text := "Slide to unlock " + at.Name
		mid := b.at.x + b.gripW + (b.at.w-b.gripW)/2
		if at.v == 0 {
			text, mid = at.Name+" unlocked", b.at.x+(b.at.w-b.gripW)/2
		}
		if at.gone {
			text = at.Name + " not there"
		}
		part("bolt", r, func() {
			words, size := l.words.fit(text, 25*u, b.at.w-b.gripW-40*u, false)
			l.words.say(c, word{words, size, false, t.onSlot}, mid, b.at.y+b.at.h/2, .5, r)
			blit(c, b.grip, x, int(b.at.y), r)
			corners(c, l.base, b.mask, int(25*u), r)
		}, x, text)
	}

	if y := l.tray; y != nil {
		is := make([]bool, len(y.on))
		for i, w := range s.switches {
			is[i] = w.v > 0 && !w.gone
		}
		part("tray", y.at.rect(), func() {
			for i, on := range is {
				if on {
					blit(c, y.on[i], 0, 0, y.at.rect())
				}
			}
		}, is)
	}

	for i, k := range l.keys {
		down, lit := s.down == i, s.lit == i
		part("key"+strconv.Itoa(i), k.area, func() {
			led := k.led
			if down {
				blit(c, k.down, 0, 0, k.area)
				led = led.move(0, 9*u)
			} else {
				blit(c, k.up, 0, 0, k.area)
			}
			if lit {
				fill(c, led, round(led, 3*u), flat(t.hot, 1))
			}
		}, down, lit)
	}
	if s.full {
		s.full = false
		return []image.Rectangle{c.Rect}
	}
	return dirty
}

// lamp is what a light of that warmth looks like in its slot.
func lamp(w float64) rgb {
	cool, middle, warm := rgb{214, 232, 255}, rgb{255, 224, 170}, rgb{255, 160, 72}
	if w < .5 {
		return mix(cool, middle, w*2)
	}
	return mix(middle, warm, w*2-1)
}

func (s *Surface) fader(part func(string, image.Rectangle, func(), ...any), i int, f faderLook, one *control, all *spring) {
	l, c := s.look, s.Canvas
	u, t := l.u, l.t
	x, v, held, color, gone := 0.0, 0.0, 0, rgb{255, 205, 140}, false
	if one != nil {
		x, v, held, gone = one.x, one.v, min(one.held, 1), one.gone
		if color = (rgb{255, 214, 160}); one.Warm {
			color = lamp(one.wx)
		}
	} else {
		x, v, held = all.x, s.average(), min(s.allHeld, 1)
	}
	x = min(max(x, -2), 102)
	text := "Off"
	switch n := int(math.Round(v)); {
	case gone:
		text = "–"
	case one != nil && !one.Dim && n > 0:
		text = "On"
	case n > 0:
		text = strconv.Itoa(n) + "%"
	case v > 0:
		text = "1%"
	}
	n := strconv.Itoa(i)
	part("value"+n, f.value.rect(), func() {
		size, ink := 34*u, t.txt
		if held > 0 {
			size, ink = 45*u, t.hot
		}
		words, size := l.words.fit(text, size, f.value.w, true)
		l.words.say(c, word{words, size, true, ink}, f.value.x+f.value.w/2, f.value.y+f.value.h*.5, .5, f.value.rect())
	}, text, held)

	r := f.slot.rect()
	foot := int(math.Round(f.slot.y + f.slot.h - f.capH/2 - x/100*(f.slot.h-f.capH)))
	lit := 0.0
	if x >= .6 && !gone {
		lit = t.glow * (.35 + .65*min(x, 100)/100)
	}
	lit = math.Round(lit*200) / 200
	part("slot"+n, r, func() {
		tint(c, image.Rect(r.Min.X, foot, r.Max.X, r.Max.Y), color, lit)
		for _, m := range f.marks {
			tint(c, m, rgb{}, .2)
		}
		if !gone {
			blit(c, f.cap[held], int(f.slot.x+f.slot.w/2), foot, r)
		}
		corners(c, l.base, f.mask, int(math.Ceil(20*u)), r)
	}, foot, lit, color, held, gone)
}
