package surface

import (
	"math"
	"math/rand/v2"
)

// Rate is the sample rate of a click: what the device's speaker takes.
const Rate = 48000

// Click is the sound of one notch, k from 0 (hardly there) to 1 (a stop): a few milliseconds of
// filtered noise, with a low knock under the strong ones. Stereo, 16 bits, little-endian.
func Click(k float64) []byte {
	n := Rate / 50
	if k > .7 {
		n = Rate * 8 / 100
	}
	rnd := rand.New(rand.NewPCG(7, uint64(k*100)))
	// a band-pass at 2100 to 3000 Hz (the audio EQ cookbook's, constant peak)
	w := 2 * math.Pi * (2100 + k*900) / Rate
	alpha := math.Sin(w) / (2 * 1.1)
	b0, a0, a1, a2 := alpha, 1+alpha, -2*math.Cos(w), 1-alpha
	var x1, x2, y1, y2, phase float64
	out := make([]byte, n*4)
	for i := range n {
		t := float64(i) / Rate
		x := (rnd.Float64()*2 - 1) * math.Exp(-t/.0022)
		y := (b0*x - b0*x2 - a1*y1 - a2*y2) / a0
		x2, x1, y2, y1 = x1, x, y1, y
		s := y * .9 * k
		if k > .7 {
			phase += 2 * math.Pi * 170 * math.Pow(70.0/170, min(t/.05, 1)) / Rate
			s += math.Sin(phase) * .32 * k * math.Pow(.003, t/.07)
		}
		v := int16(math.Max(-1, math.Min(1, s)) * 32000)
		out[i*4], out[i*4+1] = byte(v), byte(v>>8)
		out[i*4+2], out[i*4+3] = byte(v), byte(v>>8)
	}
	return out
}
