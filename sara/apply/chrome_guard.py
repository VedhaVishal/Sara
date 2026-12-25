"""Claude Code hook that enforces Sara's rules on Claude in Chrome (set up in .claude/settings.json).

PreToolUse decides each browser call before it happens; PostToolUse remembers what the page looked like.
A click only names an element ("ref_12"), so the guard learns each ref's label from the last read_page/find
of that tab and refuses anything it can't identify. Any error blocks the call.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sara.apply import guard                                          # noqa: E402  (standard library only)

PREFIX = "mcp__claude-in-chrome__"
STATE_DIR = guard.DATA / "harness"
HEARTBEAT = STATE_DIR / "heartbeat"

READ_ONLY = {"tabs_context_mcp", "tabs_create_mcp", "tabs_close_mcp", "read_page", "find", "get_page_text", "resize_window",
             "list_connected_browsers", "select_browser", "switch_browser"}
LOOK_ONLY = {"screenshot", "wait", "scroll", "zoom", "scroll_to", "hover"}
SAFE_KEYS = {"backspace", "delete", "escape", "home", "end", "pageup", "pagedown", "up", "down", "left", "right",
             "arrowup", "arrowdown", "arrowleft", "arrowright", "ctrl+a", "cmd+a"}
FIELDS = {"textbox", "combobox", "listbox", "option", "radio", "checkbox", "searchbox", "spinbutton", "textarea", "input",
          "select", "switch", "menuitemradio", "date"}
_REF_AFTER = re.compile(r'^\s*(\w+)(?:\s+"(.*?)")?\s*\[(ref_\d+)\](.*)$')        # read_page: button "Next" [ref_3] type=...
_REF_FIRST = re.compile(r'^\s*(?:[-•]\s*)?(ref_\d+):?\s+(\w+)(?:\s+"(.*?)")?(.*)$')   # find: ref_3 button "Next"


# The only buttons the applicant can approve, one prompt each, in a session Sara started with confirm_submit on.
FINAL = re.compile(r"^(submit|send)( (my |your |the )?application)?$|^apply( now| for this job)?$|^i'?m interested$", re.I)


class Deny(Exception):
    pass


class Ask(Exception):
    """Claude Code must put this click to the applicant."""


# ---- state: one small file per Claude session ----
def _state_path(session: str) -> Path:
    return STATE_DIR / (re.sub(r"[^\w-]", "", session or "none")[:60] + ".json")


def load(session: str) -> dict:
    p = _state_path(session)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"tabs": {}}


def save(session: str, state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    _state_path(session).write_text(json.dumps(state), encoding="utf-8")


def tab_of(state: dict, tab_id) -> dict:
    return state["tabs"].setdefault(str(tab_id), {"url": "", "refs": {}, "focus": None, "filled": False, "account": False, "next": 0,
                                                  "read": False, "form": False})


def applicant() -> list[str]:
    p = guard.DATA / "profile" / "profile.json"
    if not p.exists():
        return []
    d = json.loads(p.read_text(encoding="utf-8")).get("personal", {})
    return [x.strip().lower() for x in (d.get("first_name", ""), d.get("last_name", "")) if x and x.strip()]


# ---- before a call ----
def _need_ref(tab: dict, ref) -> dict:
    if not ref:
        raise Deny("Click by ref, not by coordinates: run read_page (or find) on this tab and use the element's ref.")
    el = tab["refs"].get(ref)
    if not el or el["role"] == "conflict":
        raise Deny(f"{ref} is unknown or out of date. Run read_page (or find) on this tab again, then retry.")
    return el


def _may_fill(tab: dict) -> None:
    url = tab["url"]
    if not url:
        raise Deny("Unknown page. Run read_page on this tab first.")
    why = guard.site_block(url)
    if why:
        raise Deny(f"Not filling: {why}. Leave it to the applicant.")
    if guard._in(guard.host_of(url), ("linkedin.com",)) and not tab["account"]:
        raise Deny("Account check first: use find for the profile photo / Me menu, so its label shows whose account this is. "
                   "It must be the applicant's name. If it's someone else's, stop and tell the user.")


def _field_ok(el: dict) -> None:
    if guard.is_sensitive({"label": el["label"], "type": el["type"]}):
        raise Deny("Passwords, codes, card, bank and ID numbers are never filled in. Ask the applicant to type it.")
    if el["role"] in ("checkbox", "switch") and guard.CONSENT.search(el["label"]):
        raise Deny("Consent boxes are the applicant's decision. Leave it and tell them.")


def _click(tab: dict, inp: dict) -> None:
    if inp.get("coordinate"):
        raise Deny("Click by ref only, without coordinates.")
    el = _need_ref(tab, inp.get("ref"))
    kind = guard.button_kind(el["label"])
    # Naukri's Apply can send the application in one click, form or not. "Apply on company site" only leaves the site.
    one_click = (kind == "apply" and "company site" not in el["label"].lower()
                 and guard._in(guard.host_of(tab["url"]), ("naukri.com",)))
    if (os.environ.get("SARA_CONFIRM_SUBMIT") == "1" and inp.get("action") == "left_click" and el["role"] not in FIELDS
            and FINAL.match(" ".join(el["label"].split()))
            and (one_click or kind == "submit" or (tab["read"] and (tab["filled"] or tab["form"])))):
        _may_fill(tab)
        tab.update(refs={}, focus=None, read=False, form=False)        # one approval, one click
        raise Ask(f'Submit this application? Claude wants to click "{el["label"][:60]}" on {guard.host_of(tab["url"])}. '
                  "This can't be undone. Check the form in Chrome first.")
    if one_click:
        raise Deny(f'"{el["label"][:60]}" on Naukri can send the application at once, so it is for the applicant to click.')
    if el["type"] in ("submit", "image") and kind not in ("next", "opener"):
        raise Deny(f'"{el["label"][:60]}" submits the form, so it is for the applicant to click. Tell them what is ready.')
    if el["role"] in FIELDS:
        _may_fill(tab)
        _field_ok(el)
        tab["focus"] = inp["ref"] if el["role"] not in ("radio", "checkbox", "option") else None
        return
    if not el["label"].strip():
        raise Deny("This element has no label, so it can't be checked. Ask the applicant to click it.")
    if kind == "submit":
        raise Deny(f'"{el["label"][:60]}" is for the applicant to click. Stop here and tell them what is ready.')
    if kind == "apply" and not tab["read"]:
        raise Deny("Run read_page first: Apply opens the form on a job page, but submits it on a form page.")
    if kind == "apply" and (tab["filled"] or tab["form"]):
        raise Deny("On a page with a form, Apply is the final submit. Stop here and tell the applicant it's ready.")
    if kind == "opener" or kind == "next":
        _may_fill(tab)
    if kind == "next":
        tab["next"] += 1
        if tab["next"] > guard.MAX_NEXT:
            raise Deny(f"More than {guard.MAX_NEXT} steps on one application: something is wrong. Stop and tell the applicant.")
    # The page may change now, and the same element can turn from Next into Submit: read again before the next click.
    tab.update(refs={}, focus=None, read=False, form=False)


def _computer(tab: dict, inp: dict) -> None:
    a = inp.get("action")
    if a in LOOK_ONLY:
        return
    if a in ("left_click", "triple_click", "double_click"):
        return _click(tab, inp)
    if a == "type":
        if re.search(r"[\r\n]", inp.get("text") or ""):
            raise Deny("Line breaks press Enter, which can submit the form. Use form_input for multi-line text.")
        if not tab["focus"]:
            raise Deny("Click the text field by ref first, or use form_input.")
        return _may_fill(tab)
    if a == "key":
        keys = (inp.get("text") or "").lower().split()
        if keys and all(k in SAFE_KEYS for k in keys):
            return
        raise Deny("Only editing keys and arrows are allowed: Enter, Space and Tab can submit a form. Click by ref instead.")
    raise Deny(f"{a} is not allowed by Sara's harness.")


def _upload(tab: dict, inp: dict) -> None:
    _need_ref(tab, inp.get("ref"))
    _may_fill(tab)
    allowed = (guard.DATA / "applications").resolve()
    paths = inp.get("paths") or []
    if not paths or inp.get("files"):
        raise Deny("Give the resume_path or cover_letter_path from Sara's packet in paths.")
    for p in paths:
        if allowed not in Path(p).resolve().parents:
            raise Deny("Only files from this application's folder (data/applications) can be uploaded.")
    tab["filled"] = True


def check(state: dict, tool: str, inp: dict) -> None:
    """Raise Deny if the call breaks a rule. Updates state for the calls it lets through."""
    if tool == "browser_batch":
        for item in inp.get("actions") or []:
            name = str(item.get("name", "")).removeprefix(PREFIX)
            if name == "browser_batch":
                raise Deny("Nested batches are not allowed.")
            try:
                check(state, name, item.get("input") or {})
            except Ask:
                raise Deny("Submit is asked on its own: click it outside browser_batch.")
        return
    if tool in READ_ONLY:
        return
    tab = tab_of(state, inp.get("tabId"))
    if tool == "navigate":
        url = str(inp.get("url") or "").strip()
        if re.match(r"(?!https?:)[a-z][a-z0-9+.-]*:", url, re.I) and not re.match(r"[\w.-]+:\d+", url):
            raise Deny("Only http(s) pages can be opened.")
        tab.update(url="", refs={}, focus=None, account=False, filled=False, next=0, read=False, form=False)
    elif tool == "computer":
        _computer(tab, inp)
        if inp.get("action") == "type":
            tab["filled"] = True
    elif tool == "form_input":
        el = _need_ref(tab, inp.get("ref"))
        _may_fill(tab)
        _field_ok(el)
        tab["filled"] = True
    elif tool == "file_upload":
        _upload(tab, inp)
    else:
        raise Deny(f"{tool} is not allowed by Sara's harness (it could act on a page unchecked).")


# ---- after a call: learn the page ----
def _texts(resp) -> str:
    if isinstance(resp, str):
        return resp
    if isinstance(resp, dict):
        return _texts(resp.get("content", resp.get("text", "")))
    if isinstance(resp, list):
        return "\n".join(_texts(x) for x in resp)
    return ""


def learn(state: dict, tool: str, inp: dict, text: str) -> None:
    page, _, context = text.rpartition("Tab Context:")               # written by the extension, after any page text
    for tid, url in re.findall(r'tabId (\d+): ".*" \("(.*?)"\)', context):
        tab = tab_of(state, tid)
        if guard.host_of(url) != guard.host_of(tab["url"]):
            tab.update(refs={}, focus=None, account=False, read=False, form=False)
        tab["url"] = url
    if tool not in ("read_page", "find"):
        return                                           # refs inside a batch are not learnt: read on its own, then act
    tab = tab_of(state, inp.get("tabId"))
    if tool == "read_page":
        tab["refs"] = {}
    names, seen = applicant(), {}
    for line in (page or text).splitlines():
        m = _REF_AFTER.match(line)
        if m:
            role, label, ref, rest = m[1], m[2] or "", m[3], m[4]
        else:
            m = _REF_FIRST.match(line)
            if not m:
                continue
            ref, role, label, rest = m[1], m[2], m[3] or "", m[4]
        t = re.search(r'type="(\w+)"', rest)
        ph = re.search(r'placeholder="(.*?)"', rest)
        el = {"role": role.lower(), "label": f"{label} {ph[1] if ph else ''}".strip()[:200], "type": t[1].lower() if t else ""}
        if seen.setdefault(ref, el) != el:
            el = {"role": "conflict", "label": "", "type": ""}       # one ref, two labels: page text posing as an element
        tab["refs"][ref] = el
        if names and role.lower() in ("image", "img", "button", "link") and _is_applicant(label, names):
            tab["account"] = True
    if tool == "read_page":
        els = tab["refs"].values()
        boxes = [e for e in els if e["role"] in ("textbox", "textarea", "input", "select", "combobox", "listbox", "spinbutton")
                 and e["type"] not in ("submit", "button", "image", "search") and "search" not in e["label"].lower()]
        tab.update(read=True, form=len(boxes) >= 2 or any(e["type"] == "file" for e in els))


def _is_applicant(label: str, names: list[str]) -> bool:
    """The label of the account menu / own photo shows the applicant's first name and last name (or its initial)."""
    words = re.findall(r"\w+", label.lower())
    first = re.findall(r"\w+", names[0])
    last = re.findall(r"\w+", names[1]) if len(names) > 1 else []
    return all(w in words for w in first) and (not last or last[-1] in words or last[-1][0] in words)


