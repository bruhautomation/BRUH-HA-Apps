package surface

import (
	"embed"
	"image"
	"math"

	"golang.org/x/image/font"
	"golang.org/x/image/font/opentype"
	"golang.org/x/image/math/fixed"
	"golang.org/x/image/vector"
)

// The drawing: shapes, shadows and words, made once when a look is built, and the few loops that put
// them on the canvas. Everything on the canvas is opaque; a sprite is premultiplied.

//go:embed fonts/*.ttf
var fontFiles embed.FS

type rgb struct{ r, g, b uint8 }

func hex(v uint32) rgb { return rgb{uint8(v >> 16), uint8(v >> 8), uint8(v)} }

func mix(a, b rgb, t float64) rgb {
	m := func(x, y uint8) uint8 { return uint8(math.Round(float64(x) + (float64(y)-float64(x))*t)) }
	return rgb{m(a.r, b.r), m(a.g, b.g), m(a.b, b.b)}
}

// ink is the color of a shape at a place, and how much of it there is, 0 to 1.
type ink func(x, y int) (rgb, float64)

func flat(c rgb, a float64) ink { return func(int, int) (rgb, float64) { return c, a } }

// grade runs down from top to bottom through stops placed at 0 to 1.
func grade(top, bottom float64, at []float64, c []rgb) ink {
	return func(_, y int) (rgb, float64) {
		t := (float64(y) + .5 - top) / (bottom - top)
		if t <= at[0] {
			return c[0], 1
		}
		for i := 1; i < len(at); i++ {
			if t <= at[i] {
				return mix(c[i-1], c[i], (t-at[i-1])/(at[i]-at[i-1])), 1
			}
		}
		return c[len(c)-1], 1
	}
}

type box struct{ x, y, w, h float64 }

func (b box) in(d float64) box            { return box{b.x + d, b.y + d, b.w - 2*d, b.h - 2*d} }
func (b box) move(dx, dy float64) box     { return box{b.x + dx, b.y + dy, b.w, b.h} }
func (b box) has(x, y float64) bool       { return x >= b.x && y >= b.y && x < b.x+b.w && y < b.y+b.h }
func (b box) mid() (float64, float64)     { return b.x + b.w/2, b.y + b.h/2 }
func (b box) grow(l, t, r, d float64) box { return box{b.x - l, b.y - t, b.w + l + r, b.h + t + d} }
func (b box) rect() image.Rectangle {
	return image.Rect(int(math.Floor(b.x)), int(math.Floor(b.y)), int(math.Ceil(b.x+b.w)), int(math.Ceil(b.y+b.h)))
}

// pen is what a rasterizer is to a path, so a path can be turned on its way there.
type pen interface {
	MoveTo(x, y float32)
	LineTo(x, y float32)
	CubeTo(bx, by, cx, cy, dx, dy float32)
	ClosePath()
}

// path adds a shape to a rasterizer whose corner is at ox, oy.
type path func(z pen, ox, oy float64)

func round(b box, r float64) path {
	r = min(r, b.w/2, b.h/2)
	return func(z pen, ox, oy float64) {
		const k = 0.5523
		x0, y0 := b.x-ox, b.y-oy
		x1, y1 := x0+b.w, y0+b.h
		p := func(x, y float64) (float32, float32) { return float32(x), float32(y) }
		curve := func(ax, ay, bx, by, cx, cy float64) {
			z.CubeTo(float32(ax), float32(ay), float32(bx), float32(by), float32(cx), float32(cy))
		}
		q := r * (1 - k)
		z.MoveTo(p(x0+r, y0))
		z.LineTo(p(x1-r, y0))
		curve(x1-q, y0, x1, y0+q, x1, y0+r)
		z.LineTo(p(x1, y1-r))
		curve(x1, y1-q, x1-q, y1, x1-r, y1)
		z.LineTo(p(x0+r, y1))
		curve(x0+q, y1, x0, y1-q, x0, y1-r)
		z.LineTo(p(x0, y0+r))
		curve(x0, y0+q, x0+q, y0, x0+r, y0)
		z.ClosePath()
	}
}

