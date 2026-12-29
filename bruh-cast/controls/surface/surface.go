// Package surface is a room's controls as one screen that behaves like a piece of hardware: faders for
// the lights, a dial, blinds, a bolt, keys, and whatever else the room's layout makes from shapes. It
// holds what each control shows, takes fingers, and draws what changed onto a canvas. It knows nothing
// of the screen it is on or of Home Assistant: a caller feeds it touches, states and time, and gets
// rectangles to show, commands to send and clicks to play.
//
// Everything here belongs to one goroutine.
package surface

import (
	"encoding/json"
	"image"
	"math"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
)

const (
	quiet   = 2.0  // a control just let go is not moved by what the house says for this long
	sendGap = 0.06 // between two commands to one thing while a finger moves
)

// spring is a place that glides to where it should be.
type spring struct {
	x, vel float64
	set    bool
}

func (s *spring) go_(t, dt float64, held bool, k float64) bool {
	if held || !s.set {
		moved := s.x != t
		s.x, s.vel, s.set = t, 0, true
		return moved
	}
	h := dt / 4
	for range 4 {
		s.vel += ((t-s.x)*k - s.vel*2*math.Sqrt(k)*.82) * h
		s.x += s.vel * h
	}
	if math.Abs(t-s.x) < .02*max(1, math.Abs(t)/100) && math.Abs(s.vel) < .2 {
		moved := s.x != t
		s.x, s.vel = t, 0
		return moved
	}
	return true
}

// control is one thing in the house, however often it is on the surface.
type control struct {
	Item
	v, w, last, was float64
	text            string
	gone            bool
	wx              float64
	held            int     // fingers on it
	pull            float64 // how far it is turned towards its next step
	slide           float64 // where a finger has its bolt, or -1
	calm            float64 // until when the house does not move it
	later           *State  // what the house said meanwhile
	unsent          [2]bool // v, w
	sentAt          float64
}

// Surface is the controls and their canvas.
type Surface struct {
	Canvas *image.RGBA
	// Click is a notch passed under a finger, 0 to 1 strong. Send is a command for the house.
	Click func(k float64)
	Send  func(Command)

	room   Room
	page   int
	look   *look
	looks  map[int]*look // the pages at hand, all of the room as it is
	ready  chan *look
	made   map[int]bool // pages made or being made
	wanted string       // the room they are made of
	of     *atomic.Pointer[string]

	things  []*control
	byID    map[string]*control
	places  map[string]*spring // where each part is
	groups  map[string]int     // fingers on a fader of several things
	lit     string             // the key last pressed
	down    part               // the key under a finger
	downAt  int                // and which of its keys
	chartNo int

	clock, note   string
	half, date    string // AM or PM, and the day
	charts        map[string]*Chart
	thermo        map[string]*thermo
	floor, view   int             // the thermostat and the chart's view that are up
	flipped       map[string]bool // rows of a chart that are not as the layout has them
	frames        map[string]*image.RGBA
	frameNo       map[string]int
	cam           int
	wide          bool
	count         *count // a key that is counting down
	stepped       float64
	trouble       string // why the controls do nothing now
	noteTill, now float64
	seconds       func() float64 // the clock everything goes by

	fingers map[int]*finger
	drawn   []string // what each part last looked like
	full    bool
}

// New is a surface w by h pixels.
func New(w, h int) *Surface {
	born := time.Now()
	return &Surface{
		seconds: func() float64 { return time.Since(born).Seconds() },
		Canvas:  image.NewRGBA(image.Rect(0, 0, w, h)), Click: func(float64) {}, Send: func(Command) {},
		ready: make(chan *look, 16), of: new(atomic.Pointer[string]), byID: map[string]*control{},
		places: map[string]*spring{}, groups: map[string]int{}, fingers: map[int]*finger{},
		charts: map[string]*Chart{}, thermo: map[string]*thermo{}, flipped: map[string]bool{},
		frames: map[string]*image.RGBA{}, frameNo: map[string]int{},
	}
}

