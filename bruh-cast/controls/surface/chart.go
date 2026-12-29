package surface

import (
	"image"
	"math"
	"slices"
	"strconv"
	"strings"
)

// Chart is what a chart part draws: the last 24 hours to End, in minutes of the day, and the forecast.
type Chart struct {
	End  int              `json:"end"`
	Half bool             `json:"half"` // the clock has AM and PM
	Rows map[string]Trace `json:"rows"`
	// Hours are the next ones, from the hour Hour; Days the next days.
	Hour  int    `json:"hour"`
	Hours []Hour `json:"hours"`
	Days  []Day  `json:"days"`
}

// Trace is one row's day: H its temperatures, evenly spread, Set what it was set to and Run when it ran,
// both in minutes from the start.
type Trace struct {
	H   [][]float64  `json:"h"`
	Set [][2]float64 `json:"set"`
	Run [][2]float64 `json:"run"`
}

type Hour struct {
	T    float64 `json:"t"`
	Icon string  `json:"i"`
	Rain float64 `json:"r"`
}

type Day struct {
	Name string  `json:"n"`
	High float64 `json:"h"`
	Low  float64 `json:"l"`
	Icon string  `json:"i"`
}

// SetChart gives a chart part its data.
func (s *Surface) SetChart(key string, c Chart) { s.charts[key] = &c; s.chartNo++ }

type chart struct {
	still
	e         Elem
	tabs      box
	plot      box
	foot      box
	icons     map[string][]stroke
	lo, hi    spring // what the plot runs from and to, gliding
	view      int
	at        float64 // where a finger is, 0 to 1, or -1
	sprite    *image.RGBA
	made      string
	left, top float64
	right     float64
}

func (l *look) addChart(e Elem, b box) {
	u := l.u
	p := &chart{still: still{b.rect()}, e: e, at: -1, icons: map[string][]stroke{}, view: -1}
	top := 0.0
	if len(e.Views) > 1 {
		p.tabs = box{b.x, b.y, b.w, 78 * u}
		top = 94 * u
	}
	p.foot = box{b.x, b.y + b.h - 104*u, b.w, 104 * u}
	p.plot = box{math.Round(b.x), math.Round(b.y + top), math.Round(b.w), math.Round(b.h - top - 120*u)}
	for name, d := range e.Icons {
		p.icons[name] = readPath(d)
	}
	l.add(p)
}

func (p *chart) now(s *Surface) *View { return &p.e.Views[min(s.view, len(p.e.Views)-1)] }

func (s *Surface) isOn(v *View, r Row) bool { return r.On != s.flipped[v.Kind+"/"+r.K] }

func (p *chart) shown(s *Surface) (rows []Row) {
	v := p.now(s)
	for _, r := range v.Rows {
		if s.isOn(v, r) {
			rows = append(rows, r)
		}
	}
	return rows
}

func setShown(rows []Row) bool {
	return slices.ContainsFunc(rows, func(r Row) bool { return r.K == "set" })
}

// span is what the plot has to hold: only what is switched on.
func (p *chart) span(s *Surface, c *Chart) (float64, float64) {
	lo, hi := math.Inf(1), math.Inf(-1)
	put := func(v float64) { lo, hi = min(lo, v), max(hi, v) }
	if p.now(s).Kind == "weather" {
		for _, h := range c.Hours {
			put(h.T)
		}
	} else {
		rows := p.shown(s)
		for _, r := range rows {
			t := c.Rows[r.K]
			for _, h := range t.H {
				for _, v := range h {
					put(v)
				}
			}
			if setShown(rows) {
				for _, v := range t.Set {
					put(v[1])
				}
			}
		}
	}
	if lo > hi {
		return 60, 72
	}
	pad := max(.6, (hi-lo)*.07)
	return lo - pad, hi + pad
}

func (p *chart) data(s *Surface) *Chart { return s.charts[p.e.Name] }

func (p *chart) step(s *Surface, dt float64) bool {
	c := p.data(s)
	if c == nil {
		return false
	}
	lo, hi := p.span(s, c)
	jump := p.view != s.view // another view is another picture; within one the scale glides
	p.view = s.view
	a, b := p.lo.go_(lo, dt, jump, 200), p.hi.go_(hi, dt, jump, 200)
	return a || b
}

func (p *chart) looks(s *Surface) string {
	return looks(s.view, " ", s.chartNo, " ", math.Round(p.lo.x*20), " ", math.Round(p.hi.x*20), " ", math.Round(p.at*600), p.shown(s))
}