// bar is a rounded line from one point to another.
func bar(ax, ay, bx, by, wide float64) path {
	return func(z pen, ox, oy float64) {
		l := math.Hypot(bx-ax, by-ay)
		if l == 0 {
			return
		}
		dx, dy := (bx-ax)/l*wide/2, (by-ay)/l*wide/2
		const n = 8
		first := true
		arc := func(cx, cy, from float64) {
			for i := 0; i <= n; i++ {
				a := from + math.Pi*float64(i)/n
				x, y := float32(cx+wide/2*math.Cos(a)-ox), float32(cy+wide/2*math.Sin(a)-oy)
				if first {
					z.MoveTo(x, y)
					first = false
				} else {
					z.LineTo(x, y)
				}
			}
		}
		t := math.Atan2(dy, dx)
		arc(bx, by, t-math.Pi/2)
		arc(ax, ay, t+math.Pi/2)
		z.ClosePath()
	}
}

// mask is a shape's cover over r.
func mask(r image.Rectangle, p path) *image.Alpha {
	out := image.NewAlpha(r)
	if r.Empty() {
		return out
	}
	z := vector.NewRasterizer(r.Dx(), r.Dy())
	p(z, float64(r.Min.X), float64(r.Min.Y))
	z.Draw(out, r, image.Opaque, image.Point{})
	return out
}

// blur softens a mask as a CSS shadow of that blur does: three passes of a box.
func blur(m *image.Alpha, by float64) {
	d := int(math.Round(by / 2 * 1.2))
	if d < 1 {
		return
	}
	w, h := m.Rect.Dx(), m.Rect.Dy()
	tmp := make([]uint8, max(w, h))
	line := func(at func(int) *uint8, n int) {
		sum := 0
		for i := -d; i <= d; i++ {
			if i >= 0 && i < n {
				sum += int(*at(i))
			}
		}
		for i := 0; i < n; i++ {
			tmp[i] = uint8(sum / (2*d + 1))
			if j := i + d + 1; j < n {
				sum += int(*at(j))
			}
			if j := i - d; j >= 0 {
				sum -= int(*at(j))
			}
		}
		for i := 0; i < n; i++ {
			*at(i) = tmp[i]
		}
	}
	for pass := 0; pass < 2; pass++ {
		for y := 0; y < h; y++ {
			row := m.Pix[y*m.Stride:]
			line(func(i int) *uint8 { return &row[i] }, w)
		}
		for x := 0; x < w; x++ {
			line(func(i int) *uint8 { return &m.Pix[i*m.Stride+x] }, h)
		}
	}
}

// paint lays ink over dst where the mask is. dst may be the canvas or a sprite.
func paint(dst *image.RGBA, m *image.Alpha, c ink) {
	r := m.Rect.Intersect(dst.Rect)
	for y := r.Min.Y; y < r.Max.Y; y++ {
		d := dst.Pix[dst.PixOffset(r.Min.X, y):]
		a := m.Pix[m.PixOffset(r.Min.X, y):]
		for i := 0; i < r.Dx(); i++ {
			if a[i] == 0 {
				continue
			}
			col, much := c(r.Min.X+i, y)
			k := uint32(float64(a[i]) * much * 257)
			if k == 0 {
				continue
			}
			p := d[i*4 : i*4+4 : i*4+4]
			n := 65535 - k
			p[0] = uint8((uint32(col.r)*k + uint32(p[0])*n) / 65535)
			p[1] = uint8((uint32(col.g)*k + uint32(p[1])*n) / 65535)
			p[2] = uint8((uint32(col.b)*k + uint32(p[2])*n) / 65535)
			p[3] = uint8((255*k + uint32(p[3])*n) / 65535)
		}
	}
}

func fill(dst *image.RGBA, b box, p path, c ink) {
	paint(dst, mask(b.rect().Intersect(dst.Rect), p), c)
}

