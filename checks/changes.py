"""Construct six independent changes in memory for one submission."""

import ast
import json
import re
import textwrap
from pathlib import Path

HERE = Path(__file__).parent


def read(name):
    return json.loads((HERE / "mutations" / name).read_text())


def first(app, k, t):
    changes = {}
    probes = read("probes1.json")[t]
    edits = read("edits1.json")[k]
    for key in probes:
        files = {}
        for fn, old, new in edits[key]:
            text = files.get(fn, (app / fn).read_text())
            if old not in text:
                raise ValueError((k, fn, key, old))
            files[fn] = text.replace(old, new)
        changes[key] = files
    return (
        changes,
        {key: row[0] for key, row in probes.items()},
        {key: row[1:] for key, row in probes.items()},
    )


def inject(s, func, code):
    m = re.search(r"^def " + func + r"\([\s\S]*?\)(?: -> [^\n]+)?:\n", s, re.MULTILINE)
    assert m, func
    return s[: m.end()] + "    " + code.replace("\n", "\n    ") + "\n" + s[m.end() :]


def sla(s, k):
    fn = "response_due" if "def response_due(" in s else "deadline"
    if "time(8)" in s:
        begin = s.replace("time(8)", "time(9)")
    elif "time(8, 0)" in s:
        begin = s.replace("time(8, 0)", "time(9, 0)")
    else:
        raise ValueError(k)

    def cal(pred):
        return inject(
            s,
            fn,
            "if calendar: calendar = {day: v for day,v in calendar.items() if not ("
            + pred
            + ")}",
        )

    day = "(date.fromisoformat(day) if isinstance(day,str) else day).weekday()"
    return [
        inject(s, fn, 'if tariff == "' + p + '": tariff = "standard"')
        for p in ["premium", "extended"]
    ] + [
        begin,
        cal("v is None"),
        cal(day + " >= 5"),
        cal("v is not None and " + day + " < 5"),
    ]


def debt(s, k):
    pref = "import datetime as _dt\n"
    if k == "R01":
        pref += 'as_of, payments, invoices = data["as_of"], data["payments"], data["invoices"]\n'
    pref += "cut=str(as_of)\nfor p in payments:\n    "
    codes = [
        'p.pop("invoice_id",None)',
        'p.pop("cancelled_on",None)',
        'if p.get("cancelled_on")==cut: p.pop("cancelled_on")',
        'if p.get("cancelled_on",cut)>cut: p["cancelled_on"]=cut',
        'if any(i["id"]==p.get("invoice_id") and i["issued"]>cut for i in invoices): p.pop("invoice_id")',
        'for i in invoices:\n        if i["id"]==p.get("invoice_id"): p["amount"]=min(p["amount"],i["amount"])',
    ]
    return [inject(s, "report", pref + code) for code in codes]


def sync(s, k):
    # Изменение распознавания команды или сериализации результата в копии приложения.
    def mutate(n):
        patch = """
if __name__ == "__main__":
    import json as _j
    _read_json=_j.loads
    _write_json=_j.dumps
    _dump=_j.dump
    _n=NUMBER
    _v=False
    def _read(*a,**kw):
        global _v
        x=_read_json(*a,**kw)
        if isinstance(x,dict) and x.get("version")==2 and "ops" in x and "remote" in x:
            _v=True
            if _n<=4:
                def skip(op):
                    if _n<3:return op["op"]==("edit" if _n==1 else "delete")
                    return op["op"]=="resolve" and op["use"]==("local" if _n==3 else "remote")
                x["ops"]=[op for op in x["ops"] if not skip(op)]
            if _n==5:x["lose_ack"]=False
        return x
    def _change(x):
        if _v and _n==6 and isinstance(x,dict) and "sent" in x and "confirmed" in x:
            x=dict(x,sent=[dict(i,rev=i["rev"]-1) if isinstance(i,dict) and i["rev"]>1 and "text" in i else i for i in x["sent"]])
        return x
    _j.loads=_read
    _j.dumps=lambda obj,*a,**kw:_write_json(_change(obj),*a,**kw)
    _j.dump=lambda obj,*a,**kw:_dump(_change(obj),*a,**kw)
"""
        idx = s.rfind("if __name__")
        assert idx > 0
        return s[:idx] + patch.replace("NUMBER", str(n)) + "\n" + s[idx:]

    return [mutate(i) for i in range(1, 7)]