// build makes the page that is up, then those a finger can get to next: a swipe's and a key's. A page's
// pixels are megabytes, so of a large room the rest are made when somebody comes near.
func (s *Surface) build() {
	b, _ := json.Marshal(s.room)
	if key := string(b); key != s.wanted {
		s.wanted = key
		s.of.Store(&key)
		s.looks, s.made = map[int]*look{}, map[int]bool{}
	}
	var todo []int
	near := map[int]bool{}
	next := []int{s.page, s.page + 1, s.page - 1}
	if s.page < len(s.room.Pages) {
		for _, e := range s.room.Pages[s.page].Parts {
			if e.Page > 0 {
				next = append(next, e.Page-1)
			}
		}
	}
	for _, n := range next {
		if near[n] {
			continue
		}
		if n < 0 || n > 0 && n >= len(s.room.Pages) {
			continue
		}
		near[n] = true
		if !s.made[n] {
			s.made[n] = true
			todo = append(todo, n)
		}
	}
	for n := range s.made {
		if !near[n] {
			delete(s.made, n)
			delete(s.looks, n)
		}
	}
	if len(todo) == 0 {
		return
	}
	room, key, of, ready := s.room, s.wanted, s.of, s.ready
	w, h := s.Canvas.Rect.Dx(), s.Canvas.Rect.Dy()
	go func() {
		for _, n := range todo {
			if *of.Load() != key {
				return
			}
			l := buildLook(w, h, room, n)
			l.key = key
			ready <- l
		}
	}()
}

// SetRoom puts a room on the surface. What is already there keeps its place.
func (s *Surface) SetRoom(r Room) {
	old := s.byID
	s.byID, s.things = map[string]*control{}, nil
	for _, it := range r.Things {
		c := old[it.ID]
		if c == nil {
			c = &control{last: 60, w: .75, wx: .75, was: -1, slide: -1}
		}
		c.Item = it
		s.byID[it.ID] = c
		s.things = append(s.things, c)
	}
	s.room = r
	if s.page >= max(len(r.Pages), 1) {
		s.page = 0
	}
	s.build()
}

// Page turns to a page, from 0.
func (s *Surface) Page(n int) {
	if n < 0 || n >= len(s.room.Pages) || n == s.page {
		return
	}
	s.page, s.wide, s.count = n, false, nil
	s.build()
}

// SetDay sets what goes with the clock: AM or PM, and the date.
func (s *Surface) SetDay(half, date string) { s.half, s.date = half, date }

// SetClock sets the time in the corner. SetTrouble is why the controls do nothing now, or "".
func (s *Surface) SetClock(text string)   { s.clock = text }
func (s *Surface) SetTrouble(text string) { s.trouble = text }

// Say puts a sentence in the header for a few seconds.
func (s *Surface) Say(text string) { s.note, s.noteTill = text, s.seconds()+6 }

// Redraw has the next Step draw everything: the glass lost what it had.
func (s *Surface) Redraw() { s.full = true }

// Letgo takes every finger off, as when the glass is taken away under them. None of them was a tap.
func (s *Surface) Letgo() {
	s.count = nil // nobody would see it to stop it
	for id := range s.fingers {
		s.Up(id, true)
	}
}

// SetState is what the house says of one thing. A finger on it, or just off it, goes first.
func (s *Surface) SetState(id string, st State) {
	c := s.byID[id]
	if c == nil {
		return
	}
	s.now = s.seconds()
	if st.C != nil {
		s.setClimate(id, *st.C)
	} else if st.Gone {
		delete(s.thermo, id)
	}
	if c.held > 0 || s.now < c.calm {
		c.later = &st
		return
	}
	s.apply(c, st)
}

func (s *Surface) apply(c *control, st State) {
	if st.V > 0 {
		c.last = st.V
	}
	c.v, c.gone, c.text, c.later = st.V, st.Gone, st.T, nil
	if st.W != nil {
		c.w = *st.W
	}
}

// set is a finger's doing.
func (s *Surface) set(c *control, v float64) {
	if c.gone {
		return
	}
	if v > 0 {
		c.last = v
	}
	if v != c.v {
		c.v, c.unsent[0] = v, true
	}
	c.calm = s.now + quiet
}

