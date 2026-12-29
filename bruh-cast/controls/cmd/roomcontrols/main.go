// Command roomcontrols is a TECHO5 add-on: one room's lights, fan, blinds and scenes as a screen of
// faders, a knob and keys. While it is up it owns the glass and draws every frame itself, on the
// device, so a control moves with the finger whatever the network does. What the fingers did goes to
// the BRUH Cast app, which does it in Home Assistant.
//
// Its log goes to standard error. Standard output may be the add-on API's.
package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"net"
	"os"
	"os/signal"
	"runtime/debug"
	"strings"
	"sync"
	"syscall"
	"time"

	"github.com/HuskerMinion/techo5/echod/pkg/addonapi"

	"github.com/bruhautomation/bruh-ha-apps/bruh-cast/controls/cast"
	"github.com/bruhautomation/bruh-ha-apps/bruh-cast/controls/screen"
	"github.com/bruhautomation/bruh-ha-apps/bruh-cast/controls/surface"
)

// Version is set when it is built.
var Version = "dev"

func main() {
	at := flag.String("cast", "", "where BRUH Cast is, host:port, when the settings do not say")
	flag.Parse()
	slog.SetDefault(slog.New(slog.NewTextHandler(os.Stderr, nil)))
	// Pages and pictures are megabytes, and an Echo Show has one gigabyte for everything.
	debug.SetGCPercent(40)
	debug.SetMemoryLimit(96 << 20)
	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGTERM, syscall.SIGINT)
	defer stop()
	if err := run(ctx, *at); err != nil && ctx.Err() == nil {
		slog.Error("Stopped", "err", err)
		os.Exit(1)
	}
}

type program struct {
	api  *addonapi.Client
	link *cast.Link
	at   string // the address the install came with
	name string

	// What Cast last said, kept while the glass is not ours.
	room   *surface.Room
	states map[string]surface.State
	clock  string
	half   string
	date   string
	charts map[string]surface.Chart
	up     bool // Cast is reached
	house  bool // and Home Assistant answers it
	told   string
	idle   time.Duration

	// While the glass is ours.
	glass   screen.Screen
	surface *surface.Surface
	can     bool      // the glass takes a frame now
	changed bool      // something may look different
	want    time.Time // until when the glass is asked for again
	touched time.Time
	sound   *sound
	watched string // the cameras Cast was last told of

	carded bool   // the card over the clock is wanted there all the time
	card   string // the page and the card, as last set
}

func run(ctx context.Context, at string) error {
	api, err := addonapi.Dial(ctx, "")
	if err != nil {
		return err
	}
	defer api.Close()
	dir := os.Getenv("TECHO5_ADDON_STATE")
	if dir == "" {
		dir = os.Getenv("HOME")
	}
	secret, err := cast.Secret(dir)
	if err != nil {
		return err
	}
	w := api.Welcome()
	name := w.Device.Name
	if name == "" {
		name = "TECHO5 device"
	}
	p := &program{api: api, at: at, name: name, states: map[string]surface.State{}, charts: map[string]surface.Chart{}, idle: 5 * time.Minute, house: true}
	p.link = cast.New(cast.Hello{Secret: secret, Name: name, Width: w.Device.Width, Height: w.Device.Height, Version: Version})
	p.settings(w.Settings)
	go p.link.Run(ctx)
	defer p.release(false)
	return p.loop(ctx)
}

func (p *program) settings(v map[string]any) {
	to, _ := v["address"].(string)
	if to = cast.Address(to); to == "" {
		to = cast.Address(p.at)
	}
	p.told = ""
	if to == "" {
		p.told = "Give the address of BRUH Cast in this add-on's settings."
	}
	p.link.To(to)
}

