package main

import "strings"

const rowsPerPage = 5

// Build the selected MVR's visible preset list without modifying persisted data.
func presetList(presets []Preset, screen int, project string, local bool) []Preset {
	var result []Preset
	for _, p := range presets {
		if p.Screen == screen && p.Project == project && (local == (p.Frame != "Offline demo")) {
			result = append(result, p)
		}
	}
	return result
}
func pageCount(n int) int {
	if n == 0 {
		return 1
	}
	return (n + rowsPerPage - 1) / rowsPerPage
}
func rowPreset(presets []Preset, page, row int) (Preset, bool) {
	if page < 0 || row < 0 || row >= rowsPerPage || page >= pageCount(len(presets)) {
		return Preset{}, false
	}
	i := page*rowsPerPage + row
	if i >= len(presets) {
		return Preset{}, false
	}
	return presets[i], true
}
func rowActions(p Preset, local, verified, busy bool) (recall, adopt bool) {
	if busy {
		return false, false
	}
	if !local {
		return p.Frame == "Offline demo", false
	}
	return verified && p.Frame == serialScope, verified && strings.HasPrefix(p.Frame, localScope)
}
