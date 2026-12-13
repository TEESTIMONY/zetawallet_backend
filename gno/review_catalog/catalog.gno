package review_catalog

import "strconv"

var (
	maintainer     address
	revision       = 1
	depositEnabled = true
)

func init(cur realm) {
	maintainer = cur.Previous().Address()
}

func SetDepositEnabled(cur realm, enabled bool) bool {
	if cur.Previous().Address() != maintainer {
		return false
	}
	if depositEnabled != enabled {
		depositEnabled = enabled
		revision++
	}
	return true
}

const depositEntry = `{
    "realm_path": "gno.land/r/gnoland/wugnot",
    "function": "Deposit",
    "arguments": [],
    "payment": {"denom": "ugnot", "required": true, "minimum": "1000"},
    "effect": "Wraps the attached native GNOT into wugnot.",
    "documentation": "https://docs.gno.land/users/interact-with-gnokey/#call"
}`

func Render(path string) string {
	switch path {
	case "":
		return "# ZetaWallet review catalog\n\nSee the wugnot Deposit contract at `deposit.json`."
	case "deposit.json":
		if depositEnabled {
			return `{"revision":"` + strconv.Itoa(revision) + `","entry":` + depositEntry + `}`
		}
		return `{"error":"entry_not_found"}`
	default:
		return `{"error":"entry_not_found"}`
	}
}