func (p *program) loop(ctx context.Context) error {
	panel, screens, events := p.api.WatchPanel(), p.api.WatchScreen(), p.api.Events()
	p.page()
	second := time.NewTicker(time.Second)
	defer second.Stop()
	for {
		var again <-chan time.Time
		if !p.want.IsZero() {
			again = time.After(400 * time.Millisecond)
		}
		var ready <-chan bool
		if p.glass != nil && !p.can {
			ready = p.glass.Ready()
		}
		// Whatever has come is taken in before a frame is drawn, so the frame is the newest.
		var wake chan struct{}
		if p.glass != nil && p.can && p.changed {
			wake = make(chan struct{})
			close(wake)
		}
		select {
		case ev, ok := <-panel:
			if !ok {
				return errors.New("the device went away")
			}
			p.panel(ev)
			continue
		case s := <-p.link.Said():
			p.said(s)
			continue
		default:
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-p.api.Done():
			return errors.Join(errors.New("the device went away"), p.api.Err())
		case ev, ok := <-panel:
			if ok {
				p.panel(ev)
			}
		case ev, ok := <-screens:
			if ok && ev.Event == addonapi.EventScreenState && ev.State.On == addonapi.OnPage && ev.State.Shown {
				p.open(ctx) // somebody tapped the tile or the card
			} else if ok && ev.Event == addonapi.EventTouch {
				p.open(ctx)
			}
		case ev, ok := <-events:
			if ok {
				p.event(ctx, ev)
			}
		case s := <-p.link.Said():
			p.said(s)
		case whole, ok := <-ready:
			if !ok {
				p.release(true)
				continue
			}
			p.can = true
			if !whole {
				p.surface.Redraw()
				p.changed = true
			}
		case <-wake:
			p.draw()
		case <-again:
			till := p.want
			if p.open(ctx); !p.want.IsZero() && time.Now().Before(till) {
				p.want = till
			} else {
				p.want = time.Time{}
			}
		case <-second.C:
			if p.glass != nil {
				p.changed = true
				if p.idle > 0 && !p.surface.Touched() && time.Since(p.touched) > p.idle {
					p.release(true)
				}
			}
		}
	}
}

func (p *program) event(ctx context.Context, ev addonapi.Event) {
	switch ev.Event {
	case addonapi.EventCommand:
		var c addonapi.CommandEvent
		if ev.Decode(&c) != nil {
			return
		}
		switch c.Command {
		case "open":
			// A command while somebody talks to the device is answered first; the glass comes after.
			_ = p.api.ReplyCommand(ctx, c.Call, true, "")
			p.open(ctx)
		case "close":
			p.release(true)
			_ = p.api.ReplyCommand(ctx, c.Call, true, "")
		}
	case addonapi.EventSettings:
		var v map[string]any
		if ev.Decode(&v) == nil {
			p.settings(v)
			p.page()
		}
	}
}

// lease is panel.take's answer; an app that shakes its tablet says so in it.
type lease struct {
	addonapi.PanelLease
	Buzz bool `json:"buzz"`
}

// open takes the glass. While somebody talks to the device it is refused, and asked again once they
// have finished: the asking stays good until then.
func (p *program) open(ctx context.Context) {
	p.want = time.Time{}
	if p.glass != nil {
		p.touched = time.Now()
		return
	}
	var lent lease
	if err := p.api.Call(ctx, addonapi.OpPanelTake, addonapi.None{}, &lent); err != nil {
		var e *addonapi.Error
		if errors.As(err, &e) && e.Code == addonapi.CodeBusy && strings.Contains(e.Message, "(voice)") {
			p.want = time.Now().Add(30 * time.Second)
			return
		}
		slog.Warn("The device keeps its screen", "err", err)
		return
	}
	at := screen.Lease{Kind: lent.Kind, Device: lent.Device, Seat: lent.SeatSocket,
		Width: lent.Width, Height: lent.Height, Rotation: lent.Rotation, Buzz: lent.Buzz}
	var err error
	p.glass, err = screen.Open(at)
	if err != nil {
		p.glass = nil
		slog.Error("The screen could not be drawn on", "err", err, "kind", at.Kind)
		_ = p.api.PanelRelease(ctx)
		_ = p.api.CloseScreen(ctx)
		return
	}
	w, h := at.Upright()
	slog.Info("The controls are up", "kind", at.Kind, "width", w, "height", h)
	if p.surface == nil || p.surface.Canvas.Rect.Dx() != w || p.surface.Canvas.Rect.Dy() != h {
		p.surface = surface.New(w, h)
	}
	p.surface.Letgo()
	p.surface.Page(0)
	p.surface.Redraw()
	p.sound = newSound(lent.AudioSocket)
	glass, sound := p.glass, p.sound
	p.surface.Click = func(k float64) {
		sound.play(k)
		glass.Buzz(int(10 + 10*k*k))
	}
	p.surface.Send = func(c surface.Command) { p.link.Send(c) }
	p.link.Send(map[string]bool{"up": true})
	p.refresh()
	p.can, p.changed, p.touched = false, true, time.Now()
}