// line is a thick line through points.
func line(x, y []float64, wide float64) path {
	return func(z pen, ox, oy float64) {
		for i := 1; i < len(x); i++ {
			bar(x[i-1], y[i-1], x[i], y[i], wide)(z, ox, oy)
		}
	}
}

func clock(m int, half, short bool) string {
	m = (m%1440 + 1440) % 1440
	h := m / 60
	min := ":" + string([]byte{'0' + byte(m%60/10), '0' + byte(m%60%10)})
	if !half {
		return strconv.Itoa(h) + min
	}
	if short {
		min = ""
	}
	return strconv.Itoa((h+11)%12+1) + min + map[bool]string{true: " AM", false: " PM"}[h < 12]
}

func whole(v float64) string { return strconv.Itoa(int(math.Round(v))) + "°" }

func near(h []float64, at float64) float64 {
	p := at * float64(len(h)-1)
	i := min(max(int(p), 0), len(h)-2)
	return h[i] + (h[i+1]-h[i])*(p-float64(i))
}

func (p *chart) draw(s *Surface, on *image.RGBA) {
	l, u, t, c, v := s.look, s.look.u, s.look.t, p.data(s), p.now(s)
	if p.tabs.w > 0 {
		names := make([]string, len(p.e.Views))
		for i, one := range p.e.Views {
			names[i] = one.Name
		}
		l.picker(on, p.tabs, names, min(s.view, len(names)-1))
	}
	if c == nil {
		fill(on, p.plot, round(p.plot, 20*u), flat(t.key2, 1))
		l.words.say(on, word{"Asking for the last day", 27 * u, false, t.dim}, p.plot.x+p.plot.w/2, p.plot.y+p.plot.h/2, .5, p.r)
		return
	}
	if is := looks(s.view, s.chartNo, p.lo.x, p.hi.x, p.shown(s)); is != p.made {
		p.made = is
		if p.sprite == nil {
			p.sprite = sprite(p.plot)
		}
		clear(p.sprite.Pix)
		p.paint(s, p.sprite, c, v)
	}
	blit(on, p.sprite, 0, 0, p.plot.rect())
	if p.at >= 0 {
		p.cross(s, on, c, v)
	}
	if v.Kind == "weather" {
		p.days(s, on, c)
	} else {
		p.chips(s, on, c, v)
	}
}

func (p *chart) x(at float64) float64 { return p.left + at*(p.right-p.left) }

func (p *chart) y(v, bottom float64) float64 {
	return bottom - (v-p.lo.x)/max(p.hi.x-p.lo.x, .1)*(bottom-p.top)
}

// bottom is where the temperatures end; under them is when the heat ran, or the rain.
func (p *chart) bottom(s *Surface, c *Chart, v *View) float64 {
	low := p.plot.y + p.plot.h - 40*s.look.u
	if v.Kind == "weather" {
		return low - 78*s.look.u
	}
	return low - float64(len(p.ran(s, c, v)))*52*s.look.u
}

func (p *chart) ran(s *Surface, c *Chart, v *View) (out []Row) {
	if v.Kind == "heating" {
		for _, r := range p.shown(s) {
			if c.Rows[r.K].Run != nil {
				out = append(out, r)
			}
		}
	}
	return out
}