// shadow is a CSS box-shadow: moved down by dy, blurred, black.
func shadow(dst *image.RGBA, b box, r, dy, soft, much float64) {
	at := b.move(0, dy)
	m := mask(at.grow(soft, soft, soft, soft).rect(), round(at, r))
	blur(m, soft)
	paint(dst, m, flat(rgb{}, much))
}

// inset is the shadow inside a hole's top edge.
func inset(dst *image.RGBA, b box, r, dy, soft, much float64) {
	hole := mask(b.rect(), round(b, r))
	lit := mask(b.grow(soft, soft, soft, soft).rect(), round(b.move(0, dy), r))
	blur(lit, soft)
	paint(dst, hole, func(x, y int) (rgb, float64) {
		return rgb{}, much * (1 - float64(lit.AlphaAt(x, y).A)/255)
	})
}

func sprite(b box) *image.RGBA { return image.NewRGBA(b.rect()) }

// ------------------------------------------------------------- on the canvas

func copyRect(dst, src *image.RGBA, r image.Rectangle) {
	r = r.Intersect(dst.Rect).Intersect(src.Rect)
	for y := r.Min.Y; y < r.Max.Y; y++ {
		i, j := dst.PixOffset(r.Min.X, y), src.PixOffset(r.Min.X, y)
		copy(dst.Pix[i:i+r.Dx()*4], src.Pix[j:j+r.Dx()*4])
	}
}

// blit lays a sprite over dst, moved by dx, dy, inside clip.
func blit(dst, src *image.RGBA, dx, dy int, clip image.Rectangle) {
	r := src.Rect.Add(image.Pt(dx, dy)).Intersect(clip).Intersect(dst.Rect)
	for y := r.Min.Y; y < r.Max.Y; y++ {
		i, j := dst.PixOffset(r.Min.X, y), src.PixOffset(r.Min.X-dx, y-dy)
		d, s := dst.Pix[i:i+r.Dx()*4], src.Pix[j:j+r.Dx()*4]
		for x := 0; x+3 < len(d) && x+3 < len(s); x += 4 {
			switch a := s[x+3]; a {
			case 0:
			case 255:
				d[x], d[x+1], d[x+2] = s[x], s[x+1], s[x+2]
			default:
				n := 257 * uint32(255-a)
				d[x] = s[x] + uint8((uint32(d[x])*n+32768)>>16)
				d[x+1] = s[x+1] + uint8((uint32(d[x+1])*n+32768)>>16)
				d[x+2] = s[x+2] + uint8((uint32(d[x+2])*n+32768)>>16)
			}
		}
	}
}

// tint lays one color over a rectangle.
func tint(dst *image.RGBA, r image.Rectangle, c rgb, much float64) {
	r = r.Intersect(dst.Rect)
	if r.Empty() || much <= 0 {
		return
	}
	k := uint32(much * 256)
	var red, green, blue [256]uint8
	for i := range red {
		n := uint32(i) * (256 - k)
		red[i] = uint8((n + uint32(c.r)*k) >> 8)
		green[i] = uint8((n + uint32(c.g)*k) >> 8)
		blue[i] = uint8((n + uint32(c.b)*k) >> 8)
	}
	for y := r.Min.Y; y < r.Max.Y; y++ {
		i := dst.PixOffset(r.Min.X, y)
		d := dst.Pix[i : i+r.Dx()*4]
		for x := 0; x+3 < len(d); x += 4 {
			d[x], d[x+1], d[x+2] = red[d[x]], green[d[x+1]], blue[d[x+2]]
		}
	}
}