// release puts the glass down, before the device is told, as it wants it.
func (p *program) release(say bool) {
	if p.glass == nil {
		return
	}
	p.glass.Close()
	p.sound.close()
	p.glass, p.can = nil, false
	p.surface.Letgo()
	p.watch()
	p.link.Send(map[string]bool{"up": false})
	if say {
		ctx, done := context.WithTimeout(context.Background(), 3*time.Second)
		defer done()
		_ = p.api.PanelRelease(ctx)
		_ = p.api.CloseScreen(ctx)
	}
}

func (p *program) panel(ev addonapi.PanelEvent) {
	if p.glass == nil {
		return
	}
	switch ev.Event {
	case addonapi.EventPanelState:
		if !ev.State.Active {
			slog.Info("The device took its screen back", "why", ev.State.Reason)
			p.release(false)
			if ev.State.Reason == addonapi.PanelReasonVoice || ev.State.Reason == addonapi.PanelReasonPreempted {
				p.link.Send(map[string]string{"gone": ev.State.Reason})
				return
			}
			go func() {
				ctx, done := context.WithTimeout(context.Background(), 3*time.Second)
				defer done()
				_ = p.api.CloseScreen(ctx)
			}()
		}
	case addonapi.EventPanelKey:
		if ev.Key.Key == addonapi.PanelKeyBack {
			p.release(true)
		}
	case addonapi.EventPanelTouch:
		t := ev.Touch
		p.touched = time.Now()
		switch t.Phase {
		case addonapi.PanelTouchDown:
			p.surface.Down(t.ID, t.X, t.Y)
		case addonapi.PanelTouchMove:
			p.surface.Move(t.ID, t.X, t.Y)
		case addonapi.PanelTouchUp:
			p.surface.Up(t.ID, false)
		default:
			p.surface.Up(t.ID, true)
		}
		p.changed = true
	}
}

// watch tells Cast which cameras are looked at, when that is another one.
func (p *program) watch() {
	var now map[string][3]int
	if p.glass != nil {
		now = p.surface.Watching()
	}
	if is := fmt.Sprint(now); is != p.watched {
		p.watched = is
		if now == nil {
			now = map[string][3]int{}
		}
		p.link.Send(map[string]any{"watch": now})
	}
}

func (p *program) said(s cast.Said) {
	if s.Frame != nil {
		if p.glass != nil {
			p.surface.SetFrame(s.Frame.Camera, s.Frame.Large, s.Frame.Image)
			p.changed = true
		}
		if s.Frame.Large {
			p.link.Send(map[string]bool{"got": true})
		}
		return
	}
	if s.Up != nil {
		p.up, p.watched = *s.Up, fmt.Sprint(map[string][3]int(nil))
		if p.up {
			p.link.Send(map[string]bool{"up": p.glass != nil})
		}
	}
	if s.House != nil {
		p.house = *s.House
	}
	if s.Idle != nil {
		p.idle = time.Duration(*s.Idle) * time.Second
	}
	if s.Card != nil {
		p.carded = *s.Card
	}
	if s.Clock != "" {
		p.clock = s.Clock
	}
	if s.Half != nil {
		p.half = *s.Half
	}
	if s.Date != "" {
		p.date = s.Date
	}
	for key, c := range s.Charts {
		p.charts[key] = c
	}
	switch {
	case s.Code != "":
		p.room, p.told = nil, "In BRUH Cast, let in the screen with the code "+s.Code[:3]+" "+s.Code[3:]
	case s.Problem != "":
		p.room, p.told = nil, s.Problem
	case s.Room != nil:
		p.room, p.told = s.Room, ""
	}
	for id, st := range s.States {
		p.states[id] = st
	}
	if p.surface != nil && s.Note != "" {
		p.surface.Say(s.Note)
	}
	p.page()
	if p.glass != nil {
		if s.Room != nil || s.Code != "" || s.Problem != "" || s.Up != nil || s.House != nil {
			p.refresh()
		}
		for id, st := range s.States {
			p.surface.SetState(id, st)
		}
		for key, c := range s.Charts {
			p.surface.SetChart(key, c)
		}
		p.surface.SetClock(p.clock)
		p.surface.SetDay(p.half, p.date)
		p.changed = true
	}
}

// refresh puts everything known on the surface.
func (p *program) refresh() {
	if p.room != nil {
		p.surface.SetRoom(*p.room)
	} else {
		p.surface.SetRoom(surface.Room{Name: "Room controls", Theme: "evening"})
	}
	told := p.told
	if told == "" && !p.up {
		told = "No connection to BRUH Cast"
	} else if told == "" && !p.house {
		told = "No connection to Home Assistant"
	} else if told == "" && p.room != nil && len(p.room.Pages) == 0 {
		told = "This BRUH Cast is older than these controls"
	} else if told == "" && p.room == nil {
		told = "Asking BRUH Cast for this room"
	}
	p.surface.SetTrouble(told)
	p.surface.SetClock(p.clock)
	p.surface.SetDay(p.half, p.date)
	for key, c := range p.charts {
		p.surface.SetChart(key, c)
	}
	for id, st := range p.states {
		p.surface.SetState(id, st)
	}
}