func (p *chart) paint(s *Surface, on *image.RGBA, c *Chart, v *View) {
	l, u, t := s.look, s.look.u, s.look.t
	b := p.plot
	fill(on, b, round(b, 20*u), flat(t.key2, 1))
	weather := v.Kind == "weather"
	p.left, p.right, p.top = b.x+64*u, b.x+b.w-108*u, b.y+42*u
	if weather {
		p.right, p.top = b.x+b.w-34*u, b.y+98*u
	}
	low, bottom := b.y+b.h-40*u, p.bottom(s, c, v)
	quiet := func(text string, x, y, at float64) {
		l.words.say(on, word{text, 20 * u, false, t.dim}, x, y, at, on.Rect)
	}
	// The scale: whole degrees, five lines at most.
	step, most := 20.0, 5.0
	if weather {
		most = 3
	}
	for _, n := range []float64{1, 2, 5, 10} {
		if (p.hi.x-p.lo.x)/n <= most {
			step = n
			break
		}
	}
	for d := math.Ceil(p.lo.x/step) * step; d <= p.hi.x; d += step {
		y := math.Round(p.y(d, bottom))
		fill(on, box{p.left, y, p.right - p.left, 2 * u}, round(box{p.left, y, p.right - p.left, 2 * u}, 0), flat(t.txt, .1))
		quiet(whole(d), p.left-9*u, y, 1)
	}
	if weather {
		p.paintWeather(s, on, c, bottom, low)
		return
	}
	for m := (360 - c.End%360) % 360; m < 1440; m += 360 {
		quiet(clock(c.End+m, c.Half, true), p.x(float64(m)/1440), b.y+b.h-17*u, .5)
	}
	rows := p.shown(s)
	type end struct {
		y float64
		r Row
	}
	var ends []end
	for _, r := range rows {
		tr, ink := c.Rows[r.K], t.color(r.Color, t.hot)
		for i, h := range tr.H {
			if len(h) < 2 {
				continue
			}
			x, y := make([]float64, len(h)), make([]float64, len(h))
			for j, d := range h {
				x[j], y[j] = p.x(float64(j)/float64(len(h)-1)), p.y(d, bottom)
			}
			wide := 4 * u
			if i > 0 {
				wide = 2.5 * u
			}
			fill(on, box{b.x, b.y, b.w, bottom - b.y + 6*u}, line(x, y, wide), flat(ink, 1))
			if i == 0 {
				ends = append(ends, end{y[len(y)-1], r})
			}
		}
		if setShown(rows) {
			p.dotted(on, tr.Set, bottom, u, ink)
		}
	}
	slices.SortFunc(ends, func(a, b end) int { return int(a.y*8 - b.y*8) })
	for i := range ends {
		if i > 0 {
			ends[i].y = max(ends[i].y, ends[i-1].y+22*u)
		}
	}
	if n := len(ends); n > 0 {
		over := max(0, ends[n-1].y-bottom)
		for _, e := range ends {
			d := box{p.right + 9*u, e.y - over - 5*u, 10 * u, 10 * u}
			fill(on, d, round(d, 5*u), flat(t.color(e.r.Color, t.hot), 1))
			text, size := l.words.fit(e.r.Short, 20*u, b.x+b.w-d.x-18*u, false)
			l.words.say(on, word{text, size, false, t.dim}, d.x+16*u, e.y-over, 0, on.Rect)
		}
	}
	for i, r := range p.ran(s, c, v) {
		y := bottom + 12*u + float64(i)*52*u
		sum, most := 0.0, 0.0
		for _, run := range c.Rows[r.K].Run {
			sum, most = sum+run[1]-run[0], max(most, run[1]-run[0])
		}
		n := len(c.Rows[r.K].Run)
		text := "**" + r.Name + " ran " + strconv.Itoa(int(sum)/60) + " h " + strconv.Itoa(int(sum)%60) + " min** in " + strconv.Itoa(n) + " runs, longest " + strconv.Itoa(int(most)) + " min"
		if n == 1 {
			text = strings.Split(text, " in ")[0] + " in 1 run"
		} else if n == 0 {
			text = "**" + r.Name + " did not run**"
		}
		lines, size := l.words.wrap(text, 20*u, p.right-p.left, 1, false)
		l.words.lay(on, lines[0], p.left, y+10*u, 0, size, t.txt, on.Rect)
		lane := box{p.left, y + 24*u, p.right - p.left, 14 * u}
		fill(on, lane, round(lane, 4*u), flat(t.slot, 1))
		for _, run := range c.Rows[r.K].Run {
			a, z := p.x(run[0]/1440), p.x(run[1]/1440)
			one := box{a, lane.y, max(z-a, 2*u), lane.h}
			fill(on, one, round(one, 2*u), flat(t.color(r.Color, t.hot), 1))
		}
	}
	if len(rows) == 0 {
		l.words.say(on, word{"Tap a name below to draw it", 26 * u, false, t.dim}, (p.left+p.right)/2, (p.top+bottom)/2, .5, on.Rect)
	}
}

// dotted is what a thermostat was set to.
func (p *chart) dotted(on *image.RGBA, set [][2]float64, bottom, u float64, ink rgb) {
	dots := func(ax, ay, bx, by float64) {
		n := max(int(math.Hypot(bx-ax, by-ay)/(9*u)), 1)
		for i := 0; i < n; i++ {
			f := float64(i) / float64(n)
			d := box{ax + (bx-ax)*f - 1.6*u, ay + (by-ay)*f - 1.6*u, 3.2 * u, 3.2 * u}
			fill(on, d, round(d, 1.6*u), flat(ink, 1))
		}
	}
	for i, at := range set {
		x, y, to := p.x(at[0]/1440), p.y(at[1], bottom), p.right
		if i+1 < len(set) {
			to = p.x(set[i+1][0] / 1440)
			dots(to, y, to, p.y(set[i+1][1], bottom))
		}
		dots(x, y, to, y)
	}
}

