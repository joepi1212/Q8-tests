package main

import (
	"crypto/rand"
	"embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

//go:embed fixture.json
var assets embed.FS

type Obj map[string]any
type Layer struct {
	ID       int `json:"layerId"`
	Identity struct {
		Type   int `json:"type"`
		Scene  int `json:"sceneType"`
		Screen int `json:"attachScreenId"`
	} `json:"layerIdObj"`
	Window Obj             `json:"window"`
	Source Obj             `json:"source"`
	Border Obj             `json:"border"`
	UMD    []Obj           `json:"UMD"`
	Aspect Obj             `json:"aspectRatio"`
	Enable int             `json:"enable"`
	Raw    json.RawMessage `json:"raw,omitempty"`
}
type Preset struct {
	ID      string  `json:"id"`
	Name    string  `json:"name"`
	Project string  `json:"project"`
	Frame   string  `json:"frame"`
	Screen  int     `json:"screen"`
	Saved   string  `json:"saved"`
	Layers  []Layer `json:"layers"`
}
type PlanStep struct {
	Method string `json:"method"`
	Path   string `json:"path"`
	Body   any    `json:"body"`
}
type State struct {
	Presets       []Preset       `json:"presets"`
	Recovery      map[int]Preset `json:"recovery"`
	Active        map[int]string `json:"active"`
	LocalRecovery map[int]Preset `json:"localRecovery"`
	Sim           []Layer        `json:"sim"`
}
type App struct {
	mu             sync.Mutex
	state          State
	dir, key       string
	verifyIdentity func(int) error
}

func uid() string {
	b := make([]byte, 16)
	if _, err := rand.Read(b); err != nil {
		panic(err)
	}
	return hex.EncodeToString(b)
}
func clone[T any](v T) T {
	b, _ := json.Marshal(v)
	var out T
	if e := json.Unmarshal(b, &out); e != nil {
		panic(e)
	}
	return out
}
func num(v any) int       { x, _ := v.(float64); return int(x) }
func screenOK(s int) bool { return s == 4096 || s == 4097 }
func safe(l Layer, s int) bool {
	return screenOK(s) && l.ID > 0 && l.Identity.Type == 8 && l.Identity.Scene == 2 && l.Identity.Screen == s
}
func valid(l Layer, s int) bool {
	if !safe(l, s) || l.Window == nil || l.Source == nil {
		return false
	}
	for _, k := range []string{"x", "y", "width", "height"} {
		if _, ok := l.Window[k].(float64); !ok {
			return false
		}
	}
	return num(l.Window["x"]) >= 0 && num(l.Window["y"]) >= 0 && num(l.Window["width"]) > 0 && num(l.Window["height"]) > 0
}
func selectLayers(all []Layer, s int) []Layer {
	out := []Layer{}
	for _, l := range all {
		if safe(l, s) {
			out = append(out, l)
		}
	}
	return clone(out)
}
func decodeLayers(raw []json.RawMessage) ([]Layer, error) {
	out := []Layer{}
	for _, r := range raw {
		var l Layer
		if e := json.Unmarshal(r, &l); e != nil {
			return nil, e
		}
		l.Raw = r
		out = append(out, l)
	}
	return out, nil
}
func loadFixture() []Layer {
	b, _ := assets.ReadFile("fixture.json")
	var raw []json.RawMessage
	json.Unmarshal(b, &raw)
	l, e := decodeLayers(raw)
	if e != nil {
		panic(e)
	}
	return l
}
func (a *App) save() error {
	b, e := json.MarshalIndent(a.state, "", "  ")
	if e != nil {
		return e
	}
	f, e := os.CreateTemp(a.dir, "state-*.tmp")
	if e != nil {
		return e
	}
	n := f.Name()
	defer os.Remove(n)
	if _, e = f.Write(b); e != nil {
		f.Close()
		return e
	}
	if e = f.Sync(); e != nil {
		f.Close()
		return e
	}
	if e = f.Close(); e != nil {
		return e
	}
	return os.Rename(n, filepath.Join(a.dir, "state.json"))
}
func newApp(dir string) (*App, error) {
	if e := os.MkdirAll(dir, 0700); e != nil {
		return nil, e
	}
	a := &App{dir: dir, key: uid(), verifyIdentity: verifyLocalResearch, state: State{Presets: []Preset{}, Recovery: map[int]Preset{}, Active: map[int]string{}, Sim: loadFixture()}}
	b, e := os.ReadFile(filepath.Join(dir, "state.json"))
	if e == nil {
		if e = json.Unmarshal(b, &a.state); e != nil {
			return nil, e
		}
	} else if !os.IsNotExist(e) {
		return nil, e
	}
	if a.state.Active == nil {
		a.state.Active = map[int]string{}
	}
	if a.state.LocalRecovery == nil {
		a.state.LocalRecovery = map[int]Preset{}
	}
	if a.state.Recovery == nil {
		a.state.Recovery = map[int]Preset{}
	}
	return a, nil
}
func captureLocal(port int, token string) ([]Layer, error) {
	return captureLocalTimeout(port, token, 5*time.Second)
}
func captureLocalTimeout(port int, token string, timeout time.Duration) ([]Layer, error) {
	if port < 1 || port > 65535 {
		return nil, errors.New("Invalid simulator port")
	}
	base := "http://127.0.0.1:" + strconv.Itoa(port)
	client := http.Client{Timeout: timeout, Transport: &http.Transport{Proxy: nil}, CheckRedirect: func(*http.Request, []*http.Request) error { return errors.New("Redirect blocked") }}
	defer client.CloseIdleConnections()
	req, _ := http.NewRequest("GET", base+"/unico/v1/layers/list-detail", nil)
	req.Header.Set("Accept", "application/json")
	req.Header.Set("X-Client-Type", "pc")
	req.Header.Set("Clienttype", "8")
	req.Header.Set("Ip", "127.0.0.1")
	req.Header.Set("Port", strconv.Itoa(port))
	req.Header.Set("Protocol", "http")
	req.Header.Set("Requestid", uid())
	req.Header.Set("Seq", "0")
	if token != "" {
		req.Header.Set("Authorization", token)
	}
	res, e := client.Do(req)
	if e != nil {
		return nil, e
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return nil, fmt.Errorf("Simulator returned HTTP %d", res.StatusCode)
	}
	var v struct {
		Code    *int   `json:"code"`
		Message string `json:"message"`
		Data    struct {
			List       []json.RawMessage `json:"list"`
			TotalPage  int               `json:"totalPage"`
			TotalCount int               `json:"totalCount"`
		} `json:"data"`
	}
	if e = json.NewDecoder(io.LimitReader(res.Body, 20<<20)).Decode(&v); e != nil {
		return nil, e
	}
	if v.Code == nil || *v.Code != 0 || v.Data.List == nil {
		return nil, errors.New("Simulator did not return a successful layer list; check authorization")
	}
	if v.Data.TotalPage > 1 || v.Data.TotalCount > len(v.Data.List) {
		return nil, errors.New("Incomplete paginated data; capture blocked")
	}
	return decodeLayers(v.Data.List)
}
func makePlan(p Preset) ([]PlanStep, error) { // Non-executable preview: IDs must be allocated by actual device before attribute commands.
	out := []PlanStep{}
	for i, l := range p.Layers {
		if !valid(l, p.Screen) {
			return nil, errors.New("Invalid MVR layer")
		}
		g, ok := l.Source["general"].(map[string]any)
		if !ok {
			return nil, errors.New("Missing source general")
		}
		if _, ok = g["sourceId"].(float64); !ok {
			return nil, errors.New("Missing numeric source ID")
		}
		if _, ok = g["sourceType"].(float64); !ok {
			return nil, errors.New("Missing numeric source type")
		}
		source := Obj{"sourceId": g["sourceId"], "sourceType": g["sourceType"]}
		ref := fmt.Sprintf("NEW_LAYER_%d", i+1)
		out = append(out, PlanStep{"PUT", "/unico/v1/layers/create", Obj{"window": l.Window, "locked": l.Aspect["locked"], "aspectRatio": l.Aspect, "layerIdObj": Obj{"type": 8, "sceneType": 2, "attachScreenType": 0, "attachScreenId": p.Screen, "screenGuid": "RESOLVE_TARGET_SCREEN_GUID"}, "general": Obj{"name": fmt.Sprintf("MVR-preset-%d", i+1)}, "namePrefix": "Layer", "source": Obj{"general": source, "primary": source}}})
		for _, x := range []struct {
			path, key string
			value     any
		}{{"border", "border", l.Border}, {"umd", "UMD", l.UMD}} {
			if x.value != nil {
				out = append(out, PlanStep{"PUT", "/unico/v1/layers/" + x.path, []Obj{{"layerId": ref, x.key: x.value}}})
			}
		}
	}
	return out, nil
}
func same(a, b []Layer) bool { return reflect.DeepEqual(a, b) }
func (a *App) handler(w http.ResponseWriter, r *http.Request) {
	host, _, e := net.SplitHostPort(r.Host)
	if e != nil || host != "127.0.0.1" {
		http.Error(w, "invalid host", 403)
		return
	}
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	w.Header().Set("Referrer-Policy", "no-referrer")
	w.Header().Set("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
	if r.URL.Path != "/api" || r.Method != "POST" || r.Header.Get("X-MVR-Key") != a.key {
		http.Error(w, "forbidden", 403)
		return
	}
	var q struct {
		Action, Name, Project, Frame, ID, Token string
		Screen, Port                            int
		ConfirmSimulator                        bool // legacy field ignored
		Layers                                  []Layer
	}
	if e := json.NewDecoder(http.MaxBytesReader(w, r.Body, 20<<20)).Decode(&q); e != nil {
		http.Error(w, "bad request", 400)
		return
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	w.Header().Set("Content-Type", "application/json")
	fail := func(e error) { w.WriteHeader(400); json.NewEncoder(w).Encode(Obj{"error": e.Error()}) }
	if !screenOK(q.Screen) {
		fail(errors.New("Invalid MVR screen"))
		return
	}
	old := clone(a.state)
	var result any
	mut := false
	switch q.Action {
	case "state":
	case "identity":
		if e := a.verifyIdentity(q.Port); e != nil {
			fail(e)
			return
		}
		result = serialScope
	case "discover":
		d, e := discoverLocal(q.Screen)
		if e != nil {
			fail(e)
			return
		}
		d.IdentityError = ""
		if e = a.verifyIdentity(d.Port); e != nil {
			d.IdentityError = e.Error()
		} else {
			d.Verified = true
			d.Serial = researchSN
		}
		result = d
	case "read":
		all, e := captureLocal(q.Port, q.Token)
		if e != nil {
			fail(e)
			return
		}
		result = selectLayers(all, q.Screen)
	case "capture":
		l := selectLayers(a.state.Sim, q.Screen)
		frame := "Offline demo"
		if q.Frame == "local" {
			all, e := captureLocal(q.Port, q.Token)
			if e != nil {
				fail(e)
				return
			}
			if e = a.verifyIdentity(q.Port); e != nil {
				fail(e)
				return
			}
			l = selectLayers(all, q.Screen)
			frame = serialScope
		}
		if strings.TrimSpace(q.Name) == "" || strings.TrimSpace(q.Project) == "" {
			fail(errors.New("Enter preset and project names"))
			return
		}
		if len(l) == 0 {
			fail(errors.New("No MVR layers returned; empty capture blocked"))
			return
		}
		for _, x := range l {
			if !valid(x, q.Screen) {
				fail(errors.New("Invalid layer data"))
				return
			}
		}
		p := Preset{uid(), q.Name, q.Project, frame, q.Screen, time.Now().Format(time.RFC3339), l}
		a.state.Presets = append(a.state.Presets, p)
		mut = true
		result = p
	case "demo": // generate alternate offline looks from capture, without external writes.
		l := selectLayers(loadFixture(), q.Screen)
		if len(l) > 4 {
			l = l[:4]
		}
		for i := range l {
			l[i].Window = Obj{"x": float64((i % 2) * 960), "y": float64((i / 2) * 540), "width": float64(960), "height": float64(540)}
		}
		a.replace(q.Screen, l)
		delete(a.state.Active, q.Screen)
		mut = true
	case "reset":
		a.replace(q.Screen, selectLayers(loadFixture(), q.Screen))
		delete(a.state.Active, q.Screen)
		mut = true
	case "recall", "plan", "delete", "adopt-legacy", "rename":
		idx := -1
		for i, p := range a.state.Presets {
			if p.ID == q.ID && p.Screen == q.Screen {
				idx = i
				break
			}
		}
		if idx < 0 {
			fail(errors.New("Preset not found for selected MVR"))
			return
		}
		p := a.state.Presets[idx]
		if q.Action == "adopt-legacy" {
			if q.Frame != "local" || !strings.HasPrefix(p.Frame, localScope) || p.Project != q.Project {
				fail(errors.New("Select a legacy local preset in this project"))
				return
			}
			if e := a.verifyIdentity(q.Port); e != nil {
				fail(e)
				return
			}
			if e := validateSet(p.Layers, q.Screen); e != nil {
				fail(e)
				return
			}
			// Explicit adoption of one legacy look: preserve original and do not write to device.
			p.ID = uid()
			p.Frame = serialScope
			p.Saved = time.Now().Format(time.RFC3339)
			a.state.Presets = append(a.state.Presets, p)
			mut = true
			result = p
			break
		}
		if q.Action == "plan" {
			v, e := makePlan(p)
			if e != nil {
				fail(e)
				return
			}
			result = v
			break
		}
		if q.Action == "rename" {
			name := strings.TrimSpace(q.Name)
			if name == "" || p.Project != q.Project || p.Frame != serialScope || q.Frame != "local" {
				fail(errors.New("Invalid name or preset scope"))
				return
			}
			if e := a.verifyIdentity(q.Port); e != nil {
				fail(e)
				return
			}
			a.state.Presets[idx].Name = name
			mut = true
			break
		}
		if q.Action == "delete" {
			a.state.Presets = append(a.state.Presets[:idx], a.state.Presets[idx+1:]...)
			if a.state.Active[q.Screen] == p.ID {
				delete(a.state.Active, q.Screen)
			}
			mut = true
			break
		}
		if q.Frame == "local" {
			if p.Frame != serialScope || p.Project != q.Project {
				fail(errors.New("Select a preset bound to the verified research simulator and project"))
				return
			}
			if e := a.verifyIdentity(q.Port); e != nil {
				fail(e)
				return
			}
			d, e := newLocalDevice(q.Port, q.Token)
			if e != nil {
				fail(e)
				return
			}
			before, e := d.read()
			if e != nil {
				fail(e)
				return
			}
			if e = validateSet(p.Layers, q.Screen); e != nil {
				fail(e)
				return
			}
			if e = validateSet(selectLayers(before, q.Screen), q.Screen); e != nil {
				fail(e)
				return
			}
			a.state.LocalRecovery[q.Screen] = Preset{Screen: q.Screen, Frame: p.Frame, Project: p.Project, Name: "Recovery before " + p.Name, Saved: time.Now().Format(time.RFC3339), Layers: selectLayers(before, q.Screen)}
			if e = a.save(); e != nil {
				a.state = old
				fail(e)
				return
			}
			result, e = d.apply(q.Screen, p.Layers, before)
			if e != nil {
				fail(fmt.Errorf("Recall stopped: %w. Recovery snapshot saved. Refresh before Undo.", e))
				return
			}
			break
		}
		if p.Frame != "Offline demo" {
			fail(errors.New("Local presets cannot be recalled in offline demo mode"))
			return
		}
		for _, l := range p.Layers {
			if !valid(l, q.Screen) {
				fail(errors.New("Invalid target layer"))
				return
			}
		}
		a.state.Recovery[q.Screen] = Preset{Screen: q.Screen, Layers: selectLayers(a.state.Sim, q.Screen)}
		a.replace(q.Screen, p.Layers)
		if !same(selectLayers(a.state.Sim, q.Screen), p.Layers) {
			a.state = old
			fail(errors.New("Recall verification failed"))
			return
		}
		a.state.Active[q.Screen] = p.ID
		mut = true
	case "undo":
		if q.Frame == "local" {
			p, ok := a.state.LocalRecovery[q.Screen]
			if !ok || p.Frame != serialScope || p.Project != q.Project {
				fail(errors.New("No matching simulator recovery for this project"))
				return
			}
			if e := a.verifyIdentity(q.Port); e != nil {
				fail(e)
				return
			}
			d, e := newLocalDevice(q.Port, q.Token)
			if e != nil {
				fail(e)
				return
			}
			before, e := d.read()
			if e != nil {
				fail(e)
				return
			}
			result, e = d.apply(q.Screen, p.Layers, before)
			if e != nil {
				fail(e)
				return
			}
			delete(a.state.LocalRecovery, q.Screen)
			mut = true
			break
		}
		p, ok := a.state.Recovery[q.Screen]
		if !ok {
			fail(errors.New("No recovery snapshot"))
			return
		}
		a.replace(q.Screen, p.Layers)
		delete(a.state.Recovery, q.Screen)
		delete(a.state.Active, q.Screen)
		mut = true
	default:
		fail(errors.New("Unknown action"))
		return
	}
	if mut {
		if e := a.save(); e != nil {
			a.state = old
			fail(e)
			return
		}
	}
	json.NewEncoder(w).Encode(Obj{"state": a.state, "result": result, "directory": a.dir})
}
func (a *App) replace(s int, l []Layer) {
	out := []Layer{}
	for _, x := range a.state.Sim {
		if !safe(x, s) {
			out = append(out, x)
		}
	}
	out = append(out, clone(l)...)
	sort.SliceStable(out, func(i, j int) bool { return out[i].Identity.Screen < out[j].Identity.Screen })
	a.state.Sim = out
}