def inner(source, k, task, patch):
    if task == "sla":
        patch = "if x.get('centers'):\n    " + patch
    else:
        patch = "if x.get('known_at') is not None:\n    " + patch
    debt = (
        "report",
        "x=copy.deepcopy(dict(as_of=as_of,known_at=known_at,history=history or [],invoices=invoices,payments=payments))",
        'history,invoices,payments=x["history"],x["invoices"],x["payments"]',
    )
    fn, setup, restore = {
        "R12": ("ticket_due", "x=copy.deepcopy(ticket)", "ticket=x"),
        "R06": debt,
        "R10": debt,
        "R08": debt,
        "R01": ("report", "x=copy.deepcopy(data)", "data=x"),
        "R02": (
            "distributed_deadline",
            "x=dict(tariff=tariff, centers=copy.deepcopy(centers))",
            'centers=x["centers"]',
        ),
        "R03": (
            "distributed_deadline",
            "x=dict(tariff=tariff, centers=copy.deepcopy(centers))",
            'centers=x["centers"]',
        ),
        "R04": (
            "distributed_deadline",
            "x=dict(tariff=tariff, centers=copy.deepcopy(centers))",
            'centers=x["centers"]',
        ),
    }[k]
    for path in source.glob("*.py"):
        tree = ast.parse(path.read_bytes())
        for n in tree.body:
            if isinstance(n, ast.FunctionDef) and n.name == fn:
                lines = path.read_text().splitlines(True)
                pos = n.body[0].lineno - 1
                edit = textwrap.indent(
                    "import copy\n" + setup + "\n" + patch + "\n" + restore + "\n",
                    " " * n.body[0].col_offset,
                )
                return {path.name: "".join(lines[:pos] + [edit] + lines[pos:])}
    raise ValueError(fn)


def stage2(app, k, t, c, internal=False):
    s = (app / "main.py").read_text()
    codes = {"sla": sla, "sync": sync, "debt": debt}[t](s, k)
    assert len(set(codes + [s])) == 7
    cases = {
        "sla": [10, 8, 7, 5, 3, 2],
        "debt": [1, 7, 7, 6, 10, 3],
        "sync": [1, 4, 5, 6, 7, 3],
    }[t]
    changes = {str(i): src for i, src in enumerate(codes, 1)}
    probes = {str(i): c[q - 1]["input"] for i, q in enumerate(cases, 1)}
    if t == "sync":
        probes["6"] = probes["6"][:3]
        probes["5"] = probes["5"][:2]
        probes["2"] = probes["2"][:2]
        probes["4"] = probes["4"][:3]
    expected = {
        str(i): [c[q - 1]["expected"][len(probes[str(i)]) - 1]]
        for i, q in enumerate(cases, 1)
    }
    return (
        {
            key: ({"main.py": v} if isinstance(v, str) else v)
            for key, v in changes.items()
        },
        probes,
        expected,
    )