func (p *chart) paintWeather(s *Surface, on *image.RGBA, c *Chart, bottom, low float64) {
	l, u, t, n := s.look, s.look.u, s.look.t, len(c.Hours)
	if n < 2 {
		l.words.say(on, word{"No forecast", 27 * u, false, t.dim}, (p.left+p.right)/2, (p.top+bottom)/2, .5, on.Rect)
		return
	}
	x, y, most := make([]float64, n), make([]float64, n), 0.0
	for i, h := range c.Hours {
		x[i], y[i], most = p.x(float64(i)/float64(n-1)), p.y(h.T, bottom), max(most, h.Rain)
	}
	fill(on, box{p.plot.x, p.plot.y, p.plot.w, bottom - p.plot.y + 6*u}, line(x, y, 4*u), flat(t.heat, 1))
	for i, h := range c.Hours {
		if i%3 == 1 {
			b := box{x[i] - 17*u, p.plot.y + 12*u, 34 * u, 34 * u}
			fill(on, b, drawn(p.icons[h.Icon], b, 24), flat(t.txt, 1))
			l.words.say(on, word{whole(h.T), 20 * u, true, t.txt}, x[i], p.plot.y+63*u, .5, on.Rect)
		}
		if h.Rain > 0 {
			b := box{x[i] - 8*u, low - h.Rain/100*48*u, 16 * u, h.Rain / 100 * 48 * u}
			fill(on, b, round(b, 3*u), flat(t.good, 1))
		}
		if at := (c.Hour + i) % 24; at%6 == 0 {
			l.words.say(on, word{clock(at*60, c.Half, true), 20 * u, false, t.dim}, x[i], p.plot.y+p.plot.h-17*u, .5, on.Rect)
		}
	}
	fill(on, box{p.left, low, p.right - p.left, 2 * u}, round(box{p.left, low, p.right - p.left, 2 * u}, 0), flat(t.txt, .25))
	text := "No rain"
	if most > 0 {
		text = "Chance of rain, up to " + strconv.Itoa(int(most)) + "%"
	}
	l.words.say(on, word{text, 20 * u, false, t.dim}, p.left, low-56*u, 0, on.Rect)
}

// cross is the finger on the plot: a line, and what everything was then.
func (p *chart) cross(s *Surface, on *image.RGBA, c *Chart, v *View) {
	l, u, t := s.look, s.look.u, s.look.t
	bottom, low, x := p.bottom(s, c, v), p.plot.y+p.plot.h-40*u, p.x(p.at)
	dot := func(x, y float64, ink rgb) {
		d := box{x - 8*u, y - 8*u, 16 * u, 16 * u}
		fill(on, d, round(d, 8*u), flat(t.key2, 1))
		fill(on, d.in(2*u), round(d.in(2*u), 6*u), flat(ink, 1))
	}
	text, y := clock(c.End+int(math.Round(p.at*1440)), c.Half, false), p.plot.y+6*u
	bar := func() {
		b := box{x - u, p.top, 2 * u, low - p.top}
		fill(on, b, round(b, 0), flat(t.txt, .7))
	}
	if v.Kind == "weather" {
		if len(c.Hours) < 2 {
			return
		}
		i := int(math.Round(p.at * float64(len(c.Hours)-1)))
		x = p.x(float64(i) / float64(len(c.Hours)-1))
		bar()
		h := c.Hours[i]
		dot(x, p.y(h.T, bottom), t.txt)
		text, y = clock((c.Hour+i)*60, c.Half, true)+": "+whole(h.T)+", "+strconv.Itoa(int(h.Rain))+"% rain", low-46*u
	} else {
		bar()
		for _, r := range p.shown(s) {
			for _, h := range c.Rows[r.K].H {
				if len(h) > 1 {
					dot(x, p.y(near(h, p.at), bottom), t.color(r.Color, t.hot))
				}
			}
		}
	}
	w := l.words.width(text, 21*u, true) + 24*u
	b := box{min(max(x-w/2, p.left), p.right-w), y, w, 32 * u}
	fill(on, b, round(b, 9*u), flat(t.txt, 1))
	l.words.say(on, word{text, 21 * u, true, t.body}, b.x+w/2, b.y+16*u, .5, on.Rect)
}