func (p *program) draw() {
	dirty, more := p.surface.Step()
	p.watch()
	p.changed = more || p.surface.Building()
	if len(dirty) == 0 {
		if p.changed { // nothing to show yet, and something is on its way: look again soon
			time.Sleep(4 * time.Millisecond)
		}
		return
	}
	if err := p.glass.Show(p.surface.Canvas, dirty); err != nil {
		slog.Error("The screen stopped taking frames", "err", err)
		p.release(true)
		return
	}
	p.can = false
}

// page sets the add-on's own page and its line over the clock, which are only ways in.
func (p *program) page() {
	title, line := "Room controls", p.told
	if p.room != nil {
		title, line = p.room.Name, "Tap for its lights and scenes"
	}
	if line == "" {
		line = "Tap to open"
	}
	// Over the clock only when somebody has something to do, or asked for it there.
	card := p.carded || (p.room == nil && p.told != "")
	now := fmt.Sprint(title, line, card)
	if now == p.card {
		return
	}
	p.card = now
	ctx, done := context.WithTimeout(context.Background(), 5*time.Second)
	defer done()
	if err := p.api.SetScene(ctx, addonapi.OnPage, addonapi.Block{Type: addonapi.BlockColumn, ID: "all", Children: []addonapi.Block{
		{Type: addonapi.BlockText, ID: "title", Text: title, Size: addonapi.SizeTitle, Bold: true},
		{Type: addonapi.BlockText, ID: "line", Text: line, MaxLines: 3},
		{Type: addonapi.BlockButton, ID: "open", Label: "Open"},
	}}); err != nil {
		slog.Warn("The page was refused", "err", err)
	}
	var err error
	if card {
		err = p.api.SetScene(ctx, addonapi.OnCard, addonapi.Block{Type: addonapi.BlockColumn, ID: "card", Children: []addonapi.Block{
			{Type: addonapi.BlockText, ID: "name", Text: title, Bold: true},
			{Type: addonapi.BlockText, ID: "what", Text: line, Size: addonapi.SizeSmall},
		}})
	} else {
		err = p.api.ClearCard(ctx)
	}
	if err != nil {
		slog.Warn("The card was refused", "err", err)
	}
}

// sound plays clicks through the device's speaker. The device counts an open connection as something
// playing and stands music down for it, so it is opened for a click and closed soon after the last.
type sound struct {
	path  string
	play_ chan float64
	once  sync.Once
}

func newSound(path string) *sound {
	s := &sound{path: path, play_: make(chan float64, 8)}
	if path != "" {
		go s.run()
	}
	return s
}

func (s *sound) play(k float64) {
	if s.path == "" {
		return
	}
	select {
	case s.play_ <- k:
	default: // a click late is worse than none
	}
}

func (s *sound) close() { s.once.Do(func() { close(s.play_) }) }

func (s *sound) run() {
	made := map[float64][]byte{}
	var conn net.Conn
	var free time.Time // when what was sent has been heard
	hush := time.NewTimer(time.Hour)
	defer func() {
		if conn != nil {
			conn.Close()
		}
	}()
	for {
		select {
		case k, ok := <-s.play_:
			if !ok {
				return
			}
			if made[k] == nil {
				made[k] = surface.Click(k)
			}
			b := made[k]
			now := time.Now()
			if free.Sub(now) > 60*time.Millisecond {
				continue
			}
			if conn == nil {
				c, err := net.DialTimeout("unix", s.path, time.Second)
				if err != nil {
					slog.Warn("No sound", "err", err)
					continue
				}
				conn = c
			}
			_ = conn.SetWriteDeadline(now.Add(200 * time.Millisecond))
			if _, err := conn.Write(b); err != nil {
				conn.Close()
				conn = nil
				continue
			}
			if free.Before(now) {
				free = now
			}
			free = free.Add(time.Duration(len(b)/4) * time.Second / surface.Rate)
			hush.Reset(1500 * time.Millisecond)
		case <-hush.C:
			if conn != nil {
				conn.Close()
				conn = nil
			}
		}
	}
}
