package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"reflect"
	"sort"
	"strconv"
	"time"
)

// This experimental build is pinned to the virtual Q8 observed in the user's captures.
// No non-loopback URLs, arbitrary endpoints, screen-level writes or physical-frame support.
const researchSN = "virtual1797011578425"
const localScope = "Local simulator :"

type localDevice struct {
	port   int
	token  string
	client *http.Client
	seq    int
}

func newLocalDevice(port int, token string) (*localDevice, error) {
	if port < 1 || port > 65535 {
		return nil, errors.New("Invalid simulator port")
	}
	return &localDevice{port: port, token: token, client: &http.Client{Timeout: 8 * time.Second, Transport: &http.Transport{Proxy: nil}, CheckRedirect: func(*http.Request, []*http.Request) error { return errors.New("Redirect blocked") }}}, nil
}
func (d *localDevice) request(method, path string, body any) error {
	// Explicit allowlist: no preset, PGM, PVW, AUX, or arbitrary API operations.
	allowed := map[string]bool{"PUT /unico/v1/layers/window": true, "PUT /unico/v1/layers/source": true, "PUT /unico/v1/layers/border": true, "PUT /unico/v1/layers/umd": true, "PUT /unico/v1/layers/aspect-ratio": true, "PUT /unico/v1/layers/create": true, "DELETE /unico/v1/layers": true}
	if !allowed[method+" "+path] {
		return errors.New("Write endpoint blocked")
	}
	b, e := json.Marshal(body)
	if e != nil {
		return e
	}
	req, e := http.NewRequest(method, "http://127.0.0.1:"+strconv.Itoa(d.port)+path, bytes.NewReader(b))
	if e != nil {
		return e
	}
	d.seq++
	for k, v := range map[string]string{"Content-Type": "application/json", "Accept": "application/json", "X-Client-Type": "pc", "Clienttype": "8", "Ip": "127.0.0.1", "Port": strconv.Itoa(d.port), "Protocol": "http", "Requestid": uid(), "Seq": strconv.Itoa(d.seq), "Sn": researchSN, "Timeout": "8000", "Fromclient": "UCenter", "Ocm-Switch": "2"} {
		req.Header.Set(k, v)
	}
	if d.token != "" {
		req.Header.Set("Authorization", d.token)
	}
	res, e := d.client.Do(req)
	if e != nil {
		return e
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return fmt.Errorf("%s returned HTTP %d", path, res.StatusCode)
	}
	var out struct {
		Code *int `json:"code"`
	}
	if e = json.NewDecoder(io.LimitReader(res.Body, 20<<20)).Decode(&out); e != nil {
		return fmt.Errorf("%s response unreadable: %w", path, e)
	}
	if out.Code == nil || *out.Code != 0 {
		return fmt.Errorf("%s rejected or missing success code", path)
	}
	return nil
}
func sourcePair(l Layer) Obj {
	g, _ := l.Source["general"].(map[string]any)
	return Obj{"sourceId": g["sourceId"], "sourceType": g["sourceType"]}
}
func validateSet(ls []Layer, s int) error {
	if !screenOK(s) || len(ls) > 64 {
		return errors.New("Invalid MVR or excessive window count")
	}
	seen := map[int]bool{}
	for _, l := range ls {
		if !valid(l, s) || seen[l.ID] || l.Enable != 1 {
			return errors.New("Invalid, duplicate, or disabled layer; unsupported recall")
		}
		seen[l.ID] = true
		p := sourcePair(l)
		for _, k := range []string{"sourceId", "sourceType"} {
			v, ok := p[k].(float64)
			if !ok || v < 0 || v != float64(int(v)) {
				return errors.New("Invalid source identifier")
			}
		}
		for _, k := range []string{"aspectRatio", "locked"} {
			if _, ok := l.Aspect[k].(float64); !ok {
				return errors.New("Missing aspect ratio properties")
			}
		}
		if l.Border == nil || l.UMD == nil {
			return errors.New("Missing border or UMD properties")
		}
	}
	return nil
}
func projection(l Layer) Obj {
	return Obj{"window": l.Window, "source": sourcePair(l), "border": l.Border, "UMD": l.UMD, "aspectRatio": l.Aspect, "enable": l.Enable}
}
func signature(l Layer) string { b, _ := json.Marshal(projection(l)); return string(b) }
func equivalent(a, b []Layer) bool {
	if len(a) != len(b) {
		return false
	}
	x, y := []string{}, []string{}
	for _, l := range a {
		x = append(x, signature(l))
	}
	for _, l := range b {
		y = append(y, signature(l))
	}
	sort.Strings(x)
	sort.Strings(y)
	return reflect.DeepEqual(x, y)
}
func otherSignature(all []Layer, s int) []string {
	out := []string{}
	for _, l := range all {
		if !safe(l, s) {
			out = append(out, fmt.Sprintf("%d/%d/%d/%d:%s", l.ID, l.Identity.Type, l.Identity.Scene, l.Identity.Screen, signature(l)))
		}
	}
	sort.Strings(out)
	return out
}
func (d *localDevice) read() ([]Layer, error) { return captureLocal(d.port, d.token) }
func (d *localDevice) apply(s int, target, before []Layer) ([]Layer, error) {
	if e := validateSet(target, s); e != nil {
		return nil, e
	}
	if e := validateSet(selectLayers(before, s), s); e != nil {
		return nil, e
	}
	protected := otherSignature(before, s)
	current := selectLayers(before, s)
	checkedRead := func() ([]Layer, error) {
		all, e := d.read()
		if e != nil {
			return nil, e
		}
		if !reflect.DeepEqual(protected, otherSignature(all, s)) {
			return nil, errors.New("Non-target layer state changed; stopped")
		}
		return selectLayers(all, s), nil
	}
	checkedWrite := func(path string, ids []int, method string, body any) error {
		ls, e := checkedRead()
		if e != nil {
			return e
		}
		for _, id := range ids {
			found := false
			for _, l := range ls {
				if l.ID == id && safe(l, s) {
					found = true
				}
			}
			if !found {
				return fmt.Errorf("Layer %d no longer belongs to target MVR", id)
			}
		}
		return d.request(method, path, body)
	}
	if equivalent(current, target) {
		return current, nil
	}
	// Rebuild only the selected MVR if counts differ. Never replay stale IDs.
	if len(current) != len(target) {
		if len(current) > 0 {
			ids := []int{}
			body := []Obj{}
			for _, l := range current {
				ids = append(ids, l.ID)
				body = append(body, Obj{"sn": researchSN, "layerId": l.ID})
			}
			if e := checkedWrite("/unico/v1/layers", ids, "DELETE", body); e != nil {
				return nil, e
			}
			ls, e := checkedRead()
			if e != nil {
				return nil, e
			}
			if len(ls) != 0 {
				return nil, errors.New("Target MVR did not clear; stopped")
			}
		}
		current = []Layer{}
		for _, l := range target {
			prev, e := checkedRead()
			if e != nil {
				return nil, e
			}
			p := sourcePair(l)
			body := Obj{"window": l.Window, "locked": l.Aspect["locked"], "aspectRatio": l.Aspect, "layerIdObj": Obj{"type": 8, "sceneType": 2, "attachScreenType": 0, "attachScreenId": s, "screenGuid": fmt.Sprintf("%s-%d", researchSN, s)}, "general": Obj{"name": "MVR-" + uid()}, "namePrefix": "Layer", "source": Obj{"general": p, "primary": p}}
			if e = checkedWrite("/unico/v1/layers/create", nil, "PUT", body); e != nil {
				return nil, e
			}
			after, e := checkedRead()
			if e != nil {
				return nil, e
			}
			if len(after) != len(prev)+1 {
				return nil, errors.New("Create did not add exactly one target window")
			}
			known := map[int]bool{}
			for _, x := range prev {
				known[x.ID] = true
			}
			found := 0
			for _, x := range after {
				if !known[x.ID] {
					current = append(current, x)
					found++
				}
			}
			if found != 1 {
				return nil, errors.New("Could not resolve new layer ID")
			}
		}
	} else {
		sort.Slice(current, func(i, j int) bool { return current[i].ID < current[j].ID })
		target = clone(target)
		sort.Slice(target, func(i, j int) bool { return target[i].ID < target[j].ID })
	}
	// Send captured payload shapes in batches. Position last: aspect/source may change geometry.
	for _, attribute := range []string{"source", "aspect-ratio", "window", "border", "umd"} {
		body := []Obj{}
		ids := []int{}
		for i, l := range target {
			id := current[i].ID
			row := Obj{"layerId": id}
			switch attribute {
			case "source":
				row["source"] = Obj{"general": sourcePair(l)}
			case "aspect-ratio":
				row["aspectRatio"] = l.Aspect["aspectRatio"]
				row["locked"] = l.Aspect["locked"]
			case "window":
				row["window"] = l.Window
			case "border":
				row["border"] = l.Border
			case "umd":
				row["UMD"] = l.UMD
			}
			body = append(body, row)
			ids = append(ids, id)
		}
		if len(body) > 0 {
			if e := checkedWrite("/unico/v1/layers/"+attribute, ids, "PUT", body); e != nil {
				return nil, e
			}
		}
	}
	var final []Layer
	for i := 0; i < 3; i++ {
		var e error
		final, e = checkedRead()
		if e != nil {
			return nil, e
		}
		if equivalent(final, target) {
			return final, nil
		}
		time.Sleep(200 * time.Millisecond)
	}
	return nil, errors.New("Read-back differs from saved look (window/source/aspect/border/UMD). Recovery snapshot retained; use Undo or restore manually. Template and screen-level settings are not included.")
}