// says is a row's number: now, or where the finger is.
func (p *chart) says(s *Surface, c *Chart, v *View, r Row) string {
	var out []string
	if r.K == "set" {
		for _, one := range v.Rows {
			set := c.Rows[one.K].Set
			if len(set) == 0 {
				continue
			}
			is := set[len(set)-1][1]
			for _, at := range set {
				if p.at < 0 || at[0] <= p.at*1440 {
					is = at[1]
				}
			}
			out = append(out, whole(is))
		}
	}
	for _, h := range c.Rows[r.K].H {
		if len(h) > 1 && p.at >= 0 {
			out = append(out, whole(near(h, p.at)))
		} else if len(h) > 0 {
			out = append(out, whole(h[len(h)-1]))
		}
	}
	if len(out) == 0 {
		return "–"
	}
	return strings.Join(out, " · ")
}

func (p *chart) chip(i, n int, gap float64) box {
	w := (p.foot.w - gap*float64(n-1)) / float64(n)
	return box{p.foot.x + float64(i)*(w+gap), p.foot.y, w, p.foot.h}
}

func (p *chart) chips(s *Surface, on *image.RGBA, c *Chart, v *View) {
	l, u, t := s.look, s.look.u, s.look.t
	for i, r := range v.Rows {
		b, lit := p.chip(i, len(v.Rows), 12*u), s.isOn(v, r)
		ink, line := t.dim, t.dip
		if lit {
			l.tile(on, b, 18*u, false)
			ink, line = t.txt, t.color(r.Color, t.dim)
		} else {
			fill(on, b, round(b, 18*u), flat(t.key, 1))
			fill(on, b.in(2*u), round(b.in(2*u), 16*u), flat(t.body, 1))
		}
		cx := b.x + b.w/2
		text, size := l.words.fit(p.says(s, c, v, r), 33*u, b.w-10*u, true)
		l.words.say(on, word{text, size, true, ink}, cx, b.y+32*u, .5, p.r)
		text, size = l.words.fit(r.Name, 22*u, b.w-8*u, false)
		l.words.say(on, word{text, size, false, ink}, cx, b.y+64*u, .5, p.r)
		d := box{b.x + b.w*.22, b.y + b.h - 15*u, b.w * .56, 6 * u}
		fill(on, d, round(d, 3*u), flat(line, 1))
	}
}

func (p *chart) days(s *Surface, on *image.RGBA, c *Chart) {
	l, u, t := s.look, s.look.u, s.look.t
	for i, d := range c.Days {
		b := p.chip(i, len(c.Days), 12*u)
		l.tile(on, b, 18*u, false)
		cx := b.x + b.w/2
		l.words.say(on, word{d.Name, 22 * u, false, t.dim}, cx, b.y+20*u, .5, p.r)
		at := box{cx - 16*u, b.y + 34*u, 32 * u, 32 * u}
		fill(on, at, drawn(p.icons[d.Icon], at, 24), flat(t.txt, 1))
		high, low := whole(d.High), whole(d.Low)
		w := l.words.width(high, 28*u, true) + 7*u + l.words.width(low, 23*u, false)
		l.words.say(on, word{high, 28 * u, true, t.txt}, cx-w/2, b.y+83*u, 0, p.r)
		l.words.say(on, word{low, 23 * u, false, t.dim}, cx+w/2, b.y+83*u, 1, p.r)
	}
}

func (p *chart) grab(s *Surface, x, y float64) *finger {
	c, v, u := p.data(s), p.now(s), s.look.u
	for i := range p.e.Views {
		if p.tabs.w > 0 && pick(p.tabs, i, len(p.e.Views)).has(x, y) {
			return s.tapped(func() { s.view = i })
		}
	}
	if c == nil {
		return nil
	}
	if p.plot.has(x, y) {
		to := func(x float64) { p.at = min(max((x-p.left)/max(p.right-p.left, 1), 0), 1) }
		to(x)
		return &finger{move: func(_, _, x, _ float64) { to(x) }, up: func() { p.at = -1 }}
	}
	for i, r := range v.Rows {
		if p.chip(i, len(v.Rows), 12*u).grow(5*u, 5*u, 5*u, 8*u).has(x, y) {
			return s.tapped(func() {
				key := v.Kind + "/" + r.K
				s.flipped[key] = !s.flipped[key]
			})
		}
	}
	return nil
}