func (s *Surface) setWarmth(c *control, w float64) {
	if w != c.w {
		c.w, c.unsent[1], c.calm = w, true, s.now+quiet
	}
}

// Step moves everything on to now and draws. It answers what to show and whether to come back
// for another frame.
func (s *Surface) Step() (dirty []image.Rectangle, more bool) {
	s.now = s.seconds()
	dt := min(max(s.now-s.stepped, .004), .034)
	s.stepped = s.now
	for some := true; some; {
		select {
		case l := <-s.ready:
			if l.key == s.wanted && s.made[l.page] {
				s.looks[l.page] = l
			}
		default:
			some = false
		}
	}
	if l := s.looks[s.page]; l != nil && l != s.look {
		s.look, s.full = l, true
	}
	for _, c := range s.things {
		if c.later != nil && c.held == 0 && s.now >= c.calm {
			s.apply(c, *c.later)
		}
		more = s.flush(c) || c.later != nil || more
		if c.wx != c.w {
			if c.wx += (c.w - c.wx) * .35; math.Abs(c.w-c.wx) < .004 {
				c.wx = c.w
			}
			more = true
		}
	}
	more = s.flushThermo() || more
	if s.look == nil {
		return nil, more
	}
	for _, p := range s.look.parts {
		more = p.step(s, dt) || more
	}
	return s.draw(), more || s.now < s.noteTill
}

// Building says whether the page that is wanted is still being made: come back with a Step until it is not.
func (s *Surface) Building() bool {
	return s.look == nil || s.look.key != s.wanted || s.look.page != s.page
}

// thing is what a part is for. A page may outlive its room by a moment: then it is not there.
func (s *Surface) thing(id string) *control {
	if c := s.byID[id]; c != nil {
		return c
	}
	return &control{gone: true, slide: -1}
}

// place is where a part is; it outlives the look it is drawn with.
func (s *Surface) place(key string) *spring {
	p := s.places[key]
	if p == nil {
		p = &spring{}
		s.places[key] = p
	}
	return p
}

func (s *Surface) flush(c *control) bool {
	if !c.unsent[0] && !c.unsent[1] {
		return false
	}
	if s.now-c.sentAt < sendGap {
		return true
	}
	cmd := Command{ID: c.ID}
	if c.unsent[0] {
		v := math.Round(c.v*10) / 10
		cmd.V = &v
	}
	if c.unsent[1] && c.v > 0 {
		w := math.Round(c.w*100) / 100
		cmd.W = &w
	}
	c.unsent, c.sentAt = [2]bool{}, s.now
	if cmd.V != nil || cmd.W != nil {
		s.Send(cmd)
	}
	return false
}

// notch is the step a stepped thing is at.
func (c *control) notch() float64 {
	return math.Round(c.v / 100 * float64(max(c.Steps, 1)))
}

// says is the thing in a word or two.
func (c *control) says() string {
	n := int(math.Round(c.v))
	switch {
	case c.gone:
		return "Not there"
	case c.Kind == "text":
		return c.text
	case c.High > c.Low:
		return strings.TrimSuffix(strconv.FormatFloat(c.Low+(c.High-c.Low)*c.v/100, 'f', 1, 64), ".0") + c.Unit
	case c.Kind == "alarm":
		return map[bool]string{true: "On", false: "Off"}[c.v > 0]
	case c.Kind == "lock":
		return map[bool]string{true: "Locked", false: "Unlocked"}[c.v > 0]
	case c.Kind == "blind" && n >= 99:
		return "Closed"
	case c.Kind == "blind" && n <= 1:
		return "Open"
	case c.Kind == "blind":
		return strconv.Itoa(100-n) + "% open"
	case c.Kind == "volume" && c.v == 0:
		return "Muted"
	case c.v == 0:
		return "Off"
	case c.Kind == "fan":
		return "Speed " + strconv.Itoa(int(c.notch()))
	case c.Kind == "switch" || c.Kind == "light" && !c.Dim:
		return "On"
	}
	return strconv.Itoa(max(n, 1)) + "%"
}

