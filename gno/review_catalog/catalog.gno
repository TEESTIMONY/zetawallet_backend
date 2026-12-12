package review_catalog

const depositEntry = `{
  "revision": "1",
  "entry": {
    "realm_path": "gno.land/r/gnoland/wugnot",
    "function": "Deposit",
    "arguments": [],
    "payment": {"denom": "ugnot", "required": true, "minimum": "1"},
    "effect": "Wraps the attached native GNOT into wugnot.",
    "documentation": "https://docs.gno.land/users/interact-with-gnokey/#call"
  }
}`

func Render(path string) string {
	switch path {
	case "":
		return "# ZetaWallet review catalog\n\nSee the wugnot Deposit contract at `deposit.json`."
	case "deposit.json":
		return depositEntry
	default:
		return `{"error":"entry_not_found"}`
	}
}