def main() -> int:
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    tool = data["tool_name"].removeprefix(PREFIX)
    inp, session = data.get("tool_input") or {}, data.get("session_id", "")
    state = load(session)
    if data.get("hook_event_name") == "PostToolUse":
        learn(state, tool, inp, _texts(data.get("tool_response")))
        save(session, state)
        return 0
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    HEARTBEAT.write_text(str(time.time()), encoding="utf-8")          # tells Sara's API the guard is running
    ref = inp.get("ref")
    label = (tab_of(state, inp.get("tabId"))["refs"].get(ref) or {}).get("label") if ref else None
    try:
        check(state, tool, inp)
    except Ask as e:
        save(session, state)
        guard.record("claude_chrome", "asked_to_submit", tool=tool, label=label)
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                 "permissionDecisionReason": str(e)}}))
        return 0
    except Deny as e:
        guard.record("claude_chrome", "blocked", tool=tool, step=inp.get("action"), label=label, reason=str(e))
        print(f"Sara's harness: {e}", file=sys.stderr)
        return 2
    save(session, state)
    if tool not in READ_ONLY and inp.get("action") not in LOOK_ONLY:
        guard.record("claude_chrome", tool, step=inp.get("action"), label=label)
    return 0


if __name__ == "__main__":
    try:
        code = main()
    except Exception as e:                                            # never let a broken guard wave a call through
        print(f"Sara's harness failed ({type(e).__name__}: {e}), so the call was blocked.", file=sys.stderr)
        code = 2
    sys.exit(code)
