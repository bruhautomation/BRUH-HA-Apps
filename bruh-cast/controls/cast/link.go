// Package cast is the controls' line to the BRUH Cast app on the Home Assistant machine. Cast holds
// the sign-in to Home Assistant; the controls hold only a secret of their own, which somebody lets in
// by the code on the screen. Cast says which room this is and how its things are, and is told what
// fingers did. It checks everything: a screen can reach nothing but its own room.
package cast

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"image"
	"image/draw"
	"image/jpeg"
	"log/slog"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/gorilla/websocket"

	"github.com/bruhautomation/bruh-ha-apps/bruh-cast/controls/surface"
)

// Said is one message from Cast. What is not in it is unchanged.
type Said struct {
	// Up is said by the link itself: whether Cast is reached.
	Up *bool `json:"-"`
	// Code is what to show until somebody lets this screen in.
	Code string `json:"code"`
	// Problem is a sentence to show when there is no room to show.
	Problem string                   `json:"problem"`
	Room    *surface.Room            `json:"room"`
	States  map[string]surface.State `json:"states"`
	Clock   string                   `json:"clock"`
	Half    *string                  `json:"half"` // AM or PM, or nothing
	Date    string                   `json:"date"`
	Charts  map[string]surface.Chart `json:"charts"`
	// Frame is a camera's picture; its name ends in + when it is the large one.
	Frame *Frame `json:"-"`
	// House says whether Home Assistant answers Cast.
	House *bool `json:"house"`
	// Note is a sentence about something that did not work.
	Note string `json:"note"`
	// Idle is how many seconds without a touch the controls stay up; 0 is for ever.
	Idle *int `json:"idle"`
	// Card is whether a card over the device's clock opens them.
	Card *bool `json:"card"`
}

// Frame is one picture from a camera, ready to be drawn.
type Frame struct {
	Camera string
	Large  bool
	Image  *image.RGBA
}

// frame reads one: the length of its name, its name, a JPEG.
func frame(b []byte) *Frame {
	if len(b) < 2 || len(b) < 1+int(b[0]) {
		return nil
	}
	name, body := string(b[1:1+int(b[0])]), b[1+int(b[0]):]
	if c, err := jpeg.DecodeConfig(bytes.NewReader(body)); err != nil || c.Width > 1920 || c.Height > 1200 {
		return nil
	}
	m, err := jpeg.Decode(bytes.NewReader(body))
	if err != nil {
		return nil
	}
	f := &Frame{Image: image.NewRGBA(image.Rect(0, 0, m.Bounds().Dx(), m.Bounds().Dy()))}
	draw.Draw(f.Image, f.Image.Rect, m, m.Bounds().Min, draw.Src)
	f.Camera, f.Large = strings.CutSuffix(name, "+")
	return f
}

// Hello is who we are.
type Hello struct {
	Secret  string `json:"secret"`
	Name    string `json:"name"`
	Width   int    `json:"w"`
	Height  int    `json:"h"`
	Version string `json:"version"`
}

// Link keeps a connection to Cast for as long as its context lasts.
type Link struct {
	Hello Hello
	said  chan Said
	send  chan any
	addr  chan string
}

// New is a link that says hello as h.
func New(h Hello) *Link {
	return &Link{Hello: h, said: make(chan Said, 32), send: make(chan any, 256), addr: make(chan string, 1)}
}

// Said is what Cast says, and whether it is there.
func (l *Link) Said() <-chan Said { return l.said }

// Send passes something on, or drops it when there is nobody to hear: a command that waited for a
// connection would be done long after the finger.
func (l *Link) Send(v any) {
	select {
	case l.send <- v:
	default:
	}
}

// To sets where Cast is.
func (l *Link) To(addr string) {
	for {
		select {
		case l.addr <- addr:
			return
		case <-l.addr:
		}
	}
}

