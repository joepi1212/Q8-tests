package main

import (
	"fmt"
	"testing"
)

func TestPresetRowsIndependentTargets(t *testing.T) {
	var all []Preset
	for _, sc := range []int{4096, 4097} {
		for i := 0; i < 13; i++ {
			all = append(all, Preset{ID: fmt.Sprintf("%d-%d", sc, i), Screen: sc, Project: "Show", Frame: serialScope})
		}
	}
	all = append(all, Preset{ID: "demo", Screen: 4096, Project: "Show", Frame: "Offline demo"}, Preset{ID: "other", Screen: 4096, Project: "Other", Frame: serialScope})
	for _, sc := range []int{4096, 4097} {
		got := presetList(all, sc, "Show", true)
		if len(got) != 13 || pageCount(len(got)) != 3 {
			t.Fatalf("wrong list for %d: %d", sc, len(got))
		}
		for i := 0; i < 13; i++ {
			p, ok := rowPreset(got, i/rowsPerPage, i%rowsPerPage)
			if !ok || p.ID != fmt.Sprintf("%d-%d", sc, i) {
				t.Fatal("wrong row target", p, ok)
			}
		}
		if _, ok := rowPreset(got, 2, 3); ok {
			t.Fatal("empty row resolved")
		}
		if _, ok := rowPreset(got, -1, 0); ok {
			t.Fatal("negative page resolved")
		}
	}
	if got := presetList(all, 4096, "Show", false); len(got) != 1 || got[0].ID != "demo" {
		t.Fatal("wrong demo list")
	}
}
func TestPresetRowActionGuards(t *testing.T) {
	for _, tc := range []struct {
		frame                                string
		local, verified, busy, recall, adopt bool
	}{
		{serialScope, true, true, false, true, false},
		{serialScope, true, false, false, false, false},
		{serialScope, true, true, true, false, false},
		{localScope + "56718", true, true, false, false, true},
		{"Offline demo", true, true, false, false, false},
		{"Offline demo", false, false, false, true, false},
		{serialScope, false, false, false, false, false},
	} {
		r, a := rowActions(Preset{Frame: tc.frame}, tc.local, tc.verified, tc.busy)
		if r != tc.recall || a != tc.adopt {
			t.Fatalf("wrong row guards: %+v", tc)
		}
	}
}