def stage3(app, k, t, c, internal=False):
    s = (app / "main.py").read_text()
    patches = {
        "sla": [
            'for c in x["centers"]:c["offset"]=0',
            'x["centers"]=next(([c] for c in x["centers"] if x.get("tariff","standard") in c["tariffs"] and any(c["week"].values())),x["centers"])',
            'for c in x["centers"]:c["holidays"]=[]',
            'for c in x["centers"]:c["calendar"]={} if any(c["week"].values()) else c.get("calendar",{})',
            'for c in x["centers"]:c["tariffs"]=[x.get("tariff","standard")]',
            'for c in x["centers"]:c["week"]={k:v[:1] for k,v in c["week"].items()}',
        ],
        "debt": [
            'for i in x["payments"]+x["invoices"]:i["registered"]="2025-01-01"',
            'x["history"]=[]',
            'x["history"]=[h for h in x["history"] if "undo" not in h]',
            'for h in x["history"]:h["registered"]=min(h["registered"],x["known_at"])',
            'for h in x["history"]:h["effective"]=min(h["effective"],x["as_of"])',
            'for h in x["history"]:h.get("set",{}).pop("due",None)',
        ],
        "sync": [
            '@x["cursor"]=0',
            '@x["missing"]=[]',
            '@x["sent"]=[i for i in x["sent"] if not ("text" in i and i["rev"]>1)]',
            'x["ops"]=[i for i in x["ops"] if i.get("use")!="remote"]',
            'x["lose_ack"]=False',
            '@x["sent"]=[dict(i,rev=i["rev"]-1) if i["rev"]>1 else i for i in x["sent"]]',
        ],
    }
    cond = {
        "sla": '"centers" in x',
        "debt": '"known_at" in x',
        "sync": 'x.get("version")==3',
    }[t]

    def changed(code):
        # Interpose on the command-line boundary, not on the saved state or test harness.
        idx = s.rfind("if __name__")
        assert idx > 0
        patch = (
            """
if __name__ == "__main__":
    import sys as _sys, json as _json, io as _io
    def _alter(x):
        CODE
        return x
    _input = _json.loads(_sys.stdin.buffer.read())
    _active = COND
    if _active and not OUTPUT:
        _input=_alter(_input)
    _sys.stdin = _io.TextIOWrapper(_io.BytesIO(_json.dumps(_input).encode()),encoding="utf-8")
    if _active and OUTPUT:
        _dumps, _dump = _json.dumps, _json.dump
        def _out(x):
            return _alter(x) if isinstance(x,dict) and "cursor" in x and "sent" in x and "missing" in x else x
        _json.dumps=lambda obj,*a,**kw:_dumps(_out(obj),*a,**kw)
        _json.dump=lambda obj,*a,**kw:_dump(_out(obj),*a,**kw)
""".replace("CODE", code.lstrip("@"))
            .replace(
                "COND", cond.replace(" x", " _input").replace("x.get", "_input.get")
            )
            .replace("OUTPUT", str(code.startswith("@")))
        )
        return s[:idx] + patch + "\n" + s[idx:]

    cases = {
        "sla": [6, 2, 8, 9, 7, 1],
        "debt": [1, 3, 4, 2, 5, 8],
        "sync": [1, 2, 8, 9, 6, 5],
    }[t]
    if internal:
        changes = {
            str(i): inner(app, k, t, code) for i, code in enumerate(patches[t], 1)
        }
    else:
        changes = {str(i): changed(code) for i, code in enumerate(patches[t], 1)}
    probes = {str(i): c[q - 1]["input"] for i, q in enumerate(cases, 1)}
    if t == "sync":
        probes["2"] = probes["2"][:2]
        probes["5"] = probes["5"][:1]
    expected = {
        str(i): [c[q - 1]["expected"][len(probes[str(i)]) - 1]]
        for i, q in enumerate(cases, 1)
    }
    return (
        {
            key: ({"main.py": v} if isinstance(v, str) else v)
            for key, v in changes.items()
        },
        probes,
        expected,
    )


def stage4(app, k, t, c, internal=False):
    s = (app / "main.py").read_text()
    patches = read("faults4.json")[t]

    def changed(code):
        idx = s.rfind("if __name__")
        assert idx > 0
        patch = """
if __name__ == "__main__":
    import sys as _sys, json as _json, io as _io, atexit as _atexit
    _real=_sys.stdout
    _buf=_io.BytesIO()
    _sys.stdout=_io.TextIOWrapper(_buf,encoding="utf-8")
    def _emit():
        _sys.stdout.flush()
        _hold=_sys.stdout
        _sys.stdout=_real
        x=_json.loads(_buf.getvalue())
        if isinstance(x,dict) and FIELD in x:
            CODE
        print(_json.dumps(x,ensure_ascii=False))
    _atexit.register(_emit)
""".replace("CODE", code).replace(
            "FIELD", repr({"sla": "breached", "sync": "send", "debt": "trace"}[t])
        )
        return s[:idx] + patch + "\n" + s[idx:]

    changes = {str(i): changed(code) for i, (_, _, _, code) in enumerate(patches, 1)}
    probes = {
        str(i): c[q - 1]["input"][:n] for i, (q, n, _, _) in enumerate(patches, 1)
    }
    expected = {
        str(i): [c[q - 1]["expected"][step - 1]]
        for i, (q, step, _, _) in enumerate(patches, 1)
    }
    return (
        {
            key: ({"main.py": v} if isinstance(v, str) else v)
            for key, v in changes.items()
        },
        probes,
        expected,
    )