// Address makes what a person might type into host:port.
func Address(s string) string {
	s = strings.TrimSpace(s)
	for _, p := range []string{"http://", "https://", "ws://"} {
		s = strings.TrimPrefix(s, p)
	}
	s, _, _ = strings.Cut(s, "/")
	if s == "" {
		return ""
	}
	if _, _, err := net.SplitHostPort(s); err != nil {
		s = net.JoinHostPort(strings.Trim(s, "[]"), "8112")
	}
	return s
}

// Run connects, and connects again, until ctx is done.
func (l *Link) Run(ctx context.Context) {
	to, wait := "", time.Second
	for {
		if to == "" {
			select {
			case <-ctx.Done():
				return
			case to = <-l.addr:
				continue
			}
		}
		began := time.Now()
		next, err := l.once(ctx, to)
		if ctx.Err() != nil {
			return
		}
		l.tell(ctx, Said{Up: new(false)})
		if next != nil {
			to, wait = *next, time.Second
			continue
		}
		if time.Since(began) > 30*time.Second {
			wait = time.Second
		}
		slog.Info("No connection to Cast", "why", err, "again in", wait)
		select {
		case <-ctx.Done():
			return
		case to = <-l.addr:
		case <-time.After(wait):
		}
		wait = min(wait*2, 20*time.Second)
	}
}

func (l *Link) tell(ctx context.Context, s Said) {
	select {
	case l.said <- s:
	case <-ctx.Done():
	}
}

// once is one connection; it answers a new address when it ended for that.
func (l *Link) once(ctx context.Context, to string) (*string, error) {
	d := websocket.Dialer{HandshakeTimeout: 5 * time.Second}
	c, resp, err := d.DialContext(ctx, "ws://"+to+"/controls", nil)
	if err != nil {
		if resp != nil && resp.StatusCode == http.StatusNotFound {
			return nil, errors.New("this BRUH Cast is too old for room controls")
		}
		return nil, err
	}
	defer c.Close()
	c.SetReadLimit(1 << 20)
	for len(l.send) > 0 {
		<-l.send
	}
	if err := c.WriteJSON(l.Hello); err != nil {
		return nil, err
	}
	l.tell(ctx, Said{Up: new(true)})
	gone := make(chan error, 1)
	go func() {
		for {
			// Cast pings every 20 seconds; the answer goes out by itself.
			_ = c.SetReadDeadline(time.Now().Add(50 * time.Second))
			kind, b, err := c.ReadMessage()
			if err != nil {
				gone <- err
				return
			}
			if kind == websocket.BinaryMessage {
				if f := frame(b); f != nil {
					l.tell(ctx, Said{Frame: f})
				}
				continue
			}
			var s Said
			if err := json.Unmarshal(b, &s); err != nil {
				slog.Warn("Cast said something unknown", "err", err)
				continue
			}
			l.tell(ctx, s)
		}
	}()
	ping := c.PingHandler()
	c.SetPingHandler(func(s string) error {
		_ = c.SetReadDeadline(time.Now().Add(50 * time.Second))
		return ping(s)
	})
	for {
		select {
		case <-ctx.Done():
			return nil, ctx.Err()
		case err := <-gone:
			return nil, err
		case next := <-l.addr:
			if next != to {
				return &next, nil
			}
		case v := <-l.send:
			_ = c.SetWriteDeadline(time.Now().Add(5 * time.Second))
			if err := c.WriteJSON(v); err != nil {
				return nil, err
			}
		}
	}
}

// Secret is this screen's own, made once and kept in dir.
func Secret(dir string) (string, error) {
	path := filepath.Join(dir, "secret")
	if b, err := os.ReadFile(path); err == nil && len(strings.TrimSpace(string(b))) >= 32 {
		return strings.TrimSpace(string(b)), nil
	}
	b := make([]byte, 32)
	if _, err := rand.Read(b); err != nil {
		return "", err
	}
	s := base64.RawURLEncoding.EncodeToString(b)
	if err := os.WriteFile(path+".new", []byte(s+"\n"), 0o600); err != nil {
		return "", fmt.Errorf("keeping the secret: %w", err)
	}
	return s, os.Rename(path+".new", path)
}
