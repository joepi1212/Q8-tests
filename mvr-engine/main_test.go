package main

import (
	"bytes"
	"encoding/json"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
)

func call(t *testing.T, a *App, q Obj) *httptest.ResponseRecorder {
	t.Helper()
	b, _ := json.Marshal(q)
	r := httptest.NewRequest("POST", "http://127.0.0.1:1234/api", bytes.NewReader(b))
	r.Header.Set("X-MVR-Key", a.key)
	w := httptest.NewRecorder()
	a.handler(w, r)
	return w
}
func success(t *testing.T, w *httptest.ResponseRecorder) {
	t.Helper()
	if w.Code != 200 {
		t.Fatal(w.Code, w.Body.String())
	}
}
func TestCaptureRecallUndoIsolation(t *testing.T) {
	a, e := newApp(t.TempDir())
	if e != nil {
		t.Fatal(e)
	}
	m2 := selectLayers(a.state.Sim, 4097)
	initial := selectLayers(a.state.Sim, 4096)
	success(t, call(t, a, Obj{"action": "capture", "screen": 4096, "name": "A", "project": "P"}))
	id := a.state.Presets[0].ID
	success(t, call(t, a, Obj{"action": "demo", "screen": 4096}))
	alternate := selectLayers(a.state.Sim, 4096)
	if len(alternate) != 4 {
		t.Fatal("demo")
	}
	success(t, call(t, a, Obj{"action": "recall", "screen": 4096, "id": id}))
	if !same(initial, selectLayers(a.state.Sim, 4096)) || !same(m2, selectLayers(a.state.Sim, 4097)) {
		t.Fatal("isolation/recall")
	}
	success(t, call(t, a, Obj{"action": "undo", "screen": 4096}))
	if !same(alternate, selectLayers(a.state.Sim, 4096)) {
		t.Fatal("undo")
	}
	b, e := newApp(a.dir)
	if e != nil || len(b.state.Presets) != 1 {
		t.Fatal("persistence", e)
	}
	if _, e = os.Stat(filepath.Join(a.dir, "state.json")); e != nil {
		t.Fatal(e)
	}
}
func TestGuards(t *testing.T) {
	a, _ := newApp(t.TempDir())
	success(t, call(t, a, Obj{"action": "capture", "screen": 4096, "name": "A", "project": "P"}))
	id := a.state.Presets[0].ID
	for _, q := range []Obj{{"action": "recall", "screen": 4097, "id": id}, {"action": "recall", "screen": 4096, "id": id, "frame": "local"}, {"action": "capture", "screen": 1, "name": "bad", "project": "P"}} {
		if call(t, a, q).Code == 200 {
			t.Fatal("guard failed")
		}
	}
	r := httptest.NewRequest("POST", "http://127.0.0.1:1234/api", strings.NewReader(`{}`))
	w := httptest.NewRecorder()
	a.handler(w, r)
	if w.Code != 403 {
		t.Fatal("missing key allowed")
	}
}
func TestPlanAndCapture(t *testing.T) {
	l := loadFixture()
	p := Preset{Screen: 4096, Layers: selectLayers(l, 4096)}
	plan, e := makePlan(p)
	if e != nil || len(plan) != 36 {
		t.Fatal(len(plan), e)
	}
	if plan[0].Path != "/unico/v1/layers/create" {
		t.Fatal(plan[0])
	}
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != "GET" || r.URL.Path != "/unico/v1/layers/list-detail" {
			t.Error("unexpected request")
		}
		if r.Header.Get("Authorization") != "test-token" {
			t.Error("missing auth")
		}
		b, _ := assets.ReadFile("fixture.json")
		w.Header().Set("Content-Type", "application/json")
		w.Write([]byte(`{"code":0,"data":{"totalPage":1,"totalCount":13,"list":`))
		w.Write(b)
		w.Write([]byte(`}}`))
	}))
	defer s.Close()
	_, pstr, _ := net.SplitHostPort(strings.TrimPrefix(s.URL, "http://"))
	port, _ := strconv.Atoi(pstr)
	got, e := captureLocal(port, "test-token")
	if e != nil || len(selectLayers(got, 4097)) != 1 {
		t.Fatal(e, len(got))
	}
}

