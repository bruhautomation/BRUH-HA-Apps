// Package screen puts a canvas on whatever a device lent us: a DRM card, a framebuffer, or an app that
// draws for us. Each shows whole frames only, and says when it wants the next, so what is drawn is
// always the newest and nothing waits in a queue.
package screen

import (
	"fmt"
	"image"
	"unsafe"
)

// Screen is a display lent to us until Close.
type Screen interface {
	// Show puts the changed rectangles of canvas on the glass. Call it only after Ready said so.
	Show(canvas *image.RGBA, changed []image.Rectangle) error
	// Ready gets a value when a frame is on its way to the glass and the next may be shown. False
	// means the picture was lost: show the whole canvas. It is closed when the screen is gone.
	Ready() <-chan bool
	// Buzz shakes the device for some milliseconds, where it can.
	Buzz(ms int)
	// Close gives the display back, and returns when nothing of ours holds it.
	Close()
}

// Lease is what panel.take answered.
type Lease struct {
	Kind, Device, Seat string
	Width, Height      int // of the panel
	Rotation           int
	Buzz               bool
}

// Upright is the size of the canvas for it.
func (l Lease) Upright() (w, h int) {
	if l.Kind != "app" && l.Rotation%180 != 0 {
		return l.Height, l.Width
	}
	return l.Width, l.Height
}

// Open takes the display.
func Open(l Lease) (Screen, error) {
	switch l.Kind {
	case "drm":
		return openDRM(l)
	case "fbdev":
		return openFB(l)
	case "app":
		return openApp(l)
	}
	return nil, fmt.Errorf("a %q display is not one these controls can draw on", l.Kind)
}

// page is one buffer of a panel, and what has changed since it was last painted.
type page struct {
	pix    []uint32
	stride int // in pixels
	stale  []image.Rectangle
	whole  bool
}

func words32(b []byte) []uint32 { return unsafe.Slice((*uint32)(unsafe.Pointer(&b[0])), len(b)/4) }

func (p *page) spoil(rs []image.Rectangle) {
	if p.whole = p.whole || len(p.stale)+len(rs) > 48; p.whole {
		p.stale = p.stale[:0]
		return
	}
	p.stale = append(p.stale, rs...)
}

// turn says how the canvas lies on the panel: 0, 90 (a finger's right is the panel's down) or 270.
type turn int

// paint brings the page up to date. swap is for a panel that wants blue in the lowest byte.
func (p *page) paint(c *image.RGBA, t turn, panelW, panelH int, swap bool) {
	rs := p.stale
	if p.whole {
		rs = []image.Rectangle{c.Rect}
	}
	src, w := words32(c.Pix), c.Stride/4
	for _, r := range rs {
		r = r.Intersect(c.Rect)
		if r.Empty() {
			continue
		}
		switch t {
		case 90: // panel (panelW-1-y, x) shows canvas (x, y)
			for x := r.Min.X; x < r.Max.X && x < panelH; x++ {
				row := p.pix[x*p.stride : x*p.stride+panelW]
				n := (r.Max.Y-1)*w + x
				line(row[panelW-r.Max.Y:panelW-r.Min.Y], src, n, -w, swap)
			}
		case 270:
			for x := r.Min.X; x < r.Max.X && x < panelH; x++ {
				y := panelH - 1 - x
				line(p.pix[y*p.stride+r.Min.Y:y*p.stride+r.Max.Y], src, r.Min.Y*w+x, w, swap)
			}
		case 180:
			for y := r.Min.Y; y < r.Max.Y; y++ {
				at := (panelH - 1 - y) * p.stride
				line(p.pix[at+panelW-r.Max.X:at+panelW-r.Min.X], src, y*w+r.Max.X-1, -1, swap)
			}
		default:
			for y := r.Min.Y; y < r.Max.Y; y++ {
				line(p.pix[y*p.stride+r.Min.X:y*p.stride+r.Max.X], src, y*w+r.Min.X, 1, swap)
			}
		}
	}
	p.stale, p.whole = p.stale[:0], false
}

func line(dst, src []uint32, at, by int, swap bool) {
	if !swap {
		for i := range dst {
			dst[i] = src[at]
			at += by
		}
		return
	}
	for i := range dst {
		v := src[at]
		dst[i] = v&0xff00ff00 | v>>16&0xff | v&0xff<<16
		at += by
	}
}
