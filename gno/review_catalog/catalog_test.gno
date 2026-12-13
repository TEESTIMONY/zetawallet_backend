package review_catalog

import (
	"strings"
	"testing"
)

func TestDepositEntry(t *testing.T) {
	entry := Render("deposit.json")
	for _, part := range []string{
		`"revision":"1"`,
		`"realm_path": "gno.land/r/gnoland/wugnot"`,
		`"function": "Deposit"`,
		`"arguments": []`,
		`"denom": "ugnot"`,
		`"minimum": "1000"`,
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

func TestMaintainerCanDisableAndRestoreEntry(cur realm, t *testing.T) {
	originalMaintainer := maintainer
	defer func() {
		maintainer = originalMaintainer
		revision = 1
		depositEnabled = true
	}()
	maintainer = address("g1manfred47kzduec920z88wfr64ylksmdcedlf5")
	testing.SetRealm(testing.NewUserRealm(maintainer))
	SetDepositEnabled(cross(cur), false)
	if Render("deposit.json") != `{"error":"entry_not_found"}` {
		t.Fatal("disabled entry should be unavailable")
	}
	SetDepositEnabled(cross(cur), true)
	if !strings.Contains(Render("deposit.json"), `"revision":"3"`) {
		t.Fatal("restored entry should report an updated revision")
	}
}

func TestOtherCallersCannotDisableEntry(cur realm, t *testing.T) {
	originalMaintainer := maintainer
	defer func() { maintainer = originalMaintainer }()
	maintainer = address("g1manfred47kzduec920z88wfr64ylksmdcedlf5")
	testing.SetRealm(testing.NewUserRealm(address("g14fqsevre6yjkq5frpkf00zs34rdq82huv6ykxv")))
	if SetDepositEnabled(cross(cur), false) {
		t.Fatal("non-maintainer call should be refused")
	}
	if !strings.Contains(Render("deposit.json"), `"revision":"1"`) {
		t.Fatal("non-maintainer call changed the entry")
	}
}