func TestLocalRecallMock(t *testing.T) {
	a, _ := newApp(t.TempDir())
	all := clone(loadFixture())
	original := selectLayers(all, 4096)
	other := selectLayers(all, 4097)
	writes := 0
	reject := ""
	maxID := 300000000
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.Method == "GET" {
			json.NewEncoder(w).Encode(Obj{"code": 0, "data": Obj{"totalPage": 1, "totalCount": len(all), "list": all}})
			return
		}
		writes++
		if r.Header.Get("Sn") != researchSN {
			t.Error("wrong serial")
		}
		if r.URL.Path == reject {
			json.NewEncoder(w).Encode(Obj{"code": -1})
			return
		}
		if r.URL.Path == "/unico/v1/layers/create" {
			var b Obj
			json.NewDecoder(r.Body).Decode(&b)
			id := b["layerIdObj"].(map[string]any)
			if num(id["attachScreenId"]) != 4096 || num(id["type"]) != 8 || num(id["sceneType"]) != 2 {
				t.Error("wrong create target")
			}
			l := clone(original[0])
			maxID++
			l.ID = maxID
			l.Window = b["window"].(map[string]any)
			l.Source = b["source"].(map[string]any)
			l.Aspect = b["aspectRatio"].(map[string]any)
			l.Raw = nil
			all = append(all, l)
		} else {
			var b []Obj
			json.NewDecoder(r.Body).Decode(&b)
			for _, row := range b {
				id := num(row["layerId"])
				idx := -1
				for i, l := range all {
					if l.ID == id {
						idx = i
						break
					}
				}
				if idx < 0 || !safe(all[idx], 4096) {
					t.Error("wrong layer target")
					json.NewEncoder(w).Encode(Obj{"code": -1})
					return
				}
				l := &all[idx]
				switch r.URL.Path {
				case "/unico/v1/layers":
					all = append(all[:idx], all[idx+1:]...)
				case "/unico/v1/layers/source":
					l.Source = row["source"].(map[string]any)
				case "/unico/v1/layers/window":
					l.Window = row["window"].(map[string]any)
				case "/unico/v1/layers/border":
					l.Border = row["border"].(map[string]any)
				case "/unico/v1/layers/aspect-ratio":
					l.Aspect = Obj{"aspectRatio": row["aspectRatio"], "locked": row["locked"]}
				case "/unico/v1/layers/umd":
					b, _ := json.Marshal(row["UMD"])
					json.Unmarshal(b, &l.UMD)
				default:
					t.Error("unexpected endpoint", r.URL.Path)
				}
			}
		}
		json.NewEncoder(w).Encode(Obj{"code": 0})
	}))
	defer s.Close()
	_, ps, _ := net.SplitHostPort(strings.TrimPrefix(s.URL, "http://"))
	port, _ := strconv.Atoi(ps)
	a.verifyIdentity = func(p int) error {
		if p != port {
			return os.ErrInvalid
		}
		return nil
	}
	q := Obj{"action": "capture", "screen": 4096, "name": "Main", "project": "MVR Research", "frame": "local", "port": port}
	success(t, call(t, a, q))
	id := a.state.Presets[0].ID
	// Change one source and geometry on current mock state.
	all[0].Window["x"] = float64(15)
	all[0].Source["general"].(map[string]any)["sourceId"] = float64(6)
	altered := selectLayers(all, 4096)
	q["action"] = "recall"
	q["id"] = id
	originalVerifier := a.verifyIdentity
	a.verifyIdentity = func(int) error { return os.ErrInvalid }
	if call(t, a, q).Code == 200 || writes != 0 {
		t.Fatal("unverified write")
	}
	a.verifyIdentity = originalVerifier
	success(t, call(t, a, q))
	if !equivalent(selectLayers(all, 4096), original) || !equivalent(selectLayers(all, 4097), other) {
		t.Fatal("local verification")
	}
	q["action"] = "undo"
	success(t, call(t, a, q))
	if !equivalent(selectLayers(all, 4096), altered) {
		t.Fatal("undo failed")
	}
	// Capture a smaller look, then rebuild from it to original size.
	all = append(clone(original[:2]), clone(other)...)
	q["action"] = "capture"
	q["name"] = "Small"
	success(t, call(t, a, q))
	smallID := a.state.Presets[1].ID
	q["action"] = "recall"
	q["id"] = id
	success(t, call(t, a, q))
	if !equivalent(selectLayers(all, 4096), original) {
		t.Fatal("rebuild larger")
	}
	q["id"] = smallID
	success(t, call(t, a, q))
	if !equivalent(selectLayers(all, 4096), original[:2]) || !equivalent(selectLayers(all, 4097), other) {
		t.Fatal("rebuild smaller")
	}
	// Fail on first attribute write: snapshot must survive restart.
	reject = "/unico/v1/layers/source"
	q["id"] = id
	if call(t, a, q).Code == 200 {
		t.Fatal("failure accepted")
	}
	b, e := newApp(a.dir)
	if e != nil || !equivalent(b.state.LocalRecovery[4096].Layers, original[:2]) {
		t.Fatal("recovery not persisted", e)
	}
	reject = ""
	b.verifyIdentity = originalVerifier
	q["action"] = "undo"
	success(t, call(t, b, q))
	if !equivalent(selectLayers(all, 4096), original[:2]) {
		t.Fatal("recovery after failed recall")
	}
}
