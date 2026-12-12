package review_catalog

import (
	"strings"
	"testing"
)

func TestDepositEntry(t *testing.T) {
	entry := Render("deposit.json")
	for _, part := range []string{
		`"revision": "1"`,
		`"realm_path": "gno.land/r/gnoland/wugnot"`,
		`"function": "Deposit"`,
		`"arguments": []`,
		`"denom": "ugnot"`,
	} {
		if !strings.Contains(entry, part) {
			t.Errorf("catalog entry is missing %q", part)
		}
	}
}

func TestUnknownEntry(t *testing.T) {
	if Render("withdraw.json") != `{"error":"entry_not_found"}` {
		t.Fatal("expected an explicit missing-entry response")
	}
}