// corners puts back what was round a rounded hole after its inside was drawn square.
func corners(dst, base *image.RGBA, m *image.Alpha, r int, clip image.Rectangle) {
	for _, c := range [4]image.Rectangle{
		{Min: m.Rect.Min, Max: m.Rect.Min.Add(image.Pt(r, r))},
		{Min: image.Pt(m.Rect.Max.X-r, m.Rect.Min.Y), Max: image.Pt(m.Rect.Max.X, m.Rect.Min.Y+r)},
		{Min: image.Pt(m.Rect.Min.X, m.Rect.Max.Y-r), Max: image.Pt(m.Rect.Min.X+r, m.Rect.Max.Y)},
		{Min: m.Rect.Max.Sub(image.Pt(r, r)), Max: m.Rect.Max},
	} {
		c = c.Intersect(clip).Intersect(dst.Rect)
		for y := c.Min.Y; y < c.Max.Y; y++ {
			for x := c.Min.X; x < c.Max.X; x++ {
				a := uint32(m.Pix[m.PixOffset(x, y)])
				if a == 255 {
					continue
				}
				d, b := dst.Pix[dst.PixOffset(x, y):], base.Pix[base.PixOffset(x, y):]
				for i := 0; i < 3; i++ {
					d[i] = uint8((uint32(d[i])*a + uint32(b[i])*(255-a)) / 255)
				}
			}
		}
	}
}

// ------------------------------------------------------------------- words

type word struct {
	text  string
	size  float64
	heavy bool
	color rgb
}

// words draws text, and keeps what it drew: the same few numbers come round again and again.
type words struct {
	fonts [2]*opentype.Font
	faces map[[2]float64]font.Face
	made  map[word]*image.RGBA
}

func newWords() *words {
	w := &words{faces: map[[2]float64]font.Face{}, made: map[word]*image.RGBA{}}
	for i, name := range []string{"SemiBold", "Bold"} {
		b, err := fontFiles.ReadFile("fonts/BarlowSemiCondensed-" + name + ".ttf")
		if err != nil {
			panic(err)
		}
		if w.fonts[i], err = opentype.Parse(b); err != nil {
			panic(err)
		}
	}
	return w
}

func (w *words) face(size float64, heavy bool) font.Face {
	n := 0
	if heavy {
		n = 1
	}
	key := [2]float64{size, float64(n)}
	f := w.faces[key]
	if f == nil {
		f, _ = opentype.NewFace(w.fonts[n], &opentype.FaceOptions{Size: size, DPI: 72, Hinting: font.HintingNone})
		w.faces[key] = f
	}
	return f
}

func (w *words) width(text string, size float64, heavy bool) float64 {
	return float64(font.MeasureString(w.face(size, heavy), text)) / 64
}

// fit makes the words smaller, then shorter, until they have room.
func (w *words) fit(text string, size, room float64, heavy bool) (string, float64) {
	if have := w.width(text, size, heavy); have > room {
		size = max(size*.72, size*room/have*.99)
	}
	for r := []rune(text); w.width(text, size, heavy) > room && len(r) > 1; {
		r = r[:len(r)-1]
		text = string(r) + "…"
	}
	return text, size
}

// get is the words as a sprite whose origin is the start of their baseline.
func (w *words) get(t word) *image.RGBA {
	if s := w.made[t]; s != nil {
		return s
	}
	if len(w.made) > 500 {
		clear(w.made)
	}
	f := w.face(t.size, t.heavy)
	m := f.Metrics()
	wide := font.MeasureString(f, t.text).Ceil()
	s := image.NewRGBA(image.Rect(-2, -m.Ascent.Ceil(), wide+2, m.Descent.Ceil()))
	d := font.Drawer{Dst: s, Src: image.NewUniform(rgba(t.color)), Face: f, Dot: fixed.P(0, 0)}
	d.DrawString(t.text)
	w.made[t] = s
	return s
}

// say puts words on the canvas: at is 0 for x at their start, .5 for their middle, 1 for their end;
// y is the middle of their capitals.
func (w *words) say(dst *image.RGBA, t word, x, y, at float64, clip image.Rectangle) {
	s := w.get(t)
	x -= w.width(t.text, t.size, t.heavy) * at
	blit(dst, s, int(math.Round(x)), int(math.Round(y+t.size*.35)), clip)
}