// status is the room in one line.
func (s *Surface) status() string {
	if s.now < s.noteTill {
		return s.note
	}
	if s.trouble != "" && len(s.room.Pages) > 0 {
		return s.trouble
	}
	var out, rest []string
	lights, on, blinds, shut := 0, 0, 0, 0
	for _, c := range s.things {
		switch c.Kind {
		case "light":
			lights++
			if c.v > 0 && !c.gone {
				on++
			}
		case "blind":
			blinds++
			if c.v >= 99 {
				shut++
			}
		case "fan":
			if v := int(c.notch()); v == 0 {
				rest = append(rest, "fan off")
			} else {
				rest = append(rest, "fan on "+strconv.Itoa(v))
			}
		case "lock":
			rest = append(rest, strings.ToLower(c.Name)+map[bool]string{true: " locked", false: " unlocked"}[c.v > 0])
		}
	}
	switch {
	case lights == 0:
	case on == 0:
		out = append(out, "Lights off")
	case on == 1:
		out = append(out, "1 light on")
	default:
		out = append(out, strconv.Itoa(on)+" lights on")
	}
	switch {
	case blinds == 0:
	case blinds == 1 && shut == 1:
		out = append(out, "blind closed")
	case blinds == 1:
		out = append(out, "blind open")
	case shut == blinds:
		out = append(out, "blinds closed")
	case blinds-shut == 1:
		out = append(out, "one blind open")
	default:
		out = append(out, "blinds open")
	}
	if out = append(out, rest...); len(out) == 0 {
		return ""
	}
	out[0] = strings.ToUpper(out[0][:1]) + out[0][1:]
	return strings.Join(out, ", ")
}

// filled puts what is known in place of the {names} in a text. c is the control it is on, or nil.
func (s *Surface) filled(text string, c *control, name string) string {
	if !strings.Contains(text, "{") {
		return text
	}
	var out strings.Builder
	for text != "" {
		before, rest, some := strings.Cut(text, "{")
		out.WriteString(before)
		if !some {
			break
		}
		key, after, some := strings.Cut(rest, "}")
		if !some {
			break
		}
		text = after
		switch key {
		case "room":
			out.WriteString(s.room.Name)
		case "clock":
			out.WriteString(s.clock)
		case "half":
			out.WriteString(s.half)
		case "date":
			out.WriteString(s.date)
		case "status":
			out.WriteString(s.status())
		case "name":
			out.WriteString(name)
		case "value":
			if c != nil {
				out.WriteString(c.says())
			}
		default:
			if t := s.byID[key]; t != nil {
				out.WriteString(t.says())
			}
		}
	}
	return out.String()
}

// draw redraws each place whose looks changed since it was last drawn, and answers where.
func (s *Surface) draw() (dirty []image.Rectangle) {
	l, c := s.look, s.Canvas
	if s.full || len(s.drawn) != len(l.parts) {
		s.full = false
		s.drawn = make([]string, len(l.parts))
		for i, p := range l.parts {
			s.drawn[i] = p.looks(s)
		}
		dirty = []image.Rectangle{c.Rect}
	} else {
		for i, p := range l.parts {
			if is := p.looks(s); is != s.drawn[i] {
				s.drawn[i] = is
				dirty = join(dirty, p.area().Intersect(c.Rect))
			}
		}
	}
	// What lies over or under a changed part is drawn again with it, inside the same rectangle.
	for _, r := range dirty {
		on := c.SubImage(r).(*image.RGBA)
		copyRect(on, l.base, r)
		for _, p := range l.parts {
			if p.area().Overlaps(r) {
				p.draw(s, on)
			}
		}
	}
	return dirty
}

// join adds a rectangle to others that do not touch each other.
func join(to []image.Rectangle, r image.Rectangle) []image.Rectangle {
	if r.Empty() {
		return to
	}
	for i := 0; i < len(to); i++ {
		if to[i].Overlaps(r) {
			r = r.Union(to[i])
			to = append(to[:i], to[i+1:]...)
			i = -1
		}
	}
	return append(to, r)
}
